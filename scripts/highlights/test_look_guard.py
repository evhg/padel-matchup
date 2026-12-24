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
L = G.looks([track(WHITE), track(BLACK), track(WHITE)], 0, G.scale([x for t in right for x in t], NEAR), True)
check(not any(p for _, _, p in L) and min(v for _, v, _ in L) > 0.5, L[:3])

# partners in like shirts: blind, and no name is judged
black2 = [track(BLACK), track(BLACK + [0.09, 0, 0])]
check(G.check(black2, [0, 1], 0, 1, NEAR) == (False, [[], []]), 'two in black at the far end')
check(G.scale([x for t in right for x in t], np.array([0.06, 0.0, 0.01])) is None, 'two in black at the near end: no direction')
check(G.scale([x for t in right for x in t[:9]], NEAR) is None, 'nine pictures of both are too few')
check(G.scale(track(WHITE) + track(BLACK, [f + 1 for f in F]), NEAR) is None, 'never together in one picture')
mid, d, gap = G.scale([x for t in right for x in t], NEAR)
check(abs(gap - 0.35) < 0.02 and d[0] > 0.99 and abs(mid[0] - 0.625) < 0.02, (mid, d, gap))
check(G.scale([x for t in right for x in t], -NEAR)[1][0] < -0.99, 'the near end gives the direction')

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
print('ok', CHECKS, 'checks')
