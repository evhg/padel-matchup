"""Tests of serve_reader.py's rule for moving a clip's opening (apply_serves). Plain asserts, no model, no network.

usage: python3 scripts/highlights/test_serve_reader.py        (prints "ok" and the number of checks)

The times are those of the trial of 28 November 2026 on the film of 24 November: the reader found the serve of clip c5 at
209.3 (marked by eye at 209.29; the sound's opening was 199.94, 9 s of waiting) and of c6 at 266.05 (the sound's opening
233.5, 32 s of waiting).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_reader as sr

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


def pts():
    return [{'id': 'c5', 'start_t': 199.94, 'serve_t': 201.44, 'last_t': 227.84},
            None, {'file': 'versus-m2-wide.mp4'},
            {'id': 'c6', 'start_t': 233.5, 'serve_t': 235.0, 'last_t': 274.64},
            {'id': 'c7', 'start_t': 280.73, 'serve_t': 282.14, 'last_t': 303.26}]


WIN = {5: (197.43, 232.1), 6: (232.1, 280.68), 7: (280.68, 318.72)}

# a sure serve inside the clip moves the opening to 1.5 s before it
p = pts(); moved = sr.apply_serves(p, WIN, {'c5': {'serve_t': 209.3, 'confidence': 0.8}, 'c6': {'serve_t': 266.05, 'confidence': 0.7}})
check(moved == ['c5', 'c6'], f'moved {moved}')
check(p[0]['start_t'] == 207.8 and p[0]['serve_t'] == 209.3 and p[0]['serve_by'] == 'reader', p[0])
check(p[3]['start_t'] == 264.55, p[3])
check(p[4]['start_t'] == 280.73 and 'serve_by' not in p[4], 'a clip with no answer keeps its opening')

# no answer, an unsure answer, "no serve", or a serve too near the last shot or outside the clip: nothing moves
for ans, why in [({'serve_t': None, 'confidence': 0.9}, 'no serve in the clip'),
                 ({'serve_t': 209.3, 'confidence': 0.3}, 'unsure'),
                 ({'serve_t': 225.5, 'confidence': 0.9}, 'within 3 s of the last shot'),
                 ({'serve_t': 190.0, 'confidence': 0.9}, 'before the clip'),
                 ({}, 'the reader failed')]:
    p = pts(); check(sr.apply_serves(p, WIN, {'c5': ans}) == [] and p[0]['start_t'] == 199.94, why)

# the opening never goes before the clip's first frame
p = pts(); sr.apply_serves(p, WIN, {'c7': {'serve_t': 281.0, 'confidence': 0.9}})
check(p[4]['start_t'] == round(280.68 + 0.05, 2), p[4])

print('ok', CHECKS, 'checks')
