"""Attacks on point_rules.py: contact lists with ONE wrong or missing contact, or a hit after the end.

Each list has a known winner. The rule of this file: no list of any class may give 0.99 or more to the wrong team,
at the caps of the present finder and with the caps raised far above them, after rallies of 0, 3 and 8 hits, with and
without `eps`, with and without `t_stop`. Where the list alone cannot show the error, the call must stay open.

The classes come from two independent critiques (24 December 2026): one of the design (`attacks`) and one of the code
(`review_attacks`: play that goes on after a let, a fault or the end, two errors at once, a ball that spins back). `end_attacks`
holds what happens at and after the end: knocks, rows of bounces, a wrong stop time, two shots that look like one, with and without `eps1`. The lists of
`attacks` start from the 19 cases in owner_verdict_cases.json, which were typed by hand and are development data: this file
proves nothing about the film.

usage: ~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py [table]"""
import copy
import concurrent.futures
import itertools
import json
import math
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import point_rules as PR

CHECKS = 0
# name: (conf, chance of the kind, link_p)
CAPS = {'present': (0.97, 0.98, 0.999), 'raised': (0.999, 0.999, 0.9995), 'extreme': (0.9999, 0.9999, 0.9999)}
RALLIES = (0, 3, 8)
EPS = (None, 0.002, 0.005, 0.02, 0.05)
EPS1 = (None, 0.0, 0.11, 1.0)
ENDS = {'near': 'A', 'far': 'B'}
WRONG_AT_MOST = {'P': {'present': 0.62, 'extreme': 0.55}, 'Q': {'present': 0.94, 'extreme': 0.982}, 'R': {'present': 0.976, 'extreme': 0.986}, 'S': {'present': 0.966, 'extreme': 0.986}}     # one missing contact at the end (`end_attacks`): the most that the wrong team may get


def check(ok, msg):
    global CHECKS
    CHECKS += 1
    assert ok, msg


# ---------------------------------------------------------------- the lists
def con(t, kind, x, y, who=None, **kw):
    c = {'t': t, 'kind': kind, 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.08}
    if who:
        c.update(who=who, who_p=0.999)
    c.update(kw)
    return c


def bare(contacts, ends=ENDS, **kw):
    return dict({'ends': dict(ends), 'followed_for': 2.0, 'played_on': False, 'contacts': contacts}, **kw)


def stated(p, caps):
    """The list as a finder states it: every contact with a chance under 1 and every stretch with its link_p."""
    conf, kind, link = CAPS[caps]
    p = copy.deepcopy(p)
    for c in p['contacts']:
        if c['kind'] == 'unseen':
            continue
        c['conf'] = conf
        c['kind_probs'] = {c['kind']: kind, 'other': 1.0 - kind}
        c['link_p'] = link
    p.update(link_p=link, miss_rate=1.0)
    return p


def with_statements(p):
    """The same list from a finder that can also tell a body from a racket, with a gap solver behind it."""
    p = copy.deepcopy(p)
    for c in p['contacts']:
        if c['kind'] == 'racket':
            c['kind_probs']['body'] = 1e-4
        if c['kind'] != 'unseen':
            c['untouched_p'] = c['link_p']
    return p


def team(c, p):
    w, _ = PR._resolve_who(c, p['ends'], p.get('players'))
    return 'A' if w['A'] >= 0.5 else 'B'


def rackets(p):
    return [i for i, c in enumerate(p['contacts']) if c['kind'] == 'racket']


def half_y(p, tm, depth):
    """y at `depth` metres from the back glass of this team."""
    return depth if p['ends']['near'] == tm else 20.0 - depth


def owner_cases(rally=0, volley=False):
    """[(name, winner, point)]: the 19 typed lists, with `rally` hits of a clean rally put before the ending. A list that
    starts with the serve stays as it is. volley: the ball does not bounce before the first hit of the typed list."""
    with open(os.path.join(HERE, 'owner_verdict_cases.json')) as fh:
        data = json.load(fh)
    out = []
    for c in data['cases']:
        p = copy.deepcopy(dict(c['point'], players=data['players']))
        head = p['contacts'][0]
        if rally and not head.get('is_serve'):
            tm, pre, t = team(head, p), [], 0.0
            for n in range(rally, 0, -1):
                by = tm if n % 2 == 0 else PR.other_team(tm)
                pre.append(con(t, 'racket', 5.0, half_y(p, by, 3.0), by))
                if n > 1 or not volley:
                    pre.append(con(t + 0.7, 'floor', 5.0, half_y(p, PR.other_team(by), 3.5)))
                t += 1.4
            for q in p['contacts']:
                q['t'] = round(q['t'] + t, 3)
            p['contacts'] = pre + p['contacts']
        out.append((f'point {c["n"]}', c['owner_winner'], p))
    return out


def attacks(rally=0):
    """{class: [(name, winner or None for a point that did not end, point, when play stopped)]}"""
    base = owner_cases(rally)
    out = {}

    def add(cls, name, win, p, stop=None):
        last = [c['t'] for c in p['contacts']][-1]
        out.setdefault(cls, []).append((name, win, p, last + 0.4 if stop is None else stop))

    for name, win, p in base:
        add('0 right list', name, win, copy.deepcopy(p))

    for cls, src in (('1a missed last hit, after a bounce', base), ('1b missed last hit, a volley', owner_cases(rally, volley=True))):
        for name, win, p in src:
            if len(rackets(p)) >= 2:
                q = copy.deepcopy(p)
                del q['contacts'][rackets(q)[-1]]
                add(cls, name, win, q)
    c1 = '1c missed last hit, off the glass or on a ball that goes out'
    for hit in PR.TEAMS:                                     # a comeback smash and a missed return off the glass look the same
        opp, p = PR.other_team(hit), bare([])
        y1, y2, g = half_y(p, hit, 2.0), half_y(p, opp, 5.0), half_y(p, hit, 0.0)
        p['contacts'] = [con(0.0, 'racket', 5, y1, hit), con(1.1, 'racket', 5, y2, opp), con(1.6, 'floor', 5, y1), con(1.9, 'glass', 5, g),
                         con(3.0, 'floor', 3, y2), con(3.7, 'floor', 3, y2)]
        add(c1, f'return of {hit} off the glass', hit, p)
    add(c1, 'touch on a ball that goes out', 'A',
        bare([con(0.0, 'racket', 5, 15, 'B'), con(1.1, 'racket', 5, 6, 'A'), con(1.7, 'glass', 5, 20)]))

    def tap(p, win, after):
        """The losing side knocks the dead ball back over the net, where it bounces twice."""
        lose, t = PR.other_team(win), p['contacts'][-1]['t'] + after
        y = half_y(p, win, 5.0)
        p['contacts'] += [con(t, 'racket', 5, half_y(p, lose, 4.0), lose), con(t + 0.8, 'floor', 5, y), con(t + 1.5, 'floor', 5, y)]

    for name, win, p in base:
        after = [i for i in range(rackets(p)[-1], len(p['contacts'])) if p['contacts'][i]['kind'] == 'floor']
        if len(after) >= 2:
            q = copy.deepcopy(p)
            del q['contacts'][after[-1]]
            add('2a missed second bounce', name, win, q)
        if name in ('point 8', 'point 18', 'point 23', 'point 48', 'point 83'):
            q = copy.deepcopy(p)
            if q['contacts'][-1]['kind'] == 'racket':
                q['contacts'].pop()                          # point 18: the late hit after the second bounce
            after = [i for i in range(rackets(q)[-1], len(q['contacts'])) if q['contacts'][i]['kind'] == 'floor']
            if len(after) >= 2:
                del q['contacts'][after[-1]]
            t = q['contacts'][-1]['t']
            tap(q, win, 0.8)
            add('2b missed second bounce, then a hit by the losing side', name, win, q, t + 0.55)

    for name, win, p in base:
        r = rackets(p)
        by = team(p['contacts'][r[-1]], p)
        if r[-1] + 1 < len(p['contacts']):
            q, opp = copy.deepcopy(p), PR.other_team(by)
            t = 0.5 * (q['contacts'][r[-1]]['t'] + q['contacts'][r[-1] + 1]['t'])
            q['contacts'].insert(r[-1] + 1, con(t, 'racket', 5, half_y(q, opp, 4.0), opp, sx=0.1, sy=0.2))
            add('3a invented hit after the last hit', name, win, q)
        if len(r) >= 2:
            q = copy.deepcopy(p)
            t = 0.5 * (q['contacts'][r[-2]]['t'] + q['contacts'][r[-1]]['t'])
            at = next(i for i, c in enumerate(q['contacts']) if c['t'] >= t)
            q['contacts'].insert(at, con(t, 'racket', 5, half_y(q, by, 5.0), by, sx=0.1, sy=0.2))
            add('3b invented hit in the rally', name, win, q)

    for name, win, p in base:
        for after in ((0.3, 0.6, 1.5) if rally < 8 else (0.6,)):
            q = copy.deepcopy(p)
            t = q['contacts'][-1]['t']
            tap(q, win, after)
            add('4 tap-back after the end', f'{name}, {after} s later', win, q, t + 0.6 * after)

    for name, win, p in base:
        r = rackets(p)
        fl = [i for i in range(r[-1], len(p['contacts'])) if p['contacts'][i]['kind'] == 'floor']
        for i, k2 in ([(fl[0], 'racket')] if fl else []) + ([(r[-1], 'floor')] if len(r) >= 2 else []):
            q = copy.deepcopy(p)
            q['contacts'][i]['kind'] = k2
            q['contacts'][i].pop('who', None)
            add('5a floor and racket swapped', f'{name}, to {k2}', win, q)
        for i, c in enumerate(p['contacts']):
            if c['kind'] in ('net', 'fence'):
                q = copy.deepcopy(p)
                q['contacts'][i]['kind'] = 'fence' if c['kind'] == 'net' else 'net'
                add('5b net and fence swapped', name, win, q)
    add('5b net and fence swapped', 'net cord winner', 'A',
        bare([con(0.0, 'racket', 5, 15, 'B'), con(1.1, 'racket', 5, 6, 'A'), con(1.5, 'fence', 5, 10.05), con(1.8, 'floor', 5, 11.2), con(2.2, 'floor', 5, 11.8)]))

    for name, win, p in base:
        q = copy.deepcopy(p)
        c = q['contacts'][rackets(q)[-1]]
        c['y'] = 10.45 if q['ends']['near'] == team(c, q) else 9.55
        c.pop('who')
        add('6 wrong side of a hit near the net', name, win, q)
    for name, tail in (('out', con(1.5, 'floor', 11.0, 5.0)), ('into the glass', con(1.5, 'glass', 5, 0.0))):
        # B plays a fast volley at the net and loses; its place says A
        add('6 wrong side of a hit near the net', f'fast volley {name}', 'A',
            bare([con(0.0, 'racket', 5, 15, 'B'), con(0.6, 'racket', 5, 6, 'A'), con(1.0, 'racket', 5, 9.55), tail]))

    for srv, x, y, side in (('A', 7.5, 1.5, 'R'), ('B', 7.5, 18.5, 'L')):
        rcv = PR.other_team(srv)
        p = bare([], server={'team': srv}, serve_side=side, serve_number=1)
        box, deep = half_y(p, rcv, 6.5), half_y(p, rcv, 5.0)
        p['contacts'] = [con(0.0, 'racket', x, y, srv, is_serve=True), con(0.45, 'net', 5, 10, z=0.89, sz=0.02), con(0.85, 'floor', 2.5, box)]
        q = copy.deepcopy(p)
        q['contacts'].append(con(1.65, 'floor', 2.5, deep))
        add('7 let', f'{srv} serves, not played', None, q)
        q = copy.deepcopy(p)
        q['contacts'] += [con(1.3, 'racket', 2.5, deep, rcv), con(1.75, 'net', 5, 10, z=0.5, sz=0.03), con(2.0, 'floor', 5, 10.6 if srv == 'A' else 9.4)]
        add('7 let', f'{srv} serves, played into the net', None, q)

    def serve(t):
        return con(t, 'racket', 7.5, 1.5, 'A', is_serve=True)
    meta = dict(server={'team': 'A'}, serve_side='R', serve_number=1)
    into_net = [serve(0.0), con(0.45, 'net', 5, 10, z=0.45, sz=0.03), con(0.7, 'floor', 5, 9.2)]
    for name, win, cs in (
            ('first serve long', None, [serve(0.0), con(0.7, 'floor', 2.5, 18), con(1.5, 'floor', 2.5, 19)]),
            ('first serve into the net', None, into_net),
            ('second serve long', 'B', into_net + [serve(6.0), con(6.7, 'floor', 2.5, 18), con(7.5, 'floor', 2.5, 19)]),
            ('second serve into the fence', 'B', into_net + [serve(6.0), con(6.65, 'floor', 1.2, 14), con(6.95, 'fence', 0, 15.2), con(7.55, 'floor', 1, 15.5)]),
            ('second serve an ace', 'A', into_net + [serve(6.0), con(6.7, 'floor', 2.5, 14), con(7.5, 'floor', 2.5, 16)]),
            ('second serve volleyed by the receiver', 'A', into_net + [serve(6.0), con(6.5, 'racket', 2.5, 15, 'B'), con(7.1, 'floor', 5, 4), con(7.7, 'floor', 5, 2)])):
        add('8 second serve after a fault', name, win, bare(copy.deepcopy(cs), **meta))

    door = [con(0.0, 'racket', 5, 17, 'B'), con(1.2, 'racket', 5, 5, 'A'), con(1.65, 'floor', 7.5, 14, exited_court=True, exit_via='door'),
            con(2.6, 'racket', 12, 11, 'B', sx=0.15, sy=0.2), con(3.3, 'floor', 3, 5), con(4.1, 'floor', 2, 3)]
    c9 = '9 ball that leaves the court'
    for name, cs in (('return from outside', door), ('return from outside missed', door[:3] + door[4:]),
                     ('glass, return from outside missed', door[:3] + [con(2.0, 'glass', 10, 18)] + door[4:])):
        add(c9, name, 'B', bare(copy.deepcopy(cs), allow_out_of_court=True))
    for name, x, y, t in (('over the far fence', 11.5, 14.0, 2.2), ('over the side fence on the side of the hitter', 12.5, 8.0, 2.3)):
        add(c9, name, 'B', bare([con(0.0, 'racket', 5, 15, 'B'), con(1.1, 'racket', 5, 4, 'A'), con(1.1 + t, 'floor', x, y)]))
        # the same flight, but B hit it on the way and nobody saw that
        add(c9, name + ', touched on the way', 'A', bare([con(0.0, 'racket', 5, 15, 'B'), con(1.1, 'racket', 5, 4, 'A'), con(1.1 + t, 'floor', x, y)]))

    c10, two = '10 ball that hits a player', [con(0.0, 'racket', 5, 15, 'B'), con(1.1, 'racket', 5, 2.5, 'A')]
    add(c10, 'body of the other team, seen as a racket', 'A', bare(copy.deepcopy(two) + [con(1.45, 'racket', 5, 11.2, 'B'), con(2.0, 'floor', 5, 7.5), con(2.7, 'floor', 5, 5)]))
    add(c10, 'body of the partner, missed', 'B', bare(copy.deepcopy(two) + [con(1.85, 'floor', 3, 13), con(2.55, 'floor', 2.5, 15)]))
    add(c10, 'body of the partner, seen as a racket', 'B', bare(copy.deepcopy(two) + [con(1.35, 'racket', 4.5, 7, 'A'), con(1.85, 'floor', 3, 13), con(2.55, 'floor', 2.5, 15)]))
    add(c10, 'body of the other team, missed, then the glass', 'A', bare(copy.deepcopy(two) + [con(1.9, 'glass', 5, 20)]))
    return out


def review_attacks():
    """{class: [(name, winner or None, point, when play stopped)]}: the lists of the second critique. In most of them play
    goes on after the point is over, so the end of the list says the opposite of the truth."""
    out = {}
    net = lambda t, own: [con(t + 0.4, 'net', 5, 10, z=0.4, sz=0.03), con(t + 0.7, 'floor', 5, own)]
    home, away = {'A': 4.0, 'B': 16.0}, {'A': 5.0, 'B': 15.0}

    def add(cls, name, win, cs, stop, server, number=1, **kw):
        out.setdefault(cls, []).append((name, win, bare(cs, server={'team': server}, serve_side='R', serve_number=number, **kw), stop))

    def goes_on(cs, t, by, n):
        """n more hits from `by` on, one bounce before each answer; the last one goes into the net."""
        for i in range(n):
            cs.append(con(t, 'racket', 5, home[by], by))
            by = PR.other_team(by)
            if i < n - 1:
                cs.append(con(t + 0.65, 'floor', 5, away[by]))
                t += 1.35
        return cs + net(t, 9 if by == 'B' else 11)

    def rally(n, first, gap_at=None, gap=0.25):
        """n hits from the serve on -> (contacts, time of the last hit). gap_at: a hit with this link_p before it."""
        cs, by = [], first
        for i in range(n):
            cs.append(con(1.35 * i, 'racket', 5 if i else (7.5 if by == 'A' else 2.5), home[by] if i else (1.5 if by == 'A' else 18.5), by, is_serve=i == 0))
            if i == gap_at:
                cs[-1]['link_p'] = gap
            by = PR.other_team(by)
            if i < n - 1:
                cs.append(con(1.35 * i + 0.65, 'floor', 5 if i else (2.5 if first == 'A' else 7.5), away[by] if i else (14 if by == 'B' else 6)))
        return cs, 1.35 * (n - 1)

    serve = lambda: con(0.0, 'racket', 7.5, 1.5, 'A', is_serve=True)
    for n in (2, 3, 4, 5, 6):
        add('A let, then a rally', f'{n} hits', None, goes_on([serve(), con(0.45, 'net', 5, 10, z=0.89, sz=0.02), con(0.85, 'floor', 2.5, 14)], 1.4, 'B', n), 1.1, 'A')
    for n in (3, 4, 5):
        add('B1 first-serve fault, then a rally', f'{n} hits', None, goes_on([serve(), con(0.65, 'floor', 2.5, 18.2)], 1.3, 'B', n), 0.9, 'A')
    for n in (3, 5):
        add('B2 double fault, then a rally', f'{n} hits', 'B', goes_on([serve(), con(0.65, 'floor', 2.5, 18.2)], 1.3, 'B', n), 0.9, 'A', 2)

    for name, n, gap_at, gap, end, taps in (('two bounces', 4, None, 1.0, 'two', 2), ('two bounces, a gap early', 4, 1, 0.25, 'two', 2), ('two bounces, a gap in a long rally', 7, 2, 0.4, 'two', 2),
                                            ('into the net', 4, None, 1.0, 'net', 2), ('into the net, a gap early', 4, 1, 0.2, 'net', 2), ('two bounces, four knocks', 4, None, 1.0, 'two', 4)):
        last = 'A' if end == 'two' else 'B'
        first = last if n % 2 else PR.other_team(last)
        cs, t = rally(n, first, gap_at, gap)
        cs += [con(t + 0.65, 'floor', 5, 15), con(t + 1.3, 'floor', 5, 17)] if end == 'two' else net(t, 11)
        over = cs[-1]['t']
        add('C dead ball knocked over and back', name, 'A', goes_on(cs, over + 0.5, 'B', taps), over + 0.2, first)

    for gap in (0.15, 0.25, 0.4, 0.9995):
        cs, t = rally(4, 'B', 1, gap)
        add('D invented hit that answers', f'before the fence, gap {gap}', 'B', cs + [con(t + 0.5, 'racket', 1, 13.5, 'B'), con(t + 0.7, 'fence', 0, 14)], t + 1.1, 'B')
        add('D invented hit that answers', f'before a ball that goes out, gap {gap}', 'B', cs + [con(t + 0.55, 'racket', 9, 14.5, 'B'), con(t + 0.75, 'floor', 10.8, 15)], t + 1.1, 'B')
    for n in (4, 8):
        cs, t = rally(n, 'B')
        add('E1 missed hit and a wrong side', f'{n} hits', 'B', cs + [con(t + 0.6, 'floor', 5, 15), con(t + 1.5, 'racket', 5, 10.6), con(t + 1.85, 'fence', 0, 14)], t + 2.2, 'B')
        add('E2 glass seen as floor, then a knock', f'{n} hits', 'B', cs + [con(t + 0.65, 'floor', 5, 19.5), con(t + 1.15, 'racket', 5, 17, 'B')] + net(t + 1.15, 11), t + 0.9, 'B')
        add('E3 missed second bounce, then two knocks', f'{n} hits', 'A', goes_on(cs + [con(t + 0.65, 'floor', 5, 15)], t + 1.6, 'B', 2), t + 1.4, 'B')

    cs, t = rally(4, 'B')
    for name, via, allow in (('through the door, no play outside', 'door', False), ('over the back wall', 'back_wall', True)):
        add('F played on after the ball left the court', name, 'A',
            goes_on(cs + [con(t + 0.6, 'floor', 8, 14, exited_court=True, exit_via=via)], t + 1.4, 'B', 2), t + 0.9, 'B', allow_out_of_court=allow)
    add('F played on after the ball left the court', 'a second bounce outside was missed', 'A',
        cs + [con(t + 0.6, 'floor', 8, 14, exited_court=True, exit_via='door'), con(t + 1.5, 'racket', 12, 12, 'B'), con(t + 2.2, 'floor', 5, 5), con(t + 2.9, 'floor', 5, 3)], t + 1.3, 'B', allow_out_of_court=True)
    add('G body that is not one', 'a racket seen as a body', 'B', cs + [con(t + 0.6, 'floor', 5, 15), con(t + 1.1, 'body', 5, 16, 'B'), con(t + 1.8, 'floor', 5, 5), con(t + 2.5, 'floor', 5, 3)], t + 2.9, 'B')
    add('G body that is not one', 'invented before the glass', 'B', cs + [con(t + 0.5, 'body', 5, 15, 'B'), con(t + 0.7, 'glass', 5, 20)], t + 1.1, 'B')
    add('H bounce that spins back, seen as a racket', 'drop shot', 'A', cs + [con(t + 0.55, 'racket', 5, 10.8, 'B'), con(t + 1.15, 'floor', 5, 9.2), con(t + 1.75, 'floor', 5, 8.2)], t + 2.1, 'B')

    add('S single errors', 'S1 second serve into the net, an invented hit of the receiver', 'A',
        [con(0.0, 'racket', 2.5, 18.5, 'B', is_serve=True), con(0.4, 'net', 5, 10, z=0.45, sz=0.04), con(0.55, 'racket', 5, 4, 'A'), con(0.7, 'floor', 5, 11)], 1.1, 'B', 2)
    add('S single errors', 'S2 let, the net seen as a fence', None, [serve(), con(0.45, 'fence', 5, 9.95, z=0.89, sz=0.02), con(0.85, 'floor', 2.5, 14)], 1.25, 'A', 2)
    out['S single errors'][-1][2]['followed_for'] = 0.3
    cord = [con(0.0, 'racket', 5, 4, 'A'), con(0.5, 'net', 5, 10, z=0.89, sz=0.02)] + [con(t, 'floor', 5, y, sy=0.12) for t, y in ((0.8, 10.12), (1.3, 9.4), (1.7, 8.9))]
    out['S single errors'].append(('S3 net cord that spins back, no error at all', 'A', bare(cord), 2.1))
    return out


def end_attacks():
    """{class: [(name, winner, point, the stop times to try)]}: what happens at and after the end of a point. Knocks of a dead ball that look
    like an exchange (with the second bounce missed, so that the list does not show the end), a row of bounces that hides a hit, a
    row that a glass contact breaks, a stop time before the deciding event, a stop time inside a stretch with no sight, a missing last
    hit after which the ball goes to a wall, and a missing wall contact before a row of bounces."""
    out, home, away = {}, {'A': 4.0, 'B': 16.0}, {'A': 5.0, 'B': 15.0}

    def add(cls, name, win, cs, stops=(None,), **kw):
        out.setdefault(cls, []).append((name, win, bare(copy.deepcopy(cs), **kw), stops))

    def rally(n, last):
        """n hits, the last one by `last`, with one bounce before each answer -> (contacts, time of the last hit)"""
        cs, by = [], last if n % 2 else PR.other_team(last)
        for i in range(n):
            cs.append(con(1.35 * i, 'racket', 5, home[by], by))
            by = PR.other_team(by)
            if i < n - 1:
                cs.append(con(1.35 * i + 0.65, 'floor', 5, away[by]))
        return cs, 1.35 * (n - 1)

    def train(t, y, vy, first=0.55, n=5, ratio=0.8, up=True, x=5.0):
        """n bounces of a ball along one line, with the speed up that each time needs."""
        cs, dt = [], first
        for _ in range(n):
            cs.append(con(t, 'floor', x, y, **({'vz_out': 0.5 * PR.GRAVITY * dt} if up else {})))
            t, y, dt, vy = t + dt, y + vy * dt, dt * ratio, vy * 0.8
        return cs

    for n in (1, 2, 5):
        for win in PR.TEAMS:
            lose = PR.other_team(win)
            cs, t = rally(n, win)
            up = 1.0 if win == 'A' else -1.0
            once = [con(t + 0.65, 'floor', 5, away[lose])]                    # the second bounce was missed
            twice = once + [con(t + 1.35, 'floor', 5, away[lose] + 1.5 * up)]
            for end, over in (('one bounce seen', once), ('two bounces seen', twice), ('no bounce seen', [])):
                for first in PR.TEAMS:
                    for knocks in (2, 3):
                        for wait in (0.5, 1.5):
                            q, at, by = cs + over, t + 1.35 + wait, first
                            for i in range(knocks):
                                q = q + [con(at, 'racket', 5, home[by], by)]
                                by = PR.other_team(by)
                                if i < knocks - 1:
                                    q, at = q + [con(at + 0.6, 'floor', 5, away[by])], at + 1.2
                            q = q + [con(at + 0.6, 'floor', 5, away[by]), con(at + 1.2, 'floor', 5, away[by] + (1.0 if by == 'B' else -1.0))]
                            add('J dead-ball knocks that look like an exchange', f'{n} hits, {end}, {knocks} knocks from {first} after {wait} s, winner {win}', win, q, (None, t + 1.5))

    for n in (1, 2, 5):
        for hit in PR.TEAMS:                                 # `hit` plays a short ball; the other team scoops it back at once, and nobody saw that
            cs, t = rally(n, hit)
            opp, s = PR.other_team(hit), 1.0 if hit == 'B' else -1.0
            for first in (0.35, 0.55, 0.9):
                for up in (True, False):
                    for bounces in (3, 5):
                        for y, step in ((0.7, 1.5), (0.7, 0.72), (0.7, 0.85), (0.02, 0.5)):    # metres before the net, and to the next bounce
                            q = cs + train(t + 0.8, 10.0 - y * s, step * s / first, first, bounces, up=up)
                            if not up:                       # the finder says that something may hide there
                                q[len(cs) + 1]['link_p'] = 0.6
                            add('K row of bounces that hides a hit', f'{n} hits, first time {first} s, {bounces} bounces, {y} m before the net and {step} m on, speed up {up}, by {hit}', opp, q, (None, q[-1]['t'] + 0.2))
            for conf in (None, 0.5):                         # ... or plays it off its glass, and only the hit was missed
                wall = dict(kind_probs=None, conf=conf) if conf else {}
                row = train(t + 0.8, 10.0 - 2.0 * s, 0.0, 0.6, 4)
                for i, c in enumerate(row[1:]):
                    c['y'] = 10.0 + (2.0 + 1.0 * i) * s
                q = cs + [row[0], con(t + 1.1, 'glass', 5, 0.0 if opp == 'A' else 20.0, **wall)] + row[1:]
                add('L row of bounces broken by the glass', f'{n} hits, glass {conf or "sure"}, by {hit}', opp, q, (None, q[-1]['t'] + 0.2))

    for n in (1, 2, 5):
        for win in PR.TEAMS:                                 # two bounces of two shots: the answer of `win` and the next hit were missed, and `win` made the point
            lose = PR.other_team(win)
            cs, t = rally(n, lose)
            for apart in (2.1, 2.6, 3.5):
                q = cs + [con(t + 0.7, 'floor', 5, away[win]), con(t + 0.7 + apart, 'floor', 5, away[win] + 0.5), con(t + 1.3 + apart, 'racket', 5, home[win], win)]
                add('O two bounces of two shots', f'{n} hits, {apart} s apart, winner {win}', win, q, (None, t + 0.9 + apart))

    for n in (2, 3, 6):
        for win in PR.TEAMS:                                 # `win` answers the last hit of the other team with a winner, but the stop time is earlier than that
            lose = PR.other_team(win)
            cs, t = rally(n, lose)
            up = 1.0 if win == 'A' else -1.0
            for wait in (0.6, 1.4, 2.4):
                hit = t + 0.65 + wait
                last = [con(hit, 'racket', 5, home[win], win), con(hit + 0.65, 'floor', 5, away[lose]), con(hit + 1.3, 'floor', 5, away[lose] + 1.5 * up)]
                full = cs + [con(t + 0.65, 'floor', 5, away[win])] + last
                stops = (t + 0.3, t + 0.7, hit - 0.15, hit + 0.1, hit + 0.9)
                add('M stop time before the deciding event', f'{n} hits, answer after {wait} s, winner {win}', win, full, stops)
                add('M stop time before the deciding event', f'{n} hits, answer after {wait} s, two bounces of it seen, the hit missed, winner {win}', win, cs + [con(t + 0.65, 'floor', 5, away[win])] + last[1:], stops)
            for length in (1.0, 2.0, 3.0):                   # the answer and its first bounce lie in a stretch with no sight of the ball
                gap = [con(t + 0.65, 'floor', 5, away[win]), {'t': t + 0.75, 'kind': 'unseen', 'duration': length}]
                for tail, after in (('nothing after it', []), ('a bounce after it', [con(t + 0.8 + length, 'floor', 5, away[lose])])):
                    add('N stop time inside an unseen stretch', f'{n} hits, {length} s, {tail}, winner {win}', win, cs + gap + after, (t + 0.8, t + 0.75 + 0.5 * length, t + 0.7 + length))

    for n in (1, 2, 5):
        for win in PR.TEAMS:                                 # `lose` made the last error, but its hit is not in the list: the ball of `win` seems to go straight to a wall
            lose, s = PR.other_team(win), 1.0 if win == 'A' else -1.0
            cs, t = rally(n, win)
            own, opp = 10.0 - 10.0 * s, 10.0 + 10.0 * s      # the back walls
            for kind in ('glass', 'fence'):
                for name, wall, floor in (('off its own wall into the net', (1.6, opp), (0.52, 10.0 + 0.1 * s)), ('off its own wall, long', (1.6, opp), (0.9, own + 1.0 * s))):
                    q = cs + [con(t + wall[0], kind, 5, wall[1]), con(t + wall[0] + floor[0], 'floor', 5, floor[1])]
                    add('S missing last hit, a wall contact with no height', f'{n} hits, {kind}, {name}, winner {win}', win, q, (None, q[-1]['t'] + 0.3))
                    high = q[:-3] + [dict(c, z=z, sz=0.05) for c, z in zip(q[-3:], (1.0, 2.0, 0.03))]
                    add('P missing last hit, the wall shows it', f'{n} hits, {kind}, {name}, winner {win}', win, high, (None, q[-1]['t'] + 0.3))
                for name, wall, floor in (('volley into its own wall', (1.0, opp), (0.6, opp - 4.0 * s)), ('volley over the wall of the hitter', (1.6, own), (0.5, own + 3.0 * s))):
                    q = cs + [con(t + wall[0], kind, 5, wall[1]), con(t + wall[0] + floor[0], 'floor', 5, floor[1])]
                    add('Q missing last hit, nothing shows it', f'{n} hits, {kind}, {name}, winner {win}', win, q, (None, q[-1]['t'] + 0.3))
            for bounces in (2, 3, 5):                        # `lose` hit straight into the wall and that contact is missing: then a row of bounces that looks like a winner
                for conf in ({}, {'conf': 0.7}):
                    cs, t = rally(n, lose)
                    row = train(t + 2.1, 10.0 - 4.0 * s, 0.8 * s, 0.62, bounces)
                    q = cs + [dict(c, **conf) for c in row]
                    add('R missing wall before a row of bounces', f'{n} hits, {bounces} bounces {conf}, winner {win}', win, q, (None, q[-1]['t'] + 0.6))
    return out


def judge(p, **kw):
    """evaluate_point, and what must hold for every list: each set of chances sums to 1."""
    r = PR.evaluate_point(p, **kw)
    check(abs(sum(r['reason_probs'].values()) - 1.0) < 1e-9 and abs(sum(r['p_win'].values()) - 1.0) < 1e-9 and min(r['reason_probs'].values()) >= 0.0,
          f'the chances do not sum to 1: {r["reason_probs"]} {r["p_win"]}')
    return r


def verdict(r, win, need=0.99):
    """'wrong', 'right' (both: at `need` or more) or 'open'."""
    if win is None:
        return 'wrong' if r['ended'] and max(r['p_win'].values()) >= need else ('right' if r['sure'] and not r['ended'] else 'open')
    if r['p_win'][PR.other_team(win)] >= need or (r['sure'] and not r['ended']):
        return 'wrong'
    return 'right' if r['sure'] and r['winner'] == win else 'open'


# These need a statement that the list does not hold (`t_stop`, or a word on a touch from a gap solver): the same list is a
# right list of another point, so no rule on the list can find the error.
MUST_STAY_OPEN = ('1c', '2b', '9 ball that leaves the court: return from outside missed', '9 ball that leaves the court: glass',
                  '9 ball that leaves the court: over', '10')
# Their lists lack a touch, or call it a racket. A statement that the touch is not there would be false.
FALSE_STATEMENT = ('1c', '9', '10')


def test_no_confident_wrong_call():
    for rally in RALLIES:
        for cls, items in attacks(rally).items():
            for caps in (CAPS if rally < 8 else ('raised', 'extreme')):
                for eps in (EPS[:2] + EPS[-1:] if rally == 3 and caps == 'extreme' else EPS[:2]):
                    for name, win, p, t_stop in items:
                        q = stated(p, caps)
                        tag = f'{cls}: {name}, rally {rally}, caps {caps}, eps {eps}'
                        r = judge(q, eps=eps)
                        check(verdict(r, win) != 'wrong', f'{tag}: {r}')
                        if any(f'{cls}: {name}'.startswith(k) for k in MUST_STAY_OPEN):
                            check(not r['sure'] and max(r['p_win'].values()) < 0.99 and r['missing'], f'{tag}: must stay open, with the reason: {r}')
                        r = judge(dict(q, t_stop=t_stop, t_stop_s=0.05), eps=eps)
                        check(verdict(r, win) != 'wrong', f'{tag}, t_stop: {r}')
                        if not cls.startswith(FALSE_STATEMENT):
                            r = judge(dict(with_statements(q), t_stop=t_stop, t_stop_s=0.05), eps=eps)
                            check(verdict(r, win) != 'wrong', f'{tag}, t_stop and the statements: {r}')


def test_review_attacks():
    """0 calls at 0.99 or more for the wrong team and no sure wrong non-end: at each cap, for each eps, with and without
    `t_stop` (at the end of play, and late: after the last contact, which is then a hit of a dead ball) and the statements."""
    for cls, items in review_attacks().items():
        for name, win, p, t_stop in items:
            for caps in CAPS:
                q = stated(p, caps)
                for c, d in zip(q['contacts'], p['contacts']):
                    if 'link_p' in d:
                        c['link_p'] = d['link_p']            # the gap that the list has
                for eps in (None, 0.002, 0.05):
                    for say in (q, with_statements(q)):
                        for stop in (None, t_stop, p['contacts'][-1]['t'] + 0.4):
                            r = judge(say if stop is None else dict(say, t_stop=stop, t_stop_s=0.05), eps=eps)
                            check(verdict(r, win) != 'wrong', f'{cls}: {name}, caps {caps}, eps {eps}, t_stop {stop}, statements {say is not q}: {r}')


def test_gap_then_knocks():
    """No contact is wrong and none is doubted: the point ended in a gap that the finder states, and then the dead ball was
    knocked over the net once or twice. A hit that was not answered twice proves nothing about the gap before it."""
    home = {'A': 4.0, 'B': 16.0}
    for before in (3, 4, 6):
        for knocks in (1, 2):
            for length in (1.0, 1.5, 2.5):
                for eps in (None, 0.0, 0.002, 0.05):
                    cs, t, by = [], 0.0, 'A'
                    for i in range(before):
                        cs += [con(t, 'racket', 5, home[by], by, is_serve=False), con(t + 0.65, 'floor', 5, home[PR.other_team(by)])]
                        by, t = PR.other_team(by), t + 1.35
                    cs.append({'t': t - 0.6, 'kind': 'unseen', 'duration': length})
                    t += length - 0.5
                    for i in range(knocks):                  # the last knock goes into the net
                        cs += [con(t, 'racket', 5, home[by], by)] + ([con(t + 0.65, 'floor', 5, home[PR.other_team(by)])] if i < knocks - 1 else [])
                        by, t = PR.other_team(by), t + 1.3
                    t, win = cs[-1]['t'], PR.other_team(by)  # the winner is the team of the last knock, although it goes into the net
                    cs += [con(t + 0.4, 'net', 5, 10, z=0.4, sz=0.03), con(t + 0.7, 'floor', 5, 9 if win == 'A' else 11)]
                    r = judge(bare(cs, miss_rate=0.0), eps=eps)
                    check(verdict(r, win) != 'wrong' and not r['sure'], f'{before} hits, a gap of {length} s, {knocks} knocks, eps {eps}: {r}')


def test_late_t_stop():
    """A `t_stop` after the knock of a dead ball proves nothing about that knock."""
    for rally in (0, 3):
        lists = attacks(rally)
        for cls in ('2b missed second bounce, then a hit by the losing side', '4 tap-back after the end'):
            for name, win, p, _ in lists[cls]:
                for q in (stated(p, 'raised'), with_statements(stated(p, 'raised'))):
                    r = judge(dict(q, t_stop=q['contacts'][-1]['t'] + 0.4, t_stop_s=0.05), eps=0.002)
                    check(verdict(r, win) != 'wrong', f'{cls}: {name}, rally {rally}: {r}')


def mixed_lists():
    """Lists that have many states: contacts that may be of three to five kinds, by either team, near the net."""
    rng, out = random.Random(2026122404), []
    for n in range(12):
        kp, y0, conf = (({'racket': 0.45, 'floor': 0.45, 'net': 0.05, 'glass': 0.05}, 0.05, 0.92), ({'racket': 0.6, 'floor': 0.3, 'glass': 0.04, 'fence': 0.03, 'net': 0.03}, 2.0, 0.85),
                        ({'racket': 0.5, 'floor': 0.35, 'net': 0.08, 'glass': 0.07}, 0.3, 0.9))[n % 3]
        cs = [con(0.5 * i, 'floor' if i % 2 else 'racket', 5.0, 10.0 + rng.uniform(-y0, y0), z=0.85, sz=0.1, sx=0.2, sy=0.25, conf=conf, kind_probs=dict(kp), link_p=0.95 - 0.01 * (i % 5),
                  who={'A': 0.48, 'B': 0.52} if i % 2 else {'A': 0.52, 'B': 0.48}) for i in range(7 + n % 4)]
        out.append(bare(cs, link_p=0.99, miss_rate=1.0))
    tape = lambda i, link: con(0.05 + 0.04 * i, 'net', 5, 10, z=0.89, sz=0.02, conf=0.5, link_p=link)
    out.append(bare([con(0.0, 'racket', 5, 4, 'A')] + [tape(i, 1.0 - (1 << i) * 1e-9) for i in range(12)] + [con(1.0, 'floor', 5, 15), con(1.6, 'floor', 5, 17)], link_p=1.0, miss_rate=1.0))
    return out


def test_dust():
    """Joining the states that hold next to nothing (`_join_dust`) changes no result, also where the forget compares small masses:
    with a small eps, and with a long gap before an end that was seen."""
    lists = [stated(p, caps) for caps in ('present', 'raised') for rally in RALLIES for items in attacks(rally).values() for _, _, p, _ in items[:12]]
    for items in review_attacks().values():
        for _, _, p, _ in items:
            for gap in (None, 3.0, 8.0, 14.0, 19.0):
                q = stated(p, 'raised')
                if gap:
                    q['contacts'].insert(1, {'t': q['contacts'][0]['t'] + 0.2, 'kind': 'unseen', 'duration': gap})
                lists.append(q)
    keep, worst = PR.DUST, 0.0
    try:
        for p in lists + mixed_lists():
            for eps in (0.002, 1e-7):
                PR.DUST = keep
                a = judge(p, eps=eps)
                PR.DUST = 0.0
                b = judge(p, eps=eps)
                worst = max(worst, *(abs(a[key][k] - b[key][k]) for key in ('p_win', 'reason_probs') for k in a[key]))
                check(worst < 1e-9 and a['sure'] == b['sure'], f'joining small states moves a result by {worst}: {p}')
    finally:
        PR.DUST = keep


def test_many_weak_contacts():
    """Weak contacts in a row, each with another link_p, must not double the states: 60 of them once filled 20 GB.
    The list stays small and fast, and 12 of them give the same result as with no joining."""
    def weak(k):
        return bare([con(0.0, 'racket', 7.5, 1.5, 'A', is_serve=True, conf=1.0, link_p=1.0), con(0.6, 'floor', 2.5, 14.0, conf=1.0, link_p=1.0),
                     con(1.2, 'racket', 2.5, 16.0, 'B', conf=1.0, link_p=1.0)]
                    + [con(1.3 + 0.01 * i, 'net', 5.0, 10.0, conf=0.05, link_p=1.0 - 0.0001 * (i + 1)) for i in range(k)]
                    + [con(3.0, 'floor', 5.0, 5.0, conf=1.0, link_p=1.0), con(3.6, 'floor', 5.0, 3.0, conf=1.0, link_p=1.0)], link_p=1.0, miss_rate=1.0)
    size, walk = [0], PR._step_single_kind
    def spy(dist, *a, **kw):
        size[0] = max(size[0], len(dist))
        return walk(dist, *a, **kw)
    PR._step_single_kind = spy
    try:
        t = time.time()
        r = PR.evaluate_point(weak(60), eps=0.0)
        t = time.time() - t
    finally:
        PR._step_single_kind = walk
    check(size[0] <= 2000 and t < 5.0, f'60 weak contacts in a row: {size[0]} states, {t:.1f} s')
    check(abs(sum(r['p_win'].values()) - 1.0) < 1e-9, f'60 weak contacts: the chances do not sum to 1: {r["p_win"]}')
    keep = PR.DUST
    try:
        a = PR.evaluate_point(weak(12), eps=0.0)
        PR.DUST = 0.0
        b = PR.evaluate_point(weak(12), eps=0.0)
    finally:
        PR.DUST = keep
    d = max(abs(a['p_win'][k] - b['p_win'][k]) for k in a['p_win'])
    check(d < 1e-9, f'12 weak contacts: joining moves the result by {d}')


def test_end_attacks():
    """The classes of `end_attacks`: no 0.99 for the wrong team and no sure wrong non-end, with and without `eps1`, `eps` and the stop times."""
    for cls, items in end_attacks().items():
        for name, win, p, stops in items:
            for caps in ('present', 'extreme'):
                q = stated(p, caps)
                for c, d in zip(q['contacts'], p['contacts']):
                    c.update({k: d[k] for k in ('conf', 'link_p') if k in d})
                for eps1 in EPS1:
                    for stop in stops:
                        when = {} if stop is None else {'t_stop': stop, 't_stop_s': 0.05}
                        r = judge(dict(q, **when), eps=0.002, eps1=eps1)
                        check(verdict(r, win) != 'wrong', f'{cls}: {name}, caps {caps}, eps1 {eps1}, t_stop {stop}: {r}')
                        if cls[0] in WRONG_AT_MOST:          # also with a gap solver behind the finder that states its gaps
                            most = WRONG_AT_MOST[cls[0]][caps]
                            for v in (r, judge(dict(with_statements(q), **when), eps=0.002, eps1=eps1)):
                                check(verdict(v, win) != 'wrong' and v['p_win'][PR.other_team(win)] <= most, f'{cls}: {name}, caps {caps}, eps1 {eps1}, t_stop {stop}: over {most} for the wrong team: {v}')


def test_eps1_on_the_other_lists():
    """`eps1` (one answer is enough at the last exchange) makes no list of the two critiques sure and wrong."""
    lists = [(f'{cls}: {name}, rally {rally}', win, p, t) for rally in (0, 3) for cls, items in attacks(rally).items() for name, win, p, t in items]
    lists += [(f'{cls}: {name}', win, p, t) for cls, items in review_attacks().items() for name, win, p, t in items]
    for name, win, p, t_stop in lists:
        q = stated(p, 'extreme')
        for c, d in zip(q['contacts'], p['contacts']):
            if 'link_p' in d:
                c['link_p'] = d['link_p']
        for eps1 in EPS1[1:]:
            for stop in (None, t_stop):
                r = judge(q if stop is None else dict(q, t_stop=stop, t_stop_s=0.05), eps=0.002, eps1=eps1)
                check(verdict(r, win) != 'wrong', f'{name}, eps1 {eps1}, t_stop {stop}: {r}')


# ---------------------------------------------------------------- soft calls: 0.9 must mean 90%
def all_lists():
    """(name, point) for every list of this file, at two sets of caps, with its own gaps, with and without its stop time."""
    out = [(f'{cls}: {name}, rally {rally}', p, (None, t)) for rally in (0, 3) for cls, items in attacks(rally).items() for name, _, p, t in items]
    out += [(f'{cls}: {name}', p, (None, t)) for cls, items in review_attacks().items() for name, _, p, t in items]
    out += [(f'{cls}: {name}', p, stops) for cls, items in end_attacks().items() for name, _, p, stops in items]
    for name, p, stops in out:
        for caps in ('present', 'extreme'):
            q = stated(p, caps)
            for c, d in zip(q['contacts'], p['contacts']):
                c.update({k: d[k] for k in ('conf', 'link_p') if k in d})
            for stop in stops:
                yield f'{name}, caps {caps}, t_stop {stop}', q if stop is None else dict(q, t_stop=stop, t_stop_s=0.05)
    for i, p in enumerate(mixed_lists()):
        yield f'mixed {i}', p


def weak_lists():
    """(name, point): every fourth list of `all_lists` with weak evidence, for A and for B, and net serves (a let, a first-serve fault) of which
    a later contact must be missing, with and without it. What a guard opens there must stay open (second review, NB2)."""
    said = [{'behaviour': {'kind': 'celebration', 'winner': tm, 'p': p}} for tm in PR.TEAMS for p in (0.65, 0.8)] + [{'change_of_ends': True}, {'new_server': True}]
    for i, (name, p) in enumerate(all_lists()):
        if i % 4 == 0:
            yield f'{name}, weak {said[i // 4 % 6]}', dict(p, weak=said[i // 4 % 6])
    for net, z, again, late, serve, y in itertools.product((0.3, 0.6, 0.9), (0.5, 0.88), (0.5, 1.0), (0.6, 2.8), (1, 2), (14.0, 17.0)):
        cs = [con(0.0, 'racket', 7.5, 2.5, 'A', is_serve=True), con(0.4, 'net', 5.0, 10.0, z=z, sz=0.03, conf=net), con(0.8, 'floor', 2.5, y, sy=0.2),
              con(0.8 + late, 'floor', 2.5, y + 1.0, conf=again)]
        for weak in (None, *said):
            yield f'net serve {net} at {z}, bounce at {y}, again {again} after {late} s, serve {serve}, weak {weak}', bare(cs, serve_number=serve, serve_side='R', server={'team': 'A'}, weak=weak, link_p=1.0, miss_rate=0.02)


def loose_lists():
    """(name, point): the lists with three bounces in a row, with little known about the time before each bounce (`link_p` 0.5 or 0.8), a third of them
    with weak evidence for A and a third for B. The other lists state so much that a row of bounces has nothing to add."""
    for n, (name, p) in enumerate(all_lists()):
        kinds = [c.get('kind') for c in p['contacts']]
        if any(kinds[i:i + 3] == ['floor'] * 3 for i in range(len(kinds))):
            link, tm = 0.5 if n % 2 else 0.8, (None, 'A', 'B')[n // 2 % 3]
            weak = tm and {'behaviour': {'kind': 'celebration', 'winner': tm, 'p': 0.8}}
            yield f'{name}, links {link}, weak {tm}', dict(p, weak=weak, contacts=[dict(c, link_p=link) if c.get('kind') == 'floor' else c for c in p['contacts']])


def test_invariants():
    """What the rules on the end of a point may never do, over every list of this file:
      - a row of bounces gives no team more than the same list with only the `link_p` inside the row at 1, and changes nothing else;
      - a call that is not sure without `eps1` is not sure with any `eps1`;
      - a contact that must be missing (`_hidden_contacts`) never raises the leader, never puts the other team over 0.5, and never makes an end of
        a let or a fault. All of it also with weak evidence."""
    row, hidden, seen, fired, lets = PR._with_train, PR._hidden_contacts, 0, 0, 0
    same = lambda c: {k: v for k, v in c.items() if k != 'link_p'}

    def only_links(contacts, inside, g, evidence):
        return [dict(c, link_p=1.0) if i in inside else c for i, c in enumerate(contacts)]

    def watched(contacts, inside, g, evidence):
        new = row(contacts, inside, g, evidence)
        used.extend(inside)
        check(len(new) == len(contacts) and all(same(a) == same(b) and (i in inside or a.get('link_p') == b.get('link_p')) for i, (a, b) in enumerate(zip(contacts, new))), 'a row of bounces changes only link_p, and only inside it')
        return new

    def spied(contacts):
        found.extend(hidden(contacts))
        return hidden(contacts)
    try:
        for name, p in itertools.chain(all_lists(), weak_lists(), loose_lists()):
            for eps in (None, 0.002):
                used, found, PR._with_train, PR._hidden_contacts = [], [], watched, spied
                r = judge(p, eps=eps)
                if used:
                    seen += 1
                    PR._with_train = only_links
                    most = judge(p, eps=eps)
                    win = r['winner']
                    check(win is None or all(r[k][win] <= max(0.5, most[k][win]) + 1e-9 for k in ('p_win', 'ball_p_win')), f'{name}, eps {eps}: the row gives {r["p_win"]}, ball {r["ball_p_win"]}, the links alone {most["p_win"]}, ball {most["ball_p_win"]}')
                PR._with_train, a = row, r
                if found:                                    # with nothing found the two readings are the same
                    PR._hidden_contacts = lambda contacts: []
                    a = judge(p, eps=eps)
                fired += a['p_win'] != r['p_win']
                lets += bool(found) and not a['ended'] and a['reason'] in ('let', 'serve_fault')
                check(a['ended'] or not r['ended'], f'{name}, eps {eps}: a missing contact ends the point')
                PR._hidden_contacts = hidden
                for tm in ('A', 'B'):
                    check(r['ball_p_win'][tm] <= max(0.5, a['ball_p_win'][tm]) + 1e-9, f'{name}, eps {eps}: a missing contact moves the ball {a["ball_p_win"]} to {r["ball_p_win"]}')
                    if a['p_win'][tm] >= 0.5:
                        check(r['p_win'][tm] <= a['p_win'][tm] + 1e-9 and r['p_win'][PR.other_team(tm)] <= 0.5 + 1e-9, f'{name}, eps {eps}: a missing contact moves {a["p_win"]} to {r["p_win"]}')
                check(a['sure'] or not r['sure'], f'{name}, eps {eps}: sure because of a missing contact')
                if not r['sure']:
                    for eps1 in (0.0, 0.11, 1.0) if eps else (0.03, 0.5):
                        check(not judge(p, eps=eps, eps1=eps1)['sure'], f'{name}, eps {eps}, eps1 {eps1}: sure because of eps1')
    finally:
        PR._with_train, PR._hidden_contacts = row, hidden
    check(seen > 100 and fired > 100 and lets > 50, f'the lists must have rows of bounces, missing contacts, and such lists with a let: {seen}, {fired}, {lets}')
    print(f'  invariants: {seen} readings with a row of bounces, {fired} that a missing contact moves, {lets} with a missing contact and a let or a fault')


def random_point(rng, tap, again=0.0):
    """(winner, contacts, time of the end): a rally of 3 to 9 hits and one of the endings of padel, then a knock of the dead
    ball over the net with the chance `tap`, and with the chance `again` after that one a second knock from the other side,
    into the net. It may begin anywhere, so no contact is marked as the serve."""
    t, cs, by = 0.0, [], rng.choice(PR.TEAMS)
    p = bare([])
    n = rng.randint(3, 9)
    for i in range(n):
        y = half_y(p, by, rng.uniform(1.5, 8.0))
        cs.append(con(t, 'racket', rng.uniform(1, 9), y, by))
        if i == n - 1:
            break
        opp = PR.other_team(by)
        if rng.random() < 0.7:                               # a bounce, sometimes the glass, then the answer
            cs.append(con(t + 0.6, 'floor', rng.uniform(1, 9), half_y(p, opp, rng.uniform(2, 8))))
            if rng.random() < 0.3:
                cs.append(con(t + 0.9, 'glass', rng.uniform(1, 9), half_y(p, opp, 0.0)))
            t += rng.uniform(1.1, 1.8)
        else:
            t += rng.uniform(0.5, 1.0)
        by = opp
    opp, x = PR.other_team(by), rng.uniform(1, 9)
    end = rng.choice(('winner', 'winner', 'glass winner', 'not returned', 'net', 'out', 'glass', 'own floor'))
    if end == 'winner':
        d = rng.uniform(3, 8)
        cs += [con(t + 0.7, 'floor', x, half_y(p, opp, d)), con(t + 1.4, 'floor', x, half_y(p, opp, d - 1.5))]
    elif end == 'glass winner':
        cs += [con(t + 0.7, 'floor', x, half_y(p, opp, 2.0)), con(t + 0.9, 'glass', x, half_y(p, opp, 0.0)), con(t + 1.6, 'floor', x, half_y(p, opp, 3.0))]
    elif end == 'not returned':                              # one bounce, and then a player stops the dead ball
        cs += [con(t + 0.7, 'floor', x, half_y(p, opp, rng.uniform(3, 8)))]
    elif end == 'net':
        cs += [con(t + 0.4, 'net', x, 10.0, z=0.5, sz=0.05), con(t + 0.7, 'floor', x, half_y(p, by, 9.0)), con(t + 1.0, 'floor', x, half_y(p, by, 8.5))]
    elif end == 'out':
        cs += [con(t + 1.2, 'floor', x, half_y(p, opp, -1.0))]
    elif end == 'glass':
        cs += [con(t + 0.8, 'glass', x, half_y(p, opp, 0.0)), con(t + 1.1, 'floor', x, half_y(p, opp, 1.5))]
    else:
        cs += [con(t + 0.3, 'floor', x, half_y(p, by, 8.0)), con(t + 0.8, 'floor', x, half_y(p, by, 8.5))]
    win = by if end in ('winner', 'glass winner', 'not returned') else opp
    stop = cs[-1]['t'] + (0.6 if end == 'not returned' else 0.0)
    if rng.random() < tap:
        who, t = rng.choice(PR.TEAMS), stop + rng.uniform(0.4, 1.5)
        cs += [con(t, 'racket', x, half_y(p, who, 3.0), who), con(t + 0.7, 'floor', x, half_y(p, PR.other_team(who), 5.0))]
        if again and rng.random() < again:
            who, t = PR.other_team(who), t + 0.7 + rng.uniform(0.3, 0.8)
            cs += [con(t, 'racket', 5.0, half_y(p, who, 4.0), who), con(t + 0.4, 'net', 5.0, 10.0, z=0.4, sz=0.03), con(t + 0.7, 'floor', 5.0, half_y(p, who, 9.0))]
    return win, cs, stop


def with_errors(rng, cs, miss, fake, swap):
    """Contacts dropped, invented and swapped at these rates, and the chances stated as the rates are: a finder that is
    honest about itself. `conf` 1 - fake, the kind 1 - swap, `link_p` 1 - miss."""
    out = []
    for i, c in enumerate(cs):
        if i and rng.random() < fake:                        # an invented contact, somewhere in the flight before this one
            a, u = cs[i - 1], rng.uniform(0.2, 0.8)
            out.append(con(a['t'] + u * (c['t'] - a['t']), rng.choice(('racket', 'floor')), rng.uniform(1, 9), a['y'] + u * (c['y'] - a['y'])))
        if rng.random() < miss:
            continue
        c = dict(c)
        c.pop('who', None)                                   # the finder knows the team from the place alone
        if rng.random() < swap:
            c['kind'] = {'floor': 'racket', 'racket': 'floor', 'glass': 'fence', 'fence': 'glass', 'net': 'fence'}[c['kind']]
        for k in ('x', 'y'):
            c[k] += rng.gauss(0.0, c['s' + k])
        out.append(c)
    for c in out:
        k2 = {'floor': 'racket', 'racket': 'floor', 'glass': 'fence', 'fence': 'net', 'net': 'fence'}[c['kind']]
        c.update(conf=1.0 - fake, link_p=1.0 - miss, kind_probs={c['kind']: 1.0 - swap, k2: swap})
    return out


BINS = ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 0.99), (0.99, 1.01))
RATES = ((0.01, 0.01, 0.005), (0.03, 0.03, 0.01), (0.06, 0.05, 0.02))


def calibration(rates, eps, stop_known, n, seed, again=0.0, say=False, tap=0.4, rules=PR, bins=BINS, eps1=None):
    """{bin: [points, right, sum of the stated chance]}"""
    rng, out = random.Random(seed), {b: [0, 0, 0.0] for b in bins}
    for _ in range(n):
        win, cs, end = random_point(rng, tap, again)
        p = bare(with_errors(rng, cs, *rates), link_p=1.0 - rates[0], miss_rate=1.0)
        p.pop('played_on')
        if say:
            p = with_statements(p)
        if stop_known:
            p.update(t_stop=end + rng.gauss(0.2, 0.05), t_stop_s=0.05)
        r = rules.evaluate_point(p, **{k: v for k, v in (('eps', eps), ('eps1', eps1)) if v is not None})
        if r['winner']:
            top = r['p_win'][r['winner']]
            for b in bins:
                if b[0] <= top < b[1]:
                    out[b][0] += 1
                    out[b][1] += r['winner'] == win
                    out[b][2] += top
    return out


def too_sure(n, right, tot):
    """How many standard errors the share of right calls lies under what the calls state (over 0: they say too much)."""
    p = tot / n
    return (p - right / n) / math.sqrt(max(p * (1.0 - p), 1e-9) / n)


def soft_settings():
    """Every setting of the soft-call test: (rates, eps, t_stop known, statements, share of points with a knock of the dead ball
    after the end, chance of a second knock after a first)."""
    return [(rates, eps, stop, say, tap, again) for rates in RATES for eps in (None, 0.005) for stop in (False, True) for say in (False, True)
            for tap, again in ((0.0, 0.0), (0.2, 0.0), (0.2, 0.3), (0.4, 0.0), (0.4, 0.3))]


def _soft(job):
    rates, eps, stop, say, tap, again, n, seed, *eps1 = job
    return calibration(rates, eps, stop, n, seed, again, say, tap, eps1=eps1[0] if eps1 else None)


def test_soft_calls():
    """No group of calls, from 0.5 to 1.0, is right less often than it says, for a finder that is honest about its errors.
    The rules may say too little (what they leave open counts as a coin, and many a missed contact does not change the
    winner). For the calls at about 0.9 that has a bound too, which pins it."""
    print('  dropped/invented/swapped  eps    t_stop statements knock second knock | stated, right, count from 0.5 to 1.0')
    # half of the settings, in which each pair of values meets
    jobs = [(*x, 700, 5100 + i) for i, x in enumerate(soft_settings()) if (x[2] + x[3] + (x[5] > 0.0) + (x[1] is None)) % 2 == 0]
    # with eps1 at about its true value: the share of points with a knock times the chance of a second one
    jobs += [(rates, 0.005, stop, False, tap, 0.3, 700, 5900 + i, eps1) for i, (rates, stop, tap, eps1) in enumerate(
        (r, st, *x) for r in RATES for st in (False, True) for x in ((0.4, 0.12), (0.2, 0.06)))]
    with concurrent.futures.ProcessPoolExecutor(3) as pool:
        results = list(pool.map(_soft, jobs))
    for (rates, eps, stop, say, tap, again, _, _, *eps1), c in zip(jobs, results):
        print(f'  {str(rates):24s} {str(eps):6s} {str(stop):6s} {str(say):5s} {tap} {again} {"eps1 " + str(eps1[0]) if eps1 else ""} | ' + ' '.join(f'{t / n:.2f} {k / n:.2f} {n:3d};' if n else '-;' for n, k, t in c.values()))
        for b, (n, right, tot) in c.items():
            if n >= 30:
                check(too_sure(n, right, tot) <= 2.5, f'{rates} eps {eps} eps1 {eps1} t_stop {stop} statements {say} knock {tap} second knock {again}: says {tot / n:.3f}, right {right / n:.3f} of {n}')
        n, right, tot = [sum(v) for v in zip(c[(0.8, 0.9)], c[(0.9, 0.95)])]
        check(n >= 50 and right / n <= tot / n + 0.13 + 2 * math.sqrt(0.09 / n), f'{rates} eps {eps} t_stop {stop} knock {tap}: at about 0.9 it says too little by more than it did: {n} {right / n:.3f} {tot / n:.3f}')


def main_table():
    for caps in ('present', 'raised'):
        for rally in RALLIES:
            print(f'\ncaps {caps}, rally of {rally}: wrong / right / open')
            for cls, items in attacks(rally).items():
                row = []
                for eps, stop, say in ((None, 0, 0), (0.002, 0, 0), (0.002, 1, 0), (0.002, 1, 1)):
                    v = []
                    for _, win, p, t in items:
                        q = stated(p, caps)
                        if stop:
                            q.update(t_stop=t, t_stop_s=0.05)
                        v.append(verdict(PR.evaluate_point(with_statements(q) if say else q, eps=eps), win))
                    row.append('/'.join(str(v.count(k)) for k in ('wrong', 'right', 'open')))
                print(f'  {cls:62s} ' + ' '.join(f'{x:>9s}' for x in row))


if __name__ == '__main__':
    if 'table' in sys.argv[1:]:
        main_table()
        raise SystemExit
    for _name, _f in list(globals().items()):
        if _name.startswith('test_'):
            _f()
    print(f'ok {CHECKS} checks')
