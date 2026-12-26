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
def games(t, n, each=5, **k):
    """n games by the rules: the same end serves again after an odd game (a change of ends, 70 s), the other end after an even one."""
    out, end = [], 'near'
    for g in range(n):
        out += [dict(pt(t + 25 * i, t + 25 * i + 10, **k), serve_end=end, serve_side=('right', 'left')[i % 2]) for i in range(each)]; t += 25 * each + (45 if g % 2 == 0 else 15); end = end if g % 2 == 0 else ('far' if end == 'near' else 'near')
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
clear = [dict(p, **e) for p, e in zip(knock, [dict(serve_end=e, serve_side='left') for e in ('near', 'far') * 10])]; r = start(clear + games(600.0, 14)); check(r == dict(cut=600.0, start_sure=True, why=None), f'a knock-up without order to its last rally, and then games: {r}')
r = start(mess + game); check(r['why'] == 'may_begin_earlier', f'the last rallies before the start fit one server, and a rest follows them: they may be a game: {r}')
r = start(clear + games(600.0, 1) + [dict(p, serve_t=p['serve_t'] + 250, end_t=p['end_t'] + 250) for p in clear[:8]] + games(1010.0, 12)); check(not r['start_sure'] and r['cut'] <= 1010, f'practice points in order, more knock-up, and then the match: {r}')
check([start(v)['start_sure'] for v in FILMS.values()] == [True, False, True, False], f'on the four films: {[start(v) for v in FILMS.values()]}')
same = [('near', 'right', 0.0), (None, None, 0.0), ('near', 'left', 0.0), ('far', 'right', 0.0)]; check(pr.one_game(same, [0, 10, 15, 15], 0, 2) and not pr.one_game(same, [0, 10, 15, 15], 0, 3) and not pr.one_game(same, [0, 10, 50, 15], 0, 2) and pr.one_game(same, [99, 10, 15, 15], 0, 1), 'one end and no rest: one game. Another end, or a rest in which the ends can change: perhaps two')
q = {s: warm(clear + [dict(pt(560, 570, s=s), serve_end='near', serve_side='left')] + games(600.0, 14)) for s in (-1.25, -1.75)}; check(q == {-1.25: 560.0, -1.75: 600.0}, f'a rally before the first game that is nearly as good a start stays, one that is a little worse goes (NEARLY): {q}')
late = clear + games(600.0, 14); near = [i for i, p in enumerate(late) if p['serve_t'] >= 600][:3]; r = start([dict(p, evidence=dict(p['evidence'], serve=-9.0)) if i in near else p for i, p in enumerate(late)]); check(r == dict(cut=600.0, start_sure=True, why=None), f'three weak points at the start of the first game: which of them is the first moves no number: {r}')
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

print(f'ok {N} checks')
