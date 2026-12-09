"""Unit checks for scripts/highlights/match_technique.py."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import match_technique as mt

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _coco_pose(wx, wy, hip_y=1620.0, torso_px=210.0, vis=0.92):
    """Build a synthetic 4K COCO-17 pose."""
    kp = [(0.0, 0.0, 0.0)] * 17
    sh_y = hip_y - torso_px
    kp[0] = (1800.0, sh_y - 110.0, vis)            # nose
    kp[5] = (1720.0, sh_y, vis)                    # l_shoulder
    kp[6] = (1880.0, sh_y, vis)                    # r_shoulder
    kp[7] = (1690.0, sh_y + 110.0, vis)            # l_elbow
    kp[8] = (1915.0, sh_y - 25.0, vis)             # r_elbow
    kp[9] = (1705.0, sh_y + 205.0, vis)            # l_wrist
    kp[10] = (wx, wy, vis)                         # r_wrist
    kp[11] = (1745.0, hip_y, vis)                  # l_hip
    kp[12] = (1855.0, hip_y, vis)                  # r_hip
    kp[13] = (1755.0, hip_y + 180.0, vis)          # l_knee
    kp[14] = (1865.0, hip_y + 180.0, vis)          # r_knee
    kp[15] = (1750.0, hip_y + 350.0, vis)          # l_ankle
    kp[16] = (1860.0, hip_y + 350.0, vis)          # r_ankle
    return kp


# 1. Near-side quality gate accepts clean near-side pose and rejects far-side, tiny, and occluded poses.
ok(mt.is_near_side_frame(_coco_pose(1940.0, 1290.0)) is True, 'clean near-side pose rejected')
ok(mt.is_near_side_frame(_coco_pose(1940.0, 620.0, hip_y=800.0, torso_px=120.0)) is False, 'far-side pose (above net) should be rejected')
ok(mt.is_near_side_frame(_coco_pose(1940.0, 1290.0, torso_px=60.0)) is False, 'tiny torso should be rejected')
ok(mt.is_near_side_frame(_coco_pose(1940.0, 1290.0, vis=0.20)) is False, 'low visibility should be rejected')

# 2. Build a synthetic match track with 1 far-side segment (must be ignored) + 2 near-side segments with 4 distinct strokes.
fps = 20.0
track = []
# Far-side segment (t=0..5 s)
for i in range(100):
    track.append({'t': i / fps, 'side': 'far', 'kp17': _coco_pose(1940.0, 1290.0)})

# Near-side segment 1 (t=20..26 s, 2 strokes peaking at 21.5 s and 24.5 s; ~6.5 m/s at 4K scale)
for i in range(120):
    t = 20.0 + i / fps
    x = 1860.0
    y = 1310.0
    for peak_t in (21.5, 24.5):
        x += 340.0 * math.tanh((t - peak_t) * 8.0)
        y -= 110.0 * math.tanh((t - peak_t) * 8.0)
    track.append({'t': t, 'side': 'near', 'kp17': _coco_pose(x, y)})

# Near-side segment 2 (t=120..126 s, 2 strokes peaking at 121.5 s and 124.5 s; ~5.6 m/s showing fatigue)
for i in range(120):
    t = 120.0 + i / fps
    x = 1860.0
    y = 1310.0
    for peak_t in (121.5, 124.5):
        x += 290.0 * math.tanh((t - peak_t) * 8.0)
        y -= 95.0 * math.tanh((t - peak_t) * 8.0)
    track.append({'t': t, 'side': 'near', 'kp17': _coco_pose(x, y)})

segs = mt.extract_near_side_segments(track, fps=fps)
ok(len(segs) == 2, f'expected 2 near-side segments (far-side skipped), got {len(segs)}')
ok(segs[0]['start_t'] == 20.0 and segs[1]['start_t'] == 120.0, f'segment start times wrong: {[(s["start_t"], s["end_t"]) for s in segs]}')

# 3. Full match-film player technique analysis succeeds with 4 strokes and builds 2-page HTML report.
res = mt.analyze_match_player_technique(track, player_name='Alex', fps=fps, max_reps=4)
ok(res['ok'] is True, f'expected ok=True: {res}')
ok(res['reps_found'] == 4 and res['reps_analyzed'] == 4, f'expected 4 reps, got {res["reps_found"]}/{res["reps_analyzed"]}')
ok(res['report']['kpi']['shots_analyzed'] == 4, f'kpi wrong: {res["report"]["kpi"]}')
ok('Alex' in res['html'] and 'Next session: 3 things' in res['html'], 'HTML report missing expected sections')

# 4. Capping max_reps=2 preserves earliest + latest stroke for honest fatigue span.
res_cap = mt.analyze_match_player_technique(track, player_name='Alex', fps=fps, max_reps=2)
ok(res_cap['reps_analyzed'] == 2, f'expected 2 capped reps: {res_cap}')
ok(res_cap['rep_times_s'][0] < 25.0 and res_cap['rep_times_s'][-1] > 120.0, f'evenly spaced sampling should span early+late match: {res_cap["rep_times_s"]}')

# 5. Honest refusal when fewer than 2 clean near-side strokes exist (only far-side track).
far_only = [r for r in track if r['side'] == 'far']
refused = mt.analyze_match_player_technique(far_only, player_name='Bo', fps=fps)
ok(refused['ok'] is False and refused['reason'] == 'insufficient_near_side_strokes', f'should honestly refuse far-only track: {refused}')
ok(refused['report'] is None and refused['html'] is None, 'refused result must not fabricate report')

print(f'ok {checks} checks')
