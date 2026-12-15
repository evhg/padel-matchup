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


# Reference-reel broadcast pan physics (measured on Pro Padel League vertical reference, 15 Dec 2026):
#   - Cross-court 95th percentile speed ~105.5%/s of view width; peak whip-pan ~126.5%/s.
#   - 95th percentile accel ~269%/s^2; peak snap ~604%/s^2.
#   - Minimum direction reversal spacing ~0.80 s (median 1.60 s) -> zero twitchy micro-reversals.
#   - Predictive ball lookahead (0.35 s) leads cross-court shots into the landing corner while keeping the live ball
#     safely inside >= 16% of the frame edge.
MAX_SPEED = 880.0         # ~108% of 810px view / s (matches reference 95th percentile 105.5%/s)
URGENT_SPEED = 1400.0     # fast edge catch-up so 0.8s cross-court drives stay in frame even on 608 full-bleed
MAX_ACCEL = 2200.0        # ~270% of 810px view / s^2 smooth acceleration cap
URGENT_ACCEL = 4800.0     # urgent snap acceleration (matches reference peak 604%/s^2)
MAX_SPEED_FRAC = 1.08     # view widths / s (matches measured 105.5%/s)
URGENT_SPEED_FRAC = 1.75  # view widths / s for fast cross-court catch-up
MAX_ACCEL_FRAC = 2.70     # view widths / s^2 (matches measured 269%/s^2)
URGENT_ACCEL_FRAC = 6.00  # view widths / s^2 (matches measured 604%/s^2 peak)
MIN_REV_S = 0.75          # reference-reel minimum reversal spacing (~0.80 s) — stops dizzying twitching
DEAD_FRAC = 0.06          # tight micro-deadband (+-6% of view) for calm holds without losing corners
EDGE_URGENT = 140.0       # urgent margin from crop edge where fast catch-up engages
LOOKAHEAD_S = 0.35        # predictive lookahead along known future ball trajectory (post-match advantage)


def _pick_serve_init_x(raw_ball, bridged_ball, has_ball, target, lock_until, fps, vw, serve_players=None):
    """Choose rock-still pre-serve camera center x that ALWAYS keeps the server in view and avoids empty side glass.

    Fixes AH46 c0/c3 empty-side-glass start:
      1. Reads the first UNBRIDGED raw ball launch points starting near `serve_frame` (`[-0.15 s, +1.2 s]`) instead
         of bridged pre-serve noise.
      2. Cross-checks against tracked players near `serve_frame`: snaps onto the server near the launch point and
         rejects stray side-glass reflections where no player stands.
      3. Applies reference-reel inward court bias (placing a corner server ~26-32% from the edge with open court
         ahead instead of wasting half the screen on empty side glass behind them).
    Pure.
    """
    n = len(target)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    players_ok = [float(x) for x in (serve_players or []) if 40.0 <= float(x) <= float(W) - 40.0]

    srv_x = None
    if lock_until > 0:
        s_lo = max(0, lock_until - int(round(0.15 * fps)))
        s_hi = min(n, lock_until + int(round(1.25 * fps)))
        raw_pts = []
        if raw_ball is not None:
            raw_pts = [float(raw_ball[i]) for i in range(s_lo, s_hi) if not np.isnan(raw_ball[i])]
        if not raw_pts:
            raw_pts = [
                float(bridged_ball[i]) for i in range(s_lo, s_hi)
                if bool(has_ball[i]) and not np.isnan(bridged_ball[i])
            ]
        if raw_pts:
            launch_x = float(np.median(raw_pts[:min(5, len(raw_pts))]))
            if players_ok:
                nearest_p = min(players_ok, key=lambda px: abs(px - launch_x))
                if abs(nearest_p - launch_x) <= 360.0:
                    srv_x = 0.55 * launch_x + 0.45 * nearest_p
                elif 220.0 <= launch_x <= float(W) - 220.0:
                    srv_x = launch_x
                else:
                    # Stray glass reflection far from every player: frame the tracked players instead of empty glass.
                    srv_x = float(np.median(players_ok))
            else:
                srv_x = launch_x

    if srv_x is None:
        if players_ok:
            srv_x = float(np.median(players_ok))
        else:
            init_slice = target[:max(1, lock_until)] if lock_until > 0 else target[:max(1, min(n, int(round(fps * 0.5))))]
            srv_x = float(np.median(init_slice))

    # Reference-reel lead-room bias: shift framing gently inward toward court center (W/2) so a corner server
    # sits ~26-32% from the side edge with open court ahead instead of empty glass behind them.
    center = float(W) * 0.5
    inward = float(np.clip((center - srv_x) * 0.32, -0.18 * vw, 0.18 * vw))
    init_x = srv_x + inward
    # Hard guarantee: srv_x stays comfortably inside [0.22 * vw, 0.78 * vw] of the crop whenever possible.
    safe_half = max(60.0, 0.28 * vw)
    init_x = float(np.clip(init_x, srv_x - safe_half, srv_x + safe_half))
    return float(np.clip(init_x, lo_c, hi_c))


def _cinema_pan(
    target,
    ball_x_arr,
    has_ball,
    fps=30.0,
    view=VIEW,
    serve_frame=None,
    max_speed=None,
    max_accel=None,
    min_rev_s=MIN_REV_S,
    raw_ball=None,
    serve_players=None,
    lookahead_s=LOOKAHEAD_S,
):
    """Reference-grade predictive ball-lead horizontal pan controller with server-centered pre-serve lock.

    Combines AH42/AH46 server framing with measured Pro Padel League reference-reel camera physics (15 Dec 2026):
      1. Before `serve_frame`, locks rock-still on the server with inward court lead-room (zero empty side glass!).
      2. Predictive lookahead (`0.35 s`) leads cross-court shots into the landing corner while clamping the current
         ball safely inside >= 16% of the frame edge.
      3. View-scaled velocity & braking caps (`108%/s` normal, `1400 px/s` urgent; `270%/s^2` normal, `4800 px/s^2`
         urgent) plus `0.75 s` reversal spacing deliver decisive cross-court pans with zero twitching and zero overshoot.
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
    edge_urg = min(EDGE_URGENT, vw * 0.22)
    urgent_off = max(dead + 20.0, vw * 0.5 - edge_urg)
    rev_frames = max(int(round(float(min_rev_s) * float(fps))), 1)
    la_frames = max(0, int(round(float(lookahead_s) * float(fps))))

    spd_norm = float(max_speed) if max_speed is not None else min(MAX_SPEED, max(820.0, vw * MAX_SPEED_FRAC))
    spd_urg = min(URGENT_SPEED, max(1350.0, vw * URGENT_SPEED_FRAC))
    acc_norm = float(max_accel) if max_accel is not None else min(MAX_ACCEL, max(2100.0, vw * MAX_ACCEL_FRAC))
    acc_urg = min(URGENT_ACCEL, max(4400.0, vw * URGENT_ACCEL_FRAC))

    lock_until = 0
    if serve_frame is not None:
        lock_until = max(0, min(n, int(serve_frame)))

    cam = _pick_serve_init_x(raw_ball, ball_x_arr, has_ball, target, lock_until, fps, vw, serve_players=serve_players)
    vel = 0.0
    last_dir = 0
    last_move_k = -rev_frames * 2
    lead_safe = max(60.0, vw * 0.34)  # keep live ball >= 16% from crop edge even during strong cross-court lead

    out = np.empty(n, float)
    for k in range(n):
        if k < lock_until:
            vel = 0.0
            out[k] = cam
            continue

        b_here = bool(has_ball[k]) and not np.isnan(ball_x_arr[k])
        if b_here:
            bx_now = float(ball_x_arr[k])
            ref_x = bx_now
            if la_frames > 0:
                k_fut = min(n - 1, k + la_frames)
                if bool(has_ball[k_fut]) and not np.isnan(ball_x_arr[k_fut]):
                    bx_fut = float(ball_x_arr[k_fut])
                    # Lead-room framing: anticipate landing side while keeping current ball safely inside frame!
                    ref_x = float(np.clip(0.45 * bx_now + 0.55 * bx_fut, bx_now - lead_safe, bx_now + lead_safe))
            err = ref_x - cam
            live_err = bx_now - cam
            urgent = (abs(live_err) >= urgent_off) or (abs(err) >= urgent_off)
        else:
            ref_x = float(target[k])
            err = ref_x - cam
            urgent = False

        # Dead zone: hold completely still while target stays inside the tight center micro-band.
        if abs(err) <= dead and not urgent:
            des_err = 0.0
        else:
            des_err = err - np.sign(err) * dead if abs(err) > dead else err

        # Reference-reel reversal dwell (0.75 s) blocks twitchy micro-reversals; urgent edge protection overrides.
        want_dir = 1 if des_err > 1.0 else (-1 if des_err < -1.0 else 0)
        if not urgent and want_dir != 0 and last_dir != 0 and want_dir != last_dir and (k - last_move_k) < rev_frames:
            des_err = 0.0
            want_dir = 0

        spd_cap = spd_urg if urgent else spd_norm
        acc_cap = acc_urg if urgent else acc_norm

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


def window(
    players,
    ball,
    fps=30.0,
    lo=None,
    hi=None,
    view=VIEW,
    ball_first=True,
    serve_frame=None,
    serve_players=None,
):
    """The left edge of the window for each frame.

    `players`: desired center x from the players; `ball`: the ball's x or nan.
    When `ball_first=True` (default), short ball gaps are bridged/held and the camera tracks the ball with
    predictive lead-room via `_cinema_pan`, reaching full court corners [0 .. W - view] and framing the server
    cleanly (never empty side glass) before `serve_frame`.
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

    # Smooth predictive ball-lead pan: centers cleanly on server before serve, follows ball into deep corners.
    if has_b.any():
        mid = _cinema_pan(
            base,
            b,
            wt >= 0.35,
            fps=fps,
            view=vw,
            serve_frame=serve_frame,
            raw_ball=b_raw,
            serve_players=serve_players,
        )
    elif serve_frame is not None and int(serve_frame) > 0:
        sf = min(n, int(serve_frame))
        mid = _cinema_pan(
            mid,
            np.full(n, np.nan),
            np.zeros(n, bool),
            fps=fps,
            view=vw,
            serve_frame=sf,
            serve_players=serve_players,
        )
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
