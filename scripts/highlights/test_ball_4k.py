"""Pure-stdlib unit tests for scripts/highlights/ball_4k.py (runs in CI without numpy/cv2).

usage: python3 -I scripts/highlights/test_ball_4k.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ball_4k as b4

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


# 1. filter_flights_against_boxes kills racket/wrist/skirt/head flights inside player boxes while keeping open-air & serve exits.
tr_frames = [{0: [1550, 700, 1720, 1080], 1: [380, 750, 540, 1100]} for _ in range(90)]
fl_racket = {'pts': [[20 + k, 448.0 - 4.0 * k, 890.0 + 3.0 * k] for k in range(14)]}  # inside P1 box (60 fps)
fl_skirt = {'pts': [[20 + k, 1650.0 + 2.0 * k, 920.0 + 2.0 * k] for k in range(12)]}  # inside P0 box
fl_open = {'pts': [[30 + k, 1300.0 - 20.0 * k, 620.0 - 8.0 * k] for k in range(16)]}  # open court air
# Serve exit: starts near P0 (4 frames inside box) then launches 260 px across open air (10 frames outside)
fl_serve = {
    'pts': (
        [[10 + k, 1600.0 - 15.0 * k, 860.0 - 10.0 * k] for k in range(4)]
        + [[14 + k, 1500.0 - 30.0 * k, 800.0 - 18.0 * k] for k in range(10)]
    )
}
kept = b4.filter_flights_against_boxes([fl_racket, fl_skirt, fl_open, fl_serve], tr_frames, 0.0, 0.0, fps=30.0, bfps=60.0)
check(len(kept) == 2 and fl_open in kept and fl_serve in kept, f'expected only open + serve kept, got {len(kept)}')
check(fl_racket not in kept and fl_skirt not in kept, 'racket and skirt flights must be rejected')

# 2. link_60fps_flights links parabolic 60 fps arc, extends through loose high-lob spots, and fills <=4-frame internal gaps.
strict = [[] for _ in range(80)]
loose = [[] for _ in range(80)]
for f in range(10, 42):
    t = float(f - 10)
    x = 420.0 + 18.0 * t
    y = 650.0 - 16.0 * t + 0.35 * t * t
    if f in (22, 23, 24):
        # 3-frame occlusion gap: must be quadratically filled!
        continue
    if f >= 34:
        # High-lob bright-sky tail only present in loose candidates: must extend strict track!
        loose[f].append((x, y, 22.0, 10.0, 0.0))
    else:
        strict[f].append((x, y, 45.0, 12.0, 0.0))
# Add stationary light clutter that should never link
for f in range(80):
    strict[f].append((1050.0, 210.0, 80.0, 9.0, 0.0))

flights = b4.link_60fps_flights(strict, loose, fps=59.94)
check(len(flights) == 1, f'expected 1 clean parabolic flight, got {len(flights)}')
fl0 = flights[0]
check(fl0['f0'] == 10 and fl0['f1'] == 41, (fl0['f0'], fl0['f1']))
check(fl0['n'] == 32 and fl0['own'] == 32, (fl0['n'], fl0['own']))
# Check gap-filled frame 23 accuracy
pt23 = next((p for p in fl0['pts'] if p[0] == 23), None)
exp_x23 = 420.0 + 18.0 * 13.0
exp_y23 = 650.0 - 16.0 * 13.0 + 0.35 * 13.0 * 13.0
check(pt23 is not None and abs(pt23[1] - exp_x23) < 2.0 and abs(pt23[2] - exp_y23) < 2.0, (pt23, exp_x23, exp_y23))

# 3. resolve_hires_source picks clean4k.mp4 over proxy.mp4 and respects index.json.
with tempfile.TemporaryDirectory() as td:
    open(os.path.join(td, 'proxy.mp4'), 'wb').write(b'')
    r_p = b4.resolve_hires_source(td, 10.0, 30.0)
    check(r_p['hires'] is False and r_p['file'].endswith('proxy.mp4'), r_p)
    open(os.path.join(td, 'clean4k.mp4'), 'wb').write(b'')
    r_4k = b4.resolve_hires_source(td, 10.0, 30.0)
    check(r_4k['hires'] is True and r_4k['file'].endswith('clean4k.mp4'), r_4k)

# 4. render.py and reel_qa.py both prefer ball4k via tallfollow.prefer_ball_path and run filter_body_flights.
rsrc = open(os.path.join(HERE, 'render.py'), encoding='utf-8').read()
qsrc = open(os.path.join(HERE, 'reel_qa.py'), encoding='utf-8').read()
lsrc = open(os.path.join(HERE, 'local_finish.py'), encoding='utf-8').read()
check('prefer_ball_path' in rsrc and 'filter_body_flights' in rsrc and 'serve_players_xy' in rsrc, 'render.py must wire ball4k + body filter + 2D serve')
check('prefer_ball_path' in qsrc, 'reel_qa.py must prefer ball4k')
check('ensure_ball4k_for_points' in lsrc, 'local_finish.py must auto-run ball_4k')

# 5. Open-air loose-seeded backlit lob (no strict yellow spots, in_body=0) links cleanly in link_60fps_flights
strict_empty = [[] for _ in range(40)]
loose_lob = [[] for _ in range(40)]
for f in range(8, 22):
    t = f - 8
    loose_lob[f].append((600.0 + 22.0 * t, 320.0 - 14.0 * t + 0.45 * t * t, 32.0, 7.0, 0.0))
fl_lob = b4.link_60fps_flights(strict_empty, loose_lob, fps=59.94)
check(len(fl_lob) == 1 and fl_lob[0]['n'] >= 12, f'open-air loose lob should link: {fl_lob}')

# 6. Fast cross-court volley (>=160px travel, 60% overlapping a player silhouette) is preserved while short wrist jitter is rejected
tr_v = [{0: [800.0, 420.0, 1120.0, 860.0]}] * 60
fl_volley = {'pts': [[f, 680.0 + 40.0 * f, 540.0, 5.0, 50.0] for f in range(15)]}   # 560px travel crossing box (~60% overlap)
fl_wrist = {'pts': [[f, 920.0 + 5.0 * f, 580.0, 5.0, 40.0] for f in range(15)]}     # 70px travel stuck inside box
kept_v = b4.filter_flights_against_boxes([fl_volley, fl_wrist], tr_v, t0=0.0, bt0=0.0, fps=30.0, bfps=60.0)
check(len(kept_v) == 1 and kept_v[0] is fl_volley, f'volley kept, wrist rejected: {len(kept_v)}')

print('ok', CHECKS, 'checks')
