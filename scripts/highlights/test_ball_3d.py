"""Pure-stdlib unit tests for scripts/highlights/ball_3d.py (v9 3D ball physics solver)."""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ball_3d as b3

CHECKS = 0


def check(ok, msg):
    global CHECKS
    CHECKS += 1
    assert ok, msg


# 1. Camera3D projection, radial distortion invert, and floor intersection round-trip
cam_true = b3.Camera3D(
    f=1120.0,
    C=(5.0, -0.8, 2.55),
    ypr_rad=(math.radians(1.2), math.radians(13.5), math.radians(-0.4)),
    k1=-0.16,
)
uv_net = cam_true.project((5.0, 10.0, 0.0))
check(uv_net is not None and 850 < uv_net[0] < 1070 and 450 < uv_net[1] < 720, f'net floor proj: {uv_net}')
nx_u, ny_u = cam_true.undistort_norm(uv_net[0], uv_net[1])
q_net = cam_true.to_cam((5.0, 10.0, 0.0))
check(abs(nx_u - q_net[0] / q_net[2]) < 1e-5 and abs(ny_u - q_net[1] / q_net[2]) < 1e-5, 'radial undistort exact')
floor_pt = cam_true.intersect_z(uv_net[0], uv_net[1], z_plane=0.0)
check(floor_pt is not None and abs(floor_pt[0] - 5.0) < 1e-3 and abs(floor_pt[1] - 10.0) < 1e-3, f'floor intersect: {floor_pt}')

# 2. camera_from_court_json: exact dict + landmark-only fallback
cam_d, src_d, rms_d = b3.camera_from_court_json({'camera': cam_true.to_dict()})
check(cam_d is not None and src_d == 'court.json:camera' and rms_d == 0.0, (src_d, rms_d))
uv_chk = cam_d.project((2.5, 16.0, 1.4))
uv_ref = cam_true.project((2.5, 16.0, 1.4))
check(math.hypot(uv_chk[0] - uv_ref[0], uv_chk[1] - uv_ref[1]) < 0.05, f'camera dict roundtrip: {uv_chk} vs {uv_ref}')

# Landmark-only court.json (synthesized from pinhole camera without k1)
cam_pin = b3.Camera3D(f=1180.0, C=(5.0, -0.6, 2.45), ypr_rad=(0.0, math.radians(12.5), 0.0), k1=0.0)
fl0 = cam_pin.project((0.0, 20.0, 0.0))
fr0 = cam_pin.project((10.0, 20.0, 0.0))
pl0 = cam_pin.project((0.0, 10.0, 0.0))
pr0 = cam_pin.project((10.0, 10.0, 0.0))
fh0 = cam_pin.project((5.0, 20.0, 0.0))[1] - cam_pin.project((5.0, 20.0, 1.70))[1]
fh1 = cam_pin.project((5.0, 10.0, 0.0))[1] - cam_pin.project((5.0, 10.0, 1.70))[1]
court_lm = {
    'FAR_L0': round(fl0[0], 1), 'FAR_R0': round(fr0[0], 1), 'FAR_TOP_Y': round(fl0[1], 1),
    'POST_L': round(pl0[0], 1), 'POST_R': round(pr0[0], 1), 'NET_FOOT_Y': round(pl0[1], 1),
    'FAR_H0': round(fh0, 1), 'FAR_H1': round(fh1, 1),
}
cam_fit, src_fit, rms_fit = b3.camera_from_court_json(court_lm)
check(cam_fit is not None and src_fit == 'court.json:landmarks' and rms_fit < 1.0, (src_fit, rms_fit))

# 3. RK4 gravity + drag forward/backward reversibility
p_f, v_f = b3.propagate_state((2.0, 3.0, 1.2), (4.5, 18.0, 6.2), 0.65)
p_b, v_b = b3.propagate_state(p_f, v_f, -0.65)
check(math.sqrt(sum((p_b[i] - (2.0, 3.0, 1.2)[i]) ** 2 for i in range(3))) < 1e-3, f'RK4 reversible: {p_b}')

# 4. Gravity-locked 3D solver recovers a padel lob (60 fps with deterministic +-0.8 px noise)
p0_lob = (2.2, 3.2, 1.05)
v0_lob = (3.4, 11.2, 9.4)
true_speed_lob = math.sqrt(sum(c * c for c in v0_lob)) * 3.6
obs_lob = []
for k in range(55):
    tk = 1.0 + k / 60.0
    pt, _ = b3.propagate_state(p0_lob, v0_lob, k / 60.0)
    pr = cam_true.project(pt)
    # Deterministic sub-pixel noise
    nu = 0.7 * math.sin(k * 1.7)
    nv = 0.7 * math.cos(k * 2.3)
    obs_lob.append((tk, pr[0] + nu, pr[1] + nv))
arc_lob = b3.fit_ballistic_arc(cam_true, obs_lob)
check(arc_lob is not None and arc_lob['b3d_verified'], f'lob fit failed: {arc_lob}')
pos_err_lob = math.sqrt(sum((arc_lob['p0'][i] - p0_lob[i]) ** 2 for i in range(3)))
sp_err_lob = abs(arc_lob['speed_kmh'] - true_speed_lob) / true_speed_lob
check(pos_err_lob < 0.25 and sp_err_lob < 0.03 and arc_lob['reproj_px'] < 1.5, f'lob accuracy: pos={pos_err_lob:.3f}m, sp_err={sp_err_lob:.3f}, rms={arc_lob["reproj_px"]}')

# 5. Fast cross-court drive (~86 km/h) crossing net Y=10: speed and net clearance accuracy
p0_drv = (1.8, 3.5, 1.35)
v0_drv = (8.2, 22.0, 1.85)
true_sp_drv = math.sqrt(sum(c * c for c in v0_drv)) * 3.6
obs_drv = []
for k in range(34):
    tk = 2.0 + k / 60.0
    pt, _ = b3.propagate_state(p0_drv, v0_drv, k / 60.0)
    pr = cam_true.project(pt)
    obs_drv.append((tk, pr[0] + 0.5 * math.sin(k * 1.3), pr[1] + 0.5 * math.cos(k * 1.9)))
arc_drv = b3.fit_ballistic_arc(cam_true, obs_drv)
check(arc_drv is not None and arc_drv['b3d_verified'], f'drive fit failed: {arc_drv}')
sp_err_drv = abs(arc_drv['speed_kmh'] - true_sp_drv) / true_sp_drv
check(sp_err_drv < 0.04 and arc_drv['net_clear_m'] is not None and 0.10 < arc_drv['net_clear_m'] < 0.90,
      f'drive accuracy: sp={arc_drv["speed_kmh"]} vs {true_sp_drv:.1f}, net_clear={arc_drv["net_clear_m"]}')

# 6. Millisecond query `evaluate_3d` matches ground truth between frames (e.g. t = 1.4173 s)
q_ms = b3.evaluate_3d([arc_lob], 1.4173)
p_gt, _ = b3.propagate_state(p0_lob, v0_lob, 0.4173)
check(q_ms is not None and math.sqrt(sum((q_ms['pos'][i] - p_gt[i]) ** 2 for i in range(3))) < 0.25, f'ms query: {q_ms} vs {p_gt}')

# 7. Rejects non-ballistic player wrist jitter (oscillating sideways with upward acceleration)
obs_fake = [(0.0 + k / 60.0, 960.0 + 45.0 * math.sin(k * 0.6), 540.0 - 25.0 * math.cos(k * 0.6)) for k in range(25)]
arc_fake = b3.fit_ballistic_arc(cam_true, obs_fake)
check(arc_fake is None or not arc_fake['b3d_verified'], f'non-ballistic jitter must not verify: {arc_fake}')

# 8. Occlusion bridging: split lob into two visible flights separated by 0.28 s sun-glare gap
fl_a = {'pts': [[k, obs_lob[k][1], obs_lob[k][2], 5, 50] for k in range(0, 18)]}
fl_b = {'pts': [[k, obs_lob[k][1], obs_lob[k][2], 5, 50] for k in range(35, 55)]}
res_occ = b3.solve_clip_3d(cam_true, [fl_a, fl_b], bt0=1.0, bfps=60.0, clip_len_s=1.0)
check(res_occ['metrics']['bridges'] >= 1, f'expected glare occlusion bridge: {res_occ["metrics"]}')
check(res_occ['metrics']['coverage_3d'] > res_occ['metrics']['coverage_2d'] + 0.15, f'3D coverage lifts: {res_occ["metrics"]}')
q_gap = b3.evaluate_3d(res_occ['arcs'], 1.0 + 26 / 60.0)
p_gap_gt, _ = b3.propagate_state(p0_lob, v0_lob, 26 / 60.0)
check(q_gap is not None and math.sqrt(sum((q_gap['pos'][i] - p_gap_gt[i]) ** 2 for i in range(3))) < 0.35, f'bridged ms pos: {q_gap} vs {p_gap_gt}')

# 9. Floor bounce splitting + stitching
p_b0 = (4.0, 8.0, 1.4)
v_b0 = (1.5, 11.0, -3.5)
pts_bounce = []
for k in range(48):
    tk = k / 60.0
    pt, _, _ = b3.propagate_with_bounces(p_b0, v_b0, tk)
    pr = cam_true.project(pt)
    pts_bounce.append((tk, pr[0], pr[1]))
segs_b = b3._split_2d_kinks(pts_bounce)
check(len(segs_b) >= 2, f'floor bounce splits into >=2 arcs: got {len(segs_b)}')

# 10. Verified replay trail points: emitted ONLY for b3d_verified non-bridge flights
tr_ok = b3.verified_replay_trail_points(res_occ['flights_out'], t_s=1.0 + 15 / 60.0, bt0=1.0, bfps=60.0)
check(len(tr_ok) >= 4 and tr_ok[0][0] > tr_ok[-1][0], f'verified trail oldest->newest: {tr_ok[:3]}')
unver = [{'pts': [[k, 900 + k * 5, 500, 5, 50] for k in range(20)], 'b3d_verified': False}]
check(b3.verified_replay_trail_points(unver, t_s=0.25, bt0=0.0, bfps=60.0) == [], 'unverified flight produces zero trail')
bridge_only = [{'pts': [[k, 900 + k * 5, 500, 5, 50] for k in range(20)], 'b3d_verified': True, 'b3d_bridge': True}]
check(b3.verified_replay_trail_points(bridge_only, t_s=0.25, bt0=0.0, bfps=60.0) == [], 'bridged segment produces zero replay trail')

# 11. Player contact attribution populates verified 3D shots
pr_start = cam_true.project(p0_drv)
foot_drv = cam_true.project((p0_drv[0], p0_drv[1], 0.0))
fake_tr = [{2: [foot_drv[0] - 40, foot_drv[1] - 220, foot_drv[0] + 40, foot_drv[1]]} for _ in range(90)]
fl_drv = {'pts': [[k, obs_drv[k][1], obs_drv[k][2], 5, 50] for k in range(len(obs_drv))]}
res_sh = b3.solve_clip_3d(cam_true, [fl_drv], bt0=2.0, bfps=60.0, track_frames=fake_tr, track_t0=2.0, track_fps=30.0, clip_len_s=1.0)
check(len(res_sh['shots']) == 1 and res_sh['shots'][0]['hitter'] == 2, f'3D shot attribution: {res_sh["shots"]}')
check(abs(res_sh['shots'][0]['speed_kmh'] - true_sp_drv) / true_sp_drv < 0.04, f'3D shot speed: {res_sh["shots"]}')

# 12. Integration: score_bridge._compute_hardest_shot takes ball3d/summary.json on an exact court & local_finish sets REPLAY_TRAIL
import json, tempfile
import score_bridge as sb
import local_finish as lf

with tempfile.TemporaryDirectory() as td:
    b3dir = os.path.join(td, 'ball3d')
    os.makedirs(b3dir)
    ball = [{'clip': 'c0', 't0': 3.0, 't1': 3.4, 'hitter': 1, 'speed_kmh': 96.4, 'reproj_px': 1.8, 'n_obs': 18, 'net_clear_m': 0.24},
            {'clip': 'c1', 't0': 9.0, 't1': 9.4, 'hitter': 2, 'speed_kmh': 132.0, 'reproj_px': 4.2, 'n_obs': 14}]  # rms > 3.0 rejected
    court = {'accuracy': 'exact', 'camera': cam_true.to_dict(), 'err_floor_at': [[0.0, 10.0], [0.0, 20.0]],
             'pieces': [{'t0': 0.0, 't1': 60.0, 'err_floor': [[[2.0, 2.0]] * 2] * 2}]}
    for name, doc in (('ball3d/summary.json', {'ok': True, 'shots': ball}), ('court.json', court),
                      ('ball3d/c0.json', {'camera': cam_true.to_dict(), 'arcs': [{'t0': 3.0, 't1': 3.4, 'p0': [5.0, 4.0, 1.0], 'p1': [5.0, 14.0, 0.8]}]})):
        with open(os.path.join(td, name), 'w') as fh:
            json.dump(doc, fh)
    mt_doc = {'names': {'1': 'PlayerOne', '2': 'PlayerTwo'}, 'team': {'1': 0, '2': 1}}
    hs = sb._compute_hardest_shot(td, match_doc=mt_doc)
    check(hs is not None and hs['source'] == 'ball3d' and hs['kmh'] == 96.4 and hs['who'] == 'PlayerOne' and hs['within_honesty_gate'],
          f'score_bridge ball3d hardest shot: {hs}')
    os.remove(os.path.join(td, 'court.json'))
    check(sb._compute_hardest_shot(td, match_doc=mt_doc) is None, 'no speed without an exact court')

env_v9 = lf.build_layout_env('/tmp/w', tall=True, replay_trail=True)
env_v8 = lf.build_layout_env('/tmp/w', tall=True, replay_trail=False)
check(env_v9.get('REPLAY_TRAIL') == '1' and 'REPLAY_TRAIL' not in env_v8, 'REPLAY_TRAIL env toggle')

# 13. Real tracks/cN.json (`players: {pid: {f, box, head}}`) expands cleanly with gap interpolation
real_tr = {
    't0': 10.0, 'fps': 29.97,
    'players': {
        '2': {'f': [4, 10], 'box': [[100.0, 200.0, 180.0, 400.0], [160.0, 200.0, 240.0, 400.0]], 'head': [[140.0, 210.0], [200.0, 210.0]]},
    },
}
exp_fr = b3._expand_track_frames(real_tr)
check(len(exp_fr) == 11 and 2 in exp_fr[7] and abs(exp_fr[7][2][0] - 130.0) < 1e-6 and 2 in exp_fr[0], f'expand real tracks: {exp_fr[7]}')

# 14. Under-net net-crossing arc (net_clear < -0.05m) MUST NEVER be marked b3d_verified or emitted as a verified shot!
p0_under = (5.0, 5.0, 0.35)
v0_under = (0.2, 16.0, 1.4)  # crosses Y=10 at Z ~ 0.31 m (well below 0.88 m net!)
obs_under = []
for k in range(28):
    tk = 5.0 + k / 60.0
    pt, _ = b3.propagate_state(p0_under, v0_under, k / 60.0)
    pr = cam_true.project(pt)
    obs_under.append((tk, pr[0], pr[1]))
arc_under = b3.fit_ballistic_arc(cam_true, obs_under)
check(arc_under is None or (not arc_under['b3d_verified']), f'under-net shot must never verify: {arc_under}')

# 15. Forward/backward 3D edge propagation lifts coverage_3d on a single partial open-air flight by >= +10%
fl_single = {'pts': [[k, obs_lob[k][1], obs_lob[k][2], 5, 50] for k in range(15, 38)]}
res_ext = b3.solve_clip_3d(cam_true, [fl_single], bt0=1.0, bfps=60.0, clip_len_s=1.2)
check(res_ext['metrics']['coverage_3d'] >= res_ext['metrics']['coverage_2d'] + 0.12 and res_ext['metrics']['bridges'] >= 1,
      f'3D arc edge propagation must lift coverage_3d >= +12%: {res_ext["metrics"]}')

# 16. Unlabelled far tracklets are expanded and false body-clutter 2D flights inside them are dropped
tr_u = {
    't0': 0.0, 'fps': 30.0,
    'players': {'1': {'f': [0, 20], 'box': [[200, 500, 320, 900], [200, 500, 320, 900]]}},
    'unlabelled': [{'id': -1, 'zone': 'far', 'f': [0, 20], 'box': [[760, 420, 825, 550], [760, 420, 825, 550]]}],
}
exp_u = b3._expand_track_frames(tr_u)
check(len(exp_u) == 21 and -1 in exp_u[10] and abs(exp_u[10][-1][0] - 760.0) < 1e-6, f'unlabelled expand failed: {exp_u[10]}')
fl_body_u = {'pts': [[k, 790.0 + (k % 3) * 4.0, 480.0, 4, 30] for k in range(10, 24)]}
res_u = b3.solve_clip_3d(cam_true, [fl_body_u], bt0=0.0, bfps=60.0, track_frames=exp_u, track_t0=0.0, track_fps=30.0)
check(len(res_u['flights_out']) == 0, f'false body flight inside unlabelled player must be dropped: {res_u["flights_out"]}')

# 17. SIM_VERSION=2: solve_bvp_ballistic lands on target endpoint within < 2 mm under gravity + quadratic drag
v0_bvp, v1_bvp, mz_bvp, sp_bvp, nc_bvp, miss_bvp = b3.solve_bvp_ballistic((2.5, 4.0, 1.2), (7.2, 16.5, 0.9), 0.72)
p_chk, _ = b3.propagate_state((2.5, 4.0, 1.2), v0_bvp, 0.72)
err_bvp = math.sqrt(sum((p_chk[i] - (7.2, 16.5, 0.9)[i]) ** 2 for i in range(3)))
check(err_bvp < 0.002 and miss_bvp < 0.002 and nc_bvp is not None and nc_bvp > 0.2, f'BVP shooting error={err_bvp:.5f}m nc={nc_bvp}')

# 18. SIM_VERSION=2: select_single_ball_arcs rejects overlapping false clutter flight and keeps the true single-ball chain
def _mk_obs_fl(p0, v0, t0, dur_s, bt0=0.0, bfps=60.0):
    pts = []
    n_f = max(8, int(round(dur_s * bfps)))
    for k in range(n_f):
        dt = k / bfps
        pt, _ = b3.propagate_state(p0, v0, dt)
        pr = cam_true.project(pt)
        if pr is not None:
            pts.append([int(round((t0 + dt - bt0) * bfps)), pr[0], pr[1], 10.0, 80.0])
    return {'pts': pts, 'travel': 300.0, 'body': 0.0}

# Build a real 2-shot rally: Shot 1 (t=1.0..1.55) -> gap (1.55..2.05) -> Shot 2 return (t=2.05..2.65)
# PLUS an overlapping false clutter flight on the opposite side of the court during t=1.15..1.45!
fl_r1 = _mk_obs_fl((2.2, 3.0, 1.1), (4.5, 16.0, 5.2), 1.0, 0.55)
p_end1, v_end1 = b3.propagate_state((2.2, 3.0, 1.1), (4.5, 16.0, 5.2), 0.55)
# Ball flies forward 0.25s to far player at t=1.80, player returns it, visible again at t=2.05
p_hit_far, _ = b3.propagate_state(p_end1, v_end1, 0.25)
v_ret = (-4.2, -14.5, 4.8)
p_vis2, v_vis2 = b3.propagate_state((p_hit_far[0], p_hit_far[1], 1.1), v_ret, 0.25)
fl_r2 = _mk_obs_fl(p_vis2, v_vis2, 2.05, 0.55)
# False clutter flight overlapping Shot 1 at wrong side (short, fewer obs)
fl_clutter = _mk_obs_fl((8.8, 17.5, 2.0), (-0.5, -1.5, 3.0), 1.18, 0.16)
res_sim = b3.solve_clip_3d(
    cam_true, [fl_r1, fl_clutter, fl_r2], bt0=0.0, bfps=60.0, play_t0=0.70, play_t1=2.95,
)
check(res_sim['sim_version'] == b3.SIM_VERSION and len(res_sim['continuous_arcs']) >= 3, f'sim_version/arcs: {res_sim["metrics"]}')
# Verify single-ball exclusivity: selected observed arcs never overlap in time!
obs_sel = [a for a in res_sim['continuous_arcs'] if a.get('source') == 'observed']
check(len(obs_sel) == 2 and obs_sel[0]['t1'] <= obs_sel[1]['t0'] + 1e-3, f'overlapping clutter must be rejected: {obs_sel}')

# 19. SIM_VERSION=2: continuous_arcs achieves >=99% continuity, <=5mm exact seams, and 0 out-of-bounds across [play_t0..play_t1]
sm = res_sim['sim_metrics']
ca = res_sim['continuous_arcs']
max_seam = max(
    math.sqrt(sum((ca[i + 1]['p0'][k] - ca[i]['p1'][k]) ** 2 for k in range(3)))
    for i in range(len(ca) - 1)
)
check(sm['continuity_pct'] >= 99.0 and max_seam <= 0.005 and sm['out_of_bounds_frames'] == 0 and sm['max_step_px'] <= 100.0,
      f'continuous 3D simulation must have >=99% continuity and <=5mm seams: sm={sm} max_seam={max_seam:.5f}')
# Querying evaluate_3d mid-gap (t=1.80, inside simulated player-strike bridge) returns a valid in-court 3D ball!
ev_gap = b3.evaluate_3d(ca, 1.80)
check(ev_gap is not None and b3._in_court_bounds(ev_gap['pos']), f'evaluate_3d mid-gap must return valid 3D position: {ev_gap}')

# 20. SIM_VERSION=3: Constrained court-box LM fits a noisy 5-frame 30fps far-court flat drive inside court bounds
p0_far = (3.0, 17.5, 1.15)
v0_far = (11.5, -1.2, 1.1)
obs_far30 = []
for k in range(5):
    tk = 4.0 + k / 30.0
    pt, _ = b3.propagate_state(p0_far, v0_far, k / 30.0)
    pr = cam_true.project(pt)
    obs_far30.append((tk, pr[0] + 0.9 * math.sin(k * 2.1), pr[1] + 0.9 * math.cos(k * 1.7)))
arc_far = b3.fit_ballistic_arc(cam_true, obs_far30, min_pts=4)
check(arc_far is not None and arc_far['reproj_px'] <= 3.5 and 0.0 <= arc_far['p0'][1] <= 20.6,
      f'30fps far-court constrained fit must succeed inside court: {arc_far}')

# 21. SIM_VERSION=3: Recursive splitter separates an unsplit 30fps far-court floor bounce + return into >=2 arcs
pts_far_bnc = []
p_fb0, v_fb0 = (2.5, 14.0, 1.25), (3.5, 5.0, -3.8)
for k in range(18):
    tk = 6.0 + k / 30.0
    pt, _, _ = b3.propagate_with_bounces(p_fb0, v_fb0, k / 30.0)
    pr = cam_true.project(pt)
    pts_far_bnc.append((tk, pr[0], pr[1]))
arcs_rec = b3._fit_flight_recursive(cam_true, pts_far_bnc, min_pts=4)
check(len(arcs_rec) >= 2 and all(a['reproj_px'] <= 4.5 for a in arcs_rec),
      f'30fps far-court bounce must recursively split into >=2 clean arcs: {arcs_rec}')

# 22. SIM_VERSION=3: Rejects behind-far-glass slow foliage and outside-right-fence stray balls
obs_fol = []
for k in range(8):
    tk = 8.0 + k / 30.0
    pt = (5.0 + 0.05 * k, 20.6, 3.2 - 0.02 * k)
    pr = cam_true.project(pt)
    obs_fol.append((tk, pr[0], pr[1]))
check(b3.fit_ballistic_arc(cam_true, obs_fol, min_pts=4) is None, 'slow foliage behind far glass must be rejected')

obs_out = []
for k in range(8):
    tk = 9.0 + k / 30.0
    pt = (13.8, 17.0, 1.2 + 0.1 * k)  # well outside X=10 right fence
    pr = cam_true.project(pt)
    if pr is not None:
        obs_out.append((tk, pr[0], pr[1]))
check(len(obs_out) < 4 or b3.fit_ballistic_arc(cam_true, obs_out, min_pts=4) is None, 'ball outside right fence must be rejected')

# 23. SIM_VERSION=4: Pass-2A refine_gaps_with_tracknet_raw rejects pure-loose shimmer, rescues >=2 strict v3_s peaks without polluting flights_out
fl_tn1 = _mk_obs_fl((2.2, 3.0, 1.1), (4.5, 16.0, 5.2), 1.0, 0.45, bt0=0.0, bfps=30.0)
fl_tn2 = _mk_obs_fl(p_vis2, v_vis2, 2.05, 0.45, bt0=0.0, bfps=30.0)
raw_v2_l = [[] for _ in range(90)]
raw_v3_s = [[] for _ in range(90)]
for k_f in range(44, 51):
    tk = k_f / 30.0
    pt, _ = b3.propagate_state((2.2, 3.0, 1.1), (4.5, 16.0, 5.2), tk - 1.0)
    pr = cam_true.project(pt)
    if pr is not None:
        raw_v2_l[k_f].append([pr[0], pr[1], 18.0, 12.0, 0.0])
        if k_f in (45, 47, 49):
            raw_v3_s[k_f].append([pr[0], pr[1], 72.0, 10.0, 0.0])
# 23a: Pure loose detections (0 strict) must NOT be rescued (blocks loose background shimmer)
tn_loose_only = {'t0': 0.0, 'fps': 30.0, 'v1_s': [[] for _ in range(90)], 'v1_l': [[] for _ in range(90)], 'v2_s': [[] for _ in range(90)], 'v2_l': raw_v2_l}
res_tn_loose = b3.solve_clip_3d(cam_true, [fl_tn1, fl_tn2], bt0=0.0, bfps=30.0, play_t0=0.85, play_t1=2.60, tracknet_raw=tn_loose_only)
check(res_tn_loose['metrics']['arcs_guided_tracknet'] == 0, f'pure-loose detections must be rejected: {res_tn_loose["metrics"]}')
# 23b: >=2 strict peaks (v3_s) + loose continuation rescues cleanly AND keeps flights_out free of b3d_guided_tracknet
tn_strict_doc = {'t0': 0.0, 'fps': 30.0, 'v1_s': [[] for _ in range(90)], 'v1_l': [[] for _ in range(90)], 'v2_s': [[] for _ in range(90)], 'v2_l': raw_v2_l, 'v3_s': raw_v3_s, 'v3_l': [[] for _ in range(90)]}
res_tn = b3.solve_clip_3d(cam_true, [fl_tn1, fl_tn2], bt0=0.0, bfps=30.0, play_t0=0.85, play_t1=2.60, tracknet_raw=tn_strict_doc)
check(res_tn['metrics']['arcs_guided_tracknet'] >= 1 and res_tn['sim_metrics']['guided_tracknet_pct'] > 0.0,
      f'TrackNet raw tube rescue must recover strict v3_s detections inside gap: {res_tn["metrics"]}')
check(not any(fl.get('b3d_guided_tracknet') or fl.get('b3d_guided_4k') for fl in res_tn['flights_out']),
      f'guided gap arcs must never pollute flights_out for tallfollow: {res_tn["flights_out"]}')

# 24. SIM_VERSION=4: Long 4.2s blind gap stays strictly under court canopy (<= 6.0m), tags sim_blind, & overlap-trim seam is <= 5mm
a_early = b3._make_sim_arc(1.0, 1.4, (2.5, 4.0, 1.1), (6.5, 14.0, 1.2), 'observed')
a_late = b3._make_sim_arc(5.6, 6.0, (7.0, 15.0, 1.0), (3.0, 5.0, 1.1), 'observed')
ca_long, _, sm_long = b3.simulate_rally_3d(cam_true, [a_early, a_late], play_t0=0.8, play_t1=6.2, fps=60.0)
check(sm_long['max_sim_z_m'] <= b3.MAX_SIM_LOB_Z_M and sm_long['max_seam_m'] <= 0.005 and sm_long['continuity_pct'] >= 99.0,
      f'long blind gap must stay under canopy with <=5mm seams: {sm_long}')
check(sm_long['sim_blind_pct'] > 50.0 and any(a.get('source') == 'sim_blind' and a.get('sim_confident') is False for a in ca_long),
      f'4.2s blind gap must be tagged sim_blind (sim_confident=False): {sm_long}')
# Short 0.45s physically consistent strike bridge is tagged sim_confident=True (sim_tight_pct > 20, sim_blind_pct == 0)
a_short1 = b3._make_sim_arc(1.0, 1.5, (2.5, 5.0, 1.1), (6.0, 13.5, 1.3), 'observed')
p_s_hit, _ = b3.propagate_state(a_short1['p1'], a_short1['v1'], 0.225)
p_s_out, _ = b3.propagate_state((p_s_hit[0], p_s_hit[1], 1.1), (-4.0, -14.0, 3.5), 0.225)
p_s_end, _ = b3.propagate_state((p_s_hit[0], p_s_hit[1], 1.1), (-4.0, -14.0, 3.5), 0.775)
a_short2 = b3._make_sim_arc(1.95, 2.5, p_s_out, p_s_end, 'observed')
ca_short, _, sm_short = b3.simulate_rally_3d(cam_true, [a_short1, a_short2], play_t0=1.0, play_t1=2.5, fps=60.0)
check(sm_short['sim_tight_pct'] > 20.0 and sm_short['sim_blind_pct'] == 0.0 and sm_short['confident_pct'] >= 99.0,
      f'short 0.45s bridge must be sim_confident=True: {sm_short}')

# 25. SIM_VERSION=4: 2D screen-space gated DP keeps consecutive real arcs despite 3.2 m monocular far-court depth offset
a_d1 = b3._make_sim_arc(1.0, 1.4, (3.0, 14.0, 1.4), (5.0, 16.5, 1.8), 'observed')
# Build a_d2 starting at almost the exact same 2D pixel along the ray, but shifted +3.2m in 3D depth!
p_ray0 = a_d1['p1']
ray_dir = [p_ray0[k] - cam_true.C[k] for k in range(3)]
rn = math.sqrt(sum(c * c for c in ray_dir))
p_depth_shift = tuple(p_ray0[k] + 3.2 * ray_dir[k] / rn for k in range(3))
a_d2 = b3._make_sim_arc(1.42, 1.85, p_depth_shift, (6.5, 11.0, 1.2), 'observed')
sel_depth = b3.select_single_ball_arcs(cam_true, [a_d1, a_d2], play_t0=1.0, play_t1=1.85)
check(len(sel_depth) == 2, f'2D-gated DP must keep both real arcs despite 3.2m monocular depth shift: {len(sel_depth)}')

# Two adjacent arcs with 0.0s time gap and 0.16m spatial mismatch must splice cleanly to <= 5mm seam
a_t1 = b3._make_sim_arc(1.0, 1.5, (2.5, 4.0, 1.1), (6.0, 12.0, 1.2), 'observed')
a_t2 = b3._make_sim_arc(1.5, 2.0, (6.16, 12.0, 1.2), (3.0, 5.0, 1.1), 'observed')
_, _, sm_seam = b3.simulate_rally_3d(cam_true, [a_t1, a_t2], play_t0=1.0, play_t1=2.0, fps=60.0)
check(sm_seam['max_seam_m'] <= 0.005, f'overlap-trimmed spatial step must splice to <=5mm: {sm_seam}')

# 26. SIM_VERSION=5: 0.10s gap with 6m monocular depth jump (AH111 c1/c4/c5 teleport repro) re-anchors smoothly with ZERO teleport!
a_tp1 = b3._make_sim_arc(1.0, 1.5, (4.5, 11.0, 1.4), (5.9, 14.5, 1.1), 'observed')
# Shift a_tp2 6m closer along camera ray at almost identical 2D pixel!
p_tp_ray = a_tp1['p1']
r_tp = [p_tp_ray[k] - cam_true.C[k] for k in range(3)]
rn_tp = math.sqrt(sum(c * c for c in r_tp))
p_tp2_0 = tuple(p_tp_ray[k] - 5.5 * r_tp[k] / rn_tp for k in range(3))
a_tp2 = b3._make_sim_arc(1.60, 2.0, p_tp2_0, (5.2, 6.0, 1.0), 'observed')
ca_tp, _, sm_tp = b3.simulate_rally_3d(cam_true, [a_tp1, a_tp2], play_t0=1.0, play_t1=2.0, fps=60.0)
check(sm_tp['max_step_px'] <= 120.0 and sm_tp['max_seam_m'] <= 0.005 and max(a['speed_kmh'] for a in ca_tp) <= 220.0,
      f'0.10s gap with 5.5m depth mismatch must re-anchor with zero teleport: sm={sm_tp} speeds={[a["speed_kmh"] for a in ca_tp]}')

# 27. SIM_VERSION=5: evaluate_arc_2d snaps observed arc with Magnus spin offset back within <=3 px of observed 2D ball
arc_spin = b3._make_sim_arc(1.0, 1.5, (2.5, 5.0, 1.2), (6.5, 15.0, 1.3), 'observed')
obs_spin = []
for k_s in range(16):
    tk = 1.0 + k_s / 30.0
    pr = cam_true.project(b3.evaluate_arc(arc_spin, tk)['pos'])
    # Inject smooth +12px lateral Magnus spin curve
    obs_spin.append([round(tk, 4), round(pr[0] + 12.0, 2), round(pr[1] - 6.0, 2)])
arc_spin['obs_uv'] = obs_spin
uv_mid_3d = cam_true.project(b3.evaluate_arc(arc_spin, 1.25)['pos'])
uv_mid_2d = b3.evaluate_arc_2d(cam_true, arc_spin, 1.25)
check(abs((uv_mid_2d[0] - uv_mid_3d[0]) - 12.0) < 1.5 and abs((uv_mid_2d[1] - uv_mid_3d[1]) + 6.0) < 1.5,
      f'evaluate_arc_2d must overlay smooth spin offset: 3d={uv_mid_3d} 2d={uv_mid_2d}')

# 28. SIM_VERSION=5: extend_tail_to extends continuous_arcs without diluting [play_t0..play_t1] real_pct
ca_ext, _, sm_ext = b3.simulate_rally_3d(cam_true, [a_t1, a_t2], play_t0=1.0, play_t1=2.0, extend_tail_to=3.5, fps=60.0)
check(ca_ext[-1]['t1'] >= 3.45 and sm_ext['real_pct'] >= 90.0, f'extend_tail_to must not dilute play window real_pct: t1={ca_ext[-1]["t1"]} sm={sm_ext}')

# 29. SIM_VERSION=6 (AH112 regression): 0.60s observed arc with 5.5m depth mismatch across 0.10s gap MUST keep median obs_uv residual <= 6.0 px!
a_ra1 = b3._make_sim_arc(1.0, 1.5, (4.5, 11.0, 1.4), (5.9, 14.5, 1.1), 'observed')
a_ra2 = b3._make_sim_arc(1.60, 2.20, p_tp2_0, (5.2, 6.0, 1.0), 'observed')
a_ra2['obs_uv'] = [
    [round(1.60 + k_r / 30.0, 4), round(cam_true.project(b3.evaluate_arc(a_ra2, 1.60 + k_r / 30.0)['pos'])[0], 2),
     round(cam_true.project(b3.evaluate_arc(a_ra2, 1.60 + k_r / 30.0)['pos'])[1], 2)]
    for k_r in range(19)
]
ca_ra, _, sm_ra = b3.simulate_rally_3d(cam_true, [a_ra1, a_ra2], play_t0=1.0, play_t1=2.20, fps=60.0)
obs_ra_arcs = [a for a in ca_ra if a.get('obs_uv')]
check(len(obs_ra_arcs) == 1, f'expected 1 observed arc with obs_uv: {len(obs_ra_arcs)}')
med_ra, max_ra = b3._arc_obs_median_err_px(cam_true, obs_ra_arcs[0])
check(med_ra is not None and med_ra <= 6.0 and sm_ra['max_step_px'] <= 120.0,
      f're-anchored observed arc MUST preserve obs_uv (med<=6px) & zero teleport: med={med_ra} max={max_ra} sm={sm_ra}')

# 30. SIM_VERSION=6: refine_gaps_with_tracknet_raw rescues WASB loose peaks (>=24.0) at anchored edge of a 2.0s gap without using sim_blind
a_e1 = b3._make_sim_arc(1.0, 1.5, (3.0, 4.0, 1.2), (5.5, 11.0, 1.6), 'observed')
a_e2 = b3._make_sim_arc(3.5, 4.0, (4.5, 15.0, 1.3), (3.0, 6.0, 1.1), 'observed')
ca_edge, _, _ = b3.simulate_rally_3d(cam_true, [a_e1, a_e2], play_t0=1.0, play_t1=4.0, fps=60.0)
# Place 6 WASB loose detections (score 28.0) along forward extrapolation of a_e1 right into the 2.0s gap (t=1.53..1.70)
n_ef = 150
w1_l_edge = [[] for _ in range(n_ef)]
for fi_e in range(46, 53):
    t_e = fi_e / 30.0
    pf_e, _, _ = b3.propagate_with_bounces(a_e1['p1'], a_e1['v1'], t_e - float(a_e1['t1']))
    pr_e = cam_true.project(pf_e)
    if pr_e is not None:
        w1_l_edge[fi_e] = [[round(pr_e[0], 2), round(pr_e[1], 2), 28.0]]
wasb_edge_doc = {'backend': 'wasb_tracknet_ensemble', 't0': 0.0, 'fps': 30.0, 'v1_s': [[] for _ in range(n_ef)], 'v1_l': w1_l_edge}
res_edge_arcs, _ = b3.refine_gaps_with_tracknet_raw(cam_true, ca_edge, wasb_edge_doc, bt0=0.0, bfps=30.0)
check(len(res_edge_arcs) >= 1 and res_edge_arcs[0]['source'] == 'guided_tracknet',
      f'Pass-2A must rescue WASB loose >=24 peaks at edge of 2.0s gap: {res_edge_arcs}')

# 31. SIM_VERSION=7 (AH114 regression): touching arcs with 6m depth step NEVER produce a sim_confident=True arc > 175 km/h!
a_tch1 = b3._make_sim_arc(1.0, 1.50, (3.5, 6.0, 1.2), (5.5, 14.5, 1.4), 'observed')
a_tch2 = b3._make_sim_arc(1.50, 2.0, (5.5, 8.5, 1.2), (3.0, 4.0, 1.1), 'observed')
ca_tch, _, _ = b3.simulate_rally_3d(cam_true, [a_tch1, a_tch2], play_t0=1.0, play_t1=2.0, fps=60.0)
bad_fast = [a for a in ca_tch if str(a.get('source') or '').startswith('sim_') and bool(a.get('sim_confident')) and float(a.get('speed_kmh') or 0.0) > b3.MAX_SPEED_KMH]
check(len(bad_fast) == 0, f'NO sim_confident arc may ever exceed 175 km/h (AH114 25-arc seam bug): {bad_fast}')

# 32. SIM_VERSION=7 (AH114 regression): WASB+TN ensemble Pass-2A rejects TN-only rescues with ZERO WASB support
tn_only_edge = {'backend': 'wasb_tracknet_ensemble', 't0': 0.0, 'fps': 30.0, 'v1_s': [[] for _ in range(n_ef)], 'v1_l': [[] for _ in range(n_ef)], 'v3_s': w1_l_edge}
res_tn_only, _ = b3.refine_gaps_with_tracknet_raw(cam_true, ca_edge, tn_only_edge, bt0=0.0, bfps=30.0)
check(len(res_tn_only) == 0, f'WASB+TN ensemble Pass-2A must reject 0/0 WASB TN-only chain: {res_tn_only}')

# 33. SIM_VERSION=10 (AH117 regression): slow (<22 km/h) parked bounce & >0.70s bounce NEVER tag sim_confident=True
a_sl1 = b3._make_sim_arc(1.0, 1.30, (4.0, 8.0, 0.25), (4.15, 8.15, 0.08), 'observed')
a_sl2 = b3._make_sim_arc(1.85, 2.15, (4.30, 8.30, 0.08), (4.45, 8.45, 0.25), 'observed')
b_sl_arcs, _ = b3._bridge_gap_physics(cam_true, a_sl1, a_sl2)
check(all(not bool(x.get('sim_confident')) for x in b_sl_arcs), f'slow <22 km/h bounce must be sim_blind: {b_sl_arcs}')
a_lg1 = b3._make_sim_arc(1.0, 1.30, (2.0, 5.0, 1.8), (4.0, 10.0, 0.6), 'observed')
a_lg2 = b3._make_sim_arc(2.25, 2.55, (7.0, 16.0, 1.2), (8.0, 18.0, 1.5), 'observed')
b_lg_arcs, _ = b3._bridge_gap_physics(cam_true, a_lg1, a_lg2)
bad_lg = [x for x in b_lg_arcs if x.get('source') == 'sim_bounce' and bool(x.get('sim_confident'))]
check(len(bad_lg) == 0, f'long >0.85s bounce must NEVER be sim_confident: {bad_lg}')

# 34. SIM_VERSION=11 (AH118 regression): ball_3d has sys imported & ensure_ball3d_for_points syncs c2 tail from fresh ball4k!
check(hasattr(b3, 'sys'), 'ball_3d must import sys for tail-sync')
try:
    import numpy as _np_b3
except ImportError:
    _np_b3 = None
if _np_b3 is not None:
    import json as _json_b3
    import tempfile as _tmp_b3
    with _tmp_b3.TemporaryDirectory() as td_b3:
        mdir_b3 = os.path.join(td_b3, 'match')
        os.makedirs(os.path.join(mdir_b3, 'ball3d'), exist_ok=True)
        os.makedirs(os.path.join(mdir_b3, 'ball4k'), exist_ok=True)
        with open(os.path.join(mdir_b3, 'court.json'), 'w') as _fh:
            _json_b3.dump({'camera': cam_true.to_dict()}, _fh)
        with open(os.path.join(mdir_b3, 'stretches.json'), 'w') as _fh:
            _json_b3.dump({'stretches': [[0, 10], [10, 20], [75.0, 108.0]]}, _fh)
        fl_st = [{'pts': [[30, 500.0, 500.0, 5, 50], [40, 750.0, 500.0, 5, 50], [50, 900.0, 500.0, 5, 50], [60, 1050.0, 500.0, 5, 50]], 'body': 0.0}]
        # Fresh ball4k has a real cross-court flight ending at 105.32
        fl_fr = [{'pts': [[int(round((104.80 - 75.0) * 30)) + k, 420.0 + 35.0 * k, 520.0, 5, 50] for k in range(16)], 'body': 0.0}]
        _np_b3.savez_compressed(os.path.join(mdir_b3, 'ball3d', 'c2.npz'), t0=75.0, fps=30.0, flights=_json_b3.dumps(fl_st))
        _np_b3.savez_compressed(os.path.join(mdir_b3, 'ball4k', 'c2.npz'), t0=75.0, fps=30.0, flights=_json_b3.dumps(fl_fr))
        pts_b3 = {'points': [{'id': 'c2', 'serve_t': 79.9, 'last_t': 101.83, 'dead_t': 101.83, 'end': 105.33}]}
        b3.ensure_ball3d_for_points(td_b3, pts_b3, force=True)
        c2_doc = _json_b3.load(open(os.path.join(mdir_b3, 'ball3d', 'c2.json')))
        check(float(c2_doc.get('play_t1') or 0.0) >= 106.0, f'ensure_ball3d_for_points must sync c2 play_t1 >= 106.0 from ball4k: {c2_doc.get("play_t1")}')

# 34b. The court file (court_file.py): each clip gets the camera of its own film time, a clip where the phone moved has
#      no camera, a coarse court gives no 3D ball and no speed, and an old file is solved as before.
if _np_b3 is not None:
    def _run_court(court, points, film=None, stretches=None, listing=None):
        with _tmp_b3.TemporaryDirectory() as td:
            mdir = os.path.join(td, 'match')
            os.makedirs(os.path.join(mdir, 'ball3d'))
            os.makedirs(os.path.join(mdir, 'ball4k'))
            with open(os.path.join(mdir, 'court.json'), 'w') as fh:
                _json_b3.dump(court, fh)
            with open(os.path.join(mdir, 'ball3d', 'summary.json'), 'w') as fh:
                _json_b3.dump({'ok': True, 'shots': [{'speed_kmh': 160.0}]}, fh)
            for path, doc in ((os.path.join(td, 'film.json'), film), (os.path.join(mdir, 'stretches.json'), stretches)):
                if doc is not None:
                    with open(path, 'w') as fh:
                        _json_b3.dump(doc, fh)
            for p in points:       # the 3D ball of an earlier run
                for ext in ('json', 'npz'):
                    with open(os.path.join(mdir, 'ball3d', f"{p['id']}.{ext}"), 'w') as fh:
                        fh.write('{"sim_version": 1}')
            for p in points:
                fl = [{'pts': [[30 + k, 420.0 + 35.0 * k, 520.0, 5, 50] for k in range(16)], 'body': 0.0}]
                _np_b3.savez_compressed(os.path.join(mdir, 'ball4k', p['id'] + '.npz'), t0=p['serve_t'], fps=30.0, flights=_json_b3.dumps(fl))
            rep = b3.ensure_ball3d_for_points(td, {'points': points})
            if listing is not None:
                listing[:] = sorted(os.listdir(os.path.join(mdir, 'ball3d')))
            docs = {p['id']: _json_b3.load(open(os.path.join(mdir, 'ball3d', p['id'] + '.json'))) for p in points
                    if os.path.isfile(os.path.join(mdir, 'ball3d', p['id'] + '.json'))}
            return rep, docs, _json_b3.load(open(os.path.join(mdir, 'ball3d', 'summary.json')))

    _pt = lambda i, t: {'id': i, 'serve_t': t, 'last_t': t + 5.0, 'dead_t': t + 5.0, 'end': t + 8.0}
    _pts = [_pt('c1', 100.0), _pt('c2', 1495.0), _pt('c3', 2000.0), _pt('c4', 3100.0)]
    _blk = lambda a, b, d, n: {'t0': a, 't1': b, 't': (a + b) / 2.0, 'ypr_delta': d, 'n': 9, 'piece': n}
    _drift = {'accuracy': 'exact', 'accuracy_px': 1.3, 'camera': cam_true.to_dict(), 'usable_s': [0.0, 3000.0],
              'drift': [_blk(0.0, 1499.0, [0.0, 0.0, 0.0], 0), _blk(1501.0, 3000.0, [0.5, -0.3, 0.4], 1)]}
    _ls = []
    _rep, _docs, _ = _run_court(_drift, _pts, listing=_ls)
    check(_ls == ['c1.json', 'c1.npz', 'c3.json', 'c3.npz', 'summary.json'], f'no 3D ball of an earlier run stays for a skipped clip: {_ls}')
    check(sorted(_docs) == ['c1', 'c3'] and sorted(_rep['no_camera']) == ['c2', 'c4'], f'no camera over a knock or past usable_s: {_rep}')
    _y0 = cam_true.to_dict()['ypr']
    check(_docs['c1']['camera']['ypr'] == _y0, _docs['c1']['camera'])
    check(max(abs(a - b - d) for a, b, d in zip(_docs['c3']['camera']['ypr'], _y0, (0.5, -0.3, 0.4))) < 1e-3, _docs['c3']['camera'])
    _rep, _docs, _sum = _run_court({'accuracy': 'coarse', 'accuracy_px': 40.0, 'confidence': 0.3, 'camera': cam_true.to_dict()}, _pts, listing=_ls)
    check(_ls == ['summary.json'], f'nothing of an earlier run stays beside a coarse court: {_ls}')
    check(_rep['ok'] is False and _rep['reason'] == 'coarse_court' and not _docs, f'a coarse court gives no 3D ball: {_rep}')
    check(_sum['ok'] is False and not _sum.get('shots'), f'no speed of an earlier run stays: {_sum}')
    _rep, _docs, _ = _run_court({'camera': cam_true.to_dict()}, _pts)          # a file of before 23 December 2026
    check(_rep['ok'] and len(_docs) == 4 and all(d['camera'] == cam_true.to_dict() for d in _docs.values()) and 'no_camera' not in _rep, _rep)

    # 34b'. A whole-film reel folder: the points count in clip time (the clock of proxy.mp4), the court in film time.
    #       film.json, stretches.json and points.json: the first two clips of a real folder (m6s1-v7).
    _film = {'clips': [[2698.87, 2722.327], [2850.28, 2880.277]]}
    _str = {'stretches': [[0.0, 23.457], [23.457, 53.453]], 'fps': 59.94005994005994, 'scale': 2}
    _real = [{'id': 'c0', 'start_t': 2.0, 'serve_t': 3.5, 'last_t': 17.23, 'dead_t': 17.98, 'end': 22.98},
             {'id': 'c1', 'start_t': 25.46, 'serve_t': 26.96, 'last_t': 47.23, 'dead_t': 47.98, 'end': 52.98}]
    _late = dict(_drift, usable_s=[705.0, 4430.0], drift=[_blk(705.0, 2799.0, [0.1, 0.0, 0.0], 0), _blk(2801.0, 4430.0, [0.5, -0.3, 0.4], 1)])
    _both = dict(_late, usable_s=[0.0, 4430.0], drift=[_blk(0.0, 700.0, [9.0, 9.0, 9.0], 0)] + [dict(b, piece=b['piece'] + 1) for b in _late['drift']])
    for _court in (_late, _both):     # the usable time misses 0 to 53 s, or holds it with another camera
        _rep, _docs, _ = _run_court(_court, _real, _film, _str)
        check(sorted(_docs) == ['c0', 'c1'] and not _rep['no_camera'], f'both clips have a camera: {_rep}')
        for _cid, _d in (('c0', (0.1, 0.0, 0.0)), ('c1', (0.5, -0.3, 0.4))):
            check(max(abs(a - b - d) for a, b, d in zip(_docs[_cid]['camera']['ypr'], _y0, _d)) < 1e-3, f'{_cid}: the camera of its film time: {_docs[_cid]["camera"]}')
    _rep, _docs, _ = _run_court(_both, _real, None, _str)
    check(not _docs and sorted(_rep['no_camera']) == ['c0', 'c1'], f'clip time without film.json is not read as film time: {_rep}')

# 34c. A second bend term (k2) goes the way of k1; without it nothing changes
_ck2 = b3.Camera3D(1120.0, (5.0, -0.8, 2.55), (0.02, 0.2, 0.0), k1=-0.05, k2=0.01)
_uv = _ck2.project((1.0, 6.0, 0.4))
_bk = _ck2.intersect_z(_uv[0], _uv[1], 0.4)
check(abs(_bk[0] - 1.0) < 1e-4 and abs(_bk[1] - 6.0) < 1e-4, _bk)
check(b3.camera_from_court_json({'camera': _ck2.to_dict()})[0].k2 == 0.01 and 'k2' not in cam_true.to_dict(), 'k2 is kept, and written only when there is one')

# 35. SIM_VERSION=13 (AH129): _bridge_multi_legs anchors strike knots onto real audio hits_s inside long blind gaps
_ml_arcs, _ml_evs = b3._bridge_multi_legs(
    cam_true, 1.0, (2.5, 4.0, 1.1), 3.4, (7.0, 15.0, 1.1), b3.DRAG_K,
    hits_s=[0.5, 1.85, 2.65, 4.0],
)
_ml_strike_ts = [round(e['t'], 2) for e in _ml_evs if e.get('kind') == 'sim_multi_strike']
check(_ml_strike_ts == [1.85, 2.65], f'_bridge_multi_legs must snap strike knots to audio hits_s: {_ml_strike_ts}')
check(len(_ml_arcs) >= 3 and max(float(a['max_z_m']) for a in _ml_arcs) <= 5.8, f'hit-anchored multi-leg must stay canopy-safe: {_ml_arcs}')
for _i in range(len(_ml_arcs) - 1):
    _dm = math.sqrt(sum((_ml_arcs[_i + 1]['p0'][k] - _ml_arcs[_i]['p1'][k]) ** 2 for k in range(3)))
    check(_dm < 0.005, f'hit-anchored multi-leg seam must be exact: {_dm}')

print(f'ok {CHECKS} checks')

