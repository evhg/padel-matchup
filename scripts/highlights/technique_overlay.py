"""Pure-Python overlay geometry, color mapping, wrist strobe trail, and chart recorder layout for Step 9.

Computes exact pixel-space drawing instructions for every frame of a Form Check or Match-Film technique
breakdown clip (ROADMAP.md item 5, step 9):
  - Joint bone colors mapped directly from `technique.grade_stroke` checks (teal on-target, amber
    borderline, magenta fix).
  - Strobed hand/racket path (`build_wrist_trail`) with alpha decay across prep -> contact -> follow-through.
  - Active phase pill strip (`phase_for_frame`: split_step | prep | contact | follow_through).
  - Automatic multi-rep segmentation (`split_video_into_reps`) from per-frame wrist velocity peaks so
    a single 15-second Form Check clip containing 3-5 practice reps segments automatically with zero
    manual timestamping!
  - Telemetry sidebar rows and bottom chart-recorder series (`frame_overlay_plan`, `chart_recorder_points`).

Pure Python, standard library only (runs in CI without OpenCV/MediaPipe; consumed by modal/formcheck.py).
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import technique as tech

# BGR tuples for OpenCV rendering matching ROADMAP.md teal / amber / magenta / white ghost palette.
BGR_TEAL = (166, 184, 20)      # #14b8a6
BGR_AMBER = (11, 158, 245)     # #f59e0b
BGR_MAGENTA = (153, 72, 236)   # #ec4899
BGR_GHOST = (245, 245, 245)    # crisp white ideal ghost skeleton
BGR_DIM = (120, 128, 138)

STATUS_BGR = {
    'teal': BGR_TEAL,
    'amber': BGR_AMBER,
    'magenta': BGR_MAGENTA,
}

PHASE_ORDER = ('split_step', 'prep', 'contact', 'follow_through')
PHASE_LABELS = {
    'split_step': 'SPLIT-STEP',
    'prep': 'PREP',
    'contact': 'CONTACT',
    'follow_through': 'FOLLOW-THROUGH',
}


def hex_to_bgr(hex_str):
    """Convert '#rrggbb' to OpenCV (B, G, R) tuple. Pure."""
    s = str(hex_str).lstrip('#')
    if len(s) != 6:
        return BGR_TEAL
    return (int(s[4:6], 16), int(s[2:4], 16), int(s[0:2], 16))


def split_video_into_reps(
    frames,
    fps=60.0,
    handedness='right',
    px_per_cm=1.0,
    min_peak_ms=4.0,
    min_sep_s=1.2,
    pre_s=0.45,
    post_s=0.40,
):
    """Automatically segment a 15-second multi-rep Form Check video into individual stroke windows.

    Finds distinct wrist-velocity peaks above `min_peak_ms` separated by at least `min_sep_s`, and
    extracts `[peak - pre_s, peak + post_s]` windows. Falls back to the full clip as 1 rep if no
    separate peaks cross the threshold. Returns list of `(start_idx, peak_idx, end_idx)`. Pure.
    """
    n = len(frames)
    if n == 0:
        return []
    _, _, wr_i, _, _, _ = tech._dom_indices(handedness)
    vels = tech._wrist_velocities(frames, wr_i, fps, px_per_cm)
    speeds = [v[2] for v in vels]

    # Local maxima above min_peak_ms.
    cand = []
    for i in range(1, n - 1):
        if speeds[i] >= float(min_peak_ms) and speeds[i] >= speeds[i - 1] and speeds[i] >= speeds[i + 1]:
            cand.append((speeds[i], i))

    min_sep_f = max(1, int(round(float(min_sep_s) * float(fps))))
    picked = []
    for spd, idx in sorted(cand, reverse=True):
        if all(abs(idx - p) >= min_sep_f for p in picked):
            picked.append(idx)
    picked.sort()

    if not picked:
        peak = max(range(n), key=lambda i: speeds[i])
        return [(0, peak, n - 1)]

    pre_f = max(2, int(round(float(pre_s) * float(fps))))
    post_f = max(2, int(round(float(post_s) * float(fps))))
    windows = []
    for idx in picked:
        s = max(0, idx - pre_f)
        e = min(n - 1, idx + post_f)
        if e - s >= 4:
            windows.append((s, idx, e))
    return windows or [(0, picked[0], n - 1)]


def phase_for_frame(frame_idx, phases):
    """Return active stroke phase name ('split_step'|'prep'|'contact'|'follow_through') for frame_idx. Pure."""
    ci = int(phases.get('contact', 0))
    pi = int(phases.get('prep', 0))
    if frame_idx < pi:
        return 'split_step'
    if frame_idx < max(pi + 1, ci - 1):
        return 'prep'
    if frame_idx <= ci + 2:
        return 'contact'
    return 'follow_through'


def bone_status_map(checks, handedness='right'):
    """Map body-region bones to their graded status ('teal'|'amber'|'magenta').

    - Dominant arm bones reflect the worst status of elbow_angle_deg, contact_in_front_cm,
      contact_height_cm, and peak_wrist_speed_ms.
    - Torso bone reflects trunk_lean_deg.
    - Leg bones reflect knee_flexion_deg.
    Pure.
    """
    rank = {'teal': 0, 'amber': 1, 'magenta': 2}
    by_metric = {c['metric']: c['status'] for c in checks}

    def _worst(*keys):
        best = 'teal'
        for k in keys:
            st = by_metric.get(k, 'teal')
            if rank.get(st, 0) > rank.get(best, 0):
                best = st
        return best

    arm_st = _worst('elbow_angle_deg', 'contact_in_front_cm', 'contact_height_cm', 'peak_wrist_speed_ms')
    torso_st = _worst('trunk_lean_deg')
    leg_st = _worst('knee_flexion_deg')

    is_right = not str(handedness).lower().startswith('l')
    dom_arm = {('r_shoulder', 'r_elbow'), ('r_elbow', 'r_wrist')} if is_right else {('l_shoulder', 'l_elbow'), ('l_elbow', 'l_wrist')}
    leg_bones = {('l_hip', 'l_knee'), ('l_knee', 'l_ankle'), ('r_hip', 'r_knee'), ('r_knee', 'r_ankle')}

    out = {}
    for b in tech.GHOST_BONES:
        if b in dom_arm:
            out[b] = arm_st
        elif b == ('hip_mid', 'shoulder_mid'):
            out[b] = torso_st
        elif b in leg_bones:
            out[b] = leg_st
        else:
            out[b] = 'teal'
    return out


def build_wrist_trail(frames, frame_idx, handedness='right', trail_len=14):
    """Build fading strobe trail points `[(x, y, alpha), ...]` for the dominant wrist up to frame_idx. Pure."""
    if not frames or frame_idx < 0:
        return []
    _, _, wr_i, _, _, _ = tech._dom_indices(handedness)
    lo = max(0, int(frame_idx) - int(trail_len) + 1)
    hi = min(len(frames) - 1, int(frame_idx))
    span = max(1, hi - lo + 1)
    trail = []
    for k, i in enumerate(range(lo, hi + 1)):
        x, y, vis = tech._pt_xyv(frames[i][wr_i])
        if vis < tech.MIN_VISIBILITY:
            continue
        alpha = round((k + 1) / span, 3)
        trail.append((round(x, 1), round(y, 1), alpha))
    return trail


def chart_recorder_points(frames, fps=60.0, handedness='right', px_per_cm=1.0, width_px=720, height_px=80, peak_indices=None):
    """Compute normalized pixel-space polyline and rep stamps for the bottom speed chart recorder. Pure."""
    n = len(frames)
    if n == 0:
        return {'polyline': [], 'stamps': [], 'max_speed_ms': 0.0}
    _, _, wr_i, _, _, _ = tech._dom_indices(handedness)
    vels = tech._wrist_velocities(frames, wr_i, fps, px_per_cm)
    speeds = [v[2] for v in vels]
    max_spd = max(max(speeds), 1.0)

    poly = []
    for i, spd in enumerate(speeds):
        px = round((i / max(1, n - 1)) * float(width_px), 1)
        py = round(float(height_px) * (1.0 - min(1.0, spd / max_spd) * 0.85), 1)
        poly.append((px, py))

    stamps = []
    for rep_num, idx in enumerate(peak_indices or [], 1):
        if 0 <= idx < n:
            stamps.append({
                'rep': rep_num,
                'frame': idx,
                'x': poly[idx][0],
                'y': poly[idx][1],
                'speed_ms': round(speeds[idx], 1),
            })
    return {'polyline': poly, 'stamps': stamps, 'max_speed_ms': round(max_spd, 2)}


def frame_overlay_plan(grade_result, frame_idx, frames, handedness='right'):
    """Assemble the complete per-frame telemetry sidebar, phase strip, bone colors, and wrist strobe plan. Pure."""
    phases = grade_result['phases']
    phase = phase_for_frame(frame_idx, phases)
    bones = bone_status_map(grade_result['checks'], handedness=handedness)
    trail = build_wrist_trail(frames, frame_idx, handedness=handedness)
    show_ghost = abs(int(frame_idx) - int(phases['contact'])) <= 4

    sidebar = [
        {'label': 'Variant', 'value': grade_result['variant'].replace('_', ' ').title(), 'status': 'teal'},
        {'label': 'Score', 'value': f"{grade_result['score']}/100", 'status': 'teal' if grade_result['score'] >= 80 else ('amber' if grade_result['score'] >= 60 else 'magenta')},
    ]
    for c in grade_result['checks']:
        sidebar.append({'label': c['label'], 'value': f"{c['value']} {c['unit']}", 'status': c['status']})

    return {
        'frame': int(frame_idx),
        'phase': phase,
        'phase_strip': [{'key': p, 'label': PHASE_LABELS[p], 'active': p == phase} for p in PHASE_ORDER],
        'bone_colors_bgr': {b: STATUS_BGR[st] for b, st in bones.items()},
        'wrist_trail': trail,
        'show_ghost': show_ghost,
        'ghost': grade_result['ghost_contact'] if show_ghost else None,
        'sidebar': sidebar,
    }
