"""Tests of point_finder.py with made-up pictures, sounds and matches: no film, no detector file, no network.

usage: python test_point_finder.py        (numpy, scipy, OpenCV; the last line is "ok <n> checks"; without them it checks nothing and says so)
"""
import contextlib, io, json, math, os, shutil, signal, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: import numpy as np, scipy, cv2      # noqa: F401
except ImportError: print('ok 0 checks, WITHOUT numpy'); sys.exit(0)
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

strong = court(f=700.0); strong['camera'].update(k1=-0.25, k2=0.05); f = pf.Floor(strong, (1280, 720)); q = [math.dist(f.ground(f.cam(0), f.pixel(f.cam(0), [(*P, 0)])[0][0]), P) for P in ((1.0, 5.0), (9.0, 5.0), (1.0, 12.0))]
check(max(q) < .02, f'a lens that bends lines: the floor place still comes back: {q}')
back = pf.Floor(court(yaw=180.0), (1280, 720)); check(back.at_net(back.cam(0), (640, 360)) is None, 'a ray that goes away from the net never crosses it')
for bad in (dict(accuracy='exact'), dict(camera=None), {}, dict(court(), accuracy='coarse')):
    try: pf.Floor(bad, (1280, 720)); q = ''
    except SystemExit as e: q = str(e)
    check(len(q) > 15, f'a court file without an exact camera is refused with the reason: {bad} {q!r}')
f = pf.Floor(court(no_camera_s=[[100, 110, 'slid'], [500, 9999, 'fell']]), (1280, 720)); check([round(f.nearest(t)) for t in (50, 102, 108, 700)] == [50, 100, 110, 500] and all(f.cam(f.nearest(t)) for t in (50, 102, 108, 700)), 'the nearest time that has a camera')
f = pf.Floor(court(drift=[B(0, 90, 0, 0.0), B(120, 600, 1, 2.0)]), (1280, 720)); check([f.nearest(t) for t in (100, 115, 700)] == [90, 120, 600] and f.cam(90) is not None, 'also between the pieces of a track and after it'); f = pf.Floor(court(no_camera_s=[[-1e10, 1e10, 'all']]), (1280, 720)); check(f.nearest(5) is None, 'none, when no time has one')

# ---- a phone that moved a little: the still things say how much
cam = near.cam(0); by = np.radians([1.2, -.8, .5]); P0 = [((i + .5) * 320, (j + .5) * 240) for i in range(4) for j in range(3)]; X = np.array([cam.C + 10 * near._ray(cam, q) for q in P0]); move = near.turned(cam, by).project(X) - np.array(P0)
still = [(*q, *m) for q, m in zip(P0, move)]; got, off = near.turn(cam, still); check(np.abs(got - by).max() < 1e-4 and off.max() < .1, f'the turn comes back: {np.degrees(got)}')
wild = [(*q[:2], q[2] + 40 * (i % 4 == 0), q[3] - 30 * (i % 4 == 0)) for i, q in enumerate(still)]; got, off = near.turn(cam, wild); check(np.abs(got - by).max() < 1e-3 and len(off) == 9, 'three places that a player covers are left out')
check(near.turn(cam, [(*q[:2], *rs) for q, rs in zip(still, np.random.default_rng(0).uniform(-50, 50, (12, 2)))]) is None and near.turn(cam, still[:3]) is None, 'places that move each its own way are no turn, nor are three places')
import cv2
r0 = np.random.default_rng(5); room = cv2.GaussianBlur(cv2.resize(r0.integers(0, 255, (90, 160, 3)).astype(np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST), (0, 0), 2)
def turned_view(im, by):
    """The picture that the same phone gives after a small turn."""
    c2 = near.turned(cam, by); g = np.array([[u, v] for v in range(0, 721, 40) for u in range(0, 1281, 40)], float); X = np.array([c2.C + 10 * near._ray(c2, q) for q in g]); m = cam.project(X).reshape(19, 33, 2).astype(np.float32)
    big = cv2.warpAffine(m, np.array([[40, 0, 0], [0, 40, 0]], float), (1280, 720), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE); return cv2.remap(im, big[..., 0], big[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
s0 = pf.small(room); check(s0.shape == (180, 320), 'a small picture'); by = np.radians([1.0, .6, 0]); q = near.turn(cam, pf.still_things(s0, pf.small(turned_view(room, by)), 1280)); check(q is not None and np.abs(np.degrees(q[0] - by)).max() < .25, f'the turn between two pictures: {q and np.degrees(q[0])}')
check(len(pf.still_things(s0, pf.small(cv2.convertScaleAbs(turned_view(room, by), alpha=.6)), 1280)) == 12, 'also in other light'); lamp = np.clip(room * .35 + 170 * np.exp(-((np.arange(1280) % 320 - 230) / 70.) ** 2)[None, :, None], 0, 255).astype(np.uint8); q = pf.still_things(s0, pf.small(lamp), 1280); check(len(q) >= 10 and max(abs(v) for p in q for v in p[2:]) < 1, f'also when lamps throw spots of light on it: {len(q)}'); other = cv2.resize(r0.integers(0, 255, (90, 160, 3)).astype(np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST); check(len(pf.still_things(s0, pf.small(other), 1280)) <= 3 and pf.still_things(s0, pf.small(np.zeros_like(room)), 1280) == [], 'another scene, or the dark, has no still thing of the first')

# ---- one sheet for two pictures
fl = near; cam = fl.cam(0); eyes = pf.Bodies.__new__(pf.Bodies); eyes.floor = fl
import types
def fake_nms(d, thr=0.5):
    out = []
    for r in d[np.argsort(-d[:, 4], kind='stable')]:
        same = lambda q: (lambda o: o / ((r[2] - r[0]) * (r[3] - r[1]) + (q[2] - q[0]) * (q[3] - q[1]) - o))(max(0, min(r[2], q[2]) - max(r[0], q[0])) * max(0, min(r[3], q[3]) - max(r[1], q[1])))
        if all(same(q) < 0.45 for q in out): out.append(r)
    return np.array(out)
eyes.det = types.SimpleNamespace(nms=fake_nms); L = eyes.places([cam, cam]); boxes = [(o[3], o[4], o[3] + (o[1][2] - o[1][0]) * o[2], o[4] + (o[1][3] - o[1][1]) * o[2]) for o in L]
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
got = eyes.look([scene(one), scene(two)], [cam, cam])
for want, g in zip((one, two), got):
    P = pf.bodies_on_court(fl, cam, g); check(len(P) == len(want), f'{len(want)} bodies in the picture: {P}')
    check(all(min(math.hypot(p[0] - x, (p[1] - y) * .4) for p in P) < 0.35 for x, y in want), f'each at its place: {want} {P}')
check(len(eyes.look([scene(one)], [cam])) == 1, 'a last picture alone')
q = eyes.look([scene([(5.0, 4.0)])], [cam])[0]; want = box(fl, 0, 5.0, 4.0); check(len(q) == 1 and np.abs(q[0][:4] - want[:4]).max() < 6, f'a near body that the edge of the band cuts is found once, and whole: {q} {want}')
q = eyes.look([scene([(5.0, 2.7)])], [cam])[0]; check(len(q) == 1, f'also when the band holds less than half of it: {q}')
sky = pf.Floor(court(pitch=-45.0), (1280, 720)); eyes.floor = sky; check(eyes.band(sky.cam(0)) is None and eyes.look([scene([])], [sky.cam(0)])[0].shape == (0, 5), 'a phone that looks up has no band, and no crash'); eyes.floor = back; check(eyes.band(back.cam(0)) is None, 'nor one that looks away'); eyes.floor = fl
c2 = fl.turned(cam, np.radians([10, 0, 0])); q = eyes.places([cam, c2]); check(q[2][1] == eyes.band(cam) and q[3][1] == eyes.band(c2) and q[2][1] != q[3][1], 'each picture has the band of its own camera')

# ---- which boxes are bodies on this court
P = pf.bodies_on_court(fl, cam, [box(fl, 0, 3, 15), box(fl, 0, 13.5, 15), box(fl, 0, 5, 15, tall=4.0), box(fl, 0, 5, 14, tall=0.4), box(fl, 0, 6, 5, score=0.35), box(fl, 0, 6, 16, score=0.35)])
check(sorted(round(p[0]) for p in P) == [3, 6], f'not the next court, not a post, not a bag, not a doubtful near one: {P}')
low = box(fl, 0, 4, 2.0); P = pf.bodies_on_court(fl, cam, [low]); check(len(P) == 1 and P[0][3], f'a body cut by the lower edge stays, and says so: {P}')
P = pf.bodies_on_court(fl, cam, [[600, 690, 640, 720, .9]]); check(len(P) == 1 and P[0][3], f'a body of which the picture holds a small part is not judged by its height: {P}')

P = pf.bodies_on_court(fl, cam, [box(fl, 0, .3, 4.1), box(fl, 0, 9.7, 4.1), box(fl, 0, 3, 5)]); check(len(P) == 3 and [p[3] for p in sorted(P)] == [True, False, True], f'a body that the side of the picture cuts says so: {P}')
hi = pf.Floor(court(C=(5.0, 0.0, 3.0), pitch=12.0), (1280, 720)); hc = hi.cam(0); P = pf.bodies_on_court(hi, hc, [box(hi, 0, x, y) for x, y in ((5, 21.2), (5, 20.2), (5, 16))]); check(sorted(round(p[1]) for p in P) == [16, 20] and max(p[1] for p in P) == 20.0, f'nobody behind the far glass: {P}')
P = pf.bodies_on_court(fl, cam, [box(fl, 0, x, y) for x, y in ((-.15, 14), (10.15, 14), (-.5, 14), (10.5, 14))]); check(sorted(round(p[0], 1) for p in P) in ([-.2, 10.2], [-.1, 10.1]), f'nobody beside the walls, but a player at the wall: {P}')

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
low = pf.Floor(court(C=(5.0, 0.05, 1.5), pitch=0.0), (1280, 720)); lc = low.cam(0); check(pf.bodies_on_court(low, lc, [box(low, 0, 5.0, 25.0, wide=.39)]) == [], 'a person 5 m behind the far glass, whose feet seem to be at the tape, is not on this court')
def at_tape(f, x, y, z1, wide=pf.WIDE):
    """The box of a body at (x, y) whose top is z1 m high and whose lower end lies on the ray over the tape."""
    c = f.cam(0); cx, cy = f.lens(c); q, _ = f.pixel(c, [(x, y, z1), (x, y, c.C[2] - (c.C[2] - pf.TAPE) * (y - cy) / (pf.NET - cy))]); w = wide * c.f / (y - cy); return [q[1, 0] - w / 2, q[0, 1], q[1, 0] + w / 2, q[1, 1], .9]
q = [pf.bodies_on_court(fl, cam, [at_tape(fl, 5, y, z)]) for y, z in ((7.5, 1.75), (8.5, 2.7))]; check(q == [[], []], f'a near body that a thing cuts, or that jumps, is not put into the far half: {q}')
u, v = fl.pixel(cam, [(5.0, pf.NET, pf.TAPE)])[0][0]; check(pf.bodies_on_court(fl, cam, [[u - 4, v - 8, u + 4, v, .9]]) == [], 'a small thing on the tape is no body'); q = pf.bodies_on_court(fl, cam, [at_tape(fl, 3, 11.2, 1.75)]); check(len(q) == 1 and q[0][6] and abs(q[0][1] - 11.2) < .3, f'a far body close behind the net is there, not further back: {q}')
q = [any(p[6] for p in pf.bodies_on_court(fl, cam, [at_tape(fl, 5, 14, z)])) for z in (.95, 1.75, 2.6)]; check(q == [False, True, False], f'as wide as a body at 14 m, but far too low or too high for what the tape leaves of one: {q}')
up = pf.Floor(court(pitch=-28.0), (1280, 720)); check(pf.bodies_on_court(up, up.cam(0), [[630, 679, 650, 719, .9]]) == [], 'a box that the lower edge of the picture cuts there does not end at the tape')
u, v = fl.pixel(cam, [(3.0, pf.NET, pf.TAPE)])[0][0]; check(pf.bodies_on_court(fl, cam, [[u - 10, v - 20, u + 10, v, .9]]) == [], 'nor is a low thing whose foot is seen at the tape a body at the far glass')
q = pf.bodies_on_court(fl, cam, [box(fl, 0, 3, 12)]); check(len(q) == 1 and not q[0][6] and abs(q[0][1] - 12) < .1, f'feet that are seen say the depth themselves: {q}')

# ---- two bodies in a half, followed; what is not seen is missing, not a sign
body = lambda x, y, r=1.0, cut=False, s=0.9, w=0.4: (x, y, r, cut, s, w, False)
X = pf.slots([0., 1.], [[body(2, 12), body(7, 13)], [body(7, 12.8), body(2, 13.2)]], True); check(X[1].tolist() == [[2, 13.2], [7, 12.8]], f'by the least way, not by their order, also when the front one becomes the back one: {X}')
X = pf.slots([0., 1.], [[body(2, 12), body(7, 13)], [body(7.2, 13)]], True); check(np.isnan(X[1, 0]).all() and X[1, 1, 0] == 7.2, 'one body alone goes on as the one that it was')
X = pf.slots([0.], [[body(2, 12, s=.5), body(7, 13), body(5, 15), body(3, 4)]], True); check(sorted(X[0, :, 0]) == [5, 7], 'the two surest of this half')
X = pf.slots([0., 1.], [[body(2, 12), body(7, 13)], [body(2.3, 12, s=.6), body(7.2, 13, s=.6), body(5, 19, s=.95)]], True); check(X[1, :, 0].tolist() == [2.3, 7.2], f'a third body, however sure, does not take the place of one that goes on its way: {X[1]}')
X = pf.slots([0.], [[body(2, 12, s=.7), body(7, 13, s=.7), body(10.2, 14, s=.75)]], True); check(sorted(X[0, :, 0]) == [2, 7], 'nor does one beside the wall')
a, b = [body(2, 12, s=.8), body(7, 13, s=.9)], [body(2, 12, s=.9), body(7, 13, s=.8)]; X = [pf.slots(T, S, True)[-1, :, 0].tolist() for T, S in (([0., 1.], [a, b]), ([0., 1., 2.], [a, None, b]), ([0., 1., 40.], [a, [], b]))]; check(X == [[7, 2], [2, 7], [2, 7]], f'after a gap without a camera, or after 30 s, nobody is taken for the one of before: {X}')

# ---- who stands on one spot for minutes is no player
r1 = np.random.default_rng(2); T = [float(t) for t in range(400)]; walk = lambda x, y: body(x + 1.5 * r1.uniform(-1, 1), y + 1.5 * r1.uniform(-1, 1)); S = [[walk(3, 14), walk(7, 14), body(5 + r1.normal(0, .05), 20 + r1.normal(0, .2)), walk(3, 6), walk(7, 6)] for _ in T]
q = pf.standers(T, S); check(q == {(i, 2) for i in range(400)}, f'the spectator, and nobody else: {len(q)}'); S[200] = None; check({i for i, _ in pf.standers(T, S)} == set(range(400)) - {200}, 'also over a picture without a camera')
check(pf.standers(T[:30], [[body(2, 13), body(5, 16)]] * 30) == set(), 'nor does half a minute of film say who stands still'); check(pf.standers(T, [[body(5, 11 + 8 * (i % 40) / 40)] for i in range(len(T))]) == set(), 'a player who goes up and down one line is no spectator')
check(pf.standers(T, [[p for j, p in enumerate(P or []) if j != 2 or i < 60] for i, P in enumerate(S)]) == set() and pf.standers([], []) == set() and pf.standers([0.], [None]) == set(), 'one minute on one spot is a player who waits')
M = pf.measure(list(zip(T, S)))[1]; N0 = pf.measure([(t, None if P is None else [p for j, p in enumerate(P) if j != 2]) for t, P in zip(T, S)])[1]; check(np.allclose(M, N0, equal_nan=True), 'the numbers of the game are those without the spectator')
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
v = pf.measure([(0.0, [body(0, 6), body(1, 2)]), (.2, [body(9, 6), body(9, 2)])])[1][1]; check(v[K['v_near']] == 8 and v[K['v_near_max']] == 8, f'nobody runs faster than 8 m/s: a wrong jump counts as that: {v}')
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
few = np.zeros((3, 6000), np.float32); few[:, 2010:2015] = 10; q = pf.moments(T, M, (few, few), 0, 60)[1]; check(X.shape == q.shape and q[k, n.index('click0[0,1]')] == 10 and q[k, n.index('level2[0,1]')] == 10, 'the loud twentieth of a window counts, not its mean')
q = pf.moments(T + 100, M, (few, few), 100, 160, s0=100.0)[1]; check(np.array_equal(q[:, -36:], pf.moments(T, M, (few, few), 0, 60)[1][:, -36:], equal_nan=True), 'the sound of a copy that begins later begins there too')
q = pf.moments(T, M + 1 / 3, None, 0, 60)[1]; check(np.array_equal(q, np.round(q, 3).astype(np.float32), equal_nan=True), 'three decimals: no tree may split on a rounding')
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


p, s, e = np.full(100, -2.0), np.full(100, -4.0), np.full(100, -2.0); p[20:50] = -.2; s[20] = 3; e[50] = 2; check(pf.segments(p, s, e) == [] and pf.segments(p, s, e, bias=.8) == [(20, 50)], 'the bias lifts the play of every moment')
p, s, e = np.full(100, -2.0), np.full(100, np.nan), np.full(100, 0.0); p[20:26] = 1; check(pf.segments(p, s, e, open_=0.0) == [], 'odds of a serve that are not known are no serve')


# two points in one: a short one, a pause in which the players do not stand still, and a long one that a clear serve opens
p, s, e = np.full(120, -2.0), np.full(120, -6.0), np.full(120, -1.0); p[10:90] = .4; s[10] = 3; s[40] = 6; e[90] = 2; far = dict(open_=2.0, w_inside=1.0, inside_from=-1.0)
check(pf.segments(p, s, e, open_=2.0) == [(10, 34), (40, 90)], 'a serve that earns more than the pause costs cuts by itself'); s[40] = -.5; check(pf.segments(p, s, e, open_=2.0) == [(10, 90)] == pf.segments(p, s, e, **far), 'a weak one does not, and costs next to nothing')
s[39:42] = 0, 2.5, 1; w = dict(open_=5.5); check(pf.segments(p, s, e, **w) == [(10, 90)] and pf.segments(p, s, e, **dict(far, **w)) == [(10, 34), (40, 90)], f"a point pays for a clear serve that it runs over: the long rally begins at its own serve: {pf.segments(p, s, e, **dict(far, **w))}")
s[39:42] = -6; s[11:18] = 3; check(pf.segments(p, s, e, **far) == [(10, 90)], f'the odds just after its own serve cost nothing: {pf.segments(p, s, e, **far)}')
s[50:60] = np.nan; check(pf.segments(p, s, e, **far) == [(10, 90)], 'nor do odds that are not known')


def best(p, s, e, i=0, win=0.0, th=0.0):
    """The most that any set of points can earn, by trying all of them (steps of 1 s: 2 s or more long, 3 s between them; from 4 s after its start a point pays for a serve)."""
    if i >= len(p): return 0.0
    return max([best(p, s, e, i + 1, win, th)] + [s[i] - 1 + p[i:j].sum() + (e[j] if j < len(p) else 0) - win * sum(max(0, x - th) for x in s[i + 4:j]) + best(p, s, e, j + 3, win, th) for j in range(i + 2, len(p) + 1)])


for k in range(12):
    p, s, e = rng.normal(0, 2, 12), rng.normal(0, 2, 12), rng.normal(0, 2, 12); q = pf.segments(p, s, e, step=1.0, open_=1.0); v = sum(s[i] - 1 + p[i:j].sum() + (e[j] if j < 12 else 0) for i, j in q)
    check(abs(v - best(p, s, e)) < 1e-9 and all(c[0] - b[1] >= 3 for b, c in zip(q, q[1:])), f'no other set of points earns more: {q} {v} {best(p, s, e)}')
    p = p + 1; q = pf.segments(p, s, e, step=1.0, open_=1.0, w_inside=.7, inside_from=-.5); v = sum(s[i] - 1 + p[i:j].sum() + (e[j] if j < 12 else 0) - .7 * sum(max(0, x + .5) for x in s[i + 4:j]) for i, j in q)
    check(abs(v - best(p, s, e, 0, .7, -.5)) < 1e-9, f'nor with the price of the serves inside: {q} {v} {best(p, s, e, 0, .7, -.5)}')
E = pf.evidence(np.arange(240) * .5, *world(W)[:2], W); i = {k: j for j, k in enumerate(pf.EVID)}
check(E[1][i['length']] == 5 and E[1][i['gap_before']] == 10 and E[1][i['gap_after']] == 5 and E[0][i['gap_before']] == 10 and E[2][i['gap_after']] == 35 and E[0][i['serve']] == 3 and E[0][i['before']] == -2 and E[0][i['serve_inside']] == -4, f'the evidence of a point: {E[1]}')
p, s, e = world([(20, 60)]); p[30:40] = -1; p[60:66] = 1; e[60] = 1.5; q = pf.evidence(np.arange(240) * .5, p, s, [(20, 60)], end=e)[0]; check((q[i['play_low']], q[i['before']], q[i['after']], q[i['end']], q[i['length']]) == (-1, -2, 1, 1.5, 20), f'the weakest 4 s, the time before, the time after, the end: {q}')
p[60:] = s[60:] = e[60:] = np.nan; q = pf.evidence(np.arange(240) * .5, p, s, [(20, 60)], end=e)[0]; check((q[i['after']], q[i['gap_after']], q[i['end']]) == (0, 0, 0), f'what is not known is even odds, and not a long quiet pause: {q}')
q = pf.evidence(np.arange(240) * .5, *world(W)[:2], W, T=np.r_[np.arange(0, 12.), np.arange(18., 120)]); check(q[0][i['known']] == .6 and q[1][i['known']] == 1, f'the share of a point that has pictures: {q[:, i["known"]]}')
NE = len(pf.EVID); c = dict(base=0.0, w=[1.0] + [0.0] * (NE - 1), mean=[2.0] * NE, sd=[2.0] * NE); check(abs(pf.chance(c, np.array([[2.0] * NE]))[0] - .5) < 1e-9 and pf.chance(c, np.array([[6.0] * NE]))[0] > .87, 'more evidence, more confidence')

# ---- all of it, on a match that is played by dots: a model of one tree (near bodies at the net or not) is enough to see that the parts fit
fl = near; on = lambda t: any(a <= t < a + 15 for a in range(20, 300, 40)); places = lambda t, play=None: [(x + 1.5 * math.sin(1.7 * t + k), y) for k, (x, y) in enumerate([(3, 13), (7.5, 16), (3.5, 7), (7, 7.5)] if (on(t) if play is None else play) else [(3, 13), (7.5, 16), (3.5, 4.4), (7, 4.2)])]
pics = [[float(t), [box(fl, t, *q) for q in places(t)]] for t in range(300)]
pics[150][1] = None; pics[30].append([[1, 2, 3, 4]]); n = pf.names(); leaf = lambda f, th, lo, hi: dict(base=0.0, trees=[[[n.index(f), -1, -1], [th, 0, 0], [1, 0, 0], [1, 0, 0], [2, 0, 0], [0, lo, hi]]])
flat = dict(base=2.0, w=[0.0] * NE, mean=[0.0] * NE, sd=[1.0] * NE); start = leaf('near_front[1.1,2.6]', 4.0, 1, -6); start['trees'] += leaf('near_front[-2.6,-1.1]', 4.0, -6, 1)['trees']
model = dict(names=n, play=leaf('near_front[-1.1,0.05]', 4.0, 3, -3), serve=start, end=leaf('near_front[0.05,1.1]', 4.0, -3, 1), guard=dict(serve=-9.0, play=-9.0), shift=2.0, open=1.0, w_serve=1.0, w_end=1.0, bias=0.0, w_inside=0.0, inside_from=0.0, chance={k: flat for k in ('point', 'whole', 'serve', 'end')})
look = json.loads(json.dumps(dict(size=[1280, 720], focal=553.3, pictures=pics))); r = pf.find(look, court(), None, model); all7 = (20, 60, 100, 140, 180, 220, 260)
right = lambda r, want: len(r['points']) == len(want) and all(abs(p['serve_t'] - a) <= 1 and abs(p['end_t'] - a - 15) <= 1 for p, a in zip(r['points'], want))
check(right(r, all7), f"the points of a match of dots: {[(p['serve_t'], p['end_t']) for p in r['points']]}")
g = pf.find(look, court(), None, dict(model, w_inside=99.0, inside_from=-99.0)); check(g['points'] and all(p['length_s'] <= pf.AGAIN for p in g['points']), f"the price of a serve inside a point comes from the model file: {[p['length_s'] for p in g['points']]}")
check([(p.get('serve_end'), p.get('serve_side')) for p in r['points']] == [('far', 'left')] * 7, f"each point says who serves: one far dot is at the net, the other at the back, at the right of the picture: {[(p.get('serve_end'), p.get('serve_side')) for p in r['points']]}")
check(not any(k['kind'] == 'no_camera' for k in r['not_play']) and r['points'][3]['evidence']['known'] < 1, 'one dark picture is no gap, and the point says that a picture is missing')
check(len(r['reel']) == 7 and all(c['clip'][0] < c['serve_t'] < c['end_t'] < c['clip'][1] for c in r['reel']) and not any('cut_off' in p or 'camera' in p for p in r['points']), 'and a reel list')
def without(lo, hi, L=look): return dict(L, pictures=[[q[0], None if lo <= q[0] <= hi else q[1]] for q in L['pictures']])
g = pf.find(without(148, 154), court(), None, model); check(not any(p['serve_t'] < 151 < p['end_t'] for p in g['points']) and [(k['from_s'], k['to_s']) for k in g['not_play'] if k['kind'] == 'no_camera'] == [(149.5, 152.5)], f"no point over a gap of 7 pictures, and the gap is listed: {g['not_play']}")
q = [p for p in g['points'] if 138 < p['serve_t'] < 150]; check(len(q) == 1 and q[0]['cut_off'] == ['end'] and q[0]['confidence_whole'] == 0 == q[0]['confidence_end'] and q[0]['confidence_serve'] > .8 and not any(138 < c['serve_t'] < 156 for c in g['reel']), f'the rally that the gap cuts says so, and is not in the reel: {q}')
even = pf.find(without(118, 124), court(), None, model); mirror = [k for k in even['not_play'] if k['kind'] == 'no_camera'][0]; check(abs((mirror['from_s'] - 117) - (125 - mirror['to_s'])) <= .5, f'as much is unknown before a gap as after it: {mirror}')
part = lambda lo, hi: dict(look, pictures=[q for q in look['pictures'] if lo <= q[0] <= hi]); g = pf.find(part(0, 268), court(), None, model); q = g['points'][-1]; check(q['serve_t'] > 258 and q['cut_off'] == ['end'] and q['confidence_whole'] == 0 and all(c['serve_t'] < 258 for c in g['reel']), f'a rally that the end of the film cuts: {q}')
g = pf.find(part(26, 299), court(), None, model); q = g['points'][0]; check(q['serve_t'] < 30 and q['cut_off'] == ['start'] and q['confidence_whole'] == 0 == q['confidence_serve'] and q['confidence_end'] > .8, f'and one that its beginning cuts: {q}')
g = pf.find(part(0, 277), court(), None, model); check(max(c['clip'][1] for c in g['reel']) <= 277 and any(258 < c['serve_t'] for c in g['reel']), 'a clip ends with the film'); g = pf.find(without(77, 90), court(), None, model); check(all(c['clip'][1] <= 78 for c in g['reel'] if 58 < c['serve_t'] < 62) and any(58 < c['serve_t'] < 62 for c in g['reel']), 'and does not run into a gap')
half_ = dict(flat, base=0.0); g = pf.find(look, court(), None, dict(model, chance=dict(point=half_, whole=flat, serve=flat, end=half_))); check([g['points'][0][k] for k in ('confidence', 'confidence_whole', 'confidence_serve', 'confidence_end')] == [.5, .88, .88, .5], f"each confidence is its own answer, none is multiplied: {g['points'][0]}")
mix = dict(look, pictures=look['pictures'][100:] + look['pictures'][:100] + look['pictures'][40:44]); check(pf.find(mix, court(), None, model)['points'] == r['points'], 'the order of the pictures does not matter, nor does one that comes twice')
nobody = [[t, [] if 80 <= t < 135 else b] for t, b, *_ in look['pictures']]; blind = json.loads(json.dumps(model)); blind['play']['trees'][0][2] = [0, 0, 0]; g = pf.find(dict(look, pictures=nobody), court(), None, blind); check(any(k['kind'] == 'break' and k['court_empty'] > .8 for k in g['not_play']), f"a break with an empty court says so: {g['not_play']}")
rest = [[t, [box(fl, t, *q) for q in places(t, False)] if 80 <= t < 135 else b] for t, b, *_ in look['pictures']]; g = pf.find(dict(look, pictures=rest), court(), None, model); check(any(k['kind'] == 'break' and k['court_empty'] < .1 for k in g['not_play']), f"a break with four players on the court too: {g['not_play']}")

# ---- a stretch that the court file refuses, while the picture still shows the court
moved = court(no_camera_s=[[130, 205, 'the phone slid']]); g = pf.find(look, moved, None, model); check(right(g, all7) and [p.get('camera') for p in g['points']] == [None] * 3 + ['nearest'] * 2 + [None] * 2 and all(k['kind'] != 'no_camera' for k in g['not_play']), f"its points are found with the nearest camera, and say so: {[(p['serve_t'], p.get('camera')) for p in g['points']]}")
by = np.radians([4.0, -3.0, 0.0]); f = types.SimpleNamespace(size=fl.size, cam=lambda t: fl.turned(cam, by), pixel=fl.pixel)
slid = dict(look, pictures=[[t, [box(f, t, *q) for q in places(t)] if 130 <= t <= 205 else b] for t, b, *_ in look['pictures']]); g = pf.find(dict(slid, turned=[[float(t), *map(float, by)] for t in range(130, 206)]), moved, None, model); check(right(g, all7), 'and with the turn that the picture says')
S_ = [pf.bodies_on_court(fl, fl.turned(cam, by), slid['pictures'][t][1]) for t in (135, 145)]; check(all(min(math.hypot(p[0] - x, (p[1] - y) * .5) for p in q) < .1 for q, t in zip(S_, (135, 145)) for x, y in places(t)), 'the places of the turned phone are those of the court')
g = pf.find(without(130, 205), moved, None, model); check(right(g, (20, 60, 100, 220, 260)) and any(k['kind'] == 'no_camera' and k['from_s'] < 135 and k['to_s'] > 200 for k in g['not_play']), f"a picture that shows no court stays a true gap: {[(p['serve_t'], p['end_t']) for p in g['points']]} {g['not_play']}")

# ---- films that cannot be used: a reason, never a crash
empty_ = lambda n_, step=1.0, b=(): dict(look, pictures=[[i * step, None if b is None else list(b)] for i in range(n_)])
for L, c, word in ((empty_(0), court(), '0 pictures'), (empty_(1), court(), '1 pictures'), (empty_(60, 5.0), court(), '5.0 s apart'), (empty_(100), court(), 'no picture shows a body'), (empty_(100, b=None), court(), 'has no camera'), (look, court(no_camera_s=[[-1e10, 1e10, 'moved']]), 'has no camera')):
    g = pf.find(L, c, None, model); check(word in (g['strange_film'] or '') and g['points'] == [] == g['reel'] and set(g) >= set(r) - {'signs'} and json.dumps(g), f'refused with a reason: {word}: {g["strange_film"]}')
for x in (np.zeros(100, np.float32), np.zeros(5 * pf.SR, np.float32)): g = pf.find(look, court(), x, model); check(g['sound'] == 'none' and right(g, all7), 'a sound of a moment is no sound')
g = pf.find(look, court(), np.zeros(300 * pf.SR, np.float32), model); check(right(g, all7) and json.dumps(g), 'a silent sound does no harm')
check(pf.find(look, court(), None, dict(model, play=leaf('click0[0,1]', -1.0, -3, 3)))['points'] != [], 'no sound counts as the usual sound, not as a missing number')
g = pf.find(look, court(), None, dict(model, guard=dict(serve=50.0))); check(r['strange_film'] is None and g['reel'] == [] and '50.00' in g['strange_film'] and len(g['points']) == len(r['points']), f"a strange film gets the reason and no reel, its points stay: {g['strange_film']}")
check(pf.find(look, court(), None, dict(model, shift=-50.0))['points'] == [], 'the shift of the model file moves the odds of a serve and an end')
keep = pf.warm_up; pf.warm_up = lambda pts: dict(cut=50.0, start_sure=True, why=None); w = pf.find(look, court(), None, model); pf.warm_up = keep; check(w['start_sure'] is True and w['start_why'] is None and pf.find(look, court(), None, model)['start_why'] == 'short_film' and pf.nothing('x')['start_sure'] is False, 'the answer says whether the start of the match is sure')
check(w['points'][0]['serve_t'] > 50 and len(w['warm_up_spans']) == 1 and w['not_play'][0]['kind'] == 'warm_up' and all(c['serve_t'] > 50 for c in w['reel']), 'what was before the match is no point and is not in the reel')
json.dumps(r); try_ = dict(model, names=n[1:])
try: pf.find(look, court(), None, try_); bad = False
except AssertionError: bad = True
check(bad, 'a model made for other measures is refused')

# ---- what tells that the numbers cannot be trusted
change = lambda f: dict(look, pictures=[[t, None if b is None else f(t, b)] for t, b, *_ in look['pictures']])
sg = r['signs']; check(sg['far_seen'] > .9 and sg['near_seen'] > .9 and abs(sg['tall_near'] - 1) < .05 and abs(sg['tall_far'] - 1) < .05 and abs(sg['tall_side']) < .05 and .3 < sg['play_on'] < .5 and sg['sound_lag'] is None, f'a good film of dots: {sg}')
q = [pf.find(look, c, None, model)['signs']['tall_near'] for c in (court(C=(5.0, 0.0, 2.6)), court(pitch=8.0), court(pitch=2.0))]; check(q[0] > 1.12 and q[1] < .95 and q[2] > 1.05, f'a camera that stands too high or is tilted too much makes giants or dwarfs: {q}')
q = pf.find(change(lambda t, b: b[1:]), court(), None, model)['signs']; check(q['far_seen'] == .5 and q['near_seen'] > .9, f'one far player that the detector never finds: {q}')
q = pf.find(change(lambda t, b: b[1:] + [box(fl, t, 5, 19)]), court(), None, model)['signs']; check(q['far_seen'] == .5, f'one who stands still all the time does not take the place of a player: {q}')
hits = rng.normal(0, .01, 300 * pf.SR).astype(np.float32)
for t in np.arange(20.5, 300, .5):
    if on(t): i = int(t * pf.SR); hits[i:i + 320] += rng.normal(0, .3, 320) * np.exp(-np.arange(320) / 60)
g = pf.find(look, court(), hits, model); lag = g['signs']['sound_lag']; check(g['sound'] == 'used' and abs(lag) <= 2, f'hits fall where play is: {lag}')
def behind_net(h, d, **more): f = pf.Floor(vw.phone(h, d), (1280, 720)); g = pf.Floor(vw.phone(h, more.pop('down', d), **more), (1280, 720)); return pf.tape_line(g, [(g.cam(0), [hidden(f, 5 + 4 * math.sin(1.7 * t), y)]) for t, y in enumerate([13, 14, 15.5, 17, 18, 19.5] * 80)])
q = [behind_net(1.3, 0), behind_net(1.3, 0, f=832 * .75), behind_net(1.3, 0, down=1.5), behind_net(1.3, 0, down=-1.5)]; check(abs(q[0] - pf.TAPE) < .06 and all(abs(v - pf.TAPE) > .1 for v in q[1:]), f'the line where the net hides the feet is at the tape, by the right camera only: {q}')
f = pf.Floor(vw.phone(1.4, 0), (1280, 720)); c = f.cam(0); check(pf.tape_line(f, []) is None and pf.tape_line(f, [(c, [box(f, 0, 5 + 4 * math.sin(t), 13)]) for t in range(200)]) is None and pf.tape_line(f, [(c, [hidden(f, 5, 13)])] * 200) is None, 'whole bodies on one line of the floor, or one thing that never moves, are no tape')
late = np.roll(hits, 17 * pf.SR); lim = dict(serve=-9.0, play=-9.0, sound_lag=[-3, 4], sound_fit=.03); q = pf.find(look, court(), late, dict(model, guard=lim)); check('17 s earlier' in q['sound'] or '18 s earlier' in q['sound'] or '16 s earlier' in q['sound'], f"a sound that begins at another time is not used, and the reason says so: {q['sound']} {q['signs']}"); check(q['points'] == pf.find(look, court(), None, dict(model, guard=lim))['points'], 'the pictures alone decide then')
f = pf.Floor(vw.phone(1.4, 0), (1280, 720)); c = f.cam(0); at = lambda t, z: (lambda q: [q[0] - 14, q[1] - 24, q[0] + 14, q[1], .9])(f.pixel(c, [(5 + 4 * math.sin(1.7 * t), pf.NET, z)])[0][0]); check(pf.tape_line(f, [(c, [at(t, .35 + 1.1 * (t % 50) / 50)]) for t in range(300)]) is None and pf.tape_line(f, [(c, [box(f, 0, 5 + 4 * math.sin(1.7 * t), 15, wide=.39)]) for t in range(300)]) is None and abs(pf.tape_line(f, [(c, [at(t, .9)]) for t in range(300)]) - .9) < .03, 'boxes that end at every height give no line, nor do whole bodies as wide as a body is')
check(g['signs']['sound_fit'] < .1, f"how much better the sound would fit elsewhere, not how well it fits: {g['signs']}")
check(pf.find(look, court(), late, dict(model, guard=lim), s0=-17.0)['sound'] == 'used', 'with its right beginning it is used')
sure7 = dict(flat, base=.8); q = [len(pf.find(look, court(), x, dict(model, chance=dict(point=flat, whole=sure7, serve=flat, end=flat)))['reel']) for x in (hits, None)]; check(q == [7, 0], f'without a sound a clip must be surer: {q}')

# ---- the guard on a high phone with a wide lens: the far feet are in view over the tape, and a chair behind the far glass is taken for a body in some pictures
LIM = json.load(open(pf.MODEL))['guard']; free = dict(LIM, play=-9.0, serve=-9.0, fit=dict(LIM['fit'], front_far=[3.0, .7], front_near=[2.6, .8], mid_far=[5.25, .5], mid_near=[5.25, .5], tall_side=[0.0, .11])); high = dict(C=(5.0, 0.0, 2.38), pitch=20.8, f=848.0); hf = pf.Floor(court(**high), (1280, 720)); hc = hf.cam(0)
seat = (lambda q: [q[0] - 9, q[1] - 35, q[0] + 9, q[1], .4])(hf.pixel(hc, [(7.0, pf.NET, 1.29)])[0][0]); rough = np.random.default_rng(5)
crowd = [[float(t), [[v + d for v, d in zip(b, [*rough.normal(0, .5, 4), 0])] for b in [box(hf, t, *q) for q in places(t)] + [hidden(hf, 5 + 4 * math.sin(1.7 * t), 17.5)] * (t % 3 == 0) + [seat] * (t % 4 == 0)]] for t in range(600)]
film9 = dict(size=[1280, 720], focal=565.0, pictures=crowd); g = pf.find(film9, court(**high), None, dict(model, guard=free))
check(g['strange_film'] is None and g['signs']['tape'] is None and len(g['reel']) >= 7 and .95 < g['signs']['tall_far'] < 1.05, f"a right film of a high phone is not refused, whatever stands behind the glass: {g['strange_film']} {g['signs']}")
check(pf.tape_line(hf, [(hc, [seat])] * 400) is None and pf.tape_line(hf, [(hc, b) for _, b in crowd]) is None, 'one thing in one place is no tape, however often it is found')
f = pf.Floor(vw.phone(1.4, 0), (1280, 720)); c = f.cam(0); chair = (lambda q: [q[0] - 9, q[1] - 35, q[0] + 9, q[1], .4])(f.pixel(c, [(7.0, pf.NET, 1.29)])[0][0])
q = pf.tape_line(f, [(c, [[v + d for v, d in zip(b, [*rough.normal(0, .5, 4), 0])] for b in [hidden(f, 5 + 4 * math.sin(1.7 * t), 13 + t % 7)] * (t % 2) + [chair] * (t % 2 == 0)]) for t in range(1200)]); check(q is not None and abs(q - pf.TAPE) < .06, f'and it does not hide the true tape of a low phone: {q}')
for more, why in ((dict(pitch=22.0), 'tilt'), (dict(pitch=19.6), 'tilt'), (dict(f=848 * .9), 'lens'), (dict(f=848 * 1.1), 'lens'), (dict(C=(5.0, 0.0, 2.08)), 'height'), (dict(C=(5.0, 0.0, 2.68)), 'height')):
    g = pf.find(film9, court(**{**high, **more}), None, dict(model, guard=free)); check(g['strange_film'] and 'does not fit' in g['strange_film'] and g['reel'] == [], f"the same film with a wrong {why} in the court file is refused: {more} {g['strange_film']} {g.get('signs')}")
dwarfs = [[float(t), [box(hf, t, x, y, tall=1.45 if y > 10 else 1.75) for x, y in places(t)] + [box(hf, t, 5 + math.sin(t), 2.5)]] for t in range(300)]; g = pf.find(dict(film9, pictures=dwarfs), court(**high), None, dict(model, guard=free)); check(abs(g['signs']['tall_near'] - 1) < .02 and abs(g['signs']['tall_far'] - 1.45 / 1.75) < .02 and 'the far bodies are 0.8' in (g['strange_film'] or ''), f"the far half alone can show it: {g['strange_film']} {g['signs']}")

q = [[[v + d for v, d in zip(b, [*rough.normal(0, 1.0, 4), 0])] for b in [hidden(f, 5 + 4 * math.sin(1.7 * t), 13 + t % 7)] * (t % 3 == 0) + [chair]] for t in range(2100)]; q = pf.tape_line(f, [(c, b) for b in q]); check(q is not None and abs(q - pf.TAPE) < .06, f'nor when its box shakes by a pixel and comes three times as often as the tape: {q}')
thing = lambda x, z, w: (lambda q: [q[0] - w / 2, q[1] - 35, q[0] + w / 2, q[1], .4])(hf.pixel(hc, [(x, pf.NET, z)])[0][0]); some = [thing(5 + 4 * math.sin(1.7 * t), .4 + 1.1 * (t * .618 % 1), 16 + 8 * (t * .37 % 1)) for t in range(260)]; big, medium = [thing(8.0, 1.10, 20)] * 4000, [thing(3.0, 1.35, 18)] * 130
q = [pf.tape_line(hf, [(hc, [b]) for b in k]) for k in (some, some + medium, some + medium + big)]; check(q == [None] * 3, f'a thing that stands still counts as such however large another one is: {q}')
two = [thing(3.0 + .3 * k, 1.27 + .04 * k, 18 + 4 * k) for t in range(150) for k in (0, 1)]; check(pf.tape_line(hf, [(hc, [b]) for b in some + two]) is None, 'nor are two chairs of about the same height, each in a quarter of the boxes')
weak = np.random.default_rng(5); q = [[v + d for v, d in zip(thing(3.0, 1.35, 18), [*weak.normal(0, 1.0, 4), 0])] for _ in range(250)]; check(pf.tape_line(hf, [(hc, [b]) for b in some + q]) is None, 'nor is a chair that is not often found and whose box shakes by a pixel')
low = [hidden(f, 5 + 4 * math.sin(1.7 * t), 13 + t % 7) for t in range(900)]; q = [pf.tape_line(f, [(c, [b]) for b in low[:k]]) for k in range(100, 901, 50)]; check(q[:2] == [None] * 2 and None not in q[-6:] and abs(q[-1] - pf.TAPE) < .06, f'too few boxes: the line is not measured: {q}')
keep = pf.BOXES; pf.BOXES = 100; k = pf.tape_line(f, [(c, [b]) for b in low[:300]]); pf.BOXES = keep; check(k is not None and pf.tape_line(f, [(c, [b]) for b in low[:300]]) is None, f'a hundred boxes would give a line, but they are too few to trust it: {k}')
yard = lambda n, far=1.0, near=1.0, dx=0.0: [[(3.0 + dx + .01 * (t % 5), 13.0, far, False, .9, .3, False), (7.0 + dx, 17.0, far, False, .9, .3, False), (2.5 + dx, 6.0, near, False, .9, .3, False), (7.5 + dx, 3.0, near, False, .9, .3, False)] for t in range(n)]; pt9 = [dict(serve_t=1.5, end_t=1e4)]
q = pf.stance(np.arange(80.), yard(80, 1.1, 1.0, .5), pt9); check(abs(q['tall_far'] - 1.1) < 1e-9 and q['tall_near'] == 1 and abs(q['tall_deep'] - 1.1) < 1e-9 and abs(q['tall_front'] - 1.1) < 1e-9 and (q['front_far'], q['front_near']) == (3, 4) and abs(q['mid_far'] - 5.51) < .01 and q['mid_near'] == 5.5 and q['pairs_far'] == q['pairs_near'] == 80 and q['tall_side'] == 0, f'where the bodies stand and how high they are: {q}')
q = pf.stance(np.arange(80.), [[(p[0], p[1], 1.1 if p[0] < 5 and p[1] > 10 else 1.0, *p[3:]) for p in P] for P in yard(80)], pt9); check(abs(q['tall_side'] - .1) < 1e-9, f'a camera that lies on its side: higher at the left than at the right: {q}')
q = [pf.stance(np.arange(float(n)), [P[:1] + P[2:] for P in yard(n)], pt9)['tall_far'] for n in (49, 50)]; check(q[0] != q[0] and q[1] == 1, f'49 bodies are not measured, and that is said, not written as 1.0: {q}'); q = pf.stance(np.arange(80.), yard(80), [dict(serve_t=61.5, end_t=70.)]); check(q['pairs_far'] == 11 and q['front_far'] != q['front_far'] and q['tall_far'] == 1, 'where they stand counts in play only')
hid = json.loads(json.dumps(dict(film9, pictures=[[float(t), [box(hf, t, *q) for q in places(t) if q[1] < 10 or t < 20]] for t in range(300)]))); g = pf.find(hid, court(**high), None, dict(model, guard=free)); check(g['signs']['tall_far'] is None and g['signs']['front_far'] is None, f"what was not measured is null in the output: {g['signs']}")
check(r['signs']['misfit'] is None and pf.find(film9, court(**high), None, dict(model, guard=free))['signs']['misfit'] < 1.3, 'the output says how far the camera is off in all')

# ---- the pieces, with a read that is made up: each read rounds the times its own way, and has only the pictures from its first second to its last
def read_(times, turn, seen):
    """A `pictures` of these times. turn: the first read says every time half a millisecond too late (1) or too early (-1), the second one the other way."""
    def pictures(film, info, threads=2, wrap=(), a=None, b=None):
        off = .0005 * turn * (-1) ** len(seen); seen.append((tuple(wrap), a, b))
        for i, t in enumerate(times):
            if (a is None or t >= a) and (b is None or t < b): yield t + off, i
    return pictures
keep_piece = pf.PIECE, pf.PIECE_ALL, pf.EDGE, pf.pictures; near_ = dict(seconds=23.0, key_gap=1.0); far_ = dict(near_, key_gap=9.0); pf.PIECE, pf.PIECE_ALL = 5.0, 3.0
times_ = [-.033, 0.5, 1.0, 1.0167, 2.0, 3.0, 4.0, 4.990, 5.005, 6.0, 7.0, 8.0, 9.0, 9.9998, 11.0, 12.0, 13.0, 14.0, 14.9998, 16.0, 17.0, 18.0, 19.0, 20.0, 20.0042, 21.0, 22.0]      # four of them on a border, and three pairs that are close together
for turn_ in (1, -1):
    seen_ = []; pf.pictures = read_(times_, turn_, seen_); got_ = list(pf.in_pieces('x', near_, 1, ('lock',))); check([i for _, i in got_] == list(range(len(times_))) and all(abs(t - times_[i]) < .001 for t, i in got_), f'every picture once, the one before 0 too: {[times_[i] for _, i in got_]}')
    check([q[1:] for q in seen_] == [(None, 6.0), (4.0, 11.0), (9.0, 16.0), (14.0, 21.0), (19.0, None)] and all(q[0] == ('lock',) for q in seen_), f'key pictures: pieces of PIECE, each behind the lock: {seen_}')
    seen_ = []; pf.pictures = read_(times_, turn_, seen_); got_ = list(pf.in_pieces('x', far_, 1, ('lock',), 2.0, 12.0)); check([times_[i] for _, i in got_] == [t for t in times_ if 2 <= t < 12] and [q[1:] for q in seen_] == [(2.0, 6.0), (4.0, 9.0), (7.0, 12.0)], f'all pictures: pieces of PIECE_ALL: {seen_}')
def refused_(info):
    try: list(pf.in_pieces('x', info, 1, ('lock',))); return False
    except AssertionError: return True
pf.PIECE, pf.PIECE_ALL = 5.3, 3.0; ok_ = [refused_(near_), refused_(far_)]; pf.PIECE_ALL = 5.3; ok_ += [refused_(near_), refused_(far_)]; pf.PIECE_ALL, pf.EDGE = 3.0, .5; ok_ += [refused_(near_), refused_(far_)]; pf.PIECE, pf.PIECE_ALL, pf.EDGE, pf.pictures = keep_piece
check(ok_ == [False, False, False, True, False, True] and pf.PIECE_ALL % 1 == pf.EDGE % 1 == 0, f'a read of all pictures goes in whole seconds only, a read of key pictures in any: {ok_}')
# ---- the two questions about the film behind a lock: a stop gives the lock back, and a question that fails is said
with tempfile.TemporaryDirectory() as d:
    def tool_(name, text): open(f'{d}/{name}', 'w').write('#!/bin/sh\n' + text); os.chmod(f'{d}/{name}', 0o755); return f'{d}/{name}'
    def gone_(pid):
        try: os.kill(pid, 0); return False
        except ProcessLookupError: return True
    open(f'{d}/ask.py', 'w').write(f"""import os, signal, sys
sys.path.insert(0, {os.path.dirname(os.path.abspath(pf.__file__))!r})
import point_finder as pf
def end(*_):
    if sys.argv[3] == 'once': signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise SystemExit(143)
real = os.killpg
def killpg(pid, sig):                     # at SIGKILL: is the first of the group still ours (not waited for)? Only then the number of the group cannot be another's
    if sig == signal.SIGKILL:
        try: os.kill(pid, 0); ours = 'ours'
        except ProcessLookupError: ours = 'given away'
        open({d!r} + '/at-kill', 'w').write(ours)
    real(pid, sig)
os.killpg = killpg; signal.signal(signal.SIGTERM, end); pf.GRACE = float(sys.argv[2]); pf.probe('film.mov', [sys.argv[1]])
""")
    kind = tool_('kind.sh', f'mkdir "{d}/kind.lock"\ntrap \'sleep .3; rmdir "{d}/kind.lock"; exit 143\' TERM\nsleep 60 &\necho $! > "{d}/kind.part"; mv "{d}/kind.part" "{d}/kind.pid"\nwait\n')
    deaf = tool_('deaf.sh', f'trap "" TERM\nsleep 60 &\necho $! > "{d}/deaf.part"; mv "{d}/deaf.part" "{d}/deaf.pid"\nwait\n')
    for name, lock, grace, least, most, again in (('kind', kind, 20.0, .3, 15.0, None), ('deaf', deaf, .6, .6, 15.0, None), ('deaf', deaf, 1.5, 1.5, 15.0, signal.SIGTERM), ('deaf', deaf, 1.5, 1.5, 15.0, signal.SIGINT)):
        for f in (f'{d}/{name}.pid', f'{d}/at-kill'):
            with contextlib.suppress(FileNotFoundError): os.remove(f)
        p = subprocess.Popen([sys.executable, f'{d}/ask.py', lock, str(grace), 'again' if again else 'once']); z = time.time()
        while not os.path.exists(f'{d}/{name}.pid') and p.poll() is None and time.time() - z < 60: time.sleep(.02)
        pid = int(open(f'{d}/{name}.pid').read()); held = os.path.exists(f'{d}/kind.lock'); z = time.time(); p.terminate()
        if again: time.sleep(.3); p.send_signal(again)
        code = p.wait(60); z = time.time() - z; end = time.time() + 5
        while not gone_(pid) and time.time() < end: time.sleep(.02)
        ours = os.path.exists(f'{d}/at-kill') and open(f'{d}/at-kill').read()
        check(code == 143 and least <= z < most and gone_(pid) and (name == 'deaf' or held) and not os.path.exists(f'{d}/kind.lock'), f'a stop while a question waits ({name}{", and a second signal in the wait" if again else ""}): the lock is given back, and nothing of it stays: {code} {z:.1f} s, gone {gone_(pid)}')
        check(ours == 'ours', f'SIGKILL goes to the group before anybody waits for its first ({name}): {ours}')
    p = subprocess.Popen(['true']); z = time.time()
    while not pf.ended(p.pid) and time.time() - z < 30: time.sleep(.01)
    check(pf.ended(p.pid) and p.wait() == 0, 'to see that a child has ended does not take its code away'); p = subprocess.Popen(['sleep', '60']); check(not pf.ended(p.pid), 'one that runs has not ended'); p.kill(); p.wait()
    first_ = 'case "$*" in *format=duration*) echo \'{"streams":[{"width":640,"height":360}],"format":{"duration":"9.5"}}\'; exit 0;; esac\necho "no such packet" >&2; exit 3\n'
    keep_bin, pf.ffbin = pf.ffbin, lambda name: f'{d}/{name}'; pass_ = tool_('pass.sh', 'exec "$@"\n')
    def said_(*wrap):
        try: return pf.probe('film.mov', *wrap)
        except Exception as e: return f'{type(e).__name__}: {e}'
    try:
        tool_('ffprobe', first_); two_ = said_([pass_]), said_(); tool_('ffprobe', 'echo "no such film" >&2; exit 4\n'); one_ = said_([pass_]), said_()
    finally: pf.ffbin = keep_bin
    check(two_[0].startswith('RuntimeError: ffprobe failed (the times of the key pictures, exit 3)') and 'no such packet' in two_[0] and two_[1] == dict(w=640, h=360, seconds=9.5, key_gap=99.0, hdr=None), f'the second question: behind a lock its failure is an error that names it, without a lock all is as it was: {two_}')
    check(one_[0].startswith('RuntimeError: ffprobe failed (the size and the length of the film, exit 4)') and 'no such film' in one_[0] and one_[1].startswith('CalledProcessError'), f'the first question: {one_}')

# ---- a file with damaged sound packets: ffmpeg drops them; the rest must stay at its time
said = []; keep_run = pf.subprocess.run; pf.subprocess.run = lambda c, **k: said.append(c) or type('R', (), dict(returncode=0, stdout=np.ones(9 * pf.SR, np.float32).tobytes()))()
try: x9 = pf.sound_of('a.mov', ('lock',))
finally: pf.subprocess.run = keep_run
check(len(x9) == 9 * pf.SR and said[0][0] == 'lock' and 'aresample=async=1:first_pts=0' in said[0], f'the holes and a late start are filled: {said}')
if shutil.which(pf.ffbin('ffmpeg')):
    with tempfile.TemporaryDirectory() as d:
        z = (rng.normal(0, .01, 30 * pf.SR)).astype(np.float32); z[25 * pf.SR:25 * pf.SR + 400] = .8; z.tofile(d + '/x.raw'); raw = ['-f', 'f32le', '-ar', str(pf.SR), '-ac', '1', '-i', d + '/x.raw']
        for af, out in (('anull', 'whole'), (r'aselect=not(between(t\,5\,5.6)+between(t\,12\,12.9))', 'holes'), (r'aselect=gte(t\,2)', 'late')): subprocess.run([pf.ffbin('ffmpeg'), '-v', 'error', '-y', *raw, '-f', 'lavfi', '-i', 'color=s=16x16:r=5:d=30', '-af', 'asetnsamples=160,' + af, '-map', '0:a', '-map', '1:v', '-c:v', 'ffv1', '-c:a', 'pcm_f32le', f'{d}/{out}.mkv'], check=True)
        whole, gap, late2 = (pf.sound_of(f'{d}/{k}.mkv') for k in ('whole', 'holes', 'late'))
    check(np.array_equal(whole, z), 'a file without holes is read as it is, bit for bit')
    check(abs(len(gap) - len(z)) < 400 and abs(int(np.abs(gap).argmax()) - 25 * pf.SR) < 400 and 1.3 < pf.holes(gap).sum() * .01 < 1.7, f'with two holes the hit at 25 s stays at 25 s: {np.abs(gap).argmax() / pf.SR} {len(gap) / pf.SR} {pf.holes(gap).sum()}')
    check(abs(int(np.abs(late2).argmax()) - 25 * pf.SR) < 400, f'and a sound that begins 2 s after the picture stays 2 s late: {np.abs(late2).argmax() / pf.SR}')
    # ---- the read under a lock, in pieces: the same pictures at the same times, and no command that opens the film goes without the lock
    with tempfile.TemporaryDirectory() as d:
        lock = os.path.join(d, 'a lock.sh'); open(lock, 'w').write(f'#!/bin/sh\necho "$1" "$2" >> "{d}/log"\nshift\nexec "$@"\n'); os.chmod(lock, 0o755); wrap_ = pf.shlex.split(f"'{lock}' held"); keep_piece = pf.PIECE, pf.PIECE_ALL; f_ = f'{d}/film.mov'
        same = lambda A, B: len(A) == len(B) > 10 and all(abs(p[0] - q[0]) < 5e-4 and np.array_equal(p[1], q[1]) for p, q in zip(A, B))
        for gop, piece_ in ((20, 5.0), (20, 5.005), (400, 5.0)):      # key pictures twice a second, on the border and beside it; and so few of them that all pictures are read
            subprocess.run([pf.ffbin('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=40000/1001:d=23', '-c:v', 'mpeg4', '-g', str(gop), '-sc_threshold', '1000000000', f_], check=True); pf.PIECE = pf.PIECE_ALL = piece_
            open(f'{d}/log', 'w').close(); info_ = pf.probe(f_, wrap_); asked_ = open(f'{d}/log').read().split('\n')[:-1]; check(len(asked_) == 2 and all('ffprobe' in x for x in asked_) and info_ == pf.probe(f_) and (info_['key_gap'] < 1) == (gop == 20), f'the two questions about the film wait for the lock: {asked_} {info_}')
            whole_ = list(pf.pictures(f_, info_)); got_ = list(pf.in_pieces(f_, info_, 1, wrap_)); n_ = len(open(f'{d}/log').read().split('\n')) - 3
            check(same(got_, whole_) and n_ >= 4 and len(list(pf.in_pieces(f_, info_))) == len(whole_), f'key pictures each {gop}, pieces of {piece_} s: {len(got_)} of {len(whole_)} pictures in {n_} reads')
            part_ = list(pf.in_pieces(f_, info_, 1, wrap_, 3.0, 17.0)); check(same(part_, list(pf.pictures(f_, info_, a=3.0, b=17.0))), f'a part of the film: {len(part_)}')
        keys_ = [0, 200, 203, 400, 600, 800, 998, 1001, 1200, 1400, 1600, 1800, 2000, 2200]; pf.PIECE = 5.0          # two key pictures that are 15 ms apart: inside a piece, and on both sides of a border
        subprocess.run([pf.ffbin('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=200:d=12', '-c:v', 'mpeg4', '-g', '600', '-sc_threshold', '1000000000', '-force_key_frames', 'expr:' + '+'.join(f'eq(n,{k})' for k in keys_), f_], check=True); info_ = pf.probe(f_)
        got_ = list(pf.in_pieces(f_, info_, 1, wrap_)); check(same(got_, list(pf.pictures(f_, info_))) and [round(t * 200) for t, _ in got_] == keys_, f'key pictures that are close together all stay: {[t for t, _ in got_]}')
        open(f'{d}/log', 'w').close(); g_ = pf.in_pieces(f_, dict(info_, key_gap=1.0), 1, wrap_); next(g_); g_.close(); check(len(open(f'{d}/log').read().split('\n')) == 2, 'who stops early starts no other read'); pf.PIECE, pf.PIECE_ALL = keep_piece
    check(pf.PIECE * 92 / 480 < 80, 'at the speed that was measured on a busy Mac a piece of 4K holds the lock for much less than two minutes')
else: print('no ffmpeg here: the checks of real files are left out')
x1 = rng.normal(0, .01, 60 * pf.SR).astype(np.float32); C1, L1 = pf.sound_rows(x1); x2 = x1.copy(); x2[30 * pf.SR:30 * pf.SR + pf.SR // 2] = 0; C2, L2 = pf.sound_rows(x2); check(pf.holes(x2).sum() == 50 and not pf.holes(x1).any() and C2[:, 2980:3070].max() < 8 and abs(L2[:, 2995:3055]).max() < 8 and np.allclose(C2[:, :2900], C1[:, :2900], atol=.01), f'a hole is no click and no quiet minute: {C2[:, 2980:3070].max()} {abs(L2[:, 2995:3055]).max()}')
hum = (.3 * np.sin(2 * np.pi * 120 * np.arange(60 * pf.SR) / pf.SR) + rng.normal(0, .003, 60 * pf.SR)).astype(np.float32); hum[::pf.HOP] = 0; check(not pf.holes(hum).any(), 'one sample that is zero is no hole')
hum = (.3 * np.sin(2 * np.pi * 120 * np.arange(60 * pf.SR) / pf.SR) + rng.normal(0, .003, 60 * pf.SR)).astype(np.float32); k = 30 * pf.SR + pf.SR // 480; hum[k:k + pf.SR // 2] = 0; C2 = pf.sound_rows(hum)[0][:, 2985:3065].max(); check(C2 < 6, f'a hole that cuts a loud hum in the middle of a block does not ring at its edges: {C2}')
C2, L2 = pf.sound_rows(np.zeros(9 * pf.SR, np.float32)); check(np.isfinite(C2).all() and C2.max() < 1, 'a sound that is all silence is no crash')
cuts = [int(s * pf.SR) for s in np.arange(24, 60, 3)]; filled = hits.copy(); mask = np.ones(len(hits), bool)
for a in cuts: filled[a:a + pf.SR // 2] = 0; mask[a:a + pf.SR // 2] = False
lim = dict(serve=-9.0, play=-9.0, sound_lag=[-3, 4], sound_fit=.03); q = [pf.find(look, court(), k, dict(model, guard=lim)) for k in (hits[mask], filled)]
check('not used' in q[0]['sound'] and 'sound_holes_s' not in q[0] and q[1]['sound'] == 'used' and abs(q[1]['sound_holes_s'] - 6) < .2, f"a joined sound runs early and is refused; the filled one is used, and the file says how much is missing: {[(k['sound'], k.get('sound_holes_s'), k['signs']['sound_lag']) for k in q]}")

q = pf.find(look, court(), np.zeros(300 * pf.SR, np.float32), dict(model, guard=lim)); n9 = pf.find(look, court(), None, dict(model, guard=lim)); check('silent' in q['sound'] and q['points'] == n9['points'] and q['signs']['sound_lag'] is None and 'sound_holes_s' not in q, f"a silent sound track is no sound: {q['sound']}")
sure7 = dict(flat, base=.8); m9 = dict(model, chance=dict(point=flat, whole=sure7, serve=flat, end=flat)); check(pf.find(look, court(), np.zeros(300 * pf.SR, np.float32), m9)['reel'] == [], 'and a clip must then be as sure as without one')
q = pf.find(look, court(), hits[:200 * pf.SR], m9); check(q['sound'] == 'used' and 'sound_holes_s' not in q and q['sound_from_to_s'] == [0.0, 200.0] and [p.get('sound') for p in q['points']] == [None] * 5 + ['none'] * 2 and sorted(k['serve_t'] < 200 for k in q['reel']) == [True] * 5, f"a sound that ends before the film has no holes: it ends there, and the rallies after it have none: {q.get('sound_from_to_s')} {[p.get('sound') for p in q['points']]}")
z9 = hits.copy(); z9[:90 * pf.SR] = 0; q = [pf.find(look, court(), z9, m9), pf.find(look, court(), hits[90 * pf.SR:], m9, s0=90.0)]; check(all(k['sound_from_to_s'] == [90.0, 300.0] and 'sound_holes_s' not in k and [p.get('sound') for p in k['points']] == ['none'] * 2 + [None] * 5 for k in q), f"a sound that starts late, filled with silence or not: {[k.get('sound_from_to_s') for k in q]}"); check([p['evidence'] for p in q[0]['points']] == [p['evidence'] for p in q[1]['points']], 'the time before its start is not known, it is not quiet')
long9 = pf.find(look, court(), np.r_[hits[:200 * pf.SR], np.zeros(100 * pf.SR, np.float32)], m9); check(long9['points'] == pf.find(look, court(), hits[:200 * pf.SR], m9)['points'] and json.loads(json.dumps(long9))['sound_from_to_s'] == [0.0, 200.0] and type(long9['sound_from_to_s'][0]) is float, 'nor is the time after its end')
def told(x, s0=0.0):      # the measures that the trees get
    got = []; m0 = pf.moments; pf.moments = lambda *a: got.append(m0(*a)) or got[-1]
    try: pf.find(look, court(), x, m9, s0=s0)
    finally: pf.moments = m0
    return got[0][1]
q = told(hits[90 * pf.SR:200 * pf.SR], 90.0); k = told(np.r_[np.zeros(90 * pf.SR, np.float32), hits[90 * pf.SR:200 * pf.SR], np.zeros(100 * pf.SR, np.float32)]); check(q.shape == k.shape and np.array_equal(q, k, equal_nan=True) and np.isnan(q).any() and not np.array_equal(q, told(hits), equal_nan=True), 'a file filled up with silence before and after its sound gives the trees the same as one that is not')
z9[150 * pf.SR:152 * pf.SR] = 0; q = pf.find(look, court(), z9, m9); check(q['sound_holes_s'] == 2.0 and q['sound_from_to_s'] == [90.0, 300.0], f"only what is missing between its first and its last sound is a hole: {q.get('sound_holes_s')}")

# ---- a first serve that did not count
TT = np.arange(0, 60, 1.0); still = {True: np.tile([[3., 13.], [7., 16.]], (60, 1, 1)), False: np.tile([[2.5, 5.], [8., 2.5]], (60, 1, 1))}; changed4 = {k: v.copy() for k, v in still.items()}; changed4[False][20:] = [[6., 5.], [8., 2.5]]; tt = np.arange(0, 60, pf.STEP)
check(pf.same_places(TT, still, 10, 18) and not pf.same_places(TT, changed4, 10, 25) and pf.same_places(TT, changed4, 22, 30), 'the four stand where they stood, or the server has changed sides')
swap = {k: v.copy() for k, v in still.items()}; swap[False][20:] = swap[False][20:, ::-1]; check(pf.same_places(TT, swap, 10, 25), 'who is who does not matter'); blind = {k: v.copy() for k, v in still.items()}; blind[True][:] = np.nan; check(not pf.same_places(TT, blind, 10, 18), 'two that are known are too few to say so'); blind = {k: v.copy() for k, v in still.items()}; blind[True][:, 1] = np.nan; check(pf.same_places(TT, blind, 10, 18), 'three are enough')
jobs = lambda *halves: {k: np.where((np.arange(60)[:, None, None] >= 20) & (k in halves) & (np.arange(2) == 1), v[:, ::-1], v) for k, v in still.items()}      # after 20 s the one who was in front is at the back, at the same two places
check(not pf.same_places(TT, jobs(True, False), 10, 25) and pf.same_places(TT, jobs(True), 10, 25) and pf.same_places(TT, jobs(True, False), 22, 30), 'a new point: the server and the partner have changed sides, and so have the receivers, but the same places are filled; the rough depth of one half alone does not say so')
level = {k: np.stack([v[:, :, 0], np.full((60, 2), 13. if k else 7.)], 2) for k, v in still.items()}; check(not pf.same_places(TT, level, 10, 18), 'nobody can say who serves when all stand equally deep')
lost = {k: v.copy() for k, v in still.items()}; q = (TT > 16) & (TT < 20); check(pf.same_places(TT[~q], {k: v[~q] for k, v in still.items()}, 10, 18.4), 'a missing picture at the serve: the nearest one is asked')
fs = lambda seg, at=still: pf.second_serves(tt, seg, TT, at)
check(fs([(20, 26), (36, 70)]) == ([(36, 70)], {0: 10.0}) and fs([(4, 15), (20, 26), (36, 70)], changed4)[1] == {1: 10.0}, f'a fault and the point after its second serve are one point: {fs([(20, 26), (36, 70)])}')
check(fs([(20, 26), (50, 70)], changed4) == ([(20, 26), (50, 70)], {}) and fs([(20, 26), (43, 70)]) == ([(20, 26), (43, 70)], {}) and fs([(20, 31), (38, 70)]) == ([(20, 31), (38, 70)], {}), 'not when somebody changed sides, the next serve comes late, or the first was a rally')
check(fs([(14, 18), (24, 28), (36, 70)]) == ([(36, 70)], {0: 7.0}) and fs([(20, 26)]) == ([(20, 26)], {}) and fs([]) == ([], {}) and fs([(20, 30), (42, 70)]) == ([(42, 70)], {0: 10.0}), 'two faults in a row; a last short point stays')
check(fs([(6, 10), (22, 26), (38, 70)]) == ([(6, 10), (38, 70)], {1: 11.0}) and fs([(4, 8), (18, 22), (32, 36), (46, 70)]) == ([(18, 22), (46, 70)], {0: 2.0, 1: 16.0}), f'all faults lie within 11 s of the serve that counts: no chain from fault to fault: {fs([(6, 10), (22, 26), (38, 70)])}')
check(fs([(34, 40), (52, 70)], changed4) == ([(34, 40), (52, 70)], {}), 'a real short point, and the next one soon after it: the server has changed sides, so both stay')
knock = lambda t: on(t) or any(a - 8 <= t < a - 5 for a in (60, 140)); pics2 = [[float(t), [box(fl, t, px + .6 * math.sin(1.7 * t + k), py) for k, (px, py) in enumerate([(3, 13), (7.5, 16), (3.5, 7), (7, 7.5)] if knock(t) else [(3, 13), (7.5, 16), (3.5, 4.4), (7, 4.2)])]] for t in range(300)]
g = pf.find(json.loads(json.dumps(dict(size=[1280, 720], focal=553.3, pictures=pics2))), court(), None, model); q = {p['serve_t']: p.get('first_serve_t') for p in g['points']}; c = {k['serve_t']: k for k in g['reel']}
check(right(g, all7) and [k for k, v in q.items() if v] == [p['serve_t'] for p in g['points']][1:4:2] and all(abs(v - k + 8) <= 1.5 for k, v in q.items() if v), f'all of it: seven points, two with a first serve: {q}')
check(all(abs(c[k]['clip'][0] - (k - pf.LEAD)) < .01 and c[k]['first_serve_t'] == v for k, v in q.items() if v) and all('first_serve_t' not in c[k] for k, v in q.items() if not v), f'the clip starts at the serve that started play: {c}')
check(len({p['evidence']['gap_before'] for p in g['points'][1:]}) == 1, f"and the fault does not make the point look worse: {[p['evidence']['gap_before'] for p in g['points']]}")
k = pf.segments; joined = []
def as_one(*a, **o):      # the decoder takes the fault and its point for one
    out = []
    for i, j in k(*a, **o):
        if out and (out[-1][1] - out[-1][0]) * pf.STEP <= pf.FAULT and (i - out[-1][0]) * pf.STEP <= pf.SECOND: out[-1] = (out[-1][0], j); joined.append(out[-1])
        else: out.append((i, j))
    return out
pf.segments = as_one
try: g1 = pf.find(json.loads(json.dumps(dict(size=[1280, 720], focal=553.3, pictures=pics2))), court(), None, model)
finally: pf.segments = k
check(len(joined) == 4 and joined[:2] == joined[2:] and [p.get('first_serve_t') for p in g1['points']] == [p.get('first_serve_t') for p in g['points']] and all(abs(p['serve_t'] - o['serve_t']) <= 3 for p, o in zip(g1['points'], g['points'])), f"and so it is when the fault and the point were found as one: {[(p['serve_t'], p.get('first_serve_t')) for p in g1['points']]} {[(p['serve_t'], p.get('first_serve_t')) for p in g['points']]}")

p, s, e = np.full(120, -2.0), np.full(120, -6.0), np.full(120, -2.0); p[20:26] = 1; p[30:90] = 2; s[20] = 3; s[33:36] = 0, 1.5, 0; e[90] = 2; h = pf.EVID.index('serve_inside'); ev = lambda at, p=p, s=s: pf.evidence(tt, p, s, [(20, 90)], end=e, at=at)[0][h]
check(ev(None) == 1.5 and ev((TT, still)) == -5 and ev((TT, changed4)) == -5 and ev((TT, {k: np.where(np.arange(60)[:, None, None] >= 15, v + 3, v) for k, v in still.items()})) == 1.5, 'the second serve of the same point is no sign of two points in one, unless somebody has moved')
p2 = np.where((np.arange(120) > 25) & (np.arange(120) < 30), 1.0, p); s2 = s.copy(); s2[33:36] = -6; s2[70] = 1.5; s3 = s.copy(); s3[33:36] = -6; s3[56] = 1.5; check(ev((TT, still), p=p2) == 1.5 and ev((TT, still), s=s2) == 1.5 and ev((TT, still), s=s3) == 1.5, 'a serve in play that never dips counts, and so does one that comes too late to be a second serve'); check(s[34] == 1.5, 'the odds themselves stay')

ls = lambda at=still, p=p, s=s, seg=((20, 90),), first={}: pf.late_starts(tt, list(seg), first, p, s, TT, at)
s4 = np.full(120, -6.0); s4[20] = 3; s4[33:36] = -1, 0, -1; check(ls(s=s4) == ([(34, 90)], {0: 10.0}) and [ls(who, p=np.roll(p, 8), s=np.roll(s4, 8), seg=((28, 98),)) for who in (still, jobs(True, False))] == [([(42, 98)], {0: 14.0}), ([(28, 98)], {})], f'a found point that starts at a fault is cut at the second serve, when all stand where they stood: {ls(s=s4)}')
check(ls(p=p2, s=s4)[1] == {} and ls(s=np.where(s4 == 0, -.6, s4))[1] == {} and ls(s=np.where(np.arange(120) == 27, 1., np.where(s4 == 0, -6, s4)))[1] == {} and ls(s=np.where(np.arange(120) == 43, 1., np.where(s4 == 0, -6, s4)))[1] == {} and ls(s=s4, first={0: 5.0}) == ([(20, 90)], {0: 5.0}), 'not when play went on, no serve is likely, it comes at once or late, or the fault is known already')
check(ls(s=s4, seg=((2, 10), (20, 90), (100, 110))) == ([(2, 10), (34, 90), (100, 110)], {1: 10.0}), 'the points beside it stay'); check(pf.late_starts(tt, [(20, 90)], {}, p, s4, TT, still, [(14., 15.)])[1] == {} and pf.late_starts(tt, [(20, 90)], {}, p, s4, TT, still, [(30., 31.)])[1] == {0: 10.0}, 'nor is a rally cut where the file is damaged')

# ---- a damaged place in the file
TD = np.r_[np.arange(0, 30.), np.arange(31., 60)]; xd = rng.normal(0, .01, 60 * pf.SR).astype(np.float32); xd[40 * pf.SR:40 * pf.SR + pf.SR // 2] = 0; xd[50 * pf.SR:50 * pf.SR + pf.SR // 10] = 0
check(pf.damaged(TD, 1.0, xd) == [(29.0, 31.0), (40.0, 40.5)] and pf.damaged(TD, 1.0, xd, s0=5.0)[1] == (45.0, 45.5) and pf.damaged(np.r_[np.arange(0, 30.), np.arange(40., 60)], 1.0, None) == [], f'a missing picture and a hole in the sound; a tenth of a second is none, and a gap of 10 s is no camera: {pf.damaged(TD, 1.0, xd)}')
md = lambda broken, s=-3.0, seg=((20, 44), (50, 90)): pf.mend(tt, list(seg), np.where(np.arange(120) == seg[-1][0], s, -5.0), broken)
check(md([(22.4, 24.4)]) == [(20, 90)] and md([(22.4, 24.4)], s=1.4) == [(20, 90)] and md([(22.4, 24.4)], s=1.6) == [(20, 44), (50, 90)] and md([]) == [(20, 44), (50, 90)] and md([(15., 17.)]) == [(20, 44), (50, 90)] and md([(27., 28.)]) == [(20, 44), (50, 90)], 'a rally that is cut in two at a damaged place is one, unless a clear serve opens the second part or the place lies elsewhere')
check(md([(24., 25.)], seg=((20, 44), (57, 90))) == [(20, 44), (57, 90)] and md([(24., 25.)], seg=((2, 10), (20, 44), (50, 90))) == [(2, 10), (20, 90)] and len(pf.mend(np.arange(240) * .5, [(0, 100), (104, 200)], np.full(240, -5.), [(51., 52.)])) == 2, 'not over a pause that a new point could need, nor into a point that is longer than any')
torn = dict(look, pictures=[[t, b if not 65.4 < t < 68.6 else [box(fl, t, *q) for q in places(t, False)]] for t, b, *_ in look['pictures'] if t != 67.0]); keep = pf.mend; two = []; low9 = json.loads(json.dumps(model)); low9['serve']['trees'] = [leaf('near_front[1.1,2.6]', 4.0, -1, -6)['trees'][0]]
for f9 in (keep, lambda t, seg, serve, broken: seg):
    pf.mend = f9
    try: two.append([(p['serve_t'], p['end_t']) for p in pf.find(torn, court(), None, low9)['points'] if 55 < p['serve_t'] < 80])
    finally: pf.mend = keep
check(len(two[0]) == 1 and len(two[1]) == 2 and two[0][0] == (two[1][0][0], two[1][1][1]), f'and the tool does so: the rally of 15 s with a picture lost in it stays one: {two}')

seen9 = []; keep = pf.evidence; pf.evidence = lambda *a, **k: (seen9.append(k.get('at', a[6] if len(a) > 6 else None)), keep(*a, **k))[1]; pf.find(look, court(), None, model); pf.evidence = keep; check(seen9[0] is not None and set(seen9[0][1]) == {True, False}, 'the tool asks where the four stood when it weighs a serve inside a point')

# ---- the mean over the shaken copies: a box that lies a pixel higher or lower must not cut a rally
q = np.array(pf.moves(48)); check(q.shape == (48, 4) and np.array_equal(q[::2], -q[1::2]) and (abs(q.std(0) - 1) < .08).all() and abs(np.corrcoef(q.T) - np.eye(4)).max() < .25 and len({tuple(v) for v in q}) == 48, f'a move for each copy, each with its opposite, about 1 wide, and the four edges each by their own: {q.std(0)}')
check(pf.moves(48)[:4] == [[-0.367, -0.726, -1.133, -1.767], [0.367, 0.726, 1.133, 1.767], [-0.795, 1.849, 0.698, 0.195], [0.795, -1.849, -0.698, -0.195]] and pf.moves(4) == pf.moves(48)[:4], f'the table is the same on each machine: {pf.moves(48)[:4]}')
thin = box(fl, 0, 3, 15); mid9 = (thin[0] + thin[2]) / 2; q = pf.bodies_in(fl, cam, np.array([[mid9, thin[1], mid9, thin[3], .9], [mid9 + 2, thin[1], mid9 - 2, thin[3], .9], [mid9 - .5, thin[1], mid9 + .5, thin[3], .9]])); check(np.array_equal(q[0], q[2]) and np.array_equal(q[1], q[2]) and q[0, 5] > 0, f'a box that a move leaves without a width, or turns over, counts as one pixel wide: {q}')
thin = hidden(fl, 5, 14); mid9 = (thin[0] + thin[2]) / 2; q = pf.bodies_in(fl, cam, np.array([[mid9 + 2, thin[1], mid9 - 2, thin[3], .9], [mid9 - .5, thin[1], mid9 + .5, thin[3], .9]])); check(np.array_equal(q[0], q[1], equal_nan=True), f'and so at the tape: {q}')
B9 = [box(fl, 0, 3, 15), hidden(fl, 5, 14), box(fl, 0, 13.5, 15), box(fl, 0, 6, 5, score=.35), [600, 690, 640, 720, .9]]; q = pf.bodies_in(fl, cam, np.array(B9)); check(q.shape == (5, 7) and np.isnan(q[:, 0]).tolist() == [False, False, True, True, False] and [tuple(v[:3]) for v in q[~np.isnan(q[:, 0])].tolist()] == [tuple(v[:3]) for v in pf.bodies_on_court(fl, cam, B9)], f'a row for each box, empty where no body of this court is: {q}')
s9 = [(t, near.cam(0) if t % 7 else None, None if t % 11 == 5 else [] if t % 13 == 4 else [box(near, 0, 3, 3 + .2 * (t % 9)), box(near, 0, 7, 4), box(near, 0, 3, 15), box(near, 0, 7, 16)]) for t in range(60)]
def rows9(shown): return pf.moments(*pf.measure([(t, None if c is None or B is None else pf.bodies_on_court(near, c, B)) for t, c, B in shown]), None, 0, 60)[1]
taught9 = pf.load(pf.MODEL); one9 = lambda X: np.stack([pf.trees_answer(taught9[m], X) for m in ('play', 'serve', 'end')]); X9 = rows9(s9); keep = pf.SHAKE, pf.SHAKES
try: pf.SHAKE, pf.SHAKES = 0.0, 2; still9 = pf.steady(near, s9, X9, 0, 60, taught9); pf.SHAKE = 4.0; two9_ = pf.steady(near, s9, X9, 0, 60, taught9); hand9 = np.mean([one9(rows9([(t, c, [[*(np.array(b[:4]) + 4.0 * np.array(pf.moves(2)[k])), b[4]] for b in B] if B else B) for t, c, B in s9])) for k in range(2)], 0)
finally: pf.SHAKE, pf.SHAKES = keep
check(np.allclose(still9, one9(X9)) and np.allclose(two9_, hand9) and not np.allclose(two9_, still9), 'the mean of the answers for each copy, with one move for all boxes of all its pictures; copies that do not move give the answers of the boxes themselves')
got9 = []; keep = pf.measure; pf.measure = lambda seen, *a: (got9.append(keep(seen, *a)), got9[-1])[1]; stand9 = [(t, near.cam(0), [box(near, 0, 3, 3), box(near, 0, 7, 4), box(near, 0, 3, 15), box(near, 0, 7, 16)]) for t in range(20)]; X9 = rows9(stand9)
try: got9.clear(); pf.steady(near, stand9, X9[:40], 0, 20, taught9)
finally: pf.measure = keep
v9 = [pf.MEAS.index(k) for k in pf.MEAS if k.startswith('v_')]; check(len(got9) == pf.SHAKES and v9 and all(np.nanmax(np.abs(M[:, v9])) < 1e-6 for _, M in got9), 'who stands still in the film stands still in each copy: a move of its own for each picture would be a speed')
loud9 = X9.copy(); loud9[:, -36:] = 7.0; seen9 = []; keep = pf.trees_answer; pf.trees_answer = lambda m, X: (seen9.append(X[:, -36:].copy()), keep(m, X))[1]
try: pf.steady(near, s9[:20], loud9[:40], 0, 20, taught9)
finally: pf.trees_answer = keep
check(len(seen9) == 3 * pf.SHAKES and all((q == 7.0).all() for q in seen9), 'the sound does not hang on the boxes: each copy has it as it is')

# ---- the mean proves no play: it is held against the boxes as they are
h9 = pf.held; check(h9([(10, 40)], [(0, 10), (12, 40)]) == [(10, 40)] and h9([(10, 40)], [(10, 38), (40, 60)]) == [(10, 40)], 'a part that only touches the point is not play of it: the start and the end stay')
check(h9([(10, 40)], [(14, 36)]) == [(10, 40)] and h9([(10, 40)], [(15, 40)]) == [(15, 40)] and h9([(10, 40)], [(10, 35)]) == [(10, 35)] and h9([(14, 36)], [(5, 60)]) == [(14, 36)], 'a start or an end moves by 2 s at most into what the boxes as they are call no play; the mean may take away more')
check(h9([(10, 60)], [(10, 25), (31, 60)]) == [(10, 25), (31, 60)] and h9([(12, 58)], [(10, 25), (31, 40), (46, 62)]) == [(12, 25), (31, 40), (46, 58)], 'a pause of the boxes as they are stays a pause: only the ball can close it')
check(h9([(10, 25), (31, 60)], [(10, 60)]) == [(10, 25), (31, 60)] and h9([(10, 20), (40, 60)], [(70, 90)]) == [(10, 20), (40, 60)] and h9([], [(1, 9)]) == [], 'what the mean cuts stays cut, and a point that only the mean has stays')
check(h9([(23, 60)], [(10, 25), (31, 60)]) == [(31, 60)] and h9([(22, 60)], [(10, 25), (31, 60)]) == [(22, 25), (31, 60)] and h9([(10, 33)], [(10, 25), (31, 60)]) == [(10, 25)], 'a part of less than 1.5 s that is left goes')
keep = pf.steady, pf.held; got9 = []; pf.held = lambda seg, still: (got9.append((seg, still)), keep[1](seg, still))[1]
def longer9(*a): v = keep[0](*a); v[0] += 4.0; return v      # a mean that says more play than the boxes
try: pf.steady = longer9; q = pf.find(look, court(), None, model); pf.held = lambda seg, still: seg; free9 = pf.find(look, court(), None, model)
finally: pf.steady, pf.held = keep
check(len(got9) == 1 and got9[0][0] != got9[0][1] and len(got9[0][1]) == 7, f'the tool gives both lists, the mean first: {got9}'); check(len(free9['points']) < 7 == len(q['points']) and all(any(p['serve_t'] - o['serve_t'] > -2.5 and p['end_t'] - o['end_t'] < 2.5 for o in r['points']) for p in q['points']), f'and a mean that says play everywhere joins no two rallies and makes none longer by 2.5 s: {[(p["serve_t"], p["end_t"]) for p in q["points"]]}')

# ---- the ball in a pause (--ball)
def with_ball(ball=None, change={}, m=model, **more):
    """The tool on the made-up match; the point at 100 s begins where nobody is seen to serve, and the one at 60 s runs until 95 s."""
    keep = pf.warm_up, pf.not_play
    def given(P):
        for p in P:
            p.pop('serve_end', None); p.pop('serve_side', None); p['confidence_serve'] = .7; p['evidence']['serve'] = 0.0
            if p['serve_t'] == all9[1]: p['end_t'] = all9[2] - 4.0
        return dict(keep[0](P), **change)
    pf.warm_up = given
    try: return pf.find(json.loads(json.dumps(look)), court(), None, m, **(dict(ball=ball, **more) if ball else {}))
    finally: pf.warm_up = keep[0]
less9 = lambda q: {k: v for k, v in q.items() if k != 'ball'}
all9 = [p['serve_t'] for p in r['points']]; asked = []; alone = with_ball(); no = with_ball(lambda a, b: asked.append((a, b)) or (False, '')); g = with_ball(lambda a, b: (True, ''))
check(asked == [(all9[2] - 4.0, all9[2])] and less9(no) == alone and 'ball' not in alone and len(alone['points']) == 7, f'the ball is asked about the one pause of 3 to 8 s, and when it says no the answer is the same: {asked}')
check([p['serve_t'] for p in g['points']] == all9[:2] + all9[3:] and g['points'][1]['joined_s'] == [[all9[2] - 4.0, all9[2]]] and [p for p in g['points'] if 'joined_s' not in p] == [p for q, p in enumerate(alone['points']) if q not in (1, 2)], 'it was in play: one rally, and all other points stay')
check({k for k in alone if g[k] != alone[k]} == {'points', 'reel'} and [(c['serve_t'], c['end_t']) for c in g['reel'] if c not in alone['reel']] == [(all9[1], g['points'][1]['end_t'])], f"and only the points and the reel differ: {[k for k in alone if g[k] != alone[k]]}")
pause9 = dict(from_s=all9[2] - 4.0, to_s=all9[2]); check(g['ball'] == dict(done=True, limit=None, asked=[dict(pause9, joined=True, why='')], over_limit=[]) and no['ball']['asked'] == [dict(pause9, joined=False, why='')], f"the answer says what was asked and what was joined: {g['ball']}")
asked.clear(); q = with_ball(lambda a, b: asked.append((a, b)) or (True, ''), limit=0); check(not asked and less9(q) == alone and q['ball'] == dict(done=True, limit=0, asked=[], over_limit=[dict(pause9, why='not asked: over the limit')]), f"over the limit nobody asks, the points stay, and the answer names the pause: {q['ball']}")
order = []; q = with_ball(lambda a, b: order.append('ball') or (True, ''), limit=3, early=lambda e: order.append(json.loads(json.dumps(e)))); check(len(order) == 2 and order[1] == 'ball' and less9(order[0]) == json.loads(json.dumps(alone)) and order[0]['ball'] == dict(done=False, limit=3, asked=[], over_limit=[]) and q == dict(g, ball=dict(g['ball'], limit=3)), 'the answer without joins is told before the first read of the ball, and it is the answer of a run without the ball')
many9 = lambda P, ball, most, limit, early, dropped: (early(P[1:], dict(limit=limit, asked=['one'], over_limit=[])), (P[2:], dict(limit=limit, asked=['one', 'two'], over_limit=[])))[1]; keep = pf.one_rally; pf.one_rally = many9; early9 = []
try: q = with_ball(lambda a, b: 0, limit=3, early=early9.append); check([(len(e['points']), e['ball']) for e in [*early9, q]] == [(7, dict(done=False, limit=3, asked=[], over_limit=[])), (6, dict(done=False, limit=3, asked=['one'], over_limit=[])), (5, dict(done=True, limit=3, asked=['one', 'two'], over_limit=[]))] and set(early9[1]) == set(q), f"after each pause the whole answer with the joins so far is told: {[e['ball'] for e in early9]}")
finally: pf.one_rally = keep
asked.clear(); hear = lambda a, b: asked.append((a, b)) or (True, ''); q = with_ball(hear, m=dict(model, guard=dict(play=99.0))); check(q['strange_film'] and not asked and len(q['points']) == 7 and q['ball'] == dict(done=True, limit=None, asked=[], over_limit=[]), 'in a film that cannot be trusted nobody asks')
q = with_ball(hear, dict(cut=all9[2] - 1)); check(not asked and len(q['points']) == 5, 'nor in the warm-up: a rally of the match does not begin in it')
keep = pf.wrong_sound; first9 = []; pf.wrong_sound = lambda *a: None if first9 else first9.append(1) or 'another film'
early9 = []
try: q = with_ball(hear, limit=5, early=early9.append); check([e['sound'] for e in early9] == ['another film'] and early9[0]['signs'] == q['signs'] and not early9[0]['ball']['done'] and q['ball']['limit'] == 5 and len(asked) == 1 and q['sound'] == 'another film' and len(q['points']) == 6, f'when the sound is not used, the pictures alone ask, and once: {asked}')
finally: pf.wrong_sound = keep

# a part that is taken for a first serve that did not count goes to the ball too, as a point with its evidence
keep = pf.second_serves, pf.one_rally; got9 = []
def drop9(t, seg, *at): S, F = keep[0](t, seg, *at); return [q for q in S if q is not S[2]], {2: float(t[S[2][0]])}
pf.second_serves = drop9; pf.one_rally = lambda P, ball, most, limit, early, dropped: (got9.append((P, dropped)), (P, dict(limit=limit, asked=[], over_limit=[])))[1]
try:
    q = with_ball(lambda a, b: 0); with_ball(lambda a, b: 0, dict(cut=all9[2] + 1)); k = with_ball(); P, hid9 = got9[0]
    check([p['serve_t'] for p in hid9] == [all9[2]] and set(hid9[0]) >= {'end_t', 'length_s', 'sure_s', 'confidence', 'confidence_serve', 'confidence_whole', 'evidence'} and hid9[0]['end_t'] == r['points'][2]['end_t'] and hid9[0]['evidence'] == r['points'][2]['evidence'] != r['points'][0]['evidence'] and [p['serve_t'] for p in P] == all9[:2] + all9[3:] and P[2]['first_serve_t'] == all9[2], f'the part that was hidden, as it was found: {hid9}')
    check(got9[1][1] == [] and k['points'] == q['points'] and len(got9) == 2, 'none of the warm-up; and without the ball the list is the same')
finally: pf.second_serves, pf.one_rally = keep
keep = pf.steady; seen9 = []; pf.steady = lambda *a: (seen9.append(a), keep(*a))[1]
try: q = pf.find(look, court(), None, model)
finally: pf.steady = keep
check(len(seen9) == 1 and [t for t, _, _ in seen9[0][1]] == sorted(p[0] for p in look['pictures']) and q['points'] == r['points'], 'the odds of the tool are the steady ones, from every picture')
pf.steady = lambda *a: keep(*a) - 9.0
try: check(pf.find(look, court(), None, model)['points'] == [], 'and they are the odds that make the points')
finally: pf.steady = keep

# ---- the end that needs no benefit of the doubt
p, s, e = np.full(100, -2.0), np.full(100, -4.0), np.full(100, -2.0); p[20:50] = 2; p[50:64] = -.4; e[50] = 1; e[64] = 1.2; check(pf.sure_ends(p, e, [(20, 64)]) == [50] and pf.sure_ends(p, e, [(20, 50)]) == [50], 'after a clear end, play that is less likely than not is not sure')
check(pf.sure_ends(p, e, [(20, 64)], w_end=30.0) == [64] and pf.sure_ends(-abs(p), e * 0, [(20, 64)]) == [26] and pf.sure_ends(p, e, [(96, 100)]) == [100], f'the end odds count as in the points; at least 3 s; the last moment of a film: {pf.sure_ends(-abs(p), e * 0, [(20, 64)])}'); e[:] = np.nan; check(pf.sure_ends(p, e, [(20, 64)]) == [50], 'odds of an end that are not known say nothing')
check(all(0 < p['sure_s'] <= p['length_s'] for p in r['points']), 'every point says it')

bad = dict(model, guard=dict(far_seen=.7)); q = pf.find(change(lambda t, b: b[1:]), court(), None, bad); check('50 % of the far players' in q['strange_film'] and q['reel'] == [] and len(q['points']) == 7, f"the guard says what is wrong: {q['strange_film']}")

# ---- one read of a film, with a film and a detector that are made up
class Eyes:
    """Gives one box a picture that says which camera it was asked with."""
    def __init__(self, *a): pass
    def look(self, imgs, cams): return [[[round(float(c.p[4]), 4), round(float(c.p[5]), 4), 3.0, 4.0, .9]] for c in cams]
real = pf.probe, pf.pictures, pf.Bodies; pf.probe, pf.Bodies = lambda film, wrap=(): dict(w=1280, h=720, seconds=60, key_gap=1.0, hdr=None), Eyes; by = np.radians([1.5, 1.0, 0]); slid_ = turned_view(room, by)
def film(show): pf.pictures = lambda *a: ((float(t), show(t)) for t in range(60))
base_ = near.cam(0).p[4:6]
film(lambda t: slid_ if 30 <= t <= 40 else room); w = pf.watch('x', court(no_camera_s=[[29.5, 40.5, 'slid']]), None); q = {r[0]: r for r in w['turned']}; check(sorted(q) == [float(t) for t in range(30, 41)] and all(np.abs(np.degrees(np.array(r[1:]) - by)).max() < .3 for r in q.values()), f"the turn of every picture that the court file refuses: {w['turned'][:1]}")
check(all(r[1] and np.abs(np.array(r[1][0][:2]) - base_ - (by[:2] if 30 <= r[0] <= 40 else 0)).max() < .012 for r in w['pictures']), 'and each picture is read with its own camera')
film(lambda t: other if 30 <= t <= 40 else room); w = pf.watch('x', court(no_camera_s=[[29.5, 40.5, 'away']]), None); check([r[0] for r in w['pictures'] if r[1] is None] == [float(t) for t in range(30, 41)] and w['turned'] == [], 'a picture of another scene has no bodies: a true gap')
film(lambda t: slid_ if t <= 34 and t >= 30 or t in (44, 59) else other if t > 34 else room); w = pf.watch('x', court(no_camera_s=[[29.5, 99, 'fell']]), None); check([r[0] for r in w['pictures'] if r[1] is not None] == [float(t) for t in range(35)] and [r[0] for r in w['turned']] == [30., 31., 32., 33., 34.], f"after a fall, a match that stands alone is chance, also at the film end: {[r[0] for r in w['turned']]}")
film(lambda t: slid_ if t == 30 else room); w = pf.watch('x', court(no_camera_s=[[29.5, 30.5, 'slid']]), None); check(all(r[1] for r in w['pictures']) and [r[0] for r in w['turned']] == [30.], 'a gap of one picture between two cameras is no match that stands alone')
top_ = np.zeros_like(room); top_[:240] = room[:240]; film(lambda t: top_ if t == 30 else room); w = pf.watch('x', court(no_camera_s=[[29.5, 30.5, 'half']]), None); check(w['pictures'][30][1] is None, 'a third of the scene is not the scene')
film(lambda t: slid_ if t < 10 else room); w = pf.watch('x', court(no_camera_s=[[0, 9.5, 'not ready']]), None); check(len(w['turned']) == 10 and all(r[1] for r in w['pictures']) and np.abs(np.degrees(np.array(w['turned'][0][1:]) - by)).max() < .3, f"a film that begins before its first camera: {w['turned'][:1]}"); check(all(np.abs(np.array(r[1][0][:2]) - base_ - (by[:2] if r[0] < 10 else 0)).max() < .012 for r in w['pictures']), 'and those pictures are read with the turned camera')
two_ = court(drift=[B(0, 30.4, 0, 0.0), B(30.6, 600, 1, 3.0)]); film(lambda t: room); w = pf.watch('x', two_, None); f = pf.Floor(two_, (1280, 720)); v = [r[1][0][0] for r in w['pictures']]; check(v == [round(float(f.cam(float(t)).p[4]), 2) for t in range(60)] and v[30] != v[31], f'two pictures in one run have two cameras: {v[28:33]}')
w = pf.watch('x', court(), None, t0=920.0); check(w['pictures'][0][0] == 920 and w['pictures'][-1][0] == 979, 'the times of a copy that begins later are film times')
# ---- the colours of the bodies, from the same read
class Two(Eyes):
    """Two bodies in each picture: one on the left, one on the right."""
    def look(self, imgs, cams): return [[[100, 100, 200, 400, .9], [700, 100, 800, 400, .9]] for _ in cams]
red_ = np.zeros((720, 1280, 3), np.uint8); red_[:, :640] = (0, 0, 200); red_[:, 640:] = (200, 0, 0); film(lambda t: red_); pf.Bodies = Two; w = pf.watch('x', court(), None)
check(all(len(r) == 3 and len(r[1]) == len(r[2]) == 2 for r in w['pictures']), f"each body has its colours: {w['pictures'][0]}"); red, blue = [np.array(k, float).ravel() for k in w['pictures'][0][2]]; check(np.abs(red - blue).max() > 40 and w['pictures'][0][2] == w['pictures'][59][2], f'two colours are two answers, and the same colour is the same answer: {red} {blue}')
film(lambda t: other if 30 <= t <= 40 else room); pf.Bodies = Eyes; w = pf.watch('x', court(no_camera_s=[[29.5, 40.5, 'away']]), None); check(all(r[1:] == [None] for r in w['pictures'][30:41]), 'a picture with no camera has no colours either')
film(lambda t: slid_ if t <= 34 and t >= 30 or t in (44, 59) else other if t > 34 else room); pf.Bodies = Two; w = pf.watch('x', court(no_camera_s=[[29.5, 99, 'fell']]), None); check([len(r) for r in w['pictures']] == [3] * 35 + [2] * 25, f"nor has a match that stands alone: its row has two values: {w['pictures'][44]}")
rows_ = [[1.0, ['a'], ['c']], [2.0, None], [3.0, ['a'], ['c']], [4.0, None]]; check(pf.not_alone(rows_, [[3.0, 0, 0, 0]]) == [] and rows_ == [[1.0, ['a'], ['c']], [2.0, None], [3.0, None], [4.0, None]], f'the bodies and the colours go together: {rows_}')
# ---- with a lock, the whole read goes behind it, in pieces
asks_, reads_ = [], []; pf.probe = lambda film, wrap=(): asks_.append(tuple(wrap)) or dict(w=1280, h=720, seconds=60, key_gap=1.0, hdr=None); keep_piece, pf.PIECE = pf.PIECE, 25.0
def part_of(film, info, threads=2, wrap=(), a=None, b=None):
    reads_.append((tuple(wrap), a, b))
    for t in range(60):
        if (a is None or t >= a) and (b is None or t < b): yield float(t), red_
pf.pictures = part_of; w = pf.watch('x', court(), None, wrap=['lock', 'held']); v = pf.watch('x', court(), None); pf.PIECE = keep_piece
check(asks_ == [('lock', 'held'), ()] and reads_ == [(('lock', 'held'), None, 26.0), (('lock', 'held'), 24.0, 51.0), (('lock', 'held'), 49.0, None), ((), None, None)], f'the questions and the pieces go behind the lock: {asks_} {reads_}'); check(w['pictures'] == v['pictures'] and len(w['pictures']) == 60, 'and the answer is the same')
tint = lambda b: [[int(b[0]) % 200, 1, 2], [3, 4, int(b[1]) % 200]]; L_ = dict(look, pictures=[[q[0], q[1], None if q[1] is None else [tint(b) for b in q[1]]] if q[1] is not None else [q[0], None] for q in look['pictures']])
lab_ = lambda c: [int(v) for v in cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_BGR2LAB)[0, 0]]
img_ = np.full((400, 300, 3), 90, np.uint8); want_ = [(20, 20, 20), (200, 60, 30), (40, 40, 200), (150, 180, 220)]      # hair, shirt, shorts, legs
for c, (p, q) in zip(want_, ((0, .15), (.15, .45), (.45, .67), (.67, 1))): img_[int(100 + 200 * p):int(100 + 200 * q), 100:180] = c
got_ = pf.score_readers.colours(img_, [[100, 100, 180, 300, .9], [0, 0, 3, 5, .9], [-40, 100, 60, 300, .9]]); check(got_[0] == [v for c in want_ for v in lab_(c)], f'the four parts of a body have their own colours: {got_[0]}')
check(got_[1] == [pf.score_readers.NONE] * 12 and len(got_[2]) == 12 and got_[2][3:6] == lab_((90, 90, 90)), 'a body too small to have colours has none, and one at the edge of the picture is read inside it'); check(pf.score_readers.colours(img_, []) == [], 'nobody')
got_ = pf.score_readers.colours(img_, [[250, 340, 340, 460, .9], [269, 100, 369, 300, .9], [100, 399, 180, 499, .9]]); check(got_[0] == lab_((90, 90, 90)) * 2 + [pf.score_readers.NONE] * 6 and got_[1] == got_[2] == [pf.score_readers.NONE] * 12, f'at the right and the bottom edge too, and one pixel inside is no colour: {got_}')
g1, g2 = (pf.find(q, court(), None, model) for q in (look, L_)); check(g1['points'] == g2['points'] and g1['reel'] == g2['reel'], 'and the points are the same with and without the colours')

# ---- the true times (--times), after the joins
from point_finder_rules import fits
class Clock9:
    def __init__(self, sure=True): self.sure = sure
    def learn(self, spans): return [dict(yuv=[1, 2, 3], seen=99, seen_s=3.3, t=5.0)]
    def times(self, asks, colours, done):
        self.asks = asks
        for k, q in enumerate(asks): done(k, dict(serve_t=q['s'] + 1.0, start='drop and hit', start_sure=self.sure, end_t=q['e'] - .5, end='a second bounce', end_sure=self.sure, whole=self.sure, seen_s=q['e'] - q['s'] - 1.5, read_s=20.0) if self.sure else dict(why='no'))
bare9 = lambda q: {k: v for k, v in q.items() if k not in ('ball', 'times')}; plain9 = pf.find(json.loads(json.dumps(look)), court(), None, model); early9 = []; c9 = Clock9(); q = pf.find(json.loads(json.dumps(look)), court(), None, model, clock=c9, clock_limit=2, early=lambda e: early9.append(json.loads(json.dumps(e))))
moved9 = [p for p in q['points'] if 'times' in p]; check(len(moved9) == 2 and all(p['serve_t'] == p['found_s'][0] + 1 for p in moved9) and [p for p in q['points'] if 'times' not in p] == [p for p in plain9['points'] if p['serve_t'] not in [m['found_s'][0] for m in moved9]] and 'ball' not in q, f'two rallies have the times that the ball gives, and all others stay: {moved9}')
check(q['times']['done'] is True and q['times']['limit'] == 2 and len(q['times']['asked']) == 2 and len(q['times']['asked']) + len(q['times']['over_limit']) == sum(fits(plain9['points'], k9) is not False for k9 in range(len(plain9['points']))) and {k['serve_t'] for k in q['reel'][:2]} <= {p['serve_t'] for p in moved9} and all('proved' in k for k in q['reel']), f"the answer says what was asked, and the reel goes by it: {q['times']} {q['reel']}")
check([(e['times']['done'], len(e['times']['asked'])) for e in early9] == [(False, 0), (False, 1)] and bare9(early9[0]) == json.loads(json.dumps(plain9)), f"the answer is told before the first read and after each: {[e['times'] for e in early9]}")
q = pf.find(json.loads(json.dumps(look)), court(), None, model, clock=Clock9(False)); check([(p['serve_t'], p['end_t']) for p in q['points']] == [(p['serve_t'], p['end_t']) for p in plain9['points']] and {(k['serve_t'], k['end_t'], k['score']) for k in q['reel']} == {(k['serve_t'], k['end_t'], k['score']) for k in plain9['reel']} and all(k['proved'] == 0 for k in q['reel']), 'where the ball says nothing, every time stays, and the same rallies are in the reel')
early9 = []; c9 = Clock9(); q = with_ball(lambda a, b: (True, ''), clock=c9, early=lambda e: early9.append(json.loads(json.dumps(e)))); check((all9[1], g['points'][1]['end_t']) in [(a['s'], a['e']) for a in c9.asks] and [(e['ball']['done'], e['times']['done']) for e in early9[:2]] == [(False, False), (True, False)] and len(early9) == 1 + len(c9.asks) and q['ball']['done'] and q['times']['done'], f"the joins come first, and the joined rally is asked as one: {[(e['ball']['done'], e['times']['done']) for e in early9]}")
c9 = Clock9(); c9.asks = None; q = pf.find(json.loads(json.dumps(look)), court(), None, dict(model, guard=dict(play=99.0)), clock=c9); check(q['strange_film'] and c9.asks is None and q['times'] == dict(done=True, limit=None, asked=[], over_limit=[]), 'in a film that cannot be trusted nobody asks')
pf.probe, pf.pictures, pf.Bodies = real

# ---- the command line
import tempfile, contextlib, io
keep = pf.watch, pf.sound_of, pf.find; asked = {}
pf.watch = lambda film, c, det, th, wrap, t0, a, b, say, **k: asked.update(watch=(film, wrap, t0)) or dict(look, seconds={}, info=dict(w=1920, h=1080)); pf.sound_of = lambda film, wrap=(): asked.update(sound=(film, wrap)) or np.zeros(9 * pf.SR, np.float32); pf.find = lambda l, c, x, m, s0=0.0, **k: asked.update(s0=s0, **k) or r
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
    j = lambda n_, doc: (pf.save(doc, os.path.join(d, n_)), os.path.join(d, n_))[1]; good_ = j('court.json', court())
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920', '--wrap', "'a lock' me"]); check(asked == dict(watch=('copy.mp4', ['a lock', 'me'], 920.0), sound=('copy.mp4', ['a lock', 'me']), s0=920.0), f'the sound of a copy begins where the copy begins, and the lock holds for it too: {asked}')
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920', '--ball', '--threads', '3', '--wrap', "'a lock' me"]); b9 = asked.pop('ball'); c9 = b9.clock
    check(isinstance(b9, pf.rally_times.Pauses) and c9.procs == 1 and c9.job == dict(film=os.path.abspath('copy.mp4'), court=os.path.abspath(good_), size=look['size'], turned=[], wrap=['a lock', 'me'], t0=920.0, ffmpeg=pf.ffbin('ffmpeg'), threads=3, first=look['pictures'][0][0], last=look['pictures'][-1][0]), f'--ball: the ball is read in the same file, behind the same lock, by the same clock and thread count: {c9.job}')
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920', '--ball', '--threads', '3', '--read-threads', '1']); check(asked.pop('ball').clock.job['threads'] == 1, '--read-threads sets the thread count of Ball.cut')
    for w9, n9 in ((1920, 4), (3840, 1), (None, 1)):      # None: a file of what the pictures show that an older version wrote
        with_ = pf.watch; pf.watch = lambda *a, **k: {k_: v for k_, v in dict(with_(*a, **k), info=w9 and dict(w=w9, h=w9 * 9 // 16)).items() if (k_, v) != ('info', None)}
        try: pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--ball', '--times', '--times-procs', '4', '--threads', '4']); c9 = asked.pop('ball').clock; check((c9.procs, c9.job['threads'], asked.pop('clock').procs) == (n9, 4 // n9, 4), f'{n9} pauses at once of a film {w9} px wide'); asked.pop('clock_limit'); check(asked.pop('limit') == (None if n9 > 1 else 8), f'without a number all pauses of a film {w9} px wide are asked, but 8 of a 4K film')
        finally: pf.watch = with_
    check(callable(asked.pop('early')), 'the finder gets the tool that writes what is known so far')
    for i9, n9 in ((dict(w=1920, h=1080), 16), (dict(w=3840, h=2160), 8), (None, 8)):
        with_ = pf.watch; pf.watch = lambda *a, **k: {k_: v for k_, v in dict(with_(*a, **k), info=i9).items() if (k_, v) != ('info', None)}
        try: pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--ball', '--ball-limit', '16', '--times-procs', '4']); check(asked.pop('limit') == n9, f'the film says how many pauses at most: {i9}'); [asked.pop(k) for k in ('ball', 'early')]
        finally: pf.watch = with_
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920']); check(not {'ball', 'limit', 'early'} & set(asked), 'without it nobody asks about the ball')
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920', '--times', '--times-limit', '3', '--times-procs', '4', '--threads', '2', '--wrap', "'a lock' me"]); c9 = asked.pop('clock'); check(asked.pop('clock_limit') == 3 and callable(asked.pop('early')) and 'ball' not in asked and c9.procs == 4 and c9.job == dict(film=os.path.abspath('copy.mp4'), court=os.path.abspath(good_), size=look['size'], turned=[], wrap=['a lock', 'me'], t0=920.0, ffmpeg=pf.ffbin('ffmpeg'), threads=1, first=look['pictures'][0][0], last=look['pictures'][-1][0]), f'--times: the same file, lock and clock, and what the processes need: {c9.job}'); json.dumps(c9.job)
    def th9(*more): pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--times', *more]); [asked.pop(k) for k in ('clock_limit', 'early')]; return asked.pop('clock').job['threads']
    check([th9('--times-procs', '4', '--threads', '8'), th9('--times-procs', '4', '--threads', '4', '--read-threads', '9'), th9('--threads', '3')] == [2, 2, 3], 'the rallies that are read at once share the threads')
    mock9, o9 = pf.find, os.path.join(d, 'early.json'); there = []; two9 = dict(r, ball=dict(done=True, limit=2, asked=[dict(from_s=1.0, to_s=5.0, joined=True, why='in play'), dict(from_s=11.0, to_s=15.0, joined=False, why='no')], over_limit=[dict(from_s=21.0, to_s=25.0, why='not asked: over the limit')]))
    def told9(stop):
        def find(l, c, x, m, s0=0.0, ball=None, limit=None, early=None):
            early(dict(r, ball=dict(done=False, limit=limit))); there.append(pf.load(o9))
            if stop: raise SystemExit(143)
            return two9
        return find
    log9 = io.StringIO()
    try:
        pf.find = told9(True)
        try: pf.main(['copy.mp4', good_, o9, '--ball', '--ball-limit', '2']); rc = 0
        except SystemExit as e: rc = e.code
        check(rc == 143 and len(there) == 1 and there[0]['ball'] == dict(done=False, limit=2) and pf.load(o9) == there[0] and there[0]['film'] == 'copy.mp4' and len(there[0]['points']) == 7 and {'run_s', 'peak_gb', 'pictures'} <= set(there[0]), 'the whole answer without joins is on the disk before the ball is read, and it stays when the tool is stopped there')
        pf.find = told9(False)
        with contextlib.redirect_stderr(log9): pf.main(['copy.mp4', good_, o9, '--ball', '--ball-limit', '2'])
    finally: pf.find = mock9
    check(pf.load(o9)['ball'] == two9['ball'] and there[1]['ball']['done'] is False, 'and the answer with the joins takes its place'); log9 = log9.getvalue(); check('the ball from 21.0 to 25.0 s: not asked: over the limit' in log9 and 'the ball: asked about 2 pauses, 1 joined, 1 over the limit' in log9, f'the log names what was not asked, and counts: {log9}')
    for bad in (['--times-limit', '2'], ['--times', '--times-limit', '0'], ['--times', '--times-procs', '0'], ['--ball-limit', '2'], ['--ball', '--ball-limit', '0'], ['--ball', '--ball-limit', '1.5']):
        try: pf.main(['copy.mp4', good_, o9, *bad]); rc = 0
        except SystemExit as e: rc = e.code
        check(rc == 2, f'a limit without --ball, or that is no number of pauses, is refused: {bad} {rc}')
    try: pf.save(dict(a=1, b=object()), o9); rc = 0
    except TypeError: rc = 1
    check(rc == 1 and pf.load(o9)['ball'] == two9['ball'] and not [n_ for n_ in os.listdir(d) if n_.endswith('.tmp')], 'a file that could not be written to its end leaves the old one, and nothing beside it')
    pf.main(['copy.mp4', good_, os.path.join(d, 'o.json'), '--t0', '920', '--sound', 'film.mov']); check(asked['sound'][0] == 'film.mov' and asked['s0'] == 0.0, 'the sound of the whole film begins at 0'); check(len(pf.load(os.path.join(d, 'o.json'))['points']) == 7, 'the points are in the file')
    for doc in (dict(court(), accuracy='coarse'), dict(accuracy='exact'), {}):
        try: pf.watch, pf.find = keep[0], keep[2]; pf.main(['none.mp4', j('bad.json', doc), os.path.join(d, 'o2.json'), '--looked', j('seen.json', look)]); q = ''
        except SystemExit as e: q = str(e)
        check('court file' in q, f'a court file that cannot be used ends with the reason: {q!r}')
    try: pf.main(['none.mp4', os.path.join(d, 'nothing.json'), 'o']); q = ''
    except SystemExit as e: q = str(e)
    check('court file' in q, f'also one that is not there: {q!r}')
pf.watch, pf.sound_of, pf.find = keep

# ---- the bodies in several processes: the same answer, or none
FAKE = """
class Eyes:
    'Its boxes say which pictures, cameras and threads it was given. model: where to note who worked, how slow it is, and which picture makes it go wrong'
    said = False
    def __init__(self, model, floor, threads):
        import atexit, os, time
        self.m, self.k, start = model, threads, model.get('start')
        with open(model['note'] + '.up', 'a') as f: f.write(f'{os.getpid()}\\n')
        third = start and start[0] == '1' and [l.strip() for l in open(model['note'] + '.up')].index(str(os.getpid())) != 1      # '1 die': only the second process does it
        if start and not third:
            if 'die' in start: os._exit(7)
            if 'fail' in start: raise RuntimeError('no detector')
            if 'hang' in start: time.sleep(30)
            if 'end' in start: atexit.register(os._exit, 5)
    def look(self, imgs, cams):
        import cv2, os, time, resource
        n = [int(i[0, 0, 0]) for i in imgs]; do = {int(k): v for k, v in self.m.get('do', {}).items()}.get(n[0])
        if self.said: print('a word of a library, on the pipe of the answers', flush=True)
        time.sleep(.06 if n[0] % 3 == 0 else .004)
        with open(self.m['note'], 'a') as f: f.write(f'{os.getpid()} {n[0]}\\n')
        if self.said:
            with open(self.m['note'] + '.env', 'w') as f: f.write(' '.join([str(cv2.getNumThreads()), *(os.environ.get(k, '-') for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'))]))
        if do == 'die': os._exit(9)
        if do == 'kill': os.kill(os.getpid(), 9)
        if do == 'fail': raise ValueError('no such picture')
        if do == 'hang': time.sleep(30)
        r = [[[k + 1 / 3, c.p[4], c.size[0] + len(imgs), self.k + int(i.sum()) % 97, .9]] * (k % 3) for k, i, c in zip(n, imgs, cams)]; return r[1:] if do == 'short' else r
"""
exec(FAKE)


@contextlib.contextmanager
def quiet():
    """The words of a process that is made to fail do not belong in the output of the test."""
    err = os.dup(2); no = os.open(os.devnull, os.O_WRONLY); os.dup2(no, 2); os.close(no)
    try: yield
    finally: os.dup2(err, 2); os.close(err)


def lives(pid):
    try: os.kill(pid, 0); return True
    except OSError: return False


real = pf.probe, pf.pictures, pf.Bodies, pf.WORKER, pf.STUCK, pf.Team; made = []; full = [0]; shown = []; closed = []; reads = []
class Seen(pf.Team):
    def __init__(self, *a): made.append(self); super().__init__(*a)
pf.probe, pf.Bodies, pf.Team = lambda film: dict(w=1280, h=720, seconds=60, key_gap=1.0, hdr=None), Eyes, Seen
pf.WORKER = pf.WORKER.replace('point_finder.work()', FAKE + 'Eyes.said = True; point_finder.Bodies = Eyes; point_finder.work()')
def film(n, show=lambda t: room):
    def pictures(*a):
        shown.clear(); reads.append(a[2])
        try:
            for t in range(n):
                i = show(t).copy(); i[0, 0, 0] = t; shown.append(t); full[0] = max(full[0], made[-1].given - made[-1].done if made else 0); yield float(t), i
        finally: closed.append(n)
    pf.pictures = pictures
with tempfile.TemporaryDirectory() as d:
    note = os.path.join(d, 'note'); less = lambda w: {k: v for k, v in w.items() if k not in ('seconds', 'peak_gb')}
    gaps = court(no_camera_s=[[0, 4.5, 'not ready'], [20.5, 26.5, 'slid'], [30.5, 33.5, 'away']], drift=[B(0, 40.4, 0, 0.0), B(40.6, 600, 1, 3.0)]); view = lambda t: slid_ if t < 5 or 21 <= t <= 26 else other if 31 <= t <= 33 else room
    for many, c, show in ((60, gaps, view), (7, court(), lambda t: room), (1, court(), lambda t: room), (0, court(), lambda t: room)):
        film(many, show); made.clear(); one = pf.watch('x', c, dict(note=note), 2); check(not made and 'peak_gb' not in one, 'one process is the tool itself, as before'); open(note, 'w').close(); w = pf.watch('x', c, dict(note=note), 2, procs=3)
        check(json.dumps(less(w)) == json.dumps(less(one)) and len(w['pictures']) == many, f'{many} pictures: three processes give what one gives, in the order of the film'); who = [l.split() for l in open(note)]
        if many == 60: check(len({p for p, _ in who}) == 3 and len(w['turned']) == 11 and sum(r[1] is None for r in w['pictures']) == 3, f"all three worked, also on pictures that were turned: {len(w['turned'])}"); check([int(k) for _, k in who] != sorted(int(k) for _, k in who) and full[0] <= 6, f'they were not ready in the order of the film, and few pictures waited: {full}')
        if many == 7: check(sorted(int(k) for _, k in who) == [0, 2, 4, 6] and w['pictures'][6][1] == [], 'the pairs are those of one process, and the last picture is alone'); check(set(w['peak_gb']) == {'ffmpeg', 'workers'} and .12 < w['peak_gb']['workers'] < 3 and abs(w['peak_gb']['workers'] - sum(made[0].peak) / (1e9 if sys.platform == 'darwin' else 1e6)) < .01, f"the memory of all together: {w['peak_gb']}"); check(open(note + '.env').read() == '1 2 2 2', f"a process has the threads it was given, for every library, and OpenCV has one: {open(note + '.env').read()}")
        check(len(made) == 1 and all(p.poll() == 0 for p in made[0].p) and not any(h.is_alive() for h in made[0].th) and all(p.stdin.closed and p.stdout.closed for p in made[0].p), 'each process ended by itself and well, and no thread and no pipe stays')
    for many, k, do, why in ((60, 20, 'die', 'code 9'), (7, 6, 'kill', 'code -9'), (60, 10, 'fail', 'code 1'), (60, 58, 'short', '1 answers for 2 pictures'), (60, 4, 'hang', 'no answer for 1 s')):
        film(many, lambda t: (setattr(pf, 'STUCK', 1.0 if do == 'hang' else 60.0), room)[1]); made.clear(); closed.clear(); pf.STUCK = 60.0; q = ''      # the short limit begins when all are ready
        try:
            with quiet(): pf.watch('x', court(), dict(note=note, do={k: do}), 2, procs=3)
        except pf.Lost as e: q, ended = str(e), list(closed)
        check(why in q and 'nothing is written' in q and '--procs 1' in q, f'a process that is lost ({do} at picture {k} of {many}) stops the run with the reason: {q!r}'); check(all(p.poll() is not None and p.stdin.closed and p.stdout.closed for p in made[0].p) and not any(h.is_alive() for h in made[0].th) and ended == [many], 'its fellows, their threads and the read of the film stop too')
        if do == 'die' and many == 60: check(len(shown) < 50, f'and soon: {len(shown)} pictures')
    for many, start, big, why in ((0, 'die', 0, 'code 7'), (0, 'fail', 0, 'code 1'), (0, 'hang', 0, 'no answer for 1 s'), (2, '1 die', 0, 'code 7'), (0, '1 end', 0, 'code 5'), (7, 'end', 0, 'code 5'), (60, 'sleep', 200000, 'no answer for 1 s')):
        film(many); made.clear(); shown.clear(); open(note + '.up', 'w').close(); pf.STUCK = 1.0 if start in ('hang', 'sleep') else 60.0; q = ''; word = pf.WORKER; z = time.time()
        if start == 'sleep': pf.WORKER = word.replace('point_finder.work()', 'import time; time.sleep(30); point_finder.work()')      # it never takes what is too large for the pipe
        try:
            with quiet(): pf.watch('x', court(pad='x' * big), dict(note=note, start=start), 2, procs=3)
        except pf.Lost as e: q = str(e)
        pf.WORKER = word; check(why in q and 'nothing is written' in q and time.time() - z < 15, f'{many} pictures and a process that is lost before the first or after the last one ({start}): {q!r}')
        check(all(p.poll() is not None and p.stdin.closed for p in made[0].p) and not any(h.is_alive() for h in made[0].th) and ('end' in start or not shown), f'nothing stays, and the film is not read when a process cannot start ({start}): {len(shown)}')
    film(6, lambda t: (setattr(pf, 'STUCK', 60.0 if t < 2 else .6), time.sleep(.9 if t == 2 else 0), room)[2]); w = pf.watch('x', court(), dict(note=note), 2, procs=3); check(len(w['pictures']) == 6 and w['pictures'][5][1], 'a process that waits for work, from the start or after a picture, is not lost, however long the read takes'); pf.STUCK = 60.0
    film(7); made.clear(); up = pf.threading.Thread.start; n_ = [0]
    def boom(self): n_[0] += 1; (_ for _ in ()).throw(KeyboardInterrupt()) if n_[0] == 2 else up(self)
    pf.threading.Thread.start = boom; q = ''
    try: pf.watch('x', court(), dict(note=note), 2, procs=3)
    except KeyboardInterrupt: q = 'stopped'
    finally: pf.threading.Thread.start = up
    check(q == 'stopped' and len(made[0].p) == 3 and all(p.poll() is not None for p in made[0].p), 'Ctrl-C while the processes start leaves none of them')
    t = pf.Team.__new__(pf.Team); t.p, t.th, t.t, t.lost, t.given, t.done, t.jobs = [], [], [], None, 3, 2, None
    try: t.finish(); q = ''
    except pf.Lost as e: q = str(e)
    check('2 answers for 3 jobs' in q, f'an answer that is missing without a reason is an error too: {q!r}')
    was = signal.getsignal(signal.SIGTERM); pf.STUCK = 60.0; keep = pf.sound_of, pf.find, pf.load; pf.sound_of, pf.find = lambda film, wrap=(): None, lambda l, c, x, m, s0=0.0: dict(r, seen=l['pictures']); film(7); j = lambda n_: os.path.join(d, n_); pf.save(court(), j('court.json')); outs = {}
    det = json.dumps(dict(note=note)); went = pf.watch; pf.watch = lambda *a, **k: went(a[0], a[1], json.loads(a[2]), *a[3:], **k)
    with contextlib.redirect_stderr(io.StringIO()):
        for k in (1, 3): made.clear(); pf.main(['x', j('court.json'), j(f'o{k}'), '--detector', det, '--procs', str(k), '--threads', '2', '--looked', j(f'l{k}')]); check([len(t.p) for t in made] == ([3] if k == 3 else []), f'--procs {k}: {k} processes'); outs[k] = pf.load(j(f'o{k}')), pf.load(j(f'l{k}'))
        check(all({k: v for k, v in outs[1][i].items() if k not in no} == {k: v for k, v in outs[3][i].items() if k not in no} and list(outs[1][i]) == list(outs[3][i]) for i, no in ((0, ('run_s', 'peak_gb')), (1, ('seconds',)))), 'both files are the same but for times and memory')
        for o, want in (([], 2), (['--read-threads', '5'], 5)): made.clear(); pf.main(['x', j('court.json'), j('o5'), '--detector', det, '--procs', '2', '--threads', '2', *o, '--looked', j(f'l5{want}')]); check(reads[-1] == want and pf.load(j(f'l5{want}'))['pictures'] == outs[1][1]['pictures'] and len(made[0].p) == 2, f'the read has its own number of threads, or that of the detector: {reads[-1]}')
        check(set(outs[1][0]['peak_gb']) == {'python', 'ffmpeg'} and set(outs[3][0]['peak_gb']) == {'python', 'ffmpeg', 'workers'} and outs[3][0]['peak_gb']['workers'] > .1, f"the file says the memory of the processes: {outs[3][0]['peak_gb']}")
        for many, bad in ((7, dict(do={4: 'die'})), (0, dict(start='fail')), (0, dict(start='1 end'))):
            film(many); open(note + '.up', 'w').close()
            try:
                with quiet(): pf.main(['x', j('court.json'), j('o'), '--detector', json.dumps(dict(note=note, **bad)), '--procs', '3', '--looked', j('l')]); q = ''
            except SystemExit as e: q = str(e)
            check('was lost' in q and not os.path.exists(j('o')) and not os.path.exists(j('l')), f'a lost process ends the tool with the reason and leaves no file, also with {many} pictures: {q!r}')
        film(7); made.clear()
        for o in ('--procs', '--threads', '--read-threads'):
            for v in ('0', '-1', '99', '', 'two', '1.5'):
                said = io.StringIO()
                try:
                    with contextlib.redirect_stderr(said): pf.main(['x', j('court.json'), j('o'), '--detector', det, f'{o}={v}', '--looked', j('l')]); q = 0
                except SystemExit as e: q = e.code
                check(q == 2 and o in said.getvalue() and 'a whole number from 1 to' in said.getvalue() and not os.path.exists(j('o')) and not made, f'{o} {v!r} is refused, with the reason: {q} {said.getvalue()[-90:]!r}')
    film(3); th_ = threading.Thread(target=lambda: outs.update(aside=pf.main(['x', j('court.json'), j('o9'), '--looked', j('l1')]))); th_.start(); th_.join(); check(outs.get('aside') and os.path.exists(j('o9')), 'the tool also works away from the main thread')
    pf.watch = went; pf.sound_of, pf.find, pf.load = keep

    # a real parent with real processes, killed in the middle of a picture, and one whose processes hang
    TOOL = '''
import json, signal, sys, time; sys.path.insert(0, HERE); signal.signal(signal.SIGINT, signal.default_int_handler)      # a shell that starts the tests with & has it ignored
import numpy as np, point_finder as pf
FAKE_; pf.WORKER = pf.WORKER.replace('point_finder.work()', CODE + 'Eyes.said = True; point_finder.Bodies = Eyes; point_finder.work()')
def pictures(*a):
    try:
        for t in range(60): i = np.zeros((720, 1280, 3), np.uint8); i[0, 0, 0] = t; yield float(t), i
    finally: open(NOTE + '.closed', 'w').close()
pf.probe, pf.pictures, pf.sound_of = lambda film: dict(w=1280, h=720, seconds=60, key_gap=1.0, hdr=None), pictures, lambda *a: None
went = pf.watch; pf.watch = lambda *a, **k: went(a[0], a[1], json.loads(a[2]), *a[3:], **k)
pf.main(['x', COURT, NOTE + '.out', '--detector', json.dumps(dict(note=NOTE, do=DO)), '--procs', '3', '--looked', NOTE + '.looked'])
'''
    for sig, rc in ((signal.SIGTERM, 143), (signal.SIGKILL, -9), (signal.SIGINT, None)):
        for hang in (True, False)[:1 if sig == signal.SIGINT else 2]:
            mark = os.path.join(d, f'{sig.name}{hang}'); do = {k: 'hang' for k in range(0, 60, 2)} if hang else {}
            code = TOOL.replace('FAKE_;', 'exec(CODE);').replace('CODE', repr(FAKE.replace('.06 if', '.3 if').replace('.004', '.3'))).replace('HERE', repr(pf.HERE)).replace('COURT', repr(j('court.json'))).replace('NOTE', repr(mark)).replace('DO)', repr(do) + ')')
            p = subprocess.Popen([sys.executable, '-c', code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); z = time.time()
            while time.time() - z < 30 and not (os.path.exists(mark) and len({l.split()[0] for l in open(mark)}) == 3): time.sleep(.02)
            pids = {int(l.split()[0]) for l in open(mark)} if os.path.exists(mark) else set(); before = [lives(q) for q in pids]; p.send_signal(sig); code_ = p.wait(20); z = time.time()
            while any(map(lives, pids)) and time.time() - z < 3: time.sleep(.02)
            check(before == [True] * 3 and not any(map(lives, pids)), f'{sig.name} to the parent: no process stays, hung or not ({hang}): {before}, after {time.time() - z:.1f} s'); check((rc is None or code_ == rc) and not os.path.exists(mark + '.out') and not os.path.exists(mark + '.looked') and (sig == signal.SIGKILL or os.path.exists(mark + '.closed')), f'and the read is closed, the code says why, no file is written: {code_}')
    mark = os.path.join(d, 'whole'); code = TOOL.replace('FAKE_;', 'exec(CODE);').replace('CODE', repr(FAKE)).replace('HERE', repr(pf.HERE)).replace('COURT', repr(j('court.json'))).replace('NOTE', repr(mark)).replace('DO)', '{})')
    p = subprocess.run([sys.executable, '-c', code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); q = pf.load(mark + '.out') if p.returncode == 0 else {}
    check(q.get('pictures') == 60 and q['peak_gb']['ffmpeg'] < .03 < .1 < q['peak_gb']['workers'], f"no ffmpeg ran, and the memory of the workers is not said to be its: {q.get('peak_gb')}")
    check(signal.getsignal(signal.SIGTERM) == was, 'the handler of the caller is back after the tool')

    # the read itself, stopped by a signal while it waits for a picture
    def ring(*_): raise SystemExit(143)
    old = signal.signal(signal.SIGALRM, ring); born = []; Popen = subprocess.Popen
    class Kept(Popen):
        def __init__(self, *a, **k): super().__init__(*a, **k); born.append(self)
    pf.subprocess.Popen = Kept; signal.setitimer(signal.ITIMER_REAL, .5)
    try: next(real[1]('x', dict(w=1280, h=720, key_gap=1.0), 2, [sys.executable, '-c', 'import time; time.sleep(60)'])); q = 0
    except SystemExit as e: q = e.code
    finally: pf.subprocess.Popen = Popen; signal.signal(signal.SIGALRM, old)
    check(q == 143 and len(born) == 1 and born[0].poll() is not None and born[0].stdout.closed, f'a signal while the film is read ends ffmpeg too: {q}')
pf.probe, pf.pictures, pf.Bodies, pf.WORKER, pf.STUCK, pf.Team = real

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
m = json.load(open(pf.MODEL)); check(m['names'] == n and set(m['chance']) == {'point', 'whole', 'serve', 'end'} and all(len(c['w']) == len(pf.EVID) for c in m['chance'].values()), 'the model file is for these measures'); check(set(m['guard']) == {'play', 'serve', 'fit', 'fit_all', 'far_seen', 'near_seen', 'tape', 'sound_lag', 'sound_fit'} and set(m['guard']['fit']) == {k for k in pf.stance(np.zeros(0), [], []) if not k.startswith('pairs')} and all(abs(m['guard']['fit'][k][0] - 1) < .02 for k in ('tall_near', 'tall_far', 'tall_front', 'tall_deep')), 'and it has the limits of the guard')
check(all(m['chance']['whole']['w'][pf.EVID.index(k)] <= 0 for k in ('before', 'after', 'serve_inside')) and all(m['chance']['whole']['w'][pf.EVID.index(k)] >= 0 for k in ('play', 'play_low', 'serve', 'length')), 'a quiet pause before the serve speaks for a whole rally, and so does its length')
check(all(np.isfinite(pf.trees_answer(m[k], np.full((3, len(n)), np.nan))).all() for k in ('play', 'serve', 'end')), 'and it answers')

f, B = vw.show([[(.09, 4.0, 1.0, .5, .9)]] * 200, vw.phone(1.6, 0), seed=1, miss=0.0); q = vw.show([[(.6, 4.0, 1.0, .5, .9)]] * 60, vw.phone(1.6, 0), seed=1, miss=0.0)[1]; check(sum(map(len, B)) == 0 and all(map(len, q)), f'a body of which the picture holds less than a seventh is not found: {sum(map(len, B))} of 200')

print(f'ok {N} checks')
