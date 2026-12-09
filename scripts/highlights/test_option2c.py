"""Unit checks for scripts/highlights/option2c.py (end-to-end Option 2C pipeline orchestrator)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import option2c as o2c

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _game_pts(start_t, set_n, games_before, serving, winner, margin, read_override=None):
    """Build a clean 4-point game in score_engine.py output format."""
    rows = []
    a = b = 0
    for j in range(4):
        t = float(start_t + j * 15)
        rd = read_override.get(j, winner) if read_override else winner
        rows.append({
            'serve_t': t,
            'dead_t': t + 8.5,
            'set': set_n,
            'server': 'Erik' if serving == 0 else 'Bo',
            'won': winner,
            'read': rd,
            'confidence': 0.92 if rd is not None else None,
            'rule': 'adv',
            'side': 'RL'[j % 2],
            'side_fits': True,
            'game_margin': margin,
            'before': {'serving': serving, 'sets': [0, 0], 'games': list(games_before), 'p': [a, b]},
        })
        if winner == 0:
            a += 1
        else:
            b += 1
    return rows


# Build a 6-0 set (6 sure games, 24 points) with 1 high-confidence 4K camera call on game 2 point 0.
sure_pts = []
for g in range(6):
    sure_pts.extend(_game_pts(100 + g * 100, 1, (g, 0), serving=g % 2, winner=0, margin=4.5, read_override={0: 1} if g == 1 else None))

sure_engine = {
    'pairs': ['Erik & Max', 'Bo & Kai'],
    'final': '6-0',
    'ok': True,
    'locks': [{'set': 1, 'end_swap_misfits': [], 'serve_rot_misfits': []}],
    'points': sure_pts,
}
reader_rows = [
    {'serve_t': 200.0, 'rules_winner': 'B', 'confidence': 0.93, 'first_touch': 'floor_in', 'returned': False},
]
cand_points = [
    {'set': 1, 'serve_t': 100.0, 'last_t': 113.0, 'dead_t': 114.0, 'hits': 11},       # 14s long rally
    {'set': 1, 'serve_t': 200.0, 'last_t': 204.0, 'dead_t': 204.6, 'hits': 3},        # short, rescued by 4K camera call!
    {'set': 1, 'serve_t': 300.0, 'last_t': 302.0, 'dead_t': 302.5, 'hits': 2},        # short routine error -> rejected
    {'set': 1, 'serve_t': 400.0, 'last_t': 419.0, 'dead_t': 420.0, 'hits': 15},       # 20s marathon rally
]

res_sure = o2c.run_option2c(
    scores='6-0',
    engine=sure_engine,
    reader_rows=reader_rows,
    candidate_points=cand_points,
    player_distances={'Erik': {'distance_m': 1350.0, 'margin': 0.04}, 'Bo': {'distance_m': 1200.0, 'margin': 0.15}},
    player_zones={'Erik': {'net': 52.0, 'no_mans_land': 16.0, 'back': 32.0}},
    fastest_shots={'Erik': {'ok': True, 'kmh': 112.0, 'margin': 0.05}},
    pair_players={0: ('Erik', 'Max'), 1: ('Bo', 'Kai')},
    team_of={'Erik': 0, 'Max': 0, 'Bo': 1, 'Kai': 1},
    found_points=24,
    already_spent_usd=0.30,
)

# 1. Sure set passes honest.tiers -> ready_for_score_box True, 0 escalations needed!
ok(res_sure['ready_for_score_box'] is True, f'sure 6-0 set should be ready for score box: {res_sure["honest_tiers"]}')
ok(res_sure['escalation_plan']['candidates'] == 0, f'sure set should need 0 escalations: {res_sure["escalation_plan"]}')

# 2. 4K camera call surfaced AND automatically rescued point 200.0 into the reel with title '4K camera call'!
ok(len(res_sure['camera_calls']) == 1 and res_sure['camera_calls'][0]['serve_t'] == 200.0, f'camera call missing: {res_sure["camera_calls"]}')
sel = res_sure['reel']['selected']
ok(len(sel) == 3, f'expected 3 selected clips (14s, camera_call, 20s; short error dropped), got {len(sel)}')
ok(any(c['serve_t'] == 200.0 and c['title'] == '4K camera call' for c in sel), f'camera call clip not titled/selected: {sel}')
ok(all(c.get('won') == 0 for c in sel), f'4-point sure games force winners on every point: {sel}')

# 3. Match stats & reel card respect 10% margin gate (Bo's 0.15 margin distance dropped!).
kinds = {r['kind'] for r in res_sure['match_stats']['stats']}
ok({'gamesInRow', 'breaks', 'longestRally', 'distance', 'fastestShot'}.issubset(kinds), f'missing stats: {kinds}')
ok(len(res_sure['match_stats']['dropped']) == 1 and res_sure['match_stats']['dropped'][0]['player'] == 'Bo', 'noisy Bo distance must be dropped')
ok(len(res_sure['reel_card']) == 6, f'expected 6 reel card tiles: {res_sure["reel_card"]}')

# 3b. Native-60fps 2x slow-mo replay inserts prioritize the 4K camera call and stay inside 200 s cap.
rp = res_sure['replay_inserts']
ok(rp['fits_cap'] is True and len(rp['replays']) == 3, f'expected 3 spaced replays (100s, 200s camera call, 400s): {rp}')
ok(any(r['kind'] == 'camera_call' for r in rp['replays']), f'camera call replay missing: {rp["replays"]}')

# 4. Weak-margin set (margin=0.4 < GAME_SURE) -> ready_for_score_box False, escalations planned inside $2.00 cap,
#    score-dependent game stats stripped, and per-point `won` stripped from weak-game clips!
weak_pts = []
for g in range(6):
    margin = 0.40 if g == 2 else 4.5
    read_ov = {1: None} if g == 2 else None
    weak_pts.extend(_game_pts(100 + g * 100, 1, (g, 0), serving=g % 2, winner=0, margin=margin, read_override=read_ov))
weak_engine = {
    'pairs': ['Erik & Max', 'Bo & Kai'],
    'final': '6-0',
    'ok': True,
    'locks': [{'set': 1, 'end_swap_misfits': [], 'serve_rot_misfits': []}],
    'points': weak_pts,
}
res_weak = o2c.run_option2c(
    scores='6-0',
    engine=weak_engine,
    candidate_points=cand_points,
    pair_players={0: ('Erik', 'Max'), 1: ('Bo', 'Kai')},
    found_points=24,
    budget_usd=2.00,
    already_spent_usd=0.40,
)
ok(res_weak['ready_for_score_box'] is False, 'weak game must block score box')
ok(res_weak['escalation_plan']['candidates'] >= 1 and res_weak['escalation_plan']['fits_budget'] is True, f'weak game should schedule escalations inside cap: {res_weak["escalation_plan"]}')
# Weak game 3 (serve_t=300..345) has no sure game stats in match_stats!
weak_kinds = {r['kind'] for r in res_weak['match_stats']['stats']}
ok('gamesInRow' not in weak_kinds and 'breaks' not in weak_kinds, f'game-dependent stats must be stripped when games not sure: {weak_kinds}')

print(f'ok {checks} checks')
