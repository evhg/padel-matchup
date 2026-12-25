"""Tests of decode.py on hand-made matches: both rules at 40-40, a tie-break, a film that stops early, a missed and a
false point that the decoder repairs, and evidence that contradicts the final score. No film.
usage: ~/kicksmash/venv/bin/python scripts/score/test_decode.py"""
import os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decode as D
import simulate as S
import slow_reference as R

CHECKS = 0
PAUSE = {'in_game': 20.0, 'new_game': 35.0, 'ends': 85.0, 'set': 160.0, 'start': 5.0}


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


def walk(winners, mode, t=0, pa=0, pb=0, near=0):
    """Play the point winners ('A'/'B' or 0/1) through simulate.Match (its own rules code). -> truth rows."""
    m = S.Match(mode, t, pa, pb, near); out = []
    for w in winners:
        w = 'AB'.index(w) if isinstance(w, str) else w
        bf = m.before(); bf['winner'] = w; out.append(bf); m.point(w)
        if m.over: break
    return out, m


def evidence(truth, q=0.97, calls=(), drop=(), false_before=()):
    """Sure, right evidence for each true point; `drop`: indices of points the film misses; `false_before`: indices of
    points with a let (a false point with the same server and side) just before them."""
    obs, t = [], 0.0
    for j, tp in enumerate(truth):
        t += PAUSE[tp['event']]
        srv = [0.01] * 4; srv[tp['server']] = 0.97
        if j in false_before:
            obs.append(dict(start=t - 6.0, end=t - 3.0, server=srv, side=0.97 if tp['side'] == 0 else 0.03,
                            near=0.97 if tp['near'] else 0.03, win=0.5))
        if j not in drop:
            o = dict(start=t, end=t + 8.0, server=srv, side=0.97 if tp['side'] == 0 else 0.03,
                     near=0.97 if tp['near'] else 0.03, win=q if tp['winner'] == 0 else 1 - q)
            if j in calls: o['call'] = tp['call']
            obs.append(o)
        t += 8.0
    return obs


def scores(res):
    return [p['state'] for p in res['points'] if not p['false']]


def winners(res):
    return [p['winner'] for p in res['points'] if not p['false']]


# 1. one game, by hand, in both rules: A A B B A B (40-40) then A, B, A.
seq = 'AABBABABA'
tr_g, _ = walk(seq, 'golden')
check([tp['call'] for tp in tr_g[:7]] == ['0-0', '15-0', '30-0', '30-15', '30-30', '40-30', '40-40'], [tp['call'] for tp in tr_g])
check(tr_g[7]['state'][1:3] == (1, 0) and tr_g[7]['state'][4:] == (0, 0), f'golden point: A won the game at 40-40 {tr_g[7]["state"]}')
tr_a, _ = walk(seq, 'adv')
check([tp['call'] for tp in tr_a[6:9]] == ['40-40', 'AD-40', '40-40'], [tp['call'] for tp in tr_a[6:9]])
check(tr_a[8]['state'][1:3] == (0, 0), 'with advantage the game goes on after 40-40')
check(D.game_canon(5, 4, 'adv') == (4, 3) and D.game_canon(5, 4, 'golden') == (5, 4), 'advantage keeps only the difference')
check(D.game_over(4, 3, 'golden') == 0 and D.game_over(4, 3, 'adv') is None and D.game_over(6, 5, 'star') == 0, 'rules at 40-40')
check(D.set_over(6, 4) == 0 and D.set_over(6, 5) is None and D.set_over(7, 5) == 0 and D.set_over(6, 7) == 1, 'set rules')

# 2. a set and a bit of the next, decoded exactly, in both rules, with and without the final score.
rng = np.random.default_rng(7)
for mode in ('golden', 'adv'):
    ws = []
    m = S.Match(mode)
    while len(m.sets) < 1 or m.ga + m.gb < 3:
        bf = m.before(); w = int(rng.random() < (0.62 if bf['steam'] == 0 else 0.38)) ^ 1
        ws.append(w); m.point(w)
    final = m.sets
    truth, _ = walk(ws, mode)
    obs = evidence(truth)
    for fin in (None, final + [(6, m.gb)]):              # the second set: A wins it from where the film stops
        res = D.decode(obs, fin, mode)
        check(scores(res) == [tp['state'] for tp in truth], f'{mode} {fin}: every score right')
        check(winners(res) == ['AB'[tp['winner']] for tp in truth], f'{mode} {fin}: every winner right')
        check(not any(p['false'] or p['missing_before'] for p in res['points']), f'{mode}: nothing false or missing')
        check(min(p['p_right'] for p in res['points'][:-8]) > 0.9, f'{mode}: sure on clean evidence')
        check(fin is None or not res['anchor_conflict'], f'{mode}: the final score agrees')
    res = D.decode(obs, None, None)
    check(res['variant'] == mode or not any(tp['call'] == '40-40' for tp in truth), f'the rule at 40-40 from the evidence: {res["variant_p"]}')

# 3. a tie-break: 12 games shared, then A wins the tie-break 7-5; the final score 7-6 is given.
ws = []
for g in range(12):
    w = g % 2                       # A wins the even games: 6-6
    ws += [w] * 4
tbw = [0, 1, 1, 0, 0, 1, 1, 0, 1, 0, 0, 0]   # 7-5 for A (the order of the count, 12 points)
truth, m = walk(ws + tbw, 'golden')
check(m.sets == [(7, 6)], f'the tie-break set ends 7-6: {m.sets}')
tb = [tp for tp in truth if tp['state'][3] == 't']
check([tp['steam'] for tp in tb] == [0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0], [tp['steam'] for tp in tb])
check([tp['side'] for tp in tb[:5]] == [0, 1, 0, 1, 0], 'tie-break sides: right, then left and right for each server')
check([tp['event'] for tp in tb].count('ends') == 1, 'ends change after 6 tie-break points')
obs = evidence(truth)
for fin in ([(7, 6)], None):
    res = D.decode(obs, fin, 'golden')
    check(scores(res) == [tp['state'] for tp in truth], f'tie-break decoded, final {fin}')
    check(res['end_state'] == ('over',) or fin is None, f'the match is over after the tie-break: {res["end_state"]}')

# 4. a film that stops early: the final score is 6-2 6-3, the film stops at 4-2 15-0 in the first set.
ws = [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [0] * 4 + [0]
truth, m = walk(ws, 'golden')
check(truth[-1]['state'] == (0, 4, 2, 'g', 0, 0), truth[-1]['state'])
obs = evidence(truth)
res = D.decode(obs, '6-2 6-3', 'golden')
check(scores(res) == [tp['state'] for tp in truth], 'the film that stops early decodes')
check(res['end_state'] == (0, 4, 2, 'g', 1, 0), f'it ends where the film stops: {res["end_state"]}')
check(res['gate']['pass'] and not res['anchor_conflict'], f'and passes the gate: {res["expected_right"]}')
# a film that stops at a state from which the final score cannot be reached: B leads 3-0, the app says 6-0 for A
ws = [1] * 12
truth, _ = walk(ws, 'golden'); obs = evidence(truth, q=0.99)
res = D.decode(obs, '6-0 6-0', 'golden')
check(res['anchor_conflict'] and not res['gate']['pass'], f'3-0 for B cannot become 6-0 for A: {res["anchor_agrees"]}')

# 5. a missed point and a false point, repaired. The film misses the 3rd point of game 2 and takes a let for a point
#    before the 2nd point of game 4. The serve sides show both.
ws = [0, 0, 0, 0,   1, 0, 1, 1, 1,   0, 1, 0, 0, 0,   1, 1, 0, 1, 1,   0, 0, 0, 0,  1, 1, 1, 1]
truth, _ = walk(ws, 'golden')
drop, let = {6}, {15}
obs = evidence(truth, q=0.9, drop=drop, false_before=let)
res = D.decode(obs, None, 'golden')
real = [p for p in res['points'] if not p['false']]
check(sum(p['false'] for p in res['points']) == 1 and res['points'][15]['false'], 'the let is a false point')
miss = [(i, p['missing_before']) for i, p in enumerate(res['points']) if p['missing_before']]
check(len(miss) == 1 and miss[0][0] == 6 and miss[0][1][0]['winner'] == 'B', f'one missed point, before detection 6, won by B: {miss}')
kept = [tp for j, tp in enumerate(truth) if j not in drop]
check([p['state'] for p in real] == [tp['state'] for tp in kept], 'every score after the repair is right')
check(winners(res) == ['AB'[tp['winner']] for tp in kept], 'every winner right')

# 6. evidence that contradicts the final score: sure evidence of 6-2 for A, and the app says 2-6.
ws = [0] * 4 + [1] * 4 + [0] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [0] * 4 + [0] * 4
truth, m = walk(ws, 'golden')
check(m.sets == [(6, 2)], m.sets)
obs = evidence(truth, q=0.95)
res = D.decode(obs, '2-6', 'golden')
check(res['anchor_conflict'] and res['anchor_agrees'] < 0.01, f'the decoder sees the conflict: {res["anchor_agrees"]}')
check(not res['gate']['pass'] and res['expected_right'] < 0.8, f'low confidence, the gate fails: {res["expected_right"]}')
check(sum(p['sure'] for p in res['points']) < len(res['points']) / 2, f"few points are marked sure: {sum(p['sure'] for p in res['points'])}")
res_ok = D.decode(obs, '6-2', 'golden')
check(not res_ok['anchor_conflict'] and res_ok['anchor_agrees'] > 0.99 and res_ok['gate']['pass'], 'the right final score agrees')
# weak evidence and a final score that it does not contradict: no conflict
obs_w = evidence(truth, q=0.6)
check(not D.decode(obs_w, '6-2', 'golden')['anchor_conflict'], 'weak evidence does not fight the final score')

# 7. the score tables of decode.py agree with simulate.Match on server, side and end for random matches
for mode in ('golden', 'adv', 'star'):
    sp = D.get_space(mode, None, dict(D.DEFAULTS))
    for k in range(5):
        r = np.random.default_rng([3, k])
        m = S.Match(mode, t=int(r.integers(2)), pa=int(r.integers(2)), pb=int(r.integers(2)), near=int(r.integers(2)))
        cfg = {}; bad = 0
        while not m.over:
            if m.si not in cfg: cfg[m.si] = (m.cfg, m.near)
            (t, pa, pb), e0 = cfg[m.si]; c = t | pa << 1 | pb << 2 | e0 << 3
            bf = m.before(); row = sp.index[bf['state']]
            bad += (sp.SRVS[row, c], sp.side[row], int(sp.NEAR[row, c])) != (bf['server'], bf['side'], bf['near'])
            bad += sp.labels[row][bf['steam']] != bf['call']
            m.point(int(r.random() < 0.5), r)
        check(bad == 0, f'{mode} match {k}: {bad} disagreements')

# 8. skipped and late changes of ends: real players skip the change after game 1 and take it late after game 2,
#    then skip after game 5. Because end changes are evidence (p_end_skip), not a hard rule, the decoder still gets
#    every score and winner right and passes the gate.
ws = [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [0] * 4 + [0] * 4 + [0] * 4
truth, m = walk(ws, 'golden')
check(m.sets == [(6, 2)], m.sets)
# Flip `near` on games 2 (skipped change after game 1) and games 6..8 (skipped change after game 5)
truth_skip = [dict(tp) for tp in truth]
for tp in truth_skip:
    g = tp['state'][1] + tp['state'][2]
    if g == 1 or g >= 5: tp['near'] ^= 1
obs_skip = evidence(truth_skip, q=0.95)
for fin in ([(6, 2)], None):
    res_skip = D.decode(obs_skip, fin, 'golden')
    check(scores(res_skip) == [tp['state'] for tp in truth], f'skipped end-change decoded, final {fin}')
    check(winners(res_skip) == ['AB'[tp['winner']] for tp in truth], f'skipped end-change winners, final {fin}')
    check(not res_skip.get('anchor_conflict'), f'skipped end-change does not trigger anchor conflict')

# 9. impossible final score (lz == -inf when pf == 0): 48 points exceeds max length of golden 6-0 (42 points).
#    Must not crash, must flag conflict and fail gate with zero confidence.
ws = [0] * 24 + [1] * 24   # 6-0 then 0-6 -> 48 points, impossible under 1-set golden 6-0 with pf=0
truth, _ = walk(ws, 'golden')
obs_imp = evidence(truth, q=0.98)
res_imp = D.decode(obs_imp, '6-0', 'golden', dict(D.DEFAULTS, pf=0.0, pm=0.0))
check(res_imp['anchor_conflict'] and not res_imp['gate']['pass'], f'impossible final flags conflict: {res_imp["anchor_agrees"]}')
check(res_imp['expected_right'] == 0.0 and not any(p['sure'] for p in res_imp['points']), f'impossible final gives zero confidence: {res_imp["expected_right"]}')
res_imp_u = D.decode(obs_imp, '6-0', None, dict(D.DEFAULTS, pf=0.0, pm=0.0))
check(res_imp_u['anchor_conflict'] and not res_imp_u['gate']['pass'] and res_imp_u['expected_right'] < 0.6,
      f'unknown-variant impossible final flags conflict: {res_imp_u["expected_right"]}')
check(max(p['p_right'] for p in res_imp_u['points'][24:]) < 0.05, 'conflicting second set has near-zero confidence')
check(all(np.isfinite(v) for v in res_imp_u['variant_p'].values()), f'variant_p stays finite: {res_imp_u["variant_p"]}')

# 10. exact posterior verification against brute-force enumeration on a 5-point game (machine precision).
obs_bf = [dict(server=[0.95, 0.017, 0.017, 0.016], side=0.95 if k % 2 == 0 else 0.05,
               near=0.95, win=0.75 if k != 2 else 0.35) for k in range(5)]
P_bf = dict(D.DEFAULTS, pm=0.0, pf=0.0, prune=0.0, p_end_skip=0.0, film_full=0.0, p_order=0.0, calibrate=False)
res_bf = D.decode(obs_bf, None, 'golden', P_bf)
sp_bf = D.get_space('golden', None, P_bf)
liks_bf = [sp_bf.lik(o) for o in obs_bf]
bf_weights = []
for mask in range(32):
    seq_w = [(mask >> k) & 1 for k in range(5)]
    tot_w = 0.0
    for c in range(D.NC):
        w_val, cur_r, ok = 1.0 / D.NC, sp_bf.start, True
        for i, wi in enumerate(seq_w):
            e, _, _, _, _, evw, _ = liks_bf[i]
            w_val *= e[sp_bf.cls[cur_r], c] * evw[wi]
            nxt = next((j for j in sp_bf.out_edges[cur_r] if sp_bf.e_w[j] == wi), None)
            if nxt is None: ok = False; break
            w_val *= sp_bf.PWE[nxt, c]; cur_r = int(sp_bf.e_dst[nxt])
        if ok: tot_w += w_val
    bf_weights.append((tot_w, seq_w))
Z_bf = sum(w for w, _ in bf_weights)
for i in range(5):
    pr_row = res_bf['points'][i]['state']; pr_w = 0 if res_bf['points'][i]['winner'] == 'A' else 1
    ex_r = ex_w = ex_s = 0.0
    for wt, seq_w in bf_weights:
        cur_r = sp_bf.start
        for k in range(i):
            nxt = next(j for j in sp_bf.out_edges[cur_r] if sp_bf.e_w[j] == seq_w[k])
            cur_r = int(sp_bf.e_dst[nxt])
        if seq_w[i] == pr_w: ex_w += wt
        if sp_bf.states[cur_r] == pr_row: ex_s += wt
        if sp_bf.states[cur_r] == pr_row and seq_w[i] == pr_w: ex_r += wt
    got = res_bf['points'][i]
    check(abs(ex_r / Z_bf - got['p_right']) < 1e-12, f'exact p_right at {i}')
    check(abs(ex_w / Z_bf - got['p_winner']) < 1e-12, f'exact p_winner at {i}')
    check(abs(ex_s / Z_bf - got['p_score']) < 1e-12, f'exact p_score at {i}')

# 11. neutral_logz matches forward(..., neutral=True), including pm=0, pf=0 (finite and -inf past match end).
for fin in (None, [(6, 0)]):
    sp_n = D.get_space('golden', fin, dict(D.DEFAULTS, pm=0.0, pf=0.0, prune=0.0))
    for n_pt in (1, 12, 30, 60):
        lz_ref, _, _ = sp_n.forward([{}] * n_pt, store=False, neutral=True)
        lz_fast = sp_n.neutral_logz(n_pt)
        if np.isfinite(lz_ref): check(abs(lz_ref - lz_fast) < 1e-12, f'neutral_logz {fin} {n_pt}')
        else: check(lz_fast == -np.inf, f'neutral_logz -inf {fin} {n_pt}')

# 12. team-only server evidence + heard score calls resolve a game with no winner evidence at all.
ws_call = [0, 1, 0, 1, 0, 0]   # 4-2 for A: 0-0, 15-0, 15-15, 30-15, 30-30, 40-30 -> A wins
truth_c, _ = walk(ws_call + [1, 1, 1, 1], 'golden')
obs_c = []
t_c = 0.0
for j, tp in enumerate(truth_c):
    t_c += PAUSE[tp['event']]
    obs_c.append(dict(start=t_c, end=t_c + 8.0, server_team=0.95 if tp['steam'] == 0 else 0.05,
                      side=0.95 if tp['side'] == 0 else 0.05, near=0.95 if tp['near'] else 0.05,
                      call=tp['call']))
    t_c += 8.0
res_c = D.decode(obs_c, None, 'golden')
check(scores(res_c) == [tp['state'] for tp in truth_c], 'calls + team-only server decode every score without win')
check(winners(res_c)[:6] == ['A', 'B', 'A', 'B', 'A', 'A'], f'calls force exact winners: {winners(res_c)[:6]}')

# 13. friendly 3rd set after 2-0 (final 6-2 6-3 6-4) decodes cleanly.
ws3 = ([0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 16 +
       [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 12 +
       [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 4 + [1] * 4 + [0] * 8)
m3 = S.Match('golden')
truth3 = []
for w in ws3:
    bf = m3.before(); bf['winner'] = w; truth3.append(bf); m3.point(w, third_after_2_0=True)
check(m3.sets == [(6, 2), (6, 3), (6, 4)] and m3.over, f'friendly 3rd set after 2-0: {m3.sets}')
res3 = D.decode(evidence(truth3, q=0.95), '6-2 6-3 6-4', 'golden')
check(scores(res3) == [tp['state'] for tp in truth3] and res3['end_state'] == ('over',), '3-set after 2-0 decoded')
check(res3['gate']['pass'] and not res3['anchor_conflict'], '3-set after 2-0 passes gate')

# ---------------------------------------------------------------- the film alone, and the matches of friends
def friends(ws, mode='golden', n_sets=5, skipped=(), **cfg):
    """Play the winners with no rule that ends the match at two sets. skipped: the numbers of games (counted from 0 over the
    match) after which the players do not do what the rule says about the ends. -> truth rows, Match."""
    m = S.Match(mode, n_sets=n_sets, **cfg); out = []; g = 0
    for w in ws:
        bf = m.before(); bf['winner'] = w; out.append(bf)
        if m.point(w) is not None:
            if g in skipped: m.near ^= 1
            g += 1
        if m.over: break
    return out, m


def games(text):
    """'ABB' -> the point winners of three games won to love by A, B and B."""
    return [w for g in text for w in [0 if g == 'A' else 1] * 4]


def near_a(tp):
    return bool(tp['near']) == (tp['steam'] == 0)


# 14. from the film alone: four sets (the score of a real match, 3-6 2-6 1-6 0-6) and five sets, with no typed score. The
#     old decoder ended every match after three sets.
four = games('ABABABBBB' + 'ABABBBBB' + 'ABBBBBB' + 'BBBBBB')
tr4, m4 = friends(four, n_sets=4)
check(m4.sets == [(3, 6), (2, 6), (1, 6), (0, 6)], m4.sets)
ob4 = evidence(tr4, q=0.95)
for var in ('golden', None):
    r4 = D.decode(ob4, None, var)
    check(scores(r4) == [tp['state'] for tp in tr4], f'four sets from the film alone, rule {var}')
    check([(g['set'], g['winner']) for g in r4['games']] == [(tp['state'][0] + 1, 'AB'[tp['winner']]) for tp in tr4[::4]], 'the list of games')
check(r4['gate']['games_pass'] and r4['games_expected'] > 0.99, f'the gate of the game score passes: {r4["games_expected"]}')
check('anchor_agrees' not in r4, 'no final score, no anchor')
five = games('AAAAAA' + 'BBBBBB' + 'AAAAAA' + 'BBBBBB' + 'ABAABAAA')
tr5, m5 = friends(five)
check(m5.sets == [(6, 0), (0, 6), (6, 0), (0, 6), (6, 2)] and m5.over, m5.sets)
r5 = D.decode(evidence(tr5, q=0.95), None, 'golden')
check(scores(r5) == [tp['state'] for tp in tr5], 'five sets from the film alone')
check(r5['end_state'][:3] == (5, 0, 0) and D.decode(evidence(tr5, q=0.95), None, 'golden', dict(max_sets=5))['end_state'] == ('over',), f'after five sets a sixth can follow: {r5["end_state"]}')
check(D.decode(ob4, None, 'golden', dict(max_sets=3))['points'][-1]['state'][0] in (2, 'over'), 'max_sets holds the film to three sets')
six = friends([0] * 24 * 6, n_sets=6)[0]; r6 = D.decode(evidence(six, q=0.97), None, 'golden')          # the longest films: six quick sets
check(all(p['games_sure'] and p['state'][:3] == tp['state'][:3] for p, tp in zip(r6['points'], six)) and r6['gate']['games_pass'], 'six sets of 6-0')
for f_ in ('0-0', '6-6'): D.decode(evidence(six[:10]), f_, 'golden')                                                    # a typed score with no game of its own

# 15. an unfinished last set, from the film alone and with the typed score 6-3 4-5 (the film stops in game 10 of set 2)
un = games('ABAABAABA' + 'ABBABBABA') + [0, 1, 1]
tru, mu = friends(un)
check(mu.sets == [(6, 3)] and (mu.ga, mu.gb) == (4, 5), (mu.sets, mu.ga, mu.gb))
obu = evidence(tru, q=0.95)
for fin in (None, '6-3 4-5'):
    ru = D.decode(obu, fin, 'golden')
    check(scores(ru) == [tp['state'] for tp in tru], f'an unfinished last set, final {fin}')
    check(ru['end_state'] == (1, 4, 5, 'g', 1, 2) and ru['games'][-1]['winner'] is None, f'the last game has no winner: {ru["games"][-1]}')
    check(ru['gate']['games_pass'], f'the gate passes, final {fin}: {ru["games_expected"]}')
check(ru['anchor_agrees'] > 0.99 and not ru['anchor_conflict'], f'6-3 4-5 agrees: {ru["anchor_agrees"]}')
rw = D.decode(obu, '3-6 5-4', 'golden')
check(rw['anchor_conflict'] and not rw['gate']['games_pass'] and not rw['gate']['pass'], 'the turned score 3-6 5-4 is a conflict')
r4t = D.decode(ob4, '3-6 2-6 1-6 0-6', 'golden')
check(scores(r4t) == [tp['state'] for tp in tr4] and r4t['end_state'] == ('over',) and not r4t['anchor_conflict'], 'four typed sets')
check(D.parse_final('6-3 4-5') == [(6, 3), (4, 5)] and D.parse_final('3-6 2-6 1-6 0-6 6-6')[-1] == (6, 6), 'typed scores')
for bad in ('4-5 6-3', '6-0 6-0 6-0 6-0 6-0 6-0', '8-6', '7-4', '6-3 9-0'):
    try: D.parse_final(bad); ok = False
    except ValueError: ok = True
    check(ok, f'{bad} is refused')

# 16. near_team: which team is near needs no server. Only near_team, sides and winners: the change of ends shows the games.
trn, _ = friends(games('ABAABAAA') + games('BABA') + [0, 1, 1], t=1, near=1)
def only_near(truth, q=0.9, key='near_team'):
    out = []
    for tp in evidence(truth, q=q):
        out.append({k: tp[k] for k in ('start', 'end', 'side', 'win')})
    for o, tp in zip(out, truth): o[key] = 0.97 if (near_a(tp) if key == 'near_team' else tp['near']) else 0.03
    return out
rn = D.decode(only_near(trn), None, 'golden')
check(scores(rn) == [tp['state'] for tp in trn], 'near_team without a server')
turned = [dict(o, near_team=1 - o['near_team']) for o in only_near(trn)]
check(scores(D.decode(turned, None, 'golden')) == [tp['state'] for tp in trn], 'which team starts near is free')
spn = D.get_space('golden', None, dict(D.DEFAULTS))
for (st, c), want in {((0, 0, 0, 'g', 0, 0), 0): True, ((0, 0, 0, 'g', 0, 0), 8): False, ((0, 1, 0, 'g', 1, 1), 0): False,
                      ((0, 1, 1, 'g', 0, 0), 0): False, ((0, 2, 1, 'g', 0, 0), 0): True}.items():
    e = spn.lik(dict(near_team=0.9))[0][spn.cls[spn.index[st]], c]
    check(abs(e - (1.8 if want else 0.2)) < 1e-12, f'near_team at {st}, configuration {c}: {e}')

# 17. the habit of skipping: the players skip 4 of 9 changes that are due. The evidence chooses the habit, and a change
#     that is not seen does not move a game border. One habit of 0.02 is less sure of the same match.
trh, _ = friends(games('ABABAABA' + 'BABAABBABB' + 'ABA'), skipped=(0, 4, 8, 12))
obh = evidence(trh, q=0.8)
for i, tp in enumerate(trh):                                 # nobody walks at a skipped change, so nobody waits
    if i and tp['event'] == 'ends' and near_a(tp) == near_a(trh[i - 1]): obh[i]['pause'] = 35.0
rh = D.decode(obh, None, 'golden')
check(rh['end_skip'] == 0.4, f'the habit from the evidence: {rh["end_skip"]}')
check([p['state'][:3] for p in rh['points']] == [tp['state'][:3] for tp in trh], 'every game score right with skipped changes')
clean = D.decode(evidence(friends(games('ABABAABA' + 'BABAABBABB' + 'ABA'))[0], q=0.8), None, 'golden')
check(clean['end_skip'] == 0.02, f'the habit when no change is skipped: {clean["end_skip"]}')
fix = D.decode(obh, None, 'golden', dict(p_end_skip=0.02))
check(rh['log_evidence'] > fix['log_evidence'] + 1, 'the habit explains the match better than 0.02')
sp_h = D.get_space('golden', None, dict(D.DEFAULTS, p_end_skip=0.4))
check(np.allclose(sp_h.M.sum(axis=2), 1) and abs(sp_h.M[4, 0, 8] - 0.4 * 0.98 ** 2) < 1e-12 and abs(sp_h.M[5, 0, 8] - 0.02 * 0.98 ** 2) < 1e-12,
      'a due change is skipped with the habit, one that is not due is rare')
check(D.get_space('golden', None, dict(D.DEFAULTS, p_end_skip=0.0)).M[5, 0, 8] == 0.0, 'habit 0: the ends are a hard rule')

# 18. the numbers against a slow second version of the model (slow_reference.py): p_games, the winner and the borders of each
#     game, with near_team and ends_changed, for two rules, with a set end.
def soft(ws, mode, q, sharp, seed, changed, player):
    r = np.random.default_rng(seed); m = S.Match(mode); out = []; last = None
    say = lambda yes: sharp if yes == (r.random() < sharp) else 1 - sharp
    for w in ws:
        b = m.before(); o = dict(side=say(b['side'] == 0), near_team=say(near_a(b)), win=q if w == 0 else 1 - q)
        if changed and last is not None: o['ends_changed'] = say(near_a(b) != last)
        if player: o['server'] = [0.85 if x == b['server'] else 0.05 for x in range(4)]
        else: o['server_team'] = say(b['steam'] == 0)
        last = near_a(b); out.append(o); m.point(w)
    return out
for mode, ws, q, sharp, changed, player, prune in (('golden', [0, 1, 0, 0, 0, 1, 1, 0, 1, 1, 0, 1, 0, 0], 0.75, 0.85, False, True, 0.0),
                                           ('adv', [0, 1, 0, 0, 0, 1, 1, 0, 1, 1, 0, 1, 0, 0], 0.75, 0.85, True, False, 0.0),
                                           ('golden', games('AAAAAA') + [1, 1, 0, 1, 1, 0, 0], 0.9, 0.93, True, True, 1e-9)):
    ob = soft(ws, mode, q, sharp, 3, changed, player); rs = D.decode(ob, None, mode, dict(calibrate=False, p_end_skip=0.15, prune=1e-15, p_order=0.05, pm=0.03, pf=0.03))
    for i in range(0, len(ob), 5):
        key = rs['points'][i]['state'][:3]
        if rs['points'][i]['false']: continue
        x = R.chance(ob, mode, 0.15, 0.02, lambda j, st, real: j != i or (real and st[:3] == key), P=dict(p_order=0.05), prune=prune)
        check(abs(x - rs['points'][i]['p_games']) < 1e-6, f'p_games of point {i}: {rs["points"][i]["p_games"]} and {x}')
    check(len(rs['games']) >= 3, 'games in the list')
    for g in rs['games']:
        a, b, key = g['first'], g['last'], g['key']
        x = R.chance(ob, mode, 0.15, 0.02, lambda i, st, real: (real and st[:3] == key) if i in (a, b)
                     else a < i < b or not (real and st[:3] == key), P=dict(p_order=0.05), prune=prune)
        check(abs(x - g['p_borders']) < 1e-5, f'the borders of game {key}: {g["p_borders"]} and {x}')
        if g['winner'] is None: continue
        x = R.chance(ob, mode, 0.15, 0.02, lambda *_: True, won=(key, 'AB'.index(g['winner'])), P=dict(p_order=0.05), prune=prune)
        check(abs(x - g['p_winner']) < 1e-6, f'the winner of game {key}: {g["p_winner"]} and {x}')

# 19. ends_changed: a change that is seen, with no name for the teams, shows where the games end
def with_changes(truth, q):
    out = []; last = None
    for o, tp in zip(evidence(truth, q=q), truth):
        o = {k: o[k] for k in ('win',)}
        if last is not None: o['ends_changed'] = 0.98 if near_a(tp) != last else 0.02
        last = near_a(tp); out.append(o)
    return out
trc, _ = friends([0, 1, 0, 0, 0] + games('B') + [1, 0, 0, 1, 0, 0] + games('ABAB'))
oc = with_changes(trc, 0.85); rc = D.decode(oc, None, 'golden')
plain = D.decode([{k: v for k, v in o.items() if k != 'ends_changed'} for o in oc], None, 'golden', dict(prune=1e-13, finder=((0.03, 0.03),)))
check(rc['games_expected'] > plain['games_expected'] + 0.05, f'ends_changed helps: {plain["games_expected"]} to {rc["games_expected"]}')
half = D.decode([dict(o, ends_changed=0.5) for o in oc], None, 'golden', dict(prune=1e-13, finder=((0.03, 0.03),)))
check(max(abs(a['p_games'] - b['p_games']) for a, b in zip(half['points'], plain['points'])) < 1e-9, 'ends_changed 0.5 says nothing')

# 20. both gates of the game score
weak = D.decode(evidence(tru, q=0.6), None, 'golden')
for r_ in (weak, r4, rh):
    check(all(p['games_sure'] == (not p['false'] and p['p_games'] >= 0.995) for p in r_['points']), 'games_sure is p_games at 0.995')
    check(abs(r_['games_expected'] - np.mean([p['p_games'] for p in r_['points'] if not p['false']])) < 1e-12, 'games_expected is the mean p_games of the points with a score')
    check(r_['gate']['games_pass'] == (r_['games_expected'] >= 0.99), 'the gate of the game score')
blind = D.decode([dict(start=o['start'], end=o['end']) for o in obu], None, 'golden')
check(not blind['gate']['games_pass'] and not any(p['games_sure'] for p in blind['points'][12:]), 'no evidence, no sure game score')
strict = D.decode(obu, None, 'golden', dict(gate_games_point=1.1, gate_games_share=1.1))
check(not strict['gate']['games_pass'] and not any(p['games_sure'] for p in strict['points']), 'the limits are parameters')
with_let = evidence(tru, q=0.9, false_before={15}); with_let[15]['real'] = 0.001
lets = D.decode(with_let, None, 'golden')
let = lets['points'][15]
check(let['false'] and let['p_games'] >= 0.99 and not let['games_sure'] and let['p_right'] >= 0.99 and not let['sure'], f'a false point shows no score, so it is never sure of one: {let}')
for fin in (None, '6-3 6-4', '6-3 4-5'):                     # nothing to be sure of: both gates fail
    r_ = D.decode([], fin)
    check(r_['points'] == [] and r_['games'] == [] and r_['gate']['pass'] is False and r_['gate']['games_pass'] is False, f'an empty film, final {fin}: {r_["gate"]}')
    check(r_['games_expected'] == r_['expected_right'] == 0.0, 'and nothing is expected to be right')
feeds = D.decode([dict(real=0.001, pause=5.0, win=0.5)] * 30, None, 'golden')
check(all(p['false'] for p in feeds['points']) and not any(p['games_sure'] or p['sure'] for p in feeds['points']), 'thirty warm-up feeds')
check(not feeds['gate']['pass'] and not feeds['gate']['games_pass'] and feeds['games_expected'] == 0.0, f'a film with no real point passes no gate: {feeds["gate"]}')

# 21. servers out of turn: after game 5 team A turns its order for the rest of the set, as on a real film. With a hard order
#     the decoder was sure of a wrong score there.
tro, _ = friends(games('ABBABBABB'), n_sets=1)
oo = evidence(tro, q=0.9)
for o, tp in zip(oo, tro):
    if tp['state'][1] + tp['state'][2] >= 5 and tp['steam'] == 0: o['server'] = [o['server'][1], o['server'][0]] + o['server'][2:]
ro = D.decode(oo, None, 'golden')
check(scores(ro) == [tp['state'] for tp in tro], 'servers out of turn do not move the score')
hard = D.decode(oo, None, 'golden', dict(p_order=0.0))
check(ro['log_evidence'] > hard['log_evidence'] + 2, 'a turn of the servers explains the match better')

# 22. an over-confident reader of the winner: the match itself lowers the trust, and p_games with it
rng = np.random.default_rng(5); trt, _ = friends([int(x) for x in rng.integers(0, 2, 150)], n_sets=3)
lies = evidence(trt, q=0.97)
for o in lies: o['win'] = o['win'] if rng.random() < 0.62 else 1 - o['win']          # says 0.97, is right 0.62
trust, plain = D.decode(lies, None, 'golden'), D.decode(lies, None, 'golden', dict(calibrate=False))
check(trust['temper'] < 0.6 and plain['temper'] == 1.0, f'the trust from the evidence: {trust["temper"]}')
wrong = lambda r: sum(p['games_sure'] and p['state'][:3] != tp['state'][:3] for p, tp in zip(r['points'], trt))
check(wrong(trust) == 0 and wrong(plain) > 0, f'sure and wrong: {wrong(trust)}, and {wrong(plain)} with full trust')
check(D.decode(obu, '6-3 6-4', 'golden')['temper'] == 1.0, 'with a typed score the trust stays 1')

# 23. a second reader that was measured (win_measured): the doubt about the ball votes does not touch it. The votes are wrong at
#     40% of the points and say 0.9; the measured reader names the winner of the last point of each game, and nothing else.
trm, _ = friends([int(x) for x in np.random.default_rng(8).integers(0, 2, 110)], n_sets=2)
obm = evidence(trm, q=0.9); rng = np.random.default_rng(9); ends_g = [i for i in range(len(trm) - 1) if trm[i]['state'][:3] != trm[i + 1]['state'][:3]]
for o in obm: o['win'] = o['win'] if rng.random() < 0.6 else 1 - o['win']
for i in ends_g: obm[i]['win'] = 0.99 if trm[i]['winner'] == 0 else 0.01
mixed = D.decode(obm, None, 'golden')
for i in ends_g: obm[i]['win_measured'] = True
known = D.decode(obm, None, 'golden'); hits = lambda r: sum(p['state'][:3] == tp['state'][:3] for p, tp in zip(r['points'], trm))
check(known['temper'] < 1.0 and hits(known) == len(trm) and known['games_expected'] > mixed['games_expected'] + 0.02,
      f'measured: right {hits(known)} of {len(trm)}, expected {known["games_expected"]:.3f}; one trust for all: right {hits(mixed)}, expected {mixed["games_expected"]:.3f}')
check(np.allclose(D.winner_weights(dict(win=0.99, win_measured=True), 0.15), [1.98, 0.02]) and D.winner_weights(dict(win=0.99), 0.15)[0] < 1.4, 'the trust does not touch a measured reader')
only = D.decode([{k: v for k, v in o.items() if k != 'win' or i in ends_g} for i, o in enumerate(obm)], None, 'golden')
check(only['temper'] == 1.0 and hits(only) == len(trm), f'the measured winners of the last points alone: right {hits(only)} of {len(trm)}')

# 24. the pause at a skipped change of ends (pause_skip): from the film alone it is the pause of a new game with the chance of
#     the habit. With a typed score nothing changes.
sp_p = D.get_space('golden', None, dict(D.DEFAULTS, p_end_skip=0.4)); due = sp_p.index[(0, 1, 0, 'g', 0, 0)]
den = lambda k, x: D.pause_density(x, D.DEFAULTS[k], D.DEFAULTS)
check(abs(sp_p.pause_lik(20.0)[sp_p.pclass[due]] - (0.6 * den('pause_ends', 20.0) + 0.4 * den('pause_new_game', 20.0))) < 1e-15, 'the pause of a due change')
check(sp_p.P['pause_skip'] is True and D.get_space('golden', ((6, 3), (6, 4)), D.DEFAULTS).P['pause_skip'] is False, 'only from the film alone')

# 25. a typed score of 2 or 3 finished sets with one habit of 0.02 gives the numbers of the decoder of 23 December 2026
rng = np.random.default_rng(21); truth, final = S.play(rng, 'golden')
old_obs, _ = S.observe(rng, truth, dict(S.BASE, win=0.8))
res = D.decode(old_obs, final, None, dict(p_end_skip=0.02))
OLD = (-234.90214886762945, 0.564953925040659, 0.9989504353365696, 84.35524107969835)     # made with that version
for got, want in ((res['log_evidence'], OLD[0]), (res['expected_right'], OLD[1]), (res['anchor_agrees'], OLD[2]),
                  (sum(p['p_games'] for p in res['points']), OLD[3])):
    check(abs(got - want) < 1e-9 * max(1, abs(want)), f'the same as before: {got} and {want}')

# 26. the rules in the edges of a set: the ends in a tie-break change after each 6 points and at no other count, and the first
#     server and the ends of the next set follow from the games and the changes of this one, as in simulate.Match.
for super_ in (False, True):
    sp = D.get_space('golden', None, dict(D.DEFAULTS), super_=super_); seen = set()
    for j in range(len(sp.e_src)):
        a, b = sp.states[sp.e_src[j]], sp.states[sp.e_dst[j]]
        if a[3] == 'g' or D.game_key(a) != D.game_key(b): continue
        turn = sp.fpar[sp.e_src[j]] != sp.fpar[sp.e_dst[j]]; n = a[4] + a[5] + 1
        check((sp.e_mix[j] == 6) == turn == (n % 6 == 0), f'the ends after {n} points of a tie-break: {a} to {b}')
    for ws, kind in ((games('AB' * 6) + [0, 1, 1, 0, 0, 1, 1, 0, 1, 0, 0, 0], 't'), (games('AB' * 6) + [0] * 7, 't'), (games('AAAAAA'), 'g'), (games('ABABABAAA'), 'g')) if not super_ else (
            (games('AAAAAABBBBBB') + [0] * 10, 's'), (games('AAAAAABBBBBB') + [0, 1] * 5 + [0] * 5, 's')):
        rows, m = friends(ws + games('A'), super_tb=super_); k = next(i for i, tp in enumerate(rows) if tp['state'][3] == kind and tp['state'][0] < rows[-1]['state'][0] and rows[i + 1]['state'][0] > tp['state'][0])
        last, new = rows[k], rows[k + 1]; first = next(tp for tp in rows if tp['state'][0] == last['state'][0]); near = lambda tp: 0 if near_a(tp) else 1
        c = first['steam'] | near(first) << 3
        j = next(j for j in sp.out_edges[sp.index[last['state']]] if sp.e_w[j] == last['winner']); c2 = int(np.argmax(sp.M[sp.e_mix[j]][c]))
        check(sp.states[sp.e_dst[j]] == new['state'], (last['state'], new['state']))
        check((c2 & 1, c2 >> 3) == (new['steam'], near(new)), f'after {last["state"]}: the next set starts with team {new["steam"]} and team {near(new)} near')
        seen.add(int(sp.e_mix[j]))
    check(len(seen) > 1 or super_, f'more than one kind of set end: {seen}')

# 27. the limits of the two gates and of the two flags, on both sides of 0.99
mid = [D.decode(evidence(tru[:n], q=q), None, 'golden') for n, q in ((60, 0.75), (75, 0.8), (76, 0.9), (76, 0.97))]
vals = lambda k: sorted(p[k] for r_ in mid for p in r_['points'] if not p['false'])
check(any(0.85 < x < 0.99 for x in vals('p_games')) and any(0.8 < x < 0.99 for x in vals('p_right')), 'values just under the limit')
for r_ in mid:
    check(r_['gate']['pass'] == (r_['expected_right'] >= 0.99) and r_['gate']['games_pass'] == (r_['games_expected'] >= 0.99), f'the gates: {r_["expected_right"]}, {r_["games_expected"]}')
    check(all(p[flag] == (not p['false'] and p[k] >= bar) for p in r_['points'] for flag, k, bar in (('sure', 'p_right', 0.995), ('games_sure', 'p_games', 0.995))), 'the flags')
    check(all(g['game'] == sum(g['before']) + 1 for g in r_['games']) and r_['games'][0]['game'] == 1, 'the numbers of the games')
check(any(0.8 < r_['expected_right'] < 0.99 for r_ in mid) and any(0.85 < r_['games_expected'] < 0.99 for r_ in mid), f'gates just under the limit: {[(r_["expected_right"], r_["games_expected"]) for r_ in mid]}')
typed = D.decode(evidence(tru[:60], q=0.85), [tp['state'][1:3] for tp in tru[59:60]], 'golden')                        # with a typed score the bar is 0.99
weak = D.decode(evidence(tru[:60], q=0.7), [tp['state'][1:3] for tp in tru[59:60]], 'golden')
for k, low, flag in (('p_right', 0.8, 'sure'), ('p_games', 0.85, 'games_sure')):
    ps = [p for r_ in (typed, weak) for p in r_['points']]
    check(any(low < p[k] < 0.99 and not p['false'] for p in ps) and all(p[flag] == (not p['false'] and p[k] >= 0.99) for p in ps), f'{flag} with a typed score: {sorted(p[k] for p in ps)[:9]}')
own = D.decode(evidence(tru[:60], q=0.75), None, 'golden', dict(gate_point=0.9, gate_games_point=0.95))                     # a caller's own bar holds
check(all(p['sure'] == (not p['false'] and p['p_right'] >= 0.9) and p['games_sure'] == (not p['false'] and p['p_games'] >= 0.95) for p in own['points']), 'the bars of the caller')
check((typed['gate']['point_p_needed'], mid[0]['gate']['point_p_needed']) == (0.99, 0.995), 'the gate names its bar')
check(mid[-1]['gate']['games_pass'], f'and one over it: {mid[-1]["games_expected"]}')

# 28. a conflict with the typed score: under 0.5, and it closes both gates, also when every single point is sure
prior = [D.decode(obu, '6-3 4-5', 'golden', dict(anchor_right=x)) for x in (0.99, 1e-2, 1e-6)]
check([r_['anchor_conflict'] for r_ in prior] == [r_['anchor_agrees'] < 0.5 for r_ in prior], [r_['anchor_agrees'] for r_ in prior])
check(any(1e-4 < r_['anchor_agrees'] < 0.5 for r_ in prior) and any(r_['anchor_agrees'] > 0.5 for r_ in prior), f'both sides of 0.5: {[r_["anchor_agrees"] for r_ in prior]}')
check(any(r_['anchor_conflict'] and r_['games_expected'] >= 0.99 for r_ in prior) and not any(r_['anchor_conflict'] and (r_['gate']['games_pass'] or r_['gate']['pass']) for r_ in prior),
      f'a conflict closes the gate: {[(r_["games_expected"], r_["gate"]) for r_ in prior]}')

# 29. ball votes that say 0.97 and are right half of the time get the lowest trust (0.15)
rng = np.random.default_rng(6); coin = evidence(trt, q=0.97)
for o in coin: o['win'] = 0.97 if rng.random() < 0.5 else 0.03
check(D.decode(coin, None, 'golden')['temper'] == 0.15, 'a reader that guesses')

# 30. evidence that is not a chance is an error that names the point and the field; None is no evidence
nan, inf = float('nan'), float('inf'); fine = evidence(truth[:6])
rubbish = [(k, v) for k in ('win', 'side', 'near', 'near_team', 'ends_changed', 'server_team', 'real') for v in (nan, inf, -inf, -0.01, 1.01, '0.9', True, [0.5, 0.5])]
rubbish += [('server', v) for v in ([0.5, 0.5], [0.2] * 5, [nan, 0.3, 0.3, 0.4], [inf, 0.1, 0.1, 0.1], [0.0] * 4, [-1, 1, 0.5, 0.5], [0.9] * 4, 0.9, 'A1', ['1', 0, 0, 0])]
rubbish += [('pause', v) for v in (nan, inf, -1.0, '20')] + [('start', nan), ('end', inf), ('call', 30), ('call', ''), ('call', 'love all')] + [('win_measured', v) for v in ('false', 'True', 1, 0, 0.99)]
for key, v in rubbish:
    try: D.decode([dict(o, **({key: v} if i == 2 else {})) for i, o in enumerate(fine)], None, 'golden'); said = 'no error'
    except ValueError as err: said = str(err)
    check(said.startswith(f'point 2: {key} is '), f'{key} = {v!r}: {said}')
for bad in ([None], [[0.5]], ['x']):
    try: D.decode(bad); ok = False
    except ValueError as err: ok = 'point 0' in str(err)
    check(ok, f'{bad!r} is no point')
none = D.decode([dict(o, call=None, real=None, win_measured=None, ends_changed=None) for o in fine], None, 'golden')
check(none['log_evidence'] == D.decode(fine, None, 'golden')['log_evidence'], 'None says nothing')
D.decode([dict(server=np.array([1.0, 0, 0, 0]), win=np.float32(0.5), side=0, near=1, real=1.0, win_measured=np.True_)])      # numpy numbers and the ends of the range are good

# 31. win_measured stands in the output, and only True turns it on
check([p['win_measured'] for p in known['points']] == [i in ends_g for i in range(len(trm))] and known['win_measured'] == len(ends_g), 'which points had a measured winner')
check(mixed['win_measured'] == 0 and not any(p['win_measured'] for p in D.decode([dict(win=0.9, win_measured=False)])['points']), 'False is False')

# 32. the third set is a tie-break to 10 points. The film alone names it, sets 1 and 2 stay right, and a normal third set stays a set.
sup = games('ABAABABAA' + 'BABBABB') + [0, 1, 1, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0]
trs, ms = friends(sup, super_tb=True)
check(ms.sets == [(6, 3), (2, 6)] and trs[-1]['state'] == (2, 0, 0, 's', 7, 4), f'the match with a super tie-break: {ms.sets}, {trs[-1]["state"]}')
for var in ('golden', None):
    rs = D.decode(evidence(trs, q=0.9), None, var)
    check(scores(rs) == [tp['state'] for tp in trs] and rs['super_tb_p'] > 0.99, f'a super tie-break, rule {var}: {rs["super_tb_p"]}')
g = rs['games'][-1]
check(g['super_tiebreak'] and g['tiebreak'] and (g['set'], g['game'], g['before']) == (3, 1, [0, 0]) and not any(x['super_tiebreak'] for x in rs['games'][:-1]), f'the last game: {g}')
check(rs['points'][-1]['score']['points'] == '{}-{}'.format(*trs[-1]['state'][4:]) and rs['gate']['games_pass'], rs['points'][-1]['score'])
plain3 = D.decode(evidence(friends(games('ABAABABAA' + 'BABBABBB' + 'ABABA'))[0], q=0.9), None, 'golden')
check(plain3['super_tb_p'] < 0.01 and plain3['points'][-1]['state'][:4] == (2, 2, 2, 'g'), f'a normal third set: {plain3["super_tb_p"]}')
two = D.decode(evidence(trs[:24], q=0.9), None, 'golden')
check(two['super_tb_p'] == 0.0, 'a film with no third set does not pay for the question')

# 33. a game that the film misses as a whole. The pause is long; the decoder names the gap and the scores after it stay right.
long_ = friends(games('ABAABBA' + 'BB') + [0, 1, 0, 0, 0] + games('BA'))[0]
gone = {i for i, tp in enumerate(long_) if tp['state'][1:3] == (2, 1)}; rg = D.decode(evidence(long_, q=0.9, drop=gone), None, 'golden')
check(scores(rg) == [tp['state'] for i, tp in enumerate(long_) if i not in gone], f'the scores round the missed game')
at = [(i, m['rest_of_game'], m['winner']) for i, p in enumerate(rg['points']) for m in p['missing_before']]
check((min(gone), True, 'A') in at, f'the missed game: {at}')
old = D.decode(evidence(long_, q=0.9, drop=gone), None, 'golden', dict(p_lost=0.0))
check(rg['log_evidence'] > old['log_evidence'] + 2, 'a missed game explains the film better than a shifted score')
check(not any(m['rest_of_game'] for p in rs['points'] + r5['points'] for m in p['missing_before']), 'no missed game where the pauses are short')

# 34. how good the point finder is comes from the film (finder): many missed and false points make every score less sure
rng = np.random.default_rng(3); trf, _ = friends([int(x) for x in rng.integers(0, 2, 160)], n_sets=3)
lossy = evidence(trf, q=0.85, drop=set(rng.choice(160, 16, replace=False)), false_before=set(rng.choice(np.arange(5, 160), 16, replace=False)))
check(D.decode(lossy, None, 'golden')['finder'] == (0.1, 0.1) and D.decode(evidence(trf, q=0.85), None, 'golden')['finder'] == (0.01, 0.01), 'the finder from the evidence')
one = D.decode(lossy, None, 'golden', dict(pm=0.03, pf=0.03))
check(one['finder'] == (0.03, 0.03), 'pm and pf that are given are facts')

# 35. read(): a reading that nothing allows must not hide the others, and no reading may change the parameters of another one
real_forward = D.Space.forward
def blocked(self, obs, **k):
    out = real_forward(self, obs, **k)
    return (-np.inf, [], None) if self.P['temper'] == 1.0 else out
D.Space.forward = blocked
runs, est = D.read(D.prepare(fine), None, ['adv', 'golden'], [1.0, 0.6, 0.35, 0.15], dict(D.DEFAULTS), True, False)
D.Space.forward = real_forward
check(len(est) == 24 and not any(np.isnan(v) for v in est.values()) and sum(np.isfinite(v) for v in est.values()) == 18, f'{est}')
check(all(r_['sp'].P['temper'] == r_['temper'] and r_['sp'].P['p_end_skip'] == r_['habit'] for r_ in runs), 'each run keeps its own parameters')

# 36. p_borders counts a reading of low weight too: 1 reading of 0.30 and 18 of 0.039 (the old limit of 0.05 left out 70%)
class Fake:
    gkeys = {(0, 0, 0): 0}
    def __init__(self, z, b): self.z, self.b = z, b
    def forward(self, obs, liks=None): return self.z, [0], None
    def rows_of(self, steps): return steps
    def posteriors(self, obs, alphas, steps, liks, d): d.update(won=np.ones((1, 2)), beta=None); return [(1.0,) * 5]
    def path_logp(self, *a): return -np.inf
    def borders(self, *a): return self.b
low = [dict(sp=Fake(np.log(w), b), lz=float(np.log(w)), fair=0.0, liks=None, alphas=None, end=None) for w, b in [(0.3, 1.0)] + [(0.7 / 18, 0.0)] * 18]
_, _, gp = D.confidence([{}], low, [None], [dict(id=(0, 0, 0), winner=0, first=0, last=0)])
check(abs(gp[0, 1] - 0.3) < 1e-9, f'the borders are right in 30% of the weight: {gp[0, 1]}')

# 37. the command line takes the rule and the final score in either order
import json, subprocess, tempfile
with tempfile.NamedTemporaryFile('w', suffix='.json') as fh:
    json.dump(evidence(truth[:8]), fh); fh.flush()
    say = lambda *a: subprocess.run([sys.executable, D.__file__, fh.name, *a], capture_output=True, text=True)
    a, b = say('6-0', 'golden'), say('golden', '6-0')
    check(a.returncode == 0 and a.stdout == b.stdout and 'final score agrees' in a.stdout, f'{a.stderr} {b.stdout}')
    check(say('golden', '6-0', '6-1').returncode != 0, 'two final scores are an error')

# 38. speed: a 200-point match in a few seconds
rng = np.random.default_rng(11)
truth, final = S.play(rng, 'adv')
while len(truth) < 200: truth, final = S.play(rng, 'adv')
C = dict(S.BASE, win=0.7); C['_id'] = 1
obs, lab = S.observe(np.random.default_rng(12), truth[:200], C)
t0 = time.time(); res = D.decode(obs, final, None); dt = time.time() - t0
check(dt < 5.0, f'{len(obs)} points took {dt:.1f} s')
print(f'200-point match with final score and unknown rule: {dt:.2f} s')
t0 = time.time(); D.decode(obs, None, None); dt = time.time() - t0
check(dt < 10.0, f'from the film alone {len(obs)} points took {dt:.1f} s')
print(f'200-point match from the film alone: {dt:.2f} s')
print('ok', CHECKS, 'checks')
