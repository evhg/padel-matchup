#!/usr/bin/env python3
"""ball_exact.py: where is the ball in each frame, to about one pixel of the film, and when does it touch something?

  python ball_exact.py --film IN.MOV --court court.json --spans "3324-3326,3416-3418" --out ball.json
  python ball_exact.py --film IN.MOV --court court.json --out ball.json            (the whole film)

It works on the film's own unshrunk pixels (YUV as stored, 8 bit) and uses no neural net. Picture size, frame times and
the kind of light curve come from the film, the size of the ball in the picture from the court camera, and the colour of
the ball from the film itself. The stages:
  0. learn       small round things that move and fall as gravity says show the colour of the ball of this film.
  1. candidates  each frame, a map of "ball colour AND new here", round spots of every size that a ball can have, then each
                 spot is measured in native pixels (centre of the blob, or of the streak).
  2. path        the best single way through the candidates of all frames (exact dynamic programme).
  3. snap        the ball's own shape (a disc, or a disc drawn out by its speed) is fitted at each place of the path and
                 in its gaps, with the ball's own colour in this stretch.
  4. flights     the path is cut in flights that obey gravity and drag in the real court (ball_flight.py). What does not
                 fall (a ball in a pocket, a cap, a shoe) is taken out and the path is searched again.
  5. guided      where a flight says that the ball must be, a second look with a lower bar; at a lost contact each
                 moment and surface (floor, glass, fence) is tried and the picture chooses.
  6. contacts    the moments between the flights: kind with its chance, time and place with their errors, and link_p, the
                 chance that no contact hides since the one before.
A place that no flight explains is left out: "not seen" is better than wrong.

Memory: pictures are kept as small tiles, and a tile is kept once for as long as nothing changes in it. ffmpeg runs once for
each window and is gone (with the lock that stands before it) while this file computes.

Output: {'film': {...}, 'ball': {...}, 'spans': [{'t0', 't1', 'frames': [{t, u, v, d, ends, conf, how}], 'contacts': [...],
'link_after': {...}, 'unseen': [[t0, t1]], 'no_camera': [[t0, t1]] (only when there is such a time)}]}. u, v are pixels of
the whole frame. A frame that is not listed: the ball was not seen. Tests: test_ball_exact.py

How to read it:
  how        'coarse', 'guided', 'guided matte', 'contact search': measured in the picture of this frame. 'bridged': a gap of
             one or two frames, the place comes from the flight, nothing was measured. 'held': the ball is in a hand and not in
             flight.
  conf       of a place: chance that it is the ball (within 15 px at 3840 wide). It was fitted on hand-labelled places of three
             films of three courts, all 4K, 60 frames a second, HLG, and checked with each film left out. Another kind of film
             is outside that check. It is at most .5 when the ball's colour is a guess, and at most .73 when the test
             "does it move with a hand" could not be made.
  link_p     of a contact: the chance that no contact hides between the one before and this one. THIS is the number for "was a
             contact missed?": every gap in the places is priced in it. It rests on trials with guesses in them. The one that
             counts most: 3 % of racket contacts only graze the ball (1 % would give .999 at the top, 10 % .993). The others:
             how the fence gives the ball back, how well the court camera and the walls are known when the court file does not
             say it, the cap of .98 where no trial was, and how often a racket, a glass or the net is hit (from the
             development film alone). None: not known, 'link_why' has the reason.
  unseen     the times without a measured place, for display and diagnosis. Do not count them against link_p once more. A single
             frame that is bridged between sure places is not listed.
  gain, dv, dv_err, dv_sigma   of a contact: how much worse one single flight fits (chi-square), the change of speed (m/s), its
             error along its own direction, and how many errors the change is from no change when each direction has its own
             error. dv / dv_err can be under 1 for a true hit (how fast the ball goes away from the camera is known badly) while
             the change across the line of sight is beyond doubt: read dv_sigma. Under SURE_DV a racket or net contact is weak.
  tape       only of a contact with places before the white tape of the net, which pulls them: 'fitted without it' or 'fitted
             with a pull' says how the change of way was tested once more. The numbers are those of the test with the lower gain.
  reach_from 'height only': nobody said where the players stand (--players), so a racket contact is held against its height and
             against the size of the change only."""
import argparse, json, math, os, re, shlex, subprocess, sys, threading, time
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
import ball_flight as B, measured
from ball_flight import BALL_D, EDGE, V_MAX, Flight, Flights, flight_test, lens, meet, pull

SMALL = 6           # px: a ball that is smaller loses its shape at half size, then the map is made at full size
K_SPOTS = 14        # spots kept in one frame: the ball is among the best 14 whenever it is on the map at all (measured on dev)
K_PALE = 8          # more spots for a far ball that has lost its colour to the light ...
PALE_D = 13.        # px at 3840 wide: ... where a ball can look smaller than this
PALE = .15, .5      # ... from this share of the way from the background to the ball's colour on, and full at this one
BG_EVERY = .25      # s: the still background is made again this often (light changes slowly)
BG_KEEP = 6         # backgrounds held at a time (each up to one picture)
BG_HALF = 1.2       # s: the background is the median of nine pictures over this time to each side; a player stands still for less
STAY = .12          # s: a ball has left its own picture after this time; the wall that a player uncovers has not
TILE = 64           # px: a piece of picture that is kept once for as long as it does not change
ROOM = 700          # MB of tiles, at the most; a window that would need more is cut shorter
WINDOW, MARGIN = 2.5, .9    # s: the film is worked in windows; each sees MARGIN more at both sides (a flight's half, the background)
ASSUMED = {'hlg': (207., 78., 128.), 'sdr': (190., 75., 125.)}     # a yellow ball in the open air, when the film shows none to learn from (HLG: measured on dev; SDR: a guess)


def half(y): return cv2.resize(y, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
def ramp(a, lo, hi): return np.clip((a - lo) * (1.0 / (hi - lo)), 0, 1)
def frames(s, dt, lo=1): return max(lo, int(round(s / dt)))


def med9(a):
    """The exact median of nine pictures, by a fixed net of min and max steps."""
    a = list(a)
    for i, j in ((1, 2), (4, 5), (7, 8), (0, 1), (3, 4), (6, 7), (1, 2), (4, 5), (7, 8), (0, 3), (5, 8), (4, 7), (3, 6), (1, 4), (2, 5), (4, 7), (4, 2), (6, 4), (4, 2)):
        a[i], a[j] = cv2.min(a[i], a[j]), cv2.max(a[i], a[j])
    return a[4]


class Clip:
    """A stretch of film: the pictures (Y native, U and V at half size, uint8) as tiles, each tile once for as long as
    nothing in it changes by more than the film's own noise. (x0, y0) = the crop's corner in the frame."""
    def __init__(self, pts=None, Y=None, U=None, V=None, x0=0, y0=0, size=None, room=ROOM, wide=0):
        self.x0, self.y0 = x0, y0; self.H, self.W = size or Y.shape[1:]; self.wide = wide or self.W; self.th, self.tw = -(-self.H // TILE), -(-self.W // TILE)
        cap = max(3 * self.th * self.tw, int(room * 1e6 / (1.5 * TILE * TILE))); self.pool = (np.empty((cap, TILE, TILE), np.uint8), np.empty((cap, TILE // 2, TILE // 2), np.uint8), np.empty((cap, TILE // 2, TILE // 2), np.uint8))
        self.used = 0; self.ix = np.zeros((0, self.th, self.tw), np.int32); self._ix = []; self.p = []; self.last = None; self.least = None; self._bg = {}; self.grain = []
        if Y is not None:
            for t, y, u, v in zip(pts, Y, U, V): self.add(t, y, u, v)
            self.close()

    def tiles(self, a, t):
        h, w = self.th * t, self.tw * t
        if a.shape != (h, w): a = cv2.copyMakeBorder(a, 0, h - a.shape[0], 0, w - a.shape[1], cv2.BORDER_REPLICATE)
        return a.reshape(self.th, t, self.tw, t).transpose(0, 2, 1, 3)

    def add(self, t, y, u, v):
        """One more picture: True, or False when there is no room for it (then nothing is changed). The mean of each 8 x 8
        block is held against the tile that is kept: under the noise = the same."""
        s = lambda a, k: cv2.resize(a, (-(-a.shape[1] // k), -(-a.shape[0] // k)), interpolation=cv2.INTER_AREA).astype(np.int16)
        q = np.stack([self.tiles(s(y, 8), TILE // 8), 2 * self.tiles(s(u, 4), TILE // 8), 2 * self.tiles(s(v, 4), TILE // 8)]); n = self.used
        if self.last is None: new = np.ones((self.th, self.tw), bool); now = np.zeros((self.th, self.tw), np.int32)
        else:
            if len(self.grain) < 5: self.grain.append(float(np.percentile(np.abs(q[0] - self.prev[0]), 75))); self.least = max(2., 3.5 * float(np.median(self.grain)))
            new = np.abs(q - self.last).max((0, 3, 4)) > self.least; now = self._ix[-1].copy()
        m = int(new.sum())
        if n + m > len(self.pool[0]): return False
        self.last = q.copy() if self.last is None else self.last; self.last[:, new] = q[:, new]; self.prev = q
        for pool, a, k in zip(self.pool, (y, u, v), (TILE, TILE // 2, TILE // 2)): pool[n:n + m] = self.tiles(a, k)[new]
        now[new] = np.arange(n, n + m); self.used += m; self._ix.append(now); self.p.append(float(t)); return True

    def close(self):
        """All pictures are in: the clock of the clip."""
        self.ix = np.stack(self._ix) if self._ix else self.ix; self.pts = np.array(self.p); self.n = len(self.p); d = np.diff(self.pts); self.dt = float(np.median(d)) if len(d) else 1 / 60
        self.T = self.pts - self.pts[0] if self.n else self.pts; self.tf = self.T / self.dt; self._bg = {}; return self         # T: seconds, tf: time in usual frames, true to the variable frame times

    def drop(self, k):
        """Forget the first k pictures and the tiles that only they used."""
        if k >= len(self._ix): self.used = 0; self.last = None; self._ix = []; self.p = []; self._bg = {}; self.ix = self.ix[:0]; return
        ix = np.stack(self._ix[k:]); keep, inv = np.unique(ix, return_inverse=True); ix = inv.reshape(ix.shape).astype(np.int32); m = len(keep)
        for pool in self.pool:
            for a in range(0, m, 512): pool[a:min(m, a + 512)] = pool[keep[a:a + 512]]           # keep is in rising order: nothing is overwritten before it is read
        self.used = m; self._ix = list(ix); self.p = self.p[k:]; self._bg = {}

    def bg(self, i, ix):
        """The still background round frame i at the tiles ix: three stacks. Worked out for the tiles that are asked, once."""
        step = frames(BG_EVERY, self.dt); b = i // step; ix = np.asarray(ix)
        if b not in self._bg:
            if len(self._bg) >= BG_KEEP: self._bg.pop(next(iter(self._bg)))
            w = min(frames(BG_HALF, self.dt), (self.n - 1) // 2); c = min(max(b * step + step // 2, w), self.n - 1 - w)
            self._bg[b] = (np.linspace(c - w, c + w, 9).round().astype(int), np.zeros(self.th * self.tw, bool), [np.empty((self.th * self.tw, *p.shape[1:]), np.uint8) for p in self.pool])
        at, done, out = self._bg[b]; new = np.unique(ix[~done[ix]])
        if len(new):
            a = np.sort(self.ix[at].reshape(9, -1)[:, new], 0); move = (a[0] != a[-1]) & ~((a[:5] == a[4:]).any(0))
            for pool, o in zip(self.pool, out):
                o[new] = pool[a[4]]
                if move.any(): t = o.shape[1]; o[new[move]] = med9([pool[a[j][move]].reshape(-1, t) for j in range(9)]).reshape(-1, t, t)
            done[new] = True
        return [o[ix] for o in out]

    def stays(self, i): k = frames(STAY, self.dt, 2); return [j for j in (i - k, i + k) if 0 <= j < self.n]

    def cut(self, i, X0, Y0, X1, Y1, back=False):
        """A piece of picture i (or of its background), chroma enlarged to native: (Y, U, V). All four numbers even."""
        r, s = slice(Y0 // TILE, (Y1 - 1) // TILE + 1), slice(X0 // TILE, (X1 - 1) // TILE + 1); out = []
        ix = np.arange(self.th * self.tw).reshape(self.th, self.tw)[r, s] if back else self.ix[i][r, s]; dy, dx = Y0 - r.start * TILE, X0 - s.start * TILE
        for q, a in enumerate(self.bg(i, ix) if back else [p[ix] for p in self.pool]):
            t = TILE if q == 0 else TILE // 2; a = a.transpose(0, 2, 1, 3).reshape(ix.shape[0] * t, ix.shape[1] * t)
            if q == 0: out.append(a[dy:dy + Y1 - Y0, dx:dx + X1 - X0]); continue
            out.append(cv2.resize(a[dy // 2:dy // 2 + (Y1 - Y0) // 2, dx // 2:dx // 2 + (X1 - X0) // 2], (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_LINEAR))
        return out


# ---------------------------------------------------------------- the look of the ball
def change(p, q):
    """How much two YUV pictures differ, in grey levels (chroma counts double: its range is about half)."""
    return np.abs(p[0] - q[0]) + 2 * np.abs(p[1] - q[1]) + 2 * np.abs(p[2] - q[2])


HUE_OFF = 8.       # chroma steps: in the search the hue of a pixel may be off by this much at the least, also when the film's ball colour is pale (at 5 the bluish edge of a near ball is lost: 35 px for a ball of 46)


class Look:
    """The colour of the ball: Y, U, V. col None: not known yet, then only 'new here' speaks. learned: read from this film."""
    def __init__(self, col=None, learned=False, seen=0, floor=8.):
        self.col, self.learned, self.seen, self.floor = None if col is None else np.asarray(col, float), learned, seen, floor
        if col is not None: self.c = self.col[1:] - 128; self.sat = float(np.hypot(*self.c))

    def hue(self, u, v, full):
        """0..1 (or a little more): how far the colour goes from grey to the ball's own, nothing for another hue. A white
        ball has no hue: then the distance from its colour counts."""
        a, b = u - 128, v - 128
        if self.sat < 9: return np.exp(-((a - self.c[0]) ** 2 + (b - self.c[1]) ** 2) / 7 ** 2)
        x, y = self.c / self.sat; m = a * x + b * y; return np.clip(m / (full * self.sat), 0, 1.15 if full == 1 else 1) * np.exp(-((b * x - a * y) / np.maximum(max(HUE_OFF if full < 1 else 5., .25 * self.sat), .25 * (m - .3 * self.sat))) ** 2)          # a near ball can have two or three times the colour of the film's ball colour: its hue may be off by the same angle, so by more levels

    def fresh(self, ch, lo, hi): k = max(1., self.floor / 8); return ramp(ch, lo * k, hi * k)

    def new(self, now, refs, lo, hi):
        ch = None
        for r in refs: c = change(now, [a.astype(np.float32) for a in r]); ch = c if ch is None else np.minimum(ch, c)
        return self.fresh(ch, lo, hi)

    def colour(self, now): return np.ones_like(now[0]) if self.col is None else self.hue(now[1], now[2], max(.2, 6 / max(9., self.sat))) * ramp(now[0], .61 * self.col[0], .83 * self.col[0])

    def like(self, now, refs):
        """0..1 for each pixel: ball colour AND new here: different from the background and from the same place STAY seconds
        before and after."""
        now = [a.astype(np.float32) for a in now]; return self.new(now, refs, 8, 30) * self.colour(now)


def ballness(p, refs, look):
    """How much each pixel looks like THIS ball: 1 = its colour, 0 = grey, another hue, dark or not new."""
    now = [a.astype(np.float32) for a in p]; return look.hue(now[1], now[2], 1.) * ramp(now[0], .55 * look.col[0], .8 * look.col[0]) * look.new(now, refs, 6, 24)


def matte(p, refs, look):
    """How far each pixel went from its own background to the ball's colour (0..1). It finds the ball behind the net
    mesh or on a pale board, where half of the colour is lost; it needs a still background, so only a guided look uses it."""
    now = [a.astype(np.float32) for a in p]; out = None
    for r in refs:
        r = [a.astype(np.float32) for a in r]; w = (1, 2, 2); up = sum(k * k * (a - b) * (c - b) for k, a, b, c in zip(w, now, r, look.col)); dn = sum(k * k * (c - b) ** 2 for k, b, c in zip(w, r, look.col))
        m = np.clip(up / np.maximum(dn, 30. ** 2), 0, 1.15); out = m if out is None else np.minimum(out, m)
    return out


def pale(p, refs, look):
    """The map for a far ball that has lost its colour to the light: how far each pixel went from the still background to the
    ball's colour, where it is as bright as a ball. (A far ball may hang in its own picture for longer than STAY.)"""
    return ramp(matte(p, refs[:1], look), *PALE) * (p[0] > .75 * look.col[0])


def either(p, refs, look): return np.maximum(ballness(p, refs, look), matte(p, refs[:1], look))


# ---------------------------------------------------------------- candidates
def radii(cam):
    """Sizes to look for (px, native radius), from the ball at the far end of the court to the ball beside the camera."""
    L = lens(cam); a, b = .55 * (L.f * BALL_D / L.far + EDGE), .55 * (L.f * BALL_D / max(L.near, 1.3) + EDGE); n = max(1, int(math.ceil(math.log(b / a) / math.log(1.45)))); return [a * 1.45 ** i for i in range(n + 1)]


def far_tiles(cam, clip, D):
    """The tiles of the clip in which a ball of the court can look smaller than D px: yes or no for each."""
    L = lens(cam); g = np.array([(x, y, z) for x in np.linspace(0, 10, 21) for y in np.linspace(0, 20, 41) for z in np.linspace(0, 5, 11)]); u, v, z, *_ = L.xy(g); ok = (z > .3) & (L.f * BALL_D / z + EDGE < D); a, b = ((q[ok] - o) // TILE for q, o in ((u, clip.x0), (v, clip.y0))); q = (a >= 0) & (b >= 0) & (a < clip.tw) & (b < clip.th); m = np.zeros((clip.th, clip.tw), np.uint8); m[b[q].astype(int), a[q].astype(int)] = 1
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)).ravel() > 0


def like_map(clip, i, look, small, far=None):
    """The likeness of the whole picture, at half size when small. Only tiles that changed are worked, and of these only
    the ones that hold the ball's colour: the others are 0. far: tiles (yes or no) that are worked for a pale ball instead."""
    act = np.ones(clip.th * clip.tw, bool) if far is None else far.copy(); st = clip.stays(i); now_ = clip.ix[i].ravel(); t = TILE // 2 if small else TILE; P = np.zeros((clip.th * clip.tw, t, t), np.float32); lo = 8 * max(1., look.floor / 8)
    for j in st: act &= now_ != clip.ix[j].ravel()
    k = np.flatnonzero(act)
    def pic(j, ix):
        y, u, v = clip.bg(i, ix) if j is None else (p[clip.ix[j].ravel()[ix]] for p in clip.pool)
        if small: y = half(y.reshape(-1, TILE)).reshape(-1, t, t)
        else: u, v = (cv2.resize(c.reshape(-1, TILE // 2), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST).reshape(-1, t, t) for c in (u, v))
        return [c.astype(np.float32) for c in (y, u, v)]
    for k in np.array_split(k, len(k) // 300 + 1) if len(k) else ():           # by parts: many tiles at once need much memory
        now = pic(i, k)
        if far is not None: P[k] = pale(now, [pic(None, k)], look); continue
        W = look.colour(now); ch = None
        for q, j in enumerate([i, *st, None]):
            if q: c = change(now, pic(j, k)); ch = c if ch is None else np.minimum(ch, c)
            ok = (W.max((1, 2)) > .1) if q == 0 else (np.where(W > .1, ch, 0).max((1, 2)) > lo)
            if not ok.all(): k = k[ok]; now = [c[ok] for c in now]; W = W[ok]; ch = ch if ch is None else ch[ok]
            if not len(k): break
        else: P[k] = W * look.fresh(ch, 8, 30)
    P = P.reshape(clip.th, clip.tw, t, t).transpose(0, 2, 1, 3).reshape(clip.th * t, clip.tw * t); return P[:clip.H // 2, :clip.W // 2] if small else P[:clip.H, :clip.W]


def spots(P, R, sc, K=K_SPOTS):
    """Round bright places of a likeness map (sc native px for one of its own), best first: (score, x, y, radius), native."""
    out = []; ys, xs = np.nonzero(P.max(1) > .1)[0], np.nonzero(P.max(0) > .1)[0]
    if not len(ys): return []
    for r in R:
        r2 = r / sc; q = 8 if r2 >= 18 else 4 if r2 >= 9 else 2 if r2 >= 6 else 1; m = int(4 * r2) // 8 * 8 + 8; y0, y1, x0, x1 = max(0, ys[0] - m) // 8 * 8, min(P.shape[0], ys[-1] + m), max(0, xs[0] - m) // 8 * 8, min(P.shape[1], xs[-1] + m); A = P[y0:y1, x0:x1]
        A = A if q == 1 else cv2.resize(A, None, fx=1 / q, fy=1 / q, interpolation=cv2.INTER_AREA); s = r2 / q / 1.41
        D = (cv2.GaussianBlur(A, (0, 0), s) - cv2.GaussianBlur(A, (0, 0), 1.6 * s)) / .31; z = cv2.findNonZero(((D >= cv2.dilate(D, np.ones((3, 3)))) & (D > .12)).view(np.uint8)); a, b = z.reshape(-1, 2).T if z is not None else ((), ())
        out += [(float(D[y, x]), sc * ((x + .5) * q + x0) - .5, sc * ((y + .5) * q + y0) - .5, r) for y, x in zip(b, a)]
    out.sort(reverse=True); keep = []
    for c in out:
        if all((c[1] - k[1]) ** 2 + (c[2] - k[2]) ** 2 > (.8 * max(c[3], k[3])) ** 2 for k in keep): keep.append(c)
        if len(keep) >= K: break
    return keep


def patch(clip, i, x, y, R):
    """Native patch round crop position (x, y): (Y, U, V), the same for each picture that a ball must differ from, and the
    patch's corner."""
    X0 = max(0, int(x) - R) & ~1; Y0 = max(0, int(y) - R) & ~1; X1 = min(clip.W, (int(x) + R + 2) & ~1); Y1 = min(clip.H, (int(y) + R + 2) & ~1)
    if X1 - X0 < 6 or Y1 - Y0 < 6: return None
    return clip.cut(i, X0, Y0, X1, Y1), [clip.cut(i, X0, Y0, X1, Y1, True)] + [clip.cut(j, X0, Y0, X1, Y1) for j in clip.stays(i)], X0, Y0


def measure(clip, i, x, y, r, look, how=Look.like):
    """The ball itself in unshrunk pixels near (x, y): centre, long and short axis, angle, or None. The centre is the
    likeness-weighted middle of the connected blob, so for a streak it is the middle of the ball's path in this frame."""
    p = patch(clip, i, x, y, int(max(14, 3.2 * r)))
    if p is None: return None
    P = how(look, p[0], p[1]); X0, Y0 = p[2:]; cx, cy = x - X0, y - Y0; h, w = P.shape; yy, xx = np.mgrid[0:h, 0:w]; near = (xx - cx) ** 2 + (yy - cy) ** 2 <= max(3, .8 * r) ** 2
    if not near.any(): return None
    pk = float(P[near].max())
    if pk < .12: return None
    n, lab, st, _ = cv2.connectedComponentsWithStats((P > .4 * pk).astype(np.uint8), connectivity=4); ids = np.bincount(lab[near & (lab > 0)], minlength=n); j = int(ids.argmax())
    if ids[j] == 0: return None
    m = lab == j; W = P * m; s = float(W.sum()); ux, uy = float((W * xx).sum() / s), float((W * yy).sum() / s); dx, dy = xx - ux, yy - uy
    a, b, c = float((W * dx * dx).sum() / s), float((W * dy * dy).sum() / s), float((W * dx * dy).sum() / s); q = math.sqrt(max(0, (a - b) ** 2 + 4 * c * c)); l1, l2 = (a + b + q) / 2, max(.2, (a + b - q) / 2)
    area = int(m.sum()); x0, y0, bw, bh = st[j][:4]; cut = (x0 <= 0 and X0 > 0) or (y0 <= 0 and Y0 > 0) or (x0 + bw >= w and X0 + w < clip.W) or (y0 + bh >= h and Y0 + h < clip.H)
    return dict(x=ux + X0, y=uy + Y0, major=4 * math.sqrt(l1), minor=4 * math.sqrt(l2), ang=.5 * math.atan2(2 * c, a - b), area=area, peak=pk, fill=area / max(1., math.pi * 4 * math.sqrt(l1 * l2)), cut=cut)


def candidates(clip, look, cam, K=K_SPOTS):
    """Per frame a list of (x, y, score, minor, major, angle, snapped), best first, one per object. snapped: 0 no, 1 yes,
    2 yes, and only the look for a pale far ball sees it."""
    out = []; R = radii(cam); small = 1.8 * R[0] >= SMALL; far = None if look.col is None or look.sat < 9 else far_tiles(cam, clip, PALE_D * clip.wide / 3840); faint = lambda look, p, refs: pale(p, refs, look)
    for i in range(clip.n):
        P = like_map(clip, i, look, small); row = []; every = [(*q, 1) for q in spots(P, R, 2 if small else 1, K)]
        if far is not None: every += [(*q, 2) for q in spots(like_map(clip, i, look, small, far), R[:2], 2 if small else 1, K_PALE)]
        for s, x, y, r, sort in every:
            m, q = None, r
            for _ in range(5):                          # a streak can be longer than the first window: open it
                m = measure(clip, i, x, y, q, look, Look.like if sort == 1 else faint)
                if m is None or not m['cut'] or q > 1.5 * R[-1]: break
                q *= 1.8
            ok = m is not None and not m['cut'] and m['fill'] > .55 and m['minor'] < 4 * r
            if ok or sort == 1: row.append((m['x'], m['y'], s, m['minor'], m['major'], m['ang'], sort) if ok else (x, y, s, 2. * r, 2. * r, 0., 0))
        row.sort(key=lambda c: ((1, 0, 2)[c[6]], -c[2])); keep = []
        for c in row:
            if all(inside(c, k) > 1 for k in keep): keep.append(c)
        keep.sort(key=lambda c: -c[2]); out.append(keep)
    return out


def inside(c, k):
    """1 = c lies on the edge of k's ellipse (with 1.5 px to spare), under 1 = inside."""
    dx, dy = c[0] - k[0], c[1] - k[1]; ca, sa = math.cos(k[5]), math.sin(k[5]); return math.hypot((dx * ca + dy * sa) / (k[4] / 2 + 1.5), (dy * ca - dx * sa) / (k[3] / 2 + 1.5))


def heart(clip, i, x, y, D=9., back=False):
    """Colour (Y, U, V) of the 3 x 3 pixels at the heart of a thing of size D (one pixel when it is under 4 px: the others
    are not of the thing), or None when its middle is outside the picture. back: of the still background there."""
    x, y = int(round(x)), int(round(y)); e = int(D >= 4)
    if not (0 <= x < clip.W and 0 <= y < clip.H): return None
    X0, Y0 = (max(0, min(a - 2, n - 6)) & ~1 for a, n in ((x, clip.W), (y, clip.H))); a = clip.cut(i, X0, Y0, X0 + 6, Y0 + 6, back); x, y = x - X0, y - Y0; return [float(q[max(0, y - e):y + e + 1, max(0, x - e):x + e + 1].mean()) for q in a]


def fallers(clip, cam):
    """Things of any colour that are round, small, fast and fall as gravity says at the depth that their size gives:
    [(number of frames, (Y, U, V))]. This is how the ball of a new film shows itself."""
    look = Look(None, floor=clip_noise(clip)); C = []
    for row in candidates(clip, look, cam, 40): C.append([c for c in row if c[6]])
    used = [set() for _ in C]; tf, dt = clip.tf, clip.dt; out = []; least = max(6, frames(.11, dt)); v = V_MAX * dt / BALL_D
    for i in range(clip.n - least):
        for a, p in enumerate(C[i]):
            if a in used[i]: continue
            for b, q in enumerate(C[i + 1]):
                if b in used[i + 1] or abs(math.log(p[3] / q[3])) > .35: continue
                d = math.hypot(q[0] - p[0], q[1] - p[1]); h = tf[i + 1] - tf[i]
                if not .25 * p[3] * min(1, dt * 60) < d < v * p[3] * h: continue
                w = [(i, a), (i + 1, b)]; k = i + 2; miss = 0
                while k < clip.n and miss < 2 and clip.T[k] - clip.T[i] < 1.:
                    (k1, a1), (k2, a2) = w[-2:]; P1, P2 = C[k1][a1], C[k2][a2]; g = (tf[k] - tf[k2]) / (tf[k2] - tf[k1]); x, y = P2[0] + (P2[0] - P1[0]) * g, P2[1] + (P2[1] - P1[1]) * g; tol = 2 + .1 * P2[3] + 10 * dt * dt * P2[3] / BALL_D * 2 + 4 * dt * math.hypot(P2[0] - P1[0], P2[1] - P1[1])
                    z = min(((math.hypot(c[0] - x, c[1] - y), j) for j, c in enumerate(C[k]) if j not in used[k] and abs(math.log(c[3] / P2[3])) < .35), default=(9e9, 0))
                    if z[0] < tol: w.append((k, z[1])); miss = 0
                    else: miss += 1
                    k += 1
                if len(w) < least: continue
                t = clip.T[[k for k, _ in w]]; uv = np.array([C[k][j][:2] for k, j in w]) + (clip.x0, clip.y0); D = np.array([C[k][j][3] for k, j in w]) + .3
                if np.hypot(*np.ptp(uv, 0)) < 3 * D.mean(): continue
                try: F, why, (fall, sd) = flight_test(cam, t, uv, D)
                except np.linalg.LinAlgError: continue
                if why or not -16 < fall < -5 or sd > 2.5 or F.rms > 1.2 + .05 * D.mean(): continue
                q = [c for c in (heart(clip, k, *C[k][j][:2], C[k][j][3]) for k, j in w) if c]
                if len(q) >= least // 2 and np.std(np.array(q)[:, 1:], 0).max() < 9: out.append((len(q), np.median(np.array(q), 0)))
                for k, j in w: used[k].add(j)
                break
    return out


def clip_noise(clip):
    """The change that the film's own noise makes (the 8 of Look.new is right for 2 grey levels): 4 sigma of one pixel."""
    q = []
    for i in range(0, clip.n - 1, max(1, clip.n // 6)):
        a, b = (clip.cut(j, clip.W // 4 & ~1, clip.H // 3 & ~1, min(clip.W & ~1, (clip.W // 4 & ~1) + 512), min(clip.H & ~1, (clip.H // 3 & ~1) + 256)) for j in (i, i + 1)); d = change([c.astype(np.float32) for c in a], [c.astype(np.float32) for c in b]); q.append(float(np.median(d[d > 0])) if (d > 0).mean() > .2 else 0)
    return max(8., 2.2 * float(np.median(q))) if q else 8.


def choose(found, dt):
    """The colour that most of the falling things share: Look, or None when there is too little to go by."""
    if not found: return None
    near = lambda a, b: abs(a[0] - b[0]) < .22 * max(a[0], b[0]) and math.hypot(a[1] - b[1], a[2] - b[2]) < 10
    votes = [sum(n for n, c in found if near(c, d)) for _, d in found]; k = int(np.argmax(votes)); same = [(n, c) for n, c in found if near(c, found[k][1])]; n = sum(a for a, _ in same)
    if n * dt < .3 or n < 10: return None
    w = np.concatenate([np.tile(c, (a, 1)) for a, c in same]); return Look(np.median(w, 0), True, n)


# ---------------------------------------------------------------- path
def reach(d, dt): return V_MAX * dt * d / BALL_D       # px a ball of picture size d can go in one frame


KINK = 2.5          # the price of a contact: about three clear sightings
SKIP = .35          # the price of a frame without a sighting inside a run
JOIN = 3.0          # the price of losing the ball and finding it again


def path(clip, C):
    """The best single-ball path through the candidates (exact dynamic programme over pairs of sightings): it earns the
    scores of its sightings and pays for bends, missed frames and restarts. Returns a list of runs {frame: candidate}.
    A flight is almost straight over two steps, so a bend costs; a contact bends a lot, so the cost of one bend has a cap."""
    n, tf, dt = clip.n, clip.tf, clip.dt; K = max(1, max((len(c) for c in C), default=1)); skip = int(np.clip(round(.067 / dt), 2, 5)); A = np.full((n, K, 5), np.nan)      # a pair of points may lie .067 s apart (a blink behind a post or a hand)
    for i, row in enumerate(C):
        for j, c in enumerate(row): A[i, j] = c[:5]
    S = np.where(np.isnan(A[..., 2]), -1e9, A[..., 2] - .15); NEG = -1e8; V = np.full((n, skip, K, K), NEG); back = np.full((n, skip, K, K), -1, np.int64); E = np.full((n, K), NEG); Eg = np.zeros((n, K), int); hist = frames(1., dt); fall = 10 * dt * dt / BALL_D; ka = np.arange(K)
    with np.errstate(invalid='ignore', divide='ignore'):
        for i in range(1, n):
            for g in range(1, skip + 1):
                a = i - g
                if a < 0: continue
                Pa, Pb = A[a], A[i]; d = .5 * (Pa[:, None, 3] + Pb[None, :, 3]); h = tf[i] - tf[a]; D = Pb[None, :, :2] - Pa[:, None, :2]; dist = np.hypot(D[..., 0], D[..., 1])          # a: earlier point, b: this frame
                okp = (dist <= reach(d, dt) * h) & (np.abs(np.log(Pa[:, None, 3] / Pb[None, :, 3])) < .9); gain = S[i][None, :] - SKIP * (g - 1); st = np.zeros(K); sj = np.full(K, -1, np.int64); k0 = max(0, a - hist)
                if a - 3 > k0:                                             # start of a run: from nothing, or joined to an earlier run that this place can be reached from
                    q = E[k0:a - 3]; pos = A[k0:a - 3, :, :2]; gg = (a - np.arange(k0, a - 3))[:, None]
                    for ja in range(K):
                        if np.isnan(Pa[ja, 0]): continue
                        far = np.hypot(pos[..., 0] - Pa[ja, 0], pos[..., 1] - Pa[ja, 1]); w = np.where(far <= .6 * reach(max(Pa[ja, 3], 3), dt) * gg, q - 1.8 * dt * gg, NEG) - JOIN; z = int(np.argmax(w))
                        if w.flat[z] > 0: st[ja] = w.flat[z]; sj[ja] = (k0 + z // K) * K + z % K
                val = st[:, None] - 1. + S[a][:, None] + gain; bk = -3 - np.broadcast_to(sj[:, None], (K, K)).astype(np.int64)
                for g2 in range(1, skip + 1):                              # go on from a pair (z -> a) to (a -> i)
                    z = a - g2
                    if z < 0: continue
                    st2 = (Pa[None, :, :2] - A[z][:, None, :2]) * (h / (tf[a] - tf[z])); pred = Pa[None, :, :2] + st2; sp = np.hypot(st2[..., 0], st2[..., 1])          # (Kz, Ka, 2)
                    tol = (2. + .08 * Pa[None, :, 3] + fall * Pa[None, :, 3] * h * h + 6 * dt * sp) * (1 + .3 * (h - 1)); e = np.hypot(Pb[None, None, :, 0] - pred[..., None, 0], Pb[None, None, :, 1] - pred[..., None, 1]) / tol[..., None]
                    w = V[a, g2 - 1][..., None] - np.minimum(.25 * e * e, KINK); w = np.where(np.isnan(w), NEG, w); zz = w.argmax(0); v = np.take_along_axis(w, zz[None], 0)[0] + gain; better = v > val
                    val = np.where(better, v, val); bk = np.where(better, (g2 - 1) * K + zz, bk)
                V[i, g - 1] = np.where(okp & ~np.isnan(val), val, NEG); back[i, g - 1] = bk
            f = V[i].reshape(skip * K, K); z = f.argmax(0); E[i] = f[z, ka]; Eg[i] = z
    i, jb = np.unravel_index(np.argmax(E), E.shape); runs = []
    if E[i, jb] <= 0: return []
    run = {int(i): C[i][jb]}; g, ja = divmod(int(Eg[i, jb]), K)
    while True:
        a = i - g - 1; run[int(a)] = C[a][ja]; b = int(back[i, g, ja, jb])
        if b >= 0: i, jb = a, ja; g, ja = divmod(b, K); continue
        runs.append(dict(sorted(run.items()))); q = -(b + 3)
        if q < 0: break
        i, jb = divmod(q, K); run = {int(i): C[i][jb]}; g, ja = divmod(int(Eg[i, jb]), K)
    return runs[::-1]


# ---------------------------------------------------------------- fit the ball's own shape
def capsule(D, L, ang):
    """The picture of a ball of size D that moves L px while the shutter is open: a disc, or a disc pulled out along
    the way. Soft edge of one pixel, with a rim of empty picture round it so that the fit wants an edge on all sides."""
    m = max(2., .3 * D); R = int(math.ceil((D + L) / 2 + m)); yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32); ca, sa = math.cos(ang), math.sin(ang); a = xx * ca + yy * sa; b = yy * ca - xx * sa
    d = np.hypot(np.maximum(np.abs(a) - L / 2, 0), b) - D / 2; return np.clip(.5 - d / 1.5, 0, 1), (d <= m).astype(np.float32)


def own_look(clip, run, look):
    """The ball's colour over a run: the pixels at the heart of each clear sighting. Few sightings: the film's ball colour."""
    q = [c for c in (heart(clip, i, c[0], c[1], c[3] or 9.) for i, c in run.items() if c[6]) if c]; return Look(np.median(np.array(q), 0), look.learned, floor=look.floor) if len(q) >= 3 else look


def streak(D, vel, expo, dt): return expo * min(math.hypot(*vel), 1.2 * reach(D, dt))         # px: no ball leaves a longer one


def fit(clip, i, centres, rad, D, vels, look, expo, soft, how=ballness):
    """Best place of a ball of size D near one of the centres (within rad px): (x, y, match, contrast, L, ang) or None.
    match = correlation of the picture with the ball's shape, contrast = ball colour inside minus outside."""
    if not centres: return None
    cx = [c[0] for c in centres]; cy = [c[1] for c in centres]; best = None
    Lm = max([0] + [streak(D, v, expo, clip.dt) for v in vels]); R = int(rad + (D + Lm) / 2 + max(2, .3 * D) + 3 + max(max(cx) - min(cx), max(cy) - min(cy)) / 2); x, y = (max(cx) + min(cx)) / 2, (max(cy) + min(cy)) / 2
    if not (-R < x < clip.W + R and -R < y < clip.H + R): return None
    p = patch(clip, i, x, y, R)
    if p is None: return None
    F = how(p[0], p[1], look).astype(np.float32); X0, Y0 = p[2:]
    if F.max() < .1: return None
    for vx, vy in vels:
        L = streak(D, (vx, vy), expo, clip.dt); T, M = capsule(D, L, math.atan2(vy, vx)); r = T.shape[0] // 2; G = cv2.copyMakeBorder(F, r, r, r, r, cv2.BORDER_REPLICATE)
        N = np.nan_to_num(cv2.matchTemplate(G, T, cv2.TM_CCOEFF_NORMED, mask=M), nan=0, posinf=0, neginf=0); yy, xx = np.mgrid[0:N.shape[0], 0:N.shape[1]]; d = np.min([np.hypot(xx + X0 - a, yy + Y0 - b) for a, b in centres], 0)
        W = np.where(d <= rad, N - .25 * (d / soft) ** 2 / (1 + (d / soft) ** 2), -9); b, a = divmod(int(W.argmax()), W.shape[1])
        if W[b, a] < -1 or (best and W[b, a] <= best[0]): continue
        sub = lambda l, c, h: float(np.clip(.5 * (l - h) / (l - 2 * c + h), -.5, .5)) if l - 2 * c + h < 0 else 0.
        fx = sub(N[b, a - 1], N[b, a], N[b, a + 1]) if 0 < a < N.shape[1] - 1 else 0; fy = sub(N[b - 1, a], N[b, a], N[b + 1, a]) if 0 < b < N.shape[0] - 1 else 0
        w = G[b:b + 2 * r + 1, a:a + 2 * r + 1]; In = float((w * T).sum() / T.sum()); Q = M * (1 - T); best = (float(W[b, a]), a + X0 + fx, b + Y0 + fy, float(N[b, a]), In - float((w * Q).sum() / Q.sum()), L, math.atan2(vy, vx))
    return best and best[1:]


def exposure(runs, tf):
    """Share of the frame time that the shutter is open, read from the streaks: (long - short axis) / speed."""
    q = []
    for r in runs:
        k = sorted(r)
        for a, b, c in zip(k, k[1:], k[2:]):
            v = math.hypot(r[c][0] - r[a][0], r[c][1] - r[a][1]) / (tf[c] - tf[a])
            if c - a == 2 and r[b][6] and v > 1.2 * r[b][3]: q.append((v / r[b][3], (r[b][4] - r[b][3]) / v))
    fast = [e for s, e in q if s > 2.2]; q = fast if len(fast) >= 5 else [e for _, e in q]             # a long streak tells it best
    return float(np.clip(np.median(q), .02, 1)) if len(q) >= 5 else .4


def snap(clip, runs, look, faint=False):
    """Fit the ball's shape at every place of every run, in the gaps of a run, and past its two ends. faint: a far ball may be pale.
    Returns runs {frame: (x, y, D, match, contrast, L, ang, found)}; found: 0 from the coarse search, 1 guided."""
    how = lambda D: either if faint and D < PALE_D * clip.wide / 3840 else ballness; expo = exposure(runs, clip.tf); tf = clip.tf; out = []; nb = frames(.05, clip.dt, 2); wide = frames(.13, clip.dt, 2)
    for run in runs:
        own = own_look(clip, run, look); ks = np.array(sorted(run)); mi = np.array([run[k][3] if run[k][6] else np.nan for k in ks])
        def size(i):
            w = mi[np.abs(ks - i) <= wide]; w = w[~np.isnan(w)]
            if not len(w): w = mi[~np.isnan(mi)]
            return float(np.median(w)) if len(w) else float(np.median([run[k][3] for k in ks]))
        P = {int(k): (run[k][0], run[k][1], size(k), .5, .5, 0, 0, 0) for k in ks}
        for turn in range(2):
            new = {}
            for i in range(min(P), max(P) + 1):
                D = size(i); bef = [k for k in range(i - nb, i) if k in P]; aft = [k for k in range(i + 1, i + nb + 1) if k in P]; pr, vs = [], []
                for q in (bef[::-1], aft):
                    if len(q) >= 2: h = tf[q[0]] - tf[q[1]]; v = ((P[q[0]][0] - P[q[1]][0]) / h, (P[q[0]][1] - P[q[1]][1]) / h); pr.append((P[q[0]][0] + v[0] * (tf[i] - tf[q[0]]), P[q[0]][1] + v[1] * (tf[i] - tf[q[0]]))); vs.append(v)
                if bef and aft: a, b = bef[-1], aft[0]; h = tf[b] - tf[a]; v = ((P[b][0] - P[a][0]) / h, (P[b][1] - P[a][1]) / h); pr.append((P[a][0] + v[0] * (tf[i] - tf[a]), P[a][1] + v[1] * (tf[i] - tf[a]))); vs.append(v)
                sp = max([math.hypot(*v) for v in vs], default=0); cs = ([P[i][:2]] if i in P else []) + pr; m = fit(clip, i, cs, max(3., .45 * D + .08 * sp), D, vs or [(0, 0)], own, expo, max(3., .5 * D), how(D))
                if m and m[2] > .45 and m[3] > .12: new[i] = (m[0], m[1], D, m[2], m[3], m[4], m[5], 0 if i in run else 1)
            if len(new) < 2: break
            P = new
        if len(P) < 3: continue
        for way in (1, -1):                                       # past the ends, one frame at a time
            miss = 0; i = (max(P) if way > 0 else min(P))
            while miss < nb:
                i += way
                if not 0 <= i < clip.n: break
                q = sorted((k for k in P if 0 < (i - k) * way <= frames(.12, clip.dt, 5) + miss), key=lambda k: -k * way)[:max(6, frames(.1, clip.dt))]
                if len(q) < 3: break
                t = np.array([tf[k] - tf[i] for k in q]); dg = 2 if len(q) >= 5 else 1; cx, cy = np.polyfit(t, [P[k][0] for k in q], dg), np.polyfit(t, [P[k][1] for k in q], dg); D = P[q[0]][2]; v = (cx[-2], cy[-2])
                m = fit(clip, i, [(cx[-1], cy[-1])], max(3., .4 * D) * (1 + .4 * miss) + .05 * math.hypot(*v), D, [v], own, expo, max(3., .5 * D), how(D))
                if m and m[2] > .6 and m[3] > .18: P[i] = (m[0], m[1], D, m[2], m[3], m[4], m[5], 1); miss = 0
                else: miss += 1
        out.append(dict(sorted(P.items())))
    return out, expo


# ---------------------------------------------------------------- flights in the pictures
def spots_of(clip, p, ks=None):
    """(t, uv in the frame, D) of the places p {frame: (x, y, D, ...)}, as the flight fits want them."""
    ks = sorted(p) if ks is None else ks; return clip.T[ks], np.array([p[k][:2] for k in ks]) + (clip.x0, clip.y0), np.array([p[k][2] for k in ks])


def flights_of(cam, clip, run):
    """Cut a run in flights and check each: list of dict(ks, F, ok, why). ok: True = a ball in the air, False = not a
    ball in play, None = too short to tell."""
    if len(run) < 3: return []
    k = sorted(run); t, uv, D = spots_of(clip, run); out = []
    for i, j in Flights(cam, t, uv, D, clip.dt).split():
        ks = k[i:j]
        if j - i < 4: out.append(dict(ks=ks, F=None, ok=None, why='short')); continue
        F, why, fall = flight_test(cam, t[i:j], uv[i:j], D[i:j]); cut = rescue(cam, t[i:j], uv[i:j], D[i:j]) if why and j - i >= 10 else None
        if not cut: out.append(dict(ks=ks, F=F, ok=not why, why=why, pull=fall)); continue
        a, b, F_, fall_, sure = cut
        for x, y in ((0, a), (a, b), (b, j - i)):
            if y > x: out.append(dict(ks=ks[x:y], F=F_ if x == a and sure else None, ok=(bool(sure) or None) if x == a else False, why='' if x == a else why, pull=fall_ if x == a else fall, few=x == a and sure == 'few'))
    return out


FEW_ODDS = 1.       # log-odds that such a piece needs to be the ball (balls: 2.3 and more; a yellow grip, a ball in a hand: .2 to .6)
FEW_WAY = 3.        # ball sizes: the way of a piece that is cut from a few places at its end (the far ball that falls out of a hand: 5; a shoe, a ball on the floor: 0 to 1.3)


def rescue(cam, t, uv, D):
    """A stretch that is no flight as a whole can be a flight that goes over into something else (the ball is lost and the
    path runs on along an arm). The longest piece from one of its ends that clearly falls; or else one that may fall while the
    rest does not, then it is left for the next search: (start, end, flight, fall, clear) or None. When the rest is
    only a few places (the hand that the ball came out of), it can not show if it falls: then the piece needs no more than
    a whole stretch does, to be a flight, but it must go somewhere (a shoe or a ball that lies there does not): clear = 'few'."""
    n = len(t); best = maybe = few = None; cuts = sorted({int(round(x)) for x in np.linspace(6, n - 3, 9)})
    for a, b in [(0, m) for m in cuts] + [(n - m, n) for m in cuts]:
        if best and b - a <= best[1] - best[0]: continue
        F, why, (g, sd) = flight_test(cam, t[a:b], uv[a:b], D[a:b])
        if not why and -17 < g and g + 1.5 * sd < -4 and F.rms < 1.5 + .04 * float(np.mean(D[a:b])): best = (a, b, F, (g, sd), True)
        elif not why and n - b + a < 6 and F.rms < 1.2 + .03 * float(np.mean(D[a:b])) and np.hypot(*(uv[b - 1] - uv[a])) > FEW_WAY * float(np.mean(D[a:b])): few = few if few and b - a <= few[1] - few[0] else (a, b, F, (g, sd), 'few')
        elif not why and g - sd > -17 and F.rms < 1.2 + .03 * float(np.mean(D[a:b])) and n - b + a >= 4 and (not maybe or b - a > maybe[1] - maybe[0]):
            x, y = (b, n) if a == 0 else (0, a); g2, s2, _ = pull(cam, t[x:y], uv[x:y], D[x:y])
            if g2 - 1.5 * s2 > -5: maybe = (a, b, F, (g, sd), False)
    return best or few or maybe


def threads(clip, C, least):
    """Rows of sightings that go on smoothly, one step after the other, each as long as it goes: [{frame: candidate}]. The
    best path is one for the whole clip and can leave the ball for an arm; a thread knows only its own ball."""
    tf, dt = clip.tf, clip.dt; n = len(C); XY = [np.array([c[:2] for c in r]).reshape(-1, 2) for r in C]; lD = [np.log([c[3] for c in r]) for r in C]; used = set(); out = []; blink = frames(.05, dt, 2); mem = frames(.1, dt, 5)
    for i in range(n - least):
        for a, p in enumerate(C[i]):
            if not len(C[i + 1]): break
            h = tf[i + 1] - tf[i]
            for b in np.flatnonzero((np.hypot(*(XY[i + 1] - p[:2]).T) < reach(p[3], dt) * h) & (np.abs(lD[i + 1] - lD[i][a]) < .5)):
                if (i, a, i + 1, int(b)) in used: continue
                w = [(i, a), (i + 1, int(b))]; k = i + 2; miss = 0
                while k < n and miss <= blink:
                    q = w[-mem:]; t = np.array([tf[x] for x, _ in q]) - tf[k]; xy = np.array([XY[x][y] for x, y in q]); d = float(np.exp(np.median([lD[x][y] for x, y in q]))); M = np.vander(t, 3 if len(q) >= 5 else 2); at = np.linalg.lstsq(M, xy, rcond=None)[0][-1]; v = float(np.hypot(*(xy[-1] - xy[-2]))) / (t[-1] - t[-2]); tol = 2 + .1 * d + (10 * dt * dt / BALL_D * d + 4 * dt * v) * (1 if len(q) >= 5 else 2) * (1 + miss)
                    if len(XY[k]): e = np.hypot(*(XY[k] - at).T) + 9e9 * (np.abs(lD[k] - math.log(d)) > .6); j = int(e.argmin())
                    if len(XY[k]) and e[j] < tol: w.append((k, j)); used.add((*w[-2], *w[-1])); miss = 0
                    else: miss += 1
                    k += 1
                if len(w) >= least and np.hypot(*np.ptp([XY[x][y] for x, y in w], 0)) > np.exp(np.median([lD[x][y] for x, y in w])): out.append(w)
    keep = []; have = {}
    for w in sorted(out, key=lambda w: -sum(C[x][y][2] for x, y in w)):          # a thread that is mostly part of a better one says nothing new
        if max(np.bincount([q for z in w for q in have.get(z, [])] or [0])) > .6 * len(w): continue
        for z in w: have.setdefault(z, []).append(len(keep))
        keep.append({x: C[x][y] for x, y in w})
    return keep


def pool(clip, cam, C, look, turns=6):
    """Every flight that the candidates allow, not only those on the best path: what a path used is taken out and the next
    best path is searched; and each thread is tried. -> (flights, share of the time that the shutter is open). Then once
    more with the spots that only a pale far ball shows: the first round never loses a flight to them."""
    out, expo = _pool(clip, cam, [[c for c in r if c[6] != 2] for r in C], look, turns)
    if any(c[6] == 2 for r in C for c in r): out += [dict(f, faint=True) for f in _pool(clip, cam, C, look, 3, True)[0]]
    return out, expo


def _pool(clip, cam, C, look, turns, faint=False):
    C = [list(c) for c in C]; out = []; expo = None; lone = threads(clip, C, frames(.08, clip.dt, 5))
    for turn in range(turns):
        runs, e = snap(clip, path(clip, C), look, faint); expo = e if expo is None else expo; n = 0
        for r in runs:
            for f in flights_of(cam, clip, r):
                if f['F'] is not None and f['ok'] is not False: f['run'] = r; out.append(f)
                for k in f['ks']: q = len(C[k]); C[k] = [c for c in C[k] if math.hypot(c[0] - r[k][0], c[1] - r[k][1]) > max(4, r[k][2])]; n += q - len(C[k])
        if not n: break
    for r in snap(clip, sorted(lone, key=min), look, faint)[0]:
        out += [dict(f, run=r) for f in flights_of(cam, clip, r) if f['F'] is not None and f['ok'] is not False]
    return out, expo


def rides(clip, run, look):
    """How much of what lies round a thing moves WITH it. A ball in the air goes alone: the picture round it stays. A hand
    or a racket goes along with a ball that is held and with a grip that looks like one. Two pictures of the run at a time:
    is the ring round the thing explained better by the ring round its place in the other picture, or by what was here before?
    -1 (all stays) .. 1 (all goes along), for the two eighths of the ring that go along most (an arm is on one side only).
    None: not enough picture round it to tell."""
    ks = sorted(run); out = []; ang = lambda q, a, b: np.hypot(np.maximum(np.abs(a * math.cos(q[6]) + b * math.sin(q[6])) - q[5] / 2, 0), b * math.cos(q[6]) - a * math.sin(q[6]))
    for k in (ks[i] for i in np.unique(np.linspace(0, len(ks) - 1, min(12, len(ks))).round().astype(int))):
        x, y, D = run[k][:3]; best = (0., None)
        for j in ks:                                          # the other picture: soon after, and the thing is somewhere else
            if j <= k or clip.T[j] - clip.T[k] > .2: continue
            best = max(best, (math.hypot(run[j][0] - x, run[j][1] - y), j), key=lambda q: q[0])
            if best[0] >= max(5, .8 * D): break
        if best[0] < 3: continue
        q = run[best[1]]; j = best[1]; w = max(4., .45 * D); dx, dy = int(round(q[0] - x)), int(round(q[1] - y)); r = int(D / 2 + 4 + max(run[k][5], q[5]) / 2 + w); n = 2 * r + 2; X0, Y0 = (int(x) - r) & ~1, (int(y) - r) & ~1; ex, ey = (X0 + dx) & ~1, (Y0 + dy) & ~1
        if min(X0, Y0, ex, ey) < 0 or max(X0, ex) + n + 2 > clip.W or max(Y0, ey) + n + 2 > clip.H: continue
        F = [a.astype(np.float32) for a in clip.cut(k, X0, Y0, X0 + n, Y0 + n)]; stay = [a.astype(np.float32) for a in clip.cut(j, X0, Y0, X0 + n, Y0 + n)]; ox, oy = X0 + dx - ex, Y0 + dy - ey; go = [a[oy:oy + n, ox:ox + n].astype(np.float32) for a in clip.cut(j, ex, ey, ex + n + 2, ey + n + 2)]
        a, b = change(F, go), change(F, stay); yy, xx = np.mgrid[0:n, 0:n]; u, v = xx + X0 - x, yy + Y0 - y; d = np.maximum(ang(run[k], u, v), ang(q, u, v)); ring = (d > D / 2 + 1.5) & (d < D / 2 + 1.5 + w); free = ang(q, xx + X0 - q[0], yy + Y0 - q[1]) > D / 2 + 2          # free: not where the thing itself is in the other picture
        part = ((np.arctan2(v, u) + math.pi) / (2 * math.pi) * 8).astype(int) % 8; row = np.full(8, np.nan)
        for e in range(8):
            z = ring & (part == e); f = z & free
            if z.sum() >= 5 and f.sum() >= .4 * z.sum(): g, s = float(np.median(a[f])), float(np.median(b[f])); row[e] = (s - g) / (s + g + look.floor)
        out.append(row)
    if not out: return None
    out = np.array(out); m = [float(np.mean(c[~np.isnan(c)])) for c in out.T if (~np.isnan(c)).any()]; return float(np.mean(sorted(m)[-2:])) if len(m) >= 3 else None


def marks(clip, cam, f, look):
    """What tells a ball from a hand, a shoe or a cap, for one flight: match with the ball's shape, left-over error in noise,
    odds that it falls, way in ball sizes, time (s), its colour against the ball's colour of this film: brightness (log),
    share of the colour, hue off (chroma levels), its size at 3840 wide, how much of its surroundings goes along (rides), and
    how far it went from the background towards the ball's colour, 0 when it went another way (mixed)."""
    r, ks, F = f['run'], f['ks'], f['F']; D = np.array([r[k][2] for k in ks]); a, sd = f['pull'][:2]
    own = [c for c in (heart(clip, k, *r[k][:3]) for k in ks) if c]; own = np.median(np.array(own), 0) if own else np.array([look.col[0], 128., 128.]); c = own[1:] - 128; s = max(look.sat, 9.); x, y = look.c / max(look.sat, 1e-6)          # no heart to be seen: no colour is claimed
    return [float(np.mean([r[k][3] for k in ks])), float(np.sqrt(np.mean((F.err / B.noise(F.D)) ** 2))), float(np.clip((a * a - (a + 9.81) ** 2) / (2 * sd * sd), -6, 6)), float(np.hypot(*np.diff(F.uv(F.t[[0, -1]]), axis=0)[0])) / float(D.mean()), len(ks) * clip.dt,
            math.log(max(own[0], 1) / look.col[0]), float((c[0] * x + c[1] * y) / s), float(c[1] * x - c[0] * y), float(D.mean()) / lens(cam).size[0] * 3840, rides(clip, {k: r[k] for k in ks}, look), float(np.median([mixed(clip, k, *r[k][:3], look) for k in ks[::max(1, len(ks) // 12)]]))]


def mixed(clip, k, x, y, D, look):
    """The colour at the heart of a thing, as a mix of what is behind it and the ball's colour: the share of the ball, less
    what does not lie on the way between the two (skin, a white line). A pale far ball, or one behind the net, still is such a mix."""
    a = heart(clip, k, x, y, D); b = a and heart(clip, k, x, y, D, True)
    if not b: return 0.
    m, off = blend(a, b, look.col); return max(0., min(m, 1.) * (1 - off / OFF_MIX))


def blend(a, b, ball):
    """The colour a as a mix of the background b and the ball's colour: (share of the ball, how far off the way between them, as a share of that way)."""
    w = np.array([1, 2, 2.]); d, q = (np.array(a) - b) * w, (np.array(ball) - b) * w; m = float(d @ q / max(q @ q, 900.)); return m, float(np.linalg.norm(d - m * q)) / max(float(np.linalg.norm(q)), 40.)


BALL_W = (3.284, -.68, .115, 3.378, .566, -.832, 4.394, -2.62, -4.74, -5.352)          # log-odds "ball, not a limb" of a flight from its marks: a logistic fit on the flights of three films, 568 of a ball and 1414 of something else (see the report)
MIXED = .35         # a far thing that went this share of the way from its background to the ball's colour has the ball's colour
PALE_RIDE = -.1     # pale colour speaks for a ball only when its surroundings do not go along at all: rides() is under this for 19 of 20 far balls and for no white shoe
PALE_ODDS = 1.      # log-odds that a flight of pale spots needs (white shoes of the next court: up to .9)
OFF_MIX = .6        # a colour this far off the way from background to ball (as a share of that way) is no mix of the two
RIDE_NO = .5        # a thing whose surroundings go along this much is carried: never a ball in the air
OPEN_ODDS = 1.      # no flight is surer than this (a chance of .73) when rides cannot tell whether it is carried: the gate was not applied
RIDE_ASK = .2       # what is taken where rides cannot be told: more than a free ball has
ODDS_MIN = 0.       # a flight below these log-odds is left out
MEETS = 1.          # log-odds more for each side at which a flight touches a sure one in the picture (a contact)


def alone(m): return m[9] is not None and m[9] <= PALE_RIDE


def clearly(f, m, dt):
    """Is this flight of the second round (pale spots) clear enough? White shoes and caps pass by there too: so it must be
    long enough, far away, and go alone."""
    return len(f['ks']) >= frames(.13, dt, 5) and m[8] < PALE_D and alone(m) and f['odds'] >= PALE_ODDS


def odds(m):
    """Log-odds that a flight with these marks is the ball. A small ball looks pale, a near one has more colour than the
    film's ball colour (which comes from balls of every size): the share of the colour is held against what its size lets expect."""
    ride = RIDE_ASK if m[9] is None else m[9]; share = min(max(m[6], 0) / min(max(m[8] / 22, .25), .9), 1.2); mix = min(m[10] / MIXED, 1.) if m[8] < PALE_D and alone(m) else 0.          # far away the light takes the colour: then the way from the background to it counts
    b = [m[0], min(m[1], 5), m[2] / 6, min(m[3], 20) / 20, min(m[4], .5) * 2, min(abs(m[5]), .8), max(share, mix), min((1 - .7 * mix) * abs(m[7]) / max(1, m[6]), 20) / 10, min(max(ride, -.3), .7), 1.]; return float(np.dot(BALL_W, b)) if ride < RIDE_NO else -99.


OUT_SD = 1.5        # a flight this many of its own errors outside the court belongs to another court (568 flights of the ball in play: 0.9 at the most; the ball of the next court: 1.3 to 3.5)


def follows(a, b):
    """Can one ball fly a and then b? In the time between them it goes V_MAX at the most. The depth of each comes from the
    ball's size and is SIZE_SD off: three times that is allowed, but only along the line of sight. Across it the picture
    knows the place to a pixel: both ends are at least as far away as the nearer of the two can be, so the ball went at
    least that distance times the angle between the two rays."""
    A, C = a['F'], b['F']; ta, tb = A.t.max(), C.t.min(); p, q = A.at(ta)[0][0], C.at(tb)[0][0]; za, zb = A.depth(ta)[0], C.depth(tb)[0]; way = V_MAX * abs(tb - ta)
    if np.linalg.norm(p - q) > way + 1 + 3 * B.SIZE_SD * math.hypot(za, zb): return False
    p, q = p - A.L.C, q - A.L.C; near = (1 - 3 * B.SIZE_SD) * min(za, zb); angle = math.atan2(float(np.linalg.norm(np.cross(p, q))), float(p @ q))
    return near * math.sin(min(angle, math.pi / 2)) <= way + near / A.L.f * 3 * math.hypot(B.noise(A.D[A.t.argmax()]), B.noise(C.D[C.t.argmin()]))


SLOW_OUT = 3.       # m/s across the line of sight: what somebody behind the glass gives a ball that he tosses up in his hands (3 m/s is .46 m high). A ball that has come over a wall is faster: from 3 m high it falls with 7 m/s


def idle(f):
    """Does this flight stand outside the walls, by its place AND by the size of the ball alone, and hardly move? That is the
    ball of somebody who sits behind the glass, unless a flight of the match ball leads to it (track asks that). beyond()
    alone does not see it: at the far end the depth is known to 3 m."""
    F = f['F']; L = F.L; P = F.at(F.t)[0]; z = L.xy(P)[2]; Q = L.C + (P - L.C) * (L.f * BALL_D / np.maximum(2., F.D - EDGE) / z)[:, None]; out = lambda P: np.median(np.concatenate([-P[:, :2], P[:, :2] - (10., 20.)], 1), 0)
    v = np.hypot(*((F.uv(F.t + .005) - F.uv(F.t - .005)) / .01).T) * z / L.f; return bool(np.any(np.minimum(out(P), out(Q)) > 0) and v.max() < SLOW_OUT)


HELD = .2           # a thing whose surroundings go along this much, that has all other marks of the ball, is a ball in a hand ...
HELD_GAP = .12      # s: ... when a flight of the ball starts or ends beside it, this near in time


def held_by(clip, fl, out):
    """The ball in a hand, before a serve or after a catch: what looks like the ball but goes along with its surroundings,
    right where a flight of the ball starts or ends in the picture. Without such a flight a yellow grip looks the same: then
    nothing is said. -> {frame: (x, y, D, match, contrast, L, ang, 4)}."""
    ends = [(f['ks'][q], f['run'][f['ks'][q]], way) for f in out for q, way in ((0, -1), (-1, 1))]; got = {}; busy = {k for f in out for k in range(f['ks'][0], f['ks'][-1] + 1)}; todo = sorted((f for f in fl if f['held'] > 0), key=lambda f: -len(f['ks'])); n = -1
    while n != len(got):
        n = len(got)
        for f in todo:
            ks = [k for k in f['ks'] if k not in busy and k not in got]
            if len(ks) < 3: continue
            for k0, p, way in ends:
                k = min(ks, key=lambda k: abs(k - k0)); q = f['run'][k]
                if (k - k0) * way > 0 and abs(clip.T[k] - clip.T[k0]) < HELD_GAP and math.hypot(q[0] - p[0], q[1] - p[1]) < 1.5 * q[2] + reach(q[2], clip.dt) * .15 * abs(k - k0):
                    got.update({k: (*f['run'][k][:7], 4) for k in ks if (k - k0) * way > 0}); e = max(ks, key=lambda k: abs(k - k0)); ends.append((e, f['run'][e], way)); break
    return got


def track(clip, cam, C, look, log=None, held=None):
    """Coarse candidates -> the flights of the one ball: from all flights that there are, the surest first, those that take
    no time that is taken and that one ball can fly one after the other. held: a dict that takes the places in a hand."""
    fl, expo = pool(clip, cam, C, look); out = []
    for f in fl: m = marks(clip, cam, f, look); inside = B.beyond(f['F'], cam) < OUT_SD; f['ride'] = m[9]; f['odds'] = odds(m) if inside else -99.; f['held'] = odds([*m[:9], 0., *m[10:]]) if inside and (m[9] or 0) > HELD and not f.get('few') else -99.; f['odds'] = f['odds'] if (not f.get('faint') or clearly(f, m, clip.dt)) and (not f.get('few') or f['odds'] > FEW_ODDS) else -99.
    def meets(a, b): lo, hi = float(a['F'].t.max()), float(b['F'].t.min()); return hi - lo < .1 and meet(a['F'], b['F'], min(lo, hi) - clip.dt, max(lo, hi) + clip.dt)[1] < 3 + .15 * float(a['F'].D[-1])
    for f in fl: f['idle'] = f['odds'] > -99. and idle(f)
    for f in sorted(fl, key=lambda f: (f['idle'], -f['odds'] * len(f['ks']) if f['odds'] > 0 else -f['odds'])):
        if f['odds'] < ODDS_MIN - 2 * MEETS: continue
        ks = [k for k in f['ks'] if not any(g['ks'][0] <= k <= g['ks'][-1] for g in out)]
        if len(ks) < 4 or len(ks) < .5 * len(f['ks']): continue
        if len(ks) < len(f['ks']): cuts = [i for i in range(1, len(ks)) if any(ks[i - 1] < g['ks'][0] < ks[i] for g in out)]; ks = max((ks[a:b] for a, b in zip([0] + cuts, cuts + [len(ks)])), key=len)
        if len(ks) < 4: continue
        g = dict(f, ks=ks, odds=f['odds'] if f['ride'] is not None else min(f['odds'], OPEN_ODDS)); g['F'] = f['F'] if ks == f['ks'] else Flight(cam, *spots_of(clip, f['run'], ks)); bef = max((h for h in out if h['ks'][-1] < ks[0]), key=lambda h: h['ks'][-1], default=None); aft = min((h for h in out if h['ks'][0] > ks[-1]), key=lambda h: h['ks'][0], default=None)
        if (bef and not follows(bef, g)) or (aft and not follows(g, aft)): continue
        if f['idle'] and not (bef and meets(bef, g) or aft and meets(g, aft)): continue          # a slow ball outside: only when the ball of the court goes there or comes from there
        if f['odds'] < ODDS_MIN and f['odds'] + MEETS * (bool(bef and meets(bef, g)) + bool(aft and meets(g, aft))) < ODDS_MIN: continue
        out.append(g)
        if log is not None: log.append((ks[0], ks[-1], len(ks), round(f['odds'], 2)))
    if held is not None: held.update(held_by(clip, fl, out))
    return sorted(out, key=lambda f: f['ks'][0]), expo


def field(clip, k, x, y, rad, D, vel, look, expo):
    """The match with the ball's shape at every place within rad px of (x, y): (map, x of column 0, y of row 0). A place
    without real contrast reads 0."""
    L = streak(D, vel, expo, clip.dt); T, M = capsule(D, L, math.atan2(vel[1], vel[0])); r = T.shape[0] // 2; p = patch(clip, k, x, y, int(rad) + r + 2)
    if p is None: return None
    out = None; Q = M * (1 - T)
    for how, least in ((ballness, .12), (matte, .08)):
        G_ = cv2.copyMakeBorder(how(p[0], p[1], look).astype(np.float32), r, r, r, r, cv2.BORDER_REPLICATE); N = np.nan_to_num(cv2.matchTemplate(G_, T, cv2.TM_CCOEFF_NORMED, mask=M), nan=0, posinf=0, neginf=0)
        con = cv2.matchTemplate(G_, (T / T.sum() - Q / Q.sum()).astype(np.float32), cv2.TM_CCORR); N = np.where(con > least, N, 0); out = N if out is None else np.maximum(out, N)
    return out, p[2], p[3]


def ball_px(L, z, ds): return L.f * BALL_D / float(np.clip(z, L.near, 1.3 * L.far)) * ds + EDGE


def turn(clip, cam, f, Bf, k1, expo, layout):
    """The flight f ends and the ball is lost: try every moment and surface for the contact, follow the ball that leaves
    it, and count how many frames show a ball there. Bf: the next flight or None (then a plain bounce tells the way).
    k1: first frame that is taken. Returns (surface, time, {frame: ('before'|'after', x, y, match)}, score) or None."""
    A = f['F']; L = lens(cam); dt = clip.dt; k0 = max(f['p']); K = list(range(k0 + 1, min(k0 + frames(.4, dt, 3), k1, clip.n))); T = clip.T; hyp = []
    if len(K) < 2: return None
    tbs = np.arange(T[k0], T[K[-1]], min(dt / 4, .005)); P_, V_ = A.at(tbs); sd = np.sqrt(np.diagonal(A.cov_at(tbs), axis1=1, axis2=2)); W_ = B.turns(V_)
    for name, (ax, at, M, _) in W_.items():                    # the surface must be within three errors of the flight
        ok = (np.abs(P_[:, ax] - at) < np.minimum(3 * sd[:, ax] + .3, 3.5)) & ((V_[:, ax] < 0) if ax == 2 or at < 5 else (V_[:, ax] > 0))
        if ax < 2: g, m = B.panels(layout, name.split()[1], P_, np.minimum(sd[:, :3], 1.)); ok &= (g if name[0] == 'g' else m) > .2
        hyp += [(name, float(tbs[q]), P_[q], M @ V_[q]) for q in np.flatnonzero(ok)]
    if Bf is not None: d = np.hypot(*(A.uv(tbs) - Bf.uv(tbs)).T); hyp += [('next', float(tbs[q]), None, None) for q in np.flatnonzero(d < 4)]
    if not hyp: return None
    way = np.full((len(hyp), len(K), 2), np.nan); tk = T[K]; pre = A.uv(tk); nxt = Bf.uv(tk) if Bf is not None else None
    for h, (name, tb, P, V) in enumerate(hyp):
        s = tk - tb; aft = s > 0; way[h] = pre
        if name == 'next': way[h][aft] = nxt[aft]
        elif aft.any(): u, v, *_ = L.xy(P + V * s[aft, None] + B.G * s[aft, None] ** 2 / 2); way[h][aft] = np.stack([u, v], 1)
    val = np.zeros((len(hyp), len(K))); pos = np.zeros((len(hyp), len(K), 2)); z = A.depth(tk); step = A.uv(tk + dt) - pre
    for q, k in enumerate(K):
        w = way[:, q] - (clip.x0, clip.y0); c = np.median(w, 0); D = ball_px(L, z[q], f['ds']); far = max(20., min(8 * D, clip.W / 12)); w = np.clip(w, c - far, c + far); lo, hi = w.min(0), w.max(0); m = field(clip, k, *((lo + hi) / 2), float((hi - lo).max()) / 2 + 5, D, tuple(step[q] * .7), f['look'], expo)
        if m is None: continue
        N, X0, Y0 = m; r = 2 + (tk[q] - T[k0] > .06); big = cv2.dilate(N, np.ones((2 * r + 1, 2 * r + 1))); xi = np.round(w[:, 0] - X0).astype(int); yi = np.round(w[:, 1] - Y0).astype(int); ok = (xi >= 0) & (yi >= 0) & (xi < N.shape[1]) & (yi < N.shape[0]); val[ok, q] = big[yi[ok], xi[ok]]
        for h in np.nonzero(ok)[0]: y0, x0 = max(0, yi[h] - r), max(0, xi[h] - r); w_ = N[y0:yi[h] + r + 1, x0:xi[h] + r + 1]; b, a = divmod(int(w_.argmax()), w_.shape[1]); pos[h, q] = (x0 + a + X0, y0 + b + Y0)
    score = np.clip(val - .5, -.06, .4); tot = np.array([max(np.cumsum(score[h])[max(0, int(np.searchsorted(tk, hyp[h][1]))):].max(initial=-9), -9) for h in range(len(hyp))]); h = int(tot.argmax()); name, tb = hyp[h][:2]
    same = [i for i in range(len(hyp)) if tot[i] > tot[h] - .03 and hyp[i][0] == name and abs(hyp[i][1] - tb) < 2.5 * dt]; tb = float(np.mean([hyp[i][1] for i in same])); seen = {k: ('before' if tk[q] <= hyp[h][1] else 'after', *pos[h, q], float(val[h, q])) for q, k in enumerate(K) if val[h, q] > .55 and q <= int(np.cumsum(score[h]).argmax())}
    if not seen or name != 'next' and (not any(v[0] == 'after' for v in seen.values()) or len(seen) < 3): return None     # one frame after the contact is enough only when the way to it was seen too
    return name, tb, seen, float(tot[h])


HELD_RIDE, HELD_V = .3, 5.      # at the end of a flight: surroundings that go along this much, at under this speed (m/s in the picture's plane), for .1 s


def in_hand(clip, p, look):
    """The places of p at its start and its end where the ball is still, or already, in a hand: it goes slowly, and the
    picture round it goes along. (A racket that has just hit goes along too: that is over in less than .1 s.)"""
    ks = sorted(p); out = []; least = frames(.1, clip.dt, 4)
    for way in (1, -1):
        q = ks[::way]; n = 0
        while n + 3 < len(q):
            w = sorted(q[max(0, n - 3):n + 4]); r = rides(clip, {k: p[k] for k in w}, look); v = math.hypot(p[w[-1]][0] - p[w[0]][0], p[w[-1]][1] - p[w[0]][1]) / (clip.T[w[-1]] - clip.T[w[0]]) * BALL_D / p[q[n]][2]
            if v > HELD_V or r is None or r < HELD_RIDE: break
            n += 1
        if n >= least: out += q[:n]
    return sorted(set(out))                                    # a short flight can be in the hand from both ends


END_OFF, END_MIX = .4, .6      # a last place whose colour is this far off the way from background to ball, and that went less than this share of the way, is not the ball (skin, a shoe) ...
END_PX = 7.5 / 3840 # ... unless it is this near (a share of the picture's width) to where the flight without its last places leads (right places on dev whose colour is off: up to 6.7 px; a place counts as wrong from 15 px on)


def ends_right(clip, f, cam=None, like=None):
    """The first and last places of a flight, whatever search gave them: at a racket contact the hand is beside the ball, and
    its shape can fit as well. What has not the colour that this ball has in this flight goes, unless the way of the ball
    leads to it: a small ball loses its colour in blur, a hand stands beside the way. The way: the other places of the flight.
    like: the flight before a contact, when f is the few places after it. It tells the colour, and the ball is no farther
    from the contact than its speed before allows (floor and glass give back less)."""
    own = [c for c in (heart(clip, k, *v[:3]) for k, v in (like or f)['p'].items() if v[7] == 0) if c]
    if len(own) < 3: return
    own = np.median(np.array(own), 0)
    for last in (max, min):
        ks = sorted(f['p'], reverse=last is max)[:3]; fit = None
        for k in ks:
            v = f['p'][k]; a = heart(clip, k, *v[:3]); b = a and heart(clip, k, *v[:3], True); m, off = blend(a, b, own) if b else (1., 0.)
            if off <= END_OFF or m >= END_MIX: break
            if cam:
                near = max(END_PX * lens(cam).size[0], .4 * v[2]); at = (v[0] + clip.x0, v[1] + clip.y0)
                if like: q = [f['t_from']]; V = like['F'].at(q)[1][0]; way = like['F'].uv(q)[0]; near += float(np.linalg.norm(V)) * max(0., clip.T[k] - q[0]) * lens(cam).f / like['F'].depth(q)[0]
                else:
                    if fit is None: g = [j for j in sorted(f['p'], key=lambda j: abs(j - k)) if j not in ks][:40]; fit = Flight(cam, *spots_of(clip, f['p'], sorted(g))) if len(g) >= 6 else False
                    way = fit.uv(clip.T[k])[0] if fit else None
                if way is not None and math.hypot(way[0] - at[0], way[1] - at[1]) < near: break
            f['p'].pop(k)


BLINK = ((.35, .5), (.06, .05))        # match and contrast that are enough (ball's shape, moving matte) in a gap of one or two frames: the places on both sides leave no doubt where to look


def guided(clip, cam, fl, expo, look, layout=B.LAYOUT, log=None, held=None):
    """Look again, in native pixels, where the flights say that the ball must be. fl: flights in time order.
    Returns the flights with .p = {frame: (x, y, D, match, contrast, L, ang, found)} filled, and refitted."""
    L = lens(cam); T, dt = clip.T, clip.dt; off = np.array([clip.x0, clip.y0]); lost_n = frames(.05, dt, 2); fl = sorted([dict(f) for f in fl if f['F'] is not None], key=lambda f: f['ks'][0])
    for a, b in zip(fl, fl[1:]):                              # one ball: two flights can not share frames
        both = set(a['ks']) & set(b['ks'])
        if both: w = a if len(a['ks']) < len(b['ks']) else b; w['ks'] = [k for k in w['ks'] if k not in both]
    fl = [f for f in fl if len(f['ks']) >= 4]
    for f in fl: f['p'] = {k: f['run'][k] for k in f['ks']}; f['look'] = own_look(clip, {k: (v[0], v[1], 0, 0, 0, 0, 1) for k, v in f['p'].items() if v[3] > .75}, look)
    def refit(f):
        for _ in range(2):
            ks = sorted(f['p']); f['F'] = Flight(cam, *spots_of(clip, f['p'])); out = [k for k, e in zip(ks, f['F'].err) if e > max(4, .3 * f['p'][k][2])]
            if not out or len(ks) - len(out) < 4: break
            for k in out: f['p'].pop(k)
    def see(f, k, wide=0., bars=((.5, .68), (.12, .08))):
        t = T[k]; P, V = f['F'].at(t); (u, u2), (v, v2), z, *_ = L.xy(np.stack([P[0], P[0] + V[0] * dt])); D = ball_px(L, z[0], f['ds']); vel = (float(u2 - u), float(v2 - v)); c = (float(u) - clip.x0, float(v) - clip.y0)
        for n, how in enumerate((ballness, matte)):
            m = fit(clip, k, [c], max(2.5, .3 * D) + wide, D, [vel], f['look'], expo, max(3., .4 * D) + wide, how)
            if m and m[2] > bars[0][n] and m[3] > bars[1][n]: return (m[0], m[1], D, m[2], m[3], m[4], m[5], 1 + n)
    for f in fl: refit(f); ks = sorted(f['p']); f['ds'] = float(np.clip(np.median([(f['p'][k][2] - EDGE) * z / (L.f * BALL_D) for k, z in zip(ks, f['F'].depth(T[ks]))]), .85, 1.25))
    fl = reachable(fl)
    for f in fl:                                              # inside a flight, and past its ends while the picture agrees
        for k in range(min(f['p']), max(f['p']) + 1):
            m = None if k in f['p'] else see(f, k) or (see(f, k, bars=BLINK) if min(k - max((i for i in f['p'] if i < k), default=-9), min((i for i in f['p'] if i > k), default=k + 9) - k) <= 1 and all(any(k + s * i in f['p'] for i in (1, 2)) for s in (1, -1)) else None)
            if m: f['p'][k] = m
        refit(f)
    for q, f in enumerate(fl):
        for way in (1, -1):
            other = fl[q + way] if 0 <= q + way < len(fl) else None; miss = 0; k = max(f['p']) if way > 0 else min(f['p']); new = 0
            while miss < lost_n:
                k += way
                if not 0 <= k < clip.n or (other and (k - (min(other['p']) if way > 0 else max(other['p']))) * way >= 0): break
                m = see(f, k, wide=.5 * miss)
                if m: f['p'][k] = m; miss = 0; new += 1
                else: miss += 1
            if new: refit(f)
    more = []                                                 # where the ball is lost at a contact: try each moment and surface of the contact
    for q, f in enumerate(fl):
        nx = fl[q + 1] if q + 1 < len(fl) else None; k0 = max(f['p']); k1 = min(nx['p']) if nx else clip.n
        if k1 - k0 < 3: continue
        r = turn(clip, cam, f, nx and nx['F'], k1, expo, layout)
        if not r: continue
        f['turn'] = r; name, tb, seen, sc = r; p = {}
        if log is not None: log.append((name, round(tb, 3), sorted(seen), round(sc, 2)))
        for k, (side, x, y, m) in seen.items():
            D = ball_px(L, f['F'].depth(T[k])[0], f['ds']); ends = f['F'].uv([T[k], T[k] + dt]); vel = ends[1] - ends[0]; z = [fit(clip, k, [(x, y)], 1.5, D, [tuple(vel * .7)], f['look'], expo, 9., how) for how in (ballness, matte)]; z = max((a for a in z if a), key=lambda a: a[2], default=None)
            row = (z[0], z[1], D, z[2], z[3], z[4], z[5], 3) if z and z[2] > m - .15 else (x, y, D, m, .1, 0., 0., 3)
            if nx and name != 'next':                         # the way after the contact may be the start of the next known flight, or still this one
                a, b = (float(np.hypot(*(F.uv(T[k])[0] - off - (x, y)))) for F in (f['F'], nx['F']))
                if min(a, b) < 3: side = 'before' if a < b else 'next'
            if side == 'next' or side == 'after' and name == 'next': nx['p'][k] = row
            elif side == 'before': f['p'][k] = row
            else: p[k] = row
        if p: more.append(dict(ks=sorted(p), p=p, F=None, ok=None, odds=f['odds'], why='after ' + name, of=f, look=f['look'], ds=f['ds'], t_from=tb))
        refit(f)
        if nx: refit(nx)
        if not p and name != 'next': f['turn'] = ('next', tb, seen, sc)
        if len(p) >= 4:
            g = more[-1]; refit(g)
            if g['F'].rms > 2.5 or len(g['p']) < 4: g['F'] = None
    for f in more + fl:                                       # (the places after a contact first: their flight tells the colour)
        n = len(f['p']); ends_right(clip, f, cam, f.pop('of', None))
        if 4 <= len(f['p']) < n: refit(f)
    for f in fl if held is not None else ():                  # held: a dict that takes the places in a hand; they are no part of the flight
        hand = in_hand(clip, f['p'], look)
        if not hand: continue
        held.update({k: (*f['p'].pop(k)[:7], 4) for k in hand}); f['turn'] = None if max(hand) > max(f['p'], default=-1) else f.get('turn')
        if len(f['p']) >= 4: refit(f)
        else: held.update({k: (*v[:7], 4) for k, v in f['p'].items()}); f['p'] = {}
    for f in fl + more: f['ks'] = sorted(f['p'])
    return apart(fl + more)


def apart(fl):
    """One ball is in one flight at a time: where two flights claim the same stretch, the one with more places keeps it."""
    order = lambda fl: sorted((f for f in fl if f['p']), key=lambda f: (min(f['p']), max(f['p']))); fl = order(fl); q = 0
    while q + 1 < len(fl):
        a, b = fl[q], fl[q + 1]; lo, hi = min(b['p']), max(a['p'])
        if lo > hi: q += 1; continue
        w, k = (a, b) if len(a['p']) < len(b['p']) else (b, a); x, y = min(k['p']), max(k['p']); w['p'] = {i: v for i, v in w['p'].items() if i < x or i > y}
        if any(i < x for i in w['p']) and any(i > y for i in w['p']): w['p'] = {i: v for i, v in w['p'].items() if (i < x) == (sum(j < x for j in w['p']) * 2 > len(w['p']))}
        w['ks'] = sorted(w['p']); fl = order(fl); q = max(0, q - 1)
    return fl


def reachable(fl):
    """The ball can not jump in the court: a flight that starts too far (in metres) from where the one before it ended is
    another object. The one with fewer places goes."""
    fl = list(fl); q = 0
    while q + 1 < len(fl):
        a, b = fl[q], fl[q + 1]
        if a['F'] is None or b['F'] is None: q += 1; continue
        if follows(a, b): q += 1; continue
        fl.remove(a if len(a['p']) < len(b['p']) else b); q = max(0, q - 1)
    return fl


def join(cam, clip, fl):
    """Two flights that are one flight (a gap, a window's edge) become one again: the same numbers explain both."""
    out = []
    for f in fl:
        g = out[-1] if out else None
        if g and f['F'] and (not g.get('turn') or g['turn'][0] == 'next') and clip.T[min(f['p'])] - clip.T[max(g['p'])] < (.35 if g['F'] else .1 if g.get('t_from') is not None else .05):          # the few places after a contact have no flight of their own yet: the next flight may start some frames later
            p = {**g['p'], **f['p']}; J = Flight(g.get('cam', cam), *spots_of(clip, p))
            if J.rms < 2.5 + .06 * J.D.mean() and B.misfit(J) - (B.misfit(g['F']) if g['F'] else 0) - B.misfit(f['F']) < SAME: g.update(p=p, ks=sorted(p), F=J, odds=max(g['odds'], f['odds'])); g['turn'] = f.get('turn'); continue
        out.append(f)
    return out


# ---------------------------------------------------------------- contacts
SAME = 20.          # chi-square: two flights that fit as one with less than this to pay are one (dev: 3 to 20 where nothing was touched, 36 and more at each true contact)
ERR_T = .10         # of a frame: what the time stamps and the shutter leave open in a contact time
ERR_K = {'racket': .012, 'glass': .012, 'fence': .012, 'net': .012}        # s: more for what is not a clean bounce (racket: measured on 28 dev contacts, the error of their labels is in it; the others follow it: a guess)
EXISTS = {'both sides': .97, 'one side': .9, 'inferred': .7}       # chance that a contact is there at all (dev: see the report)
GAIN0, GAIN_W = 3.33, .15      # log of the gain (B.bend) at which a change of the way is as likely noise as a contact, and how sharp this is (59 true contacts of three films: 35 and more; two flights with nothing between them: 22 and less)
OFF0, OFF_W = 2.4, .2          # the same for how far the two flights miss each other, in their own errors: two flights that do not meet are not one ball before and after a contact
CONTACT_MIN = .3    # a contact that is less sure is not told: its moment goes to 'unseen', and the link over it is low
WEAK_DV = 3.        # m/s: a 'racket' or 'net' that changes the speed by less is mostly a bend that spin, wind, the lens or the net band behind the ball put in a free flight (45 true racket contacts of three films: 4.4 and more) ...
WEAK = .25, .5      # ... so its conf is multiplied by this: usually, and for a racket when a player is known to be near
SURE_DV = 3.        # the change of speed of a 'racket' or 'net' must be this many of its own errors from no change (dv_sigma): less is weak too, however large the number is
REACH_OK = .3       # a chance of reach from here on does not speak against a racket contact: the depth of its place is known to a metre only
MISS_D, MISS_OFF = 3., 2.      # two flights that miss each other by more than some px can still meet: up to this many ball sizes, when it is less than this many of their own errors (eight true contacts of four films: .7 to 1.6; a ball that a hand let go: 2.3)
PAIR_MIN = .9       # floor and wall at once are told as two contacts from this chance on; under it only the floor, with 'maybe': {wall: chance}
KIND_TOP = .98      # no kind is surer than this: the dev set has too few contacts to say more


def exists(seen, P, err, gain=None, off=0., inside=True):
    """The chance that a contact is there at all: how it was seen, does the way change more than the noise can explain
    (gain), do the two flights meet (off), and is its place P (error err) and the ball's way inside this court?"""
    out = float(np.max(np.concatenate([-np.asarray(P)[:2], np.asarray(P)[:2] - (10., 20.)]) / np.hypot(np.tile(np.asarray(err)[:2], 2), B.COURT_SD))); s = lambda x: 1 / (1 + math.exp(-max(-60., min(60., x))))
    return EXISTS[seen] * (1. if gain is None else s((math.log(max(gain, 1e-3)) - GAIN0) / GAIN_W)) * s((OFF0 - off) / OFF_W) * (.05 if out > 3 or not inside else 1.)


def near_miss(A, B, t):
    """How far do two flights miss each other in the picture at time t, in their own errors? A few places before a gap do not
    say where the ball is .3 s later: there tens of px are nothing."""
    S = np.eye(2); e = (A.uv(t) - B.uv(t))[0]
    for F in (A, B): g = F.L.grad(*F.L.xy(F.at(t)[0])[2:])[0]; S = S + g @ F.cov_at(t)[0, :3, :3] @ g.T
    return float(math.sqrt(e @ np.linalg.solve(S, e)))


def after_floor(F, t):
    """When does the flight F reach the floor after time t, and how well is that known? (time, error, place, covariance) or None."""
    s = np.arange(0, .5, .002) + t; P, V = F.at(s); z = np.nonzero((P[:, 2] < BALL_D / 2) & (V[:, 2] < 0))[0]
    if not len(z) or not -1 < P[z[0], 0] < 11 or not -1 < P[z[0], 1] < 21: return None
    k = z[0]; C = F.cov_at(s[k])[0]; return float(s[k]), float(math.sqrt(C[2, 2]) / max(.5, abs(V[k, 2]))), P[k], C


def on_surface(cam, F, t, ax, at, st):
    """Where the flight F, known up to time t (error st), shows on a surface: (place, covariance), through the picture."""
    L = lens(cam); P, V = F.at(t); u, v, z, a, b = L.xy(P); g = L.grad(z, a, b)[0]; S = g @ F.cov_at(t)[0, :3, :3] @ g.T + np.eye(2) * .5 + np.outer(g @ V[0], g @ V[0]) * st ** 2; w, E = np.linalg.eigh(S); uv = np.array([u[0], v[0]]); p = B.on_plane(cam, ax, at, uv)
    if p is None: return P[0], F.cov_at(t)[0, :3, :3]
    C = np.zeros((3, 3))
    for k in range(2):
        d = E[:, k] * math.sqrt(max(w[k], 0)); q = B.on_plane(cam, ax, at, uv + d); e = np.zeros(3) + 5. if q is None else q - p; C += np.outer(e, e)
    return p, C


def plane_of(wall):
    """(axis, where the middle of the ball is when it touches this wall)."""
    ax, at = B.WALLS[wall]; return ax, at + (BALL_D / 2 if at == 0 else -BALL_D / 2)


def contacts(cam, clip, fl, layout=B.LAYOUT, players=None):
    """The moments between the flights: -> (contacts, unseen stretches, the stretch after the last contact). A contact has
    t, u, v, kind (floor, glass, fence, net, racket) with its chance, place X, Y, Z with its error (1 sd), err_t (s), seen
    ('both sides', 'one side', 'inferred'), conf (is there a contact at all) and link_p: the chance that no contact hides
    between the one before (for the first: from the first sight of the ball) and this one. dv_min: the smallest change of
    speed that would have shown there. players: f(film time) -> [(X, Y), ...] of the feet, or None."""
    T = clip.T; dt = clip.dt; t0 = float(clip.pts[0]); out = []; lost = []; near = None if players is None else lambda t: players(t0 + t); eye = lambda f: f.get('cam') or cam
    def tell(cam, t, err_t, P, cov, kinds, seen, V1, V2, surface=None, sides=(None, None), touch=None, **more):
        k = surface or max(kinds, key=kinds.get); kind = k.split()[0]; w = k.split()[-1]; plane = (2, BALL_D / 2) if k == 'floor' else plane_of(w) if w in B.WALLS else None
        e = np.sqrt(np.diag(cov) + B.camera_err(cam, P, *(plane or ())) ** 2 + .01 ** 2); group = {}
        for a, b in kinds.items():
            for one in ([a.split()[0]] if '+' not in a else [kind]): group[one] = group.get(one, 0) + b
        s = sum(group.values()); group = {a: b / s * KIND_TOP for a, b in group.items()}; u, v, *_ = lens(cam).xy(np.asarray(P, float))
        c = dict(t=t0 + float(t), u=float(u), v=float(v), kind=kind, surface=k, kind_p=round(group[kind], 3), kind_probs={a: round(b, 4) for a, b in group.items() if b > 5e-4}, P=[round(float(x), 3) for x in P], err_m=[round(float(x), 3) for x in e], err_t=round(math.hypot(err_t, ERR_T * dt, ERR_K.get(kind, 0)), 5), seen=seen, conf=round(exists(seen, P, e, more.get('gain'), more.get('off') or 0., all(B.beyond(fl[q]['F'], cam) < OUT_SD for q in sides if q is not None and fl[q]['F'] is not None)) * min((chance(fl[q].get('odds', 9.)) for q in sides if q is not None), default=1.), 3),
                 v_in=[round(float(x), 2) for x in V1], v_out=None if V2 is None else [round(float(x), 2) for x in V2], **more)
        dv = more.get('dv'); weak = dv is not None and (dv < WEAK_DV or more['dv_sigma'] < SURE_DV)
        if kind == 'net' and weak: c['conf'] = round(c['conf'] * WEAK[0], 3)
        if kind == 'racket':
            r = B.in_reach(P, e, t, near); c['reach'] = round(r, 3); c['reach_from'] = 'height only' if near is None else 'height and players'; c['conf'] = round(c['conf'] * min(1., r / REACH_OK) * (WEAK[near is not None] if weak else 1), 3)
        c['pos'], c['std'], c['wall_side'] = c['P'], c['err_m'], w if w in B.WALLS else None                 # the names that the point rules use
        if kind == 'racket': c['hit_by'], c['hit_by_p'] = (lambda q: (q[0], round(q[1], 3)))(B.side_of(P, e[1]))
        out.append(c); c['sides'] = sides; c['touch'] = touch or k; return c
    def both(q, seen, bonus=None):
        f, g = fl[q], fl[q + 1]; cam = eye(f); ks = sorted(f['p']) + sorted(g['p']); r = B.contact(cam, *spots_of(clip, {**f['p'], **g['p']}, ks), len(f['p']), dt, layout, near, bonus); K = r['kinds']; every = {**f['p'], **g['p']}
        f['p'], g['p'] = {k: every[k] for k in ks[:r['cut']]}, {k: every[k] for k in ks[r['cut']:]}; f['F'], g['F'] = r['A'], r['B']
        for h in (f, g):
            h['ks'] = sorted(h['p'])
            if h['F'].n < len(h['ks']): h['F'] = Flight(cam, *spots_of(clip, h['p']))                  # the contact looks at F_MAX to each side only; the flight stays whole
        e = B.bend(cam, r['A'], r['B'], r['t']); tape = None
        if r['name'] in ('net', 'racket'):                        # is the change still there without the places that the net's tape may have pulled?
            pre, post = (([k for k, x in zip(h['ks'], B.on_tape(cam, *spots_of(clip, h['p'])[1:])) if not x], h['F'], h['ks']) for h in (f, g))
            if len(pre[0]) < len(pre[2]) or len(post[0]) < len(post[2]):
                if min(len(pre[0]), len(post[0])) < 4: q_ = B.bend(cam, r['A'], r['B'], r['t'], B.on_tape); tape = 'fitted with a pull'; e = q_ if q_['gain'] < e['gain'] else e       # a slow ball stays before the tape: then the question is if one pull on all those places explains the change
                else: q_ = B.bend(cam, *(Flight(cam, *spots_of(clip, h['p'], s[0])) for h, s in ((f, pre), (g, post))), r['t']); tape = 'fitted without it'; e = q_ if q_['gain'] < e['gain'] else e
        e = dict(off=round(r['off'], 2), gain=round(e['gain'], 1), dv=round(e['dv'], 2), dv_err=round(e['dv_err'], 2), dv_sigma=round(e['dv_sigma'], 1), **(dict(tape=tape) if tape else {}))
        if r['name'].startswith('floor+') and K[r['name']] < PAIR_MIN: tell(cam, r['t'], max(r['err_t'], .02), r['P'], r['cov'] + np.eye(3) * .02, K, seen, r['V1'], r['V2'], 'floor', (q, q + 1), r['name'], maybe={r['name'][6:]: round(K[r['name']], 3)}, **e)
        elif r['name'].startswith('floor+'):                      # two contacts, told as two; which came first is not known
            for one in ('floor', r['name'][6:]): tell(cam, r['t'], max(r['err_t'], .02), r['P'], r['cov'] + np.eye(3) * .02, K, seen, r['V1'], r['V2'], one, (q, q + 1), r['name'], pair=True, **e)
        else:
            wall = max((k for k in K if k.startswith('floor+')), key=K.get, default=None) if r['name'] == 'floor' else None        # did a wall touch it at the same moment? Said, when the numbers leave it open
            tell(cam, r['t'], r['err_t'], r['P'], r['cov'], K, seen, r['V1'], r['V2'], r['name'], (q, q + 1), **(dict(maybe={wall[6:]: round(K[wall], 3)}) if wall and K[wall] > .02 else {}), **e)
    for f in fl:
        if f['F'] is None and len(f['p']) >= 3: f['F'] = Flight(eye(f), *spots_of(clip, f['p']))
    short = []                                              # one or two places between two flights do not show a way of their own: the flights around them tell the contact
    for a, b, c in zip(fl, fl[1:], fl[2:]):
        if b['F'] is None and a['F'] and c['F'] and T[min(c['p'])] - T[max(a['p'])] < .2 and meet(a['F'], c['F'], T[max(a['p'])] - 1.5 * dt, T[min(c['p'])] + 1.5 * dt)[1] < 4 + .25 * c['p'][min(c['p'])][2]: short.append(id(b)); a['turn'] = None
    fl = [f for f in fl if id(f) not in short]
    for q, f in enumerate(fl):
        g = fl[q + 1] if q + 1 < len(fl) else None; A, Bf = f['F'], g and g['F']; k0 = max(f['p']); tn = f.get('turn'); k1 = min(g['p']) if g else clip.n - 1; gap = T[k1] - T[k0]
        if A is None: lost.append((k0, k1)); continue
        if tn and tn[0] != 'next':
            t = tn[1]
            if Bf is not None and g.get('t_from') is not None: both(q, 'both sides', tn[0])
            else:
                P, V = A.at(t); ax, at = (2, BALL_D / 2) if tn[0] == 'floor' else plane_of(tn[0].split()[1]); p, C = on_surface(eye(f), A, t, ax, at, .5 * dt); tell(eye(f), t, .6 * dt, p, C, {tn[0]: .8, 'racket': .2}, 'one side', V[0], None, tn[0], (q, q + 1 if g and g.get('t_from') is not None else None))
            continue
        if Bf is not None:
            lo, hi = T[k0] - 1.5 * dt, T[k1] + 1.5 * dt; t, d = meet(A, Bf, lo, hi); D = .5 * (f['p'][k0][2] + g['p'][k1][2])
            if d < 4 + .25 * D and gap < .37 or d < 2 + .1 * D and gap < .5 or d < MISS_D * D and gap < .37 and near_miss(A, Bf, t) < MISS_OFF:
                both(q, 'both sides' if gap < .08 else 'one side')
                if gap >= .13: lost.append((k0, k1))
                continue
        h = after_floor(A, T[k0]); lost.append((k0, k1))
        if h and h[0] < T[k1] and h[0] - T[k0] < .2: V = A.at(h[0])[1][0]; p, C = on_surface(eye(f), A, h[0], 2, BALL_D / 2, h[1]); tell(eye(f), h[0], math.hypot(h[1], .003), p, C, {'floor': .8, 'racket': .2}, 'inferred', V, None, 'floor', (q, None))
    passed = {c['sides'][0]: 1 - c['conf'] for c in out if c['conf'] < CONTACT_MIN and c['sides'][1] is not None and (c.get('off') or 0.) < OFF0 and (c.get('reach', 1.) < .05 or c.get('tape') and c['gain'] < math.exp(GAIN0))}          # the two flights meet where no racket can be, or only the tape of the net bent them: the ball went on, and this is the chance of it
    for c in out:
        if c['conf'] < CONTACT_MIN: k = int(np.searchsorted(T, c['t'] - t0)); lost.append((max(0, k - 1), min(clip.n - 1, k + 1)))
    out = sorted((c for c in out if c['conf'] >= CONTACT_MIN), key=lambda c: c['t']); keep = []
    for c in out:                                               # one contact is told once
        if keep and c['t'] - keep[-1]['t'] < .042 and not (c.get('pair') and keep[-1].get('pair') and c['kind'] != keep[-1]['kind']):
            if (c['seen'] == 'both sides', c['kind_p']) > (keep[-1]['seen'] == 'both sides', keep[-1]['kind_p']): keep[-1] = c
            continue
        keep.append(c)
    def link(a, c, end):
        """The chance that nothing hides between contact a (None: the first sight) and contact c (None: the last sight at end).
        link_p None: not known, and link_why says why. A number is always a chance that was worked out."""
        ta = a['t'] - t0 if a else None; tc = c['t'] - t0 if c else end; i = 0 if not a else a['sides'][1] if a['sides'][1] is not None else a['sides'][0] + 1; j = c['sides'][0] if c else len(fl) - 1
        if a and c and a.get('pair') and c.get('pair') and abs(ta - tc) < .042: return dict(link_p=None, link_why='two contacts at one moment: which came first is not known', dv_min=99., unseen_s=0.)
        if a is None:                                                                    # for the first contact: back to where the ball came in sight
            i = j
            while i > 0 and fl[i]['F'] is not None and fl[i - 1]['F'] is not None and fl[i - 1]['F'].t.max() > fl[i]['F'].t.min() - 1.5 * dt: i -= 1
        own = [f for f in fl[i:j + 1] if f['F'] is not None and (ta is None or f['F'].t.max() > ta) and f['F'].t.min() < tc]
        if not own: s = tc - (ta or tc); return dict(link_p=None, link_why='no flight was found between the two', dv_min=99., unseen_s=round(s, 4))
        if ta is None: ta = float(own[0]['F'].t.min())
        p, dv, un, by, why = 1., 0., 0., [], []; i0, i1 = fl.index(own[0]), fl.index(own[-1])
        for q, f in enumerate(own):
            F = f['F']; lo = ta if q == 0 else F.t.min(); hi = tc if q == len(own) - 1 else F.t.max(); bf = fl[i0 - 1]['F'] if q == 0 and a and a['seen'] == 'both sides' and i0 else None; af = fl[i1 + 1]['F'] if q == len(own) - 1 and c and c['seen'] == 'both sides' and i1 + 1 < len(fl) else None
            r = B.hidden(F, lo, hi, bf, af, (a['touch'] if a and q == 0 else None, c['touch'] if c and q == len(own) - 1 else None), layout, near, (a['conf'] if a else 1., c['conf'] if c else 1.)); p *= r['link_p']; dv = max(dv, r['dv_min']); un = max(un, r['unseen_s']); by.append((r['by'], round(r['link_p'], 4)))
            if q:
                un = max(un, F.t.min() - own[q - 1]['F'].t.max()); n = fl.index(own[q - 1])
                if n in passed: p *= passed[n]
                else: why.append('two flights that are not one, and no contact was found between them')
        if a and a['seen'] == 'inferred': why.append('the ball was not seen to leave that floor')
        for e in (a, c): p *= min(1., e['conf'] / EXISTS[e['seen']]) if e else 1.           # when an end of the stretch may be no contact at all, the stretch is not what it says
        for e in (a, c): p *= 1 - (max(e['maybe'].values()) / 2 if e and 'maybe' in e else 0)     # the wall beside that floor contact was just before it or just after it
        return dict(link_p=None if why else round(float(p), 5), **(dict(link_why='; '.join(dict.fromkeys(why))) if why else {}), dv_min=round(float(dv), 2), unseen_s=round(un, 4), hides=by)
    for a, c in zip([None] + keep, keep): c.update(link(a, c, None))
    seen = [k for f in fl for k in f['p']]; tail = None
    if keep and seen and T[max(seen)] > keep[-1]['t'] - t0: end = float(T[max(seen)]); tail = dict(t0=keep[-1]['t'], t1=t0 + end, **link(keep[-1], None, end))
    for c in keep: del c['sides'], c['touch']
    return keep, [(float(clip.pts[a]), float(clip.pts[b])) for a, b in lost if b > a], tail


# ---------------------------------------------------------------- how sure
CONF = dict(w=(6.481, 1.272, -.988, -.773, -1.134, -.089, -2.954), top=.995)       # chance that a place of a flight of the ball is right (within 15 px at 3840 wide): a logistic fit on places of three films, judged with each stretch and with each film left out (see the report); top: what the count of labelled places supports


def chance(x): return 1 / (1 + math.exp(-max(-60., min(60., x))))


def traits(cam, clip, f):
    """What tells how sure each place of a flight is: the match with the ball's shape, the distance from the flight (in
    noise), the odds of the flight that it is the ball, which search found it (0 the first, 1 to 3 the later ones: see
    places), and how many places lie between it and the nearer end of the flight."""
    ks = sorted(f['p']); F = f['F']; p = [f['p'][k] for k in ks]; od = f.get('odds', 0.); end = lambda i: float(min(i, len(ks) - 1 - i))
    if F is None: return {k: [q[3], 3., od, float(q[7]), end(i)] for i, (k, q) in enumerate(zip(ks, p))}
    e = np.hypot(*(F.uv(clip.T[ks]) - np.array([q[:2] for q in p]) - (clip.x0, clip.y0)).T) / B.noise(np.array([q[2] for q in p])); return {k: [q[3], float(x), od, float(q[7]), end(i)] for i, (k, q, x) in enumerate(zip(ks, p, e))}


def surety(x):
    """The chance that this place is the ball: that its flight is one of the ball, times that the place is on it."""
    return float(min(CONF['top'], chance(x[2]) * chance(np.dot(CONF['w'], [1., min(x[0], .95), min(x[1], 6.) / 2, x[3] >= 1, x[3] >= 2, x[3] == 3, x[3] >= 1 and x[4] < 2]))))


BRIDGE_SURE = .8    # a single bridged frame with this conf is not listed as unseen
BRIDGE = .9         # conf of a bridged place, as a share of the lower conf beside it


GUESS_CONF = .5     # no place is surer than this when the ball's colour is only a guess


def held_low(look, con, tail):
    """The ball's colour is only a guess: then no contact and no link is surer than that either."""
    for c in () if look.learned else [*con, *([tail] if tail else [])]:
        for n in ('conf', 'link_p'):
            if c.get(n) is not None: c[n] = min(c[n], GUESS_CONF)


def in_picture(cam, u, v): W, H = lens(cam).size; return bool(0 <= u < W and 0 <= v < H)


def places(cam, clip, fl, learned=True, traits_too=False):
    """Per frame the answer: u, v (frame px), D, the streak's two ends, conf 0..1, how it was found. A gap of one or two
    frames inside a flight, where the picture does not show the ball, takes its place from the flight: how = 'bridged'. No
    bridged place was measured; a gap of one frame with a sure place on both sides is not listed in 'unseen', a longer one is."""
    out = {}
    for f in fl:
        tr = traits(cam, clip, f)
        for k, p in f['p'].items():
            dx, dy = math.cos(p[6]) * p[5] / 2, math.sin(p[6]) * p[5] / 2; u, v = p[0] + clip.x0, p[1] + clip.y0; conf = min(surety(tr[k]), 1 if learned else GUESS_CONF)
            r = dict(t=float(clip.pts[k]), u=u, v=v, d=p[2], ends=[[u - dx, v - dy], [u + dx, v + dy]], conf=round(conf, 3), how=('coarse', 'guided', 'guided matte', 'contact search')[int(p[7])])
            if traits_too: r['traits'] = [round(float(x), 3) for x in tr[k]]
            if k not in out or r['conf'] > out[k]['conf']: out[k] = r
    for f in fl:
        ks = sorted(f['p'])
        for a, b in zip(ks, ks[1:]) if f['F'] is not None else ():
            gone = b - a <= 3 and any(not in_picture(cam, *q) for q in f['F'].uv(clip.T[a:b + 1]))                  # no bridge over a frame in which the ball is out of the picture
            for k in range(a + 1, b) if b - a <= 3 else ():
                if k in out or gone: continue
                (u, v), z = f['F'].uv(clip.T[k])[0], f['F'].depth(clip.T[k])[0]; r = [out[q] for q in (a, b)]; w = (k - a) / (b - a); near = [(1 - w) * r[0][x] + w * r[1][x] for x in ('u', 'v')]
                if math.hypot(u - near[0], v - near[1]) > max(6., r[0]['d']): u, v = near                         # the flight does not go past its own places here
                e = (np.array(r[0]['ends']) - (r[0]['u'], r[0]['v'])) * (1 - w) + (np.array(r[1]['ends']) - (r[1]['u'], r[1]['v'])) * w; out[k] = dict(t=float(clip.pts[k]), u=float(u), v=float(v), d=r[0]['d'] * (1 - w) + r[1]['d'] * w, ends=(e + (u, v)).tolist(), conf=round(min(q['conf'] for q in r) * BRIDGE, 3), how='bridged')
    return dict(sorted((k, r) for k, r in out.items() if in_picture(cam, r['u'], r['v'])))          # the middle of a ball that the edge cuts can lie outside: that is no place in the picture


HELD_CONF = .5      # of a ball in a hand: too few of them have a label to say more (see the report)


def add_held(pos, clip, hands):
    """Put the places of the ball in a hand between the places in the air: how = 'held'."""
    for k, p in hands.items():
        if k not in pos: u, v = p[0] + clip.x0, p[1] + clip.y0; pos[k] = dict(t=float(clip.pts[k]), u=u, v=v, d=p[2], ends=[[u, v], [u, v]], conf=HELD_CONF, how='held')
    return dict(sorted(pos.items()))


def look_for(clip, cam):
    """The ball's colour from this clip alone: (Look or None, what was found)."""
    q = fallers(clip, cam); return choose(q, clip.dt), q


def find(clip, cam, look=None, C=None, layout=B.LAYOUT, players=None):
    """All stages on one clip: (places per frame, contacts, unseen stretches, flights)."""
    if look is None: look = look_for(clip, cam)[0] or Look(ASSUMED['hlg'])
    look.floor = clip_noise(clip); C = candidates(clip, look, cam) if C is None else C; hands = {}; fl, expo = track(clip, cam, C, look, held=hands); fl = join(cam, clip, guided(clip, cam, fl, expo, look, layout, held=hands)); c, lost, tail = contacts(cam, clip, fl, layout, players); held_low(look, c, tail)
    return add_held(places(cam, clip, fl, look.learned), clip, hands), c, lost, fl


# ---------------------------------------------------------------- film
def strip_of(cam, top_m=6.):
    """The part of the frame that is worked: all of the court's space (10 x 20 m, up to top_m), from wherever the camera
    stands, cut at the picture's edges. (x, y, w, h), even."""
    L = lens(cam); W, H = int(L.size[0]), int(L.size[1]); g = np.array([(x, y, z) for x in np.linspace(-.5, 10.5, 23) for y in np.linspace(-.5, 20.5, 43) for z in np.linspace(0, top_m, 13)]); q = g @ L.R.T + L.T; ok = q[:, 2] > .3; ab = q[ok, :2] / q[ok, 2:]; ok2 = (ab ** 2).sum(1) < 3.5
    if not ok2.any(): raise ValueError('the camera does not look at the court')
    u, v, *_ = L.xy(g[ok][ok2]); x0, x1, y0, y1 = max(0., u.min() - 8), min(W, u.max() + 8), max(0., v.min() - 8), min(H, v.max() + 8)
    if x1 - x0 < 64 or y1 - y0 < 64: raise ValueError('the camera does not look at the court')
    x, y = int(x0) // 16 * 16, int(y0) // 16 * 16; return x, y, min(W - x, int(math.ceil((x1 - x) / 2)) * 2) // 2 * 2, min(H - y, int(math.ceil((y1 - y) / 2)) * 2) // 2 * 2


class Film:
    """What the film says about itself: size as shown, length, first time stamp, light curve."""
    def __init__(self, path, ff):
        self.path, self.ff, self.seek = path, ff, True; probe = [*ff[:-1], os.path.join(os.path.dirname(ff[-1]), 'ffprobe') if os.path.dirname(ff[-1]) else 'ffprobe']
        r = subprocess.run([*probe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,avg_frame_rate,color_transfer,pix_fmt:stream_side_data=rotation:format=duration,start_time', '-of', 'json', path], capture_output=True, text=True)
        if r.returncode: raise RuntimeError(f'ffprobe cannot read {path}: {r.stderr.strip()[-300:]}')
        d = json.loads(r.stdout); s = (d.get('streams') or [None])[0]
        if not s: raise RuntimeError(f'{path} has no picture stream')
        turn = next((int(float(x['rotation'])) for x in s.get('side_data_list', []) if 'rotation' in x), 0); self.W, self.H = (s['height'], s['width']) if turn % 180 else (s['width'], s['height']); self.start = float(d['format'].get('start_time') or 0); self.end = self.start + float(d['format'].get('duration') or 0)
        a, b = map(float, s['avg_frame_rate'].split('/')); self.fps = a / b if b else 30.; self.transfer = s.get('color_transfer', 'unknown'); self.light = 'hlg' if self.transfer in ('arib-std-b67', 'smpte2084') else 'sdr'

    def facts(self): return dict(name=os.path.basename(self.path), width=self.W, height=self.H, fps=round(self.fps, 3), transfer=self.transfer)

    def read(self, clip, t0, t1, strip):
        """Add the pictures from t0 to t1 (film seconds, both included) to the clip, as many as it has room for. One ffmpeg
        process; it is gone when this returns. A film that breaks off raises. -> True when t1 was reached."""
        x, y, w, h = strip; fs = w * h * 3 // 2; pts = []; said = []; e = 2e-5
        p = subprocess.Popen([*self.ff, '-nostdin', '-hide_banner', '-loglevel', 'info', '-threads', '4', *(['-seek_timestamp', '1', '-ss', f'{max(self.start, t0 - .25):.4f}', '-to', f'{t1 + .1:.4f}'] if self.seek else []), '-copyts', '-i', self.path, '-map', '0:v:0', '-an', '-vf',
                              f"select='gte(t\\,{t0 - e:.5f})*lte(t\\,{t1 + e:.5f})',showinfo,crop={w}:{h}:{x}:{y},format=yuv420p", '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        def listen():
            clock = measured.Clock()
            for line in p.stderr:
                t = clock.time(line.decode(errors='replace'))
                if t is not None: pts.append(t)
                elif b'showinfo' not in line: said.append(line); del said[:-20]
        ear = threading.Thread(target=listen, daemon=True); ear.start(); buf = bytearray(fs); mv = memoryview(buf); n = 0; whole = True; why = lambda: b''.join(said[-6:]).decode(errors='replace').strip()[-500:]
        try:
            while True:
                got = 0
                while got < fs:
                    k = p.stdout.readinto(mv[got:])
                    if not k: break
                    got += k
                if got < fs:
                    if got: raise RuntimeError(f'the film broke off inside a picture near {pts[-1] if pts else t0:.2f} s: {why()}')
                    break
                until = time.time() + 30
                while len(pts) <= n:
                    if time.time() > until: raise RuntimeError('no frame times from ffmpeg: ' + why())
                    time.sleep(.001)
                a = np.frombuffer(buf, np.uint8); q = w * h; 
                if not clip.add(pts[n], a[:q].reshape(h, w), a[q:q * 5 // 4].reshape(h // 2, w // 2), a[q * 5 // 4:].reshape(h // 2, w // 2)): whole = False; break
                n += 1
        finally:
            if not whole or sys.exc_info()[0]: stop(p)
            p.stdout.close(); code = p.wait(); ear.join(5)
        if whole and code: raise RuntimeError(f'ffmpeg failed ({code}) between {t0:.2f} and {t1:.2f} s: {why()}')
        end = min(t1, self.end) if self.end > self.start else t1
        if whole and end - t0 > 4 / self.fps and (not n or pts[n - 1] < end - max(.25, 4 / self.fps)): raise RuntimeError(f'the film gave no pictures after {pts[n - 1] if n else t0:.2f} s, but {end:.2f} s was asked: {why()}')
        return whole


def stop(p):
    """End ffmpeg and the lock script before it (they are one process group), and let the script put the lock back."""
    import signal
    if subprocess.run(['pkill', '-TERM', '-P', str(p.pid)], capture_output=True).returncode: p.terminate()          # no child: p is ffmpeg itself
    try: p.wait(5)
    except subprocess.TimeoutExpired:
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass


class Times:
    """The clock of a whole span, for the stages that need no picture."""
    def __init__(self, pts, x0, y0): self.pts = np.asarray(pts, float); self.n = len(pts); self.x0, self.y0 = x0, y0; self.dt = float(np.median(np.diff(self.pts))); self.T = self.pts - self.pts[0]; self.tf = self.T / self.dt


def stitch(cam, clock, parts):
    """Flights of all windows -> flights of the span. parts: [(first frame, last frame + 1 of the window's own share, first
    frame of the window, flights, the window's camera or nothing: cam)]. The phone turns a little during a film: each flight keeps its camera."""
    T = clock.T; out = []
    for lo, hi, first, fl, *own in parts:
        own = own[0] if own else cam
        for f in fl:
            p = {k + first: v for k, v in f['p'].items() if lo <= k + first < hi}
            if not p: continue
            g = dict(p=p, ks=sorted(p), F=None, ok=f['ok'], odds=f['odds'], cam=own)
            if f.get('t_from') is not None: g['t_from'] = f['t_from'] + T[first]
            if f.get('turn'):
                tb = f['turn'][1] + T[first]
                if lo <= np.searchsorted(T, tb) < hi: g['turn'] = (f['turn'][0], tb, {}, f['turn'][3])
            if len(p) >= 4: g['F'] = Flight(own, *spots_of(clock, p))
            out.append(g)
    return join(cam, clock, reachable(apart(out)))


def shades(clip, cam, look):
    """The colours (Y, U, V) at the heart of the ball in the sure flights of this clip, found with a first idea of its colour."""
    return [c for f in track(clip, cam, candidates(clip, look, cam), look)[0] if f['odds'] > 1 for c in (heart(clip, k, *f['run'][k][:3]) for k in f['ks']) if c]


def middle_colour(q, look):
    """The film's ball colour: the middle one of all its shades. A near ball in good light has more colour, a small, fast or
    low-sun ball has less. A colour that is too pale by a third costs nothing on three films; one that is too full by a sixth
    loses pale balls."""
    return Look(np.median(np.array(q, float), 0), True, look.seen, look.floor)


GREYISH = 15.     # a learned colour nearer to grey than this may be a yellow ball in glare: the usual colour is tried beside it


def better(own, usual):
    """Which colour finds more of the ball: the shades that the learned one found, or those that the usual one found."""
    return usual if len(usual) > 1.2 * len(own) + 10 else own


def learn(film, cam_at, spans, room=ROOM, tries=8):
    """The ball's colour, from windows spread over the spans: first until enough falling things agree, then the middle
    colour of the sure flights of a few windows more (the light can differ): (Look, report)."""
    w = [(a + s, min(b, a + s + 1.6)) for a, b in spans for s in np.arange(0, max(b - a - .5, .1), 1.6)]; order = [w[i] for i in np.unique(np.linspace(0, len(w) - 1, min(tries, len(w))).round().astype(int))]; order = order[len(order) // 2:] + order[:len(order) // 2]; found = []; look = None; tried = []; own = []; usual = []; more = 0; dt = 1 / film.fps
    for a, b in order:
        cam = cam_at(a, b)
        if cam is None: continue
        s = strip_of(cam); clip = Clip(x0=s[0], y0=s[1], size=(s[3], s[2]), room=room, wide=film.W); film.read(clip, a, b, s)
        if len(clip.p) < 12: continue
        clip.close(); dt = clip.dt
        falling = sure = 0
        if not look or look.seen * dt < .5: q = fallers(clip, cam); found += q; look = choose(found, dt); falling = sum(n for n, _ in q)
        if look and look.seen * dt >= .5:
            look.floor = clip_noise(clip); q = shades(clip, cam, look); own += q; more += 1; sure = len(q)
            if look.sat < GREYISH: q = shades(clip, cam, Look(ASSUMED[film.light], floor=look.floor)); usual += q; sure = max(sure, len(q))
        tried.append([round(float(a), 2), round(float(b), 2), falling, sure])
        del clip
        if more >= 3 and max(len(own), len(usual)) * dt > 2: break
    own = better(own, usual)
    if len(own) * dt > .3: look = middle_colour(own, look); look.seen = len(own)
    if look is None: look = Look(ASSUMED[film.light])
    return look, dict(yuv=[round(float(x), 1) for x in look.col], source='learned' if look.learned else f'assumed ({film.light})', frames=look.seen, tried=tried, **({} if look.learned else dict(warning='the film showed no falling ball to learn the colour from: this colour is a guess, and every conf is held low')))


def stretches(cam_at, t0, t1, step=.1):
    """The parts of t0..t1 that have a court camera: [(a, b)]. A phone that was knocked has none for a while, and a new one after that."""
    if cam_at(t0, t1) is not None: return [(t0, t1)]
    out = []; run = None
    for t in [*np.arange(t0, t1, step), t1]:
        t = float(t)
        if run and cam_at(run[0], t) is not None: run[1] = t; continue
        run = [t, t] if cam_at(t, t) is not None else None
        if run: out.append(run)
    return [(a, b) for a, b in out if b > a]


def run_span(film, cam_at, t0, t1, look, layout=B.LAYOUT, players=None, room=ROOM, traits_too=False):
    """The ball between t0 and t1 (film seconds). cam_at(ta, tb): the court camera of that time, or None. Where the court
    file has no camera nothing is looked for: the time is in 'unseen' and in 'no_camera'."""
    t0 = max(t0, film.start); have = stretches(cam_at, t0, t1); ends = [t0, *(x for s in have for x in s), t1]; gaps = [[a, b] for a, b in zip(ends[::2], ends[1::2]) if b > a]
    parts = [run_piece(film, cam_at, a, b, look, layout, players, room, traits_too) for a, b in have] or [dict(frames=[], contacts=[], link_after=None, unseen=[], seconds=dict(decode=0., find=0.))]
    if not gaps: return parts[0]
    return dict(t0=t0, t1=t1, frames=[f for p in parts for f in p['frames']], contacts=[c for p in parts for c in p['contacts']], link_after=parts[-1]['link_after'] if have and have[-1][1] == t1 else None, unseen=sorted([*gaps, *(u for p in parts for u in p['unseen'])]), no_camera=gaps, seconds={k: round(sum(p['seconds'][k] for p in parts), 2) for k in ('decode', 'find')})


def run_piece(film, cam_at, t0, t1, look, layout, players, room, traits_too):
    """run_span for a stretch that has a camera from its start to its end."""
    parts = []; hands = {}; pts = {}; tm = dict(decode=0., find=0.); first = 0; mid = cam_at(t0, t1); none = dict(t0=t0, t1=t1, frames=[], contacts=[], link_after=None, unseen=[[t0, t1]], seconds=tm)
    s = strip_of(mid); clip = Clip(x0=s[0], y0=s[1], size=(s[3], s[2]), room=room, wide=film.W); at = t0; begin = t0
    while True:
        q = time.time(); until = min(t1, begin + WINDOW + 2 * MARGIN); had = len(clip.p); whole = film.read(clip, at, until, s); tm['decode'] += time.time() - q; q = time.time()
        if not clip.p: break
        if not whole and len(clip.p) == had: k = (had + 1) // 2; clip.drop(k); first += k; begin = clip.p[0] if clip.p else at; continue              # no room for one more: more of the past must go
        clip.close(); p = clip.pts; end = whole and until >= t1; pts.update({first + i: t for i, t in enumerate(p)}); m = min(MARGIN, (p[-1] - p[0]) / 4); cam = cam_at(p[0], p[-1])
        fl = []; held = {}
        if clip.n > 8: look.floor = clip_noise(clip); fl, expo = track(clip, cam, candidates(clip, look, cam), look, held=held); fl = guided(clip, cam, fl, expo, look, layout, held=held) if fl else []
        lo = first if not parts else parts[-1][1]; hi = first + clip.n if end else first + int(np.searchsorted(p, p[-1] - m)); parts.append((lo, hi, first, [{k: v for k, v in f.items() if k in ('p', 'ok', 'odds', 'turn', 't_from')} for f in fl], cam)); hands.update({k + first: v for k, v in held.items() if lo <= k + first < hi}); tm['find'] += time.time() - q
        if end: break
        k = max(1, int(np.searchsorted(p, p[hi - first] - m))); at = float(p[-1]) + 4e-5; clip.drop(k); first += k; begin = clip.p[0] if clip.p else at
    if len(pts) < 3: return none
    q = time.time(); clock = Times([pts[k] for k in sorted(pts)], s[0], s[1]); fl = stitch(mid, clock, parts); con, lost, tail = contacts(mid, clock, fl, layout, players); held_low(look, con, tail); pos = places(mid, clock, fl, look.learned, traits_too); ks = [-1, *(k for k, r in pos.items() if r['how'] != 'bridged' or r['conf'] >= BRIDGE_SURE and pos.get(k - 1, r)['how'] != 'bridged' and pos.get(k + 1, r)['how'] != 'bridged'), clock.n]
    un = [[float(clock.pts[max(a, 0)]), float(clock.pts[min(b, clock.n - 1)])] for a, b in zip(ks, ks[1:]) if b - a > 1]          # every frame without a place, also a single one
    un += [[a, b] for a, b in lost if not any(x <= a and b <= y for x, y in un)]; un.sort()                                        # and where a flight ends without a known contact
    pos = add_held(pos, clock, hands)                                                                                              # a frame with the ball in a hand stays in unseen: no flight is seen there
    for r in pos.values():
        for n in ('u', 'v', 'd'): r[n] = round(float(r[n]), 2)
        r['t'] = round(r['t'], 4); r['ends'] = [[round(float(x), 1) for x in e] for e in r['ends']]
    tm['find'] += time.time() - q; return dict(t0=t0, t1=t1, frames=list(pos.values()), contacts=con, link_after=tail, unseen=un, seconds={k: round(v, 2) for k, v in tm.items()})


def cameras(doc, film):
    """court.json -> f(ta, tb): the Camera3D of that film time at the film's own size, or None where the court file knows none."""
    import court_file
    from ball_3d import Camera3D
    court_file.need(doc)
    if not doc.get('camera') and doc.get('camera_4k'): doc = dict(doc, camera=doc['camera_4k'])
    def at(ta, tb):
        try: c = court_file.camera_at(doc, ta, tb)
        except court_file.NoCamera:
            if not doc.get('camera'): raise
            return None
        k = film.W / c['size'][0]
        if abs(c['size'][1] * k - film.H) > 2: raise ValueError(f"the court is of a {c['size'][0]} x {c['size'][1]} picture, the film shows {film.W} x {film.H}")
        cam = Camera3D(c['f'] * k, c['C'], [math.radians(x) for x in c['ypr']], c.get('k1') or 0., (film.W, film.H), c.get('k2') or 0.); e = court_file.error_px(doc, ta, tb)
        if e: cam.err_px = float(e) * film.W / 3840
        return cam
    return at


def player_track(doc):
    """{'t': [...], 'feet': [[[X, Y], ...], ...]} (court metres, film seconds) -> f(t), the nearest time within 0.25 s; else everybody can be anywhere."""
    t = np.array(doc['t'], float); every = [(x, y) for x in (1.5, 3.5, 6.5, 8.5) for y in range(1, 20, 2)]
    def at(s): k = int(np.abs(t - s).argmin()); return doc['feet'][k] if abs(t[k] - s) < .25 else every
    return at


def spans_of(text):
    """'3324-3326,-0.2-1.5' -> [(3324.0, 3326.0), (-0.2, 1.5)]"""
    out = []
    for s in text.split(','):
        m = re.fullmatch(r'\s*(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\s*', s)
        if not m or float(m[2]) <= float(m[1]): raise SystemExit(f'--spans: "{s}" is not t0-t1 in seconds with t1 after t0')
        out.append((float(m[1]), float(m[2])))
    return out


def save(doc, path):
    """Whole or not at all: a reader never meets half a file."""
    part = f'{path}.{os.getpid()}.part'
    try:
        with open(part, 'w') as fh: json.dump(doc, fh, default=float)
        os.replace(part, path)
    finally:
        if os.path.exists(part): os.remove(part)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0]); a.add_argument('--film', required=True); a.add_argument('--court', required=True, help='court.json with an exact camera (court_find.py); it may hold its own wall "layout"')
    a.add_argument('--out', required=True); a.add_argument('--spans', default='', help='t0-t1,t0-t1 in film seconds (the rallies); empty = the whole film'); a.add_argument('--ffmpeg', default='ffmpeg', help='the command, with a lock before it if other work reads the film')
    a.add_argument('--ball', default='', help='Y,U,V of the ball as stored in the film; empty = learn it from the film'); a.add_argument('--players', help='JSON {"t": [...], "feet": [[[X, Y], ...], ...]}: where the players stand; without it link_p is careful everywhere'); a.add_argument('--room', type=int, default=ROOM, help='MB for the pictures'); a.add_argument('--traits', action='store_true', help='write what conf is made of (for its calibration)')
    a = a.parse_args(argv); ff = shlex.split(a.ffmpeg); film = Film(a.film, ff)
    with open(a.court) as fh: doc = json.load(fh)
    cam_at = cameras(doc, film); layout = doc.get('layout') or B.LAYOUT; spans = spans_of(a.spans) if a.spans else [(film.start, film.end)]; players = None
    if a.players:
        with open(a.players) as fh: players = player_track(json.load(fh))
    if a.spans:
        for s in spans:
            if s[0] > film.end or s[1] < film.start: raise SystemExit(f'--spans: {s[0]}-{s[1]} is outside the film ({film.start:.2f} to {film.end:.2f} s)')
            if not stretches(cam_at, *s): raise SystemExit(f'no camera for {s[0]}-{s[1]} s in {a.court}: the phone moved there or was not measured')
    q = time.time()
    if a.ball: look = Look([float(x) for x in a.ball.split(',')], True); ball = dict(yuv=[float(x) for x in look.col], source='given', frames=0, tried=[])
    else: look, ball = learn(film, cam_at, spans, a.room)
    ball['seconds'] = round(time.time() - q, 2); print(f"ball colour {ball['yuv']}: {ball['source']}, {ball['frames']} frames, {ball['seconds']} s", flush=True); out = dict(film=film.facts(), ball=ball, spans=[]); save(out, a.out)
    for t0, t1 in spans:
        r = run_span(film, cam_at, t0, t1, look, layout, players, a.room, a.traits); out['spans'].append(r); save(out, a.out); print(f"{t0:.2f}-{t1:.2f}: {len(r['frames'])} places, {len(r['contacts'])} contacts, decode {r['seconds']['decode']} s, find {r['seconds']['find']} s", flush=True)


if __name__ == '__main__': main()
