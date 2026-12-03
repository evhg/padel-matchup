"""Tests of ball_score_film.score on made-up marks: one row of each kind. No film. usage: python3 test_ball_score_film.py"""
import ball_score_film as F

crop = (100, 100, 400, 200)
rows = [{'point': 1, 'film_t': 0.0, 'ball': {'x': 200, 'y': 150}, 'moving': True},      # found: a hit
        {'point': 1, 'film_t': 0.1, 'ball': {'x': 200, 'y': 150}, 'moving': False},     # a still ball, found
        {'point': 1, 'film_t': 0.2, 'ball': None},                                      # no ball, a spot found
        {'point': 1, 'film_t': 0.3, 'ball': {'x': 200, 'y': 50}, 'moving': True},       # the ball above the crop
        {'point': 1, 'film_t': 0.4, 'ball': {'x': 200, 'y': 150}, 'moving': True},       # a spot in the wrong place
        {'point': 1, 'film_t': 0.5, 'ball': {'x': 200, 'y': 150}, 'moving': True}]      # missed, nothing found
res = {1: [(0.0, (201, 151)), (0.1, (200, 150)), (0.2, (300, 200)), (0.3, (200, 120)), (0.4, (400, 250)), (0.5, None)]}
s = F.score(rows, res, crop, 0)
assert s['found'] == 1 and s['in_crop'] == 3 and s['above_crop'] == 1, s
assert s['not_hits'] == {'wrong': 1, 'still': 1, 'above': 1, 'outside': 0, 'none': 1}, s
assert s['precision'] == 0.2 and s['precision_faults_only'] == round(1 / 3, 3), s   # 5 spots, 1 hit; 3 count as faults
assert F.score(rows, res, crop, -1)['found'] == 0                                      # one frame early: the hit is gone

# frame_times: a cut asked at 0.205 s starts at the frame of 0.2167 s (the first at or after it), not at 0.205 s (the
# Mac's step 17: a clock up to one frame wrong in each window), and it has one time for each frame the cut holds.
import os, shutil, subprocess, tempfile
n = 4
if shutil.which('ffmpeg'):
    import ball_far as B
    with tempfile.TemporaryDirectory() as tmp:
        v, w = os.path.join(tmp, 'v.mp4'), os.path.join(tmp, 'w.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=60:duration=1', '-c:v', 'libx264', v], check=True)
        t = F.frame_times(v, 0.205, 0.6)
        assert abs(t[0] - 13 / 60) < 1e-3 and all(abs(t[i] - (13 + i) / 60) < 1e-3 for i in range(len(t))), t[:2]
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '0.205', '-t', '0.395', '-i', v, '-c:v', 'libx264', '-crf', '0', w], check=True)
        fr, _ = B.read(w, 0.0, 0.395, (0, 0, 160, 120)); orig, _ = B.read(v, 0.0, 1.0, (0, 0, 160, 120))
        assert len(t) >= len(fr) >= 23, (len(fr), len(t))                  # 13/60 to 35/60 s at least
        diff = [float(abs(orig[k].astype(int) - fr[0].astype(int)).mean()) for k in (12, 13, 14)]
        assert diff[1] < diff[0] and diff[1] < diff[2], diff                 # the cut's first frame is the frame of 13/60 s
        n += 3
print(f'ok {n} checks')
