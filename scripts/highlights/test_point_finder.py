"""Tests of point_finder.py with made-up pictures, sounds and matches: no film, no detector file, no network.

usage: python test_point_finder.py        (numpy, scipy, OpenCV; the last line is "ok <n> checks")
"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import point_finder as pf, point_finder_views as vw

N = 0


def check(cond, what):
    global N
    assert cond, what
    N += 1


def court(size=(1920, 1080), C=(5.0, 0.0, 1.8), yaw=0.0, pitch=5.0, f=830.0, **more):
    return dict(camera=dict(f=f, C=list(C), ypr=[yaw, pitch, 0.0], k1=-0.002, size=list(size)), accuracy='exact', **more)


def box(floor, t, x, y, tall=1.75, wide=0.45, score=0.9):
    """The box that the detector would give for a body on the court place (x, y)."""
    cam = floor.cam(t); (u, v), (_, top) = floor.pixel(cam, [(x, y, 0), (x, y, tall)])[0]; h = v - top; W, H = floor.size
    return [max(0, u - wide * h / 2), max(0, top), min(W, u + wide * h / 2), min(H, v), score]


# ---- the camera: any size, either end, a phone that moved
for size in ((1280, 720), (960, 540), (720, 1280)):
    fl = pf.Floor(court(size=(size[0] * 3, size[1] * 3), f=2490.0 if size[0] > size[1] else 1500.0), size); cam = fl.cam(10)
    for P in ((2.0, 13.0), (8.0, 18.5), (5.0, 7.0)):
        g = fl.ground(cam, fl.pixel(cam, [(*P, 0)])[0][0]); check(math.dist(g, P) < 0.02, f'{size}: the floor place of {P} comes back: {g}')
near, away = pf.Floor(court(), (1280, 720)), pf.Floor(court(C=(5.0, 20.0, 1.8), yaw=180.0), (1280, 720))
a, b = (f.pixel(f.cam(0), [(2.0, 16.0, 0)])[0][0] for f in (near, away))
check(np.abs(a - b).max() < 0.5, f'a camera at the other glass sees its own near half as near, and left as left: {a} {b}')
g = away.ground(away.cam(0), b); check(math.dist(g, (2.0, 16.0)) < 0.02, f'and back: {g}')
check(near.ground(near.cam(0), (640, 5)) is None, 'above the horizon there is no floor')
half = pf.Floor(court(), (640, 360)); check(np.allclose(near.pixel(near.cam(0), [(2, 16, 0)])[0], 2 * half.pixel(half.cam(0), [(2, 16, 0)])[0], atol=1e-6), 'pictures of half the size, places at half the pixels')
try: pf.Floor(court(C=(5.0, 9.0, 1.8)), (1280, 720)); bad = False
except SystemExit: bad = True
check(bad, 'a camera in the middle of the court is refused')
fl = pf.Floor(court(no_camera_s=[[100, 110, 'knocked']]), (1280, 720)); check(fl.cam(105) is None and fl.cam(111) is not None, 'no camera where the court file has none')
B = lambda t0, t1, p, d: dict(t0=t0, t1=t1, t=(t0 + t1) / 2, ypr_delta=[d, 0, 0], f_scale=1.0, piece=p)
fl = pf.Floor(court(drift=[B(0, 90, 0, 0.0), B(120, 600, 1, 2.0)]), (1280, 720)); check(fl.cam(100) is None and fl.cam(700) is None, 'no camera between two pieces of the track and after it')
fl = pf.Floor(court(drift=[B(0, 100, 0, 0.0), B(110, 600, 1, 2.0)]), (1280, 720)); check([fl.cam(t) is None for t in (95, 105, 112)] == [False, True, False], 'a short gap counts too, also just after a time that has a camera')
check(abs(fl.pixel(fl.cam(30), [(5, 15, 0)])[0][0][0] - fl.pixel(fl.cam(300), [(5, 15, 0)])[0][0][0]) > 10, 'the camera of a time has the turn of that time')

# ---- one sheet for two pictures
fl = near; cam = fl.cam(0); eyes = pf.Bodies.__new__(pf.Bodies); eyes.floor = fl
import types
def fake_nms(d, thr=0.5):
    out = []
    for r in d[np.argsort(-d[:, 4])]:
        if all(max(0, min(r[2], q[2]) - max(r[0], q[0])) * max(0, min(r[3], q[3]) - max(r[1], q[1])) < 0.5 * (r[2] - r[0]) * (r[3] - r[1]) for q in out): out.append(r)
    return np.array(out)
eyes.det = types.SimpleNamespace(nms=fake_nms); L = eyes.places(cam); boxes = [(o[3], o[4], o[3] + (o[1][2] - o[1][0]) * o[2], o[4] + (o[1][3] - o[1][1]) * o[2]) for o in L]
check(all(x0 >= 0 and y0 >= 0 and x1 <= 640.5 and y1 <= 640.5 for x0, y0, x1, y1 in boxes), f'the parts are on the sheet: {boxes}')
check(all(min(p[2], q[2]) - max(p[0], q[0]) < 1 or min(p[3], q[3]) - max(p[1], q[1]) < 1 for i, p in enumerate(boxes) for q in boxes[:i]), 'and none lies on another')


class Spots:
    """A detector for tests: every blob of pure red is a body."""
    def raw(self, s):
        import cv2
        m = ((s[:, :, 2] > 200) & (s[:, :, 1] < 60) & (s[:, :, 0] < 60)).astype(np.uint8); k, _, st, _ = cv2.connectedComponentsWithStats(m)
        return np.array([[x, y, x + w, y + h, 0.9] for x, y, w, h, n in st[1:] if n > 8], float).reshape(-1, 5)


def scene(places):
    im = np.full((720, 1280, 3), 90, np.uint8)
    for p in places: x0, y0, x1, y1 = [int(round(v)) for v in box(fl, 0, *p)[:4]]; im[y0:y1, x0:x1] = (0, 0, 255)
    return im


eyes.m = Spots(); one, two = [(2.0, 14.0), (7.5, 17.0), (3.0, 4.0)], [(8.0, 12.0), (3.0, 19.0), (7.6, 5.0), (2.0, 3.6)]
got = eyes.look([scene(one), scene(two)], cam)
for want, g in zip((one, two), got):
    P = pf.bodies_on_court(fl, cam, g); check(len(P) == len(want), f'{len(want)} bodies in the picture: {P}')
    check(all(min(math.hypot(p[0] - x, (p[1] - y) * .4) for p in P) < 0.35 for x, y in want), f'each at its place: {want} {P}')
check(len(eyes.look([scene(one)], cam)) == 1, 'a last picture alone')

# ---- which boxes are bodies on this court
P = pf.bodies_on_court(fl, cam, [box(fl, 0, 3, 15), box(fl, 0, 13.5, 15), box(fl, 0, 5, 15, tall=4.0), box(fl, 0, 5, 14, tall=0.4), box(fl, 0, 6, 5, score=0.35), box(fl, 0, 6, 16, score=0.35)])
check(sorted(round(p[0]) for p in P) == [3, 6], f'not the next court, not a post, not a bag, not a doubtful near one: {P}')
low = box(fl, 0, 4, 2.0); P = pf.bodies_on_court(fl, cam, [low]); check(len(P) == 1 and P[0][3], f'a body cut by the lower edge stays, and says so: {P}')
P = pf.bodies_on_court(fl, cam, [[600, 690, 640, 720, .9]]); check(len(P) == 1 and P[0][3], f'a body of which the picture holds a small part is not judged by its height: {P}')

# ---- the net hides far feet: the depth then comes from the width, from every height of the phone
def hidden(f, x, y):
    """The box of a body on the far place (x, y) that ends at the tape of the net."""
    c = f.cam(0); cx, cy = f.lens(c); q, _ = f.pixel(c, [(x, y, 0), (x, y, pf.TALL), (cx + (x - cx) * (pf.NET - cy) / (y - cy), pf.NET, pf.TAPE)]); w = pf.WIDE * c.f / (y - cy)
    return [q[1, 0] - w / 2, q[1, 1], q[1, 0] + w / 2, q[2, 1], .8]
for h, p in ((1.5, 0.0), (1.8, 5.0), (2.2, 9.5), (3.0, 12.0)):
    f = pf.Floor(court(C=(5.0, 0.0, h), pitch=p), (1280, 720)); c = f.cam(0)
    for x, y in ((2.0, 15.0), (7.0, 18.0)):
        q = pf.bodies_on_court(f, c, [hidden(f, x, y)]); check(len(q) == 1 and q[0][6] and abs(q[0][0] - x) < .15 and abs(q[0][1] - y) < .6, f'phone at {h} m: a body at {(x, y)} with its feet behind the net: {q}')
    g = f.pixel(c, [(4.0, pf.NET, pf.TAPE)])[0][0]; n = f.at_net(c, g); check(math.dist(n, (4.0, pf.TAPE)) < .01, f'the place in the plane of the net comes back: {n}')
q = pf.bodies_on_court(away, away.cam(0), [hidden(away, 7.0, 17.0)]); check(len(q) == 1 and q[0][6] and abs(q[0][0] - 7) < .15 and abs(q[0][1] - 17) < .6, f'also from the other glass, left as left: {q}')
b = hidden(fl, 5, 14); m = (b[0] + b[2]) / 2; q = pf.bodies_on_court(fl, cam, [[m - 60, b[1] - 60, m + 60, b[3], .9]]); check(not any(p[6] for p in q), f'a wide box that ends at that line is a near thing, not a far body: {q}')
q = pf.bodies_on_court(fl, cam, [box(fl, 0, 3, 12)]); check(len(q) == 1 and not q[0][6] and abs(q[0][1] - 12) < .1, f'feet that are seen say the depth themselves: {q}')

# ---- two bodies in a half, followed; what is not seen is missing, not a sign
body = lambda x, y, r=1.0, cut=False, s=0.9, w=0.4: (x, y, r, cut, s, w, False)
X = pf.slots([0., 1.], [[body(2, 12), body(7, 13)], [body(7, 12.8), body(2, 13.2)]], True); check(X[1].tolist() == [[2, 13.2], [7, 12.8]], f'by the least way, not by their order, also when the front one becomes the back one: {X}')
X = pf.slots([0., 1.], [[body(2, 12), body(7, 13)], [body(7.2, 13)]], True); check(np.isnan(X[1, 0]).all() and X[1, 1, 0] == 7.2, 'one body alone goes on as the one that it was')
X = pf.slots([0.], [[body(2, 12, s=.5), body(7, 13), body(5, 15), body(3, 4)]], True); check(sorted(X[0, :, 0]) == [5, 7], 'the two surest of this half')
line = lambda n, holes, y=3.0: np.array([[[np.nan] * 2 if i in holes else [i, y], [1.0, y]] for i in range(n)], float); T = np.arange(20.); yes = np.ones(20, bool)
F = pf.fill(T, line(20, {5, 6}), yes, True); check(F[5, 0].tolist() == [5, 3] and F[6, 0].tolist() == [6, 3], 'a short gap: the way between the two sightings'); F = pf.fill(T, line(20, range(5, 12), 9.), yes, False)
check(F[8, 0].tolist() == [8, pf.NET - pf.DEEP] and F[8, 1, 1] == 9, f'a near body that left the picture for some seconds is behind the view: at the back: {F[8]}'); F = pf.fill(T, line(20, {5}, 9.), yes, False); check(F[5, 0, 1] == 9, 'one missed picture is not a step back')
check(np.isnan(pf.fill(T, line(20, range(5, 12)), yes, True)[8, 0]).all(), 'a far body lost for long is not known'); no = yes.copy(); no[6] = False; check(np.isnan(pf.fill(T, line(20, {5, 6, 7}), no, True)[5:8, 0]).all(), 'nothing is filled over a picture without a camera')

# ---- what one picture says
K = {k: i for i, k in enumerate(pf.MEAS)}
seen = [(0.0, [body(2, 12), body(7, 19), body(3, 5), body(8, 7)]), (1.0, [body(7.5, 19), body(2, 12), body(3, 5), body(8, 7)]), (2.0, None), (9.0, [body(2, 12)])]; T, M = pf.measure(seen); r = {k: M[1][i] for k, i in K.items()}
check((r['far_front'], r['far_back'], r['near_front'], r['near_back']) == (2, pf.DEEP, 3, 5), f'depths count from the net, and beyond {pf.DEEP} m there is only "at the back": {r}')
check((r['far_gap'], r['near_gap'], r['far_mid'], r['far_back_side'], r['near_back_side'], r['cross'], r['front_cross']) == (5.5, 5, .25, 2.5, 2, 4.5, 6), f'sides and distances across: {r}')
check(abs(r['v_far_max'] - .5) < 1e-6 and abs(r['v_far'] - .25) < 1e-6 and r['v_near'] == 0, f'speeds: {r}'); check(np.isnan(M[2]).all() and np.isnan(M[3]).all(), 'a picture without a camera says nothing; one known body of two says no depth, and there is no speed across a hole')
v = [pf.measure([(0.0, [body(5, y), body(1, y)]), (1.0, [body(5, y + 1), body(1, y)])])[1][1][K[k]] for y, k in ((12, 'v_far_max'), (6, 'v_near_max'))]; check(np.allclose(v, [.5, 1]), f'a way in depth counts half at the far end: {v}')
v = [pf.measure([(0.0, [body(5, 6), body(1, 6)]), (dt, [body(7, 6), body(1, 6)])])[1][1][K['v_near_max']] for dt in (1.0, 2.0, 5.0)]; check(np.allclose(v[:2], [2, 1]) and np.isnan(v[2]), f'metres a second, and none over a hole of 5 s: {v}')
v = pf.measure([(0.0, [body(5, 12), body(1, 6), body(3, 5)])])[1][0]; check(np.isnan([v[K[k]] for k in ('far_front', 'far_back', 'far_gap', 'cross')]).all() and v[K['near_back']] == 5, 'one known body of two does not speak for both, and does not spoil the other half')
m = [(t, None if P is None else [(10 - p[0], *p[1:]) for p in P]) for t, P in seen]; check(np.allclose(pf.measure(m)[1], M, equal_nan=True), 'left and right are alike')
q = [(float(t), [body(2, 12), body(7, 19), body(3, 5), body(8, 7)]) for t in range(6)]; less = [(t, P[:3] if t == 3 else P) for t, P in q]; check(np.allclose(pf.measure(q)[1], pf.measure(less)[1], equal_nan=True), 'a body that the picture misses once changes no number')
more = [(t, [(*p[:2], .7, True, .9, .8, True) for p in P]) for t, P in q]; check(np.allclose(pf.measure(q)[1], pf.measure(more)[1], equal_nan=True), 'nor do the size of the boxes and the edge of the picture')

# ---- the sound: clicks against their own surroundings
rng = np.random.default_rng(1); x = rng.normal(0, 0.01, 60 * pf.SR).astype(np.float32)
for s in (20.0, 25.0, 40.0): i = int(s * pf.SR); x[i:i + 320] += rng.normal(0, 0.3, 320) * np.exp(-np.arange(320) / 60)
C_, L_ = pf.sound_rows(x); c = C_[2]; check(C_.shape == (3, 6000) and all(c[int(s * 100):int(s * 100) + 3].max() > 10 for s in (20.0, 25.0, 40.0)), 'a hit stands out')
check(np.median(np.abs(c)) < 2, 'the noise between them does not'); C2, L2 = pf.sound_rows(x * 20); check(np.allclose(C2, C_, atol=0.1) and np.allclose(L2, L_, atol=0.1), 'a louder film gives the same rows: no level of the whole film')

# ---- moments: windows round a time
T = np.arange(0, 60, 1.0); M = np.full((60, len(pf.MEAS)), np.nan); M[:, 0] = T; t, X = pf.moments(T, M, (C_, L_), 0, 60); n = pf.names(); check(X.shape == (120, len(n)), 'one name a column')
k = int(30 / pf.STEP); check(abs(X[k, n.index('far_front[-5,-2.6]')] - 26) < 1e-5 and abs(X[k, n.index('far_front[1.1,2.6]')] - 32) < 1e-5, 'a window before holds the past, one after the future')
check(np.isnan(X[k, n.index('far_back[-5,-2.6]')]), 'what was never seen is not a number'); check(np.isnan(pf.moments(T, M, None, 0, 60)[1][:, -36:]).all(), 'a film without sound')
k = int(20 / pf.STEP); check(X[k, n.index('click2[0,1]')] > 3 * X[k, n.index('click2[-3,-1]')], 'the hit is in its window')
Y = pf.own_scale(X); Z = X.copy(); Z[:, -36:] = Z[:, -36:] * 3 + 7; check(np.allclose(Y[:, -36:], pf.own_scale(Z)[:, -36:], atol=1e-3) and abs(Y[:, -36:].mean()) < 1e-3 and np.array_equal(Y[:, :-36], X[:, :-36], equal_nan=True), 'the sound counts against its own film, the metres stay metres')
check((pf.own_scale(pf.moments(T, M, None, 0, 60)[1])[:, -36:] == 0).all(), 'a film without sound: nothing to say')

# ---- trees
tree = dict(base=0.5, trees=[[[0, -1, 1, -1, -1], [2.0, 0, 5.0, 0, 0], [1, 0, 0, 0, 0], [1, 0, 3, 0, 0], [2, 0, 4, 0, 0], [0, 1.0, 0, 2.0, 4.0]]])
check(pf.trees_answer(tree, np.array([[1.0, 9], [2.0, 9], [3.0, 5.0], [3.0, 6.0], [np.nan, 0], [3.0, np.nan]])).tolist() == [1.5, 1.5, 2.5, 4.5, 1.5, 4.5], 'left when at or under the limit; a missing value goes where it was taught')

# ---- moments -> points
def world(points, n=240, play=2.0, quiet=-2.0):
    p, s, e = np.full(n, quiet), np.full(n, -4.0), np.full(n, -2.0)
    for a, b in points: p[a:b] = play; s[a] = 3; e[b] = 2
    return p, s, e
W = [(20, 50), (70, 80), (90, 170)]; check(pf.segments(*world(W)) == W, f'three clear points: {pf.segments(*world(W))}')
p, s, e = world([(20, 90)]); p[45:52] = -1.0; check(pf.segments(p, s, e) == [(20, 90)], 'a quiet moment in a rally, with no serve after it, does not cut it')
s[52] = 3; e[45] = 2; check(pf.segments(p, s, e) == [(20, 45), (52, 90)], 'with an end and a serve it does')
p, s, e = world([(20, 90)]); p[60] = np.nan; q = pf.segments(p, s, e); check(all(b <= 60 or a > 60 for a, b in q), f'no point holds a moment without a camera: {q}')
check(pf.segments(*world([])) == [], 'no play, no point'); q = pf.segments(*world([(10, 230)])); check(all((b - a) * pf.STEP <= pf.MAX_POINT for a, b in q), 'no point is longer than any point')
q = pf.segments(*world([(20, 40), (43, 80)])); check(all((c[0] - b[1]) * pf.STEP >= pf.MIN_GAP for b, c in zip(q, q[1:])), f'a pause before every serve: {q}')
p, s, e = np.full(100, -2.0), np.full(100, -4.0), np.full(100, -2.0); p[20:50] = 2; p[50:56] = .2; s[20] = 3; e[50] = 2; check(pf.segments(p, s, e) == [(20, 50)], 'a point ends at its end, not when the last body stands still')


def best(p, s, e, i=0):
    """The most that any set of points can earn, by trying all of them (steps of 1 s: 2 s or more long, 3 s between them)."""
    if i >= len(p): return 0.0
    return max([best(p, s, e, i + 1)] + [s[i] - 1 + p[i:j].sum() + (e[j] if j < len(p) else 0) + best(p, s, e, j + 3) for j in range(i + 2, len(p) + 1)])


for k in range(12):
    p, s, e = rng.normal(0, 2, 12), rng.normal(0, 2, 12), rng.normal(0, 2, 12); q = pf.segments(p, s, e, step=1.0, open_=1.0); v = sum(s[i] - 1 + p[i:j].sum() + (e[j] if j < 12 else 0) for i, j in q)
    check(abs(v - best(p, s, e)) < 1e-9 and all(c[0] - b[1] >= 3 for b, c in zip(q, q[1:])), f'no other set of points earns more: {q} {v} {best(p, s, e)}')
E = pf.evidence(np.arange(240) * .5, *world(W)[:2], W); i = {k: j for j, k in enumerate(pf.EVID)}
check(E[1][i['length']] == 5 and E[1][i['gap_before']] == 10 and E[1][i['gap_after']] == 5 and E[0][i['gap_before']] == 60 and E[0][i['serve']] == 3 and E[0][i['before']] == -2 and E[0][i['serve_inside']] == -4, f'the evidence of a point: {E[1]}')
c = dict(base=0.0, w=[1.0] + [0.0] * 9, mean=[2.0] * 10, sd=[2.0] * 10); check(abs(pf.chance(c, np.array([[2.0] * 10]))[0] - .5) < 1e-9 and pf.chance(c, np.array([[6.0] * 10]))[0] > .87, 'more evidence, more confidence')

# ---- what is not play
pt = lambda a, b, c=0.9, w=0.9, s=3.0: dict(serve_t=a, end_t=b, confidence=c, confidence_whole=w, evidence=dict(serve=s, play=2.0, play_low=1.0))
game = [pt(600 + 25 * i, 610 + 25 * i, s=2 + i % 3) for i in range(60)]; knock = [pt(100 + 20 * i, 112 + 20 * i, s=0.5 + i % 2) for i in range(20)]
check(pf.warm_up_end(knock + game) == 600, f'a knock-up (rallies that no real serve opens, then a break) is before the match: {pf.warm_up_end(knock + game)}')
check(pf.warm_up_end(game) == 0.0 and pf.warm_up_end([pt(100, 110, s=0)] + game) == 0.0, 'a film that begins with the match, or with one weak point, has no knock-up')
gap = [pt(100 + 20 * i, 112 + 20 * i, s=2 + i % 3) for i in range(20)]; check(pf.warm_up_end(gap + game) == 0.0, 'a break after real points is a break, not the end of a knock-up')
check(pf.warm_up_end(knock + [pt(505, 515), pt(530, 540)] + game) == 600, 'two good rallies at the end of a knock-up belong to it: it ends at the break')
check(pf.warm_up_end(knock) == 0.0, 'too short a film: nothing is called a knock-up'); shift = lambda P, d: [dict(p, evidence=dict(p['evidence'], serve=p['evidence']['serve'] + d)) for p in P]
check(pf.warm_up_end(shift(knock + game, -3)) == 600 and pf.warm_up_end(shift(gap + game, -3)) == 0.0, 'the usual point of the film itself is the measure: a film where all odds are lower gives the same answer')
q = pf.not_play([pt(600, 610), pt(625, 640), pt(740, 750)], [(660, 670)], 0.0, 900.0, 600.0, lambda a, b: 0.5)
check([(k['from_s'], k['to_s'], k['kind']) for k in q] == [(0.0, 600.0, 'warm_up'), (660, 670, 'no_camera'), (670, 740, 'break'), (750, 900.0, 'break')], f'warm-up, breaks and no camera, each once: {q}')

# ---- the reel
P = [pt(100, 130), pt(133.5, 160), pt(200, 220, w=0.3), pt(300, 308), pt(400, 440, w=0.7)]; q = pf.reel(P)
check([r['serve_t'] for r in q] == [400, 100, 133.5], f'the longest sure ones, best first; no doubtful one, no short one: {q}')
r = {k['serve_t']: k['clip'] for k in q}; check(r[400] == [398.0, 445.0] and r[100][0] == 98.0 and 130 < r[100][1] <= 132.5 and r[133.5][0] >= 130.5 and r[133.5][0] < 133.5, f'before the serve, after the end, never into the point beside it: {r}')
q = pf.reel([pt(100, 130, w=0.1), pt(131, 160)]); check(130 < q[0]['clip'][0] < 131, f'not into the point before it: {q}')

# ---- a film that is not like what the model knows
lim = dict(serve=1.9, play=1.0); check(pf.strange([], lim) == 'no point was found', 'no points, no reel'); many = [pt(i, i + 1, s=s) for i, s in enumerate((-3, 2, 2, 2, 9))]
check(pf.strange(many, lim) is None, 'one bad point is not a strange film'); q = pf.strange(many, dict(serve=2.1, play=1.0)); check('serve 2.00, least 2.10' in q and 'play' not in q, f'the usual serve against the least, with both numbers in the reason: {q}')
q = pf.strange(many, dict(serve=1.0, play=2.5)); check('play 2.00, least 2.50' in q and 'serve' not in q, f'the usual play too: {q}'); check(pf.strange([pt(i, i + 1, s=s) for i, s in enumerate((0, 0, 0, 0, 9, 9))], dict(serve=1.0)) is not None, 'a few great serves do not hide it')

# ---- all of it, on a match that is played by dots: a model of one tree (near bodies at the net or not) is enough to see that the parts fit
fl = near; pics = []
for t in range(0, 300):
    on = any(a <= t < a + 15 for a in range(20, 300, 40)); pics.append([float(t), [box(fl, t, *q) for q in ([(2, 13), (8, 16), (3, 7), (7, 7.5)] if on else [(2, 13), (8, 16), (3, 4.4), (7, 4.2)])]])
pics[150][1] = None; pics[30].append([[1, 2, 3, 4]]); n = pf.names(); leaf = lambda f, th, lo, hi: dict(base=0.0, trees=[[[n.index(f), -1, -1], [th, 0, 0], [1, 0, 0], [1, 0, 0], [2, 0, 0], [0, lo, hi]]])
flat = dict(base=2.0, w=[0.0] * 10, mean=[0.0] * 10, sd=[1.0] * 10); start = leaf('near_front[1.1,2.6]', 4.0, 1, -6); start['trees'] += leaf('near_front[-2.6,-1.1]', 4.0, -6, 1)['trees']
model = dict(names=n, play=leaf('near_front[-1.1,0.05]', 4.0, 3, -3), serve=start, end=leaf('near_front[0.05,1.1]', 4.0, -3, 1), guard=dict(serve=-9.0, play=-9.0), shift=2.0, open=1.0, w_serve=1.0, w_end=1.0, bias=0.0, chance={k: flat for k in ('point', 'whole', 'serve', 'end')})
look = json.loads(json.dumps(dict(size=[1280, 720], focal=553.3, pictures=pics))); r = pf.find(look, court(), None, model)
full = [p for p in r['points'] if not 140 <= p['serve_t'] < 156]; check(len(full) == 6 and all(abs(p['serve_t'] - a) <= 1 and abs(p['end_t'] - a - 15) <= 1 for p, a in zip(full, (20, 60, 100, 180, 220, 260))), f"the points of a match of dots: {[(p['serve_t'], p['end_t']) for p in r['points']]}")
check(not any(p['serve_t'] < 150 < p['end_t'] for p in r['points']) and any(k['kind'] == 'no_camera' and k['from_s'] == 150 for k in r['not_play']), 'the picture without a camera is in no point, and is listed')
check(r['reel'] and all(c['clip'][0] < c['serve_t'] < c['end_t'] < c['clip'][1] for c in r['reel']), 'and a reel list')
check(pf.find(look, court(), None, dict(model, play=leaf('click0[0,1]', -1.0, -3, 3)))['points'] != [], 'no sound counts as the usual sound, not as a missing number')
g = pf.find(look, court(), None, dict(model, guard=dict(serve=50.0))); check(r['strange_film'] is None and g['reel'] == [] and '50.00' in g['strange_film'] and len(g['points']) == len(r['points']), f"a strange film gets the reason and no reel, its points stay: {g['strange_film']}")
check(pf.find(look, court(), None, dict(model, shift=-50.0))['points'] == [], 'the shift of the model file moves the odds of a serve and an end')
part = pf.find(look, court(no_camera_s=[[210, 400, 'moved']]), None, model); check(part['points'] and max(p['end_t'] for p in part['points']) <= 210, 'no point where the court file has no camera, whatever a saved look says')
keep = pf.warm_up_end; pf.warm_up_end = lambda pts: 50.0; w = pf.find(look, court(), None, model); pf.warm_up_end = keep
check(w['points'][0]['serve_t'] > 50 and len(w['warm_up_spans']) == 1 and w['not_play'][0]['kind'] == 'warm_up' and all(c['serve_t'] > 50 for c in w['reel']), 'what was before the match is no point and is not in the reel')
json.dumps(r); try_ = dict(model, names=n[1:])
try: pf.find(look, court(), None, try_); bad = False
except AssertionError: bad = True
check(bad, 'a model made for other measures is refused')

# ---- a labelled film, shown to other phones
P = [[body(2, 13), body(7, 16), body(3, 5), body(7, 6)] for _ in range(60)]; W = vw.world(np.arange(60.), P, seed=1); check(all(len(w) == 4 for w in W), 'four bodies in the world')
ok = lambda q, f: len(q) == 4 and all(min(math.hypot(p[0] - x, (min(p[1], 16) - min(y, 16)) * .5) for p in q) < .8 for x, y in [(10 - b[0], 20 - b[1]) if f.flip else b[:2] for b in P[0]])
for c in (vw.phone(1.8, 0), vw.phone(2.2, 9.5, x=4.5, yaw=2), vw.phone(3.0, 12), vw.phone(2.5, 5, far=True)):
    f, B = vw.show(W, c, seed=2, miss=0.0); q = [pf.bodies_on_court(f, f.cam(0), b) for b in B]; k = sum(ok(b, f) for b in q); check(k >= 45, f"the bodies are at their places again from {c['camera']['C']}: {k} of 60")
f, B = vw.show(vw.world(np.arange(200.), [[body(5, 18)]] * 200), vw.phone(1.8, 0), seed=4, miss=0.0); q = np.mean([p[0][6] for b in B for p in [pf.bodies_on_court(f, f.cam(0), b)] if p]); check(.5 < q < .95, f'the net hides the feet of most far bodies, not of all: {q}')
check(all(0 <= b[0] <= b[2] <= 1280 and 0 <= b[1] <= b[3] <= 720 for c in (vw.phone(1.6, -5), vw.phone(1.6, 5, yaw=20)) for q in vw.show(vw.world(np.arange(60.), [[body(5, 2.6), body(9, 5), body(1, 6), body(5, 14)]] * 60), c)[1] for b in q), 'no box leaves the picture')
f, B = vw.show(W, vw.phone(1.8, 0), seed=2, miss=1.0); check(all(b == [] for b in B), 'a detector that finds nothing')
check(vw.show(W, vw.phone(1.8, 0), seed=5)[1] == vw.show(W, vw.phone(1.8, 0), seed=5)[1] and vw.world([0.], [None]) == [None] and vw.show([None], vw.phone(1.8, 0))[1] == [None], 'the same seed, the same film; no camera stays no camera')
low = lambda c: np.mean([len([b for b in q if b[3] >= 719]) for q in vw.show(vw.world(np.arange(60.), [[body(5, 2.6)]] * 60), c, miss=0.0)[1]]); check(low(vw.phone(1.6, -5)) > .9 and low(vw.phone(1.6, 25)) == 0, 'the lower edge cuts a near body when the phone looks up, not when it looks down')
q = [[body(5, 14), body(5.1, 5)]] * 60; n4 = lambda h: np.mean([len(b) for b in vw.show(vw.world(np.arange(60.), q), vw.phone(h, 0 if h < 2 else 12), miss=0.0)[1]]); check(n4(1.5) < 1.2 and n4(3.0) > 1.8, f'a body behind another is not found from low, and is from high: {n4(1.5)}, {n4(3.0)}')
gone = [[body(2, 13), body(8, 15), body(3, 6)] + ([body(7, 5)] if not 20 <= i < 30 else []) for i in range(60)]; W = vw.world(np.arange(60.), gone); check(all(len(w) == 4 and min(b[1] for b in w) < 3 for w in W[21:29]), 'a near body that left the picture stands behind the view of the real phone')
p = vw.phones(200, 3); h = [c['camera']['C'][2] for c in p]; check(1.5 <= min(h) < 1.6 and 2.9 < max(h) <= 3.0 and .2 < np.mean([c['camera']['C'][1] > 10 for c in p]) < .45, 'phones of all heights, some at the far glass')

# ---- the model file of the repository fits the code
m = json.load(open(pf.MODEL)); check(m['names'] == n and set(m['chance']) == {'point', 'whole', 'serve', 'end'} and all(len(c['w']) == len(pf.EVID) for c in m['chance'].values()), 'the model file is for these measures'); check(set(m['guard']) == {'serve', 'play'}, 'and it has a limit for a strange film')
check(all(np.isfinite(pf.trees_answer(m[k], np.full((3, len(n)), np.nan))).all() for k in ('play', 'serve', 'end')), 'and it answers')

print(f'ok {N} checks')
