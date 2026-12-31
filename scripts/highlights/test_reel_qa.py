"""Unit tests for scripts/highlights/reel_qa.py (runs in CI; without numpy it leaves out the checks of the tall window and says so).

Reproduces every single one of the 9 v8e defects (coverage blindness, off-screen ball,
corner abandonment, false ball inside player body/racket/skirt/head, off-screen far server,
mid-rally/loser/low-confidence slow-mo replay, backlit sunlit far-court glare, black flash +
audio cliff at stats_card + abrupt audio ending, plus placeholder names / score mismatch /
duplicate stats) and verifies that reel_qa rejects every single one while passing a clean v8f reel.

usage: ~/kicksmash/venv/bin/python -I scripts/highlights/test_reel_qa.py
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
# a replay on the ball: its shot is inside it with film after it, the ball is seen, and it ends with the dead ball
def ball_rep(**ch):
    return qa.check_replay_merit({'id': 'c0', 'start_t': 0., 'serve_t': 2., 'last_t': 15., 'dead_t': 15.8, 'end': 18., 'replay': {'on': 'ball', 't0': 13.5, 't1': 15.9, 't': 14.7, 'before': 1.2, 'after': 1.2, 'seen': .85, 'hit': 14.9, **ch}}, {0: 0, 1: 0, 2: 1, 3: 1})
check(ball_rep()['ok'] and ball_rep(hit=13.49)['ok'] and ball_rep(how='real')['ok'] and ball_rep(how='twice')['ok'] and ball_rep(hit=15.6)['ok'] and ball_rep(seen=0.6)['ok'] and ball_rep(t1=16.15)['ok'], ball_rep())
for ch, word in (({'how': 'made'}, "not 'real' or 'twice'"), ({'how': None}, "not 'real' or 'twice'"), ({'hit': 13.45}, 'does not show its shot'), ({'hit': 9.0}, 'does not show its shot'), ({'hit': None}, 'does not show its shot'), ({'hit': 15.7}, 'does not show its shot'), ({'t1': 14.0}, 'does not show its shot'), ({'seen': .05}, 'too little'), ({'seen': None}, 'too little'), ({'t1': 16.3}, 'after the dead ball'), ({'who': 1}, 'must not name')):
    r_b = ball_rep(**ch); check(not r_b['ok'] and any(word in f for f in r_b['failures']), (ch, r_b))

named_ = {'who': 1, 't': 132.0, 'overhead': True, 'wrist_speed': 0.16, 'before': 1.05, 'after': 1.15}      # a replay with a name says its pictures too
check([[f for f in qa.check_replay_merit({**pt_mid_oh, 'replay': {**named_, **h}}, {0: 0, 1: 0, 2: 1, 3: 1})['failures'] if 'twice' in f] != [] for h in ({}, {'how': 'twice'}, {'how': 'blend'})] == [False, False, True], 'the pictures of a replay with a name')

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

# 38. The play check of the tall reel: the hitter in the window at each proven near hit, the ball or a player in play between
# the hits, the ball in the middle as a number only, and "not judged" (never a pass) when data is missing.
# A made-up point of 10 s: near player 1 at the left (x 200..400), near player 2 at the right (1500..1700), one far player (7).
# The ball goes 1 -> far -> 2 -> far -> 1 -> far -> 2 -> far: near hits at frames 40, 102, 166 and 230.
_N38 = 300


def _fly38(f0, x0, y0, x1, y1):
    return {'pts': [[f0 + k, x0 + (x1 - x0) * k / 30.0, y0 + (y1 - y0) * k / 30.0] for k in range(31)], 'body': 0.0}


def _flights38(skip=()):
    way = [(40, 420, 920), (72, 920, 1480), (104, 1480, 920), (136, 920, 420), (168, 420, 920), (200, 920, 1480), (232, 1480, 920)]
    return [_fly38(f, a, 250 if a == 920 else 600, b, 250 if b == 920 else 600) for f, a, b in way if f not in skip]


def _track38(boxes=((1, 200, 500, 400, 1000), (2, 1500, 500, 1700, 1000), (7, 900, 200, 940, 300)), k=1.0):
    return {'fps': 30.0, 't0': 0.0, 'far': [7], 'players': {str(i): {'f': list(range(_N38)), 'box': [[v * k for v in b]] * _N38, 'head': [[b[0] * k, b[1] * k]] * _N38} for i, *b in boxes}}


def _way38(*knots):
    """A window that goes in straight lines through (frame, left edge)."""
    out = []
    for (f0, x0), (f1, x1) in zip(knots, knots[1:]):
        out += [x0 + (x1 - x0) * (q - f0) / float(f1 - f0) for q in range(f0, f1)]
    return out + [float(knots[-1][1])]


_good38 = _way38((0, 0), (45, 0), (97, 1000), (107, 1000), (161, 0), (171, 0), (225, 1000), (299, 1000))
_KW38 = dict(t0=0.0, bt0=0.0, serve_frame=30, dead_frame=270, fps=30.0, bfps=30.0)


def _play38(vx, view=920.0, track=None, flights=None, **kw):
    return qa.check_play_framing(vx, view, _track38() if track is None else track, _flights38() if flights is None else flights, **{**_KW38, **kw})


def _eval38(change=lambda put, d: None, vx=None, layouts=('tall',), size=(1080, 1920), run=None, **follow):
    """evaluate_reel on a small work folder. `change` spoils it; `size`: the picture of tall.mp4 (None: there is no such file)."""
    keep = qa._probe_stream, qa._sample_exposure_wide, qa._tail_audio_dbfs
    with tempfile.TemporaryDirectory() as d:
        for sub in ('tracks', 'ball', 'reel-tall/follow'):
            os.makedirs(os.path.join(d, 'match', sub))

        def put(name, doc):
            with open(os.path.join(d, 'match', name), 'w') as fh:
                fh.write(doc if isinstance(doc, str) else json.dumps(doc))

        put('points.json', {'points': [{'id': 'c0', 'start_t': 0.0, 'end': 10.0, 'serve_t': 1.0, 'dead_t': 9.0, 'hits': []}]})
        put('tracks/c0.json', _track38())
        _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps(_flights38()), t0=0.0, fps=30.0)
        put('reel-tall/follow/01-point0.follow.json', {'t0': 0.0, 't1': 10.0, 'fps': 30.0, 'view': 920, 'serve_frame': 30, 'vx': _good38 if vx is None else vx, **follow})
        if size:
            open(os.path.join(d, 'tall.mp4'), 'w').close()
            open(os.path.join(d, 'wide.mp4'), 'w').close()
        qa._probe_stream = lambda v: ({'width': size[0], 'height': size[1], 'pix_fmt': 'yuv420p', 'color_primaries': 'bt709', 'video_dur_s': 10.0, 'audio_dur_s': 10.0, 'format_dur_s': 10.0} if os.path.isfile(v) else None)
        qa._sample_exposure_wide, qa._tail_audio_dbfs = (lambda *a, **k: ([], [])), (lambda *a, **k: -60.0)
        try:
            change(put, d)
            return (run or (lambda w: qa.evaluate_reel(w, layouts=layouts, write_report=False)))(d)
        finally:
            qa._probe_stream, qa._sample_exposure_wide, qa._tail_audio_dbfs = keep


def _spoil38(name, doc=None):
    """Takes a file of the match folder away, or puts something else in it."""
    return lambda put, d: os.remove(os.path.join(d, 'match', name)) if doc is None else put(name, doc)


if _np37:
    _g38 = _play38(_good38)
    check(_g38['ok'] is True and _g38['hits'] == {'checked': 4, 'outside': 0, 'outside_film': 0, 'cut': []} and _g38['known'] == 1.0, _g38)
    check(_g38['near_signs']['count'] == 4 and _g38['near_signs']['outside'] == 0, _g38)
    # fault: the window leaves the hitter out at one hit (it waits at the left while player 2 hits at frame 102)
    _late38 = _way38((0, 0), (171, 0), (225, 1000), (299, 1000))
    _m38 = _play38(_late38)
    check(_m38['ok'] is False and _m38['hits']['outside'] == 1 and _m38['near_signs']['outside'] == 1, _m38)
    check(_m38['hits']['cut'][0]['frame'] == 102 and _m38['hits']['cut'][0]['player'] == 2 and any('hitter outside at +3.4s' in f for f in _m38['failures']), _m38)
    # a hitter who is cut: three quarters of the body are enough, less is a miss; the share is in the report both times
    _cut38 = [_play38([min(v, x) for v in _good38]) for x in (740.0, 715.0)]
    check([(c['hits']['outside'], c['hits']['cut'][0]['body_in']) for c in _cut38] == [(0, 0.8), (2, 0.68)], _cut38)
    _cut38 = [_play38([max(v, x) for v in _good38]) for x in (240.0, 265.0)]
    check([(c['hits']['outside'], c['hits']['cut'][0]['body_in'], c['hits']['cut'][0]['missing_px']) for c in _cut38] == [(0, 0.8, 40), (2, 0.68, 65)], _cut38)
    # a hitter whose box is wider than the window: the middle part counts, as in the planner
    _big38 = _track38(((1, 0, 300, 1100, 1000), (2, 1500, 500, 1700, 1000)))
    check(_play38([90.0] * 60, track=_big38, serve_frame=30, dead_frame=60)['hits'] == {'checked': 1, 'outside': 0, 'outside_film': 0, 'cut': []}, 'the middle 880 of 1100')
    # fault: 2 s on an empty part of the court (the far player is there, and does not count); half of that is only a crossing
    _quiet38 = _flights38(skip=(104, 136, 168))
    _empty38 = lambda f0, f1: _play38(_way38((0, 0), (60, 0), (75, 1000), (f0, 1000), (f0 + 15, 500), (f1, 500), (f1 + 15, 1000), (299, 1000)), flights=_quiet38)
    _two38, _one38 = _empty38(125, 189), _empty38(125, 159)
    check(_two38['ok'] is False and _two38['lost']['longest_s'] == 2.0 and _two38['hits']['outside'] == 0 and 'the play is outside the window for 2.0s' in _two38['failures'][0], _two38)
    check(_one38['lost']['longest_s'] == 1.0 and [f[:22] for f in _one38['failures']] == ['the window moved blind'], ('... but no sign asked for that crossing', _one38))
    # fault: a window that stands still while the play goes to the other side, also when an idle partner is in it
    _still38 = _play38([0.0] * _N38, flights=_flights38(skip=(136, 168, 200)))
    check(_still38['ok'] is False and _still38['hits']['outside'] == 2, _still38)
    _idle38 = _play38([0.0] * _N38, flights=[_fly38(200, 920, 250, 1480, 600)], dead_frame=226)
    check(_idle38['ok'] is False and _idle38['hits']['checked'] == 1 and _play38([1000.0] * _N38, flights=[_fly38(200, 920, 250, 1480, 600)], serve_frame=180, dead_frame=226)['ok'], 'player 1 stands in the window, player 2 hits')
    _idle38 = [_play38([x] * _N38, flights=[_fly38(200, 1800, 250, 1480, 600)], serve_frame=140, dead_frame=240) for x in (0.0, 1000.0)]
    check([(r['ok'], r['lost']['longest_s']) for r in _idle38] == [(False, 2.67), (True, 0.0)], _idle38)      # from 2 s before the hit the window must have the hitter
    # the wide picture given as tall
    _all38 = _play38([0.0] * _N38, view=1920.0)
    check(_all38['ok'] is False and _all38['hits']['outside'] == 0 and 'this is the wide picture' in _all38['failures'][0], _all38)
    check(_play38([0.0] * _N38, view=[1920.0] * _N38)['failures'] == _all38['failures'], 'also with a width for each frame')
    # a film of another width: the same answer (all places a quarter larger, the picture 2400 wide)
    _fl38 = [{'pts': [[f, 1.25 * x, 1.25 * y] for f, x, y in q['pts']], 'body': 0.0} for q in _flights38()]
    for _w38 in (_good38, _late38, [min(v, 715.0) for v in _good38], [max(v, 265.0) for v in _good38]):
        _d38 = _play38([1.25 * x for x in _w38], view=1150.0, track=_track38(k=1.25), flights=_fl38, width=2400.0)
        _a38 = _play38(_w38)
        check((_d38['ok'], _d38['hits'], _d38['lost'], _d38['near_signs']) == (_a38['ok'], _a38['hits'], _a38['lost'], _a38['near_signs']), (_d38, _a38))
    # what is missing is not judged, with the reason, and never a pass
    _no38 = [_play38([]), _play38([float('nan')] * _N38), _play38(_good38, flights=[]), _play38(_good38, flights=[{'pts': [[1, 2, 3]]}]), _play38(_good38, track={}), _play38(_good38, track={'fps': 30.0, 't0': 0.0, 'players': {}}),
             _play38(_good38, serve_frame=None), _play38(_good38, dead_frame=20), _play38(_good38, track=_track38(((7, 900, 200, 940, 300),)))]
    check(all(r['ok'] is None and r['reason'] and not r['failures'] for r in _no38), _no38)
    check(['window' in _no38[0]['reason'], 'ball' in _no38[2]['reason'], 'ball' in _no38[3]['reason'], 'tracks' in _no38[4]['reason'], 'time of the serve' in _no38[6]['reason'], 'near' in _no38[8]['reason']] == [True] * 6, _no38)
    _short38 = _track38()
    for _r38 in _short38['players'].values():
        _r38.update({k: v[:60] for k, v in _r38.items()})
    _s38 = [_play38(w, track=_short38, flights=_flights38()[:1]) for w in ([0.0] * _N38, _good38)]
    check(_s38[0]['ok'] is None and 'known in only' in _s38[0]['reason'] and _s38[1]['ok'] is False and 'moved blind' in _s38[1]['failures'][0], _s38)

    # the whole check on a work folder: a right window has nothing against it, and the ball near the edge is a number only
    # it goes to the next hitter at once and waits there: the ball is out of it for a while
    _side38 = _way38((0, 0), (45, 0), (65, 850), (107, 850), (127, 0), (171, 0), (191, 850), (299, 850))
    _e38 = _eval38(vx=_side38)
    check(_e38['checks']['play']['verdict'] == 'PASS' and _e38['not_judged'] == [] and _e38['checks']['clips']['c0']['play']['ok'] is True, _e38)
    _c38 = _e38['checks']['clips']['c0']
    check(_c38['containment']['would_fail'] and _c38['containment']['ok'] is None and _c38['containment']['failures'] == [] and _c38['containment']['in_view'] < 0.93, _c38['containment'])
    check(not any(' pan]' in f or 'off-center mean' in f for f in _e38['failures']) and _c38['smoothness']['mean_center_offset_px'] > 170 and _eval38()['checks']['play']['verdict'] == 'PASS', (_e38['failures'], _c38['smoothness']))
    _b38 = _eval38(vx=_late38)
    check(_b38['checks']['play']['verdict'] == 'FAIL' and _b38['checks']['play']['hitter_outside'] == 1 and any(f.startswith('[c0 play] hitter outside') for f in _b38['failures']) and _b38['verdict'] == 'FAIL', _b38)
    # the drawing's own file goes before the point: its times and its track
    _pause38 = lambda put, d: _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps(_flights38(skip=(72, 104, 136, 168))), t0=0.0, fps=30.0)
    _seg38 = lambda put, d: (_pause38(put, d), put('reel-tall/01-point0.json', {'serve_t': 1.0, 'dead': 3.0, 'hit_times': [], 'track': os.path.join(d, 'match', 'tracks', 'c0.json')}))
    check([_eval38(c)['checks']['clips']['c0']['play']['hits']['checked'] for c in (_pause38, _seg38)] == [2, 1], 'the point ends at 3 s in the file that was drawn')
    # missing or broken files: not judged, no crash, no pass
    for _what38, _word38 in ((_spoil38('tracks/c0.json'), 'no tracks'), (_spoil38('tracks/c0.json', '{"fps": 3'), 'broken'), (_spoil38('tracks/c0.json', {'fps': 30.0, 'players': {'1': {'f': [1], 'box': [[1, 2, 3, 4]]}}}), 't0'),
                             (_spoil38('ball/c0.npz'), 'no ball'), (_spoil38('ball/c0.npz', 'no numbers'), 'the ball is broken'), (_spoil38('reel-tall/01-point0.json', '[broken'), None)):
        _r38 = _eval38(_what38)
        if _word38 is None:
            check(_r38['checks']['clips']['c0']['play']['ok'] is True and _r38['checks']['play']['verdict'] == 'NOT JUDGED', 'a broken file of the drawing: the clip is judged by the point, the reel is no pass')
            continue
        check(_r38['checks']['play']['verdict'] == 'NOT JUDGED' and _r38['ok'] is False and _r38['checks']['clips']['c0']['play']['ok'] is None and any(_word38 in f and 'stopped' not in f for f in _r38['not_judged']), (_word38, _r38['not_judged'], _r38['verdict']))
    _p38 = {'points': [{'id': 'c0'}]}
    _r38 = _eval38(_spoil38('points.json', _p38), serve_frame=None)
    check(_r38['checks']['play']['verdict'] == 'NOT JUDGED' and any('serve' in f for f in _r38['not_judged']), _r38['not_judged'])
    _r38 = _eval38(_spoil38('reel-tall/follow/01-point0.follow.json', '{"vx": [1'))
    check(_r38['ok'] is False and _r38['checks']['play']['verdict'] == 'NOT JUDGED', _r38['not_judged'])
    _r38 = _eval38(_spoil38('reel-tall/follow/01-point0.follow.json'))
    check(_r38['checks']['play']['verdict'] == 'FAIL' and any('missing follow.json' in f for f in _r38['failures']), _r38['failures'])
    _r38 = _eval38(_spoil38('points.json', {'points': []}))
    check(_r38['checks']['play']['verdict'] == 'NOT JUDGED' and any('no points' in f for f in _r38['not_judged']), _r38['not_judged'])
    # the picture itself: a wide film given as tall fails, no film is not judged
    _r38 = _eval38(size=(1920, 1080))
    check(_r38['checks']['play']['verdict'] == 'FAIL' and any('1920x1080: this is not a tall picture' in f for f in _r38['failures']), _r38['failures'])
    _r38 = _eval38(vx=[0.0] * _N38, view=1920)
    check(_r38['checks']['play']['verdict'] == 'FAIL' and any('this is the wide picture' in f for f in _r38['failures']), _r38['failures'])
    _r38 = _eval38(size=None)
    check(_r38['checks']['play']['verdict'] == 'NOT JUDGED' and any('no tall.mp4' in f for f in _r38['not_judged']), _r38['not_judged'])
    with tempfile.TemporaryDirectory() as _d38:
        _r38 = qa.evaluate_reel(_d38, layouts=('tall',), write_report=False)
    check(_r38['checks']['play']['verdict'] == 'NOT JUDGED' and _r38['ok'] is False, _r38)
    # a run of the wide reel only: the play of the tall picture is not asked, whatever is missing
    _r38 = _eval38(_spoil38('tracks/c0.json'), layouts=('wide',), size=(1920, 1080))
    check(_r38['not_judged'] == [] and _r38['checks']['play'] is None and 'play' not in _r38['checks']['clips']['c0'] and not any('tall' in f or 'play]' in f for f in _r38['failures']), _r38)
    # the check before the drawing says the same things
    _r38 = _eval38(run=qa.preflight_reel)
    check(_r38['checks']['clips']['c0']['play']['hits']['checked'] == 4 and _r38['checks']['play']['clips'] == 1, _r38['checks']['play'])
    _r38 = _eval38(_spoil38('tracks/c0.json'), run=qa.preflight_reel)
    check(_r38['ok'] is False and any('no tracks' in f for f in _r38['not_judged']), _r38['not_judged'])
    check(_eval38(run=lambda d: qa.preflight_reel(d, layouts=('wide',)))['checks']['play'] is None, 'wide only')
    # 29.97 in the follow file is 30000/1001 for the check, and other rates stay as they are
    _rates38, _real38 = [], qa.check_play_framing
    qa.check_play_framing = lambda *a, **k: _rates38.append(k['fps']) or _real38(*a, **k)
    try:
        for _f38 in (29.97, 59.9401, 30.0, 25.0):
            _eval38(fps=_f38)
    finally:
        qa.check_play_framing = _real38
    check(_rates38 == [30000.0 / 1001.0, 60000.0 / 1001.0, 30.0, 25.0], _rates38)

    # 39. A broken or missing input, and a window that nobody can watch, never pass.
    # the plan is shorter than the clip: it ends before the point ends, or clearly before the clip ends
    for _n39 in (30, 35, 150, 269):
        _r39 = _play38(_good38[:_n39])
        check(_r39['ok'] is False and 'before the end of the point' in _r39['failures'][0], (_n39, _r39))
    check([_play38(_good38[:n], frames=300.0)['ok'] for n in (300, 295, 285)] == [True, True, False], 'a quarter of a second may be missing at the end of the clip')
    # one width for each picture, or one for all: a list of another length is refused
    for _v39 in ([920.0] * 10, [], [920.0] * 299, [920.0] * 301):
        _r39 = _play38(_good38, view=_v39)
        check(_r39['ok'] is None and f'{len(_v39)} widths for 300 pictures' in _r39['reason'], _r39)
    # jumps and swings, with and without data to judge the play with
    _tele39 = [0.0 if q < 70 or 130 <= q < 190 else 1000.0 for q in range(_N38)]
    _flip39 = [0.0 if q in (40, 166) else 1000.0 if q in (102, 230) else 1000.0 * (q % 2) for q in range(_N38)]
    _two39 = [0.0 if q in (40, 166) else 1000.0 if q in (102, 230) else 1000.0 * (q // 2 % 2) for q in range(_N38)]
    _once39 = [0.0 if q < 260 else 1000.0 for q in range(_N38)]
    for _w39 in (_tele39, _flip39, _two39, _once39, [v + 300.0 * (q % 2) for q, v in enumerate(_way38((0, 0), (45, 0), (97, 700), (299, 700)))]):
        check(any('jumps' in f for f in _play38(_w39)['failures']) and _play38(_w39, flights=[_fly38(60, 900, 250, 1000, 250)])['ok'] is False, _play38(_w39))
    _saw39 = [90.0 * abs(q % 20 - 10) for q in range(_N38)]
    check(any('swings' in f for f in _play38(_saw39)['failures']), 'no step is a jump, and it goes to and fro all the time')
    check(any('jumps' in f for f in _play38(_good38, view=[1920.0] + [920.0] * 299)['failures']), 'the width jumps')
    # a cut that is meant, at a hit, is right; so is one that keeps more than half of the window; two soon after each other are not
    _cut39 = [0.0 if q < 87 or 151 <= q < 215 else 900.0 for q in range(_N38)]
    check(_play38(_cut39)['ok'] is True and _play38(_cut39)['hits'] == {'checked': 4, 'outside': 0, 'outside_film': 0, 'cut': []}, _play38(_cut39))
    check(_play38([0.0] * 60 + _good38[60:])['ok'] is True, 'a cut of 288 columns')
    check(any('2 such jumps' in f for f in _play38(_way38((0, 0), (45, 0), (97, 1000), (107, 1000), (161, 0), (171, 0), (225, 1000), (249, 1000)) + [700.0] * 20 + [1000.0] * 30)['failures']), 'there and back in 0.7 s')
    check([qa._window_moves(_np37.array([0.0] * 60 + [x] * 60), _np37.full(120, 920.0), 30.0, h) == [] for x, h in ((460.0, []), (470.0, []), (900.0, [{'f': 75}]), (900.0, [{'f': 76}]))] == [True, False, True, False], 'the limits of a cut')
    # outside the picture, at each side, also when there is no hit
    for _w39, _v39 in (([-300.0] * _N38, 1200.0), ([1000.0] * _N38, 1200.0), ([v - 3.0 for v in _good38], 920.0), ([v + 3.0 for v in _good38], 920.0)):
        for _f39 in (_flights38(), [_fly38(60, 900, 250, 1000, 250)]):
            _r39 = _play38(_w39, view=_v39, flights=_f39)
            check(_r39['ok'] is False and any('outside the picture' in f for f in _r39['failures']), _r39)
    # a far player never counts, also when no near player is tracked: player 1 is lost after the first hit, player 2 is never tracked
    _alone39 = _track38(((1, 200, 500, 400, 1000), (7, 900, 200, 940, 300)))
    _alone39['players']['1'].update({k: v[:60] for k, v in _alone39['players']['1'].items()})
    _r39 = _play38([0.0] * _N38, track=_alone39)
    check(_r39['ok'] is False and _r39['hits']['checked'] == 1 and _r39['lost']['longest_s'] > 2.0, _r39)
    # pictures where nothing is known do not end a stretch and do not count in it: 2.07 s (62 pictures) with the ball outside, in two parts with a second of nothing between them; the ball that is 380 columns further in 0.07 s was not on the way there
    _r39 = _play38([0.0] * _N38, track=_alone39, flights=[_fly38(40, 420, 600, 920, 250), _fly38(72, 1300, 250, 1480, 265), _fly38(135, 1480, 265, 1300, 250)])
    check(_r39['ok'] is False and _r39['lost']['longest_s'] == 2.07 and _r39['known'] < 0.5, _r39)
    # the ball is known and elsewhere: an idle near player in the window is no excuse (player 1 hits once, then the ball stays at the right)
    _right39 = [_fly38(40, 420, 600, 920, 250), _fly38(72, 920, 250, 1300, 265), _fly38(104, 1300, 265, 1100, 250), _fly38(136, 1100, 250, 1300, 265), _fly38(168, 1300, 265, 1100, 250)]
    _r39 = _play38([0.0] * _N38, flights=_right39)
    check(_r39['ok'] is False and _r39['hits']['outside'] == 0 and _r39['lost']['longest_s'] > 4.0, _r39)
    # ... but near his own hit the hitter is enough: the ball is out of the window from frame 52, and that counts from 0.5 s after the hit
    _fast39 = {'pts': [[40 + k, 420.0 + 45.0 * k, 600.0 - 10.0 * k] for k in range(25)], 'body': 0.0}
    _r39 = _play38([0.0] * _N38, flights=[_fast39], dead_frame=64)
    check(_r39['ok'] is True and _r39['hits']['checked'] == 1 and (_r39['lost']['longest_s'], _r39['lost']['at_s']) == (0.3, 1.87), _r39)
    # no near hit in the whole point: not judged, whatever the window shows
    _r39 = _play38([1000.0] * _N38, flights=[_fly38(60, 1400, 250, 1450, 250), _fly38(140, 1450, 250, 1300, 250)])
    check(_r39['ok'] is None and 'no near hit' in _r39['reason'] and not _r39['failures'], _r39)
    # ... but a ball that is seen outside is a failure, with or without a hit
    _r39 = _play38([0.0] * _N38, flights=[_fly38(60, 1400, 250, 1450, 250), _fly38(140, 1450, 250, 1300, 250)])
    check(_r39['ok'] is False and _r39['ball'] == {'known': 0.124, 'inside': 0.0, 'longest_out_s': 1.03, 'at_s': 4.67}, _r39)
    # what must still pass: gaps in the ball with the players in the window, a serve at each side, a lob that leaves the picture at the top
    _side39 = lambda x: _track38(((1, x, 500, x + 200, 1000), (2, 1500, 500, 1700, 1000), (7, 900, 200, 940, 300)))
    _lob39 = [{'pts': [[f + k, a + (b - a) * k / 14.0, c + (d - c) * k / 14.0] for k in range(15)], 'body': 0.0} for f, a, c, b, d in ((40, 420, 600, 700, 10), (120, 1200, 10, 1480, 600))]
    for _r39 in (_play38(_good38, flights=_flights38(skip=(136,))), _play38(_good38, flights=_flights38(skip=(104, 136))),
                 _play38([0.0] * 60 + _good38[60:], track=_side39(0), flights=[_fly38(40, 220, 600, 920, 250)] + _flights38()[1:]),
                 _play38([1000.0] * _N38, track=_track38(((1, 1780, 500, 1980, 1000), (7, 900, 200, 940, 300))), flights=[_fly38(40, 1760, 600, 920, 250), _fly38(100, 920, 250, 1760, 600)]),
                 _play38(_way38((0, 0), (80, 0), (125, 1000), (147, 1000), (160, 0), (299, 0)), flights=_lob39 + [_fly38(168, 420, 600, 920, 250)]),
                 _play38(_good38, flights=[_fly38(40, 420, 600, 920, -50), _fly38(72, 920, -50, 1480, 600)] + _flights38()[2:])):
        check(_r39['ok'] is True, _r39)
    # bad numbers: not judged with the reason, no pass and no crash
    _bad39 = [_play38(_good38, **k) for k in (dict(fps=0), dict(fps=-30), dict(fps='30'), dict(fps=float('nan')), dict(fps=None), dict(fps=True), dict(serve_frame=True), dict(bfps=0), dict(bfps=-30), dict(bfps='x'), dict(width=0), dict(width=-1920),
                                              dict(width='1920'), dict(t0=None), dict(bt0='0'), dict(view=0), dict(view=-920.0), dict(view='920'), dict(view=None), dict(view=True), dict(view=10.0), dict(view=[10.0] + [920.0] * 299),
                                              dict(view=['920'] * 300), dict(serve_frame='30'), dict(serve_frame=-50), dict(serve_frame=float('nan')), dict(dead_frame='bad'))]
    _bad39 += [_play38(v) for v in ('abc', ['a'] * _N38, ['1'] * _N38, [[0.0]] * _N38, [None] * _N38, [0.0, [1.0]], 5.0)]
    check(all(r['ok'] is None and r['reason'] and not r['failures'] for r in _bad39), [r for r in _bad39 if r['ok'] is not None])
    _r39 = _play38(_good38, view=[float('nan')] * _N38)
    check(_r39['ok'] is None and 'no window for each frame' in _r39['reason'], _r39)
    check([qa._each_view(v) for v in ('920', b'920', 920, [920], _np37.array([920.0]), _np37.array(920.0))] == [False, False, False, True, True, False], 'text is no list of widths')

    # the same on a work folder: `checks.play.verdict` alone must say it, because other tools read only that
    for _k39 in (dict(vx=_good38[:40]), dict(vx=_good38[:280]), dict(vx=_tele39), dict(vx=_two39), dict(vx=[-400.0] * _N38, view=1200), dict(vx=[1000.0] * _N38, view=1200)):
        _r39 = _eval38(**_k39)
        check(_r39['checks']['play']['verdict'] == 'FAIL' and _r39['checks']['play']['clips_failed'] == 1, _r39['checks']['play'])
    _r39 = _eval38(lambda put, d: put('reel-tall/01-point0.json', {'t0': 0.0, 't1': 10.0, 'serve_t': 1.0, 'dead': 9.0}), vx=_good38[:280], t1=9.33)
    check(_r39['checks']['play']['verdict'] == 'FAIL', 'the end of the clip in the file that was drawn')
    check(_eval38(vx=_cut39)['checks']['play']['verdict'] == 'PASS', 'a cut at a hit')
    for _k39 in (dict(fps=0), dict(fps='30'), dict(fps=-30), dict(width=0), dict(width='1920'), dict(view=0), dict(view='920'), dict(views=[]), dict(views=[920.0] * 10), dict(views='x'), dict(views=['920'] * 300),
                 dict(t0='x'), dict(t1='x'), dict(serve_frame='x'), dict(serve_frame=-5), dict(vx='abc'), dict(vx=['a'] * 300), dict(vx={'a': 1})):
        _r39 = _eval38(**_k39)
        check(_r39['checks']['play']['verdict'] == 'NOT JUDGED' and _r39['ok'] is False and _r39['checks']['play']['clips_not_judged'] == 1 and any('[c0 play]' in f for f in _r39['not_judged']), (_k39, _r39['not_judged'], _r39['failures']))
    # a clip starts at 0.0 in the follow file, whatever the point says
    _pts39 = lambda **k: _spoil38('points.json', {'points': [{**{'id': 'c0', 'start_t': 0.0, 'end': 10.0, 'serve_t': 1.0, 'dead_t': 9.0, 'hits': []}, **k}]})
    check(_eval38(_pts39(start_t=5.0))['checks']['clips']['c0']['play']['hits']['checked'] == 4, 't0 is 0.0')
    # the counts are right when a follow file is broken or missing, and another check that stops says nothing about the play
    for _s39, _w39 in (('{"vx": [1', ('NOT JUDGED', 1, 0, 1)), ('[1, 2]', ('NOT JUDGED', 1, 0, 1)), (None, ('FAIL', 1, 1, 0))):
        _p39 = _eval38(_spoil38('reel-tall/follow/01-point0.follow.json', _s39))['checks']['play']
        check((_p39['verdict'], _p39['clips'], _p39['clips_failed'], _p39['clips_not_judged']) == _w39, _p39)
    _r39 = _eval38(_pts39(serve_t=None))
    check(_r39['checks']['play']['verdict'] == 'PASS' and _r39['checks']['play']['clips_not_judged'] == 0 and _r39['verdict'] != 'PASS' and any(f.startswith('[c0 other]') for f in _r39['not_judged']), (_r39['checks']['play'], _r39['not_judged']))
    # a clip whose checks stop before the play check is not judged, and it counts
    _keep39, qa.check_replay_merit = qa.check_replay_merit, lambda *a, **k: 1 / 0
    try:
        for _run39 in (None, qa.preflight_reel):
            _p39 = _eval38(run=_run39)['checks']['play']
            check((_p39['verdict'], _p39['clips'], _p39['clips_not_judged']) == ('NOT JUDGED', 1, 1), _p39)
    finally:
        qa.check_replay_merit = _keep39
    # the summary is made last: a broken file that only the ending reads counts too
    _r39 = _eval38(_spoil38('reel-tall/02-card.json', '{broken'))
    check(_r39['checks']['play']['verdict'] == 'NOT JUDGED' and any('02-card.json is broken' in f for f in _r39['not_judged']), _r39['checks']['play'])
    # no points: the check before the drawing says it too, and `--strict` ends with 1
    _r39 = _eval38(_spoil38('points.json', {'points': []}), run=qa.preflight_reel)
    check(_r39['ok'] is False and _r39['verdict'] != 'PASS' and _r39['checks']['play']['verdict'] == 'NOT JUDGED' and any('no points' in f for f in _r39['not_judged']), _r39)

    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        check(_eval38(_spoil38('points.json', {'points': []}), run=lambda d: qa.main(['--work', d, '--preflight', '--strict', '--layouts', 'tall'])) == 1, 'strict')

    # 40. Faults that the tests did not see at first.
    # a "flight" on the body of a player is no hit; in a ball3d file it is one, because that file has none of them
    _body40 = _fly38(50, 300, 700, 340, 760)
    check(_play38(_good38, flights=_flights38() + [_body40])['hits']['checked'] == 4 and _play38(_good38, flights=_flights38() + [_body40], body_free=True)['hits']['checked'] > 4, 'a flight on a body')

    def _ball3d40(put, d):
        os.makedirs(os.path.join(d, 'match', 'ball3d'))
        _np37.savez(os.path.join(d, 'match', 'ball3d', 'c0.npz'), flights=json.dumps(_flights38() + [_body40]), t0=0.0, fps=30.0)

    check(_eval38(_ball3d40)['checks']['clips']['c0']['play']['hits']['checked'] == _play38(_good38, flights=_flights38() + [_body40], body_free=True)['hits']['checked'], 'ball3d has no flights on a body')
    # a hit that is only heard: the wrist of player 1 swings at 2.0 s, and the window is at the other side
    _wrist40 = _track38()
    for _i40, _r40 in _wrist40['players'].items():
        _r40['kp'] = [[[300.0 + (60.0 * (q - 56) if _i40 == '1' and 56 <= q <= 64 else 0.0), 700.0, 0.9]] * 17 for q in range(_N38)]
    _heard40 = [_play38([1000.0] * _N38, track=_wrist40, flights=[_fly38(200, 920, 250, 1480, 600)], hits_s=h)['hits'] for h in ([2.0], [])]
    check([(h['checked'], h['outside']) for h in _heard40] == [(2, 1), (1, 0)] and _heard40[0]['cut'][0]['by'] == 'sound', _heard40)
    check(_play38([max(v, 250.0) for v in _good38])['hits']['outside'] == 0, 'exactly three quarters of the body are enough')
    # players without a name: a near one is a hitter, a far one is no near player
    _nameless40 = lambda zone, *b: {'fps': 30.0, 't0': 0.0, 'players': {}, 'unlabelled': [{'id': -1, **zone, 'f': list(range(_N38)), 'box': [[float(v) for v in b]] * _N38, 'head': [[float(b[0]), float(b[1])]] * _N38}]}
    check(_play38([1000.0] * _N38, track=_nameless40({}, 200, 500, 400, 1000))['hits']['outside'] >= 1, 'a near player without a name')
    _r40 = _play38(_good38, track=_nameless40({'zone': 'far'}, 200, 500, 400, 1000))
    check(_r40['ok'] is None and 'no near player' in _r40['reason'], _r40)
    # between the hits the ball alone is enough, and a short gap in it does not count: player 1 hits, then the ball is in the middle, and the window follows
    _mid40 = lambda gap: _play38(_way38((0, 0), (60, 0), (75, 500), (299, 500)), flights=[_fly38(40, 420, 600, 900, 400)] + [_fly38(f, *((1100, 400, 900, 400) if i % 2 else (900, 400, 1100, 400))) for i, f in enumerate(range(70 + gap, 230, 30 + gap))], dead_frame=230, max_lost_s=0.3)
    check([_mid40(g)['ok'] for g in (1, 12)] == [True, True] and _mid40(25)['ok'] is False, [_mid40(g) for g in (1, 12, 25)])
    check(_play38([0.0] * _N38, flights=[_fly38(60, 920, 250, 1480, 600)])['near_signs'] == {'count': 1, 'outside': 1}, 'the end of a flight is a sign too')
    # a film 2400 wide in a work folder: the width of the follow file counts
    def _wide40(put, d):
        put('tracks/c0.json', _track38(k=1.25))
        _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps(_fl38), t0=0.0, fps=30.0)

    check(_eval38(_wide40, vx=[1.25 * v for v in _good38], view=1150, width=2400.0)['checks']['play']['verdict'] == 'PASS' and _eval38(_wide40, vx=[1.25 * v for v in _good38], view=1150)['checks']['play']['verdict'] == 'FAIL', 'the width of the film')

    # the ball file has sightings that its linker dropped: the check of the work folder reads them too (the ball stays at the right, the window is at the left)
    _late40 = _np37.zeros((_N38, 14, 8))
    for q in range(24):
        _late40[104 + q, 0, :3] = 2.0 * (1300.0 + 16.0 * q), 2.0 * (600.0 - 14.0 * q), 230.0

    def _cand40(more):
        def put_it(put, d):
            put('tracks/c0.json', _track38(k=2.0))
            _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps([{**fl, 'pts': [[p[0], 2.0 * p[1], 2.0 * p[2]] for p in fl['pts']]} for fl in _flights38()[:1]]), t0=0.0, fps=30.0, **more)
        return _eval38(put_it, vx=[0.0] * _N38, view=1840, width=3840.0)['checks']['clips']['c0']['play']['failures']
    check([any('ball is outside the window for 0.8s from +3.5s' in f for f in _cand40(m)) for m in ({}, {'cand': _late40})] == [False, True], (_cand40({}), _cand40({'cand': _late40})))

    # the check before the drawing: a hitter whom the older planner loses is in the list of failures, and hits after the end do not count
    def _cross40(put, d):
        put('tracks/c0.json', _track38(((1, 50, 500, 250, 1000), (2, 1670, 500, 1870, 1000), (7, 900, 200, 940, 300))))
        fl = [{'pts': [[f + k, a + (b - a) * k / 44.0, 600.0] for k in range(45)], 'body': 0.0} for f, a, b in ((30, 270, 1650), (76, 1650, 270), (122, 270, 1650), (168, 1650, 270), (214, 270, 1650))]
        _np37.savez(os.path.join(d, 'match', 'ball', 'c0.npz'), flights=json.dumps(fl), t0=0.0, fps=30.0)

    _r40 = _eval38(_cross40, run=qa.preflight_reel)
    check(_r40['checks']['play']['verdict'] == 'FAIL' and any(f.startswith('[c0 play] hitter outside') for f in _r40['failures']), _r40['failures'])
    _dead40, _real40 = [], qa._play_of_clip
    qa._play_of_clip = lambda *a, **k: _dead40.append(k.get('dead_frame')) or _real40(*a, **k)
    try:
        _r40 = _eval38(_pts39(dead_t=3.0, end=5.0), run=qa.preflight_reel)
    finally:
        qa._play_of_clip = _real40
    check(len(_dead40) == 1 and _dead40[0] is not None and _r40['checks']['clips']['c0']['play']['hits']['checked'] < 4, (_dead40, _r40['checks']['play']))
    _lay40, _keep40 = [], qa.preflight_reel
    qa.preflight_reel = lambda *a, **k: _lay40.append(k.get('layouts')) or qa._result([], [], {})
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            qa.main(['--work', 'none', '--preflight', '--layouts', 'wide'])
    finally:
        qa.preflight_reel = _keep40
    check(_lay40 == [['wide']], _lay40)

if _np37:
    # 41. The two moments of a real reel that the check passed: the ball goes to a player who is outside the wide picture.
    #     Player 2 hits (frame 40), the ball goes to the far side and comes to the left (72 to 86), where nobody is tracked, and
    #     a pattern on the shirt of player 2 looks like a flight (118 to 133). No window can show the player outside the film, but the window has a
    #     place at that hit: the left side. The window that waits at the right is not there, and it loses the ball on its way there too.
    _one41 = _track38(((2, 1500, 500, 1700, 1000), (7, 900, 200, 940, 300)))
    _shirt41 = {'pts': [[f, 1600.0 - 2.0 * (f - 118), 640.0] for f in range(118, 134)], 'body': 1.0}
    _to_left41 = {'pts': [[72 + k, 900.0 - 20.0 * k, 250.0 + 9.0 * k] for k in range(15)], 'body': 0.0}
    _slow41 = lambda step: {'pts': [[72 + k, 900.0 - step * k, 250.0 + 9.0 * k] for k in range(15)], 'body': 0.0}
    _play41 = lambda vx, fl=(), to=_to_left41, **kw: _play38(vx, track=_one41, flights=[_fly38(40, 1480, 600, 920, 250), to, *fl], **{'dead_frame': 170, **kw})
    _wait41, _go41, _back41 = [1000.0] * _N38, _way38((0, 1000), (50, 1000), (72, 700), (100, 0), (299, 0)), _way38((0, 1000), (50, 1000), (72, 700), (100, 0), (106, 0), (150, 1000), (299, 1000))
    _aside41 = lambda gap: {'frame': 105, 't_s': 3.5, 'player': None, 'note': 'outside the film', 'side': 'left', 'missing_px': gap, 'ok': gap <= 160}
    _r41 = _play41(_wait41, [_shirt41], body_free=True)
    check(_r41['ok'] is False and len(_r41['failures']) == 2 and _r41['failures'][0] == 'a hit beyond the left side of the film at +3.5s and the window 1000..1920 is 1000 columns from that side' and 'the ball is outside the window for 1.1s from +2.2s' in _r41['failures'][1]
          and _r41['hits'] == {'checked': 1, 'outside': 0, 'outside_film': 1, 'cut': [_aside41(1000)]}, _r41)
    _r41 = _play41(_go41)          # it goes with the ball to the side of the film, and waits there: nobody saw the ball come back, and that is no lost play
    check(_r41['ok'] is True and _r41['hits'] == {'checked': 1, 'outside': 0, 'outside_film': 1, 'cut': [_aside41(0)]} and _r41['ball']['inside'] > 0.9 and _r41['ball']['longest_out_s'] < 0.2, _r41)
    check(_r41['blind']['at_s'] == 3.27, f'the time after the ball left the film is for the eye: that hit judges nothing {_r41}')
    _r41 = _play41(_back41)          # it goes back to the near player in the film, and no sign says that the ball did
    check(_r41['ok'] is False and len(_r41['failures']) == 1 and _r41['failures'][0].startswith('the window moved blind from +3.8s to +5.0s'), _r41)
    # both sides of the line. The ball a little slower: worked out, it is 12 columns inside the film at the hit, and not 12 columns outside it. There somebody
    # hits whom nobody tracked, and a window can show the place: the one that does not have it fails, as before
    _short41 = _way38((0, 1000), (50, 1000), (72, 700), (88, 250), (96, 250), (140, 1000), (299, 1000))
    _r41 = [_play41(w, to=_slow41(step)) for step in (7.5, 7.3) for w in (_short41, _go41)]
    check([(r['ok'], r['hits']['checked'], r['hits']['outside'], r['hits']['outside_film']) for r in _r41] == [(False, 1, 0, 1), (True, 1, 0, 1), (False, 2, 1, 0), (True, 2, 0, 0)] and 'beyond the left side of the film at +3.5s and the window 403..1323 is 403 columns' in _r41[0]['failures'][0], _r41)
    check(_r41[2]['failures'][0].startswith('hitter outside at +3.5s: 0% of a player in the picture whom nobody tracked (x=0..160) is in the window'), _r41[2])
    _inside41 = _slow41(7.3)
    # the ball where its place is known: outside for 0.5 s is a way that a smooth window needs, longer is a failure; 1.8 s was the old limit
    _swing41 = lambda a, b: _play38([v if not a <= q < b else 1000.0 for q, v in enumerate([0.0] * _N38)], track=_track38(((1, 200, 500, 400, 1000), (7, 900, 200, 940, 300))),
                                    flights=[_fly38(40, 420, 600, 700, 250), _fly38(72, 700, 250, 900, 250)], dead_frame=140)
    _r41 = [_swing41(80, 80 + k) for k in (15, 16)]
    check([(r['ball']['longest_out_s'], any('its place is known' in f for f in r['failures'])) for r in _r41] == [(0.5, False), (0.53, True)], _r41)
    # a ball at the very side of the picture is in a window at that side, whatever the last decimals say; two columns further it is not
    _side41 = [_play38([0.0] * _N38, view=1100.0 - k, flights=[_fly38(40, 420, 600, 1000, 250), {'pts': [[72 + q, 1100.0 - 3.0 * q, 250.0 - 5.0 * q] for q in range(31)], 'body': 0.0}], dead_frame=110)['ball']['inside'] for k in (0.001, 0.9, 2.0)]
    check(_side41[0] == _side41[1] == 1.0 and _side41[2] < 1.0, _side41)
    # the sure sightings that the linker of the ball file dropped (`strong`) are places of the ball: a window that does not go there fails
    _late41 = {'pts': [[104 + q, 1480.0 + 10.0 * q, 600.0 - 12.0 * q] for q in range(31)], 'body': 0.0}
    _r41 = [_play38([0.0] * _N38, flights=_flights38()[:1], dead_frame=140, strong=s) for s in ((), (_late41,))]
    check(not any('its place is known' in f for f in _r41[0]['failures']) and any('its place is known' in f for f in _r41[1]['failures']), _r41)
    _r41 = _play38([0.0] * _N38, view=1840.0, width=3840.0, track=_track38(k=2.0), flights=[{**fl, 'pts': [[p[0], 2.0 * p[1], 2.0 * p[2]] for p in fl['pts']]} for fl in _flights38()[:1]], dead_frame=140,
                   strong=({**_late41, 'pts': [[p[0], 2.0 * p[1], 2.0 * p[2]] for p in _late41['pts']]},))
    check(any('its place is known' in f for f in _r41['failures']), _r41)
    # from 0.3 s before the hit to 0.3 s after it: the hitter is wholly inside at the hit, and gone 0.1 s later
    _leave41 = lambda k: _play38(_way38((0, 0), (40 + k, 0), (41 + k, 390), (299, 390)), dead_frame=60, flights=_flights38()[:1])
    _r41 = [_leave41(k) for k in (3, 8)]
    check([(r['hits']['outside'], r['hits']['cut'][0]['round_in']) for r in _r41] == [(1, 0.68), (0, 0.95)] and any('hitter outside round +1.3s' in f for f in _r41[0]['failures']), _r41)
    # a heard hit that no near player made is judged: by the ball, else by the players who swing; and it is counted when there is nothing
    _swing_t = lambda **who: lambda track, hf, t0, fps=30.0: {q: {int(k[1:]): v for k, v in who.items()} for q in hf} if who else {}
    import tallfollow as _tf41
    _real41 = _tf41.wrist_speeds_at_hits
    try:
        _tf41.wrist_speeds_at_hits = _swing_t(p7=0.2, p1=0.01, p2=0.01)
        _h41 = lambda vx, t, **kw: _play38(vx, hits_s=[t], **kw)['heard']
        check(_h41(_good38, 71 / 30.0) == {'count': 1, 'by_hitter': 0, 'by_ball': 1, 'by_players': 0, 'outside': 0, 'outside_film': 0, 'not_judged': 0, 'not_judged_at_s': []}, _h41(_good38, 71 / 30.0))
        _r41 = _play38([1000.0] * _N38, hits_s=[71 / 30.0])
        check(_r41['heard']['outside'] == 1 and any('a hit is heard at +2.4s and the ball (x=9' in f for f in _r41['failures']), _r41)
        # The ball is seen up to a floor bounce beside player 1 (1.3 s); after that its place is only worked out, near player 1. Player 2 swings clearly at
        # 2.1 s: a window that stays with the worked-out ball misses that hit. (The planner once made that error, and the check had the same facts.)
        _bounce42 = [{'pts': [[25 + q, 700.0 - 24.0 * q, 250.0 + 28.0 * q] for q in range(16)], 'body': 0.0}, _fly38(100, 920, 250, 420, 600)]
        _r42 = lambda x, hits=(63 / 30.0,), who=None, track=None: (setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(**(who or {'p1': 0.01, 'p2': 0.1, 'p7': 0.01}))),
                                                                   _play38([x] * _N38, hits_s=list(hits), flights=_bounce42, dead_frame=130, track=track))[1]
        _says42 = lambda r: [f for f in r['failures'] if 'a hit is heard' in f]
        _h42 = _r42(0.0)
        check([h['f'] for h in _tf41.near_hits(_bounce42[:1], [{1: [200, 500, 400, 1000]}] * _N38, far=(7,))] == [40] and _h42['heard']['by_players'] == 1
              and _says42(_h42) == ['a hit is heard at +2.1s and the players who swing are outside the window 0..920'], _h42)
        check(not _says42(_r42(1000.0)), 'the window has the player who swings')
        check(_r42(0.0, who={'p1': 0.01, 'p2': 0.047, 'p7': 0.01})['heard']['not_judged'] == 1, 'hardly a swing, but the fastest wrist, and that near player is not in the window at all: a worked-out ball in the window does not pass that hit')
        check(_r42(0.0, who={'p1': 0.01, 'p2': 0.01, 'p7': 0.2})['heard']['by_ball'] == 1, 'nor does a far player who swings say where the ball is')
        _bounce42.append({'pts': [[52 + q, 600.0 + 10.0 * q, 300.0 + 6.0 * q] for q in range(20)], 'body': 0.0})
        check(_r42(0.0)['heard']['not_judged'] == 1 and not _says42(_r42(0.0)), 'the ball is SEEN at that moment, elsewhere, and in the window: no failure, and no pass for the near player who swings and is not in it')
        check(_r42(0.0, who={'p1': 0.1, 'p2': 0.01, 'p7': 0.01})['heard']['by_ball'] == 1, 'the near player who swings is in the window: the ball decides')
        _bounce42.pop()
        # The ball was seen last beside the far player, who swings at the sound as fast as player 1 does: a far hit for the planner, and player 1 may be outside the window. The check does not pass it by that player: with so small a far wrist nobody knows.
        # A true hit of player 1 outside the window still fails: with a clear lead of that wrist, or when the ball was not seen over there.
        _far45 = lambda x, y, at=800.0, **who: (setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(**{'p2': 0.01, **who})),
                                                _play38([at] * _N38, hits_s=[100 / 30.0], flights=[_fly38(60, 1200, 420, x, y), _fly38(200, 920, 250, 1480, 600)], dead_frame=245))[1]
        _r45 = _far45(920, 320, p1=0.062, p7=0.06)
        check(_r45['ok'] is True and (_r45['hits']['checked'], _r45['hits']['outside'], _r45['heard']['count'], _r45['heard']['by_players'], _r45['heard']['not_judged']) == (1, 0, 1, 0, 1), _r45)
        check(any('the players who swing are outside the window 1000..1920' in f for f in _far45(920, 320, at=1000.0, p1=0.062, p7=0.06)['failures']), 'a window with neither of the two still fails')
        for _r45 in (_far45(920, 320, p1=0.1, p7=0.06), _far45(700, 450, p1=0.062, p7=0.06)):
            check(_r45['hits']['outside'] == 1 and any('hitter outside at +3.3s: 0% of player 1' in f and 'known from the sound' in f for f in _r45['failures']), _r45)
        # Player 2 hits at 2.0 s, the ball goes over the net, and at 3.2 s it starts beside the far player: the sound at 2.9 s is of that one, and not of player 1, whose wrist moves.
        # The check asks for the far player then. Without the start at the far side it is a hit of player 1, and a window without that player fails.
        _far46 = lambda at, start=920, track=None, view=920.0: (setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.06, p2=0.019, p7=0.032)),
                                        _play38([at] * _N38, view=view, hits_s=[87 / 30.0], flights=[{'pts': _fly38(60, 1480, 600, 440, -100)['pts'][:15], 'body': 0.0}, _fly38(96, start, 280, 600, 700)], dead_frame=150, track=track))[1]
        _says46 = lambda r: [f for f in r['failures'] if '+2.9s' in f]
        _r46 = [_far46(800.0), _far46(1000.0), _far46(800.0, start=1300)]
        check(not _says46(_r46[0]) and (_r46[0]['heard']['count'], _r46[0]['heard']['by_players'], _r46[0]['heard']['outside']) == (1, 1, 0), _r46[0])
        check(_says46(_r46[1]) == ['a hit is heard at +2.9s and the players who swing are outside the window 1000..1920'], ('the far player at 900 to 940 is not in it', _r46[1]))
        check(any('hitter outside at +2.9s: 0% of player 1' in f and 'known from the sound' in f for f in _says46(_r46[2])), _r46[2])
        _hid46 = _track38()
        _hid46['players']['7'] = {k: [x for q, x in enumerate(v) if not 60 <= q <= 93] for k, v in _hid46['players']['7'].items()}
        _r46 = _far46(1000.0, track=_hid46)
        check(not _says46(_r46) and _r46['heard']['not_judged_at_s'] == [2.9], ('nobody knows where that far player stood: not judged, and it says so', _r46))
        check(_says46(_far46(0.0, view=800.0)) == ['a hit is heard at +2.9s and the players who swing are outside the window 0..800'], 'the near player whose wrist moved is in it, the far one is not')
        # the ball is seen up to 0.17 s before the sound and again 0.17 s after it: a line over that short gap is a place that is known, and it decides
        setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.06, p2=0.019, p7=0.032))
        _r46 = _play38([930.0] * _N38, hits_s=[87 / 30.0], flights=[{'pts': _fly38(60, 1480, 600, 845, 137)['pts'][:23], 'body': 0.0}, _fly38(92, 920, 280, 600, 700)], dead_frame=150)
        check(not _says46(_r46) and (_r46['heard']['by_ball'], _r46['heard']['by_players'], _r46['heard']['outside']) == (1, 0, 0), _r46)
        # the ball's place at the sound is only worked out, and it is in the window; the far player who has the sound is not: that one decides
        setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.06, p2=0.015, p7=0.025))
        _road46 = lambda at: _play38([at] * _N38, hits_s=[66 / 30.0], track=_track38(((1, 200, 480, 400, 1000), (2, 1400, 480, 1600, 1000), (7, 500, 200, 540, 330))), serve_frame=0, dead_frame=150, body_free=True,
                                     flights=[{'pts': [[f0 + k, x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n] for k in range(n + 1)], 'body': 0.0} for f0, n, x0, y0, x1, y1 in
                                              ((36, 4, 1480, 600, 1300, 300), (46, 10, 1150, 310, 1150, 820), (83, 15, 520, 280, 1480, 600))])
        _r46 = _road46(800.0)
        check(_r46['heard']['by_players'] == 1 and any('a hit is heard at +2.2s and the players who swing are outside the window 800..1720' in f for f in _r46['failures']), _r46)
        check(not any('+2.2s' in f for f in _road46(400.0)['failures']), 'a window with that far player')
        # A sound at 6.0 s while the ball of the next court goes by, high and flat at the right side of the film (`tallfollow._next_court`): it does not say where the play is. The clip has a sure way, which once gave that ball its place back.
        # Our own ball at the same side, a little lower or not so flat, or with a sure way of its own, still decides: a window without it fails.
        setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.01, p2=0.01, p7=0.01))
        _sure47 = lambda f, x, y, dx, dy: {'pts': [[f + k, x + dx * k, y + dy * k] for k in range(14)], 'body': 0.0}
        _unseen48 = _tf41.unseen_hits
        _next47 = lambda y=440.0, dy=-1.0, at=0.0, more=(): _play38([at] * _N38, hits_s=[6.0], track=_track38(((1, 200, 500, 400, 1000), (7, 900, 200, 940, 300))), flights=[_fly38(40, 420, 600, 920, 250), _sure47(172, 1720.0, y, 9.0, dy)],
                                                                    strong=[_sure47(110, 900.0, 420.0, -25.0, 12.0), *more], dead_frame=240)
        _says47 = lambda r: [f for f in r['failures'] if '+6.0s' in f]
        _r47 = _next47()
        check(not _says47(_r47) and (_r47['heard']['count'], _r47['heard']['by_ball'], _r47['heard']['not_judged_at_s']) == (1, 0, [6.0]), _r47)
        for _r47 in (_next47(y=480.0), _next47(dy=-7.0), _next47(more=[_sure47(174, 1738.0, 438.0, 9.0, -1.0)])):
            check(_r47['heard']['outside'] == 1 and len(_says47(_r47)) == 1 and 'and the ball (x=1' in _says47(_r47)[0] and 'is outside the window 0..920' in _says47(_r47)[0], _r47)
        check(not _says47(_next47(y=480.0, at=1000.0)), 'a window that has our ball')
        # 48. The hitter at the side of the film. Player 1 is at the left, the ball leaves at the right (frame 70) and comes back from there (80): somebody hit it outside, and the window stands there from before to after
        _left48 = _track38(((1, 200, 500, 400, 1000), (7, 900, 200, 940, 300)))
        _pts48 = lambda f, x, y, dx, dy, n: {'pts': [[f + k, x + dx * k, y + dy * k] for k in range(n)], 'body': 0.0}
        _out48 = [_pts48(60, 1060.0, 293.0, 50.0, 12.0, 11), _pts48(80, 1650.0, 271.0, -54.0, -6.0, 8)]
        setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.01, p7=0.01))
        _side48 = lambda vx, hits=(), fl=_out48, **kw: _play38(vx, track=_left48, flights=[_fly38(20, 420, 600, 920, 250), *fl], hits_s=[q / 30.0 for q in hits], **{'dead_frame': 100, 'serve_frame': 10, **kw})
        _beyond48 = lambda r: [f for f in r['failures'] if 'beyond the right side' in f]
        check([len(_beyond48(_side48([x] * _N38))) for x in (1000.0, 845.0, 835.0, 0.0)] == [0, 0, 1, 1], ('at that side, or at most 160 columns from it', _side48([835.0] * _N38)))
        check(_side48([1000.0] * _N38)['hits']['outside_film'] == 1 and _beyond48(_side48([0.0] * _N38)) == ['a hit beyond the right side of the film at +2.5s and the window 0..920 is 1000 columns from that side'], _side48([0.0] * _N38))
        # a hit that is not heard: at one moment while the ball is away; a heard one: at the sound. And never away for longer than 0.5 s while the ball is there
        _late48 = [600.0] * 78 + [1000.0] * (_N38 - 78)
        check([len(_beyond48(_side48(_late48, hits=h))) for h in ((), (74,))] == [0, 1], (_side48(_late48), _side48(_late48, hits=(74,))))
        _long48 = [_out48[0], _pts48(100, 1650.0, 271.0, -54.0, -6.0, 8)]
        _r48 = [_side48([700.0] * k + [1000.0] * (_N38 - k), hits=(97,), fl=_long48, dead_frame=115) for k in (85, 87)]
        check([len(_beyond48(r)) for r in _r48] == [0, 1] and 'the window is away from that side for 0.6s from +2.3s, while the ball is there' in _beyond48(_r48[1])[0], _r48)
        # while it waits at that side nobody says that the play is lost, though the only near player who is tracked is not in the window
        _dark48 = [_pts48(200, 1650.0, 271.0, -54.0, -6.0, 8)]
        _r48 = [_side48([x] * _N38, fl=_dark48, serve_frame=140, dead_frame=215)['lost']['longest_s'] for x in (1000.0, 500.0)]
        check(_r48[0] < 0.2 < 1.0 < _r48[1], _r48)

        # nobody in the picture swings, and the track of the one who is missing ended long ago: nobody knows where the hitter is. Just before: outside the film
        def _gone48(end, x):
            t = _track38(((1, 200, 500, 400, 1000), (2, 1760, 500, 1920, 1000), (7, 900, 200, 940, 300)))
            t['players']['2'] = {k: v[:end] for k, v in t['players']['2'].items()}
            return _play38([x] * _N38, track=t, flights=[_fly38(20, 420, 600, 920, 250)], hits_s=[4.0], serve_frame=10, dead_frame=150)
        _r48 = [_gone48(end, x) for end in (90, 60) for x in (1000.0, 0.0)]
        check([(r['hits']['outside_film'] + r['heard']['outside_film'], r['heard']['not_judged_at_s'], len(_beyond48(r))) for r in _r48] == [(1, [], 0), (1, [], 1), (0, [4.0], 0), (0, [4.0], 0)], _r48)
        # ... also when only the check itself finds that hit
        _tf41.unseen_hits, _asked48 = lambda *a, **k: _asked48.append(1) or ([{'f': 120, 'way': 1920.0, 'lost': True}] if len(_asked48) % 2 == 0 else []), []
        try:
            _r48 = _gone48(90, 0.0)
        finally:
            _tf41.unseen_hits = _unseen48
        check(_r48['heard']['not_judged_at_s'] == [4.0] and _r48['heard']['outside_film'] == 0, _r48)
        # ... and when only the plan knew that: the players who swing do not judge it
        _known48 = _tf41.known_play
        setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.01, p7=0.1))
        try:
            _r48 = [_play38([0.0] * _N38, flights=[_fly38(20, 420, 600, 920, 250)], hits_s=[4.0], serve_frame=10, dead_frame=122)]
            _tf41.known_play = lambda *a, **k: {**_known48(*a, **k), 'lost': [120]}
            _r48 += [_play38([0.0] * _N38, flights=[_fly38(20, 420, 600, 920, 250)], hits_s=[4.0], serve_frame=10, dead_frame=122)]
        finally:
            _tf41.known_play = _known48
            setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.01, p7=0.01))
        check([(r['heard']['by_players'], r['heard']['not_judged_at_s']) for r in _r48] == [(1, []), (0, [4.0])], _r48)

        # the near player who hits is asked for, whoever else is in the window: here the far player, and the ball too. A swing that a far player shares says nothing
        _who48 = lambda x, ball=(), **who: (setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(**{'p1': 0.01, 'p7': 0.01, **who})), _play38([x] * _N38, flights=[_fly38(20, 420, 600, 920, 250), *ball], hits_s=[4.0], serve_frame=10, dead_frame=130))[1]
        _near48, _none48 = _tf41.near_hits, lambda *a, **k: [h for h in _near48(*a, **k) if h['f'] != 120]
        _tf41.near_hits = _none48           # the hit that only a wrist shows is not a known one here
        try:
            _r48 = [_who48(x, p2=0.1) for x in (800.0, 610.0, 740.0)]
            check([(r['heard']['by_hitter'], r['heard']['outside'], r['hitter']['known']) for r in _r48] == [(1, 0, 2), (1, 1, 2), (1, 0, 2)], _r48)
            check('a hit is heard at +4.0s and 85% of player 2, who swings (x=1500..1700), is outside the window 610..1530' in _r48[1]['failures'], _r48[1])
            _ball48 = [_pts48(117, 1230.0, 500.0, 0.5, 1.0, 8)]
            check([(r['heard']['by_hitter'], r['heard']['outside']) for r in (_who48(400.0, _ball48, p2=0.1),)] == [(1, 1)], 'the ball is in the window, near that player, and the player is not')
            check(_who48(610.0, p2=0.1, p7=0.08)['heard']['by_hitter'] == 0, 'a far player swings nearly as fast')
        finally:
            _tf41.near_hits = _near48
            setattr(_tf41, 'wrist_speeds_at_hits', _swing_t(p1=0.01, p2=0.01, p7=0.01))

        # the ball flies to player 2: that one is in the window until the hit, and a window between the two near players, with the ball in it, fails
        _to48 = [_pts48(60, 920.0, 280.0, 14.0, 13.0, 22)]
        _hits48 = lambda hold: [{'f': 100, 'pid': 2, 'lo': 1500.0, 'hi': 1700.0, 'ball': None, 'w': 10.0, 'road': True, 'way': 1600.0, 'hold': hold}]
        _known48 = _tf41.known_play
        def _flies48(hold, vx, heard=True):
            _tf41.known_play = lambda *a, **k: {**_known48(*a, **k), 'hits': _hits48(hold)}
            try:
                return _play38(vx, flights=_to48, hits_s=[100 / 30.0] if heard else [], serve_frame=10, dead_frame=130)
            finally:
                _tf41.known_play = _known48
        _come48 = lambda k: [600.0] * k + [900.0] * (_N38 - k)
        _r48 = [_flies48((60, 105), _come48(k)) for k in (75, 76)]
        check([[f for f in r['failures'] if 'the ball flies to player 2' in f] for r in _r48] == [[], ['the ball flies to player 2 and the middle of that player is outside the window for 0.5s from +2.0s (limit 0.5s)']] and _r48[1]['hits']['outside'] == 1, _r48)
        check(not any('flies to' in f for f in _flies48((60, 105), _come48(90), heard=False)['failures']), 'a hit that is worked out and not heard: nobody may play that ball')

        # how blind the check was: the share of all hits that were judged by the one who hit
        _r48 = _side48([1000.0] * _N38, hits=(74, 95))
        check(_r48['hitter'] == {'hits': 3, 'known': 2, 'share': 0.6667, 'shown': 0, 'far': 0, 'not_judged': None} and _r48['heard']['by_ball'] + _r48['heard']['not_judged'] == 1, _r48)
        _p48 = qa._play_summary({'c0': {'play': _r48}, 'c1': {'play': _play38(_good38)}, 'c2': {'play': qa._not_judged('no ball data')}}, [], [])
        check(_p48['hits_judged_by_hitter'] == round(6 / 7.0, 4) and '86% of all hits judged by the hitter' in qa.play_line(_p48), (_p48, qa.play_line(_p48)))
        check('no hit judged by the hitter' in qa.play_line(qa._play_summary({'c2': {'play': qa._not_judged('no ball data')}}, [], [])), 'nothing to count')
        check(qa.PLAY_SURE_SWING == _tf41.SURE_SWING and (qa.PLAY_SIDE_ROOM, qa.PLAY_SIDE_ROOM) == (160.0, _tf41.EDGE_ROOM), 'the plan and the check have the same numbers')
        # the first hit is heard too: the ball does not come back so soon, that swing is a hand that shades the eyes
        check(not _says42(_r42(0.0, hits=(40 / 30.0, 63 / 30.0))), 'soon after a hit that is heard')
        # nobody in the picture swings, and player 2 went out at the right: there the hit was, outside the film, whatever the worked-out place is: the window at the right side has it, the one at the left does not
        _gone42 = _track38(((1, 200, 500, 400, 1000), (2, 1760, 500, 1920, 1000), (7, 900, 200, 940, 300)))
        _gone42['players']['2'] = {k: v[:70] for k, v in _gone42['players']['2'].items()}
        _r43 = [_r42(x, hits=(78 / 30.0,), who={'p1': 0.01, 'p7': 0.01}, track=_gone42) for x in (0.0, 1000.0)]
        _out43 = lambda r: [(c['t_s'], c['ok']) for c in r['hits']['cut'] if c.get('note') == 'outside the film']
        check([(r['heard']['count'], _out43(r), any('beyond the right side of the film at +2.6s' in f for f in r['failures'])) for r in _r43] == [(0, [(2.6, False)], True), (0, [(2.6, True)], False)], _r43)
        # when the known hits do not have it (the first two questions of each clip), the check itself still finds it (the third one)
        _unseen43, _calls43 = _tf41.unseen_hits, []
        _tf41.unseen_hits = lambda *a, **k: _calls43.append(1) or (_unseen43(*a, **k) if len(_calls43) % 3 == 0 else [])
        try:
            _r43 = [_r42(x, hits=(78 / 30.0,), who={'p1': 0.01, 'p7': 0.01}, track=_gone42) for x in (0.0, 1000.0)]
        finally:
            _tf41.unseen_hits = _unseen43
        check([(r['heard']['count'], r['heard']['outside_film'], r['heard']['by_players'], r['heard']['outside'], len(_says42(r))) for r in _r43] == [(1, 1, 0, 1, 0), (1, 1, 0, 0, 0)] and _out43(_r43[0]) == [(2.6, False)], _r43)
        check((_r43[0]['hits']['outside_film'], qa._play_summary({'c0': {'play': _r43[0]}}, [], [])['outside_film']) == (0, 1), 'the sum of the clips has the hits that only the check found')
        # "outside the film" hides nothing that is in the film: player 1 is not tracked from 2.8 to 4.2 s, a hit is heard at 3.5 s, nobody who is seen swings, and the window stands at the other side.
        # The ball is seen in the film at that moment, for 0.33 s: it decides, wherever the player was seen last. Without a ball the player's own place counts, unless they touched the side of the film
        _tf41.wrist_speeds_at_hits = _swing_t(p2=0.01, p7=0.01)
        def _hole44(x, ball=None, vx=1000.0, gap=()):
            t = _track38(((1, x, 500, x + 200, 1000), (2, 1500, 500, 1700, 1000), (7, 900, 200, 940, 300))); keep = [k for k in range(_N38) if not 85 <= k <= 125]
            t['players']['1'] = {k: [v[q] for q in keep] for k, v in t['players']['1'].items()}
            return _play38([vx] * _N38, track=t, flights=[_fly38(30, 1500, 600, 1100, 250), *([] if ball is None else [{'pts': [[105 + k, ball + 35.0 * k, 600.0 - 20.0 * k] for k in range(10) if k not in gap], 'body': 0.0}]), _fly38(165, 1100, 250, 1550, 600)],
                           serve_frame=25, dead_frame=205, hits_s=[3.5])
        _r44 = [_hole44(x, b) for x, b in ((0.0, 260.0), (50.0, 260.0), (50.0, 420.0), (100.0, 260.0))]
        check([(r['ok'], r['hits']['outside_film'], r['heard']['outside_film'], r['heard']['by_ball'], r['heard']['outside']) for r in _r44] == [(False, 0, 0, 1, 1)] * 4, _r44)
        check(_r44[1]['failures'] == ['a hit is heard at +3.5s and the ball (x=295) is outside the window 1000..1920'], _r44[1])
        check(_hole44(50.0, 260.0, 0.0)['heard']['outside'] == 0, 'the window has the ball')
        _r44 = [_hole44(x) for x in (0.0, 50.0)]
        check([(r['hits']['outside_film'], r['hits']['outside']) for r in _r44] == [(1, 0), (0, 1)] and any('0% of a player in the picture whom nobody tracked (x=50..250)' in f for f in _r44[1]['failures']), _r44)
        # ... and the check itself asks the ball first, whatever the planner says about a player outside the film
        _tf41.unseen_hits, _asked44 = lambda *a, **k: _asked44.append(1) or ([{'f': 105, 'way': 0.0}] if len(_asked44) > 2 else []), []
        try:
            _r44 = _hole44(0.0, 260.0)
        finally:
            _tf41.unseen_hits = _unseen43
        check((_r44['heard']['outside_film'], _r44['heard']['by_ball'], _r44['heard']['outside'], _r44['ok']) == (0, 1, 1, False), _r44)
        # a gap in the way of the ball that is only filled with a line is no sighting: then the player outside the film stays
        _wide44 = [{'pts': [[90 + k, 200.0 + 10.0 * k, 700.0 - 10.0 * k] for k in ks], 'body': 0.0} for ks in (range(10), range(21, 31))]
        _hole44b, _asked44[:] = _track38(((1, 0, 500, 200, 1000), (2, 1500, 500, 1700, 1000), (7, 900, 200, 940, 300))), []
        _hole44b['players']['1'] = {k: [v[q] for q in range(_N38) if not 85 <= q <= 125] for k, v in _hole44b['players']['1'].items()}
        _tf41.unseen_hits = lambda *a, **k: _asked44.append(1) or ([{'f': 105, 'way': 0.0}] if len(_asked44) > 2 else [])
        try:
            _r44 = _play38([1000.0] * _N38, track=_hole44b, flights=[_fly38(30, 1500, 600, 1100, 250), *_wide44, _fly38(165, 1100, 250, 1550, 600)], serve_frame=25, dead_frame=205, hits_s=[3.5])
        finally:
            _tf41.unseen_hits = _unseen43
        check((_r44['heard']['outside_film'], _r44['heard']['by_ball'], _r44['heard']['outside']) == (1, 0, 1) and _r44['heard']['not_judged'] == 0, ('... and the window at the other side does not show that side', _r44))
        _tf41.wrist_speeds_at_hits = _swing_t(p7=0.2, p1=0.01, p2=0.01)
        _gap41 = _flights38(skip=(168, 200, 232))
        check([(_h41([x] * _N38, 8.0, flights=_gap41)['by_players'], _h41([x] * _N38, 8.0, flights=_gap41)['outside']) for x in (100.0, 1000.0)] == [(1, 0), (1, 1)], 'the far player swings, the ball is not known: that player is in the window')
        check(_h41(_good38, 40 / 30.0)['count'] == 0 and _h41(_good38, 0.5)['count'] == 0 and [_h41(_good38, 9.2, flights=_flights38(skip=skip), dead_frame=190)['count'] for skip in ((200, 232), ())] == [0, 1], 'a known hit, before the serve, after the end; but not while the ball flies on')
        # the ball that is seen for the first time 0.1 s after the hit is on its way already: it does not say where the hit was, the player who swings does; 0.07 s after it, it does. At each rate of the film
        _first41 = _flights38(skip=(40, 72, 104))
        check([(h['by_ball'], h['by_players']) for h in (_h41([100.0] * _N38, (136 - k) / 30.0, flights=_first41) for k in (2, 3, 4))] == [(1, 0), (0, 1), (0, 1)], 'the ball of the return')
        _fast41 = _track38()
        _fast41.update(fps=60.0, players={k: {'f': list(range(2 * _N38)), 'box': [b for b in v['box'] for _ in (0, 1)], 'head': [b for b in v['head'] for _ in (0, 1)]} for k, v in _fast41['players'].items()})
        check([(h['by_ball'], h['by_players']) for h in (_h41([100.0] * 2 * _N38, 136 / 30.0 - k / 60.0, flights=_first41, track=_fast41, fps=60.0, serve_frame=60, dead_frame=540) for k in (4, 6, 8))] == [(1, 0), (0, 1), (0, 1)], 'seconds, not pictures')
        _tf41.wrist_speeds_at_hits = _swing_t()
        check(_h41([100.0] * _N38, 8.0, flights=_gap41) == {'count': 1, 'by_hitter': 0, 'by_ball': 0, 'by_players': 0, 'outside': 0, 'outside_film': 0, 'not_judged': 1, 'not_judged_at_s': [8.0]}, 'nobody was measured, no ball: not judged, and it says so')
    finally:
        _tf41.wrist_speeds_at_hits = _real41
    # a check that could judge only a small part of the point says so, and is no pass
    _r41 = [_play38([0.0] * _N38, track=_track38(((1, 200, 500, 400, 1000), (7, 900, 200, 940, 300))), flights=_flights38()[:1], dead_frame=d) for d in (70, 200)]
    check([r['ok'] for r in _r41] == [True, None] and 'in only' in _r41[1]['reason'] and _r41[1]['judged'] < qa.PLAY_MIN_JUDGED < _r41[0]['judged'], _r41)
    # the sum of the clips has the new counts, and the line for the log says how much was judged
    _p41 = qa._play_summary({'c0': {'play': _play38(_good38)}, 'c1': {'play': _play41(_wait41)}, 'c2': {'play': qa._not_judged('no ball data')}}, ['[c1 play] x'], [])
    check(_p41['verdict'] == 'FAIL' and _p41['hits'] == 5 and _p41['hitter_outside'] == 0 and _p41['outside_film'] == 1 and _p41['least_judged'] == min(_play38(_good38)['judged'], _play41(_wait41)['judged']) and _p41['longest_ball_out_s'] > 1.0, _p41)
    check('0 of 5 known near hits (1 more by a player outside the film)' in qa.play_line(_p41) and 'or more of each point' in qa.play_line(_p41) and 'not judged' in qa.play_line(_p41), qa.play_line(_p41))
    check('judged nothing' in qa.play_line(qa._play_summary({'c2': {'play': qa._not_judged('no ball data')}}, [], [])), 'no clip with an answer')
    check(json.loads(json.dumps(_play41(_wait41)))['ok'] is False, 'the answer goes into a JSON file')
    check((qa.PLAY_BALL_LOST_S, qa.PLAY_ROUND_HIT_S, qa.PLAY_ROUND_HIT, qa.PLAY_SAME_HIT_S, qa.PLAY_MIN_JUDGED, qa.PLAY_ABOUT_S, qa.PLAY_SURE_SWING) == (0.5, 0.3, 0.9, 0.35, 0.35, 0.6, 1.1), 'the limits: measured on 15 clips, in the README')

    # the time of a hit that is worked out and not heard is about right only: the window may have been there up to 0.6 s earlier or later; a heard one is exact
    _early41 = _way38((0, 1000), (50, 1000), (72, 700), (88, 0), (92, 0), (107, 400), (299, 400))
    _r41 = [_play41(_early41, to=_inside41), _play41(_way38((0, 1000), (50, 1000), (72, 700), (80, 90), (110, 90), (299, 90)), to=_inside41)]
    check(_r41[0]['hits']['outside'] == 0 and _r41[0]['hits']['checked'] == 2, _r41[0])
    check(_play41([1000.0] * 60 + [100.0] * 240, to=_inside41)['hits']['outside'] == 1 and _play41([1000.0] * 60 + [70.0] * 240, to=_inside41)['hits']['outside'] == 0, 'half of the columns at the side')
    _real41 = _tf41.wrist_speeds_at_hits
    try:
        _tf41.wrist_speeds_at_hits = _swing_t(p2=0.01, p7=0.01)
        check(_play41(_early41, to=_inside41, hits_s=[103 / 30.0])['hits']['outside'] == 1, 'heard at that time: the window has left')
        _tf41.wrist_speeds_at_hits = _swing_t(p1=0.03, p2=0.028, p7=0.02)
        check(_play38([1000.0] * _N38, hits_s=[8.0], flights=_gap41)['heard']['not_judged'] == 1, 'nobody swings: that says nothing about who hit')
    finally:
        _tf41.wrist_speeds_at_hits = _real41

if _np37:
    # the longest stretch where nothing is known has its time: the last flight ends at frame 262, the point at 270; and from half a second after a hit at a place in the film, but from the moment when the ball left the film to a player outside it
    check(_g38['blind'] == {'longest_s': 0.23, 'at_s': 8.77}, _g38['blind'])
    check(_play41(_early41, to=_inside41)['blind'] == {'longest_s': 1.63, 'at_s': 4.03} and _p41['longest_blind'] == {'clip': 'c1', 'longest_s': 2.4, 'at_s': 3.27}, _p41['longest_blind'])
    check('nothing known for 2.4 s from +3.27 s of c1: look there' in qa.play_line(_p41), qa.play_line(_p41))
    check(qa._play_summary({'c2': {'play': qa._not_judged('no ball data')}}, [], [])['longest_blind'] is None, 'no clip with an answer')
    # two dark stretches do not add up: one flight is missing in the middle, and the end of the point
    _two41 = _play38(_good38, flights=_flights38(skip=(168, 200)))
    check(_two41['blind'] == {'longest_s': 1.17, 'at_s': 6.07} and _two41['judged'] == 0.825, _two41['blind'])

if _np37:
    # 49. While no sign says where the play is the window stands still, or it moved blind. From 100 to 200 nothing is known here; the window is 920 wide
    _known49 = [2] * 100 + [0] * 100 + [2] * 100
    _boxes49 = [{1: [1500.0, 500.0, 1700.0, 1000.0], 2: [100.0, 500.0, 300.0, 1000.0]}] * _N38
    _step49 = lambda q, x, a=0.0: _np37.array([a] * q + [x] * (_N38 - q))
    _moves49 = lambda vx, keep=None, signs={}, known=_known49, vw=None: qa._moves_blind(vx, _np37.full(_N38, 920.0) if vw is None else vw, _boxes49, known, [() if keep is None else keep if isinstance(keep, tuple) else (keep,)] * _N38, 30.0, 30, 270, lambda a, b: (a, b), lambda q: signs.get(q, []))
    check(_moves49(_step49(0, 0.0)) == (100 / 30.0, []) and _moves49(_step49(150, 155.0))[1] == [] and _moves49(_step49(150, 165.0))[1] == [(100, 150, 165.0)] and _moves49(_step49(150, 0.0, 165.0))[1] == [(100, 150, 165.0)], 'still, a little, to the right, to the left')
    check(_moves49(_step49(100, 500.0))[1] == [] and _moves49(_step49(101, 500.0))[1] == [(100, 101, 500.0)] and _moves49(_step49(210, 500.0))[1] == [], 'from the last sign on; and where something is known it may go')
    # it may brake: from 420 columns a second a stand takes 73.5 columns, on top of the 160. From a stand nothing is on top
    _brake49 = lambda way, v=14.0: _np37.array([max(0.0, 400.0 - v * (100 - q)) if q <= 100 else 400.0 + min(v * (q - 100), way) for q in range(_N38)])
    check([len(_moves49(_brake49(w))[1]) for w in (232.0, 235.0)] == [0, 1] and _moves49(_brake49(235.0))[1][0][2] == 161.5 and len(_moves49(_np37.array([400.0] * 101 + [400.0 + min(7.0 * k, 165.0) for k in range(1, 200)]))[1]) == 1, 'the way to a stand')
    check(_moves49(_np37.where(_np37.arange(_N38) < 150, 0.0, 300.0), vw=_np37.where(_np37.arange(_N38) < 150, 1200.0, 900.0))[1] == [(100, 150, 300.0)], 'each edge by itself: the left one goes 300 columns, the right one stands')
    check(_moves49(_step49(150, 0.0), vw=_step49(150, 1090.0, 920.0))[1] == [(100, 150, 170.0)], 'the right edge alone')
    check([_moves49(_step49(150, 780.0), k)[1] for k in (1, 2, 9, None)] == [[], [(100, 150, 780.0)], [(100, 150, 780.0)], [(100, 150, 780.0)]] and _moves49(_step49(150, 1000.0), 1)[1] == [(100, 150, 220.0)], 'the way to the player to whom the ball flew last, as far as that')
    check([len(_moves49(_step49(q, 780.0), signs={200: [(1500.0, 1700.0)]})[1]) for q in (129, 130, 199)] == [1, 0, 0], 'the next sign needs 780 columns: 1.9 s at full speed, and half a second')
    check([len(_moves49(_step49(q, 250.0), signs={200: [(970.0, 1170.0)]})[1]) for q in (160, 164)] == [1, 0], 'a short way: 1.2 s before it')
    check([len(_moves49(_step49(190, 1000.0), signs={q: [(1720.0, 1920.0)]})[1]) for q in (259, 260)] == [0, 1] and len(_moves49(_step49(190, 0.0, 500.0), signs={200: [(1300.0, 1500.0)]})[1]) == 1, 'signs up to 2 s after the first one; and it goes the right way')
    check(_moves49(_step49(190, 780.0), signs={200: [(100.0, 300.0), (1500.0, 1700.0)]})[1] == [], 'any sign of that moment')
    check(_moves49(_step49(150, 500.0), known=[1] * _N38) == (8.0, [(30, 150, 500.0)]) and _moves49(_step49(150, 500.0), known=[1] * _N38, signs={155: [(1300.0, 1420.0)]})[1] == [], 'a far hit alone is no sign (blind is the same as in the planner); to the player who hits there the window may go')
    # in the check: seconds, the count, and the words
    _r49 = [_play38(w, flights=_flights38(skip=(104, 136)), dead_frame=190) for w in (_way38((0, 0), (45, 0), (97, 1000), (299, 1000)), _way38((0, 0), (45, 0), (97, 1000), (112, 1000), (127, 500), (142, 1000), (299, 1000)))]
    check([r['no_sign']['moved'] for r in _r49] == [0, 1] and _r49[0]['no_sign']['s'] == _r49[1]['no_sign']['s'] > 1.0 and not any('blind' in f for f in _r49[0]['failures']) and any(f.startswith('the window moved blind from +3.7s to +4.') and f.endswith('columns with no ball and no hit to say so (limit 160)') for f in _r49[1]['failures']), _r49)
    # it may set out for a ball that comes back from the dark at the other side, before it is seen
    _r49 = _play38(_way38((0, 0), (130, 0), (140, 700), (299, 700)), flights=[_fly38(40, 420, 600, 920, 250), {'pts': [[165 + k, 1560.0 - 4.0 * k, 260.0 - 6.0 * k] for k in range(20)], 'body': 0.0}], dead_frame=185)
    check(_r49['no_sign']['moved'] == 0 and _r49['no_sign']['s'] > 3.0, _r49)
    # the job's end of the point is a sign and no wall: the ball flies on after frame 140, and the hits at 166 and 230 count. After a pause of more than 1.5 s they do not
    _on49 = [_play38(w, dead_frame=140, flights=f) for w, f in ((_good38, _flights38()), (_late38, _flights38()), (_way38((0, 0), (45, 0), (97, 1000), (299, 1000)), _flights38()), (_good38, _flights38(skip=(136, 168))), (_good38, _flights38(skip=(136, 168, 200, 232))))]
    check([(r['hits']['checked'], r['hits']['outside']) for r in _on49] == [(4, 0), (4, 1), (4, 1), (2, 0), (2, 0)], [(r['hits'], r['failures']) for r in _on49])
    # after a hit beyond the left side nobody saw the ball come back: a sound with no ball and no swing is that hit, and the window is judged at the sound
    _keep49 = _tf41.wrist_speeds_at_hits
    _tf41.wrist_speeds_at_hits = _swing_t(p2=0.01, p7=0.01)
    try:
        _away41 = _way38((0, 1000), (50, 1000), (72, 700), (100, 0), (110, 0), (125, 420), (299, 420))
        _r49 = [_play41(w, hits_s=[145 / 30.0]) for w in (_go41, _away41)]
        check([(r['heard']['outside_film'], r['heard']['outside'], r['heard']['not_judged']) for r in _r49] == [(1, 0, 0), (1, 1, 0)] and any(f == 'a hit beyond the left side of the film at +4.8s and the window 420..1340 is 420 columns from that side' for f in _r49[1]['failures']), _r49)
        # when the ball was seen again before the sound it says where the hit was
        _r49 = [_play41(_go41, [{'pts': [[f + k, 60.0 + 40.0 * k, 400.0] for k in range(14)], 'body': 0.0}], hits_s=[150 / 30.0])['heard'] for f in (118, 140)]
        check([(h['outside_film'], h['by_ball'], h['not_judged']) for h in _r49] == [(0, 0, 1), (0, 1, 0)], _r49)
        # ... and so does a ball that is seen near that side and does not go away from it: the window must have it
        _r49 = _play41(_go41, [{'pts': [[140 + k, 200.0 + 2.0 * k, 300.0 + 20.0 * k] for k in range(14)], 'body': 0.0}], hits_s=[145 / 30.0])
        check((_r49['heard']['outside_film'], _r49['heard']['by_ball'], _r49['heard']['outside']) == (0, 1, 0), _r49)
        # waiting at that side is no lost play for 2.0 s (frame 165); then the near player who is in the picture is the play, and 1.8 s later the window is too late
        _r49 = [_play41(_go41, dead_frame=d) for d in (205, 215)]
        check(_r49[0]['ok'] is not False and [f[:31] for f in _r49[1]['failures']] == ['the play is outside the window '], _r49)
        # a clear swing of a player who is seen says more than that side
        _tf41.wrist_speeds_at_hits = _swing_t(p2=0.01, p7=0.1)
        _r49 = _play41(_go41, hits_s=[145 / 30.0])
        check((_r49['heard']['outside_film'], _r49['heard']['by_players']) == (0, 1), _r49)
        # too few hits judged by the player who hit: in one rally that is said with the numbers, and the rally does not fail by it
        _tf41.wrist_speeds_at_hits = _swing_t(p1=0.01, p2=0.01, p7=0.01)
        _r49 = [_play38([0.0] * _N38, flights=_flights38()[:1], hits_s=list(h)) for h in ((3.0, 4.5), (3.0, 4.5, 6.0))]
        _few49 = [[f for f in r['failures'] if 'could be judged by the player who hit' in f] for r in _r49]
        check([(r['hitter']['known'], r['hitter']['hits']) for r in _r49] == [(1, 3), (1, 4)] and _few49 == [[], []] and [r['hitter']['not_judged'] for r in _r49] == [f"only 1 of {m} hits could be judged by the player who hit ({p}%, limit {qa.PLAY_LEAST_BY_HITTER[0]:.0%}), and for {r['no_sign']['s']:.1f}s no sign says where the play is" for m, p, r in ((3, 33, _r49[0]), (4, 25, _r49[1]))], (_r49, _few49))
    finally:
        _tf41.wrist_speeds_at_hits = _keep49
    # the same for the reel, at half of the hits
    _clip49 = lambda known, hits, dark=1.0, shown=1: {'play': {'ok': True, 'hitter': {'known': known, 'hits': hits, 'shown': shown}, 'no_sign': {'s': dark, 'moved': 0}}}
    check(qa._few_by_hitter({'c0': _clip49(3, 6), 'c1': _clip49(2, 4), 'c2': {'play': qa._not_judged('no ball data')}, 'c3': {}}) == [] and qa._few_by_hitter({}) == [] and qa._few_by_hitter({'c0': _clip49(0, 0)}) == [], 'half is enough; no hit at all')
    check(qa._few_by_hitter({'c0': _clip49(3, 6), 'c1': _clip49(1, 4, 2.5)}) == ['[tall] only 4 of 10 hits of the reel could be judged by the player who hit (40%, limit 50%), and for 3.5s of play no sign says where it is: this check saw too little to pass the reel'], qa._few_by_hitter({'c0': _clip49(3, 6), 'c1': _clip49(1, 4, 2.5)}))
    _few_real49, qa._few_by_hitter = qa._few_by_hitter, lambda clips: [f'[tall] {len(clips)} clip']
    try:
        _r49 = [_eval38(), _eval38(run=qa.preflight_reel)]
    finally:
        qa._few_by_hitter = _few_real49
    check([('[tall] 1 clip' in r['failures'], r['checks']['play']['verdict']) for r in _r49] == [(True, 'FAIL')] * 2, _r49)
    _p49 = qa._play_summary({'c0': _clip49(1, 1, 1.25), 'c1': {'play': _one38}}, [], [])
    check((_p49['no_sign_s'], _p49['moved_blind']) == (round(1.25 + _one38['no_sign']['s'], 2), 1) and f"no sign of the play for {_p49['no_sign_s']} s (1 moves of the window in it)" in qa.play_line(qa._play_summary({'c1': {'play': _one38}}, [], [])).replace(str(_one38['no_sign']['s']), str(_p49['no_sign_s'])), _p49)
    check((qa.PLAY_BLIND_WAY, qa.PLAY_LEAST_BY_HITTER, qa.PLAY_LEAST_SOUNDS) == (160.0, (0.35, 0.50), 3), 'the limits, in the README')

    # 50. After a review of the three jobs: a check that passes a reel which loses the hitter, and one that fails a good reel. Each case as a made-up clip of 10 s, beside the true fault that must still fail.
    _S50, _L50, _R50, _F50 = _tf41.SWING, [100.0, 500.0, 300.0, 1000.0], [1500.0, 500.0, 1700.0, 1000.0], [900.0, 200.0, 940.0, 300.0]
    _track50 = lambda boxes, until={}: {'t0': 0.0, 'fps': 30.0, 'far': [7], 'players': {str(k): {'f': list(range(until.get(k, 300))), 'box': [list(b)] * until.get(k, 300), 'head': [[0.5 * (b[0] + b[2]), b[1] + 20.0]] * until.get(k, 300)} for k, b in boxes.items()}}
    _fly50 = lambda f0, x0, y0, x1, y1, m=24: {'pts': [[f0 + k, x0 + (x1 - x0) * k / (m - 1), y0 + (y1 - y0) * k / (m - 1)] for k in range(m)], 'body': 0.0}
    _path50 = lambda *at: _np37.interp(_np37.arange(300), [q for q, _ in at], [float(x) for _, x in at])

    def _run50(vx, flights, wrists=None, track=None, dead=210, view=920.0, serve=30):
        """The check of a clip with these wrists (in swings) at the frames of the sounds."""
        real = _tf41.wrist_speeds_at_hits
        _tf41.wrist_speeds_at_hits = lambda tr, fs, t0, fps=30.0: {q: {k: v * _S50 for k, v in (wrists or {}).get(q, {}).items()} for q in fs}
        try:
            return qa.check_play_framing(vx, view, track or _two50, flights, 0.0, 0.0, serve, dead, hits_s=[q / 30.0 for q in sorted(wrists or {})], fps=30.0, bfps=30.0)
        finally:
            _tf41.wrist_speeds_at_hits = real


    _two50 = _track50({1: _L50, 2: _R50, 7: _F50})
    _base50 = [_fly50(40, 220, 600, 920, 250), _fly50(72, 920, 250, 1580, 600), _fly50(104, 1580, 600, 920, 250)]
    _short50 = _base50[:2] + [_fly50(104, 1580, 600, 920, 250, 16)]
    _right50, _back50 = _path50((70, 0), (95, 1000)), _path50((70, 0), (95, 1000), (113, 1000), (140, 0))
    # a near player and a far one swing the same: a far one in the window does not pass the hit of the near one outside it; with the near one in the window it is judged and passes
    _far50 = _track50({1: _L50, 2: _R50, 7: [1050.0, 200.0, 1090.0, 300.0]})
    _r50 = [_run50(vx, _base50, {150: {1: 1.35, 2: 0.1, 7: 1.40}}, _far50, 180)['heard'] for vx in (_right50, _back50, _path50((70, 0), (95, 1000), (113, 1000), (140, 180)))]
    check([(h['by_players'], h['not_judged_at_s']) for h in _r50] == [(0, [5.0]), (1, []), (0, [5.0])], ('a far swing beside a near one: nobody knows, unless 75% of the near player is in the window', _r50))
    # a slower partner in the window does not pass the hit of a faster near player outside it, also not soon after another hit
    _r50 = [_run50(vx, _short50, {132: {1: 1.50, 2: 1.35, 7: 0.1}}, dead=180) for vx in (_right50, _path50((70, 0), (95, 1000), (113, 1000), (132, 140)), _path50((70, 0), (95, 1000), (113, 1000), (132, 180)))]
    check([(r['heard']['by_hitter'], r['heard']['outside']) for r in _r50] == [(1, 1), (1, 0), (1, 1)] and 'a hit is heard at +4.4s and 100% of player 1, who swings (x=100..300), is outside the window 1000..1920' in _r50[0]['failures'] and any('40% of player 1' in f for f in _r50[2]['failures']), ('80% of the player is enough, 60% is not', [r['failures'] for r in _r50]))
    _r50 = [_run50(vx, _short50, {126: {1: 1.50, 2: 1.35, 7: 0.1}}, dead=180)['heard'] for vx in (_right50, _path50((70, 0), (95, 1000), (113, 1000), (126, 500)))]
    check([(h['by_players'], h['outside'], h['not_judged_at_s']) for h in _r50] == [(0, 0, [4.2]), (1, 1, [])], ('two near players swing, too soon after a hit: with one of them in the window nobody knows, with none it is a fault', _r50))
    # the ball is in the window and the fastest wrist, a near one, is not in it at all: that passes nothing. A sound of the far side does
    _mid50 = _path50((70, 0), (95, 1000), (110, 1000), (130, 350))
    _r50 = [_run50(_mid50, _base50 + [_fly50(140, 1050, y, 1310, y - 65, 14)], {145: w}, dead=180)['heard'] for y, w in ((500.0, {1: 0.8, 2: 0.9, 7: 0.1}), (500.0, {1: 0.1, 2: 0.2, 7: 0.1}), (300.0, {1: 0.8, 2: 0.9, 7: 0.1}))]
    check([(h['by_ball'], h['not_judged_at_s']) for h in _r50] == [(0, [4.83]), (1, []), (1, [])], ('a ball in the window beside a near player who swings and is not in it', _r50))
    # a sound 3 s after a hit beyond the left side is not that hit any more; 1.9 s after it, it is
    _gone50 = [_fly50(40, 1480, 600, 920, 250), {'pts': [[72 + k, 900.0 - 20.0 * k, 250.0 + 9.0 * k] for k in range(15)], 'body': 0.0}]
    _r50 = [_run50(_path50((50, 1000), (90, 0)), _gone50, {q: {2: 0.6, 7: 0.5}}, _track50({2: _R50, 7: _F50}))['heard'] for q in (160, 170, 195)]
    check([(h['outside_film'], h['not_judged']) for h in _r50] == [(1, 0), (0, 1), (0, 1)], ('the side counts for 2.0 s', _r50))
    # ... and one who left the picture at that side made the sound, also when a far player moves a wrist
    _calls50, _real50, _left50 = [], _tf41.unseen_hits, _track50({1: [0.0, 500.0, 200.0, 1000.0], 2: _R50, 7: _F50}, {1: 90})
    _tf41.unseen_hits = lambda *a, **k: _calls50.append(1) or (_real50(*a, **k) if len(_calls50) > 2 else [])            # only the check itself finds it
    try:
        _r50 = _run50(_path50((50, 1000), (90, 0)), _gone50, {150: {2: 0.1, 7: 1.15}}, _left50)
    finally:
        _tf41.unseen_hits = _real50
    check(len(_calls50) == 3 and (_r50['heard']['outside_film'], _r50['heard']['by_players'], _r50['heard']['not_judged']) == (1, 0, 0), ('the side before a small far wrist', _r50['heard']))

    # the window while nobody knows: each edge by itself, no free way after the last sign, and a far hit does not cut the time in two
    _drift50 = _path50((70, 0), (95, 1000), (127, 1000), (138, 857), (190, 702))
    _r50 = [_run50(vx, _base50, w) for vx, w in ((_drift50, None), (_path50((70, 0), (95, 1000), (137, 1000), (155, 850), (174, 650), (209, 500)), {165: {1: 0.1, 2: 0.1, 7: 3.0}}), (_path50((70, 0), (95, 1000), (128, 1000), (190, 850)), None))]
    check([r['no_sign']['moved'] for r in _r50] == [1, 1, 0] and all('columns with no ball and no hit to say so (limit 160)' in ' '.join(r['failures']) for r in _r50[:2]), ('298 and 500 columns with no sign fail, 150 do not', [r['failures'] for r in _r50]))
    _wide50 = lambda right: qa._moves_blind(_np37.where(_np37.arange(300) < 150, 500.0, 700.0), _np37.where(_np37.arange(300) < 150, 1200.0, right - 700.0), [{1: _L50, 2: _R50}] * 300, [2] * 100 + [0] * 100 + [2] * 100, [(1,)] * 300, 30.0, 30, 270, lambda a, b: (a, b), lambda q: [])[1]
    check(_wide50(1450.0) == [(100, 150, 200.0)] and _wide50(1700.0) == [(100, 150, 200.0)], ('the left edge goes 200 columns the wrong way, whatever the other one does', _wide50(1450.0)))
    # there and back is two ways: it went to the player on the left, stands there, and goes back with no sign
    _walk50 = [{1: [max(100.0, 900.0 - 10.0 * max(0, q - 100)), 500.0, max(300.0, 1100.0 - 10.0 * max(0, q - 100)), 1000.0]} for q in range(300)]
    _turn50 = lambda vx, waits=(), keep=(): qa._moves_blind(vx, _np37.full(300, 920.0), _walk50, [2] * 100 + [0] * 150 + [2] * 50, [keep] * 300, 30.0, 30, 270, lambda a, b: (a, b), lambda q: [], waits=waits)[1]
    check(_turn50(_path50((120, 800), (170, 100))) == [] and [m[:2] for m in _turn50(_path50((120, 800), (170, 100), (190, 100), (220, 337)))] == [(100, 220)] and _turn50(_path50((120, 800), (170, 100), (190, 100), (220, 240))) == [], 'with a player whom it had, and not back again')
    check(len(_turn50(_path50((120, 800), (170, 100)), waits=range(100, 250))) == 1 and _turn50(_path50((120, 800), (170, 100)), waits=range(100, 120)) == [], 'while it waits at the side of a hit beyond the film no player calls it away')
    _late50 = lambda keep: qa._moves_blind(_path50((150, 0), (200, 700)), _np37.full(300, 920.0), [{1: _L50, 2: _R50}] * 300, [2] * 100 + [0] * 150 + [2] * 50, [keep] * 300, 30.0, 30, 270, lambda a, b: (a, b), lambda q: [])[1]
    check([len(_late50(k)) for k in ((2,), (1, 2), (1,), ())] == [0, 0, 1, 1], 'to the players whom the planner keeps, one or both')
    _over50b = [len(qa._moves_blind(_path50((a, 0), (a + 50, 700)), _np37.full(300, 920.0), [{1: _L50, 2: _R50}] * 300, [2] * 100 + [0] * 150 + [2] * 50, [(2,)] * 130 + [()] * 170, 30.0, 30, 270, lambda a, b: (a, b), lambda q: [])[1]) for a in (100, 180)]
    check(_over50b == [0, 1], ('a player who was kept up to frame 130 is a reason to set out at 100, and none at 180', _over50b))
    # what the planner calls blind is blind here: a far hit is a goal and no sign
    # the next signs: the ball that flies to a player (`hold`), the side of a hit beyond the film, and the near player who swings
    _r50 = [_run50(_path50((67, 0), (100, 500)), [_fly50(30, 220, 600, 920, 250, 12), _fly50(f, 920, 250, 1580, 600)], dead=200, view=1200.0) for f in (118, 170)]
    check([r['no_sign']['moved'] for r in _r50] == [0, 1], ('on its way to the player to whom the ball flies next, and not long before that', [r['failures'] for r in _r50]))
    _r50 = [_run50(_path50((70, 0), (95, 1000), (130, 1000), (165, 0)), _short50, {175: w}, dead=200) for w in ({1: 1.50, 2: 1.35, 7: 0.1}, {1: 0.4, 2: 0.4, 7: 0.1})]
    check([r['no_sign']['moved'] for r in _r50] == [0, 1] and _r50[0]['heard']['by_hitter'] == 1, ('on its way to the near player who swings', [r['failures'] for r in _r50]))
    _r50 = [_run50(_path50((130, 0), (150, 230)), _base50[:1], {165: w}, _track50({1: _L50, 2: _R50, 7: [1400.0, 200.0, 1440.0, 300.0]}), dead=200, view=1200.0) for w in ({1: 0.1, 2: 0.1, 7: 3.0}, {1: 0.4, 2: 0.4, 7: 0.1})]
    check([r['no_sign']['moved'] for r in _r50] == [0, 1], ('on its way to the far player who hits', [r['failures'] for r in _r50]))

    # the end of the point: 0.3 s after the job's end are judged like the rest, and the longer point has its own end for a hit by somebody who is not seen
    _r50 = [_run50(_right50, _base50 + [_fly50(141, 200, 600, 235, 565, 8)], {q: {1: 0.5, 2: 0.1, 7: 0.1}}, dead=140) for q in (144, 152)]
    check([r['heard']['count'] for r in _r50] == [1, 0], ('a sound 0.13 s after the end is judged, one 0.4 s after it is not', _r50))
    _r50 = _run50(_right50, _base50 + [_fly50(130, 920, 250, 210, 640, 18)], dead=140)
    check(any('player 1' in f or 'the ball is outside' in f for f in _r50['failures']), ('the ball leaves the window in the tail', _r50['failures']))
    _calls50, _real50 = [], _tf41.unseen_hits
    _tail50 = _track50({1: [0.0, 500.0, 200.0, 1000.0], 2: _R50, 7: _F50}, {1: 115})
    # the planner's facts do not have this hit: the check asks by itself, and up to the end of the longer point
    _tf41.unseen_hits = lambda *a, **k: _calls50.append(a[6] if len(a) > 6 else k.get('last')) or (_real50(*a, **k) if len(_calls50) > 2 else [])
    try:
        _r50 = _run50(_path50((0, 1000), (75, 1000), (110, 0)), [_fly50(40, 1480, 600, 920, 250), _fly50(134, 920, 250, 300, 640, 16)], {125: {2: 0.1, 7: 0.1}}, _tail50, 100)
    finally:
        _tf41.unseen_hits = _real50
    check(len(_calls50) == 3 and _calls50[2] == 149 and _r50['heard']['outside_film'] == 1, ('a sound 0.5 s after the job\'s end, in the longer point', _calls50, _r50['heard']))
    # a tail in which nothing is seen says nothing about how much was judged
    _r50 = [_run50([100.0] * 300, _base50[:1], dead=d, view=1200.0) for d in (66, 90)]
    check(_r50[0]['judged'] == 1.0 * _r50[0]['judged'] and _r50[0]['blind']['longest_s'] <= 0.1 < _r50[1]['blind']['longest_s'], ('the silent 0.3 s', [(r['judged'], r['blind']) for r in _r50]))

    # the share of the hits that were judged by the one who hit: only sounds that can be a near player's. A low share in one rally is said, and does not stop the reel
    _r50 = _run50(_right50, _base50, {q: {1: 0.9, 2: 0.8, 7: 0.1} for q in (135, 155, 175, 195)})
    check(_r50['ok'] is True and (_r50['hitter']['known'], _r50['hitter']['hits'], _r50['hitter']['far']) == (2, 6, 0) and _r50['hitter']['not_judged'] == f"only 2 of 6 hits could be judged by the player who hit (33%, limit 35%), and for {_r50['no_sign']['s']:.1f}s no sign says where the play is", _r50)
    _s50 = qa._play_summary({'c4': {'play': _r50}, 'c5': {'play': _one38}}, [], [])
    check(_s50['hitter_not_judged'] == {'c4': [2, 6]} and _s50['verdict'] != 'NOT JUDGED' and '(too few to say, look there: c4 2 of 6)' in qa.play_line(_s50) and 'too few to say' not in qa.play_line(qa._play_summary({'c5': {'play': _one38}}, [], [])), (_s50, qa.play_line(_s50)))
    _over50 = [_fly50(40, 220, 600, 920, 250), _fly50(72, 800, 240, 1140, 240, 18), _fly50(100, 1140, 240, 800, 240, 18), _fly50(130, 800, 240, 1140, 240, 18)]
    _r50 = _run50([100.0] * 300, _over50, {q: {1: 0.1, 2: 0.1, 7: 0.1} for q in (78, 108, 138)}, dead=160, view=1200.0)
    check(_r50['ok'] is True and _r50['hitter'] == {'hits': 1, 'known': 1, 'share': 1.0, 'shown': 1, 'far': 3, 'not_judged': None}, ('three sounds with the ball at the far side are no hits of a near player', _r50))
    _r50 = [_run50([0.0] * 300, _base50[:1], {q: {1: 0.1, 2: 0.1, 7: 0.1} for q in qs}, dead=160) for qs in ((100,), (100, 130), (100, 130, 190))]
    check([(r['hitter']['known'], r['hitter']['hits'], bool(r['hitter']['not_judged'])) for r in _r50] == [(1, 2, False), (1, 3, True), (1, 3, True)], ('never with fewer than 3; a sound after the ball is dead does not count', _r50))
    _r50 = [_run50([0.0] * 300, [_fly50(45, 800, 240, 1140, 240, 18)], {q: {1: 0.1, 2: 0.1, 7: 0.1} for q in qs}, dead=160)['hitter'] for qs in ((100, 130), (85, 100, 130))]
    check([(h['known'], h['hits'], bool(h['not_judged'])) for h in _r50] == [(0, 2, False), (0, 3, True)], _r50)

    # a good reel that failed. 1: a camera with cut corners. Of a player at the edge only a strip of 60 columns is seen: a third of it is enough in a window that stands at that side
    _corner50 = _track50({1: [-120.0, 500.0, 60.0, 1000.0], 2: _R50, 7: _F50})
    _r50 = [_run50(_path50((65, x), (90, 720)), [_fly50(40, 50, 600, 920, 250), _fly50(72, 920, 250, 1580, 600)], track=_corner50, dead=130, view=1200.0)['failures'] for x in (35.0, 40.0, 41.0, 61.0)]
    check([bool(f) for f in _r50] == [False, False, True, True], _r50)
    _strip50 = _track50({1: [-150.0, 500.0, 30.0, 1000.0], 2: _R50, 7: _F50})
    _r50 = [_run50(_path50((65, x), (90, 720)), [_fly50(40, 25, 600, 920, 250), _fly50(72, 920, 250, 1580, 600)], track=_strip50, dead=130, view=1200.0)['failures'] for x in (20.0, 25.0)]
    check([bool(f) for f in _r50] == [False, True], ('a strip of 30 columns: a third of it, a sixth of it', _r50))
    # 2: near players at both far corners and a quick cross. The best legal window is late, and that is right; one that starts 0.3 s after it is not, nor one that stays
    _apart50 = _track50({1: [0.0, 500.0, 200.0, 1000.0], 2: [1720.0, 500.0, 1920.0, 1000.0], 7: _F50})
    _quick50 = [_fly50(40, 180, 600, 920, 250, 20), _fly50(62, 920, 250, 1740, 600, 28)]
    _r50 = [_run50(_path50((s, 0), (s + 720 / 14.0, 720)), _quick50, {90: {1: 0.1, 2: 2.0, 7: 0.1}}, _apart50, 140, 1200.0) for s in (49, 60, 400)]
    check([bool(r['failures']) for r in _r50] == [False, True, True] and any('player 2' in f for f in _r50[1]['failures']), [r['failures'] for r in _r50])
    # ... with 2.4 s for the way a window that starts 0.4 s late is late, and one that is early enough for the best place but not for the player, too
    _r50 = [bool(_run50(_path50((s, 0), (s + 720 / 14.0, 720)), [_quick50[0], _fly50(62, 920, 250, 1740, 600, q - 62)], {q: {1: 0.1, 2: 2.0, 7: 0.1}}, _apart50, 160, 1200.0)['failures']) for q, s in ((120, 49), (120, 61), (95, 49), (95, 52))]
    check(_r50 == [False, True, False, True], _r50)
    # 3: a ball that flies out over the side, with no sound after it: nobody played it. With a sound after it somebody did, and the window must be at that side; and the ball itself is never lost before it is out
    _out50 = [_fly50(40, 220, 600, 920, 250), _fly50(72, 920, 250, 1650, 480, 15)]
    _one50 = _track50({1: _L50, 7: _F50})
    _r50 = [_run50(vx, _out50, w, _one50, 140, 1200.0) for vx, w in ((_path50((60, 0), (75, 500)), None), (_path50((60, 0), (75, 500)), {106: {1: 0.1, 7: 0.1}}), (_np37.zeros(300), None))]
    check([bool(r['failures']) for r in _r50] == [False, True, True] and _r50[0]['hits']['outside_film'] == 1 and _r50[0]['hits']['cut'][-1]['note'].startswith('outside the film, and nothing says') and _r50[0]['hitter']['hits'] == 1 and any('720 columns from that side' in f for f in _r50[2]['failures']), ([r['failures'] for r in _r50], _r50[0]['hits']))
    _r50 = _run50(_np37.zeros(300), [_fly50(40, 220, 600, 920, 250), {'pts': [[75 + k, 1100.0 + 40.0 * k, 350.0 + 6.0 * k] for k in range(18)], 'body': 0.0}], None, _one50, 140, 1000.0)
    check(any('the ball is outside the window' in f for f in _r50['failures']), ('a ball that is seen on its way out must be shown', _r50['failures']))
    # 4: a lob over the top of the picture and a slow pan to the player who waits. The same pan with a ball that does not go up out of the picture has no reason
    _r50 = [_run50(_path50((85, 0), (125, 500)), [_fly50(40, 220, 600, 920, y), _fly50(155, 1500, 100, 1580, 600, 20)], dead=190, view=1200.0) for y in (20, 250)]
    check([r['no_sign']['moved'] for r in _r50] == [0, 1] and not _r50[0]['failures'], [r['failures'] for r in _r50])
    _slow50 = {'pts': [[40 + k, 220.0 + 700.0 * k / 23.0, 48.0 + 1.0 * (23 - k) ** 2] for k in range(24)], 'body': 0.0}
    check(_run50(_path50((85, 0), (125, 500)), [_slow50, _fly50(155, 1500, 100, 1580, 600, 20)], dead=190, view=1200.0)['no_sign']['moved'] == 1, 'high in the picture and hardly going up any more: it stays in it')
    check((qa.PLAY_BODY, qa.PLAY_LAW_ROOM, qa.PLAY_TOP_S, [round(qa._law_way(t), 1) for t in (-1.0, 0.0, 0.1, 0.35, 1.35)]) == (0.35, 100.0, 0.5, [0.0, 0.0, 6.0, 73.5, 493.5]), 'the way of an edge from a stand')
    # a sound of the far side is in neither number, also when its far player is named; and the frames in which a ball is beyond the side are a sign for that side
    _real50 = _tf41.known_play
    def _with50(more, *a, **k):
        _tf41.known_play = lambda *b, **c: more(_real50(*b, **c))
        try:
            return _run50(*a, **k)
        finally:
            _tf41.known_play = _real50
    _far50 = lambda facts: {**facts, 'theirs': {**facts['theirs'], 130: 7}, 'afar': {*facts['afar'], 130}}
    _r50 = [_with50(m, _np37.zeros(300), [_fly50(40, 220, 600, 920, 250)], {130: {1: 0.1, 7: 1.6}}) for m in (lambda f: f, _far50)]
    check([(r['hitter']['known'], r['hitter']['hits'], r['hitter']['far']) for r in _r50] == [(1, 1, 1)] * 2, ('a far sound is in neither number', [r['hitter'] for r in _r50]))
    def _side50(facts):
        known = facts['known'].copy(); known[90:130] = 0; known[130:] = 2
        return {**facts, 'known': known, 'hits': [*facts['hits'], {'f': 190, 'pid': None, 'way': 0.0, 'road': True, 'ball': None, 'lo': 0.0, 'hi': 160.0, 'w': 1.0, 'a': 130, 'b': 200, 'stay': 200}]}
    _r50 = _with50(_side50, _path50((100, 500), (130, 0)), [_fly50(40, 220, 600, 920, 250)], view=1200.0)
    check(_r50['no_sign']['moved'] == 0, ('from the frame a to the frame b the ball is beyond that side', _r50['failures']))

    # 51. After a second review: what still passed a reel that shows no hitter, and a plan that failed its own check. The clips of section 50.
    # the share: no hit counts twice, and a reel in which no near player who hits is ever in the window does not pass, whatever the share says
    _side51 = [_fly50(40, 1480, 600, 920, 250), {'pts': [[72 + k, 900.0 - 20.0 * k, 250.0 + 9.0 * k] for k in range(15)], 'body': 0.0}]
    _r51 = [_run50(_path50((50, 1000), (90, 0)), _side51, {q: {2: 0.1, 7: 1.05} for q in qs}, _track50({1: [0.0, 500.0, 200.0, 1000.0], 2: _R50, 7: _F50}, {1: 90})) for qs in ((120, 130), (120, 130, 140), (118, 128, 138, 148))]
    check(all(r['hitter']['known'] <= r['hitter']['hits'] and r['hitter']['share'] <= 1.0 for r in _r51) and [r['heard']['outside_film'] for r in _r51] == [0, 1, 2] and [(r['hitter']['known'], r['hitter']['hits']) for r in _r51] == [(2, 2)] * 3, ('a sound of a hit that is known already is no second hit', [(r['hitter'], r['heard']) for r in _r51]))
    # the side counts for 2.0 s after the hit, whatever the facts say
    _long51 = lambda facts: {**facts, 'hits': [{**h, 'stay': 230} if _tf41.beside_film(h) else h for h in facts['hits']]}
    _r51 = [_with50(_long51, _path50((50, 1000), (90, 0)), _side51, {q: {2: 0.6, 7: 0.5}}, _track50({2: _R50, 7: _F50}))['heard'] for q in (160, 195)]
    check([(h['outside_film'], h['not_judged']) for h in _r51] == [(1, 0), (0, 1)], _r51)
    _both51 = lambda facts: {**facts, 'asks': {**facts['asks'], 130: 1}, 'afar': {*facts['afar'], 130}}
    _r51 = _with50(_both51, _np37.zeros(300), [_fly50(40, 220, 600, 920, 250)], {130: {1: 0.1, 7: 1.6}})['hitter']
    check((_r51['known'], _r51['hits'], _r51['far']) == (2, 2, 0), ('a sound is a near hit or one of the far side, not both', _r51))
    _gone51 = _track50({1: _L50, 7: [1100.0, 200.0, 1140.0, 300.0]})
    _r51 = _run50([1000.0] * 300, [_fly50(32, 1080, 250, 1120, 420), _fly50(58, 1120, 350, 1750, 460, 20)], {q: {1: 0.95, 7: 1.60} for q in (45, 65)}, _gone51, 95)
    check(_r51['ok'] is None and _r51['hitter']['hits'] == 0 and not _r51['failures'] and _r51['reason'] == 'no near hit is known in the point', ('a ball that went out and two sounds of the far side: there is nothing to judge', _r51))
    _none51 = {'ok': True, 'hitter': {'known': 1, 'hits': 1, 'shown': 0, 'not_judged': None}, 'no_sign': {'s': 0.5, 'moved': 0}}
    _s51 = [qa._play_summary({'c0': {'play': _none51}, 'c1': {'play': {**_none51, 'hitter': {**_none51['hitter'], 'shown': k}}}}, [], []) for k in (0, 1)]
    check([s['verdict'] for s in _s51] == ['FAIL', 'PASS'] and qa._few_by_hitter({'c0': {'play': _none51}}) == ['[tall] at none of the 1 hits of the reel is the near player who hit in the window: a reel that never shows them does not pass'], ('nobody who hits is ever shown', _s51))
    # who is shown: the near player of a hit of the ball, or one who swings at a sound; not the place at a side of the film, and not one who is outside
    _r51 = [_run50(vx, fl, w, dead=180)['hitter']['shown'] for vx, fl, w in ((_np37.zeros(300), _base50[:1], None), (_path50((0, 1000)), _base50[:1], None), (_path50((70, 0), (95, 1000), (113, 1000), (132, 140)), _short50, {132: {1: 1.50, 2: 1.35, 7: 0.1}}), (_path50((70, 0), (95, 1000)), _short50, {132: {1: 1.50, 2: 1.35, 7: 0.1}}))]
    check(_r51 == [1, 0, 3, 2], ('the hits with their player in the window', _r51))
    _near51 = _track50({1: _L50, 2: _R50, 7: [1050.0, 200.0, 1090.0, 300.0]})
    # a sound of the far side whose wrist is slow, beside a near player who swings and is not in the window: nobody knows
    _r51 = [_run50(_right50, _short50, {132: {1: 1.40, 2: 0.1, 7: 1.45}}, _near51, 180)['heard'], _run50(_path50((70, 0), (95, 1000), (113, 1000), (132, 100)), _short50, {132: {1: 1.40, 2: 0.1, 7: 1.45}}, _near51, 180)['heard']]
    check([(h['by_players'], h['not_judged']) for h in _r51] == [(0, 1), (1, 0)], ('a far player in the window does not pass it, the near one does', _r51))
    # two columns of a near player are not that player: half of the wrist's owner must be there before a ball in the window says something
    _r51 = [_run50(_path50((70, 0), (95, 1000), (110, 1000), (130, x)), _base50 + [{'pts': [[140 + k, 1050.0 + 20.0 * k, 500.0 - 5.0 * k] for k in range(14)], 'body': 0.0}], {145: {1: 0.8, 2: 0.95, 7: 0.1}}, dead=180)['heard'] for x in (582, 670, 690)]
    check([(h['by_ball'], h['not_judged']) for h in _r51] == [(0, 1), (0, 1), (1, 0)], ('1%, 45% and 55% of that player', _r51))

    # of a body that the side cuts a third of the strip is enough only beside that side; a body that only touches the side is not cut
    _r51 = [_run50(_path50((65, x), (90, 720)), [_fly50(40, 0.5 * b + 10, 600, 920, 250), _fly50(72, 920, 250, 1580, 600)], track=_track50({1: [a, 500.0, b, 1000.0], 2: _R50, 7: _F50}), dead=130, view=1200.0)['failures'] for a, b, x in ((-20.0, 200.0, 54.0), (-20.0, 200.0, 60.0), (-20.0, 90.0, 40.0), (0.0, 90.0, 40.0))]
    check([bool(f) for f in _r51] == [False, True, False, True], _r51)
    # the plan never fails its own check. A far hit with no ball, wherever that player stands; a side hold and one near player, wherever that one stands
    def _own51(boxes, flights, wrists=None, until={}, dead=250, view=920.0):
        """The plan and what the check says of it."""
        tr = _track50(boxes, until)
        frames = [{k: list(map(float, b)) for k, b in boxes.items() if q < until.get(k, 300)} for q in range(300)]
        vx, vw = _tf41.plan_play(None, frames, flights, flights, heard={q: {k: v * _S50 for k, v in w.items()} for q, w in (wrists or {}).items()}, fps=30.0, view=view, far=(7,), serve_frame=20, dead_frame=dead)
        return vx, vw, _run50(vx, flights, wrists, tr, dead, vw, 20)
    for _x51 in (300.0, 1300.0, 1500.0, 1650.0, 1800.0):
        _vx51, _vw51, _r51 = _own51({1: _L50, 2: [1000.0, 500.0, 1200.0, 1000.0], 7: [_x51, 200.0, _x51 + 50.0, 300.0]}, [_fly50(30, 220, 600, 920, 250, 20)], {140: {7: 3.0}})
        check(not _r51['failures'] and _vx51[140] <= _x51 + 25.0 <= _vx51[140] + _vw51[140], ('a far player who hits', _x51, _vx51[140], _vw51[140], _r51['failures']))
    for _x51 in (1100.0, 1300.0, 1500.0, 1700.0):
        _vx51, _vw51, _r51 = _own51({1: [0.0, 500.0, 200.0, 1000.0], 2: [_x51, 500.0, _x51 + 200.0, 1000.0], 7: _F50}, [_fly50(40, _x51 + 100.0, 600, 920, 250), {'pts': [[72 + k, 900.0 - 20.0 * k, 250.0 + 9.0 * k] for k in range(15)], 'body': 0.0}], until={1: 80})
        check(not _r51['failures'] and _r51['lost']['longest_s'] <= 0.9 * qa.PLAY_MAX_LOST_S, ('back from the left side to the only near player', _x51, _r51['lost'], _r51['failures']))

    # a ball that went out: only one that truly leaves at that side, with the window there; and the empty court counts again when the time of the side hold is over
    _out51 = lambda x: [_fly50(40, 220, 600, 920, 250), _fly50(72, 920, 250, x, 480, 15)]
    _to51 = _path50((60, 0), (75, 500))
    _r51 = [_run50(_to51, _out51(x), None, _one50, 140, 1200.0)['failures'] for x in (1630.0, 1650.0)]
    check([bool(f) for f in _r51] == [True, False] and 'a hit beyond the right side of the film' in _r51[0][0], ('seen last 290 columns from the side it was not out, 270 columns from it it was', _r51))
    _r51 = [_run50(_to51, _out51(1650.0), None, _one50, d, 1200.0) for d in (190, 230)]
    check([r['failures'] for r in _r51][0] == [] and len(_r51[1]['failures']) == 1 and 'the play is outside the window for 3.1s from +4.9s' in _r51[1]['failures'][0], ('the 2.0 s from the last sight of it, and no longer', [(r['lost'], r['failures']) for r in _r51]))
    _r51 = _run50(_np37.zeros(300), _out51(1650.0), None, _one50, 140, 1200.0)
    check(any('a hit beyond the right side of the film' in f for f in _r51['failures']), ('the window did not have the ball when it went', _r51['failures']))
    # ... nor one that is too slow to get there, whoever says that there was a hit
    _side51b = lambda facts: {**facts, 'hits': [*[h for h in facts['hits'] if h['pid'] is not None], {'f': 135, 'pid': None, 'way': 1920.0, 'road': True, 'ball': None, 'lo': 1760.0, 'hi': 1920.0, 'w': 1.0, 'stay': 140}]}
    _r51 = [_with50(_side51b, _to51, [_fly50(40, 220, 600, 920, 250), _fly50(72, 920, 250, 1680, 480, m)], None, _one50, 140, 1200.0)['failures'] for m in (55, 40)]
    check([any('a hit beyond the right side' in f for f in r) for r in _r51] == [True, False], ('240 columns from the side at 422 columns a second, and at 585', _r51))
    # ... nor with a hit after it: a near player in the picture hits, and no sound says so
    def _more51(facts):
        box = _track50({1: _L50})['players']['1']['box'][0]
        return {**facts, 'hits': [*facts['hits'], {'f': 125, 'pid': 1, 'lo': box[0], 'hi': box[2], 'ball': None, 'road': True, 'w': 1.0}]}
    _r51 = [_with50(m, _path50((60, 0), (75, 500), (90, 500), (115, 50)), _out51(1650.0), None, _one50, 140, 1200.0) for m in (lambda f: f, _more51)]
    check([bool(r['failures']) for r in _r51] == [False, True] and 'a hit beyond the right side of the film' in _r51[1]['failures'][0], ('somebody played on', [r['failures'] for r in _r51]))

    # the window with no sign: from the place where it turns, the whole way back counts, and it is no goal that it had a speed before it turned
    _blind51 = lambda vx, boxes=None, known=[2] * 100 + [0] * 120 + [2] * 80, keep=[()] * 300, hi=270, **k: qa._moves_blind(_np37.asarray(vx, float), _np37.full(300, 920.0), boxes or [{1: _L50, 2: _R50}] * 300, known, keep, 30.0, 30, hi, lambda a, b: (a, b), lambda q: [], **k)[1]
    _r51 = [_blind51(_path50((100, 500), (130, 341), (190, 341 + d))) for d in (155, 165, 318)]
    check([len(r) for r in _r51] == [0, 1, 1] and _r51[2] == [(100, 190, 318.0)], ('159 columns to the left and more than 160 back', _r51))
    _brake51 = lambda v, d: [500.0 - v / 30.0 * (100 - q) if q <= 100 else 500.0 + min(v / 30.0 * (q - 100), d) for q in range(300)]
    check([len(_blind51(_brake51(v, d))) for v, d in ((420.0, 230.0), (420.0, 240.0), (900.0, 230.0), (900.0, 240.0))] == [0, 1, 0, 1], ('the way to a stand is 73 columns at 420 columns a second, and no more after a quicker cut', [_blind51(_brake51(v, d)) for v, d in ((420.0, 230.0), (900.0, 300.0))]))
    _again51 = lambda d: [500.0 - 14.0 * (100 - q) if q <= 100 else float(_np37.interp(q, (100, 110, 160), (500.0, 490.0, 490.0 + d))) for q in range(300)]
    check([len(_blind51(_again51(d))) for d in (150.0, 200.0)] == [0, 1], ('it turned: that speed is gone', [_blind51(_again51(d)) for d in (150.0, 200.0)]))
    # a lob counts up to the next sign. A far player who walks is no goal. The last players whom the planner keeps, also those after the end of the point
    _walk51 = [{1: [600.0 + max(0, q - 100) * 4.0, 500.0, 800.0 + max(0, q - 100) * 4.0, 1000.0], 2: _R50} for q in range(300)]
    _sky51 = [2] * 60 + [0] * 20 + [2] * 20 + [0] * 120 + [2] * 80
    _r51 = [len(_blind51(_path50((105, 0), (150, 500)), known=k, lobs=[f], keep=[()] * 200 + [(2,)] * 100)) for f, k in ((95, [2] * 100 + [0] * 120 + [2] * 80), (60, _sky51))]
    check(_r51 == [0, 1], ('a lob before a sign is over', _r51))
    _r51 = [len(_blind51(_path50((100, 0), (190, 340)), boxes=_walk51, far=f)) for f in ((), (1,))]
    check(_r51 == [0, 1], ('a near player who walks takes the window along, a far one does not', _r51))
    _r51 = [len(_blind51(_path50((130, 0), (160, 400)), known=[2] * 100 + [0] * 200, keep=[()] * a + [(2,)] * (300 - a), hi=165)) for a in (170, 250)]
    check(_r51 == [0, 1], ('the end of the point is no wall for the planner', _r51))

check(qa._play_summary({}, [], [])['verdict'] == 'NOT JUDGED', 'no clip at all is no pass')
# the verdict: a pass only when nothing failed and everything could be judged
check([qa._result(f, n, {})['verdict'] for f, n in (([], []), ([], ['x']), (['y'], ['x']), (['y'], []))] == ['PASS', 'NOT JUDGED', 'FAIL', 'FAIL'], 'the words')
check([qa._result(f, n, {})['ok'] for f, n in (([], []), ([], ['x']), (['y'], []))] == [True, False, False], 'not judged is no pass')
check(qa.verdict_line(qa._result([], ['x'], {})) == 'NOT JUDGED (1 reasons)' and qa.verdict_line(qa._result(['y'], ['x'], {})) == 'FAIL (1 issues)', 'the line of the log')
import contextlib
import io
_strict38, _lines38, _keep38 = [], [], qa.evaluate_reel
for _args38 in (([], []), ([], ['x'])):
    qa.evaluate_reel = lambda *a, **k: qa._result(*_args38, {})
    try:
        with contextlib.redirect_stdout(io.StringIO()) as _said38:
            _strict38.append(qa.main(['--work', 'none', '--strict']))
        _lines38.append(_said38.getvalue())
    finally:
        qa.evaluate_reel = _keep38
check(_strict38 == [0, 1], 'strict: not judged ends with 1')
check(_lines38 == ['QA_VERDICT PASS\n', 'QA_VERDICT NOT JUDGED (1 reasons)\n  NOT JUDGED: x\n'], _lines38)

# a count of the games from the film alone does not know which team a row is: it says nothing about who serves
with tempfile.TemporaryDirectory() as _td:
    _doc = {'points': [{'serve_t': 5.0, 'sure': True, 'before': {'sets': [0, 0], 'games': [0, 0], 'serving': 1}}]}
    _rows = lambda **k: qa._match_score_rows({'points': [{'id': 'c0', 'serve_t': 5.0}]}, dict(_doc, **k), _td, _td)
    check(qa._serving_teams_for_clips({}, _rows(verdict='agrees with the final score'), _td, _td) == {'c0': 1} and _rows(verdict='counted from the film') == {}, 'the server from a count')

# the guard in tests/highlights-python-ci.test.ts wants the short line: without numpy the checks of the tall window are left out
print('ok', CHECKS, 'checks' if _np37 else 'checks, WITHOUT numpy: the checks of the tall window were left out')



