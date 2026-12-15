"""Tests of tallfollow.py (the window of the tall reel). usage: python3 test_tallfollow.py"""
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
n_srv = 150
ball_srv = np.full(n_srv, np.nan)
ball_srv[36:56] = np.linspace(1750.0, 1200.0, 20)
ball_srv[56:120] = np.linspace(1200.0, 100.0, 64)   # cross-court shot into deep near-left corner (x=100)!
w_srv = tf.window([960.0] * n_srv, ball_srv, fps=30.0, view=810, ball_first=True, serve_frame=36)
check(np.max(np.abs(np.diff(w_srv[:36]))) < 1e-6, f'pre-serve frames must stay rock-still: drift={np.max(np.abs(np.diff(w_srv[:36])))}')
check(w_srv[0] <= 1750.0 <= w_srv[0] + 810.0, f'right-edge server (x=1750) must be IN VIEW before/at serve: VX={w_srv[0]}')
check(w_srv[119] < 2.0, f'deep near-left corner (x=100) must max-pan all the way left (VX -> 0): VX={w_srv[119]}')
# Ball stays centered and inside the 810-col crop throughout the cross-court travel
check(all(w_srv[k] <= ball_srv[k] <= w_srv[k] + 810.0 for k in range(36, 120)), 'ball stays inside 810-col crop across cross-court flight')
# Sprinting left-corner chaser (x=120) outweighs an idle player on the right (x=1650) with zero center pull
frames_corner = []
for q in range(40):
    frames_corner.append({
        0: [1600, 350, 1750, 900],                        # idle player on right
        1: [max(60, 420 - 10 * q), 520, max(160, 520 - 10 * q), 800],  # sprinting into deep left corner
    })
apx_c = tf.active_player_x(frames_corner, fps=30.0)
check(apx_c[-1] < 350.0, f'sprinting left-corner chaser must pull anchor to left corner (no center pull): {apx_c[-1]}')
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
# AH47 full-bleed 9:16 crop (view=608) + predictive lookahead keeps fast cross-court ball inside frame
ball_fast = np.full(120, np.nan)
ball_fast[20:45] = np.linspace(300.0, 1650.0, 25)
w_608 = tf.window([960.0] * 120, ball_fast, fps=30.0, view=608, ball_first=True, serve_frame=20, serve_players=[300.0, 1400.0])
check(w_608.min() >= 0 and w_608.max() <= tf.W - 608, 'view=608 stays strictly inside 1920 bounds')
check(w_608[20] <= 300.0 <= w_608[20] + 608.0 and w_608[44] <= 1650.0 <= w_608[44] + 608.0, f'view=608 frames serve and cross-court landing: {w_608[20]}, {w_608[44]}')
print('ok', CHECKS, 'checks')


