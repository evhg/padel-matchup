"""The opening of a reel whose players are known: the day, the place, then the players one by one as cut-out portraits, VS, all four, GAME ON.
The design is the one of the hand-made reel of 19 December 2026 (version 5.1), for the wide and for the tall picture, on the beats of the track.

    python fight_card.py <match.json> <portraits.json> <out.mp4> [still seconds ...]      (with times it writes <out>-<seconds>.jpg and no video)
    env: as fight_open.py (HL_HOME, TALL=1, BEAT, START, PICTURE, VOICES, OPEN_JOBS); NAMES=0 with PAIRS="0 1|2 3": the four portraits in these pairs, and no name

<portraits.json>: of portrait_search.py; a player's portrait is the "cut" of the first entry. A player without one has the racket of the side in the same place, so one
missing face does not break the picture. Without four real names, or with a name that no font here can draw, or with no portrait at all, the tool stops: the job then makes fight_open.py's card.
It is fight_open.py's card (the court, the net, the title, the voice, the list <out>.json) with other scenes from the fourth beat on.
Wide: the two players of a pair stand beside each other. Tall: one above the other, each on an own tape of the net, so a face is as large as in the wide picture; all four stand in two rows with the net between the pairs, and the two heads of a row are on one line.
Without names (26 December 2026: the job is not sure of all four names, and sure of all four portraits) it is the same opening with the same beats. It has no name, no plate for one, and no tape that waits for a
plate: the tape is a thin one, and the players stand lower and larger (`Card.bare`). The announcer says "One court, two teams!". Then all four must have a portrait that can be read, else the tool stops.
A phone puts its own words over the top and the bottom of a tall film: every face (forehead to chin) and every name plate stays inside SAFE. Hair, shoulders and the small brand may go over it.
"""
import json, math, os, subprocess, sys, types
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fightnight as FN, fight_open as FO                                       # noqa: E402
from fightnight import Sprite, draw, flat_text, e_out, e_in, e_back, clamp, fit_size          # noqa: E402
from fight_open import FPS, SR, IT, LIME, INK, WHITE, BLUE_D, LV, poly, fit_slab              # noqa: E402

# the beats: 16 of them, as fight_open.py. The first four are its title
T = {'day1': 0, 'day2': 1, 'place': 2, 'hour': 3, 'a': 4, 'a1': 4, 'a2': 5.5, 'seam_in': 7.35, 'vs': 8, 'seam_out': 8.75, 'b1': 9, 'b2': 10.5, 'both': 12, 'go': 14, 'out': 15.6, 'end': 16}
SAFE = (250, 1570)            # the rows of a 1080 x 1920 picture that no phone app covers
VS = 0.62                     # the usual size of VS between the four players
NET = (95, 48)                # the net between the pairs in the wide picture of all four: how far it leans, and half of its width without the edge (`net_at`)
PLATE = ((LIME, INK), (WHITE, INK))                                             # the colours of a name plate, for each side
LEAST_BOTH = 0.8              # the two players of a row are not drawn smaller than this part to bring their heads on one line
SLAMS = ('day1', 'day2', 'a1', 'a2', 'vs', 'b1', 'b2', 'both', 'go')            # each has a hit in the sound and a move in the picture on its beat


# ---------------------------------------------------------------- who
def players_of(m, portraits):
    """-> [[player, player], [player, player]]: {"id", "name", "side", "cut"} of each side, or None when not all four have a real name of which a part can be drawn (an emoji goes, as on the other card): a name that who.py was not sure of is empty. Pure but for the fonts."""
    names, team = m.get('names') or {}, m.get('team') or {}; out = [[], []]
    for k in sorted(names):
        full = ' '.join(str(names[k] or '').split()); n = FO.can_draw(full)
        if FO.stand_in(full) or not n or FO.stand_in(n) or team.get(k) not in (0, 1): return None
        first = ((portraits or {}).get(k) or [{}])[0]; out[team[k]].append({'id': k, 'name': n, 'side': team[k], 'cut': first.get('cut')})
    return out if [len(s) for s in out] == [2, 2] else None


def unnamed(portraits, pairs):
    """The sides of an opening without names, as players_of(): pairs [[id, id], [id, id]] come from the play (portrait_checks.pairs_by_play), the first pair goes first. None when one of the four has no portrait, or is there twice. Pure."""
    ids = [k for p in pairs for k in p]; cut = {k: ((portraits or {}).get(k) or [{}])[0].get('cut') for k in ids}
    return [[{'id': k, 'name': None, 'side': n, 'cut': cut[k]} for k in p] for n, p in enumerate(pairs)] if [len(p) for p in pairs] == [2, 2] and len(set(ids)) == 4 and all(cut.values()) else None


def tone(rgb, a, face):
    """The same light on every player: the skin of the face goes to one brightness and most of the way to one colour; a shirt keeps its colour. rgb 0..1. Pure."""
    x, y, w, h = [int(v) for v in face]; q = rgb[max(0, y + h // 4):y + 3 * h // 4, max(0, x + w // 4):x + 3 * w // 4]
    if q.size == 0: return rgb
    lab = cv2.cvtColor(rgb.astype(np.float32), cv2.COLOR_RGB2LAB); L, A, B = np.median(cv2.cvtColor(q.astype(np.float32), cv2.COLOR_RGB2LAB).reshape(-1, 3), 0)
    g = np.clip(math.log(0.66) / math.log(min(0.98, max(0.05, L / 100))), 0.62, 1.15); l = np.clip(lab[..., 0] / 100, 0, 1); u = np.clip((l - 0.08) / 0.34, 0, 1); u = u * u * (3 - 2 * u)
    l = l * 0.92 * (1 - u) + l ** g * u; l = l + 0.30 * (l - 0.45) * (1 - np.abs(2 * l - 1)); lab[..., 0] = np.clip(l, 0, 1) * 100          # the shadows stay dark
    k = cv2.GaussianBlur(np.exp(-(((lab[..., 1] - A) / 14) ** 2 + ((lab[..., 2] - B) / 16) ** 2)), (0, 0), 3); lab[..., 1] += 0.65 * (15 - A) * k; lab[..., 2] += 0.65 * (19 - B) * k; lab[..., 1:] *= 1.08
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)


class Player:
    """One player at each size of the card: {tag: (the picture, its hard shadow)}, the anchor in the middle of the face, and how far it goes to each side of it."""
    def __init__(self, p, folder, sizes, u, rk):
        self.name, self.side, self.open, self.sp, self.ext = p['name'], p['side'], (False, False), {}, {}; im = cv2.imread(os.path.join(folder, p['cut']['file']), cv2.IMREAD_UNCHANGED) if p.get('cut') else None
        self.has = im is not None and im.ndim == 3 and im.shape[2] == 4 and bool((im[..., 3] > 128).any())
        if not self.has:
            for tag, (fh, below) in sizes.items():
                h = below / 0.655; sp, sil = rk(h, self.side); i = sp.ink(); e = (sp.ax - i[0], i[2] - sp.ax); self.sp[tag] = (sp, sil); self.ext[tag] = {'arms': e, 'shoulders': e, 'all': e, 'face': (fh * 0.4, fh * 0.5), 'top': sp.ay - i[1]}
            return
        self.open = tuple(bool(v) for v in p['cut'].get('open') or (False, False)); a = im[..., 3].astype(np.float32) / 255; self.cut = tone(im[..., 2::-1].astype(np.float32) / 255, a, p['cut']['face']), a, p['cut']['face']; self.sizes, self.u = dict(sizes), u; self.make(sizes)

    def make(self, sizes):
        """The pictures at these sizes, {tag: (the least height of the face, how far the body goes down from its middle)}."""
        rgb, a, (fx, fy, fw, fh0) = self.cut; im, u = a, self.u; q = np.flatnonzero((a > 0.5).sum(1) > 0.5 * fw); end = (q[-1] + 1) if len(q) else a.shape[0]          # the last row of the body
        for tag, (fh, below) in sizes.items():
            s = max(fh / fh0, below / max(1.0, end - (fy + fh0 / 2)))                                         # the body must go down to behind the tape
            nw, nh = max(2, int(im.shape[1] * s)), max(2, int(im.shape[0] * s)); ip = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC; c = np.clip(cv2.resize(rgb, (nw, nh), interpolation=ip), 0, 1)
            if s > 1.05: c = np.clip(c + 0.55 * (c - cv2.GaussianBlur(c, (0, 0), 1.6 * s)), 0, 1)
            m = np.clip(cv2.resize(a, (nw, nh), interpolation=ip), 0, 1); m = np.clip((cv2.GaussianBlur(m, (0, 0), max(0.5, 0.8 * u)) - 0.35) / 0.4, 0, 1)          # a little inside the old edge
            p_ = int(30 * u); c = cv2.copyMakeBorder(c, p_, 0, p_, p_, cv2.BORDER_REPLICATE); m = cv2.copyMakeBorder(m, p_, 0, p_, p_, cv2.BORDER_CONSTANT); k = int(12 * u) | 1
            e = np.clip((cv2.GaussianBlur(cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))), (0, 0), 0.7 * u) - 0.3) / 0.4, 0, 1)
            ax, ay = (fx + fw / 2) * s + p_, (fy + fh0 / 2) * s + p_; out = c * m[..., None] + WHITE * (e * (1 - m))[..., None]
            cols = lambda r0, r1, v=0.1: (lambda z: (ax - z[0], z[-1] - ax) if len(z) else (0.0, 0.0))(np.flatnonzero((e[max(0, int(r0)):max(1, int(r1))] > v).any(0)))
            self.ext[tag] = {'arms': cols(ay + 0.6 * fh0 * s, ay + below), 'shoulders': cols(ay + 0.6 * fh0 * s, min(ay + below, ay + 1.6 * fh0 * s)), 'all': cols(0, m.shape[0], 0.02), 'face': (fw * s / 2, fh0 * s / 2), 'top': ay - np.flatnonzero((e > 0.1).any(1))[0], 'body': s * (end - fy - fh0 / 2)}
            self.sp[tag] = (Sprite(np.concatenate([out, np.maximum(e, m)[..., None]], 2).astype(np.float32), ax, ay), Sprite(np.concatenate([np.zeros_like(c), e[..., None]], 2).astype(np.float32), ax, ay))

    def draw(self, cv, tag, x, y, s=1.0, blur=(0, 0), sh=(17, 15)):
        sp, sil = self.sp[tag]; draw(cv, sil, x + sh[0], y + sh[1], s, 0, 0.34, blur=blur); draw(cv, sp, x, y, s, 0, 1, blur=blur)


def flipped(p, q, tag):
    """Does the second player of a pair stand on the left? One that the edge of the film cuts goes to that side of the card; else the one with the longer arm to the left stands on the left. Pure."""
    c = (p.open[1] + q.open[0]) - (p.open[0] + q.open[1])
    if c: return c > 0
    a, b = p.ext[tag]['arms'], q.ext[tag]['arms']; return (a[1] + b[0]) > (b[1] + a[0]) * 1.03 + 4


def row(pls, tag, x0, x1, W, gap, u):
    """The place of each face of a pair between x0 and x1: the free room is shared, a shoulder stays inside the card, a player cut by the film stands at the edge of the card. Pure."""
    a, b = pls; ea, eb = a.ext[tag], b.ext[tag]
    lo = x0 + (ea['shoulders'][0] + 12 * u if x0 <= 0 else ea['shoulders'][0] * 0.92 + 60 * u); hi = x1 - (eb['shoulders'][1] + 12 * u if x1 >= W else eb['shoulders'][1] * 0.92 + 60 * u)
    if a.open[0] and x0 <= 0: lo = ea['arms'][0] - 13 * u
    if b.open[1] and x1 >= W: hi = W - eb['arms'][1] + 13 * u
    free = (hi - lo) - (ea['arms'][1] + eb['arms'][0]) - max(gap, 0)
    if free > 0: m = free / 4; return lo if a.open[0] else lo + m, hi if b.open[1] else hi - m
    return lo, hi


def beside_vs(xs, pls, side, left, right):
    """The places of a pair (`row`) in the wide picture of all four, with VS between the pairs: VS covers the columns left to right, so the inner player's face steps out from under it, but not into the partner's face. A racket may stand behind VS. Pure."""
    a, b = xs; p = pls[1 - side]; f = p.ext['four']['face'][0]; apart = 1.1 * sum(q.ext['four']['face'][0] for q in pls)
    if not p.has: return a, b
    return (a, max(min(b, left - f), min(b, a + apart))) if side == 0 else (min(max(a, right + f), max(a, b - apart)), b)


def middle(p, tag, x, x0, x1):
    """The middle of what the card shows of a player between x0 and x1, when the face stands at x. Pure."""
    l, r = p.ext[tag]['arms']; return (max(x0, x - l) + min(x1, x + r)) / 2


def under_pictures(pls, xs, tag, lims, u, seen=None):
    """The middle of each small plate of a row: under the middle of the player's picture as it stands on the tape, not under the face (a player who leans has the face at one side of it). It stays
    between its lims, and two plates keep a space. xs: the places of the faces. seen: the columns that show the row, when they are not its lims. Pure."""
    out = []; s0, s1 = seen or (lims[0][0], lims[1][1])
    for p, x, (lo, hi) in zip(pls, xs, lims):
        h = p.small.w / 2 + 20 * u; out.append(float(np.clip(middle(p, tag, x, s0, s1), lo + h, hi - h)) if lo + h <= hi - h else (lo + hi) / 2)
    near = (pls[0].small.w + pls[1].small.w) / 2 + 20 * u - (out[1] - out[0])
    if near > 0:
        m0, m1 = lims[0][0] + pls[0].small.w / 2 + 20 * u, lims[1][1] - pls[1].small.w / 2 - 20 * u
        a = min(near / 2, max(0.0, out[0] - m0)); out[0] -= a; b = min(near - a, max(0.0, m1 - out[1])); out[1] += b
        out[0] = max(lims[0][0] + pls[0].small.w / 2, out[0] - (near - a - b))
    return out


class Card(FO.Card):
    def __init__(self, words, sides, folder, W, H, beat, picture=None):
        super().__init__(words, W, H, beat, picture); u, tall = self.u, self.tall; rk = {}
        def racket(h, side):
            if (int(h), side) not in rk: rk[int(h), side] = FO.racket(h, (np.array([44, 49, 58], np.float32) / 255, BLUE_D)[side], INK, (LIME, WHITE)[side], (LIME, WHITE)[side])
            return rk[int(h), side]
        self.bare = all(p['name'] is None for s in sides for p in s)
        if self.bare and not tall:          # no plates: the tape is a thin one
            self.floor, self.band = int(890 * u), int(985 * u); self.fy = {'duo': 409 * u, 'four': 490 * u}; sizes = {'duo': (250 * u, self.band - 409 * u + 12 * u), 'four': (178 * u, self.band - 490 * u + 12 * u)}
        elif self.bare:
            self.band = int(1690 * u); self.floor = self.band - int(90 * u); self.mid1, self.strip = int(865 * u), int(44 * u); self.ry = (440 * u, 1190 * u); self.fr = (440 * u, 1180 * u)
            sizes = {'duo': (290 * u, max(self.mid1 - self.ry[0], self.band - self.ry[1]) + 12 * u), 'four': (215 * u, max(self.mid1 - self.fr[0], self.band - self.fr[1]) + 12 * u)}
        elif not tall:
            self.floor, self.band = int(780 * u), int(856 * u); self.fy = {'duo': 350 * u, 'four': 430 * u}; sizes = {'duo': (220 * u, self.band - 350 * u + 12 * u), 'four': (161 * u, self.band - 430 * u + 12 * u)}
        else:          # two rows: the tape of the first in the middle of the picture, the tape of the second so high that its plates are over the words of a phone (SAFE)
            self.band = int(1410 * u); self.floor = self.band - int(90 * u); self.mid1, self.strip = int(740 * u), int(130 * u); self.ry = (396 * u, 1086 * u); self.fr = (372 * u, 1134 * u)
            sizes = {'duo': (250 * u, max(self.mid1 - self.ry[0], self.band - self.ry[1]) + 12 * u), 'four': (195 * u, max(self.mid1 - self.fr[0], self.band - self.fr[1]) + 12 * u)}
        self.pl = [[Player(p, folder, sizes, u, racket) for p in s] for s in sides]; self.order = [s[::-1] if flipped(*s, 'duo') else s for s in self.pl]
        for p in (p for s in self.pl for p in s if not self.bare):          # the plates belong to the player, not to the name: two players can have one first name
            c = PLATE[p.side]; p.big = fit_slab(p.name.upper(), 150 * u if not tall else 126 * u, W / 2 - 40 * u if not tall else W * 0.6, *c); p.small = fit_slab(p.name.upper(), 95 * u, W / 4 - 30 * u if not tall else W / 2 - 210 * u, *c)
        if not tall: self.xduo = [row(s, 'duo', 0, W, W, 30 * u, u) for s in self.order]; self.xfour = [row(self.order[0], 'four', 0, W / 2 - 20 * u, W, -1, u), row(self.order[1], 'four', W / 2 + 20 * u, W, W, -1, u)]; vs = self.vs_box(W / 2 + 8 * u, 0); self.xfour = [beside_vs(x, s, n, vs[0], vs[2]) for n, (x, s) in enumerate(zip(self.xfour, self.order))]
        else:
            place = lambda p, left: float(np.clip(W * (0.40 if left else 0.60), min(p.ext['duo']['arms'][0] * 0.9, W * 0.5), W - min(p.ext['duo']['arms'][1] * 0.9, W * 0.5))) if not any(p.open) else (p.ext['duo']['arms'][0] - 13 * u if p.open[0] else W - p.ext['duo']['arms'][1] + 13 * u)
            self.xduo = [tuple(place(p, i == 0) for i, p in enumerate(s)) for s in self.pl]; self.xfour = [row(s, 'four', 0, W, W, 10 * u, u) for s in self.order]
            y0 = self.mid1 + self.strip; vs = self.vs_box(W / 2 + 8 * u, y0 if not self.bare else 850 * u); hair = lambda p, x: vs[3] if x - 1.2 * p.ext['four']['face'][0] < vs[2] and x + 1.2 * p.ext['four']['face'][0] > vs[0] else y0 + 15 * u          # who stands under VS, and who beside it
            if any([*(self.shorter(s[1], 'duo', self.ry[1], y0 + 9 * u) for s in self.pl), *(self.shorter(p, 'four', self.fr[1], hair(p, x)) for p, x in zip(self.order[1], self.xfour[1]))]): self.xduo = [tuple(place(p, i == 0) for i, p in enumerate(s)) for s in self.pl]; self.xfour[1] = row(self.order[1], 'four', 0, W, W, 10 * u, u)
            k = self.smaller(self.order[1], hair)
            if k < 1: [p.make({'four': (2 * p.ext['four']['face'][1] * k, min(p.sizes['four'][1], p.ext['four']['body'] * k))}) for p in self.order[1]]; self.xfour[1] = row(self.order[1], 'four', 0, W, W, 10 * u, u)
            self.low = {('duo', id(p)): self.below(p, 'duo', self.ry[1], y0 + 9 * u) for s in self.pl for p in s[1:]}
            for s, ys in zip(self.order, (self.level(self.order[0], [self.under(p, 'four', self.fr[0]) for p in self.order[0]]), self.lower(self.order[1], self.xfour[1], hair)[0])): self.low.update({('four', id(p)): y for p, y in zip(s, ys)})
            if not self.bare: self.vs_at = self.vs_place()
        self.plate_y = (self.band + H) / 2 + 4 * u          # the row of the small plates in the wide picture
        lims = [None if self.bare else self.beside_net(s) for s in (0, 1)] if not tall else (((0, W / 2 - 170 * u), (W / 2 + 185 * u, W)), ((0, W), (0, W)))          # tall: in the upper row beside VS, not under it
        if not self.bare: self.plates = [under_pictures(s, x, 'four', z, u, v) for s, x, z, v in zip(self.order, self.xfour, lims, ((0, W / 2), (W / 2, W)) if not tall else (None, None))]          # last: every head has its size and its place
        chin = max((self.fy['four'] if not tall else self.low['four', id(p)]) + p.ext['four']['face'][1] for p in (self.pl[0] + self.pl[1] if not tall else self.pl[0])); size = 450 * u if not tall else 400 * u; low = (self.band if not tall else self.mid1) - 6 * u
        while True:                                     # GAME ON goes under the lowest chin and over the tape
            self.go = flat_text('GAME ON', min(size, fit_size('GAME ON', size, W * 0.90, IT, -0.005)), LIME, IT, -0.005, outline=INK, ow=0.04, shadow=INK, sh=(0.03, 0.03)); i = self.go.ink(); h = i[3] - i[1]
            if chin + 17 * u + h <= low or size < 200 * u: break
            size -= 10 * u
        self.go_y = (chin + 17 * u + h / 2 if not tall else low - 8 * u - h / 2) + self.go.h / 2 - (i[1] + i[3]) / 2; self.chin, self.lap = chin, h

    def off_the_net(self, n, side, y, far):
        """How near to the net between the pairs the middle of a plate n may come at the row y (wide picture of all four), with every pixel of the plate `far` from the net. The net leans, so its edge is another one at each row of the plate."""
        a = n.a[..., 3] > 0; r = np.flatnonzero(a.any(1)); a = a[r]; left, right = self.net_at(self.W / 2, y + r - n.ay, *(v * self.u for v in NET))
        return float((left - far - (a.shape[1] - a[:, ::-1].argmax(1) - n.ax)).min()) if side == 0 else float((right + far - (a.argmax(1) - n.ax)).max())

    def beside_net(self, side):
        """Where the two small plates of a pair may stand in the wide picture of all four, for `under_pictures`: from the edge of the picture to the net, not to the middle of the picture. When two names and their space do not fit there, the longer one gets smaller, but not smaller than half of the room."""
        W, u, pls = self.W, self.u, self.order[side]; near = pls[1 - side]
        for _ in range(9):          # a smaller plate is also lower, so the net is at another place beside it
            e = self.off_the_net(near.small, side, self.plate_y, 8 * u) + (0.5 - side) * near.small.w; room = (e if side == 0 else W - e) - 40 * u          # 20 at the edge of the picture and 20 between the two
            p, q = sorted(pls, key=lambda p: -p.small.w)
            if p.small.w + q.small.w <= room: break
            p.small = fit_slab(p.name.upper(), 95 * u, max(room / 2, room - q.small.w), *PLATE[side])
        return ((0, e + 20 * u),) * 2 if side == 0 else ((e - 20 * u, W),) * 2

    def vs_place(self):
        """VS between the two rows of the tall card: -> (its middle, its size). It stands on the edge of the tape, and the heads make room for it (`below`). This is the last check, on the pixels of the players at their last places and sizes: when VS still covers a part of a player of the lower
        row over the middle of the face (one who leans, with the hair beside the face), or a face of the upper row, it goes higher or gets smaller. It never goes over a face of the upper row, also when the hair or a racket under it is then behind VS. The racket of a player without a picture may stand behind VS."""
        W, u = self.W, self.u; y0 = float(self.mid1 + self.strip); s = VS; i = self.vs.ink(); grow = 1.016          # as large as the players get while they stand
        def room(s, far):          # -> (the lowest place of VS over the lower row, the highest one under the faces of the upper row) at the size s. far: the space around it, as a part of the usual one
            k = s * 1.03; x0, x1 = (W / 2 + 8 * u + (v - self.vs.ax) * k for v in (i[0], i[2])); most, least = y0, 0.0
            for p, x in zip(self.order[1], self.xfour[1]):
                if not p.has: continue
                sp = p.sp['four'][0]; low = self.low_at(p, 'four'); r0 = int(np.clip((y0 - low) / grow + sp.ay, 0, sp.ay)); a, b = (int(np.clip((v - x) / grow + sp.ax, 0, sp.w)) for v in (x0 - 12 * u * far, x1 + 12 * u * far)); rows = r0 + np.flatnonzero((sp.a[r0:int(sp.ay), a:b, 3] > 0.1).any(1)) if b > a else ()          # from the edge of the tape on: what is higher, the card does not show
                if len(rows): most = min(most, low + (rows[0] - sp.ay) * grow - 14 * u * far - (i[3] - self.vs.ay) * k)
            for p, x in zip(self.order[0], self.xfour[0]):
                f = p.ext['four']['face']
                if p.has and x + f[0] > x0 and x - f[0] < x1: least = max(least, self.low_at(p, 'four') + f[1] * grow + 10 * u * far + (self.vs.ay - i[1]) * k)
            return most, least
        most, least = room(s, 0)
        if least <= y0 <= most: return y0, s          # it covers nothing: it stays
        while True:
            most, least = room(s, 1)
            if most >= least or s <= 0.4: return max(most, least), s
            s -= 0.02

    def low_at(self, p, tag):
        """The place of a face in the tall card, after `below`, `lower` and `level`: of each player with all four, and of the lower one of a pair."""
        return self.low[tag, id(p)]

    def off_the_hair(self, side, n, X, X0, y):
        """The place of the plate n of the upper player of a pair (tall card), whose middle wants to be at X, y: as near to X as it can be without more of it behind the player of the lower row than at X0, under the face."""
        p, x = self.pl[side][1], self.xduo[side][1]; sp = p.sp['duo'][0]; i = n.ink(); s = 1.03; low = self.low_at(p, 'duo')
        r0, r1 = (int(np.clip((v - low) / s + sp.ay, 0, sp.a.shape[0])) for v in (y + i[1] - n.ay, y + i[3] - n.ay)); seen = np.concatenate([[0], np.cumsum((sp.a[r0:r1, :, 3] > 0.1).sum(0))])
        behind = lambda X: float(np.subtract(*(np.interp((X + v - n.ax - x) / s + sp.ax, np.arange(len(seen)), seen) for v in (i[2], i[0]))))
        return next((v for v in np.linspace(X, X0, 41) if behind(v) <= behind(X0) + 1), X0)

    def under(self, p, tag, y):
        """The place of a face in the upper row of the tall card: y, or lower when this face is so large that its forehead would go over SAFE (it also grows a little and shakes)."""
        return max(y, SAFE[0] * self.u + 1.035 * p.ext[tag]['face'][1] + 19 * self.u) if p.has else y

    def below(self, p, tag, y, top):
        """The place of a face in the lower row of the tall card: y, or lower when the hair would go over `top` (the tape of the first row, or VS; it also grows a little and shakes). The chin and the neck stay over the lowest tape, and the chin over the words of a phone (SAFE). A body that is shorter than that goes down to behind the tape."""
        if not p.has: return y
        e, u = p.ext[tag], self.u; f = e['face'][1]; return max(y, self.band + 12 * u - e['body'], min(top + 1.035 * e['top'] + 19 * u, self.band - 1.5 * f, SAFE[1] * u - 1.035 * f - 19 * u))

    def level(self, pls, ys):
        """The two heads of a row of the tall card stand on one line, the lower of their two places. Beside a racket a face keeps its own place, and the racket does not move. Pure."""
        return [max(ys)] * 2 if all(p.has for p in pls) else list(ys)

    def lower(self, pls, xs, hair, moved=True):
        """The places of the lower row of the tall card with all four. The line of `level` is no good for a head whose chin then goes too low: `low`, for the lowest tape and the words of a phone. Then the line goes up to where both chins are good, but each body still
        goes down to behind the tape. moved: a head that its own body holds down is not a reason, only one that the partner takes down. -> (the places, is the line good without that?)"""
        ys = [self.below(p, 'four', self.fr[1], hair(p, x)) for p, x in zip(pls, xs)]
        if not all(p.has for p in pls): return ys, True
        u, e = self.u, [p.ext['four'] for p in pls]; low = [min(self.band - 1.5 * q['face'][1], SAFE[1] * u - 1.035 * q['face'][1] - 19 * u) for q in e]; line = max(ys)
        if all(line <= (max(y, v) if moved else v) + 0.5 for y, v in zip(ys, low)): return self.level(pls, ys), True
        return [max(self.fr[1], *(self.band + 12 * u - q['body'] for q in e), min(line, *low))] * 2, False

    def smaller(self, pls, hair):
        """The one factor for both players of the lower row with which their line is good (`lower`): the largest one, 1 when nothing is needed. An arm far over a head is not worth two small players: under LEAST_BOTH nothing is made smaller, and the chins go first."""
        for k in np.arange(1, LEAST_BOTH - 0.001, -0.01):
            q = [types.SimpleNamespace(has=p.has, open=p.open, ext={'four': {n: tuple(k * w for w in v) if isinstance(v, tuple) else k * v for n, v in p.ext['four'].items()}}) for p in pls]
            if self.lower(q, row(q, 'four', 0, self.W, self.W, 10 * self.u, self.u), hair, k == 1)[1]: return float(k)
        return 1.0

    def shorter(self, p, tag, y, top):
        """A cut-out that ends soon under the chin is made larger, so that it goes down to behind the tape: then the head can stand over the divider and behind VS. Such a player is made so much smaller that head and body fit between
        `top` and the tape, but never smaller than the others. -> was that needed?"""
        if not p.has: return False
        e, u = p.ext[tag], self.u; least = p.sizes[tag][0]; room = self.band + 12 * u - top - 19 * u; k = max(least / (2 * e['face'][1]), room / (1.035 * e['top'] + e['body']))
        if self.below(p, tag, y, top) - 1.035 * e['top'] - 19 * u >= top - 1 or k > 0.99: return False
        p.make({tag: (least, e['body'] * k)}); return True

    def vs_box(self, x, y):
        """What VS covers in the picture of all four when it stands at x, y: (left, top, right, bottom), at its largest and with 8 pixels of 1080 around it."""
        i, z, d = self.vs.ink(), VS * 1.03, 8 * self.u; return x + (i[0] - self.vs.ax) * z - d, y + (i[1] - self.vs.ay) * z - d, x + (i[2] - self.vs.ax) * z + d, y + (i[3] - self.vs.ay) * z + d

    def tape(self, cv, t):
        """The net across the bottom. In the tall picture without names the mark stands on it from the first player on, where the plates and later the mark are."""
        super().tape(cv, t)
        if self.bare and self.tall: draw(cv, self.brand, self.W / 2, self.band + 112 * self.u, 1)

    def shake(self, b):
        x = y = 0.0
        for k, amp in (('day1', 13), ('day2', 13), ('place', 8), ('hour', 6), ('a1', 15), ('a2', 15), ('vs', 27), ('b1', 15), ('b2', 15), ('both', 18), ('go', 30)):
            v = (b - T[k]) * self.B
            if 0 <= v < 0.34: z = amp * self.u * (1 - v / 0.34) ** 2; x += z * math.sin(v * 110); y += z * math.cos(v * 88)
        return x, y

    def strip_of(self, cv, t, y0, h):
        """A tape of the net with a piece of its dark mesh, across the picture: the first row of the tall card stands behind it."""
        W, u = self.W, self.u; d = 37 * u; cv[y0:y0 + h] = INK; w = max(1, int(3 * u))
        for k in range(int(W / d) + 2):
            x = int(k * d + (t * 30 * u) % d - d)
            if 0 <= x < W - w: cv[y0:y0 + h, x:x + w] += (1 - cv[y0:y0 + h, x:x + w]) * 0.11
        for k in range(1, int(h / d) + 1): y = int(y0 + k * d); cv[y:min(y + w, y0 + h)] += (1 - cv[y:min(y + w, y0 + h)]) * 0.11
        q = int(9 * u); cv[y0 - q:y0 + q] = WHITE; cv[y0 + int(5 * u):y0 + q] *= 0.86; cv[y0 + h - int(5 * u):y0 + h + int(4 * u)] = WHITE

    def come(self, b, at, frm):
        """How far a player who stands on the beat `at` is still from the place: in 0.20 s from the side frm (-1 left, 1 right)."""
        return (1 - e_out(clamp((b - at) * self.B / 0.20 + 1))) * frm * self.W * 0.62

    def arrive(self, cv, p, b, at, x, y, frm, out=0.0):
        """A player comes in from the side in 0.20 s and stands on the beat, with two light echoes. -> where the plate is, how far it is up (0..1), or None."""
        B, u = self.B, self.u; k = e_out(clamp((b - at) * B / 0.20 + 1))
        if (b - at) * B <= -0.20: return None
        dx = self.come(b, at, frm); s = 1.0 + (0.0 if any(p.open) else 0.030) * clamp((b - at) / 4); ee = clamp(1 - (b - at) * B / 0.35)
        for e in (2, 1):
            if ee > 0 and b >= at - 0.05: draw(cv, p.sp['duo'][1], x + dx + out + frm * e * (45 + 130 * ee) * u, y, s, 0, 0.22 * ee)
        p.draw(cv, 'duo', x + dx + out, y, s, blur=(min(110 * u, abs(dx) * 0.16), 0)); q = (b - at) * B - 0.05
        return e_back(clamp(q / 0.24)) if q > 0 else None

    def pair_of(self, side, t, b, out=0.0):
        """One side alone on the picture: its two players, each on an own beat, the names on the tape."""
        cv = self.field(t, side); W, H, u = self.W, self.H, self.u; sx, sy = self.shake(b); at = (T['a1'], T['a2']) if side == 0 else (T['b1'], T['b2'])
        if not self.tall:
            names = []
            for i in (0, 1):
                p = self.pl[side][i]; j = self.order[side].index(p); x = self.xduo[side][j]; go = -(x + 1.06 * p.ext['duo']['all'][1] + 40 * u) * out; q = self.arrive(cv, p, b, at[i], x + sx, self.fy['duo'] + sy, -1 if j == 0 else 1, go)
                if q is not None and not self.bare: n = p.big; names.append((n, float(np.clip(x, n.w / 2 + 30 * u, W - n.w / 2 - 30 * u)) + go + sx, (self.band + H) / 2 + 4 * u + (1 - q) * 210 * u + sy))
            self.tape(cv, t)
            for n in names: draw(cv, *n)
            return cv
        for i in (0, 1):                                # the upper row first; its tape goes over it, and the lower row stands in front of nothing
            p = self.pl[side][i]; x = self.xduo[side][i]; go = -(x + 1.06 * p.ext['duo']['all'][1] + 40 * u) * out; roomy = cv[:self.mid1 + 2] if i == 0 else cv; q = self.arrive(roomy, p, b, at[i], x + sx, (self.under(p, 'duo', self.ry[0]) if i == 0 else self.low['duo', id(p)]) + sy, -1 if i == 0 else 1, go)
            if i == 0: self.strip_of(cv, t, self.mid1, self.strip); y = self.mid1 + self.strip / 2 + 3 * u
            else: self.tape(cv, t); y = self.band + 76 * u
            if self.bare or (q is None and (i == 0 or (b - at[i]) * self.B <= -0.20)): continue
            n = p.big; X, X0 = (float(np.clip(v, n.w / 2 + 30 * u, W - n.w / 2 - 30 * u)) for v in (middle(p, 'duo', x, 0, W), x)); X = (self.off_the_hair(side, n, X, X0, y) if i == 0 else X) + go + sx
            if i == 0: o = self.mid1 - int(12 * u); draw(cv[o:self.mid1 + self.strip + int(30 * u)], n, X, y + (1 - q) * 200 * u + sy - o)
            else: draw(cv, n, X + self.come(b, at[i], 1), y + sy)          # with its player: a plate that comes later stands alone at the side for a moment
        return cv

    def four(self, t, b):
        """All four: wide with the net between the pairs, tall in two rows with the net across the middle."""
        W, H, u, B = self.W, self.H, self.u, self.B; sx, sy = self.shake(b); k = e_out(clamp((b - T['both']) * B / 0.30)); blur = (min(90 * u, (1 - k) * 110 * u), 0); cv, r = self.field(t, 0), self.field(t, 1); names = []
        for side, c in ((0, cv), (1, r)):
            pls, xs = self.order[side], self.xfour[side]
            if self.tall:
                if side == 0: c = cv[:self.mid1 + 2]
            for i in ((1, 0) if side == 0 else (0, 1)):          # the inner one first: an arm goes behind the partner
                p = pls[i]; d = (-1 if side == 0 else 1) if not self.tall else (-1 if i == 0 else 1); x = xs[i] + d * (1 - k) * 750 * u + (0 if any(p.open) else d * 7 * u * clamp((b - T['both']) / 4)); y = self.fy['four'] if not self.tall else self.low['four', id(p)]; p.draw(c, 'four', x + sx, y + sy, 1.0 + (0 if any(p.open) else 0.008) * (b - T['both']), blur=blur, sh=(13, 11))
                q = e_back(clamp((b - T['both'] - 0.25) * B / 0.24))          # all four at one time: one after the other they stand at different heights for half of this picture
                if self.bare: continue
                n = p.small
                low = self.tall and side          # under the lower row a phone has its own words, so these plates do not come up from there: they come in with their players
                if low or q > 0: names.append((side, n, self.plates[side][i] + sx + (d * (1 - k) * 750 * u if low else 0), q))
        X, beat = W * 0.5, 1 + 0.03 * math.exp(-((b % 1) * B) * 9); vs = (self.vs_at[1] if self.tall and not self.bare else VS) * (1 + 0.8 * (1 - e_out(clamp((b - T['both']) * B / 0.22)))) * beat
        if not self.tall:
            lean, wid = (v * u for v in NET); self.side(cv, r, X, lean); self.tape(cv, t); self.net(cv, X, t, lean, wid)
            for side in (0, 1):          # a pair of plates that shakes or comes up from below, where the net is at another place, does not go over the net
                z = [(n, x, self.plate_y + (1 - q) * 200 * u + sy) for s, n, x, q in names if s == side]; go = [0.0, *(self.off_the_net(n, side, y, 3 * u) - x for n, x, y in z)]; go = min(go) if side == 0 else max(go)
                for n, x, y in z: draw(cv, n, x + go, y)
            at = (X + 8 * u + sx, (565 if not self.bare else 640) * u + sy)
        else:
            y0 = self.mid1 + self.strip; cv[y0:] = r[y0:]; self.tape(cv, t); self.strip_of(cv, t, self.mid1, self.strip); q = int(15 * u); cv[y0 - q:y0 + q] = WHITE; cv[y0 + q - int(5 * u):y0 + q] *= 0.86
            for side, n, x, q in names:
                if side == 0: o = self.mid1 - int(12 * u); draw(cv[o:y0 - int(10 * u)], n, x, self.strip / 2 + 8 * u + (1 - q) * 190 * u + sy)
                else: draw(cv, n, x, self.band + 78 * u + sy)
            at = (X + 8 * u + sx, (self.vs_at[0] if not self.bare else 850 * u) + sy); s = self.brand; self.bare or draw(cv, s, W / 2, self.band + 270 * u, 1)          # VS keeps off the hair of the lower row (vs_place); without plates it stands a little higher
        if b < T['go'] - 0.05: draw(cv, self.vs, *at, vs)
        return cv

    def frame(self, t):
        b = t / self.B; W, H, u, B = self.W, self.H, self.u, self.B
        if b < T['a']: return super().frame(t)          # the day, the place, the date
        sx, sy = self.shake(b); lean, wid = (150 * u, 75 * u) if not self.tall else (110 * u, 62 * u); far = lean + wid + 60 * u
        if b < T['both']:
            if b < T['seam_in']: cv = self.pair_of(0, t, b)
            elif b < T['seam_out'] + 0.45:
                if b < T['seam_out']: k = e_out(clamp((b - T['seam_in']) / (T['vs'] - T['seam_in']))); X = W + far + (W * 0.5 - W - far) * k - 30 * u * clamp(b - T['vs'])
                else: X = W * 0.5 - 23 * u - (W * 0.5 + far) * e_in(clamp((b - T['seam_out']) / 0.45))
                cv = self.pair_of(0, t, b, e_in(clamp((b - T['seam_in']) / (T['vs'] - T['seam_in']) * 1.06))) if b < T['vs'] else self.empty(t, 0); self.side(cv, self.pair_of(1, t, b) if b >= T['seam_out'] else self.empty(t, 1), X, lean); self.net(cv, X, t, lean, wid)
                k = clamp((b - T['vs'] + 0.3) / 0.3); v = (b - T['vs']) * B
                if k > 0: draw(cv, self.vs, X + 15 * u + sx, H * (0.5 if not self.tall else 0.44) + sy, 1 + 1.9 * (1 - e_in(k)) if k < 1 else 1 + 0.06 * math.exp(-v * 8) * math.cos(v * 38), 0, min(1, k * 2))
            else: cv = self.pair_of(1, t, b)
            f = clamp(1 - (b - T['a']) * B / 0.10) if b < T['a'] + 1 else clamp(1 - abs(b - T['vs']) * B / 0.09); cv += (WHITE - cv) * (0.85 * f)
        else:
            cv = self.four(t, b); dim = clamp((b - T['go'] + 0.1) / 0.25)
            if dim > 0: cv *= 1 - 0.38 * dim
            if b > T['go'] - 0.32:
                k = clamp((b - T['go'] + 0.32) / 0.32); v = (b - T['go']) * B; s = 1 + 2.2 * (1 - e_in(k)) if k < 1 else 1 + 0.05 * math.exp(-v * 8) * math.cos(v * 36) + 0.012 * (b - T['go']); draw(cv, self.go, W / 2 + sx, self.go_y + sy, s * (1 + 6 * e_in(clamp((b - T['out']) / (T['end'] - T['out'])))), 0, min(1, k * 2))
            f = max(clamp(1 - (b - T['both']) * B / 0.10), clamp(1 - abs(b - T['go']) * B / 0.08) * 0.8, e_in(clamp((b - T['out'] - 0.1) / 0.3))); cv += (WHITE - cv) * (0.9 * f)
        return np.clip(cv * 255 + 0.5, 0, 255).astype(np.uint8)

    def empty(self, t, side): cv = self.field(t, side); self.tape(cv, t); return cv


# ---------------------------------------------------------------- the words and the sound
def words_for(m, start):
    """fight_open.py's words, with the whole date in the place of the hour."""
    from datetime import datetime
    w = FO.words_of(m, start); start, _ = FO.day_of(m, start)
    if w['hour']: d = datetime.fromisoformat(start[:10]); w['hour'] = f"{d.day} {'JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER'.split()[d.month - 1]} {d.year}"
    return w


def words_without_names(m, start):
    """words_for() of a match nobody is named in: the day, the place and the date stay, and the announcer says "One court, two teams!". Pure but for the fonts."""
    return words_for({k: v for k, v in m.items() if k not in ('names', 'team', 'roster', 'title_a', 'title_b', 'pair_a', 'pair_b')}, start)


def name_on(line, start, last, at, long, beat):
    """The beat where a line of two names starts, so that the second name comes just after the beat `at` of its player: between `start` and `last`. long: how long the line is, s. Pure."""
    i = line.rfind(' and ')
    if i < 0: return start
    return min(last, max(start, at + (0.05 - long * (i + 5) / len(line)) / beat))


def sound(words, beat, dur, models, cache=None):
    """As fight_open.sound: -> (samples (n, 2), the lines). A slam for each player, the stamps of the plates, a rise to GAME ON and one into the first rally."""
    import round_sound as RS
    rng = np.random.default_rng(3); n = int(dur * SR); S, V = np.zeros(n), np.zeros(n); at = lambda k: int(round(k * beat * SR)); hit, boom, stamp, air = FN.impact(rng, 0.9, 0.8, 0.0, 0.7), FN.impact(rng, 1.6, 1.0, 0.25, 0.6), FN.stamp(rng), FN.whoosh(rng, 0.45)

    def put(x, i, g): a = max(0, i); x = np.asarray(x)[a - i:]; e = min(n, a + len(x)); S[a:max(a, e)] += x[:max(0, e - a)] * g
    fx = lambda x, k, lv, early=0.005: put(x, at(k) - int(early * SR), RS.gain_to(np.asarray(x)[:int(0.5 * SR)], lv))
    for k in SLAMS: fx(boom if k in ('day1', 'vs', 'both', 'go') else hit, T[k], LV['slam'] + {'vs': 2, 'go': 2, 'day1': 0, 'both': 0}.get(k, -1))
    for k in ('place', 'hour'):
        if words[k]: fx(stamp, T[k] if words['place'] else T['place'], LV['stamp'], 0.01)
    for k in (T['a'] - 0.8, T['a2'] - 0.8, T['vs'] - 0.9, T['b1'] - 0.7, T['b2'] - 0.8, T['both'] - 0.8): fx(air, k, LV['whoosh'], 0)
    for a, b, lv in ((T['go'] - 2, T['go'], -1), (T['end'] - 1.4, T['end'], -2)): u = FN.riser(rng, (b - a) * beat); put(u, at(b) - len(u), RS.gain_to(u, LV['whoosh'] + lv))
    fx(FN.sub_drop(1.6), T['vs'], LV['slam'] - 4); say = []
    for k, text in words['say']:
        two = {T['a'] + 0.1: (T['a'] + 0.9, T['a2']), T['vs'] + 0.05: (T['vs'] + 0.6, T['b2'])}.get(k)
        if two and ' and ' in text and os.environ.get('VOICE', '1') == '1':
            v = FO.said(text, models, cache)
            if v is not None: k = name_on(text, k, *two, RS.audible_end(v, 30), beat)
        say.append((at(k), text))
    lines = FO.speech(S, V, say, words.get('else') or {}, models, cache); x = S + V; p = np.abs(x).max(); x = x * min(1.0, 0.89 / max(p, 1e-9)); return np.stack([x, x], 1).astype(np.float32), lines


def main():
    match, faces, out = sys.argv[1:4]; stills = [float(v) for v in sys.argv[4:]]; tall = os.environ.get('TALL') == '1'; W, H = (1080, 1920) if tall else (1920, 1080); beat = FO.beats(float(os.environ.get('BEAT') or 0.48)); m = json.load(open(match)); D = json.load(open(faces)); bare = os.environ.get('NAMES') == '0'; sides = unnamed(D, [p.split() for p in os.environ.get('PAIRS', '').split('|')]) if bare else players_of(m, D)
    if bare and not sides: sys.exit('fight_card.py: not two pairs of players who all have a portrait: no opening without names')
    if not sides: sys.exit('fight_card.py: not every player has a real name that can be drawn: no opening with players')
    if not any(p['cut'] for s in sides for p in s): sys.exit('fight_card.py: no player has a portrait: no opening with players')
    w = (words_without_names if bare else words_for)(m, os.environ.get('START')); pic = cv2.imread(os.environ['PICTURE']) if os.environ.get('PICTURE') and os.path.exists(os.environ['PICTURE']) else None; cv2.setNumThreads(1); c = Card(w, sides, os.path.dirname(os.path.abspath(faces)), W, H, beat, pic)
    if not any(p.has for s in c.pl for p in s): sys.exit('fight_card.py: no portrait file can be read: no opening with players')
    if bare and not all(p.has for s in c.pl for p in s): sys.exit('fight_card.py: a portrait file cannot be read: no opening without names')
    if stills:
        for t in stills: cv2.imwrite(f'{os.path.splitext(out)[0]}-{t:05.2f}.jpg', c.frame(t)[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 95])
        return
    n = round(16 * beat * FPS); x, lines = sound(w, beat, n / FPS - 0.03, f'{FN.HL}/models', os.environ.get('VOICES')); FO.write_video(c.frame, n, W, H, x, out)
    FO.write_list(out, n, beat, w, lines, (T['go'] - 0.45) * beat, kind='players', players=[{'id': q['id'], 'name': q['name'], 'side': q['side'], 'portrait': p.has} for s, z in zip(sides, c.pl) for q, p in zip(s, z)], hits=[{'beat': T[k], 'what': k} for k in SLAMS])
    print('wrote', out, n, 'pictures', sum(p.has for s in c.pl for p in s), 'portraits of 4')


if __name__ == '__main__': main()
