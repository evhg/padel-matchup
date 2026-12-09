"""Unit checks for option2c_runner.py, archive_plan.py, and modal/option2c_job.py."""
import json
import os
import py_compile
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import archive_plan as ap
import option2c_runner as runner

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


def _game_pts(start_t, games_before, serving, winner, margin, read_override=None):
    rows = []
    a = b = 0
    for j in range(4):
        t = float(start_t + j * 15)
        rd = read_override.get(j, winner) if read_override else winner
        rows.append({
            'serve_t': t,
            'dead_t': t + 8.5,
            'set': 1,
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


# 1. Pass 1 -> Pass 2 Option 2C work-dir flow: weak game queues escalation, Opus merge unlocks score box.
with tempfile.TemporaryDirectory() as td:
    req = {
        'matches': [{
            'code': 'AB12',
            'score': '6-0',
            'players': [
                {'id': 'p1', 'name': 'Erik', 'team': 1},
                {'id': 'p2', 'name': 'Max', 'team': 1},
                {'id': 'p3', 'name': 'Bo', 'team': 2},
                {'id': 'p4', 'name': 'Kai', 'team': 2},
            ],
        }]
    }
    weak_pts = []
    for g in range(6):
        weak_pts.extend(_game_pts(100 + g * 100, (g, 0), g % 2, 0, margin=0.35 if g == 1 else 4.5, read_override={0: None} if g == 1 else None))
    weak_engine = {
        'pairs': ['Erik & Max', 'Bo & Kai'],
        'final': '6-0',
        'ok': True,
        'locks': [{'set': 1, 'end_swap_misfits': [], 'serve_rot_misfits': []}],
        'points': weak_pts,
    }
    cands = [
        {'set': 1, 'serve_t': 100.0, 'last_t': 114.0, 'dead_t': 115.0, 'hits': 12},
        {'set': 1, 'serve_t': 200.0, 'last_t': 209.0, 'dead_t': 210.0, 'hits': 8},
        {'set': 1, 'serve_t': 400.0, 'last_t': 418.0, 'dead_t': 419.0, 'hits': 14},
    ]
    move = {
        'player_distances': {'Erik': {'distance_m': 1450.0, 'margin': 0.04}},
        'player_zones': {'Erik': {'net': 54.0, 'no_mans_land': 16.0, 'back': 30.0}},
        'fastest_shots': {'Erik': {'ok': True, 'kmh': 110.0, 'margin': 0.05}},
    }
    json.dump(req, open(os.path.join(td, 'request.json'), 'w'))
    json.dump(weak_engine, open(os.path.join(td, 'score-engine.json'), 'w'))
    json.dump({'points': [{'serve_t': 200.0, 'winner': None, 'confidence': 0.0}]}, open(os.path.join(td, 'reader-points.json'), 'w'))
    json.dump({'points': cands}, open(os.path.join(td, 'points.json'), 'w'))
    json.dump(move, open(os.path.join(td, 'movement.json'), 'w'))

    p1 = runner.run_work_dir(td, budget_usd=2.00, already_spent_usd=0.25)
    ok(p1['summary']['ready_for_score_box'] is False, f'Pass 1 weak game must block score box: {p1["summary"]}')
    ok(p1['summary']['escalation_selected'] >= 1 and p1['summary']['fits_budget'] is True, f'Pass 1 should queue escalations: {p1["summary"]}')
    ok(os.path.isfile(os.path.join(td, 'option2c-plan.json')) and os.path.isfile(os.path.join(td, 'escalate-queue.json')), 'Pass 1 JSON outputs missing')

    # Pass 2: simulate Opus 5.5 resolving the weak game cleanly -> score box unlocks!
    sure_pts = []
    for g in range(6):
        sure_pts.extend(_game_pts(100 + g * 100, (g, 0), g % 2, 0, margin=4.5))
    sure_engine = {**weak_engine, 'points': sure_pts}
    p2 = runner.merge_escalated_and_replan(
        td,
        escalated_rows=[{'serve_t': 200.0, 'winner': 'A', 'confidence': 0.95, 'model': 'claude-opus-5-5'}],
        updated_engine=sure_engine,
        budget_usd=2.00,
        already_spent_usd=0.31,
    )
    ok(p2['applied_escalations'] == 1 and p2['summary']['ready_for_score_box'] is True, f'Pass 2 should unlock score box: {p2["summary"]}')
    ok(p2['summary']['slowmo_replays'] >= 2 and p2['summary']['stats_emitted'] >= 4, f'Pass 2 missing replays/stats: {p2["summary"]}')
    ok(os.path.isfile(os.path.join(td, 'option2c-final.json')), 'option2c-final.json missing')

# 2. Archive planner protects assets, courts, uploads < 7d, reels < 30d and offloads oldest raw films to 20 TB Drive.
gib = 1 << 30
entries = [
    {'category': 'assets', 'rel_path': 'assets/models', 'bytes': 50 * gib, 'age_days': 90.0},
    {'category': 'courts', 'rel_path': 'courts/club1.json', 'bytes': 1 * gib, 'age_days': 90.0},
    {'category': 'uploads', 'rel_path': 'uploads/active1', 'bytes': 45 * gib, 'age_days': 2.0},
    {'category': 'reels', 'rel_path': 'reels/live1', 'bytes': 5 * gib, 'age_days': 12.0},
    {'category': 'uploads', 'rel_path': 'uploads/old1', 'bytes': 120 * gib, 'age_days': 15.0},
    {'category': 'matches', 'rel_path': 'matches/raw-nov13', 'bytes': 350 * gib, 'age_days': 26.0},
    {'category': 'matches', 'rel_path': 'matches/raw-nov20', 'bytes': 330 * gib, 'age_days': 19.0},
]
plan = ap.build_archive_plan(entries, ceiling_bytes=1024 * gib, target_fill_pct=65.0)
ok(plan['volume_summary']['over_warn_85pct'] is True and plan['volume_summary']['needs_offload'] is True, f'901 GiB should trigger warn/offload: {plan["volume_summary"]}')
chosen_paths = [c['rel_path'] for c in plan['candidates']]
ok('assets/models' not in chosen_paths and 'uploads/active1' not in chosen_paths and 'reels/live1' not in chosen_paths, f'protected paths leaked into archive plan: {chosen_paths}')
ok('matches/raw-nov13' in chosen_paths and plan['projected_after_pct'] <= 65.0, f'archive plan did not bring Modal under 65%: {plan}')
ok(all('rclone copy' in c['copy_cmd'] and 'rclone check' in c['verify_cmd'] for c in plan['candidates']), 'rclone copy/check commands missing')

# 3. modal/option2c_job.py compiles cleanly.
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal', 'option2c_job.py'), doraise=True)
ok(True, 'modal/option2c_job.py compiles')

print(f'ok {checks} checks')
