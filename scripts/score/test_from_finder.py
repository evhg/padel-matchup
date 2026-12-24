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
    q, s = run(finder(cs, unseen=gap), unseen='outside_links')
    check(any(c['kind'] == 'unseen' for c in q['contacts']) and not s['sure'], 'no link_p, so the gap stays')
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


def test_picture():
    fr = lambda u1, u2: [{'t': 103.00, 'u': u1, 'v': 1000.0, 'd': 20.0}, {'t': 103.0167, 'u': u2, 'v': 1000.0, 'd': 20.0}]
    check(run(finder(rally(), frames=fr(3700, 3790)))[0].get('ball_left_picture') is True, 'on its way out of the picture')
    check('ball_left_picture' not in run(finder(rally(), frames=fr(3790, 3700)))[0], 'on its way in')
    check('ball_left_picture' not in run(finder(rally(), frames=fr(1000, 1090)))[0], 'in the middle')


if __name__ == '__main__':
    for name, f in list(globals().items()):
        if name.startswith('test_'):
            f()
    print(f'ok {CHECKS} checks')
