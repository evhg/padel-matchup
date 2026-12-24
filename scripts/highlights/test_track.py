"""Tests of track.py as it runs: the detector, the pose and the look are stand-ins that give people at known places; the rules are the real ones.
usage: python3 test_track.py"""
import json, os, pickle, runpy, sys, tempfile, types
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ball_3d, people

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


CAM = {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': [0.0, -10.0, 0.0], 'k1': 0.0, 'size': [1920, 1080]}
cam = ball_3d.camera_from_court_json({'camera': CAM})[0]
FPS, N = 30000 / 1001, 240
WHITE, BLACK, GREY = np.array([0.80, 0.5, 0.5]), np.array([0.45, 0.5, 0.52]), np.array([0.53, 0.5, 0.52])
NEAR_L = {0: 0.95, 1: 0.2, 2: 0.95, 3: 0.2}                # the shirts at the near end: 0 and 2 in white, 1 and 3 in black


class Same:
    """The near model's scaler and the look's axes: they pass the numbers on."""
    def transform(self, x): return x[:, :2] if x.shape[1] > 100 else x


class Votes:
    """The near model: a light shirt is player 0, a dark one player 1."""
    classes_ = np.array([0, 1])
    def predict_proba(self, x): return np.array([[0.98, 0.02] if x[0, 0] / 4 > 0.6 else [0.02, 0.98]])


def person(x, y, shirt, box=None, zone=None, ok=1.0, loose=False, h=1.75):
    """Someone at (x, y) metres in this shirt."""
    if box is None:
        f, t = cam.project((x, y, 0.0)), cam.project((x, y, h)); w = 0.2 * (f[1] - t[1]); box = [f[0] - w, t[1], f[0] + w, f[1]]
    col = np.full(9, 0.5); col[:3] = shirt
    return {'box': [float(v) for v in box] + [0.9], 'zone': zone or ('near' if y < 10 else 'far'), 'kp': np.zeros((17, 3)), 'col': col, 'ok': np.array([ok, 0.0, 0.0]), 'id': -1, 'conf': 0.0, 'loose': loose}


TURNED = {**CAM, 'C': [5.0, 20.0, 1.75], 'ypr': [180.0, -10.0, 0.0]}       # the same phone on the other back glass: every place of the court has the same picture


def run(at, far=None, exact=True, near_l=NEAR_L, pose=0.0, lost=60.0, where=CAM):
    """track.py on 8 s. at(f): the people of frame f. far: {player: at(t)} of who.py's sightings, 3 a second: the box where the player is said to be.
    lost: the second from which the court file has no camera. where: the camera of the court file."""
    with tempfile.TemporaryDirectory() as td:
        M = td + '/match'; os.makedirs(M)
        if exact: json.dump({'accuracy': 'exact', 'accuracy_px': 1.3, 'camera': where, 'usable_s': [0.0, 60.0], 'drift': [{'t0': 0.0, 't1': lost, 't': lost / 2, 'ypr_delta': [0, 0, 0], 'n': 9, 'piece': 0}]}, open(M + '/court.json', 'w'))
        json.dump({'pairs': [[0, 1], [2, 3]], 'near_pair': [0], 'sure': [True], 'bin': 1e6, 'far_clips': [[0, 100]], 'static_boxes': [],
                   'sightings': [{'t': k / 3, 'box': b, 'id': i, 'zone': 'far'} for i, g in (far or {}).items() for k in range(24) for b in [g(k * 10)] if b]}, open(M + '/ident-m1.json', 'w'))
        json.dump({'near': [[near_l[i]] + [0.5] * 8 for i in range(4)]}, open(M + '/ident-m1-colours.json', 'w'))
        pickle.dump({'models': {'near': (Same(), Votes())}, 'pca': Same()}, open(M + '/ident-m1-model.pkl', 'wb'))
        seen = {}
        class Finder:
            def __init__(s, m): pass
            def frame(s, img, t, far_score=0.45, loose=False): seen['loose'] = loose; return at(int(round(t * FPS)))
            def poses(s, img, boxes): return [np.concatenate([np.zeros((17, 2)), np.full((17, 1), pose)], 1) for _ in boxes]
        class Session:
            def __init__(s, *a, **k): pass
            def run(s, o, x): return [np.zeros((len(x['pixel_values']), 5, 384), np.float32)]
        new = {'people': types.SimpleNamespace(Finder=Finder, LOOSE_POSE=people.LOOSE_POSE, read_frames=lambda v, t0, d: ((k / FPS, np.zeros((1080, 1920, 3), np.uint8)) for k in range(N))),
               'onnxruntime': types.SimpleNamespace(SessionOptions=lambda: types.SimpleNamespace(), InferenceSession=Session)}
        keep = {k: sys.modules.get(k) for k in (*new, 'court')}; argv, home = sys.argv, os.environ.get('HL_HOME')
        sys.modules.pop('court', None); sys.modules.update(new); os.environ['HL_HOME'] = td; sys.argv = ['track.py', 'v.mp4', M + '/ident-m1', '0', '8', td + '/out.json']
        try: runpy.run_path(os.path.join(HERE, 'track.py'), run_name='track')
        finally:
            sys.argv = argv; os.environ.pop('HL_HOME') if home is None else os.environ.update(HL_HOME=home)
            for k, m in keep.items(): sys.modules.pop(k, None) if m is None else sys.modules.update({k: m})
        return json.load(open(td + '/out.json'))


walk = lambda f, x: x + 0.8 * np.sin(f / 25)               # everybody moves a little: a thing that stands still is no player
near = lambda f: [person(walk(f, 3.0), 6.0, [0.95, 0.5, 0.5]), person(walk(f, 7.0), 6.0, [0.2, 0.5, 0.52])]
L, R = (lambda f: (walk(f, 3.0), 15.0)), (lambda f: (walk(f, 7.0), 15.0))
far = lambda f, a=WHITE, b=BLACK: [person(*L(f), a), person(*R(f), b)]
says = {2: lambda f: person(*L(f), WHITE)['box'], 3: lambda f: person(*R(f), BLACK)['box']}
count = lambda d: {int(k): len(p['f']) for k, p in d['players'].items()}

# all four, with the right names
d = run(lambda f: near(f) + far(f), says)
check(count(d) == {0: 60, 1: 60, 2: 60, 3: 60} and d['far'] == [2, 3] and not d['unlabelled'] and 'guard' not in d, (count(d), d.get('guard')))
check(d['players']['2']['box'][5][0] < d['players']['3']['box'][5][0] and all('zone_only' not in p for p in d['players'].values()), 'player 2 in white stands on the left')

# who.py swapped the far two for the whole clip: no names at the far end, and the near ones stay
swap = {2: says[3], 3: says[2]}
d = run(lambda f: near(f) + far(f), swap)
check(count(d) == {0: 60, 1: 60} and len(d['unlabelled']) == 2 and [g['why'] for g in d['guard']] == ['look', 'look'], (count(d), d.get('guard')))
check(d['far'] == [], d['far'])
check(count(run(lambda f: near(f) + far(f), swap, exact=False)) == {0: 60, 1: 60, 2: 60, 3: 60}, 'without the exact court there is no guard: as before')

# the two far players change places inside their tracks for 2 s: the name goes there, and only there
mix = lambda f: near(f) + (far(f, BLACK, WHITE) if 80 <= f <= 140 else far(f))
d = run(mix, says)
for k in '23':
    f = d['players'][k]['f']; check(not any(84 <= x <= 136 for x in f) and {40, 72, 148, 200} <= set(f), (k, f))
check(sorted((g['id'], g['why']) for g in d['guard']) == [(2, 'look'), (3, 'look')] and all(abs(g['from'] - 80) <= 4 and abs(g['to'] - 140) <= 4 for g in d['guard']), d['guard'])
check(sum(len(u['f']) for u in d['unlabelled']) + sum(count(d).values()) == 240, 'nobody is lost: the stretch is a track without a name')

# the far two in like shirts: nothing can check their names, so there are none
d = run(lambda f: near(f) + far(f, GREY, BLACK), says, near_l={**NEAR_L, 2: 0.2, 3: 0.14})
check(count(d) == {0: 60, 1: 60} and [g['why'] for g in d['guard']] == ['blind', 'blind'], (count(d), d.get('guard')))
check(count(run(lambda f: near(f) + far(f, GREY, BLACK), says, exact=False, near_l={**NEAR_L, 2: 0.2, 3: 0.14})) == {0: 60, 1: 60, 2: 60, 3: 60}, 'without the exact court: as before')

# someone behind the far glass gets no name, whatever who.py says
out = lambda f: (walk(f, 3.0), 22.5)
d = run(lambda f: near(f) + [person(*out(f), WHITE), person(*R(f), BLACK)], {2: lambda f: person(*out(f), WHITE)['box'], 3: says[3]})
check(2 not in count(d) and all(g['id'] != 2 for g in d.get('guard', [])), (count(d), d.get('guard')))

# at the near end: a wrong stretch goes too
cross = lambda f: [person(walk(f, 3.0), 6.0, [0.2, 0.5, 0.52] if 80 <= f <= 116 else [0.95, 0.5, 0.5]), person(walk(f, 7.0), 6.0, [0.95, 0.5, 0.5] if 80 <= f <= 116 else [0.2, 0.5, 0.52])]
d = run(cross)
check(all(not any(84 <= x <= 112 for x in d['players'][k]['f']) and len(d['players'][k]['f']) >= 48 for k in '01'), {k: p['f'] for k, p in d['players'].items()})

# at the net a box of half a body can get the label of the other end: it starts a second tracklet while the first one still lives. One body, one name (look_guard.goes_on)
def halves(f):
    a, b = near(f); x0, y0, x1, y1 = a['box'][:4]; half = [x0, y0, x1, y0 + 0.6 * (y1 - y0)]
    twin = lambda z: person(0, 6.0, [0.95, 0.5, 0.5], box=half, zone=z)
    return [a, b] if f < 100 else [a, b, twin('far')] if f < 108 else [twin('near'), b]
d = run(halves)
check(count(d) == {0: 60, 1: 60} and not d['unlabelled'], (count(d), [u['f'] for u in d['unlabelled']]))
check(count(run(halves, exact=False))[0] < 40, 'without the exact court: as before, the shorter tracklet has no name')

# a near player at the picture's edge without a clear shirt: held, with the name of the track, for the zone only (at 4.6 m: a box that ends at y 960 there is behind the side wall)
def edge(f):
    x = 200 - min(f, 100) * 1.9
    return [person(0, 5, [0.95, 0.5, 0.5], box=[x if f < 100 else 2, 600, x + 160, 1060], ok=0.0 if f >= 100 else 1.0, loose=f >= 100), near(f)[1]]
d = run(edge)
check(count(d) == {0: 60, 1: 60} and d['players']['0']['zone_only'] == list(range(100, 240, 4)) and 'zone_only' not in d['players']['1'], (count(d), d['players']['0'].get('zone_only')))
# ... and one who was never seen well gets no name: nothing says who it is
d = run(lambda f: [person(0, 5, [0.95, 0.5, 0.5], box=[2, 500 - f / 2, 160, 960 - f / 2], ok=0.0, loose=True), near(f)[1]])
check(count(d) == {1: 60} and len(d['unlabelled']) == 1, count(d))
# the pose step between two detections: a weak pose holds a player at the edge (exact court), and nobody else
d = run(edge, pose=0.25)
check(len(d['players']['0']['f']) > 80 and len(d['players']['1']['f']) == 60 and 102 in d['players']['0']['zone_only'], count(d))
check(count(run(edge, pose=0.25, exact=False)) == {0: 60, 1: 60}, 'without the exact court no weak pose')
top = lambda f: [person(0, 5, [0.95, 0.5, 0.5], box=(lambda b: [b[0], 2, b[2], b[3]])(near(f)[0]['box'])), near(f)[1]]      # only the top edge cuts this box: the feet are in the picture, and the full rule stays
check(count(run(top, pose=0.25)) == {0: 60, 1: 60}, 'no weak pose for a box at the top edge')

# --- who counts as "on the court" ---
# the camera is lost after 3 s, and later a spectator at Y 22.5 m stands where player 2 was: no camera, no far name
late = lambda f: person(*(L(f) if f < 90 else out(f)), WHITE)
d = run(lambda f: near(f) + [late(f), person(*R(f), BLACK)], {2: lambda f: late(f)['box'], 3: says[3]}, lost=3.0)
check(all(max(d['players'][k]['f'], default=0) <= 90 for k in '23' if k in d['players']) and count(d)[0] == count(d)[1] == 60, (count(d), d.get('guard')))
check(run(lambda f: near(f) + far(f), says, lost=0.1)['far'] == [], 'nobody is proven on the floor without a camera')
check(run(lambda f: near(f) + far(f), says, lost=3.0)['far'] == [], 'three of eight seconds are not half: a picture without a camera proves nothing')
d = run(lambda f: near(f) + far(f), says, lost=5.0)
check(count(d).get(2, 0) >= 35 and max(d['players']['2']['f']) <= 150 and 'no camera' in {g['why'] for g in d['guard']}, (count(d), d['guard']))
# spectators beside the glass of either end, in the shirt of a player: no name, and the far pair is still checked as a pair. Also with the camera on the other glass
glass = lambda f: person(walk(f, 5.0), 21.2, WHITE)                                                         # behind the far glass
side = lambda f: person(0, 0, [0.95, 0.5, 0.5], box=(lambda q, t: [q[0] - 60, t[1], q[0] + 60, q[1]])(cam.project((-1.5, 7.0 + 0.8 * np.sin(f / 25), 0.0)), cam.project((-1.5, 7.0, 1.75))), zone='near')      # beside the near half
watch = lambda f: [glass(f), side(f)]
plain = run(mix, says)
for where in (CAM, TURNED):
    d = run(lambda f: mix(f) + watch(f), says, where=where)
    check({k: d['players'][k]['f'] for k in '23'} == {k: plain['players'][k]['f'] for k in '23'} and d['guard'] == plain['guard'], ('spectators change nothing for the far pair', count(d), d['guard'], plain['guard']))
    check(all(not any(np.allclose(b[:4], side(f)['box'][:4], atol=0.6) for f, b in zip(p['f'], p['box'])) for p in d['players'].values()) and count(d)[0] == 60, ('no name beside the court', count(d)))
    check(2 not in count(run(lambda f: near(f) + [glass(f), person(*R(f), BLACK)], {2: lambda f: glass(f)['box'], 3: says[3]}, where=where)), 'no name behind the far glass')
d = run(lambda f: [side(f), near(f)[1]])      # and no player there to take the name: still nobody
check(count(d) == {1: 60} and len(d['unlabelled']) == 1, ('beside the near half', count(d)))
def cut(f):      # ... and when the side edge of the picture cuts the box: its lower edge is in the picture, so the feet say where the person is (1 m outside the side wall)
    q, t = (cam.project((-1.0, 5.8 + 1.7 * f / N, z)) for z in (0.0, 1.75))
    return person(0, 0, [0.95, 0.5, 0.5], box=[2.0, t[1], 70.0, q[1]], zone='near')
d = run(lambda f: [cut(f), near(f)[1]])
check(count(d) == {1: 60} and len(d['unlabelled']) == 1, ('beside the near half, cut by the side edge of the picture', count(d)))
check(run(mix, says, where=TURNED)['players'] == plain['players'], 'the other back glass gives the same names')
# a track whose feet are proven on the floor for less than half of its pictures is nobody's: a spectator whose box reaches onto the court for some time
reach = lambda n: lambda f: person(walk(f, 3.0), 22.0 if f < n else max(17.0, 22.0 - (f - n) / 8), WHITE)
for n, named in ((140, False), (0, True)):
    p = reach(n); d = run(lambda f: near(f) + [p(f), person(*R(f), BLACK)], {2: lambda f: p(f)['box'], 3: says[3]})
    check((2 in count(d)) == named, (n, count(d), d.get('guard')))

# --- a name that no pair of shirts has checked is no name ---
# the two far players meet, one leaves the picture, and the track of player 2 goes on over the partner, in a mild haze that one shirt alone does not betray
HAZE = BLACK + [0.10, 0, 0]
to = lambda f: (3.0 + min(f, 110) * 0.017, 15.0)
fro = lambda f: (7.0 - min(f, 110) * 0.017, 15.0)
def meet(f): return near(f) + ([person(*to(f), WHITE), person(*fro(f), BLACK)] if f < 112 else [person(4.87 + 0.5 * np.sin((f - 112) / 25), 15.0, HAZE)])
tell = {2: lambda f: person(*(to(f) if f < 112 else (4.87 + 0.5 * np.sin((f - 112) / 25), 15.0)), WHITE)['box'], 3: lambda f: person(*fro(f), BLACK)['box'] if f < 112 else None}
d = run(meet, tell)
check(max(d['players']['2']['f']) < 112 and len(d['players']['2']['f']) >= 20 and 'unchecked' in {g['why'] for g in d['guard']}, (d['players']['2']['f'], d['guard']))

# --- after the guard took a stretch out, every number of the tracklet is of what is left ---
d = run(mix, says)
for k in (2, 3):
    own = [x for x in d['tracklets'] if x['id'] == k]; f = d['players'][str(k)]['f']
    check(sum(x['n'] for x in own) == len(f) < 60 and own[0]['from'] == f[0] and own[-1]['to'] == f[-1] and max(own[0]['score']) == 10.0 * sum(1 for j in range(24) if any(abs(j * 10 - x) <= 1.6 for x in f)), (own, len(f)))
check(sum(x['n'] for x in d['tracklets']) == 240 and all(max(x['score']) <= 0 for x in d['tracklets'] if x['id'] < 0), d['tracklets'])
# ... also when nothing is left at one end of it: the span ends where the name ends
d = run(lambda f: near(f) + (far(f, BLACK, WHITE) if f > 170 else far(f)), says)
own = [x for x in d['tracklets'] if x['id'] == 2]
check(len(own) == 1 and own[0]['to'] == d['players']['2']['f'][-1] < 176 and own[0]['n'] == len(d['players']['2']['f']), own)
d = run(cross)      # the near end: the guard takes a middle stretch out
for k in (0, 1):
    own = [x for x in d['tracklets'] if x['id'] == k]; f = d['players'][str(k)]['f']
    check(sum(x['n'] for x in own) == len(f) and min(x['from'] for x in own) == f[0] and max(x['to'] for x in own) == f[-1], (own, len(f)))
print('ok', CHECKS, 'checks')
