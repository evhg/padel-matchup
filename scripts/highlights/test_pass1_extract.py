"""Unit tests for scripts/highlights/pass1_extract.py. usage: python3 -I scripts/highlights/test_pass1_extract.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pass1_extract as pe

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


# 1. classify_box cleanly separates near net/back, far net/back, and off-court spectators.
c_near_net = pe.classify_box([680, 440, 760, 620])   # fy=620 (< 570 + 0.30*510 = 723), h=180 -> near net
c_near_back = pe.classify_box([1120, 620, 1240, 910])  # fy=910 (>= 800), h=290 -> near back (right side)
c_far_net = pe.classify_box([850, 420, 910, 555])    # fy=555 (k=55/70=0.78 >= 0.65), h=135 -> far net
c_far_back = pe.classify_box([780, 420, 825, 515])   # fy=515 (k=15/70=0.21 <= 0.45), h=95 -> far back (camera-left = R)
c_spectator = pe.classify_box([50, 450, 130, 610])   # outside left wall -> None
check(c_near_net['zone'] == 'near' and c_near_net['depth'] == 'net', c_near_net)
check(c_near_back['zone'] == 'near' and c_near_back['depth'] == 'back', c_near_back)
check(c_far_net['zone'] == 'far' and c_far_net['depth'] == 'net', c_far_net)
check(c_far_back['zone'] == 'far' and c_far_back['depth'] == 'back', c_far_back)
check(c_spectator is None, f'spectator must be None: {c_spectator}')

# 2. extract_serve_candidates identifies exact server ID & R/L side, INCLUDING cropped-edge near server via partner!
ident = {
    'pairs': [[0, 1], [2, 3]],
    'sightings': [
        # Rally 1 (t=100.0): Near player 0 serves from Right back, partner 1 at net, far pair 2 & 3 deep back.
        {'t': 99.5, 'id': 0, 'box': [1120, 620, 1240, 910]},
        {'t': 99.5, 'id': 1, 'box': [680, 440, 760, 620]},
        {'t': 99.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 99.5, 'id': 3, 'box': [1050, 420, 1095, 515]},
        # Rally 2 (t=130.0): Near server cropped off bottom! Only near-net partner 1 (on camera-right -> server on L!) + far back 2 & 3 visible.
        {'t': 129.5, 'id': 1, 'box': [1120, 440, 1200, 620]},
        {'t': 129.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 129.5, 'id': 3, 'box': [1050, 420, 1095, 515]},
        # Rally 3 (t=160.0): Far player 2 serves from camera-left (far player's Right box), partner 3 at far net, near 0 & 1 deep back.
        {'t': 159.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 159.5, 'id': 3, 'box': [1020, 420, 1080, 555]},
        {'t': 159.5, 'id': 0, 'box': [680, 620, 800, 900]},
        {'t': 159.5, 'id': 1, 'box': [1120, 620, 1240, 900]},
    ],
}
match = {'names': {'0': 'Alex', '1': 'Bo', '2': 'Carl', '3': 'Dan'}}
cands = pe.extract_serve_candidates(
    [{'serve_t': 100.0}, {'serve_t': 130.0}, {'serve_t': 160.0}],
    ident,
    match=match,
)
check(cands[0]['end'] == 'near' and cands[0]['side'] == 'R' and cands[0]['server'] == 'Alex', cands[0])
check(cands[1]['end'] == 'near' and cands[1]['side'] == 'L' and cands[1]['server'] == 'Alex', cands[1])
check(cands[2]['end'] == 'far' and cands[2]['side'] == 'R' and cands[2]['server'] == 'Carl', cands[2])

# 3. extract_after_moves detects pair 0 walking away from net and coming closer together (fist bump) -> +1/+1.
ident_after = {
    'pairs': [[0, 1], [2, 3]],
    'sightings': [
        # At dead ball (t=110.0): pair 0 near net, pair 1 at far back.
        {'t': 110.0, 'id': 0, 'box': [680, 440, 760, 620]},
        {'t': 110.0, 'id': 1, 'box': [1140, 440, 1220, 620]},
        {'t': 110.0, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 110.0, 'id': 3, 'box': [1060, 420, 1105, 515]},
        # After dead ball (t=112.5): pair 0 retreats to back AND meets in middle (hand slap), pair 1 walks toward net to fetch ball!
        {'t': 112.5, 'id': 0, 'box': [880, 620, 980, 910]},
        {'t': 112.5, 'id': 1, 'box': [930, 620, 1030, 910]},
        {'t': 112.5, 'id': 2, 'box': [800, 420, 860, 555]},
        {'t': 112.5, 'id': 3, 'box': [1040, 420, 1100, 555]},
    ],
}
am = pe.extract_after_moves([{'serve_t': 100.0, 'dead_t': 110.0}], ident_after)
check(len(am) == 1 and am[0]['away'] == 1 and am[0]['partners'] == 1, am)

# 4. backfill_dead_t fills missing dead_t ONLY from measured rally spans and never invents unmeasured timestamps.
rows = [
    {'serve_t': 100.0, 'dead_t': 112.0},
    {'serve_t': 130.0, 'dead_t': None},   # matches measured rally [129.0, 141.5]
    {'serve_t': 200.0, 'dead_t': None},   # no matching span -> stays None
]
bf = pe.backfill_dead_t(rows, rallies=[[129.0, 141.5], [250.0, 265.0]])
check(bf['filled_dead_t'] == 1 and bf['still_missing_dead_t'] == 1, bf)
check(bf['points'][1]['dead_t'] == 141.5 and bf['points'][1]['dead_t_source'] == 'rally_span', bf['points'][1])
check(bf['points'][2]['dead_t'] is None, 'must not invent dead_t without measured rally')

# smooth_servers: one player serves a whole game, so gaps and lone misreads are repaired inside a set.
def row(t, srv, side=None, st=1, dead=None):
    return {'serve_t': t, 'dead_t': dead if dead is not None else t + 8.0, 'server': srv, 'side': side, 'set': st}
sm = pe.smooth_servers([
    row(100, 'P5', 'R'),                                        # lone misread at the set start (next row differs)
    row(120, 'P0', 'L'), row(140, None), row(160, 'P0', 'L'),   # inner gap between equal servers
    row(180, 'P0', 'R'), row(200, 'P0', 'L'),
    row(240, None), row(255, None),                             # edge run: long rest before 240 -> both open P2
    row(270, 'P2', 'R'), row(290, 'P2', 'L'),
    row(310, 'P1', 'R'),                                        # lone misread between two equal servers
    row(330, 'P2', 'L'), row(350, None),                        # run at the set end takes the server before it
    row(500, 'P3', 'R', st=2),
])
srv = [r['server'] for r in sm['points']]
check(srv[0] == 'P0' and sm['points'][0]['side'] is None, f'lone first row is a misread: {srv}')
check(srv[1:6] == ['P0'] * 5, srv)
check(srv[6:8] == ['P2', 'P2'], f'edge goes at the longest rest: {srv}')
check(srv[10] == 'P2', f'lone misread inside a game is repaired: {srv}')
check(srv[12] == 'P2' and srv[13] == 'P3', f'set-end run takes the server before it, never the next set: {srv}')
check(sm['repaired'] == 2 and sm['filled'] == 4, sm)   # repaired rows are counted once, as repaired
# Same rests everywhere: the Right/Left order of the next game decides (a game starts from the Right).
par = pe.smooth_servers([row(0, 'P0', 'R', dead=8), row(20, None, dead=28), row(40, 'P2', 'L', dead=48)])
check(par['points'][1]['server'] == 'P2', f'next game served from the Left: the gap is its first point: {par}')
par2 = pe.smooth_servers([row(0, 'P0', 'R', dead=8), row(20, None, dead=28), row(40, 'P2', 'R', dead=48)])
check(par2['points'][1]['server'] == 'P0', f'next game served from the Right: the gap ends the game before: {par2}')

print('ok', CHECKS, 'checks')
