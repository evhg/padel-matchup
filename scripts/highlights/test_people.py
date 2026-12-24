"""Tests of people.Finder.frame: which boxes are players, with the looser rule for a near player whom a picture edge cuts. No model runs.
usage: python3 test_people.py"""
import types
import numpy as np
import people

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


MID, SIDE, LOW, FAR = [800, 400, 1000, 900], [2, 400, 180, 900], [800, 500, 1000, 1078], [2, 300, 60, 420]
TOP = [800, 2, 1000, 900]


def frame(box, pose, shirt=1.0, exact=True, **k):
    f = people.Finder.__new__(people.Finder); f.det = f.m = None
    f.poses = lambda img, bs: [np.concatenate([np.zeros((17, 2)), np.full((17, 1), pose)], 1) for _ in bs]
    keep = people.detect, people.colours, people.court.at
    people.detect = lambda *a: [np.array(box + [0.9], float)]
    people.colours = lambda img, kp, b: (np.zeros(9), np.array([shirt, 0, 0]))
    people.court.at = lambda t: types.SimpleNamespace(exact=exact, zone=lambda b: 'far' if b[3] < 450 else 'near')
    try: return [p['loose'] for p in f.frame(None, 1.0, **k)]
    finally: people.detect, people.colours, people.court.at = keep


for b in (SIDE, LOW):
    check(frame(b, 0.25, loose=True) == [True] and frame(b, 0.39, loose=True) == [True], 'a weak pose at the edge is held, and marked')
    check(frame(b, 0.15, loose=True) == [], 'hardly any pose: nobody')
    check(frame(b, 0.6, loose=True) == [False], 'a good pose and a clear shirt: an ordinary box')
    check(frame(b, 0.6, shirt=0.0, loose=True) == [True], 'no clear shirt: marked')
    check(frame(b, 0.25) == [] and frame(b, 0.25, exact=False, loose=True) == [], 'only for the tracker, and only with the exact court')
check(frame(MID, 0.25, loose=True) == [] and frame(MID, 0.6, shirt=0.0, loose=True) == [False], 'in the middle of the picture the full rule stays')
check(frame(FAR, 0.25, loose=True) == [], 'a far box at the edge too')
check(frame(TOP, 0.25, loose=True) == [] and frame(TOP, 0.6, shirt=0.0, loose=True) == [False], 'a box that only the top edge cuts has its feet in the picture: the full rule stays')
print('ok', CHECKS, 'checks')
