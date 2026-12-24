"""Unit tests for scripts/highlights/reel_qa.py (pure stdlib, runs in CI).

Reproduces every single one of the 9 v8e defects (coverage blindness, off-screen ball,
corner abandonment, false ball inside player body/racket/skirt/head, off-screen far server,
mid-rally/loser/low-confidence slow-mo replay, backlit sunlit far-court glare, black flash +
audio cliff at stats_card + abrupt audio ending, plus placeholder names / score mismatch /
duplicate stats) and verifies that reel_qa rejects every single one while passing a clean v8f reel.

usage: python3 -I scripts/highlights/test_reel_qa.py
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import local_finish as lf
import reel_qa as qa

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


# 1. Coverage gate catches 1080p ball blindness (v8e c0=23%, c5=19%) and long >3.0s blind gaps.
blind_ball = [960.0 if (k % 4 == 0) else None for k in range(300)]
r_cov_bad = qa.check_ball_coverage(blind_ball, 0, 300, fps=30.0)
check(not r_cov_bad['ok'] and any('coverage' in f for f in r_cov_bad['failures']), r_cov_bad)

gap_ball = [960.0] * 100 + [None] * 100 + [960.0] * 100  # 3.33s blind gap (> 3.0s)
r_gap_bad = qa.check_ball_coverage(gap_ball, 0, 300, fps=30.0)
check(not r_gap_bad['ok'] and any('blind ball gap' in f for f in r_gap_bad['failures']), r_gap_bad)

good_ball = [960.0 if (k % 10 != 0) else None for k in range(300)]
r_cov_ok = qa.check_ball_coverage(good_ball, 0, 300, fps=30.0)
check(r_cov_ok['ok'] and r_cov_ok['coverage'] >= 0.89, r_cov_ok)

# 2. Containment gate catches off-screen ball (01:26, 02:29) and corner abandonment (00:19).
# Off-screen ball on left
vx_mid = [555.0] * 120
ball_off = [960.0] * 40 + [480.0] * 10 + [960.0] * 70  # 10 frames 75px outside left edge of [555, 1365]
r_off = qa.check_ball_containment(vx_mid, ball_off, 0, 120, fps=30.0, view=810.0)
check(not r_off['ok'] and r_off['max_out_streak'] == 10, r_off)

# Corner abandonment (v8e c0 00:19): ball flies left into corner (x=350 -> 180) then vanishes for 2s while crop pans right to 820!
ball_c0 = [900.0 - 15.0 * k for k in range(48)] + [None] * 60 + [260.0 + 10.0 * k for k in range(30)]
vx_abandon = [max(0.0, min(1110.0, b - 405.0)) for b in ball_c0[:48]]
vx_abandon += [min(850.0, 20.0 + 18.0 * k) for k in range(60)]
vx_abandon += [max(0.0, b - 405.0) for b in ball_c0[108:]]
r_ab = qa.check_ball_containment(vx_abandon, ball_c0, 0, len(ball_c0), fps=30.0, view=810.0)
check(not r_ab['ok'] and len(r_ab['corner_abandons']) >= 1 and r_ab['corner_abandons'][0]['side'] == 'left', r_ab)

# Holding the left corner cleanly passes containment + corner check
vx_hold = [max(0.0, min(1110.0, b - 405.0)) for b in ball_c0[:48]] + [0.0] * 60 + [max(0.0, b - 405.0) for b in ball_c0[108:]]
r_hold = qa.check_ball_containment(vx_hold, ball_c0, 0, len(ball_c0), fps=30.0, view=810.0)
check(r_hold['ok'] and not r_hold['corner_abandons'], r_hold)

# 3. Body-overlap false-ball detector catches flights riding on wrists, skirts, rackets, heads (v8e 01:23, 01:37, 01:50, 02:29).
tr_frames = [{0: [1550, 700, 1720, 1080], 1: [380, 750, 540, 1100]} for _ in range(60)]
false_racket_flight = {
    'pts': [[10 + k, 448.0 - 7.0 * k, 890.0 + 5.0 * k] for k in range(10)],  # inside P1's box (01:37 bug)
}
real_air_flight = {
    'pts': [[25 + k, 1300.0 - 40.0 * k, 650.0 - 15.0 * k] for k in range(10)],  # crossing open court air
}
r_body_bad = qa.check_false_ball_body_overlap([false_racket_flight, real_air_flight], tr_frames, 0.0, 0.0, fps=30.0, bfps=30.0)
check(not r_body_bad['ok'] and len(r_body_bad['bad_flights']) == 1 and r_body_bad['bad_flights'][0]['flight_index'] == 0, r_body_bad)
r_body_ok = qa.check_false_ball_body_overlap([real_air_flight], tr_frames, 0.0, 0.0, fps=30.0, bfps=30.0)
check(r_body_ok['ok'] and len(r_body_ok['bad_flights']) == 0, r_body_ok)

# 4. Server framing gate catches off-screen far server (01:23) and edge-jammed far server (01:50).
players_c3 = [
    {'id': 0, 'x': 1648.0, 'y': 1060.0, 'far': False, 'wrist_spd': 0.02},
    {'id': 1, 'x': 712.0, 'y': 677.0, 'far': False, 'wrist_spd': 0.01},
    {'id': 2, 'x': 760.0, 'y': 420.0, 'far': True, 'wrist_spd': 0.12},
    {'id': 3, 'x': 1080.0, 'y': 430.0, 'far': True, 'wrist_spd': 0.02},
]
# v8e bug: Start VX=1110 puts far server P2 (x=760) completely off screen!
r_srv_bad = qa.check_server_framing([1110.0] * 40, 30, players_c3, ball_launch_xy=(770.0, 410.0), view=810.0)
check(not r_srv_bad['ok'] and r_srv_bad['server_id'] == 2 and 'OFF SCREEN' in r_srv_bad['failures'][0], r_srv_bad)

# v8e c4 bug: server at x=1040, Start VX=1021 -> only 19 px inside left edge (< 100 px margin)!
players_c4 = [
    {'id': 2, 'x': 1626.0, 'y': 1095.0, 'far': False, 'wrist_spd': 0.01},
    {'id': 0, 'x': 1040.0, 'y': 430.0, 'far': True, 'wrist_spd': 0.14},
]
r_srv_edge = qa.check_server_framing([1021.0] * 40, 30, players_c4, ball_launch_xy=(1045.0, 425.0), view=810.0)
check(not r_srv_edge['ok'] and 'too close to edge' in r_srv_edge['failures'][0], r_srv_edge)

# Properly centered on far server passes!
r_srv_ok = qa.check_server_framing([635.0] * 40, 30, players_c4, ball_launch_xy=(1045.0, 425.0), view=810.0)
check(r_srv_ok['ok'] and r_srv_ok['server_id'] == 0 and r_srv_ok['min_margin_px'] >= 400.0, r_srv_ok)

# 5. Replay merit gate catches mid-rally (00:51), losing team, and low-confidence winners.
team_of = {0: 0, 1: 0, 2: 1, 3: 1}
# v8e c1 replay1 bug: mid-rally shot 11.7s before last_t + low winner confidence 0.668
pt_c1_bad = {
    'start_t': 53.29, 'serve_t': 54.49, 'last_t': 72.21, 'dead_t': 72.71, 'end': 75.31,
    'won': 0, 'won_confidence': 0.668,
    'replay': {'who': 0, 't': 60.53, 'before': 1.05, 'after': 1.15},
}
r_rep_bad = qa.check_replay_merit(pt_c1_bad, team_of)
check(not r_rep_bad['ok'] and len(r_rep_bad['failures']) >= 2, r_rep_bad)

# Losing team finishing shot rejected!
pt_loser = {
    'start_t': 13.18, 'serve_t': 14.38, 'last_t': 30.75, 'dead_t': 31.50, 'end': 35.00,
    'won': 1, 'won_confidence': 0.95,
    'replay': {'who': 0, 't': 30.50, 'before': 1.05, 'after': 1.15},
}
r_rep_lose = qa.check_replay_merit(pt_loser, team_of)
check(not r_rep_lose['ok'] and any('losing team' in f for f in r_rep_lose['failures']), r_rep_lose)

# Winning-team near-court finishing shot (c0 30.83 by P2, Team 1 won) passes!
pt_win_ok = {
    'start_t': 13.18, 'serve_t': 14.38, 'last_t': 30.75, 'dead_t': 31.50, 'end': 35.00,
    'won': 1, 'won_confidence': 0.92,
    'replay': {'who': 2, 't': 30.60, 'before': 1.05, 'after': 1.15},
}
r_rep_ok = qa.check_replay_merit(pt_win_ok, team_of)
check(r_rep_ok['ok'] and r_rep_ok['is_finishing'], r_rep_ok)

# 6. Exposure gate catches backlit sunlit glare (AH68 measured far_p90=213 vs near_p90=137 -> delta +76 > +55).
r_exp_glare = qa.check_exposure_samples(
    far_stats={'p50': 141, 'p90': 213, 'clip_frac': 0.003},
    near_stats={'p05': 53, 'p50': 107, 'p90': 137},
)
check(not r_exp_glare['ok'] and any('backlit far-court glare' in f for f in r_exp_glare['failures']), r_exp_glare)

# Graduated-ND balanced frame passes cleanly!
r_exp_ok = qa.check_exposure_samples(
    far_stats={'p50': 115, 'p90': 175, 'clip_frac': 0.001},
    near_stats={'p05': 50, 'p50': 106, 'p90': 137},
)
check(r_exp_ok['ok'], r_exp_ok)

# 7. Ending & audio continuity gate catches v8e 02:41 black flashes, -9dB audio cliff, stats_card beat drop, and loud tail.
segs_v8e = [
    {'name': 'versus', 'kind': 'file', 'dur': 6.5},
    {'name': 'point5', 'kind': 'clip', 'dur': 26.5},
    {'name': 'card', 'kind': 'stats_card', 'dur': 5.87},
    {'name': 'outro', 'kind': 'card', 'dur': 5.0},
]
r_end_bad = qa.check_ending_and_audio(
    segs_v8e,
    music_report={'music_starts_s': 5.9, 'stats_card_beat_min': 0.0},
    tail_rms_dbfs=-22.0,
    last_clip_after_dead_s=3.5,
    video_dur_s=171.30,
    audio_dur_s=171.30,
    black_flashes=[{'at_s': 160.5, 'at_mmss': '02:40', 'dur_s': 0.17}],
    transition_audio_drop_db=8.9,
)
check(not r_end_bad['ok'] and len(r_end_bad['failures']) == 4, r_end_bad)

r_end_ok = qa.check_ending_and_audio(
    segs_v8e,
    music_report={'music_starts_s': 5.9, 'stats_card_beat_min': 1.0},
    tail_rms_dbfs=-42.0,
    last_clip_after_dead_s=3.5,
    video_dur_s=171.30,
    audio_dur_s=171.30,
    other_layout_dur_s=171.30,
    black_flashes=[],
    transition_audio_drop_db=2.1,
)
check(r_end_ok['ok'], r_end_ok)

# 8. Integrity gate catches placeholder names, duplicate stats, single-team monopoly, score mismatch, and non-yuv420p.
r_int_bad = qa.check_reel_integrity(
    req={'matches': [{'score': '6-3 4-5', 'title_a': 'Pair A', 'players': [{'name': 'White'}]}]},
    points_doc={'card': {'rows': [['1', 'Longest rally', 'Ana', 0], ['2', 'Longest rally', 'Bo', 0], ['3', 'Fastest', 'Ana', 0], ['4', 'Distance', 'Bo', 0]]}},
    score_doc={'final_sets': '6-2 4-5'},
    stream_info={'pix_fmt': 'yuv444p', 'color_primaries': 'bt2020'},
)
check(not r_int_bad['ok'] and len(r_int_bad['failures']) >= 6, r_int_bad)

r_int_ok = qa.check_reel_integrity(
    req={'matches': [{'score': '6-3 4-5', 'title_a': 'Ana & Bo', 'title_b': 'Cid & Dan', 'players': [{'name': 'Ana'}]}]},
    points_doc={'card': {'rows': [['92 km/h', 'Fastest hit', 'Ana', 0], ['1.8 km', 'Most distance', 'Cid', 1], ['72%', 'Net share', 'Bo', 0], ['68%', 'Serve points', 'Dan', 1]]}},
    score_doc={'final_sets': '6-3 4-5'},
    stream_info={'pix_fmt': 'yuv420p', 'color_primaries': 'bt709'},
)
check(r_int_ok['ok'], r_int_ok)

# 9. local_finish.run_local_finish has run_qa=True by default so EVERY reel run executes reel_qa automatically!
sig = inspect.signature(lf.run_local_finish)
check(sig.parameters['run_qa'].default is True, 'run_local_finish must default run_qa=True')

# 10. check_empty_crop catches AH69 5-second empty-corner freeze automatically
vx_emp = [0.0] * 180
bx_emp = [None] * 180
bx_emp[0:30] = [150.0] * 30
tr_emp = [{0: [1200.0, 500.0, 1340.0, 860.0]}] * 180
r_emp_bad = qa.check_empty_crop(vx_emp, bx_emp, tr_emp, 0, 180, far_set=set(), fps=30.0, view=810.0)
check(not r_emp_bad['ok'] and r_emp_bad['max_empty_s'] >= 4.5, r_emp_bad)
vx_ok_e = [900.0] * 180
r_emp_ok = qa.check_empty_crop(vx_ok_e, bx_emp, tr_emp, 0, 180, far_set=set(), fps=30.0, view=810.0)
check(r_emp_ok['ok'] and r_emp_ok['empty_rate'] == 0.0, r_emp_ok)

# 11. Edge server at x=1817 with max-right crop VX=1110 (margin 103px) passes physical edge margin
r_edge_srv = qa.check_server_framing([1110.0] * 60, 20, [{'id': 2, 'x': 1817.0, 'y': 680.0, 'far': False, 'wrist_spd': 0.2}], view=810.0)
check(r_edge_srv['ok'] and r_edge_srv['min_margin_px'] == 103.0, r_edge_srv)

# 12. local_finish.encode_args emits explicit bt709 VUI tags
enc_w = ' '.join(lf.encode_args(False))
check('setparams=colorspace=bt709' in enc_w and 'colorprim=bt709:transfer=bt709:colormatrix=bt709' in enc_w, enc_w)

# 13. AH80: check_replay_merit rejects mid-rally overhead shots (finishing-only) & preflight_reel exists
pt_mid_oh = {
    'start_t': 100.0, 'serve_t': 101.2, 'last_t': 132.0, 'dead_t': 132.6, 'end': 135.0,
    'won': 0, 'won_confidence': 0.92,
    'replay': {'who': 1, 't': 116.6, 'overhead': True, 'wrist_speed': 0.16, 'before': 1.05, 'after': 1.15},
}
r_mid_oh = qa.check_replay_merit(pt_mid_oh, {0: 0, 1: 0, 2: 1, 3: 1})
check(not r_mid_oh['ok'] and any('finishing shot' in f for f in r_mid_oh['failures']), r_mid_oh)
check(callable(getattr(qa, 'preflight_reel', None)), 'preflight_reel must exist in reel_qa')

# 14. QA v2: check_pan_smoothness catches dizzy back-and-forth (01:09), whip-pan (37 px/f), overshoot, and edge-hugging ball
vx_dizzy = [555.0 + 180.0 * ((-1) ** (k // 12)) * ((k % 12) / 12.0) for k in range(180)]
r_diz = qa.check_pan_smoothness(vx_dizzy, [960.0] * 180, 0, 180, fps=30.0, view=810.0)
check(not r_diz['ok'] and r_diz['max_rev_3s'] >= 3, r_diz)

vx_whip = [500.0] * 60 + [500.0 + 35.0 * k for k in range(1, 10)] + [815.0] * 50
r_whip = qa.check_pan_smoothness(vx_whip, [905.0] * 60 + [1200.0] * 59, 0, len(vx_whip), fps=30.0, view=810.0)
check(not r_whip['ok'] and any('peak whip' in f for f in r_whip['failures']), r_whip)

vx_os = [400.0] * 30 + [400.0 + 12.0 * k for k in range(20)] + [640.0 - 12.0 * k for k in range(20)] + [400.0] * 30
bx_os = [820.0] * 100  # crop swings right to center=1045 (225px past ball=820!) then snaps back left
r_os = qa.check_pan_smoothness(vx_os, bx_os, 0, 100, fps=30.0, view=810.0)
check(not r_os['ok'] and len(r_os['overshoots']) >= 1, r_os)

vx_calm = [555.0 + 2.0 * k for k in range(60)] + [675.0] * 60
bx_calm = [x + 405.0 for x in vx_calm]
r_calm = qa.check_pan_smoothness(vx_calm, bx_calm, 0, 120, fps=30.0, view=810.0)
check(r_calm['ok'] and r_calm['max_rev_3s'] == 0 and not r_calm['overshoots'], r_calm)

# 15. QA v2: check_hitter_in_frame breaks 47% blind-frame circularity (catches 01:09 / 01:12 right hitter off-screen while crop sits left!)
vx_left_stuck = [100.0] * 120  # crop=[100, 910]
bx_blind = [None] * 120
tr_blind = [{0: [220.0, 500.0, 360.0, 860.0], 1: [1480.0, 520.0, 1620.0, 880.0]}] * 120
wbh_blind = {30: {0: 0.02, 1: 0.19}, 60: {0: 0.03, 1: 0.22}, 90: {0: 0.02, 1: 0.18}}
r_hit_bad = qa.check_hitter_in_frame(vx_left_stuck, [30, 60, 90], tr_blind, wrist_by_hit=wbh_blind, ball_x=bx_blind, serve_idx=0, dead_idx=120)
check(not r_hit_bad['ok'] and len(r_hit_bad['blind_wrong_side']) == 3, r_hit_bad)

vx_right_ok = [1050.0] * 120  # crop=[1050, 1860], frames P1 [1480, 1620] 100%
r_hit_ok = qa.check_hitter_in_frame(vx_right_ok, [30, 60, 90], tr_blind, wrist_by_hit=wbh_blind, ball_x=bx_blind, serve_idx=0, dead_idx=120)
check(r_hit_ok['ok'] and r_hit_ok['framed_rate'] == 1.0, r_hit_ok)

# 16. QA v2: upgraded check_server_framing catches half cut-off server (01:18), off-center server (00:28), and off-screen serve ball
srv_cut_p = [{'id': 2, 'x': 1520.0, 'y': 720.0, 'far': False, 'wrist_spd': 0.22, 'box': [1440.0, 540.0, 1620.0, 900.0]}]
r_srv_cut = qa.check_server_framing([740.0] * 60, 20, srv_cut_p, view=810.0, first_ball_x=1590.0)  # crop=[740,1550] cuts P2 box [1440,1620] & ball 1590!
check(not r_srv_cut['ok'] and any('half cut off' in f for f in r_srv_cut['failures']) and any('launch ball' in f for f in r_srv_cut['failures']), r_srv_cut)
r_srv_good = qa.check_server_framing([1110.0] * 60, 20, srv_cut_p, view=810.0, first_ball_x=1590.0)
check(r_srv_good['ok'] and r_srv_good['min_body_frac'] == 1.0, r_srv_good)

# 17. QA v2.1: check_midpoint_cut catches c5 ending while ball/player is still actively rallying (without post-point toss false positives)
fl_mid = [{'pts': [[int(196.9 * 60) + k, 1200.0 - 20.0 * k, 480.0] for k in range(12)], 'travel': 240.0, 'body': 0.0}]
r_mc_bad = qa.check_midpoint_cut([190.0, 196.8], fl_mid, bt0=0.0, bfps=60.0, end_t=197.2, tail_wrist_peaks=[(196.9, 0, 0.25)])
check(not r_mc_bad['ok'] and len(r_mc_bad['failures']) == 3, r_mc_bad)
fl_toss = [{'pts': [[int(74.2 * 60) + k, 800.0 + 4.0 * k, 520.0 - 10.0 * k] for k in range(10)], 'travel': 120.0, 'body': 0.0}]
r_mc_ok = qa.check_midpoint_cut([190.0, 194.2], fl_toss, bt0=0.0, bfps=60.0, end_t=197.2, tail_wrist_peaks=[(196.8, 0, 0.16)])
check(r_mc_ok['ok'], r_mc_ok)

# 18. QA v2.1: check_titles_and_scorebox catches inflated 'Marathon rally' (11.7-21.8s) and score-sets.json sets-only rows (01:25)
pts_bad_ts = {'points': [
    {'id': 'c1', 'title': 'Marathon rally', 'serve_t': 50.0, 'dead_t': 70.0, 'hits': list(range(14))},
    {'id': 'c4', 'title': 'Marathon rally', 'serve_t': 140.0, 'dead_t': 151.7, 'hits': list(range(8))},
]}
srows_bad = {
    'c1': {'before': {'serving': 0, 'sets': [0, 0], 'games': [2, 1]}},
    'c4': {'before': {'serving': None, 'sets': [1, 0]}},
}
r_ts_bad = qa.check_titles_and_scorebox(pts_bad_ts, score_rows_by_clip=srows_bad, require_games=True)
check(not r_ts_bad['ok'] and len(r_ts_bad['marathons']) == 2 and r_ts_bad['sets_only_clips'] == ['c4'], r_ts_bad)
pts_ok_ts = {'points': [
    {'id': 'c1', 'title': 'Long rally', 'serve_t': 50.0, 'dead_t': 70.0, 'hits': list(range(14))},
    {'id': 'c2', 'title': 'Marathon rally', 'serve_t': 90.0, 'dead_t': 121.0, 'hits': list(range(22))},
]}
srows_ok = {
    'c1': {'before': {'serving': 0, 'sets': [0, 0], 'games': [2, 1]}},
    'c2': {'before': {'serving': 1, 'sets': [1, 0], 'games': [3, 2]}},
}
check(qa.check_titles_and_scorebox(pts_ok_ts, score_rows_by_clip=srows_ok, require_games=True)['ok'], 'honest titles + games scorebox must pass')

# 19. QA v2.1: check_v9_deliverables scans top-level ball3d_summary['shots'] (c0 -0.255m!) & rejects v9 with zero visible 3D gain
b3_bad = {
    'clips': {
        'c0': {'cov_2d': 0.35, 'cov_3d': 0.35},
        'c1': {'cov_2d': 0.73, 'cov_3d': 0.74},
    },
    'shots': [
        {'clip': 'c0', 't0': 18.12, 'net_clear_m': -0.255, 'speed_kmh': 43.1},
        {'clip': 'c1', 't0': 64.77, 'net_clear_m': 0.40, 'speed_kmh': 81.0},
    ],
    'fastest_shot': {'speed_kmh': 81.0},
}
r_v9_bad = qa.check_v9_deliverables(b3_bad, points_doc={'points': [{'id': 'c0'}]}, require_v9=True)
check(not r_v9_bad['ok'] and len(r_v9_bad['under_net_shots']) == 1 and any('no visible 3D' in f for f in r_v9_bad['failures']), r_v9_bad)
b3_ok = {
    'clips': {'c0': {'cov_2d': 0.40, 'cov_3d': 0.55}},
    'shots': [{'clip': 'c0', 't0': 18.12, 'net_clear_m': 0.35, 'speed_kmh': 81.0}],
    'fastest_shot': {'speed_kmh': 81.0},
}
check(qa.check_v9_deliverables(b3_ok, points_doc={'points': [{'id': 'c0'}]}, require_v9=True)['ok'], 'clean v9 with +15% 3D lift passes')

# 20. QA v2.1: serving_team + team_of prevents receiver wrist_motion hijacking (c1 00:28), and post-serve track_frames catches c3 cut-off at +0.5s
p_c1 = [
    {'id': 1, 'x': 335.0, 'y': 760.0, 'far': False, 'wrist_spd': 0.25, 'box': [270.0, 560.0, 400.0, 880.0]},
    {'id': 2, 'x': 1540.0, 'y': 380.0, 'far': True, 'wrist_spd': 0.10, 'box': [1490.0, 290.0, 1590.0, 460.0]},
]
r_c1_team = qa.check_server_framing([115.0] * 60, 20, p_c1, serving_team=1, team_of={1: 0, 2: 1}, view=810.0)
check(not r_c1_team['ok'] and r_c1_team['server_id'] == 2 and any('OFF SCREEN' in f for f in r_c1_team['failures']), r_c1_team)

vx_c3_drift = [1110.0] * 25 + [1110.0 - 20.0 * k for k in range(1, 25)] + [630.0] * 11
tf_c3_live = [{0: [1640.0, 580.0, 1820.0, 960.0]}] * 60
r_c3_post = qa.check_server_framing(
    vx_c3_drift, 20, [{'id': 0, 'x': 1730.0, 'y': 760.0, 'far': False, 'wrist_spd': 0.2, 'box': [1640.0, 580.0, 1820.0, 960.0]}],
    track_frames=tf_c3_live, view=810.0, fps=30.0,
)
check(not r_c3_post['ok'] and any('half cut off' in f for f in r_c3_post['failures']), r_c3_post)

# 21. QA v2.1: check_hitter_in_frame handles numpy array boxes (from closeup.track_at) without ValueError
try:
    import numpy as _np_qa
    tr_np = [{0: _np_qa.array([220.0, 500.0, 360.0, 860.0]), 1: _np_qa.array([1480.0, 520.0, 1620.0, 880.0])}] * 60
    r_np_hit = qa.check_hitter_in_frame([100.0] * 60, [20, 40], tr_np, wrist_by_hit={20: {1: 0.2}, 40: {1: 0.2}}, ball_x=[None] * 60)
    check(not r_np_hit['ok'] and len(r_np_hit['blind_wrong_side']) == 2, r_np_hit)
except ImportError:
    pass

# 22. AH92 c1 frame-check repro: standing player 950 px from visible ball with wrist jitter must NOT beat real striker next to ball
tr_c1_fc = [{0: [1560.0, 560.0, 1878.0, 960.0], 1: [450.0, 560.0, 610.0, 960.0]}] * 60
bx_c1_fc = [690.0] * 60
wbh_c1_fc = {25: {0: 0.24, 1: 0.06}}  # idle P0 950px away has YOLO wrist jitter; P1 is right next to ball at x=690!
r_c1_fc_ok = qa.check_hitter_in_frame([180.0] * 60, [25], tr_c1_fc, wrist_by_hit=wbh_c1_fc, ball_x=bx_c1_fc, serve_idx=0, dead_idx=60, view=920.0)
check(r_c1_fc_ok['ok'] and r_c1_fc_ok['hits_framed'] == 1, f'ball-proximity hitter check failed (must pick P1, not distant P0): {r_c1_fc_ok}')

# 23. Option A honest sets-only gate: unproven games with sets-only PASS, while dropping games on a proven clip FAILS
pts_hon = {'points': [
    {'id': 'c0', 'title': 'Rally', 'serve_t': 10.0, 'dead_t': 25.0},
    {'id': 'c1', 'title': 'Rally', 'serve_t': 40.0, 'dead_t': 55.0},
    {'id': 'c2', 'title': 'Rally', 'serve_t': 70.0, 'dead_t': 85.0},
]}
srows_hon = {
    'c0': {'before': {'sets': [0, 0]}},
    'c1': {'before': {'sets': [0, 0]}},
    'c2': {'before': {'sets': [0, 1], 'games': [1, 1]}},
}
r_hon_ok = qa.check_titles_and_scorebox(pts_hon, score_rows_by_clip=srows_hon, require_games=True, proven_game_clips={'c2'})
check(r_hon_ok['ok'] and r_hon_ok['unproven_sets_only_clips'] == ['c0', 'c1'], f'unproven sets-only must pass: {r_hon_ok}')
r_hon_bad = qa.check_titles_and_scorebox(pts_hon, score_rows_by_clip=srows_hon, require_games=True, proven_game_clips={'c0', 'c2'})
check(not r_hon_bad['ok'] and r_hon_bad['sets_only_clips'] == ['c0'], f'dropped proven game must fail: {r_hon_bad}')

# 24. AH100 c5 repro: clip pinned at stretch_end (200.267s) with active cross-court flight ending 199.20s (1.0s before cut) FAILS until stretch is extended
fl_c5_pin = [{'pts': [[0, 400.0, 620.0], [10, 720.0, 560.0], [20, 1080.0, 510.0], [30, 1420.0, 480.0]], 'body': 0.0}]
r_c5_pin = qa.check_midpoint_cut([], fl_c5_pin, bt0=198.20, bfps=30.0, end_t=200.20, dead_t=199.75, stretch_end=200.267)
check(not r_c5_pin['ok'] and any('pinned at stretch_end' in f for f in r_c5_pin['failures']), f'stretch-pinned c5 must fail: {r_c5_pin}')
r_c5_ext = qa.check_midpoint_cut([], fl_c5_pin, bt0=198.20, bfps=30.0, end_t=202.40, dead_t=201.0, stretch_end=203.27)
check(r_c5_ext['ok'], f'extended c5 stretch must pass: {r_c5_ext}')

# 25. AH101 repro: dead-ball tail dilution (summary +4.8%) must not fail when played-window [serve_t..dead_t] 3D lift >= +5%
b3_dil = {
    'clips': {'c0': {'coverage_2d': 0.50, 'coverage_3d': 0.548}},
    'shots': [{'clip': 'c0', 't0': 10.0, 'net_clear_m': 0.35, 'speed_kmh': 81.0}],
    'fastest_shot': {'speed_kmh': 81.0},
}
check(not qa.check_v9_deliverables(b3_dil, points_doc={'points': [{'id': 'c0'}]}, require_v9=True)['ok'], 'diluted +4.8% fails without played_cov_lifts')
r_v9_play = qa.check_v9_deliverables(
    b3_dil, points_doc={'points': [{'id': 'c0'}]}, require_v9=True, played_cov_lifts={'c0': (0.56, 0.625)},
)
check(r_v9_play['ok'] and r_v9_play['mean_cov_lift'] >= 0.06, f'played-window +6.5% lift must pass: {r_v9_play}')

# 26. AH105 QA v2.2: bang-bang dead-stop jolts, <=6f twitches, and >16.5 px/f whips FAIL; smooth ease-in/out PASSES
# 26a: dead-stop 0 -> 14.9 px/f in 1 frame (AH104 31x stop-go jolt repro)
vx_jolt = [500.0] * 30 + [500.0 + 14.9 * (k + 1) for k in range(25)] + [872.5] * 30
r_jolt = qa.check_pan_smoothness(vx_jolt, [None] * len(vx_jolt), 30, len(vx_jolt), fps=30.0, view=920.0)
check(not r_jolt['ok'] and r_jolt['max_accel_pxf2'] > 10.0 and r_jolt['jolt_frames'] >= 2, f'bang-bang jolt must fail QA v2.2: {r_jolt}')
# 26b: 4-frame twitch (-14.5 -> +10.7 within 3 frames, c3 @ 89.11 / c5 @ 127.06 repro)
vx_tw = [500.0] * 30 + [485.5, 476.2, 486.9, 494.0] + [494.0] * 30
r_tw = qa.check_pan_smoothness(vx_tw, [None] * len(vx_tw), 30, len(vx_tw), fps=30.0, view=920.0)
check(not r_tw['ok'] and len(r_tw['twitches']) >= 1, f'4-frame twitch must fail QA v2.2: {r_tw}')
# 26c: smooth 20.5 px/f peak whip (c0 @ 20.95 repro, even with gentle <=2.0 px/f^2 accel)
v_whip = [0.0] * 30 + [2.0 * k for k in range(1, 11)] + [20.5] * 4 + [20.0 - 2.0 * k for k in range(1, 11)] + [0.0] * 20
vx_whip = [200.0]
for dv in v_whip:
    vx_whip.append(vx_whip[-1] + dv)
r_whip = qa.check_pan_smoothness(vx_whip, [None] * len(vx_whip), 30, len(vx_whip), fps=30.0, view=920.0)
check(not r_whip['ok'] and r_whip['max_pxf'] > 16.5 and any('peak whip' in f for f in r_whip['failures']), f'20.5 px/f peak whip must fail QA v2.2: {r_whip}')
# 26d: silky C2 ease-in/ease-out (0 -> 14.0 -> 0 at 1.75 px/f^2) PASSES QA v2.2 cleanly
v_silk = [0.0] * 30 + [1.75 * k for k in range(1, 9)] + [14.0] * 12 + [14.0 - 1.75 * k for k in range(1, 9)] + [0.0] * 45
vx_silk = [200.0]
for dv in v_silk:
    vx_silk.append(vx_silk[-1] + dv)
r_silk = qa.check_pan_smoothness(vx_silk, [None] * len(vx_silk), 30, len(vx_silk), fps=30.0, view=920.0)
check(r_silk['ok'] and r_silk['max_accel_pxf2'] <= 2.5 and r_silk['jolt_frames'] == 0 and not r_silk['twitches'], f'smooth C2 ease-in/out must pass QA v2.2: {r_silk}')

# 27. Owner review 18 Dec 2026 (QA v2.2 keys): still -> 14.8 px/f in one frame fails; the same move with
# 2.25 px/f^2 ramps passes; a 6 px/f left-right flick fails as a twitch.
vel_jolt = [0.0] * 60 + [14.8] * 40 + [0.0] * 60
vel_ease = [0.0] * 60 + [2.25 * k for k in range(1, 7)] + [14.8] * 30 + [2.25 * k for k in range(6, 0, -1)] + [0.0] * 60


def _integrate(vel, x0=500.0):
    out = [x0]
    for d in vel:
        out.append(out[-1] + d)
    return out


vx_jolt27 = _integrate(vel_jolt)
vx_ease27 = _integrate(vel_ease)
r_jolt27 = qa.check_pan_smoothness(vx_jolt27, [x + 460.0 for x in vx_jolt27], 30, len(vx_jolt27), fps=30.0, view=920.0)
check(not r_jolt27['ok'] and r_jolt27['max_accel_pxf2'] >= 14.0 and r_jolt27['jolt_frames'] >= 2, r_jolt27)
r_ease27 = qa.check_pan_smoothness(vx_ease27, [x + 460.0 for x in vx_ease27], 30, len(vx_ease27), fps=30.0, view=920.0)
check(r_ease27['ok'] and r_ease27['max_accel_pxf2'] <= 2.35 and not r_ease27['twitches'], r_ease27)
vx_flick27 = [500.0] * 40 + [506.0, 500.0] + [500.0] * 40
r_flick27 = qa.check_pan_smoothness(vx_flick27, [960.0] * len(vx_flick27), 30, len(vx_flick27), fps=30.0, view=920.0)
check(not r_flick27['ok'] and len(r_flick27['twitches']) == 1, r_flick27)

# 28. QA v2.3: check_fireball_3d_track fails on discontinuity/seam jump and passes on continuous simulated 3D arcs
import ball_3d as _b3_qa
_cam_qa = _b3_qa.Camera3D(1100.0, (5.0, -0.8, 2.6), (0.0, 0.18, 0.0))
_a1 = _b3_qa._make_sim_arc(1.0, 1.7, (2.5, 4.0, 1.1), (7.0, 15.0, 1.0), 'observed')
_a2 = _b3_qa._make_sim_arc(1.7, 2.4, (7.0, 15.0, 1.0), (3.0, 5.5, 1.1), 'sim_strike')
_a2_gap = _b3_qa._make_sim_arc(2.0, 2.4, (7.0, 15.0, 1.0), (3.0, 5.5, 1.1), 'sim_strike')
_a2_jump = _b3_qa._make_sim_arc(1.7, 2.4, (2.0, 15.0, 1.0), (3.0, 5.5, 1.1), 'sim_strike')
r_f3_ok = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.4, 'continuous_arcs': [_a1, _a2]})
check(r_f3_ok['ok'] and r_f3_ok['continuity_pct'] >= 99.0 and r_f3_ok['max_seam_m'] <= 0.005, f'continuous 3D track must pass: {r_f3_ok}')
r_f3_gap = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.4, 'continuous_arcs': [_a1, _a2_gap]})
check(not r_f3_gap['ok'] and any('continuity' in f or 'time gap' in f for f in r_f3_gap['failures']), f'gapped 3D track must fail: {r_f3_gap}')
r_f3_jmp = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.4, 'continuous_arcs': [_a1, _a2_jump]})
check(not r_f3_jmp['ok'] and any('seam jump' in f for f in r_f3_jmp['failures']), f'seam-jumping 3D track must fail: {r_f3_jmp}')

# 29. QA v2.4: check_fireball_3d_track rejects simulated roof-truss arcs (>6.2m) and low real visual coverage (<35%)
_a_roof = _b3_qa._make_sim_arc(1.7, 4.3, (7.0, 15.0, 1.0), (3.0, 5.5, 1.1), 'sim_flight')  # 2.6s single arc -> >8m roof!
r_f3_roof = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 4.3, 'continuous_arcs': [_a1, _a_roof]})
check(not r_f3_roof['ok'] and any('roof/canopy' in f for f in r_f3_roof['failures']), f'roof arc must fail QA v2.4: {r_f3_roof}')
_a_obs_tiny = _b3_qa._make_sim_arc(1.0, 1.2, (2.5, 4.0, 1.1), (3.5, 7.0, 1.1), 'observed')
_a_sim_big = _b3_qa._make_sim_arc(1.2, 2.0, (3.5, 7.0, 1.1), (6.5, 14.0, 1.1), 'sim_flight')
_a_sim_big2 = _b3_qa._make_sim_arc(2.0, 2.8, (6.5, 14.0, 1.1), (3.0, 5.0, 1.1), 'sim_strike')
r_f3_low = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.8, 'continuous_arcs': [_a_obs_tiny, _a_sim_big, _a_sim_big2]})
check(not r_f3_low['ok'] and any('real visual coverage' in f for f in r_f3_low['failures']), f'low real_pct must fail QA v2.4: {r_f3_low}')

# 30. QA v2.7: check_fireball_3d_track rejects excessive sim_blind blackouts (confident_pct < 28%) and reports sim_tight_pct/sim_blind_pct
_a_obs_short = _b3_qa._make_sim_arc(1.0, 1.6, (2.5, 4.0, 1.1), (6.5, 14.0, 1.1), 'observed', sim_confident=True)
_a_blind_long = _b3_qa._make_sim_arc(1.6, 3.8, (6.5, 14.0, 1.1), (3.0, 5.0, 1.1), 'sim_blind', sim_confident=False)
r_f3_blind = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 3.8, 'continuous_arcs': [_a_obs_short, _a_blind_long]})
check(not r_f3_blind['ok'] and r_f3_blind['sim_blind_pct'] >= 75.0 and r_f3_blind['confident_pct'] <= 25.0 and any('confident coverage' in f for f in r_f3_blind['failures']),
      f'78% sim_blind track must fail QA v2.7 confident_pct gate: {r_f3_blind}')

# 31. QA v2.6 (AH112/AH114 invariants): reject any sim_confident arc > 175 km/h or observed arc drifting > 12 px from obs_uv
_a_fast_conf = dict(_a2, speed_kmh=517.0, sim_confident=True)
r_f3_fast = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.4, 'continuous_arcs': [_a1, _a_fast_conf]})
check(not r_f3_fast['ok'] and any('175 km/h' in f for f in r_f3_fast['failures']), f'sim_confident > 175 km/h must fail QA v2.6: {r_f3_fast}')
_a_drift = dict(_a1, obs_uv=[[1.0, 100.0, 100.0], [1.35, 100.0, 100.0], [1.7, 100.0, 100.0]])
r_f3_drift = qa.check_fireball_3d_track({'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 2.4, 'continuous_arcs': [_a_drift, _a2]})
check(not r_f3_drift['ok'] and any('obs_uv' in f for f in r_f3_drift['failures']), f'obs_uv drift > 12 px must fail QA v2.6: {r_f3_drift}')

# 32. AH126 c5 f=384 repro: ball_near fallback requires <=150 px reach so a non-swinging walking player 258 px away is not falsely attributed, while a genuine 84 px ball_near striker is still checked
_n32 = 30
_vx32 = [457.0] * _n32  # crop [457, 1377]
_tf32 = [{3: [0.0, 600.0, 226.0, 1080.0], 2: [1100.0, 500.0, 1280.0, 960.0]} for _ in range(_n32)]
_bx32 = [None] * _n32
_bx32[12] = 484.0   # 258 px from P3 right edge (226) near blind hit f=10 -> must NOT attribute to P3 via ball_near
_bx32[22] = 1364.0  # 84 px from P2 right edge (1280) near blind hit f=20 -> MUST attribute to P2 via ball_near
r_bn32 = qa.check_hitter_in_frame(_vx32, [10, 20], _tf32, wrist_by_hit={}, ball_x=_bx32, serve_idx=0, dead_idx=_n32, view=920.0)
check(r_bn32['ok'] and r_bn32['hits_checked'] == 1 and r_bn32['hits_framed'] == 1 and not r_bn32['missed'] and not r_bn32['blind_wrong_side'],
      f'258 px walking player must not be attributed via ball_near, 84 px striker must be checked: {r_bn32}')
r_bn32_miss = qa.check_hitter_in_frame([0.0] * _n32, [20], _tf32, wrist_by_hit={}, ball_x=_bx32, serve_idx=0, dead_idx=_n32, view=920.0)
check(not r_bn32_miss['ok'] and r_bn32_miss['hits_checked'] == 1 and r_bn32_miss['hits_framed'] == 0 and len(r_bn32_miss['missed']) == 1 and r_bn32_miss['missed'][0]['pid'] == 2,
      f'84 px ball_near striker outside crop on blind frame must still fail QA: {r_bn32_miss}')

# 33. AH128 c4 01:40 repro: untracked far-team serve (only receiving near pair tracked) MUST NOT frame receiver P2 (VX=928 fails) and PASSES when covering far baseline [640,1280] (VX=500)
_c4_pls = [
    {'id': 2, 'x': 1584.0, 'y': 1086.0, 'far': False, 'wrist_spd': 0.076, 'box': [1470.0, 620.0, 1700.0, 1080.0]},
    {'id': 3, 'x': 57.0, 'y': 1018.0, 'far': False, 'wrist_spd': 0.0, 'box': [0.0, 600.0, 140.0, 1080.0]},
]
_c4_team = {0: 0, 1: 0, 2: 1, 3: 1}
r_c4_bad = qa.check_server_framing([928.0] * 90, 36, _c4_pls, ball_launch_xy=(900.0, 250.0), serving_team=0, team_of=_c4_team, view=920.0, fps=30.0)
check(not r_c4_bad['ok'] and any('far baseline [640,1280]' in f for f in r_c4_bad['failures']), f'AH128 c4 receiver crop VX=928 must FAIL QA v2.8: {r_c4_bad}')
r_c4_ok = qa.check_server_framing([500.0] * 90, 36, _c4_pls, ball_launch_xy=(900.0, 250.0), serving_team=0, team_of=_c4_team, view=920.0, fps=30.0)
check(r_c4_ok['ok'] and r_c4_ok['how'] == 'untracked_far_baseline', f'AH128 c4 far-baseline crop VX=500 must PASS QA v2.8: {r_c4_ok}')

# 34. AH128 c3 01:17 repro: sensor-clipped right-edge server must be pinned to right crop edge (VX=850 fails, VX=1000 passes & flags edge_clipped_sensor)
_c3_pls = [
    {'id': 0, 'x': 1850.0, 'y': 1020.0, 'far': False, 'wrist_spd': 0.14, 'box': [1780.0, 820.0, 1920.0, 1080.0]},
    {'id': 1, 'x': 729.0, 'y': 669.0, 'far': False, 'wrist_spd': 0.015, 'box': [660.0, 560.0, 798.0, 820.0]},
]
r_c3_unpin = qa.check_server_framing([850.0] * 90, 36, _c3_pls, serving_team=0, team_of=_c4_team, view=920.0, fps=30.0)
check(not r_c3_unpin['ok'] and any('not pinned to right crop edge' in f for f in r_c3_unpin['failures']), f'unpinned sensor-clipped server must FAIL QA v2.8: {r_c3_unpin}')
r_c3_pin = qa.check_server_framing([1000.0] * 90, 36, _c3_pls, serving_team=0, team_of=_c4_team, view=920.0, fps=30.0)
check(r_c3_pin['ok'] and r_c3_pin['edge_clipped_sensor'], f'pinned right-edge sensor-clipped server must PASS & flag edge_clipped_sensor: {r_c3_pin}')

# 35. AH128 rendered fireball dropout gate: mid-rally on/off blink FAILS QA v2.8 (allow_blind_sim=False), Option 1 continuous default PASSES (100% visible, 0 dropouts)
_a_o1 = _b3_qa._make_sim_arc(1.0, 1.8, (2.5, 4.0, 1.1), (6.0, 12.0, 1.2), 'observed', sim_confident=True)
_a_bl = _b3_qa._make_sim_arc(1.8, 2.4, (6.0, 12.0, 1.2), (6.8, 15.0, 1.1), 'sim_blind', sim_confident=False)
_a_o2 = _b3_qa._make_sim_arc(2.4, 3.2, (6.8, 15.0, 1.1), (3.0, 6.0, 1.1), 'observed', sim_confident=True)
_doc35 = {'camera': _cam_qa.to_dict(), 'play_t0': 1.0, 'play_t1': 3.2, 'continuous_arcs': [_a_o1, _a_bl, _a_o2]}
r_fb_blink = qa.check_fireball_3d_track(_doc35, allow_blind_sim=False)
check(not r_fb_blink['ok'] and r_fb_blink['dropout_count'] >= 1 and r_fb_blink['visible_pct'] < 90.0, f'blinking fireball must FAIL QA v2.8: {r_fb_blink}')
r_fb_cont = qa.check_fireball_3d_track(_doc35)
check(r_fb_cont['ok'] and r_fb_cont['visible_pct'] >= 99.0 and r_fb_cont['dropout_count'] == 0, f'Option 1 continuous fireball must PASS QA v2.8: {r_fb_cont}')

# 36. AH127 n=8 discrete hitter miss rounding: 7/8 (1 non-blind miss) PASSES; 6/8 (2 misses) and 6/7 (n<8) FAIL
_n36 = 120
_vx36 = [500.0] * _n36  # crop [500, 1420]
_tf36 = [{1: [800.0, 500.0, 960.0, 920.0], 2: [1300.0, 500.0, 1600.0, 920.0]} for _ in range(_n36)]  # P2 is 40% in crop (miss, not blind)
_bx36 = [880.0] * _n36
for _k36 in range(46, 55):
    _bx36[_k36] = 1400.0
_hits8 = [10, 20, 30, 40, 50, 60, 70, 80]
_wbh8 = {h: ({2: 0.25} if h == 50 else {1: 0.25}) for h in _hits8}
r_h8_ok = qa.check_hitter_in_frame(_vx36, _hits8, _tf36, wrist_by_hit=_wbh8, ball_x=_bx36, serve_idx=0, dead_idx=_n36, view=920.0)
check(r_h8_ok['ok'] and r_h8_ok['hits_checked'] == 8 and r_h8_ok['hits_framed'] == 7, f'7/8 non-blind hitter must PASS: {r_h8_ok}')
_bx36_2 = list(_bx36)
for _k36 in range(66, 75):
    _bx36_2[_k36] = 1400.0
_wbh8_bad = {**_wbh8, 70: {2: 0.25}}
r_h8_bad = qa.check_hitter_in_frame(_vx36, _hits8, _tf36, wrist_by_hit=_wbh8_bad, ball_x=_bx36_2, serve_idx=0, dead_idx=_n36, view=920.0)
check(not r_h8_bad['ok'] and r_h8_bad['hits_framed'] == 6, f'6/8 hitter must FAIL: {r_h8_bad}')
r_h7_bad = qa.check_hitter_in_frame(_vx36, _hits8[:7], _tf36, wrist_by_hit={h: _wbh8[h] for h in _hits8[:7]}, ball_x=_bx36, serve_idx=0, dead_idx=_n36, view=920.0)
check(not r_h7_bad['ok'] and r_h7_bad['hits_checked'] == 7 and r_h7_bad['hits_framed'] == 6, f'6/7 hitter (n<8) must FAIL: {r_h7_bad}')

# 37. A window with its own width at each frame (tallfollow.plan_play writes `views` beside `vx` in the follow file).
_n37 = 90
_v920, _wide37 = [920.0] * _n37, [920.0] * 30 + [1200.0] * 60
_vx37 = [600.0 - 2.0 * k for k in range(_n37)]
_bx37 = [1000.0 + 8.0 * k for k in range(_n37)]
_tf37 = [{1: [700.0 + 9.0 * k, 500.0, 900.0 + 9.0 * k, 1000.0], 7: [900.0, 200.0, 940.0, 300.0]} for k in range(_n37)]
_srv37 = [{'id': 1, 'x': 900.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [800.0, 500.0, 1000.0, 1000.0]}]
_far37 = [{'id': 2, 'x': 1584.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.07, 'box': [1470.0, 500.0, 1700.0, 1000.0]}]
_edge37 = [{'id': 1, 'x': 1800.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [1700.0, 500.0, 1919.0, 1000.0]}]
_t37 = {1: 1, 2: 1}


def _five37(view, vx=_vx37):
    return [qa.check_ball_containment(vx, _bx37, 5, 85, view=view), qa.check_empty_crop(vx, _bx37, _tf37, 5, 85, far_set={7}, view=view),
            qa.check_hitter_in_frame(vx, [10, 40, 60, 80], _tf37, wrist_by_hit={h: {1: 0.3} for h in (10, 40, 60, 80)}, ball_x=_bx37, serve_idx=5, dead_idx=85, view=view),
            qa.check_server_framing(vx, 20, _srv37, track_frames=_tf37, first_ball_x=1300.0, view=view), qa.check_server_framing(vx, 20, _edge37, view=view),
            qa.check_server_framing(vx, 20, _far37, serving_team=0, team_of=_t37, first_ball_x=1400.0, view=view)]


check(_five37(_v920) == _five37(920.0), 'the same width at each frame gives the same answer as one number')
check(_five37(_wide37) != _five37(920.0) and _five37([1200.0] * _n37) == _five37(1200.0), 'and another width another answer')
# the ball at x 1500 is out of 500..1420 and in 500..1700; only the frames that are wide have it
_c37 = qa.check_ball_containment([500.0] * _n37, [1500.0] * _n37, 0, _n37, view=_wide37, margin_px=80.0)
check(_c37['in_view'] == round(60 / 90, 4) or abs(_c37['in_view'] - 60 / 90) < 0.01, _c37)
_e37 = qa.check_empty_crop([500.0] * _n37, [None] * _n37, [{1: [1500.0, 500.0, 1600.0, 1000.0]}] * _n37, 0, _n37, view=_wide37)
check(abs(_e37['empty_rate'] - 30 / 90) < 0.01, _e37)
_h37 = [qa.check_hitter_in_frame([500.0] * _n37, [f], [{1: [1480.0, 500.0, 1600.0, 1000.0]}] * _n37, wrist_by_hit={f: {1: 0.3}}, ball_x=[1500.0] * _n37, serve_idx=0, dead_idx=_n37, view=_wide37)['hits_framed'] for f in (15, 50)]
check(_h37 == [0, 1], _h37)
# the server is cut only where the window is narrow: at the first frame, at the serve, or 0.8 s after it
_box37 = [{1: [1450.0, 500.0, 1650.0, 1000.0]}] * _n37
_s37 = [{'id': 1, 'x': 1550.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [1450.0, 500.0, 1650.0, 1000.0]}]
_w37 = [qa.check_server_framing([700.0] * _n37, 20, _s37, track_frames=_box37, view=v) for v in ([1200.0] * _n37, [920.0] * 10 + [1200.0] * 80, [1200.0] * 15 + [920.0] * 10 + [1200.0] * 65, [1200.0] * 40 + [920.0] * 50)]
check([r['min_body_frac'] > 0.99 for r in _w37] == [True, False, False, False] and _w37[0]['ok'] and not any(r['ok'] for r in _w37[1:]), _w37)
_l37 = [qa.check_server_framing([700.0] * _n37, 20, _s37, first_ball_x=1800.0, view=v)['failures'] for v in ([1200.0] * _n37, [920.0] * _n37)]
check(not any('launch ball' in f for f in _l37[0]) and any('launch ball' in f for f in _l37[1]), _l37)
_r37 = [qa.check_server_framing([720.0] * _n37, 20, _edge37, view=v)['failures'] for v in ([1200.0] * _n37, [1000.0] * _n37)]
check(not any('not pinned' in f for f in _r37[0]) and any('not pinned' in f for f in _r37[1]), _r37)
_u37 = [qa.check_server_framing([350.0] * _n37, 20, _far37, serving_team=0, team_of=_t37, view=v)['ok'] for v in ([1200.0] * _n37, [600.0] * _n37)]
check(_u37 == [True, False], _u37)
# the far baseline: a window narrower than it stands in the middle of it, a wider one holds both its ends
check([qa.check_server_framing([x] * _n37, 20, _far37, serving_team=0, team_of=_t37, view=[v] * _n37)['ok'] for x, v in ((660.0, 600.0), (50.0, 1240.0), (50.0, 1100.0))] == [True, True, False], 'far baseline')
# the server's distance from the middle: with the width at the first frame, and with the width at the serve
_mid37 = [{'id': 1, 'x': 1000.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [900.0, 500.0, 1100.0, 1000.0]}]
_o37 = [qa.check_server_framing([400.0] * _n37, 20, _mid37, view=v)['worst_off_center_px'] for v in ([920.0] * 10 + [1200.0] * 80, [1200.0] * 10 + [920.0] * 80, [1200.0] * _n37)]
check(_o37 == [140.0, 140.0, 0.0], _o37)
# smoothness: a window that opens evenly at both sides does not pan; an uneven one pans with its middle
_open37 = [920.0 + 3.0 * k for k in range(_n37)]
_p37 = qa.check_pan_smoothness([500.0 - 1.5 * k for k in range(_n37)], [960.0] * _n37, 0, _n37, view=_open37)
check(_p37['ok'] and _p37['mean_pxf'] < 0.01, _p37)
_q37 = qa.check_pan_smoothness([500.0] * _n37, [960.0] * _n37, 0, _n37, view=_open37)
check(abs(_q37['mean_pxf'] - 1.5) < 0.05, _q37)
check(qa._view_at([1.0, 2.0], 9) == 2.0 and qa._view_at([1.0, 2.0], -3) == 1.0 and qa._view_at(7, 3) == 7.0, 'beyond the ends the end counts')
check(qa._view_at([], 3) == qa.DEFAULT_TALL_VIEW, 'an empty list gives the usual width')
import json
import tempfile
try:
    import numpy as _np37
except ImportError:      # as in 21: the file also runs where there is no numpy
    _np37 = None
if _np37:
    check(_five37(_np37.array(_wide37)) == _five37(_wide37) and qa._view_at(_np37.float64(7.0), 3) == 7.0 and qa._view_at(_np37.array(7.0), 3) == 7.0, 'an array is as good as a list')
    check(qa.check_pan_smoothness([500.0] * _n37, [960.0] * _n37, 0, _n37, view=_np37.array(_open37)) == _q37, 'for the way of the middle too')
# a corner is left when the RIGHT edge goes away from it: not when the left edge alone moves, and also when only the width shrinks
_bc37 = [1660.0 + 30.0 * k for k in range(5)] + [None] * 55 + [1780.0] * 20
_ab37 = lambda x, v: [a['drift_px'] for a in qa.check_ball_containment(x, _bc37, 0, 80, view=v)['corner_abandons']]
check(_ab37([1000.0] * 5 + [670.0] * 55 + [1000.0] * 20, [920.0] * 5 + [1200.0] * 55 + [920.0] * 20) == [], 'wider, 50 columns from the wall: not left')
check(_ab37([720.0] * 80, [1200.0] * 5 + [850.0] * 55 + [1200.0] * 20) == [350.0], 'narrower, 350 columns from the wall: left')
check(_ab37([1000.0] * 5 + [650.0] * 55 + [1000.0] * 20, 920.0) == [350.0] and _ab37([1000.0] * 5 + [720.0] * 55 + [1000.0] * 20, 920.0) == [], 'one width: as before')
# the way of the window is the way of its middle, also against the way of the ball
_op37 = lambda x, v: qa.check_ball_containment(x, [960.0 + 6.0 * k for k in range(60)], 0, 60, view=v)['opposite_dir']
check(_op37([500.0 - 2.0 * k for k in range(60)], [920.0 + 5.0 * k for k in range(60)]) == 0.0, 'it widens round a middle that goes with the ball')
check(_op37([500.0 - 2.0 * k for k in range(60)], [920.0 + 1.0 * k for k in range(60)]) == 1.0 and _op37([500.0 - 2.0 * k for k in range(60)], 920.0) == 1.0, 'and against it')
# a server at the side: as near to the middle as each width allows, at the first frame and at the serve
_sd37 = [{'id': 1, 'x': 1800.0, 'y': 1000.0, 'far': False, 'wrist_spd': 0.2, 'box': [1700.0, 500.0, 1900.0, 1000.0]}]
check(qa.check_server_framing([720.0] * 10 + [1000.0] * 50, 20, _sd37, view=[1200.0] * 10 + [920.0] * 50)['ok'], 'pinned to the side with both widths')
_so37 = [qa.check_server_framing(x, 20, _mid37, view=v)['failures'] for x, v in (([100.0] * 10 + [400.0] * 80, [1200.0] * _n37), ([400.0] * 15 + [100.0] * 75, [1200.0] * _n37))]
check(all(any('off-center by 300px' in f for f in q) for q in _so37), _so37)
check(any('(VX=950 < 980)' in f for f in qa.check_server_framing([950.0] * _n37, 20, _edge37, view=920.0)['failures']), 'the words of the failure are as before')
# a far serve that nobody tracks: the distance at the first frame and at the serve, each with its own width
_uf37 = [qa.check_server_framing([500.0] * _n37, 20, _far37, serving_team=0, team_of=_t37, view=v)['worst_off_center_px'] for v in ([920.0] * 10 + [1200.0] * 80, [1200.0] * 10 + [920.0] * 80, [920.0] * _n37)]
check(_uf37 == [140.0, 140.0, 0.0], _uf37)


# evaluate_reel itself, on a small work folder: the widths of the follow file count
def _eval37(follow):
    with tempfile.TemporaryDirectory() as d:
        for sub in ('tracks', 'ball', 'reel-tall/follow'):
            os.makedirs(os.path.join(d, 'match', sub))
        put = lambda name, doc: json.dump(doc, open(os.path.join(d, 'match', name), 'w'))
        put('points.json', {'points': [{'id': 'c0', 'start_t': 0.0, 'end': 3.0, 'serve_t': 0.5, 'dead_t': 2.8, 'hits': []}]})
        put('tracks/c0.json', {'fps': 30.0, 't0': 0.0, 'far': [], 'players': {'1': {'f': list(range(90)), 'box': [[1450.0, 500.0, 1650.0, 1000.0]] * 90, 'head': [[1550.0, 520.0]] * 90}}})
        _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps([{'pts': [[q * 30 + k, 1440.0 + 8.0 * k, 300.0 + 3.0 * k] for k in range(30)], 'body': 0.0} for q in range(3)]), t0=0.0, fps=30.0)
        put('reel-tall/follow/01-point0.follow.json', {'t0': 0.0, 't1': 3.0, 'fps': 30.0, 'view': 920, 'serve_frame': 15, 'vx': [500.0] * 90, **follow})
        return qa.evaluate_reel(d, layouts=('tall',), write_report=False)['checks']['clips']['c0']


if _np37:
    _e920, _e1200 = _eval37({}), _eval37({'views': [1200.0] * 90})
    check([(e['containment']['in_view'], e['server']['min_body_frac'], e['empty_crop']['empty_rate']) for e in (_e920, _e1200)] == [(0.0, 0.0, 1.0), (1.0, 1.0, 0.0)], (_e920, _e1200))

print('ok', CHECKS, 'checks')



