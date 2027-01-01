"""Tests of name_tags.py: a name tag stands over a head that is surely there, or it is not there. Made-up tracks, plain asserts, and at the end eleven short parts
drawn by render.py itself from made-up films. It needs numpy, opencv and pillow, and ffmpeg for those parts. What is not there is left out, and the last line says so:
tests/highlights-python-ci.test.ts reads that line.
usage: python3 test_name_tags.py"""
import json, os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
try: import cv2, numpy as np, PIL          # noqa: F401
except ImportError as e: print(f'ok 0 checks, WITHOUT {e.name}: the name tags were not checked'); sys.exit(0)
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import name_tags as NT

CHECKS = 0
FPS, SIZE = 30.0, (110, 58)
OPEN = lambda q, x, y: (x, y)


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


def person(x, y=300.0, h=300.0, frames=range(0, 200, 2), sure=lambda f: 0.9, **more):
    """A player of a track file with the head at (x, y); x and y can be functions of the picture. sure(f): how clear the head points are."""
    at = lambda v, f: float(v(f) if callable(v) else v); p = {'f': [], 'box': [], 'kp': [], 'head': [], **more}
    for f in frames:
        X, Y = at(x, f), at(y, f); p['f'].append(int(f)); p['head'].append([X, Y]); p['box'].append([X - 0.2 * h, Y, X + 0.2 * h, Y + h])
        p['kp'].append([[X + d, Y + 0.1 * h, sure(f)] for d in (0, 5, -5, 10, -10)] + [[X, Y + 0.5 * h, 0.9]] * 12)
    return p


def tags(players, unlabelled=(), n=200, view=OPEN, width=1920, until=5.0, sizes=None, guard=(), first=0, left=0, top=96, bottom=1080, **more):
    tr = {'players': {str(k): p for k, p in players.items()}, 'unlabelled': list(unlabelled), 'guard': list(guard)}
    return NT.plan(tr, first + np.arange(n), sizes or {k: SIZE for k in players}, view, lambda q: (left, top, width, bottom), until, FPS, **more)


def shows(got, k): return [(int(a), int(b)) for a, b in NT.runs([k in d for d in got])]
def boxes(got, k): return {q: (d[k][0], d[k][1], d[k][0] + SIZE[0], d[k][1] + SIZE[1]) for q, d in enumerate(got) if k in d}
def tips(got, k): return {q: d[k][0] + d[k][2] for q, d in enumerate(got) if k in d}


# a player in clear sight has a tag from 0.3 s until the tags go, over the head
got = tags({0: person(800)})
check(shows(got, 0) == [(9, 150)], shows(got, 0))
check(all(abs(t - 800) < 1 for t in tips(got, 0).values()) and all(abs(b[3] + NT.ABOVE - 300) < 1 for b in boxes(got, 0).values()), 'the pointer over the head')
check(got[9][0][3] == 0 and got[80][0][3] == 1 and tags({}) == [{}] * 200 and tags({0: person(800)}, n=0) == [], 'it comes softly; no player and no picture give nothing')

# a head that is not sure: weak points (legs alone in the picture), a box from the picture's edge, a head outside, and the pictures before the first sample
late = tags({0: person(800, sure=lambda f: 0.3 if f < 60 else 0.9)}); check(shows(late, 0) == [(60, 150)], shows(late, 0))
check(shows(tags({0: person(800, frames=range(60, 200, 2))}), 0) == [(60, 150)], 'no tag before the tracker has the player')
check(shows(tags({0: person(800, zone_only=list(range(0, 80, 2)))}), 0) == [(80, 150)], 'a loose box is no head')
check(not shows(tags({0: person(800, sure=lambda f: 0.4)}), 0), 'weak points alone')
check(not shows(tags({0: person(-20)}), 0) and not shows(tags({0: person(800, y=-10)}), 0) and not shows(tags({0: person(1915)}), 0), 'a head outside the picture or cut by its edge')
check(not shows(tags({0: person(-8)}, view=lambda q, x, y: (x + 300, y)), 0), 'a head beside the film, where the window goes past its edge')
one = person(800, sure=lambda f: 0.1)
for kp in one['kp']: kp[2][2] = 0.95
check(not shows(tags({0: one}), 0), 'one clear point of the head is no head')
low = person(800); low['kp'] = [[[800, 300 + 0.8 * 300, 0.9]] * 17 for _ in low['f']]; check(not shows(tags({0: low}), 0), 'head points at the feet of the box')
check(not shows(tags({0: person(800, y=130)}), 0), 'no room over the head: no tag on the face')
short = shows(tags({0: person(800, sure=lambda f: 0.9 if 40 <= f < 70 else 0.2)}), 0); check(not short, f'a second or more, or not at all: {short}')

# a track without a pose, an older one or a broken one: no clear head, so no tag, and the others keep theirs
for what, kp in (('no points', None), ('an empty list', []), ('fewer than samples', person(800)['kp'][:3]), ('points without how sure', [[[800, 330]] * 17] * 100), ('three points', [[[800, 330, 0.9]] * 3] * 100),
                 ('no point at all', [None] * 100), ('a point too short', [[[800, 330, 0.9]] * 4 + [[800]]] * 100), ('one number', 5)):
    old = person(800); old['kp'] = kp; got = tags({0: old, 1: person(1300)}); check(not shows(got, 0) and shows(got, 1) == [(9, 150)], ('no pose', what))
old = person(800); del old['kp']; got = tags({0: old, 1: person(1300)}, [dict(old)]); check(not shows(got, 0) and shows(got, 1) == [(9, 150)], 'no pose: a track without the word kp')

# a name goes over the track of its own player: nobody's track has no name, also when it is asked for
check(not any(tags({}, [person(800)], sizes={None: SIZE})) and not any(tags({1: person(800)}, [person(1300)], sizes={0: SIZE, None: SIZE})), 'a person without a player')

# the tag is whole inside the film on all four sides: at the lower edge of a cut, and never in a band of the tall reel
zoom = lambda q, x, y: ((x - 480) * 2, (y - 200) * 2); check(not shows(tags({0: person(960, y=755)}, view=zoom, top=60), 0) and shows(tags({0: person(960, y=600)}, view=zoom, top=60), 0) == [(9, 150)], 'a head under the lower edge')
check(not shows(tags({0: person(960, y=720, h=200)}, view=zoom, top=60), 0), 'a face that the lower edge cuts')
tall = lambda q, x, y: (x * 1.2 - 600, 400 + y); walk = tags({0: person(lambda f: 400 + 8 * f, y=lambda f: 1100 - 9 * f)}, view=tall, width=1000, left=80, top=404, bottom=1480); a = boxes(walk, 0).values()
check(a and all(80 <= b[0] and b[2] <= 1000 and 404 <= b[1] and b[3] <= 1480 for b in a) and min(b[1] for b in a) < 440, 'inside the four sides')
check(not shows(tags({0: person(800)}, left=750, width=850), 0) and not shows(tags({0: person(800)}, sizes={0: (30, 58)}), 0), 'no room for the whole tag, or for its pointer')

# the tall reel: the window of each picture says who is in it
pan = lambda q, x, y: ((x - 4.0 * q) * 1.2, y + 300); got = tags({0: person(300)}, view=pan, width=1080); a = shows(got, 0)
check(len(a) == 1 and a[0][0] == 9 and 60 <= a[0][1] <= 75, f'the player leaves the window, and the tag goes with the head: {a}')
check(all(0 <= b[0] and b[2] <= 1080 for b in boxes(got, 0).values()), 'whole inside the window')
check(not shows(tags({0: person(1045, h=600)}, width=1080), 0) and shows(tags({0: person(1030, h=600)}, width=1080), 0) == [(9, 150)], 'half a head at the edge of the window')

# the place moves as the player does: a shake is gone, a slipped pose is no place, and the tag is not late
rng = np.random.default_rng(3); noise = rng.normal(0, 8, 400); got = tags({0: person(lambda f: 500 + 4 * f + noise[f], y=lambda f: 300 + noise[f + 200])}); t = tips(got, 0); q = sorted(t)
check(shows(got, 0) == [(9, 150)] and max(abs(t[b] - t[a] - 4) for a, b in zip(q, q[1:])) < 4, 'no shake')
check(abs(np.mean([t[i] - (500 + 4 * i) for i in q])) < 2, 'not late: one picture late is 4 px')
got = tags({0: person(lambda f: 1100 if 80 <= f < 100 else 800)}); at = [b[0] for b in boxes(got, 0).values()]
check(shows(got, 0) and max(abs(q - p) for p, q in zip(at, at[1:])) < 0.25 * SIZE[0] and max(at) < 900, 'the tag does not go to a pose that slipped to another place for a moment')

a = shows(tags({0: person(lambda f: 800 if f <= 60 else 1000, frames=[f for f in range(0, 200, 2) if not 60 < f < 70])}), 0); check(a == [(9, 61)] or a == [(70, 150)], f'nobody knows the way between two places that are far apart: {a}')

# the track goes over to another body: the tag ends there, and never stands between the two. After it the usual rules hold
def goes_over(what, step, first, second, when=60, **more):
    """first, second: (x, y, height) of the two bodies; the track is on the second one from the sample after `when`."""
    p = {'f': [], 'box': [], 'kp': [], 'head': []}
    for f in range(0, 200, step):
        one = person(*(first if f <= when else second), frames=[f])
        for k in p: p[k] += one[k]
    got = tags({0: p}, **more); t = tips(got, 0); a = shows(got, 0)
    check(a and all(b <= when + step or c > when for c, b in a) and all(abs(v - (first if q <= when else second)[0]) < 1 for q, v in t.items()), (what, step, a, {q: v for q, v in t.items() if 50 < q < 75}))
for step in (1, 2):
    goes_over('near to near', step, (600, 300, 300), (900, 300, 300)); goes_over('far to near', step, (800, 300, 80), (870, 320, 400)); goes_over('near to far', step, (870, 320, 400), (800, 300, 80))
    goes_over('far to near, one behind the other', step, (800, 300, 80), (806, 300, 400)); goes_over('the partner', step, (600, 300, 300), (640, 300, 300), guard=[{'id': 0, 'from': 60, 'to': 60 + step, 'why': 'look'}])
goes_over('near to near, side by side', 1, (600, 300, 300), (660, 300, 300)); goes_over('to a body twice as large', 2, (800, 300, 100), (850, 300, 220))

# how fast a head can go is a matter of the player, not of the name: a run near the camera keeps its tag, and what no player can do has none
run = person(lambda f: 200 + 24 * f, h=500, frames=range(0, 60, 2)); a = [shows(tags({0: run}, sizes={0: (w, 58)}), 0) for w in (60, 89, 200)]; check(a == [[(9, 59)]] * 3, a)
check(shows(tags({0: person(lambda f: 200 + 5 * f, h=60)}), 0) == [(9, 150)] and not shows(tags({0: person(lambda f: 200 + 12 * f, h=60)}), 0), 'far away the same step is too far')
check(not shows(tags({0: person(lambda f: 200 + 0.2 * 300 * f, frames=range(0, 28))}, until=0.9), 0) and shows(tags({0: person(lambda f: 200 + 0.1 * 300 * f, frames=range(0, 50))}, until=2), 0), 'also when every picture has a sample')
half = [NT.plan({'players': {'0': run}}, np.arange(120) / 2, {0: SIZE}, OPEN, lambda q: (0, 96, 1920, 1080), 4.0, FPS), NT.plan({'players': {'0': person(lambda f: (200 + 24 * f) / 2, y=250, h=250, frames=range(0, 60, 2))}}, np.arange(60), {0: SIZE}, OPEN, lambda q: (0, 96, 1920, 1080), 2.0, FPS)]
check(shows(half[0], 0) == [(9, 117)] and shows(half[1], 0) == [(9, 59)], ('a slow replay, and the same run in a picture of half the size', [shows(h, 0) for h in half]))

# a gap of the track: a short one is a line, a longer one is not, and nothing goes over a stretch where the player looked like the partner
hole = lambda a, b: person(800, frames=[f for f in range(0, 200, 2) if not a < f < b])
check(shows(tags({0: hole(60, 70)}), 0) == [(9, 150)], 'ten pictures')
a = shows(tags({0: hole(60, 84)}), 0); check(a == [(9, 61), (84, 150)], a)
a = shows(tags({0: hole(60, 70)}, guard=[{'id': 0, 'from': 62, 'to': 68, 'why': 'look'}]), 0); check(a == [(70, 150)], f'the pieces are too near to show both: {a}')
check(shows(tags({0: hole(60, 70)}, guard=[{'id': 1, 'from': 62, 'to': 68, 'why': 'look'}]), 0) == [(9, 150)], 'the partner\'s stretch')

# two players side by side: both tags, moved aside and not up, each pointer over its own head
got = tags({0: person(800, h=90), 1: person(860, h=88)}); A, B = boxes(got, 0), boxes(got, 1)
check(shows(got, 0) == shows(got, 1) == [(9, 150)] and not any(NT.lap(A[q], B[q]) for q in A), 'both, and not on each other')
check(all(abs(A[q][3] + NT.ABOVE - 300) < 1 and abs(B[q][3] + NT.ABOVE - 300) < 1 for q in A) and all(abs(t - 800) < 1 for t in tips(got, 0).values()) and all(abs(t - 860) < 1 for t in tips(got, 1).values()), 'at the height of the head, and pointing at it')
got = tags({0: person(800, h=120), 1: person(815, h=88)}); check(shows(got, 0) == [(9, 150)] and not shows(got, 1), 'no room for two: the nearer player has the tag')
got = tags({0: person(815, h=88), 1: person(800, h=120)}); check(shows(got, 1) == [(9, 150)] and not shows(got, 0), 'and not the one with the lower number')
got = tags({0: person(lambda f: 500 + 4 * f, h=100), 1: person(1000, h=90)}); A, B = boxes(got, 0), boxes(got, 1)
check(not any(NT.lap(A[q], B[q]) for q in set(A) & set(B)) and shows(got, 0), 'one walks past the other')
check(all(b - a >= NT.SHOW * FPS for k in (0, 1) for a, b in shows(got, k)) and all(d - b >= NT.AWAY * FPS for k in (0, 1) for (_, b), (d, _) in zip(shows(got, k), shows(got, k)[1:])), 'no blink')
at = [b[0] for b in A.values()]; check(max(abs(q - p) for p, q in zip(at, at[1:]) if abs(q - p) < 100) < 0.25 * SIZE[0], 'moved aside slowly')

# another person's face, also without a name; and a far player behind a near one
face = (845 - 0.07 * 200, 250, 845 + 0.07 * 200, 250 + 0.17 * 200); got = tags({0: person(800)}, [person(845, y=250, h=200)])
check(shows(got, 0) and not any(NT.lap(b, face) for b in boxes(got, 0).values()), 'aside from a face')
check(not shows(tags({0: person(800)}, [person(800, y=250, h=200)]), 0), 'a face right over the head')
check(not shows(tags({0: person(800, y=300, h=90)}, [person(780, y=250, h=600)]), 0) and not shows(tags({0: person(800, y=400, h=90)}, [person(780, y=200, h=600)]), 0), 'behind a nearer person who has no name')
twice = person(800, y=260, h=340); check(shows(tags({0: person(800)}, [twice]), 0) == [(9, 150)], 'the same body twice in the track, once with a box that goes higher, is nobody else')
check(NT.same_body((0, 0, 100, 300), (0, 0, 100, 290)) and not NT.same_body((0, 0, 100, 300), (60, 0, 160, 300)), 'one body, two bodies')

# a title and a corner: not under them, and there again when the title is gone
got = tags({0: person(800)}, blocks=lambda q: [(600, 200, 1100, 290)] if q < 49 else []); check(shows(got, 0) == [(49, 150)], shows(got, 0))
check(not shows(tags({0: person(1800, y=200)}, blocks=lambda q: [(1452, 40, 1920, 166)]), 0), 'under the score box')

# who comes just before the tags go keeps the tag until it has been read, and not after the first bubble; who had one gets no second one so late
come = {0: person(800, sure=lambda f: 0.9 if f >= 140 else 0.1)}; a = shows(tags(come), 0); check(a == [(140, 176)], a)
check(not shows(tags(come, stop=5.5), 0), 'a bubble comes'); a = shows(tags({0: person(800, sure=lambda f: 0.1 if 100 <= f < 140 else 0.9)}), 0); check(a == [(9, 99)], a)

# a slow replay shows each picture of the track twice
got = NT.plan({'players': {'0': person(lambda f: 500 + 4 * f)}}, 10 + np.arange(120) / 2, {0: SIZE}, OPEN, lambda q: (0, 96, 1920, 1080), 4.0, FPS); t = tips(got, 0)
check(shows(got, 0) == [(9, 120)] and max(abs(t[q] - (540 + 2 * q)) for q in range(20, 100)) < 1, 'half speed')

# the tag itself: the pointer is where it is asked for (gfx.py; without the reel's fonts, with the font of the picture library)
from PIL import ImageFont
_ttf = ImageFont.truetype
def _font(path, size, *a, **k):
    try: return _ttf(path, size, *a, **k)
    except OSError: return ImageFont.load_default(size)
ImageFont.truetype = _font
import gfx
row = lambda im: np.where(im[-6, :, 3] > 128)[0].mean()
mid, left, far = gfx.name_tag('Player', 0), gfx.name_tag('Player', 0, tip=25), gfx.name_tag('Player', 0, tip=0)
check(mid.shape == left.shape and abs(row(mid) - mid.shape[1] / 2) < 1.5 and abs(row(left) - 25) < 1.5 and abs(row(far) - 18) < 1.5, (row(mid), row(left), row(far)))
end = gfx.name_tag('Player', 0, tip=mid.shape[1] + 40); check(abs(row(end) - (mid.shape[1] - 18)) < 1.5, ('the pointer stays on the tag at the other side too', row(end), mid.shape[1]))
# a name of one letter has a tag as any other: wide enough for its pointer, with the letter in the middle
one = gfx.name_tag('I', 0); ink = np.where(((one[:46, :, :3].max(2) < 120) & (one[:46, :, 3] > 128)).any(0))[0]; check(one.shape[1] >= 2 * NT.TIP and len(ink) and abs(ink.mean() - one.shape[1] / 2) < 3, (one.shape, ink))
check(shows(tags({0: person(800)}, sizes={0: (one.shape[1], one.shape[0])}), 0) == [(9, 150)], 'one letter')
check(shows(tags({0: person(800), 1: person(868, h=290)}, sizes={0: (one.shape[1], one.shape[0]), 1: (one.shape[1], one.shape[0])}), 1) == [(9, 150)], 'two of them side by side')

# render.py, the replay: the name stands once, and only over a player who is followed. The line is the name itself (reel_points.py, build.py) or words of the plan
line = next(l for l in open(f'{HERE}/render.py').read().split('\n') if l.strip().startswith("tag = Art(")).strip().split(' = ', 1)[1]
say = lambda **seg: eval(line, {'Art': lambda x: x, 'gfx': gfx, 'name_tags': NT, 'seg': {'focus': 0, **seg}}) is not None
check(not say(focus_name='Ann', title='Ann') and not say(focus_name='Ann', title='ANN AT THE NET') and say(focus_name='Ann', title='The last ball') and say(focus_name='Ann') and not say(title='x'), 'a tag or the line, not both')
check(all(say(focus_name=a, title=b) for a, b in (('Al', 'Rally of the match'), ('Ed', 'Saved at the net'), ('Ann', 'Banner shot'), ('Sam', 'Same pair'), ('Zoë', 'Zoënne'))), 'a name inside another word is not the name')
check(not any(say(focus_name=a, title=b) for a, b in (('Al', 'Point: AL!'), ('Ann', "Ann's smash"), ('J.P.', 'by j.p.'), ('Mary Lou', 'Mary Lou wins'), ('Zoë', 'ZOË'))), 'whole words, in any letters')
check(not say(focus=None, focus_name='Ann', title='The last ball') and say(focus=0, focus_name='Ann', title='The last ball') and not say(focus_name='', title='x'), 'nobody is followed, so there is nobody to name')

# render.py, the last look before a tag is drawn: the window must be the one that the plan had for this picture
part = open(f'{HERE}/render.py').read(); part = part[part.index('def tags_now('):part.index('\nX264 = ')]; now = {'window': lambda: (360, 810, 600, 0.75), 'print': lambda *a: None}; exec(part, now)
planned, places = {0: (360, 810, 600, 0.75), 1: (361, 810, 600, 0.75)}, [{0: 'a tag'}, {0: 'a tag'}, {0: 'a tag'}, {}]
check([now['tags_now'](places, planned, q) for q in range(5)] == [{0: 'a tag'}, {}, {}, {}, {}], 'a tag in another window than the planned one, or in one that was not planned, is not drawn')

# render.py itself, on made-up films: what it plans is what it draws. Each head of the film is a mark of its own colour. RUN draws one part and writes down, for each picture as it goes to the encoder,
# where the marks are in it, where each tag stands with its pointer, and where every other graphic does. So nothing here reads the plan: a window, a corner, a title or a pointer that only one of the
# two knows is a tag away from its mark, or on something else.
RUN = '''import json, runpy, sys
import numpy as np
from PIL import ImageFont
here, log = sys.argv[1:3]; sys.path.insert(0, here); sys.argv = [here + '/render.py', *sys.argv[3:]]; load = ImageFont.truetype
def font(path, size, *a, **k):
    try: return load(path, size, *a, **k)
    except OSError: return ImageFont.load_default(size)
ImageFont.truetype = font
import gfx
COLOURS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (0, 1, 1)]; rows, art, keep = [], {}, []; tag, bug, blit = gfx.name_tag, gfx.bug, gfx.blit
def known(kind, im): keep.append(im); art[id(im)] = kind; return im
gfx.name_tag = lambda name, team, tip=None: known(['tag', name], tag(name, team, tip)); gfx.bug = lambda *a: known(['bug'], bug(*a))
def marks(fr):
    out = {}; hi, lo = fr > 135, fr < 95
    for i, (r, g, b) in enumerate(COLOURS):
        m = np.logical_and.reduce([(hi if on else lo)[:, :, c] for c, on in ((2, r), (1, g), (0, b))]); xs, ys = np.where(m.sum(0) > 12)[0], np.where(m.sum(1) > 12)[0]
        if len(xs) and len(ys): out[i] = [float(xs.mean()) + 0.5, int(ys[0])]
    return out
def put(fr, im, x, y, a=1.0):
    kind = art.get(id(im), ['other'])
    if kind[0] == 'bug': rows.append({'marks': marks(fr), 'tags': [], 'other': []})
    elif kind[0] == 'tag': rows[-1]['tags'].append([kind[1], x, y, x + im.shape[1], y + im.shape[0], x + float(np.where(im[-6, :, 3] > 128)[0].mean()) + 0.5])
    elif a > 0: rows[-1]['other'].append([x, y, x + im.shape[1], y + im.shape[0]])
    blit(fr, im, x, y, a)
gfx.blit = put; runpy.run_path(sys.argv[0], run_name='__main__'); json.dump(rows, open(log, 'w'))
'''
COLOURS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 0, 255), (0, 255, 255)]


def film(path, heads, n, fps):
    """A grey film: heads[i](t) -> the middle of the upper side of mark i, 24 x 24 px, at t seconds. The marks are found by their colours, so the film keeps the colour of
    every pixel (4:4:4): with one sample for two pixels the edge of a mark is read up to 2 px beside the mark after the zoom, and the place of the tag is what counts here."""
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', fps, '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264', '-threads', '2',
                          '-preset', 'ultrafast', '-crf', '12', '-pix_fmt', 'yuv444p', '-c:a', 'aac', path], stdin=subprocess.PIPE); a, b = map(int, fps.split('/'))
    for i in range(n):
        im = np.full((1080, 1920, 3), 60, np.uint8)
        for c, h in zip(COLOURS, heads): x, y = (int(round(v)) for v in h(i * b / a)); im[max(0, y):y + 24, max(0, x - 12):x + 12] = c
        p.stdin.write(im.tobytes())
    p.stdin.close(); assert p.wait() == 0, 'the made-up film'


def drawn(d, name, path, seg, heads, tall=False, n=0, more=(), **env):
    """One part through render.py. -> (the pictures as RUN wrote them, the part)"""
    R = 30000 / 1001; at = lambda i: (lambda f: heads[i][0](f / R)[0], lambda f: heads[i][0](f / R)[1])
    json.dump({'t0': 0.0, 'fps': R, 'frames': n, 'players': {str(i): person(*at(i), h=h[1], frames=range(0, n, 2)) for i, h in enumerate(heads)}, 'unlabelled': list(more)}, open(f'{d}/match/tracks/{name}.json', 'w'))
    json.dump({'t0': 0.0, 'track': f'{d}/match/tracks/{name}.json', **seg}, open(f'{d}/{name}.json', 'w')); keep = {k: v for k, v in os.environ.items() if k not in ('SCALE', 'HIRES', 'FINAL', 'CACHE', 'TALL', 'TALL_FOLLOW', 'TALL_VIEW', 'TALL_PLAN', 'TALL_FILL', 'COUNTER', 'FIRE_BALL', 'HL_HOME')}
    r = subprocess.run([sys.executable, f'{d}/run.py', HERE, f'{d}/{name}.log', path, f'{d}/{name}.json', f'{d}/{name}.mp4'], capture_output=True, text=True,
                       env={**keep, 'HL_HOME': d, 'GRAD_ND': '0', 'SRMIX': '0', 'CACHE': d, 'TALL': str(int(tall)), 'PYTHONDONTWRITEBYTECODE': '1', **env})
    assert r.returncode == 0, (name, r.stdout[-600:], r.stderr[-900:]); return json.load(open(f'{d}/{name}.log')), r.stdout


def together(what, rows, names, closed=(), want=None):
    """The tags of a part: each one over the mark of its own player, on nothing else that is drawn, and in the pictures `want` {name: (first, last + 1), None for never}, 2 pictures more or less."""
    for q, r in enumerate(rows):
        for name, x0, y0, x1, y1, tip in r['tags']:
            m = r['marks'].get(str(names.index(name))); check(m is not None and abs(tip - m[0]) < 3 and abs(y1 + NT.ABOVE - m[1]) < 4, (what, 'the tag is over its own head', q, name, tip, y1, m))
            check(not any(NT.lap((x0, y0, x1, y1), o, -1) for o in [*r['other'], *closed]), (what, 'the tag is on something else', q, name, (x0, y0, x1, y1), r['other']))
    for name, w in (want or {}).items():
        got = NT.runs([any(t[0] == name for t in r['tags']) for r in rows]); check(not got if w is None else len(got) == 1 and abs(got[0][0] - w[0]) <= 2 and abs(got[0][1] - w[1]) <= 2, (what, name, 'wanted', w, 'got', [tuple(map(int, g)) for g in got]))


if shutil.which('ffmpeg') and shutil.which('ffprobe'):
    with tempfile.TemporaryDirectory(prefix='tags-') as d, ThreadPoolExecutor(2) as pool:
        import look_draw, look_place, round_title
        open(f'{d}/run.py', 'w').write(RUN); os.makedirs(f'{d}/fonts'); os.makedirs(f'{d}/hi'); gfx.S = d; gfx._fonts.clear()      # the fonts of the reel are not in the repository: one that is stands in for each
        for w in ('ExtraBold', 'ExtraBoldItalic', 'Bold', 'SemiBold', 'Medium'): shutil.copy(f'{HERE}/../../src/lib/og/fonts/Inter-ExtraBold.ttf', f'{d}/fonts/BarlowCondensed-{w}.ttf')
        # a wide clip of 3 s. Under the title, then free; under the counter from the first hit on; under the line of the winner; under a bubble; under a corner that the finish draws; too near the upper side
        still = lambda x, y: lambda t: (x, y); title = {'head': 'ROUND 1', 'sub': '', 'final': False, 'y': 340}; WIDE = ['Ada', 'Ben', 'Cleo', 'Dora', 'Emil', 'Finn']
        wide = [(still(960, 500), 250), (still(1884, 230), 200), (still(200, 990), 300), (still(1400, 700), 260), (still(300, 164), 120), (still(1200, 146), 120)]
        clip = {'kind': 'clip', 't1': 3.0, 'names': WIDE, 'team': [0, 0, 1, 1, 0, 1], 'title': None, 'tags_until': 9.0, 'score_box': True, 'hits': [2.0], 'won': {'team': 0, 'name': 'Ada & Ben', 'at': 1.0},
                'says': [{'t0': 1.8, 't1': 2.9, 'who': 3, 'text': 'Yes'}], 'look': {'n': 89, 'title': title}}
        # the same film, with other graphics: beside a title whose second line is wider than its heading and swings past its place to the left, for a moment over this player's tag; under a measured number;
        # under the line of the clip. The last two stand where Ben and Cleo do, who have a tag there without these graphics
        FACTS = '34 SECONDS  ·  23 SHOTS  ·  PLAYER SERVES'; BESIDE = ['Gus', 'Ivy', 'Hal']
        other = {'kind': 'clip', 't1': 3.0, 'names': BESIDE, 'team': [0, 0, 1], 'title': 'A long rally', 'tags_until': 9.0, 'meter': {'label': 'BPM', 'points': [[0, 150], [3, 150]]}, 'look': {'n': 89, 'title': {**title, 'sub': FACTS, 'z': 0.6, 'dx': 450}}}
        # a tall clip, once with a window that goes with the player; one head at the lower side of the film, one at its upper side
        go = lambda x, y: lambda t: (x + 300 * t, y); tall = [(go(800, 500), 420), (go(980, 1030), 400), (go(830, 40), 90)]; TALL = ['Ada', 'Ben', 'Cleo']
        down = {'kind': 'clip', 't1': 2.5, 'names': TALL, 'team': [0, 0, 1], 'title': None, 'tags_until': 1.4, 'hits': [0.0, 2.0]}
        # a slow replay, wide and tall, from a film with twice the pictures: the player is near the side, so the tag stands aside and its pointer does not. The line says something else
        # The other player goes through the middle, where the window of the tall reel goes with them
        run, mid = (lambda t: (1780 + 60 * t, 420)), (lambda t: (850 + 80 * t, 420)); both = [(run, 220), (mid, 220)]; slow = {'kind': 'replay', 't0': 0.1, 't1': 1.6, 'speed': 0.5, 'zoom': 2.0, 'focus': 0, 'focus_name': 'Al', 'focus_team': 0, 'title': 'The last rally'}; LONG = 'Al Longname'
        # two more go away from a corner of the replay, slower and slower until they stand: from under the word at the top right, and from under the line at the bottom
        far = lambda t: 240 * (1 - (1 - min(t, 1.6) / 1.6) ** 2); away = [*both, (lambda t: (1860 - far(t), 66), 220), (lambda t: (60 + far(t), 1010), 220)]
        list(pool.map(lambda a: film(*a), [(f'{d}/a.mp4', [h[0] for h in wide[:5]], 96, '30000/1001'), (f'{d}/b.mp4', [h[0] for h in tall], 80, '30000/1001'), (f'{d}/hi/piece.mp4', [h[0] for h in away], 120, '60000/1001')]))
        for k in ('tracks', 'ball'): os.makedirs(f'{d}/match/{k}')
        np.savez(f'{d}/match/ball/tall1.npz', t0=0.0, fps=60.0, flights=json.dumps([{'pts': [[f, 760 + 6.5 * f, 330 - 2.4 * f + 0.016 * f * f] for f in range(0, 150, 2)]}]))      # the window goes with the ball too
        json.dump({'piece.mp4': {'start': 0.0}}, open(f'{d}/hi/index.json', 'w')); piece = dict(path=f'{d}/hi/piece.mp4', n=60, HIRES=f'{d}/hi')
        made = {'wide': dict(path=f'{d}/a.mp4', seg=clip, heads=wide, n=96), 'other': dict(path=f'{d}/a.mp4', seg=other, heads=wide[:3], n=96), **{f'tall{k}': dict(path=f'{d}/b.mp4', seg=down, heads=tall, tall=True, n=80, TALL_FOLLOW=k, COUNTER='0') for k in '01'},
                **{f'replay{k}': dict(piece, seg={**slow, 'focus_name': LONG}, heads=both, tall=bool(k)) for k in (0, 1)}, 'word': dict(piece, seg=slow, heads=both), 'middle': dict(piece, seg={**slow, 'focus': 1}, heads=both, tall=True),
                'top': dict(piece, seg={**slow, 'focus': 2}, heads=away), 'low': dict(piece, seg={**slow, 'focus': 3, 'title': 'Net'}, heads=away),
                'nobody': dict(piece, seg={**slow, 'focus': None, 'cx': 1300, 'cy': 540}, heads=[], more=[person(1300, y=420, h=220, frames=range(0, 60, 2))])}
        made = {k: pool.submit(drawn, d, k, **v) for k, v in made.items()}

        # where the title is said to be, against every pixel that round_title.py draws, in each picture of its life. The place of the pixels comes from the title of the part, not from look_draw.py
        scale = os.environ.get('SCALE')
        for K, OW, OH, sub, z, dx in [(1, w, h, s, z, -150 if w > h and z < 1 else 0) for w, h in ((1920, 1080), (1080, 1920)) for s in ('', '9 SHOTS', FACTS) for z in (0.5, 0.75, 1.0)] + [(2, w, h, s, 0.6, 0) for w, h in ((1920, 1080), (1080, 1920)) for s in ('', FACTS)]:
            os.environ['SCALE'] = str(K); t = {**title, 'sub': sub, 'z': z, 'dx': dx}; box = look_draw.title_box(t, OW, OH); T = round_title.Title('ROUND 1', sub or None, False, z=z, dx=dx, room=OW); left, top = (OW - 1920) // 2, 340; case = (K, OW, sub, z, dx)
            for q in range(round_title.n_frames() + 2):
                ink = T.frame(q / round_title.FPS).getchannel('A').getbbox(); b = box(q); a = ink and (max(0, left + ink[0] / K), top + ink[1] / K, min(OW, left + ink[2] / K), top + ink[3] / K)
                if not a or a[0] >= a[2]: check(q < round_title.n_frames() or not b, 'the title is gone'); continue
                check(b and b[0][0] <= a[0] and b[0][1] <= a[1] and a[2] <= b[0][2] and a[3] <= b[0][3], ('a pixel of the title is outside its box', case, q, a, b))
                if 0.54 < q / round_title.FPS < 1.33: check(max(abs(u - v) for u, v in zip(a, b[0])) < 2, ('a title that stands still takes no more than it needs', case, q, a, b))
        os.environ.pop('SCALE'); os.environ.update({'SCALE': scale} if scale else {}); gfx.reel_scale()

        rows, _ = made['wide'].result(); m = round_title.n_frames()
        together('a wide clip', rows, WIDE, look_place.corner(False, True), {'Ada': (m, 90), 'Ben': (9, 60), 'Cleo': (9, 48), 'Dora': (9, 54), 'Emil': None, 'Finn': None})
        check(all(any(NT.lap(o, b) for o in rows[q]['other']) for q, b in ((70, (1780, 60, 1800, 100)), (60, (100, 920, 140, 960)), (66, (1380, 600, 1420, 640)))), 'the counter, the line and the bubble are drawn')
        check(all(t[5] > (t[1] + t[3]) / 2 + 12 for r in rows for t in r['tags'] if t[0] == 'Ben'), 'the tag at the side of the picture stands aside, and its pointer does not')
        # the title is no graphic of the drawing: it is looked for in the finished part. Where the tag of the first player comes later it stands, and it is gone when the tag comes
        drawn_on = lambda im: float((np.abs(im.reshape(-1, 3) - 60).max(1) > 25).mean()); ring = lambda im: drawn_on(np.concatenate([v.reshape(-1, 3) for v in (im[:10], im[:, :10], im[:, -10:])]))
        def place_of(name, part):
            """-> (the first picture with the tag of `name`, that place in every picture of the finished part)"""
            tag = {q: t for q, r in enumerate(rows) for t in r['tags'] if t[0] == name}; first = min(tag); x0, y0, x1, y1 = (int(v) for v in tag[first][1:5]); cap = cv2.VideoCapture(f'{d}/{part}.mp4'); pics = []
            while True:
                ok, im = cap.read()
                if not ok: break
                pics.append(im[y0 - 14:y1 - 6, x0 - 14:x1 + 14].astype(int).copy())
            cap.release(); return first, pics
        first, pics = place_of('Ada', 'wide'); check(drawn_on(pics[24]) > 0.5 and all(ring(pics[q]) < 0.02 for q in range(first, len(pics))), ('no tag while the title is there', first, drawn_on(pics[24]), ring(pics[first])))
        rows, _ = made['other'].result(); together('a clip with other graphics', rows, BESIDE, look_place.corner(False, False), {'Gus': (17, 90), 'Ivy': None, 'Hal': None})
        check(all(any(NT.lap(o, b) for o in rows[60]['other']) for b in ((1760, 60, 1800, 100), (100, 920, 140, 960))), 'the measured number and the line are drawn')
        first, pics = place_of('Gus', 'other'); check(drawn_on(pics[15]) > 0.05 and all(ring(pics[q]) < 0.02 for q in range(first, len(pics))), ('the second line swings over this place, and the tag waits', first, drawn_on(pics[15]), ring(pics[first])))
        way = {}
        for k in '01':
            rows, out = made[f'tall{k}'].result(); together('a tall clip', rows, TALL, look_place.corner(True, False), {'Ada': (9, 57), 'Ben': None, 'Cleo': None})
            check(all(str(i) in r['marks'] for r in rows[9:40] for i in (0, 1, 2)), 'all three heads are in the picture'); way[k] = rows[50]['marks']['0'][0] - rows[10]['marks']['0'][0]
        check(way['1'] < way['0'] - 100, ('the window goes with the player', way))
        for k in (0, 1):
            rows, _ = made[f'replay{k}'].result(); together(('a replay', k), rows, [LONG], look_place.corner(bool(k), False), {LONG: (9, len(rows))})
            check(len(rows) > 80 and max(abs(t[5] - (t[1] + t[3]) / 2) for r in rows for t in r['tags']) > 12, ('the tag stands aside', k))
        rows, _ = made['middle'].result(); together('a replay in the middle', rows, ['', 'Al'], look_place.corner(True, False), {'Al': (9, len(rows))})
        for k, i, b in (('top', 2, (1700, 60, 1740, 80)), ('low', 3, (100, 920, 140, 960))):
            # wanted from the picture on in which a tag right over the drawn head is off every graphic that is drawn
            rows, _ = made[k].result(); w, h = next((t[3] - t[1], t[4] - t[2]) for r in rows for t in r['tags']); over = [(x - w / 2, y - NT.ABOVE - h, x + w / 2, y - NT.ABOVE) for x, y in (r['marks'][str(i)] for r in rows)]
            q = max(n for n, r in enumerate(rows) if any(NT.lap(over[n], o) for o in r['other'])) + 1; check(q > 9 + 2, (k, 'the graphic holds the tag back', q))
            together(('a replay, a player who comes from under a graphic', k), rows, ['Al' if n == i else '' for n in range(4)], look_place.corner(False, False), {'Al': (q, len(rows))}); check(any(NT.lap(o, b) for o in rows[30]['other']), (k, 'the graphic is drawn'))
        rows, _ = made['nobody'].result(); check(rows and not any(r['tags'] for r in rows), 'a replay of a place has no name, though somebody stands there')
        rows, _ = made['word'].result(); check(any(r['tags'] for r in rows), 'a short name that is a part of another word of the line')
    print(f'ok {CHECKS} checks')
else: print(f'ok {CHECKS} checks, WITHOUT ffmpeg: no part was drawn')
