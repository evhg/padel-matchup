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
# the players come first: a near player at x 300 stays in the window when the ball flies to the right glass
lo, hi = np.full(n, 300.0), np.full(n, 1100.0)
w2 = tf.window([700.0] * n, ball, lo=lo, hi=hi)
check(all(w2[k] + tf.KEEP - 1e-6 <= 300 for k in range(n)), 'the left player stays inside')
check(w2.max() > tf.window([700.0] * n, None).max() + 20, 'and the window still moves toward the ball as far as it can')
# players spread wider than one window (common doubles positioning): follow the ball instead of freezing on one side
w3 = tf.window([960.0] * n, ball, lo=np.full(n, 100.0), hi=np.full(n, 1800.0))
check(w3[85] > 320 and w3[10] < 270, f'spread players should pan toward ball: {w3[10]} -> {w3[85]}')
# a ball in the middle changes nothing
mid = np.full(n, 900.0)
check(np.allclose(tf.window([960.0] * n, mid), 240, atol=1e-6), 'a ball inside the window does not move it')
# flights: one that travels counts; a spot that stays (a light) does not; a short one does not
fl = [{'pts': [[k, 100 + 30 * k, 500, 6, 50] for k in range(10, 30)]}, {'pts': [[k, 1056 + 0.1 * k, 482, 6, 90] for k in range(0, 60)]}, {'pts': [[k, 300 * k, 400, 6, 50] for k in range(70, 74)]}]
bx = tf.ball_x(fl, 100)
check(np.isnan(bx[5]) and abs(bx[20] - 700) < 1e-6 and np.isnan(bx[45]) and np.isnan(bx[72]), bx[[5, 20, 45, 72]])
check(abs(tf.ball_x(fl, 50, f0=10)[10] - 700) < 1e-6, 'a clip that starts later in the ball file')
check(tf.flights_of('/no/such/file.npz')[0] == [], 'no ball file: no flights')
# 1200-column tall stage (v5 larger vertical crop): centers at VX=360 and stays inside [0, 720]
w12 = tf.window([960.0] * n, ball, view=1200)
check(abs(tf.window([960.0] * n, None, view=1200)[75] - 360) < 1e-6, 'view=1200 centers at 360')
check(w12.max() <= tf.W - 1200 and w12.min() >= 0 and w12[85] > 440, (w12.min(), w12.max(), w12[85]))
print('ok', CHECKS, 'checks')
