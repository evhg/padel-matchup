"""Tests of point_end.py: the padel rules that turn the referee's three answers into a winner.
usage: python3 test_point_end.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import point_end as pe

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


# the last hitter loses: net, glass or fence before a bounce, out of the court
for touch in ('net', 'wall_direct', 'floor_out'):
    check(pe.decide('A', touch) == 'B' and pe.decide('B', touch) == 'A', touch)
# in, and not returned before the second bounce: the last hitter wins; returned: the point went on
check(pe.decide('A', 'floor_in', returned=False) == 'A', 'a winner')
check(pe.decide('B', 'floor_in', returned=True) == 'play on', 'returned: not the end of the point')
# the ball hits an opponent before a bounce: the hitter's team wins
check(pe.decide('A', 'player') == 'A', 'ball on an opponent')
# a double fault: the receivers win, whatever the other answers
check(pe.decide('A', 'floor_in', returned=False, serve_fault=True) == 'B', 'double fault')
# anything missing or unknown is 'unsure', never a guess
check(pe.decide('A', 'floor_in') == 'unsure', 'in, but return unknown')
check(pe.decide('A', None) == 'unsure' and pe.decide('A', 'unsure') == 'unsure', 'no first touch')
check(pe.decide(None, 'net') == 'unsure' and pe.decide('C', 'net') == 'unsure', 'no last hitter')
# explain says the same as decide
check(pe.explain('A', 'net') == 'B won: A hit it into the net', pe.explain('A', 'net'))
check(pe.explain('B', 'floor_in', False) == 'B won: B hit it in, and not returned', pe.explain('B', 'floor_in', False))
check(pe.explain('A', 'floor_in', True).startswith('play on'), 'play on')
check(pe.explain('A', 'wall_direct', serve_fault=True) == 'B won: double fault by A', 'double fault text')
check(pe.explain('A', None).startswith('unsure'), 'unsure text')

print('ok', CHECKS, 'checks')
