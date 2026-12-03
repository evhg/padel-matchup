"""Tests of ball_far.py on a made-up far half: a green court, a flying yellow ball, a yellow ball lying still, and a
large moving 'player'. No film. usage: python3 test_ball_far.py"""
import numpy as np
import ball_far as B

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


h, w, n = 640, 1792, 40
fr = np.zeros((n, h, w, 3), np.uint8); fr[...] = (185, 225, 110)              # lime court (measured: 181,218,102 to 190,236,128)
path = [(200 + 25 * k, 300 + 6 * k - 0.15 * k * k) for k in range(n)]          # a lob from left to right, in the picture
for k in range(n):
    x, y = path[k]
    fr[k, int(y) - 2:int(y) + 3, int(x) - 2:int(x) + 3] = (236, 253, 126)      # the ball in play, 5x5 px (measured)
    fr[k, 500:505, 900:905] = (236, 253, 126)                                  # a ball lying still
    px = 1200 + 8 * k; fr[k, 200:400, px:px + 60] = (200, 160, 120)            # a player walking (large, not yellow)
    fx = 700 + k; fr[k, 100:106, fx:fx + 6] = (235, 185, 140)                  # a face or a knee: skin colour, moving
c = B.spots(fr)
check(all(not cs for cs in c[:B.GAP]) and all(not cs for cs in c[-B.GAP:]), 'no motion test at the ends')
inner = [cs for cs in c[B.GAP:-B.GAP]]
check(all(len(cs) == 1 for cs in inner), [len(cs) for cs in inner][:10])
check(all(abs(cs[0][0] - path[k + B.GAP][0]) < 1.5 and abs(cs[0][1] - path[k + B.GAP][1]) < 1.5 for k, cs in enumerate(inner)), 'the spot is the flying ball')
tracks = B.link(c)
check(len(tracks) == 1 and len(tracks[0]) == n - 2 * B.GAP, [len(t) for t in tracks])
pos = B.ball_per_frame(n, tracks)
check(pos[0] is None and pos[B.GAP] is not None and pos[-1] is None, 'positions only where tested')

# A slow track (a face, a knee: 1 px a frame) is not the ball, even when its colour passes.
slow = [[(300.0 + k, 300.0, 6, 100.0)] for k in range(20)]
check(B.link(slow) == [], 'a slow track is not the ball')
# A lone spot (one frame of noise) never becomes the ball.
noise = [[] for _ in range(20)]; noise[7] = [(500.0, 300.0, 4, 100.0)]
check(B.link(noise) == [], 'a lone spot is no track')
# Two spots far apart in nearby frames do not join.
jump = [[] for _ in range(10)]
for k in range(5): jump[k] = [(100.0 + 10 * k, 100.0, 4, 100.0)]
for k in range(5, 10): jump[k] = [(1500.0 + 10 * k, 500.0, 4, 100.0)]
tr = B.link(jump)
check(len(tr) == 2 and all(len(t) == 5 for t in tr), [len(t) for t in tr])
# A track that misses two frames (behind a player) keeps going.
gap = [[] for _ in range(12)]
for k in list(range(0, 5)) + list(range(7, 12)): gap[k] = [(100.0 + 20 * k, 200.0, 4, 100.0)]
check(len(B.link(gap)) == 1, 'two missed frames are bridged')

# Following: a strict track of 5 spots goes on through loose spots on its path, and ignores a loose spot far away.
strict = [[(100.0 + 10 * k, 200.0, 4, 100.0)] if k < 5 else [] for k in range(12)]
loose = [[(100.0 + 10 * k, 200.0, 4, 50.0), (900.0, 500.0, 4, 50.0)] for k in range(12)]
tr = B.extend(B.link(strict), loose)
check(len(tr) == 1 and [k for k, _, _ in tr[0]] == list(range(12)), [k for k, _, _ in tr[0]])
check(all(x < 300 for _, x, _ in tr[0]), 'the far loose spot is never taken')

# Filling: a gap of 3 frames inside a straight track is filled on the line; a gap longer than FILL_GAP is not.
line = [(k, 100.0 + 10 * k, 200.0 + 2 * k) for k in (0, 1, 2, 3, 7, 8, 9)]
f = B.fill([line])[0]
check([k for k, _, _ in f] == list(range(10)) and all(abs(x - (100 + 10 * k)) < 1e-6 and abs(y - (200 + 2 * k)) < 1e-6 for k, x, y in f), f)
far = [(k, float(k), 0.0) for k in (0, 1, 2, 20, 21, 22)]
check(len(B.fill([far])[0]) == 6, 'a long gap stays open')

# The contrast route is for loose spots only: a pale moving spot on a white wall is no strict spot, but a loose one.
wall = np.zeros((8, 200, 300, 3), np.uint8); wall[...] = (225, 228, 222)
for k in range(8): wall[k, 100:104, 20 + 20 * k:24 + 20 * k] = (200, 205, 110)
check(all(not cs for cs in B.spots(wall)), 'no strict spot from contrast')
check(sum(len(cs) for cs in B.spots(wall, **B.LOOSE)) >= 3, 'loose spots from contrast')

# The text for the reader: a summary line and one row every 3rd frame; a ball coming back towards the net says so.
res = {'frames': [{'t': 10 + k / 60, 'ball': (1500.0, 700.0 + 5 * k) if k < 30 else None} for k in range(45)]}
txt = B.describe(res, (640, 905))
check('towards the net' in txt and 'last seen 10.48 s' in txt and txt.count('t=') == 15, txt[:300])
check('did not find' in B.describe({'frames': [{'t': 1.0, 'ball': None}]}, (640, 905)), 'no ball')

# Events: a ball falling 4 px a frame that turns up at 3 px a frame is a bounce at the turn; a straight path is no event;
# a sideways kick is a bend.
fall = [(k / 60, (1500.0 + 2 * k, 600.0 + 4 * k if k <= 10 else 640.0 - 3 * (k - 10))) for k in range(21)]
ev = B.events(fall)
check([e[0] for e in ev] == ['bounce'] and abs(ev[0][1] - 10 / 60) < 1e-6 and ev[0][3] == 640.0, ev)
check(B.events([(k / 60, (1000.0 + 5 * k, 500.0 + 2 * k)) for k in range(20)]) == [], 'straight: no event')
# A slow V (point 38: 727, 727, 733, 718, 707) is still a bounce; a fast ball with a 3 px jitter is no bend.
slow = [(k / 60, (2196.0 - 8 * k, [721, 724, 727, 727, 733, 718, 707, 700][k])) for k in range(8)]
check([e[0] for e in B.events(slow)] == ['bounce'], B.events(slow))
jit = [(k / 60, (1000.0 + 25 * k, 500.0 + 10 * k + (3 if k % 2 else 0))) for k in range(20)]
check(B.events(jit) == [], B.events(jit))
kick = [(k / 60, (1000.0 + (5 * k if k <= 10 else 50 - 8 * (k - 10)), 500.0 + 2 * k)) for k in range(21)]
check([e[0] for e in B.events(kick)] == ['bend'], B.events(kick))
txt2 = B.describe({'frames': [{'t': t_, 'ball': b} for t_, b in fall]}, (600, 905))
check('FLOOR BOUNCE' in txt2 and '+40 px from the foot' in txt2, txt2[:600])

# read() streams ffmpeg's frames into one array (3 December 2026: capture_output held them twice). Same frames as the
# plain way, also when the clip has more frames than dur * fps says (the array grows), and none past the end.
import os, shutil, subprocess, tempfile
if shutil.which('ffmpeg'):
    with tempfile.TemporaryDirectory() as tmp:
        v = os.path.join(tmp, 't.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=60:duration=1', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv444p', '-crf', '0', v], check=True)
        plain = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', '0.200', '-t', '0.500', '-i', v, '-map', '0:v:0', '-vf',
                                'crop=64:32:10:20', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
        a, ta = B.read(v, 0.2, 0.5, (10, 20, 64, 32))
        check(a.shape == (30, 32, 64, 3) and a.tobytes() == plain and len(ta) == 30, a.shape)
        g, _ = B.read(v, 0.2, 0.5, (10, 20, 64, 32), fps=10)          # room for 9 frames, 30 come: it grows
        check(g.shape == a.shape and (g == a).all(), g.shape)
        e, _ = B.read(v, 0.8, 5, (10, 20, 64, 32))                     # asks past the end: only the 12 that exist
        check(len(e) == 12, len(e))

print('ok', CHECKS, 'checks')
