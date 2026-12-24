"""Tests of who.pair_first on made-up looks: the fault of the films of 3 and 4 December 2026, where the join by look
gave one track to two people of different pairs and two tracks to one person. usage: python3 test_who_pairs.py"""
import numpy as np
import who

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


rng = np.random.default_rng(3)
base = {'a1': np.array([0.0, 0, 0, 0]), 'a2': np.array([4.0, 0, 0, 0]), 'b1': np.array([0.0, 4, 0, 0]), 'b2': np.array([0.0, 0, 4, 0])}
late_a2 = np.array([0.4, 0, 3.6, 0])        # a2 after the phone fell: the light changed, and now a2 looks like b2
persons, truth = [], []
clip = 0
for kind in ['A'] * 4 + ['B'] * 4 + ['A'] * 3 + ['B'] * 2:
    late = clip >= 8
    for who_ in (('a1', 'a2') if kind == 'A' else ('b1', 'b2')):
        look = late_a2 if (who_ == 'a2' and late) else base[who_]
        persons.append((clip, None)); truth.append(who_)
        pm_ = look + rng.normal(0, 0.2, 4)
        persons[-1] = (clip, pm_)
    clip += 1
persons.append((clip, None)); truth.append('b1')       # a clip with one near person
pm = [p[1] + 0 for p in persons[:-1]] + [base['b1'] + rng.normal(0, 0.2, 4)]
persons = [(c, None) for c, _ in persons]
# the far pair of each clip: the other pair, seen smaller (its own looks, a little noisier)
far = {}
for c in range(clip):
    kind = 'A' if (c < 4 or 8 <= c < 11) else 'B'
    other = ('b1', 'b2') if kind == 'A' else ('a1', 'a2')
    far[c] = tuple(base[o] * 0.8 + rng.normal(0, 0.3, 4) for o in other)

check(sum(len({truth[k] for k in c}) == 1 for c in (who.pair_first(persons, pm) or [])) < 4, 'with the near pairs alone, the late clips go to the wrong group')
cl = who.pair_first(persons, pm, far)
check(cl is not None and len(cl) == 4, cl)
check(all(len({truth[k] for k in c}) == 1 for c in cl), [[truth[k] for k in c] for c in cl])
check(sorted(truth[c[0]] for c in cl) == ['a1', 'a2', 'b1', 'b2'], [truth[c[0]] for c in cl])
check(sum(len(c) for c in cl) == len(persons), 'every person is in a track')
for c in cl:                                               # the two people of one clip are never in one track
    clips = [persons[k][0] for k in c]; check(len(clips) == len(set(clips)), clips)

# The old join by look alone (as in main: average linkage, two of one clip never together) on the same people:
# it mixes a2 and b2, which is the fault this guards.
cl0 = [[k] for k in range(len(persons))]
def cdist(a, b):
    if {persons[k][0] for k in a} & {persons[k][0] for k in b}: return np.inf
    return float(np.mean([np.linalg.norm(pm[i] - pm[j]) for i in a for j in b]))
while len(cl0) > 4:
    dd, i, j = min(((cdist(cl0[i], cl0[j]), i, j) for i in range(len(cl0)) for j in range(i + 1, len(cl0))), key=lambda x: x[0])
    if not np.isfinite(dd): break
    cl0[i] = cl0[i] + cl0[j]; del cl0[j]
check(any(len({truth[k] for k in c}) > 1 for c in cl0), 'the old join is expected to mix two people here')

check(who.pair_first([(0, None), (0, None)], [np.zeros(4), np.ones(4)]) is None, 'one clip with a pair: not enough')
# A key's near pair of each clip decides the groups, even where the looks would split them otherwise.
kn = {c: ('A' if (c < 4 or 8 <= c < 11) else 'B') for c in range(clip)}
cl = who.pair_first(persons, pm, None, kn)
check(cl is not None and all(len({truth[k] for k in c}) == 1 for c in cl), [[truth[k] for k in c] for c in (cl or [])])
check(who.pair_first(persons, pm, None, {c: 'A' for c in range(clip)}) is None, 'a key with one pair only: no answer')


# The weight of the look against the colours (LOOK_W), with the sizes measured on the film of 3 December 2026: the shirt
# colour keeps the two men of a pair 2.1 apart (spread 0.33 a clip); the look keeps them 11.9 apart, but the player on
# one side of the court looks 14 more like "that side" than like himself. The players change sides from clip to clip.
def mixed(w, seed):
    rng = np.random.default_rng(seed)
    dirn = rng.normal(0, 1, 32); dirn /= np.linalg.norm(dirn)
    side_look = rng.normal(0, 1, 32); side_look *= 14.0 / np.linalg.norm(side_look)
    look = {'a1': np.zeros(32), 'a2': dirn * 11.9, 'b1': rng.normal(0, 4, 32), 'b2': rng.normal(0, 4, 32) + dirn * 11.9}
    colour = {'a1': np.array([0.0, 0]), 'a2': np.array([2.1, 0]), 'b1': np.array([0, 3.0]), 'b2': np.array([2.1, 3.0])}
    ps, pm_, truth_, kn_ = [], [], [], {}
    for c in range(14):
        kind = 'A' if c in (0, 1, 2, 3, 7, 8, 9) else 'B'; kn_[c] = kind; side = rng.integers(2)
        for j, p in enumerate(('a1', 'a2') if kind == 'A' else ('b1', 'b2')):
            ps.append((c, None)); truth_.append(p)
            pm_.append(np.concatenate([colour[p] + rng.normal(0, 0.33, 2), (look[p] + side_look * (j == side) + rng.normal(0, 1.8, 32)) * w]))
    return sum(len({truth_[k] for k in c}) > 1 for c in who.pair_first(ps, pm_, None, kn_))


check(sum(mixed(who.LOOK_W, s) > 0 for s in range(40)) == 0, f'LOOK_W {who.LOOK_W}: a track holds two people')
check(sum(mixed(0.3, s) > 0 for s in range(40)) >= 10, 'the old weight 0.3 is expected to give one track to two people here')

# AH36: who.validate_answer_pairs refuses stale answers whose track order mixes opponents into an observed near pair.
pl4 = [{'id': 'p0'}, {'id': 'p1'}, {'id': 'p2'}, {'id': 'p3'}]
tm4 = [{0: 0, 1: 0, 2: 1, 3: 1}]
check(who.validate_answer_pairs({'0': 'p0', '1': 'p1', '2': 'p2', '3': 'p3'}, pl4, tm4, [(0, 1), (2, 3)], 4) is None, 'valid pair answer')
check(who.validate_answer_pairs({'0': 'p0', '1': 'p2', '2': 'p1', '3': 'p3'}, pl4, tm4, [(0, 1), (2, 3)], 4) is not None, 'stale swapped answer refused')
check(who.validate_answer_pairs({'0': 'p0', '1': 'p0'}, pl4, tm4, [(0, 1)], 4) is not None, 'duplicate player id refused')
# The far names of one clip from its voices (look, colour, man/woman).
FV = who.far_verdict
check(FV((0.02, 0.3)) == (False, 0) and FV((0.02, 0.3), alone=False) == (False, 0), 'without the exact court one voice names nobody')
check(FV((0.02, 0.3), alone=True) == (True, 1) and FV((0.02, -0.3), alone=True) == (True, -1), 'on the exact court one clear voice does')
check(FV((0.02, 0.114), alone=True) == (False, 0), 'two players in black: 0.114 is the most that their colour voice said')
check(FV((0.02, 0.238), alone=True)[0], 'a light and a dark shirt: 0.238 is the least')
check(FV((-0.06, 0.8), alone=True) == (False, 0) and FV((0.02, 0.8, -0.4), alone=True) == (False, 0), 'a voice that disagrees takes the names away')
check(FV((0.06, 0.08), alone=True) == (True, 1) and FV((0.06, 0.08)) == (True, 1), 'two voices that agree, as before')
check(FV((0.0, 0.02, 0.7), alone=True) == (True, 1) and FV((0.0, 0.02, 0.5), alone=True) == (False, 0), 'man/woman alone')
check(FV((0.0, 0.0), alone=True) == (False, 0), 'silence')
check(FV((0.0, 0.13), alone=True) == (False, 0) and FV((0.0, 0.16), alone=True) == (True, 1) and FV((0.13, 0.0), alone=True) == (False, 0), 'one voice that is not clear: two in black give 0.06 to 0.11')
# one voice is enough only where both people of the clip are proven on the floor, in half of their pictures or more, and there is a camera all the time
check(who.floor_share([True] * 5 + [False] * 5) and not who.floor_share([True] * 4 + [False] * 5), 'half of the pictures')
check(not who.floor_share([True] * 9 + [None]) and not who.floor_share([]), 'no camera at one of them; nobody')
# a box at one place in many pictures is a thing, but not one that is proven on the floor
still, walker = [[100.0, 200.0, 140.0, 300.0]] * 30, [[200.0 + 40 * k, 200.0, 240.0 + 40 * k, 300.0] for k in range(30)]
thing, many = who.things(still + walker, [False] * 60)
check(thing[:30].all() and not thing[30:].any() and set(many[:30]) == {30} and set(many[30:]) == {1}, (thing, many))
check(not who.things(still + walker, [True] * 60)[0].any() and who.things(still + walker, [None] * 60)[0][:30].all(), 'a player who waits is no thing; without a camera nothing is proven')
check(not who.things(still[:25], [False] * 25)[0].any(), '25 pictures are not many')
wait = [[500, 500, 540, 600]] * 40      # a player who waits has the most pictures of all: the poster comes after, and it stays in the list
thing, many = who.things(wait + still, [True] * 40 + [False] * len(still))
check(who.still_boxes(wait + still, thing, many) == [[float(v) for v in still[0]]], who.still_boxes(wait + still, thing, many))
print('ok', CHECKS, 'checks')
