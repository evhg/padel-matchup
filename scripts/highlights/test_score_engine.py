"""Tests of score_engine.py on made-up matches: a normal set, a tie-break at 6-6, a set that is only a tie-break, and a
tie-break with a wrong reading and an unseen point. No film. usage: python3 test_score_engine.py"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKS = 0
SERVERS = ['a1', 'b1', 'a2', 'b2']                  # the order of service, one per game
PAIR_OF = {'a1': 'A', 'a2': 'A', 'b1': 'B', 'b2': 'B'}


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


def game(t, server, winner, setno, lost=0, near_pair=None):
    """A game won to `lost` (4-lost), the winner's points last; sides R, L, R, ..."""
    loser = 'B' if winner == 'A' else 'A'
    ws = [loser] * lost + [winner] * 4
    pts = []
    for k, w in enumerate(ws):
        row = {'serve_t': t + 20.0 * k, 'server': server, 'winner': w, 'confidence': 0.8, 'side': 'RL'[k % 2], 'set': setno}
        if near_pair is not None: row['near_pair'] = near_pair
        pts.append(row)
    return pts, t + 20.0 * len(ws) + 30


def tiebreak(t, first, ws, setno):
    """A tie-break: the server `first` serves 1 point, then each next server 2; sides R, then L, R, ..."""
    order = SERVERS[SERVERS.index(first):] + SERVERS[:SERVERS.index(first)]
    pts = []
    for k, w in enumerate(ws):
        server = order[0 if k == 0 else ((k + 1) // 2) % 4]
        pts.append({'serve_t': t + 20.0 * k, 'server': server, 'winner': w, 'confidence': 0.8, 'side': 'RL'[k % 2], 'set': setno})
    return pts, t + 20.0 * len(ws) + 30


def run(points, final, sets_field=True):
    with tempfile.TemporaryDirectory() as tmp:
        m = os.path.join(tmp, 'match.json')
        json.dump({'names': {k: k for k in PAIR_OF}, 'team': {k: 0 if v == 'A' else 1 for k, v in PAIR_OF.items()},
                   'team_a': 'A', 'team_b': 'B'}, open(m, 'w'))
        if not sets_field: points = [{k: v for k, v in p.items() if k != 'set'} for p in points]
        f = os.path.join(tmp, 'points.json'); json.dump({'points': points}, open(f, 'w'))
        out = os.path.join(tmp, 'out.json')
        r = subprocess.run([sys.executable, os.path.join(HERE, 'score_engine.py'), out, final, f], env=dict(os.environ, HL_MATCH=m),
                           capture_output=True, text=True)
        return r, (json.load(open(out)) if os.path.exists(out) else None)


# A set at 6-6, then a tie-break 7-5 to pair A: 12 games (A, B, A, B, ...), each to love, then the tie-break.
pts, t = [], 0.0
for g in range(12):
    gp, t = game(t, SERVERS[g % 4], 'A' if g % 2 == 0 else 'B', 1); pts += gp
tb = ['A', 'B', 'A', 'B', 'A', 'B', 'A', 'B', 'A', 'B', 'A', 'A']          # 7-5
tp, t = tiebreak(t, SERVERS[12 % 4], tb, 1); pts += tp
r, out = run(pts, '7-6')
check(r.returncode == 0 and out['ok'], r.stdout + r.stderr)
check('counted as 7-6; 0 winners changed' in r.stdout, r.stdout)
check(sum(1 for p in out['points'] if p.get('rule') == 'tb') == 12, [p.get('rule') for p in out['points']][-14:])

# A tie-break point read wrong, with low confidence: the 11th (really A) read as B. The reading ends 6-6, which is not
# the end of a tie-break, so the count changes that one point back, and adds nothing.
bad = [dict(p) for p in pts]
bad[len(bad) - 2] = dict(bad[len(bad) - 2], winner='B', confidence=0.55)
r, out = run(bad, '7-6')
check(out and out['ok'] and 'counted as 7-6; 1 winners changed against the reader, 0 unseen points added' in r.stdout, r.stdout + r.stderr)

# A tie-break point the reader did not see (the 7th, an A point), every other point sure (0.95) and with no side: the
# reading ends 6-5, and one unseen point (price MISS 2.5) is cheaper than changing a sure point (about 2.9).
gone = [dict(p, confidence=0.95) for p in pts]
del gone[len(gone) - 6]
for p in gone[len(gone) - 11:]: p['side'] = None
r, out = run(gone, '7-6')
check(out and out['ok'] and 'counted as 7-6; 0 winners changed against the reader, 1 unseen points added' in r.stdout, r.stdout + r.stderr)

# Without "set" on the points, a tie-break set cannot be cut out: a clear message, no output.
r, out = run(pts, '7-6', sets_field=False)
check(r.returncode != 0 and 'needs "set"' in (r.stdout + r.stderr) and out is None, r.stdout + r.stderr)

# A set 6-3 to B, then a set that is only a tie-break to 10, won 10-8 by B.
pts2, t = [], 0.0
for g, w in enumerate(['B', 'A', 'B', 'A', 'B', 'B', 'A', 'B', 'B']):
    gp, t = game(t, SERVERS[g % 4], w, 1, lost=1); pts2 += gp
super_tb = ['A', 'B'] * 8 + ['B', 'B']                                     # 8-8, then B twice: 10-8 to B
tp, t = tiebreak(t, SERVERS[9 % 4], super_tb, 2); pts2 += tp
r, out = run(pts2, '3-6 0-1tb')
check(out and out['ok'] and 'set 1: counted as 3-6' in r.stdout and 'set 2: counted as 0-1' in r.stdout, r.stdout + r.stderr)
check(sum(1 for p in out['points'] if p.get('rule') == 'tb' and p['set'] == 2) == 18, len(out['points']))

# A normal set with no "set" field still works the old way.
r, out = run(pts2[:45], '3-6', sets_field=False)
check(out and out['ok'] and 'counted as 3-6; 0 winners changed' in r.stdout, r.stdout + r.stderr)

# More games than the typed score: they count, so it does not fit.
r, out = run(pts2[:45] + game(t, 'b1', 'A', 9)[0], '3-6', sets_field=False)
check(out and not out['ok'] and 'does NOT fit' in r.stdout, r.stdout)

# stats.py and score_rows.py read the count of the 7-6 set: the tie-break is one game (7-6 in games, not 7 + 12 tiny
# games), it holds no break, and the score box shows its points as numbers.
sys.path.insert(0, HERE)
import stats
r, out = run(pts, '7-6')
S = stats.stats_of(out)
check(S['games'] == [[7, 6]] and S['breaks']['by'] == [0, 0], S)
with tempfile.TemporaryDirectory() as tmp:
    e, o = os.path.join(tmp, 'e.json'), os.path.join(tmp, 'o.json'); json.dump(out, open(e, 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'score_rows.py'), e, o], check=True, capture_output=True)
    rows = json.load(open(o))['points']
check(rows[-2]['before']['points'] == ['5', '5'] and rows[-1]['before']['points'] == ['6', '5'], rows[-2:])
check(rows[-1]['after']['sets'] == [1, 0], rows[-1]['after'])
# A game with advantages has no longest length (the owner, 6 December 2026: deuce a dozen times is usual). A set 6-0
# whose third game has 26 points: 3-3, then advantage and deuce ten times, then two points to A. The count over every
# list of winners stopped at 13 points and said "no way to count it".
pts, t = [], 0.0
for g in range(6):
    if g == 2:
        ws = ['A', 'B'] * 3 + ['A', 'B'] * 10 + ['A', 'A']
        gp = [{'serve_t': t + 20.0 * k, 'server': SERVERS[g % 4], 'winner': w, 'confidence': 0.8, 'side': 'RL'[k % 2], 'set': 1} for k, w in enumerate(ws)]
        t += 20.0 * len(ws) + 30
    else: gp, t = game(t, SERVERS[g % 4], 'A', 1)
    pts += gp
r, out = run(pts, '6-0')
check(r.returncode == 0 and out and out['ok'] and 'counted as 6-0; 0 winners changed' in r.stdout, r.stdout + r.stderr)
check(sum(1 for p in out['points'] if p.get('game') == 3) == 28 if out and 'game' in out['points'][0] else True, 'the long game is one game')

# End-swap lock: valid padel end-swaps after odd games (1, 3, 5) -> A, B, B, A, A, B -> zero penalty.
end_ok = ['A', 'B', 'B', 'A', 'A', 'B']
pts_es, t = [], 0.0
for g in range(6):
    gp, t = game(t, SERVERS[g % 4], 'A', 1, near_pair=end_ok[g]); pts_es += gp
r, out = run(pts_es, '6-0')
check(r.returncode == 0 and out and out['ok'], r.stdout + r.stderr)
lk = out['locks'][0]
check(lk['end_swap_cost'] == 0.0 and lk['end_swap_misfits'] == [], lk)
check(lk['serve_rot_cost'] == 0.0 and lk['serve_rot_misfits'] == [] and lk['serve_order'] == SERVERS, lk)

# End-swap lock: impossible same-end transition after game 1 (A -> A) surfaces automatically.
end_bad = ['A', 'A', 'B', 'A', 'A', 'B']
pts_es_bad, t = [], 0.0
for g in range(6):
    gp, t = game(t, SERVERS[g % 4], 'A', 1, near_pair=end_bad[g]); pts_es_bad += gp
r, out = run(pts_es_bad, '6-0')
check(r.returncode == 0 and out and out['ok'], r.stdout + r.stderr)
lk = out['locks'][0]
check(lk['end_swap_cost'] == 6.0 and len(lk['end_swap_misfits']) == 2, lk)
check(lk['end_swap_misfits'][0]['kind'] == 'same_end_after_odd' and lk['end_swap_misfits'][0]['after_game'] == 1, lk)
check(lk['end_swap_misfits'][1]['kind'] == 'swap_after_even' and lk['end_swap_misfits'][1]['after_game'] == 2, lk)
check('2 end-swap' in r.stdout, r.stdout)

# End-swap lock: mixed near_pair inside one regular game (merged game) is penalized.
pts_mix = [dict(p) for p in pts_es]
pts_mix[0]['near_pair'] = 'B'
r, out = run(pts_mix, '6-0')
lk = out['locks'][0]
check(lk['end_swap_cost'] == 3.0 and any(m['kind'] == 'mixed_in_game' for m in lk['end_swap_misfits']), lk)

# End-swap lock: tie-break internal end switches do not trigger false regular-game end-swap misfits.
pts_tb_es, t = [], 0.0
for g in range(12):
    np = 'A' if ((g + 1) // 2) % 2 == 0 else 'B'
    gp, t = game(t, SERVERS[g % 4], 'A' if g % 2 == 0 else 'B', 1, near_pair=np); pts_tb_es += gp
tp, t = tiebreak(t, SERVERS[12 % 4], tb, 1)
for k, p in enumerate(tp): p['near_pair'] = 'A' if k < 6 else 'B'
pts_tb_es += tp
r, out = run(pts_tb_es, '7-6')
lk = out['locks'][0]
check(out and out['ok'] and lk['end_swap_cost'] == 0.0 and lk['serve_rot_cost'] == 0.0, lk)

# Four-player serve rotation: single misread server (game 4 has b1 instead of b2) is tolerated and surfaced.
srv_one_bad = ['a1', 'b1', 'a2', 'b1', 'a1', 'b1']
pts_sr1, t = [], 0.0
for g in range(6):
    gp, t = game(t, srv_one_bad[g], 'A', 1, near_pair=end_ok[g]); pts_sr1 += gp
r, out = run(pts_sr1, '6-0')
check(r.returncode == 0 and out and out['ok'], r.stdout + r.stderr)
lk = out['locks'][0]
check(lk['serve_rot_cost'] == 3.0 and len(lk['serve_rot_misfits']) == 1, lk)
check(lk['serve_rot_misfits'][0] == {'game': 4, 'got': 'b1', 'expected': 'b2'}, lk)
check(lk['serve_order'] == SERVERS, lk)

# Four-player serve rotation: shifted order (missed game after game 2) accumulates multiple misfits.
srv_shift = ['a1', 'b1', 'b2', 'a1', 'b1', 'a2']
pts_sr2, t = [], 0.0
for g in range(6):
    gp, t = game(t, srv_shift[g], 'A', 1); pts_sr2 += gp
r, out = run(pts_sr2, '6-0')
check(r.returncode == 0 and out and out['ok'], r.stdout + r.stderr)
lk = out['locks'][0]
check(len(lk['serve_rot_misfits']) >= 2 and lk['serve_rot_cost'] >= 6.0, lk)

# Canonical 'A'/'B' winner and near_pair labels must resolve even when match.json uses full display pair names.
with tempfile.TemporaryDirectory() as tmp:
    m = os.path.join(tmp, 'match.json')
    json.dump({'names': {k: k for k in PAIR_OF}, 'team': {k: 0 if v == 'A' else 1 for k, v in PAIR_OF.items()},
               'team_a': 'Pair Alpha', 'team_b': 'Pair Beta'}, open(m, 'w'))
    pts_ab, t = [], 0.0
    for g in range(6):
        np = 'A' if g == 1 else ('A' if ((g + 1) // 2) % 2 == 0 else 'B')  # game 2 (g=1) fails to swap -> END_SWAP misfit!
        gp, t = game(t, SERVERS[g % 4], 'A', 1, near_pair=np); pts_ab += gp
    f = os.path.join(tmp, 'points.json'); json.dump({'points': pts_ab}, open(f, 'w'))
    outf = os.path.join(tmp, 'out.json')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'score_engine.py'), outf, '6-0', f], env=dict(os.environ, HL_MATCH=m),
                       capture_output=True, text=True)
    out_ab = json.load(open(outf))
    check(r.returncode == 0 and out_ab['ok'], r.stdout + r.stderr)
    check(all(p['read'] == 0 for p in out_ab['points'] if not p.get('unseen')), 'A/B winners must not drop to None')
    check(len(out_ab['locks'][0]['end_swap_misfits']) >= 1, f'A/B near_pair must activate END_SWAP lock: {out_ab["locks"]}')

# Tie-break serving team must rotate after point 1 and every 2 points thereafter (0, 1, 1, 0, 0, 1, 1), and near_pair passes through.
pts_tb, t = [], 0.0
for g in range(12):
    gw = 'A' if g % 2 == 0 else 'B'
    np_g = 'A' if ((g + 1) // 2) % 2 == 0 else 'B'
    gp, t = game(t, SERVERS[g % 4], gw, 1, near_pair=np_g); pts_tb += gp
for i in range(7):
    pts_tb.append({'serve_t': t, 'dead_t': t + 5.0, 'set': 1, 'server': SERVERS[0 if ((i + 1) // 2) % 2 == 0 else 1],
                   'side': 'RL'[i % 2], 'winner': 'A', 'confidence': 0.9, 'near_pair': 'A' if i < 6 else 'B'})
    t += 15.0
r_tb, out_tb = run(pts_tb, '7-6')
check(r_tb.returncode == 0 and out_tb and out_tb['ok'], r_tb.stdout + r_tb.stderr)
tb_rows = [p for p in out_tb['points'] if p.get('rule') == 'tb']
check([p['before']['serving'] for p in tb_rows] == [0, 1, 1, 0, 0, 1, 1], [p['before']['serving'] for p in tb_rows])
check([p.get('near_pair') for p in tb_rows] == ['A', 'A', 'A', 'A', 'A', 'A', 'B'], [p.get('near_pair') for p in tb_rows])
print('ok', CHECKS, 'checks')
