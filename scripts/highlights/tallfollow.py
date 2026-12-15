"""Where the window of the tall reel stands, frame by frame: follow the ball first, never lock onto an idle player.

The tall reel shows a vertical crop (`VIEW` or `1200` of the 1920 columns in `render.py`). Earlier versions let
the near-player clamp (`KEEP`) or height-weighted near-player bias hold the camera on an idle player near a
side wall while the ball flew off screen (owner feedback on tall v5 and tall v6, 13–14 December 2026).

Now:
  1. `ball_x` + `bridge_ball` fill short gaps (`<= 1.2 s`) between flights and hold/decay (`0.6 s`) after a
     flight ends so bounces and brief net occlusions never snap the camera back to an idle player.
  2. `window` centers strongly toward the ball (`BALL_PULL`) and keeps the ball at least `MARGIN` inside the
     crop. Keeping both players inside (`lo`/`hi`) is applied ONLY when the ball also stays inside `MARGIN`;
     the ball ALWAYS beats an idle player.
  3. `active_player_x` computes the player fallback across ALL players (near and far) weighted by recent
     movement speed rather than bounding-box height, with gentle court-center gravity so stationary players
     never pull the camera into a corner.

Pure: numbers in, numbers out.
"""
import json
import numpy as np

W, VIEW = 1920, 1440
MARGIN = 220              # keep the ball generously inside the crop edge
KEEP = 110                # preferred margin for players when both players AND the ball fit together
TRAVEL, LONG = 140.0, 4   # a flight counts when the ball travels this far over at least this many frames
GAP_BRIDGE_S = 1.2        # linearly bridge short gaps between ball flights (bounces, net occlusions)
HOLD_S = 1.2              # smooth hold after a flight ends so deep-corner play never snaps away to an idle player
BALL_PULL = 0.85          # how strongly to center on the ball when visible (0 = edge-only, 1 = dead-center)


def ball_x(flights, n, f0=0, fps=None, bfps=None):
    """The ball's x for each of n frames from frame f0 of the ball file: from the flights that travel (a spot that
    stays in one place is a light or a logo, not a ball), filled between their points. nan where no flight is."""
    out = np.full(n, np.nan)
    scale = (float(bfps) / float(fps)) if (fps and bfps and float(fps) > 0 and float(bfps) > 0) else 1.0
    for fl in flights or []:
        pts = fl.get('pts') or []
        if len(pts) < LONG:
            continue
        fr = np.array([p[0] for p in pts], float)
        xs = np.array([p[1] for p in pts], float)
        ys = np.array([p[2] for p in pts], float)
        if np.hypot(xs.max() - xs.min(), ys.max() - ys.min()) < TRAVEL:
            continue
        fr_out = (fr - f0) / scale
        a = max(int(np.floor(fr_out[0])), 0)
        b = min(int(np.ceil(fr_out[-1])), n - 1)
        if b < a:
            continue
        ks = np.arange(a, b + 1, dtype=float)
        out[a:b + 1] = np.interp(ks, fr_out, xs)
    return out


def bridge_ball(ball, fps=30.0, max_gap_s=GAP_BRIDGE_S, hold_s=HOLD_S):
    """Fill short `nan` gaps between ball flights and smoothly decay after flight ends.

    Returns `(bx, weight)` arrays of length `len(ball)`:
      - `weight == 1.0` on observed ball frames and linearly bridged gaps `<= max_gap_s` seconds.
      - `0 < weight < 1` during a trailing hold (`<= hold_s` seconds) after the last observed ball frame.
      - `weight == 0.0` (and `bx == nan`) outside flights and hold windows.
    Pure.
    """
    b = np.asarray(ball, float).copy()
    n = len(b)
    wt = np.zeros(n, float)
    if n == 0:
        return b, wt
    ok = np.where(~np.isnan(b))[0]
    if len(ok) == 0:
        return b, wt
    wt[ok] = 1.0
    max_gap = max(int(round(float(max_gap_s) * float(fps))), 1)
    hold_n = max(int(round(float(hold_s) * float(fps))), 0)

    for idx in range(len(ok) - 1):
        i0, i1 = int(ok[idx]), int(ok[idx + 1])
        gap = i1 - i0 - 1
        if 0 < gap <= max_gap:
            ks = np.arange(i0 + 1, i1, dtype=float)
            b[i0 + 1:i1] = np.interp(ks, [float(i0), float(i1)], [b[i0], b[i1]])
            wt[i0 + 1:i1] = 1.0
        elif gap > max_gap and hold_n > 0:
            end_h = min(i0 + hold_n, i1 - 1)
            for k in range(i0 + 1, end_h + 1):
                b[k] = b[i0]
                wt[k] = max(0.0, 1.0 - (k - i0) / float(hold_n + 1))

    # Trailing decay after the final ball sighting
    last = int(ok[-1])
    if hold_n > 0 and last < n - 1:
        end_h = min(last + hold_n, n - 1)
        for k in range(last + 1, end_h + 1):
            b[k] = b[last]
            wt[k] = max(0.0, 1.0 - (k - last) / float(hold_n + 1))

    return b, wt


def active_player_x(track_frames, fps=30.0, far=None, w=W):
    """Compute a motion-weighted player anchor `x` across ALL players (near and far), never biased by box height.

    Each player's weight scales strongly with recent sprint speed (`|dx| + 0.5*|dy|` over ~0.35 s) so a player
    chasing a ball into a deep corner pulls the camera all the way to the corner, while a stationary player on the
    opposite side never hijacks the view. Gentle center pull applies ONLY when everyone is still. Pure.
    """
    far_set = set(far or ())
    n = len(track_frames)
    if n == 0:
        return np.array([], float)
    win = max(int(round(0.35 * float(fps))), 1)
    pos = []
    for frame_map in track_frames:
        cur = {}
        for k, b in (frame_map or {}).items():
            cx = 0.5 * (float(b[0]) + float(b[2]))
            cy = 0.5 * (float(b[1]) + float(b[3]))
            cur[k] = (cx, cy)
        pos.append(cur)

    want = np.empty(n, float)
    last = float(w) / 2.0
    for q in range(n):
        cur = pos[q]
        if not cur:
            want[q] = last
            continue
        prev = pos[max(0, q - win)]
        num = 0.0
        den = 0.0
        max_spd = 0.0
        for k, (cx, cy) in cur.items():
            base_w = 0.65 if k in far_set else 1.0
            if k in prev:
                px, py = prev[k]
                spd = abs(cx - px) + 0.5 * abs(cy - py)
            else:
                spd = 0.0
            if spd > max_spd:
                max_spd = spd
            # Sprinting player (~35+ px over 0.35 s) decisively outweighs stationary players on the opposite side
            mv_w = 1.0 + min((spd / 16.0) ** 1.6, 14.0)
            wt = base_w * mv_w
            num += cx * wt
            den += wt
        anchor = num / den if den > 0 else last
        # Center pull ONLY when all players are relatively still — never fight a player sprinting into a corner!
        center_pull = 0.25 if max_spd < 15.0 else (0.06 if max_spd < 30.0 else 0.0)
        last = (1.0 - center_pull) * anchor + center_pull * (float(w) / 2.0)
        want[q] = last
    return want


def _smooth(arr, radius):
    r = max(int(radius), 0)
    if r <= 0 or len(arr) <= 1:
        return arr.copy()
    ker = np.ones(2 * r + 1, float) / float(2 * r + 1)
    return np.convolve(np.pad(arr, r, mode='edge'), ker, mode='valid')


MAX_SPEED = 560.0         # responsive smooth broadcast pan keeping ball centered (px/s in 1080p coords)
URGENT_SPEED = 1150.0     # fast catch-up speed when a fast shot approaches the crop edge
MAX_ACCEL = 1600.0        # smooth acceleration cap (px/s^2)
URGENT_ACCEL = 3200.0     # fast acceleration cap near crop edge
MIN_REV_S = 0.25          # brief anti-jitter dwell (0.25 s) without ever blocking real direction reversals
DEAD_FRAC = 0.06          # tight anti-jitter micro-deadband (+-6% of view) so the ball stays centered & reaches corners!
EDGE_URGENT = 160.0       # urgent margin from crop edge where fast catch-up engages


def _cinema_pan(
    target,
    ball_x_arr,
    has_ball,
    fps=30.0,
    view=VIEW,
    serve_frame=None,
    max_speed=MAX_SPEED,
    max_accel=MAX_ACCEL,
    min_rev_s=MIN_REV_S,
):
    """Ball-centered smooth horizontal pan controller with server-centered pre-serve lock and full corner reach.

    Fixes owner feedback on tall v8c (15 December 2026):
      1. Before `serve_frame`, locks rock-still centered on the first serve ball launch position near `serve_frame`
         (so a server standing near the right or left baseline is ALWAYS in view when serving!).
      2. Tight dead zone (`+-6%` of view) keeps the ball dead-center and allows full max-pan to `VX = 0` / `W - view`
         when play moves into deep corners.
      3. Responsive velocity + braking acceleration limits (`MAX_SPEED=560`, `URGENT_SPEED=1150`) keep pace with
         cross-court shots with zero overshoot and zero dizzying micro-jitter (`MIN_REV_S=0.25 s`).
    Pure.
    """
    n = len(target)
    if n == 0:
        return np.array([], float)
    vw = float(view)
    dt = 1.0 / max(float(fps), 1.0)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    dead = max(28.0, vw * DEAD_FRAC)
    urgent_off = max(dead + 20.0, vw * 0.5 - EDGE_URGENT)
    rev_frames = max(int(round(float(min_rev_s) * float(fps))), 1)

    lock_until = 0
    if serve_frame is not None:
        lock_until = max(0, min(n, int(serve_frame)))

    # Center pre-serve framing on the actual serve launch x (first ball sightings around serve_frame) so a server
    # near the left or right edge is ALWAYS cleanly in view before and at the serve!
    init_x = None
    if lock_until > 0:
        s_lo = max(0, lock_until - int(round(0.35 * fps)))
        s_hi = min(n, lock_until + int(round(1.5 * fps)))
        srv_ball = [float(ball_x_arr[i]) for i in range(s_lo, s_hi) if bool(has_ball[i]) and not np.isnan(ball_x_arr[i])]
        if srv_ball:
            init_x = float(np.median(srv_ball[:min(8, len(srv_ball))]))
    if init_x is None:
        init_slice = target[:max(1, lock_until)] if lock_until > 0 else target[:max(1, min(n, int(round(fps * 0.5))))]
        init_x = float(np.median(init_slice))
    cam = float(np.clip(init_x, lo_c, hi_c))
    vel = 0.0
    last_dir = 0
    last_move_k = -rev_frames * 2

    out = np.empty(n, float)
    for k in range(n):
        if k < lock_until:
            vel = 0.0
            out[k] = cam
            continue

        b_here = bool(has_ball[k]) and not np.isnan(ball_x_arr[k])
        ref_x = float(ball_x_arr[k]) if b_here else float(target[k])
        err = ref_x - cam

        # Dead zone: hold completely still while target stays inside the tight center micro-band.
        if abs(err) <= dead:
            des_err = 0.0
            urgent = False
        else:
            des_err = err - np.sign(err) * dead
            urgent = b_here and (abs(err) >= urgent_off)

        # Brief reversal dwell blocks 1-frame detection noise without delaying real direction changes.
        want_dir = 1 if des_err > 1.0 else (-1 if des_err < -1.0 else 0)
        if not urgent and want_dir != 0 and last_dir != 0 and want_dir != last_dir and (k - last_move_k) < rev_frames:
            des_err = 0.0
            want_dir = 0

        spd_cap = URGENT_SPEED if urgent else float(max_speed)
        acc_cap = URGENT_ACCEL if urgent else float(max_accel)

        # Braking-distance target velocity: smoothly decelerates to 0 right at the dead-zone boundary (zero overshoot).
        if abs(des_err) <= 0.5:
            v_des = 0.0
        else:
            v_brake = float(np.sqrt(2.0 * acc_cap * abs(des_err)))
            v_des = float(np.sign(des_err)) * min(spd_cap, v_brake)

        dv = float(np.clip(v_des - vel, -acc_cap * dt, acc_cap * dt))
        vel += dv
        if abs(vel) < 0.5 and abs(v_des) < 0.5:
            vel = 0.0

        cam = float(np.clip(cam + vel * dt, lo_c, hi_c))
        if (cam <= lo_c + 1e-6 and vel < 0.0) or (cam >= hi_c - 1e-6 and vel > 0.0):
            vel = 0.0

        if abs(vel) >= 12.0:
            cur_dir = 1 if vel > 0 else -1
            last_dir = cur_dir
            last_move_k = k

        out[k] = cam

    return out


def window(players, ball, fps=30.0, lo=None, hi=None, view=VIEW, ball_first=True, serve_frame=None):
    """The left edge of the window for each frame.

    `players`: desired center x from the players; `ball`: the ball's x or nan.
    When `ball_first=True` (default), short ball gaps are bridged/held and the camera tracks the ball centered
    via `_cinema_pan`, reaching full court corners [0 .. W - view] and centering on the server before serve_frame.
    """
    vw = float(view)
    want = np.asarray(players, float)
    n = len(want)
    if n == 0:
        return np.array([], float)

    base = _smooth(want, max(int(round(fps * 0.35)), 1))
    mid = base.copy()
    half = max(60.0, vw / 2.0 - min(MARGIN, vw * 0.28))

    b_raw = np.asarray(ball, float)[:n] if ball is not None else np.full(n, np.nan)
    if len(b_raw) < n:
        b_raw = np.concatenate([b_raw, np.full(n - len(b_raw), np.nan)])

    if ball_first:
        b, wt = bridge_ball(b_raw, fps=fps)
    else:
        b = b_raw
        wt = np.where(~np.isnan(b), 1.0, 0.0)

    has_b = wt > 0.0
    if not ball_first:
        if has_b.any():
            b_safe = np.where(has_b, b, mid)
            blended = mid + (BALL_PULL * wt) * (b_safe - mid)
            clamped_ball = np.clip(blended, b_safe - half, b_safe + half)
            target = np.where(wt >= 0.5, clamped_ball, blended)
            if lo is not None and hi is not None:
                lo_ = np.asarray(lo, float)[:n]
                hi_ = np.asarray(hi, float)[:n]
                if len(lo_) < n:
                    lo_ = np.concatenate([lo_, np.full(n - len(lo_), np.nan)])
                    hi_ = np.concatenate([hi_, np.full(n - len(hi_), np.nan)])
                fits_players = (~np.isnan(lo_)) & (~np.isnan(hi_)) & ((hi_ - lo_) <= vw - 2.0 * KEEP)
                a0 = hi_ + KEEP - vw / 2.0
                a1 = lo_ - KEEP + vw / 2.0
                p_lo, p_hi = np.minimum(a0, a1), np.maximum(a0, a1)
                target = np.where(fits_players, np.clip(target, p_lo, p_hi), target)
            mid = np.where(has_b, target, mid)
            mid = _smooth(mid, max(int(round(fps * 0.20)), 1))
        return np.clip(mid - vw / 2.0, 0.0, W - vw)

    # Smooth ball-centered pan: centers on server before serve, follows ball centered all the way into corners.
    if has_b.any():
        mid = _cinema_pan(
            base,
            b,
            wt >= 0.35,
            fps=fps,
            view=vw,
            serve_frame=serve_frame,
        )
    elif serve_frame is not None and int(serve_frame) > 0:
        sf = min(n, int(serve_frame))
        hold_c = float(np.median(mid[:sf]))
        mid[:sf] = hold_c
        mid = _cinema_pan(mid, np.full(n, np.nan), np.zeros(n, bool), fps=fps, view=vw, serve_frame=sf)
    else:
        mid = _cinema_pan(mid, np.full(n, np.nan), np.zeros(n, bool), fps=fps, view=vw, serve_frame=0)

    return np.clip(mid - vw / 2.0, 0.0, W - vw)


def flights_of(path):
    """The flights of a ball file (balllink.py), or [] when there is none."""
    try:
        d = np.load(path, allow_pickle=True)
        fl = d['flights']
    except (OSError, KeyError, ValueError):
        return [], 0.0, 30.0
    fl = fl.item() if fl.ndim == 0 else list(fl)
    return (json.loads(fl) if isinstance(fl, str) else fl), float(d['t0']), float(d['fps'])
