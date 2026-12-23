#!/usr/bin/env python3
"""Tests for ball_exact.py. Drawn pictures only, no film: python test_ball_exact.py"""
import math, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ball_exact as B
from ball_3d import Camera3D

fails = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok: fails.append(what)


cam = Camera3D(1660.0, (5.0, 0.1, 1.75), [math.radians(a) for a in (0.0, -0.5, 0.0)], 0.0, (3840, 2160))
DT = 1 / 59.94; X0, Y0, W, H = 1300, 900, 1000, 700


def fly(P, V, n, floor=True):
    """A ball with gravity and drag, small steps; a floor bounce. Returns places at each frame and the bounce times."""
    P, V = np.array(P, float), np.array(V, float); out = []; hits = []; h = DT / 40; t = 0.
    for i in range(n):
        out.append(P.copy())
        for _ in range(40):
            V = V + h * (np.array([0, 0, -9.81]) - B.DRAG * np.linalg.norm(V) * V); P = P + h * V; t += h
            if floor and P[2] < B.BALL_D / 2 and V[2] < 0: V = V * np.array([.85, .85, -.75]); hits.append(t)
    return np.array(out), hits


def film(tracks, n, hide=()):
    """Pictures of the balls (yellow) before a blue court with a pale board; each ball is drawn out by its speed."""
    rng = np.random.default_rng(1); Y = np.full((n, H, W), 110, np.float32); U = np.full((n, H // 2, W // 2), 150, np.float32); V = np.full((n, H // 2, W // 2), 118, np.float32)
    Y[:, :150] = 60; U[:, :75] = 126; V[:, :75] = 128; uv = []
    yy, xx = np.mgrid[0:H, 0:W]
    for tr in tracks:
        q = np.array([cam.project(tuple(p)) for p in tr]); z = np.array([cam.to_cam(tuple(p))[2] for p in tr]); uv.append(q)
        for i in range(n):
            if i in hide: continue
            v = (q[min(i + 1, n - 1)] - q[max(i - 1, 0)]) / max(1, min(i + 1, n - 1) - max(i - 1, 0)) * .3; D = cam.f * B.BALL_D / z[i]; L = np.hypot(*v); a = math.atan2(v[1], v[0]); x, y = q[i] - (X0, Y0)
            dx, dy = xx - x, yy - y; al = dx * math.cos(a) + dy * math.sin(a); ac = dy * math.cos(a) - dx * math.sin(a); m = np.clip(.5 - (np.hypot(np.maximum(abs(al) - L / 2, 0), ac) - D / 2), 0, 1)
            Y[i] += m * (205 - Y[i]); c = m.reshape(H // 2, 2, W // 2, 2).mean((1, 3)); U[i] += c * (98 - U[i]); V[i] += c * (127 - V[i])
    N = lambda a, s: np.clip(a + rng.normal(0, s, a.shape), 0, 255).astype(np.uint8)
    return B.Clip(3000 + np.arange(n) * DT, N(Y, 1.5), N(U, .7), N(V, .7), X0, Y0), uv


# 1. one shape
T, M = B.capsule(10, 0, 0); check(abs(T.sum() - math.pi * 25) < 4 and M.sum() > T.sum(), 'a disc has the area of the ball, and a rim round it')
T, _ = B.capsule(10, 12, 0); check(abs(T.sum() - math.pi * 25 - 120) < 6, 'a streak is the disc drawn out')
check(B.reach(10) > 100 and B.reach(10) < 160, 'a 10 px ball can go about 140 px in a frame')

# 2. a flight, a floor bounce, a flight: the whole chain; a second ball is carried along at a steady speed (a pocket)
n = 80; tr, hits = fly((4.2, 11.0, 1.2), (.8, -5.0, 1.8), n); pocket = np.stack([7.0 - .02 * np.arange(n), np.full(n, 6.0), np.full(n, .8)], 1)
clip, uv = film([tr, pocket], n); pos, con, lost, fl = B.find(clip, cam)
e = np.array([np.hypot(pos[i]['u'] - uv[0][i][0], pos[i]['v'] - uv[0][i][1]) if i in pos else np.nan for i in range(n)])
check(np.isfinite(e).mean() > .95, f'the ball is found in {100 * np.isfinite(e).mean():.0f} % of the frames'); check(np.nanmedian(e) < .5 and np.nanmax(e) < 3, f'within a pixel: median {np.nanmedian(e):.2f}, worst {np.nanmax(e):.2f} px')
check(all(np.hypot(p['u'] - uv[1][i][0], p['v'] - uv[1][i][1]) > 20 for i, p in pos.items()), 'the ball in the pocket is never the answer')
fl_ = [c for c in con if c['kind'] == 'floor']; check(len(con) == 1 and len(fl_) == 1, f"one contact, the floor: {[c['kind'] for c in con]}")
if fl_:
    c = fl_[0]; true = tr[int(round(hits[0] / DT))]; check(abs(c['t'] - 3000 - hits[0]) < DT, f"bounce time {1000 * (c['t'] - 3000 - hits[0]):.1f} ms off"); check(math.hypot(c['P'][0] - true[0], c['P'][1] - true[1]) < .15 and c['kind_p'] > .7, f"bounce place {c['P'][:2]} (true {true[:2].round(2)})")

# 3. hidden frames: filled by nothing, never by a guess
hide = range(20, 32); clip, uv = film([tr], n, hide); pos, con, lost, fl = B.find(clip, cam); check(not any(i in pos for i in hide), 'a hidden ball gives no place'); check(all(np.hypot(pos[i]['u'] - uv[0][i][0], pos[i]['v'] - uv[0][i][1]) < 3 for i in pos), 'and no wrong place beside the gap')

# 4. no ball at all
clip, _ = film([], 60); pos, con, lost, fl = B.find(clip, cam); check(not pos and not con, 'an empty court gives nothing')

# 5. gravity tells a ball from a carried thing
t = np.arange(30) * DT; q = np.array([cam.project(tuple(p)) for p in tr[:30]]); D = np.array([cam.f * B.BALL_D / cam.to_cam(tuple(p))[2] for p in tr[:30]]) + B.EDGE; a, sd, F = B.pull(cam, t, q, D); check(-16 < a < -5 and F.rms < .5, f'a flight falls: {a:.1f} m/s2')
q = np.array([cam.project(tuple(p)) for p in pocket[:30]]); a, sd, F = B.pull(cam, t, q, np.full(30, cam.f * B.BALL_D / 5.9 + B.EDGE)); check(abs(a) < 3, f'a carried ball does not: {a:.1f} m/s2')

# 6. kinds, from place and speeds
top = lambda P, a, b: max(B.kinds(np.array(P, float), np.array(a, float), np.array(b, float)).items(), key=lambda z: z[1])[0]
check(top((4, 5, .05), (1, -10, -5), (.8, -8.5, 3.7)) == 'floor', 'floor'); check(top((4, 19.8, 1.2), (1, 10, -2), (.9, -7, -1.8)) == 'glass far', 'back glass'); check(top((4, 12, 1.2), (1, 10, -2), (-3, -18, 2)) == 'racket', 'racket')
check(top((4, 19.5, .1), (1, 10, -5), (.8, -6, 3.2)) == 'floor+glass far', 'the corner of floor and glass is two contacts')

# 7. windows: the same flight seen by two windows is one flight, and one bounce is told once
clip, uv = film([tr], n); fa = B.guided(clip, cam, *B.track(clip, cam, B.candidates(clip))); clock = B.Times(clip.pts, X0, Y0); st = B.stitch(cam, clock, [(0, 25, 0, fa), (25, n, 0, fa)]); con, _ = B.contacts(cam, clock, st)
check(len(st) == 2 and len(con) == 1, f'{len(st)} flights and {len(con)} contact after two windows')
x, y, w, h = B.strip_of(cam); check(x == 0 and w == 3840 and y + h == 2160 and 400 < y < 800, f'the worked strip starts at row {y}')
print('\n' + ('FAILED: ' + ', '.join(fails) if fails else 'all passed')); sys.exit(bool(fails))
