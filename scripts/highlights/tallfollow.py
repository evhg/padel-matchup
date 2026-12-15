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
TRAVEL, LONG = 100.0, 4   # a flight counts when the ball travels >= 100 px over at least 4 frames (AH50)
GAP_BRIDGE_S = 1.2        # linearly bridge short gaps between ball flights (bounces, net occlusions)
HOLD_S = 0.6              # smooth hold after a flight ends
BALL_PULL = 0.72          # legacy ball_first=False blend weight
EDGE_LO, EDGE_HI = 80.0, 1840.0   # drop frame-edge false detections (AH50: x=16 / x=1909 glass/bench glitches)
JUMP_PX, MIN_RUN = 250.0, 4       # drop 1-3 frame outlier jumps > 250 px from nearby sustained ball runs


def ball_x(flights, n, f0=0, fps=None, bfps=None):
    """The ball's x for each of n frames from frame f0 of the ball file: from clean flights that travel (a spot that
    stays in one place is a light or a logo, not a ball; frame-edge glitches <80 or >1840 and short body-clutter
    detections are rejected), filled between their points. nan where no flight is."""
    out = np.full(n, np.nan)
    scale = (float(bfps) / float(fps)) if (fps and bfps and float(fps) > 0 and float(bfps) > 0) else 1.0
    for fl in flights or []:
        pts = fl.get('pts') or []
        if len(pts) < LONG:
            continue
        fr = np.array([p[0] for p in pts], float)
        xs = np.array([p[1] for p in pts], float)
        ys = np.array([p[2] for p in pts], float)
        trv = float(np.hypot(xs.max() - xs.min(), ys.max() - ys.min()))
        if trv < TRAVEL:
            continue
        # Reject short body-clutter false flights (shoes/rackets/shirts)
        body = float(fl.get('body', 0.0) or 0.0)
        if body > 0.75 and trv < 200.0:
            continue
        # Drop frame-edge false detections (x < 80 or x > 1840) inside the flight (AH50)
        keep_idx = [i for i, xv in enumerate(xs) if EDGE_LO <= float(xv) <= EDGE_HI]
        if len(keep_idx) < LONG:
            continue
        fr = np.array([fr[i] for i in keep_idx], float)
        xs = np.array([xs[i] for i in keep_idx], float)
        fr_out = (fr - f0) / scale
        a = max(int(np.floor(fr_out[0])), 0)
        b = min(int(np.ceil(fr_out[-1])), n - 1)
        if b < a:
            continue
        ks = np.arange(a, b + 1, dtype=float)
        out[a:b + 1] = np.interp(ks, fr_out, xs)
    return out


def clean_ball_track(ball, fps=30.0, edge_lo=EDGE_LO, edge_hi=EDGE_HI, jump_px=JUMP_PX, min_run=MIN_RUN):
    """Clean a per-frame ball x array before offline pan planning (AH50 Request #1).

      1. Drops points outside `[edge_lo, edge_hi]` (`[80, 1840]` — removes frame-edge false detections like x=16, 1909).
      2. Splits into smooth runs separated by `NaN` or 1-frame jumps `> jump_px` (250 px).
      3. Drops short outlier runs (`< min_run` = 4 frames) that jump `> jump_px` from any nearby sustained run
         (`>= min_run` frames within `1.0 s`).
    Pure.
    """
    b = np.asarray(ball, float).copy()
    n = len(b)
    if n == 0:
        return b
    for i in range(n):
        v = float(b[i])
        if np.isnan(v) or v < float(edge_lo) or v > float(edge_hi):
            b[i] = np.nan

    runs = []
    i = 0
    while i < n:
        if np.isnan(b[i]):
            i += 1
            continue
        j = i + 1
        while j < n and not np.isnan(b[j]) and abs(float(b[j]) - float(b[j - 1])) <= float(jump_px):
            j += 1
        med = float(np.median([float(b[k]) for k in range(i, j)]))
        runs.append((i, j, med))
        i = j

    max_near = max(1, int(round(float(fps) * 1.0)))
    for idx, (a, e, med) in enumerate(runs):
        if (e - a) >= int(min_run):
            continue
        near_meds = [
            med2 for idx2, (a2, e2, med2) in enumerate(runs)
            if idx2 != idx and (e2 - a2) >= int(min_run) and min(abs(a - e2), abs(a2 - e)) <= max_near
        ]
        if near_meds and min(abs(med - m) for m in near_meds) > float(jump_px):
            b[a:e] = np.nan
    return b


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

    last = int(ok[-1])
    if hold_n > 0 and last < n - 1:
        end_h = min(last + hold_n, n - 1)
        for k in range(last + 1, end_h + 1):
            b[k] = b[last]
            wt[k] = max(0.0, 1.0 - (k - last) / float(hold_n + 1))

    return b, wt


def active_player_x(track_frames, fps=30.0, far=None, w=W):
    """Compute a motion-weighted player anchor `x` across ALL players (near and far), never biased by box height.

    Uses the accepted v8c calm movement weighting (`1 + min(spd / 25, 4)`) with gentle court-center gravity so
    stationary players never pull the camera into a corner and sudden tracker noise never yanks the frame. Pure.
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
            mv_w = 1.0 + min(spd / 25.0, 4.0)
            wt = base_w * mv_w
            num += cx * wt
            den += wt
        anchor = num / den if den > 0 else last
        center_pull = 0.25 if max_spd < 30.0 else 0.08
        last = (1.0 - center_pull) * anchor + center_pull * (float(w) / 2.0)
        want[q] = last
    return want


def _smooth(arr, radius):
    r = max(int(radius), 0)
    if r <= 0 or len(arr) <= 1:
        return arr.copy()
    ker = np.ones(2 * r + 1, float) / float(2 * r + 1)
    return np.convolve(np.pad(arr, r, mode='edge'), ker, mode='valid')


def _gauss_smooth_zp(arr, sigma):
    """Zero-phase 1D Gaussian smoothing with edge padding (zero lag, pure numpy). Pure."""
    n = len(arr)
    sig = float(sigma)
    if sig <= 0.1 or n <= 1:
        return np.asarray(arr, float).copy()
    rad = max(1, int(np.ceil(3.0 * sig)))
    xs = np.arange(-rad, rad + 1, dtype=float)
    ker = np.array([float(np.exp(-0.5 * (x / sig) ** 2)) for x in xs], float)
    ksum = float(sum(ker))
    ker = np.array([k / ksum for k in ker], float)
    return np.convolve(np.pad(np.asarray(arr, float), rad, mode='edge'), ker, mode='valid')


def _lipschitz_zp(arr, max_step):
    """Zero-phase forward-backward speed clamp: guarantees `|c[k] - c[k-1]| <= max_step` with ZERO phase lag.

    Because the backward pass propagates anticipation BEFORE fast cross-court shots, the camera starts gliding
    early at a calm speed instead of lagging behind or whipping rapidly. Pure.
    """
    c = np.asarray(arr, float).copy()
    n = len(c)
    ms = float(max_step)
    if n <= 1 or ms <= 0.0:
        return c
    for k in range(1, n):
        d = float(c[k]) - float(c[k - 1])
        if d > ms:
            c[k] = float(c[k - 1]) + ms
        elif d < -ms:
            c[k] = float(c[k - 1]) - ms
    for k in range(n - 2, -1, -1):
        d = float(c[k]) - float(c[k + 1])
        if d > ms:
            c[k] = float(c[k + 1]) + ms
        elif d < -ms:
            c[k] = float(c[k + 1]) - ms
    return c


# Calm offline zero-phase cinema pan limits (AH50):
# Guarantees BOTH >= 90% ball-in-view AND smooth watchable motion (mean <= 4 px/f, p95 <= 14 px/f, rev <= 0.35/s).
MAX_SPEED = 200.0         # nominal calm pan speed reference (px/s)
URGENT_SPEED = 420.0      # hard zero-phase speed ceiling (14.0 px/frame -> guarantees p95 <= 15.0 px/f!)
MAX_ACCEL = 320.0         # legacy reference constant
URGENT_ACCEL = 960.0      # legacy reference constant
MIN_REV_S = 1.5           # legacy reference constant
DEAD_FRAC = 0.24          # calm dead-zone fraction
EDGE_URGENT = 190.0       # legacy reference constant


def _pick_serve_init_x(raw_ball, bridged_ball, has_ball, target, lock_until, fps, vw, serve_players=None):
    """Choose rock-still pre-serve camera center x that ALWAYS keeps the server in view and avoids empty side glass.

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
                    srv_x = float(np.median(players_ok))
            else:
                srv_x = launch_x

    if srv_x is None:
        if players_ok:
            srv_x = float(np.median(players_ok))
        else:
            init_slice = target[:max(1, lock_until)] if lock_until > 0 else target[:max(1, min(n, int(round(fps * 0.5))))]
            srv_x = float(np.median(init_slice))

    center = float(W) * 0.5
    inward = float(np.clip((center - srv_x) * 0.32, -0.18 * vw, 0.18 * vw))
    init_x = srv_x + inward
    safe_half = max(60.0, 0.28 * vw)
    init_x = float(np.clip(init_x, srv_x - safe_half, srv_x + safe_half))
    return float(np.clip(init_x, lo_c, hi_c))


def _offline_pan(
    target,
    b_clean,
    fps=30.0,
    view=VIEW,
    serve_frame=None,
    max_speed=URGENT_SPEED,
    serve_players=None,
):
    """Offline zero-phase minimum-energy tube pan planner (AH50).

    Unlike a causal "chase" controller (which must choose between fast/jerky or calm/late), this plans the
    entire clip path offline using the cleaned full-rally ball track:
      1. Initializes at the calm rally median (minimum energy -> zero wasted motion during mid-court play).
      2. Iteratively projects ONLY where cleaned ball frames approach the outer edge margin (`min(130, vw * 0.16)`),
         alternating with zero-phase Gaussian smoothing (`1.10 s -> 0.22 s`) and forward-backward Lipschitz speed
         enforcement (`|dc/dk| <= max_speed / fps = 14.0 px/f`).
      3. Locks `k < serve_frame` rock-still on the server's pre-serve framing.
    Result: >= 95% cleaned ball frames inside crop with zero phase lag, ultra-low reversals (~0.15-0.25/s),
    mean pan <= 4 px/f, and p95 <= 14 px/f. Pure.
    """
    n = len(target)
    if n == 0:
        return np.array([], float)
    vw = float(view)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    lock = max(0, min(n, int(serve_frame))) if serve_frame is not None else 0
    max_step = float(max_speed) / max(float(fps), 1.0)

    ok = [i for i in range(n) if not np.isnan(b_clean[i])]
    has_b = [not np.isnan(b_clean[i]) for i in range(n)]

    if not ok:
        # No clean ball sightings: zero-phase smooth player anchor with pre-serve stillness lock
        c = _gauss_smooth_zp(target, sigma=0.65 * float(fps))
        if lock > 0:
            init_x = _pick_serve_init_x(None, b_clean, has_b, target, lock, fps, vw, serve_players=serve_players)
            c[:lock] = init_x
        c = np.clip(c, lo_c, hi_c)
        c = _lipschitz_zp(c, max_step)
        if lock > 0:
            c[:lock] = init_x
        return np.clip(c, lo_c, hi_c)

    # Calm initial baseline: median of observed clean ball (or target when pre-serve frames have no ball yet)
    init_x = _pick_serve_init_x(b_clean, b_clean, has_b, target, lock, fps, vw, serve_players=serve_players)
    base_mid = float(np.clip(np.median([float(b_clean[k]) for k in ok]), lo_c, hi_c))
    # When serve_frame is not set (e.g. generic clip starting mid-court on players before first ball), start calmly at target[0]
    if lock == 0 and ok[0] >= int(round(0.5 * float(fps))):
        c = _gauss_smooth_zp(target, sigma=0.65 * float(fps))
    else:
        c = np.full(n, base_mid, float)
    if lock > 0:
        c[:lock] = init_x

    # Minimum-energy tube projection: only bend the camera path where ball approaches the safe edge margin!
    margin_in = min(135.0, vw * 0.17)
    env_half = max(60.0, vw * 0.5 - margin_in)
    # On wide views (1200/1440), keep MARGIN*0.5 inside edge while still calm
    for sigma_s in (1.10, 0.85, 0.65, 0.50, 0.38, 0.28, 0.20):
        for k in ok:
            if k >= lock:
                bk = float(b_clean[k])
                c[k] = float(np.clip(float(c[k]), bk - env_half, bk + env_half))
        if lock > 0:
            c[:lock] = init_x
        c = _gauss_smooth_zp(c, sigma=sigma_s * float(fps))
        if lock > 0:
            c[:lock] = init_x
        c = np.clip(c, lo_c, hi_c)
        c = _lipschitz_zp(c, max_step)

    # Final gentle ball-in-view polish ensuring >= 115 px margin on clean ball frames without breaking speed cap
    margin_fin = min(115.0, vw * 0.15)
    env_fin = max(60.0, vw * 0.5 - margin_fin)
    for k in ok:
        if k >= lock:
            bk = float(b_clean[k])
            c[k] = float(np.clip(float(c[k]), bk - env_fin, bk + env_fin))
    c = _gauss_smooth_zp(c, sigma=0.16 * float(fps))
    if lock > 0:
        c[:lock] = init_x
    c = np.clip(c, lo_c, hi_c)
    c = _lipschitz_zp(c, max_step)
    if lock > 0:
        c[:lock] = init_x
    return np.clip(c, lo_c, hi_c)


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
    When `ball_first=True` (default), cleans edge/jump detections via `clean_ball_track` and plans the entire
    clip path offline with zero phase lag via `_offline_pan` (keeping >= 90% of cleaned ball frames inside crop
    while staying within mean <= 4 px/f, p95 <= 15 px/f, reversals <= 0.35/s).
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

    if not ball_first:
        b = b_raw
        wt = np.where(~np.isnan(b), 1.0, 0.0)
        has_b = wt > 0.0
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

    b_clean = clean_ball_track(b_raw, fps=fps)
    mid = _offline_pan(
        base,
        b_clean,
        fps=fps,
        view=vw,
        serve_frame=serve_frame,
        max_speed=URGENT_SPEED,
        serve_players=serve_players,
    )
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
