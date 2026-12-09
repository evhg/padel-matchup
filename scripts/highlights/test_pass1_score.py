"""Unit tests for scripts/highlights/pass1_score.py. usage: python3 -I scripts/highlights/test_pass1_score.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pass1_score as p1

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


# 1. Exact padel END_SWAP parity across regular games 0..11 and tie-break 6-point swaps.
expected_reg = [0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0]
for g, exp in enumerate(expected_reg):
    check(p1.end_swap_parity(g) == exp, f'game {g}: got {p1.end_swap_parity(g)} exp {exp}')
# Tie-break after 6-6 (12 games): points 0..5 stay on game 11's end (0), 6..11 swap (1), 12..17 swap back (0).
for i in range(6):
    check(p1.end_swap_parity(12, i) == 0, f'tb pt {i}')
for i in range(6, 12):
    check(p1.end_swap_parity(12, i) == 1, f'tb pt {i}')
check(p1.end_swap_parity(12, 12) == 0, 'tb pt 12 swaps back')

# 2. fill_near_pair solves Step G3's exact match6 set 1 scenario (6-7 tie-break set, only 11/94 anchored rows).
eng_pts = []
reader_rows = []
t = 100.0
# Build 12 regular games (6 points each = 72 pts) + 1 tie-break (14 pts) = 86 points; anchor only 10 points!
for g in range(12):
    gm_before = [g // 2, (g + 1) // 2] if g % 2 else [g // 2, g // 2]
    true_near = 'A' if p1.end_swap_parity(g) == 0 else 'B'
    for pi in range(6):
        st = round(t, 2)
        eng_pts.append({
            'serve_t': st, 'dead_t': round(st + 10.0, 2), 'set': 1, 'server': f'P{g % 4}',
            'won': 0 if g % 2 == 0 else 1, 'rule': 'adv', 'before': {'games': gm_before, 'sets': [0, 0]},
        })
        # Only populate near_pair on 1 point in games 0, 2, 5, 8, 11 (5 anchors in regular games).
        reader_rows.append({
            'serve_t': st, 'dead_t': round(st + 10.0, 2), 'set': 1, 'server': f'P{g % 4}',
            'near_pair': true_near if (pi == 0 and g in (0, 2, 5, 8, 11)) else None,
        })
        t += 20.0
for ti in range(14):
    st = round(t, 2)
    eng_pts.append({
        'serve_t': st, 'dead_t': round(st + 10.0, 2), 'set': 1, 'server': f'P{ti % 4}',
        'won': ti % 2, 'rule': 'tb', 'before': {'games': [6, 6], 'sets': [0, 0]},
    })
    reader_rows.append({'serve_t': st, 'dead_t': round(st + 10.0, 2), 'set': 1, 'server': f'P{ti % 4}', 'near_pair': None})
    t += 20.0

filled = p1.fill_near_pair(reader_rows, engine={'points': eng_pts})
check(filled['still_missing'] == 0 and filled['filled_parity'] == 81, filled)
check(filled['set_anchors'][1]['p0'] == 'A' and filled['set_anchors'][1]['consensus'] == 1.0, filled['set_anchors'])
# Verify game 1 swapped to B, game 3 back to A, tie-break pt 0 = A, tie-break pt 6 = B, tie-break pt 12 = A.
check(filled['points'][6]['near_pair'] == 'B', 'game 1 must swap to B')
check(filled['points'][18]['near_pair'] == 'A', 'game 3 must swap back to A')
check(filled['points'][72]['near_pair'] == 'A', 'tb pt 0 stays A')
check(filled['points'][78]['near_pair'] == 'B', 'tb pt 6 swaps to B')
check(filled['points'][84]['near_pair'] == 'A', 'tb pt 12 swaps back to A')

# 3. fill_near_pair NEVER invents values when zero anchors exist or when anchors conflict (< 75% consensus).
no_anchor = [{'serve_t': 10.0, 'set': 1, 'server': 'P0', 'near_pair': None}]
res_none = p1.fill_near_pair(no_anchor)
check(res_none['still_missing'] == 1 and res_none['points'][0]['near_pair'] is None, 'must not invent without anchors')

conflict = [
    {'serve_t': 10.0, 'set': 1, 'server': 'P0', 'near_pair': 'A'},
    {'serve_t': 30.0, 'set': 1, 'server': 'P0', 'near_pair': 'B'},  # conflicting same-game anchor (50% < 75%)
    {'serve_t': 50.0, 'set': 1, 'server': 'P0', 'near_pair': None},
]
res_conf = p1.fill_near_pair(conflict)
check(res_conf['filled_parity'] == 0 and res_conf['points'][2]['near_pair'] is None, 'must not propagate conflicting anchors')

# 4. Pure ball votes & calibrated logistic fusion (capped <= 0.88 < honest.SURE 0.95).
flights = [{'t0': 108.0, 't1': 109.5, 'hitter': {'at': [5.0, 4.0]}, 'bounce': [5.0, 16.0]}]  # near (pair A) hits to far (pair B) and bounces there -> A wins!
bv = p1.ball_votes_pure(flights, dead_t=110.0, near_pair='A')
check(bv['bounce'] == 1 and bv['crossed'] == 1 and bv['hitter'] == -1, bv)
w_all, c_all = p1.fuse_winner_votes({'bounce': 1, 'crossed': 1, 'away': 1, 'partners': 1, 'voice': 1})
check(w_all == 'A' and 0.80 <= c_all <= p1.MAX_DETECTOR_CONF < 0.95, (w_all, c_all))
w_tie, c_tie = p1.fuse_winner_votes({'bounce': 0, 'crossed': 0})
check(w_tie is None and c_tie == 0.5, (w_tie, c_tie))

# 5. Break-based set splitting for a 2-set match ("6-3 6-4") with a 180 s set break.
two_set_rows = [
    {'serve_t': 100.0, 'dead_t': 112.0},
    {'serve_t': 130.0, 'dead_t': 142.0},
    {'serve_t': 330.0, 'dead_t': 345.0},  # 188 s gap -> set 2!
    {'serve_t': 365.0, 'dead_t': 378.0},
]
split_rows, n_set = p1.assign_sets_by_breaks(two_set_rows, '6-3 6-4')
check(n_set == 4 and [r['set'] for r in split_rows] == [1, 1, 2, 2], split_rows)

# 6. Full zero-API build_pass1_reader_points integrates serve_cands, ident, flights, after_moves, and sets.
ident = {'bin': 60.0, 'near_pair': [0, 0, 1]}
rallies = [
    {'serve_t': 20.0, 'dead_t': 30.0},
    {'serve_t': 45.0, 'dead_t': 56.0},
    {'serve_t': 130.0, 'dead_t': 142.0},
]
serve_cands = [
    {'t': 20.1, 'end': 'near', 'side': 'R'},
    {'t': 44.9, 'end': 'near', 'side': 'L'},
    {'t': 130.2, 'end': 'far', 'side': 'R'},
]
after_moves = [{'serve_t': 20.0, 'away': 1, 'partners': 1}]
built = p1.build_pass1_reader_points(rallies, serve_cands=serve_cands, after_moves=after_moves, ident=ident, scores='6-3')
check(built['stats']['total'] == 3 and built['stats']['with_near_pair'] == 3 and built['stats']['with_side'] == 3, built['stats'])
check(built['points'][0]['server'] == 'A' and built['points'][0]['winner'] == 'A', built['points'][0])
check(built['points'][2]['near_pair'] == 'B' and built['points'][2]['server'] == 'A', built['points'][2])

# 7. Total-reel $2.00 budget accounting (Modal compute + serve_reader + selective Opus escalation).
b_ok = p1.compute_total_budget({'estimated_cost_usd': 1.57}, serve_reader_clips=0, modal_compute_usd=0.25, budget_usd=2.00)
check(b_ok['under_budget'] is True and abs(b_ok['projected_total_usd'] - 1.82) < 1e-6 and b_ok['escalation_budget_usd'] == 1.75, b_ok)
b_over = p1.compute_total_budget({'estimated_cost_usd': 1.62}, serve_reader_clips=12, modal_compute_usd=0.25, budget_usd=2.00)
check(b_over['under_budget'] is False and b_over['projected_total_usd'] > 2.00, b_over)

# 8. CLI `fill-near-pair --write` updates reader-points.json atomically on disk.
with tempfile.TemporaryDirectory() as td:
    json.dump({'points': reader_rows}, open(os.path.join(td, 'reader-points.json'), 'w'))
    json.dump({'points': eng_pts}, open(os.path.join(td, 'score-engine.json'), 'w'))
    rc = p1._main(['fill-near-pair', td, '--write'])
    check(rc == 0, f'CLI failed: {rc}')
    reloaded = json.load(open(os.path.join(td, 'reader-points.json')))['points']
    check(all(r['near_pair'] in ('A', 'B') for r in reloaded), 'CLI write missed near_pair')

print('ok', CHECKS, 'checks')
