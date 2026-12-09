"""Unit checks for scripts/highlights/technique.py (Step 9 deterministic padel biomechanics engine)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import technique as tech

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _make_pose(
    wrist_xy,
    elbow_xy=None,
    trunk_dx=0.0,
    knee_bend_x=18.0,
    ankle_vis=0.95,
    ankle_y_override=None,
    scale=2.0,   # 2 px/cm -> 175 cm player = 350 px tall
):
    """Build a synthetic 33-landmark MediaPipe pose frame with exact geometry (2 px/cm default)."""
    mp = [(0.0, 0.0, 0.0, 0.0)] * 33
    hip_x, hip_y = 500.0, 500.0
    torso = 50.4 * scale            # ~100.8 px
    sh_y = hip_y - torso
    sh_x = hip_x + trunk_dx
    # Nose above shoulders
    mp[tech.MP_NOSE] = (sh_x, sh_y - 26.0 * scale, 0.0, 0.98)
    mp[tech.MP_L_SHOULDER] = (sh_x - 20.0 * scale, sh_y, 0.0, 0.98)
    mp[tech.MP_R_SHOULDER] = (sh_x + 20.0 * scale, sh_y, 0.0, 0.98)
    mp[tech.MP_L_HIP] = (hip_x - 14.0 * scale, hip_y, 0.0, 0.98)
    mp[tech.MP_R_HIP] = (hip_x + 14.0 * scale, hip_y, 0.0, 0.98)
    # Legs (femur ~ 44 cm, shin ~ 42 cm)
    l_kn = (hip_x - 14.0 * scale + knee_bend_x, hip_y + 42.0 * scale)
    r_kn = (hip_x + 14.0 * scale + knee_bend_x, hip_y + 42.0 * scale)
    mp[tech.MP_L_KNEE] = (l_kn[0], l_kn[1], 0.0, 0.95)
    mp[tech.MP_R_KNEE] = (r_kn[0], r_kn[1], 0.0, 0.95)
    ay = ankle_y_override if ankle_y_override is not None else (l_kn[1] + 40.0 * scale)
    mp[tech.MP_L_ANKLE] = (l_kn[0] - knee_bend_x * 0.4, ay, 0.0, ankle_vis)
    mp[tech.MP_R_ANKLE] = (r_kn[0] - knee_bend_x * 0.4, ay, 0.0, ankle_vis)
    # Non-dominant left arm relaxed
    mp[tech.MP_L_ELBOW] = (sh_x - 28.0 * scale, sh_y + 28.0 * scale, 0.0, 0.95)
    mp[tech.MP_L_WRIST] = (sh_x - 22.0 * scale, sh_y + 52.0 * scale, 0.0, 0.95)
    # Dominant right arm
    r_sh = (sh_x + 20.0 * scale, sh_y)
    if elbow_xy is None:
        elbow_xy = ((r_sh[0] + wrist_xy[0]) / 2.0 + 10.0, (r_sh[1] + wrist_xy[1]) / 2.0 + 14.0)
    mp[tech.MP_R_ELBOW] = (elbow_xy[0], elbow_xy[1], 0.0, 0.96)
    mp[tech.MP_R_WRIST] = (wrist_xy[0], wrist_xy[1], 0.0, 0.96)
    return mp


def _make_clip(contact_wrist, contact_elbow, dx_step=36.0, dy_step=-6.0, trunk_dx=6.0, knee_bend_x=28.0, n=19, ankle_vis=0.95):
    """Build a 19-frame 60 fps stroke clip peaking in wrist speed at frame 9 (contact)."""
    frames = []
    # Smooth S-curve displacement so velocity peaks cleanly at contact frame (9).
    cx, cy = contact_wrist
    for i in range(n):
        rel = i - 9
        # Logistic-like offset: steep slope near 0, slow at prep & follow-through.
        s = math.tanh(rel * 0.45) * 2.2
        wx = cx + s * dx_step
        wy = cy + s * dy_step
        # Keep elbow near contact_elbow at i=9 and follow smoothly.
        ex = contact_elbow[0] + s * dx_step * 0.4
        ey = contact_elbow[1] + s * dy_step * 0.4
        kb = knee_bend_x if i <= 5 else knee_bend_x * 0.5
        frames.append(_make_pose((wx, wy), (ex, ey), trunk_dx=trunk_dx, knee_bend_x=kb, ankle_vis=ankle_vis))
    return frames


# 1. Angle math & COCO-17 -> MediaPipe-33 adapter.
ok(abs(tech.angle_deg((0, 0), (0, 10), (10, 10)) - 90.0) < 0.01, 'right angle must be 90 deg')
ok(abs(tech.angle_deg((0, 0), (5, 0), (10, 0)) - 180.0) < 0.01, 'straight angle must be 180 deg')
coco = [(100 + i, 200 + i, 0.9) for i in range(17)]
mp33 = tech.coco17_to_mp33(coco)
ok(len(mp33) == 33 and mp33[tech.MP_R_WRIST][0] == 110.0 and mp33[tech.MP_R_WRIST][3] == 0.9, 'COCO-17 map failed')

# 2. Calibration and cropped-foot estimation.
bandeja_clip = _make_clip(
    contact_wrist=(552.0, 326.0),   # +26 cm in front of hip (500), +36.6 cm above shoulder (399.2)
    contact_elbow=(556.0, 384.0),   # ~130 deg elbow
    dx_step=30.0, dy_step=-24.0, trunk_dx=8.0, knee_bend_x=38.0,
)
ppc, src = tech.calibrate_px_per_cm(bandeja_clip, height_cm=175.0)
ok(1.7 <= ppc <= 2.3 and 'player_height_full' in src, f'full height calibration off: {ppc} {src}')
ppc_court, src_court = tech.calibrate_px_per_cm(bandeja_clip, px_per_cm=2.5)
ok(ppc_court == 2.5 and src_court == 'court_calibration', 'explicit court calibration failed')

cropped_clip = _make_clip((552.0, 326.0), (556.0, 384.0), ankle_vis=0.05)
filled, est_n = tech.estimate_cropped_feet(cropped_clip)
ok(est_n == len(cropped_clip) * 2, f'expected both ankles estimated in every frame, got {est_n}')
ok(filled[0][tech.MP_R_ANKLE][3] >= 0.35 and filled[0][tech.MP_R_ANKLE][1] > filled[0][tech.MP_R_KNEE][1], 'estimated ankle below knee')
ok(cropped_clip[0][tech.MP_R_ANKLE][3] == 0.05, 'estimate_cropped_feet must not mutate input')

# 3. Shot-variant recognition before grading: bandeja, vibora, flat_smash, kick_smash, forehand_volley, backhand_volley, underhand_serve.
g_bandeja = tech.grade_stroke(bandeja_clip, px_per_cm=2.0)
ok(g_bandeja['variant'] == 'bandeja', f'expected bandeja, got {g_bandeja["variant"]} ({g_bandeja["metrics"]})')
ok(g_bandeja['score'] >= 85 and g_bandeja['errors'] == 0, f'clean bandeja should score high: {g_bandeja["score"]} {g_bandeja["checks"]}')

vibora_clip = _make_clip(
    contact_wrist=(556.0, 324.0),   # head height (+37 cm above shoulder)
    contact_elbow=(556.0, 386.0),
    dx_step=62.0, dy_step=-6.0, trunk_dx=18.0, knee_bend_x=40.0,
)
g_vibora = tech.grade_stroke(vibora_clip, px_per_cm=2.0)
ok(g_vibora['variant'] == 'vibora', f'expected vibora, got {g_vibora["variant"]} ({g_vibora["metrics"]})')

smash_clip = _make_clip(
    contact_wrist=(544.0, 276.0),   # +61.6 cm above shoulder, high extension
    contact_elbow=(543.0, 338.0),   # near straight ~170 deg
    dx_step=44.0, dy_step=46.0, trunk_dx=8.0, knee_bend_x=42.0,
)
g_smash = tech.grade_stroke(smash_clip, px_per_cm=2.0)
ok(g_smash['variant'] == 'flat_smash', f'expected flat_smash, got {g_smash["variant"]} ({g_smash["metrics"]})')

kick_clip = _make_clip(
    contact_wrist=(506.0, 282.0),   # back/over head (+3 cm vs hip), arched trunk
    contact_elbow=(518.0, 340.0),
    dx_step=40.0, dy_step=-36.0, trunk_dx=34.0, knee_bend_x=44.0,
)
g_kick = tech.grade_stroke(kick_clip, px_per_cm=2.0)
ok(g_kick['variant'] == 'kick_smash', f'expected kick_smash, got {g_kick["variant"]} ({g_kick["metrics"]})')
# Kick smash allows trunk arch up to 28 deg without flagging it as a magenta error!
kick_trunk = next(c for c in g_kick['checks'] if c['metric'] == 'trunk_lean_deg')
ok(kick_trunk['status'] == 'teal', f'kick smash trunk arch should be teal under its own norm: {kick_trunk}')

fh_volley_clip = _make_clip(
    contact_wrist=(562.0, 412.0),   # mid-torso (-6 cm vs shoulder), on dominant right side
    contact_elbow=(552.0, 444.0),
    dx_step=24.0, dy_step=6.0, trunk_dx=10.0, knee_bend_x=40.0,
)
g_fhv = tech.grade_stroke(fh_volley_clip, px_per_cm=2.0)
ok(g_fhv['variant'] == 'forehand_volley', f'expected forehand_volley, got {g_fhv["variant"]} ({g_fhv["metrics"]})')

bh_volley_clip = _make_clip(
    contact_wrist=(470.0, 412.0),   # crossed across body midline to left side
    contact_elbow=(510.0, 434.0),
    dx_step=24.0, dy_step=6.0, trunk_dx=10.0, knee_bend_x=40.0,
)
g_bhv = tech.grade_stroke(bh_volley_clip, px_per_cm=2.0)
ok(g_bhv['variant'] == 'backhand_volley', f'expected backhand_volley, got {g_bhv["variant"]} ({g_bhv["metrics"]})')

serve_clip = _make_clip(
    contact_wrist=(548.0, 512.0),   # below waist (hip_y=500 -> -56 cm vs shoulder)
    contact_elbow=(545.0, 456.0),
    dx_step=16.0, dy_step=-24.0, trunk_dx=8.0, knee_bend_x=28.0,
)
g_serve = tech.grade_stroke(serve_clip, px_per_cm=2.0)
ok(g_serve['variant'] == 'underhand_serve', f'expected underhand_serve, got {g_serve["variant"]} ({g_serve["metrics"]})')

# 4. Proportion-matched ghost skeleton preserves exact player torso & limb lengths.
ghost = g_bandeja['ghost_contact']
j = ghost['joints']
g_torso = math.hypot(j['shoulder_mid'][0] - j['hip_mid'][0], j['shoulder_mid'][1] - j['hip_mid'][1])
g_ua = math.hypot(j['r_elbow'][0] - j['r_shoulder'][0], j['r_elbow'][1] - j['r_shoulder'][1])
g_fa = math.hypot(j['r_wrist'][0] - j['r_elbow'][0], j['r_wrist'][1] - j['r_elbow'][1])
ok(abs(g_torso - ghost['proportions_px']['torso']) < 0.6, f'ghost torso mismatch: {g_torso} vs {ghost["proportions_px"]["torso"]}')
ok(abs(g_ua - ghost['proportions_px']['upper_arm']) < 0.6, 'ghost upper arm must match player proportion')
ok(abs(g_fa - ghost['proportions_px']['forearm']) < 0.6, 'ghost forearm must match player proportion')
ok(len(ghost['bones']) == len(tech.GHOST_BONES), 'ghost bones missing')

# 5. Multi-rep session analysis, fatigue drop, "Next session: 3 things", and 2-page HTML report.
rep1 = _make_clip((552.0, 326.0), (556.0, 384.0), dx_step=34.0, dy_step=-24.0, trunk_dx=8.0, knee_bend_x=38.0)
rep2 = _make_clip((550.0, 328.0), (554.0, 386.0), dx_step=28.0, dy_step=-20.0, trunk_dx=12.0, knee_bend_x=36.0)
# Rep 3 tired: slower swing + contact too late (behind hip) -> triggers fatigue drop & magenta fix!
rep3 = _make_clip((490.0, 330.0), (528.0, 388.0), dx_step=22.0, dy_step=-16.0, trunk_dx=42.0, knee_bend_x=8.0, ankle_vis=0.1)

report = tech.analyze_session([rep1, rep2, rep3], fps=60.0, px_per_cm=2.0, player_name='Alex <Test>')
ok(report['kpi']['shots_analyzed'] == 3, 'expected 3 shots analyzed')
ok(report['kpi']['fatigue_drop_pct'] < -15.0, f'expected negative fatigue drop, got {report["kpi"]["fatigue_drop_pct"]}')
ok(1 <= len(report['next_session_3']) <= 3, f'expected 1..3 next session fixes: {report["next_session_3"]}')
ok(len(report['what_works']) >= 1, 'expected passing checks in what_works')
ok(any('Estimated' in n and 'ankle' in n for n in report['measurement_notes']), 'measurement notes should disclose estimated ankles')

html_doc = tech.render_report_html(report)
ok('data-page="1"' in html_doc and 'data-page="2"' in html_doc, 'HTML report must contain both pages')
ok('Next session: 3 things' in html_doc and 'What each shot showed' in html_doc and 'What works' in html_doc, 'HTML headings missing')
ok('Alex &lt;Test&gt;' in html_doc and '<Test>' not in html_doc, 'HTML must escape player name')

# 6. Single-frame MediaPipe teleport / visibility dropout never causes an unphysical 59 m/s speed spike.
glitched = [list(fr) for fr in rep1]
# Inject a 1-frame +600 px wrist teleport on frame 4 and a 1-frame (0, 0, 0, 0) dropout on frame 15.
glitched[4][tech.MP_R_WRIST] = (1200.0, 100.0, 0.0, 0.95)
glitched[15][tech.MP_R_WRIST] = (0.0, 0.0, 0.0, 0.0)
g_clean = tech.grade_stroke(rep1, fps=60.0, px_per_cm=2.0)
g_glitch = tech.grade_stroke(glitched, fps=60.0, px_per_cm=2.0)
ok(g_glitch['metrics']['peak_wrist_speed_ms'] <= tech.MAX_HUMAN_WRIST_MS, f'glitch spiked speed above cap: {g_glitch["metrics"]}')
ok(abs(g_glitch['metrics']['peak_wrist_speed_ms'] - g_clean['metrics']['peak_wrist_speed_ms']) < 1.5, f'3-frame median should preserve real swing peak: clean={g_clean["metrics"]["peak_wrist_speed_ms"]}, glitch={g_glitch["metrics"]["peak_wrist_speed_ms"]}')

print(f'ok {checks} checks')
