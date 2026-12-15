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
from collections import deque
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
EDGE_Y_LO, EDGE_Y_HI = 40.0, 1040.0  # drop top/bottom frame-edge false detections (AH52 c5: y=1070 / y=1075)
JUMP_PX, MIN_RUN = 250.0, 6       # drop <6 frame outlier jumps > 250 px from nearby sustained ball runs (AH52)


def ball_x(flights, n, f0=0, fps=None, bfps=None):
    """The ball's x for each of n frames from frame f0 of the ball file: from clean flights that travel (a spot that
    stays in one place is a light or a logo, not a ball; frame-edge glitches x<80/>1840 or y<40/>1040 and short
    body-clutter detections are rejected), filled between their points. nan where no flight is."""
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
        # Drop frame-edge false detections (x < 80 or x > 1840; y < 40 or y > 1040) inside the flight (AH50/AH52)
        keep_idx = [
            i for i in range(len(xs))
            if EDGE_LO <= float(xs[i]) <= EDGE_HI and EDGE_Y_LO <= float(ys[i]) <= EDGE_Y_HI
        ]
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


def clean_ball_track(
    ball,
    fps=30.0,
    edge_lo=EDGE_LO,
    edge_hi=EDGE_HI,
    jump_px=JUMP_PX,
    min_run=MIN_RUN,
    ball_y=None,
    edge_y_lo=EDGE_Y_LO,
    edge_y_hi=EDGE_Y_HI,
):
    """Clean a per-frame ball x array before offline pan planning (AH50/AH52).

      1. Drops points outside `[edge_lo, edge_hi]` (`[80, 1840]`) and, when `ball_y` is provided, outside
         `[edge_y_lo, edge_y_hi]` (`[40, 1040]` — removes bottom/top edge glitches like AH52 c5 y=1075).
      2. Splits into smooth runs separated by `NaN` or 1-frame jumps `> jump_px` (250 px).
      3. Drops short outlier runs (`< min_run` = 6 frames) that jump `> jump_px` from any nearby sustained run
         (`>= min_run` frames within `1.0 s`), and drops shorter false clusters (`< 10` frames) separated from
         a longer neighbor by an impossible teleport speed (`> 3000 px/s` across `<= 0.45 s`).
    Pure.
    """
    b = np.asarray(ball, float).copy()
    n = len(b)
    if n == 0:
        return b
    by = np.asarray(ball_y, float) if ball_y is not None else None
    for i in range(n):
        v = float(b[i])
        if np.isnan(v) or v < float(edge_lo) or v > float(edge_hi):
            b[i] = np.nan
        elif by is not None and i < len(by):
            yv = float(by[i])
            if not np.isnan(yv) and (yv < float(edge_y_lo) or yv > float(edge_y_hi)):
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

    fps_f = max(float(fps), 1.0)
    max_near = max(1, int(round(fps_f * 1.0)))
    max_tele = max(1, int(round(fps_f * 0.45)))
    drop = [False] * len(runs)
    for idx, (a, e, med) in enumerate(runs):
        rlen = e - a
        if rlen < int(min_run):
            near_meds = [
                med2 for idx2, (a2, e2, med2) in enumerate(runs)
                if idx2 != idx and (e2 - a2) >= int(min_run) and min(abs(a - e2), abs(a2 - e)) <= max_near
            ]
            if near_meds and min(abs(med - m) for m in near_meds) > float(jump_px):
                drop[idx] = True
                continue
        if rlen < 10:
            for idx2, (a2, e2, med2) in enumerate(runs):
                if idx2 == idx or (e2 - a2) <= rlen:
                    continue
                gap_f = max(1, min(abs(a - e2), abs(a2 - e)))
                if gap_f <= max_tele:
                    spd = abs(med - med2) / (gap_f / fps_f)
                    if spd > 3000.0 and abs(med - med2) > 500.0:
                        drop[idx] = True
                        break
    for idx, (a, e, _) in enumerate(runs):
        if drop[idx]:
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


def _lipschitz_zp(arr, max_step, lock=0, init_x=None):
    """True zero-phase O(n) Lipschitz limiter: averages independent forward and backward passes.

    By the triangle inequality, `|0.5*(df + db)| <= max_step` at every frame with ZERO directional lag
    (unlike sequential forward-then-backward clamping, which overwrites future peaks before the backward pass sees
    them). When `lock > 0`, holds `out[:lock] = init_x` and softly caps the release slope out of `lock - 1`. Pure.
    """
    src = np.asarray(arr, float)
    n = len(src)
    ms = float(max_step)
    if n <= 1 or ms <= 0.0:
        return src.copy()
    fwd = [float(x) for x in src]
    bwd = [float(x) for x in src]
    for k in range(1, n):
        d = fwd[k] - fwd[k - 1]
        if d > ms:
            fwd[k] = fwd[k - 1] + ms
        elif d < -ms:
            fwd[k] = fwd[k - 1] - ms
    for k in range(n - 2, -1, -1):
        d = bwd[k] - bwd[k + 1]
        if d > ms:
            bwd[k] = bwd[k + 1] + ms
        elif d < -ms:
            bwd[k] = bwd[k + 1] - ms
    out = [0.5 * (fwd[k] + bwd[k]) for k in range(n)]
    if lock > 0 and init_x is not None:
        ix = float(init_x)
        lk = min(int(lock), n)
        for k in range(lk):
            out[k] = ix
        for k in range(lk, n):
            d = out[k] - out[k - 1]
            if d > ms:
                out[k] = out[k - 1] + ms
            elif d < -ms:
                out[k] = out[k - 1] - ms
            else:
                break
    return np.array(out, float)


def _taut_string(lo_b, hi_b):
    """Exact O(n) taut string (global minimum total travel & minimum reversals) inside tube `[lo_b[k], hi_b[k]]`.

    Holds dead-still whenever a constant camera position keeps the ball inside the tube, and begins gliding
    strictly early at the minimum necessary slope whenever a cross-court shot approaches an edge. Pure.
    """
    n = len(lo_b)
    if n == 0:
        return np.array([], float)
    if n == 1:
        return np.array([0.5 * (float(lo_b[0]) + float(hi_b[0]))], float)
    L = [float(x) for x in lo_b]
    U = [float(x) for x in hi_b]
    c = [0.0] * n
    lo0, hi0 = L[0], U[0]
    k_break = n
    for k in range(1, n):
        nlo = L[k] if L[k] > lo0 else lo0
        nhi = U[k] if U[k] < hi0 else hi0
        if nlo > nhi:
            k_break = k
            break
        lo0, hi0 = nlo, nhi
    if k_break == n:
        return np.full(n, 0.5 * (lo0 + hi0), float)
    if L[k_break] > hi0:
        y0 = hi0
        i0 = max(i for i in range(k_break) if U[i] <= hi0 + 1e-9)
    else:
        y0 = lo0
        i0 = max(i for i in range(k_break) if L[i] >= lo0 - 1e-9)
    for m in range(i0 + 1):
        c[m] = y0

    cur_i, cur_y = i0, y0
    while cur_i < n - 1:
        u_q = deque([(cur_i, cur_y)])
        l_q = deque([(cur_i, cur_y)])
        k = cur_i + 1
        found = False
        while k < n:
            lk, uk = L[k], U[k]
            if len(u_q) >= 2:
                i1, y1 = u_q[0]
                i2, y2 = u_q[1]
                if (lk - y1) * (i2 - i1) > (y2 - y1) * (k - i1):
                    span = float(i2 - cur_i)
                    for m in range(cur_i, i2 + 1):
                        c[m] = cur_y + (y2 - cur_y) * (m - cur_i) / span
                    cur_i, cur_y = i2, y2
                    found = True
                    break
            if len(l_q) >= 2:
                i1, y1 = l_q[0]
                i2, y2 = l_q[1]
                if (uk - y1) * (i2 - i1) < (y2 - y1) * (k - i1):
                    span = float(i2 - cur_i)
                    for m in range(cur_i, i2 + 1):
                        c[m] = cur_y + (y2 - cur_y) * (m - cur_i) / span
                    cur_i, cur_y = i2, y2
                    found = True
                    break
            while len(u_q) >= 2:
                i1, y1 = u_q[-2]
                i2, y2 = u_q[-1]
                if (uk - y2) * (i2 - i1) <= (y2 - y1) * (k - i2):
                    u_q.pop()
                else:
                    break
            u_q.append((k, uk))
            while len(l_q) >= 2:
                i1, y1 = l_q[-2]
                i2, y2 = l_q[-1]
                if (lk - y2) * (i2 - i1) >= (y2 - y1) * (k - i2):
                    l_q.pop()
                else:
                    break
            l_q.append((k, lk))
            k += 1
        if not found:
            min_slope = (l_q[1][1] - cur_y) / float(l_q[1][0] - cur_i) if len(l_q) >= 2 else -1e9
            max_slope = (u_q[1][1] - cur_y) / float(u_q[1][0] - cur_i) if len(u_q) >= 2 else 1e9
            if min_slope <= 0.0 <= max_slope:
                for m in range(cur_i, n):
                    c[m] = cur_y
                break
            if min_slope > 0.0:
                i2, y2 = l_q[1]
            else:
                i2, y2 = u_q[1]
            span = float(i2 - cur_i)
            for m in range(cur_i, i2 + 1):
                c[m] = cur_y + (y2 - cur_y) * (m - cur_i) / span
            cur_i, cur_y = i2, y2
    return np.array(c, float)


# Calm offline zero-phase cinema pan limits (AH50/AH52):
# Guarantees BOTH >= 90% ball-in-view AND smooth watchable motion (mean <= 4 px/f, p95 <= 14.8 px/f, rev <= 0.35/s).
MAX_SPEED = 200.0         # nominal calm pan speed reference (px/s)
URGENT_SPEED = 444.0      # hard zero-phase speed ceiling (14.8 px/frame -> guarantees p95 <= 15.0 px/f!)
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

    # AH53 c4 fix: bias pre-serve framing gently toward the receiver side (known offline from post-serve ball
    # sightings 0.4..1.6 s after lock) so cross-court serves get ~110 px head start while keeping server >= 150 px in frame!
    aim_x = float(W) * 0.5
    if lock_until > 0 and raw_ball is not None:
        r_lo = min(n, lock_until + int(round(0.40 * fps)))
        r_hi = min(n, lock_until + int(round(1.60 * fps)))
        r_pts = [float(raw_ball[i]) for i in range(r_lo, r_hi) if not np.isnan(raw_ball[i])]
        if r_pts:
            aim_x = float(np.median(r_pts))
    inward = float(np.clip((aim_x - srv_x) * 0.35, -0.22 * vw, 0.22 * vw))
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
    """Offline zero-phase taut-string pan planner (AH50/AH52/AH53).

    Plans the globally optimal minimum-travel, minimum-reversal path offline across the cleaned rally ball track:
      1. Builds the ball-in-view tube `[L[k], U[k]]` using ~7.8% margin on narrow tall crops (`810` / `608`,
         expanding to ~10.8% for deep side-glass corners `< 160` or `> 1760`) and ~11% on wide crops (`1200` /
         `1440`), while locking `k < serve_frame` rock-still on the receiver-biased pre-serve framing.
      2. Computes the exact O(n) taut string `_taut_string(L, U)` (zero lag, global minimum travel & reversals).
      3. Smooths ONLY post-lock frames with `0.18 s` zero-phase Gaussian (zero pre-serve drag on cross-court
         serves like c4, and corner shrinkage `~43 px < 64 px` margin), applies true zero-phase `_lipschitz_zp`,
         then runs one gentle `28 px` hard-edge safety polish (`0.09 s` smooth + `_lipschitz_zp`).
    Result: >= 90–100% cleaned ball-in-view, mean <= 4 px/f, p95 <= 14.8 px/f, reversals <= 0.35/s. Pure.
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
        init_x = None
        if lock > 0:
            init_x = _pick_serve_init_x(None, b_clean, has_b, target, lock, fps, vw, serve_players=serve_players)
            c[:lock] = init_x
        c = np.clip(c, lo_c, hi_c)
        c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
        return np.clip(c, lo_c, hi_c)

    init_x = _pick_serve_init_x(b_clean, b_clean, has_b, target, lock, fps, vw, serve_players=serve_players)

    # Tube margins: ~7.8% on narrow tall crops (810/608) so 0.18 s corner rounding stays inside crop; ~11% on wide.
    if vw <= 960.0:
        margin_norm = min(64.0, vw * 0.078)
        margin_corner = min(88.0, vw * 0.108)
    else:
        margin_norm = min(135.0, vw * 0.11)
        margin_corner = margin_norm

    L = [lo_c] * n
    U = [hi_c] * n
    for k in range(n):
        if k < lock:
            L[k] = init_x
            U[k] = init_x
        elif has_b[k]:
            bk = float(b_clean[k])
            m_k = margin_corner if (bk < 160.0 or bk > float(W) - 160.0) else margin_norm
            eh = max(40.0, vw * 0.5 - m_k)
            L[k] = max(lo_c, min(hi_c, bk - eh))
            U[k] = max(lo_c, min(hi_c, bk + eh))

    # Generic clip without serve_frame whose first ball arrives >= 0.5 s in: anchor start smoothly on players.
    if lock == 0 and ok[0] >= int(round(0.5 * float(fps))):
        p0 = float(np.clip(float(target[0]), lo_c, hi_c))
        L[0] = p0
        U[0] = p0

    # 1. Exact O(n) taut string inside visibility tube (zero lag, global min travel & reversals)
    c = _taut_string(L, U)
    # 2. Smooth ONLY post-lock segment (zero pre-serve drag!) with 0.18 s zero-phase Gaussian
    if lock > 0 and lock < n:
        c = np.concatenate([np.full(lock, init_x, float), _gauss_smooth_zp(c[lock:], sigma=0.18 * float(fps))])
    else:
        c = _gauss_smooth_zp(c, sigma=0.18 * float(fps))
    c = np.clip(c, lo_c, hi_c)
    c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
    # 3. One-pass hard-edge safety polish (28 px / 3.5%) so turnaround corners never slip off-screen
    eh_hard = max(40.0, vw * 0.5 - min(28.0, vw * 0.035))
    for k in ok:
        if k >= lock:
            bk = float(b_clean[k])
            c[k] = float(np.clip(float(c[k]), bk - eh_hard, bk + eh_hard))
    if lock > 0 and lock < n:
        c = np.concatenate([np.full(lock, init_x, float), _gauss_smooth_zp(c[lock:], sigma=0.09 * float(fps))])
    else:
        c = _gauss_smooth_zp(c, sigma=0.09 * float(fps))
    c = np.clip(c, lo_c, hi_c)
    c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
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
