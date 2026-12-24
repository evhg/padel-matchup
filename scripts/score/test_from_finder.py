"""Tests for from_finder.py on small hand-made finder files. No film, no court.json of a match, standard library only.

usage: python3 -I scripts/score/test_from_finder.py"""
import copy
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import from_finder as FF
import point_rules as PR

CHECKS = 0


def check(ok, msg):
    global CHECKS
    CHECKS += 1
    assert ok, msg


COURT = {'accuracy': 'exact', 'accuracy_px': 6.0,
         'camera': {'f': 831.8, 'C': [5.0, 0.08, 1.75], 'ypr': [0.0, 0.0, 0.0], 'k1': 0.0, 'size': [1920, 1080]}}
LATE = 'it is late after serve_t, and a racket hit lies before it with time for a return between them'
META = {'near_team': 'a', 'server_end': 'near', 'serve_t': 100.0, 'serve_unc_s': 0.1}


def con(t, kind, x, y, z, sd=(0.02, 0.02, 0.02), conf=1.0, p=1.0, link_p=0.9999, **kw):
    c = {'t': t, 'kind': kind, 'surface': kind, 'kind_p': p, 'kind_probs': {kind: p}, 'P': [x, y, z], 'err_m': list(sd),
         'conf': conf, 'link_p': link_p, 'wall_side': None}
    c.update(kw)
    return c


def finder(contacts, unseen=(), after=0.9999, t1=106.0, followed=2.0, frames=()):
    last = contacts[-1]['t'] if contacts else 99.0
    tail = None if after is None else {'t0': last, 't1': last + followed, 'link_p': after}
    return {'film': {'width': 3840, 'height': 2160, 'fps': 60.0},
            'spans': [{'t0': 99.0, 't1': t1, 'frames': list(frames), 'contacts': contacts, 'link_after': tail, 'unseen': [list(u) for u in unseen]}]}


def rally():
    """Near (A) serves from the right, the ball bounces in the box, far (B) hits it back long: out. A wins."""
    return [con(100.0, 'racket', 7.5, 2.0, 1.0), con(100.6, 'floor', 2.5, 14.0, 0.033), con(101.0, 'racket', 2.5, 18.0, 1.0),
            con(102.0, 'glass', 5.0, 0.033, 2.0, wall_side='near', surface='glass near')]


def run(f, meta=META, court=COURT, **kw):
    p = FF.from_finder(f, court, meta, **kw)
    return p, PR.evaluate_point(p)


def test_clean():
    f = finder(rally())
    keep = copy.deepcopy(f)
    p, r = run(f)
    check(f == keep, 'the finder file is not changed')
    check(r['sure'] and r['winner'] == 'A' and r['reason'] == 'glass_or_fence_before_floor', f'a perfect list is sure: {r}')
    c = p['contacts'][1]
    check((c['x'], c['y'], c['sx'], c['sy'], c['link_p'], c['conf']) == (2.5, 14.0, 0.02, 0.02, 0.9999, 1.0), f'values go over as they are: {c}')
    check([q['is_serve'] for q in p['contacts']] == [True, False, False, False], 'one serve')
    check(p['ends'] == {'near': 'A', 'far': 'B'} and p['server'] == {'team': 'A'}, 'teams')
    check(abs(p['frame_dt'] - 1 / 60) < 1e-9 and p['link_p'] == 0.9999 and p['followed_for'] == 2.0, 'film rate and what comes after')
    check('played_on' not in p and 'exited_court' not in p and 'played_on' in p['adapter']['not_given'], 'what the finder cannot say')
    p, r = run(f, dict(META, near_team='b'))
    check(r['sure'] and r['winner'] == 'B', 'the other team at the near end')
    p, r = run(f, dict(META, played_on=True))
    check(p['played_on'] is True and not r['sure'], 'facts of the point go over')
    p, r = run(f, {k: v for k, v in META.items() if k != 'near_team'})
    check(not r['sure'] and any('ends' in m for m in r['missing']), 'no ends, no call')


def test_link_p():
    """A missing link_p is "not given": the call is not sure and the rules say why."""
    for i in range(4):
        cs = rally()
        del cs[i]['link_p']
        p, r = run(finder(cs))
        check('link_p' not in p['contacts'][i] and 'miss_rate' not in p, f'contact {i}: nothing filled in')
        check(not r['sure'] and any('miss_rate' in m for m in r['missing']), f'contact {i}: not sure, with the reason: {r["missing"]}')
        check(any('link_p' in w for w in p['adapter']['not_given']), 'it is listed')
    cs = rally()
    cs[2]['link_p'] = 0.8
    p, r = run(finder(cs))
    check(not r['sure'] and r['p_win']['A'] < 0.99, 'a low link_p counts')
    p, r = run(finder(rally(), after=None))
    check('link_p' not in p and 'followed_for' not in p and r['sure'], 'the stretch after the end does not matter to a point that ended')
    cs = rally()[:2]
    p, r = run(finder(cs, after=None))
    check(not r['sure'] and r['reason'] == 'unknown', 'but it does to a ball that is still in play')


def test_worst_miss_rate():
    """miss_rate 1.0 stands for "every stretch says its own link_p": it never makes a call surer than any other value."""
    p, r = run(finder(rally()))
    check(p['miss_rate'] == 1.0, 'the worst value')
    for mr in (0.0, 0.01, 0.5):
        q = PR.evaluate_point(p, miss_rate=mr)
        check(q['p_win'] == r['p_win'] and q['sure'] == r['sure'], 'the rules do not read it when each contact has its link_p')
    p, r = run(finder(rally()[:2], after=None))
    check(max(r['p_win'].values()) <= max(PR.evaluate_point(p, miss_rate=0.0)['p_win'].values()) + 1e-9, 'and where they do, it is the most careful one')


def test_unseen():
    p, r = run(finder(rally()[:3], unseen=[(101.2, 106.0)], after=0.9999, followed=0.2), unseen='all')
    check(p['contacts'][-1]['kind'] == 'unseen' and abs(p['contacts'][-1]['duration'] - 4.8) < 1e-9, 'an unseen stretch at the end goes over')
    check(not r['sure'] and r['reason'] == 'unknown' and any('unseen gap' in m for m in r['missing']), f'and the call is open: {r["missing"]}')
    check(abs(p['followed_for'] - 0.2) < 1e-9, 'followed until it was lost')
    q, s = run(finder(rally()[:3], unseen=[(101.2, 106.0)], after=0.9999, followed=0.2), unseen='outside_links')
    check(q['contacts'][-1]['kind'] == 'unseen' and s['reason'] == 'unknown', 'also when only the gaps outside a link are told: this one is outside')
    gap = [(101.3, 101.5)]
    p, r = run(finder(rally(), unseen=gap), unseen='all')
    q, s = run(finder(rally(), unseen=gap))
    check(not r['sure'] and s['sure'], 'a gap inside a stretch with its own link_p: told twice, or once')
    check([c['kind'] for c in q['contacts']] == ['racket', 'floor', 'racket', 'glass'], 'the gap is left out')
    cs = rally()
    del cs[3]['link_p']
    for kw in ({}, dict(unseen='outside_links')):             # the default is outside_links
        q, s = run(finder(cs, unseen=gap), **kw)
        check(any(c['kind'] == 'unseen' for c in q['contacts']) and not s['sure'] and q['adapter']['unseen'] == 'outside_links', f'no link_p, so the gap stays {kw}')
    p, _ = run(finder(rally(), unseen=[(100.5, 100.7), (100.65, 100.8), (99.0, 99.9)]), unseen='all')
    g = [(round(c['t'], 3), round(c['t_end'], 3)) for c in p['contacts'] if c['kind'] == 'unseen']
    check(g == [(100.5, 100.6), (100.6, 100.8)], f'joined, cut at the contact inside, nothing before the serve: {g}')
    check(p['contacts'][2]['kind'] == 'floor', 'the first part comes before the contact')
    p, _ = run(finder(rally(), unseen=[(101.9, 102.3)]), unseen='all')
    check(p['followed_for'] == 0.0, 'lost at the last contact: not followed')
    one = [(101.3, 101.3 + 2 / 60)]                          # one missed frame at 60 frames a second
    for mode in FF.UNSEEN_MODES:
        p, r = run(finder(rally(), unseen=one), unseen=mode)
        check(r['sure'] and all(c['kind'] != 'unseen' for c in p['contacts']), f'one missed frame is not a gap ({mode})')
    p, r = run(finder(rally(), unseen=[(101.3, 101.3 + 3 / 60)]), unseen='all')
    check(not r['sure'] and any(c['kind'] == 'unseen' for c in p['contacts']), 'two missed frames are one')


def test_line():
    """A bounce on the back line of the service box (y = 16.95): the place decides nothing, whatever else is certain."""
    for y, sd, sure in ((16.95, 0.02, False), (16.90, 0.05, False), (16.80, 0.05, True)):
        cs = [con(100.0, 'racket', 7.5, 2.0, 1.0), con(100.6, 'floor', 2.5, y, 0.033, sd=(0.02, sd, 0.02)), con(101.5, 'floor', 2.5, 18.5, 0.033)]
        p, r = run(finder(cs))
        check(p['contacts'][1]['sy'] == sd, 'the error goes over as stated')
        check(r['sure'] is sure, f'y={y} sd={sd}: {r["sure"]} {r["missing"]}')
        if not sure:
            check(any('far service line' in m for m in r['missing']), f'the line is named: {r["missing"]}')
    cs = [con(100.0, 'racket', 7.5, 2.0, 1.0), con(100.6, 'floor', 2.5, 16.8, 0.033), con(101.5, 'floor', 2.5, 18.5, 0.033)]
    del cs[1]['err_m']
    p, r = run(finder(cs))
    c = p['contacts'][1]
    check(c['std_from'] == 'court file' and c['sy'] > 0.3 and c['sx'] < 0.2 and not r['sure'], f'no error from the finder: that of the court file, at the far line large in depth: {c}')
    p, r = run(finder(cs), court=None)
    check('sy' not in p['contacts'][1] and not r['sure'] and any('std' in m for m in r['missing']), 'no court file: not given')
    p, r = run(finder(cs), court=dict(COURT, accuracy='coarse'))
    check('sy' not in p['contacts'][1] and not r['sure'], 'a coarse court gives no error for a line call')
    del cs[1]['P']
    p, r = run(finder(cs))
    check('x' not in p['contacts'][1] and not r['sure'] and any('position' in m for m in r['missing']), 'no place: not given')


def test_place_error():
    c = con(100.0, 'floor', 5.0, 3.0, 0.033)
    a, b = FF.place_error(COURT, c, [5.0, 3.0, 0.033]), FF.place_error(COURT, c, [5.0, 17.0, 0.033])
    check(b[1] > 10 * a[1] and b[0] < b[1], f'depth is worse far away and worse than across: {a} {b}')
    px = math.hypot(6.0, FF.TRACK_PX) / 2                       # the camera is of a picture half as wide
    z, h = 17.0 - 0.08, 1.75 - 0.033
    check(abs(b[1] - px * z * z / (831.8 * h)) < 0.02 * b[1], f'it is the size that a level camera gives: {b[1]}')
    side = FF.place_error(COURT, con(100.0, 'glass', 0.033, 10.0, 1.0, wall_side='left', surface='glass left'), [0.033, 10.0, 1.0])
    check(side is not None and side[0] == FF.SURFACE_SD and side[1] > side[2], f'along a side wall: {side}')
    check(FF.place_error(COURT, con(100.0, 'racket', 5, 5, 1), [5, 5, 1]) is None, 'a racket touches no known surface')
    check(FF.place_error(dict(COURT, drift=[{'t0': 0, 't1': 50, 't': 25, 'ypr_delta': [0, 0, 0], 'err_px': 6}]), c, [5, 3, 0.033]) is None, 'no camera at that time')


def test_hitter():
    """20 cm from the net plane nobody can say from the place alone which team hit the ball."""
    cs = rally()
    cs[2] = con(101.0, 'racket', 2.5, 10.2, 1.0)
    p, r = run(finder(cs))
    who = p['contacts'][2]['who']
    check(abs(who['A'] + who['B'] - 1) < 1e-9 and 0.25 < who['A'] < 0.35, f'the far team by y, with a large doubt: {who}')
    check(not r['sure'] and any('hitter uncertain' in m for m in r['missing']), f'not sure, and it says why: {r["missing"]}')
    cs[2] = con(101.0, 'racket', 2.5, 12.0, 1.0, sd=(0.1, 1.5, 0.1))
    check(0.05 < run(finder(cs))[0]['contacts'][2]['who']['A'] < 0.15, 'a large error in y counts')
    del cs[2]['err_m']
    p, r = run(finder(cs))
    check('who' not in p['contacts'][2] and not r['sure'] and any('which team hit' in w for w in p['adapter']['not_given']), 'no error: the team is not given')


def test_conf_and_kind():
    cs = rally()
    del cs[2]['conf']
    p, r = run(finder(cs))
    check(p['contacts'][2]['conf'] is None and not r['sure'] and any('conf' in m for m in r['missing']), 'no conf is a doubt, not a certainty')
    cs = rally()
    cs[3]['kind_probs'] = {'glass': 0.9, 'floor': 0.08}
    p, r = run(finder(cs))
    check(abs(p['contacts'][3]['kind_probs']['other'] - 0.02) < 1e-9 and not r['sure'], f'what the finder keeps back is not shared out: {p["contacts"][3]}')
    del cs[3]['kind_probs'], cs[3]['kind_p']
    p, r = run(finder(cs))
    check(not r['sure'] and any('kind' in w for w in p['adapter']['not_given']), 'no chance of the kind')


def test_serve():
    before = [con(99.2, 'floor', 7.5, 1.8, 0.033), con(99.75, 'racket', 7.5, 1.9, 0.9)]
    p, r = run(finder(before + rally()))
    check(p['adapter']['before_serve'] == [0, 1] and p['adapter']['serve'] == 2 and p['contacts'][0]['t'] == 100.0 and r['sure'], 'the bounces before the serve are left out')
    p, r = run(finder(rally()[1:], unseen=[(99.0, 100.3)]))
    check(p['adapter']['serve'] is None and not any(c.get('is_serve') for c in p['contacts']), 'no contact is made a serve')
    check(p['contacts'][0] == {'t': 100.0, 'kind': 'unseen', 'duration': 100.3 - 100.0, 't_end': 100.3} and not r['sure'], 'the gap counts from the time of the serve')
    p, r = run(finder(rally()[1:]))
    check(p['contacts'][0]['kind'] == 'unseen' and 'duration' not in p['contacts'][0] and not r['sure'], 'a serve that was missed with no mark is a gap of no known length')
    p, r = run(finder(rally()), dict(META, server_end='far'))
    check(p['adapter']['serve'] is None, 'a hit at the wrong end is not the serve')
    p, r = run(finder(rally()), dict(META, serve_t=100.4))
    check(p['adapter']['serve'] is None, 'a hit 4 errors away is not the serve')
    p, r = run(finder([]))
    check(not r['sure'] and r['winner'] is None and 'miss_rate' not in p, 'no contacts, no call')
    try:
        run(finder(rally()), dict(META, serve_t=500.0))
        check(False, 'a serve outside the file must raise')
    except ValueError:
        check(True, '')


def test_serve_place_and_time():
    """A rally hit of the serving team near serve_t: as a serve it would make a fault of a winner. Nothing tells it from a real
    serve that is late against serve_t when the finder saw nothing before it, so then the call stays open."""
    out = {'v_out': [-3.0, 14.0, 2.0]}
    deep = [con(101.1, 'racket', 7.5, 2.0, 1.0, **out), con(101.8, 'floor', 2.5, 18.0, 0.033), con(102.5, 'floor', 2.5, 19.2, 0.033)]      # the third hit, a winner of A
    wall = [con(101.1, 'racket', 7.5, 2.0, 1.0, **out), con(101.7, 'floor', 1.5, 14.0, 0.033), con(102.0, 'fence', 0.033, 15.0, 1.0, wall_side='left', surface='fence left'),
            con(102.6, 'floor', 1.5, 16.0, 0.033)]
    for name, cs in (('1A, 1B: deep', deep), ('1C: into the box and the fence', wall)):
        for conf, kind, link in ((1.0, 1.0, 0.9999), (0.9999, 0.9999, 0.9999), (0.999, 0.999, 0.9995), (0.97, 0.98, 0.999)):
            for n in (1, 2):
                for played_on in (None, False):
                    q = [dict(c, conf=conf, kind_p=kind, kind_probs={c['kind']: kind}, link_p=link) for c in cs]
                    p, r = run(finder(q, after=link, t1=110.0), dict(META, serve_unc_s=0.4, serve_number=n, serve_side='R', played_on=played_on))
                    check(p['adapter']['serve'] == 0 and not r['sure'] and r['p_win']['B'] <= 0.75, f'{name}, conf {conf}, serve {n}: {p["adapter"]} {r["p_win"]}')
                    check(p['contacts'][0]['kind'] == 'unseen' and 'duration' not in p['contacts'][0] and p['contacts'][1]['finder_i'] == 0, 'a gap of no known length comes before it')
                    # an earlier racket hit of the point is in the list, with time for a return between them: this one is not the serve
                    for own in ([con(99.9, 'racket', 7.5, 2.0, 1.0)], [con(99.9, 'racket', 7.5, 2.0, 1.0), con(100.5, 'floor', 2.5, 14.0, 0.033)]):
                        p, r = run(finder(own + q, after=link, t1=110.0), dict(META, serve_t=100.6, serve_unc_s=0.4, serve_number=n, serve_side='R', played_on=played_on))
                        check(p['adapter']['serve'] == 0 and p['contacts'][0]['t'] == 99.9 and p['adapter']['serve_refused'] == [(len(own), LATE)]
                              and not r['sure'], f'{name}, after a hit: {p["adapter"]} {r["p_win"]}')
    # its place does not fit a serve: refused however late it is
    p, r = run(finder([dict(deep[0], P=[7.5, 4.5, 1.0])] + deep[1:], t1=110.0), dict(META, serve_unc_s=0.4))
    check(p['adapter']['serve'] is None and 'service line' in p['adapter']['serve_refused'][0][1] and not r['sure'], f'late and in front of the service line: {p["adapter"]}')
    # a real serve that is late against serve_t, as far as the error of serve_t goes: the second fault is not lost, whatever
    # is played after it. With an own tap before it (the ball comes down on the own half) it is the serve too
    after = [con(101.6 + 0.6 * i, kind, 5.0, y, z) for i, (kind, y, z) in enumerate(
        [('racket', 18.5, 1.0), ('floor', 5.0, 0.033), ('racket', 4.0, 1.0), ('floor', 15.0, 0.033), ('racket', 16.0, 1.0), ('floor', 5.0, 0.033), ('racket', 4.0, 1.0), ('floor', 15.0, 0.033), ('racket', 16.0, 1.0)])]
    after += [con(106.8, 'net', 5.0, 10.0, 0.4), con(107.1, 'floor', 5.0, 11.0, 0.033)]
    taps = [con(99.4, 'racket', 7.5, 1.9, 0.9), con(99.7, 'floor', 7.5, 1.9, 0.033)]
    for late in (0.0, 0.2, 0.34, 0.36, 0.4, 0.8, 1.19):
        for before in ([], taps):
            for link in (1.0, 0.9999):
                cs = [dict(c, link_p=link) for c in before + [con(100.0 + late, 'racket', 7.5, 2.0, 1.0, **out), con(100.64 + late, 'floor', 2.5, 18.0, 0.033)] + [dict(c, t=c['t'] + late) for c in after]]
                p, r = run(finder(cs, after=link, t1=112.0), dict(META, serve_unc_s=0.4, serve_number=2, serve_side='R', played_on=False, eps=0.002))
                check(p['adapter']['serve'] == len(before) and not (r['sure'] and r['winner'] == 'A') and r['p_win']['A'] < 0.6, f'second serve {late} s after serve_t, then played on: {p["adapter"]} {r["p_win"]}')
                p, r = run(finder(cs[:len(before) + 2], after=link, t1=112.0), dict(META, serve_unc_s=0.4, serve_number=2, serve_side='R', played_on=False))
                check(r['winner'] == 'B' and r['p_win']['B'] > 0.7 and r['sure'] is (late < 0.35), f'second serve {late} s after serve_t, long: {r["p_win"]}')
    p, _ = run(finder([con(101.21, 'racket', 7.5, 2.0, 1.0, **out)], t1=110.0), dict(META, serve_unc_s=0.4))
    check(p['adapter']['serve'] is None, 'over 3 errors after serve_t')
    # in front of the service line
    for y, serve in ((3.4, 0), (3.7, None), (9.0, None)):
        cs = rally()
        cs[0]['P'][1] = y
        check(run(finder(cs))[0]['adapter']['serve'] == serve, f'hit from y = {y}')
    # a hit of the other team lies before it: the point was under way. The own taps before the serve do not count
    meta = dict(META, serve_unc_s=0.4)
    back = [con(99.4, 'racket', 2.5, 18.0, 1.0)]
    p, r = run(finder(back + rally()), meta)
    check(p['adapter']['serve'] is None and 'before it' in p['adapter']['serve_refused'][0][1] and not r['sure'], f'a hit of the point before it: {p["adapter"]}')
    own = [con(99.4, 'racket', 7.5, 1.9, 0.9), con(99.7, 'floor', 7.5, 1.9, 0.033)]
    p, r = run(finder(own + rally()), meta)
    check(p['adapter']['serve'] == 2 and r['sure'], f'the server taps the ball first: {p["adapter"]}')
    # no error of serve_t, or no place, or no end: no serve
    for new in ({'serve_unc_s': None}, {'serve_unc_s': 0.0}, {'server_end': None}):
        p, r = run(finder(rally()), dict(META, **new))
        check(p['adapter']['serve'] is None and not any(c.get('is_serve') for c in p['contacts']) and not r['sure'], f'{new}: no contact is the serve')
        for gap in ((100.7, 101.2), (99.5, 100.3), (99.2, 99.6)):
            for mode in FF.UNSEEN_MODES:
                p, r = run(finder(rally()[:2], unseen=[gap], after=None), dict(META, **new), unseen=mode)
                check(p['adapter']['serve'] is None and any(c['kind'] == 'unseen' for c in p['contacts']) and not r['sure'], f'{new}, with a gap {gap}: {p["contacts"]}')
    check(any('serve_unc_s' in w for w in run(finder(rally()), dict(META, serve_unc_s=None))[0]['adapter']['not_given']), 'and it is listed')
    cs = rally()
    del cs[0]['P']
    check(run(finder(cs))[0]['adapter']['serve'] is None, 'a hit with no place is not the serve')


def test_left_out_contact():
    """A ball in the hand is left out. What the finder says of the stretch before it must not get lost with it."""
    meta = dict(META, serve_unc_s=0.4)
    cs = [con(100.1, 'floor', 5.0, 5.0, 0.033), con(100.5, 'racket', 7.5, 2.0, 1.0, how='held', link_p=0.05), con(101.2, 'floor', 5.0, 15.0, 0.033)]
    p, r = run(finder(cs, unseen=[(100.15, 100.45)]), meta)
    gaps = [(c['t'], c['t_end']) for c in p['contacts'] if c['kind'] == 'unseen' and 't_end' in c]
    check(gaps == [(100.15, 100.45)] and not r['sure'], f'the gap before it stays: {p["contacts"]}')
    check(abs(p['contacts'][-1]['link_p'] - 0.05 * 0.9999) < 1e-9 and p['contacts'][0].get('link_p', 0.9999) == 0.9999, 'and its link_p goes on to the next contact, once')
    p, _ = run(finder(cs, unseen=[(100.7, 101.0)]), meta)
    check(not any('t_end' in c for c in p['contacts']), 'a gap after it has its own link_p')
    del cs[1]['link_p']
    p, _ = run(finder(cs, unseen=[(100.15, 100.45), (100.7, 101.0)]), meta)
    gaps = [(c['t'], c['t_end']) for c in p['contacts'] if 't_end' in c]
    check(gaps == [(100.15, 100.45), (100.7, 101.0)], f'no link_p before it takes the one after it away too: both gaps stay: {gaps}')
    p, _ = run(finder(cs), meta)
    check('link_p' not in p['contacts'][-1] and 'miss_rate' not in p, 'no link_p before it: none for the longer stretch')
    cs = [con(100.1, 'floor', 5.0, 5.0, 0.033), con(100.5, 'racket', 7.5, 2.0, 1.0, how='held', link_p=0.05)]
    p, _ = run(finder(cs), meta)
    check(len([c for c in p['contacts'] if c['kind'] != 'unseen']) == 1 and abs(p['link_p'] - 0.05 * 0.9999) < 1e-9, 'the last contact is left out: the stretch after the list')


def test_followed_for():
    """The ball is followed until the first gap that nothing prices."""
    cs = rally()[:2]
    f = finder(cs, unseen=[(100.7, 102.5)])
    check(abs(run(f)[0]['followed_for'] - 2.0) < 1e-9, 'link_after has a link_p, which prices the gap')
    f['spans'][0]['link_after']['link_p'] = None
    for kw in ({}, dict(unseen='all')):
        p, r = run(f, **kw)
        check(abs(p['followed_for'] - 0.1) < 1e-9 and not r['sure'], f'no link_p: until the gap {kw}: {p["followed_for"]}')


def test_short_gaps():
    """One missed frame is no gap, at 60 frames a second. At 30 it is 0.067 s, in which a bounce fits."""
    for fps, frames, gap in ((60.0, 2, False), (60.0, 3, True), (30.0, 2, True), (240.0, 2, False), (240.0, 3, True), (25.0, 2, True)):
        f = finder(rally(), unseen=[(101.3, 101.3 + frames / fps)])
        f['film']['fps'] = fps
        p, _ = run(f, unseen='all')
        check(any(c['kind'] == 'unseen' for c in p['contacts']) is gap, f'{frames} frame times at {fps}')
    f = finder(rally(), unseen=[(101.3, 101.32)])
    del f['film']['fps']
    check(any(c['kind'] == 'unseen' for c in run(f, unseen='all')[0]['contacts']), 'no frame rate: every gap counts')


def test_mixed_contact():
    """A bounce that may be a racket: its place is a place on the floor, so nobody knows which team would have hit it."""
    for err in ({}, {'err_m': None}):
        cs = rally()
        cs[2] = dict(con(101.0, 'floor', 5.0, 9.6, 0.033, p=0.5), kind_probs={'floor': 0.5, 'racket': 0.48}, **err)
        p, r = run(finder(cs))
        check(p['contacts'][2]['who'] == {'A': 0.0, 'B': 0.0} and not r['sure'], f'not told from the floor place: {p["contacts"][2]}')
        check(PR._resolve_who(p['contacts'][2], p['ends'], None)[0]['unknown'] == 1.0, 'and the rules read it as unknown')


def test_not_a_serve():
    """A ball in the hand is not a serve, and no hit of the rally either."""
    flies, drops = {'v_out': [-5.0, 15.0, 2.0]}, {'v_out': [0.0, 0.5, -0.6]}
    held = con(99.9, 'racket', 7.5, 1.9, 1.1)
    for name, c, nxt in (('marked by the finder', dict(held, how='held'), []), ('no speed towards the net', dict(held, **drops), []),
                         ('bounces on the half of the server', held, [con(99.95, 'floor', 7.5, 2.0, 0.033)])):
        late = [dict(q, t=q['t'] + 0.15) for q in rally()]    # the true serve is farther from serve_t than the ball in the hand
        late[0].update(flies)
        p, r = run(finder([c] + nxt + late))
        check(p['adapter']['serve'] == 1 + len(nxt) and p['adapter']['serve_refused'][0][0] == 0 and r['sure'], f'{name}: the next one is the serve: {p["adapter"]}')
        p, r = run(finder([c] + nxt + late[1:]))
        check(p['adapter']['serve'] is None and all(q.get('finder_i') != 0 for q in p['contacts']) and not r['sure'], f'{name}: no serve, and it is no hit')
    p, _ = run(finder([dict(rally()[0], **flies)] + rally()[1:]))
    check(p['adapter']['serve'] == 0 and p['adapter']['serve_refused'] == [], 'a serve that flies over the net')
    net = [dict(rally()[0], v_out=[-3.0, 14.0, 1.9]), con(100.5, 'net', 5.0, 10.0, 0.5), con(100.8, 'floor', 5.0, 9.3, 0.033)]
    check(run(finder(net))[0]['adapter']['serve'] == 0, 'a serve into the net is a serve')


def test_passed_on():
    cs = [dict(c, untouched_p=0.999) for c in rally()]
    p, r = run(finder(cs), dict(META, t_stop=102.4, t_stop_s=0.1, eps=0.005))
    check(all(c['untouched_p'] == 0.999 for c in p['contacts']) and (p['t_stop'], p['t_stop_s'], p['eps']) == (102.4, 0.1, 0.005) and r['sure'], 'passed on')
    check('t_stop' in run(finder(rally()))[0]['adapter']['not_given'], 'and listed when it is not given')


def test_end_of_the_point():
    """eps1 goes over, and so does the speed up of a floor contact: the rules hold the next bounce against it."""
    p, r = run(finder(rally()), dict(META, eps1=0.11))
    check(p['eps1'] == 0.11, 'eps1 is passed on')
    check('eps1' not in run(finder(rally()))[0], 'and it has no default')
    cs = [dict(c, v_out=[1.0, 2.0, 3.5]) for c in rally()]
    p, _ = run(finder(cs))
    check([q.get('vz_out') for q in p['contacts']] == [None, 3.5, None, None], 'only of a floor contact')
    for bad in (None, [1.0], 'x'):
        p, _ = run(finder([dict(c, v_out=bad) for c in rally()]))
        check(all('vz_out' not in q for q in p['contacts']), f'v_out {bad!r}: not given')
    # near plays the winner: a stretch after its first bounce hides something with a chance of a half, and then the ball bounces away
    def tail(vz):
        cs, t, y, dt = rally()[:3] + [con(101.7, 'floor', 5.0, 5.0, 0.033), con(102.4, 'racket', 5.0, 4.0, 1.0)], 103.1, 14.0, 0.55
        for i in range(4):
            cs.append(con(t, 'floor', 5.0, y, 0.033, link_p=0.5 if i == 1 else 0.9999, v_out=[0.0, 2.0, vz * 4.905 * dt]))
            t, y, dt = t + dt, y + 1.1 * 0.64 ** i, dt * 0.8
        return run(finder(cs, t1=109.0))[1]
    good, bad = tail(1.0), tail(2.6)
    check(good['p_win']['A'] > 0.95 > 0.85 > bad['p_win']['A'], f'a train that fits the speed up, and one that does not: {good["p_win"]} {bad["p_win"]}')


def test_picture():
    fr = lambda u1, u2: [{'t': 103.00, 'u': u1, 'v': 1000.0, 'd': 20.0}, {'t': 103.0167, 'u': u2, 'v': 1000.0, 'd': 20.0}]
    check(run(finder(rally(), frames=fr(3700, 3790)))[0].get('ball_left_picture') is True, 'on its way out of the picture')
    check('ball_left_picture' not in run(finder(rally(), frames=fr(3790, 3700)))[0], 'on its way in')
    check('ball_left_picture' not in run(finder(rally(), frames=fr(1000, 1090)))[0], 'in the middle')
    for fps, step, left in ((60.0, 1, True), (30.0, 1, True), (25.0, 2, True), (240.0, 1, True), (240.0, 4, False), (30.0, 4, False)):
        f = finder(rally(), frames=[{'t': 103.0, 'u': 3700, 'v': 1000.0, 'd': 20.0}, {'t': 103.0 + step / fps, 'u': 3790, 'v': 1000.0, 'd': 20.0}])
        f['film']['fps'] = fps
        check((run(f)[0].get('ball_left_picture') is True) is left, f'two sights {step} frame times apart at {fps}')


if __name__ == '__main__':
    for name, f in list(globals().items()):
        if name.startswith('test_'):
            f()
    print(f'ok {CHECKS} checks')
