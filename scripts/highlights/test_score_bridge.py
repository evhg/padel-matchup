"""Unit tests for scripts/highlights/score_bridge.py. usage: python3 -I scripts/highlights/test_score_bridge.py"""
import itertools
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_bridge as sb

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


def _brute_ways(n, fixed, winner):
    out = []
    for ws in itertools.product((0, 1), repeat=n):
        if any(f is not None and f != w for f, w in zip(fixed, ws)):
            continue
        for mode in ('adv', 'golden', 'star'):
            a = b = 0
            ok = None
            for i, w in enumerate(ws):
                a += w == 0
                b += w == 1
                if sb._game_over(a, b, mode):
                    ok = (i == n - 1 and (0 if a > b else 1) == winner)
                    break
            if ok:
                out.append(ws)
                break
    return out


# 1. Exact mathematical equivalence of O(n^3) DP _reachable_counts vs brute-force ways() across n=4..10.
for n in (4, 5, 6, 7, 8, 10):
    for winner in (0, 1):
        for fixed in ([None] * n, [winner] + [None] * (n - 1), [None, 1 - winner] + [None] * (n - 2)):
            ws = _brute_ways(n, fixed, winner)
            bef_dp, aft_dp = sb._reachable_counts(n, fixed, winner)
            if not ws:
                check(bef_dp is None and aft_dp is None, f'mismatch on empty ways n={n}')
            else:
                for i in range(n):
                    bef_bf = {(sum(w == 0 for w in x[:i]), sum(w == 1 for w in x[:i])) for x in ws}
                    aft_bf = {(sum(w == 0 for w in x[:i + 1]), sum(w == 1 for w in x[:i + 1])) for x in ws}
                    check(bef_dp[i] == bef_bf, f'bef mismatch n={n} i={i}: {bef_dp[i]} vs {bef_bf}')
                    check(aft_dp[i] == aft_bf, f'aft mismatch n={n} i={i}: {aft_dp[i]} vs {aft_bf}')

# 2. Marathon 26-point deuce game runs instantaneously without 2^26 explosion.
bef_long, aft_long = sb._reachable_counts(26, [None] * 26, 0)
check(bef_long is not None and bef_long[0] == {(0, 0)} and (14, 12) in aft_long[-1], '26-point deuce DP failed')


def _make_game(t0, set_no, games_before, serving, winners, margin=4.5, rule='adv', conf=0.85):
    rows = []
    a = b = 0
    for i, w in enumerate(winners):
        rows.append({
            'serve_t': round(t0 + i * 22.0, 2),
            'dead_t': round(t0 + i * 22.0 + 12.0, 2),
            'set': set_no,
            'server': f'P{serving}',
            'won': w,
            'read': w,
            'confidence': conf,
            'rule': rule,
            'side': 'R' if i % 2 == 0 else 'L',
            'side_fits': True,
            'game_margin': margin,
            'before': {'serving': serving, 'sets': [0, 0], 'games': list(games_before), 'p': [a, b]},
        })
        if w == 0:
            a += 1
        else:
            b += 1
    return rows


# Build a clean 6-0 set (6 love games -> all 24 points have proven 0/15/30/40 running scores).
pts_6_0 = []
for g in range(6):
    pts_6_0.extend(_make_game(100.0 + g * 120.0, 1, [g, 0], g % 2, [0, 0, 0, 0], margin=5.0))
eng_ok = {'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_6_0}

# 3. Full proven games + running point scores tier ('points').
built = sb.build_scorebox_file(eng_ok, '6-0', found_points=26)
check(built['level'] == 'points', built['level'])
check(built['points_shown'] == 24, built['points_shown'])
check(built['score_doc']['verdict'] == 'agrees with the final score', built['score_doc']['verdict'])
# First point: 0-0 -> 15-0; fourth point: 40-0 -> next game 1-0, 0-0; last point of set: 5-0 40-0 -> set 1-0, 0-0.
r0 = built['score_doc']['points'][0]
r3 = built['score_doc']['points'][3]
r_last = built['score_doc']['points'][-1]
check(r0['before']['points'] == ['0', '0'] and r0['after']['points'] == ['15', '0'], r0)
check(r3['before']['points'] == ['40', '0'] and r3['after']['games'] == [1, 0] and r3['after']['points'] == ['0', '0'], r3)
check(r_last['before']['games'] == [5, 0] and r_last['after']['sets'] == [1, 0] and r_last['after']['games'] == [0, 0], r_last)

# 4. Weak game margin (< log(19) = 2.94) downgrades cleanly to sets-only ('sets') with zero games/points shown.
pts_weak = [dict(r) for r in pts_6_0]
for r in pts_weak[:4]:
    r['game_margin'] = 1.2
eng_weak = {'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_weak}
built_sets = sb.build_scorebox_file(eng_weak, '6-0', found_points=26)
check(built_sets['level'] == 'sets' and built_sets['points_shown'] == 0, built_sets['level'])
check('games' not in built_sets['score_doc']['points'][0]['before'], 'sets-only must omit games')
check('points' not in built_sets['score_doc']['points'][0]['before'], 'sets-only must omit points')
check(built_sets['score_doc']['points'][0]['won'] is None, 'sets-only must omit per-point winner')

# 5. Disagreed engine or missing typed score returns level 'none' and score_doc None.
eng_bad = dict(eng_ok, ok=False)
built_bad = sb.build_scorebox_file(eng_bad, '6-0', found_points=26)
check(built_bad['level'] == 'none' and built_bad['score_doc'] is None, built_bad['level'])
built_noscore = sb.build_scorebox_file(eng_ok, '', found_points=26)
check(built_noscore['level'] == 'none' and built_noscore['tier']['why'] == 'no_score', built_noscore['tier'])

# 6. Tie-break formatting uses numeric points ('0','1',...) rather than '15'/'30'.
tb_pts = _make_game(800.0, 1, [6, 6], 0, [0, 1, 0, 0, 1, 0, 0, 0, 0], margin=4.5, rule='tb')
tb_rows = sb.build_score_rows({'pairs': ['A', 'B'], 'final': '7-6', 'ok': True, 'points': tb_pts})
check(tb_rows['points'][0]['before']['points'] == ['0', '0'] and tb_rows['points'][1]['before']['points'] == ['1', '0'], tb_rows['points'][:2])
check(tb_rows['points'][2]['before']['points'] == ['1', '1'], tb_rows['points'][2])

# 7. snap_serves_from_engine maps film serves back into proxy/clip seconds and skips serve_reader.py.
stretches = [[0.0, 30.0], [30.0, 62.0]]
film = [[95.0, 125.0], [215.0, 247.0]]
clip_pts = [
    {'id': 'c0', 'start_t': 2.0, 'serve_t': 6.5, 'last_t': 18.0, 'dead_t': 18.8},   # film est 101.5 -> snaps to engine 100.0 -> clip 5.0
    {'id': 'c1', 'start_t': 32.0, 'serve_t': 37.0, 'last_t': 50.0, 'dead_t': 50.8}, # film est 222.0 -> snaps to engine 220.0 -> clip 35.0
    {'id': 'c2', 'start_t': 65.0, 'serve_t': 70.0, 'last_t': 80.0, 'dead_t': 80.8}, # out of bounds -> stays remaining
]
snapped, remaining = sb.snap_serves_from_engine(clip_pts, eng_ok, stretches, film)
check(snapped == ['c0', 'c1'] and remaining == ['c2'], (snapped, remaining))
check(clip_pts[0]['serve_t'] == 5.0 and clip_pts[0]['start_t'] == 3.5 and clip_pts[0]['serve_source'] == 'score_engine', clip_pts[0])
check(clip_pts[1]['serve_t'] == 35.0 and clip_pts[1]['start_t'] == 33.5, clip_pts[1])

# 8. prepare_fastreel_score end-to-end: aligns clip-time points.json with film-time score-engine.json + 6-tile card.
with tempfile.TemporaryDirectory() as td:
    match_dir = os.path.join(td, 'match')
    os.makedirs(match_dir)
    json.dump({'clips': film}, open(os.path.join(td, 'film.json'), 'w'))
    json.dump({'stretches': stretches}, open(os.path.join(match_dir, 'stretches.json'), 'w'))
    json.dump({'rallies': 26}, open(os.path.join(match_dir, 'film-plan.json'), 'w'))
    json.dump(eng_ok, open(os.path.join(match_dir, 'score-engine.json'), 'w'))
    json.dump({'reel_card': [{'value': '6', 'label': 'Games in a row', 'who': 'Aces', 'team': 0}]},
              open(os.path.join(match_dir, 'option2c-final.json'), 'w'))

    pts_doc = {
        'points': [
            {'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'dead_t': 17.0, 'won': 1},  # wrong won should be overwritten by forced 0
            {'id': 'c1', 'start_t': 33.5, 'serve_t': 35.0, 'dead_t': 47.0},
        ],
    }
    req = {'matches': [{'score': '6-0', 'title_a': 'Aces', 'title_b': 'Lobs'}]}
    prep = sb.prepare_fastreel_score(match_dir, req, pts_doc, include_numbers=True)
    check(prep['score']['shown'] is True and prep['score']['tier'] == 'points', prep['score'])
    check(prep['score']['points_shown'] == 24, prep['score'])
    check(pts_doc.get('score_box') is True and pts_doc.get('score_names') == ['Aces', 'Lobs'], pts_doc)
    check(pts_doc['points'][0]['won'] == 0 and pts_doc['points'][1]['won'] == 0, pts_doc['points'])
    check('card' in pts_doc and pts_doc['card']['rows'][0][0] == '6', pts_doc.get('card'))
    check(prep['score_doc']['pairs'] == ['Aces', 'Lobs'], prep['score_doc']['pairs'])

    # Without score-engine.json, falls back cleanly to legacy honest.verdict -> no_winners and strips claims.
    os.remove(os.path.join(match_dir, 'score-engine.json'))
    pts_legacy = {'score_box': True, 'card': {'title': 'x', 'rows': []}, 'points': [{'id': 'c0', 'serve_t': 5.0, 'won': 0}]}
    prep_leg = sb.prepare_fastreel_score(match_dir, req, pts_legacy)
    check(prep_leg['score']['shown'] is False and prep_leg['score']['why'] == 'no_winners', prep_leg['score'])
    check(prep_leg['score_doc'] is None and 'score_box' not in pts_legacy and 'won' not in pts_legacy['points'][0], pts_legacy)

print('ok', CHECKS, 'checks')
