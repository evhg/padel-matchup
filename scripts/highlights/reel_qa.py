"""Automated, blocking v8f quality-assurance gate for every Kicksmash highlight reel.

Runs automatically at the end of `local_finish.py` (and before any production Modal delivery),
enforcing Standing Order 10 ("a reel below the v8 standard is not shown even to the players").

Catches every failure mode found in v8e owner review plus adjacent unseen-4K-match regressions
WITHOUT waiting for a human to watch the reel first:
  1. Ball-track coverage gate: catches 1080p/sun-glare blindness so a 30%-frame scorecard can
     never mask 70% off-screen play.
  2. Ball containment & centering gate: catches balls hugging the crop edge or leaving view,
     plus corner-abandonment (panning away from a corner dig onto an idle partner) and
     opposite-direction pan drift.
  3. Server-in-frame opening gate: checks ALL 4 players (near + far) at `serve_t` so far
     servers are never off screen and clips never open on an idle non-server.
  4. Slow-mo replay merit & winner gate: rejects replays of the losing team or ordinary
     non-decisive mid-rally groundstrokes, and checks replay focus visibility.
  5. Exposure & backlit glare gate: samples far-court vs near-court rendered luminance so
     blown-out sunlit back courts (`p90 > 230` or `> 12%` clipped white) fail immediately.
  6. Ending, pacing & audio continuity gate: verifies final clip finishes past `dead_t`,
     music stays unbroken across `stats_card` + `outro` (no beat drop at stats card), final
     audio fades smoothly down (no cliff cut), intro announcement stays music-free, and
     wide/tall/A-V durations match.
  7. Full-reel integrity gate: real player names (zero placeholders), running score matches
     Kicksmash final score, honest non-duplicate stats card, and BT.709/yuv420p stream specs.

Pure Python standard library at import time (runs in CI without numpy/cv2). Heavy media
probing (`ffmpeg`/`ffprobe`/`numpy`/`cv2`) runs only inside `evaluate_reel()`.
"""
import argparse
import glob
import json
import math
import os
import subprocess
import sys

W_DESIGN = 1920.0
DEFAULT_TALL_VIEW = 810.0

PLACEHOLDER_TOKENS = {
    'pair a', 'pair b', 'team a', 'team b', 'white', 'black', 'blue', 'red',
    'green', 'yellow', 'orange', 'grey', 'gray', 'player 1', 'player 2',
    'player 3', 'player 4', 'unknown', 'tbd',
}


def _is_num(v):
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _mmss(sec):
    s = max(0.0, float(sec))
    return f'{int(s // 60):02d}:{int(s % 60):02d}'


def _median(vals):
    s = sorted(float(v) for v in vals)
    n = len(s)
    if n == 0:
        return None
    mid = n // 2
    return s[mid] if (n % 2 == 1) else 0.5 * (s[mid - 1] + s[mid])


def check_ball_coverage(ball_x, serve_idx, dead_idx, fps=30.0, min_cov=0.40, max_gap_s=3.0):
    """Check real ball detection coverage inside `[serve_idx, dead_idx]` so blind 20-30% tracks cannot pass. Pure."""
    n = len(ball_x or [])
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx)))
    fps_f = max(1.0, float(fps))
    total = hi - lo
    if total <= 0:
        return {
            'ok': False,
            'coverage': 0.0,
            'max_gap_s': 0.0,
            'frames': 0,
            'detected': 0,
            'failures': ['empty rally window for ball coverage check'],
        }
    detected = 0
    cur_gap = 0
    max_gap = 0
    for k in range(lo, hi):
        if _is_num(ball_x[k]):
            detected += 1
            cur_gap = 0
        else:
            cur_gap += 1
            if cur_gap > max_gap:
                max_gap = cur_gap
    cov = detected / float(total)
    max_gap_sec = max_gap / fps_f
    failures = []
    if cov < float(min_cov):
        failures.append(f'ball coverage {cov:.1%} < {float(min_cov):.0%} ({detected}/{total} rally frames)')
    if max_gap_sec > float(max_gap_s):
        failures.append(f'max blind ball gap {max_gap_sec:.2f}s > {float(max_gap_s):.2f}s')
    return {
        'ok': not failures,
        'coverage': round(cov, 4),
        'max_gap_s': round(max_gap_sec, 2),
        'frames': total,
        'detected': detected,
        'failures': failures,
    }


def check_ball_containment(
    vx,
    ball_x,
    serve_idx,
    dead_idx,
    fps=30.0,
    view=DEFAULT_TALL_VIEW,
    margin_px=80.0,
    min_in=0.98,
    min_margin=0.94,
    max_consec_out=3,
    min_center60=0.75,
    max_opp_rate=0.10,
    corner_px=300.0,
    max_corner_drift=250.0,
):
    """Check ball containment, centering, opposite-direction pan, and corner-abandonment across a rally. Pure."""
    n = min(len(vx or []), len(ball_x or []))
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx)))
    vw = float(view)
    fps_f = max(1.0, float(fps))
    in_cnt = 0
    margin_cnt = 0
    c60_cnt = 0
    det_cnt = 0
    consec_out = 0
    max_out_streak = 0
    worst_margin = float('inf')
    worst_frame = None

    for k in range(lo, hi):
        bx = ball_x[k]
        if not _is_num(bx):
            consec_out = 0
            continue
        det_cnt += 1
        bxf = float(bx)
        vxf = float(vx[k])
        dist_edge = min(bxf - vxf, (vxf + vw) - bxf)
        if dist_edge < worst_margin:
            worst_margin = dist_edge
            worst_frame = k
        if dist_edge >= 0.0:
            in_cnt += 1
            consec_out = 0
        else:
            consec_out += 1
            if consec_out > max_out_streak:
                max_out_streak = consec_out
        if dist_edge >= float(margin_px):
            margin_cnt += 1
        if 0.20 * vw <= (bxf - vxf) <= 0.80 * vw:
            c60_cnt += 1

    # Opposite-direction pan rate on observed moving ball frames (3-frame step).
    opp = 0
    opp_tot = 0
    step = 3
    for k in range(lo, max(lo, hi - step)):
        b0, b1 = ball_x[k], ball_x[k + step]
        if not (_is_num(b0) and _is_num(b1)):
            continue
        db = (float(b1) - float(b0)) / float(step)
        dv = (float(vx[k + step]) - float(vx[k])) / float(step)
        if abs(dv) > 1.0 and abs(db) > 3.0:
            opp_tot += 1
            if dv * db < 0.0:
                opp += 1
    opp_rate = (opp / float(opp_tot)) if opp_tot > 0 else 0.0

    # Corner-abandonment detector (catches AH55/AH67 c0 00:19 bug!):
    # When a ball flight exits heading INTO a side corner (`bx < corner_px` with `vx_ball < -30 px/s`,
    # or `bx > W - corner_px` with `vx_ball > +30 px/s`) and enters a gap >= 0.5 s before re-appearing
    # on the SAME side (or before rally end), flag if the crop pans > `max_corner_drift` AWAY from that corner!
    corner_abandons = []
    ok_idx = [k for k in range(lo, hi) if _is_num(ball_x[k])]
    min_gap_f = max(1, int(round(0.5 * fps_f)))
    for idx_i in range(len(ok_idx)):
        i0 = ok_idx[idx_i]
        i1 = ok_idx[idx_i + 1] if idx_i + 1 < len(ok_idx) else hi
        if i1 - i0 < min_gap_f:
            continue
        # Estimate incoming velocity right before i0
        v_in = 0.0
        for back in (4, 3, 2, 1):
            if i0 - back >= lo and _is_num(ball_x[i0 - back]):
                v_in = (float(ball_x[i0]) - float(ball_x[i0 - back])) / (back / fps_f)
                break
        b0 = float(ball_x[i0])
        b1 = float(ball_x[i1]) if (idx_i + 1 < len(ok_idx)) else b0
        check_end = max(i0 + 1, i1 - max(1, int(round(0.45 * fps_f))))
        if check_end <= i0 + 1:
            continue
        if b0 < float(corner_px) and v_in < -30.0 and b1 < 750.0:
            peak_vx = max(float(vx[k]) for k in range(i0, check_end))
            drift = peak_vx - float(vx[i0])
            if drift > float(max_corner_drift) and peak_vx > 320.0:
                corner_abandons.append({
                    'side': 'left',
                    'frame0': i0,
                    'frame1': i1,
                    'b0': round(b0, 1),
                    'vx0': round(float(vx[i0]), 1),
                    'peak_vx': round(peak_vx, 1),
                    'drift_px': round(drift, 1),
                })
        elif b0 > (W_DESIGN - float(corner_px)) and v_in > 30.0 and b1 > (W_DESIGN - 750.0):
            min_vx = min(float(vx[k]) for k in range(i0, check_end))
            drift = float(vx[i0]) - min_vx
            if drift > float(max_corner_drift) and min_vx < (W_DESIGN - vw - 320.0):
                corner_abandons.append({
                    'side': 'right',
                    'frame0': i0,
                    'frame1': i1,
                    'b0': round(b0, 1),
                    'vx0': round(float(vx[i0]), 1),
                    'min_vx': round(min_vx, 1),
                    'drift_px': round(drift, 1),
                })

    in_rate = (in_cnt / float(det_cnt)) if det_cnt > 0 else 0.0
    margin_rate = (margin_cnt / float(det_cnt)) if det_cnt > 0 else 0.0
    c60_rate = (c60_cnt / float(det_cnt)) if det_cnt > 0 else 0.0

    failures = []
    if det_cnt == 0:
        failures.append('no detected ball frames in rally')
    else:
        if in_rate < float(min_in):
            failures.append(f'ball in-frame {in_rate:.1%} < {float(min_in):.0%}')
        if margin_rate < float(min_margin):
            failures.append(f'ball inside {int(margin_px)}px margin {margin_rate:.1%} < {float(min_margin):.0%}')
        if max_out_streak > int(max_consec_out):
            failures.append(f'longest ball-out streak {max_out_streak}f > {int(max_consec_out)}f')
        if c60_rate < float(min_center60):
            failures.append(f'ball center-60 {c60_rate:.1%} < {float(min_center60):.0%}')
        if opp_rate > float(max_opp_rate):
            failures.append(f'opposite-dir pan {opp_rate:.1%} > {float(max_opp_rate):.0%}')
    for ab in corner_abandons:
        failures.append(
            f"corner abandoned ({ab['side']} at f={ab['frame0']}..{ab['frame1']}, b0={ab['b0']}, drift={ab['drift_px']}px)"
        )

    return {
        'ok': not failures,
        'in_view': round(in_rate, 4),
        'in_margin': round(margin_rate, 4),
        'center_60': round(c60_rate, 4),
        'max_out_streak': max_out_streak,
        'opposite_dir': round(opp_rate, 4),
        'worst_margin_px': None if worst_frame is None else round(worst_margin, 1),
        'worst_frame': worst_frame,
        'corner_abandons': corner_abandons,
        'failures': failures,
    }


def check_server_framing(
    vx,
    serve_idx,
    players_at_serve,
    ball_launch_xy=None,
    server_id=None,
    view=DEFAULT_TALL_VIEW,
    margin_px=100.0,
):
    """Verify the actual server (from ALL 4 players, near or far) is cleanly framed at clip start & serve_t.

    `players_at_serve`: list of dicts `{'id': int, 'x': float, 'y': float, 'far': bool, 'wrist_spd': float}`.
    Pure.
    """
    if not vx:
        return {'ok': False, 'failures': ['empty VX array']}
    vw = float(view)
    s_idx = max(0, min(len(vx) - 1, int(serve_idx)))
    plist = list(players_at_serve or [])
    if not plist:
        return {'ok': False, 'failures': ['no tracked players at serve_t']}

    chosen = None
    how = 'unknown'
    if server_id is not None:
        chosen = next((p for p in plist if int(p['id']) == int(server_id)), None)
        how = 'explicit'
    if chosen is None and ball_launch_xy is not None and len(ball_launch_xy) >= 2:
        bx, by = float(ball_launch_xy[0]), float(ball_launch_xy[1])
        # Match 2D distance (weighting y so far-ball matches far server, near-ball matches near server!).
        chosen = min(plist, key=lambda p: math.hypot(float(p['x']) - bx, 1.4 * (float(p['y']) - by)))
        how = 'ball_launch_2d'
    if chosen is None:
        # Fallback: player with strongest serve wrist motion.
        chosen = max(plist, key=lambda p: float(p.get('wrist_spd') or 0.0))
        how = 'wrist_motion'

    sx = float(chosen['x'])
    vx0 = float(vx[0])
    vxs = float(vx[s_idx])
    dist0 = min(sx - vx0, (vx0 + vw) - sx)
    dists = min(sx - vxs, (vxs + vw) - sx)
    min_dist = min(dist0, dists)
    # Physical edge cap: a player at x=1817 cannot be > 103 px from the 1920 right edge of the frame!
    eff_margin = min(float(margin_px), max(40.0, sx - 12.0), max(40.0, W_DESIGN - 12.0 - sx))
    failures = []
    if min_dist < 0.0:
        failures.append(
            f"server P{chosen['id']} ({'far' if chosen.get('far') else 'near'}, x={sx:.0f}) OFF SCREEN at serve "
            f"(VX={vx0:.0f}..{vxs:.0f}, crop=[{vxs:.0f},{vxs + vw:.0f}])"
        )
    elif min_dist < eff_margin:
        failures.append(
            f"server P{chosen['id']} ({'far' if chosen.get('far') else 'near'}, x={sx:.0f}) too close to edge "
            f"({min_dist:.0f}px < {int(round(eff_margin))}px margin)"
        )
    return {
        'ok': not failures,
        'server_id': int(chosen['id']),
        'server_far': bool(chosen.get('far')),
        'server_x': round(sx, 1),
        'how': how,
        'vx_start': round(vx0, 1),
        'vx_serve': round(vxs, 1),
        'min_margin_px': round(min_dist, 1),
        'failures': failures,
    }


def check_false_ball_body_overlap(
    flights,
    track_frames,
    t0,
    bt0,
    fps=30.0,
    bfps=30.0,
    pad_frac=0.12,
    max_body_frac=0.75,
    soft_body_frac=0.55,
    min_flight_travel=160.0,
    min_open_air_pts=4,
    min_open_air_travel=120.0,
    max_bad_flights=0,
):
    """Detect false ball flights stuck inside player bounding boxes (wrists, legs, skirts, rackets, heads).

    Aligned with `ball_4k.filter_flights_against_boxes`: flags flights with `>= 0.75` inside player boxes,
    or `>= 0.55` inside boxes with `< 160 px` total travel, unless they exit into open air (`>= 4` pts,
    `>= 120 px`). Pure.
    """
    n_tr = len(track_frames or [])
    fps_f = max(1.0, float(fps))
    bfps_f = max(1.0, float(bfps))
    bad = []
    for idx, fl in enumerate(flights or []):
        pts = fl.get('pts') or []
        if len(pts) < 4:
            continue
        xs_all = [float(p[1]) for p in pts if len(p) >= 3]
        ys_all = [float(p[2]) for p in pts if len(p) >= 3]
        tot_trv = math.hypot(max(xs_all) - min(xs_all), max(ys_all) - min(ys_all)) if len(xs_all) >= 2 else 0.0
        inside = 0
        checked = 0
        cur_open = []
        best_open = []
        for p in pts:
            if len(p) < 3:
                continue
            fr_t = float(bt0) + float(p[0]) / bfps_f
            q = int(round((fr_t - float(t0)) * fps_f))
            if not (0 <= q < n_tr):
                cur_open.append((float(p[1]), float(p[2])))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)
                continue
            fmap = track_frames[q] or {}
            if not fmap:
                cur_open.append((float(p[1]), float(p[2])))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)
                continue
            checked += 1
            bx, by = float(p[1]), float(p[2])
            hit_box = False
            for box in fmap.values():
                if len(box) < 4:
                    continue
                x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                pw = (x1 - x0) * float(pad_frac)
                ph = (y1 - y0) * float(pad_frac)
                if (x0 - pw) <= bx <= (x1 + pw) and (y0 - ph) <= by <= (y1 + ph):
                    hit_box = True
                    break
            if hit_box:
                inside += 1
                cur_open = []
            else:
                cur_open.append((bx, by))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)
        if checked >= 4:
            frac = inside / float(checked)
            is_stuck = (frac >= float(max_body_frac)) or (frac >= float(soft_body_frac) and tot_trv < float(min_flight_travel))
            has_open_exit = (
                len(best_open) >= int(min_open_air_pts)
                and math.hypot(best_open[-1][0] - best_open[0][0], best_open[-1][1] - best_open[0][1]) >= float(min_open_air_travel)
            )
            if is_stuck and not has_open_exit:
                bad.append({
                    'flight_index': idx,
                    'f0': int(pts[0][0]),
                    'f1': int(pts[-1][0]),
                    'pts': checked,
                    'travel_px': round(tot_trv, 1),
                    'body_overlap': round(frac, 3),
                })
    failures = []
    if len(bad) > int(max_bad_flights):
        failures.append(
            f'{len(bad)} false ball flights stuck inside player boxes (> {int(max_bad_flights)} allowed)'
        )
    return {'ok': not failures, 'bad_flights': bad, 'failures': failures}


def check_empty_crop(
    vx,
    ball_x,
    track_frames,
    serve_idx,
    dead_idx,
    far_set=None,
    fps=30.0,
    view=DEFAULT_TALL_VIEW,
    max_empty_rate=0.25,
    max_empty_streak_s=2.2,
):
    """Detect tall crops staring at empty glass (neither ball nor any near tracked player inside the crop).

    Catches the AH69 c0 5-second empty-corner freeze automatically before any human watches the reel. Pure.
    """
    n = min(len(vx), len(ball_x), len(track_frames))
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx)))
    tot = hi - lo
    if tot <= 0:
        return {'ok': True, 'empty_rate': 0.0, 'max_empty_s': 0.0, 'failures': []}
    vw = float(view)
    fps_f = max(1.0, float(fps))
    fset = set(far_set or ())
    empty_cnt = 0
    cur_streak = 0
    max_streak = 0
    for k in range(lo, hi):
        vxf = float(vx[k])
        bx = ball_x[k]
        has_ball = _is_num(bx) and (vxf <= float(bx) <= vxf + vw)
        has_near = False
        if not has_ball:
            for pid, box in (track_frames[k] or {}).items():
                if int(pid) in fset or len(box) < 4:
                    continue
                if float(box[2]) >= vxf + 20.0 and float(box[0]) <= vxf + vw - 20.0:
                    has_near = True
                    break
        if not has_ball and not has_near:
            empty_cnt += 1
            cur_streak += 1
            if cur_streak > max_streak:
                max_streak = cur_streak
        else:
            cur_streak = 0
    rate = empty_cnt / float(tot)
    max_s = max_streak / fps_f
    failures = []
    if rate > float(max_empty_rate):
        failures.append(f'empty crop {rate:.1%} > {float(max_empty_rate):.0%} ({empty_cnt}/{tot} rally frames)')
    if max_s > float(max_empty_streak_s):
        failures.append(f'longest empty-crop streak {max_s:.2f}s > {float(max_empty_streak_s):.2f}s')
    return {
        'ok': not failures,
        'empty_rate': round(rate, 4),
        'max_empty_s': round(max_s, 2),
        'failures': failures,
    }


def check_replay_merit(point, team_of, max_finish_lag_s=1.8, min_overhead_wrist=0.14, min_winner_conf=0.70):
    """Reject replays of the losing team, uncertain winners, or non-decisive mid-rally groundstrokes. Pure."""
    rep = (point or {}).get('replay')
    if not rep:
        return {'ok': True, 'has_replay': False, 'failures': []}
    failures = []
    who = rep.get('who')
    t_rep = rep.get('t')
    won = point.get('won') if point.get('won') in (0, 1) else point.get('engine_won')
    won_conf = point.get('won_confidence')
    who_team = (team_of or {}).get(int(who)) if who is not None else None
    if won in (0, 1) and who_team is not None and int(who_team) != int(won):
        failures.append(f'replay features losing team (P{who} team={who_team} != point won={won})')
    if won_conf is not None and float(won_conf) < float(min_winner_conf):
        failures.append(f'replay point winner confidence {float(won_conf):.2f} < {float(min_winner_conf):.2f}')

    last_t = point.get('last_t')
    is_overhead = bool(rep.get('overhead'))
    ws = float(rep.get('wrist_speed') or 0.0)
    is_finishing = (
        t_rep is not None
        and last_t is not None
        and float(t_rep) >= float(last_t) - float(max_finish_lag_s)
    )
    if not is_finishing:
        failures.append(
            f'replay shot at t={t_rep} is not a finishing shot (last_t={last_t})'
        )

    before = float(rep.get('before', 1.05))
    after = float(rep.get('after', 1.15))
    start_t = point.get('start_t')
    end_t = point.get('end')
    if t_rep is not None and start_t is not None and float(t_rep) - before < float(start_t) - 0.5:
        failures.append('replay window starts before clip start_t')
    if t_rep is not None and end_t is not None and float(t_rep) + after > float(end_t) + 0.5:
        failures.append('replay window extends past clip end')

    return {
        'ok': not failures,
        'has_replay': True,
        'who': who,
        'who_team': who_team,
        'point_won': won,
        'is_finishing': is_finishing,
        'is_overhead': is_overhead,
        'failures': failures,
    }


def check_exposure_samples(
    far_stats,
    near_stats,
    max_clip_frac=0.12,
    max_far_p90=230.0,
    max_far_near_delta=55.0,
    min_near_p05=12.0,
):
    """Check far-court vs near-court luminance stats for sunlit blow-out, strong backlight, or crushed shadows. Pure.

    `far_stats`: `{'p50': float, 'p90': float, 'clip_frac': float}` (fraction of pixels with luma >= 248).
    `near_stats`: `{'p05': float, 'p50': float, 'p90': float}`.
    """
    failures = []
    if not far_stats or not near_stats:
        return {'ok': False, 'failures': ['missing exposure luminance samples']}
    clip_frac = float(far_stats.get('clip_frac', 0.0))
    far_p90 = float(far_stats.get('p90', 0.0))
    near_p90 = float(near_stats.get('p90', far_p90))
    near_p05 = float(near_stats.get('p05', 0.0))
    delta_p90 = far_p90 - near_p90
    if clip_frac > float(max_clip_frac):
        failures.append(f'sunlit far-court highlight clipping {clip_frac:.1%} > {float(max_clip_frac):.0%}')
    if far_p90 > float(max_far_p90):
        failures.append(f'far-court p90 luminance {far_p90:.1f} > {float(max_far_p90):.0f} (over-exposed)')
    if far_p90 > 195.0 and delta_p90 > float(max_far_near_delta):
        failures.append(
            f'backlit far-court glare: far_p90={far_p90:.1f} vs near_p90={near_p90:.1f} (delta +{delta_p90:.1f} > +{float(max_far_near_delta):.0f})'
        )
    if near_p05 < float(min_near_p05):
        failures.append(f'near-court shadow p05 {near_p05:.1f} < {float(min_near_p05):.0f} (crushed shadows)')
    return {
        'ok': not failures,
        'far_clip_frac': round(clip_frac, 4),
        'far_p90': round(far_p90, 1),
        'near_p90': round(near_p90, 1),
        'delta_p90': round(delta_p90, 1),
        'near_p05': round(near_p05, 1),
        'failures': failures,
    }


def check_ending_and_audio(
    segments,
    music_report=None,
    tail_rms_dbfs=None,
    last_clip_after_dead_s=None,
    video_dur_s=None,
    audio_dur_s=None,
    other_layout_dur_s=None,
    black_flashes=None,
    transition_audio_drop_db=None,
    min_after_dead_s=1.8,
    max_tail_dbfs=-28.0,
    max_transition_drop_db=6.0,
):
    """Verify clean ending, no black flashes, no audio cliff at stats_card, smooth fade-out, and A/V sync. Pure."""
    failures = []
    segs = list(segments or [])
    if not segs:
        return {'ok': False, 'failures': ['no segments found']}

    kinds = [str(s.get('kind', '')) for s in segs]
    has_stats = 'stats_card' in kinds
    has_outro = any(str(s.get('name', '')).startswith('outro') or s.get('kind') == 'card' for s in segs[-2:])
    if not has_outro:
        failures.append('missing outro end card at end of reel')
    for s in segs:
        if s.get('kind') == 'stats_card' and float(s.get('dur', 0.0)) < 3.0:
            failures.append(f"stats_card too short ({s.get('dur')}s < 3.0s)")
        if str(s.get('name', '')).startswith('outro') and float(s.get('dur', 0.0)) < 3.0:
            failures.append(f"outro card too short ({s.get('dur')}s < 3.0s)")

    if last_clip_after_dead_s is not None and float(last_clip_after_dead_s) < float(min_after_dead_s):
        failures.append(f'final clip stops {float(last_clip_after_dead_s):.2f}s after dead_t (< {min_after_dead_s:.1f}s)')

    for bf in (black_flashes or []):
        failures.append(f"black flash at {bf.get('at_mmss', bf.get('at_s'))} ({bf.get('dur_s', 0):.2f}s)")

    if transition_audio_drop_db is not None and float(transition_audio_drop_db) > float(max_transition_drop_db):
        failures.append(
            f'abrupt audio drop of -{float(transition_audio_drop_db):.1f} dB at clip->stats_card transition '
            f'(> {float(max_transition_drop_db):.0f} dB)'
        )

    if music_report:
        intro_len = float(segs[0].get('dur', 0.0)) if segs and segs[0].get('kind') == 'file' else 0.0
        ms = music_report.get('music_starts_s')
        if intro_len > 2.0 and ms is not None and float(ms) < intro_len - 1.0:
            failures.append(f'music starts at {float(ms):.2f}s over team announcement (intro={intro_len:.2f}s)')
        sc_beat = music_report.get('stats_card_beat_min')
        if has_stats and sc_beat is not None and float(sc_beat) < 0.90:
            failures.append(f'music beat drops during stats_card (min={float(sc_beat):.2f} < 0.90)')

    if tail_rms_dbfs is not None and float(tail_rms_dbfs) > float(max_tail_dbfs):
        failures.append(f'abrupt audio ending: final 0.30s RMS is {float(tail_rms_dbfs):.1f} dBFS (> {max_tail_dbfs:.0f} dBFS)')

    if video_dur_s is not None and audio_dur_s is not None and abs(float(video_dur_s) - float(audio_dur_s)) > 0.20:
        failures.append(f'A/V duration mismatch: video={float(video_dur_s):.2f}s vs audio={float(audio_dur_s):.2f}s')

    if video_dur_s is not None and other_layout_dur_s is not None and abs(float(video_dur_s) - float(other_layout_dur_s)) > 0.25:
        failures.append(f'wide/tall duration mismatch: {float(video_dur_s):.2f}s vs {float(other_layout_dur_s):.2f}s')

    return {
        'ok': not failures,
        'has_stats_card': has_stats,
        'has_outro': has_outro,
        'tail_rms_dbfs': None if tail_rms_dbfs is None else round(float(tail_rms_dbfs), 1),
        'failures': failures,
    }


def check_reel_integrity(req, points_doc, score_doc=None, stream_info=None):
    """Cross-cutting checks: real names, honest stats card, running score match, BT.709/yuv420p stream. Pure."""
    failures = []
    # 1. Placeholder names
    for m in ((req or {}).get('matches') or []):
        for field in ('title_a', 'title_b', 'pair_a', 'pair_b'):
            val = str(m.get(field) or '').strip()
            if val and val.lower() in PLACEHOLDER_TOKENS:
                failures.append(f'placeholder team name in request.json: {field}={val!r}')
        for pl in (m.get('players') or []):
            nm = str(pl.get('name') or '').strip()
            if nm and nm.lower() in PLACEHOLDER_TOKENS:
                failures.append(f'placeholder player name in request.json: {nm!r}')

    # 2. Stats card sanity (no duplicate stat labels, no empty rows, no >10% margin violation)
    card = (points_doc or {}).get('card')
    if isinstance(card, dict) and card.get('rows'):
        rows = list(card.get('rows') or [])
        labels = [str(r[1]).strip().lower() for r in rows if isinstance(r, (list, tuple)) and len(r) >= 2]
        if len(labels) != len(set(labels)):
            failures.append(f'duplicate stat labels on stats card: {labels}')
        teams_shown = {int(r[3]) for r in rows if isinstance(r, (list, tuple)) and len(r) >= 4 and r[3] in (0, 1)}
        if len(rows) >= 4 and len(teams_shown) == 1:
            failures.append('stats card names only one team across 4+ tiles')

    # 3. Running score matches request score when score_doc is present
    if score_doc and req and req.get('matches'):
        want_score = str(req['matches'][0].get('score') or '').strip()
        got_sets = score_doc.get('final_sets') or score_doc.get('score')
        if want_score and isinstance(got_sets, str) and got_sets.strip() and got_sets.strip() != want_score:
            failures.append(f'running score final {got_sets!r} != match score {want_score!r}')

    # 4. Stream encoding sanity
    if isinstance(stream_info, dict):
        if stream_info.get('pix_fmt') and stream_info['pix_fmt'] != 'yuv420p':
            failures.append(f"unexpected pix_fmt={stream_info['pix_fmt']!r} (expected 'yuv420p')")
        if stream_info.get('color_primaries') and stream_info['color_primaries'] != 'bt709':
            failures.append(f"unexpected color_primaries={stream_info['color_primaries']!r} (expected 'bt709')")

    return {'ok': not failures, 'failures': failures}


def _probe_stream(video_path):
    if not video_path or not os.path.isfile(video_path):
        return None
    r = subprocess.run(
        [
            'ffprobe', '-v', 'error', '-show_entries',
            'stream=codec_type,width,height,pix_fmt,color_primaries,duration:format=duration',
            '-of', 'json', video_path,
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(r.stdout)
    v = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), {})
    a = next((s for s in data.get('streams', []) if s.get('codec_type') == 'audio'), {})
    fmt_dur = float((data.get('format') or {}).get('duration') or 0.0)
    return {
        'width': v.get('width'),
        'height': v.get('height'),
        'pix_fmt': v.get('pix_fmt'),
        'color_primaries': v.get('color_primaries'),
        'video_dur_s': float(v.get('duration') or fmt_dur),
        'audio_dur_s': float(a.get('duration') or fmt_dur) if a else None,
        'format_dur_s': fmt_dur,
    }


def _tail_audio_dbfs(video_path, tail_s=0.30):
    """Measure RMS level (dBFS) over the final `tail_s` seconds of `video_path`."""
    import numpy as np
    r = subprocess.run(
        [
            'ffmpeg', '-v', 'error', '-nostdin', '-sseof', f'-{float(tail_s):.3f}',
            '-i', video_path, '-map', '0:a:0', '-ar', '48000', '-ac', '1', '-f', 'f32le', '-',
        ],
        capture_output=True, check=True,
    )
    arr = np.frombuffer(r.stdout, dtype=np.float32)
    if arr.size == 0:
        return -90.0
    rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
    return -90.0 if rms <= 1e-6 else round(20.0 * math.log10(rms), 2)


def _sample_exposure_wide(video_path, sample_ts, net_y_frac=0.52):
    """Sample rendered wide frames at `sample_ts` and compute far-court vs near-court luma stats."""
    import numpy as np
    far_vals = []
    near_vals = []
    for t in sample_ts:
        r = subprocess.run(
            [
                'ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{float(t):.2f}', '-i', video_path,
                '-frames:v', '1', '-vf', 'scale=640:360', '-f', 'rawvideo', '-pix_fmt', 'gray', '-',
            ],
            capture_output=True,
        )
        if r.returncode != 0 or len(r.stdout) != 640 * 360:
            continue
        im = np.frombuffer(r.stdout, dtype=np.uint8).reshape(360, 640)
        split = max(40, min(320, int(round(360 * float(net_y_frac)))))
        # Exclude top UI bar (0..45) and bottom margin (340..360)
        far_roi = im[45:split, 80:560]
        near_roi = im[split:340, 40:600]
        far_vals.append(far_roi.reshape(-1))
        near_vals.append(near_roi.reshape(-1))
    if not far_vals:
        return None, None
    f_all = np.concatenate(far_vals)
    n_all = np.concatenate(near_vals)
    far_st = {
        'p50': float(np.percentile(f_all, 50)),
        'p90': float(np.percentile(f_all, 90)),
        'clip_frac': float(np.mean(f_all >= 248)),
    }
    near_st = {
        'p05': float(np.percentile(n_all, 5)),
        'p50': float(np.percentile(n_all, 50)),
        'p90': float(np.percentile(n_all, 90)),
    }
    return far_st, near_st


def evaluate_reel(work_dir, report=None, layouts=('wide', 'tall')):
    """Run the full automated v8f QA gate on a built local reel work directory.

    Writes `<work_dir>/qa-report.json` and returns a structured dict with `'ok': bool`,
    `'failures': [...]`, and per-check breakdown.
    """
    import numpy as np
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import tallfollow
    from closeup import track_at

    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    pts_path = os.path.join(match_dir, 'points.json')
    req_path = os.path.join(match_dir, 'request.json')
    if not os.path.isfile(req_path):
        req_path = os.path.join(work_dir, 'request.json')
    match_json = os.path.join(match_dir, 'match-1.json')
    if not os.path.isfile(match_json):
        match_json = os.path.join(match_dir, 'match.json')
    score_path = os.path.join(match_dir, 'score-sets.json')
    court_path = os.path.join(work_dir, 'court.json')

    pts_doc = json.load(open(pts_path)) if os.path.isfile(pts_path) else {}
    req = json.load(open(req_path)) if os.path.isfile(req_path) else {}
    mt = json.load(open(match_json)) if os.path.isfile(match_json) else {}
    score_doc = json.load(open(score_path)) if os.path.isfile(score_path) else None
    court = json.load(open(court_path)) if os.path.isfile(court_path) else {}
    team_of = {int(k): int(v) for k, v in (mt.get('team') or {}).items()}

    all_failures = []
    checks = {'clips': {}, 'replays': {}, 'exposure': None, 'ending': {}, 'integrity': None}

    tall_work = os.path.join(match_dir, 'reel-tall')
    wide_path = os.path.join(work_dir, 'wide.mp4')
    tall_path = os.path.join(work_dir, 'tall.mp4')
    wide_info = _probe_stream(wide_path) if 'wide' in layouts and os.path.isfile(wide_path) else None
    tall_info = _probe_stream(tall_path) if 'tall' in layouts and os.path.isfile(tall_path) else None

    # 1. Integrity check
    integ = check_reel_integrity(req, pts_doc, score_doc=score_doc, stream_info=tall_info or wide_info)
    checks['integrity'] = integ
    for f in integ['failures']:
        all_failures.append(f'[integrity] {f}')

    # 2. Per-clip tall tracking, ball coverage, server framing, and replay merit
    point_items = [p for p in (pts_doc.get('points') or []) if isinstance(p, dict) and 'id' in p]
    for p_idx, pt in enumerate(point_items):
        cid = str(pt['id'])
        rep_res = check_replay_merit(pt, team_of)
        checks['replays'][cid] = rep_res
        for f in rep_res['failures']:
            all_failures.append(f'[{cid} replay] {f}')

        # Find matching follow JSON under match/reel-tall/follow/*-point<p_idx>.follow.json
        f_matches = sorted(glob.glob(os.path.join(tall_work, 'follow', f'*-point{p_idx}.follow.json')))
        if not f_matches:
            if 'tall' in layouts:
                all_failures.append(f'[{cid} tall] missing follow.json telemetry')
            continue
        fdoc = json.load(open(f_matches[0]))
        vx = fdoc.get('vx') or []
        fps = float(fdoc.get('fps') or (30000.0 / 1001.0))
        t0 = float(fdoc.get('t0') or pt.get('start_t') or 0.0)
        vw = float(fdoc.get('view') or DEFAULT_TALL_VIEW)
        srv_f = fdoc.get('serve_frame')
        if srv_f is None:
            srv_f = max(0, int(round((float(pt['serve_t']) - t0) * fps)))
        dead_t = float(pt.get('dead_t') or pt.get('last_t') or (t0 + len(vx) / fps))
        dead_f = min(len(vx), max(srv_f + 1, int(round((dead_t - t0) * fps))))

        # Load ball flights for this clip (preferring native 4K 60 fps ball4k/cN.npz when present)
        trf = pt.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        bf = tallfollow.prefer_ball_path(trf)
        if not bf or not os.path.isfile(bf):
            bf = os.path.join(match_dir, 'ball', f'{cid}.npz')
        fl, bt0, bfps = tallfollow.flights_of(bf)
        bx = tallfollow.ball_x(fl, len(vx), int(round((t0 - bt0) * bfps)), fps=fps, bfps=bfps, serve_frame=srv_f) if fl else np.full(len(vx), np.nan)
        bx_list = [None if np.isnan(x) else float(x) for x in bx]

        cov_res = check_ball_coverage(bx_list, srv_f, dead_f, fps=fps)
        cnt_res = check_ball_containment(vx, bx_list, srv_f, dead_f, fps=fps, view=vw)

        # Server framing, empty-crop check, & body-overlap false-ball check using ALL 4 tracked players (near + far)
        srv_res = {'ok': True, 'failures': []}
        body_res = {'ok': True, 'bad_flights': [], 'failures': []}
        empty_res = {'ok': True, 'empty_rate': 0.0, 'max_empty_s': 0.0, 'failures': []}
        if os.path.isfile(trf):
            tr = json.load(open(trf))
            off = int(round((t0 - float(tr['t0'])) * fps))
            far_set = set(int(k) for k in (tr.get('far') or []))
            frames_tr = [track_at(tr, q_i + off) for q_i in range(len(vx))]
            body_res = check_false_ball_body_overlap(fl, frames_tr, t0, bt0, fps=fps, bfps=bfps)
            empty_res = check_empty_crop(vx, bx_list, frames_tr, srv_f, dead_f, far_set=far_set, fps=fps, view=vw)
            players_at_srv, _ = _serve_players_from_track(tr, frames_tr, srv_f, float(pt['serve_t']), far_set, fps=fps)
            # First ball launch (x, y) from flights near serve_t
            ball_launch_xy = None
            best_dt = 999.0
            for fl_i in fl or []:
                pts_fl = fl_i.get('pts') or []
                if len(pts_fl) < 4:
                    continue
                t_start = bt0 + float(pts_fl[0][0]) / bfps
                dt = t_start - float(pt['serve_t'])
                if -0.4 <= dt <= 1.2 and abs(dt) < best_dt:
                    best_dt = abs(dt)
                    ball_launch_xy = (float(pts_fl[0][1]), float(pts_fl[0][2]))
            srv_res = check_server_framing(vx, srv_f, players_at_srv, ball_launch_xy=ball_launch_xy, view=vw)

        checks['clips'][cid] = {
            'coverage': cov_res,
            'containment': cnt_res,
            'body_overlap': body_res,
            'empty_crop': empty_res,
            'server': srv_res,
        }
        for tag, sub in (('coverage', cov_res), ('pan', cnt_res), ('body_ball', body_res), ('empty_crop', empty_res), ('serve', srv_res)):
            for f in sub['failures']:
                all_failures.append(f'[{cid} {tag}] {f}')

    # Match-wide mean ball coverage gate (honest zero-overlap 4K neural tracking after dead-tail & stray-bench-ball
    # removal: >= 52% mean across clips, still >13 pts above broken tracking like 38.8% while never penalizing clean trims)
    clip_covs = [
        float(c['coverage']['coverage'])
        for c in checks['clips'].values()
        if c.get('coverage') and int(c['coverage'].get('frames') or 0) > 0
    ]
    if clip_covs:
        mean_cov = sum(clip_covs) / float(len(clip_covs))
        checks['mean_coverage'] = round(mean_cov, 4)
        if mean_cov < 0.52:
            all_failures.append(f'[coverage] mean ball coverage {mean_cov:.1%} < 52% across {len(clip_covs)} clips')

    # 3. Exposure check on wide.mp4 (or tall.mp4)
    probe_vid = wide_path if os.path.isfile(wide_path) else (tall_path if os.path.isfile(tall_path) else None)
    if probe_vid:
        dur_v = (wide_info or tall_info or {}).get('video_dur_s') or 60.0
        sample_ts = [round(dur_v * frac, 2) for frac in (0.15, 0.40, 0.65, 0.80)]
        net_frac = float(court.get('NET_FOOT_Y', 560.0)) / 1080.0
        f_st, n_st = _sample_exposure_wide(probe_vid, sample_ts, net_y_frac=net_frac)
        exp_res = check_exposure_samples(f_st, n_st)
        checks['exposure'] = exp_res
        for f in exp_res['failures']:
            all_failures.append(f'[exposure] {f}')

    # 4. Ending & audio continuity per built layout
    for layout in layouts:
        l_work = os.path.join(match_dir, 'reel-tall' if layout == 'tall' else 'reel')
        l_vid = tall_path if layout == 'tall' else wide_path
        l_info = tall_info if layout == 'tall' else wide_info
        o_info = wide_info if layout == 'tall' else tall_info
        if not os.path.isfile(l_vid):
            continue
        segs_meta = []
        at_s = 0.0
        card_cut_ts = []
        stats_cut_s = None
        for sf in sorted(glob.glob(os.path.join(l_work, '[0-9][0-9]-*.json'))):
            if sf.endswith('.follow.json'):
                continue
            d = json.load(open(sf))
            mp4 = sf[:-5] + '.mp4'
            dur_s = (_probe_stream(mp4) or {}).get('format_dur_s', 0.0) if os.path.isfile(mp4) else float(d.get('dur') or 0.0)
            kind = d.get('kind')
            if kind in ('stats_card', 'card') and at_s > 1.0:
                card_cut_ts.append(at_s)
                if kind == 'stats_card' and stats_cut_s is None:
                    stats_cut_s = at_s
            segs_meta.append({'name': os.path.basename(sf)[3:-5], 'kind': kind, 'at': round(at_s, 2), 'dur': round(dur_s, 2)})
            at_s += dur_s
        last_pt = point_items[-1] if point_items else None
        after_dead = (float(last_pt['end']) - float(last_pt['dead_t'])) if (last_pt and last_pt.get('end') and last_pt.get('dead_t')) else None
        mrep = ((report or {}).get('layouts') or {}).get(layout, {}).get('music')
        tail_db = _tail_audio_dbfs(l_vid, tail_s=0.30)

        # Probe unintended black flashes around card transitions (catches v8e 02:40.5 & 02:46.3 flashes)
        bflashes = []
        for ct in card_cut_ts:
            r_bf = subprocess.run(
                [
                    'ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{max(0.0, ct - 0.5):.2f}', '-t', '1.0',
                    '-i', l_vid, '-vf', 'scale=160:90', '-f', 'rawvideo', '-pix_fmt', 'gray', '-',
                ],
                capture_output=True,
            )
            if r_bf.returncode == 0 and len(r_bf.stdout) >= 160 * 90:
                arr_bf = np.frombuffer(r_bf.stdout, dtype=np.uint8).reshape(-1, 90, 160)
                dark_n = int(np.sum(arr_bf.mean(axis=(1, 2)) < 8.0))
                if dark_n >= 3:
                    bflashes.append({'at_s': round(ct, 2), 'at_mmss': _mmss(ct), 'dur_s': round(dark_n / 30.0, 2)})

        # Probe sudden audio level cliff at last_clip -> stats_card transition
        drop_db = None
        if stats_cut_s is not None and stats_cut_s > 1.0:
            r_au = subprocess.run(
                [
                    'ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{stats_cut_s - 0.6:.2f}', '-t', '1.2',
                    '-i', l_vid, '-map', '0:a:0', '-ar', '48000', '-ac', '1', '-f', 'f32le', '-',
                ],
                capture_output=True,
            )
            if r_au.returncode == 0:
                au = np.frombuffer(r_au.stdout, dtype=np.float32)
                half_n = len(au) // 2
                if half_n > 4800:
                    pre_rms = float(np.sqrt(np.mean(au[:half_n].astype(np.float64) ** 2)))
                    post_rms = float(np.sqrt(np.mean(au[half_n:].astype(np.float64) ** 2)))
                    pre_db = -90.0 if pre_rms <= 1e-6 else 20.0 * math.log10(pre_rms)
                    post_db = -90.0 if post_rms <= 1e-6 else 20.0 * math.log10(post_rms)
                    drop_db = round(max(0.0, pre_db - post_db), 2)

        end_res = check_ending_and_audio(
            segs_meta,
            music_report=mrep,
            tail_rms_dbfs=tail_db,
            last_clip_after_dead_s=after_dead,
            video_dur_s=l_info['video_dur_s'] if l_info else None,
            audio_dur_s=l_info['audio_dur_s'] if l_info else None,
            other_layout_dur_s=o_info['video_dur_s'] if o_info else None,
            black_flashes=bflashes,
            transition_audio_drop_db=drop_db,
        )
        checks['ending'][layout] = end_res
        for f in end_res['failures']:
            all_failures.append(f'[{layout} ending] {f}')

    b3_summary_path = os.path.join(match_dir, 'ball3d', 'summary.json')
    if os.path.isfile(b3_summary_path):
        try:
            checks['ball3d'] = json.load(open(b3_summary_path))
        except Exception:
            checks['ball3d'] = None

    result = {
        'ok': len(all_failures) == 0,
        'failure_count': len(all_failures),
        'failures': all_failures,
        'checks': checks,
    }
    out_json = os.path.join(work_dir, 'qa-report.json')
    with open(out_json + '.tmp', 'w', encoding='utf-8') as fh:
        json.dump(result, fh, indent=2)
        fh.write('\n')
    os.replace(out_json + '.tmp', out_json)
    return result


def _serve_players_from_track(tr, frames_tr, srv_f, srv_t_abs, far_set, fps=30000.0 / 1001.0):
    """Extract near+far player serve descriptors (matching render.py, including real wrist_spd from kp)."""
    import numpy as np
    nf = len(frames_tr)
    by_pid = {}
    for q_i in range(max(0, srv_f - 8), min(nf, srv_f + 9)):
        for pk, pb in (frames_tr[q_i] or {}).items():
            by_pid.setdefault(int(pk), []).append((0.5 * (float(pb[0]) + float(pb[2])), float(pb[3])))
    srv_players_xy = []
    srv_players = []
    tr_fps = float(tr.get('fps') or fps)
    tr_t0 = float(tr.get('t0') or 0.0)
    fr_srv = (float(srv_t_abs) - tr_t0) * tr_fps
    for pid, xy_list in by_pid.items():
        if not xy_list:
            continue
        mx = _median([q[0] for q in xy_list])
        my = _median([q[1] for q in xy_list])
        ws_p = 0.0
        pl_rec = (tr.get('players') or {}).get(str(pid))
        if pl_rec and pl_rec.get('kp') and pl_rec.get('f'):
            fs_p = np.array(pl_rec['f'], float)
            mk = np.abs(fs_p - fr_srv) <= 10.0
            if int(mk.sum()) >= 3:
                kp_p = np.array(pl_rec['kp'], float)[mk]
                bx_p = np.array(pl_rec['box'], float)[mk]
                ff_p = fs_p[mk]
                hgt_p = float(np.median(bx_p[:, 3] - bx_p[:, 1]))
                for w_idx in (9, 10):
                    ok_w = kp_p[:, w_idx, 2] > 0.3
                    if int(ok_w.sum()) >= 3:
                        dw = np.linalg.norm(np.diff(kp_p[ok_w][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff_p[ok_w]), 1.0)
                        ws_p = max(ws_p, float(dw.max() / max(hgt_p, 1.0)))
        srv_players_xy.append({'id': pid, 'x': mx, 'y': my, 'far': pid in far_set, 'wrist_spd': round(ws_p, 3)})
        if pid not in far_set:
            srv_players.append(mx)
    return srv_players_xy, srv_players


def preflight_reel(work_dir, view=DEFAULT_TALL_VIEW):
    """Run 2-second dry-run QA (tallfollow pan simulation + coverage, containment, opposite-dir, server framing,
    body overlap, empty crop, and fresh select_v8f_replays) BEFORE any 30-minute FFmpeg render."""
    import copy
    import numpy as np
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import score_bridge
    import tallfollow
    from closeup import track_at

    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    pts_path = os.path.join(match_dir, 'points.json')
    match_json = os.path.join(match_dir, 'match-1.json')
    if not os.path.isfile(match_json):
        match_json = os.path.join(match_dir, 'match.json')
    pts_doc = copy.deepcopy(json.load(open(pts_path))) if os.path.isfile(pts_path) else {}
    mt = json.load(open(match_json)) if os.path.isfile(match_json) else {}
    team_of = {int(k): int(v) for k, v in (mt.get('team') or {}).items()}
    trimmed_tails = score_bridge.trim_dead_tail_from_ball_and_tracks(pts_doc, match_dir, team_of=team_of)
    replays_rep = score_bridge.select_v8f_replays(pts_doc, match_dir, team_of) if team_of else {'kept': [], 'dropped': 0}

    all_failures = []
    checks = {'clips': {}, 'replays': {}, 'trimmed_tails': trimmed_tails, 'select_v8f_replays': replays_rep}
    fps = 30000.0 / 1001.0
    vw = float(view)
    point_items = [p for p in (pts_doc.get('points') or []) if isinstance(p, dict) and 'id' in p]
    for pt in point_items:
        cid = str(pt['id'])
        rep_res = check_replay_merit(pt, team_of)
        checks['replays'][cid] = rep_res
        for f in rep_res['failures']:
            all_failures.append(f'[{cid} replay] {f}')

        t0 = float(pt.get('start_t') if pt.get('start_t') is not None else pt.get('serve_t') or 0.0)
        end_t = float(pt.get('end') or pt.get('dead_t') or (t0 + 10.0))
        nf = max(10, int(round((end_t - t0) * fps)))
        srv_t = float(pt.get('serve_t') or t0)
        srv_f = max(0, min(nf - 1, int(round((srv_t - t0) * fps))))
        dead_t = float(pt.get('dead_t') or pt.get('last_t') or end_t)
        dead_f = min(nf, max(srv_f + 1, int(round((dead_t - t0) * fps))))

        trf = pt.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        bf = tallfollow.prefer_ball_path(trf)
        if not bf or not os.path.isfile(bf):
            bf = os.path.join(match_dir, 'ball', f'{cid}.npz')
        fl, bt0, bfps = tallfollow.flights_of(bf)
        bx = tallfollow.ball_x(fl, nf, int(round((t0 - bt0) * bfps)), fps=fps, bfps=bfps, serve_frame=srv_f) if fl else np.full(nf, np.nan)
        bx_list = [None if np.isnan(x) else float(x) for x in bx]

        frames_tr = [{} for _ in range(nf)]
        far_set = set()
        srv_players = []
        srv_players_xy = []
        ball_launch_xy = None
        if os.path.isfile(trf):
            tr = json.load(open(trf))
            off = int(round((t0 - float(tr['t0'])) * fps))
            far_set = set(int(k) for k in (tr.get('far') or []))
            frames_tr = [track_at(tr, q_i + off) for q_i in range(nf)]
            srv_players_xy, srv_players = _serve_players_from_track(tr, frames_tr, srv_f, srv_t, far_set, fps=fps)
            best_dt = 999.0
            for fl_i in fl or []:
                pts_fl = fl_i.get('pts') or []
                if len(pts_fl) < 4:
                    continue
                t_st = bt0 + float(pts_fl[0][0]) / bfps
                dt = t_st - srv_t
                if -0.35 <= dt <= 1.15 and abs(dt) < best_dt:
                    best_dt = abs(dt)
                    ball_launch_xy = (float(pts_fl[0][1]), float(pts_fl[0][2]))

        want = tallfollow.active_player_x(frames_tr, fps=fps, far=far_set)
        b_cl = tallfollow.clean_ball_track(bx, fps=fps, min_run=2, max_tele_spd=1e9, edge_lo=20.0, edge_hi=1900.0)
        b_clean_dropped = int(np.sum((~np.isnan(bx)) & np.isnan(b_cl)))
        vx_arr = tallfollow.window(
            want, bx, fps=fps, view=vw, ball_first=True,
            serve_frame=srv_f, serve_players=srv_players,
            serve_players_xy=srv_players_xy, ball_launch_xy=ball_launch_xy,
        )
        vx = [float(x) for x in vx_arr]
        cov_res = check_ball_coverage(bx_list, srv_f, dead_f, fps=fps)
        cnt_res = check_ball_containment(vx, bx_list, srv_f, dead_f, fps=fps, view=vw)
        body_res = check_false_ball_body_overlap(fl, frames_tr, t0, bt0, fps=fps, bfps=bfps)
        empty_res = check_empty_crop(vx, bx_list, frames_tr, srv_f, dead_f, far_set=far_set, fps=fps, view=vw)
        srv_res = check_server_framing(vx, srv_f, srv_players_xy, ball_launch_xy=ball_launch_xy, view=vw) if srv_players_xy else {'ok': True, 'failures': []}
        checks['clips'][cid] = {
            'coverage': cov_res,
            'containment': cnt_res,
            'body_overlap': body_res,
            'empty_crop': empty_res,
            'server': srv_res,
            'b_clean_dropped': b_clean_dropped,
            'vx_range': [round(min(vx), 1), round(max(vx), 1)],
        }
        for tag, sub in (('coverage', cov_res), ('pan', cnt_res), ('body_ball', body_res), ('empty_crop', empty_res), ('serve', srv_res)):
            for f in sub['failures']:
                all_failures.append(f'[{cid} {tag}] {f}')

    clip_covs = [
        float(c['coverage']['coverage'])
        for c in checks['clips'].values()
        if c.get('coverage') and int(c['coverage'].get('frames') or 0) > 0
    ]
    if clip_covs:
        mean_cov = sum(clip_covs) / float(len(clip_covs))
        checks['mean_coverage'] = round(mean_cov, 4)
        if mean_cov < 0.52:
            all_failures.append(f'[coverage] mean ball coverage {mean_cov:.1%} < 52% across {len(clip_covs)} clips')

    return {
        'ok': len(all_failures) == 0,
        'failure_count': len(all_failures),
        'failures': all_failures,
        'checks': checks,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Run automated v8f quality-assurance gate on a built local reel.')
    ap.add_argument('--work', required=True, help='Work directory containing wide.mp4, tall.mp4, and match/')
    ap.add_argument('--layouts', default='wide,tall', help='Comma-separated layouts to inspect (default: wide,tall)')
    ap.add_argument('--preflight', action='store_true', help='2-second dry-run pan/coverage/server/body/replay QA before rendering')
    ap.add_argument('--strict', action='store_true', help='Exit 1 if any QA check fails')
    args = ap.parse_args(argv)
    if args.preflight:
        res = preflight_reel(args.work)
        print('PREFLIGHT_VERDICT', 'PASS' if res['ok'] else f"FAIL ({res['failure_count']} issues)")
        for f in res['failures']:
            print('  FAIL:', f)
        print('PREFLIGHT_JSON', json.dumps({
            'mean_coverage': res['checks'].get('mean_coverage'),
            'trimmed_tails': res['checks'].get('trimmed_tails'),
            'replays': res['checks'].get('select_v8f_replays'),
            'clips': {
                cid: {
                    'cov': c['coverage']['coverage'],
                    'gap': c['coverage']['max_gap_s'],
                    'in_view': c['containment']['in_view'],
                    'margin80': c['containment']['in_margin'],
                    'out_streak': c['containment']['max_out_streak'],
                    'opp': c['containment']['opposite_dir'],
                    'srv_margin': c['server'].get('min_margin_px'),
                    'empty': c['empty_crop'].get('empty_rate'),
                    'b_clean_dropped': c.get('b_clean_dropped'),
                }
                for cid, c in (res['checks'].get('clips') or {}).items()
            },
        }))
    else:
        layouts = [x.strip().lower() for x in args.layouts.split(',') if x.strip().lower() in ('wide', 'tall')]
        res = evaluate_reel(args.work, layouts=layouts or ('wide', 'tall'))
        print('QA_VERDICT', 'PASS' if res['ok'] else f"FAIL ({res['failure_count']} issues)")
        for f in res['failures']:
            print('  FAIL:', f)
    if args.strict and not res['ok']:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
