"""Tests of balllink.py: a long way of the ball that is no parabola is cut in two for a replay, and nothing that passes without the cut changes. All balls are made up.
It needs numpy. A Python without it leaves everything out and says so.
usage: python3 test_balllink.py"""
import json, os, subprocess, sys, tempfile
try: import numpy as np
except ImportError:
    print('ok 0 checks, WITHOUT numpy: the joining of the ball was not checked'); sys.exit(0)
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); os.environ.pop('NOBODY', None)
import balllink as B, last_shot

CHECKS = 0
def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


def film(*ways, n=140):
    """The candidates of a clip. A way: (first picture, [(x, y), ...], peak, [on a body, 0 or 1, for each place]). A place that two ways share is one candidate."""
    C = np.full((n, 6, 8), np.nan)
    for f0, pts, peak, body in ways:
        for i, (x, y) in enumerate(pts):
            k = int(np.isnan(C[f0 + i, :, 0]).argmax())
            if not (C[f0 + i, :k, :2] == (x, y)).all(1).any(): C[f0 + i, k] = [x, y, peak, 50, 0, 8, 0, body[i] if body else 0]
    return C


def lob(n=48):
    """A ball that goes up and comes down towards the camera: 12 m away at first, 4 m nearer each second."""
    t = np.arange(n) / 30; z = 12 - 4 * t; return [(960 + 850 * .1 * a / b, 600 - 850 * (8 * a - 4.9 * a * a - .7) / b) for a, b in zip(t, z)]


spans = lambda fl: sorted((tr[0][0], tr[-1][0], len(tr)) for tr, _ in fl)
link = lambda C: sum(B.link(C), [])      # what a replay reads: the flights and the ways beside them
over = lambda q: q['res'] - 3.5 - .02 * q['travel']
plain = lambda q: {k: v for k, v in q.items() if k != 'cut'}      # the numbers of a path, without the mark of a half
whole = lambda C: [(i, 0) for i in range(len(C)) if np.isfinite(C[i, 0, 0])]


def squares(P):
    t = np.arange(len(P)); return sum(((np.polyval(np.polyfit(t, P[:, j], 2), t) - P[:, j]) ** 2).sum() for j in (0, 1))


# A lob, up and down: one parabola does not fit it, two do
P = lob(); C = film((20, P, 200, None)); q = B.quality(C, whole(C)); fl = link(C)
check(over(q) > 1 and B.ball_like(q), 'the lob fails for its smoothness alone')
check(len(fl) == 2 and sum(len(tr) for tr, _ in fl) == 48 and spans(fl)[0][0] == 20 and spans(fl)[1][1] == 67 and spans(fl)[0][1] + 1 == spans(fl)[1][0], 'it is kept as two flights, and no place is lost or in both')
check(all(over(z) <= 0 and plain(z) == B.quality(C, tr) for tr, z in fl), 'each half passes the test of its own, and has its own numbers')
best = min(range(6, 43), key=lambda i: squares(np.array(P[:i])) + squares(np.array(P[i:])))
check(spans(fl)[0][2] == best, 'the cut is where two parabolas leave the least over')
check(spans(link(C)) == spans(fl), 'the same candidates give the same flights')
check(B.link(C)[0] == [], 'for everything but a replay it is no flight, as it always was')

marks = lambda fl: sorted((tr[0][0], z.get('cut')) for tr, z in fl); check(marks(fl) == [(20, 'end'), (20 + best, 'start')], 'each half says at which of its ends the path was cut')

# The same lob goes over a player at the far end who swings and does not touch it: the ball flew on, so the cut in the air is no shot
f, x, y = 20 + best, *P[best]; arm = [[[x, y + 40, .9]] * 10 + [[x + max(-60, min(60, 220 * (g - f) / 30)), y, .9]] + [[x, y + 40, .9]] * 6 for g in range(0, 140, 2)]
man = lambda *box, **k: {'f': list(range(0, 140, 2)), 'box': [list(box)] * 70, **k}; tr = {'fps': 30.0, 't0': 0.0, 'far': [2], 'players': {'0': man(300, 550, 460, 950), '1': man(1400, 550, 1560, 950), '2': man(x - 30, y - 10, x + 30, y + 130, kp=arm)}}
ask = lambda fl: last_shot.ball_replay(tr, fl, 30.0, 0.0, .5, 67 / 30 + .1, 0.0, 4.5)
both = B.one_ball(C, fl)[0]; got = ask([plain(z) for z in both]); check(got[0] and got[0]['hit'] == round(f / 30, 2), ('without the marks it is a shot at the cut', got)); check(ask(both) == (None, 'no shot is seen at the end of the rally'), ('with them it is none', ask(both)))

# A bounce in the middle: the cut is at the bounce
V = [(300 + .5 * i, 500 - 2 * abs(50 - i)) for i in range(101)]; C = film((5, V, 200, None))
check(over(B.quality(C, whole(C))) > 1, 'a bounce is no parabola')
check(len(link(C)) == 2 and abs(spans(link(C))[1][0] - 55) <= 1, 'the two flights meet where the ball bounces')

# A ball that flies on and away: it is no parabola either, but nothing happens on its way, so it stays one flight
O = [(300 + 1400 * i / (i + 12), 700 - 500 * i / (i + 12)) for i in range(40)]; C = film((20, O, 200, None)); H = B.halves(C, whole(C))
check(over(B.quality(C, whole(C))) > 0 and all(over(B.quality(C, h)) <= 0 for h in H) and B.quality(C, whole(C))['travel'] > max(B.quality(C, h)['travel'] for h in H), 'the whole fails, both halves pass, and the ball ends further away than each half goes')
check(spans(link(C)) == [(20, 59, 40)] and 'cut' not in link(C)[0][1], "a ball that flies on is not cut in the air")
# ... but a half that lies on a body is not hidden in the whole: a replay leaves such a flight out (last_shot.py), and the mean of the whole would pass there
k = len(H[0]); on = lambda n: B.link(film((20, O, 200, [1] * n + [0] * (40 - n))))[1]; most = int(.55 * k)      # the first n places on a body: at `most` the half has .55 at most
for n, want in ((k, 2), (most + 1, 2), (most, 1)): fl = on(n); check(len(fl) == want, f'{n} of the {k} places of a half on a body: {want}'); check(n == most or (B.quality(film((20, O, 200, [1] * n + [0] * (40 - n))), whole(C))['body'] <= .55 < fl[0][1]['body'] and marks(fl) == [(20, 'end'), (20 + k, 'start')]), 'the whole would pass, its half does not; the halves are marked')
back = [1 if i >= k else 0 for i in range(40)]; C = film((20, O, 200, back)); half = B.quality(C, whole(C)[k:]); check(half['body'] == 1 and B.ball_like(half) and len(B.link(C)[1]) == 2, 'the same for the second half')
check(len(link(film((20, lob(42), 200, None)))) == 2, "a ball that comes back a part of its way is cut: it ends nearer to its start than its longer half goes")

# A way that swings to and fro: it fails, and so do both halves. A half is not cut again
S = [(400 + 4 * i, 500 + 12 * np.sin(2 * np.pi * i / 18)) for i in range(56)]; C = film((10, S, 200, None)); tr = B.grow(C, [(30, 0), (31, 0), (32, 0)], set())
check(len(tr) == 56 and B.ball_like(B.quality(C, tr)) and all(over(B.quality(C, h)) > 0 for h in (tr, *B.halves(C, tr))), 'the whole and both halves fail for their smoothness')
check(link(C) == [], 'nothing of it is kept')
asked = []; halves = B.halves; B.halves = lambda C, tr: asked.append(len(tr)) or halves(C, tr); link(C); B.halves = halves
check(asked == [56], f'a half that fails is not cut again, nor the whole: {asked}')
# ... also when the other half is good and stays: 16 places straight on, then a wave
S = [(150 + 5 * i, 500 + (18 * (1 - np.cos(4.5 * np.pi * (i - 15) / 54)) if i > 15 else 0)) for i in range(70)]; C = film((10, S, 200, None)); H = B.halves(C, whole(C))
check([len(h) for h in H] == [33, 37] and over(B.quality(C, H[0])) <= 0 < over(B.quality(C, H[1])) and all(over(B.quality(C, h)) <= 0 for h in B.halves(C, H[1])), 'the second half fails, and its own halves would pass')
asked = []; B.halves = lambda C, tr: asked.append(len(tr)) or halves(C, tr); fl = link(C); B.halves = halves
check(asked == [70] and marks(fl) == [(10, 'end')] and spans(fl) == [(10, 42, 33)], f'it is not cut again: {asked} {spans(fl)}')
# ... nor when another path runs into it from outside: only a half that is mostly new is kept
def runs_into(old, new):
    """`link` when a second path starts outside, `new` places long, and runs over the last `old` places of the failed half."""
    way = [(600 + 9 * i, 200 + 3 * i) for i in range(new)]; C2 = film((10, S, 200, None), (85, way, 200, None)); tr = H[1][len(H[1]) - old:] + [(85 + i, 0) for i in range(new)]
    B.grow = lambda C, sd, used: tr if sd[0][0] >= 85 else grow(C, sd, used); B.halves = lambda C, t: [t[:i], t[i:]] if (i := t.index((85, 0)) if (85, 0) in t else 0) else halves(C, t)
    keep = B.smooth; B.smooth = lambda q: q['n'] not in (70, 37, old + new)
    try: return spans(B.link(C2)[1])
    finally: B.grow, B.halves, B.smooth = grow, halves, keep
grow = B.grow; check(runs_into(12, 10) == [(10, 42, 33), (85, 94, 10)], f'the old places give no half, the new ones do: {runs_into(12, 10)}')

# One half is a ball, the other one not: the good half alone
W = [(400 + 4 * i, 500.0) for i in range(30)] + [(520 + 4 * i, 640 + 30 * (-1) ** i) for i in range(16)]; C = film((10, W, 200, None)); i = len(B.halves(C, whole(C))[0]); grow = B.grow; B.grow = lambda C, sd, used: whole(C)
check(over(B.quality(C, whole(C)[:i])) <= 0 < over(B.quality(C, whole(C)[i:])), 'one half is smooth')
fl = link(C); B.grow = grow
check({s for s in spans(fl)} == {(10, 9 + i, i)}, 'only the smooth half is kept')

# A half on a body goes the way of every path on a body
P = [(.6 * x, .6 * y) for x, y in lob(45)]; cut = len(B.halves(film((20, P, 200, None)), [(20 + i, 0) for i in range(45)])[0]); slow = lambda q: q['travel'] / q['n'] < 9; C = film((20, P, 200, [1] * (cut - 9) + [0] * (54 - cut)))      # .6: further away, so it is slower in the picture
check(B.ball_like(B.quality(C, whole(C))) and B.quality(C, whole(C))['body'] <= .55 < B.quality(C, whole(C)[:cut])['body'] and slow(B.quality(C, whole(C)[:cut])), 'the first half lies on a body, the whole does not')
grow = B.grow; B.grow = lambda C, sd, used: whole(C); check({s for s in spans(link(C))} == {(20 + cut, 64, 45 - cut)}, 'the half on a body is dropped')
os.environ['NOBODY'] = '1'; check(len(link(C)) == 2, 'NOBODY=1 asks nothing about bodies, of halves too'); del os.environ['NOBODY']; B.grow = grow

# The least length: a path that has no two halves of MINLEN places is dropped whole, and no half is ever shorter
Z = [(300 + 10 * i, 500 - 30 * abs(5 - i)) for i in range(12)]
for n, want in ((11, []), (12, [6, 6])):
    C = film((10, Z[:n], 200, None)); check([len(h) for h in B.halves(C, whole(C))] == want, f'a path of {n} places has the halves {want}')
C = film((10, Z[:11], 200, None)); grow = B.grow; B.grow = lambda C, sd, used: whole(C)
check(B.ball_like(B.quality(C, whole(C))) and over(B.quality(C, whole(C))) > 0 and link(C) == [], 'a path of 11 places that is not smooth gives nothing'); B.grow = grow
E = [(300 + 10 * i, 500.0) for i in range(30)] + [(600, 540), (610, 580)]; C = film((10, E, 200, None))
check([len(h) for h in B.halves(C, whole(C))] == [26, 6], 'two places that are off at the end take six with them, not two')

# The limits of a path, one by one: at the limit it passes, just past it it does not
ok = {'n': 6, 'travel': 22, 'fill': .6, 'body': .55, 'res': 3.94}; q = lambda **k: {**ok, **k}
check(B.ball_like(ok) and not any(B.ball_like(q(**k)) for k in ({'n': 5}, {'travel': 21.9}, {'fill': .59}, {'body': .56})), 'places, way, gaps and body')
check(B.ball_like(q(body=1, travel=110, n=12)) and not B.ball_like(q(body=1, travel=109, n=12)) and not B.ball_like(q(body=1, travel=110, n=13)), 'on a body only a long and fast way is a ball')
check(B.smooth(ok) and not B.smooth(q(res=3.95)) and B.smooth(q(res=5.5, travel=100)), 'a longer way may leave more over')

# The second look: another flight can have taken places since, so the path is asked again as it is now
def twice(C, first, then):
    """`link` when each seed grows into `first` at the first look and into `then` at the second."""
    seen = set(); grow = B.grow; B.grow = lambda C, sd, used: then if sd[0] in seen else seen.add(sd[0]) or first
    try: return spans(link(C))
    finally: B.grow = grow

C = film((20, lob(), 200, None)); check(set(twice(C, whole(C), whole(C)[:20])) == {(20, 39, 20)}, 'a path that is smooth now is one flight')
check(set(twice(C, whole(C), whole(C)[:8])) == {(20, 27, 8)}, "also when it is too short for a cut")
P = [(.6 * x, .6 * y) for x, y in lob()]; C = film((20, P, 200, None)); check(B.ball_like(B.quality(C, whole(C)[:45])) and not B.ball_like(B.quality(C, whole(C))) and twice(C, whole(C)[:45], whole(C)) == [], 'a path that fails for another reason now is not cut')

# What passes today is not cut and does not change
A = [(300 + 9 * i, 600 - 14 * i + .25 * i * i) for i in range(40)]; C = film((30, A, 200, None)); B.halves = None
check(spans(B.link(C)[0]) == [(30, 69, 40)] and B.link(C)[1] == [], 'one parabola is one flight, and nobody asks for a cut'); B.halves = halves
# ... also when a path that must be cut is found first and goes through one of its places
x, y = lob()[24]; T = [(x + 11 * (i - 10), y + 3 * (i - 10)) for i in range(21)]; C = film((20, lob(), 250, None), (34, T, 40, None)); fl = link(C)
check(spans(B.link(C)[0]) == [(34, 54, 21)], 'the straight ball keeps all its places, and it is the only flight')
check(len(fl) == 3 and sum(len(tr) for tr, _ in fl) == 21 + 47 and len({p for tr, _ in fl for p in tr}) == 68, 'the cut lob takes what is left: no place is in two flights')

# The file that a job writes
with tempfile.TemporaryDirectory() as d:
    G = [(300 + 11 * i, 900 - 9 * i) for i in range(20)]; C = film((20, lob(), 200, None), (30, G, 40, None), (100, G, 40, None)); np.savez(d + '/c.npz', cand=C, t0=3.0, fps=30.0)
    r = subprocess.run([sys.executable, HERE + '/balllink.py', d + '/c.npz', d + '/b.npz'], capture_output=True, text=True); check(r.returncode == 0 and r.stdout.startswith('flights 2 frames with the ball 40 of 140 flights for a replay 4\n'), r.stderr + r.stdout)
    z = np.load(d + '/b.npz'); own = lambda k: [(f['f0'], f['f1'], f['own']) for f in json.loads(str(z[k]))]
    check(own('flights') == [(30, 49, 20), (100, 119, 20)] and np.isfinite(z['path'][:, 0]).nonzero()[0].tolist() == [*range(30, 50), *range(100, 120)], 'the flights and the path of the ball have no lob, and it takes no picture from them')
    check(own('flights_for_replay') == [(20, 19 + best, best), (30, 49, 0), (20 + best, 67, 48 - best), (100, 119, 20)], 'a replay gets both halves too, in order, and there the better ball has the picture')
    check([f.get('cut') for f in json.loads(str(z['flights_for_replay']))] == ['end', None, 'start', None] and all('cut' not in f for f in json.loads(str(z['flights']))), 'the file says which two are the halves of a cut, and the flights have no such word')
    check(all(np.array_equal(z[k], v, equal_nan=True) for k, v in (('cand', C), ('t0', 3.0), ('fps', 30.0))), 'the candidates and the clock go with it')
print('ok', CHECKS, 'checks')
