"""Tests of fireball.py (the ball on fire, FIRE_BALL=1 in render.py). usage: python3 test_fireball.py"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fireball as fb

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


try:
    import cv2  # noqa: F401
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False


def frame(h=1920, w=1080, seed=1):
    """A busy picture (noise on a court-grey ramp), the size of the tall reel at scale 1."""
    rng = np.random.default_rng(seed)
    base = np.linspace(60, 150, h, dtype=np.float32)[:, None, None]
    return np.clip(base + rng.normal(0, 18, (h, w, 3)), 0, 255).astype(np.uint8)


TRAIL = [(1.0 - k / 6.0, 400.0 + 22.0 * k, 900.0 - 6.0 * k) for k in range(7)]       # oldest -> newest, head (532, 864)

if HAS_CV2:
    # 1. an empty or a one-point trail leaves the frame untouched
    f0 = frame(); f = f0.copy()
    check(fb.draw_fireball(f, [], scale=1.0, seed=3) is f and np.array_equal(f, f0), 'empty trail must not change the frame')
    f = f0.copy(); fb.draw_fireball(f, [(0.0, 500.0, 900.0)], scale=1.0, seed=3)
    check(np.array_equal(f, f0), 'one point must not change the frame')
    f = f0.copy(); fb.draw_fireball(f, TRAIL, scale=1.0, seed=3, strength=0.0)
    check(np.array_equal(f, f0), 'zero strength must not change the frame')
    f = f0.copy(); fb.draw_fireball(f, [(0.5, np.nan, 3.0), (0.0, 500.0, 900.0)], scale=1.0, seed=3)
    check(np.array_equal(f, f0), 'a NaN point leaves too few points: no change')

    # 2. drawing changes pixels at the ball, warm and bright, and only inside a small ROI
    f = f0.copy(); fb.draw_fireball(f, TRAIL, scale=1.0, seed=3)
    d = np.abs(f.astype(int) - f0.astype(int)).sum(axis=2)
    ys, xs = np.nonzero(d)
    check(len(xs) > 200, f'the fire must change pixels: {len(xs)}')
    check(d[864, 532] > 0, 'the head pixel must change')
    hx = f[860:869, 528:537].astype(int)
    check(hx.mean() > 200, f'the core is hot (bright): {hx.mean():.0f}')
    mid = f[872:880, 470:478].astype(int).reshape(-1, 3).mean(axis=0)       # along the rising tail: red channel above blue
    check(mid[2] > mid[0] + 40, f'the tail is warm (red over blue): {mid}')
    check(xs.min() > 300 and xs.max() < 700 and ys.min() > 760 and ys.max() < 1000, f'changes stay in a small ROI: x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()}')
    check(not d[:700].any() and not d[1100:].any() and not d[:, :250].any(), 'nothing changes far from the trail')

    # 2b. clip_y keeps glow & embers strictly inside the tall court picture (never bleeding into blurred top band)
    top_tr = [(1.0 - k / 4.0, 460.0 + 18.0 * k, 430.0) for k in range(5)]
    f_cl = f0.copy(); fb.draw_fireball(f_cl, top_tr, scale=1.2, seed=5, clip_y=(420, 1500))
    d_cl = np.abs(f_cl.astype(int) - f0.astype(int)).sum(axis=2)
    check(not d_cl[:420].any() and d_cl[425:440, 480:540].any(), 'clip_y must prevent glow spilling into blurred top border')

    # 3. deterministic for the same seed; the flicker changes with the seed
    fa = f0.copy(); fb.draw_fireball(fa, TRAIL, scale=1.5, seed=1234)
    fb2 = f0.copy(); fb.draw_fireball(fb2, TRAIL, scale=1.5, seed=1234)
    fc = f0.copy(); fb.draw_fireball(fc, TRAIL, scale=1.5, seed=1235)
    check(np.array_equal(fa, fb2), 'same seed -> identical pixels')
    check(not np.array_equal(fa, fc), 'another seed -> another flicker')

check(fb.seed_of(64.8) == fb.seed_of(64.8) and fb.seed_of(64.8) != fb.seed_of(64.8 + 1 / 30.0), 'seed_of follows the frame time')

if HAS_CV2:
    # 4. off-frame points are safe
    for tr in ([(1.0, -500.0, -500.0), (0.0, -400.0, -450.0)],
               [(1.0, 5000.0, 9000.0), (0.0, 5100.0, 9100.0)],
               [(1.0, -50.0, 900.0), (0.5, 20.0, 905.0), (0.0, 60.0, 910.0)],          # crosses the left edge
               [(1.0, 1070.0, 1910.0), (0.0, 1200.0, 2000.0)],                          # leaves at the bottom right
               [(1.0, 300.0, 300.0), (0.0, 300.0, 300.0)]):                             # no motion at all
        f = f0.copy()
        out = fb.draw_fireball(f, tr, scale=2.0, seed=7)
        check(out.shape == f0.shape and out.dtype == np.uint8, f'shape kept for {tr}')
    f = f0.copy(); fb.draw_fireball(f, [(1.0, -500.0, -500.0), (0.0, -400.0, -450.0)], scale=2.0, seed=7)
    check(np.array_equal(f, f0), 'a trail far outside the frame changes nothing')
    small = frame(40, 40); s0 = small.copy(); fb.draw_fireball(small, [(1.0, 10.0, 10.0), (0.0, 30.0, 20.0)], scale=1.0, seed=1)
    check(small.shape == s0.shape, 'a tiny frame survives')

# 5. which points may burn (legacy 2D fire_trail)
BT0, BFPS = 10.0, 30.0
def fl(f0_, n, u0, v0, du, dv, **kw):
    pts = [[f0_ + k, u0 + du * k, v0 + dv * k, 15.0, 100.0] for k in range(n)]
    d_ = {'pts': pts, 'travel': float(np.hypot(du * n, dv * n)), 'body': 0.0}
    d_.update(kw)
    return d_
good = fl(30, 20, 600.0, 700.0, 20.0, -8.0)                   # frames 30..49, t 11.0 .. 11.633
t_mid = BT0 + 40 / BFPS
tr, st, dp = fb.fire_trail([good], t_mid, BT0, BFPS)
check(len(tr) >= 3 and abs(tr[-1][1] - (600 + 20 * 10)) < 1e-6, f'a real flight burns, head on the newest point: {tr[-1] if tr else None}')
check(all(tr[k][0] >= tr[k + 1][0] for k in range(len(tr) - 1)), 'oldest first')
check(max(1.0 - a for a, _, _ in tr) <= 1.0 and (t_mid - (BT0 + (40 - (len(tr) - 1)) / BFPS)) <= 0.22 + 1e-6, 'at most 0.22 s of tail')
check(st == 1.0 and 0.7 <= dp <= 1.15, f'full strength mid-flight, depth in range: {st} {dp}')
tr_h, _, _ = fb.fire_trail([good], BT0 + 40.5 / BFPS, BT0, BFPS)
check(abs(tr_h[-1][1] - 810.0) < 1e-6, f'the head is interpolated between two observed points: {tr_h[-1]}')
tr2, _, _ = fb.fire_trail([good], BT0 + 52.5 / BFPS, BT0, BFPS)
check(tr2 == [], 'nothing once the newest point is more than 2 frames old')
check(fb.fire_trail([good], BT0 + 20 / BFPS, BT0, BFPS)[0] == [], 'nothing before the flight')
check(fb.fire_trail([dict(good, b3d_bridge=True)], t_mid, BT0, BFPS)[0] == [], 'never on a physics bridge')
check(fb.fire_trail([good], t_mid, BT0, BFPS, verified_only=True)[0] == [], 'replays: only 3D-verified flights')
check(fb.fire_trail([dict(good, b3d_verified=True)], t_mid, BT0, BFPS, verified_only=True)[0] != [], 'replays: a verified flight burns')
filled = dict(good, pts=[p if k < 7 else [p[0], p[1], p[2], 4.0, 80.0] for k, p in enumerate(good['pts'])])
check(fb.fire_trail([filled], t_mid, BT0, BFPS)[0] == [], 'never on gap-filled (guessed) points')
check(fb.fire_trail([fl(30, 4, 600.0, 700.0, 20.0, -8.0)], BT0 + 33 / BFPS, BT0, BFPS)[0] == [], 'a flight of 4 points is too short to burn')
check(fb.fire_trail([fl(30, 20, 600.0, 700.0, 0.3, 0.1)], t_mid, BT0, BFPS)[0] == [], 'a still "ball" (a light, a head) never burns')
check(fb.fire_trail([dict(good, body=0.7)], t_mid, BT0, BFPS)[0] == [], 'an unverified flight mostly inside bodies never burns')
edge = fl(30, 20, 1700.0, 500.0, 10.0, 0.0)                    # runs past x 1840 at frame 45
check(fb.fire_trail([edge], BT0 + 48 / BFPS, BT0, BFPS)[0] == [], 'no fire on frame-edge points')
tele = fl(30, 20, 600.0, 700.0, 20.0, -8.0)
for p in tele['pts'][8:]:
    p[1] += 600.0                                               # a 600 px jump between frames 37 and 38
trt, _, _ = fb.fire_trail([tele], t_mid, BT0, BFPS)
check(len(trt) >= 2 and min(u for _, u, _ in trt) > 1100, f'the tail breaks at a teleport: {[round(u) for _, u, _ in trt]}')
bounce = fl(30, 10, 600.0, 500.0, 15.0, 30.0)
bounce['pts'] += [[40 + k, 600.0 + 15 * (10 + k), 500.0 + 30 * 9 - 30 * (k + 1), 15.0, 100.0] for k in range(10)]
trb, _, _ = fb.fire_trail([bounce], BT0 + 44 / BFPS, BT0, BFPS)
check(len(trb) >= 2 and all(trb[k + 1][2] < trb[k][2] for k in range(len(trb) - 1)), f'the tail breaks at a bounce (no V): {trb}')
slow_head = fl(30, 20, 600.0, 300.0, 1.0, 0.5)                  # slow, inside the top of a player box
box = [560.0, 280.0, 700.0, 600.0]
check(fb.fire_trail([slow_head], t_mid, BT0, BFPS, boxes=[box])[0] == [], 'a slow "ball" on a head never burns')
check(fb.fire_trail([good], t_mid, BT0, BFPS, boxes=[[0, 0, 1, 1]])[0] != [], 'a box far away does not stop a real ball')
first = fb.fire_trail([good], BT0 + 31 / BFPS, BT0, BFPS)
check(first[0] == [] or first[1] < 1.0, 'the fire fades in at the start of a flight')
check(fb.depth_scale(300) == 0.7 and fb.depth_scale(1000) == 1.15 and fb.depth_scale(300) < fb.depth_scale(650) < fb.depth_scale(1000), 'depth scale ramps far -> near')

# 5b. Continuous 3D physics-driven fireball (fire_trail_3d): 100% continuous across observed + simulated gaps, zero outside play!
import ball_3d as b3
cam3 = b3.Camera3D(1100.0, (5.0, -0.8, 2.6), (0.0, 0.18, 0.0))
a3_1 = b3._make_sim_arc(1.0, 1.6, (2.5, 4.0, 1.1), (6.8, 15.5, 1.0), 'observed')
a3_gap = b3._make_sim_arc(1.6, 2.2, (6.8, 15.5, 1.0), (3.2, 6.0, 1.2), 'sim_strike')
a3_2 = b3._make_sim_arc(2.2, 2.8, (3.2, 6.0, 1.2), (7.5, 14.0, 0.9), 'observed')
b3_doc = {'camera': cam3.to_dict(), 'play_t0': 1.0, 'play_t1': 2.8, 'continuous_arcs': [a3_1, a3_gap, a3_2]}
# Every single 30 fps frame across [1.0 .. 2.8] (including bounce/strike seam at t=1.6 & mid-gap t=1.9) must burn!
lit_frames = 0
tot_frames = 0
prev_head = None
max_jump_30 = 0.0
for k in range(55):
    tk = 1.0 + k / 30.0
    if tk > 2.8:
        break
    tot_frames += 1
    tr3, st3, dp3 = fb.fire_trail_3d(b3_doc, tk, cam=cam3)
    if len(tr3) >= 2 and st3 >= 0.2:
        lit_frames += 1
        if prev_head is not None:
            j = float(np.hypot(tr3[-1][1] - prev_head[0], tr3[-1][2] - prev_head[1]))
            if j > max_jump_30:
                max_jump_30 = j
        prev_head = (tr3[-1][1], tr3[-1][2])
check(lit_frames == tot_frames and max_jump_30 < 160.0, f'fire_trail_3d must be 100% continuous with zero jumps: {lit_frames}/{tot_frames} max_jump={max_jump_30:.1f}')
check(fb.fire_trail_3d(b3_doc, 0.85, cam=cam3)[0] == [] and fb.fire_trail_3d(b3_doc, 2.95, cam=cam3)[0] == [], 'no 3D fireball before serve_t or after dead_t')
check(fb.depth_scale_3d(20.0) < fb.depth_scale_3d(12.0) < fb.depth_scale_3d(5.0), '3D depth scale grows as ball approaches camera')

# 5c. Option 1 (19 Dec 2026): fire_trail_3d stays 100% continuous across sim_blind with softer strength (zero on/off blinking);
#     explicit allow_blind_sim=False still hides sim_blind, and depth_scale_3d tracks true 6.54 cm tennis-ball size.
a_obs_b = b3._make_sim_arc(1.0, 1.6, (2.5, 4.0, 1.1), (5.5, 12.0, 1.2), 'observed', sim_confident=True)
a_blind = b3._make_sim_arc(1.6, 2.4, (5.5, 12.0, 1.2), (6.5, 15.0, 1.1), 'sim_blind', sim_confident=False)
a_tight = b3._make_sim_arc(2.4, 3.0, (6.5, 15.0, 1.1), (3.0, 6.0, 1.1), 'sim_strike', sim_confident=True)
b3_blind_doc = {'camera': cam3.to_dict(), 'play_t0': 1.0, 'play_t1': 3.0, 'continuous_arcs': [a_obs_b, a_blind, a_tight]}
tr_bl_def, st_bl_def, dp_bl = fb.fire_trail_3d(b3_blind_doc, 2.0, cam=cam3)
check(len(tr_bl_def) >= 2 and 0.65 <= st_bl_def <= 0.78, f'Option 1 default must burn continuously with softer strength across sim_blind: st={st_bl_def}')
check(fb.fire_trail_3d(b3_blind_doc, 2.0, cam=cam3, allow_blind_sim=False)[0] == [], 'explicit allow_blind_sim=False still hides sim_blind')
tr_tight, st_tight, _ = fb.fire_trail_3d(b3_blind_doc, 2.75, cam=cam3)
check(len(tr_tight) >= 2 and st_tight >= 0.85, f'sim_confident=True tight bridge must burn cleanly: st={st_tight}')
tr_edge, st_edge, _ = fb.fire_trail_3d(b3_blind_doc, 1.58, cam=cam3, allow_blind_sim=False)
check(len(tr_edge) >= 2 and st_edge < 0.5, f'allow_blind_sim=False edge next to sim_blind must fade smoothly: st={st_edge}')
# Tennis-ball sizing sanity: at 12 m with f=1150, apparent r_ball ~ 3.13 px -> 4.2 * dp ~ 3.13 px
check(abs(4.2 * fb.depth_scale_3d(12.0, focal_px=1150.0) - (1150.0 * 0.0327 / 12.0)) < 0.15, 'depth_scale_3d must match 6.54 cm tennis-ball radius 1:1')

if HAS_CV2:
    # 6. the speed budget: <= ~4 ms a frame at 1080x1920 (median) with a long fast tail, at the scales of a 1080p render
    #    (wide 1.0, tall 1.17); the 4K render (SCALE=2: tall 2.35) gets a looser bound, as its frame is 4 times as large.
    #    These are times of a Mac. A slower machine gets as much more as it needs more for `same_work`, done in turn with the fire, so other work
    #    on the machine slows both down. The fire takes about a third of its bound on the Mac: one that is 4 times as slow as today is told on each machine.
    big = frame(1920, 1080)
    WORK_MS = 4.3

    def same_work():
        """A fixed piece of the kind of work that the fire is made of: float pictures, an exponent, blurs, enlarging, a blend."""
        x = big[:420, :700].astype(np.float32) * (1.0 / 255.0)
        k = np.exp(-4.0 * x[..., :1] ** 2)
        b = cv2.resize(cv2.GaussianBlur(x[::2, ::2], (0, 0), 1.6), (700, 420), interpolation=cv2.INTER_LINEAR)
        return np.clip((x * k + b * (1.0 - k)) * 255.0, 0, 255).astype(np.uint8)
    long_tr = [(1.0 - k / 6.0, 200.0 + 60.0 * k, 1400.0 - 25.0 * k) for k in range(7)]
    for sc, limit in ((1.0, 4.0), (1.2, 4.0), (2.35, 6.0)):
        ts, ws = [], []
        for i in range(25):
            t = time.perf_counter()
            same_work()
            ws.append((time.perf_counter() - t) * 1000.0)
            f = big.copy()
            t = time.perf_counter()
            fb.draw_fireball(f, long_tr, scale=sc, seed=i)
            ts.append((time.perf_counter() - t) * 1000.0)
        med = float(np.median(ts))
        slow = max(1.0, float(np.median(ws)) / WORK_MS)
        limit *= slow
        print(f'draw_fireball scale {sc}: median {med:.2f} ms, max {max(ts):.2f} ms; this machine takes {slow:.2f} times as long as the Mac, so the limit is {limit:.1f} ms')
        check(med <= limit, f'speed budget at scale {sc}: {med:.2f} ms > {limit:.1f} ms (the same work: {float(np.median(ws)):.2f} ms, {WORK_MS} on the Mac)')

print(f'ok {CHECKS} checks')
