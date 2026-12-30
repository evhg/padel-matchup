"""Tests of ball_joins.py with made-up balls: no real film, no network.

usage: python3 -I test_ball_joins.py        (the rules of play: any python3; the read of a film: numpy, OpenCV and ffmpeg, else those checks are left out and the last line says so)
"""
import os, shutil, subprocess, sys, tempfile, time, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ball_joins as bj

N = 0; NEAR, FAR = 4.0, 16.0


def check(cond, what):
    global N
    assert cond, what
    N += 1


def seen(touches, frames=None, held=(), bridged=(), conf=0.9, frame_conf=0.9):
    """What ball_exact.run_span gives: touches as 'Rn 9.5' (R racket, F floor, G glass, W fence; n near half, f far half; film seconds; 'Rn 9.5 2.4': at that height, else 1 m; 'Rn 9.5 1 .3': the ball comes that slowly over
    the court, else 6 m/s) or (t, kind, x, y[, conf[, err_m]]). frames: when the ball was seen; without it 10 times a second from 6 to 18 s."""
    say = dict(R='racket', F='floor', G='glass', W='fence'); C = []
    for q in touches:
        if isinstance(q, tuple): C.append(dict(t=float(q[0]), kind=q[1], P=[float(q[2]), float(q[3]), 0.0], conf=q[4] if len(q) > 4 else conf, **(dict(err_m=q[5]) if len(q) > 5 else {}))); continue
        k, t, *more = q.split(); C.append(dict(t=float(t), kind=say[k[0]], P=[5.0, NEAR if k[1] == 'n' else FAR, float(more[0]) if more else 1.0 if k[0] == 'R' else 0.0], conf=conf, v_in=[0.0, float(more[1]) if len(more) > 1 else 6.0, -2.0]))
    F = [dict(t=float(t), how='held' if t in held else 'bridged' if t in bridged else 'seen', conf=0.5 if t in held else frame_conf) for t in (frames if frames is not None else ALL)]
    return dict(frames=F, contacts=C)


ALL = [round(6 + .1 * i, 1) for i in range(121)]

# ---- how `window` makes a film smaller
less_ = lambda w, h, r: bj.smaller(dict(width=w, height=h, avg_frame_rate=r)); check(less_(1920, 1080, '30000/1001') == less_(1080, 1920, '24/1') == less_(1280, 720, '0/0') == '' and less_(1920, 1080, '60/1') == "select='not(mod(n\\,2))'," and less_(1280, 720, '120/1').startswith("select='not(mod(n\\,4))',") and less_(3840, 2160, '30/1') == less_(2160, 3840, '30/1') == "scale='trunc(iw*0.500000/2)*2':'trunc(ih*0.500000/2)*2':flags=area," and less_(3840, 2160, '60/1').count(',') == 3, f"no more than 1920 px and about 30 pictures a second, whichever side is long: {less_(3840, 2160, '60/1')}")

# ---- is the ball in play from 10 to 14 s?
said = lambda *a, **k: bj.in_play(seen(*a, **k), 10.0, 14.0); yes = lambda *a, **k: said(*a, **k)[0] is True; no = lambda why, *a, **k: said(*a, **k)[0] is False and why in said(*a, **k)[1]
LOB = ['Rn 9.5', 'Ff 12', 'Gf 12.4', 'Rf 13', 'Fn 14.5', 'Rn 15.2']
check(yes(LOB) and said(LOB)[1] == 'in play', f'a high lob that is let off the glass and hit back: {said(LOB)}')
check(yes(['Rn 9.5', 'Rf 12', 'Rn 13.4', 'Rf 14.4']), 'a ball that never touches the floor'); check(yes(['Fn 9', 'Ff 12', 'Rf 13', 'Fn 14.5', 'Rn 15']), 'a hit that was not seen is no fault: the ball came over the net')
check(no('a bounce and then a bounce on the same half', ['Rn 9.5', 'Ff 11', 'Ff 12', *LOB[3:]]) and no('a bounce and then a bounce', ['Rf 9.5', 'Fn 11', 'Fn 12', 'Rn 13', 'Ff 14.5', 'Rf 15']), 'two bounces on one half: the point is over, on both sides of the net')
check(no('a bounce and then a bounce', ['Rn 8.2', 'Ff 8.6', 'Ff 9', *LOB[3:]]) and yes(['Rn 7.2', 'Ff 7.8', 'Ff 8.4', *LOB]), 'also when they came just before the pause; what was 1.6 s before it does not count')
check(yes([*LOB, 'Ff 16', 'Ff 16.6']) and no('a bounce and then a bounce', [*LOB[:4], 'Fn 14.4', 'Fn 14.9', 'Rn 15.5']), 'and just after it: later the rally may truly be over')
check(no('a bounce and then a bounce', ['Rn 9.5', 'Ff 11', 'Gf 11.5', 'Ff 12', *LOB[3:]]), 'the glass between two bounces saves nobody')
check(no('a hit and then a bounce on the same half', ['Rf 10.5', 'Ff 11.5', 'Rn 13', 'Ff 14.5']), 'a hit into the own court'); check(no('a hit and then a hit on the same half', ['Ff 9.5', 'Rn 10.5', 'Rn 11.5', 'Ff 13']), 'two hits on one half: somebody plays with the ball')
check(no('a bounce and then a bounce', ['Rn 9.5', 'Ff 11', (12.0, 'floor', 5.0, FAR, .3), *LOB[3:]]) and no('a hit and then a bounce on the same half', [*LOB[:3], (12.6, 'racket', 5.0, FAR, .2), (12.9, 'floor', 5.0, FAR, .2), *LOB[3:]]), 'a touch that is not sure proves no play, but it shows a fault')
check(yes(['Fn 9.5', 'Ff 11', 'Rf 12', 'Fn 14.4', 'Rn 15']) and yes(['Ff 9.5', 'Fn 11', 'Rn 12', 'Ff 14.4', 'Rf 15']), 'a bounce and then a hit on the same half is how the game goes')
twice = 'a bounce and then a bounce on the same half at 12.0 s'; check(no(twice, ['Rn 9.5', 'Ff 11', 'Ff 12', *LOB[3:]]) and no(twice, ['Fn 14.5', 'Rf 13', 'Ff 12', 'Rn 9.5', 'Ff 11']), 'it says when, and the order of the list does not matter')
check(no('nobody hits it', ['Rn 9.5', 'Ff 12', 'Fn 13']) and no('nobody hits it', []), 'nobody hits it back in the pause: a ball that only flies out, or rolls')
check(no('nobody hits it', ['Rn 9.9', 'Ff 12', 'Rf 14.1', 'Fn 15', 'Rn 15.5']) and no('nobody hits it', ['Ff 9.5', 'Rn 10.0', 'Ff 12', 'Fn 15', 'Rn 15.5']) and no('nobody hits it', ['Rn 9.5', 'Ff 12', 'Rf 13.5', 'Fn 14.5', 'Rn 15'])
      and yes(['Ff 9.5', 'Rn 10.01', 'Ff 12', 'Rf 13', 'Fn 14.5']) and yes(['Rn 9.5', 'Ff 12', 'Rf 13.49', 'Fn 14.5', 'Rn 15']), 'the hit must be cleanly inside (a, b - 0.5): a serve at b does not count')
check(yes(['Rn 9.5', 'Ff 12', 'Rf 13.9 2.4', 'Fn 14.6', 'Rn 15']) and yes(['Rn 9.5', 'Ff 12', 'Rf 13.9 1.5', 'Fn 14.6', 'Rn 15']) and no('nobody hits it', ['Rn 9.5', 'Ff 12', 'Rf 13.9 1.4', 'Fn 14.6', 'Rn 15']) and no('nobody hits it', ['Rn 9.5', 'Ff 12', 'Rf 14.0 2.4', 'Fn 14.6', 'Rn 15']), 'but nobody serves over his head: a hit from 1.5 m up counts to the end of the pause')
at = lambda *gone: [t for t in ALL if not any(a < t < b for a, b in gone)]
check(yes(LOB, at((10.55, 12.45))) and no('not seen for 2.2 s', LOB, at((10.55, 12.65))), 'the ball may leave the picture under a lob, but not for long')
check(no('not seen', LOB, at((5, 12.05))) and no('not seen', LOB, at((11.95, 19))) and yes(LOB, at((5, 11.95))) and yes(LOB, at((12.05, 19))), 'the start and the end of the pause count as its limits'); check(no('not seen for 4.0 s', LOB, []), 'a ball that nobody saw'); check(yes(LOB, at((5, 10), (14, 19))), 'what is not seen outside of the pause does not matter')
check(no('in a hand', LOB, held=(11.0,)) and no('in a hand', LOB, held=(10.0,)) and no('in a hand', LOB, held=(14.0,)) and no('in a hand', LOB, held=(9.5,)) and no('in a hand', LOB, held=(14.5,)), 'a ball in a hand in the pause, or within 0.5 s of its ends')
check(yes(LOB, held=(9.4, 14.6)), 'a ball in a hand well before or after the pause is no fault')

back = lambda t, z='2.1', y=-5.0, conf=.9: dict(t=t, kind='racket', P=[5.0, NEAR, 2.1], conf=conf, v_in=[1.0, y, -6.0]); LOST = lambda q: bj.in_play(dict(frames=seen([])['frames'], contacts=[*seen(['Ff 6.8', 'Rf 7.8', 'Fn 8.6', 'Rn 9.2'])['contacts'], q, *seen(['Ff 12', 'Rf 13.0', 'Fn 14.3', 'Rn 15'])['contacts']]), 10.0, 14.0)
check(LOST(back(11.0)) == (True, 'in play') and LOST(back(10.81))[0] and 'a hit and then a hit' in LOST(back(10.7))[1] and 'a hit and then a hit' in LOST(back(11.0, y=-1.9))[1] and 'a hit and then a hit' in LOST(back(11.0, y=5.0))[1] and 'a hit and then a hit' in LOST(back(11.0, conf=.4))[1] and 'a hit and then a bounce' in LOST(dict(back(11.0), kind='floor'))[1], f'the hit that sent the ball back was not seen: the next one meets a ball that comes over the net, not too soon: {LOST(back(11.0))}')

# ---- one dead ball: the last shot of the point, a tap back over the net, and what comes after it
tap = lambda *more: ['Rn 9.1', 'Ff 10.1', 'Rf 11.4', 'Fn 12.6', *more]
check(no('one-way ball', tap()) and no('one-way ball', ['Rn 9.1', 'Gf 10.1', 'Ff 10.5', 'Rf 11.4', 'Fn 12.6']) and no('one-way ball', ['Rn 9.1', 'Gf 10.1', 'Rf 11.0', 'Fn 12.2']) and no('one-way ball', ['Fn 8.7', 'Rn 9.1', 'Ff 9.8', 'Rf 10.5', 'Fn 11.7']), 'the second bounce was not seen, a shot onto the glass, a let: the loser sends the ball back, and it is over')
check(no('one-way ball', ['Rf 8.6', 'Fn 9.6', 'Rn 10.9', 'Ff 12.3']) and no('one-way ball', ['Rn 9.5', 'Ff 10.8', 'Rf 11.4', 'Fn 12.6']), 'the same from the near half')
check(no('nothing touches it after the pause', tap('Rn 13.1', 'Ff 13.9')) and yes(tap('Rn 13.1', 'Ff 14.1')), 'both sides send it to and fro, and then it is gone: the ball of a rally touches something after the pause')
check(no('nothing touches it after the pause', tap('Rn 13.1', (14.1, 'floor', 5.0, FAR, .4))) and no('nothing touches it after the pause', tap('Rn 13.1', (14.1, 'floor', 5.0, 23.0))), 'something sure, on this court'); check(yes(tap('Rn 13.1', 'Ff 14.0')), 'the end of the pause is after it')
check(no('nothing touches it for 3.3 s', ['Rn 9.5', 'Ff 12.8', *LOB[3:]]) and yes(['Rn 9.5', 'Ff 12.7', *LOB[3:]]), 'no ball flies for more than 3.2 s from a hit to the floor')
check(no('nothing touches it for 4.3 s', ['Rn 8.9', 'Rf 13.2', *LOB[4:]]) and yes(['Rn 8.9', 'Rf 13.1', *LOB[4:]]), 'from hit to hit a second more: the bounce may be missing')
check(no('nothing touches it for 2.6 s', ['Rn 8.9', 'Ff 10.4', 'Rf 13.0', *LOB[4:]]) and yes(['Rn 8.9', 'Ff 10.5', 'Rf 13.0', *LOB[4:]]), 'after a bounce it is hit within 2.5 s, or it is dead')
check(no('nothing touches it for 4.3 s', ['Rf 9.0', 'Fn 10', 'Rn 10.5', 'Ff 11.3', 'Fn 15.6']) and yes(['Rf 9.0', 'Fn 10', 'Rn 10.5', 'Ff 11.3', 'Fn 15.5']), 'over the net after a bounce: a hit is missing, so a second more too')
check(yes(['Rf 5', *LOB]) and yes([*LOB, 'Ff 19.8']), 'times that lie wholly before or after the pause do not count')

check(no('one-way ball', ['Rn 9.5', 'Ff 12', 'Rf 13.2', 'Fn 14.8', 'Fn 15.6']) and yes(['Rn 9.5', 'Ff 12', 'Rf 13.2', 'Fn 14.8', 'Rn 15.6']), 'a second bounce well after the pause is no return either')

# ---- a serve in the pause or after it: the second part is a new point
check(no('a serve at 12.4 s', ['Rn 9.0', 'Ff 9.9', 'Fn 12', 'Rn 12.4 .9 .4', 'Ff 13.2', 'Rf 13.8', 'Fn 15']) and yes(['Rn 9.0', 'Ff 9.9', 'Fn 12', 'Rn 12.4 .9 6', 'Ff 13.2', 'Rf 14', 'Fn 15']), 'the ball drops, comes up and is hit low: a serve. In a rally it comes in over the net')
check(no('a serve at 16.5 s', [*LOB[:4], 'Fn 16', 'Rn 16.5 .9 .4']) and yes([*LOB[:4], 'Fn 16', 'Rn 16.5 .9 6']), 'after the pause too')
slow = lambda q: bj.a_serve(dict(kind='floor', P=[5.0, 1.0, 0.0]), dict(dict(kind='racket', P=[5.0, 1.2, 1.0], v_in=[.5, .5, 1.0]), **q))
check(slow({}) and slow(dict(P=[5.0, 1.2, 1.49])) and not slow(dict(P=[5.0, 1.2, 1.5])) and not slow(dict(P=[5.0, 11.0, 1.0])) and not slow(dict(kind='glass')) and not slow(dict(v_in=None)) and slow(dict(v_in=[0.9, 1.19, -9.0])) and not slow(dict(v_in=[0.9, 1.21, 0.0])), 'the mark of a serve: on the half of the bounce, under 1.5 m, and less than 1.5 m/s over the court')
lob = lambda v: bj.a_serve(dict(kind='floor', P=[5.0, 1.0, 0.0], v_in=[.5, .5, v]), dict(kind='racket', P=[5.0, 1.2, 1.0], v_in=[.5, .5, 1.0])); check(lob(-6.9) and not lob(-7.0) and lob(-3.0), 'a ball that comes down faster than from 2.5 m was not dropped by the server: a lob that comes off the floor hardly moves over the court either')
# ---- a high lob over the near pair: it comes down deep and is hit after its bounce, low, from behind the service line. That is no serve
c_ = lambda t, k, y, v, z=0.0, **q: dict(dict(t=float(t), kind=k, P=[5.0, float(y), z], conf=.9, v_in=v, u=0.0, v=0.0), **q); deep = c_(13.0, 'floor', 1.5, [0, -4.5, -6.5]); low = c_(13.5, 'racket', 1.2, [0, .9, 1.0], .9); far_ = c_(10.4, 'racket', 16, [0, 6, -2], 1.0)
across = lambda m, d=6.0: m / bj.BALL * d      # m across the picture in pixels, where the ball is d pixels wide
fly = lambda t0, t1, m0, m1, d=6.0, **k: [dict(dict(t=t0 + i / 30, how='coarse', conf=.9, d=d, u=across(m0 + (m1 - m0) * i / 30 / (t1 - t0), d), v=0.0), **k) for i in range(int(round((t1 - t0) * 30)) + 1)]
rest_ = lambda t0=12.0, t1=14.0, **k: fly(t0, t1, .1, .1, **k)
over_ = [*seen(['Rn 8.4', 'Ff 9.6'])['contacts'], far_, deep, low, *seen(['Ff 14.6', 'Rf 15.3', 'Fn 16.2'])['contacts']]; at_ = lambda C, F=None: bj.in_play(dict(frames=F or seen([])['frames'], contacts=C), 10.0, 14.0)
check(bj.a_serve(deep, low) and at_(over_) == (True, 'in play'), f'the lob of a rally that has all marks of a serve but one: its bounce moves to the back glass: {at_(over_)}')
drop_ = dict(deep, v_in=[0, .4, -5.0]); check(at_([drop_ if c is deep else c for c in over_]) == (False, 'a serve at 13.5 s'), 'the same with a ball that falls straight down: a serve')
none = dict(frames=[]); vague = lambda **k: dict(deep, err_m=[.1, .2, .01], **k); check([bj.flew_in(none, None, q) for q in (dict(deep, err_m=[.1, .1, 0]), vague(), deep, dict(deep, err_m=[.1, .1, 0], v_in=[0, -1.9, -5]), dict(deep, err_m=[.1, .1, 0], v_in=None), dict(deep, err_m=[.1, .1, 0], v_in=[0, 4.5, -5]), dict(deep, err_m=[.1, .1, 0], P=[5, 18, 0], v_in=[0, 4.5, -5]))] == [True, False, False, False, False, False, True], 'to the back glass, and its place is well known: else its speed is not')
check([bj.flew_in(none, p, vague()) for p in (far_, dict(far_, t=9.7), dict(far_, kind='floor'), dict(far_, P=[5, 3, 1]), dict(far_, conf=.4))] == [True, False, False, False, False] and not bj.flew_in(none, far_, drop_), 'or a hit of the other half came before it, in the time of a flight')
came = lambda m, b=vague(), **k: bj.flew_in(dict(frames=[*fly(12.0, 13.0, m, 0.0, **k), *rest_(13.03, 13.5, **k)]), None, b)
check([came(4.8), came(3.5), came(4.8, dict(drop_)), came(12.0, dict(drop_)), came(12.0, dict(drop_), how='held'), came(12.0, dict(drop_), conf=.4), came(12.0, dict(drop_), d=3.0)] == [True, False, False, True, False, False, True], 'or it was seen in flight, away from there: 4 m when only that says so; in balls, so at any size of the picture')
fl = lambda F, since=2.0, far=1.0: bj.flying(dict(frames=[*F, *rest_(13.03, 13.3)]), dict(deep), since, far)
check([fl(fly(12, 13, 5, 0)), fl(fly(12, 13, 5, 0), .5), fl(fly(12, 13, 5, 0), 2.0, 4.0), fl(fly(12, 13, 2.9, 0)), fl(fly(12, 13, 3, 3)), fl([*fly(12, 12.5, 4, 4), *fly(12.53, 13, 0, 0)]), fl([q for i, q in enumerate(fly(12, 13, 5, 0)) if i % 8 == 0])] == [9, 4, 3, 0, 0, 0, 0], f'tenths of a second in flight and away: not a ball that rolls or lies, nor the step from one ball to another, nor what was seen now and then')
check(bj.flying(none, deep, 2, 1) == 0 and fl([dict(q, d=None) if False else {k: v for k, v in q.items() if k != 'd'} for q in fly(12, 13, 5, 0)]) == 0 and bj.flying(dict(frames=fly(12, 13, 5, 0)), dict(t=13.0), 2, 1) == 0, 'without the size or the place of the ball nobody can say')
check(fl([dict(t=12 + i / 120, how='coarse', conf=.9, d=6.0, u=across(3 + .06 * (i % 2)), v=0.0) for i in range(120)]) == 0 and bj.flying(dict(frames=fly(12, 12.6, 5, 2)), dict(deep), 2, 1) == 0, 'a place that shakes from picture to picture is no flight; and no size right at the touch, no metres')

check(not bj.a_serve(None, dict(kind='racket', P=[5.0, 1.2, 1.0], v_in=[0, 0, 0])) and not bj.a_serve(dict(kind='glass', P=[5.0, 1.0, 1.0]), dict(kind='racket', P=[5.0, 1.2, 1.0], v_in=[0, 0, 0])), 'without a bounce before it nobody can say'); check(yes(['Fn 8.3', 'Rn 8.7 1 .3', 'Ff 9.6', 'Rf 10.4', 'Fn 11.5', 'Rn 12.4', 'Ff 14.2', 'Rf 14.8']), 'the serve that began this rally, before the pause, is none')

# ---- planted cases from two reviews: between-points events, sparse/bridged/low-conf, court bounds, fence on the fly, net-straddling bounces
check(no('one-way ball', ['Fn 10.5', 'Rn 11.0', 'Ff 12.5']) and no('in a hand', ['Fn 10.5', 'Rn 11.0', 'Ff 12.5'], held=(14.3,)), '1a: dead ball knocked over the net to the server')
check(no('one-way ball', ['Fn 10.5', 'Rn 11.0', 'Ff 12.0', 'Rf 12.5']), '1b: dead ball hit softly to server who taps it without returning play')
check(no('in a hand', LOB, held=(12.2,)) and no('in a hand', LOB, held=(14.4,)), '1c: soft lob caught in a hand in or right after the pause')
check(no('one-way ball', ['Fn 11.5', 'Rn 12.0', 'Ff 13.2']) and no('nobody hits it', ['Ff 9.5', 'Fn 13.2', 'Rn 13.7', 'Ff 14.8']), '1d/1e: drop bounce and serve inside the pause or near its end')
check(no('one-way ball', ['Fn 11.0', 'Rn 11.5']), '2d: one floor bounce and one racket tap up')
b1c = seen([(0.58, 'floor', 4.6, 4.3), (1.20, 'racket', 4.6, 4.5), (2.56, 'floor', 5.0, 11.9)], frames=[0.3 + i * (3.8 / 85) for i in range(86)])
b3b = seen([(2.27, 'floor', 4.0, 4.2), (2.65, 'racket', 3.9, 4.6), (3.57, 'floor', 4.6, 13.4)], frames=[1.3 + i * (2.6 / 81) for i in range(82)])
check(bj.in_play(b1c, 1.0, 4.2) == (False, 'one-way ball') and bj.in_play(b3b, 0.5, 3.6) == (False, 'one-way ball'), f'B1c and B3b (real-reader contacts): {bj.in_play(b1c, 1.0, 4.2)} {bj.in_play(b3b, 0.5, 3.6)}')
court = lambda x0, y0, x1, y1, **k: [(9.5, 'racket', x0, y0), (12.0, 'floor', x1, y1), (13.0, 'racket', x1, y1, *k.get('far', ())), (14.5, 'floor', x0, y0), (15.0, 'racket', x0, y0)]
check(no('nobody hits it', court(-2.0, 4.0, -2.0, 16.0)) and no('nobody hits it', court(11.2, 4.0, 11.2, 16.0)) and no('nobody hits it', court(5.0, 4.0, 5.0, 20.5)) and no('nobody hits it', court(5.0, 16.0, 5.0, -0.5)) and yes(court(0.0, 0.0, 10.0, 20.0)) and yes(court(-.3, -.3, 10.3, 20.3)), '6: next-court or out-of-bounds contacts do not prove play; court walls included, and 0.3 m')
check(yes(court(5.0, 4.0, 5.0, 21.9, far=(.9, (.1, 1.95, .1)))) and no('nobody hits it', court(5.0, 4.0, 5.0, 21.9, far=(.9, (.1, 1.85, .1)))) and no('nobody hits it', court(5.0, 4.0, 5.0, 22.1, far=(.9, (.1, 5.0, .1)))) and no('nobody hits it', court(5.0, 4.0, 11.0, 16.0, far=(.9, (.1, 1.95, .1)))) and yes(court(5.0, 4.0, 11.0, 16.0, far=(.9, (1.1, .1, .1)))), 'a far hit that is read behind the glass, by no more than the error that the reader gives for that direction, and 2 m at most')
check(no('one-way ball', [(9.5, 'racket', -1.0, 4.0), (12.0, 'floor', 5.0, 16.0), (13.0, 'racket', 5.0, 16.0), (14.5, 'floor', 5.0, 4.0), (15.0, 'racket', 5.0, 4.0)]), '6: an off-court contact does not count as opposite-half play')
check(no('not seen', LOB, frame_conf=0.49) and yes(LOB, frame_conf=0.5) and no('nobody hits it', LOB, conf=0.49) and yes(LOB, conf=0.5), '7: low-confidence pictures or contacts are not trusted')
check(no('not seen', LOB, bridged=ALL), '7: bridged-only track is refused')
few = lambda T, b: bj.in_play(seen(LOB, frames=T), 10.0, b); check(few([11.75], 13.5) == (False, 'seen for only 0.1 s') and few([11.8, 13.6], 15.5) == (False, 'seen for only 0.2 s') and few([12.0, 14.0, 16.0], 18.0) == (False, 'seen for only 0.3 s'), '8: one picture in 3.5 s, two in 5.5 s, three in 8 s')
check(no('seen for only 0.9 s', LOB, frames=[10.4 + 0.4 * i for i in range(9)]) and yes(LOB, frames=[10.35 + 0.36 * i for i in range(10)]) and no('seen for only 0.7 s', LOB, frames=[11.8 + i / 240 for i in range(150)]), 'it is measured in ten tenths of a second at least; a hundred pictures in one blip are few tenths, at any rate of pictures')
check(no('not seen for 2.2 s', LOB, bridged=[round(10.6 + .1 * i, 1) for i in range(21)]), '9a: bridged frames cannot hide a gap longer than 2 s')
check(no('into the fence on the fly at 10.5 s', ['Rn 9.5', 'Wf 10.5', 'Ff 11', 'Rf 12', 'Fn 14.5', 'Rn 15'])
      and no('into the fence on the fly at 10.8 s', ['Rn 9.5', 'Gf 10.2', 'Wf 10.8', 'Ff 11.2', 'Rf 12', 'Fn 14.5', 'Rn 15'])
      and yes(['Rn 9.5', 'Ff 11', 'Wf 11.4', 'Rf 12', 'Fn 14.5', 'Rn 15']) and yes([*LOB, 'Wf 15.9'])
      and no('a bounce and then a bounce on the same half at 12.0 s', ['Rn 9.5', 'Ff 11', 'Wf 11.4', 'Ff 12', *LOB[3:]]), '10: fence on the fly is dead; fence after floor bounce is legal and does not hide a second bounce; after the pause the rally may end')
net = lambda y0, y1: ['Rf 9.5', (11.0, 'floor', 5.0, y0), (11.5, 'floor', 5.0, y1), 'Rf 13', 'Fn 14.5', 'Rn 15']
check(no('a bounce and then a bounce on the same half at 11.5 s', net(9.9, 10.1)) and no('a bounce and then a bounce', net(9.3, 10.7)) and yes(net(9.2, 10.8)), '11: two bounces straddling the net within 1.5 m count as the same half')
check(yes(['Rf 9.5', (11.0, 'racket', 5.0, 9.6), (11.7, 'racket', 5.0, 10.4), 'Rn 13', 'Ff 14.5', 'Rf 15']), 'but two volleys over the net, from close to it on both sides, are play')

# ---- the reader: what is not sure is no
asked, told = [], []


class Made(bj.Ball):
    def read(self, a, b):
        asked.append((a, b))
        if a == 10.0: return seen(LOB)
        raise {20.0: RuntimeError('no court camera'), 30.0: MemoryError(), 40.0: KeyError('P'), 60.0: bj.NoColour('x')}[a]


ball = Made('film.mov', None, say=told.append); check(ball(10.0, 14.0) == (True, 'in play') and ball(10.0, 14.0)[0] is True and asked == [(10.0, 14.0)], 'a pause is read once')
check(ball(20.0, 24.0) == (False, 'the ball could not be read: RuntimeError: no court camera') and ball(30.0, 34.0)[0] is False and ball(40.0, 44.0)[0] is False, 'a read that fails, whatever it is, joins nothing'); ball(20.0, 24.0); check(len(asked) == 4 and len(told) == 4 and 'from 20.0 to 24.0 s: the ball could not be read' in told[1], f'and it is not tried again; the log says why: {told[1]}')
check(ball(60.0, 64.0) == (False, bj.NO_COLOUR) and 'could not be read' not in bj.NO_COLOUR and issubclass(bj.NoColour, RuntimeError), f'where no ball flies its colour is not known: a normal no, not a broken read: {ball(60.0, 64.0)}')


class Camera:
    def __init__(self, yaw=0.0, more=(-.01,)): self.p, self.size = [900.0, 5.0, 0.0, 1.8, yaw, -.1, 0.0, *more], (1280, 720)


class Floor:
    """The court file has a camera up to 100 s, and none after it."""
    def __init__(self, none=False): self.none, self.at = none, []
    def cam(self, t): self.at.append(t); return Camera() if t <= 100 and not self.none else None
    def nearest(self, t): return None if self.none else min(t, 100.0)
    def turned(self, c, by): return Camera(c.p[4] + by[0])


real = {k: sys.modules.get(k) for k in ('ball_3d', 'ball_exact')}; sys.modules['ball_3d'] = types.SimpleNamespace(Camera3D=lambda *a: a)
try:
    f = Floor(); cam = bj.Ball('x', f, [[150.0, .02, 0.0, 0.0], [151.0, .03, 0.0, 0.0]]).camera((3840, 2160), 90.0)
    check(cam(1.0, 3.0) == (2700.0, [5.0, 0.0, 1.8], [0.0, -.1, 0.0], -.01, (3840, 2160), 0.0) and f.at == [92.0], f'the camera of the court file, for the size of the film, at the film time of the cut: {cam(1.0, 3.0)}')
    check(cam(60.0, 60.2)[2][0] == .02 and cam(60.9, 61.0)[2][0] == .03, 'where the court file has none: the nearest one, turned as the finder saw it at that time'); check(cam(62.4, 62.6)[2][0] == .03 and cam(62.5, 62.7) is None, 'the finder saw nothing within 1.5 s: no camera')
    check(bj.Ball('x', Floor(none=True), [[150.0, .02, 0.0, 0.0]]).camera((3840, 2160))(150.0, 150.0) is None and bj.Ball('x', Floor(), None).camera((3840, 2160))(150.0, 150.0) is None, 'no camera at all, or no turn: no camera')

    made = dict(source='learned', spans=[], cuts=[], have=None)
    class Film:
        def __init__(self, path, ff): self.path, self.ff, self.W, self.H, self.start, self.end = path, ff, 3840, 2160, 0.0, 10.6; made['film'] = (path, ff)
    def run_span(film, at, a, b, look): made['at'] = at(1.0, 3.0) and None; made['spans'].append((round(a, 3), round(b, 3), look)); return dict(frames=[dict(t=2.0, how='seen')], contacts=[dict(t=3.0, kind='floor', P=[5, 4, 0])])
    sys.modules['ball_exact'] = types.SimpleNamespace(Film=Film, stretches=lambda at, a, b: made['have'] or [(a, b)], learn=lambda film, at, w: ('look', dict(source=made['source'])), run_span=run_span)
    class Cut(bj.Ball):
        def cut(self, a, b, out): made['cuts'].append((round(a, 3), round(b, 3))); made['dir'] = os.path.dirname(out); open(out, 'w').close()
    r = Cut('film.mov', where := Floor(), wrap=['lock'], ffmpeg='ff').read(50.0, 54.0); check([round(t, 3) for t in where.at] == [48.7], f'the camera is the one of the film time, not of the time in the cut: {where.at}')
    check(made['cuts'] == [(46.7, 57.3)] and made['spans'] == [(.3, 10.3, 'look')], f"it reads 3 s before the pause and 3 s after it, and cuts a little more: {made['cuts']} {made['spans']}"); check(made['film'][1] == ['ff'], 'the cut is read without the lock of the film')
    check(abs(r['frames'][0]['t'] - 48.7) < 1e-9 and abs(r['contacts'][0]['t'] - 49.7) < 1e-9, 'what it saw is in film seconds'); check(not os.path.exists(made['dir']), 'the cut is gone after it')
    late = Cut('film.mov', Floor(), t0=40.0); r = late.read(50.0, 54.0); check(made['cuts'][-1] == (6.7, 17.3) and abs(r['frames'][0]['t'] - 48.7) < 1e-9, 'a copy that begins later: cut by its own clock, told in film seconds')
    made['source'] = 'assumed'; v = late(50.0, 54.0); check(v == (False, bj.NO_COLOUR) and not os.path.exists(made['dir']), f'a colour that the film did not show is a guess: no: {v}'); made['source'] = 'learned'
    made['have'] = [(.3, 3.0)]; v = late(50.0, 55.0); check(v[0] is False and 'no court camera' in v[1], f'a part without a camera: no: {v}'); check(late(50.0, 54.0)[0] is False, 'an answer stays')
finally:
    for k, v in real.items(): sys.modules.pop(k); v and sys.modules.__setitem__(k, v)

# ---- the cut of a real file
less = ''
try: import cv2, numpy as np      # noqa: E401
except ImportError: less = ', WITHOUT numpy'
full = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'; ff = full if os.path.exists(full) else shutil.which('ffmpeg')
if not less and not ff: less = ', WITHOUT ffmpeg'
if not less:
    import ball_exact
    with tempfile.TemporaryDirectory(prefix='ball-joins-') as d:
        film, out, log = (os.path.join(d, k) for k in ('film.mp4', 'cut.mp4', 'log')); lock = os.path.join(d, 'lock')      # each picture of the film is as light as its number says
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=50:d=6', '-vf', "geq=lum='16+N/2':cb=128:cr=128", '-c:v', 'libx264', '-qp', '1', '-g', '100', film], check=True)
        with open(lock, 'w') as f: f.write(f'#!/bin/sh\necho "$@" >> {log}\nexec "$@"\n')
        os.chmod(lock, 0o755); bj.Ball(film, None, wrap=[lock], ffmpeg=ff, threads=3).cut(3.0, 4.0, out); c = cv2.VideoCapture(out); light, times = [], []
        while True:
            t = c.get(cv2.CAP_PROP_POS_MSEC) / 1000; ok, img = c.read()
            if not ok: break
            light.append(float(img.mean())); times.append(t)
        f = ball_exact.Film(out, [ff]); whole = cv2.VideoCapture(film); whole.set(cv2.CAP_PROP_POS_FRAMES, 150); first = float(whole.read()[1].mean())
        check(49 <= len(light) <= 51 and (f.W, f.H) == (320, 180) and abs(f.fps - 50) < 1.5, f'every picture of the time, at its full size: {len(light)}, {f.W} x {f.H}, {f.fps}'); check(abs(f.start) < .021 and abs(light[0] - first) < 1.0, f'its clock starts at 0 with the picture of 3 s: {f.start}, {light[0]:.1f} against {first:.1f}')
        check(all(b >= a - .3 for a, b in zip(light, light[1:])) and light[-1] > light[0] + 20, 'and they are in their order'); said = [q.split() for q in open(log)]; i_in, i_enc = said[1].index('-i'), said[1].index('libx264')
        check(len(said) == 2 and said[1][0] == ff and said[1][said[1].index('-ss') + 1] == '3.0000' and said[1].index('-threads') < i_in and said[1][said[1].index('-threads') + 1] == '3' and said[1][i_enc + 1:i_enc + 3] == ['-threads', '3'], f'the film is read behind the lock, with the thread count for read and encoder: {said[1]}')
        keep = bj.SMALL; bj.SMALL = 160
        try: bj.Ball(film, None, ffmpeg=ff).cut(3.0, 4.0, os.path.join(d, 'small.mp4'), True)
        finally: bj.SMALL = keep
        f = ball_exact.Film(os.path.join(d, 'small.mp4'), [ff]); check((f.W, f.H) == (160, 90) and abs(f.fps - 25) < 1.5 and abs(f.start) < .021, f'the small cut: half the width, every second picture, the same clock: {f.W} x {f.H}, {f.fps}, {f.start}')
        # `colour` and `window`: one colour for all reads of a film, on the clock of the film
        import numpy as np
        was_ = ball_exact.learn, ball_exact.run_span, ball_exact.stretches, bj.Ball.camera; got_ = []; look_ = lambda source: (lambda film, at, spans: (got_.append(spans), (ball_exact.Look(np.array([200., 100., 128.]), True, 44), dict(source=source)))[1])
        try:
            bj.Ball.camera = lambda self, size, first: (lambda t: size); ball_exact.stretches = lambda at, lo, hi: [(lo, hi)]; ball_exact.run_span = lambda film, at, lo, hi, look: (got_.append((lo, hi, list(look.col), look.seen, film.fps)), dict(frames=[dict(t=lo)], contacts=[dict(t=hi)]))[1]
            B = bj.Ball(film, None, ffmpeg=ff); ball_exact.learn = look_('learned'); c = B.colour(3.0, 4.0); check(abs(c.pop('seen_s') - 44 / 25) < .12 and c == dict(yuv=[200., 100., 128.], seen=44, t=3.5) and all(abs(x - y) < .03 for x, y in zip(got_[0][0], (.3, 1.3))), f'the colour of a rally: {c} {got_}')
            r = B.window(3.0, 4.0, c); check(abs(r['frames'][0]['t'] - 3) < .03 and abs(r['contacts'][0]['t'] - 4) < .03 and got_[1][2:4] == ([200., 100., 128.], 44) and abs(got_[1][4] - 25) < 1.5, f'what is seen with it: {r} {got_}'); ball_exact.learn = look_('assumed'); check(B.colour(3.0, 4.0) is None, 'a colour that is only assumed is none')
            ball_exact.stretches = lambda at, lo, hi: []
            try: B.window(3.0, 4.0, c); why = ''
            except RuntimeError as e: why = str(e)
            check(why == 'no court camera' and not [n for n in os.listdir(tempfile.gettempdir()) if n.startswith('ball-') and os.path.getmtime(os.path.join(tempfile.gettempdir(), n)) > time.time() - 2 and os.path.exists(os.path.join(tempfile.gettempdir(), n, 'part.mp4'))], f'a time without a camera says so, and leaves no cut behind: {why}')
        finally: ball_exact.learn, ball_exact.run_span, ball_exact.stretches, bj.Ball.camera = was_
        try: bj.Ball(film, None, ffmpeg=ff).cut(3.0, 4.0, os.path.join(d, 'no', 'cut.mp4')); why = ''
        except RuntimeError as e: why = str(e)
        check(why.startswith('ffmpeg failed (the cut of a pause, exit '), f'a cut that fails says so: {why}')
        v = bj.Ball(os.path.join(d, 'none.mp4'), None, ffmpeg=ff)(1.0, 5.0); check(v[0] is False and 'could not be read' in v[1], f'a film that is not there: {v}')
        def tool(name, text):
            with open(os.path.join(d, name), 'w') as f: f.write('#!/bin/sh\n' + text)
            os.chmod(os.path.join(d, name), 0o755); return os.path.join(d, name)
        tool('ffprobe', 'echo \'{"format": {"start_time": "0.5"}}\'\n'); dead = tool('ffmpeg', 'kill -9 $$\n'); v = bj.Ball(film, None, ffmpeg=dead)(1.0, 5.0); check(v[0] is False and 'the cut of a pause, exit -9' in v[1], f'a read that is killed: no, and it says so: {v}')
        # the tool is stopped while the cut runs behind a lock: the lock has the time to go away
        held, on = os.path.join(d, 'held'), os.path.join(d, 'on'); tool('ffmpeg', f'touch {on}\nexec sleep 30\n')
        lock = tool('lock', f'mkdir {held} || exit 9\ntrap \'kill $p; sleep .3; rmdir {held}; exit 143\' TERM\n"$@" & p=$!\nwait $p; c=$?\nrmdir {held}\nexit $c\n')
        code = 'import signal, sys\nsys.path.insert(0, sys.argv[1])\nimport ball_joins, point_finder\ndef end(*_): raise SystemExit(143)\nsignal.signal(signal.SIGTERM, end)\nprint(ball_joins.Ball("film", None, wrap=[sys.argv[2]], ffmpeg=sys.argv[3])(1.0, 5.0))\n'
        p = subprocess.Popen([sys.executable, '-c', code, HERE, lock, dead], stdout=subprocess.PIPE, text=True); end = time.time() + 60
        while not os.path.exists(on) and time.time() < end and p.poll() is None: time.sleep(.05)
        was = os.path.exists(on), os.path.exists(held); p.terminate(); said = p.communicate(timeout=60)[0]; check(was == (True, True) and p.returncode == 143 and said == '' and not os.path.exists(held), f'a signal ends the tool, not only the pause, and the lock of the film is given back: {was} {p.returncode} {said!r} {os.path.exists(held)}')

print(f'ok {N} checks{less}')
