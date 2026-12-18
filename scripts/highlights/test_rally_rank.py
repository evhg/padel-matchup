"""Unit checks for scripts/highlights/rally_rank.py (v8 fast-reel ranker & one-clip-one-point guard)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rally_rank as rr

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Skip leading first-serve fault & let so clip opens on the played serve.
fault_pt = {
    'serve_t': 100.0,
    'serves': [
        {'t': 100.0, 'outcome': 'fault'},
        {'t': 106.5, 'outcome': 'let'},
        {'t': 112.0, 'outcome': 'in'},
    ],
    'last_t': 124.0,
    'dead_t': 124.8,
    'hits': 10,
}
c1 = rr.enforce_one_point(fault_pt)
ok(c1['valid'] is True and c1['serve_t'] == 112.0 and c1['skipped_faults'] == 2, f'fault/let skip failed: {c1}')
ok(c1['start_t'] == 110.5 and c1['end'] == 127.4, f'start/end bounds wrong: {c1}')

# 2. Double fault / no played serve is rejected cleanly.
df_pt = {'serve_t': 10.0, 'serves': [{'t': 10.0, 'outcome': 'fault'}, {'t': 16.0, 'outcome': 'fault'}], 'last_t': 17.0}
c_df = rr.enforce_one_point(df_pt)
ok(c_df['valid'] is False and c_df['reject_reason'] == 'no_played_serve', f'double fault should be rejected: {c_df}')

# 3. Double-point clip is trimmed strictly before the next serve.
dbl_pt = {
    'serve_t': 200.0,
    'last_t': 226.0,
    'dead_t': 227.0,
    'hit_times': [200.0, 201.5, 203.0, 205.0, 207.0, 218.0, 220.0, 226.0],
}
c_dbl = rr.enforce_one_point(dbl_pt, all_serves=[200.0, 218.0])
ok(c_dbl['valid'] is True and c_dbl['clipped_double_point'] is True, f'double point not detected: {c_dbl}')
ok(c_dbl['end'] <= 218.0 - rr.NEXT_GUARD_S + 0.01, f'clip ran into next serve: {c_dbl}')
ok(c_dbl['hits'] == 5 and c_dbl['last_t'] == 207.0, f'second point hits not trimmed: {c_dbl}')

# 4. Honest rally titles: 'Long rally' >= 18 s & >= 12 hits; 'Marathon rally' >= 28 s & >= 18 hits!
ok(rr.honest_rally_title(11.0, hits_count=8) == '', '11s 8-hit medium rally must NOT be called Long rally')
ok(rr.honest_rally_title(21.0, hits_count=14) == 'Long rally', '21s 14-hit rally should be Long rally (not Marathon)')
ok(rr.honest_rally_title(21.0, hits_count=8) == '', '21s 8-hit rally must NOT be Long rally')
ok(rr.honest_rally_title(29.5, hits_count=19) == 'Marathon rally', '29.5s 19-hit rally should be Marathon rally')
ok(rr.honest_rally_title(4.0, hits_count=3, special='out_of_court') == 'Out of the court', 'special title failed')
ok(rr.honest_rally_title(5.0, hits_count=4, special=['smash_winner', 'camera_call']) == '4K camera call', 'camera_call takes priority')

# 5. Short routine error rejected, while short smash winner or verified post-point laugh stays!
short_err = rr.enforce_one_point({'serve_t': 50.0, 'last_t': 52.0, 'dead_t': 52.6, 'hits': 2})
s_err = rr.score_rally(short_err)
ok(s_err['eligible'] is False and s_err['reject_reason'] == 'short_routine_error', f'short error must be rejected: {s_err}')

short_smash = rr.enforce_one_point({'serve_t': 50.0, 'last_t': 52.5, 'dead_t': 53.0, 'hits': 3, 'special': 'smash_winner'})
s_smash = rr.score_rally(short_smash)
ok(s_smash['eligible'] is True and s_smash['score'] >= 30.0, f'short smash winner must stay: {s_smash}')

# Laugh outside 0-6 s window or without visual reaction must NOT rescue a short error!
bad_laugh = rr.enforce_one_point({'serve_t': 50.0, 'last_t': 52.0, 'dead_t': 52.6, 'hits': 2, 'reaction_score': 0.9, 'reaction_offset_s': 8.5, 'has_visual_reaction': True})
ok(rr.score_rally(bad_laugh)['eligible'] is False, 'laugh at +8.5 s (> 6 s) must not count')
no_vis_laugh = rr.enforce_one_point({'serve_t': 50.0, 'last_t': 52.0, 'dead_t': 52.6, 'hits': 2, 'reaction_score': 0.9, 'reaction_offset_s': 2.0, 'has_visual_reaction': False})
ok(rr.score_rally(no_vis_laugh)['eligible'] is False, 'laugh without visual reaction must not count')
good_laugh = rr.enforce_one_point({'serve_t': 50.0, 'last_t': 52.0, 'dead_t': 52.6, 'hits': 2, 'reaction_score': 0.85, 'reaction_offset_s': 2.0, 'has_visual_reaction': True})
ok(rr.score_rally(good_laugh)['eligible'] is True and 'reaction' in rr.score_rally(good_laugh)['reasons'], 'valid post-point reaction should qualify')

# 6. select_reel_rallies balances across sets, drops overlaps & short errors, caps at max_clips, returns chronological order.
pts = [
    # Set 1: 4 strong rallies + 1 short routine error
    {'set': 1, 'serve_t': 100.0, 'last_t': 114.0, 'dead_t': 114.8, 'hits': 12},
    {'set': 1, 'serve_t': 140.0, 'last_t': 152.0, 'dead_t': 152.8, 'hits': 10},
    {'set': 1, 'serve_t': 180.0, 'last_t': 195.0, 'dead_t': 195.8, 'hits': 13, 'special': 'retrieval'},
    {'set': 1, 'serve_t': 220.0, 'last_t': 231.0, 'dead_t': 231.8, 'hits': 9},
    {'set': 1, 'serve_t': 260.0, 'last_t': 262.0, 'dead_t': 262.5, 'hits': 2},  # short error -> rejected
    # Set 2: 2 decent rallies (lower score than set 1's 4th, but set balancing guarantees set 2 is represented!)
    {'set': 2, 'serve_t': 500.0, 'last_t': 507.5, 'dead_t': 508.2, 'hits': 6},
    {'set': 2, 'serve_t': 540.0, 'last_t': 546.0, 'dead_t': 546.8, 'hits': 5},
    # Set 3: 1 camera call moment
    {'set': 3, 'serve_t': 800.0, 'last_t': 805.0, 'dead_t': 805.8, 'hits': 5, 'special': 'camera_call'},
]
res = rr.select_reel_rallies(pts, max_clips=4, max_seconds=120.0, spread_sets=True)
sel = res['selected']
ok(len(sel) == 4, f'expected 4 selected clips, got {len(sel)}')
ok(res['summary']['rejected_short_error'] == 1, f'expected 1 short error rejected: {res["summary"]}')
# Chronological order guaranteed
ok([c['serve_t'] for c in sel] == sorted(c['serve_t'] for c in sel), 'selected clips must be chronological')
# All 3 sets represented!
ok({c['set'] for c in sel} == {1, 2, 3}, f'expected all 3 sets represented: {[c["set"] for c in sel]}')
# Camera call clip selected with its honest title
ok(any(c['serve_t'] == 800.0 and c['title'] == '4K camera call' for c in sel), 'camera call clip missing')

print(f'ok {checks} checks')
