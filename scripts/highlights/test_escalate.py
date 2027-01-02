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

# 8. plan_decider_wave picks ONLY the last point of each weak regular game (4x-6x cheaper than full plan_escalations).
w_plan = escalate.plan_decider_wave(mixed_engine, budget_usd=2.00, already_spent_usd=0.0, cost_per_point=0.058)
ok(w_plan['wave'] == 'deciders' and w_plan['candidates'] == 2, f'expected 2 deciders (game 2 + game 3), got {w_plan}')
ok([c['serve_t'] for c in w_plan['selected']] == [40.0, 90.0], f'expected last point of game 2 (40.0) and game 3 (90.0): {w_plan["selected"]}')
ok(w_plan['estimated_cost_usd'] == round(2 * 0.058, 4), f'wrong decider wave cost: {w_plan["estimated_cost_usd"]}')

# 9. REAL score_engine.py 2-set match round-trip proof ("6-4 6-3", 19 games, 95 points):
#    (a) Noisy Pass 1 (6 weak games) -> Wave 1 escalates ONLY the weak-game deciders -> proves 19/19 games for <= $0.60 API!
#    (b) Even 100% blind Pass 1 (0 winner signals on all 95 points) -> Wave 1 escalates 18 deciders ($1.044 vs $5.51 naive) -> proves 19/19 games!
import json, subprocess, tempfile, honest
with tempfile.TemporaryDirectory() as td:
    match_json = os.path.join(td, 'match.json')
    json.dump({'pair_a': 'Pair A', 'pair_b': 'Pair B', 'names': {'0': 'P0', '1': 'P1', '2': 'P2', '3': 'P3'},
               'team': {'0': 0, '1': 0, '2': 1, '3': 1}}, open(match_json, 'w'))
    # Set 1: 6-4 (10 games). Set 2: 6-3 (9 games). Alternating padel serve order: P0 (A) -> P2 (B) -> P1 (A) -> P3 (B).
    set_winners = [[0, 0, 1, 0, 1, 0, 1, 0, 1, 0], [0, 1, 0, 1, 0, 1, 0, 0, 0]]
    serve_cycle = ['P0', 'P2', 'P1', 'P3']
    pts_pass1 = []
    pts_blind = []
    truth_by_t = {}
    t = 100.0
    for si, gws in enumerate(set_winners, 1):
        for gi, gw in enumerate(gws):
            srv = serve_cycle[gi % 4]
            seq = [1 - gw, gw, gw, gw, gw]
            noisy = (si == 1 and gi in (1, 2, 5, 6)) or (si == 2 and gi in (1, 2))
            for pi, w in enumerate(seq):
                st = round(t, 2)
                truth_by_t[st] = w
                read_w = (1 - w) if (noisy and pi in (0, 2, 4)) else w
                conf = 0.58 if noisy else 0.85
                base_row = {
                    'serve_t': st, 'dead_t': round(st + 8.0, 2), 'set': si, 'server': srv,
                    'side': 'R' if pi % 2 == 0 else 'L',
                    'near_pair': 0 if (((gi + 1) // 2) % 2 == 0) else 1,
                }
                pts_pass1.append(dict(base_row, winner=read_w, confidence=conf))
                pts_blind.append(dict(base_row, winner=None, confidence=None))
                t += 18.0
        t += 120.0

    hl_dir = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ, HL_MATCH=match_json)

    # 9a. Noisy Pass 1 -> Wave-1 deciders prove all 19/19 games cleanly under $1.00 API.
    rp_path = os.path.join(td, 'reader-points.json')
    eng_path = os.path.join(td, 'score-engine.json')
    json.dump({'points': pts_pass1}, open(rp_path, 'w'))
    r1 = subprocess.run([sys.executable, os.path.join(hl_dir, 'score_engine.py'), eng_path, '6-4 6-3', rp_path],
                        env=env, capture_output=True, text=True)
    ok(r1.returncode == 0, f'pass1 score_engine failed: {r1.stderr}')
    eng1 = json.load(open(eng_path))
    tier1 = honest.tiers(['6-4 6-3'], len(pts_pass1), engine=eng1)
    ok(tier1['sets'] is True and tier1['games'] is False, f'expected noisy pass1 to fail games tier: {tier1}')

    full_plan = escalate.plan_escalations(eng1, budget_usd=10.00, cost_per_point=0.058)
    wave1 = escalate.plan_decider_wave(eng1, budget_usd=1.75, cost_per_point=0.058)
    ok(len(wave1['selected']) < len(full_plan['selected']), f'decider wave must beat full plan: {len(wave1["selected"])} vs {len(full_plan["selected"])}')
    ok(wave1['estimated_cost_usd'] <= 0.70, f'noisy 2-set wave 1 should cost <= $0.70 API: {wave1["estimated_cost_usd"]}')
    wave1_def = escalate.plan_decider_wave(eng1, budget_usd=1.75)
    ok(len(wave1_def['selected']) == 4 and wave1_def['cost_per_point'] == escalate.ANTHROPIC_ESCALATE_COST_USD and wave1_def['estimated_cost_usd'] == 1.44, f'at default price ($0.36), $1.75 must select 4 reads: {wave1_def}')

    esc_rows = [{'serve_t': c['serve_t'], 'winner': truth_by_t[c['serve_t']], 'confidence': 0.95} for c in wave1['selected']]
    merged = escalate.merge_escalations(pts_pass1, esc_rows)
    json.dump({'points': merged['points']}, open(rp_path, 'w'))
    r2 = subprocess.run([sys.executable, os.path.join(hl_dir, 'score_engine.py'), eng_path, '6-4 6-3', rp_path],
                        env=env, capture_output=True, text=True)
    ok(r2.returncode == 0, f'pass2 score_engine failed: {r2.stderr}')
    eng2 = json.load(open(eng_path))
    tier2 = honest.tiers(['6-4 6-3'], len(pts_pass1), engine=eng2)
    ok(tier2['sets'] is True and tier2['games'] is True and tier2['sure_games'] == [19, 19], f'Wave-1 deciders must prove 19/19 games: {tier2}')

    # 9b. Even 100% blind Pass 1 -> Wave-1 deciders cost ~$1.044 (vs $5.51 naive) and prove ALL 19/19 games!
    json.dump({'points': pts_blind}, open(rp_path, 'w'))
    subprocess.run([sys.executable, os.path.join(hl_dir, 'score_engine.py'), eng_path, '6-4 6-3', rp_path], env=env, check=True, capture_output=True)
    eng_b1 = json.load(open(eng_path))
    fb = escalate.plan_escalations(eng_b1, budget_usd=10.00, cost_per_point=0.058)
    wb = escalate.plan_decider_wave(eng_b1, budget_usd=1.75, cost_per_point=0.058)
    ok(fb['estimated_cost_usd'] > 5.0 and wb['estimated_cost_usd'] <= 1.15, f'blind 2-set wave1 ({wb["estimated_cost_usd"]}) vs full ({fb["estimated_cost_usd"]})')
    esc_b = [{'serve_t': c['serve_t'], 'winner': truth_by_t[c['serve_t']], 'confidence': 0.95} for c in wb['selected']]
    json.dump({'points': escalate.merge_escalations(pts_blind, esc_b)['points']}, open(rp_path, 'w'))
    subprocess.run([sys.executable, os.path.join(hl_dir, 'score_engine.py'), eng_path, '6-4 6-3', rp_path], env=env, check=True, capture_output=True)
    tier_b2 = honest.tiers(['6-4 6-3'], len(pts_blind), engine=json.load(open(eng_path)))
    ok(tier_b2['sets'] is True and tier_b2['games'] is True and tier_b2['sure_games'] == [19, 19], f'blind wave1 must prove 19/19 games: {tier_b2}')

# 10. plan_round_robin_wave spreads 1 read across every weak game before taking a 2nd read in any game.
rr_engine = {
    'ok': True,
    'locks': [],
    'points': [
        _pt(10, games=(0, 0), won=0, read=None, conf=None, margin=0.2),
        _pt(20, games=(0, 0), won=0, read=1, conf=0.60, margin=0.2),
        _pt(30, games=(1, 0), won=1, read=None, conf=None, margin=0.4),
        _pt(40, games=(1, 0), won=1, read=0, conf=0.62, margin=0.4),
        _pt(50, games=(1, 1), won=0, read=None, conf=None, margin=0.8),
        _pt(60, games=(2, 1), won=1, read=None, conf=None, margin=1.2),
    ],
}
rr4 = escalate.plan_round_robin_wave(rr_engine, budget_usd=0.25, cost_per_point=0.058, max_per_game=2)
ok(rr4['wave'] == 'round_robin' and len(rr4['selected']) == 4, rr4)
ok([c['game'] for c in rr4['selected']] == [1, 2, 3, 4], f'must pick 1 from each weak game first: {rr4["selected"]}')
rr6 = escalate.plan_round_robin_wave(rr_engine, budget_usd=1.00, cost_per_point=0.058, max_per_game=2)
ok([c['game'] for c in rr6['selected']] == [1, 2, 3, 4, 1, 2], f'round 1 then picks 2nd point in games 1 and 2: {rr6["selected"]}')

# 11. plan_bottleneck_batch targets coupled 0.0 bottleneck games first (putting the solo weak Team-1 game #1) and prefers mismatches.
bn_engine = {
    'ok': True,
    'locks': [],
    'points': [
        # Game 1 (0-0, winner 0, margin 0.0): 1 mismatch (t=10), 1 low_conf (t=20), 1 decider (t=30)
        _pt(10, games=(0, 0), won=0, read=1, conf=0.75, margin=0.0),
        _pt(20, games=(0, 0), won=0, read=0, conf=0.60, margin=0.0),
        _pt(30, games=(0, 0), won=0, read=0, conf=0.75, margin=0.0),
        # Game 3 (1-1, winner 0, margin 2.66): non-bottleneck dragged down by Game 6
        _pt(40, games=(1, 1), won=0, read=1, conf=0.75, margin=2.66),
        # Game 5 (2-2, winner 0, margin 2.83): non-bottleneck dragged down by Game 6
        _pt(50, games=(2, 2), won=0, read=None, conf=None, margin=2.83),
        # Game 6 (3-2, winner 1, margin 0.0): ONLY weak Team-1 game! 1 mismatch at conf=0.85 (t=60, Step K1), 1 decider (t=70)
        _pt(60, games=(3, 2), won=1, read=0, conf=0.85, margin=0.0),
        _pt(70, games=(3, 2), won=1, read=1, conf=0.60, margin=0.0),
        # Game 7 (3-3, winner 0, margin 1.10)
        _pt(80, games=(3, 3), won=0, read=1, conf=0.75, margin=1.10),
    ],
}
bn4 = escalate.plan_bottleneck_batch(bn_engine, budget_usd=1.00, cost_per_point=0.058, batch_size=4, max_per_game=2)
ok(bn4['wave'] == 'bottleneck' and len(bn4['selected']) == 4, bn4)
# Solo weak Team-1 game (game 6) must go first, paired with game 1, both picking mismatches first then 2nd point!
ok([c['serve_t'] for c in bn4['selected']] == [60.0, 10.0, 70.0, 30.0], f'expected bottleneck mismatches+deciders first: {bn4["selected"]}')
ok(len(bn4['bottleneck_games']) == 2 and [g['game'] for g in bn4['bottleneck_games']] == [6, 1], bn4['bottleneck_games'])

# 12. combine_independent_reads fuses agreeing Gemini (0.78) + Opus (0.85) -> 0.95, demotes disputes to None, keeps single-provider reads calibrated, and does not double-count two Claude-family reads.
gem_rows = [
    {'serve_t': 10.0, 'winner': 0, 'confidence': 0.78, 'provider': 'gemini'},   # agrees with Opus -> 0.95!
    {'serve_t': 25.0, 'winner': 1, 'confidence': 0.78, 'provider': 'gemini'},   # disagrees with Opus -> None/disputed!
    {'serve_t': 40.0, 'winner': 0, 'confidence': 0.78, 'provider': 'gemini'},   # Gemini-only -> stays 0.78
]
opus_rows = [
    {'serve_t': 10.2, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic'},
    {'serve_t': 25.1, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic'},
    {'serve_t': 60.0, 'winner': 1, 'confidence': 0.85, 'provider': 'anthropic'}, # Opus-only -> stays 0.85
]
comb = escalate.combine_independent_reads(gem_rows, opus_rows)
ok(comb['agreed'] == 1 and comb['disputed'] == 1 and comb['single'] == 2, comb)
by_t = {round(r['serve_t']): r for r in comb['rows']}
ok(by_t[10]['winner'] == 0 and by_t[10]['confidence'] == 0.95 and by_t[10].get('independent_agreement') is True, by_t[10])
ok(by_t[25]['winner'] is None and by_t[25]['confidence'] is None and by_t[25].get('disputed') is True, by_t[25])
ok(by_t[40]['winner'] == 0 and by_t[40]['confidence'] == 0.78, by_t[40])
ok(by_t[60]['winner'] == 1 and by_t[60]['confidence'] == 0.85, by_t[60])

same_fam = escalate.combine_independent_reads(
    [{'serve_t': 10.0, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic'}],
    [{'serve_t': 10.1, 'winner': 0, 'confidence': 0.85, 'provider': 'claude'}],
)
ok(same_fam['agreed'] == 0 and same_fam['single'] == 1 and same_fam['rows'][0]['confidence'] == 0.85, same_fam)

merged_comb = escalate.merge_escalations(
    [
        {'serve_t': 10.0, 'winner': 1, 'confidence': 0.90, 'source': 'pass1_votes'},
        {'serve_t': 25.0, 'winner': 0, 'confidence': 0.80, 'source': 'pass1_votes'},
    ],
    comb['rows'],
)
ok(merged_comb['applied'] == 1 and merged_comb['demoted'] == 1, merged_comb)
ok(merged_comb['points'][0]['winner'] == 0 and merged_comb['points'][0]['confidence'] == 0.95, merged_comb['points'][0])
ok(merged_comb['points'][1]['winner'] is None and merged_comb['points'][1].get('disputed') is True, merged_comb['points'][1])

# 13. Calibrated causal & unseen-contact caps: n=4 (both) -> 0.78, unseen-only (n=27) -> 0.90, touch-mismatch-only (n=9/22) -> 0.92, clean -> 0.95.
ab1_like = escalate.combine_independent_reads(
    [
        {'serve_t': 10.0, 'winner': 1, 'confidence': 0.78, 'provider': 'gemini', 'first_touch': 'net', 'why': 'ball hit net'},
        {'serve_t': 20.0, 'winner': 0, 'confidence': 0.78, 'provider': 'gemini', 'first_touch': 'floor_in', 'why': 'bounced twice in far court'},
        {'serve_t': 25.0, 'winner': 1, 'confidence': 0.78, 'provider': 'gemini', 'first_touch': 'wall_direct', 'why': 'hit back glass directly'},
        {'serve_t': 30.0, 'winner': 0, 'confidence': 0.78, 'provider': 'gemini', 'first_touch': 'floor_in', 'why': 'clear second bounce on far floor'},
    ],
    [
        {'serve_t': 10.1, 'winner': 1, 'confidence': 0.85, 'provider': 'anthropic', 'first_touch': 'floor_in', 'why': 'the glass contact and the second bounce were not clearly seen'},
        {'serve_t': 20.1, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic', 'first_touch': 'floor_in', 'why': 'second bounce was not visible, inferred from body language'},
        {'serve_t': 25.1, 'winner': 1, 'confidence': 0.85, 'provider': 'anthropic', 'first_touch': 'floor_in', 'why': 'ball bounced twice cleanly in near corner'},
        {'serve_t': 30.1, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic', 'first_touch': 'floor_in', 'why': 'ball clearly bounced twice in far corner'},
    ],
)
ok(ab1_like['agreed'] == 1 and ab1_like['capped'] == 3, ab1_like)
ab1_t = {round(r['serve_t']): r for r in ab1_like['rows']}
ok(ab1_t[10]['confidence'] == 0.78 and ab1_t[10]['independent_agreement'] is False and ab1_t[10]['agreement_capped_reason'] == 'touch_mismatch+unseen_contact', ab1_t[10])
ok(ab1_t[20]['confidence'] == 0.90 and ab1_t[20]['independent_agreement'] is False and ab1_t[20]['agreement_capped_reason'] == 'unseen_contact', ab1_t[20])
ok(ab1_t[25]['confidence'] == 0.92 and ab1_t[25]['independent_agreement'] is False and ab1_t[25]['agreement_capped_reason'] == 'touch_mismatch', ab1_t[25])
ok(ab1_t[30]['confidence'] == 0.95 and ab1_t[30]['independent_agreement'] is True, ab1_t[30])
ok(escalate.admits_unseen_contact('second bounce not clearly seen') is True, 'should flag unseen')
ok(escalate.admits_unseen_contact('ball clearly seen hitting the net') is False, 'should not flag clearly seen')

# 14. plan_hybrid_verify_wave picks unread Gemini-high points in weak games first (skipping already-Opus points & sure games).
hv_engine = {
    'ok': True,
    'points': [
        # Game 1 (weak, team 0): t=10 already Opus-read, t=20 Gemini high (pick #1), t=30 Gemini unsure
        {'serve_t': 10.0, 'dead_t': 14.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 1.27},
        {'serve_t': 20.0, 'dead_t': 24.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 1.27},
        {'serve_t': 30.0, 'dead_t': 34.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': None, 'confidence': None, 'game_margin': 1.27},
        # Game 2 (weak, team 1): t=40 Gemini medium, t=50 Gemini high decider (pick #2)
        {'serve_t': 40.0, 'dead_t': 44.0, 'set': 1, 'before': {'games': [1, 0]}, 'won': 1, 'read': 1, 'confidence': 0.72, 'game_margin': 1.27},
        {'serve_t': 50.0, 'dead_t': 54.0, 'set': 1, 'before': {'games': [1, 0]}, 'won': 1, 'read': 1, 'confidence': 0.78, 'game_margin': 1.27},
        # Game 3 (sure, team 1): must be skipped entirely
        {'serve_t': 60.0, 'dead_t': 64.0, 'set': 1, 'before': {'games': [1, 1]}, 'won': 1, 'read': 1, 'confidence': 0.95, 'game_margin': 3.50},
    ],
    'checks': [],
}
hv_gem = [
    {'serve_t': 10.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear bounce'},
    {'serve_t': 20.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear net'},
    {'serve_t': 30.0, 'winner': None, 'confidence': None, 'sure': 'low', 'provider': 'gemini', 'why': 'too far'},
    {'serve_t': 40.0, 'winner': 1, 'confidence': 0.72, 'sure': 'medium', 'provider': 'gemini', 'why': 'bounce in'},
    {'serve_t': 50.0, 'winner': 1, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'ball bounced twice'},
]
hv_opus = [{'serve_t': 10.1, 'winner': 0, 'confidence': 0.85, 'provider': 'anthropic'}]
hv_plan = escalate.plan_hybrid_verify_wave(hv_engine, hv_gem, opus_rows=hv_opus, budget_usd=1.50, cost_per_point=0.36, max_per_game=2)
ok(hv_plan['wave'] == 'hybrid_verify' and hv_plan['max_calls'] == 4, hv_plan)
ok([c['serve_t'] for c in hv_plan['selected']] == [20.0, 50.0, 30.0, 40.0], f'expected round-robin high->rest skipping t=10 and sure game 3: {hv_plan["selected"]}')
ok(all(c['serve_t'] != 10.0 and c['serve_t'] != 60.0 for c in hv_plan['selected']), hv_plan['selected'])

# 15. On 5+ point weak games, plan_hybrid_verify_wave picks the un-bypassable game-winning decider (last point) FIRST
#     even when an earlier point has higher Gemini confidence, and picks winner-supporting points ahead of loser points.
g5_engine = {
    'ok': True,
    'points': [
        {'serve_t': 10.0, 'dead_t': 15.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 1, 'confidence': 0.78, 'game_margin': 1.1},
        {'serve_t': 20.0, 'dead_t': 25.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 1.1},
        {'serve_t': 30.0, 'dead_t': 35.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.72, 'game_margin': 1.1},
        {'serve_t': 40.0, 'dead_t': 45.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.72, 'game_margin': 1.1},
        {'serve_t': 50.0, 'dead_t': 55.0, 'set': 1, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.72, 'game_margin': 1.1},
    ],
    'checks': [],
}
g5_gem = [
    {'serve_t': 10.0, 'winner': 1, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear net'},      # loser's point (high!)
    {'serve_t': 20.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear bounce'},   # winner's point (high)
    {'serve_t': 30.0, 'winner': 0, 'confidence': 0.72, 'sure': 'medium', 'provider': 'gemini', 'why': 'bounce'},
    {'serve_t': 40.0, 'winner': 0, 'confidence': 0.72, 'sure': 'medium', 'provider': 'gemini', 'why': 'bounce'},
    {'serve_t': 50.0, 'winner': 0, 'confidence': 0.72, 'sure': 'medium', 'provider': 'gemini', 'why': 'clear glass'},  # LAST POINT (decider!)
]
g5_plan = escalate.plan_hybrid_verify_wave(g5_engine, g5_gem, budget_usd=1.00, cost_per_point=0.35, max_per_game=2)
ok([c['serve_t'] for c in g5_plan['selected']] == [50.0, 20.0], f'expected decider 50.0 then winner-supporting high 20.0, got {g5_plan["selected"]}')

# 16. Soft same_end_after_odd on Set 2 Game 1 (skipped changeover after set-break swap) must NOT waste paid Opus
#     calls once Set 2 Game 1 is already sure (margin >= GAME_SURE).
s2_engine = {
    'ok': True,
    'points': [
        {'serve_t': 3000.0, 'dead_t': 3008.0, 'set': 2, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.85, 'game_margin': 3.5},
        {'serve_t': 3020.0, 'dead_t': 3028.0, 'set': 2, 'before': {'games': [0, 0]}, 'won': 0, 'read': 0, 'confidence': 0.85, 'game_margin': 3.5},
    ],
    'locks': [
        {'set': 2, 'end_swap_misfits': [{'after_game': 1, 'kind': 'same_end_after_odd'}], 'serve_rot_misfits': []},
    ],
}
s2_plan = escalate.plan_hybrid_verify_wave(s2_engine, [], budget_usd=2.00, cost_per_point=0.35, max_per_game=2)
ok(len(s2_plan['selected']) == 0 and len(s2_plan['weak_games']) == 0, f'already-sure Set 2 G1 with soft end_swap must be skipped: {s2_plan}')

# 17. Never waste paid Opus verification on a non-decider point Gemini ALREADY gave to the game loser (Step AH15b:
#     confirming t=3451.2 as A in a B-won game cut margin 1.88 -> 0.94); pick unsure points instead, while still
#     allowing verification of a contradictory decider (last point).
g3_engine = {
    'ok': True,
    'points': [
        {'serve_t': 3410.0, 'dead_t': 3416.0, 'set': 2, 'before': {'games': [1, 1]}, 'won': 1, 'read': None, 'confidence': None, 'game_margin': 1.88},
        {'serve_t': 3451.2, 'dead_t': 3458.0, 'set': 2, 'before': {'games': [1, 1]}, 'won': 1, 'read': 0, 'confidence': 0.78, 'game_margin': 1.88},
        {'serve_t': 3480.4, 'dead_t': 3488.0, 'set': 2, 'before': {'games': [1, 1]}, 'won': 1, 'read': 1, 'confidence': 0.85, 'game_margin': 1.88},
    ],
    'locks': [],
}
g3_gem = [
    {'serve_t': 3410.0, 'winner': None, 'confidence': None, 'sure': 'low', 'provider': 'gemini', 'why': 'far'},
    {'serve_t': 3451.2, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear net'},   # LOSER point!
]
g3_opus = [{'serve_t': 3480.4, 'winner': 1, 'confidence': 0.85, 'provider': 'anthropic'}]   # decider already read
g3_plan = escalate.plan_hybrid_verify_wave(g3_engine, g3_gem, opus_rows=g3_opus, budget_usd=1.00, cost_per_point=0.35, max_per_game=2)
ok([c['serve_t'] for c in g3_plan['selected']] == [3410.0], f'loser high point 3451.2 must be skipped in favor of unsure 3410.0: {g3_plan["selected"]}')

# 18. Verified no_play dropping (Step AH15b-c): 1 Opus no_play OR 2 distinct providers both no_play drop a false
#     pass-1 point in merge_escalations; 1 Gemini no_play alone NEVER drops a point!
base_np = [
    {'serve_t': 1587.7, 'dead_t': 1595.0, 'winner': None},   # Opus confirms no_play -> MUST DROP
    {'serve_t': 3840.4, 'dead_t': 3848.0, 'winner': None},   # Gemini + Opus both no_play -> MUST DROP
    {'serve_t': 4100.0, 'dead_t': 4108.0, 'winner': None},   # ONLY Gemini says no_play -> MUST STAY!
    {'serve_t': 5000.0, 'dead_t': 5010.0, 'winner': None},   # normal decided point
]
gem_np = [
    {'serve_t': 3840.4, 'winner': None, 'no_play': True, 'provider': 'gemini'},
    {'serve_t': 4100.0, 'winner': None, 'no_play': True, 'provider': 'gemini'},
    {'serve_t': 5000.0, 'winner': 1, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini'},
]
opus_np = [
    {'serve_t': 1587.7, 'winner': None, 'no_play': True, 'provider': 'anthropic'},
    {'serve_t': 3840.4, 'winner': None, 'touch': 'no_play', 'provider': 'anthropic'},
]
fused_np = escalate.combine_independent_reads(gem_np, opus_np)
ok(fused_np['no_play_verified'] == 2, fused_np)
merged_np = escalate.merge_escalations(base_np, fused_np['rows'])
ok(merged_np['dropped_no_play'] == 2 and len(merged_np['points']) == 2, merged_np)
ok([p['serve_t'] for p in merged_np['points']] == [4100.0, 5000.0], merged_np['points'])

# 19. Step AH15b-c simulation proof: on 5+ point weak games, ALL `unsure` points (unsure decider, then unsure
#     non-deciders) rank strictly ahead of re-confirming an already-decided Gemini `high`/`medium` point.
g6_engine = {
    'ok': True,
    'points': [
        {'serve_t': 10.0, 'dead_t': 15.0, 'set': 2, 'before': {'games': [2, 2]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 2.21},
        {'serve_t': 20.0, 'dead_t': 25.0, 'set': 2, 'before': {'games': [2, 2]}, 'won': 0, 'read': None, 'confidence': None, 'game_margin': 2.21},
        {'serve_t': 30.0, 'dead_t': 35.0, 'set': 2, 'before': {'games': [2, 2]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 2.21},
        {'serve_t': 40.0, 'dead_t': 45.0, 'set': 2, 'before': {'games': [2, 2]}, 'won': 0, 'read': None, 'confidence': None, 'game_margin': 2.21},
        {'serve_t': 50.0, 'dead_t': 55.0, 'set': 2, 'before': {'games': [2, 2]}, 'won': 0, 'read': 0, 'confidence': 0.78, 'game_margin': 2.21},
    ],
    'locks': [],
}
g6_gem = [
    {'serve_t': 10.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear bounce'},
    {'serve_t': 20.0, 'winner': None, 'confidence': None, 'sure': 'low', 'provider': 'gemini', 'why': 'far'},
    {'serve_t': 30.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear net'},
    {'serve_t': 40.0, 'winner': None, 'confidence': None, 'sure': 'low', 'provider': 'gemini', 'why': 'far'},
    {'serve_t': 50.0, 'winner': 0, 'confidence': 0.78, 'sure': 'high', 'provider': 'gemini', 'why': 'clear glass'},
]
g6_plan = escalate.plan_hybrid_verify_wave(g6_engine, g6_gem, budget_usd=1.00, cost_per_point=0.35, max_per_game=2)
ok([c['serve_t'] for c in g6_plan['selected']] == [40.0, 20.0], f'expected unsure points [40.0, 20.0] ahead of decided Gemini-high decider 50.0: {g6_plan["selected"]}')

print(f'ok {checks} checks')


