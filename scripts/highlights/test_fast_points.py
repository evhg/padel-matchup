"""Tests of fast_points.py's checks of everyone on the court (court counts made by hand). Plain asserts.

usage: python3 scripts/highlights/test_fast_points.py        (numpy and scipy; prints "ok" and the number of checks)

The numbers are those of the whole film of 27 November 2026 (README, "Every clip is a point"): six points with a
player in each half 87 to 100% of the rally and 8 to 22 ball flights in each 10 s; a break with 44% and 3.0.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fast_points as fp

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


def frames(a, b, far, near, whole=None, step=1 / 3):
    """Court counts at 3 a second from a to b: `far` and `near` players in each frame, `whole` of the near ones not cut
    off by the picture's edge (all of them unless given)."""
    out, t = [], a
    while t <= b + 1e-9:
        out.append((round(t, 3), far, near, near if whole is None else whole)); t += step
    return out


# a rally: two players in each half the whole time, and 15 flights in 10 s
rally = frames(10, 20, 2, 2)
oc = fp.on_court(rally, 10, 20)
check(oc['both'] == 1.0 and oc['three'] == 1.0, f'a rally on the court {oc}')
check(fp.not_a_point(oc, [10 + i * 0.66 for i in range(15)], 10, 20) is None, 'a rally is a point')

# the break of that morning: the far half empty for most of it, two players who walk back
brk = frames(20, 32, 0, 1) + frames(32.33, 54, 1, 2)[::2] + frames(32.66, 54, 0, 2)[::2]
brk.sort()
oc = fp.on_court(brk, 20, 54)
check(oc['both'] < fp.BOTH_HALVES, f'a break: one half empty {oc}')
check(fp.not_a_point(oc, None, 20, 54) == 'half_empty', 'a break is not a point')

# both halves on the court, but almost no ball in the air: players who wait at their places
check(fp.not_a_point(fp.on_court(rally, 10, 20), [11.0, 17.0], 10, 20) == 'few_flights', 'two flights in 10 s')
# no ball step: the court decides alone; a short stretch is not judged by its flights
check(fp.not_a_point(fp.on_court(rally, 10, 20), None, 10, 20) is None, 'no ball file')
check(fp.not_a_point(fp.on_court(rally, 10, 12), [], 10, 12) is None, 'under 3 s: no flight rate')
# no court counts at all (an older work folder): nothing is left out for them
check(fp.on_court(None, 10, 20) is None and fp.not_a_point(None, None, 10, 20) is None, 'no detector files')

# the clip opens when two players are on the court, wherever they are: the far pair that serves while the near pair
# waits under the phone (the near half empty until 71.9 s, the far pair there from 66.9 s)
serve = frames(66.9, 71.5, 2, 0) + frames(71.9, 93, 2, 2)
check(abs(fp.first_on_court(serve, 66.87, 93.13) - 66.9) < 0.01, 'the far pair opens the clip')
check(fp.first_on_court(frames(20, 30, 0, 1), 20, 30) is None, 'one player is not play')
check(fp.first_on_court(serve, 80, 79) is None, 'an empty window')

# everyone in the picture although the tracker named the near pair wrongly: three or more on the court
check(fp.on_court(frames(170, 189, 2, 2), 170, 189)['three'] >= fp.ON_COURT_KEEP, 'four players on the court')
check(fp.on_court(frames(10, 20, 0, 1), 10, 20)['three'] < fp.ON_COURT_KEEP, 'one player on the court')
# 25 November 2026: the far pair small, the near pair cut off at the edges (legs, an arm and a racket): it plays, so it
# is a point, but the players are not in the picture
cut = fp.on_court(frames(144.9, 150.9, 2, 2, whole=0), 144.9, 150.9)
check(cut['both'] == 1.0 and fp.not_a_point(cut, None, 144.9, 150.9) is None, 'cut-off players still play')
check(cut['three'] < fp.ON_COURT_KEEP, 'cut-off players are not in the picture')

# The 4K key's close look (5 December 2026): only a near player that the note names, on the named side, framed.
check(fp.note_place('near right player (white T-shirt) raises both arms, celebrating') == ('near', 'right'), 'near right')
check(fp.note_place('far left player laughs') == ('far', 'left') and fp.note_place('he smiles') == (None, None), 'far, none')
two = {'fps': 30.0, 't0': 0.0, 'players': {
    '0': {'f': list(range(0, 120, 2)), 'box': [[1300, 400, 1500, 900]] * 60, 'head': [[1400, 400]] * 60},       # right
    '1': {'f': list(range(0, 120, 2)), 'box': [[300, 400, 500, 900]] * 60, 'head': [[400, 400]] * 60}}}          # left
check(fp.near_on_side(two, [0, 1], 1.0, 'right') == 0 and fp.near_on_side(two, [0, 1], 1.0, 'left') == 1, 'the side picks the player')
check(fp.near_on_side(two, [0, 1], 1.0, None) is None, 'no side, no player')
rx = fp.key_reaction(two, [0, 1], [{'t': 1.0, 'what': 'far right player shrugs'}, {'t': 1.2, 'what': 'near left player jumps, celebrating'}], 3.9)
check(rx is not None and rx['who'] == 1 and rx['t0'] == 0.8 and rx['from'] == 'key', rx)
check(fp.key_reaction(two, [0, 1], [{'t': 1.0, 'what': 'far left player laughs'}], 3.9) is None, 'a far player gets no close look')
check(fp.key_reaction(two, [0, 1], [], 3.9) is None, 'no note, no close look')

# A cheer for each point, never one twice (cheers.py refuses it): 14 points, 12 cheers on 3 December 2026.
pts14 = [{'serve_t': 0.0, 'dead_t': 10.0 + n} for n in range(14)]; pts14[3] = None; pts14[5]['dead_t'] = 2.0
ch = fp.cheer_of(pts14, [f'cheer-{k:02d}.mp3' for k in range(1, 13)])
check(len(ch) == 12 and len(set(ch.values())) == 12, ch)
check(3 not in ch and 5 not in ch and 0 in ch, '13 points, 12 cheers: the left-out point and the shortest rally get none')
check(list(ch) == sorted(ch) and ch[0] == 'cheer-01.mp3' and ch[6] == 'cheer-05.mp3', 'the cheers go in the order of the reel')
check(fp.cheer_of(pts14, []) == {} and len(fp.cheer_of(pts14[:4], ['a', 'b', 'c', 'd'])) == 3, 'no cheers, or enough')
# The title of a key point: the seconds of the key (3 December 2026: 12.0 s by the key, "9-second rally" by the hits)
check(fp.key_title(12.0, [3.0 + k for k in range(10)]) == '12-second rally', fp.key_title(12.0, [3.0 + k for k in range(10)]))
check(fp.key_title(31.3, [k * 1.5 for k in range(12)]) == '31-second rally', 'a marathon by the key')
check(fp.key_title(9.6, [k for k in range(10)]) == '', 'under 10 s: not a long rally')
check(fp.key_title(14.0, [0.0, 7.0, 12.0]) == '' and fp.key_title(22.0, [k * 4.0 for k in range(7)]) == "", 'too few hits heard')
# The slow look of a key point: the named player's named shot, or none (6 December 2026).
ks = fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, {'t': 2.0, 'who': 'Bo'})
check(ks is not None and ks['who'] == 1 and ks['t'] == 2.0 and ks['from'] == 'key', ks)
check(fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, {'t': 2.0, 'who': 'Cy'}) is None, 'not a player of the match')
check(fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, None) is None and fp.key_shot(two, {'0': 'Ana'}, {'who': 'Ana'}) is None, 'no shot, no slow look')
small = {'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': list(range(0, 120, 2)), 'box': [[900, 300, 940, 400]] * 60, 'head': [[920, 300]] * 60}}}
ws = fp.key_shot(small, {'0': 'Ana'}, {'t': 2.0, 'who': 'Ana'})
check(ws is not None and ws.get('wide') is True and ws['zoom'] == fp.WIDE_ZOOM, 'a small far player gets the wider slow look')
edge = {'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': list(range(0, 120, 2)), 'box': [[1700 + 6 * k, 500, 2000 + 6 * k, 1080] for k in range(60)], 'head': [[1850, 500]] * 60}}}
check(fp.key_shot(edge, {'0': 'Ana'}, {'t': 2.0, 'who': 'Ana'}) is None, 'a near player who leaves the picture gets no slow look')
check(fp.key_shot(small, {'0': 'Ana'}, {'t': 0.4, 'who': 'Ana'}) is None, 'the tracker must hold the player from the start of the look')
rn = fp.key_reaction(two, [0, 1], [{'t': 1.2, 'what': 'laughs', 'who': 'Bo'}], 3.9, {'0': 'Ana', '1': 'Bo'})
check(rn is not None and rn['who'] == 1, rn)
check(fp.key_reaction(two, [0], [{'t': 1.2, 'what': 'laughs', 'who': 'Bo'}], 3.9, {'0': 'Ana', '1': 'Bo'}) is None, 'a named far player gets no close look')

# Short 2.03 s set-winning point with 0-1 audio hits falls back cleanly to proven engine timing inside [a, b].
sv, lst, dd, rh = fp.engine_timing_fallback(20.0, 31.03, [(23.52, 8.0), (29.0, 10.0)], {'serve_t': 23.5, 'last_t': 24.78, 'dead_t': 25.53, 'set_point': True})
check(sv == 23.5 and lst == 24.78 and dd == 25.53 and len(rh) == 1, (sv, lst, dd, rh))
# AH62 effective_net_y: keeps accurate court.json untouched, refines too-low court.json (632 -> ~576) from cross-court flights or near-player volley feet.
v8d_pairs = [(700, 525), (530, 695), (710, 520), (540, 680), (690, 535), (515, 705), (720, 525), (530, 690), (705, 530), (520, 710)]
check(565.0 <= fp.effective_net_y(632.0, flight_ys=v8d_pairs, far_top_y=480.0) <= 585.0, fp.effective_net_y(632.0, flight_ys=v8d_pairs, far_top_y=480.0))
check(fp.effective_net_y(570.0, flight_ys=v8d_pairs, far_top_y=500.0) == 570.0, 'accurate court.json 570 stays untouched')
m2_pairs = [(585, 410)] * 12
check(fp.effective_net_y(452.0, flight_ys=m2_pairs, far_top_y=368.0) == 452.0, 'accurate court.json 452 stays untouched')
near_feet_v8d = [598.0] * 5 + [700.0] * 45
check(570.0 <= fp.effective_net_y(632.0, flight_ys=[], near_feet_ys=near_feet_v8d, far_top_y=480.0) <= 580.0, 'near-player volley feet fallback refines 632 -> ~576')
print('ok', CHECKS, 'checks')
