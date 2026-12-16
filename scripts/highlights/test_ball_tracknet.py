"""Pure-stdlib unit tests for 2-view native-4K neural ball tracking (`ball_tracknet.py`) and replay-gate fixes."""
import hashlib
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ball_4k
import ball_tracknet
import reel_qa

N = 0


def check(cond, msg=''):
    global N
    N += 1
    assert cond, f'check {N} failed: {msg}'


# 1. compute_far_crop_box produces exact 16:9 native 4K crop with >= 1.7x magnification covering far net & lob sky
court = {'FAR_L0': 555.0, 'FAR_R0': 1365.0, 'FAR_TOP_Y': 310.0, 'NET_FOOT_Y': 574.0}
crop = ball_tracknet.compute_far_crop_box(court, 3840, 2160)
px, py, pw, ph = crop['px']
check(0 <= px and px + pw <= 3840 and 0 <= py and py + ph <= 2160, crop)
check(px % 2 == 0 and py % 2 == 0 and pw % 2 == 0 and ph % 2 == 0, f'even dims required: {crop}')
aspect = pw / float(ph)
check(abs(aspect - (16.0 / 9.0)) < 0.02, f'16:9 aspect required, got {aspect:.4f}')
check(crop['mag'] >= 1.7, f'expected >= 1.7x far magnification: {crop}')
dx0, dy0, dx1, dy1 = crop['design']
check(dx0 < court['FAR_L0'] and dx1 > court['FAR_R0'], f'far width not covered: {crop}')
check(dy0 < court['FAR_TOP_Y'] - 100.0 and dy1 > court['NET_FOOT_Y'] + 80.0, f'far net + lob sky not covered: {crop}')

# 2. crop_pt_to_design maps corners and center accurately back to 1920x1080 design space
x_tl, y_tl = ball_tracknet.crop_pt_to_design(0.0, 0.0, crop['design'])
x_br, y_br = ball_tracknet.crop_pt_to_design(640.0, 360.0, crop['design'])
x_mid, y_mid = ball_tracknet.crop_pt_to_design(320.0, 180.0, crop['design'])
check(abs(x_tl - dx0) < 1e-3 and abs(y_tl - dy0) < 1e-3, (x_tl, y_tl))
check(abs(x_br - dx1) < 1e-3 and abs(y_br - dy1) < 1e-3, (x_br, y_br))
check(abs(x_mid - 0.5 * (dx0 + dx1)) < 1e-3 and abs(y_mid - 0.5 * (dy0 + dy1)) < 1e-3, (x_mid, y_mid))

# 3. build_2view_filtergraph uses native 4K crop + framestep + vstack
fg2 = ball_tracknet.build_2view_filtergraph((px, py, pw, ph), sample_step=2)
check('framestep=2' in fg2 and f'crop={pw}:{ph}:{px}:{py}' in fg2 and 'vstack=inputs=2' in fg2, fg2)
fg1 = ball_tracknet.build_2view_filtergraph((px, py, pw, ph), sample_step=1)
check('framestep=' not in fg1 and f'crop={pw}:{ph}:{px}:{py}' in fg1, fg1)

# 4. in_playable_zone preserves near corners, far court, and high lobs while rejecting far upper roof trusses / side courts
check(ball_tracknet.in_playable_zone(60.0, 820.0, court), 'near left corner must stay')
check(ball_tracknet.in_playable_zone(1860.0, 780.0, court), 'near right corner must stay')
check(ball_tracknet.in_playable_zone(960.0, 480.0, court), 'far net volley must stay')
check(ball_tracknet.in_playable_zone(960.0, 90.0, court), 'high center lob must stay')
check(not ball_tracknet.in_playable_zone(120.0, 120.0, court), 'upper-left roof truss must drop')
check(not ball_tracknet.in_playable_zone(1820.0, 140.0, court), 'upper-right roof truss must drop')

# 5. fuse_view_candidates merges agreeing View1+View2 with 1.25x score boost & keeps unique View2 far volleys
v1 = [
    (962.0, 482.0, 80.0, 12.0, 0.0),   # agrees with v2
    (180.0, 840.0, 90.0, 20.0, 0.0),   # near corner only in v1
    (90.0, 95.0, 95.0, 10.0, 0.0),     # roof truss -> filtered out
]
v2 = [
    (958.5, 479.5, 84.0, 10.0, 0.0),   # higher-res far crop match
    (1120.0, 440.0, 72.0, 8.0, 0.0),   # far volley seen ONLY in 2x 4K crop!
]
fused = ball_tracknet.fuse_view_candidates(v1, v2, court=court)
check(len(fused) == 3, f'expected 3 fused detections, got {fused}')
check(abs(fused[0][0] - 958.5) < 1e-3 and abs(fused[0][2] - 84.0 * 1.25) < 1e-3, f'dual-view boost missing: {fused[0]}')
check(any(abs(c[0] - 1120.0) < 1e-3 for c in fused), f'unique v2 far detection lost: {fused}')
check(any(abs(c[0] - 180.0) < 1e-3 for c in fused), f'unique v1 near detection lost: {fused}')

# 6. link_60fps_flights with allow_loose_seeds=False uses loose ONLY to bridge, never to seed noisy arcs
strict_only = [[] for _ in range(12)]
loose_noise = [[(1600.0 + 18.0 * i, 220.0 + 2.0 * i, 15.0, 6.0, 0.0)] for i in range(12)]
fl_no_loose = ball_4k.link_60fps_flights(strict_only, loose_noise, fps=30.0, min_len=4, allow_loose_seeds=False)
check(len(fl_no_loose) == 0, f'allow_loose_seeds=False must reject loose-only arcs: {fl_no_loose}')
# Classical fallback ALSO rejects loose-only arcs in outer roof zone (y < 340, x > 1500)
fl_roof = ball_4k.link_60fps_flights(strict_only, loose_noise, fps=30.0, min_len=4, allow_loose_seeds=True)
check(len(fl_roof) == 0, f'roof-truss guard must reject upper-edge loose arc: {fl_roof}')
# Strict flight bridges a 2-frame occlusion using loose candidates cleanly
strict_gap = [[] for _ in range(12)]
loose_bridge = [[] for _ in range(12)]
for i in range(10):
    pt = (600.0 + 28.0 * i, 700.0 - 18.0 * i + 0.5 * i * i, 85.0, 10.0, 0.0)
    if i in (4, 5):
        loose_bridge[i].append(pt)
    else:
        strict_gap[i].append(pt)
fl_bridged = ball_4k.link_60fps_flights(strict_gap, loose_bridge, fps=30.0, min_len=4, allow_loose_seeds=False)
check(len(fl_bridged) == 1 and fl_bridged[0]['n'] >= 10, f'loose bridge failed: {fl_bridged}')

# 7. verify_sha256 validates integrity strictly (rejects None / short / mismatched hashes)
with tempfile.NamedTemporaryFile(delete=False) as tf:
    tf.write(b'kicksmash-tracknet-test')
    tpath = tf.name
try:
    good_hex = hashlib.sha256(b'kicksmash-tracknet-test').hexdigest()
    check(ball_tracknet.verify_sha256(tpath, good_hex), 'matching sha256 must pass')
    check(not ball_tracknet.verify_sha256(tpath, '0' * 64), 'bad sha256 must fail')
    check(not ball_tracknet.verify_sha256(tpath, None), 'None expected_hex must fail')
    check(not ball_tracknet.verify_sha256(tpath, 'abc123'), 'short expected_hex must fail')
finally:
    os.remove(tpath)

# 7b. Security invariants: every mirror has a 64-hex SHA-256, zero weights_only=False, no silent downloads
check(len(ball_tracknet.WEIGHT_MIRRORS) >= 1, 'at least one pinned mirror required')
for url_m, sha_m in ball_tracknet.WEIGHT_MIRRORS:
    check(isinstance(sha_m, str) and len(sha_m) == 64 and all(c in '0123456789abcdef' for c in sha_m.lower()), (url_m, sha_m))
with open(os.path.join(HERE, 'ball_tracknet.py'), 'r', encoding='utf-8') as fh:
    tn_src = fh.read()
check('weights_only=False' not in tn_src, 'weights_only=False is forbidden in ball_tracknet.py')
check('weights_only=True' in tn_src, 'weights_only=True is required in ball_tracknet.py')
missing_err = False
try:
    ball_tracknet.ensure_weights('/tmp/nonexistent-ks-tracknet-weights-test.pt', allow_download=False)
except FileNotFoundError:
    missing_err = True
check(missing_err, 'ensure_weights must refuse silent download when allow_download=False')

# 8. Replay confidence gate aligned at 0.70 (allows 0.72 winning finish on c0, rejects 0.67 uncertain)
rep_c0 = reel_qa.check_replay_merit(
    {'won': 0, 'won_confidence': 0.72, 'last_t': 30.5, 'start_t': 18.0, 'end': 33.5,
     'replay': {'who': 0, 't': 30.3, 'before': 1.05, 'after': 1.15}},
    {0: 0, 1: 0, 2: 1, 3: 1},
)
check(rep_c0['ok'], f'0.72 winning finish must pass aligned gate: {rep_c0}')
rep_low = reel_qa.check_replay_merit(
    {'won': 0, 'won_confidence': 0.67, 'last_t': 30.5, 'start_t': 18.0, 'end': 33.5,
     'replay': {'who': 0, 't': 30.3, 'before': 1.05, 'after': 1.15}},
    {0: 0, 1: 0, 2: 1, 3: 1},
)
check(not rep_low['ok'], f'0.67 uncertain winner must still fail: {rep_low}')

# 9. select_v8f_replays uses dead_t + 0.10 upper bound and min_winner_conf=0.70
with open(os.path.join(HERE, 'score_bridge.py'), 'r', encoding='utf-8') as fh:
    sb_src = fh.read()
check('min_winner_conf=0.70' in sb_src and 'max(last_t + 0.35, dead_t + 0.10)' in sb_src, 'score_bridge replay fixes missing')
with open(os.path.join(HERE, 'ball_4k.py'), 'r', encoding='utf-8') as fh:
    b4_src = fh.read()
check('ball_tracknet' in b4_src and 'ensure_tracknet_for_points' in b4_src, 'ball_4k TrackNet dispatch missing')

print(f'ok {N} checks')
