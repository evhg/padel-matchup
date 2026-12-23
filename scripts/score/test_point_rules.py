"""Tests for point_rules.py: every rule and reason, Gaussian line uncertainty, unseen gaps,
property test under noise and dropped contacts, decode.py integration, and the 19 real point ends.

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


def mk_point(contacts, ends=None, **kw):
    p = {'ends': ends or {'near': 'A', 'far': 'B'}, 'contacts': contacts}
    p.update(kw)
    return p


# ================================================================ 1. One test per rule and reason
def test_rules_and_reasons():
    # 1.1 Serve: clean ace (two bounces in diagonal box)
    # Near A serving from right ('R') -> far-left box x in [0, 5], y in [10, 16.95]
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 2.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.2, 'kind': 'floor', 'x': 2.5, 'y': 18.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'serve ace: {r}')

    # 1.2 Serve: 1st serve fault (long past 16.95 m) -> does NOT end point
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.7, 'kind': 'floor', 'x': 2.5, 'y': 17.8, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'serve_fault' and r['sure'], f'1st fault: {r}')
    check(r['decode_obs']['real'] < 0.01 and approx(r['decode_obs']['win'], 0.5), f'1st fault decode_obs: {r["decode_obs"]}')

    # 1.3 Serve: 2nd serve fault (double fault, wrong box x=7.5 instead of [0, 5]) -> receiver wins
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.7, 'kind': 'floor', 'x': 7.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'2nd fault wrong box: {r}')

    # 1.4 Serve: fault with unknown serve_number -> NOT sure (could be 1st or 2nd serve)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.7, 'kind': 'floor', 'x': 2.5, 'y': 18.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R'))
    check((not r['sure']) and r['reason'] == 'serve_fault' and r['missing'], f'unknown serve_number fault: {r}')

    # 1.5 Serve: net then in box (no wire fence) -> let
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.4, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.88, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03},
        {'t': 0.7, 'kind': 'floor', 'x': 2.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.0, 'kind': 'glass', 'x': 0.0, 'y': 18.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.4, 'kind': 'floor', 'x': 1.5, 'y': 18.5, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=1))
    check((not r['ended']) and r['winner'] is None and r['reason'] == 'let' and r['sure'], f'serve let: {r}')

    # 1.6 Serve: net then out of box -> serve fault (not let)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.4, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.88, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03},
        {'t': 0.8, 'kind': 'floor', 'x': 2.5, 'y': 18.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve net then out: {r}')

    # 1.7 Serve: in box then wire fence before 2nd bounce -> serve fault
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 1.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.85, 'kind': 'fence', 'x': 0.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve wire fence fault: {r}')

    # 1.8 Serve: net then in box then wire fence -> serve fault (NOT let!)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.4, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.88, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03},
        {'t': 0.7, 'kind': 'floor', 'x': 1.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.95, 'kind': 'fence', 'x': 0.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=2))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'serve_fault' and r['sure'], f'serve net+in+fence fault: {r}')

    # 1.9 Serve: in box then glass (legal!) then receiver returns -> rally plays on
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 1.5, 'y': 15.5, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.8, 'kind': 'glass', 'x': 0.0, 'y': 17.5, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.1, 'kind': 'racket', 'who': 'B', 'x': 1.2, 'y': 18.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.8, 'kind': 'floor', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 2.5, 'kind': 'floor', 'x': 5.0, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'two_bounces' and r['sure'], f'serve glass legal: {r}')

    # 1.10 Serve: receiver volleys serve before bounce -> server wins
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.5, 'kind': 'racket', 'who': 'B', 'x': 2.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
    ], serve_side='R', serve_number=1))
    check(r['ended'] and r['winner'] == 'A' and r['sure'], f'serve volley fault: {r}')

    # 1.11 Rally reason: net (hits mesh low and drops on hitter's floor)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 6.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.3, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.45, 'sx': 0.05, 'sy': 0.05, 'sz': 0.05},
        {'t': 0.5, 'kind': 'floor', 'x': 5.0, 'y': 9.4, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'net' and r['sure'], f'rally net: {r}')

    # 1.12 Rally: net cord that crosses into opponent's half stays in play
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 6.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.3, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.88, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03},
        {'t': 0.6, 'kind': 'floor', 'x': 5.0, 'y': 11.2, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.1, 'kind': 'floor', 'x': 5.0, 'y': 12.0, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'rally net cord over: {r}')

    # 1.13 Rally reason: out (hits hitter's own floor)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'B', 'x': 5.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.25, 'kind': 'floor', 'x': 5.0, 'y': 14.2, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'out' and r['sure'], f'rally own floor: {r}')

    # 1.14 Rally reason: out (lands directly outside court without bouncing in)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.4, 'kind': 'floor', 'x': 11.5, 'y': 15.0, 'sx': 0.08, 'sy': 0.10},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'out' and r['sure'], f'rally direct out: {r}')

    # 1.15 Rally reason: glass_or_fence_before_floor (opponents' glass before floor)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.9, 'kind': 'glass', 'x': 5.0, 'y': 20.0, 'sx': 0.05, 'sy': 0.08},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'glass_or_fence_before_floor' and r['sure'], f'opp glass direct: {r}')

    # 1.16 Rally: own glass is LEGAL (contrapared / boast)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 1.2, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.15, 'kind': 'glass', 'x': 5.0, 'y': 0.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.2, 'kind': 'floor', 'x': 5.0, 'y': 16.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 1.9, 'kind': 'floor', 'x': 5.0, 'y': 18.0, 'sx': 0.05, 'sy': 0.08},
    ]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'own glass legal: {r}')

    # 1.17 Rally: own wire fence before crossing net is FAULT
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 9.2, 'y': 6.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.15, 'kind': 'fence', 'x': 10.0, 'y': 6.5, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'glass_or_fence_before_floor' and r['sure'], f'own fence fault: {r}')

    # 1.18 Rally reason: two_bounces (after legal bounce and opponent glass)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 4.0, 'y': 7.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 4.0, 'y': 16.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 0.9, 'kind': 'glass', 'x': 4.0, 'y': 20.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 1.4, 'kind': 'floor', 'x': 4.0, 'y': 17.5, 'sx': 0.05, 'sy': 0.08},
    ]))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'two_bounces' and r['sure'], f'two bounces: {r}')

    # 1.19 Rally: comeback smash off opponent's glass back over net
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'B', 'x': 6.0, 'y': 13.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.35, 'kind': 'floor', 'x': 6.0, 'y': 3.5, 'sx': 0.05, 'sy': 0.08},
        {'t': 0.70, 'kind': 'glass', 'x': 6.0, 'y': 0.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 2.1, 'kind': 'floor', 'x': 6.0, 'y': 12.5, 'sx': 0.05, 'sy': 0.08},
    ], followed_for=1.5, played_on=False))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'two_bounces' and r['sure'], f'comeback smash: {r}')

    # 1.20 Rally reason: not_returned (single clear bounce in view, followed, play stopped)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'B', 'x': 4.0, 'y': 13.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.08},
    ], followed_for=2.0, played_on=False))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'not_returned' and r['sure'], f'not_returned: {r}')

    # 1.21 Rally: ball leaves court after legal bounce (out-of-court play NOT allowed -> immediate win)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 6.0, 'y': 7.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.45, 'kind': 'floor', 'x': 7.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08, 'exited_court': True},
    ], allow_out_of_court=False))
    check(r['ended'] and r['winner'] == 'A' and r['reason'] == 'not_returned' and r['sure'], f'out of court disallowed: {r}')

    # 1.22 Rally: ball leaves court after legal bounce (out-of-court play ALLOWED -> played back -> B wins!)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 6.0, 'y': 7.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.45, 'kind': 'floor', 'x': 7.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08, 'exited_court': True},
        {'t': 1.2, 'kind': 'racket', 'who': 'B', 'x': 12.0, 'y': 14.0, 'sx': 0.1, 'sy': 0.1},
        {'t': 1.8, 'kind': 'floor', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 2.5, 'kind': 'floor', 'x': 5.0, 'y': 2.0, 'sx': 0.05, 'sy': 0.08},
    ], allow_out_of_court=True))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'two_bounces' and r['sure'], f'out of court returned: {r}')

    # 1.23 Rally reason: body (on the fly, and after 1 bounce)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'B', 'x': 7.0, 'y': 13.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.5, 'kind': 'body', 'who': 'A', 'x': 7.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'body' and r['sure'], f'body fly: {r}')
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'B', 'x': 7.0, 'y': 13.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.5, 'kind': 'floor', 'x': 7.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.8, 'kind': 'body', 'who': 'A', 'x': 7.0, 'y': 3.0, 'sx': 0.05, 'sy': 0.05},
    ]))
    check(r['ended'] and r['winner'] == 'B' and r['reason'] == 'body' and r['sure'], f'body after bounce: {r}')

    # 1.24 Rally reason: unknown (last seen event is a racket hit, ball lost)
    r = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
    ], followed_for=2.0, played_on=False))
    check((not r['sure']) and r['reason'] == 'unknown' and approx(r['p_win']['A'], 0.5), f'lost after hit: {r}')

    # 1.25 Weak evidence rules:
    # (a) Racket tap moves NOTHING on an open point
    r_open = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
    ], weak={'behaviour': {'winner': 'A', 'p': 0.75, 'kind': 'racket_tap'}}))
    check(approx(r_open['p_win']['A'], 0.5) and (not r_open['sure']), f'racket tap must move nothing: {r_open}')

    # (b) Non-tap behaviour nudges an open point, NEVER reaches sure
    r_beh = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
    ], weak={'behaviour': {'winner': 'A', 'p': 0.95, 'kind': 'celebration'}}))
    check(0.5 < r_beh['p_win']['A'] <= PR.WEAK_MAX_STRENGTH and (not r_beh['sure']), f'weak beh open: {r_beh}')

    # (c) Non-tap behaviour NEVER overturns a ball call
    r_no_overturn = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 6.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.3, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.45, 'sx': 0.05, 'sy': 0.05, 'sz': 0.05},
        {'t': 0.5, 'kind': 'floor', 'x': 5.0, 'y': 9.4, 'sx': 0.05, 'sy': 0.05},
    ], weak={'behaviour': {'winner': 'A', 'p': 0.90, 'kind': 'celebration'}}))
    check(r_no_overturn['winner'] == 'B' and r_no_overturn['sure'] and approx(r_no_overturn['p_win']['B'], 1.0),
          f'weak beh must not overturn ball call: {r_no_overturn}')

    # (d) Change of ends and new server confirm game ended, NOT who won
    for wk_key in ('change_of_ends', 'new_server'):
        r_gm = PR.evaluate_point(mk_point([
            {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
        ], weak={wk_key: True}))
        check(r_gm['ended'] and approx(r_gm['p_win']['A'], 0.5) and approx(r_gm['p_win']['B'], 0.5) and (not r_gm['sure']),
              f'{wk_key} must confirm ended only, not winner: {r_gm}')

    # 1.26 Direct integration with decode.decode(): a 1-game sequence with a let in the middle
    t_now = 10.0
    decode_points = []
    # 4 clean wins by A + 1 let before the 3rd point
    plan = [('A', 'R', False), ('A', 'L', False), ('let', 'R', True), ('A', 'R', False), ('A', 'L', False)]
    for w, sd, is_let in plan:
        if is_let:
            pt = mk_point([
                {'t': t_now, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
                {'t': t_now + 0.4, 'kind': 'net', 'x': 5.0, 'y': 10.0, 'z': 0.88, 'sx': 0.05, 'sy': 0.05, 'sz': 0.03},
                {'t': t_now + 0.7, 'kind': 'floor', 'x': 2.5, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
                {'t': t_now + 1.3, 'kind': 'floor', 'x': 2.5, 'y': 17.5, 'sx': 0.05, 'sy': 0.05},
            ], server='A1', serve_side=sd, serve_number=1)
        else:
            bx = 2.5 if sd == 'R' else 7.5
            pt = mk_point([
                {'t': t_now, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5 if sd == 'R' else 2.5, 'y': 2.0, 'sx': 0.05, 'sy': 0.05},
                {'t': t_now + 0.6, 'kind': 'floor', 'x': bx, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
                {'t': t_now + 1.2, 'kind': 'floor', 'x': bx, 'y': 17.5, 'sx': 0.05, 'sy': 0.05},
            ], server='A1', serve_side=sd, serve_number=1)
        res = PR.evaluate_point(pt)
        decode_points.append(res['decode_obs'])
        t_now += 8.0 if is_let else 25.0
    dec = D.decode(decode_points, None, 'golden')
    check(dec['points'][2]['false'] is True, f'decode should mark let as false point: {dec["points"][2]}')
    real_wins = [p['winner'] for p in dec['points'] if not p['false']]
    check(real_wins == ['A', 'A', 'A', 'A'], f'decode winners mismatch: {real_wins}')
    check(dec['end_state'] == (0, 1, 0, 'g', 0, 0), f'decode end_state mismatch: {dec["end_state"]}')


# ================================================================ 2. Uncertainty tests (4 x 3 grid)
def test_line_uncertainty_grid():
    """Bounces at d in {1, 5, 20, 50} cm from the service line with depth errors sy in {2, 10, 40} cm.
    Formula: P(correct side) = Phi(d / sy) = 0.5 * (1 + erf(d / (sy * sqrt(2)))).
    `sure` must be True iff Phi(d / sy) >= 0.99.
    """
    dists = [0.01, 0.05, 0.20, 0.50]
    sigmas = [0.02, 0.10, 0.40]
    print('\n--- Uncertainty grid: Phi(d / sigma_y) on far service line (y = 16.95 m) ---')
    for d in dists:
        row = []
        for sy in sigmas:
            expected_p = PR.norm_cdf(d / sy)
            expected_sure = expected_p >= PR.SURE_THRESHOLD

            # (a) Bounce IN by d (y = 16.95 - d), 2nd serve ace (two bounces) -> A wins with prob Phi(d/sy)
            r_in = PR.evaluate_point(mk_point([
                {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.02, 'sy': 0.02},
                {'t': 0.6, 'kind': 'floor', 'x': 2.5, 'y': PR.FAR_SERVICE_Y - d, 'sx': 0.02, 'sy': sy},
                {'t': 1.2, 'kind': 'floor', 'x': 2.5, 'y': 18.5, 'sx': 0.02, 'sy': 0.02},
            ], serve_side='R', serve_number=2))
            check(approx(r_in['p_win']['A'], expected_p, 1e-6),
                  f'IN d={d} sy={sy}: got {r_in["p_win"]["A"]:.6f}, want {expected_p:.6f}')
            check(r_in['sure'] == expected_sure,
                  f'IN sure d={d} sy={sy}: got {r_in["sure"]}, want {expected_sure} (p={expected_p:.5f})')
            if not expected_sure:
                check(any('depth std' in m for m in r_in['missing']),
                      f'expected missing depth explanation for d={d}, sy={sy}: {r_in["missing"]}')

            # (b) Bounce OUT by d (y = 16.95 + d), 2nd serve (if in, not returned) -> B wins with prob Phi(d/sy)
            r_out = PR.evaluate_point(mk_point([
                {'t': 0.0, 'kind': 'racket', 'who': 'A', 'is_serve': True, 'x': 7.5, 'y': 2.0, 'sx': 0.02, 'sy': 0.02},
                {'t': 0.6, 'kind': 'floor', 'x': 2.5, 'y': PR.FAR_SERVICE_Y + d, 'sx': 0.02, 'sy': sy},
                {'t': 1.2, 'kind': 'floor', 'x': 2.5, 'y': 19.0, 'sx': 0.02, 'sy': 0.02},
            ], serve_side='R', serve_number=2))
            check(approx(r_out['p_win']['B'], expected_p, 1e-6),
                  f'OUT d={d} sy={sy}: got {r_out["p_win"]["B"]:.6f}, want {expected_p:.6f}')
            check(r_out['sure'] == expected_sure,
                  f'OUT sure d={d} sy={sy}: got {r_out["sure"]}, want {expected_sure}')

            # (c) Rally bounce across the net line (y = 10.0 + d) -> hitter A wins with prob Phi(d/sy)
            r_net = PR.evaluate_point(mk_point([
                {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 6.0, 'sx': 0.02, 'sy': 0.02},
                {'t': 0.5, 'kind': 'floor', 'x': 5.0, 'y': PR.NET_Y + d, 'sx': 0.02, 'sy': sy},
                {'t': 1.0, 'kind': 'floor', 'x': 5.0, 'y': 12.0, 'sx': 0.02, 'sy': 0.02},
            ]))
            check(approx(r_net['p_win']['A'], expected_p, 1e-6),
                  f'NET d={d} sy={sy}: got {r_net["p_win"]["A"]:.6f}, want {expected_p:.6f}')
            check(r_net['sure'] == expected_sure,
                  f'NET sure d={d} sy={sy}: got {r_net["sure"]}, want {expected_sure}')

            row.append(f'sy={int(sy*100):2d}cm: p={expected_p:.4f} ({"SURE" if expected_sure else "open"})')
        print(f'  d={int(d*100):2d} cm | ' + ' | '.join(row))


# ================================================================ 3. Gap tests
def test_gaps():
    # 3.1 Hidden span before the end
    r1 = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.5, 'kind': 'unseen', 'duration': 0.60},
        {'t': 1.2, 'kind': 'glass', 'x': 5.0, 'y': 20.0, 'sx': 0.05, 'sy': 0.05},
    ]))
    check((not r1['sure']) and r1['missing'], f'hidden span before end must not be sure: {r1}')

    # 3.2 Last hit not seen (rally ends after 1 bounce with players playing on / unknown follow)
    r2a = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 5.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08},
    ], played_on=True))
    check((not r2a['sure']) and (not r2a['ended']) and r2a['missing'], f'last hit not seen (played_on): {r2a}')

    r2b = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 5.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 1.7, 'kind': 'floor', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 2.4, 'kind': 'floor', 'x': 5.0, 'y': 3.0, 'sx': 0.05, 'sy': 0.08},
    ]))
    check((not r2b['sure']) and r2b['missing'], f'last hit dropped mid-rally must not be sure: {r2b}')

    # 3.3 Bounce hidden behind the net band (short unseen span right before glass/bounce)
    r3 = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 6.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.45, 'kind': 'unseen', 'duration': 0.08},
        {'t': 0.85, 'kind': 'floor', 'x': 5.0, 'y': 14.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 1.4, 'kind': 'floor', 'x': 5.0, 'y': 16.5, 'sx': 0.05, 'sy': 0.05},
    ]))
    check((not r3['sure']) and r3['missing'], f'bounce hidden behind net band must not be sure: {r3}')

    # 3.4 Ball out of the picture at the end (via ball_left_picture=True AND via trailing unseen)
    r4a = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 2.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08},
    ], followed_for=2.0, played_on=False, ball_left_picture=True))
    check((not r4a['sure']) and r4a['missing'], f'ball_left_picture must not be sure: {r4a}')

    r4b = PR.evaluate_point(mk_point([
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 4.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 2.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.08},
        {'t': 0.8, 'kind': 'unseen', 'duration': 1.2},
    ], followed_for=2.0, played_on=False))
    check((not r4b['sure']) and r4b['missing'], f'trailing unseen must not be sure: {r4b}')

    # 3.5 Strict monotonicity: inserting an unseen gap while live can NEVER raise max(p_win)
    base_contacts = [
        {'t': 0.0, 'kind': 'racket', 'who': 'A', 'x': 5.0, 'y': 5.0, 'sx': 0.05, 'sy': 0.05},
        {'t': 0.6, 'kind': 'floor', 'x': 5.0, 'y': 15.0, 'sx': 0.05, 'sy': 0.20},
        {'t': 1.2, 'kind': 'floor', 'x': 5.0, 'y': 17.5, 'sx': 0.05, 'sy': 0.05},
    ]
    p_prev = max(PR.evaluate_point(mk_point(base_contacts))['p_win'].values())
    for dur in (0.02, 0.05, 0.15, 0.40, 1.0, 2.0):
        with_gap = [base_contacts[0], {'t': 0.3, 'kind': 'unseen', 'duration': dur}] + base_contacts[1:]
        p_cur = max(PR.evaluate_point(mk_point(with_gap))['p_win'].values())
        check(p_cur <= p_prev + 1e-12, f'unseen gap raised probability: {p_cur} > {p_prev} at dur={dur}')
        p_prev = p_cur


# ================================================================ 4. Independent property test
def generate_random_point(rng):
    """Independent synthetic padel point generator (separate from point_rules.py).

    Returns (point_dict, truth_dict) where truth_dict has ('ended', 'winner', 'reason').
    """
    near_team = rng.choice(['A', 'B'])
    far_team = 'B' if near_team == 'A' else 'A'
    ends = {'near': near_team, 'far': far_team}
    end_of = {near_team: 'near', far_team: 'far'}

    def rand_in_half(end, margin=0.8):
        x = rng.uniform(margin, 10.0 - margin)
        y = rng.uniform(margin, 10.0 - margin) if end == 'near' else rng.uniform(10.0 + margin, 20.0 - margin)
        return x, y

    def service_box(s_end, side):
        if s_end == 'near':
            return ((0.0, 5.0) if side == 'R' else (5.0, 10.0)), (10.0, 16.95)
        return ((5.0, 10.0) if side == 'R' else (0.0, 5.0)), (3.05, 10.0)

    server = rng.choice(['A', 'B'])
    receiver = 'B' if server == 'A' else 'A'
    serve_side = rng.choice(['R', 'L'])
    serve_number = rng.choice([1, 2])
    allow_out = rng.choice([False, True])

    s_end = end_of[server]
    r_end = end_of[receiver]
    sx0 = rng.uniform(5.8, 9.0) if ((s_end == 'near') == (serve_side == 'R')) else rng.uniform(1.0, 4.2)
    sy0 = rng.uniform(0.8, 2.6) if s_end == 'near' else rng.uniform(17.4, 19.2)

    t = 0.0
    contacts = [{'t': t, 'kind': 'racket', 'who': server, 'is_serve': True, 'x': sx0, 'y': sy0, 'sx': 0.02, 'sy': 0.02}]
    bx, by = service_box(s_end, serve_side)

    serve_outcome = rng.choices(
        ['rally', 'ace_2b', 'ace_nr', 'fault_box', 'fault_net', 'fault_fence', 'let'],
        weights=[0.60, 0.06, 0.06, 0.11, 0.07, 0.06, 0.04],
    )[0]

    if serve_outcome == 'fault_net':
        t += rng.uniform(0.3, 0.6)
        contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': rng.uniform(0.3, 0.65), 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
        t += rng.uniform(0.15, 0.3)
        contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(1.5, 8.5), 'y': 9.3 if s_end == 'near' else 10.7, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=1.5, played_on=False)
        truth = {'ended': serve_number == 2, 'winner': receiver if serve_number == 2 else None, 'reason': 'serve_fault'}
        return pt, truth

    if serve_outcome == 'fault_box':
        t += rng.uniform(0.5, 0.8)
        # Either long past service line or wrong x half
        if rng.random() < 0.6:
            fx = rng.uniform(bx[0] + 0.5, bx[1] - 0.5)
            fy = rng.uniform(17.4, 19.2) if r_end == 'far' else rng.uniform(0.8, 2.6)
        else:
            other_bx = (5.0, 10.0) if bx == (0.0, 5.0) else (0.0, 5.0)
            fx = rng.uniform(other_bx[0] + 0.6, other_bx[1] - 0.6)
            fy = rng.uniform(by[0] + 0.6, by[1] - 0.6)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=1.5, played_on=False)
        truth = {'ended': serve_number == 2, 'winner': receiver if serve_number == 2 else None, 'reason': 'serve_fault'}
        return pt, truth

    if serve_outcome == 'let':
        t += rng.uniform(0.3, 0.5)
        contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(2.0, 8.0), 'y': 10.0, 'z': 0.88, 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
        t += rng.uniform(0.25, 0.45)
        fx = rng.uniform(bx[0] + 0.6, bx[1] - 0.6)
        fy = rng.uniform(by[0] + 0.6, by[1] - 0.6)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})
        if rng.random() < 0.4:
            t += rng.uniform(0.2, 0.4)
            contacts.append({'t': t, 'kind': 'glass', 'x': 0.0 if bx[0] == 0.0 else 10.0, 'y': 18.0 if r_end == 'far' else 2.0, 'sx': 0.02, 'sy': 0.02})
        t += rng.uniform(0.4, 0.7)
        fx2, fy2 = rand_in_half(r_end)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx2, 'y': fy2, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=1.6, played_on=False)
        return pt, {'ended': False, 'winner': None, 'reason': 'let'}

    # Serve bounces in diagonal box
    t += rng.uniform(0.5, 0.75)
    fx = rng.uniform(bx[0] + 0.6, bx[1] - 0.6)
    fy = rng.uniform(by[0] + 0.6, by[1] - 0.6)
    contacts.append({'t': t, 'kind': 'floor', 'x': fx, 'y': fy, 'sx': 0.02, 'sy': 0.02})

    if serve_outcome == 'fault_fence':
        t += rng.uniform(0.2, 0.4)
        contacts.append({'t': t, 'kind': 'fence', 'x': 0.0 if bx[0] == 0.0 else 10.0,
                         'y': rng.uniform(11.0, 15.5) if r_end == 'far' else rng.uniform(4.5, 9.0), 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=1.5, played_on=False)
        truth = {'ended': serve_number == 2, 'winner': receiver if serve_number == 2 else None, 'reason': 'serve_fault'}
        return pt, truth

    if rng.random() < 0.35:
        t += rng.uniform(0.2, 0.4)
        contacts.append({'t': t, 'kind': 'glass', 'x': 0.0 if bx[0] == 0.0 else 10.0,
                         'y': 18.5 if r_end == 'far' else 1.5, 'sx': 0.02, 'sy': 0.02})

    if serve_outcome == 'ace_2b':
        t += rng.uniform(0.4, 0.7)
        fx2, fy2 = rand_in_half(r_end)
        contacts.append({'t': t, 'kind': 'floor', 'x': fx2, 'y': fy2, 'sx': 0.02, 'sy': 0.02})
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=1.8, played_on=False)
        return pt, {'ended': True, 'winner': server, 'reason': 'two_bounces'}

    if serve_outcome == 'ace_nr':
        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=2.0, played_on=False)
        return pt, {'ended': True, 'winner': server, 'reason': 'not_returned'}

    # Rally begins with receiver returning the serve
    hitter = receiver
    n_shots = rng.randint(1, 8)
    for shot_i in range(n_shots):
        opp = 'B' if hitter == 'A' else 'A'
        h_end = end_of[hitter]
        o_end = end_of[opp]
        t += rng.uniform(0.35, 0.75)
        hx, hy = rand_in_half(h_end)
        contacts.append({'t': t, 'kind': 'racket', 'who': hitter, 'x': hx, 'y': hy, 'sx': 0.02, 'sy': 0.02})

        is_last = (shot_i == n_shots - 1)
        if not is_last:
            # Optional own glass boast
            if rng.random() < 0.08:
                t += rng.uniform(0.12, 0.30)
                contacts.append({'t': t, 'kind': 'glass', 'x': rng.uniform(1.0, 9.0),
                                 'y': 0.0 if h_end == 'near' else 20.0, 'sx': 0.02, 'sy': 0.02})
            # Optional net cord that crosses
            if rng.random() < 0.05:
                t += rng.uniform(0.3, 0.5)
                contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': 0.89,
                                 'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            # Volley vs groundstroke
            if rng.random() < 0.30:
                hitter = opp
                continue
            t += rng.uniform(0.4, 0.8)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            if rng.random() < 0.35:
                t += rng.uniform(0.2, 0.45)
                wall_k = 'glass' if rng.random() < 0.8 else 'fence'
                wy = rng.uniform(17.5, 20.0) if o_end == 'far' else rng.uniform(0.0, 2.5)
                if wall_k == 'fence':
                    wy = rng.uniform(11.0, 15.5) if o_end == 'far' else rng.uniform(4.5, 9.0)
                contacts.append({'t': t, 'kind': wall_k, 'x': rng.choice([0.0, 10.0]) if wall_k == 'fence' else rng.uniform(1.0, 9.0),
                                 'y': wy, 'sx': 0.02, 'sy': 0.02})
            hitter = opp
            continue

        # Final deciding shot
        ending = rng.choices(
            ['net', 'out_own', 'out_ext', 'wall_direct', 'two_bounces', 'not_returned', 'body', 'comeback'],
            weights=[0.18, 0.08, 0.10, 0.18, 0.20, 0.14, 0.08, 0.04],
        )[0]

        if ending == 'net':
            t += rng.uniform(0.25, 0.5)
            contacts.append({'t': t, 'kind': 'net', 'x': rng.uniform(1.5, 8.5), 'y': 10.0, 'z': rng.uniform(0.3, 0.65),
                             'sx': 0.02, 'sy': 0.02, 'sz': 0.02})
            t += rng.uniform(0.15, 0.3)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.uniform(1.5, 8.5),
                             'y': 9.2 if h_end == 'near' else 10.8, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'net'}
        elif ending == 'out_own':
            t += rng.uniform(0.15, 0.45)
            ox, oy = rand_in_half(h_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': ox, 'y': oy, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'out'}
        elif ending == 'out_ext':
            t += rng.uniform(0.8, 1.4)
            contacts.append({'t': t, 'kind': 'floor', 'x': rng.choice([-1.2, 11.2]),
                             'y': rng.uniform(11.0, 19.0) if o_end == 'far' else rng.uniform(1.0, 9.0), 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'out'}
        elif ending == 'wall_direct':
            t += rng.uniform(0.5, 1.0)
            wk = rng.choice(['glass', 'fence'])
            if wk == 'glass':
                wx, wy = rng.uniform(1.0, 9.0), (20.0 if o_end == 'far' else 0.0)
            else:
                wx, wy = rng.choice([0.0, 10.0]), (rng.uniform(11.5, 15.5) if o_end == 'far' else rng.uniform(4.5, 8.5))
            contacts.append({'t': t, 'kind': wk, 'x': wx, 'y': wy, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': opp, 'reason': 'glass_or_fence_before_floor'}
        elif ending == 'body':
            if rng.random() < 0.35:
                t += rng.uniform(0.4, 0.7)
                bx2, by2 = rand_in_half(o_end)
                contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.25, 0.5)
            hit_team = opp if rng.random() < 0.85 else hitter
            px, py = rand_in_half(end_of[hit_team])
            contacts.append({'t': t, 'kind': 'body', 'who': hit_team, 'x': px, 'y': py, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': ('B' if hit_team == 'A' else 'A'), 'reason': 'body'}
        elif ending == 'comeback':
            t += rng.uniform(0.3, 0.5)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.25, 0.4)
            contacts.append({'t': t, 'kind': 'glass', 'x': bx2, 'y': 20.0 if o_end == 'far' else 0.0, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.8, 1.3)
            cx, cy = rand_in_half(h_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': cx, 'y': cy, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'two_bounces'}
        elif ending == 'two_bounces':
            t += rng.uniform(0.4, 0.75)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            if rng.random() < 0.35:
                t += rng.uniform(0.2, 0.4)
                contacts.append({'t': t, 'kind': 'glass', 'x': bx2, 'y': 20.0 if o_end == 'far' else 0.0, 'sx': 0.02, 'sy': 0.02})
            t += rng.uniform(0.35, 0.7)
            bx3, by3 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx3, 'y': by3, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'two_bounces'}
        else:  # not_returned
            t += rng.uniform(0.4, 0.75)
            bx2, by2 = rand_in_half(o_end)
            contacts.append({'t': t, 'kind': 'floor', 'x': bx2, 'y': by2, 'sx': 0.02, 'sy': 0.02})
            truth = {'ended': True, 'winner': hitter, 'reason': 'not_returned'}

        # Optional post-end dead-ball casual tap (only 1 tap, no continuing rally)
        if rng.random() < 0.15 and ending in ('two_bounces', 'wall_direct', 'net'):
            t += rng.uniform(0.3, 0.8)
            contacts.append({'t': t, 'kind': 'racket', 'who': opp, 'x': 5.0,
                             'y': 15.0 if o_end == 'far' else 5.0, 'sx': 0.02, 'sy': 0.02})

        pt = mk_point(contacts, ends=ends, serve_side=serve_side, serve_number=serve_number,
                      allow_out_of_court=allow_out, followed_for=2.0, played_on=False)
        return pt, truth


def corrupt_point(rng, point, sx, sy, who_err, drop_p, gap_p, silent_drop=False):
    """Apply calibrated Gaussian position noise, occasional who swaps, unseen gaps, and contact drops."""
    p = dict(point)
    new_contacts = []
    dropped_any = False
    orig = point['contacts']
    for i, c in enumerate(orig):
        # Randomly drop a contact
        if rng.random() < drop_p:
            dropped_any = True
            if not silent_drop:
                new_contacts.append({'t': c['t'], 'kind': 'unseen', 'duration': rng.uniform(0.10, 0.50)})
            continue
        # Randomly insert an unseen gap before a contact
        if i > 0 and rng.random() < gap_p:
            new_contacts.append({'t': c['t'] - 0.1, 'kind': 'unseen', 'duration': rng.uniform(0.06, 0.60)})
        nc = dict(c)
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

    p['contacts'] = new_contacts
    # If the last contact(s) were dropped, we did NOT observe the ball cleanly stopping after the end
    if dropped_any and (not new_contacts or new_contacts[-1].get('t', -1) < orig[-1].get('t', 0)):
        p['played_on'] = None
        p['followed_for'] = rng.uniform(0.1, 0.6)
    return p


def is_call_right(res, truth):
    if res['ended'] != truth['ended']:
        return False
    if truth['ended']:
        return res['winner'] == truth['winner']
    return res['winner'] is None and res['reason'] == truth['reason']


def test_property_random_rallies():
    rng = random.Random(20261223)
    N = 1000

    # (a) Clean: no noise, nothing dropped -> ALWAYS right
    clean_wrong = 0
    clean_sure = 0
    for _ in range(N):
        pt, truth = generate_random_point(rng)
        res = PR.evaluate_point(pt)
        if res['sure']:
            clean_sure += 1
        if not is_call_right(res, truth) or res['reason'] != truth['reason'] or not res['sure']:
            clean_wrong += 1
    print(f'\n--- Property test ({N} random points per regime) ---')
    print(f'  clean               : sure={clean_sure:4d}/{N} ({100*clean_sure/N:5.1f}%), wrong_all={clean_wrong}')
    check(clean_wrong == 0, f'clean regime had {clean_wrong} wrong/unsure calls')

    # (b) Noise and drops at multiple levels
    regimes = [
        ('low_noise_gaps',    0.04, 0.10, 0.005, 0.02, 0.05, False, 0.0),
        ('med_noise_gaps',    0.08, 0.25, 0.01,  0.05, 0.10, False, 0.0),
        ('high_noise_gaps',   0.15, 0.40, 0.03,  0.10, 0.20, False, 0.0),
        ('silent_drops_2pct', 0.06, 0.15, 0.005, 0.02, 0.05, True,  0.0),
        ('silent_5pct_cal',   0.06, 0.15, 0.005, 0.05, 0.05, True,  0.05),
    ]
    for name, sx, sy, werr, dp, gp, silent, mr in regimes:
        n_sure = 0
        n_sure_wrong = 0
        for _ in range(N):
            pt, truth = generate_random_point(rng)
            noisy = corrupt_point(rng, pt, sx, sy, werr, dp, gp, silent_drop=silent)
            res = PR.evaluate_point(noisy, miss_rate=mr)
            if res['sure']:
                n_sure += 1
                if not is_call_right(res, truth):
                    n_sure_wrong += 1
        err_rate = (n_sure_wrong / n_sure) if n_sure > 0 else 0.0
        print(f'  {name:20s}: sure={n_sure:4d}/{N} ({100*n_sure/N:5.1f}%), sure_wrong={n_sure_wrong:3d}/{n_sure:4d} ({100*err_rate:5.2f}%)')
        check(err_rate < 0.01, f'{name}: wrong share among sure calls {err_rate:.4f} >= 0.01 ({n_sure_wrong}/{n_sure})')

    # (c) Crash / fuzz safety on weird, empty, missing, and adversarial inputs
    weird_cases = [
        {},
        {'ends': None, 'contacts': []},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': []},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': None, 'weak': None},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'unknown_kind'}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'floor', 'x': None, 'y': None, 'sx': 0.0, 'sy': 0.0}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'racket', 'who': None, 'conf': 0.0}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'unseen'}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'glass', 'kind_probs': {'glass': 0.0, 'floor': 0.0}}]},
        {'ends': {'near': 'A', 'far': 'B'}, 'contacts': [{'kind': 'racket', 'who': {'A': 0.0, 'B': 0.0}}], 'weak': {'behaviour': [{'kind': 'racket_tap', 'winner': 'A'}]}},
    ]
    for wc in weird_cases:
        r = PR.evaluate_point(wc)
        check(isinstance(r, dict) and r['reason'] in PR.REASONS and not r['sure'], f'fuzz case failed: {wc} -> {r}')


# ================================================================ 5. The 19 real point ends
def test_19_owner_points():
    path = os.path.join(HERE, 'owner_verdict_cases.json')
    data = json.load(open(path))
    check(data.get('measured_contacts') is False, 'must clearly mark lists as reading of owner words, not measured contacts')
    players = data['players']
    cases = data['cases']
    check(len(cases) == 19, f'expected 19 cases, got {len(cases)}')

    print('\n--- 19 real point ends (hand-written from owner-verdict.json, NOT measured contacts) ---')
    print(f'  {"pt":>3s} | {"owner":>5s} | {"got":>3s} | {"p_win":>6s} | {"sure":>4s} | {"reason":<28s} | note')
    sure_right = 0
    sure_total = 0
    for c in cases:
        pt = dict(c['point'], players=players)
        res = PR.evaluate_point(pt)
        n = c['n']
        ow = c['owner_winner']
        osure = c['owner_sure']
        pw = res['p_win'][res['winner']] if res['winner'] else 0.5
        note = '' if res['sure'] else (res['missing'][0] if res['missing'] else '')
        print(f'  {n:3d} | {ow + ("*" if not osure else " "):>5s} | {str(res["winner"]):>3s} | {pw:6.3f} | {str(res["sure"]):>4s} | {res["reason"]:<28s} | {note}')

        if not osure:
            # Points 3 and 103: owner was not fully sure -> module MUST NOT be sure either
            check(not res['sure'], f'point {n}: owner was not sure, module must not be sure: {res}')
            check(bool(res['missing']), f'point {n}: must explain what is missing')
        else:
            sure_total += 1
            check(res['ended'] and res['winner'] == ow and res['sure'],
                  f'point {n}: expected sure {ow}, got {res}')
            sure_right += 1
    check(sure_total == 17 and sure_right == 17, f'owner sure points: {sure_right}/{sure_total}')


if __name__ == '__main__':
    test_rules_and_reasons()
    test_line_uncertainty_grid()
    test_gaps()
    test_property_random_rallies()
    test_19_owner_points()
    print(f'\nok {CHECKS} checks')
