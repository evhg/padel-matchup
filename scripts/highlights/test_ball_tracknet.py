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

# 3. build_2view_filtergraph uses native 4K crop + framestep + View 2 glare roll-off + vstack
fg2 = ball_tracknet.build_2view_filtergraph((px, py, pw, ph), sample_step=2)
check('framestep=2' in fg2 and f'crop={pw}:{ph}:{px}:{py}' in fg2 and 'eq=gamma=0.78' in fg2 and 'vstack=inputs=2' in fg2, fg2)
fg1 = ball_tracknet.build_2view_filtergraph((px, py, pw, ph), sample_step=1, far_glare_rolloff=False)
check('framestep=' not in fg1 and 'eq=' not in fg1 and f'crop={pw}:{ph}:{px}:{py}' in fg1, fg1)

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

# 6b. allow_skip1_seeds=True recovers flight when single-frame occlusions break every consecutive triple
skip1_cands = [[] for _ in range(12)]
for i in (0, 1, 3, 4, 6, 7):
    skip1_cands[i].append((500.0 + 25.0 * i, 650.0 - 15.0 * i, 80.0, 10.0, 0.0))
fl_no_skip1 = ball_4k.link_60fps_flights(skip1_cands, fps=30.0, min_len=4, allow_loose_seeds=False, allow_skip1_seeds=False)
fl_with_skip1 = ball_4k.link_60fps_flights(skip1_cands, fps=30.0, min_len=4, allow_loose_seeds=False, allow_skip1_seeds=True)
check(len(fl_no_skip1) == 0 and len(fl_with_skip1) == 1 and fl_with_skip1[0]['n'] >= 6, (fl_no_skip1, fl_with_skip1))

# 6c. merge_flight_sets fills blind gaps from secondary tracker without overwriting primary points
pri_fl = [{'f0': 0, 'f1': 5, 'n': 6, 'pts': [[i, 600.0 + 20.0 * i, 500.0, 4.0, 90.0] for i in range(6)], 'own': 6}]
sec_fl = [
    # Overlaps primary -> must be ignored
    {'f0': 0, 'f1': 10, 'n': 11, 'pts': [[i, 700.0 + 10.0 * i, 500.0, 4.0, 30.0] for i in range(11)]},
    # Inside blind gap (t = 1.0..1.5 s at 60 fps -> frames 30..45 at 30 fps) -> must be added!
    {'f0': 60, 'f1': 84, 'n': 13, 'pts': [[60 + 2 * i, 800.0 + 15.0 * i, 450.0, 4.0, 35.0] for i in range(13)]},
]
merged_fl = ball_tracknet.merge_flight_sets(pri_fl, sec_fl, 10.0, 30.0, 10.0, 60.0, 60)
check(len(merged_fl) == 2 and merged_fl[0]['f0'] == 0 and merged_fl[1]['f0'] == 30, merged_fl)

# 6d. clip_infer_window trims long stretch to active clip [start_t - 1.5, max(end, dead_t) + 1.5]
w_lo, w_hi = ball_tracknet.clip_infer_window(
    {'id': 'c0', 'start_t': 15.0, 'end': 32.0, 'dead_t': 31.2},
    stretches=[[0.0, 45.0]],
)
check(abs(w_lo - 13.5) < 1e-3 and abs(w_hi - 33.5) < 1e-3, (w_lo, w_hi))

# 6e. Single-Ball Viterbi DP: keeps V-bounce/volley intact, enforces <=1 flight/frame, ZERO invented bridges, drops spare floor ball!
v_bounce = [[] for _ in range(24)]
# Real ball: drops into floor bounce at f=6, 2-frame gap at f=8,9 (short step <=120px -> bridged), net volley reversal at f=12
coords_v = [
    (0, 700, 420), (1, 740, 490), (2, 780, 560), (3, 820, 630),
    (4, 860, 700), (5, 900, 770), (6, 940, 820),
    (7, 980, 750), (10, 1060, 670), (11, 1090, 610), (12, 1110, 560),
    (13, 1050, 580), (14, 990, 610), (15, 930, 650),
]
for fi, bx, by in coords_v:
    v_bounce[fi].append((float(bx), float(by), 85.0, 10.0, 0.0))
# Competing simultaneous false arc > 300 px away + stationary spare ball on floor at (625, 577) for 6 frames!
for fi in range(0, 8):
    v_bounce[fi].append((300.0 + 18.0 * fi, 400.0 + 10.0 * fi, 50.0, 8.0, 1.0))  # body-interior competing noise
for fi in range(2, 8):
    v_bounce[fi].append((625.0 + (fi % 2), 577.0, 90.0, 9.0, 0.0))  # stationary spare ball on floor!
# Add an isolated 2-frame blip and loose-only noise that must both be rejected
v_bounce[20].append((200.0, 700.0, 90.0, 8.0, 0.0))
v_bounce[21].append((230.0, 710.0, 90.0, 8.0, 0.0))
v_clean = ball_tracknet.suppress_stationary_runs(v_bounce, radius_px=5.0, min_hits=4, window_frames=6)
# Spare floor ball at (625, 577) must be completely removed before linking while real lob/bounce stays intact
check(not any(abs(c[0] - 625.0) < 4.0 and abs(c[1] - 577.0) < 4.0 for fr in v_clean for c in fr), 'spare floor ball must be removed')
loose_only_n = [[(1500.0 + 15.0 * i, 600.0, 20.0, 6.0, 0.0)] for i in range(24)]
fl_neural = ball_tracknet.link_neural_flights(v_clean, loose_only_n, fps=30.0)
check(1 <= len(fl_neural) <= 2, f'expected 1-2 clean non-overlapping segments, got {fl_neural}')
check(sum(fl['raw_n'] for fl in fl_neural) == 14, f'all 14 real detections must stay: {fl_neural}')
check(all(fl['own'] == fl['n'] and fl['travel'] >= 200.0 for fl in fl_neural), fl_neural)
# V-bounce at f=6 and net volley reversal at f=12 must each stay unbroken inside their segment
check(any(fl['f0'] <= 0 and fl['f1'] >= 7 for fl in fl_neural), f'V-bounce broken: {fl_neural}')
check(any(fl['f0'] <= 10 and fl['f1'] >= 15 for fl in fl_neural), f'net volley broken: {fl_neural}')
# Verify strictly <=1 flight per frame invariant
seen_frames = set()
for fl in fl_neural:
    for pt in fl['pts']:
        check(int(pt[0]) not in seen_frames, f'overlapping flight at frame {pt[0]}')
        seen_frames.add(int(pt[0]))
# Verify ZERO invented bridges across a large 2-frame jump (>120 px)
wide_gap = [[] for _ in range(12)]
for fi, bx, by in ((0, 400, 500), (1, 440, 500), (2, 480, 500), (3, 520, 500), (6, 720, 500), (7, 760, 500), (8, 800, 500), (9, 840, 500)):
    wide_gap[fi].append((float(bx), float(by), 85.0, 10.0, 0.0))
fl_wg = ball_tracknet.link_neural_flights(wide_gap, fps=30.0)
wg_frames = {int(pt[0]) for fl in fl_wg for pt in fl['pts']}
check(4 not in wg_frames and 5 not in wg_frames, f'must NOT invent straight-line bridge over >120px gap: {wg_frames}')

# 6f. AH76 Viterbi upgrades: fast 130 px/f drive survives 1-frame miss, fast 3-frame >=100 px smash survives DP + box filter, diag_out reports exact drop counts
fast_drive = [[] for _ in range(16)]
# 130 px/f near-court drive with 1-frame miss at f=2 (step = 260 px > old 210 px cap!)
for fi in (0, 1, 3, 4, 5):
    fast_drive[fi].append((200.0 + 130.0 * fi, 760.0 - 20.0 * fi, 85.0, 10.0, 0.0))
# Fast 3-frame strict open-air smash (140 px/f, total 280 px >= 100 px) at f=9..11
for fi in (9, 10, 11):
    fast_drive[fi].append((600.0 + 140.0 * (fi - 9), 420.0 + 50.0 * (fi - 9), 92.0, 10.0, 0.0))
# Isolated 2-frame noise blip at f=14..15 -> must drop into dropped_short
fast_drive[14].append((1400.0, 600.0, 90.0, 10.0, 0.0))
fast_drive[15].append((1450.0, 610.0, 90.0, 10.0, 0.0))
diag_fd = {}
fl_fd = ball_tracknet.link_neural_flights(fast_drive, fps=30.0, max_gap=4, diag_out=diag_fd)
check(len(fl_fd) == 2, f'fast 130 px/f drive + 3-frame smash must both survive: {fl_fd} diag={diag_fd}')
check(fl_fd[0]['f0'] == 0 and fl_fd[0]['f1'] == 5 and fl_fd[0]['raw_n'] == 5, f'fast drive broken across 1-frame miss: {fl_fd[0]}')
check(fl_fd[1]['f0'] == 9 and fl_fd[1]['f1'] == 11 and fl_fd[1]['raw_n'] == 3, f'fast 3-frame smash dropped: {fl_fd[1]}')
check(diag_fd['kept_raw_frames'] == 8 and diag_fd['dp_raw_frames'] >= 8, f'bad diag_out counts: {diag_fd}')
# Box filter must also keep the clean open-air 3-frame smash (player box far away) while rejecting a body-touched 3-frame blip
tr_boxes = [{0: [100, 700, 220, 950]} for _ in range(16)]
fl_fd_box = ball_4k.filter_flights_against_boxes(fl_fd, tr_boxes, 0.0, 0.0, fps=30.0, bfps=30.0)
check(len(fl_fd_box) == 2, f'open-air 3-frame smash dropped by box filter: {fl_fd_box}')
body_3 = [{'f0': 0, 'f1': 2, 'pts': [[0, 140.0, 800.0, 4.0, 80.0], [1, 175.0, 820.0, 4.0, 80.0], [2, 245.0, 840.0, 4.0, 80.0]], 'n': 3, 'raw_n': 3}]
check(len(ball_4k.filter_flights_against_boxes(body_3, tr_boxes, 0.0, 0.0, fps=30.0, bfps=30.0)) == 0, 'body-touched 3-frame blip must drop')

# 6g. AH77: neighbour-supported 2-frame open-air burst promoted (zero synthetic cross-gap bridge), far-court lob apex (38 px) kept, isolated 2-frame noise still rejected
nb_cands = [[] for _ in range(30)]
# Main validated flight at f=0..4
for fi in range(5):
    nb_cands[fi].append((700.0 + 35.0 * fi, 480.0 - 25.0 * fi, 88.0, 10.0, 0.0))
# Clean 2-frame open-air burst 6 frames later (dt=6, d=140 px, travel=36 px) -> MUST be promoted with neighbour_ok=True, zero bridge frames f=5..9!
nb_cands[10].append((960.0, 320.0, 86.0, 9.0, 0.0))
nb_cands[11].append((990.0, 340.0, 86.0, 9.0, 0.0))
# Clean 4-frame far-court lob apex at f=20..23 (y~310, total travel ~38 px) -> MUST survive far-court 28 px open-air rule!
for k_i, (lx, ly) in enumerate(((1050.0, 315.0), (1062.0, 305.0), (1075.0, 307.0), (1088.0, 319.0))):
    nb_cands[20 + k_i].append((lx, ly, 84.0, 8.0, 0.0))
diag_nb = {}
fl_nb = ball_tracknet.link_neural_flights(nb_cands, fps=30.0, max_gap=5, diag_out=diag_nb)
check(len(fl_nb) == 3, f'expected main + neighbour-promoted 2f burst + far lob apex: {fl_nb} diag={diag_nb}')
check(fl_nb[1].get('neighbour_ok') is True and fl_nb[1]['raw_n'] == 2, f'neighbour burst not promoted cleanly: {fl_nb[1]}')
check(diag_nb.get('promoted_short_nb') == 2, f'promoted_short_nb mismatch: {diag_nb}')
nb_frames = {int(pt[0]) for fl in fl_nb for pt in fl['pts']}
check(not any(f_miss in nb_frames for f_miss in range(5, 10)), f'must NOT invent cross-gap bridge frames 5..9: {nb_frames}')
# Box filter preserves open-air neighbour_ok 2-frame burst when outside player boxes
tr_nb_boxes = [{0: [100, 700, 220, 950]} for _ in range(30)]
fl_nb_box = ball_4k.filter_flights_against_boxes(fl_nb, tr_nb_boxes, 0.0, 0.0, fps=30.0, bfps=30.0)
check(len(fl_nb_box) == 3, f'open-air neighbour_ok 2f burst or lob apex dropped by box filter: {fl_nb_box}')

# 6h. AH78: 4-frame open-air glare flight with 2 strict + 2 loose peaks AND standalone 3-frame far-court 52 px volley survive
glare_s = [[] for _ in range(20)]
glare_l = [[] for _ in range(20)]
for fi, x_g, y_g, is_s in ((0, 820, 360, True), (1, 855, 350, False), (2, 890, 345, False), (3, 925, 355, True)):
    (glare_s if is_s else glare_l)[fi].append((float(x_g), float(y_g), 75.0 if is_s else 36.0, 8.0, 0.0))
for fi, x_g, y_g in ((12, 1000, 410), (13, 1026, 405), (14, 1052, 402)):
    glare_s[fi].append((float(x_g), float(y_g), 82.0, 8.0, 0.0))
fl_gl = ball_tracknet.link_neural_flights(glare_s, glare_l, fps=30.0, max_gap=6)
check(len(fl_gl) == 2 and fl_gl[0]['raw_n'] == 4 and fl_gl[1]['raw_n'] == 3, f'AH78 glare 2s+2l or 3f far volley dropped: {fl_gl}')
check(len(ball_4k.filter_flights_against_boxes(fl_gl, tr_nb_boxes[:20], 0.0, 0.0, fps=30.0, bfps=30.0)) == 2, 'AH78 glare flights dropped by box filter')

# 6i. AH79: far-court vertical hand->shoes shimmer on untracked player (c3 01:26 pattern) is rejected; stationary far-box dropout bridges cleanly
shim_s = [[] for _ in range(15)]
shim_l = [[] for _ in range(15)]
for fi, sx, sy in ((2, 882, 449), (3, 894, 471), (4, 887, 475), (5, 878, 486), (6, 870, 497)):
    shim_s[fi].append((float(sx), float(sy), 78.0, 8.0, 0.0))
diag_sh = {}
fl_sh = ball_tracknet.link_neural_flights(shim_s, shim_l, fps=30.0, max_gap=6, diag_out=diag_sh)
check(len(fl_sh) == 0 and diag_sh.get('dropped_body_dp', 0) >= 5, f'far hand->shoes vertical shimmer must drop: {fl_sh} diag={diag_sh}')
# Stationary far-court box dropout across 45 frames (<=60) bridges cleanly while near-court dropout is untouched
tr_drop = [{} for _ in range(50)]
tr_drop[0][2] = [850.0, 390.0, 910.0, 510.0]
tr_drop[46][2] = [856.0, 392.0, 916.0, 512.0]
tr_drop[0][0] = [1650.0, 550.0, 1850.0, 950.0]
tr_drop[46][0] = [1660.0, 555.0, 1860.0, 955.0]
tr_br = ball_tracknet.bridge_stationary_far_boxes(tr_drop)
check(2 in tr_br[23] and 0 not in tr_br[23], f'expected far player 2 bridged and near player 0 untouched: {tr_br[23]}')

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

# 7b. Security & algorithm invariants: pinned SHA-256, zero weights_only=False, logsumexp p_ball, neural linker, no silent downloads
check(len(ball_tracknet.WEIGHT_MIRRORS) >= 1, 'at least one pinned mirror required')
for url_m, sha_m in ball_tracknet.WEIGHT_MIRRORS:
    check(isinstance(sha_m, str) and len(sha_m) == 64 and all(c in '0123456789abcdef' for c in sha_m.lower()), (url_m, sha_m))
with open(os.path.join(HERE, 'ball_tracknet.py'), 'r', encoding='utf-8') as fh:
    tn_src = fh.read()
check('weights_only=False' not in tn_src, 'weights_only=False is forbidden in ball_tracknet.py')
check('weights_only=True' in tn_src, 'weights_only=True is required in ball_tracknet.py')
check('torch.logsumexp' in tn_src and 'argmax(' not in tn_src, 'must use logsumexp p_ball instead of argmax')
check('link_neural_flights' in tn_src and 'suppress_stationary_runs' in tn_src and '--relink-only' in tn_src, 'Viterbi linker and --relink-only required')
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

# 9. select_v8f_replays enforces finishing-only (never mid-rally overhead bypass), dead_t + 0.10, 0.35s follow-through, POSE_EVERY stride, has_kp-guarded ws >= 0.055, min_winner_conf=0.70
with open(os.path.join(HERE, 'score_bridge.py'), 'r', encoding='utf-8') as fh:
    sb_src = fh.read()
check(
    'min_winner_conf=0.70' in sb_src
    and 'max(last_t + 0.35, dead_t + 0.10)' in sb_src
    and 'eff_aft < 0.35' in sb_src
    and '(f_hi - f_lo) / step' in sb_src
    and 'has_kp and ws_p < 0.055' in sb_src
    and 'not (is_oh and ws >= 0.14)' not in sb_src,
    'score_bridge replay & finishing-only fixes missing',
)
with open(os.path.join(HERE, 'ball_4k.py'), 'r', encoding='utf-8') as fh:
    b4_src = fh.read()
check('ball_tracknet' in b4_src and 'ensure_tracknet_for_points' in b4_src, 'ball_4k TrackNet dispatch missing')

# 10. 4-view native-4K ultra-zoom crops, filtergraph, and multi-view fusion
boxes4 = ball_tracknet.compute_multi_crop_boxes(court, 3840, 2160, num_views=4)
check(len(boxes4) == 3, f'expected 3 cropped views (v2, v3, v4), got {len(boxes4)}')
check(boxes4[0]['name'] == 'far_center' and boxes4[1]['name'] == 'far_left' and boxes4[2]['name'] == 'far_right', boxes4)
# Ultra-zoom views must have >= 2.5x magnification (narrower than far_center) and overlap across court center
check(boxes4[1]['mag'] >= 2.5 and boxes4[2]['mag'] >= 2.5 and boxes4[1]['px'][2] < boxes4[0]['px'][2], boxes4)
check(boxes4[1]['px'][0] < boxes4[2]['px'][0] and boxes4[1]['px'][0] + boxes4[1]['px'][2] > boxes4[2]['px'][0], 'far_left and far_right must overlap center')
fg4 = ball_tracknet.build_multiview_filtergraph([b['px'] for b in boxes4], sample_step=1, far_glare_rolloff=True)
check('split=4' in fg4 and '[v1]' in fg4 and '[v2]' in fg4 and '[v3]' in fg4 and '[v4]' in fg4 and 'vstack=inputs=4[out]' in fg4 and 'framestep=' not in fg4, fg4)
# Multi-view fusion: 3 views agreeing boosts score (~1.42x) and prefers highest-mag (v3) coordinates
fused3 = ball_tracknet.fuse_multi_view_candidates([
    [(902.0, 382.0, 60.0, 12.0, 0.0)],  # v1 full
    [(900.5, 380.5, 64.0, 10.0, 0.0)],  # v2 far_center
    [(899.2, 379.8, 66.0, 9.0, 0.0)],   # v3 far_left (highest mag!)
    [],
], court=court, merge_dist_px=14.0)
check(len(fused3) == 1, f'3-view agreement must fuse to 1 candidate: {fused3}')
check(abs(fused3[0][0] - 899.2) < 1e-3 and abs(fused3[0][1] - 379.8) < 1e-3, f'must prefer highest-mag v3 coords: {fused3[0]}')
check(fused3[0][2] > 66.0 * 1.35, f'3-view agreement must apply ~1.42x boost: {fused3[0]}')

print(f'ok {N} checks')
