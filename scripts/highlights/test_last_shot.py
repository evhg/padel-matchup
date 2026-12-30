"""Tests of last_shot.py: a made-up point, and one thing at a time that takes its proof away. The standard library only.
usage: python3 test_last_shot.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from last_shot import BALL_AFTER, BALL_HIT_LEAD, BALL_MAX_SPAN, BALL_MIN_SHARE, BALL_MIN_SPAN, SETTLE, ball_hits, ball_replay, ball_seen_share, clear_dropout, could_hit, last_shot, people, real_flights, speed

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


FPS = 30.0
def person(box, zone=None, n=600, **k): return {'f': list(range(0, n, 2)), 'box': [box] * (n // 2), **({'zone': zone} if zone else {}), **k}


def hands(at, t=4.0, still=(330, 650)):
    """The pose of the first near player in each picture of the track: the right hand comes past `at` at t, fast; the left one stays at `still`."""
    out = []
    for f in range(0, 600, 2): kp = [[400, 600, .9]] * 17; d = max(-150, min(150, 900 * (f / FPS - t))); kp[9] = [*still, .9]; kp[10] = [at[0] + d, at[1], .9]; out.append(kp)
    return out


def court(near=((300, 400, 500, 900), (1300, 400, 1500, 900)), far=((700, 150, 740, 250), (1200, 150, 1240, 250)), **first):
    """Two near players with a number, two far ones without a name."""
    first = {'kp': hands(NEAR), **first}
    return {'fps': FPS, 't0': 0.0, 'players': {str(k): person(list(b), **(first if k == 0 else {})) for k, b in enumerate(near)}, 'unlabelled': [person(list(b), 'far', id=-1 - k) for k, b in enumerate(far)]}


def flight(t0, t1, a, b, **k):
    """A flight of the ball from a at t0 to b at t1, one place in each picture."""
    f0, f1 = round(t0 * FPS), round(t1 * FPS); at = lambda f: (f - f0) / (f1 - f0)
    return {'pts': [[f, a[0] + at(f) * (b[0] - a[0]), a[1] + at(f) * (b[1] - a[1])] for f in range(f0, f1 + 1)], **k}


NEAR, FAR, FLOOR = (400, 600), (720, 200), (960, 330)      # at near player 0; at a far player; on the far floor, out of reach
RALLY = [flight(2.0, 3.0, (1400, 600), FAR), flight(3.0, 4.0, FAR, NEAR)]      # a serve of player 1, a return
POINT = RALLY + [flight(4.0, 4.8, NEAR, FLOOR), flight(4.8, 5.3, FLOOR, (1060, 260))]      # player 0 hits, the ball lands and is dead


def ask(flights=POINT, tr=None, sounds=(2.0, 3.0, 4.0, 4.8), dead=5.0, hits={4.0: 0, 2.0: 1}, end=9.0):
    """hits: who hits at which moment, in place of fast_points.ball_hit_player."""
    hit = lambda t: next(((w, x) for x, w in hits.items() if abs(x - t) <= 0.18), (None, None))
    return last_shot(tr or court(), flights, FPS, 0.0, hit, sounds, 2.0, dead, end)


got, why = ask(); check(got == {'who': 0, 't': 4.0, 'until': 5.15} and why == '', (got, why))
check(ask(end=5.0)[0]['until'] == 5.0, 'a replay does not go past the clip')
# the hit in the middle of the rally is never the answer: the last one is of a far player, and nobody can prove a far shot
got, why = ask(RALLY + [flight(4.0, 4.8, NEAR, FAR), flight(4.8, 5.6, FAR, (900, 700))], sounds=(2.0, 3.0, 4.0, 4.8), dead=5.6)
check(got is None and 'at a player' in why, (got, why))
# what takes the proof away
no = lambda what, word, **k: check(ask(**k)[0] is None and word in ask(**k)[1], (what, ask(**k)))
no('no ball at all', 'the ball is not seen', flights=[])
no('a later sound with no ball in the picture', 'the ball is not seen then', flights=POINT[:3], sounds=(2.0, 3.0, 4.0, 4.8, 5.2))
no('a later turn when only one far player is seen', 'not both players', tr=court(far=((700, 150, 740, 250),)))
no('the ball at a partner who can reach it too', 'two players', tr=court(near=((300, 400, 500, 900), (520, 400, 720, 900))))
# E21: partner's box is 0.38*h (> REACH=0.35) away, but partner's outstretched wrist is on the ball
e21_tr = court(near=((300, 400, 500, 900), (815, 400, 1015, 900)), kp=hands((625, 600)))
e21_tr['players']['1']['kp'] = hands((625, 600))
no('a partner just outside REACH whose outstretched wrist is on the ball (E21)', 'two players', tr=e21_tr, flights=[RALLY[0], flight(3.0, 4.0, FAR, (625, 600)), flight(4.0, 4.8, (625, 600), (960, 200)), flight(4.8, 5.3, (960, 200), (1020, 160))])
no('the ball is lost at the racket', 'leave the racket', flights=RALLY + [flight(4.4, 4.8, (700, 450), FLOOR), POINT[3]])
no('out of sight for so long that the far end can have hit it', 'out of sight', flights=RALLY + [flight(4.0, 4.3, NEAR, (850, 450))], sounds=(2.0, 3.0, 4.0), dead=5.5)
no('the ball is at a player again after the "dead" ball', 'the point may go on', flights=POINT + [flight(5.4, 5.9, (1060, 260), FAR)])
no('nobody near hits it', 'no shot of a near player', hits={}, flights=[flight(2.0, 3.0, (800, 600), (960, 330))], sounds=())
# ---- a wrong shot is worse than none (the review of 29 December 2026)
LOW, SHORT_ = (420, 800), (560, 560)      # beside the legs of near player 0; before the net
low = lambda to=FLOOR: [RALLY[0], flight(3.0, 4.0, FAR, LOW), flight(4.0, 4.8, LOW, to), flight(4.8, 5.3, to, (to[0] + 100, to[1] - 70))]
no('the winner of a far player lands beside a near one', 'does not go to the other end', flights=RALLY + [flight(4.0, 4.8, NEAR, FAR), flight(4.8, 5.5, FAR, (560, 820)), flight(5.5, 5.9, (560, 820), (760, 1040))], sounds=(2.0, 3.0, 4.0, 4.8, 5.5), dead=6.0, hits={5.5: 0, 4.0: 0, 2.0: 1})
no('a turn beside the legs, and nobody swings at it', 'it can be the floor', flights=low(), tr=court(kp=[]))
no('a chest-high rebound above the net line, and nobody swings at it', 'it can be the floor', flights=POINT, tr=court(kp=[]))
e14 = [RALLY[0], flight(3.0, 4.0, FAR, LOW), flight(4.0, 4.5, LOW, (960, 320)), flight(4.5, 4.8, (960, 320), (1020, 380))]
no('a low bounce beside a whiffing player rises above net_y and drops with no bounce sound (E14)', 'not seen to go over the net', flights=e14, tr=court(kp=hands(LOW)), sounds=(2.0, 3.0, 4.0), dead=4.8)
e15 = [RALLY[0], flight(3.0, 4.0, FAR, NEAR), flight(4.0, 4.5, NEAR, (960, 320)), flight(4.5, 4.8, (960, 320), (1020, 380))]
no('a chest-high rebound beside a lunging player rises above net_y and drops with no bounce sound (E15)', 'may not have crossed the net', flights=e15, tr=court(kp=hands(NEAR)), sounds=(2.0, 3.0, 4.0), dead=4.8)
no('the hand that swings is not at the ball, the one that is there does not swing', 'it can be the floor', flights=low(), tr=court(kp=hands((400, 480), still=LOW)))
no('the hand was there, but at another time', 'it can be the floor', flights=low(), tr=court(kp=hands(LOW, t=4.4)))
got, why = ask(low(), court(kp=hands(LOW))); check(got and got['who'] == 0, ('a low ball that a hand swings at is a shot', why))
no('a low ball that is not seen to go over the net', 'not seen to go over the net', flights=low((560, 640))[:3], tr=court(kp=hands(LOW)), sounds=(2.0, 3.0, 4.0), dead=4.9)
drop = dict(flights=RALLY + [flight(4.0, 4.4, NEAR, (480, 585))], sounds=(2.0, 3.0, 4.0), dead=4.6)      # 81 px: a drop shot into the net, with the hitter still beside it
got, why = ask(tr=court(kp=hands(NEAR)), **drop); check(got and got['who'] == 0, ('a short flight that starts at the racket and ends beside the hitter', why))
check(ask(tr=court(kp=hands(NEAR)), **{**drop, 'flights': [*drop['flights'], flight(6.5, 7.0, (960, 330), (1060, 330))]})[0], 'when the ball is seen again long after the dead ball, only the time up to the dead ball counts')
no('without a hand that swings it can be a bounce', 'not seen to go over the net', tr=court(kp=[]), **drop)
no('with a sound at its end it can be one more hit', 'at a player', tr=court(kp=hands(NEAR)), **{**drop, 'sounds': (2.0, 3.0, 4.0, 4.4)})
no('and so can another flight that ends there', 'at a player', tr=court(kp=hands(NEAR)), **{**drop, 'flights': [*RALLY, flight(4.0, 4.3, NEAR, (760, 430)), flight(4.3, 4.6, (760, 430), (480, 585))], 'dead': 4.7})
no('two such places', 'at a player', tr=court(kp=hands(NEAR)), **{**drop, 'flights': [*drop['flights'], flight(4.45, 4.7, (480, 585), (550, 540))], 'dead': 4.8})
# out of sight: could a far player have been at the ball in that time?
short = lambda to, until, **k: ask(RALLY + [flight(4.0, 4.5, NEAR, to)], court(kp=hands(NEAR), **k), sounds=(2.0, 3.0, 4.0), dead=until)
check('out of sight' in short((800, 330), 4.9)[1] and short(SHORT_, 4.9)[0], ('0.4 s: a fast ball beside a far player, and a slow one far from both', short((800, 330), 4.9), short(SHORT_, 4.9)))
check('out of sight' in short(SHORT_, 5.2)[1], 'for 0.7 s it can always be')
one = dict(far=((700, 150, 740, 250),)); near_end = lambda dead: ask(**{**drop, 'dead': dead}, tr=court(kp=hands(NEAR), **one)); check(near_end(4.6)[0] and 'out of sight' in near_end(4.75)[1], ('one far player is not seen: 0.3 s are enough for them', near_end(4.6), near_end(4.75)))
no('one far player missing at far landing, dead 0.2 s later (E19)', 'not both players', flights=POINT[:3], tr=court(kp=hands(NEAR), **one), sounds=(2.0, 3.0, 4.0), dead=5.0)
no('one far player missing when flight ends on near side out of reach (held guard)', 'not both players', flights=[*RALLY, flight(4.0, 4.4, NEAR, (960, 585))], tr=court(kp=hands(NEAR), **one), sounds=(2.0, 3.0, 4.0), dead=4.6)
no('one far player missing when flight ends above net inside overlapping near box', 'at a player', flights=[*RALLY, flight(4.0, 4.4, NEAR, (480, 520))], tr=court(near=((300, 400, 500, 900), (1300, 400, 1500, 900)), kp=hands(NEAR), **one), sounds=(2.0, 3.0, 4.0), dead=4.6)
F = lambda *a: (lambda q: (q[0], q[1], q[2]))(real_flights([flight(*a)], FPS, 0.0)[0]); up = F(4.0, 4.5, NEAR, (900, 340)); check(not could_hit(court(), up, F(4.7, 5.2, (900, 330), (960, 500)), 9) and could_hit(court(), up, F(4.95, 5.2, (780, 300), (700, 600)), 9) and not could_hit(court(), up, F(4.4, 5.2, NEAR, FAR), 9), 'the way back to where it is seen again counts too')
no('a short quick flight at a far player is a doubt', 'at a player', flights=RALLY + [flight(4.0, 4.6, NEAR, (900, 340)), flight(4.7, 4.77, FAR, (760, 240))], sounds=(2.0, 3.0, 4.0), dead=4.9)
sparse = {'pts': [[120, 400, 550], [128, 780, 310]], 'body': 0}      # dt = 0.267 s > 0.2 s: speed() must still use the neighbour point
check(speed([(4.0, 400, 550), (4.267, 780, 310)], True)[0] > 1000 and speed([(4.0, 400, 550), (4.267, 780, 310)], False)[0] > 1000, 'speed() handles sparse > 0.2 s endpoints')
no('sparse 2-pt flight ending beside a far player with 0.53 s unseen (speed bug)', 'out of sight', flights=RALLY + [sparse], tr=court(kp=hands((400, 550))), sounds=(2.0, 3.0, 4.0), dead=4.8)
# it landed at the far end: a second far bounce ends the unseen check, not one bounce alone (E18), and not a ball that leaves the picture at the top (on a real film most of them came back)
gone = [*POINT[:3], flight(4.8, 5.2, FLOOR, (960, 10))]; OUT = 'out of sight'
no('a smash that leaves the picture at the top after its bounce', OUT, flights=gone, dead=6.5)
no('the same with a click of the fence (E03)', OUT, flights=gone, sounds=(2.0, 3.0, 4.0, 4.8, 5.6), dead=6.5)
no('out at the top, back unseen, a far player smashes it 0.45 s after the way out (B5)', OUT, flights=gone, sounds=(2.0, 3.0, 4.0, 4.8, 5.65), dead=6.5)
check(ask(gone, dead=5.4)[0], 'out at the top 0.2 s before the dead ball: no far player had the time to hit it, and that is proof enough')
TOP = (850, 290); down = [flight(4.0, 4.4, NEAR, TOP), flight(4.4, 4.8, TOP, FLOOR)]      # a shot that comes down to the far floor, in the two pieces that the way over the top of its arc gives here
for more in ((), (5.65,)): no(f'the shot comes down, one bounce on the far floor, then out at the top (heard: {more})', OUT, flights=[*RALLY, *down, flight(4.8, 5.2, FLOOR, (960, 10))], sounds=(2.0, 3.0, 4.0, 4.8, *more), dead=6.5)
two_b = [*RALLY, *down, flight(4.8, 5.05, FLOOR, (1000, 270)), flight(5.05, 5.3, (1000, 270), (1040, 335)), flight(5.3, 5.6, (1040, 335), (1080, 290))]; got, why = ask(two_b, sounds=(2.0, 3.0, 4.0, 4.8, 5.3, 6.2), dead=7.0); check(got, ('two far bounces out of reach: late clap ignored, dead ball 1.4 s late', why))
no('a sound before the second bounce, with the ball out of sight, can still be a shot', 'the ball is not seen then', flights=[*RALLY, *down, flight(4.8, 5.0, FLOOR, (1000, 270)), flight(5.4, 5.6, (1010, 270), (1040, 335)), flight(5.6, 5.9, (1040, 335), (1080, 290))], sounds=(2.0, 3.0, 4.0, 4.8, 5.2, 5.6), dead=7.0)
# ---- a point that a far player still wins, after the camera lost the ball at the far end (the review of 30 December 2026): each ball here comes back unseen, so there is no replay of near player 0
glass = [*POINT[:3], flight(4.8, 5.05, FLOOR, (1000, 220)), flight(5.05, 5.25, (1000, 220), (1020, 270))]      # the floor, then the back glass: one bounce
no('floor, back glass, lost; a far player plays it off the glass and is heard (A1)', 'out of sight', flights=glass, sounds=(2.0, 3.0, 4.0, 4.8, 5.05, 5.8), dead=6.6)
no('the floor, then the back glass while the ball still goes up: also one bounce', 'out of sight', flights=[*POINT[:3], flight(4.8, 5.05, FLOOR, (1030, 290)), flight(5.05, 5.25, (1030, 290), (980, 240))], sounds=(2.0, 3.0, 4.0, 4.8, 5.05, 5.8), dead=6.6)
no('the same, and that hit is not heard', 'out of sight', flights=glass, sounds=(2.0, 3.0, 4.0, 4.8, 5.05), dead=6.6)
no('out at the top after one bounce, and a smash of a far player 1.3 s later is heard (A2)', OUT, flights=gone, sounds=(2.0, 3.0, 4.0, 4.8, 6.5), dead=7.2)
TAPE = (760, 270)
# the ball turns from rising to rising: the tape of the net or the side glass, no floor. Then one bounce on the far floor, and it is lost: a far player digs it, heard or not
for what, turn, peak in (('the tape of the net', (700, 400), (800, 250)), ('the side glass', (1080, 380), (1000, 240))):
    pop = [*RALLY, flight(4.0, 4.3, NEAR, turn), flight(4.3, 4.5, turn, peak), flight(4.5, 4.75, peak, FLOOR), flight(4.75, 4.95, FLOOR, (980, 280))]
    for more in ((), (5.6,)): no(f'{what}, one far bounce, lost (heard: {more})', OUT, flights=pop, sounds=(2.0, 3.0, 4.0, 4.3, 4.75, *more), dead=6.5)
    no(f'{what}, then out at the top without a bounce', OUT, flights=[*pop[:3], flight(4.3, 4.7, turn, (peak[0], 20))], sounds=(2.0, 3.0, 4.0, 4.3), dead=6.0)
no('the tape of the net, then the far floor, lost; a far player digs it (A4)', 'out of sight', flights=[*RALLY, flight(4.0, 4.35, NEAR, TAPE), flight(4.35, 4.7, TAPE, (900, 340)), flight(4.7, 4.9, (900, 340), (930, 300))], sounds=(2.0, 3.0, 4.0, 4.35, 4.7, 5.5), dead=6.3, tr=court(kp=hands(NEAR), far=((1000, 150, 1040, 250), (1200, 150, 1240, 250))))
no('a lob in two pieces: the turn at the top of its arc is no bounce', 'out of sight', flights=[*RALLY, flight(4.0, 4.4, NEAR, (880, 200)), flight(4.4, 4.8, (880, 200), FLOOR), flight(4.8, 5.0, FLOOR, (990, 270))], sounds=(2.0, 3.0, 4.0, 4.8), dead=6.4)
no('a partner a little out of reach, whose hands the pose does not show: they can have hit it (A6)', 'two players', tr=court(near=((300, 400, 500, 900), (600, 400, 700, 900))))
no('and one whose box is 0.52 of the height from the ball', '2.0 s after the serve two players', tr=court(near=((300, 400, 500, 900), (1300, 400, 1500, 900), (40, 400, 140, 900))))
check(ask(tr=court(near=((300, 400, 500, 900), (1300, 400, 1500, 900), (0, 400, 100, 900))))[0], 'a partner 0.6 of the height from the ball did not hit it')
no('one far bounce then unseen 1.7 s: far player can play off the back glass (E18)', 'out of sight', flights=POINT, dead=7.0)
gone_early = [*RALLY, flight(4.0, 4.25, NEAR, (620, 480)), flight(4.65, 4.8, (880, 360), FLOOR), flight(4.8, 5.2, FLOOR, (960, 10))]
no('unseen sound in a > REST gap before the ball exits the picture still stops the replay', 'the ball is not seen then', flights=gone_early, sounds=(2.0, 3.0, 4.0, 4.45, 4.8), dead=5.4)
drop_b = [*RALLY, flight(4.0, 4.65, NEAR, (930, 350)), flight(4.95, 5.3, (990, 310), (1060, 260))]
got, why = ask(drop_b, sounds=(2.0, 3.0, 4.0, 4.8), dead=5.4); check(got, ('short 0.30 s dropout around far bounce click out of every player reach (E24)', why))
_fa, _fb = real_flights(drop_b[-2:], FPS, 0.0)
check(clear_dropout(court(), _fa, _fb, 4.8) and not clear_dropout(court(**one), _fa, _fb, 4.8) and not clear_dropout(court(far=((900, 250, 940, 350), (1200, 150, 1240, 250))), _fa, _fb, 4.8), 'clear_dropout refuses missing far player or player in reach')
no('one flight in two pieces has not landed', 'out of sight', flights=[*RALLY, flight(4.0, 4.4, NEAR, (680, 465)), flight(4.4, 4.8, (680, 465), (960, 330)), flight(4.85, 5.0, (995, 313), (1100, 262))], dead=6.5, sounds=(2.0, 3.0, 4.0))
no('nor has one that turns before the net', 'out of sight', flights=[*RALLY, flight(4.0, 4.4, NEAR, (680, 585)), flight(4.4, 4.7, (680, 585), (640, 500))], dead=6.5, sounds=(2.0, 3.0, 4.0), tr=court(near=((300, 400, 400, 900), (1300, 400, 1500, 900)), kp=hands(NEAR)))
no('nor one that is seen again after a long pause', 'out of sight', flights=[*RALLY, flight(4.0, 4.4, NEAR, (840, 440)), flight(5.1, 5.4, (960, 330), (960, 30))], dead=6.5, sounds=(2.0, 3.0, 4.0))
pick = lambda t, a=(1060, 260), dead=5.4: ask([*POINT, flight(t, t + 0.4, a, FAR)], dead=dead)
check(pick(6.0)[0], ('a dead ball that is picked up', pick(6.0))); check('may go on' in pick(5.5, dead=5.0)[1], 'a ball that does not lie still first'); check('may go on' in ask([*POINT[:3], flight(4.8, 5.3, FLOOR, (1110, 290)), flight(6.0, 6.4, (1170, 280), FAR)], dead=5.4)[1], 'nor one that starts at a player'); check('may go on' in pick(6.0, (960, 330))[1], 'nor one that starts at another place'); check('may go on' in ask([*POINT[:3], flight(4.8, 5.3, FLOOR, (1110, 290)), flight(5.9, 6.2, (1060, 330), FAR)], dead=5.35)[1], 'nor one that a far player can have hit in the pause')
# a far player who is lost for a moment is between the two places, with the way that a player can run in that time
def gap(a, b, x=0):
    tr = court(); p = tr['unlabelled'][0]; keep = [i for i, f in enumerate(p['f']) if not a < f / FPS < b]; p['box'] = [[700 + x * (f / FPS > (a + b) / 2), 150, 740 + x * (f / FPS > (a + b) / 2), 250] for f in p['f']]; p.update(f=[p['f'][i] for i in keep], box=[p['box'][i] for i in keep]); return tr
check(ask(tr=gap(4.4, 5.2))[0], ('lost for 0.8 s around the bounce', ask(tr=gap(4.4, 5.2)))); no('lost for 1.2 s', 'not both players', tr=gap(4.2, 5.4)); no('and who can have run to the ball', 'at a player', tr=gap(4.4, 5.2, x=250)); no('lost up to the end', 'not both players', tr=gap(4.4, 99)); no('lost from the start', 'not both players', tr=gap(-1, 5.2))
b = {round(t, 1): next(b for k, b, _ in people(gap(4.4, 5.2, x=100), t) if k == -1) for t in (4.5, 4.8)}; check(b[4.5] == [700, 150, 740, 250] and abs(b[4.8][0] - (750 - 0.4 * 200 / 1.7)) < 6 and abs(b[4.8][3] - (250 + 0.4 * 200 / 1.7)) < 5, b)
# seconds and shares, not pictures and pixels
slow = {**court(), 'fps': 15.0}; slow['players']['0'] = dict(person([300, 400, 500, 900]), f=[0, 6, 12]); check([len([1 for k, *_ in people(slow, t) if k == 0]) for t in (0.9, 1.05)] == [1, 0], '0.2 s after the last box, at each rate of the track')
at_rate = lambda fps, n: real_flights([{'pts': [[i, 400 + 90 * i / n, 600 - 90 * i / n] for i in range(n + 1)]}], fps, 0.0, court()); check([len(at_rate(*x)) for x in ((15, 2), (30, 3), (120, 3), (120, 12))] == [1, 1, 0, 1], 'a flight is 0.1 s long, not four places')
check([len(real_flights([flight(1, 2, a, b)], FPS, 0.0, tr)) for a, b, tr in ((NEAR, (400, 540), court()), (NEAR, (400, 510), court()), ((400, 420), (400, 375), court()), (FAR, (720, 220), court()), (FAR, (720, 210), court()), (NEAR, (400, 550), None), (NEAR, (400, 565), None))] == [0, 1, 0, 1, 0, 1, 0], 'and as long as a share of the height of the player beside it')
# a spot that stands still and one inside a player are no flights
check(real_flights([flight(1, 2, (5, 5), (9, 9)), flight(1, 2, NEAR, FAR, body=0.9), flight(1, 2, NEAR, FAR, travel=20), {'pts': [[1, 2, 3]]}, {}], FPS, 0.0) == [], 'no real flight')
check([(round(a, 2), round(b, 2)) for a, b, _ in real_flights(POINT[::-1], FPS, 1.0)] == [(3.0, 4.0), (4.0, 5.0), (5.0, 5.8), (5.8, 6.3)], 'in the order of time')

# ball_replay: end of rally from the ball track, never the late clip end, never naming a player
def flight_fps(t0, t1, a, b, fps=FPS, **k):
    f0, f1 = round(t0 * fps), round(t1 * fps); at = lambda f: (f - f0) / max(1, f1 - f0)
    return {'pts': [[f, a[0] + at(f) * (b[0] - a[0]), a[1] + at(f) * (b[1] - a[1])] for f in range(f0, f1 + 1)], **k}

# 1. Clean rally ending with a late clip end (end=15.0, post-point pickup at 9.0..11.0): span ends at dead/last rally flight, NOT clip end
end_fl = [flight(2.0, 3.0, (1400, 600), FAR), flight(3.0, 4.1, FAR, NEAR), flight(4.1, 5.1, NEAR, FAR), flight(5.15, 5.8, FAR, FLOOR), flight(9.0, 11.0, (800, 500), (1400, 600))]
def far_hits(at, t):
    """The court with a far player whose hand swings at `at` at t."""
    tr = court(); tr['unlabelled'][0]['kp'] = hands(at, t=t); return tr
bg, bw = ball_replay(far_hits(FAR, 5.15), end_fl, FPS, 0.0, 2.0, 5.8, 0.5, 15.0)
check(bg is not None and bw == '' and bg['on'] == 'ball' and 'who' not in bg, f'ball replay names nobody: {bg} {bw}')
check(BALL_MIN_SPAN <= bg['t1'] - bg['t0'] <= BALL_MAX_SPAN + 1e-6 and bg['t1'] <= 6.2 and abs(bg['hit'] - 5.15) <= 0.025 and bg['hit'] - bg['t0'] >= BALL_HIT_LEAD - 1e-6 and bg['seen'] >= BALL_MIN_SHARE, f'end of rally with seen hit + lead-in, not late clip end: {bg}')
# 1b. The place where balllink.py cut a path ('cut' says at which end of the flight) is no sign of a hit, also when the other half is gone. At its other end a half is like every flight
def cut_at(i, side, fl=end_fl): return [{**f, 'cut': side} if j == i else f for j, f in enumerate(fl)]
still = court(); still['players']['0'].pop('kp'); still['unlabelled'][0]['kp'] = hands(FAR, t=5.15)      # the far player alone swings, so the only shot is the one at 5.13 s
bs, bw = ball_replay(still, end_fl, FPS, 0.0, 2.0, 5.8, 0.5, 15.0); check(bs and bs['hit'] == 5.13 and [round(t, 2) for t, _ in ball_hits(still, real_flights(end_fl, FPS, 0.0))] == [5.13], ('without a cut it is a shot', bs, bw))
for fl_, what in ((cut_at(2, 'end'), 'the half before the cut'), (cut_at(3, 'start'), 'the half after the cut'), (cut_at(3, 'start', cut_at(2, 'end')), 'both halves')):
    check(ball_hits(still, real_flights(fl_, FPS, 0.0)) == [] and ball_replay(still, fl_, FPS, 0.0, 2.0, 5.8, 0.5, 15.0) == (None, 'no shot is seen at the end of the rally'), f'a cut is no shot: {what}')
for fl_, what in ((cut_at(2, 'start'), 'before'), (cut_at(3, 'end'), 'after')): check(ball_replay(still, fl_, FPS, 0.0, 2.0, 5.8, 0.5, 15.0) == (bs, bw), f'the true end of a half {what} the shot counts')
check([f.cut for f in real_flights(cut_at(3, 'start', cut_at(2, 'end')), FPS, 0.0)] == ['', '', 'end', 'start', ''], 'a real flight keeps the mark')
late = [*end_fl[:3], flight(5.5, 6.0, FAR, (400, 900))]; smash = lambda fl: [round(t, 2) for t, _ in ball_hits(far_hits(FAR, 5.1), real_flights(fl, FPS, 0.0), sounds=[5.1])]      # the ball is out of sight for 0.4 s at the hit
check(5.1 in smash(late) and 5.1 not in smash(cut_at(2, 'end', late)) and 5.1 not in smash(cut_at(3, 'start', late)), f'the same for a hit in a short gap: {smash(late)}')
# 2. Refuses when no ball at all
bg0, bw0 = ball_replay(court(), [], FPS, 0.0, 2.0, 5.8, 0.5, 10.0)
check(bg0 is None and bw0 == 'the ball is not seen', (bg0, bw0))
# 3. Refuses when ball is lost long before dead (e.g. > 1.5 s before dead, even if retrieved after dead)
lost_fl = [flight(2.0, 3.5, NEAR, FAR), flight(9.0, 10.5, FAR, NEAR)]
bg1, bw1 = ball_replay(court(), lost_fl, FPS, 0.0, 2.0, 7.5, 0.5, 11.0)
check(bg1 is None and 'not seen in the last' in bw1, f'lost before dead refused: {bg1} {bw1}')
# 4. Refuses when tracked rally end is shorter than BALL_MIN_SPAN (1.5 s) even with a seen hit
short_fl = [flight(5.0, 5.4, NEAR, FAR), flight(5.42, 5.9, FAR, FLOOR)]
bg2, bw2 = ball_replay(far_hits(FAR, 5.42), short_fl, FPS, 0.0, 5.0, 5.9, 5.0, 10.0)
check(bg2 is None and 'too short' in bw2, f'short tracked end refused: {bg2} {bw2}')
# 5. Refuses when ball is seen in less than BALL_MIN_SHARE (60%) of the span around a seen hit
gap_fl = [flight(5.0, 5.3, NEAR, FAR), flight(5.32, 5.8, FAR, FLOOR)]
bg3, bw3 = ball_replay(far_hits(FAR, 5.32), gap_fl, FPS, 0.0, 2.0, 5.8, 0.5, 10.0)
check(bg3 is None and 'only' in bw3 and 'need' in bw3, f'low seen share refused: {bg3} {bw3}')
# 6. Frame-rate and picture-size invariance: 60 fps and 2x-scaled (4K) coordinates give the same span, hit, and seen share
fl60 = [flight_fps(t0, t1, (a[0] * 2, a[1] * 2), (b[0] * 2, b[1] * 2), fps=60.0) for t0, t1, a, b in ((2.0, 3.0, (1400, 600), FAR), (3.0, 4.1, FAR, NEAR), (4.1, 5.1, NEAR, FAR), (5.15, 5.8, FAR, FLOOR))]
tr4k = {'fps': 60.0, 't0': 0.0, 'players': {k: {'f': list(range(0, 1200, 2)), 'box': [[v * 2 for v in p['box'][0]]] * 600} for k, p in court()['players'].items()},      # the same hands below: with two times the places
        'unlabelled': [{'f': list(range(0, 1200, 2)), 'box': [[v * 2 for v in p['box'][0]]] * 600, 'zone': 'far', 'id': p['id']} for p in court()['unlabelled']]}
for p, at, t in ((tr4k['unlabelled'][0], FAR, 5.15), (tr4k['players']['0'], NEAR, 4.0)): p['kp'] = [k for q in hands(at, t=t) for k in [[[2 * x, 2 * y, c] for x, y, c in q]] * 2]
bg60, bw60 = ball_replay(tr4k, fl60, 60.0, 0.0, 2.0, 5.8, 0.5, 15.0)
check(bg60 is not None and bw60 == '' and (bg60['start_room'], bg60['t1']) == (bg['start_room'], bg['t1']) and abs(bg60['t0'] - bg['t0']) <= 0.11 and abs(bg60['hit'] - bg['hit']) <= 0.025 and abs(bg60['seen'] - bg['seen']) < 0.03, f'60 fps & 4K scale give the same end, the same room for the start and the same hit (of two starts with a share within one picture of each other either can win): {bg60} vs {bg}')
# 7. Overlapping flights never push ball_seen_share above 1.0
ov = real_flights([flight(3.0, 4.5, NEAR, FAR), flight(3.0, 4.5, NEAR, FLOOR)], FPS, 0.0, court())
check(0.95 <= ball_seen_share(ov, 3.0, 4.5, FPS, 0.0) <= 1.0, f'seen share capped at 1.0: {ball_seen_share(ov, 3.0, 4.5, FPS, 0.0)}')

# ---- Ball replay rules: must show a real shot + swing lead-in + bounded look-back, and end at the dead ball + SETTLE, or where the ball is seen last
# 8. Dead bouncing ball in far court with standing/walking players (gap > REST, same upward direction, no shot, even with far wrist jitter) -> refused
dead_b_tr = court(); dead_b_tr['unlabelled'][0]['kp'] = hands((735, 210), t=5.05)
dead_b_fl = [flight(2.0, 3.0, NEAR, FAR), flight(3.0, 3.4, FAR, FLOOR),
             flight(4.8, 5.05, (730, 240), (735, 210)), flight(5.45, 6.8, (742, 210), (960, 330)), flight(6.83, 7.9, (960, 330), (1040, 350))]
bg_db, bw_db = ball_replay(dead_b_tr, dead_b_fl, FPS, 0.0, 2.0, 7.6, 0.5, 11.0)
check(bg_db is None and bw_db == 'no shot is seen at the end of the rally', f'dead bounces with no shot refused: {bg_db} {bw_db}')
# 9. Passive floor bounce beside a standing player (u_y>0, v_y<0, |v|<|u|, no swing) -> refused
bounce_tr = court(kp=[])
bounce_fl = [flight(3.5, 4.3, (740, 50), (720, 245)), flight(4.33, 5.2, (720, 245), (710, 110))]
bg_bnc, bw_bnc = ball_replay(bounce_tr, bounce_fl, FPS, 0.0, 2.0, 5.2, 0.5, 9.0)
check(bg_bnc is None and bw_bnc == 'no shot is seen at the end of the rally', f'passive floor bounce beside standing player refused: {bg_bnc} {bw_bnc}')
# 10. No players at all -> never invent a hit
bg_nop, bw_nop = ball_replay(None, end_fl, FPS, 0.0, 2.0, 5.8, 0.5, 15.0)
check(bg_nop is None and bw_nop == 'no shot is seen at the end of the rally', f'never invent a hit without player track: {bg_nop} {bw_nop}')
# 11. Short incoming flight (0.24 s before hit) + parabolic arc (rising + falling over apex) + weak dead dribble + late dead:
#     Must move t0 back by BALL_HIT_LEAD (0.55 s before hit) so the swing is not cut, AND end where the ball is seen last (its landing at 4.92): the dribble is no flight, and the dead ball at 6.33 is not seen
lead_arc_fl = [
    flight(3.68, 3.92, (280, 500), (400, 600)),         # 0.24 s incoming to near player 0 (box [300,400,500,900])
    flight(3.92, 4.35, (400, 575), (435, 315)),         # fast upward strike (v0=(+81,-605), |v0|=610 >= 0.8*500)
    flight(4.38, 4.92, (438, 312), (475, 405)),         # gravity apex continuation -> lands at 4.92 (slow apex v0=(+69,+172))
    flight(5.22, 5.65, (482, 345), (488, 400)),         # weak post-bounce dribble (v0=(+14,+128), dead ball!)
]
bg_la, bw_la = ball_replay(court(kp=hands(NEAR, t=3.92)), lead_arc_fl, FPS, 0.0, 1.0, 6.33, 0.5, 10.0)
check(bg_la is not None and bw_la == '', f'short-incoming parabolic shot accepted: {bg_la} {bw_la}')
check(abs(bg_la['hit'] - 3.92) <= 0.025 and abs((bg_la['hit'] - bg_la['t0']) - BALL_HIT_LEAD) < 0.025, f'swing lead-in moves start before incoming flight: {bg_la}')
check(abs(bg_la['t1'] - 4.92) <= 0.025 and bg_la['ends'] == 'ball lost', f'ends where the last seen flight ends (4.92), and says so: {bg_la}')
# 12. When `dead` is earlier than a trailing flight, span never runs past `dead + SETTLE`
early_dead_fl = [flight(3.0, 4.0, FAR, NEAR), flight(4.0, 5.5, NEAR, FLOOR)]
bg_ed, bw_ed = ball_replay(court(), early_dead_fl, FPS, 0.0, 2.0, 4.9, 0.5, 10.0)
check(bg_ed is not None and bg_ed['t1'] <= round(4.9 + SETTLE, 2) + 1e-6, f'caps at dead + SETTLE when dead is earlier: {bg_ed} {bw_ed}')
# 13. Look-back: earlier hit fits inside BALL_MAX_SPAN to dead -> accepted; earlier hit too far before dead -> refused
lb_ok_fl = [flight(2.8, 3.8, FAR, NEAR), flight(3.8, 4.7, NEAR, FLOOR), flight(4.75, 5.3, FLOOR, (1050, 280))]
bg_lb, bw_lb = ball_replay(court(kp=hands(NEAR, t=3.8)), lb_ok_fl, FPS, 0.0, 2.0, 5.3, 0.5, 10.0)
check(bg_lb is not None and bg_lb['hit'] == 3.8 and bg_lb['hit'] - bg_lb['t0'] >= BALL_HIT_LEAD - 1e-6 and bg_lb['t1'] == round(5.3 + SETTLE, 2) and bg_lb['ends'] == 'dead ball', f'look-back within length limits accepted: {bg_lb} {bw_lb}')
lb_far_fl = [flight(2.0, 3.0, FAR, NEAR), flight(3.0, 3.9, NEAR, FLOOR), flight(3.93, 4.9, FLOOR, (1010, 310))]
bg_lbf, bw_lbf = ball_replay(court(kp=hands(NEAR, t=3.0)), lb_far_fl, FPS, 0.0, 1.0, 6.2, 0.5, 10.0)
check(bg_lbf is None and bw_lbf == 'no shot is seen at the end of the rally', f'look-back beyond BALL_MAX_SPAN refused: {bg_lbf} {bw_lbf}')
# 14. Short-occlusion smash (REST < gap <= UNSEEN, swinging player, u.v < 0, fast launch out top) vs same-direction pass (u.v > 0 -> refused)
smash_fl = [flight(2.6, 3.1, (420, 180), (410, 60)), flight(3.2, 3.9, (410, 40), NEAR), flight(4.42, 4.7, (720, 200), (790, 10))]
bg_sm, bw_sm = ball_replay(court(kp=hands(NEAR, t=3.9)), smash_fl, FPS, 0.0, 1.0, 5.4, 0.5, 9.0, sounds=(3.94,))
check(bg_sm is not None and bg_sm['hit'] == 3.9 and bg_sm['hit'] - bg_sm['t0'] >= BALL_HIT_LEAD - 1e-6 and bg_sm['t1'] == 4.7 and bg_sm['ends'] == 'ball lost', f'smash occlusion accepted: {bg_sm} {bw_sm}')
same_dir_fl = [flight(2.5, 3.5, (725, 320), (720, 210)), flight(3.92, 4.9, (740, 210), (960, 10))]
sd_tr = court(); sd_tr['unlabelled'][0]['kp'] = hands((720, 210), t=3.5)
bg_sd, bw_sd = ball_replay(sd_tr, same_dir_fl, FPS, 0.0, 1.0, 5.1, 0.5, 9.0, sounds=(3.52,))
check(bg_sd is None and bw_sd == 'no shot is seen at the end of the rally', f'same-direction occlusion pass (u.v > 0) refused: {bg_sd} {bw_sd}')
# ---- a ball that turns beside a player is a shot only when a hand of that player swings at it (the review of 30 December 2026)
shot_at = lambda kp, sounds=(), **k: ball_replay(court(kp=kp), lb_ok_fl, FPS, 0.0, 2.0, 5.3, 0.5, 10.0, sounds=sounds, **k)
STILL = [[[400, 600, .9]] * 17] * 300; NO_HAND = [[[400, 600, .1]] * 17] * 300
check(shot_at(hands(NEAR, t=3.8))[0] and shot_at(STILL) == (None, 'no shot is seen at the end of the rally') and shot_at(hands(NEAR, t=4.4))[0] is None, 'the same ball with a swing, with still hands, and with a swing at another time')
check(shot_at(hands(NEAR, t=3.5))[0] is None and shot_at(hands(NEAR, t=4.07))[0] is None, 'the hand stopped 0.13 s before the ball turns, or starts to move 0.1 s after it: no shot')
check(shot_at([[[x, y, .1] for x, y, _ in kp] for kp in hands(NEAR, t=3.8)])[0] is None, 'a hand that the pose is not sure of proves no swing')
check(shot_at(hands((400, 340), t=3.8, still=NEAR))[0] is None, 'the hand that swings is not at the ball, the one at the ball does not swing')
# off the near glass beside a player who stands (N3): it goes on downward, so it is no floor bounce, and no hand swings at it
n3 = [flight(3.0, 3.7, (900, 300), (520, 650)), flight(3.7, 4.4, (520, 650), (900, 780)), flight(4.4, 5.2, (900, 780), (1000, 990))]
glass3 = lambda kp, sounds=(): ball_replay(court(kp=kp), n3, FPS, 0.0, 2.0, 5.2, 1.0, 8.0, sounds=sounds)
check(glass3(STILL) == (None, 'no shot is seen at the end of the rally') and glass3(STILL, (3.7,))[0] is None, ('a ball off the near glass beside a standing player; the glass clicks too', glass3(STILL), glass3(STILL, (3.7,))))
check(glass3(NO_HAND)[0] is None and glass3(NO_HAND, (3.7,))[0] is None and glass3(hands((520, 650), t=3.7))[0]['hit'] == 3.7, 'the pose shows no hand: the click of the glass makes no shot; a swing at the ball does')
# no hand of anybody is seen: no speed and no click makes a shot of it. In a picture a wall can send a ball away faster than it came: one that falls on the back glass goes up in the picture with its way, and down with its way back
def click(out, came=(900, 700), at=FAR, kp=NO_HAND, t=3.6):
    tr = court(kp=NO_HAND); tr['unlabelled'][0]['kp'] = kp
    return ball_replay(tr, [flight(t - 1, t, came, at), flight(t, t + 0.8, at, out), flight(t + 0.8, t + 1.5, out, (out[0] + 90, out[1] + 160))], FPS, 0.0, 2.0, t + 1.5, 1.0, 9.0, sounds=(t,))[0]
check([click(o) for o in ((880, 280), (1080, 400), (1300, 420), (1700, 900))] == [None] * 4 and click((1300, 420), came=(750, 300)) is None, 'a far player without a pose, a click, and a ball that leaves with 2 to 15 heights a second')
check(click((1300, 420), kp=hands(FAR, t=3.6))['hit'] == 3.6, 'and with a hand that swings at it')
two = court(near=((300, 400, 500, 900), (520, 400, 720, 900)), kp=STILL); two['players']['1']['kp'] = NO_HAND; fast3 = [n3[0], flight(3.7, 4.1, (520, 650), (1200, 760)), flight(4.1, 5.2, (1200, 760), (1300, 990))]
check(ball_replay(two, fast3, FPS, 0.0, 2.0, 5.2, 1.0, 8.0, sounds=(3.7,))[0] is None, 'the partner has no pose, and the hand of the player at the ball rests')
one_pose = [[[400, 600, .9 if f == 110 else .1]] * 17 for f in range(0, 600, 2)]      # 110: 3.67 s, the only pose in which a hand is seen
check(ball_replay(court(kp=one_pose), fast3, FPS, 0.0, 2.0, 5.2, 1.0, 8.0, sounds=(3.7,))[0] is None, 'a hand that is seen in one pose only does not swing')
late = [[[*(NEAR if f / FPS <= 3.9 else (400 + 700 * (f / FPS - 3.9), 600)), .9]] * 17 for f in range(0, 600, 2)]      # the hand rests at the ball; from 0.1 s after the turn on the player jogs
check(shot_at(late)[0] is None and shot_at(late, (3.8,))[0] is None, 'a hand that begins to move 0.1 s after the turn of the ball did not hit it')
# a floor bounce of a real film, between the legs of a player who bends to it (places of the ball, the box and the wrists as measured)
def pts(a, b, xy):      # one place in each picture from a to b, in between the measured ones
    at = lambda f, k: (lambda s: xy[min(int(s), len(xy) - 2)][k] + (s - min(int(s), len(xy) - 2)) * (xy[min(int(s), len(xy) - 2) + 1][k] - xy[min(int(s), len(xy) - 2)][k]))((f - a) / (b - a) * (len(xy) - 1))
    return {'pts': [[f, at(f, 0), at(f, 1)] for f in range(a, b + 1)]}
real_fl = [pts(180, 187, [(758, 500), (794, 516), (823, 531), (848, 547), (868, 562), (886, 576), (901, 590), (907, 599)]), pts(187, 200, [(908, 574), (913, 503), (919, 445), (926, 399), (932, 364), (937, 339), (943, 320)]),
           pts(200, 215, [(946, 318), (975, 330), (1010, 380), (1040, 450)])]
W9, W10 = [(672, 453), (700, 440), (731, 431), (755, 426), (770, 423), (778, 429), (782, 439), (781, 456), (770, 473)], [(509, 511), (521, 508), (537, 505), (557, 502), (586, 505), (627, 505), (676, 506), (730, 497), (780, 476)]
def bend():
    kp = []
    for f in range(0, 600, 2): k = [[676, 500, .1]] * 17; i = f // 2 - 89; k[9], k[10] = ([*W9[i], .9], [*W10[i], .9]) if 0 <= i < 9 else (k[9], k[10]); kp.append(k)
    return kp
real_tr = court(near=((549, 320, 804, 688), (1300, 400, 1500, 900)), kp=bend()); real_ask = lambda sounds=(): ball_replay(real_tr, real_fl, FPS, 0.0, 3.0, 7.0, 1.0, 9.0, sounds=sounds)
check(real_ask() == (None, 'no shot is seen at the end of the rally') and real_ask((6.24,))[0] is None, ('a floor bounce beside a player who bends to it, with and without its click', real_ask(), real_ask((6.24,))))
# the smash that the camera loses at the racket needs the swing at the ball too (C11), and the end of a replay is its own ball, not the end of the plan (C6)
check(all(ball_replay(court(kp=kp), smash_fl, FPS, 0.0, 1.0, 5.4, 0.5, 9.0, sounds=(3.94,))[0] is None for kp in (STILL, [], hands((400, 340), t=3.9, still=NEAR))), 'a ball lost at a player who does not swing at it comes back: no shot')
cut = ball_replay(court(kp=hands(NEAR, t=3.8)), lb_ok_fl, FPS, 0.0, 2.0, 5.3, 0.5, 4.75); check(cut == (None, 'the clip ends before the end of the rally'), ('a clip that ends before the ball is dead', cut))
after = lambda end: ball_replay(court(kp=hands(NEAR, t=3.8)), lb_ok_fl, FPS, 0.0, 2.0, 5.3, 0.5, end)[0]
check(after(5.3)['t1'] == 5.3 and after(5.5)['t1'] == 5.5 and after(9.0)['t1'] == 5.65, 'the clip ends with the dead ball or soon after it')
late_hit = [*lb_ok_fl[:1], flight(3.8, 4.8, NEAR, FAR), flight(4.8, 5.1, FAR, (960, 330))]; ends_at = lambda end, dead=5.1: ball_replay(far_hits(FAR, 4.8), late_hit, FPS, 0.0, 2.0, dead, 0.5, end)
check(ends_at(5.1)[0]['hit'] == 4.8 and ends_at(5.05, 5.05)[0] is None, 'a shot with less film after it than BALL_AFTER is not shown')
# where it ends: at the dead ball when the ball is seen up to it (BALL_DEAD_TOL), or where it is seen last. The lead before the shot stays, and the longest span
def far_return(gone, dead):
    """A near shot at 3.8 s, a far one at 4.7 s that is seen up to `gone`, the dead ball."""
    tr = court(kp=hands(NEAR, t=3.8)); tr['unlabelled'][0]['kp'] = hands(FAR, t=4.7)
    return ball_replay(tr, [flight(2.4, 3.8, FAR, NEAR), flight(3.8, 4.7, NEAR, FAR), flight(4.7, gone, FAR, (900, 700))], FPS, 0.0, 2.0, dead, 0.5, 9.0)[0]
r = far_return(5.6, 5.8); check((r['t1'], r['ends'], r['hit']) == (6.15, 'dead ball', 4.7), r); check(3.8 + BALL_AFTER - 0.01 <= r['t0'] <= 4.7 - BALL_HIT_LEAD + 0.01, ('the longest span has no room for the first shot with its swing: the start is after that shot', r))
r = far_return(5.6, 5.9); check((r['t1'], r['ends'], r['hit']) == (5.6, 'ball lost', 4.7) and r['t0'] <= 3.8 - BALL_HIT_LEAD + 0.01, ('the ball is lost 0.3 s before the dead ball; both shots have room', r))
check(r['start_room'] == [2.9, 3.25] and far_return(5.6, 5.8)['start_room'] == [4.1, 4.15], ('where the start may go without a cut into a shot', r, far_return(5.6, 5.8)))
print(f'ok {CHECKS} checks')
