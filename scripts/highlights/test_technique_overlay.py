"""Unit checks for scripts/highlights/technique_overlay.py and syntax check for modal/formcheck.py."""
import math
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import technique as tech
import technique_overlay as tov

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _pose(wx, wy, vis=0.95):
    mp = [(0.0, 0.0, 0.0, 0.0)] * 33
    mp[tech.MP_NOSE] = (500.0, 345.0, 0.0, 0.98)
    mp[tech.MP_L_SHOULDER] = (460.0, 400.0, 0.0, 0.98)
    mp[tech.MP_R_SHOULDER] = (540.0, 400.0, 0.0, 0.98)
    mp[tech.MP_L_HIP] = (472.0, 500.0, 0.0, 0.98)
    mp[tech.MP_R_HIP] = (528.0, 500.0, 0.0, 0.98)
    mp[tech.MP_L_KNEE] = (485.0, 584.0, 0.0, 0.95)
    mp[tech.MP_R_KNEE] = (545.0, 584.0, 0.0, 0.95)
    mp[tech.MP_L_ANKLE] = (480.0, 664.0, 0.0, 0.95)
    mp[tech.MP_R_ANKLE] = (540.0, 664.0, 0.0, 0.95)
    mp[tech.MP_L_ELBOW] = (445.0, 455.0, 0.0, 0.95)
    mp[tech.MP_L_WRIST] = (455.0, 505.0, 0.0, 0.95)
    mp[tech.MP_R_ELBOW] = (552.0, 384.0, 0.0, 0.96)
    mp[tech.MP_R_WRIST] = (wx, wy, 0.0, vis)
    return mp


# 1. hex_to_bgr matches OpenCV BGR order.
ok(tov.hex_to_bgr(tech.COLOR_TEAL) == tov.BGR_TEAL, 'teal hex->BGR mismatch')
ok(tov.hex_to_bgr(tech.COLOR_AMBER) == tov.BGR_AMBER, 'amber hex->BGR mismatch')
ok(tov.hex_to_bgr(tech.COLOR_MAGENTA) == tov.BGR_MAGENTA, 'magenta hex->BGR mismatch')

# 2. Automatic multi-rep segmentation splits a 3-rep clip cleanly at 60 fps (2.0 s between peaks).
# Peaks at frames 60, 180, 300 (360 frames = 6.0 s total).
multi = []
for i in range(360):
    # Sum of 3 smooth Gaussian speed bumps -> tanh position steps at 60, 180, 300.
    x = 520.0
    y = 340.0
    for peak in (60, 180, 300):
        x += 55.0 * math.tanh((i - peak) * 0.25)
        y -= 18.0 * math.tanh((i - peak) * 0.25)
    multi.append(_pose(x, y))

wins = tov.split_video_into_reps(multi, fps=60.0, px_per_cm=2.0, min_peak_ms=4.0, min_sep_s=1.2)
ok(len(wins) == 3, f'expected 3 segmented reps, got {wins}')
ok(all(abs(p - exp) <= 2 for (_, p, _), exp in zip(wins, (60, 180, 300))), f'rep peaks off: {wins}')

# 3. Phase strip transitions cleanly across split_step -> prep -> contact -> follow_through.
ph = {'split_step': 2, 'prep': 5, 'contact': 10, 'follow_through': 16}
ok(tov.phase_for_frame(2, ph) == 'split_step', 'frame 2 should be split_step')
ok(tov.phase_for_frame(7, ph) == 'prep', 'frame 7 should be prep')
ok(tov.phase_for_frame(10, ph) == 'contact', 'frame 10 should be contact')
ok(tov.phase_for_frame(15, ph) == 'follow_through', 'frame 15 should be follow_through')

# 4. Bone status colors reflect worst metric per body region (arm magenta, torso amber, legs teal).
sample_checks = [
    {'metric': 'contact_in_front_cm', 'label': 'Contact in front', 'value': -4.0, 'unit': 'cm', 'status': 'magenta'},
    {'metric': 'elbow_angle_deg', 'label': 'Elbow', 'value': 132.0, 'unit': 'deg', 'status': 'teal'},
    {'metric': 'trunk_lean_deg', 'label': 'Trunk', 'value': 18.0, 'unit': 'deg', 'status': 'amber'},
    {'metric': 'knee_flexion_deg', 'label': 'Knee', 'value': 140.0, 'unit': 'deg', 'status': 'teal'},
]
bmap = tov.bone_status_map(sample_checks, handedness='right')
ok(bmap[('r_elbow', 'r_wrist')] == 'magenta', 'dominant right forearm should be magenta')
ok(bmap[('l_elbow', 'l_wrist')] == 'teal', 'non-dominant left forearm should remain teal')
ok(bmap[('hip_mid', 'shoulder_mid')] == 'amber', 'torso should be amber')
ok(bmap[('r_hip', 'r_knee')] == 'teal', 'legs should be teal')

# 5. Wrist strobe trail builds increasing alpha and skips low-visibility frames.
trail_frames = [_pose(500.0 + i * 5.0, 340.0, vis=0.1 if i == 5 else 0.95) for i in range(20)]
trail = tov.build_wrist_trail(trail_frames, 12, handedness='right', trail_len=10)
ok(len(trail) == 9, f'expected 9 visible points (frame 5 skipped), got {len(trail)}')
ok(trail[0][2] < trail[-1][2] and trail[-1][2] == 1.0, f'alpha must fade toward newest point: {trail}')

# 6. Chart recorder computes normalized polyline + 3 rep stamps inside box dimensions.
chart = tov.chart_recorder_points(multi, fps=60.0, px_per_cm=2.0, width_px=720, height_px=80, peak_indices=[p for _, p, _ in wins])
ok(len(chart['polyline']) == len(multi), 'polyline length must match frame count')
ok(len(chart['stamps']) == 3 and chart['stamps'][0]['rep'] == 1, f'stamps wrong: {chart["stamps"]}')
ok(all(0.0 <= x <= 720.0 and 0.0 <= y <= 80.0 for x, y in chart['polyline']), 'polyline must stay in bounds')

# 7. Full frame_overlay_plan enables ghost near contact and hides ghost far from contact.
rep_frames = multi[wins[0][0]:wins[0][2] + 1]
grade = tech.grade_stroke(rep_frames, fps=60.0, px_per_cm=2.0)
plan_contact = tov.frame_overlay_plan(grade, grade['phases']['contact'], rep_frames)
plan_early = tov.frame_overlay_plan(grade, 0, rep_frames)
ok(plan_contact['show_ghost'] is True and plan_contact['ghost'] is not None, 'ghost should show at contact')
ok(plan_contact['phase'] == 'contact' and sum(1 for p in plan_contact['phase_strip'] if p['active']) == 1, 'exactly 1 active phase pill')
ok(plan_early['show_ghost'] is False and plan_early['ghost'] is None, 'ghost should hide far from contact')
ok(len(plan_contact['sidebar']) >= 6, 'sidebar should list variant, score, and metrics')

# 8. Modal worker formcheck.py supports clip slicing/cropping and compiles cleanly with zero syntax errors.
fc_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal', 'formcheck.py')
fc_src = open(fc_path).read()
ok('start_s' in fc_src and 'duration_s' in fc_src and 'crop=' in fc_src, 'modal/formcheck.py missing slice/crop support')
py_compile.compile(fc_path, doraise=True)
ok(True, 'modal/formcheck.py compiles')

print(f'ok {checks} checks')
