"""How good must each kind of evidence be for a running score that is right? Random matches, noisy evidence, decode.

usage: simulate.py [matches=2000] [workers=14] [out=<report tables .md>] [only=<cell name part>]
       simulate.py quick          (a small run: 60 matches a cell, to see that it works)

The run is fixed by its seed: the same command gives the same tables. Each match is played under the rules of
decode.py with a serving team that wins 55 to 65 percent of its points (and a small difference in strength between
the teams). Its evidence is then made noisy at the error rates of one cell, and decode.py decodes it. The same
matches (the same seeds) are used in every cell, so two cells differ only by the evidence.

The truth here is made by its own code (Match below), not by decode.py's tables: the two must agree on who serves,
from which side and from which end, or the tests and the tables show it.
"""
import math, os, sys, time, json
import numpy as np
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decode as D

SEED = 20261220

# ---------------------------------------------------------------- a match, played point by point
class Match:
    """The score and the serve of a match under the rules, independent of decode.py's tables."""

    def __init__(self, mode, t=0, pa=0, pb=0, near=0, tb_to=7, n_sets=None, order_break=0.0, super_tb=False):
        self.mode, self.tb_to, self.n_sets = mode, tb_to, n_sets     # n_sets: play just so many sets, whoever wins them
        self.order_break = order_break                     # the chance, after each game, that a team serves out of turn from now on
        self.super_tb = super_tb                           # the third set is one tie-break to 10 points
        self.si = 0; self.ga = self.gb = 0; self.a = self.b = 0; self.tb = False
        self.cfg = (t, pa, pb); self.near = near            # near: the team at the near end now
        self.sets = []; self.won = [0, 0]; self.event = 'start'; self.over = False; self.skipped = False

    def order(self):
        t, pa, pb = self.cfg
        A = [pa, 1 - pa]; B = [2 + pb, 2 + (1 - pb)]
        return [A[0], B[0], A[1], B[1]] if t == 0 else [B[0], A[0], B[1], A[1]]

    def before(self):
        """What is true before the next point."""
        k = self.a + self.b
        pos = ((k + 1) // 2) % 4 if self.tb else (self.ga + self.gb) % 4
        server = self.order()[pos]; steam = server // 2
        kind = 's' if self.tb and self.super_tb and self.si == 2 else 't' if self.tb else 'g'
        a, b = (D.tb_canon(self.a, self.b) if self.tb else D.game_canon(self.a, self.b, self.mode))
        sa, sb = (self.a, self.b) if steam == 0 else (self.b, self.a)
        return dict(state=(self.si, self.ga, self.gb, kind, a, b), server=server, steam=steam, side=k % 2,
                    near=int(self.near == steam), call=D.call_label(sa, sb, kind), event=self.event, skipped=self.skipped)

    def point(self, w, rng=None, pcont=0.8, keep_order=0.7, third_after_2_0=False, end_skip=0.0, end_late=None):
        """Team w wins the next point. -> the game winner if a game ended, else None. end_skip: the chance that the
        players skip a change of ends that is due; end_late: that they change where none is due (None: the same chance)."""
        end_late = end_skip if end_late is None else end_late
        flips = lambda p: bool(p) and rng is not None and rng.random() < p
        self.skipped = False                               # a change of ends was due before the next point and nobody walked
        if w == 0: self.a += 1
        else: self.b += 1
        k = self.a + self.b
        big = self.tb and self.super_tb and self.si == 2
        won = D.tb_over(self.a, self.b, 10 if big else self.tb_to) if self.tb else D.game_over(self.a, self.b, self.mode)
        if won is None:
            if self.tb and k % 6 == 0:
                self.skipped = flips(end_skip)
                if not self.skipped: self.near ^= 1
                self.event = 'ends'
            else: self.event = 'in_game'
            return None
        self.a = self.b = 0
        if won == 0: self.ga += 1
        else: self.gb += 1
        g = self.ga + self.gb
        if flips(self.order_break): t, pa, pb = self.cfg; self.cfg = (t, pa ^ 1, pb) if rng.random() < 0.5 else (t, pa, pb ^ 1)
        if (self.ga, self.gb) == (6, 6):
            if flips(end_late): self.near ^= 1
            self.tb = True; self.event = 'new_game'; return won
        sw = won if big else D.set_over(self.ga, self.gb)
        if sw is None:
            if g % 2 == 1: self.near ^= 1; self.event = 'ends'
            else: self.event = 'new_game'
            if flips(end_skip if g % 2 == 1 else end_late): self.near ^= 1; self.skipped = g % 2 == 1
            return won
        # the set is over
        if g % 2 == 1: self.near ^= 1
        if flips(end_skip if g % 2 == 1 else end_late): self.near ^= 1
        self.sets.append((self.ga, self.gb)); self.won[sw] += 1
        n = len(self.sets)
        if (n == self.n_sets if self.n_sets else n == 3 or (max(self.won) == 2 and not (n == 2 and third_after_2_0))): self.over = True
        t, pa, pb = self.cfg
        nt = t ^ (g % 2)
        if rng is not None:
            if rng.random() > pcont: nt ^= 1
            if rng.random() > keep_order: pa ^= 1
            if rng.random() > keep_order: pb ^= 1
        self.cfg = (nt, pa, pb)
        self.si += 1; self.ga = self.gb = 0; self.tb = self.super_tb and self.si == 2; self.event = 'set'
        return won


def play(rng, mode, end_skip=0.0, end_late=None, order_break=0.0, super_tb=False):
    """A random match. -> (list of real points: dict(before..., winner), final set scores)."""
    m = Match(mode, t=int(rng.integers(2)), pa=int(rng.integers(2)), pb=int(rng.integers(2)), near=int(rng.integers(2)), order_break=order_break, super_tb=super_tb)
    ps = rng.uniform(0.55, 0.65); d = rng.uniform(-0.06, 0.06)      # serve advantage; team A a little stronger or weaker
    third = rng.random() < 0.15 or super_tb                                      # a friendly third set after 2-0
    pts = []
    while not m.over:
        bf = m.before()
        p_a = (ps if bf['steam'] == 0 else 1 - ps) + d
        w = 0 if rng.random() < p_a else 1
        bf['winner'] = w
        m.point(w, rng, third_after_2_0=third, end_skip=end_skip, end_late=end_late)
        pts.append(bf)
    return pts, m.sets


# ---------------------------------------------------------------- noisy evidence
# Base cell uses 0% heard score calls because a first try on a real film found no usable calls.
BASE = dict(win=0.8, overconf=1.0, miss=0.01, false=0.01, side=0.95, server=('player', 0.95), near=0.95,
            calls=0.0, call_wrong=0.05, pause=True, film_stop=0.2, end_skip=0.0)
PAUSE_SIM = {'in_game': (20, 0.45), 'new_game': (35, 0.45), 'ends': (85, 0.45), 'set': (160, 0.45), 'start': (20, 0.45)}
GAME_CALLS = sorted({D.call_label(a, b, 'g') for a in range(5) for b in range(5) if max(a, b) <= 3 or min(a, b) >= 3})
TB_CALLS = [f'{a}-{b}' for a in range(8) for b in range(8)]


def noisy_win(rng, w, q, overconf):
    """Winner evidence right with chance c around q (calibrated: p = c), or with its logit times `overconf`."""
    half = 0.9 * min(q - 0.5, 1 - q)
    c = q + rng.uniform(-half, half)
    says = w if rng.random() < c else 1 - w
    rep = c
    if overconf != 1.0:
        rep = 1 / (1 + math.exp(-overconf * math.log(c / (1 - c)))); rep = min(rep, 0.999)
    return rep if says == 0 else 1 - rep


def observe(rng, truth, C):
    """-> (detected points for decode.py, the truth label of each: ('real', j) or ('false', None))."""
    obs, lab = [], []
    t = 0.0; prev_end = 0.0

    def serve_obs(o, server, side, near):
        kind = C['server'][0] if C['server'] else None
        if kind == 'player':
            q = C['server'][1]
            seen = server if rng.random() < q else int(rng.choice([x for x in range(4) if x != server]))
            o['server'] = [q if x == seen else (1 - q) / 3 for x in range(4)]
        elif kind == 'team':
            q = C['server'][1]; tm = server // 2
            seen = tm if rng.random() < q else 1 - tm
            o['server_team'] = q if seen == 0 else 1 - q
        if C['side']:
            q = C['side']; seen = side if rng.random() < q else 1 - side
            o['side'] = q if seen == 0 else 1 - q
        if C['near']:
            q = C['near']; seen = near if rng.random() < q else 1 - near
            o['near'] = q if seen == 1 else 1 - q

    for j, tp in enumerate(truth):
        med, sg = PAUSE_SIM[tp['event']]
        pz = float(rng.lognormal(math.log(med), sg)) if j else 5.0
        start = prev_end + pz; dur = float(rng.lognormal(math.log(8.0), 0.5))
        if rng.random() < C['false']:
            fs = prev_end + pz * rng.uniform(0.3, 0.75)
            fe = min(start - 0.5, fs + rng.uniform(1.0, 4.0))
            if fe <= fs: fe = fs + 0.5
            o = dict(start=fs, end=fe)
            if rng.random() < 0.6: serve_obs(o, tp['server'], tp['side'], tp['near'])      # a let or a second serve
            else: serve_obs(o, int(rng.integers(4)), int(rng.integers(2)), int(rng.integers(2)))  # a warm-up feed
            if C['win']: o['win'] = noisy_win(rng, int(rng.integers(2)), C['win'], C['overconf'])
            if not C['pause']: o['pause'] = 0
            obs.append(o); lab.append(('false', None))
        if rng.random() >= C['miss']:
            o = dict(start=start, end=start + dur)
            serve_obs(o, tp['server'], tp['side'], tp['near'])
            if C['win']: o['win'] = noisy_win(rng, tp['winner'], C['win'], C['overconf'])
            if C['calls'] and rng.random() < C['calls']:
                call = tp['call']
                if rng.random() < C['call_wrong']:
                    pool = TB_CALLS if tp['state'][3] == 't' else GAME_CALLS
                    call = str(rng.choice([x for x in pool if x != call]))
                o['call'] = call
            if not C['pause']: o['pause'] = 0
            obs.append(o); lab.append(('real', j))
        prev_end = start + dur
    return obs, lab


# ---------------------------------------------------------------- one match: play, observe, decode, compare
def games_of(seq, mode):
    """[(state, winner)] of real points in order -> [(set, game number, winner)] of the games they finish."""
    out = []
    for st, w in seq:
        if st[0] == 'over': continue
        si, ga, gb, kind, a, b = st
        na, nb = a + (w == 0), b + (w == 1)
        won = D.tb_over(na, nb) if kind == 't' else D.game_over(na, nb, mode)
        if won is not None: out.append((si, ga + gb, won))
    return out


def run_match(args):
    k, C, mode, anchored, params, variant_known = args
    rt = np.random.default_rng([SEED, k, 0 if mode == 'adv' else 1])               # the match: same in every cell
    truth, final = play(rt, mode, end_skip=C.get('end_skip', 0.0))
    ro = np.random.default_rng([SEED, k, 0 if mode == 'adv' else 1, C['_id']])     # the evidence: one stream a cell
    if rt.random() < C['film_stop']:
        n = len(truth); truth = truth[:max(8, int(n * rt.uniform(0.3, 1.0)))]
    obs, lab = observe(ro, truth, C)
    t0 = time.time()
    res = D.decode(obs, final if anchored else None, mode if variant_known else None, params)
    if C.get('recheck'):
        # a second look (a person, or a better reader) at the least sure points, then decode again
        rk = int(math.ceil(C['recheck'] * len(obs)))
        for i in np.argsort([p['p_winner'] for p in res['points']], kind='stable')[:rk]:
            kind, j = lab[i]
            if kind == 'real':
                obs[i]['real'] = 0.99; obs[i]['win'] = noisy_win(ro, truth[j]['winner'], 0.99, 1.0)
            else:
                obs[i]['real'] = 0.01; obs[i].pop('win', None)
        res = D.decode(obs, final if anchored else None, mode if variant_known else None, params)
    dt = time.time() - t0
    pts = res['points']
    m = dict(n_det=len(obs), n_real=0, win_ok=0, score_ok=0, both_ok=0, n_false=0, false_ok=0, ev_ok=0, gs_ok=0, gsure=0, gsure_ok=0,
             sure=0, sure_ok=0, right=0, secs=dt, match_p=res['match_p'], gate=res['gate']['pass'],
             mp99=res['match_p'] >= 0.99, variant_ok=res['variant'] == mode, conflict=bool(res.get('anchor_conflict')))
    cal = []
    last_real = -1
    for i, (p, (kind, j)) in enumerate(zip(pts, lab)):
        if kind == 'real':
            tp = truth[j]; last_real = j
            m['n_real'] += 1
            wo = (not p['false']) and p['winner'] == D.TEAMS[tp['winner']]
            so = (not p['false']) and p['state'] == tp['state']
            m['win_ok'] += wo; m['score_ok'] += so; m['both_ok'] += wo and so; ok = wo and so
            go = (not p['false']) and p['state'][:3] == tp['state'][:3]; m['gs_ok'] += go
            if p['p_games'] >= 0.99: m['gsure'] += 1; m['gsure_ok'] += go
            if 'win' in obs[i]: m['ev_ok'] += (obs[i]['win'] > 0.5) == (tp['winner'] == 0)
        else:
            m['n_false'] += 1; ok = p['false']; m['false_ok'] += ok
        m['right'] += ok
        if p['p_right'] >= 0.99: m['sure'] += 1; m['sure_ok'] += ok
        cal.append((p['p_right'], ok))
    # games: the truth up to the last detected real point, the decode up to its last point
    tseq = [(tp['state'], tp['winner']) for tp in truth[:last_real + 1]]
    dseq = []
    for p in pts:
        for st, w in p['missing_states']: dseq.append((st, w))
        if not p['false']: dseq.append((p['state'], 0 if p['winner'] == 'A' else 1))
    m['games_ok'] = games_of(tseq, mode) == games_of(dseq, res['variant'])
    m['all_ok'] = m['right'] == len(pts)
    m['acc'] = m['right'] / max(1, len(pts)); m['m99'] = m['acc'] >= 0.99; m['expected'] = res['expected_right']
    m['cal'] = cal
    return m


# ---------------------------------------------------------------- the grid of cells
def cells():
    """-> list of (group, name, changes to BASE). The base cell has 0% heard score calls."""
    out = [('base', 'base', {})]
    for q in (0.6, 0.7, 0.9, 0.95): out.append(('winner', f'winner {q:.2f}', dict(win=q)))
    for q in (0.6, 0.7, 0.8, 0.9, 0.95): out.append(('winner over-confident', f'winner {q:.2f} over-confident', dict(win=q, overconf=3.0)))
    out.append(('winner', 'no winner evidence', dict(win=None)))
    for r in (0.0, 0.03, 0.05): out.append(('missed and false', f'missed and false {r * 100:.0f}%', dict(miss=r, false=r)))
    for r in (0.03, 0.05): out.append(('missed or false alone', f'missed {r * 100:.0f}%, false 1%', dict(miss=r)))
    for r in (0.03, 0.05): out.append(('missed or false alone', f'missed 1%, false {r * 100:.0f}%', dict(false=r)))
    for q in (0.9, 0.99): out.append(('serve side', f'side {q:.2f}', dict(side=q)))
    out.append(('serve side', 'no side', dict(side=None)))
    for q in (0.9, 0.99): out.append(('server', f'server player {q:.2f}', dict(server=('player', q))))
    for q in (0.9, 0.95, 0.99): out.append(('server', f'server team only {q:.2f}', dict(server=('team', q))))
    out.append(('server', 'no server', dict(server=None)))
    for r in (0.1, 0.3, 0.6): out.append(('score calls', f'calls {r * 100:.0f}%', dict(calls=r)))
    for q in (0.9, 0.99): out.append(('end and pause', f'court end {q:.2f}', dict(near=q)))
    out.append(('end and pause', 'no court end', dict(near=None)))
    out.append(('end and pause', 'players skip 10% of end changes', dict(end_skip=0.10)))
    out.append(('end and pause', 'no pause', dict(pause=False)))
    out.append(('end and pause', 'no court end, no pause, no side, team only', dict(near=None, pause=False, side=None, server=('team', 0.95))))
    for r in (0.05, 0.10): out.append(('second look', f'second look at the {r * 100:.0f}% least sure points', dict(recheck=r)))
    # recipes for the 99% question (0% calls first, then with calls or a second look)
    out.append(('recipes', 'winner 0.98', dict(win=0.98)))
    out.append(('recipes', 'winner 0.99', dict(win=0.99)))
    out.append(('recipes', 'winner 0.90, side 0.99, server 0.99, no missed or false', dict(win=0.9, side=0.99, server=('player', 0.99), miss=0, false=0)))
    out.append(('recipes', 'winner 0.95, side 0.99, server 0.99, no missed or false', dict(win=0.95, side=0.99, server=('player', 0.99), miss=0, false=0)))
    out.append(('recipes', 'winner 0.98, side 0.99, server 0.99, no missed or false', dict(win=0.98, side=0.99, server=('player', 0.99), miss=0, false=0)))
    out.append(('recipes', 'winner 0.95, side 0.99, server 0.99, calls 30%', dict(win=0.95, side=0.99, server=('player', 0.99), calls=0.3)))
    out.append(('recipes', 'winner 0.95, calls 60%, side 0.99, server 0.99, no missed or false', dict(win=0.95, calls=0.6, side=0.99, server=('player', 0.99), miss=0, false=0)))
    out.append(('second look', 'winner 0.90, second look at 10%', dict(win=0.9, recheck=0.10)))
    out.append(('second look', 'winner 0.95, second look at 5%', dict(win=0.95, recheck=0.05)))
    out.append(('second look', 'winner 0.95, calls 30%, second look at 5%', dict(win=0.95, calls=0.3, recheck=0.05)))
    for i, (g, n, ch) in enumerate(out):
        C = dict(BASE, **ch); C['_id'] = i + 1
        out[i] = (g, n, C)
    return out


HALF = ('end and pause', 'missed or false alone', 'second look')  # ablation / follow-up groups run on half the matches
STEPS = [                          # one step of quality down and up from the base (calls=0%), for the ranking
    ('winner evidence', 'winner 0.70', 'winner 0.90'),
    ('missed and false points', 'missed and false 3%', 'missed and false 0%'),
    ('serve side', 'side 0.90', 'side 0.99'),
    ('server identity (4-player)', 'server player 0.90', 'server player 0.99'),
    ('server team-only -> 4-player (0.95)', 'server team only 0.95', 'base'),
    ('court end (near/far)', 'court end 0.90', 'court end 0.99'),
    ('heard score calls (0% -> 10%)', 'base', 'calls 10%'),
    ('heard score calls (0% -> 30%)', 'base', 'calls 30%'),
    ('pause timing', 'no pause', 'base'),
]


def summarize(ms):
    """-> dict of shares with counts and 95% intervals (points: by match clusters; matches: Wilson)."""
    def ratio(num, den):
        x = np.array([m[num] for m in ms], float); n = np.array([m[den] for m in ms], float)
        N = n.sum(); p = x.sum() / N if N else float('nan')
        se = math.sqrt(((x - p * n) ** 2).sum()) / N if N else float('nan')
        return dict(p=p, lo=max(0.0, p - 1.96 * se), hi=min(1.0, p + 1.96 * se), num=int(x.sum()), den=int(N))

    def share(key):
        k = sum(1 for m in ms if m[key]); n = len(ms); z = 1.96
        p = k / n; c = (p + z * z / (2 * n)) / (1 + z * z / n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        return dict(p=p, lo=c - h, hi=c + h, num=k, den=n)
    s = dict(evidence=ratio('ev_ok', 'n_real'), winner=ratio('win_ok', 'n_real'), score=ratio('score_ok', 'n_real'),
             both=ratio('both_ok', 'n_real'), false=ratio('false_ok', 'n_false'), sure_share=ratio('sure', 'n_det'),
             sure_right=ratio('sure_ok', 'sure'), games=share('games_ok'), allp=share('all_ok'), gate=share('gate'),
             mp99=share('mp99'), m99=share('m99'), games_score=ratio('gs_ok', 'n_real'), gsure_share=ratio('gsure', 'n_real'),
             gsure_right=ratio('gsure_ok', 'gsure'), variant=share('variant_ok'), conflict=share('conflict'))
    passed = [m for m in ms if m['gate']]
    if passed:
        k = sum(1 for m in passed if m['m99']); n = len(passed); p = k / n; z = 1.96
        c = (p + z * z / (2 * n)) / (1 + z * z / n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        s['gate_right'] = dict(p=p, lo=c - h, hi=c + h, num=k, den=n)
        kg = sum(1 for m in passed if m['games_ok']); s['gate_games'] = dict(p=kg / n, num=kg, den=n)
        pr_num = sum(m['right'] for m in passed); pr_den = sum(m['n_det'] for m in passed)
        s['gate_pts'] = dict(p=pr_num / pr_den if pr_den else float('nan'), num=pr_num, den=pr_den)
        s['gate_acc'] = float(np.mean([m['acc'] for m in passed]))
    else:
        s['gate_right'] = s['gate_games'] = s['gate_pts'] = dict(p=float('nan'), num=0, den=0, lo=float('nan'), hi=float('nan'))
        s['gate_acc'] = float('nan')
    strict = [m for m in ms if m['mp99']]
    if strict:
        ka = sum(1 for m in strict if m['all_ok']); n = len(strict)
        s['mp99_all'] = dict(p=ka / n, num=ka, den=n)
    else:
        s['mp99_all'] = dict(p=float('nan'), num=0, den=0)
    s['secs'] = float(np.mean([m['secs'] for m in ms])); s['secs_max'] = float(np.max([m['secs'] for m in ms]))
    edges = [0, 0.5, 0.8, 0.9, 0.95, 0.99, 0.999, 1.01]
    cal = [(p, ok) for m in ms for p, ok in m['cal']]
    bins = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = [(p, ok) for p, ok in cal if lo <= p < hi]
        if sel: bins.append((lo, min(hi, 1.0), len(sel), float(np.mean([p for p, _ in sel])), float(np.mean([ok for _, ok in sel]))))
    s['calibration'] = bins
    return s


def run(n, workers, out, only=None, params=None):
    params = params or {}
    plan = []
    for g, name, C in cells():
        if only and only not in name and only not in g: continue
        k = n if g not in HALF else max(1, n // 2)
        for mode in ('golden', 'adv'):
            for anchored in (True, False):
                plan.append((g, name, C, mode, anchored, k))
    results = {}
    t0 = time.time()
    with Pool(workers) as pool:
        for idx, (g, name, C, mode, anchored, nm) in enumerate(plan):
            # Fixed chunksize so each worker repeatedly handles the same match seeds and reuses cached Space/neutral_logz
            cs = max(1, (nm + workers - 1) // workers)
            ms = pool.map(run_match, [(k, C, mode, anchored, params, True) for k in range(nm)], chunksize=cs)
            s = summarize(ms); results[(g, name, mode, anchored)] = s
            print(f'[{time.time() - t0:7.0f}s] {idx + 1}/{len(plan)} {name} | {mode} | anchor {"yes" if anchored else "no"} | '
                  f'win {s["winner"]["p"]:.4f} run {s["score"]["p"]:.4f} both {s["both"]["p"]:.4f} games {s["games"]["p"]:.3f} '
                  f'sure {s["sure_share"]["p"]:.3f}/{s["sure_right"]["p"]:.4f} gate {s["gate"]["p"]:.3f}/{s["gate_pts"]["p"]:.4f} '
                  f'{s["secs"]:.2f}s', flush=True)
            if (idx + 1) % 24 == 0:
                write_tables(results, {}, n, out, time.time() - t0)
        extra = {} if only else extras(pool, n, params)
    write_tables(results, extra, n, out, time.time() - t0)
    return results


def extras(pool, n, params):
    """Two more questions: the rule at 40-40 chosen by the evidence, and the decoder that sets its own trust in
    over-confident winner evidence."""
    out = {}
    m2 = min(n, max(200, n // 4))
    C = dict(BASE); C['_id'] = 900
    for mode in ('golden', 'adv'):
        for anchored in (True, False):
            ms = pool.map(run_match, [(k, C, mode, anchored, params, False) for k in range(m2)])
            out[('variant unknown', mode, anchored)] = summarize(ms)
            print('variant unknown', mode, anchored, out[('variant unknown', mode, anchored)]['variant']['p'], flush=True)
    for q in (0.7, 0.8, 0.9):
        C = dict(BASE, win=q, overconf=3.0); C['_id'] = 910 + int(q * 100)
        for anchored in (True, False):
            ms = pool.map(run_match, [(k, C, 'golden', anchored, dict(params, calibrate=True), True) for k in range(m2)])
            out[('calibrate', q, anchored)] = summarize(ms)
            print('calibrate', q, anchored, out[('calibrate', q, anchored)]['both']['p'], flush=True)
    return out


def pct(x, d=1):
    return '-' if x is None or (isinstance(x, float) and math.isnan(x)) else f'{x * 100:.{d}f}'


def iv(s, d=2):
    return f'{pct(s["p"], d)} [{pct(s["lo"], d)}-{pct(s["hi"], d)}]'


def write_tables(R, X, n, out, secs):
    L = [f'<!-- made by scripts/score/simulate.py: {n} matches a cell (half in some groups), seed {SEED}, '
         f'{secs / 60:.0f} minutes -->', '']
    order = []
    for (g, name, mode, anc) in R:
        if (g, name) not in order: order.append((g, name))
    # the ranking
    L.append('### Ranking: the change from one step of quality, from the base cell')
    L.append('')
    L.append('"Winner+score": the share of detected real points with both the right winner and the right running score. '
             '"Running score": the share with the right running score before the point. "Matches 99%": matches with 99% '
             'or more of their detected points right. Base cell: winner 0.80, missed and false 1%, side 0.95, '
             '4-player server 0.95, court end 0.95, heard score calls 0%, pauses on.')
    L.append('')
    for mode in ('golden', 'adv'):
        for anc in (True, False):
            b = R.get(('base', 'base', mode, anc))
            if not b: continue
            rows = []
            for fac, down, up in STEPS:
                g = next((g for g, nm in order if nm == up), None); gd = next((g for g, nm in order if nm == down), None)
                su, sd = R.get((g, up, mode, anc)), R.get((gd, down, mode, anc))
                if not su or not sd: continue
                gain = su['both']['p'] - (sd['both']['p'] if up == 'base' else b['both']['p'])
                rows.append((gain, fac, down, up, sd, su))
            rows.sort(key=lambda r: -r[0])
            L.append(f'**{"Golden point" if mode == "golden" else "Advantage"}, {"with" if anc else "without"} the final score** '
                     f'(base: running score {pct(b["score"]["p"], 2)}%, winner+score {pct(b["both"]["p"], 2)}%, matches 99% {pct(b["m99"]["p"])}%)')
            L.append('')
            L.append('| evidence | lower step | winner+score lower | higher step | winner+score higher | change from base (down / up, pp) | matches 99% lower / higher |')
            L.append('|---|---|---|---|---|---|---|')
            for gain, fac, dn, upn, sd, su in rows:
                dn_d = '-' if dn == 'base' else f'{(sd["both"]["p"] - b["both"]["p"]) * 100:+.2f}'
                up_d = '-' if upn == 'base' else f'{(su["both"]["p"] - b["both"]["p"]) * 100:+.2f}'
                L.append(f'| {fac} | {dn} | {pct(sd["both"]["p"], 2)} | {upn} | {pct(su["both"]["p"], 2)} | {dn_d} / {up_d} '
                         f'| {pct(sd["m99"]["p"])} / {pct(su["m99"]["p"])} |')
            L.append('')
    for mode in ('golden', 'adv'):
        L.append(f'### All cells, 40-40 rule: {"golden point" if mode == "golden" else "advantage"}')
        L.append('')
        L.append('"Evidence": share of real points where raw winner evidence names the right team. "Winner": right winner. '
                 '"Running score": right score before the point [95% CI, match-clustered]. "Winner+score": both right [95% CI]. '
                 '"Games": matches with every game right (count). "m99": matches with >=99% of detected points right. '
                 '"Sure pts": share of detected points with p_right >= 0.99 / share right (wrong count). '
                 '"Gate": share of matches passing expected_right >= 0.99 / pooled point accuracy on passing matches / '
                 'share of passing matches with >=99% right (count). "Strict 99%": matches with match_p >= 0.99 / all-right count.')
        L.append('')
        L.append('| cell | final | raw | winner | running score | winner+score | games | m99 | sure pts: share / right | gate: pass / pts ok / m99 (cnt) | strict match_p>=0.99 |')
        L.append('|---|---|---|---|---|---|---|---|---|---|---|')
        for g, name in order:
            for anc in (True, False):
                s = R.get((g, name, mode, anc))
                if s is None: continue
                ev = '-' if 'no winner' in name else pct(s['evidence']['p'])
                mp_str = f'{pct(s["mp99"]["p"])} ({s["mp99_all"]["num"]}/{s["mp99_all"]["den"]})' if s['mp99']['num'] else '0.0'
                L.append(f'| {name} | {"yes" if anc else "no"} | {ev} | {pct(s["winner"]["p"], 2)} | {iv(s["score"])} | {iv(s["both"])} '
                         f'| {pct(s["games"]["p"])} ({s["games"]["num"]}/{s["games"]["den"]}) | {pct(s["m99"]["p"])} '
                         f'| {pct(s["sure_share"]["p"])} / {pct(s["sure_right"]["p"], 2)} ({s["sure_right"]["den"] - s["sure_right"]["num"]}) '
                         f'| {pct(s["gate"]["p"])} / {pct(s["gate_pts"]["p"], 2)} / {pct(s["gate_right"]["p"])} ({s["gate_right"]["num"]}/{s["gate_right"]["den"]}) '
                         f'| {mp_str} |')
        L.append('')
    L.append('### Game score only (set and games, ignoring intra-game points; golden point, with final score)')
    L.append('')
    L.append('| cell | game score right | sure game-score pts (p_games >= 0.99): share / right |')
    L.append('|---|---|---|')
    for g, name in order:
        s = R.get((g, name, 'golden', True))
        if s is None: continue
        L.append(f'| {name} | {iv(s["games_score"])} | {pct(s["gsure_share"]["p"])} / {pct(s["gsure_right"]["p"], 2)} |')
    L.append('')
    for anc in (True, False):
        L.append(f'### Calibration of p_right (base cell, golden point, {"with" if anc else "without"} the final score)')
        L.append('')
        L.append('| p_right from | to | points | mean p_right | share right |')
        L.append('|---|---|---|---|---|')
        s = R.get(('base', 'base', 'golden', anc))
        if s:
            for lo, hi, k, mp, ok in s['calibration']: L.append(f'| {lo} | {hi} | {k} | {mp:.4f} | {ok:.4f} |')
        L.append('')
    L.append('### The rule at 40-40 chosen by the evidence (base evidence)')
    L.append('')
    L.append('| true rule | final score | matches | rule right | score right |')
    L.append('|---|---|---|---|---|')
    for (k, mode, anc), s in X.items():
        if k != 'variant unknown': continue
        L.append(f'| {mode} | {"yes" if anc else "no"} | {s["variant"]["den"]} | {pct(s["variant"]["p"])} | {iv(s["both"])} |')
    L.append('')
    L.append('### Over-confident winner evidence (logit times 3): the decoder sets its own trust (golden point)')
    L.append('')
    L.append('| winner evidence right | final score | matches | score right | sure: share / right | gate: pass / 99% right |')
    L.append('|---|---|---|---|---|---|')
    for (k, q, anc), s in X.items():
        if k != 'calibrate': continue
        L.append(f'| {q} | {"yes" if anc else "no"} | {s["games"]["den"]} | {iv(s["both"])} '
                 f'| {pct(s["sure_share"]["p"])} / {pct(s["sure_right"]["p"], 2)} | {pct(s["gate"]["p"])} / {pct(s["gate_right"]["p"])} |')
    L.append('')
    L.append(f'Decode time: {np.mean([s["secs"] for s in R.values()]):.2f} s a match on average (with a second look: two '
             f'decodes); the slowest match {max(s["secs_max"] for s in R.values()):.1f} s.')
    open(out, 'w').write('\n'.join(L) + '\n')
    json.dump({f'{g}|{nm}|{md}|{an}': s for (g, nm, md, an), s in R.items()}, open(out.replace('.md', '.json'), 'w'), default=str)
    print('tables:', out)


if __name__ == '__main__':
    args = dict(a.split('=', 1) for a in sys.argv[1:] if '=' in a)
    pos = [a for a in sys.argv[1:] if '=' not in a]
    if pos and pos[0] == 'quick': n = 60
    else: n = int(pos[0]) if pos else int(args.get('matches', 2000))
    workers = int(args.get('workers', 15))
    out = args.get('out', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sim_tables.md'))
    run(n, workers, out, args.get('only'))
