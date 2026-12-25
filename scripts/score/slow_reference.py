"""A slow, plain second version of the film-only model of decode.py, for the tests: a dictionary of every path state, with
the rules played point by point and the near team kept as itself (decode.py keeps it inside a configuration of the set).

usage: import slow_reference; slow_reference.chance(points, mode, habit, late, keep)"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decode as D


def after_point(st, w, mode):
    """-> (the score after team w wins the point, what ends: '' nothing, 'g' a game, 's' a set; is a change of ends due)."""
    si, ga, gb, kind, a, b = st
    a, b = a + (w == 0), b + (w == 1)
    if kind == 't':
        if D.tb_over(a, b) is None: return (si, ga, gb, 't') + D.tb_canon(a, b), '', (a + b) % 6 == 0
        return (si + 1, 0, 0, 'g', 0, 0), 's', True
    if D.game_over(a, b, mode) is None: return (si, ga, gb, 'g') + D.game_canon(a, b, mode), '', False
    ga, gb = ga + (w == 0), gb + (w == 1); due = (ga + gb) % 2 == 1
    if D.set_over(ga, gb) is not None: return (si + 1, 0, 0, 'g', 0, 0), 's', due
    return (si, ga, gb, 't' if (ga, gb) == (6, 6) else 'g', 0, 0), 'g', due


def server_team(st, first):
    si, ga, gb, kind, a, b = st
    return (first + ((a + b + 1) // 2 if kind == 't' else ga + gb)) % 2


def chance(points, mode, habit, late, keep, won=None, P=None, prune=0.0):
    """points: dicts with server, server_team, side, near_team, ends_changed, win (each optional; no pause).
    keep(i, score, real) -> may point i have this score and be real or false? won: None or (key (set, ga, gb), team).
    -> the chance that every point may, and (with `won`) that the team also won that game."""
    P = dict(D.DEFAULTS, **(P or {})); N = len(points); late = min(late, habit); full = 0.5; turn = P['p_order'] if P['p_order'] is not None else 0.02
    players = any(o.get('server') is not None for o in points)      # else the order inside a team changes nothing
    pairs = [(x, y) for x in (0, 1) for y in (0, 1)] if players else [(0, 0)]
    # a path: score, (the team that serves first in the set, the first server of A, of B), near team now, near team at the last detected point, is
    # everything kept so far, did the team win the game of `won`
    cur = {((0, 0, 0, 'g', 0, 0), (t,) + o, n, None, True, False): 0.25 / len(pairs) for t in (0, 1) for o in pairs for n in (0, 1)}

    def play(cur, evw, fac):
        out = {}
        for (st, t, n, old, ok, has), p in cur.items():
            s = server_team(st, t[0]); games = st[1] + st[2] + 1
            for w in (0, 1):
                nx, end, due = after_point(st, w, mode); q = p * fac * (P['ps'] if w == s else 1 - P['ps']) * evw[w]
                has2 = has or (won is not None and end != '' and (st[:3], w) == won)
                flip = (1 - habit) if due else (late if end else 0.0)
                if end == 's': firsts = [(((t[0] + games + k) % 2,) + o, (1 - P['pcont'] if k else P['pcont']) / len(pairs)) for k in (0, 1) for o in pairs]
                elif end and players: firsts = [((t[0], t[1] ^ x, t[2] ^ y), (turn if x else 1 - turn) * (turn if y else 1 - turn)) for x in (0, 1) for y in (0, 1)]
                else: firsts = [(t, 1.0)]
                for t2, pt in firsts:
                    for n2, pn in ((n ^ 1, flip), (n, 1 - flip)):
                        if pn and pt: k = (nx, t2, n2, old, ok, has2); out[k] = out.get(k, 0.0) + q * pt * pn
        return out
    # no single reading counts for more than 0.999, as in decode.py
    two = lambda q, yes: 2 * min(max(q, 1e-3), 1 - 1e-3) if yes else 2 * (1 - min(max(q, 1e-3), 1 - 1e-3))
    for i, ob in enumerate(points):
        if ob.get('server') is not None: sv = [max(x, 1e-3) for x in ob['server']]; ob = dict(ob, server=[x / sum(sv) for x in sv])
        before, lev = dict(cur), cur
        for _ in range(P['max_missing']):
            lev = play(lev, (1.0, 1.0), P['pm'])
            for k, p in lev.items(): before[k] = before.get(k, 0.0) + p
        real, new = {}, {}
        for (st, t, n, old, ok, has), p in before.items():
            e = 1.0
            if ob.get('server_team') is not None: e *= two(ob['server_team'], server_team(st, t[0]) == 0)
            if ob.get('server') is not None:
                team = server_team(st, t[0]); turns = ((st[4] + st[5] + 1) // 2 if st[3] == 't' else st[1] + st[2]) // 2
                e *= 4 * ob['server'][2 * team + (t[1 + team] + turns) % 2]
            if ob.get('side') is not None: e *= two(ob['side'], (st[4] + st[5]) % 2 == 0)
            if ob.get('near_team') is not None: e *= two(ob['near_team'], n == 0)
            if ob.get('ends_changed') is not None and old is not None: e *= two(ob['ends_changed'], n != old)
            k = (st, t, n, n, ok and keep(i, st, False), has); new[k] = new.get(k, 0.0) + P['pf'] * p * (0.5 * e + 0.5)
            k = (st, t, n, n, ok and keep(i, st, True), has); real[k] = real.get(k, 0.0) + (1 - P['pf']) * p * e
        for k, p in play(real, (2 * ob['win'], 2 * (1 - ob['win'])) if ob.get('win') is not None else (1.0, 1.0), 1.0).items():
            new[k] = new.get(k, 0.0) + p
        s = sum(new.values()); cur = {k: p / s for k, p in new.items() if p / s > prune}
    end = {k: p * (full if k[0][0] > 0 and k[0][1:] == (0, 0, 'g', 0, 0) else (1 - full) / N) for k, p in cur.items()}
    return sum(p for k, p in end.items() if k[4] and (k[5] or won is None)) / sum(end.values())
