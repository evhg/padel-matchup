"""Automated, blocking v8f quality-assurance gate for every Kicksmash highlight reel.

Runs automatically at the end of `local_finish.py` (and before any production Modal delivery),
enforcing Standing Order 10 ("a reel below the v8 standard is not shown even to the players").

Catches every failure mode found in v8e owner review plus adjacent unseen-4K-match regressions
WITHOUT waiting for a human to watch the reel first:
  1. Ball-track coverage gate: catches 1080p/sun-glare blindness so a 30%-frame scorecard can
     never mask 70% off-screen play.
  2. Play gate of the tall reel (`check_play_framing`): round each near hit the hitter is in the
     window, also at a hit that is only heard or worked out; the ball is not outside it for long where
     its place is known, nor the play where it is not; and the window neither jumps nor leaves the
     picture nor ends before the clip. It says for which share of a point it could judge. How near the ball is to
     the middle (`check_ball_containment`) is only a number in the report. What cannot be judged for
     lack of data is NOT JUDGED with the reason, and that is no pass.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import last_shot

W_DESIGN = 1920.0
DEFAULT_TALL_VIEW = 920.0
SCORE_CARDS = {'finalscore': 'final score', 'lastscore': 'last score'}      # the parts of score_card.py: the typed result, or the last sure score on film

PLACEHOLDER_TOKENS = {
    'pair a', 'pair b', 'team a', 'team b', 'white', 'black', 'blue', 'red',
    'green', 'yellow', 'orange', 'grey', 'gray', 'player 1', 'player 2',
    'player 3', 'player 4', 'unknown', 'tbd',
}


def _each_view(view):
    """Whether `view` has a width for each frame (a list or an array, also an empty one), and is not one number. Text is no list."""
    return hasattr(view, '__len__') and not isinstance(view, (str, bytes)) and getattr(view, 'ndim', 1) > 0


def _view_at(view, k):
    """The width of the window at frame `k`: `view` is one number, or one number for each frame (`tallfollow.plan_play`).
    Before the first and after the last frame the first and the last width count; an empty list gives the usual width."""
    if not _each_view(view):
        return float(view)
    return float(view[min(max(int(k), 0), len(view) - 1)]) if len(view) else float(DEFAULT_TALL_VIEW)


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
    min_center60=0.80,
    max_opp_rate=0.10,
    corner_px=300.0,
    max_corner_drift=250.0,
):
    """Check ball containment, centering, opposite-direction pan, and corner-abandonment across a rally. Pure."""
    vx_l = [] if vx is None else vx
    bx_l = [] if ball_x is None else ball_x
    n = min(len(vx_l), len(bx_l))
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx)))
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
        vw = _view_at(view, k)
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
        # the way of the middle: a window that only widens moves its left edge, but it does not pan
        dv = (float(vx[k + step]) - float(vx[k]) + 0.5 * (_view_at(view, k + step) - _view_at(view, k))) / float(step)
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
            # the right edge is the one that leaves this corner
            k_min = min(range(i0, check_end), key=lambda k: float(vx[k]) + _view_at(view, k))
            min_vx = float(vx[k_min])
            drift = (float(vx[i0]) - min_vx) + (_view_at(view, i0) - _view_at(view, k_min))
            if drift > float(max_corner_drift) and min_vx < (W_DESIGN - _view_at(view, k_min) - 320.0):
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
    serving_team=None,
    team_of=None,
    track_frames=None,
    view=DEFAULT_TALL_VIEW,
    margin_px=100.0,
    fps=30.0,
    first_ball_x=None,
    max_center_offset_px=260.0,
    min_body_in_frac=0.90,
):
    """Verify the actual server (from ALL 4 players, near or far) is cleanly framed & unclipped at serve.

    Upgraded QA v2.1:
    - Uses explicit `server_id` first; when `serving_team` + `team_of` are known (from `score-sets.json`),
      restricts candidates to the true serving team so a receiver's racket motion NEVER hijacks server identity (c1 00:28).
    - Cross-checks `ball_launch_xy` against real serve wrist motion so distant returns/stray balls cannot hijack server ID.
    - Checks EVERY frame across `[0 .. serve_idx + 0.8s]` (including live `track_frames[k][pid]` boxes when supplied)
      to catch servers who are off-screen or half cut off before or right after serve contact (00:28 & 01:18).
    Pure.
    """
    if vx is None or len(vx) == 0:
        return {'ok': False, 'failures': ['empty VX array']}
    n_vx = len(vx)
    s_idx = max(0, min(n_vx - 1, int(serve_idx)))
    plist_all = list(players_at_serve or [])
    if not plist_all:
        return {'ok': False, 'failures': ['no tracked players at serve_t']}

    plist = plist_all
    untracked_far_serve = False
    if serving_team in (0, 1) and isinstance(team_of, dict) and team_of:
        team_cands = [p for p in plist_all if int(team_of.get(int(p['id']), -1)) == int(serving_team)]
        if team_cands:
            plist = team_cands
        else:
            far_unlab = [p for p in plist_all if bool(p.get('far')) and int(p['id']) < 0]
            if far_unlab:
                plist = far_unlab
            else:
                untracked_far_serve = True

    vx0 = float(vx[0])
    vxs = float(vx[s_idx])
    fps_f = max(float(fps), 1.0)
    post_idx = min(n_vx - 1, s_idx + max(1, int(round(0.80 * fps_f))))
    vx_post = float(vx[post_idx])
    vw0, vw = _view_at(view, 0), _view_at(view, s_idx)      # the width at the first frame and at the serve
    launch_lo, launch_hi = min(vxs, vx_post) - 10.0, max(vxs + vw, vx_post + _view_at(view, post_idx)) + 10.0

    if untracked_far_serve and server_id is None:
        # Far team is serving and YOLO/who.py only tracked the near receiving pair (AH128 c4 01:40):
        # NEVER grade a receiving-team player as the server! Verify the crop covers the far baseline [640, 1280].
        failures = []
        far_lo, far_hi = 640.0, 1280.0
        tol_px = 25.0
        step_k = max(1, int(round(fps_f / 10.0)))
        sample_ks = sorted(set(list(range(0, post_idx + 1, step_k)) + [0, s_idx, post_idx]))
        worst_miss = None
        for k in sample_ks:
            vxq, vwq = float(vx[k]), _view_at(view, k)
            if vwq >= (far_hi - far_lo):
                miss_l = max(0.0, vxq - (far_lo + tol_px))
                miss_r = max(0.0, (far_hi - tol_px) - (vxq + vwq))
                miss = max(miss_l, miss_r)
            else:
                miss = max(0.0, abs((vxq + 0.5 * vwq) - 960.0) - 140.0)
            if miss > 0.0 and (worst_miss is None or miss > worst_miss[0]):
                worst_miss = (miss, k, vxq, vwq)
        if worst_miss is not None:
            _ms, wk, wvx, wvw = worst_miss
            failures.append(
                f"far team serving (serving_team={serving_team}, no tracked player on team {serving_team}) "
                f"but crop [{wvx:.0f},{wvx + wvw:.0f}] at +{wk / fps_f:.2f}s misses far baseline [640,1280]"
            )
        if _is_num(first_ball_x):
            fbx = float(first_ball_x)
            if not launch_lo <= fbx <= launch_hi:
                failures.append(
                    f"serve launch ball (x={fbx:.0f}) OFF SCREEN at serve (crop=[{vxs:.0f},{vxs + vw:.0f}])"
                )
        return {
            'ok': not failures,
            'server_id': None,
            'server_far': True,
            'server_x': 960.0,
            'how': 'untracked_far_baseline',
            'serving_team': serving_team,
            'vx_start': round(vx0, 1),
            'vx_serve': round(vxs, 1),
            'vx_post': round(vx_post, 1),
            'min_margin_px': round(min(960.0 - vx0, (vx0 + vw0) - 960.0), 1),
            'min_body_frac': 1.0 if not worst_miss else 0.0,
            'worst_off_center_px': round(max(abs((vx0 + 0.5 * vw0) - 960.0), abs((vxs + 0.5 * vw) - 960.0)), 1),
            'edge_clipped_sensor': False,
            'players_at_serve': [
                {
                    'id': int(p['id']), 'x': round(float(p['x']), 1), 'y': round(float(p['y']), 1),
                    'far': bool(p.get('far')), 'ws': float(p.get('wrist_spd') or 0.0),
                }
                for p in plist_all
            ],
            'failures': failures,
        }

    chosen = None
    how = 'unknown'
    if server_id is not None:
        chosen = next((p for p in plist_all if int(p['id']) == int(server_id)), None)
        how = 'explicit'
    if chosen is None and ball_launch_xy is not None and len(ball_launch_xy) >= 2:
        bx, by = float(ball_launch_xy[0]), float(ball_launch_xy[1])
        cand = min(plist, key=lambda p: math.hypot(float(p['x']) - bx, 1.4 * (float(p['y']) - by)))
        cand_d = math.hypot(float(cand['x']) - bx, 1.4 * (float(cand['y']) - by))
        top_ws = max(plist, key=lambda p: float(p.get('wrist_spd') or 0.0))
        if cand_d <= 340.0 or float(top_ws.get('wrist_spd') or 0.0) < 0.08:
            if (
                int(cand['id']) != int(top_ws['id'])
                and float(top_ws.get('wrist_spd') or 0.0) >= 0.12
                and float(cand.get('wrist_spd') or 0.0) < 0.45 * float(top_ws.get('wrist_spd') or 0.0)
                and cand_d > 160.0
            ):
                chosen = top_ws
                how = 'wrist_override'
            else:
                chosen = cand
                how = 'ball_launch_2d'
        else:
            chosen = top_ws
            how = 'wrist_motion'
    if chosen is None:
        chosen = max(plist, key=lambda p: float(p.get('wrist_spd') or 0.0))
        how = 'wrist_motion'

    pid_c = int(chosen['id'])
    sx = float(chosen['x'])
    dist0 = min(sx - vx0, (vx0 + vw0) - sx)
    dists = min(sx - vxs, (vxs + vw) - sx)
    min_dist = min(dist0, dists)
    eff_margin = min(float(margin_px), max(40.0, sx - 12.0), max(40.0, W_DESIGN - 12.0 - sx))
    failures = []
    if (
        serving_team in (0, 1)
        and isinstance(team_of, dict)
        and pid_c in team_of
        and int(team_of[pid_c]) != int(serving_team)
    ):
        failures.append(
            f"server P{pid_c} belongs to team {team_of[pid_c]} != serving_team {serving_team} (framed receiver instead of server)"
        )
    if min_dist < 0.0:
        failures.append(
            f"server P{pid_c} ({'far' if chosen.get('far') else 'near'}, x={sx:.0f}) OFF SCREEN at serve "
            f"(VX={vx0:.0f}..{vxs:.0f}, crop=[{vxs:.0f},{vxs + vw:.0f}])"
        )
    elif min_dist < eff_margin:
        failures.append(
            f"server P{pid_c} ({'far' if chosen.get('far') else 'near'}, x={sx:.0f}) too close to edge "
            f"({min_dist:.0f}px < {int(round(eff_margin))}px margin)"
        )

    # Full human bounding-box check across [0 .. serve_idx + 0.80s] (catches 01:18 half cut-off human at 78.3-78.7!)
    min_body_frac = 1.0
    worst_body_info = None
    med_box = chosen.get('box')
    has_med_box = (med_box is not None and len(med_box) >= 4)
    edge_clipped_sensor = bool(
        has_med_box and (float(med_box[0]) <= 15.0 or float(med_box[2]) >= W_DESIGN - 15.0)
    )
    if edge_clipped_sensor:
        vx_r, vw_r = min(((vx0, vw0), (vxs, vw)), key=lambda e: e[0] + e[1])
        if float(med_box[2]) >= W_DESIGN - 15.0 and vx_r < (W_DESIGN - vw_r - 20.0):
            failures.append(
                f"right-edge sensor-clipped server P{pid_c} not pinned to right crop edge (VX={vx_r:.0f} < {W_DESIGN - vw_r - 20.0:.0f})"
            )
        if float(med_box[0]) <= 15.0 and max(vx0, vxs) > 20.0:
            failures.append(
                f"left-edge sensor-clipped server P{pid_c} not pinned to left crop edge (VX={max(vx0, vxs):.0f} > 20)"
            )
    step_k = max(1, int(round(fps_f / 10.0)))
    sample_ks = sorted(set(list(range(0, post_idx + 1, step_k)) + [0, s_idx, post_idx]))
    for k in sample_ks:
        vxq, vwq = float(vx[k]), _view_at(view, k)
        bx_k = None
        if track_frames and k < len(track_frames):
            tf_k = track_frames[k] or {}
            cand_b = tf_k.get(pid_c) if pid_c in tf_k else tf_k.get(str(pid_c))
            if cand_b is not None and len(cand_b) >= 4:
                bx_k = cand_b
        if bx_k is None and has_med_box and k <= s_idx:
            bx_k = med_box
        if bx_k is None:
            continue
        bx0 = max(0.0, float(bx_k[0]))
        bx1 = min(W_DESIGN, float(bx_k[2]))
        bw = max(1.0, bx1 - bx0)
        ov = max(0.0, min(bx1, vxq + vwq) - max(bx0, vxq))
        frac = ov / bw
        if frac < min_body_frac:
            min_body_frac = frac
            ideal_vx = max(0.0, min(W_DESIGN - vwq, 0.5 * (bx0 + bx1) - 0.5 * vwq))
            ideal_ov = max(0.0, min(bx1, ideal_vx + vwq) - max(bx0, ideal_vx)) / bw
            worst_body_info = (k, round(k / fps_f, 2), round(vxq, 1), round(ideal_vx, 1), ideal_ov)
    if worst_body_info is not None and min_body_frac < float(min_body_in_frac):
        wk, wt_s, wvx, wivx, wiov = worst_body_info
        if wiov >= min_body_frac + 0.08:
            failures.append(
                f"server P{pid_c} half cut off at +{wt_s}s ({min_body_frac:.0%} in crop, could show {wiov:.0%} "
                f"at VX={wivx:.0f} vs VX={wvx:.0f})"
            )

    # Centering check: fail when server is pushed > max_center_offset_px off-center despite pan headroom (00:28)
    # at the first frame and at the serve, each with its own width: how far off the middle, and how near the middle could be
    offs = []
    for vxq, vwq in ((vx0, vw0), (vxs, vw)):
        ideal_center_vx = max(0.0, min(W_DESIGN - vwq, sx - 0.5 * vwq))
        offs.append((abs((vxq + 0.5 * vwq) - sx), abs((ideal_center_vx + 0.5 * vwq) - sx), ideal_center_vx))
    worst_off_center = max(o[0] for o in offs)
    too_far = [o for o in offs if o[0] > max(float(max_center_offset_px), o[1] + 60.0)]
    if too_far:
        off, min_possible_off, ideal_center_vx = max(too_far)
        failures.append(
            f"server P{pid_c} off-center by {off:.0f}px (limit {int(max_center_offset_px)}px, "
            f"achievable {min_possible_off:.0f}px at VX={ideal_center_vx:.0f})"
        )

    # First serve ball visibility check (catches 01:18 & c0 ball off screen right at serve!)
    if _is_num(first_ball_x):
        fbx = float(first_ball_x)
        if not launch_lo <= fbx <= launch_hi:
            failures.append(
                f"serve launch ball (x={fbx:.0f}) OFF SCREEN at serve (crop=[{vxs:.0f},{vxs + vw:.0f}])"
            )

    return {
        'ok': not failures,
        'server_id': pid_c,
        'server_far': bool(chosen.get('far')),
        'server_x': round(sx, 1),
        'how': how,
        'serving_team': serving_team,
        'vx_start': round(vx0, 1),
        'vx_serve': round(vxs, 1),
        'vx_post': round(vx_post, 1),
        'min_margin_px': round(min_dist, 1),
        'min_body_frac': round(min_body_frac, 3),
        'worst_off_center_px': round(worst_off_center, 1),
        'edge_clipped_sensor': edge_clipped_sensor,
        'players_at_serve': [
            {
                'id': int(p['id']), 'x': round(float(p['x']), 1), 'y': round(float(p['y']), 1),
                'far': bool(p.get('far')), 'ws': float(p.get('wrist_spd') or 0.0),
            }
            for p in plist_all
        ],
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
    fps_f = max(1.0, float(fps))
    fset = set(far_set or ())
    empty_cnt = 0
    cur_streak = 0
    max_streak = 0
    for k in range(lo, hi):
        vxf = float(vx[k])
        vw = _view_at(view, k)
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


PLAY_MIN_BODY = 0.75       # at a proven hit at least this share of what the planner wants of the hitter is in the window
PLAY_MAX_LOST_S = 1.8      # so long the ball (or, where its place is not known, each player in play) may be outside: crossing to the other side takes up to 1.8 s
PLAY_BALL_LOST_S = 0.5     # so long the ball may be outside while its place is known, seen or worked out: the plans that lost it had 0.57 to 2.2 s, those that kept it 0.3 s at most
PLAY_NEAR_HIT_S = 0.5      # ... and so near a hit the hitter in the window is enough, wherever the ball is
PLAY_ROUND_HIT_S = 0.3     # from so long before a hit to so long after it the middle of the hitter is in the window
PLAY_ROUND_HIT = 0.9       # ... in at least this share of those pictures: one in nineteen may be a box that shook
PLAY_ABOUT_S = 0.6         # so far off the time of a hit can be that is worked out and not heard: it is enough when the hitter was in the window then
PLAY_SURE_SWING = 1.1      # a wrist so many times `tallfollow.SWING` says who made a hit that is heard; a slower one says nothing (`tallfollow.SURE_SWING` is the same number)
PLAY_SIDE_ROOM = 160.0     # at a hit beyond the side of the film the window is at most so far from that side: the windows that lost the ball there had 271 to 633, the others 119 at most (24 rallies)
PLAY_SAME_HIT_S = 0.35     # a heard hit so near a known one is that hit
PLAY_BLIND_WAY = 160.0     # while no sign says where the play is, an edge of the window moves at most so many columns
                           # ... and what it needs to stop from the speed that it had at the last sign
PLAY_LEAST_BY_HITTER = 0.35, 0.50      # at least this share of the hits that can be a near player's is judged by the one who hit: in a rally (under it that share says "not judged"), in a reel (under it the reel fails: the check saw too little)
PLAY_LEAST_SOUNDS = 3      # ... a rally with fewer such hits is not judged on that share: an ace is a good rally
PLAY_BODY = 0.35           # a near player who is seen whole is so many body heights wide at least (24 rallies: one in ten boxes is narrower)
PLAY_STRIP = 1.0 / 3.0     # of a hitter whom the side of the film cuts, so much of the strip that is seen is enough in a window that stands at that side
PLAY_LAW_ROOM = 100.0      # a window that is so near to the best place that any legal window can have is not late
PLAY_TOP_S = 0.5           # a ball over the far players' reach that is over the top of the picture so soon at its last speed went up out of it: a lob
PLAY_MIN_KNOWN = 0.5       # ... judged only when the ball or a player is known in this share of the rally
PLAY_MIN_JUDGED = 0.35     # and only when the ball's place is known, or a hit is near, in this share of it
PLAY_JUMP_SPEED = 3000.0   # columns/s of an edge of the window from one picture to the next: more is a jump (the planner's limit is 420, the older one reached 465)
PLAY_ALONE_S = 1.0         # a jump with another one so near is no cut
PLAY_MAX_WAY = 1500.0      # columns that an edge may go in one second, there and back counted, cuts not counted
PLAY_MIN_VIEW = 240.0      # a window of fewer columns (of 1920) is a broken number: the full height of a 16:9 film gives 607


def _not_judged(reason, **more):
    """The answer of `check_play_framing` when it cannot say pass or fail: `ok` is None, never True."""
    return {'ok': None, 'reason': reason, 'failures': [], **more}


def _is_real(v, above=None):
    """Whether `v` is a finite number, not text and not a truth value; with `above`: and larger than that."""
    try:
        return not isinstance(v, (bool, str, bytes)) and math.isfinite(v) and (above is None or v > above)
    except (TypeError, ValueError, OverflowError):
        return False


def _numbers(v):
    """A list as a row of floats, or None when something in it is not a number (text that looks like one is none)."""
    import numpy as np
    try:
        row = np.asarray([] if v is None else v)
    except ValueError:
        return None
    return row.astype(float) if row.ndim == 1 and row.dtype.kind in 'iuf' else None


def _window_moves(vx, vw, fps, hits):
    """What is wrong with the way of the window from picture to picture, in words. `vx`, `vw`: of a picture 1920 wide.

    A jump is a step faster than `PLAY_JUMP_SPEED`. It is a cut, and right, when no other jump is within `PLAY_ALONE_S` and
    it is near a proven hit (`PLAY_NEAR_HIT_S`) or keeps at least half of the window. Without the cuts no edge goes more than
    `PLAY_MAX_WAY` columns in one second: a window that swings to and fro does. Pure."""
    import numpy as np
    step = np.maximum(np.abs(np.diff(vx)), np.abs(np.diff(vx + vw)))
    jumps = [int(q) + 1 for q in np.flatnonzero(step * fps > PLAY_JUMP_SPEED)]
    out, bad = [], []
    for q in jumps:
        alone = not any(j != q and abs(j - q) < PLAY_ALONE_S * fps for j in jumps)
        near = any(abs(q - h['f']) <= PLAY_NEAR_HIT_S * fps for h in hits)
        if alone and (near or step[q - 1] <= 0.5 * min(vw[q - 1], vw[q])):
            step[q - 1] = 0.0
        else:
            bad.append(q)
    if bad:
        out.append(f'the window jumps {step[bad[0] - 1]:.0f} columns in one picture at +{bad[0] / fps:.1f}s ({len(bad)} such jumps)')
    k = max(1, int(round(fps)))
    total = np.concatenate([[0.0], np.cumsum(step)])
    way = total[k:] - total[:-k] if len(total) > k else total[-1:]
    if not bad and len(way) and way.max() > PLAY_MAX_WAY:
        out.append(f'the window goes {way.max():.0f} columns in one second from +{int(way.argmax()) / fps:.1f}s (limit {PLAY_MAX_WAY:.0f}): it swings')
    return out


def _law_way(seconds):
    """The columns that an edge of the window can go in this time from a stand, under the limits of the planner. Pure."""
    import tallfollow as tf
    up = tf.PLAY_SPEED / tf.PLAY_ACC
    t = max(0.0, seconds)
    return 0.5 * tf.PLAY_ACC * t * t if t < up else tf.PLAY_SPEED * (t - 0.5 * up)


def _moves_blind(vx, vw, boxes, known, keep, fps, lo, hi, wanted, signs_at, lobs=(), far=(), waits=()):
    """`(seconds, [(first frame, last frame, columns), ...])`: how long no sign says where the play is (`known` under `tallfollow.KNOWN`, of `tallfollow._blind`: blind means the same here and in the planner), and the stretches of that in which the window moves all the same.

    Each edge is judged by itself, to the right and to the left. It may move `PLAY_BLIND_WAY` columns from its place at the last sign, and what it needs to stop from the speed that it had then. More is right only for a goal, as far as that needs:
    a near player whom the window had whole at the last sign and who walks; the near players that the planner keeps (`keep`: one, or both when they fit); a hit of the far side in that time; one of the next signs (`tallfollow.AHEAD_S` after the first one), whose columns are in `signs_at(frame)`.
    It sets out in time: `tallfollow.LEAD_S` before the goal, or as much earlier as the way takes at full speed. Where it went for a goal it may stand after that; does it turn, then the way back counts from there. After a lob (`lobs`: the frames at which the ball went over the top of the picture) it may be on its way at any time:
    nothing can happen while the ball is up there. In the frames `waits` the window stands at the side of a hit beyond the film: only a sign calls it from there, not yet the players that it keeps after that. Pure."""
    import tallfollow as tf
    out, dark, a = [], 0, lo
    edges = (vx, vx + vw)
    while a < hi:
        if known[a] >= tf.KNOWN:
            a += 1
            continue
        b = next((q for q in range(a, hi) if known[q] >= tf.KNOWN), hi)
        dark += b - a
        needs = lambda left, right, j=a: min(0.0, left - vx[j]) or max(0.0, right - edges[1][j])
        whole = lambda j, p: wanted(max(0.0, boxes[j][p][0]), min(W_DESIGN, boxes[j][p][2]))
        k = max(0, a - 3)                       # the speed over the last three pictures before the stretch, and the way from that to a stand
        runs = [max(-tf.PLAY_SPEED, min(tf.PLAY_SPEED, (e[a] - e[k]) * fps / max(1, a - k))) for e in edges]
        stops = [math.copysign(v * v / (2.0 * tf.PLAY_ACC), v) for v in runs]
        lob = any(f <= a and not any(known[q] >= tf.KNOWN for q in range(f + int(round(0.2 * fps)), a)) for f in lobs)
        # the goals, `(frame, left, right)`: the signs, and the players
        signs = [(j, *want) for j in range(a, min(hi, b + int(round(tf.AHEAD_S * fps)))) if known[j] >= (tf.KNOWN if j >= b else tf.KNOWN_FAR) for want in signs_at(j)]
        had = [p for p in boxes[a] if p not in far and needs(*whole(a, p)) == 0.0]
        players = [(q, *whole(q, p)) for q in range(a, b) for p in had if p in boxes[q]]
        for q in range(a, min(len(known), b + (int(round(tf.AHEAD_S * fps)) if b == hi else 0))):          # the end of the point is no wall for the planner
            stay = [boxes[q][p] for p in keep[q] if p in boxes[q]] if known[q] < tf.KNOWN else []
            if stay:
                players.append((q, *(tf._span(stay) if len(stay) > 1 else wanted(*tf._span(stay)))))
        goals = [(j, left, right, max(tf.LEAD_S, abs(needs(left, right)) / tf.PLAY_SPEED + 0.5), sign) for sign, some in ((True, signs), (False, players)) for j, left, right in some]
        worst, start = (0.0, None), {(e, way): a for e in (0, 1) for way in (-1.0, 1.0)}
        may = {(e, way): way * edges[e][a] for e, way in start}          # as far as it may go to that side, up to now
        for q in range(a, b):
            now = [(left, right) for j, left, right, lead, sign in goals if (lob or (j - q) / fps <= lead) and q <= j + int(round(PLAY_NEAR_HIT_S * fps)) and (sign or q not in waits)]
            for (e, way), m in start.items():
                x = way * edges[e][q]
                if x < way * edges[e][m]:          # it is further on the other side than ever: from the place where it turns the whole way back counts
                    start[e, way], may[e, way] = q, x
                    continue
                more = max([right - edges[1][m] if way > 0.0 else vx[m] - left for left, right in now], default=0.0)
                may[e, way] = max(may[e, way], min(x, way * edges[e][m] + max(0.0, more) + (max(0.0, way * stops[e]) if m == a else 0.0)))
                worst = max(worst, (float(x - may[e, way]), q), key=lambda v: v[0])
        if worst[0] > PLAY_BLIND_WAY:
            out.append((a, worst[1], worst[0]))
        a = b
    return dark / fps, out


def check_play_framing(vx, view, track, flights, t0, bt0, serve_frame, dead_frame, hits_s=(), fps=30.0, bfps=30.0,
                       width=W_DESIGN, body_free=False, min_body=PLAY_MIN_BODY, max_lost_s=PLAY_MAX_LOST_S, frames=None, strong=()):
    """Does the tall window show the play? Judged with the data and the rules of the planner (`tallfollow.plan_play`).

    1. At each hit of a near player (`tallfollow.known_play`, called as the planner calls it) the hitter is in the window: a
       hit that the ball or the sound proves, one that is worked out from the flight before it, and one at a place in the picture
       where nobody is tracked (then the place is judged: half of `lo`..`hi` is enough). A player who hits outside the picture of the film
       cannot be in any window (`tallfollow.beside_film`), but the window has a place then: at that side of the film, not more than `PLAY_SIDE_ROOM` from it, so that the ball is seen as it leaves and as it comes back.
       At the hit itself; at one moment while the ball is away, when the hit was not heard; and never away from there for longer than `PLAY_BALL_LOST_S` while the ball is known to be there (`a`..`b` of the hit).
       `hits.outside_film` counts them, and `note` in the row of `hits.cut` says "outside the film". This is said only with a fresh sign: the ball flew over that side or came back from there, or the track of that
       player ended there at most `tallfollow.SIDE_FRESH_S` before. Else nobody knows where the hitter is, and the hit is not judged (`heard.not_judged`). And it is said only when no ball is seen in the film at that hit: a ball
       that is seen there decides, and the window must have its place. The planner wants the whole visible box, with no
       room beside it; of a box wider than the narrowest window less 40 columns it wants the middle part. A hit fails when
       less than `min_body` of that is in the window, or when the middle of the hitter is outside in more than a few of the
       pictures from `PLAY_ROUND_HIT_S` before the hit to as long after it. The time of a hit that is worked out and not heard
       is about right only: there the hitter must be in the window at one moment within `PLAY_ABOUT_S`.
       And from the moment when the ball flies to a near player until it is on its way back (`hold` of the hit) the middle of that player is not outside for longer than `PLAY_BALL_LOST_S`;
       not at a hit that is worked out and not heard: at the end of a point nobody may play that ball.
       Only what is in the film counts. Of a player whom the side of the film cuts only a strip is seen: `PLAY_STRIP` of it is enough in a window that stands at that side (`fits`).
       No window can be at two far corners at once: when the hitter before had to be shown and no window under the limits of the planner can be at this one yet, one that is at most `PLAY_LAW_ROOM` behind the best of them is right (`in_time`).
    2. Each other hit that is heard is judged too. When the near player who made it is known (`asks` of `tallfollow.known_play`), by that player: at least `min_body` of what the planner wants of them is in the window,
       wherever the ball is and whoever else is in it. When a near player swings and a far one does too, or the ball is seen elsewhere, nothing says who it was (`maybe`): is less than `min_body` of the near ones who swing in the window, then neither the ball nor somebody else in it
       passes the hit, it is not judged; nor when less than half of the near player with the fastest wrist is in the window, and nothing says that the far side made the sound (`afar`), or only a slow far wrist does. Else by the ball, where its place is known, else by the players who
       swing at that time (one of them is in the window), or by the far player whom the ball gives the sound (`theirs` of `tallfollow.known_play`; not judged when nobody knows where that one stood). A place that is only worked out is a weak sign, and the planner has the same: there
       the players come first, a near one who clearly swings (not within `tallfollow.NEAR_APART_S` after a near hit that is heard). The hit of a
       player who left the picture (`tallfollow.unseen_hits`) is outside the film too, but only when no ball is seen in the film at that moment: `heard.outside_film`, judged as in rule 1.
       When the ball is not known and nobody clearly swings the hit counts in `heard.not_judged`. But soon after a hit outside the film (`tallfollow.STAY_MOST_S`), with no ball seen back since, that sound is that hit (`still_there`): the window is at that side then.
    3. The point is judged up to `tallfollow.END_S` after `dead_frame`, and longer as long as the ball is in play (`live` of `tallfollow.known_play`). From the serve to its end the ball is in the window, sideways, where its place is known: seen, a short
       gap, or worked out between two hits (`tallfollow.ball_road`). It may be outside for `PLAY_BALL_LOST_S` in all; a
       picture where it is not known does not end such a stretch, and does not make it longer. Only within
       `PLAY_NEAR_HIT_S` of a hit the hitter in the window is enough.
    4. No stretch longer than `max_lost_s` is without the play. This is the only rule where the ball is not known: then a
       player in play must be in the window, the near player who hits next (from `AHEAD_S` before the hit) and the one who hit
       in the last second; when no hit is near, each near player. For a hit where nobody is tracked its place counts. A player counts
       when the middle of the visible box is in the window. A far player never counts. A picture with no ball and no near player is not known.
       After a hit outside the film the ball is at that side until it is seen back, or for `tallfollow.STAY_MOST_S` (`stay` of the hit): a window that waits there has the play. A last ball that truly left over the side, with no sound and no hit after it, was out (`went_out`): nobody played it, and for that time there is no play to show.
    5. While no sign says where the play is the window stands still (`_moves_blind`; the planner has the same rule, `tallfollow._blind`): an edge that goes more than `PLAY_BLIND_WAY` columns with no sign and no player to go to fails, counted from the place where it turned last. `no_sign` has the seconds and the number of such moves.
    6. Of the hits that can be a near player's at least `PLAY_LEAST_BY_HITTER` are judged by the one who hit, or the check saw too little. Under the first number the share of this rally is not judged: `hitter.not_judged` says so with the numbers, and nothing fails and nothing stops.
       Not asked with fewer than `PLAY_LEAST_SOUNDS` such hits. The second number is for the whole reel, and that one fails it (`_few_by_hitter`); so does a reel in which `hitter.shown` is 0 in each rally.
    7. The window is a tall one inside the picture, there is one for each picture to the end of the point (and for `frames`
       pictures, when that is given), and it does not jump or swing (`_window_moves`). This fails also without a hit.

    `hitter` says how blind the check was: of the hits that can be a near player's (`hits`) those that were judged by the one who hit (`known`): a player with a box, or the side of the film where that player is; `share` is the one by the other, and `shown` those whose near player is in the window at the hit.
    The others were judged by the ball, by a place, by the players who swing, or not at all. The sounds of the far side (`far`) are not in `hits`, nor a ball that nobody played, nor what comes after the ball is dead.

    A point with no known near hit, or with none to count, and with nothing wrong, is not judged: a rally without a hit is no rally that this can judge. Nor is a point where
    the ball's place is known, or a hit is near, in less than `PLAY_MIN_JUDGED` of the pictures. `judged` has that share,
    `blind` the longest stretch without either (look at that one by eye), and `ball` the share with a known ball and how much
    of that is in the window: a pass speaks for the judged part of the point only.

    `near_signs` is a number only: each start or end of a flight next to a near player, also of the flights that lie on a
    body, and how many of them have the middle of that player outside. Most of those that stay outside are no hit.

    `vx`, `view`: the window for each frame; `track`: the track file; `flights`: all flights of the ball file; `strong`: `tallfollow.strong_flights` of it;
    `body_free`: none of them lies on a body (a ball3d file); `hits_s`: the times of the hits that are heard; `width`:
    the columns of the wide picture. `ok` is True, False, or None = not judged, with the `reason`. Needs numpy."""
    import numpy as np
    import tallfollow as tf
    from closeup import track_at

    for name, v, above in (('rate of the pictures', fps, 0), ('rate of the ball file', bfps, 0), ('width of the picture', width, 0),
                           ('start of the clip', t0, None), ('start of the ball file', bt0, None)):
        if not _is_real(v, above):
            return _not_judged(f'the {name} is not a right number: {v!r}')
    vx, each = _numbers(vx), _each_view(view)
    n = 0 if vx is None else len(vx)
    vw = _numbers(view) if each else np.full(n, float(view)) if _is_real(view) else None
    if vx is None or vw is None:
        return _not_judged('the window is not a row of numbers')
    if n and len(vw) != n:
        return _not_judged(f'the follow file has {len(vw)} widths for {n} pictures')
    if not n or not np.isfinite(vx).all() or not np.isfinite(vw).all():
        return _not_judged('the follow file has no window for each frame')
    fps, bfps, s = float(fps), float(bfps), W_DESIGN / float(width)
    # from here on all columns are those of a picture 1920 wide, as in the planner
    vx, vw = vx * s, vw * s
    if vw.min() < PLAY_MIN_VIEW:
        return _not_judged(f'a window of {vw.min():.0f} of {W_DESIGN:.0f} columns is no window')
    if serve_frame is None:
        return _not_judged('the time of the serve is not known')
    if not _is_real(serve_frame) or serve_frame < 0 or not (dead_frame is None or _is_real(dead_frame)):
        return _not_judged(f'the serve or the end of the point is not a right number: {serve_frame!r}, {dead_frame!r}')

    # what is wrong with the plan itself: it fails whatever the other data says
    failures, cut = [], []
    lo = min(n, int(serve_frame))
    hi = n if dead_frame is None else max(lo, min(n, int(dead_frame)))
    need = max(int(serve_frame) + 1, 0 if dead_frame is None else int(dead_frame))
    if n < need:
        failures.append(f'the plan of the window has {n} pictures and ends {(need - n) / fps:.1f}s before the end of the point')
    elif frames is not None and n < frames - 0.25 * fps:
        failures.append(f'the plan of the window has {n} pictures, the clip has {frames:.0f}')
    if vx.min() < -1.0 or (vx + vw).max() > W_DESIGN + 1.0:
        failures.append(f'the window lies outside the picture: it goes from {vx.min():.0f} to {(vx + vw).max():.0f} of 0..{W_DESIGN:.0f} columns')
    if float(np.median(vw[lo:hi] if hi > lo else vw)) >= 0.95 * W_DESIGN:
        failures.append(f'the window is {float(np.median(vw[lo:hi] if hi > lo else vw)):.0f} of {W_DESIGN:.0f} columns: this is the wide picture, not a tall one')

    def stop(reason):
        return {'ok': False, 'reason': reason, 'failures': failures} if failures else _not_judged(reason)

    if hi <= lo:
        return stop('the point has no length')
    flights = list(flights or [])
    if not any(len(fl.get('pts') or []) >= 4 for fl in flights):
        return stop('no ball data')
    records = [(int(k), v) for k, v in ((track or {}).get('players') or {}).items()]
    records += [(int(u.get('id', -1 - i)), u) for i, u in enumerate((track or {}).get('unlabelled') or [])]
    if not any(rec.get('f') and rec.get('box') for _, rec in records):
        return stop('no tracks of the players')

    far = {int(k) for k in track.get('far') or []}
    far |= {int(u.get('id', -1 - i)) for i, u in enumerate(track.get('unlabelled') or []) if u.get('zone') == 'far'}
    boxes = tf.track_frames_with_unlabelled(track, int(round((t0 - float(track['t0'])) * fps)), n, track_at_fn=track_at)
    free = flights if body_free else tf.filter_body_flights(flights, boxes, t0, bt0, fps=fps, bfps=bfps)
    ball = tf.ball_x(free, n, int(round((t0 - bt0) * bfps)), fps=fps, bfps=bfps, serve_frame=serve_frame) if free else np.full(n, np.nan)
    heard = tf.wrist_speeds_at_hits(track, [int(round((float(h) - t0) * fps)) for h in hits_s or []], t0, fps=fps) if hits_s else None
    ball, boxes = tf._clean_ball(ball, n, s), tf._clean_boxes(boxes, s)
    after = None if dead_frame is None else int(dead_frame) + int(round(tf.END_S * fps))
    kept = {id(fl) for fl in free}
    clean = tf._clean_flights(free, s)
    facts = tf.known_play(ball if free else None, boxes, clean, clean + tf._clean_flights([fl for fl in flights if id(fl) not in kept], s),
                          heard=heard, far=far, t0=t0, bt0=bt0, fps=fps, bfps=bfps, last=after, serve=int(serve_frame), strong=tf._clean_flights(strong, s), wide=tf._widest(float(vw.min())))
    hits, wish = facts['hits'], np.where(np.isnan(facts['ball']), facts['road'], facts['ball'])
    if after is not None:                       # the job's end of the point is a sign and no wall: the planner looks at `END_S` more, and at the ball as long as it is in play after that
        hi = min(n, facts['live'] + 1)
    if not any(k not in far for q in range(lo, hi) for k in boxes[q]):
        return stop('no near player is tracked in the point')

    def seen(q, x):                             # a ball at the side of the picture is in a window at that side, whatever the last decimals say
        return vx[q] - 1.0 <= x <= vx[q] + vw[q] + 1.0

    def middle(v):
        return 0.5 * (max(0.0, v[0]) + min(W_DESIGN, v[2]))

    failures += _window_moves(vx, vw, fps, hits)
    narrow, round_hit = float(vw.min()), int(round(PLAY_ROUND_HIT_S * fps))
    heard_at = sorted({int(round((float(h) - t0) * fps)) for h in hits_s or []})
    missed, inside_film = 0, [h for h in hits if not tf.beside_film(h)]

    def wanted(a, b):
        """What the planner wants of a box: the middle part of a wide one."""
        return (a, b) if b - a <= narrow - 40.0 else (0.5 * (a + b) - 0.5 * narrow + 20.0, 0.5 * (a + b) + 0.5 * narrow - 20.0)

    def body_in(j, a, b):
        """The share of the columns a..b in the window: only what is in the film counts."""
        return max(0.0, min(b, vx[j] + vw[j]) - max(a, vx[j])) / max(b - a, 1e-6)

    def fits(j, a, b, box=None, least=None):
        """Is enough (`least`, else `min_body`) of the columns a..b in the window? Of a body (`box`) that the side of the film cuts only a strip is seen, and a few columns are a large share of it:
        there `PLAY_STRIP` of the strip is enough, when the window stands so near to that side of the film that it loses no more than a quarter of a whole body (and not more than `PLAY_SIDE_ROOM`)."""
        share = body_in(j, a, b)
        if share >= (float(min_body) if least is None else least):
            return True
        if box is None or not (box[0] < 0.0 or box[2] > W_DESIGN):
            return False
        off = vx[j] if box[0] < 0.0 else W_DESIGN - vx[j] - vw[j]
        whole = min(narrow - 40.0, max(box[2] - box[0], PLAY_BODY * (box[3] - box[1])))
        return bool(share >= PLAY_STRIP and off <= min(PLAY_SIDE_ROOM, 0.25 * whole))

    def has(j, pid):
        """Is this player in the window at the frame `j`: the middle of the box, or enough of a body that the side of the film cuts (`fits`)?"""
        v = boxes[j][pid]
        return seen(j, middle(v)) or (v[0] < 0.0 or v[2] > W_DESIGN) and fits(j, *wanted(max(0.0, v[0]), min(W_DESIGN, v[2])), v)

    def in_time(h, j, a, b, share):
        """Does the window do what a legal one can to have so much (`share`) of the columns a..b of the hit `h` at the frame `j`? The hitter before had to be in it until `PLAY_ROUND_HIT_S` after that hit: from there on
        it can go at the speed of the planner. True when no window can be there yet and this one is not more than `PLAY_LAW_ROOM` behind the best one."""
        old = next((g for g in reversed(hits) if g['f'] < h['f']), None)
        if old is None or j <= old['f']:
            return False
        c, d = wanted(old['lo'], old['hi'])
        wide, way = tf._widest(narrow), _law_way((j - old['f'] - round_hit) / fps)
        if 0.5 * (a + b) > 0.5 * (c + d):       # to the right: the best window had just enough of the old hitter at its left edge
            best, need, now = min(W_DESIGN, c + (1.0 - float(min_body)) * (d - c) + wide) + way, a + share * (b - a), vx[j] + vw[j]
        else:
            best, need, now = -(max(0.0, d - (1.0 - float(min_body)) * (d - c) - wide) - way), -(b - share * (b - a)), -vx[j]
        return best < need and now >= best - PLAY_LAW_ROOM

    def longest(frames, good):
        """`(first frame, number)` of the longest row of `frames` where `good` is False."""
        most, run = (None, 0), 0
        for j in frames:
            run = 0 if good(j) else run + 1
            most = (j - run + 1, run) if run > most[1] else most
        return most

    def at_side(h, at=None):
        """Is the window at the side of the film where the player of this hit is? The hit goes into `cut`, and into the failures when it is not. `at`: a sound that is this hit; the time of `h` was a guess then."""
        right = h['way'] > 0.0
        off = lambda j: float(W_DESIGN - vx[j] - vw[j] if right else vx[j])
        q = min(max(int(h['f'] if at is None else at), 0), n - 1)
        away = range(max(lo, h.get('a', q)), min(hi, h.get('b', q) + 1)) if at is None else ()
        gap = off(q) if any(abs(j - q) <= 1 for j in heard_at) or not len(away) else min(off(j) for j in away)
        since, count = longest(away, lambda j: off(j) <= PLAY_SIDE_ROOM)
        good = gap <= PLAY_SIDE_ROOM and count / fps <= PLAY_BALL_LOST_S or h in unplayed
        cut.append({'frame': q, 't_s': round(q / fps, 2), 'player': None, 'note': 'outside the film', 'side': 'right' if right else 'left', 'missing_px': round(gap), 'ok': good})
        if h in unplayed:
            cut[-1]['note'] = 'outside the film, and nothing says that anybody played this ball'
        if not good:
            failures.append(f"a hit beyond the {'right' if right else 'left'} side of the film at +{q / fps:.1f}s and the window {vx[q]:.0f}..{vx[q] + vw[q]:.0f} is {gap:.0f} columns from that side" if gap > PLAY_SIDE_ROOM else
                            f"a hit beyond the {'right' if right else 'left'} side of the film at +{q / fps:.1f}s and the window is away from that side for {count / fps:.1f}s from +{since / fps:.1f}s, while the ball is there")
        return good

    def went_out():
        """`(frame, hits)`: the last ball of the point flew over a side of the film, and nothing comes after that: no sound, and no other hit. Then it was out, and nobody played it (`hits`: the ones worked out beyond that side): the window need not wait there.
        Only a ball that truly leaves: it is seen last at most `tallfollow.SWING_BALL` from that side, its speed takes it over it, the planner has a hit there, and the window had it when it went. Else `(inf, [])`."""
        way = max((w for w in tf._ball_ways(facts['flights'], t0, bt0, fps, bfps) if w[-1][0] * fps < hi), key=lambda w: w[-1][0], default=None)
        if way is None:
            return math.inf, []
        at, x, speed = way[-1][0] * fps, way[-1][1], tf._side_speed(way)
        left = x if speed < 0.0 else W_DESIGN - x
        after = [h for h in hits if h['f'] > at]
        if left > min(tf.SWING_BALL, tf.SIDE_REACH_S * abs(speed)) or any(at < j < hi for j in heard_at) or not after or any(not tf.beside_film(h) or h['way'] * speed <= 0.0 for h in after) or not seen(min(n - 1, max(0, int(at))), x):
            return math.inf, []
        return at, after

    out_at, unplayed = went_out()
    shown = 0                                   # the hits of near players who are in the window at them
    for h in hits:
        q = h['f']
        if tf.beside_film(h):                   # no window can show that player: it shows the side where they are
            at_side(h)
            continue
        a, b = wanted(h['lo'], h['hi'])
        # the time of a hit that is worked out is known only when it was heard: else the window has some time for it
        about = int(round(PLAY_ABOUT_S * fps)) if h.get('road') and not any(abs(j - q) <= 1 for j in heard_at) else 0
        flies = [j for j in range(max(lo, h['hold'][0]), min(hi, h['hold'][1] + 1)) if h['pid'] in boxes[j]] if h.get('hold') and not about else []
        since, count = longest(flies, lambda j: has(j, h['pid']) or in_time(h, j, max(0.0, boxes[j][h['pid']][0]), min(W_DESIGN, boxes[j][h['pid']][2]), 0.5))
        lonely = count / fps > PLAY_BALL_LOST_S
        if lonely:
            failures.append(f"the ball flies to player {h['pid']} and the middle of that player is outside the window for {count / fps:.1f}s from +{since / fps:.1f}s (limit {PLAY_BALL_LOST_S:.1f}s)")
        shares = {j: body_in(j, a, b) for j in range(max(0, q - about), min(n, q + about + 1))}
        best = max(shares, key=lambda j: (shares[j], -abs(j - q)))
        share, left, right = float(shares[best]), float(vx[best]), float(vx[best] + vw[best])
        near = [] if about else [has(j, h['pid']) or in_time(h, j, max(0.0, boxes[j][h['pid']][0]), min(W_DESIGN, boxes[j][h['pid']][2]), 0.5) for j in range(max(0, q - round_hit), min(n, q + round_hit + 1)) if h['pid'] in boxes[j]]
        there = float(sum(near)) / len(near) if near else 1.0
        if share > 0.995 and there == 1.0 and not lonely:
            shown += h['pid'] is not None
            continue
        # of a hitter whom nobody tracked only the place is known: the middle of those columns is enough
        enough = 0.5 if h['pid'] is None else float(min_body)
        bad = not fits(best, a, b, boxes[q].get(h['pid']), enough) and not in_time(h, best, a, b, enough)
        late = not bad and there < PLAY_ROUND_HIT
        missed += bad or late or lonely
        shown += h['pid'] is not None and not (bad or late or lonely)
        by = 'flight before it' if h.get('road') else 'sound' if h['ball'] is None else 'ball'
        cut.append({'frame': int(q), 't_s': round(q / fps, 2), 'player': h['pid'], 'by': by, 'body_in': round(share, 2), 'round_in': round(there, 2),
                    'missing_px': round(max(left - a, b - right, 0.0)), 'ok': not (bad or late or lonely)})
        who = 'a player in the picture whom nobody tracked' if h['pid'] is None else f"player {h['pid']}"
        if bad:
            failures.append(f"hitter outside at +{q / fps:.1f}s: {share:.0%} of {who} (x={a:.0f}..{b:.0f}) is in the window "
                            f"{left:.0f}..{right:.0f}; the hit is known from the {by}")
        elif late:
            failures.append(f"hitter outside round +{q / fps:.1f}s: the middle of {who} is in the window in {there:.0%} of the pictures "
                            f"from {PLAY_ROUND_HIT_S:.1f}s before the hit to {PLAY_ROUND_HIT_S:.1f}s after it; the hit is known from the {by}")

    others = {'count': 0, 'by_hitter': 0, 'by_ball': 0, 'by_players': 0, 'outside': 0, 'outside_film': 0, 'not_judged': 0, 'not_judged_at_s': []}
    whose = afar = again = 0                    # the heard hits that were judged by the one who hit; those of the far side; those that are a hit of `hits`

    def nobody_knows(q):
        others['not_judged'] += 1
        others['not_judged_at_s'].append(round(q / fps, 2))

    def still_there(q):
        """The hit beyond a side of the film after which nobody saw the ball come back before the sound at `q`, `tallfollow.STAY_MOST_S` after it at most, or None: the sound is that hit, its first time was worked out from the flight."""
        return next((h for h in reversed(hits) if tf.beside_film(h) and h['f'] < q <= min(h['stay'], h['f'] + tf.STAY_MOST_S * fps)), None)

    for q in heard_at:
        if not lo <= q < hi or any(abs(q - h['f']) <= PLAY_SAME_HIT_S * fps for h in hits):
            continue
        others['count'] += 1
        at = [j for j in range(max(0, q - int(round(0.13 * fps))), min(n, q + int(round(tf.HIT_BALL_S * fps)) + 1)) if not np.isnan(wish[j])]
        swing = {k: v for k, v in (heard or {}).get(q, {}).items() if k in boxes[q] and v >= PLAY_SURE_SWING * tf.SWING}
        if q in facts['theirs']:                # the ball says that this far player hit it, and not the near one whose wrist moved
            swing = {k: 1.0 for k in (facts['theirs'][q],) if k in boxes[q]}
        # The ball was not seen then, only worked out, and that can be wrong: the players say more, a near one who swings clearly.
        # Not so soon after a near hit that is heard too: the ball does not come back so fast (`near_hits`). A far player who has the sound says more than such a place at any time.
        guess = bool(at) and all(np.isnan(facts['ball'][j]) for j in at)
        soon = any(0 < q - h['f'] < tf.NEAR_APART_S * fps and any(abs(j - h['f']) <= PLAY_SAME_HIT_S * fps for j in heard_at) for h in hits)
        # a ball that is SEEN in the film at that moment decides, before anybody can be outside the film
        gone = np.isnan([facts['seen'][j] for j in at]).all() and tf.unseen_hits({q: (heard or {}).get(q, {})}, boxes, hits, facts['ball'], far, fps, None if after is None else facts['live'])
        if guess and (q in facts['theirs'] or not soon and any(k not in far for k in swing)):
            at = []
        there = still_there(q)
        if there and (gone or not (q in facts['asks'] or at or swing)):
            others['outside_film'] += 1
            others['outside'] += not at_side(there, q)
            again += 1                          # it is in `hits` already
            continue
        if any(h.get('lost') for h in gone or ()) or any(abs(q - f) <= 1 for f in facts['lost']):
            nobody_knows(q)                     # the hitter is not in the picture, and nothing fresh says at which side
            continue
        if gone:                                # one who left the picture must have hit it: no window can show that player
            others['outside_film'] += 1
            others['outside'] += not at_side(gone[0])
            whose += 1
            continue
        whose += q in facts['asks']             # one or the other: a hit of a near player, or one of the far side
        afar += q in facts['afar'] and q not in facts['asks']
        # A near player who swings is looked at, whoever else is in the window. When nothing says that they hit it, and they are not in it, nobody knows.
        # The same for a ball that is in the window when the fastest wrist is that of a near player who is not: no far wrist and no ball at the far side says that it was a bounce or a far hit
        fastest = max(((v, k) for k, v in (heard or {}).get(q, {}).items() if k in boxes[q]), default=(0.0, None))
        pairs = facts['maybe'][q][0] if q in facts['maybe'] else (fastest[1],) if fastest[0] >= tf.SWING_LOW and fastest[1] not in far and q not in facts['afar'] and q not in facts['theirs'] else ()
        some = [k for k in pairs if k in boxes[q]]
        out = lambda ks, least=None: any(not fits(q, *wanted(*tf._span([boxes[q][k]])), boxes[q][k], least) for k in ks)
        passed_by = out(some, None if q in facts['maybe'] else 0.5)
        # the ball was seen last with a far player, but their wrist is not faster than one of few pixels can shake, and a near one who is not in the window swings as fast: the planner leaves it to the far side, and the check does not know
        speeds = {k: v for k, v in (heard or {}).get(q, {}).items() if k in boxes[q]}
        weak = q in facts['afar'] and q not in facts['theirs'] and max((v for k, v in speeds.items() if k in far), default=0.0) < tf.FAR_SWING * tf.SWING and out([k for k in swing if k not in far and swing[k] >= 0.7 * max(swing.values())])
        if q in facts['asks']:                  # a near player hit it: they are in the window, whoever else is
            others['by_hitter'] += 1
            a, b = wanted(*(min(W_DESIGN, max(0.0, boxes[q][facts['asks'][q]][k])) for k in (0, 2)))
            share = body_in(q, a, b)
            good, what = fits(q, a, b, boxes[q][facts['asks'][q]]), f"{1.0 - share:.0%} of player {facts['asks'][q]}, who swings (x={a:.0f}..{b:.0f}), is"
            shown += good
        elif at and passed_by and any(seen(j, wish[j]) for j in at):
            nobody_knows(q)
            continue
        elif at:
            others['by_ball'] += 1
            good, what = any(seen(j, wish[j]) for j in at), f'the ball (x={float(np.median(wish[at])):.0f}) is'
        elif swing and (q in facts['maybe'] and passed_by or weak) and any(seen(q, middle(boxes[q][k])) for k, v in swing.items() if v >= 0.7 * max(swing.values())):
            nobody_knows(q)                     # somebody else who swings is in the window: that does not pass this hit
            continue
        elif swing:
            others['by_players'] += 1
            good, what = any(seen(q, middle(boxes[q][k])) for k, v in swing.items() if v >= 0.7 * max(swing.values())), 'the players who swing are'
        else:
            nobody_knows(q)
            continue
        if not good:
            others['outside'] += 1
            failures.append(f'a hit is heard at +{q / fps:.1f}s and {what} outside the window {vx[q]:.0f}..{vx[q] + vw[q]:.0f}')

    ball_in = ball_known = judged = run = 0
    away, blind, dark = (0, None), (0, None), 0
    nearby = {q: [h for h in inside_film if abs(q - h['f']) <= PLAY_NEAR_HIT_S * fps] for q in range(lo, hi)}
    # after the job's end of the point nothing has to come: the time after the last sign there does not count as time in which nobody knows
    ends = min(hi, max([hi if dead_frame is None else int(dead_frame)] + [q + 1 for q in range(lo, hi) if nearby[q] or not np.isnan(wish[q])]))
    for q in range(lo, hi):
        near = nearby[q]
        if near or not np.isnan(wish[q]):
            judged, dark = judged + 1, 0
        elif q < ends:
            dark += 1
            blind = max(blind, (dark, q - dark + 1), key=lambda v: v[0])
        if np.isnan(wish[q]):
            continue
        ball_known, inside = ball_known + 1, seen(q, wish[q])
        ball_in += inside
        if inside or any(h['pid'] in boxes[q] and seen(q, middle(boxes[q][h['pid']])) for h in near):
            run = 0
            continue
        run, since = run + 1, q if run == 0 else since
        away = max(away, (run, since), key=lambda v: v[0])
    if away[0] / fps > PLAY_BALL_LOST_S:
        failures.append(f'the ball is outside the window for {away[0] / fps:.1f}s from +{away[1] / fps:.1f}s (limit {PLAY_BALL_LOST_S:.1f}s), and its place is known')

    lost, known, first, stretch, worst = 0, 0, None, 0, (0, None)
    for q in range(lo, hi):
        here = boxes[q]
        ahead = next((h for h in hits if h['f'] >= q), None)
        last = next((h for h in reversed(hits) if h['f'] <= q), None)
        turn = [h for h, near_s, d in ((ahead, tf.AHEAD_S, -1), (last, 1.0, 1)) if h and d * (q - h['f']) <= near_s * fps]
        has_ball = not np.isnan(wish[q])
        if out_at < q <= out_at + tf.STAY_MOST_S * fps and not has_ball:         # as long as the window may stand at that side, and no longer
            known, stretch = known + 1, 0
            continue
        if has_ball:
            turn = [h for h in hits if abs(q - h['f']) <= PLAY_NEAR_HIT_S * fps]
        beyond = [h for h in hits if tf.beside_film(h) and (any(h is t for t in turn) or h['f'] <= q <= h['stay'])]      # nobody saw the ball come back: it is still there
        turn = [h for h in turn if not tf.beside_film(h)]
        # a hitter whom nobody tracked has no box: the place of the hit stands for them
        play = [here[h['pid']] if h['pid'] in here else (h['lo'], 0.0, h['hi']) for h in turn if h['pid'] is None or h['pid'] in here]
        if not has_ball and not play:
            play = [v for k, v in here.items() if k not in far]
            if not play:
                continue
        known += 1
        if (has_ball and seen(q, wish[q])) or any(seen(q, middle(v)) for v in play) or (not has_ball and any(seen(q, min(W_DESIGN, max(0.0, h['way']))) for h in beyond)):
            stretch = 0
            continue
        lost += 1
        stretch, first = stretch + 1, q if stretch == 0 else first
        worst = max(worst, (stretch, first), key=lambda v: v[0])
    if hits and worst[0] / fps > float(max_lost_s):
        failures.append(f'the play is outside the window for {worst[0] / fps:.1f}s from +{worst[1] / fps:.1f}s (limit {float(max_lost_s):.1f}s): '
                        'neither the ball nor, where its place is not known, a player in play is in it')

    def signs_at(q):
        """The columns that each sign at the frame `q` wants in the window: the ball with the room that the planner gives it, and the one who hits then or to whom the ball flies (`hold`)."""
        out = [] if np.isnan(wish[q]) else [(max(0.0, wish[q] - tf.ROOM_BALL), min(W_DESIGN, wish[q] + tf.ROOM_BALL))]
        for h in hits:
            if abs(h['f'] - q) <= round_hit + 1 or h.get('hold', (0, -1))[0] <= q <= h.get('hold', (0, -1))[1] or tf.beside_film(h) and h.get('a', q + 1) <= q <= h.get('b', -1):
                box = boxes[q].get(h['pid'])
                out.append(wanted(box[0], box[2]) if box else wanted(h['lo'], h['hi']))
        return out + [wanted(boxes[q][k][0], boxes[q][k][2]) for f, k in [*facts['asks'].items(), *facts['far_hits']] if abs(f - q) <= round_hit + 1 and k in boxes[q]]

    # a ball that is over the top of the picture `PLAY_TOP_S` after its last place, at its last speed, and is higher there than a far player reaches: a fast flat ball to the far side goes up in the picture too
    over = tf._far_side(boxes, far)
    lobs = [int(round((bt0 + w[-1][0] / bfps - t0) * fps)) for w in (fl['pts'] for fl in facts['flights']) if len(w) >= 4 and w[-1][2] < w[-4][2] and (not over or w[-1][2] < over[0] - 2.5 * over[1]) and w[-1][2] + (w[-1][2] - w[-4][2]) / (w[-1][0] - w[-4][0]) * PLAY_TOP_S * bfps <= 0.0]
    dark_s, moved = _moves_blind(vx, vw, boxes, facts['known'], facts['keep'], fps, lo, hi, wanted, signs_at, lobs, far, {q for h in hits if tf.beside_film(h) for q in range(h['f'], h['stay'] + 1)})
    failures += [f'the window moved blind from +{a / fps:.1f}s to +{b / fps:.1f}s: {far_:.0f} columns with no ball and no hit to say so (limit {PLAY_BLIND_WAY:.0f})' for a, b, far_ in moved]
    # of the hits that can be a near player's: not the sounds of the far side, nor a ball that nobody played
    all_hits = len(hits) - len(unplayed) + others['count'] - again - afar
    by_hitter = sum(h['pid'] is not None or tf.beside_film(h) for h in hits) - len(unplayed) + whose
    few = all_hits >= PLAY_LEAST_SOUNDS and by_hitter < PLAY_LEAST_BY_HITTER[0] * all_hits
    why = f'only {by_hitter} of {all_hits} hits could be judged by the player who hit ({by_hitter / all_hits:.0%}, limit {PLAY_LEAST_BY_HITTER[0]:.0%}), and for {dark_s:.1f}s no sign says where the play is' if few else None
    signs, outside = _near_signs(flights, records, far, float(track['t0']), float(track.get('fps') or fps), t0, bt0, fps, bfps, lo, hi, vx, vw, s)
    more = {'hits': {'checked': len(inside_film), 'outside': missed, 'outside_film': len(hits) - len(inside_film), 'cut': cut}, 'near_signs': {'count': signs, 'outside': outside},
            'lost': {'longest_s': round(worst[0] / fps, 2), 'at_s': None if worst[1] is None else round(worst[1] / fps, 2),
                     'share': round(lost / float(hi - lo), 4)}, 'known': round(known / float(hi - lo), 4),
            'heard': others, 'hitter': {'hits': all_hits, 'known': by_hitter, 'share': round(by_hitter / all_hits, 4) if all_hits else None, 'shown': shown, 'far': afar, 'not_judged': why}, 'judged': round(judged / float(ends - lo), 4),
            'blind': {'longest_s': round(blind[0] / fps, 2), 'at_s': None if blind[1] is None else round(blind[1] / fps, 2)}, 'no_sign': {'s': round(dark_s, 2), 'moved': len(moved)},
            'ball': {'known': round(ball_known / float(hi - lo), 4), 'inside': round(float(ball_in) / ball_known, 4) if ball_known else None,
                     'longest_out_s': round(away[0] / fps, 2), 'at_s': None if away[1] is None else round(away[1] / fps, 2)}}
    if not failures and not (hits and all_hits):          # nor with nothing but a ball that went out and sounds of the far side
        return _not_judged('no near hit is known in the point', **more)
    if not failures and judged < PLAY_MIN_JUDGED * (ends - lo):
        return _not_judged(f'the place of the ball or a hit is known in only {judged / float(ends - lo):.0%} of the point', **more)
    if not failures and known < PLAY_MIN_KNOWN * (hi - lo):
        return _not_judged(f'the ball or a player is known in only {known / float(hi - lo):.0%} of the point', **more)
    return {'ok': not failures, 'reason': None, 'failures': failures, **more}


def _near_signs(flights, records, far, tr_t0, tr_fps, t0, bt0, fps, bfps, lo, hi, vx, vw, s):
    """`(count, outside)`: the starts and ends of flights next to a near player, and those with the middle of the player outside
    the window. This is the count "hitter out, every sign of a near hit in the ball file" in the README of `tallfollow`. Pure."""
    near = {}
    for pid, rec in records:
        for f, b in zip(rec.get('f') or [], rec.get('box') or []) if pid not in far and rec.get('zone') != 'far' else ():
            near.setdefault(int(round((float(f) / tr_fps + tr_t0 - t0) * fps)), []).append([float(v) * s for v in b[:4]])
    count = outside = 0
    before = None
    for pts in (fl['pts'] for fl in flights if len(fl.get('pts') or []) >= 4):
        for f, x, y in (pts[0][:3], pts[-1][:3]):
            at = float(f) / bfps + bt0 - t0
            q, x, y = int(round(at * fps)), float(x) * s, float(y) * s
            if not lo / fps - 0.3 <= at <= hi / fps + 0.3 or not 0 <= q < len(vx) or (before is not None and abs(q - before) < 0.32 * fps):
                continue
            box = next((b for j in range(q - 3, q + 4) for b in near.get(j, ())
                        if abs(0.5 * (b[0] + b[2]) - x) < 1.3 * (b[2] - b[0]) and b[1] - 80.0 < y < b[3]), None)
            if box:
                count, before = count + 1, q
                outside += not vx[q] <= 0.5 * (box[0] + box[2]) <= vx[q] + vw[q]
    return count, outside


def _read_json(path):
    """The object in a JSON file, or None when there is no such file or it is broken."""
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, TypeError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _play_of_clip(match_dir, cid, point, vx, view, t0, serve_frame, fps, segment=None, width=W_DESIGN, dead_frame=None, end_t=None):
    """`check_play_framing` for one clip, with the files that the drawing used. It never raises: what is missing or
    broken gives "not judged". `segment`: the file that `render.py` drew the clip from (the point when there is none).
    `end_t`: the end of the clip in the follow file; the plan must reach that, and the end in `segment`."""
    try:
        import tallfollow
        # the follow file has the rate with four decimals; 29.97 for 30000/1001 is enough to give a heard hit to another player
        exact = round(fps * 1.001) * 1000.0 / 1001.0
        fps = exact if abs(exact - fps) < 1e-3 else fps
        src = segment or point or {}
        paths = [p for p in (src.get('track'), (point or {}).get('track'), os.path.join(match_dir, 'tracks', f'{cid}.json')) if p]
        trf = next((p for p in paths if os.path.isfile(p)), paths[-1])
        track = _read_json(trf)
        if track is None:
            return _not_judged('no tracks of the players' if not os.path.isfile(trf) else 'the file of the tracks is broken')
        bf = next((p for p in (tallfollow.prefer_ball_path(trf), os.path.join(match_dir, 'ball', f'{cid}.npz')) if os.path.isfile(p)), None)
        try:
            flights, bt0, bfps = tallfollow.flights_of(bf) if bf else ([], 0.0, 30.0)
        except Exception as e:      # numpy tries a file that it does not know as a pickle
            return _not_judged(f'the file of the ball is broken ({type(e).__name__})')
        if serve_frame is None and src.get('serve_t') is not None:
            serve_frame = max(0, int(round((float(src['serve_t']) - t0) * fps)))
        dead_t = next((src[k] for k in ('dead', 'dead_t', 'last_t') if src.get(k) is not None), None)
        if dead_frame is None and dead_t is not None and serve_frame is not None:
            dead_frame = max(serve_frame + 1, int(round((float(dead_t) - t0) * fps)))
        ends = [float(e) for e in (end_t, (segment or {}).get('t1')) if e is not None]
        frames = (max(ends) - t0) * fps if ends else None
        hits = [float(h) for h in src.get('hit_times') or src.get('hits') or [] if isinstance(h, (int, float))]
        return check_play_framing(vx, view, track, flights, t0, bt0, serve_frame, dead_frame, hits_s=hits, fps=fps, bfps=bfps, width=width, frames=frames,
                                  strong=tallfollow.strong_flights(bf, width) if bf else (), body_free=os.path.basename(os.path.dirname(bf or '')) == 'ball3d')
    except Exception as e:      # data that nobody thought of: say so, do not stop the report of the whole reel
        return _not_judged(f'{type(e).__name__}: {e}')


def _number_only(res):
    """The answer of a check that is kept as a number: what it would have said stays in `would_fail`, and nothing fails."""
    return {**res, 'ok': None, 'would_fail': res['failures'], 'failures': []}


def _broken_follow(doc):
    """The first number of a follow file that is there and cannot be right, in words, or None."""
    for key, above in (('fps', 0), ('width', 0), ('view', 0), ('t0', None), ('t1', None), ('serve_frame', None)):
        if doc.get(key) is not None and not _is_real(doc[key], above):
            return f'{key} in the follow file is not a right number: {doc[key]!r}'
    return None


def _tag(line):
    """The last word of the mark that a line begins with: `play` of "[c0 play] ...", `tall` of "[tall] ..."."""
    return line.split(']')[0].split(' ')[-1].strip('[')


def _few_by_hitter(clips):
    """`[a line]` when fewer of the hits of the whole reel were judged by the one who hit than `PLAY_LEAST_BY_HITTER` says, or when no hit of it has its near player in the window, else `[]`. Pure."""
    plays = [c['play'] for c in clips.values() if (c.get('play') or {}).get('hitter')]
    hits, known = (sum(p['hitter'][k] for p in plays) for k in ('hits', 'known'))
    dark = sum(p['no_sign']['s'] for p in plays)
    if hits and not sum(p['hitter']['shown'] for p in plays):
        return [f'[tall] at none of the {hits} hits of the reel is the near player who hit in the window: a reel that never shows them does not pass']
    return [f'[tall] only {known} of {hits} hits of the reel could be judged by the player who hit ({known / hits:.0%}, limit {PLAY_LEAST_BY_HITTER[1]:.0%}), and for {dark:.1f}s of play no sign says where it is: this check saw too little to pass the reel'
            ] if hits and known < PLAY_LEAST_BY_HITTER[1] * hits else []


def _play_summary(clips, failures, not_judged):
    """The play check of all clips and the tall file itself in one place: `verdict`, and the counts per clip and together.
    Of the two lists only the lines marked `play` or `tall` count: another check that fails or stops says nothing about the play."""
    plays = {cid: c['play'] for cid, c in clips.items() if c.get('play')}
    failed = sum(p['ok'] is False for p in plays.values())
    wrong = [f for f in failures if _tag(f) in ('play', 'tall')] or _few_by_hitter(clips)
    not_judged = [f for f in not_judged if _tag(f) in ('play', 'tall')] or [k for k, p in plays.items() if p['ok'] is None]
    count = lambda *keys: sum(p.get(keys[0], {}).get(keys[1], 0) for p in plays.values())
    all_hits = count('hitter', 'hits')
    return {
        'hits_judged_by_hitter': round(count('hitter', 'known') / all_hits, 4) if all_hits else None,
        'hitter_not_judged': {k: [p['hitter']['known'], p['hitter']['hits']] for k, p in plays.items() if p.get('hitter', {}).get('not_judged')},
        'no_sign_s': round(count('no_sign', 's'), 2), 'moved_blind': count('no_sign', 'moved'),
        'verdict': 'FAIL' if wrong else 'PASS' if plays and not not_judged else 'NOT JUDGED',
        'clips': len(plays), 'clips_failed': failed, 'clips_not_judged': sum(p['ok'] is None for p in plays.values()),
        'hits': count('hits', 'checked'), 'hitter_outside': count('hits', 'outside'), 'outside_film': count('hits', 'outside_film') + count('heard', 'outside_film'),
        'near_signs': count('near_signs', 'count'), 'near_signs_outside': count('near_signs', 'outside'),
        'longest_lost_s': max([p['lost']['longest_s'] for p in plays.values() if p.get('lost')], default=None),
        'heard_hits': count('heard', 'count'), 'heard_outside': count('heard', 'outside'), 'heard_not_judged': count('heard', 'not_judged'),
        'longest_ball_out_s': max([p['ball']['longest_out_s'] for p in plays.values() if p.get('ball')], default=None),
        'least_judged': min([p['judged'] for p in plays.values() if p.get('judged') is not None], default=None),
        'longest_blind': max(({'clip': k, **p['blind']} for k, p in plays.items() if p.get('blind')), key=lambda v: v['longest_s'], default=None),
    }


def _result(failures, not_judged, checks):
    """The answer of the whole check. `ok` is True only when nothing failed AND everything could be judged."""
    return {
        'ok': not failures and not not_judged,
        'verdict': 'FAIL' if failures else 'NOT JUDGED' if not_judged else 'PASS',
        'failure_count': len(failures),
        'failures': failures,
        'not_judged': not_judged,
        'checks': checks,
    }


def verdict_line(res):
    """PASS, NOT JUDGED (n reasons) or FAIL (n issues) for the log."""
    if res['failures']:
        return f"FAIL ({res['failure_count']} issues)"
    return f"NOT JUDGED ({len(res['not_judged'])} reasons)" if res.get('not_judged') else 'PASS'


def play_line(play):
    """The play check of a reel in one line for the log."""
    least = 'nothing' if play['least_judged'] is None else f"{play['least_judged']:.0%} or more"
    blind = play['longest_blind']
    look = f", nothing known for {blind['longest_s']} s from +{blind['at_s']} s of {blind['clip']}: look there" if blind and blind['longest_s'] else ''
    few = ', '.join(f'{k} {known} of {hits}' for k, (known, hits) in sorted((play.get('hitter_not_judged') or {}).items()))
    return (f"{play['verdict']}: hitter outside {play['hitter_outside']} of {play['hits']} known near hits ({play['outside_film']} more by a player outside the film), "
            f"{play['heard_outside']} of {play['heard_hits']} other heard hits outside, {play['heard_not_judged']} of them not judged, "
            f"{'no hit' if play['hits_judged_by_hitter'] is None else format(play['hits_judged_by_hitter'], '.0%') + ' of all hits'} judged by the hitter{f' (too few to say, look there: {few})' if few else ''}, "
            f"no sign of the play for {play['no_sign_s']} s ({play['moved_blind']} moves of the window in it), "
            f"longest time without a ball whose place is known {play['longest_ball_out_s']} s, judged {least} of each point{look} "
            f"({play['near_signs_outside']} of {play['near_signs']} signs of a near hit), {play['clips_failed']} clips failed, "
            f"{play['clips_not_judged']} of {play['clips']} not judged, longest time without the ball and the players in play {play['longest_lost_s']} s")


def check_replay_merit(point, team_of, max_finish_lag_s=1.8, min_overhead_wrist=0.14, min_winner_conf=0.70):
    """Reject replays of the losing team, uncertain winners, or non-decisive mid-rally groundstrokes.
    Ball-following replays (`replay.on == 'ball'`) name nobody and are checked for unnamedness, rally-end
    placement, clip bounds, a shot inside the window with film after it, the share of the seen ball and an end
    that is not after the dead ball, instead of team/winner attribution. The pictures of each replay (`replay.how`)
    are real ones, or each real one stands twice: there is no third way. Pure."""
    rep = (point or {}).get('replay')
    if not rep:
        return {'ok': True, 'has_replay': False, 'failures': []}
    failures = []
    if rep.get('how', 'real') not in ('real', 'twice'):      # as reel.json says it (fastreel.py replays_of); the plan of a film of 60 does not say it
        failures.append(f"the pictures of the replay are {rep.get('how')!r}, not 'real' or 'twice'")
    start_t = point.get('start_t')
    end_t = point.get('end')
    last_t = point.get('last_t')
    if rep.get('on') == 'ball':
        if rep.get('who') is not None:
            failures.append(f"ball replay must not name a player (who={rep.get('who')})")
        t0 = rep.get('t0') if rep.get('t0') is not None else (float(rep['t']) - float(rep.get('before', 1.1)) if rep.get('t') is not None else None)
        t1 = rep.get('t1') if rep.get('t1') is not None else (float(rep['t']) + float(rep.get('after', 1.1)) if rep.get('t') is not None else None)
        is_finishing = t1 is not None and last_t is not None and float(t1) >= float(last_t) - float(max_finish_lag_s)
        if t1 is not None and last_t is not None and not is_finishing:
            failures.append(f'ball replay ending at t1={t1} is not at the end of the rally (last_t={last_t})')
        if t0 is not None and start_t is not None and float(t0) < float(start_t) - 0.5:
            failures.append('replay window starts before clip start_t')
        if t1 is not None and end_t is not None and float(t1) > float(end_t) + 0.5:
            failures.append('replay window extends past clip end')
        # the limits of last_shot.py, by which the plan made it; 0.02: the two decimals of its times
        hit, seen, dead_t = rep.get('hit'), rep.get('seen'), point.get('dead_t')
        if hit is None or t0 is None or t1 is None or not float(t0) - 0.02 <= float(hit) <= float(t1) - last_shot.BALL_AFTER + 0.02:
            failures.append(f'ball replay {t0}-{t1} does not show its shot (hit={hit}) with {last_shot.BALL_AFTER} s after it')
        if seen is None or float(seen) < last_shot.BALL_MIN_SHARE - 0.001:
            failures.append(f'the ball is seen in too little of the ball replay (seen={seen}, need {last_shot.BALL_MIN_SHARE})')
        if t1 is not None and dead_t is not None and float(t1) > float(dead_t) + last_shot.SETTLE + 0.02:
            failures.append(f'ball replay ends at t1={t1}, after the dead ball ({dead_t})')
        return {
            'ok': not failures,
            'has_replay': True,
            'on': 'ball',
            'who': None,
            'who_team': None,
            'point_won': point.get('won') if point.get('won') in (0, 1) else point.get('engine_won'),
            'is_finishing': is_finishing,
            'is_overhead': False,
            'failures': failures,
        }
    who = rep.get('who')
    t_rep = rep.get('t')
    won = point.get('won') if point.get('won') in (0, 1) else point.get('engine_won')
    won_conf = point.get('won_confidence')
    who_team = (team_of or {}).get(int(who)) if who is not None else None
    if won in (0, 1) and who_team is not None and int(who_team) != int(won):
        failures.append(f'replay features losing team (P{who} team={who_team} != point won={won})')
    if won_conf is not None and float(won_conf) < float(min_winner_conf):
        failures.append(f'replay point winner confidence {float(won_conf):.2f} < {float(min_winner_conf):.2f}')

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
    if t_rep is not None and start_t is not None and float(t_rep) - before < float(start_t) - 0.5:
        failures.append('replay window starts before clip start_t')
    if t_rep is not None and end_t is not None and float(t_rep) + after > float(end_t) + 0.5:
        failures.append('replay window extends past clip end')

    return {
        'ok': not failures,
        'has_replay': True,
        'on': 'player',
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
    want_last_score=None,
    want_final_score=None,
):
    """Verify clean ending, no black flashes, no audio cliff at stats_card, smooth fade-out, and A/V sync.

    `want_last_score`, `want_final_score`: has points.json the card "last sure score on film" (part `lastscore`), the card "final score"
    (part `finalscore`)? None: nobody asks. Such a card is not the end card: it stands once, right before it, for 3 s or more. Pure."""
    failures = []
    segs = list(segments or [])
    if not segs:
        return {'ok': False, 'failures': ['no segments found']}

    kinds = [str(s.get('kind', '')) for s in segs]
    has_stats = 'stats_card' in kinds
    has_outro = any(str(s.get('name', '')).startswith('outro') or (s.get('kind') == 'card' and s.get('name') not in SCORE_CARDS) for s in segs[-2:])
    if not has_outro:
        failures.append('missing outro end card at end of reel')
    for s in segs:
        if s.get('kind') == 'stats_card' and float(s.get('dur', 0.0)) < 3.0:
            failures.append(f"stats_card too short ({s.get('dur')}s < 3.0s)")
        if str(s.get('name', '')).startswith('outro') and float(s.get('dur', 0.0)) < 3.0:
            failures.append(f"outro card too short ({s.get('dur')}s < 3.0s)")
        if s.get('name') in SCORE_CARDS and float(s.get('dur', 0.0)) < 3.0:
            failures.append(f"card of the {SCORE_CARDS[s['name']]} too short ({s.get('dur')}s < 3.0s)")
    has_card = {}
    for part, want in (('lastscore', want_last_score), ('finalscore', want_final_score)):
        at = [i for i, s in enumerate(segs) if s.get('name') == part]
        has_card[part] = bool(at)
        if want is not None and len(at) != int(bool(want)):
            failures.append(f'{len(at)} cards of the {SCORE_CARDS[part]}, the plan has {int(bool(want))}')
        if any(any(not str(s.get('name', '')).startswith('outro') for s in segs[i + 1:]) for i in at):
            failures.append(f'the card of the {SCORE_CARDS[part]} is not right before the end card')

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
        'has_last_score': has_card['lastscore'],
        'has_final_score': has_card['finalscore'],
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

    # The cards with the score of the match: the typed result as it was typed, or the last sure score on film, never both
    import honest
    typed = [honest.typed_score(m.get('score')) for m in ((req or {}).get('matches') or [])]
    typed = typed[0] if len(typed) == 1 and isinstance(typed[0], dict) else None
    final, last = ((points_doc or {}).get(k) for k in ('final_score', 'last_score'))
    if typed and last:
        failures.append(f"the card of the last score on film, and the match has the typed result {typed['sets']}")
    if final and {k: final.get(k) for k in ('sets', 'decided', 'open')} != typed:
        failures.append(f"the card of the final score says {final.get('sets')}, decided {final.get('decided')}, open {final.get('open')}, the typed result is {typed}")
    if last:      # score-sets.json is the count that the box of the reel comes from, with the names of the teams
        want = honest.last_score(score_doc)
        want = want and {'names': score_doc['pairs'], 'sets': want['sets'], 'running': want['running']}
        if {k: last.get(k) for k in ('names', 'sets', 'running')} != want:
            failures.append(f"the card of the last score says {last.get('sets')} and {last.get('running')} for {last.get('names')}, the count of the film says {want}")

    # 4. Stream encoding sanity
    if isinstance(stream_info, dict):
        if stream_info.get('pix_fmt') and stream_info['pix_fmt'] != 'yuv420p':
            failures.append(f"unexpected pix_fmt={stream_info['pix_fmt']!r} (expected 'yuv420p')")
        if stream_info.get('color_primaries') and stream_info['color_primaries'] != 'bt709':
            failures.append(f"unexpected color_primaries={stream_info['color_primaries']!r} (expected 'bt709')")

    return {'ok': not failures, 'failures': failures}


def check_pan_smoothness(
    vx,
    ball_x,
    serve_idx,
    dead_idx,
    fps=30.0,
    view=DEFAULT_TALL_VIEW,
    max_mean_pxf=5.0,
    max_p95_pxf=15.0,
    max_peak_pxf=16.5,
    max_accel_pxf2=2.5,
    max_rev_per_s=0.45,
    max_rev_in_3s=2,
    max_center_offset_px=170.0,
    dir_thr=1.0,
):
    """Catch bang-bang stop-go jolts (`|Δv| > 2.5 px/f²`), 4-frame twitches, whip spikes (`> 16.5 px/f`),
    dizzy back-and-forth panning (01:09), whip-pan overshoots (00:52, 01:03, 01:22), and poor ball centering
    (`max_center_offset_px=None`: that distance is only reported).

    Pure stdlib — runs identically in CI, --preflight, and full --strict QA.
    """
    vx_l = [float(x) for x in ([] if vx is None else vx)]
    if _each_view(view):      # a window that widens has two edges: judge the way of its middle
        vx_l, view = [x + 0.5 * _view_at(view, k) for k, x in enumerate(vx_l)], 0.0
    n = len(vx_l)
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx)))
    if hi - lo < 6:
        return {
            'ok': True, 'mean_pxf': 0.0, 'p95_pxf': 0.0, 'max_pxf': 0.0,
            'max_accel_pxf2': 0.0, 'p95_accel_pxf2': 0.0, 'jolt_frames': 0, 'twitches': [],
            'rev_per_s': 0.0, 'max_rev_3s': 0, 'overshoots': [], 'mean_center_offset_px': None,
            'failures': [],
        }

    fps_f = max(1.0, float(fps))
    vw = float(view)
    dx = [vx_l[k + 1] - vx_l[k] for k in range(lo, hi - 1)]
    abs_dx = [abs(d) for d in dx]
    abs_sorted = sorted(abs_dx)
    mean_pxf = sum(abs_dx) / float(len(abs_dx))
    p95_idx = min(len(abs_sorted) - 1, int(0.95 * (len(abs_sorted) - 1)))
    p95_pxf = abs_sorted[p95_idx]
    max_pxf = abs_sorted[-1]

    # QA v2.2 acceleration & jolt detector (includes pre-serve dead-stop -> serve_idx launch transition!)
    pre_dx = []
    if lo >= 2:
        pre_dx.append(vx_l[lo - 1] - vx_l[lo - 2])
    if lo >= 1:
        pre_dx.append(vx_l[lo] - vx_l[lo - 1])
    dx_ext = pre_dx + dx
    acc_vals = [abs(dx_ext[i + 1] - dx_ext[i]) for i in range(len(dx_ext) - 1)]
    if acc_vals:
        acc_sorted = sorted(acc_vals)
        max_accel = acc_sorted[-1]
        p95_accel = acc_sorted[min(len(acc_sorted) - 1, int(0.95 * (len(acc_sorted) - 1)))]
        worst_acc_i = max(range(len(acc_vals)), key=lambda i: acc_vals[i])
        worst_acc_f = lo + worst_acc_i - len(pre_dx) + 1
        jolt_frames = sum(1 for a in acc_vals if a > 6.5)
    else:
        max_accel = 0.0
        p95_accel = 0.0
        worst_acc_f = lo
        jolt_frames = 0

    # QA v2.2 twitch detector: flag any <= 6-frame window swinging both > +4.0 px/f and < -4.0 px/f
    twitches = []
    win_tw = 6
    i_tw = 0
    while i_tw < len(dx):
        sl = dx[i_tw:min(len(dx), i_tw + win_tw)]
        mx_s, mn_s = max(sl), min(sl)
        if mx_s > 4.0 and mn_s < -4.0:
            twitches.append({
                'frame': lo + i_tw,
                't_s': round((lo + i_tw) / fps_f, 2),
                'min_dx': round(mn_s, 1),
                'max_dx': round(mx_s, 1),
            })
            i_tw += win_tw
        else:
            i_tw += 1

    # Track significant direction reversals and their frame indices
    rev_frames = []
    last_dir = 0
    for off, d in enumerate(dx):
        cur_dir = 1 if d > float(dir_thr) else (-1 if d < -float(dir_thr) else 0)
        if cur_dir != 0:
            if last_dir != 0 and cur_dir != last_dir:
                rev_frames.append(lo + off)
            last_dir = cur_dir
    dur_s = max(1.0 / fps_f, (hi - lo) / fps_f)
    rev_per_s = len(rev_frames) / dur_s

    # Sliding 3-second dizzy-pan window (catches localized erratic back-and-forth like 01:09!)
    win_3s = int(round(3.0 * fps_f))
    max_rev_3s = 0
    worst_3s_frame = None
    for idx_r, rf in enumerate(rev_frames):
        cnt_r = 0
        for rf2 in rev_frames[idx_r:]:
            if rf2 - rf <= win_3s:
                cnt_r += 1
            else:
                break
        if cnt_r > max_rev_3s:
            max_rev_3s = cnt_r
            worst_3s_frame = rf

    # Overshoot detector: flag quick snap-backs where crop swings past a known ball (or reverses by >= 120px within 0.70s)
    overshoots = []
    win_os = max(3, int(round(0.70 * fps_f)))
    bx_l = list([] if ball_x is None else ball_x)
    for rf in rev_frames:
        a0 = max(lo, rf - win_os)
        a1 = min(hi - 1, rf + win_os)
        swing_in = vx_l[rf] - vx_l[a0]
        swing_out = vx_l[a1] - vx_l[rf]
        if swing_in * swing_out < 0.0 and min(abs(swing_in), abs(swing_out)) >= 120.0:
            # Confirm ball (if observed near rf) was actually left behind on the opposite side of crop center
            b_near = [float(bx_l[k]) for k in range(max(lo, rf - 4), min(len(bx_l), rf + 5)) if _is_num(bx_l[k])]
            if b_near:
                b_med = _median(b_near)
                c_rf = vx_l[rf] + 0.5 * vw
                # If swinging right (swing_in > 0) pushed crop center > 110 px PAST the ball to the right (or vice versa)
                if (swing_in > 0.0 and c_rf - b_med > 110.0) or (swing_in < 0.0 and b_med - c_rf > 110.0):
                    overshoots.append({
                        'frame': rf, 't_s': round(rf / fps_f, 2),
                        'swing_in': round(swing_in, 1), 'swing_out': round(swing_out, 1),
                        'overshoot_px': round(abs(c_rf - b_med), 1),
                    })
            elif min(abs(swing_in), abs(swing_out)) >= 170.0:
                overshoots.append({
                    'frame': rf, 't_s': round(rf / fps_f, 2),
                    'swing_in': round(swing_in, 1), 'swing_out': round(swing_out, 1),
                    'overshoot_px': round(min(abs(swing_in), abs(swing_out)), 1),
                })

    # Mean absolute offset of observed ball from crop center (catches edge-hugging pan at 00:52)
    offsets = []
    for k in range(lo, min(hi, len(bx_l))):
        if _is_num(bx_l[k]):
            offsets.append(abs((vx_l[k] + 0.5 * vw) - float(bx_l[k])))
    mean_off = (sum(offsets) / float(len(offsets))) if offsets else None

    failures = []
    if mean_pxf > float(max_mean_pxf):
        failures.append(f'pan mean speed {mean_pxf:.2f} px/f > {float(max_mean_pxf):.1f} px/f (too restless)')
    if p95_pxf > float(max_p95_pxf):
        failures.append(f'pan p95 speed {p95_pxf:.2f} px/f > {float(max_p95_pxf):.1f} px/f (too fast)')
    if max_pxf > float(max_peak_pxf):
        failures.append(f'pan peak whip speed {max_pxf:.1f} px/f > {float(max_peak_pxf):.1f} px/f')
    if max_accel > float(max_accel_pxf2):
        failures.append(
            f'pan jolt / bang-bang accel {max_accel:.2f} px/f² > {float(max_accel_pxf2):.1f} px/f² '
            f'at f={worst_acc_f} ({worst_acc_f / fps_f:.1f}s; {jolt_frames} jolts > 6.5 px/f²)'
        )
    if twitches:
        ft = twitches[0]
        failures.append(
            f"pan twitch ({len(twitches)}x, e.g. f={ft['frame']} +{ft['t_s']}s: "
            f"dx {ft['min_dx']}..+{ft['max_dx']} px/f in <=6f)"
        )
    if rev_per_s > float(max_rev_per_s):
        failures.append(f'pan reversals {rev_per_s:.2f}/s > {float(max_rev_per_s):.2f}/s (dizzy)')
    if max_rev_3s > int(max_rev_in_3s):
        failures.append(
            f'dizzy pan burst: {max_rev_3s} reversals in 3s around f={worst_3s_frame} ({(worst_3s_frame or 0) / fps_f:.1f}s) '
            f'> {int(max_rev_in_3s)}'
        )
    if overshoots:
        first_os = overshoots[0]
        failures.append(
            f"pan overshoot ({len(overshoots)}x, e.g. f={first_os['frame']} +{first_os['t_s']}s: "
            f"in={first_os['swing_in']}px out={first_os['swing_out']}px)"
        )
    if mean_off is not None and max_center_offset_px is not None and mean_off > float(max_center_offset_px):
        failures.append(
            f'ball off-center mean {mean_off:.0f}px > {int(max_center_offset_px)}px (keep ball centered)'
        )

    return {
        'ok': not failures,
        'mean_pxf': round(mean_pxf, 2),
        'p95_pxf': round(p95_pxf, 2),
        'max_pxf': round(max_pxf, 2),
        'max_accel_pxf2': round(max_accel, 2),
        'p95_accel_pxf2': round(p95_accel, 2),
        'jolt_frames': jolt_frames,
        'twitches': twitches,
        'rev_per_s': round(rev_per_s, 3),
        'max_rev_3s': max_rev_3s,
        'overshoots': overshoots,
        'mean_center_offset_px': None if mean_off is None else round(mean_off, 1),
        'failures': failures,
    }


def check_hitter_in_frame(
    vx,
    hits_frames,
    track_frames,
    wrist_by_hit=None,
    ball_x=None,
    serve_idx=0,
    dead_idx=None,
    fps=30.0,
    view=DEFAULT_TALL_VIEW,
    min_hitter_box_frac=0.75,
    min_framed_rate=0.88,
    max_consec_missed=1,
):
    """Break TrackNet circularity by verifying the ACTIVE HITTER at every audio/racket hit is framed inside the crop.

    `hits_frames`: list of clip-relative frame indices for recorded hits in `[serve_idx, dead_idx]`.
    `wrist_by_hit`: optional dict `{hit_frame: {pid: wrist_spd}}` from pose keypoints.
    Catches blind-gap wrong-side pans (00:09, 01:09, 01:12, 01:22) where TrackNet had NaN and QA used to skip! Pure.
    """
    vx_l = [float(x) for x in ([] if vx is None else vx)]
    n = min(len(vx_l), len([] if track_frames is None else track_frames))
    lo = max(0, min(n, int(serve_idx)))
    hi = max(lo, min(n, int(dead_idx if dead_idx is not None else n)))
    fps_f = max(1.0, float(fps))
    bx_l = list([] if ball_x is None else ball_x)
    wbh = wrist_by_hit or {}

    checked = 0
    framed = 0
    consec_miss = 0
    max_consec_miss = 0
    missed = []
    blind_wrong_side = []

    for hf_raw in sorted(set(int(h) for h in (hits_frames or []))):
        if hf_raw < lo or hf_raw >= hi:
            continue
        f_boxes = track_frames[hf_raw] if hf_raw < len(track_frames) else {}
        if not f_boxes:
            continue
        # Identify the active striker independently of vx:
        # 1) Check observed ball_x near hit_frame (±4f first, else ±9f). When the ball is visible,
        #    only players physically within racket reach (box edge <= 280 px of ball_x) can be the striker!
        # 2) Strongest wrist swing among eligible candidates, else closest tracked player to observed ball_x.
        striker_pid = None
        how = None
        b_med = None
        if bx_l:
            b_near = [float(bx_l[k]) for k in range(max(lo, hf_raw - 4), min(len(bx_l), hf_raw + 5)) if _is_num(bx_l[k])]
            if not b_near:
                b_near = [float(bx_l[k]) for k in range(max(lo, hf_raw - 9), min(len(bx_l), hf_raw + 10)) if _is_num(bx_l[k])]
            if b_near:
                b_med = _median(b_near)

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
                how = 'wrist'
        if striker_pid is None and b_med is not None:
            best_p = min(
                f_boxes.items(),
                key=lambda kv: max(0.0, float(kv[1][0]) - b_med, b_med - float(kv[1][2])) + 0.1 * abs(0.5 * (float(kv[1][0]) + float(kv[1][2])) - b_med),
            )
            b_dist = max(0.0, float(best_p[1][0]) - b_med, b_med - float(best_p[1][2]))
            if b_dist <= 150.0:
                striker_pid = int(best_p[0])
                how = 'ball_near'
        if striker_pid is None:
            continue

        box = f_boxes.get(striker_pid) if striker_pid in f_boxes else f_boxes.get(str(striker_pid))
        if box is None or len(box) < 4:
            continue
        bx0 = max(0.0, float(box[0]))
        bx1 = min(W_DESIGN, float(box[2]))
        bw = max(1.0, bx1 - bx0)
        vxf = vx_l[hf_raw]
        vw = _view_at(view, hf_raw)
        ov = max(0.0, min(bx1, vxf + vw) - max(bx0, vxf))
        frac = ov / bw
        # Check physical upper bound in [0, 1920] so edge-of-film players aren't unfairly penalized
        ideal_vx = max(0.0, min(W_DESIGN - vw, 0.5 * (bx0 + bx1) - 0.5 * vw))
        ideal_frac = max(0.0, min(bx1, ideal_vx + vw) - max(bx0, ideal_vx)) / bw
        eff_req = min(float(min_hitter_box_frac), max(0.50, ideal_frac - 0.05))
        checked += 1
        if frac >= eff_req:
            framed += 1
            consec_miss = 0
        else:
            consec_miss += 1
            if consec_miss > max_consec_miss:
                max_consec_miss = consec_miss
            rec = {
                'frame': hf_raw,
                't_s': round(hf_raw / fps_f, 2),
                'pid': int(striker_pid),
                'how': how,
                'in_frac': round(frac, 2),
                'box_x': [round(bx0, 0), round(bx1, 0)],
                'crop': [round(vxf, 0), round(vxf + vw, 0)],
            }
            missed.append(rec)
            # Flag severe blind-gap wrong-side pan: striker completely off-screen while ball is blind!
            is_blind = (hf_raw >= len(bx_l)) or (not _is_num(bx_l[hf_raw]))
            striker_cx = 0.5 * (bx0 + bx1)
            if is_blind and frac <= 0.15 and abs((vxf + 0.5 * vw) - striker_cx) > 360.0:
                blind_wrong_side.append(rec)

    rate = (framed / float(checked)) if checked > 0 else 1.0
    missed_cnt = checked - framed
    max_allowed_misses = max(
        1 if checked >= 8 else 0,
        int(math.floor(checked * (1.0 - float(min_framed_rate)) + 1e-9)),
    )
    failures = []
    if checked >= 3 and missed_cnt > max_allowed_misses:
        failures.append(
            f'active hitter framed on {framed}/{checked} hits ({rate:.1%} < {float(min_framed_rate):.0%}; '
            f"e.g. f={missed[0]['frame']} +{missed[0]['t_s']}s P{missed[0]['pid']} {missed[0]['in_frac']:.0%} in crop)"
        )
    if max_consec_miss > int(max_consec_missed):
        failures.append(f'{max_consec_miss} consecutive missed hitters (> {int(max_consec_missed)})')
    if blind_wrong_side:
        bw0 = blind_wrong_side[0]
        failures.append(
            f"blind-gap wrong-side pan ({len(blind_wrong_side)}x): hitter P{bw0['pid']} at x={bw0['box_x']} "
            f"OFF SCREEN at +{bw0['t_s']}s while crop={bw0['crop']}"
        )

    return {
        'ok': not failures,
        'hits_checked': checked,
        'hits_framed': framed,
        'framed_rate': round(rate, 4),
        'max_consec_missed': max_consec_miss,
        'missed': missed[:8],
        'blind_wrong_side': blind_wrong_side[:6],
        'failures': failures,
    }


def check_midpoint_cut(
    hits_s,
    flights,
    bt0,
    bfps,
    end_t,
    dead_t=None,
    tail_wrist_peaks=None,
    active_ball_tail_s=0.30,
    active_hit_tail_s=0.85,
    active_swing_tail_s=0.55,
    min_swing_ws=0.22,
    stretch_end=None,
    stretch_pin_tail_s=1.25,
):
    """Catch clips that cut off in the middle of an active rally (e.g. c5 ending while near-right player is still hitting).

    Requires genuine cross-court rally flight (`x_span >= 180`, `travel >= 220`, continuing within `0.30 s` of `end_t`)
    or recorded hit / strong strike right at the cut, avoiding false positives on casual post-point ball tosses.
    Also catches stretch-pinned clips (`stretch_end - end_t <= 0.25 s`) where an active cross-court flight ended within
    `stretch_pin_tail_s` (`1.25 s`) of `end_t` (AH100 `c5` truncation where `extend_active_tail_from_ball` hit `stretch_end`).
    Pure stdlib.
    """
    failures = []
    et = float(end_t)
    late_hits = [round(float(h), 2) for h in (hits_s or []) if (et - float(active_hit_tail_s)) <= float(h) <= et + 0.05]
    if late_hits:
        failures.append(f'clip ends mid-point: recorded hit(s) at {late_hits} within {active_hit_tail_s:.2f}s of end={et:.2f}s')

    late_flights = []
    pinned_flights = []
    is_stretch_pinned = stretch_end is not None and (float(stretch_end) - et) <= 0.25
    bfps_f = max(1.0, float(bfps or 30.0))
    for fl in (flights or []):
        if fl.get('b3d_bridge'):
            continue
        pts_fl = fl.get('pts') or []
        if len(pts_fl) < 4:
            continue
        body = float(fl.get('body', 0.0) or 0.0)
        if body > 0.35:
            continue
        xs = [float(p[1]) for p in pts_fl]
        ys = [float(p[2]) for p in pts_fl]
        x_span = max(xs) - min(xs)
        trv = float(fl.get('travel') or 0.0) or math.hypot(x_span, max(ys) - min(ys))
        if trv < 220.0 or x_span < 180.0:
            continue
        t_end_fl = float(bt0) + float(pts_fl[-1][0]) / bfps_f
        t_st_fl = float(bt0) + float(pts_fl[0][0]) / bfps_f
        if t_st_fl <= et and t_end_fl >= et - float(active_ball_tail_s):
            late_flights.append((round(t_st_fl, 2), round(t_end_fl, 2), round(trv, 0)))
        elif is_stretch_pinned and t_st_fl <= et and t_end_fl >= et - float(stretch_pin_tail_s):
            pinned_flights.append((round(t_st_fl, 2), round(t_end_fl, 2), round(trv, 0)))
    if late_flights:
        failures.append(
            f'clip ends mid-point: active cross-court ball flight {late_flights[0]} still flying within '
            f'{active_ball_tail_s:.2f}s of end={et:.2f}s'
        )
    elif pinned_flights:
        pf = max(pinned_flights, key=lambda x: x[1])
        failures.append(
            f'clip pinned at stretch_end={float(stretch_end):.2f}s with active ball flight {pf} ending only '
            f'{et - pf[1]:.2f}s before cut (< {float(stretch_pin_tail_s):.2f}s; extend stretch)'
        )

    late_swings = [
        (round(float(t_sw), 2), int(pid), round(float(ws), 3))
        for (t_sw, pid, ws) in (tail_wrist_peaks or [])
        if (et - float(active_swing_tail_s)) <= float(t_sw) <= et + 0.05 and float(ws) >= float(min_swing_ws)
    ]
    if late_swings:
        failures.append(
            f'clip ends mid-point: player P{late_swings[0][1]} still swinging (ws={late_swings[0][2]}) '
            f'at {late_swings[0][0]}s right before end={et:.2f}s'
        )

    return {
        'ok': not failures,
        'late_hits': late_hits,
        'late_flights': late_flights[:4],
        'pinned_flights': pinned_flights[:4],
        'late_swings': late_swings[:4],
        'failures': failures,
    }


def check_titles_and_scorebox(
    points_doc,
    score_rows_by_clip=None,
    marathon_min_s=28.0,
    marathon_min_hits=18,
    long_min_s=18.0,
    long_min_hits=12,
    max_marathons=1,
    require_games=True,
    proven_game_clips=None,
):
    """Catch inflated 'Marathon rally' titles (e.g. 11.7-21.8s clips) and score boxes missing proven games.

    `score_rows_by_clip`: optional dict `{cid: score_row_from_score_sets_json}` matched via `stamp.match_score_row`.
    `proven_game_clips`: optional set/collection of clip IDs whose cumulative game score was mathematically proven
    by `honest.tiers` (`game_margin >= GAME_SURE`). When provided, sets-only on unproven clips is accepted as honest
    restraint (recorded in `unproven_sets_only_clips`), while dropping games on any proven clip still fails.
    When `None`, any sets-only clip fails when `require_games=True`. Pure stdlib.
    """
    failures = []
    pts = [p for p in ((points_doc or {}).get('points') or []) if isinstance(p, dict) and 'id' in p]
    srows = score_rows_by_clip or {}
    proven_set = set(str(x) for x in proven_game_clips) if proven_game_clips is not None else None
    marathons = []
    sets_only_clips = []
    unproven_sets_only_clips = []
    title_issues = []

    for pt in pts:
        cid = str(pt['id'])
        title = str(pt.get('title') or '').strip()
        srv = pt.get('serve_t')
        dead = pt.get('dead_t') if pt.get('dead_t') is not None else pt.get('last_t')
        dur = (float(dead) - float(srv)) if (srv is not None and dead is not None) else None
        hits_n = len(pt.get('hits') or []) if isinstance(pt.get('hits'), list) else None

        if title.lower() == 'marathon rally':
            marathons.append(cid)
            if dur is not None and dur < float(marathon_min_s):
                msg = f"[{cid} title] 'Marathon rally' too short ({dur:.1f}s < {float(marathon_min_s):.0f}s)"
                title_issues.append(msg)
                failures.append(msg)
            elif hits_n is not None and hits_n < int(marathon_min_hits):
                msg = f"[{cid} title] 'Marathon rally' too few hits ({hits_n} < {int(marathon_min_hits)})"
                title_issues.append(msg)
                failures.append(msg)
        elif title.lower() == 'long rally':
            if dur is not None and dur < float(long_min_s):
                msg = f"[{cid} title] 'Long rally' too short ({dur:.1f}s < {float(long_min_s):.0f}s)"
                title_issues.append(msg)
                failures.append(msg)
            elif hits_n is not None and hits_n < int(long_min_hits):
                msg = f"[{cid} title] 'Long rally' too few hits ({hits_n} < {int(long_min_hits)})"
                title_issues.append(msg)
                failures.append(msg)

        # Score box games completeness check (checks matched score-sets.json row first, else inline before)
        if require_games:
            srow = srows.get(cid)
            bef = (srow.get('before') if isinstance(srow, dict) else None)
            if bef is None:
                sb = pt.get('score') or pt.get('scorebox') or {}
                bef = sb.get('before') if isinstance(sb, dict) else None
            if bef is None and isinstance(pt.get('before'), dict):
                bef = pt.get('before')
            if isinstance(bef, dict) and 'sets' in bef and 'games' not in bef:
                if proven_set is not None and cid not in proven_set:
                    unproven_sets_only_clips.append(cid)
                else:
                    sets_only_clips.append(cid)

    if len(marathons) > int(max_marathons):
        failures.append(
            f"[titles] {len(marathons)} clips titled 'Marathon rally' ({marathons}) > max {int(max_marathons)} per reel"
        )
    if sets_only_clips:
        failures.append(
            f"[scorebox] clips {sets_only_clips} show sets-only without games column"
        )

    return {
        'ok': not failures,
        'marathons': marathons,
        'sets_only_clips': sets_only_clips,
        'unproven_sets_only_clips': unproven_sets_only_clips,
        'title_issues': title_issues,
        'failures': failures,
    }


def _played_v9_cov_lifts(pts_doc, match_dir):
    """Compute exact played-window `[serve_t .. dead_t]` `(cov_2d, cov_3d)` per clip from `match/ball3d/<cid>.npz`
    so pre-serve waits and post-dead walking tails never dilute the true rally 3D coverage lift.
    """
    out = {}
    pts = [p for p in ((pts_doc or {}).get('points') or []) if isinstance(p, dict) and 'id' in p]
    if not pts:
        return out
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import tallfollow
    for p in pts:
        cid = str(p['id'])
        srv = p.get('serve_t')
        dead = p.get('dead_t') if p.get('dead_t') is not None else p.get('last_t')
        if not (_is_num(srv) and _is_num(dead)) or float(dead) <= float(srv) + 0.5:
            continue
        p3d = os.path.join(match_dir, 'ball3d', f'{cid}.npz')
        if not os.path.isfile(p3d):
            continue
        fl, bt0, bfps = tallfollow.flights_of(p3d)
        if not fl or bfps <= 0:
            continue
        f_lo = int(round((float(srv) - bt0) * bfps))
        f_hi = int(round((float(dead) - bt0) * bfps))
        n_play = max(1, f_hi - f_lo + 1)
        obs_f = set()
        all_f = set()
        for f_rec in fl:
            is_br = bool(f_rec.get('b3d_bridge'))
            for q in (f_rec.get('pts') or []):
                fi = int(round(float(q[0])))
                if f_lo <= fi <= f_hi:
                    all_f.add(fi)
                    if not is_br:
                        obs_f.add(fi)
        out[cid] = (
            round(min(1.0, len(obs_f) / float(n_play)), 4),
            round(min(1.0, len(all_f) / float(n_play)), 4),
        )
    return out


def check_v9_deliverables(
    ball3d_summary,
    points_doc=None,
    require_v9=False,
    min_net_clear_m=-0.05,
    min_3d_cov_lift=0.05,
    played_cov_lifts=None,
):
    """Verify v9 3D physics sanity (no under-net 'verified' shots) and real visible v9 gains when require_v9=True.

    Scans BOTH top-level `ball3d_summary['shots']` (actual `ball_3d.py` output) and per-clip `clips[cid]['shots']`.
    When `played_cov_lifts` (`{cid: (cov_2d, cov_3d)}`) is supplied, measures mean 3D coverage lift over each clip's
    played rally window `[serve_t .. dead_t]` so pre-serve waits and post-dead walking tails do not dilute it.
    Pure stdlib.
    """
    failures = []
    if not isinstance(ball3d_summary, dict):
        if require_v9:
            failures.append('[v9] missing ball3d/summary.json')
        return {'ok': not failures, 'under_net_shots': [], 'mean_cov_lift': 0.0, 'replay_count': 0, 'failures': failures}

    # 1. Physics sanity: NO 'verified' net-crossing shot may pass below the net (e.g. c0 -0.255 m!)
    under_net = []
    seen_shots = set()

    def _check_shot_list(slist, fallback_cid=None):
        for sh in (slist or []):
            if not isinstance(sh, dict):
                continue
            cid_s = str(sh.get('clip') or fallback_cid or '?')
            nc = sh.get('net_clear_m') if sh.get('net_clear_m') is not None else sh.get('net_clear')
            if _is_num(nc) and float(nc) < float(min_net_clear_m):
                key = (cid_s, sh.get('t0'), round(float(nc), 3))
                if key not in seen_shots:
                    seen_shots.add(key)
                    under_net.append({
                        'clip': cid_s, 't0': sh.get('t0'),
                        'net_clear_m': round(float(nc), 3),
                        'speed_kmh': sh.get('speed_kmh') or sh.get('kmh'),
                    })

    _check_shot_list(ball3d_summary.get('shots'))
    clips_3d = ball3d_summary.get('clips') or {}
    cov_lifts = []
    played_map = played_cov_lifts if isinstance(played_cov_lifts, dict) else {}
    for cid, cinfo in (clips_3d.items() if isinstance(clips_3d, dict) else []):
        if not isinstance(cinfo, dict):
            continue
        if cid in played_map and len(played_map[cid]) >= 2:
            c2, c3 = played_map[cid][0], played_map[cid][1]
        else:
            c2 = cinfo.get('coverage_2d') if cinfo.get('coverage_2d') is not None else cinfo.get('cov_2d')
            c3 = cinfo.get('coverage_3d') if cinfo.get('coverage_3d') is not None else cinfo.get('cov_3d')
        if _is_num(c2) and _is_num(c3):
            cov_lifts.append(float(c3) - float(c2))
        _check_shot_list(cinfo.get('verified_shots') or cinfo.get('shots'), fallback_cid=cid)

    if under_net:
        failures.append(
            f"[v9 ball3d] {len(under_net)} 'verified' 3D shot(s) pass under the net "
            f"(< {min_net_clear_m:.2f}m): {under_net[:3]}"
        )

    mean_lift = (sum(cov_lifts) / float(len(cov_lifts))) if cov_lifts else 0.0
    pts = [p for p in ((points_doc or {}).get('points') or []) if isinstance(p, dict) and 'id' in p]
    replay_count = sum(1 for p in pts if p.get('replay'))

    if require_v9:
        fastest = ball3d_summary.get('fastest_shot')
        if not isinstance(fastest, dict) or not _is_num(fastest.get('speed_kmh') or fastest.get('kmh')):
            failures.append('[v9 ball3d] missing verified fastest_shot in ball3d/summary.json')
        # A v9 release must deliver real visible 3D improvement (meaningful 3D coverage lift OR visible 3D replay trail)
        if mean_lift < float(min_3d_cov_lift) and replay_count == 0:
            failures.append(
                f'[v9] no visible 3D reel improvement over v8f: mean 3D coverage lift is only +{mean_lift:.1%} '
                f'(< +{float(min_3d_cov_lift):.0%}) and 0 replays rendered for REPLAY_TRAIL'
            )

    return {
        'ok': not failures,
        'under_net_shots': under_net,
        'mean_cov_lift': round(mean_lift, 4),
        'replay_count': replay_count,
        'failures': failures,
    }


def check_fireball_3d_track(
    b3d_doc,
    play_t0=None,
    play_t1=None,
    fps=60.0,
    min_continuity_pct=98.0,
    min_real_pct=25.0,
    min_confident_pct=28.0,
    min_visible_pct=98.0,
    max_dropouts=0,
    max_off_span_s=0.05,
    max_step_px=195.0,
    max_seam_m=0.05,
    max_sim_z_m=6.2,
    max_reproj_median_px=5.5,
    allow_blind_sim=None,
):
    """Verify continuous single-ball 3D trajectory accuracy, rendered fireball visibility, canopy bounds & confidence (QA v2.8).

    Ensures the simulated + observed 3D trajectory has:
      - >= 98% continuity across `[play_t0 .. play_t1]` AND >= 98% rendered fireball visibility with 0 mid-rally
        on/off blinks (`dropout_count == 0`, `max_off_s <= 0.05 s`) via `fireball.fire_trail_3d` (AH128 Option 1),
      - >= 25% per-clip real visual observations (match-wide mean >= 36%),
      - >= 28% per-clip precision-first confident coverage (match-wide mean >= 40%),
      - 0 `sim_confident=True` simulated arcs exceeding 175 km/h (AH114 invariant),
      - 0 observed/guided arcs whose `obs_uv` median residual exceeds 12 px (AH112 invariant),
      - <= 5 cm 3D seam error between consecutive arcs (no multi-flight jumps),
      - <= 6.2 m simulated apex height (zero roof-truss rainbow arcs!),
      - <= 195 px per 60 fps frame max 2D screen step (allows fast near smashes while blocking teleports),
      - 0 out-of-court frames (`z <= 7.2 m`), and
      - <= 5.5 px median reprojection error on observed/guided arcs.
    Pure stdlib fallback when numpy is absent.
    """
    failures = []
    if not isinstance(b3d_doc, dict):
        return {
            'ok': False, 'continuity_pct': 0.0, 'visible_pct': 0.0, 'dropout_count': 0, 'max_off_s': 0.0,
            'real_pct': 0.0, 'confident_pct': 0.0, 'sim_tight_pct': 0.0, 'sim_blind_pct': 0.0,
            'max_seam_m': 0.0, 'max_sim_z_m': 0.0, 'max_step_px': 0.0, 'failures': ['missing ball3d clip json'],
        }
    arcs = b3d_doc.get('continuous_arcs') or []
    cam_d = b3d_doc.get('camera')
    if not arcs or not isinstance(cam_d, dict):
        return {
            'ok': False, 'continuity_pct': 0.0, 'visible_pct': 0.0, 'dropout_count': 0, 'max_off_s': 0.0,
            'real_pct': 0.0, 'confident_pct': 0.0, 'sim_tight_pct': 0.0, 'sim_blind_pct': 0.0,
            'max_seam_m': 0.0, 'max_sim_z_m': 0.0, 'max_step_px': 0.0, 'failures': ['missing continuous_arcs or camera in ball3d json'],
        }

    import ball_3d
    ypr_rad = [math.radians(float(a)) for a in cam_d['ypr']]
    sz = cam_d.get('size') or [ball_3d.W0, ball_3d.H0]
    cam = ball_3d.Camera3D(float(cam_d['f']), cam_d['C'], ypr_rad, k1=float(cam_d.get('k1', 0.0)), size=sz, k2=float(cam_d.get('k2') or 0.0))

    # 1. Exact seam continuity, canopy ceiling, sim_confident speed cap, and obs_uv integrity checks
    max_seam = 0.0
    max_t_gap = 0.0
    for i in range(len(arcs) - 1):
        a0, a1 = arcs[i], arcs[i + 1]
        tg = abs(float(a1['t0']) - float(a0['t1']))
        if tg > max_t_gap:
            max_t_gap = tg
        dm = math.sqrt(sum((float(a1['p0'][k]) - float(a0['p1'][k])) ** 2 for k in range(3)))
        if dm > max_seam:
            max_seam = dm
    if max_seam > float(max_seam_m):
        failures.append(f'3D arc seam jump {max_seam:.3f}m > {float(max_seam_m):.2f}m')
    if max_t_gap > 0.02:
        failures.append(f'3D arc time gap {max_t_gap:.3f}s > 0.02s')

    peak_sim_z = max(
        (float(a.get('max_z_m') or 0.0) for a in arcs if str(a.get('source') or '').startswith('sim_')),
        default=0.0,
    )
    if peak_sim_z > float(max_sim_z_m):
        failures.append(f'3D simulated apex {peak_sim_z:.2f}m > {float(max_sim_z_m):.1f}m (roof/canopy violation)')

    fast_conf = [
        float(a.get('speed_kmh') or 0.0)
        for a in arcs
        if str(a.get('source') or '').startswith('sim_') and bool(a.get('sim_confident')) and float(a.get('speed_kmh') or 0.0) > 175.0
    ]
    if fast_conf:
        failures.append(f'{len(fast_conf)} sim_confident arc(s) exceed 175 km/h (max={max(fast_conf):.1f} km/h)')

    bad_obs_arcs = 0
    for a in arcs:
        if not str(a.get('source') or '').startswith('sim_') and a.get('obs_uv'):
            med_e, _ = ball_3d._arc_obs_median_err_px(cam, a)
            if med_e is not None and med_e > 12.0:
                bad_obs_arcs += 1
    if bad_obs_arcs > 0:
        failures.append(f'{bad_obs_arcs} observed 3D arc(s) drift > 12 px median from obs_uv')

    # 2. Sample every 60 fps frame across [t_lo .. t_hi]
    t_lo = float(play_t0) if play_t0 is not None else (
        float(b3d_doc['play_t0']) if b3d_doc.get('play_t0') is not None else float(arcs[0]['t0'])
    )
    t_hi = float(play_t1) if play_t1 is not None else (
        float(b3d_doc['play_t1']) if b3d_doc.get('play_t1') is not None else float(arcs[-1]['t1'])
    )
    fps_f = max(1.0, float(fps))
    n_tot = max(1, int(round((t_hi - t_lo) * fps_f)) + 1)
    n_cov = 0
    n_obs = 0
    n_gtn = 0
    n_g4k = 0
    n_sim = 0
    n_sim_tight = 0
    n_sim_blind = 0
    oob = 0
    max_step = 0.0
    prev_uv = None
    for k in range(n_tot):
        tk = t_lo + k / fps_f
        ak = None
        for a in arcs:
            if float(a['t0']) - 1e-3 <= tk <= float(a['t1']) + 1e-3:
                ak = a
                break
        if ak is None:
            prev_uv = None
            continue
        ev = ball_3d.evaluate_arc(ak, tk)
        p = ev['pos']
        if not ball_3d._in_court_bounds(p, margin_xy=1.0, z_lo=-0.15, z_hi=7.2):
            oob += 1
        n_cov += 1
        src = str(ak.get('source') or 'observed')
        if src == 'observed':
            n_obs += 1
        elif src == 'guided_tracknet':
            n_gtn += 1
        elif src == 'guided_4k':
            n_g4k += 1
        else:
            n_sim += 1
            if src == 'sim_blind' or (ak.get('sim_confident') is False):
                n_sim_blind += 1
            else:
                n_sim_tight += 1
        pr = ball_3d.evaluate_arc_2d(cam, ak, tk)
        if pr is not None and 0.0 <= pr[0] <= ball_3d.W0 and 0.0 <= pr[1] <= ball_3d.H0:
            if prev_uv is not None:
                st = math.hypot(pr[0] - prev_uv[0], pr[1] - prev_uv[1])
                if st > max_step:
                    max_step = st
            prev_uv = pr
        else:
            prev_uv = None

    # 3. Rendered fireball visibility & mid-rally on/off dropout audit at 30 fps (QA v2.8 — catches AH128 106 dropouts!)
    fb_mod = None
    try:
        import fireball as fb_mod  # noqa: F401
    except Exception:
        fb_mod = None
    vis_fps = 30.0
    n_vis_tot = max(1, int(round((t_hi - t_lo) * vis_fps)) + 1)
    n_in_frame = 0
    n_vis = 0
    dropout_count = 0
    cur_off = 0
    max_off_frames = 0
    ever_on = False
    in_off_after_on = False
    eff_allow_blind = True if allow_blind_sim is None else bool(allow_blind_sim)
    for k in range(n_vis_tot):
        tk = t_lo + k / vis_fps
        ak = None
        for a in arcs:
            if float(a['t0']) - 1e-3 <= tk <= float(a['t1']) + 1e-3:
                ak = a
                break
        pr_v = ball_3d.evaluate_arc_2d(cam, ak, tk) if ak is not None else None
        in_frame = (
            pr_v is not None
            and -40.0 <= float(pr_v[0]) <= ball_3d.W0 + 40.0
            and -40.0 <= float(pr_v[1]) <= ball_3d.H0 + 40.0
        )
        if not in_frame and ak is not None:
            # Genuine out-of-frame high lob: do not penalize as a mid-rally dropout
            continue
        n_in_frame += 1
        if fb_mod is not None:
            kw_fb = {'play_t0': t_lo, 'play_t1': t_hi, 'cam': cam}
            if allow_blind_sim is not None:
                kw_fb['allow_blind_sim'] = bool(allow_blind_sim)
            tr_v, st_v, _ = fb_mod.fire_trail_3d(b3d_doc, tk, **kw_fb)
            is_lit = (len(tr_v) >= 2 and float(st_v) > 0.05)
        else:
            if ak is None:
                is_lit = False
            else:
                src_v = str(ak.get('source') or 'observed')
                is_bl_v = (src_v == 'sim_blind' or (ak.get('sim_confident') is False))
                is_lit = (eff_allow_blind or not is_bl_v) and not (
                    src_v.startswith('sim_') and float(ak.get('max_z_m') or 0.0) > 6.5
                )
        if is_lit:
            n_vis += 1
            if in_off_after_on:
                dropout_count += 1
                in_off_after_on = False
            ever_on = True
            cur_off = 0
        else:
            cur_off += 1
            if cur_off > max_off_frames:
                max_off_frames = cur_off
            if ever_on:
                in_off_after_on = True

    visible_pct = 100.0 * n_vis / float(max(1, n_in_frame))
    max_off_s = max_off_frames / vis_fps

    cont_pct = 100.0 * n_cov / float(n_tot)
    real_pct = 100.0 * (n_obs + n_gtn + n_g4k) / float(n_tot)
    sim_tight_pct = 100.0 * n_sim_tight / float(n_tot)
    sim_blind_pct = 100.0 * n_sim_blind / float(n_tot)
    confident_pct = 100.0 * (n_obs + n_gtn + n_g4k + n_sim_tight) / float(n_tot)
    if cont_pct < float(min_continuity_pct):
        failures.append(f'3D continuity {cont_pct:.1f}% < {float(min_continuity_pct):.1f}%')
    if visible_pct < float(min_visible_pct):
        failures.append(f'rendered fireball visible {visible_pct:.1f}% < {float(min_visible_pct):.1f}% (max_off={max_off_s:.2f}s)')
    if dropout_count > int(max_dropouts):
        failures.append(f'rendered fireball turns on/off mid-rally {dropout_count}x (> {int(max_dropouts)}; max_off={max_off_s:.2f}s)')
    elif max_off_s > float(max_off_span_s) and visible_pct < 100.0:
        failures.append(f'rendered fireball dark span {max_off_s:.2f}s > {float(max_off_span_s):.2f}s')
    if real_pct < float(min_real_pct):
        failures.append(f'3D real visual coverage {real_pct:.1f}% < {float(min_real_pct):.1f}%')
    if confident_pct < float(min_confident_pct):
        failures.append(f'3D confident coverage {confident_pct:.1f}% < {float(min_confident_pct):.1f}% (blind={sim_blind_pct:.1f}%)')
    if max_step > float(max_step_px):
        failures.append(f'3D max 60fps step {max_step:.1f}px > {float(max_step_px):.0f}px (teleport)')
    if oob > 0:
        failures.append(f'3D trajectory leaves court bounds on {oob} frame(s)')

    reprojs = sorted(float(a['reproj_px']) for a in arcs if a.get('reproj_px') is not None)
    med_r = reprojs[len(reprojs) // 2] if reprojs else None
    if med_r is not None and med_r > float(max_reproj_median_px):
        failures.append(f'3D median reprojection {med_r:.2f}px > {float(max_reproj_median_px):.1f}px')

    return {
        'ok': not failures,
        'continuity_pct': round(cont_pct, 2),
        'visible_pct': round(visible_pct, 2),
        'dropout_count': int(dropout_count),
        'max_off_s': round(max_off_s, 3),
        'obs_pct': round(100.0 * n_obs / float(n_tot), 2),
        'guided_tracknet_pct': round(100.0 * n_gtn / float(n_tot), 2),
        'guided_4k_pct': round(100.0 * n_g4k / float(n_tot), 2),
        'real_pct': round(real_pct, 2),
        'sim_pct': round(100.0 * n_sim / float(n_tot), 2),
        'sim_tight_pct': round(sim_tight_pct, 2),
        'sim_blind_pct': round(sim_blind_pct, 2),
        'confident_pct': round(confident_pct, 2),
        'max_seam_m': round(max_seam, 4),
        'max_sim_z_m': round(peak_sim_z, 3),
        'max_step_px': round(max_step, 2),
        'reproj_median_px': round(med_r, 3) if med_r is not None else None,
        'out_of_bounds_frames': oob,
        'failures': failures,
    }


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


def _score_card_s(work):
    """The seconds of the card with the score of the match in the parts of a layout, or 0.0: without it the light is judged at the moments of the same reel that has no such card."""
    d = [_read_json(f) or {} for part in SCORE_CARDS for f in glob.glob(os.path.join(work, f'[0-9][0-9]-{part}.json'))]
    return sum(float(x.get('dur') or 0.0) for x in d)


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


def _match_score_rows(pts_doc, score_doc, work_dir, match_dir):
    """Match each clip in `points.json` to its `score-sets.json` row via `stamp.match_score_row`."""
    out = {}
    if not isinstance(score_doc, dict) or not (score_doc.get('points')):
        return out
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import honest, stamp
    except Exception:
        return out
    if score_doc.get('verdict') == honest.COUNTED:      # as in reel_points.py: the rows of a count are not in the order of the teams
        return out
    str_list = []
    film_list = []
    for base in (match_dir, work_dir):
        if not str_list:
            sp = os.path.join(base, 'stretches.json')
            if os.path.isfile(sp):
                try:
                    str_list = json.load(open(sp)).get('stretches') or []
                except Exception:
                    pass
        if not film_list:
            fp = os.path.join(base, 'film.json')
            if os.path.isfile(fp):
                try:
                    film_list = json.load(open(fp)).get('clips') or []
                except Exception:
                    pass
    s_pts = score_doc.get('points') or []
    for pt in (pts_doc.get('points') or []):
        if not isinstance(pt, dict) or 'id' not in pt or pt.get('serve_t') is None:
            continue
        cid = str(pt['id'])
        cidx = int(cid[1:]) if cid[1:].isdigit() else None
        row, _, _ = stamp.match_score_row(s_pts, float(pt['serve_t']), cidx, str_list, film_list)
        if row is None and pt.get('engine_serve_t') is not None:
            row, _, _ = stamp.match_score_row(s_pts, float(pt['engine_serve_t']), cidx, str_list, film_list)
        if row is not None:
            out[cid] = row
    return out


def _serving_teams_for_clips(pts_doc, score_rows, work_dir, match_dir):
    """Resolve serving team (0|1) per clip from matched score-sets.json rows, falling back to score-engine.json."""
    out = {}
    for cid, row in (score_rows or {}).items():
        sv = ((row or {}).get('before') or {}).get('serving')
        if sv in (0, 1):
            out[cid] = int(sv)
    eng_path = os.path.join(match_dir, 'score-engine.json')
    if os.path.isfile(eng_path):
        try:
            eng_doc = json.load(open(eng_path))
            eng_rows = _match_score_rows(pts_doc, eng_doc, work_dir, match_dir)
            for cid, row in eng_rows.items():
                if cid in out:
                    continue
                sv = ((row or {}).get('before') or {}).get('serving')
                if sv in (0, 1):
                    out[cid] = int(sv)
        except Exception:
            pass
    return out


def _proven_games_for_clips(pts_doc, work_dir, match_dir, req=None, score_doc=None):
    """Return set of clip IDs whose cumulative game score was mathematically proven by `honest.tiers`.

    Returns `None` when `score-engine.json` is absent or not `ok` (preserving strict fallback in callers).
    """
    eng_path = os.path.join(match_dir, 'score-engine.json')
    if not os.path.isfile(eng_path):
        return None
    try:
        eng_doc = json.load(open(eng_path))
        if not isinstance(eng_doc, dict) or not eng_doc.get('ok'):
            return None
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import honest
        scores = []
        if isinstance(req, dict):
            scores = [str(m.get('score')).strip() for m in (req.get('matches') or []) if isinstance(m, dict) and m.get('score')]
        if not scores and isinstance(eng_doc.get('score'), str) and eng_doc['score'].strip():
            scores = [eng_doc['score'].strip()]
        if not scores and isinstance(score_doc, dict) and isinstance(score_doc.get('score'), str) and score_doc['score'].strip():
            scores = [score_doc['score'].strip()]
        if not scores:
            return None
        tier = honest.tiers(scores, None, engine=eng_doc)
        if not tier.get('sets'):
            return None
        proven_ts = set(tier.get('proven_games') or [])
        eng_rows = _match_score_rows(pts_doc, eng_doc, work_dir, match_dir)
        return {
            cid for cid, row in eng_rows.items()
            if row.get('serve_t') in proven_ts
        }
    except Exception:
        return None


def evaluate_reel(work_dir, report=None, layouts=('wide', 'tall'), require_v9=False, write_report=True):
    """Run the full automated v8f/v9 QA gate on a built local reel work directory.

    Writes `<work_dir>/qa-report.json` (when `write_report=True`) and returns a structured dict with `'ok': bool`,
    `'verdict'` (PASS, FAIL or NOT JUDGED), `'failures': [...]`, `'not_judged': [...]` (what could not be judged, with the
    reason: never a pass), and per-check breakdown. `checks['play']` sums up what the tall picture shows.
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
    st_path = os.path.join(match_dir, 'stretches.json')
    stretches = json.load(open(st_path)).get('stretches') or [] if os.path.isfile(st_path) else []
    import court_file
    court = court_file.load_court(court_path) if os.path.isfile(court_path) else {}
    team_of = {int(k): int(v) for k, v in (mt.get('team') or {}).items()}
    score_rows = _match_score_rows(pts_doc, score_doc, work_dir, match_dir)
    serving_by_clip = _serving_teams_for_clips(pts_doc, score_rows, work_dir, match_dir)
    proven_games = _proven_games_for_clips(pts_doc, work_dir, match_dir, req=req, score_doc=score_doc)

    all_failures, not_judged = [], []
    checks = {'clips': {}, 'replays': {}, 'play': None, 'exposure': None, 'ending': {}, 'integrity': None, 'titles_scorebox': None, 'v9': None}

    tall_work = os.path.join(match_dir, 'reel-tall')
    wide_path = os.path.join(work_dir, 'wide.mp4')
    tall_path = os.path.join(work_dir, 'tall.mp4')
    wide_info = _probe_stream(wide_path) if 'wide' in layouts and os.path.isfile(wide_path) else None
    tall_info = None
    if 'tall' in layouts:
        try:
            tall_info = _probe_stream(tall_path)
        except (OSError, ValueError, subprocess.CalledProcessError):
            pass
        if not tall_info or not tall_info['width'] or not tall_info['height']:
            tall_info = None
            not_judged.append('[tall] there is no tall.mp4 that can be read')
        elif tall_info['width'] >= tall_info['height']:
            all_failures.append(f"[tall] tall.mp4 is {tall_info['width']}x{tall_info['height']}: this is not a tall picture")

    # 1. Integrity check + honest titles / score-box games gate
    integ = check_reel_integrity(req, pts_doc, score_doc=score_doc, stream_info=tall_info or wide_info)
    checks['integrity'] = integ
    for f in integ['failures']:
        all_failures.append(f'[integrity] {f}')

    ts_res = check_titles_and_scorebox(
        pts_doc, score_rows_by_clip=score_rows, require_games=True, proven_game_clips=proven_games,
    )
    checks['titles_scorebox'] = ts_res
    for f in ts_res['failures']:
        all_failures.append(f)

    # 2. Per-clip tall tracking, ball coverage, pan smoothness, hitter framing, server framing, midpoint cut, & replay merit
    point_items = [p for p in (pts_doc.get('points') or []) if isinstance(p, dict) and 'id' in p]

    def clip_checks(p_idx, pt, cid):
        rep_res = check_replay_merit(pt, team_of)
        checks['replays'][cid] = rep_res
        for f in rep_res['failures']:
            all_failures.append(f'[{cid} replay] {f}')

        # Find matching follow JSON under match/reel-tall/follow/*-point<p_idx>.follow.json
        f_matches = sorted(glob.glob(os.path.join(tall_work, 'follow', f'*-point{p_idx}.follow.json')))
        if not f_matches:
            if 'tall' in layouts:
                all_failures.append(f'[{cid} tall] missing follow.json telemetry')
                checks['clips'][cid] = {'play': {'ok': False, 'reason': 'there is no follow file', 'failures': ['there is no follow file']}}
            return
        fdoc = _read_json(f_matches[0]) if 'tall' in layouts else json.load(open(f_matches[0]))
        broken = _broken_follow(fdoc) if fdoc is not None else 'the follow file is broken'
        if broken and 'tall' in layouts:
            checks['clips'][cid] = {'play': _not_judged(broken)}
            not_judged.append(f'[{cid} play] {broken}')
            return
        vx = fdoc.get('vx') or []
        fps = float(fdoc.get('fps') or (30000.0 / 1001.0))
        t0 = float(fdoc['t0'] if fdoc.get('t0') is not None else pt.get('start_t') or 0.0)
        clip = checks['clips'][cid] = {}
        if 'tall' in layouts:
            seg = _read_json(os.path.join(tall_work, os.path.basename(f_matches[0])[:-len('.follow.json')] + '.json'))
            view = fdoc['views'] if fdoc.get('views') is not None else fdoc.get('view') or DEFAULT_TALL_VIEW
            clip['play'] = _play_of_clip(match_dir, cid, pt, vx, view, t0, fdoc.get('serve_frame'), fps, segment=seg, end_t=fdoc.get('t1') or pt.get('end'),
                                         width=fdoc.get('width') or W_DESIGN)
            for f in clip['play']['failures']:
                all_failures.append(f'[{cid} play] {f}')
            if clip['play']['ok'] is None:
                not_judged.append(f"[{cid} play] {clip['play']['reason']}")
        end_t = float(fdoc.get('t1') or pt.get('end') or (t0 + len(vx) / fps))
        vw = [float(x) for x in fdoc['views']] if fdoc.get('views') else float(fdoc.get('view') or DEFAULT_TALL_VIEW)
        srv_f = fdoc.get('serve_frame')
        if srv_f is None:
            srv_f = max(0, int(round((float(pt['serve_t']) - t0) * fps)))
        dead_t = float(pt.get('dead_t') or pt.get('last_t') or (t0 + len(vx) / fps))
        dead_f = min(len(vx), max(srv_f + 1, int(round((dead_t - t0) * fps))))

        # Load ball flights for this clip (preferring native 4K 60 fps ball3d/ball4k when present)
        trf = pt.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        bf = tallfollow.prefer_ball_path(trf)
        if not bf or not os.path.isfile(bf):
            bf = os.path.join(match_dir, 'ball', f'{cid}.npz')
        fl, bt0, bfps = tallfollow.flights_of(bf)
        bx = tallfollow.ball_x(fl, len(vx), int(round((t0 - bt0) * bfps)), fps=fps, bfps=bfps, serve_frame=srv_f) if fl else np.full(len(vx), np.nan)
        bx_list = [None if np.isnan(x) else float(x) for x in bx]

        cov_res = check_ball_coverage(bx_list, srv_f, dead_f, fps=fps)
        # the ball near the middle: a number to compare reels with, no pass or fail (the window follows the play: `play`)
        cnt_res = _number_only(check_ball_containment(vx, bx_list, srv_f, dead_f, fps=fps, view=vw))
        smooth_res = check_pan_smoothness(vx, bx_list, srv_f, dead_f, fps=fps, view=vw, max_center_offset_px=None)

        # Server framing, hitter framing (non-circular), midpoint cut, empty-crop, & body-overlap checks
        srv_res = {'ok': True, 'failures': []}
        body_res = {'ok': True, 'bad_flights': [], 'failures': []}
        empty_res = {'ok': True, 'empty_rate': 0.0, 'max_empty_s': 0.0, 'failures': []}
        hitter_res = {'ok': True, 'hits_checked': 0, 'hits_framed': 0, 'framed_rate': 1.0, 'failures': []}
        tail_peaks = []
        hits_s = [float(h) for h in (pt.get('hits') or []) if isinstance(h, (int, float))]
        hits_f = [int(round((h - t0) * fps)) for h in hits_s]
        first_bx = _first_launch_ball_x(bx_list, srv_f, fps=fps)
        srv_team = serving_by_clip.get(cid)
        if os.path.isfile(trf):
            tr = json.load(open(trf))
            off = int(round((t0 - float(tr['t0'])) * fps))
            far_set = set(int(k) for k in (tr.get('far') or []))
            for idx_u, urec in enumerate(tr.get('unlabelled') or []):
                if urec.get('zone') == 'far':
                    far_set.add(int(urec.get('id', -1 - idx_u)))
            frames_tr = tallfollow.track_frames_with_unlabelled(tr, off, len(vx), track_at_fn=track_at)
            body_res = check_false_ball_body_overlap(fl, frames_tr, t0, bt0, fps=fps, bfps=bfps)
            empty_res = check_empty_crop(vx, bx_list, frames_tr, srv_f, dead_f, far_set=far_set, fps=fps, view=vw)
            wrist_hits = _wrist_speeds_at_hits(tr, hits_f, t0, fps=fps)
            hitter_res = check_hitter_in_frame(
                vx, hits_f, frames_tr, wrist_by_hit=wrist_hits, ball_x=bx_list,
                serve_idx=srv_f, dead_idx=dead_f, fps=fps, view=vw,
            )
            tail_peaks = _tail_wrist_peaks(tr, end_t, tail_s=1.2)
            players_at_srv, _ = _serve_players_from_track(tr, frames_tr, srv_f, float(pt['serve_t']), far_set, fps=fps)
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
            srv_res = check_server_framing(
                vx, srv_f, players_at_srv, ball_launch_xy=ball_launch_xy,
                server_id=pt.get('server_id'), serving_team=srv_team, team_of=team_of,
                track_frames=frames_tr, view=vw, fps=fps, first_ball_x=first_bx,
            )
        c_idx_s = int(cid[1:]) if cid[1:].isdigit() else None
        st_end = float(stretches[c_idx_s][1]) if (c_idx_s is not None and 0 <= c_idx_s < len(stretches)) else None
        midcut_res = check_midpoint_cut(hits_s, fl, bt0, bfps, end_t, dead_t=dead_t, tail_wrist_peaks=tail_peaks, stretch_end=st_end)

        clip.update({
            'coverage': cov_res,
            'containment': cnt_res,
            'smoothness': smooth_res,
            'hitter': hitter_res,
            'body_overlap': body_res,
            'empty_crop': empty_res,
            'server': srv_res,
            'midpoint_cut': midcut_res,
        })
        for tag, sub in (
            ('coverage', cov_res), ('smoothness', smooth_res),
            ('hitter', hitter_res), ('body_ball', body_res), ('empty_crop', empty_res),
            ('serve', srv_res), ('midpoint_cut', midcut_res),
        ):
            for f in sub['failures']:
                all_failures.append(f'[{cid} {tag}] {f}')

    for p_idx, pt in enumerate(point_items):
        cid = str(pt['id'])
        try:
            clip_checks(p_idx, pt, cid)
        except Exception as e:      # a file or a value that is missing or broken: say so, and go on with the next clip
            if 'tall' not in layouts:
                raise
            stopped = f'the checks of this clip stopped: {type(e).__name__}: {e}'
            if not checks['clips'].setdefault(cid, {}).get('play'):
                checks['clips'][cid]['play'] = _not_judged(stopped)
                not_judged.append(f'[{cid} play] {stopped}')
            else:
                not_judged.append(f'[{cid} other] {stopped}')
    if 'tall' in layouts and not point_items:
        not_judged.append('[tall] there are no points to judge')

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
        dur_v = max(1.0, dur_v - _score_card_s(os.path.join(match_dir, 'reel' if probe_vid == wide_path else 'reel-tall')))      # its dark still picture is no light of the court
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
        if not os.path.isfile(l_vid) or (layout == 'tall' and not tall_info):
            continue
        segs_meta = []
        at_s = 0.0
        card_cut_ts = []
        stats_cut_s = None
        for sf in sorted(glob.glob(os.path.join(l_work, '[0-9][0-9]-*.json'))):
            if sf.endswith('.follow.json'):
                continue
            d = _read_json(sf) if layout == 'tall' else json.load(open(sf))
            if d is None:
                not_judged.append(f'[tall] the file {os.path.basename(sf)} is broken')
                d = {}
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
        try:
            tail_db = _tail_audio_dbfs(l_vid, tail_s=0.30)
        except subprocess.CalledProcessError:
            if layout != 'tall':
                raise
            tail_db = None
            not_judged.append('[tall ending] tall.mp4 has no sound that can be read')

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
            want_last_score=bool(pts_doc.get('last_score')),
            want_final_score=bool(pts_doc.get('final_score')),
        )
        checks['ending'][layout] = end_res
        for f in end_res['failures']:
            all_failures.append(f'[{layout} ending] {f}')

    b3_summary_path = os.path.join(match_dir, 'ball3d', 'summary.json')
    b3_summary = None
    if os.path.isfile(b3_summary_path):
        try:
            b3_summary = json.load(open(b3_summary_path))
            checks['ball3d'] = b3_summary
        except Exception:
            checks['ball3d'] = None

    played_v9 = _played_v9_cov_lifts(pts_doc, match_dir)
    v9_res = check_v9_deliverables(
        b3_summary, points_doc=pts_doc, require_v9=bool(require_v9), played_cov_lifts=played_v9 or None,
    )
    checks['v9'] = v9_res
    for f in v9_res['failures']:
        all_failures.append(f)

    # QA v2.3: Continuous 3D fireball trajectory check (active on sim_version>=2 ball3d or when FIRE_BALL=1)
    fire_3d_rep = {}
    fire_on = os.environ.get('FIRE_BALL') == '1'
    if require_v9 or fire_on:
        for p in ((pts_doc or {}).get('points') or []):
            if not isinstance(p, dict) or 'id' not in p or p.get('serve_t') is None:
                continue
            cid = str(p['id'])
            b3_p = os.path.join(match_dir, 'ball3d', f'{cid}.json')
            if not os.path.isfile(b3_p):
                if fire_on:
                    all_failures.append(f'[{cid} 3d-fireball] missing ball3d/{cid}.json (run ball_3d SIM_VERSION=2 first)')
                continue
            try:
                b3_d = json.load(open(b3_p))
            except Exception:
                continue
            if int(b3_d.get('sim_version') or 0) >= 2 or fire_on:
                p_t0 = float(p['serve_t'])
                p_t1_raw = p.get('dead_t') if p.get('dead_t') is not None else p.get('last_t')
                p_t1 = float(p_t1_raw) if (p_t1_raw is not None and float(p_t1_raw) > p_t0 + 0.5) else None
                f3_res = check_fireball_3d_track(b3_d, play_t0=p_t0, play_t1=p_t1)
                fire_3d_rep[cid] = f3_res
                for f in f3_res['failures']:
                    all_failures.append(f'[{cid} 3d-fireball] {f}')
    if fire_3d_rep:
        checks['fireball_3d'] = fire_3d_rep
        mean_real_3d = sum(float(r['real_pct']) for r in fire_3d_rep.values()) / float(len(fire_3d_rep))
        mean_conf_3d = sum(float(r['confident_pct']) for r in fire_3d_rep.values()) / float(len(fire_3d_rep))
        checks['fireball_3d_mean'] = {'real_pct': round(mean_real_3d, 2), 'confident_pct': round(mean_conf_3d, 2)}
        if mean_real_3d < 36.0:
            all_failures.append(f'[3d-fireball] match mean real visual coverage {mean_real_3d:.1f}% < 36.0% across {len(fire_3d_rep)} clips')
        if mean_conf_3d < 40.0:
            all_failures.append(f'[3d-fireball] match mean confident coverage {mean_conf_3d:.1f}% < 40.0% across {len(fire_3d_rep)} clips')

    if 'tall' in layouts:      # last, so that a broken file that the ending found counts too
        all_failures += _few_by_hitter(checks['clips'])
        checks['play'] = _play_summary(checks['clips'], all_failures, not_judged)
    result = _result(all_failures, not_judged, checks)
    if write_report:
        out_json = os.path.join(work_dir, 'qa-report.json')
        with open(out_json + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(result, fh, indent=2)
            fh.write('\n')
        os.replace(out_json + '.tmp', out_json)
    return result


def _first_launch_ball_x(bx_list, srv_f, fps=30.0):
    """Return first observed ball x within [srv_f, srv_f + 0.80s], or None."""
    if not bx_list:
        return None
    hi = min(len(bx_list), max(0, int(srv_f)) + max(2, int(round(0.80 * max(float(fps), 1.0)))))
    for k in range(max(0, int(srv_f)), hi):
        if _is_num(bx_list[k]):
            return float(bx_list[k])
    return None


def _wrist_speeds_at_hits(tr, hits_frames, t0, fps=30000.0 / 1001.0):
    """Compute per-player pose wrist speed around each clip-relative hit frame (named + unlabelled tracklets)."""
    import numpy as np
    out = {}
    records = []
    for pid_s, pl_rec in ((tr or {}).get('players') or {}).items():
        if str(pid_s).lstrip('-').isdigit() and isinstance(pl_rec, dict) and pl_rec.get('kp') and pl_rec.get('f'):
            records.append((int(pid_s), pl_rec))
    for idx_u, pl_rec in enumerate((tr or {}).get('unlabelled') or []):
        if isinstance(pl_rec, dict) and pl_rec.get('kp') and pl_rec.get('f'):
            records.append((int(pl_rec.get('id', -1 - idx_u)), pl_rec))
    tr_fps = float((tr or {}).get('fps') or fps)
    tr_t0 = float((tr or {}).get('t0') or 0.0)
    fps_f = max(1.0, float(fps))
    for hf in set(int(h) for h in (hits_frames or [])):
        t_abs = float(t0) + hf / fps_f
        fr_q = (t_abs - tr_t0) * tr_fps
        per_p = {}
        for pid_i, pl_rec in records:
            fs_p = np.array(pl_rec['f'], float)
            mk = np.abs(fs_p - fr_q) <= 8.0
            if int(mk.sum()) < 3:
                continue
            kp_p = np.array(pl_rec['kp'], float)[mk]
            bx_p = np.array(pl_rec['box'], float)[mk]
            ff_p = fs_p[mk]
            hgt_p = float(np.median(bx_p[:, 3] - bx_p[:, 1]))
            ws_p = 0.0
            for w_idx in (9, 10):
                ok_w = kp_p[:, w_idx, 2] > 0.3
                if int(ok_w.sum()) >= 3:
                    dw = np.linalg.norm(np.diff(kp_p[ok_w][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff_p[ok_w]), 1.0)
                    sust = float(np.max(np.minimum(dw[:-1], dw[1:]))) if len(dw) >= 2 else float(dw[0])
                    ws_p = max(ws_p, sust / max(hgt_p, 1.0))
            per_p[pid_i] = round(ws_p, 3)
        if per_p:
            out[hf] = per_p
    return out


def _tail_wrist_peaks(tr, end_t, tail_s=1.2):
    """Return strong pose wrist swing peaks `[(t_abs, pid, ws), ...]` in `[end_t - tail_s, end_t]` to catch mid-point cuts."""
    import numpy as np
    peaks = []
    players = (tr or {}).get('players') or {}
    tr_fps = float((tr or {}).get('fps') or 30.0)
    tr_t0 = float((tr or {}).get('t0') or 0.0)
    f_lo = (float(end_t) - float(tail_s) - tr_t0) * tr_fps
    f_hi = (float(end_t) + 0.05 - tr_t0) * tr_fps
    for pid_s, pl_rec in players.items():
        if not pid_s.isdigit() or not pl_rec or not pl_rec.get('kp') or not pl_rec.get('f'):
            continue
        fs_p = np.array(pl_rec['f'], float)
        mk = (fs_p >= f_lo) & (fs_p <= f_hi)
        if int(mk.sum()) < 3:
            continue
        kp_p = np.array(pl_rec['kp'], float)[mk]
        bx_p = np.array(pl_rec['box'], float)[mk]
        ff_p = fs_p[mk]
        hgt_p = float(np.median(bx_p[:, 3] - bx_p[:, 1]))
        best_ws = 0.0
        best_t = None
        for w_idx in (9, 10):
            ok_w = kp_p[:, w_idx, 2] > 0.3
            if int(ok_w.sum()) >= 3:
                ff_ok = ff_p[ok_w]
                dw = np.linalg.norm(np.diff(kp_p[ok_w][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff_ok), 1.0)
                idx_m = int(np.argmax(dw))
                ws_m = float(dw[idx_m] / max(hgt_p, 1.0))
                if ws_m > best_ws:
                    best_ws = ws_m
                    best_t = tr_t0 + float(ff_ok[idx_m + 1]) / tr_fps
        if best_t is not None and best_ws >= 0.10:
            peaks.append((best_t, int(pid_s), best_ws))
    return peaks


def _serve_players_from_track(tr, frames_tr, srv_f, srv_t_abs, far_set, fps=30000.0 / 1001.0):
    """Extract near+far player serve descriptors (named + unlabelled tracklets, including median box & real wrist_spd)."""
    import numpy as np
    nf = len(frames_tr)
    by_pid = {}
    by_pid_box = {}
    for q_i in range(max(0, srv_f - 8), min(nf, srv_f + 9)):
        for pk, pb in (frames_tr[q_i] or {}).items():
            pid_i = int(pk)
            by_pid.setdefault(pid_i, []).append((0.5 * (float(pb[0]) + float(pb[2])), float(pb[3])))
            by_pid_box.setdefault(pid_i, []).append([float(pb[0]), float(pb[1]), float(pb[2]), float(pb[3])])
    srv_players_xy = []
    srv_players = []
    tr_fps = float(tr.get('fps') or fps)
    tr_t0 = float(tr.get('t0') or 0.0)
    fr_srv = (float(srv_t_abs) - tr_t0) * tr_fps
    unlab_by_id = {int(u.get('id', -1 - iu)): u for iu, u in enumerate((tr or {}).get('unlabelled') or [])}
    for pid, xy_list in by_pid.items():
        if not xy_list:
            continue
        mx = _median([q[0] for q in xy_list])
        my = _median([q[1] for q in xy_list])
        boxes_p = by_pid_box.get(pid) or []
        med_box = [
            round(_median([b[0] for b in boxes_p]), 1),
            round(_median([b[1] for b in boxes_p]), 1),
            round(_median([b[2] for b in boxes_p]), 1),
            round(_median([b[3] for b in boxes_p]), 1),
        ] if boxes_p else None
        ws_p = 0.0
        pl_rec = (tr.get('players') or {}).get(str(pid)) or unlab_by_id.get(pid)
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
        rec_p = {'id': pid, 'x': mx, 'y': my, 'far': pid in far_set, 'wrist_spd': round(ws_p, 3)}
        if med_box is not None:
            rec_p['box'] = med_box
        srv_players_xy.append(rec_p)
        if pid not in far_set:
            srv_players.append(mx)
    return srv_players_xy, srv_players


def preflight_reel(work_dir, view=DEFAULT_TALL_VIEW, require_v9=False, layouts=('wide', 'tall')):
    """Run 2-second dry-run QA v2 (pan simulation + coverage, containment, smoothness/dizzy/overshoot,
    hitter-in-frame, non-circular server box framing, midpoint cut, titles/scorebox, body overlap, empty crop,
    replay merit, and v9 deliverables) BEFORE any 30-minute FFmpeg render. The play check (`check_play_framing`) runs when
    `layouts` has 'tall'. The window is the one of the older planner, as `local_finish.py` draws it."""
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
    req_path = os.path.join(match_dir, 'request.json')
    if not os.path.isfile(req_path):
        req_path = os.path.join(work_dir, 'request.json')
    req = json.load(open(req_path)) if os.path.isfile(req_path) else {}
    pts_doc = copy.deepcopy(json.load(open(pts_path))) if os.path.isfile(pts_path) else {}
    mt = json.load(open(match_json)) if os.path.isfile(match_json) else {}
    score_path = os.path.join(match_dir, 'score-sets.json')
    score_doc = json.load(open(score_path)) if os.path.isfile(score_path) else None
    st_path = os.path.join(match_dir, 'stretches.json')
    stretches = json.load(open(st_path)).get('stretches') or [] if os.path.isfile(st_path) else []
    team_of = {int(k): int(v) for k, v in (mt.get('team') or {}).items()}
    score_rows = _match_score_rows(pts_doc, score_doc, work_dir, match_dir)
    serving_by_clip = _serving_teams_for_clips(pts_doc, score_rows, work_dir, match_dir)
    proven_games = _proven_games_for_clips(pts_doc, work_dir, match_dir, req=req, score_doc=score_doc)
    trimmed_tails = score_bridge.trim_dead_tail_from_ball_and_tracks(pts_doc, match_dir, team_of=team_of)
    extended_tails = score_bridge.extend_active_tail_from_ball(pts_doc, match_dir, stretches=stretches)
    title_fixes = score_bridge.normalize_reel_titles(pts_doc)
    replays_rep = score_bridge.select_v8f_replays(pts_doc, match_dir, team_of) if team_of else {'kept': [], 'dropped': 0}

    all_failures, not_judged = [], []
    checks = {
        'play': None, 'titles_scorebox': None, 'clips': {}, 'replays': {}, 'v9': None,
        'trimmed_tails': trimmed_tails, 'extended_tails': extended_tails,
        'title_fixes': title_fixes, 'select_v8f_replays': replays_rep,
    }
    ts_res = check_titles_and_scorebox(
        pts_doc, score_rows_by_clip=score_rows, require_games=True, proven_game_clips=proven_games,
    )
    checks['titles_scorebox'] = ts_res
    for f in ts_res['failures']:
        all_failures.append(f)

    fps = 30000.0 / 1001.0
    vw = float(view)
    point_items = [p for p in (pts_doc.get('points') or []) if isinstance(p, dict) and 'id' in p]

    def clip_checks(pt, cid):
        rep_res = check_replay_merit(pt, team_of)
        checks['replays'][cid] = rep_res
        for f in rep_res['failures']:
            all_failures.append(f'[{cid} replay] {f}')

        raw_t0 = float(pt['start_t']) if pt.get('start_t') else (float(pt['serve_t']) - 1.2 if pt.get('serve_t') is not None else 0.0)
        t0 = round(raw_t0, 2)
        dead_t = float(pt.get('dead_t') or pt.get('last_t') or (t0 + 10.0))
        end_t = max(float(pt.get('end') or 0.0), dead_t + 1.5)
        if pt.get('next_serve_t'):
            end_t = min(end_t, float(pt['next_serve_t']) - 1.0)
        end_t = round(end_t, 2)
        nf = max(10, int(round((end_t - t0) * fps)))
        srv_t = float(pt.get('serve_t') or t0)
        srv_f = max(0, min(nf - 1, int(round((srv_t - t0) * fps))))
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
        wrist_hits = {}
        tail_peaks = []
        hits_s = [float(h) for h in (pt.get('hits') or []) if isinstance(h, (int, float))]
        hits_f = [int(round((h - t0) * fps)) for h in hits_s]
        first_bx = _first_launch_ball_x(bx_list, srv_f, fps=fps)
        srv_team = serving_by_clip.get(cid)
        if os.path.isfile(trf):
            tr = json.load(open(trf))
            off = int(round((t0 - float(tr['t0'])) * fps))
            far_set = set(int(k) for k in (tr.get('far') or []))
            for idx_u, urec in enumerate(tr.get('unlabelled') or []):
                if urec.get('zone') == 'far':
                    far_set.add(int(urec.get('id', -1 - idx_u)))
            frames_tr = tallfollow.track_frames_with_unlabelled(tr, off, nf, track_at_fn=track_at)
            srv_players_xy, srv_players = _serve_players_from_track(tr, frames_tr, srv_f, srv_t, far_set, fps=fps)
            wrist_hits = _wrist_speeds_at_hits(tr, hits_f, t0, fps=fps)
            tail_peaks = _tail_wrist_peaks(tr, end_t, tail_s=1.2)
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
            hits_frames=hits_f or None, track_frames=frames_tr,
            wrist_by_hit=wrist_hits, serving_team=srv_team,
            team_of=team_of, dead_frame=dead_f,
        )
        vx = [float(x) for x in vx_arr]
        cov_res = check_ball_coverage(bx_list, srv_f, dead_f, fps=fps)
        # the ball near the middle: a number to compare reels with, no pass or fail (the window follows the play: `play`)
        cnt_res = _number_only(check_ball_containment(vx, bx_list, srv_f, dead_f, fps=fps, view=vw))
        smooth_res = check_pan_smoothness(vx, bx_list, srv_f, dead_f, fps=fps, view=vw, max_center_offset_px=None)
        hitter_res = check_hitter_in_frame(
            vx, hits_f, frames_tr, wrist_by_hit=wrist_hits, ball_x=bx_list,
            serve_idx=srv_f, dead_idx=dead_f, fps=fps, view=vw,
        )
        body_res = check_false_ball_body_overlap(fl, frames_tr, t0, bt0, fps=fps, bfps=bfps)
        empty_res = check_empty_crop(vx, bx_list, frames_tr, srv_f, dead_f, far_set=far_set, fps=fps, view=vw)
        srv_res = check_server_framing(
            vx, srv_f, srv_players_xy, ball_launch_xy=ball_launch_xy,
            server_id=pt.get('server_id'), serving_team=srv_team, team_of=team_of,
            track_frames=frames_tr, view=vw, fps=fps, first_ball_x=first_bx,
        ) if srv_players_xy else {'ok': True, 'failures': []}
        c_idx_s = int(cid[1:]) if cid[1:].isdigit() else None
        st_end = float(stretches[c_idx_s][1]) if (c_idx_s is not None and 0 <= c_idx_s < len(stretches)) else None
        midcut_res = check_midpoint_cut(hits_s, fl, bt0, bfps, end_t, dead_t=dead_t, tail_wrist_peaks=tail_peaks, stretch_end=st_end)

        play_res = _play_of_clip(match_dir, cid, pt, vx, vw, t0, srv_f, fps, dead_frame=dead_f) if 'tall' in layouts else None
        if play_res and play_res['ok'] is None:
            not_judged.append(f"[{cid} play] {play_res['reason']}")
        checks['clips'][cid] = {
            'play': play_res,
            'coverage': cov_res,
            'containment': cnt_res,
            'smoothness': smooth_res,
            'hitter': hitter_res,
            'body_overlap': body_res,
            'empty_crop': empty_res,
            'server': srv_res,
            'midpoint_cut': midcut_res,
            'b_clean_dropped': b_clean_dropped,
            'vx0': round(vx[0], 1) if vx else None,
            'vx_range': [round(min(vx), 1), round(max(vx), 1)],
        }
        for tag, sub in (
            ('play', play_res or {'failures': []}), ('coverage', cov_res), ('smoothness', smooth_res),
            ('hitter', hitter_res), ('body_ball', body_res), ('empty_crop', empty_res),
            ('serve', srv_res), ('midpoint_cut', midcut_res),
        ):
            for f in sub['failures']:
                all_failures.append(f'[{cid} {tag}] {f}')

    for pt in point_items:
        cid = str(pt['id'])
        try:
            clip_checks(pt, cid)
        except Exception as e:      # a file or a value that is missing or broken: say so, and go on with the next clip
            if 'tall' not in layouts:
                raise
            stopped = f'the checks of this clip stopped: {type(e).__name__}: {e}'
            if not checks['clips'].setdefault(cid, {}).get('play'):
                checks['clips'][cid]['play'] = _not_judged(stopped)
                not_judged.append(f'[{cid} play] {stopped}')
            else:
                not_judged.append(f'[{cid} other] {stopped}')
    if 'tall' in layouts:
        if not point_items:
            not_judged.append('[tall] there are no points to judge')
        all_failures += _few_by_hitter(checks['clips'])
        checks['play'] = _play_summary(checks['clips'], all_failures, not_judged)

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

    b3_summary_path = os.path.join(match_dir, 'ball3d', 'summary.json')
    b3_summary = json.load(open(b3_summary_path)) if os.path.isfile(b3_summary_path) else None
    played_v9 = _played_v9_cov_lifts(pts_doc, match_dir)
    v9_res = check_v9_deliverables(
        b3_summary, points_doc=pts_doc, require_v9=bool(require_v9), played_cov_lifts=played_v9 or None,
    )
    checks['v9'] = v9_res
    for f in v9_res['failures']:
        all_failures.append(f)

    fire_3d_rep = {}
    fire_on = os.environ.get('FIRE_BALL') == '1'
    if require_v9 or fire_on:
        for p in ((pts_doc or {}).get('points') or []):
            if not isinstance(p, dict) or 'id' not in p or p.get('serve_t') is None:
                continue
            cid = str(p['id'])
            b3_p = os.path.join(match_dir, 'ball3d', f'{cid}.json')
            if not os.path.isfile(b3_p):
                if fire_on:
                    all_failures.append(f'[{cid} 3d-fireball] missing ball3d/{cid}.json (run ball_3d SIM_VERSION=2 first)')
                continue
            try:
                b3_d = json.load(open(b3_p))
            except Exception:
                continue
            if int(b3_d.get('sim_version') or 0) >= 2 or fire_on:
                p_t0 = float(p['serve_t'])
                p_t1_raw = p.get('dead_t') if p.get('dead_t') is not None else p.get('last_t')
                p_t1 = float(p_t1_raw) if (p_t1_raw is not None and float(p_t1_raw) > p_t0 + 0.5) else None
                f3_res = check_fireball_3d_track(b3_d, play_t0=p_t0, play_t1=p_t1)
                fire_3d_rep[cid] = f3_res
                for f in f3_res['failures']:
                    all_failures.append(f'[{cid} 3d-fireball] {f}')
    if fire_3d_rep:
        checks['fireball_3d'] = fire_3d_rep
        mean_real_3d = sum(float(r['real_pct']) for r in fire_3d_rep.values()) / float(len(fire_3d_rep))
        mean_conf_3d = sum(float(r['confident_pct']) for r in fire_3d_rep.values()) / float(len(fire_3d_rep))
        checks['fireball_3d_mean'] = {'real_pct': round(mean_real_3d, 2), 'confident_pct': round(mean_conf_3d, 2)}
        if mean_real_3d < 36.0:
            all_failures.append(f'[3d-fireball] match mean real visual coverage {mean_real_3d:.1f}% < 36.0% across {len(fire_3d_rep)} clips')
        if mean_conf_3d < 40.0:
            all_failures.append(f'[3d-fireball] match mean confident coverage {mean_conf_3d:.1f}% < 40.0% across {len(fire_3d_rep)} clips')

    return _result(all_failures, not_judged, checks)


def _print_reasons(res):
    for f in res['failures']:
        print('  FAIL:', f)
    for f in res['not_judged']:
        print('  NOT JUDGED:', f)
    if res['checks'].get('play'):
        print('TALL_PLAY', play_line(res['checks']['play']))


def main(argv=None):
    ap = argparse.ArgumentParser(description='Run automated v8f/v9 quality-assurance gate on a built local reel.')
    ap.add_argument('--work', required=True, help='Work directory containing wide.mp4, tall.mp4, and match/')
    ap.add_argument('--layouts', default='wide,tall', help='Comma-separated layouts to inspect (default: wide,tall)')
    ap.add_argument('--preflight', action='store_true', help='2-second dry-run QA v2 before rendering')
    ap.add_argument('--v9', action='store_true', help='Enforce v9 3D physics & visible 3D improvement deliverables')
    ap.add_argument('--no-write', action='store_true', help='Do not overwrite <work>/qa-report.json')
    ap.add_argument('--strict', action='store_true', help='Exit 1 if any QA check fails or cannot be judged')
    args = ap.parse_args(argv)
    layouts = [x.strip().lower() for x in args.layouts.split(',') if x.strip().lower() in ('wide', 'tall')]
    if args.preflight:
        res = preflight_reel(args.work, require_v9=bool(args.v9), layouts=layouts or ('wide', 'tall'))
        print('PREFLIGHT_VERDICT', verdict_line(res))
        _print_reasons(res)
        print('PREFLIGHT_JSON', json.dumps({
            'mean_coverage': res['checks'].get('mean_coverage'),
            'titles_scorebox': res['checks'].get('titles_scorebox'),
            'v9': res['checks'].get('v9'),
            'fireball_3d': res['checks'].get('fireball_3d'),
            'trimmed_tails': res['checks'].get('trimmed_tails'),
            'extended_tails': res['checks'].get('extended_tails'),
            'title_fixes': res['checks'].get('title_fixes'),
            'replays': res['checks'].get('select_v8f_replays'),
            'clips': {
                cid: {
                    'cov': c['coverage']['coverage'],
                    'gap': c['coverage']['max_gap_s'],
                    'in_view': c['containment']['in_view'],
                    'margin80': c['containment']['in_margin'],
                    'c60': c['containment']['center_60'],
                    'out_streak': c['containment']['max_out_streak'],
                    'opp': c['containment']['opposite_dir'],
                    'mean_pxf': c['smoothness']['mean_pxf'],
                    'max_pxf': c['smoothness']['max_pxf'],
                    'rev_s': c['smoothness']['rev_per_s'],
                    'rev_3s': c['smoothness']['max_rev_3s'],
                    'overshoots': len(c['smoothness']['overshoots']),
                    'hitter_rate': c['hitter']['framed_rate'],
                    'hitter_framed': c['hitter'].get('hits_framed'),
                    'hitter_checked': c['hitter'].get('hits_checked'),
                    'hitter_missed': [m.get('frame') for m in (c['hitter'].get('missed') or [])],
                    'blind_wrong': len(c['hitter'].get('blind_wrong_side') or []),
                    'srv': {
                        'ok': c['server'].get('ok'),
                        'vx0': c.get('vx0'),
                        'id': c['server'].get('server_id'),
                        'how': c['server'].get('how'),
                        'team': c['server'].get('serving_team'),
                        'margin': c['server'].get('min_margin_px'),
                        'body': c['server'].get('min_body_frac'),
                        'players': c['server'].get('players_at_serve'),
                    },
                    'midpoint_ok': c['midpoint_cut']['ok'],
                    'empty': c['empty_crop'].get('empty_rate'),
                    'b_clean_dropped': c.get('b_clean_dropped'),
                }
                for cid, c in (res['checks'].get('clips') or {}).items() if 'coverage' in c
            },
        }))
    else:
        res = evaluate_reel(
            args.work, layouts=layouts or ('wide', 'tall'),
            require_v9=bool(args.v9), write_report=not bool(args.no_write),
        )
        print('QA_VERDICT', verdict_line(res))
        _print_reasons(res)
    if args.strict and not res['ok']:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
