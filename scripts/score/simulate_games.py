"""How good must the evidence be for a right GAME score (sets and games) from the film alone? No final score is given.

usage: simulate_games.py run <out.json> [before] [n=300] [workers=2] [seconds=540] [decoder=<decode.py>] [set=sweep|safety|last|all] [only=<name part;name part>] [params=<JSON for decode>]
       simulate_games.py table <out.json> [<after.json>]        (prints Markdown; with two files: before and after)

`before`: for the decoder of 23 December (it has no `near_team`, so it gets `near`, and it is told the habit in two more cells).
A run saves its matches (<out.json>.part) and each finished cell, and goes on where it stopped, so it can be made in parts (`seconds`).

It differs from simulate.py in four ways:
  - one base cell and one change at a time, then a few combined profiles (no grid);
  - the same random numbers in every cell: two cells differ only by the quality that changes, not by the dice;
  - half of the matches have a golden point and half have advantage, and the decoder is not told which;
  - it measures the game score: the share of points with the right set and games, `p_games`, and what is "sure".

The count is strict: a "sure" is right only at a real point whose set and games are the true ones. Until 25 December 2026 a false point
that the decoder called real counted as right when its games were right; `sure_old` still gives that number, to compare.

Two kinds of match: 'club' (2 or 3 sets, as simulate.play) and 'friends' (2 to 5 sets, no rule that the match is over
at two sets, one pair often much better, and half of the films stop somewhere in the last set).
"""
import importlib.util, json, math, os, sys, time
import numpy as np
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decode as RULES
import simulate as S

SEED = 20261224
SURE = 0.99
BASE = dict(world='club', win=0.8, win_on='all', overconf=1.0, server=('player', 0.85), server_says=None, side=0.9, side_on=0.5,
            near=0.9, near_says=None, near_run=0, changed=None, win_lean=0.0, miss=0.03, false=0.03, skip=0.15, late=0.01, pause=True, order=0.0, weak=None, weak_over=1.0,
            measured=True, walk=False, super_tb=False, drop=None, P={})


# ---------------------------------------------------------------- matches
def play_friends(rng, mode, skip, late, order=0.0):
    """2 to 5 sets, whoever wins them; half of the films stop somewhere in the last set."""
    n_sets = int(rng.choice([2, 3, 4, 5], p=[0.35, 0.35, 0.2, 0.1]))
    m = S.Match(mode, t=int(rng.integers(2)), pa=int(rng.integers(2)), pb=int(rng.integers(2)), near=int(rng.integers(2)), n_sets=n_sets, order_break=order)
    ps = rng.uniform(0.55, 0.65); d = rng.uniform(-0.12, 0.12); pts = []
    while not m.over:
        bf = m.before(); p_a = (ps if bf['steam'] == 0 else 1 - ps) + d
        bf['winner'] = 0 if rng.random() < p_a else 1
        m.point(bf['winner'], rng, end_skip=skip, end_late=late); pts.append(bf)
    if rng.random() < 0.5:
        first = next(i for i, p in enumerate(pts) if p['state'][0] == n_sets - 1)
        pts = pts[:first + max(1, int((len(pts) - first) * rng.random()))]
    return pts


def play_club(rng, mode, skip, late, order=0.0, super_tb=False):
    pts, _ = S.play(rng, mode, end_skip=skip, end_late=late, order_break=order, super_tb=super_tb)
    if not super_tb and rng.random() < 0.2: pts = pts[:max(8, int(len(pts) * rng.uniform(0.3, 1.0)))]
    return pts


# ---------------------------------------------------------------- what the readers say
def lean(c, k):
    """The chance c as a reader states it that multiplies its log odds by k (k=2: it says 0.9 where it is right 0.75)."""
    return c if k == 1.0 or c in (0.5, 1.0) else min(0.999, 1 / (1 + math.exp(-k * math.log(c / (1 - c)))))


def key_points(truth, mode):
    """For each true point: does it end its game, and is it in the last game of its set (of a set that ends)?"""
    won = game_winners(None, [(p['state'], p['winner']) for p in truth], mode); n = len(truth)
    key = [RULES.game_key(p['state']) for p in truth]; last = [key[i] in won and (i + 1 == n or key[i + 1] != key[i]) for i in range(n)]
    ends = {key[i] for i in range(n) if last[i] and (key[i + 1][0] != key[i][0] if i + 1 < n
            else RULES.set_over(key[i][1] + (won[key[i]] == 0), key[i][2] + (won[key[i]] == 1)) is not None)}
    return last, [k in ends for k in key]


def observe(rng, truth, C, near_key, mode='golden'):
    """-> (detected points, label of each: (real or not, the index of its true point; for a false one the next real one))."""
    obs, lab = [], []; prev_end = 0.0; last_near = None; run = 0
    lean_to = int(rng.integers(2)); U = rng.random((len(truth), 2, 16)); Z = rng.standard_normal((len(truth), 2))
    dur = 8.0 * np.exp(0.5 * Z[:, 1]); long_ = dur >= np.quantile(dur, 0.9)
    last, set_last = key_points(truth, mode); gone = set()
    if C['drop']:                                         # the film misses a stretch: `drop` = (how many games or points, 'games' or 'points')
        many, what = C['drop']; r = np.random.default_rng(int(1e9 * U[0, 0, 0])); keys = [RULES.game_key(p['state']) for p in truth]; g = list(dict.fromkeys(keys))
        if what == 'games' and len(g) > many + 3: x = int(r.integers(2, len(g) - many)); gone = {j for j, q in enumerate(keys) if q in g[x:x + many]}
        if what == 'points' and len(truth) > many + 16: x = int(r.integers(8, len(truth) - many - 7)); gone = set(range(x, x + many))
    strong = {'last': lambda j: last[j], 'last2': lambda j: last[j] or (j + 1 < len(truth) and last[j + 1]), 'last+long': lambda j: last[j] or long_[j],
              'last+last game of the set': lambda j: last[j] or set_last[j]}.get(C['win_on'])

    def read(o, u, server, side, near_a, winner, is_long, j=None):
        nonlocal last_near
        if C['server']:
            kind, q = C['server']; says = C['server_says'] or q; ok = u[0] < q
            if kind == 'player':
                seen = server if ok else [x for x in range(4) if x != server][int(u[1] * 3)]
                o['server'] = [says if x == seen else (1 - says) / 3 for x in range(4)]
            else:
                tm = server // 2 if ok else 1 - server // 2; o['server_team'] = says if tm == 0 else 1 - says
        if C['side'] and u[2] < C['side_on']:
            seen = side if u[3] < C['side'] else 1 - side; o['side'] = C['side'] if seen == 0 else 1 - C['side']
        if C['near']:
            q = C['near']; says = C['near_says'] or q; bad = o.pop('_bad', u[4] >= q); seen_a = near_a ^ bad
            if near_key == 'near_team': o['near_team'] = says if seen_a else 1 - says
            else:
                sv_near = seen_a == (server // 2 == 0); o['near'] = says if sv_near else 1 - says
        if C['changed'] and last_near is not None:
            ch = (near_a != last_near) ^ (u[5] >= C['changed']); o['ends_changed'] = C['changed'] if ch else 1 - C['changed']
        last_near = near_a
        q = C['win']
        if strong or C['win_on'] in ('seen', 'asked'):          # a strong reader at some points, and a weak one (or none) at the others
            def says(q, k):
                c = q + (2 * u[7] - 1) * 0.9 * min(q - 0.5, 1 - q); r = lean(c, k); return r if (winner == 0) == (u[8] < c) else 1 - r
            if C['weak']: o['win'] = says(C['weak'], C['weak_over'])
            o['_strong'] = says(q, C['overconf'])
            if strong and j is not None and strong(j): o['win'] = o['_strong']; o['win_measured'] = C['measured']
        elif q and (C['win_on'] == 'all' or (C['win_on'] == 'half' and u[6] < 0.5) or (C['win_on'] == 'long' and is_long)):
            c = q + (2 * u[7] - 1) * 0.9 * min(q - 0.5, 1 - q); r = lean(c, C['overconf'])
            says_a = (winner == 0) == (u[8] < c)
            if u[15] < C['win_lean']: says_a = lean_to == 0          # a reader that favours one team, and does not know it
            o['win'] = r if says_a else 1 - r

    for j, tp in enumerate(truth):
        med, sg = S.PAUSE_SIM['new_game' if C['walk'] and tp['skipped'] else tp['event']]; pz = med * math.exp(sg * Z[j, 0]) if j else 5.0
        start = prev_end + pz; near_a = bool(tp['near']) == (tp['steam'] == 0); u, v = U[j]
        if v[9] < C['false']:
            fs = prev_end + pz * (0.3 + 0.45 * v[10]); fe = max(fs + 0.5, min(start - 0.5, fs + 1 + 3 * v[11])); o = dict(start=fs, end=fe)
            if v[12] < 0.6: read(o, v, tp['server'], tp['side'], near_a, int(v[13] < 0.5), False)          # a let, a second serve
            else: read(o, v, int(v[14] * 4), int(v[15] < 0.5), near_a, int(v[13] < 0.5), False)            # a warm-up feed
            obs.append(o); lab.append((False, j))
        o = dict(start=start, end=start + dur[j])
        if C['near_run']:                                 # errors of the end reader come in runs of `near_run` points
            if run == 0 and u[4] < (1 - C['near']) / C['near_run']: run = C['near_run']
            o['_bad'] = run > 0; run = max(0, run - 1)
        if u[9] >= C['miss'] and j not in gone:
            read(o, u, tp['server'], tp['side'], near_a, tp['winner'], bool(long_[j]), j); o.pop('_bad', None)
            obs.append(o); lab.append((True, j))
        prev_end = start + dur[j]
    if not C['pause']:
        for o in obs: o['pause'] = 0
    if C['win_on'] == 'seen':
        # the film shows the change of server without an error, and nothing else: the strong reader gets the last detected
        # point (false or real) before the first detected point of a new game, and the last one of the film
        real = [i for i, (r, _) in enumerate(lab) if r]
        for a, b in zip(real, real[1:]):
            if RULES.game_key(truth[lab[a][1]]['state']) != RULES.game_key(truth[lab[b][1]]['state']): obs[b - 1].update(win=obs[b - 1]['_strong'], win_measured=C['measured'])
        if obs: obs[-1].update(win=obs[-1]['_strong'], win_measured=C['measured'])
    return obs, lab, long_


def ask(D, obs, P, measured, rounds=4):
    """The real flow: decode, read the last point of each game of that decode with the strong reader, decode again, until no
    new point is asked. -> (result, the points asked)."""
    strong = [o.pop('_strong') for o in obs]; asked = set()
    for r in range(rounds):
        res = D.decode(obs, None, None, P)
        new = {g['last'] for g in res['games'] if g['winner'] is not None and g['last'] is not None} - asked
        if not new or r == rounds - 1: return res, asked
        for i in new: obs[i].update(win=strong[i], win_measured=measured)
        asked |= new


# ---------------------------------------------------------------- one match
_DEC = {}


def decoder(path):
    if path not in _DEC:
        spec = importlib.util.spec_from_file_location('decoder_under_test', path); mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod); _DEC[path] = mod
    return _DEC[path]


def ends_game(s, w, mode):
    a, b = s[4] + (w == 0), s[5] + (w == 1)
    return (RULES.game_over(a, b, mode) if s[3] == 'g' else RULES.tb_over(a, b, 10 if s[3] == 's' else 7)) is not None


def sets_of(seq, mode):
    """[(state, winner)] in order -> the games of each set at the end of the sequence ([..., [4, 5]])."""
    st, w = seq[-1]; out = {}
    for s, _ in seq: out[s[0]] = [s[1], s[2]]
    for (s, sw), (n, _) in zip(seq, seq[1:]):
        if n[0] != s[0]: out[s[0]][sw] += 1
    if ends_game(st, w, mode): out[st[0]][w] += 1
    return [out[k] for k in sorted(out)]


def game_winners(keys, seq, mode):
    """The winner of each game (decode.game_key) of a sequence [(state, winner)]: the winner of its last point. A game that goes
    on is left out. keys: only these games (None: all)."""
    out = {}
    for i, (s, w) in enumerate(seq):
        g = RULES.game_key(s)
        if i + 1 < len(seq): over = RULES.game_key(seq[i + 1][0]) != g
        else: over = ends_game(s, w, mode)
        if over and (keys is None or g in keys): out[g] = w
    return out


def run_match(a):
    k, C, path, near_key = a
    D = decoder(path); mode = ('golden', 'adv')[k % 2]
    if C['super_tb']: truth = play_club(np.random.default_rng([SEED, k]), mode, C['skip'], C['late'], C['order'], True)
    else: truth = (play_friends if C['world'] == 'friends' else play_club)(np.random.default_rng([SEED, k]), mode, C['skip'], C['late'], C['order'])
    obs, lab, long_ = observe(np.random.default_rng([SEED, k, 1]), truth, C, near_key, mode)
    if not obs: return None
    t0 = time.time()
    if C['win_on'] == 'asked': res, asked = ask(D, obs, C['P'] or None, C['measured'])
    else:
        asked = sum('_strong' in o and o.get('win') == o['_strong'] for o in obs)
        for o in obs: o.pop('_strong', None)
        res = D.decode(obs, None, None, C['P'] or None)
    dt = time.time() - t0
    m = dict(n=0, ok=0, pg=0.0, sure=0, sure_ok=0, sure_len=0, psure=0, psure_ok=0, shown=0, shown_ok=0, nlong=0, long_ok=0, long_sure=0, long_sure_ok=0, secs=dt, det=len(obs), games=0, win_ok=0)
    share = {}; bins = [[0, 0.0, 0] for _ in range(7)]; edges = (0.5, 0.8, 0.9, 0.95, 0.99, 0.999)
    for p, (real, j) in zip(res['points'], lab):
        # right is strict: the detection is a real point, it is not called false, and its game is the true one
        tp = truth[j]; g = RULES.game_key(tp['state']); same = (not p['false']) and RULES.game_key(tuple(p['state'])) == g; ok = real and same; pg = p['p_games']
        m['pg'] += pg
        if p['sure']: m['psure'] += 1; m['psure_ok'] += (not real) if p['false'] else real and tuple(p['state']) == tp['state'] and p['winner'] == 'AB'[tp['winner']]
        if real:
            m['n'] += 1; m['ok'] += ok
            if long_[j]: m['nlong'] += 1; m['long_ok'] += ok
            if not p['false']: share.setdefault(g, []).append(RULES.game_key(tuple(p['state'])))
        if p['false']: continue                       # the decoder shows no score at a point that it calls false
        m['shown'] += 1; m['shown_ok'] += ok
        b = bins[sum(pg >= e for e in edges)]; b[0] += 1; b[1] += pg; b[2] += ok
        if p.get('games_sure', pg >= SURE):
            m['sure'] += 1; m['sure_ok'] += ok; m['sure_len'] += same          # same: as rounds 1 and 2 counted, a false point too
            if real and long_[j]: m['long_sure'] += 1; m['long_sure_ok'] += ok
    last = max((j for r, j in lab if r), default=0)
    ts = [(tp['state'], tp['winner']) for tp in truth[:last + 1]]; ds = []
    for p in res['points']:
        ds += [(tuple(s), w) for s, w in p['missing_states']]
        if not p['false']: ds.append((tuple(p['state']), 'AB'.index(p['winner'])))
    tw = game_winners(None, ts, mode); dw = game_winners(None, ds, res['variant']) if ds else {}
    for g, w in tw.items():                             # a game is right when the decoded game with most of its points has its winner
        m['games'] += 1; got = share.get(g)
        if got: m['win_ok'] += dw.get(max(sorted(set(got)), key=got.count)) == w
    m['sets_ok'] = bool(ds) and sets_of(ts, mode) == sets_of(ds, res['variant'])
    m['bins'] = bins; m['pass'] = bool(res['gate'].get('games_pass', m['pg'] / len(obs) >= SURE))
    if 'games' in res:
        ends = {}                                       # the last detected point of each true game, against the decoded ones
        for i, (real, j) in enumerate(lab):
            if real: ends[RULES.game_key(truth[j]['state'])] = i
        ends = {i for g, i in ends.items() if g in tw}; got = {g['last'] for g in res['games'] if g['winner'] is not None and g['last'] is not None}
        m['ends'], m['ends_dec'], m['ends_ok'] = len(ends), len(got), len(ends & got)
        m['asked'] = len(asked) if isinstance(asked, set) else int(asked)
                                                        # the list of games: is each stated chance true?
        first = {}; end = {}
        for i, (real, j) in enumerate(lab):
            if real: q = RULES.game_key(truth[j]['state']); first.setdefault(q, i); end[q] = i
        key = lambda g: tuple(g['key']) + (('s',) if g.get('super_tiebreak') else ())
        m['glist'] = [(g['p_winner'], g['winner'] is not None and tw.get(key(g)) == 'AB'.index(g['winner']), g['p_borders'] or 0.0,
                       first.get(key(g)) == g['first'] and end.get(key(g)) == g['last']) for g in res['games'] if g['winner']]
    return m


# ---------------------------------------------------------------- the cells
def cells(before=False):
    c = [('base', 'base', {})]
    for q in (None, 0.6, 0.7, 0.9, 0.97): c.append(('winner, all points', f'winner {q or "none"}', dict(win=q)))
    for on, w in (('half', 'half of the points'), ('long', 'the 10% longest')):
        for q in (0.6, 0.7, 0.8, 0.9, 0.97): c.append((f'winner, {w}', f'winner {q} on {w}', dict(win=q, win_on=on)))
    for q in (0.6, 0.7, 0.8, 0.9, 0.97): c.append(('winner over-confident', f'winner {q}, says {lean(q, 2.0):.2f}', dict(win=q, overconf=2.0)))
    c.append(('winner over-confident', 'winner 0.9, says 0.99, on half', dict(win=0.9, overconf=2.0, win_on='half')))
    c.append(('server', 'no server', dict(server=None)))
    for q in (0.7, 0.85, 0.95, 0.99): c.append(('server', f'server team {q}', dict(server=('team', q))))
    for q in (0.7, 0.95, 0.99): c.append(('server', f'server player {q}', dict(server=('player', q))))
    c.append(('serve side', 'no side', dict(side=None)))
    for on, q in ((0.5, 0.99), (1.0, 0.9), (1.0, 0.99)): c.append(('serve side', f'side {q} on {on:.0%}', dict(side=q, side_on=on)))
    c.append(('near end', 'near end not read', dict(near=None))); c.append(('near end', 'near end 0.99', dict(near=0.99)))
    if not before: c.append(('near end', 'near end not read, a change of ends is seen 0.95', dict(near=None, changed=0.95)))
    for r in (0.0, 0.08): c.append(('missed and false', f'missed {r:.0%}', dict(miss=r)))
    for r in (0.0, 0.08): c.append(('missed and false', f'false {r:.0%}', dict(false=r)))
    for r in (0.0, 0.08): c.append(('missed and false', f'missed and false {r:.0%}', dict(miss=r, false=r)))
    for r in (0.02, 0.40): c.append(('skipped changes', f'skip {r:.0%}', dict(skip=r)))
    if before:
        for r in (0.15, 0.40): c.append(('skipped changes', f'skip {r:.0%}, decoder told', dict(skip=r, P=dict(p_end_skip=r))))
    c.append(('pause', 'no pause', dict(pause=False)))
    good = dict(server=('player', 0.99), side=0.99, side_on=1.0, near=0.99, miss=0.0, false=0.0, skip=0.02)
    for q in (None, 0.6, 0.7, 0.8, 0.9, 0.95, 0.97, 0.99):
        c.append(('all other evidence near perfect', f'rest near perfect, winner {q or "none"}', dict(good, win=q)))
    for q in (0.8, 0.9, 0.97): c.append(('all other evidence near perfect', f'rest near perfect, winner {q} on half', dict(good, win=q, win_on='half')))
    for q in (0.99, 1.0): c.append(('winner, all points', f'winner {q}, rest as the base', dict(win=q)))
    c.append(('winner, all points', 'winner 0.99, rest as "good"', dict(PROFILES[2][2], win=0.99)))
    c.append(('winner, all points', 'winner 1.0 on half, rest near perfect', dict(good, win=1.0, win_on='half')))
    c += PROFILES
    c.append(('friends', 'friends: base', dict(world='friends')))
    c.append(('friends', 'friends: likely soon', dict(PROFILES[1][2], world='friends')))
    c.append(('friends', 'friends: good', dict(PROFILES[2][2], world='friends')))
    return c


PROFILES = [
    ('profile', 'poor', dict(win=0.65, win_on='half', overconf=2.0, server=('team', 0.7), side=None, near=None, miss=0.08, false=0.08, skip=0.4)),
    ('profile', 'likely soon', dict(win=0.8, win_on='half', server=('player', 0.9), side=0.95, near=0.99, miss=0.03, false=0.03, skip=0.4)),
    ('profile', 'good', dict(win=0.9, server=('player', 0.95), side=0.95, side_on=1.0, near=0.99, miss=0.01, false=0.01)),
    ('profile', 'very good', dict(win=0.97, server=('player', 0.99), side=0.99, side_on=1.0, near=0.99, miss=0.0, false=0.0)),
]


def safety_cells():
    """Friends' matches with the evidence that breaks a "sure": each is one case of the safety rule."""
    F = dict(world='friends'); g = dict(PROFILES[2][2], **F); v = dict(PROFILES[3][2], **F); out = []
    for tag, b in (('good', g), ('very good', v)):
        out += [(tag, tag, b), (tag, f'{tag}, winner over-confident', dict(b, overconf=2.0)),
                (tag, f'{tag}, winner over-confident x3', dict(b, overconf=3.0)),
                (tag, f'{tag}, missed and false 8%', dict(b, miss=0.08, false=0.08)), (tag, f'{tag}, skip 40%', dict(b, skip=0.4)),
                (tag, f'{tag}, all three', dict(b, overconf=2.0, miss=0.08, false=0.08, skip=0.4)),
                (tag, f'{tag}, server says 0.99 and is right 0.85', dict(b, server=('player', 0.85), server_says=0.99)),
                (tag, f'{tag}, end says 0.99 and is wrong in runs of 10 (10%)', dict(b, near=0.9, near_says=0.99, near_run=10)),
                (tag, f'{tag}, changes after 5% of the even games', dict(b, late=0.05)),
                (tag, f'{tag}, servers out of turn after 5% of the games', dict(b, order=0.05)),
                (tag, f'{tag}, winner reader names one team on 30% of the points', dict(b, win_lean=0.3)),
                (tag, f'{tag}, club matches, all three', dict(b, world='club', overconf=2.0, miss=0.08, false=0.08, skip=0.4))]
    s = dict(PROFILES[1][2], **F)
    out += [('likely soon', 'likely soon, over-confident, missed and false 8%', dict(s, overconf=2.0, miss=0.08, false=0.08)),
            ('like 18 November', 'winner right 0.59 and says 0.81, server 0.95, side 0.95, skip 40%, servers out of turn',
             dict(F, win=0.59, overconf=4.0, server=('player', 0.95), side=0.95, side_on=0.9, near=0.95, miss=0.03, false=0.03, skip=0.4, order=0.05))]
    # a strong reader at the last points only: honest, and with the errors that hurt most
    for tag, b in (('good', g), ('base', F)):
        k = dict(b, win=0.99, win_on='last', weak=0.59); bad = dict(weak_over=4.0, miss=0.08, false=0.08, skip=0.4)
        out += [('last points', f'last points, {tag}', k), ('last points', f'last points, {tag}, others say 0.81, 8% missed and false, skip 40%', dict(k, **bad)),
                ('last points', f'last points, {tag}, the film finds them, the same', dict(k, win_on='asked', **bad)),
                ('last points', f'last points, {tag}, the reader says 0.99 and is right 0.95', dict(k, win=0.95, overconf=math.log(99) / math.log(19))),
                ('last points', f'last points, {tag}, the reader says 0.99 and is right 0.90', dict(k, win=0.90, overconf=math.log(99) / math.log(9))),
                ('last points', f'last points, {tag}, no long pause at a skipped change, skip 40%', dict(k, walk=True, skip=0.4))]
    out += [('match kinds', f'{tag}, {n}', dict(b, **ch)) for tag, b in (('good', g), ('very good', v), ('base', F)) for n, ch in (
        ('one game not on the film', dict(drop=(1, 'games'))), ('two games not on the film', dict(drop=(2, 'games'))), ('four points in a row missed', dict(drop=(4, 'points'))),
        ('the third set is a tie-break to 10', dict(super_tb=True)), ('the third set is a tie-break to 10, all three', dict(super_tb=True, overconf=2.0, miss=0.08, false=0.08, skip=0.4)))]
    return [('safety: ' + a, 'safety: ' + n, ch) for a, n, ch in out]


def last_cells():
    """The winner of the last point of each game: how good must it be, and what else is needed? `weak` is the reader of the other points."""
    perfect = dict(server=('player', 0.99), side=0.99, side_on=1.0, near=0.99, miss=0.0, false=0.0, skip=0.02)
    good = {k: v for k, v in PROFILES[2][2].items() if k != 'win'}; rests = (('near perfect', perfect), ('good', good), ('base', {})); c = []
    for on in ('last', 'asked', 'seen'):
        for r, ch in rests:
            for q in {'last': (0.99, 1.0, 0.97, 0.95, 0.90), 'asked': (0.99, 1.0, 0.95), 'seen': (0.99,)}[on]:
                for w in (0.59, None) if on == 'last' else (0.59,):
                    c.append((f'{on}, rest {r}', f'{on} {q}, others {w or "none"}, rest {r}', dict(ch, win=q, win_on=on, weak=w)))
    for r, ch in rests: c.append((f'last, rest {r}', f'last 0.995, others 0.59, rest {r}', dict(ch, win=0.995, win_on='last', weak=0.59)))
    for on in ('last2', 'last+long', 'last+last game of the set'):
        for r, ch in rests: c.append(('a little more', f'{on} 0.99, others 0.59, rest {r}', dict(ch, win=0.99, win_on=on, weak=0.59)))
    for n, ch in (('no server', dict(server=None)), ('server 0.7', dict(server=('player', 0.7))), ('server 0.95', dict(server=('player', 0.95))),
                  ('server 0.99', dict(server=('player', 0.99))), ('no side', dict(side=None)), ('side 0.99 on all', dict(side=0.99, side_on=1.0)),
                  ('no near end', dict(near=None)), ('near end 0.99', dict(near=0.99)), ('missed 0%', dict(miss=0.0)), ('false 0%', dict(false=0.0)),
                  ('missed and false 0%', dict(miss=0.0, false=0.0)), ('missed and false 8%', dict(miss=0.08, false=0.08)),
                  ('skip 2%', dict(skip=0.02)), ('skip 40%', dict(skip=0.4)), ('no pause', dict(pause=False)), ('others say 0.81', dict(weak_over=4.0)),
                  ('no long pause at a skipped change', dict(walk=True, skip=0.4))):
        c.append(('what else matters', f'last 0.99, others 0.59, base but {n}', dict(dict(win=0.99, win_on='last', weak=0.59), **ch)))
    return c


# ---------------------------------------------------------------- run and tables
def summary(ms):
    ms = [m for m in ms if m]; T = lambda k: sum(m[k] for m in ms); r = lambda a, b: a / b if b else None
    bins = [[sum(m['bins'][i][j] for m in ms) for j in range(3)] for i in range(7)]
    s = dict(matches=len(ms), points=T('n'), right=r(T('ok'), T('n')), mean_pg=r(T('pg'), T('det')), sure=r(T('sure'), T('det')),
             sure_n=T('sure'), sure_wrong=T('sure') - T('sure_ok'), sure_right=r(T('sure_ok'), T('sure')), sure_old=r(T('sure_len'), T('sure')),
             psure=r(T('psure'), T('det')), psure_n=T('psure'), psure_wrong=T('psure') - T('psure_ok'), psure_right=r(T('psure_ok'), T('psure')),
             sure_bad_matches=sum(m['sure'] > m['sure_ok'] for m in ms), sure_matches=sum(m['sure'] > 0 for m in ms),
             long_right=r(T('long_ok'), T('nlong')), long_sure=r(T('long_sure'), T('nlong')), winners=r(T('win_ok'), T('games')),
             sets=r(T('sets_ok'), len(ms)), gate=r(T('pass'), len(ms)), secs=r(T('secs'), len(ms)), secs_max=max(m['secs'] for m in ms), bins=bins)
    passed = [m for m in ms if m['pass']]; s['gate_n'] = len(passed)
    s['gate_right'] = r(sum(m['shown_ok'] for m in passed), sum(m['shown'] for m in passed))      # of the points with a score, in the matches that pass
    x = np.array([m['ok'] - s['right'] * m['n'] for m in ms]); s['right_se'] = float(math.sqrt((x ** 2).sum()) / T('n'))
    if ms and 'ends' in ms[0]: s.update(ends_found=r(T('ends_ok'), T('ends')), ends_true=r(T('ends_ok'), T('ends_dec')), asked=r(T('asked'), len(ms)))
    gl = [g for m in ms for g in m.get('glist', [])]
    if gl:
        for name, i in (('gw', 0), ('gb', 2)):
            hi = [g for g in gl if g[i] >= SURE]; s[name] = [len(gl), sum(g[i] for g in gl) / len(gl), sum(g[i + 1] for g in gl) / len(gl),
                                                            len(hi), r(sum(g[i + 1] for g in hi), len(hi))]
    return s


def run(out, n=300, workers=2, seconds=540, dec=None, which='sweep', only=None, before=False, params=None):
    dec = os.path.abspath(dec or RULES.__file__); near_key = 'near' if before else 'near_team'
    done = json.load(open(out)) if os.path.exists(out) else {}
    todo = dict(sweep=lambda: cells(before), all=lambda: cells(before), safety=safety_cells, last=last_cells)[which]()
    if which == 'all': todo += safety_cells()
    todo = [c for c in todo if (not only or any(x in c[1] or x in c[0] for x in only.split(';'))) and c[1] not in done]
    t0 = time.time(); part_file = out + '.part'; step = 20 * workers; left = len(todo)
    with Pool(workers) as pool:
        for g, name, ch in todo:
            C = dict(BASE, **ch); C['P'] = dict(C['P'], **json.loads(params or '{}')); tag = [name, n, repr(C), dec]
            part = json.load(open(part_file)) if os.path.exists(part_file) else {}
            ms = part['rows'] if part.get('tag') == tag else []
            while len(ms) < n and time.time() - t0 < seconds:
                ms += json.loads(json.dumps(pool.map(run_match, [(k, C, dec, near_key) for k in range(len(ms), min(n, len(ms) + step))], chunksize=1)))
                json.dump(dict(tag=tag, rows=ms), open(part_file, 'w'))
            if len(ms) < n: print(f'{name}: {len(ms)} of {n} matches'); break
            s = summary(ms); left -= 1
            done[name] = dict(s, group=g, cell={k: v for k, v in ch.items()}); json.dump(done, open(out, 'w'), indent=0)
            print(f'{name:58s} right {pct(s["right"])} mean p {pct(s["mean_pg"])} sure {pct(s["sure"])}/{pct(s["sure_right"], 2)} '
                  f'winners {pct(s["winners"])} sets {pct(s["sets"])} {s["secs"]:.2f}s', flush=True)
    print('left:', left)


def pct(x, d=1): return '-' if x is None else f'{100 * x:.{d}f}'


def table(a, b=None):
    A = json.load(open(a)); B = json.load(open(b)) if b else None
    glist = [(n, s) for n, s in A.items() if 'gw' in s and s['gb'][1] > 0]
    names = list(A) + [n for n in (B or {}) if n not in A]; group = None; L = []
    for n in names:
        s = A.get(n); t = (B or {}).get(n); g = (s or t)['group']
        if g != group:
            group = g; L += ['', f'### {g}', '']
            if B is None: L += ['| cell | points right ± 1.96 se | mean p_games | sure points | right of sure (wrong) | a false point counted as right | matches with a wrong sure | point score sure | right of it (wrong) | 10% longest right | game winners right | all set scores right |', '|---|---|---|---|---|---|---|---|---|---|---|---|']
            else: L += ['| cell | points right: before → after | mean p_games | sure points | right of sure (wrong points) | game winners | all set scores |', '|---|---|---|---|---|---|---|']
        sr = lambda x: '-' if not x else f'{pct(x["sure_right"], 2)} ({x["sure_wrong"]})'
        if B is None:
            L.append(f'| {n} | {pct(s["right"])} ± {pct(1.96 * s["right_se"])} | {pct(s["mean_pg"])} | {pct(s["sure"])} | {sr(s)} | {pct(s.get("sure_old"), 2)} | {s["sure_bad_matches"]} of {s["sure_matches"]} | {pct(s.get("psure"))} | {pct(s.get("psure_right"), 2)} ({s.get("psure_wrong", "-")}) | {pct(s["long_right"])} | {pct(s["winners"])} | {pct(s["sets"])} |')
        else:
            f = lambda k: f'{pct(s[k]) if s else "-"} → {pct(t[k]) if t else "-"}'
            L.append(f'| {n} | {f("right")} | {f("mean_pg")} | {f("sure")} | {sr(s)} → {sr(t)} | {f("winners")} | {f("sets")} |')
    if glist and B is None:
        L += ['', '### The list of games: is each stated chance true?', '', '| cell | games | winner: mean p_winner / right | of p_winner >= 0.99: right | borders: mean p_borders / right | of p_borders >= 0.99: right |', '|---|---|---|---|---|---|']
        L += [f'| {n} | {s["gw"][0]} | {pct(s["gw"][1])} / {pct(s["gw"][2])} | {pct(s["gw"][4], 2)} of {s["gw"][3]} | {pct(s["gb"][1])} / {pct(s["gb"][2])} | {pct(s["gb"][4], 2)} of {s["gb"][3]} |' for n, s in glist]
    print('\n'.join(L))


if __name__ == '__main__':
    kw = dict(a.split('=', 1) for a in sys.argv[1:] if '=' in a); pos = [a for a in sys.argv[1:] if '=' not in a]
    if pos[:1] == ['run'] and pos[2:] in ([], ['before']):
        run(pos[1], int(kw.get('n', 300)), int(kw.get('workers', 2)), float(kw.get('seconds', 540)), kw.get('decoder'), kw.get('set', 'sweep'), kw.get('only'), 'before' in pos, kw.get('params'))
    elif pos[:1] == ['table'] and len(pos) in (2, 3): table(*pos[1:])
    else: sys.exit(__doc__)
