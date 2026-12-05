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

print('ok', CHECKS, 'checks')
