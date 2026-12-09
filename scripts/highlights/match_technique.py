"""Step 9 Stage B: Match-film near-side stroke technique bridge (`feat2.npz` COCO-17 -> `technique.py`).

Extracts a player's cleanest near-side full-body strokes from a filmed match's COCO-17 pose tracks
(strictly skipping far-side, tiny, or glass-occluded silhouettes), converts them into MediaPipe-33
format via `technique.coco17_to_mp33`, segments distinct strokes, samples evenly across early and
late match segments (preserving fatigue drop), and runs `technique.analyze_session` + HTML report.

Pure Python, standard library only.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import technique as tech
import technique_overlay as tov

# COCO-17 keypoint indices used for near-side quality gating.
_COCO_L_SH, _COCO_R_SH = 5, 6
_COCO_L_ELB, _COCO_R_ELB = 7, 8
_COCO_L_WR, _COCO_R_WR = 9, 10
_COCO_L_HIP, _COCO_R_HIP = 11, 12

MIN_CLEAN_REPS = 2


def is_near_side_frame(
    kp17,
    frame_h=2160,
    net_y_frac=0.48,
    min_torso_px=95.0,
    min_vis=0.45,
    handedness='right',
):
    """Return True when a COCO-17 pose frame is a clean, unoccluded near-side player pose. Pure."""
    if not kp17 or len(kp17) < 17:
        return False

    def _pt(idx):
        p = kp17[idx]
        x, y = float(p[0]), float(p[1])
        v = float(p[2]) if len(p) > 2 else 1.0
        return x, y, v

    l_sh, r_sh = _pt(_COCO_L_SH), _pt(_COCO_R_SH)
    l_hip, r_hip = _pt(_COCO_L_HIP), _pt(_COCO_R_HIP)
    dom_elb = _pt(_COCO_R_ELB if handedness == 'right' else _COCO_L_ELB)
    dom_wr = _pt(_COCO_R_WR if handedness == 'right' else _COCO_L_WR)

    if min(l_sh[2], r_sh[2], l_hip[2], r_hip[2], dom_elb[2], dom_wr[2]) < float(min_vis):
        return False

    sh_y = 0.5 * (l_sh[1] + r_sh[1])
    hip_y = 0.5 * (l_hip[1] + r_hip[1])
    if hip_y < float(frame_h) * float(net_y_frac):
        return False

    torso_px = math.hypot(
        0.5 * (l_sh[0] + r_sh[0]) - 0.5 * (l_hip[0] + r_hip[0]),
        sh_y - hip_y,
    )
    if torso_px < float(min_torso_px):
        return False

    return True


def extract_near_side_segments(
    track_frames,
    fps=20.0,
    frame_h=2160,
    net_y_frac=0.48,
    min_torso_px=95.0,
    min_vis=0.45,
    handedness='right',
    min_seg_s=1.0,
    max_gap_s=0.25,
):
    """Extract contiguous clean near-side COCO-17 segments and convert them to MediaPipe-33 sequences.

    `track_frames`: list of dicts `{'t': float, 'kp17': [...], 'side': 'near' | 'far' | None}` (sorted by `t`).
    Returns list of dicts `{'start_t', 'end_t', 'frames_mp33', 'times'}`. Pure.
    """
    ordered = sorted(track_frames or [], key=lambda r: float(r.get('t', 0.0)))
    segments = []
    cur_frames = []
    cur_times = []
    last_t = None

    def _flush():
        nonlocal cur_frames, cur_times
        if len(cur_frames) >= max(4, int(round(float(min_seg_s) * float(fps)))):
            segments.append({
                'start_t': round(cur_times[0], 3),
                'end_t': round(cur_times[-1], 3),
                'frames_mp33': cur_frames,
                'times': cur_times,
            })
        cur_frames = []
        cur_times = []

    for row in ordered:
        t = float(row.get('t', 0.0))
        side = row.get('side')
        if side is not None and side != 'near':
            _flush()
            last_t = None
            continue
        kp17 = row.get('kp17')
        if not is_near_side_frame(
            kp17,
            frame_h=frame_h,
            net_y_frac=net_y_frac,
            min_torso_px=min_torso_px,
            min_vis=min_vis,
            handedness=handedness,
        ):
            if last_t is not None and (t - last_t) > float(max_gap_s):
                _flush()
                last_t = None
            continue

        if last_t is not None and (t - last_t) > float(max_gap_s):
            _flush()

        cur_frames.append(tech.coco17_to_mp33(kp17))
        cur_times.append(t)
        last_t = t

    _flush()
    return segments


def _select_evenly_spaced(items, max_n):
    """Select up to `max_n` items spanning earliest to latest so fatigue drop stays representative. Pure."""
    n = len(items)
    k = max(1, int(max_n))
    if n <= k:
        return list(items)
    if k == 1:
        return [items[0]]
    idxs = [int(round(i * (n - 1) / (k - 1))) for i in range(k)]
    # Deduplicate while preserving chronological order.
    seen = set()
    out = []
    for idx in idxs:
        if idx not in seen:
            seen.add(idx)
            out.append(items[idx])
    return out


def analyze_match_player_technique(
    track_frames,
    player_name='Player',
    fps=20.0,
    handedness='right',
    height_cm=175.0,
    frame_h=2160,
    max_reps=6,
    min_peak_ms=3.5,
):
    """Build a Match-Film Technique Report for one player from their near-side match pose tracks.

    Honest refusal: if fewer than `MIN_CLEAN_REPS` (2) clean near-side strokes are found, returns
    `{'ok': False, 'reason': 'insufficient_near_side_strokes', ...}` rather than guessing. Pure.
    """
    segs = extract_near_side_segments(
        track_frames,
        fps=fps,
        frame_h=frame_h,
        handedness=handedness,
    )
    all_reps = []
    for seg in segs:
        filled, _ = tech.estimate_cropped_feet(seg['frames_mp33'], frame_h=frame_h)
        ppc, _ = tech.calibrate_px_per_cm(filled, height_cm=height_cm)
        wins = tov.split_video_into_reps(
            filled,
            fps=fps,
            handedness=handedness,
            px_per_cm=ppc,
            min_peak_ms=min_peak_ms,
            min_sep_s=0.9,
        )
        for s, p, e in wins:
            if e - s < 4:
                continue
            clip = filled[s:e + 1]
            peak_t = seg['times'][min(p, len(seg['times']) - 1)]
            all_reps.append({'peak_t': round(peak_t, 3), 'clip': clip, 'ppc': ppc})

    if len(all_reps) < MIN_CLEAN_REPS:
        return {
            'ok': False,
            'reason': 'insufficient_near_side_strokes',
            'player_name': player_name,
            'segments_found': len(segs),
            'reps_found': len(all_reps),
            'reps_analyzed': 0,
            'report': None,
            'html': None,
        }

    all_reps.sort(key=lambda r: r['peak_t'])
    picked = _select_evenly_spaced(all_reps, max_reps)
    median_ppc = sorted(r['ppc'] for r in picked)[len(picked) // 2]
    report = tech.analyze_session(
        [r['clip'] for r in picked],
        fps=fps,
        handedness=handedness,
        height_cm=height_cm,
        px_per_cm=median_ppc,
        frame_h=frame_h,
        player_name=player_name,
    )
    html_doc = tech.render_report_html(report)
    return {
        'ok': True,
        'reason': None,
        'player_name': player_name,
        'segments_found': len(segs),
        'reps_found': len(all_reps),
        'reps_analyzed': len(picked),
        'rep_times_s': [r['peak_t'] for r in picked],
        'report': report,
        'html': html_doc,
    }
