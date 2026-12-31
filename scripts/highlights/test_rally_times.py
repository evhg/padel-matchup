"""Tests of rally_times.py with made-up balls: no real film, no network. Standard library only: they run with any python3 (tests/point-finder.test.ts runs them in CI).

usage: python3 -I test_rally_times.py        (the last and only line is "ok <n> checks")
"""
import json, os, signal, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rally_times as rt
from point_finder_rules import fits

N = 0


def check(cond, what):
    global N
    assert cond, what
    N += 1


def T(t, kind, x, y, z=0.0, v=None, out=None, conf=.9, err=(.1, .1)): return dict(t=float(t), kind=kind, P=[float(x), float(y), float(z)], v_in=v and list(map(float, v)), v_out=out and list(map(float, out)), conf=conf, err_m=list(err))
def moved(C, by): return [dict(c, t=c['t'] + by) for c in C]
def turned(C):
    """The same on the other half: the court turned half a turn."""
    w = lambda v: v and [-v[0], -v[1], v[2]]; return [dict(c, P=[10 - c['P'][0], 20 - c['P'][1], c['P'][2]], v_in=w(c['v_in']), v_out=w(c['v_out'])) for c in C]


def seen(C, held=()): return dict(contacts=sorted(C, key=lambda c: c['t']), frames=[dict(t=a + .1 * k, how='held', conf=.5) for a, b in held for k in range(int(round((b - a) * 10)) + 1)])
def runs(C, until=None, held=()): return rt.runs(seen(C, held), until)


# ---- a rally: the server drops the ball at 9.4 and serves at 10.0 from the near half; three times over the net; dead at 15.0
DROP = T(9.4, 'floor', 7, 2.5, v=(0, .3, -5)); SERVE = T(10, 'racket', 7, 2.5, .9, v=(0, .3, 2)); BOX = T(10.9, 'floor', 3, 14, v=(-3, 14, -4), out=(-3, 9, 4))
RETURN = T(11.5, 'racket', 3, 16.5, 1, v=(-3, 8, 1)); DEEP = T(12.7, 'floor', 4, 5, v=(0, -9, -5), out=(0, -7, 4)); THIRD = T(13.3, 'racket', 4, 3, 1, v=(0, -7, 1))
FOURTH = T(14.3, 'floor', 5, 16, v=(0, 9, -5), out=(0, 6, 4)); DEAD = T(15.0, 'floor', 5, 18, v=(0, 5, -4))
RALLY = [DROP, SERVE, BOX, RETURN, DEEP, THIRD, FOURTH, DEAD]; quick = RALLY[1:]      # quick: nobody saw the drop
slow = [DROP, dict(SERVE, v_in=[0, 2, 1]), *quick[1:]]      # the ball was seen to bounce beside the server, but its way up was read too fast to prove the drop alone
for name, C in (('near', RALLY), ('far', turned(RALLY))):
    r = runs(C)[-1]; check(r['serve'] == (10.0, 'drop and hit') and r['dead'] == (15.0, 'a second bounce') and r['from'] == 10.0 and r['halves'] == ('nfn' if name == 'near' else 'fnf') and rt.live(r), f'served from the {name} half until the second bounce: {r}')
r = runs(RALLY[:-1])[-1]; check(r['dead'] is None and r['to'] == 14.3, f'without the second bounce nobody knows the end: {r}')
r = runs([DROP, SERVE, BOX, T(11.6, 'floor', 3, 18, v=(0, 5, -4))])[-1]; check(r['dead'] == (11.6, 'a second bounce') and not rt.live(r), f'a serve that nobody returns is over at its second bounce, and it is no rally that goes to and fro: {r}')

# ---- follows: does one touch follow from the other?
f = rt.follows; on = lambda p, c: f(p, c) == 'on'; hit = lambda t, y, z=1.0, v=(0, 0, 0), **k: T(t, 'racket', 5, y, z, v, **k); drop = lambda t, y, v=(0, 0, -4), **k: T(t, 'floor', 5, y, v=v, **k); fence = lambda t, y: T(t, 'fence', 5, y, 2)
check(on(hit(1, 3), drop(2, 15, (0, 9, -4))) and on(drop(1, 15), hit(2, 17)) and on(hit(1, 3), hit(2, 13, v=(0, 9, 0))), 'hit and bounce over the net, bounce and hit, a volley')
check(f(hit(1, 3), drop(1.5, 6)) == 'dead: a hit into the own half' and f(hit(1, 3), drop(4.3, 6)) == 'lost' and on(hit(1, 15), drop(2, 17, (0, 9, -4))) and f(hit(1, 15), drop(1.5, 17, (0, 9, -4))).startswith('dead'), 'a hit that comes down on its own half; much later, or a ball that comes over the net again, it is another one')
check(f(drop(1, 15), drop(1.8, 17)) == 'dead: a second bounce' and f(drop(1, 15), drop(3.6, 17)) == rt.NOT_HIT, 'two bounces on one half; the second one so late that others must lie between')
check(on(drop(1, 15), drop(2.8, 17, (0, 9, -4))) and f(drop(1, 15), drop(2.1, 17, (0, 9, -4))).startswith('dead'), 'the second one comes over the net: it was sent back and has come again, when there was the time for it')
check(on(drop(1, 15, out=(0, 3, 2)), drop(2.3, 17, (0, 9, -4))) and f(drop(1, 15, out=(0, 3, 6)), drop(2.6, 17, (0, 9, -4))).startswith('dead'), 'the time it needs is longer after a high bounce')
check(on(drop(1, 15), hit(3.4, 17)) and f(drop(1, 15), hit(3.6, 17)) == rt.NOT_HIT and f(drop(1, 15), hit(3.6, 17, v=(0, 9, 0))) == 'lost', 'a hit follows a bounce within the time that a ball stays up')
check(on(hit(1, 3), hit(1.5, 4)) and f(hit(1, 3), hit(1.7, 4)) == 'lost', 'two hits on one half are one touch that was seen twice, or nobody knows')
check(f(drop(1, 9.6), drop(1.8, 10.3, (0, 1, -4))) == 'dead: a second bounce' and on(drop(1, 9.6), drop(2.4, 10.3, (0, 5, -4))) and on(drop(1, 9), drop(2.4, 10.6, (0, 2.5, -4))), 'two bounces just beside the net can be on one half')
check(f(hit(1, 15), drop(1.6, 9.9, (0, 3, -4))) == f(hit(1, 5), drop(1.6, 10.1, (0, -3, -4))) == 'dead: a hit into the own half' and f(hit(1, 15), drop(1.6, 9.9, (0, .5, -4))) == f(hit(1, 15), drop(1.6, 8.4, (0, 3, -4))) == f(hit(1, 15), drop(4.3, 9.9, (0, 3, -4))) == 'lost' and on(hit(1, 15), dict(drop(1.6, 9.9), v_in=None)), 'a ball that falls at the net and moves back to the hitter came off the net')
check(f(hit(1, 3), fence(2, 19)) == 'dead: into the fence on the fly' and on(drop(1, 15), fence(2, 19)) and f(hit(1, 3), fence(5.3, 19)) == 'lost', 'the fence on the fly, or after a bounce')
check(f(hit(1, 3), drop(4.4, 15, (0, 9, -4))) == 'lost' and on(hit(1, 3), drop(4.1, 15, (0, 9, -4))) and f(drop(1, 15), drop(3, 5, (0, -1, -4))) == rt.NOT_HIT and f(hit(1, 3), drop(2, 15, (0, 1, -4))) == 'lost' and on(hit(1, 3), dict(drop(2, 15), v_in=None)), 'over the net: not later than a ball flies, and with a speed towards the back glass where one is known')

check(on(hit(1, 3), hit(2.7, 4, v=(0, -9, 0))) and on(hit(1, 3), hit(5.1, 4, v=(0, -9, 0))) and f(hit(1, 3), hit(2.7, 4, v=(0, 9, 0))) == 'lost', 'two hits on one half: sent back between them when the ball comes over the net')
check([f(p, c) for p in (hit(1, 3), drop(1, 3)) for c in (drop(5.3, 4, (0, -9, -4)), hit(5.3, 4, v=(0, -9, 0)))] == ['lost'] * 4, 'no two touches of a ball in play are further apart than a lob and one touch that was not seen')
check(on(drop(1, 3), drop(5.1, 4, (0, -9, -4))) and on(hit(1, 3), drop(5.1, 4, (0, -9, -4))) and f(drop(1, 15), fence(5.3, 19)) == rt.NOT_HIT and on(drop(1, 15), fence(5.1, 19)), 'up to that time they can be')

# ---- chains: what counts, and how a stretch ends
lob = lambda e, v=1: runs([*RALLY[1:4], dict(T(12.0, 'floor', 3, 17, v=(4, v, -8)), err_m=[.4, e]), T(14.6, 'floor', 4, 3, v=(0, -3, -12))])[0]; check(lob(1.1)['dead'] is None and lob(1.1)['to'] == 14.6 and lob(.9)['dead'] == (12.0, 'a hit into the own half'), f'where a lob goes out of the picture there is no bounce: {lob(1.1)}')
check(lob(1.1, 9)['dead'] == (12.0, 'a hit into the own half') and rt.sure(dict(BOX, err_m=[.1, 1.4])) and not rt.sure(dict(DEAD, v_in=[0, 1, -4], err_m=[.1, 1.4])), 'one that comes over the net is a bounce, though its place is not well known')
E = lambda C, until=None, held=(): rt.chains(seen(C, held), until)
with_ = lambda *C: E([*quick[:2], *C, *quick[2:]])
check(all(len(with_(q)) == 1 for q in (dict(DEAD, t=11.2, conf=.4), T(11.2, 'floor', 3, 23, v=(0, 0, -4)), T(11.2, 'floor', 3, 17, v=(0, 0, -17)), T(11.2, 'glass', 3, 20, 1))), 'a touch that is not sure, one beside the court, one that is too fast and one of the glass end nothing')
check([rt.sure(dict(DEEP, err_m=e)) for e in ([.9, 1.9], [1.1, .1], [.1, 2.1])] == [True, False, False] and rt.sure(dict(RETURN, err_m=[1.5, 2.5])) and not rt.sure(T(11.2, 'floor', -1.2, 15, v=(0, 1, -4), err=(1.5, .2))), 'a bounce at a place that is not known is none, also when it comes over the net; far to the side it is one of the next court')
check(with_(T(11.2, 'floor', 3, 17, v=(0, 0, -15)))[0]['end'] == (11.2, 'a second bounce'), 'a slower one does')
c = with_(fence(11.2, 19)); check(len(c) == 1 and c[0]['end'] == (15.0, 'a second bounce') and all(q['kind'] != 'fence' for q in c[0]['touch']), f'off the floor onto the fence and hit: play goes on: {c}')
c = E([*quick[:2], fence(11.2, 19), T(11.8, 'floor', 3, 17, v=(0, -3, -4))]); check(c[0]['end'] == (11.8, 'a second bounce'), f'off the fence onto the floor: dead: {c}')
check(E([*quick[:4], T(13.3, 'racket', 4, 3, 1, v=(0, -7, 1)), fence(14, 19)])[0]['end'] == (14.0, 'into the fence on the fly') and rt.chains(seen([fence(5, 19), *quick]))[0]['touch'][0]['t'] == 10.0, 'the fence on the fly; no stretch begins at the fence')
check(E([*quick[:4], THIRD, dict(fence(14, 19), conf=.4)])[0]['end'] is None, 'a fence that is not sure is none')
c = E(quick[:6], held=[(16.0, 16.5)]); check(c[-1]['end'] == (16.0, 'in a hand'), f'a ball in a hand is dead: {c}'); check(E(quick[:6], held=[(16.0, 16.2)])[-1]['end'] is None and E([*quick[:4], T(13.9, 'floor', 4, 3, v=(0, 0, -4))], held=[(13.0, 13.6)])[0]['end'] == (13.0, 'in a hand'), 'a moment beside a hand is nothing; a hand after the bounce, and then no hit, ends it there')
c = E(quick[:6], held=[(13.0, 13.6)]); check(len(c) == 1 and c[0]['end'] is None and c[0]['doubt'] == [13.0], f'a hand between a bounce and the hit after it can hold a second ball: play goes on, with a doubt: {c}')
late = [*quick[:4], T(15.3, 'racket', 5, 16, 1, v=(0, 8, 1))]; check([len(E([*quick[:4], T(t, 'racket', 5, 16, 1, v=(0, 8, 1))], held=[(13.0, 13.6)])) for t in (15.1, 15.3)] == [1, 2], 'but a ball that bounced is hit within the time that it stays up')
check([[round(v, 1) for v in q] for q in rt.holds(seen([], [(1.0, 1.4), (1.6, 2.0), (3.0, 3.4)]))] == [[1.0, 2.0], [3.0, 3.4]], 'a hand that hides the ball for a moment still holds it')
check(E(quick[:6], 18.7)[-1]['end'] is None and E(quick[:6], 18.9)[-1]['end'] == (14.8, 'nobody hits it after its bounce') and E(quick[:5], 30.0)[-1]['end'] is None, 'silence after a bounce: nobody hit it; after a hit nobody knows')
c = E([*quick[:6], *moved(RALLY, 8)]); check([(q['end'], q['drop']) for q in c] == [((14.8, 'nobody hits it after its bounce'), False), ((17.9, 'nobody hits it after its bounce'), False), ((23.0, 'a second bounce'), True)], f'the next ball that is dropped comes too late to be a second bounce, and the serve after it begins a stretch: {c}')

# ---- serve_of
S = lambda *C, drop=False, before=None: rt.serve_of(dict(touch=list(C), end=None, drop=drop, before=before)); how = lambda *C, **k: (S(*C, **k) or (0, None))[1]
check(S(SERVE, BOX) == (10.0, 'hit and box') and S(SERVE, BOX, drop=True) == (10.0, 'drop and hit') and S(DROP, SERVE, BOX) == (10.0, 'hit and box'), 'a low hit behind the line into the box across, with and without the drop')
check(how(dict(SERVE, P=[7, 2.5, 1.5]), BOX) is None and how(dict(SERVE, P=[7, 2.5, 1.4]), BOX) == 'hit and box', 'nobody serves from over his waist')
check(how(dict(SERVE, P=[7, 4.0, .9]), BOX) is None and how(dict(SERVE, P=[7, 3.4, .9]), BOX) == 'hit and box' and how(dict(SERVE, P=[7, 4.0, .9], err_m=[.1, 1.0]), BOX) == 'hit and box' and how(dict(SERVE, P=[7, 5.2, .9], err_m=[.1, 9.0]), BOX) is None, 'he stands behind the service line, as well as the reader knows it')
check(how(SERVE, dict(BOX, P=[3, 17.4, 0])) is None and how(SERVE, dict(BOX, P=[3, 17.3, 0])) == 'hit and box' and how(SERVE, dict(BOX, P=[3, 17.4, 0]), drop=True) == 'drop and hit', 'it lands in the box; a serve that is seen with its drop may be a fault')
check(how(SERVE, dict(BOX, P=[6, 14, 0])) is None and how(dict(SERVE, P=[5.6, 2.5, .9]), dict(BOX, P=[6, 14, 0])) == 'hit and box', 'on the other side of the middle, but a server at the middle is not known so well')
check(how(SERVE) is None and how(SERVE, dict(BOX, P=[3, 6, 0]), drop=True) is None and how(SERVE, dict(RETURN)) is None, 'a hit alone, one into the own half, and one that is hit back on the fly are no serve')
t, k = S(BOX); check(k == 'box' and abs(t - (10.9 - 11.4 / 15.4)) < .01 and how(dict(BOX, v_in=[-3, 1.5, -4])) is None and how(dict(BOX, v_in=[-3, 14, -9])) is None, f'only the bounce in the box: the hit is reckoned back from it: {t}')
check(how(dict(BOX, P=[8, 14, 0], v_in=[1, 14, -4])) is None and how(dict(BOX, v_in=[-13, 14, -4])) is None and how(dict(BOX, P=[3, 18, 0])) is None and how(RETURN, dict(DEEP, P=[7, 5, 0])) == 'hit and box' and how(dict(RETURN, P=[3, 13, 1]), dict(DEEP, P=[7, 5, 0])) is None, 'it must come from across, from inside the court; a hit at the net is no serve')
away = dict(DROP, v_in=[0, 6, -5], P=[7, 6.5, 0]); check(how(away, SERVE, BOX) is None and how(turned([DROP])[0], SERVE, BOX) is None and how(dict(DROP, t=8.9), SERVE, BOX) is None, 'a ball that comes in fast before the hit was no drop, nor one on the other half, or one long before it')
check(how(dict(away, P=[7, 2.5, 0]), SERVE, BOX) == how(dict(away, v_in=[0, 4, -5]), SERVE, BOX) == 'hit and box', 'slow by its way or by its speed: one of them can be misread')
short = dict(SERVE, P=[7, 5.0, .9]); check(how(short, BOX) is None and how(short, BOX, before=DROP) == how(DROP, short, BOX) == 'hit and box' and how(short, BOX, before=dict(DROP, P=[7, 4.8, 0])) is None and how(short, BOX, before=dict(DROP, t=8)) is None, 'where the hit is not well known, the bounce before it says how deep the server stands')

check(not rt.let_fall(dict(DROP, kind='racket'), SERVE) and not rt.let_fall(None, SERVE) and rt.let_fall(DROP, SERVE), 'only a ball that bounced was dropped')
back = RETURN; check(rt.let_fall(BOX, back) and how(BOX, RETURN) == how(BOX, back, dict(DEEP, P=[7, 5, 0])) == how(*turned([BOX, back, dict(DEEP, P=[7, 5, 0])])) == 'box' and how(back, dict(DEEP, P=[7, 5, 0])) == 'hit and box', 'a serve that is hit back at once is not taken for a dropped ball, though the return looks like a serve')
check(how(dict(BOX, v_in=[-3, 7.5, -4]), back, dict(DEEP, P=[7, 5, 0])) is None and how(dict(BOX, v_in=[-3, 5.5, -4]), back, dict(DEEP, P=[7, 5, 0])) == 'hit and box' and how(dict(BOX, v_in=[-3, 5.5, -7.5]), back, dict(DEEP, P=[7, 5, 0])) is None, 'a drop at the far end is read with up to 5 m/s; a faster ball, or one from high up, came from the other side')
check(how(dict(BOX, v_in=[-3, 8.0, -7])) == 'box' and how(dict(BOX, v_in=[-1, 6.5, -9])) is None and how(dict(BOX, v_in=[-3, 9.9, -1])) is None, 'no serve flies for more than 1.5 s, and none is hit under the floor'); check(rt.dropped(dict(DROP, v_in=[0, 8, -5])) and rt.dropped(dict(turned([DROP])[0], v_in=[0, -8, -5])) and not rt.dropped(dict(DROP, v_in=[0, -8, -5])), 'only the speed towards the back glass tells it: a drop can be read with any other')
c = E([dict(BOX, t=5.0), dict(RETURN, t=5.6, v_in=[0, 1, 1]), dict(DEEP, t=6.8)]); check(len(c) == 1 and not c[0]['drop'], f'and the hit after it is no serve with its drop: {c}')

# ---- runs: a serve only where the ball was not in play before it
R = runs([*quick, *moved(quick, 7)]); check([r['serve'] for r in R] == [None, (17.0, 'hit and box')] and [r['dead'][0] for r in R] == [15.0, 22.0], f'after a dead ball a low hit into the box is a serve: {R}'); QUICK = rt.runs(seen(quick), 20, 5)
R = runs([*quick[:6], T(14.9, 'racket', 5, 17.5, .9, v=(0, 5, 1)), T(16.0, 'floor', 5.2, 4.5, v=(0, -9, -4)), *moved(RALLY[5:], 3.4)]); check(len(R) == 1 and R[0]['serve'] is None and R[0]['halves'].startswith('nfnf'), f'in play the same hit is no serve: {R}')
R = runs(quick); check(R[0]['serve'] is None, f'at the start of what is seen nobody knows whether it was in play before: {R}')
R = runs([dict(FOURTH, t=5.0), *quick]); check([r['serve'] for r in R][-1] == (10.0, 'hit and box'), f'after a silence it is a serve: {R}'); check([runs([dict(RETURN, t=t), *quick])[-1]['serve'] for t in (7.4, 7.6)] == [(10.0, 'hit and box'), None], 'after a hit and 2.5 s of silence too, and not after less')
check([rt.runs(seen(quick), 20, since)[-1]['serve'] for since in (7.4, 7.6)] == [(10.0, 'hit and box'), None], 'a read that begins with silence')
R = runs([*moved(RALLY[2:], -10), *quick[1:]]); check(R[-1]['serve'][1] == 'box' and R[-1]['halves'][:2] == 'nf', f'a serve of which only the bounce was seen has its half too: {R}')
R = runs([*RALLY, T(17, 'racket', 5, 16, 2), T(18, 'floor', 5, 4, v=(0, -9, -4)), T(18.6, 'racket', 5, 3, 2, v=(0, -5, 1)), T(19.6, 'floor', 5, 15, v=(0, 9, -4)), T(20.2, 'racket', 5, 16, 1, v=(0, 5, 1)), T(21.5, 'racket', 7, 2.5, .9, v=(0, 6, 1)), T(22.4, 'floor', 3, 14, v=(-3, 14, -4))]); check([r['serve'] for r in R][-1] is None and len(R) == 3, f'a dead ball that is played to and fro again is not at rest: {R}')
R = runs(quick[:6], held=[(16.7, 19.0)]); check(R[0]['dead'] == (14.8, 'in a hand') and runs(quick[:6], held=[(14.6, 15.0)])[0]['dead'] == (14.6, 'in a hand') and runs(quick[:6], held=[(16.9, 19.0)])[0]['dead'] is None and runs(quick[:5], held=[(13.9, 15.0)])[0]['dead'] is None, f'a ball that is in a hand within 2.5 s of a bounce was dead soon after it; much later or after a hit it can be another ball: {R}')

# ---- begin and finish
R = runs(RALLY); b = lambda R, s, e, lo, hi: rt.begin(R, s, e, lo, hi); e_ = lambda R, s, e, lo, hi: rt.finish(R, s, e, lo, hi)
check(b(R, 9, 15, 5, 13) == (10.0, 'drop and hit', None) and e_(R, 10, 15, 5, 20) == (15.0, 'a second bounce', None), 'a rally from the serve to the dead ball')
check(b([], 9, 15, 5, 13) == (None, 'no rally was seen', 'after') and b([], 9, 15, 5, 15) == (None, 'no rally was seen', None), 'nothing seen: more is read as long as the rally that was found is not at its end')
fault = [*moved(RALLY[:3], -5), T(6.5, 'floor', 3, 18, v=(0, 4, -4))]; check(b(runs([*fault, *RALLY]), 5, 15, 1, 14)[0] == 10.0 and b(runs([*fault, *moved(RALLY, 1)]), 5, 16, 1, 14)[0] == 11.0, 'the serve before it that did not count is not the start')
toss = [T(5, 'racket', 4, 5, 1, v=(0, 0, 0)), T(6.2, 'floor', 5, 15, v=(0, 5, -4)), T(6.9, 'floor', 5, 17, v=(0, 3, -4))]; check(b(runs([*toss, *RALLY]), 5, 15, 1, 14)[0] == 10.0, 'nor a ball that is handed over the net')
R2 = runs(quick[2:], 20); check(b(R2, 9, 15, 5, 14)[:2] == (None, 'its serve was not seen') and b(R2, 9, 15, 9.1, 14)[2] == 'before' and b(R2, 9, 15, 8.9, 14)[2] is None, 'the serve was not seen: more is read before it when the ball came into the read in play')
R2 = [rt.runs(seen(C), 20, since) for C, since in ((slow, 8), (slow, 7.4), (RALLY, 9), (quick[1:], 7.8), (quick[1:], 7.5))]; no = (None, 'nobody saw what was before its serve', 'before'); check([b(q, 9, 15, 8, 14)[0] for q in R2] == [None, 10.0, 10.0, None, R2[4][0]['serve'][0]] and b(R2[0], 9, 15, 8, 14) == b(R2[3], 9, 15, 7.8, 14) == no and [bool(q[0]['perhaps']) for q in R2] == [True, False, False, True, False], f'a serve without its drop needs some seconds before it, also one of which only the bounce was seen: {R2}')
two = runs([*RALLY, *moved(RALLY, 10)]); check(b(two, 9, 25, 5, 28) == (None, 'two rallies were found as one', None) and b(two, 9, 22, 5, 28)[0] == 10.0 and b(two, 16, 25, 5, 28)[0] == 20.0, 'two rallies in one find; the next one at its end, and one before its start, do not matter')
check(e_(R, 10, 15, 5, 17) == (None, 'nobody saw what came after it', 'after') and e_([], 10, 15, 11, 20) == (None, 'no rally was seen', 'before') and e_([], 10, 15, 10, 20)[2] is None, 'the end needs a look at what comes after it')
R = runs(RALLY[:7]); check(e_(R, 10, 15, 5, 17) == (None, 'it is still in play', 'after') and e_(R, 10, 15, 5, 18) == (None, 'the ball was lost from sight', 'after') and e_(R, 10, 11, 5, 18.3)[2] is None and e_(R, 10, 11, 5, 18.1)[2] == 'after' and e_(runs(RALLY), 10, 11, 5, 18.1)[2] == 'after' and e_(runs(RALLY), 10, 9, 5, 16.9)[2] is None, 'no dead ball: more is read, as long as an end can still be near the one that was found')
R = runs([*RALLY, *moved(quick[2:], 6)]); check(e_(R, 10, 15, 5, 30) == (None, 'the ball is played on after it seemed dead', None), f'it goes on without a serve: the bounce was misread, or it is another ball: {e_(R, 10, 15, 5, 30)}')
check(e_(two, 10, 15, 5, 28) == (15.0, 'a second bounce', None) and e_(two, 16, 25, 5, 30)[0] == 25.0 and e_(runs([*RALLY, *moved(toss, 13)]), 10, 15, 5, 30)[0] == 15.0, 'the next rally has a serve of its own, and a dead ball that is sent back is no rally')

R = runs(RALLY); check([e_(R, 10, e, 5, 30)[:2] for e in (11.1, 10.9)] == [(15.0, 'a second bounce'), (None, 'the players had stopped long before the ball was dead')], 'an end long after the players stopped is of another ball')
R = runs(RALLY[:7], 30); check(R[-1]['dead'] == (14.8, rt.NOT_HIT[6:]) and [e_(R, 10, e, 5, 30)[:2] for e in (17.2, 17.4)] == [(14.8, rt.NOT_HIT[6:]), (None, 'nobody was seen to hit it, but the players play on')] and e_(runs(RALLY), 10, 21, 5, 30)[0] == 15.0, 'that no hit was seen is no proof when the players play on; a second bounce is')

# ---- Eye: what is read, once
asked = []; film = lambda C, held=(): (lambda a, b: (asked.append((round(a, 2), round(b, 2))), dict(frames=[f for f in seen([], held)['frames'] if a <= f['t'] <= b], contacts=[c for c in C if a <= c['t'] <= b]))[1])
eye = rt.Eye(film(RALLY), 2.0, 30.0); p = eye.look(0, 11); q = eye.look(11, 16); check(asked == [(2.0, 11.0), (9.0, 16.0)] and p[:2] == (2.0, 11.0) and q[:2] == (2.0, 16.0) and [c['t'] for c in q[2]['contacts']] == [c['t'] for c in RALLY] and eye.seconds == 16.0 and len(eye.parts) == 1, f'nothing outside of the film, no touch twice, 2 s in common: {asked}')
eye.look(25, 40); check(asked[-1] == (25.0, 30.0) and len(eye.parts) == 2, 'far from the first part it is a part of its own'); eye.look(10, 28); check(asked[-1] == (14.0, 27.0) and len(eye.parts) == 1 and eye.parts[0][:2] == (2.0, 30.0) and [c['t'] for c in eye.parts[0][2]['contacts']] == [c['t'] for c in RALLY], f'the hole between two parts, and they are one: {asked}')

def edge(a, b):      # a read that sees nothing in its first and last 0.9 s, and each touch 0.05 s later when it begins later
    got = film(RALLY)(a, b); return dict(got, contacts=[dict(c, t=c['t'] + .05 * (a > 2)) for c in got['contacts'] if (a <= 2 or c['t'] > a + .9) and (b >= 30 or c['t'] < b - .9)])
for cuts in ([(2, 11), (11, 30)], [(11, 30), (2, 11)], [(2, 10), (14, 30), (10, 14)], [(2, 12.65), (12.65, 30)], [(2, 12.72), (12.72, 30)], [(12.65, 30), (2, 12.65)]):
    eye = rt.Eye(edge, 2.0, 30.0); [eye.look(*c) for c in cuts]; got = eye.parts[0][2]['contacts']; check([c['kind'] for c in got] == [c['kind'] for c in RALLY] and [round(c['t'], 1) for c in got] == sorted(round(c['t'], 1) for c in got), f'a touch at the edge of a read is taken from the other one, and once: {cuts} {[(c["t"], c["kind"]) for c in got]}')

# ---- times: the whole question
for cuts, x in (([(2, 11), (11, 30)], 10), ([(11, 30), (2, 11)], 12)):      # x: where the seam is
    seam = lambda a, b: dict(frames=[dict(t=x + d, how='held') for d in (-.03, .03)], contacts=[T(x - .03, 'racket', 5, 3), T(x - .01, 'floor', 5, 3)] if a <= 2 else [T(x + .03, 'racket', 5, 3), T(x + .05, 'floor', 5, 3), T(x + .2, 'floor', 5, 3)])
    eye = rt.Eye(seam, 2.0, 30.0); [eye.look(*c) for c in cuts]; got = eye.parts[0][2]; check([(round(c['t'] - x, 2), c['kind']) for c in got['contacts']] == [(-.03, 'racket'), (-.01, 'floor'), (.2, 'floor')] and [round(f['t'] - x, 2) for f in got['frames']] == [-.03, .03], f'one touch on both sides of a seam counts once, in both orders, and no picture is lost: {cuts} {got["contacts"]}')
for first_, cuts, x in (((2, 11), [(2, 11), (11, 30)], 10), ((11, 30), [(11, 30), (2, 11)], 12), ((2, 10), [(2, 10), (16, 30), (10, 16)], 9), ((16, 30), [(2, 10), (16, 30), (10, 16)], 17)):      # x: where the seam is; first_: the part that was read before the one beside it
    for good_first in (True, False):
        for d in (-.02, .02):      # the touch lies on one side of the seam or on the other
            for sure_ in (.95, .4):      # the other read saw it as well, or not
                first_read = lambda a, b: first_[0] <= a + .01 and b <= first_[1] + .01; view = lambda a, b: dict(frames=[], contacts=[T(x + d, 'floor', 5, 3, conf=sure_) if first_read(a, b) == good_first else T(x + d + .04 * (1 if d < 0 else -1), 'floor', 5, 3, conf=.4)] if a < x < b else [])
                eye = rt.Eye(view, 2.0, 30.0); [eye.look(*c) for c in cuts]; got = eye.parts[0][2]['contacts']; check(len(got) == 1 and (got[0]['conf'] == .4 or round(got[0]['t'] - x, 2) == d) and got[0]['conf'] == sure_, f'of one touch in two reads the copy that is known better counts, and it is never lost, on both sides of the seam: {cuts} {good_first} {d} {got}')
q = T(10, 'floor', 5, 3, conf=.6); check([rt.better(q, [o]) is o for o in (T(10.1, 'floor', 5, 3), T(9.9, 'floor', 5, 3), T(10.13, 'floor', 5, 3), T(10.1, 'racket', 5, 3), T(10.1, 'floor', 5, 3, conf=.5))] == [True, True, False, False, False] and rt.better(dict(t=10.0), [q]) == dict(t=10.0), 'another touch is not taken for it, nor one that is known worse; a picture stays')
check([c['kind'] for c in rt.beside([T(9.97, 'racket', 5, 3)], [T(10.03, 'floor', 5, 3)])] == ['racket', 'floor'], 'a hit and a bounce are two touches'); check([len(rt.beside([T(9.97, 'floor', 5, 3)], [T(t, 'floor', 5, 3)])) for t in (10.03, 10.2)] == [1, 2], 'two bounces so close together are one')

def ask(C, s, e, held=(), **k): asked.clear(); return rt.times(film(C, held), s, e, **k)
def ask_(C): return rt.Eye(film(C)).look(5, 15)[2]['contacts']


t = ask([*fault, *RALLY], 5.0, 17.0); check((t['serve_t'], t['start'], t['start_sure'], t['end_t'], t['end'], t['end_sure'], t['whole'], t['seen_s']) == (10.0, 'drop and hit', True, 15.0, 'a second bounce', True, True, 5.0), f'a find that begins at the fault and ends 2 s late: {t}')
check(t['read_s'] == round(sum(b - a for a, b in asked), 1) and asked[0] == (1.0, 9.0), f'the seconds that were read: {asked}')
long = [*RALLY[:3], *(c for k in range(12) for c in moved([RETURN, DEEP, THIRD, dict(FOURTH, t=14.3)], 3.4 * k)), *moved([DEAD], 3.4 * 11)]; t = ask(long, 9.5, 52.0); check(t['serve_t'] == 10.0 and t['end_t'] == 52.4 and t['start_sure'] and t['end_sure'] and t['whole'] and t['seen_s'] == 42.4 and 42 < t['read_s'] < 62, f'a long rally is read from end to end: {t} {asked}')
t = ask([c for c in long if c['t'] < 48], 9.5, 52.0); check(t['start_sure'] and not t['end_sure'] and not t['whole'] and t['seen_s'] == 37.3 and t['read_s'] < 66, f'also when its end is not sure: what was seen of it counts: {t}')
t = ask(long[4:], 13.0, 52.0); check(not t['start_sure'] and t['start'] == 'its serve was not seen' and t['serve_t'] == 13.0 and t['end_t'] == 52.4 and t['end_sure'] and not t['whole'] and t['seen_s'] == 39.4, f'and when its start is not sure: {t}')
t = ask([*long[:20], T(long[19]['t'] + .5, 'floor', long[19]['P'][0], long[19]['P'][1], v=(0, 0, -4)), *long[20:]], 9.5, 52.0); check(t['start_sure'] and not t['end_sure'] and t['end'] == 'the ball is played on after it seemed dead' and not t['whole'], f'a dead ball that was seen in the middle: {t}')
pair = [*RALLY, *moved(long, 20)]; t = ask(pair, 9.0, 72.0); check(not t['start_sure'] and t['start'] == 'two rallies were found as one' and t['serve_t'] == 9.0 and not t['whole'], f'two rallies in one find: the start stays as it was, and is not sure: {t}')
t = ask([c for c in pair if c['t'] < 68], 9.0, 72.0); check(not t['start_sure'] and t['serve_t'] == 9.0 and t['start'] == t['end'] == rt.TWO and not t['end_sure'] and not t['whole'] and t['seen_s'] == 37.3, f'the same when its end is not sure, and only the longer of the two rallies counts: {t}')
short = [*RALLY, *moved(RALLY, 14)]; t = ask(short, 9.0, 27.0); check(not (t['start_sure'] and t['end_sure']) and not t['whole'] and t['seen_s'] == 5.0, f'the same when the end is of a rally with its own serve: {t}')
t = ask([*RALLY, *moved(quick[2:], 24)], 14.5, 40.0); check(not t['start_sure'] and not t['end_sure'] and t['start'] == t['end'] == rt.TWO and (t['serve_t'], t['end_t']) == (14.5, 40.0), f'dead near its start, and long after that play again without a serve: the serve of the next rally was not seen: {t}')
t = ask([T(9 + k, 'racket', 5, 16, 1, v=(0, 0, 0)) for k in range(10)], 9.0, 18.0); check(t['seen_s'] == 0.0 and not t['start_sure'], f'somebody who plays with a ball on his own half is no play: {t}')
t = ask([], 9.0, 20.0); check((t['serve_t'], t['end_t'], t['start_sure'], t['end_sure'], t['seen_s']) == (9.0, 20.0, False, False, 0.0) and t['start'] == 'no rally was seen', f'nobody plays: the times stay: {t}'); check(t['read_s'] < 60, 'and it does not read for ever')
t = ask(slow, 9.0, 15.0); check(t['start'] == 'hit and box' and t['whole'], f'nothing was in play before it: {t}')
t = ask([T(8.8, 'racket', 4, 15, 1, v=(0, 0, 0)), *quick[1:]], 9.0, 15.0); check(not t['start_sure'] and t['end_sure'] and t['serve_t'] == 9.0 and t['end_t'] == 15.0 and t['seen_s'] == 6.0, f'the end alone is sure: only what was seen in play counts: {t}')
t = ask(RALLY, 9.0, 15.0, first=8.0, last=17.0); check(min(a for a, _ in asked) == 8.0 and max(b for _, b in asked) == 17.0 and t['start_sure'] and not t['end_sure'], f'the film ends: nobody saw what came after: {t}')

# ---- a time is sure only when the ball proves it: made rallies in which one touch is missing, or one is too many
word = lambda t: (t['serve_t'] if t['start_sure'] else t['start'], t['end_t'] if t['end_sure'] else t['end'], t['whole'], t['seen_s']); UP5 = RALLY[:6]      # UP5: until the third hit, at 13.3
back = [dict(BOX, P=[3, 15, 0]), T(11.5, 'racket', 3, 17, 1, v=(0, 3, 1)), dict(DEEP, P=[7, 5, 0]), *RALLY[5:]]; t = ask(back, 9.5, 15.5); check(t['start_sure'] and t['start'] == 'box' and abs(t['serve_t'] - 10.0) < .3 and t['end_t'] == 15.0, f'the hit of the serve was not seen, and the return lands in the box across: the return is not the serve: {t}'); check(t['whole'] and t['seen_s'] == round(15.0 - t['serve_t'], 1), f'and it is one whole rally from the hit that was reckoned: {t}')
t = ask([BOX, RETURN, dict(DEEP, P=[7, 5, 0]), T(13.4, 'floor', 7, 3, v=(1, -5, -4))], 9.5, 13.5); check(t['whole'] and t['start'] == 'box' and t['end_t'] == 13.4, f'the serve that was not seen counts as one time over the net: {t}')
back = [q if q['t'] < 11 else dict(q, t=q['t'] + .2) for q in back]; t = ask(back, 9.5, 16.0); check(abs(t['serve_t'] - 10.0) < .3 and t['start'] == 'box', f'the same when it is hit back later: {t}')
knocked = [T(9.4, 'floor', 7, 2.5, v=(0, .3, -5)), SERVE, dict(BOX, P=[3, 17.8, 0]), T(11.5, 'racket', 3, 18.5, 1, v=(-2, 6, 1)), T(12.5, 'floor', 6, 5, v=(2, -9, -4)), T(13.2, 'floor', 6, 2.5, v=(1, -4, -3))]; second = moved(RALLY, 8)
for e, C in ((21.5, second), (25.0, second), (25.0, second[:-1]), (25.0, second[1:-1])): t = ask([*knocked, *C], 9.5, e); check(word(t) == (rt.TWO, rt.TWO, False, 5.0 if C[-1]['t'] == 23.0 and e > 23 else 4.3 if e > 23 else 3.5), f'a fault that somebody sends back, and then the serve that counts: also when all of it is one read, and when the end was not seen: {e} {t}')
t = ask([*knocked, *moved(RALLY[2:], 12)], 9.5, 27.0); check(not t['start_sure'] and not t['end_sure'] and not t['whole'], f'nor when the second serve was not seen: {t}')
t = ask(slow, 12.0, 15.5); check(asked[0][0] == 8.0 and word(t) == (10.0, 15.0, True, 5.0) and min(a for a, _ in asked) == 3.0, f'a serve in the first 2.5 s of the read: what was before it is read too, and then it is one: {t} {asked}')
t = ask([dict(RETURN, t=7.8), dict(DEEP, t=9.0), *quick], 12.0, 15.5); check(not t['start_sure'] and t['serve_t'] == 12.0 and t['end_sure'], f'and there the ball was in play: it is none: {t}')
t = ask(quick, 12.0, 15.5, first=8.5); check(t['start'] == 'nobody saw what was before its serve' and not t['start_sure'], f'at the start of the film there is nothing to read: {t}')
rest = lambda by: moved(RALLY[3:], by); t = ask([*UP5, *rest(13)], 9.5, 28.5); check(not (t['start_sure'] and t['end_sure']) and not t['whole'] and t['seen_s'] < 4, f'out of sight for 11 s: nobody knows that it is one rally: {t}')
ball = lambda a, b, step=.5: [dict(t=a + step * k, how='seen', conf=.9) for k in range(int((b - a) / step) + 1)]
def sight(C, F): return lambda a, b: dict(frames=[f for f in F if a <= f['t'] <= b], contacts=[c for c in C if a <= c['t'] <= b])
gap = [*UP5, *rest(6.6)]      # 13.3 and then 18.1: 4.8 s
t, t1 = rt.times(sight(gap, ball(13.3, 18.1)), 9.5, 22.0), rt.times(sight(gap, []), 9.5, 22.0); check(word(t) == (10.0, rt.UNSEEN_END, False, 3.3) and word(t1) == (10.0, 'the ball was lost from sight', False, 3.3), f'4.8 s without a touch: nobody saw play in that time, so only what lies before it is of this serve, and the end after it is not sure, also when the ball itself was seen: {t} {t1}')
frames_ = lambda **k: dict(frames=[dict(q, **k) for q in ball(13.3, 18.1)]); check([rt.hole(frames_(**k), 13.3, 18.1) for k in ({}, dict(how='held'), dict(how='bridged'), dict(conf=.4))] == [False, True, True, True] and rt.hole(dict(frames=ball(1, 8, .1)), 1, 7.5) and not rt.hole(dict(frames=ball(1, 8, .1)), 1, 7.3) and not rt.hole(dict(frames=[]), 1, 5.1) and rt.hole(dict(frames=[]), 1, 5.3), 'a ball that was seen in the air, not in a hand and not reckoned; and never for longer than two flights')
off = [*UP5[:5], T(13.3, 'racket', 4, 2.5, 1, v=(0, -6, 1)), T(14.1, 'floor', 4, 8.2, v=(0, -3, -4)), T(14.7, 'racket', 4, 7, .6, v=(0, -2.5, 1)), T(16, 'floor', 5, 15, v=(0, 7, -4)), T(16.8, 'floor', 5, 17.5, v=(0, 4, -3))]; t = ask(off, 9.5, 15.5); check(word(t)[:2] == (10.0, 'it may have been dead before'), f'the last shot comes back off the net, and somebody sends the dead ball away: {t}')
wall = [*UP5, T(14.1, 'glass', 9.9, 17, 1.5, v=(5, 12, -2)), T(14.5, 'floor', 8.5, 18.5, v=(-3, 6, -4)), T(15.2, 'racket', 8, 19, .8, v=(-2, 3, 1)), T(16.4, 'floor', 5, 5, v=(-1, -8, -4)), T(17.1, 'floor', 5, 2.5, v=(0, -4, -3))]; t = ask(wall, 9.5, 16.5); check(word(t)[:2] == (10.0, 'it may have been dead before') and word(ask([q for q in wall if q['kind'] != 'glass'], 9.5, 16.5))[1] == 17.1 and word(ask([dict(q, conf=.4) if q['kind'] == 'glass' else q for q in wall], 9.5, 16.5))[1] == 17.1, f'the glass on the fly, and then a dead ball that is sent back: {t}')
t = ask([*UP5, wall[6], *RALLY[6:]], 9.5, 15.5); check(t['end_sure'] and t['end_t'] == 15.0, f'the glass right before the end changes it by less than a second: {t}')
netting = [*UP5, fence(14.8, 15), T(15.3, 'racket', 8.5, 16, .9, v=(-2, 4, 1)), T(16.4, 'floor', 4, 5, v=(-2, -9, -4)), T(17.1, 'floor', 4, 2.5, v=(0, -4, -3))]; t = ask(netting, 9.5, 17.5); check(word(t)[:2] == (10.0, 'it may have been played on'), f'the bounce before the fence was not seen, and the winner is hit after it: {t}')
t = ask([*UP5, fence(14.8, 15), T(15.6, 'floor', 6, 16, v=(0, -2, -4))], 9.5, 15.5); check(word(t)[:2] == (10.0, 14.8), f'off the fence onto the floor: dead at the fence: {t}')
edge_ = [*UP5, T(14.5, 'floor', 5, 6, v=(0, 1, -8)), T(16.8, 'floor', 5, 17.5, v=(0, 4, -12)), T(17.6, 'floor', 5, 19, v=(0, 3, -4))]; t = ask(edge_, 9.5, 17.6); check(word(t)[:2] == (10.0, 'it may have been played on'), f'a bounce on the own half, and the ball comes down on the other one in the time of a lob: {t}')
spare = [*UP5, FOURTH, T(15.0, 'racket', 5, 17.5, 1, v=(0, 5, 1)), T(16.2, 'floor', 4, 4, v=(0, -9, -5)), T(17, 'floor', 4, 2, v=(0, -4, -3))]
t = ask(spare, 9.5, 17.0, held=[(14.5, 14.9)]); check(word(t)[:2] == (10.0, 'it may have been dead before') and word(ask(spare, 9.5, 17.0))[:3] == (10.0, 17.0, True), f'a ball in a hand between a bounce and the last shot: a second ball, or the end: {t}')
t = ask([*spare[:7], T(14.6, 'floor', -1.2, 15, v=(0, 1, -4), err=(1.5, .2)), *spare[7:]], 9.5, 17.0); check(word(t)[:3] == (10.0, 17.0, True), f'a ball of the next court beside this one ends nothing: {t}')
t = ask(RALLY[:7], 9.5, 15.5, held=[(15.9, 18.0)]); check(word(t)[1] == 14.8 and t['end'] == 'in a hand', f'the ball is taken in a hand 1.6 s after its last bounce: the end is at most 0.5 s after that bounce: {t}')

t = ask([*UP5, T(13.6, 'glass', 5, 20, 1), *RALLY[6:]], 9.5, 15.5); check(word(t)[1] == 'it may have been dead before', f'1.4 s before the end is too much: {t}')
t = ask([*UP5, T(13.6, 'glass', 5, 0, 1), *RALLY[6:]], 9.5, 15.5); check(word(t)[:3] == (10.0, 15.0, True), f'the glass behind the one who hits it: the ball may come over the net off that: {t}')
t = ask([*UP5, dict(THIRD, t=13.7), *RALLY[6:]], 9.5, 15.5); check(word(t)[:3] == (10.0, 15.0, True), f'one hit that was seen twice is no ball off the net: {t}')
t = ask(RALLY, 9.5, 15.5, held=[(11.0, 11.4)]); check(word(t)[:3] == (10.0, 15.0, True), f'a second ball in a hand, and then more than one shot over the net: nobody plays so with a dead ball: {t}')
t = ask([*UP5, fence(14.8, 19), *moved(RALLY[1:3], 7)], 9.5, 15.5); check(word(t)[:2] == (10.0, 14.8), f'the serve of the next point soon after it is no rest of this one: {t}')
t = ask([*moved(RALLY, -6.6), *RALLY], 8.9, 15.5); check(word(t) == (10.0, 15.0, True, 5.0), f'the end of the rally before it, in the same read, is no second rally: {t}')
t = ask([*RALLY[:7], dict(RETURN, t=21.0, v_in=[0, 0, 1]), *moved(quick[3:], 9.5)], 9.5, 24.5); check(word(t)[:2] == (rt.TWO, rt.TWO), f'the same when only nobody was seen to hit it: {t}')
po = lambda why, last, c, halves='f': rt.played_on(dict(touch=[THIRD, last]), dict(touch=[c], halves=halves), why); own = T(14.5, 'floor', 4, 6, v=(0, 1, -8))
check([po(rt.FENCE, fence(14.8, 19), *q) for q in ((hit(15.3, 16),), (hit(17.4, 16),), (hit(15.3, 16), ''), (drop(15.3, 16),))] == [True, False, False, False] and po(rt.OWN, fence(14.8, 19), hit(15.3, 16)) is False, 'after the fence: a hit, soon, that sends the ball over the net')
check([po(rt.OWN, own, q) for q in (drop(16.8, 17, (0, 4, -9)), drop(17.6, 17, (0, 4, -9)), drop(16.8, 17, (0, 1, -9)), drop(16.8, 5, (0, -4, -9)))] == [True, False, False, False] and not po('a second bounce', own, drop(16.8, 17, (0, 4, -9))), 'after a bounce on the own half: the ball comes to the other half, over the net, in the time of a lob')

for e0 in (13.0, 14.8): t = ask([*moved(RALLY, .5), *moved(long[3:], 6)], e0, 58.0); check(word(t)[1] == 'the ball is played on after it seemed dead' and t['start_sure'], f'dead soon after the found start, and played on without a serve: one of the two is misread, so no end is sure, also not the one near the found end: {t}')

t = ask(RALLY, 14.5, 60.0); check(word(t) == (10.0, 15.0, True, 5.0), f'dead soon after the found start, and the found end is long after it: all of it is read, and nothing was in play there: {t}')
t = ask([*RALLY, *moved(RALLY, 6.2)], 9.5, 15.5); check(word(t) == (10.0, 15.0, True, 5.0), f'the next rally begins after the end: it says nothing about it: {t}')
t = ask([*RALLY, T(42.0, 'racket', 5, 16, 1, v=(0, 0, 1)), T(43.2, 'floor', 5, 4, v=(0, -9, -4)), T(43.9, 'floor', 5, 2, v=(0, -5, -4))], 9.5, 44.5); check(word(t)[1] == 'the ball is played on after it seemed dead' and t['start_sure'], f'one shot long after the dead ball, at the found end: it is not the end of this rally: {t}')
t = ask([*moved(toss, 2), *quick[2:]], 6.5, 15.5); check(not t['start_sure'] and t['end_sure'] and t['end_t'] == 15.0, f'a ball that is handed over before it is no such play: {t}')

# ---- five cases of real films, made again
air = lambda t0, t1, m0, m1, d=6.0: [dict(t=t0 + k / 30, how='coarse', conf=.9, d=d, u=(m0 + (m1 - m0) * k / 30 / (t1 - t0)) / .067 * d, v=0.0) for k in range(int(round((t1 - t0) * 30)) + 1)]      # a ball that moves from m0 to m1 metres across the picture
put_, slow_ = ([dict(q, u=0.0, v=0.0) for q in C] for C in (quick, slow)); near_by = air(10.03, 10.4, 0, 3)
# A: the serve at 7.0 was not seen; the return comes over the net and is hit low behind the line, into the box across
A_ = lambda F, C=put_, s=9.5: rt.times(sight(C, [*F, *near_by]), s, 15.5)
t = A_(air(8.6, 10, 14, 0)); check(word(t) == ('its serve was not seen', 15.0, False, 5.0) and t['serve_t'] == 9.5, f'the ball flew to the one who hits it, right before that: the hit is a return: {t}')
check([A_(F, slow_)['start_sure'] for F in ([], air(8.6, 10, .2, 0), air(8.6, 9.6, 4, 4) + air(9.63, 10, .1, 0), air(8.6, 10, 2, 0), air(6.5, 7.8, 14, 0) + air(7.83, 10, .1, 0))] == [True] * 5, 'the ball was with him, a second ball lay or rolled somewhere, or it flew to him long before')
dead_ = [T(7.9, 'floor', 5, 15, v=(0, 1, -4)), T(8.4, 'floor', 5, 16, v=(0, 1, -4))]; check([ask([*moved(dead_, by), *slow], 9.5, 15.5)['start_sure'] for by in (0, -.5)] == [False, True], 'the ball touched the other half less than 2 s before the hit, dead or not: nobody has it back so soon')
t = ask([*moved(dead_, .5), DROP, *quick], 9.5, 15.5); check(t['start_sure'] and t['start'] == 'drop and hit', f'but a ball that he is seen to drop is another one: {t}')
deep_ = [dict(DROP, v_in=[0, -4.5, -6.5], err_m=[.1, .1]), dict(SERVE, v_in=[0, .9, 1])]; t = ask([*deep_, *quick[1:]], 9.5, 15.5); check(t['start'] == 'its serve was not seen' and t['end_sure'] and rt.chains(seen([*deep_, *quick[1:]]))[0]['drop'] is False and rt.chains(seen([DROP, *quick]))[-1]['drop'] is True and not rt.dropped(dict(DROP, flew=True)), f'a lob that is hit after its bounce was not dropped: {t}')
box_ = [q for q in put_ if q['t'] > 10]; check([rt.times(sight(box_, F), 9.5, 15.5)['start_sure'] for F in ([], air(8.6, 10, 14, 0), air(8.6, 10, .3, 0), air(6.6, 7.9, 14, 0) + air(7.93, 8.5, .1, 0))] == [True, False, True, True], 'the same for a serve of which only the bounce was seen')
check([ask([*D, *quick[1:]], 9.5, 15.5)['start_sure'] for D in (dead_, turned(dead_))] == [False, True], 'the other half is that of the one who returns it, also when only the bounce was seen')
for C, sure_ in ((quick, False), (slow, True), ([dict(DROP, t=8.9), *slow[1:]], False), ([turned([DROP])[0], *slow[1:]], False), ([dict(DROP, v_in=[0, -8, -5]), *slow[1:]], False), ([dict(DROP, v_in=[0, .3, -7.5]), *slow[1:]], False), ([dict(DROP, conf=.4), *slow[1:]], False), (turned(slow), True), (turned(quick), False)):
    t = ask(C, 9.5, 15.5); check((t['start_sure'], t['whole'], t['serve_t'], t['end_t'], t['end_sure']) == ((True, True, 10.0) if sure_ else (False, False, 9.5)) + (15.0, True) and (C is not quick or t['start'] == 'nobody saw the ball bounce before its serve'), f'nothing at all was seen before a low hit into the box: it can be the return of a serve, unless the ball was seen to bounce slowly beside the one who hits it: {t}')
R = rt.runs(seen([*quick, *moved(slow, 7), *moved(RALLY, 14)]), 40, 5); check([r['bounced'] for r in R if r['serve']] == [False, True, True], f'the bounce is asked of each serve: {R}')
cut = ask(quick, 12.0, 15.5); check(cut['start'] == 'nobody saw the ball bounce before its serve' and min(a for a, _ in asked) == 3.0, f'the time before it is read before this is said: {cut} {asked}')
R = rt.runs(seen(quick), 20, 5); check([rt.begin([dict(R[0], serve=(10.0, 'hit and box'))], 9.5, 15, lo, 20)[2] for lo in (8.9, 9.1)] == [None, 'before'], 'more is read when the bounce can lie before the read')
# B: the server bounces the ball at 7.7, takes it again at 8.1, drops it and serves at 10.0
hand = [dict(DROP, t=7.7), dict(SERVE, t=8.1)]
for C, how_ in (([*hand, *RALLY], 'drop and hit'), ([*hand, *slow], 'hit and box'), ([*hand, *quick[1:]], 'box'), ([*hand, dict(SERVE, t=9.0), *RALLY], 'drop and hit')): t = ask(C, 9.5, 15.5); check(t['start'] == how_ and t['start_sure'] and abs(t['serve_t'] - 10.0) < .3 and word(t)[1:] == (15.0, True, round(15.0 - t['serve_t'], 1)), f'the drop of the serve is the last one: {t}')
for C in ([*hand, dict(SERVE, P=[7, 2.5, 1.7]), *quick[1:]], [*hand, *quick[2:]], [*hand, dict(SERVE, P=[7, 6.5, .9]), *quick[1:]]): t = ask(C, 9.5, 15.5); check(not t['start_sure'] and t['serve_t'] == 9.5 and (t['end_t'] == 15.0 if C[2] is not RETURN else t['end'] == rt.UNSEEN_END), f'where the last one was not seen well, nobody knows the start; and when 3.4 s lie before the return, nor the end: {t}')
flight = lambda d, n: rt.serve_of(dict(touch=[SERVE, dict(n, t=10 + d)], end=None, drop=True, before=DROP)); check([bool(flight(*q)) and flight(*q)[1] for q in ((1.5, BOX), (1.6, BOX), (3.0, RETURN), (3.1, RETURN))] == ['drop and hit', 'box', 'drop and hit', False] and rt.serve_of(dict(touch=[SERVE, dict(BOX, t=11.6)], end=None, drop=False, before=None)) is None, 'the hit of a serve is not longer before its bounce, or before the return, than a serve flies')
r = runs([*hand, *quick[1:]])[-1]; check(r['halves'] == 'nfn' and r['touch'][0]['t'] == 10.9 and r['serve'][1] == 'box', f'what he did with the ball before it is no part of the rally: {r}')
long_ago = [*moved(dead_, -3), *quick[:5], dict(SERVE, t=15.6), dict(BOX, t=16.5), dict(RETURN, t=17.1)]; r = runs(long_ago)[-1]; check(r['serve'] == (10.0, 'hit and box') and r['touch'][-1]['t'] == 17.1, f'a ball that was dead before this rally makes no serve of a later shot in it: {r}')
# C: the last shot at 13.3; at about 19 somebody sends the dead ball back; it bounces twice, and the next point begins at 29.3
sent = [T(18.9, 'racket', 5, 16, 1, v=(0, 1, 1)), T(20.0, 'floor', 5, 5, v=(0, -6, -4)), T(20.8, 'floor', 5, 3, v=(0, -4, -3))]
for C in (sent, sent[1:], [dict(q, t=q['t'] + 1.5) for q in sent]):
    for F in ([], ball(13.3, 30)):
        for more in ([], moved(RALLY, 19.3)):
            t = rt.times(sight([*UP5, *C, *more], F), 9.5, 24.0 if not more else 36.0); check(not t['end_sure'] and not t['whole'] and t['seen_s'] < 6, f'a dead ball that is sent back is no play, and the time before it neither: {t}')
            p = dict(serve_t=9.5, end_t=36.0, sure_s=26.0, confidence_whole=.45, evidence=dict(serve=3.0)); q = dict(p, serve_t=t['serve_t'], end_t=t['end_t'], found_s=[9.5, 36.0], times=t); check(fits([q], 0) is not True and fits([dict(q, times=dict(t, start_sure=True, seen_s=10.5))], 0) is True, f'and such a point does not come into the reel as a rally with a sure serve: {t}')
t = rt.times(sight([*UP5, *sent], ball(13.3, 30)), 9.5, 21.0); check(word(t)[:2] == (10.0, 'nobody saw the ball in play just before it'), f'also when the ball was seen all the time: {t}')

# ---- the ball was dead, and somebody plays on with it: none of that belongs to the rally
S_ = lambda t, half, kind='racket', vy=None: T(t, kind, 5, 4 if half == 'n' else 16, 1 if kind == 'racket' else 0, v=(0, vy if vy is not None else -8 if half == 'n' else 8, -4 if kind == 'floor' else 1))      # a touch on a half, of a ball that comes over the net
on_ = lambda t, n, half='f': [S_(t + 1.2 * k, half if k % 2 == 0 else 'fn'[half == 'f']) for k in range(n)]      # n hits, one after the other, on both halves in turn
def last_(C):      # and the ball is dead: two bounces on the other half
    h = 'f' if rt.near(C[-1]) else 'n'; return [*C, S_(C[-1]['t'] + 1, h, 'floor'), S_(C[-1]['t'] + 1.8, h, 'floor', 0)]
check([rt.missed(S_(1, a, k), S_(5, b, 'floor')) for a, k, b in (('n', 'racket', 'f'), ('n', 'floor', 'f'), ('n', 'racket', 'n'), ('n', 'floor', 'n'))] == [0, 1, 1, 2] and rt.missed(S_(1, 'n', 'floor'), S_(5, 'n', 'floor', 0)) == 0, 'so many shots over the net must lie between two touches; none when the ball did not come over it')
for by, n, sure_ in ((3.9, 1, False), (3.9, 2, False), (3.9, 3, True), (3.1, 1, True), (3.3, 1, False), (4.1, 3, True)):
    t = rt.times(sight(last_([*UP5, *on_(13.3 + by, n)]), []), 9.5, 13.3 + by + 1.2 * n + 1); e = round(13.3 + by + 1.2 * (n - 1) + 1.8, 2)
    check(word(t) == ((10.0, e, True, round(e - 10, 1)) if sure_ else (10.0, rt.UNSEEN_END, False, 3.3)), f'nothing flies for longer than 3.2 s: a touch was missed, the rally can have ended there, and a dead ball that is sent back, and once more, proves no play: {by} {n} {t}')
t = rt.times(sight([*UP5, S_(17.2, 'n', 'floor'), S_(18.0, 'n', 'floor', 0)], []), 9.5, 16.5); check(word(t) == (10.0, rt.UNSEEN_END, False, 3.3), f'the same when only the bounce of that ball was seen: {t}')
back_ = [*UP5, *on_(17.0, 4), *on_(24.4, 1, 'n')]; check([rt.breaks(C) for C in (back_[1:], last_(back_)[1:], [*back_[1:], *on_(25.6, 2)])] == [[9], [9], []] and rt.played(dict(touch=back_[1:], serve=None, **{'from': 10.0})) == [(10.0, 20.6)] and rt.breaks([*UP5[1:], *on_(17.0, 2), *on_(21.9, 5)]) == [5], f'it is asked at each such time, and the play up to the next one counts: {rt.breaks(back_[1:])}')
door = lambda t, e: fits([dict(serve_t=t['serve_t'], end_t=t['end_t'], sure_s=e - 9.5, found_s=[9.5, e], confidence_whole=.35, evidence=dict(serve=2.0), times=t)], 0)
for name, C, F, want in (('lost from sight, and play again 7 s later', [*UP5, *last_(on_(20.3, 12))], [], (10.0, 'the ball was lost from sight before it', False, 3.3)), ('the ball rolls for 5 s, and play again', [*UP5, *last_(on_(18.3, 12))], ball(13.3, 18.3), (10.0, rt.UNSEEN_END, False, 3.3)),
                         ('dead, and play again 3.5 s later', [*RALLY, *last_(on_(18.5, 12))], [], (10.0, 'the ball is played on after it seemed dead', False, 5.0))):
    e = C[-1]['t'] + .5; t = rt.times(sight(C, F), 9.5, e); check(word(t) == want and door(t, e) is None, f'{name}: only the stretch that begins with the sure serve is of this rally: {t}')
    t = rt.times(sight([dict(SERVE, P=[7, 2.5, 1.7]), dict(BOX, v_in=[0, 2, -4]), *C[3:]], F), 9.5, e); check(not t['start_sure'] and t['seen_s'] == {'lost': 3.3, 'the ': 15.0, 'dead': 5.0}[name[:4]], f'{name}: when its serve was not seen, nothing after a hole or a dead ball counts either: {t}')
t = rt.times(sight(last_([*UP5[:3], *on_(11.5, 12)]), []), 9.5, 26.5); check(door(t, 26.5) is True and t['whole'], f'and a long rally with a sure serve has the door open: {t}')
t = rt.times(sight([*last_(on_(8.0, 6)), *last_(on_(20.05, 12))], []), 21.7, 36.0); check(t['seen_s'] == 13.3 and t['read_s'] > 24, f'a rally that was over before the found start takes nothing from this one: {t}')
t = rt.times(sight([*UP5[:4], *last_(on_(16.0, 12, 'n'))], ball(11.5, 16.0)), 9.5, 32.0); check(t['start_sure'] and t['seen_s'] == 0.0, f'a serve and its return, and then nothing that was seen as play: what comes later does not begin at the serve: {t}')
was_ = last_([*UP5, *on_(16.8, 1)]); t = ask([*moved([*was_[:-1], dict(was_[-1], v_in=[0, 0, -8])], 3), *moved(quick, 12.2)], 25.25, 28.0); check(t['end_sure'] and t['end_t'] == 27.2 and min(a for a, _ in asked) < 16.3, f'what was not seen of the rally before it says nothing about the end of this one: {t}')
# the ball is turned round on the half where it falls
check([f(hit(1, 15), drop(2.3, y, (0, v, -6))) for y, v in ((4.6, 8.1), (4.6, 6.9))] == ['dead: a hit into the own half', 'lost'] and f(hit(1, 5), drop(2.3, 15.4, (0, -8.1, -6))) == f(drop(1, 15), drop(2.3, 4.6, (0, 8.1, -6))) == 'dead: a hit into the own half' and f(hit(1, 5), drop(2.3, 15.4, (0, 8.1, -6))) == 'on' and f(hit(1, 15), dict(drop(2.3, 4.6), v_in=None)) == 'on' and f(hit(1, 15), drop(5.3, 4.6, (0, 8.1, -6))) == 'lost' and f(hit(1, 15), hit(2.3, 4.6, v=(0, 8.1, -6))) == 'lost', 'a ball that falls on the other half and moves back to the net was hit into the own half there, or comes off the glass: dead. What a server drops is slower')
t = ask([*RALLY[:4], T(12.6, 'floor', 4, 4.6, v=(0, 8.1, -6)), T(13.6, 'racket', 4, 7, .6, v=(0, 3, -3)), T(14.4, 'floor', 4, 9.4, v=(0, 3, -4)), T(15.0, 'floor', 4, 9.6, v=(0, .5, -3))], 9.5, 15.0); check(word(t)[:2] == (10.0, 12.6), f'and the end is there, not where the dead ball is touched again: {t}')
# one touch is one touch, also when one read has it twice
twin = [T(12.54, 'floor', 4, 5, v=(0, -9, -5), out=(0, -7, 4), conf=.85), T(12.48, 'floor', 4, 5, v=(0, -9, -5), conf=.3)]; one_ = [q for q in RALLY if q is not DEEP]
for sure_, x in ((.95, 12.54), (.95, 12.46), (.7, 12.54)):
    for late in (True, False):      # which of the two reads has it twice
        view = lambda a, b: dict(frames=[], contacts=[c for c in [*one_, *(twin if (a > 8) is late else [dict(twin[0], t=x, conf=sure_)])] if a <= c['t'] <= b]); eye = rt.Eye(view); eye.look(5.5, 13.5); eye.look(13.5, 22.0)
        got = [c for c in eye.parts[0][2]['contacts'] if 12.3 < c['t'] < 12.7]; t = rt.times(view, 9.5, 15.5); check(len(got) == 1 and got[0]['conf'] == max(sure_, .85) and word(t) == (10.0, 15.0, True, 5.0), f'a bounce that one read has twice is no second bounce: {sure_} {x} {late} {got} {t}')
q = [T(10, 'floor', 5, 3, conf=.6), T(10.1, 'floor', 5, 3, conf=.9), T(10.2, 'floor', 5, 3, conf=.7), T(10.05, 'racket', 5, 3, conf=.5), T(10.3, 'floor', 5, 3, conf=.2)]; check([(c['t'], c['kind']) for c in rt.beside(q, [])] == [(10.05, 'racket'), (10.1, 'floor'), (10.3, 'floor')] and [c['t'] for c in ask_(q)] == [10.05, 10.1, 10.3] and [d['t'] for d in rt.beside([dict(t=1.0), dict(t=1.01)], [dict(t=1.02)])] == [1.0, 1.01, 1.02], 'the surest one stays, also in a single read, and no picture is taken for a touch')
# a dead ball that is tapped back low, into the box across, is no serve: the bounce before that hit came over the net
for v in (-9, -12):
    t = ask([T(7, 'racket', 3, 16, 1, v=(0, 5, 1)), T(8.6, 'floor', 7, 4, v=(0, v - 2, -4)), T(9.4, 'floor', 7, 2.5, v=(0, v, -4)), dict(SERVE, v_in=[0, -3, 1]), *quick[1:]], 9.5, 15.5); check(t['start'] == 'nobody saw the ball bounce before its serve' and t['serve_t'] == 9.5, f'the second bounce, and then a hit: {t}')
# `busy`: the way of the ball is measured from the place of the hit
far_ = [dict(t=9.5 + k / 30, how='coarse', conf=.9, d=6.0, u=(8 + 3.5 * k / 30) / .067 * 6, v=0.0) for k in range(8)]; close = [dict(t=10 + k / 30, how='coarse', conf=.9, d=6.0) for k in range(5)]
check(rt.busy(dict(contacts=put_, frames=[*far_, *close]), (10.0, 'hit and box'), True) is True and rt.busy(dict(contacts=[c for c in put_ if c['t'] != 10.0], frames=[*far_, *close, dict(close[0], t=10.2, u=0.0, v=0.0)]), (10.0, 'box'), True) is False, 'the ball flew 8 m away from the one who hits it, and was not seen on its last way; without the hit there is only the last picture to go by')
check(rt.busy(dict(contacts=[], frames=[*air(5.0, 7.5, 14, 0), *close]), (10.0, 'box'), True) is False, 'what flew more than 2 s before it says nothing')
# one shot over the net with a dead ball leaves the ball dead: the serve after it needs no silence before it
tap = [T(17.0, 'racket', 5, 16, 1, v=(0, 1, 1)), T(18.0, 'racket', 5, 5, 1, v=(0, -6, 1))]
R = runs([*RALLY, *tap, *moved(turned(slow), 10.2)]); check(R[-1]['serve'] == (20.2, 'hit and box') and R[-2]['halves'][:1] == 'f' and R[-2]['touch'][0]['t'] == 17.0, f'a dead ball that is sent back once: {R}')

# ---- what the seams between the rules hold
r = lambda C, serve=None: dict({'from': C[0]['t'], 'to': C[-1]['t']}, touch=C, serve=serve); check(rt.played(r([*UP5[1:], *moved(RALLY[3:5], 10)])) == [(10.0, 13.3)] and rt.played(r([*UP5[1:], *moved(RALLY[3:], 10)])) == [(10.0, 13.3), (21.5, 25.0)], 'a part of a run in which the ball goes over the net once is no play')
check(e_(two, 10, 25, 5, 28)[:2] == (None, rt.TWO), 'a second rally before the end that was found: nobody knows whose end it is')
keep = rt.begin
for again, what in (((10.05, 'drop and hit', None), True), ((10.3, 'drop and hit', None), 'two reads of it do not agree'), ((None, 'its serve was not seen', None), 'its serve was not seen')):
    n = []; rt.begin = lambda *a: (n.append(1), again if len(n) > 1 else (10.0, 'drop and hit', None))[1]
    try: t = ask(RALLY, 9.5, 15.5)
    finally: rt.begin = keep
    check((t['start_sure'] or t['start']) == what and t['serve_t'] == (10.0 if what is True else 9.5) and t['whole'] is (what is True), f'the start must hold when all of the rally was read: {again} {t}')
check(rt.runs(seen([*quick[:3], T(13.9, 'floor', 5, 6, v=(0, 0, -4)), *moved([THIRD, FOURTH, DEAD], 1.2)]), 20, 5)[0]['halves'] == 'nfn', 'out of sight for a moment, and then on the other half: it was sent over the net there')
half_ = runs([T(14.6, 'floor', 5, 16, v=(0, 9, -5), out=(0, 6, 4)), T(15.2, 'floor', 5, 18, v=(0, 5, -4))]); one = [dict(half_[0], halves='n')]
check(e_(one, 10, 15, 14, 20)[:2] == (15.2, 'a second bounce') and e_(one, 10, 15, 11.3, 20)[0] is None and e_(half_, 10, 15, 14, 20)[0] is None, 'the last shot alone is the end of a rally when the read began in it; not when all before it was read')
t0 = dict(serve=(10.0, 'drop and hit'), perhaps=None, bounced=True, halves='nfn', touch=RALLY[1:], doubt=[], dead=(15.0, 'a second bounce'), **{'from': 10.0, 'to': 15.0}); keep = rt.runs
for far, whole in ((dict(), True), (dict(dead=(15.3, 'a second bounce')), False), (dict(dead=(18.0, 'a second bounce')), False), ({'from': 10.3}, False), ({'from': 13.0}, False), (dict(touch=RALLY[1:3]), False)):
    n = []; rt.runs = lambda *a: (n.append(1), [dict(t0, **(far if len(n) > 4 else {}))])[1]
    try: t = ask(RALLY, 9.5, 15.0)
    finally: rt.runs = keep
    check(t['end_t'] == 15.0 and t['whole'] is whole and ('touch' not in far or t['seen_s'] == 0.0), f'one whole rally is one with these two ends, not one beside them: {far} {t} {len(n)}')

# ---- which rallies are asked, and the colour
pt = lambda a, b, c=.9, w=.9, **k: dict(serve_t=float(a), end_t=float(b), length_s=float(b - a), sure_s=float(b - a), confidence=c, confidence_whole=w, **k)
P = [pt(0, 10.4), pt(20, 31), pt(40, 60), pt(80, 101, .9, .7), pt(120, 160, warm_up=True), pt(200, 240, cut_off=['end']), pt(300, 320)]
check([p['serve_t'] for p in rt.to_ask(P)[0]] == [40, 300, 80, 20] and rt.to_ask(P)[1] == [] and [[p['serve_t'] for p in q] for q in rt.to_ask(P, 2)] == [[40, 300], [80, 20]] and rt.to_ask(P, 0)[0] == [], 'the longest that is surely one rally first; not a short one, one of the warm-up or one that the film cuts')
half = lambda a, b, serve, **k: dict(pt(a, b, **k), evidence=dict(serve=serve)); M = [pt(0, 30, w=.4), pt(40, 60), dict(pt(100, 130), sure_s=12.0), half(133, 158, .5), half(200, 214, 3.0), pt(300, 312, w=.7), pt(400, 430, w=.2)]
check([p['serve_t'] for p in rt.to_ask(M)[0]] == [133, 40, 200, 0, 100, 300, 400], 'by the length that is sure and the odds of one whole rally; also those that come into the reel only when the ball shows it')
import point_finder_rules as pr
check([p['serve_t'] for k, p in enumerate(rt.to_ask(M)[0]) if pr.fits(M, M.index(p))] == [r['serve_t'] for r in pr.reel(M)] == [40, 200, 100, 300], 'the same order as the reel itself')
check(rt.to_learn([pt(20, 27), P[2]]) == [(20.0, 27.0), (45.0, 55.0)] and rt.to_learn([]) == [], 'the colour is learned in the middle of each rally that is asked')

# ---- put and corrected
A = dict(serve_t=43.0, start='drop and hit', start_sure=True, end_t=58.0, end='a second bounce', end_sure=True, whole=True, seen_s=15.0, read_s=20.0); base = [pt(20, 27), dict(pt(40, 60), sure_s=17.0, first_serve_t=40.5), pt(80, 90)]
q = rt.put(base, 1, A); check((q['serve_t'], q['end_t'], q['length_s'], q['sure_s'], q['found_s'], q['found_sure_s']) == (43.0, 58.0, 15.0, 15.0, [40.0, 60.0], 17.0) and q['times'] == {k: A[k] for k in ('start', 'start_sure', 'end', 'end_sure', 'whole', 'seen_s')} and q['first_serve_t'] == 40.5 and base[1]['serve_t'] == 40.0, f'the point has the true times and keeps those that were found: {q}')
q = rt.put(base, 1, dict(A, end_t=60.0, end_sure=False, whole=False)); check(q['sure_s'] == 14.0 and q['end_t'] == 60.0, f'an end that is not sure keeps the sure length of the finder, less what the start took: {q}'); check('first_serve_t' not in rt.put(base, 1, dict(A, serve_t=40.6)), 'the first serve that did not count is the serve now')
for more, key, why in ((dict(serve_t=26.9), 'serve_t', 'start'), (dict(end_t=80.1), 'end_t', 'end')):
    q = rt.put(base, 1, {**A, **more}); check(q[key] == base[1][key] and q['times'][why] == 'it reaches into the point beside it' and not q['times'][f'{why}_sure'] and not q['times']['whole'] and q['times']['seen_s'] == 0.0, f'a time in the point beside it is not taken: {q}')
near_ = [pt(10, 20), pt(25, 36), pt(40, 50)]
for more in (dict(serve_t=19.5, end_t=24.0), dict(serve_t=37.0, end_t=41.0), dict(serve_t=36.0, end_t=36.0, end_sure=False)):
    q = rt.put(near_, 1, {**A, **more}); check((q['serve_t'], q['end_t'], q['length_s'], q['sure_s']) == (25.0, 36.0, 11.0, 11.0) and q['times'] == dict(start=rt.BACKWARDS, start_sure=False, end=rt.BACKWARDS, end_sure=False, whole=False, seen_s=0.0), f'no end before its start: then both stay as they were found: {more} {q}')
check(rt.put(near_, 1, dict(A, serve_t=35.5, end_t=36.0, end_sure=False))['length_s'] == .5, 'a short one is no such thing')
check(rt.put(base[1:2], 0, dict(A, serve_t=1.0))['serve_t'] == 1.0 and rt.put(base[1:2], 0, dict(A, end_t=900.0))['end_t'] == 900.0, 'the first and the last point have none beside them')


class Clock:
    def __init__(self, colours, answers): self.colours, self.answers, self.asked = colours, answers, []
    def learn(self, spans): self.spans = spans; return self.colours
    def times(self, asks, colours, done): self.asked, self.used = asks, colours; [done(k, self.answers(q)) for k, q in reversed(list(enumerate(asks)))]


good = dict(yuv=[1, 2, 3], seen=25, seen_s=1.0, t=5.0); found = lambda q: dict(A, serve_t=q['s'] + 1, end_t=q['e'] - 1); so_far = []; c = Clock([good, None, dict(good, seen=59, seen_s=.98)], found); out, told = rt.corrected(P, c, 3, lambda points, about: so_far.append((points, about)))
check(c.used == [good] and c.asked == [dict(s=40.0, e=60.0), dict(s=300.0, e=320.0), dict(s=80.0, e=101.0)] and c.spans == rt.to_learn([P[2], P[6], P[3]]), f'only a colour that was seen well is used: {c.used}')
check([p['serve_t'] for p in out] == [0, 20, 41, 81, 120, 200, 301] and told['limit'] == 3 and [r['found_s'] for r in told['asked']] == [[40.0, 60.0], [80.0, 101.0], [300.0, 320.0]] and told['over_limit'] == [[20.0, 31.0]] and P[2]['serve_t'] == 40.0 and out[0] is P[0], f'each point at its place, and what was asked in the order of the film: {told}')
check(set(told['asked'][0]) == {'found_s', 'serve_t', 'end_t', 'start', 'end', 'start_sure', 'end_sure', 'read_s'} and [(len(a['asked']), sum('times' in p for p in Q)) for Q, a in so_far] == [(1, 1), (2, 2)], 'after each answer but the last the points so far are told')
c = Clock([None, None], None); out, told = rt.corrected(P[:3], c); check([p.get('times', {}).get('start') for p in out] == [None, rt.NO_BALL, rt.NO_BALL] and [(p['serve_t'], p['end_t']) for p in out] == [(p['serve_t'], p['end_t']) for p in P[:3]] and not c.asked and told['limit'] is None, f'no colour: nothing changes, and it says so: {told}')
out, told = rt.corrected(P[:3], Clock([good], lambda q: dict(why=rt.FAILED + 'exit 1'))); check(out[2]['serve_t'] == 40.0 and told['asked'][1]['start'] == told['asked'][1]['end'] == rt.FAILED + 'exit 1' and not told['asked'][1]['start_sure'], f'a read that fails: the times stay, with the reason: {told}')
broke = dict(why=rt.FAILED + 'exit 137'); c = Clock([broke, broke], None); out, told = rt.corrected(P[:3], c); check([a['start'] for a in told['asked']] == [broke['why']] * 2 and told['no_colour'] == 2 and not c.asked and out[2]['serve_t'] == 40.0 and not out[2]['times']['start_sure'], f'the reads for the colour broke: that is an error, and not a film without the colour: {told}')
c = Clock([None, broke], None); told = rt.corrected(P[:3], c)[1]; check([a['start'] for a in told['asked']] == [broke['why'], rt.NO_BALL] and told['no_colour'] == 1, f'each rally says what happened to it: {told}')
c = Clock([dict(why='no court camera'), None], None); told = rt.corrected(P[:3], c)[1]; check([a['start'] for a in told['asked']] == [rt.NO_BALL] * 2 and 'no_colour' not in told, f'a time without a camera is no error: {told}')
c = Clock([broke, good], found); told = rt.corrected(P[:3], c)[1]; check(c.used == [good] and len(c.asked) == 2 and told['no_colour'] == 1 and all(a['start_sure'] for a in told['asked']), f'the colour of another rally is used, and the answer says how many reads broke: {told}')
c = Clock([good], found); check(rt.corrected(P[:1], c) == (P[:1], dict(limit=None, asked=[], over_limit=[])) and not hasattr(c, 'spans'), 'nothing to ask: no read at all')

# ---- Clock: the processes
TOOL = """import json, os, signal, sys, time
d, q = os.path.dirname(os.path.abspath(__file__)), json.loads(sys.stdin.readline()); me = os.path.join(d, str(q['s']))
open(me + '.on', 'w').close(); print('a word of a library')
def end(*_): open(me + '.end', 'w').close(); raise SystemExit(143)
signal.signal(signal.SIGTERM, end); at_once = len([n for n in os.listdir(d) if n.endswith('.on')]) - len([n for n in os.listdir(d) if n.endswith('.off')])
if q['how'] == 'break': sys.exit('it broke')
if q['how'] == 'empty': sys.exit(0)
if q['how'] == 'late': print(json.dumps(dict(said=1))); sys.exit(4)
if q['how'] == 'deaf': signal.signal(signal.SIGTERM, signal.SIG_IGN); open(me + '.deaf', 'w').close()
time.sleep(60 if q['how'] in ('hang', 'deaf') else .4); open(me + '.off', 'w').close(); print(json.dumps(dict(said=dict(q, at_once=at_once, caps=os.environ.get('OMP_NUM_THREADS')))))
"""
with tempfile.TemporaryDirectory() as d:
    tool = os.path.join(d, 'tool.py'); open(tool, 'w').write(TOOL); clean = lambda: [os.remove(os.path.join(d, n)) for n in os.listdir(d) if n != 'tool.py']
    log = []; clock = rt.Clock(dict(film='f', how='fine'), 2, log.append); check(clock.tool == [sys.executable, '-I', os.path.join(HERE, 'rally_times.py')], 'a process of this file'); clock.tool = [sys.executable, '-I', tool]
    got = {}; was = os.environ.get('OMP_NUM_THREADS'); os.environ['OMP_NUM_THREADS'] = '7'
    try: clock.many([dict(s=k, **({'how': h} if h else {})) for k, h in enumerate((None, None, 'break', 'empty', None, 'late'))], got.__setitem__)
    finally: os.environ.pop('OMP_NUM_THREADS') if was is None else os.environ.update(OMP_NUM_THREADS=was)
    check(got[5]['why'].startswith(rt.FAILED + 'exit 4'), f'an answer of a process that broke is none: {got[5]}'); check(sorted(got) == [0, 1, 2, 3, 4, 5] and got[0]['film'] == 'f' and got[4]['s'] == 4 and got[0]['caps'] == '1' and max(got[k]['at_once'] for k in (0, 1, 4)) <= 4, f'each has its answer, whatever a library prints: {got}')
    check(got[2] == dict(why=rt.FAILED + 'exit 1: a word of a library\nit broke') and got[3]['why'].startswith(rt.FAILED + 'exit 0'), f'one that breaks, and one that says nothing, say why, and the others go on: {got}')
    clean(); got = {}; a = time.time(); rt_procs = rt.Clock(dict(how='fine'), 1); rt_procs.tool = clock.tool; rt_procs.many([dict(s=k) for k in range(3)], got.__setitem__); check([got[k]['at_once'] for k in range(3)] == [1, 1, 1] and time.time() - a > 1.2, f'one at a time when there is one process: {got}')
    for how in ('hang', 'deaf'):
        clean(); keep, rt.GRACE = rt.GRACE, 1.0 if how == 'deaf' else 15.0; a = time.time()
        def stop(k, t):
            while not os.path.exists(os.path.join(d, '1.deaf' if how == 'deaf' else '1.on')) and time.time() - a < 30: time.sleep(.02)
            time.sleep(.3); raise SystemExit(143)
        try: clock.many([dict(s=0), dict(s=1, how=how)], stop); rc = 0
        except SystemExit as e: rc = e.code
        finally: rt.GRACE = keep
        check(rc == 143 and time.time() - a < 25 and os.path.exists(os.path.join(d, '1.end')) == (how == 'hang'), f'what ends the tool ends the reads too, and waits for them, but not for ever: {how} {rc}')
    seen_ = []; clock.many = lambda asks, done: (seen_.append(asks), [done(k, a) for k, a in enumerate(answers)])
    answers = [dict(good), None, dict(why='x')]; check(clock.learn([(1, 2), (3, 4), (5, 6)]) == answers and seen_[-1][1] == dict(what='colour', s=3, e=4) and log[-1].endswith('seen in 1 of 3 rallies'), f'the colours: {log}')
    answers = [dict(good), dict(why=rt.FAILED + 'exit 9')]; check(clock.learn([(1, 2), (3, 4)]) == answers and log[-1].endswith('seen in 1 of 2 rallies, 1 could not be read, such as: ' + rt.FAILED + 'exit 9'), f'and which reads broke: {log[-1]}')
    answers = [dict(A), dict(why='no')]; got = {}; clock.times([dict(s=0.0, e=8.0), dict(s=100.0, e=110.0)], [dict(good, t=30.0), dict(good, t=90.0)], got.__setitem__); check([q['colour']['t'] for q in seen_[-1]] == [30.0, 90.0] and seen_[-1][1]['what'] == 'times' and got[0] == A and 'the rally from 100.0 to 110.0 s: no' in log[-1] and '43.0 (drop and hit) to 58.0 (a second bounce)' in log[-2], f'each with the colour that is nearest in time: {log[-2:]}')

    pauses = rt.Pauses(clock); answers = [[True, 'in play'], [False, 'in a hand'], dict(why=rt.FAILED + 'exit 9')]; got = {}; pauses.many([(1.0, 5.0), (11.0, 15.0), (21.0, 25.0)], got.__setitem__)
    check(got == {0: (True, 'in play'), 1: (False, 'in a hand'), 2: (False, rt.FAILED + 'exit 9')} and seen_[-1] == [dict(what='pause', s=1.0, e=5.0), dict(what='pause', s=11.0, e=15.0), dict(what='pause', s=21.0, e=25.0)] and log[-3] == 'the ball from 1.0 to 5.0 s: in play' and log[-1].endswith('exit 9'), f'the pauses side by side; a process that breaks says no: {got} {log[-3:]}')
    at = lambda w, h, n: rt.at_once(dict(w=w, h=h), n); check([at(3840, 2160, 4), at(3840, 2160, 1), at(1920, 1080, 4), at(1920, 1080, 16), at(2160, 3840, 4), at(7680, 4320, 4)] == [1, 1, 4, 4, 1, 1] and at(2560, 1440, 4) == 2 and rt.at_once(None, 4) == rt.at_once({}, 4) == 1, 'of a 4K film one pause at a time, of a smaller one more; and nobody knows the size: as of a 4K film')

    big, small = dict(w=3840, h=2160), dict(w=1920, h=1080); check([rt.most(big, 16), rt.most(big, 5), rt.most(big, None), rt.most(None, None), rt.most(small, None), rt.most(big, 0), rt.most(small, 16), rt.most(None, 16), rt.most({}, 3), rt.most(dict(w=2560, h=1440), 16)] == [8, 5, 8, 8, None, 0, 16, 8, 3, 16], 'of a 4K film 8 pauses at most, whatever computer reads it')

    # the process itself, with a stand-in for the reader
    CODE = """import json, os, sys, time, types
sys.path.insert(0, sys.argv[1]); mod = lambda n, **k: sys.modules.__setitem__(n, types.SimpleNamespace(**k))
import ball_joins, rally_times as rt
class Ball:
    def __init__(self, *a, **k): self.a = a, k
    def colour(self, a, b): print('a word'); return dict(yuv=[1, 2, 3], seen=40, t=(a + b) / 2, film=self.a[0][0], threads=self.a[1]['threads'], floor=self.a[0][1])
    def __call__(self, a, b): return a == 10.0, f'{a} to {b}'
    def window(self, a, b, colour):
        if colour == 'hang': open(sys.argv[2], 'w').close(); time.sleep(60)
        if colour == 'none': raise RuntimeError('no court camera')
        if colour == 'break': raise RuntimeError('broke')
        return dict(frames=[], contacts=[])
ball_joins.Ball = Ball; mod('cv2', setNumThreads=lambda n: None); mod('court_file', load_court=lambda f, need_exact: (f, need_exact)); mod('point_finder', Floor=lambda c, size: [c, size])
rt.main()
"""
    q = dict(film='F', court='C', size=[4, 3], turned=[], wrap=[], t0=0.0, ffmpeg='ff', threads=2, first=0.0, last=99.0, s=10.0, e=20.0); on = os.path.join(d, 'on')
    def child(**more): p = subprocess.run([sys.executable, '-c', CODE, HERE, on], input=json.dumps({**q, **more}) + '\n', stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60); return p.returncode, p.stdout.strip().split('\n')[-1], p.stderr
    def talk(**more):
        p = subprocess.Popen([sys.executable, '-c', CODE, HERE, on], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True); p.stdin.write(json.dumps({**q, **more}) + '\n'); p.stdin.flush(); return p
    p = talk(what='colour'); said = p.stdout.readlines(); p.stdin.close(); rc = p.wait(30); check(rc == 0 and json.loads(said[-1])['said'] == dict(yuv=[1, 2, 3], seen=40, t=15.0, film='F', threads=2, floor=[['C', True], [4, 3]]), f'the colour, with the exact court and the size of the film: {said}'); p.stdout.close(); p.stderr.close()
    p = talk(what='pause'); said = json.loads(p.stdout.readlines()[-1])['said']; p.stdin.close(); p.wait(30); check(said == [True, '10.0 to 20.0'], f'a pause: {said}'); p.stdout.close(); p.stderr.close()
    p = talk(what='times', colour='x'); said = json.loads(p.stdout.readlines()[-1])['said']; p.stdin.close(); p.wait(30); check(said['start'] == 'no rally was seen' and said['serve_t'] == 10.0, f'the times: {said}'); p.stdout.close(); p.stderr.close()
    p = talk(what='times', colour='none'); said = json.loads(p.stdout.readlines()[-1])['said']; p.stdin.close(); p.wait(30); check(said == dict(why='no court camera'), f'a time without a camera is a normal answer: {said}'); p.stdout.close(); p.stderr.close()
    p = talk(what='times', colour='break'); said = p.stdout.read(), p.stderr.read(); p.stdin.close(); rc = p.wait(30); check(rc == 1 and 'broke' in said[1], f'any other error is one: {rc}'); p.stdout.close(); p.stderr.close()
    for how in ('the pipe', 'the signal'):
        if os.path.exists(on): os.remove(on)
        p = talk(what='times', colour='hang'); a = time.time()
        while not os.path.exists(on) and time.time() - a < 30: time.sleep(.02)
        p.stdin.close() if how == 'the pipe' else p.send_signal(signal.SIGTERM); rc = p.wait(30); check(rc == 143 and time.time() - a < 35, f'{how} ends it: {rc}'); p.stdin.close(); p.stdout.close(); p.stderr.close()

print(f'ok {N} checks')
