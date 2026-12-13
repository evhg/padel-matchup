"""Where the window of the tall reel stands, frame by frame: on the players, and wide enough for the ball.

The tall reel shows 1440 of the 1920 columns of the picture (render.py). The window followed the players alone, so a
ball that flew to the side glass left the picture (the owner, 5 December 2026: "the view doesn't pan with it to keep
it on screen"). Now the window starts from the players' middle, as before, and moves only as far as the ball needs:
the ball stays MARGIN columns inside the window while a flight of it is known, and never at the cost of a player.
Pure: numbers in, numbers out.
"""
import json
import numpy as np

W, VIEW = 1920, 1440
MARGIN = 160          # the ball stays this far inside the window's edge
KEEP = 110            # a followed player's middle stays this far inside the window's edge, whatever the ball does
TRAVEL, LONG = 200.0, 6   # a flight counts when the ball travels this far in it, over this many frames or more


def ball_x(flights, n, f0=0):
    """The ball's x for each of n frames from frame f0 of the ball file: from the flights that travel (a spot that
    stays in one place is a light or a logo, not a ball), filled between their points. nan where no flight is."""
    out = np.full(n, np.nan)
    for fl in flights or []:
        pts = fl.get('pts') or []
        if len(pts) < LONG: continue
        fr = np.array([p[0] for p in pts], float); xs = np.array([p[1] for p in pts], float); ys = np.array([p[2] for p in pts], float)
        if np.hypot(xs.max() - xs.min(), ys.max() - ys.min()) < TRAVEL: continue
        a, b = int(fr[0]) - f0, int(fr[-1]) - f0
        for k in range(max(a, 0), min(b, n - 1) + 1): out[k] = np.interp(k + f0, fr, xs)
    return out


def window(players, ball, fps=30.0, lo=None, hi=None, view=VIEW):
    """The left edge of the window for each frame. `players`: the wanted middle from the players (render.py's rule),
    one for each frame; `ball`: the ball's x or nan. The middle moves toward the ball only when the ball would be
    less than MARGIN inside the window; then it is smoothed (a second for the players, a third of a second after the
    ball's pull, so the ball is still inside) and kept in the picture."""
    vw = float(view)
    want = np.asarray(players, float); n = len(want); k = int(fps)
    base = np.convolve(np.pad(want, k, mode='edge'), np.ones(2 * k + 1) / (2 * k + 1), mode='valid') if n else want
    mid = base.copy(); half = vw / 2 - MARGIN
    b = np.asarray(ball, float)[:n] if ball is not None else np.full(n, np.nan)
    if len(b) < n: b = np.concatenate([b, np.full(n - len(b), np.nan)])
    ok = ~np.isnan(b)
    pull = np.clip(mid, b - half, b + half)
    if lo is not None and hi is not None:
        # When both followed players fit inside one window, keep both inside while pulling toward the ball.
        # When the players are spread wider than one window (common in doubles), follow the ball (`pull`)
        # rather than locking onto one side while the ball is played on the opposite side.
        lo_, hi_ = np.asarray(lo, float)[:n], np.asarray(hi, float)[:n]
        fits = (hi_ - lo_) <= vw - 2 * KEEP
        a0, a1 = hi_ + KEEP - vw / 2, lo_ - KEEP + vw / 2          # the middles that keep both players inside
        pull = np.where(fits & ~np.isnan(lo_), np.clip(pull, np.minimum(a0, a1), np.maximum(a0, a1)), pull)
    mid[ok] = pull[ok]
    if ok.any():
        j = max(int(fps / 3), 1); mid = np.convolve(np.pad(mid, j, mode='edge'), np.ones(2 * j + 1) / (2 * j + 1), mode='valid')
    return np.clip(mid - vw / 2, 0, W - vw)


def flights_of(path):
    """The flights of a ball file (balllink.py), or [] when there is none."""
    try: d = np.load(path, allow_pickle=True); fl = d['flights']
    except (OSError, KeyError, ValueError): return [], 0.0, 30.0
    fl = fl.item() if fl.ndim == 0 else list(fl)
    return (json.loads(fl) if isinstance(fl, str) else fl), float(d['t0']), float(d['fps'])
