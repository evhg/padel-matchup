"""Tests of triage_reader.py: the sheet's size and the reading of the answer. No API call.
usage: python3 test_triage_reader.py"""
import os, subprocess, tempfile
import numpy as np
import triage_reader as T

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


# Sheets of four, in time order.
check(T.batches([9, 1, 5, 3, 7]) == [[1.0, 3.0, 5.0, 7.0], [9.0]], 'batches')
check(T.batches([]) == [], 'no marks')

# The answer: every mark gets a verdict, and a mark the reader did not judge is never a "no".
ts = [10.0, 20.0, 30.0, 40.0]
got = T.parse_marks({'marks': [{'n': 1, 'verdict': 'serve', 'end': 'near'}, {'n': 2, 'verdict': 'no', 'end': 'far'},
                               {'n': 3, 'verdict': 'bogus', 'end': 'left'}]}, ts)
check([m['verdict'] for m in got] == ['serve', 'no', 'maybe', 'maybe'], [m['verdict'] for m in got])
check([m['end'] for m in got] == ['near', 'far', 'unsure', 'unsure'], 'ends')
check([m['t'] for m in got] == ts and [m['n'] for m in got] == [1, 2, 3, 4], 'times kept')
dup = T.parse_marks({'marks': [{'n': 1, 'verdict': 'no', 'end': 'near'}, {'n': 1, 'verdict': 'serve', 'end': 'near'}]}, ts[:1])
check(dup[0]['verdict'] == 'maybe', 'a mark answered twice is not trusted')
for bad in (None, {}, {'marks': 'x'}, {'marks': [{'n': 9, 'verdict': 'no', 'end': 'far'}, {'n': '1', 'verdict': 'no', 'end': 'far'}]}, 'text'):
    check([m['verdict'] for m in T.parse_marks(bad, ts)] == ['maybe'] * 4, f'bad answer {bad!r}')

# The rows of one mark: 1792 x 536, the far crop held inside the frame, the red line, the number box.
fr = [np.full((T.H, T.W, 3), 100, np.uint8), np.full((T.H, T.W, 3), 200, np.uint8)]
rows = T.mark_rows(fr, (3500, 2000), 3)
check(rows.shape == (536, 1792, 3), rows.shape)
check(tuple(rows[10, 896]) == (255, 0, 0) and rows[10, 10, 0] == 100 and rows[10, 1000, 0] == 200, 'far row: before | red | after')
check(rows[400, 1300:].max() == 255 and rows[330, 1300:].max() == 0, 'the number box is black with a yellow digit')

# A real sheet of four marks from a 4K test film: under 2576 px on its long side, about 1 MB at most.
if subprocess.run(['which', 'ffmpeg'], capture_output=True).returncode == 0:
    d = tempfile.mkdtemp(); v = os.path.join(d, 'v.mp4'); out = os.path.join(d, 's.jpg')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=3840x2160:rate=60:duration=3', '-c:v', 'libx264',
                    '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', v], check=True)
    f = T.sheet(v, [0.6, 1.0, 1.5, 2.0], T.FAR_XY['match4'], out)
    check(f['px'] == [1792, 2144] and max(f['px']) <= 2576, f['px'])
    check(0 < f['bytes'] <= 1_500_000, f['bytes'])
    check(all(x is not None and abs(x - (t + o)) < 0.05 for (t, pair) in zip([0.6, 1.0, 1.5, 2.0], f['frame_t']) for x, o in zip(pair, (T.BEFORE, T.AFTER))), f['frame_t'])
    try:
        T.sheet(v, [0.6] * 5, T.FAR_XY['match4'], out); check(False, 'five marks refused')
    except ValueError:
        check(True, 'five marks refused')

print('ok', CHECKS, 'checks')
