#!/usr/bin/env python3
"""ball_exact.py: where is the ball in each frame, to about one pixel of the 4K film, and when does it touch something?

  python ball_exact.py --film IN.MOV --court court.json --spans "3324-3326,3416-3418" --out ball.json
  python ball_exact.py --film IN.MOV --court court.json --out ball.json            (the whole film)

It works on the film's own unshrunk pixels (YUV as stored, 8 bit) and uses no neural net. The stages:
  1. candidates  each frame, a map of "ball colour AND new here", round spots at seven sizes on that map, then each spot
                 is measured in native pixels (centre of the blob, or of the streak).
  2. path        the best single way through the candidates of all frames (exact dynamic programme).
  3. snap        the ball's own shape (a disc, or a disc drawn out by its speed) is fitted at each place of the path and
                 in its gaps, with the ball's own colour in this stretch.
  4. flights     the path is cut in flights that obey gravity and drag in the real court (camera from court.json). What
                 does not fall (a ball in a pocket, a cap, a shoe) is taken out and the path is searched again.
  5. guided      where a flight says that the ball must be, a second look with a lower bar; at a lost contact each
                 moment and surface (floor, glass) is tried and the picture chooses.
  6. contacts    the moments between the flights: kind with its chance, time, place with an error size, and link_p, the
                 chance that no contact hides between two contacts.
A place that no flight explains is left out: "not seen" is better than wrong. Every number below is a size in metres or
seconds, a share of the ball's size in the picture, or a property of 8 bit 4:2:0 film; none is a place in one film.

Output: {'spans': [{'t0', 't1', 'frames': [{t, u, v, d, ends, conf, how}], 'contacts': [...], 'unseen': [[t0, t1]]}]}
u, v are pixels of the whole frame. conf >= 0.8 is a sure place. A frame that is not listed: the ball was not seen."""
import argparse, json, math, os, re, subprocess, sys, threading, time
import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)

BALL_D = 0.066      # m: a padel ball (6.35-6.77 cm by the rules)
V_MAX = 55.0        # m/s (200 km/h): faster than any padel stroke; it limits how far the ball can go in one frame
RADII = (4, 6, 9, 13, 19, 28, 40)     # px, native: a ball is 8 px wide at the far glass and 80 px beside the camera of a 4K film; steps of 1.45
K_SPOTS = 14        # spots kept in one frame: the ball is among the best 14 whenever it is on the map at all (measured)
BG_EVERY = 0.25     # s: the still background is made again this often (light changes slowly)
BG_HALF = 1.2       # s: the background is the median of nine pictures over this time to each side; a player stands still for less


class Clip:
    """One stretch of film: pts (n,), Y (n, H, W) native, U, V (n, H/2, W/2), all uint8; (x0, y0) = the crop's corner."""
    def __init__(self, pts, Y, U, V, x0=0, y0=0):
        self.pts = np.asarray(pts, float); self.Y, self.U, self.V, self.x0, self.y0 = Y, U, V, x0, y0
        self.n = len(Y); self.H, self.W = Y.shape[1:]
        d = np.diff(self.pts); self.dt = float(np.median(d)) if len(d) else 1 / 60
        self.tf = (self.pts - self.pts[0]) / self.dt          # time in frames, true to the variable frame times
        self._bg = {}; self._y2 = {}

    def bg(self, i):
        step = max(1, int(round(BG_EVERY / self.dt))); b = i // step
        if b not in self._bg:
            w = min(int(round(BG_HALF / self.dt)), (self.n - 1) // 2)
            c = min(max(b * step + step // 2, w), self.n - 1 - w)
            ix = np.linspace(c - w, c + w, 9).round().astype(int)
            if len(self._bg) > 3: self._bg.pop(min(self._bg))
            y = med9([self.Y[j] for j in ix])
            self._bg[b] = (y, half(y), med9([self.U[j] for j in ix]), med9([self.V[j] for j in ix]))
        return self._bg[b]


    def y2(self, i):
        if i not in self._y2:
            if len(self._y2) > 40: self._y2.pop(min(self._y2))
            self._y2[i] = half(self.Y[i])
        return self._y2[i]

    def refs(self, i, small=False):
        """The pictures that a ball in frame i must differ from: the background, and STAY s before and after."""
        by, by2, bu, bv = self.bg(i); k = max(2, int(round(STAY / self.dt)))
        return [(by2 if small else by, bu, bv)] + [((self.y2(j) if small else self.Y[j]), self.U[j], self.V[j]) for j in (i - k, i + k) if 0 <= j < self.n]


def med9(a):
    """The exact median of nine pictures, by a fixed net of min and max steps."""
    a = list(a)
    for i, j in ((1, 2), (4, 5), (7, 8), (0, 1), (3, 4), (6, 7), (1, 2), (4, 5), (7, 8), (0, 3), (5, 8), (4, 7), (3, 6), (1, 4), (2, 5), (4, 7), (4, 2), (6, 4), (4, 2)):
        a[i], a[j] = cv2.min(a[i], a[j]), cv2.max(a[i], a[j])
    return a[4]


def half(y): return cv2.resize(y, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)


def ramp(a, lo, hi): return np.clip((a - lo) * (1.0 / (hi - lo)), 0, 1)


STAY = .12          # s: a ball has left its own picture after this time; the wall that a player uncovers has not


def change(p, q):
    """How much two YUV pictures differ, in grey levels (chroma counts double: its range is about half)."""
    return np.abs(p[0] - q[0]) + 2 * np.abs(p[1] - q[1]) + 2 * np.abs(p[2] - q[2])


def likeness(now, refs, lum=(125, 170)):
    """0..1 for each pixel: ball colour (bright, yellow side of grey, neither red nor green) AND new here: different
    from the background and from the same place STAY seconds before and after. now, refs: (Y, U, V) pictures."""
    y, u, v = now = [a.astype(np.float32) for a in now]
    ch = None
    for r in refs:
        c = change(now, [a.astype(np.float32) for a in r]); ch = c if ch is None else np.minimum(ch, c)
    return ramp(128 - u, 0, 10) * ramp(y, *lum) * np.exp(-((v - 127) / 7) ** 2) * ramp(ch, 8, 30)


def spots(P):
    """Round bright places of a half-size likeness map, best first: (score, x, y, radius) in NATIVE pixels."""
    out = []
    for r in RADII:
        r2 = r / 2; q = 4 if r2 >= 9 else 2 if r2 >= 6 else 1
        A = P if q == 1 else cv2.resize(P, None, fx=1 / q, fy=1 / q, interpolation=cv2.INTER_AREA)
        s = r2 / q / 1.41
        G = (cv2.GaussianBlur(A, (0, 0), s) - cv2.GaussianBlur(A, (0, 0), 1.6 * s)) / .31
        ys, xs = np.nonzero((G >= cv2.dilate(G, np.ones((3, 3)))) & (G > .12))
        out += [(float(G[y, x]), 2 * ((x + .5) * q - .5) + .5, 2 * ((y + .5) * q - .5) + .5, r) for y, x in zip(ys, xs)]
    out.sort(reverse=True); keep = []
    for c in out:
        if all((c[1] - k[1]) ** 2 + (c[2] - k[2]) ** 2 > (.8 * max(c[3], k[3])) ** 2 for k in keep): keep.append(c)
        if len(keep) >= K_SPOTS: break
    return keep


def patch(clip, i, x, y, R):
    """Native patch round crop position (x, y): (Y, U, V) with the chroma enlarged to native, the same for each
    reference picture, and the patch's corner."""
    X0 = max(0, int(x) - R) & ~1; Y0 = max(0, int(y) - R) & ~1; X1 = min(clip.W, (int(x) + R + 2) & ~1); Y1 = min(clip.H, (int(y) + R + 2) & ~1)
    if X1 - X0 < 6 or Y1 - Y0 < 6: return None
    s = np.s_[Y0:Y1, X0:X1]; h = np.s_[Y0 // 2:Y1 // 2, X0 // 2:X1 // 2]
    up = lambda a: cv2.resize(a[h], (X1 - X0, Y1 - Y0), interpolation=cv2.INTER_LINEAR)
    cut = lambda q: (q[0][s], up(q[1]), up(q[2]))
    return cut((clip.Y[i], clip.U[i], clip.V[i])), [cut(q) for q in clip.refs(i)], X0, Y0


def measure(clip, i, x, y, r):
    """The ball itself in unshrunk pixels near (x, y): centre, long and short axis, angle, or None. The centre is the
    likeness-weighted middle of the connected blob, so for a streak it is the middle of the ball's path in this frame."""
    p = patch(clip, i, x, y, int(max(14, 3.2 * r)))
    if p is None: return None
    P = likeness(p[0], p[1]); X0, Y0 = p[2:]
    cx, cy = x - X0, y - Y0; h, w = P.shape
    yy, xx = np.mgrid[0:h, 0:w]
    near = (xx - cx) ** 2 + (yy - cy) ** 2 <= max(3, .8 * r) ** 2
    if not near.any(): return None
    pk = float(P[near].max())
    if pk < .12: return None
    n, lab, st, _ = cv2.connectedComponentsWithStats((P > .4 * pk).astype(np.uint8), connectivity=4)
    ids = np.bincount(lab[near & (lab > 0)], minlength=n); j = int(ids.argmax())
    if ids[j] == 0: return None
    m = lab == j; W = P * m; s = float(W.sum())
    ux, uy = float((W * xx).sum() / s), float((W * yy).sum() / s)
    dx, dy = xx - ux, yy - uy
    a, b, c = float((W * dx * dx).sum() / s), float((W * dy * dy).sum() / s), float((W * dx * dy).sum() / s)
    q = math.sqrt(max(0, (a - b) ** 2 + 4 * c * c)); l1, l2 = (a + b + q) / 2, max(.2, (a + b - q) / 2)
    area = int(m.sum()); x0, y0, bw, bh = st[j][:4]
    cut = (x0 <= 0 and X0 > 0) or (y0 <= 0 and Y0 > 0) or (x0 + bw >= w and X0 + w < clip.W) or (y0 + bh >= h and Y0 + h < clip.H)
    return dict(x=ux + X0, y=uy + Y0, major=4 * math.sqrt(l1), minor=4 * math.sqrt(l2), ang=.5 * math.atan2(2 * c, a - b), area=area, peak=pk,
                fill=area / max(1., math.pi * 4 * math.sqrt(l1 * l2)), cut=cut)


def candidates(clip):
    """Per frame a list of (x, y, score, minor, major, angle, snapped), best first, one per object."""
    out = []
    for i in range(clip.n):
        P = likeness((clip.y2(i), clip.U[i], clip.V[i]), clip.refs(i, True)); row = []
        for s, x, y, r in spots(P):
            m, q = None, r
            for _ in range(4):                          # a streak can be longer than the first window: open it
                m = measure(clip, i, x, y, q)
                if m is None or not m['cut'] or q > 60: break
                q *= 1.8
            ok = m is not None and not m['cut'] and m['fill'] > .55 and m['minor'] < 4 * r
            row.append((m['x'], m['y'], s, m['minor'], m['major'], m['ang'], 1) if ok else (x, y, s, 2. * r, 2. * r, 0., 0))
        row.sort(key=lambda c: (-c[6], -c[2])); keep = []
        for c in row:
            if all(inside(c, k) > 1 for k in keep): keep.append(c)
        keep.sort(key=lambda c: -c[2]); out.append(keep)
    return out


def inside(c, k):
    """1 = c lies on the edge of k's ellipse (with 1.5 px to spare), under 1 = inside."""
    dx, dy = c[0] - k[0], c[1] - k[1]; ca, sa = math.cos(k[5]), math.sin(k[5])
    return math.hypot((dx * ca + dy * sa) / (k[4] / 2 + 1.5), (dy * ca - dx * sa) / (k[3] / 2 + 1.5))


# ---------------------------------------------------------------- track
def reach(d): return V_MAX / 60 * d / BALL_D       # px a ball of picture size d can go in one frame


MAX_SKIP = 4        # a pair of points may lie this many frames apart (a blink behind a post or a hand)
KINK = 2.5          # the price of a contact: about three clear sightings
SKIP = .35          # the price of a frame without a sighting inside a run
JOIN = 3.0          # the price of losing the ball and finding it again


def path(clip, C):
    """The best single-ball path through the candidates (exact dynamic programme over pairs of sightings): it earns the
    scores of its sightings and pays for bends, missed frames and restarts. Returns a list of runs {frame: candidate}.
    A flight is almost straight over two steps, so a bend costs; a contact bends a lot, so the cost of one bend has a cap."""
    n, tf = clip.n, clip.tf; K = max(1, max((len(c) for c in C), default=1))
    A = np.full((n, K, 5), np.nan)
    for i, row in enumerate(C):
        for j, c in enumerate(row): A[i, j] = c[:5]
    S = np.where(np.isnan(A[..., 2]), -1e9, A[..., 2] - .15)
    NEG = -1e8
    V = np.full((n, MAX_SKIP, K, K), NEG); back = np.full((n, MAX_SKIP, K, K), -1, np.int64); join = {}
    E = np.full((n, K), NEG); Eg = np.zeros((n, K), int)
    hist = int(round(1.0 / clip.dt))
    with np.errstate(invalid='ignore', divide='ignore'):
        for i in range(1, n):
            for g in range(1, MAX_SKIP + 1):
                a = i - g
                if a < 0: continue
                Pa, Pb = A[a], A[i]                                        # a: earlier point, b: this frame
                d = .5 * (Pa[:, None, 3] + Pb[None, :, 3]); h = tf[i] - tf[a]
                D = Pb[None, :, :2] - Pa[:, None, :2]; dist = np.hypot(D[..., 0], D[..., 1])
                okp = (dist <= reach(d) * h) & (np.abs(np.log(Pa[:, None, 3] / Pb[None, :, 3])) < .9)
                gain = S[i][None, :] - SKIP * (g - 1)
                # start of a run: from nothing, or joined to an earlier run that this place can be reached from
                st = np.zeros(K); sj = np.full(K, -1, np.int64)
                k0 = max(0, a - hist)
                if a - 3 > k0:
                    q = E[k0:a - 3]; pos = A[k0:a - 3, :, :2]; gg = (a - np.arange(k0, a - 3))[:, None]
                    for ja in range(K):
                        if np.isnan(Pa[ja, 0]): continue
                        far = np.hypot(pos[..., 0] - Pa[ja, 0], pos[..., 1] - Pa[ja, 1])
                        w = np.where(far <= .6 * reach(max(Pa[ja, 3], 6)) * gg, q - .03 * gg, NEG) - JOIN
                        z = int(np.argmax(w))
                        if w.flat[z] > 0: st[ja] = w.flat[z]; sj[ja] = (k0 + z // K) * K + z % K
                val = st[:, None] - 1. + S[a][:, None] + gain; bk = -2 - np.broadcast_to(sj[:, None], (K, K)).astype(np.int64) - 1
                # go on from a pair (z -> a) to (a -> i)
                for g2 in range(1, MAX_SKIP + 1):
                    z = a - g2
                    if z < 0: continue
                    h2 = tf[a] - tf[z]
                    pred = A[a][None, :, :2] + (A[a][None, :, :2] - A[z][:, None, :2]) * (h / h2)        # (Kz, Ka, 2)
                    sp = np.hypot(*(np.moveaxis(A[a][None, :, :2] - A[z][:, None, :2], -1, 0))) * (h / h2)
                    tol = (2. + .12 * A[a][None, :, 3] + .10 * sp) * (1 + .3 * (h - 1))
                    for jb in range(K):
                        if np.isnan(Pb[jb, 0]): continue
                        e = np.hypot(Pb[jb, 0] - pred[..., 0], Pb[jb, 1] - pred[..., 1]) / tol
                        w = V[a, g2 - 1] - np.minimum(.25 * e * e, KINK) ; w = np.where(np.isnan(w), NEG, w)
                        zz = np.argmax(w, 0); v = w[zz, np.arange(K)] + gain[0, jb]
                        better = v > val[:, jb]
                        val[better, jb] = v[better]; bk[better, jb] = ((g2 - 1) * K + zz)[better]
                val = np.where(okp & ~np.isnan(val), val, NEG)
                V[i, g - 1] = val; back[i, g - 1] = bk
            f = V[i].reshape(MAX_SKIP * K, K); z = f.argmax(0); E[i] = f[z, np.arange(K)]; Eg[i] = z
    i, jb = np.unravel_index(np.argmax(E), E.shape); runs = []
    if E[i, jb] <= 0: return []
    run = {int(i): C[i][jb]}; g, ja = divmod(int(Eg[i, jb]), K)
    while True:
        a = i - g - 1; run[int(a)] = C[a][ja]; b = int(back[i, g, ja, jb])
        if b >= 0: i, jb = a, ja; g, ja = divmod(b, K); continue
        runs.append(dict(sorted(run.items()))); q = -(b + 1) - 2
        if q < 0: break
        i, jb = divmod(q, K); run = {int(i): C[i][jb]}; g, ja = divmod(int(Eg[i, jb]), K)
    return runs[::-1]


# ---------------------------------------------------------------- fit the ball's own shape
def capsule(D, L, ang):
    """The picture of a ball of size D that moves L px while the shutter is open: a disc, or a disc pulled out along
    the way. Soft edge of one pixel, with a rim of empty picture round it so that the fit wants an edge on all sides."""
    m = max(2., .3 * D); R = int(math.ceil((D + L) / 2 + m)); yy, xx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
    ca, sa = math.cos(ang), math.sin(ang); a = xx * ca + yy * sa; b = yy * ca - xx * sa
    d = np.hypot(np.maximum(np.abs(a) - L / 2, 0), b) - D / 2
    return np.clip(.5 - d / 1.5, 0, 1), (d <= m).astype(np.float32)


def own_colour(clip, run):
    """Middle colour (Y, U, V) of the ball over a run: the pixel at the heart of each clear sighting."""
    q = []
    for i, c in run.items():
        x, y = int(round(c[0])), int(round(c[1]))
        if c[6] and 1 < x < clip.W - 2 and 1 < y < clip.H - 2:
            q.append((float(clip.Y[i][y - 1:y + 2, x - 1:x + 2].mean()), float(clip.U[i][y // 2, x // 2]), float(clip.V[i][y // 2, x // 2])))
    return np.median(np.array(q), 0) if len(q) >= 3 else np.array([205., 100., 127.])


def ballness(p, refs, col):
    """How much each pixel looks like THIS ball: 1 = its colour, 0 = grey, blue, red, dark or not new."""
    y, u, v = now = [a.astype(np.float32) for a in p]; ch = None
    for r in refs:
        c = change(now, [a.astype(np.float32) for a in r]); ch = c if ch is None else np.minimum(ch, c)
    s = max(6., 128 - col[1])
    return np.clip((128 - u) / s, 0, 1.15) * np.exp(-((v - col[2]) / 7) ** 2) * ramp(y, .55 * col[0], .8 * col[0]) * ramp(ch, 6, 24)


def matte(p, refs, col):
    """How far each pixel went from its own background to the ball's colour (0..1). It finds the ball behind the net
    mesh or on a pale board, where half of the colour is lost; it needs a still background, so only a guided look uses it."""
    now = [a.astype(np.float32) for a in p]; out = None
    for r in refs:
        r = [a.astype(np.float32) for a in r]; w = (1, 2, 2); up = sum(k * k * (a - b) * (c - b) for k, a, b, c in zip(w, now, r, col)); dn = sum(k * k * (c - b) ** 2 for k, b, c in zip(w, r, col))
        m = np.clip(up / np.maximum(dn, 30. ** 2), 0, 1.15); out = m if out is None else np.minimum(out, m)
    return out


def fit(clip, i, centres, rad, D, vels, col, expo, soft, look=ballness):
    """Best place of a ball of size D near one of the centres (within rad px): (x, y, match, contrast, L, ang) or None.
    match = correlation of the picture with the ball's shape, contrast = ball colour inside minus outside."""
    if not centres: return None
    cx = [c[0] for c in centres]; cy = [c[1] for c in centres]; best = None
    Lm = max([0] + [expo * math.hypot(*v) for v in vels]); R = int(rad + (D + Lm) / 2 + max(2, .3 * D) + 3 + max(max(cx) - min(cx), max(cy) - min(cy)) / 2)
    x, y = (max(cx) + min(cx)) / 2, (max(cy) + min(cy)) / 2
    if not (-R < x < clip.W + R and -R < y < clip.H + R): return None
    p = patch(clip, i, x, y, R)
    if p is None: return None
    F = look(p[0], p[1], col).astype(np.float32); X0, Y0 = p[2:]
    for vx, vy in vels:
        L = expo * math.hypot(vx, vy); T, M = capsule(D, L, math.atan2(vy, vx)); r = T.shape[0] // 2
        G = cv2.copyMakeBorder(F, r, r, r, r, cv2.BORDER_REPLICATE)
        N = cv2.matchTemplate(G, T, cv2.TM_CCOEFF_NORMED, mask=M); N = np.nan_to_num(N, nan=0, posinf=0, neginf=0)
        yy, xx = np.mgrid[0:N.shape[0], 0:N.shape[1]]
        d = np.min([np.hypot(xx + X0 - a, yy + Y0 - b) for a, b in centres], 0)
        W = np.where(d <= rad, N - .25 * (d / soft) ** 2 / (1 + (d / soft) ** 2), -9)
        k = int(W.argmax()); b, a = divmod(k, W.shape[1])
        if W[b, a] < -1 or (best and W[b, a] <= best[0]): continue
        sub = lambda l, c, h: float(np.clip(.5 * (l - h) / (l - 2 * c + h), -.5, .5)) if l - 2 * c + h < 0 else 0.
        fx = sub(N[b, a - 1], N[b, a], N[b, a + 1]) if 0 < a < N.shape[1] - 1 else 0; fy = sub(N[b - 1, a], N[b, a], N[b + 1, a]) if 0 < b < N.shape[0] - 1 else 0
        w = G[b:b + 2 * r + 1, a:a + 2 * r + 1]; In = float((w * T).sum() / T.sum()); Q = M * (1 - T); Out = float((w * Q).sum() / Q.sum())
        best = (float(W[b, a]), a + X0 + fx, b + Y0 + fy, float(N[b, a]), In - Out, L, math.atan2(vy, vx))
    return best and best[1:]


def exposure(runs, tf):
    """Share of the frame time that the shutter is open, read from the streaks: (long - short axis) / speed."""
    q = []
    for r in runs:
        k = sorted(r)
        for a, b, c in zip(k, k[1:], k[2:]):
            v = math.hypot(r[c][0] - r[a][0], r[c][1] - r[a][1]) / (tf[c] - tf[a])
            if c - a == 2 and r[b][6] and v > 1.2 * r[b][3]: q.append((r[b][4] - r[b][3]) / v)
    return float(np.clip(np.median(q), .02, 1)) if len(q) >= 5 else .25


def snap(clip, runs):
    """Fit the ball's shape at every place of every run, in the gaps of a run, and past its two ends.
    Returns runs {frame: (x, y, D, match, contrast, L, ang, found)}; found: 0 from the coarse search, 1 guided."""
    expo = exposure(runs, clip.tf); tf = clip.tf; out = []
    for run in runs:
        col = own_colour(clip, run); ks = np.array(sorted(run)); mi = np.array([run[k][3] if run[k][6] else np.nan for k in ks])
        def size(i):
            w = mi[np.abs(ks - i) <= 8]; w = w[~np.isnan(w)]
            if not len(w): w = mi[~np.isnan(mi)]
            return float(np.median(w)) if len(w) else float(np.median([run[k][3] for k in ks]))
        P = {int(k): (run[k][0], run[k][1], size(k), .5, .5, 0, 0, 0) for k in ks}
        for turn in range(2):
            new = {}
            for i in range(min(P), max(P) + 1):
                D = size(i); bef = [k for k in range(i - 3, i) if k in P]; aft = [k for k in range(i + 1, i + 4) if k in P]; pr, vs = [], []
                for q in (bef[::-1], aft):
                    if len(q) >= 2:
                        h = tf[q[0]] - tf[q[1]]; v = ((P[q[0]][0] - P[q[1]][0]) / h, (P[q[0]][1] - P[q[1]][1]) / h)
                        pr.append((P[q[0]][0] + v[0] * (tf[i] - tf[q[0]]), P[q[0]][1] + v[1] * (tf[i] - tf[q[0]]))); vs.append(v)
                if bef and aft:
                    a, b = bef[-1], aft[0]; h = tf[b] - tf[a]; v = ((P[b][0] - P[a][0]) / h, (P[b][1] - P[a][1]) / h)
                    pr.append((P[a][0] + v[0] * (tf[i] - tf[a]), P[a][1] + v[1] * (tf[i] - tf[a]))); vs.append(v)
                sp = max([math.hypot(*v) for v in vs], default=0)
                cs = ([P[i][:2]] if i in P else []) + pr
                m = fit(clip, i, cs, max(3., .45 * D + .08 * sp), D, vs or [(0, 0)], col, expo, max(3., .5 * D))
                if m and m[2] > .45 and m[3] > .12: new[i] = (m[0], m[1], D, m[2], m[3], m[4], m[5], 0 if i in run else 1)
            if len(new) < 2: break
            P = new
        if len(P) < 3: continue
        for way in (1, -1):                                       # past the ends, one frame at a time
            miss = 0; i = (max(P) if way > 0 else min(P))
            while miss < 3:
                i += way
                if not 0 <= i < clip.n: break
                q = sorted((k for k in P if 0 < (i - k) * way <= 7 + miss), key=lambda k: -k * way)[:6]
                if len(q) < 3: break
                t = np.array([tf[k] - tf[i] for k in q]); dg = 2 if len(q) >= 5 else 1
                cx, cy = np.polyfit(t, [P[k][0] for k in q], dg), np.polyfit(t, [P[k][1] for k in q], dg); D = P[q[0]][2]
                v = (cx[-2], cy[-2]); m = fit(clip, i, [(cx[-1], cy[-1])], max(3., .4 * D) * (1 + .4 * miss) + .05 * math.hypot(*v), D, [v], col, expo, max(3., .5 * D))
                if m and m[2] > .6 and m[3] > .18: P[i] = (m[0], m[1], D, m[2], m[3], m[4], m[5], 1); miss = 0
                else: miss += 1
        out.append(dict(sorted(P.items())))
    return out, expo


# ---------------------------------------------------------------- flights: gravity in the real court
G9 = np.array([0, 0, -9.81])
A_SIG = 5.0         # m/s2: air drag and spin may change the acceleration this much (drag is 8 m/s2 at 20 m/s)
BREAK = 14.0        # price of one more flight, in chi-square: 9 free numbers need this much to be real (1 % level: 21.7, minus the prior's 3)
F_MAX = 75          # frames: the longest single flight


class Flights:
    """Split a run in flights. In a flight the ball obeys P(t) = P0 + V t + a t2 / 2 with a close to gravity; the camera
    turns this into linear equations, so every start and end can be tried (sums of the equations, then one solve)."""
    def __init__(self, cam, run, tf, dt, x0=0, y0=0):
        self.cam = cam; self.dt = dt; self.k = np.array(sorted(run)); n = len(self.k)
        self.t = tf[self.k] * dt; self.t0 = float(self.t.mean()); self.uv = np.array([(run[k][0] + x0, run[k][1] + y0) for k in self.k]); self.D = np.array([run[k][2] for k in self.k])
        self.Rm = np.array(cam.R); self.T = np.array(cam.t); self.sig = .8 + .03 * self.D
        A = np.zeros((n, 3, 9)); b = np.zeros((n, 3))
        for q in range(n):
            nx, ny = cam.undistort_norm(*self.uv[q]); Z = cam.f * BALL_D / max(2., self.D[q] - EDGE); w = cam.f / Z / self.sig[q]; s = self.t[q] - self.t0
            for r, (row, c, ww) in enumerate(((self.Rm[0] - nx * self.Rm[2], self.T[0] - nx * self.T[2], w), (self.Rm[1] - ny * self.Rm[2], self.T[1] - ny * self.T[2], w), (self.Rm[2], self.T[2] - Z, 1 / (.8 * Z)))):
                A[q, r] = ww * np.concatenate([row, row * s, row * s * s / 2]); b[q, r] = -ww * c
        z = lambda a: np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, 0)])
        self.N = z(np.einsum('qri,qrj->qij', A, A)); self.b = z(np.einsum('qri,qr->qi', A, b)); self.c = z((b * b).sum(1))
        self.pN = np.diag([1e-6] * 6 + [1 / A_SIG ** 2] * 3); self.pb = self.pN @ np.concatenate([np.zeros(6), G9]); self.pc = (G9 ** 2).sum() / A_SIG ** 2

    def solve(self, i, j, skip=()):
        """Best flight through points i..j-1: (chi-square, the 9 numbers). i, j may be arrays."""
        N = self.N[j] - self.N[i] + self.pN; b = self.b[j] - self.b[i] + self.pb; c = self.c[j] - self.c[i] + self.pc
        x = np.linalg.solve(N, b[..., None])[..., 0]
        return c - (x * b).sum(-1), x

    def at(self, x, t):
        s = np.atleast_1d(t) - self.t0; P = x[:3] + x[3:6] * s[:, None] + x[6:] * s[:, None] ** 2 / 2
        return P, x[3:6] + x[6:] * s[:, None]

    def uv_at(self, x, t):
        P, _ = self.at(x, t); q = P @ self.Rm.T + self.T; z = np.maximum(q[:, 2], .2); a, b = q[:, 0] / z, q[:, 1] / z; d = 1 + self.cam.k1 * (a * a + b * b)
        return np.stack([self.cam.f * a * d + self.cam.cx, self.cam.f * b * d + self.cam.cy], 1)

    def split(self):
        n = len(self.k); I, J = np.meshgrid(np.arange(n), np.arange(n + 1), indexing='ij'); m = (J > I) & (J - I <= F_MAX)
        C = np.full((n, n + 1), np.inf); C[m] = self.solve(I[m], J[m])[0]
        best = np.full(n + 1, np.inf); best[0] = 0; fr = np.zeros(n + 1, int)
        for j in range(1, n + 1):
            v = best[:j] + C[:j, j] + BREAK; fr[j] = int(v.argmin()); best[j] = v[fr[j]]
        out = []; j = n
        while j > 0: out.append((int(fr[j]), j)); j = fr[j]
        return out[::-1]


DRAG = 0.0197       # 1/m: ball_3d.DRAG_K
EDGE = 1.2          # px: the soft edge makes the ball look this much too big (colour is stored at half size)


class Flight:
    """One flight fitted in real pixels: gravity and drag are known, a small free acceleration takes the spin.
    data: (t, u, v, D) rows. Use at(t) -> place and speed in the court, uv(t) -> picture."""
    def __init__(self, cam, t, uv, D, x0=None, spin=2.0, size_sd=.15):
        self.cam = cam; self.Rm = np.array(cam.R); self.T = np.array(cam.t); self.t = np.asarray(t, float); self.tm = float(self.t.mean()); self.uvs = np.asarray(uv, float); self.D = np.asarray(D, float); self.n = len(self.t)
        sg = .7 + .03 * self.D; Z = cam.f * BALL_D / np.maximum(2., self.D - EDGE); w = np.ones(self.n)
        if x0 is None:                                          # start: straight line at the depth that the size gives
            q = np.array([cam.undistort_norm(*p) for p in self.uvs]); W = (np.column_stack([q * Z[:, None], Z]) - self.T) @ self.Rm; dg = 1 if self.n > 1 else 0
            c = np.polyfit(self.t - self.tm, W, dg) if self.n > 1 else np.vstack([0 * W[0], W[0]]); x0 = np.concatenate([c[1], c[0], [0, 0, 0]])
        x = np.array(x0, float); prior = np.concatenate([np.full(6, 1e-3), np.full(3, 1 / spin)])
        for turn in range(12):
            x = self._keep(x); r, J = self._res(x); s = np.hypot(r[:, 0], r[:, 1]) / sg; w = 1 / np.maximum(1, s / 3) if turn > 2 else w   # Huber: one bad point does not bend the flight
            rz = (self._z / Z - 1) / (size_sd * math.sqrt(self.n)); Jz = self._Jz / Z[:, None] / (size_sd * math.sqrt(self.n))
            k = np.sqrt(w) / sg; A = np.vstack([J[:, 0] * k[:, None], J[:, 1] * k[:, None], Jz, np.diag(prior)]); b = np.concatenate([r[:, 0] * k, r[:, 1] * k, rz, x * prior * np.r_[np.zeros(6), np.ones(3)]])
            H = A.T @ A; dx = -np.linalg.solve(H + 1e-9 * np.eye(9), A.T @ b); m = max(np.abs(dx[:3]).max() / 3, np.abs(dx[3:6]).max() / 15, 1); x = x + dx / m
            if np.abs(dx).max() < 1e-4: break
        self.x = self._keep(x); r, _ = self._res(self.x); self.err = np.hypot(r[:, 0], r[:, 1]); self.cov = np.linalg.inv(H + 1e-9 * np.eye(9)); self.rms = float(np.sqrt((self.err ** 2).mean()))
        self.size_ratio = float(np.median(self._z / Z))

    def _keep(self, x):
        """Drag along the flight for the numbers x, as a table of what it adds to speed and place."""
        lo, hi = self.t.min() - self.tm - .35, self.t.max() - self.tm + .35; h = .01; g = np.array([0, 0, -9.81]); tab = {}
        for sgn, end in ((1, hi), (-1, lo)):
            P = np.zeros(3); dv = np.zeros(3); s = 0.; rows = [(0., *P, *dv)]
            while abs(s) < abs(end):
                V = x[3:6] + g * s + x[6:] * s + dv; sp = min(float(np.linalg.norm(V)), V_MAX); a = -DRAG * sp * V
                P = P + dv * (sgn * h) + a * h * h / 2; dv = dv + a * (sgn * h); s += sgn * h; rows.append((s, *P, *dv))
            tab[sgn] = np.array(rows)
        self._tab = np.vstack([tab[-1][:0:-1], tab[1]]); return x

    def at(self, t, x=None):
        x = self.x if x is None else x; s = np.atleast_1d(np.asarray(t, float)) - self.tm; T = self._tab; d = np.stack([np.interp(s, T[:, 0], T[:, q]) for q in range(1, 7)], 1); a = x[6:] + np.array([0, 0, -9.81])
        return x[:3] + x[3:6] * s[:, None] + a * s[:, None] ** 2 / 2 + d[:, :3], x[3:6] + a * s[:, None] + d[:, 3:]

    def _proj(self, P):
        q = P @ self.Rm.T + self.T; z = np.maximum(q[:, 2], .15); a, b = q[:, 0] / z, q[:, 1] / z; k = self.cam.k1; e = 1 + k * (a * a + b * b); f = self.cam.f
        return f * a * e + self.cam.cx, f * b * e + self.cam.cy, z, a, b

    def uv(self, t):
        u, v, *_ = self._proj(self.at(t)[0]); return np.stack([u, v], 1)

    def v_sd(self, t):
        """Error (1 sd) of the three speeds at time t."""
        s = float(t) - self.tm; J = np.concatenate([np.zeros((3, 3)), np.eye(3), s * np.eye(3)], 1); return np.sqrt(np.maximum(np.diag(J @ self.cov @ J.T), 0)) * max(1, self.rms / float(np.median(.7 + .03 * self.D)))

    def depth(self, t): return self._proj(self.at(t)[0])[2]

    def _res(self, x):
        P, _ = self.at(self.t, x); u, v, z, a, b = self._proj(P); f = self.cam.f; s = self.t - self.tm; B = np.concatenate([np.ones((self.n, 1)), s[:, None], s[:, None] ** 2 / 2], 1)
        R = self.Rm; du = (R[0] - a[:, None] * R[2]) * (f / z)[:, None]; dv = (R[1] - b[:, None] * R[2]) * (f / z)[:, None]
        ex = lambda d: np.concatenate([d * B[:, q:q + 1] for q in range(3)], 1)
        self._z = z; self._Jz = ex(np.tile(R[2], (self.n, 1)))
        return np.stack([u, v], 1) - self.uvs, np.stack([ex(du), ex(dv)], 1)


def pull(cam, t, uv, D):
    """How hard this object falls: vertical acceleration (m/s2) at the depth that its size gives, with its error. A ball
    in the air reads about -10 (-5..-16 with drag and spin), a ball in a pocket, a shoe or a hat reads 0."""
    F = Flight(cam, t, uv, D, spin=30.0); return float(F.x[8] - 9.81), float(math.sqrt(F.cov[8, 8])), F


def flights_of(cam, clip, run):
    """Cut a run in flights and check each: list of dict(ks, F, ok, why). ok: True = a ball in the air, False = not a
    ball in play, None = too short to tell."""
    if len(run) < 3: return []
    S = Flights(cam, run, clip.tf, clip.dt, clip.x0, clip.y0); out = []
    for i, j in S.split():
        ks = [int(k) for k in S.k[i:j]]
        if j - i < 4: out.append(dict(ks=ks, F=None, ok=None, why='short')); continue
        a, sd, _ = pull(cam, S.t[i:j], S.uv[i:j], S.D[i:j]); F = Flight(cam, S.t[i:j], S.uv[i:j], S.D[i:j])
        P, V = F.at(F.t[[0, -1]]); sp = float(np.linalg.norm(V, axis=1).max()); D = float(S.D[i:j].mean())
        why = ('not a flight' if F.rms > 2.5 + .06 * D else 'does not fall' if a - 2 * sd > -4 else 'too fast' if sp > V_MAX + 10 else
               'below the floor' if P[:, 2].max() < -.4 else 'outside' if not (-4 < P[:, 0].min() and P[:, 0].max() < 14 and -4 < P[:, 1].min() and P[:, 1].max() < 26) else
               'wrong size' if not .7 < F.size_ratio < 1.4 else '')
        out.append(dict(ks=ks, F=F, ok=not why, why=why, pull=(a, sd)))
    return out


def track(clip, cam, C, log=None):
    """Coarse candidates -> flights of one ball. Objects that do not fly are taken out and the path is searched again."""
    C = [list(c) for c in C]; bad = []
    for turn in range(6):
        runs, expo = snap(clip, path(clip, C)); fl = []; n = 0
        for r in runs:
            for f in flights_of(cam, clip, r):
                f['run'] = r; fl.append(f)
                if f['ok'] is False:
                    bad.append((turn, f['why'], f['ks'][0], f['ks'][-1]))
                    for k in f['ks']:
                        q = len(C[k]); C[k] = [c for c in C[k] if math.hypot(c[0] - r[k][0], c[1] - r[k][1]) > max(4, r[k][2])]; n += q - len(C[k])
        if not n: break
    if log is not None: log += bad
    return [f for f in fl if f['ok'] is not False], expo


SURFACES = {            # name: (axis, place in m, how far the fitted flight may be off that surface at the contact, share of speed kept across and along)
    'floor': (2, BALL_D / 2, .45, .75, .85), 'glass far': (1, 20., 3.0, .70, .88), 'glass near': (1, 0., 1.0, .70, .88), 'glass left': (0, 0., 1.0, .70, .88), 'glass right': (0, 10., 1.0, .70, .88)}


def field(clip, k, x, y, rad, D, vel, col, expo):
    """The match with the ball's shape at every place within rad px of (x, y): (map, x of column 0, y of row 0). A place
    without real contrast reads 0."""
    L = expo * math.hypot(*vel); T, M = capsule(D, L, math.atan2(vel[1], vel[0])); r = T.shape[0] // 2; p = patch(clip, k, x, y, int(rad) + r + 2)
    if p is None: return None
    out = None; Q = M * (1 - T)
    for how, least in ((ballness, .12), (matte, .08)):
        F = how(p[0], p[1], col).astype(np.float32); G = cv2.copyMakeBorder(F, r, r, r, r, cv2.BORDER_REPLICATE)
        N = np.nan_to_num(cv2.matchTemplate(G, T, cv2.TM_CCOEFF_NORMED, mask=M), nan=0, posinf=0, neginf=0)
        con = cv2.matchTemplate(G, (T / T.sum() - Q / Q.sum()).astype(np.float32), cv2.TM_CCORR); N = np.where(con > least, N, 0); out = N if out is None else np.maximum(out, N)
    return out, p[2], p[3]


def turn(clip, cam, f, B, k1, expo):
    """The flight f ends and the ball is lost: try every moment and surface for the contact, follow the ball that leaves
    it, and count how many frames show a ball there. B: the next flight or None (then a plain bounce tells the way).
    k1: first frame that is taken. Returns (surface, time, {frame: ('before'|'after', x, y)}, score) or None."""
    A = f['F']; dt = clip.dt; k0 = max(f['p']); K = [k for k in range(k0 + 1, min(k0 + 24, k1, clip.n))]
    if len(K) < 2: return None
    T = clip.tf * dt; best = None; hyp = []; g = np.array([0, 0, -9.81])
    for tb in np.arange(T[k0], T[K[-1]], dt / 4):
        P, V = A.at(tb); P, V = P[0], V[0]
        for name, (ax, at, tol, across, along) in SURFACES.items():
            if abs(P[ax] - at) > tol or (V[ax] > 0) != (at > 5) and ax < 2 or ax == 2 and V[2] > 0: continue
            V2 = V * along; V2[ax] = -V[ax] * across; hyp.append((name, tb, P, V2))
        if B is not None and np.hypot(*(A.uv(tb) - B.uv(tb))[0]) < 4: hyp.append(('next', tb, None, None))
    if not hyp: return None
    way = np.full((len(hyp), len(K), 2), np.nan); D = np.zeros(len(K)); vel = np.zeros((len(K), 2)); tk = T[K]; pre = A.uv(tk)
    for h, (name, tb, P, V) in enumerate(hyp):
        s = tk - tb; aft = s > 0; way[h] = pre
        if name == 'next': way[h][aft] = B.uv(tk[aft])
        elif aft.any(): q = P + V * s[aft, None] + g * s[aft, None] ** 2 / 2; u, v, *_ = A._proj(q); way[h][aft] = np.stack([u, v], 1)
    val = np.zeros((len(hyp), len(K))); pos = np.zeros((len(hyp), len(K), 2)); z = A.depth(tk)
    for q, k in enumerate(K):
        w = way[:, q] - (clip.x0, clip.y0); c = np.median(w, 0); D = cam.f * BALL_D / min(max(float(z[q]), 1), 26) * f['ds'] + EDGE; w = np.clip(w, c - 90, c + 90)
        lo, hi = w.min(0), w.max(0); m = field(clip, k, *((lo + hi) / 2), float((hi - lo).max()) / 2 + 5, D, tuple((A.uv(tk[q] + dt) - A.uv(tk[q]))[0] * .7), f['col'], expo)
        if m is None: continue
        N, X0, Y0 = m; r = 2 + (q > 3); big = cv2.dilate(N, np.ones((2 * r + 1, 2 * r + 1))); xi = np.round(w[:, 0] - X0).astype(int); yi = np.round(w[:, 1] - Y0).astype(int); ok = (xi >= 0) & (yi >= 0) & (xi < N.shape[1]) & (yi < N.shape[0])
        val[ok, q] = big[yi[ok], xi[ok]]
        for h in np.nonzero(ok)[0]:
            y0, x0 = max(0, yi[h] - r), max(0, xi[h] - r); w_ = N[y0:yi[h] + r + 1, x0:xi[h] + r + 1]; b, a = divmod(int(w_.argmax()), w_.shape[1]); pos[h, q] = (x0 + a + X0, y0 + b + Y0)
    score = np.clip(val - .5, -.06, .4); tot = np.array([max(np.cumsum(score[h])[max(0, int(np.searchsorted(tk, hyp[h][1]))):].max(initial=-9), -9) for h in range(len(hyp))])
    h = int(tot.argmax()); name, tb = hyp[h][:2]; same = [i for i in range(len(hyp)) if tot[i] > tot[h] - .03 and hyp[i][0] == name and abs(hyp[i][1] - tb) < 2.5 * dt]; tb = float(np.mean([hyp[i][1] for i in same]))
    seen = {k: ('before' if tk[q] <= hyp[h][1] else 'after', *pos[h, q], float(val[h, q])) for q, k in enumerate(K) if val[h, q] > .55 and q <= int(np.cumsum(score[h]).argmax())}
    aft = [k for k in seen if seen[k][0] == 'after']
    if not seen or name != 'next' and (not aft or len(seen) < 3): return None     # one frame after the contact is enough only when the way to it was seen too
    return name, tb, seen, float(tot[h])


def after_floor(F, t):
    """When and where does the flight F reach the floor after time t? (time, place) or None."""
    s = np.arange(0, .5, .002) + t; P, V = F.at(s); z = np.nonzero((P[:, 2] < BALL_D / 2) & (V[:, 2] < 0))[0]
    return None if not len(z) or not -1 < P[z[0], 0] < 11 or not -1 < P[z[0], 1] < 21 else (float(s[z[0]]), P[z[0]])


def meet(A, B, ta, tb):
    """When do two flights touch in the picture? (time, distance px) inside ta..tb."""
    s = np.arange(ta, tb + 1e-9, .0005); d = np.hypot(*(A.uv(s) - B.uv(s)).T); k = int(d.argmin()); return float(s[k]), float(d[k])


def guided(clip, cam, fl, expo, log=None):
    """Look again, in native pixels, where the flights say that the ball must be. fl: flights in time order.
    Returns points {frame: (x, y, D, match, contrast, L, ang, found)} and the flights (with .ks filled and refitted)."""
    tf, dt = clip.tf, clip.dt; off = np.array([clip.x0, clip.y0]); pts = {}
    fl = sorted([dict(f) for f in fl if f['F'] is not None], key=lambda f: f['ks'][0])
    for a, b in zip(fl, fl[1:]):                              # one ball: two flights can not share frames
        both = set(a['ks']) & set(b['ks'])
        if both:
            w = a if len(a['ks']) < len(b['ks']) else b; w['ks'] = [k for k in w['ks'] if k not in both]
    fl = [f for f in fl if len(f['ks']) >= 4]
    for f in fl: f['p'] = {k: f['run'][k] for k in f['ks']}; f['col'] = own_colour(clip, {k: (v[0], v[1], 0, 0, 0, 0, 1) for k, v in f['p'].items() if v[3] > .75})
    def refit(f):
        for _ in range(2):
            ks = sorted(f['p']); f['F'] = Flight(cam, tf[ks] * dt, [np.array(f['p'][k][:2]) + off for k in ks], [f['p'][k][2] for k in ks], x0=None)
            out = [k for k, e in zip(ks, f['F'].err) if e > max(4, .3 * f['p'][k][2])]
            if not out or len(ks) - len(out) < 4: break
            for k in out: f['p'].pop(k)
    def look(f, k, P=None, V=None, wide=0.):
        t = tf[k] * dt; F = f['F']
        if P is None: P, V = F.at(t); P, V = P[0], V[0]
        u, v, z, *_ = F._proj(P[None]); u2, v2, *_ = F._proj((P + V * dt)[None]); D = cam.f * BALL_D / float(z[0]) * f['ds'] + EDGE; vel = (float(u2[0] - u[0]), float(v2[0] - v[0])); c = (float(u[0]) - clip.x0, float(v[0]) - clip.y0)
        for n, how in enumerate((ballness, matte)):
            m = fit(clip, k, [c], max(2.5, .3 * D) + wide, D, [vel], f['col'], expo, max(3., .4 * D) + wide, how)
            if m and m[2] > (.5, .68)[n] and m[3] > (.12, .08)[n]: return (m[0], m[1], D, m[2], m[3], m[4], m[5], 1 + n)
    for f in fl:
        refit(f); f['ds'] = float(np.clip(np.median([(f['p'][k][2] - EDGE) * z / (cam.f * BALL_D) for k, z in zip(sorted(f['p']), f['F'].depth(tf[sorted(f['p'])] * dt))]), .85, 1.25))
    fl = reachable(fl)
    # inside a flight, and past its ends while the picture agrees
    for f in fl:
        ks = sorted(f['p'])
        for k in range(ks[0], ks[-1] + 1):
            if k not in f['p']:
                m = look(f, k)
                if m: f['p'][k] = m
        refit(f)
    for q, f in enumerate(fl):
        for way in (1, -1):
            other = fl[q + way] if 0 <= q + way < len(fl) else None; miss = 0; k = max(f['p']) if way > 0 else min(f['p']); new = 0
            while miss < 3:
                k += way
                if not 0 <= k < clip.n or (other and (k - (min(other['p']) if way > 0 else max(other['p']))) * way >= 0): break
                m = look(f, k, wide=.5 * miss)
                if m: f['p'][k] = m; miss = 0; new += 1
                else: miss += 1
            if new: refit(f)
    # where the ball is lost at a contact: try each moment and surface of the contact
    more = []
    for q, f in enumerate(fl):
        nx = fl[q + 1] if q + 1 < len(fl) else None; k0 = max(f['p']); k1 = min(nx['p']) if nx else clip.n
        if k1 - k0 < 3: continue
        r = turn(clip, cam, f, nx and nx['F'], k1, expo)
        if not r: continue
        f['turn'] = r; name, tb, seen, sc = r
        if log is not None: log.append((name, round(tb / dt, 2), sorted(seen), round(sc, 2)))
        p = {}
        for k, (side, x, y, m) in seen.items():
            D = cam.f * BALL_D / float(f['F'].depth(tf[k] * dt)[0]) * f['ds'] + EDGE; ends = f['F'].uv([tf[k] * dt, (tf[k] + 1) * dt]); vel = ends[1] - ends[0]
            z = [fit(clip, k, [(x, y)], 1.5, D, [tuple(vel * .7)], f['col'], expo, 9., how) for how in (ballness, matte)]; z = max((a for a in z if a), key=lambda a: a[2], default=None)
            row = (z[0], z[1], D, z[2], z[3], z[4], z[5], 3) if z and z[2] > m - .15 else (x, y, D, m, .1, 0., 0., 3)
            if nx and name != 'next':                                  # the way after the contact may be the start of the next known flight, or still this one
                a, b = (float(np.hypot(*(F.uv(tf[k] * dt)[0] - off - (x, y)))) for F in (f['F'], nx['F']))
                if min(a, b) < 3: side, p_to = ('before', None) if a < b else ('next', None)
            if side == 'next': nx['p'][k] = row; continue
            if side == 'before': f['p'][k] = row
            elif name == 'next': nx['p'][k] = row
            else: p[k] = row
        if p: more.append(dict(ks=sorted(p), p=p, F=None, ok=None, why='after ' + name, col=f['col'], ds=f['ds'], t_from=tb))
        refit(f)
        if nx: refit(nx)
        if not p and name != 'next': f['turn'] = ('next', tb, seen, sc)
        if len(p) >= 4:
            g = more[-1]; refit(g)
            if g['F'].rms > 2.5 or len(g['p']) < 4: g['F'] = None
    for f in fl + more: f['ks'] = sorted(f['p'])
    return apart(fl + more)


# ---------------------------------------------------------------- contacts
def apart(fl):
    """One ball is in one flight at a time: where two flights claim the same stretch, the one with more places keeps it."""
    fl = sorted((f for f in fl if f['p']), key=lambda f: (min(f['p']), max(f['p']))); q = 0
    while q + 1 < len(fl):
        a, b = fl[q], fl[q + 1]; lo, hi = min(b['p']), max(a['p'])
        if lo > hi: q += 1; continue
        w, k = (a, b) if len(a['p']) < len(b['p']) else (b, a); x, y = min(k['p']), max(k['p']); w['p'] = {i: v for i, v in w['p'].items() if i < x or i > y}
        if any(i < x for i in w['p']) and any(i > y for i in w['p']): w['p'] = {i: v for i, v in w['p'].items() if (i < x) == (sum(j < x for j in w['p']) * 2 > len(w['p']))}
        w['ks'] = sorted(w['p']); fl = sorted((f for f in fl if f['p']), key=lambda f: (min(f['p']), max(f['p']))); q = max(0, q - 1)
    return fl


def reachable(fl):
    """The ball can not jump in the court: a flight that starts too far (in metres) from where the one before it ended is
    another object. The one with fewer places goes. The depth comes from the size, so it is some 15 % off at each side: three
    times that is allowed."""
    fl = list(fl); q = 0
    while q + 1 < len(fl):
        a, b = fl[q], fl[q + 1]
        if a['F'] is None or b['F'] is None: q += 1; continue
        ta, tb = a['F'].t[-1], b['F'].t[0]; gap = float(np.linalg.norm(a['F'].at(ta)[0][0] - b['F'].at(tb)[0][0])); da, db = float(a['F'].depth(ta)[0]), float(b['F'].depth(tb)[0])
        if gap <= V_MAX * abs(tb - ta) + 1 + .45 * math.hypot(da, db): q += 1; continue
        fl.remove(a if len(a['p']) < len(b['p']) else b); q = max(0, q - 1)
    return fl


def join(cam, clip, fl):
    """Two flights that are one flight (a gap, a window's edge) become one again: the same numbers explain both."""
    off = np.array([clip.x0, clip.y0]); out = []
    for f in fl:
        g = out[-1] if out else None
        if g and g['F'] and f['F'] and not g.get('turn') and min(f['p']) - max(g['p']) < 15:
            p = {**g['p'], **f['p']}; ks = sorted(p); J = Flight(cam, clip.tf[ks] * clip.dt, [np.array(p[k][:2]) + off for k in ks], [p[k][2] for k in ks]); n, m = len(g['p']), len(f['p'])
            if J.rms < 1.25 * math.sqrt((n * g['F'].rms ** 2 + m * f['F'].rms ** 2) / (n + m)) + .15: g.update(p=p, ks=ks, F=J); g['turn'] = f.get('turn'); continue
        out.append(f)
    return out


NEAR = {'floor': .35, 'glass far': 2.0, 'glass near': .7, 'glass left': .7, 'glass right': .7}      # m: usual depth error of a fitted flight at that surface
SPREAD = 2.2        # px: how well the contact point is known in the picture (measured on the 14 checked near bounces, see the report)


def kinds(P, V1, V2, sd=0.):
    """Chance of each kind of contact, from the place and the two speeds (court axes): each surface must be there and must
    turn the ball the way a surface does. A racket can send the ball anywhere: it wins when no surface explains the turn.
    sd: error of the change of speed. V2 None: the way out was not measured, only the place speaks."""
    sc = {}; sp = float(np.linalg.norm(V1))
    for name, (ax, at, tol, across, along) in SURFACES.items():
        if (V1[ax] >= 0 if at < 5 else V1[ax] <= 0): continue
        W = V1 * along; W[ax] = -V1[ax] * across; sc[name] = ((P[ax] - at) / NEAR[name]) ** 2 + (0 if V2 is None else float(((V2 - W) ** 2 / ((1.2 + .18 * sp) ** 2 + np.square(sd))).sum()))
    if V2 is not None and V1[2] < 0 and V2[2] > 0 and P[2] < .8:          # in the corner of floor and glass the two contacts are 0-4 frames apart: one turn for the eye
        for name, (ax, at, tol, across, along) in SURFACES.items():
            if name != 'floor' and (V1[ax] < 0 if at < 5 else V1[ax] > 0):
                W = V1 * along * .85; W[ax] = -V1[ax] * across * .85; W[2] = -V1[2] * .75; sc['floor+' + name] = 1.5 + ((P[ax] - at) / NEAR[name]) ** 2 + float(((V2 - W) ** 2 / ((1.2 + .18 * sp) ** 2 + np.square(sd))).sum())
    if V2 is not None and P[2] < 1.15 and abs(P[1] - 10) < 1.0: sc['net'] = ((P[1] - 10) / .5) ** 2 + float((((V2 - np.array([V1[0] * .2, V1[1] * .1, 0])) / (1.2 + .12 * sp)) ** 2).sum())
    sc['racket'] = (7.0 if V2 is not None else 5.0) + max(0, P[2] - 3) ** 2 + max(0, .3 - P[2]) * 8
    w = {k: math.exp(-min(v, 60) / 2) for k, v in sc.items()}; t = sum(w.values()); return {k: v / t for k, v in w.items()}


def on_surface(cam, kind, u, v):
    """The place on the floor or glass that this picture point shows."""
    ax, at = SURFACES[kind][:2]; C, d = cam.ray(u, v); s = (at - C[ax]) / d[ax] if abs(d[ax]) > 1e-6 else -1
    return None if s <= 0 else np.array(C) + s * np.array(d)


def contacts(cam, clip, fl):
    """The moments between the flights. Each has: t, u, v, kind with its chance, place X, Y, Z with an error size (1 sd),
    err_t (s), seen ('both sides', 'one side', 'inferred') and link_p: the chance that no contact hides between the one
    before and this one. A stretch in which the ball was lost and a contact can hide is listed as unseen."""
    T = clip.tf * clip.dt; dt = clip.dt; out = []; lost = []
    def add(t, uv, P, V1, V2, seen, kind=None, err_f=.3, sd=0.):
        pr = kinds(P, V1, V2, sd)
        if kind: pr = {k: (v + (k == kind)) / 2 for k, v in {kind: 0, **pr}.items()}      # the picture was searched for this kind and agreed
        k = max(pr, key=pr.get); pc = pr[k]; sp = float(np.linalg.norm(V1)) * dt * err_f; pl = P; e = np.array([.15, .15, .15]) + .04 * np.linalg.norm(P - np.array(cam.C))
        if k in SURFACES:
            q = on_surface(cam, k, *uv)
            if q is not None:
                pl = q; a, b = on_surface(cam, k, uv[0] + SPREAD, uv[1]), on_surface(cam, k, uv[0], uv[1] + SPREAD)
                if a is not None and b is not None: e = np.sqrt((a - q) ** 2 + (b - q) ** 2 + (np.abs(V1) * dt * err_f) ** 2 + .02 ** 2); e[SURFACES[k][0]] = .01
        out.append(dict(t=float(clip.pts[0] + t), u=float(uv[0]), v=float(uv[1]), kind=k.split()[0], surface=k, kind_p=round(pc, 3), kinds={a: round(b, 3) for a, b in pr.items()}, P=[round(float(x), 3) for x in pl], err_m=[round(float(x), 3) for x in e], err_t=round(err_f * dt, 4), seen=seen, v_in=[round(float(x), 2) for x in V1], v_out=None if V2 is None else [round(float(x), 2) for x in V2]))
        if k.startswith('floor+'):                              # two contacts, told as two; which came first is not known
            two = out.pop(); w = k[6:]
            for one, name in (('floor', 'floor'), ('glass', w)):
                pp = on_surface(cam, name, *uv); out.append({**two, 'kind': one, 'surface': name, 'pair': True, 'err_t': round(max(err_f, 2.) * dt, 4), 'P': [round(float(x), 3) for x in (pl if pp is None else pp)], 'err_m': [round(float(x), 3) for x in e + .3]})
        if k == 'racket' and V2 is not None: out[-1]['hit_by'] = 'near side' if V2[1] > 0 else 'far side'
    for f in fl:
        if f['F'] is None and len(f['p']) >= 3: ks = sorted(f['p']); f['F'] = Flight(cam, T[ks], [np.array(f['p'][k][:2]) + (clip.x0, clip.y0) for k in ks], [f['p'][k][2] for k in ks])
    short = []                                              # one or two places between two flights do not show a way of their own: the flights around them tell the contact
    for a, b, c in zip(fl, fl[1:], fl[2:]):
        if b['F'] is None and a['F'] and c['F'] and min(c['p']) - max(a['p']) < 12:
            t, d = meet(a['F'], c['F'], T[max(a['p'])] - 1.5 * dt, T[min(c['p'])] + 1.5 * dt)
            if d < 4 + .25 * c['p'][min(c['p'])][2]: short.append(id(b)); a['turn'] = None
    fl = [f for f in fl if id(f) not in short]
    for q, f in enumerate(fl):
        g = fl[q + 1] if q + 1 < len(fl) else None; A, B = f['F'], g and g['F']; k0 = max(f['p']); tn = f.get('turn')
        k1 = min(g['p']) if g else clip.n
        if A is None: lost.append((k0, k1)); continue
        if tn and tn[0] != 'next':
            t = tn[1]; P, V = A.at(t); V2 = None
            if B is not None and g.get('t_from') is not None: V2 = B.at(t)[1][0]
            add(t, A.uv(t)[0], P[0], V[0], V2, 'both sides', tn[0], .6)
            continue
        if B is not None:
            t, d = meet(A, B, T[k0] - 1.5 * dt, T[k1] + 1.5 * dt); D = .5 * (f['p'][k0][2] + g['p'][k1][2])
            if d < 4 + .25 * D and k1 - k0 < 22 or d < 2 + .1 * D and k1 - k0 < 30:
                P, V1 = A.at(t); P2, V2 = B.at(t); w1, w2 = len(f['p']), len(g['p']); add(t, (A.uv(t)[0] + B.uv(t)[0]) / 2, (P[0] * w1 + P2[0] * w2) / (w1 + w2), V1[0], V2[0], 'both sides' if k1 - k0 < 5 else 'one side', None, .25 if k1 - k0 < 3 else .6 if k1 - k0 < 8 else 1.5, np.hypot(A.v_sd(t), B.v_sd(t)))
                if k1 - k0 >= 8: lost.append((k0, k1))
                continue
        h = after_floor(A, T[k0]); lost.append((k0, k1))
        if h and h[0] < T[min(k1, clip.n - 1)] and h[0] - T[k0] < 12 * dt: add(h[0], A.uv(h[0])[0], h[1], A.at(h[0])[1][0], None, 'inferred', 'floor', 1.5)
    out.sort(key=lambda c: c['t']); keep = []
    for c in out:                                               # one contact is told once
        if keep and c['t'] - keep[-1]['t'] < 2.5 * dt and not (c.get('pair') and keep[-1].get('pair') and c['kind'] != keep[-1]['kind']):
            if (c['seen'] == 'both sides', c['kind_p']) > (keep[-1]['seen'] == 'both sides', keep[-1]['kind_p']): keep[-1] = c
            continue
        keep.append(c)
    have = sorted(k for f in fl for k in f['p']); hs = set(have); P0 = clip.pts[0]
    for a, c in zip([None] + keep, keep):
        c['link_p'] = None
        if a is None: continue
        i0, i1 = np.searchsorted(T, [a['t'] - P0, c['t'] - P0]); span = range(int(i0), int(i1)); gap = run = 0
        for k in span: run = 0 if k in hs else run + 1; gap = max(gap, run)
        cut = any(a['t'] - P0 - dt < T[k0] and T[min(k1, clip.n - 1)] < c['t'] - P0 + dt for k0, k1 in lost); one = sum(1 for f in fl if f['F'] is not None and any(k in f['p'] for k in span)) <= 1
        c['link_p'] = round((.995 if one else .9) * (.5 if cut else 1) * (1 if gap <= 4 else .97 if gap <= 10 else .85) * (1 if a['seen'] == c['seen'] == 'both sides' else .9), 3)
    return keep, [(float(clip.pts[a]), float(clip.pts[min(b, clip.n - 1)])) for a, b in lost]


def sure(cam, clip, f):
    """0..1: how sure it is that this is the ball in the air and not a shoe, a pocket ball or a ball that lies in the net.
    Two signs. It falls like a ball rather than not at all (odds of the two, with 10 : 1 for a ball before the picture is
    asked). And a thing that hardly moves in the picture (under 10 of its own widths) while its flight comes near or goes
    away must grow or shrink with it: over 1.5 times off is more than twice the usual error of the size. The place is kept, not sure."""
    if f['F'] is None: return .8
    ks = f['ks']; F = f['F']; off = np.array([clip.x0, clip.y0]); D = np.array([f['p'][k][2] for k in ks]); a, sd, _ = pull(cam, F.t, [np.array(f['p'][k][:2]) + off for k in ks], D)
    p = 10 / (10 + math.exp(min(20., ((a + 9.81) ** 2 - a * a) / (2 * sd * sd)))); r = (D - EDGE) * F.depth(F.t) / (cam.f * BALL_D); n = max(3, len(ks) // 3); r = float(np.median(r[:n]) / max(.05, np.median(r[-n:])))
    way = float(np.hypot(*np.diff(F.uv(F.t[[0, -1]]), axis=0)[0])) / float(D.mean())
    return p * (.6 if way < 10 and not 1 / 1.5 < r < 1.5 else 1.) * (1 if len(ks) >= 8 else .8)


def places(cam, clip, fl):
    """Per frame the answer: x, y (frame px), D, the streak's two ends, conf 0..1, how it was found."""
    out = {}
    for f in fl:
        s = min(1., sure(cam, clip, f) * 1.05)
        for k, p in f['p'].items():
            L, a = p[5], p[6]; dx, dy = math.cos(a) * L / 2, math.sin(a) * L / 2; e = 0.
            if f['F'] is not None: e = float(np.hypot(*(f['F'].uv(clip.tf[k] * clip.dt)[0] - (p[0] + clip.x0, p[1] + clip.y0))))
            conf = min(1, .35 + .75 * p[3]) * (1, .97, .85, .8)[int(p[7])] * math.exp(-.5 * (e / (3 + .15 * p[2])) ** 2) * s
            r = dict(t=float(clip.pts[k]), u=p[0] + clip.x0, v=p[1] + clip.y0, d=p[2], ends=[[p[0] + clip.x0 - dx, p[1] + clip.y0 - dy], [p[0] + clip.x0 + dx, p[1] + clip.y0 + dy]], conf=round(conf, 3), how=('coarse', 'guided', 'guided matte', 'contact search')[int(p[7])])
            if k not in out or r['conf'] > out[k]['conf']: out[k] = r
    return dict(sorted(out.items()))


def find(clip, cam, C=None):
    """All stages on one clip: (places per frame, contacts, unseen stretches, flights)."""
    C = candidates(clip) if C is None else C; fl, expo = track(clip, cam, C); fl = join(cam, clip, guided(clip, cam, fl, expo)); c, lost = contacts(cam, clip, fl)
    return places(cam, clip, fl), c, lost, fl


# ---------------------------------------------------------------- film
WINDOW, MARGIN = 4.0, 0.9             # s: the film is worked in windows of 4 s; each sees 0.9 s more at both sides (a flight's half, the background)


class Times:
    """The clock of a whole span, for the stages that need no picture."""
    def __init__(self, pts, x0, y0): self.pts = np.asarray(pts, float); self.n = len(pts); self.x0, self.y0 = x0, y0; self.dt = float(np.median(np.diff(self.pts))); self.tf = (self.pts - self.pts[0]) / self.dt


def strip_of(cam, top_m=4.5):
    """The part of the frame that is worked: full width, from a ball top_m high above the net down to the lower edge."""
    v = cam.project((5.0, 10.0, top_m))[1]; W, H = int(cam.size[0]), int(cam.size[1]); y = max(0, int(v)) // 16 * 16; return 0, y, W, (H - y) // 2 * 2


def windows(film, t0, t1, strip, ff):
    """Read t0..t1 once and give (first frame, pts, Y, U, V) windows. ff: the ffmpeg command as a list (a lock can stand before it)."""
    x, y, w, h = strip; fs = w * h * 3 // 2
    p = subprocess.Popen([*ff, '-nostdin', '-hide_banner', '-loglevel', 'info', '-ss', f'{max(0, t0 - 1):.3f}', '-to', f'{t1 + .05:.3f}', '-copyts', '-i', film, '-an', '-vf',
                          f"select='gte(t\\,{t0:.4f})*lte(t\\,{t1:.4f})',showinfo,crop={w}:{h}:{x}:{y},format=yuv420p", '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pts = []; said = []
    def listen():
        for line in p.stderr:
            m = re.search(rb'pts_time:([0-9.]+)', line); pts.append(float(m[1])) if m else said.append(line)
    ear = threading.Thread(target=listen, daemon=True); ear.start()
    def clock(n):
        until = time.time() + 20
        while len(pts) < n:
            if time.time() > until: raise RuntimeError('no frame times from ffmpeg: ' + b''.join(said[-5:]).decode(errors='replace'))
            time.sleep(.002)
    buf = []; first = 0; end = False
    while not end:
        b = p.stdout.read(fs)
        if len(b) == fs: buf.append(np.frombuffer(b, np.uint8)); clock(first + len(buf))
        else: end = True
        if buf and (end or pts[first + len(buf) - 1] - pts[first] >= WINDOW + 2 * MARGIN):
            n = len(buf); q = w * h; Y = np.stack([a[:q].reshape(h, w) for a in buf]); U = np.stack([a[q:q * 5 // 4].reshape(h // 2, w // 2) for a in buf]); V = np.stack([a[q * 5 // 4:].reshape(h // 2, w // 2) for a in buf])
            yield first, np.array(pts[first:first + n]), Y, U, V, end
            if not end: k = int(np.searchsorted(pts[first:first + n], pts[first] + WINDOW)); buf = buf[k:]; first += k
    if p.wait() and not pts: raise RuntimeError(b''.join(said[-8:]).decode(errors='replace'))


def stitch(cam, clock, parts):
    """Flights of all windows -> flights of the span. parts: [(first frame, last frame + 1 of the window's own share, first frame of the window, flights)]."""
    off = np.array([clock.x0, clock.y0]); T = clock.tf * clock.dt; out = []
    for lo, hi, first, fl in parts:
        for f in fl:
            p = {k + first: v for k, v in f['p'].items() if lo <= k + first < hi}
            if not p: continue
            ks = sorted(p); g = dict(p=p, ks=ks, F=None, ok=f['ok'])
            for name in ('turn', 't_from'):
                if f.get(name) is not None: g[name] = f[name] if name == 'turn' else f[name] + T[first]
            if g.get('turn'):
                r = g['turn']; tb = r[1] + T[first]; g['turn'] = (r[0], tb, {}, r[3])
                if not lo <= np.searchsorted(T, tb) < hi: del g['turn']
            if len(ks) >= 4: g['F'] = Flight(cam, T[ks], [np.array(p[k][:2]) + off for k in ks], [p[k][2] for k in ks])
            out.append(g)
    return join(cam, clock, reachable(apart(out)))


def run_span(film, cam, t0, t1, ff, strip=None):
    strip = strip or strip_of(cam); parts = []; pts = {}; tm = dict(decode=0., find=0.); q = time.time()
    for first, p, Y, U, V, end in windows(film, t0, t1, strip, ff):
        tm['decode'] += time.time() - q; q = time.time(); clip = Clip(p, Y, U, V, strip[0], strip[1]); pts.update({first + i: t for i, t in enumerate(p)})
        fl, expo = track(clip, cam, candidates(clip)) if clip.n > 8 else ([], 0); fl = guided(clip, cam, fl, expo) if fl else []
        lo = first if not parts else parts[-1][1]; hi = first + clip.n if end else first + int(np.searchsorted(p, p[0] + WINDOW + MARGIN)); parts.append((lo, hi, first, fl)); tm['find'] += time.time() - q; q = time.time()
    if len(pts) < 3: return dict(t0=t0, t1=t1, frames=[], contacts=[], unseen=[[t0, t1]], seconds=tm)
    clock = Times([pts[k] for k in sorted(pts)], strip[0], strip[1]); fl = stitch(cam, clock, parts); con, lost = contacts(cam, clock, fl); pos = places(cam, clock, fl)
    ks = [-1, *pos, clock.n]; un = [[float(clock.pts[max(a, 0)]), float(clock.pts[min(b, clock.n - 1)])] for a, b in zip(ks, ks[1:]) if b - a > 3]
    for a, b in lost:                                          # and where a flight ends without a known contact, even over a short gap
        if b > a and not any(x <= a and b <= y for x, y in un): un.append([a, b])
    un.sort()
    for r in pos.values():
        for n in ('u', 'v', 'd'): r[n] = round(float(r[n]), 2)
        r['t'] = round(r['t'], 4); r['ends'] = [[round(float(x), 1) for x in e] for e in r['ends']]
    return dict(t0=t0, t1=t1, frames=list(pos.values()), contacts=con, unseen=un, seconds={k: round(v, 2) for k, v in tm.items()})


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0]); a.add_argument('--film', required=True); a.add_argument('--court', required=True, help='court.json with the camera (court_find.py), or a file with camera_4k')
    a.add_argument('--out', required=True); a.add_argument('--spans', default='', help='t0-t1,t0-t1 in film seconds (the rallies); empty = the whole film'); a.add_argument('--ffmpeg', default='ffmpeg', help='the command, with a lock before it if other work reads the film')
    a = a.parse_args(); doc = json.load(open(a.court)); c = doc.get('camera_4k') or doc['camera']; from ball_3d import Camera3D
    k = 3840 / c['size'][0]; cam = Camera3D(c['f'] * k, c['C'], [math.radians(x) for x in c['ypr']], c.get('k1', 0), (3840, 2160)); ff = a.ffmpeg.split()
    if a.spans: spans = [tuple(map(float, s.split('-'))) for s in a.spans.split(',')]
    else:
        probe = [*ff[:-1], os.path.join(os.path.dirname(ff[-1]), 'ffprobe') if os.path.dirname(ff[-1]) else 'ffprobe']; spans = [(0., float(subprocess.run([*probe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', a.film], capture_output=True, text=True, check=True).stdout))]
    out = []
    for t0, t1 in spans:
        r = run_span(a.film, cam, t0, t1, ff); out.append(r); print(f"{t0:.2f}-{t1:.2f}: {len(r['frames'])} places, {len(r['contacts'])} contacts, decode {r['seconds']['decode']} s, find {r['seconds']['find']} s", flush=True)
        json.dump(dict(film=os.path.basename(a.film), strip=strip_of(cam), spans=out), open(a.out, 'w'))


if __name__ == '__main__': main()
