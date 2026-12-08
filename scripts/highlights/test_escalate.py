"""Unit checks for scripts/highlights/escalate.py (Option 2C selective escalation & 4K camera calls)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import escalate

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _pt(t, set_n=1, games=(0, 0), won=0, read=0, conf=0.90, margin=4.5, side_fits=True, unseen=False):
    return {
        'serve_t': None if unseen else float(t),
        'dead_t': None if unseen else float(t) + 6.0,
        'unseen': unseen,
        'set': set_n,
        'won': won,
        'read': read,
        'confidence': conf,
        'side_fits': side_fits,
        'game_margin': margin,
        'before': {'serving': 0, 'sets': [0, 0], 'games': list(games), 'p': [0, 0]},
    }


# 1. Clean high-margin match needs zero escalations.
clean_engine = {
    'pairs': ['Erik & Max', 'Bo & Kai'],
    'ok': True,
    'locks': [{'set': 1, 'end_swap_misfits': [], 'serve_rot_misfits': []}],
    'points': [
        _pt(10, games=(0, 0), won=0, read=0, conf=0.92, margin=4.2),
        _pt(30, games=(0, 0), won=0, read=0, conf=0.88, margin=4.2),
        _pt(60, games=(1, 0), won=1, read=1, conf=0.90, margin=5.0),
    ],
}
p0 = escalate.plan_escalations(clean_engine)
ok(p0['candidates'] == 0 and p0['selected'] == [], f'clean match should escalate 0: {p0}')
ok(p0['fits_budget'] is True and p0['estimated_cost_usd'] == 0.0, 'clean match fits budget')
ok(p0['weak_games'] == [], 'clean match has no weak games')

# 2. Priority ordering: lock_misfit (1) > weak_game_unsure/flip (2) > weak_game/side_misfit (3) > unsure_point/low_conf_flip (4).
mixed_engine = {
    'pairs': ['Erik & Max', 'Bo & Kai'],
    'ok': True,
    'locks': [{
        'set': 1,
        'end_swap_misfits': [{'game': 2, 'kind': 'expected_swap'}],
        'serve_rot_misfits': [],
    }],
    'points': [
        # Game 1 (sure game, margin 5.0): one unsure point (prio 4), one low-conf flip (prio 4), one human truth (ignored), one unseen (ignored)
        _pt(10, games=(0, 0), won=0, read=None, conf=None, margin=5.0),
        _pt(20, games=(0, 0), won=0, read=1, conf=0.60, margin=5.0),
        _pt(25, games=(0, 0), won=0, read=1, conf=1.0, margin=5.0),
        _pt(28, games=(0, 0), won=0, read=None, conf=None, margin=5.0, unseen=True),
        # Game 2 (end_swap lock misfit -> prio 1)
        _pt(40, games=(1, 0), won=1, read=1, conf=0.85, margin=3.5),
        # Game 3 (weak game, margin 0.25): one unsure (prio 2), one flip (prio 2), one agreed (prio 3)
        _pt(70, games=(1, 1), won=0, read=0, conf=0.80, margin=0.25),
        _pt(80, games=(1, 1), won=0, read=None, conf=None, margin=0.25),
        _pt(90, games=(1, 1), won=0, read=1, conf=0.75, margin=0.25),
        # Game 4 (sure game, side misfit -> prio 3)
        _pt(120, games=(2, 1), won=1, read=1, conf=0.90, margin=4.0, side_fits=False),
    ],
}
p1 = escalate.plan_escalations(mixed_engine, budget_usd=2.00, already_spent_usd=0.0, cost_per_point=0.058)
ok(p1['candidates'] == 7, f'expected 7 candidates (skipped human 1.0 and unseen), got {p1["candidates"]}')
times = [c['serve_t'] for c in p1['selected']]
ok(times[0] == 40.0 and p1['selected'][0]['priority'] == 1, f'lock misfit must be first: {p1["selected"][0]}')
ok(times[1] == 80.0 and p1['selected'][1]['priority'] == 2, f'weak-game unsure must be second: {p1["selected"][1]}')
ok(times[2] == 90.0 and p1['selected'][2]['priority'] == 2, f'weak-game flip must be third: {p1["selected"][2]}')
ok(set(times[3:5]) == {70.0, 120.0}, f'prio 3 items should be 70 and 120: {times}')
ok(times[5] == 10.0 and times[6] == 20.0, f'prio 4 unsure before low-conf flip: {times}')
ok(len(p1['weak_games']) == 2, f'game 2 (lock) + game 3 (weak margin) = 2 weak games: {p1["weak_games"]}')

# 3. Hard budget cap enforces max_calls strictly inside remaining USD.
p_cap = escalate.plan_escalations(mixed_engine, budget_usd=2.00, already_spent_usd=1.85, cost_per_point=0.058)
# remaining = 0.15 -> floor(0.15 / 0.058) = 2 calls
ok(p_cap['max_calls'] == 2, f'expected max_calls=2, got {p_cap["max_calls"]}')
ok(len(p_cap['selected']) == 2 and p_cap['deferred'] == 5, f'expected 2 selected, 5 deferred: {p_cap}')
ok(p_cap['fits_budget'] is False, 'deferred > 0 means fits_budget is False')
ok(p_cap['estimated_cost_usd'] <= p_cap['remaining_usd'] + 1e-9, 'estimated cost must not exceed remaining budget')

# 4. Zero / over-spent budget returns 0 calls safely.
p_zero = escalate.plan_escalations(mixed_engine, budget_usd=2.00, already_spent_usd=2.50, cost_per_point=0.058)
ok(p_zero['max_calls'] == 0 and p_zero['selected'] == [] and p_zero['remaining_usd'] == 0.0, 'over-spent budget must select 0')

# 5. merge_escalations overrides unsure or lower-conf answers and preserves metadata without mutating input.
base = [
    {'serve_t': 10.0, 'winner': None, 'confidence': None},
    {'serve_t': 40.0, 'winner': 'A', 'confidence': 0.65},
    {'serve_t': 70.0, 'winner': 'B', 'confidence': 0.92},
]
esc = [
    {'serve_t': 10.4, 'winner': 'B', 'confidence': 0.90, 'first_touch': 'floor_in', 'returned': False, 'model': 'opus'},
    {'serve_t': 40.0, 'winner': 'B', 'confidence': 0.85, 'first_touch': 'net'},
    {'serve_t': 70.0, 'winner': 'A', 'confidence': 0.70},   # lower conf than base 0.92 -> do not overwrite
    {'serve_t': 999.0, 'winner': 'A', 'confidence': 0.95},  # unmatched timestamp
]
m = escalate.merge_escalations(base, esc)
ok(m['applied'] == 2 and m['unmatched'] == [999.0], f'unexpected merge stats: {m}')
ok(m['points'][0]['winner'] == 'B' and m['points'][0]['escalated'] is True and m['points'][0]['first_touch'] == 'floor_in', 'unsure filled')
ok(m['points'][1]['winner'] == 'B' and m['points'][1]['first_pass_winner'] == 'A', 'higher conf overrode')
ok(m['points'][2]['winner'] == 'B' and m['points'][2]['confidence'] == 0.92, 'lower conf did not overwrite')
ok(base[0]['winner'] is None, 'base input list must not be mutated')

# 6. budget_summary projects full-match Option 2C spend accurately.
bs_pass = escalate.budget_summary(total_points=160, first_pass_cost_per_pt=0.002, escalate_rate=0.12, escalate_cost_per_pt=0.058)
ok(bs_pass['under_cap'] is True and bs_pass['total_usd'] < 2.00, f'cheap first pass + 12% Opus should fit $2 cap: {bs_pass}')
bs_fail = escalate.budget_summary(total_points=160, first_pass_cost_per_pt=0.058, escalate_rate=0.0)
ok(bs_fail['under_cap'] is False and bs_fail['total_usd'] > 9.0, f'full Opus must exceed $2 cap: {bs_fail}')

# 7. Camera calls: explicit played_as_winner mismatch + typed_score forced flip in sure game, ignoring low-conf & weak-game flips.
cc_engine = {
    'pairs': ['Erik & Max', 'Bo & Kai'],
    'ok': True,
    'points': [
        _pt(100, games=(2, 1), won=1, read=0, conf=0.92, margin=4.5),   # sure game forced B, rules say A (floor_in) -> camera call!
        _pt(150, games=(2, 2), won=0, read=0, conf=0.90, margin=4.0),   # explicit played_as_winner=B vs rules A -> camera call!
        _pt(200, games=(3, 2), won=1, read=0, conf=0.90, margin=0.3),   # weak game -> NOT sure enough for typed_score camera call
        _pt(250, games=(3, 3), won=1, read=0, conf=0.72, margin=5.0),   # below min_confidence 0.85 -> ignored
        _pt(300, games=(4, 3), won=0, read=0, conf=0.95, margin=5.0),   # rules agree with played -> ignored
    ],
}
reader_rows = [
    {'serve_t': 100.3, 'rules_winner': 'A', 'confidence': 0.92, 'first_touch': 'floor_in', 'returned': False},
    {'serve_t': 150.0, 'rules_winner': 'A', 'played_as_winner': 'B', 'confidence': 0.90, 'first_touch': 'wall_direct'},
    {'serve_t': 200.0, 'rules_winner': 'A', 'confidence': 0.90, 'first_touch': 'floor_out'},
    {'serve_t': 250.0, 'rules_winner': 'A', 'confidence': 0.72, 'first_touch': 'floor_in'},
    {'serve_t': 300.0, 'rules_winner': 'A', 'confidence': 0.95, 'first_touch': 'floor_in'},
]
calls = escalate.find_camera_calls(cc_engine, reader_rows)
ok(len(calls) == 2, f'expected 2 camera calls, got {len(calls)}: {calls}')
ok(calls[0]['serve_t'] == 100.3 and calls[0]['source'] == 'typed_score', f'first call mismatch: {calls[0]}')
ok(calls[0]['headline'] == 'The 4K camera says this ball bounced in.', f'wrong headline: {calls[0]["headline"]}')
ok(calls[0]['rules_pair'] == 'Erik & Max' and calls[0]['played_pair'] == 'Bo & Kai', 'pair labels wrong')
ok(calls[1]['serve_t'] == 150.0 and calls[1]['source'] == 'played_as', f'second call mismatch: {calls[1]}')
ok('hit the glass' in calls[1]['headline'], f'wrong wall_direct headline: {calls[1]["headline"]}')
ok(escalate.camera_call_headline(None) == 'The 4K camera calls this point the other way.', 'fallback headline wrong')

print(f'ok {checks} checks')
