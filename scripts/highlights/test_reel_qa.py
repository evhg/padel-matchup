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

print('ok', CHECKS, 'checks')
