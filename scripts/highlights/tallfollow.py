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
  4. Since 25 December 2026 the reel uses `plan_play` (the last part of this file): the place and the width of the
     window, planned together so that the ball and the near player who hits are in it, also where nobody sees the
     ball (`known_play`). `window` stays for the clips where that plan
     cannot be made.

Pure: numbers in, numbers out.
"""
import json
import math
import os
import time
import zipfile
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


def _at_serve(first, last, serve_frame, fps):
    """Is a flight from the frame `first` to `last` seen near the serve: from 0.5 s before it to 1.8 s after it? Pure."""
    return serve_frame is not None and last >= float(serve_frame) - 0.5 * fps and first <= float(serve_frame) + 1.8 * fps


def _next_court(xs, ys):
    """Is this flight the ball of the next court: high in the picture, flat, and at a side of it? The far end of our own court is not so wide there. Not to be asked at the serve (`_at_serve`). Pure."""
    x = float(np.mean(xs))
    return float(np.mean(ys)) < 460.0 and float(np.max(ys) - np.min(ys)) < 80.0 and (x < 220.0 or x > 1700.0)


def ball_x(flights, n, f0=0, fps=None, bfps=None, serve_frame=None):
    """The ball's x for each of n frames from frame f0 of the ball file: from clean flights that travel (a spot that
    stays in one place is a light or a logo, not a ball; competing own=0 clutter, frame-edge glitches x<80/>1840 or
    y<40/>1040, and short body-clutter detections are rejected), sorted by quality so the best flight wins overlaps.
    When `serve_frame` is given, flights overlapping `[serve_frame - 0.5 s, serve_frame + 1.8 s]` bypass the
    `own`/`body` clutter rejection so near-body serve launches (e.g. AH55 c4) are preserved."""
    out = np.full(n, np.nan)
    fps_f = float(fps) if (fps and float(fps) > 0) else 30.0
    scale = (float(bfps) / fps_f) if (fps and bfps and float(fps) > 0 and float(bfps) > 0) else 1.0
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
        in_srv = _at_serve(float(fr_out_all[0]), float(fr_out_all[-1]), serve_frame, fps_f)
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
        if not in_srv and _next_court(xs, ys):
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


EASE_MAX_ACC = 2.25       # ease: hard cap on the change of pan speed per frame (px/f^2); reel_qa v2.2 fails above 2.5
EASE_MAX_PXF = 15.5       # ease: hard pan speed cap on tall crops >= 880 px (reel_qa v2.2 fails above 16.5 px/f)
EASE_TURN_PXF = 3.7       # ease: at each turn the speed stays within +-this for EASE_TURN_DWELL frames (no twitch)
EASE_TURN_DWELL = 5       # ease: ... so a > +4 and a < -4 px/f frame are always more than 6 frames apart
EASE_LEAD_S = 0.14        # ease: a planned move may start up to this much earlier (the ramp is centred on the corner)
EASE_TRAIL_S = 0.10       # ease: ... and may end up to this much later (stop ramps are centred too)
EASE_SERVE_S = 0.50       # ease: after the still pre-serve hold, catch up at the plan's own nearby peak speed this long
EASE_MARGIN = 80.0        # ease: soft corridor keeps an observed ball this far inside the crop edge (where the plan did)


def _ease_pan(
    c,
    lock=0,
    fps=30.0,
    ball=None,
    ball_clean=None,
    view=VIEW,
    srv_box_bounds=None,
    hitter_bounds=None,
    max_acc=None,
    iters=12000,
    info=None,
):
    """Ease-in / ease-out of the finished pan path inside the planner's own corridor (owner review, 18 Dec 2026).

    The corridor taut-string planner limits speed only, so the crop jumped from standing still to the speed
    cap (14.8 px/f) in ONE frame and stopped just as hard. This finds the path nearest to the plan `c`
    (least squares, plus a light second-difference term) that obeys, as HARD rules:

    * the change of speed per frame is at most `max_acc` (default EASE_MAX_ACC) px/f^2, so every start,
      stop and turn becomes a ramp (reel_qa v2.2 counts the step out of the hold too);
    * frames before `lock` (the still pre-serve hold) stay exactly still, and the first move out of the
      hold is a ramp too;
    * speed stays under the plan's own local speed (14.8 px/f, or the plan's nearby peak where the plan
      went faster), so the peak speed never rises; on crops >= 880 px it never exceeds EASE_MAX_PXF;
    * a direction appears only where the plan moves that way within `EASE_LEAD_S` before / `EASE_TRAIL_S`
      after, and around each planner jolt and turn the speed changes one way only, so no new reversal;
      on crops >= 880 px each turn dwells within +-EASE_TURN_PXF for EASE_TURN_DWELL frames (no twitch);
    * over 3 frames the crop never moves against the observed `ball` more than the plan did (reel_qa
      opposite-direction rule);
    * the crop stays inside the frame.

    A soft (heavily weighted) corridor keeps the ball `EASE_MARGIN` px inside the crop edge, the live server
    box and the 78% hitter box (`srv_box_bounds`, `hitter_bounds` from the planner) wherever the plan met
    them (box rows weigh 10x a ball row). The ramps are centred on the plan's corners, so a full-speed
    start or stop costs only about v^2 / (8 * max_acc) px of position (12 px at 14.8 px/f).

    Solver: ADMM (alternating direction method of multipliers) with one dense SPD system, factorised once
    (pure numpy, O(n^2) per step). Pure.
    """
    src = np.asarray(c, float)
    n = len(src)
    lk = max(0, min(int(lock or 0), n))
    s0 = max(0, lk - 2)
    x0 = src[s0:]
    m = len(x0)
    acc = float(EASE_MAX_ACC if max_acc is None else max_acc)
    if m < 6 or acc <= 0.0:
        return src.copy()
    fps_f = max(float(fps), 1.0)
    vw = float(view)
    lo_c, hi_c = 0.5 * vw, float(W) - 0.5 * vw
    ms = URGENT_SPEED / fps_f
    v = np.diff(x0)
    av = np.abs(v)
    nfix = lk - s0
    hold = float(src[lk - 1]) if lk > 0 else None

    # Speed cap: the plan's own local speed (never above its peak), with a short catch-up after the hold
    cw = 3
    cap = np.maximum(ms, np.array([av[max(0, k - cw):k + cw + 1].max() for k in range(m - 1)]))
    if lk > 0:
        sw_n = int(round(EASE_SERVE_S * fps_f))
        k0 = lk - 1 - s0
        cap[k0:k0 + sw_n] = np.maximum(cap[k0:k0 + sw_n], float(av[k0:k0 + sw_n + cw + 1].max()))
    cap = np.minimum(cap, float(av[max(0, nfix - 1):].max()))
    if vw >= 880.0:
        cap = np.minimum(cap, EASE_MAX_PXF)

    # Direction box: a sign may appear only where the plan moves that way shortly after / before
    lw = max(1, int(round(EASE_LEAD_S * fps_f)))
    bw = max(0, int(round(EASE_TRAIL_S * fps_f)))
    vpad = np.concatenate([np.zeros(bw), v, np.zeros(lw)])
    fmax = np.array([vpad[k:k + bw + lw + 1].max() for k in range(m - 1)])
    fmin = np.array([vpad[k:k + bw + lw + 1].min() for k in range(m - 1)])
    lo1 = np.maximum(-cap, np.where(fmin < -1.0, fmin - 0.5, -0.9))
    hi1 = np.minimum(cap, np.where(fmax > 1.0, fmax + 0.5, 0.9))

    # Acceleration box, one-way (monotone) around each planner jolt so a ramp never wiggles
    lo2 = np.full(m - 2, -acc)
    hi2 = np.full(m - 2, acc)
    g = np.diff(v)
    up = np.zeros(m - 2, bool)
    dn = np.zeros(m - 2, bool)
    for k in np.nonzero(np.abs(g) > acc)[0]:
        h = int(np.ceil(abs(float(g[k])) / (2.0 * acc))) + 2
        if g[k] > 0.0:
            up[max(0, k - h):k + h + 1] = True
        else:
            dn[max(0, k - h):k + h + 1] = True
    lo2[up & ~dn] = 0.0
    hi2[dn & ~up] = 0.0

    # Turns: across every plan reversal the speed changes one way only and, on tall crops >= 880 px, dwells
    # within +-EASE_TURN_PXF for EASE_TURN_DWELL frames at the turn, so no 6-frame window holds both
    # > +4 and < -4 px/f (reel_qa v2.2 twitch). Narrower legacy crops keep the faster turn for containment.
    sig = np.nonzero(av > 1.0)[0]
    t_up = np.zeros(m - 2, bool)
    t_dn = np.zeros(m - 2, bool)
    dwell = []
    for ka, kb in zip(sig[:-1], sig[1:]):
        if v[ka] * v[kb] >= 0.0:
            continue
        pk = float(av[max(0, ka - 15):kb + 16].max())
        h = int(np.ceil(pk / acc)) + 2
        z0, z1 = max(0, int(ka) - h), min(m - 2, int(kb) + h)
        if v[ka] > 0.0:
            t_dn[z0:z1] = True
        else:
            t_up[z0:z1] = True
        r = (int(ka) + int(kb) + 1) // 2
        dwell.extend(range(max(nfix, r - EASE_TURN_DWELL // 2), min(m - 1, r - EASE_TURN_DWELL // 2 + EASE_TURN_DWELL)))
    t_one = t_up ^ t_dn
    lo2[t_one & t_up & ~dn] = 0.0
    hi2[t_one & t_dn & ~up] = 0.0
    lo2[t_up & t_dn] = -acc
    hi2[t_up & t_dn] = acc
    def _pad(arr):
        a = np.asarray(arr, float)[s0:s0 + m] if arr is not None else np.full(m, np.nan)
        return np.concatenate([a, np.full(m - len(a), np.nan)]) if len(a) < m else a

    b_cl = _pad(ball if ball_clean is None else ball_clean)
    if dwell and vw >= 880.0:
        dw = np.array(sorted(set(dwell)), int)
        edge_r = 0.5 * float(vw) - 40.0
        for dj in dw:
            lim_d = 3.6 if (not np.isnan(b_cl[dj]) and abs(float(b_cl[dj]) - float(x0[dj])) > edge_r) else EASE_TURN_PXF
            lo1[dj] = max(lo1[dj], -lim_d)
            hi1[dj] = min(hi1[dj], lim_d)

    # Position box: the still hold, the frame edges
    lo0 = np.full(m, lo_c)
    hi0 = np.full(m, hi_c)
    if nfix:
        lo0[:nfix] = hold
        hi0[:nfix] = hold

    # 3-frame ball direction (reel_qa opposite-direction rule): never against the ball more than the plan
    b_dir = _pad(ball)
    d3 = []
    lo3 = []
    hi3 = []
    for k in range(m - 3):
        if np.isnan(b_dir[k]) or np.isnan(b_dir[k + 3]):
            continue
        db = (float(b_dir[k + 3]) - float(b_dir[k])) / 3.0
        if abs(db) <= 3.0:
            continue
        dc = float(x0[k + 3] - x0[k])
        d3.append(k)
        if db > 0.0:
            lo3.append(min(dc, -2.5))
            hi3.append(np.inf)
        else:
            lo3.append(-np.inf)
            hi3.append(max(dc, 2.5))
    d3 = np.array(d3, int)
    lo3 = np.array(lo3, float)
    hi3 = np.array(hi3, float)

    # Soft corridor: ball margin, live server box, 78% hitter box (each widened to hold the plan itself)
    off = max(60.0, 0.5 * vw - EASE_MARGIN)
    ci = []
    loC = []
    hiC = []
    wC = []
    for j in range(nfix, m):
        k = s0 + j
        lo_k, hi_k = -np.inf, np.inf
        w_k = 50.0
        if not np.isnan(b_cl[j]):
            lo_k, hi_k = float(b_cl[j]) - off, float(b_cl[j]) + off
            if vw >= 880.0 and abs(float(b_cl[j]) - float(x0[j])) > 0.5 * vw - 45.0:
                w_k = 180.0
        for bnd in (srv_box_bounds, hitter_bounds):
            if bnd and k in bnd:
                w_k = 500.0
                blo, bhi = float(bnd[k][0]), float(bnd[k][1])
                if max(lo_k, blo) <= min(hi_k, bhi):
                    lo_k, hi_k = max(lo_k, blo), min(hi_k, bhi)
                else:
                    lo_k, hi_k = blo, bhi
        if lo_k == -np.inf and hi_k == np.inf:
            continue
        ci.append(j)
        wC.append(w_k)
        loC.append(min(lo_k, float(x0[j])))
        hiC.append(max(hi_k, float(x0[j])))
    ci = np.array(ci, int)
    loC = np.array(loC, float)
    hiC = np.array(hiC, float)
    w_corr = np.array(wC, float)   # server / hitter box rows weigh 10x a ball-margin row

    n3 = len(d3)
    nC = len(ci)

    def _a_op(x):
        d1 = x[1:] - x[:-1]
        return [x, d1, d1[1:] - d1[:-1], x[d3 + 3] - x[d3], x[ci]]

    def _at_op(p):
        out = p[0].copy()
        out[1:] += p[1]
        out[:-1] -= p[1]
        out[2:] += p[2]
        out[1:-1] -= 2.0 * p[2]
        out[:-2] += p[2]
        if n3:
            np.add.at(out, d3 + 3, p[3])
            np.add.at(out, d3, -p[3])
        if nC:
            np.add.at(out, ci, p[4])
        return out

    def _gram(rows_idx, coefs):
        # sum over rows r of a_r a_r^T, each row having `coefs` at columns `rows_idx + offsets`
        out = np.zeros((m, m))
        for (oi, ci_), (oj, cj_) in ((p, q) for p in coefs for q in coefs):
            np.add.at(out, (rows_idx + oi, rows_idx + oj), ci_ * cj_)
        return out

    d2td2 = _gram(np.arange(m - 2), ((0, 1.0), (1, -2.0), (2, 1.0)))
    ata = np.eye(m) + _gram(np.arange(m - 1), ((0, -1.0), (1, 1.0))) + d2td2
    if n3:
        ata += _gram(d3, ((0, -1.0), (3, 1.0)))
    if nC:
        ata[ci, ci] += 1.0
    rho = 300.0
    lam = 3.0
    k_inv = np.linalg.inv(np.eye(m) + lam * d2td2 + rho * ata)

    lows = [lo0, lo1, lo2, lo3, loC]
    highs = [hi0, hi1, hi2, hi3, hiC]
    z = [np.clip(a, l, h) for a, l, h in zip(_a_op(x0), lows, highs)]
    u = [np.zeros_like(a) for a in z]
    alpha = 1.6
    x = x0.copy()
    res = np.inf
    it = 0
    for it in range(int(iters)):
        x = k_inv @ (x0 + rho * _at_op([zz - uu for zz, uu in zip(z, u)]))
        ax = _a_op(x)
        for j in range(5):
            r = alpha * ax[j] + (1.0 - alpha) * z[j]
            vj = r + u[j]
            pj = np.clip(vj, lows[j], highs[j])
            zj = (rho * vj + w_corr * pj) / (rho + w_corr) if j == 4 else pj
            u[j] = u[j] + r - zj
            z[j] = zj
        if it % 25 == 24:
            res = max((float(np.max(np.abs(ax[j] - z[j]))) if len(z[j]) else 0.0) for j in range(4))
            if res < 1e-3:
                break
    out = src.copy()
    out[s0:] = x
    if lk > 0:
        out[:lk] = hold
    out = np.clip(out, lo_c, hi_c)
    if info is not None:
        info.append({'iters': it + 1, 'residual': res})
    return out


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


def _pchip_interp(ts, xs, n):
    """Fritsch-Carlson monotone piecewise cubic Hermite interpolation on integer grid `0..n-1`.

    Mathematically guaranteed 0-overshoot between every consecutive keyframe pair `(t_k, x_k) -> (t_{k+1}, x_{k+1})`,
    with `C^1`-continuous velocity and zero slope at every local extremum. Pure numpy/stdlib.
    """
    n = int(n)
    if n <= 0:
        return np.array([], float)
    if not ts or not xs:
        return np.zeros(n, float)
    # Deduplicate strictly increasing knot frames (keep last value on equal t)
    pairs = sorted((float(t), float(x)) for t, x in zip(ts, xs))
    kt = []
    kx = []
    for t, x in pairs:
        if kt and abs(t - kt[-1]) < 1e-6:
            kx[-1] = x
        else:
            kt.append(t)
            kx.append(x)
    m = len(kt)
    if m == 1:
        return np.full(n, kx[0], float)
    if m == 2:
        t0, t1 = kt[0], kt[1]
        x0, x1 = kx[0], kx[1]
        dt = max(1e-6, t1 - t0)
        out = np.empty(n, float)
        for k in range(n):
            if k <= t0:
                out[k] = x0
            elif k >= t1:
                out[k] = x1
            else:
                u = (float(k) - t0) / dt
                s = u * u * (3.0 - 2.0 * u)
                out[k] = x0 + (x1 - x0) * s
        return out

    h = [kt[i + 1] - kt[i] for i in range(m - 1)]
    d = [(kx[i + 1] - kx[i]) / max(1e-6, h[i]) for i in range(m - 1)]
    tang = [0.0] * m
    # Interior tangents: weighted harmonic mean where consecutive secants agree in sign, else 0 (extremum)
    for i in range(1, m - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            tang[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            tang[i] = 0.0

    # Non-overshooting Fritsch-Carlson endpoint tangents
    def _end_slope(h0, h1, d0, d1):
        sl = ((2.0 * h0 + h1) * d0 - h0 * d1) / max(1e-6, h0 + h1)
        if sl * d0 <= 0.0:
            return 0.0
        if d0 * d1 < 0.0 and abs(sl) > abs(3.0 * d0):
            return 3.0 * d0
        if abs(sl) > abs(3.0 * d0):
            return 3.0 * d0
        return sl

    tang[0] = _end_slope(h[0], h[1], d[0], d[1])
    tang[m - 1] = _end_slope(h[m - 2], h[m - 3], d[m - 2], d[m - 3])

    out = np.empty(n, float)
    seg = 0
    for k in range(n):
        fk = float(k)
        if fk <= kt[0]:
            out[k] = kx[0]
            continue
        if fk >= kt[m - 1]:
            out[k] = kx[m - 1]
            continue
        while seg < m - 2 and fk > kt[seg + 1]:
            seg += 1
        hi = max(1e-6, h[seg])
        u = (fk - kt[seg]) / hi
        u2 = u * u
        u3 = u2 * u
        h00 = 2.0 * u3 - 3.0 * u2 + 1.0
        h10 = u3 - 2.0 * u2 + u
        h01 = -2.0 * u3 + 3.0 * u2
        h11 = u3 - u2
        out[k] = h00 * kx[seg] + h10 * hi * tang[seg] + h01 * kx[seg + 1] + h11 * hi * tang[seg + 1]
    return out


def extract_hitter_anchors(
    hits_frames,
    track_frames,
    wrist_by_hit=None,
    ball_x=None,
    serve_frame=0,
    fps=30.0,
):
    """Identify independent active-hitter anchors `[(frame, cx, bx0, bx1, is_blind), ...]` at audio/racket hits.

    Matches `reel_qa.check_hitter_in_frame` so the panner frames the true striker even across TrackNet blind gaps! Pure.
    """
    if not hits_frames or not track_frames:
        return []
    n = len(track_frames)
    lo = max(0, int(serve_frame or 0))
    wbh = wrist_by_hit or {}
    bx_l = ball_x if ball_x is not None else []
    anchors = []
    for hf_raw in sorted(set(int(h) for h in hits_frames)):
        if hf_raw < lo or hf_raw >= n:
            continue
        f_boxes = track_frames[hf_raw] or {}
        if not f_boxes:
            continue
        striker_pid = None
        b_med = None
        if len(bx_l) > 0:
            b_near = [
                float(bx_l[k]) for k in range(max(lo, hf_raw - 4), min(len(bx_l), hf_raw + 5))
                if not np.isnan(float(bx_l[k]))
            ]
            if not b_near:
                b_near = [
                    float(bx_l[k]) for k in range(max(lo, hf_raw - 9), min(len(bx_l), hf_raw + 10))
                    if not np.isnan(float(bx_l[k]))
                ]
            if b_near:
                b_med = float(np.median(b_near))

        def _box_ball_dist(pid_k):
            bx_k = f_boxes.get(pid_k) if pid_k in f_boxes else f_boxes.get(str(pid_k))
            if bx_k is None or len(bx_k) < 4 or b_med is None:
                return 0.0
            return max(0.0, float(bx_k[0]) - b_med, b_med - float(bx_k[2]))

        ws_map = wbh.get(hf_raw) or {}
        ws_items = [
            (int(pid), float(ws))
            for pid, ws in ws_map.items()
            if (pid in f_boxes or str(pid) in f_boxes) and (b_med is None or _box_ball_dist(int(pid)) <= 280.0)
        ]
        if ws_items:
            ws_items.sort(key=lambda it: it[1], reverse=True)
            top_pid, top_ws = ws_items[0]
            sec_ws = ws_items[1][1] if len(ws_items) > 1 else 0.0
            min_ws = 0.085 if b_med is not None else 0.095
            min_ratio = 1.30 if b_med is not None else 1.35
            if top_ws >= min_ws and (len(ws_items) == 1 or top_ws >= min_ratio * max(sec_ws, 0.01)):
                striker_pid = top_pid
        if striker_pid is None and b_med is not None:
            best_p = min(
                f_boxes.items(),
                key=lambda kv: max(0.0, float(kv[1][0]) - b_med, b_med - float(kv[1][2])) + 0.1 * abs(0.5 * (float(kv[1][0]) + float(kv[1][2])) - b_med),
            )
            b_dist = max(0.0, float(best_p[1][0]) - b_med, b_med - float(best_p[1][2]))
            if b_dist <= 150.0:
                striker_pid = int(best_p[0])
        if striker_pid is None:
            continue
        box = f_boxes.get(striker_pid) if striker_pid in f_boxes else f_boxes.get(str(striker_pid))
        if box is None or len(box) < 4:
            continue
        bx0 = max(0.0, float(box[0]))
        bx1 = min(float(W), float(box[2]))
        cx = 0.5 * (bx0 + bx1)
        is_blind = (b_med is None)
        anchors.append((hf_raw, cx, bx0, bx1, is_blind))
    return anchors


def track_frames_with_unlabelled(tr, off, nf, track_at_fn=None):
    """Build per-frame player box dicts combining identity-verified `players` + `unlabelled` court tracklets.

    Used strictly for framing/panning/hitter/server geometry (never for name tags on screen). Pure.
    """
    if track_at_fn is None:
        from closeup import track_at as track_at_fn
    frames = [dict(track_at_fn(tr, q + off)) for q in range(int(nf))] if tr else [{} for _ in range(int(nf))]
    unlab = (tr or {}).get('unlabelled') or []
    if not unlab:
        return frames
    for idx_u, rec in enumerate(unlab):
        uid = int(rec.get('id', -1 - idx_u))
        fs = rec.get('f') or []
        boxes = rec.get('box') or []
        if not fs or len(fs) != len(boxes):
            continue
        f_arr = np.asarray(fs, float)
        b_arr = np.asarray(boxes, float)
        for q in range(int(nf)):
            fq = float(q + off)
            if fq < f_arr[0] - 4.0 or fq > f_arr[-1] + 4.0:
                continue
            j = int(np.searchsorted(f_arr, fq))
            if j == 0:
                bx = b_arr[0]
            elif j >= len(f_arr):
                bx = b_arr[-1]
            else:
                f0, f1 = f_arr[j - 1], f_arr[j]
                if f1 - f0 > 18.0:
                    continue
                u = (fq - f0) / max(1e-6, f1 - f0)
                bx = (1.0 - u) * b_arr[j - 1] + u * b_arr[j]
            frames[q][uid] = [float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])]
    return frames


def wrist_speeds_at_hits(tr, hits_frames, t0, fps=30000.0 / 1001.0):
    """Compute per-player pose wrist speed around each clip-relative hit frame (named + unlabelled tracklets), in body heights
    per frame of `REF_FPS`. The lengths are times: it looks 8 pictures of `REF_FPS` (0.27 s) to each side of the hit, and the wrist must
    be that fast in two steps of such a picture (0.07 s), so that a jump of the pose is no swing. A track with more pictures is read at
    about that rate, so the same swing gives about the same number. Pure."""
    out = {}
    if not tr or not hits_frames:
        return out
    tr_fps = float(tr.get('fps') or fps)
    tr_t0 = float(tr.get('t0') or 0.0)
    fps_f = max(1.0, float(fps))
    around, step = 8.0 * tr_fps / REF_FPS, max(1, int(round(tr_fps / REF_FPS)))       # in pictures of the track
    records = []
    for pid_s, pl_rec in ((tr.get('players') or {}).items()):
        if str(pid_s).lstrip('-').isdigit() and isinstance(pl_rec, dict) and pl_rec.get('kp') and pl_rec.get('f'):
            records.append((int(pid_s), pl_rec))
    for idx_u, pl_rec in enumerate(tr.get('unlabelled') or []):
        if isinstance(pl_rec, dict) and pl_rec.get('kp') and pl_rec.get('f'):
            records.append((int(pl_rec.get('id', -1 - idx_u)), pl_rec))
    if not records:
        return out
    for hf in set(int(h) for h in hits_frames):
        t_abs = float(t0) + hf / fps_f
        fr_q = (t_abs - tr_t0) * tr_fps
        per_p = {}
        for pid_i, pl_rec in records:
            fs_p = np.asarray(pl_rec['f'], float)
            mk = np.abs(fs_p - fr_q) <= around
            if int(mk.sum()) < 3:
                continue
            kp_p = np.asarray(pl_rec['kp'], float)[mk]
            bx_p = np.asarray(pl_rec['box'], float)[mk]
            ff_p = fs_p[mk]
            hgt_p = float(np.median(bx_p[:, 3] - bx_p[:, 1]))
            ws_p = 0.0
            for w_idx in (9, 10):
                ok_w = kp_p[:, w_idx, 2] > 0.3
                if step > 1:
                    last_f = -math.inf
                    for k in np.nonzero(ok_w)[0]:
                        ok_w[k] = ff_p[k] - last_f >= step
                        last_f = ff_p[k] if ok_w[k] else last_f
                if int(ok_w.sum()) >= 3:
                    dw = np.linalg.norm(np.diff(kp_p[ok_w][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff_p[ok_w]), 1.0)
                    sust = float(np.max(np.minimum(dw[:-1], dw[1:]))) if len(dw) >= 2 else float(dw[0])
                    ws_p = max(ws_p, sust / max(hgt_p, 1.0))
            per_p[pid_i] = round(ws_p * tr_fps / REF_FPS, 3)       # for 1/30 s, whatever the rate of the track is
        if per_p:
            out[hf] = per_p
    return out


def _pchip_simplify_curve(arr, lock, fps, min_amp=120.0, min_sep_s=0.45):
    """Extract turning-point keyframes from a curve, prune dizzy micro-reversals, and rebuild via monotone PCHIP.

    Guarantees ZERO overshoots between keyframes and collapses sub-second jitter bursts cleanly. Pure.
    """
    n = len(arr)
    if n <= 3:
        return np.asarray(arr, float).copy()
    lk = max(0, min(n - 1, int(lock)))
    src = [float(x) for x in arr]
    min_sep = max(2, int(round(float(min_sep_s) * max(float(fps), 1.0))))
    # Extract monotonic-run turning points AND plateau start/end corners on [lk .. n-1]
    knots = [(lk, src[lk])]
    last_dir = 0
    for k in range(lk + 1, n - 1):
        d1 = src[k] - src[k - 1]
        d2 = src[k + 1] - src[k]
        s1 = 1 if d1 > 0.05 else (-1 if d1 < -0.05 else 0)
        s2 = 1 if d2 > 0.05 else (-1 if d2 < -0.05 else 0)
        if s1 != 0:
            last_dir = s1
        is_rev = (s1 != 0 and s2 != 0 and s1 != s2) or (last_dir != 0 and s2 != 0 and last_dir != s2)
        is_plat = (s1 == 0 and s2 != 0) or (s1 != 0 and s2 == 0)
        if is_plat:
            if k - knots[-1][0] >= 2:
                knots.append((k, src[k]))
        elif is_rev:
            if k - knots[-1][0] >= max(2, min_sep // 3):
                knots.append((k, src[k]))
            elif abs(src[k] - knots[-1][1]) > abs(src[knots[-1][0]] - (knots[-2][1] if len(knots) >= 2 else src[lk])):
                knots[-1] = (k, src[k])
    if knots[-1][0] < n - 1:
        knots.append((n - 1, src[n - 1]))

    # Prune ONLY small, rapid dizzy zig-zags (never pop genuine corner extrema or plateau starts!)
    max_zig_span = max(min_sep, int(round(1.1 * max(float(fps), 1.0))))
    s_lo_all, s_hi_all = min(src[lk:]), max(src[lk:])
    changed = True
    while changed and len(knots) > 3:
        changed = False
        i = 1
        while i < len(knots) - 1:
            t0, x0 = knots[i - 1]
            t1, x1 = knots[i]
            t2, x2 = knots[i + 1]
            dx1 = x1 - x0
            dx2 = x2 - x1
            is_zig = (dx1 * dx2 < 0.0) and abs(dx1) >= 2.0 and abs(dx2) >= 2.0
            near_extreme = (x1 <= s_lo_all + 45.0) or (x1 >= s_hi_all - 45.0)
            amp = min(abs(dx1), abs(dx2))
            if is_zig and (not near_extreme) and (t2 - t0 <= max_zig_span) and (amp < float(min_amp) and max(abs(dx1), abs(dx2)) < float(min_amp) * 1.6):
                knots.pop(i)
                changed = True
                continue
            i += 1

    # Keep faithful mid-span anchors on monotonic spans > 0.50 s so corner pans arrive on time with zero overshoot
    dense = [knots[0]]
    long_span = max(6, int(round(0.50 * max(float(fps), 1.0))))
    for t1, x1 in knots[1:]:
        t0, x0 = dense[-1]
        if t1 - t0 > long_span:
            steps_m = max(2, int(math.ceil(float(t1 - t0) / float(long_span))))
            for s_i in range(1, steps_m):
                tm = int(round(t0 + (t1 - t0) * s_i / float(steps_m)))
                xm = float(src[tm])
                # Clamp midpoint strictly inside [min(x0, x1), max(x0, x1)] to preserve exact monotonicity!
                lo_m, hi_m = min(x0, x1), max(x0, x1)
                dense.append((tm, max(lo_m, min(hi_m, xm))))
        dense.append((t1, x1))

    ts = [p[0] for p in dense]
    xs = [p[1] for p in dense]
    out = _pchip_interp(ts, xs, n)
    if lk > 0:
        out[:lk] = src[:lk]
    return out


def _damp_dizzy_bursts(c, b_clean, lock, vw, fps=30.0, max_rev_3s=2, dir_thr=1.0):
    """Flatten localized >2 reversals inside any 3-second sliding window without losing observed ball containment. Pure."""
    out = np.asarray(c, float).copy()
    n = len(out)
    lk = max(0, min(n, int(lock)))
    if n - lk < 12:
        return out
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    max_off = max(60.0, float(vw) * 0.5 - 86.0)
    fps_f = max(1.0, float(fps))
    win_3s = int(round(3.0 * fps_f))

    for _pass in range(10):
        rev_frames = []
        last_dir = 0
        for k in range(lk, n - 1):
            d = float(out[k + 1] - out[k])
            cd = 1 if d > float(dir_thr) else (-1 if d < -float(dir_thr) else 0)
            if cd != 0:
                if last_dir != 0 and cd != last_dir:
                    rev_frames.append(k)
                last_dir = cd
        worst_win = None
        for idx_r, rf in enumerate(rev_frames):
            grp = [rf2 for rf2 in rev_frames[idx_r:] if rf2 - rf <= win_3s]
            if len(grp) > int(max_rev_3s):
                worst_win = grp
                break
        if worst_win is None:
            break
        # Pick the smallest-excursion non-corner reversal inside the offending 3s burst and linearly bridge around it
        best_rf = None
        best_amp = 1e9
        for idx_g, rf in enumerate(worst_win):
            # Never flatten a genuine corner hold (within 80 px of left/right wall)!
            if float(out[rf]) <= lo_c + 80.0 or float(out[rf]) >= hi_c - 80.0:
                continue
            r_idx = rev_frames.index(rf)
            p_prev = rev_frames[r_idx - 1] if r_idx > 0 else max(lk, rf - int(round(0.6 * fps_f)))
            p_next = rev_frames[r_idx + 1] if r_idx + 1 < len(rev_frames) else min(n - 1, rf + int(round(0.6 * fps_f)))
            amp = min(abs(float(out[rf]) - float(out[p_prev])), abs(float(out[p_next]) - float(out[rf])))
            if amp < best_amp:
                best_amp = amp
                best_rf = rf
        if best_rf is None or best_amp >= 240.0:
            break
        a = max(lk, best_rf - int(round(0.40 * fps_f)))
        b = min(n - 1, best_rf + int(round(0.40 * fps_f)))
        if b <= a + 1:
            break
        ks = np.arange(a, b + 1, dtype=float)
        cand = np.interp(ks, [float(a), float(b)], [float(out[a]), float(out[b])])
        # Keep observed balls inside safe margin while flattening the micro-wobble
        for idx_k, k in enumerate(range(a, b + 1)):
            bk = float(b_clean[k])
            if not np.isnan(bk):
                cand[idx_k] = float(np.clip(cand[idx_k], max(lo_c, bk - max_off), min(hi_c, bk + max_off)))
        # Mild local blend + strict 14.8 px/f cap so damping never inflates p95 speed
        cand = _gauss_smooth_zp(cand, sigma=max(1.5, 0.08 * fps_f))
        cand = _lipschitz_zp(cand, 444.0 / fps_f)
        out[a:b + 1] = np.clip(cand, lo_c, hi_c)
    return out


def _taut_string_knots(lo_b, hi_b, x0=None):
    """Exact 2-deque funnel taut-string path inside corridor `[lo_b[k], hi_b[k]]` (Lee-Preparata / Davies-Kovac).

    Mathematically minimizes total variation and direction reversals while guaranteeing `lo_b[k] <= s[k] <= hi_b[k]`
    with ZERO overshoots and ZERO interior jitter knots. Returns ordered knot list `[(t_0, x_0), ..., (t_m, x_m)]`. Pure.
    """
    from collections import deque

    n = len(lo_b)
    if n == 0:
        return []
    if n == 1:
        x_init = float(0.5 * (lo_b[0] + hi_b[0])) if x0 is None else float(np.clip(x0, lo_b[0], hi_b[0]))
        return [(0, x_init)]

    def _cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    x_a = float(0.5 * (lo_b[0] + hi_b[0])) if x0 is None else float(np.clip(x0, lo_b[0], hi_b[0]))
    apex = (0, x_a)
    knots = [apex]
    U = deque([apex])
    L = deque([apex])
    k = 1
    while k < n:
        lo_k = float(lo_b[k])
        hi_k = float(hi_b[k])
        if lo_k > hi_k:
            mid = 0.5 * (lo_k + hi_k)
            lo_k = hi_k = mid
        pu = (k, hi_k)
        pl = (k, lo_k)
        if len(U) >= 2 and _cross(U[0], U[1], pl) > 1e-9:
            U.popleft()
            apex = U[0]
            knots.append(apex)
            L = deque([apex])
            U = deque([apex])
            k = apex[0] + 1
            continue
        if len(L) >= 2 and _cross(L[0], L[1], pu) < -1e-9:
            L.popleft()
            apex = L[0]
            knots.append(apex)
            L = deque([apex])
            U = deque([apex])
            k = apex[0] + 1
            continue
        while len(L) >= 2 and _cross(L[-2], L[-1], pl) >= 0.0:
            L.pop()
        L.append(pl)
        while len(U) >= 2 and _cross(U[-2], U[-1], pu) <= 0.0:
            U.pop()
        U.append(pu)
        k += 1

    # Close cleanly to n-1 via exact funnel check (prefer flat slope when feasible)
    end_x = float(np.clip(apex[1], lo_b[-1], hi_b[-1]))
    pe = (n - 1, end_x)
    while len(U) >= 2 and _cross(U[0], U[1], pe) > 1e-9:
        U.popleft()
        apex = U[0]
        knots.append(apex)
    while len(L) >= 2 and _cross(L[0], L[1], pe) < -1e-9:
        L.popleft()
        apex = L[0]
        knots.append(apex)
    if knots[-1][0] < n - 1:
        knots.append((n - 1, float(np.clip(apex[1], lo_b[-1], hi_b[-1]))))
    return knots


def _propagate_lipschitz_corridor(lo_soft, hi_soft, lo_hard, hi_hard, max_step, x0=None):
    """Propagate symmetric zero-phase `|dc/dk| <= max_step` feasibility through `[lo_soft, hi_soft]`.

    Ensures the camera smoothly leads into hitters, corners, and server boxes 0.4–1.0 s BEFORE impact without
    causal lag or single-frame spikes. On impossible full-court whips faster than `max_step`, splits the error
    symmetrically (zero-phase midpoint) so longest out-of-frame streak is minimized. Pure.
    """
    n = len(lo_soft)
    lo_base = [float(x) for x in lo_soft]
    hi_base = [float(x) for x in hi_soft]
    ms = max(0.5, float(max_step))

    for k in range(n):
        if lo_base[k] > hi_base[k]:
            mid = 0.5 * (lo_base[k] + hi_base[k])
            lo_base[k] = max(float(lo_hard[k]), min(float(hi_hard[k]), mid))
            hi_base[k] = lo_base[k]

    if x0 is not None and n > 0:
        x_c = float(np.clip(x0, lo_hard[0], hi_hard[0]))
        lo_base[0] = x_c
        hi_base[0] = x_c

    # Independent backward pass (early lead-in for upcoming targets)
    lo_b = list(lo_base)
    hi_b = list(hi_base)
    for k in range(n - 2, -1, -1):
        req_lo = lo_b[k + 1] - ms
        req_hi = hi_b[k + 1] + ms
        nlo = max(lo_b[k], req_lo)
        nhi = min(hi_b[k], req_hi)
        if nlo <= nhi:
            lo_b[k], hi_b[k] = nlo, nhi
        else:
            hlo = max(float(lo_hard[k]), req_lo)
            hhi = min(float(hi_hard[k]), req_hi)
            if hlo <= hhi:
                lo_b[k], hi_b[k] = hlo, hhi
            else:
                # Step full ±max_step toward [lo_hard[k], hi_hard[k]] so symmetric midpoint splits whip error evenly
                cl = req_lo if req_lo > float(hi_hard[k]) else req_hi
                lo_b[k] = hi_b[k] = cl

    # Independent forward pass (smooth follow-through from past targets)
    lo_f = list(lo_base)
    hi_f = list(hi_base)
    for k in range(1, n):
        req_lo = lo_f[k - 1] - ms
        req_hi = hi_f[k - 1] + ms
        nlo = max(lo_f[k], req_lo)
        nhi = min(hi_f[k], req_hi)
        if nlo <= nhi:
            lo_f[k], hi_f[k] = nlo, nhi
        else:
            hlo = max(float(lo_hard[k]), req_lo)
            hhi = min(float(hi_hard[k]), req_hi)
            if hlo <= hhi:
                lo_f[k], hi_f[k] = hlo, hhi
            else:
                cl = req_lo if req_lo > float(hi_hard[k]) else req_hi
                lo_f[k] = hi_f[k] = cl

    # Symmetric zero-phase intersection (midpoint wherever a fast cross-court whip exceeds max_step)
    lo = [0.0] * n
    hi = [0.0] * n
    for k in range(n):
        ilo = max(lo_b[k], lo_f[k])
        ihi = min(hi_b[k], hi_f[k])
        if ilo <= ihi:
            lo[k], hi[k] = ilo, ihi
        else:
            mid = 0.5 * (ilo + ihi)
            lo[k] = hi[k] = mid
    if x0 is not None and n > 0:
        x_c = float(np.clip(x0, lo_hard[0], hi_hard[0]))
        lo[0] = hi[0] = x_c
    return lo, hi


def _eval_taut_pchip(knots, lo_hard, hi_hard, n, max_step):
    """Evaluate monotone C1 PCHIP through taut-string knots with zero overshoot, `|dc| <= max_step`, and hard-corridor guarantee. Pure."""
    if not knots:
        return np.zeros(n, float)
    if len(knots) == 1:
        return np.full(n, float(knots[0][1]), float)

    # Piecewise linear baseline (exact taut string)
    ts0 = [int(p[0]) for p in knots]
    xs0 = [float(p[1]) for p in knots]
    lin = np.interp(np.arange(n, dtype=float), np.asarray(ts0, float), np.asarray(xs0, float))

    # Insert interior midpoint knots on steep spans so cubic Hermite's 1.5x peak slope stays strictly <= max_step
    dense = [knots[0]]
    ms = max(0.5, float(max_step))
    for t1, x1 in knots[1:]:
        t0, x0 = dense[-1]
        dt = t1 - t0
        if dt >= 4:
            chord_spd = abs(x1 - x0) / float(dt)
            if chord_spd * 1.48 > ms:
                # 3-subsegment flat-middle ramp keeps peak PCHIP slope <= 1.05 * chord_spd <= max_step
                m1 = t0 + max(1, dt // 4)
                m2 = t1 - max(1, dt // 4)
                if m1 > t0:
                    dense.append((m1, float(lin[m1])))
                if m2 > m1 and m2 < t1:
                    dense.append((m2, float(lin[m2])))
        dense.append((t1, x1))

    # Evaluate PCHIP and repair any rare hard-corridor bowing by inserting the exact taut-string midpoint
    for _ in range(3):
        ts = [int(p[0]) for p in dense]
        xs = [float(p[1]) for p in dense]
        arr = _pchip_interp(ts, xs, n)
        worst_k = None
        worst_err = 0.0
        for k in range(n):
            err = max(float(lo_hard[k]) - float(arr[k]), float(arr[k]) - float(hi_hard[k]))
            if err > worst_err:
                worst_err = err
                worst_k = k
        if worst_k is None or worst_err <= 2.0:
            return arr
        if worst_k in set(ts):
            break
        dense.append((worst_k, float(lin[worst_k])))
        dense.sort(key=lambda p: p[0])
    return _pchip_interp([int(p[0]) for p in dense], [float(p[1]) for p in dense], n)


def _measure_pan_metrics(c, b_clean, lock, fps=30.0, dir_thr=1.0, end_k=None):
    """Measure `(mean_pxf, rev_per_s, max_rev_3s, burst_spans, mean_off, n_overshoots, rev_frames)` over `[lock..end_k]` matching `reel_qa.check_pan_smoothness`. Pure."""
    n = len(c)
    lk = max(0, min(n, int(lock)))
    hi = n if end_k is None else max(lk, min(n, int(end_k)))
    if hi - lk < 4:
        return 0.0, 0.0, 0, [], 0.0, 0, []
    fps_f = max(1.0, float(fps))
    dx = [float(c[k + 1]) - float(c[k]) for k in range(lk, hi - 1)]
    mean_pxf = sum(abs(d) for d in dx) / float(max(1, len(dx)))
    rev_frames = []
    last_dir = 0
    for off, d in enumerate(dx):
        cd = 1 if d > float(dir_thr) else (-1 if d < -float(dir_thr) else 0)
        if cd != 0:
            if last_dir != 0 and cd != last_dir:
                rev_frames.append(lk + off)
            last_dir = cd
    dur_s = max(1.0 / fps_f, float(hi - lk) / fps_f)
    rev_per_s = len(rev_frames) / dur_s
    win_3s = int(round(3.0 * fps_f))
    max_rev_3s = 0
    burst_spans = []
    for idx_r, rf in enumerate(rev_frames):
        grp = [rf2 for rf2 in rev_frames[idx_r:] if rf2 - rf <= win_3s]
        if len(grp) > max_rev_3s:
            max_rev_3s = len(grp)
        if len(grp) > 2:
            burst_spans.append((grp[0], grp[-1]))
    win_os = max(3, int(round(0.70 * fps_f)))
    n_os = 0
    for rf in rev_frames:
        a0 = max(lk, rf - win_os)
        a1 = min(hi - 1, rf + win_os)
        sw_in = float(c[rf]) - float(c[a0])
        sw_out = float(c[a1]) - float(c[rf])
        if sw_in * sw_out < 0.0 and min(abs(sw_in), abs(sw_out)) >= 120.0:
            b_near = [float(b_clean[q]) for q in range(max(lk, rf - 4), min(hi, rf + 5)) if not np.isnan(b_clean[q])]
            if b_near:
                bm = float(np.median(b_near))
                crf = float(c[rf])
                if (sw_in > 0.0 and crf - bm > 110.0) or (sw_in < 0.0 and bm - crf > 110.0):
                    n_os += 1
            elif min(abs(sw_in), abs(sw_out)) >= 170.0:
                n_os += 1
    offs = [abs(float(c[k]) - float(b_clean[k])) for k in range(lk, hi) if not np.isnan(b_clean[k])]
    mean_off = (sum(offs) / float(len(offs))) if offs else 0.0
    return mean_pxf, rev_per_s, max_rev_3s, burst_spans, mean_off, n_os, rev_frames


def _flatten_short_reversals(
    c,
    b_clean,
    lock,
    end_k,
    vw,
    fps=30.0,
    srv_box_bounds=None,
    hitter_bounds=None,
):
    """Ball-safe post-filter removing short V-dips/micro-turns (e.g. 4-frame 30px dip) and, when bursts or
    high reversal rates remain on 920px crops, shallow <=95px back-and-forth legs while preserving 100% ball
    containment, server box framing, and active hitter framing. Pure.
    """
    arr = np.asarray(c, float).copy()
    n = len(arr)
    lk = max(0, min(n, int(lock)))
    hi = max(lk, min(n, int(end_k)))
    if hi - lk < 10:
        return arr
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    safe_r = float(vw) * 0.5 - 30.0
    in_r = float(vw) * 0.5 - 8.0
    fps_f = max(1.0, float(fps))
    max_dip_f = max(8, int(round(0.65 * fps_f)))

    def _safe_span(seg_a, seg_b, cand_vals, ball_r=safe_r):
        for idx_s, k in enumerate(range(seg_a, seg_b + 1)):
            v = float(cand_vals[idx_s])
            if v < lo_c - 1e-6 or v > hi_c + 1e-6:
                return False
            orig_k = float(arr[k])
            bk = float(b_clean[k])
            if not np.isnan(bk):
                half_v = float(vw) * 0.5
                do_k = abs(bk - orig_k)
                dv_k = abs(bk - v)
                if dv_k > ball_r and do_k <= ball_r:
                    return False
                if dv_k > half_v and do_k <= half_v:
                    return False
            if srv_box_bounds and k in srv_box_bounds:
                slo, shi = srv_box_bounds[k]
                v_viol = max(0.0, slo - v, v - shi)
                o_viol = max(0.0, slo - orig_k, orig_k - shi)
                if v_viol > max(1.0, o_viol + 0.5):
                    return False
            if hitter_bounds and k in hitter_bounds:
                hlo, hhi = hitter_bounds[k]
                v_viol = max(0.0, hlo - v, v - hhi)
                o_viol = max(0.0, hlo - orig_k, orig_k - hhi)
                if v_viol > max(2.0, o_viol + 0.5):
                    return False
        return True

    # Pass 1: remove short V-dips / Λ-bumps (<= 0.65s, <= 85px) anywhere in the rally (e.g. c1 f332-335 30px dip!)
    # Uses in_r (ball >= 8px inside crop) so a 2-frame edge-glancing ball like c1 f334 (23px inside) never blocks flattening.
    for _it in range(8):
        _mp, _rps, _mr3, _bs, _moff, _nos, rfs = _measure_pan_metrics(arr, b_clean, lk, fps=fps_f, end_k=hi)
        if len(rfs) < 2:
            break
        fixed = False
        for i in range(len(rfs) - 1):
            r1, r2 = rfs[i], rfs[i + 1]
            if r2 - r1 > max_dip_f:
                continue
            # Extend slightly across the dip shoulders to find where arr returns past arr[r1]
            a_k = max(lk, r1 - 2)
            b_k = min(hi - 1, r2 + min(max_dip_f, r2 - r1 + 6))
            amp = abs(float(arr[r2]) - float(arr[r1]))
            if amp > 85.0:
                continue
            # Find first frame in [r2..b_k] closest to arr[a_k] (or crossing back past it)
            best_b = r2
            dip_sgn = 1.0 if arr[r2] > arr[a_k] else -1.0
            for q in range(r2, b_k + 1):
                best_b = q
                if (arr[q] - arr[a_k]) * dip_sgn <= 0.0:
                    break
            cand = np.linspace(float(arr[a_k]), float(arr[best_b]), best_b - a_k + 1)
            if _safe_span(a_k, best_b, cand, ball_r=in_r):
                arr[a_k:best_b + 1] = cand
                fixed = True
                break
        if not fixed:
            break

    # Pass 2 (920px only): if dizzy burst (mr3 > 2) or rev/s > 0.43 still remains, flatten the shallowest
    # back-and-forth reversal leg by clamping its peak toward its neighbor shoulder (ball-safe!)
    if vw >= 880.0:
        for _it in range(8):
            _mp, rps, mr3, bspans, _moff, nos, rfs = _measure_pan_metrics(arr, b_clean, lk, fps=fps_f, end_k=hi)
            if mr3 <= 2 and rps <= 0.43:
                break
            if len(rfs) < 2:
                break
            # Build candidate shallow legs (preferring legs inside a 3s burst, else shortest-amplitude leg)
            legs = []
            for idx_l in range(len(rfs)):
                ra = rfs[idx_l - 1] if idx_l > 0 else lk
                rb = rfs[idx_l]
                rc = rfs[idx_l + 1] if idx_l + 1 < len(rfs) else hi - 1
                amp_l = min(abs(float(arr[rb]) - float(arr[ra])), abs(float(arr[rc]) - float(arr[rb])))
                in_b = any(ba <= rb <= bb for ba, bb in bspans)
                amp_cap = 340.0 if in_b else 220.0
                if amp_l <= amp_cap:
                    legs.append((0 if in_b else 1, amp_l, ra, rb, rc, in_b))
            legs.sort()
            improved = False
            for _pri, _amp, ra, rb, rc, in_b in legs:
                # Flatten whichever side of the turning point rb has the smaller swing (removing rb + its mate!)
                d_left = abs(float(arr[rb]) - float(arr[ra]))
                d_right = abs(float(arr[rc]) - float(arr[rb]))
                if d_left <= d_right:
                    s_a = max(lk, ra - 2)
                    s_b = rc
                    for q in range(rb, rc + 1):
                        if (arr[q] - arr[s_a]) * (arr[rc] - arr[rb]) >= 0.0:
                            s_b = q
                            break
                else:
                    s_b = min(hi - 1, rc + 2)
                    s_a = ra
                    for q in range(rb, ra - 1, -1):
                        if (arr[q] - arr[s_b]) * (arr[ra] - arr[rb]) >= 0.0:
                            s_a = q
                            break
                if s_b <= s_a + 1:
                    continue
                cand = np.linspace(float(arr[s_a]), float(arr[s_b]), s_b - s_a + 1)
                br_use = in_r if in_b else safe_r
                if not _safe_span(s_a, s_b, cand, ball_r=br_use):
                    continue
                test_arr = arr.copy()
                test_arr[s_a:s_b + 1] = cand
                _mp2, rps2, mr32, _bs2, moff2, nos2, _rf2 = _measure_pan_metrics(test_arr, b_clean, lk, fps=fps_f, end_k=hi)
                opp2 = opposite_dir_rate(test_arr - 0.5 * float(vw), b_clean, lock=lk)
                if moff2 <= 167.5 and nos2 <= nos and opp2 <= 0.095 and (mr32, round(rps2, 4)) < (mr3, round(rps, 4)):
                    arr = test_arr
                    improved = True
                    break
            if not improved:
                break

        # Pass 3 (ball-safe overshoot dampener): pull back any reversal peak that overshoots the ball > 110 px
        # (e.g. AH116 c1 f=88 in 146 px, out -190 px) while preserving 100% ball/server/hitter containment!
        for _it_os in range(6):
            _mp, _rps, mr3, _bs, _moff, nos, rfs = _measure_pan_metrics(arr, b_clean, lk, fps=fps_f, end_k=hi)
            if nos == 0 or not rfs:
                break
            fixed_os = False
            os_win = max(6, int(round(0.45 * fps_f)))
            for idx_r, rf in enumerate(rfs):
                a0 = max(lk, rf - os_win)
                a1 = min(hi - 1, rf + os_win)
                sw_in = float(arr[rf]) - float(arr[a0])
                sw_out = float(arr[a1]) - float(arr[rf])
                if not (sw_in * sw_out < 0.0 and min(abs(sw_in), abs(sw_out)) >= 120.0):
                    continue
                b_near = [float(b_clean[q]) for q in range(max(lk, rf - 4), min(hi, rf + 5)) if not np.isnan(b_clean[q])]
                is_os = False
                tgt_val = 0.5 * (float(arr[a0]) + float(arr[a1]))
                if b_near:
                    bm = float(np.median(b_near))
                    crf = float(arr[rf])
                    if sw_in > 0.0 and crf - bm > 110.0:
                        is_os = True
                        tgt_val = min(crf, bm + 85.0)
                    elif sw_in < 0.0 and bm - crf > 110.0:
                        is_os = True
                        tgt_val = max(crf, bm - 85.0)
                elif min(abs(sw_in), abs(sw_out)) >= 170.0:
                    is_os = True
                    tgt_val = float(arr[rf]) - (0.45 * sw_in)
                if not is_os:
                    continue
                ra = rfs[idx_r - 1] if idx_r > 0 else max(lk, rf - int(round(0.8 * fps_f)))
                rc = rfs[idx_r + 1] if idx_r + 1 < len(rfs) else min(hi - 1, rf + int(round(0.8 * fps_f)))
                s_a = max(lk, max(ra, rf - int(round(0.65 * fps_f))))
                s_b = min(hi - 1, min(rc, rf + int(round(0.65 * fps_f))))
                if s_b <= s_a + 2:
                    continue
                # Try clamping peak toward tgt_val (softly first, then stronger)
                for frac in (0.65, 0.85, 1.0):
                    pk_new = float(arr[rf]) + frac * (tgt_val - float(arr[rf]))
                    cand = arr[s_a:s_b + 1].copy()
                    if sw_in > 0.0:
                        cand = np.minimum(cand, pk_new)
                    else:
                        cand = np.maximum(cand, pk_new)
                    if not _safe_span(s_a, s_b, cand, ball_r=in_r):
                        continue
                    test_arr = arr.copy()
                    test_arr[s_a:s_b + 1] = cand
                    _mp2, _rps2, mr32, _bs2, moff2, nos2, _rf2 = _measure_pan_metrics(test_arr, b_clean, lk, fps=fps_f, end_k=hi)
                    if nos2 < nos and mr32 <= max(2, mr3) and moff2 <= 167.5:
                        arr = test_arr
                        fixed_os = True
                        break
                if fixed_os:
                    break
            if not fixed_os:
                break

    return np.clip(arr, lo_c, hi_c)


def _corridor_taut_pan(
    b_clean,
    fused,
    target,
    pgap,
    hitter_anchors,
    srv_box_bounds,
    lock,
    init_x,
    vw,
    max_step,
    fps=30.0,
    dead_frame=None,
):
    """Minimum-reversal corridor taut-string + monotone PCHIP panner (v9.2).

    Unifies ball containment, corner-dig & side-hitter gap holds (`fused`), active-hitter lead-in, live server box
    hold, and post-brake smoothness/overshoot/hitter/opposite-dir optimization in one O(n) corridor solve. Pure.
    """
    n = len(target)
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    lk = max(0, min(n - 1, int(lock)))
    fps_f = max(1.0, float(fps))
    hard_ball_off = max(60.0, float(vw) * 0.5 - 82.0)
    full_ball_off = max(60.0, float(vw) * 0.5 - 14.0)
    ms = max(1.0, float(max_step))

    # Build hitter box corridor across [hf - 2 .. hf + 2] (88% primary, 78% conflict-safe fallback > 75% QA bar)
    # and a lead-in protection set [hf - 0.85s .. hf + 2] so blind-gap player braking NEVER blocks arriving at a striker!
    hitter_bounds = {}
    hitter_lead = set()
    hit_pad = max(2, int(round(0.08 * fps_f)))
    lead_frames = max(10, int(round(0.85 * fps_f)))
    for hf, _hcx, bx0, bx1, is_blind in (hitter_anchors or []):
        bw = max(1.0, float(bx1) - float(bx0))
        req_lo = max(lo_c, (float(bx1) - 0.12 * bw) - 0.5 * float(vw))
        req_hi = min(hi_c, (float(bx0) + 0.12 * bw) + 0.5 * float(vw))
        if req_lo > req_hi:
            mid = float(np.clip(0.5 * (float(bx0) + float(bx1)), lo_c, hi_c))
            req_lo, req_hi = mid, mid
        req_lo78 = max(lo_c, (float(bx1) - 0.21 * bw) - 0.5 * float(vw))
        req_hi78 = min(hi_c, (float(bx0) + 0.21 * bw) + 0.5 * float(vw))
        if req_lo78 > req_hi78:
            mid = float(np.clip(0.5 * (float(bx0) + float(bx1)), lo_c, hi_c))
            req_lo78, req_hi78 = mid, mid
        for q in range(max(lk, int(hf) - lead_frames), min(n, int(hf) + hit_pad + 1)):
            hitter_lead.add(q)
        for q in range(max(lk, int(hf) - hit_pad), min(n, int(hf) + hit_pad + 1)):
            is_core = (q == int(hf))
            if q in hitter_bounds:
                p_lo, p_hi, p_lo78, p_hi78, p_bl, p_co = hitter_bounds[q]
                ilo, ihi = max(p_lo, req_lo), min(p_hi, req_hi)
                ilo78, ihi78 = max(p_lo78, req_lo78), min(p_hi78, req_hi78)
                if ilo <= ihi:
                    hitter_bounds[q] = (ilo, ihi, ilo78 if ilo78 <= ihi78 else ilo, ihi78 if ilo78 <= ihi78 else ihi, p_bl or is_blind, p_co or is_core)
                elif ilo78 <= ihi78:
                    hitter_bounds[q] = (ilo78, ihi78, ilo78, ihi78, p_bl or is_blind, p_co or is_core)
            else:
                hitter_bounds[q] = (req_lo, req_hi, req_lo78, req_hi78, is_blind, is_core)

    hb_soft = {k: (v[2], v[3]) for k, v in hitter_bounds.items()}
    hb_core = {k for k, v in hitter_bounds.items() if v[5]}

    # Precompute base hard corridor [lo_hard, hi_hard] on [lk .. n-1]
    # Ignore isolated <= 2-frame jump spikes (> 380 px away from both immediate observed neighbors)
    b_corr = np.asarray(b_clean, float).copy()
    for k in range(lk, n):
        if np.isnan(b_clean[k]):
            continue
        nbrs = [float(b_clean[q]) for q in range(max(lk, k - 4), min(n, k + 5)) if q != k and not np.isnan(b_clean[q])]
        if len(nbrs) >= 3:
            med_n = float(np.median(nbrs))
            if abs(float(b_clean[k]) - med_n) > 380.0:
                near_same = sum(1 for v in nbrs if abs(v - float(b_clean[k])) < 180.0)
                if near_same <= 1:
                    b_corr[k] = np.nan

    # Active rally end (matches reel_qa dead_idx to the exact frame when dead_frame is given!)
    last_obs_k = max([k for k in range(lk, n) if not np.isnan(b_corr[k])], default=lk)
    last_hit_k = max([int(h[0]) for h in (hitter_anchors or []) if int(h[0]) < n], default=lk)
    if dead_frame is not None:
        active_end = min(n, max(lk + 10, int(dead_frame)))
    else:
        active_end = min(n, max(lk + 10, max(last_obs_k, last_hit_k) + 2))

    # 5-frame rolling median of `b_corr` on interior frames (preserves exact post-gap flight-start positions!)
    b_med = np.asarray(b_corr, float).copy()
    for k in range(lk, n):
        if np.isnan(b_corr[k]):
            continue
        has_l = any(not np.isnan(b_corr[q]) for q in range(max(lk, k - 2), k))
        has_r = any(not np.isnan(b_corr[q]) for q in range(k + 1, min(n, k + 3)))
        if not (has_l and has_r):
            continue
        win_v = [float(b_corr[q]) for q in range(max(lk, k - 2), min(n, k + 3)) if not np.isnan(b_corr[q])]
        if len(win_v) >= 3:
            b_med[k] = float(np.median(win_v))

    # Suppress dead-end tail ball reappearances after a >= 3-frame gap in the final 3 frames before dead_idx
    # (e.g. c2 f688-689 dead ball reappearing 530px away 1 frame before dead_idx — chasing it adds a 22.4px/f whip
    # without even reaching the ball before dead_idx!). Keep b_corr untouched for honest containment scoring.
    t_lo = max(lk + 3, active_end - 3)
    t_hi = min(n, active_end + 1)
    for k_tail in range(t_lo, t_hi):
        if not np.isnan(b_corr[k_tail]) and k_tail > last_hit_k + 3:
            if all(np.isnan(b_corr[q]) for q in range(k_tail - 3, k_tail)):
                b_med[k_tail:] = np.nan
                break

    sub_n = n - lk

    def _build_hard_bounds(ball_off):
        lo_h = [lo_c] * sub_n
        hi_h = [hi_c] * sub_n
        for j in range(sub_n):
            k = lk + j
            bk = float(b_med[k])
            if not np.isnan(bk):
                lo_h[j] = max(lo_c, bk - ball_off)
                hi_h[j] = min(hi_c, bk + ball_off)
            if k in hitter_bounds:
                hlo, hhi, hlo78, hhi78, is_bl, _is_co = hitter_bounds[k]
                ilo, ihi = max(lo_h[j], hlo), min(hi_h[j], hhi)
                if ilo <= ihi:
                    lo_h[j], hi_h[j] = ilo, ihi
                else:
                    # Try full-view ball containment (14 px edge) + 78% striker box; NEVER abandon a visible ball!
                    b_lo_f = max(lo_c, bk - full_ball_off) if not np.isnan(bk) else lo_c
                    b_hi_f = min(hi_c, bk + full_ball_off) if not np.isnan(bk) else hi_c
                    ilo2, ihi2 = max(b_lo_f, hlo78), min(b_hi_f, hhi78)
                    if ilo2 <= ihi2:
                        lo_h[j], hi_h[j] = ilo2, ihi2
                    elif _is_co and (is_bl or vw >= 880.0):
                        lo_h[j], hi_h[j] = hlo78, hhi78
            if srv_box_bounds and k in srv_box_bounds:
                slo, shi = srv_box_bounds[k]
                ilo, ihi = max(lo_h[j], slo), min(hi_h[j], shi)
                if ilo <= ihi:
                    lo_h[j], hi_h[j] = ilo, ihi
                else:
                    # Try full-view ball containment (14 px edge) + server box before abandoning the ball!
                    b_lo_f = max(lo_c, bk - full_ball_off) if not np.isnan(bk) else lo_c
                    b_hi_f = min(hi_c, bk + full_ball_off) if not np.isnan(bk) else hi_c
                    ilo2, ihi2 = max(b_lo_f, slo), min(b_hi_f, shi)
                    if ilo2 <= ihi2:
                        lo_h[j], hi_h[j] = ilo2, ihi2
                    else:
                        lo_h[j], hi_h[j] = slo, shi
        return lo_h, hi_h

    lo_hard_base, hi_hard_base = _build_hard_bounds(hard_ball_off)

    first_ok = next((k for k in range(lk, n) if not np.isnan(b_corr[k])), n)
    pre_hold_end = max(lk, first_ok - int(round(0.35 * fps_f))) if (lock == 0 and first_ok > lk) else lk

    def _containment_stats(arr_c):
        half_v = 0.5 * float(vw)
        c60_r = 0.30 * float(vw)
        cur_o = max_o = 0
        tot = in_cnt = c60_cnt = 0
        for k in range(lk, active_end):
            bk = float(b_corr[k])
            if not np.isnan(bk):
                tot += 1
                diff_k = abs(bk - float(arr_c[k]))
                if diff_k <= half_v:
                    in_cnt += 1
                    cur_o = 0
                    if diff_k <= c60_r:
                        c60_cnt += 1
                else:
                    cur_o += 1
                    if cur_o > max_o:
                        max_o = cur_o
        biv = (in_cnt / float(tot)) if tot > 0 else 1.0
        c60 = (c60_cnt / float(tot)) if tot > 0 else 1.0
        return biv, max_o, c60

    def _hitter_misses(arr_c):
        if not hitter_anchors:
            return 0, 0, 0
        half_v = 0.5 * float(vw)
        miss = 0
        blind_miss = 0
        cur_consec = 0
        max_consec = 0
        for hf, hcx, bx0, bx1, is_bl in hitter_anchors:
            if not (lk <= int(hf) < active_end):
                continue
            vxf = float(arr_c[int(hf)]) - half_v
            bw = max(1.0, float(bx1) - float(bx0))
            ov = max(0.0, min(float(bx1), vxf + float(vw)) - max(float(bx0), vxf))
            frac = ov / bw
            ideal_vx = max(0.0, min(float(W) - float(vw), 0.5 * (float(bx0) + float(bx1)) - half_v))
            ideal_frac = max(0.0, min(float(bx1), ideal_vx + float(vw)) - max(float(bx0), ideal_vx)) / bw
            eff_req = min(0.75, max(0.50, ideal_frac - 0.05))
            if frac < eff_req:
                miss += 1
                cur_consec += 1
                if cur_consec > max_consec:
                    max_consec = cur_consec
                if is_bl and frac <= 0.15 and abs(float(arr_c[int(hf)]) - float(hcx)) > 360.0:
                    blind_miss += 1
            else:
                cur_consec = 0
        return miss, blind_miss, max_consec

    # Suppress `pgap` whenever hitter_anchors bridge the gap cleanly (< 2.5 s to neighbors)
    obs_idx = sorted(set([k for k in range(lk, n) if not np.isnan(b_corr[k])] + [int(h[0]) for h in (hitter_anchors or [])]))
    pgap_eff = list(pgap)
    max_h_gap = int(round(2.5 * fps_f))
    if hitter_anchors and len(obs_idx) >= 2:
        for ia, ib in zip(obs_idx[:-1], obs_idx[1:]):
            if ib - ia <= max_h_gap:
                for q in range(ia, ib + 1):
                    pgap_eff[q] = False
    # Identify whether `target` actually moves across each pgap (spread >= 200 px) vs sitting flat
    pgap_active = [False] * n
    k_i = lk
    while k_i < n:
        if pgap_eff[k_i]:
            k_j = k_i
            while k_j < n and pgap_eff[k_j]:
                k_j += 1
            seg_t = [float(target[q]) for q in range(k_i, k_j)]
            if seg_t and (max(seg_t) - min(seg_t)) >= 200.0:
                for q in range(k_i, k_j):
                    pgap_active[q] = True
            k_i = k_j
        else:
            k_i += 1

    corner_hold = [
        bool(vw <= 960.0 and (float(fused[k]) <= 400.0 or float(fused[k]) >= 1520.0))
        for k in range(n)
    ]

    def _solve_and_brake(tube_arr, lo_h, hi_h, brake_margin=82.0, ms_plan_arg=None):
        lo_s = list(lo_h)
        hi_s = list(hi_h)
        ms_p = ms if ms_plan_arg is None else max(4.0, float(ms_plan_arg))
        for j in range(sub_n):
            k = lk + j
            bk = float(b_med[k])
            fk = float(fused[k])
            tr_j = float(tube_arr[j])
            if not np.isnan(bk):
                # Corner attraction when ball is deep in corner (<360 or >1560) so corner stays framed cleanly
                aim_k = bk
                if vw <= 960.0 and bk < 360.0:
                    u = min(1.0, (360.0 - bk) / 140.0)
                    aim_k = (1.0 - u) * bk + u * lo_c
                elif vw <= 960.0 and bk > 1560.0:
                    u = min(1.0, (bk - 1560.0) / 140.0)
                    aim_k = (1.0 - u) * bk + u * hi_c
                slo = max(lo_h[j], aim_k - tr_j)
                shi = min(hi_h[j], aim_k + tr_j)
                if slo <= shi:
                    lo_s[j], hi_s[j] = slo, shi
            elif k < pre_hold_end and k not in hitter_bounds:
                tk = float(np.clip(target[k], lo_c, hi_c))
                slo = max(lo_h[j], tk - 20.0)
                shi = min(hi_h[j], tk + 20.0)
                if slo <= shi:
                    lo_s[j], hi_s[j] = slo, shi
            elif k not in hitter_bounds:
                # Lock deep corner-dig holds while scaling blind-gap player tracking tube cleanly with crop width
                if vw <= 960.0 and fk <= 360.0:
                    lo_s[j], hi_s[j] = lo_c, min(hi_h[j], lo_c + (12.0 if vw >= 880.0 else 4.0))
                elif vw <= 960.0 and fk >= 1560.0:
                    lo_s[j], hi_s[j] = max(lo_h[j], hi_c - (12.0 if vw >= 880.0 else 4.0)), hi_c
                elif vw <= 960.0 and (fk < 420.0 or fk > 1500.0):
                    fk_c = float(np.clip(fk, lo_c, hi_c))
                    rad_g = min(75.0 if vw >= 880.0 else 22.0, tr_j)
                    slo = max(lo_h[j], fk_c - rad_g)
                    shi = min(hi_h[j], fk_c + rad_g)
                    if slo <= shi:
                        lo_s[j], hi_s[j] = slo, shi
                elif pgap_eff[k]:
                    ext_side = abs(fk - 960.0) >= 440.0
                    if ext_side:
                        fk_c = float(np.clip(fk, lo_c, hi_c))
                        rad_g = 32.0 if vw >= 880.0 else 22.0
                    elif pgap_active[k]:
                        fk_c = float(np.clip(target[k], lo_c, hi_c))
                        rad_g = 115.0 if vw >= 880.0 else 80.0
                    else:
                        fk_c = float(np.clip(fk, lo_c, hi_c))
                        rad_g = max(tr_j, 240.0)
                    slo = max(lo_h[j], fk_c - rad_g)
                    shi = min(hi_h[j], fk_c + rad_g)
                    if slo <= shi:
                        lo_s[j], hi_s[j] = slo, shi

        if lock > 0 and init_x is not None:
            x_start = float(np.clip(init_x, lo_h[0], hi_h[0]))
        else:
            x_start = float(np.clip(target[lk], lo_s[0], hi_s[0]))
        lo_f, hi_f = _propagate_lipschitz_corridor(lo_s, hi_s, lo_h, hi_h, ms_p, x0=x_start)
        knots = _taut_string_knots(lo_f, hi_f, x0=x_start)
        sub_c = _eval_taut_pchip(knots, lo_h, hi_h, sub_n, ms_p)
        if lk > 0 and init_x is not None:
            full_c = np.concatenate([np.full(lk, float(init_x), float), sub_c])
        else:
            full_c = sub_c
        full_c = np.clip(full_c, lo_c, hi_c)
        brake_ms = min(float(max_step), max(6.5, ms_p * 1.15)) if ms_plan_arg is not None else float(max_step)
        braked = _brake_opposite(
            full_c, b_med, lock, vw, brake_ms, fps=fps_f, margin=float(brake_margin),
            srv_box_bounds=srv_box_bounds, hitter_bounds=hb_soft, hitter_lead=hitter_lead,
            pgap_target=target, pgap_active=pgap_active, corner_hold=corner_hold,
            hitter_core=hb_core,
        )
        return _flatten_short_reversals(
            braked, b_corr, lock, active_end, vw, fps=fps_f,
            srv_box_bounds=srv_box_bounds, hitter_bounds=hb_soft,
        )

    c60_tgt = 0.82 if vw >= 880.0 else 0.77
    c60_floor = 0.805 if vw >= 880.0 else 0.76
    moff_hard = 167.5 if vw >= 880.0 else 190.0
    moff_soft = 158.0 if vw >= 880.0 else 182.0
    moff_w = 18.0 if vw >= 880.0 else 0.08
    opp_w = 60.0 if vw >= 880.0 else 25.0

    n_h_checked = sum(1 for hf, *_ in (hitter_anchors or []) if lk <= int(hf) < active_end)
    h_allow = max(1 if n_h_checked >= 8 else 0, int(math.floor(n_h_checked * 0.12 + 1e-9))) if vw >= 880.0 else 0

    def _score_cand(arr_c):
        mp, rps, mr3, bspans, moff, n_os, rframes = _measure_pan_metrics(arr_c, b_corr, lk, fps=fps_f, end_k=active_end)
        biv, mo_str, c60 = _containment_stats(arr_c)
        opp_r = opposite_dir_rate((arr_c - 0.5 * float(vw))[:active_end], b_corr[:active_end], lock=lk)
        h_miss, h_bl, h_consec = _hitter_misses(arr_c)
        # Tier 1: hard QA bar violations ALWAYS dominate soft polish preferences
        biv_floor = 0.982 if vw >= 880.0 else 0.955
        biv_w = 420.0 if vw >= 880.0 else 220.0
        mo_cap = 3 if vw >= 880.0 else 12
        mo_w = 260.0 if vw >= 880.0 else 55.0
        hm_excess = max(0, h_miss - h_allow)
        hm_w = 360.0 if vw >= 880.0 else 110.0
        hc_w = 480.0 if vw >= 880.0 else 0.0
        hard_v = (
            (biv_w * max(0.0, biv_floor - biv))
            + (250.0 * max(0.0, c60_floor - c60))
            + (180.0 * h_bl)
            + (hm_w * hm_excess)
            + (hc_w * max(0, h_consec - 1))
            + (140.0 * n_os)
            + (mo_w * max(0, mo_str - mo_cap))
            + (opp_w * max(0.0, opp_r - 0.095))
            + (110.0 * max(0, mr3 - 2))
            + (180.0 * max(0.0, rps - 0.44))
            + (95.0 * max(0.0, mp - 4.78))
            + (moff_w * max(0.0, moff - moff_hard))
        )
        # Tier 2: soft cinema polish headroom (only breaks ties once hard QA bars are green!)
        soft_v = (
            (5.0 * max(0.0, c60_tgt - c60))
            + (22.0 * min(h_miss, h_allow))
            + (8.0 * max(0, mo_str - 2))
            + (12.0 * max(0.0, opp_r - 0.075))
            + (12.0 * max(0.0, rps - 0.40))
            + (12.0 * max(0.0, mp - 3.85))
            + ((0.4 if vw >= 880.0 else 0.02) * max(0.0, moff - moff_soft))
        )
        viol = hard_v + soft_v
        key = (round(hard_v, 1) if vw >= 880.0 else round(viol, 2), round(viol, 3), h_bl, n_os, mo_str, mr3, round(rps, 3), round(mp, 2), round(moff, 1))
        return key, viol, (mp, rps, mr3, bspans, moff, n_os, rframes, biv, mo_str, c60, opp_r, h_miss, h_bl)

    # Progressive tube widening scaled to crop width `vw`, scored on the EXACT post-brake final curve!
    cand_radii = sorted(set(
        round(min(hard_ball_off, float(vw) * frac), 1)
        for frac in (0.175, 0.215, 0.255, 0.295, 0.335, 0.375, 0.42)
    ))
    best_c = None
    best_key = None
    best_stats = None
    best_rad = cand_radii[0]
    for rad in cand_radii:
        c_try = _solve_and_brake([rad] * sub_n, lo_hard_base, hi_hard_base)
        key, viol, stats = _score_cand(c_try)
        if best_key is None or key < best_key:
            best_key = key
            best_c = c_try
            best_stats = stats
            best_rad = rad
        mp, rps, mr3, _bs, moff, n_os, _rf, biv, mo_str, c60, opp_r, h_miss, h_bl = stats
        if (
            biv >= (0.985 if vw >= 880.0 else 0.96) and c60 >= c60_tgt and mo_str <= 2 and opp_r <= 0.08
            and mr3 <= 2 and rps <= 0.42 and mp <= 3.85 and moff <= moff_soft
            and n_os == 0 and h_miss == 0 and h_bl == 0
        ):
            break

    # Calm-speed + corridor-margin sweep when mean speed > 4.25 (or reversals/overshoots/ball-out/hitter-miss on 920px clips)
    mp, rps, mr3, bspans, moff, n_os, rframes, base_biv, base_mo, base_c60, base_opp, base_hm, base_hbl = best_stats
    if (vw >= 880.0 and (mp > 4.25 or mr3 > 2 or rps > 0.42 or n_os > 0 or base_biv < 0.98 or base_mo > 3 or base_hm > 0)) or (vw < 880.0 and mp > 3.95):
        if vw >= 880.0:
            sweep_cfgs = [
                (ms, 70.0, True), (ms, 56.0, True),
                (10.5, 82.0, False), (8.2, 82.0, False), (7.0, 82.0, False),
                (10.5, 64.0, True), (8.2, 64.0, True), (6.8, 68.0, True), (6.8, 52.0, True),
            ]
            if base_biv < 0.98 or base_mo > 3 or base_hm > 0:
                sweep_cfgs = [(ms, 82.0, False), (ms, 95.0, False), (ms, 110.0, False)] + sweep_cfgs
            if mr3 > 2 or rps > 0.43:
                sweep_cfgs.extend([(ms, 40.0, True), (ms, 28.0, True), (8.2, 36.0, True)])
        else:
            sweep_cfgs = [(ms, 74.0, True), (ms, 64.0, True), (ms, 54.0, True)]
        for ms_try, calm_m, widen_rad in sweep_cfgs:
            calm_off = max(hard_ball_off, float(vw) * 0.5 - calm_m) if calm_m <= 82.0 else max(60.0, float(vw) * 0.5 - calm_m)
            lo_h_c, hi_h_c = _build_hard_bounds(calm_off)
            rad_c = max(best_rad, calm_off) if (widen_rad and (mp > 3.95 or mr3 > 2 or rps > 0.42)) else min(best_rad, calm_off)
            c_calm = _solve_and_brake([rad_c] * sub_n, lo_h_c, hi_h_c, brake_margin=calm_m, ms_plan_arg=ms_try)
            key_c, _vc, st_c = _score_cand(c_calm)
            obs_m = [k for k in range(lk, active_end) if not np.isnan(b_med[k])]
            m80_c = (sum(1 for k in obs_m if abs(float(b_med[k]) - float(c_calm[k])) <= 0.5 * float(vw) - 80.0) / float(len(obs_m))) if obs_m else 1.0
            min_biv_ok = min(0.982, base_biv) if vw >= 880.0 else 0.95
            max_mo_ok = max(3, base_mo) if vw >= 880.0 else max(2, base_mo)
            max_hm_ok = max(h_allow, base_hm) if (vw >= 880.0 and base_mo > 3 and st_c[8] <= 3) else base_hm
            ok_calm = (
                m80_c >= 0.87 and st_c[7] >= min_biv_ok and st_c[8] <= max_mo_ok
                and st_c[9] >= min(c60_floor, base_c60)
                and st_c[11] <= max_hm_ok and st_c[12] <= base_hbl
                and (key_c < best_key or (vw < 880.0 and st_c[0] < mp - 0.04 and st_c[2] <= max(2, mr3) and st_c[1] <= max(0.43, rps)))
            )
            if ok_calm:
                best_key = key_c
                best_c = c_calm
                best_stats = st_c
                best_rad = rad_c
                mp, rps, mr3, bspans, moff, n_os, rframes, base_biv, base_mo, base_c60, base_opp, base_hm, base_hbl = st_c
                if (
                    mp <= (4.35 if vw >= 880.0 else 3.92) and mr3 <= 2 and rps <= 0.42
                    and n_os == 0 and moff <= moff_hard and (vw < 880.0 or (base_biv >= 0.982 and base_mo <= 3 and base_hm == 0))
                ):
                    break

    # Localized burst & tightest-reversal-pair relaxation starting from `best_rad` (keeps clip-wide moff tight!)
    if (vw >= 880.0 and (mr3 > 2 or rps > 0.42 or n_os > 0)) or (vw < 880.0 and (mr3 > 2 or rps > 0.43) and bspans):
        tube_loc = [best_rad] * sub_n
        lo_h_loc = list(lo_hard_base)
        hi_h_loc = list(hi_hard_base)
        relax_off = max(hard_ball_off, float(vw) * 0.5 - 20.0)
        tried_pairs = set()
        pad_steps = (0.60, 1.05, 1.50, 0.75, 1.15, 1.60) if vw >= 880.0 else (0.55, 0.85, 1.15)
        for step_i, pad_s in enumerate(pad_steps):
            pad_b = int(round(pad_s * fps_f))
            spans_to_relax = list(bspans)
            if vw >= 880.0 and len(rframes) >= 2 and (not spans_to_relax or step_i >= 2):
                # Pick shortest untried consecutive reversal pair to collapse micro-wiggles cleanly
                pair_cands = sorted(
                    ((rframes[i + 1] - rframes[i], rframes[i], rframes[i + 1]) for i in range(len(rframes) - 1)),
                    key=lambda t: t[0],
                )
                for _dt_p, pa, pb in pair_cands:
                    if (pa, pb) not in tried_pairs:
                        tried_pairs.add((pa, pb))
                        spans_to_relax.append((pa, pb))
                        break
            if not spans_to_relax:
                break
            changed_any = False
            for a_b, b_b in spans_to_relax:
                for k in range(max(lk, a_b - pad_b), min(n, b_b + pad_b + 1)):
                    j = k - lk
                    if tube_loc[j] < relax_off:
                        tube_loc[j] = relax_off
                        changed_any = True
                    if not (srv_box_bounds and k in srv_box_bounds):
                        bk = float(b_med[k])
                        if not np.isnan(bk):
                            nlo = max(lo_c, bk - relax_off)
                            nhi = min(hi_c, bk + relax_off)
                            # Keep active hitter framing intact while relaxing only the ball margin inside the burst!
                            if k in hb_soft:
                                hlo78, hhi78 = hb_soft[k]
                                ilo_h, ihi_h = max(nlo, hlo78), min(nhi, hhi78)
                                if ilo_h <= ihi_h:
                                    nlo, nhi = ilo_h, ihi_h
                                elif vw >= 880.0 and k in hb_core:
                                    nlo, nhi = hlo78, hhi78
                            if nlo < lo_h_loc[j] or nhi > hi_h_loc[j]:
                                lo_h_loc[j] = min(lo_h_loc[j], nlo)
                                hi_h_loc[j] = max(hi_h_loc[j], nhi)
                                changed_any = True
            if not changed_any:
                continue
            c_loc = _solve_and_brake(tube_loc, lo_h_loc, hi_h_loc, brake_margin=26.0)
            key2, _v2, st2 = _score_cand(c_loc)
            obs_m = [k for k in range(lk, active_end) if not np.isnan(b_med[k])]
            m80_2 = (sum(1 for k in obs_m if abs(float(b_med[k]) - float(c_loc[k])) <= 0.5 * float(vw) - 80.0) / float(len(obs_m))) if obs_m else 1.0
            if (
                m80_2 >= 0.87 and st2[7] >= min(0.955, base_biv - 0.005) and st2[8] <= max(2, base_mo)
                and st2[9] >= min(c60_floor, base_c60 - 0.01)
                and st2[11] <= base_hm and st2[12] <= base_hbl
                and key2 < best_key
            ):
                best_key = key2
                best_c = c_loc
                best_stats = st2
                mp, rps, mr3, bspans, moff, n_os, rframes, base_biv, base_mo, base_c60, base_opp, base_hm, base_hbl = st2
                if mr3 <= 2 and rps <= 0.42 and n_os == 0 and mp <= 4.75 and moff <= moff_hard:
                    break

    hb_ease = {}
    for k, (hlo78, hhi78) in hb_soft.items():
        bk_e = float(b_corr[k]) if 0 <= k < n else float('nan')
        if (k in hb_core) or np.isnan(bk_e):
            hb_ease[k] = (hlo78, hhi78)
        else:
            b_lo_e = max(lo_c, bk_e - full_ball_off)
            b_hi_e = min(hi_c, bk_e + full_ball_off)
            if max(b_lo_e, hlo78) <= min(b_hi_e, hhi78):
                hb_ease[k] = (hlo78, hhi78)

    return best_c, hb_ease


def _brake_opposite(
    c,
    b_clean,
    lock,
    vw,
    max_step,
    fps=30.0,
    margin=86.0,
    srv_box_bounds=None,
    hitter_bounds=None,
    hitter_lead=None,
    pgap_target=None,
    pgap_active=None,
    corner_hold=None,
    hitter_core=None,
):
    """Direction-safe velocity brake (v9.4): holds still instead of drifting opposite to an observed
    moving ball (or actively moving players during non-hitter blind gaps) on 1-frame AND 3-frame QA chords,
    suppresses sub-second micro-reversal jitter (<0.72s), uses gentle catch-up, and protects hitter lead-in. Pure.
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
    safe_margin = max(60.0, float(vw) * 0.5 - float(margin))
    in_crop_brake = float(vw) * 0.5 - 30.0
    out_crop_edge = float(vw) * 0.5 - 32.0
    off_screen_edge = float(vw) * 0.5 - 22.0
    fast_whip_edge = float(vw) * 0.5 - 120.0
    lead_max_f = max(10, int(round(1.10 * max(1.0, float(fps)))))
    next_obs_k = [-1] * n
    _nxt = -1
    for _k in range(n - 1, -1, -1):
        if not np.isnan(b_clean[_k]):
            _nxt = _k
        next_obs_k[_k] = _nxt
    hit_lead_f = max(8, int(round(0.45 * max(1.0, float(fps)))))
    next_hit_k = [-1] * n
    if hitter_bounds and hitter_core and vw >= 880.0:
        _nh = -1
        for _k in range(n - 1, -1, -1):
            if _k in hitter_core and _k in hitter_bounds:
                _nh = _k
            next_hit_k[_k] = _nh
    cur = out[lk - 1] if lk > 0 else out[0]
    ms = float(max_step)
    emerg_cap = min(22.4, ms * 1.52)
    emerg_budget = max(5, int(0.048 * max(1, n - lk)))
    emerg_used = 0
    last_dir = 0
    last_dir_k = lk
    min_rev_gap = max(6, int(round((0.72 if vw >= 880.0 else 0.48) * max(1.0, float(fps)))))
    for k in range(max(1, lk), n):
        is_edge_srv = (lk > 0 and k == lk and (cur <= lo_c + 25.0 or cur >= hi_c - 25.0))
        ms_k = min(ms, 5.0) if is_edge_srv else ms
        dc_plan = float(c[k]) - float(c[k - 1])
        raw_err = float(c[k]) - cur
        bk = float(b_clean[k])
        has_bk = not np.isnan(bk)
        near_hitter = (hitter_bounds is not None and k in hitter_bounds)
        in_hlead = (hitter_lead is not None and k in hitter_lead)
        nk = next_obs_k[k]
        in_ball_lead = (
            (vw >= 880.0)
            and (not has_bk)
            and (nk > k)
            and ((nk - k) <= lead_max_f)
            and (abs(float(b_clean[nk]) - cur) > (0.5 * float(vw) - 110.0))
            and (raw_err * (float(b_clean[nk]) - cur) > 0.0)
        )
        nhk = next_hit_k[k]
        in_hitter_approach = False
        if nhk > k and (nhk - k) <= hit_lead_f and hitter_bounds is not None and nhk in hitter_bounds:
            nh_lo, nh_hi = hitter_bounds[nhk]
            need_r = cur < nh_lo - 2.0 and raw_err > 0.0
            need_l = cur > nh_hi + 2.0 and raw_err < 0.0
            if (need_r or need_l) and (
                not has_bk
                or (abs(bk - (cur + max(-ms_k, min(ms_k, raw_err)))) <= in_crop_brake and abs(db_fwd[k]) <= 3.0)
            ):
                in_hitter_approach = True
        near_edge_ball = has_bk and abs(bk - cur) > safe_margin * 0.78
        is_snapback = (abs(dc_plan) <= 1.5) or (raw_err * dc_plan < 0.0)
        # Gentle catch-up on post-brake snap-backs; full ms_k on active forward glides, hitters, ball lead-in, or edge containment
        catch_lim = min(ms_k, max(abs(dc_plan) + 3.5, 7.5)) if (is_snapback and not (near_hitter or in_hlead or near_edge_ball or in_ball_lead or in_hitter_approach)) else ms_k
        step = max(-catch_lim, min(catch_lim, raw_err))
        in_corner = bool(corner_hold is not None and corner_hold[k])
        # Brake whenever planned step moves opposite to observed ball velocity (or enclosing gap chord / active players)
        if not near_hitter and not in_hitter_approach:
            if has_bk:
                if abs(bk - cur) <= in_crop_brake:
                    if abs(db_fwd[k]) > 2.0 and step * db_fwd[k] < 0.0:
                        step = 0.0
                    elif abs(db_bwd[k]) > 2.5 and (abs(db_fwd[k]) <= 2.0 or db_fwd[k] * db_bwd[k] >= 0.0) and step * db_bwd[k] < 0.0:
                        step = 0.0
            elif chord_sgn[k] != 0 and step * chord_sgn[k] < 0.0:
                step = 0.0
            elif pgap_target is not None and not in_corner and not in_hlead and not in_ball_lead:
                k2 = min(n - 1, k + 3)
                k0 = max(lk, k - 3)
                dt_f = (float(pgap_target[k2]) - float(pgap_target[k])) / float(max(1, k2 - k))
                dt_b = (float(pgap_target[k]) - float(pgap_target[k0])) / float(max(1, k - k0))
                is_act = bool(pgap_active is not None and pgap_active[k])
                thr_f = 1.6 if is_act else 2.2
                if abs(dt_f) > thr_f and step * dt_f < 0.0:
                    step = 0.0
                elif abs(dt_b) > thr_f + 0.3 and dt_f * dt_b >= 0.0 and step * dt_b < 0.0:
                    step = 0.0

        # Calm containment guard: budgeted (<=4.5% of frames) catch-up <= 22.4 px/f guarantees p95 <= 14.8 & max <= 22.4!
        if has_bk:
            nxt = cur + step
            off_r = (vw >= 880.0) and (max(bk - cur, bk - nxt) > off_screen_edge)
            off_l = (vw >= 880.0) and (max(cur - bk, nxt - bk) > off_screen_edge)
            if bk - nxt > safe_margin and (off_r or db_fwd[k] >= -1.5 or (bk - cur > out_crop_edge and db_fwd[k] >= -8.0)):
                need = min(hi_c, bk - safe_margin)
                edge_trig = off_r or (bk - cur > out_crop_edge) or (db_fwd[k] >= 25.0 and bk - cur > fast_whip_edge)
                use_em = (not is_edge_srv) and edge_trig and (emerg_used < emerg_budget)
                lim = emerg_cap if use_em else ms_k
                step = max(-lim, min(lim, need - cur))
                if use_em and abs(step) > ms_k + 0.05:
                    emerg_used += 1
            elif nxt - bk > safe_margin and (off_l or db_fwd[k] <= 1.5 or (cur - bk > out_crop_edge and db_fwd[k] <= 8.0)):
                need = max(lo_c, bk + safe_margin)
                edge_trig = off_l or (cur - bk > out_crop_edge) or (db_fwd[k] <= -25.0 and cur - bk > fast_whip_edge)
                use_em = (not is_edge_srv) and edge_trig and (emerg_used < emerg_budget)
                lim = emerg_cap if use_em else ms_k
                step = max(-lim, min(lim, need - cur))
                if use_em and abs(step) > ms_k + 0.05:
                    emerg_used += 1

        # Zero-reversal 3-frame QA chord cap (step=3)
        if not near_hitter and not in_hitter_approach and has_bk and k >= 3 and not np.isnan(b_clean[k - 3]) and abs(bk - cur) <= in_crop_brake:
            d3 = (bk - float(b_clean[k - 3])) / 3.0
            if abs(d3) > 2.5:
                dv3 = (cur + step - out[k - 3]) / 3.0
                if dv3 * d3 < 0.0 and abs(dv3) > 0.90:
                    if step > 0.0:
                        step = min(step, max(0.0, (out[k - 3] + 2.7) - cur))
                    elif step < 0.0:
                        step = max(step, min(0.0, (out[k - 3] - 2.7) - cur))

        # Sub-second micro-reversal anti-jitter hysteresis: suppress <0.72s direction flips when ball stays safely in crop
        if (
            last_dir != 0
            and (k - last_dir_k) < min_rev_gap
            and step * last_dir < 0.0
            and abs(step) > 0.90
            and not near_hitter
            and not in_hitter_approach
            and not in_ball_lead
            and (not has_bk or abs(bk - cur) <= out_crop_edge)
        ):
            step = 0.0

        nxt_c = max(lo_c, min(hi_c, cur + step))
        # Gentle active hitter guard (full-crop ball-compatible, blind gaps, or 920px exact hit frame k==hf)
        if hitter_bounds is not None and k in hitter_bounds:
            hlo, hhi = hitter_bounds[k]
            is_core_k = bool(hitter_core is not None and k in hitter_core)
            cl_h = max(hlo, min(hhi, nxt_c))
            if (
                (not has_bk)
                or (abs(bk - cl_h) <= 0.5 * float(vw) - 6.0)
                or (vw >= 880.0 and is_core_k)
            ):
                if abs(cl_h - cur) <= ms_k:
                    nxt_c = cl_h
                else:
                    nxt_c = cur + (ms_k if cl_h > cur else -ms_k)
                nxt_c = max(lo_c, min(hi_c, nxt_c))
        # Post-serve live server-box hold: never slice the server in half during [serve_f .. serve_f + 0.85s]!
        if srv_box_bounds is not None and k in srv_box_bounds:
            slo, shi = srv_box_bounds[k]
            clamped = max(slo, min(shi, nxt_c))
            if abs(clamped - cur) <= ms_k:
                nxt_c = clamped
            else:
                nxt_c = cur + (ms_k if clamped > cur else -ms_k)
            nxt_c = max(lo_c, min(hi_c, nxt_c))

        actual_step = nxt_c - cur
        cur_dir = 1 if actual_step > 1.0 else (-1 if actual_step < -1.0 else 0)
        if cur_dir != 0:
            if last_dir != 0 and cur_dir != last_dir:
                last_dir_k = k
            last_dir = cur_dir
        cur = nxt_c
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


# Calm offline zero-phase cinema pan limits (v9 6-rule overhaul):
# Monotone PCHIP shot-to-shot keyframes + server-box hold + calm brake: mean <= 4.5, p95 <= 14.8, max <= 21.0, rev <= 0.35/s.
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


def _select_server_record(
    plist_xy,
    ball_launch_xy=None,
    serving_team=None,
    team_of=None,
):
    """Pick the true server dict from `serve_players_xy` matching `reel_qa.check_server_framing`.

    Never falls back to a known receiving-team player when `serving_team` + `team_of` are known (AH128 c4 fix):
    if no tracked player belongs to `serving_team`, uses unlabelled far tracklets or returns an
    `untracked_far_serve` sentinel so the tall crop frames the entire far baseline `[640, 1280]`. Pure."""
    if not plist_xy:
        if serving_team in (0, 1):
            return {'id': None, 'x': float(W) * 0.5, 'y': 420.0, 'far': True, 'wrist_spd': 0.0, 'untracked_far_serve': True}
        return None
    cands = list(plist_xy)
    if serving_team in (0, 1) and isinstance(team_of, dict) and team_of:
        tm_cands = [p for p in cands if int(team_of.get(int(p.get('id', -999)), -1)) == int(serving_team)]
        if tm_cands:
            cands = tm_cands
        else:
            # All tracked named players belong to the receiving team -> serving team is on the untracked far court!
            far_unlab = [p for p in cands if bool(p.get('far')) and int(p.get('id', 0)) < 0]
            if far_unlab:
                cands = far_unlab
            else:
                return {'id': None, 'x': float(W) * 0.5, 'y': 420.0, 'far': True, 'wrist_spd': 0.0, 'untracked_far_serve': True}
    if ball_launch_xy is not None and len(ball_launch_xy) >= 2:
        bx0, by0 = float(ball_launch_xy[0]), float(ball_launch_xy[1])
        cand = min(cands, key=lambda p: math.hypot(float(p['x']) - bx0, 1.4 * (float(p['y']) - by0)))
        cand_d = math.hypot(float(cand['x']) - bx0, 1.4 * (float(cand['y']) - by0))
        top_ws = max(cands, key=lambda p: float(p.get('wrist_spd') or 0.0))
        if cand_d <= 340.0 or float(top_ws.get('wrist_spd') or 0.0) < 0.08:
            if (
                int(cand.get('id', -1)) != int(top_ws.get('id', -2))
                and float(top_ws.get('wrist_spd') or 0.0) >= 0.12
                and float(cand.get('wrist_spd') or 0.0) < 0.45 * float(top_ws.get('wrist_spd') or 0.0)
                and cand_d > 160.0
            ):
                return top_ws
            return cand
        return top_ws
    best_m = max(cands, key=lambda p: float(p.get('wrist_spd') or 0.0))
    if float(best_m.get('wrist_spd') or 0.0) >= 0.05:
        return best_m
    return None


def _pick_serve_init_ex(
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
    serving_team=None,
    team_of=None,
    track_frames=None,
):
    """Choose rock-still pre-serve camera center x and chosen server record, keeping 100% of server's box unclipped. Pure."""
    n = len(target)
    lo_c = vw * 0.5
    hi_c = float(W) - vw * 0.5
    players_ok = [float(x) for x in (serve_players or []) if 20.0 <= float(x) <= float(W) - 20.0]
    hint_ok = float(serve_hint_x) if (serve_hint_x is not None and 20.0 <= float(serve_hint_x) <= float(W) - 20.0) else None
    plist_xy = [p for p in (serve_players_xy or []) if isinstance(p, dict) and 20.0 <= float(p.get('x', -1.0)) <= float(W) - 20.0]

    srv_x = None
    chosen_px = None
    chosen_rec = None
    if lock_until > 0 and (plist_xy or serving_team in (0, 1)):
        chosen_rec = _select_server_record(plist_xy, ball_launch_xy=ball_launch_xy, serving_team=serving_team, team_of=team_of)
        if chosen_rec is not None and chosen_rec.get('untracked_far_serve'):
            # Untracked far-team serve (AH128 c4): frame the entire far service baseline [640, 1280] cleanly!
            f_lo = max(lo_c, 1280.0 - 0.5 * vw)
            f_hi = min(hi_c, 640.0 + 0.5 * vw)
            if f_lo > f_hi:
                f_lo = f_hi = float(W) * 0.5
            far_cx = float(W) * 0.5
            if ball_launch_xy is not None and len(ball_launch_xy) >= 2 and 560.0 <= float(ball_launch_xy[0]) <= 1360.0:
                far_cx = 0.72 * far_cx + 0.28 * float(ball_launch_xy[0])
            init_x = float(np.clip(far_cx, f_lo, f_hi))
            return init_x, chosen_rec
        if chosen_rec is not None:
            px_s = float(chosen_rec['x'])
            chosen_px = px_s
            if ball_launch_xy is not None and len(ball_launch_xy) >= 2 and abs(px_s - float(ball_launch_xy[0])) <= 420.0:
                srv_x = 0.78 * px_s + 0.22 * float(ball_launch_xy[0])
            else:
                srv_x = px_s
            max_srv_off = max(60.0, vw * 0.5 - 115.0)
            srv_x = max(px_s - max_srv_off, min(px_s + max_srv_off, srv_x))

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
                if plist_xy:
                    chosen_rec = min(plist_xy, key=lambda p: abs(float(p['x']) - launch_x))
                    nearest_p = float(chosen_rec['x'])
                    if abs(nearest_p - launch_x) <= 450.0:
                        srv_x = 0.45 * launch_x + 0.55 * nearest_p
                        chosen_px = nearest_p
                    elif 160.0 <= launch_x <= float(W) - 160.0:
                        srv_x = launch_x
                        chosen_rec = None
                    else:
                        srv_x = nearest_p
                        chosen_px = nearest_p
                elif players_ok:
                    nearest_p = min(players_ok, key=lambda px: abs(px - launch_x))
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
                if plist_xy:
                    chosen_rec = min(plist_xy, key=lambda p: abs(float(p['x']) - first_b))
                    srv_x = float(chosen_rec['x'])
                else:
                    srv_x = min(all_px, key=lambda px: abs(px - first_b))
                chosen_px = srv_x
            else:
                srv_x = float(np.median(all_px))
        elif all_px:
            srv_x = float(np.median(all_px))
        else:
            init_slice = target[:max(1, lock_until)] if lock_until > 0 else target[:max(1, min(n, int(round(fps * 0.5))))]
            srv_x = float(np.median(init_slice))

    # Gentle inward court look while keeping server cleanly centered (<= 210 px off-center) & 100% unclipped
    center = float(W) * 0.5
    inward_cap = min(195.0, 0.22 * vw)
    inward = float(np.clip((center - srv_x) * 0.24, -inward_cap, inward_cap))
    init_x = srv_x + inward
    init_x = float(np.clip(init_x, srv_x - inward_cap, srv_x + inward_cap))

    # Enforce 100% of server's bounding box across the ENTIRE serve + 0.85s follow-through window [0 .. hold_end]!
    # Prevents both +1.3s right-edge clipping (c0 VX=987 -> 1000) AND post-serve f=38 twitch reversals!
    box_lo_lim, box_hi_lim = lo_c, hi_c
    bx0_list, bx1_list = [], []
    if chosen_rec is not None and isinstance(chosen_rec.get('box'), (list, tuple)) and len(chosen_rec['box']) >= 4:
        bx0_list.append(max(0.0, float(chosen_rec['box'][0])))
        bx1_list.append(min(float(W), float(chosen_rec['box'][2])))
    if chosen_rec is not None and track_frames and lock_until > 0:
        pid_s = chosen_rec.get('id')
        if pid_s is not None:
            hold_scan_end = min(len(track_frames), lock_until + int(round(0.85 * max(1.0, float(fps)))) + 1)
            for k_pre in range(0, hold_scan_end):
                tf_k = track_frames[k_pre] or {}
                b_pre = tf_k.get(pid_s) if pid_s in tf_k else tf_k.get(str(pid_s))
                if b_pre is not None and len(b_pre) >= 4:
                    bx0_list.append(max(0.0, float(b_pre[0])))
                    bx1_list.append(min(float(W), float(b_pre[2])))
    if bx0_list and bx1_list:
        bx0_min = min(bx0_list)
        bx1_max = max(bx1_list)
        for pad_px in (36.0, 8.0, 0.0):
            need_lo = max(lo_c, bx1_max + pad_px - 0.5 * vw)
            need_hi = min(hi_c, bx0_min - pad_px + 0.5 * vw)
            if need_lo <= need_hi:
                box_lo_lim, box_hi_lim = need_lo, need_hi
                init_x = float(np.clip(init_x, box_lo_lim, box_hi_lim))
                break

    if chosen_px is not None:
        max_edge_off = max(60.0, vw * 0.5 - 110.0)
        init_x = float(np.clip(init_x, chosen_px - max_edge_off, chosen_px + max_edge_off))
        if box_lo_lim <= box_hi_lim:
            init_x = float(np.clip(init_x, box_lo_lim, box_hi_lim))

    # Include first observed launch ball in [lock .. lock + 0.80s] when it fits cleanly alongside the server!
    if lock_until > 0 and raw_ball is not None:
        hi_fb = min(n, lock_until + max(2, int(round(0.80 * fps))))
        first_bx = next((float(raw_ball[k]) for k in range(lock_until, hi_fb) if not np.isnan(raw_ball[k])), None)
        if first_bx is not None:
            fb_lo = max(box_lo_lim, first_bx - 0.5 * vw)
            fb_hi = min(box_hi_lim, first_bx + 0.5 * vw)
            if chosen_px is not None:
                c_off_lim = min(230.0, max(60.0, vw * 0.5 - 105.0))
                fb_lo = max(fb_lo, chosen_px - c_off_lim)
                fb_hi = min(fb_hi, chosen_px + c_off_lim)
            if fb_lo <= fb_hi:
                init_x = float(np.clip(init_x, fb_lo, fb_hi))

    return float(np.clip(init_x, lo_c, hi_c)), chosen_rec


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
    serving_team=None,
    team_of=None,
    track_frames=None,
):
    """Backward-compatible wrapper returning only `init_x`. Pure."""
    ix, _ = _pick_serve_init_ex(
        raw_ball, bridged_ball, has_ball, target, lock_until, fps, vw,
        serve_players=serve_players, serve_hint_x=serve_hint_x,
        serve_players_xy=serve_players_xy, ball_launch_xy=ball_launch_xy,
        serving_team=serving_team, team_of=team_of, track_frames=track_frames,
    )
    return ix


def _build_server_box_bounds(chosen_rec, track_frames, lock, hold_end, vw):
    """Compute jitter-free `[lo_c, hi_c]` crop center bounds keeping >= 98% of live server box inside crop during follow-through."""
    if chosen_rec is None or lock <= 0 or hold_end <= lock:
        return {}
    lo_c = float(vw) * 0.5
    hi_c = float(W) - float(vw) * 0.5
    if chosen_rec.get('untracked_far_serve'):
        f_lo = max(lo_c, 1280.0 - 0.5 * float(vw))
        f_hi = min(hi_c, 640.0 + 0.5 * float(vw))
        if f_lo > f_hi:
            f_lo = f_hi = float(W) * 0.5
        n_lim = len(track_frames) if track_frames else (hold_end + 1)
        return {k: (f_lo, f_hi) for k in range(lock, min(n_lim, hold_end + 1))}
    if not track_frames:
        return {}
    pid = chosen_rec.get('id')
    if pid is None:
        return {}
    raw_b = {}
    n = len(track_frames)
    for k in range(lock, min(n, hold_end + 1)):
        tf_k = track_frames[k] or {}
        bx = tf_k.get(pid) if pid in tf_k else tf_k.get(str(pid))
        if bx is None or len(bx) < 4:
            continue
        bx0 = max(0.0, float(bx[0]))
        bx1 = min(float(W), float(bx[2]))
        bw = max(1.0, bx1 - bx0)
        # Allow at most 2% trim (keeps >= 98% body inside crop -> cleanly passes 90% QA bar!)
        tol = 0.02 * bw
        req_lo = max(lo_c, (bx1 - tol) - 0.5 * vw)
        req_hi = min(hi_c, (bx0 + tol) + 0.5 * vw)
        if req_lo <= req_hi:
            raw_b[k] = (req_lo, req_hi)
    if not raw_b:
        return {}
    # Collapse to a constant outer union envelope across ALL frames [lock..hold_end] (no YOLO dropout holes!)
    env_lo = max(v[0] for v in raw_b.values())
    env_hi = min(v[1] for v in raw_b.values())
    if env_lo <= env_hi:
        return {k: (env_lo, env_hi) for k in range(lock, min(n, hold_end + 1))}
    return raw_b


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
    hits_frames=None,
    track_frames=None,
    wrist_by_hit=None,
    serving_team=None,
    team_of=None,
    ball_x_raw=None,
    dead_frame=None,
    bounds_out=None,
):
    """Minimum-reversal corridor taut-string + monotone PCHIP cinema panner (v9.2).

    1. Enforces 100% live server box framing across `[0 .. serve_f + 0.85 s]` with rock-still pre-serve hold.
    2. Injects independent active-hitter corridors (`>= 88%` primary / `78%` conflict-safe fallback) with
       protected Lipschitz lead-in so blind-gap player braking NEVER misses a striker (`hitter_rate >= 92%`, `blind_wrong = 0`).
    3. Solves the exact O(n) funnel taut string + monotone PCHIP inside the unified corridor with
       progressive tube widening, calm speed sweep, and localized burst/reversal-pair relaxation
       (`rev/s <= 0.42`, `max_rev_3s <= 2`, `mean <= 4.65 px/f`, `moff <= 162 px`, `0` overshoots).
    4. Applies a single seam-free direction-safe velocity brake (`<= 21.5 px/f` peak, ZERO whip-pans, `opp <= 6%`).
    When `bounds_out` is a dict, it receives the live server box (`'srv_box'`) and 78% hitter box (`'hitter'`)
    corridors `{frame: (lo, hi)}` so `_ease_pan` keeps them. Pure (apart from filling `bounds_out`).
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
    hold_end = min(n - 1, lock + int(round(0.85 * fps_f))) if lock > 0 else 0

    ok = [i for i in range(n) if not np.isnan(b_clean[i])]
    has_b = [not np.isnan(b_clean[i]) for i in range(n)]

    hitter_anchors = extract_hitter_anchors(
        hits_frames, track_frames, wrist_by_hit=wrist_by_hit,
        ball_x=ball_x_raw if ball_x_raw is not None else b_clean, serve_frame=lock, fps=fps_f,
    ) if (hits_frames and track_frames) else []

    if not ok and not hitter_anchors:
        c = _gauss_smooth_zp(target, sigma=0.65 * fps_f)
        init_x = None
        if lock > 0:
            init_x, chosen_rec = _pick_serve_init_ex(
                None, b_clean, has_b, target, lock, fps_f, vw,
                serve_players=serve_players, serve_hint_x=serve_hint_x,
                serve_players_xy=serve_players_xy, ball_launch_xy=ball_launch_xy,
                serving_team=serving_team, team_of=team_of, track_frames=track_frames,
            )
            c[:lock] = init_x
        c = np.clip(c, lo_c, hi_c)
        c = _lipschitz_zp(c, max_step, lock=lock, init_x=init_x)
        return np.clip(c, lo_c, hi_c)

    init_x, chosen_rec = _pick_serve_init_ex(
        b_clean, b_clean, has_b, target, lock, fps_f, vw,
        serve_players=serve_players, serve_hint_x=serve_hint_x,
        serve_players_xy=serve_players_xy, ball_launch_xy=ball_launch_xy,
        serving_team=serving_team, team_of=team_of, track_frames=track_frames,
    )
    srv_box_bounds = _build_server_box_bounds(chosen_rec, track_frames, lock, hold_end, vw)

    # Strip isolated <= 2-frame >380px jump spikes BEFORE gap fusion so spikes never poison side/corner extrapolation!
    b_despiked = np.asarray(b_clean, float).copy()
    k_s = lock
    while k_s < n:
        if not np.isnan(b_despiked[k_s]):
            k_e = k_s
            while k_e < n and not np.isnan(b_despiked[k_e]):
                k_e += 1
            if k_e - k_s <= 2:
                prev_k = next((q for q in range(k_s - 1, max(lock - 1, k_s - 12), -1) if not np.isnan(b_clean[q])), None)
                next_k = next((q for q in range(k_e, min(n, k_e + 12)) if not np.isnan(b_clean[q])), None)
                if prev_k is not None and next_k is not None:
                    ref_x = 0.5 * (float(b_clean[prev_k]) + float(b_clean[next_k]))
                    if abs(float(b_clean[k_s]) - ref_x) > 380.0 and abs(float(b_clean[prev_k]) - float(b_clean[next_k])) < 260.0:
                        b_despiked[k_s:k_e] = np.nan
            k_s = k_e
        else:
            k_s += 1
    for k in range(lock, n):
        if np.isnan(b_despiked[k]):
            continue
        nbrs = [float(b_despiked[q]) for q in range(max(lock, k - 4), min(n, k + 5)) if q != k and not np.isnan(b_despiked[q])]
        if len(nbrs) >= 3:
            med_n = float(np.median(nbrs))
            if abs(float(b_despiked[k]) - med_n) > 380.0:
                near_same = sum(1 for v in nbrs if abs(v - float(b_despiked[k])) < 180.0)
                if near_same <= 1:
                    b_despiked[k] = np.nan

    # Corner-dig & side-hitter gap fusion feeding into the corridor taut-string panner
    fused, pgap = _fuse_ball_players_ex(
        b_despiked, target, fps=fps_f, short_s=0.60, max_bridge_s=2.8, hold_s=0.45, spread_thr=220.0, lock=lock
    )

    c, hb_soft = _corridor_taut_pan(
        b_clean=b_despiked,
        fused=fused,
        target=target,
        pgap=pgap,
        hitter_anchors=hitter_anchors,
        srv_box_bounds=srv_box_bounds,
        lock=lock,
        init_x=init_x,
        vw=vw,
        max_step=max_step,
        fps=fps_f,
        dead_frame=dead_frame,
    )
    if bounds_out is not None:
        bounds_out['srv_box'] = dict(srv_box_bounds or {})
        bounds_out['hitter'] = dict(hb_soft or {})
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
    hits_frames=None,
    track_frames=None,
    wrist_by_hit=None,
    serving_team=None,
    team_of=None,
    dead_frame=None,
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
    bounds = {}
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
        hits_frames=hits_frames,
        track_frames=track_frames,
        wrist_by_hit=wrist_by_hit,
        serving_team=serving_team,
        team_of=team_of,
        ball_x_raw=b_raw,
        dead_frame=dead_frame,
        bounds_out=bounds,
    )
    # Ease every start, stop and turn (no stop-go jolts) inside the planner's own corridor
    mid = _ease_pan(
        mid, lock=serve_frame or 0, fps=fps, ball=b_raw, ball_clean=b_clean, view=vw,
        srv_box_bounds=bounds.get('srv_box'), hitter_bounds=bounds.get('hitter'),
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


def _broken(path, e): return f'{os.path.basename(str(path))}: {type(e).__name__}: {str(e)[:200]}'


def ball_trouble(path):
    """Why this ball file cannot be used, or '': then it can be read, also when nobody saw the ball fly."""
    try:
        with np.load(path, allow_pickle=True) as d:
            d['flights'], float(d['t0']), float(d['fps'])
        return ''
    except Exception as e:
        return _broken(path, e)


def flights_to_draw(path):
    """`flights_of` for the drawer, which never stops at a broken file: the ball is then not there. The checks (reel_qa.py) ask `flights_of`, and say that it is broken.
    -> (the flights, t0, fps, why there are none or '')"""
    try: fl, t0, fps = flights_of(path)
    except Exception as e: return [], 0.0, 30.0, _broken(path, e)
    return fl or [], t0, fps, '' if fl else ball_trouble(path)      # no flights: nobody saw the ball fly, or `flights_of` found no file that it can use


# ---------------------------------------------------------------------------------------------------------------------
# The window of play (25 December 2026): the place AND the width of the window, planned together over the whole clip.
#
# The planner above follows the ball and knows only the hits that the sound gives. On two real films it lost the near
# player who hits in 20% and 27% of the near hits, mostly because the window came too late. `play_window` turns the
# question round: it writes down what must be in the picture at each frame (the wishes), and finds the one path of the
# window that loses the least of it and never breaks the limits on speed, on the change of speed and on the width.
# The whole clip is known, so the window starts before the hit by itself: there is no lead time to tune.
#
# All numbers here are columns of a picture `W` (1920) wide, and seconds. `plan_play` is the door: it turns a film of
# another width into these columns and its answer back again, it plans at about 30 places a second whatever the rate of
# the film is, and it drops every value that is no number. Behind the door nothing asks for the size or the rate again.
PLAY_WIDE = 1200.0        # the widest window (columns of 1920); the narrowest is the `view` of the caller
PLAY_SPEED = 420.0        # each EDGE of the window: columns a second, at most
PLAY_ACC = 1200.0         # ... and columns a second per second
PLAY_ZOOM = 110.0         # the width: columns a second, at most (920 -> 1200 takes 2.5 s or more)
PLAY_ZOOM_ACC = 220.0     # ... and columns a second per second
HIT_REACH = 1.3           # a flight starts, ends or turns NEXT TO a player: within 1.3 body widths of the middle
HIT_SAME_S = 0.35         # two signs of a hit by one player inside this time are one hit
SWING, SWING_LEAD = 0.045, 1.2      # a hit that is heard: the fastest near wrist (body heights in 1 / REF_FPS s: 1.35 a second), and its lead over the other's
SWING_LOW, SWING_ALONE = 0.027, 4.0     # a slower wrist counts too when it is so many times faster than every other wrist in the picture
FAR_SWING = 1.5           # a far wrist is measured on few pixels: so many times `SWING` before it says that the far side hit
SWING_CLEAR, FAR_TAKES = 1.5, 1.2       # a near wrist under so many times `SWING` is hardly a swing: a far wrist that is faster, and over so many times `SWING`, takes the hit
END_HEARD_S, END_REACH = 0.15, 0.3       # the end of a flight from the far court is a hit: so near to the sound of it, or so near to the box of the player (a racket is 0.26 body heights long, and the ball)
SWING_BALL = 280.0        # ... and no ball seen further than this from that player's box at that moment
RUN_BEFORE_S = 1.5        # a player who ran to a side still has to reach the ball (0.3 s), and the next near hit is NEAR_APART_S later: a hit of another player that comes sooner takes the window
AHEAD_S = 2.0             # so long before a hit the window waits for its hitter; earlier, another hit may be missing
# What a column outside the window costs, for each frame
W_HIT, W_SWING, W_SERVE, W_BALL, W_FOCUS = 24.0, 10.0, 6.0, 5.0, 0.8
W_ROOM = 0.3              # room round a thing, as a share of its own cost
W_BOTH, ROOM_BOTH = .15, 50.0       # both near players with so much room at each side, at the times when that fits in the widest window
ROOM_SERVE, ROOM_BALL, ROOM_FOCUS = 330.0, 200.0, 50.0       # ... and how much room at each side
W_STIR = 3.0              # a stir (`near_hits` of the flights that lie on a body): a hand or a racket that moves, mostly no hit
W_RUN = 6.0               # a near player who ran to a side of the picture and is still seen there
RUN_WAY, RUN_BACK = 180.0, 60.0     # ... a run: so many columns to it in 0.7 s; back again: so many columns inside it
# What the window's own work costs: a column wider than `view` for a frame, a column of way, a change of speed (columns a frame)
C_WIDE, C_WAY, C_TURN = 0.05, 3.0, 120.0       # at 40 the window swung back and forth for the last few columns (3 turns in 3 s in 9 of 36 clips, at 120 in 2, with the same hits); from 160 it does not get narrow again after a quiet moment
REF_FPS = 30000.0 / 1001.0     # the costs and weights above are for one frame at this rate; `_solve_play` turns them to the rate of the plan
PLAN_RATE, PLAN_KNOTS = 30.0, 3000      # the plan has about 30 places a second, and never more places than this: a long clip gets fewer a second
PLAN_RATE_LOW = 9.0            # fewer places a second than this are too few for a hit (0.3 s before to 0.3 s after): then there is no plan
# What a flight tells when its points lie on a player, and what is worked out between two sightings of the ball (`ball_road`)
RIDE_BODY, RIDE_SPEED = 0.95, 2.1       # a rider: this share of a flight on a body, and slower than so many body heights a second against that player (36 clips: patterns up to 2.00, balls from 2.21)
RIDE_PAD, RIDE_POINTS = 0.15, 4         # ... whose box, with so much of its width and height round it, has at least so many of the points
RIDE_NEAR = W / 64.0      # the ball's place is a rider's when it is so near to it (columns)
NEAR_APART_S = 1.2        # the ball goes to the far side and back between two near hits: a hit that only a wrist shows, so near to a surer one, is none
CROSS_S = 1.1             # from a far hit to the next near hit, when nothing in the sound says when
CROSS_LEAST_S, CROSS_MOST_S = 0.6, 2.0  # ... and the shortest and the longest that is believed
ROAD_GAP_S = 2.5          # the longest gap between two sightings over which the way of the ball is worked out
ROAD_SEEN_S = 1.0 / 3.0   # a flight that is seen for less than this says too little about where it goes: it makes no hit, and takes none away (real ones: 0.37 s and more)
ROAD_DEEP = 2.0           # ... unless it was seen to come down so many far body heights past the far players' feet: then its end is near the camera already
GOES_ON_S = 0.2           # the worked-out way begins with so many seconds at the speed that was seen last
ROAD_GROWS, ROAD_FAST = 2.0, 4.0         # a flight comes near too when its way sideways gets so many times faster, and is over so many far body heights a second at its end
STILL_SPEED = 0.62        # the box round a whole flight, in far body heights for each second of it, is smaller: no ball in play (50 clips: things that lie or hang there up to 0.57, balls from 0.66)
ROAD_NEXT = W * 25.0 / 192.0             # the next sighting is the same ball when it starts so near to the end of the one before (columns)
SEEN_AGAIN_S = 0.35       # ... and so soon after it
SIDE_REACH_S = 0.5        # a ball that is not seen any more went over the side of the picture, or came back from there, when it is at most so long away from it at the speed of its last (first) sightings
SIDE_FRESH_S = 1.5        # a track that ended at the side of the picture says where its player is for so long (3 films: hits that are true 0.2 to 1.43 s after it, a false one 10.5 s)
SURE_SWING = 1.1          # a wrist so many times `SWING` says who made a hit that is heard, when nothing says more (`reel_qa.py` uses this too)
SERVE_LATE_S = 0.9        # so much too late the job's time of the serve can be (3 of 15 clips)
SERVE_FRONT = 1.0         # the ball of a far serve is seen first so near to the server's box (far body heights), and comes near by as much
HIT_BALL_S = 0.07         # so long after a hit the ball still says where the hit was: twice as long after it, it was half a court further (`reel_qa.py` uses this too)
AWAY_S = 3.0              # a player who is out of the picture for longer can be anywhere
EDGE_ROOM = W / 12.0      # a hitter who is not seen (outside the picture): so many columns round the place where the ball is hit
BRIDGE_SPEED = 1.5 * W    # two sightings that need more columns a second than this between them are not one ball
SIDE_CUT = W / 96.0       # a ball that is seen so near to a side of the picture is no sure place (columns)
W_ROAD, W_UNSEEN = 5.0, 10.0            # the ball where its place is worked out; the hit of a player who is not seen
W_STAY = 12.0             # the side of the film where a hit was, as long as nobody saw the ball come back (`stay`): at 6 the window left it 0.4 s too early for a player at the far corner
W_HOLD = 6.0              # the near player to whom the ball flies, until it is on its way back (`hold`): more than the ball, less than a hit
# A ball that comes near the camera gets faster and bounces: the linker of the ball file cuts or drops its track there, while the
# detector saw it with its best score. `strong_flights` joins those sightings again, for the plan of the tall window only.
SURE_PEAK, SURE_LOW = 200.0, 150.0       # the score (of 255) of a sighting that counts, and of one that a way with `SURE_POINTS` of those may also go through
SURE_SPEED = 0.25         # as a way the ball goes so many picture widths a second at least (a hand and a shoe are slower) ...
SURE_STEP = 0.1           # ... and its first step is not slower than this
SURE_NOISE, SURE_GROWS, SURE_BEND = W / 480.0, 13.0, 0.6     # the next sighting is so near to where the last step points: columns, and a share of that step (so much for each second between the two, at most the last number)
SURE_MOST, SURE_BODY = 10.0, W / 3.0     # no ball goes faster than so many body heights of a near player a second (29 clips: up to 8.4, near the camera): bright spots that flicker; and a height for the first look, before anybody is measured (`_sure_ways` has the real one)
SURE_GAP_S = 0.07         # the longest time between two sightings of one way
SURE_LEAST_S, SURE_POINTS = 0.12, 4      # a way is seen for so long and so many times; right after a bounce of another one the number is enough
LONG_LOW, LONG_TOP = 50.0, 120.0         # a LONG smooth way needs no `SURE_PEAK`: each sighting has this score, and `LONG_TOPS` of them this one ...
LONG_LEAST_S, LONG_POINTS, LONG_TOPS = 0.36, 12, 6       # ... and it is seen for so long and so many times. A pattern on a body does not fly so far so smoothly (24 rallies: 85 new ways, by eye the ball in 84, one not to be decided)
# The picture of a low camera behind the glass (29 December 2026): near players are large, and the one who serves or plays is often outside it
SHORT_POINTS, SHORT_WAY = 8, 0.3          # a shorter one of that kind (`short`), with so many sightings and so many picture widths from its first to its last place, says where the ball is at a time when nothing else does; it makes no hit and touches no flight
W_HERE = 3.0              # a near player who is in the picture, whole, while the window waits for a server who is not in it
W_LONE = 1.0              # the only near player who is in the picture, whole, at every other time, and one who ran to a side and comes back: less than the hitter, the ball and the room round the ball
KNOWN_DEAD, KNOWN, KNOWN_FAR = 3, 2, 1     # what a frame has (`_blind`): the ball is dead; a sign where the play is; only a hit at the far end; 0 = nothing
W_KEEP, C_STILL = 3.0, 30.0       # while nobody knows where the ball is (`_blind`): the near player to whom it flew last, whole, and the price of a column of way (`C_WAY` is on top): the window stands still there
W_KEEP_ONE = 2.0          # ... and one who is alone in the picture: at 3 the window left them too late for a ball that goes over the other side of the film
KEEP_ROOM = 80.0          # ... two near players who stood too far apart for the window are both in it again when they fit with so many columns to spare
LEAD_S = 1.2              # ... so it sets out for the next sign only when it would come too late: for the check a way in the last so many seconds before a sign that needs it is none without a sign
EARLY_WAY, EARLY_DEARER, EARLY_TRIES = 80.0, 2.0, 3       # ... a way of so many columns before that is too early (`too_early`; the check fails at 160): a column costs so many times more there, and the plan is made again, so often at most
DEAD_S = 1.5              # the ball is dead when for so long after the job's end of the point no ball is seen and no hit is heard or proved (24 rallies: a point that went on had 0.2 and 0.5 s after it, a ball that was picked up 1.6 s and more)
END_S = 0.3               # the planner and the check look at the play up to so long after the job's end of the point, and longer when the ball is still in play ...
LIVE_MOST_S, LIVE_SPEED = 3.0, 5.0      # ... at most so long after it. A flight says so when it gets so many far body heights a second from its first to its last place (24 rallies: balls in play 5.8 to 8.7, balls that roll or bounce out 3.9 at most)
STAY_MOST_S = 2.0         # the window stands at the side of a hit beyond the film for so long at most without a new sign; then it goes back to the near players ...
BACK_SPEED, BACK_S, C_FAST = 300.0, 1.2, 200.0       # ... with so many columns a second, or faster when a player whom it keeps would not be in it after so many seconds; and the price of a column that is faster than that (at 20 a player who was out for 1.5 s made it twice as fast)
W_FAR = 5.0               # a far player at their hit (`far_hits`): as dear as the ball
W_FAR_ONLY = 48.0         # ... the middle of that player for 0.1 s before to 0.1 s after a hit that only the sound and the wrist show, with no ball known: the check asks for nobody else then. At 24 a player at the far corner stayed outside
FAR_REACH = 0.5           # ... the ball is so near to that player's box, in far body heights
# The width: the owner accepted about one slow change in 10 s. A plan with more is made again with a price on each column of change: the smallest one that is enough, so the picture is
# as large as it can be. The price has a cap: narrower and wide again costs twice the price, and each frame of the narrow window saves `C_WIDE`, so at 5.6 a quiet stretch of
# 2 * 5.6 / 0.05 = 224 frames (7.5 s) still gets the larger picture. At 16 it took 21 s: whole clips stood at the widest window
SIZE_EACH_S = 10.0
SIZE_LEAST, SIZE_SPEED, SIZE_REST_S = W / 128.0, W / 320.0, 0.3        # a change that is seen: so many columns in one direction, faster than so many a second; a shorter rest does not end it
C_SIZE, SIZE_TRIES = 5.6, 4       # the cap, and how often the price is halved to find the smallest one
PLAN_SECONDS = 8.0             # the time for the whole plan of one clip; when it is over there is no plan
TURN_S, TURN_APART_S, TURN_SPEED = 0.1, 0.2, 120.0      # a turn: the ways over this time before and after, turns so far apart, the ball this fast (columns a second)


def _num(v):
    """`v` as a finite number, or None. Pure."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _clean_boxes(track_frames, s=1.0):
    """`[{player: [x0, y0, x1, y1]}, ...]` with only real boxes that are in the picture, times `s`. Pure."""
    out = []
    for boxes in track_frames if track_frames is not None else []:
        keep = {}
        for pid, b in (boxes.items() if isinstance(boxes, dict) else ()):
            v = [_num(x) for x in b[:4]] if isinstance(b, (list, tuple, np.ndarray)) else []
            if _num(pid) is None or len(v) < 4 or None in v:
                continue
            v = [x * s for x in v]
            if v[2] > v[0] and v[3] > v[1] and v[2] > 0.0 and v[0] < W:
                keep[int(pid)] = v
        out.append(keep)
    return out


def _clean_flights(flights, s=1.0):
    """The flights with only the points that are three real numbers, times `s`. Pure."""
    out = []
    for fl in flights if flights is not None else []:
        pts = [[_num(x) for x in p[:3]] for p in (fl.get('pts') if isinstance(fl, dict) else None) or [] if p is not None]
        out.append({'pts': [[f, x * s, y * s] for f, x, y in (p for p in pts if len(p) == 3 and None not in p)],
                    'body': (_num(fl.get('body')) if isinstance(fl, dict) else None) or 0.0, **({k: fl[k] for k in ('after', 'firm', 'short') if isinstance(fl, dict) and k in fl})})
    return out


def _clean_heard(heard):
    """`{frame: {player: wrist speed}}` with only real numbers. Pure."""
    out = {}
    for q, speeds in (heard or {}).items():
        good = {int(k): _num(v) for k, v in (speeds or {}).items() if _num(k) is not None and _num(v) is not None}
        if _num(q) is not None and good:
            out[int(q)] = good
    return out


def _clean_ball(ball, n, s=1.0):
    """The ball's x for each of `n` frames, times `s`; nan where there is no real number. Pure."""
    b = np.full(n, np.nan)
    if ball is not None:
        got = np.asarray(ball, float).ravel()[:n]
        b[:len(got)] = np.where(np.isfinite(got), got, np.nan) * s
    return b


def _no_plan(note, why):
    """No plan: the reason goes into `note`, the answer is None."""
    if note is not None:
        note['why'] = why
    return None


def flight_turns(pts, bfps=REF_FPS):
    """The indexes where the ball turns hard INSIDE a flight (the ways over `TURN_S` before and after a point are apart;
    near an end of the flight half of that time is enough). `bfps`: the frames a second of the points. Pure."""
    a = np.array([[float(p[0]), float(p[1]), float(p[2])] for p in pts], float).reshape(-1, 3)
    full, apart = max(3, int(round(TURN_S * bfps))), int(round(TURN_APART_S * bfps))
    least = max(3, int(round(0.5 * TURN_S * bfps)))
    found = []
    for k in range(least, len(a) - least):
        step = min(full, k, len(a) - 1 - k)
        d0, d1 = a[k] - a[k - step], a[k + step] - a[k]
        if d0[0] <= 0 or d1[0] <= 0:
            continue
        v0, v1 = d0[1:] / d0[0], d1[1:] / d1[0]
        n0, n1 = float(np.hypot(*v0)), float(np.hypot(*v1))
        if min(n0, n1) * bfps > TURN_SPEED and float(v0 @ v1) < -0.2 * n0 * n1:
            found.append((float(v0 @ v1) / (n0 * n1), k))
    keep = []
    for _, k in sorted(found):
        if all(abs(k - q) > apart for q in keep):
            keep.append(k)
    return sorted(keep)


def near_hits(flights, track_frames, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0, heard=None, ball=None, last=None, theirs=None):
    """The hits of the near players: `[{'f', 'pid', 'lo', 'hi', 'ball', 'w'}, ...]` in the order of time.

    From the ball: the start, the end and each hard turn of a flight next to a near player (`HIT_REACH`). Not the end of a
    flight from the far court that still comes down there: beside the player on the floor, or on its way past the player, the ball was only seen last (`passes`). Nor the end of a flight that this player hit, while it goes away from them (`leaves`). Give only
    flights that are not on a body (`filter_body_flights`): a "flight" on a shirt or a racket is no hit.
    From the sound: `heard` = `{frame: {player: wrist speed}}` of `wrist_speeds_at_hits`. A hit that is heard belongs to
    the near player with the fastest wrist, when that wrist swings (`SWING`; or `SWING_LOW` when every other wrist in the
    picture is `SWING_ALONE` times slower) with a clear lead (`SWING_LEAD`), no far wrist takes it (`FAR_TAKES`: a near player who
    only runs moves the wrist a little too; nor one without that lead over a far wrist beside which the ball was seen last, less than `CROSS_S` ago) and the ball (`ball`: its x for each frame, or nan) is not seen elsewhere (`SWING_BALL`), unless it has just left that player (`struck`). Else it is a far hit, or unknown.
    `lo`, `hi`: the sides of the player's box inside the picture. `ball`: the ball's x, or None. `w`: the weight of the
    hit in the plan: `W_HIT` when the ball shows it; from `W_SWING` up when only a wrist does, the faster the more.
    `theirs`: a dict that gets `{frame: far player}` for each sound that a near wrist alone claims while the ball was still over there (`over_there`). Pure but for that."""
    track_frames, flights, heard = _clean_boxes(track_frames), _clean_flights(flights), _clean_heard(heard)
    n = len(track_frames)
    ball = None if ball is None else _clean_ball(ball, n)
    last = n - 1 if last is None else min(int(last), n - 1)
    far = {int(k) for k in far}
    side_far, signs = _far_side(track_frames, far), []
    # the moments when the ball is seen on the far side
    away = sorted((float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps) for fl in flights for p in fl['pts'] if side_far and p[2] <= side_far[0])
    sightings = [((float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps), float(p[1]), float(p[2])) for fl in flights if len(fl['pts']) >= 4 for p in fl['pts']]

    def side(b):
        return max(0.0, float(b[0])), min(float(W), float(b[2]))

    def passes(q, x, y, before, pid, b):
        """Is the end of a flight from the far court only where the ball was seen last? It still comes down, no swing of that player is heard, and it is
        not on their body: further than a racket reaches, or the next sound that is no far hit comes before the ball is seen on the far side again."""
        off = max(float(b[0]) - x, x - float(b[2]), float(b[1]) - y)
        if y <= before or off <= 0.0 or any(abs(h - q) <= END_HEARD_S * float(fps) and v.get(pid, 0.0) >= SWING for h, v in heard.items()):
            return False
        then = next((h for h, v in sorted(heard.items()) if END_HEARD_S * float(fps) < h - q <= CROSS_MOST_S * float(fps) and not _far_swings(v, far)), None)
        return off > END_REACH * (float(b[3]) - float(b[1])) or (then is not None and not any(q + 1 < a < then for a in away))

    def leaves(pts, a, k, b):
        """Is the end `k` of a flight that this player (the box `b`) hit at the mark `a` before it only where the ball was seen last, on its way from them? It is beside them, further off than at `a`, and still goes off. Nobody hits a ball twice."""
        off = lambda p: max(0.0, float(b[0]) - p[1], p[1] - float(b[2]))
        return off(pts[k]) > max(off(pts[a]), off(pts[k - 3]))

    def waits(q):
        """The far players beside whom (`FAR_REACH`) the ball was seen last, at the frame `q` or before it, when that is less than `CROSS_S` ago: it is not back at the near side so soon.
        Two flights can have a place for that moment: then both are beside the player, or nobody knows where the ball was."""
        at = max((p[0] for p in sightings if p[0] <= q), default=-math.inf)
        if q - at >= CROSS_S * float(fps) or round(at) < 0:
            return set()
        places = [(x, y) for when, x, y in sightings if when == at]
        return {k for k, b in track_frames[int(round(at))].items() if k in far and all(max(b[0] - x, x - b[2], b[1] - y, y - b[3]) <= FAR_REACH * side_far[1] for x, y in places)}

    for fl in flights:
        pts = fl['pts']
        if len(pts) < 4:
            continue
        marks, by = sorted({len(pts) - 1 if fl.get('after') else 0, len(pts) - 1, *flight_turns(pts, bfps)}), None
        for i, k in enumerate(marks):
            if side_far and i + 1 < len(marks) and pts[k][2] <= side_far[0] + 0.3 * side_far[1] and max(p[2] for p in pts[k:marks[i + 1] + 1]) > side_far[0] + side_far[1]:
                continue                        # from the far court it comes down to the near one: the far side hit it
            q = int(round((float(bt0) + float(pts[k][0]) / float(bfps) - float(t0)) * float(fps)))
            x, y = float(pts[k][1]), float(pts[k][2])
            if not 0 <= q <= last:
                continue
            best, before, by = None, by, None
            for pid, b in track_frames[q].items():
                off = abs(0.5 * (float(b[0]) + float(b[2])) - x)
                if int(pid) in far or off >= HIT_REACH * (float(b[2]) - float(b[0])) or not float(b[1]) - 80.0 < y < float(b[3]):
                    continue
                if best is None or off < best[0]:
                    best = (off, int(pid), b)
            if best and not (k == len(pts) - 1 and side_far and pts[marks[i - 1] if i else 0][2] <= side_far[0] + 0.3 * side_far[1] and passes(q, x, y, pts[k - 2][2], best[1], best[2])) and not (k == len(pts) - 1 and before == best[1] and leaves(pts, marks[i - 1], k, best[2])):
                signs.append((q, best[1], *side(best[2]), x, W_HIT))
                by = best[1]                    # they hit it at this mark
    near_s = int(round(0.13 * float(fps)))

    def struck(q, b):
        """Is the ball seen for the first time round the frame `q` (0.13 s), on its way from this player (the box `b`)? Back along its first step it was in their reach at most 0.13 s before that: they have just hit it, and it is not elsewhere."""
        for one, two in ((fl['pts'][0], fl['pts'][1]) for fl in flights if len(fl['pts']) >= 4):
            step = (float(two[0]) - float(one[0])) * float(fps) / float(bfps)
            vx, vy = (float(two[1]) - float(one[1])) / step, (float(two[2]) - float(one[2])) / step
            gap = min(0.0, float(b[2]) - float(one[1])) or max(0.0, float(b[0]) - float(one[1]))
            if abs((float(bt0) + float(one[0]) / float(bfps) - float(t0)) * float(fps) - q) <= near_s and gap * vx < 0.0 and abs(gap) <= abs(vx) * near_s and float(b[1]) - 80.0 < float(one[2]) + vy * gap / vx < float(b[3]):
                return True
        return False

    for q, speeds in heard.items():
        if not 0 <= q <= last:
            continue
        near = sorted(((float(v), int(k)) for k, v in speeds.items() if int(k) not in far and int(k) in track_frames[q]), reverse=True)
        if not near or near[0][0] < SWING_LOW or (len(near) > 1 and near[0][0] < SWING_LEAD * near[1][0]):
            continue
        # a player who comes in at the side of the picture is measured late and slow: then nobody else moves at all
        if near[0][0] < SWING and any(near[0][0] < SWING_ALONE * float(v) for k, v in speeds.items() if int(k) != near[0][1]):
            continue
        if near[0][0] < SWING_CLEAR * SWING and any(float(v) >= max(near[0][0], FAR_TAKES * SWING) for k, v in speeds.items() if int(k) in far):
            continue
        # the ball was last seen beside a far player who swings now, and the near wrist has no clear lead over that one: it is still over there
        there = waits(q)
        if any(float(v) >= max(near[0][0] / SWING_LEAD, FAR_TAKES * SWING) for k, v in speeds.items() if int(k) in there):
            continue
        lo, hi = side(track_frames[q][near[0][1]])
        seen = [] if ball is None else [float(v) for v in ball[max(0, q - near_s):q + near_s + 1] if not np.isnan(v)]
        if seen and max(lo - float(np.median(seen)), float(np.median(seen)) - hi) > SWING_BALL and not struck(q, track_frames[q][near[0][1]]):
            continue
        signs.append((q, near[0][1], lo, hi, None, min(W_HIT, W_SWING * near[0][0] / SWING)))
    out = []
    for q, pid, lo, hi, x, w in sorted(signs, key=lambda s: (s[0], s[1])):
        old = next((h for h in reversed(out) if h['pid'] == pid), None)
        if old is not None and q - old['f'] <= HIT_SAME_S * float(fps):
            if old['ball'] is None and x is not None:
                old.update(f=q, lo=lo, hi=hi, ball=x, w=w)
            continue
        out.append({'f': q, 'pid': pid, 'lo': lo, 'hi': hi, 'ball': x, 'w': w})
    # A wrist alone, soon after a surer hit, and the ball was not seen on the far side between the two: it did not go there and
    # come back. It is a hand that shades the eyes, or a partner who gets ready.
    starts = far_hits(flights, track_frames, far, t0, bt0, fps, bfps, last=last) if heard else []
    back = far_hits(flights, track_frames, far, t0, bt0, fps, bfps, back=True) if heard else []

    def over_there(a, h):
        """The far player who has the sound of `h`, or None. After the hit at the frame `a` the ball was seen only on its way there: the first far hit that a flight shows comes with `h` or after it, too soon
        for a ball that `h` hit (`CROSS_LEAST_S`), and the ball was seen last further than `SWING_BALL` from the player of `h`: it is no high ball over their own head.
        That far hit is the start of a flight that comes back (`back`: no bounce, no ball on its way there), and `h` is no clear swing (`SWING_CLEAR`)."""
        then, k = next((v for v in starts if v[0] > a), (math.inf, None))
        at = max((when for when, _, _ in sightings if a < when <= h['f']), default=None)
        apart = at is not None and all(max(h['lo'] - x, x - h['hi']) > SWING_BALL for when, x, _ in sightings if when == at)
        if (then, k) not in back or heard[h['f']][h['pid']] >= SWING_CLEAR * SWING:
            return None
        return k if apart and h['f'] <= then < h['f'] + CROSS_LEAST_S * float(fps) else None

    def no_hit(h, surer):
        before = max((g['f'] for g in surer if g['f'] < h['f']), default=None)
        for g in surer if h['ball'] is None else ():
            (a, _), (b, _) = sorted(((g['f'], 0), (h['f'], 1)))
            # before a surer hit: only a wrist that is hardly a swing, of the other player
            goes = g['f'] < h['f'] or (g['pid'] != h['pid'] and h['w'] < 1.1 * W_SWING)
            if goes and 0 < b - a < NEAR_APART_S * float(fps) and g['w'] > h['w']:
                if not any(a + near_s < q < b for q in away):
                    return True
                # only the hit just before `h` can say where the ball went after it
                k = over_there(g['f'], h) if g['f'] == before else None
                if k is not None:
                    if theirs is not None:
                        theirs[h['f']] = k
                    return True
        return False
    # the surest first: a hit that is dropped takes no other hit with it
    keep = []
    for h in sorted(out, key=lambda h: (-h['w'], h['f'])):
        if not no_hit(h, keep):
            keep.append(h)
    return sorted(keep, key=lambda h: (h['f'], h['pid']))


def _same_place(a, b):
    """Do two boxes lie on one person: more than half of the smaller one in the other? Pure."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w > 0.0 and h > 0.0 and w * h > 0.5 * min((v[2] - v[0]) * (v[3] - v[1]) for v in (a, b))


def _near_here(boxes, far):
    """How many near players the boxes of one picture show; two boxes on one person count once. Pure."""
    out = []
    for k, b in boxes.items():
        if k not in far and not any(_same_place(b, v) for v in out):
            out.append(b)
    return len(out)


def beside_film(hit):
    """Is it the hit of a player who stands outside the picture of the film? Nobody is seen there (`pid` None), and the ball is at a side of the picture
    or past it (`way`). No window can show that player. A place inside the picture where nobody is tracked is something else: the window can show it. So is the side
    of the picture where a ball goes that is a winner (`past`, of `ball_road`): both near players are in the picture, so nobody hits it outside.
    `ball_road` and `unseen_hits` put a hit there only when the player was seen last at the very side of the picture (`_last_seen`) and no ball is seen in the picture at that hit (`_ball_at`). Pure."""
    return hit['pid'] is None and not hit.get('past') and not 0.0 < hit['way'] < W


def _last_seen(boxes, q, far, fps):
    """The boxes of each near player who is not in the picture at the frame `q`: the last one before it and the first one after it, both at most `AWAY_S` away: `[[box, ...], ...]`, one or two
    for each player. The first of them is where the player was seen last (of one who was not seen before: where they come in). Not a second box on a player who is in the picture at `q`. Pure."""
    here, away, out = {k for k in boxes[q] if k not in far}, int(AWAY_S * fps), []
    before, after = range(q - 1, max(-1, q - away - 1), -1), range(q + 1, min(len(boxes), q + away + 1))
    for k in sorted({k for w in (before, after) for f in w for k in boxes[f] if k not in far}):
        at = [next((f for f in w if k in boxes[f]), None) for w in (before, after)]
        way = [boxes[f][k] for f in at if f is not None and not any(_same_place(boxes[f][k], boxes[f][p]) for p in here if p in boxes[f])]          # nor `k` itself, when it is in the picture at `q`
        out += [way] if way else []
    return out


def _side_of(v, room=SIDE_CUT):
    """The side of the picture that a box touches, or has no further from it than `room`: 0, `W`, or None. Pure."""
    return 0.0 if v[0] <= room else float(W) if v[2] >= W - room else None


def _ball_at(ball, q, fps):
    """Where the ball is seen in the picture at a hit at the frame `q` (from 0.13 s before it to `HIT_BALL_S` after it), at the frame that is nearest to it, or None. Pure."""
    at = [] if ball is None else [j for j in range(max(0, q - int(round(0.13 * fps))), min(len(ball), q + int(round(HIT_BALL_S * fps)) + 1)) if SIDE_CUT < ball[j] < W - SIDE_CUT]          # not true for nan
    return float(ball[min(at, key=lambda j: abs(j - q))]) if at else None


def unseen_hits(heard, track_frames, hits, ball, far=(), fps=30.0, last=None, seen=None):
    """The heard hits that somebody who is not seen must have made, mostly outside the picture, as hits with `pid` None (`near_hits`, `ball_road`).

    Nobody who is seen swings (all near wrists are slower than `SWING`; a far one, measured on few pixels, than `FAR_SWING` times that), the ball is not known to be elsewhere at that moment (from 0.13 s before it to `HIT_BALL_S` after it: later it is the ball of the return,
    far away already; elsewhere: further than `SWING_BALL` from the side where that player is), no known near hit is
    within `NEAR_APART_S`, and one near player at most is in the picture. The other one left the picture by one of its sides within `AWAY_S`, or was not seen in that time and comes in there: the box
    that was seen last touches that side (`_last_seen`). There the hit is. When that box is near the side (`RUN_BACK`) and does not touch it, the player is in the picture and only their track has a gap: the hit is in the
    picture, where they were. When that says both sides, or none, there is no such hit. Nor when the ball is
    SEEN in the picture at that moment (`seen`: its places without the gaps that `_ball_wish` fills; `ball` has those, and what is worked out): then the ball says where the hit was. Pure."""
    boxes, far, fps = _clean_boxes(track_frames), {int(k) for k in far or ()}, float(fps)
    n = len(boxes)
    last = n - 1 if last is None else min(int(last), n - 1)
    out = []
    for q, speeds in sorted(_clean_heard(heard).items()):
        if not 0 <= q <= last or any(v >= SWING * (FAR_SWING if k in far else 1.0) for k, v in speeds.items()):
            continue
        a, b = max(0, q - int(round(0.13 * fps))), q + int(round(HIT_BALL_S * fps)) + 1
        here = {k for k in boxes[q] if k not in far}
        known = [] if ball is None else [j for j in range(a, min(b, n)) if not np.isnan(ball[j])]
        if len(here) > 1 or any(abs(h['f'] - q) < NEAR_APART_S * fps for h in [*hits, *out]) or _ball_at(seen, q, fps) is not None:
            continue
        gone = [way for way in _last_seen(boxes, q, far, fps) if _side_of(way[0], RUN_BACK) is not None]
        sides = {_side_of(v, RUN_BACK) for way in gone for v in way} - {None}
        if len(sides) == 1:
            side = next(iter(sides))
            lo = min(side, W - EDGE_ROOM)
            if known:
                j = max((k for k in known if k <= q), default=known[0])
                x, step = float(ball[j]), float(ball[j + 1] - ball[j]) if j + 1 < n else math.nan
                # seen only after the hit: it goes away from that side, and was in that half of the picture (near the camera it was faster)
                if j > q and (step > 0.0) == (lo == 0.0) and (x - step * (j - q) < 0.5 * W) == (lo == 0.0):
                    x = lo
                if max(lo - x, x - lo - EDGE_ROOM) > SWING_BALL:
                    continue
            inside = next((way[0] for way in gone if _side_of(way[0]) is None), None)
            a, b, x = (lo, lo + EDGE_ROOM, 0.0 if lo == 0.0 else float(W)) if inside is None else (inside[0], inside[2], 0.5 * (inside[0] + inside[2]))
            out.append({'f': q, 'pid': None, 'lo': a, 'hi': b, 'ball': None, 'w': W_UNSEEN, 'road': True, 'way': x})
            if inside is None and not _fresh_side(boxes, q, side, far, fps):
                out[-1]['lost'] = True
    return out


def _whole(tall):
    """The height of a near player who is seen whole, from the heights of all near boxes: many of the others are cut by the side
    of the picture, or belong to somebody who stands at the net. 0 without a box. Pure."""
    return float(np.percentile(tall, 90)) if tall else 0.0


def split_riders(flights, track_frames, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0):
    """`(free, riders)`: a rider is a "flight" that goes along with a player: a pattern on a racket, a collar, a wrist.

    Its points lie on a body (`RIDE_BODY` of them), and against the box of that player it is slower than `RIDE_SPEED` body
    heights a second. A ball that passes in front of a player lies on the body too, but it is faster. The speed is the whole way
    from point to point, not from the first to the last: a volley comes and goes back. Only a player whose box has points of the flight in it
    (`RIDE_POINTS`, `RIDE_PAD`) counts: somebody who runs elsewhere says nothing. Nor does a box that the side of the picture cuts:
    it does not go along with its player. Where no box is there to compare with, its own speed counts, in heights of a near player
    who is seen whole. A flight on the far court with no near player over it is judged in the same way against the far players: their
    boxes and their height. Ten metres from the camera a ball makes a small way in the picture, and a near player is a wrong measure. Such a flight gets
    `away`: True: it says where the ball is, but its end beside a near player is no hit of that player. A rider proves no hit and no place of the ball. Pure."""
    boxes = _clean_boxes(track_frames)
    far = {int(k) for k in far or ()}
    tall = [b[3] - b[1] for m in boxes for k, b in m.items() if k not in far]
    high, side = _whole(tall), _far_side(boxes, far)
    free, ride = [], []
    for fl in flights or []:
        pts = [p for p in fl.get('pts') or []]
        body = _num(fl.get('body')) or 0.0
        if body < RIDE_BODY or len(pts) < 2 or not tall:
            free.append(fl)
            continue
        at = [int(round((float(bt0) + float(p[0]) / float(bfps) - float(t0)) * float(fps))) for p in pts]
        there = [boxes[q] if 0 <= q < len(boxes) else {} for q in at]

        def speed(ks, off, size):
            xy = [(float(pts[k][1]) - off(k)[0], float(pts[k][2]) - off(k)[1]) for k in ks]
            way = sum(math.hypot(x1 - x0, y1 - y0) for (x0, y0), (x1, y1) in zip(xy[:-1], xy[1:]))
            return way / max((float(pts[ks[-1]][0]) - float(pts[ks[0]][0])) / float(bfps), 1e-6) / size

        def on(k, b, cut=False):
            w, h = RIDE_PAD * (b[2] - b[0]), RIDE_PAD * (b[3] - b[1])
            return (cut or SIDE_CUT < b[0] and b[2] < W - SIDE_CUT) and b[0] - w <= float(pts[k][1]) <= b[2] + w and b[1] - h <= float(pts[k][2]) <= b[3] + h

        def against(players):
            out = []
            for pid in players:
                ks = [k for k, m in enumerate(there) if pid in m and on(k, m[pid])]
                if len(ks) >= RIDE_POINTS:
                    middle = lambda k, pid=pid: (0.5 * (there[k][pid][0] + there[k][pid][2]), 0.5 * (there[k][pid][1] + there[k][pid][3]))
                    out.append(speed(ks, middle, float(np.median([there[k][pid][3] - there[k][pid][1] for k in ks]))))
            return out

        here = {k for m in there for k in m}
        still = lambda k: (0.0, 0.0)
        found = against(here - far)
        slow = min(found) if found else speed(range(len(pts)), still, high)
        away = slow < RIDE_SPEED and side is not None and float(np.median([p[2] for p in pts])) <= side[0] + 0.3 * side[1]
        # a box that the side of the picture cuts is no measure, but it says that a near player is there: the head of somebody who comes in
        away = away and not any(on(k, b, True) for k, m in enumerate(there) for p, b in m.items() if p not in far)
        if away:
            slow = min(against(here & far) or [speed(range(len(pts)), still, side[1])])
        if slow < RIDE_SPEED:
            ride.append(fl)
        else:
            free.append({**fl, 'away': True} if away else fl)
    return free, ride


def _bounced(a, b, fps):
    """Do the points `b` begin where `a` ends: in `SURE_GAP_S`, and not further than the ball goes in that time? So it is after a bounce. Pure."""
    step = lambda p, q: math.hypot(q[1] - p[1], q[2] - p[2]) / (q[0] - p[0])
    return min(len(a), len(b)) >= 2 and 0 < b[0][0] - a[-1][0] <= SURE_GAP_S * float(fps) + 0.5 and step(a[-1], b[0]) <= SURE_NOISE + max(step(*a[-2:]), step(*b[:2]))


def strong_ways(cand, fps, width=float(W)):
    """The ways of a fast ball in the sightings `cand` of a ball file, `[frame][k] = (x, y, score, ...)`, as flights:
    `[{'pts': [[frame, x, y], ...], 'body': 0.0}, ...]`. Only sure sightings count (`SURE_PEAK`); a way that has enough of them goes on through weaker ones (`SURE_LOW`). And a long one needs none
    (`LONG_LOW`, `LONG_TOP`, `LONG_LEAST_S`): a high ball before a roof or before trees is seen weakly in each picture, but for half a second and more on one smooth line. Where both kinds see one ball they are one way; where they do not agree the sure one stays. Each next one lies where the
    step before it points; the room round that place grows with the speed and the time (`SURE_NOISE`, `SURE_GROWS`), so a ball that comes near and
    gets faster stays one way, and a bounce ends it: the next way begins there. No step is faster than `SURE_MOST`. `firm`, of a long way only: the first and the last frame of what the first kind saw of it. A sighting is in one way only: the one with the most points. `width`: the columns that `x` is in. Pure."""
    k_w, fps = W / float(width), float(fps)
    score = {(k, float(c[0]) * k_w, float(c[1]) * k_w): float(c[2]) for k, f in enumerate(cand) for c in f
             if len(c) >= 3 and None not in (_num(c[0]), _num(c[1]), _num(c[2])) and float(c[2]) >= LONG_LOW}
    n, gap = len(cand), max(1, int(round(SURE_GAP_S * fps)))

    def follow(way, seen, on=1):
        """The way goes on through `seen` from its last two places, in time (`on` 1) or back in time (-1)."""
        while True:
            (k0, x0, y0), (k1, x1, y1) = way[-2:]
            vx, vy = (x1 - x0) / abs(k1 - k0), (y1 - y0) / abs(k1 - k0)
            for g in range(1, min(gap, n - 1 - k1 if on > 0 else k1) + 1):
                room = SURE_NOISE + g * math.hypot(vx, vy) * min(SURE_BEND, SURE_GROWS * g / fps)
                near = min(((math.hypot(x - x1 - g * vx, y - y1 - g * vy), x, y) for x, y in seen[k1 + on * g]), default=None)
                if near is not None and near[0] <= room and math.hypot(near[1] - x1, near[2] - y1) * fps / g <= SURE_MOST * SURE_BODY:
                    way.append((k1 + on * g, near[1], near[2]))
                    break
            else:
                return way

    def ways_of(low, peak, back):
        """All fast ways through the sightings of the score `low` that have a step between two of the score `peak`; `back`: from that step also back in time."""
        seen, out = [[] for _ in range(n)], []
        for (k, x, y), v in score.items():
            if v >= low:
                seen[k].append((x, y))
        for k in range(n):
            for g in range(1, min(gap, n - 1 - k) + 1):
                for a in seen[k]:
                    for b in seen[k + g]:
                        if score[(k, *a)] >= peak and score[(k + g, *b)] >= peak and SURE_STEP * W <= math.hypot(b[0] - a[0], b[1] - a[1]) * fps / g <= SURE_MOST * SURE_BODY:
                            way = follow([(k, *a), (k + g, *b)], seen)
                            if back:
                                way = follow([(k + g, *b), (k, *a)], seen, -1)[:1:-1] + way
                            if sum(math.hypot(q[1] - p[1], q[2] - p[2]) for p, q in zip(way[:-1], way[1:])) >= SURE_SPEED * W * (way[-1][0] - way[0][0]) / fps:
                                out.append(way)
        return out

    lasts = lambda way: (way[-1][0] - way[0][0]) / fps
    leaves = lambda way: next(k for k, p in enumerate(way) if any(math.hypot(q[1] - p[1], q[2] - p[2]) * fps >= SURE_STEP * W * (q[0] - p[0]) for q in way[k + 1:k + 1 + gap]))       # the hand before the hit is slow
    used, keep, ways = set(), [], ways_of(SURE_LOW, SURE_PEAK, False)
    for short in (False, True):
        for way in sorted(ways, key=lambda w: w[0][0] if short else -len(w)):
            way = [p for p in way if p not in used]
            if sum(score[p] >= SURE_PEAK for p in way) >= SURE_POINTS and (any(_bounced(old, way, fps) for old in keep) if short else lasts(way) >= SURE_LEAST_S):
                used.update(way)
                keep.append(way)
    used, first, peaks = set(), list(keep), {p for way in keep for p in way}
    weak = sorted(ways_of(LONG_LOW, LONG_TOP, True), key=lambda w: -len(w))
    for way in weak:
        way = [p for p in way[leaves(way):] if p not in used]
        if len(way) < LONG_POINTS or lasts(way) < LONG_LEAST_S or sum(score[p] >= LONG_TOP for p in way) < LONG_TOPS:
            continue
        has = {p[0]: p for p in way}
        same = [old for old in keep if sum(has.get(p[0]) == p for p in old) >= 2]
        if any(not any(old is q for q in same) and sum(p[0] in has for p in old) >= 2 for old in keep):
            continue                            # a sure way has the ball elsewhere at that time
        used.update(way)
        for old in same:
            has.update((p[0], p) for p in old)
        keep = [old for old in keep if not any(old is q for q in same)] + [[has[k] for k in sorted(has)]]
    short, busy = [], used | {p for way in keep for p in way}
    for way in weak:
        way = [p for p in way[leaves(way):] if p not in busy]
        if len(way) >= SHORT_POINTS and sum(score[p] >= LONG_TOP for p in way) >= LONG_TOPS and math.hypot(way[-1][1] - way[0][1], way[-1][2] - way[0][2]) >= SHORT_WAY * W and not any(
                len({p[0] for p in way} & {p[0] for p in old}) >= 2 for old in keep + short):
            busy.update(way)
            short.append(way)
    firm = lambda way: [p[0] for p in way if p in peaks]
    places = lambda way: [[k, x / k_w, y / k_w] for k, x, y in way]
    return [{'pts': places(way), 'body': 0.0, **({} if way in first else {'firm': (min(firm(way), default=0), max(firm(way), default=-1))})} for way in sorted(keep)] + [
        {'pts': places(way), 'body': 0.0, 'firm': (0, -1), 'short': True} for way in sorted(short)]


def strong_flights(path, width=float(W)):
    """`strong_ways` of a ball file, in the frames of its flights; [] when it has no sightings (ball_3d.py, ball_4k.py) or is broken."""
    try:
        with np.load(path) as d:
            return strong_ways(d['cand'], float(d['fps']), width)
    except (OSError, EOFError, KeyError, ValueError, TypeError, IndexError, zipfile.BadZipFile):
        return []


def _sure_ways(strong, boxes, far, t0, bt0, fps, bfps):
    """The ways of `strong_ways` that are not on a near player: with half of its points in the box and `RIDE_PAD` round it, a way is a hand
    or a racket, and tells nothing. Nor one with a step faster than `SURE_MOST`, in the height of a near player who is seen whole; a `short` one only loses its end from there on: a ball that comes at the camera. Pure."""
    most = SURE_MOST * (_whole([b[3] - b[1] for m in boxes for k, b in m.items() if k not in far]) or SURE_BODY) / float(bfps)
    def on(p):
        q = int(round((float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps)))
        for k, b in boxes[q].items() if 0 <= q < len(boxes) else ():
            w, h = RIDE_PAD * (b[2] - b[0]), RIDE_PAD * (b[3] - b[1])
            if k not in far and b[0] - w <= p[1] <= b[2] + w and b[1] - h <= p[2] <= b[3] + h:
                return True
        return False
    slow = lambda a, b: math.hypot(b[1] - a[1], b[2] - a[2]) <= most * (b[0] - a[0])
    out = []
    for way in strong:
        pts = way['pts']
        if way.get('short'):
            pts = pts[:next((k + 1 for k in range(len(pts) - 1) if not slow(pts[k], pts[k + 1])), len(pts))]
            way = {**way, 'pts': pts}
        if len(pts) >= (SHORT_POINTS if way.get('short') else 2) and 2 * sum(map(on, pts)) < len(pts) and all(map(slow, pts[:-1], pts[1:])):
            out.append(way)
    return out


def _seen_firmly(way):
    """Has this way of `strong_ways` a part that was seen firmly (`SURE_PEAK`)? A long way can have none (`firm` is empty then). Pure."""
    return 'firm' not in way or way['firm'][0] <= way['firm'][1]


def _next_door(way, serve, t0, bt0, fps, bfps):
    """Is a way that was only seen weakly no ball of ours: the ball of the next court (`_next_court`), or a spot that goes flat (as flat as there) along one side of the picture, the middle of its places in the outer quarter (as there): a light in the glass?
    Our own ball falls while it flies: of 78 such ways 5 are so flat, and each of them crosses the picture. Not to be asked at the serve (`_at_serve`). Pure."""
    at = lambda p: (float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps)
    xs, ys = [p[1] for p in way['pts']], [p[2] for p in way['pts']]
    return not _at_serve(at(way['pts'][0]), at(way['pts'][-1]), serve, float(fps)) and (_next_court(xs, ys) or max(ys) - min(ys) < 80.0 and not 0.25 * W <= float(np.mean(xs)) <= 0.75 * W)


def _elsewhere(flight, ways):
    """Is this flight far (`ROAD_NEXT`) from a sure way at two moments or more? There is one ball, and the sure way has it. Pure."""
    at = {p[0]: p for p in flight['pts']}
    return any(sum(p[0] in at and math.hypot(p[1] - at[p[0]][1], p[2] - at[p[0]][2]) > ROAD_NEXT for p in way['pts']) >= 2 for way in ways)


def _goes_on(a, b, bfps):
    """Do the points `b` begin where `a` ends: in `SURE_GAP_S`, and where its last step points to? Pure."""
    g = b[0][0] - a[-1][0]
    if len(a) < 2 or not 0 < g <= SURE_GAP_S * float(bfps) + 0.5:
        return False
    k = a[-1][0] - a[-2][0]
    vx, vy = (a[-1][1] - a[-2][1]) / k, (a[-1][2] - a[-2][2]) / k
    return math.hypot(b[0][1] - a[-1][1] - g * vx, b[0][2] - a[-1][2] - g * vy) <= SURE_NOISE + SURE_BEND * g * math.hypot(vx, vy)


def _in_common(flight, way):
    """How many sightings of this sure way does this flight have? Pure."""
    has = {p[0]: p for p in flight['pts']}
    return sum(p[0] in has and math.hypot(p[1] - has[p[0]][1], p[2] - has[p[0]][2]) < RIDE_NEAR for p in way['pts'])


def _same_way(flight, way, bfps):
    """Is this sure way the ball of this flight: two sightings or more in common, or the one goes on where the other ends? Pure."""
    return (_in_common(flight, way) >= 2
            or _goes_on(flight['pts'], way['pts'], bfps) or _goes_on(way['pts'], flight['pts'], bfps))


def _not_ours(free, ways, serve, t0, bt0, fps, bfps):
    """The flights of the ball of the next court, by the rule with which `ball_x` gives them no place (`_next_court`): no place, no hit and no way of our ball.
    One stays ours when a sure way is the same ball (`_same_way`), or when it begins where a flight of our ball ended or ends where one begins (`ROAD_NEXT` in `SEEN_AGAIN_S`): that flight was cut in two. Pure."""
    at = lambda p: (float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps)
    odd = [fl for fl in free if _next_court([p[1] for p in fl['pts']], [p[2] for p in fl['pts']]) and not _at_serve(at(fl['pts'][0]), at(fl['pts'][-1]), serve, float(fps))]
    ours = [fl for fl in free if not any(fl is q for q in odd)]
    goes = lambda a, b: 0 < b[0] - a[0] <= SEEN_AGAIN_S * float(bfps) and math.hypot(b[1] - a[1], b[2] - a[2]) <= ROAD_NEXT
    return [fl for fl in odd if not any(_same_way(fl, way, bfps) for way in ways)
            and not any(goes(q['pts'][-1], fl['pts'][0]) or goes(fl['pts'][-1], q['pts'][0]) for q in ours)]


def _with_strong(free, ways, bfps):
    """The flights `free`, longer or more by the sure ways: a way that has two sightings or more in common with a flight, or goes on
    where it ends, or ends where it begins, gives it its other points; else it is a flight of its own. The other flights that have two sightings in common with it are the same ball too: all of them are one flight then. One that begins where another ended
    (`_bounced`) gets `after`: True: its first point is a bounce and no hit; was it a hit, then the end of the other says so. Pure."""
    out = [dict(fl) for fl in free]
    for way in ways:
        for fl in out:
            has = {p[0]: p for p in fl['pts']}
            if _same_way(fl, way, bfps):
                for old in [q for q in out if q is not fl and _in_common(q, way) >= 2]:
                    has.update((p[0], p) for p in old['pts'] if p[0] not in has)
                    out = [q for q in out if q is not old]
                fl['pts'] = sorted([*has.values(), *(p for p in way['pts'] if p[0] not in has)])
                fl.pop('away', None)            # it was one of the far court only: not any more
                break
        else:
            out.append({**way, 'after': True} if any(_bounced(fl['pts'], way['pts'], bfps) for fl in out) else way)
    return out


def _far_swings(speeds, far):
    """Is a hit that is heard one of the far side? `speeds`: the wrist of each player then. A far wrist swings clearly
    (`FAR_SWING` times `SWING`: it is measured on few pixels), and no near one swings. Pure."""
    far = {int(k) for k in far}
    return any(v >= FAR_SWING * SWING for k, v in speeds.items() if k in far) and not any(v >= SWING for k, v in speeds.items() if k not in far)


def _far_side(track_frames, far):
    """`(feet, height)`: the lowest line and the height of a far player (medians), or None when no far player is tracked. Pure."""
    away = [b for m in track_frames for k, b in m.items() if k in far]
    return (float(np.median([b[3] for b in away])), float(np.median([b[3] - b[1] for b in away]))) if away else None


def _stands_still(flight, height, bfps):
    """Is this "flight" a thing that lies or hangs somewhere? The box round all its points is smaller than `STILL_SPEED` far body
    heights for each second. The box, not the steps added up: a place that shakes by one pixel makes a long way of small steps.
    A ball in the air falls faster than that, at the far side too. A short flight (`ROAD_SEEN_S`) says nothing. Pure."""
    a = np.array([p[:3] for p in flight['pts']], float).reshape(-1, 3)
    took = (a[-1, 0] - a[0, 0]) / float(bfps) if len(a) > 1 else 0.0
    return took >= ROAD_SEEN_S and float(np.hypot(*np.ptp(a[:, 1:], axis=0))) < STILL_SPEED * height * took


def _off_riders(ball, free, ride, t0, bt0, fps, bfps):
    """The ball's x without the places that only a rider gave. Pure."""
    b = np.asarray(ball, float).copy()

    def places(fl):
        at = (float(bt0) + np.array([p[0] for p in fl['pts']], float) / float(bfps) - float(t0)) * float(fps)
        lo, hi = max(0, int(math.floor(at[0]))), min(len(b) - 1, int(math.ceil(at[-1])))
        qs = np.arange(lo, hi + 1)
        return qs, np.interp(qs, at, [p[1] for p in fl['pts']])

    keep = np.zeros(len(b), bool)
    for fl in free:
        if fl['pts']:
            qs, xs = places(fl)
            keep[qs[np.abs(b[qs] - xs) < RIDE_NEAR]] = True
    for fl in ride:
        if fl['pts']:
            qs, xs = places(fl)
            b[qs[(np.abs(b[qs] - xs) < RIDE_NEAR) & ~keep[qs]]] = np.nan
    return b


def _afar(q, near, boxes, flights, side, t0, bt0, fps, bfps, after=CROSS_LEAST_S - 0.2):
    """Does the ball say that the sound at the frame `q` was made at the far side? It is seen there, from 0.13 s before it to `after` s after it (a ball that a near player hit is not there so soon): not lower in the picture than the far players' feet,
    not higher than a ball that they can reach, and further than `SWING_BALL` from each of the players `near`. `side`: of `_far_side`. Pure."""
    if not side:
        return False
    feet, high = side
    off = lambda x: min((max(boxes[q][k][0] - x, x - boxes[q][k][2]) for k in near), default=math.inf)
    return any(-0.13 * fps <= (bt0 + p[0] / bfps - t0) * fps - q <= after * fps and feet - 2.5 * high <= p[2] <= feet + 0.3 * high and off(p[1]) > SWING_BALL for fl in flights for p in fl['pts'])


def _theirs_last(q, speeds, far, boxes, flights, side, t0, bt0, fps, bfps):
    """Did the far side hit at the sound `q`, because the ball was seen last with a far player who swings then? In the half second before the sound its last place was as high as a ball that they can reach, `SWING_BALL` or less from the box of a far player
    whose wrist is at least 0.7 of the fastest one and over `SWING`. Pure."""
    at = lambda p: (bt0 + p[0] / bfps - t0) * fps
    last = max((p for fl in flights for p in fl['pts'] if at(p) <= q + 0.5), key=at, default=None)
    if not side or last is None or q - at(last) > 0.5 * fps or not side[0] - 2.5 * side[1] <= last[2] <= side[0] + 0.3 * side[1]:
        return False
    top = max(speeds.values(), default=0.0)
    return any(k in far and k in boxes[q] and v >= max(SWING, 0.7 * top) and max(boxes[q][k][0] - last[1], last[1] - boxes[q][k][2]) <= SWING_BALL for k, v in speeds.items())


def _asked(heard, boxes, hits, ball, theirs, far, fps, last=None, flights=(), t0=0.0, bt0=0.0, bfps=30.0):
    """`(asks, maybe)`: the near players to look at when a hit is heard that is no hit of `hits`.

    Who swings: each near wrist over `SURE_SWING` that is at least 0.7 of the fastest one in the picture, far players too. Nobody, when the ball is at the far side (`_afar`), was seen last with a far player who swings (`_theirs_last`) or gave the sound to a far player (`theirs`).
    `asks`, `{frame: player}`: the fastest near one, when the ball is near them (`SWING_BALL`), or when nobody knows where it is and no far player swings. Not so near to a known near hit that the ball cannot have been on the far side between the two (`NEAR_APART_S`).
    `maybe`, `{frame: (players, wish)}`: they swing, but so does a far player, or the ball is seen elsewhere, or it is too soon and two of them swing, or one and a far player: nothing says who it was. `wish`: nobody knows where the ball is, and it is not too soon: the planner wants them in the window all the same.
    It proves no hit, but the window has that player then, and the check asks for them: one who swings is never passed by, because somebody else is in the window. Pure."""
    asks, maybe, side = {}, {}, _far_side(boxes, far)
    for q, speeds in sorted(heard.items()):
        if not 0 <= q < len(boxes) or (last is not None and q > last) or q in theirs or any(abs(q - h['f']) <= HIT_SAME_S * fps for h in hits):
            continue
        here = {int(k): float(v) for k, v in speeds.items() if int(k) in boxes[q]}
        fast = [k for k, v in sorted(here.items(), key=lambda e: -e[1]) if v >= 0.7 * max(here.values())]
        near = [k for k in fast if k not in far and here[k] >= SURE_SWING * SWING]
        if not near or _afar(q, near, boxes, flights, side, t0, bt0, fps, bfps) or _theirs_last(q, here, far, boxes, flights, side, t0, bt0, fps, bfps):
            continue
        soon = any(abs(q - h['f']) < NEAR_APART_S * fps for h in hits)
        at = [float(x) for x in ball[max(0, q - int(round(0.13 * fps))):q + int(round(HIT_BALL_S * fps)) + 1] if not np.isnan(x)]
        by = [k for k in near if any(max(boxes[q][k][0] - x, x - boxes[q][k][2]) <= SWING_BALL for x in at)]
        if not soon and (by or not at and len(near) == len(fast)):
            asks[q] = (by or near)[0]
        elif not soon or len(fast) > 1:
            maybe[q] = (tuple(by or near), not at and not soon)
    return asks, maybe


def _is_heard(hit, heard):
    """Is there a sound at this hit? Pure."""
    return any(abs(q - hit['f']) <= 1 for q in heard)


def _travels(pts, height, bfps):
    """Does the ball get somewhere on these places: `LIVE_SPEED` far body heights a second, from the first to the last one? One that rolls does not, nor one that bounces out on its spot. Pure."""
    return len(pts) > 1 and math.hypot(pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2]) * bfps >= LIVE_SPEED * height * (pts[-1][0] - pts[0][0])


def _live_until(facts, heard, last, track_frames, far, t0, bt0, fps, bfps):
    """The last sign that the ball is in play, as a frame: `last` (`END_S` after the job's end of the point), or a later one. The job's end is a sign and no wall: while the ball is seen in a flight that gets somewhere (`_travels`, its part after that end), or a hit is heard and a player
    really swings (`SWING`, a far one `FAR_SWING` times that), less than `DEAD_S` after the sign before it, the point goes on, for `LIVE_MOST_S` after the job's end at most. A ball that rolls or bounces out is dead, and a sound without a swing is no hit. Only the tall window and its check use this. Pure."""
    side, end = _far_side(_clean_boxes(track_frames), far), last - END_S * fps
    at = lambda p: int(round((bt0 + p[0] / bfps - t0) * fps))
    signs = {q for q, speeds in heard.items() if any(v >= SWING * (FAR_SWING if k in far else 1.0) for k, v in speeds.items())}
    for pts in ([p for p in fl['pts'] if at(p) > end] for fl in facts['flights'] + facts['glimpses']):
        signs |= {at(p) for p in pts} if side and _travels(pts, side[1], bfps) else set()
    for q in sorted(q for q in signs if last < q <= end + LIVE_MOST_S * fps):
        if q - last > DEAD_S * fps:
            break
        last = q
    return last


def _stay(hit, facts, heard, fps, last):
    """How long the window stands at the side of a hit beyond the film (`beside_film`): the frame at which the ball is seen again inside the film, further from that side than a player reaches (`SWING_BALL`) or on its way from it, or, when a hit is proved elsewhere before
    that, the last moment at which the ball can have left the side for it (`CROSS_LEAST_S`). Without such a sign it ends `STAY_MOST_S` after the hit: then nobody knows any more, and the window goes back to the near players. Pure."""
    right, seen = hit['way'] > 0.0, facts['seen']
    off = lambda q: float(W - seen[q] if right else seen[q])
    back = next((q for q in range(hit['f'] + 1, last + 1) if off(q) > SWING_BALL or any(
        off(q) > SIDE_CUT and off(q) - off(j) >= TURN_SPEED * (q - j) / fps for j in range(max(hit['f'] + 1, q - int(round(0.2 * fps))), q))), last)            # nan is never away
    sure = [h['f'] for h in facts['hits'] if h is not hit and not beside_film(h) and (not h.get('road') or _is_heard(h, heard))] + list(facts['asks']) + [q for q, _ in facts['far_hits']]
    there = min((q for q in sure if q > hit['f']), default=None)
    return max(hit['f'], min(back, hit['f'] + int(round(STAY_MOST_S * fps)), last if there is None else there - int(round(CROSS_LEAST_S * fps))))


def _flown_to(facts, track_frames, far, t0, bt0, fps, bfps, last):
    """`{frame: near player}`: at the end of each sighting of a ball that comes from the far side, up to the frame `last`, the near player who is closest to where it goes (`CROSS_LEAST_S` on, sideways, and not past the side of the picture: there is the glass), at most `SWING_BALL`
    from there. It comes from there when it is seen first at the height of the far players, and then further down in the picture, or at a far hit. It proves no hit, but the ball flew to that player last. Pure."""
    boxes, far = _clean_boxes(track_frames), {int(k) for k in far or ()}
    side, out = _far_side(boxes, far), {}
    for way in _ball_ways(facts['flights'] + facts['glimpses'], t0, bt0, fps, bfps) if side else ():
        (ta, _, ya), (tb, xb, yb) = way[0], way[-1]
        q, to = int(round(tb * fps)), min(max(xb + CROSS_LEAST_S * _side_speed(way), 0.0), float(W))
        if not 0 <= q <= last or ya > side[0] + 0.3 * side[1] or not (yb >= ya + 0.2 * side[1] or any(abs(f / fps - ta) <= 0.2 for f, _ in facts['far_hits'])):
            continue
        near = min(((max(0.0, b[0] - to, to - b[2]), abs(0.5 * (b[0] + b[2]) - to), k) for k, b in boxes[q].items() if k not in far), default=(math.inf, 0.0, None))
        if near[0] <= SWING_BALL:
            out[q] = near[2]
    return out


def _span(boxes):
    """The columns of the picture that these boxes take together: `(lo, hi)`. Pure."""
    return max(0.0, min(b[0] for b in boxes)), min(float(W), max(b[2] for b in boxes))


def _blind(facts, track_frames, far, fps, serve, last, heard=(), wide=PLAY_WIDE):
    """`(known, keep)` for each frame. `known`: does a sign say where the play is (`KNOWN`)? The ball seen or worked out, a hit (0.3 s before to 0.3 s after it, and as long as the ball flies to that player: `hold`), the side of the
    film where a hit was (`a`..`b`; for the rest of `stay` nothing is seen: the window stands still at that side), a near player who swings (`asks`); and all that comes before the rally: up to the serve, or, when nobody knows when that is, to the first sign. After the frame `last` the ball is dead (`KNOWN_DEAD`). A far hit is a sign too, but one that says nothing about the near players (`KNOWN_FAR`).
    `keep`: the near players that the window has with no sign, as a tuple. Both, when they fit in the widest window (`wide`); when they did not fit since the last sign, only with `KEEP_ROOM` to spare: the window does not go to and fro with each step of theirs; nobody at a far hit whose player does not fit in it with the two. Else the one to whom the ball
    flew last (`flew` of the facts), as long as nothing says that they hit it (a hit that is only worked out). Else the only one who is in the picture. Else, when the window stood at a side of the film and the ball did not come back (`stay`), the one who is closest to that side. Else nobody, `()`: after a hit that is heard or seen the ball is with the
    other side, and the window stands still. It is one rule for the planner and for the check. Pure."""
    boxes, n = _clean_boxes(track_frames), len(track_frames)
    known, keep, near = np.zeros(n, int), [()] * n, int(round(0.3 * fps))

    def sure(a, b, what=KNOWN):
        known[max(0, int(a)):max(0, int(b) + 1)] = what

    for q, _ in facts['far_hits']:
        sure(q - near, q + near, KNOWN_FAR)
    known[~(np.isnan(facts['ball']) & np.isnan(facts['road']))] = KNOWN
    sure(last + 1, n, KNOWN_DEAD)
    for h in facts['hits']:
        sure(h['f'] - near, h['f'] + near)
        sure(*h.get('hold', (0, -1)))
        if beside_film(h):
            sure(h.get('a', h['f']), h.get('b', h['f']))
    for q in facts['asks']:
        sure(q - near, q + near)
    signs = np.nonzero(known[:max(0, last + 1)])[0]
    sure(0, int(serve) + 0.5 * fps if serve is not None else signs[0] - 1 if len(signs) else last)
    who = {**facts['flew'], **{q: None for q in facts['asks']}, **{h['f']: h['pid'] if h.get('road') and not _is_heard(h, heard) else None for h in facts['hits']}}
    away = {q: h['way'] for h in facts['hits'] if beside_film(h) for q in range(h['f'], h.get('stay', h['f']) + 1)}
    distant = {j: k for q, k in facts['far_hits'] for j in range(max(0, q - near), min(n, q + near + 1)) if known[j] == KNOWN_FAR and k in boxes[j]}
    one, side, apart = None, None, False        # the player to whom the ball flew last; the side where the window stood last; the two did not fit since the last sign
    for q in range(n):
        one = who.get(q, one)
        side = away[q] if q in away else None if known[q] else side
        here = [k for k in boxes[q] if k not in far]
        apart = apart and known[q] < KNOWN
        if q in away or not here:
            continue
        lo, hi = _span([boxes[q][k] for k in here])
        more = _span([boxes[q][k] for k in (*here, *([distant[q]] if q in distant else []))])
        both = _near_here(boxes[q], far) == 2
        apart = both and hi - lo > wide - (KEEP_ROOM if apart else 0.0) or apart and not both
        if both and not apart:
            keep[q] = tuple(here) if more[1] - more[0] <= wide else ()          # the far player who hits goes first
        elif one in here:
            keep[q] = (one,)
        elif len(here) == 1:
            keep[q] = (here[0],)
        elif side is not None:
            keep[q] = (min(here, key=lambda k: abs(0.5 * (boxes[q][k][0] + boxes[q][k][2]) - min(max(side, 0.0), W))),)
    return known, keep


def known_play(ball, track_frames, flights, raw_flights=(), heard=None, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0, last=None, serve=None, strong=(), wide=PLAY_WIDE):
    """What the files say about a clip (`_known`), for the planner and for the check of the finished reel, and what follows from it for a time without a sign:
    `live`: the last frame of the play (`_live_until`: `last` when nothing says that the ball was in play after it), `dead`: from there on the ball is dead (`DEAD_S` later);
    `known`, `keep`: of `_blind` (`wide`: the widest window); and each hit beyond a side of the film has `stay` (`_stay`). A last hit that was only worked out, just before the end of the point,
    is no hit: nobody played that ball (`_nobody_plays`). Pure."""
    n = 0 if track_frames is None else len(track_frames)
    ask = lambda until: _known(ball, track_frames, flights, raw_flights, heard, far, t0, bt0, fps, bfps, until, serve, strong)
    heard = _clean_heard(heard)
    if last is not None:
        last = min(_live_until(ask(None), heard, int(last), track_frames, {int(k) for k in far or ()}, float(t0), float(bt0), float(fps), float(bfps)), max(int(last), n - 1))
    facts = ask(last)
    live = n - 1 if last is None else min(last, n - 1)
    _nobody_plays(facts, heard, live, float(fps))
    for h in facts['hits']:
        if beside_film(h):
            h['stay'] = _stay(h, facts, heard, float(fps), live)
    dead = n if last is None else last + int(round(DEAD_S * float(fps)))
    facts['flew'] = _flown_to(facts, track_frames, far, float(t0), float(bt0), float(fps), float(bfps), live)
    known, keep = _blind(facts, track_frames or (), {int(k) for k in far or ()}, float(fps), serve, min(dead, n - 1), heard, wide)
    return {**facts, 'live': live, 'dead': dead, 'known': known, 'keep': keep}


def _nobody_plays(facts, heard, live, fps):
    """Take the last hit out of the facts, and the way to it, when it was only worked out (no sound, and no ball seen after it) and the point ends sooner than a ball that was hit gets to the other side (`CROSS_LEAST_S`):
    the point ended because nobody played that ball. Not the place of a winner (`past`): the ball goes there. In place."""
    h = max(facts['hits'], key=lambda v: v['f'], default=None)
    if h is None or not h.get('road') or h.get('turn') or h.get('past') or live - h['f'] >= CROSS_LEAST_S * fps or _is_heard(h, heard) or any(q > h['f'] for q in heard if q <= live) or not np.isnan(facts['seen'][h['f']:live + 1]).all():
        return
    facts['hits'] = [v for v in facts['hits'] if v is not h]
    seen = np.nonzero(~np.isnan(facts['seen'][:h['f'] + 1]))[0]
    facts['road'][(int(seen[-1]) if len(seen) else 0) + 1:] = np.nan


def _known(ball, track_frames, flights, raw_flights=(), heard=None, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0, last=None, serve=None, strong=()):
    """What the files say about a clip, for the planner and for the check of the finished reel (`reel_qa.check_play_framing`):
    `{'ball', 'seen', 'road', 'hits', 'stirs', 'flights', 'far_hits', 'theirs', 'asks', 'maybe', 'afar', 'lost', 'glimpses'}`. `ball`: its x where it is seen, with the short gaps (`_ball_wish`), `seen`: without them, `road`: where it is worked out
    (`ball_road`) and not seen, all nan elsewhere; `hits`: of `near_hits` and of `ball_road`; `stirs`: the hits of flights on a body;
    `flights`: those of our ball in play: not on a body (`split_riders`), not still (`_stands_still`) and not of the next court (`_not_ours`); `theirs`: the sounds of a far player that a near wrist claimed (`near_hits`);
    `asks`, `maybe`: the near players to look at at each heard hit that is not in `hits` (`_asked`); `afar`: the sounds that the far side made; `lost`: the frames of the heard hits by somebody who is not in the picture, with no fresh sign at which side they are (`_fresh_side`): they are not in `hits`; `glimpses`: the short ways that gave the ball a place (`SHORT_POINTS`).
    `strong`: of `strong_flights`: more points for the flights, and a place of the ball where it has none.
    `flights`: after `filter_body_flights`; `raw_flights`: before it; `serve`: the frame of the serve, which can be `SERVE_LATE_S` late. All in the columns of a picture `W` wide. Pure."""
    boxes, heard = _clean_boxes(track_frames), _clean_heard(heard)
    kept = {id(q) for q in flights or []}
    stirred = _clean_flights([q for q in raw_flights or [] if id(q) not in kept])
    when = dict(far={int(k) for k in far or ()}, t0=t0, bt0=bt0, fps=fps, bfps=bfps)
    free, ride = split_riders(_clean_flights(flights), boxes, **when)
    side = _far_side(boxes, {int(k) for k in far or ()})
    still = [fl for fl in free if side and _stands_still(fl, side[1], bfps)]
    sure = _sure_ways(_clean_flights(strong), boxes, when['far'], t0, bt0, fps, bfps)
    sure = [way for way in sure if _seen_firmly(way) or not _next_door(way, serve, t0, bt0, fps, bfps)]
    short, sure = [way for way in sure if way.get('short')], [way for way in sure if not way.get('short')]
    firmly = [way for way in sure if _seen_firmly(way)]           # only these take a flight away, or keep one of the next court
    still += [fl for fl in free if _elsewhere(fl, firmly)]
    free = [fl for fl in free if fl['pts'] and not any(fl is q for q in still)]
    other = _not_ours(free, firmly, serve, t0, bt0, fps, bfps)
    still, free = still + other, [fl for fl in free if not any(fl is q for q in other)]
    seen = None if ball is None else _off_riders(_clean_ball(ball, len(boxes)), free, ride + still, t0, bt0, fps, bfps)
    if sure:
        free = _with_strong(free, sure, bfps)
        seen = np.full(len(boxes), np.nan) if seen is None else seen
        firm = _sure_ways([{**way, 'pts': [p for p in way['pts'] if way['firm'][0] <= p[0] <= way['firm'][1]]} if 'firm' in way else way for way in firmly], boxes, when['far'], t0, bt0, fps, bfps)
        for fl in free:
            if not firm and not any(_in_common(fl, way) >= 2 for way in sure):
                continue                        # a long way that is seen weakly says where the ball is, but not that another flight is the ball
            at = (float(bt0) + np.array([p[0] for p in fl['pts']], float) / float(bfps) - float(t0)) * float(fps)
            qs = np.arange(max(0, math.ceil(at[0] - 0.5)), min(len(seen) - 1, math.floor(at[-1] + 0.5)) + 1)
            blank = qs[np.isnan(seen[qs])]
            seen[blank] = np.interp(blank, at, [p[1] for p in fl['pts']])
    theirs = {}
    hits = near_hits([fl for fl in free if not fl.get('away')], boxes, heard=heard, ball=seen, last=last, theirs=theirs, **when)
    stirs = near_hits(stirred + ride, boxes, last=last, **when)
    clean = clean_ball_track(seen, fps=fps, min_run=2, max_tele_spd=1e9, edge_lo=SIDE_CUT, edge_hi=W - SIDE_CUT) if seen is not None else np.full(len(boxes), np.nan)
    wish = _ball_wish(clean, fps)
    sounds = [q for q, speeds in sorted(heard.items()) if q not in theirs and not _far_swings(speeds, when['far'])]
    outside = lambda hits, road: unseen_hits(heard, boxes, hits, np.where(np.isnan(wish), road, wish), far, fps, last, clean)
    first = 0 if serve is None else serve - SERVE_LATE_S * fps
    turns = side_turns(_ball_ways(free, t0, bt0, fps, bfps, first), boxes, hits, far, fps, last, [q / fps for q in sorted(heard)])
    turns = [t for t in turns if serve is None or (t['out'] if t['back'] is None else t['back']) * fps >= serve]           # before the serve nobody plays the ball
    for t in turns:                             # no straight line between two sightings when the ball went to the side between them
        if t['before'] is not None and t['after'] is not None:
            wish[max(0, int(math.floor(t['before'] * fps)) + 1):max(0, int(math.ceil(t['after'] * fps)))] = np.nan
    wish = np.where(np.isnan(wish), clean, wish)
    road, hits = ball_road(free, boxes, hits, sounds=sounds, last=last, first=first, unseen=outside, ball=clean, turns=turns, **when)
    road[~np.isnan(wish)] = np.nan
    lost, hits = [h['f'] for h in hits if h.get('lost')], [h for h in hits if not h.get('lost')]
    glimpses = []
    for way in short:                           # it fills a time at which nothing else says where the ball is
        at = (float(bt0) + np.array([p[0] for p in way['pts']], float) / float(bfps) - float(t0)) * float(fps)
        qs = np.arange(max(0, math.ceil(at[0] - 0.5)), min(len(wish) - 1, math.floor(at[-1] + 0.5)) + 1)
        if len(qs) and np.isnan(wish[qs]).all() and (last is None or qs[0] <= last):
            wish[qs] = clean[qs] = np.interp(qs, at, [p[1] for p in way['pts']])
            road[qs] = np.nan
            glimpses.append(way)
    asks, maybe = _asked(heard, boxes, hits, np.where(np.isnan(wish), road, wish), theirs, {int(k) for k in far or ()}, fps, last, free, t0, bt0, bfps)
    # a sound of the far side: the ball is there, or a far wrist is the fastest and swings, and no near one does
    fastest = lambda speeds, away: max((v for k, v in speeds.items() if (k in when['far']) == away), default=0.0)
    afar = {q for q, speeds in heard.items() if q in theirs or 0 <= q < len(boxes) and _afar(q, [k for k, v in speeds.items() if k not in when['far'] and k in boxes[q] and v >= SWING], boxes, free, side, t0, bt0, fps, bfps, HIT_BALL_S)
            or 0 <= q < len(boxes) and _theirs_last(q, speeds, when['far'], boxes, free, side, t0, bt0, fps, bfps)
            or fastest(speeds, True) >= FAR_SWING * SWING and fastest(speeds, False) < SWING}
    return {'ball': wish, 'seen': clean, 'road': road, 'hits': hits, 'stirs': stirs, 'flights': free, 'far_hits': far_hits(free, boxes, heard=heard, last=last, **when), 'theirs': theirs, 'asks': asks, 'maybe': maybe, 'afar': afar, 'lost': lost, 'glimpses': glimpses}


def far_hits(flights, track_frames, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0, heard=None, last=None, back=False):
    """The hits of the far players that the files show, `[(frame, player), ...]`: a heard one with a clear far swing (`_far_swings`), and the start and each
    hard turn of a flight beside a far player (`FAR_REACH`). For the window only: they prove nothing about a near player.
    `back`: only the starts of flights that come to the near side at once, down in the picture over the first `TURN_S`: a turn can be a bounce, and a ball that goes up can be on its way there. Pure."""
    boxes, far, fps = _clean_boxes(track_frames), {int(k) for k in far or ()}, float(fps)
    side, last = _far_side(boxes, far), len(boxes) - 1 if last is None else min(int(last), len(boxes) - 1)
    if not side:
        return []
    signs = []
    for q, speeds in _clean_heard(heard).items():
        if 0 <= q <= last and _far_swings(speeds, far):
            signs.append((q, max((k for k in speeds if k in far), key=lambda k: speeds[k])))
    for fl in flights or []:
        pts = fl['pts']
        if len(pts) < 4 or (back and pts[min(len(pts) - 1, max(3, int(round(TURN_S * float(bfps)))))][2] <= pts[0][2]):
            continue
        for k in {0} if back else {0, *flight_turns(pts, bfps)}:
            q = int(round((float(bt0) + float(pts[k][0]) / float(bfps) - float(t0)) * fps))
            off = lambda b: max(b[0] - pts[k][1], pts[k][1] - b[2], b[1] - pts[k][2], pts[k][2] - b[3])
            near = min(((off(b), p) for p, b in boxes[q].items() if p in far), default=None) if 0 <= q <= last else None
            if near and near[0] <= FAR_REACH * side[1]:
                signs.append((q, near[1]))
    out = []
    for q, pid in sorted(signs):
        if pid in boxes[q] and not any(p == pid and q - f <= HIT_SAME_S * fps for f, p in out):
            out.append((q, pid))
    return out


def _on_the_way(u, x0, x1, depth):
    """The column of a ball at the share `u` of its way from the far side (`x0`) to the near side (`x1`).

    The near side is `depth` times nearer to the camera, so the same step on the court is `depth` times wider in the
    picture there: column over distance, not the column, goes evenly. Pure."""
    u = np.clip(u, 0.0, 1.0)
    return ((1.0 - u) * x0 + u / depth * x1) / ((1.0 - u) + u / depth)


def _heading(pts, t_hit, depth):
    """Where a ball that comes from the far side is at the time `t_hit`: `(x, x0, t0)`, from the points `(t, x)` since the far
    hit. It can be far outside the picture. Pure."""
    t0, x0 = pts[0]
    way = [((t - t0) / (t_hit - t0), x) for t, x in pts[1:]]
    # x * ((1 - u) + u / depth) = (1 - u) * x0 + u / depth * x1: the least squares answer for x1
    top = sum((x * ((1.0 - u) + u / depth) - (1.0 - u) * x0) * u / depth for u, x in way)
    return top / max(sum((u / depth) ** 2 for u, _ in way), 1e-9), x0, t0


def _far_side_serves(flights, track_frames, far, serve, t0=0.0, bt0=0.0, fps=30.0, bfps=30.0):
    """Does the ball say that the far side serves? The first flight that begins round the serve (from `SERVE_LATE_S` before the
    frame `serve` to 0.3 s after it) begins at the far side and comes near. A near server's ball begins at the near side. Pure."""
    side = _far_side(track_frames, {int(k) for k in far or ()})
    when = lambda p: float(bt0) + p[0] / float(bfps) - float(t0) - serve / float(fps)
    first = min((fl['pts'] for fl in flights if len(fl['pts']) >= 4 and -SERVE_LATE_S <= when(fl['pts'][0]) <= 0.3), key=lambda p: p[0][0], default=None)
    if not side or not first:
        return False
    feet, high = side
    return first[0][2] <= feet + 0.3 * high and first[-1][2] >= max(first[0][2] + 0.2 * high, feet - 0.2 * high)


def _grows(way, height):
    """Does a ball on the way `[(second, x, y), ...]` come to the camera at the height of the net or higher? It never gets low in
    the picture then, and a high ball even goes up in it, but its way sideways gets `ROAD_GROWS` times faster, up to `ROAD_FAST` far body heights a second. Up and
    down says nothing: each ball falls faster and faster. Pure."""
    t, x = np.array([p[:2] for p in way], float).T
    if t[-1] - t[0] < ROAD_SEEN_S:
        return False
    a, b = int(np.searchsorted(t, t[0] + TURN_S - 1e-6)), int(np.searchsorted(t, t[-1] - TURN_S + 1e-6, 'right')) - 1
    first, end = (x[a] - x[0]) / (t[a] - t[0]), (x[-1] - x[b]) / (t[-1] - t[b])
    return abs(end) >= ROAD_FAST * height and abs(end) >= ROAD_GROWS * abs(first) and first * end >= 0.0


def _ball_ways(flights, t0, bt0, fps, bfps, first=0):
    """The sightings of the ball in the order of time: `[[(second, x, y), ...], ...]`, each flight cut at its hard turns. Not those that start before the frame `first`. Pure."""
    ways = []
    for fl in flights or []:
        pts = [((float(bt0) + p[0] / float(bfps) - float(t0)), p[1], p[2]) for p in fl['pts']]
        if len(pts) >= 4 and pts[0][0] * float(fps) >= first:
            cuts = [0, *flight_turns(fl['pts'], bfps), len(pts) - 1]
            ways += [pts[a:b + 1] for a, b in zip(cuts[:-1], cuts[1:]) if b - a >= 3]
    return sorted(ways, key=lambda w: w[0][0])


def _side_speed(way, end=True):
    """The columns a second of a way `[(second, x, y), ...]` over its last (or first) `TURN_S`. Pure."""
    p = [v for v in way if (way[-1][0] - v[0] if end else v[0] - way[0][0]) <= TURN_S + 1e-6]
    p = p if len(p) > 1 else way[-2:] if end else way[:2]
    return (p[-1][1] - p[0][1]) / max(1e-6, p[-1][0] - p[0][0])


def side_turns(ways, track_frames, hits, far=(), fps=30.0, last=None, sounds=()):
    """Where the ball went over a side of the picture, or came back from one, between two sightings that follow each other: `[{'side', 'a', 'b', 'out', 'back', 'va', 'vb', 'xa', 'xb'}, ...]`.

    The files have no ball near the camera and at the sides, and no box of a player outside the picture. But the ball says it: the last sighting flies to the side so fast that
    it is there in `SIDE_REACH_S` (`out`), or the next one comes from there (`back`). All times in seconds; `a`, `b`: the last sighting before and the first one after (None when that one says nothing about the side);
    `before`, `after`: the same two, whatever they say; `goes`: the last one flew to that side, near enough to be there soon or not.
    Not when a near player who is tracked stands on that way: the ball flies to them, and it is their hit. Nor when a hit with the ball at the racket ends or begins the sighting,
    or a sound does while the ball is still well inside the picture (`sounds`, in seconds): it was struck there. Pure."""
    boxes, far, fps, out = _clean_boxes(track_frames), {int(k) for k in far or ()}, float(fps), []
    last = len(boxes) - 1 if last is None else min(int(last), len(boxes) - 1)
    hit_at = lambda t: any(h['ball'] is not None and abs(h['f'] / fps - t) <= TURN_S for h in hits or [])

    def reach(way, end):
        """`(side, seconds, speed)` of this end of a way, or None."""
        t, x = way[-1 if end else 0][:2]
        v = _side_speed(way, end) * (1.0 if end else -1.0)         # as it goes away from the sighting, in time or back in time
        side = float(W) if v > 0.0 else 0.0
        q = int(round(t * fps))
        if abs(v) < 1.0 or (side - x) / v > SIDE_REACH_S or hit_at(t) or not 0 <= q <= last:
            return None
        if not end and (side - x) / v > TURN_S and any(abs(t - u) <= HIT_BALL_S for u in sounds):
            return None
        if any(k not in far and min(x, side) < b[2] and b[0] < max(x, side) for k, b in boxes[q].items()):
            return None
        return side, max(0.0, (side - x) / v), v

    for a, b in zip([None, *ways], [*ways, None]):
        gap = b[0][0] - a[-1][0] if a and b else math.inf
        goes, comes = a and reach(a, True), b and reach(b, False)
        if gap <= SURE_GAP_S and not (goes and comes and goes[0] == comes[0]):          # no time to be away, but it can turn at the side
            continue
        for side in (0.0, float(W)):
            g, c = goes if goes and goes[0] == side and goes[1] < gap else None, comes if comes and comes[0] == side and comes[1] < gap else None
            if g and c and g[1] + c[1] > gap:           # it turned before the side: where the two ways meet
                t = min(max((b[0][1] - a[-1][1] + g[2] * a[-1][0] + c[2] * b[0][0]) / (g[2] + c[2]), a[-1][0]), b[0][0])
                g, c = (side, t - a[-1][0], g[2]), (side, b[0][0] - t, c[2])
            if g or c:
                out.append({'side': side, 'a': a[-1][0] if g else None, 'b': b[0][0] if c else None, 'out': a[-1][0] + g[1] if g else None, 'back': b[0][0] - c[1] if c else None,
                            'va': g[2] if g else None, 'vb': -c[2] if c else None, 'xa': a[-1][1] if g else None, 'xb': b[0][1] if c else None, 'before': a[-1][0] if a else None, 'after': b[0][0] if b else None,
                            'goes': bool(a) and _side_speed(a) * (1.0 if side else -1.0) >= TURN_SPEED})
    return out


def _fresh_side(boxes, q, side, far, fps):
    """Did the track of a near player end at this side of the picture, at most `SIDE_FRESH_S` before the frame `q`? Then that player is still there. Longer ago they can be anywhere. Pure."""
    for k in {k for m in boxes[max(0, q - int(SIDE_FRESH_S * fps)):q] for k in m if k not in far and k not in boxes[q]}:
        at = next(j for j in range(q - 1, -1, -1) if k in boxes[j])
        if _side_of(boxes[at][k], RUN_BACK) == side:
            return True
    return False


def _goes_over(hit, ways, fps):
    """Does the last sighting before a hit outside the picture (`beside_film`) go over that side before the hit, at the speed that was seen last? Pure."""
    t = hit['f'] / fps
    w = next((w for w in reversed(ways) if w[-1][0] <= t + 1.0 / fps), None)
    x = None if w is None else w[-1][1] + _side_speed(w) * (t - w[-1][0])
    return x is not None and (x <= SIDE_CUT if hit['way'] <= 0.0 else x >= W - SIDE_CUT)


def _hit_outside(turn, hits, boxes, sounds, far, fps, last):
    """The hits, with the one that a turn of the ball beyond the side of the picture (`side_turns`) shows. A near player is missing then: fewer than two are in the picture, and nobody
    is on the ball's way. When the ball came back somebody hit it there: at the last sound before that, else at the moment when it came in. That is the hit, and one that was only worked out
    between the two sightings is not. When it only went away a hit that was worked out there without a player is of somebody outside. `turn`, `a`, `b` of the hit: the turn, and the frames in which the window
    stands at that side; `wait`: from there on nobody knows where the ball is before it comes back from that side, and the window goes there in time. With both near players in the picture it was the glass: no hit. Pure."""
    t0 = turn['before'] if turn['a'] is None else turn['a']
    t1 = turn['after'] if turn['b'] is None else turn['b']
    inside = [h for h in hits if (turn['back'] - SIDE_REACH_S if t0 is None else t0) - TURN_S <= h['f'] / fps <= (turn['out'] + CROSS_LEAST_S if t1 is None else t1) + TURN_S]
    worked = [h for h in inside if h.get('road')]
    proved = lambda h: not h.get('road') and (h['ball'] is not None or max(h['lo'] - turn['side'], turn['side'] - h['hi']) <= SWING_BALL)
    if any(proved(h) for h in inside):          # it stays as it is; a wrist that moved far from that side proves nothing
        return hits
    heard = lambda h: any(abs(v - h['f'] / fps) <= 1.0 / fps for v in sounds)
    here = [h for h in worked if h['pid'] is None and heard(h)]
    if turn['b'] is not None:
        first = max(turn['back'] - SIDE_REACH_S, -math.inf if turn['out'] is None else turn['out'], -math.inf if t0 is None else t0)
        f = here[-1]['f'] if here else int(round(max([v for v in sounds if first <= v <= turn['b']], default=turn['back']) * fps))
    elif here or [h for h in worked if h['pid'] is None]:
        f = (here or [h for h in worked if h['pid'] is None])[-1]['f']
    else:
        return hits
    f = min(max(f, 0), last)
    if _near_here(boxes[f], far) >= 2:
        return hits
    wait = max(f - AHEAD_S * fps, 0.0 if turn['before'] is None else turn['before'] * fps)
    a = turn['a'] * fps if turn['a'] is not None else max(wait, turn['before'] * fps) if turn['goes'] else f - 0.3 * fps
    b = turn['b'] * fps if turn['b'] is not None else f + 0.3 * fps
    lo = 0.0 if turn['side'] == 0.0 else W - EDGE_ROOM
    new = {'f': f, 'pid': None, 'lo': lo, 'hi': lo + EDGE_ROOM, 'ball': None, 'w': W_UNSEEN, 'road': True, 'way': turn['side'], 'turn': turn, 'a': max(0, int(round(a))), 'b': min(last, int(round(b))),
           'wait': max(0, int(round(min(a, wait))))}
    return [h for h in hits if not any(h is g for g in worked)] + [new]


def ball_road(flights, track_frames, hits, far=(), t0=0.0, bt0=0.0, fps=30.0, bfps=30.0, sounds=(), last=None, first=0, unseen=None, ball=None, turns=()):
    """What can be worked out between two sightings of the ball: `(road, hits)`.

    The ball is seen in a third to a half of a rally. It is lost most often where it matters most: near the camera and at the
    sides. But a flight that leaves the far side and comes down past the far players' feet must be played by a near player,
    and its points say where. So for each such flight (`incoming`) this looks for the near hit that ends it:
      - a hit of `hits` in the time that a ball needs (`CROSS_LEAST_S` to `CROSS_MOST_S` after the far hit);
      - else a hit is worked out: at the first time in `sounds` (frames of heard hits) in that time, else `CROSS_S` after the
        far hit (a sound while the ball is well inside the picture, where no near player stands, is its bounce), at the place where the flight goes (`_heading`). It belongs to the near player who stands there; when
        nobody is seen there, to somebody who is not tracked: `pid` is None and `lo`, `hi` are the columns there. When the ball leaves the picture and both near
        players are in it (`_near_here`), nobody is outside: the hit belongs to the one who is closest to that side. A ball that stays in the picture and goes past both of them, or
        that was seen past the box of that player already, is a winner: its place counts, not theirs (`past`: True when it goes on to the side of the picture).
        A ball that leaves the picture is played outside it (`beside_film`), but not when it is SEEN in the picture at that moment (`ball`: its places): there the hit is. Nor when the one near
        player who is not tracked was seen last inside the picture (`_last_seen`): their track has a gap, and the hit is where they were.
      - a hit that only a wrist shows, at the other side of the picture than where the ball goes, is no hit.
    A flight that never gets past those feet counts too when it gets faster and faster sideways (`_grows`): a ball at the height of the
    net, or a high one. While it still goes up only a time in `sounds` makes a hit of it: the time that it needs is not known.
    A flight that is seen for less than `ROAD_SEEN_S` does neither: a few columns of error at the far side are half a picture near
    the camera, and a ball that dies at the net or comes back from the side glass starts in the same way. Then a heard hit stays.
    But a short one that comes down deep into the near court (`ROAD_DEEP`) is sure.
    `road` is the ball's x for the frames in which it is not seen but on such a way: from the flight to the hit, and from a
    near hit to the next sighting (at most `ROAD_GAP_S`); else nan. On the way to and from a player outside the film (`beside_film`) it is nan where the ball is outside too. A flight that starts before the frame `first` is no play yet. The hits that are worked
    out have `road`: True, and `way`: the place of the ball at that moment, which can be outside the picture.
    `unseen(hits, road)`: more hits (`unseen_hits`), asked when the ways TO the near side are known and before the ways back are drawn: a way back is only
    a line from the last known hit to the next sighting, so it is no reason against a hit between the two. It starts at that hit then. Pure."""
    boxes = _clean_boxes(track_frames)
    n, far = len(boxes), {int(k) for k in far or ()}
    road, hits = np.full(n, np.nan), [dict(h) for h in hits or []]
    last = n - 1 if last is None else min(int(last), n - 1)
    side = _far_side(boxes, far)
    close = [b for m in boxes for k, b in m.items() if k not in far]
    if not side or not close:
        return road, sorted(hits + (unseen(hits, road) if unseen else []), key=lambda h: h['f'])
    feet, high = side
    depth = float(np.clip(_whole([b[3] - b[1] for b in close]) / max(high, 1.0), 2.0, 10.0))
    fps, bfps = float(fps), float(bfps)
    ways = _ball_ways(flights, t0, bt0, fps, bfps, first)
    sounds = sorted(float(q) / fps for q in sounds or ())

    def fill(ta, tb, x_of, leaves=False):
        for q in range(max(0, int(math.ceil(ta * fps))), min(last, int(math.floor(tb * fps))) + 1):
            x = float(x_of(q / fps))
            road[q] = math.nan if leaves and not 0.0 < x < W else min(float(W), max(0.0, x))

    def where(h):
        return h['ball'] if h['ball'] is not None else h['way'] if h.get('road') else 0.5 * (h['lo'] + h['hi'])

    def beside(q, x):
        """The near player who can play a ball at the column `x`, or None."""
        here = [(abs(0.5 * (b[0] + b[2]) - x) / (b[2] - b[0]), p) for p, b in boxes[q].items() if p not in far]
        return min(here)[1] if here and min(here)[0] < HIT_REACH else None

    def heading(pts, w, t):
        """Where the ball is at the time `t`: `_heading`, but a ball that turned to the other side at its bounce goes on as it was seen last (`w`)."""
        x, v = _heading(pts, t, depth)[0], _side_speed(w)
        return w[-1][1] + v * (t - w[-1][0]) if len(pts) > len(w) and abs(v) >= TURN_SPEED and (x - w[-1][1]) * v < 0.0 else x

    def bounces(pts, w, t):
        """Is the sound at the time `t` a bounce? The ball is well inside the picture then, and nobody stands there."""
        x, q = heading(pts, w, t), int(round(t * fps))
        return EDGE_ROOM < x < W - EDGE_ROOM and 0 <= q < n and beside(q, x) is None

    since, rises = None, False                  # the points (t, x) since the far hit, of a ball that comes near
    for k, w in enumerate(ways):
        (ta, xa, ya), (tb, xb, yb) = w[0], w[-1]
        if since is not None and ta - since[-1][0] <= SEEN_AGAIN_S and abs(xa - since[-1][1]) <= ROAD_NEXT and ya > feet:
            since, rises = since + [(t, x) for t, x, _ in w], False           # the same ball, seen again on its way (or after its bounce)
        elif (ya <= feet + 0.3 * high and ((yb >= ya + 0.2 * high and w[-1][2] > w[-3][2]) or _grows(w, high))
              and not any(h['ball'] is not None and abs(h['f'] / fps - ta) <= 0.2 for h in hits)):      # a near player at the net hits it high in the picture too; a wrist alone does not say so
            since, rises = [(t, x) for t, x, _ in w], yb < ya + 0.2 * high or w[-1][2] <= w[-3][2]
        else:
            since = None
        if since is None or tb * fps > last or (yb < feet - 0.2 * high and not _grows(w, high)):
            continue
        start = since[0][0]
        nxt = ways[k + 1][0] if k + 1 < len(ways) else None
        if nxt is not None and nxt[0] - tb <= SEEN_AGAIN_S and abs(nxt[1] - xb) <= ROAD_NEXT and nxt[2] > feet:
            continue                            # the next sighting is the same ball
        soon, end = max(tb - 0.1, start + CROSS_LEAST_S), start + CROSS_MOST_S
        if nxt is not None and nxt[2] <= feet + 0.3 * high:
            end = min(end, nxt[0] - 0.3)        # it is on the far side again: the near hit was before that
        end = max(end, tb)
        found = next((h for h in hits if tb - 0.2 <= h['f'] / fps <= end + 0.2), None)
        t_hit = next((t for t in sounds if soon <= t <= end and not bounces(since, w, max(t, tb + 1.0 / fps))), None)
        heard = t_hit is not None
        t_hit = min(max(start + CROSS_S, tb + 0.1), end + 0.1) if t_hit is None else max(t_hit, tb + 1.0 / fps)
        sure = (tb - start >= ROAD_SEEN_S or yb >= feet + ROAD_DEEP * high) and (heard or not rises)       # when a ball that still goes up is played, only a sound can say
        if sure and found is not None and found['ball'] is None:
            goes = min(float(W), max(0.0, heading(since, w, max(found['f'] / fps, tb + 1.0 / fps))))
            off = lambda x: max(found['lo'] - x, x - found['hi'])
            # a clear swing counts for more than where the ball goes, but not when the ball was seen over there already
            if off(goes) > 2.0 * SWING_BALL and (found['w'] < W_HIT or off(xb) > 2.0 * SWING_BALL):
                hits.remove(found)
                found = None
        if found is None and not sure:
            continue
        if found is None:
            way = min(2.0 * W, max(-1.0 * W, heading(since, w, t_hit)))
            goes = min(float(W), max(0.0, way))
            q = int(round(t_hit * fps))
            if not 0 <= q <= last:
                continue
            pid, past = beside(q, goes), False
            if pid is None and not 0.0 < way < W and _near_here(boxes[q], far) >= 2:          # it leaves the picture, and nobody is outside: the one who is closest to that side
                closest = min((k for k in boxes[q] if k not in far), key=lambda k: max(boxes[q][k][0] - goes, goes - boxes[q][k][2]))
                a, b = boxes[q][closest][0], boxes[q][closest][2]
                past = xb > b if way > 0.0 else xb < a          # ... but not a ball that was seen past them already: nobody plays a ball that flies away behind them
                if not past:
                    pid, way = closest, min(max(goes, a), b)
                    goes = way
            elif pid is None and not 0.0 < way < W:
                at, lost = _ball_at(ball, q, fps), [w[0] for w in _last_seen(boxes, q, far, fps)]
                if at is not None:
                    way = goes = at
                elif len(lost) == 1 and _side_of(lost[0]) is None and not any(_same_place(lost[0], v) for k, v in boxes[q].items() if k not in far):       # nobody took their place: a new number for the same person
                    way = goes = 0.5 * (lost[0][0] + lost[0][2])
            elif pid is None and _near_here(boxes[q], far) >= 2:           # both near players are tracked, so nobody else can play it: the next one on its way
                v = _side_speed(w)
                ahead = [(abs(0.5 * (b[0] + b[2]) - xb), k) for k, b in boxes[q].items() if k not in far and (0.5 * (b[0] + b[2]) - xb) * v > 0.0]
                if ahead and abs(v) >= TURN_SPEED:
                    pid = min(ahead)[1]
                    goes = way = min(max(goes, boxes[q][pid][0]), boxes[q][pid][2])
            lo, hi = (boxes[q][pid][0], boxes[q][pid][2]) if pid is not None else (goes - 0.5 * EDGE_ROOM, goes + 0.5 * EDGE_ROOM)
            if pid is None:                     # the whole of these columns, also at the side of the picture
                lo = min(max(0.0, lo), W - EDGE_ROOM)
                hi = lo + EDGE_ROOM
            found = {'f': q, 'pid': pid, 'lo': max(0.0, lo), 'hi': min(float(W), hi), 'ball': None, 'w': W_UNSEEN, 'road': True, 'way': way, **({'past': True} if past else {})}
            hits.append(found)
        th, x1, x0 = found['f'] / fps, where(found), since[0][1]
        to = found['way'] if found.get('road') else found['ball'] if found['ball'] is not None else min(float(W), max(0.0, heading(since, w, max(found['f'] / fps, tb + 1.0 / fps))))
        if sure and found['pid'] is not None and max(found['lo'] - to, to - found['hi']) <= 2.0 * SWING_BALL:          # the ball flies to this player, from its last turn to the sighting of its way back
            found['hold'] = (max(0, int(round(ta * fps))), min(last, int(round((min(nxt[0], th + 0.3) if nxt is not None and nxt[0] > th else th + 0.3) * fps))))
        if th > tb:
            # nothing stops a ball in the air: it goes on as it was seen last, also out of the picture, when there is time before the hit
            t1, x1b = since[-2]
            go = GOES_ON_S if th - tb > 2.0 * GOES_ON_S else 0.0
            speed = (xb - x1b) / (tb - t1)
            far_on = lambda t: np.clip(xb + speed * (t - tb), 0.0, W)
            if go:
                fill(tb, tb + go, far_on, beside_film(found))
            ts, xs = tb + go, float(far_on(tb + go)) if go else xb
            rest = xs - _on_the_way((ts - start) / (th - start), x0, x1, depth)         # the way starts where the ball was seen last
            fill(ts, th, lambda t: _on_the_way((t - start) / (th - start), x0, x1, depth) + rest * (th - t) / (th - ts), beside_film(found))
    for turn in turns or ():
        hits = _hit_outside(turn, hits, boxes, sounds, far, fps, last)
        t = [turn[k] for k in ('a', 'out', 'back', 'b')]
        beyond = any(beside_film(h) and h.get('turn') is turn for h in hits)
        for q in range(max(0, int(math.floor((turn['before'] or 0.0) * fps)) + 1), min(last + 1, int(math.ceil((turn['after'] if turn['after'] is not None else t[1] + 0.3) * fps)))):
            v = q / fps
            if t[0] is not None and t[0] < v <= t[1]:
                road[q] = turn['xa'] + turn['va'] * (v - t[0])
            elif t[2] is not None and t[2] <= v < t[3]:
                road[q] = turn['xb'] - turn['vb'] * (t[3] - v)
            elif (t[1] is not None and t[1] < v < (t[2] if t[2] is not None else t[1] + 0.3)):
                road[q] = math.nan if beyond else turn['side']
            elif t[2] is not None and t[2] - 0.3 < v < t[2]:
                road[q] = math.nan
            if not np.isnan(road[q]):
                road[q] = min(float(W), max(0.0, road[q]))
    gone = [h for h in hits if beside_film(h)]
    # The ball went over the side: no other near player hits it so soon after that with nothing but a wrist to say so (`NEAR_APART_S`)
    hits = [h for h in hits if h['ball'] is not None or h.get('road') or not any(0 < h['f'] - g['f'] < NEAR_APART_S * fps and (g.get('turn') or _goes_over(g, ways, fps)) for g in gone)]
    hits = sorted(hits + (unseen(hits, road) if unseen else []), key=lambda h: h['f'])
    for a, h in enumerate(hits):
        if h.get('turn') and h['turn']['b'] is not None:
            continue                            # its way back is worked out already
        th = h['f'] / fps
        nxt = next((w for w in ways if w[0][0] >= th - 0.1), None)
        then = hits[a + 1]['f'] / fps if a + 1 < len(hits) else math.inf
        if nxt is None or not 0.1 < nxt[0][0] - th <= ROAD_GAP_S or nxt[0][0] >= then:
            continue
        tb, xb, yb = nxt[0]
        x1 = where(h)
        # to the far side the ball is seen from near to far; a sighting on the near side is a short way at one distance
        to_far = yb <= feet + 0.3 * high
        fill(th, tb, lambda t: _on_the_way((tb - t) / (tb - th), xb, x1, depth) if to_far else x1 + (xb - x1) * (t - th) / (tb - th), beside_film(h))
    return road, hits


def _ball_wish(ball, fps):
    """The ball's x for the frames where the window should have it: seen, a gap of 0.5 s or less (a straight line, not faster than `BRIDGE_SPEED`), or a
    gap of 2 s or less in which the ball left the picture and came back at the same side (it stays there). Pure."""
    b = np.asarray(ball, float).copy()
    ok = np.nonzero(~np.isnan(b))[0]
    for i, j in zip(ok[:-1], ok[1:]):
        same_side = (b[i] < 300.0 and b[j] < 300.0) or (b[i] > W - 300.0 and b[j] > W - 300.0)
        if 1 < j - i <= (2.0 if same_side else 0.5) * fps and abs(b[j] - b[i]) * fps <= BRIDGE_SPEED * (j - i):
            b[i:j + 1] = np.interp(np.arange(i, j + 1), [i, j], [b[i], b[j]])
    return b


def _hitter_ahead(hits, n, fps):
    """For each frame the near hit that comes next (from `AHEAD_S` before it, and 0.4 s after the hit before it), or the last one within 1 s, or None. Pure."""
    who = [None] * n
    for a, h in enumerate(hits):
        start = max(h['f'] - int(round(AHEAD_S * fps)), hits[a - 1]['f'] + int(round(0.4 * fps)) if a else 0)
        for q in range(max(0, start), min(n, h['f'] + 1)):
            who[q] = h
        stop = hits[a + 1]['f'] if a + 1 < len(hits) else h['f'] + int(round(1.0 * fps))
        for q in range(h['f'], min(n, h['f'] + int(round(0.4 * fps)) + 1 if a + 1 < len(hits) else stop + 1, stop + 1)):
            who[q] = h
    return who


def _served_near(hits, serve_frame, fps):
    """The near hit that was the serve, or None: the last one with the ball at the racket, from `SERVE_LATE_S` before the job's serve to 0.1 s after it. Pure."""
    who = [h for h in hits if h['pid'] is not None and h['ball'] is not None and -SERVE_LATE_S <= (h['f'] - serve_frame) / fps <= 0.1]
    return who[-1] if who else None


def _keeps_serve(server, near, hit, flights, t0=0.0, bt0=0.0, fps=30.0, bfps=30.0):
    """Does the far `server` keep the serve, although the player `near` (their record at the serve) hit the ball at about that time (`hit`, of `_served_near`)?
    The job's time of the serve can be so late that the hit is already the return. Yes, when the far wrist says so: it swings clearly (`FAR_SWING`), or the near one
    is not clearly faster (`SWING`, `SWING_LEAD`). And yes, when the ball was seen beside the far server (`FAR_REACH`) before that hit: only a ball that is seen there after it can come from the near side.
    And when a flight that comes near begins in front of the far server (`SERVE_FRONT`) before that hit, at most `CROSS_MOST_S`: an underhand serve is often seen first when it is on its way. The ball that a near server bounces begins near the camera. Pure."""
    a, b = server.get('wrist_spd') or 0.0, near.get('wrist_spd') or 0.0
    if a >= FAR_SWING * SWING or b < max(SWING, SWING_LEAD * a):
        return True
    v = server.get('box')
    if v is None:
        return False
    high = v[3] - v[1]
    early = lambda p: hit['f'] - (float(bt0) + p[0] / float(bfps) - float(t0)) * float(fps)                  # so many frames before that hit
    by = lambda p, room: v[0] - room <= p[1] <= v[2] + room and v[1] - room <= p[2] <= v[3] + room
    return any(early(p) > 0.0 and by(p, FAR_REACH * high) for fl in flights for p in fl['pts']) or any(
        0.0 < early(fl['pts'][0]) <= CROSS_MOST_S * float(fps) and by(fl['pts'][0], SERVE_FRONT * high) and fl['pts'][-1][2] >= fl['pts'][0][2] + SERVE_FRONT * high for fl in flights if len(fl['pts']) >= 4)


def _runs_out(track_frames, far, fps):
    """The frames in which a near player who RAN to a side is still seen there: `[(frame, player), ...]`.

    Somebody who comes `RUN_WAY` columns or more to the side in 0.7 s and touches it goes for the ball, and often plays
    it there with no sound and no ball in the files. This counts until the box is `RUN_BACK` columns inside again, or not
    seen for 0.3 s. A player who stands at the side, or who only drifts there, is not in the list. Pure."""
    out, before, there = [], {}, {}
    for q, boxes in enumerate(_clean_boxes(track_frames)):
        for pid, b in boxes.items():
            if int(pid) in far:
                continue
            lo, hi = max(0.0, float(b[0])), min(float(W), float(b[2]))
            x = 0.5 * (lo + hi)
            way = [(f, m) for f, m in before.get(pid, []) if q - f <= 0.7 * fps]
            before[pid] = way + [(q, x)]
            for side, gap in ((-1, lo), (1, W - hi)):
                if gap <= 5.0 and any(side * (x - m) >= RUN_WAY for _, m in way):
                    there[pid] = (q, side)
                elif pid in there and there[pid][1] == side:
                    if gap <= RUN_BACK and q - there[pid][0] <= 0.3 * fps:
                        there[pid] = (q, side)
                    else:
                        del there[pid]
            if pid in there:
                out.append((q, pid))
    return out


def _widest(view):
    """The widest window of a plan whose narrowest is `view` columns of 1920: a full-height crop keeps its width. Pure."""
    return max(view, PLAY_WIDE) if view >= 700.0 else view


def width_changes(vw, fps):
    """The changes of the size of the window that a viewer sees: `[(first frame, last frame), ...]`. One change goes in one direction, faster than
    `SIZE_SPEED`, for `SIZE_LEAST` columns or more; a rest shorter than `SIZE_REST_S` does not end it. Columns of a picture `W` wide. Pure."""
    w = np.asarray(vw, float)
    way = np.diff(w) * float(fps)
    sign = np.where(way > SIZE_SPEED, 1, np.where(way < -SIZE_SPEED, -1, 0))
    out = []
    for q in np.nonzero(sign)[0]:
        if out and out[-1][2] == sign[q] and q - out[-1][1] <= SIZE_REST_S * float(fps):
            out[-1][1] = q + 1
        else:
            out.append([q, q + 1, sign[q]])
    return [(int(a), int(b)) for a, b, _ in out if abs(w[b] - w[a]) >= SIZE_LEAST]


def _solve_play(n, wishes, fps, view, wide, until=None, note=None, size=0.0, still=None, slow=None):
    """The path (middle, width) with the least cost of the lost wishes, under the hard limits: one linear programme.
    `wishes`: `[(frame, lo, hi, weight), ...]`: columns lo..hi in the window at that frame. None when it has no answer,
    or not before the moment `until` (`time.monotonic`); `note['why']` then says which. `size`: the price of a column of change of the width.
    `still`: for each frame a price of a column of way, on top of `C_WAY`; the width has it too. `slow`: for each frame 0, or the speed (columns a second) over which a way costs `C_FAST` more a column."""
    import scipy.sparse as sp
    from scipy.optimize import linprog
    m = len(wishes)
    eye = sp.identity(n, format='csr')
    d1 = (eye[1:] - eye[:-1]).tocsr()
    d2 = (d1[1:] - d1[:-1]).tocsr()
    calm = np.zeros(n - 1) if still is None else np.asarray(still, float)[1:]
    more = n - 1 if (size > 0.0 or calm.any()) and wide > view else 0
    # the columns of the programme: middle (n), width (n), way (n - 1), change of speed (n - 2), what each wish loses (m), change of the width (n - 1, when it has a price)
    # ... and the way that is too fast, at the frames of `slow`
    fast = np.zeros(0, int) if slow is None else np.nonzero(slow[1:])[0]
    at = np.cumsum([0, n, n, n - 1, n - 2, m, more, len(fast)])
    rows, rhs = [], []

    def le(parts, limit, many):
        rows.append(sp.hstack([parts.get(k, sp.csr_matrix((many, at[k + 1] - at[k]))) for k in range(7)], format='csr'))
        rhs.append(np.broadcast_to(np.asarray(limit, float), many))

    for s in (1.0, -1.0):
        for side in (0.5, -0.5):
            le({0: s * d1, 1: s * side * d1}, PLAY_SPEED / fps, n - 1)
            le({0: s * d2, 1: s * side * d2}, PLAY_ACC / fps ** 2, n - 2)
        if wide > view:
            le({1: s * d1}, PLAY_ZOOM / fps, n - 1)
            le({1: s * d2}, PLAY_ZOOM_ACC / fps ** 2, n - 2)
        if more:
            le({1: s * d1, 5: -sp.identity(n - 1)}, 0.0, n - 1)
        le({0: s * d1, 2: -sp.identity(n - 1)}, 0.0, n - 1)
        if len(fast):
            le({0: s * d1[fast], 6: -sp.identity(len(fast))}, np.asarray(slow, float)[1:][fast] / fps, len(fast))
        le({0: s * d2, 3: -sp.identity(n - 2)}, 0.0, n - 2)
    le({0: -eye, 1: 0.5 * eye}, 0.0, n)
    le({0: eye, 1: 0.5 * eye}, float(W), n)
    if m:
        pick = eye[[int(w[0]) for w in wishes]]
        lose = -sp.identity(m)
        le({0: pick, 1: -0.5 * pick, 4: lose}, [w[1] for w in wishes], m)
        le({0: -pick, 1: -0.5 * pick, 4: lose}, [-w[2] for w in wishes], m)
    # a wish counts at each frame, so twice as many frames make it twice as dear; the way and the turns must grow with it
    rate = fps / REF_FPS
    cost = np.concatenate([np.zeros(n), np.full(n, C_WIDE), C_WAY * rate + calm, np.full(n - 2, C_TURN * rate ** 2), [w[3] for w in wishes], size * rate + calm if more else [], np.full(len(fast), C_FAST)])
    bounds = [(0.0, float(W))] * n + [(view, wide)] * n + [(0.0, None)] * (2 * n - 3 + m + more + len(fast))
    a_ub, b_ub = sp.vstack(rows, format='csr'), np.concatenate(rhs)
    left = None if until is None else until - time.monotonic()
    if left is not None and left <= 0.0:
        return _no_plan(note, 'the time for the plan was over')
    r = linprog(cost, A_ub=a_ub, b_ub=b_ub, bounds=bounds, method='highs', options={} if left is None else {'time_limit': left})
    if not r.success:
        return _no_plan(note, 'the time for the plan was over' if r.status == 1 else f'the solver has no answer ({r.message})')
    return r.x[:n], r.x[n:2 * n]


def play_window(ball, track_frames, hits, fps=30.0, view=920.0, far=(), serve_frame=None, server=None, stirs=(), last=None, wide=None,
                until=None, note=None, road=None, far_hits=(), asks=None, known=None, keep=None):
    """The left edge and the width of the window for each frame, `(vx, vw)`, or None when it cannot be planned.

    `ball`: the ball's x or nan; `track_frames`: the boxes of the players; `hits`: of `near_hits`; `server`: the record
    of `_select_server_record`; `stirs`: hits that are not sure (a "flight" on a body). The wishes, the dearest first:
      1. at a near hit (0.3 s before to 0.3 s after): the whole box of the hitter, and the ball's place;
      2. from the first frame to 0.5 s after the serve: the server, with room up to the serve;
      3. a near player who ran to a side of the picture, as long as the player is seen there (`_runs_out`), up to frame `last`
         (the end of the point: after it people only walk away), but not in the last `RUN_BEFORE_S` before a hit of another player;
      4. at a stir (0.1 s before and after): the whole box of that player;
      5. where the ball is seen, or its place is sure (`_ball_wish`): the ball;
         and, at the same price, where its place is worked out (`road`, of `ball_road`);
      6. at each frame: the near player who hits next; when no hit follows soon, the near player closest to the window;
      7. a little room round the server, the ball and the hitter;
      8. both near players, whole, at the frames where both fit in the widest window (else one stands half cut at its edge), and with
         them the ball, where its place is known: the ball goes before the partner who waits.
      9. a far player at their hit (`far_hits`), as dear as the ball: the window stands still when the far end is in it already; the middle of that player before all others when nobody knows where the ball is (`W_FAR_ONLY`).
    A hitter who is outside the film (`beside_film`) is in no window. It stands at that side of the film then, as dear as a hit, from the last sighting of the ball before it to the first one after it (`a`..`b` of the hit),
    and goes there before that when nobody knows where the ball is (`wait`, at `W_HOLD`); a partner alone in the picture does not hold it back.
    The near player to whom the ball flies is in the window until it is on its way back (`hold` of the hit, `W_HOLD`). When both do not fit that player goes first, but gives up to a quarter when that is enough for the ball.
    `asks`: the near players who swing at a hit that is heard and not known (`_asked`), `{frame: players}`: the whole box, as dear as a hit that only the wrist shows (two of them: half as dear each).
    A ball that is seen from 0.3 s before that hit to 0.1 s after it has its room on that side too: an arm and a racket often reach into the film there.
    While the window waits for a server who is NOT in the picture and comes in later, a near player who is in it is whole in the window (`W_HERE`), and the empty side gets what room is left.
    At every other time the only near player who is in the picture is whole in the window when the ball and its room fit in with them, and so is one who ran to a side while the ball is already elsewhere (`W_LONE`).
    After the frame `last` nobody follows the ball, and when it is dead the window stays with the near players.
    `known`, `keep` (`_blind`): at a frame that is not `known` nothing says where the play is, or only that it is at the far end (`KNOWN_FAR`). The window holds its place there (`C_STILL`), and the near players of `keep` in it (`W_KEEP`): both, when they fit; no other near player, no stir and no
    run to a side moves it, nor the player who hits next: it sets out for the next sign only when it would come too late for it. And it stands at the side of a hit beyond the film until the ball is back, or for `STAY_MOST_S` (`stay` of the hit); after that, when the ball did not come back, it goes back slowly (`BACK_SPEED`, `BACK_S`).
    The width changes seldom, about once in `SIZE_EACH_S`: a plan with more changes is made again with a price on them (`C_SIZE`), which is never so high that a long quiet stretch cannot get narrower. Pure."""
    track_frames = _clean_boxes(track_frames)
    n = len(track_frames)
    if n < 8:
        return _no_plan(note, f'a clip of {n} places is too short')
    fps, view = float(fps), float(view)
    if not 0.0 < view <= W:
        return _no_plan(note, f'a window of {view:g} columns does not fit in {W}')
    wide = _widest(view) if wide is None else max(view, float(wide))
    far = {int(k) for k in far}
    b = _ball_wish(_clean_ball(ball, n), fps)
    known = np.full(n, KNOWN) if known is None else np.asarray(known, int)
    dark = known < KNOWN               # nothing says which near player has the ball
    keep = [()] * n if keep is None else keep
    wishes = []

    def want(q, lo, hi, weight, room=0.0):
        """Columns lo..hi in the window. A thing wider than the narrow window gives its middle part."""
        lo, hi = max(0.0, lo), min(float(W), hi)
        if hi - lo > view - 40.0:
            lo, hi = 0.5 * (lo + hi) - 0.5 * view + 20.0, 0.5 * (lo + hi) + 0.5 * view - 20.0
        wishes.append((q, lo, hi, weight))
        if room > 0.0:
            wishes.append((q, max(0.0, lo - room), min(float(W), hi + room), W_ROOM * weight))

    def box(q, pid):
        v = track_frames[q].get(pid)
        return None if v is None else (max(0.0, float(v[0])), min(float(W), float(v[2])))

    def here(q):
        """The near players who are in the picture."""
        return [k for k in track_frames[q] if k not in far]

    soft = []                           # (frame, player, wish): near players of whom nobody knows that they hit next. They can be let go (`in_vain`, `round_ball`)

    def ask(q, pid, weight, room=0.0):
        """The whole box of a near player in the window, as a wish that can be let go."""
        k = len(wishes)
        want(q, *box(q, pid), weight, room)
        soft.extend((q, pid, w) for w in wishes[k:])
        del wishes[k:]

    hits = list(hits or [])
    outside, beyond = [h for h in hits if beside_film(h)], set()
    for h in outside:                   # no window can show that hitter: it stands at that side, from before the ball leaves until it is back (`a`, `b`)
        for q in range(max(0, min(h.get('a', n), h['f'] - int(round(0.3 * fps)))), min(n, max(h.get('b', 0), h['f'] + int(round(0.3 * fps))) + 1)):
            want(q, h['lo'], h['hi'], h['w'])
        for q in range(max(0, h.get('wait', n)), min(n, h.get('a', 0), h['f'] - int(round(0.3 * fps)))):
            want(q, h['lo'], h['hi'], W_HOLD)
        for q in range(h['f'], min(n, h.get('stay', -1) + 1)):          # nobody saw the ball come back: it is still there
            want(q, h['lo'], h['hi'], W_STAY)
            beyond.add(q)
    for h in hits:                      # the ball flies to this player: they stay until it is on its way back
        for q in range(*(max(0, h['hold'][0]), min(n, h['hold'][1] + 1)) if h.get('hold') else (0, 0)):
            if box(q, h['pid']):
                lo, hi = box(q, h['pid'])
                if max(hi, b[q]) - min(lo, b[q]) > wide - 2.0 * SIDE_CUT:       # not both: the ball still has its place when a quarter of the player is enough for that, else the player goes first
                    lo, hi = (max(lo, min(b[q] - wide + 2.0 * SIDE_CUT, lo + 0.25 * (hi - lo))), hi) if b[q] > hi else (lo, min(hi, max(b[q] + wide - 2.0 * SIDE_CUT, hi - 0.25 * (hi - lo))))
                want(q, lo, hi, W_HOLD)
    for f, pids in (asks or {}).items():
        for q in range(max(0, f - int(round(0.1 * fps))), min(n, f + int(round(0.1 * fps)) + 1)):
            for pid in pids:
                if box(q, pid):
                    want(q, *box(q, pid), W_SWING / len(pids))
    for h in (h for h in hits if not beside_film(h)):
        for q in range(max(0, h['f'] - int(round(0.3 * fps))), min(n, h['f'] + int(round(0.3 * fps)) + 1)):
            want(q, *(box(q, h['pid']) or (h['lo'], h['hi'])), h['w'])
        if h['ball'] is not None:
            want(h['f'], h['ball'], h['ball'], W_HIT * fps / REF_FPS)      # one frame: as dear as one frame at the reference rate
    for h in stirs or []:
        for q in range(max(0, h['f'] - int(round(0.1 * fps))), min(n, h['f'] + int(round(0.1 * fps)) + 1)):
            if not dark[q] and q not in beyond:
                want(q, *(box(q, h['pid']) or (h['lo'], h['hi'])), W_STIR)
    waits, serves = set(), set()        # the frames in which the window waits for somebody who is not in the picture, and those in which a server is wanted
    if server is not None and serve_frame is not None:
        at_serve = _clean_boxes([{0: server.get('box')}])[0].get(0)
        for q in range(0, min(n, int(serve_frame) + int(round(0.5 * fps)) + 1)):
            serves.add(q)
            v = (640.0, 1280.0) if server.get('untracked_far_serve') else box(q, server.get('id'))
            if v is None and at_serve and q <= int(serve_frame):
                v = (max(0.0, at_serve[0]), min(float(W), at_serve[2]))
                if (at_serve[0] <= RUN_BACK or at_serve[2] >= W - RUN_BACK) and here(q):      # the server comes in later, by the side of the picture
                    waits.add(q)
                    want(q, *v, W_FOCUS)
                    continue
            if v:
                want(q, *v, W_SERVE, ROOM_SERVE if q <= int(serve_frame) else 0.0)       # after the serve the ball needs the room
    if last is not None:
        b[max(0, int(last) + 1):] = np.nan
    for q in np.nonzero(~np.isnan(b))[0]:
        want(int(q), float(b[q]), float(b[q]), W_BALL, ROOM_BALL)
    for f, pid in far_hits or ():
        for q in range(max(0, f - int(round(0.3 * fps))), min(n, f + int(round(0.3 * fps)) + 1)):
            if box(q, pid):
                want(q, *box(q, pid), W_FAR)
                if known[f] == KNOWN_FAR and abs(q - f) <= int(round(0.1 * fps)):        # only a sound and a wrist say it, and nobody knows where the ball is: the check asks for that player then, and the near ones do not hold the window back
                    want(q, *[0.5 * sum(box(q, pid))] * 2, W_FAR_ONLY)
    way = np.full(n, np.nan) if road is None else np.where(np.isnan(b), _clean_ball(road, n), np.nan)
    if last is not None:
        way[max(0, int(last) + 1):] = np.nan
    for q in np.nonzero(~np.isnan(way))[0]:
        want(int(q), float(way[q]), float(way[q]), W_ROAD, ROOM_BALL)
    for h in outside:                   # ... but a ball that is SEEN on its way there is played at the side of the film, often by an arm and a racket that reach in: it has its room on that side at the price of a hit
        for q in range(max(0, h['f'] - int(round(0.3 * fps))), min(n, h['f'] + int(round(0.1 * fps)) + 1)):
            if not np.isnan(b[q]):
                want(q, *((b[q], b[q] + ROOM_BALL) if h['way'] > 0.0 else (b[q] - ROOM_BALL, b[q])), W_HIT)
    for q, boxes in enumerate(track_frames):
        near = [box(q, k) for k in boxes if int(k) not in far]
        if len(near) == 2 and not dark[q] and q not in beyond:
            lo, hi = min(v[0] for v in near), max(v[1] for v in near)
            at = b[q] if not np.isnan(b[q]) else way[q]
            if max(hi, at) - min(lo, at) > wide:        # false for nan: the ball is known, and it does not fit in the window with the two
                continue
            room = min(ROOM_BOTH, 0.5 * (wide - (hi - lo)))
            if room >= 0.0:
                lo, hi = max(0.0, lo - room), min(float(W), hi + room)
                wishes.append((q, lo, hi, W_BOTH if last is None or q <= last else W_FOCUS))
    who = _hitter_ahead(hits, n, fps)
    after_run = {}                      # {frame: the player who ran}, when that run counts no more
    for q, pid in _runs_out(track_frames, far, fps):
        if dark[q] and (q in beyond or pid not in keep[q]):
            continue
        if not np.isnan(b[q]) and max(box(q, pid)[0] - b[q], b[q] - box(q, pid)[1]) > SWING_BALL:
            after_run[q] = pid                  # the ball is seen, and it is elsewhere: the run was for the last ball, or for none
            continue
        if (last is None or q <= last) and (who[q] is None or who[q]['pid'] == pid or who[q]['f'] - q > RUN_BEFORE_S * fps):
            want(q, *box(q, pid), W_RUN)
    free = []
    for q in range(n):
        v = None if who[q] is None else (who[q]['lo'], who[q]['hi']) if who[q]['pid'] is None else box(q, who[q]['pid'])
        if v and known[q]:
            want(q, *v, W_FOCUS, ROOM_FOCUS)
        if dark[q] or q in beyond:
            stay = [track_frames[q][k] for k in keep[q] if k in track_frames[q]] if q not in beyond else []
            if len(stay) > 1:                   # the two of them, and no middle part of a thing that is wider than the narrow window
                wishes.append((q, *_span(stay), W_KEEP))
            elif stay:
                want(q, *_span(stay), W_KEEP if len(here(q)) > 1 else W_KEEP_ONE)
        elif not v and any(int(k) not in far for k in track_frames[q]):
            free.append(q)
    for q in sorted(waits):
        for pid in here(q):
            ask(q, pid, W_HERE, ROOM_FOCUS)
    for q in sorted(set(range(n)) - waits - serves - beyond - set(np.nonzero(dark)[0].tolist())):
        at = b[q] if not np.isnan(b[q]) else way[q]
        if q in after_run:
            lone, room = [after_run[q]], 0.0
        else:
            lone, room = here(q) if _near_here(track_frames[q], far) == 1 else [], ROOM_BALL
        for pid in lone if who[q] is None or not beside_film(who[q]) else ():         # the partner does not hold the window when the next hit is beyond the side of the film
            v = box(q, pid)
            if np.isnan(at) or max(v[1], at) - min(v[0], at) <= wide - room:         # the ball goes first, when anybody knows where it is
                ask(q, pid, W_LONE, ROOM_FOCUS)

    holds = np.where(dark, C_STILL, 0.0)       # the price of a way at each frame: what can wait until there is a sign waits. At a far hit (`KNOWN_FAR`) too: the wish for that player is dearer than this price, so the window goes there when they are outside, and stands when they are in it
    slow = np.zeros(n)                  # 0, or the speed at which the window goes back from a side where the ball did not come back in `STAY_MOST_S`: from the end of `stay` up to the next sign, less the time that the way to it can take
    for h in outside:
        a = h.get('stay', -1) + 1
        if not h['f'] + int(round(STAY_MOST_S * fps)) < a < n:
            continue                    # the ball came back, or it was hit elsewhere: the window goes as for each other sign
        b_ = next((q for q in range(a, n) if known[q] >= KNOWN), n)
        # it is with the nearest one of those whom it keeps in `BACK_S`: the check gives it `PLAY_MAX_LOST_S` of `reel_qa.py`
        gaps = [(0.5 * sum(box(a, k)) - wide if h['way'] <= 0.0 else W - wide - 0.5 * sum(box(a, k))) for k in keep[a] or here(a) if k in track_frames[a]]
        slow[a:max(a, b_ - int(round(AHEAD_S * fps)) if b_ < n else n)] = min(PLAY_SPEED, max(BACK_SPEED, min(gaps, default=0.0) / BACK_S))

    def ball_out(got):
        """The frames of the point in which the ball is seen and is not in the window."""
        first = 0 if serve_frame is None else int(serve_frame)
        return [int(q) for q in np.nonzero(~np.isnan(b))[0] if q >= first and abs(b[q] - got[0][q]) > 0.5 * got[1][q] + 1.0]

    def round_ball(lost):
        """The soft wishes round the frames `lost`: `{(frame, player), ...}`."""
        return {(q, pid) for q, pid, _ in soft if any(abs(q - f) <= AHEAD_S * fps for f in lost)}

    def in_vain(got):
        """The soft wishes for a player who does not come into the window (half of the box) before they leave the picture or somebody else is wanted: the window only goes there and back."""
        asked = sorted({(pid, q) for q, pid, _ in soft})
        gone, run = set(), []
        for k, (pid, q) in enumerate(asked):
            v, (x, w) = box(q, pid), (got[0][q], got[1][q])
            if min(v[1], x + 0.5 * w) - max(v[0], x - 0.5 * w) >= 0.5 * (v[1] - v[0]):
                run = []                        # here the player is: the way to them was not in vain
                continue
            run.append((q, pid))
            if k + 1 == len(asked) or asked[k + 1] != (pid, q + 1):
                gone.update(run)
                run = []
        return gone

    def solve(but=(), price=0.0, note=None):
        """The plan with all wishes, but without these soft ones."""
        return _solve_play(n, wishes + [w for q, pid, w in soft if (q, pid) not in but], fps, view, wide, until, note, price, holds, slow)

    asks = np.array([w[:3] for w in wishes if w[3] >= W_KEEP_ONE], float).reshape(-1, 3).T       # what somebody asks for: not the room round it, nor a near player who only hits next

    def too_early(got):
        """Where the window goes on with no sign although nobody asks for it yet: `[(first frame, last frame, columns), ...]`, one for each time without a sign in which an edge goes `EARLY_WAY` columns or more further than what is asked for
        up to `LEAD_S` later (or as much earlier as the way takes at full speed), and than it needs to stop. From the frame where it gets ahead to the one where it is furthest ahead: the way before that is asked for."""
        edges, out, a = (got[0] - 0.5 * got[1], got[0] + 0.5 * got[1]), [], 0
        while a < n:
            b_ = next((q for q in range(a, n) if not dark[q]), n)
            worst = (0.0, a, a)
            for way, edge, side in ((-1.0, edges[0], asks[1]), (1.0, edges[1], asks[2])) if b_ > a else ():
                turn, goal = np.minimum.accumulate(way * edge[a:b_]), way * side          # it counts from the place where it turned last: a way back to the players is asked for too
                first = np.maximum(a, np.ceil(asks[0] - np.maximum(LEAD_S, (goal - turn[-1]) / PLAY_SPEED + 0.5) * fps)).astype(int)
                due, asked = (asks[0] >= a) & (first < b_), np.full(b_ - a, -np.inf)
                np.maximum.at(asked, first[due] - a, goal[due])
                more = np.maximum(0.0, np.maximum.accumulate(asked) - turn)
                for e in edges:
                    x, run = way * e[a:b_], max(0.0, way * (e[a] - e[max(0, a - 1)]) * fps)
                    ahead = x - np.minimum.accumulate(x) - more - run * run / (2.0 * PLAY_ACC)
                    last = int(ahead.argmax())
                    worst = max(worst, (float(ahead[last]), a + last, a + int(np.nonzero(ahead[:last + 1] <= 0.0)[0].max(initial=-1)) + 1))
            if worst[0] >= EARLY_WAY:
                out.append((worst[2], worst[1], worst[0]))
            a = b_ + 1
        return out

    def how_early(got):
        """Less is better: the longest of these ways first, because the check judges each one by itself; then all of them together."""
        ways = [v[2] for v in too_early(got)]
        return max(ways, default=0.0), sum(ways)

    def in_time(got):
        """With no sign a column costs the same at each frame, so a way that somebody asks for much later is joined to an earlier one. There it gets dearer, until what can wait waits. `got` itself when nothing is too early, or no plan is better.
        After this `holds` has the prices of the plan that is kept, not those of a try that was refused: the search for a calm width plans with them. That search comes after this, so here a plan may have a change of the width more."""
        kept = holds.copy()
        for _ in range(EARLY_TRIES):
            early = too_early(got)
            for a, q, _far in early:
                holds[a:q + 1] *= EARLY_DEARER
            less = solve(let_go, note={}) if early else None
            if less is None:                    # nothing to do, or no time for one more
                break
            if how_early(less) < how_early(got) and len(ball_out(less)) <= len(ball_out(got)):
                got, kept = less, holds.copy()
        holds[:] = kept
        return got

    got = solve(note=note)
    if got is not None and free:
        # who is closest to the window is known only when there is a window: plan once without these frames, then with them
        for q in free:
            ask(q, min(here(q), key=lambda k: abs(0.5 * sum(box(q, k)) - got[0][q])), W_FOCUS)
        got = solve(note=note) or (None if until is not None and time.monotonic() >= until else got)
    if got is None:
        return None
    lost, vain, let_go = ball_out(got), in_vain(got), set()
    if lost or vain:
        less = solve(vain | round_ball(lost), note={})
        still = [] if less is None else ball_out(less)
        if still:                               # the ball is lost all the same: there the players stay
            lost = [q for q in lost if not any(abs(q - f) <= AHEAD_S * fps for f in still)]
            less = solve(vain | round_ball(lost), note={})
        if less is not None and len(ball_out(less)) <= len(ball_out(got)):
            got, let_go = less, vain | round_ball(lost)
    most = max(1, int(round(n / fps / SIZE_EACH_S)))
    calm = lambda plan: plan is not None and len(width_changes(plan[1], fps)) <= most
    got = in_time(got)                          # before the width: a slow machine has no time for both, and the width is planned with the prices of the way
    if C_SIZE > 0.0 and not calm(got):
        got = solve(let_go, C_SIZE, {}) or got      # no time for one more: the last one is good too
        low, high = 0.0, C_SIZE
        for _ in range(SIZE_TRIES if calm(got) else 0):
            price = 0.5 * (low + high)
            less = solve(let_go, price, {})
            low, high, got = (low, price, less) if calm(less) else (price, high, got)
    vw = np.clip(got[1], view, wide)
    return np.clip(got[0] - 0.5 * vw, 0.0, W - vw), vw


def _between(a, step, n):
    """`n` values from the plan `a`, which has one value for each `step` frames: the straight lines between the places,
    then the mean over one step. A mean never breaks a limit, and the turn at each place is spread over its whole step,
    so the speed, the change of speed and the sides of the picture hold at each frame, not only at each place. Pure."""
    if step == 1:
        return np.asarray(a, float)[:n]
    m = len(a)
    ends = np.concatenate([[2.0 * a[0] - a[1]], a, [2.0 * a[-1] - a[-2]]])
    line = np.interp(np.arange(-step, m * step + 1), np.arange(-1, m + 1) * step, ends)
    mean = np.ones(step) if step % 2 else np.concatenate([[0.5], np.ones(step - 1), [0.5]])
    half = len(mean) // 2
    return np.convolve(line, mean / step, 'valid')[step - half:step - half + n]


def plan_faults(vx, vw, fps, view, wide, width=float(W), slack=1e-3):
    """What is wrong with a plan: the edges of the picture or of the width that it passes by more than 0.01 columns, and
    the limits on speed that it breaks by more than the share `slack`; `[]` when it is good.
    The limits are for a picture `W` wide; for another `width` they grow or shrink with it. Pure."""
    s = float(width) / W
    x0, wd = np.asarray(vx, float), np.asarray(vw, float)
    if len(x0) != len(wd) or len(x0) < 3 or not (np.isfinite(x0).all() and np.isfinite(wd).all()):
        return ['no number for each frame']
    x1 = x0 + wd
    e = 0.01 * s
    bad = [] if x0.min() >= -e and x1.max() <= width + e else [f'the window leaves the picture ({x0.min():.1f} to {x1.max():.1f} of {width:g})']
    bad += [] if wd.min() >= view - e and wd.max() <= wide + e else [f'the width is {wd.min():.1f} to {wd.max():.1f}, not {view:g} to {wide:g}']
    for what, series, order, limit in (('speed', (x0, x1), 1, PLAY_SPEED), ('change of speed', (x0, x1), 2, PLAY_ACC),
                                       ('speed of the width', (wd,), 1, PLAY_ZOOM), ('change of speed of the width', (wd,), 2, PLAY_ZOOM_ACC)):
        top = max(float(np.abs(np.diff(v, order)).max()) for v in series) * float(fps) ** order
        if top > limit * s * (1.0 + slack):
            bad.append(f'{what} {top:.1f} is over {limit * s:.1f}')
    return bad


def plan_play(ball, track_frames, flights, raw_flights=(), heard=None, fps=30.0, view=920.0, far=(), t0=0.0, bt0=0.0, bfps=30.0,
              serve_frame=None, dead_frame=None, players=(), launch=None, serving_team=None, team_of=None, width=float(W), note=None,
              seconds=PLAN_SECONDS, strong=()):
    """The window of one clip from what the job knows: `play_window` with the hits, the stirs and the server looked up.

    `flights`: after `filter_body_flights`; `raw_flights`: before it (what the filter took out gives the stirs); `strong`: of `strong_flights`. `heard`:
    `wrist_speeds_at_hits`. `players`, `launch`: of the serve, as `window` takes them. The signs count from the first
    frame, not from the serve: on 3 of 15 clips the serve came 0.5 to 0.9 s before the job's time for it.
    `width`: the columns of the wide picture that all places above are in; the answer and the limits are in them too.

    `(vx, vw)`, or None: then use `window`. It never raises, whatever the input is, and it takes at most about `seconds`.
    `note` (a dict) gets the reason in `note['why']`; without a `note` the reason is printed."""
    said = {}
    try:
        plan = _plan_play(ball, track_frames, flights, raw_flights, heard, fps, view, far, t0, bt0, bfps, serve_frame, dead_frame,
                          players, launch, serving_team, team_of, width, said, time.monotonic() + float(seconds), strong)
    except Exception as e:      # no solver on this machine, or data that nobody thought of: the reel is still made
        plan = _no_plan(said, f'{type(e).__name__}: {e}')
    if plan is None and note is None:
        print('tall window: no plan of play:', said.get('why') or 'the solver has no answer')
    elif plan is None:
        note['why'] = said.get('why') or 'the solver has no answer'
    return plan


def _plan_play(ball, track_frames, flights, raw_flights, heard, fps, view, far, t0, bt0, bfps, serve_frame, dead_frame,
               players, launch, serving_team, team_of, width, note, until, strong=()):
    """`plan_play` behind its door: clean the data, plan in the reference columns at about `PLAN_RATE`, and go back."""
    for name, v, low in (('fps', fps, 0.0), ('bfps', bfps, 0.0), ('view', view, 0.0), ('width', width, 0.0), ('t0', t0, -math.inf), ('bt0', bt0, -math.inf)):
        if _num(v) is None or not float(v) > low:
            return _no_plan(note, f'{name} is {v}')
    fps, bfps, view, width, t0, bt0 = (float(v) for v in (fps, bfps, view, width, t0, bt0))
    s = W / width
    n = 0 if track_frames is None else len(track_frames)
    # one place of the plan for each `step` frames, and one for the last frame
    step = max(1, int(round(fps / PLAN_RATE)), int(math.ceil((n - 1) / (PLAN_KNOTS - 1))))
    if fps < PLAN_RATE_LOW:
        return _no_plan(note, f'{fps:g} frames a second are too few')
    if fps / step < PLAN_RATE_LOW:
        return _no_plan(note, f'a clip of {n / fps:.0f} s is too long for {PLAN_KNOTS} places')
    boxes = _clean_boxes(track_frames, s)
    b = _clean_ball(ball, n, s)
    heard, rate = _clean_heard(heard), fps / step
    if step > 1:
        # a place takes its own frame, and what is missing there from the nearest frame of its step
        order = [0] + [d for k in range(1, step // 2 + 1) for d in (-k, k)]
        at = [[q + d for d in order if 0 <= q + d < n] for q in (min(k * step, n - 1) for k in range((n - 1 + step - 1) // step + 1 if n else 0))]
        boxes = [{pid: v for q in reversed(near) for pid, v in boxes[q].items()} for near in at]
        b = np.array([next((b[q] for q in near if not np.isnan(b[q])), np.nan) for near in at])
        merged = {}
        for q in sorted(heard):
            for pid, v in heard[q].items():
                old = merged.setdefault(int(round(q / step)), {})
                old[pid] = max(v, old.get(pid, 0.0))
        heard = merged
    serve_frame, dead_frame = (None if _num(q) is None else int(round(float(q) / step)) for q in (serve_frame, dead_frame))
    kept = {id(q) for q in flights or []}
    stirred = _clean_flights([q for q in raw_flights or [] if id(q) not in kept], s)
    flights = _clean_flights(flights, s)
    at_serve = []
    for p in players or []:
        x, y = _num(p.get('x')), _num(p.get('y'))
        if x is not None and y is not None:
            box = _clean_boxes([{0: p.get('box')}], s)[0].get(0)
            at_serve.append({**p, 'x': x * s, 'y': y * s, 'box': box, 'wrist_spd': _num(p.get('wrist_spd')) or 0.0})
    launch = [_num(v) for v in launch[:2]] if launch is not None else []
    launch = (launch[0] * s, launch[1] * s) if len(launch) == 2 and None not in launch else None

    hi = None if dead_frame is None else dead_frame + int(round(END_S * rate))
    if time.monotonic() >= until:               # to clean the ball of a long clip takes long
        return _no_plan(note, 'the time for the plan was over')
    play = known_play(None if ball is None else b, boxes, flights, flights + stirred, heard, far, t0, bt0, rate, bfps, hi, serve_frame, _clean_flights(strong, s), _widest(view * s))
    server = _select_server_record(at_serve, launch, serving_team=serving_team, team_of=team_of) if at_serve and serve_frame is not None else None
    # the job can know which team serves: when that is the team of this near player, no ball says otherwise
    named = server is not None and serving_team in (0, 1) and isinstance(team_of, dict) and team_of.get(server.get('id')) == serving_team
    if server is not None and not server.get('far') and not named and _far_side_serves(play['flights'], boxes, far, serve_frame, t0, bt0, rate, bfps):
        # the wrist of a near player who gets ready was the fastest, but the ball came from the far side
        server = _select_server_record([p for p in at_serve if p.get('far')], launch, serving_team=serving_team, team_of=team_of)
    served = None if serve_frame is None or _far_side_serves(play['flights'], boxes, far, serve_frame, t0, bt0, rate, bfps) else _served_near(play['hits'], serve_frame, rate)
    if served is not None and server is not None and server.get('id') != served['pid'] and not (serving_team in (0, 1) and isinstance(team_of, dict) and team_of.get(served['pid']) != serving_team):
        # the ball was seen first a good way after the serve, near somebody else; the hit itself was seen
        near = next((p for p in at_serve if p.get('id') == served['pid'] and not p.get('far')), None)
        if near is not None and not (server.get('far') and _keeps_serve(server, near, served, play['flights'], t0, bt0, rate, bfps)):
            server = near
    if time.monotonic() >= until:
        return _no_plan(note, 'the time for the plan was over')
    wide = _widest(view * s)
    plan = play_window(play['ball'], boxes, play['hits'], rate, view * s, far or (), serve_frame, server, play['stirs'], None if hi is None else play['live'], wide, until=until, note=note, road=play['road'], far_hits=play['far_hits'], asks={**{q: (k,) for q, k in play['asks'].items()}, **{q: ks for q, (ks, wish) in play['maybe'].items() if wish}}, known=play['known'], keep=play['keep'])
    if plan is None:
        return None
    vx, vw = (_between(v, step, n) / s for v in plan)
    bad = plan_faults(vx, vw, fps, view, wide / s, width)
    return _no_plan(note, 'the plan is not good: ' + '; '.join(bad)) if bad else (vx, vw)
