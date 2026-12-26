"""Tests of score_readers.py on planted players: no film, no detector. Standard library only (tests/point-finder.test.ts runs them in CI).

usage: python3 -I test_score_readers.py        (the last and only line is "ok <n> checks")
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import score_readers as sr

N = 0


def check(cond, what):
    global N
    assert cond, what
    N += 1


# ---- the end and the side of a serve
body = lambda x, y, cut=False, score=0.9, hidden=False: (x, y, 1.0, cut, score, 0.4, hidden)
turn = lambda P: [(10 - p[0], 20 - p[1], *p[2:]) for p in P]      # the same players, seen from the other end
serve = lambda x: [body(3 if x > 5 else 7, 7.5), body(x, 1.5), body(2.5, 17), body(7.5, 16.5)]      # the near pair serves from x: one at the net, one at the back; the receivers are at the back
film = lambda P, n=8: ([float(t) for t in range(n)], [P] * n)
check([sr.who_serves(serve(8)), sr.who_serves(turn(serve(8)))] == [1, -1], 'the pair with one player at the net serves')
flat = [body(3, 3), body(7, 3), body(3, 17), body(7, 17)]; both = [body(3, 7), body(7, 2), body(3, 13), body(7, 18)]; up = [body(3, 7), body(7, 7), body(3, 17), body(7, 17)]
check([sr.who_serves(p) for p in (flat, both, up, [])] == [0, 0, 0, 0], 'all at the back, one of each pair at the net, both at the net, nobody: that is no serve')
for x, side in ((8, 'right'), (2, 'left')):
    q = [sr.form(*film(P), 4.0) for P in (serve(x), turn(serve(x)))]; check([(k['end'], k['side']) for k in q] == [('near', side), ('far', side)], f'the side is the side of the server, at both ends: {q}')
q = sr.form(*film(serve(5.2)), 4.0); check(q['end'] == 'near' and q['side'] is None and q['x'] == 5.2, f'a server at the centre line has an end and no side: {q}')
T = [float(t) for t in range(8)]; q = sr.form(T, [None] * 3 + [serve(8)] + [None] * 4, 4.0); check(q['end'] is None and q['votes'] == 1, f'one picture is not enough: {q}')
q = sr.form(T, [flat, serve(8), serve(8), turn(serve(8)), turn(serve(8)), flat, flat, flat], 4.0); check(q['end'] is None and q['side'] is None, f'pictures that do not agree give no answer: {q}')
half = [t / 2 for t in range(16)]; q = [sr.form(half, [flat] * 2 + [serve(8)] * n + [flat] * (14 - n), 4.0) for n in (2, 3)]; check([(k['end'], k['votes'], k['of']) for k in q] == [(None, 2, 8), ('near', 3, 8)], f'two pictures of eight are too few, three are enough (SHARE): {q}')
q = sr.form(T, [turn(serve(8))] + [serve(8)] * 4 + [turn(serve(2))] * 3, 4.0); check(q['end'] == 'near' and q['of'] == 4, f'only the 4 s around the serve count: {q}'); check(sr.form([], [], 4.0)['end'] is None and sr.form(T, [None] * 8, 4.0)['of'] == 0, 'no pictures, no answer')
low = [body(3, 7.5), body(8, 1.5), body(2.5, 17), body(7.5, 14, hidden=True)]; check(sr.who_serves(low) == 1 and sr.who_serves([body(3, 17)] + turn([body(3, 7), body(7, 2, hidden=True)])[1:] + [body(3, 3), body(7, 3)]) == 0, 'a far body whose feet the net hides proves nobody at the net')
check(sr.who_serves(serve(8) + [body(5, 12, score=.2), body(11, 8)]) == 1, 'a third body of a half, less sure than the two, and one beside the court do not count')
check(sr.who_serves([body(3, 4.8, cut=True), body(8, 1.5), body(2.5, 17), body(7.5, 16.5)]) == 0, 'a near body that the edge of the picture cuts stands further back than it seems')

print(f'ok {N} checks')
