"""Tests of point_reader.py's pure parts: the knock test of rule 10 on made-up sound, and the winner from an answer.
usage: python3 test_point_reader.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import point_reader as pr

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


rng = np.random.default_rng(7); SR = 48000
y = (rng.standard_normal(SR * 3) * 0.003).astype(np.float32)          # 3 s of quiet room
k = int(1.0 * SR); y[k:k + 240] += 0.5 * np.exp(-np.arange(240) / 40)  # a sharp knock at 1.00 s: loud, dies in ms
s = int(2.0 * SR); y[s:s + SR // 2] += 0.05 * np.sin(np.arange(SR // 2) / 7)   # a long hum at 2.00 s: no sharp decay
ev = pr.sound_events(y, SR, 100.0)
kn = [e for e in ev if e['knock']]
check(len(kn) == 1 and abs(kn[0]['t'] - 101.0) < 0.02, ev)
check(all(not e['knock'] for e in ev if e['t'] > 101.5), 'the hum is no knock')
check(pr.sound_events(np.zeros(100, np.float32)) == [], 'too short')

# the winner: near/far to a team, a low answer is unsure, the rules from point_end
check(pr.winner({'last': 'near', 'touch': 'net', 'returned': None, 'sure': 'high'}, 'A') == 'B', 'near into the net')
check(pr.winner({'last': 'far', 'touch': 'net', 'returned': None, 'sure': 'medium'}, 'A') == 'A', 'far into the net')
check(pr.winner({'last': 'far', 'touch': 'floor_in', 'returned': False, 'sure': 'high'}, 'B') == 'A', 'far winner')
check(pr.winner({'last': 'near', 'touch': 'net', 'returned': None, 'sure': 'low'}, 'A') == 'unsure', 'low is unsure')
check(pr.winner({'last': 'unsure', 'touch': 'net', 'returned': None, 'sure': 'high'}, 'A') == 'unsure', 'no hitter')
check(pr.winner(None, 'A') == 'unsure', 'no answer')
# the tools: frames is the serve reader's, then knocks and answer
check([t['name'] for t in pr.TOOLS] == ['frames', 'knocks', 'answer'], 'tools')
# version 2: the ready sheets of the first message (includes 2.0 s post-point reaction window)
check(pr.prepared_sheets(100.0) == [(96.5, 5.5, 2.2)], pr.prepared_sheets(100.0))
check(pr.prepared_sheets(100.0, 98.0) == [(96.5, 5.5, 2.2), (97.6, 1.2, 10)], pr.prepared_sheets(100.0, 98.0))
check(pr.prepared_sheets(2.0)[0][0] == 0.0, 'never before the film')
import inspect, os
check('max_sheets' in inspect.signature(pr.read_point).parameters, 'read_point must accept max_sheets')
pr_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'point_reader.py')).read()
check("sr.prune(msgs, prov['max_body'] - 300_000)" in pr_src, 'point_reader must keep prompt-cache-safe body prune')
check('second bounce on the near floor is always last "far"' in pr_src, 'near-half second-bounce rule missing')
check('Calling "net" on a far shot:' in pr_src, 'far-shot net rule missing')
print('ok', CHECKS, 'checks')
