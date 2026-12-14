"""The score of every point, counted backwards from what is sure: who serves, and the set scores a player typed.

usage: score_engine.py <out.json> "<sets as pair0-pair1, e.g. 3-6 2-6 1-6 0-6>" <points-*.json ...>   [TRUTH=<points.json>]

A reader (a person, frames, one day a detector) gives each point a winner and how sure it is. It is wrong for
about 3 points in 10. This file does not trust a winner by itself. It takes, for each set, the one way to give
every point a winner that
  - ends each game on its last point (a new server is a new game), by one of the rules friends play
    (two clear, a deciding point at 40-40, a deciding point at the third deuce),
  - gives each pair the games of the typed set score, the set's winner the last game,
  - and agrees with the reader as much as it can (the product of the reader's confidences is the largest).
Where no way fits, a game may hold one point the reader did not see (a quick point with no rally), at a price.

The side of the serve is a second witness of the count, and it does not depend on who won. The first point of a
game is served from the right, and the side changes with each point. So a point with "side" ("R" or "L") must
stand at an even or an odd place of its game. Two serves in a row from one side mean a point between them that
the reader did not see, and the unseen point goes there. A side that does not fit costs SIDE.
SIDES=<points files, with commas>: rows that only lend their "side" to a point of the log that has none (a person
who corrects the winners does not write the sides again).

A tie-break (4 December 2026, the film of that day went to 6-6): a set typed 7-6 or 6-7 ends in one, after its 12
games, counted to TB_TO points (7), two clear; a set typed with "tb" ("0-1tb") is only a tie-break, to TB_SUPER (10).
In a tie-break the server changes after the first point and then every two, so the server cannot mark its start or
its end: each point must carry "set" (its set number, from the key: a handshake, a break, a change of ends), and the
points of the set after its 12th game are the tie-break. The side rule is the same as in a game (R, then L, R, ...).

Each row has "game_margin": how much more (log units) the cheapest count costs that gives its game to the other
pair (null: no count does). A weak reader still fits the typed score, and the margin says which games rest on it:
on match2 the readers' games of set 3 had 1.5 to 7.8 and were all right; with winner.py as the reader, the two wrong
games had 0.16 and 0.5 (README, "Who won the point, with no person"). honest.py shows a game only from log(19) up.

Two free structural locks check the game sequence of each set without needing a vision model:
  - End-swap lock (END_SWAP): pairs switch ends after every odd total game (1, 3, 5, ...) in a set. When points or
    games carry "near_pair", impossible transitions (same end after an odd game total, or an end switch after an even
    game total) and mixed near_pair inside one regular game each cost END_SWAP so missed or merged games surface.
  - Four-player serve rotation (SERVE_ROT): within a set, regular-game servers cycle in a fixed four-player order
    repeating every four games (g % 4). Each game that disagrees with the best-fitting four-player cycle costs
    SERVE_ROT, so a single misread server is tolerated while missed or shifted games surface clearly.
"""
import sys, os, re, json, math, itertools

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_calls

out, final = sys.argv[1], sys.argv[2]; files = sys.argv[3:]
S = os.environ.get('HL_HOME') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MT = json.load(open(os.environ.get('HL_MATCH') or f'{S}/match/match.json'))
team_of = {MT['names'][k]: MT['team'][k] for k in MT['names']}
PAIR = [MT.get('team_a') or MT['pair_a'], MT.get('team_b') or MT['pair_b']]
MISS = float(os.environ.get('MISS', 2.5))        # the price (in log units) of one point the reader did not see
ODD = {'adv': 0.0, 'golden': 0.7, 'star': 0.7}   # the price of a rule at 40-40 that is not the usual one
SIDE = float(os.environ.get('SIDE', 3.0))        # the price of one serve from the wrong side for its place in the game
END_SWAP = float(os.environ.get('END_SWAP', 3.0))   # the price of an impossible end-swap transition between games
SERVE_ROT = float(os.environ.get('SERVE_ROT', 3.0)) # the price of a game whose server breaks the 4-player rotation
POINT_CALL = float(os.environ.get('POINT_CALL', 2.6)) # the price of disagreeing with a dual-pass spoken point score call
GAME_CALL = float(os.environ.get('GAME_CALL', 3.5))   # the price of disagreeing with a checksum-verified spoken game score call
TB_TO = int(os.environ.get('TB_TO', 7))           # the points of a tie-break at 6-6
TB_SUPER = int(os.environ.get('TB_SUPER', 10))   # the points of a set that is only a tie-break (typed "0-1tb")
VOTE_CONF = float(os.environ.get('VOTE_CONF', 0.62))   # calibrated cap for $0 pass-1 vote-only rows (never lifts game_margin)
_CALLS_PATH = os.environ.get('CALLS') or ''
VERIFIED_CALLS = score_calls.extract_verified_calls(json.load(open(_CALLS_PATH))) if (_CALLS_PATH and os.path.exists(_CALLS_PATH)) else {'point_calls': [], 'game_calls': []}


def is_vote_only(p):
    """True when a point's winner rests only on $0 pass-1 votes (not a 4K read or owner answer). Pure."""
    if not isinstance(p, dict):
        return False
    if p.get('escalated') or float(p.get('confidence') or 0.0) >= 1.0:
        return False
    src = str(p.get('source') or '').strip().lower()
    if src in ('4k_read', 'owner', 'human', 'truth', 'reader'):
        return False
    if src == 'pass1_votes':
        return True
    return bool(p.get('votes'))


def pair(name):
    if name is None or name == '' or isinstance(name, bool): return None
    if isinstance(name, int): return name if name in (0, 1) else None
    n = str(name).strip().lower()
    for i, p in enumerate(PAIR):
        if n == p.lower(): return i
    for k, v in MT['team'].items():
        if n == k.lower(): return v
    for k, v in team_of.items():
        if n == k.lower(): return v
    if n in ('a', 'pair_a', 'team_a', '0'): return 0
    if n in ('b', 'pair_b', 'team_b', '1'): return 1
    return None


def player_id(name):
    """-> (canonical player key in MT['team'] or None, team index 0/1 or None)."""
    if name is None or name == '': return None, None
    n = str(name).strip().lower()
    for k, v in MT['team'].items():
        if n == k.lower(): return k, v
    for k, nm in MT['names'].items():
        if n == nm.lower(): return k, MT['team'][k]
    return None, pair(name)


def load(files):
    pts = []
    for f in files:
        for p in json.load(open(f))['points']:
            if p.get('kind', 'point') not in ('point', 'double fault'): continue
            pts.append(dict(p, src=os.path.basename(f), w=pair(p.get('winner')), st=pair(p.get('server')), np=pair(p.get('near_pair'))))
    pts.sort(key=lambda p: p['serve_t']); merged = []
    for p in pts:
        if merged and abs(p['serve_t'] - merged[-1]['serve_t']) < 6.0 and p['src'] != merged[-1]['src']:
            if (p.get('confidence') or 0) > (merged[-1].get('confidence') or 0): merged[-1] = p
            continue
        merged.append(p)
    lend = [q for f in (os.environ.get('SIDES') or '').split(',') if f for q in json.load(open(f))['points'] if q.get('side') in ('R', 'L')]
    for p in merged:
        if p.get('side') not in ('R', 'L') and lend:
            q = min(lend, key=lambda q: abs(q['serve_t'] - p['serve_t']))
            if abs(q['serve_t'] - p['serve_t']) < 4.0: p['side'] = q['side']
    return merged


def side_cost(sides, miss):
    """The price of the serve sides for a game with an unseen point at place `miss` (None: no unseen point)."""
    bad = 0
    for i, sd in enumerate(sides):
        place = i if miss is None or i < miss else i + 1
        if sd in ('R', 'L') and sd != 'RL'[place % 2]: bad += 1
    return bad * SIDE


def over(a, b, mode):
    return max(a, b) >= 4 and (abs(a - b) >= 2 or mode == 'golden' or (mode == 'star' and a + b == 11))


def ends_on_last(ws, mode):
    a = b = 0
    for i, w in enumerate(ws):
        if w == 0: a += 1
        else: b += 1
        if over(a, b, mode): return (0 if a > b else 1) if i == len(ws) - 1 else None
    return None


def p0(p, verified_only=False):
    """The reader's chance that pair 0 won this point.

    When `verified_only=True`, $0 pass-1 vote-only rows carry neutral weight (0.5) so noisy votes
    never lift a non-forced game's `game_margin` past `honest.GAME_SURE`.
    """
    if p['w'] is None: return 0.5
    if is_vote_only(p):
        if verified_only: return 0.5
        c = min(VOTE_CONF, max(0.55, float(p.get('confidence') or 0.6)))
        return c if p['w'] == 0 else 1 - c
    c = min(0.95, max(0.55, float(p.get('confidence') or 0.6)))
    return c if p['w'] == 0 else 1 - c


def _state(a, b, mode):
    """The score of a game as the count needs it. With advantages a game has no longest length (deuce, advantage,
    deuce, ...), and from 3-3 only the difference matters: 5-4 is 4-3."""
    if mode == 'adv' and a >= 3 and b >= 3:
        d = a - b; return (3 + max(d, 0), 3 + max(-d, 0))
    return (a, b)


def cheapest(prs, mode, calls=None):
    """-> {winner: (cost, [winner of each point])}: the cheapest winners of the points `prs` (the chance that pair 0 won
    each; 0.5 costs nothing) for a game that ends on its last point, under the rule `mode`. A walk over the scores of
    the game, not over every list of winners: a game of any length is counted (the owner, 6 December 2026: "It could
    be a 100 points even"; the count over every list stopped at 13 points and refused a set with a longer game)."""
    states = {(0, 0): (0.0, [])}; out = {}
    for i, q in enumerate(prs):
        exp_call = _state(calls[i][0], calls[i][1], mode) if (calls and i in calls) else None
        new = {}
        for (a, b), (c, path) in states.items():
            call_pen = POINT_CALL if (exp_call is not None and (a, b) != exp_call) else 0.0
            for x in (0, 1):
                na, nb = a + (x == 0), b + (x == 1)
                cc = c + call_pen - (math.log(q if x == 0 else 1 - q) if q != 0.5 else 0.0)
                if over(na, nb, mode):
                    if i == len(prs) - 1:
                        w = 0 if na > nb else 1
                        if w not in out or cc < out[w][0] - 1e-9: out[w] = (cc, path + [x])
                    continue
                k = _state(na, nb, mode)
                if k not in new or cc < new[k][0] - 1e-9: new[k] = (cc, path + [x])
        states = new
    return out


def best_game(points, verified_only=False, point_calls=None):
    """-> {winner: (cost, [winner of each point], rule, index of an unseen point or None)}, the cheapest way for each winner."""
    pr = [p0(p, verified_only=verified_only) for p in points]; n = len(pr); res = {}; sides = [p.get('side') for p in points]
    g_calls = point_calls if point_calls is not None else score_calls.match_point_calls_for_game(points, VERIFIED_CALLS['point_calls'])
    cands = [(pr, None, side_cost(sides, None), g_calls)]
    # one unseen point, at each place: the serve sides say which place fits
    for k in range(n + 1):
        shifted = {(idx + 1 if idx >= k else idx): val for idx, val in g_calls.items()} if g_calls else None
        cands.append((pr[:k] + [0.5] + pr[k:], k, MISS + side_cost(sides, k), shifted))
    for prs, miss, price, calls_i in cands:
        for mode in ('adv', 'golden', 'star'):
            for w, (c, ws) in cheapest(prs, mode, calls=calls_i).items():
                cost = price + ODD[mode] + c
                if w not in res or cost < res[w][0] - 1e-9: res[w] = (cost, ws, mode, miss)
    return res


def tb_over(a, b, to):
    return max(a, b) >= to and abs(a - b) >= 2


def best_tb(points, to, verified_only=False):
    """The same as best_game, for a tie-break to `to` points, two clear (the rule is 'tb'). The points can be many, so
    this counts by the score (a, b) and not by every way to give the winners. One unseen point may go in at any place,
    at the price MISS; the side of a point must fit its place in the tie-break, as in a game."""
    pr = [p0(p, verified_only=verified_only) for p in points]; sides = [p.get('side') for p in points]
    states = {(0, 0, False): (0.0, [], None)}            # (points of pair 0, of pair 1, an unseen point used) -> (cost, winners, its place)

    def keep(d, key, val):
        if key not in d or val[0] < d[key][0] - 1e-9: d[key] = val

    for i in range(len(pr) + 1):
        for (a, b, used), (c, ws, miss) in list(states.items()):    # an unseen point here
            if used or tb_over(a, b, to): continue
            for x in (0, 1): keep(states, (a + (x == 0), b + (x == 1), True), (c + MISS, ws + [x], len(ws)))
        if i == len(pr): break
        nd = {}; q = pr[i]; sd = sides[i]
        for (a, b, used), (c, ws, miss) in states.items():
            if tb_over(a, b, to): continue                            # it was over before this point
            price = SIDE if sd in ('R', 'L') and sd != 'RL'[(a + b) % 2] else 0.0
            for x in (0, 1):
                cost = c + price - (math.log(q if x == 0 else 1 - q) if q != 0.5 else 0.0)
                keep(nd, (a + (x == 0), b + (x == 1), used), (cost, ws + [x], miss))
        states = nd
    res = {}
    for (a, b, used), (c, ws, miss) in states.items():
        if not tb_over(a, b, to): continue
        w = 0 if a > b else 1
        if w not in res or c < res[w][0] - 1e-9: res[w] = (c, ws, 'tb', miss)
    return res


def end_swap_cost(games, regular_n=None):
    """End-swap lock over regular games: pairs switch ends after every odd total game (1, 3, 5, ...) in a set.
    Penalizes impossible transitions (same end after odd game total, or end switch after even game total) and a
    regular game with mixed near_pair values (a sign of merged games). -> (cost, misfits, per_game_near_pair)."""
    m = len(games) if regular_n is None else min(regular_n, len(games))
    gnp = []; misfits = []; cost = 0.0
    for gi in range(m):
        vals = [p.get('np') if p.get('np') in (0, 1) else pair(p.get('near_pair')) for p in games[gi]]
        vals = [v for v in vals if v in (0, 1)]
        if not vals: gnp.append(None); continue
        c0, c1 = vals.count(0), vals.count(1)
        maj = 0 if c0 >= c1 else 1
        gnp.append(maj)
        if c0 and c1:
            cost += END_SWAP
            misfits.append({'after_game': gi + 1, 'kind': 'mixed_in_game', 'counts': [c0, c1]})
    for gi in range(m - 1):
        if gnp[gi] is None or gnp[gi + 1] is None: continue
        total_after = gi + 1
        expect_swap = (total_after % 2 == 1)
        did_swap = (gnp[gi + 1] != gnp[gi])
        if did_swap != expect_swap:
            cost += END_SWAP
            misfits.append({'after_game': total_after,
                            'kind': 'same_end_after_odd' if expect_swap else 'swap_after_even',
                            'from': PAIR[gnp[gi]], 'to': PAIR[gnp[gi + 1]]})
    return cost, misfits, gnp


def serve_rot_cost(games, regular_n=None):
    """Four-player serve rotation lock over regular games: servers cycle in a fixed 4-player order repeating every
    4 games (g % 4), alternating pairs and partners. Picks the best-fitting valid 4-player cycle so a single misread
    server is tolerated at cost SERVE_ROT while shifted or missed games accumulate penalties. -> (cost, misfits, order)."""
    m = len(games) if regular_n is None else min(regular_n, len(games))
    if m == 0: return 0.0, [], None
    t0 = [k for k, v in MT['team'].items() if v == 0]
    t1 = [k for k, v in MT['team'].items() if v == 1]
    if len(t0) != 2 or len(t1) != 2: return 0.0, [], None
    obs = [player_id(games[gi][0].get('server')) if games[gi] else (None, None) for gi in range(m)]
    if all(pid is None and st is None for pid, st in obs): return 0.0, [], None
    cycles = []
    for a0, a1 in ((t0[0], t0[1]), (t0[1], t0[0])):
        for b0, b1 in ((t1[0], t1[1]), (t1[1], t1[0])):
            cycles.append([a0, b0, a1, b1])
            cycles.append([b0, a0, b1, a1])
    best = None
    for cyc in cycles:
        mis = []
        for gi, (pid, st) in enumerate(obs):
            exp = cyc[gi % 4]; exp_t = MT['team'][exp]
            if pid is not None:
                if pid != exp: mis.append({'game': gi + 1, 'got': games[gi][0].get('server'), 'expected': exp})
            elif st is not None:
                if st != exp_t: mis.append({'game': gi + 1, 'got': games[gi][0].get('server'), 'expected': exp})
        if best is None or len(mis) < len(best[0]): best = (mis, cyc)
    misfits, order = best
    return len(misfits) * SERVE_ROT, misfits, order


def _set_finished(want, is_tb=False):
    """True when `want = (a, b)` is a completed padel set (6-x by 2, 7-6/6-7, or super tie-break), False for unfinished sets like 4-5."""
    a, b = int(want[0]), int(want[1])
    if is_tb or max(a, b) >= 10:
        return True
    return max(a, b) >= 6 and (abs(a - b) >= 2 or sorted([a, b]) == [6, 7])


def solve_set(games, want, opts=None, force=None, regular_n=None, set_finished=True, game_calls=None):
    """games: lists of points. want: (games of pair 0, games of pair 1). -> the winner of each game, the total cost.
    force: (index of a game, its winner), for the cheapest count in which that game goes the other way."""
    opts = opts or [best_game(g) for g in games]; n = len(games); setw = 0 if want[0] > want[1] else 1
    es_cost, _, _ = end_swap_cost(games, regular_n)
    sr_cost, _, _ = serve_rot_cost(games, regular_n)
    struct_cost = es_cost + sr_cost
    INF = 1e9; dp = {(0, 0): (0.0, [])}
    for gi in range(n):
        exp_gm = game_calls.get(gi) if game_calls else None
        nd = {}
        for (a, b), (c, path) in dp.items():
            gc_pen = GAME_CALL if (exp_gm is not None and (a, b) != exp_gm) else 0.0
            for w in (0, 1):
                if w not in opts[gi]: continue
                if force and force[0] == gi and w != force[1]: continue
                if set_finished and gi == n - 1 and w != setw: continue
                na, nb = a + (w == 0), b + (w == 1)
                if na > want[0] or nb > want[1]: continue
                cc = c + gc_pen + opts[gi][w][0]
                if (na, nb) not in nd or cc < nd[(na, nb)][0]: nd[(na, nb)] = (cc, path + [w])
        dp = nd
    if tuple(want) not in dp: return None, opts
    c, path = dp[tuple(want)]
    return (c + struct_cost, path), opts


merged = load(files)


def server_games(pts):
    games = []
    for p in pts:
        if not games or p.get('server') != games[-1][0].get('server'): games.append([])
        games[-1].append(p)
    return games


want, tbs = [], []
for tok in final.split():
    m = re.fullmatch(r'(\d+)-(\d+)(tb)?', tok)
    if not m: sys.exit(f'not a set score: {tok!r} (write 6-3, 7-6, or 0-1tb for a set that is only a tie-break)')
    want.append((int(m[1]), int(m[2]))); tbs.append(bool(m[3]))
tied = [bool(t) or sorted(w) == [6, 7] for w, t in zip(want, tbs)]
units = []                     # for each set: its games, each (points, None) or a tie-break (points, points to win)
if all(isinstance(p.get('set'), int) for p in merged) and merged:
    for si, (wnt, tb) in enumerate(zip(want, tbs)):
        pts = [p for p in merged if p['set'] == si + 1]
        if tb: units.append([(pts, TB_SUPER)]); continue
        gs = server_games(pts)
        if sorted(wnt) == [6, 7] and len(gs) > 12: units.append([(g, None) for g in gs[:12]] + [([p for g in gs[12:] for p in g], TB_TO)])
        else: units.append([(g, None) for g in gs])
    extra = sorted({p['set'] for p in merged} - set(range(1, len(want) + 1)))
    if extra: print(f'  points of set {extra} are not in the typed score, and are left out')
elif any(tied): sys.exit('a set with a tie-break needs "set" on every point (its set number, from the key)')
else:
    games = server_games(merged); gi = 0
    for wnt in want: units.append([(g, None) for g in games[gi:gi + sum(wnt)]]); gi += sum(wnt)
    if gi < len(games): units.append([(g, None) for g in games[gi:]])   # more games than the typed score: they count, so it does not fit
need = sum(1 if tb else sum(w) for w, tb in zip(want, tbs))
have = sum(len(u) for u in units)
print(f"{len(merged)} points, {have} games; the typed score needs {need} games")
rows = []; locks = []; ok = have == need; sets = [0, 0]
if not ok: print('  the number of games does NOT fit: a server was read wrong, or a game is missing')
for si, wnt in enumerate(want):
    us = units[si] if si < len(units) else []
    if len(us) != (1 if tbs[si] else sum(wnt)): ok = False; break
    sg = [g for g, _ in us]
    reg_n = sum(1 for _, to in us if to is None)
    fin = _set_finished(wnt, tbs[si])
    g_calls = score_calls.match_game_calls_for_set(sg, VERIFIED_CALLS['game_calls'])
    es_cost, es_misfits, _ = end_swap_cost(sg, reg_n)
    sr_cost, sr_misfits, sr_order = serve_rot_cost(sg, reg_n)
    sol, opts = solve_set(sg, wnt, [best_tb(g, to) if to else best_game(g) for g, to in us], regular_n=reg_n, set_finished=fin, game_calls=g_calls)
    if sol is None: print(f"  set {si + 1}: no way to count it as {wnt[0]}-{wnt[1]}"); ok = False; continue
    cost, winners = sol; gm = [0, 0]; changed = unseen = 0
    locks.append({'set': si + 1, 'cost': round(cost, 2), 'end_swap_cost': round(es_cost, 2),
                  'end_swap_misfits': es_misfits, 'serve_rot_cost': round(sr_cost, 2),
                  'serve_rot_misfits': sr_misfits, 'serve_order': sr_order,
                  'set_finished': fin, 'game_calls': {str(k): list(v) for k, v in g_calls.items()}})
    # how sure each game's winner is: the extra cost (log units) of the cheapest count that gives it to the other pair.
    # A weak reader still fits the typed score; the margin says which games the fit rests on (honest.py, GAME_SURE).
    # Vote-only ($0 pass-1) rows carry neutral weight (0.5) in `v_opts` so noisy votes can NEVER lift a non-forced
    # game past GAME_SURE; only 4K reads, owner answers, verified spoken calls, or structurally forced games pass.
    has_vote_only = any(is_vote_only(p) for g in sg for p in g)
    v_opts = [best_tb(g, to, verified_only=True) if to else best_game(g, verified_only=True) for g, to in us] if has_vote_only else opts
    margins = []
    vote_margins = []
    for k_, w_ in enumerate(winners):
        alt, _ = solve_set(sg, wnt, opts, (k_, 1 - w_), regular_n=reg_n, set_finished=fin, game_calls=g_calls)
        raw_m = round(alt[0] - cost, 2) if alt else None
        vote_margins.append(raw_m)
        if not has_vote_only:
            margins.append(raw_m)
        else:
            v_flip, _ = solve_set(sg, wnt, v_opts, (k_, 1 - w_), regular_n=reg_n, set_finished=fin, game_calls=g_calls)
            if v_flip is None:
                margins.append(None)
            else:
                v_same, _ = solve_set(sg, wnt, v_opts, (k_, w_), regular_n=reg_n, set_finished=fin, game_calls=g_calls)
                margins.append(round(v_flip[0] - v_same[0], 2) if v_same else 0.0)
    for g, o, w, margin, v_m in zip(sg, opts, winners, margins, vote_margins):
        c, ws, mode, miss = o[w]; a = b = 0; k = 0
        for j, x in enumerate(ws):
            real = None if miss == j else g[k]
            srv_team = (g[0]['st'] ^ (((j + 1) // 2) % 2)) if (mode == 'tb' and g[0]['st'] in (0, 1)) else g[0]['st']
            before = {'serving': srv_team, 'sets': list(sets), 'games': list(gm), 'p': [a, b]}
            if x == 0: a += 1
            else: b += 1
            if real is None: unseen += 1; rows.append({'serve_t': None, 'unseen': True, 'set': si + 1, 'server': g[0].get('server'), 'won': x, 'game_margin': margin, 'before': before})
            else:
                if real['w'] is not None and real['w'] != x: changed += 1
                row_out = {'serve_t': real['serve_t'], 'dead_t': real.get('dead_t'), 'set': si + 1, 'server': real.get('server'), 'won': x, 'read': real['w'], 'confidence': real.get('confidence'), 'rule': mode, 'side': real.get('side'), 'side_fits': real.get('side') not in ('R', 'L') or real['side'] == 'RL'[j % 2], 'game_margin': margin, 'before': before}
                if real.get('near_pair') is not None: row_out['near_pair'] = real.get('near_pair')
                if is_vote_only(real): row_out['vote_only'] = True
                if has_vote_only and v_m is not None: row_out['vote_margin'] = v_m
                rows.append(row_out); k += 1
        gm[w] += 1
    if fin:
        sets[0 if wnt[0] > wnt[1] else 1] += 1
    lock_note = f"; locks: {len(es_misfits)} end-swap, {len(sr_misfits)} serve-rot" if (es_misfits or sr_misfits) else ""
    call_note = f"; calls: {len(g_calls)} game" if g_calls else ""
    print(f"  set {si + 1}: counted as {gm[0]}-{gm[1]}; {changed} winners changed against the reader, {unseen} unseen points added{lock_note}{call_note}")
json.dump({'pairs': PAIR, 'final': final, 'ok': ok, 'locks': locks, 'points': rows}, open(out, 'w'), indent=1)

truth = os.environ.get('TRUTH')
if truth:
    T = [dict(p, w=pair(p.get('winner'))) for p in json.load(open(truth))['points'] if p.get('kind', 'point') in ('point', 'double fault')]
    hit = raw = n = miss = 0
    for t in T:
        r = min((x for x in rows if x['serve_t'] is not None), key=lambda x: abs(x['serve_t'] - t['serve_t']))
        if abs(r['serve_t'] - t['serve_t']) > 4: miss += 1; continue
        n += 1; hit += r['won'] == t['w']; raw += r['read'] == t['w']
    print(f"against the truth: {n} points matched ({miss} of the truth not in the reader's log). Reader alone {raw} of {n} right; engine {hit} of {n} right")
