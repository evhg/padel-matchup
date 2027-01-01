"""Tests of point_finder_rules.py: the warm-up, the breaks, the reel and the refusals. Standard library only: they run with any python3 (tests/point-finder.test.ts runs them in CI).

usage: python3 -I test_point_finder_rules.py        (the last and only line is "ok <n> checks")
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import point_finder_rules as pr

N = 0


def check(cond, what):
    global N
    assert cond, what
    N += 1


# ---- what is not play
pt = lambda a, b, c=0.9, w=0.9, s=3.0: dict(serve_t=a, end_t=b, confidence=c, confidence_whole=w, evidence=dict(serve=s, play=2.0, play_low=1.0))
def served(P, end='near', long=6):
    """The points P as the pictures show a match: one end serves for `long` points, from the right, the left, the right ...; then the other end."""
    ends = (end, 'far' if end == 'near' else 'near'); return [dict(p, serve_end=ends[i // long % 2], serve_side=('right', 'left')[i % long % 2]) for i, p in enumerate(P)]


def shown(rows):
    """The finds of a real film (test_point_finder_finds.json): [serve, end, first serve that did not count, the sum of the three odds, the end and the side of the serve ('-': not seen)]."""
    say = dict(n='near', f='far', r='right', l='left')
    return [dict(serve_t=a, end_t=b, **(dict(first_serve_t=f) if f else {}), evidence=dict(serve=v, play=0.0, play_low=0.0), **{k: say[c] for k, c in zip(('serve_end', 'serve_side'), e) if c != '-'}) for a, b, f, v, e in rows]


start = pr.warm_up; warm = lambda P: start(P)['cut']; plain = [pt(600 + 25 * i, 610 + 25 * i, s=2 + i % 3) for i in range(60)]; game = served(plain); knock = [pt(100 + 20 * i, 112 + 20 * i, s=-2.5 + i % 2) for i in range(20)]
mess = [dict(p, **e) for p, e in zip(knock, [dict(serve_end='far', serve_side='left')] * 3 + [{}] * 5 + [dict(serve_end='far', serve_side='right')] * 2 + [{}] * 4 + [dict(serve_end='near', serve_side='left')] * 2 + [{}] * 4)]
check(warm(mess + game) == 600, f'a knock-up (rallies that are served in no order) is before the match: {warm(mess + game)}')
check(start(knock + game) == start(knock + plain) == dict(cut=0.0, start_sure=False, why='no_warm_up_seen'), f'weak rallies where nobody is seen to serve may be a slow start of the match: they stay, and the start is not sure: {start(knock + game)}')
check(warm(game) == 0.0 and warm(plain) == 0.0 and warm([pt(100, 110, s=-3), pt(125, 135, s=-3)] + game) == 0.0, 'a film that begins with the match, or with two weak points, has no knock-up')
now = served([pt(1 + 25 * i, 11 + 25 * i, s=2 + i % 3) for i in range(80)]); check(warm(now) == 0.0 and all(warm(now[k:]) == 0.0 for k in range(12)), 'a match that starts at the first second of the film, or a film that starts in the middle of a game: nothing is cut')
early = served([pt(505 + 25 * i, 515 + 25 * i, s=2 + i % 3) for i in range(12)]) + served([pt(850 + 25 * i, 860 + 25 * i, s=2 + i % 3) for i in range(50)]); check(warm(mess + early) == 505, f'games before a long break are games: the start is the first of them, not the break: {warm(mess + early)}')
slow = served([pt(100 + 20 * i, 112 + 20 * i, s=-1.2 + i % 2) for i in range(20)], 'far', 5); check(warm(slow + game) == 0.0 and warm([dict(p, serve_t=p['serve_t'] - 95, end_t=p['end_t'] - 95) for p in mess[:4]] + slow + game) <= 100, 'a first set that is played slowly keeps its games, with a break after them, and also with a knock-up before it')
check(all(warm(P + plain) == 0.0 for P in ([pt(100 + 20 * i, 112 + 20 * i, s=2 + i % 3) for i in range(20)], [pt(100 + 20 * i, 112 + 20 * i, s=-0.5 + i % 2) for i in range(20)])), 'nor does the match lose its first points when nobody is seen to serve and their odds are good, or lack a little')
holes = [{k: v for k, v in p.items() if i % 4 or not k.startswith('serve_') or k == 'serve_t'} for i, p in enumerate(game) if i % 9 != 5]; check(warm(mess + holes) == 600 and warm(holes) == 0.0, 'rallies that are not found, and serves that are not seen, do not hide the order')
check(start(mess[:15])['why'] == start([])['why'] == 'short_film' and warm(mess) == 0.0, 'too short a film: nothing is called a knock-up, and the answer says that nobody looked'); shift = lambda P, d: [dict(p, evidence=dict(p['evidence'], serve=p['evidence']['serve'] + d)) for p in P]
check(all(warm(shift(mess + game, d)) == 600 and warm(shift(game, d)) == 0.0 for d in (-3, 3)), 'the usual point of the film itself is the measure: a film where all odds are lower gives the same answer')
check(warm(mess + [dict(game[0], first_serve_t=595.0), *game[1:]]) == 595.0, 'the match begins at the first serve of its first point, also at one that did not count')
check(warm([dict(p, serve_t=p['serve_t'] + 1150, end_t=p['end_t'] + 1150) for p in mess + game]) < 1200, 'the start is looked for in the first 20 minutes only')
FILMS = {k: shown(v) for k, v in json.load(open(os.path.join(HERE, 'test_point_finder_finds.json'))).items()}; at = {k: warm(v) for k, v in FILMS.items()}
check(at['film 1'] == 421.0, f'film 1: three games were played before the break at 861 s; the knock-up before 421 s is cut: {at}'); check(356 <= at['film 2'] <= 372, f'film 2: the first serves in order are at 356 and 372 s: {at}')
check(at['film 3'] == 675.0, f'film 3: "first serve after the warm-up" at 675.5 s, by a person who looked: {at}'); check(at['film 4'] == 0.0, f'film 4 begins with the match: {at}')
play = {k: [p for p in P if p['serve_t'] >= max(at[k], 356)] for k, P in FILMS.items()}; bad = [(k, i) for k, P in play.items() for i in range(0, len(P) - 60, 3) if warm([dict(p, serve_t=p['serve_t'] - P[i]['serve_t'] + 5, end_t=p['end_t'] - P[i]['serve_t'] + 5, first_serve_t=5) if p is P[i] else {**{q: v for q, v in p.items() if q != 'first_serve_t'}, 'serve_t': p['serve_t'] - P[i]['serve_t'] + 5, 'end_t': p['end_t'] - P[i]['serve_t'] + 5} for p in P[i:]])]
check(not bad, f'a film that begins anywhere in one of these matches loses nothing: {bad}')
# what a reviewer found (26 December 2026): ten real rallies were cut where the film begins in play with weak rallies
def games(t, n, each=5, rests=(45, 15), **k):
    """n games by the rules: the same end serves again after an odd game (a change of ends, 60 s), the other end after an even one. rests: s more after an odd and after an even game."""
    out, end = [], 'near'
    for g in range(n):
        out += [dict(pt(t + 25 * i, t + 25 * i + 10, **k), serve_end=end, serve_side=('right', 'left')[i % 2]) for i in range(each)]; t += 25 * each + rests[g % 2]; end = end if g % 2 == 0 else ('far' if end == 'near' else 'near')
    return out


def blind(P, every=1): return [{k: v for k, v in p.items() if i % every or k not in ('serve_end', 'serve_side')} for i, p in enumerate(P)]


full = games(10.0, 25); weak = lambda s, n=10: [dict(p, evidence=dict(p['evidence'], serve=s)) for p in full[:n]]; NO = dict(cut=0.0, start_sure=False, why='no_warm_up_seen')
for P, what in ((full, 'from the first point'), (full[2:], 'from the middle of a game'), (blind(weak(-1.5)) + full[10:], 'ten weak points, no serve seen'), (blind(full[:10]) + full[10:], 'ten good points, no serve seen'), (weak(-2.0) + full[10:], 'ten weak points'),
                (blind(weak(-2.0), 2) + full[10:], 'ten weak points, half of the serves seen'), (blind(games(50.0, 5, s=-2.0), 2) + games(1200.0, 15, s=4.0), 'a slow match and then a fast one')): check(start(P) == NO, f'a film that begins in play loses nothing ({what}): {start(P)}')
wrong = [dict(p, serve_side=('left', 'right')[p['serve_side'] == 'left']) if i % 3 == 1 else p for i, p in enumerate(full)]; check(start(wrong) == NO, f'nor when the side is read wrong at one point in three: {start(wrong)}')
# the length of the film, and what lies near the last start that is looked at
quick = [dict(p, serve_t=20 + 13 * i, end_t=28 + 13 * i) for i, p in enumerate(mess)]; r = start(quick + games(300.0, 5)); check(r['cut'] == 300 and games(300.0, 5)[-1]['end_t'] < 1080, f'a film of 18 minutes has a knock-up too: {r}')
r = start([dict(p, serve_t=p['serve_t'] + 1150, end_t=p['end_t'] + 1150) for p in mess + game]); check(r['cut'] < 1200 and not r['start_sure'], f'a knock-up that is longer than what was looked at: the start is not sure: {r}')
edge = [dict(mess[(i + 1) % 20], serve_t=300 + 30 * i, end_t=310 + 30 * i) for i in range(31)] + games(1215.0, 14); r = start(edge); check(r['cut'] == 1170.0 and r['why'] == 'may_begin_later', f'the match begins just after the last start that is looked at: the rallies after it say so, and only the last rally of the knock-up stays: {r}')
# is the start sure
clear = [dict(p, **e) for p, e in zip(knock, [dict(serve_end=e, serve_side='left') for e in ('near', 'far') * 10])]; flow = lambda t, n, **k: games(t, n, rests=(0, 0), **k); r = start(clear + flow(600.0, 14)); check(r == dict(cut=600.0, start_sure=True, why=None), f'a knock-up without order to its last rally, and then games in which nobody rests: {r}'); r = start(clear + games(600.0, 14)); check(r == dict(cut=600.0, start_sure=False, why='may_begin_later'), f'with a rest after the first game that game may be practice: {r}')
r = start(mess + game); check(r['why'] == 'may_begin_earlier', f'the last rallies before the start fit one server, and a rest follows them: they may be a game: {r}')
r = start(clear + games(600.0, 1) + [dict(p, serve_t=p['serve_t'] + 250, end_t=p['end_t'] + 250) for p in clear[:8]] + games(1010.0, 12)); check(not r['start_sure'] and r['cut'] <= 1010, f'practice points in order, more knock-up, and then the match: {r}')
check([start(v)['why'] for v in FILMS.values()] == ['may_begin_later', 'may_begin_earlier', 'may_begin_later', 'no_warm_up_seen'], f'on the four films no start is sure: film 1 rests after its third game, film 3 after its first: {[start(v) for v in FILMS.values()]}')
same = [('near', 'right', 0.0), (None, None, 0.0), ('near', 'left', 0.0), ('far', 'right', 0.0)]; check(pr.one_game(same, [0, 10, 15, 15], 0, 2) and not pr.one_game(same, [0, 10, 15, 15], 0, 3) and not pr.one_game(same, [0, 10, 50, 15], 0, 2) and pr.one_game(same, [99, 10, 15, 15], 0, 1), 'one end and no rest: one game. Another end, or a rest in which the ends can change: perhaps two')
q = {s: warm(clear + [dict(pt(560, 570, s=s), serve_end='near', serve_side='left')] + games(600.0, 14)) for s in (-1.25, -1.75)}; check(q == {-1.25: 560.0, -1.75: 600.0}, f'a rally before the first game that is nearly as good a start stays, one that is a little worse goes (NEARLY): {q}')
late = clear + flow(600.0, 14); near = [i for i, p in enumerate(late) if p['serve_t'] >= 600][:3]; r = start([dict(p, evidence=dict(p['evidence'], serve=-9.0)) if i in near else p for i, p in enumerate(late)]); check(r == dict(cut=600.0, start_sure=True, why=None), f'three weak points at the start of the first game: which of them is the first moves no number: {r}')
# practice after the knock-up: the inputs of a second review, which found each of these starts called sure
knock2 = [dict(pt(30 + 20 * i, 42 + 20 * i, s=-2.5 + i % 2), serve_end=('near', 'far')[i % 2], serve_side='left') for i in range(20)]; tries = lambda t, n, end='near', sides=('right', 'left'), s=1.0, gap=18: [dict(pt(t + gap * i, t + gap * i + 8, s=s), serve_end=end, serve_side=sides[i % len(sides)]) for i in range(n)]
other = lambda P: [dict(p, serve_end={'near': 'far', 'far': 'near'}[p['serve_end']]) for p in P]
for P, cut, what in ((knock2[:14] + tries(350, 6, gap=20) + tries(470, 6, 'far', gap=20) + games(750.0, 14), 350, 'two practice games'), (knock2[:14] + tries(350, 8, sides=('right',)) + games(750.0, 14), 350, 'eight serves from one side, and a long pause'),
                     (knock2[:14] + tries(350, 6) + other(games(520.0, 14)), 350, 'one practice game and a break of 60 s'), (knock2[:8] + tries(180, 4, 'far', s=0.0, gap=20) + games(450.0, 14), 170, 'a change of ends and four practice serves'), (knock2 + games(600.0, 14)[2:], 650, 'the match begins in the middle of a game')):
    r = start(P); check(r['cut'] == cut and r['start_sure'] is False and r['why'] in ('may_begin_later', 'may_begin_earlier'), f'{what}: nothing more is cut, and the start is not sure: {r}')
go = lambda P: pr.may_be_practice([(pr.opens(p), p['end_t'], p.get('serve_end'), p.get('serve_side')) for p in P]); f = flow(0.0, 9); turns = [t for k in range(6) for t in tries(100 * k, 5, ('near', 'far')[k % 2])]
check(go(turns) is None and go(f) is None and go(turns[:20]) == go(turns[:12]) == 'may_begin_later' and go([]) == 'may_begin_earlier', 'the start is sure after four turns of serve without a rest, and not before the fifth begins')
late_ = lambda P, i, d: [dict(p, serve_t=p['serve_t'] + d * (k >= i), end_t=p['end_t'] + d * (k >= i)) for k, p in enumerate(P)]; check([go(late_(turns, i, 15)) for i in (3, 5, 10, 19)] == ['may_begin_later'] * 4 and go(late_(turns, 7, 14)) is None, 'a pause of 25 s anywhere in them: the match may begin after it')
check(go(late_(turns, 20, 15)) == 'may_begin_later' and go(late_(turns, 21, 15)) is None and go(late_(turns, 20, 4)) is None, 'also a pause right after the fourth turn, where the ends change: the match may begin there. After the first rally of the fifth turn it says nothing more')
check(go(turns[1:]) == 'may_begin_earlier' and go(turns[2:]) == 'may_begin_earlier' and go([dict(turns[0], serve_end=None), *turns[1:]]) == 'may_begin_earlier', 'the first game must begin at the right, show four points, and its first serve must be seen')
check(go([dict(p, serve_side='right') for p in turns]) == 'may_begin_later' and go([dict(p, serve_side=None) if i % 5 == 2 else p for i, p in enumerate(turns)]) is None, 'serves that do not change the side are no games; a side that is not read says nothing')
sides = lambda P, f: [dict(p, serve_side=f(i, p['serve_side'])) for i, p in enumerate(P)]; check(go(sides(turns, lambda i, s: s if i == 0 else None)) == 'may_begin_later' and go(sides(turns, lambda i, s: s if i % 5 == 0 else None)) == 'may_begin_later', 'when no two sides of one turn are read, nobody saw the sides turn')
read = lambda *s: go(sides(turns, lambda i, _: s[i % 5])); r, l = 'right', 'left'; check(read(r, None, r, None, r) == 'may_begin_later', 'every side that is read is the right one: a game looks so when the left is not read, and so do serves from one side, so it proves nothing')
check([read(r, None, None, l, r), read(r, None, None, r, None), read(r, None, l, None, r), read(r, l, None, l, r)] == [None, 'may_begin_later', 'may_begin_later', None], 'a side is held against the last one that was read in its turn: three serves on it is the other side, two serves on it is the same')
check(read(r, l, None, r, l) == 'may_begin_later', 'two serves on, the same side is right. When the other side is read there, the sides did not turn in order: that pair counts against the start')
part = lambda n: go(sides(turns, lambda i, s: s if i >= 20 or i % 5 == 0 else ('right', 'left')[sum(4 * (i // 5) + j <= n for j in range(1, i % 5 + 1)) % 2])); turned = [part(n) for n in (16, 12, 11, 10, 8)]; check(turned == [None, None, 'may_begin_later', 'may_begin_later', 'may_begin_later'], f'the side turned 16, 12, 11, 10 (that is 62 %) and 8 times out of 16: three in four is enough (ORDER), less is not: {turned}')
line = tries(0, 20); check(go(line + tries(400, 5, 'far')) == 'may_begin_later' and go([dict(p, serve_end='far') if i in (5, 9, 13, 17) else p for i, p in enumerate(line)] + tries(360, 5, 'far')) == 'may_begin_later', 'one long turn, in which four single rallies are read from the other end, is still one turn')
check(go([dict(p, serve_end='far') if i == 6 else p for i, p in enumerate(tries(0, 10))] + tries(180, 5, 'far') + tries(270, 5) + tries(360, 5, 'far') + tries(450, 5)) is None, 'and a turn that is cut so is counted once: the start is sure after four real turns')
mid = [('near', ('left', 'right')[i % 2], 0.0) for i in range(4)] + [('far', ('right', 'left')[i % 2], 0.0) for i in range(6)]; q = pr.match_starts(mid); check(max(q[1:]) < -1.5, f'a film may begin in the middle of a game, at the left side: no later start is nearly as good: {[round(x, 1) for x in q]}')
q = pr.not_play([pt(10, 20), dict(pt(65, 90), first_serve_t=54)], [], 0.0, 100.0, 0.0, lambda a, b: 0.5); check(q == [], f'no break of 45 s when a first serve came after 34 s: {q}'); q = pr.not_play([pt(10, 20), dict(pt(65, 90), first_serve_t=56)], [], 0.0, 100.0, 0.0, lambda a, b: 0.5); check([(k['from_s'], k['to_s']) for k in q] == [(20, 56)], f'but one after 36 s: a stray hit takes no rest of 45 s away: {q}'); q = pr.not_play([pt(10, 20), dict(pt(72, 90), first_serve_t=65)], [], 0.0, 100.0, 0.0, lambda a, b: 0.5); check([(k['from_s'], k['to_s']) for k in q] == [(20, 65)], f'a break ends at that serve: {q}')
q = pr.not_play([pt(600, 610), pt(625, 640), pt(740, 750)], [(660, 670)], 0.0, 900.0, 600.0, lambda a, b: 0.5)
check([(k['from_s'], k['to_s'], k['kind']) for k in q] == [(0.0, 600.0, 'warm_up'), (660, 670, 'no_camera'), (670, 740, 'break'), (750, 900.0, 'break')], f'warm-up, breaks and no camera, each once: {q}')

# ---- the reel
P = [pt(100, 130), pt(133.5, 160), pt(200, 220, w=0.3), pt(300, 308), pt(400, 440, w=0.7)]; q = pr.reel(P)
check([r['serve_t'] for r in q] == [400, 100, 133.5], f'the longest sure ones, best first; no doubtful one, no short one: {q}')
r = {k['serve_t']: k['clip'] for k in q}; check(r[400] == [398.0, 443.0] and r[100][0] == 98.0 and 130 < r[100][1] <= 132.5 and r[133.5][0] >= 130.5 and r[133.5][0] < 133.5, f'before the serve, after the end, never into the point beside it: {r}')
q = pr.reel([pt(100, 130, w=0.1), pt(131, 160)]); check(130 < q[0]['clip'][0] < 131, f'not into the point before it: {q}')

check(pr.reel([pt(1.0, 21)])[0]['clip'] == [0, 24.0], 'no clip begins before the film')
q = pr.reel([pt(100, 130)], spans=[(99.5, 131.0)]); check(q[0]['clip'] == [99.5, 131.0], f'a clip stays in the stretch that has a camera: {q}'); q = pr.reel([pt(100, 130), pt(200, 230)], spans=[(0, 150), (199, 233)]); check({k['serve_t']: k['clip'] for k in q} == {100: [98, 133], 200: [199, 233]}, f'each in its own: {q}')
check(pr.reel([dict(pt(100, 130), cut_off=['end'])]) == [] and pr.reel([dict(pt(100, 130), warm_up=True)]) == [], 'not a rally that the film cuts, nor one of the knock-up')
half = [pt(100, 106), pt(110, 140, s=1.0)]; check(pr.reel(half) == [] and len(pr.reel([half[0], pt(110, 140, s=2.0)])) == 1 and len(pr.reel([half[0], pt(113, 143, s=1.0)])) == 1 and len(pr.reel(half[1:])) == 1, 'a long point just after another one, that no clear serve opens, may be the second half of one rally')
check(pr.reel([pt(100, 114, w=.7)], sure=pr.REEL_QUIET) == [] and len(pr.reel([pt(100, 114, w=.7)])) == 1 and pr.REEL_QUIET > pr.REEL_SURE, 'a film without a sound needs surer clips')
at = lambda n, w, **k: len(pr.reel([pt(100, 100 + n, w=w)], **k)); check([at(20, .5), at(20, .49), at(15, .5), at(14.5, .5), at(14.5, .59), at(14.5, .6)] == [1, 0, 1, 0, 0, 1], 'a long rally may be a little less sure, a shorter one may not')
check([at(20, .7, sure=pr.REEL_QUIET), at(20, .69, sure=pr.REEL_QUIET), at(14, .79, sure=pr.REEL_QUIET)] == [1, 0, 0], 'the same without a sound, from its own limit'); check([at(10.5, .9), at(10, .9)] == [1, 0], 'the shortest rally of the reel')
q = pr.reel([dict(pt(100, 120), sure_s=9.0), pt(200, 216), dict(pt(300, 318), sure_s=18.0)]); check([k['serve_t'] for k in q] == [300, 200, 100] and q[2]['length_s'] == 20 and q[2]['clip'] == [98, 123], f'the length that is sure makes the order, and nothing else: {q}')
q = pr.reel([dict(pt(100, 130), first_serve_t=92.0), pt(200, 230)]); check([k.get('first_serve_t') for k in sorted(q, key=lambda k: k['serve_t'])] == [92.0, None] and min(k['clip'][0] for k in q) == 98, f'a first serve that did not count is said, and the clip starts at the second: {q}')
q = pr.reel([pt(4343, 4346), pt(4358, 4381, w=.53)]); check(len(q) == 1 and q[0]['clip'] == [4356, 4384], f'a long rally after a short point: its clip starts at its own serve and ends just after it: {q}')
q = pr.not_play([pt(10, 20), pt(90, 100)], [(55.0, 55.0)], 0.0, 110.0, 0.0, lambda a, b: 0.5); check([(k['from_s'], k['to_s']) for k in q if k['kind'] == 'break'] == [(20, 90)], f'one dark picture does not part a break: {q}')
q = pr.not_play([pt(10, 20), pt(90, 100)], [], 0.0, 110.0, 0.0, lambda a, b: a / 100); check(q[0]['court_empty'] == .2, 'a break says how empty the court was')

q = pr.reel([pt(100, 130), dict(pt(142, 160), first_serve_t=132.0)]); check({k['serve_t']: k['clip'][1] for k in q}[100] == 131.0, f'a clip ends before the first serve of the next point, also one that did not count: {q}')
q = [pt(100, 114, w=.7), dict(pt(200, 214, w=.7), sound='none'), dict(pt(300, 314, w=.8), sound='none')]; check(sorted(k['serve_t'] for k in pr.reel(q)) == [100, 300], 'where the sound of the film has ended, a clip must be as sure as in a film without one')

# ---- a film that is not like what the model knows
lim = dict(serve=1.9, play=1.0); check(pr.strange([], lim) == 'no point was found', 'no points, no reel'); many = [pt(i, i + 1, s=s) for i, s in enumerate((-3, 2, 2, 2, 9))]
check(pr.strange(many, lim) is None, 'one bad point is not a strange film'); q = pr.strange(many, dict(serve=2.1, play=1.0)); check('serve 2.00, least 2.10' in q and 'play' not in q, f'the usual serve against the least, with both numbers in the reason: {q}')
q = pr.strange(many, dict(serve=1.0, play=2.5)); check('play 2.00, least 2.50' in q and 'serve' not in q, f'the usual play too: {q}'); check(pr.strange([pt(i, i + 1, s=s) for i, s in enumerate((0, 0, 0, 0, 9, 9))], dict(serve=1.0)) is not None, 'a few great serves do not hide it')

lim = dict(play=.2, fit=dict(tall_near=[1.0, .07], tall_far=[1.0, .09], tall_front=[1.0, .07], tall_deep=[1.0, .08], tall_side=[-.05, .11], front_far=[3.5, .7], front_near=[3.9, .8], mid_far=[5.0, .5], mid_near=[5.0, .5]), fit_all=1.3, tape=[.8, 1.04], far_seen=.52, near_seen=.2, sound_lag=[0, 3], sound_fit=.01)
fine = dict(tall_near=1.01, tall_far=.97, tall_front=1.0, tall_deep=.96, tall_side=-.03, front_far=3.4, front_near=4.0, mid_far=5.1, mid_near=5.0, pairs_far=900, pairs_near=600, tape=.89, far_seen=.77, near_seen=.6, sound_lag=1.5, sound_fit=.02)
check(pr.strange(many, lim, fine) is None and pr.strange(many, lim, dict(fine, tape=None)) is None and pr.strange(many, {k: v for k, v in lim.items() if not k.startswith('fit')}, dict(fine, tall_far=.5)) is None, 'a good film; what cannot be said is no fault')
for k, v, word in (('tall_near', 1.071, 'near bodies are 1.071 times'), ('tall_far', .85, 'the far bodies are 0.850 times'), ('tall_front', 1.08, '1.080 times as high as the near ones'), ('tall_deep', .91, '0.910 times as high as the near ones'), ('tall_side', .07, '0.070 higher'), ('front_far', 2.7, 'far player in front stands 2.70 m'), ('front_near', 4.8, 'near player in front stands 4.80 m'), ('mid_far', 5.6, 'far pair is 5.60 m'),
                   ('mid_near', 4.4, 'near pair is 4.40 m'), ('tape', .58, '0.58 m high'), ('tape', 1.2, '1.20 m high'), ('far_seen', .45, '45 % of the far'), ('near_seen', .1, '10 % of the near')):
    q = pr.strange(many, lim, dict(fine, **{k: v})); check(q and word in q and q.endswith('no reel from this film') and (';' not in q), f'{k} {v}: its own reason, and only that: {q}')
q = pr.strange(many, lim, dict(fine, mid_far=5.45, tall_far=.93, front_near=4.6)); z, most = pr.misfit(lim, dict(fine, mid_far=5.45, tall_far=.93, front_near=4.6)); check(max(abs(v) for v in z.values()) < 1 < 1.3 < most and q and f'misfit {most:.2f}' in q, f'three measures, each just inside its limit, are together too much: {most} {q}')
check(pr.strange(many, lim, dict(fine, mid_far=5.45)) is None, 'one of them alone is not')
few = dict(fine, pairs_far=100, pairs_near=100); check(pr.strange(many, lim, dict(few, mid_far=5.7)) is None and pr.strange(many, lim, dict(few, mid_far=5.85)) is not None and pr.strange(many, lim, dict(fine, pairs_far=100, mid_near=5.6)) is not None, 'with few pictures the limits are wider, for the half that has few')
z = pr.misfit(lim, dict(fine, pairs_far=49))[0]; check(sorted(z) == ['front_near', 'mid_near', 'tall_near'], f'with next to none, the measures of that half, and those of both, are not made: {z}')
none = {k: None for k in lim['fit']}; q = pr.strange(many, lim, dict(fine, **none)); check(q and 'nobody can say whether the camera' in q and 'how high' in q and 'how far from the net' in q and 'between the walls' in q, f'no measure is no proof that the camera is right: {q}')
check(pr.strange(many, lim, dict(fine, tall_far=None, tall_front=None, tall_deep=None, tall_side=None)) is None and pr.strange(many, lim, dict(fine, pairs_far=10)) is None, 'one half alone can say it')
q = pr.strange(many, lim, dict(fine, tall_far=None, tall_near=None, tall_front=None, tall_deep=None)); check(q and 'how high they are' in q and 'net' not in q, f'a kind of measure that is missing in both halves cannot: {q}')
q = pr.strange(many, dict(lim, play=2.5), dict(fine, far_seen=.3)); check('30 % of the far' in q and 'play 2.00' in q, f'two faults, two reasons: {q}')
check(pr.wrong_sound(lim, fine) is None and pr.wrong_sound(lim, dict(sound_lag=None, sound_fit=None)) is None and pr.wrong_sound(lim, dict(sound_lag=-1.0, sound_fit=.005)) is None and pr.wrong_sound({}, dict(sound_lag=50., sound_fit=.5)) is None, 'a sound that fits, or that says nothing, is used')
check('18 s earlier' in pr.wrong_sound(lim, dict(sound_lag=-18.0, sound_fit=.3)) and '22 s later' in pr.wrong_sound(lim, dict(sound_lag=22.0, sound_fit=.2)), 'a sound of another time is not, and the reason says how far it is off')

# ---- one rally that was found as two: only the ball can say so
def part(a, b, serve=.7, s=0.0, **k):
    return dict(serve_t=a, end_t=b, length_s=round(b - a, 1), sure_s=round(b - a - 1, 1), confidence=.8, confidence_serve=serve, confidence_end=.6, confidence_whole=.9, evidence=dict(play=2.0, play_low=1.0, serve=s, before=-3.0, after=-2.0, length=b - a, gap_before=9.0, gap_after=4.0, serve_inside=-5.0, known=1.0, end=.5), **k)


asked = []; answer = lambda say=True: lambda a, b: asked.append((a, b)) or (say, 'why'); one, two = part(100.0, 110.0), dict(part(114.0, 119.0, .3), confidence=.9, confidence_whole=.7, confidence_end=.4)
join = lambda *P, say=True, most=80.0: pr.one_rally(list(P), answer(say), most)[0]; spans = lambda P: [(p['serve_t'], p['end_t']) for p in P]
r = join(one, two); check(spans(r) == [(100.0, 119.0)] and asked == [(110.0, 114.0)] and r[0]['joined_s'] == [[110.0, 114.0]], f'the ball was in play in the pause: one rally, and it says where the pause was: {spans(r)} {asked}')
check((r[0]['length_s'], r[0]['sure_s']) == (19.0, 18.0), f"from the start of the first to the end of the second; what is sure ends in the second: {r[0]['length_s']} {r[0]['sure_s']}")
check([r[0]['confidence' + k] for k in ('', '_serve', '_end', '_whole')] == [.9, .7, .4, .7], 'a point as surely as the surer part, served as the first, ended as the second, whole no more surely than the least sure part'); check([join(dict(one, confidence=.95, confidence_whole=.6), two)[0][k] for k in ('confidence', 'confidence_whole')] == [.95, .6], 'whichever part that is')
check(all(join(one, two, say=v) == [one, two] for v in (False, None, 'yes', 1)), 'any answer but a plain True joins nothing')
asked.clear(); check(join(one, part(112.5, 122.0)) == [one, part(112.5, 122.0)] and not asked and len(join(one, part(113.0, 119.0))) == len(join(one, part(118.0, 125.0))) == len(join(one, part(118.5, 125.0))) == 1, 'a pause of less than 3 s is no lob: nobody asks. One of a little more than 8 s is asked: it only has more doubt')
late = part(110.0 + pr.LOB[1] + pr.DOUBT_MOST, 135.0); asked.clear(); check(len(join(one, late)) == 2 and not asked and len(join(one, part(late['serve_t'] - .5, 135.0))) == 1, 'a pause that is much longer than a lob is not asked')

# each sign adds to the doubt, and none says no by itself, however it falls
d = lambda a=one, p=two, pause=(110.0, 114.0): round(pr.doubt(a, p, pause), 6)
check(d() == 0 and d(p=part(114.0, 119.0, s=1.4)) == 1.4 and d(p=part(114.0, 119.0, s=-3.0)) == 0 and d(pause=(110.0, 118.0)) == 0 and d(pause=(110.0, 119.0)) == 1 and d(dict(one, confidence_serve=.5)) == 0 and d(dict(one, confidence_serve=.25)) == .5, 'the odds of a serve, the seconds over 8, and a first part that hardly begins with a serve')
check(d(dict(one, serve_end='near'), dict(two, serve_end='near')) == .5 and d(dict(one, serve_end='near', confidence_serve=.25), dict(part(119.0, 125.0, s=.5), serve_end='near'), (110.0, 119.0)) == 2.5, 'a serve in order; and all of them together')
for a, p, why in ((one, part(114.0, 119.0, s=1.4), 'the odds of a serve are 1.4'), (dict(one, confidence_serve=.1), two, 'the first part hardly begins with a serve'), (one, part(118.5, 124.0), 'the pause has 8.5 s'), (dict(one, serve_end='near'), dict(two, serve_end='near'), 'the serve is in order')): asked.clear(); check(len(join(a, p)) == 1 and len(asked) == 1, f'the ball is asked all the same: {why}')
asked.clear(); surely = part(114.0, 119.0, s=pr.DOUBT_MOST); check(join(one, surely) == [one, surely] and not asked, 'where a serve is clear nobody asks')
asked.clear(); check([len(join(one, part(114.0, 119.0, s=v))) for v in (1.9, 2.1)] == [1, 2] and len(asked) == 1, 'the ball was in play in a pause with a doubt of 1.9: it is asked; over 2 it is not')
asked.clear(); check(join(one, dict(two, cut_off=['start'])) == [one, dict(two, cut_off=['start'])] and len(join(dict(one, cut_off=['end']), two)) == 2 and not asked, 'nor where the film cuts a part at the pause')
asked.clear(); check(len(join(part(100.0, 103.0), part(107.0, 110.0))) == 2 and not asked and len(join(part(100.0, 103.0), part(107.0, 110.5))) == 1, 'nor where the join would make no long rally')
asked.clear(); r = join(part(100.0, 103.0), part(107.0, 110.0), part(114.0, 117.0)); check(spans(r) == [(100.0, 117.0)] and len(asked) == 2, f'but three short parts can be one long rally, and then each pause of it is asked: {spans(r)}')
asked.clear(); check(len(join(part(100.0, 103.0), part(107.0, 110.0), part(125.0, 128.0))) == 3 and not asked, 'a part that is far away does not make it long')
# a point with a first serve that is no part here (`late_starts`: 4.5 to 11 s before the serve): the ball is asked about all that the join would cover, up to the serve that counts
again = part(114.5, 127.0, first_serve_t=110.0); early_ = part(100.0, 107.0); asked.clear(); r = join(early_, again); check(asked == [(107.0, 114.5)] and spans(r) == [(100.0, 127.0)] and r[0]['joined_s'] == [[107.0, 114.5]] and 'first_serve_t' not in r[0], f'up to the serve, not to the first serve: {asked} {r}')
r, _ = pr.one_rally([early_, again], lambda a, b: (b <= 110.0, ''), 80.0); check(r == [early_, again], f'in play up to the first serve only: that joins nothing, for nobody saw the ball from there to the serve: {spans(r)}')
asked.clear(); check(join(part(100.0, 108.0), part(119.0, 128.0, first_serve_t=112.0)) == [part(100.0, 108.0), part(119.0, 128.0, first_serve_t=112.0)] and not asked, 'and 11 s are too long for a lob, though it is only 4 s to the first serve')
at = lambda q, end, side=None: dict(q, serve_end=end, **(dict(serve_side=side) if side else {})); asked.clear()
check(all(len(join(at(one, 'near', x), at(two, 'near', y))) == 1 for x, y in (('right', 'left'), ('left', 'right'), ('right', None), (None, 'left'), (None, None))) and len(asked) == 5, 'a serve in order no longer stops the question to the ball')
asked.clear()
check(all(len(join(p, q)) == 1 for p, q in ((at(one, 'near', 'left'), at(two, 'near', 'left')), (at(one, 'near', 'left'), at(two, 'far', 'right')), (one, at(two, 'near', 'left')), (at(one, 'near', 'left'), two))) and len(asked) == 4, 'a serve from the same side again, or of the other pair, is asked too')
check(all(pr.serves_next(at(one, 'near', x), at(two, 'near', y)) for x, y in (('right', 'left'), ('left', 'right'), ('right', None), (None, 'left'), (None, None))), 'serves_next: same pair, not same side')
check(not any(pr.serves_next(p, q) for p, q in ((at(one, 'near', 'left'), at(two, 'near', 'left')), (at(one, 'near', 'left'), at(two, 'far', 'right')), (one, at(two, 'near', 'left')), (at(one, 'near', 'left'), two))), 'serves_next is false when side repeats, end changes, or either end is unknown')
asked.clear(); check(len(join(one, two, most=18.9)) == 2 and not asked and len(join(one, two, most=19.0)) == 1, 'nor into a point that is longer than any: nobody asks')
three = part(122.0, 130.0, .2); r = join(part(60.0, 70.0), one, two, three, part(150.0, 160.0)); check(spans(r) == [(60.0, 70.0), (100.0, 130.0), (150.0, 160.0)] and r[1]['joined_s'] == [[110.0, 114.0], [119.0, 122.0]] and r[0] == part(60.0, 70.0) and r[2] == part(150.0, 160.0), f'two lobs in one rally, and the points beside it stay as they were: {spans(r)}')
check(pr.one_rally([], answer(), 80.0) == ([], dict(limit=None, asked=[], over_limit=[])) and join(one) == [one] and 'joined_s' not in one, 'no point, one point; what was given is not changed')
r = join(dict(one, cut_off=['start'], sound='none'), dict(two, cut_off=['end'], camera='nearest', confidence_whole=0.0))[0]; check(r['cut_off'] == ['start', 'end'] and r['sound'] == 'none' and r['camera'] == 'nearest' and r['confidence_whole'] == 0, 'what is said of one part holds for the rally')
r = join(one, dict(two, cut_off=['end'], sound='none'))[0]; check(r['cut_off'] == ['end'] and r['sound'] == 'none' and join(dict(one, cut_off=['start']), two)[0]['cut_off'] == ['start'], 'whichever part that is')
x = part(100.0, 110.0); y = part(114.0, 119.0); y['evidence'].update(play=5.0, play_low=-1.0, before=0.0, after=-4.0, gap_after=30.0, gap_before=4.0, serve_inside=.2, known=.4, end=1.5); e = join(x, y)[0]['evidence']
check(e == dict(play=3.0, play_low=-1.0, serve=0.0, before=-3.0, after=-4.0, length=19.0, gap_before=9.0, gap_after=30.0, serve_inside=.2, known=.8, end=1.5), f'the evidence: the start of the first, the end of the second, the play of both by their length, and the least sure moment: {e}')
tm = lambda a, b, whole=True, start=True, seen=None, **k: dict(pt(a, b, **k), times=dict(start_sure=start, end_sure=whole, whole=whole, seen_s=float(b - a if seen is None else seen)))
q = pr.reel([pt(100, 160), tm(200, 215, w=.5), tm(300, 340, False, seen=14), tm(400, 412), tm(500, 540, False, False, 0), tm(600, 640, False, False, seen=15)]); check([(k['serve_t'], k['proved']) for k in q] == [(200, 15.0), (300, 14.0), (600, 13.5), (400, 12.0), (100, 0.0), (500, 0.0)], f'where the ball was asked, the proved seconds make the order; what is not proved comes after it, by its score: {q}')
found = lambda p, a, b, sure=None: dict(p, found_s=[float(a), float(b)], found_sure_s=float(b - a if sure is None else sure))
q = pr.reel([pt(100, 116), pt(150, 162), found(tm(200, 212, False, False, seen=11, w=.9), 200, 212), found(tm(250, 270, False, False, seen=12), 250, 270), found(tm(300, 318, False, False, seen=11.6), 300, 318), found(tm(400, 411), 400, 411)])
check([(k['serve_t'], k['proved']) for k in q] == [(400, 11.0), (250, 10.8), (300, 0.0), (100, 0.0), (150, 0.0), (200, 0.0)], f'less than the least length is proved: it does not jump, and stays where its old score puts it: {[(k["serve_t"], k["proved"], k["score"]) for k in q]}')
q = pr.reel([pt(100, 114), found(tm(203, 215, False, seen=5), 200, 215, 11.0)]); check([(k['serve_t'], k['score']) for k in q] == [(100, 12.6), (203, 9.9)], f'the old score, and not that of the new times: {q}')
q = pr.reel([pt(100, 114), found(tm(205, 213, False, seen=8), 200, 213), found(tm(300, 309), 300, 313), found(tm(405, 413, False, start=False, seen=8), 400, 410)]); check([(k['serve_t'], k['length_s']) for k in q] == [(100, 14.0), (205, 8.0)], f'one sure end does not prove that a rally is short: it stays; seen whole and short, or found short: it is out: {q}'); check(len(pr.reel([found(tm(100, 112, False, seen=9), 100, 110)])) == 1, 'found too short, and longer by the ball: it is in')
check([pr.fits([pt(100, 130, w=.4)], 0), pr.fits([pt(100, 130, w=.5)], 0), pr.fits([pt(100, 112, w=.5)], 0), pr.fits([dict(pt(100, 130, w=.65), sound='none')], 0), pr.fits([pt(100, 110)], 0), pr.fits([dict(pt(100, 130, w=.2), cut_off=['end'])], 0), pr.fits([pt(100, 106), pt(110, 140, s=1.0)], 1), pr.fits([pt(100, 106), pt(110, 140, s=1.6)], 1), pr.fits([pt(100, 130, w=.7)], 0, sure=.9)] == [None, True, None, None, False, False, None, True, None], 'in the reel, only with a proof, or never')
door = lambda seen=25.4, start=True, **k: pr.reel([pt(50, 70), dict(tm(100, 130, False, start, seen=seen, w=.45), **k)]); check([(k['serve_t'], k['proved']) for k in door()] == [(100, 25.4), (50, 0.0)] and door()[0]['clip'][1] == 133.0 and len(door(10.5)) == 2, f'a sure serve, and as much play after it as a rally of the reel has: it is in with that length, whatever the odds of one rally are: {door()}')
check([len(q) for q in (door(10.4), door(7.0), door(start=False), door(warm_up=True), door(cut_off=['start']))] == [1] * 5, 'not with less play than that, such as a short point with a dead ball after it; not without its serve; never in the warm-up or cut by the film')
check(len(pr.reel([tm(100, 114, w=.1)])) == 1 and pr.reel([tm(100, 114, False, False, w=.1)]) == [] and pr.reel([tm(100, 110)]) == [] and pr.reel([dict(tm(100, 130), warm_up=True)]) == [], 'a rally that is seen whole needs no odds, but it must be long, and in the match')
check(len(pr.reel([pt(100, 106), tm(110, 140, s=1.0)])) == 1 and len(pr.reel([pt(100, 106), tm(110, 140, start=False, s=1.0)])) == 0, 'a weak serve just after a point is one when the ball shows it'); check(all('proved' not in k for k in pr.reel([pt(100, 130), pt(200, 230)])), 'nobody asked: no such number')
long = [part(100.0, 108.0), part(113.0, 119.0, .3)]; check(pr.reel(long) == [] and [c['serve_t'] for c in pr.reel(join(*long))] == [100.0], 'so a rally that was too short in two parts comes into the reel as one')

# ---- a limit on the pauses: the one that looks most like a lob first, then the longest rally
many = [part(100.0, 110.0), part(114.0, 119.0, .3), part(200.0, 205.0), part(209.0, 212.0, .3), part(300.0, 312.0), part(316.0, 324.0, .3), part(400.0, 406.0), part(410.0, 419.0, .3)]; gap = [(110.0, 114.0), (205.0, 209.0), (312.0, 316.0), (406.0, 410.0)]      # rallies of 19, 12, 24 and 19 s
def limited(limit, say=True, P=many): asked.clear(); return pr.one_rally(list(P), answer(say), 80.0, limit)
P, told = limited(None); check(asked == [gap[2], gap[0], gap[3], gap[1]] and len(P) == 4 and told == dict(limit=None, asked=[dict(from_s=a, to_s=b, joined=True, why='why') for a, b in gap], over_limit=[]), f'without a limit all are asked, the longest rally first, the earlier one of two that are the same; the answer has them by their time: {asked}')
P, told = limited(2); check(asked == [gap[2], gap[0]] and spans(P) == [(100.0, 119.0), (200.0, 205.0), (209.0, 212.0), (300.0, 324.0), (400.0, 406.0), (410.0, 419.0)] and P[1:3] == many[2:4], f'a limit of two: the two longest rallies, and the others stay two points as they were: {asked} {spans(P)}')
check(told == dict(limit=2, asked=[dict(from_s=a, to_s=b, joined=True, why='why') for a, b in (gap[0], gap[2])], over_limit=[dict(from_s=a, to_s=b, why='not asked: over the limit') for a, b in (gap[1], gap[3])]), f'and the answer names what was not asked: {told}')
P, told = limited(3, False); check(P == many and asked == [gap[2], gap[0], gap[3]] and [q['joined'] for q in told['asked']] == [False] * 3 and [q['from_s'] for q in told['over_limit']] == [205.0], 'a pause where the ball says no counts too: the limit is for the reads')
check(limited(0)[0] == many and not asked and limited(4)[1]['over_limit'] == [] and limited(9)[0] == limited(None)[0], 'no read at all, just enough, more than enough')
lobs = [one, two, three, part(300.0, 325.0), part(329.0, 331.0, .3)]; P, told = limited(2, P=lobs); check(asked == [(325.0, 329.0), (110.0, 114.0)] and [q['from_s'] for q in told['over_limit']] == [119.0], f'the second lob of a rally is a pause as any other, but its first part hardly begins with a serve: {asked}')
P, told = limited(3, P=lobs); check(spans(P) == [(100.0, 130.0), (300.0, 331.0)] and asked[2] == (119.0, 122.0) and told['over_limit'] == [], f'both are in one rally: {spans(P)}')
asked.clear(); P, told = pr.one_rally([part(100.0, 103.0), part(107.0, 112.0, .6), part(116.0, 126.0, .3)], answer(), 25.0); check(asked == [(103.0, 107.0), (112.0, 116.0)] and spans(P) == [(100.0, 112.0), (116.0, 126.0)] and [q['joined'] for q in told['asked']] == [True, False], f'all three would be longer than any rally: a pause counts as joined only when it is in a rally: {spans(P)} {told}')
asked.clear(); pr.one_rally([one, part(114.0, 119.0), part(123.0, 130.0), part(300.0, 312.0), part(316.0, 328.0)], answer(), 80.0); check(asked == [(110.0, 114.0), (119.0, 123.0), (312.0, 316.0)], f'by the length of all parts together: 30 s in three parts before 28 s in two: {asked}')
# a serve in order adds to the doubt: those pauses come later, the longest rally first in each group
prio = [at(part(100.0, 110.0), 'far', 'left'), at(part(114.0, 124.0, .3), 'far', 'right'),      # in order, 24 s
        at(part(200.0, 206.0), 'near', 'left'), at(part(210.0, 214.0, .3), 'near', 'left'),    # NOT in order, 14 s
        at(part(300.0, 315.0), 'far', 'right'), at(part(319.0, 330.0, .3), 'far', 'left'),     # in order, 30 s
        at(part(400.0, 408.0), 'near', 'right'), at(part(412.0, 418.0, .3), 'far', 'left')]    # NOT in order, 18 s
P, told = limited(None, P=prio); check(asked == [(408.0, 412.0), (206.0, 210.0), (315.0, 319.0), (110.0, 114.0)], f'pauses not in serve order are asked first, then in order, longest rally first in each group: {asked}')
P, told = limited(3, P=prio); check(asked == [(408.0, 412.0), (206.0, 210.0), (315.0, 319.0)] and [q['from_s'] for q in told['over_limit']] == [110.0], f'with a limit the longest in-order pause still gets asked once non-order pauses are done: {asked} {told}')

# the parts that were taken for a first serve that did not count (`dropped`): a guess by where the players stand, and the ball is asked before it hides the middle of a rally
hid = part(100.0, 104.0); after = dict(part(109.0, 124.0), first_serve_t=100.0); alone = part(60.0, 70.0); one_ = lambda P, dropped, say=True, **k: (asked.clear(), pr.one_rally(list(P), answer(say), 80.0, dropped=dropped, **k))[1]
P, told = one_([alone, after], [hid]); check(asked == [(104.0, 109.0)] and spans(P) == [(60.0, 70.0), (100.0, 124.0)] and P[1]['joined_s'] == [[104.0, 109.0]] and not {'fault', 'of_fault', 'first_serve_t'} & set(P[1]) and P[0] == alone, f'in play from the one to the other: it was no first serve, but the begin of the rally: {P}')
P, told = one_([alone, after], [hid], False); check(P == [alone, after] and [q['joined'] for q in told['asked']] == [False], f'the ball says no: it stays the first serve that did not count, and the list is as it was: {P}')
last = part(200.0, 212.0); P, _ = one_([alone, after, last], [hid], False); check(P == [alone, after, last], f'and only the next point has it before it: {P}')
P, told = one_([alone, after], [hid], limit=0); check(P == [alone, after] and not asked and told['over_limit'][0]['from_s'] == 104.0, f'and so it is when nobody asks: {P}')
mid = part(114.0, 117.0); end_ = dict(part(121.0, 133.0), first_serve_t=114.0); P, _ = one_([one, end_], [mid]); check(spans(P) == [(100.0, 133.0)] and 'fault' not in P[0] and asked == [(117.0, 121.0), (110.0, 114.0)][::-1], f'the middle of a rally that was hidden: {spans(P)} {asked}')
P, _ = pr.one_rally([one, end_], lambda a, b: (a == 110.0, ''), 80.0, dropped=[mid]); check(spans(P) == [(100.0, 117.0), (121.0, 133.0)] and 'first_serve_t' not in P[1] and 'of_fault' not in P[1], f'a part that belongs to the rally before it was no first serve of the next one: {P}')
# a first serve that did not count says its time to its own point only
lost = part(100.0, 103.0); no = lambda a, b: (False, ''); far_ = part(200.0, 215.0)
check(pr.one_rally([far_], no, 80.0, dropped=[lost])[0] == [far_] and pr.one_rally([dict(far_, first_serve_t=194.0)], no, 80.0, dropped=[lost])[0] == [dict(far_, first_serve_t=194.0)], 'its own point is not here (no picture shows most of it): the next point gets no time from it, and keeps its own')
two_ = [part(193.0, 194.5), part(196.0, 198.0)]; own_ = dict(far_, first_serve_t=193.0); check(pr.one_rally([own_], no, 80.0, dropped=[lost, *two_])[0] == [own_], 'two first serves of one point, and an older one of nobody: the first of the two')
P = pr.one_rally([part(180.0, 190.0), own_], lambda a, b: (a == 190.0, ''), 80.0, dropped=two_)[0]; check(spans(P) == [(180.0, 194.5), (200.0, 215.0)] and P[1]['first_serve_t'] == 196.0 and 'of_fault' not in P[0], f'the first of the two belongs to the rally before: then it is the second: {P}')
P = pr.one_rally([dict(part(203.0, 215.0), first_serve_t=191.0)], lambda a, b: (a == 199.0, ''), 80.0, dropped=[part(191.0, 192.5), part(196.0, 199.0)])[0]
check(spans(P) == [(196.0, 215.0)] and P[0]['first_serve_t'] == 191.0 and not {'fault', 'of_fault'} & set(P[0]), f'the second of the two is the begin of the rally: the first one is its first serve: {P}')
groups = [part(191.0, 192.5), part(196.0, 199.0), part(291.0, 292.5), part(296.0, 299.0)]; owners = [dict(part(203.0, 215.0), first_serve_t=191.0), dict(part(303.0, 315.0), first_serve_t=291.0)]; P = pr.one_rally(owners, lambda a, b: (a in (199.0, 299.0), ''), 80.0, dropped=groups)[0]
check([(p['serve_t'], p['first_serve_t']) for p in P] == [(196.0, 191.0), (296.0, 291.0)], f'two such points: each has its own first serve: {P}')
P = pr.one_rally([owners[0], part(256.0, 270.0)], lambda a, b: (a == 252.0, ''), 80.0, dropped=[*groups[:2], part(250.0, 252.0)])[0]; check(P[0] == owners[0] and spans(P)[1] == (250.0, 270.0) and 'first_serve_t' not in P[1], f'a part of nobody that begins a rally gets no time from the point before it: {P}')
# a chain that cannot come into the reel is not asked: REEL_OF rallies are sure and longer already
big = [part(1000.0 + 50 * k, 1021.0 + 50 * k) for k in range(pr.REEL_OF)]; asked.clear(); check(len(join(one, two, *big)) == 2 + pr.REEL_OF and not asked, 'a rally of 19 s, and eight sure ones of 20 s: it cannot come into the reel')
check(len(join(one, two, *big[1:])) == pr.REEL_OF and len(asked) == 1 and len(join(one, part(114.0, 120.0, .3), *big)) == 1 + pr.REEL_OF, 'seven are not enough to say so, and a chain that is as long as the eighth is asked')
asked.clear(); check(all(len(join(one, two, *big[1:], dict(big[0], **k))) == pr.REEL_OF + 1 - 0 for k in (dict(confidence_whole=.3), dict(cut_off=['end']), dict(sure_s=10.0))) and len(asked) == 3, 'nor when one of the eight is not sure, is cut by the film, or is surely long for 10 s only')
asked.clear(); check(len(pr.one_rally([one, two, *big[1:]], answer(), 80.0, dropped=[big[0]])[0]) == pr.REEL_OF and asked == [(110.0, 114.0)], 'a first serve that did not count is no rally of the reel')
asked.clear(); check(len(join(one, two, *({k: v for k, v in p.items() if k != 'sure_s'} for p in big))) == 2 + pr.REEL_OF and not asked, 'a point that does not say how long it surely is counts by its whole length')
P, _ = pr.one_rally([one, end_], lambda a, b: (a == 117.0, ''), 80.0, dropped=[mid]); check(spans(P) == [(100.0, 110.0), (114.0, 133.0)] and 'fault' not in P[1], f'or it is where the next one begins: {P}')
two_ = [part(100.0, 103.0), part(107.0, 109.0)]; P, _ = pr.one_rally([dict(part(113.0, 125.0), first_serve_t=100.0)], lambda a, b: (a == 109.0, ''), 80.0, dropped=two_); check(spans(P) == [(107.0, 125.0)] and P[0]['first_serve_t'] == 100.0, f'the first serve before it keeps its time: {P}')

P, _ = pr.one_rally([dict(part(113.0, 125.0), first_serve_t=100.0)], lambda a, b: (False, ''), 80.0, dropped=two_); check(P == [dict(part(113.0, 125.0), first_serve_t=100.0)], f'two such serves before a point: the first one says the time, as before: {P}')

# many pauses side by side: the same answer, whatever comes first
class Many:
    def many(self, pauses, done): self.pauses = pauses; [done(k, (pauses[k][0] != 110.0, 'why')) for k in reversed(range(len(pauses)))]
m = Many(); so_far = []; q = pr.one_rally(list(many), m, 80.0, 3, lambda P, about: so_far.append(about)); check(m.pauses == [gap[2], gap[0], gap[3]] and q == pr.one_rally(list(many), lambda a, b: (a != 110.0, 'why'), 80.0, 3) and [len(a['asked']) for a in so_far] == [1, 2] and [a['from_s'] for a in so_far[1]['asked']] == [110.0, 406.0], f'all at once, and told as they come: {so_far}')
m = Many(); pr.one_rally([one], m, 80.0); check(not hasattr(m, 'pauses'), 'nothing to ask: no process at all')

# somebody can stop the tool in any read: what is known so far is told after each answer but the last
so_far = []; asked.clear(); ends = pr.one_rally(list(many), lambda a, b: asked.append((a, b)) or (a != 110.0, 'why'), 80.0, 3, lambda P, about: so_far.append((len(asked), spans(P), about)))
check([k for k, _, _ in so_far] == [1, 2] and [len(P) for _, P, _ in so_far] == [7, 7] and (300.0, 324.0) in so_far[0][1] and so_far[0][2] == dict(limit=3, asked=[dict(from_s=312.0, to_s=316.0, joined=True, why='why')], over_limit=[]) and [q['joined'] for q in so_far[1][2]['asked']] == [False, True], f'the join that is proved is there before the next pause is read: {so_far}')
check(len(ends[0]) == 6 and ends == pr.one_rally(list(many), lambda a, b: (a != 110.0, 'why'), 80.0, 3), 'and it changes nothing at the end'); so_far.clear(); pr.one_rally([one, two], answer(), 80.0, None, lambda *a: so_far.append(a)); check(not so_far, 'one pause: the answer at the end is soon there')

print(f'ok {N} checks')
