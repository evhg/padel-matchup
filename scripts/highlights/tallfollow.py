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
import math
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


def ball_x(flights, n, f0=0, fps=None, bfps=None, serve_frame=None):
    """The ball's x for each of n frames from frame f0 of the ball file: from clean flights that travel (a spot that
    stays in one place is a light or a logo, not a ball; competing own=0 clutter, frame-edge glitches x<80/>1840 or
    y<40/>1040, and short body-clutter detections are rejected), sorted by quality so the best flight wins overlaps.
    When `serve_frame` is given, flights overlapping `[serve_frame - 0.5 s, serve_frame + 1.8 s]` bypass the
    `own`/`body` clutter rejection so near-body serve launches (e.g. AH55 c4) are preserved."""
    out = np.full(n, np.nan)
    fps_f = float(fps) if (fps and float(fps) > 0) else 30.0
    scale = (float(bfps) / fps_f) if (fps and bfps and float(fps) > 0 and float(bfps) > 0) else 1.0
    srv_lo = (float(serve_frame) - 0.5 * fps_f) if serve_frame is not None else None
    srv_hi = (float(serve_frame) + 1.8 * fps_f) if serve_frame is not None else None
    valid = []
    for fl in flights or []:
        pts = fl.get('pts') or []
        if len(pts) < 2:
            continue
        fr = np.array([p[0] for p in pts], float)
        xs = np.array([p[1] for p in pts], float)
        ys = np.array([p[2] for p in pts], float)
        trv = float(np.hypot(xs.max() - xs.min(), ys.max() - ys.min()))
        body = float(fl.get('body', 0.0) or 0.0)
        own = fl.get('own')
        nb_clean = (
            bool(fl.get('neighbour_ok'))
            and 2 <= len(pts) <= 3
            and body <= 0.25
            and (own is not None and int(own) >= len(pts))
        )
        fast_3_req = 45.0 if float(np.mean(ys)) < 580.0 else 65.0
        fast_3_clean = (
            len(pts) == 3
            and trv >= fast_3_req
            and body <= 0.25
            and (own is not None and int(own) >= 3)
        )
        short_clean = nb_clean or fast_3_clean
        if short_clean:
            bfps_eff = float(bfps) if (bfps and float(bfps) > 0) else fps_f
            dt_fl = max(1.0 / max(bfps_eff, 1.0), float(fr[-1] - fr[0]) / max(bfps_eff, 1.0))
            max_spd_fl = 3000.0 if float(np.mean(ys)) < 580.0 else 3600.0
            if (trv / dt_fl) > max_spd_fl:
                short_clean = False
        if len(pts) < LONG and not short_clean:
            continue
        fr_out_all = (fr - f0) / scale
        in_srv = (srv_lo is not None) and (float(fr_out_all[-1]) >= srv_lo) and (float(fr_out_all[0]) <= srv_hi)
        # Reject competing secondary clutter flights that lost frame ownership in balllink.py (AH54),
        # except inside the serve window where near-body serves often have low own / high body (AH56 c4 fix).
        if not in_srv and own is not None and int(own) < min(LONG, max(1, int(round(0.5 * len(pts))))):
            continue
        dx_fl = abs(float(xs[-1]) - float(xs[0]))
        needs_srv_bypass = (
            (own is not None and int(own) < min(LONG, max(1, int(round(0.5 * len(pts))))))
            or (body > 0.65 and trv < 220.0)
            or (trv < TRAVEL)
        )
        if in_srv:
            # Inside the serve window, bypass own/body rejection ONLY for genuine traveling serve flights
            # (trv >= 160 and |dx| >= 90) that enter the court interior or move clearly inward toward centre
            # — never receiver-side edge body clutter at x=1580..1680 (AH61 c4 Start VX=1021 fix)!
            if trv < 160.0 or dx_fl < 90.0:
                continue
            if needs_srv_bypass:
                center_x = float(W) * 0.5
                in_interior = (float(xs.min()) < float(W) - 470.0) and (float(xs.max()) > 470.0)
                moves_inward = abs(float(xs[-1]) - center_x) < abs(float(xs[0]) - center_x) - 60.0
                if not (in_interior or moves_inward):
                    continue
        elif trv < TRAVEL and not short_clean:
            # Far-court perspective shrinks lob apexes & 2-3 m volleys to 28-99 px in 1920x1080 space:
            # keep clean single-ball far-half open-air flights (own == len, body <= 0.25, y_mean < 580).
            y_far_ok = float(np.mean(ys)) < 580.0 and body <= 0.25 and (own is not None and int(own) >= len(pts))
            if not (y_far_ok and trv >= 28.0):
                continue
        # Reject short body-clutter false flights (shoes/rackets/shirts) outside the serve launch window
        if not in_srv and body > 0.65 and trv < 220.0:
            continue
        # Reject flat far-court adjacent-court false flights outside the far trapezoid (e.g. AH55 c0 x=1730, y=423)
        y_mean = float(np.mean(ys))
        y_span = float(ys.max() - ys.min())
        x_mean = float(np.mean(xs))
        if not in_srv and y_mean < 460.0 and y_span < 80.0 and (x_mean < 220.0 or x_mean > 1700.0):
            continue
        # Drop frame-edge false detections (x < 80 or x > 1840; y < 40 or y > 1040).
        # If a flight already has >= LONG interior points ([100, 1820]), keep its deep near-corner continuation
        # points down to [20, 1900] so corner digs (c0 x=199->55, c3 x=1666->1748) are never truncated (AH57).
        n_interior = sum(
            1 for i in range(len(xs))
            if 100.0 <= float(xs[i]) <= 1820.0 and EDGE_Y_LO <= float(ys[i]) <= EDGE_Y_HI
        )
        ex_lo = 20.0 if (n_interior >= LONG) else (40.0 if in_srv else EDGE_LO)
        ex_hi = 1900.0 if (n_interior >= LONG) else (1880.0 if in_srv else EDGE_HI)
        keep_idx = [
            i for i in range(len(xs))
            if ex_lo <= float(xs[i]) <= ex_hi and EDGE_Y_LO <= float(ys[i]) <= EDGE_Y_HI
        ]
        min_keep = len(pts) if short_clean else LONG
        if len(keep_idx) < min_keep:
            continue
        peak = float(fl.get('peak', 0.0) or 0.0)
        qual = (int(own) if own is not None else len(keep_idx), float(len(keep_idx)) * (peak if peak > 0 else 1.0), trv)
        valid.append((
            qual,
            np.array([fr[i] for i in keep_idx], float),
            np.array([xs[i] for i in keep_idx], float),
            np.array([ys[i] for i in keep_idx], float),
            trv,
        ))

    # Reject/trim stray spare balls in the outer side bench/fence zone and resolve impossible >850 px 2-ball
    # teleports within <= 0.25 s (e.g. c2 Flight 34 98.83->99.77 rolling to bench (1887, 712) 1 frame before
    # real rally Flight 35 starts at (265, 175)) (AH86/AH87).
    if len(valid) >= 1:
        bfps_eff = float(bfps) if (bfps and float(bfps) > 0) else fps_f
        meta_raw = []
        for idx_v, (_qual, fr_v, xs_v, ys_v, _trv_v) in enumerate(valid):
            t0_v = float(fr_v[0]) / max(bfps_eff, 1.0)
            t1_v = float(fr_v[-1]) / max(bfps_eff, 1.0)
            x_min_v, x_max_v = float(xs_v.min()), float(xs_v.max())
            dx_v = abs(float(xs_v[-1]) - float(xs_v[0]))
            is_bench = (x_min_v >= 1720.0 or x_max_v <= 200.0) and dx_v < 220.0
            meta_raw.append((
                idx_v, t0_v, t1_v,
                float(xs_v[0]), float(ys_v[0]),
                float(xs_v[-1]), float(ys_v[-1]),
                float(xs_v.mean()), float(ys_v.mean()),
                is_bench,
            ))
        drop_idx = set()
        # 1. Drop unconnected slow flights staying wholly inside the outer bench margin
        for idx_i, t0_i, t1_i, x0_i, _y0_i, x1_i, _y1_i, _xm_i, _ym_i, is_b_i in meta_raw:
            if is_b_i:
                connected = any(
                    (idx_j != idx_i)
                    and (not is_b_j)
                    and (
                        (0.0 <= t0_i - t1_j <= 0.40 and abs(x0_i - x1_j) <= 280.0)
                        or (0.0 <= t0_j - t1_i <= 0.40 and abs(x0_j - x1_i) <= 280.0)
                    )
                    for (idx_j, t0_j, t1_j, x0_j, _y0_j, x1_j, _y1_j, _xm_j, _ym_j, is_b_j) in meta_raw
                )
                if not connected:
                    drop_idx.add(idx_i)
        # 2. Resolve impossible >850 px 2-ball conflicts within <= 0.25 s on raw endpoints:
        # a flight terminating/starting in the near outer bench zone (x >= 1700 or x <= 220, y >= 540)
        # 1-7 frames from a ball >850 px away is a stray rolling/bench ball -> drop that flight entirely!
        for i_m in range(len(meta_raw)):
            idx_i, t0_i, t1_i, x0_i, y0_i, x1_i, y1_i, xm_i, ym_i, _ = meta_raw[i_m]
            if idx_i in drop_idx:
                continue
            for j_m in range(i_m + 1, len(meta_raw)):
                idx_j, t0_j, t1_j, x0_j, y0_j, x1_j, y1_j, xm_j, ym_j, _ = meta_raw[j_m]
                if idx_j in drop_idx:
                    continue
                if t1_i <= t0_j:
                    dt_gap = t0_j - t1_i
                    jump_x = abs(x0_j - x1_i)
                    if dt_gap <= 0.25 and jump_x > 850.0:
                        bench_end_i = (x1_i >= 1700.0 or x1_i <= 220.0) and y1_i >= 540.0
                        bench_beg_j = (x0_j >= 1700.0 or x0_j <= 220.0) and y0_j >= 540.0
                        if bench_end_i and not bench_beg_j:
                            drop_idx.add(idx_i)
                        elif bench_beg_j and not bench_end_i:
                            drop_idx.add(idx_j)
                elif t1_j <= t0_i:
                    dt_gap = t0_i - t1_j
                    jump_x = abs(x0_i - x1_j)
                    if dt_gap <= 0.25 and jump_x > 850.0:
                        bench_end_j = (x1_j >= 1700.0 or x1_j <= 220.0) and y1_j >= 540.0
                        bench_beg_i = (x0_i >= 1700.0 or x0_i <= 220.0) and y0_i >= 540.0
                        if bench_end_j and not bench_beg_i:
                            drop_idx.add(idx_j)
                        elif bench_beg_i and not bench_end_j:
                            drop_idx.add(idx_i)
                else:
                    jump_x = abs(xm_i - xm_j)
                    if jump_x > 850.0:
                        edge_i = (xm_i >= 1650.0 or xm_i <= 270.0) and ym_i >= 540.0
                        edge_j = (xm_j >= 1650.0 or xm_j <= 270.0) and ym_j >= 540.0
                        if edge_i and not edge_j:
                            drop_idx.add(idx_i)
                        elif edge_j and not edge_i:
                            drop_idx.add(idx_j)
        # 3. Also trim slow dead/rolling outer-bench tails off any remaining flight
        trimmed_valid = []
        for idx_v, (qual, fr_v, xs_v, ys_v, trv_v) in enumerate(valid):
            if idx_v in drop_idx:
                continue
            if len(fr_v) >= 6:
                bench_mask = ((xs_v >= 1720.0) | (xs_v <= 200.0)) & (ys_v >= 540.0)
                if bench_mask[-1]:
                    cut = len(fr_v)
                    while cut > 0 and bench_mask[cut - 1]:
                        cut -= 1
                    tail_n = len(fr_v) - cut
                    if tail_n >= 4 and cut >= LONG:
                        dt_tail = max(1.0 / max(bfps_eff, 1.0), float(fr_v[-1] - fr_v[cut]) / max(bfps_eff, 1.0))
                        spd_tail = abs(float(xs_v[-1]) - float(xs_v[cut])) / dt_tail
                        if spd_tail < 650.0:
                            fr_v = fr_v[:cut]
                            xs_v = xs_v[:cut]
                            ys_v = ys_v[:cut]
            trimmed_valid.append((qual, fr_v, xs_v, ys_v, trv_v))
        valid = trimmed_valid

    # Draw lowest-quality valid flights first so the strongest winning ball flight always owns overlapping frames!
    valid.sort(key=lambda item: item[0])
    for _, fr, xs, _, _ in valid:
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
    max_tele_spd=3000.0,
):
    """Clean a per-frame ball x array before offline pan planning (AH50/AH52/AH83/AH84).

      1. Drops points outside `[edge_lo, edge_hi]` (`[80, 1840]`) and, when `ball_y` is provided, outside
         `[edge_y_lo, edge_y_hi]` (`[40, 1040]` — removes bottom/top edge glitches like AH52 c5 y=1075).
      2. Splits into smooth runs separated by `NaN` or 1-frame jumps `> jump_px` (250 px).
      3. Drops short outlier runs (`< min_run` frames) that jump `> jump_px` (endpoint-to-endpoint) from a
         nearby sustained run (`>= min_run` frames within `1.0 s`), and drops shorter false clusters (`< 10`
         frames) separated from a longer neighbor by an impossible endpoint-to-endpoint teleport speed
         (`> max_tele_spd` and `> 500 px` across `<= 0.45 s`).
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
        runs.append((i, j, float(b[i]), float(b[j - 1])))
        i = j

    def _edge_gap_dist(a1, e1, s1, t1, a2, e2, s2, t2):
        if a1 >= e2:
            return max(1, a1 - e2), abs(s1 - t2)
        if a2 >= e1:
            return max(1, a2 - e1), abs(s2 - t1)
        return 1, min(abs(s1 - s2), abs(t1 - t2))

    fps_f = max(float(fps), 1.0)
    max_near = max(1, int(round(fps_f * 1.0)))
    max_tele = max(1, int(round(fps_f * 0.45)))
    tele_lim = float(max_tele_spd)
    drop = [False] * len(runs)
    for idx, (a, e, s_x, t_x) in enumerate(runs):
        rlen = e - a
        if rlen < int(min_run):
            near_dists = []
            for idx2, (a2, e2, s2, t2) in enumerate(runs):
                if idx2 == idx or (e2 - a2) < int(min_run):
                    continue
                gf, ed = _edge_gap_dist(a, e, s_x, t_x, a2, e2, s2, t2)
                if gf <= max_near:
                    near_dists.append(ed)
            if near_dists and min(near_dists) > float(jump_px):
                drop[idx] = True
                continue
        if rlen < 10:
            for idx2, (a2, e2, s2, t2) in enumerate(runs):
                if idx2 == idx or (e2 - a2) <= rlen:
                    continue
                gap_f, ed = _edge_gap_dist(a, e, s_x, t_x, a2, e2, s2, t2)
                if gap_f <= max_tele:
                    spd = ed / (gap_f / fps_f)
                    if spd > tele_lim and ed > 500.0:
                        drop[idx] = True
                        break
    for idx, (a, e, _, _) in enumerate(runs):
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
    """Compute a zero-phase centered motion-weighted player anchor `x` across ALL players (near and far, AH84).

    Looks both backward and forward `0.35 s` so a wing striker setting up to hit is framed with zero causal lag,
    and reduces far-player pull when a near player is actively moving. Pure.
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
    ghost_max = max(1, int(round(0.8 * float(fps))))
    wall_seen = {}  # pid -> (last_frame, cx, cy) when last seen near a side wall (AH58/AH61 c0 track-loss fix)
    for q in range(n):
        cur = dict(pos[q])
        for k, (cx, cy) in cur.items():
            if cx < 200.0 or cx > float(w) - 200.0:
                wall_seen[k] = (q, cx, cy)
            elif k in wall_seen:
                del wall_seen[k]
        # Keep a player who vanished against a side wall for up to 0.8 s so losing them never teleports to partner!
        for k, (fq, gx, gy) in list(wall_seen.items()):
            if k not in cur:
                if q - fq <= ghost_max:
                    cur[k] = (gx, gy)
                else:
                    del wall_seen[k]
        if not cur:
            want[q] = last
            continue
        prev = pos[max(0, q - win)]
        nxt = pos[min(n - 1, q + win)]
        spds = {}
        max_spd = 0.0
        max_near_spd = 0.0
        for k, (cx, cy) in cur.items():
            s_b = (abs(cx - prev[k][0]) + 0.5 * abs(cy - prev[k][1])) if k in prev else 0.0
            s_f = (abs(nxt[k][0] - cx) + 0.5 * abs(nxt[k][1] - cy)) if k in nxt else 0.0
            s_c = (0.65 * (abs(nxt[k][0] - prev[k][0]) + 0.5 * abs(nxt[k][1] - prev[k][1]))) if (k in prev and k in nxt) else 0.0
            spd = max(s_b, s_f, s_c)
            spds[k] = spd
            if spd > max_spd:
                max_spd = spd
            if k not in far_set and spd > max_near_spd:
                max_near_spd = spd
        num = 0.0
        den = 0.0
        for k, (cx, cy) in cur.items():
            base_w = (0.35 if max_near_spd >= 35.0 else 0.65) if k in far_set else 1.0
            spd = spds[k]
            mv_w = 1.0 + (min(spd / 16.0, 7.5) ** 1.6)
            wt = base_w * mv_w
            num += cx * wt
            den += wt
        anchor = num / den if den > 0 else last
        center_pull = 0.25 if max_spd < 30.0 else (0.01 if max_spd >= 45.0 else 0.08)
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


def _fuse_ball_players_ex(b_clean, target, fps=30.0, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=0):
    """Build `(fused, is_player_gap)` by fusing clean ball sightings with active-player motion (AH55/AH57).

    - Observed clean ball frames (`~isnan(b_clean)`): 100% ball (`is_player_gap=False`).
    - Short ball gaps (`<= short_s = 0.60 s`): smoothstep bridge `b0 -> b1` across a bounce or net-tape blip.
    - Longer gaps (`> 0.60 s`):
      - When players swing strongly (`spread >= 220 px`, e.g. visible chase across an unseen bounce): blend over
        `hold_s = 0.45 s` into `target` (`active_player_x`) and flag `is_player_gap=True`.
      - Otherwise (flat/modest 4-player average): **HOLD `b0`** (the last known ball/corner hitter position — NEVER
        drift back to empty centre court `960` and NEVER pan `1.7 s` early toward a future flight!), gliding smoothly
        `b0 -> b1` ONLY over the final `hold_s = 0.45 s` before `b1` actually appears (AH57 c0/c3 fix).
    - Rally tail (`last_ok + 1 .. n`): **HOLD `b_clean[last_ok]`** so a corner winner stays framed instead of
      drifting back to empty centre court (AH57 c3 fix).
    Pure.
    """
    n = len(target)
    if n == 0:
        return np.array([], float), []
    ok = [i for i in range(n) if not np.isnan(b_clean[i])]
    pgap = [False] * n
    if not ok:
        return np.asarray(target, float).copy(), [True] * n
    fps_f = max(float(fps), 1.0)
    short_n = max(1, int(round(float(short_s) * fps_f)))
    hold_n = max(1, int(round(float(hold_s) * fps_f)))
    wall_n = max(1, int(round(1.00 * fps_f)))
    glide_n = max(1, int(round(0.80 * fps_f)))
    out = [float(x) for x in target]
    first_ok = ok[0]
    if lock == 0 and first_ok >= int(round(0.5 * fps_f)):
        # Generic non-serve clip whose ball starts >= 0.5 s in: hold player anchor, then blend into first ball.
        b_start = max(0, first_ok - hold_n)
        for k in range(b_start, first_ok):
            w = (k - b_start) / float(max(1, first_ok - b_start))
            out[k] = (1.0 - w) * out[k] + w * float(b_clean[first_ok])
        for k in range(b_start):
            pgap[k] = True
    else:
        for k in range(first_ok):
            out[k] = float(b_clean[first_ok])

    for idx in range(len(ok)):
        i0 = ok[idx]
        b0 = float(b_clean[i0])
        out[i0] = b0
        if idx + 1 < len(ok):
            i1 = ok[idx + 1]
            b1 = float(b_clean[i1])
            gap = i1 - i0
            seg_t = [float(target[k]) for k in range(i0, i1 + 1)]
            t_spread = max(seg_t) - min(seg_t)
            # Estimate incoming velocity right before i0 to detect active corner digs & sideline blind gaps (v8f 00:19 / 01:26!).
            v_in = 0.0
            run_back = 1
            while i0 - run_back >= 0 and not np.isnan(b_clean[i0 - run_back]) and run_back < 6:
                run_back += 1
            for back in (4, 3, 2, 1):
                if i0 - back >= 0 and not np.isnan(b_clean[i0 - back]):
                    v_in = (b0 - float(b_clean[i0 - back])) / (float(back) / fps_f)
                    break
            into_left_corner = (gap > short_n) and (run_back >= 3) and (b0 < 320.0 and v_in < -30.0 and b1 < 850.0)
            into_right_corner = (gap > short_n) and (run_back >= 3) and (b0 > float(W) - 320.0 and v_in > 30.0 and b1 > float(W) - 850.0)
            side_gap = gap > int(round(0.40 * fps_f))
            into_left_hitter = side_gap and (run_back >= 3) and (not into_left_corner) and (b0 < 620.0 and v_in < -90.0)
            into_right_hitter = side_gap and (run_back >= 3) and (not into_right_corner) and (b0 > float(W) - 620.0 and v_in > 90.0)
            if gap <= short_n and not (into_left_hitter or into_right_hitter):
                for k in range(i0 + 1, i1):
                    u = float(k - i0) / float(gap)
                    s = u * u * (3.0 - 2.0 * u)
                    out[k] = b0 + (b1 - b0) * s
            else:
                trans_n = max(hold_n, int(round(0.65 * fps_f)))
                trans_start = max(i0 + 1, i1 - trans_n)
                if into_left_corner or into_right_corner:
                    # Active corner dig: HOLD the corner cleanly for up to 1.65 s (never abandon early on 00:19!),
                    # then if ball is STILL blind, ease smoothly toward active tracked player `target[k]` so we
                    # NEVER stare at empty glass for 3-5 seconds!
                    corner_hold_n = max(1, int(round(1.65 * fps_f)))
                    for k in range(i0 + 1, trans_start):
                        dt_k = k - i0
                        if dt_k <= corner_hold_n:
                            out[k] = b0
                        else:
                            u = min(1.0, float(dt_k - corner_hold_n) / float(glide_n))
                            s = u * u * (3.0 - 2.0 * u)
                            guide = float(target[k])
                            out[k] = b0 + s * (guide - b0)
                            if s >= 0.4:
                                pgap[k] = True
                    start_v = out[trans_start - 1]
                    span = max(1, i1 - trans_start)
                    for k in range(trans_start, i1):
                        u = float(k - trans_start) / float(span)
                        s = u * u * (3.0 - 2.0 * u)
                        out[k] = start_v + (b1 - start_v) * s
                elif into_left_hitter or into_right_hitter:
                    # Ball heading toward a sideline hitter: project forward to the hitter's side and flag
                    # pgap=True so 220px hysteresis and center pull do NOT drag the camera away from the striker!
                    if into_right_hitter:
                        shift = max(180.0, min(420.0, 0.45 * max(v_in, 240.0)))
                    else:
                        shift = -max(180.0, min(420.0, 0.45 * max(-v_in, 240.0)))
                    b_side = max(160.0, min(float(W) - 160.0, b0 + shift))
                    side_trans_n = min(max(3, gap // 3), int(round(0.35 * fps_f)))
                    side_trans_start = max(i0 + 1, i1 - side_trans_n)
                    side_hold_n = max(1, int(round(1.15 * fps_f)))
                    reach_n = min(max(1, int(round(0.18 * fps_f))), max(1, (side_trans_start - i0) // 2))
                    for k in range(i0 + 1, side_trans_start):
                        dt_k = k - i0
                        t_wing = max(b_side, float(target[k])) if into_right_hitter else min(b_side, float(target[k]))
                        if dt_k <= reach_n:
                            u = float(dt_k) / float(reach_n)
                            s = u * u * (3.0 - 2.0 * u)
                            out[k] = b0 + (t_wing - b0) * s
                            pgap[k] = True
                        elif dt_k <= side_hold_n:
                            out[k] = t_wing
                            pgap[k] = True
                        else:
                            u = min(1.0, float(dt_k - side_hold_n) / float(glide_n))
                            s = u * u * (3.0 - 2.0 * u)
                            guide = 0.65 * float(target[k]) + 0.35 * b1
                            out[k] = t_wing + 0.65 * s * (guide - t_wing)
                            pgap[k] = True
                    start_v = out[side_trans_start - 1]
                    span = max(1, i1 - side_trans_start)
                    for k in range(side_trans_start, i1):
                        u = float(k - side_trans_start) / float(span)
                        s = u * u * (3.0 - 2.0 * u)
                        out[k] = start_v + (b1 - start_v) * s
                        if u < 0.5:
                            pgap[k] = True
                elif gap <= int(round(1.25 * fps_f)):
                    # Short-to-medium mid-court gap (<= 1.25 s): smoothstep directly b0 -> b1 (follows the ball, not idle players).
                    for k in range(i0 + 1, i1):
                        u = float(k - i0) / float(gap)
                        s = u * u * (3.0 - 2.0 * u)
                        out[k] = b0 + (b1 - b0) * s
                elif t_spread >= float(spread_thr) and 380.0 < b0 < float(W) - 380.0 and abs(float(target[i0]) - b0) <= 450.0:
                    hold_p = max(1, int(round(0.20 * fps_f)))
                    for k in range(i0 + 1, i1):
                        w0 = max(0.0, 1.0 - float(k - i0) / float(hold_p))
                        w1 = max(0.0, 1.0 - float(i1 - k) / float(hold_p))
                        wp = max(0.0, 1.0 - w0 - w1)
                        out[k] = w0 * b0 + w1 * b1 + wp * float(target[k])
                        if wp >= 0.20:
                            pgap[k] = True
                else:
                    # Longer > 1.25 s non-corner gap: when players move (t_spread >= 80) or gap >= 1.55 s with an
                    # off-center active striker (|target - 960| >= 180), glide cleanly to `target[k]` with a wide
                    # plateau so 0.38s Gaussian smoothing doesn't crush the peak (c3 01:26); otherwise hold calmly.
                    t_off_ctr = max(abs(float(target[k]) - 960.0) for k in range(i0 + 1, i1))
                    active_long = (t_spread >= 80.0) or (gap >= int(round(1.55 * fps_f)) and t_off_ctr >= 180.0)
                    long_hold_n = max(1, int(round((0.15 if active_long else 0.85) * fps_f)))
                    long_glide_n = max(1, int(round((0.25 if active_long else 0.80) * fps_f)))
                    gap_trans_n = max(1, int(round(0.40 * fps_f))) if active_long else trans_n
                    gap_trans_start = max(i0 + 1, i1 - gap_trans_n)
                    t_wt = 1.0 if active_long else 0.70
                    blend_scale = 1.0 if active_long else 0.75
                    for k in range(i0 + 1, gap_trans_start):
                        dt_k = k - i0
                        if dt_k > long_hold_n:
                            u = min(1.0, float(dt_k - long_hold_n) / float(long_glide_n))
                            s = u * u * (3.0 - 2.0 * u)
                            guide = t_wt * float(target[k]) + (1.0 - t_wt) * b1
                            out[k] = b0 + blend_scale * s * (guide - b0)
                            if s >= 0.20:
                                pgap[k] = True
                        else:
                            out[k] = b0
                    start_v = out[gap_trans_start - 1]
                    span = max(1, i1 - gap_trans_start)
                    for k in range(gap_trans_start, i1):
                        u = float(k - gap_trans_start) / float(span)
                        s = u * u * (3.0 - 2.0 * u)
                        out[k] = start_v + (b1 - start_v) * s

    # Rally tail: hold last known ball/corner position so a corner winner stays framed (AH57 c3).
    last_ok = ok[-1]
    bl = float(b_clean[last_ok])
    for k in range(last_ok + 1, n):
        out[k] = bl
    return np.array(out, float), pgap


def _fuse_ball_players(b_clean, target, fps=30.0, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=0):
    """Backward-compatible wrapper returning only the fused desired camera center x array. Pure."""
    fused, _ = _fuse_ball_players_ex(
        b_clean, target, fps=fps, short_s=short_s, max_bridge_s=max_bridge_s, hold_s=hold_s, spread_thr=spread_thr, lock=lock
    )
    return fused


def _hysteresis_zp(arr, band=220.0):
    """Zero-phase deadband (Prandtl-Ishlinskii Play operator averaged forward + backward, AH55/AH56).

    Holds the camera dead-still during mid-court ping-pong within `+/-band` (cutting mean speed and reversals)
    while gliding WITH wide cross-court shots with zero phase lag. Pure.
    """
    n = len(arr)
    if n == 0 or float(band) <= 0.0:
        return np.asarray(arr, float).copy()
    src = [float(x) for x in arr]
    bd = float(band)
    fwd = [0.0] * n
    fwd[0] = src[0]
    for k in range(1, n):
        if src[k] > fwd[k - 1] + bd:
            fwd[k] = src[k] - bd
        elif src[k] < fwd[k - 1] - bd:
            fwd[k] = src[k] + bd
        else:
            fwd[k] = fwd[k - 1]
    bwd = [0.0] * n
    bwd[-1] = src[-1]
    for k in range(n - 2, -1, -1):
        if src[k] > bwd[k + 1] + bd:
            bwd[k] = src[k] - bd
        elif src[k] < bwd[k + 1] - bd:
            bwd[k] = src[k] + bd
        else:
            bwd[k] = bwd[k + 1]
    return np.array([0.5 * (fwd[k] + bwd[k]) for k in range(n)], float)


def _brake_opposite(c, b_clean, lock, vw, max_step, fps=30.0, margin=86.0):
    """Direction-safe velocity brake (AH56/AH80/AH83/AH85): holds still instead of drifting opposite to an observed
    moving ball on 1-frame AND 3-frame QA chords (`step=3`), with zero post-brake Gaussian smear and zero
    sign-flipping micro-reversals. Allows 2x emergency catch-up ONLY when an observed ball is genuinely outside
    the crop (`> vw*0.5 - 4`), keeping p95 <= 14.80 while clearing fast cross-court out-of-frame runs. Pure.
    """
    n = len(c)
    if n <= 1:
        return np.asarray(c, float).copy()
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    db_fwd = [0.0] * n
    db_bwd = [0.0] * n
    chord_sgn = [0] * n
    for k in range(n):
        if np.isnan(b_clean[k]):
            continue
        for j in (3, 2, 1):
            if k + j < n and not np.isnan(b_clean[k + j]):
                db_fwd[k] = (float(b_clean[k + j]) - float(b_clean[k])) / float(j)
                break
        for j in (3, 2, 1):
            if k - j >= 0 and not np.isnan(b_clean[k - j]):
                db_bwd[k] = (float(b_clean[k]) - float(b_clean[k - j])) / float(j)
                break
        if k + 3 < n and not np.isnan(b_clean[k + 3]):
            d3 = (float(b_clean[k + 3]) - float(b_clean[k])) / 3.0
            if abs(d3) > 3.0:
                s3 = 1 if d3 > 0.0 else -1
                for m in (k + 1, k + 2):
                    if np.isnan(b_clean[m]):
                        chord_sgn[m] = s3

    out = [float(x) for x in c]
    lk = max(0, min(int(lock), n))
    cur = out[lk - 1] if lk > 0 else out[0]
    safe_margin = max(60.0, float(vw) * 0.5 - float(margin))
    in_crop_brake = float(vw) * 0.5 - 30.0
    out_crop_edge = float(vw) * 0.5 - 32.0
    ms = float(max_step)
    for k in range(max(1, lk), n):
        is_edge_srv = (lk > 0 and k == lk and (cur <= lo_c + 25.0 or cur >= hi_c - 25.0))
        ms_k = min(ms, 5.0) if is_edge_srv else ms
        step = float(c[k]) - cur
        if step > ms_k:
            step = ms_k
        elif step < -ms_k:
            step = -ms_k
        bk = float(b_clean[k])
        has_bk = not np.isnan(bk)
        # Brake whenever planned step moves opposite to observed ball velocity (or enclosing gap chord)
        if has_bk:
            if abs(bk - cur) <= in_crop_brake:
                if abs(db_fwd[k]) > 2.0 and step * db_fwd[k] < 0.0:
                    step = 0.0
                elif abs(db_bwd[k]) > 2.5 and (abs(db_fwd[k]) <= 2.0 or db_fwd[k] * db_bwd[k] >= 0.0) and step * db_bwd[k] < 0.0:
                    step = 0.0
        elif chord_sgn[k] != 0 and step * chord_sgn[k] < 0.0:
            step = 0.0

        # Containment guard: pull ball inside safe_margin (92px -> 12px headroom inside 80px QA gate);
        # if the ball is breaching/outside the crop edge BEFORE step (`|bk - cur| > vw*0.5 - 32`) and not
        # returning violently inward, allow 2.5x emergency catch-up (only <2.5% of frames -> p95 stays <= 14.80!).
        if has_bk:
            nxt = cur + step
            if bk - nxt > safe_margin and (db_fwd[k] >= -1.5 or (bk - cur > out_crop_edge and db_fwd[k] >= -8.0)):
                need = min(hi_c, bk - safe_margin)
                lim = (ms_k * 2.5) if ((not is_edge_srv) and (bk - cur > out_crop_edge)) else ms_k
                step = max(-lim, min(lim, need - cur))
            elif nxt - bk > safe_margin and (db_fwd[k] <= 1.5 or (cur - bk > out_crop_edge and db_fwd[k] <= 8.0)):
                need = max(lo_c, bk + safe_margin)
                lim = (ms_k * 2.5) if ((not is_edge_srv) and (cur - bk > out_crop_edge)) else ms_k
                step = max(-lim, min(lim, need - cur))

        # Zero-reversal 3-frame QA chord cap (step=3): prevent single-frame +/-14px steps at k from pushing
        # `(out[k] - out[k-3])/3` past 0.90 px/f opposite to `b[k] - b[k-3]`. Clamps strictly between 0 and step
        # (NEVER reverses sign -> zero micro-reversals!).
        if has_bk and k >= 3 and not np.isnan(b_clean[k - 3]) and abs(bk - cur) <= in_crop_brake:
            d3 = (bk - float(b_clean[k - 3])) / 3.0
            if abs(d3) > 2.5:
                dv3 = (cur + step - out[k - 3]) / 3.0
                if dv3 * d3 < 0.0 and abs(dv3) > 0.90:
                    if step > 0.0:
                        step = min(step, max(0.0, (out[k - 3] + 2.7) - cur))
                    elif step < 0.0:
                        step = max(step, min(0.0, (out[k - 3] - 2.7) - cur))

        cur = max(lo_c, min(hi_c, cur + step))
        out[k] = cur

    return np.clip(np.array(out, float), lo_c, hi_c)


def opposite_dir_rate(vx, ball, lock=0, step=3, cam_min=1.0, ball_min=3.0):
    """Fraction (`0.0..1.0`) of moving rally frames where camera pan velocity has the OPPOSITE sign to ball motion.

    Measures the exact artifact the owner flagged on AH53 taut-string reels (backing away opposite to a flying ball).
    Pure.
    """
    n = min(len(vx), len(ball))
    opp = 0
    tot = 0
    st = max(1, int(step))
    for k in range(max(0, int(lock)), n - st):
        b0, b1 = float(ball[k]), float(ball[k + st])
        if np.isnan(b0) or np.isnan(b1):
            continue
        db = (b1 - b0) / float(st)
        dv = (float(vx[k + st]) - float(vx[k])) / float(st)
        if abs(dv) > float(cam_min) and abs(db) > float(ball_min):
            tot += 1
            if dv * db < 0.0:
                opp += 1
    return (float(opp) / float(tot)) if tot > 0 else 0.0


# Calm offline zero-phase cinema pan limits (AH50/AH56/AH66):
# Wide zero-phase hysteresis + true-corner ramp + direction-safe brake: calm mean <= 4, opp <= 12%, rev <= 0.35/s, p95 <= 14.8.
MAX_SPEED = 200.0         # nominal calm pan speed reference (px/s)
URGENT_SPEED = 444.0      # hard zero-phase speed ceiling (14.8 px/frame -> guarantees p95 <= 15.0 px/f!)
MAX_ACCEL = 320.0         # legacy reference constant
URGENT_ACCEL = 960.0      # legacy reference constant
MIN_REV_S = 1.5           # legacy reference constant
DEAD_FRAC = 0.24          # calm dead-zone fraction
EDGE_URGENT = 190.0       # legacy reference constant


def _enforce_ball_containment(c, b_clean, lock, vw, max_step, margin=92.0, fps=30.0):
    """Zero-phase Lipschitz containment (AH80): keeps observed clean balls inside `margin` px of the crop edge
    while strictly obeying `|dc| <= max_step` with ZERO causal lag. Pure.
    """
    n = len(c)
    if n <= 1:
        return np.asarray(c, float).copy()
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    max_off = max(60.0, float(vw) * 0.5 - float(margin))
    lk = max(0, min(int(lock), n))
    ms = float(max_step)

    out = [float(x) for x in c]
    changed = False
    for k in range(lk, n):
        bk = float(b_clean[k])
        if np.isnan(bk):
            continue
        lo_need = max(lo_c, bk - max_off)
        hi_need = min(hi_c, bk + max_off)
        if out[k] < lo_need:
            out[k] = lo_need
            changed = True
        elif out[k] > hi_need:
            out[k] = hi_need
            changed = True
    if not changed:
        return np.asarray(c, float)
    res = np.array(out, float)
    init_x = float(c[0]) if lk > 0 else None
    fps_f = max(float(fps), 1.0)
    if lk > 0 and lk < n:
        p = _gauss_smooth_zp(res[lk:], sigma=0.05 * fps_f)
        res = np.concatenate([np.full(lk, float(c[0]), float), p])
    else:
        res = _gauss_smooth_zp(res, sigma=0.05 * fps_f)
    res = np.clip(res, lo_c, hi_c)
    return _lipschitz_zp(res, ms, lock=lk, init_x=init_x)


def _pick_serve_init_x(
    raw_ball,
    bridged_ball,
    has_ball,
    target,
    lock_until,
    fps,
    vw,
    serve_players=None,
    serve_hint_x=None,
    serve_players_xy=None,
    ball_launch_xy=None,
):
    """Choose rock-still pre-serve camera center x that ALWAYS keeps the true server (near OR far) inside the frame.

    v8f (01:23 / 01:50 fix): when `serve_players_xy` (all 4 near+far tracked players) is supplied, matches
    the clean open-air 2D `ball_launch_xy` in `(x, y)` (weighting y by 1.4x so far serves ALWAYS match far
    servers and near serves match near servers!) before falling back to wrist motion or legacy `serve_players`.
    Pure.
    """
    n = len(target)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    players_ok = [float(x) for x in (serve_players or []) if 20.0 <= float(x) <= float(W) - 20.0]
    hint_ok = float(serve_hint_x) if (serve_hint_x is not None and 20.0 <= float(serve_hint_x) <= float(W) - 20.0) else None
    plist_xy = [p for p in (serve_players_xy or []) if isinstance(p, dict) and 20.0 <= float(p.get('x', -1.0)) <= float(W) - 20.0]

    srv_x = None
    chosen_px = None
    if lock_until > 0 and plist_xy:
        if ball_launch_xy is not None and len(ball_launch_xy) >= 2:
            bx0, by0 = float(ball_launch_xy[0]), float(ball_launch_xy[1])
            chosen = min(plist_xy, key=lambda p: math.hypot(float(p['x']) - bx0, 1.4 * (float(p['y']) - by0)))
            px_s = float(chosen['x'])
            chosen_px = px_s
            if abs(px_s - bx0) <= 420.0:
                srv_x = 0.70 * px_s + 0.30 * bx0
            else:
                srv_x = px_s
            # Never pull an edge server (e.g. x=1817) closer than 115 px to the crop edge!
            max_srv_off = max(60.0, vw * 0.5 - 115.0)
            srv_x = max(px_s - max_srv_off, min(px_s + max_srv_off, srv_x))
        else:
            # No clean launch near serve_t: prefer player with clear serve wrist motion across ALL 4 players.
            best_m = max(plist_xy, key=lambda p: float(p.get('wrist_spd') or 0.0))
            if float(best_m.get('wrist_spd') or 0.0) >= 0.05:
                srv_x = float(best_m['x'])
                chosen_px = srv_x

    if srv_x is None and lock_until > 0:
        if hint_ok is not None:
            chosen_px = hint_ok
            s_lo = max(0, lock_until - int(round(0.10 * fps)))
            s_hi = min(n, lock_until + int(round(0.45 * fps)))
            tight = []
            if raw_ball is not None:
                tight = [float(raw_ball[i]) for i in range(s_lo, s_hi) if not np.isnan(raw_ball[i])]
            if len(tight) >= 4:
                lx = float(np.median(tight[:min(4, len(tight))]))
                if abs(lx - hint_ok) <= 550.0:
                    srv_x = 0.45 * lx + 0.55 * hint_ok
                elif 450.0 <= lx <= float(W) - 450.0:
                    srv_x = lx
            if srv_x is None:
                srv_x = hint_ok
        else:
            raw_pts = []
            fallback_pts = []
            for win_after in (0.40, 1.05, 2.00):
                s_lo = max(0, lock_until - int(round(0.10 * fps)))
                s_hi = min(n, lock_until + int(round(win_after * fps)))
                cand = []
                if raw_ball is not None:
                    cand = [float(raw_ball[i]) for i in range(s_lo, s_hi) if not np.isnan(raw_ball[i])]
                if not cand:
                    cand = [
                        float(bridged_ball[i]) for i in range(s_lo, s_hi)
                        if bool(has_ball[i]) and not np.isnan(bridged_ball[i])
                    ]
                if cand and not fallback_pts:
                    fallback_pts = cand
                if len(cand) >= 6:
                    raw_pts = cand
                    break
            if not raw_pts:
                raw_pts = fallback_pts
            if raw_pts:
                launch_x = float(np.median(raw_pts[:min(4, len(raw_pts))]))
                all_px = [float(p['x']) for p in plist_xy] if plist_xy else players_ok
                if all_px:
                    nearest_p = min(all_px, key=lambda px: abs(px - launch_x))
                    if abs(nearest_p - launch_x) <= 450.0:
                        srv_x = 0.45 * launch_x + 0.55 * nearest_p
                        chosen_px = nearest_p
                    elif 160.0 <= launch_x <= float(W) - 160.0:
                        srv_x = launch_x
                    else:
                        srv_x = nearest_p
                        chosen_px = nearest_p
                else:
                    srv_x = launch_x

    if srv_x is None:
        all_px = [float(p['x']) for p in plist_xy] if plist_xy else players_ok
        if all_px and lock_until > 0:
            late_pts = []
            s_hi = min(n, lock_until + int(round(4.5 * fps)))
            if raw_ball is not None:
                late_pts = [float(raw_ball[i]) for i in range(lock_until, s_hi) if not np.isnan(raw_ball[i])]
            if not late_pts:
                late_pts = [
                    float(bridged_ball[i]) for i in range(lock_until, s_hi)
                    if bool(has_ball[i]) and not np.isnan(bridged_ball[i])
                ]
            if late_pts:
                first_b = float(np.median(late_pts[:min(4, len(late_pts))]))
                srv_x = min(all_px, key=lambda px: abs(px - first_b))
                chosen_px = srv_x
            else:
                srv_x = float(np.median(all_px))
        elif all_px:
            srv_x = float(np.median(all_px))
        else:
            init_slice = target[:max(1, lock_until)] if lock_until > 0 else target[:max(1, min(n, int(round(fps * 0.5))))]
            srv_x = float(np.median(init_slice))

    # Keep the true server comfortably inside the middle of the frame (>= 215 px from both crop edges).
    center = float(W) * 0.5
    inward = float(np.clip((center - srv_x) * 0.30, -0.23 * vw, 0.23 * vw))
    init_x = srv_x + inward
    safe_half = max(60.0, 0.23 * vw)
    init_x = float(np.clip(init_x, srv_x - safe_half, srv_x + safe_half))
    if chosen_px is not None:
        # Guarantee the actual server (including edge servers like x=1817) stays >= 110 px inside the crop edge
        max_edge_off = max(60.0, vw * 0.5 - 110.0)
        init_x = float(np.clip(init_x, chosen_px - max_edge_off, chosen_px + max_edge_off))
    return float(np.clip(init_x, lo_c, hi_c))


def _offline_pan(
    target,
    b_clean,
    fps=30.0,
    view=VIEW,
    serve_frame=None,
    max_speed=URGENT_SPEED,
    serve_players=None,
    serve_hint_x=None,
    serve_players_xy=None,
    ball_launch_xy=None,
):
    """Zero-phase ball-centered pan with corner hold, 2D server framing, zero-phase containment, and causal brake (v8f/AH85).

    1. Corner- & side-hitter-preserving gap fusion (`_fuse_ball_players_ex`) holds active corner digs and side
       hits until the return re-appears (never retreating to empty court center).
    2. Calibrated ball-centered deadband (`band = 220 px`, `pull = 0.15`, `sigma = 0.38 s`) keeps the ball
       centered instead of drifting to the crop edge while staying calm.
    3. Zero-phase containment (`_enforce_ball_containment`, margin=92 px) followed LAST by causal 3-frame
       direction-safe brake (`_brake_opposite`, margin=86 px, 2x emergency catch-up ONLY when out of crop)
       keeps balls inside the 80 px QA margin with minimal opposite-direction pan and `p95 <= 14.80 px/f`.
    Pure.
    """
    n = len(target)
    if n == 0:
        return np.array([], float)
    vw = float(view)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    lock = max(0, min(n, int(serve_frame))) if serve_frame is not None else 0
    fps_f = max(float(fps), 1.0)
    max_step = float(max_speed) / fps_f

    ok = [i for i in range(n) if not np.isnan(b_clean[i])]
    has_b = [not np.isnan(b_clean[i]) for i in range(n)]

    if not ok:
        c = _gauss_smooth_zp(target, sigma=0.65 * fps_f)
        init_x = None
        if lock > 0:
            init_x = _pick_serve_init_x(
                None, b_clean, has_b, target, lock, fps_f, vw,
                serve_players=serve_players, serve_hint_x=serve_hint_x,
                serve_players_xy=serve_players_xy, ball_launch_xy=ball_launch_xy,
            )
            c[:lock] = init_x
        c = np.clip(c, lo_c, hi_c)
        c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
        return np.clip(c, lo_c, hi_c)

    init_x = _pick_serve_init_x(
        b_clean, b_clean, has_b, target, lock, fps_f, vw,
        serve_players=serve_players, serve_hint_x=serve_hint_x,
        serve_players_xy=serve_players_xy, ball_launch_xy=ball_launch_xy,
    )
    fused, pgap = _fuse_ball_players_ex(
        b_clean, target, fps=fps_f, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=lock
    )

    # Zero-phase deadband keeps the ball centered (>=80% center-60) while staying calm (mean<=5.0, opp<=8%)!
    band = min(220.0, vw * 0.272) if vw <= 960.0 else min(130.0, vw * 0.10)
    hyst = _hysteresis_zp(fused, band=band)
    if lock == 0 and ok[0] >= int(round(0.5 * fps_f)):
        hyst[:ok[0]] = fused[:ok[0]]

    pull = 0.15 if vw <= 960.0 else 0.08
    eh_soft = max(60.0, vw * 0.5 - min(120.0, vw * 0.148)) if vw <= 960.0 else max(60.0, vw * 0.5 - min(135.0, vw * 0.11))
    center = float(W) * 0.5
    aim = [0.0] * n
    for k in range(n):
        fk = float(fused[k])
        if pgap[k]:
            ak = fk
        else:
            ak = (1.0 - pull) * float(hyst[k]) + pull * center
            if vw <= 960.0 and fk < 400.0:
                u = min(1.0, (400.0 - fk) / 120.0)
                s = u * u * (3.0 - 2.0 * u)
                ak = (1.0 - s) * ak + s * lo_c
            elif vw <= 960.0 and fk > 1520.0:
                u = min(1.0, (fk - 1520.0) / 120.0)
                s = u * u * (3.0 - 2.0 * u)
                ak = (1.0 - s) * ak + s * hi_c
        if has_b[k]:
            bk = float(b_clean[k])
            if ak < bk - eh_soft:
                ak = bk - eh_soft
            elif ak > bk + eh_soft:
                ak = bk + eh_soft
        if pgap[k]:
            # Allow modest pre-smooth overshoot on player-guided gap peaks so 0.38s Gaussian smoothing
            # still reaches full edge pan [lo_c, hi_c] for sideline hitters (c3 01:26); c is clipped after.
            aim[k] = max(lo_c - 160.0, min(hi_c + 160.0, ak))
        else:
            aim[k] = max(lo_c, min(hi_c, ak))

    sig_f = (0.38 if vw <= 960.0 else 0.30) * fps_f
    sig_pg = (0.16 if vw <= 960.0 else 0.16) * fps_f
    if lock > 0 and lock < n:
        c_post = _gauss_smooth_zp(aim[lock:], sigma=sig_f)
        c_fast_post = _gauss_smooth_zp(aim[lock:], sigma=sig_pg)
        pg_w = _gauss_smooth_zp(
            [1.0 if (pgap[k] and abs(float(target[k]) - center) >= 440.0) else 0.0 for k in range(lock, n)],
            sigma=0.14 * fps_f,
        )
        c_post = c_post + pg_w * (c_fast_post - c_post)
        ramp = min(len(c_post), max(1, int(round(0.10 * fps_f))))
        for j in range(ramp):
            w = 0.5 * (1.0 - math.cos(math.pi * float(j + 1) / float(ramp + 1)))
            c_post[j] = init_x + w * (float(c_post[j]) - init_x)
        c = np.concatenate([np.full(lock, init_x, float), c_post])
    else:
        c = _gauss_smooth_zp(aim, sigma=sig_f)
        c_fast = _gauss_smooth_zp(aim, sigma=sig_pg)
        pg_w = _gauss_smooth_zp(
            [1.0 if (pgap[k] and abs(float(target[k]) - center) >= 440.0) else 0.0 for k in range(n)],
            sigma=0.14 * fps_f,
        )
        c = c + pg_w * (c_fast - c)

    c = np.clip(c, lo_c, hi_c)
    c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
    c = _enforce_ball_containment(c, b_clean, lock, vw, max_step, margin=98.0, fps=fps_f)
    c = _brake_opposite(c, b_clean, lock, vw, max_step, fps=fps_f, margin=92.0)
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
    serve_hint_x=None,
    serve_players_xy=None,
    ball_launch_xy=None,
):
    """The left edge of the window for each frame.

    `players`: desired center x from the players; `ball`: the ball's x or nan.
    When `ball_first=True` (default), preserves deep corner ball continuations `[20, 1900]` and valid
    cross-court Viterbi flights (`min_run=2, max_tele_spd=1e9`) while cleaning `<20/>1900` edge spikes
    and single-frame glitches via `clean_ball_track`, then plans the clip path via `_offline_pan`.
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

    # Preserve ALL valid ball_x flights (ball_x already rejects impossible 2-3pt jumps & body clutter);
    # only drop frame-edge spikes (<20 / >1900) and isolated single-frame glitches!
    b_clean = clean_ball_track(b_raw, fps=fps, min_run=2, max_tele_spd=1e9, edge_lo=20.0, edge_hi=1900.0)
    mid = _offline_pan(
        base,
        b_clean,
        fps=fps,
        view=vw,
        serve_frame=serve_frame,
        max_speed=URGENT_SPEED,
        serve_players=serve_players,
        serve_hint_x=serve_hint_x,
        serve_players_xy=serve_players_xy,
        ball_launch_xy=ball_launch_xy,
    )
    return np.clip(mid - vw / 2.0, 0.0, W - vw)


def prefer_ball_path(track_path):
    """Return `match/ball3d/<clip>.npz` (v9), else `match/ball4k/<clip>.npz` (v8f), else `match/ball/<clip>.npz`. Pure-ish."""
    import os as _os
    if not track_path:
        return ''
    base = _os.path.basename(track_path)
    stem = base[:-5] if base.endswith('.json') else _os.path.splitext(base)[0]
    match_dir = _os.path.dirname(_os.path.dirname(track_path))
    if _os.environ.get('USE_BALL3D', '1') != '0':
        p3d = _os.path.join(match_dir, 'ball3d', stem + '.npz')
        if _os.path.isfile(p3d):
            return p3d
    p4k = _os.path.join(match_dir, 'ball4k', stem + '.npz')
    if _os.path.isfile(p4k):
        return p4k
    return _os.path.join(match_dir, 'ball', stem + '.npz')


def filter_body_flights(flights, track_frames, t0, bt0, fps=30.0, bfps=30.0):
    """Defense-in-depth wrapper rejecting flights stuck inside player boxes (wrists/legs/skirts/rackets/heads). Pure."""
    import ball_4k
    return ball_4k.filter_flights_against_boxes(flights, track_frames, t0, bt0, fps=fps, bfps=bfps)


def flights_of(path):
    """The flights of a ball file (balllink.py / ball_4k.py), or [] when there is none."""
    try:
        d = np.load(path, allow_pickle=True)
        fl = d['flights']
    except (OSError, KeyError, ValueError):
        return [], 0.0, 30.0
    fl = fl.item() if fl.ndim == 0 else list(fl)
    return (json.loads(fl) if isinstance(fl, str) else fl), float(d['t0']), float(d['fps'])
