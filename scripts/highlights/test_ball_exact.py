#!/usr/bin/env python3
"""Tests for ball_exact.py and ball_flight.py. Drawn pictures only, no film: python test_ball_exact.py [part of a name]
Each drawn film has its own camera, picture size, frame rate and ball colour: nothing may be tied to one film."""
import contextlib, io, json, math, os, stat, subprocess, sys, tempfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ball_exact as X
import ball_flight as B
from ball_3d import Camera3D

fails = []; only = sys.argv[1] if len(sys.argv) > 1 else ''


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what, flush=True)
    if not ok: fails.append(what)


def cam_at(f, C, yaw, pitch, size=(3840, 2160)): return Camera3D(f, C, [math.radians(a) for a in (yaw, pitch, 0.)], 0., size)


LOW = cam_at(1660., (5., .1, 1.75), 0., -.5)
HD = cam_at(830., (5., .1, 1.75), 0., -.5, (1920, 1080))
HIGH = cam_at(2000., (5., -5., 8.), 0., 35.)
BEHIND = cam_at(2200., (5., 25., 6.), 180., 20.)
SIDE = cam_at(1900., (-7., 10., 4.), 90., 14.)
YELLOW, DIM, ORANGE, WHITE, SDR = (205, 98, 127), (135, 102, 127), (180, 95, 175), (220, 128, 128), (190, 70, 130)


def fly(P, V, n, dt, hit=None):
    """A ball with gravity and drag in small steps. It bounces on the floor; hit: [(time, f(P, V) -> V)] are other contacts.
    -> (places at the frames, [(time, what, place)])."""
    P, V = np.array(P, float), np.array(V, float); out = []; told = []; h = dt / 40; t = 0.; hit = sorted(hit or [], key=lambda q: q[0])
    for i in range(n):
        out.append(P.copy())
        for _ in range(40):
            V = V + h * (B.G - B.DRAG * np.linalg.norm(V) * V); P = P + h * V; t += h
            if P[2] < B.BALL_D / 2 and V[2] < 0: V = V * np.array([.85, .85, -.75]); told.append((t, 'floor', P.copy()))
            if hit and t >= hit[0][0]: V = np.array(hit.pop(0)[1](P, V), float); told.append((t, 'hit', P.copy()))
    return np.array(out), told


def pictures(cam, tracks, dt, ball, back=(110, 150, 118), hide=(), expo=.45, box=None, seed=1, under=None):
    """Pictures of the balls before a plain court with a board and a line; each ball is drawn out by its speed while the
    shutter is open. under: f(frame) -> [(u, v, size, length, angle, colour)] of other things, drawn first (a hand, a shoe).
    -> (Y, U, V, corner, places in the frame)."""
    n = len(tracks[0]) if tracks else 60; W, H = cam.size; uv = [np.array([cam.project(tuple(p)) for p in tr]) for tr in tracks]; z = [np.array([cam.to_cam(tuple(p))[2] for p in tr]) for tr in tracks]
    if box is None:
        q = np.concatenate(uv); x0, y0 = np.maximum(q.min(0) - 120, 0).astype(int) & ~15; x1, y1 = np.minimum(q.max(0) + 120, (W, H)).astype(int) & ~1
    else: x0, y0, x1, y1 = box
    w, h = int(x1 - x0), int(y1 - y0); rng = np.random.default_rng(seed); still = np.full((h, w), back[0], np.float32); still[:h // 5] *= .6; still[h // 2:h // 2 + 6] = 200; still += np.repeat(np.repeat(rng.normal(0, 4, (h // 8 + 1, w // 8 + 1)), 8, 0), 8, 1)[:h, :w]; Y, U, V = [], [], []; noise = rng.normal(0, 1, (3, h + 64, w + 64)).astype(np.float32)
    def blob(y, u, v, x, yy, D, L, c, e, ball):
        r = int((D + L) / 2 + 3); X0, X1, Y0, Y1 = max(0, int(x) - r) & ~1, min(w, int(x) + r + 2) & ~1, max(0, int(yy) - r) & ~1, min(h, int(yy) + r + 2) & ~1
        if X1 - X0 < 2 or Y1 - Y0 < 2: return
        dx, dy = np.meshgrid(np.arange(X0, X1) - x, np.arange(Y0, Y1) - yy); m = np.clip(.5 - (np.hypot(np.maximum(abs(dx * c + dy * e) - L / 2, 0), dy * c - dx * e) - D / 2), 0, 1); y[Y0:Y1, X0:X1] += m * (ball[0] - y[Y0:Y1, X0:X1]); m = m.reshape((Y1 - Y0) // 2, 2, (X1 - X0) // 2, 2).mean((1, 3))
        for p, k in ((u, 1), (v, 2)): p[Y0 // 2:Y1 // 2, X0 // 2:X1 // 2] += m * (ball[k] - p[Y0 // 2:Y1 // 2, X0 // 2:X1 // 2])
    for i in range(n):
        y, u, v = still.copy(), np.full((h // 2, w // 2), back[1], np.float32), np.full((h // 2, w // 2), back[2], np.float32)
        for x, yy, D, L, ang, ball_ in under(i) if under else (): blob(y, u, v, x - x0, yy - y0, D, L, math.cos(ang), math.sin(ang), ball_)
        for q, d in zip(uv, z):
            if i in hide: continue
            a, b = max(i - 1, 0), min(i + 1, n - 1); s = (q[b] - q[a]) / (b - a) * expo; D = cam.f * B.BALL_D / d[i]; L = np.hypot(*s); c, e = (s / L if L > 0 else (1., 0.)); blob(y, u, v, *(q[i] - (x0, y0)), D, L, c, e, ball)
        a, b = rng.integers(0, 64, 2)
        for lst, p, k, s in ((Y, y, 0, 1.5), (U, u, 1, .7), (V, v, 2, .7)): lst.append(np.clip(p + s * noise[k, a:a + p.shape[0], b:b + p.shape[1]] + .5, 0, 255).astype(np.uint8))
    return Y, U, V, (int(x0), int(y0)), uv


def clip_of(cam, tracks, dt, ball, **k):
    Y, U, V, (x0, y0), uv = pictures(cam, tracks, dt, ball, **k); return X.Clip(3000 + np.arange(len(Y)) * dt, Y, U, V, x0, y0, (len(Y[0]), len(Y[0][0])), 200), uv


def places_of(cam, tr, dt, ball, look=None, **k):
    """(what find() says, where the drawn ball is, the frames where its middle is in the picture)."""
    clip, uv = clip_of(cam, [tr], dt, ball, **k); W, H = cam.size; return X.find(clip, cam, look or X.Look(ball, True)), uv[0], [i for i in range(len(tr)) if 0 < uv[0][i][0] < W and 0 < uv[0][i][1] < H], clip


off_by = lambda r, uv: math.hypot(r['u'] - uv[0], r['v'] - uv[1])


def judge(name, cam, tr, told, dt, ball, share=.92, look=None, **k):
    """The whole chain on one drawn film, with the colour learned from the film itself."""
    if only not in name: return
    clip, uv = clip_of(cam, [tr], dt, ball, **k); found = X.look_for(clip, cam)[0] if look is None else look
    if look is None: check(found is not None and max(abs(found.col - ball)) < 12, f'{name}: the ball colour comes from the film: {None if found is None else found.col.round().tolist()} (drawn {ball})')
    pos, con, lost, fl = X.find(clip, cam, found or X.Look(ball)); u = uv[0] - 0; W, H = cam.size; there = [i for i in range(len(tr)) if 0 < u[i][0] < W and 0 < u[i][1] < H]; e = np.array([math.hypot(pos[i]['u'] - u[i][0], pos[i]['v'] - u[i][1]) if i in pos else np.nan for i in there]); got = np.isfinite(e)
    check(got.mean() >= share, f'{name}: found in {100 * got.mean():.0f} % of the frames'); check(got.any() and np.nanmedian(e) < 1 and np.nanmax(e) < 6, f'{name}: median {np.nanmedian(e) if got.any() else 99:.2f}, worst {np.nanmax(e) if got.any() else 99:.2f} px')
    mine = [(round(c['t'] - 3000, 3), c['kind']) for c in con]; ok = len(mine) == len(told) and all(abs(m[0] - t[0]) < max(1.2 * dt, 3 * c['err_t']) and (m[1] == 'floor') == (t[1] == 'floor') for m, t, c in zip(mine, told, con)); check(ok, f'{name}: contacts {mine} (true {[(round(t[0], 3), t[1]) for t in told]})'); return pos, con, fl


# ---------------------------------------------------------------- 1. pieces
if not only:
    T, M = X.capsule(10, 0, 0); check(abs(T.sum() - math.pi * 25) < 4 and M.sum() > T.sum(), 'a disc has the area of the ball, and a rim round it'); T, _ = X.capsule(10, 12, 0); check(abs(T.sum() - math.pi * 25 - 120) < 6, 'a streak is the disc drawn out')
    r = [X.reach(10, dt) / dt for dt in (1 / 30, 1 / 60, 1 / 120)]; check(max(r) - min(r) < 1e-6 and abs(r[0] / 10 * B.BALL_D - B.V_MAX) < 1e-6, 'the ball may go V_MAX metres in a second at every frame rate')
    a = np.random.default_rng(0).integers(0, 255, (9, 40, 41), np.uint8); check((X.med9(a) == np.median(a, 0)).all(), 'the median of nine')
    rng = np.random.default_rng(0); Y = np.repeat(rng.integers(60, 200, (1, 130, 200)).astype(np.uint8), 20, 0); U = np.full((20, 65, 100), 140, np.uint8); Y[8:, 70:90, 100:120] = 250; c = X.Clip(np.arange(20) / 30, Y, U, U, room=5); same = all((c.cut(i, 0, 0, 200, 130)[0] == Y[i]).all() for i in range(20)); check(same and c.used < 20, f'tiles give the pictures back and keep what changed only ({c.used} tiles for 20 pictures of {c.th * c.tw})')
    c.drop(7); c.close(); check(c.n == 13 and (c.cut(0, 0, 0, 200, 130)[0] == Y[7]).all() and (c.cut(12, 0, 0, 200, 130)[0] == Y[19]).all(), 'pictures can be let go'); c = X.Clip(size=(64, 64), room=1); c.close(); check(c.n == 0, 'a clip without pictures does not break')
    check(X.spans_of('-0.2-1.0,3324-3326') == [(-.2, 1.), (3324., 3326.)], 'spans, also with a start before zero')
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'a.json'); X.save(dict(a=1), p)
        with contextlib.suppress(TypeError, ValueError): X.save({('x',): 1}, p)
        with open(p) as fh: check(json.load(fh) == dict(a=1) and os.listdir(d) == ['a.json'], 'a write that fails leaves the old file and no rubbish')

# ---------------------------------------------------------------- 2. where the camera stands
if not only:
    for name, cam in (('low', LOW), ('1920 x 1080', HD), ('high and steep', HIGH), ('behind Y = 20', BEHIND), ('at the side', SIDE)):
        x, y, w, h = X.strip_of(cam); W, H = cam.size; ok = 0 <= x and 0 <= y and x + w <= W and y + h <= H and w > 200 and h > 200; lost = 0
        for P in [(a, b, z) for a in (1, 5, 9) for b in (3, 5, 10, 17) for z in (.1, 1.5, 3.5)]:
            q = cam.to_cam(P)
            if q[2] > .5: u, v = cam.project(P); lost += 0 <= u < W and 0 <= v < H and not (x <= u <= x + w and y <= v <= y + h)
        check(ok and not lost, f'strip for the camera {name}: {x, y, w, h}, no ball up to 3.5 m is cut off')
    check(B.side_of((4, .3, 1.), .2)[0] == 'near side' and B.side_of((4, 19.5, 1.), .2)[0] == 'far side', 'the side of a racket contact comes from its place, also when the ball is played onto the own back glass')
    p = B.side_of((4, 9.9, 1.), .5)[1]; check(.5 <= p < .7, f'beside the net the side is not sure: {p:.2f}')

# ---------------------------------------------------------------- 3. whole films, each unlike the others
f60, f30, f120 = 1 / 59.94, 1 / 29.97, 1 / 119.88; back_ = lambda P, V: (.6, 12., 3.)
tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), 80, f60)
r = judge('4K 60 yellow', LOW, tr, told, f60, YELLOW)
if r:
    c = r[1][0]; true = told[0][2]; check(math.hypot(c['P'][0] - true[0], c['P'][1] - true[1]) < .15, f"4K 60 yellow: bounce place {c['P'][:2]} (true {true[:2].round(2)})"); check(all(p['conf'] <= .995 for p in r[0].values()), 'no conf is higher than its trials support')
judge('dim yellow indoor', LOW, tr, told, f60, DIM, back=(70, 138, 122)); judge('orange', LOW, tr, told, f60, ORANGE); judge('white', LOW, tr, told, f60, WHITE); judge('SDR', LOW, tr, told, f60, SDR, back=(90, 160, 110))
judge('50 frames', LOW, tr[:50], [t for t in told if t[0] < 49 * f60], f60, YELLOW); judge('1920 x 1080', HD, tr, told, f60, YELLOW)
tr, told = fly((4.6, 8., 1.6), (.5, 28., 1.5), 30, f60); judge('28 m/s at 60', LOW, tr[:22], [], f60, YELLOW, look=X.Look(YELLOW, True))
tr, told = fly((4.6, 8., 2.), (.5, 36., 1.), 9, f30); judge('36 m/s at 30', LOW, tr, told, f30, YELLOW, .75, look=X.Look(YELLOW, True))
tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), 40, f30); judge('30 a second', LOW, tr, told, f30, YELLOW)
tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), 150, f120); judge('120 a second', LOW, tr, told, f120, YELLOW)
tr, told = fly((3., 4., 1.), (1.5, 9., 3.), 90, f60, [(.55, lambda P, V: (-.5, -13., 4.))]); judge('high and steep', HIGH, tr, told, f60, YELLOW); judge('behind Y = 20', BEHIND, tr, told, f60, YELLOW); judge('at the side', SIDE, tr, told, f60, YELLOW)

if not only:
    n = 80; tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), n, f60); pocket = np.stack([7. - .02 * np.arange(n), np.full(n, 6.), np.full(n, .8)], 1); clip, uv = clip_of(LOW, [tr, pocket], f60, YELLOW); pos, con, *_ = X.find(clip, LOW, X.Look(YELLOW, True))
    check(len(pos) > 70 and all(math.hypot(p['u'] - uv[1][i][0], p['v'] - uv[1][i][1]) > 20 for i, p in pos.items()), 'the ball in the pocket is never the answer')
    hide = range(20, 32); clip, uv = clip_of(LOW, [tr], f60, YELLOW, hide=hide); guess, told, *_ = X.find(clip, LOW, X.Look(YELLOW, False)); check(guess and told and max([p['conf'] for p in guess.values()] + [c['conf'] for c in told] + [c['link_p'] or 0. for c in told]) <= X.GUESS_CONF, 'a ball colour that is only a guess: the places, the contacts and link_p are all low'); pos, con, *_ = X.find(clip, LOW, X.Look(YELLOW, True)); check(not any(i in pos for i in hide) and all(math.hypot(pos[i]['u'] - uv[0][i][0], pos[i]['v'] - uv[0][i][1]) < 3 for i in pos), 'a hidden ball gives no place')
    clip, _ = clip_of(LOW, [], f60, YELLOW, box=(1300, 900, 2300, 1600)); pos, con, *_ = X.find(clip, LOW, X.Look(YELLOW, True)); check(not pos and not con, 'an empty court gives nothing'); check(X.look_for(clip, LOW)[0] is None, 'and no ball colour is made up')


# ---------------------------------------------------------------- 4. contacts and link_p, from places alone
def tell(cam, tr, dt, hide=(), px=.75, seed=0, layout=B.LAYOUT, players=None, warp=None):
    """Places with noise -> flights -> contacts, without pictures: (contacts, unseen, the stretch after the last one)."""
    rng = np.random.default_rng(seed); n = len(tr); uv = np.array([cam.project(tuple(p)) for p in tr]) + rng.normal(0, px, (n, 2)); D = np.array([cam.f * B.BALL_D / cam.to_cam(tuple(p))[2] for p in tr]) * 1.03 + B.EDGE; clock = X.Times(3000 + np.arange(n) * dt, 0, 0)
    if warp: uv, D = warp(uv, D)                                   # an error that is no noise: something stands before the ball, or the size jumps
    run = {i: (*uv[i], D[i], .9, .5, 0., 0., 0) for i in range(n) if i not in hide}; fl = X.flights_of(cam, clock, run); fl = [dict(p={k: run[k] for k in f['ks']}, ks=f['ks'], F=f['F'], ok=True, odds=5.) for f in fl]; return X.contacts(cam, clock, X.join(cam, clock, fl), layout, players)


near = lambda con, t, s=.03: next((c for c in con if abs(c['t'] - 3000 - t) < s), None)
if not only:
    n = 100; tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), n, f60); con, un, tail = tell(LOW, tr, f60); two = [t[0] for t in told]; c = near(con, two[1]); clean = c['link_p']; check(len(con) == len(told) and clean > .97, f'two clean bounces: link_p {clean}')
    check(c['link_p'] <= B.LINK_TOP and tail and 0 < tail['link_p'] <= B.LINK_TOP, f"the stretch after the last contact has one too: {tail['link_p']}")
    mid = (two[0] + two[1]) / 2
    for name, dv in (('a racket that takes 2 m/s of depth', (0, -2., 0)), ('a graze of 0.25 m/s', (.2, 0, .15))):
        q, _ = fly((4.2, 11., 1.2), (.8, -5., 1.8), n, f60, [(mid, lambda P, V: V + np.array(dv))]); con, *_ = tell(LOW, q, f60); k = [c for c in con if c['t'] - 3000 > mid - .05]; check(near(con, mid, .06) is not None or (k[0]['link_p'] or 0) < .99, f"{name} is seen, or not called clean: {[(c['kind'], round(c['t'] - 3000, 2), c['link_p']) for c in con]} (hit at {mid:.2f})")
    last = clean
    for g in (1, 2, 3, 4, 5, 8, 12):
        a = int(mid / f60); con, un, _ = tell(LOW, tr, f60, range(a, a + g)); c = near(con, two[1]); s = c['unseen_s']; check((c['link_p'] or 0) <= clean + .002 and abs(s - (g + 1) * f60) < .002, f"{g} frames without the ball: longest blind time {s:.3f} s, link_p {c['link_p']}")
    for g in (2, 4, 7):
        a = int(two[1] / f60); con, un, _ = tell(LOW, tr, f60, range(a - g + 1, a + g)); c = near(con, two[1], .08); check(c is None or c['unseen_s'] >= 0 and (c['link_p'] or 0) <= clean + .002, f"a bounce that is hidden for {2 * g - 1} frames: {c and (c['kind'], c['seen'], c['link_p'])}")
    P = lambda s: [(4., 1.), (6., 2.), (3., 18.), (7., 18.)]; con, *_ = tell(LOW, tr, f60, players=P); c = near(con, two[1]); check(c['link_p'] >= clean, f"nobody near the ball: link_p goes up ({clean} -> {c['link_p']})")
    F = B.Flight(LOW, np.arange(30) * f60, np.array([LOW.project(tuple(p)) for p in tr[:30]]), np.array([LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in tr[:30]]) + B.EDGE); r0 = B.hidden(F, 0, 29 * f60)['link_p']; uv = np.array([LOW.project(tuple(p)) for p in tr[:30]]); uv[15:, 0] += np.arange(15) * 3.; F2 = B.Flight(LOW, np.arange(30) * f60, uv, F.D); r1 = B.hidden(F2, 0, 29 * f60)['link_p']; check(r1 < .1 < .9 < r0, f'a flight with a kink in it is not clean: {r1:.4f} against {r0:.4f}')
    q = np.array([LOW.project(tuple(p)) for p in tr[:30]]); D = F.D; a, sd, _ = B.pull(LOW, np.arange(30) * f60, q, D); check(-16 < a < -5, f'a flight falls: {a:.1f} m/s2'); q = np.array([LOW.project((7. - .02 * i, 6., .8)) for i in range(30)]); a, sd, _ = B.pull(LOW, np.arange(30) * f60, q, np.full(30, LOW.f * B.BALL_D / 5.9 + B.EDGE)); check(abs(a) < 3, f'a carried ball does not: {a:.1f} m/s2')

    # kinds near surfaces
    def one(cam, P, V1, V2, on=22, **k):
        """The ball comes with V1 to P and leaves with V2, seen for `on` more frames."""
        m = 22; back = [np.array(P, float)]; v = np.array(V1, float); h = f60 / 40
        for _ in range(m * 40 - 20): v = v - h * (B.G - B.DRAG * np.linalg.norm(v) * v); back.append(back[-1] - h * v)
        ahead, _ = fly(np.array(P) + np.array(V2) * f60 / 2, V2, on, f60); q = np.concatenate([np.array(back[::-1])[::40][:m], ahead]); con, *_ = tell(cam, q, f60, **k); return near(con, (m - .5) * f60, .05)
    for name, cam, P, V1, V2, want in (('a racket 3 m before the far glass', LOW, (4.5, 16.76, .99), (1, 12, -2), (-2, -16, 3), 'racket'), ('a racket at 0.70 m', LOW, (4., 5., .7), (0, -9, -2), (1, 14, 4), 'racket'), ('the floor', LOW, (4., 5., .033), (1, -10, -5), (.85, -8.5, 3.75), 'floor'),
                                       ('the far glass', LOW, (4., 19.967, 1.2), (1, 10, 2), (.88, -7, 1.76), 'glass'), ('the far mesh', HIGH, (4., 19.967, 3.5), (1, 12, 1), (.75, -6, .75), 'fence'), ('the side mesh', HIGH, (.033, 10., 1.5), (-10, 3, 2), (5, 2.2, 1.5), 'fence'), ('the side glass', HIGH, (.033, 1., 1.5), (-8, 2, 2), (5.6, 1.76, 1.76), 'glass'),
                                       ('the glass, camera behind Y = 20', BEHIND, (4., .033, 1.2), (1, -10, 2), (.88, 7, 1.76), 'glass'), ('a racket onto the own back glass', HIGH, (4., 1.6, 1.), (0, -3., -2.), (0, -9., 3.), 'racket')):
        c = one(cam, P, V1, V2, 9 if 'own' in name else 22); check(c is not None and c['kind'] == want, f"{name}: {c and (c['kind_probs'], c['P'], c['err_m'])}")
        if c and want == 'racket' and P[1] < 2: check(c['hit_by'] == 'near side', 'and it is the near side that hit it')
        if c: e = [abs(a - b) / s for a, b, s in zip(c['P'], P, c['err_m'])]; check(max(e) < 3.5 and c['conf'] < 1 and abs(sum(c['kind_probs'].values()) - B_top) < .02 if (B_top := X.KIND_TOP) else 0, f'  its place is right to {max(e):.1f} stated errors')
    g, m = B.panels(B.LAYOUT, 'far', np.array([[4., 20., 3.]]), np.array([[.2, .2, .2]])); check(abs(float(g[0]) - .5) < .05 and abs(float(m[0]) - .5) < .05, 'a contact on the border of glass and mesh is half of each')
    own = dict(B.LAYOUT, far=[(0, 10, 0., 4.)]); c = one(HIGH, (4., 19.967, 1.2), (1, 10, 2), (.6, -6, 1.2), layout=own); check(c is not None and c['kind'] == 'fence', 'a court with its own walls: mesh where the usual court has glass')

    # floor and glass at once: two contacts, and which came first is not known
    r = np.array([4., 19.967, .033]); c = one(LOW, r, (1, 10, -6), (.75, -6.5, 4.)); con = None
    m = 22; back = [r.copy()]; v = np.array([1., 10., -6.]); h = f60 / 40
    for _ in range(m * 40 - 20): v = v - h * (B.G - B.DRAG * np.linalg.norm(v) * v); back.append(back[-1] - h * v)
    ahead, _ = fly(r + np.array([.75, -6.5, 4.]) * f60 / 2, (.75, -6.5, 4.), m, f60); con, *_ = tell(LOW, np.concatenate([np.array(back[::-1])[::40][:m], ahead]), f60); check([c['kind'] for c in con][:1] == ['floor'] and (len(con) == 2 and con[1]['kind'] == 'glass' and None in [c['link_p'] for c in con] or 'glass far' in con[0].get('maybe', {}) and con[0]['link_p'] < .9), f"the corner of floor and glass: two contacts, or the floor and what the wall may be: {[(c['kind'], c['link_p'], c.get('maybe')) for c in con]}")

    # windows: the same flight in two windows is one flight; the frame numbers and times of the second are its own
    n = 80; tr, told = fly((4.2, 11., 1.2), (.8, -5., 1.8), n, f60); clip, uv = clip_of(LOW, [tr], f60, YELLOW); look = X.Look(YELLOW, True); parts = []
    for a, b, lo, hi in ((0, 50, 0, 35), (20, n, 35, n)):
        Y, U, V, (x0, y0), _ = pictures(LOW, [tr], f60, YELLOW); c = X.Clip(3000 + np.arange(a, b) * f60, Y[a:b], U[a:b], V[a:b], x0, y0, (len(Y[0]), len(Y[0][0])), 200); fl, expo = X.track(c, LOW, X.candidates(c, look, LOW), look); parts.append((lo, hi, a, X.guided(c, LOW, fl, expo, look)))
    clock = X.Times(3000 + np.arange(n) * f60, x0, y0); fl = X.stitch(LOW, clock, parts); con, *_ = X.contacts(LOW, clock, fl); e = [math.hypot(p[0] + x0 - uv[0][k][0], p[1] + y0 - uv[0][k][1]) for f in fl for k, p in f['p'].items()]; check(len(fl) == len(told) + 1 and len(con) == len(told) and max(e) < 3 and abs(con[0]['t'] - 3000 - told[0][0]) < f60, f'{len(fl)} flights and {len(con)} contacts after two windows, worst place {max(e):.1f} px')

# ---------------------------------------------------------------- 5. cases that went wrong once, each named after what was seen
SKIN = (150, 116, 146)
if not only or only in 'other courts':
    tr, _ = fly((12.9, 11., 1.6), (.2, 4., 3.), 50, f60); (pos, *_), uv, there, _ = places_of(LOW, tr, f60, YELLOW); check(len(there) > 45 and not pos, f'other courts: a ball 2.9 m outside the side wall is not of this court ({len(pos)} places)')
    n = 30; tr, _ = fly((4.2, 5., 1.6), (2.4, -.3, 2.), n, f60); uv = np.array([LOW.project(tuple(p)) for p in tr]); D = LOW.f * B.BALL_D / 5; arm = lambda i: [(uv[i][0] + .9 * D, uv[i][1] + .9 * D, 1.3 * D, 3 * D, math.pi / 4, SKIN), (uv[i][0] - .2 * D, uv[i][1], 1.5 * D, 1.5 * D, .3, (60, 128, 128))]
    (pos, *_), *_ = places_of(LOW, tr, f60, YELLOW, under=arm); sure = [i for i in pos if pos[i]['conf'] >= .6]; check(not sure, f'other courts: a yellow grip that moves with the hand and the racket round it is no ball, even when it falls like one ({len(sure)} sure places)')

if not only or only in 'held':
    n0 = 14; n = 60; tr, _ = fly((4.2, 5., .8), (.4, .1, 4.4), n, f60); uv = np.array([LOW.project(tuple(p)) for p in tr]); D = LOW.f * B.BALL_D / 5; hand = lambda i: [] if i > n0 + 8 else [(uv[min(i, n0)][0] + 4, uv[min(i, n0)][1] + .62 * D, 1.1 * D, 1.6 * D, .2, SKIN), (uv[min(i, n0)][0] + .75 * D, uv[min(i, n0)][1] + 1.8 * D, 1.1 * D, 3 * D, 1.2, SKIN)]
    (pos, *_), *_ = places_of(LOW, tr, f60, YELLOW, under=hand); hold = [i for i in pos if i < n0 - 2]; free = [i for i in pos if i > n0 + 3]; check(len(free) > 24 and all(pos[i]['how'] != 'held' for i in free) and len(hold) > 5 and all(pos[i]['how'] == 'held' and pos[i]['conf'] <= X.HELD_CONF for i in hold), f"held: {len(hold)} places in the hand, marked {sorted({pos[i]['how'] for i in hold})}; {len(free)} in the air")
    clip, uv_ = clip_of(LOW, [tr[:9]], f60, YELLOW, under=hand); p = {i: (uv_[0][i][0] - clip.x0, uv_[0][i][1] - clip.y0, D, .9, .4, 0., 0., 0) for i in range(9)}; q = X.in_hand(clip, p, X.Look(YELLOW, True, floor=2.)); check(len(q) == len(set(q)), 'held: a short piece that is in the hand from both ends gives each frame once')

if not only or only in 'near ball':          # a ball close to the camera has more colour than the film's ball colour (learned from balls of every size), and the picture's edge cuts it
    n = 34; tr, _ = fly((3.9, 1.75, 1.45), (1.5, -.2, .1), n, f60); (pos, *_), uv, there, _ = places_of(LOW, tr, f60, (208, 48, 133), X.Look(YELLOW, True), back=(95, 150, 112)); D = LOW.f * B.BALL_D / 1.6
    got = [i for i in there if i in pos and off_by(pos[i], uv[i]) < 8]; low = [i for i in range(n) if uv[i][1] > 2160 - D / 2]; check(len(got) > .85 * len(there), f'near ball: {len(got)} of {len(there)} places of a ball of {D:.0f} px, {len(low)} of them cut by the lower edge or below it')

if not only or only in 'pale far ball':
    tr, _ = fly((4.95, 13., 2.4), (0., 3.5, 1.5), 36, f60); pale = (185, 124, 127); (pos, *_), uv, there, _ = places_of(LOW, tr, f60, pale, X.Look(YELLOW, True), back=(165, 129, 126)); got = [i for i in there if i in pos and off_by(pos[i], uv[i]) < 4]
    check(len(got) > .9 * len(there) and all(off_by(pos[i], uv[i]) < 8 for i in pos), f'pale far ball: {len(got)} of {len(there)} places, slow in the picture, before a bright court')
    tr = np.stack([np.linspace(3., 3.6, 45), np.full(45, 16.), .06 + .1 * abs(np.sin(np.arange(45) / 7))], 1); uv = np.array([LOW.project(tuple(p)) for p in tr]); leg = lambda i: [(uv[i][0], uv[i][1] - 22, 9, 30, math.pi / 2, SKIN)]; (pos, *_), *_ = places_of(LOW, tr, f60, pale, X.Look(YELLOW, True), back=(140, 128, 126), under=leg); check(not pos, f'pale far ball: a white shoe gives no place ({len(pos)})')

if not only or only in 'long streak':
    tr, _ = fly((2.2, 2.6, 1.2), (17., .5, 1.), 12, f60); uv = np.array([LOW.project(tuple(p)) for p in tr]); way = np.gradient(uv, axis=0); step = float(np.median(np.hypot(*way.T))); D = np.array([LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in tr]) + B.EDGE; e = np.random.default_rng(5).normal(0, .05, (12, 1)) * way
    F, why, _ = B.flight_test(LOW, np.arange(12) * f60, uv + e, D); check(not why, f'long streak: {step:.0f} px from frame to frame, its middle {F.rms:.1f} px off along the way: a flight ({why or "yes"})')

if not only or only in 'hand at the contact':          # the contact search puts the place on the hand beside the ball
    n = 30; tr, _ = fly((4.2, 11., 1.6), (.8, -5., 2.2), n, f60); hand = lambda i: [(LOW.project(tuple(tr[i]))[0] + 40, LOW.project(tuple(tr[i]))[1] + 6, 13, 0, 0, (135, 118, 150))] if i >= n - 2 else []; clip, uv = clip_of(LOW, [tr], f60, YELLOW, under=hand); D = LOW.f * B.BALL_D / 9 + 1; at = lambda i, dx=0, dy=0: (uv[0][i][0] - clip.x0 + dx, uv[0][i][1] - clip.y0 + dy, D, .8, .3, 0., 0.)
    f = dict(p={**{i: (*at(i), 0) for i in range(n - 2)}, n - 2: (*at(n - 2), 3), n - 1: (*at(n - 1, 40, 6), 3)}); X.ends_right(clip, f); check(max(f['p']) == n - 2, 'hand at the contact: the place on the skin goes, the place on the ball beside it stays')

if not only or only in 'one-frame gap':
    tr, _ = fly((4.2, 11., 1.6), (.8, -5., 2.2), 40, f60); (pos, *_), uv, there, _ = places_of(LOW, tr, f60, YELLOW, hide=(12, 20, 21, 28, 29, 30)); how = [pos[i]['how'] if i in pos else None for i in (12, 20, 21, 28, 29, 30)]
    check(how == ['bridged'] * 3 + [None] * 3 and all(off_by(pos[i], uv[i]) < 3 and pos[i]['conf'] < min(pos[11]['conf'], pos[22]['conf']) for i in (12, 20, 21)), f'one-frame gap: carried over by the flight, marked and less sure; a longer gap stays open {how}')

if not only or only in 'room':          # when the memory is full, and when the camera is not known
    rng = np.random.default_rng(0); new = lambda: (rng.integers(0, 255, (512, 512), np.uint8), rng.integers(0, 255, (256, 256), np.uint8), rng.integers(0, 255, (256, 256), np.uint8)); c = X.Clip(size=(512, 512), room=1); n = 0
    while c.add(n / 60, *new()): n += 1
    c.drop(1); check(c.add(9., *new()) and not c.add(9.1, *new()) and len(c.p) == n, f'room: {n} pictures fill it; one goes, one comes in, the next has no room and says so'); c.drop(len(c.p)); check(c.used == 0 and c.add(9.2, *new()), 'room: all pictures can be let go, and a new one comes in'); c.drop(1); check(not c.p, 'room: also when it was the only one')
    hole = lambda a, b: None if b > 1. and a < 1.5 else LOW; check([(round(a, 1), round(b, 1)) for a, b in X.stretches(hole, 0., 3.)] in ([(0., 1.), (1.5, 3.)], [(0., 1.), (1.6, 3.)]), f'room: a time without a camera is left out: {X.stretches(hole, 0., 3.)}')

if not only or only in 'middle colour':
    q = [(200., 128 - s, 128.) for s, n in ((15, 50), (38, 60), (55, 60), (66, 80)) for _ in range(n)]; sat = 128 - X.middle_colour(q, X.Look(YELLOW, True)).col[1]
    check(sat < 60, f'middle colour: a stretch with a near ball in good light does not set the colour of the whole film ({sat:.0f} of 15 to 66 steps from grey)')
    check(len(X.better([0] * 67, [0] * 400)) == 400 and len(X.better([0] * 90, [0] * 20)) == 90, 'middle colour: a ball learned in glare is grey, and the usual colour finds more: that one is taken; a white ball stays white')
    edge = float(X.Look((190.8, 106.2, 128.6), True).hue(np.array(111.), np.array(122.), .27)); check(edge > .5, f'middle colour: with a pale film colour the bluish edge of a near ball still belongs to the ball ({edge:.2f})')          # U, V measured at the edge of a ball of 46 px: at .3 its size came out as 35

if not only or only in 'long lob and corner':
    # a lob that is longer than the longest flight that one contact looks at
    tr, told = fly((4.5, 16., 1.), (0., -.5, 1.), 130, f60, [(.25, lambda P, V: (.1, -6.2, 8.1))]); con, *_ = tell(HIGH, tr, f60); c = near(con, told[1][0]); check(told[1][0] - .25 > 1.5 and c is not None and c['unseen_s'] < .02 and c['link_p'] is not None and c['link_p'] > .9, f"a lob of {told[1][0] - .25:.2f} s that is seen all the time: longest blind time {c and c['unseen_s']} s, link_p {c and c['link_p']}")
    # floor and glass at once: the glass is an end of the next stretch too
    r = np.array([4., 19.967, .033]); back = [r.copy()]; v = np.array([.5, 10., -5.]); h = f60 / 40
    for _ in range(40 * 40 - 20): v = v - h * (B.G - B.DRAG * np.linalg.norm(v) * v); back.append(back[-1] - h * v)
    ahead, _ = fly(r + np.array([.4, -6.5, 3.5]) * f60 / 2, (.4, -6.5, 3.5), 30, f60); con, *_ = tell(LOW, np.concatenate([np.array(back[::-1])[::40][:40], ahead]), f60, px=.4); check(con[0]['kind'] == 'floor' and con[0].get('pair') and all('glass far' != a for a, _ in con[0]['hides']), f"the glass of a contact with floor and glass does not hide once more in the stretch before it {con[0].get('hides')}")

if not only or only in 'free flight':
    say = lambda con: [(c['kind'], round(c['t'] - 3000, 2), c['conf'], c['link_p']) for c in con]
    tr, told = fly((4.2, 4., 1.5), (.6, 9., 9.), 100, f60); top = float(tr[:, 2].max()); q, _ = fly((4.2, 4., 1.5), (.6, 9., 9.), 100, f60, [(.8, lambda P, V: V + (.7, 1.6, .9))]); con, un, _ = tell(HIGH, q, f60); up = [c for c in con if abs(c['t'] - 3000.8) < .1]
    check(q[48, 2] > 3.5 and not any(c['conf'] >= .5 for c in up), f'free flight: a bend of 2 m/s {q[48, 2]:.1f} m high is no racket contact {say(up)}')
    q = np.array(tr); con, *_ = tell(HIGH, q[:90], f60, warp=lambda uv, D: (uv + np.where((np.arange(len(uv)) >= 40)[:, None], (5., 3.), 0.), np.where(np.arange(len(uv)) >= 40, .37 * D, D))); up = [c for c in con if abs(c['t'] - 3000 - 40 * f60) < .1]
    check(all(c['conf'] < .5 and (c['link_p'] or 0) < .9 for c in up), f'free flight: a size that jumps from 100 to 37 % in one frame, with a small step, is no sure contact {say(up)}')
    for vz in (1.8, 2.4):
        tr, told = fly((4., 7., 1.), (.4, 9., vz), 45, f60); k = int(np.argmin(abs(tr[:, 1] - 10))); con, *_ = tell(LOW, tr, f60, warp=lambda uv, D: (uv + np.where(abs(np.arange(len(uv)) - k)[:, None] < 4, (0., 3.5), 0.), D)); up = [c for c in con if abs(c['t'] - 3000 - k * f60) < .15]; check(tr[k, 2] > 1. and not any(c['conf'] >= .5 for c in up), f'free flight: the ball passes over the net, the band behind it pulls its places 3.5 px down for .12 s: nothing was touched {say(up)}')
    m = [(.7, lambda P, V: (-.5, -13., 4.))]; tr, _ = fly((3., 4., 1.), (1.5, 9., 3.), 75, f60, m); there_ = lambda s: [(4., 10.5), (1., 1.)]; away = lambda s: [(9., 1.), (1., 1.)]; a, b, c = (near(tell(HIGH, tr, f60, players=P)[0], .7) for P in (there_, away, None)); check(a and a['conf'] > .9 and a['reach_from'] == 'height and players' and (b is None or b['conf'] < .5) and c['conf'] > .9 and c['reach_from'] == 'height only' and c['gain'] > 100 and c['dv'] > 5 * c['dv_err'], f"free flight: a racket contact asks for a player's reach: {a and a['conf']} beside a player, {b and b['conf']} with nobody near, {c['conf']} when nobody told")

if not only or only in 'links':
    given = lambda c: c['link_p'] is not None
    # a flight that comes before the first contact and does not join on: it may not be dropped in silence
    a, _ = fly((4., 4., 1.5), (.5, 8., 2.5), 24, f60); b, _ = fly((5.5, 9.5, 2.4), (-1., -3., -1.), 24, f60, [(.2, lambda P, V: (5., 12., 4.))]); con, *_ = tell(LOW, np.concatenate([a, b]), f60); c = near(con, (24 + 12) * f60, .05); check(c is not None and not given(c) and 'no contact was found' in c['link_why'], f"links: two flights before the first contact, nothing found between them: not given, with the reason ({c and (c['link_p'], c.get('link_why'))})")

if not only or only in 'late cut':
    # the cut near the end of the places: none of the cuts that are tried is near enough in time
    k = np.r_[np.arange(10), 22, 23]; tr, _ = fly((4.2, 9., 1.6), (.8, -5., 2.2), 24, f60); uv = np.array([LOW.project(tuple(p)) for p in tr])[k]; D = np.array([LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in tr])[k] + B.EDGE; c = B.contact(LOW, k * f60, uv, D, 10, f60); check(c['cut'] == 10, 'late cut: two places after a gap of .2 s: a contact between them does not stop the program')

if not only or only in 'a ball behind the glass':
    # at the far end the depth is known to metres: that may not buy a step to the side. A second ball goes on 4 m beside the first from the next frame on
    a, _ = fly((3., 13.5, 1.6), (.4, 5., 2.4), 22, f60); b, _ = fly((3.5 + 4., 15.5, 1.7), (.2, 4., 1.5), 24, f60); q = [LOW.project(tuple(p)) for p in b]; d = [LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in b]; other = lambda i: [(*q[i - 22], d[i - 22], 0, 0, YELLOW)] if i >= 22 else []
    tr = np.concatenate([a, np.tile([5., 60., 1.75], (24, 1))]); (pos, con, *_), uv, *_ = places_of(LOW, tr, f60, YELLOW, under=other, box=(1500, 880, 2500, 1200)); ks = sorted(k for k in pos if pos[k]['conf'] > .5); step = max([math.hypot(pos[j]['u'] - pos[k]['u'], pos[j]['v'] - pos[k]['v']) for k, j in zip(ks, ks[1:]) if j - k < 4] or [0]); check(len(ks) > 15 and step < 100, f'a ball behind the glass: no step of {math.hypot(*(np.array(q[0]) - uv[21])):.0f} px to the side in one frame at the far end (largest step {step:.0f} px, {len(ks)} places)')
    # somebody who sits behind the far glass tosses a ball in his hands while the ball of the court is played, and hidden for half a second
    tr, told = fly((7., 6., 1.4), (.6, 14., 2.6), 95, f60, [(.93, lambda P, V: (-.4, -7.5, 3.2))]); hop = lambda i: .9 + 1.6 * (s := (i % 20) * f60) - 4.8 * s * s; sit = [(3.2 + .01 * math.sin(i / 7), 21.6, hop(i)) for i in range(95)]; lap = lambda i: [(*LOW.project(sit[i]), LOW.f * B.BALL_D / LOW.to_cam(sit[i])[2] + 1.6, 0, 0, YELLOW)]
    gone = range(48, 78); (pos, con, *_), uv, there, _ = places_of(LOW, tr, f60, YELLOW, hide=gone, under=lap, box=(1500, 640, 2700, 1500)); there = [i for i in there if i not in gone]
    lapped = [i for i in pos if pos[i]['conf'] > .5 and math.hypot(pos[i]['u'] - LOW.project(sit[i])[0], pos[i]['v'] - LOW.project(sit[i])[1]) < 12]; got = [i for i in there if i in pos and off_by(pos[i], uv[i]) < 6]; check(not lapped and not any(c['P'][0] < 5 for c in con) and len(got) > .8 * len(there), f"a ball behind the glass: a ball that is tossed up in somebody's lap there gets {len(lapped)} places and {sum(c['P'][0] < 5 for c in con)} contacts; the ball in play keeps {len(got)} of {len(there)}")
    # ... and the same when nobody sees the ball of the court for nearly a second: then no distance speaks against it
    tr, told = fly((7., 6., 1.4), (.6, 14., 2.6), 130, f60, [(.93, lambda P, V: (-.4, -7.5, 3.2)), (1.55, lambda P, V: (.4, 7., 4.))]); sit = [(3.2 + .01 * math.sin(i / 7), 21.6, hop(i)) for i in range(130)]; gone = range(40, 95); (pos, con, *_), uv, there, _ = places_of(LOW, tr, f60, YELLOW, hide=gone, under=lap, box=(1500, 640, 2700, 1500)); there = [i for i in there if i not in gone]
    lapped = [i for i in pos if pos[i]['conf'] > .5 and math.hypot(pos[i]['u'] - LOW.project(sit[i])[0], pos[i]['v'] - LOW.project(sit[i])[1]) < 12]; got = [i for i in there if i in pos and off_by(pos[i], uv[i]) < 6]; check(not lapped and not any(c['P'][0] < 5 for c in con) and len(got) > .8 * len(there), f"a ball behind the glass: also in a gap of {len(gone)} frames ({len(lapped)} places, {sum(c['P'][0] < 5 for c in con)} contacts); the ball in play keeps {len(got)} of {len(there)}")
    # a ball that leaves the court over the back wall in play is still the ball
    tr, told = fly((5., 9., 1.2), (.5, 11., 9.2), 150, f60); (pos, *_), uv, there, _ = places_of(LOW, tr, f60, YELLOW); far = [i for i in there if tr[i][1] > 20.5 and i * f60 < told[0][0]]; got = [i for i in far if i in pos and off_by(pos[i], uv[i]) < 6]; check(len(far) > 8 and len(got) > .8 * len(far), f'a ball behind the glass: a ball that flies out over the back wall is followed there ({len(got)} of {len(far)} places)')

if not only or only in 'hand at the end':          # ... and so does each other search
    n = 30; tr, _ = fly((4.2, 11., 1.6), (.8, -5., 2.2), n, f60); D = LOW.f * B.BALL_D / 9 + 1; told = {}
    for name, far in (('last', lambda i: i >= n - 2), ('first', lambda i: i < 2)):
        hand = lambda i: [(LOW.project(tuple(tr[i]))[0] + 40, LOW.project(tuple(tr[i]))[1] + 6, 13, 0, 0, (135, 118, 150))] if far(i) else []; clip, uv = clip_of(LOW, [tr], f60, YELLOW, under=hand); at = lambda i, dx=0, dy=0: (uv[0][i][0] - clip.x0 + dx, uv[0][i][1] - clip.y0 + dy, D, .8, .3, 0., 0.); end, by = (n - 1, n - 2) if name == 'last' else (0, 1); whole = {i: (*at(i), 0) for i in range(2, n - 2)}
        for how in (0, 1, 2, 3): f = dict(p={**whole, by: (*at(by), how), end: (*at(end, 40, 6), how)}); X.ends_right(clip, f); told[name, how] = end not in f['p'] and len(f['p']) == n - 3; g = dict(p={i: (*at(i), how) for i in range(n)}); X.ends_right(clip, g); told[name, how, 'right'] = len(g['p']) == n
        f = dict(p={**whole, by: (*at(by), 1), end: (*at(end, 40, 6), 1)}); X.ends_right(clip, f, LOW); told[name, 'the way does not lead to it'] = end not in f['p'] and len(f['p']) == n - 3
        if name == 'last': T = clip.T[n - 2] - .008; before = dict(p=whole, F=B.Flight(LOW, *X.spots_of(clip, whole))); few = dict(p={by: (*at(by), 3), end: (*at(end, 40, 6), 3)}, t_from=T); X.ends_right(clip, few, LOW, before); told['few after a contact'] = list(few['p']) == [by]
    clip, uv = clip_of(LOW, [tr], f60, YELLOW, hide=(n - 1,), under=lambda i: [(*LOW.project(tuple(tr[i])), 9, 0, 0, (135, 118, 150))] if i == n - 1 else []); f = dict(p={i: (uv[0][i][0] - clip.x0, uv[0][i][1] - clip.y0, D, .8, .3, 0., 0., 0) for i in range(n)}); X.ends_right(clip, f, LOW); told['no colour, but on its way'] = len(f['p']) == n
    check(all(told.values()), f'hand at the end: whatever search put the place on the skin, it goes, also from a flight of two places after a contact; the places on the ball stay {[k for k, v in told.items() if not v]}')

if not only or only in 'the tape of the net':
    # the ball passes the net, and before the white tape its place is pulled towards it: (start, speed, frames, pull in px, frames of the pull from the net on)
    W = json.loads('{"f": 1656.0, "C": [5.0, 0.1, 1.75]}'); say = lambda con: [(c['kind'], round(c['t'] - 3000, 2), c['conf'], c['dv']) for c in con]; bad = []; found = 0
    for q, (P, V, n, pull, lo, hi) in enumerate([((4., 6.5, .75), (.5, 10., 2.7), 48, 7., -8, 0), ((4., 6.5, .85), (.5, 10., 2.7), 48, 8., -8, 0), ((3., 7., .95), (3., 9., 2.2), 46, 7., -5, 5), ((3.5, 7.5, .92), (1., 7.5, 2.1), 50, 7., -6, 6), ((6., 6., .8), (-.5, 9., 3.1), 48, 9., -9, 1), ((5.5, 6., .9), (.5, 8., 3.2), 54, -8., -9, 0)]):
        tr, told = fly(P, V, n, f60); k = int(np.argmin(abs(tr[:, 1] - 10)))
        for s in range(4): con, *_ = tell(LOW, tr, f60, px=.4, seed=s, warp=lambda uv, D: (uv + np.where((np.arange(n) >= k + lo) & (np.arange(n) <= k + hi), 1., 0.)[:, None] * (0., pull), D)); bad += [say([c]) for c in con if c['kind'] in ('net', 'racket') and c['conf'] >= .5]
    check(not bad, f'the tape of the net: 24 balls that only pass before it, pulled by 7 to 9 px: no net or racket contact {bad[:3]} ({len(bad)})')
    # a ball that clips the tape and goes on slower and higher has touched it
    for q in range(12):
        x = 2.5 + q * .45; T = 3.6 / (7 + q % 4 * 2); V = (.4 * (q % 3 - 1), 3.6 / T, (.9 - .8) / T + 4.905 * T); tr, told = fly((x, 6.4, .8), V, int((T + .3) / f60), f60, [(T, lambda P, V: (V[0], .6 * V[1], V[2] * .5 + 2.))]); con, *_ = tell(LOW, tr, f60, px=.4, seed=q); c = near(con, T, .05); found += c is not None and c['kind'] == 'net' and c['conf'] >= .8
    check(found >= 10, f'the tape of the net: a ball that clips it is still told as a net contact ({found} of 12)')

if not only or only in 'a bounce that must not be lost':
    # six places behind the net, then a player stands before the ball for .28 s: the six do not say to some px where the ball is at the bounce
    got = 0
    for q in range(24):
        tr, told = fly((1.9 + .2 * (q % 5), 10.1, .95), (-3.5 + .4 * (q % 4), -12.2 + .3 * (q % 3), -1.6), 36, f60); con, *_ = tell(LOW, tr, f60, px=.5, seed=q, hide=range(6, 23)); c = near(con, told[0][0], .05); got += c is not None and c['kind'] == 'floor'
    check(got >= 20, f'a bounce that must not be lost: six places before it and a long gap ({got} of 24)')
    # three places after the bounce, four frames without the ball, then the rest of the same flight; and three places that are not of that flight
    for off in (0., 25.):
        tr, told = fly((7., 11.5, .7), (2.5, 9., 1.6), 60, f60); b = told[0][0]; k = int(b / f60) + 1; rng = np.random.default_rng(3); uv = np.array([LOW.project(tuple(p)) for p in tr]) + rng.normal(0, .4, (60, 2)); uv[k:k + 3, 1] -= off; D = np.array([LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in tr]) + B.EDGE; clock = X.Times(3000 + np.arange(60) * f60, 0, 0); end = next((int(t / f60) for t, *_ in told[1:]), 60); fl = []
        for ks, more in ((range(k), dict(turn=('floor', b, {}, 1.))), (range(k, k + 3), dict(t_from=b)), (range(k + 6, end), {})): r = {i: (*uv[i], D[i], .9, .5, 0., 0., 3 if 't_from' in more else 0) for i in ks}; fl.append(dict(p=r, ks=sorted(r), F=B.Flight(LOW, *X.spots_of(clock, r)) if len(r) > 3 else None, ok=True, odds=5., **more))
        con, *_ = X.contacts(LOW, clock, X.join(LOW, clock, [dict(f) for f in fl])); c = near(con, b); one = len(X.join(LOW, clock, [dict(f) for f in fl])) == 2
        if off: check(not one, 'a bounce that must not be lost: places that are not on the next flight stay out of it')
        else: check(one and c is not None and c['kind'] == 'floor' and c['conf'] > .9, f"a bounce that must not be lost: three places after it, four frames without the ball, then the same flight: {c and (c['kind'], c['conf'])}")
    # the ball falls out of a player's hand, far away: the run of places starts on the hand
    got = 0
    for q in range(12):
        n = 6 + q % 2; tr, _ = fly((4. + .1 * q, 17.5, 1.05 + .02 * (q % 3)), (-.3, .8, -1.9), n, f60); ball = np.array([LOW.project(tuple(p)) for p in tr]); hand = ball[0] + np.array([(12., -27.), (7., -18.), (8., -17.), (0., -3.), (1., -2.)]); rng = np.random.default_rng(q); uv = np.concatenate([hand, ball]) + rng.normal(0, .5, (n + 5, 2)); clock = X.Times(3000 + np.arange(n + 5) * f60, 0, 0)
        run = {i: (*uv[i], 6.4, .8, .4, 0., 0., 0) for i in range(n + 5)}; got += any(f['F'] is not None and f['ok'] and sum(k >= 5 for k in f['ks']) >= 6 and sum(k < 3 for k in f['ks']) == 0 for f in X.flights_of(LOW, clock, run))
    check(got >= 10, f'a bounce that must not be lost: the ball falls out of a far hand, and the places on the hand are cut off ({got} of 12)')
    # a hit far away: one single flight through both sides can run off to the camera, with a small chi-square. That explains nothing
    low = []
    for P0, V0, V1, T, n in (((4.22, 14.13, .32), (-.77, 10.7, 3.4), (1.57, -10.64, 4.88), .19, 38), ((7.21, 12.75, .69), (.75, 6.82, 1.4), (-1.11, -13.33, 3.09), .382, 41), ((8.06, 12.27, .29), (-.94, 9.7, 2.63), (-2.49, -5.52, 4.1), .248, 43), ((2.8, 13.21, .36), (-.95, 7.81, 1.76), (.17, -5.67, 3.76), .347, 43), ((4.16, 12.81, .44), (-1.19, 6.39, 1.17), (-2.38, -9.35, 2.36), .215, 33), ((6.24, 14.72, .4), (1.45, 8.59, 2.64), (-1.09, -10.21, 4.63), .196, 36)):
        tr, _ = fly(P0, V0, n, f60, [(T, lambda P, V: V1)])
        for q in range(6): c = next((c for c in tell(LOW, tr, f60, px=.5, seed=q)[0] if abs(c['t'] - 3000 - T) < .04), None); low += [] if c and c['kind'] == 'racket' and c['conf'] > .9 else [(T, q, c and (c['kind'], c['conf'], c['gain']))]
    check(len(low) <= 6, f'a bounce that must not be lost: the hit after it is told too, also when a fit runs off ({36 - len(low)} of 36) {low[:3]}')

if not only or only in 'all the way before the tape':
    # the same for every frame in which the ball stands before the tape: a pull that long looks like a change of speed far over its error
    bad = []; tape = LOW.project((5., 10., .87))[1]
    for q in (9, 20, 44, 77, 108, 124, 132, 157, 181, 187, 226, 250):
        rng = np.random.default_rng(q); y0 = rng.uniform(5.5, 7.5); vy = rng.uniform(7, 12); z0 = rng.uniform(.6, 1.); T = (10 - y0) / vy; tr, _ = fly((rng.uniform(3, 7), y0, z0), (rng.uniform(-2, 2), vy, (rng.uniform(1., 1.2) - z0) / T + 4.905 * T), int((T + .35) / f60), f60); pull = float(rng.choice([-1, 1]) * rng.uniform(7, 10))
        con, *_ = tell(LOW, tr, f60, px=.4, seed=q, warp=lambda uv, D: (uv + (abs(uv[:, 1] - tape) < D / 2 + 8)[:, None] * (0., pull), D)); bad += [(q, c['kind'], c['conf'], c['dv'], c['dv_err']) for c in con if c['kind'] in ('net', 'racket') and c['conf'] >= .5]
    check(not bad, f'all the way before the tape: no net or racket contact for 12 balls that only pass ({len(bad)}: {bad[:3]})')

if not only or only in 'the error of the change':
    # a ball comes back from the far glass, along the line of sight: how far off is its change of speed, against dv_err?
    r = np.array([5., 19.967, 2.]); v = np.array([.5, 10., 2.]); out = np.array([.44, -7., 1.76]); true = float(np.linalg.norm(out - v)); back = [r.copy()]; h = f60 / 40; off = []
    for _ in range(30 * 40 - 20): v = v - h * (B.G - B.DRAG * np.linalg.norm(v) * v); back.append(back[-1] - h * v)
    tr = np.concatenate([np.array(back[::-1])[::40][:30], fly(r + out * f60 / 2, out, 30, f60)[0]]); uv = np.array([LOW.project(tuple(p)) for p in tr]); D = np.array([LOW.f * B.BALL_D / LOW.to_cam(tuple(p))[2] for p in tr]) + B.EDGE; t = np.arange(60) * f60; d = abs(t[:, None] - t[None]); g = B.noise(D); Q = np.linalg.cholesky(g[:, None] * g[None] * np.exp(-d / B.TAU) + (B.SLOW * 3840) ** 2 * np.exp(-.5 * (d / B.SLOW_T) ** 2) + 1e-6 * np.eye(60))
    for s in range(60): rng = np.random.default_rng(s); w = uv + Q @ rng.normal(0, 1, (60, 2)); D_ = (D - B.EDGE) * (1 + rng.normal(0, .08)) + B.EDGE; e = B.bend(LOW, B.Flight(LOW, t[:30], w[:30], D_[:30]), B.Flight(LOW, t[30:], w[30:], D_[30:]), 29.5 * f60); off.append((e['dv'] - true) / e['dv_err'])
    check(np.mean(np.abs(off) > 2) <= .08 and np.std(off) < 1.2, f'the error of the change: along the line of sight {np.mean(np.abs(off) > 2):.0%} of 60 are more than two of their errors off (spread {np.std(off):.2f} errors)')

if not only or only in 'out of the picture':
    # the ball leaves the picture at the top for one, two or three frames and comes back: no place out there, and no bridge over it
    up = cam_at(1660., (5., .1, 1.75), 0., 0.); told = []
    for want in (1, 2):
        for z0 in np.linspace(2.6, 4.4, 1801):
            tr, _ = fly((4.5, 6., z0), (.3, 0., 6.), 60, f60); uv = np.array([up.project(tuple(p)) for p in tr]); gone = [i for i in range(60) if uv[i][1] < 0]
            if len(gone) == want: break
        D = np.array([up.f * B.BALL_D / up.to_cam(tuple(p))[2] for p in tr]) + B.EDGE; clock = X.Times(3000 + np.arange(60) * f60, 0, 0)
        for hide in (gone, [20], []): run = {i: (*uv[i], D[i], .9, .5, 0., 0., 0) for i in range(60) if i not in hide and (i not in gone or not hide)}; pos = X.places(up, clock, [dict(p=run, ks=sorted(run), F=B.Flight(up, *X.spots_of(clock, run)), ok=True, odds=5.)]); told.append((len(gone) == want and 5 < gone[0] < 55, [(i, pos[i]['how'], round(pos[i]['v'], 1)) for i in gone if i in pos], hide != [20] or pos[20]['how'] == 'bridged'))
    check(all(a and not b and c for a, b, c in told), f'out of the picture: no place over the upper edge, and a gap inside the picture is still bridged {told}')

if not only or only in 'a step in the places':
    # something behind the ball pulls its place by 3 to 9 px from one moment on: the way seems to change, the speed does not, against its own error
    bad = []
    for q in (16, 40, 55, 87, 101, 153, 176, 183, 199, 211, 239, 247, 275, 283, 331, 341, 363, 391):
        rng = np.random.default_rng(q); far = q % 2; tr, told = fly((rng.uniform(2, 8), rng.uniform(12, 14) if far else rng.uniform(3, 6), rng.uniform(1, 1.6)), (rng.uniform(-2, 2), rng.uniform(3, 8) * (1 if q % 4 < 2 else -.6), rng.uniform(2, 5)), 44, f60)
        tr = np.array([p for p in (tr[:int(told[0][0] / f60)] if told else tr) if p[1] > 1]); n = len(tr); k = int(rng.integers(8, n - 6)); m = int(rng.integers(3, n - k + 1)); d = rng.normal(0, 1, 2); d *= rng.uniform(3, 9) / np.hypot(*d); w = np.zeros(n); w[k:k + m] = np.linspace(0, 1, m) if rng.random() < .5 else 1.
        con, *_ = tell(LOW, tr, f60, px=.4, seed=q, warp=lambda uv, D: (uv + w[:, None] * d, D)); bad += [(q, c['kind'], c['conf'], c['dv'], c['dv_err']) for c in con if c['kind'] in ('net', 'racket') and c['conf'] >= .5]
    check(not bad, f'a step in the places: 18 free flights with a pull of 3 to 9 px in them get no net or racket contact ({len(bad)}: {bad[:3]})')

if not only or only in 'trials':          # link_p says what trials with a known answer support, and no more
    def flight(P, V, n, cam=HIGH, skip=()): k = [i for i in range(n) if i not in skip]; tr, _ = fly(P, V, n, f60); return B.Flight(cam, np.array(k) * f60, np.array([cam.project(tuple(tr[i])) for i in k]), np.array([cam.f * B.BALL_D / cam.to_cam(tuple(tr[i]))[2] for i in k]) + B.EDGE)
    F = flight((4., 6., 3.4), (.5, 5., 5.), 50); r = B.hidden(F, 0, 49 * f60); check(.996 < r['link_p'] <= B.LINK_TOP < .998, f"trials: the best stretch there is gets {r['link_p']:.4f}: under what the trials support ({B.LINK_TOP}) and near it")
    for what, F, tc in (('6 places', flight((4., 6., 3.4), (.5, 5., 5.), 6), 5 * f60), ('.25 s without the ball', flight((4., 6., 3.4), (.5, 5., 5.), 50, skip=range(20, 34)), 49 * f60)): p = B.hidden(F, 0, tc)['link_p']; check(p <= B.LINK_OUT, f'trials: {what}: no trial was there, so link_p stays low: {p:.4f}')
    # which way does the ball go at the wall? only a ball that flies at it can hit it
    at, off = flight((4., 17.6, 1.2), (.2, 9., 1.), 16), flight((4., 19.8, 1.2), (.2, -9., 1.), 16); a, b = (B.hidden(F, 0, 15 * f60)['odds'].get('glass far', 0.) for F in (at, off)); check(a > 100 * b, f'trials: a hidden contact with the far glass: {a:.5f} when the ball flies at it, {b:.7f} when it flies away')

# ---------------------------------------------------------------- 6. the program itself, on a small film
if not only or only in 'program':
    ff = next((p for p in ('/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg', '/opt/homebrew/bin/ffmpeg', '/usr/bin/ffmpeg') if os.path.exists(p)), 'ffmpeg'); small = cam_at(553., (5., .1, 1.75), 0., -.5, (1280, 720)); n = 60; tr, told = fly((4.2, 9., 1.2), (.8, -5., 1.8), n, f30); W, H = map(int, small.size)
    with tempfile.TemporaryDirectory() as d:
        d = os.path.join(d, 'a folder'); os.mkdir(d); hide = (8, 12, 13, 14, 15); Y, U, V, _, uv = pictures(small, [tr], f30, SDR, back=(90, 160, 110), box=(0, 0, W, H), hide=hide); mov, court, out = (os.path.join(d, x) for x in ('film one.mp4', 'court.json', 'ball.json'))
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{W}x{H}', '-r', '30000/1001', '-i', '-', '-c:v', 'libx264', '-crf', '12', '-vf', 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709', mov], input=b''.join(a.tobytes() + b.tobytes() + c.tobytes() for a, b, c in zip(Y, U, V)), check=True)
        with open(court, 'w') as fh: json.dump(dict(accuracy='exact', camera=dict(f=small.f, C=[5., .1, 1.75], ypr=[0., -.5, 0.], k1=0., size=[W, H])), fh)
        lock = os.path.join(d, 'lock one.sh'); held = os.path.join(d, 'held')
        with open(lock, 'w') as fh: fh.write(f'#!/bin/bash\necho x >> "{held}"\n"$@"\n')
        os.chmod(lock, 0o755); say = io.StringIO()
        with contextlib.redirect_stdout(say): X.main(['--film', mov, '--court', court, '--out', out, '--spans=-0.2-2.5', '--ffmpeg', f'"{lock}" "{ff}"'])
        with open(out) as fh: r = json.load(fh)
        s = r['spans'][0]; e = [math.hypot(p['u'] - uv[0][int(round(p['t'] / f30))][0], p['v'] - uv[0][int(round(p['t'] / f30))][1]) for p in s['frames']]; seen = sum(0 < q[0] < W and 0 < q[1] < H for q in uv[0])
        check(r['film']['width'] == W and r['film']['transfer'] == 'bt709' and r['ball']['source'] == 'learned', f"the program reads the film ({r['film']}) and learns the ball {r['ball']['yuv']}"); check(len(e) > .8 * seen and max(e) < 4, f"the program: {len(e)} of {seen} places, worst {max(e or [99]):.1f} px"); k = [c['kind'] for c in s['contacts']]; check(k == ['floor'] * len(told), f'the program: contacts {k} (true: {len(told)} times the floor)'); check(os.path.exists(held), 'ffmpeg and ffprobe went through the lock, with spaces in every path')
        got = {int(round(p['t'] / f30)): p for p in s['frames']}; blind = lambda i: any(a < i * f30 - .001 and i * f30 + .001 < b for a, b in s['unseen']); check(got.get(8, {}).get('how') == 'bridged' and not blind(8) and all(i not in got and blind(i) for i in (13, 14)), f"the program: one hidden frame is bridged, a longer gap is in 'unseen' {[[round(x, 2) for x in q] for q in s['unseen']]}"); check(all(blind(i) for i in range(60) if i not in got and 0 < i < 59 and not any(i * f30 > b for b in [2.])), 'the program: every frame without a place is in unseen')
        film = X.Film(mov, [ff]); r = X.run_span(film, lambda a, b: None if b > .5 and a < .8 else small, 0., 1.9, X.Look(SDR, True)); check(r['no_camera'] and all(any(a - 1e-6 <= x and y <= b + 1e-6 for a, b in r['unseen']) for x, y in r['no_camera']) and not any(.55 < p['t'] < .75 for p in r['frames']) and any(p['t'] < .45 for p in r["frames"]) and any(p["t"] > .95 for p in r['frames']), f"the program: a time without a camera is told and never bridged {r['no_camera']}")
        bare = os.path.join(d, 'bare.mp4'); subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=gray:s={W}x{H}:r=30000/1001:d=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', bare], check=True); film = X.Film(bare, [ff]); look, said = X.learn(film, lambda a, b: small, [(0., 1.8)]); check(not look.learned and said['source'].startswith('assumed') and 'guess' in said['warning'], f"the program: no ball to learn from: {said['source']}, with a warning")
        def broken(text):
            p = os.path.join(d, 'bad ffmpeg');
            with open(p, 'w') as fh: fh.write(text)
            os.chmod(p, 0o755); film = X.Film(mov, [ff]); film.ff = [p]; x, y, w, h = X.strip_of(small); c = X.Clip(x0=x, y0=y, size=(h, w), room=200)
            try: film.read(c, 0., 1.9, (x, y, w, h)); return ''
            except RuntimeError as err: return str(err)
        x, y, w, h = X.strip_of(small); check('broke off' in broken(f'#!/bin/bash\n"{ff}" "$@" | head -c {w * h * 3 // 2 * 5 + 100}\n'), 'a film that breaks off inside a picture is an error'); check('failed' in broken(f'#!/bin/bash\n"{ff}" "$@"\nexit 3\n'), 'an ffmpeg that fails at the end is an error'); check('no pictures after' in broken(f'#!/bin/bash\n"{ff}" "$@" | head -c {w * h * 3 // 2 * 5}\n'), 'a film that ends too early is an error')
        try: X.main(['--film', mov, '--court', court, '--out', out, '--spans', '100-102', '--ffmpeg', f'"{ff}"']); ok = False
        except SystemExit as err: ok = 'outside the film' in str(err)
        check(ok, 'a span after the end of the film is refused')

print('\n' + ('FAILED: ' + '; '.join(fails) if fails else 'all passed')); sys.exit(bool(fails))
