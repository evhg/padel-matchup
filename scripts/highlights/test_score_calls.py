"""Tests of score_calls.py + unfinished sets & spoken call locks in score_engine.py. usage: python3 test_score_calls.py"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_calls as sc

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


# 1. Point-call parsing (tennis point words, deuce, all; ignores bare 0-0).
check(sc.parse_point_call('fifteen love') == (1, 0), sc.parse_point_call('fifteen love'))
check(sc.parse_point_call('Thirty-fifteen!') == (2, 1), sc.parse_point_call('Thirty-fifteen!'))
check(sc.parse_point_call('thirty all') == (2, 2), sc.parse_point_call('thirty all'))
check(sc.parse_point_call('forty thirty') == (3, 2), sc.parse_point_call('forty thirty'))
check(sc.parse_point_call('ok deuce now') == (3, 3), sc.parse_point_call('ok deuce now'))
check(sc.parse_point_call('love all') is None, 'bare 0-0 must not match point call')

# 2. Game-call parsing (ignores 15/30/40 point phrases, accepts 1..12 game totals).
check(sc.parse_game_call('four three') == (4, 3), sc.parse_game_call('four three'))
check(sc.parse_game_call('three all') == (3, 3), sc.parse_game_call('three all'))
check(sc.parse_game_call('fifteen love') is None, 'point call must not parse as game call')
check(sc.parse_game_call('five two, fifteen love') == (5, 2), sc.parse_game_call('five two, fifteen love'))

# 3. Dual-pass agreement gate: single-pass hallucination is rejected; agreed pair is accepted.
raw = [
    {'t': 100.0, 'plain': [(95.0, 'thirty fifteen', 0.85, 0.1)], 'hint': [(95.0, 'thirty fifteen', 0.90, 0.1)]},
    {'t': 120.0, 'plain': [(115.0, 'nice shot', 0.85, 0.1)], 'hint': [(115.0, 'forty love', 0.70, 0.2)]},
    {'t': 200.0, 'plain': [(192.0, 'three love', 0.82, 0.1)], 'hint': [(192.0, 'three zero', 0.88, 0.1)]},
]
ex = sc.extract_verified_calls(raw)
check(len(ex['point_calls']) == 1 and ex['point_calls'][0]['score'] == [2, 1], ex)
check(len(ex['game_calls']) == 1 and ex['game_calls'][0]['score'] == [3, 0], ex)

# 4. Checksum filter for game calls: a + b must equal game index gi!
dummy_games = [[{'serve_t': 100.0 + gi * 100.0, 'st': gi % 2}] for gi in range(6)]
gc_map = sc.match_game_calls_for_set(dummy_games, [
    {'t': 392.0, 'score': [3, 0]},   # before gi=3 (st=1, serve_t=400.0), sum=3 == gi -> accepted as (0, 3)!
    {'t': 492.0, 'score': [2, 1]},   # before gi=4, sum=3 != 4 -> REJECTED by checksum!
])
check(gc_map == {3: (0, 3)}, gc_map)

# 5. End-to-end score_engine.py: unfinished set '4-5' allows Pair 0 to win final game (3-5 -> 4-5)
#    AND verified spoken game call '3-0' before Game 4 lifts game_margin past GAME_SURE (2.94) at $0 API!
hl_dir = os.path.dirname(os.path.abspath(__file__))
with tempfile.TemporaryDirectory() as td:
    match_p = os.path.join(td, 'match.json')
    json.dump({
        'pair_a': 'Ana & Bo', 'pair_b': 'Cy & Di',
        'names': {'0': 'Ana', '1': 'Bo', '2': 'Cy', '3': 'Di'},
        'team': {'0': 0, '1': 0, '2': 1, '3': 1},
    }, open(match_p, 'w'))

    # Build a 9-game unfinished set '4-5' where Game 9 is clearly won by Pair 0 (4-0)!
    # Games 0..2: Pair 1 wins (0-3), Games 3..4: Pair 1 wins (0-5), Games 5..8: Pair 0 wins (4-5).
    # Wait: test with a spoken call '3-0' (server=Pair 1 at gi=3 -> Pair 0 has 0, Pair 1 has 3) at gi=3!
    pts = []
    cyc = ['Ana', 'Cy', 'Bo', 'Di']
    t = 100.0
    # Make games 0..2 neutral (winner=None, $0 unread), games 3..7 neutral, game 8 clearly Pair 0 (4K read conf 0.90)
    for gi in range(9):
        srv = cyc[gi % 4]
        for k in range(4):
            row = {
                'serve_t': t, 'dead_t': t + 6.0, 'set': 1, 'server': srv, 'side': 'RL'[k % 2],
                'near_pair': ((gi + 1) // 2) % 2,
            }
            if gi == 8:
                row['winner'] = 'Ana & Bo'
                row['confidence'] = 0.90
                row['source'] = '4k_read'
            else:
                row['winner'] = None
                row['source'] = 'pass1_votes'
            pts.append(row)
            t += 15.0
        t += 30.0

    rp = os.path.join(td, 'reader-points.json')
    json.dump({'points': pts}, open(rp, 'w'))

    # Spoken call right before game index 3 (t = pts[12]['serve_t']): Pair 1 serves (Cy), calls "three love" -> (0, 3)!
    g3_t = pts[12]['serve_t']
    calls_p = os.path.join(td, 'calls.json')
    json.dump([
        {'t': g3_t - 4.0, 'plain': [(g3_t - 5.0, 'three love', 0.9, 0.05)], 'hint': [(g3_t - 5.0, 'three zero', 0.92, 0.05)]},
    ], open(calls_p, 'w'))

    out_p = os.path.join(td, 'score-engine.json')
    env = dict(os.environ, HL_MATCH=match_p, CALLS=calls_p)
    r = subprocess.run([sys.executable, os.path.join(hl_dir, 'score_engine.py'), out_p, '4-5', rp], env=env, capture_output=True, text=True)
    check(r.returncode == 0, r.stdout + r.stderr)
    eng = json.load(open(out_p))
    check(eng['ok'] is True, eng)
    check(eng['locks'][0]['set_finished'] is False, eng['locks'])
    check(eng['locks'][0]['game_calls'] == {'3': [0, 3]}, eng['locks'])
    # Final game (game 9, index 8) MUST be won by Pair 0 (proving unfinished 4-5 did NOT force Pair 1!)
    g8_pts = [p for p in eng['points'] if p['before']['games'] == [3, 5]]
    check(len(g8_pts) == 4 and all(p['won'] == 0 for p in g8_pts), f'unfinished 4-5 must allow Pair 0 to win game 9: {g8_pts}')
    # Spoken '3-0' call at gi=3 must lock games 0..2 to Pair 1 with margin >= 3.0 (>= GAME_SURE 2.94) at $0 API!
    g0_pts = [p for p in eng['points'] if p['before']['games'] == [0, 0]]
    check(g0_pts and g0_pts[0]['won'] == 1 and (g0_pts[0]['game_margin'] or 0) >= 3.0, f'spoken call must lift game_margin >= 3.0: {g0_pts[0]}')

# 6. AH44a measured spoken-call fixes:
#    - Whisper noise loops ('Five. Five. Five.' x10, 'Four three. Four three. Four three.') are stripped!
#    - Plain-pass homophone ('for me. Or two.') + hint ('Four two.') agrees on [4, 2] cleanly!
#    - call_window_for_point reaches back to prev_dead_t (capturing calls spoken 16-19 s before next serve).
check(sc.parse_game_call('Five. Five. Five. Five. Five. Five.') is None, 'Whisper repeat loop must be stripped')
check(sc.parse_game_call('Four three. Four three. Four three. Four three.') is None, 'pair repeat loop >= 3x must be stripped')
ah44_raw = [
    {
        't': 4336.58,
        'plain': [(4317.0, "Okay, now you're gonna take for me. Or two.", 0.65, 0.2)],
        'hint': [(4317.1, 'Five. Five. Five. Five. Four two.', 0.62, 0.2)],
    },
    {
        't': 4350.0,
        'plain': [(4335.0, 'Four three. Four three. Four three. Four three.', 0.55, 0.2)],
        'hint': [(4335.0, 'Four three. Four three. Four three. Four three.', 0.55, 0.2)],
    },
]
ah44_ex = sc.extract_verified_calls(ah44_raw)
check(len(ah44_ex['game_calls']) == 1 and ah44_ex['game_calls'][0]['score'] == [4, 2], ah44_ex)
w_lo, w_hi = sc.call_window_for_point(prev_dead_t=4316.0, serve_t=4336.58)
check(w_lo <= 4317.0 and w_hi >= 4336.9, (w_lo, w_hi))

print('ok', CHECKS, 'checks')

