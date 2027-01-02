"""Tests of tallfollow.py (the window of the tall reel). usage: python3 test_tallfollow.py"""
import math
import tempfile

import numpy as np
import tallfollow as tf

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


n = 150
# no ball: the window stands on the players, as before (middle 960 -> left edge 240)
w = tf.window([960.0] * n, None)
check(abs(w[75] - 240) < 1e-6 and len(w) == n, w[75])
# the ball flies to the right side glass (x 1800) for two seconds: the window goes right until the ball is MARGIN inside
ball = np.full(n, np.nan); ball[40:100] = np.linspace(1000, 1800, 60)
w = tf.window([960.0] * n, ball)
inside = [(w[k] + tf.MARGIN * 0.5 <= ball[k] <= w[k] + tf.VIEW - tf.MARGIN * 0.5) for k in range(45, 95)]
check(all(inside), 'the ball stays in the window while it flies')
check(w[85] > w[10] + 80 and abs(w[10] - 240) < 30, (w[10], w[85]))       # it moved right for the ball, and not before the flight
check(w.max() <= tf.W - tf.VIEW and w.min() >= 0, 'the window stays in the picture')
# ball ALWAYS beats an idle player on the opposite wall (v6 owner feedback: don't let an idle player push the ball off screen!)
lo, hi = np.full(n, 300.0), np.full(n, 1100.0)
w2 = tf.window([700.0] * n, ball, lo=lo, hi=hi, view=1200)
check(w2[90] + 1200 - tf.MARGIN * 0.5 >= ball[90], f'ball at right glass stays in frame despite idle left player: VX={w2[90]}')
# legacy ball_first=False preserves strict player-first clamp if explicitly requested
w2_legacy = tf.window([700.0] * n, ball, lo=lo, hi=hi, ball_first=False)
check(all(w2_legacy[k] + tf.KEEP - 1e-6 <= 300 for k in range(n)), 'legacy ball_first=False keeps left player inside')
# players spread wider than one window (common doubles positioning): follow the ball instead of freezing on one side
w3 = tf.window([960.0] * n, ball, lo=np.full(n, 100.0), hi=np.full(n, 1800.0), view=1200)
check(w3[85] > 500 and w3[10] < 400, f'spread players pan strongly to ball: {w3[10]} -> {w3[85]}')
# short nan gap between two ball flights at x=300 stays bridged instead of snapping back to idle players at x=1500
ball_gap = np.full(n, np.nan)
ball_gap[20:45] = 300.0
ball_gap[65:95] = 320.0   # 20-frame gap (~0.67 s <= 1.2 s bridge)
bx_b, wt_b = tf.bridge_ball(ball_gap, fps=30.0)
check(wt_b[55] == 1.0 and 300.0 <= bx_b[55] <= 320.0, f'short gap bridged cleanly: bx={bx_b[55]}, wt={wt_b[55]}')
wg = tf.window([1500.0] * n, ball_gap, view=1200)
check(wg[55] < 200.0, f'camera stays on left side across short bounce gap instead of snapping to idle right player: VX={wg[55]}')
# a ball in the middle keeps the camera centered
mid = np.full(n, 960.0)
check(np.allclose(tf.window([960.0] * n, mid), 240, atol=1e-6), 'a ball in the middle keeps window centered')
# flights: one that travels counts; a spot that stays (a light) does not; a very short 3-frame glitch does not
fl = [{'pts': [[k, 100 + 30 * k, 500, 6, 50] for k in range(10, 30)]}, {'pts': [[k, 1056 + 0.1 * k, 482, 6, 90] for k in range(0, 60)]}, {'pts': [[k, 300 * k, 400, 6, 50] for k in range(70, 73)]}]
bx = tf.ball_x(fl, 100)
check(np.isnan(bx[5]) and abs(bx[20] - 700) < 1e-6 and np.isnan(bx[45]) and np.isnan(bx[71]), bx[[5, 20, 45, 71]])
check(abs(tf.ball_x(fl, 50, f0=10)[10] - 700) < 1e-6, 'a clip that starts later in the ball file')
# 60 fps ball file mapped cleanly to 30 fps output frames
fl60 = [{'pts': [[k, 200 + 10 * k, 500, 6, 50] for k in range(20, 60)]}]
bx30 = tf.ball_x(fl60, 50, f0=0, fps=30.0, bfps=60.0)
check(abs(bx30[20] - 600.0) < 1e-6, f'60fps->30fps ball mapping: {bx30[20]}')
check(tf.flights_of('/no/such/file.npz')[0] == [], 'no ball file: no flights')
# active_player_x follows a sprinting player on the left over a taller stationary near player on the right
frames_tr = []
for q in range(40):
    frames_tr.append({
        0: [1600, 350, 1750, 900],                        # huge near player standing still on right (h=550)
        1: [250 + 8 * q, 500, 350 + 8 * q, 760],          # moving player running for the ball on left (h=260)
    })
apx = tf.active_player_x(frames_tr, fps=30.0)
check(apx[-1] < 960.0, f'moving player outweighs stationary tall near player: {apx[-1]}')
# 1200-column tall stage (v5+ larger vertical crop): centers at VX=360 and stays inside [0, 720]
w12 = tf.window([960.0] * n, ball, view=1200)
check(abs(tf.window([960.0] * n, None, view=1200)[75] - 360) < 1e-6, 'view=1200 centers at 360')
check(w12.max() <= tf.W - 1200 and w12.min() >= 0 and w12[85] > 550, (w12.min(), w12.max(), w12[85]))
# v8d (15 Dec 2026) 810-col tall stage: server at right baseline (x=1750) MUST be cleanly IN VIEW before and at serve!
n_srv = 190
ball_srv = np.full(n_srv, np.nan)
ball_srv[36:56] = np.linspace(1750.0, 1200.0, 20)
ball_srv[56:150] = np.linspace(1200.0, 100.0, 94)   # cross-court shot into deep near-left corner (x=100)!
ball_srv[150:190] = 100.0                            # play stays in near-left corner
w_srv = tf.window([960.0] * n_srv, ball_srv, fps=30.0, view=810, ball_first=True, serve_frame=36)
check(np.max(np.abs(np.diff(w_srv[:36]))) < 1e-6, f'pre-serve frames must stay rock-still: drift={np.max(np.abs(np.diff(w_srv[:36])))}')
check(w_srv[0] <= 1750.0 <= w_srv[0] + 810.0, f'right-edge server (x=1750) must be IN VIEW before/at serve: VX={w_srv[0]}')
check(w_srv[-1] < 25.0, f'deep near-left corner (x=100) must reach near-left edge (VX -> 0): VX={w_srv[-1]}')
# Sprinting left-corner chaser (x=120) outweighs an idle player on the right (x=1650)
frames_corner = []
for q in range(40):
    frames_corner.append({
        0: [1600, 350, 1750, 900],                        # idle player on right
        1: [max(60, 420 - 10 * q), 520, max(160, 520 - 10 * q), 800],  # sprinting into deep left corner
    })
apx_c = tf.active_player_x(frames_corner, fps=30.0)
check(apx_c[-1] < 650.0, f'sprinting left-corner chaser pulls anchor left: {apx_c[-1]}')
# Smooth velocity-limited pan never exceeds URGENT_SPEED and holds pre-serve still even with pre-serve ball noise
n_zz = 180
players_zz = np.array([960.0 + 80.0 * np.sin(k * 0.3) for k in range(n_zz)])
ball_zz = np.full(n_zz, np.nan)
ball_zz[60:180] = [960.0 + 420.0 * np.sin((k - 60) * 0.08) for k in range(120)]
w_zz = tf.window(players_zz, ball_zz, fps=30.0, view=810, ball_first=True, serve_frame=60)
check(np.max(np.abs(np.diff(w_zz[:60]))) < 1e-6, f'pre-serve stays rock-still: drift={np.max(np.abs(np.diff(w_zz[:60])))}')
spd_zz = np.abs(np.diff(w_zz)) * 30.0
check(float(spd_zz.max()) <= tf.URGENT_SPEED + 25.0, f'pan speed must stay velocity-capped: max={spd_zz.max():.1f} px/s')
# AH47 c0/c3 fix: stray pre-serve glass detection (x=60, 0.3s before serve) must NEVER pull pre-serve framing onto empty side glass!
n_s2 = 120
ball_stray = np.full(n_s2, np.nan)
ball_stray[24:28] = 60.0                          # stray reflection on left glass before serve (frame 36)
ball_stray[36:56] = np.linspace(380.0, 1200.0, 20)  # real serve launch from near-left server (x=380)
w_s2 = tf.window([960.0] * n_s2, ball_stray, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[380.0, 1300.0])
check(w_s2[0] + 150.0 <= 380.0 <= w_s2[0] + 660.0, f'server at x=380 must be cleanly framed with open court ahead (not empty glass): VX={w_s2[0]}')
check(w_s2[0] > 40.0, f'inward bias must avoid wasting left side on empty glass: VX={w_s2[0]}')
# AH48 body-clutter flight filter: short high-body clutter flight (body=0.9, travel=160) is ignored by ball_x()
fl_clutter = [{'body': 0.92, 'pts': [[k, 200 + 20 * k, 600, 6, 50] for k in range(10, 19)]}]
check(np.all(np.isnan(tf.ball_x(fl_clutter, 40))), 'short high-body clutter flight must be filtered out')
# AH48/AH50 reel-level combined gate: >= 90% cleaned ball frames in crop AND mean <= 4.0 px/f, p95 <= 15.0 px/f, reversals <= 0.35/s!
n_gate = 750  # 25 s at 30 fps
ball_gate = np.full(n_gate, np.nan)
for seg_i, (a_f, b_f, x0, x1) in enumerate([
    (36, 95, 580, 1180), (105, 165, 1160, 720), (180, 250, 740, 1320),
    (265, 340, 1300, 820), (355, 430, 840, 1280), (445, 530, 1260, 200),
    (545, 630, 240, 1150), (645, 725, 1120, 780),
]):
    ball_gate[a_f:b_f] = np.linspace(x0, x1, b_f - a_f)
    # Inject realistic +/-60 px detection jitter every 4th frame
    for k_j in range(a_f, b_f, 4):
        ball_gate[k_j] = float(np.clip(ball_gate[k_j] + (60.0 if (k_j // 4) % 2 == 0 else -60.0), 90.0, 1830.0))
# Inject AH50-style false frame-edge & 2-frame jump spikes (x=16, x=1909, 900px jump)
ball_gate[345] = 16.0
ball_gate[346] = 16.0
ball_gate[352] = 1909.0
ball_gate[353] = 1890.0
ball_gate[435] = 1780.0
ball_gate[436] = 1790.0
b_cl = tf.clean_ball_track(ball_gate, fps=30.0)
check(np.isnan(b_cl[345]) and np.isnan(b_cl[352]) and np.isnan(b_cl[435]), 'edge (16/1909) and 2-frame jump spikes must be cleaned out')
w_gate = tf.window([960.0] * n_gate, ball_gate, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[580.0, 1300.0])
dx_gate = np.diff(w_gate)
mean_pxf = float(np.mean(np.abs(dx_gate)))
p95_pxf = float(np.percentile(np.abs(dx_gate), 95))
dirs = [1 if d > 1.0 else (-1 if d < -1.0 else 0) for d in dx_gate]
nz_dirs = [d for d in dirs if d != 0]
rev_cnt = sum(1 for i in range(1, len(nz_dirs)) if nz_dirs[i] != nz_dirs[i - 1])
rev_rate = rev_cnt / (n_gate / 30.0)
ok_g = [k for k in range(36, n_gate) if not np.isnan(b_cl[k])]
biv_frac = sum(1 for k in ok_g if w_gate[k] <= b_cl[k] <= w_gate[k] + 810.0) / float(len(ok_g))
check(biv_frac >= 0.90, f'AH50 gate ball-in-view must be >= 90%: got {biv_frac * 100:.1f}%')
check(mean_pxf <= 4.0, f'AH50 gate mean pan must be <= 4.0 px/f: got {mean_pxf:.2f}')
check(p95_pxf <= 15.0, f'AH50 gate p95 pan must be <= 15.0 px/f: got {p95_pxf:.2f}')
check(rev_rate <= 0.35, f'AH50 gate reversals must be <= 0.35/s: got {rev_rate:.2f}/s ({rev_cnt} in 25s)')
check(float(w_gate[480:580].min()) < 160.0, f'offline pan reaches left corner without losing ball: {w_gate[480:580].min():.1f}')
# AH50 c0 repro: false x=16 at 11.0s followed by mid-right ball at 1050..1480 must NOT get stuck at VX=1 empty left glass!
n_c0 = 660
b_c0 = np.full(n_c0, np.nan)
b_c0[36:75] = np.linspace(1750.0, 800.0, 39)
b_c0[294:329] = np.linspace(620.0, 130.0, 35)
b_c0[330:332] = 16.0
b_c0[333:345] = np.linspace(1023.0, 970.0, 12)
b_c0[351:353] = 1909.0
b_c0[366:435] = np.linspace(1050.0, 1480.0, 69)
w_c0 = tf.window([960.0] * n_c0, b_c0, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[649.0, 1805.0])
bc0_cl = tf.clean_ball_track(b_c0, fps=30.0)
ok_c0 = [k for k in range(36, n_c0) if not np.isnan(bc0_cl[k])]
biv_c0 = sum(1 for k in ok_c0 if w_c0[k] <= bc0_cl[k] <= w_c0[k] + 810.0) / float(len(ok_c0))
check(biv_c0 >= 0.90 and w_c0[405] > 500.0, f'AH50 c0 repro must keep >=90% ball-in-view and track mid-right at 13.5s: biv={biv_c0:.2%}, VX@13.5s={w_c0[405]:.0f}')
# AH52 true zero-phase Lipschitz symmetry: forward & backward step responses are exact mirror images (no causal lag!)
step_arr = np.concatenate([np.full(30, 500.0), np.full(30, 1400.0)])
lzp = tf._lipschitz_zp(step_arr, 14.8)
check(abs((lzp[29] - 500.0) - (1400.0 - lzp[30])) < 1e-6 and float(np.max(np.abs(np.diff(lzp)))) <= 14.8 + 1e-6, 'zero-phase Lipschitz must be symmetric and strictly capped')
# AH52 fast cross-court whip (like AH51 c1/c3/c5): >= 90% in view, longest OUT <= 10 f, p95 <= 15.0, rev <= 0.35/s!
n_w = 600
b_w = np.full(n_w, np.nan)
for (f0, x0), (f1, x1) in zip(
    [(30, 960), (90, 960), (120, 180), (150, 1740), (180, 220), (240, 1050), (300, 900), (330, 1720), (360, 200), (420, 1300), (480, 600), (540, 1650)],
    [(90, 960), (120, 180), (150, 1740), (180, 220), (240, 1050), (300, 900), (330, 1720), (360, 200), (420, 1300), (480, 600), (540, 1650)],
):
    b_w[f0:f1] = np.linspace(x0, x1, f1 - f0)
w_w = tf.window([960.0] * n_w, b_w, fps=30.0, view=810, ball_first=True, serve_frame=30)
ok_w = [k for k in range(30, n_w) if not np.isnan(b_w[k])]
biv_w = sum(1 for k in ok_w if w_w[k] <= b_w[k] <= w_w[k] + 810.0) / float(len(ok_w))
cur_o = max_o = 0
for k in range(30, n_w):
    if not np.isnan(b_w[k]):
        if not (w_w[k] <= b_w[k] <= w_w[k] + 810.0):
            cur_o += 1
            if cur_o > max_o: max_o = cur_o
        else:
            cur_o = 0
dx_w = np.diff(w_w)
p95_w = float(np.percentile(np.abs(dx_w), 95))
check(biv_w >= 0.90 and max_o <= 14 and p95_w <= 15.0, f'AH52 whip gate failed: biv={biv_w:.2%}, max_out={max_o}f, p95={p95_w:.2f}')
# AH53 c5 cleaner: y>=1040 bottom edge & <6 frame / >3000 px/s teleport glitch (1819 -> 410 in 0.3s) are dropped!
b_c5 = np.full(120, np.nan)
by_c5 = np.full(120, 500.0)
b_c5[10:35] = 810.0
b_c5[36:39] = 1750.0; by_c5[36:39] = 1075.0   # bottom-edge false detections
b_c5[45:50] = 1805.0; by_c5[45:50] = 525.0    # 5-frame (< MIN_RUN=6) teleport glitch
b_c5[58:95] = 410.0;  by_c5[58:95] = 710.0    # sustained real play
bc5_cl = tf.clean_ball_track(b_c5, fps=30.0, ball_y=by_c5)
check(np.isnan(bc5_cl[37]) and np.isnan(bc5_cl[47]) and abs(bc5_cl[70] - 410.0) < 1e-6, 'c5 y>=1040 and 5-frame teleport must be cleaned')
# AH53 c4 cross-court serve release: right server (x=1650) serving cross-court to x=220 in 1.0 s keeps >= 94% in view!
n_c4 = 360
b_c4 = np.full(n_c4, np.nan)
for (f0, x0), (f1, x1) in zip(
    [(36, 1650), (66, 220), (110, 1480), (160, 620), (210, 1320), (265, 380)],
    [(66, 220), (110, 1480), (160, 620), (210, 1320), (265, 380), (330, 1280)],
):
    b_c4[f0:f1] = np.linspace(x0, x1, f1 - f0)
w_c4 = tf.window([960.0] * n_c4, b_c4, fps=30.0, view=810, ball_first=True, serve_frame=36)
ok_c4 = [k for k in range(36, n_c4) if not np.isnan(b_c4[k])]
biv_c4 = sum(1 for k in ok_c4 if w_c4[k] <= b_c4[k] <= w_c4[k] + 810.0) / float(len(ok_c4))
check(biv_c4 >= 0.94 and w_c4[0] <= 1650.0 <= w_c4[0] + 810.0, f'AH53 c4 cross-court serve failed: biv={biv_c4:.2%}, VX0={w_c4[0]:.0f}')
# AH54 ball_x own/quality priority: a competing own=0 false flight must NOT overwrite a winning real ball flight!
fl_real = {'own': 16, 'peak': 90.0, 'body': 0.1, 'pts': [[k, 400 + 20 * (k - 10), 500, 6, 90] for k in range(10, 26)]}
fl_fake = {'own': 0, 'peak': 30.0, 'body': 0.2, 'pts': [[k, 1600 - 15 * (k - 12), 500, 6, 30] for k in range(12, 26)]}
bx_own = tf.ball_x([fl_real, fl_fake], 40)
check(abs(bx_own[15] - 500.0) < 1e-6, f'competing own=0 flight must not overwrite real ball: got {bx_own[15]}')
# AH54 ZP-Center pan on sparse 25%-density rally with active players: keeps ball centered (>=75%) and NEVER backs away opposite (<=10%)!
n_sp = 600
tb_sp = np.full(n_sp, np.nan)
ob_sp = np.full(n_sp, np.nan)
pl_sp = np.full(n_sp, 960.0)
for (f0, x0), (f1, x1) in zip(
    [(30, 1550), (75, 580), (130, 1420), (185, 660), (235, 220), (285, 1650), (345, 780), (400, 1280), (450, 260), (505, 1520)],
    [(75, 580), (130, 1420), (185, 660), (235, 220), (285, 1650), (345, 780), (400, 1280), (450, 260), (505, 1520), (570, 650)],
):
    tb_sp[f0:f1] = np.linspace(x0, x1, f1 - f0)
    pl_sp[f0:f1] = 0.65 * tb_sp[f0:f1] + 0.35 * 960.0
for f0 in range(30, 560, 55):
    ob_sp[f0:min(570, f0 + 16)] = tb_sp[f0:min(570, f0 + 16)]
w_sp = tf.window(pl_sp, ob_sp, fps=30.0, view=810, ball_first=True, serve_frame=30)
ok_sp = [k for k in range(30, 570) if not np.isnan(tb_sp[k])]
biv_sp = sum(1 for k in ok_sp if w_sp[k] <= tb_sp[k] <= w_sp[k] + 810.0) / float(len(ok_sp))
ctr_sp = sum(1 for k in ok_sp if w_sp[k] + 162.0 <= tb_sp[k] <= w_sp[k] + 648.0) / float(len(ok_sp))
opp_sp = tf.opposite_dir_rate(w_sp, tb_sp, lock=30)
check(biv_sp >= 0.94 and ctr_sp >= 0.72 and opp_sp <= 0.10, f'AH54 ZP-Center sparse gate failed: biv={biv_sp:.2%}, ctr60={ctr_sp:.2%}, opp={opp_sp:.2%}')
# AH55 c4 near-left server lock: server at x=240 serving cross-court to x=1600 MUST stay inside frame at start (VX <= 120, never mid-court 466)!
n_nl = 180
b_nl = np.full(n_nl, np.nan)
b_nl[36:56] = np.linspace(260.0, 900.0, 20)
b_nl[56:95] = np.linspace(900.0, 1600.0, 39)
b_nl[95:160] = np.linspace(1600.0, 420.0, 65)
w_nl = tf.window([960.0] * n_nl, b_nl, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[240.0, 1450.0])
check(w_nl[0] <= 120.0 and w_nl[0] <= 240.0 <= w_nl[0] + 810.0, f'AH55 near-left server must stay in frame before serve: VX0={w_nl[0]:.0f}')
# AH55 1.5 s ball-gap + 4-player-average hysteresis: rev/s <= 0.35, opp <= 12%, obs_in >= 95%, ctr60 >= 80%!
n_h = 660
b_h = np.full(n_h, np.nan)
for (f0, x0), (f1, x1) in [
    ((30, 1650), (50, 1200)), ((95, 760), (115, 1180)), ((165, 1240), (185, 820)),
    ((235, 300), (258, 700)), ((305, 1480), (328, 1080)), ((378, 860), (400, 1180)),
    ((450, 340), (475, 820)), ((525, 1420), (550, 960)),
]:
    b_h[f0:f1] = np.linspace(x0, x1, f1 - f0)
w_h = tf.window([960.0] * n_h, b_h, fps=30.0, view=810, ball_first=True, serve_frame=30)
ok_h = [k for k in range(30, n_h) if not np.isnan(b_h[k])]
biv_h = sum(1 for k in ok_h if w_h[k] <= b_h[k] <= w_h[k] + 810.0) / float(len(ok_h))
ctr_h = sum(1 for k in ok_h if w_h[k] + 162.0 <= b_h[k] <= w_h[k] + 648.0) / float(len(ok_h))
opp_h = tf.opposite_dir_rate(w_h, b_h, lock=30)
dx_h = np.diff(w_h)
dirs_h = [1 if d > 1.0 else (-1 if d < -1.0 else 0) for d in dx_h]
nz_h = [d for d in dirs_h if d != 0]
rev_h = sum(1 for i in range(1, len(nz_h)) if nz_h[i] != nz_h[i - 1]) / (n_h / 30.0)
check(biv_h >= 0.95 and ctr_h >= 0.80 and opp_h <= 0.12 and rev_h <= 0.35, f'AH55 hysteresis gap gate failed: biv={biv_h:.2%}, ctr60={ctr_h:.2%}, opp={opp_h:.2%}, rev={rev_h:.2f}/s')
# AH56 c4 serve-window ball_x preservation: low-own/high-body near-left serve launch in [srv-0.5s, srv+1.8s] is kept!
fl_c4_srv = {'own': 1, 'peak': 40.0, 'body': 0.85, 'pts': [[k, 130 + 20 * (k - 68), 540, 6, 40] for k in range(68, 86)]}
fl_late_clutter = {'own': 0, 'peak': 35.0, 'body': 0.80, 'pts': [[k, 1500 - 12 * (k - 140), 500, 6, 35] for k in range(140, 152)]}
bx_srv = tf.ball_x([fl_c4_srv, fl_late_clutter], 180, fps=30.0, bfps=30.0, serve_frame=36)
check(not np.isnan(bx_srv[72]) and np.isnan(bx_srv[145]), 'AH56 ball_x must keep serve-window flight and still reject late own=0 clutter')
# AH56 c4 [57, 1589] near-left server lock: even if serve ball appears at +1.2s (or +2.5s), NEVER frame empty mid-court (VX=459)!
n_c4m = 210
b_c4m = np.full(n_c4m, np.nan)
b_c4m[110:145] = np.linspace(220.0, 1180.0, 35)
w_c4m = tf.window([960.0] * n_c4m, b_c4m, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[57.0, 1589.0])
check(w_c4m[0] <= 20.0, f'AH56 c4 [57, 1589] fallback must frame near-left server (VX0<=20), got VX0={w_c4m[0]:.0f}')
# AH56 c5 sharp wall-bounce brake: keeps biv>=98%, ctr60>=75%, opp<=8%, and calm mean<=5.0!
n_c5b = 750
b_c5b = np.full(n_c5b, np.nan)
pts_c5b = [(30, 950), (65, 1180), (95, 760), (130, 1220), (165, 240), (195, 980),
           (230, 1120), (260, 180), (295, 890), (330, 1250), (365, 83), (400, 960),
           (440, 1450), (480, 310), (520, 1080), (565, 420), (610, 1180), (655, 620), (710, 1050)]
for (f0, x0), (f1, x1) in zip(pts_c5b[:-1], pts_c5b[1:]):
    b_c5b[f0:f1] = np.linspace(x0, x1, f1 - f0)
for g0, g1 in [(70, 90), (140, 155), (205, 222), (305, 320), (410, 432), (530, 550), (620, 642)]:
    b_c5b[g0:g1] = np.nan
w_c5b = tf.window([960.0] * n_c5b, b_c5b, fps=30.0, view=810, ball_first=True, serve_frame=30)
ok_c5b = [k for k in range(30, n_c5b) if not np.isnan(b_c5b[k])]
biv_c5b = sum(1 for k in ok_c5b if w_c5b[k] <= b_c5b[k] <= w_c5b[k] + 810.0) / float(len(ok_c5b))
ctr_c5b = sum(1 for k in ok_c5b if w_c5b[k] + 162.0 <= b_c5b[k] <= w_c5b[k] + 648.0) / float(len(ok_c5b))
opp_c5b = tf.opposite_dir_rate(w_c5b, b_c5b, lock=30)
mn_c5b = float(np.mean(np.abs(np.diff(w_c5b))))
check(biv_c5b >= 0.98 and ctr_c5b >= 0.75 and opp_c5b <= 0.08 and mn_c5b <= 5.0, f'AH56 c5 bounce gate failed: biv={biv_c5b:.2%}, ctr60={ctr_c5b:.2%}, opp={opp_c5b:.2%}, mean={mn_c5b:.2f}')
# AH57 adjacent-court far-edge rejection (c0 29.60 x=1730, y=423) & interior-connected corner continuation (x=199->55)!
fl_adj = {'own': 12, 'peak': 60.0, 'body': 0.0, 'pts': [[k, 1680 + 8 * (k - 20), 420, 6, 60] for k in range(20, 32)]}
fl_corner = {'own': 10, 'peak': 70.0, 'body': 0.1, 'pts': [[k, max(50, 220 - 20 * (k - 5)), 600, 6, 70] for k in range(5, 16)]}
bx_adj = tf.ball_x([fl_adj, fl_corner], 60)
check(np.isnan(bx_adj[25]) and not np.isnan(bx_adj[14]) and abs(bx_adj[14] - 50.0) < 1e-6, f'AH57 must reject far adjacent-court x=1730,y=420 and keep corner continuation x=50: adj={bx_adj[25]}, cnr={bx_adj[14]}')
# AH57 Mac c0 corner gap (2.1s) + 1.7s gap: MUST hold near-left VX~0 (never drift to 582!) & never pan 1.7s early to 1097!
n_g0 = 300
b_g0 = np.full(n_g0, np.nan)
b_g0[30:55] = np.linspace(900.0, 199.0, 25)
b_g0[118:130] = np.linspace(698.0, 598.0, 12)
b_g0[181:200] = np.linspace(1680.0, 1780.0, 19)
w_g0 = tf.window([960.0] * n_g0, b_g0, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_g0[75] <= 20.0 and w_g0[145] <= 400.0, f'AH57 c0 gap hold failed: VX@75={w_g0[75]:.0f} (want<=20), VX@145={w_g0[145]:.0f} (want<=400)')
# AH57 Mac c3 01:36 near-right corner: MUST push all the way to VX=1110 and HOLD 1110 through tail (never drift back to 835)!
n_g3 = 180
b_g3 = np.full(n_g3, np.nan)
b_g3[30:90] = np.linspace(800.0, 1666.0, 60)
w_g3 = tf.window([960.0] * n_g3, b_g3, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_g3[89] >= 1060.0 and w_g3[130] >= 1105.0, f'AH57 c3 corner push/hold failed: VX@89={w_g3[89]:.0f}, VX@130={w_g3[130]:.0f}')
# v8f 00:19 corner-dig hold: near-left hitter (pid 3, x=49) vanishes at wall while watching partner (pid 2)
# stands at x~1019..1430 during a 2.6 s ball gap while ball enters left corner (900 -> 199) and re-appears
# on the left (698 -> 598) -> MUST HOLD THE LEFT CORNER (VX <= 120) and NEVER pan right onto the idle partner!
tf_frames = []
for q in range(180):
    px2 = 1019.0 + (411.0 * max(0, q - 60) / 120.0)
    fm = {2: [px2 - 40, 600, px2 + 40, 950]}
    if q < 60:
        fm[3] = [19, 600, 79, 950]
    tf_frames.append(fm)
ap_c0 = tf.active_player_x(tf_frames, fps=30.0)
b_tl = np.full(180, np.nan)
b_tl[30:55] = np.linspace(900.0, 199.0, 25)
b_tl[135:155] = np.linspace(698.0, 598.0, 20)
w_tl = tf.window(ap_c0, b_tl, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_tl[68] <= 35.0 and w_tl[105] <= 120.0, f'v8f 00:19 corner dig must hold left corner (never pan to idle partner): VX@68={w_tl[68]:.0f}, VX@105={w_tl[105]:.0f}')
# AH65/AH66 in-court gap stability: <= 1.25 s mid-court gap bridges smoothly b0 -> b1 without wandering to 1500!
b_inc = np.full(180, np.nan)
b_inc[30:55] = np.linspace(900.0, 700.0, 25)
b_inc[97:120] = np.linspace(720.0, 680.0, 23)
w_inc = tf.window([1500.0] * 180, b_inc, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(abs(w_inc[76] - w_inc[55]) <= 80.0, f'in-court gap must stay near b0 (no wander to 1500): VX@55={w_inc[55]:.0f}, VX@76={w_inc[76]:.0f}')
# Longer non-corner gap toward right-side next ball (598 -> 1350 over 3.0 s) glides calmly toward the next play.
b_ec = np.full(180, np.nan)
b_ec[30:55] = np.linspace(698.0, 598.0, 25)
b_ec[145:165] = np.linspace(1350.0, 1450.0, 20)
ap_ec = [1060.0 + 370.0 * max(0, q - 55) / 90.0 for q in range(180)]
w_ec = tf.window(ap_ec, b_ec, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_ec[145] >= 650.0 and w_ec[145] <= 1350.0 <= w_ec[145] + 810.0, f'long gap must reach next ball smoothly: VX@145={w_ec[145]:.0f}')
# AH61 c4 stationary & outward receiver-edge clutter inside serve window: bobbing (|dx|=18) AND outward-drifting
# (1580->1700, |dx|=120, trv=180, never entering interior) own=0 receiver blobs MUST be rejected!
fl_recv_bob = {'own': 0, 'peak': 40.0, 'body': 0.95, 'pts': [[k, 1580 + 2 * (k - 36), 600 + 8 * (k - 36), 6, 40] for k in range(36, 46)]}
fl_recv_edge = {'own': 0, 'peak': 45.0, 'body': 0.90, 'pts': [[k, 1580 + 12 * (k - 48), 600 + 13 * (k - 48), 6, 45] for k in range(48, 59)]}
fl_real_c4 = {'own': 0, 'peak': 50.0, 'body': 0.85, 'pts': [[k, 130 + 20 * (k - 70), 540, 6, 50] for k in range(70, 88)]}
bx_c4_fix = tf.ball_x([fl_recv_bob, fl_recv_edge, fl_real_c4], 180, fps=30.0, bfps=30.0, serve_frame=36)
w_c4_fix = tf.window([960.0] * 180, bx_c4_fix, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[57.0, 1589.0])
check(np.isnan(bx_c4_fix[40]) and np.isnan(bx_c4_fix[52]) and not np.isnan(bx_c4_fix[75]) and w_c4_fix[0] <= 20.0, f'AH61 c4 must reject bobbing/outward receiver clutter & start at VX<=20: bob={bx_c4_fix[40]}, edge={bx_c4_fix[52]}, srv={bx_c4_fix[75]}, VX0={w_c4_fix[0]:.0f}')
# AH65 c4 baseline serve_hint_x: even if the serve ball is missed, baseline server hint x=57 locks Start VX<=20!
b_c4_late = np.full(180, np.nan)
b_c4_late[60:80] = np.linspace(1640.0, 1200.0, 20)
w_c4_hint = tf.window([960.0] * 180, b_c4_late, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players=[57.0, 1589.0], serve_hint_x=57.0)
check(w_c4_hint[0] <= 20.0, f'AH65 c4 serve_hint_x=57 must lock Start VX<=20 despite opposite-side return: VX0={w_c4_hint[0]:.0f}')
# v8f 01:23 & 01:50 far-server framing: ALL 4 players (near + far) + 2D ball launch frames far server cleanly (>=150px margin)!
p_c3_all = [
    {'id': 0, 'x': 1648.0, 'y': 1060.0, 'far': False, 'wrist_spd': 0.02},
    {'id': 1, 'x': 712.0, 'y': 677.0, 'far': False, 'wrist_spd': 0.01},
    {'id': 2, 'x': 760.0, 'y': 420.0, 'far': True, 'wrist_spd': 0.12},
    {'id': 3, 'x': 1080.0, 'y': 430.0, 'far': True, 'wrist_spd': 0.02},
]
b_c3_far = np.full(120, np.nan)
b_c3_far[36:60] = np.linspace(770.0, 1370.0, 24)
w_c3_far = tf.window([1180.0] * 120, b_c3_far, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players_xy=p_c3_all, ball_launch_xy=(770.0, 410.0))
check(w_c3_far[0] + 150.0 <= 760.0 <= w_c3_far[0] + 660.0, f'v8f 01:23 far server P2 (x=760) must be centered with >=150px margin: VX0={w_c3_far[0]:.0f}')
p_c4_all = [
    {'id': 2, 'x': 1626.0, 'y': 1095.0, 'far': False, 'wrist_spd': 0.01},
    {'id': 0, 'x': 1040.0, 'y': 430.0, 'far': True, 'wrist_spd': 0.14},
]
w_c4_far = tf.window([1300.0] * 120, b_c3_far, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players_xy=p_c4_all, ball_launch_xy=(1045.0, 425.0))
check(w_c4_far[0] + 150.0 <= 1040.0 <= w_c4_far[0] + 660.0, f'v8f 01:50 far-right server (x=1040) must be centered (not 19px edge): VX0={w_c4_far[0]:.0f}')
# v8f end-to-end corner preservation through window(): deep corner ball [40..75] is NOT wiped by clean_ball_track!
b_deep = np.full(120, np.nan)
b_deep[30:50] = np.linspace(300.0, 45.0, 20)
b_deep[50:70] = np.linspace(45.0, 75.0, 20)
w_deep = tf.window([1200.0] * 120, b_deep, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_deep[55] <= 5.0 and w_deep[55] <= b_deep[55] <= w_deep[55] + 810.0, f'v8f deep corner x=45..75 must reach VX=0 (never wiped): VX@55={w_deep[55]:.0f}')
# v8f filter_body_flights rejects player-box-interior racket/skirt flights while keeping open-air flights!
tr_box = [{1: [380, 750, 540, 1100]} for _ in range(60)]
fl_racket = {'pts': [[10 + k, 448.0 - 7.0 * k, 890.0 + 5.0 * k] for k in range(10)]}
fl_air = {'pts': [[25 + k, 1300.0 - 40.0 * k, 650.0 - 15.0 * k] for k in range(10)]}
fl_kept = tf.filter_body_flights([fl_racket, fl_air], tr_box, 0.0, 0.0, fps=30.0, bfps=30.0)
check(len(fl_kept) == 1 and fl_kept[0] is fl_air, f'v8f filter_body_flights must reject racket-in-box flight: kept={len(fl_kept)}')
# AH80 c0 edge server x=1817 with ball_launch at x=1520 must STILL keep >= 95 px right-edge margin (VX0 >= 1102)!
p_c0_edge = [
    {'id': 2, 'x': 1817.0, 'y': 700.0, 'far': False, 'wrist_spd': 0.15},
    {'id': 0, 'x': 640.0, 'y': 680.0, 'far': False, 'wrist_spd': 0.02},
]
b_c0_e = np.full(120, np.nan)
b_c0_e[36:60] = np.linspace(1520.0, 720.0, 24)
w_c0_e = tf.window([960.0] * 120, b_c0_e, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players_xy=p_c0_edge, ball_launch_xy=(1520.0, 720.0))
check((w_c0_e[0] + 810.0 - 1817.0) >= 95.0, f'AH80 c0 edge server x=1817 must keep >= 95px margin: VX0={w_c0_e[0]:.1f}, margin={w_c0_e[0]+810-1817:.1f}')
# AH80 c3 01:26 side-hitter blind gap: ball flying right (1280->1480) into 1.1s blind gap must keep near-right hitter (x=1760) in frame!
b_side = np.full(180, np.nan)
b_side[30:55] = np.linspace(1100.0, 1490.0, 25)
b_side[92:130] = np.linspace(1320.0, 620.0, 38)
w_side = tf.window([960.0] * 180, b_side, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_side[68] + 810.0 >= 1760.0, f'AH80 c3 01:26 side hitter x=1760 must stay inside crop during blind gap: VX@68={w_side[68]:.0f}..{w_side[68]+810:.0f}')
# AH80 sparse cross-court rally: >=98% in-view, <=5% opposite-dir, p95 <= 15.0
n_sc2 = 750
b_sc2 = np.full(n_sc2, np.nan)
for f0, f1, x0, x1 in [
    (36, 75, 1650, 520), (105, 145, 420, 1580), (185, 220, 1720, 640),
    (260, 305, 480, 1420), (345, 380, 1520, 220), (425, 470, 310, 1380),
    (515, 560, 1480, 580), (600, 645, 500, 1620), (680, 725, 1550, 740),
]:
    b_sc2[f0:f1] = np.linspace(x0, x1, f1 - f0)
w_sc2 = tf.window([960.0] * n_sc2, b_sc2, fps=30.0, view=810, ball_first=True, serve_frame=36)
ok_sc2 = [k for k in range(36, n_sc2) if not np.isnan(b_sc2[k])]
biv_sc2 = sum(1 for k in ok_sc2 if w_sc2[k] <= b_sc2[k] <= w_sc2[k] + 810.0) / float(len(ok_sc2))
opp_sc2 = tf.opposite_dir_rate(w_sc2, b_sc2, lock=36)
p95_sc2 = float(np.percentile(np.abs(np.diff(w_sc2)), 95))
check(biv_sc2 >= 0.98 and opp_sc2 <= 0.05 and p95_sc2 <= 15.0, f'AH80 sparse cross-court failed: biv={biv_sc2:.2%}, opp={opp_sc2:.2%}, p95={p95_sc2:.2f}')
# AH81 regression 1: c0 fallback edge server x=1817 (ball_launch_xy=None, wrist_spd=0) keeps >=95px margin through srv_f..srv_f+5
p_c0_fb = [
    {'id': 2, 'x': 1817.0, 'y': 700.0, 'far': False, 'wrist_spd': 0.0},
    {'id': 0, 'x': 640.0, 'y': 680.0, 'far': False, 'wrist_spd': 0.0},
]
w_c0_fb = tf.window([960.0] * 120, b_c0_e, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players_xy=p_c0_fb, ball_launch_xy=None)
min_m_fb = min((w_c0_fb[k] + 810.0 - 1817.0) for k in range(0, 37))
check(min_m_fb >= 95.0, f'AH81 c0 fallback edge server must keep >= 95px margin at start & serve_frame: min_margin={min_m_fb:.1f}')
# AH81 regression 2: genuine 3-frame Viterbi bursts are preserved through window() (not wiped by clean_ball_track)
b_v3 = np.full(180, np.nan)
b_v3[30:50] = np.linspace(600.0, 950.0, 20)
b_v3[68:72] = np.linspace(1460.0, 1540.0, 4)
b_v3[95:125] = np.linspace(1320.0, 480.0, 30)
w_v3 = tf.window([960.0] * 180, b_v3, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_v3[70] <= b_v3[70] <= w_v3[70] + 810.0, f'AH81 4-frame Viterbi burst at x=1500 must stay in view: crop=[{w_v3[70]:.0f},{w_v3[70]+810:.0f}]')
# AH81 regression 3: 0.55s sideline blind gap (b0=1320 moving right) keeps near-right hitter (x=1740) inside crop
b_side2 = np.full(160, np.nan)
b_side2[30:55] = np.linspace(1050.0, 1340.0, 25)
b_side2[72:105] = np.linspace(1250.0, 620.0, 33)
w_side2 = tf.window([960.0] * 160, b_side2, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(w_side2[64] + 810.0 >= 1680.0, f'AH81 0.55s sideline blind gap must push crop right edge >= 1680 for near-right hitter: crop=[{w_side2[64]:.0f},{w_side2[64]+810:.0f}]')
# AH82 regression: ball_x() rejects physically impossible 2-point 4567 px/s far jump even when neighbour_ok=True (c3 01:26 fix)
fl_bad2 = {'neighbour_ok': True, 'own': 2, 'body': 0.0, 'pts': [[10, 304.0, 465.0], [12, 551.0, 346.0]]}
bx_bad2 = tf.ball_x([fl_bad2], 40, f0=0, fps=30.0, bfps=30.0)
check(np.all(np.isnan(bx_bad2)), f'AH82 2-point 4567 px/s jump must be rejected by ball_x(): got {bx_bad2[~np.isnan(bx_bad2)]}')
# AH82 regression: c0 edge server x=1817 with ball already flying left at serve_frame keeps >= 98px margin (ms_k fix!)
b_c0_left = np.full(120, np.nan)
b_c0_left[36:60] = np.linspace(1100.0, 500.0, 24)
w_c0_edge_ms = tf.window([960.0] * 120, b_c0_left, fps=30.0, view=810, ball_first=True, serve_frame=36, serve_players_xy=p_c0_edge, ball_launch_xy=(1520.0, 720.0))
min_m_edge = min((w_c0_edge_ms[0] + 810.0 - 1817.0), (w_c0_edge_ms[36] + 810.0 - 1817.0))
check(min_m_edge >= 95.0, f'AH82 c0 edge server must keep >= 95px margin even when ball is far left at serve_frame: min={min_m_edge:.1f}')
# AH83 regression 1: clean_ball_track preserves continuous 5-frame continuation after a long cross-court flight (endpoint dist=20px, even though median dist=610px!)
b_cont = np.full(100, np.nan)
b_cont[10:40] = np.linspace(400.0, 1500.0, 30)   # median=950, end=1500
b_cont[42:47] = np.linspace(1520.0, 1600.0, 5)   # median=1560, start=1520 (endpoint dist=20px!)
b_cont_cl = tf.clean_ball_track(b_cont, fps=30.0, min_run=3)
check(not np.isnan(b_cont_cl[44]), f'AH83 continuous 5-frame continuation must NOT be dropped as median teleport: {b_cont_cl[42:47]}')
# AH83 regression 2: zero-reversal 3-frame chord cap prevents single-frame opposite-dir spikes on bouncy rallies
b_c5r = np.full(240, np.nan)
for f0, f1, x0, x1 in [(30, 50, 920, 620), (54, 72, 660, 1280), (76, 94, 1240, 740), (98, 120, 780, 1340), (124, 150, 1300, 600), (154, 185, 650, 1220), (190, 225, 1180, 700)]:
    b_c5r[f0:f1] = np.linspace(x0, x1, f1 - f0)
w_c5r = tf.window([960.0] * 240, b_c5r, fps=30.0, view=810, ball_first=True, serve_frame=30)
opp_c5r = tf.opposite_dir_rate(w_c5r, b_c5r, lock=30)
check(opp_c5r <= 0.05, f'AH83 3f chord cap must keep opposite-dir <= 5% on bouncy rally: got {opp_c5r:.2%}')
# AH86/AH87 regression 1: stray bench flight (both short and long 1142->1887 bench-bound roll) conflicting 1 frame before rally ball (265) is dropped!
fl_ah86_bench = {'pts': [[int(99.47 * 60) + k * 2, 1739.0 + 16.0 * k, 654.0 + 6.0 * k] for k in range(10)], 'travel': 160.0, 'body': 0.0, 'own': 10}
fl_ah86_rally = {'pts': [[int(99.80 * 60) + k * 2, 265.0 + 25.0 * k, 175.0 + 15.0 * k] for k in range(10)], 'travel': 300.0, 'body': 0.0, 'own': 10}
bx_ah86 = tf.ball_x([fl_ah86_bench, fl_ah86_rally], 300, f0=int(95 * 60), fps=30.0, bfps=60.0)
check(int(np.sum(~np.isnan(bx_ah86[132:143]))) == 0 and int(np.sum(~np.isnan(bx_ah86[144:156]))) >= 8, 'AH86 stray bench ball must be dropped while keeping rally flight')
fl_ah87_long = {'pts': [[int(round(t * 60)), float(x), float(y)] for t, x, y in zip(np.linspace(98.83, 99.77, 29), np.linspace(1142.0, 1887.0, 29), np.linspace(588.0, 712.0, 29))], 'travel': 800.0, 'body': 0.0, 'own': 29}
bx_ah87 = tf.ball_x([fl_ah87_long, fl_ah86_rally], 300, f0=int(95 * 60), fps=30.0, bfps=60.0)
check(int(np.sum(~np.isnan(bx_ah87[115:143]))) == 0 and int(np.sum(~np.isnan(bx_ah87[144:156]))) >= 8, 'AH87 long bench-bound rolling flight conflicting with 1-frame-later rally flight must be dropped')
# AH86 regression 2: sideline hitter active-player gap (c3 01:26) reaches VX >= 1080 (framing near-right striker cleanly!)
n_w86 = 300
b_w86 = np.full(n_w86, np.nan)
b_w86[30:90] = np.linspace(800.0, 1150.0, 60)
b_w86[141:240] = np.linspace(1100.0, 700.0, 99)
t_w86 = np.full(n_w86, 1050.0)
t_w86[95:135] = np.interp(np.arange(95, 135), [95, 105, 111, 115, 120, 124, 129, 135], [1150, 1450, 1604, 1656, 1578, 1526, 1437, 1150])
vx_w86 = tf.window(t_w86, b_w86, fps=30.0, view=810, ball_first=True, serve_frame=30)
check(float(vx_w86[111:122].max()) >= 1080.0, f'AH86 sideline hitter gap must reach VX >= 1080: got {float(vx_w86[111:122].max()):.1f}')

# v9 6-rule overhaul tests (920 px crop, monotone PCHIP, 0.85 s live server-box hold, blind-gap hitters, serving-team lock)
import reel_qa as rq

# 1. Fritsch-Carlson PCHIP is provably 0-overshoot between every consecutive keyframe pair
pc_ts = [0, 30, 60, 100, 140]
pc_xs = [460.0, 1460.0, 500.0, 500.0, 1300.0]
pc_out = tf._pchip_interp(pc_ts, pc_xs, 150)
check(float(pc_out[:31].min()) >= 460.0 - 1e-6 and float(pc_out[:31].max()) <= 1460.0 + 1e-6, 'PCHIP segment 0 monotone')
check(float(pc_out[30:61].min()) >= 500.0 - 1e-6 and float(pc_out[30:61].max()) <= 1460.0 + 1e-6, 'PCHIP segment 1 monotone')
check(float(np.max(np.abs(pc_out[60:101] - 500.0))) < 1e-6, 'PCHIP flat plateau stays exact')

# 2. c3 (01:18) with view=920: live server id 0 box [1604..1915] -> [1514..1844] stays >= 95% unclipped across [0 .. serve_f + 24]!
n_c3_920 = 150
b_c3_920 = np.full(n_c3_920, np.nan)
b_c3_920[36:72] = np.linspace(1680.0, 420.0, 36)
tr_c3_920 = []
for q in range(n_c3_920):
    bx0 = 1604.0 if q < 42 else (1509.0 if q < 54 else 1514.0)
    bx1 = 1915.0 if q < 42 else (1920.0 if q < 54 else 1844.0)
    tr_c3_920.append({0: [bx0, 650.0, bx1, 1069.0], 1: [680.0, 600.0, 780.0, 920.0]})
srv_xy_c3 = [
    {'id': 0, 'x': 1759.5, 'y': 1069.0, 'far': False, 'wrist_spd': 0.056, 'box': [1604.0, 650.0, 1915.0, 1069.0]},
    {'id': 1, 'x': 730.0, 'y': 920.0, 'far': False, 'wrist_spd': 0.015, 'box': [680.0, 600.0, 780.0, 920.0]},
]
vx_c3_920 = tf.window(
    [1100.0] * n_c3_920, b_c3_920, fps=30.0, view=920, ball_first=True,
    serve_frame=36, serve_players_xy=srv_xy_c3, ball_launch_xy=(1680.0, 780.0),
    track_frames=tr_c3_920, serving_team=0, team_of={0: 0, 1: 0},
)
srv_chk_c3 = rq.check_server_framing(
    vx_c3_920, 36, srv_xy_c3, ball_launch_xy=(1680.0, 780.0),
    serving_team=0, team_of={0: 0, 1: 0}, track_frames=tr_c3_920, view=920.0, fps=30.0, first_ball_x=1680.0,
)
check(srv_chk_c3['ok'] and srv_chk_c3['min_body_frac'] >= 0.94, f'c3 920px serve-box hold failed: {srv_chk_c3}')

# 3. c0 edge server x=1817 + first_ball_x=1000 BOTH fit simultaneously inside 920 px crop!
srv_xy_c0 = [
    {'id': 2, 'x': 1817.0, 'y': 760.0, 'far': False, 'wrist_spd': 0.14, 'box': [1750.0, 580.0, 1884.0, 940.0]},
    {'id': 0, 'x': 640.0, 'y': 740.0, 'far': False, 'wrist_spd': 0.01, 'box': [590.0, 560.0, 690.0, 920.0]},
]
b_c0_920 = np.full(120, np.nan)
b_c0_920[40:65] = np.linspace(1000.0, 480.0, 25)
vx_c0_920 = tf.window(
    [960.0] * 120, b_c0_920, fps=30.0, view=920, ball_first=True,
    serve_frame=36, serve_players_xy=srv_xy_c0, ball_launch_xy=(1760.0, 740.0),
)
check(vx_c0_920[0] <= 1000.0 <= vx_c0_920[0] + 920.0 and vx_c0_920[0] + 920.0 - 1817.0 >= 100.0,
      f'c0 920px must fit BOTH edge server x=1817 and launch ball x=1000: VX0={vx_c0_920[0]:.1f}')

# 4. Blind-gap active hitter framing (TrackNet 100% NaN across 2.5s gap, hits_frames + wrist_by_hit guide pan!)
n_bl = 240
b_bl = np.full(n_bl, np.nan)
b_bl[30:55] = np.linspace(960.0, 1200.0, 25)
b_bl[165:210] = np.linspace(400.0, 1100.0, 45)
tr_bl = [{0: [1580.0, 580.0, 1740.0, 960.0], 1: [160.0, 580.0, 320.0, 960.0]} for _ in range(n_bl)]
hits_bl = [85, 130]
wbh_bl = {85: {0: 0.24, 1: 0.02}, 130: {0: 0.02, 1: 0.26}}
vx_bl = tf.window(
    [960.0] * n_bl, b_bl, fps=30.0, view=920, ball_first=True,
    serve_frame=30, hits_frames=hits_bl, track_frames=tr_bl, wrist_by_hit=wbh_bl,
)
h_chk = rq.check_hitter_in_frame(vx_bl, hits_bl, tr_bl, wrist_by_hit=wbh_bl, ball_x=[None if np.isnan(x) else float(x) for x in b_bl], serve_idx=30, dead_idx=220, fps=30.0, view=920.0)
sm_chk = rq.check_pan_smoothness(vx_bl, [None if np.isnan(x) else float(x) for x in b_bl], 30, 220, fps=30.0, view=920.0)
check(h_chk['ok'] and h_chk['framed_rate'] == 1.0 and not h_chk['blind_wrong_side'], f'blind-gap hitter framing failed: {h_chk}')
check(sm_chk['max_pxf'] <= 22.5 and sm_chk['max_rev_3s'] <= 2 and not sm_chk['overshoots'], f'blind-gap smoothness failed: {sm_chk}')

# 5. Unlabelled court tracklets are merged cleanly by track_frames_with_unlabelled without naming them
tr_unlab = {
    't0': 0.0, 'fps': 30.0, 'players': {'1': {'f': [0, 10], 'box': [[200, 500, 320, 900], [210, 500, 330, 900]], 'head': [[260, 500], [270, 500]]}},
    'unlabelled': [{'id': -1, 'zone': 'far', 'f': [0, 10], 'box': [[1200, 350, 1280, 520], [1220, 350, 1300, 520]], 'kp': [], 'head': [[1240, 350], [1260, 350]]}],
}
fr_u = tf.track_frames_with_unlabelled(tr_unlab, off=0, nf=11)
check(1 in fr_u[5] and -1 in fr_u[5] and abs(fr_u[5][-1][0] - 1210.0) < 1e-6, f'unlabelled tracklets merge failed: {fr_u[5]}')

# 6. AH90 c0 repro: server stepping right to x1=1920 during pre-serve lock [0..lock] stays 100% unclipped (VX=1000)
n_c0_step = 150
b_c0_step = np.full(n_c0_step, np.nan)
b_c0_step[42:80] = np.linspace(1000.0, 420.0, 38)
tr_c0_step = [{2: [1750.0, 580.0, 1884.0, 940.0], 0: [590.0, 560.0, 690.0, 920.0]} for _ in range(n_c0_step)]
for k in range(30, 46):
    tr_c0_step[k][2] = [1800.0, 580.0, 1920.0, 940.0]  # server leans to right edge at +1.3s
srv_xy_c0s = [
    {'id': 2, 'x': 1817.0, 'y': 760.0, 'far': False, 'wrist_spd': 0.14, 'box': [1750.0, 580.0, 1884.0, 940.0]},
    {'id': 0, 'x': 640.0, 'y': 740.0, 'far': False, 'wrist_spd': 0.01, 'box': [590.0, 560.0, 690.0, 920.0]},
]
vx_c0s = tf.window(
    [960.0] * n_c0_step, b_c0_step, fps=30.0, view=920, ball_first=True,
    serve_frame=39, serve_players_xy=srv_xy_c0s, track_frames=tr_c0_step, serving_team=1, team_of={0: 0, 2: 1},
)
srv_c0s = rq.check_server_framing(
    vx_c0s, 39, srv_xy_c0s, serving_team=1, team_of={0: 0, 2: 1},
    track_frames=tr_c0_step, view=920.0, fps=30.0, first_ball_x=1000.0,
)
check(srv_c0s['ok'] and srv_c0s['min_body_frac'] >= 0.98, f'AH90 c0 +1.3s server-step must stay unclipped: {srv_c0s}')

# 7. AH90 c2/c4 repro: blind-gap right-side striker at x=[1544, 1881] framed >=88% with zero wrong-side misses
n_c4h = 240
b_c4h = np.full(n_c4h, np.nan)
b_c4h[30:70] = np.linspace(620.0, 880.0, 40)
b_c4h[160:210] = np.linspace(920.0, 680.0, 50)
tr_c4h = [{2: [1544.0, 560.0, 1881.0, 960.0], 0: [520.0, 560.0, 680.0, 940.0]} for _ in range(n_c4h)]
hits_c4h = [115]
wbh_c4h = {115: {2: 0.25, 0: 0.02}}
vx_c4h = tf.window(
    [760.0] * n_c4h, b_c4h, fps=30.0, view=920, ball_first=True,
    serve_frame=30, hits_frames=hits_c4h, track_frames=tr_c4h, wrist_by_hit=wbh_c4h,
)
hc_c4h = rq.check_hitter_in_frame(
    vx_c4h, hits_c4h, tr_c4h, wrist_by_hit=wbh_c4h,
    ball_x=[None if np.isnan(x) else float(x) for x in b_c4h], serve_idx=30, dead_idx=220, fps=30.0, view=920.0,
)
check(hc_c4h['ok'] and hc_c4h['framed_rate'] == 1.0 and not hc_c4h['blind_wrong_side'], f'AH90 c4 blind-gap hitter failed: {hc_c4h}')

# 8. AH90 c1/c3 repro: 920px rapid cross-court noisy rally clears rev<=0.45/s, max_rev_3s<=2, max_pxf<24, 0 overshoots, opp<=10%
n_c1r = 540
b_c1r = np.full(n_c1r, np.nan)
segs_c1 = [(30, 800), (75, 1380), (115, 620), (160, 1460), (205, 520), (255, 1320), (305, 480), (360, 1420), (420, 660), (490, 1180)]
for (f0, x0), (f1, x1) in zip(segs_c1[:-1], segs_c1[1:]):
    b_c1r[f0:f1] = np.linspace(x0, x1, f1 - f0)
    for kj in range(f0, f1):
        jit = 14.0 * np.sin(kj * 1.7) + (45.0 if kj % 19 == 0 else (-45.0 if kj % 23 == 0 else 0.0))
        b_c1r[kj] = float(np.clip(b_c1r[kj] + jit, 80.0, 1840.0))
vx_c1r = tf.window([960.0] * n_c1r, b_c1r, fps=30.0, view=920, ball_first=True, serve_frame=30)
sm_c1r = rq.check_pan_smoothness(vx_c1r, [None if np.isnan(x) else float(x) for x in b_c1r], 30, 500, fps=30.0, view=920.0)
ct_c1r = rq.check_ball_containment(vx_c1r, [None if np.isnan(x) else float(x) for x in b_c1r], 30, 500, fps=30.0, view=920.0)
check(sm_c1r['ok'] and ct_c1r['ok'], f'AH90 c1/c3 920px corridor smoothness/containment failed: sm={sm_c1r} ct={ct_c1r}')

# 9. AH92 c1+c2 repro: distant standing player with wrist jitter is ignored when ball is visible (camera stays on real ball/striker!),
# while a genuine blind-gap striker P2 with opposing player-centroid drift IS framed 100%!
n_a91 = 360
b_a91 = np.full(n_a91, np.nan)
b_a91[30:95] = np.linspace(600.0, 740.0, 65)    # visible ball next to P1 [460, 620] while distant idle P0 [1560, 1878] has wrist jitter
b_a91[95:165] = np.linspace(740.0, 640.0, 70)
p_a91 = np.full(n_a91, 960.0)
p_a91[165:270] = np.linspace(960.0, 560.0, 105)
p_a91[270:] = 560.0
tr_a91 = [{0: [1560.0, 560.0, 1878.0, 960.0], 1: [460.0, 560.0, 620.0, 960.0], 2: [1339.0, 560.0, 1492.0, 940.0]} for _ in range(n_a91)]
hits_a91 = [90, 260]
wbh_a91 = {90: {0: 0.24, 1: 0.06, 2: 0.01}, 260: {2: 0.25, 0: 0.02, 1: 0.02}}
vx_a91 = tf.window(
    p_a91, b_a91, fps=30.0, view=920, ball_first=True,
    serve_frame=30, hits_frames=hits_a91, track_frames=tr_a91, wrist_by_hit=wbh_a91,
)
hc_a91 = rq.check_hitter_in_frame(
    vx_a91, hits_a91, tr_a91, wrist_by_hit=wbh_a91,
    ball_x=[None if np.isnan(x) else float(x) for x in b_a91], serve_idx=30, dead_idx=340, fps=30.0, view=920.0,
)
sm_a91 = rq.check_pan_smoothness(vx_a91, [None if np.isnan(x) else float(x) for x in b_a91], 30, 340, fps=30.0, view=920.0)
ct_a91 = rq.check_ball_containment(vx_a91, [None if np.isnan(x) else float(x) for x in b_a91], 30, 340, fps=30.0, view=920.0)
check(hc_a91['ok'] and hc_a91['framed_rate'] == 1.0 and not hc_a91['blind_wrong_side'],
      f'AH92 ball-proximity + blind-gap hitter failed: {hc_a91}')
check(ct_a91['ok'] and sm_a91['mean_pxf'] <= 5.0 and sm_a91['max_pxf'] < 24.0 and not sm_a91['overshoots'],
      f'AH92 distant-wrist must not drop ball or overshoot: sm={sm_a91} ct={ct_a91}')

# 10. AH91 c1/c3 repro: 920px rapid 3s back-and-forth burst clears rev/s<=0.45, max_rev_3s<=2, moff<=170, 0 overshoots
n_b91 = 600
b_b91 = np.full(n_b91, np.nan)
segs_b91 = [
    (30, 880), (65, 1340), (92, 680), (118, 1360), (144, 700), (175, 1320),
    (230, 560), (300, 1400), (370, 520), (450, 1380), (540, 720),
]
for (f0, x0), (f1, x1) in zip(segs_b91[:-1], segs_b91[1:]):
    b_b91[f0:f1] = np.linspace(x0, x1, f1 - f0)
vx_b91 = tf.window([960.0] * n_b91, b_b91, fps=30.0, view=920, ball_first=True, serve_frame=30)
sm_b91 = rq.check_pan_smoothness(vx_b91, [None if np.isnan(x) else float(x) for x in b_b91], 30, 560, fps=30.0, view=920.0)
ct_b91 = rq.check_ball_containment(vx_b91, [None if np.isnan(x) else float(x) for x in b_b91], 30, 560, fps=30.0, view=920.0)
check(sm_b91['ok'] and ct_b91['ok'], f'AH91 burst+moff 920px failed: sm={sm_b91} ct={ct_b91}')

# 11. AH92 c0/c3 repro: jittery +/-6px YOLO server box during [serve_f .. serve_f + 0.85s] must cause ZERO micro-reversals!
n_sj = 180
b_sj = np.full(n_sj, np.nan)
b_sj[36:120] = np.linspace(1620.0, 520.0, 84)
tr_sj = []
for q in range(n_sj):
    jit_s = 6.0 if (q % 2 == 0) else -6.0
    tr_sj.append({0: [1604.0 + jit_s, 650.0, 1900.0 + jit_s, 1069.0], 1: [680.0, 600.0, 780.0, 920.0]})
srv_xy_sj = [{'id': 0, 'x': 1752.0, 'y': 1069.0, 'far': False, 'wrist_spd': 0.14, 'box': [1604.0, 650.0, 1900.0, 1069.0]}]
vx_sj = tf.window(
    [1000.0] * n_sj, b_sj, fps=30.0, view=920, ball_first=True,
    serve_frame=36, serve_players_xy=srv_xy_sj, ball_launch_xy=(1620.0, 780.0),
    track_frames=tr_sj, serving_team=0, team_of={0: 0, 1: 0},
)
sm_sj = rq.check_pan_smoothness(vx_sj, [None if np.isnan(x) else float(x) for x in b_sj], 36, 120, fps=30.0, view=920.0)
check(sm_sj['max_rev_3s'] <= 1, f'AH92 jittery server box must not cause micro-reversals: {sm_sj}')

# 12. AH93 c0 repro: server leans right to x1=1920 at f=lock+2 (+1.3s follow-through) -> init_x must start at VX=1000!
n_c0f = 150
b_c0f = np.full(n_c0f, np.nan)
b_c0f[44:95] = np.linspace(1120.0, 480.0, 51)
tr_c0f = [{2: [1760.0, 580.0, 1895.0, 940.0], 0: [590.0, 560.0, 690.0, 920.0]} for _ in range(n_c0f)]
for q in range(39, 52):  # leans to right glass AFTER lock=37 during follow-through!
    tr_c0f[q][2] = [1805.0, 580.0, 1920.0, 940.0]
srv_xy_c0f = [{'id': 2, 'x': 1827.5, 'y': 760.0, 'far': False, 'wrist_spd': 0.16, 'box': [1760.0, 580.0, 1895.0, 940.0]}]
vx_c0f = tf.window(
    [960.0] * n_c0f, b_c0f, fps=30.0, view=920, ball_first=True,
    serve_frame=37, serve_players_xy=srv_xy_c0f, track_frames=tr_c0f, serving_team=1, team_of={0: 0, 2: 1},
)
srv_c0f = rq.check_server_framing(
    vx_c0f, 37, srv_xy_c0f, serving_team=1, team_of={0: 0, 2: 1},
    track_frames=tr_c0f, view=920.0, fps=30.0, first_ball_x=1120.0,
)
check(srv_c0f['ok'] and srv_c0f['min_body_frac'] >= 0.98 and vx_c0f[0] >= 999.0,
      f'AH93 c0 follow-through server lean must lock VX=1000: {srv_c0f} VX0={vx_c0f[0]:.1f}')

# 13. AH94-AH96 c1 repro: 4-frame 30px V-dip with edge-glancing balls (791, 782 = 23px inside flattened crop) + already-out glitch (643)
c_dip = np.array(
    [1186.0] * 10 + [1195.0, 1205.0, 1210.0] + [1219.0] * 4 + [1209.0, 1200.0, 1190.0, 1200.0, 1209.0, 1219.0, 1228.0] + [1237.0] * 20,
    float,
)
b_dip = np.full(len(c_dip), 1200.0)
b_dip[16] = 915.0  # f332
b_dip[17] = 791.0  # f333 (32px inside flattened crop [759..1679])
b_dip[18] = 782.0  # f334 (23px inside flattened crop [759..1679] — rejected by 30px safe_r before AH97!)
b_dip[19] = 643.0  # f335 unreachable glitch ball already outside dipped crop!
b_dip[20:24] = np.nan
hb_dip = {q: (1270.0, 1460.0) for q in range(20, 25)}  # AH97 c1 f336-340 hitter_bounds already outside input path!
c_dip_cl = tf._flatten_short_reversals(c_dip, b_dip, 0, len(c_dip), vw=920.0, fps=30.0, hitter_bounds=hb_dip)
sm_dip = rq.check_pan_smoothness(c_dip_cl - 460.0, [None if np.isnan(x) else float(x) for x in b_dip], 0, len(c_dip), fps=30.0, view=920.0)
check(sm_dip['max_rev_3s'] == 0, f'AH97 c1 4-frame 30px V-dip with 23px-inside ball + glitch + already-out hitter_bounds must flatten to 0 reversals: {sm_dip}')

# 14. AH94 c2 repro: long flat post-dead tail must NOT mask restless active-rally mean speed (> 5.0 px/f)
n_dt = 660
b_dt = np.full(n_dt, np.nan)
segs_dt = [(30, 1480), (110, 480), (195, 1460), (285, 500), (375, 1420), (454, 480)]
for (f0, x0), (f1, x1) in zip(segs_dt[:-1], segs_dt[1:]):
    b_dt[f0:f1] = np.linspace(x0, x1, f1 - f0)
# 200 frames (6.7s) of flat post-dead tail [460..660]
vx_dt = tf.window([960.0] * n_dt, b_dt, fps=30.0, view=920, ball_first=True, serve_frame=30, dead_frame=460)
sm_dt = rq.check_pan_smoothness(vx_dt, [None if np.isnan(x) else float(x) for x in b_dt], 30, 460, fps=30.0, view=920.0)
check(sm_dt['mean_pxf'] <= 5.0 and sm_dt['max_rev_3s'] <= 2, f'AH94 active-rally speed must stay <=5.0 despite long dead tail: {sm_dt}')

# 15. AH96 c2 repro: dead-end out-of-crop ball reappearance 1 frame before dead_frame after a >=3-frame gap must NOT whip +22.4 px/f
b_tail = b_dt.copy()
b_tail[454:459] = np.nan
b_tail[459] = 1052.0  # f = dead_frame - 1 (reappears out-of-crop after 5-frame gap)
b_tail[460] = 1047.0  # f = dead_frame
b_tail[475:515] = 1120.0  # post-dead rolling ball after dead_frame
vx_tail = tf.window([960.0] * n_dt, b_tail, fps=30.0, view=920, ball_first=True, serve_frame=30, dead_frame=460)
tail_dx = abs(float(vx_tail[459]) - float(vx_tail[458]))
sm_tail = rq.check_pan_smoothness(vx_tail, [None if np.isnan(x) else float(x) for x in b_tail], 30, 460, fps=30.0, view=920.0)
check(tail_dx < 5.0 and sm_tail['mean_pxf'] <= 5.0,
      f'AH96 c2 dead-end reappearance 1f before dead_frame must not whip (+22.4): tail_dx={tail_dx:.1f} sm={sm_tail}')

# 16. AH105 QA v2.2 C2 cinema pan + 36px server arm breathing room on 920px v9 crops
n_c2 = 420
b_c2 = np.full(n_c2, np.nan)
segs_c2 = [(36, 1780), (75, 160), (125, 1740), (175, 220), (230, 1520), (290, 340), (350, 1680), (400, 960)]
for (f0, x0), (f1, x1) in zip(segs_c2[:-1], segs_c2[1:]):
    b_c2[f0:f1] = np.linspace(x0, x1, f1 - f0)
vx_c2 = tf.window([960.0] * n_c2, b_c2, fps=30.0, view=920, ball_first=True, serve_frame=36)
sm_c2 = rq.check_pan_smoothness(vx_c2, [None if np.isnan(x) else float(x) for x in b_c2], 36, n_c2, fps=30.0, view=920.0)
check(
    sm_c2['max_accel_pxf2'] <= 2.5 and sm_c2['jolt_frames'] == 0 and not sm_c2['twitches'] and sm_c2['max_pxf'] <= 16.5,
    f'AH105 920px C2 pan must pass QA v2.2 (accel<=2.5, 0 jolts, 0 twitches, max<=16.5): {sm_c2}',
)
# Server arm breathing room: server box x=[1750..1870] keeps >= 36px right-edge margin at +0.0s (VX0 + 920 >= 1906)
tr_arm = [{2: [1750.0, 580.0, 1870.0, 940.0], 0: [590.0, 560.0, 690.0, 920.0]} for _ in range(120)]
b_arm = np.full(120, np.nan)
b_arm[36:90] = np.linspace(1250.0, 480.0, 54)
srv_arm = [{'id': 2, 'x': 1810.0, 'y': 760.0, 'far': False, 'wrist_spd': 0.16, 'box': [1750.0, 580.0, 1870.0, 940.0]}]
vx_arm = tf.window(
    [960.0] * 120, b_arm, fps=30.0, view=920, ball_first=True,
    serve_frame=36, serve_players_xy=srv_arm, track_frames=tr_arm, serving_team=1, team_of={0: 0, 2: 1},
)
check(
    vx_arm[0] + 920.0 >= 1870.0 + 36.0 - 1e-6,
    f'AH105 server box [1750..1870] must get >=36px arm breathing room at +0.0s: VX0={vx_arm[0]:.1f} right={vx_arm[0]+920:.1f}',
)

# 17. Pan ease (owner review, 18 Dec 2026): no stop-go jolts. Every start, stop and turn is a ramp of
# at most EASE_MAX_ACC px/f^2, the pre-serve hold stays exactly still, no new reversal, no higher peak speed,
# at most EASE_MAX_PXF on >= 880 px crops, and no QA v2.2 twitch at a full-speed turn.
def _revs(path, lo, thr=1.0):
    cnt, last = 0, 0
    for d in np.diff(np.asarray(path, float))[lo:]:
        cd = 1 if d > thr else (-1 if d < -thr else 0)
        if cd:
            if last and cd != last:
                cnt += 1
            last = cd
    return cnt


c_step = np.concatenate([np.full(30, 1200.0), 1200.0 - 14.8 * np.arange(1, 41), np.full(60, 1200.0 - 14.8 * 40)])
e_step = tf._ease_pan(c_step, lock=30, fps=30.0, view=920.0)
acc_step = float(np.max(np.abs(np.diff(e_step, 2)[28:])))
check(np.all(e_step[:30] == 1200.0), f'ease must keep the pre-serve hold exactly still: {e_step[:30]}')
check(acc_step <= tf.EASE_MAX_ACC + 0.01, f'ease still->full-speed step must ramp (<= {tf.EASE_MAX_ACC} px/f^2): got {acc_step:.2f}')
check(float(np.max(np.abs(np.diff(e_step)))) <= 14.8 + 1e-3, 'ease must not raise the peak pan speed')
check(_revs(e_step, 29) == 0 and abs(e_step[-1] - c_step[-1]) < 1.0,
      f'ease step must add no reversal and arrive where the plan stops: revs={_revs(e_step, 29)}, end={e_step[-1]:.1f}')
sm_step = rq.check_pan_smoothness(list(e_step - 460.0), [None] * len(e_step), 30, len(e_step), fps=30.0, view=920.0)
check(sm_step['max_accel_pxf2'] <= 2.35 and sm_step['jolt_frames'] == 0,
      f'QA v2.2 must see <= 2.35 px/f^2 including the step out of the still hold: {sm_step}')
c_turn = np.concatenate([np.full(20, 700.0), 700.0 + 14.8 * np.arange(1, 31), 700.0 + 14.8 * 30 - 14.8 * np.arange(1, 31), np.full(40, 700.0)])
e_turn = tf._ease_pan(c_turn, lock=0, fps=30.0, view=920.0)
acc_turn = float(np.max(np.abs(np.diff(e_turn, 2))))
check(acc_turn <= tf.EASE_MAX_ACC + 0.01 and _revs(e_turn, 0) == _revs(c_turn, 0) == 1,
      f'ease of a full-speed turn must stay one smooth reversal: acc={acc_turn:.2f}, revs={_revs(e_turn, 0)}')
sm_turn = rq.check_pan_smoothness(list(e_turn - 460.0), [None] * len(e_turn), 0, len(e_turn), fps=30.0, view=920.0)
sm_turn_raw = rq.check_pan_smoothness(list(c_turn - 460.0), [None] * len(c_turn), 0, len(c_turn), fps=30.0, view=920.0)
check(sm_turn['max_accel_pxf2'] <= 2.35 and not sm_turn['twitches']
      and sm_turn_raw['max_accel_pxf2'] > 2.5 and sm_turn_raw['twitches'],
      f'QA v2.2 must flag the raw turn (jolt + twitch) and not the eased one: raw={sm_turn_raw} eased={sm_turn}')
c_fast = np.concatenate([np.full(20, 600.0), 600.0 + 22.4 * np.arange(1, 21), np.full(40, 600.0 + 22.4 * 20)])
e_fast = tf._ease_pan(c_fast, lock=0, fps=30.0, view=920.0)
check(float(np.max(np.abs(np.diff(e_fast)))) <= tf.EASE_MAX_PXF + 1e-3,
      f'ease must cap a 22.4 px/f plan at {tf.EASE_MAX_PXF} px/f on a 920 px crop')
# End to end through window(): the AH52 whip and the AH53 cross-court serve (810 px) now pan without jolts
for nm_e, w_e, lk_e in (('AH52 whip', w_w, 30), ('AH53 c4 serve', w_c4, 36)):
    jump_e = float(np.max(np.abs(np.diff(w_e, 2)[lk_e - 2:])))
    check(jump_e <= 2.5 and float(np.ptp(w_e[:lk_e])) == 0.0,
          f'{nm_e} window must ease every corner (<= 2.5 px/f^2) and hold still before serve: jump={jump_e:.2f}')

# 17. AH122 c5 f=384..393 repro: ball reappearing off-left 1 frame after a right-side hit must keep out_streak <= 3 with 0 jolts / 0 twitches
n_c5r = 460
b_c5r = np.full(n_c5r, np.nan)
b_c5r[30:376] = 980.0
for _i_c5, _bx_c5 in enumerate([466.1, 484.3, 503.4, 523.6, 544.8, 567.2, 591.0, 616.0, 642.2, 670.0, 700.0]):
    b_c5r[385 + _i_c5] = _bx_c5
b_c5r[396:450] = np.linspace(730.0, 1650.0, 54)
ha_c5r = [(384, 1390.0, 1280.0, 1500.0, False), (401, 1500.0, 1400.0, 1600.0, False), (415, 1808.0, 1696.0, 1920.0, False)]
want_c5r = np.full(n_c5r, 980.0)
f_c5r, pg_c5r = tf._fuse_ball_players_ex(b_c5r, want_c5r, fps=30.0, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=36)
m_c5r, hb_c5r = tf._corridor_taut_pan(b_c5r, f_c5r, want_c5r, pg_c5r, ha_c5r, {}, 36, 980.0, 920.0, 14.8, fps=30.0, dead_frame=445)
e_c5r = tf._ease_pan(m_c5r, lock=36, fps=30.0, ball=b_c5r, ball_clean=b_c5r, view=920.0, srv_box_bounds={}, hitter_bounds=hb_c5r)
vx_c5r = [float(x) - 460.0 for x in e_c5r]
bl_c5r = [None if np.isnan(x) else float(x) for x in b_c5r]
cnt_c5r = rq.check_ball_containment(vx_c5r, bl_c5r, 36, 445, fps=30.0, view=920.0)
sm_c5r = rq.check_pan_smoothness(vx_c5r, bl_c5r, 36, 445, fps=30.0, view=920.0)
check(cnt_c5r['ok'] and cnt_c5r['max_out_streak'] <= 3 and sm_c5r['ok'] and sm_c5r['jolt_frames'] == 0 and not sm_c5r['twitches'],
      f'AH122 c5 f=384-393 must pass containment (<=3f) and smoothness: cnt={cnt_c5r} sm={sm_c5r}')

# 18. AH123 c5 f=415..431 repro: slow opposing ball drift (<=3 px/f) before an unreached right-side striker must NOT freeze the pan and miss f=431
n_c5h = 500
b_c5h = np.full(n_c5h, np.nan)
b_c5h[36:380] = 430.0
b_c5h[385:391] = [466.1, 484.3, 503.4, 523.6, 544.8, 567.2]
b_c5h[391:401] = np.linspace(591.0, 880.0, 10)
b_c5h[401:411] = np.linspace(930.0, 1452.0, 10)
b_c5h[411:413] = [1535.0, 1617.0]
b_c5h[413:432] = np.linspace(1615.0, 1574.0, 19)
b_c5h[432:490] = np.linspace(1565.0, 700.0, 58)
ha_c5h = [(384, 390.0, 320.0, 460.0, False), (415, 1808.0, 1696.0, 1920.0, False), (431, 1755.5, 1638.0, 1873.0, False)]
want_c5h = np.full(n_c5h, 700.0)
f_c5h, pg_c5h = tf._fuse_ball_players_ex(b_c5h, want_c5h, fps=30.0, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=36)
m_c5h, hb_c5h = tf._corridor_taut_pan(b_c5h, f_c5h, want_c5h, pg_c5h, ha_c5h, {}, 36, 460.0, 920.0, 14.8, fps=30.0, dead_frame=480)
e_c5h = tf._ease_pan(m_c5h, lock=36, fps=30.0, ball=b_c5h, ball_clean=b_c5h, view=920.0, srv_box_bounds={}, hitter_bounds=hb_c5h)
vx_c5h = [float(x) - 460.0 for x in e_c5h]
bl_c5h = [None if np.isnan(x) else float(x) for x in b_c5h]
cnt_c5h = rq.check_ball_containment(vx_c5h, bl_c5h, 36, 480, fps=30.0, view=920.0)
sm_c5h = rq.check_pan_smoothness(vx_c5h, bl_c5h, 36, 480, fps=30.0, view=920.0)
v431_h = vx_c5h[431]
frac431_h = max(0.0, min(1873.0, v431_h + 920.0) - max(1638.0, v431_h)) / (1873.0 - 1638.0)
check(frac431_h >= 0.75 and cnt_c5h['ok'] and sm_c5h['ok'] and sm_c5h['jolt_frames'] == 0 and not sm_c5h['twitches'],
      f'AH123 c5 f=431 slow-drift hitter approach must frame P2 >=0.75 with green containment/smoothness: frac={frac431_h:.3f} vx={v431_h:.1f} cnt={cnt_c5h} sm={sm_c5h}')

# 19. AH124 combined two-window c5 repro (f=380..395 AND f=408..435 together): must keep f=385-389 out_streak <= 3 AND frame f=431 P2 >= 0.75 simultaneously
n_c5b = 500
b_c5b = np.full(n_c5b, np.nan)
b_c5b[36:376] = 950.0
b_c5b[385:391] = [466.1, 484.3, 503.4, 523.6, 544.8, 567.2]
b_c5b[391:401] = np.linspace(591.0, 880.0, 10)
b_c5b[401:411] = np.linspace(930.0, 1452.0, 10)
b_c5b[411:413] = [1535.0, 1617.0]
b_c5b[413:432] = np.linspace(1615.0, 1589.0, 19)
b_c5b[432:490] = np.linspace(1575.0, 700.0, 58)
ha_c5b = [
    (384, 920.0, 840.0, 1000.0, False),
    (401, 1320.0, 1240.0, 1400.0, False),
    (415, 1808.0, 1696.0, 1920.0, False),
    (431, 1755.5, 1638.0, 1873.0, False),
]
want_c5b = np.full(n_c5b, 950.0)
f_c5b, pg_c5b = tf._fuse_ball_players_ex(b_c5b, want_c5b, fps=30.0, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=36)
m_c5b, hb_c5b = tf._corridor_taut_pan(b_c5b, f_c5b, want_c5b, pg_c5b, ha_c5b, {}, 36, 950.0, 920.0, 14.8, fps=30.0, dead_frame=480)
e_c5b = tf._ease_pan(m_c5b, lock=36, fps=30.0, ball=b_c5b, ball_clean=b_c5b, view=920.0, srv_box_bounds={}, hitter_bounds=hb_c5b)
vx_c5b = [float(x) - 460.0 for x in e_c5b]
bl_c5b = [None if np.isnan(x) else float(x) for x in b_c5b]
cnt_c5b = rq.check_ball_containment(vx_c5b, bl_c5b, 36, 480, fps=30.0, view=920.0)
sm_c5b = rq.check_pan_smoothness(vx_c5b, bl_c5b, 36, 480, fps=30.0, view=920.0)
v431_b = vx_c5b[431]
frac431_b = max(0.0, min(1873.0, v431_b + 920.0) - max(1638.0, v431_b)) / (1873.0 - 1638.0)
check(cnt_c5b['ok'] and cnt_c5b['max_out_streak'] <= 3 and frac431_b >= 0.75 and sm_c5b['ok'] and sm_c5b['jolt_frames'] == 0 and not sm_c5b['twitches'],
      f'AH124 combined c5 must pass both f=385-389 (<=3f) and f=431 P2 (>=0.75): frac={frac431_b:.3f} cnt={cnt_c5b} sm={sm_c5b}')

# 20. AH128 c4 01:40 repro: untracked far-team serve (serving_team=0, only team-1 near receivers P2/P3 tracked)
#     must frame the entire far baseline [640, 1280] (VX in [360, 640]) instead of centering near receiver P2!
n_c4f = 150
b_c4f = np.full(n_c4f, np.nan)
b_c4f[30:55] = np.linspace(860.0, 960.0, 25)
b_c4f[70:120] = np.linspace(980.0, 1400.0, 50)
tr_c4f = [{2: [1470.0, 620.0, 1700.0, 1080.0], 3: [0.0, 600.0, 140.0, 1080.0]} for _ in range(n_c4f)]
srv_xy_c4f = [
    {'id': 2, 'x': 1584.0, 'y': 1086.0, 'far': False, 'wrist_spd': 0.076, 'box': [1470.0, 620.0, 1700.0, 1080.0]},
    {'id': 3, 'x': 57.0, 'y': 1018.0, 'far': False, 'wrist_spd': 0.0, 'box': [0.0, 600.0, 140.0, 1080.0]},
]
vx_c4f = tf.window(
    [1200.0] * n_c4f, b_c4f, fps=30.0, view=920, ball_first=True,
    serve_frame=36, serve_players_xy=srv_xy_c4f, ball_launch_xy=(900.0, 250.0),
    track_frames=tr_c4f, serving_team=0, team_of={0: 0, 1: 0, 2: 1, 3: 1},
)
srv_c4f = rq.check_server_framing(
    vx_c4f, 36, srv_xy_c4f, ball_launch_xy=(900.0, 250.0),
    serving_team=0, team_of={0: 0, 1: 0, 2: 1, 3: 1}, track_frames=tr_c4f, view=920.0, fps=30.0,
)
check(srv_c4f['ok'] and 360.0 <= vx_c4f[0] <= 640.0 and 360.0 <= vx_c4f[36] <= 640.0,
      f'AH128 c4 untracked far serve must frame far baseline [640,1280] (VX in [360,640]): vx0={vx_c4f[0]:.1f} vxs={vx_c4f[36]:.1f} srv={srv_c4f}')

# ---------------------------------------------------------------------------------------------------------------------
# 21. The window of play: near_hits (who hits), play_window (the path and the width), plan_play (one clip).
#     Players: 0 and 1 are near, 7 is far. A flight is `{'pts': [[frame, x, y], ...]}`.


def flight(f0, x0, y0, f1, x1, y1):
    return {'pts': [[f, x0 + (x1 - x0) * (f - f0) / (f1 - f0), y0 + (y1 - y0) * (f - f0) / (f1 - f0)] for f in range(f0, f1 + 1)]}


def still(n_f, **boxes):
    return [{int(k[1:]): list(v) for k, v in boxes.items()} for _ in range(n_f)]


def inside(plan, q, lo_x, hi_x, slack=2.0):
    return plan[0][q] <= lo_x + slack and plan[0][q] + plan[1][q] >= hi_x - slack


def limits_ok(plan, fps=30.0, view=920.0):
    """The hard limits of every plan: both edges, the width, the picture."""
    x0, x1, wd = plan[0], plan[0] + plan[1], plan[1]
    e = 1e-3
    return (all(np.abs(np.diff(x)).max() * fps <= tf.PLAY_SPEED + e and np.abs(np.diff(x, 2)).max() * fps ** 2 <= tf.PLAY_ACC + 1.0 for x in (x0, x1))
            and np.abs(np.diff(wd)).max() * fps <= tf.PLAY_ZOOM + e and np.abs(np.diff(wd, 2)).max() * fps ** 2 <= tf.PLAY_ZOOM_ACC + 1.0
            and x0.min() >= -e and x1.max() <= tf.W + e and wd.min() >= view - e and wd.max() <= tf.PLAY_WIDE + e)


LEFT, RIGHT, FAR7 = (100.0, 500.0, 300.0, 1000.0), (1500.0, 500.0, 1700.0, 1000.0), (900.0, 250.0, 950.0, 380.0)
two = still(150, p0=LEFT, p1=RIGHT, p7=FAR7)

# a hard turn inside a flight is found once; a bow (a lob) and a slow ball are no turn
turn = [[f, 100.0 + 20.0 * f, 500.0] for f in range(10)] + [[f, 280.0 - 20.0 * (f - 9), 500.0] for f in range(10, 20)]
check(len(tf.flight_turns(turn)) == 1 and abs(tf.flight_turns(turn)[0] - 9) <= 1, tf.flight_turns(turn))
check(tf.flight_turns([[f, 100.0 + 20.0 * f, 300.0 + 0.5 * (f - 10) ** 2] for f in range(20)]) == [], 'a bow is no turn')
check(tf.flight_turns([[f, 100.0 + (f if f < 10 else 18 - f), 500.0] for f in range(20)]) == [], 'a slow ball is no turn')
t2 = tf.flight_turns(turn + [[f + 20, 80.0 + 20.0 * f, 500.0] for f in range(10)])
check(len(t2) == 2 and abs(t2[0] - 9) <= 1 and abs(t2[1] - 19) <= 1, t2)
check(tf.flight_turns([]) == [] and tf.flight_turns([[3, p[1], p[2]] for p in turn]) == [], 'no points, or no time between them')

# the ball starts at the left player: one hit, of that player, at that frame, with the ball's place
h = tf.near_hits([flight(60, 250, 700, 80, 900, 300)], two, far=(7,))
check([(q['f'], q['pid'], q['ball'], q['w']) for q in h] == [(60, 0, 250.0, tf.W_HIT)] and (h[0]['lo'], h[0]['hi']) == (100.0, 300.0), h)
# it ends at the right player: a hit too; the far player is never one, whatever flies there
h = tf.near_hits([flight(60, 920, 300, 80, 1600, 700)], two, far=(7,))
check([(q['f'], q['pid']) for q in h] == [(80, 1)], h)
check([q['pid'] for q in tf.near_hits([flight(60, 920, 300, 80, 1600, 700)], two)] == [7, 1], 'without the far list the far player counts')
# the turn inside a flight is a hit
tn = {'pts': [[60 + f, x - 100.0, y] for f, x, y in turn]}
check(any(abs(q['f'] - 69) <= 1 and q['pid'] == 0 for q in tf.near_hits([tn], still(150, p0=(120.0, 400.0, 220.0, 1000.0), p1=RIGHT), far=(7,))), 'a turn next to a player is a hit')
# too far to the side, over the head, under the feet, or too short a flight: no hit
check(tf.near_hits([flight(60, 200 + 200 * tf.HIT_REACH + 5, 700, 80, 900, 300)], two, far=(7,)) == [], 'out of reach')
check(len(tf.near_hits([flight(60, 200 + 200 * tf.HIT_REACH - 5, 700, 80, 900, 300)], two, far=(7,))) == 1, 'just in reach')
check(tf.near_hits([flight(60, 200, 410, 80, 900, 300)], two, far=(7,)) == [], 'over the head')
check(len(tf.near_hits([flight(60, 200, 430, 80, 900, 300)], two, far=(7,))) == 1, 'at the racket over the head')
check(tf.near_hits([flight(60, 200, 1010, 80, 900, 300)], two, far=(7,)) == [], 'under the feet')
check(tf.near_hits([flight(60, 250, 700, 62, 300, 650)], two, far=(7,)) == [], 'three points are no flight')
# two players in reach: the nearer one hits
close = still(150, p0=(400.0, 500.0, 600.0, 1000.0), p1=(560.0, 500.0, 760.0, 1000.0))
check([q['pid'] for q in tf.near_hits([flight(60, 640, 700, 80, 1300, 300)], close)] == [1], 'the nearest player')
# the clock of the ball file: another start and another rate than the clip
h = tf.near_hits([flight(100, 250, 700, 140, 900, 300)], two, far=(7,), t0=10.0, bt0=9.0, fps=30.0, bfps=60.0)
check([q['f'] for q in h] == [20], h)
# two signs of one player within HIT_SAME_S are one hit; later, or of the other player, they are two
sh = [flight(50, 900, 300, 60, 250, 700), flight(66, 260, 700, 80, 900, 300)]
check([q['f'] for q in tf.near_hits(sh, two, far=(7,))] == [60], tf.near_hits(sh, two, far=(7,)))
check([q['f'] for q in tf.near_hits([sh[0], flight(75, 260, 700, 90, 900, 300)], two, far=(7,))] == [60, 75], 'later: a second hit')
check([(q['f'], q['pid']) for q in tf.near_hits([sh[0], flight(63, 1600, 700, 80, 900, 300)], two, far=(7,))] == [(60, 0), (63, 1)], 'two players')
# after `last` nothing counts, before the first frame neither; the first frame itself does (a serve before the job's time)
check(tf.near_hits(sh, two, far=(7,), last=59) == [] and [q['f'] for q in tf.near_hits(sh, two, far=(7,), last=60)] == [60], 'last')
check([q['f'] for q in tf.near_hits([flight(0, 250, 700, 20, 900, 300)], two, far=(7,))] == [0], 'the first frame counts')
check(tf.near_hits([flight(-3, 250, 700, 20, 900, 300)], two, far=(7,)) == [] and tf.near_hits([flight(155, 250, 700, 170, 900, 300)], two, far=(7,)) == [], 'outside the clip')
check(tf.near_hits(None, None) == [] and tf.near_hits([flight(5, 1, 1, 9, 9, 9)], [{}] * 20) == [], 'nothing to read')
# a box outside the picture is cut to it
h = tf.near_hits([flight(60, 100, 700, 80, 900, 300)], still(150, p0=(-80.0, 500.0, 200.0, 1000.0)))
check((h[0]['lo'], h[0]['hi']) == (0.0, 200.0), h)

# the sound: the fastest near wrist hits, when it swings with a clear lead and the ball is not seen elsewhere
S = tf.SWING
hs = tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S, 1: S, 7: 9 * S}})
check([(q['f'], q['pid'], q['ball']) for q in hs] == [(40, 0, None)] and abs(hs[0]['w'] - 2 * tf.W_SWING) < 1e-9, hs)
check(tf.near_hits([], two, far=(7,), heard={40: {0: 0.9 * S, 1: 0.3 * S}}) == [], 'no swing')
check(tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S, 1: 2 * S / tf.SWING_LEAD * 1.02}}) == [], 'no clear lead')
check(tf.near_hits([], two, far=(7,), heard={40: {7: 9 * S}}) == [] and tf.near_hits([], two, heard={40: {5: 9 * S}}) == [], 'a far wrist, or a player without a box')
check(tf.near_hits([], two, heard={400: {0: 2 * S}}) == [] and tf.near_hits([], two, heard={40: {0: 2 * S}}, last=39) == [], 'after the end')
check(tf.near_hits([], two, heard={40: {0: 90 * S}})[0]['w'] == tf.W_HIT, 'the weight has a top')
bl = np.full(150, np.nan); bl[38:43] = 300.0 + tf.SWING_BALL + 10
check(tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S}}, ball=bl) == [], 'the ball is seen elsewhere, right of the player')
bl[38:43] = 300.0 + tf.SWING_BALL - 10
check(len(tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S}}, ball=bl)) == 1, 'the ball is near enough')
bl[38:43] = 1500.0 - tf.SWING_BALL - 10
check(tf.near_hits([], two, far=(7,), heard={40: {1: 2 * S}}, ball=bl) == [], 'the ball is seen elsewhere, left of the player')
bl[:] = np.nan; bl[30:36] = 1900.0
check(len(tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S}}, ball=bl)) == 1, 'a ball seen earlier says nothing')
# a near and a far wrist swing about as fast: the ball that was seen last beside that far player (feet at 380, 130 high) says that the far side hit
last_at = lambda x, y, *more: [flight(50, 1200, 450, 70, x, y), *more]
whose = lambda fl, q=90, near=1.3, far=1.25, who=7, frames=two, **k: [(h['f'], h['pid']) for h in tf.near_hits(fl, frames, far=(7, 8), heard={q: {0: near * S, 1: 0.3 * S, who: far * S}}, **k)]
reach = tf.FAR_REACH * 130.0
check(whose(last_at(920, 380 + reach - 1)) == [] and whose(last_at(920, 380 + reach + 1)) == [(90, 0)], 'under the feet: in reach, out of reach')
check(whose(last_at(900 - reach + 1, 300)) == [] and whose(last_at(900 - reach - 1, 300)) == [(90, 0)], 'left')
check(whose(last_at(950 + reach - 1, 300)) == [] and whose(last_at(950 + reach + 1, 300)) == [(90, 0)], 'right')
check(whose(last_at(920, 250 - reach + 1)) == [] and whose(last_at(920, 250 - reach - 1)) == [(90, 0)], 'over the head')
check(whose([]) == [(90, 0)] and whose([flight(100, 1200, 450, 120, 920, 300)]) == [(90, 0)], 'no ball before the sound: the wrist says it, as before')
check(whose([flight(56, 700, 700, 62, 250, 1030)], q=64) == [(64, 0)], 'seen last beside the near player, at the feet')
check(whose(last_at(920, 400), near=1.7, far=1.5) == [] and whose(last_at(920, 400), near=1.85, far=1.5) == [(90, 0)], 'a clear lead over the far wrist is a near hit, wherever the ball was')
check(whose(last_at(920, 400), near=1.3, far=1.15) == [(90, 0)], 'a far wrist that hardly swings takes nothing')
check(whose(last_at(920, 400), who=8) == [(90, 0)], 'another far player swings, not the one at the ball')
check(whose(last_at(920, 400), q=70 + int(30 * tf.CROSS_S) - 1) == [] and whose(last_at(920, 400), q=70 + int(30 * tf.CROSS_S) + 1) == [(104, 0)], 'after CROSS_S the ball can be back')
check(whose(last_at(920, 400, flight(74, 800, 420, 84, 600, 600))) == [(90, 0)], 'the ball was seen on its way back')
check(whose([flight(-20, 1200, 450, -2, 920, 400)], q=5) == [(5, 0)], 'seen before the first picture: nobody knows who stood there')
moves = [{0: LEFT, 1: RIGHT, 7: FAR7 if f <= 72 else (1300.0, 250.0, 1350.0, 380.0)} for f in range(150)]
check(whose(last_at(920, 400), frames=moves) == [] and whose(last_at(1320, 400), frames=moves) == [(90, 0)], 'beside the player at the time of that sighting')
check(whose([flight(160, 1200, 450, 200, 920, 400)], t0=10.0, bt0=9.0, fps=30.0, bfps=60.0) == [] and whose([flight(160, 1200, 450, 200, 920, 400)], q=50, t0=10.0, bt0=9.0, fps=30.0, bfps=60.0) == [(50, 0)], 'another start and rate of the ball file')
# two flights have a place for the last moment: both are beside the same player, or nobody waits for the ball; left or right says nothing
check(all(whose(last_at(920, 400, flight(50, 1200, 450, 70, x, 400))) == [] for x in (890, 960)), 'both beside the player')
check(all(whose(last_at(920, 400, flight(50, 1200, 450, 70, x, 420))) == [(90, 0)] for x in (600, 1250)), 'one is somewhere else, left or right of the player')
apart = still(150, p0=LEFT, p1=RIGHT, p7=FAR7, p8=(1250.0, 250.0, 1300.0, 380.0))
check(all(whose(last_at(920, 400, flight(50, 1200, 450, 70, 1270, 400)), frames=apart, who=k) == [(90, 0)] for k in (7, 8)), 'one beside each of two far players')
check(whose(last_at(1270, 400), frames=apart, who=8) == [], '... and alone it is beside that one')
# fewer than four points are no flight: they do not say where the ball is
check(whose(last_at(700, 500, flight(74, 920, 400, 76, 922, 400))) == [(90, 0)] and whose(last_at(920, 400, flight(74, 700, 500, 76, 702, 500))) == [], 'three points')
# the edges themselves: the lead, the far swing, the reach (in heights of the far side, not of that one box), the time, the sound itself, the first picture, the nearest picture
v_edge = 1.25 * S; n_edge = v_edge * tf.SWING_LEAD
check(n_edge / tf.SWING_LEAD == v_edge and whose(last_at(920, 400), near=n_edge / S, far=1.25) == [] and whose(last_at(920, 400), far=tf.FAR_TAKES) == [], 'just no lead, and just a far swing')
check(whose(last_at(920, 380 + reach)) == [], 'just in reach')
low8 = still(150, p0=LEFT, p1=RIGHT, p7=FAR7, p8=(1250.0, 250.0, 1300.0, 310.0))
check(whose(last_at(920, 380 + 47), frames=low8) == [] and whose(last_at(920, 380 + 48), frames=low8) == [(90, 0)], 'half of the 95 that the far side is high')
check(whose(last_at(920, 400), q=91, fps=20.0, bfps=20.0) == [] and tf.CROSS_S * 20.0 == 22.0 and whose(last_at(920, 400), q=92, fps=20.0, bfps=20.0) == [(92, 0)], 'after CROSS_S to the picture')
check(whose([flight(67, 1200, 700, 70, 920, 400)], q=70) == [] and whose([flight(67, 1200, 700, 70, 920, 400)], q=69) == [(69, 0)], 'seen at the sound itself, in a flight of four points')
check(whose([flight(-20, 1200, 450, 0, 920, 400)], q=5) == [], 'seen in the first picture')
check(whose([flight(200, 1200, 450, 242, 1320, 400)], frames=moves, bfps=100.0) == [], 'at 72.6 it is picture 73')
# heard and seen are one hit: the seen one (its frame, its ball, its weight)
hm = tf.near_hits([flight(43, 250, 700, 60, 900, 300)], two, far=(7,), heard={40: {0: 1.1 * S}})
check([(q['f'], q['ball'], q['w']) for q in hm] == [(43, 250.0, tf.W_HIT)], hm)

# the ball's place where it is sure: a short gap is a line, a long one stays open, and a ball that left at a side waits there
bw = np.full(150, np.nan); bw[10] = 600.0; bw[20] = 700.0; bw[60] = 900.0; bw[70] = 1800.0; bw[115] = 1700.0
wb = tf._ball_wish(bw, 30.0)
check(abs(wb[15] - 650.0) < 1e-6 and np.isnan(wb[40]) and abs(wb[92] - np.interp(92, [70, 115], [1800.0, 1700.0])) < 1e-6, wb[[15, 40, 92]])
check(np.isnan(wb[5]) and np.isnan(wb[140]) and np.isnan(bw[15]), 'nothing before, nothing after, and the input stays')
bw[70], bw[115] = 100.0, 1800.0
check(np.isnan(tf._ball_wish(bw, 30.0)[92]), 'out at the left, back at the right: not sure')
bw[70], bw[115] = 100.0, 200.0
check(abs(tf._ball_wish(bw, 30.0)[92] - np.interp(92, [70, 115], [100.0, 200.0])) < 1e-6, 'the left side too')

# who is next to hit: from AHEAD_S before it, from 0.4 s after the hit before; the last one is held for 1 s
hh = [{'f': 80, 'pid': 0}, {'f': 120, 'pid': 1}]
who = [h and h['pid'] for h in tf._hitter_ahead(hh, 200, 30.0)]
first0 = 80 - int(round(tf.AHEAD_S * 30))
check(who[first0 - 1] is None and who[first0:81] == [0] * (81 - first0) and who[91] == 0 and who[92] == 1 and who[120] == 1 and who[150] == 1 and who[151] is None, who)
check(tf._hitter_ahead([], 5, 30.0) == [None] * 5, 'no hits')

# who runs out at a side: 180 columns in 0.7 s and a touch; standing there, or a slow walk, is no run
def walk(xs, w_b=200.0):
    return [{0: [x, 400.0, x + w_b, 1000.0]} for x in xs]
run_l = walk([800.0] * 20 + list(np.linspace(800, -20, 40)) + [-20.0] * 30 + [40.0] * 5 + [90.0] * 20)
rl = tf._runs_out(run_l, set(), 30.0)
check(rl[0][0] >= 55 and [q for q, _ in rl] == list(range(rl[0][0], 95)) and {p for _, p in rl} == {0}, rl)      # until RUN_BACK inside again
run_r = walk([900.0] * 20 + list(np.linspace(900, 1740, 40)) + [1740.0] * 30)
check(tf._runs_out(run_r, set(), 30.0)[-1] == (89, 0) and tf._runs_out(run_r, {0}, 30.0) == [], 'the right side; a far player never')
check(tf._runs_out(walk([0.0] * 60), set(), 30.0) == [] and tf._runs_out(walk(np.linspace(300, 0, 150)), set(), 30.0) == [], 'stands, or walks')
check(tf._runs_out(walk(np.linspace(1200, 100, 60)), set(), 30.0) == [], 'a run that ends inside')
lost = run_l[:62] + [{}] * 12 + run_l[74:]
check(max(q for q, _ in tf._runs_out(lost, set(), 30.0)) == 61, 'not seen for more than 0.3 s: over')
check(max(q for q, _ in tf._runs_out(run_l[:62] + [{}] * 4 + run_l[66:], set(), 30.0)) == 94, 'a short loss is no end')

# the plan. A hit at the left at 2 s, one at the right at 4 s: both hitters are wholly inside, the ball too, and the limits hold
hit = lambda f, pid, box, ball=None, w=tf.W_HIT: {'f': f, 'pid': pid, 'lo': box[0], 'hi': box[2], 'ball': ball, 'w': w}
pl = tf.play_window(None, two, [hit(45, 0, LEFT, 60.0), hit(120, 1, RIGHT, 1750.0)], far=(7,))
check(limits_ok(pl), 'the limits hold')
check(all(inside(pl, q, 100, 300) for q in range(39, 54)) and inside(pl, 45, 60, 300), (pl[0][45], pl[1][45]))
check(all(inside(pl, q, 1500, 1700) for q in range(114, 129)) and inside(pl, 120, 1500, 1750), (pl[0][120], pl[1][120]))
check(pl[0][90] > pl[0][53] + 50, 'the window is on its way long before the hit')
check(len(pl[0]) == len(pl[1]) == 150, 'a place and a width for each frame')
# the hits are too close in time for the way: the limits hold all the same, and the width helps
pk = tf.play_window(None, two, [hit(60, 0, LEFT), hit(85, 1, RIGHT)], far=(7,))
check(limits_ok(pk) and pk[1].max() > 1150, (pk[1].max(),))
# nothing to see at the sides: the narrow window, and it stands still; a far hit moves nothing when the far end is inside
mid = still(150, p0=(800.0, 500.0, 950.0, 1000.0), p7=FAR7)
bf = np.full(150, np.nan); bf[40:80] = np.linspace(850, 1050, 40)
pm = tf.play_window(bf, mid, [], far=(7,))
check(np.ptp(pm[0]) < 1.0 and pm[1].max() < 921.0 and inside(pm, 75, 800, 1050), (np.ptp(pm[0]), pm[1].max()))
# a ball that is seen comes into the window when no hit asks for another place
bs = np.full(150, np.nan); bs[60:100] = 1850.0
pb = tf.play_window(bs, mid, [], far=(7,))
check(inside(pb, 80, 1000, 1850) and limits_ok(pb), (pb[0][80], pb[1][80]))
# a hit is worth more than the ball: hitter left, ball seen at the far right
bh = np.full(150, np.nan); bh[70:81] = 1850.0
ph = tf.play_window(bh, two, [hit(75, 0, LEFT)], far=(7,))
check(inside(ph, 75, 100, 300), (ph[0][75], ph[1][75]))
# the hitter ran out of the track at the hit: the place of the hit itself stands
gone = [dict(b) for b in two]
for q in range(68, 90):
    gone[q].pop(0)
pg = tf.play_window(None, gone, [hit(75, 0, LEFT)], far=(7,))
check(inside(pg, 75, 100, 300), (pg[0][75], pg[1][75]))
# the server is in the window from the first frame to half a second after the serve, with room; a far server that nobody tracks gives the far baseline
ps = tf.play_window(None, two, [], far=(7,), serve_frame=40, server={'id': 1, 'x': 1600.0})
check(all(inside(ps, q, 1500, 1700) for q in range(0, 56)), (ps[0][0], ps[0][55]))
pf = tf.play_window(None, two, [], far=(7,), serve_frame=40, server={'id': None, 'untracked_far_serve': True})
check(all(inside(pf, q, 640, 1280) for q in range(0, 56)), (pf[0][0], pf[1][0]))
no0 = [{k: b for k, b in f.items() if k != 1} for f in two[:60]] + two[60:]
pv = tf.play_window(None, no0, [], far=(7,), serve_frame=40, server={'id': 1, 'x': 1600.0, 'box': [1500.0, 500.0, 1700.0, 1000.0]})
check(all(inside(pv, q, 1500, 1700) for q in range(0, 41)), 'a server without a track: the box of the serve')
solo = still(150, p1=(900.0, 500.0, 1000.0, 1000.0))
pr = tf.play_window(None, solo, [], serve_frame=40, server={'id': 1})
check(pr[0][20] < 900 - 300 and pr[0][20] + pr[1][20] > 1000 + 300, 'room at both sides of the server')
# a stir moves the window when nothing better is known; a ball that is seen for some time is worth more, and so is a hit
st_w = tf.play_window(None, two, [], far=(7,), stirs=[hit(75, 0, LEFT)])
check(inside(st_w, 75, 100, 300), (st_w[0][75], st_w[1][75]))
bl_s = np.full(150, np.nan); bl_s[60:91] = 1850.0
st_b = tf.play_window(bl_s, two, [], far=(7,), stirs=[hit(75, 0, LEFT)])
check(st_b[0][75] + st_b[1][75] >= 1850.0, ('the ball first, a movement on a body is no proof', st_b[0][75], st_b[1][75]))
sx = tf.play_window(None, two, [hit(75, 1, RIGHT)], far=(7,), stirs=[hit(75, 0, LEFT)])
check(inside(sx, 75, 1500, 1700), (sx[0][75], sx[1][75]))
# a player who runs out at the left is held while seen there, with no hit and no ball; not after the end of the point
rn = [{**f, 1: list(RIGHT)} for f in run_l]
hr = [hit(148, 1, RIGHT)]
rn += [dict(rn[-1]) for _ in range(150 - len(rn))]
pa = tf.play_window(None, rn, hr, far=(7,))
po = tf.play_window(None, rn, hr, far=(7,), last=40)
check(pa[0][72] < 8.0 and po[0][72] > 60.0, (pa[0][72], po[0][72]))
pk = tf.play_window(None, rn, [hit(105, 1, RIGHT)], far=(7,))
check(pk[0][85] > 150.0 and inside(pk, 105, 1500, 1700), ('another player is known to hit next: the runner does not hold the window', pk[0][85]))
# between hits the near player who hits next is in the window; with no hit ahead, the near player who is closest to it
bc = np.full(150, np.nan); bc[0:10] = 960.0
pn = tf.play_window(bc, two, [hit(110, 1, RIGHT)], far=(7,))
check(inside(pn, 75, 1500, 1700), (pn[0][75], pn[1][75]))
near2 = still(150, p0=(0.0, 500.0, 120.0, 1000.0), p1=(1480.0, 500.0, 1600.0, 1000.0))
bc[:] = np.nan; bc[70:75] = 1400.0
pc = tf.play_window(bc, near2, [])
check(inside(pc, 72, 1400, 1600) and inside(pc, 140, 1480, 1600), (pc[0][72], pc[1][72]))
# a player closer to the camera than the window is wide: the middle part of the box
big = still(60, p0=(200.0, 200.0, 1500.0, 1080.0))
pw = tf.play_window(None, big, [hit(30, 0, (200.0, 0, 1500.0))])
check(abs(pw[0][30] + 0.5 * pw[1][30] - 850.0) < 25.0, (pw[0][30], pw[1][30]))
# the width: a full-height crop keeps its own; `wide` sets another limit; a short clip or no frames has no plan
p6 = tf.play_window(None, two, [hit(60, 0, LEFT), hit(85, 1, RIGHT)], view=608.0, far=(7,))
check(np.ptp(p6[1]) == 0.0 and p6[1][0] == 608.0, 'a crop of the full height does not widen')
p7 = tf.play_window(None, two, [hit(60, 0, LEFT), hit(85, 1, RIGHT)], far=(7,), wide=1000.0)
check(950.0 < p7[1].max() <= 1000.0, p7[1].max())
check(tf.play_window(None, two[:7], []) is None and tf.play_window(None, None, []) is None, 'too short')
short_b = tf.play_window(np.full(20, 1800.0), mid, [], far=(7,))
check(len(short_b[0]) == 150 and inside(short_b, 10, 1000, 1800), 'a ball list shorter than the clip')

# plan_play: the flights off a body give the hits, those on a body the stirs, the serve its server; it stops at the end of the point
kw = dict(fps=30.0, view=920.0, far=(7,), serve_frame=30, dead_frame=130)
fa, fb, fc = flight(60, 1000, 400, 75, 130, 700), flight(125, 1600, 700, 140, 1000, 400), flight(142, 150, 700, 149, 160, 690)
pp = tf.plan_play(None, two, [fa, fb], [fa, fb], **kw)
check(inside(pp, 75, 100, 300) and inside(pp, 125, 1500, 1700) and limits_ok(pp), (pp[0][75], pp[0][125]))
pq = tf.plan_play(None, two, [fb], [fb, fc], **kw)
check(pq[0][142] > 400.0, 'what happens after the end of the point moves nothing')
on_body = flight(60, 150, 700, 75, 160, 690)
seen = np.full(150, np.nan); seen[10:20] = 1850.0
check(inside(tf.plan_play(None, two, [], [on_body], **{**kw, 'serve_frame': None}), 60, 100, 300), 'a flight on a body is a stir')
check(np.ptp(tf.plan_play(seen, two, [], [on_body], **kw)[0]) < 1.0, '... but it moves no window while nobody knows where the ball is')
check(not inside(tf.plan_play(seen, two, [], [], **kw), 60, 100, 300), 'and without it the window stays where the ball was')
check(inside(tf.plan_play(None, two, [], [], heard={75: {0: 3 * S, 1: 0.1 * S}}, **kw), 75, 100, 300), 'a hit that is heard')
early = tf.plan_play(None, two, [flight(8, 200, 700, 25, 900, 300)], [], **{**kw, 'serve_frame': 40}, players=[{'id': 7, 'x': 925.0, 'y': 380.0, 'far': True, 'wrist_spd': 0.2}])
check(inside(early, 8, 100, 300), 'a near hit before the serve time of the job is the true serve')
srv = tf.plan_play(None, two, [], [], players=[{'id': 1, 'x': 1600.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2}], **kw)
check(all(inside(srv, q, 1500, 1700) for q in range(0, 46)), (srv[0][0], srv[1][0]))
check(all(inside(tf.plan_play(None, two, [], [], serving_team=0, team_of={0: 1, 1: 1}, players=[{'id': 1, 'x': 1600.0, 'y': 1000.0, 'far': False}], **kw), q, 640, 1280) for q in (0, 30)), 'the serving team is far')
wild = np.full(150, np.nan); wild[50] = 5.0; wild[90:95] = 1915.0
calm = tf.plan_play(wild, mid, [], [], **kw)
check(np.ptp(calm[0]) < 1.0, 'one lone point of the ball, or one at the very edge, is dropped')
# no solver: no plan and no crash, so the drawer takes the old window
_solve = tf._solve_play


def _no_solver(*a, **k):
    raise ImportError('no solver')


tf._solve_play = _no_solver
try:
    check(tf.plan_play(None, two, [], [], **kw) is None, 'without a solver there is no plan')
finally:
    tf._solve_play = _solve
check(tf.plan_play(None, two[:5], [], [], **kw) is None, 'a clip that is too short')
check(tf._solve_play(150, [], 30.0, 3000.0, 3000.0) is None, 'a window wider than the picture has no answer')

# a turn is a way back: a ball that bends by a right angle is none, and points without time between them divide nothing
check(tf.flight_turns([[f, 100.0 + 20.0 * min(f, 10), 500.0 - 20.0 * max(0, f - 10)] for f in range(20)]) == [], 'a right angle')
with np.errstate(all='raise'):
    check(tf.flight_turns([[3, p[1], p[2]] for p in turn]) == [], 'no time between the points')
bl[:] = np.nan; bl[37] = 1900.0
check(tf.near_hits([], two, far=(7,), heard={40: {0: 2 * S}}, ball=bl) == [], 'a ball seen just before the sound counts too')
bw[:] = np.nan; bw[10], bw[100] = 100.0, 200.0
check(np.isnan(tf._ball_wish(bw, 30.0)[50]), 'away for 3 s: not sure, at the same side too')
grow = [{0: [0.0, 400.0, 100.0 + 20.0 * q, 1000.0]} for q in range(30)]
check(tf._runs_out(grow, set(), 30.0) == [], 'a player at the side who comes to the camera moves away from the side: no run')
check(max(q for q, _ in tf._runs_out(run_l[:84] + [{}] * 4 + run_l[88:], set(), 30.0)) == 94, 'a short loss long after the run is no end')


# the wishes themselves: what the solver is asked to hold, `{weight: {frame: (lo, hi)}}`
def wishes_of(call, *a, answers=None, **k):
    got, real = [], tf._solve_play

    def spy(n, wishes, fps, view, wide, *more):
        got.append(list(wishes))
        return real(n, wishes, fps, view, wide, *more) if answers is None else (answers + [None] * len(got))[len(got) - 1]
    tf._solve_play = spy
    try:
        plan = call(*a, **k)
    finally:
        tf._solve_play = real
    by = {}
    for q, lo, hi, w in got[-1]:
        by.setdefault(round(w, 6), {}).setdefault(q, []).append((round(lo, 3), round(hi, 3)))
    return by, plan, got


runner = [{0: [100.0 + 5 * q, 500.0, 300.0 + 5 * q, 1000.0], 1: list(RIGHT)} for q in range(150)]
by, _, _ = wishes_of(tf.play_window, None, runner, [hit(60, 0, (400.0, 0, 600.0), 390.0, w=17.0)])
check(sorted(by[17.0]) == list(range(51, 70)) and all(by[17.0][q] == [(100.0 + 5 * q, 300.0 + 5 * q)] for q in by[17.0]), 'the hitter 0.3 s before to 0.3 s after, where the box is at each frame, with the weight of the hit')
check(by[round(tf.W_HIT * 30.0 / tf.REF_FPS, 6)] == {60: [(390.0, 390.0)]}, by)
by, _, _ = wishes_of(tf.play_window, None, two, [], far=(7,), stirs=[hit(75, 0, LEFT)])
check(sorted(by[tf.W_STIR]) == list(range(72, 79)) and by[tf.W_STIR][75] == [(100.0, 300.0)], by.get(tf.W_STIR))
by, _, _ = wishes_of(tf.play_window, None, two, [], far=(7,), serve_frame=40, server={'id': 1})
check(sorted(by[tf.W_SERVE]) == list(range(0, 56)) and by[round(tf.W_ROOM * tf.W_SERVE, 6)][0] == [(1500.0 - tf.ROOM_SERVE, 1920.0)], sorted(by[tf.W_SERVE]))
by, _, _ = wishes_of(tf.play_window, None, still(150, p0=LEFT), [], serve_frame=40, server={'id': 1, 'box': RIGHT})
check(sorted(by[tf.W_SERVE]) == list(range(0, 41)), 'the box of the serve stands only up to the serve')
bs[:] = np.nan; bs[50:53] = 1000.0
by, _, _ = wishes_of(tf.play_window, bs, two, [hit(75, 0, LEFT)], far=(7,))
check(by[tf.W_BALL] == {q: [(1000.0, 1000.0)] for q in (50, 51, 52)} and by[round(tf.W_ROOM * tf.W_BALL, 6)][50] == [(1000.0 - tf.ROOM_BALL, 1000.0 + tf.ROOM_BALL)], by[tf.W_BALL])
check(by[tf.W_FOCUS][20] == [(100.0, 300.0)] and by[round(tf.W_ROOM * tf.W_FOCUS, 6)][20] == [(100.0 - tf.ROOM_FOCUS, 300.0 + tf.ROOM_FOCUS)], 'the next hitter, with a little room')
# a player wider than the window: its middle part, also when the ball pulls to one end
bs[:] = np.nan; bs[10:50] = 210.0
pw = tf.play_window(bs, big, [hit(30, 0, (200.0, 0, 1500.0))], wide=920.0)
check(pw[0][30] > 360.0, pw[0][30])
by, _, _ = wishes_of(tf.play_window, None, big, [hit(30, 0, (200.0, 0, 1500.0), w=17.0)])
check(by[17.0][30] == [(410.0, 1290.0)], by[17.0][30])
# only a far player in the picture: no near one to choose, and a plan all the same; one near player and nothing else: in the window
check(tf.play_window(None, still(60, p7=FAR7), [], far=(7,)) is not None, 'nobody near')
lone = tf.play_window(None, still(60, p1=RIGHT), [])
check(all(inside(lone, q, 1500, 1700) for q in (0, 30, 59)), 'the one near player is in the window')
# when the second plan fails, the first one stands
first = (np.full(150, 700.0), np.full(150, 920.0))
_, held, asks = wishes_of(tf.play_window, None, two, [], far=(7,), answers=[first, None])
check(len(asks) >= 2 and held is not None and held[0][5] == 240.0, 'the first plan stands')
# plan_play: which sign goes where
by, _, _ = wishes_of(tf.plan_play, None, two, [fa, fb], [fa, fb], **kw)
check(tf.W_HIT in by and tf.W_STIR not in by, 'a flight that was kept is a hit, not a stir as well')
by, _, _ = wishes_of(tf.plan_play, None, two, [fb], [fb, fc], **kw)
check(tf.W_STIR not in by, 'a stir after the end of the point')
by, _, _ = wishes_of(tf.plan_play, None, two, [fa, fb], [], **{**kw, 'dead_frame': None})
check(125 in by[tf.W_HIT] and 75 in by[tf.W_HIT], 'no end known: every hit counts')
h3 = {75: {0: 2.0 * S, 1: 0.1 * S}}
by, _, _ = wishes_of(tf.plan_play, None, two, [], [], heard=h3, **kw)
check(75 in by.get(2 * tf.W_SWING, {}), 'a hit that is heard is a wish')
seen[:] = np.nan; seen[60:90] = 1500.0
by, _, _ = wishes_of(tf.plan_play, seen, two, [], [], heard=h3, **kw)
check(2 * tf.W_SWING not in by, 'unless the ball is elsewhere')
by, _, _ = wishes_of(tf.plan_play, None, rn, [], [], **{**kw, 'dead_frame': 60, 'serve_frame': None})
check(max(by.get(tf.W_RUN, {0: 0})) == 69, 'a run counts up to 0.3 s after the end of the point')
by, _, _ = wishes_of(tf.plan_play, None, rn, [], [], **kw)
check(tf.W_RUN not in by, 'a run is no sign where the play is')

# 22. The drawer: where a point of the match lands on the tall picture, for any place and width of the window (render.py is a
#     script, so its own lines are read and run here on one small picture)
import os
import types

import cv2

_rs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'render.py')).read()
_part = _rs[_rs.index("TALL = os.environ.get('TALL') == '1'"):_rs.index('# where the standing graphics go')]


def drawer(**env):
    g = types.SimpleNamespace(reel_scale=lambda: 1, LIME=(1, 2, 3), tall_base=lambda *a: np.zeros((1920, 1080, 3), np.uint8), blit=None)
    ns = {'os': types.SimpleNamespace(environ={'TALL': '1', **env}), 'np': np, 'cv2': cv2, 'gfx': g, 'seg': {}, 'W': 1920, 'H': 1080}
    exec(_part, ns)
    return ns


mark = np.full((1080, 1920, 3), 60, np.uint8)
cv2.rectangle(mark, (996, 536), (1004, 544), (255, 255, 255), -1)


def middle(img):
    ys, xs = np.nonzero(img[:, :, 0] > 160)
    return float(xs.mean()), float(ys.mean())


for fill in ('blur', 'plain'):
    d = drawer(TALL_FILL=fill)
    for x_w, w_w in ((500.0, 920.0), (700.4, 1000.0), (333.3, 1200.0), (720.0, 607.5)):
        d['set_window'](x_w, w_w)
        got = d['stage'](mark.copy())
        s_w = 1080.0 / w_w
        want_xy = ((1000.0 - x_w) * s_w, 960.0 + (540.0 - 540.0) * s_w)
        mx, my = middle(got)
        check(got.shape == (1920, 1080, 3) and abs(mx - want_xy[0]) < 1.6 and abs(my - want_xy[1]) < 1.6, (fill, x_w, w_w, mx, my, want_xy))
        for f_name in ('pt', 'fire_px'):
            fx, fy = d[f_name](1000.0, 540.0)
            check(abs(fx - want_xy[0]) < 1e-6 and abs(fy - want_xy[1]) < 1e-6, (f_name, fx, fy))
    d['set_window'](500.0, 1200.0)
    got = d['stage'](mark.copy())
    check(abs(d['VY'] - 474.0) < 1e-6 and abs(d['VH'] - 972.0) < 1e-6, (d['VY'], d['VH']))
    check((got[480:1440].min() >= 55) and (got[:470].max() < 60 or fill == 'plain'), 'the picture fills its band, and the bands are darker')
# half a column of way is a small way: the picture does not jump by whole pixels
d = drawer()
d['set_window'](500.0, 920.0); m0 = d['stage'](mark.copy()).astype(float)
d['set_window'](500.3, 920.0); m1 = d['stage'](mark.copy()).astype(float)
check(np.abs(m0 - m1).max() > 20.0, 'a part of a column is seen')
# without a plan the old whole-pixel cut stays: the very same picture as before
d0 = drawer()
old = cv2.resize(mark[:, 500:1420], (1080, 1268), interpolation=cv2.INTER_AREA)
check(d0['PLAY'] is None and np.array_equal(d0['stage'](mark.copy())[326:1594], old), 'the old cut')
check("os.environ.get('TALL_PLAN') != 'ball'" in _rs and 'if played is not None else (tallfollow.window(' in _rs, 'TALL_PLAN=ball and a missing plan give the old window')

# to a small part of a pixel: a soft spot lands where fire_px says, also when the picture fills the frame or its top is no whole pixel
yy, xx = np.mgrid[0:1080, 0:1920]
for w_w, x_w, y_s in ((607.5, 700.0, 540), (609.0, 700.0, 1000), (1000.0, 500.3, 300), (1200.0, 333.3, 540), (920.0, 700.7, 800)):
    spot = np.repeat((200.0 * np.exp(-((xx - 1000) ** 2 + (yy - y_s) ** 2) / 72.0)).astype(np.uint8)[:, :, None], 3, 2)
    d = drawer(TALL_FILL='plain')
    d['set_window'](x_w, w_w)
    g_s = d['stage'](spot)[:, :, 0].astype(float)
    gx, gy = (g_s.sum(0) @ np.arange(1080)) / g_s.sum() + 0.5, (g_s.sum(1) @ np.arange(1920)) / g_s.sum() + 0.5
    for f_name in ('fire_px', 'pt'):
        ex, ey = d[f_name](1000.5, y_s + 0.5)
        check(abs(gx - ex) < 0.04 and abs(gy - ey) < 0.04, (f_name, w_w, gx - ex, gy - ey))
# the window that never moves: at 608 columns it fills the height too, and a name must stand where its player does
for v_s in ('608', '609', '920'):
    spot = np.repeat((200.0 * np.exp(-((xx - 1000) ** 2 + (yy - 1000) ** 2) / 72.0)).astype(np.uint8)[:, :, None], 3, 2)
    d = drawer(TALL_FILL='plain', TALL_VIEW=v_s)
    g_s = d['stage'](spot)[:, :, 0].astype(float)
    gy = (g_s.sum(1) @ np.arange(1920)) / g_s.sum() + 0.5
    check(all(abs(gy - d[f_name](1000.5, 1000.5)[1]) < 0.3 for f_name in ('fire_px', 'pt')), (v_s, gy, d['pt'](1000.5, 1000.5)))
# both bands have the blurred picture, turned over at the edge: next to it the bright floor below, the dark roof above; and the lime frame stands round the picture, not round the bands
half_s = np.zeros((1080, 1920, 3), np.uint8); half_s[540:] = 200
for w_w in (920.0, 1000.3, 1111.1, 1200.0):
    d = drawer(TALL_FILL='blur')
    d['set_window'](300.0, w_w)
    top, bot = d['px'](d['VY']), d['px'](d['VY'] + d['VH'])
    g_s = d['stage'](half_s.copy())
    check(top > 200 and g_s[bot:bot + 100].min() > 70 and g_s[top - 100:top].max() < 5, ('bands', w_w, g_s[bot:bot + 100].min(), g_s[top - 100:top].max()))
    d = drawer(TALL_FILL='plain')
    d['set_window'](300.0, w_w)
    g_s = d['stage'](np.zeros((1080, 1920, 3), np.uint8), frame=True)
    rows = np.nonzero(g_s[:, 500].any(axis=1))[0]
    lime = drawer(TALL_FILL='plain')['stage'](np.zeros((1080, 1920, 3), np.uint8), frame=True)
    over = 326 - np.nonzero(lime[:, 500].any(axis=1))[0][0]      # half of the line lies outside the edge
    check(rows[0] == top - over and rows[-1] == bot - 1 + over and not g_s[(top + bot) // 2, 500].any(), ('frame', w_w, rows[0], rows[-1], top, bot))
# no dark line at the edge of the picture
for x_w, w_w in ((0.0, 1200.0), (720.0, 1200.0), (0.0, 920.0), (1000.0, 920.0), (0.0, 607.5)):
    d = drawer(TALL_FILL='plain')
    d['set_window'](x_w, w_w)
    top = d['px'](d['VY'])
    check(d['stage'](np.full((1080, 1920, 3), 60, np.uint8))[top:1920 - top].min() == 60, ('the edge has the colour of the picture', x_w, w_w))

# 23. The drawer's own lines for one clip: what it asks the planner, what it writes, and what each picture gets
import itertools
import textwrap


def lines_of(a, z, after=''):
    i = _rs.index(a, _rs.index(after) if after else 0)
    i = _rs.rindex('\n', 0, i) + 1
    return textwrap.dedent(_rs[i:_rs.index(z, i)])


plan_lines = lines_of('head = next(pictures(src, t0, 0.05), None)', 'sp_str = [')
log_lines = lines_of('wide_s = ', "if segf.endswith('.json')", after='follow, follow_w = played')
json_lines = lines_of("json.dump({", '}, f_out)') + '}, f_out)'
frame_lines = lines_of('if follow_w is not None:', '# the light after the window', after='for t, img in pics:')


def plan_of_drawer(env, played, first=None):
    asked = {}

    def one(name, give):
        def f(*a, **k):
            if k.get('note') is not None and give is None:
                k['note']['why'] = 'a reason'
            asked[name] = (a, k)
            return give
        return f
    ns = {k: k for k in ('bx', 'frames_tr', 'fl', 'fl_raw', 'wrist_hits', 'FPS', 'TALL_VIEW', 'far', 't0', 'bt0', 'bfps', 'srv_f', 'dead_f', 'srv_players_xy',
                         'ball_launch_xy', 'team_of_map', 'want', 'los', 'his', 'srv_players', 'hits_f', 'bf')}
    read = []
    ns.update(pictures=lambda *a: read.append(a) or iter([] if first is None else [first, 'second']), src='src', itertools=itertools, W=1920, K=2, os=types.SimpleNamespace(environ=env), seg={'serving_team': 'serving'}, tallfollow=types.SimpleNamespace(plan_play=one('play', played), window=one('window', 'old'), strong_flights=lambda path, width: ('strong', path, width)))
    ns['ways_out'] = types.SimpleNamespace(say=lambda *a: asked.setdefault('way out', a))
    exec(plan_lines, ns)
    check(read == [('src', 't0', 0.05)], ('the size is asked with a short read of its own: the pictures of the clip start when the window is known', read))
    asked['said'] = (ns['planner'], ns['planner_why'])
    return asked, ns['follow'], ns['follow_w']


asked, f_x, f_w = plan_of_drawer({}, ('x', 'w'))
check(asked.pop('said') == ('play', None), 'the planner is named')
check(asked['play'][1].pop('note') is not None and asked['play'][1].pop('width') == 1920, 'no picture: the design width')
check(asked['play'][1].pop('strong') == ('strong', 'bf', 1920), 'the sure sightings of the same ball file, in the same columns')
check((f_x, f_w) == ('x', 'w') and 'window' not in asked, 'the plan of play is the window')
check(asked['play'] == (('bx', 'frames_tr', 'fl', 'fl_raw'), dict(heard='wrist_hits', fps='FPS', view='TALL_VIEW', far='far', t0='t0', bt0='bt0', bfps='bfps', serve_frame='srv_f', dead_frame='dead_f',
      players='srv_players_xy', launch='ball_launch_xy', serving_team='serving', team_of='team_of_map')), asked)
asked, f_x, f_w = plan_of_drawer({}, ('x', 'w'), first=(0.0, np.zeros((1440, 2560, 3), np.uint8)))
check(asked['play'][1]['width'] == 1280.0, 'the width of the real picture, in columns of the design')
asked, f_x, f_w = plan_of_drawer({}, None)
check(asked.pop('said') == ('ball', 'a reason'), 'the fallback says why')
check(asked.pop('way out') == ('tall window', 'the older window, which goes after the ball alone', 'a reason'), 'and it goes into the list of the reel')
check((f_x, f_w) == ('old', None) and set(asked) == {'play', 'window'}, 'no plan of play: the older window, at its one width')
asked, f_x, f_w = plan_of_drawer({'TALL_PLAN': 'ball'}, ('x', 'w'))
check(asked.pop('said') == ('ball', 'TALL_PLAN=ball'), 'and so does the wish for the older one')
check((f_x, f_w) == ('old', None) and set(asked) == {'window'}, 'TALL_PLAN=ball: the older window')


def log_line(planner, why, ws):
    said = []
    exec(log_lines, {'print': said.append, 'os': os, 'np': np, 'follow': np.array([1.0, 2.0]), 'follow_w': ws, 'planner': planner, 'planner_why': why, 'bf': 'm/ball/c0.npz', 'fl': [], 'fl_raw': [], 'bx': None, 'nf': 2,
                     'srv_f': 0, 'sp_str': [], 'ball_launch_xy': None, 'first_b': None})
    return said[0]


check('plan_play' in log_line('play', None, np.array([920.0, 1100.0])) and 'width 920-1100' in log_line('play', None, np.array([920.0, 1100.0])) and 'ball-first' not in log_line('play', None, np.array([920.0, 1100.0])), log_line('play', None, np.array([920.0, 1100.0])))
check('ball-first' in log_line('ball', 'a reason', None) and 'a reason' in log_line('ball', 'a reason', None) and 'plan_play' not in log_line('ball', 'a reason', None), log_line('ball', 'a reason', None))


def follow_file(xs, ws, planner='play', why=None):
    got = []
    exec(json_lines, {'planner': planner, 'planner_why': why, 'json': types.SimpleNamespace(dump=lambda d, f: got.append(d)), 'f_out': None, 't0': 1.0, 't1': 2.0, 'FPS': 30.0, 'TALL_VIEW': 920, 'srv_f': 5, 'follow': xs, 'follow_w': ws, 'columns': 1920.0})
    return got[0]


check(follow_file([1.23456789, 5.678], [920.0, 921.23456789]) == {'t0': 1.0, 't1': 2.0, 'fps': 30.0, 'view': 920, 'width': 1920.0, 'serve_frame': 5, 'planner': 'play', 'planner_why': None, 'vx': [1.234568, 5.678], 'views': [920.0, 921.234568]}, 'the file has the width of each frame')
check(follow_file([1.234, 5.678], None, 'ball', 'a reason') == {'t0': 1.0, 't1': 2.0, 'fps': 30.0, 'view': 920, 'width': 1920.0, 'serve_frame': 5, 'planner': 'ball', 'planner_why': 'a reason', 'vx': [1.2, 5.7]}, 'the older window: the numbers as before, and why')
# the stored plan keeps the limits at each rate: 0.1 columns a second (and a second per second) over them at most
for f_s in (24.0, 25.0, 30000 / 1001, 30.0, 50.0, 60000 / 1001, 60.0, 120.0):
    n_s = int(5 * f_s)
    b_s = np.full(n_s, np.nan); b_s[int(2 * f_s):int(2.4 * f_s)] = 1700.0
    pl_s = tf.plan_play(b_s, still(n_s, p0=LEFT, p1=RIGHT), [flight(int(f_s), 200, 700, int(1.5 * f_s), 900, 300), flight(int(3 * f_s), 900, 300, int(3.5 * f_s), 1600, 700)], [], fps=f_s, bfps=f_s)
    st = follow_file(list(pl_s[0]), list(pl_s[1]))
    x0, wd = np.array(st['vx']), np.array(st['views'])
    tops = [max(np.abs(np.diff(v, o)).max() for v in vs) * f_s ** o for vs, o in (((x0, x0 + wd), 1), ((x0, x0 + wd), 2), ((wd,), 1), ((wd,), 2))]
    check(len(x0) == n_s and all(a <= b + 0.1 for a, b in zip(tops, (tf.PLAY_SPEED, tf.PLAY_ACC, tf.PLAY_ZOOM, tf.PLAY_ZOOM_ACC))) and tops[1] > 0.9 * tf.PLAY_ACC, (f_s, tops))
    check(all(inside(pl_s, int(t * f_s), *lohi) for t, lohi in ((1.0, (100, 300)), (3.5, (1500, 1700)))), ('both hits at each rate', f_s))
for n_f, xw in ((0, (100.0, 920.0)), (1, (200.5, 1200.0)), (9, (200.5, 1200.0))):
    d = drawer()
    d.update(n=n_f, follow=[100.0, 200.5], follow_w=[920.0, 1200.0], fire_clip_y=None)
    exec(frame_lines, d)
    check(d['PLAY'] == xw and d['fire_clip_y'] == (d['px'](d['VY']), d['px'](d['VY'] + d['VH'])), (n_f, d['PLAY'], d['fire_clip_y']))
    d = drawer()
    d.update(n=n_f, follow=[100.0, 200.6], follow_w=None, fire_clip_y='as it was')
    exec(frame_lines, d)
    check(d['PLAY'] is None and d['VX'] == (100 if n_f == 0 else 201) and d['fire_clip_y'] == 'as it was', (n_f, d['VX']))
# the ball of fire grows and shrinks with the picture, in both ways to draw it
size = [q.split('* dp_f')[0].strip() for q in _rs.split('scale=')[1:] if q.startswith(('(FIRE_SCALE', 'FIRE_SCALE'))]
d = drawer()
for w_bad in (0.0, -10.0, 500.0, 2500.0, float('nan')):
    try:
        d['set_window'](0.0, w_bad)
        check(False, ('a window that cannot be drawn', w_bad))
    except SystemExit as e:
        check('cannot be drawn' in str(e), str(e))
for w_bad in ('500', '-100', '2500'):
    try:
        drawer(TALL_VIEW=w_bad)
        check(False, ('refused before any picture', w_bad))
    except SystemExit as e:
        check(w_bad in str(e), str(e))
check(len(size) == 2 and all(eval(q, d) == d['FIRE_SCALE'] for q in size), size)
d['set_window'](300.0, 1200.0)
check(all(abs(eval(q, d) - 0.9 * d['K']) < 1e-9 for q in size), size)

# 24. The numbers of the plan of play. They were measured together on 15 clips of two films (README, "The window of the tall
#     reel"). Who changes one measures the clips again, and then changes it here too.
check((tf.PLAY_WIDE, tf.PLAY_SPEED, tf.PLAY_ACC, tf.PLAY_ZOOM, tf.PLAY_ZOOM_ACC) == (1200.0, 420.0, 1200.0, 110.0, 220.0), 'the limits')
check((tf.HIT_REACH, tf.HIT_SAME_S, tf.SWING, tf.SWING_LEAD, tf.SWING_BALL, tf.AHEAD_S, tf.RUN_WAY, tf.RUN_BACK) == (1.3, 0.35, 0.045, 1.2, 280.0, 2.0, 180.0, 60.0), 'what a hit is, and a run')
check((tf.W_HIT, tf.W_SWING, tf.W_SERVE, tf.W_BALL, tf.W_FOCUS, tf.W_ROOM, tf.W_STIR, tf.W_RUN) == (24.0, 10.0, 6.0, 5.0, 0.8, 0.3, 3.0, 6.0), 'the weights')
check((tf.ROOM_SERVE, tf.ROOM_BALL, tf.ROOM_FOCUS, tf.C_WIDE, tf.C_WAY, tf.C_TURN) == (330.0, 200.0, 50.0, 0.05, 3.0, 120.0), 'the room and the costs')

# 25. The door of plan_play: any input gives a good plan or None with a reason, in time, at any rate and any width of the film
nan, inf = float('nan'), float('inf')
fl_ok = [flight(30, 200, 700, 45, 900, 300)]
base = dict(ball=None, track_frames=two, flights=fl_ok, raw_flights=fl_ok, heard={75: {1: 0.2}}, far=(7,), serve_frame=20, dead_frame=140, players=[{'id': 1, 'x': 1600.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': list(RIGHT)}], launch=(1600.0, 700.0))


def door(**k):
    note = {}
    got = tf.plan_play(**{**base, **k}, note=note)
    if got is None:
        check(isinstance(note.get('why'), str) and note['why'], (list(k), note))
        return note['why']
    check(note == {} and len(got[0]) == len(got[1]) == len({**base, **k}['track_frames']), list(k))
    check(tf.plan_faults(*got, k.get('fps', 30.0), k.get('view', 920.0), max(k.get('view', 920.0), 1200.0)) == [], list(k))
    return got


good = door()
same = lambda got: not isinstance(got, str) and np.abs(np.array(got) - np.array(good)).max() < 1e-6
for name, bad in (('fps', 0.0), ('fps', -30.0), ('fps', nan), ('fps', None), ('bfps', 0.0), ('bfps', inf), ('view', 0.0), ('view', -100.0), ('view', nan), ('width', 0.0), ('width', None), ('t0', nan), ('bt0', 'x')):
    check(name in door(**{name: bad}), (name, bad))
check('does not fit' in door(view=2000.0) and 'short' in door(track_frames=[]) and 'short' in door(track_frames=None or two[:5]), 'reasons')
check(tf.plan_play(None, None, None, None, None, note={}) is None, 'nothing at all')
# a value that is no number is dropped, and the plan is as if it were never there
check(same(door(flights=fl_ok + [{'pts': [[nan, 200, 700], [11, 220, 700], [12, 240, 700], [13, 260, 700]]}])), 'a flight with no time')
check(same(door(flights=fl_ok + [{'pts': [[100, nan, 700], [101, inf, 700], [102, 240, None], [103, 260, 700]]}, {}, None, {'pts': None}, {'pts': [None, [1], [1, 2]]}])), 'flights with no place')
check(same(door(raw_flights=fl_ok + [{'pts': [[100 + j, nan, 700] for j in range(9)]}, None])), 'and before the filter')
check(same(door(heard={75: {1: 0.2, 0: nan}, 90: {0: inf}, 95: {0: None}, 100: None, 'x': {0: 9.0}, 105: {'y': 1.0}})), 'speeds that are none')
check(same(door(ball=[None] * 150)) and same(door(ball=[inf, None, nan] * 50)) and same(door(ball=[])), 'a ball that is never seen')
check(door(ball=[None, 500.0, 510.0] + [None] * 147, heard={2: {0: 0.2}}) is not None, 'None between the places of the ball')
junk = [{**f, 5: None, 6: [nan, 1, 2, 3], 8: [100.0, 500.0, inf, 1000.0], 9: [1, 2], 10: [500.0, 500.0, 300.0, 1000.0], 11: [-200.0, 500.0, -50.0, 1000.0], 12: [2000.0, 500.0, 2100.0, 1000.0], 'x': list(LEFT), 13: 'box'} for f in two]
check(same(door(track_frames=junk)), 'boxes that are none, inside out, or outside the picture')
check(same(door(track_frames=[{str(k): b for k, b in f.items()} for f in two])), 'names of players as text')
check(same(door(players=base['players'] + [{'id': 0, 'x': nan, 'y': 1.0, 'wrist_spd': 9.0}])) and same(door(launch=(nan, 5.0), players=[{**base['players'][0], 'box': [nan] * 4}])), 'a server with no place')
check(same(door(serve_frame=20.4)) and door(serve_frame=nan, dead_frame=inf) is not None and door(serve_frame=9999, dead_frame=-5) is not None, 'moments')
check(tf.near_hits([], two, heard={15: {0: nan, 1: 0.02}}) == [] and tf.near_hits([], two, heard={15: {0: inf, 1: 0.02}}) == [], 'near_hits itself')
check(tf._runs_out([{0: None}] * 30, set(), 30.0) == [] and tf.near_hits(fl_ok, [{0: None}] * 60) == [], 'and _runs_out')
check(np.isfinite(tf.play_window(None, [{}] * 30, [], serve_frame=15, server={'id': 1, 'box': [nan, 500.0, 300.0, 1000.0]})[0]).all(), 'and play_window')
# whatever goes wrong inside: None, and the reason
for e_type in (ImportError, ValueError, RuntimeError, TypeError, KeyError, ZeroDivisionError, MemoryError):
    def broken(*a, **k):
        raise e_type('broken inside')
    tf._solve_play = broken
    try:
        check('broken inside' in door() and e_type.__name__ in door(), e_type)
    finally:
        tf._solve_play = _solve
for wrong in ((np.full(150, 900.0), np.full(150, 920.0)), (np.where(np.arange(150) < 75, 500.0, 700.0), np.full(150, 920.0)), (np.full(150, nan), np.full(150, 920.0)), (np.full(150, 900.0), np.where(np.arange(150) < 75, 920.0, 1200.0))):
    _pw = tf.play_window
    tf.play_window = lambda *a, **k: (wrong[0] if wrong[1].max() > 1000 or np.ptp(wrong[0]) else wrong[0] + 200.0, wrong[1])
    try:
        check('not good' in door(), 'a plan that breaks a limit does not go out')
    finally:
        tf.play_window = _pw
tf._solve_play = lambda *a, **k: None
try:
    check('no answer' in door(), 'no answer')
finally:
    tf._solve_play = _solve
# what plan_play hands on
got_args = {}
_pw = tf.play_window
tf.play_window = lambda *a, **k: got_args.update(a=a, k=k)
try:
    tf.plan_play(**base, note={})
finally:
    tf.play_window = _pw
check(got_args['a'][5] == (7,) and got_args['k']['until'] > 0, 'who is far, and until when')
only7 = tf.plan_play(None, still(60, p7=(1500.0, 250.0, 1700.0, 380.0)), [], [], far=(7,), note={})
check(only7[0].max() < 400.0, 'the window does not go to a far player as if near')

# the time: the solver gets what is left of it, and when it is over there is no plan, also when only the second one is late
import time as _time
rng = np.random.default_rng(1)
n_l = 2400
big_l = [{0: [a, 400.0, a + 180.0, 1000.0], 1: [b, 400.0, b + 180.0, 1000.0]} for a, b in rng.uniform(0, 1700, (n_l, 2))]
t_l = _time.monotonic()
note = {}
check(tf.plan_play(rng.uniform(30, 1890, n_l), big_l, [], [], note=note, seconds=0.3) is None and 'time' in note['why'], note)
check(_time.monotonic() - t_l < 3.0, ('the time is kept', _time.monotonic() - t_l))
check('time' in door(seconds=0.0), 'no time at all')
calls = []


def late(*a, **k):
    calls.append(1)
    if len(calls) == 1:
        return _solve(*a, **k)
    _time.sleep(0.4)
    return None


tf._solve_play = late
try:
    note = {}
    check(tf.plan_play(None, two, [], [], far=(7,), note=note, seconds=0.4) is None and len(calls) == 2, 'the second plan came too late')
finally:
    tf._solve_play = _solve
# the number of places does not grow with the rate, nor without end with the length
places = []


def count(n, *a, **k):
    places.append(n)
    return None


tf._solve_play = count
try:
    for f_l, sec in ((30.0, 5), (60.0, 5), (120.0, 5), (30.0, 210), (120.0, 210)):
        tf.plan_play(None, [{}] * int(f_l * sec), [], [], fps=f_l, note={})
finally:
    tf._solve_play = _solve
check(places[0] == 150 and places[1] in (150, 151) and places[2] in (150, 151) and max(places) <= tf.PLAN_KNOTS + 1 and min(places[3:]) >= 2100, places)

# the same play at another rate gives the same window (1.25% of the picture, at a moment that is at most one picture of 30 a second away: another rate sees the ball first and last at
# other moments), and at another width of the film the very same, in its columns
ref = None
for f_r in (30000 / 1001, 24.0, 60.0, 120.0):
    n_r = int(round(5 * f_r))
    b_r = np.full(n_r, np.nan); b_r[int(round(2.0 * f_r)):int(round(2.7 * f_r))] = 1400.0          # a place that a window can reach in time
    x_r, w_r = tf.plan_play(b_r, still(n_r, p0=LEFT), fl_ok and [flight(int(round(f_r)), 250, 700, int(round(1.6 * f_r)), 900, 300)], [], heard={int(round(4 * f_r)): {0: 0.2}}, fps=f_r, bfps=f_r, serve_frame=int(0.5 * f_r), dead_frame=int(4.5 * f_r))
    at_t = [[np.interp(np.arange(0.0, 4.9, 0.1) + d, np.arange(n_r) / f_r, v) for d in (-1 / 30, 0.0, 1 / 30)] for v in (x_r, w_r)]
    ref = ref or at_t
    apart_r = [np.maximum(np.min(b, 0) - a[1], a[1] - np.max(b, 0)).max() for a, b in zip(at_t, ref)]
    check(max(apart_r) < 24.0, (f_r, apart_r))
b_o = np.full(150, np.nan); b_o[60:70] = 1850.0; b_o[90] = 700.0
one = lambda k: tf.plan_play(b_o * k, [{p: [v * k for v in b] for p, b in f.items()} for f in two], [{'pts': [[p[0], p[1] * k, p[2] * k] for p in fl_ok[0]['pts']]}], [], heard={110: {1: 0.2}}, far=(7,), serve_frame=20,
                             players=[{'id': 1, 'x': 1600.0 * k, 'y': 1000.0 * k, 'far': False, 'wrist_spd': 0.2, 'box': [v * k for v in RIGHT]}], launch=(1600.0 * k, 700.0 * k), view=920.0 * k, width=1920.0 * k)
o1 = one(1.0)
for k_w in (2 / 3, 4 / 3, 2.0):
    ok = one(k_w)
    check(np.abs(np.array(ok) / k_w - np.array(o1)).max() < 1e-6 and (ok[0] + ok[1]).max() <= 1920.0 * k_w + 1e-6, ('a film of another width', k_w))
at_side = tf.plan_play(np.full(60, 1200.0), still(60, p0=(1100.0, 300.0, 1280.0, 700.0)), [], [], view=640.0, width=1280.0)
check((at_side[0] + at_side[1]).max() <= 1280.0 + 1e-6 and at_side[0].min() > 400.0, 'a player at the right side of a film of 1280')
# a turn is a matter of seconds: found at each rate, at the same moment
for f_t in (24.0, 30.0, 60.0, 120.0):
    tn = [[k, 100.0 + 400.0 * (0.4 - abs(k / f_t - 0.4)), 500.0] for k in range(int(0.8 * f_t))]
    got_t = tf.flight_turns(tn, f_t)
    check(len(got_t) == 1 and abs(got_t[0] / f_t - 0.4) < 0.06, (f_t, got_t))
    check(tf.flight_turns([[p[0], 100.0 + (p[1] - 100.0) * 0.25, p[2]] for p in tn], f_t) == [], ('a slow ball at each rate', f_t))
    hits_t = tf.near_hits([{'pts': tn}], still(60, p0=(150.0, 400.0, 350.0, 1000.0)), bfps=f_t)
    check(any(abs(h['f'] - 12) <= 2 for h in hits_t) or hits_t[0]['f'] == 0, hits_t)
turn120 = [[k, 100.0 + 400.0 * (9 - abs(k - 9)) / 120.0, 500.0] for k in range(20)]
check(len(tf.flight_turns(turn120, 120.0)) == 1, 'a short flight at a high rate')
calls_t = []
_ft = tf.flight_turns
tf.flight_turns = lambda pts, *a: calls_t.append(a) or []
try:
    tf.near_hits(fl_ok, two, bfps=120.0)
finally:
    tf.flight_turns = _ft
check(calls_t == [(120.0,)], 'near_hits says the rate of the ball file')
# the costs do their work: without the cost of the way the window goes further, of the turns it turns more, of the width it is wider
def cost_plan(ball_c, tracks_c, *more, **k):
    return lambda: tf.plan_play(ball_c, tracks_c, *(more or ([], [])), **k)


b_c, b_w = np.full(150, np.nan), np.full(150, np.nan)
b_c[::7] = 900.0 + 500.0 * np.sin(np.arange(0, 150, 7) / 15.0)
b_w[::7] = 900.0 + 400.0 * np.sin(np.arange(0, 150, 7))
busy = cost_plan(b_c, two, fl_ok, [], heard={75: {1: 0.2}, 110: {0: 0.2}})
calm = cost_plan(b_w, still(150, p0=(700.0, 300.0, 900.0, 1000.0), p1=(1000.0, 400.0, 1200.0, 1000.0)))
way = lambda p: np.abs(np.diff(p[0] + 0.5 * p[1])).sum()
turning = lambda p: np.abs(np.diff(p[0] + 0.5 * p[1], 2)).sum()
prices_c, tf.C_SIZE = tf.C_SIZE, 0.0          # each cost by itself: the price of a change of the width makes the window calm too
for c_name, plan_c, measure, more in (('C_WAY', busy, way, 25.0), ('C_TURN', busy, turning, 4.0), ('C_WIDE', calm, lambda p: p[1].mean(), 8.0)):
    was, usual = getattr(tf, c_name), measure(plan_c())
    setattr(tf, c_name, 0.0)
    try:
        check(measure(plan_c()) > usual + more, (c_name, measure(plan_c()), usual))
    finally:
        setattr(tf, c_name, was)
tf.C_SIZE = prices_c
# a ball that goes a little further than the widest window, to and fro: the window does not swing with it; one that it can hold stays in
def swinging(side):
    b_s = 960.0 + side * np.sin(2.0 * np.pi * np.arange(300) / 42.0)
    x_s, w_s = tf.play_window(b_s, [{} for _ in range(300)], [], 30.0, 920.0)[:2]
    step = np.diff((x_s + 0.5 * w_s)[20:-20])
    way_s = np.sign(step[np.abs(step) > 1.0])
    return int((np.diff(way_s) != 0).sum()), int(((b_s < x_s - 0.5) | (b_s > x_s + w_s + 0.5)).sum())


check(swinging(620.0)[0] <= 1, ('the window swings with the ball', swinging(620.0)))
# ... and one that goes 100 columns further at each side, out and back in 1.4 s, takes it along a little: the ball comes first (the owner), and the window makes a tenth of its way
swing_x = [tf.play_window(960.0 + 700.0 * np.sin(2.0 * np.pi * np.arange(300) / 42.0), [{} for _ in range(300)], [], 30.0, 920.0)[0]]
check(np.abs(np.diff(swing_x[0])).sum() < 0.1 * 4 * 700.0 * 300 / 42.0, np.abs(np.diff(swing_x[0])).sum())
check(swinging(560.0) == (0, 0), ('a ball that the window can hold stays in it', swinging(560.0)))
# _between: the frames between the places keep the limits, start and end at the places, and one step changes nothing
rough = np.cumsum(np.cumsum(rng.uniform(-1.0, 1.0, 40)))
for k_b in (1, 2, 3, 4, 5):
    n_b = 39 * k_b + 1 - (k_b > 2)
    fine = tf._between(rough, k_b, n_b)
    check(len(fine) == n_b and abs(fine[0] - rough[0]) < 1e-9 and np.abs(fine[::k_b] - rough[:len(fine[::k_b])]).max() < 0.26, k_b)
    check(np.abs(np.diff(fine, 2)).max() * k_b ** 2 <= np.abs(np.diff(rough, 2)).max() + 1e-9 and np.abs(np.diff(fine)).max() * k_b <= np.abs(np.diff(rough)).max() + 1e-9, k_b)
# plan_faults names each limit
still_x, still_w = np.full(100, 500.0), np.full(100, 920.0)
ramp = np.arange(100.0)
check(tf.plan_faults(still_x, still_w, 30.0, 920.0, 1200.0) == [] and tf.plan_faults(still_x[:2], still_w[:2], 30.0, 920.0, 1200.0), 'good, and too short')
for wrong_x, wrong_w, word in ((still_x - 501.0, still_w, 'leaves'), (still_x + 501.0, still_w, 'leaves'), (still_x, still_w - 1.5, 'width is'), (still_x - 100, still_w + 300.0, 'width is'), (300.0 + 14.1 * ramp[:50], still_w[:50], 'speed'),
                               (500.0 + 0.7 * (ramp % 2), still_w, 'change of speed'), (300.0 - 1.9 * ramp, 920.0 + 3.8 * ramp[::1] * 0.99, 'speed of the width'), (still_x, 1000.0 + 0.13 * (ramp % 2), 'change of speed of the width')):
    check(any(word in t for t in tf.plan_faults(wrong_x, wrong_w, 30.0, 920.0, 1200.0)), (word, tf.plan_faults(wrong_x, wrong_w, 30.0, 920.0, 1200.0)))
check(tf.plan_faults(300.0 + 10.0 * ramp[:60], np.full(60, 613.0), 30.0, 613.0, 800.0, 1280.0) and not tf.plan_faults(300.0 + 10.0 * ramp[:60], np.full(60, 613.0), 30.0, 613.0, 800.0, 1920.0), 'the limits belong to the width of the film')

# the constants of the door, and what plan_play hands to the plan at another rate and another width
check((tf.PLAN_RATE, tf.PLAN_KNOTS, tf.PLAN_SECONDS, tf.REF_FPS) == (30.0, 3000, 8.0, 30000.0 / 1001.0), 'the size and the time of a plan')
check(tf._clean_boxes([{0: LEFT, 1: (300.0, 1.0, 200.0, 9.0), 2: (200.0, 9.0, 300.0, 1.0), 3: (-200.0, 1.0, -50.0, 9.0), 4: (2000.0, 1.0, 2100.0, 9.0), 5: (-50.0, 1.0, 50.0, 9.0)}]) == [{0: list(LEFT), 5: [-50.0, 1.0, 50.0, 9.0]}], 'boxes that are inside out, or beside the picture')


def handed(**k):
    """What `play_window` gets: (ball, tracks, hits, rate, view, far, serve_frame, server, stirs, last)."""
    got = []
    was = tf.play_window
    tf.play_window = lambda *a, **q: got.append(a)
    try:
        tf.plan_play(**{**base, **k}, note={})
    finally:
        tf.play_window = was
    return got[0]


b60 = np.full(300, np.nan)
b60[121:141:2] = np.arange(800.0, 900.0, 10.0)      # seen on odd frames only, between the places of the plan
h60 = handed(ball=b60, track_frames=still(300, p0=LEFT, p1=RIGHT), fps=60.0, bfps=60.0, serve_frame=40, dead_frame=280)
check(np.isfinite(h60[0]).sum() >= 10 and h60[3] == 30.0 and h60[6] == 20 and h60[9] == 149, (np.isfinite(h60[0]).sum(), h60[3], h60[6], h60[9]))
for k_w in (1.0, 2 / 3, 4 / 3):
    who = [{'id': i, 'x': x * k_w, 'y': 1000.0 * k_w, 'far': False, 'wrist_spd': 0.05, 'box': [v * k_w for v in b]} for i, x, b in ((0, 250.0, LEFT), (1, 1600.0, RIGHT))]
    h_w = handed(track_frames=[{p: [v * k_w for v in b] for p, b in f.items()} for f in two], players=who, launch=(1000.0 * k_w, 700.0 * k_w), view=920.0 * k_w, width=1920.0 * k_w)
    check(h_w[7]['id'] == 1 and abs(h_w[7]['x'] - 1600.0) < 1e-6 and np.abs(np.array(h_w[7]['box']) - RIGHT).max() < 1e-6 and abs(h_w[4] - 920.0) < 1e-6, (k_w, h_w[7]))
# the solver itself is told how much time is left
import scipy.optimize
given = []
_lp = scipy.optimize.linprog
scipy.optimize.linprog = lambda *a, **k: given.append(k.get('options')) or _lp(*a, **k)
try:
    check(tf.plan_play(**base, seconds=5.0) is not None, 'a plan in time')
finally:
    scipy.optimize.linprog = _lp
check(given and all(0.0 < g['time_limit'] <= 5.0 for g in given), given)
# a round turn (the ball needs 0.1 s to turn) is seen over 0.1 s, not over 3 points of a fast camera
for f_t in (30.0, 60.0, 120.0):
    spd = np.clip((0.4 - np.arange(int(0.8 * f_t)) / f_t) / 0.05, -1.0, 1.0) * 400.0
    round_t = [[k, 300.0 + v, 500.0] for k, v in enumerate(np.cumsum(spd) / f_t)]
    check(len(tf.flight_turns(round_t, f_t)) == 1, ('a round turn', f_t, tf.flight_turns(round_t, f_t)))
# a window that fills the height shows the picture from its first line to its last; every other one keeps its shape to the part of a line
for w_w in (606.0, 608.0, 609.4, 609.5, 700.7, 920.0, 1000.3, 1111.1):
    d = drawer(TALL_FILL='plain')
    d['set_window'](300.0, w_w)
    y0, y1 = d['pt'](0.0, 0.0)[1], d['pt'](0.0, 1080.0)[1]
    want_h = 1920.0 if d['VY'] <= 0 else 1080.0 * 1080.0 / w_w
    check(abs(y1 - y0 - want_h) < 1e-6 and abs(y0 + y1 - 1920.0) < 1e-6, ('the height of the picture', w_w, y0, y1))

# the widest window is the same for the plan and for its check: a full-height crop keeps its width, so a plan that widens it is refused
check([tf._widest(v) for v in (608.0, 699.0, 700.0, 920.0, 1440.0)] == [608.0, 699.0, 1200.0, 1200.0, 1440.0], 'the widest window')
grow = np.linspace(0.0, 1.0, 150)
grow = 42.0 * grow * grow * (3.0 - 2.0 * grow)
_pw = tf.play_window
try:
    for v_w, fine in ((608.0, False), (920.0, True)):
        tf.play_window = lambda *a, **k: (np.full(150, 500.0), v_w + grow)
        note = {}
        got = tf.plan_play(**{**base, 'view': v_w}, note=note)
        check((got is not None) if fine else (got is None and 'the width is 608.0 to 650.0, not 608 to 608' in note['why']), (v_w, note))
finally:
    tf.play_window = _pw
# a clip of any length: 3000 places at most, an answer in time, and a true reason when it is too long for that
for f_l, n_l in ((30.0, 3000), (30.0, 3001), (30.0, 6000), (30.0, 8998), (120.0, 35989)):
    check(len(handed(track_frames=[{}] * n_l, fps=f_l)[1]) <= 3000, ('places', f_l, n_l))
check('too long for 3000 places' in door(track_frames=[{}] * 8999), 'one frame more')
for sec in (210, 600, 1200):
    n_l = int(sec * 30000 / 1001)
    xs_l = rng.uniform(0, 1700, (n_l, 2))
    tr_l = [{0: [a, 400.0, a + 180.0, 1000.0], 1: [b, 400.0, b + 180.0, 1000.0]} for a, b in xs_l]
    t_l, note = _time.monotonic(), {}
    got = tf.plan_play(rng.uniform(30, 1890, n_l), tr_l, [], [], fps=30000 / 1001, bfps=30000 / 1001, note=note)
    check(_time.monotonic() - t_l < 10.0, ('the time of a long clip', sec, _time.monotonic() - t_l))
    if got is None:
        check(note['why'] == (f'a clip of {sec} s is too long for 3000 places' if sec > 300 else 'the time for the plan was over'), (sec, note))
    else:
        check(sec == 210 and len(got[0]) == n_l and tf.plan_faults(*got, 30000 / 1001, 920.0, 1200.0) == [], (sec, 'a good plan'))
check(door(fps=8.0) == '8 frames a second are too few' and not isinstance(door(fps=9.5), str), 'a very slow film')
# the time is looked at before the ball is cleaned, which is slow on a long clip
_cb = tf.clean_ball_track
tf.clean_ball_track = lambda *a, **k: check(False, 'the ball is cleaned after the time is over')
try:
    check(door(ball=[900.0] * 150, seconds=0.0) == 'the time for the plan was over', 'no time for the ball')
finally:
    tf.clean_ball_track = _cb
# the time ends inside the solver: the real one stops by itself, and the reason is the time; another failure keeps its own words
for change, why in (({'options': {'time_limit': 1e-6}}, 'the time for the plan was over'), ({'bounds': (2.0, 1.0)}, 'the solver has no answer')):
    scipy.optimize.linprog = lambda *a, **k: _lp(*a, **{**k, **change})
    try:
        check(door().startswith(why), (why, door()))
    finally:
        scipy.optimize.linprog = _lp
# the ball seen elsewhere says that a near wrist did not hit: 0.13 s before and after, at any rate
for f_n, in_reach, out_of_reach in ((15.0, 2, 3), (30.0, 4, 5), (60.0, 8, 9), (120.0, 16, 17)):
    for off, hit_is_near in ((in_reach, False), (-in_reach, False), (out_of_reach, True), (-out_of_reach, True)):
        b_n = np.full(150, np.nan)
        b_n[75 + off] = 1700.0
        got = tf.near_hits([], still(150, p0=LEFT), heard={75: {0: 0.2}}, ball=b_n, fps=f_n)
        check([h['f'] for h in got] == ([75] if hit_is_near else []), ('the ball elsewhere', f_n, off, got))

# 26. The ball after the serve. Two moments of a real reel where the window lost the ball, and one false hit, as made-up clips:
#     what is no proof (a pattern on a body, a hand that moves), and what can be worked out (the way of a ball that comes near).
FAR_L = (560.0, 250.0, 600.0, 380.0)
only_r = still(180, p1=RIGHT, p7=FAR7)             # the near-left player is outside the picture
rider = {'pts': [[f, 1600.0 - 2.0 * (f - 86), 640.0] for f in range(86, 101)], 'body': 1.0}      # a pattern on the shirt of player 1
to_far, to_left = flight(20, 1600, 700, 35, 900, 330), flight(44, 900, 300, 56, 640, 430)
kw26 = dict(fps=30.0, view=920.0, far=(7,), serve_frame=15, dead_frame=170)
p26 = tf.plan_play(None, only_r, [to_far, to_left, rider], [to_far, to_left, rider], **kw26)
k26 = tf.known_play(None, only_r, [to_far, to_left, rider], heard={}, far=(7,), last=175, serve=15)
unseen26 = [h for h in k26['hits'] if h['pid'] is None]
shows26 = lambda p, q, lo, hi: p[0][q] <= lo + 1.0 and p[0][q] + p[1][q] >= hi - 1.0
check(limits_ok(p26) and all(shows26(p26, q, k26['road'][q], k26['road'][q]) for q in range(57, 62)) and all(shows26(p26, q, 24.5, 160.0) for q in range(69, 75)) and all(shows26(p26, q, 0.0, 160.0) for q in range(75, 131)), ('the ball goes to a player outside the film at the left: the window has the ball, and stands at that side from the hit on', p26[0][55:170:5]))
check(np.diff(p26[0][137:]).max() <= 400.0 / tf.BACK_S / 30.0 + 0.05 and p26[0][174] > 300.0 and np.diff(p26[0][120:174]).min() > -0.01, ('nobody saw the ball come back in 2 s (frame 137): the window goes to the near player who is in the picture, slowly', p26[0][115:175:5]))
check(len(unseen26) == 1 and unseen26[0]['road'] and (unseen26[0]['f'], unseen26[0]['lo'], unseen26[0]['hi']) == (77, 0.0, tf.EDGE_ROOM) and unseen26[0]['way'] < 0.0, k26['hits'])
check([(h['f'], h['pid']) for h in k26['hits'] if h['pid'] is not None] == [(20, 1)] and [h['pid'] for h in k26['stirs']] == [1, 1][:len(k26['stirs'])] and k26['stirs'], ('a rider is a stir and no hit', k26))
check(np.isfinite(k26['road'][57:69]).all() and (np.diff(k26['road'][57:69]) < 0).all() and np.isnan(k26['road'][69:]).all(), ('the way of the ball ends where it leaves the film', k26['road'][50:80]))
# the same to the right side, mirrored: no side has a rule of its own
mir = lambda fl: {**fl, 'pts': [[f, 1920.0 - x, y] for f, x, y in fl['pts']]}
mirror = [{k: [1920.0 - b[2], b[1], 1920.0 - b[0], b[3]] for k, b in m.items()} for m in only_r]
m26 = tf.known_play(None, mirror, [mir(to_far), mir(to_left), mir(rider)], heard={}, far=(7,), last=175, serve=15)
check([(h['f'], h['pid'], h['lo'], h['hi']) for h in m26['hits']] == [(h['f'], h['pid'], 1920.0 - h['hi'], 1920.0 - h['lo']) for h in k26['hits']] and np.allclose(np.nan_to_num(1920.0 - m26['road'], nan=-1.0), np.nan_to_num(k26['road'], nan=-1.0)), 'mirrored')
# a hit that is heard on the way gives the time; the player who stands there is the hitter
snd = tf.known_play(None, only_r, [to_far, to_left], heard={70: {1: 0.1 * S}}, far=(7,), last=175, serve=15)
check([(h['f'], h['pid']) for h in snd['hits']] == [(20, 1), (70, None)], snd['hits'])
both26 = still(180, p0=(20.0, 500.0, 220.0, 1000.0), p1=RIGHT, p7=FAR7)
h26 = tf.known_play(None, both26, [to_far, to_left], heard={}, far=(7,), last=175)['hits']
check([(h['f'], h['pid'], h['lo'], h['hi']) for h in h26] == [(20, 1, 1500.0, 1700.0), (77, 0, 20.0, 220.0)] and h26[1]['w'] == tf.W_UNSEEN, h26)
# ... but a wrist of the partner at the other side is no hit when the ball goes to the left
w26 = tf.known_play(None, both26, [to_left], heard={75: {1: 2 * S, 0: 0.2 * S}}, far=(7,), last=175)['hits']
check([(h['f'], h['pid']) for h in w26] == [(75, 0)], w26)
# a ball that stays high (over the far feet), goes away, or comes before the serve gives no hit
for fl_no, more in ((flight(44, 900, 200, 56, 640, 260), {}), (flight(44, 640, 430, 56, 900, 300), {}), (to_left, dict(serve=90))):
    got = tf.known_play(None, only_r, [fl_no], heard={}, far=(7,), last=175, **more)['hits']
    check([h for h in got if h.get('road')] == [], (fl_no['pts'][0], got))
check([h for h in tf.known_play(None, only_r, [to_left], heard={}, far=(7,), last=60)['hits'] if h.get('road')] == [], 'nor after the end of the point')
check(tf.ball_road([to_left], [{1: list(RIGHT)}] * 180, [], far=(7,))[1] == [], 'without a far player nobody knows where the far side is')
# what a rider is: slow against ITS player, also when that player runs; a ball in front of a body is not, and one off the body never
runs = [{1: [300.0 + 8.0 * q, 400.0, 500.0 + 8.0 * q, 900.0]} for q in range(60)]
along = {'pts': [[f, 400.0 + 8.0 * f, 600.0] for f in range(20, 35)], 'body': 1.0}
past = {'pts': [[f, 400.0 + 8.0 * f + 45.0 * (f - 27), 600.0] for f in range(20, 35)], 'body': 1.0}
slow_free = {'pts': [[f, 400.0 + 8.0 * f, 600.0] for f in range(20, 35)], 'body': 0.5}
check(tf.split_riders([along, past, slow_free], runs) == ([past, slow_free], [along]), 'the speed against the player, not in the picture')
check(tf.split_riders([along], [{}] * 60) == ([along], []) and tf.split_riders([along], runs, far=(1,)) == ([along], []), 'nobody near: nothing to say')
half = {'pts': [[2 * f, x, y] for f, x, y in past['pts']], 'body': 1.0}
check(tf.split_riders([half], runs, bfps=60.0) == ([half], []) and tf.split_riders([{**along, 'pts': [[2 * f, x, y] for f, x, y in along['pts']]}], runs, bfps=60.0)[0] == [], 'the rate of the ball file')
# ... and the place that only a rider gave is no place of the ball
b26 = np.full(180, np.nan); b26[86:101] = [p[1] for p in rider['pts']]; b26[44:57] = [p[1] for p in to_left['pts']]
s26 = tf.known_play(b26, only_r, [to_left, rider], heard={}, far=(7,), last=175)['ball']
check(np.isnan(s26[86:101]).all() and np.isfinite(s26[44:57]).all(), s26[40:105])
# a heard hit where nobody who is seen swings, and one near player is out of the picture: it is at the side where they left
left_at = [({0: [max(0.0, 100.0 - 5.0 * q), 500.0, 300.0 - 5.0 * q, 1000.0]} if q < 40 else {}) | {1: list(RIGHT), 7: list(FAR7)} for q in range(150)]
u26 = tf.known_play(None, left_at, [], heard={75: {1: 0.3 * S, 7: 0.1 * S}}, far=(7,))['hits']
check([(h['f'], h['pid'], h['lo'], h['hi']) for h in u26] == [(75, None, 0.0, tf.EDGE_ROOM)], u26)
pu = tf.plan_play(None, left_at, [], [], heard={75: {1: 0.3 * S, 7: 0.1 * S}}, fps=30.0, view=920.0, far=(7,), dead_frame=140)
check(all(shows26(pu, q, 0.0, 160.0) for q in (66, 75, 79, 135)), ('no window can show that hitter: it stands at that side, and time alone does not call it back', pu[0][60:140:8]))
for heard_no, frames_no, ball_no in (({75: {1: 1.1 * S}}, left_at, None), ({75: {1: 0.3 * S}}, two, None), ({75: {1: 0.3 * S}}, left_at, np.full(150, 900.0)), ({145: {1: 0.3 * S}}, left_at, None)):
    got = tf.known_play(ball_no, frames_no, [], heard=heard_no, far=(7,))['hits']
    check(not any(h['pid'] is None for h in got), ('a swing, two players, a ball that is seen, or gone for too long', heard_no, got))
# a wrist alone soon after a surer hit is no hit (a hand that shades the eyes); the ball seen on the far side between them makes it one
first26 = flight(60, 250, 700, 70, 700, 420)
lob26 = [(q['f'], q['pid']) for q in tf.near_hits([first26], two, far=(7,), heard={88: {1: 1.3 * S}})]
check(lob26 == [(60, 0)], lob26)
back26 = [(q['f'], q['pid']) for q in tf.near_hits([first26, flight(74, 880, 300, 80, 940, 320)], two, far=(7,), heard={88: {1: 1.3 * S}})]
check(back26 == [(60, 0), (88, 1)], back26)
check([q['f'] for q in tf.near_hits([first26], two, far=(7,), heard={60 + int(30 * tf.NEAR_APART_S): {1: 1.3 * S}})] == [60, 96], 'after 1.2 s the ball had the time')
check([q['f'] for q in tf.near_hits([flight(88, 250, 700, 98, 700, 420)], two, far=(7,), heard={60: {1: 1.3 * S}})] == [60, 88], 'before a surer hit it stays')
# player 1 hits at 40, the ball goes to the far side and starts there beside player 7 at 75: a sound at 66 is of that player, whatever the wrist of player 0 does
out27 = lambda x=1000, y=300: flight(40, 1480, 600, 54, x, y)
from27 = lambda f0=75, x=930, fps=30.0: flight(f0, x, 330, f0 + int(fps) // 2, 500, 900)
def theirs27(fl, q=66, frames=two, near=1.33, **k):
    got = {}
    return [(h['f'], h['pid']) for h in tf.near_hits(fl, frames, far=(7, 8), heard={q: {0: near * S, 1: 0.4 * S, 7: 0.7 * S}}, theirs=got, **k)], got
check(theirs27([out27(), from27()]) == ([(40, 1)], {66: 7}), theirs27([out27(), from27()]))
check([(h['f'], h['pid']) for h in tf.near_hits([out27(), from27()], two, far=(7,), heard={66: {0: 1.33 * S, 1: 0.4 * S}})] == [(40, 1)], 'nobody asks for the sounds of the far side')
stays27 = ([(40, 1), (66, 0)], {})
check(theirs27([out27()]) == stays27 and theirs27([out27(), from27(x=1200)]) == stays27, 'no far hit is seen, or the flight does not start beside a far player')
check(theirs27([out27(), from27(66 + 17)])[1] == {66: 7} and theirs27([out27(), from27(66 + 18)]) == stays27 and tf.CROSS_LEAST_S * 30.0 == 18.0, 'from CROSS_LEAST_S on that player can have hit the ball over there')
check(theirs27([out27(), from27(66)])[1] == {66: 7} and theirs27([out27(), from27(65)]) == stays27, 'at the sound itself, and before it: then the ball may be on its way back')
check(theirs27([out27(), from27(58), from27(75)]) == stays27, 'the far side hit it before the sound too: the ball had the time')
check(theirs27([from27(10), out27(), from27()])[1] == {66: 7}, 'a far hit before the surer hit says nothing')
check(theirs27([out27(300 + tf.SWING_BALL + 1), from27()])[1] == {66: 7} and theirs27([out27(300 + tf.SWING_BALL), from27()]) == stays27, 'a high ball over the player whose wrist it is: a smash, and the far side has it soon after')
right27 = still(150, p0=RIGHT, p1=LEFT, p7=FAR7)
check([theirs27([flight(40, 320, 600, 54, x, 300), flight(75, 930, 330, 90, 1300, 900)], frames=right27)[1] for x in (1500 - tf.SWING_BALL - 1, 1500 - tf.SWING_BALL)] == [{66: 7}, {}], 'the same at the other side')
check(theirs27([out27(), flight(47, 1100, 330, 54, 500, 300), from27()]) == stays27 and theirs27([out27(), flight(47, 1100, 330, 54, 700, 300), from27()])[1] == {66: 7}, 'two flights have a place for the last moment: both are far from that player')
check(theirs27([flight(25, 1000, 450, 40, 1480, 600), flight(50, 1000, 300, 52, 1010, 290), from27()]) == stays27, 'three points are no flight: the ball was not seen after the hit')
check(theirs27([out27(), from27()], last=74) == stays27, 'a far hit after the end of the point says nothing')
check(theirs27([out27(), from27(), flight(66, 250, 700, 72, 420, 640)]) == ([(40, 1), (66, 0)], {}), 'the ball itself shows the near hit')
check(theirs27([flight(80, 1480, 600, 108, 1000, 300), flight(150, 930, 330, 180, 500, 900)], t0=10.0, bt0=10.0, fps=30.0, bfps=60.0) == ([(40, 1)], {66: 7}), 'another rate of the ball file')
half27 = still(300, p0=LEFT, p1=RIGHT, p7=FAR7)
check([theirs27([flight(80, 1480, 600, 108, 1000, 300), from27(132 + k)], q=132, frames=half27, fps=60.0, bfps=60.0)[1] for k in (35, 36)] == [{132: 7}, {}], 'another rate of the film')
k27 = tf.known_play(None, two, [out27(), from27()], heard={66: {0: 1.33 * S, 1: 0.4 * S, 7: 0.7 * S}}, far=(7,))
check(k27['theirs'] == {66: 7} and not any(h['pid'] == 0 and h['f'] == 66 for h in k27['hits']) and tf.known_play(None, two, [out27()], heard={}, far=(7,))['theirs'] == {}, k27['hits'])
# a ball that was never seen over there: the old rule drops the wrist, and gives the sound to nobody
check(theirs27([flight(40, 1480, 600, 44, 1420, 560), from27()]) == ([(40, 1)], {}), 'only on the near side')
# two surer hits: only the last one before the sound says where the ball went after it, whether the ball or a wrist shows that one
check(theirs27([out27(), flight(50, 1300, 430, 55, 1480, 600), from27()]) == ([(40, 1), (55, 1)], {}), 'the ball is not seen after the second one')
got27 = {}
two27 = tf.near_hits([flight(40, 1480, 600, 48, 1000, 300), from27()], two, far=(7,), heard={55: {1: 1.8 * S, 0: 0.2 * S}, 66: {0: 1.4 * S, 1: 0.2 * S}}, theirs=got27)
check([(h['f'], h['pid']) for h in two27] == [(40, 1), (55, 1)] and got27 == {}, (two27, got27))
# the far player hits in the picture of the surer hit: that is before it. The ball is seen near player 0 in the picture of the sound: that is the last sighting
check(theirs27([out27(), flight(40, 930, 330, 45, 900, 380), from27()])[1] == {66: 7}, 'a far hit in the same picture as the surer hit')
check(theirs27([out27(), flight(62, 700, 600, 66, 560, 700), from27()]) == stays27, 'seen at the sound itself')
# only the start of a flight that comes back is a far hit here: no bounce at the far glass, no ball that is seen again on its way there, or level
turn27 = {'pts': [[70 + i, 700.0 + 27.5 * i, 420.0 - 22.5 * i] for i in range(9)] + [[78 + i, 920.0 - 20.0 * i, 240.0 + 10.0 * i] for i in range(1, 11)], 'body': 0.0}
check([q for q, _ in tf.far_hits([turn27], two, far=(7,))] == [78] and theirs27([out27(), turn27]) == stays27, 'a bounce beside the far player')
down27 = {'pts': [[68 + i, 1200.0 - 34.0 * i, 250.0 + 10.0 * i] for i in range(9)] + [[76 + i, 928.0 + 25.0 * i, 330.0 - 8.0 * i] for i in range(1, 10)], 'body': 0.0}
check([q for q, _ in tf.far_hits([down27], two, far=(7,))] == [76] and theirs27([out27(), down27]) == stays27, 'nor one in a flight that comes down first and starts somewhere else')
rise27 = lambda ys, f0=75: {'pts': [[f0 + i, 920.0, 330.0 + y] for i, y in enumerate(ys)], 'body': 0.0}
check(all(tf.far_hits([fl], two, far=(7,)) == [(75, 7)] and theirs27([out27(), fl]) == stays27 for fl in (flight(75, 920, 340, 85, 1080, 210), rise27([0.0] * 9), rise27([0.0, 4.0, 2.0, -3.0, 9.0, 30.0, 60.0]))), 'it goes up, stays level, or goes up first')
check(theirs27([out27(), rise27([0.0, -4.0, -2.0, 3.0, 9.0, 30.0, 60.0])])[1] == {66: 7}, 'three pictures say where it goes')
fast27 = lambda y: theirs27([flight(80, 1480, 600, 108, 1000, 300), rise27([0.0, 1.0, 2.0, -y, 0.0, 0.0, y, 20.0, 40.0, 60.0], 150)], t0=10.0, bt0=10.0, fps=30.0, bfps=60.0)[1]
check([fast27(3.0), fast27(-3.0)] == [{66: 7}, {}], 'six of them at twice the rate')
check(tf.far_hits([from27()], two, far=(7,), back=True) == [(75, 7)] and tf.far_hits([turn27], two, far=(7,), back=True) == [], 'the switch itself')
# a clear swing keeps its hit
check(theirs27([out27(), from27()], near=1.49)[1] == {66: 7} and theirs27([out27(), from27()], near=tf.SWING_CLEAR) == stays27, 'from SWING_CLEAR on')
# a sound of the far side is no time for a near hit that is worked out
c27 = [flight(36, 1480, 600, 40, 1300, 300), flight(46, 1250, 310, 56, 1080, 820), flight(78, 920, 280, 93, 1480, 600)]
k27 = tf.known_play(None, two, c27, heard={66: {0: 1.4 * S, 1: 0.3 * S}}, far=(7,), last=149, serve=0)
check(k27['theirs'] == {66: 7} and all(h['f'] != 66 for h in k27['hits']), (k27['hits'], k27['theirs']))
# the way through the depth of the court: it starts and ends at its places, and most columns are crossed near the camera
check(tf._on_the_way(0.0, 900.0, 100.0, 5.0) == 900.0 and abs(tf._on_the_way(1.0, 900.0, 100.0, 5.0) - 100.0) < 1e-9, 'the two ends')
check(abs(tf._on_the_way(0.5, 900.0, 100.0, 5.0) - (900.0 - 800.0 / 6.0)) < 1e-9 and abs(tf._on_the_way(0.5, 900.0, 100.0, 1.0) - 500.0) < 1e-9, 'half the time is a sixth of the columns at five times the distance')
xs26 = [(t, float(tf._on_the_way(t / 1.1, 900.0, -200.0, 5.0))) for t in (0.0, 0.1, 0.2, 0.3, 0.4)]
check(abs(tf._heading(xs26, 1.1, 5.0)[0] + 200.0) < 1e-6 and tf._heading(xs26, 1.1, 5.0)[1:] == (900.0, 0.0), tf._heading(xs26, 1.1, 5.0))
# the same facts at another rate and with another start of the ball file
r26 = tf.known_play(None, [m for m in only_r for _ in (0, 1)], [to_far, to_left, rider], heard={}, far=(7,), t0=10.0, bt0=10.0, fps=60.0, bfps=30.0, last=350, serve=30)
check([(h['f'], h['pid']) for h in r26['hits']] == [(40, 1), (154, None)], r26['hits'])
check((tf.RIDE_BODY, tf.RIDE_SPEED, tf.SWING_LOW, tf.SWING_ALONE, tf.FAR_SWING, tf.NEAR_APART_S, tf.CROSS_S, tf.CROSS_LEAST_S, tf.CROSS_MOST_S, tf.ROAD_GAP_S, tf.SERVE_LATE_S, tf.AWAY_S, tf.EDGE_ROOM, tf.W_ROAD, tf.W_UNSEEN)
      == (0.95, 2.1, 0.027, 4.0, 1.5, 1.2, 1.1, 0.6, 2.0, 2.5, 0.9, 3.0, 160.0, 5.0, 10.0), 'the numbers of the way of the ball: measured on the same 15 clips')

# the plan uses the worked-out way, the ball's place is given once, and the window waits for a player outside long before the hit
road26 = np.full(180, np.nan); road26[80:110] = 1820.0
q26 = [tf.play_window(None, still(180, p7=FAR7), [], far=(7,), road=r) for r in (road26, None)]
check(q26[0][0][95] + q26[0][1][95] > 1815.0 and q26[1][0][95] + q26[1][1][95] < 1500.0, 'the worked-out way moves the window')
z26 = tf.known_play(b26, only_r, [to_far, to_left], heard={}, far=(7,), last=175, serve=15)
check(not (np.isfinite(z26['ball']) & np.isfinite(z26['road'])).any() and np.isfinite(z26['ball'][44:57]).all() and np.isfinite(z26['road'][60:69]).all(), 'seen, or worked out: never both')
# both sides of the line. At a hit outside the film the window stands at that side, however far outside it is. A hit at a place in the film where nobody is tracked is in the window
at26 = lambda way, side=0.0: {'f': 140, 'pid': None, 'lo': side, 'hi': side + tf.EDGE_ROOM, 'ball': None, 'w': tf.W_UNSEEN, 'road': True, 'way': way}
for frames26 in (only_r, [{7: list(FAR7)}] * 180):
    side26 = [tf.play_window(None, frames26, [h], far=(7,)) for h in (at26(0.0), at26(-300.0), at26(1920.0, 1760.0), at26(2500.0, 1760.0))]
    check(all(np.array_equal(np.array(side26[a]), np.array(side26[a + 1])) for a in (0, 2)) and all(shows26(side26[0], q, 0.0, 160.0) and shows26(side26[2], q, 1760.0, 1920.0) for q in range(131, 150)), 'outside the film: the window is at that side')
    in26 = tf.play_window(None, frames26, [at26(12.0)], far=(7,))
    check(max(in26[0][138:145]) < 30.0, ('in the film: the window is there at the hit', in26[0][138:145]))
check([tf.beside_film(h) for h in (at26(0.0), at26(-0.1), at26(0.1), at26(1919.9), at26(1920.0), {**at26(-300.0), 'pid': 0}, {**at26(2500.0), 'past': True})] == [True, True, False, False, True, False, False], 'the line: the sides of the film')
three26 = [{**m, 3: [900.0, 500.0, 1050.0, 1000.0]} for m in left_at]
check(not any(h['pid'] is None for h in tf.known_play(None, three26, [], heard={75: {1: 0.3 * S}}, far=(7,))['hits']), 'two near players are in the picture: nobody is missing')

# a player who comes in at the side is measured late: a slow wrist counts when nobody else moves at all, near or far
slow26 = lambda **v: [(h['f'], h['pid']) for h in tf.near_hits([], two, far=(7,), heard={75: {int(k[1:]): x * S for k, x in v.items()}})]
check(slow26(p0=0.8, p1=0.15, p7=0.1) == [(75, 0)] and slow26(p0=0.8, p1=0.15, p7=0.3) == [] and slow26(p0=0.8, p1=0.25) == [] and slow26(p0=0.5, p1=0.05) == [], 'four times as fast as every other wrist, and not too slow')
# hardly a swing, and soon the other player hits for sure: the ball is over there. A clear swing, the same player, or the ball on the far side between: it stays
before26 = lambda first, pid=0, fl=(): [(h['f'], h['pid']) for h in tf.near_hits(list(fl), two, far=(7,), heard={60: {pid: first * S, 1 - pid: 0.4 * S}, 80: {1: 1.8 * S, 0: 0.2 * S}})]
check(before26(1.02) == [(80, 1)] and before26(1.3) == [(60, 0), (80, 1)] and before26(1.02, pid=1) == [(60, 1), (80, 1)] and before26(1.02, fl=[flight(68, 900, 300, 74, 950, 320)]) == [(60, 0), (80, 1)], (before26(1.02), before26(1.3)))
# up to the serve the server has room, after it the ball has: a far server at the middle, the ball goes to the right side at once
sv26 = np.full(150, np.nan); sv26[45:75] = np.linspace(960.0, 1880.0, 30)
ws26, ps26, _ = wishes_of(tf.play_window, sv26, still(150, p7=FAR7), [], far=(7,), serve_frame=40, server={'id': 7, 'x': 925.0})
check(sorted(ws26[round(tf.W_ROOM * tf.W_SERVE, 6)]) == list(range(0, 41)) and sorted(ws26[tf.W_SERVE]) == list(range(0, 56)), 'room up to the serve, the server up to 0.5 s after it')

# a far wrist is measured on few pixels: a little over the limit it does not take the hit away from the player outside, a clear swing does
far26 = lambda v: [h['pid'] for h in tf.known_play(None, left_at, [], heard={75: {1: 0.3 * S, 7: v * S}}, far=(7,))['hits']]
check(far26(1.3) == [None] and far26(1.6) == [], (far26(1.3), far26(1.6)))


# a player who ran to a side is wished for, but not in the last 1.5 s before a hit of ANOTHER player
runs26 = [sorted(wishes_of(tf.play_window, None, rn, h, far=(7,))[0].get(round(tf.W_RUN, 6), {})) for h in ([hit(148, 1, RIGHT)], [hit(105, 1, RIGHT)], [hit(105, 0, LEFT)])]
check([(r[0], r[-1]) if r else None for r in runs26] == [(58, 94), (58, 59), (58, 94)], runs26)
# ... but a hit of another player that is still far off (over 1.5 s) leaves the runner time to play the ball first: film 1, clip 1, +8.4 s
off26 = lambda f: sorted(wishes_of(tf.play_window, None, rn, [hit(f, 1, RIGHT)], far=(7,))[0].get(round(tf.W_RUN, 6), {}))
check(off26(110) == list(range(58, 65)) and off26(103) == [] and tf.RUN_BEFORE_S == 1.5, (off26(110), off26(103)))

# 27. What the review of the ball after the serve found: real balls that were taken for a pattern, hits that a glimpse of the ball
#     made or took away, a far hit that was given to a near player who only runs, and numbers of one camera.
P7 = [900.0, 200.0, 940.0, 300.0]
rides27 = lambda pts, frames, **k: bool(tf.split_riders([{'pts': pts, 'body': 1.0}], frames, far=(7,), **k)[1])
# a volley comes and goes back: the way counts, not the two ends
volley27 = [[20 + k, 410.0 + 38.0 * k, 600.0] for k in range(7)] + [[27 + k, 638.0 - 36.0 * (k + 1), 600.0] for k in range(6)]
check(not rides27(volley27, [{1: [400.0, 400.0, 650.0, 900.0], 7: P7}] * 100), 'out and back on one body is a ball')
# a player who runs elsewhere at the speed of the ball says nothing about it (seen on a real clip: the ball that came to the hitter was dropped)
over27 = [{0: [100.0 + 40.0 * q, 400.0, 300.0 + 40.0 * q, 900.0], 1: [1200.0, 400.0, 1750.0, 900.0], 7: P7} for q in range(40)]
check(not rides27([[10 + k, 1220.0 + 40.0 * k, 600.0] for k in range(12)], over27), 'only a player whose box the points lie on')
beside27 = [{0: [200.0 + 20.0 * q, 400.0, 450.0 + 20.0 * q, 900.0], 7: P7} for q in range(60)]
check(not rides27([[10 + k, 220.0 + 50.0 * k, 600.0] for k in range(8)], beside27), 'a ball that overtakes a runner')
# the box of a player who walks out of the picture stays at its side: it says nothing, the own speed of the pattern does
out27 = [{3: [1812.0, 646.0, 1920.0, 971.0], 7: P7} | ({1: [600.0, 300.0, 850.0, 900.0]} if q < 5 or q > 30 else {}) for q in range(60)]
check(rides27([[10 + k, 1750.0 + 22.0 * k, 830.0 + 20.0 * k] for k in range(6)], out27), 'a racket at the side')
check(rides27([[10 + k, 1800.0 + 15.0 * k, 700.0 + 25.0 * k] for k in range(7)], out27), 'also when all of it lies on that box')
check(not rides27([[10 + k, 1750.0 + 22.0 * k, 830.0 + 40.0 * k] for k in range(6)], out27), 'but a fast one is a ball')
# ... and it is measured in heights of a player who is seen whole, however many small boxes there are
small27 = [{1: [600.0, 300.0, 850.0, 900.0]} if q % 4 == 0 else {2: [1300.0, 500.0, 1400.0, 700.0]} for q in range(60)]
check(rides27([[10 + k, 200.0 + 30.0 * k, 600.0] for k in range(8)], small27), 'the median of all boxes is no player')

# a glimpse of the ball (0.13 s), a ball that comes back from the side glass, one that dies at the net: no hit is made from them
court27 = [{0: [300.0, 500.0, 500.0, 1000.0], 1: [1400.0, 500.0, 1600.0, 1000.0], 7: P7}] * 180
line27 = lambda n_p, x, dx, y, dy: {'pts': [[30 + k, x + dx * k, y + dy * k] for k in range(n_p)], 'body': 0.0}
glimpse27 = line27(5, 900.0, -10.0, 280.0, 15.0)
for fl27, why27 in ((glimpse27, 'a glimpse'), (line27(10, 900.0, -30.0, 260.0, 12.0), 'the side glass'), (line27(7, 900.0, 0.0, 270.0, 15.0), 'the net')):
    check(tf.ball_road([fl27], court27, [], far=(7,))[1] == [], why27)
heard27 = [{'f': 60, 'pid': 1, 'lo': 1400.0, 'hi': 1600.0, 'ball': None, 'w': 15.0}]
check(tf.ball_road([glimpse27], court27, heard27, far=(7,))[1] == heard27, 'a hit that is heard is stronger than a glimpse')
long27 = tf.ball_road([line27(12, 900.0, -10.0, 280.0, 15.0)], court27, heard27, far=(7,))[1]
check([(h['pid'], h.get('road')) for h in long27] == [(0, True)] or [(h['pid'], h.get('road')) for h in long27] == [(None, True)], ('0.37 s of the same way is enough', long27))
check(0.30 < tf.ROAD_SEEN_S < 0.366, 'between the side glass and the shortest real one')

# a near player who only runs moves the wrist a little: the far wrist that is faster has the hit
far27 = lambda near, far_v: [h['pid'] for h in tf.near_hits([], two, far=(7,), heard={75: {0: near * S, 1: 0.3 * S, 7: far_v * S}})]
check(far27(1.02, 1.36) == [] and far27(1.22, 1.58) == [] and far27(1.13, 4.9) == [] and far27(1.11, 1.29) == [], 'the five far hits of the real clips')
check(far27(1.49, 1.04) == [0] and far27(1.33, 1.2) == [0] and far27(1.09, 0.51) == [0] and far27(1.1, 1.15) == [0], 'the near hits that people saw')
check(far27(1.8, 2.42) == [0], 'a clear swing of a near player stays, whatever the far side does')

# the three parts of the worked-out way that no test asked for
feet27 = [{1: list(RIGHT), 7: list(FAR7)}] * 180
road27, hits27 = tf.ball_road([to_left], feet27, [], far=(7,), last=175)
check(abs(road27[56] - 640.0) < 1e-6 and abs(road27[57] - 640.0) < 60.0 and [h['f'] for h in hits27] == [77], ('it starts where the ball was seen last', road27[55:59]))
one27, two27 = flight(40, 900, 300, 48, 800, 378), flight(53, 770, 440, 60, 700, 520)
road27, hits27 = tf.ball_road([one27, two27], feet27, [], far=(7,), last=175)
check([(h['f'], h['pid']) for h in hits27] == [(73, None)] and np.isfinite(road27[61:74]).all() and np.isnan(road27[41:60]).all(), ('two sightings of one ball: the time runs from the first', hits27))
hit27 = {'f': 60, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': 1600.0, 'w': tf.W_HIT}
road27, _ = tf.ball_road([flight(90, 900, 300, 100, 880, 280)], feet27, [hit27], far=(7,), last=175)
want27 = tf._on_the_way(0.5, 900.0, 1600.0, 500.0 / 130.0)
check(abs(road27[75] - want27) < 1e-6 and abs(want27 - 1250.0) > 150.0, ('back to the far side most columns go by near the camera', road27[75], want27))

# a hit that is dropped takes no later hit with it, and the place of the far feet is worked out once
drop27 = [(h['f'], h['pid']) for h in tf.near_hits([first26], two, far=(7,), heard={88: {1: 1.4 * S}, 110: {0: 1.2 * S}})]
check(drop27 == [(60, 0), (110, 0)], drop27)
count27, median27 = [], np.median
try:
    np.median = lambda *a, **k: (count27.append(1), median27(*a, **k))[1]
    for fls27 in ([first26], [flight(60 + k, 250, 700, 70 + k, 700, 420) for k in range(6)]):
        count27.append('|'); tf.near_hits(fls27, two, far=(7,))
finally:
    np.median = median27
calls27 = ''.join(map(str, count27)).split('|')[1:]
check(calls27[0] == calls27[1], ('not once more for each point of the ball', [len(c) for c in calls27]))

# no number of one camera: in a picture twice as wide everything is twice as wide, and a track with twice the pictures says the same
wide27 = types.ModuleType('tallfollow_wide'); wide27.__file__ = tf.__file__
exec(compile(open(tf.__file__, encoding='utf-8').read().replace('W, VIEW = 1920, 1440', 'W, VIEW = 3840, 2880', 1), 'tallfollow_wide', 'exec'), wide27.__dict__)
check(wide27.W == 3840 and all(getattr(wide27, k) == 2.0 * getattr(tf, k) for k in ('EDGE_ROOM', 'RIDE_NEAR', 'ROAD_NEXT', 'SIDE_CUT')), 'shares of the width')
check(tf.EDGE_ROOM == 160.0 and tf.RIDE_NEAR == 30.0 and tf.SIDE_CUT == 20.0 and tf.ROAD_NEXT == 250.0, 'the same columns as before in a picture 1920 wide')
big27 = lambda fl: {**fl, 'pts': [[f, 2.0 * x, 2.0 * y] for f, x, y in fl['pts']]}
ball27 = np.full(180, np.nan); ball27[100:110] = 1890.0; ball27[120:130] = 1905.0; ball27[86:101] = [p[1] for p in rider['pts']]
k27 = tf.known_play(ball27, only_r, [to_far, one27, two27, rider], heard={}, far=(7,), last=175, serve=15)
w27 = wide27.known_play(2.0 * ball27, [{k: [2.0 * v for v in b] for k, b in m.items()} for m in only_r], [big27(q) for q in (to_far, one27, two27, rider)], heard={}, far=(7,), last=175, serve=15)
check([(h['f'], h['pid'], 2.0 * h['lo'], 2.0 * h['hi']) for h in k27['hits']] == [(h['f'], h['pid'], h['lo'], h['hi']) for h in w27['hits']] and any(h['pid'] is None for h in k27['hits']), (k27['hits'], w27['hits']))
check(all(np.allclose(2.0 * np.nan_to_num(k27[q], nan=-1.0), np.nan_to_num(w27[q], nan=-2.0)) for q in ('ball', 'road')) and np.isfinite(k27['ball'][102:109]).all() and np.isnan(k27['ball'][121:129]).all(), 'the ball too')


def swing27(rate, spd=900.0):
    """A track of `rate` pictures a second: a player 500 high whose wrist goes 900 columns a second."""
    f = list(range(int(2 * rate)))
    return {'fps': rate, 't0': 0.0, 'players': {'1': {'f': f, 'box': [[100.0, 400.0, 300.0, 900.0]] * len(f), 'kp': [[[200.0 + spd * q / rate, 600.0, 0.9]] * 17 for q in f]}}}


w30, w60, w25 = (tf.wrist_speeds_at_hits(swing27(r), [30], 0.0)[30][1] for r in (tf.REF_FPS, 2.0 * tf.REF_FPS, 25.0))
check(w30 == round(900.0 / tf.REF_FPS / 500.0, 3) and w60 == w30 and w25 == w30, ('one swing, one number, at each rate of the track', w30, w60, w25))


def late27(rate, at, hold=0.14, spd=1000.0, jump=0.0):
    """... whose wrist goes for `hold` seconds only, in the middle of them `at` seconds after the hit (at 1 s); or jumps once, by `jump` columns."""
    f = list(range(int(3 * rate)))
    x = [200.0 + spd * min(max(q / rate - (1.0 + at - hold / 2.0), 0.0), hold) + (jump if q / rate > 1.0 + at else 0.0) for q in f]
    return {'fps': rate, 't0': 0.0, 'players': {'1': {'f': f, 'box': [[100.0, 400.0, 300.0, 900.0]] * len(f), 'kp': [[[v, 600.0, 0.9]] * 17 for v in x]}}}


def at27(tr):
    return tf.wrist_speeds_at_hits(tr, [30], 0.0, fps=30.0)[30][1]


# the time round a hit is a time, at each rate of the track: a swing 0.18 s before or after the hit is found, one 0.4 s away is another one
RATES27 = (25.0, tf.REF_FPS, 30.0, 50.0, 60.0, 120.0)
for off27 in (-0.18, 0.0, 0.18):
    got27 = [at27(late27(r, off27)) for r in RATES27]
    check(min(got27) > S and max(got27) - min(got27) <= 0.003, ('one swing, one number, wherever it is round the hit', off27, got27))
check([at27(late27(r, off27)) for r in RATES27 for off27 in (-0.4, 0.4)] == [0.0] * 12, 'too far from the hit')
# ... and so is the time that the wrist must be fast: one jump of the pose is no swing, and nor is 0.03 s
check([at27(late27(r, 0.1, spd=0.0, jump=90.0)) for r in RATES27] == [0.0] * 6, 'a pose that jumps')
check(all(at27(late27(r, 0.1, hold=1.0 / 30.0, spd=2700.0)) < 0.7 * 2700.0 / tf.REF_FPS / 500.0 for r in (60.0, 120.0)), 'fast for one picture of 1/30 s only')
odd27 = late27(60.0, 0.18)
for k27 in ('f', 'box', 'kp'):
    odd27['players']['1'][k27] = odd27['players']['1'][k27][1::2]
check(at27(odd27) > S, 'a track with each second picture of 60')

# a pattern beside the body (a racket in the hand) goes with the player: 10% of the box outside it still says whose it is, 20% does not
beside27 = lambda out: rides27([[10 + k, 300.0 + 40.0 * (10 + k) + out * 200.0, 600.0 + 2.0 * (k % 2)] for k in range(10)], over27)
check(beside27(0.10) and not beside27(0.20), 'a racket just outside the box of a player who runs')
below27 = lambda out: rides27([[10 + k, 200.0 + 40.0 * (10 + k), 900.0 + out * 500.0] for k in range(10)], over27)
check(below27(0.10) and not below27(0.20), 'and a shoe just below it')

# 28. What two fresh reels showed: a ball that comes near at the height of the net, a thing that lies still and was taken for a ball,
#     a near player who was taken for the server though the ball came from the far side, and a partner who was cut in half for nothing.
# a ball at the height of the net is never low in the picture; that it comes near shows in its way sideways, which gets faster and faster
net28 = lambda g: {'pts': [[60 + k, 1000.0 - 100.0 * (k / 10.0) - g * (k / 10.0) ** 3, 290.0 + 3.0 * k] for k in range(16)], 'body': 0.0}
road28 = lambda fl, **k: [(h['pid'], h['lo']) for h in tf.ball_road([fl], only_r, [], far=(7,), last=175, **k)[1]]
check(road28(net28(60.0)) == [(None, 0.0)], ('it is played at the left side, by the player who is not seen', road28(net28(60.0))))
check(road28(net28(0.0)) == [] and road28({'pts': [[f, 1000.0 - 40.0 * (f - 60), 290.0 + 3.0 * (f - 60)] for f in range(60, 76)], 'body': 0.0}) == [], 'at one speed, slow or fast, it can stay at the far side')
check(road28({'pts': [[60 + k, 1000.0 - 2.0 * k, 250.0 + 0.45 * k * k] for k in range(16)], 'body': 0.0}) == [], 'each ball falls faster and faster: that says nothing')
grows28 = lambda xs, high=130.0, dt=1.0 / 30.0: tf._grows([(k * dt, x, 300.0) for k, x in enumerate(xs)], high)
grow28 = [1000.0 - 100.0 * (k / 10.0) - 60.0 * (k / 10.0) ** 3 for k in range(16)]
check(grows28(grow28) and not grows28(grow28[::-1]) and not grows28(grow28, high=3 * 130.0) and grows28([3.0 * x for x in grow28], high=3 * 130.0), 'faster, not slower, and in heights of a far player')
check(grows28([x for a, b in zip(grow28, grow28[1:] + grow28[-1:]) for x in (a, (a + b) / 2.0)][:-1], dt=1.0 / 60.0), 'the same at twice the rate')
# a high ball goes up in the picture while it comes near: it counts too, but only a sound can say when it is played
up28 = {**net28(60.0), 'pts': [[f, x, 300.0 - 2.0 * (f - 60)] for f, x, _ in net28(60.0)['pts']]}
lob28 = lambda **k: [(h['f'], h['pid'], h['lo']) for h in tf.ball_road([up28], only_r, [], far=(7,), last=175, **k)[1]]
check(lob28(sounds=(98,)) == [(98, None, 0.0)] and lob28() == [] and lob28(sounds=(140,)) == [], (lob28(sounds=(98,)), lob28(), lob28(sounds=(140,))))
wrong28 = {'f': 98, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': tf.W_UNSEEN}
check(tf.ball_road([up28], only_r, [wrong28], far=(7,), last=175)[1] == [wrong28], 'with no sound it takes no hit away')
again28 = {'pts': [[78 + k, 540.0 - 25.0 * k, 420.0 + 20.0 * k] for k in range(6)], 'body': 0.0}
check([h['pid'] for h in tf.ball_road([up28, again28], only_r, [], far=(7,), last=175)[1]] == [None], 'seen again on its way down: then the time is known well enough')
fast28 = [1000.0 - 10.0 * k - 0.6 * k ** 3 for k in range(12)]
check(grows28(fast28) and not grows28(fast28[:9]), 'a glimpse (0.27 s) says nothing, however fast')
check((tf.ROAD_GROWS, tf.ROAD_FAST, tf.STILL_SPEED, tf.W_BOTH, tf.ROOM_BOTH) == (2.0, 4.0, 0.62, 0.15, 50.0), 'the numbers: measured on 50 clips of two films')

# a thing that lies on the court beside a player, seen for 1.7 s, is no ball: no hit, no place of the ball
lies28 = {'pts': [[40 + k, 1480.0 + 1.4 * k, 900.0 + (k % 2)] for k in range(51)], 'body': 0.0}
seen28 = np.full(180, np.nan); seen28[40:91] = [p[1] for p in lies28['pts']]
k28 = tf.known_play(seen28, only_r, [lies28], heard={}, far=(7,), last=175, serve=15)
check(k28['hits'] == [] and k28['flights'] == [] and np.isnan(k28['ball'][42:89]).all(), ('still is no ball', k28['hits']))
moves28 = {'pts': [[40 + k, 1480.0 + 1.4 * k, 900.0 - 4.0 * k] for k in range(51)], 'body': 0.0}
check(len(tf.known_play(None, only_r, [moves28], heard={}, far=(7,), last=175, serve=15)['flights']) == 1, 'a slow ball is one')
check(len(tf.known_play(None, only_r, [{**lies28, 'pts': lies28['pts'][:8]}], heard={}, far=(7,), last=175, serve=15)['flights']) == 1, 'a short sighting says nothing')
check(len(tf.known_play(None, still(180, p1=RIGHT), [lies28], heard={}, last=175, serve=15)['flights']) == 1, 'with no far player there is no measure: it stays')

# the server: the fastest wrist is of a near player who gets ready, but the first ball round the serve comes from the far side
who28 = [{'id': 1, 'x': 1600.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.104, 'box': list(RIGHT)}, {'id': 7, 'x': 925.0, 'y': 380.0, 'far': True, 'wrist_spd': 0.083, 'box': list(FAR7)}]


def server28(fls, serve=40):
    """The boxes that the plan wants in the window as the server's."""
    ws, _, _ = wishes_of(tf.plan_play, None, still(180, p1=RIGHT, p7=FAR7), fls, fls, far=(7,), serve_frame=serve, dead_frame=170, players=who28, note={})
    return {v for f, q in ws[tf.W_SERVE].items() if f <= serve for v in q}


near28, far28 = (RIGHT[0], RIGHT[2]), (FAR7[0], FAR7[2])
from_far28, from_near28 = flight(18, 930, 290, 47, 500, 510), flight(38, 1600, 520, 50, 950, 300)
check(server28([from_far28]) == {far28}, ('the ball comes from the far side: the far player serves', server28([from_far28])))
check(server28([from_near28]) == {near28} and server28([]) == {near28}, 'from the near side, or no ball: the wrist says who')
check(server28([flight(38, 1600, 520, 50, 1200, 900)]) == {near28}, 'a ball that begins low is not of the far side')
check(server28([flight(60, 930, 290, 80, 500, 510)]) == {near28}, 'a ball seen first 0.7 s after the serve is the return')
check(server28([from_near28, flight(48, 930, 290, 70, 500, 510)]) == {near28}, 'the return after a near serve')
check(server28([flight(2, 930, 290, 11, 700, 510)]) == {near28}, 'a ball that is passed over long before the serve')
check(server28([flight(20, 900, 300, 40, 1000, 260)]) == {near28}, 'a ball that stays at the far side')

# both near players are wished for, whole, when both fit in the widest window: the room at the sides gets smaller first
both28 = lambda a, b, **k: wishes_of(tf.play_window, None, still(90, p0=a, p1=b, p7=FAR7), [], far=(7,), **k)[0].get(tf.W_BOTH, {}).get(45)
check(both28((400.0, 500.0, 600.0, 1000.0), (1200.0, 500.0, 1400.0, 1000.0)) == [(350.0, 1450.0)], both28((400.0, 500.0, 600.0, 1000.0), (1200.0, 500.0, 1400.0, 1000.0)))
check(both28((400.0, 500.0, 600.0, 1000.0), (1380.0, 500.0, 1580.0, 1000.0)) == [(390.0, 1590.0)], 'as much room as there is')
check(both28((400.0, 500.0, 600.0, 1000.0), (1410.0, 500.0, 1610.0, 1000.0)) is None, 'too far apart: the one who hits has the window')
check(both28((10.0, 500.0, 200.0, 1000.0), (900.0, 500.0, 1100.0, 1000.0)) == [(0.0, 1150.0)], 'not over the side of the picture')
alone28 = wishes_of(tf.play_window, None, still(90, p1=RIGHT, p7=FAR7), [], far=(7,))[0]
check(tf.W_BOTH not in alone28, 'one near player: nothing to hold together')
apart28 = still(150, p0=(420.0, 500.0, 620.0, 1000.0), p1=(1300.0, 500.0, 1500.0, 1000.0), p7=FAR7)
vx28, vw28 = tf.play_window(None, apart28, [hit(75, 1, (1300.0, 500.0, 1500.0, 1000.0))], far=(7,))
check(vx28[30:120].max() <= 420.5 and (vx28 + vw28)[30:120].min() >= 1499.5, ('both are whole at a hit of one of them', vx28[75], vw28[75]))

# 29. The ball that went off the screen (two fresh reels, eight stretches): what the files knew there and the plan did not use.
# a thing that lies still and whose place shakes by one or two pixels is no ball: the box round it counts, not the steps added up
shakes29 = lambda rate, sec=1.5: {'pts': [[40 + k, 1500.0 + (1.5 if k % 2 else -1.5), 850.0 + (0.5 if k % 3 else 0.0)] for k in range(int(sec * rate))], 'body': 0.0}
check(all(tf._stands_still(shakes29(r), 130.0, r) for r in (25.0, 30.0, 60.0, 120.0)), 'a place that shakes, at each rate')
rolls29 = lambda v: {'pts': [[40 + k, 1500.0 + v * k / 30.0, 850.0] for k in range(45)], 'body': 0.0}
check(tf._stands_still(rolls29(0.55 * 130.0), 130.0, 30.0) and not tf._stands_still(rolls29(0.70 * 130.0), 130.0, 30.0), 'the limit is between the two')
k29 = tf.known_play(None, only_r, [shakes29(30.0)], heard={}, far=(7,), last=175, serve=15)
check(k29['hits'] == [] and k29['flights'] == [], k29['hits'])

# the sound of a far player who swings says nothing about when a ball that still goes up is played near the camera
far_hit29 = lambda **v: [(h['f'], h['pid']) for h in tf.known_play(None, still(180, p0=LEFT, p1=RIGHT, p7=FAR7), [up28], heard={98: {int(k[1:]): x * S for k, x in v.items()}}, far=(7,), last=175, serve=15)['hits']]
check(far_hit29(p7=2.7, p0=0.2, p1=0.2) == [] and far_hit29(p7=0.2, p0=0.2, p1=0.2) == [(98, 0)], (far_hit29(p7=2.7, p0=0.2, p1=0.2), far_hit29(p7=0.2, p0=0.2, p1=0.2)))
check([tf._far_swings({7: a * S, 0: b * S}, {7}) for a, b in ((1.6, 0.2), (1.4, 0.2), (2.0, 1.1), (0.2, 0.2))] == [True, False, False, False], 'a clear far swing and no near one')

# ten metres away a ball makes a small way: on the far court it is measured in heights of a far player, when no near player is over it
high29 = {'pts': [[60 + k, 700.0 + 20.0 * k, 300.0] for k in range(12)], 'body': 1.0}
near29 = still(180, p0=LEFT, p1=RIGHT, p7=FAR7)
free29, ride29 = tf.split_riders([high29], near29, far=(7,))
check(ride29 == [] and free29 == [{**high29, 'away': True}], 'a ball of the far court')
check(tf.split_riders([{**high29, 'pts': [[f, 700.0 + 0.4 * (x - 700.0), y] for f, x, y in high29['pts']]}], near29, far=(7,))[0] == [], 'too slow for that too')
check(tf.split_riders([{**high29, 'pts': [[f, x, 600.0] for f, x, _ in high29['pts']]}], near29, far=(7,))[0] == [], 'the same way on the near court is a pattern')
check(tf.split_riders([high29], [{**m, 0: [650.0, 200.0, 1000.0, 1000.0]} for m in near29], far=(7,))[0] == [], 'a near player is over it')
corner29 = {'pts': [[60 + k, 30.0 + 20.0 * k, 300.0] for k in range(12)], 'body': 1.0}
check(tf.split_riders([corner29], [{**m, 0: [0.0, 200.0, 260.0, 1000.0]} for m in near29], far=(7,))[0] == [], 'also one whose box the side of the picture cuts: a head that comes in')
check(tf.split_riders([high29], still(180, p0=LEFT, p1=RIGHT), far=())[0] == [], 'with no far player there is no other measure')
check(tf.split_riders([high29], [{**m, 7: [660.0 + 20.0 * (q - 60), 250.0, 740.0 + 20.0 * (q - 60), 380.0]} for q, m in enumerate(near29)], far=(7,))[0] == [], 'a far player runs along with it: a pattern on that shirt')
# such a flight says where the ball is, but its end beside a player at the net is no hit of that player
net29 = still(180, p0=(990.0, 250.0, 1090.0, 700.0), p1=RIGHT, p7=(500.0, 250.0, 550.0, 380.0))
check(tf.split_riders([high29], net29, far=(7,))[0][0].get('away') and [h['pid'] for h in tf.near_hits([high29], net29, far=(7,))] == [0], 'the flight ends in reach of the player at the net')
check(tf.known_play(None, net29, [high29], heard={}, far=(7,), last=175, serve=15)['hits'] == [], 'and is no hit')
# a ball that starts high at the far court beside a player at the net and comes down to the near court was hit by the far side; the way back up is a near hit
down29 = flight(60, 930, 300, 75, 700, 600)
check([h['f'] for h in tf.near_hits([down29], net29, far=(7,))] == [] and [h['f'] for h in tf.near_hits([flight(60, 700, 600, 75, 930, 300)], net29, far=(7,))] == [75], 'from the far court down')
check([h['f'] for h in tf.near_hits([flight(60, 930, 300, 75, 600, 330)], net29, far=(7,))] == [60], 'a ball that stays up there can be the volley of the player at the net')
# a wrist that moves at the far hit does not hide it; a near hit that has the ball does
block29 = lambda ball: [(h['f'], h['pid']) for h in tf.ball_road([to_left], only_r, [{'f': 44, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': ball, 'w': 12.0}], far=(7,), last=175)[1]]
check(block29(None) == [(44, 1), (77, None)] and block29(900.0) == [(44, 1)], (block29(None), block29(900.0)))

# a hit at the edge, and the ball of the return in the middle of the court 0.13 s later: that ball does not hide the hit
def edge29(rate, at, xs, base=left_at, heard=None):
    """The hits outside the picture when a sound comes at 2.5 s, and the ball is seen `at` seconds after it, at the places `xs`."""
    k, q = int(round(rate / 30.0)), int(round(2.5 * rate))
    b = np.full(150 * k, np.nan)
    b[q + int(round(at * rate)):][:len(xs)] = xs
    return [(h['pid'], h['lo']) for h in tf.unseen_hits({q: heard or {1: 0.3 * S, 7: 0.1 * S}}, [m for m in base for _ in range(k)], [], b, far={7}, fps=rate)]


back29 = [900.0 + 40.0 * k for k in range(8)]
check(edge29(30.0, 0.13, back29) == [(None, 0.0)] and edge29(60.0, 0.13, back29) == [(None, 0.0)], 'the return, at each rate')
check(all(edge29(r, 0.1, [1300.0 + 40.0 * k for k in range(8)]) == [(None, 0.0)] for r in (30.0, 60.0)) and edge29(60.0, 0.067, [1300.0 + 40.0 * k for k in range(8)]) == [], 'later than `HIT_BALL_S` it says nothing at all, wherever it is')
check(edge29(30.0, -0.1, [900.0] * 4) == [] and edge29(30.0, -0.1, [150.0] * 3) == [(None, 0.0)], 'seen at the hit: elsewhere, or at that side')
check(edge29(30.0, 0.034, [700.0 - 30.0 * k for k in range(6)]) == [] and edge29(30.0, 0.034, [700.0 + 30.0 * k for k in range(6)]) == [(None, 0.0)] and edge29(30.0, 0.034, [1400.0 + 30.0 * k for k in range(6)]) == [],
      'seen just after it: it must go away from that side, in that half')
check(0.034 < tf.HIT_BALL_S < 0.13, 'a time, not a number of pictures')
# a second box on the player who is seen is nobody who left
twice29 = [({3: [1720.0, 480.0, 1900.0, 990.0]} if q < 60 else {}) | {1: [1700.0, 500.0, 1900.0, 1000.0], 7: list(FAR7)} for q in range(150)]
other29 = [({3: [1720.0, 480.0, 1900.0, 990.0]} if q < 60 else {}) | {1: [1300.0, 500.0, 1500.0, 1000.0], 7: list(FAR7)} for q in range(150)]
check(edge29(30.0, 1.0, [900.0], base=twice29) == [] and edge29(30.0, 1.0, [900.0], base=other29) == [(None, 1920.0 - tf.EDGE_ROOM)], 'one person, or two')
check(tf._same_place((0.0, 0.0, 100.0, 100.0), (45.0, 0.0, 145.0, 100.0)) and not tf._same_place((0.0, 0.0, 100.0, 100.0), (55.0, 0.0, 155.0, 100.0)) and not tf._same_place((0.0, 0.0, 9.0, 9.0), (20.0, 20.0, 29.0, 29.0)), 'half of the smaller box')

# faster and faster counts when it goes one way; a ball that turns back between is no ball that comes near
check(not grows28([1000.0 + 10.0 * k - 0.6 * k ** 3 for k in range(16)]), 'first to the right, then faster and faster to the left')

# the job can know which team serves: when that is the team of the near player, no ball says otherwise
team29 = lambda team, of: {v for q in wishes_of(tf.plan_play, None, still(180, p1=RIGHT, p7=FAR7), [from_far28], [from_far28], far=(7,), serve_frame=40, dead_frame=170, players=who28, serving_team=team, team_of=of, note={})[0][tf.W_SERVE].items() if q[0] <= 40 for v in q[1]}
check(team29(1, {1: 1, 7: 0}) == {near28} and team29(0, {1: 1, 7: 0}) == {far28} and team29(None, {1: 1, 7: 0}) == {far28} and team29(1, None) == {far28}, 'the name first, then the ball')

# a sound while the ball is well inside the picture and nobody stands there is its bounce: the hit comes later, where the ball leaves
bounce29 = lambda frames, *qs: [(h['f'], h['pid']) for h in tf.ball_road([flight(44, 900, 300, 56, 760, 430)], frames, [], sounds=qs, far=(7,), last=175)[1]]
check(bounce29(only_r, 63) == [(77, None)] and bounce29(only_r, 63, 71) == [(71, None)], (bounce29(only_r, 63), bounce29(only_r, 63, 71)))
there29 = still(180, p0=(400.0, 500.0, 600.0, 1000.0), p1=RIGHT, p7=FAR7)
check(bounce29(there29, 63) == [(63, 0)], ('a player stands there: a hit', bounce29(there29, 63)))
# a clear swing at the other side stays when the ball only goes away from it, and not when the ball was seen over here already
swing29 = {'f': 75, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': tf.W_HIT}
keeps29 = lambda fl: swing29 in tf.ball_road([fl], only_r, [swing29], far=(7,), last=175)[1]
check(not keeps29(to_left) and keeps29(flight(44, 1300, 300, 56, 1000, 430)), 'the place where it was seen, not only where it goes')
# a short sighting that comes down deep into the near court is sure enough (0.17 s, two far heights under the far feet)
deep29 = lambda low: [h['pid'] for h in tf.ball_road([flight(50, 800, 320, 55, 500, low)], only_r, [], far=(7,), last=175)[1]]
check(deep29(FAR7[3] + tf.ROAD_DEEP * 130.0 + 5.0) == [None] and deep29(FAR7[3] + tf.ROAD_DEEP * 130.0 - 5.0) == [], (deep29(645.0), deep29(635.0)))

# the ball before the partner: both near players are wished for only while the ball fits in with them, seen or worked out
pair29 = still(90, p0=(100.0, 500.0, 300.0, 1000.0), p1=(900.0, 500.0, 1100.0, 1000.0), p7=FAR7)
at29 = np.full(90, np.nan); at29[40:50] = 1500.0; at29[75:85] = 1200.0
for why29, w29 in (('seen', wishes_of(tf.play_window, at29, pair29, [], far=(7,))[0]), ('worked out', wishes_of(tf.play_window, None, pair29, [], far=(7,), road=at29)[0])):
    check(sorted(set(range(90)) - set(w29[tf.W_BOTH])) == list(range(40, 50)), (why29, sorted(set(range(90)) - set(w29[tf.W_BOTH]))))
check(tf.W_BALL == tf.W_ROAD and 0.5 * tf.W_BALL > tf.W_FOCUS + tf.W_BOTH, 'the ball costs more than any player who waits')
# two sightings that no ball can join are not joined
gap29 = lambda k, dx, fps: int(np.isfinite(tf._ball_wish(np.r_[500.0, np.full(k - 1, np.nan), 500.0 + dx], fps)).sum())
check([gap29(10, 900.0, 30.0), gap29(10, 1000.0, 30.0), gap29(20, 900.0, 60.0), gap29(20, 1000.0, 60.0)] == [11, 2, 21, 2], 'columns a second, at each rate')


# the sure sightings of the detector that the linker of the ball file dropped (`strong_ways`)
def cand29(ways, n=60, k=1.0, noise=()):
    """The sightings of a ball file, `[frame][14] = (x, y, score, ...)`: of ways `{frame: (x, y, score)}` and some more."""
    c = np.zeros((n, 14, 8))
    for i, way in enumerate(ways):
        for q, (x, y, v) in way.items():
            c[q, i, :3] = x * k, y * k, v
    for q, x, y, v in noise:
        c[q, 13, :3] = x * k, y * k, v
    return c


falls29 = lambda rate, t: (900.0 - 500.0 * t - 1500.0 * t * t, 400.0 + 900.0 * t + 900.0 * t * t, 230.0)      # it comes near the camera: faster and faster
way29 = lambda rate, a=0.0, b=0.5: {q: falls29(rate, q / rate) for q in range(int(round(a * rate)), int(round(b * rate)))}
for r29 in (25.0, 30.0, 60.0):
    got29 = tf.strong_ways(cand29([way29(r29)]), r29)
    check(len(got29) == 1 and [p[0] for p in got29[0]['pts']] == list(way29(r29)) and got29[0]['body'] == 0.0, (r29, got29))
got29 = tf.strong_ways(cand29([way29(30.0)], k=2.0), 30.0, width=3840.0)
check(len(got29) == 1 and np.allclose(got29[0]['pts'][3][1:], [2.0 * v for v in falls29(30.0, 0.1)[:2]]), 'in the columns of the file')
only29 = lambda way, **k: [len(w['pts']) for w in tf.strong_ways(cand29([way], **k), 30.0)]
check(only29({q: (x, y, 190.0) for q, (x, y, _) in way29(30.0).items() if q < 11}) == [] and only29({q: (x, y, 190.0 if q in (3, 7) else v) for q, (x, y, v) in way29(30.0).items()}) == [15], 'sure sightings; a weaker one between them is part of the way')
check(only29({q: (x, y, 40.0 if q == 7 else v) for q, (x, y, v) in way29(30.0).items()}) == [14] and only29({q: v for q, v in way29(30.0).items() if not 5 <= q < 9}) == [5, 6], 'one picture without it is passed over, 0.13 s is not')
check(only29({q: v for q, v in way29(30.0).items() if q < 3}) == [] and only29({q: (500.0 + 6.0 * q, 700.0, 230.0) for q in range(20)}) == [] and only29({q: (700.0 + (3.0 if q % 2 else 0.0), 700.0, 230.0) for q in range(20)}) == [], 'three points, a slow thing, a thing that lies there: no ball')
hop29 = {**way29(30.0, 0.0, 0.3), **{q: (falls29(30.0, 8 / 30.0)[0] - 45.0 * (q - 8), falls29(30.0, 8 / 30.0)[1] - 45.0 * (q - 8), 230.0) for q in range(9, 18)}}
slow29 = lambda v, **k: [len(w['pts']) for w in tf.strong_ways(cand29([{q: (300.0 + v / 30.0 * q, 700.0, 230.0) for q in range(20)}], **k), 30.0, 1920.0 * k.get('k', 1.0))]
check(slow29(430.0) == [] and slow29(530.0) == [20] and slow29(430.0, k=2.0) == [] and slow29(530.0, k=2.0) == [20], 'a quarter of the picture a second, in a film of any width')
start29 = {q: (x, 700.0, 230.0) for q, x in enumerate(np.cumsum([300.0, 3.0, 5.0, 8.0, 13.0, 20.0, 30.0] + [45.0] * 12))}
check(tf.strong_ways(cand29([start29]), 30.0)[0]['pts'][0][0] == 1, 'it begins where the ball is fast, not in the hand before it')
check([len(tf.strong_ways(cand29([way29(60.0, 0.0, b)]), 60.0)) for b in (0.1, 0.15)] == [0, 1], 'six pictures of 60 a second are too short')
fast29 = way29(60.0)
check([len(tf.strong_ways(cand29([{q: v for q, v in fast29.items() if not 10 <= q < 10 + k}]), 60.0)) for k in (3, 4)] == [1, 2], 'the gap is a time: three pictures of 60 a second')
stray29 = lambda rate, off: len(tf.strong_ways(cand29([{q: (300.0 + 60.0 * q, 700.0 + (off * 60.0 if q == 8 else 0.0), 230.0) for q in range(18)}]), rate)[0]['pts'])
check([stray29(30.0, 0.20), stray29(30.0, 0.55), stray29(60.0, 0.08), stray29(60.0, 0.20)] == [18, 17, 18, 17], 'a sighting beside the way for one picture is left out: in less time a ball bends less')
check(len(only29(hop29)) == 2 and sum(only29(hop29)) == 18, ('a bounce ends a way', only29(hop29)))
check(only29(way29(30.0), noise=[(q, 1500.0, 300.0 + 90.0 * (q % 3), 240.0) for q in range(15)]) == [15], 'sightings elsewhere do not take it along')

with tempfile.TemporaryDirectory() as d29:
    f29 = [os.path.join(d29, v) for v in ('a.npz', 'b.npz', 'c.npz', 'none.npz')]
    np.savez(f29[0], cand=cand29([way29(30.0)]), fps=30.0, t0=0.0)
    np.savez(f29[1], fps=30.0, t0=0.0)
    open(f29[2], 'w').write('no picture of a ball')
    check([len(tf.strong_flights(p)) for p in f29] == [1, 0, 0, 0], 'a file with sightings, without, broken, not there')
    # why a file has no flights: a way out for the list of the reel, and nothing when the ball was only not seen
    np.savez(os.path.join(d29, 'ok.npz'), flights='[]', fps=30.0, t0=0.0)
    whole29 = open(os.path.join(d29, 'ok.npz'), 'rb').read()
    open(os.path.join(d29, 'half.npz'), 'wb').write(whole29[:len(whole29) // 2])
    open(os.path.join(d29, 'empty.npz'), 'w').close()
    files29 = [os.path.join(d29, v) for v in ('ok.npz', 'half.npz', 'empty.npz', 'b.npz', 'none.npz', 'c.npz')]
    check([tf.flights_to_draw(p)[:3] for p in files29] == [([], 0.0, 30.0)] * 6 and [tf.flights_to_draw(p)[3] for p in files29] == [tf.ball_trouble(p) for p in files29], 'the drawer has no flights and no error, also from a half file and from an empty one')
    def stops29(p):
        try: tf.flights_of(p); return False
        except Exception: return True
    check([stops29(p) for p in files29] == [False, True, True, False, False, True], 'the checks still hear that a file is broken (reel_qa.py says so)')
    np.savez(os.path.join(d29, 'json.npz'), flights='[{"pts": [[1, 2', fps=30.0, t0=0.0); np.savez(os.path.join(d29, 'fly.npz'), flights='[{"pts": [[1, 2, 3]]}]', fps=60.0, t0=4.0)
    bad29 = tf.flights_to_draw(os.path.join(d29, 'json.npz')); check(bad29[:3] == ([], 0.0, 30.0) and bad29[3].startswith('json.npz: JSONDecodeError'), ('a file that opens, with flights that nobody can read', bad29))
    load29, reads29 = tf.np.load, []; tf.np.load = lambda *a, **k: (reads29.append(a[0]), load29(*a, **k))[1]
    try: fly29 = tf.flights_to_draw(os.path.join(d29, 'fly.npz'))
    finally: tf.np.load = load29
    check(fly29 == ([{'pts': [[1, 2, 3]]}], 4.0, 60.0, '') and len(reads29) == 1, ('a good file is read once', fly29, reads29))
    why29 = [tf.ball_trouble(p) for p in files29]
    check(why29[0] == '' and why29[1].startswith('half.npz: BadZipFile') and why29[2].startswith('empty.npz: EOFError') and why29[3].startswith('b.npz: KeyError') and why29[4].startswith('none.npz: FileNotFoundError') and why29[5].startswith('c.npz: UnpicklingError'), why29)

# a way on a near player is a hand or a racket; one on a far player can be the ball behind that player
line29 = lambda f0, x, y, dx, dy, n=8: {'pts': [[f0 + k, x + dx * k, y + dy * k] for k in range(n)], 'body': 0.0}
sure29 = lambda way, frames=near29, **k: len(tf._sure_ways([way], frames, {7}, k.get('t0', 0.0), 0.0, 30.0, k.get('bfps', 30.0)))
check(sure29(line29(40, 150, 600, 10, 0)) == 0 and sure29(line29(40, 280, 600, 40, 0)) == 1 and sure29(line29(40, 905, 300, 5, 5)) == 1 and sure29(line29(400, 150, 600, 10, 0)) == 1, 'half of its points on the box')
# where a sure way has the ball, a flight that is elsewhere at the same time is something else
flies29 = line29(40, 300, 500, 40, 5, 12)
check(tf._elsewhere(line29(42, 1500, 500, 10, 0), [flies29]) and not tf._elsewhere(line29(42, 390, 510, 40, 5), [flies29]) and not tf._elsewhere(line29(51, 1500, 500, 10, 0), [flies29]) and not tf._elsewhere(flies29, []), 'two moments, far away')
# a way goes on where a flight ends when its last step points there
check([tf._goes_on(flies29['pts'], line29(f, x, y, 40, 5)['pts'], 30.0) for f, x, y in ((52, 780, 560), (53, 820, 565), (56, 940, 580), (52, 780, 620), (52, 680, 560), (51, 740, 555))] == [True, True, False, False, False, False], 'soon, and where it points')
check(tf._goes_on(flies29['pts'], line29(55, 900, 575, 40, 5)['pts'], 60.0) and not tf._goes_on(flies29['pts'][:1], line29(41, 340, 505, 40, 5)['pts'], 30.0), 'in seconds; one point points nowhere')
join29 = lambda *ways: [[p[0] for p in fl['pts']] for fl in tf._with_strong([flies29], list(ways), 30.0)]
check(join29(line29(48, 620, 540, 40, 5, 10)) == [list(range(40, 58))] and join29(line29(52, 780, 560, 40, 5, 4)) == [list(range(40, 56))] and join29(line29(32, -20, 460, 40, 5)) == [list(range(32, 52))], 'the same flight, longer')
check(join29(line29(48, 1500, 540, 40, 5, 10)) == [list(range(40, 52)), list(range(48, 58))] and len(flies29['pts']) == 12, 'a flight of its own; and what was given stays as it is')

# right after a bounce a short sighting is enough: the way before it says that it is the ball
last29 = falls29(30.0, 8 / 30.0)
up29 = lambda f0, m=4, dx=0.0: {q: (last29[0] - 45.0 * (q - f0 + 1) + dx, last29[1] - 45.0 * (q - f0 + 1), 230.0) for q in range(f0, f0 + m)}
short29 = way29(30.0, 0.0, 0.3)
check([only29(w) for w in ({**short29, **up29(9)}, up29(9), {**short29, **up29(13)}, {**short29, **up29(9, dx=-400.0)}, {**short29, **up29(9, 3)})] == [[9, 4], [], [9], [9], [9]], 'at once, near its end, and four points')
# such a way begins at the bounce, not at a hit; its end can be one
rise29 = lambda dx=0.0: {'pts': [[52 + k, 730.0 + dx + 40.0 * k, 520.0 - 10.0 * k] for k in range(12)], 'body': 0.0}
marks29 = [fl.get('after') for fl in tf._with_strong([flies29], [rise29(), rise29(600.0)], 30.0)]
check(marks29 == [None, True, None] and 'after' not in rise29(), ('after the bounce of another one', marks29))
one29 = still(180, p0=(650.0, 300.0, 850.0, 800.0), p1=RIGHT, p7=FAR7)
hits29 = lambda fl, frames=one29: [h['f'] for h in tf.near_hits([fl], frames, far=(7,))]
check(hits29(rise29()) == [52] and hits29({**rise29(), 'after': True}) == [] and hits29({**rise29(), 'after': True}, still(180, p0=(1070.0, 200.0, 1270.0, 800.0), p1=RIGHT, p7=FAR7)) == [63], 'its first point is no hit')
check(tf._clean_flights([{**rise29(), 'after': True}, rise29()], 0.5) == [{'pts': [[f, 0.5 * x, 0.5 * y] for f, x, y in rise29()['pts']], 'body': 0.0, **more} for more in ({'after': True}, {})], 'the mark stays')
# a ball that is not seen any more goes on as it went in its last step, when there is time before the hit; also to the side of the picture and not over it
road29 = lambda fl, *qs: tf.ball_road([fl], only_r, [], sounds=qs, far=(7,), last=175)[0]
on29 = road29(to_left)
check(np.allclose(on29[57:63], [640.0 - 260.0 / 12.0 * k for k in range(1, 7)]) and on29[64] < on29[63] < on29[62] - 40.0, ('0.2 s at the speed that was seen, then on the way to the hit', on29[57:66]))
check(road29(to_left, 62)[57] < 600.0, 'a hit that comes soon: on the way to it at once')
quick_way29 = {'pts': [[44 + k, 900.0 - 5.0 * k * k, 300.0 + 11.0 * k] for k in range(13)], 'body': 0.0}
quick29 = road29(quick_way29)
check(0.0 < quick29[57] < 90.0 and np.isnan(quick29[58:]).all(), ('its last step, not the mean of the way; and then it is outside the film', quick29[57:63]))
back_in29 = tf.ball_road([quick_way29], only_r, [{'f': 80, 'pid': 0, 'lo': 300.0, 'hi': 500.0, 'ball': 400.0, 'w': tf.W_HIT}], far=(7,), last=175)[0]
check(back_in29[60] == 0.0 and back_in29[70] > 100.0, ('it waits at the side of the picture, not outside', back_in29[57:82]))

# and all together: the linker lost the ball near the camera, the sure sightings have it to the left side, where the player outside hits it
lost29 = flight(44, 900, 300, 50, 830, 340)
more29 = {'pts': [[51 + k, 815.0 - 18.0 * k - 3.0 * k * k, 355.0 + 18.0 * k + 1.5 * k * k] for k in range(13)], 'body': 0.0}
seen29 = np.full(180, np.nan); seen29[44:51] = [p[1] for p in lost29['pts']]
a29, b29 = (tf.known_play(seen29, only_r, [lost29], heard={}, far=(7,), last=175, serve=15, strong=s) for s in ((), (more29,)))
check(np.isnan(a29['ball'][52:]).all() and a29['hits'] == [] and np.isfinite(b29['ball'][46:62]).all() and [(h['pid'], h['lo']) for h in b29['hits']] == [(None, 0.0)], (a29['hits'], b29['hits']))
p29 = [tf.plan_play(seen29, only_r, [lost29], [lost29], strong=s, **kw26) for s in ((), (more29,))]
check(p29[0][0][62] > 200.0 and p29[1][0][62] < 130.0 and limits_ok(p29[1]), ('the window goes with it', p29[0][0][62], p29[1][0][62]))
wide29 = tf.plan_play(2.0 * seen29, [{k: [2.0 * v for v in b] for k, b in m.items()} for m in only_r], [big27(lost29)], [big27(lost29)], strong=[big27(more29)], width=3840.0, **{**kw26, 'view': 1840.0})
check(max(np.abs(wide29[i] - 2.0 * p29[1][i]).max() for i in (0, 1)) < 0.1, 'in the columns of the film')
idle29 = {'pts': [[60 + k, 1300.0 + 8.0 * k, 400.0] for k in range(10)], 'body': 0.0}
c29 = tf.known_play(None, only_r, [idle29], heard={}, far=(7,), last=175, serve=15, strong=(line29(58, 700, 420, -25, 12, 14),))
check(not any(p[1] > 1000.0 for fl in c29['flights'] for p in fl['pts']) and np.nanmax(c29['ball']) < 1000.0, 'one ball: the sure way has it')
check((tf.SURE_PEAK, tf.SURE_LOW, tf.SURE_SPEED, tf.SURE_STEP, tf.SURE_NOISE, tf.SURE_GROWS, tf.SURE_BEND, tf.SURE_GAP_S, tf.SURE_LEAST_S, tf.SURE_POINTS, tf.HIT_BALL_S, tf.ROAD_DEEP, tf.BRIDGE_SPEED, tf.GOES_ON_S)
      == (200.0, 150.0, 0.25, 0.1, 4.0, 13.0, 0.6, 0.07, 0.12, 4, 0.07, 2.0, 2880.0, 0.2), 'the numbers: measured on 50 clips of two films')

# 30. The end of a joined way that is no hit, bright spots that flicker, and a flight that was `away` (the second review).
P30 = (650.0, 300.0, 850.0, 800.0)                  # 500 high: a racket reaches 150 further
two30 = still(180, p0=P30, p1=RIGHT, p7=FAR7)


def ends30(x, y, heard=None, more=(), before=0.0, rate=30.0, frames=None):
    """The near hits of a ball that comes from the far court for 0.5 s and is seen last at (x, y): (time, player)."""
    fl = flight(int(rate), 900.0, 300.0, int(1.5 * rate), x, y)
    if before:
        fl['pts'][-3][2] = fl['pts'][-2][2] = y + before
    frames = [m for m in frames or two30 for _ in range(int(rate / 30.0))]
    return [(round(h['f'] / rate, 1), h['pid']) for h in tf.near_hits([fl, *more], frames, heard={int(round(t * rate)): v for t, v in (heard or {}).items()}, far=(7,), fps=rate, bfps=rate)]


other30 = {2.3: {0: 0.01, 1: 0.12, 7: 0.02}}         # 0.8 s after the end the OTHER near player swings
check(ends30(860.0, 700.0) == [(1.5, 0)] and ends30(995.0, 700.0) == [(1.5, 0)] and ends30(1005.0, 700.0) == [], 'on the racket it is a hit, on the floor beside the player it is none')
over30 = lambda y: [h['f'] for h in tf.near_hits([flight(30, 900.0, 100.0, 45, 750.0, y)], still(180, p0=(650.0, 400.0, 850.0, 600.0), p1=RIGHT, p7=FAR7), far=(7,))]
check(over30(345.0) == [45] and over30(330.0) == [], 'nor is one that is seen last over the player, higher than a racket reaches')
check([ends30(940.0, 700.0, other30, rate=r) for r in (30.0, 60.0)] == [[(2.3, 1)]] * 2, 'the next hit is heard and the ball was not away: it only passed the racket')
check(ends30(800.0, 700.0, other30)[0] == (1.5, 0), 'on the body it is a hit all the same')
back30 = flight(54, 900.0, 200.0, 62, 1100.0, 320.0)  # ... and the ball is seen on the far side between the two
check(ends30(940.0, 700.0, other30, (back30,)) == [(1.5, 0), (2.3, 1)] and ends30(1005.0, 700.0, other30, (back30,)) == [(2.3, 1)], 'it was away: a hit, when it is in reach')
check(ends30(940.0, 700.0, {2.3: {0: 0.01, 1: 0.02, 7: 0.12}}) == [(1.5, 0)], 'the next sound is a hit of the far side: that was the answer')
check(ends30(940.0, 700.0, {3.6: {0: 0.01, 1: 0.12, 7: 0.02}})[0] == (1.5, 0), 'a sound 2.1 s later says nothing about it')
check(ends30(1005.0, 700.0, {1.6: {0: 0.12, 1: 0.01, 7: 0.02}}) == [(1.5, 0)] and ends30(1005.0, 700.0, {1.6: {0: 0.01, 1: 0.01, 7: 0.02}}) == [], 'a hit that is heard there with the swing of that player')
check(ends30(1005.0, 700.0, before=8.0) == [(1.5, 0)], 'it goes up again at the end: a racket did that')
turned30 = {'pts': [*flight(30, 900.0, 300.0, 45, 1005.0, 700.0)['pts'], *flight(46, 1018.0, 676.0, 60, 1200.0, 340.0)['pts']]}
check([h['f'] for h in tf.near_hits([turned30], two30, heard={69: other30[2.3]}, far=(7,))] == [45, 69], 'a ball that is seen to turn there was hit')
check([h['f'] for h in tf.near_hits([flight(30, 1300.0, 600.0, 45, 1005.0, 700.0)], two30, far=(7,))] == [45], 'a flight that did not come from the far court ends as before')
# the end itself, seen high beside a player at the net, is no sighting of the ball after it, wherever the time falls between two pictures
check([[h['f'] for h in tf.near_hits([flight(30, 1300.0, 300.0, 45, 940.0, 370.0)], two30, heard={69: other30[2.3]}, far=(7,), bt0=b)] for b in (0.0, 0.01, -0.01)] == [[69]] * 3, 'the time of the last point')
rise30 = flight(45, 1005.0, 700.0, 60, 1200.0, 300.0)
check([h['f'] for h in tf.near_hits([rise30], two30, far=(7,))] == [45], 'the start of a flight is a hit as before')
# the whole of it: the floor bounce beside one player takes the window from the other, who hits
lead30 = {'pts': [[30 + k, 900.0 + 6.0 * k, 300.0 + 26.0 * k] for k in range(16)], 'body': 0.0}
ball30 = np.full(180, np.nan); ball30[30:46] = [p[1] for p in lead30['pts']]
far30 = still(180, p0=(700.0, 500.0, 900.0, 1000.0), p1=(1650.0, 500.0, 1850.0, 1000.0), p7=FAR7)
heard30 = {72: {0: 0.01, 1: 0.106, 7: 0.02}}
plan30 = tf.plan_play(ball30, far30, [lead30], [lead30], heard=heard30, **{**kw26, 'serve_frame': 20})
know30 = tf.known_play(ball30, far30, [lead30], heard=heard30, far=(7,), last=175, serve=20)
check([(h['f'], h['pid']) for h in know30['hits']] == [(72, 1)] and inside(plan30, 72, 1650.0, 1850.0), (know30['hits'], plan30[0][72], plan30[1][72]))

# bright spots side by side that flicker are no ball: nothing goes so fast, in the height of the players who are there
spots30 = [{q: (x, 150.0, 230.0) for q in range(20, 32)} for x in (200.0, 600.0, 1000.0, 1400.0, 1800.0)]
sure30 = lambda ways, k=1.0, boxes=two30: tf._sure_ways(ways, [{i: [k * v for v in b] for i, b in m.items()} for m in boxes], {7}, 0.0, 0.0, 30.0, 30.0)
found30 = tf.strong_ways(cand29(spots30), 30.0)
check(max((abs(b[1] - a[1]) / (b[0] - a[0]) for w in found30 for a, b in zip(w['pts'], w['pts'][1:])), default=0.0) * 30.0 <= tf.SURE_MOST * tf.SURE_BODY and sure30(found30) == [], found30)
line30 = lambda v: [{'pts': [[20 + q, 100.0 + v / 30.0 * q, 150.0] for q in range(6)], 'body': 0.0}]
check([len(sure30(line30(v))) for v in (4500.0, 4950.0, 5050.0)] == [1, 1, 0], '500 high: 10 heights a second')
check([len(sure30(line30(2.0 * v), 2.0)) for v in (4950.0, 5050.0)] == [1, 0], 'the player is twice as high: so is the limit')
check([len(sure30(line30(v), boxes=still(180, p7=FAR7))) for v in (6300.0, 6500.0)] == [1, 0], 'nobody near is measured')
check([len(tf.strong_ways(cand29([{q: (100.0 + v / 60.0 * q, 150.0, 230.0) for q in range(12)}]), 60.0)) for v in (6300.0, 6500.0)] == [1, 0], 'the first look, at 60 pictures a second')
slows30 = {20: (60.0, 150.0, 230.0), **{21 + q: (320.0 + 205.0 * q, 150.0, 230.0) for q in range(6)}}
check([w['pts'][0][0] for w in tf.strong_ways(cand29([slows30]), 30.0)] == [21], 'nor does it start with one')
turn30 = {q: (100.0 + 120.0 * q, 150.0, 230.0) for q in range(8)} | {q: (940.0 + 230.0 * (q - 7), 150.0, 230.0) for q in range(8, 12)}
check([p[0] for w in tf.strong_ways(cand29([turn30]), 30.0) for p in w['pts']][:8] == list(range(8)) and all(b[1] - a[1] < 214.0 * (b[0] - a[0]) for w in tf.strong_ways(cand29([turn30]), 30.0) for a, b in zip(w['pts'], w['pts'][1:])), 'a way ends where the next step is too fast')

# a flight of the far court that a sure way takes to a near player is not of the far court only: its end is a hit
high30 = {'pts': [[40 + k, 700.0 - 15.0 * k, 300.0 + 8.0 * k] for k in range(10)], 'body': 1.0}
on30 = {'pts': [[50 + k, 550.0 - 20.0 * k, 380.0 + 35.0 * k] for k in range(10)], 'body': 0.0}
near30 = still(180, p0=(200.0, 500.0, 400.0, 1000.0), p1=RIGHT, p7=(900.0, 260.0, 960.0, 390.0))
check(tf.split_riders([high30], near30, far=(7,))[0][0].get('away') is True, 'alone it is of the far court')
know30 = tf.known_play(None, near30, [high30], [high30], far=(7,), serve=10, last=170, strong=[on30])
check([(h['f'], h['pid']) for h in know30['hits']] == [(59, 0)] and [len(fl['pts']) for fl in know30['flights']] == [20] and 'away' not in know30['flights'][0], know30['hits'])
# a flight without points says nothing, also when there are sure ways
check(tf.known_play(None, near30, [{'pts': [], 'body': 0.0}, high30], [high30], far=(7,), serve=10, last=170, strong=[on30])['hits'] == know30['hits'], 'no crash')
check(tf.plan_play(None, near30, [{'pts': []}, high30], [{'pts': []}, high30], strong=[on30], **kw26) is not None, 'and a plan')
check((tf.END_HEARD_S, tf.END_REACH, tf.SURE_MOST, tf.SURE_BODY) == (0.15, 0.3, 10.0, 640.0), 'the numbers: measured on 50 clips of two films')

# --- a camera that stands low: near players are large, and the one who serves or plays is often outside the picture
has31 = lambda plan, q, b: plan[0][q] <= max(0.0, b[0]) + 1.0 and plan[0][q] + plan[1][q] >= min(1920.0, b[2]) - 1.0
P31 = (620.0, 260.0, 750.0, 520.0)                          # the partner, at the left of the middle
# a player hits at 1.5 s, runs out at the left, and hits there at 3 s: heard, and nobody who is seen swings. The ball is seen again at 4 s on the far side.
# The way from the first hit to that sighting is only a line: it does not say that nobody hit at 3 s
runs31 = [{1: list(RIGHT), 7: list(FAR7)} | ({0: [max(0.0, 100.0 - 5.0 * max(0, q - 50)), 500.0, 300.0 - 5.0 * max(0, q - 50), 1000.0]} if q < 90 else {}) for q in range(180)]
first31, again31 = flight(45, 200.0, 700.0, 50, 300.0, 600.0), flight(120, 880.0, 300.0, 130, 940.0, 330.0)
heard31 = {90: {1: 0.3 * S, 7: 0.1 * S}}
k31 = tf.known_play(None, runs31, [first31, again31], heard=heard31, far=(7,), last=175)
check([(h['f'], h['pid']) for h in k31['hits']] == [(45, 0), (90, None)], k31['hits'])
check(np.isnan(k31['road'][55:91]).all() and 0.0 < k31['road'][91] < 150.0 and np.isfinite(k31['road'][91:120]).all(), ('the way back starts at the hit outside, and is known from the side of the film on', k31['road'][85:100]))
# both near players are in the picture: a ball that goes out at the left was played by the one who is closest, and its way ends there
leaves31 = {'pts': [[30 + k, 900.0 - 12.0 * k, 280.0 + 15.0 * k] for k in range(12)], 'body': 0.0}
both31 = still(180, p0=(300.0, 500.0, 500.0, 1000.0), p1=(1400.0, 500.0, 1600.0, 1000.0), p7=FAR7)
road31, hits31 = tf.ball_road([leaves31], both31, [], far=(7,), last=175)
check([(h['pid'], h['lo'], h['way']) for h in hits31] == [(0, 300.0, 300.0)] and np.nanmin(road31) >= 299.0, hits31)
# ... but not a ball that was seen past that player already: it is a winner, and nobody is outside the film. The window goes there, as for a hit in the film
for far_x, whose31 in ((302.0, 0), (298.0, None), (125.0, None)):          # the last place where the ball is seen: still beside the closest player, who stands at 300..500, and behind them
    past31 = {'pts': [[30 + k, far_x + 20.0 * (11 - k), 280.0 + 15.0 * k] for k in range(12)], 'body': 0.0}
    road_p31, hits_p31 = tf.ball_road([past31], both31, [], far=(7,), last=175)
    mir_p31 = tf.ball_road([mir(past31)], [{k: [1920.0 - b[2], b[1], 1920.0 - b[0], b[3]] for k, b in m.items()} for m in both31], [], far=(7,), last=175)[1]
    check([(h['pid'], bool(h.get('past')), tf.beside_film(h)) for h in hits_p31] == [(whose31, whose31 is None, False)] == [(h['pid'], bool(h.get('past')), tf.beside_film(h)) for h in mir_p31], (far_x, hits_p31, mir_p31))
    check(whose31 is not None or np.nanmin(road_p31) == 0.0, 'its way goes to the side of the film, and the window with it')
check(tf.plan_play(None, both31, [past31], [], fps=30.0, view=920.0, far=(7,), dead_frame=150)[0][hits_p31[0]['f']] < 5.0, 'the window has the side where the winner goes')
# ... nor one that stays in the picture and goes between the two, out of reach of both: the place where it goes counts, not the closest player
between31 = {'pts': [[30 + k, 1040.0 + 1.0 * k, 280.0 + 15.0 * k] for k in range(12)], 'body': 0.0}
hits_b31 = tf.ball_road([between31], both31, [], far=(7,), last=175)[1]
check([h['pid'] for h in hits_b31] == [None] and 1000.0 < hits_b31[0]['way'] < 1240.0 and 'past' not in hits_b31[0], hits_b31)
# without a far player nothing can be worked out, but the hits that are heard outside the film stay
check([h['f'] for h in tf.ball_road([leaves31], still(180, p1=RIGHT), [], far=(7,), last=175, unseen=lambda hits, road: [at26(0.0)])[1]] == [140], 'the hits of unseen()')
twice31 = [{1: m[1], 2: [v + 3.0 for v in m[1]], 7: m[7]} for m in both31]
check([h['pid'] for h in tf.ball_road([leaves31], twice31, [], far=(7,), last=175)[1]] == [None] and tf._near_here(twice31[0], {7}) == 1, 'two boxes on one person are one')
# the server comes in at the right at 2 s. Until then the partner, who is in the picture, is whole in the window; at the serve the server is
late31 = [{0: list(P31), 7: list(FAR7)} | ({1: [1760.0, 500.0, 1920.0, 1000.0]} if q >= 60 else {}) for q in range(180)]
srv31 = {'id': 1, 'x': 1840.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [1760.0, 500.0, 1920.0, 1000.0]}
serve31 = lambda frames: tf.play_window(None, frames, [], far=(7,), serve_frame=66, server=srv31, last=170)
s31 = serve31(late31)
check(all(has31(s31, q, P31) for q in (0, 20, 40)) and s31[0][66] + s31[1][66] > 1890.0, ('the partner first', s31[0][[0, 20, 40, 66]], s31[1][[0, 20, 40, 66]]))
s31 = serve31([{k: b for k, b in m.items() if k != 0} for m in late31])
check(s31[0][20] + s31[1][20] > 1915.0, ('nobody near is in the picture: the side where the server comes in', s31[0][20], s31[1][20]))
# after the end of the point the ball rolls away to the left: the window stays with the players
rolls31 = np.full(180, np.nan); rolls31[40:100] = 1300.0; rolls31[101:170] = np.linspace(1250.0, 20.0, 69)
pair31 = still(180, p0=(700.0, 400.0, 900.0, 900.0), p1=RIGHT, p7=FAR7)
d31 = tf.play_window(rolls31, pair31, [], far=(7,), last=100)
check(all(has31(d31, q, b) for q in (110, 140, 170) for b in ((700.0, 0, 900.0, 0), RIGHT)), ('a dead ball', d31[0][100::20]))
check(tf.play_window(rolls31, pair31, [], far=(7,), last=175)[0][160] < 400.0, 'the same ball in play is followed')
d31 = [tf.play_window(None, pair31, [], far=(7,), last=k, road=rolls31) for k in (100, 175)]
check(has31(d31[0], 160, RIGHT) and d31[1][0][160] < 400.0, ('nor is its place followed after the end when it is only worked out', d31[0][0][160], d31[1][0][160]))
both_w31 = wishes_of(tf.play_window, None, pair31, [], far=(7,), last=100)[0]
check(sorted(both_w31[tf.W_BOTH]) == list(range(101)) and all((700.0 - tf.ROOM_BOTH, 1700.0 + tf.ROOM_BOTH) in both_w31[tf.W_FOCUS][q] for q in (101, 179)) and tf.W_FOCUS > tf.W_BOTH, 'after the end the two players are all that there is to see: they are worth more')
# a far player who hits beside the window is in it; the ball is not known then
F31 = (1250.0, 230.0, 1310.0, 360.0)
near31 = still(180, p0=(100.0, 500.0, 300.0, 1000.0), p7=F31, p8=FAR7)
f31 = [tf.play_window(None, near31, [{'f': 30, 'pid': 0, 'lo': 100.0, 'hi': 300.0, 'ball': None, 'w': tf.W_HIT}], far=(7, 8), far_hits=h) for h in ([(90, 7)], [])]
check(has31(f31[0], 90, F31) and not has31(f31[1], 90, F31), [(p[0][90], p[1][90]) for p in f31])
turns31 = {'pts': [[80 + k, 1100.0 + 18.0 * k, 300.0] for k in range(10)] + [[90 + k, 1262.0 - 18.0 * k, 300.0] for k in range(1, 9)], 'body': 0.0}
check(tf.far_hits([turns31], near31, far=(7, 8)) == [(88, 7)], tf.far_hits([turns31], near31, far=(7, 8)))
check(tf.far_hits([], near31, far=(7, 8), heard={90: {0: 0.2 * S, 7: 2.0 * S, 8: 0.1 * S}}) == [(90, 7)] and tf.far_hits([], near31, far=(7, 8), heard={90: {0: 2.0 * S, 7: 0.1 * S}}) == [], 'heard, with a far swing')
check(tf.far_hits([turns31], near31, far=(7, 8), heard={91: {7: 2.0 * S, 8: 0.1 * S}, 140: {7: 2.0 * S, 8: 0.1 * S}}) == [(88, 7), (140, 7)], 'seen and heard is one hit, and a later one is another')
check(tf.far_hits([turns31], near31, far=(7, 8), last=60) == [] and tf.far_hits([turns31], still(180, p0=LEFT)) == [], 'not after the end, and not without a far player')
# somebody ran to the left side for the last ball: when the ball is seen at the other side the window does not wait there
run31 = [{0: [max(0.0, 500.0 - 20.0 * q), 500.0, max(200.0, 700.0 - 20.0 * q), 1000.0], 7: list(FAR7)} for q in range(120)]
ball31 = np.full(120, np.nan); ball31[40:100] = 1500.0
runs_want31 = wishes_of(tf.play_window, ball31, run31, [], far=(7,), last=115)[0].get(tf.W_RUN, {})
check(runs_want31 and max(runs_want31) >= 101 and not set(runs_want31) & set(range(40, 100)), sorted(runs_want31))

# a near player serves, but the ball is first seen well after that, near a far player: the hit says who served
served31 = [{'id': 1, 'x': 1600.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.1, 'box': list(RIGHT)}, {'id': 7, 'x': 925.0, 'y': 380.0, 'far': True, 'wrist_spd': 0.04, 'box': list(FAR7)}]
serve_hit31 = {'pts': [[55 + k, 1490.0 - 40.0 * k, 700.0 - 26.0 * k] for k in range(13)], 'body': 0.0}
def server31(flights, launch=(940.0, 390.0), players=None, **more):
    got, real = [], tf.play_window
    tf.play_window = lambda *a, **k: got.append(a[7]) or real(*a, **k)
    try:
        tf.plan_play(None, still(180, p1=RIGHT, p7=FAR7), flights, flights, {}, 30.0, far=(7,), serve_frame=60, dead_frame=170, players=players or served31, launch=launch, note={}, **more)
    finally:
        tf.play_window = real
    return [v and v['id'] for v in got]
check(server31([serve_hit31]) == [1] and server31([]) == [7], (server31([serve_hit31]), server31([])))
check(server31([serve_hit31], serving_team=1, team_of={1: 0, 7: 1}) == [7], 'the job knows that the other team serves')
hit31 = lambda f, pid=1, ball=1500.0: {'f': f, 'pid': pid, 'ball': ball}
# ... but a far server whom the far wrist or the ball chose clearly keeps the serve: the job's time of the serve was late, and that hit is the return
wrists31 = lambda near, far: [{**served31[0], 'wrist_spd': near}, {**served31[1], 'wrist_spd': far}]
clear31 = tf.FAR_SWING * S
check([server31([serve_hit31], players=wrists31(n31, f31_)) for n31, f31_ in ((0.1, 0.0), (0.1, 0.066), (0.1, clear31), (0.1, 0.25), (0.05, 0.04), (0.05, 0.042), (S - 0.001, 0.0))] == [[1], [1], [7], [7], [1], [7], [7]],
      ('a clear far swing, a near wrist that is not clearly faster, and one that does not swing', [server31([serve_hit31], players=wrists31(n31, f31_)) for n31, f31_ in ((0.1, 0.0), (0.1, 0.066), (0.1, clear31), (0.1, 0.25), (0.05, 0.04), (0.05, 0.042), (S - 0.001, 0.0))]))
beside31 = lambda f, x=960.0: {'pts': [[f + k, x + 4.0 * k, 330.0 - 3.0 * k] for k in range(5)], 'body': 0.0}
check([server31([fl_b, serve_hit31]) for fl_b in (beside31(36), beside31(36, 1040.0), beside31(80))] == [[7], [1], [1]], 'the ball beside the far server before that hit; far from them; and after it')
check(tf._keeps_serve({'wrist_spd': 0.0, 'box': None}, {'wrist_spd': 0.1}, hit(55, 1, RIGHT), [beside31(36)]) is False, 'nobody knows where the far server stands')
# the first ball comes from the far side, and is never seen beside the server's box: the near hit after it is the return, whoever swings faster
comes31 = {'pts': [[38 + k, 1200.0 + 18.0 * k, 300.0 + 22.0 * k] for k in range(17)], 'body': 0.0}
check(server31([comes31, serve_hit31]) == [7] and [h['f'] for h in tf.known_play(None, still(180, p1=RIGHT, p7=FAR7), [comes31, serve_hit31], far=(7,), serve=60)['hits'] if 57 >= h['f'] >= 33] != [], server31([comes31, serve_hit31]))
served_at = lambda *a: (lambda h: h and h['pid'])(tf._served_near(*a))
check([served_at(h, 60, 30.0) for h in ([hit31(33)], [hit31(32)], [hit31(63)], [hit31(64)], [hit31(55, ball=None)], [hit31(55, None)], [hit31(40, 0), hit31(58)])] == [1, None, 1, None, None, None, 1], 'round the serve, and with the ball')

# one near player only is in the picture, at the left, and the ball flies far away at the right: whole when both fit with the ball's room, else the ball goes first
lone31 = still(120, p0=(60.0, 400.0, 360.0, 1000.0), p7=FAR7)
lone_wish31 = lambda frames, x: wishes_of(tf.play_window, np.full(120, x), frames, [], far=(7,))[0].get(tf.W_LONE, {})
check(sorted(lone_wish31(lone31, 1050.0)) == list(range(120)) and not lone_wish31(lone31, 1070.0) and len(lone_wish31(lone31, np.nan)) == 120, 'with the ball and its room')
check(has31(tf.play_window(np.full(120, 1050.0), lone31, [], far=(7,)), 60, (60.0, 0, 360.0, 0)), 'whole in the window')
check(not lone_wish31(still(120, p0=(60.0, 400.0, 360.0, 1000.0), p1=RIGHT, p7=FAR7), 1050.0), 'two near players in the picture: nothing changes')
# the next hit is at the right, at a place where nobody is tracked, and the ball is in the middle: the one who can be seen is whole as long as the ball is in, only because of this wish
place31 = [{'f': 100, 'pid': None, 'lo': 1420.0, 'hi': 1580.0, 'ball': None, 'w': tf.W_UNSEEN, 'road': True, 'way': 1500.0}]
lone_was, lone_p31 = tf.W_LONE, []
for tf.W_LONE in (lone_was, 0.0):
    lone_p31.append(tf.play_window(np.full(120, 900.0), lone31, place31, far=(7,)))
tf.W_LONE = lone_was
check([has31(p, q, (60.0, 0, 360.0, 0)) for p in lone_p31 for q in (20, 36)] == [True, True, False, False] and all(p[0][36] + p[1][36] > 900.0 for p in lone_p31), [(p[0][36], p[1][36]) for p in lone_p31])
# a box that is wider than the narrow window less the room of the ball, and no ball: the wish is there (nan is no width)
broad31 = still(60, p0=(200.0, 400.0, 650.0, 1000.0), p7=FAR7)
check([len(wishes_of(tf.play_window, b_n, broad31, [], far=(7,), view=608.0)[0].get(tf.W_LONE, {})) for b_n in (None, np.full(60, 700.0))] == [60, 0], 'no ball, and a ball that does not fit beside them')


def solves31(*a, plans=None, **k):
    """The plan of `play_window`, and for each question to the solver its wishes, its price and its answer. `plans(number of the question, answer)`: another answer."""
    got, real = [], tf._solve_play
    def one(*q):
        r = real(*q)
        got.append((q[1], q[7], plans(len(got), r) if plans else r))
        return got[-1][2]
    tf._solve_play = one
    try:
        return tf.play_window(*a, **k), got
    finally:
        tf._solve_play = real


def asked31(*a, **k):
    """The plan of `play_window`, and the first plan, with every wish."""
    got, real = [], tf._solve_play
    tf._solve_play = lambda *q: got.append(real(*q)) or got[-1]
    try:
        plan = tf.play_window(*a, **k)
    finally:
        tf._solve_play = real
    return plan, got[0][0] - 0.5 * got[0][1]


# somebody shows for a second at the left, and the window cannot be there before the next hit at the right: it does not go to the left and back without showing them
short31 = [{7: list(FAR7)} | ({0: list(LEFT)} if 60 <= q < 90 else {1: list(RIGHT)}) for q in range(180)]
vain31, all31 = asked31(None, short31, [hit(105, 1, RIGHT, 1500.0)], far=(7,), last=175)
check(all31.min() < 700.0 and np.ptp((vain31[0] + 0.5 * vain31[1])[40:130]) < 30.0 and has31(vain31, 105, RIGHT), ('no way in vain', all31.min(), vain31[0][40:130:10]))
long31 = [{7: list(FAR7)} | ({0: list(LEFT)} if 30 <= q < 130 else {1: list(RIGHT)}) for q in range(240)]
check(has31(tf.play_window(None, long31, [], far=(7,)), 90, LEFT), 'somebody who can be shown is shown')
plan_l31, solves_l31 = solves31(None, long31, [], far=(7,))
at_left31 = {q for q, lo, hi, w in solves_l31[-1][0] if hi <= LEFT[2]}
check(plan_l31[0][30] > 0.5 * (LEFT[0] + LEFT[2]) and at_left31 >= set(range(30, 60)), ('the way to somebody who is shown later is not in vain', plan_l31[0][30], sorted(at_left31)[:3]))
# a hitter outside the film asks for nothing, but a ball that is seen on its way there is played at the side of the film, often by an arm that reaches in: it has its room on that side at the hit,
# although the near player who can be seen is at the other side; after it the window goes to that player. A place that is only worked out asks for no room
beyond31 = lambda way: [{'f': 100, 'pid': None, 'lo': 1760.0 if way > 0.0 else 0.0, 'hi': 1920.0 if way > 0.0 else 160.0, 'ball': None, 'w': tf.W_UNSEEN, 'road': True, 'way': way}]
off31 = np.full(180, np.nan); off31[60:101] = np.linspace(800.0, 1500.0, 41)
for ball_o31, way_o31, who_o31, room_o31 in ((off31, 2400.0, LEFT, (1500.0, 1700.0)), (1920.0 - off31, -480.0, (1620.0, 500.0, 1820.0, 1000.0), (220.0, 420.0))):
    seen_o31 = still(180, p0=who_o31, p7=FAR7)
    by_o31, plan_o31, _ = wishes_of(tf.play_window, ball_o31, seen_o31, beyond31(way_o31), far=(7,), last=175)
    check(sorted(by_o31[tf.W_HIT]) == list(range(91, 101)) and by_o31[tf.W_HIT][100] == [room_o31], ('from 0.3 s before the hit, as long as the ball is seen', by_o31[tf.W_HIT]))
    half31 = (1500.0, 0, 1600.0, 0) if way_o31 > 0.0 else (320.0, 0, 420.0, 0)
    check(has31(plan_o31, 100, half31) and has31(plan_o31, 170, who_o31), ('the ball and half of its room or more at the hit, then the player', plan_o31[0][100], plan_o31[0][170]))
    check(not has31(tf.play_window(ball_o31, seen_o31, [], far=(7,), last=175), 100, half31), 'only because of that hit')
    check(tf.W_HIT not in wishes_of(tf.play_window, None, seen_o31, beyond31(way_o31), far=(7,), last=175, road=ball_o31)[0], 'a place that is worked out')
late31 = np.full(180, np.nan); late31[60:140] = 1200.0
check(sorted(wishes_of(tf.play_window, late31, still(180, p0=LEFT, p7=FAR7), beyond31(2400.0), far=(7,), last=175)[0][tf.W_HIT]) == list(range(91, 104)), 'up to 0.1 s after the hit')
# a plan without some wishes that loses the ball for longer is not taken
seen31 = np.full(180, np.nan); seen31[110:120] = 1500.0
worse31, solves_w31 = solves31(seen31, short31, [hit(105, 1, RIGHT, 1500.0)], far=(7,), last=175, plans=lambda k, r: (np.full(180, 460.0), np.full(180, 920.0)) if k in (2, 3) else r)       # 0: without the closest player, 1: all wishes, 2 and 3: without some
check(len(solves_w31) > 2 and has31(worse31, 105, RIGHT) and has31(worse31, 115, RIGHT), ('the first plan stays', worse31[0][105:120:5]))
# the plan with a price on the size does not ask again for what was let go
changes31 = tf.width_changes
tf.width_changes = lambda *a: [(0, 1)] * 9
try:
    solves_p31 = solves31(None, short31, [hit(105, 1, RIGHT, 1500.0)], far=(7,), last=175)[1]
finally:
    tf.width_changes = changes31
check([p > 0.0 for _, p, _ in solves_p31][-2:] == [False, True] and len(solves_p31[1][0]) > len(solves_p31[-2][0]) == len(solves_p31[-1][0]), [(len(w), p) for w, p, _ in solves_p31])
# ... and the near player whom nobody knows to be the next hitter is let go for a ball that is seen and comes back with it; when it does not, the player stays
quick31 = np.full(180, np.nan); quick31[90:100] = 1700.0
ball_p31, all31 = asked31(quick31, still(180, p0=LEFT, p7=FAR7), [], far=(7,), last=175)
check(all31[95] + 1200.0 < 1650.0 and all(ball_p31[0][q] + ball_p31[1][q] >= 1699.0 for q in range(90, 100)) and has31(ball_p31, 20, LEFT) and has31(ball_p31, 170, LEFT), ('the ball that is seen goes first', all31[95], ball_p31[0][95]))
# ... but not when the ball cannot be reached: soon after a hit at the left it is seen for a moment at the right. The window does not leave the player for nothing
gone31 = np.full(180, np.nan); gone31[100:112] = 1700.0
stays31, solves_g31 = solves31(gone31, still(180, p0=LEFT, p7=FAR7), [hit(80, 0, LEFT, 200.0)], far=(7,), last=175)
check(len(solves_g31) > 2 and (stays31[0] + stays31[1])[100:112].max() < 1650.0 and stays31[0][80:140].max() <= 0.5 * (LEFT[0] + LEFT[2]) + 5.0, ('nobody is let go for a ball that is lost all the same', stays31[0][80:140:5]))
early31 = np.full(180, np.nan); early31[20:30] = 1700.0
check(has31(tf.play_window(early31, still(180, p0=LEFT, p7=FAR7), [], far=(7,), last=175, serve_frame=60), 45, LEFT), 'not for a ball before the serve')
# ... and one who ran to the side comes back, while the ball is on the other side
back_wish31 = wishes_of(tf.play_window, np.where(np.isnan(ball31), np.nan, 1100.0), [m | {1: list(RIGHT)} for m in run31], [], far=(7,), last=115)[0].get(tf.W_LONE, {})
check(back_wish31 and set(back_wish31) <= set(range(40, 100)), sorted(back_wish31))

# the size of the window: a change is seen when it is long and fast enough, a short rest does not end it, and a plan has few of them
w31 = np.concatenate([np.full(30, 920.0), np.linspace(920.0, 1100.0, 30), np.full(5, 1100.0), np.linspace(1100.0, 1200.0, 20), np.full(30, 1200.0), np.linspace(1200.0, 1190.0, 10), np.full(30, 1190.0), np.linspace(1190.0, 1000.0, 40)])
check(tf.width_changes(w31, 30.0) == [(30, 84), (155, 194)], tf.width_changes(w31, 30.0))
check(len(tf.width_changes(np.repeat(w31, 2), 60.0)) == 2 and tf.width_changes(np.linspace(920.0, 1000.0, 600), 30.0) == [], 'seconds, not pictures; and a way so slow is not seen')
# two players who come together and go apart every 3 s: the window does not go wide and narrow with them
sway31 = [{0: [900.0 - s, 400.0, 1000.0 - s, 900.0], 1: [1000.0 + s, 400.0, 1100.0 + s, 900.0], 7: list(FAR7)} for s in (225.0 + 225.0 * np.sin(2.0 * np.pi * np.arange(600) / 90.0))]
prices31, sizes31 = tf.C_SIZE, []
for tf.C_SIZE in (0.0, prices31):
    sizes31.append(len(tf.width_changes(tf.play_window(None, sway31, [], far=(7,))[1], 30.0)))
check(sizes31[0] >= 6 and sizes31[1] <= 2, ('one change in 10 s', sizes31))
# ... but the price has a cap: when the ball flies to and fro for 2 s and then the play is quiet for 11 s, the window gets narrower for that time, and the picture larger. (A price of 32 kept it
# at the widest one from the start to the end.) A quiet time of 5 s is not worth two changes
def gusts31(quiet, price):
    n_g = 60 + 2 * (quiet + 60)
    b_g = np.array([960.0 + (580.0 * math.sin(2.0 * math.pi * (q % (quiet + 60)) / 20.0) if q % (quiet + 60) < 60 else 0.0) for q in range(n_g)])
    was, tf.C_SIZE = tf.C_SIZE, price
    try:
        w_g = tf.play_window(b_g, still(n_g, p0=(900.0, 400.0, 1000.0, 900.0), p7=FAR7), [], far=(7,))[1]
    finally:
        tf.C_SIZE = was
    return len(tf.width_changes(w_g, 30.0)), w_g[60 + quiet // 2], w_g[30]
g31 = [gusts31(330, tf.C_SIZE), gusts31(150, tf.C_SIZE), gusts31(330, 32.0)]
check(g31[0][1] < 1000.0 and g31[0][2] > 1150.0 and g31[1][0] == 0 and g31[1][1] > 1150.0 and g31[2][1] > 1150.0, ('the cap', g31))
# the smallest price that is enough: with one change in 10 s allowed the window still goes wide for the last two seconds; the whole price takes that too
pairs31 = [{0: [500.0 - s, 400.0, 600.0 - s, 900.0], 1: [900.0 + s, 400.0, 1000.0 + s, 900.0], 7: list(FAR7)} for s in (200.0 if q % 300 >= 240 else 0.0 for q in range(600))]
tries31, small31 = tf.SIZE_TRIES, []
for tf.SIZE_TRIES in (0, tries31):
    small31.append(tf.play_window(None, pairs31, [], far=(7,))[1])
tf.SIZE_TRIES = tries31
check([len(tf.width_changes(w, 30.0)) for w in small31] == [0, 1] and small31[0][590] < 930.0 and small31[1][590] > 990.0, ('the smallest price', [w[590] for w in small31]))
# a plan that has few changes is not made again
solves31, solve31 = [], tf._solve_play
tf._solve_play = lambda *a: solves31.append(a[7:8]) or solve31(*a)
try:
    tf.play_window(None, pair31, [], far=(7,))
finally:
    tf._solve_play = solve31
check(solves31 and all(more == (0.0,) for more in solves31), solves31)
check((tf.W_HERE, tf.W_LONE, tf.W_FAR, tf.FAR_REACH, tf.SIZE_EACH_S, tf.SIZE_LEAST, tf.SIZE_SPEED, tf.SIZE_REST_S, tf.C_SIZE, tf.SIZE_TRIES) == (3.0, 1.0, 5.0, 0.5, 10.0, 15.0, 6.0, 0.3, 5.6, 4), 'the numbers: measured on eight clips of a low camera')

# --- "outside the film" hides nothing that is in the film. The player at the left is not tracked from 2.8 to 4.2 s; a hit is heard at 3.5 s and nobody who is seen swings. Only when the box that was
# seen last touches the side of the film can the hit be outside it. A little further inside, the track has a gap: the hit is where the player was, in the film. Further than that nothing is known
gap33 = lambda x, back=None: [{1: list(RIGHT), 7: list(FAR7)} | ({0: [x, 500.0, x + 200.0, 1000.0]} if q < 85 else {0: [x if back is None else back, 500.0, (x if back is None else back) + 200.0, 1000.0]} if q > 125 else {}) for q in range(240)]
ball33 = lambda *runs: (lambda b: [b.__setitem__(slice(a, a + len(xs)), xs) for a, xs in runs] and b)(np.full(240, np.nan))
heard33 = {105: {1: 0.2 * S, 7: 0.2 * S}}
hits33 = lambda frames, ball=None, flights=(), far=(7,): [(h['f'], h['lo'], h['hi'], h['way'], tf.beside_film(h)) for h in tf.known_play(ball, frames, list(flights), heard=heard33, far=far, last=200)['hits'] if h['pid'] is None]
mirror33 = lambda frames: [{k: [1920.0 - b[2], b[1], 1920.0 - b[0], b[3]] for k, b in m.items()} for m in frames]
out33, in33 = [(105, 0.0, 160.0, 0.0, True)], lambda x: [(105, x, x + 200.0, x + 100.0, False)]
check([hits33(gap33(x)) for x in (-30.0, 0.0, 20.0, 21.0, 50.0, 60.0, 61.0, 100.0)] == [out33, out33, out33, in33(21.0), in33(50.0), in33(60.0), [], []], [hits33(gap33(x)) for x in (0.0, 20.0, 21.0, 50.0, 60.0, 61.0)])
check([hits33(mirror33(gap33(x))) for x in (20.0, 21.0, 61.0)] == [[(105, 1760.0, 1920.0, 1920.0, True)], [(105, 1699.0, 1899.0, 1799.0, False)], []], [hits33(mirror33(gap33(x))) for x in (20.0, 21.0, 61.0)])
check([hits33(gap33(x, back)) for x, back in ((300.0, 0.0), (0.0, 300.0), (30.0, 0.0), (0.0, 1720.0))] == [[], out33, in33(30.0), []], 'the box that was seen last says it, not the one after the gap; and two sides are none')
new33 = lambda x, first=None: [{k: b for k, b in m.items() if k != 0 or q > 125 or first is not None and q < 5} | ({0: [first, 500.0, first + 200.0, 1000.0]} if first is not None and q < 5 else {}) for q, m in enumerate(gap33(x))]
check([hits33(new33(0.0)), hits33(new33(0.0, 300.0))] == [[], []] and tf.known_play(None, new33(0.0), [], heard=heard33, far=(7,), last=200)['lost'] == [105], 'not seen before, or too long ago: nobody knows where that player is, the side where they come in later says nothing')
w33 = tf.plan_play(None, gap33(50.0), [], [], heard33, 30.0, view=920.0, far=(7,), serve_frame=30, dead_frame=200, note={})
check(w33[0][105] <= 51.0, ('the window has the place where the player was', w33[0][105]))
# a ball that is SEEN in the film at that moment decides: nobody is outside, wherever the player was
seen33 = lambda f, xs, x=0.0: hits33(gap33(x), ball33((f, xs)))
at33 = [260.0 + 35.0 * k for k in range(10)]
check([seen33(105, at33, x) for x in (0.0, 50.0)] == [[], []] and seen33(98, [150.0] * 4) == [] and seen33(107, [150.0] * 3) == [] and seen33(97, [150.0] * 4) == seen33(108, at33) == out33, 'from 0.13 s before the hit to 0.07 s after it')
check(seen33(105, [12.0] * 5) == out33, 'a ball at the very side of the picture is no sure place')
split33 = tf.known_play(ball33((95, [150.0] * 5), (111, [150.0] * 5)), gap33(0.0), [], heard=heard33, far=(7,), last=200)
check(np.isfinite(split33['ball'][95:116]).all() and np.isnan(split33['seen'][100:111]).all() and np.isfinite(split33['seen'][95:100]).all() and any(tf.beside_film(h) for h in split33['hits']), 'a gap that is only filled with a line is not seen: the ball went out there and came back')
# the same for a hit that is worked out from the flight before it, whose way goes out at the left
road33 = lambda frames, ball=None: [(h['f'], h['pid'], round(h['way']), tf.beside_film(h)) for h in tf.ball_road([to_left], frames, [], far=(7,), last=175, ball=ball)[1]]
way33 = road33(only_r)
check(len(way33) == 1 and way33[0][2] < 0 and way33[0][3], way33)
check(road33(only_r, ball33((74, [500.0, 480.0, 460.0]))) == [(way33[0][0], None, 460, False)] and road33(only_r, ball33((60, [500.0] * 9))) == way33, ('seen at the hit: there it is', road33(only_r, ball33((74, [500.0, 480.0, 460.0])))))
lost33 = lambda x, k=0, q1=60: [m | ({k: [x, 500.0, x + 200.0, 1000.0]} if q < q1 else {}) for q, m in enumerate(only_r)]
check([road33(lost33(x)) for x in (300.0, 21.0, 20.0)] == [[(way33[0][0], None, 400, False)], [(way33[0][0], None, 121, False)], way33], ('a gap in the track of the one who is missing: they are in the film', [road33(lost33(x)) for x in (300.0, 21.0, 20.0)]))
check(road33([a | b for a, b in zip(lost33(300.0), lost33(700.0, 3))]) == way33, 'two who are missing: nobody knows which')
check(road33(lost33(1540.0, 3, 74)) == road33([{(4 if k == 3 else k): b for k, b in m.items()} if q > 70 else m for q, m in enumerate(lost33(1540.0, 3, 72))]) == way33, 'somebody who is seen stands there now: a new number for one person')
new33 = lambda late, far=(7,): [(h['f'], h['pid'], round(h['way']), tf.beside_film(h)) for h in tf.ball_road([to_left], [{7: list(FAR7), **({3: [1540.0, 500.0, 1740.0, 1000.0]} if q <= 70 else {} if late is None else {late: [1540.0, 500.0, 1740.0, 1000.0]})} for q in range(180)], [], far=far, last=175)[1]]
check([new33(4), new33(None), new33(8, (7, 8))] == [way33, [(way33[0][0], None, 1640, False)], [(way33[0][0], None, 1640, False)]], ('the same place, another number: nobody is missing there. A far player is not that person', new33(4), new33(None), new33(8, (7, 8))))
# only a hit whose way leaves the picture is asked: one inside keeps the place that its flight gives. And a ball at the very side is no place
in_33 = lambda ball=None: [(h['f'], h['pid'], round(h['way'])) for h in tf.ball_road([flight(44, 900, 300, 56, 840, 430)], only_r, [], far=(7,), last=175, ball=ball)[1]]
check(len(in_33()) == 1 and in_33()[0][1] is None and 0 < in_33()[0][2] < 1000 and in_33(ball33((66, [1100.0] * 16))) == in_33(), ('a hit in the film', in_33(), in_33(ball33((66, [1100.0] * 16)))))
check(road33(only_r, ball33((70, [12.0] * 12))) == way33, road33(only_r, ball33((70, [12.0] * 12))))
# ... and the plan gives the places that are seen, not the gaps that are filled with a line
plan33 = lambda *runs: [(h['f'], h['pid'], round(h['way']), tf.beside_film(h)) for h in tf.known_play(ball33(*runs), only_r, [to_left], heard={}, far=(7,), last=175)['hits']]
check([plan33((72, [500.0, 480.0, 460.0, 440.0])), plan33((64, [560.0] * 6), (80, [440.0] * 6))] == [[(way33[0][0], None, 440, False)], way33], 'seen just before the hit; and seen before it and after it only')

# --- a high camera behind the court, 3840 columns, 60 pictures a second, two near and two far players in view: the rules for a low camera change nothing there. `was`: the left edge and
# the width at each 60th picture as the planner before those rules gave them (commit fc453bb)
NL32, NR32, F732, F832 = (1000, 1100, 1200, 1750), (2200, 1100, 2400, 1750), (1400, 520, 1520, 760), (2300, 520, 2420, 760)


def court32(a=NL32, b=NR32, c=F732, d=F832):
    return [{0: list(a), 1: list(b), 7: list(c), 8: list(d)} for _ in range(600)]


def ball32(*runs):
    out = np.full(600, np.nan)
    for a, z, x0, x1 in runs:
        out[a:z] = np.linspace(x0, x1, z - a)
    return out


def plan32(ball, frames, flights=(), **more):
    return tf.plan_play(ball, frames, list(flights), list(flights), **{**dict(fps=60.0, bfps=60.0, view=1840.0, far=(7, 8), width=3840.0, note={}), **more})


same32 = lambda plan, was: max(np.abs(np.array(plan)[:, ::60] - np.array(was)).max(1)) < 10.0
# 1. a winner goes wide past both near players: the window goes to that side
win32 = {'pts': [[120 + 2 * k, 2300.0 + 95.0 * k, 620.0 + 48.0 * k] for k in range(14)], 'body': 0.0}
got32 = plan32(None, court32(), [win32], dead_frame=200)
check(same32((got32[0][:181], got32[1][:181]), ([1440] * 4, [2400] * 4)) and same32((got32[0][540:], got32[1][540:]), ([900], [1845])) and got32[0][180] + got32[1][180] > 3835.0, ('the winner', got32[0][::60]))
got32 = plan32(None, court32(a=(600, 1100, 800, 1750), b=(1400, 1100, 1600, 1750)), [win32], dead_frame=200)
check(same32((got32[0][:181], got32[1][:181]), ([1400, 1400, 1400, 1438], [2400] * 4)) and same32((got32[0][540:], got32[1][540:]), ([500], [1842])) and max((got32[0] + got32[1])[150:200]) > 3835.0, ('the winner, both players at the left', got32[0][::60]))
# ... also when it is seen last at the middle of the court, only a little past the closest player (48 columns from a box of 200): it flies away behind them, and nobody stops it
for x32, step32, right32 in ((1300.0, 96.0, 2200), (1700.0, 66.0, 2300)):
    fast32 = {'pts': [[120 + 2 * k, x32 + step32 * k, 620.0 + 18.0 * k] for k in range(14)], 'body': 0.0}
    got32 = plan32(None, court32(a=(800, 1100, 1000, 1750), b=(right32, 1100, right32 + 200, 1750)), [fast32], dead_frame=550)
    check(max((got32[0] + got32[1])[150:200]) > 3835.0, ('a fast winner', got32[0][150:200:10] + got32[1][150:200:10]))
    check(all(got32[0][q] <= 801.0 and got32[0][q] + got32[1][q] >= right32 + 199.0 for q in range(260, 550)), ('... and when nobody sees the ball any more the window has both near players: they fit in it', got32[0][240:540:60]))
# 2. after the end of the point: the same when nobody sees the ball. When it rolls away the window went with it to the empty left side; now it stays with the two players
pair32 = court32(a=(1600, 1100, 1800, 1750), b=(2800, 1100, 3000, 1750))
check(same32(plan32(ball32((100, 300, 2400, 2400)), pair32, dead_frame=300), ([1260] * 10, [1840] * 10)), 'the end of the point')
got32 = plan32(ball32((100, 300, 2400, 2400), (330, 580, 2400, 200)), pair32, dead_frame=300)
check(same32(got32, ([1260] * 10, [1840] * 10)), ('it differs, and that is better: the older plan stood at 134..2529 at the end, with half of the scene empty', got32[0][::60]))
# 3. a far player hits: the same when that player is in the window already. When not, the older plan did not show who hit
hit32 = {'pts': [[180 + k, 1460.0 + 20.0 * k, 600.0 + 10.0 * k] for k in range(12)], 'body': 0.0}
check(same32(plan32(None, court32(), [hit32]), ([660] * 10, [1840] * 10)), 'a far hit in the window')
aside32 = {'pts': [[180 + k, 2760.0 - 20.0 * k, 600.0 + 10.0 * k] for k in range(12)], 'body': 0.0}
got32 = plan32(None, court32(a=(300, 1100, 500, 1750), b=(700, 1100, 900, 1750), c=(2700, 520, 2820, 760), d=(1500, 520, 1620, 760)), [aside32], dead_frame=220)
check(got32[0][180] <= 701.0 and got32[0][180] + got32[1][180] >= 2819.0 and same32((got32[0][540:], got32[1][540:]), ([200], [1856])), ('it differs, and that is better: the far hitter at 2700..2820 is in the window, the older one ended at 1840 all the time', got32[0][::60]))
# 4. a far server, clearly chosen, and a serve time that is late: the hit of the near player is the return. When only the launch says far, and the near hit was seen, the near player serves
serve32 = court32(a=(300, 1100, 500, 1750), b=(2800, 1100, 3000, 1750), c=(1800, 520, 1920, 760))
back32 = {'pts': [[110 + k, 420.0 + 30.0 * k, 1400.0 - 25.0 * k] for k in range(12)], 'body': 0.0}
who32 = lambda near, far: [{'id': 0, 'x': 400.0, 'y': 1750.0, 'far': False, 'wrist_spd': near, 'box': [300, 1100, 500, 1750]}, {'id': 7, 'x': 1860.0, 'y': 760.0, 'far': True, 'wrist_spd': far, 'box': [1800, 520, 1920, 760]}]
was32 = ([200, 194, 186, 235, 291, 300, 300, 300, 300, 300], [2383, 2386, 2384, 2176, 1956, 1840, 1840, 1840, 1840, 1840])
got32 = plan32(None, serve32, [back32], serve_frame=120, players=who32(0.05, 0.25))
check(same32((got32[0][:61], got32[1][:61]), ([200, 201], [2399, 2399])) and all(got32[0][q] <= 1800.0 and got32[0][q] + got32[1][q] >= 1920.0 for q in range(121)), ('the far server keeps the serve', got32[0][::60], got32[1][::60]))
got32 = plan32(None, serve32, [back32], serve_frame=120, launch=(1860.0, 700.0), players=who32(0.1, 0.04))
check(not same32(got32, was32) and max(got32[0][:120]) < 1.0 and max(got32[1][:120]) < 1841.0, ('it differs, and that is better: the server is in the window with room, as large as it can be', got32[1][::60]))
# ... and a far server keeps the serve when a flight that comes near begins in front of them before that hit: an underhand serve is slow at the wrist, and its ball is seen first when it is on its way
from32 = court32(a=(300, 1100, 500, 1750), b=(3100, 1100, 3300, 1750), c=(2900, 520, 3020, 760), d=(1200, 520, 1320, 760))
slow32 = [{'id': 0, 'x': 400.0, 'y': 1750.0, 'far': False, 'wrist_spd': 0.15, 'box': [300, 1100, 500, 1750]}, {'id': 7, 'x': 2960.0, 'y': 760.0, 'far': True, 'wrist_spd': 0.05, 'box': [2900, 520, 3020, 760]}]
under32 = lambda f=80, x=2900.0, y=900.0, dy=35.0: {'pts': [[f + 2 * k, x - 150.0 * k, y + dy * k] for k in range(12)], 'body': 0.0}
serves32 = lambda *before: plan32(None, from32, [*before, back32], serve_frame=120, players=slow32, launch=(2900.0, 900.0))
got32 = serves32(under32())
check(got32[0][0] <= 2900.0 and got32[0][0] + got32[1][0] >= 3020.0 and all(got32[0][q] <= 2900.0 <= got32[0][q] + got32[1][q] for q in (0, 30, 60, 80)), ('the far server and their ball', got32[0][:120:30]))
keeps32 = lambda fl, f=55.0: tf._keeps_serve({'wrist_spd': 0.05, 'box': [1450.0, 260.0, 1510.0, 380.0]}, {'wrist_spd': 0.15}, {'f': f}, [{'pts': [[p[0], 0.5 * p[1], 0.5 * p[2]] for p in fl['pts']]}], 0.0, 0.0, 30.0, 60.0)
check(keeps32(under32()) is True and keeps32(under32(f=112)) is False and keeps32(under32(), f=101.0) is False and keeps32(under32(), f=99.0) is True, 'before that hit, and not long before it')
check([keeps32(under32(y=y)) for y in (998.0, 1002.0)] == [True, False] and [keeps32(under32(x=x)) for x in (3258.0, 3262.0, 2662.0, 2658.0)] == [True, False, True, False], 'it begins within one body height of the far server')
check([keeps32(under32(dy=dy)) for dy in (22.0, 21.0, -5.0)] == [True, False, False], 'and it comes near')
check([keeps32({'pts': [[80 + 2 * k, 2900.0 - 300.0 * k, 900.0 + 130.0 * k] for k in range(n)]}) for n in (3, 4)] == [False, True], 'three points are no flight')
# a true near serve still wins: the server bounces the ball beside them, and hits it
bounce32 = {'pts': [[60 + 2 * k, 420.0, 1300.0 + 30.0 * k] for k in range(12)], 'body': 0.0}
got32 = serves32(bounce32)
check(max(got32[0][:110]) < 1.0 and max(got32[1][:110]) < 1841.0, ('the near server', got32[0][:120:30], got32[1][:120:30]))
# 5. the size: a plan with one change in 10 s is the same. A rally with five has two now, and the window is within 110 columns (3%) of the older one; two players who sway make no more changes
check(same32(plan32(ball32((200, 500, 3300, 3300)), court32()), ([796, 911, 1025, 1188, 1300, 1300, 1300, 1300, 1157, 1000], [1840, 2057, 2277, 2400, 2400, 2400, 2400, 2400, 2400, 2400])), 'one change of the size; after the last sight of the ball both near players')
fly32 = lambda f0, x0, y0, f1, x1, y1: {**flight(f0, float(x0), float(y0), f1, float(x1), float(y1)), 'body': 0.0}
rally32 = [fly32(100, 1150, 1300, 140, 2340, 640), fly32(146, 2350, 640, 190, 2280, 1250), fly32(196, 2270, 1300, 240, 1470, 650), fly32(246, 1460, 640, 292, 1120, 1280), fly32(300, 1120, 1300, 344, 1460, 640), fly32(350, 1470, 640, 396, 2290, 1280), fly32(402, 2290, 1300, 450, 2350, 640)]
seen32 = ball32()
for fl32 in rally32:
    seen32[[p[0] for p in fl32['pts']]] = [p[1] for p in fl32['pts']]
loud32 = {q: {k: 0.2 if k == pid else 0.02 for k in (0, 1, 7, 8)} for q, pid in ((100, 0), (196, 1), (300, 0), (402, 1))}
all32 = [{'id': i, 'x': 0.5 * (b[0] + b[2]), 'y': 1.0 * b[3], 'far': i > 6, 'wrist_spd': 0.2 if i == 0 else 0.05, 'box': list(b)} for i, b in ((0, NL32), (1, NR32), (7, F732), (8, F832))]
got32 = plan32(seen32, court32(), rally32, heard=loud32, serve_frame=100, dead_frame=450, players=all32, launch=(1150.0, 1300.0))
was32 = np.array([[340, 340, 368, 491, 644, 725, 808, 829, 863, 868], [2262, 2348, 2378, 2217, 1997, 1922, 1840, 1884, 1850, 1840]])
in32 = ~np.isnan(seen32)
check(np.abs(np.array(got32)[:, ::60] - was32).max() < 110.0 and len(tf.width_changes(got32[1] * 0.5, 60.0)) <= 2 and (got32[0][in32] <= seen32[in32] + 1.0).all() and ((got32[0] + got32[1])[in32] >= seen32[in32] - 1.0).all(), ('a rally', got32[0][::60], got32[1][::60]))
sway32 = [{**m, 0: [1800 - 2 * s, 1100, 2000 - 2 * s, 1750], 1: [2000 + 2 * s, 1100, 2200 + 2 * s, 1750]} for m, s in zip(court32(), 225.0 + 225.0 * np.sin(2.0 * np.pi * np.arange(600) / 180.0))]
got32 = plan32(None, sway32)
check(len(tf.width_changes(got32[1] * 0.5, 60.0)) <= 1 and got32[1].mean() < 1.06 * 2067.0, ('it differs, and that is better: seven changes of the size in 10 s before, the picture 5% smaller for it', got32[1][::60]))

# 34. The ball of the next court. `ball_x` gives it no place; a clip with a sure way got it back from the flights, and it made hits. Now one rule (`_next_court`) says it for the places, the hits and the way.
S34 = line29(110, 900, 420, -25, 12, 14)            # a sure way of our own ball, at another moment
next34 = line29(60, 1710, 440, 10, -1, 14)          # high, flat, at the right side; it starts over player 1
know34 = lambda *fl, strong=(S34,), serve=5, boxes=only_r, **kw: tf.known_play(None, boxes, list(fl), heard={}, far=(7,), last=175, serve=serve, strong=strong, **kw)
has34 = lambda k, a=60, b=74: bool(np.isfinite(k['ball'][a:b]).any())
hit34 = lambda k, a=55, b=80: [h['pid'] for h in k['hits'] if a <= h['f'] <= b]
k34 = know34(next34)
check(np.isfinite(k34['ball'][112:120]).all() and not has34(k34) and hit34(k34) == [] and all(p[0] >= 110 for fl in k34['flights'] for p in fl['pts']), ('no place, no hit, no flight', k34['hits']))
check(hit34(know34(next34, strong=())) == [], 'nor a hit when there is no sure way')
at34 = np.full(180, np.nan); at34[60:74] = [p[1] for p in next34['pts']]
check(not has34(tf.known_play(at34, only_r, [next34], heard={}, far=(7,), last=175, serve=5)), 'nor the places of it in a ball that is given')
left34 = {**next34, 'pts': [[f, 1920.0 - x, y] for f, x, y in next34['pts']]}
k34 = know34(left34, boxes=still(180, p0=LEFT, p7=FAR7))
check(not has34(k34) and hit34(k34) == [], ('the same at the left side', k34['hits']))
# a ball that is only a little lower, less flat or less far to the side is ours: it keeps its place, and its hit
for x34, y34, dy34 in ((1710, 480, -1), (1710, 440, -7), (1600, 440, -1)):
    k34 = know34(line29(60, x34, y34, 10, dy34, 14))
    check(has34(k34) and 1 in hit34(k34), (x34, y34, dy34, k34['hits']))
check([tf._next_court([x, x], [y - d, y + d]) for x, y, d in ((1701, 459, 39), (1700, 459, 39), (1701, 460, 39), (1701, 459, 40), (219, 459, 39), (220, 459, 39))] == [True, False, False, False, True, False], 'the numbers of the rule')
# the sure way is the same ball, or goes on where the flight ends, or ends where it begins: then it is ours
for way34 in (line29(64, 1750, 436, 10, -1, 10), line29(74, 1850, 426, -2, 20, 12), line29(46, 1500, 285, 15, 12, 14)):
    check(has34(know34(next34, strong=(S34, way34)), 60, 63), ('a sure way has it', way34['pts'][0]))
# near the serve a flat high ball at the side is the serve; the frames are those of the clip, whatever the rate and the start of the ball file
check([has34(know34(next34, serve=s)) for s in (5, 7, 88, 89, None)] == [False, True, True, False, False], [has34(know34(next34, serve=s)) for s in (5, 7, 88, 89, None)])
fast34 = lambda fl: {**fl, 'pts': [[2 * f + 20, x, y] for f, x, y in fl['pts']]}
check([has34(know34(fast34(next34), strong=(fast34(S34),), serve=s, t0=10.0 + 1.0 / 3.0, bt0=10.0, bfps=60.0)) for s in (5, 7)] == [False, True], 'a ball file at 60 a second that starts 0.33 s before the clip')
# a flight of our ball that was cut in two: the flat part at the side stays ours, on both sides of the cut; not when the other part is far away or long ago
in34 = lambda f, x=1700, y=441: line29(f - 11, x - 440, y + 220, 40, -20, 12)
out34 = lambda f, x=1850, y=426: line29(f, x, y, -40, 20, 12)
for part34, ours34 in ((in34(58), True), (in34(48), False), (in34(58, x=1400), False), (out34(76), True), (out34(86), False), (out34(76, x=1500), False)):
    check((has34(know34(next34, part34), 62, 73)) is ours34, (part34['pts'][0], part34['pts'][-1], ours34))
check(not has34(know34(line29(60, 1710, 440, 10, -1, 7), line29(68, 1790, 432, 10, -1, 7)), 60, 75), 'two parts of the ball of the next court do not make each other ours')
# the window of the plan stays with our side: no place of that ball and no hit of it is in the plan
p34 = [tf.plan_play(None, only_r, fl, fl, strong=(S34,), **{**kw26, 'serve_frame': 5}) for fl in ([], [next34])]
check(np.abs(p34[0][0] - p34[1][0]).max() < 0.1, 'the same window with that ball and without it')

# 35. The hitter at the side of the film. The ball flies to a near player: that one stays in the window. A hit beyond the side: the window stands at that side until the ball is back.
#     All moments are those of a real reel, as made-up clips of one near player at the left (or two) and a far one.
only_l, two35 = still(180, p0=LEFT, p7=FAR7), still(180, p0=LEFT, p1=RIGHT, p7=FAR7)
know35 = lambda boxes, *fl, heard=None, serve=5, last=175, **kw: tf.known_play(None, boxes, list(fl), heard=heard or {}, far=(7,), last=last, serve=serve, **kw)
say35 = lambda k: [(h['f'], h['pid'], round(h['way']) if h.get('road') else None, tf.beside_film(h)) for h in k['hits']]
kw35 = dict(fps=30.0, view=920.0, far=(7,), serve_frame=5, dead_frame=170)
at_right35 = lambda p, a, b, most=0.0: all(1920.0 - p[0][q] - p[1][q] <= most + 1.0 for q in range(a, b))
flip35 = lambda fl: {**fl, 'pts': [[f, 1920.0 - x, y] for f, x, y in fl['pts']]}
goes35, back35 = line29(60, 1060, 293, 50, 12, 11), line29(80, 1650, 271, -54, -6, 8)          # it leaves at the right (at 67 it would be at 1420, at 77 outside), and comes back from there
k35 = know35(only_l, goes35, back35)
check(say35(k35) == [(76, None, 1920, True)] and (k35['hits'][0]['a'], k35['hits'][0]['b'], k35['hits'][0]['lo']) == (70, 80, 1760.0), ('out and back: the hit is where it came in', k35['hits']))
check(np.isfinite(k35['road'][71:75]).all() and np.nanmax(k35['road'][71:80]) <= 1920.0 and not (np.isfinite(k35['ball'][71:80])).any(), ('no straight line between the two sightings', k35['ball'][68:82], k35['road'][68:82]))
short35, seen35 = line29(79, 1690, 271, -54, -6, 8), np.full(180, np.nan)
for f, x, y in goes35['pts'] + short35['pts']:
    seen35[f] = x
l35 = tf.known_play(seen35, only_l, [goes35, short35], heard={}, far=(7,), last=175, serve=5)
check(not np.isfinite(l35['ball'][71:79]).any() and l35['ball'][70] == 1560.0 and l35['ball'][79] == 1690.0 and np.isfinite(tf._ball_wish(seen35, 30.0)[71:79]).all(), ('... also when it was away for so short a time that a line would join the two', l35['ball'][68:82]))
m35 = know35([{(1 if k == 0 else k): ([1920.0 - b[2], b[1], 1920.0 - b[0], b[3]] if k == 0 else b) for k, b in m.items()} for m in only_l], flip35(goes35), flip35(back35))
check(say35(m35) == [(76, None, 0, True)] and m35['hits'][0]['lo'] == 0.0, ('the same at the left side', m35['hits']))
check([(h['f'], h['a'], h['b']) for h in know35(only_l, goes35, back35, heard={74: {0: 0.1 * S}})['hits']] == [(74, 70, 80)], 'the sound before the return is the hit')
check([say35(know35(only_l, back35, heard={f: {0: 0.1 * S}}))[0][0] for f in (70, 66)] == [70, 66], '... also when nothing was seen of the ball before it')
slow35 = know35([m for m in only_l for _ in (0, 1)], goes35, back35, serve=10, last=350, t0=10.0, bt0=10.0, fps=60.0, bfps=30.0)
check([(h['f'], h['pid'], h['a'], h['b']) for h in slow35['hits']] == [(152, None, 140, 160)], ('at another rate, with another start', slow35['hits']))
p35 = tf.plan_play(None, only_l, [goes35, back35], [goes35, back35], **kw35)
check(limits_ok(p35) and at_right35(p35, 70, 78, 60.0) and at_right35(p35, 76, 78, 8.0) and at_right35(p35, 78, 128, 1.5) and p35[0][174] < 420.0 and np.diff(p35[0][100:]).min() >= -tf.PLAY_SPEED / 30.0 - 0.05, ('the window stands there from before the ball leaves; then nothing is seen any more, and it goes to the only near player who is in the picture', 1920.0 - p35[0][60:90] - p35[1][60:90]))
# nothing was seen when it left: the ball that comes from that side says where it was, and the window goes there in time
r35 = know35(only_l, back35)
check(say35(r35) == [(75, None, 1920, True)] and r35['hits'][0]['wait'] == 15 and r35['hits'][0]['b'] == 80, r35['hits'])
q35 = tf.plan_play(None, only_l, [back35], [back35], **kw35)
check(limits_ok(q35) and at_right35(q35, 50, 77), ('it waits at that side from long before', 1920.0 - q35[0][30:80:5] - q35[1][30:80:5]))
w35 = wishes_of(tf.play_window, None, only_l, r35['hits'], far=(7,))[0]
check(sorted(w35[round(tf.W_HOLD, 6)]) == list(range(15, 66)) and sorted(w35[round(tf.W_STAY, 6)]) == list(range(75, 136)) and w35[round(tf.W_HOLD, 6)][15] == [(1760.0, 1920.0)] and sorted(w35[round(tf.W_UNSEEN, 6)]) == list(range(66, 85)), ('it is asked for from `wait` on until `stay`, and dearer round the hit', {k: (min(v), max(v)) for k, v in w35.items()}))
# where no hit is beyond the side: before the serve; a player who stands on the way; a hit with the ball at the racket; a sound while the ball is in the film; a slow ball; both near players in the picture (the glass)
check(say35(know35(only_l, goes35, back35, serve=90)) == [], 'before the serve nobody plays the ball')
near35 = still(180, p0=LEFT, p1=(1700.0, 500.0, 1900.0, 1000.0), p7=FAR7)
check(not any(tf.beside_film(h) for h in know35(near35, goes35, back35)['hits']), 'somebody stands on the way: it is their ball')
alone35 = still(180, p1=(1700.0, 500.0, 1900.0, 1000.0), p7=FAR7)
check([(h['f'], h['pid']) for h in know35(alone35, goes35, back35)['hits']] == [(74, 1)] and know35(alone35, back35)['hits'] == [], '... also when nobody else is in the picture')
check(not any(tf.beside_film(h) for h in know35(only_l, line29(80, 1450, 271, -54, -6, 8), heard={80: {0: 0.1 * S}})['hits']) and any(tf.beside_film(h) for h in know35(only_l, line29(80, 1450, 271, -54, -6, 8))['hits']), 'a sound when it starts inside the film: it was hit there')
check(say35(know35(only_l, line29(80, 1650, 271, -10, -6, 8))) == [], 'a slow ball says nothing about the side')
glass35 = know35(two35, line29(60, 800, 600, -50, 10, 9), line29(84, 20, 700, 45, -8, 8), heard={})
check(not any(tf.beside_film(h) for h in glass35['hits']), ('both near players are in the picture: nobody is outside', glass35['hits']))
far_l35 = still(180, p0=(900.0, 500.0, 1050.0, 1000.0), p1=RIGHT, p7=FAR7)
glass35 = know35(far_l35, line29(60, 800, 600, -70, 10, 9), line29(84, 20, 700, 45, -8, 8))
check(not any(tf.beside_film(h) for h in glass35['hits']) and glass35['road'][76] == 0.0, ('... it came back from the glass: the ball was at that side', glass35['road'][68:86]))
# a wrist alone is no hit so soon after the ball went over the side; with the ball at it, or later, it is
walk35 = lambda f, **kw: [h['f'] for h in know35(only_l, goes35, back35, heard={f: {0: 2.7 * S}}, **kw)['hits'] if h['pid'] == 0]
check(walk35(100) == [] and walk35(125) == [125], (walk35(100), walk35(125)))

# the ball bounces and goes on to the other side: the last way counts, and the ball flies to the player who is there. The window has that player and does not stand between the two
bounce35 = {'pts': [[60 + k, 1062.0 - 9.0 * k, 300.0 + 28.0 * k] for k in range(11)] + [[70 + k, 972.0 + 30.0 * k, 580.0 + (4.0 if k % 2 else 0.0) - 14.0 * k] for k in range(1, 8)], 'body': 0.0}
f35 = know35(two35, bounce35)
check([(h['pid'], h.get('hold')) for h in f35['hits']][:1] and f35['hits'][0]['pid'] == 1 and f35['hits'][0]['hold'][0] <= 70 <= f35['hits'][0]['hold'][1], ('to the player at the right', f35['hits']))
check(say35(know35(only_r, bounce35))[0][1] == 1, 'the way before the bounce would say: to nobody, in the middle')
g35 = tf.plan_play(None, two35, [bounce35], [bounce35], **kw35)
check(limits_ok(g35) and all(shows26(g35, q, 1500.0, 1700.0) for q in range(*f35['hits'][0]['hold'])), ('from the turn of the ball until it is on its way back', g35[0][55:110:5]))
hold35 = {'f': 90, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': tf.W_UNSEEN, 'road': True, 'way': 1600.0, 'hold': (50, 95)}
wh35 = [wishes_of(tf.play_window, ball35, two35, [hold35], far=(7,))[0].get(round(tf.W_HOLD, 6), {}) for ball35 in (None, np.full(180, 490.0), np.full(180, 300.0))]
check(sorted(wh35[0]) == list(range(50, 96)) and [w[60] for w in wh35] == [[(1500.0, 1700.0)], [(1500.0, 1650.0)], [(1500.0, 1650.0)]], ('the whole player; the ball has its place too when a quarter of the player is enough for that, else three quarters of the player', [w[60] for w in wh35]))

# whose sound it is, when no hit is known: the fastest near wrist, with the ball near that player or nowhere. It is asked for, by the plan and by the check
ask35 = lambda speeds, ball=None, hits=(), theirs=(), last=None: tf._asked({75: {k: v * S for k, v in speeds.items()}}, two35, list(hits), np.full(180, np.nan if ball is None else ball), {f: 7 for f in theirs}, {7}, 30.0, last)[0]
known35 = lambda f: {'f': f, 'pid': 0, 'ball': 200.0}
check(ask35({0: 0.3, 1: 1.4, 7: 0.5}) == {75: 1} and ask35({0: 0.3, 1: 1.0}) == {} and ask35({1: 1.4, 7: 1.0}) == {}, 'a clear swing, and no far player nearly as fast')
check(ask35({1: 1.4}, ball=1300.0) == {75: 1} and ask35({1: 1.4}, ball=1200.0) == {}, 'the ball near that player')
check(ask35({1: 1.4}, hits=[known35(40)]) == ask35({1: 1.4}, hits=[known35(110)]) == {} and ask35({1: 1.4}, hits=[known35(38)]) == {75: 1} and ask35({1: 1.4}, theirs=(75,)) == ask35({1: 1.4}, last=70) == {}, 'not so near to a known hit, not the sound of a far player, not after the end')
wa35 = [wishes_of(tf.play_window, None, two35, [], far=(7,), asks=a)[0].get(round(tf.W_SWING, 6), {}) for a in ({75: (1,)}, None)]
check(sorted(wa35[0]) == list(range(72, 79)) and wa35[1] == {}, 'the plan asks for them')
# a hit outside the film that a sound alone shows needs a track that ended at that side just before: 1.5 s is fresh, 1.6 s is not
ends35 = lambda end: tf.known_play(None, [({0: [0.0, 500.0, 200.0, 1000.0]} if q < end else {}) | {1: list(RIGHT), 7: list(FAR7)} for q in range(150)], [], heard={100: {1: 0.3 * S, 7: 0.1 * S}}, far=(7,))
check([([h['f'] for h in ends35(e)['hits']], ends35(e)['lost']) for e in (90, 57, 52)] == [([100], []), ([100], []), ([], [100])], [(ends35(e)['hits'], ends35(e)['lost']) for e in (90, 57, 52)])
check((tf.SIDE_REACH_S, tf.SIDE_FRESH_S, tf.SURE_SWING, tf.W_HOLD) == (0.5, 1.5, 1.1, 6.0), 'the numbers of the side: measured on 24 rallies of three films')

# 36. The window that moved with no sign (class 1), the play that goes on after the job's end of the point (class 2), and the side of the film that was left before the ball was back (class 3).
# a long smooth way needs no sure sighting: each has `LONG_LOW`, some have `LONG_TOP`, and it is seen for `LONG_LEAST_S`
weak36 = lambda n=20, v=130.0, at={}, x=300.0, y=700.0: {q: (x + 40.0 * q, y, at.get(q, v)) for q in range(n)}
long36 = lambda way, fps=30.0, **k: [[p[0] for p in w['pts']] for w in tf.strong_ways(cand29([way], **k), fps) if not w.get('short')]
check(long36(weak36()) == [list(range(20))] and long36(weak36(v=115.0)) == [] and long36(weak36(11)) == [] and long36(weak36(12)) == [list(range(12))], ('long, smooth and not sure', long36(weak36()), long36(weak36(12))))
check([len(long36(weak36(12, 60.0, {q: 130.0 for q in range(4, 4 + k)}))) for k in (5, 6)] == [0, 1] and long36(weak36(12, 45.0, {q: 130.0 for q in range(4, 10)})) == [], 'half of the shortest one is a little better, and none is under the lowest score')
check([len(long36(weak36(k), 60.0)) for k in (22, 23)] == [0, 1], 'a time, not a number of pictures')
hand36 = {q: (x, 700.0, 130.0) for q, x in enumerate(np.cumsum([300.0, 3.0, 5.0, 8.0, 13.0, 20.0, 30.0] + [45.0] * 16))}
check(long36(hand36)[0] == list(range(1, 23)), ('it begins where the ball is fast, not in the hand before it', long36(hand36)))
check(long36(weak36(20, 130.0, {q: 60.0 for q in range(6)})) == [list(range(20))], 'also back in time from the first step that is seen better')
# where both kinds see one ball they are one way; where they do not agree the sure one stays
both36 = tf.strong_ways(cand29([weak36(20, 130.0, {q: 230.0 for q in range(6, 12)})]), 30.0)
check([[p[0] for p in w['pts']] for w in both36] == [list(range(20))], ('one ball, one way', both36))
sure36 = {q: (1700.0 - 45.0 * q, 300.0, 230.0) for q in range(3, 11)}
two36 = tf.strong_ways(cand29([weak36(), sure36]), 30.0)
check([[p[0] for p in w['pts']] for w in two36] == [list(range(3, 11))] and two36[0]['pts'][0][1] == 1565.0, ('the sure way has the ball elsewhere', two36))
# a long way says what the first kind saw of it (`firm`). One of which that kind saw nothing, or only a hand, has the ball in its own pictures, but it does not say that another flight of the clip is the ball
check([w.get('firm') for w in (*tf.strong_ways(cand29([weak36()]), 30.0), *both36, *two36)] == [(0, -1), (6, 11), None], ('what the first kind saw', both36))
here36, else36 = line29(110, 900, 420, -25, 12, 14), line29(60, 1710, 480, 10, -1, 14)
def firm36(*firm, boxes=only_r):
    k = tf.known_play(None, boxes, [else36], heard={}, far=(7,), last=175, serve=5, strong=[{**here36, **({'firm': firm} if firm else {})}])
    return [bool(np.isfinite(k['ball'][a:b]).all()) for a, b in ((62, 72), (112, 122))]


check([firm36(), firm36(0, -1), firm36(110, 113), firm36(110, 110)] == [[True, True], [False, True], [True, True], [False, True]], (firm36(), firm36(0, -1), firm36(110, 113), firm36(110, 110)))
hand_box36 = still(180, p1=RIGHT, p7=FAR7, p0=(830, 380, 930, 480))
check([firm36(110, 113, boxes=hand_box36), firm36(118, 122, boxes=hand_box36)] == [[False, True], [True, True]], ('the first kind saw it only at a player', firm36(110, 113, boxes=hand_box36), firm36(118, 122, boxes=hand_box36)))
check(tf._clean_flights([{**here36, 'firm': (0, -1)}, here36], 0.5)[0]['firm'] == (0, -1) and 'firm' not in tf._clean_flights([here36])[0], 'it stays with the flight')
# all flights that see the ball of one sure way are one flight; the one that is elsewhere stays what it is
way36 = {'pts': [[f, 300.0 + 40.0 * (f - 40), 500.0] for f in range(40, 61)], 'body': 0.0}
part36 = lambda a, b, off=0.0: {'pts': [[f, 300.0 + 40.0 * (f - 40) + off, 500.0] for f in range(a, b)], 'body': 0.0}
got36 = tf._with_strong([part36(40, 45), part36(52, 58)], [way36], 30.0)
check([[p[0] for p in q['pts']] for q in got36] == [list(range(40, 61))], ('two old parts of one ball', [[p[0] for p in q['pts']] for q in got36]))
check(tf._in_common(part36(40, 45), way36) == 5 and tf._in_common(part36(40, 45, 400.0), way36) == 0 and tf._in_common(part36(59, 63), way36) == 2, 'the same place in the same picture')

# the ball can turn at the side between two sightings that follow each other (0.07 s and less); no other two so near say that it was away
in36 = {'pts': [[60 + k, 480.0 - 45.0 * k, 300.0 + 10.0 * k] for k in range(11)], 'body': 0.0}
out36 = {'pts': [[72 + k, 45.0 + 45.0 * k, 405.0 - 8.0 * k] for k in range(11)], 'body': 0.0}
s36 = know35(only_r, in36, out36)
check([(h['pid'], h['way'] <= 0.0, tf.beside_film(h)) for h in s36['hits']][:1] == [(None, True, True)] and 69 <= s36['hits'][0]['f'] <= 73, ('at the left side and back at once', s36['hits']))
turns36 = lambda *w: [(t['side'], t['a'] is not None, t['b'] is not None) for t in tf.side_turns([[(f / 30.0, x, y) for f, x, y in q['pts']] for q in w], only_r, [], {7}, 30.0, 175)]
check((0.0, True, True) in turns36(in36, out36) and (0.0, True, True) not in turns36(in36, {'pts': [[71 + k, 50.0 - 4.0 * k, 405.0] for k in range(8)]}), (turns36(in36, out36), 'the second one does not come from that side'))
cut36 = [{**in36, 'pts': in36['pts'][:6]}, {**in36, 'pts': in36['pts'][6:]}]
check(turns36(*cut36) == turns36(in36) == [(0.0, True, False)], ('one flight in two parts goes over the side once', turns36(*cut36), turns36(in36)))
check(turns36(in36, {'pts': [[72 + k, 8.0, 405.0 + 15.0 * k] for k in range(8)]}) == [], ('seen again at the side at once, and nothing says that it came from there', turns36(in36, {'pts': [[72 + k, 8.0, 405.0 + 15.0 * k] for k in range(8)]})))

# nobody hits a ball twice: the end of a flight that a player hit is no hit while it goes away from them; it is one when the ball comes down at them again
ends36 = lambda *xs: [(h['f'], h['pid']) for h in tf.near_hits([{'pts': [[40 + k, x, 700.0 - 12.0 * k] for k, x in enumerate(xs)], 'body': 0.0}], only_l, far=(7,))]
away36, back36 = ends36(*np.linspace(310.0, 420.0, 14)), ends36(*[310.0 + 20.0 * k for k in range(7)], *[430.0 - 20.0 * k for k in range(1, 8)])
check(away36 == [(40, 0)] and (53, 0) in back36, ('it goes away; it comes back', away36, back36))
check((53, 0) in ends36(*[310.0] * 14), 'straight up and down again')

# a ball that is seen for the first time at the sound, on its way from the player who swings, is not elsewhere: they have just hit it
def struck36(f, x, y, dx, dy, at=60, n=12, fps=30.0):
    fl = line29(f, x, y, dx, dy, n)
    b = np.full(180, np.nan)
    b[f:f + n] = [p[1] for p in fl['pts']]
    return [h['f'] for h in tf.near_hits([fl], only_r, far=(7,), heard={at: {1: 3.0 * S}}, ball=b)]


check(struck36(58, 1290, 420, -100, -29) == [60] and struck36(64, 1290, 420, -100, -29) == [60], 'a serve: seen 210 columns from the player, 0.07 s before the sound; 0.13 s after it')
check([struck36(*v) for v in ((55, 1290, 420, -100, -29), (58, 1050, 420, -100, -29), (64, 1190, 420, 80, 10), (58, 1190, 420, 5, -29), (58, 1200, 200, -100, -29), (58, 1200, 420, -100, 120))] == [[]] * 6,
      'seen long before the sound; too far off; on its way to the player; hardly on its way; from above the head; from high above')

# the job's end of the point is a sign and no wall: the ball in flight, a sound or a proved hit less than `DEAD_S` after the sign before it, and the play goes on
facts36 = lambda flights=(), hits=(), seen=None, far_hits=(), asks=None, ball=None, road=None, flew=None, n=300: {'flights': list(flights), 'hits': list(hits), 'seen': np.full(n, np.nan) if seen is None else seen, 'far_hits': list(far_hits), 'asks': asks or {},
                                                                                                                  'ball': np.full(n, np.nan) if ball is None else ball, 'road': np.full(n, np.nan) if road is None else road, 'flew': flew or {}, 'glimpses': []}
two300 = [dict(two35[0]) for _ in range(300)]
until36 = lambda *fl, heard={}, last=100, **k: tf._live_until(facts36(fl, **k), {q: {p: x * S for p, x in v.items()} for q, v in heard.items()}, last, two300, {7}, 0.0, 0.0, 30.0, 30.0)
check(until36() == 100 and until36(line29(60, 300, 500, 30, 0)) == 100, 'no sign after it')
check(until36(line29(140, 300, 500, 30, 0)) == 147 and until36(line29(146, 300, 500, 30, 0)) == 100 and until36(line29(145, 300, 500, 30, 0)) == 152, 'the ball flies 1.5 s after it, or later')
check(until36(line29(120, 300, 500, 30, 0), line29(165, 300, 500, 30, 0)) == 172 and until36(line29(120, 300, 500, 30, 0), line29(165, 300, 500, 30, 0), line29(177, 300, 500, 30, 0), line29(190, 300, 500, 30, 0)) == 181,
      'each sign after the one before it, but never more than 3.0 s after the end that the job gives (frame 91)')
check(until36(line29(120, 300, 500, 22, 0)) == 127 and until36(line29(120, 300, 500, 21, 0)) == 100 and until36(line29(95, 300, 900, 3.5, 0, 200)) == 100, 'five heights of a far player a second (130 columns); a ball that rolls on the floor is dead')
check(until36({'pts': [[110 + k, 800.0 + 5.0 * k, 900.0 - 60.0 * (k % 5)] for k in range(31)], 'body': 0.0}) == 100, 'it bounces out on its spot')
check(until36({'pts': [[70 + k, 300.0 + 40.0 * min(k, 21), 500.0] for k in range(50)], 'body': 0.0}) == 100, 'a flight before the end that lies still after it: only the part after the end counts')
check([until36(heard={130: v}) for v in ({}, {0: 0.9}, {0: 1.0}, {7: 1.4}, {7: 1.5})] == [100, 100, 130, 100, 130], 'a sound with a real swing, a far one 1.5 times that; not a sound alone')
check(until36(heard={q: {0: 0.2} for q in range(110, 300, 40)}) == 100, 'sounds without a swing hold nothing open')
check(tf._live_until(facts36([line29(280, 300, 500, 30, 0)]), {}, 100, two300, {7}, 1.0, 0.0, 30.0, 60.0) == 114, 'the times of both files')
live36 = [know35(only_l, line29(60, 1060, 293, 10, 12, 11), line29(f, 1000, 300, -40, 14, 9), last=100) for f in (120, 160)]
check([(k['live'], k['dead']) for k in live36] == [(128, 173), (100, 145)] and know35(only_l, last=None)['live'] == 179, [(k['live'], k['dead']) for k in live36])

# a last hit that is only worked out, just before the end of the point, was no hit: the point ended because nobody played that ball
def plays36(live=100, heard=(), seen=None, **more):
    f = facts36(hits=[{'f': 50, 'pid': 1, 'ball': 5.0}, {'f': 90, 'pid': 0, 'ball': None, 'road': True, **more}], road=np.full(300, 300.0), seen=seen)
    tf._nobody_plays(f, {q: {} for q in heard}, live, 30.0)
    return len(f['hits']), int(np.isfinite(f['road']).sum())


after36, before36 = np.full(300, np.nan), np.full(300, np.nan)
after36[95], before36[70] = 400.0, 400.0
check(plays36() == (1, 1) and plays36(seen=before36) == (1, 71), ('no hit, and no way to it', plays36(), plays36(seen=before36)))
check([plays36(**k)[0] for k in (dict(live=107), dict(live=108), dict(heard=[91]), dict(heard=[95]), dict(heard=[105]), dict(past=True), dict(turn={'side': 0.0}), dict(road=False), dict(seen=after36))] == [1, 2, 2, 2, 1, 2, 2, 2, 2],
      'the point goes on long enough; a sound at it or after it; the place of a winner; a turn beyond the side; proved by the ball; the ball seen after it')

# after a hit beyond a side the window stands there until the ball is seen again inside the film and going away, or a hit is proved elsewhere; and for `STAY_MOST_S` at most: then nobody knows any more
side36 = {'f': 60, 'pid': None, 'lo': 0.0, 'hi': 160.0, 'ball': None, 'w': tf.W_UNSEEN, 'road': True, 'way': -30.0}
stay36 = lambda hits=(), heard=(), hit=side36, **k: tf._stay(hit, facts36(hits=[hit, *hits], **k), {q: {} for q in heard}, 30.0, 250)
def seen36(*at):
    a = np.full(300, np.nan)
    for q, x in at:
        a[q] = x
    return a


check(tf.beside_film(side36) and stay36() == 120, 'nothing is seen: for 2.0 s')
check(stay36(seen=seen36((100, 290.0))) == 100 and stay36(seen=seen36((100, 270.0))) == 120, 'the ball in the film, further from that side than a player reaches')
check(stay36(seen=seen36((100, 100.0), (103, 170.0))) == 103 and stay36(seen=seen36((100, 170.0), (103, 100.0))) == 120 and stay36(seen=seen36((100, 100.0), (103, 110.0))) == 120, 'the ball near that side: it goes away; it comes; it hardly moves')
check(stay36(seen=seen36((50, 900.0))) == 120, 'before the hit it says nothing')
right36 = {**side36, 'way': 1950.0, 'lo': 1760.0, 'hi': 1920.0}
check(stay36(hit=right36, seen=seen36((100, 1630.0))) == 100 and stay36(hit=right36, seen=seen36((100, 1650.0))) == 120, 'the right side')
there36 = [stay36(**k) for k in (dict(hits=[{'f': 120, 'pid': 0, 'ball': 5.0}]), dict(asks={120: 1}), dict(far_hits=[(120, 7)]), dict(hits=[{'f': 120, 'pid': 0, 'road': True}]), dict(hits=[{'f': 120, 'pid': 0, 'road': True}], heard=[120]), dict(hits=[{'f': 70, 'pid': 0, 'ball': 5.0}]))]
check(there36 == [102, 102, 102, 120, 102, 60], ('0.6 s before a hit that is proved elsewhere', there36))

# the near player to whom the ball flew last: where it goes, not where it was seen; from the far side only
flew36 = lambda *fl, frames=two35, far_hits=(), last=175: tf._flown_to(facts36(fl, far_hits=far_hits), frames, (7,), 0.0, 0.0, 30.0, 30.0, last)
down36 = lambda x, dx: line29(60, x, 300, dx, 15, 10)
check(flew36(down36(1000, 30)) == {69: 1} and flew36(down36(900, -30)) == {69: 0} and flew36(down36(960, 0)) == {}, ('to the right, to the left, to nobody', flew36(down36(1000, 30)), flew36(down36(900, -30)), flew36(down36(960, 0))))
check(flew36(down36(800, -70)) == {69: 0} and flew36(down36(1120, 70)) == {69: 1}, ('a fast ball to a side goes to the player at that side: it does not leave through the glass', flew36(down36(800, -70)), flew36(down36(1120, 70))))
check(flew36(line29(60, 1000, 700, 30, -40, 10)) == flew36(line29(60, 1000, 600, 30, 15, 10)) == {} and flew36(line29(60, 1000, 300, 30, 0, 10)) == {} and flew36(line29(60, 1000, 300, 30, 0, 10), far_hits=[(58, 7)]) == {69: 1} and flew36(down36(1000, 30), last=60) == {}, 'it goes up from the near side; it flies level and nobody says who hit it; after a far hit; after the end')

# what each frame has (`_blind`): the one rule of the plan and of the check
ball36 = np.full(300, np.nan); ball36[60:70] = 500.0
blind36 = lambda serve=30, last=250, heard=(), **k: tf._blind(facts36(**k), two300, {7}, 30.0, serve, last, {q: {} for q in heard})
runs36 = lambda known: [(int(v[0]), int(v[-1]), int(known[v[0]])) for v in np.split(np.arange(300), np.nonzero(np.diff(known))[0] + 1)]
check(runs36(blind36(ball=ball36)[0]) == [(0, 45, 2), (46, 59, 0), (60, 69, 2), (70, 250, 0), (251, 299, 3)] and runs36(blind36(road=ball36)[0]) == runs36(blind36(ball=ball36)[0]), ('the serve, the ball, the end', runs36(blind36(ball=ball36)[0])))
check(runs36(blind36(serve=None, ball=ball36)[0]) == [(0, 69, 2), (70, 250, 0), (251, 299, 3)] and runs36(blind36(serve=None)[0]) == [(0, 250, 2), (251, 299, 3)], 'nobody knows when the serve was: up to the first sign it is before the rally')
hits36 = [{'f': 100, 'pid': 0, 'ball': 5.0}, {'f': 160, 'pid': 1, 'road': True, 'hold': (130, 165)}, {**side36, 'f': 200, 'a': 185, 'b': 215, 'stay': 240}]
check(runs36(blind36(hits=hits36)[0]) == [(0, 45, 2), (46, 90, 0), (91, 109, 2), (110, 129, 0), (130, 169, 2), (170, 184, 0), (185, 215, 2), (216, 250, 0), (251, 299, 3)], ('a hit, the ball that flies to a player, a side', runs36(blind36(hits=hits36)[0])))
check(runs36(blind36(far_hits=[(100, 7)], asks={150: 1})[0]) == [(0, 45, 2), (46, 90, 0), (91, 109, 1), (110, 140, 0), (141, 159, 2), (160, 250, 0), (251, 299, 3)], 'a far hit says little, a near player who swings says enough')
keep36 = lambda **k: blind36(**k)[1]
runsof36 = lambda v: [(i, v[i]) for i in range(300) if i == 0 or v[i] != v[i - 1]]
check(runsof36(keep36(flew={80: 1}, hits=[{'f': 100, 'pid': 1, 'road': True}])) == [(0, ()), (80, (1,))] and runsof36(keep36(flew={80: 1}, hits=[{'f': 100, 'pid': 1, 'road': True}], heard=[100])) == [(0, ()), (80, (1,)), (100, ())]
      and runsof36(keep36(flew={80: 1}, hits=[{'f': 100, 'pid': 1, 'ball': 5.0}])) == [(0, ()), (80, (1,)), (100, ())] and runsof36(keep36(flew={80: 1, 200: 0}, asks={100: 1})) == [(0, ()), (80, (1,)), (100, ()), (200, (0,))], 'the player to whom it flew, until they hit it for sure')

# the wishes while nobody knows where the ball is: the player to whom it flew, and nobody else; no run, no stir, not the one who hits next
known36 = np.full(180, tf.KNOWN); known36[60:120] = 0
kept36 = [(1,)] * 180
wish36 = lambda frames, hits=(), known=known36, keep=kept36, **k: wishes_of(tf.play_window, None, frames, list(hits), far=(7,), known=known, keep=keep, **k)
of36 = lambda by, w: sorted(by.get(round(w, 6), {}))
w36, _, _ = wish36(two35)
check(of36(w36, tf.W_KEEP) == list(range(60, 120)) and w36[tf.W_KEEP][60] == [(1500.0, 1700.0)] and [q for q in of36(w36, tf.W_FOCUS) if 60 <= q < 120] == [], ('the whole player, and no closest one', w36.get(tf.W_KEEP)))
near36 = still(180, p0=(700.0, 500.0, 900.0, 1000.0), p1=(1300.0, 500.0, 1500.0, 1000.0), p7=FAR7)
check([q for q in of36(wish36(near36)[0], tf.W_BOTH) if 60 <= q < 120] == [] and len(of36(wish36(near36, known=None)[0], tf.W_BOTH)) == 180, 'not both near players')
lone36 = [q for q in of36(wish36(only_l, keep=[()] * 180)[0], tf.W_LONE) if 60 <= q < 120]
check(lone36 == [] and len(of36(wish36(only_l, known=None, keep=None)[0], tf.W_LONE)) == 180, ('not the only one in the picture', lone36))
stir36 = [{**hit(90, 0, LEFT, None), 'w': 1.0}]
check(tf.W_STIR == tf.W_KEEP and [w for w in wish36(two35, keep=[()] * 180, stirs=stir36)[0].get(tf.W_STIR, {})] == [] and 90 in wish36(two35, known=None, keep=None, stirs=stir36)[0][tf.W_STIR], 'no stir')
runs_out36 = [{0: list(LEFT), 1: [min(1500.0 + 14.0 * max(0, q - 60), 1870.0), 500.0, min(1700.0 + 14.0 * max(0, q - 60), 2000.0), 1000.0], 7: list(FAR7)} for q in range(180)]
run36 = lambda keep: [q for q in of36(wish36(runs_out36, keep=keep, last=170)[0], tf.W_RUN) if 60 <= q < 120]
check(run36([()] * 180) == [] and run36([(1,)] * 180) != [] and [q for q in of36(wish36(runs_out36, known=None, keep=None, last=170)[0], tf.W_RUN) if 60 <= q < 120] == run36([(1,)] * 180), ('a run of the player to whom the ball flew, and no other run', run36([(1,)] * 180)))
# the side of a hit beyond the film: wished for until `stay`, and the near player who can be seen waits
waits36 = lambda stay, frames=only_r: wish36(frames, [{**side36, 'a': 50, 'b': 70, 'stay': stay}], None, None)[0]
check(of36(waits36(120), tf.W_STAY) == list(range(60, 121)) and of36(waits36(80), tf.W_STAY) == list(range(60, 81)) and waits36(120)[tf.W_STAY][100] == [(0.0, 160.0)], ('until the ball is back', of36(waits36(120), tf.W_STAY)))
check(not {*range(60, 121)} & {*of36(waits36(120), tf.W_LONE), *(q for q, v in waits36(120)[tf.W_FOCUS].items() if v != [(0.0, 160.0)]), *of36(waits36(120, near36), tf.W_BOTH)} and {*range(121, 180)} <= {*of36(waits36(120), tf.W_LONE)} & {*of36(waits36(120, near36), tf.W_BOTH)}, 'nobody in the picture pulls it back before that')
# the price of a way: high where nothing is known, also of the width, and nowhere else
solve36, prices36 = tf._solve_play, []
tf._solve_play = lambda *a, **k: prices36.append(a[8]) or solve36(*a, **k)
try:
    tf.play_window(None, two35, [], far=(7,), known=np.where(np.arange(180) < 90, known36, tf.KNOWN_FAR), keep=kept36)
finally:
    tf._solve_play = solve36
check(sorted(set(np.nonzero(prices36[-1] == tf.C_STILL)[0])) == list(range(60, 180)) and set(np.unique(prices36[-1])) == {0.0, tf.C_STILL}, 'also at a far hit: blind is everything under `KNOWN`, here and in the check')
pull36 = [(q, 1500.0, 1700.0, 0.8) for q in range(60, 120)] + [(q, 100.0, 300.0, 9.0) for q in range(60)]
moved36 = [np.ptp(tf._solve_play(180, pull36, 30.0, 920.0, 1200.0, None, None, 0.0, v)[0]) for v in (None, np.where(known36 == 0, tf.C_STILL, 0.0))]
check(moved36[0] > 500.0 and moved36[1] < 0.3 * moved36[0], ('a weak wish does not pay that price', moved36))

# three moments of real reels as made-up clips. 1: a high ball comes down near player 1, then nothing is seen, and the partner runs to the other side: the window keeps player 1
part_runs36 = [{0: [max(0.0, 700.0 - 12.0 * max(0, q - 80)), 500.0, max(120.0, 900.0 - 12.0 * max(0, q - 80)), 1000.0], 1: list(RIGHT), 7: list(FAR7)} for q in range(180)]
lob36 = {'pts': [[50 + k, 1000.0 + 20.0 * k, 260.0 + 12.0 * k] for k in range(20)], 'body': 0.0}
p36 = tf.plan_play(None, part_runs36, [lob36], [lob36], **kw35)
check(limits_ok(p36) and all(shows26(p36, q, 1500.0, 1700.0) for q in range(75, 170)), ('the window keeps the player to whom the ball flew', p36[0][60:175:10]))
# 2: the job ends the point at frame 80, and the ball flies on to the left: the window goes with it; when no ball is seen after it the near players have it
on36 = [{'pts': [[60 + k, 1500.0 - 20.0 * k, 700.0 - 20.0 * k] for k in range(20)], 'body': 0.0}, {'pts': [[84 + k, 1020.0 - 45.0 * k, 320.0 + 20.0 * k] for k in range(16)], 'body': 0.0}]
q36 = tf.plan_play(None, two35, on36, on36, **{**kw35, 'dead_frame': 80})
check(limits_ok(q36) and all(shows26(q36, q, 1020.0 - 45.0 * (q - 84), 1020.0 - 45.0 * (q - 84)) for q in range(84, 100)) and shows26(q36, 104, 100.0, 300.0), ('the ball after the end of the point', q36[0][60:175:10]))
# 3: the ball went over the left side, was not seen again, and the near player who can be seen waits at the right: the window waits at the left, and leaves when the ball is back
gone36, home36 = [to_far, to_left], line29(130, 60, 400, 45, -8, 34)
def side_plan36(*fl):
    seen = seen36(*((f, x) for v in fl for f, x, _ in v['pts']))[:180]
    return tf.known_play(seen, only_r, list(fl), heard={}, far=(7,), last=175, serve=15), tf.plan_play(seen, only_r, list(fl), list(fl), **kw26)


r36 = [side_plan36(*gone36), side_plan36(*gone36, home36)]
check([[h['stay'] for h in k['hits'] if tf.beside_film(h)] for k, _ in r36] == [[137], [131]], ('until the ball is back, or for 2.0 s', [k['hits'] for k, _ in r36]))
check(all(limits_ok(p) and all(shows26(p, q, 0.0, 160.0) for q in range(78, 130)) for _, p in r36) and np.diff(r36[0][1][0][137:]).max() <= 400.0 / tf.BACK_S / 30.0 + 0.05 and r36[0][1][0][170] > 300.0 and all(shows26(r36[1][1], q, 60.0 + 45.0 * (q - 130), 60.0 + 45.0 * (q - 130)) for q in range(130, 158)) and r36[1][1][0][165] > 200.0,
      ('it waits at that side, and goes with the ball that came back; without it, slowly to the near player in the picture', [p[0][60:175:10] for _, p in r36]))
check((tf.LONG_LOW, tf.LONG_TOP, tf.LONG_LEAST_S, tf.LONG_POINTS, tf.LONG_TOPS, tf.DEAD_S, tf.W_KEEP, tf.C_STILL, tf.LEAD_S) == (50.0, 120.0, 0.36, 12, 6, 1.5, 3.0, 30.0, 1.2), 'measured on 24 rallies of three films')

# 37. After a review of the three jobs before this: a way that was only seen weakly, the end of the point, who swings, and the window when nothing says where the play is.
left37, two37 = still(300, p1=LEFT, p7=FAR7), still(300, p1=LEFT, p2=RIGHT, p7=FAR7)
fly37 = lambda f0, x0, y0, x1, y1, m=24: {'pts': [[f0 + k, x0 + (x1 - x0) * k / (m - 1), y0 + (y1 - y0) * k / (m - 1)] for k in range(m)], 'body': 0.0}
weak37 = lambda x, y, dx, dy, m=13, f0=120, k=30.0: tf.strong_ways(cand29([{f0 + q: (x + dx * q, y + dy * q, 130.0 if q % 2 == 0 else 60.0) for q in range(m)}], 300), k)
know37 = lambda boxes, fl=(), strong=(), heard=None, last=200, serve=10, ball=None: tf.known_play(ball, boxes, list(fl), heard=heard or {}, far=(7,), last=last, serve=serve, strong=strong)
plan37 = lambda boxes, fl=(), strong=(), **k: tf.plan_play(None, boxes, list(fl), list(fl), **{**dict(fps=30.0, view=920.0, far=(7,), serve_frame=10, dead_frame=200, strong=strong), **k})
# the ball of the next court, seen weakly (high, flat, at the side): it does not save the flight of that ball, moves no window, and takes no flight of our ball away
next37, ours37, court37 = weak37(1650.0, 440.0, 20.0, -1.5), fly37(120, 250, 600, 850, 260, 13), line29(120, 1650, 440, 20, -1.5, 13)
check(len(next37) == 1 and next37[0]['firm'] == (0, -1) and not next37[0].get('short') and not tf._seen_firmly(next37[0]) and tf._seen_firmly({'pts': []}) and tf._seen_firmly({'firm': (4, 4)}), ('a long way with no firm part', next37))
k37 = [know37(left37, fl, way) for fl, way in (([court37], ()), ([court37], next37), ([ours37], ()), ([ours37], next37))]
check([np.isnan(k['ball'][126]) for k in k37] == [True] * 4 and [[(h['f'], h['pid']) for h in k['hits']] for k in k37] == [[], [], [(120, 1)], [(120, 1)]] and [len(k['flights']) for k in k37] == [0, 0, 1, 1], ('it says nothing', [(k['ball'][126], k['hits']) for k in k37]))
p37 = [plan37(left37, [court37], way) for way in ((), next37)]
check(max(np.abs(a - b).max() for a, b in zip(*p37)) < 0.5, ('the window does not go there', p37[1][0][115:140:4]))
# a light that goes flat along the glass at one side; a ball falls, or crosses the picture
glass37 = [weak37(*v) for v in ((1550.0, 550.0, 22.0, -2.0), (1550.0, 550.0, 22.0, -9.0), (1150.0, 550.0, 40.0, -2.0), (300.0, 550.0, -22.0, 2.0), (300.0, 550.0, 40.0, 2.0), (1420.0, 550.0, 25.0, -2.0), (500.0, 550.0, -25.0, 2.0))]
check([len(w) for w in glass37] == [1] * 7 and [tf._next_door(w[0], 10, 0.0, 0.0, 30.0, 30.0) for w in glass37] == [True, False, False, True, False, True, True], ('flat, and its middle in the outer quarter: also one that begins 20 columns outside it', [tf._next_door(w[0], 10, 0.0, 0.0, 30.0, 30.0) for w in glass37]))
check(np.isnan(know37(left37, strong=glass37[0])['ball']).all() and not np.isnan(know37(left37, strong=glass37[1])['ball'][120:133]).any() and np.abs(plan37(left37, strong=glass37[0])[0] - plan37(left37)[0]).max() < 0.5, 'no ball and no way of the window')
check(not tf._next_door(glass37[0][0], 118, 0.0, 0.0, 30.0, 30.0) and tf._next_door({'pts': [[260 + 2 * q, 1550.0 + 11.0 * q, 550.0] for q in range(24)]}, 10, 10.0, 8.0, 30.0, 60.0), 'not to be asked at the serve; the times of the ball file')
# only a way that was seen firmly keeps a flight of the next court or takes one away
firm37, begins37 = [{**next37[0], 'firm': (124, 130)}], line29(112, 1490, 452, 20, -1.5, 21)
check([f['pts'][0][0] for f in know37(left37, [begins37], firm37)['flights']] == [112] and know37(left37, [ours37], firm37)['hits'] == [], 'a firm way does both')

# ... and a weak way of our own ball that comes by there does not: it has its own places, not those of that flight after them
comes37 = [{'pts': [[108 + q, 1410.0 + 20.0 * q, 620.0 - 15.0 * q] for q in range(12)] + court37['pts'], 'body': 0.0, 'firm': (0, -1)}]
after37 = line29(120, 1650, 440, 11, -1.5, 22)
check(tf._next_court([p[1] for p in after37['pts']], [p[2] for p in after37['pts']]) and not tf._next_door(comes37[0], 10, 0.0, 0.0, 30.0, 30.0) and [f['pts'][-1][0] for f in know37(left37, [{**after37, 'pts': court37['pts'] + [[133 + q, 1893.0, 421.0 - q] for q in range(6)]}], comes37)['flights']] == [132], 'only a firm way says that a flight there is ours')
check(tf._next_door({'pts': [[100, 1400.0, 440.0]] + [[101 + q, 1800.0 + 5.0 * q, 440.0] for q in range(12)]}, 10, 0.0, 0.0, 30.0, 30.0), 'the test of the next court goes by the middle of the way')
# a shorter way that is seen weakly: it says where the ball is when nothing else does. It is no hit, and touches no flight
short37 = lambda f0=140, m=9, dx=-70.0, dy=45.0, v=130.0: tf.strong_ways(cand29([{f0 + q: (915.0 + dx * q, 400.0 + dy * q, v) for q in range(m)}], 300), 30.0)
check([(len(w), [v.get('short') for v in w]) for w in (short37(), short37(m=7), short37(dx=-50.0, dy=30.0), short37(v=115.0), short37(m=12))] == [(1, [True]), (0, []), (0, []), (0, []), (1, [None])], ('8 sightings, 0.3 of the picture, 6 better ones; from 0.36 s on it is a long one', [short37(), short37(m=7), short37(dx=-50.0, dy=30.0)]))
seen37 = np.full(300, np.nan); seen37[136:146] = np.linspace(1000.0, 920.0, 10)
few37 = tf.strong_ways(cand29([{140 + q: (915.0 - 70.0 * q, 400.0 + 45.0 * q, 130.0 if q in (3, 4) else 60.0) for q in range(9)}], 300), 30.0)
check(few37 == [], 'two better sightings are not enough')
g37 = [know37(two37, fl, short37(), ball=b) for fl, b in (((), None), ((fly37(136, 1000, 600, 920, 250, 10),), seen37))]
check([len(k['glimpses']) for k in g37] == [1, 0] and g37[0]['hits'] == [] and g37[0]['flights'] == [] and np.allclose(g37[0]['ball'][140:149], [915.0 - 70.0 * q for q in range(9)]) and np.isnan(g37[0]['ball'][149:]).all() and len(g37[1]['flights']) == 1 and g37[1]['ball'][144] != g37[0]['ball'][144], ('a place, no hit and no flight; and nothing where the ball is known', g37[0]['glimpses']))
fast37 = [{**short37()[0], 'pts': short37()[0]['pts'] + [[149, 60.0, 1000.0]]}, {**short37()[0], 'pts': short37()[0]['pts'][:7] + [[147, 60.0, 1000.0], [148, 50.0, 1050.0]]}]
check([len(v['pts']) for w in fast37 for v in tf._sure_ways([w], two37, {7}, 0.0, 0.0, 30.0, 30.0)] == [9] and tf._sure_ways([{k: v for k, v in fast37[0].items() if k != 'short'}], two37, {7}, 0.0, 0.0, 30.0, 30.0) == [], 'it loses its end from the step that is too fast, and 8 sightings must stay')
check('short' in tf._clean_flights(short37())[0] and g37[0]['flew'] == {148: 1} and g37[0]['keep'][160] == (1,), ('the ball flew to player 1', g37[0]['flew'], g37[0]['keep'][160]))
glim37 = plan37(two37, strong=short37())
check(all(glim37[0][q] <= 101.0 for q in range(150, 200)), ('the window has that player from then on', glim37[0][130:200:10]))
# two sure sightings that share one point are two ways (a bounce), and a long weak way does not stand beside a sure one that has the ball elsewhere for a few pictures
shared37 = tf.strong_ways(cand29([{q: (300.0 + 40.0 * q, 500.0 + 8.0 * q, 130.0) for q in range(20)} | {20: (1100.0, 660.0, 230.0)}, {20 + q: (1100.0 + 30.0 * q, 660.0 - 60.0 * q, 230.0) for q in range(1, 8)}]), 30.0)
check([(w['pts'][0][0], w['pts'][-1][0]) for w in shared37 if not w.get('short')] == [(0, 20), (20, 27)], ('one shared sighting: two ways', [(w['pts'][0], w['pts'][-1]) for w in shared37]))
apart37 = tf.strong_ways(cand29([{q: (300.0 + 40.0 * q, 500.0 + 8.0 * q, 130.0) for q in range(20)}, {17 + q: (1500.0 - 30.0 * q, 300.0 + 25.0 * q, 230.0) for q in range(8)}]), 30.0)
check([w['pts'][0][0] for w in apart37] == [17], ('three pictures at the same time are enough', [(w['pts'][0], w['pts'][-1]) for w in apart37]))
# one shared sighting with a weak way does not say that a flight is the ball
cross37 = [{'pts': [[100 + q, 400.0 + 40.0 * q, 700.0 - 10.0 * q] for q in range(20)], 'body': 0.0, 'firm': (0, -1)}]
v37 = know37(still(300, p7=FAR7), [fly37(98, 1100.0, 440.0, 460.0, 760.0, 25)], cross37)
at37 = {p[0]: p for p in fly37(98, 1100.0, 440.0, 460.0, 760.0, 25)['pts']}
check(tf._in_common({'pts': list(at37.values())}, cross37[0]) == 1 and len(v37['flights']) == 2 and np.isnan(v37['seen'][98]), ('that flight has no place of its own', v37['seen'][96:124]))

# the next court: a flight of that ball that began before ours ended is no part of ours
early37 = [{'pts': [[40 + q, 900.0 + 42.5 * q, 800.0 - 17.5 * q] for q in range(21)], 'body': 0.0}, {'pts': [[20 + q, 1710.0 + 10.0 * q, 440.0 - q] for q in range(14)], 'body': 0.0}]
check([[f['pts'][0][0] for f in tf._not_ours(early37[:1] + [{**early37[1], 'pts': [[p[0] + d, *p[1:]] for p in early37[1]['pts']]}], [], None, 0.0, 0.0, 30.0, 30.0)] for d in (0, 45)] == [[20], []], 'it goes on where ours ends, and later')
# a ball that comes back to the player who hit it is a second hit; one that goes off is not
long37 = lambda back: [(h['f'], h['pid']) for h in tf.near_hits([{'pts': [[50 + q, 298.0 + (30.0 * np.sin(np.pi * q / 22.0) if back else 1.5 * q), 600.0 + 8.0 * q] for q in range(20)], 'body': 0.0}], two37, far=(7,), heard={}, fps=30.0)]
check(long37(True) == [(50, 1), (69, 1)] and long37(False) == [(50, 1)], ('it comes back; it goes off', long37(True), long37(False)))
# a turn beyond the right side: a wrist that moved at the left proves nothing against it, one near that side does
turn37 = {'side': 1920.0, 'a': 2.33, 'b': 2.67, 'out': 2.53, 'back': 2.53, 'before': 2.33, 'after': 2.67, 'goes': True}
wrist37 = lambda lo: {'f': 76, 'pid': 1, 'lo': lo, 'hi': lo + 200.0, 'ball': None, 'w': 1.0}
check([[h['pid'] for h in tf._hit_outside(turn37, [wrist37(lo)], left37, [], {7}, 30.0, 200)] for lo in (100.0, 1420.0, 1445.0)] == [[1, None], [1, None], [1]], 'a wrist within 280 columns of that side')
# a track that ended at the other side says nothing about this one
ends37 = [{1: [0.0, 500.0, 200.0, 1000.0]} if q < 90 else {} for q in range(120)]
check([tf._fresh_side(ends37, 100, side, {7}, 30.0) for side in (0.0, float(tf.W))] == [True, False], 'fresh at the side where it ended')
# the ball went over the left side: a wrist in the picture so soon after it hits no ball, also when only the flight says that it went over
over37 = [flight(20, 1600, 700, 35, 900, 330), flight(44, 900, 300, 56, 640, 430)]
road37 = lambda f, fl: [(h['f'], h['pid']) for h in tf.ball_road(fl, still(180, p1=RIGHT, p7=FAR7), [{'f': f, 'pid': 1, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': 1.0}], far=(7,), fps=30.0, bfps=30.0, unseen=lambda hits, road: [], last=170)[1]]
check(road37(100, over37)[-1:] != [(100, 1)] and road37(140, over37)[-1:] == [(140, 1)], ('0.8 s after it, 2 s after it', road37(100, over37), road37(140, over37)))
# back from the side: a ball that is seen in the outer 20 columns is not back, though it moves away from the side
side37 = {'f': 50, 'pid': None, 'way': 0.0, 'road': True, 'ball': None, 'lo': 0.0, 'hi': 160.0, 'w': 1.0}
seen37 = np.full(180, np.nan); seen37[60:64] = [1.0, 7.0, 13.0, 19.0]; seen37[64:70] = [27.0 + 8.0 * q for q in range(6)]
check(tf._stay(side37, {'seen': seen37, 'hits': [side37], 'asks': {}, 'far_hits': []}, {}, 30.0, 175) == 64 and tf.SIDE_CUT == 20.0, 'the outer 20 columns are no sure place')

# who swings: `asks` names the player, `maybe` the ones who cannot be left out
ask37 = lambda speeds, ball=None, hits=(), flights=(), theirs=(): tf._asked({150: {k: v * S for k, v in speeds.items()}}, two37, [{'f': f, 'pid': 1, 'ball': 200.0} for f in hits], np.full(300, np.nan if ball is None else ball), {f: 7 for f in theirs}, {7}, 30.0, None, list(flights))
check([ask37(v) for v in ({1: 1.35, 7: 1.4}, {1: 1.35, 7: 0.9}, {1: 1.35, 2: 1.2}, {1: 1.35, 2: 0.9}, {1: 1.0, 7: 0.1})] == [({}, {150: ((1,), True)}), ({150: 1}, {}), ({150: 1}, {}), ({150: 1}, {}), ({}, {})], ('a far player swings too: nobody knows', [ask37(v) for v in ({1: 1.35, 7: 1.4}, {1: 1.35, 7: 0.9}, {1: 1.35, 2: 1.2})]))
check(ask37({1: 1.35, 2: 1.2}, ball=1450.0) == ({150: 2}, {}) and ask37({1: 1.35, 2: 1.2}, ball=900.0) == ({}, {150: ((1, 2), False)}), 'the one beside whom the ball is; the ball beside none of them')
check([ask37(v, hits=(130,)) for v in ({1: 1.35, 2: 1.2}, {1: 1.35, 2: 0.9})] == [({}, {150: ((1, 2), False)}), ({}, {})] and ask37({1: 1.35, 7: 1.4}, theirs=(150,)) == ({}, {}) and ask37({1: 1.35, 7: 1.4}, hits=(140,)) == ({}, {}), 'too soon after a hit: only when two of them swing')
check([ask37({1: 1.35, 7: 0.2}, flights=[line29(150, x, y, 0, 0, 5)]) for x, y in ((700, 300), (700, 600))] == [({}, {}), ({150: 1}, {})], 'the ball is over there, whatever the wrists do')
there37 = [{'pts': [[f0 + q, x, y] for q in range(5)], 'body': 0.0} for f0, x, y in ((150, 700.0, 300.0), (150, 700.0, 600.0), (150, 700.0, 40.0), (170, 700.0, 300.0), (150, 320.0, 300.0), (140, 1100.0, 300.0), (140, 1300.0, 300.0), (130, 1100.0, 300.0))]
check([ask37({1: 1.35, 7: 1.0}, flights=[f]) == ({}, {}) for f in there37] == [True, False, False, False, False, True, False, False], ('the ball is seen at the far side then, or was seen last beside the far player who swings', [ask37({1: 1.35, 7: 1.0}, flights=[f]) for f in there37]))
check([ask37({1: 1.35, 7: v}, flights=[there37[5]]) == ({}, {}) for v in (0.9, 1.0)] == [False, True], 'a far wrist that hardly moves does not have it')
wish37 = [{q for q in wishes_of(tf.play_window, None, two37, [], far=(7,), asks=a)[0].get(round(tf.W_SWING / d, 6), {})} for a, d in (({150: (1,)}, 1), ({150: (1, 2)}, 2), ({150: (1, 2)}, 1))]
check(wish37 == [set(range(147, 154)), set(range(147, 154)), set()], 'the plan wants the one, or both at half the price')
in37 = lambda speeds: (lambda p: (p[0][150] <= 151.0, p[0][150] + p[1][150] >= 1649.0))(plan37(two37, [fly37(40, 1580, 600, 920, 250)], heard={150: {k: v * S for k, v in speeds.items()}}))
check(in37({1: 1.35, 7: 1.4}) == (True, False), ('the plan goes to a near player who swings, also when a far one does', in37({1: 1.35, 7: 1.4})))
check([sorted(know37(two37, fl, heard={150: {k: v * S for k, v in w.items()}})['afar']) for fl, w in (((), {1: 0.95, 7: 1.5}), ((), {1: 0.95, 7: 1.45}), ((), {1: 1.1, 7: 1.6}), ((there37[0],), {1: 0.1}), ((there37[1],), {1: 0.1}))] == [[150], [], [], [150], []], 'a sound of the far side: its wrist is the only one that swings, 1.5 times as fast as a near one must be, or the ball is there')

# the end of the point: a ball that rolls or bounces out on its spot, and a sound with no swing, do not make it longer; and 3.0 s are the most
roll37 = [line29(110 + 40 * m, 400 + 20 * m, 800, 3.5, 0.5, 12) for m in range(5)]
live37 = lambda fl=(), heard=None: know37(two37, [fly37(30, 220, 600, 920, 250), *fl], heard=heard, last=100)['live']
check((live37(), live37(roll37), live37(heard={100 + 42 * m: {} for m in range(1, 5)}), live37(heard={100 + 42 * m: {1: 0.01} for m in range(1, 5)}), live37(heard={100 + 40 * m: {1: 2.0 * S} for m in range(1, 5)})) == (100, 100, 100, 100, 180), 'dead; with real swings it goes on, up to frame 181')
check([live37([fly37(110, 220, 600, 220 + d, 600, 12)]) for d in (230, 250)] == [100, 121] and live37([fly37(110, 220, 300, 220, 560, 12)]) == 121 and abs(tf._far_side(two37, {7})[1] - 130.0) < 1e-9, 'a ball that gets 5 heights of a far player a second (650 columns) is in play, sideways or down')
check((tf.END_S, tf.LIVE_MOST_S, tf.LIVE_SPEED, tf.STAY_MOST_S, tf.BACK_SPEED, tf.BACK_S, tf.C_FAST, tf.SHORT_POINTS, tf.SHORT_WAY, tf.W_KEEP_ONE, tf.KEEP_ROOM, tf.W_STAY, tf.W_FAR_ONLY) == (0.3, 3.0, 5.0, 2.0, 300.0, 1.2, 200.0, 8, 0.3, 2.0, 80.0, 12.0, 48.0), 'the numbers of this round, in the README')

# nobody knows where the play is. Both near players when they fit in the widest window, whoever had the ball; else the one to whom it flew; else the only one who is there; else the one closest to the side where the window stood
blind37 = lambda boxes, hits=(), wide=1200.0, **k: tf._blind({'ball': np.full(300, np.nan), 'road': np.full(300, np.nan), 'hits': list(hits), 'asks': {}, 'far_hits': [], 'flew': {}, **k}, boxes, {7}, 30.0, 10, 280, (), wide)[1][150]
close37 = still(300, p1=LEFT, p2=(1000.0, 500.0, 1200.0, 1000.0), p7=FAR7)
beyond37 = [{**side37, 'f': 60, 'way': w, 'a': 55, 'b': 65, 'stay': 120} for w in (0.0, 1920.0)]
check([blind37(close37), blind37(close37, wide=1090.0), blind37(two37), blind37(two37, flew={90: 2}), blind37(close37, flew={90: 2}), blind37(left37), blind37(two37, beyond37[:1]), blind37(two37, beyond37[1:]), blind37([{7: list(FAR7)}] * 300)] == [(1, 2), (), (), (2,), (1, 2), (1,), (1,), (2,), ()],
      ('whom it keeps', [blind37(close37), blind37(two37), blind37(two37, beyond37[:1])]))
far37 = [still(300, p1=LEFT, p2=(1000.0, 500.0, 1200.0, 1000.0), p7=(x, 250.0, x + 50.0, 380.0)) for x in (900.0, 1400.0)]
check([blind37(b, far_hits=[(152, 7)]) for b in far37] == [(1, 2), ()], 'a far player who hits and does not fit with the two goes first')
both37 = wishes_of(tf.play_window, None, close37, [], far=(7,), known=np.zeros(300, int), keep=[(1, 2)] * 300)[0].get(tf.W_KEEP, {})
check(both37.get(150) == [(100.0, 1200.0)], ('the two as one wish', both37.get(150)))
b37 = plan37(close37, [fly37(30, 1100, 600, 920, 250)])
check(all(b37[0][q] <= 101.0 and b37[0][q] + b37[1][q] >= 1199.0 for q in range(80, 200)), ('both of them whole while nobody knows', b37[0][60:200:20], b37[1][60:200:20]))
# the slow way back ends where the next sign needs the window
slow37, solve37 = [], tf._solve_play
tf._solve_play = lambda *a, **k: slow37.append(a[9] if len(a) > 9 else k.get('slow')) or solve37(*a, **k)
known37 = np.zeros(300, int); known37[:56] = 2; known37[200:] = 2
try:
    tf.play_window(None, left37, [{**side37, 'a': 45, 'b': 55, 'stay': 115}], far=(7,), known=known37, keep=[()] * 300)
finally:
    tf._solve_play = solve37
at37 = np.nonzero(slow37[0])[0]
check((at37[0], at37[-1]) == (116, 199 - int(round(tf.AHEAD_S * 30.0))) and slow37[0][at37[0]:at37[-1] + 1].all(), ('slow from the end of the hold to the time that the way to the next one takes', at37[[0, -1]]))
# a ball that goes straight up over a player has no way back to them that can be worked out: the sound is judged by where the ball is
up37 = {'pts': [[100 + q, 200.0, 410.0 - 12.0 * q] for q in range(6)], 'body': 0.0}
check(tf.near_hits([up37], two37, (7,), heard={100: {1: 2.0 * S}}, ball=np.full(300, 900.0)) == [], 'the ball is known 600 columns away')
# a ball that is seen last on its way to the side, but not so fast that it is over it at the hit: a wrist at the other side soon after that stays a hit
wrist37 = {'f': 108, 'pid': 2, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': 6.0}
after37 = lambda x: [(h['f'], tf.beside_film(h)) for h in tf.ball_road([fly37(40, 900, 290, x, 420, 14)], still(300, p2=RIGHT, p7=FAR7), [wrist37], far=(7,), last=280, sounds=[80])[1]]
check((after37(800), after37(600)) == ([(80, True), (108, False)], [(80, True)]), ('only a ball that is over the side takes it away', after37(800), after37(600)))

# 38. After a second review: the way back from a side, a far hit that nobody sees, two near players at the limit of the widest window, and who swings.
# the way back is slow only after a hold that ran out; faster for a player who is far away, so that the check does not miss them for longer than it allows
def back38(box, stay=120, known=None):
    """The speed that `play_window` asks for at each frame of the way back from the left side, for one near player there. The hit is at 60."""
    got, real = [], tf._solve_play
    tf._solve_play = lambda *a, **k: got.append(a[9] if len(a) > 9 else k.get('slow')) or real(*a, **k)
    known = np.zeros(300, int) if known is None else known
    try:
        tf.play_window(None, still(300, p1=box, p7=FAR7), [{**side37, 'f': 60, 'a': 55, 'b': 65, 'stay': stay}], far=(7,), known=known, keep=[(1,)] * 300)
    finally:
        tf._solve_play = real
    return got[0]
s38 = [back38((x, 500.0, x + 200.0, 1000.0)) for x in (800.0, 1520.0, 1700.0)]
check([(int(np.nonzero(s)[0][0]), int(np.nonzero(s)[0][-1])) for s in s38] == [(121, 299)] * 3 and [round(float(s[150]), 1) for s in s38] == [300.0, 350.0, 420.0], ('from the end of the hold; 300 columns a second, or their middle in the window after 1.2 s, and never over the limit', [s[[60, 120, 121, 150, 299]] for s in s38]))
check(not back38((800.0, 500.0, 1000.0, 1000.0), stay=119).any() and not back38((800.0, 500.0, 1000.0, 1000.0), stay=90).any(), 'the ball came back, or a hit elsewhere ended the hold: the window goes at once')
m38 = tf.plan_play(None, still(300, p1=(1700.0, 500.0, 1900.0, 1000.0), p7=FAR7), [fly37(30, 1700, 600, 920, 250, 15), {'pts': [[55 + q, 900.0 - 25.0 * q, 250.0 + 9.0 * q] for q in range(15)], 'body': 0.0}], [], fps=30.0, view=920.0, far=(7,), serve_frame=10, dead_frame=280)
h38 = [(h['f'], h['stay']) for h in tf.known_play(None, still(300, p1=(1700.0, 500.0, 1900.0, 1000.0), p7=FAR7), [fly37(30, 1700, 600, 920, 250, 15), {'pts': [[55 + q, 900.0 - 25.0 * q, 250.0 + 9.0 * q] for q in range(15)], 'body': 0.0}], far=(7,), last=280, serve=10)['hits'] if tf.beside_film(h)]
check(len(h38) == 1 and h38[0][1] == h38[0][0] + 60 and all(m38[0][q] <= 1.0 for q in range(h38[0][0] + 7, h38[0][1] - 15)) and m38[0][h38[0][0]] <= 20.0 and m38[0][h38[0][1]] <= 110.0, ('it stays at the side for the time of the hold, also for a player at the other corner', h38, m38[0][80:152:2]))

# a hit that only a sound and a far wrist show: the middle of that player for 0.2 s, dearer than to stand still; not when the ball is known, and not longer
wide38 = still(300, p1=LEFT, p2=(1000.0, 500.0, 1200.0, 1000.0), p7=(1650.0, 200.0, 1700.0, 300.0))
far38 = lambda level: sorted(wishes_of(tf.play_window, None, wide38, [], far=(7,), far_hits=[(150, 7)], known=np.where(np.abs(np.arange(300) - 150) <= 9, level, 0), keep=[()] * 300)[0].get(tf.W_FAR_ONLY, {}).items())
check(far38(tf.KNOWN_FAR) == [(q, [(1675.0, 1675.0)]) for q in range(147, 154)] and far38(tf.KNOWN) == [], ('the wish at a far hit', far38(tf.KNOWN_FAR)))
go38 = [tf.plan_play(None, still(300, p1=LEFT, p2=(1000.0, 500.0, 1200.0, 1000.0), p7=(x, 200.0, x + 50.0, 300.0)), [fly37(30, 220, 600, 920, 250, 20)], [], heard={140: {7: 3.0 * S}}, fps=30.0, view=920.0, far=(7,), serve_frame=15, dead_frame=250) for x in (1250.0, 1500.0, 1650.0, 1800.0)]
check(all(p[0][140] <= x + 25.0 <= p[0][140] + p[1][140] and p[0][100] <= 150.0 and p[0][190] <= 101.0 for p, x in zip(go38, (1250.0, 1500.0, 1650.0, 1800.0))) and abs(go38[0][0][140] - go38[0][0][100]) <= 80.0, ('it goes there and comes back; for one who is almost in it, not far', [(round(float(p[0][100])), round(float(p[0][140])), round(float(p[1][140])), round(float(p[0][190])), round(float(p[0][215]))) for p in go38]))

# two near players at the limit of the widest window: once they did not fit, they are both kept again only with 80 columns to spare; a sign starts it again
step38 = lambda spans: [{1: [400.0, 500.0, 600.0, 1000.0], 2: [200.0 + s, 500.0, 400.0 + s, 1000.0], 7: list(FAR7)} for s in spans]
kept38 = lambda spans, **k: tf._blind({'ball': np.full(300, np.nan), 'road': np.full(300, np.nan), 'hits': [], 'asks': {}, 'far_hits': [], 'flew': {50: 2}, **k}, step38(spans), {7}, 30.0, 10, 280, (), 1200.0)[1]
to_and_fro38 = np.select([np.arange(300) < 100, np.arange(300) < 130, np.arange(300) < 160, np.arange(300) < 190, np.arange(300) < 220], [1190.0, 1210.0, 1190.0, 1125.0, 1115.0], 1190.0)
k38 = kept38(to_and_fro38)
check([k38[q] for q in (90, 110, 145, 175, 205, 250)] == [(1, 2), (2,), (2,), (2,), (1, 2), (1, 2)], ('both; too wide; 10 and 75 columns to spare are not enough, 85 are', [k38[q] for q in (90, 110, 145, 175, 205, 250)]))
k38 = kept38(to_and_fro38, asks={150: 2})
check([k38[q] for q in (110, 135, 145, 159, 165)] == [(2,), (2,), (1, 2), (1, 2), (1, 2)], ('after a sign it starts again', [k38[q] for q in (110, 135, 145, 159, 165)]))
walk38 = tf.plan_play(None, step38(np.where((np.arange(300) // 40) % 2 == 0, 1190.0, 1230.0)), [fly37(20, 920, 250, 1300, 420, 15)], [], fps=30.0, view=920.0, far=(7,), serve_frame=10, dead_frame=270)
way38 = float(np.abs(np.diff(walk38[0][90:270])).sum())
check(way38 <= 100.0, ('with each step of theirs the window went to and fro', way38, walk38[0][60:270:15]))

# a way that somebody asks for much later waits (`too_early`, `in_time`). The two near players fit in the window from frame 54, and need it at the right only from frame 126, when they walk there.
# For 0.2 s round frame 80 the ball is seen: the plan joined the two ways there, and the window went 186 columns too far while nobody knew where the play was (the check fails at 160)
at39 = [0, 20, 36, 42, 51, 60, 78, 96, 126, 138, 153, 200]
ways39 = [np.interp(np.arange(200), at39, v) for v in ([0, 0, 40, 120, 340, 440, 600, 640, 780, 900, 980, 980], [320, 300, 340, 420, 510, 610, 750, 760, 940, 1080, 1250, 1250],
                                                      [1800, 1740, 1540, 1460, 1330, 1290, 1170, 1180, 1410, 1520, 1680, 1680], [1900, 1900, 1760, 1650, 1500, 1420, 1310, 1340, 1560, 1690, 1860, 1860])]
walk39 = [{1: [ways39[0][q], 500.0, ways39[1][q], 1000.0], 2: [ways39[2][q], 500.0, ways39[3][q], 1000.0], 7: list(FAR7)} for q in range(200)]
known39, ball39, keep39 = np.zeros(200, int), np.full(200, np.nan), [(1,)] * 18 + [()] * 36 + [(1, 2)] * 146
known39[18:42] = known39[78:84] = known39[156:] = tf.KNOWN
ball39[18:42] = ball39[78:84] = 1000.0


def plan39(**k):
    """The plan of that clip with other numbers in the module, and how often it was solved."""
    old, real, calls = {v: getattr(tf, v) for v in k}, tf._solve_play, []
    tf._solve_play = lambda *a, **b: calls.append(1) or real(*a, **b)
    try:
        for v, w in k.items():
            setattr(tf, v, w)
        return tf.play_window(ball39, walk39, [], fps=30.0, far=(7,), known=known39, keep=keep39), len(calls)
    finally:
        tf._solve_play = real
        for v, w in old.items():
            setattr(tf, v, w)


(new39, solves39), (old39, _) = plan39(), plan39(EARLY_TRIES=0)
blind_way39 = lambda p: float(p[0][77] - p[0][42])
check(blind_way39(old39) > 200.0 and blind_way39(new39) < 80.0, ('with no sign from frame 42 to 77 the window stands', blind_way39(old39), blind_way39(new39)))
check(tf.plan_faults(*new39, 30.0, 920.0, 1200.0) == [] and all(shows26(new39, q, ways39[0][q], ways39[3][q]) for q in range(60, 140)) and all(shows26(new39, q, 1000.0, 1000.0) for q in [*range(18, 42), *range(78, 84)]), ('both players and the ball are in it, and it comes in time', new39[0][40:160:10]))
# the one rule in the eyes of the check of the finished reel
import reel_qa
over39 = lambda p: reel_qa._moves_blind(*p, walk39, known39, keep39, 30.0, 0, 200, lambda a, b: (a, b), lambda q: [] if np.isnan(ball39[q]) else [(ball39[q] - tf.ROOM_BALL, ball39[q] + tf.ROOM_BALL)], far=(7,))[1]
check([len(over39(p)) for p in (old39, new39)] == [1, 0], ('the check', over39(old39), over39(new39)))
# a plan that is not too early is not made again, and with no time for one more the last one stays
check(plan39(EARLY_WAY=1e9)[1] < solves39 and np.array_equal(plan39(EARLY_WAY=1e9)[0][0], old39[0]), 'nothing is too early: the same plan')
price39, tf._solve_play = tf._solve_play, lambda *a, real=tf._solve_play, **k: None if np.max(a[8]) > tf.C_STILL else real(*a, **k)
try:
    late39 = tf.play_window(ball39, walk39, [], fps=30.0, far=(7,), known=known39, keep=keep39)
finally:
    tf._solve_play = price39
check(np.array_equal(late39[0], old39[0]), 'no time for one more')


def told39(*told, way=None):
    """`play_window` with a solver that gives the plans `told` in turn, the last one again and again; None is no time. A plan: `{frame: (left edge, right edge)}`, straight between. Only the frames 10..99 and 110..189 have no sign; before, between and after them
    the ball is at 960, and after the first ones at 1400 when `way` is given: nothing else is asked for. Returns (the number of the plan that is kept, [(price of a change of the width, the frames of each price above `C_STILL`)])."""
    n, ball, known = 200, np.full(200, np.nan), np.zeros(200, int)
    for a, b in ((0, 10), (100, 110), (190, 200)):
        ball[a:b], known[a:b] = 1400.0 if way and a == 100 else 960.0, tf.KNOWN
    edges = [p and [np.interp(np.arange(n), list(p), [v[k] for v in p.values()]) for k in (0, 1)] for p in told]
    seen, real = [], tf._solve_play

    def solver(*a):
        p, price = edges[min(len(seen), len(edges) - 1)], a[8]
        seen.append((a[7], {float(v): (int(np.nonzero(price == v)[0][0]), int(np.nonzero(price == v)[0][-1])) for v in np.unique(price) if v > tf.C_STILL}))
        return p and (0.5 * (p[0] + p[1]), p[1] - p[0])
    tf._solve_play = solver
    try:
        got = tf.play_window(ball, still(n, p7=FAR7), [], fps=30.0, far=(7,), known=known, keep=[()] * n)
    finally:
        tf._solve_play = real
    return [k for k, p in enumerate(edges) if p and np.allclose(got[0], p[0]) and np.allclose(got[1], p[1] - p[0])], seen


# a window that stands at 500..1420, and goes `first` columns to the right in frames 31 to 40, `then` columns back or on in 141 to 150: nobody asks for either
go39 = lambda first, then=0.0: {0: (500.0, 1420.0), 30: (500.0, 1420.0), 40: (500.0 + first, 1420.0 + first), 140: (500.0 + first, 1420.0 + first), 150: (500.0 + first + then, 1420.0 + first + then), 199: (500.0 + first + then, 1420.0 + first + then)}
twice39 = [(0.0, {}), (0.0, {60.0: (31, 40)}), (0.0, {120.0: (31, 40)}), (0.0, {240.0: (31, 40)})]
check(told39(go39(70.0)) == ([0], twice39[:1]) and told39(go39(100.0)) == ([0], twice39), ('70 columns are left alone; at 100 each of the three tries makes only the frames of that way dearer, twice as dear as the one before', told39(go39(70.0)), told39(go39(100.0))))
check(told39(go39(100.0), go39(0.0)) == ([1], twice39[:2]), ('a plan that waits is kept, and nothing more is asked', told39(go39(100.0), go39(0.0))))
check(told39(go39(0.0, 100.0), go39(0.0))[1][1] == (0.0, {60.0: (141, 150)}), 'the same later, and it counts from there')
# the window comes with 300 columns a second: the 37.5 columns that it needs to stop are no way of its own
stop39 = lambda to: {0: (400.0, 1320.0), 9: (490.0, 1410.0), 9 + to // 10: (490.0 + to, 1410.0 + to), 199: (490.0 + to, 1410.0 + to)}
check([len(told39(stop39(to))[1]) for to in (110, 140)] == [1, 4], ('the way to stop', [told39(stop39(to)) for to in (110, 140)]))
# each edge counts by itself, as in the check: the left one goes 100 columns while the right one stands
check(told39({0: (300.0, 1500.0), 30: (300.0, 1500.0), 50: (400.0, 1500.0), 199: (400.0, 1500.0)})[1][1:2] == [(0.0, {60.0: (31, 50)})], 'the other edge')
# the ball comes at 1400, in the window, at frame 100. The window has it, and goes on for the room beside it: nobody asks for that so early. For a ball that is beyond the edge it goes in the last 1.2 s
room39 = lambda left: {0: (left, left + 920.0), 80: (left, left + 920.0), 95: (left + 150.0, left + 1070.0), 199: (left + 150.0, left + 1070.0)}
check([len(told39(room39(left), way=True)[1]) for left in (500.0, 340.0)] == [4, 1], ('the room is a wish, and no reason to set out', [told39(room39(left), way=True) for left in (500.0, 340.0)]))
# which plan is kept: one that is less early, and loses the ball in no frame more
lose39 = dict(sorted({**go39(0.0), 103: (500.0, 1420.0), 104: (980.0, 1900.0), 105: (500.0, 1420.0)}.items()))
check(told39(go39(100.0), go39(120.0))[0] == [0] and told39(go39(100.0), go39(90.0))[0] == [1], 'less early, or not')
check(told39(go39(100.0), lose39)[0] == [0], 'it waits, but the ball is outside in one frame')
# the longest way goes first, because the check judges each by itself: 85 and 90 are not given for 70 and 165 (which it fails), and 165 is given for two of 90
check(told39(go39(85.0, 90.0), go39(70.0, 165.0))[0] == [0] and told39(go39(0.0, 165.0), go39(90.0, 90.0))[0] == [1], ('the longest way first', told39(go39(85.0, 90.0), go39(70.0, 165.0))[0], told39(go39(0.0, 165.0), go39(90.0, 90.0))[0]))
# the prices of a try that is refused, or for which there was no time, go with it: the search for a calm width plans with those of the plan that is kept
pump39 = lambda p: {**{q: v for q, v in p.items() if q < 160}, **{q: (p[199][0], p[199][1] + w) for q, w in ((160, 0.0), (165, 50.0), (170, 0.0), (175, 50.0), (199, 50.0))}}
wide39 = lambda *told: [v for v in told39(*map(lambda p: p and pump39(p), told))[1] if v[0] > 0.0]
check(wide39(go39(100.0)) == [(tf.C_SIZE, {})] and wide39(go39(100.0), None)[:1] == [(tf.C_SIZE, {})] and wide39(go39(100.0), go39(0.0)) == [(tf.C_SIZE, {60.0: (31, 40)})]
      and wide39(go39(150.0), go39(100.0), go39(120.0)) == [(tf.C_SIZE, {60.0: (31, 40)})], ('the prices in the search for the width', wide39(go39(100.0)), wide39(go39(100.0), None), wide39(go39(100.0), go39(0.0)), wide39(go39(150.0), go39(100.0), go39(120.0))))


def real39(ball, walk, known, keep, **k):
    """The columns too far in the eyes of the check, how often the width changes, and the prices of a change of the width in the solves: for the plan that the solver makes, with other numbers in the module."""
    old, real, sizes = {v: getattr(tf, v) for v in k}, tf._solve_play, []
    tf._solve_play = lambda *a: sizes.append(a[7]) or real(*a)
    try:
        for v, w in k.items():
            setattr(tf, v, w)
        plan = tf.play_window(ball, walk, [], fps=30.0, far=(7,), known=known, keep=keep)
    finally:
        tf._solve_play = real
        for v, w in old.items():
            setattr(tf, v, w)
    over = reel_qa._moves_blind(*plan, walk, known, keep, 30.0, 0, len(walk), lambda a, b: (a, b), lambda q: [] if np.isnan(ball[q]) else [(ball[q] - tf.ROOM_BALL, ball[q] + tf.ROOM_BALL)], far=(7,))[1]
    return [round(float(v[2])) for v in over], len(tf.width_changes(plan[1], 30.0)), sizes


# the clip of above after 110 frames in which both fit in the narrow window: the first plan has all the changes of the width that are allowed (1), and the one that waits has one more. It is kept, and the search for the width makes it calm after that
intro39 = (np.concatenate([np.full(110, 450.0), ball39]), [{1: [200.0, 500.0, 350.0, 1000.0], 2: [500.0, 500.0, 650.0, 1000.0], 7: list(FAR7)}] * 110 + walk39, np.concatenate([np.full(110, tf.KNOWN), known39]), [(1, 2)] * 110 + keep39)
was39, now39 = real39(*intro39, EARLY_WAY=1e9), real39(*intro39)
check(was39[:2] == ([186], 1) and not any(was39[2]) and now39[:2] == ([], 1) and tf.C_SIZE in now39[2], ('the width comes after the way', was39, now39))
# two players who come together and go apart, with a ball now and then. The first try stops the way after frame 212 (210 columns too far), but makes one after frame 122 (170): only the next one, twice as dear again, is good for the check
pair39 = [np.interp(np.arange(337), [0, 34, 87, 145, 192, 239, 295, 333, 387], v) for v in ([380, 140, 360, 170, 500, 470, 940, 770, 900], [1040, 1320, 1100, 1390, 1190, 1590, 1550, 1890, 1750])]
apart39 = [np.full(337, np.nan), [{1: [lo, 500.0, lo + 180.0, 1000.0], 2: [hi - 180.0, 500.0, hi, 1000.0], 7: list(FAR7)} for lo, hi in zip(*pair39)], np.zeros(337, int), [(1, 2) if hi - lo <= 1200.0 else () for lo, hi in zip(*pair39)]]
for a39, b39, x39 in ((9, 13, 380.0), (120, 122, 800.0), (204, 212, 920.0), (281, 283, 1080.0)):
    apart39[0][a39:b39], apart39[2][a39:b39] = x39, tf.KNOWN
check([real39(*apart39, **k)[0] for k in ({'EARLY_WAY': 1e9}, {'EARLY_TRIES': 1}, {})] == [[210], [170], []], ('a second try', [real39(*apart39, **k)[0] for k in ({'EARLY_WAY': 1e9}, {'EARLY_TRIES': 1}, {})]))
check(tf.EARLY_WAY <= 0.5 * reel_qa.PLAY_BLIND_WAY, 'half of what the check lets pass')

# who swings, too soon after a hit: also one near player and a far one leave it open
check([ask37(v, hits=(130,)) for v in ({1: 1.35, 7: 1.4}, {1: 1.35, 7: 0.9})] == [({}, {150: ((1,), False)}), ({}, {})], ('too soon, and a far player swings too: nobody knows', ask37({1: 1.35, 7: 1.4}, hits=(130,))))
# the ball was seen last beside a far player: a far wrist that is half as fast as a near one does not have it
check([ask37({1: v, 7: 1.0}, flights=[there37[5]]) == ({}, {}) for v in (1.35, 1.6, 3.0)] == [True, False, False], ('0.7 of the fastest', [ask37({1: v, 7: 1.0}, flights=[there37[5]]) for v in (1.35, 1.6, 3.0)]))

print('ok', CHECKS, 'checks')
