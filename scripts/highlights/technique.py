"""Step 9: Deterministic padel video technique analysis engine (Full Reel & 15-second Form Check).

Pure-Python biomechanics math operating on per-frame pose landmarks (MediaPipe Pose Landmarker Heavy
33-landmark format, Apache 2.0, or COCO-17 from feat2.npz via `coco17_to_mp33`). Every angle, distance,
timing, velocity, ghost coordinate, and grade is deterministic math — zero LLM guesses.

Core capabilities (ROADMAP.md item 5, step 9):
  1. Real-unit calibration (`calibrate_px_per_cm`) from player height or `court.json`, plus cropped-foot
     estimation (`estimate_cropped_feet`) when ankles fall below the frame edge.
  2. Automatic stroke phase segmentation (`segment_stroke_phases`): split_step, prep, contact, follow_through.
  3. Automatic shot-variant recognition before grading (`classify_shot_variant`): bandeja, vibora,
     flat_smash, kick_smash, forehand_volley, backhand_volley, underhand_serve, slice_serve.
  4. Variant-specific biomechanics grading (`grade_stroke`): teal (on target), amber (borderline),
     magenta (fix), 0-100 score, peak wrist speed (m/s), and concrete numeric fix guidance.
  5. Proportion-matched ideal ghost skeleton (`build_ghost_skeleton`) matched to the player's own
     measured limb lengths for slow-motion video overlays.
  6. Multi-rep session analysis (`analyze_session`) with fatigue drop tracking and a self-contained
     2-page shareable HTML Technique Report (`render_report_html`).

Pure Python, standard library only.
"""
import html as _html
import math
import statistics

# MediaPipe Pose Landmarker 33 landmark indices (Apache 2.0).
MP_NOSE = 0
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24
MP_L_KNEE, MP_R_KNEE = 25, 26
MP_L_ANKLE, MP_R_ANKLE = 27, 28

# COCO-17 -> MediaPipe-33 index map (allows reusing feat2.npz RTMPose tracks directly).
_COCO_TO_MP = {
    0: MP_NOSE,
    5: MP_L_SHOULDER, 6: MP_R_SHOULDER,
    7: MP_L_ELBOW, 8: MP_R_ELBOW,
    9: MP_L_WRIST, 10: MP_R_WRIST,
    11: MP_L_HIP, 12: MP_R_HIP,
    13: MP_L_KNEE, 14: MP_R_KNEE,
    15: MP_L_ANKLE, 16: MP_R_ANKLE,
}

# Anthropometric ratios (Drillis & Contini standard proportions).
TORSO_HEIGHT_RATIO = 0.288     # shoulder-mid to hip-mid / standing height
SHIN_FEMUR_RATIO = 0.95        # knee-to-ankle / hip-to-knee
STANDING_SPAN_RATIO = 0.82     # nose-to-ankle / standing height
DEFAULT_HEIGHT_CM = 175.0
MIN_VISIBILITY = 0.35

# Telemetry status palette (matches ROADMAP.md step 9).
COLOR_TEAL = '#14b8a6'
COLOR_AMBER = '#f59e0b'
COLOR_MAGENTA = '#ec4899'

VARIANTS = (
    'bandeja',
    'vibora',
    'flat_smash',
    'kick_smash',
    'forehand_volley',
    'backhand_volley',
    'underhand_serve',
    'slice_serve',
)

# Variant-specific biomechanics norms: metric -> (ideal_min, ideal_max, warn_min, warn_max, unit, label)
# Each shot variant is graded against its own norms so valid style is never flagged as an error.
VARIANT_NORMS = {
    'bandeja': {
        'contact_in_front_cm': (12.0, 38.0, 4.0, 48.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (115.0, 155.0, 95.0, 168.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (18.0, 52.0, 8.0, 65.0, 'cm', 'Contact height above shoulder'),
        'trunk_lean_deg': (0.0, 14.0, 0.0, 22.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (120.0, 158.0, 105.0, 170.0, 'deg', 'Prep knee bend'),
        'peak_wrist_speed_ms': (7.0, 18.0, 4.5, 24.0, 'm/s', 'Peak wrist speed'),
    },
    'vibora': {
        'contact_in_front_cm': (14.0, 42.0, 5.0, 52.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (105.0, 148.0, 90.0, 162.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (20.0, 58.0, 10.0, 70.0, 'cm', 'Contact height above shoulder'),
        'trunk_lean_deg': (4.0, 20.0, 0.0, 28.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (115.0, 155.0, 100.0, 168.0, 'deg', 'Prep knee bend'),
        'peak_wrist_speed_ms': (9.0, 24.0, 6.0, 30.0, 'm/s', 'Peak wrist speed'),
    },
    'flat_smash': {
        'contact_in_front_cm': (10.0, 36.0, 2.0, 46.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (148.0, 180.0, 132.0, 180.0, 'deg', 'Contact elbow extension'),
        'contact_height_cm': (42.0, 82.0, 28.0, 92.0, 'cm', 'Contact height above shoulder'),
        'trunk_lean_deg': (0.0, 16.0, 0.0, 25.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (110.0, 150.0, 95.0, 165.0, 'deg', 'Prep knee load'),
        'peak_wrist_speed_ms': (12.0, 30.0, 8.5, 36.0, 'm/s', 'Peak wrist speed'),
    },
    'kick_smash': {
        'contact_in_front_cm': (-8.0, 20.0, -18.0, 30.0, 'cm', 'Contact relative to hip'),
        'elbow_angle_deg': (142.0, 178.0, 126.0, 180.0, 'deg', 'Contact elbow extension'),
        'contact_height_cm': (38.0, 80.0, 25.0, 90.0, 'cm', 'Contact height above shoulder'),
        'trunk_lean_deg': (10.0, 28.0, 4.0, 36.0, 'deg', 'Trunk arch/lean at contact'),
        'knee_flexion_deg': (105.0, 148.0, 90.0, 162.0, 'deg', 'Prep knee load'),
        'peak_wrist_speed_ms': (11.0, 28.0, 8.0, 35.0, 'm/s', 'Peak wrist speed'),
    },
    'forehand_volley': {
        'contact_in_front_cm': (16.0, 42.0, 8.0, 52.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (110.0, 152.0, 92.0, 166.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (-28.0, 16.0, -40.0, 28.0, 'cm', 'Contact height vs shoulder'),
        'trunk_lean_deg': (0.0, 15.0, 0.0, 24.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (115.0, 155.0, 100.0, 168.0, 'deg', 'Ready knee bend'),
        'peak_wrist_speed_ms': (5.0, 16.0, 3.0, 22.0, 'm/s', 'Peak wrist speed'),
    },
    'backhand_volley': {
        'contact_in_front_cm': (16.0, 44.0, 8.0, 54.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (115.0, 158.0, 95.0, 170.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (-28.0, 16.0, -40.0, 28.0, 'cm', 'Contact height vs shoulder'),
        'trunk_lean_deg': (0.0, 15.0, 0.0, 24.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (115.0, 155.0, 100.0, 168.0, 'deg', 'Ready knee bend'),
        'peak_wrist_speed_ms': (5.0, 16.0, 3.0, 22.0, 'm/s', 'Peak wrist speed'),
    },
    'underhand_serve': {
        'contact_in_front_cm': (12.0, 36.0, 4.0, 46.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (120.0, 165.0, 100.0, 175.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (-75.0, -32.0, -90.0, -22.0, 'cm', 'Contact height vs shoulder (waist rule)'),
        'trunk_lean_deg': (0.0, 16.0, 0.0, 25.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (125.0, 165.0, 110.0, 175.0, 'deg', 'Prep knee bend'),
        'peak_wrist_speed_ms': (4.5, 14.0, 2.8, 19.0, 'm/s', 'Peak wrist speed'),
    },
    'slice_serve': {
        'contact_in_front_cm': (14.0, 40.0, 6.0, 50.0, 'cm', 'Contact in front of hip'),
        'elbow_angle_deg': (118.0, 162.0, 98.0, 172.0, 'deg', 'Contact elbow angle'),
        'contact_height_cm': (-75.0, -32.0, -90.0, -22.0, 'cm', 'Contact height vs shoulder (waist rule)'),
        'trunk_lean_deg': (2.0, 18.0, 0.0, 26.0, 'deg', 'Trunk lean at contact'),
        'knee_flexion_deg': (122.0, 162.0, 108.0, 174.0, 'deg', 'Prep knee bend'),
        'peak_wrist_speed_ms': (5.5, 16.0, 3.5, 22.0, 'm/s', 'Peak wrist speed'),
    },
}

GHOST_BONES = (
    ('hip_mid', 'shoulder_mid'),
    ('shoulder_mid', 'l_shoulder'),
    ('shoulder_mid', 'r_shoulder'),
    ('l_shoulder', 'l_elbow'),
    ('l_elbow', 'l_wrist'),
    ('r_shoulder', 'r_elbow'),
    ('r_elbow', 'r_wrist'),
    ('hip_mid', 'l_hip'),
    ('hip_mid', 'r_hip'),
    ('l_hip', 'l_knee'),
    ('l_knee', 'l_ankle'),
    ('r_hip', 'r_knee'),
    ('r_knee', 'r_ankle'),
)


def _pt_xyv(lm):
    """Extract (x, y, visibility) from a landmark tuple/list/dict."""
    if isinstance(lm, dict):
        return float(lm.get('x', 0.0)), float(lm.get('y', 0.0)), float(lm.get('visibility', lm.get('v', lm.get('score', 1.0))))
    if len(lm) >= 4:
        return float(lm[0]), float(lm[1]), float(lm[3])
    if len(lm) == 3:
        return float(lm[0]), float(lm[1]), float(lm[2])
    return float(lm[0]), float(lm[1]), 1.0


def coco17_to_mp33(coco_frame):
    """Convert one COCO-17 pose frame [(x, y, score), ...] into a 33-landmark MediaPipe array. Pure."""
    mp = [(0.0, 0.0, 0.0, 0.0)] * 33
    for ci, mi in _COCO_TO_MP.items():
        if ci < len(coco_frame):
            x, y, v = _pt_xyv(coco_frame[ci])
            mp[mi] = (x, y, 0.0, v)
    return mp


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _mid(a, b):
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)


def angle_deg(a, b, c):
    """Interior angle ABC in degrees [0, 180]. Pure."""
    bax, bay = a[0] - b[0], a[1] - b[1]
    bcx, bcy = c[0] - b[0], c[1] - b[1]
    na, nc = math.hypot(bax, bay), math.hypot(bcx, bcy)
    if na < 1e-6 or nc < 1e-6:
        return 180.0
    cos_v = max(-1.0, min(1.0, (bax * bcx + bay * bcy) / (na * nc)))
    return math.degrees(math.acos(cos_v))


def _visible(frame, idx, min_vis=MIN_VISIBILITY):
    if idx >= len(frame):
        return False
    return _pt_xyv(frame[idx])[2] >= min_vis


def _xy(frame, idx):
    x, y, _ = _pt_xyv(frame[idx])
    return (x, y)


def estimate_cropped_feet(frames, frame_h=None, min_vis=MIN_VISIBILITY):
    """Fill missing or bottom-cropped ankles from hip->knee vectors using anatomical shin/femur ratio.

    Returns `(filled_frames, estimated_count)` without mutating the input frames. Pure.
    """
    filled = []
    est_count = 0
    for fr in frames:
        out = [list(_pt_xyv(lm)) for lm in fr]
        # Preserve 4-tuple layout (x, y, z, vis).
        norm = [(p[0], p[1], 0.0, p[2]) for p in out]
        for hip_i, knee_i, ankle_i in ((MP_L_HIP, MP_L_KNEE, MP_L_ANKLE), (MP_R_HIP, MP_R_KNEE, MP_R_ANKLE)):
            if len(norm) <= ankle_i:
                continue
            ax, ay, _, av = norm[ankle_i]
            cropped = frame_h is not None and ay >= float(frame_h) * 0.97
            if (av < min_vis or cropped) and norm[hip_i][3] >= min_vis and norm[knee_i][3] >= min_vis:
                hx, hy = norm[hip_i][0], norm[hip_i][1]
                kx, ky = norm[knee_i][0], norm[knee_i][1]
                femur = math.hypot(kx - hx, ky - hy)
                if femur > 1.0:
                    # Slight natural vertical alignment from knee down to ankle.
                    vx = (kx - hx) * 0.35
                    vy = max(abs(ky - hy), femur * 0.75) * SHIN_FEMUR_RATIO
                    norm[ankle_i] = (round(kx + vx, 2), round(ky + vy, 2), 0.0, 0.5)
                    est_count += 1
        filled.append(norm)
    return filled, est_count


def calibrate_px_per_cm(frames, height_cm=DEFAULT_HEIGHT_CM, px_per_cm=None, min_vis=MIN_VISIBILITY):
    """Calibrate pixels per centimetre from explicit court calibration or player proportions.

    Returns `(px_per_cm, source_note)`. Pure.
    """
    if px_per_cm is not None and float(px_per_cm) > 0:
        return float(px_per_cm), 'court_calibration'

    h_cm = float(height_cm or DEFAULT_HEIGHT_CM)
    full_spans = []
    torso_spans = []
    for fr in frames:
        if all(_visible(fr, i, min_vis) for i in (MP_L_SHOULDER, MP_R_SHOULDER, MP_L_HIP, MP_R_HIP)):
            s_mid = _mid(_xy(fr, MP_L_SHOULDER), _xy(fr, MP_R_SHOULDER))
            h_mid = _mid(_xy(fr, MP_L_HIP), _xy(fr, MP_R_HIP))
            t_len = _dist(s_mid, h_mid)
            if t_len > 4.0:
                torso_spans.append(t_len)
        if _visible(fr, MP_NOSE, min_vis) and (_visible(fr, MP_L_ANKLE, min_vis) or _visible(fr, MP_R_ANKLE, min_vis)):
            ny = _xy(fr, MP_NOSE)[1]
            ankles = [_xy(fr, i)[1] for i in (MP_L_ANKLE, MP_R_ANKLE) if _visible(fr, i, min_vis)]
            span = max(ankles) - ny
            if span > 10.0:
                full_spans.append(span)

    if full_spans:
        px = statistics.median(full_spans) / (h_cm * STANDING_SPAN_RATIO)
        return max(0.05, float(px)), f'player_height_full ({h_cm:.0f} cm)'
    if torso_spans:
        px = statistics.median(torso_spans) / (h_cm * TORSO_HEIGHT_RATIO)
        return max(0.05, float(px)), f'player_torso_only ({h_cm:.0f} cm)'
    return 1.0, 'fallback_default'


def _dom_indices(handedness='right'):
    if str(handedness).lower().startswith('l'):
        return MP_L_SHOULDER, MP_L_ELBOW, MP_L_WRIST, MP_L_HIP, MP_L_KNEE, MP_L_ANKLE
    return MP_R_SHOULDER, MP_R_ELBOW, MP_R_WRIST, MP_R_HIP, MP_R_KNEE, MP_R_ANKLE


MAX_HUMAN_WRIST_MS = 42.0


def _wrist_velocities(frames, wrist_idx, fps, px_per_cm):
    """Compute per-frame (vx_ms, vy_ms, speed_ms) for the dominant wrist with 1-frame glitch suppression.

    Applies visibility gating (bridging short dropouts), a 3-frame median filter to eliminate
    single-frame MediaPipe landmark teleports, and a physical discontinuity guard (> 42 m/s) so
    multi-player person-switches on 60 fps court video cannot spike peak speed. Pure.
    """
    n = len(frames)
    if n == 0:
        return []
    dt = 1.0 / max(1.0, float(fps))
    px_per_m = max(1e-6, px_per_cm * 100.0)

    # 1. Visibility-gated wrist points (None where missing/invisible).
    raw = []
    for fr in frames:
        if wrist_idx < len(fr):
            lm = fr[wrist_idx]
            vis = float(lm[3]) if len(lm) > 3 else 1.0
            if vis >= MIN_VISIBILITY and (float(lm[0]) != 0.0 or float(lm[1]) != 0.0):
                raw.append((float(lm[0]), float(lm[1])))
                continue
        raw.append(None)

    # 2. Interpolate short visibility gaps (up to 2 frames) linearly; leave longer gaps None.
    filled = list(raw)
    i = 0
    while i < n:
        if filled[i] is not None:
            i += 1
            continue
        j = i
        while j < n and filled[j] is None:
            j += 1
        gap = j - i
        if 0 < gap <= 2 and i > 0 and j < n and filled[i - 1] is not None and filled[j] is not None:
            p0, p1 = filled[i - 1], filled[j]
            for k in range(gap):
                alpha = (k + 1) / (gap + 1)
                filled[i + k] = (p0[0] + (p1[0] - p0[0]) * alpha, p0[1] + (p1[1] - p0[1]) * alpha)
        i = j

    # 3. 3-frame median filter on valid neighbors to remove 1-frame landmark jumps without blunting real swings.
    smooth = []
    for k in range(n):
        if filled[k] is None:
            smooth.append(None)
            continue
        nbrs = [filled[m] for m in range(max(0, k - 1), min(n, k + 2)) if filled[m] is not None]
        if len(nbrs) == 3:
            xs = sorted(p[0] for p in nbrs)
            ys = sorted(p[1] for p in nbrs)
            smooth.append((xs[1], ys[1]))
        else:
            smooth.append(filled[k])

    # 4. Central-difference velocity with physical discontinuity guard.
    out = []
    for k in range(n):
        if n == 1 or smooth[k] is None:
            out.append((0.0, 0.0, 0.0))
            continue
        i0 = k - 1 if (k > 0 and smooth[k - 1] is not None) else k
        i1 = k + 1 if (k + 1 < n and smooth[k + 1] is not None) else k
        if i0 == i1:
            out.append((0.0, 0.0, 0.0))
            continue
        span_t = max(dt, (i1 - i0) * dt)
        vx = (smooth[i1][0] - smooth[i0][0]) / px_per_m / span_t
        vy = (smooth[i1][1] - smooth[i0][1]) / px_per_m / span_t
        spd = math.hypot(vx, vy)
        if spd > MAX_HUMAN_WRIST_MS:
            out.append((0.0, 0.0, 0.0))
        else:
            out.append((vx, vy, spd))
    return out


def segment_stroke_phases(frames, fps=60.0, handedness='right', px_per_cm=1.0):
    """Segment one stroke clip into deterministic phases: split_step, prep, contact, follow_through. Pure."""
    n = len(frames)
    if n == 0:
        return {'split_step': 0, 'prep': 0, 'contact': 0, 'follow_through': 0, 'peak_speed_ms': 0.0}
    sh_i, el_i, wr_i, hip_i, kn_i, an_i = _dom_indices(handedness)
    vels = _wrist_velocities(frames, wr_i, fps, px_per_cm)

    # Contact = frame of peak wrist speed inside the central 15%..88% of the stroke clip.
    lo = min(n - 1, max(0, int(n * 0.15)))
    hi = max(lo + 1, min(n, int(math.ceil(n * 0.88))))
    contact = max(range(lo, hi), key=lambda i: vels[i][2])
    peak_speed = vels[contact][2]

    # Prep = frame before contact with deepest backswing / minimum wrist speed or highest elbow coil.
    prep_lo = max(0, int(contact * 0.25))
    prep_hi = max(prep_lo + 1, contact)
    prep = min(range(prep_lo, prep_hi), key=lambda i: vels[i][2]) if prep_hi > prep_lo else 0

    # Split-step = frame at or before prep with deepest knee bend (lowest knee angle).
    split_hi = max(1, prep + 1)
    def _knee_ang(i):
        fr = frames[i]
        return angle_deg(_xy(fr, hip_i), _xy(fr, kn_i), _xy(fr, an_i))
    split_step = min(range(0, split_hi), key=_knee_ang)

    # Follow-through = frame after contact where wrist speed decays below 35% of peak (or last frame).
    follow = n - 1
    for i in range(contact + 1, n):
        if vels[i][2] <= 0.35 * peak_speed:
            follow = i
            break

    return {
        'split_step': split_step,
        'prep': prep,
        'contact': contact,
        'follow_through': follow,
        'peak_speed_ms': round(peak_speed, 2),
        'contact_vx_ms': round(vels[contact][0], 2),
        'contact_vy_ms': round(vels[contact][1], 2),
    }


def measure_stroke(frames, fps=60.0, handedness='right', height_cm=DEFAULT_HEIGHT_CM, px_per_cm=None, forward_dir=1, frame_h=None):
    """Compute all deterministic kinematic measurements for one stroke clip. Pure."""
    filled, est_ankles = estimate_cropped_feet(frames, frame_h=frame_h)
    ppc, cal_source = calibrate_px_per_cm(filled, height_cm=height_cm, px_per_cm=px_per_cm)
    phases = segment_stroke_phases(filled, fps=fps, handedness=handedness, px_per_cm=ppc)

    sh_i, el_i, wr_i, hip_i, kn_i, an_i = _dom_indices(handedness)
    ci = phases['contact']
    pi = phases['prep']
    si = phases['split_step']
    cfr = filled[ci]
    pfr = filled[pi]
    sfr = filled[si]

    s_mid_c = _mid(_xy(cfr, MP_L_SHOULDER), _xy(cfr, MP_R_SHOULDER))
    h_mid_c = _mid(_xy(cfr, MP_L_HIP), _xy(cfr, MP_R_HIP))
    sh_c, el_c, wr_c = _xy(cfr, sh_i), _xy(cfr, el_i), _xy(cfr, wr_i)
    torso_px = max(1.0, _dist(s_mid_c, h_mid_c))
    arm_px = max(1.0, _dist(sh_c, el_c) + _dist(el_c, wr_c))

    # Contact in front of hip axis (positive = forward along forward_dir, in cm).
    dir_sign = 1.0 if forward_dir >= 0 else -1.0
    contact_in_front_cm = ((wr_c[0] - h_mid_c[0]) * dir_sign) / ppc

    # Contact height above shoulder (image y increases downward, so shoulder_y - wrist_y > 0 is above).
    contact_height_cm = (sh_c[1] - wr_c[1]) / ppc
    contact_above_shoulder_ratio = (sh_c[1] - wr_c[1]) / arm_px

    # Dominant elbow angle at contact and prep.
    elbow_deg = angle_deg(sh_c, el_c, wr_c)
    prep_elbow_deg = angle_deg(_xy(pfr, sh_i), _xy(pfr, el_i), _xy(pfr, wr_i))

    # Trunk lean from vertical at contact (0 = upright vertical).
    trunk_dx = abs(s_mid_c[0] - h_mid_c[0])
    trunk_dy = max(1e-6, h_mid_c[1] - s_mid_c[1])
    trunk_lean_deg = math.degrees(math.atan2(trunk_dx, trunk_dy))

    # Knee flexion at split-step / prep (min of both knees or dominant knee).
    knee_deg = min(
        angle_deg(_xy(sfr, MP_L_HIP), _xy(sfr, MP_L_KNEE), _xy(sfr, MP_L_ANKLE)),
        angle_deg(_xy(sfr, MP_R_HIP), _xy(sfr, MP_R_KNEE), _xy(sfr, MP_R_ANKLE)),
    )

    # Check if wrist crosses body midline toward non-dominant side (distinguishes backhand vs forehand volley).
    l_sh_x, r_sh_x = _xy(cfr, MP_L_SHOULDER)[0], _xy(cfr, MP_R_SHOULDER)[0]
    sh_span = max(1.0, abs(l_sh_x - r_sh_x))
    # Relative to dominant shoulder vs shoulder center: negative means crossed across torso.
    dom_side_sign = 1.0 if sh_c[0] >= s_mid_c[0] else -1.0
    crossed_midline = ((wr_c[0] - s_mid_c[0]) * dom_side_sign) < (-0.15 * sh_span)

    # Underhand serve check: wrist below hip midpoint at contact.
    below_waist = wr_c[1] > (h_mid_c[1] - 0.10 * torso_px)

    return {
        'phases': phases,
        'px_per_cm': round(ppc, 4),
        'calibration_source': cal_source,
        'estimated_ankles': est_ankles,
        'torso_px': round(torso_px, 2),
        'arm_px': round(arm_px, 2),
        'contact_above_shoulder_ratio': round(contact_above_shoulder_ratio, 3),
        'crossed_midline': crossed_midline,
        'below_waist': below_waist,
        'metrics': {
            'contact_in_front_cm': round(contact_in_front_cm, 1),
            'elbow_angle_deg': round(elbow_deg, 1),
            'prep_elbow_deg': round(prep_elbow_deg, 1),
            'contact_height_cm': round(contact_height_cm, 1),
            'trunk_lean_deg': round(trunk_lean_deg, 1),
            'knee_flexion_deg': round(knee_deg, 1),
            'peak_wrist_speed_ms': phases['peak_speed_ms'],
        },
        'filled_frames': filled,
    }


def classify_shot_variant(measured):
    """Classify padel shot variant BEFORE grading so valid style is never flagged as an error. Pure."""
    m = measured['metrics']
    ph = measured['phases']
    ratio = measured['contact_above_shoulder_ratio']
    vx, vy = abs(ph['contact_vx_ms']), abs(ph['contact_vy_ms'])

    # 1. Underhand / slice serve: contact at or below waist height.
    if measured['below_waist'] or m['contact_height_cm'] <= -30.0:
        if vx > 1.35 * max(0.5, vy):
            return {'variant': 'slice_serve', 'family': 'serve', 'confidence': 0.85, 'reason': 'below-waist contact with lateral slice path'}
        return {'variant': 'underhand_serve', 'family': 'serve', 'confidence': 0.88, 'reason': 'below-waist contact with upward swing path'}

    # 2. Overheads: contact clearly above shoulder height.
    if m['contact_height_cm'] >= 18.0 or ratio >= 0.25:
        if m['contact_height_cm'] >= 42.0 and m['elbow_angle_deg'] >= 142.0:
            if m['trunk_lean_deg'] >= 14.0 and m['contact_in_front_cm'] <= 15.0:
                return {'variant': 'kick_smash', 'family': 'overhead', 'confidence': 0.84, 'reason': 'high overhead contact with arched trunk and back-of-head contact'}
            return {'variant': 'flat_smash', 'family': 'overhead', 'confidence': 0.88, 'reason': 'high full-extension overhead contact'}
        if vx > 1.35 * max(0.5, vy) and m['peak_wrist_speed_ms'] >= 9.0:
            return {'variant': 'vibora', 'family': 'overhead', 'confidence': 0.82, 'reason': 'head-height overhead with fast lateral whip'}
        return {'variant': 'bandeja', 'family': 'overhead', 'confidence': 0.85, 'reason': 'controlled shoulder-to-head overhead slice'}

    # 3. Volleys: mid-height contact.
    if measured['crossed_midline']:
        return {'variant': 'backhand_volley', 'family': 'volley', 'confidence': 0.84, 'reason': 'mid-height contact across body midline'}
    return {'variant': 'forehand_volley', 'family': 'volley', 'confidence': 0.84, 'reason': 'mid-height contact on dominant side'}


def _grade_metric(key, val, norm):
    """Grade one metric against (ideal_min, ideal_max, warn_min, warn_max, unit, label). Pure."""
    imin, imax, wmin, wmax, unit, label = norm
    if imin <= val <= imax:
        return {
            'metric': key, 'label': label, 'value': val, 'unit': unit,
            'target': f'{imin:g}-{imax:g} {unit}', 'status': 'teal', 'color': COLOR_TEAL, 'penalty': 0, 'fix': None,
        }
    if wmin <= val <= wmax:
        status, color, penalty = 'amber', COLOR_AMBER, 10
    else:
        status, color, penalty = 'magenta', COLOR_MAGENTA, 22

    if val < imin:
        delta = round(imin - val, 1)
        fix = f'Increase {label.lower()} by {delta:g} {unit} (measured {val:g} {unit}, target {imin:g}-{imax:g} {unit}).'
    else:
        delta = round(val - imax, 1)
        fix = f'Reduce {label.lower()} by {delta:g} {unit} (measured {val:g} {unit}, target {imin:g}-{imax:g} {unit}).'
    return {
        'metric': key, 'label': label, 'value': val, 'unit': unit,
        'target': f'{imin:g}-{imax:g} {unit}', 'status': status, 'color': color, 'penalty': penalty, 'fix': fix,
    }


def grade_stroke(frames, fps=60.0, handedness='right', height_cm=DEFAULT_HEIGHT_CM, px_per_cm=None, forward_dir=1, frame_h=None, variant_override=None):
    """Full single-stroke analysis: measure, recognize variant, grade metrics, and build ghost skeleton. Pure."""
    measured = measure_stroke(frames, fps=fps, handedness=handedness, height_cm=height_cm, px_per_cm=px_per_cm, forward_dir=forward_dir, frame_h=frame_h)
    rec = classify_shot_variant(measured)
    variant = variant_override if variant_override in VARIANT_NORMS else rec['variant']
    norms = VARIANT_NORMS[variant]

    checks = []
    penalty_sum = 0
    for key, norm in norms.items():
        g = _grade_metric(key, measured['metrics'][key], norm)
        checks.append(g)
        penalty_sum += g['penalty']

    score = max(0, min(100, 100 - penalty_sum))
    errors = [c for c in checks if c['status'] == 'magenta']
    borderlines = [c for c in checks if c['status'] == 'amber']
    passing = [c for c in checks if c['status'] == 'teal']
    ghost = build_ghost_skeleton(measured['filled_frames'][measured['phases']['contact']], variant, handedness=handedness, forward_dir=forward_dir)

    return {
        'variant': variant,
        'recognized': rec,
        'score': score,
        'phases': measured['phases'],
        'metrics': measured['metrics'],
        'checks': checks,
        'errors': len(errors),
        'borderline': len(borderlines),
        'passing': len(passing),
        'calibration_source': measured['calibration_source'],
        'px_per_cm': measured['px_per_cm'],
        'estimated_ankles': measured['estimated_ankles'],
        'ghost_contact': ghost,
    }


def build_ghost_skeleton(frame, variant, handedness='right', forward_dir=1):
    """Project an ideal proportion-matched white ghost skeleton anchored at the player's hip midpoint.

    Uses the player's own measured torso, upper-arm, forearm, shoulder-width, thigh, and shin lengths
    so the overlay matches the player's exact body proportions. Pure.
    """
    s_l, s_r = _xy(frame, MP_L_SHOULDER), _xy(frame, MP_R_SHOULDER)
    h_l, h_r = _xy(frame, MP_L_HIP), _xy(frame, MP_R_HIP)
    s_mid = _mid(s_l, s_r)
    h_mid = _mid(h_l, h_r)

    sh_i, el_i, wr_i, hip_i, kn_i, an_i = _dom_indices(handedness)
    torso = max(20.0, _dist(s_mid, h_mid))
    sh_half = max(8.0, _dist(s_l, s_r) / 2.0)
    hip_half = max(6.0, _dist(h_l, h_r) / 2.0)
    upper_arm = max(12.0, _dist(_xy(frame, sh_i), _xy(frame, el_i)))
    forearm = max(12.0, _dist(_xy(frame, el_i), _xy(frame, wr_i)))
    thigh = max(15.0, _dist(_xy(frame, hip_i), _xy(frame, kn_i)))
    shin = max(15.0, _dist(_xy(frame, kn_i), _xy(frame, an_i)))

    fwd = 1.0 if forward_dir >= 0 else -1.0
    is_right = not str(handedness).lower().startswith('l')

    # Target ideal trunk lean & arm angles per variant (angles in image coords: +x right, +y down).
    pose_spec = {
        'bandeja':         {'lean_deg': 6.0,  'ua_deg': -42.0, 'fa_deg': -68.0, 'knee_fwd': 0.20},
        'vibora':          {'lean_deg': 11.0, 'ua_deg': -38.0, 'fa_deg': -58.0, 'knee_fwd': 0.24},
        'flat_smash':      {'lean_deg': 6.0,  'ua_deg': -78.0, 'fa_deg': -84.0, 'knee_fwd': 0.22},
        'kick_smash':      {'lean_deg': -16.0,'ua_deg': -96.0, 'fa_deg': -92.0, 'knee_fwd': 0.26},
        'forehand_volley': {'lean_deg': 8.0,  'ua_deg': 20.0,  'fa_deg': -10.0, 'knee_fwd': 0.26},
        'backhand_volley': {'lean_deg': 8.0,  'ua_deg': 18.0,  'fa_deg': -8.0,  'knee_fwd': 0.26},
        'underhand_serve': {'lean_deg': 8.0,  'ua_deg': 62.0,  'fa_deg': 30.0,  'knee_fwd': 0.16},
        'slice_serve':     {'lean_deg': 10.0, 'ua_deg': 58.0,  'fa_deg': 25.0,  'knee_fwd': 0.18},
    }.get(variant, {'lean_deg': 6.0, 'ua_deg': -42.0, 'fa_deg': -68.0, 'knee_fwd': 0.20})

    lean_rad = math.radians(pose_spec['lean_deg']) * fwd
    g_s_mid = (h_mid[0] + torso * math.sin(lean_rad), h_mid[1] - torso * math.cos(lean_rad))
    g_l_sh = (g_s_mid[0] - sh_half, g_s_mid[1])
    g_r_sh = (g_s_mid[0] + sh_half, g_s_mid[1])
    g_l_hip = (h_mid[0] - hip_half, h_mid[1])
    g_r_hip = (h_mid[0] + hip_half, h_mid[1])

    def _arm_pts(origin, ua_deg, fa_deg, sign):
        ur = math.radians(ua_deg)
        fr = math.radians(fa_deg)
        el = (origin[0] + sign * upper_arm * math.cos(ur), origin[1] + upper_arm * math.sin(ur))
        wr = (el[0] + sign * forearm * math.cos(fr), el[1] + forearm * math.sin(fr))
        return el, wr

    dom_sh = g_r_sh if is_right else g_l_sh
    off_sh = g_l_sh if is_right else g_r_sh
    dom_el, dom_wr = _arm_pts(dom_sh, pose_spec['ua_deg'], pose_spec['fa_deg'], fwd)
    off_el, off_wr = _arm_pts(off_sh, 55.0, 20.0, -fwd)

    # Athletic knee bend for legs.
    kf = pose_spec['knee_fwd'] * fwd
    l_knee = (g_l_hip[0] + thigh * kf, g_l_hip[1] + thigh * math.sqrt(max(0.1, 1.0 - kf * kf)))
    r_knee = (g_r_hip[0] + thigh * kf, g_r_hip[1] + thigh * math.sqrt(max(0.1, 1.0 - kf * kf)))
    l_ankle = (l_knee[0] - shin * kf * 0.4, l_knee[1] + shin * math.sqrt(max(0.1, 1.0 - (kf * 0.4) ** 2)))
    r_ankle = (r_knee[0] - shin * kf * 0.4, r_knee[1] + shin * math.sqrt(max(0.1, 1.0 - (kf * 0.4) ** 2)))

    joints = {
        'hip_mid': (round(h_mid[0], 1), round(h_mid[1], 1)),
        'shoulder_mid': (round(g_s_mid[0], 1), round(g_s_mid[1], 1)),
        'l_shoulder': (round(g_l_sh[0], 1), round(g_l_sh[1], 1)),
        'r_shoulder': (round(g_r_sh[0], 1), round(g_r_sh[1], 1)),
        'l_elbow': (round(off_el[0] if is_right else dom_el[0], 1), round(off_el[1] if is_right else dom_el[1], 1)),
        'l_wrist': (round(off_wr[0] if is_right else dom_wr[0], 1), round(off_wr[1] if is_right else dom_wr[1], 1)),
        'r_elbow': (round(dom_el[0] if is_right else off_el[0], 1), round(dom_el[1] if is_right else off_el[1], 1)),
        'r_wrist': (round(dom_wr[0] if is_right else off_wr[0], 1), round(dom_wr[1] if is_right else off_wr[1], 1)),
        'l_hip': (round(g_l_hip[0], 1), round(g_l_hip[1], 1)),
        'r_hip': (round(g_r_hip[0], 1), round(g_r_hip[1], 1)),
        'l_knee': (round(l_knee[0], 1), round(l_knee[1], 1)),
        'r_knee': (round(r_knee[0], 1), round(r_knee[1], 1)),
        'l_ankle': (round(l_ankle[0], 1), round(l_ankle[1], 1)),
        'r_ankle': (round(r_ankle[0], 1), round(r_ankle[1], 1)),
    }
    return {
        'variant': variant,
        'joints': joints,
        'bones': list(GHOST_BONES),
        'proportions_px': {
            'torso': round(torso, 1),
            'upper_arm': round(upper_arm, 1),
            'forearm': round(forearm, 1),
            'thigh': round(thigh, 1),
            'shin': round(shin, 1),
        },
    }


def analyze_session(reps, fps=60.0, handedness='right', height_cm=DEFAULT_HEIGHT_CM, px_per_cm=None, forward_dir=1, frame_h=None, player_name='Player'):
    """Analyze 1..N stroke clips (a Form Check or Match-Film breakdown) and build the 2-page report model. Pure."""
    if not reps:
        raise ValueError('reps must contain at least one stroke clip')

    results = []
    for idx, frames in enumerate(reps, 1):
        g = grade_stroke(frames, fps=fps, handedness=handedness, height_cm=height_cm, px_per_cm=px_per_cm, forward_dir=forward_dir, frame_h=frame_h)
        g['rep'] = idx
        results.append(g)

    avg_score = round(sum(r['score'] for r in results) / len(results), 1)
    variants = [r['variant'] for r in results]
    primary_variant = max(set(variants), key=variants.count)
    total_errors = sum(r['errors'] for r in results)
    total_borderline = sum(r['borderline'] for r in results)

    speeds = [r['metrics']['peak_wrist_speed_ms'] for r in results]
    peak_speed = round(max(speeds), 2)
    fatigue_drop_pct = 0.0
    if len(speeds) >= 2 and speeds[0] > 0.1:
        fatigue_drop_pct = round(((speeds[-1] - speeds[0]) / speeds[0]) * 100.0, 1)

    # Top 3 fixes ("Next session: 3 things") ranked by severity (magenta before amber) and frequency.
    fix_bucket = {}
    for r in results:
        for c in r['checks']:
            if not c['fix']:
                continue
            entry = fix_bucket.setdefault(c['metric'], {'metric': c['metric'], 'label': c['label'], 'weight': 0, 'count': 0, 'fix': c['fix'], 'status': c['status']})
            entry['weight'] += c['penalty']
            entry['count'] += 1
            if c['status'] == 'magenta':
                entry['status'] = 'magenta'
                entry['fix'] = c['fix']
    top_fixes = sorted(fix_bucket.values(), key=lambda e: (-e['weight'], -e['count'], e['metric']))[:3]

    # "What works": metrics passing (teal) in at least half the reps.
    pass_bucket = {}
    for r in results:
        for c in r['checks']:
            if c['status'] == 'teal':
                e = pass_bucket.setdefault(c['metric'], {'metric': c['metric'], 'label': c['label'], 'target': c['target'], 'values': []})
                e['values'].append(c['value'])
    what_works = [
        {
            'metric': e['metric'],
            'label': e['label'],
            'target': e['target'],
            'median_value': round(statistics.median(e['values']), 1),
            'passed_reps': f"{len(e['values'])}/{len(results)}",
        }
        for e in pass_bucket.values()
        if len(e['values']) * 2 >= len(results)
    ]
    what_works.sort(key=lambda x: x['metric'])

    if avg_score >= 85:
        verdict = f'Strong {primary_variant.replace("_", " ")} mechanics with minor polish items.'
    elif avg_score >= 65:
        verdict = f'Solid {primary_variant.replace("_", " ")} foundation; fix the top items below for cleaner power and control.'
    else:
        verdict = f'Key mechanical adjustments will unlock your {primary_variant.replace("_", " ")} right away.'

    est_ankles = sum(r['estimated_ankles'] for r in results)
    notes = [
        f"Calibration: {results[0]['calibration_source']} ({results[0]['px_per_cm']} px/cm at {fps:g} fps).",
        f"Recognized shot variant: {primary_variant.replace('_', ' ')} (graded against its own biomechanics norms).",
        'Every angle, distance, and velocity comes from deterministic per-frame landmark math.',
    ]
    if est_ankles > 0:
        notes.append(f'Estimated {est_ankles} cropped or occluded ankle positions from hip-to-knee femur vectors.')

    return {
        'player_name': player_name,
        'kpi': {
            'shots_analyzed': len(results),
            'average_score': avg_score,
            'recognized_variant': primary_variant,
            'error_count': total_errors,
            'borderline_count': total_borderline,
            'peak_speed_ms': peak_speed,
            'fatigue_drop_pct': fatigue_drop_pct,
        },
        'verdict': verdict,
        'measurement_notes': notes,
        'next_session_3': top_fixes,
        'what_works': what_works,
        'reps': results,
    }


def render_report_html(report):
    """Render the self-contained 2-page shareable Technique Report HTML (ROADMAP.md step 9). Pure."""
    esc = _html.escape
    kpi = report['kpi']
    variant_title = esc(kpi['recognized_variant'].replace('_', ' ').title())

    gauges = []
    for r in report['reps']:
        sc = r['score']
        col = COLOR_TEAL if sc >= 80 else (COLOR_AMBER if sc >= 60 else COLOR_MAGENTA)
        gauges.append(
            f'<div class="gauge"><div class="score" style="color:{col}">{sc}</div>'
            f'<div class="rep">Shot {r["rep"]}</div></div>'
        )

    fixes_html = ''.join(
        f'<li><strong>{esc(f["label"])}:</strong> {esc(f["fix"])}</li>'
        for f in report['next_session_3']
    ) or '<li>No major fixes flagged — keep repeating this groove.</li>'

    notes_html = ''.join(f'<li>{esc(n)}</li>' for n in report['measurement_notes'])

    shot_rows = []
    for r in report['reps']:
        cells = ''.join(
            f'<td style="color:{c["color"]}">{c["value"]} {esc(c["unit"])}</td>'
            for c in r['checks']
        )
        shot_rows.append(f'<tr><td>Shot {r["rep"]}</td><td>{r["score"]}</td>{cells}</tr>')
    headers = ''.join(f'<th>{esc(c["label"])}</th>' for c in report['reps'][0]['checks'])

    works_rows = ''.join(
        f'<tr><td>{esc(w["label"])}</td><td>{w["median_value"]}</td><td>{esc(w["target"])}</td><td>{esc(w["passed_reps"])}</td></tr>'
        for w in report['what_works']
    ) or '<tr><td colspan="4">Build consistency on the 3 fixes on Page 1 first.</td></tr>'

    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Technique Report — {esc(report["player_name"])}</title>
<style>
  body {{ font-family: system-ui, sans-serif; color: #0f172a; margin: 24px; }}
  .page {{ max-width: 820px; margin: 0 auto 32px; padding: 24px; border: 1px solid #e2e8f0; border-radius: 16px; page-break-after: always; }}
  .kpi {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 16px 0; }}
  .kpi div {{ background: #f8fafc; padding: 12px; border-radius: 10px; }}
  .gauges {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 16px 0; }}
  .gauge {{ padding: 12px 16px; border: 1px solid #e2e8f0; border-radius: 12px; text-align: center; min-width: 72px; }}
  .gauge .score {{ font-size: 28px; font-weight: 800; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th, td {{ border-bottom: 1px solid #e2e8f0; padding: 8px; text-align: left; }}
</style>
</head>
<body>
<section class="page" data-page="1">
  <h1>Technique Report · {esc(report["player_name"])}</h1>
  <p>{esc(report["verdict"])}</p>
  <div class="gauges">{"".join(gauges)}</div>
  <div class="kpi">
    <div><strong>Shots analyzed</strong><br>{kpi["shots_analyzed"]}</div>
    <div><strong>Average score</strong><br>{kpi["average_score"]}/100</div>
    <div><strong>Recognized variant</strong><br>{variant_title}</div>
    <div><strong>Errors / borderline</strong><br>{kpi["error_count"]} / {kpi["borderline_count"]}</div>
    <div><strong>Peak wrist speed</strong><br>{kpi["peak_speed_ms"]} m/s</div>
    <div><strong>Fatigue drop</strong><br>{kpi["fatigue_drop_pct"]:+.1f}%</div>
  </div>
  <h2>Next session: 3 things</h2>
  <ol>{fixes_html}</ol>
  <h3>Measurement notes</h3>
  <ul>{notes_html}</ul>
</section>
<section class="page" data-page="2">
  <h2>What each shot showed</h2>
  <table><thead><tr><th>Shot</th><th>Score</th>{headers}</tr></thead><tbody>{"".join(shot_rows)}</tbody></table>
  <h2>What works</h2>
  <table><thead><tr><th>Check</th><th>Median</th><th>Target</th><th>Passing shots</th></tr></thead><tbody>{works_rows}</tbody></table>
</section>
</body>
</html>'''
