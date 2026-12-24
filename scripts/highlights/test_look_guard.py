"""Tests of look_guard.py on made-up shirts. usage: python3 test_look_guard.py"""
import numpy as np
import look_guard as G

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


rng = np.random.default_rng(5)
WHITE, BLACK = np.array([0.80, 0.5, 0.5]), np.array([0.45, 0.5, 0.52])      # far shirts behind the net: closer together than at the near end
NEAR = np.array([0.95, 0.5, 0.5]) - np.array([0.2, 0.5, 0.52])              # white minus black at the near end
F = list(range(0, 240, 4))


def track(shirt, frames=F, haze=lambda f: 0.0, noise=0.02):
    return [(f, shirt + [haze(f), 0, 0] + rng.normal(0, noise, 3)) for f in frames]


def swapped(lo, hi, haze=lambda f: 0.0):
    """Two tracks that stand on each other's player from frame lo to hi."""
    w, b = track(WHITE, haze=haze), track(BLACK, haze=haze)
    return [[y if lo <= y[0] <= hi else x for x, y in zip(p, q)] for p, q in ((w, b), (b, w))]


right = [track(WHITE), track(BLACK)]
check(G.check(right, [0, 1], 0, 1, NEAR) == (True, [[], []]), 'right names stay')
check(G.check(right, [1, 0], 0, 1, NEAR) == (True, [[(0, 236)], [(0, 236)]]), 'names the wrong way round go for the whole clip')
check(G.check(right, [-1, 1], 0, 1, NEAR) == (True, [[], []]), 'a track without a name has nothing to lose')
check(G.check(right, [2, 1], 0, 1, NEAR)[1] == [[], []], 'a name of the other pair is not judged here')

# a swap for a part of the clip: the name goes there, and only there
sees, bad = G.check(swapped(80, 140), [0, 1], 0, 1, NEAR)
for st in bad:
    check(sees and len(st) == 1 and abs(st[0][0] - 80) <= 4 and abs(st[0][1] - 140) <= 4, bad)
# a short one of 0.27 s (3 pictures) passes: the limit of the window; one of 0.8 s does not
check(G.check(swapped(80, 88), [0, 1], 0, 1, NEAR)[1] == [[], []], 'three pictures of 7 do not turn a median')
check(all(st for st in G.check(swapped(80, 104), [0, 1], 0, 1, NEAR)[1]), '0.8 s is found')

# haze moves both shirts: the pair in one picture still tells them apart
haze = lambda f: 0.35 if 80 <= f <= 160 else 0.0
hazy = [track(WHITE, haze=haze), track(BLACK, haze=haze)]
check(G.check(hazy, [0, 1], 0, 1, NEAR)[1] == [[], []], 'haze takes no name when both are in the picture')
check(all(st and abs(st[0][0] - 100) <= 4 for st in G.check(swapped(100, 150, haze), [0, 1], 0, 1, NEAR)[1]), 'and a swap in the haze is found')

# one player alone in the picture: a weak contrary look is not enough, a clear one is
alone = track(WHITE, F[:30]) + track(BLACK + [0.13, 0, 0], F[30:])             # look about -0.25
check(G.check([alone, track(BLACK, F[:30])], [0, 1], 0, 1, NEAR)[1][0] == [], 'a single look of -0.25 takes no name')
alone = track(WHITE, F[:30]) + track(BLACK, F[30:])
st = G.check([alone, track(BLACK, F[:30])], [0, 1], 0, 1, NEAR)[1][0]
check(len(st) == 1 and abs(st[0][0] - 120) <= 4 and st[0][1] == 236, st)
# a third body in the picture: no pair (nobody knows which one is the partner), so the shirt alone speaks
L = G.looks([track(WHITE), track(BLACK), track(WHITE)], 0, G.scale(right, NEAR), True)
check(not any(p for _, _, p in L) and min(v for _, v, _ in L) > 0.5, L[:3])

# partners in like shirts: blind, and no name is judged
black2 = [track(BLACK), track(BLACK + [0.09, 0, 0])]
check(G.check(black2, [0, 1], 0, 1, NEAR) == (False, [[], []]), 'two in black at the far end')
check(G.scale(right, np.array([0.06, 0.0, 0.01])) is None, 'two in black at the near end: no direction')
check(G.scale([t[:9] for t in right], NEAR) is None, 'nine pictures of both are too few')
check(G.scale([track(WHITE), track(BLACK, [f + 1 for f in F])], NEAR) is None, 'never together in one picture')
mid, d, gap = G.scale(right, NEAR)
check(abs(gap - 0.35) < 0.02 and d[0] > 0.99 and abs(mid[0] - 0.625) < 0.02, (mid, d, gap))
check(G.scale(right, -NEAR)[1][0] < -0.99, 'the near end gives the direction')

# without a scale the votes of the near model speak
votes = lambda lo, hi: [(f, -3.9 if lo <= f <= hi else 3.9) for f in F]
sees, bad = G.check(black2, [0, 1], 0, 1, NEAR, [votes(80, 140), votes(1, 0)])
check(not sees and bad == [[(80, 140)], []], bad)
check(G.check(right, [0, 1], 0, 1, NEAR, [votes(80, 140), votes(80, 140)])[1] == [[], []], 'with a scale the shirt decides')

# a track with hardly a picture says nothing
check(G.wrong([(0, -1.0, True), (4, -1.0, True)]) == [] and G.wrong([]) == [], 'two pictures')
check(G.wrong([(f, -1.0, True) for f in (0, 4, 8)]) == [(0, 8)], 'three do')

# take_out: the samples between the last good look and the first good one after it (samples come twice as often as looks)
fs = list(range(0, 41, 2)); seen = list(range(0, 41, 4))
check([[fs[i] for i in part] for part in G.take_out(fs, [(12, 20)], seen)] == [[10, 12, 14, 16, 18, 20, 22]], G.take_out(fs, [(12, 20)], seen))
check(G.take_out(fs, [(0, 40)], seen) == [list(range(21))] and G.take_out(fs, [], seen) == [], 'the whole track, and nothing')

# goes_on: a second tracklet starts on the same body just before the first one ends
walk = lambda lo, hi, dx=0, cut=0: [(f, [f + dx, 300, f + dx + 80, 540 - cut]) for f in range(lo, hi + 1, 2)]
check(G.goes_on(walk(0, 114), walk(108, 286)) and G.goes_on(walk(108, 286, cut=130), walk(0, 114)), 'also when one box is half a body')
check(not G.goes_on(walk(0, 114), walk(108, 286, dx=60)), 'two bodies side by side')
check(not G.goes_on(walk(0, 130), walk(108, 286)), 'together for longer: two tracks of one body are not joined here')
check(not G.goes_on(walk(0, 100), walk(108, 286)) and not G.goes_on(walk(0, 113), [(f + 1, b) for f, b in walk(108, 286)]), 'no picture in common')
# two equal shirts with noise in the colour: no scale, whatever the near end says. (A median of differences that are all turned the same way first made a gap of the noise)
flat = lambda c, sigma, seed, n=F: [(f, np.array(c) + r.normal(0, sigma, 3)) for r in [np.random.default_rng(seed)] for f in n]
for sigma in (0.05, 0.10, 0.15, 0.20, 0.25):
    got = [G.scale([flat([0.4, 0.5, 0.5], sigma, 2 * k), flat([0.4, 0.5, 0.5], sigma, 2 * k + 1)], [0.2, 0.0, 0.0]) for k in range(100)]
    check(got == [None] * 100, f'noise {sigma}: {sum(x is not None for x in got)} of 100 pairs in equal shirts pass')
few = [flat([0.4, 0.5, 0.5], 0.2, 2 * k, F[3 * (k // 2):][:3]) for k in range(8)]
check(G.scale(few, [0.2, 0.0, 0.0]) is None, 'nor many short tracks')
light = lambda a, b: [(f, np.array([a if f < 120 else b, 0.5, 0.5]) + rng.normal(0, 0.02, 3)) for f in F]
check(G.scale([light(0.50, 0.28), light(0.28, 0.50)], [0.22, 0.0, 0.0]) is None, 'equal shirts that change from the sun to the shade')
check(all(G.scale([flat([0.80, 0.5, 0.5], 0.10, 2 * k), flat([0.45, 0.5, 0.52], 0.10, 2 * k + 1)], NEAR) for k in range(100)), 'a white and a black shirt with noise have their scale')
# a difference of 0.14 is not enough, at either end: two in black have up to 0.14 (IMG_7705)
check(G.scale([flat([0.40, 0.5, 0.5], 0.02, 1), flat([0.26, 0.5, 0.5], 0.02, 2)], [0.3, 0.0, 0.0]) is None and G.scale([flat([0.60, 0.5, 0.5], 0.02, 3), flat([0.30, 0.5, 0.5], 0.02, 4)], [0.14, 0.0, 0.0]) is None, '0.14')
# the light at this end turns the direction round: the names cannot be checked, neither the right ones nor the swapped ones
for a, b, near in (([0.35, 0.46, 0.51], [0.55, 0.50, 0.49], [0.15, -0.10, 0.05]), ([0.40, 0.46, 0.50], [0.55, 0.50, 0.48], [0.03, -0.12, 0.15]), ([0.35, 0.5, 0.57], [0.60, 0.5, 0.5], [0.50, 0.0, 0.08])):
    for nm in ([0, 1], [1, 0]):
        check(G.check([flat(a, 0.02, 5), flat(b, 0.02, 6)], nm, 0, 1, near) == (False, [[], []]), (a, b, near, nm))
# a window of pairs that is a little on the side of the partner is wrong: right names give +0.32 or more
check(G.wrong([(f, -0.2, True) for f in F[:5]]) == [(0, 16)] and G.wrong([(f, 0.2, True) for f in F[:5]]) == [], 'a mild swap')

# breaks: after a hole, after the other player came close, and after the other player went out of the picture, nobody knows who it is
body = lambda x, fr: [(f, [x(f), 300, x(f) + 80, 540]) for f in fr]
E = list(range(0, 240, 2)); stay, off = (lambda f: 100), (lambda f: 700)
check(G.breaks(body(stay, E), [body(off, E)]) == [238], 'far apart, and always there: only the end')
check(G.breaks(body(stay, [f for f in E if not 60 <= f < 80]), [body(off, E)]) == [58, 238] and G.breaks(body(stay, [f for f in E if not 60 <= f < 70]), [body(off, E)]) == [238], 'a hole of 0.7 s, and one of 0.4 s')
meet = lambda f: 700 - 600 * max(0.0, 1 - abs(f - 120) / 40)      # it comes to the same place at 120 and goes away again
check(G.breaks(body(stay, E), [body(meet, E)]) == [126, 238], G.breaks(body(stay, E), [body(meet, E)]))
check(G.breaks(body(stay, E), [body(off, E[:50])]) == [98, 238] and G.breaks(body(stay, E), []) == [238], 'the other one goes out of the picture; alone all the time')
# unchecked: from the break to the first window of pairs that says the right name
pair, gone = [(f, 0.9, True) for f in F], lambda *lost: [(f, 0.9, f not in range(*lost)) for f in F]
left = lambda L, s, o: [s[i][0] for i in G.unchecked(L, s, o)]
check(left(pair, body(stay, E), [body(off, E)]) == [] and left([], body(stay, E), [body(off, E)]) == E, 'pairs all along; no picture that can say it')
check(left(gone(132, 180), body(stay, E), [body(meet, E)]) == list(range(128, 180, 2)), left(gone(132, 180), body(stay, E), [body(meet, E)]))
check(left(gone(132, 180), body(stay, E), [body(off, E)]) == [], 'nobody came near: the name of before holds')
check(left([(f, 0.9 if f <= 126 else -0.9, True) for f in F], body(stay, E), [body(meet, E)]) == list(range(128, 240, 2)), 'pairs that say the partner are no check')
check(left([(f, 0.9, f < 132 or f in (200, 204)) for f in F], body(stay, E), [body(meet, E)])[-1] == 238, 'two pairs are no window')
# the swapped player who is alone in mild haze: a single look of -0.43 takes no name, the missing check does
sw = [(f, WHITE) for f in F[:12]] + [(f, BLACK + [0.10, 0, 0]) for f in F[12:]]; other = [(f, BLACK) for f in F[:12]]; sc = G.scale([sw, other], NEAR)
check(G.check([sw, other], [0, 1], 0, 1, NEAR) == (True, [[], []]) and left(G.looks([sw, other], 0, sc, True), body(stay, F), [body(meet, F[:12])]) == F[12:], '6.4 s')
# few frames and much noise: a difference that is not many times its own error is no difference
DARK, NOISY = np.array([0.40, 0.5, 0.5]), []
for seed in range(300):
    r = np.random.default_rng(seed); q = [[(f, DARK + r.normal(0, 0.3, 3)) for f in range(0, 48, 4)] for _ in range(2)]; NOISY.append(G.scale(q, [0.2, 0, 0]) is None)
check(all(NOISY), ('equal shirts in 12 noisy frames', NOISY.count(False)))
# the two ends must agree on the direction in all three numbers, not only on its sign: 0.19 apart, but 39 degrees away from the near end's direction
check(G.scale([[(f, DARK + [0.15, 0.12, 0]) for f in range(0, 240, 4)], [(f, DARK) for f in range(0, 240, 4)]], [0.2, 0, 0]) is None, 'the direction')
check(G.scale([[(f, DARK + [0.18, 0.05, 0]) for f in range(0, 240, 4)], [(f, DARK) for f in range(0, 240, 4)]], [0.2, 0, 0]) is not None, '16 degrees are near enough')

print('ok', CHECKS, 'checks')
