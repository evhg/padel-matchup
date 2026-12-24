"""Tests for point_rules.py: every rule and reason (2026 FIP Rules of Padel), B1-B6 regression tests,
Gaussian line uncertainty grid, unseen gaps, 20,000-point/level multi-seed property test with 95%
Wilson upper bounds, decode.py integration, and the 19 hand-typed owner cases.

usage: /Users/erikverspui/kicksmash/venv/bin/python scripts/score/test_point_rules.py
   or: cd scripts/score && /Users/erikverspui/kicksmash/venv/bin/python test_point_rules.py
"""
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import decode as D
import point_rules as PR

CHECKS = 0


def check(ok, msg):
    global CHECKS
    CHECKS += 1
    assert ok, msg


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol


def wilson(k, n, z=1.96):
    """95% Wilson score interval -> (p_hat, lo, hi)."""
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denom
    return p, max(0.0, center - half), min(1.0, center + half)


def mk_point(contacts, ends=None, **kw):
    p = {'ends': ends or {'near': 'A', 'far': 'B'}, 'contacts': contacts}
    p.update(kw)
    return p


def ev(point, miss_rate=0.0, **kw):
    return PR.evaluate_point(point, miss_rate=miss_rate, **kw)


def h(t, who, x, y, **kw):
    c = {'t': t, 'kind': 'racket', 'who': who, 'who_p': 1.0, 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.05}
    c.update(kw)
    return c


def sv(t=0.0, who='A', x=7.5, y=2.0, **kw):
    return h(t, who, x, y, is_serve=True, **kw)


def fl(t, x, y, **kw):
    c = {'t': t, 'kind': 'floor', 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.05}
    c.update(kw)
    return c


def gl(t, x, y, **kw):
    c = {'t': t, 'kind': 'glass', 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.05}
    c.update(kw)
    return c


def fn(t, x, y, **kw):
    c = {'t': t, 'kind': 'fence', 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.05}
    c.update(kw)
    return c


def bd(t, who, x, y, **kw):
    c = {'t': t, 'kind': 'body', 'who': who, 'who_p': 1.0, 'x': x, 'y': y, 'sx': 0.05, 'sy': 0.05}
    c.update(kw)
    return c


def nt(t, x=5.0, z=0.88, **kw):
    c = {'t': t, 'kind': 'net', 'x': x, 'y': 10.0, 'z': z, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03}
    c.update(kw)
    return c


# ================================================================ 1. Rules, reasons & B1-B6 tests
def test_rules_and_reasons():
    # --- Basic serve rules (FIP 2026 Rules 6, 7, 8, 9)
    # 1.1 Clean serve ace (two bounces in diagonal box)
    r = ev(mk_point([sv(), fl(0.6, 2.5, 14.0), fl(1.2, 2.5, 18.0)], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'serve ace: {r}')

    # 1.2 1st serve fault (Rule 7.1c) -> does NOT end point
    r = ev(mk_point([sv(), fl(0.7, 2.5, 17.8)], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'serve_fault' and r['sure'], f'1st fault: {r}')
    check(r['decode_obs']['real'] < 0.01 and approx(r['decode_obs']['win'], 0.5), f'1st fault decode_obs: {r["decode_obs"]}')

    # 1.3 2nd serve fault (Rule 7.1c + 13.1q, wrong box) -> receiver wins
    r = ev(mk_point([sv(), fl(0.7, 7.5, 14.0)], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'2nd fault wrong box: {r}')

    # 1.4 Unknown serve_number -> NOT sure
    r = ev(mk_point([sv(), fl(0.7, 2.5, 18.0)], serve_side='R'))
    check((not r['sure']) and r['reason'] == 'serve_fault' and r['missing'], f'unknown serve_number: {r}')

    # 1.5 Net serve -> in box -> no wire fence -> let (Rule 9.1a)
    r = ev(mk_point([sv(), nt(0.4), fl(0.7, 2.5, 14.0), gl(1.0, 0.0, 18.0), fl(1.4, 1.5, 18.5)],
                    serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'let' and r['sure'], f'serve let: {r}')

    # 1.6 Net serve -> out of box -> fault
    r = ev(mk_point([sv(), nt(0.4), fl(0.8, 2.5, 18.0)], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve net out: {r}')

    # 1.7 Serve in box -> wire fence before 2nd bounce -> fault (Rule 7.1e)
    r = ev(mk_point([sv(), fl(0.6, 1.5, 14.0), fn(0.85, 0.0, 15.0)], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve fence fault: {r}')

    # 1.8 Net serve -> in box -> wire fence -> fault, NOT let (Rule 9.1a)
    r = ev(mk_point([sv(), nt(0.4), fl(0.7, 1.5, 14.0), fn(0.95, 0.0, 15.0)], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve net+fence: {r}')

    # 1.9 Serve in box -> glass (legal) -> returned -> rally
    r = ev(mk_point([sv(), fl(0.6, 1.5, 15.5), gl(0.8, 0.0, 17.5), h(1.1, 'B', 1.2, 18.0),
                     fl(1.8, 5.0, 4.0), fl(2.5, 5.0, 2.0)], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'two_bounces' and r['sure'], f'serve glass: {r}')

    # 1.10 Serve volleyed by receiver before bounce (Rule 8.5) -> server wins
    r = ev(mk_point([sv(), h(0.5, 'B', 2.5, 14.0)], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['sure'], f'serve volley: {r}')

    # --- B1 fixes (2026 FIP Rules 7.1d, 7.1f, 9.1a, 9.1b, 13.1d, 13.1e)
    # B1-1a: 1st serve hits server's partner on fly (Rule 7.1d) -> service fault, NOT point lost
    r = ev(mk_point([sv(), bd(0.3, 'A', 4.0, 7.0)], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'serve_fault' and r['sure'], f'B1-1a: {r}')
    r2 = ev(mk_point([sv(), bd(0.3, 'A', 4.0, 7.0)], serve_side='R', serve_number=2))
    check(r2['ended'] and r2['winner'] == 'B' and r2['reason'] == 'serve_fault' and r2['sure'], f'B1-1a 2nd: {r2}')

    # B1-1b: net serve -> in box -> hits receiver (Rule 9.1a) -> let (replay)
    r = ev(mk_point([sv(), nt(0.4), fl(0.7, 2.5, 14.0), bd(0.9, 'B', 2.5, 16.0)], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'let' and r['sure'], f'B1-1b: {r}')
    # Also net serve hitting any player before bounce (Rule 9.1b) -> let
    r = ev(mk_point([sv(), nt(0.4), bd(0.6, 'B', 2.5, 12.0)], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'let' and r['sure'], f'Rule 9.1b: {r}')

    # B1-1c: legal serve bounces in box, exits over fence, NO outside play (Rule 7.1f + 13.1d) -> server wins
    r = ev(mk_point([sv(), fl(0.9, 2.5, 15.0, exited_court=True, exit_via='fence')],
                    serve_side='R', serve_number=2, allow_out_of_court=False))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'not_returned' and r['sure'], f'B1-1c fence: {r}')
    # Through door without outside play (Rule 7.1f) -> serve fault
    r = ev(mk_point([sv(), fl(0.9, 2.5, 15.0, exited_court=True, exit_via='door')],
                    serve_side='R', serve_number=2, allow_out_of_court=False))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'B1-1c door: {r}')
    # exit_via=None without outside play -> NOT sure (depends on exit_via)
    r = ev(mk_point([sv(), fl(0.9, 2.5, 15.0, exited_court=True)],
                    serve_side='R', serve_number=2, allow_out_of_court=False))
    check(not r['sure'] and r['missing'], f'B1-1c None: {r}')

    # B1-1d: legal serve (no net touch) bounces in box, exits with outside play allowed, 2nd bounce -> server wins
    r = ev(mk_point([sv(), fl(0.9, 2.5, 15.0, exited_court=True, exit_via='fence'), fl(2.0, -2.0, 15.0)],
                    serve_side='R', serve_number=1, allow_out_of_court=True))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'B1-1d: {r}')

    # B1-1e: as 1d, receiver plays back from outside into net -> server wins
    r = ev(mk_point([sv(), fl(0.9, 2.5, 15.0, exited_court=True, exit_via='door'),
                     h(1.6, 'B', -1.5, 15.0), nt(2.1, z=0.5), fl(2.3, 5.0, 10.7)],
                    serve_side='R', serve_number=1, allow_out_of_court=True))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'net' and r['sure'], f'B1-1e: {r}')

    # 2026 Rule 9.1a: net serve bounces in box and exits court over the fence or the back wall -> let (replay)
    for via in ('fence', 'back_wall'):
        r = ev(mk_point([sv(), nt(0.4), fl(0.9, 2.5, 15.0, exited_court=True, exit_via=via)],
                        serve_side='R', serve_number=1, allow_out_of_court=False))
        check((not r['ended']) and r['winner'] is None and r['reason'] == 'let' and r['sure'], f'Rule 9.1a net exit {via}: {r}')
    # Review round 2, R4: through the door (or exit not known) with no outside play, 7.1f (fault) and 9.1a (net)
    # disagree -> never sure, and the reason is said
    for via in ('door', None):
        r = ev(mk_point([sv(), nt(0.4), fl(0.9, 2.5, 15.0, exited_court=True, exit_via=via)],
                        serve_side='R', serve_number=1, allow_out_of_court=False))
        check((not r['sure']) and any('7.1f' in m for m in r['missing']), f'R4 net serve out by {via}: {r}')

    # 2.5 (1f): smash bounces in, leaves over BACK wall with outside play allowed -> point ends at once (Rule 13.1e)
    r = ev(mk_point([h(0.0, 'A', 5.0, 7.0), fl(0.4, 5.0, 16.0, exited_court=True, exit_via='back_wall'),
                     h(1.8, 'B', 5.0, 21.5), fl(2.8, 5.0, 5.0), fl(3.4, 5.0, 3.0)],
                    allow_out_of_court=True))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'not_returned' and r['sure'], f'2.5 back_wall: {r}')
    # When exit_via=None and B hits it back and wins -> depends on exit_via -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 7.0), fl(0.4, 5.0, 16.0, exited_court=True),
                     h(1.8, 'B', 5.0, 21.5), fl(2.8, 5.0, 5.0), fl(3.4, 5.0, 3.0)],
                    allow_out_of_court=True))
    check(not r['sure'] and r['missing'], f'2.5 exit_via None: {r}')

    # --- B2: Two serves in one contact list
    # 2b: 1st serve fault, then 2nd serve ace
    r = ev(mk_point([sv(0.0), fl(0.7, 2.5, 18.0), sv(9.0), fl(9.6, 2.5, 14.0), fl(10.2, 2.5, 18.0)],
                    serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'B2 fault+ace: {r}')
    # 2c: let, then ace
    r = ev(mk_point([sv(0.0), nt(0.4), fl(0.7, 2.5, 14.0), fl(1.3, 2.5, 18.0),
                     sv(9.0), fl(9.6, 2.5, 14.0), fl(10.2, 2.5, 18.0)],
                    serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'B2 let+ace: {r}')
    # 2d: double fault in one list -> receiver wins!
    r = ev(mk_point([sv(0.0), fl(0.7, 2.5, 18.0), sv(9.0), fl(9.7, 2.5, 18.2)],
                    serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'B2 double fault: {r}')
    # Non-serve racket after 1st-serve fault or let -> unknown
    r = ev(mk_point([sv(0.0), fl(0.7, 2.5, 18.0), h(1.4, 'B', 2.5, 18.5)], serve_side='R', serve_number=1))
    check((not r['sure']) and r['reason'] == 'unknown', f'B2 non-serve after fault: {r}')

    # --- B3: miss_rate required (no default), per-kind dict, comeback vulnerable, link_p
    # Missing miss_rate -> NEVER sure
    r = PR.evaluate_point(mk_point([h(0.0, 'A', 5.0, 6.0), nt(0.3, z=0.45), fl(0.5, 5.0, 9.4)]))
    check((not r['sure']) and any('miss_rate' in m for m in r['missing']), f'B3 no miss_rate: {r}')
    # Per-kind miss_rate dict: glass miss_rate=0.05 affects bounce->2nd_bounce (or floor=0.05 affects glass_before_floor)
    mr_per = {'floor': 0.05, 'racket': 0.0, 'glass': 0.0, 'fence': 0.0, 'net': 0.0, 'body': 0.0}
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(0.9, 5.0, 20.0)]), miss_rate=mr_per)
    check(not r['sure'], f'B3 per-kind floor miss_rate must block sure glass_before_floor: {r}')
    # With link_p=0.999 on the glass contact, overrides miss_rate -> sure!
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(0.9, 5.0, 20.0, link_p=0.999)]), miss_rate=mr_per)
    check(r['sure'] and r['winner'] == 'B', f'B3 link_p overrides miss_rate: {r}')
    # Comeback smash with miss_rate=0.05 (no link_p) -> NOT sure!
    r = ev(mk_point([h(0.0, 'B', 6.0, 13.0), fl(0.35, 6.0, 3.5), gl(0.70, 6.0, 0.0), fl(2.1, 6.0, 12.5)]),
           miss_rate=0.05)
    check(not r['sure'], f'B3 comeback vulnerable to miss_rate: {r}')
    # Comeback smash with link_p=0.999 on all stretches -> sure!
    r = ev(mk_point([h(0.0, 'B', 6.0, 13.0), fl(0.35, 6.0, 3.5, link_p=0.999),
                     gl(0.70, 6.0, 0.0, link_p=0.999), fl(2.1, 6.0, 12.5, link_p=0.999)]),
           miss_rate=0.05)
    check(r['sure'] and r['winner'] == 'B' and r['reason'] == 'two_bounces', f'B3 comeback with link_p: {r}')
    # Post-last-contact link_p keeps not_returned sure under nonzero miss_rate
    r = ev(mk_point([h(0.0, 'B', 4.0, 13.0), fl(0.6, 5.0, 5.0, link_p=0.999)],
                    followed_for=2.0, played_on=False, link_p=0.999), miss_rate=0.05)
    check(r['sure'] and r['winner'] == 'B' and r['reason'] == 'not_returned', f'B3 post link_p: {r}')

    # --- B5: Sorting, 1.5-frame branching, duplicate merging, consecutive same-team hits
    # 3a: Half-volley same frame -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), h(0.8, 'B', 5.0, 14.0), fl(0.8, 5.0, 14.2),
                     fl(1.5, 5.0, 4.0), fl(2.1, 5.0, 2.0)]))
    check(not r['sure'] and any('1.5 frames' in m for m in r['missing']), f'B5-3a half-volley: {r}')
    # 3b: Corner floor/glass same frame -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(1.0, 5.0, 20.0), fl(1.0, 5.0, 19.95), fl(1.5, 5.0, 18.0)]))
    check(not r['sure'] and any('1.5 frames' in m for m in r['missing']), f'B5-3b corner: {r}')
    # 3c: Out-of-order contacts sorted by t -> sure A
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(0.9, 5.0, 20.0), fl(0.6, 5.0, 16.0), fl(1.5, 5.0, 18.0)]))
    check(r['sure'] and r['winner'] == 'A' and r['reason'] == 'two_bounces', f'B5-3c sorted: {r}')
    # 3d: Double floor find 0.04s apart -> merged into 1 bounce, B returns and wins
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.60, 5.0, 14.0), fl(0.64, 5.0, 14.05),
                     h(1.0, 'B', 5.0, 17.0), fl(1.8, 5.0, 4.0), fl(2.4, 5.0, 2.0)]))
    check(r['sure'] and r['winner'] == 'B' and r['reason'] == 'two_bounces', f'B5-3d double floor: {r}')
    # 3e: Double doubtful glass find (conf 0.90 twice) -> max(0.90, 0.90) = 0.90 -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(1.00, 5.0, 20.0, conf=0.90), gl(1.04, 5.0, 20.0, conf=0.90)]))
    check((not r['sure']) and approx(r['p_win']['B'], 0.95, 1e-4), f'B5-3e double glass: {r}')
    # Consecutive same-team racket hits far apart -> unknown
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), h(0.25, 'A', 5.0, 6.0), fl(0.9, 5.0, 15.0), fl(1.5, 5.0, 17.0)]))
    check(not r['sure'] and any('consecutive racket hits' in m for m in r['missing']), f'B5 consecutive hits: {r}')

    # --- B6: Missing/NaN errors, played_on=True, server/serve_side mismatch, malformed inputs
    # 4c: played_on=True contradicts glass fault -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 7.0), gl(0.8, 5.0, 20.0)], played_on=True))
    check((not r['sure']) and (not r['ended']), f'B6-4c played_on: {r}')
    # 5c: server='A1' but first racket is B -> unknown
    r = ev(mk_point([h(0.0, 'B', 2.5, 18.5), fl(0.9, 2.5, 5.0), fl(1.5, 2.5, 3.0)],
                    server='A1', serve_side='R', serve_number=2))
    check((not r['sure']) and r['reason'] == 'unknown', f'B6-5c server mismatch: {r}')
    # 5d: serve_side='L' while server stands on right -> unknown
    r = ev(mk_point([sv(), fl(0.6, 2.5, 14.0), fl(1.2, 2.5, 17.5)], serve_side='L', serve_number=2))
    check((not r['sure']) and r['reason'] == 'unknown', f'B6-5d serve_side mismatch: {r}')
    # 5e: Missing std on bounce -> NOT sure
    r = ev(mk_point([sv(), {'t': 0.6, 'kind': 'floor', 'x': 2.5, 'y': 16.96}, fl(1.2, 2.5, 18.0)],
                    serve_side='R', serve_number=2))
    check(not r['sure'] and any('std' in m for m in r['missing']), f'B6-5e missing std: {r}')
    # 5f: NaN position -> NOT sure
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.8, float('nan'), 15.0), fl(1.4, 5.0, 17.0)]))
    check((not r['sure']) and r['reason'] == 'unknown', f'B6-5f NaN pos: {r}')
    # Missing who_p -> NOT sure
    r = ev(mk_point([{'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
                     fl(0.6, 5.0, 15.0), fl(1.2, 5.0, 17.0)]))
    check((not r['sure']) and any('who_p' in m for m in r['missing']), f'B6 missing who_p: {r}')
    # 2.12: Malformed contacts (None, text pos) and string serve_number='2'
    for bad_pt in (
        {'contacts': [None], 'near_team': 'A'},
        {'contacts': [{'kind': 'floor', 'pos': 'abc'}], 'near_team': 'A'},
        {'contacts': [{}], 'near_team': 'A'},
    ):
        rb = ev(bad_pt)
        check((not rb['sure']) and rb['missing'], f'2.12 malformed: {rb}')
    r_str = ev(mk_point([sv(), fl(0.7, 2.5, 18.0)], serve_side='R', serve_number='2'))
    check(r_str['sure'] and r_str['ended'] and r_str['winner'] == 'B' and r_str['reason'] == 'serve_fault', f'2.12 str serve_number: {r_str}')

    # --- Rally rules & smaller points (2.1, 2.3, 2.4, 2.7, 2.8, 2.9, 2.10)
    # 2.9: own_floor reason (distinct from out)
    r = ev(mk_point([h(0.0, 'B', 5.0, 15.0), fl(0.25, 5.0, 14.2)]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'own_floor' and r['sure'], f'2.9 own_floor: {r}')
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(1.4, 11.5, 15.0)]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'out' and r['sure'], f'rally out: {r}')

    # Rally net (mesh + own floor) and net cord over
    r = ev(mk_point([h(0.0, 'A', 5.0, 6.0), nt(0.3, z=0.45), fl(0.5, 5.0, 9.4)]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'net' and r['sure'], f'rally net: {r}')
    r = ev(mk_point([h(0.0, 'A', 5.0, 6.0), nt(0.3, z=0.88), fl(0.6, 5.0, 11.2), fl(1.1, 5.0, 12.0)]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'net cord over: {r}')

    # Own glass legal (Rule 14.1b) & own fence fault (Rule 13.1l)
    r = ev(mk_point([h(0.0, 'A', 5.0, 1.2), gl(0.15, 5.0, 0.0), fl(1.2, 5.0, 16.0), fl(1.9, 5.0, 18.0)]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'own glass: {r}')
    r = ev(mk_point([h(0.0, 'A', 9.2, 6.0), fn(0.15, 10.0, 6.5)]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'glass_or_fence_before_floor' and r['sure'], f'own fence: {r}')

    # Out-of-court play allowed (Rule 13.1e + 14.1j): exit via fence/door -> returned -> B wins
    r = ev(mk_point([h(0.0, 'A', 6.0, 7.0), fl(0.45, 7.0, 15.0, exited_court=True, exit_via='fence'),
                     h(1.2, 'B', 12.0, 14.0), fl(1.8, 5.0, 4.0), fl(2.5, 5.0, 2.0)],
                    allow_out_of_court=True))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'two_bounces' and r['sure'], f'out returned: {r}')

    # Body on fly & after 1 bounce
    r = ev(mk_point([h(0.0, 'B', 7.0, 13.0), bd(0.5, 'A', 7.0, 5.0)]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'body' and r['sure'], f'body fly: {r}')
    r = ev(mk_point([h(0.0, 'B', 7.0, 13.0), fl(0.5, 7.0, 5.0), bd(0.8, 'A', 7.0, 3.0)]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'body' and r['sure'], f'body bounce: {r}')

    # 2.4 (1g): Volley clearly on opponent's side of net -> unknown
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), h(0.4, 'B', 5.0, 9.3), fl(0.7, 5.0, 6.0), fl(1.2, 5.0, 4.0)]))
    check((not r['sure']) and r['reason'] == 'unknown', f'2.4 volley over net: {r}')

    # 2.1: Continuing rally lowers serve-fault doubt (serve_side=0.97 + 6 shots -> sure!),
    #      but NEVER overturns clear ball evidence of a fault
    long_c = [sv(), fl(0.6, 2.5, 14.0)]
    t_cur = 0.6
    for i in range(6):
        long_c += [h(t_cur + 0.6, 'BA'[i % 2], 5.0, 15.0 if i % 2 == 0 else 5.0),
                   fl(t_cur + 1.2, 5.0, 5.0 if i % 2 == 0 else 15.0)]
        t_cur += 1.2
    r = ev(mk_point(long_c + [fl(t_cur + 0.6, 5.0, 17.0)], serve_side=0.97, serve_number=1))
    check(r['sure'] and r['ended'] and r['winner'] == 'A' and r['p_ended'] > 0.99, f'2.1 serve_side=0.97: {r}')  # counted once (review round 2, R5): 0.997

    # 2.7: Let + change_of_ends -> conflict -> NOT sure
    r = ev(mk_point([sv(), nt(0.4), fl(0.7, 2.5, 14.0), fl(1.3, 2.5, 17.0)],
                    serve_side='R', serve_number=1, weak={'change_of_ends': True}))
    check((not r['sure']) and r['missing'], f'2.7 let + change_of_ends: {r}')

    # 2.8: Multiple behaviour items combine in log-odds, racket tap moves nothing, never overturns ball
    r_tap = ev(mk_point([h(0.0, 'A', 5.0, 5.0)], weak={'behaviour': {'winner': 'A', 'p': 0.75, 'kind': 'racket_tap'}}))
    check(approx(r_tap['p_win']['A'], 0.5) and (not r_tap['sure']), f'racket tap: {r_tap}')
    r_two = ev(mk_point([h(0.0, 'A', 5.0, 5.0)],
                        weak={'behaviour': [{'kind': 'a', 'winner': 'A', 'p': 0.75},
                                            {'kind': 'b', 'winner': 'B', 'p': 0.60}]}))
    check(approx(r_two['p_win']['A'], 2.0 / 3.0, 1e-4) and (not r_two['sure']), f'2.8 two behaviours: {r_two}')
    r_no_ov = ev(mk_point([h(0.0, 'A', 5.0, 6.0), nt(0.3, z=0.45), fl(0.5, 5.0, 9.4)],
                          weak={'behaviour': {'winner': 'A', 'p': 0.90, 'kind': 'celebration'}}))
    check(r_no_ov['sure'] and r_no_ov['winner'] == 'B', f'weak no overturn: {r_no_ov}')
    for wk_key in ('change_of_ends', 'new_server'):
        r_gm = ev(mk_point([h(0.0, 'A', 5.0, 5.0)], weak={wk_key: True}))
        check(r_gm['ended'] and approx(r_gm['p_win']['A'], 0.5) and (not r_gm['sure']), f'{wk_key}: {r_gm}')

    # 2.3 & 2.10: custom follow_tau / unseen_lambda inputs & named COURT_TOLERANCE_FRAC
    check(approx(PR.COURT_TOLERANCE_FRAC, 0.005), 'COURT_TOLERANCE_FRAC must be 0.005')
    r_ft = ev(mk_point([h(0.0, 'B', 4.0, 13.0), fl(0.6, 5.0, 5.0)], followed_for=1.5, played_on=False),
              follow_tau=2.0)
    check(not r_ft['sure'], f'custom follow_tau=2.0 should prevent sure at 1.5s: {r_ft}')

    # Direct decode.py integration: 1 game with a let
    t_now = 10.0
    decode_points = []
    for w, sd, is_let in [('A', 'R', False), ('A', 'L', False), ('let', 'R', True), ('A', 'R', False), ('A', 'L', False)]:
        if is_let:
            pt = mk_point([sv(t_now), nt(t_now + 0.4), fl(t_now + 0.7, 2.5, 14.0), fl(t_now + 1.3, 2.5, 17.5)],
                          server='A1', serve_side=sd, serve_number=1)
        else:
            bx = 2.5 if sd == 'R' else 7.5
            pt = mk_point([sv(t_now, x=7.5 if sd == 'R' else 2.5), fl(t_now + 0.6, bx, 14.0), fl(t_now + 1.2, bx, 17.5)],
                          server='A1', serve_side=sd, serve_number=1)
        decode_points.append(ev(pt)['decode_obs'])
        t_now += 8.0 if is_let else 25.0
    dec = D.decode(decode_points, None, 'golden')
    check(dec['points'][2]['false'] is True, f'decode let false: {dec["points"][2]}')
    check([p['winner'] for p in dec['points'] if not p['false']] == ['A', 'A', 'A', 'A'], 'decode winners')
    check(dec['end_state'] == (0, 1, 0, 'g', 0, 0), f'decode end_state: {dec["end_state"]}')


# ================================================================ 2. Uncertainty grid (4 x 3)
def test_review_round2():
    """The contact lists of review round 2 (R1 to R5, R7). In each, nobody could make a sure call from the list
    (or the sure call must be the named one)."""
    L = 0.9999
    Q = dict(followed_for=2.0, played_on=False)

    def lk(cs, *vals):
        for c, v in zip(cs, vals):
            if v is not None:
                c['link_p'] = v
        return cs

    def unsure(name, r):
        check(not r['sure'], f'{name}: {r}')

    # R1: after a first-serve fault (or a let) the next serve hit may hide in a marked gap. More doubt may never
    # give more certainty: the same list with no gap is not sure, so with the gap it is not sure either.
    flt = [sv(0.0), fl(0.7, 2.5, 18.0)]
    r_no = ev(mk_point(flt + [fl(9.6, 2.5, 14.0)], serve_side='R', serve_number=1, **Q))
    r_gap = ev(mk_point(flt + [{'t': 1.5, 'kind': 'unseen', 'duration': 7.5}, fl(9.6, 2.5, 14.0)], serve_side='R', serve_number=1, **Q))
    unsure('R1 fault, then a bounce 9 s later, no gap marked', r_no)
    unsure('R1 fault, a marked gap, then a bounce', r_gap)
    unsure('R1 fault, then only a marked gap of 9 s',
           ev(mk_point(flt + [{'t': 1.5, 'kind': 'unseen', 'duration': 9.0}], serve_side='R', serve_number=1, **Q)))
    unsure('R1 let, a marked gap, then a bounce',
           ev(mk_point([sv(0.0), nt(0.4), fl(0.7, 2.5, 14.0), fl(1.3, 2.5, 17.0), {'t': 2.0, 'kind': 'unseen', 'duration': 7.0},
                        fl(9.6, 2.5, 14.0)], serve_side='R', serve_number=1, **Q)))
    # the case that made every wrong sure call at low and medium noise: the HIT of the second serve lies in a short
    # marked gap, and a full point follows it
    unsure('R1 the second serve hit is in a short marked gap, a point follows',
           ev(mk_point(flt + [{'t': 9.0, 'kind': 'unseen', 'duration': 0.2}, fl(9.6, 2.5, 14.0), fl(10.2, 2.5, 18.0)],
                       serve_side='R', serve_number=1, **Q)))
    # ... and a second serve that IS seen after the gap restarts the point as before
    r = ev(mk_point(flt + [{'t': 1.5, 'kind': 'unseen', 'duration': 6.5}, sv(9.0), fl(9.6, 2.5, 14.0), fl(10.2, 2.5, 18.0)],
                    serve_side='R', serve_number=1, **Q))
    check(r['ended'] and r['winner'] == 'A', f'R1 second serve seen after the gap: {r}')

    # R2: the doubt about a missed contact is carried into the next shot. link_p on the stretch INTO a return counts.
    rally = lambda: [h(0.0, 'A', 5.0, 3.0), fl(0.8, 5.0, 15.0), h(2.4, 'B', 5.0, 17.0), fl(3.2, 5.0, 4.0), fl(3.8, 5.0, 2.0)]
    check(ev(mk_point(lk(rally(), L, L, L, L, L), link_p=L, **Q))['sure'], 'R2 base: every stretch linked is sure')
    unsure('R2 link_p 0.30 into a return hit', ev(mk_point(lk(rally(), L, L, 0.30, L, L), link_p=L, **Q)))
    unsure('R2 link_p 0.0 into a return hit', ev(mk_point(lk(rally(), L, L, 0.0, L, L), link_p=L, **Q)))
    unsure('R2 link_p 0.30 on the bounce before a return', ev(mk_point(lk(rally(), L, 0.30, L, L, L), link_p=L, **Q)))
    # a second serve that may hide a tape touch (then it is a replay), returned into the net
    net_srv = lambda: [sv(), fl(0.7, 2.5, 14.0), h(1.2, 'B', 2.5, 17.0), nt(1.6, z=0.4), fl(1.8, 5.0, 10.6)]
    unsure('R2 serve stretch link_p 0.60, receiver nets it',
           ev(mk_point(lk(net_srv(), L, 0.60, L, L, L), link_p=L, serve_side='R', serve_number=2, **Q)))
    k_net = dict(floor=.0005, racket=.0005, glass=.0005, fence=.0005, body=.0005, net=.20)
    k_body = dict(floor=.0005, racket=.0005, glass=.0005, fence=.0005, body=.20, net=.0005)
    unsure('R2 the same with miss_rate net 0.20', ev(mk_point(net_srv(), serve_side='R', serve_number=2, **Q), miss_rate=k_net))

    # R3: a body touch can be the missed contact too (a graze on B before the ball goes out gives A the point)
    unsure('R3 ball lands out, body miss 0.20', ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(1.2, 11.5, 15.0)], **Q), miss_rate=k_body))
    unsure('R3 glass on the fly, body miss 0.20', ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(0.9, 5.0, 20.0)], **Q), miss_rate=k_body))
    unsure('R3 second serve long, body miss 0.20',
           ev(mk_point([sv(), fl(0.7, 2.5, 18.0)], serve_side='R', serve_number=2, **Q), miss_rate=k_body))
    # R3: a serve that hits the server's own side: with a hidden tape touch it is a replay (9.1b), without it a fault (7.1d)
    unsure('R3 serve hits the partner, net miss 0.20',
           ev(mk_point([sv(), bd(0.3, 'A', 4.0, 6.0)], serve_side='R', serve_number=2, **Q), miss_rate=k_net))

    # R5: "they played on" counts once. A second serve that is only 60% in does not become sure by a longer rally.
    unsure('R5 serve 60% in, three more hits',
           ev(mk_point([sv(), fl(0.7, 2.5, 16.925, sy=0.1), h(1.2, 'B', 2.5, 18.0), h(1.9, 'A', 5.0, 7.0), fl(2.6, 5.0, 15.0),
                        h(3.1, 'B', 5.0, 16.0), nt(3.6, z=0.4), fl(3.8, 5.0, 10.6)], serve_side='R', serve_number=2, **Q)))

    # R7: on a 30 fps film a real second bounce 0.15 s after the first is not merged away as a double find
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 5.0, 14.0), fl(0.75, 5.0, 14.3), h(1.0, 'B', 5.0, 14.5), fl(1.8, 5.0, 4.0),
                     fl(2.4, 5.0, 2.0)], frame_dt=1 / 30, **Q))
    check(not (r['sure'] and r['winner'] == 'B'), f'R7 30 fps second bounce: {r}')


def test_line_uncertainty_grid():
    dists = [0.01, 0.05, 0.20, 0.50]
    sigmas = [0.02, 0.10, 0.40]
    print('\n--- Uncertainty grid: Phi(d / sigma_y) on far service line (y = 16.95 m) ---')
    for d in dists:
        row = []
        for sy in sigmas:
            expected_p = PR.norm_cdf(d / sy)
            expected_sure = expected_p >= PR.SURE_THRESHOLD

            r_in = ev(mk_point([sv(sx=0.02, sy=0.02), fl(0.6, 2.5, PR.FAR_SERVICE_Y - d, sx=0.02, sy=sy),
                                fl(1.2, 2.5, 18.5, sx=0.02, sy=0.02)], serve_side='R', serve_number=2))
            check(approx(r_in['p_win']['A'], expected_p, 1e-6), f'IN d={d} sy={sy}')
            check(r_in['sure'] == expected_sure, f'IN sure d={d} sy={sy}')

            r_out = ev(mk_point([sv(sx=0.02, sy=0.02), fl(0.6, 2.5, PR.FAR_SERVICE_Y + d, sx=0.02, sy=sy),
                                 fl(1.2, 2.5, 19.0, sx=0.02, sy=0.02)], serve_side='R', serve_number=2))
            check(approx(r_out['p_win']['B'], expected_p, 1e-6), f'OUT d={d} sy={sy}')
            check(r_out['sure'] == expected_sure, f'OUT sure d={d} sy={sy}')

            r_net = ev(mk_point([h(0.0, 'A', 5.0, 6.0, sx=0.02, sy=0.02),
                                 fl(0.5, 5.0, PR.NET_Y + d, sx=0.02, sy=sy),
                                 fl(1.0, 5.0, 12.0, sx=0.02, sy=0.02)]))
            check(approx(r_net['p_win']['A'], expected_p, 1e-6), f'NET d={d} sy={sy}')
            check(r_net['sure'] == expected_sure, f'NET sure d={d} sy={sy}')

            row.append(f'sy={int(sy*100):2d}cm: p={expected_p:.4f} ({"SURE" if expected_sure else "open"})')
        print(f'  d={int(d*100):2d} cm | ' + ' | '.join(row))


# ================================================================ 3. Gap tests
def test_gaps():
    r1 = ev(mk_point([h(0.0, 'A', 5.0, 4.0), {'t': 0.5, 'kind': 'unseen', 'duration': 0.60}, gl(1.2, 5.0, 20.0)]))
    check((not r1['sure']) and r1['missing'], f'hidden span before end: {r1}')

    r2a = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 5.0, 15.0)], played_on=True))
    check((not r2a['sure']) and (not r2a['ended']), f'last hit not seen (played_on): {r2a}')

    r2b = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 5.0, 15.0), fl(1.7, 5.0, 5.0), fl(2.4, 5.0, 3.0)]))
    check((not r2b['sure']) and r2b['missing'], f'last hit dropped mid-rally: {r2b}')

    r3 = ev(mk_point([h(0.0, 'A', 5.0, 6.0), {'t': 0.45, 'kind': 'unseen', 'duration': 0.08},
                      fl(0.85, 5.0, 14.0), fl(1.4, 5.0, 16.5)]))
    check((not r3['sure']) and r3['missing'], f'bounce hidden behind net band: {r3}')

    # Even a 6 ms live gap cannot be sure
    r3b = ev(mk_point([h(0.0, 'A', 5.0, 5.0), {'t': 0.3, 'kind': 'unseen', 'duration': 0.006},
                       fl(0.6, 5.0, 15.0), fl(1.2, 5.0, 17.0)]))
    check(not r3b['sure'], f'6 ms gap must not be sure: {r3b}')

    r4a = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 2.0, 15.0)],
                      followed_for=2.0, played_on=False, ball_left_picture=True))
    check((not r4a['sure']) and r4a['missing'], f'ball_left_picture: {r4a}')

    r4b = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 2.0, 15.0), {'t': 0.8, 'kind': 'unseen', 'duration': 1.2}],
                      followed_for=2.0, played_on=False))
    check((not r4b['sure']) and r4b['missing'], f'trailing unseen: {r4b}')

    # Monotonicity
    base = [h(0.0, 'A', 5.0, 5.0), fl(0.6, 5.0, 15.0, sy=0.20), fl(1.2, 5.0, 17.5)]
    p_prev = max(ev(mk_point(base))['p_win'].values())
    for dur in (0.006, 0.02, 0.05, 0.15, 0.40, 1.0, 2.0):
        p_cur = max(ev(mk_point([base[0], {'t': 0.3, 'kind': 'unseen', 'duration': dur}] + base[1:]))['p_win'].values())
        check(p_cur <= p_prev + 1e-12, f'unseen monotonicity violated at dur={dur}')
        p_prev = p_cur


# ================================================================ 4. Independent 2026 FIP property test (B4)
def generate_fip2026_point(rng, include_edge_cases=True):
    """Independent synthetic padel point generator written directly from the official 2026 FIP
    Rules of Padel (Rules 6, 7, 8, 9, 13, 14, 16) — separate from point_rules.py.

    Covers: all serve & rally rules, exit_via ('door'|'fence'|'back_wall'|None), body on serve,
    net serve hitting/played by receiver, two serves in one list (fault+serve, let+serve, double
    fault), unknown serve_number, conf < 1, ball_left_picture, close-to-line bounces (down to 2 cm),
    half-volley in one frame, and duplicate finds of one contact.

    Returns (point_dict, truth_dict) where truth_dict has ('ended', 'winner', 'reason', 'must_not_be_sure').
    """
    near_team = rng.choice(['A', 'B'])
    far_team = 'B' if near_team == 'A' else 'A'
    ends = {'near': near_team, 'far': far_team}
    end_of = {near_team: 'near', far_team: 'far'}

    def rand_in_half(end, margin=0.6):
        x = rng.uniform(margin, 10.0 - margin)
        y = rng.uniform(margin, 10.0 - margin) if end == 'near' else rng.uniform(10.0 + margin, 20.0 - margin)
        return x, y

    def diag_box(s_end, side):
        # FIP Rule 6.5: diagonal opposite service box
        if s_end == 'near':
            return ((0.0, 5.0) if side == 'R' else (5.0, 10.0)), (10.0, 16.95)
        return ((5.0, 10.0) if side == 'R' else (0.0, 5.0)), (3.05, 10.0)

    server = rng.choice(['A', 'B'])
    receiver = 'B' if server == 'A' else 'A'
    serve_side = rng.choice(['R', 'L'])
    allow_out = rng.choice([False, True])
    s_end = end_of[server]
    r_end = end_of[receiver]
    bx, by = diag_box(s_end, serve_side)

    # Optionally omit serve_number (unknown serve number)
    unknown_snum = include_edge_cases and (rng.random() < 0.04)
    start_snum = rng.choice([1, 2])
    point_snum = None if unknown_snum else start_snum

    contacts = []
    t = 0.0
    must_not_be_sure = False

    def add_serve_hit(t0):
        sx0 = rng.uniform(5.8, 9.0) if ((s_end == 'near') == (serve_side == 'R')) else rng.uniform(1.0, 4.2)
        sy0 = rng.uniform(0.8, 2.5) if s_end == 'near' else rng.uniform(17.5, 19.2)
        contacts.append({'t': t0, 'kind': 'racket', 'who': server, 'who_p': 1.0,
                         'is_serve': True, 'x': sx0, 'y': sy0, 'sx': 0.02, 'sy': 0.02})

    # Possibly prepend a 1st-serve fault or a let in the same contact list (B2: two serves in one list)
    cur_snum = start_snum
    if include_edge_cases and (not unknown_snum) and rng.random() < 0.12:
        add_serve_hit(t)
        pre_kind = rng.choice(['fault_then_2nd', 'let_then_replay', 'double_fault'])
        if pre_kind == 'fault_then_2nd' and start_snum == 1:
            t += rng.uniform(0.55, 0.80)
            fy = rng.uniform(17.4, 19.2) if r_end == 'far' else rng.uniform(0.8, 2.6)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(bx[0] + 0.5, bx[1] - 0.5), 'y': fy, 'sx': 0.02, 'sy': 0.02})
            cur_snum = 2
            t += rng.uniform(6.0, 10.0)
        elif pre_kind == 'let_then_replay':
            t += rng.uniform(0.30, 0.45)
            contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(2.0, 8.0), 'y': 10.0, 'z': 0.88, 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            t += rng.uniform(0.25, 0.40)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(bx[0] + 0.6, bx[1] - 0.6),
                             'y': rng.uniform(by[0] + 0.6, by[1] - 0.6), 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.40, 0.65)
            fx2, fy2 = rand_in_half(r_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': fx2, 'y': fy2, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(6.0, 10.0)
        elif pre_kind == 'double_fault' and start_snum == 1:
            t += rng.uniform(0.55, 0.80)
            fy = rng.uniform(17.4, 19.2) if r_end == 'far' else rng.uniform(0.8, 2.6)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(bx[0] + 0.5, bx[1] - 0.5), 'y': fy, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(6.0, 10.0)
            add_serve_hit(t)
            t += rng.uniform(0.55, 0.80)
            fy2 = rng.uniform(17.4, 19.2) if r_end == 'far' else rng.uniform(0.8, 2.6)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(bx[0] + 0.5, bx[1] - 0.5), 'y': fy2, 'sx': 0.02, 'sy': 0.02})
            pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=1,
                          allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
            return pt, {'ended': True, 'winner': receiver, 'reason': 'serve_fault', 'must_not_be_sure': False}
        else:
            # Start fresh if pre_kind didn't apply to start_snum==2
            contacts.clear()
            t = 0.0

    add_serve_hit(t)

    # Pick serve branch (FIP 2026 Rules 7, 8, 9, 13)
    serve_branch = rng.choices(
        ['rally', 'ace_2b', 'ace_nr', 'fault_box', 'fault_close', 'fault_net', 'fault_fence',
         'fault_body_own', 'serve_body_rcv', 'serve_exit', 'let_2b', 'let_body', 'let_played', 'let_exit'],
        weights=[0.50, 0.05, 0.04, 0.07, 0.03, 0.05, 0.05, 0.03, 0.03, 0.05, 0.03, 0.025, 0.025, 0.02],
    )[0]

    def finish_serve_fault(reason='serve_fault'):
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
        if unknown_snum:
            return pt, {'ended': None, 'winner': None, 'reason': reason, 'must_not_be_sure': True}
        return pt, {'ended': cur_snum == 2, 'winner': receiver if cur_snum == 2 else None,
                    'reason': reason, 'must_not_be_sure': False}

    if serve_branch == 'fault_net':
        t += rng.uniform(0.30, 0.55)
        contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': rng.uniform(0.30, 0.65), 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
        t += rng.uniform(0.15, 0.30)
        contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(1.5, 8.5), 'y': 9.3 if s_end == 'near' else 10.7, 'sx': 0.02, 'sy': 0.02})
        return finish_serve_fault()

    if serve_branch == 'fault_body_own':
        # FIP Rule 7.1d: serve hits server or partner -> fault
        t += rng.uniform(0.20, 0.45)
        px, py = rand_in_half(s_end)
        contacts.append({'t': t, 'kind': 'body', 'who': server, 'who_p': 1.0, 'x': px, 'y': py, 'sx': 0.02, 'sy': 0.02})
        return finish_serve_fault()

    if serve_branch == 'serve_body_rcv':
        # FIP Rule 8.5: clean serve hits receiver before bounce -> server wins
        t += rng.uniform(0.45, 0.70)
        px, py = rand_in_half(r_end)
        contacts.append({'t': t, 'kind': 'body', 'who': receiver, 'who_p': 1.0, 'x': px, 'y': py, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
        return pt, {'ended': True, 'winner': server, 'reason': 'body', 'must_not_be_sure': False}

    if serve_branch in ('fault_box', 'fault_close'):
        t += rng.uniform(0.50, 0.80)
        if serve_branch == 'fault_close':
            # Close to the service line (down to 2 cm!)
            d_close = rng.uniform(0.02, 0.25)
            fx = rng.uniform(bx[0] + 0.5, bx[1] - 0.5)
            fy = (16.95 + d_close) if r_end == 'far' else (3.05 - d_close)
        elif rng.random() < 0.6:
            fx = rng.uniform(bx[0] + 0.5, bx[1] - 0.5)
            fy = rng.uniform(17.4, 19.2) if r_end == 'far' else rng.uniform(0.8, 2.6)
        else:
            obx = (5.0, 10.0) if bx == (0.0, 5.0) else (0.0, 5.0)
            fx = rng.uniform(obx[0] + 0.6, obx[1] - 0.6)
            fy = rng.uniform(by[0] + 0.6, by[1] - 0.6)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
        return finish_serve_fault()

    if serve_branch in ('let_2b', 'let_body', 'let_played', 'let_exit'):
        # FIP Rule 9.1a / 9.1b: touches net/posts
        t += rng.uniform(0.30, 0.45)
        contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(2.0, 8.0), 'y': 10.0, 'z': 0.88, 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
        if serve_branch == 'let_body' and rng.random() < 0.5:
            # Rule 9.1b: net serve hits any player before bounce -> let
            t += rng.uniform(0.20, 0.35)
            hit_p = rng.choice([server, receiver])
            px, py = rand_in_half(end_of[hit_p])
            contacts.append({'t': t, 'kind': 'body', 'who': hit_p, 'who_p': 1.0, 'x': px, 'y': py, 'sx': 0.02, 'sy': 0.02})
        else:
            t += rng.uniform(0.25, 0.40)
            fx = rng.uniform(bx[0] + 0.6, bx[1] - 0.6)
            fy = rng.uniform(by[0] + 0.6, by[1] - 0.6)
            if serve_branch == 'let_exit':
                ev_c = rng.choice(['door', 'fence', 'back_wall', None])
                contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02,
                                 'exited_court': True, 'exit_via': ev_c})
            else:
                contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
                if serve_branch == 'let_body':
                    t += rng.uniform(0.20, 0.40)
                    contacts.append({'t': t, 'kind': 'body', 'who': receiver, 'who_p': 1.0, 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
                elif serve_branch == 'let_played':
                    t += rng.uniform(0.25, 0.45)
                    contacts.append({'t': t, 'kind': 'racket', 'who': receiver, 'who_p': 1.0, 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
                else:
                    t += rng.uniform(0.40, 0.65)
                    fx2, fy2 = rand_in_half(r_end)
                    contacts.append({'t': t, 'kind': 'floor', 'x': fx2, 'y': fy2, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
        return pt, {'ended': False, 'winner': None, 'reason': 'let', 'must_not_be_sure': False}

    # Serve bounces IN diagonal box (occasionally close to the service line, down to 2 cm!)
    t += rng.uniform(0.48, 0.72)
    if include_edge_cases and rng.random() < 0.08:
        d_in = rng.uniform(0.02, 0.25)
        fx = rng.uniform(bx[0] + 0.5, bx[1] - 0.5)
        fy = (16.95 - d_in) if r_end == 'far' else (3.05 + d_in)
    else:
        fx = rng.uniform(bx[0] + 0.55, bx[1] - 0.55)
        fy = rng.uniform(by[0] + 0.55, by[1] - 0.55)

    if serve_branch == 'serve_exit':
        ev_c = rng.choice(['door', 'fence', 'back_wall', None])
        contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02,
                         'exited_court': True, 'exit_via': ev_c})
        if not allow_out:
            # Rule 7.1f (door -> fault) vs 7.1f+13.1d (fence/back_wall -> server wins)
            if ev_c == 'door':
                return finish_serve_fault()
            if ev_c in ('fence', 'back_wall'):
                pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                              allow_out_of_court=False, followed_for=1.8, played_on=False)
                return pt, {'ended': True, 'winner': server, 'reason': 'not_returned', 'must_not_be_sure': False}
            pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                          allow_out_of_court=False, followed_for=1.8, played_on=False)
            return pt, {'ended': None, 'winner': None, 'reason': 'unknown', 'must_not_be_sure': True}
        else:
            # Outside play allowed (Rule 13.1e)
            if ev_c == 'back_wall':
                pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                              allow_out_of_court=True, followed_for=1.8, played_on=False)
                return pt, {'ended': True, 'winner': server, 'reason': 'not_returned', 'must_not_be_sure': False}
            # Either 2nd bounce outside (server wins) or receiver returns from outside
            if rng.random() < 0.6:
                t += rng.uniform(0.7, 1.1)
                contacts.append({'t': t, 'kind': 'floor', 'x': -1.5 if bx[0] == 0.0 else 11.5, 'y': fy, 'sx': 0.02, 'sy': 0.02})
                pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                              allow_out_of_court=True, followed_for=1.8, played_on=False)
                return pt, {'ended': True, 'winner': server, 'reason': 'two_bounces', 'must_not_be_sure': False}
            # Receiver plays back from outside into net -> server wins regardless of exit_via
            t += rng.uniform(0.6, 0.9)
            contacts.append({'t': t, 'kind': 'racket', 'who': receiver, 'who_p': 1.0,
                             'x': -1.5 if bx[0] == 0.0 else 11.5, 'y': fy, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.4, 0.6)
            contacts.append({'t': t, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.45, 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            t += rng.uniform(0.2, 0.3)
            contacts.append({'t': t, 'kind': 'floor', 'x': 5.0, 'y': 10.7 if r_end == 'far' else 9.3, 'sx': 0.02, 'sy': 0.02})
            pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                          allow_out_of_court=True, followed_for=1.8, played_on=False)
            return pt, {'ended': True, 'winner': server, 'reason': 'net', 'must_not_be_sure': False}

    contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})

    if serve_branch == 'fault_fence':
        # FIP Rule 7.1e: serve hits wire fence before 2nd bounce -> fault
        t += rng.uniform(0.20, 0.40)
        contacts.append({'t': t, 'kind': 'fence', 'x': 0.0 if bx[0] == 0.0 else 10.0,
                         'y': rng.uniform(11.0, 15.5) if r_end == 'far' else rng.uniform(4.5, 9.0), 'sx': 0.02, 'sy': 0.02})
        return finish_serve_fault()

    if rng.random() < 0.30:
        t += rng.uniform(0.20, 0.38)
        contacts.append({'t': t, 'kind': 'glass', 'x': 0.0 if bx[0] == 0.0 else 10.0,
                         'y': 18.5 if r_end == 'far' else 1.5, 'sx': 0.02, 'sy': 0.02})

    if serve_branch == 'ace_2b':
        t += rng.uniform(0.40, 0.65)
        fx2, fy2 = rand_in_half(r_end)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx2, 'y': fy2, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
        return pt, {'ended': True, 'winner': server, 'reason': 'two_bounces', 'must_not_be_sure': False}

    if serve_branch == 'ace_nr':
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=2.0, played_on=False)
        return pt, {'ended': True, 'winner': server, 'reason': 'not_returned', 'must_not_be_sure': False}

    # --- Rally (FIP 2026 Rules 13 & 14)
    hitter = receiver
    n_shots = rng.randint(1, 7)
    ball_left_pic = False
    for shot_i in range(n_shots):
        opp = 'B' if hitter == 'A' else 'A'
        h_end = end_of[hitter]
        o_end = end_of[opp]
        t += rng.uniform(0.35, 0.70)
        hx, hy = rand_in_half(h_end)
        contacts.append({'t': t, 'kind': 'racket', 'who': hitter, 'who_p': 1.0, 'x': hx, 'y': hy, 'sx': 0.02, 'sy': 0.02})

        is_last = (shot_i == n_shots - 1)
        if not is_last:
            if rng.random() < 0.07:
                # Rule 14.1b: own glass boast
                t += rng.uniform(0.12, 0.28)
                contacts.append({'t': t, 'kind': 'glass', 'x': rng.uniform(1.0, 9.0),
                                 'y': 0.0 if h_end == 'near' else 20.0, 'sx': 0.02, 'sy': 0.02})
            if rng.random() < 0.05:
                # Rule 14.1e: net cord over
                t += rng.uniform(0.28, 0.45)
                contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': 0.89, 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            if rng.random() < 0.25:
                # Rule 14.1a: volley
                hitter = opp
                continue
            t += rng.uniform(0.40, 0.75)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            if include_edge_cases and rng.random() < 0.03:
                # Half-volley: bounce & racket within 1 frame (in random order!)
                dt_hv = rng.uniform(0.0, 0.010)
                t_hv = t + dt_hv
                hv_r = {'t': t_hv, 'kind': 'racket', 'who': opp, 'who_p': 1.0, 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02}
                if rng.random() < 0.5:
                    contacts.insert(-1, hv_r)  # listed out of order in same frame
                else:
                    contacts.append(hv_r)
                t = t_hv
                # Half-volley creates genuine order ambiguity; next shot continues
                must_not_be_sure = True
                hitter = opp
                continue
            if include_edge_cases and rng.random() < 0.04:
                # Duplicate floor find ~0.035 s apart (should merge cleanly!)
                contacts.append({'t': t + rng.uniform(0.025, 0.045), 'kind': 'floor',
                                 'x': bx2 + rng.uniform(-0.04, 0.04), 'y': by2 + rng.uniform(-0.04, 0.04), 'sx': 0.02, 'sy': 0.02})
            if rng.random() < 0.30:
                t += rng.uniform(0.20, 0.42)
                wk = 'glass' if rng.random() < 0.8 else 'fence'
                wy = (rng.uniform(17.5, 20.0) if o_end == 'far' else rng.uniform(0.0, 2.5)) if wk == 'glass' else (rng.uniform(11.0, 15.5) if o_end == 'far' else rng.uniform(4.5, 9.0))
                contacts.append({'t': t, 'kind': wk, 'x': rng.choice([0.0, 10.0]) if wk == 'fence' else rng.uniform(1.0, 9.0),
                                 'y': wy, 'sx': 0.02, 'sy': 0.02})
            hitter = opp
            continue

        # Final deciding rally shot
        ending = rng.choices(
            ['net', 'own_floor', 'out_ext', 'wall_direct', 'two_bounces', 'not_returned',
             'body', 'comeback', 'rally_exit', 'left_picture'],
            weights=[0.16, 0.08, 0.08, 0.16, 0.18, 0.11, 0.07, 0.04, 0.08, 0.04],
        )[0]

        if ending == 'net':
            t += rng.uniform(0.25, 0.48)
            contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': rng.uniform(0.30, 0.65),
                             'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            t += rng.uniform(0.15, 0.28)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(1.5, 8.5),
                             'y': 9.2 if h_end == 'near' else 10.8, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'net'}
        elif ending == 'own_floor':
            t += rng.uniform(0.15, 0.42)
            ox, oy = rand_in_half(h_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': ox, 'y': oy, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'own_floor'}
        elif ending == 'out_ext':
            t += rng.uniform(0.75, 1.35)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.choice([-1.2, 11.2]),
                             'y': rng.uniform(11.0, 19.0) if o_end == 'far' else rng.uniform(1.0, 9.0), 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'out'}
        elif ending == 'wall_direct':
            t += rng.uniform(0.50, 0.95)
            wk = rng.choice(['glass', 'fence'])
            if wk == 'glass':
                wx, wy = rng.uniform(1.0, 9.0), (20.0 if o_end == 'far' else 0.0)
            else:
                wx, wy = rng.choice([0.0, 10.0]), (rng.uniform(11.5, 15.5) if o_end == 'far' else rng.uniform(4.5, 8.5))
            cf = rng.uniform(0.70, 0.92) if (include_edge_cases and rng.random() < 0.08) else 1.0
            if cf < 0.99:
                must_not_be_sure = True
            contacts.append({'t': t, 'kind': wk, 'x': wx, 'y': wy, 'sx': 0.02, 'sy': 0.02, 'conf': cf})
            truth = {'ended': True, 'winner': opp, 'reason': 'glass_or_fence_before_floor'}
        elif ending == 'body':
            if rng.random() < 0.35:
                t += rng.uniform(0.40, 0.65)
                bx2, by2 = rand_in_half(o_end)
                contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.25, 0.45)
            hit_team = opp if rng.random() < 0.85 else hitter
            px, py = rand_in_half(end_of[hit_team])
            contacts.append({'t': t, 'kind': 'body', 'who': hit_team, 'who_p': 1.0, 'x': px, 'y': py, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': ('B' if hit_team == 'A' else 'A'), 'reason': 'body'}
        elif ending == 'comeback':
            t += rng.uniform(0.30, 0.48)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.25, 0.38)
            contacts.append({'t': t, 'kind': 'glass', 'x': bx2, 'y': 20.0 if o_end == 'far' else 0.0, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.80, 1.25)
            cx, cy = rand_in_half(h_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': cx, 'y': cy, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'two_bounces'}
        elif ending == 'rally_exit':
            t += rng.uniform(0.35, 0.65)
            bx2, by2 = rand_in_half(o_end)
            ev_c = rng.choice(['door', 'fence', 'back_wall', None])
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02,
                             'exited_court': True, 'exit_via': ev_c})
            if (not allow_out) or ev_c == 'back_wall':
                truth = {'ended': True, 'winner': hitter, 'reason': 'not_returned'}
            elif rng.random() < 0.55:
                # Outside play allowed, not returned -> 2nd bounce outside -> hitter wins (even if exit_via=None)
                t += rng.uniform(0.7, 1.1)
                contacts.append({'t': t, 'kind': 'floor', 'x': 11.8, 'y': by2, 'sx': 0.02, 'sy': 0.02})
                truth = {'ended': True, 'winner': hitter, 'reason': 'two_bounces'}
            else:
                # Opponent runs outside and plays a winner back!
                t += rng.uniform(0.6, 0.9)
                contacts.append({'t': t, 'kind': 'racket', 'who': opp, 'who_p': 1.0, 'x': 11.8, 'y': by2, 'sx': 0.02, 'sy': 0.02})
                t += rng.uniform(0.6, 0.9)
                fx3, fy3 = rand_in_half(h_end)
                contacts.append({'t': t, 'kind': 'floor', 'x': fx3, 'y': fy3, 'sx': 0.02, 'sy': 0.02})
                t += rng.uniform(0.4, 0.65)
                fx4, fy4 = rand_in_half(h_end)
                contacts.append({'t': t, 'kind': 'floor', 'x': fx4, 'y': fy4, 'sx': 0.02, 'sy': 0.02})
                if ev_c is None:
                    must_not_be_sure = True
                truth = {'ended': True, 'winner': opp, 'reason': 'two_bounces'}
        elif ending == 'left_picture':
            t += rng.uniform(0.40, 0.70)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            ball_left_pic = True
            must_not_be_sure = True
            truth = {'ended': True, 'winner': hitter, 'reason': 'not_returned'}
        elif ending == 'two_bounces':
            t += rng.uniform(0.40, 0.70)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            if rng.random() < 0.35:
                t += rng.uniform(0.20, 0.38)
                contacts.append({'t': t, 'kind': 'glass', 'x': bx2, 'y': 20.0 if o_end == 'far' else 0.0, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.35, 0.65)
            bx3, by3 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx3, 'y': by3, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'two_bounces'}
        else:  # not_returned
            t += rng.uniform(0.40, 0.70)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'not_returned'}

        if rng.random() < 0.12 and ending in ('two_bounces', 'wall_direct', 'net'):
            t += rng.uniform(0.35, 0.75)
            contacts.append({'t': t, 'kind': 'racket', 'who': opp, 'who_p': 1.0, 'x': 5.0,
                             'y': 15.0 if o_end == 'far' else 5.0, 'sx': 0.02, 'sy': 0.02})

        truth['must_not_be_sure'] = must_not_be_sure
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=point_snum,
                      allow_out_of_court=allow_out, followed_for=2.0, played_on=False,
                      ball_left_picture=ball_left_pic)
        return pt, truth


def corrupt_point_honest(rng, point, sx, sy, who_err, drop_p, gap_p, silent_drop=False, link_frac=0.0):
    """Apply calibrated Gaussian noise, wrong hitters with honest who_p, marked gaps OR REALLY SILENT drops,
    and optional `link_p=0.999` on `link_frac` of stretches (drops occur ONLY in the unlinked `1 - link_frac`
    stretches, where the trajectory fit did not pass).

    IMPORTANT (B4): Silent drops are REALLY SILENT — never modifies `played_on` or `followed_for`!
    A stretch where a contact was actually dropped is NOT complete, so the next kept contact
    (or the post-last-contact stretch) never receives a fake `link_p=0.999`.
    """
    p = dict(point)
    orig = point['contacts']
    new_contacts = []
    dropped_since_kept = False

    for i, c in enumerate(orig):
        # Decide whether the stretch leading into contact i has a verified trajectory link
        linked = (link_frac > 0.0) and (not dropped_since_kept) and (rng.random() < link_frac)
        if (not linked) and rng.random() < drop_p:
            dropped_since_kept = True
            if not silent_drop:
                new_contacts.append({'t': c['t'], 'kind': 'unseen', 'duration': rng.uniform(0.10, 0.50)})
            continue
        if (not linked) and i > 0 and rng.random() < gap_p:
            new_contacts.append({'t': c['t'] - 0.1, 'kind': 'unseen', 'duration': rng.uniform(0.06, 0.55)})

        nc = dict(c)
        if linked:
            nc['link_p'] = 0.999
        dropped_since_kept = False
        if sx > 0.0 and nc.get('x') is not None:
            nc['x'] = nc['x'] + rng.gauss(0.0, sx)
            nc['sx'] = sx
        if sy > 0.0 and nc.get('y') is not None:
            nc['y'] = nc['y'] + rng.gauss(0.0, sy)
            nc['sy'] = sy
        if nc.get('z') is not None and sx > 0.0:
            sz = max(0.03, sx)
            nc['z'] = nc['z'] + rng.gauss(0.0, sz)
            nc['sz'] = sz
        if nc['kind'] in ('racket', 'body') and who_err > 0.0:
            if rng.random() < who_err:
                nc['who'] = 'B' if nc['who'] == 'A' else 'A'
            nc['who_p'] = 1.0 - who_err
        new_contacts.append(nc)

    # Post-last-contact stretch link_p (only when complete — no trailing contact was dropped)
    if link_frac > 0.0 and (not dropped_since_kept) and rng.random() < link_frac:
        p['link_p'] = 0.999

    p['contacts'] = new_contacts
    return p


def is_call_right(res, truth):
    if truth.get('must_not_be_sure'):
        return False
    if truth['ended'] is None:
        return False
    if res['ended'] != truth['ended']:
        return False
    if truth['ended']:
        return res['winner'] == truth['winner']
    return res['winner'] is None and res['reason'] == truth['reason']


def test_property_random_rallies():
    SEEDS = (101, 202, 303, 404, 505)
    PER_SEED = 4000
    N = len(SEEDS) * PER_SEED  # 20,000 points per level

    # (a) Clean (no noise, no drops, no ambiguous edge cases): 100% right
    clean_wrong = clean_sure = 0
    for sd in SEEDS:
        rng = random.Random(sd)
        for _ in range(PER_SEED):
            pt, tr = generate_fip2026_point(rng, include_edge_cases=False)
            res = PR.evaluate_point(pt, miss_rate=0.0)
            if res['sure']:
                clean_sure += 1
                if not is_call_right(res, tr):
                    clean_wrong += 1
            elif not tr.get('must_not_be_sure') and tr['ended'] is not None:
                # Non-ambiguous clean points with known exit_via should be right
                if res['ended'] != tr['ended'] or (tr['ended'] and res['winner'] != tr['winner']):
                    clean_wrong += 1
    p_c, lo_c, hi_c = wilson(clean_wrong, clean_sure)
    print(f'\n--- Property test ({N} points/level across {len(SEEDS)} fixed seeds; 95% Wilson CI) ---')
    print(f'  {"level":<22s} | {"sure":>13s} | {"wrong/sure":>12s} | {"rate [95% CI]":>22s}')
    print(f'  {"clean":<22s} | {clean_sure:5d}/{N} ({100*clean_sure/N:4.1f}%) | {clean_wrong:4d}/{clean_sure:<7d} | {100*p_c:5.2f}% [{100*lo_c:4.2f}, {100*hi_c:4.2f}]')
    check(clean_wrong == 0, f'clean regime had {clean_wrong} wrong calls')

    # (b) Noisy / dropped levels (all with include_edge_cases=True!)
    # Format: (name, sx, sy, who_err, drop_p, gap_p, silent_drop, link_frac, miss_rate_arg)
    # For link_frac=0.90: 90% of stretches are truly complete with link_p=0.999; drops happen
    # ONLY in the other 10% unlinked stretches at conditional rate drop_p (= miss_rate_arg),
    # giving overall silent-drop rates of 1%, 2%, and 5% across the point.
    levels = [
        ('low_noise_gaps',    0.04, 0.10, 0.005, 0.02, 0.05, False, 0.0,  0.0),
        ('med_noise_gaps',    0.08, 0.25, 0.01,  0.05, 0.10, False, 0.0,  0.0),
        ('high_noise_gaps',   0.15, 0.40, 0.03,  0.10, 0.20, False, 0.0,  0.0),
        ('silent_1pct',       0.06, 0.15, 0.005, 0.01, 0.00, True,  0.0,  0.01),
        ('silent_2pct',       0.06, 0.15, 0.005, 0.02, 0.00, True,  0.0,  0.02),
        ('silent_5pct',       0.06, 0.15, 0.005, 0.05, 0.00, True,  0.0,  0.05),
        ('silent_1pct_link90',0.06, 0.15, 0.005, 0.10, 0.00, True,  0.90, 0.10),
        ('silent_2pct_link90',0.06, 0.15, 0.005, 0.20, 0.00, True,  0.90, 0.20),
        ('silent_5pct_link90',0.06, 0.15, 0.005, 0.50, 0.00, True,  0.90, 0.50),
        ('wrong_hitter_3pct', 0.04, 0.10, 0.03,  0.00, 0.00, False, 0.0,  0.0),
    ]

    for lvl_i, (name, sx, sy, werr, dp, gp, silent, lfrac, mr) in enumerate(levels):
        n_sure = n_wrong = 0
        by_reason = {}  # truth reason -> [sure_count, wrong_count]
        for s_idx, sd in enumerate(SEEDS):
            rng = random.Random(sd * 1000 + lvl_i * 17 + 7)
            for _ in range(PER_SEED):
                pt, tr = generate_fip2026_point(rng, include_edge_cases=True)
                noisy = corrupt_point_honest(rng, pt, sx, sy, werr, dp, gp, silent_drop=silent, link_frac=lfrac)
                res = PR.evaluate_point(noisy, miss_rate=mr)
                if res['sure']:
                    n_sure += 1
                    rkey = tr['reason']
                    rec = by_reason.setdefault(rkey, [0, 0])
                    rec[0] += 1
                    if not is_call_right(res, tr):
                        n_wrong += 1
                        rec[1] += 1
        ph, lo, hi = wilson(n_wrong, n_sure)
        print(f'  {name:<22s} | {n_sure:5d}/{N} ({100*n_sure/N:4.1f}%) | {n_wrong:4d}/{n_sure:<7d} | {100*ph:5.2f}% [{100*lo:4.2f}, {100*hi:4.2f}]')
        if n_sure > 0:
            check(hi < 0.01, f'{name}: 95% Wilson upper bound {hi:.4f} >= 0.01 ({n_wrong}/{n_sure})')
        for rkey, (rs, rw) in sorted(by_reason.items()):
            if rs >= 300:
                rp, rlo, rhi = wilson(rw, rs)
                if rw > 0:
                    print(f'      reason {rkey:<26s}: {rw:3d}/{rs:<5d} ({100*rp:4.2f}% [{100*rlo:4.2f}, {100*rhi:4.2f}])')
                check(rhi < 0.01, f'{name}/{rkey}: 95% Wilson upper bound {rhi:.4f} >= 0.01 ({rw}/{rs})')

    # (c) Crash / fuzz safety
    weird_cases = [
        {}, None,
        {'ends': None, 'contacts': []},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': []},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': None, 'weak': None},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [None, 123, 'bad']},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'unknown_kind'}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'floor', 'pos': 'abc', 'std': 'xyz'}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'floor', 'x': float('nan'), 'y': float('inf')}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'racket', 'who': None, 'conf': float('nan')}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'unseen', 'duration': float('nan')}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'glass', 'kind_probs': {'glass': 0.0, 'floor': 0.0}}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'serve_number': 'invalid', 'contacts': [sv()]},
    ]
    for wc in weird_cases:
        r = PR.evaluate_point(wc, miss_rate=0.0)
        check(isinstance(r, dict) and r['reason'] in PR.REASONS and not r['sure'], f'fuzz case failed: {wc} -> {r}')


# ================================================================ 5. Verified-return forgetting, t_stop, the net, long flights
def rally_list(n, end, conf=0.97, link=0.98, first='A', serve=False):
    """n hits, each after one bounce, then `end` (contacts with times from the last hit). A stated doubt on every contact."""
    cs, t, tm = [], 0.0, first
    y = {'A': (3.0, 4.0), 'B': (17.0, 16.0)}
    for i in range(n):
        cs.append(sv(t) if serve and i == 0 else h(t, tm, 5.0, y[tm][0]))
        tm = PR.other_team(tm)
        if i < n - 1:
            cs.append(fl(t + 0.7, 2.5 if serve and i == 0 else 5.0, 14.0 if serve and i == 0 else y[tm][1]))
            t += 1.4
    cs += [dict(c, t=t + c['t']) for c in end]
    for c in cs:
        c.update(conf=conf, link_p=link)
    return cs


def test_forgetting():
    into_net = lambda y: [nt(0.4, z=0.4), fl(0.7, 5.0, y)]
    long_ = {'link_p': 0.98, 'followed_for': 2.0, 'played_on': False}

    def p_b(n, eps=None, **kw):
        """A hits last (n odd) into the net: B wins."""
        return ev(mk_point(rally_list(n, into_net(9.0), **kw), **long_), eps=eps)

    # the length of the rally hardly matters once a hit was answered twice; without eps it does, and `missing` says so
    with_eps = [p_b(n, 0.005)['p_win']['B'] for n in (5, 9, 15, 25)]
    check(max(with_eps) - min(with_eps) < 1e-3, f'a long rally costs next to nothing: {with_eps}')
    sure_ = [p_b(n, 0.005, conf=1.0, link=1.0)['p_win']['B'] for n in (5, 9, 15, 25)]
    check(max(sure_) - min(sure_) < 1e-9, f'and nothing where both answers are certain: {sure_}')
    without = [p_b(n)['p_win']['B'] for n in (5, 9, 15, 25)]
    check(all(a > b for a, b in zip(without, without[1:])) and without[-1] < with_eps[-1] - 0.02, f'and without eps it does: {without}')
    check(any('eps not provided' in m for m in p_b(9)['missing']) and not any('eps' in m for m in p_b(9, 0.005)['missing']), 'missing names eps')
    check(p_b(9)['p_win'] == PR.evaluate_point(mk_point(rally_list(9, into_net(9.0)), **long_), miss_rate=0.0, eps=None)['p_win'], 'no eps: nothing forgotten')
    r = PR.evaluate_point(mk_point(rally_list(9, into_net(9.0)), **long_), miss_rate=0.0)
    check(r['p_win'] == p_b(9)['p_win'] and any('eps not provided' in m for m in r['missing']), 'eps has no default')
    check(p_b(9, 0.005) == ev(mk_point(rally_list(9, into_net(9.0)), eps=0.005, **long_)), 'eps as an argument or on the point')
    for bad in ('x', -0.1, 1.5, float('nan')):
        r = p_b(9, bad)
        check(r['p_win'] == p_b(9)['p_win'] and any('invalid eps' in m for m in r['missing']), f'eps {bad!r} is not used')
    # the price is what eps says, once
    p0, p5 = p_b(15, 0.0, conf=1.0)['ball_p_win']['B'], p_b(15, 0.05, conf=1.0)['ball_p_win']['B']
    check(approx(p5 - 0.5, (p0 - 0.5) * 0.95, 1e-9), f'the price of eps: {p0} {p5}')

    # the start was answered twice: neither the last hit (nobody answered it) nor the one before it (its answer may be a knock too)
    g_hits = lambda cs: PR._last_verified_hit(cs, _setup(cs))
    cs = rally_list(6, into_net(11.0))
    check(approx(cs[g_hits(cs)]['t'], 1.4 * 3), 'the start is the second hit before the last one')
    # what makes an answer: the other team, the other side, a time that a rally allows, a hit that may be one
    for name, i, new in (('the same team', 8, dict(who='B', y=16.0)), ('the wrong side of the net', 8, dict(y=11.5)), ('too late', 10, dict(t=1.4 * 4 + 3.6)),
                         ('hardly a hit', 10, dict(conf=0.4)), ('nobody answers the answer', 10, dict(kind='floor', who=None)), ('no place', 10, dict(y=None))):
        q = [dict(c) for c in rally_list(6, [])]
        q[i].update(new)
        k = g_hits(q)
        check(k is None or q[k]['t'] < 1.4 * 3 - 1e-9, f'{name}: hit 4 is not answered twice ({k})')
    # a flight that ended the point is no answer: straight into the glass, then a hit
    q = [dict(c) for c in rally_list(6, [])]
    q[9] = dict(gl(q[9]['t'], 5.0, 20.0), conf=0.97, link_p=0.98)
    k = g_hits(q)
    check(k is None or q[k]['t'] < 1.4 * 3 - 1e-9, 'the glass before the floor between the two hits')

    # the serve and the return keep their state
    for n, start in ((3, None), (4, None), (5, 2.8), (6, 4.2)):
        cs = rally_list(n, into_net(9.0 if n % 2 else 11.0), serve=True)
        k = g_hits(cs)
        check((None if k is None else round(cs[k]['t'], 6)) == start, f'{n} hits with a serve: from {start}, got {k}')
    doubt = rally_list(4, into_net(11.0), serve=True, conf=1.0, link=1.0)
    doubt[1]['y'], doubt[1]['sy'] = 16.95, 0.2               # the serve lands on the line
    m = dict(serve_side='R', serve_number=2, followed_for=2.0, played_on=False, link_p=1.0)
    check(ev(mk_point(doubt, **m), eps=0.001)['p_win'] == ev(mk_point(doubt, **m))['p_win'], 'the doubt about the serve stays while the third hit was answered once')
    # no serve in the list: it may begin anywhere, so two answers must come first
    check(g_hits(rally_list(4, into_net(11.0))) is None and g_hits(rally_list(5, into_net(9.0))) is not None, 'no marked serve')

    # an end that was seen before the answered hit is not forgotten: play that went on makes it less probable, no more
    seen = rally_list(6, into_net(11.0), conf=0.999, link=0.999)
    seen.insert(8, dict(fl(5.3, 5.0, 3.0), conf=0.999, link_p=0.999))          # a second bounce before hit 5
    seen = [dict(c, t=c['t'] + (0.0 if c['t'] < 5.35 else 0.2)) for c in seen]
    r = ev(mk_point(seen, **long_), eps=0.005)
    check(not r['sure'] and r['p_win']['A'] < 0.95, f'a second bounce that was seen: {r["p_win"]}')


def test_forget_weight():
    """The forget counts as far as both answers are certain (critique B1, B5: cases 2a to 2e). A gap before hit k makes the
    list worth nothing without it, so what is won is the weight."""
    m = dict(server={'team': 'A'}, serve_side='R', serve_number=1, followed_for=2.0, played_on=False, link_p=0.9995)

    def lst(k1=None, k2=None, **kw):
        cs = rally_list(5, into_9(), serve=True, conf=0.9999, link=0.9995)
        cs[4].update(kw)                                     # hit 3, the start
        cs[6].update(k1 or {})
        cs[8].update(k2 or {})
        return cs[:2] + [{'t': 0.75, 'kind': 'unseen', 'duration': 0.6}] + cs[2:]

    def won(**kw):
        cs = lst(**kw)
        w0, w1 = (abs(ev(mk_point(cs, unseen_lambda=8.0, **m), eps=e)['ball_p_win']['A'] - 0.5) * 2 for e in (None, 0.002))
        return w0, w1

    base = won()
    check(base[0] < 0.05 and base[1] > 0.9, f'a gap before hit 3, forgotten for eps: {base}')
    for name, kw, most in (('answer that is hardly there', dict(k1=dict(conf=0.55)), 0.56), ('second answer hardly there', dict(k2=dict(conf=0.55)), 0.56),
                           ('answer that may be a floor', dict(k1=dict(kind_probs={'racket': 0.6, 'floor': 0.4})), 0.61),
                           ('hit k near the net', dict(y=9.9, sy=1.0), 0.6), ('answer near the net', dict(k1=dict(y=10.1, sy=1.0)), 0.6),
                           ('all three near the net', dict(y=9.9, sy=1.0, k1=dict(y=10.1, sy=1.0), k2=dict(y=9.9, sy=1.0)), 0.25)):
        w = won(**kw)
        check(w[1] <= most + 0.05, f'{name}: at most {most} of the doubt is dropped: {w}')
    a, b = won(k1=dict(conf=0.49))[1], won(k1=dict(conf=0.51))[1]
    check(won(k1=dict(conf=0.7))[1] > won(k1=dict(conf=0.6))[1] > b and a < 0.1, f'more certain, more dropped: {a} {b}')

    # an end that was seen before hit k reaches the sum: (2a) alone, (2b) with a gap before it, and eps 0
    dead = [sv(0.0), fl(0.6, 2.5, 14.0), h(1.2, 'B', 2.5, 16.0), fl(1.8, 5.0, 5.0), fl(2.4, 5.0, 3.0), h(3.0, 'A', 5.0, 3.0), fl(3.6, 5.0, 15.0), h(4.2, 'B', 5.0, 16.0),
            fl(4.8, 5.0, 5.0), h(5.4, 'A', 5.0, 4.0), fl(6.0, 5.0, 15.0), h(6.6, 'B', 5.0, 16.0), nt(7.0, z=0.4), fl(7.3, 5.0, 11.0)]      # two bounces: B won. Then four knocks
    for early in (0.9995, 0.2):
        for e in (None, 0.0, 0.002, 0.05):
            cs = [dict(c, conf=0.999, link_p=0.9995) for c in dead]
            cs[1]['link_p'] = early
            r = ev(mk_point(cs, **m), eps=e)
            check(not r['sure'] and r['p_win']['A'] < (0.8 if e != 0.0 else 0.99), f'an end before four knocks, link_p {early}, eps {e}: {r["p_win"]}')
    # more doubt before k never makes a call surer
    for i in (1, 2, 3):                                       # before the serve bounce, before the end that was perhaps seen, after it
        p = []
        for early in (0.9995, 0.9, 0.5, 0.2, 0.05):
            cs = [dict(c, link_p=0.9995) for c in rally_list(7, into_9(), serve=True, conf=1.0)]
            cs.insert(2, dict(fl(1.36, 2.5, 16.0), conf=0.9, link_p=0.9995))      # most probably a second bounce
            cs[i]['link_p'] = early
            p.append(ev(mk_point(cs, **m), eps=0.005)['p_win']['B'])
        check(p[0] < 0.985 and all(x >= y - 1e-9 for x, y in zip(p, p[1:])), f'more doubt before the hit (contact {i}): {p}')
    cs = [dict(c) for c in rally_list(7, into_9(), serve=True, conf=1.0, link=1.0)]
    clean = ev(mk_point(cs, **dict(m, link_p=1.0)), eps=0.0)
    cs.insert(3, dict(fl(1.38, 5.0, 14.5), conf=0.01, link_p=1.0))
    r = ev(mk_point(cs, **dict(m, link_p=1.0)), eps=0.0)
    check(clean['sure'] and not r['sure'] and any('eps 0 says' in x for x in r['missing']), f'eps 0 against an end that was seen: {r["p_win"]} {r["missing"]}')

    # nor does a gap, of any length, or a contact that nobody can read (then all that was known before k is gone, and the end with it)
    for conf, link in ((1.0, 1.0), (0.999, 0.9995)):
        for e in (0.0, 1e-7, 0.002, 0.05):
            p = []
            for tenths in (*range(0, 201, 5), 600, 4000):
                cs = [dict(c, conf=conf, link_p=link) for c in dead]
                cs.insert(1, {'t': 0.3, 'kind': 'unseen', 'duration': tenths / 10})
                r = ev(mk_point(cs, **dict(m, link_p=link)), eps=e)
                check(not r['sure'], f'a gap of {tenths / 10} s before an end that was seen, conf {conf}, eps {e}: {r["p_win"]}')
                p.append(max(r['p_win'].values()))
            check(all(x >= y - 1e-9 for x, y in zip(p, p[1:])), f'a longer gap raises a call, conf {conf}, eps {e}: {p}')
    for i, new in ((2, dict(who={'A': 0.0, 'B': 0.0}, who_p=None)), (1, dict(y=None))):
        cs = [dict(c) for c in dead]
        cs[i].update(new)
        r = ev(mk_point(cs, **dict(m, link_p=1.0)), eps=0.002)
        check(not r['sure'] and r['p_win']['A'] < 0.6, f'contact {i} cannot be read: {r["p_win"]}')

    # (2e) a second serve that nobody marked: the first one was a fault
    cs = [sv(0.0), fl(0.6, 2.5, 18.0), h(6.0, 'A', 7.5, 1.5), fl(6.6, 2.5, 14.0), h(7.2, 'B', 2.5, 16.0), fl(7.8, 5.0, 5.0), h(8.4, 'A', 5.0, 4.0), fl(9.0, 5.0, 15.0),
          h(9.6, 'B', 5.0, 16.0), nt(10.0, z=0.4), fl(10.3, 5.0, 11.0)]
    check(not ev(mk_point([dict(c, conf=0.999, link_p=0.9995) for c in cs], **m), eps=0.002)['sure'], 'a second serve with no mark')


def into_9():
    return [nt(0.4, z=0.4), fl(0.7, 5.0, 9.0)]


def _setup(contacts):
    ends = {'near': 'A', 'far': 'B'}
    for c in contacts:
        c['_t'] = c['t']
    return PR._Setup({}, ends, None, {'A': 'near', 'B': 'far'}, {k: 0.0 for k in PR.NON_UNSEEN_KINDS}, None, False, PR.UNSEEN_LAMBDA,
                     PR.DEFAULT_FRAME_DT, PR.FOLLOW_TAU, {('before_first_hit', 1): 1.0}, 0.005)


def test_t_stop():
    end = [h(0.0, 'A', 5.0, 4.0), fl(0.7, 5.0, 15.0), fl(1.4, 5.0, 17.0)]
    knock = [h(2.0, 'B', 5.0, 16.0), fl(2.7, 5.0, 5.0), fl(3.4, 5.0, 3.0)]
    q = dict(followed_for=2.0)
    base = ev(mk_point(end, **q))
    check(base['sure'] and base['winner'] == 'A', f'two bounces: {base}')
    r = ev(mk_point(end + knock, t_stop=1.7, t_stop_s=0.05, **q))
    check(r['sure'] and r['winner'] == 'A' and r['p_win']['A'] >= base['p_win']['A'] - 1e-6, f'the knock after play stopped is left out: {r}')
    # a live hit before t_stop stays; a stop in the middle of the doubt is a mixture of the two
    live = [h(0.0, 'A', 5.0, 4.0), fl(0.7, 5.0, 15.0), h(1.2, 'B', 5.0, 16.0), fl(1.9, 5.0, 5.0), fl(2.6, 5.0, 3.0)]
    r = ev(mk_point(live, t_stop=3.0, t_stop_s=0.1, **q))
    check(r['sure'] and r['winner'] == 'B', f'play went on until 3.0 s: {r}')
    r = ev(mk_point(live, t_stop=1.2, t_stop_s=0.1, **q))
    check(not r['sure'] and 0.3 < r['p_win']['B'] < 0.7, f'the stop is as probable before the hit as after it: {r["p_win"]}')
    # not usable values say so and never make a call sure
    r = ev(mk_point(end, t_stop=1.7, **q))
    check(r['p_win'] == base['p_win'] and any('t_stop is not used' in m for m in r['missing']), f'no error of t_stop: as if not given, and it says so: {r}')
    for bad in (0.0, -0.1, 'x', float('nan')):
        r = ev(mk_point(end + knock, t_stop=1.7, t_stop_s=bad, **q))
        check(r['p_win'] == ev(mk_point(end + knock, **q))['p_win'] and any('t_stop is not used' in m for m in r['missing']), f't_stop_s {bad!r}: {r}')
    r = ev(mk_point(end, t_stop='x', **q))
    check(any('invalid t_stop' in m for m in r['missing']) or r['sure'], 'not a number: as if not given')
    # t_stop says that nobody played on: the finder cannot. One bounce, then nothing
    one = end[:2]
    r0, r1 = ev(mk_point(one, **q)), ev(mk_point(one, t_stop=2.6, t_stop_s=0.1, **q))
    check(not r0['sure'] and r1['p_win']['A'] > r0['p_win']['A'] and r1['sure'], f'a ball that nobody returned: {r0["p_win"]} {r1["p_win"]}')
    # the last hit after one bounce, stated with a doubt: a second bounce may be missing before it, whatever t_stop says
    for c in live:
        c.update(conf=0.9999, link_p=0.9999, kind_probs={c['kind']: 0.9999, 'body': 0.0001}, untouched_p=0.9999)
    for kw in ({}, dict(t_stop=3.0, t_stop_s=0.1)):
        r = ev(mk_point(live, link_p=0.9999, played_on=False, **q, **kw))
        check(not r['sure'] and r['winner'] == 'B' and any('second bounce that was not seen' in m for m in r['missing']), f'open, {kw}: {r}')
    # too early: the lob comes back after it. The contacts after it go on as a rally, or answer a ball that was live
    lob = [h(0.0, 'A', 5.0, 4.0), fl(1.6, 5.0, 14.0), h(2.8, 'B', 5.0, 16.0), fl(3.5, 5.0, 5.0), fl(4.2, 5.0, 3.0)]
    longer = lob[:4] + [h(4.2, 'A', 5.0, 4.0), fl(4.9, 5.0, 15.0), fl(5.6, 5.0, 17.0)]
    for name, cs in (('one more hit', lob), ('a rally', longer)):
        r = ev(mk_point(cs, t_stop=2.0, t_stop_s=0.05, **q))
        check(not r['sure'] and max(r['p_win'].values()) < 0.6 and r['missing'], f't_stop before the return of a lob, {name}: {r["p_win"]} {r["missing"]}')
    # what is kept has a clean end, and what is cut is a rally: only the look at the cut contacts shows that t_stop is too early
    cut = [h(3.4, 'B', 5.0, 16.0), fl(4.1, 5.0, 5.0), h(4.8, 'A', 5.0, 4.0), fl(5.5, 5.0, 15.0), fl(6.2, 5.0, 17.0)]
    check(ev(mk_point(end + cut[:2], t_stop=1.7, t_stop_s=0.05, **q))['sure'], 'one knock after the end is no rally')
    r = ev(mk_point(end + cut, t_stop=1.7, t_stop_s=0.05, **q))
    check(not r['sure'] and max(r['p_win'].values()) < 0.6 and any('go on as a rally' in m for m in r['missing']), f'a clean end, then a rally across the net: {r["p_win"]}')
    # a contact with no time: every chance is told once, and nothing is sure
    for i in range(3):
        cs = [dict(c) for c in end + knock]
        cs[i + 3]['t'] = None
        r = ev(mk_point(cs, t_stop=1.7, t_stop_s=0.05, **q))
        check(approx(sum(r['reason_probs'].values()), 1.0) and not r['sure'], f'contact {i + 3} has no time: {r["reason_probs"]}')
        r = ev(mk_point(cs, t_stop=-1.0, t_stop_s=0.05, **q))
        check(approx(sum(r['reason_probs'].values()), 1.0) and not r['sure'], f'and t_stop lies before all of them: {r["reason_probs"]}')


def test_net_side_and_long_flight():
    # points 13 and 108 of the development film: the first bounce after the net is 0.1 m from the net plane, the later ones are clear
    q = dict(followed_for=1.5, played_on=False)
    first = [h(0.0, 'B', 2.0, 4.0), nt(0.77, x=4.5, z=0.6), fl(0.99, 4.5, 9.86, sy=0.12)]
    more = [fl(1.35, 4.5, 9.45, sy=0.12), fl(1.6, 4.5, 9.13, sy=0.12)]
    ends = {'near': 'B', 'far': 'A'}
    a, b = ev(mk_point(first, ends, **q)), ev(mk_point(first + more, ends, **q))
    check(not a['sure'] and 0.8 < a['p_win']['A'] < 0.95, f'one bounce leaves the side open: {a["p_win"]}')
    check(b['sure'] and b['winner'] == 'A' and b['reason'] == 'net', f'the later bounces prove it: {b}')
    for c in more:
        c['link_p'] = 0.5
    check(ev(mk_point(first + more, ends, **q))['p_win']['A'] < 0.97, 'but not over a stretch that may hide a hit')
    far = [fl(1.35, 4.5, 10.5, sy=0.12), fl(1.6, 4.5, 10.9, sy=0.12)]
    r = ev(mk_point(first + far, ends, **q))
    check(not r['sure'] and approx(r['p_win']['A'], 0.5) and any('spun back' in m for m in r['missing']), f'later bounces on the other side: it may have spun back: {r["p_win"]}')
    # (critique S3, 6A) rules 14.1e and 14.1g, no error at all: over the cord, one bounce there, back over the net: the hitter wins
    cord = [h(0.0, 'A', 5.0, 4.0), nt(0.5, z=0.89), fl(0.8, 5.0, 10.12, sy=0.12), fl(1.3, 5.0, 9.4, sy=0.12), fl(1.7, 5.0, 8.9, sy=0.12)]
    r = ev(mk_point(cord, **q))
    check(not r['sure'] and r['p_win']['B'] < 0.6, f'a net cord that spins back: {r["p_win"]}')
    # (6B) the later bounces count as far as the net contact is real
    cs = [dict(c) for c in cord]
    cs[1]['conf'] = 0.05                                     # hardly a net contact: a bounce over there, and a second one that is back
    g = _setup(cs)
    PR._side_from_later_bounces(cs, g)
    check('_near_p' not in cs[2] and ev(mk_point(cord[:1] + cs[1:], **q))['p_win']['B'] < 0.6, 'a first bounce on the other side is never rewritten')
    p = []
    for conf in (0.05, 0.5, 0.95):
        cs = [dict(c) for c in first + [fl(1.35, 4.5, 9.45, sy=0.12), fl(1.6, 4.5, 9.13, sy=0.12)]]
        cs[1]['conf'] = conf
        g = _setup(cs)
        g.team_end, g.ends = {'B': 'near', 'A': 'far'}, ends
        PR._side_from_later_bounces(cs, g)
        p.append(cs[2].get('_near_p'))
    check(p[0] is not None and p[0] < 0.9 and p[0] < p[1] < p[2], f'the side from the later bounces, by the chance of the net contact: {p}')
    # rules 14.1e and 14.1g again, over the whole width: the first bounce was at `true`, and it is measured at `y`, up to 2.3 of its
    # errors away. The later bounces may be on either side. At the tape no list may be sure of the wrong team; low on
    # the net the ball cannot have crossed, so then only the hitter's own side is true. (At 0.8 the height itself says 0.75.) The same with the ends the other way
    for turn in (False, True):
        for z in (0.6, 0.8, 0.89):
            for later in ((9.4, 8.9), (10.6, 11.1)):
                for step in range(17):
                    y = 9.6 + 0.05 * step
                    for true in (9.9, 9.95) if z == 0.6 else (9.8, 9.9, 9.95, 10.05, 10.1, 10.2):
                        if abs(true - y) > 2.3 * 0.12:
                            continue
                        cs = [h(0.0, 'A', 5.0, 4.0), nt(0.5, z=z), fl(0.8, 5.0, y, sy=0.12)] + [fl(t, 5.0, v, sy=0.12) for t, v in zip((1.3, 1.7), later)]
                        if turn:
                            cs = [dict(c, y=20.0 - c['y'], **({'who': 'B'} if c['kind'] == 'racket' else {})) for c in cs]
                        r = ev(mk_point(cs, **q))
                        win = ('A' if true > 10.0 else 'B') if not turn else ('B' if true > 10.0 else 'A')
                        check(not (r['sure'] and r['winner'] != win) and (z == 0.8 or r['p_win'][PR.other_team(win)] < 0.99), f'net at {z}, first bounce at {true} measured at {y:.2f}, then {later}, ends turned {turn}: {r["p_win"]}')
                        if z > 0.8 and abs(y - 10.0) <= 0.12:
                            check(max(r['p_win'].values()) < 0.6, f'within its error of the net: open {y:.2f} {r["p_win"]}')
    low = [h(0.0, 'A', 5.0, 4.0), nt(0.5, z=0.6), fl(0.8, 5.0, 9.95, sy=0.12), fl(1.3, 5.0, 9.4, sy=0.12), fl(1.7, 5.0, 8.9, sy=0.12)]
    r = ev(mk_point(low, **q))
    check(r['sure'] and r['winner'] == 'B' and r['reason'] == 'net', f'low on the net, the later bounces prove the side: {r["p_win"]}')
    late = [fl(3.5, 4.5, 9.13, sy=0.12)]
    check(not ev(mk_point(first + late, ends, **q))['sure'], 'a bounce 2.5 s later is not the same drop')
    # a serve that clips the net: the side decides between a let and a fault
    s = [sv(), nt(0.45, z=0.9, sz=0.02), fl(0.8, 2.5, 10.1, sy=0.12)]
    over = [fl(1.15, 2.5, 10.7, sy=0.12), fl(1.4, 2.5, 11.2, sy=0.12)]
    r = ev(mk_point(s + over, serve_side='R', serve_number=1, **q))
    check(not r['sure'] and r['reason'] == 'unknown', f'the first bounce is within its error of the net: {r["reason_probs"]}')
    s[2]['y'] = 10.3
    r = ev(mk_point(s + over, serve_side='R', serve_number=1, **q))
    check(r['reason'] == 'let' and r['reason_probs']['let'] > 0.97, f'a net serve that is over by its first bounce: {r["reason_probs"]}')

    # (S1) a serve too low on the net never reached the receiver; at the tape it did
    for z, reason in ((0.45, 'serve_fault'), (0.9, 'let')):
        for n in (1, 2):
            for kind in (h(0.6, 'B', 2.5, 16.0), dict(bd(0.6, 'B', 2.5, 12.0), who_p=1.0)):
                r = ev(mk_point([sv(), nt(0.4, z=z), kind], serve_side='R', serve_number=n))
                check(r['reason'] == reason and (n == 1 or reason == 'let' or r['winner'] == 'B'), f'net at {z} m, serve {n}, {kind["kind"]}: {r["reason_probs"]}')

    # (6C) a body after one bounce: the stretch before it may hide a hit
    for link, sure in ((1.0, True), (0.5, False), (0.0, False)):
        r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 5.0, 15.0), bd(1.5, 'B', 5.0, 16.0, link_p=link)], **q))
        check(r['sure'] is sure, f'body after one bounce, link_p {link}: {r["p_win"]}')
    # (6D) rule 8.5: the receiver hits the serve before it bounces: the server wins. (6E) a ball that leaves the court
    r = ev(mk_point([sv(), h(0.5, 'B', 2.5, 14.0), fl(1.1, 5.0, 4.0), fl(1.7, 5.0, 2.0)], serve_side='R', serve_number=1, **q))
    check(r['winner'] == 'A', f'a serve that the receiver volleys: {r["p_win"]}')
    for allow, via, sure in ((False, 'door', True), (False, 'fence', True), (False, 'back_wall', True), (True, 'door', False), (True, 'fence', False), (True, 'back_wall', True)):
        r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(0.6, 8.0, 14.0, exited_court=True, exit_via=via)], allow_out_of_court=allow, followed_for=0.5))
        check(r['winner'] == 'A' and r['sure'] is sure, f'out through {via}, play outside {allow}: {r["p_win"]}')

    # rules 13.1g and 13.1l: over the fence without a bounce, whichever side it comes down on: the hitter loses. A hit of the
    # other team that nobody saw would turn it, so it is never sure; without link_p on the stretch nothing prices that hit
    out = [h(0.0, 'A', 8.0, 2.5), fl(2.3, 12.5, 9.0)]
    r = ev(mk_point(out, **q))
    check(r['reason'] == 'unknown' and not r['sure'], f'no link_p: open {r}')
    out[1]['link_p'] = 0.9999
    r = ev(mk_point(out, **q))
    check(r['winner'] == 'B' and r['reason'] == 'out' and 0.95 < r['p_win']['B'] < 0.99 and not r['sure'], f'with link_p it leans: {r}')
    out[1]['link_p'] = 0.3
    check(ev(mk_point(out, **q))['p_win']['B'] < 0.7, 'as far as link_p says')


# ================================================================ 5b. The end of a point: read on, one answer, bounce trains, stop time
LONG = dict(link_p=0.98, followed_for=2.0, played_on=False)
WINNER_A = [fl(0.7, 5.0, 15.0), fl(1.4, 5.0, 17.0)]


def with_false_end(n, end, conf=0.9):
    """A rally of n hits with an invented second bounce after the first hit of B."""
    cs = rally_list(n, end)
    return cs[:4] + [dict(cs[3], t=cs[3]['t'] + 0.35, y=cs[3]['y'] - 1.0, conf=conf)] + cs[4:]


def test_read_to_the_end():
    """An end that later play contradicts opens the call by its own share only; what is still live is read to the last contact."""
    for end, win in ((WINNER_A, 'A'), (into_9(), 'B')):
        p = [ev(mk_point(with_false_end(5, end, conf), **LONG)) for conf in (0.5, 0.9, 0.97)]
        w = [r['p_win'][win] for r in p]
        check(0.7 < w[0] and w[0] > w[1] > w[2] > 0.51, f'the end of the list decides the rest, less of it for a surer false end: {w}')
        check(all(any('contradict point end at contact 4' in m for m in r['missing']) for r in p), 'and the false end is named')
        check(all(max(r['p_win'].values()) < 0.99 and not r['sure'] for r in p), 'the call stays open')
    # both false ends open: the second one is looked at although almost all is unknown by then
    cs = with_false_end(7, WINNER_A, 0.9)
    i = next(i for i, c in enumerate(cs) if c['kind'] == 'floor' and c['t'] > 6.0)
    two = cs[:i + 1] + [dict(cs[i], t=cs[i]['t'] + 0.35, y=cs[i]['y'] + (1.0 if cs[i]['y'] > 10 else -1.0), conf=0.6)] + cs[i + 1:]
    r = ev(mk_point(two, **LONG))
    j = [k for k, c in enumerate(two) if c['conf'] in (0.9, 0.6)]
    check(len(j) == 2 and all(any(f'contradict point end at contact {k} ' in m for m in r['missing']) for k in j) and r['p_win']['A'] > 0.5, f'each false end is looked at in its own step: {r["missing"]}')
    # an end that nothing contradicts stays, and one knock is no rally
    clean = rally_list(5, WINNER_A)
    check(not any('contradict' in m for m in ev(mk_point(clean, **LONG))['missing']), 'a clean end is not opened')


def test_eps1():
    """One answer at the last exchange, for the price eps1: no default, both readings, a floor, and never the serve."""
    far = [dict(c, link_p=0.4) if i == 1 else c for i, c in enumerate(rally_list(9, WINNER_A))]      # a gap early in a long rally
    p = lambda cs=far, **kw: PR.evaluate_point(mk_point(cs, **LONG), miss_rate=0.0, **kw)
    no = p()
    check('without_eps1' not in no and not any('eps1' in m for m in no['evidence']), 'no default: not given, not used')
    r = p(eps1=0.05)
    check(r['p_win']['A'] > no['p_win']['A'] + 0.03, f'the doubt of the early gap is dropped: {no["p_win"]} {r["p_win"]}')
    check(r['without_eps1']['p_win'] == no['ball_p_win'] and r['without_eps1']['reason'] == no['reason'], 'the reading without it goes along')
    check(any('eps1 used' in m for m in r['evidence']) and any(m.startswith('without eps1') for m in r['evidence']), f'evidence says so: {r["evidence"]}')
    check(r == PR.evaluate_point(mk_point(far, eps1=0.05, **LONG), miss_rate=0.0), 'as an argument or on the point')
    for bad in ('x', -0.1, 1.5, float('nan')):
        q = p(eps1=bad)
        check(q['p_win'] == no['p_win'] and 'without_eps1' not in q and any('invalid eps1' in m for m in q['missing']), f'eps1 {bad!r} is not used')
    w = [p(eps1=e)['p_win']['A'] for e in (0.0, PR.ONE_CONTACT_DOUBT, 0.05, 0.11, 0.3)]
    check(w[0] == w[1] and w[1] > w[2] > w[3] > w[4] and w[3] > no['p_win']['A'], f'the price counts as ONE_CONTACT_DOUBT at least, and a higher one drops less: {w}')
    # a call that is sure without it stays sure, and says so
    r = PR.evaluate_point(mk_point(rally_list(9, WINNER_A, conf=1.0, link=1.0), link_p=1.0, followed_for=2.0, played_on=False), miss_rate=0.0, eps1=0.11)
    check(r['sure'] and 'without_eps1' not in r and any('eps1 is not used' in m for m in r['evidence']), f'sure without eps1: {r["evidence"]}')
    # nothing is stated with a doubt, but one gap: with one answer after it no price makes the call sure
    gap = rally_list(9, WINNER_A, conf=1.0, link=1.0)
    gap.insert(2, {'t': gap[1]['t'] + 0.1, 'kind': 'unseen', 'duration': 1.0})
    for e in (0.0, 0.11):
        r = PR.evaluate_point(mk_point(gap, link_p=1.0, followed_for=2.0, played_on=False), miss_rate=0.0, eps1=e)
        check(approx(r['p_win']['A'], 1.0 - 0.5 * max(e, PR.ONE_CONTACT_DOUBT), 1e-6) and not r['sure'], f'eps1 {e}: {r["p_win"]}')
    r = PR.evaluate_point(mk_point(gap, link_p=1.0, followed_for=2.0, played_on=False), miss_rate=0.0, eps1=0.03, sure_threshold=0.95)
    check(r['p_win']['A'] > 0.98 and not r['sure'], f'one answer proves nothing, also for a caller with a lower threshold: {r["p_win"]}')
    # the end was seen, and then two knocks: at a high price the end counts, at a low one the exchange
    a, b = (p(with_false_end(5, WINNER_A), eps1=e)['p_win']['A'] for e in (0.03, 0.5))
    check(a > 0.7 and b < 0.4, f'Bayes between the end that was seen and the exchange after it: {a} {b}')
    # what was unknown already when the end was seen does not count as live: a missed hit before the end hides no end
    end = rally_list(3, WINNER_A, conf=0.999, link=0.999)
    end[2]['conf'] = 0.02
    knocks = [dict(c, t=end[-1]['t'] + c['t'], conf=0.999, link_p=0.999) for c in (h(1.0, 'B', 5, 17), fl(1.7, 5, 4), h(2.4, 'A', 5, 3), nt(2.8, z=0.4), fl(3.1, 5, 9))]
    for e in (0.0, 0.11, 0.5):
        r = p(end + knocks, eps1=e)
        check(max(r['p_win'].values()) < 0.6, f'a hit that was hardly seen, a seen end and two knocks: {r["p_win"]}')
    # the serve is never dropped; a hit that ended the point is no exchange
    ex = lambda cs, **kw: PR._last_exchange(cs, _setup(cs))
    check(ex(rally_list(2, [], serve=True)) is None, 'the serve and its return')
    cs = rally_list(3, [], serve=True)
    k = ex(cs)
    check(k and cs[k[0]]['t'] == 1.4, 'the return and its answer')
    check(ex(rally_list(2, [])) is None, 'the first hit of a list may be a serve that nobody marked')
    cs = rally_list(6, into_9())
    check(approx(cs[ex(cs)[0]]['t'], 5.6), 'the last hit that was answered')
    dead = [dict(c) for c in cs]
    dead.insert(10, dict(dead[9], t=dead[9]['t'] + 0.3))
    check(approx(dead[ex(dead)[0]]['t'], 4.2), 'two bounces between the two hits: the exchange before them')


def bounces(t, y, vy, n, first=0.55, ratio=0.8, up=True, link=1.0):
    out, dt = [], first
    for i in range(n):
        out.append(fl(t, 5.0, y, link_p=link if i else 1.0, **({'vz_out': 0.5 * PR.GRAVITY * dt} if up else {})))
        t, y, dt, vy = t + dt, y + vy * dt, dt * ratio, vy * 0.8
    return out


def test_bounce_train():
    """Three or more bounces that fit one ball that nobody touched prove one thing: inside the row no hit is hidden, with a chance under 1."""
    head = [h(0.0, 'B', 5.0, 17.0), fl(0.7, 5.0, 5.0), h(1.4, 'A', 5.0, 4.0)]
    q = dict(followed_for=2.0, played_on=False, link_p=1.0)
    p = lambda cs, **kw: ev(mk_point(cs, **{**q, **kw}))
    cap = 1.0 - PR.ONE_CONTACT_DOUBT
    train = lambda cs: PR._train(_stamped(cs), _setup(cs))
    changed = lambda cs: PR._with_train(_stamped(cs), train(cs), _setup(cs), [])
    two, three = p(head + bounces(2.1, 14.0, 2.0, 2, link=0.5)), p(head + bounces(2.1, 14.0, 2.0, 3, link=0.5))
    check(two['p_win']['A'] < 0.76 and three['p_win']['A'] > 0.9 and not three['sure'], f'a gap between two bounces stays a doubt, a third bounce that fits makes it small: {two["p_win"]} {three["p_win"]}')
    check(any('one ball that nobody touched' in m for m in three['evidence']) and not any('nobody touched' in m for m in two['evidence']), 'evidence says so')
    plain = p(head + bounces(2.1, 14.0, 2.0, 2))
    check(plain['sure'] and plain['reason'] == 'two_bounces', 'two bounces stay the ordinary case')
    # only link_p inside the row changes: not the first bounce, not what follows, no conf and no kind (review B1, fault M08)
    row = [dict(c, conf=0.9, kind_probs={'floor': 0.95, 'glass': 0.05}, link_p=0.3) for c in bounces(2.1, 14.0, 2.0, 4)]
    t = row[-1]['t']
    for after in ([], [h(t + 0.6, 'B', 5.0, 16.0, link_p=0.3)], [h(t + 0.6, 'B', 5.0, 16.0, link_p=0.3), fl(t + 1.3, 5.0, 5.0, link_p=0.3)]):
        cs = _stamped(head + row + after)
        new = changed(cs)
        check([{k: v for k, v in c.items() if k != 'link_p'} for c in new] == [{k: v for k, v in c.items() if k != 'link_p'} for c in cs], 'nothing but link_p changes')
        check([a == b for a, b in zip(new, cs)] == [True] * 4 + [False] * 3 + [True] * len(after) and all(0.3 < new[k]['link_p'] < cap for k in (4, 5, 6)), f'only inside the row: {[c.get("link_p") for c in new]}')
    check(changed(head + [dict(c, link_p=0.999) for c in row]) == _stamped(head + [dict(c, link_p=0.999) for c in row]), 'a link_p that says more stays')
    # the doubt of the first bounce stays: 45 % glass
    glass = [dict(c, kind_probs={'floor': 0.55, 'glass': 0.45}) if i == 0 else c for i, c in enumerate(bounces(2.1, 19.7, -2.0, 4))]
    check(p(head + glass)['p_win']['A'] <= p(head + glass[:2])['p_win']['A'] + 0.01, f'the first bounce may be the glass, whatever follows: {p(head + glass)["p_win"]}')
    # as far as the bounces are real, and as far as nothing lies between them
    base = train(head + bounces(2.1, 14.0, 2.0, 4))
    check(sorted(base) == [4, 5, 6] and 0.8 < base[6] <= cap, f'the bounces after the first one: {base}')
    weak = train(head + [dict(c, conf=0.55) for c in bounces(2.1, 14.0, 2.0, 3)])
    check(weak and max(weak.values()) <= cap * 0.55 ** 3 + 1e-9, f'three bounces at 0.55 are together under 0.17: {weak}')
    for name, c in (('glass', gl(2.3, 5.0, 20.0)), ('racket', h(2.3, 'B', 5.0, 15.0)), ('net', nt(2.3, z=0.4))):
        got = [train(head + bounces(2.1, 14.0, 2.0, 3)[:1] + [dict(c, conf=conf)] + bounces(2.1, 14.0, 2.0, 3)[1:]) for conf in (1.0, 0.3)]
        none = train(head + bounces(2.1, 14.0, 2.0, 3))
        check(not got[0], f'{name} inside: no train over it ({got[0]})')
        check(got[1] and approx(got[1][5], none[4] * 0.7, 1e-9), f'a {name} that is hardly real: as far as it is not real ({got[1]})')
    half = train(head + bounces(2.1, 14.0, 2.0, 3)[:1] + [gl(2.3, 5.0, 20.0, kind_probs={'glass': 0.7, 'floor': 0.3})] + bounces(2.1, 14.0, 2.0, 3)[1:])
    check(not half, f'a contact inside that is real for certain is no gap, also when it may be the floor: {half}')
    for kinds in ({'glass': 0.55, 'floor': 0.45}, {'glass': 1.0}):
        some = train(head + bounces(2.1, 14.0, 2.0, 3)[:1] + [gl(2.3, 5.0, 20.0, conf=0.4, kind_probs=kinds)] + bounces(2.1, 14.0, 2.0, 3)[1:])
        check(some and approx(some[5], none[4] * 0.6, 1e-9), f'it counts by the chance that it is not real, whatever its kinds: {some}')
    gap = train(head + bounces(2.1, 14.0, 2.0, 3)[:1] + [{'t': 2.2, 'kind': 'unseen', 'duration': 0.3}] + bounces(2.1, 14.0, 2.0, 3)[1:])
    check(gap and approx(gap[5], none[4] * math.exp(-0.3 * PR.UNSEEN_LAMBDA), 1e-9), f'a stretch with no sight lowers it by what it can hide: {gap}')
    # the fit
    chance = lambda cs: PR._train_chance(_stamped(cs))
    fit = [chance(bounces(0.0, 14.0, 2.0, 5)), chance(bounces(0.0, 14.0, 2.0, 3, up=False))]
    check(all(0.8 < v <= cap for v in fit), f'a good fit comes near the cap, with and without the speed up: {fit}')
    for name, cs in (('two bounces', bounces(0.0, 14.0, 2.0, 2)), ('the first time of a live ball', bounces(0.0, 14.0, 2.0, 3, first=1.54, ratio=0.74, up=False)),
                     ('times that grow', bounces(0.0, 14.0, 2.0, 3, ratio=1.4)), ('a ball that turns back', [fl(0.0, 5.0, 14.0), fl(0.55, 5.0, 16.0), fl(0.99, 5.0, 13.0)]),
                     ('a speed up that needs another time', [dict(c, vz_out=6.0) for c in bounces(0.0, 14.0, 2.0, 3)]),
                     ('a ball that rolls', bounces(0.0, 14.0, 2.0, 4, first=0.16)), ('both halves', bounces(0.0, 9.2, 1.0, 4)),
                     ('a bounce with no place', [dict(c, x=None, y=None) if i == 1 else c for i, c in enumerate(bounces(0.0, 14.0, 2.0, 3))]),
                     ('a bounce with no error of its place', [{k: v for k, v in c.items() if k not in ('sx', 'sy')} for c in bounces(0.0, 14.0, 2.0, 3)])):
        check(chance(cs) < 0.05, f'{name}: no train ({chance(cs)})')
    check(chance(bounces(0.0, 14.0, 2.0, 3, ratio=1.0)) < 0.5 and chance(bounces(0.0, 14.0, 2.0, 5, ratio=1.0)) < 0.2, 'equal times are no row that gets shorter')
    some = [chance(bounces(0.0, 14.0, 2.0, 3, ratio=r, up=False)) for r in (0.85, 0.93, 0.97, 1.0, 1.03, 1.1)]
    check(all(a > b for a, b in zip(some, some[1:])) and sum(0.02 < v < 0.9 for v in some) >= 2, f'a chance, not yes or no: {some}')
    loose = [chance([dict(c, sx=1.0, sy=1.0) for c in bounces(0.0, 14.0, 2.0, 3, first=0.95, ratio=r, up=False)]) for r in (0.8, 0.4, 0.2)]
    check(loose[0] > 0.8 and loose[0] > loose[1] + 0.05 > loose[2] + 0.1, f'when the places say little, times that get shorter much too fast speak against a row: {loose}')
    # (fault M11) the error of the times widens what fits: a second time that is too short speaks less against a row when the times are less exact
    off, keep = [dict(c, sx=1.0, sy=1.0) for c in bounces(0.0, 14.0, 2.0, 3, first=0.4, ratio=0.4, up=False)], PR.TRAIN_TIME_SD
    try:
        wide = []
        for PR.TRAIN_TIME_SD in (0.001, 0.012, 0.03):
            wide.append(chance(off))
    finally:
        PR.TRAIN_TIME_SD = keep
    check(wide[0] + 0.01 < wide[1] < wide[2] - 0.05, f'the error of the times counts: {wide}')
    # the last row counts, and only when no play follows it (the owner's point 108: a first serve that bounced away, the second serve, the end)
    fault = [sv(0.0), nt(0.45, z=0.4)] + bounces(0.7, 9.0, -1.5, 4, link=0.9)
    second = [sv(8.0), fl(8.6, 2.5, 14.0), h(9.2, 'B', 2.5, 17.0), fl(9.9, 5.0, 5.0), fl(10.6, 5.0, 3.0)]
    r = p(fault + second, serve_side='R', serve_number=1, server={'team': 'A'})
    check(r['winner'] == 'B' and r['reason'] == 'two_bounces', f'the point goes on after a first serve that bounced away: {r["reason"]} {r["p_win"]}')
    check(not train(fault + second), 'a serve follows the row: it says nothing')
    no_mark = fault + [{k: v for k, v in second[0].items() if k != 'is_serve'}] + second[1:]
    check(not train(no_mark), 'an exchange follows the row: it says nothing')
    end = fault + second[:3] + bounces(9.9, 5.0, -2.0, 4)
    n = len(end)
    one = head + bounces(2.1, 14.0, 2.0, 3)
    hit = one + [h(one[-1]['t'] + 0.3, 'B', 5.0, 16.0)] + bounces(one[-1]['t'] + 0.8, 5.0, -1.5, 3)
    check(sorted(train(hit)) == [8, 9], f'a hit between two rows ends the first one, which then says nothing: {train(hit)}')
    check(sorted(train(end)) == [n - 3, n - 2, n - 1], f'two rows: the one that ends the list ({train(end)})')
    check(not train(bounces(0.0, 14.0, 2.0, 5)) and p(bounces(0.0, 14.0, 2.0, 5))['p_win']['A'] == 0.5, 'a train with no hit before it says nothing')
    live = head + bounces(2.1, 14.0, 2.0, 3) + [h(4.0, 'B', 5.0, 16.0), fl(4.7, 5.0, 5.0), h(5.4, 'A', 5.0, 4.0), fl(6.1, 5.0, 15.0)]
    check(not train(live) and p(live) == ev(mk_point(live, **q)), 'play that goes on after the row reads as on the old rules')
    # one hit after a serve and a row: the serve before it was perhaps a fault (`_may_be_serve` looks at the depth of the hit too)
    for y, says in ((3.0, False), (3.5, False), (3.7, True), (8.5, True)):
        cs = [h(0.0, 'A', 5.0, y)] + bounces(0.8, 14.0, 2.0, 4) + [h(5.0, 'B', 5.0, 16.0)]
        check(bool(train(cs)) is says, f'a first hit from y={y} that {"cannot" if says else "may"} be a serve, a row and a hit: {train(cs)}')


def _stamped(cs):
    return [dict(c, _t=c['t']) for c in cs]


def test_knocks_after_the_stop():
    """A knock after t_stop does not say that play went on, unless a ball that bounced once could still be up."""
    one = [h(0.0, 'A', 5.0, 4.0), fl(0.7, 5.0, 15.0)]
    knock = lambda w: [h(0.7 + w, 'B', 5.0, 16.0), fl(1.4 + w, 5.0, 5.0), fl(2.1 + w, 5.0, 3.0)]
    stop = lambda cs, t=1.0, **kw: ev(mk_point(cs, t_stop=t, t_stop_s=0.05, followed_for=2.0), **kw)
    for w in (0.8, 1.5, 2.1, PR.SECOND_BOUNCE_S - 0.05):
        r = stop(one + knock(w))
        check(not r['sure'] and approx(r['p_win']['A'], 0.5, 1e-3), f'{w} s after the bounce it may be the return: {r["p_win"]}')
    for w in (PR.SECOND_BOUNCE_S + 0.05, 3.0, 4.0):
        r = stop(one + knock(w))
        check(r['winner'] == 'A' and r['reason'] == 'not_returned' and r['p_win']['A'] > 0.95, f'{w} s after it the ball was down again: {r["p_win"]}')
    r = stop(one[:1] + knock(3.0), 0.5)
    check(approx(r['p_win']['A'], 0.5, 1e-3), f'no bounce was seen: the ball may have been up all the time: {r["p_win"]}')
    # point 8 of the development film: 3.5 s between two bounces, because a hit between them is missing. Then the late hit may be a return
    def back(*ts, conf=1.0):
        cs, k = _stamped([h(0.0, 'A', 5.0, 4.0)] + [fl(t, 5.0, 17.0, conf=conf) for t in ts[:-1]]), _stamped([h(ts[-1], 'B', 5.0, 16.0)])
        return sum(w for w, _, b in PR._hit_back(cs, k, _setup(cs)) if b)
    check(back(1.0, 2.5, 5.4) == back(1.0, 5.4) == 0.0 and back(1.0, 4.5, 5.4) == back(1.0, 2.9) == 1.0, 'the time that is too long proves nothing when it lies between two bounces')
    check(approx(back(1.0, 5.4, conf=0.6), 0.4), f'a bounce at 0.6 proves that the ball was down on 0.6 of the weight: {back(1.0, 5.4, conf=0.6)}')
    cs, k = _stamped([h(0.0, 'A', 5.0, 4.0)]), _stamped([h(2.0, 'B', 5.0, 16.0, conf=0.3)])
    up = sum(w for w, _, b in PR._hit_back(cs, k, _setup(cs)) if b)
    check(approx(up, 0.3), f'no bounce was seen: a knock at 0.3 opens 0.3 and not all: {up}')
    # a pair after the stop: a rally that went on, or two knocks. Without eps1 nobody knows
    end = one + [fl(1.4, 5.0, 17.0)]
    pair = [h(3.4, 'B', 5.0, 16.0), fl(4.1, 5.0, 5.0), h(4.8, 'A', 5.0, 4.0), fl(5.5, 5.0, 15.0)]
    more = pair + [h(6.2, 'B', 5.0, 16.0), fl(6.9, 5.0, 5.0)]
    for e in (None, 0.0):
        check(approx(stop(end + pair, 1.7, eps1=e)['p_win']['A'], 0.5), f'eps1 {e}: open')
    d = PR.ONE_CONTACT_DOUBT
    for e in (0.05, 0.11, 1.0):
        r, r2 = stop(end + pair, 1.7, eps1=e), stop(end + more, 1.7, eps1=e)
        check(approx(r['p_win']['A'], 1.0 - 0.5 * d / (d + e), 1e-6) and approx(r2['p_win']['A'], 0.5, 1e-6), f'eps1 {e}: {r["p_win"]} {r2["p_win"]}')
        check(not r['sure'] and r['p_win']['A'] < 0.99 and approx(r['without_eps1']['p_win']['A'], 0.5) and any('eps1 used' in m for m in r['evidence']), f'never sure, and both readings: {r}')


def test_near_the_net():
    """A later bounce close to the net line counts for the other side only as far as its error lets it."""
    q = dict(followed_for=2.0, played_on=False)
    def p(y, sy=0.12):
        cs = [h(0.0, 'B', 2.0, 4.0), nt(0.77, x=4.5, z=0.6), fl(0.99, 4.5, 9.95, sy=0.12), fl(1.35, 4.5, y, sy=sy), fl(1.6, 4.5, 9.0, sy=0.12)]
        return ev(mk_point(cs, {'near': 'B', 'far': 'A'}, **q))
    w = [p(y)['p_win']['A'] for y in (9.6, 10.01, 10.05, 10.12, 10.3, 10.8)]
    check(p(9.6)['sure'] and all(a > b for a, b in zip(w, w[1:])) and w[1] > 0.9 and w[-1] < 0.51, f'1 cm over the line opens little, 0.8 m opens all: {w}')
    check(not p(10.01)['sure'], 'but it is not sure')
    side = []
    for y in (9.6, 10.01, 10.12, 10.8):                      # the side of the first bounce is rewritten by the last one as far as no bounce says otherwise
        cs = _stamped([h(0.0, 'B', 2.0, 4.0), nt(0.77, x=4.5, z=0.6), fl(0.99, 4.5, 9.95, sy=0.12), fl(1.35, 4.5, y, sy=0.12), fl(1.6, 4.5, 9.0, sy=0.12)])
        g = _setup(cs)
        g.team_end, g.ends = {'B': 'near', 'A': 'far'}, {'near': 'B', 'far': 'A'}
        PR._side_from_later_bounces(cs, g)
        side.append(cs[2].get('_near_p'))
    own = PR.norm_cdf((10.0 - 9.95) / 0.12)
    check(side[0] > 0.99 and side[0] > side[1] > side[2] > own - 1e-6 and (side[3] is None or approx(side[3], own, 1e-3)), f'the side of the first bounce: {side}, by itself {own}')
    check(p(10.05, 0.5)['p_win']['A'] > p(10.05, 0.12)['p_win']['A'] > p(10.05, 0.01)['p_win']['A'] + 0.1, 'the error of the place decides how much')


def test_long_time_between_bounces():
    """Two bounces more than SECOND_BOUNCE_S apart are not one double bounce: a contact between them is missing."""
    p = lambda t, *mid: ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(1.0, 5.0, 15.0), *mid, fl(1.0 + t, 5.0, 17.0, link_p=0.9999)], followed_for=2.0, played_on=False, link_p=1.0))
    a, b = p(2.4), p(2.6)
    check(a['p_win']['A'] > 0.99 and a['reason'] == 'two_bounces', f'2.4 s: the second bounce {a["p_win"]}')
    check(b['p_win']['A'] < 0.6 and any('a contact between them is missing' in m for m in b['missing']), f'2.6 s: open, whatever link_p says {b["p_win"]}')
    check(p(2.6, {'t': 1.5, 'kind': 'unseen', 'duration': 0.01})['p_win']['A'] < 0.6, 'also with an unseen stretch between them')
    check(p(3.0, gl(2.0, 5.0, 20.0))['p_win']['A'] > 0.99, 'the glass between them starts a new time')
    lob = ev(mk_point([h(0.0, 'A', 5.0, 4.0), fl(2.8, 5.0, 15.0), fl(3.8, 5.0, 17.0)], followed_for=2.0, played_on=False, link_p=1.0))
    check(lob['p_win']['A'] > 0.99 and not any('a contact between them is missing' in m for m in lob['missing']), f'a lob of 2.8 s is no pair of bounces {lob}')
    # the share: as far as both bounces are real, the ball was live, and t_stop does not cut off the second one
    def share(cs, eps=None, eps1=None, **point):
        g = _setup(_stamped(cs))
        g.eps, g.eps1, g.point = eps, eps1, dict(g.point, **point)
        return PR._missing_share(_stamped(cs), g, [])
    pair = lambda c1=1.0, c2=1.0: [h(0.0, 'A', 5.0, 4.0), fl(1.0, 5.0, 15.0, conf=c1), fl(4.0, 5.0, 17.0, conf=c2)]
    check(share(pair()) > 0.99 and approx(share(pair(0.8, 0.7)) / share(pair()), 0.56, 0.02), f'two bounces at 0.8 and 0.7: {share(pair(0.8, 0.7))}')
    dead = [h(0.0, 'A', 5.0, 4.0), fl(1.0, 5.0, 15.0), fl(1.6, 5.0, 17.0), fl(4.6, 5.0, 17.0)]
    check(share(dead) < 0.01, f'the ball was dead before the long time: {share(dead)}')
    check(share(pair(), t_stop=2.0, t_stop_s=0.05) < 0.01 and share(pair(), t_stop=6.0, t_stop_s=0.05) > 0.99, 'a second bounce after t_stop is a bounce of a dead ball')
    on = pair() + [dict(c, t=c['t'] + 5.0) for c in rally_list(5, WINNER_A, conf=1.0, link=1.0)]
    check(share(on) > 0.9 and share(on, eps=0.005) < 0.1, f'a rally that went on after it drops the doubt as every doubt from before: {share(on)} {share(on, eps=0.005)}')
    early = with_false_end(5, WINNER_A[:1])
    early += [dict(early[-1], t=early[-1]['t'] + 3.0)]
    check(share(early, eps1=0.05) > share(early) + 0.1, f'the reading with eps1 takes the live share of that reading: {share(early)} {share(early, eps1=0.05)}')


def test_ball_too_fast_after_the_wall():
    """A ball does not leave the glass or the fence faster than it came. When it does, a hit is missing there (the owner's rally 1455)."""
    for wall in (gl, fn):
        p = lambda t, y=10.1, x0=4.0, **kw: ev(mk_point([h(0.0, 'A', 5.0, x0, z=1.0, sz=0.05), wall(1.6, 5.0, 20.0, **{'z': 2.0, 'sz': 0.05, **kw}), fl(1.6 + t, 5.0, y, z=0.03, sz=0.05)], followed_for=2.0, played_on=False, link_p=1.0))
        a, b = p(1.5), p(0.52)
        check(a['p_win']['B'] > 0.99 and a['reason'] == 'glass_or_fence_before_floor', f'6.6 m/s after 10 m/s: straight into the wall {a}')
        check(b['p_win']['B'] < 0.55 and any('a hit is missing there' in m for m in b['missing']), f'19 m/s after 10 m/s: open {b}')
        check(p(0.8)['p_win']['B'] > 0.99, '12.4 m/s after 10 m/s: under WALL_GAIN with the errors of the places')
        check(not any('a hit is missing there' in m for m in p(0.52, sz=None)['missing'] + p(0.52, z=None)['missing']), 'no height or no error of it: the speed is not known and nothing is said')
        w = [p(0.52, sy=sy)['p_win']['B'] for sy in (0.05, 1.0, 2.0, 4.0)]
        check(all(a < b for a, b in zip(w, w[1:])) and w[0] < 0.51 and w[-1] > 0.8, f'the less is known of the place, the less it says on the speed: {w}')
        check(not any('a hit is missing there' in m for m in p(0.52, x0=12.0)['missing']), 'only when the ball crossed the net before the wall')
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0), gl(1.6, 5.0, 20.0), h(2.1, 'B', 5.0, 10.1)], followed_for=2.0))
    check(not any('a hit is missing there' in m for m in r['missing']), 'a racket contact after the wall is a hit that the list has')
    fast = lambda y0, last: _stamped([h(0.0, 'A', 5.0, y0, z=1.0, sz=0.05), gl(1.6, 5.0, 20.0, z=2.0, sz=0.05), last])
    check(not PR._hidden_contacts(fast(4.0, h(2.12, 'B', 5.0, 10.1, z=1.0, sz=0.05))), 'also when each height is known')
    ground = fl(2.12, 5.0, 10.1, z=0.03, sz=0.05)
    check(PR._faster_after(*fast(4.0, ground)) > 0.99 and PR._faster_after(*fast(12.0, ground)) == 0.0, 'a ball that did not cross the net before the wall')
    # the whole speed: a high lob into the wall turns its speed down into speed along the floor, and a place with no height gives no speed
    lob = lambda **kw: ev(mk_point([h(0.0, 'A', 5.0, 12.0 - 6.0, z=1.0, sz=0.05), gl(2.2, 5.0, 20.0, z=1.0, sz=0.05, **kw), fl(2.65, 5.0, 14.0, z=0.03, sz=0.05)], followed_for=2.0, played_on=False, link_p=1.0))
    check(not any('a hit is missing there' in m for m in lob()['missing']), f'6.4 m/s along the floor and 10.8 m/s down, then 13.3 m/s: no hit is needed {lob()["missing"]}')
    # a bounce that may be invented lies between the wall and a bounce 5 s later: that is no single flight and shows no speed (point 88 of the film)
    late = [h(0.0, 'A', 5.0, 4.0, z=1.0, sz=0.05), gl(1.6, 5.0, 20.0, z=2.0, sz=0.05), fl(2.4, 5.0, 17.0, z=0.03, sz=0.05, conf=0.8), fl(6.8, 5.0, 7.0, z=0.03, sz=0.05)]
    check(not any('a hit is missing there' in m for m in ev(mk_point(late, followed_for=2.0, played_on=False, link_p=1.0))['missing']), 'a time of 5 s after the wall is no speed')
    # as far as the contacts are real and of their kind
    q = lambda conf: ev(mk_point([h(0.0, 'A', 5.0, 4.0, z=1.0, sz=0.05), gl(1.6, 5.0, 20.0, z=2.0, sz=0.05, conf=conf), fl(2.12, 5.0, 10.1, z=0.03, sz=0.05)], followed_for=2.0, played_on=False, link_p=1.0))
    u = [q(c)['reason_probs']['unknown'] for c in (1.0, 0.8, 0.5)]
    check(u[0] > 0.99 and u[0] > u[1] > u[2], f'the wall contact counts as far as it is real: {u}')


def test_stop_in_an_unseen_stretch():
    """t_stop inside a stretch where the ball is not seen: the end may have been cut off, so the doubt of the whole stretch stays."""
    one = [h(0.0, 'A', 5.0, 4.0), fl(0.7, 5.0, 15.0)]
    p = lambda cs, t: ev(mk_point(cs, t_stop=t, t_stop_s=0.05, followed_for=2.0))
    check(p(one, 1.9)['sure'], 'no gap: nobody returned it')
    for length in (0.5, 1.0, 2.0):
        for t in (0.9, 0.8 + 0.5 * length, 0.75 + length):
            for after in ([], [fl(1.0 + length, 5.0, 5.0)]):
                r = p(one + [{'t': 0.8, 'kind': 'unseen', 'duration': length}] + after, t)
                check(not r['sure'] and r['reason_probs']['unknown'] > 0.9 * (1.0 - math.exp(-PR.UNSEEN_LAMBDA * length)) and any('unseen gap' in m for m in r['missing']), f'{length} s with no sight, stop at {t}: {r}')


# ================================================================ 5c. The blockers of the first review of these rules
def rk(t, who, x, y, conf=1.0, kp=1.0, wp=1.0, lp=1.0, sx=0.1, sy=0.2):
    return {'t': t, 'kind': 'racket', 'x': x, 'y': y, 'sx': sx, 'sy': sy, 'conf': conf, 'who': {who: wp, PR.other_team(who): 1.0 - wp}, 'link_p': lp, 'kind_probs': {'racket': kp, 'other': 1.0 - kp}}


def bn(t, y, conf=1.0, kp=1.0, lp=1.0, **kw):
    return dict({'t': t, 'kind': 'floor', 'x': 5.0, 'y': y, 'sx': 0.05, 'sy': 0.05, 'conf': conf, 'link_p': lp, 'kind_probs': {'floor': kp, 'other': 1.0 - kp}}, **kw)


def test_review_blockers():
    """Each case of the review of 24 December 2026: the number of the rules before this change is the limit for the wrong team."""
    pt = lambda cs, mr=0.02, **kw: PR.evaluate_point(mk_point(cs, miss_rate=mr, **{'followed_for': 2.0, 'played_on': False, **kw}))
    # 1A: a body contact that no finder sees, then a row of bounces on the other side
    for q, lp, most in ((0.999, 0.9995, 0.983311), (0.9999, 0.9999, 0.984805)):
        cs, dt, y, vy, t = [rk(0.0, 'B', 5.0, 16.0, q, q, q, lp), rk(0.6, 'A', 5.0, 4.0, q, q, q, lp)], 0.55, 8.0, -2.0, 1.2
        for _ in range(3):
            cs.append(bn(t, y, q, q, lp, vz_out=0.5 * 9.81 * dt))
            t, y, dt, vy = t + dt, y + vy * dt, dt * 0.8, vy * 0.8
        r = pt(cs)
        check(r['p_win']['B'] <= most and not r['sure'], f'1A: a row does not remove the doubt of the contacts before it: {r["p_win"]}')
    # 1B: the first bounce is 45 % glass
    for hc, hk, most in ((0.97, 0.98, 0.5575), (1.0, 1.0, 0.566)):
        cs = [rk(0.0, 'B', 5.0, 16.0, hc, hk, hk, 0.999), dict(bn(0.8, 0.25, 0.95, 1.0, 0.999, vz_out=0.5 * 9.81 * 0.6), sx=0.03, sy=0.03, kind_probs={'floor': 0.55, 'glass': 0.45}),
              bn(1.4, 2.5, 0.97, 0.98, 0.999, vz_out=0.5 * 9.81 * 0.48), bn(1.88, 3.94, 0.97, 0.98, 0.999)]
        check(pt(cs)['p_win']['B'] <= most, f'1B: the glass share of the first bounce stays: {pt(cs)["p_win"]}')
    # 2: two invented bounces make a row in the middle of a rally
    A, F = (lambda t, w, x, y: rk(t, w, x, y, 0.97, 0.98, 0.98, 0.999)), (lambda t, y: bn(t, y, 0.97, 0.98, 0.999))
    cs = [A(0.0, 'A', 5.0, 4.0), F(0.7, 15.0), A(1.4, 'B', 5.0, 16.0), F(2.0, 5.0), bn(2.5, 4.2, 0.55, 0.95, 0.5), bn(2.9, 3.69, 0.55, 0.95, 0.5), A(3.1, 'A', 5.0, 4.0), F(3.7, 15.0),
          A(4.3, 'B', 5.0, 16.0), F(4.9, 5.0), A(5.5, 'A', 5.0, 4.0), F(6.1, 15.0), F(6.7, 17.0)]
    check(pt(cs, eps=0.005)['p_win']['A'] >= 0.8357, f'2: live play after a row is not cut off: {pt(cs, eps=0.005)["p_win"]}')
    # 3: an end at 0.08 and nothing unknown: one answer cannot make the call sure
    cs = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), bn(1.3, 17.0, 0.08), rk(2.0, 'B', 5.0, 16.0), bn(2.6, 5.0), rk(3.2, 'A', 5.0, 4.0), bn(3.8, 4.0)]
    without = pt(cs, 0.0)
    for e in (0.0, 0.01, 0.03, 0.11, 0.5, 1.0):
        r = pt(cs, 0.0, eps1=e)
        check(not without['sure'] and not r['sure'] and r['p_win']['B'] <= 1.0 - 0.5 * PR.ONE_CONTACT_DOUBT + 1e-9, f'3: eps1 {e}: {r["p_win"]}')
    live = PR._dead_before_exchange({('live', 'B', 'rally', 1, None, False): 1.0}, 0.0)
    check(approx(live[1], 1.0 - PR.ONE_CONTACT_DOUBT) and approx(sum(live[0].values()), PR.ONE_CONTACT_DOUBT), f'the price stands also when nothing was seen or unknown before: {live}')
    end = ('ended', 'A', 'two_bounces', False)
    dead = PR._dead_before_exchange({end: 1.0}, 0.5)[0]
    check(approx(dead[end], 1.0 - PR.ONE_CONTACT_DOUBT) and approx(dead[PR.AFTER_END], PR.ONE_CONTACT_DOUBT), f'an end that was seen before an exchange keeps the doubt of one contact: {dead}')
    # 4: the first bounce before the stop may be invented; then the clock starts at the next one
    ghost = lambda c: [rk(0.0, 'A', 5.0, 4.0), bn(0.1, 15.0, c), bn(1.0, 15.0), rk(2.7, 'B', 5.0, 16.0), bn(3.3, 5.0), bn(3.9, 3.0)]
    w = [pt(ghost(c), 0.0, t_stop=2.2, t_stop_s=0.05) for c in (0.3, 0.45, 0.55, 0.9)]
    check(w[2]['p_win']['A'] <= 0.775 and not any(r['sure'] for r in w) and all(a['p_win']['A'] < b['p_win']['A'] for a, b in zip(w, w[1:])), f'4: as far as the first bounce is real: {[r["p_win"]["A"] for r in w]}')
    # 4, older: a return 1.6 s after the bounce of a high lob, and a ghost hit of the same team before the return
    lob = [rk(0.0, 'A', 5.0, 4.0), bn(2.4, 15.0), rk(4.0, 'B', 5.0, 17.0), bn(4.6, 5.0), bn(5.2, 3.0)]
    r = pt(lob, 0.0, t_stop=3.0, t_stop_s=0.05)
    check(not r['sure'] and r['p_win']['A'] < 0.51, f'4: the return of a high lob after a stop that came too early: {r["p_win"]}')
    for conf in (1.0, 0.6):
        same = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), rk(2.2, 'A', 5.0, 4.0, conf), rk(2.4, 'B', 5.0, 16.0), bn(3.0, 5.0), bn(3.6, 3.0)]
        r = pt(same, 0.0, t_stop=2.0, t_stop_s=0.05)
        check(not r['sure'] and r['p_win']['A'] < 0.51, f'4: a ghost hit of the same team does not hide the return: {r["p_win"]}')
    # 4: a weak hit before the stop, of either team, does not hide the return
    for by, t, most in (('A', 1.95, 0.51), ('B', 1.0, 0.62)):
        ghost = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), rk(t, by, 5.0, 4.0 if by == 'A' else 16.0, 0.6), rk(2.1, 'B', 5.0, 16.0), bn(2.7, 5.0), bn(3.3, 3.0)]
        r = pt(ghost, 0.0, t_stop=2.02 if by == 'A' else 1.9, t_stop_s=0.01)
        check(not r['sure'] and r['p_win']['A'] < most, f'4: a ghost hit of {by} before the stop: {r["p_win"]}')
    # 6: no branch may win because another one is opened
    glass = dict(gl(1.6, 5.0, 19.5, z=2.0, sz=0.05), sx=0.05, sy=0.05, conf=1.0, kind_probs={'glass': 0.6, 'racket': 0.4}, who={'B': 1.0, 'A': 0.0}, link_p=1.0)
    wall = [dict(rk(0.0, 'A', 5.0, 4.0), z=1.0, sz=0.05), glass, bn(2.1, 9.0, z=0.03, sz=0.05), rk(2.7, 'A', 5.0, 5.0), bn(3.3, 15.0), bn(3.9, 17.0)]
    far = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), dict(bn(3.3, 16.0), kind_probs={'floor': 0.65, 'racket': 0.35}, who={'B': 1.0, 'A': 0.0}), bn(4.0, 5.0), bn(4.6, 3.0)]
    for name, cs, lead in (('the wall', wall, 'B'), ('two bounces', far, 'A')):
        a, b = without_missing(mk_point(cs, followed_for=2.0, played_on=False)), pt(cs, 0.0)
        check(a['winner'] == lead and 0.5 <= b['p_win'][lead] < a['p_win'][lead] - 0.03, f'6: {name}: the rule brings the call nearer to open and does not turn it: {a["p_win"]} {b["p_win"]}')
    # 6, item 1: a later contact contradicts an end only as far as it is real
    end = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), bn(1.3, 17.0), dict(gl(1.31, 5.0, 20.0), link_p=1.0)]
    w = [pt(end + [rk(2.0, 'B', 5.0, 16.0, c), rk(2.6, 'A', 5.0, 4.0, c)], 0.0)['p_win']['A'] for c in (0.1, 0.5, 0.8, 1.0)]
    check(approx(w[1], 1.0 - 0.5 * 0.25, 0.01) and all(a > b for a, b in zip(w, w[1:])) and approx(w[3], 0.5, 0.01), f'6: two ghosts at 0.5 are both real on 0.25 of the weight: {w}')


def test_second_review():
    """The cases of the second review of 24 December 2026, and the faults N01 to N16 that no test saw then."""
    pt = lambda cs, mr=0.0, **kw: PR.evaluate_point(mk_point(cs, miss_rate=mr, **{'followed_for': 2.0, 'played_on': False, **kw}))
    stop = dict(t_stop=2.0, t_stop_s=0.05)
    # NB1: the part of a contact that is left after a split keeps its stated doubt (faults N03, N05)
    for main, other, y, win in (('glass', 'floor', 20.0, 'B'), ('fence', 'floor', 20.0, 'B'), ('floor', 'glass', 15.0, 'A')):
        for p in (0.99, 0.995, 0.999):
            cs = [rk(0.0, 'A', 5.0, 4.0), dict(gl(0.7, 5.0, y), kind=main, conf=1.0, link_p=1.0, kind_probs={main: p, other: 1.0 - p}), rk(3.5, 'B', 5.0, 16.0)]
            a, b = pt(cs[:2], t_stop=None), pt(cs, **stop)
            check(not a['sure'] and not b['sure'] and b['winner'] == win and b['p_win'][win] <= 1.0 - 0.5 * PR.ONE_CONTACT_DOUBT + 1e-6, f'NB1 {main} {p}: {a["p_win"]} {b["p_win"]} {b["sure"]}')
    r = pt([rk(0.0, 'A', 5.0, 4.0), dict(gl(0.7, 5.0, 19.5), conf=1.0, link_p=1.0, kind_probs={'glass': 0.6, 'floor': 0.4}), rk(3.5, 'B', 5.0, 16.0)], **stop)
    check(approx(r['p_win']['B'], 0.6, 0.02), f'the glass share of a split bounce stays glass: {r["p_win"]}')
    rng = random.Random(20261224)
    for n in range(3000):
        kinds = rng.sample(['floor', 'glass', 'fence', 'net', 'racket', 'body', 'other'], rng.randint(1, 4))
        c = {'t': 0.0, 'kind': rng.choice(kinds + ['floor']), 'conf': rng.choice([1.0, 1.0, 0.999, 0.6, 0.0])}
        if rng.random() < 0.8:
            c['kind_probs'] = {k: rng.choice([1.0, 0.5, 0.005, 0.0]) for k in kinds}
        if rng.random() < 0.2:
            del c['conf']
        for k in (*PR.NON_UNSEEN_KINDS, 'other'):
            check(not PR._has_stated_doubt(c) or PR._has_stated_doubt(PR._not_a(c, k)), f'no longer in doubt: {c} without {k}: {PR._not_a(c, k)}')
    # NB2: a guard makes no end of a let, and weak evidence does not move what a guard opened
    serve = [dict(rk(0.0, 'A', 7.5, 2.5, sy=0.1), is_serve=True), nt(0.4, z=0.9, sz=0.02, conf=0.6, link_p=1.0), dict(bn(0.8, 14.0), x=2.5), dict(bn(3.6, 16.0, 0.5), x=2.5)]
    q = dict(serve_number=1, serve_side='R', server={'team': 'A'})
    far = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), dict(bn(3.5, 16.0), kind_probs={'floor': 0.55, 'racket': 0.45}, who={'B': 1.0, 'A': 0.0}), bn(4.2, 5.0), bn(4.8, 3.0)]
    for cs, kw in ((serve, q), (far, {}), (serve[:1] + [dict(bn(0.7, 17.0), x=2.5, sy=0.2), dict(bn(3.5, 18.0), x=2.5)], q)):
        for weak in (None, {'behaviour': {'kind': 'celebration', 'winner': 'A', 'p': 0.8}}, {'behaviour': {'kind': 'celebration', 'winner': 'B', 'p': 0.8}}, {'change_of_ends': True}):
            a, b = without_missing(mk_point(cs, miss_rate=0.0, followed_for=2.0, played_on=False, weak=weak, **kw)), pt(cs, weak=weak, **kw)
            check((a['ended'] or not b['ended']) and opened(a, b), f'NB2, weak {weak}: {a["ended"]} {a["p_win"]} to {b["ended"]} {b["p_win"]}')
    check(not pt(serve, **q)['ended'] and pt(serve, **q)['reason'] == 'let', 'NB2: the let stays a let')
    let = PR._toward_unknown({('let', 1, False): 0.6, ('ended', 'A', 'net', False): 0.4}, 0.5)
    check(let == {('let', 1, False): 0.3, ('let', 1, True): 0.3, ('ended', 'A', 'net', False): 0.2, PR.GUARDED: 0.2}, f'a guard takes the proof of a let and not the let: {let}')
    # NB3: a hit after the stop counts by its chance. It speaks against "not returned" only, so it can turn a call, and it proves nothing
    mixed = lambda c, f=0.6: pt([rk(0.0, 'A', 5.0, 4.0), dict(bn(0.7, 19.5), kind_probs={'floor': f, 'glass': 1.0 - f})] + ([rk(2.0, 'B', 5.0, 16.0, c)] if c else []), t_stop=1.3, t_stop_s=0.05)['p_win']['A']
    for f in (0.5, 0.6):
        w = [mixed(c, f) for c in (0.0, 0.49, 0.5, 0.51, 1.0)]
        check(max(w[1:4]) - min(w[1:4]) < 0.02 and all(a >= b - 1e-9 for a, b in zip(w, w[1:])), f'NB3: no jump at 0.5: {w}')
    check(mixed(0.0) > 0.55 and mixed(1.0) < 0.35, 'NB3: such a hit can turn a call')
    for point in (dict(link_p=0.5), dict(link_p=0.5, played_on=None), dict(followed_for=0.3), dict(link_p=None, followed_for=None)):
        for t in (2.2, 4.2):
            for conf in (0.3, 0.5, 0.999):
                cs = [rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0)]
                a, b = pt(cs, **{**stop, **point}), pt(cs + [rk(t, 'B', 5.0, 16.0, conf)], **{**stop, **point})
                check(a['sure'] or not b['sure'], f'NB3: a knock at {conf} proves nothing: {point} {a["p_win"]} {b["p_win"]}')
    # NB4: whatever lies between the two contacts of one time
    for mid in ({'t': 0.7, 'kind': 'unseen', 'duration': 0.0}, gl(0.7, 5.0, 20.0), nt(0.7)):
        r = pt([rk(0.0, 'A', 5.0, 4.0), bn(0.7, 15.0), mid, bn(0.7, 17.0)])
        check(not r['sure'] and any('at the same time' in m for m in r['missing']), f'NB4: {mid["kind"]} between: {r["missing"]}')
    # NB5: the price of eps1 is paid once
    fast = [rk(0.0, 'A', 5.0, 4.0), bn(0.6, 15.0), rk(1.2, 'B', 5.0, 16.0), bn(1.8, 5.0), dict(rk(2.4, 'A', 5.0, 4.0), z=1.0, sz=0.05), gl(4.0, 5.0, 20.0, z=2.0, sz=0.05, conf=1.0, link_p=1.0), bn(4.52, 10.1, z=0.03, sz=0.05)]
    for e in (None, 0.05, 0.11, 0.5, 1.0):
        check(approx(pt(fast, eps1=e)['p_win']['B'], 0.5, 1e-3), f'NB5: eps1 {e}: {pt(fast, eps1=e)["p_win"]}')
    # a row that raises nothing is not used (review S2)
    head = [h(0.0, 'B', 5.0, 17.0), fl(0.7, 5.0, 5.0), h(1.4, 'A', 5.0, 4.0)]
    keep, used = PR._at_most, []
    try:
        PR._at_most = lambda d, m: used.append(1) or keep(d, m)
        for link, n in ((0.999, 0), (0.3, 1)):
            used.clear()
            pt(head + bounces(2.1, 14.0, 2.0, 4, link=link), link_p=1.0)
            check(len(used) == n, f'a row with link_p {link}: {len(used)} looks at the limit')
    finally:
        PR._at_most = keep
    # N01, N02: no ball is that fast; a hit on the own side of the hitter is no return
    def back(kept, cut):
        cs = _stamped(kept + cut)
        return sum(w for w, _, b in PR._hit_back(cs[:len(kept)], cs[len(kept):], _setup(cs)) if b)
    one = [h(0.0, 'A', 5.0, 4.0), fl(0.05, 5.0, 15.0)]
    check(back(one, [h(0.2, 'B', 5.0, 16.0)]) == 0.0 and back(one, [h(0.8, 'B', 5.0, 16.0)]) == 1.0, 'N01: 12 m in 0.2 s is no return')
    check(back(one, [h(1.5, 'B', 5.0, 4.0)]) == 0.0, 'N02: a hit of B on the side of A is no return')
    # N06, N07: a stretch with no sight is no contact; a contact that may not be real does not end a time
    row = lambda *cs: PR._no_long_gap(_stamped(list(cs)))
    check(row(fl(0.0, 5, 15), {'t': 1.5, 'kind': 'unseen', 'duration': 0.1}, fl(3.0, 5, 15)) == 0.0, 'N06: 3 s with a stretch with no sight inside')
    check(approx(row(fl(0.0, 5, 15), fl(1.0, 5, 15, conf=0.3), fl(2.0, 5, 15)), 1.0) and approx(row(fl(0.0, 5, 15), fl(1.5, 5, 15, conf=0.3), fl(3.0, 5, 15)), 0.3), 'N07: a weak bounce between two bounces')
    # N08, N09: what shows a rally that goes on
    on = lambda reasons, *cs: PR._has_rally_continuation(_stamped([fl(0.0, 5.0, 5.0), *cs]), 0, reasons)
    check(on({'own_floor'}, h(1.0, 'B', 5, 15), fl(1.5, 5, 14), fl(2.0, 5, 13)) == 1.0 and on({'own_floor'}, h(1.0, 'B', 5, 15), fl(1.5, 5, 14)) == 0.0, 'N08: two contacts after the hit')
    check(on({'comeback'}, h(1.0, 'B', 5, 15), fl(1.5, 5, 14)) == 1.0 and on({'two_bounces'}, h(1.0, 'B', 5, 15), fl(1.5, 5, 14)) == 0.0, 'N09: a comeback')
    # N10: up and down at the wall
    flight = _stamped([h(0.0, 'A', 5.0, 6.2, z=1.0, sz=0.05), gl(1.5, 5.0, 20.0, z=0.6, sz=0.05), fl(2.0, 5.0, 12.5, z=0.03, sz=0.05)])
    check(PR._faster_after(*flight) < 0.01, 'N10: gravity works down')
    # N11: a weak contact does not hide the next one
    found = PR._hidden_contacts(_stamped([fl(1.0, 5, 15), gl(2.0, 5, 20, conf=0.1), fl(4.0, 5, 15)]))
    check(len(found) == 1 and approx(found[0][2], 0.9), f'N11: 3 s between two bounces, with a weak contact between them: {found}')
    # N12: the time to the first bounce of a row, also when the row is read from its end
    slow = _stamped(head[:1] + [fl(1.0, 5.0, 14.0), fl(1.995, 5.0, 14.4), fl(3.0, 5.0, 14.8)])
    check(PR._train(slow, _setup(slow)) == {}, f'N12: a time over {PR.TRAIN_FIRST_S} s is no part of a row')
    # N14: the limit is for each team
    a, b = {('ended', 'A', 'net', False): 0.65, ('ended', 'B', 'net', False): 0.35}, {('ended', 'A', 'net', False): 0.1, ('ended', 'B', 'net', False): 0.9}
    m = PR._at_most(a, b)
    check(approx(sum(w if s[1] == 'A' else -w for s, w in m.items() if s[0] == 'ended'), 0.0), f'N14: the limit leads for B: nothing for A: {m}')
    # N15: a call that is sure without eps1 stays only when the reading with it says the same
    sure = [rk(0.0, 'B', 5.0, 14.5), rk(0.9, 'A', 5.0, 5.5), gl(2.1, 5.0, 19.8, conf=1.0, link_p=1.0)]
    check(pt(sure)['sure'] and pt(sure, eps1=0.05)['sure'] and not pt(sure, eps1=1.0)['sure'], 'N15: eps1 1.0 says that nobody knows')
    # N16: a rally heals only what lies before it
    cs = _stamped(rally_list(5, WINNER_A[:1], conf=1.0, link=1.0))
    cs += _stamped([dict(cs[-1], t=cs[-1]['t'] + 3.0)])
    check(PR._missing_share(cs, _setup(cs), []) > 0.9, 'N16: a contact is missing after the rally')


def opened(a, b):
    """True when call b is call a or nearer to open: no team above its chance in a, or above 0.5 when that is more."""
    return all(b[key][tm] <= max(0.5, a[key][tm]) + 1e-9 for key in ('p_win', 'ball_p_win') for tm in ('A', 'B'))


def without_missing(point, **kw):
    """The call with no look at contacts that must be missing."""
    keep, PR._hidden_contacts = PR._hidden_contacts, lambda contacts: []
    try:
        return ev(point, **kw)
    finally:
        PR._hidden_contacts = keep


def test_broken_input():
    """Broken input gives no crash and no sure call, and `missing` says why."""
    good = lambda: [h(0.0, 'A', 5.0, 4.0), fl(0.7, 5.0, 15.0), fl(1.4, 5.0, 17.0)]
    q = dict(followed_for=2.0, played_on=False)
    check(ev(mk_point(good(), **q))['sure'], 'the list by itself is sure')
    nan, inf = float('nan'), float('inf')
    for i in range(3):
        for key, values in (('kind', (None, 7)), ('conf', (None, 'x', nan, inf)), ('vz_out', (nan, inf, -inf, 'x'))):
            for v in values:
                cs = good()
                cs[i][key] = v
                r = ev(mk_point(cs, **q))
                check(not r['sure'] and any(key in m for m in r['missing']), f'contact {i}, {key}={v!r}: {r["missing"]}')
        cs = good()
        del cs[i]['kind']
        r = ev(mk_point(cs, **q))
        check(not r['sure'] and any('no kind' in m for m in r['missing']), f'contact {i} has no kind: {r["missing"]}')
    r = ev(mk_point([h(0.0, 'A', 5.0, 4.0)] + [fl(0.7, 5.0, y) for y in (15.0, 16.0, 17.0)], **q))
    check(not r['sure'] and any('at the same time' in m for m in r['missing']), f'three bounces at one time: {r["missing"]}')
    for bad in (nan, inf, 'x'):
        for kw in (dict(t_stop=bad, t_stop_s=0.05), dict(t_stop=3.0, t_stop_s=bad), dict(eps1=bad)):
            r = ev(mk_point(good(), **q, **kw))
            check(not r['sure'] and any('invalid' in m for m in r['missing']), f'{kw}: {r["missing"]}')
    for bad in (-0.1, 1.1):
        r = ev(mk_point(good(), **q), eps1=bad)
        check(not r['sure'] and any('invalid eps1' in m for m in r['missing']), f'eps1 {bad}: {r["missing"]}')
    for bad in (nan, inf, 'x', -0.1, 1.1):
        for r in (ev(mk_point(good(), **q), eps=bad), ev(mk_point(good(), eps=bad, **q))):
            check(not r['sure'] and any('invalid eps ' in m for m in r['missing']), f'eps {bad}: {r["missing"]}')
    for i, kind in enumerate(('racket', 'floor', 'floor')):
        for bad in (-0.5, 1.5):
            cs = good()
            cs[i]['conf'] = bad
            r = ev(mk_point(cs, **q))
            check(not r['sure'] and any('invalid conf' in m for m in r['missing']), f'contact {i}, conf {bad}: {r["missing"]}')
        for bad in ({kind: nan}, {kind: inf}, {kind: 'x'}, {kind: -1.0}, {kind: None}, {kind: 1.0, 'glass': nan}, {kind: 1.0, 'glass': -0.2}, {kind: 1.0, 'net': 'x'}, 'x', [1.0], 0.5):
            cs = good()
            cs[i]['kind_probs'] = bad
            r = ev(mk_point(cs, **q))
            check(not r['sure'] and any('invalid kind_probs' in m for m in r['missing']), f'contact {i}, kind_probs {bad}: {r["missing"]}')


# ================================================================ 6. The 19 hand-typed owner cases
def test_19_owner_points():
    path = os.path.join(HERE, 'owner_verdict_cases.json')
    data = json.load(open(path))
    check(data.get('measured_contacts') is False, 'must mark lists as hand-typed, not measured contacts')
    players = data['players']
    cases = data['cases']
    check(len(cases) == 19, f'expected 19 cases, got {len(cases)}')

    print('\n--- 19 owner cases (typed by hand from the owner\'s words; do not test the film) ---')
    print(f'  {"pt":>3s} | {"owner":>5s} | {"got":>3s} | {"p_win":>6s} | {"sure":>5s} | {"reason":<28s} | note')
    sure_right = 0
    for c in cases:
        pt = dict(c['point'], players=players)
        res = PR.evaluate_point(pt, miss_rate=0.0)
        n = c['n']
        ow = c['owner_winner']
        osure = c['owner_sure']
        allow_ns = bool(c.get('allow_not_sure', False))
        pw = res['p_win'][res['winner']] if res['winner'] else 0.5
        note = '' if res['sure'] else (res['missing'][0] if res['missing'] else '')
        print(f'  {n:3d} | {ow + ("*" if not osure else " "):>5s} | {str(res["winner"]):>3s} | {pw:6.3f} | {str(res["sure"]):>5s} | {res["reason"]:<28s} | {note}')

        if not osure:
            check(not res['sure'], f'point {n}: owner not sure, module must not be sure: {res}')
            check(bool(res['missing']), f'point {n}: must explain missing')
        elif allow_ns:
            # Point 43: real 0.48 s unseen gap from sample.json -> accept not sure
            check(res['winner'] == ow and (not res['sure']) and bool(res['missing']), f'point {n}: expected not sure leaning {ow}, got {res}')
        else:
            check(res['ended'] and res['winner'] == ow and res['sure'], f'point {n}: expected sure {ow}, got {res}')
            sure_right += 1
        if n in (78, 118):
            check(res['reason'] == 'own_floor', f'point {n}: expected own_floor, got {res["reason"]}')
    check(sure_right == 16, f'expected 16 sure owner cases (points 3, 43, 103 not sure), got {sure_right}')


if __name__ == '__main__':
    test_rules_and_reasons()
    test_review_round2()
    test_line_uncertainty_grid()
    test_gaps()
    test_forgetting()
    test_forget_weight()
    test_t_stop()
    test_net_side_and_long_flight()
    test_read_to_the_end()
    test_eps1()
    test_bounce_train()
    test_knocks_after_the_stop()
    test_near_the_net()
    test_long_time_between_bounces()
    test_ball_too_fast_after_the_wall()
    test_stop_in_an_unseen_stretch()
    test_review_blockers()
    test_second_review()
    test_broken_input()
    test_property_random_rallies()
    test_19_owner_points()
    print(f'\nok {CHECKS} checks')
