"""Tests of decode.py on hand-made matches: both rules at 40-40, a tie-break, a film that stops early, a missed and a
false point that the decoder repairs, and evidence that contradicts the final score. No film.
usage: ~/kicksmash/venv/bin/python scripts/score/test_decode.py"""
import os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decode as D
import simulate as S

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
P_bf = dict(D.DEFAULTS, pm=0.0, pf=0.0, p_end_skip=0.0, film_full=0.0)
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
            e, _, _, _, _, evw = liks_bf[i]
            w_val *= e[cur_r, c] * evw[wi]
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

# 14. speed: a 200-point match in a few seconds
rng = np.random.default_rng(11)
truth, final = S.play(rng, 'adv')
while len(truth) < 200: truth, final = S.play(rng, 'adv')
C = dict(S.BASE, win=0.7); C['_id'] = 1
obs, lab = S.observe(np.random.default_rng(12), truth[:200], C)
t0 = time.time(); res = D.decode(obs, final, None); dt = time.time() - t0
check(dt < 5.0, f'{len(obs)} points took {dt:.1f} s')
print(f'200-point match with final score and unknown rule: {dt:.2f} s')
print('ok', CHECKS, 'checks')
