"""The opening with the players (fight_card.py), its portraits (portrait_search.py), its three hits (opening_shots.py) and their checks (look_checks.py), on made-up numbers and
drawn pictures, with planted faults. It needs numpy, scipy, opencv, pillow and soundfile, and no model. With an ffmpeg it also cuts three hits out of a small drawn film.
A Python without them leaves everything out, and says so in its line: tests/highlights-python-ci.test.ts reads that line.
run: python scripts/highlights/test_opening.py"""
import atexit, copy, json, math, os, re, shutil, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
try: import cv2, numpy as np, PIL, scipy.signal, soundfile as sf          # noqa: F401
except ImportError as e: print(f'ok 0 checks, WITHOUT {e.name}: the opening was not checked'); sys.exit(0)
T = tempfile.mkdtemp(prefix='opening-'); atexit.register(shutil.rmtree, T, True)
if not os.path.exists(os.path.join(os.environ.get('HL_HOME') or '/nowhere', 'fonts', 'BarlowCondensed-ExtraBoldItalic.ttf')):          # the font of the app stands in for the house font
    os.makedirs(f'{T}/fonts'); os.environ['HL_HOME'] = T
    for w in ('Bold', 'ExtraBold', 'ExtraBoldItalic', 'Medium', 'SemiBold'): os.symlink(os.path.join(HERE, '../../src/lib/og/fonts/Inter-ExtraBold.ttf'), f'{T}/fonts/BarlowCondensed-{w}.ttf')
import contextlib, io
import fight_card as FC, fight_open as FO, look_checks as LC, opening_shots as OS, portrait as PT, portrait_checks as PC, portrait_search as PS, ways_out as WO
n = [0]; FPS = 30000 / 1001


def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)


def stops(f):
    try: f(); return False
    except SystemExit: return True


# ================================================================ portrait.py: which proven faces go on, with names and without
def proven(who, match=None, broken_=False, **env):
    """portrait.py's main() on 4 players with 3 moments each, 2 s apart, without a model or a film. who: {player: the numbers of the face in its moments}. -> (portraits.json, PORTRAIT_FACES, PORTRAIT_PROOF or None)"""
    d_ = tempfile.mkdtemp(dir=T); os.makedirs(f'{d_}/kf'); rows_ = [(k, n_) for k in range(4) for n_ in range(3)]; t_ = [2.0 * i_ + 1 for i_ in range(12)]; open(f'{d_}/kf_times.txt', 'w').write('\n'.join(map(str, t_))); box_ = np.array([[50.0, 20.0, 150.0, 170.0, 0.9]] * 12, np.float32); KP = np.ones((12, 17, 3)) * 0.9; KP[:, :, 0] = np.linspace(80, 120, 17); KP[:, 3, 0], KP[:, 4, 0] = 80, 120
    names_ = [f'{i_ + 1:06d}.jpg' for i_ in range(12)]; np.savez(f'{d_}/feat2.npz', box=box_, kp=KP, frame=np.arange(12), names=np.array(names_)); open(f'{d_}/dets.jsonl', 'w').close(); [cv2.imwrite(f'{d_}/kf/{n_}', np.zeros((180, 320, 3), np.uint8)) for n_ in names_]
    json.dump({'sightings': [{'id': k, 'f': names_[i_], 'zone': 'near', 'box': [50.0, 20.0, 150.0, 170.0], 'conf': 0.99, 'margin': 9.0} for i_, (k, _) in enumerate(rows_)]}, open(f'{d_}/ident-m1.json', 'w')); match is None or json.dump(match, open(f'{d_}/match-1.json', 'w'))
    row_ = np.array([80, 40, 40, 50, 90, 55, 110, 55, 100, 68, 92, 80, 108, 80, 0.95], np.float32); film_ = lambda cmd, **k: types.SimpleNamespace(stdout=io.BytesIO(bytes([10 * (1 + int(float(cmd[cmd.index('-ss') + 1]) // 2))]) * (320 * 180 * 3)), wait=lambda: 0)          # the picture of each moment is one grey value
    rec_ = types.SimpleNamespace(alignCrop=lambda im, f: im, feature=lambda im: [np.array(who[rows_[int(im[0, 0, 0]) // 10 - 1][0]][rows_[int(im[0, 0, 0]) // 10 - 1][1]])]); keep = {k: getattr(PT, k) for k in ('models', 'detect_near', 'looks', 'subprocess')}; argv_, env_ = sys.argv, dict(os.environ)
    PT.models = lambda: (0, rec_); PT.detect_near = lambda *a_: row_.copy(); PT.looks = lambda im, f: dict(sharp=900.0, aniso=0.5, eyes_dark=0.3, mouth_dark=0.1, smile=0.95, light=135.0, burnt=0.0, half=0.1, skin=0.6, w=96.0); PT.subprocess = types.SimpleNamespace(run=lambda *a_, **k_: types.SimpleNamespace(stdout='{"streams": [{"width": 320, "height": 180, "r_frame_rate": "30/1"}]}'), Popen=film_, PIPE=-1)
    sys.argv = ['x', d_, 'film', f'{d_}/p.json', f'{d_}/ident-m1.json']; os.environ.update(PORTRAIT_FACES=f'{d_}/f.json', **{k: v.replace('<d>', d_) for k, v in env.items()})
    try:
        if broken_: open(f'{d_}/p.json', 'w').write('{"old": []}'); dump_ = json.dump
        def half(d, fh, **k): fh.write('{"0": ['); raise OSError('no space left')
        if broken_: PT.json.dump = lambda d, fh, **k: (half if 'p.json' in fh.name else dump_)(d, fh, **k)
        try:
            with contextlib.redirect_stdout(io.StringIO()): PT.main()
        except OSError: return open(f'{d_}/p.json').read()
        finally:
            if broken_: json.dump = dump_
    finally: [setattr(PT, k, v) for k, v in keep.items()]; sys.argv = argv_; os.environ.clear(); os.environ.update(env_)
    return (*(json.load(open(f'{d_}/{n_}.json')) for n_ in ('p', 'f')), json.load(open(f'{d_}/proof.json')) if os.path.exists(f'{d_}/proof.json') else None)


E = np.eye(128); own_ = lambda k, i: (lambda v: v / np.linalg.norm(v))(0.8 * E[k] + 0.3 * E[20 + i]); four_ = {k: [own_(k, i_) for i_ in range(3)] for k in range(4)}; BARE = {'PORTRAIT_NAMES': '0', 'PORTRAIT_PROOF': '<d>/proof.json'}; unsure = {'roster': {}, 'names': {'0': 'Nora', '1': '', '2': '', '3': None}}
p_, f_, w_ = proven(four_); check(sorted(f_) == list('0123') and all(p_[k] for k in '0123') and w_ is None, 'four sure names: the proven faces of each player, and no proof beside them')
check(proven(four_, broken_=True) == '{"old": []}', 'planted: the disk is full while portraits.json is written: no half of a file in its place'); p_, f_, w_ = proven(four_, unsure); check(sorted(f_) == ['0'], 'with a name that is not sure and no word from the job: only the named player, as before'); p_, f_, w_ = proven(four_, unsure, **BARE); check(sorted(f_) == list('0123') and [len(f_[k]) for k in '0123'] == [3] * 4 and w_ == {str(k): [6.0 * k + 1, 6.0 * k + 3, 6.0 * k + 5] for k in range(4)}, f'the opening without names: every player with proven faces, and when: {w_}')
odd_ = {**four_, 1: [own_(1, 0), own_(1, 1), E[60]], 3: [E[61], E[62], E[63]]}; p_, f_, w_ = proven(odd_, unsure, **BARE); check(w_['1'] == [7.0, 9.0] and w_['3'] == [] and sorted(f_) == list('012') and not p_['3'], f'planted: a stranger in one moment of a player, and a track of three strangers: neither is proven: {w_}')
twin_ = {**four_, 1: [(lambda v: v / np.linalg.norm(v))(0.5 * E[0] + 0.75 * E[1] + 0.3 * E[20 + i_]) for i_ in range(3)]}; like_ = float(np.dot(PC.mean_face(twin_[0]), PC.mean_face(twin_[1]))); check(PC.ONE_PERSON < like_ < PC.ONE_PERSON_SURE, f'two tracks that can be one person: {like_}')
check(sorted(proven(twin_)[1]) == list('0123') and sorted(proven(twin_, unsure)[1]) == ['0'], 'with sure names: two people, or the one with the name'); p_, f_, w_ = proven(twin_, unsure, **BARE); check(sorted(f_) == ['2', '3'] and w_['0'] == w_['1'] == [] and not p_['0'] and not p_['1'], f'planted: without names neither is proven, also not the one that has a name: no player twice on the card: {w_}'); check(sorted(proven(twin_, None, **BARE)[1]) == ['2', '3'], 'and also when the match file says that all names are sure')

# ================================================================ portrait_search.py
# ---- who: a wrong face never gets a name
E = np.eye(128); face = lambda k, own=0.8, i=9: (lambda v: v / np.linalg.norm(v))(own * E[k] + 0.3 * E[20 + i])
refs = {str(k): [face(k, i=i).tolist() for i in range(3)] for k in range(4)}
check([PS.whose(face(k), refs) for k in range(4)] == ['0', '1', '2', '3'], 'each face goes to its player'); check(PS.whose(E[50], refs) is None, 'planted: a stranger has no name')
check(PS.whose((E[0] + E[1]) / math.sqrt(2), refs) is None, 'planted: a face that is as near to two players has no name'); weak = 0.5 * E[0] + math.sqrt(1 - 0.5 ** 2) * E[60]
check(PS.whose(weak, refs) is None and PS.whose(weak, refs, near=0.45) == '0', 'planted: a face that is a little like a player: a passer-by, no name'); check(PS.whose(face(0), {'1': refs['1']}) is None, 'a player without proven faces is not looked for'); check(PS.whose(face(0), {}) is None, 'no faces, no names')
three = {k: refs[k] for k in '012'}; of3 = lambda a, b: (lambda v: v / np.linalg.norm(v))(a * E[0] + b * E[1] + math.sqrt(max(0.0, 1 - a * a - b * b)) * E[60])
check(PS.whose(of3(0.55, 0.05), refs) == '0' and PS.whose(of3(0.55, 0.05), three) is None, 'planted: a face at 0.54 of a player, with one player who has no proven faces: it can be that one, so no name'); check(PS.whose(of3(0.75, 0.05), three) == '0', 'a clear face has its name with three players too')
check(PS.whose(of3(0.75, 0.62), refs) == '0' and PS.whose(of3(0.75, 0.62), three) is None, 'planted: with three players the next one must be further away')
# ---- the bodies of the key pictures
looks = {'info': {'w': 3840, 'h': 2160}, 'size': [1280, 720], 'pictures': [[1.0, [[100, 200, 200, 500], [600, 300, 640, 400]]], [2.0, None], [3.0, [[600, 300, 640, 400]]]]}
B = PS.bodies(looks); check(list(B) == [1.0] and len(B[1.0]['big']) == 1 and len(B[1.0]['all']) == 2 and abs(B[1.0]['big'][0][3] - 500 / 720) < 1e-9, f'only a picture with a large body is read: {B}'); check(PS.bodies({}) == {}, 'nothing seen is no error')
# ---- only who stands on the court: a made-up camera at the near glass. A player at 4.7 m and at 2 m, one who sits beside the court, one on the next court
court_ = {'accuracy': 'exact', 'camera': {'f': 830.0, 'C': [8.0, 0.0, 1.8], 'ypr': [0.0, 5.0, 0.0], 'k1': -0.002, 'size': [1920, 1080]}}; import point_finder as PF


def stands(x, y, tall=1.75):
    """The detector's box of a body on the place (x, y) of the court, as it is in the picture of 1280."""
    fl = PF.Floor(court_, (1280, 720)); (u, v), (_, top) = fl.pixel(fl.cam(1.0), [(x, y, 0), (x, y, tall)])[0]; w = 0.2 * (v - top); return [float(u - w), float(max(0, top)), float(u + w), float(min(720, v)), 0.9]


walk_, close_, beside_, next_ = stands(6.5, 4.7), stands(7.5, 2.0), stands(10.8, 4.6), stands(12.0, 4.5); looks_ = {'info': {'w': 3840, 'h': 2160}, 'size': [1280, 720], 'pictures': [[1.0, [walk_, beside_]], [2.0, [beside_, next_]], [3.0, [close_]]]}
check(all((b_[3] - b_[1]) / 720 >= PS.BODY for b_ in (walk_, close_, beside_, next_)) and close_[3] == 720 and len(PS.bodies(looks_)) == 3, 'four bodies that are large enough, one of them so near that the picture cuts the feet off'); on_ = PS.on_court(looks_, court_); B = PS.bodies(looks_, on=on_)
check(list(B) == [1.0, 3.0] and len(B[1.0]['big']) == 1 and abs(B[1.0]['big'][0][0] - walk_[0] / 1280) < 1e-9 and len(B[1.0]['all']) == 2, f'planted: a bystander beside the court and one on the next court: nobody looks at their faces; the player beside whom one stands knows of it: {B}')
moved_ = dict(court_, no_camera_s=[[0.5, 1.5, 'the phone moved']]); check(list(PS.bodies(looks_, on=PS.on_court(looks_, moved_))) == [1.0, 3.0], 'a time without its own camera has the nearest one'); check(stops(lambda: PS.on_court(looks_, None)) and stops(lambda: PS.on_court(looks_, {})), 'no exact court: it says so')


def whole_film(e, court=court_):
    """The search in a made-up film: every body has a face with the numbers e. -> (what portraits.json has, the players for whom moments were read in 4K)"""
    d_ = tempfile.mkdtemp(dir=T); json.dump({}, open(f'{d_}/p.json', 'w')); json.dump(refs, open(f'{d_}/f.json', 'w')); json.dump(looks_, open(f'{d_}/point-looks.json', 'w')); json.dump({'court': court}, open(f'{d_}/court-exact.json', 'w')); asks_ = []; import film_clips as FCL
    det_ = types.SimpleNamespace(setInputSize=lambda s_: None, detect=lambda im: (0, np.array([[20, 20, 60, 70, 35, 45, 65, 45, 50, 60, 38, 75, 62, 75, 0.95]], np.float32))); keep = {(m, k): getattr(m, k) for m, k in ((PS, 'wanted'), (PS, 'face_print'), (PS, 'bursts'), (PS.PT, 'models'), (PS.PT, 'looks'), (PS.PT, 'face_score'), (FCL, 'probe'))}
    PS.wanted = lambda film, info, times, threads, wrap: ((t_, np.zeros((1080, 1920, 3), np.uint8)) for t_ in times); PS.face_print = lambda *a_: e; PS.bursts = lambda film, info, moments, *a_: asks_.extend(o['k'] for o in moments) or []; PS.PT.models = lambda: (det_, 0); PS.PT.looks = lambda im, f: dict(L); PS.PT.face_score = lambda f: dict(G0); FCL.probe = lambda f: {'w': 3840, 'h': 2160, 'fps': 60, 'trc': ''}
    was_, argv_ = sys.modules.get('rtmlib'), sys.argv; sys.modules['rtmlib'] = types.SimpleNamespace(RTMPose=lambda *a_, **k_: None); sys.argv = ['x', d_, f'{d_}/m.json', f'{d_}/p.json', 'film', f'{d_}/f.json']
    try: PS.main(); return json.load(open(f'{d_}/p.json')), asks_
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]; sys.argv = argv_; sys.modules.pop('rtmlib'); was_ and sys.modules.update(rtmlib=was_)


# ---- asked twice (26 December 2026): the clips have few and poor faces of a player, the film has more. The faces that are found go to the proven ones, one for each moment, and all are asked once more
unit = lambda **k: (lambda v: v / np.linalg.norm(v))(sum(a_ * E[int(q_[1:])] for q_, a_ in k.items())); film_of = lambda *rows: [{'e': e_, 't': t_, 's': 0.5, 'n': n_} for n_, (e_, t_) in enumerate(rows)]
poor = {**refs, '2': [unit(e2=0.6, e70=0.8).tolist()]}; plain_, side_, other_ = unit(e2=0.9, e71=0.436), unit(e2=0.85, e72=0.53), unit(e2=0.45, e90=0.893)          # the player in good light; another look of the player; a stranger who is a little like the player
check([PS.whose(e_, poor) for e_ in (plain_, side_, other_)] == ['2', None, None], 'the clips alone find one look of the player'); F_ = film_of((plain_, 10.0), (plain_, 20.0), (plain_, 30.0), (side_, 40.0), (other_, 50.0), (face(0), 60.0), (E[50], 70.0))
def twice(rows, refs_, named=()):
    with contextlib.redirect_stdout(io.StringIO()) as f_: got_ = PS.again(rows, refs_, named)
    return [(o['n'], o['k']) for o in got_[0]], got_[1], f_.getvalue()
got_, big_, said_ = twice(F_, poor); check(got_ == [(0, '2'), (1, '2'), (2, '2'), (3, '2'), (5, '0')], f'the second time the other look has its player; planted: the stranger and somebody else have none: {got_}')
check([len(big_[k]) for k in '0123'] == [4, 3, 4, 3] and np.allclose(big_['2'][1:], [plain_] * 3) and big_['2'][0] == poor['2'][0] and "'2': '3 -> 4'" in said_ and len(poor['2']) == 1, f'the larger set: the proven faces, and those of the first pass: {said_}')
check(PS.NEAR == 0.52 and PC.OWN_LEAD == 0.10 and PS.whose(other_, big_) is None and PS.whose(side_, big_) == '2', 'the limits are the same; the larger set says it, for the seconds in 4K too')
# one more time and not two: a chain of looks, each like the one before
chain = [unit(e2=0.6, e70=0.8), unit(e2=0.8, e70=0.2, e71=0.56), unit(e2=0.62, e71=0.55, e72=0.56), unit(e2=0.25, e72=0.968)]; got_ = twice(film_of(*[(e_, 10.0 * n_) for n_, e_ in enumerate(chain)]), poor); third = PS.whose(chain[3], {**got_[1], '2': [*got_[1]['2'], chain[2].tolist(), chain[3].tolist()]})
check([n_ for n_, _ in got_[0]] == [0, 1, 2] and third == '2', f'planted: a face that only a third pass would take: {got_[0]} {third}')
# one face for each moment: a hundred pictures of one second are one face, the best one
many = film_of(*[(plain_, 10.0 + 0.03 * n_) for n_ in range(100)], (face(2), 14.5)); many[7]['s'] = 0.9; many[7]['e'] = face(2, i=5); got_ = twice(many, poor)[1]['2']; check(len(got_) == 3 and np.allclose(sorted(got_[1:]), sorted([face(2, i=5).tolist(), face(2).tolist()])), f'planted: a hundred pictures of one second: one face, the best: {len(got_)}')
# two players that come to look like one person: the first answer stays, with the first faces
near2 = {**refs, '2': [unit(e2=0.8, e70=0.6).tolist()], '3': [unit(e2=0.44, e3=0.9).tolist()]}; odd = film_of((unit(e2=0.75, e70=0.45, e3=0.3), 10.0), (unit(e2=0.8, e70=0.42, e3=0.27), 20.0)); got_ = twice(odd, near2); check(PC.two_of_one(near2, ()) == set() and got_[0] == [(0, '2'), (1, '2')] and got_[1] is near2 and 'players 2, 3 look like one person' in got_[2], f'planted: the larger set looks like one person: the first answer: {got_[0]} {got_[2]}')
got_ = twice(odd, near2, {'0', '1', '2', '3'}); check(got_[1] is not near2 and got_[2].startswith('portrait search: asked again'), 'four sure names: two people may look more alike (0.60), as in the clips'); got_ = twice(film_of((E[50], 1.0)), refs); check(got_[0] == [] and got_[1] is refs and got_[2] == '', 'nothing found: as before'); check(twice([], refs)[:2] == ([], refs), 'no faces')
# ---- what the first pass proves, for a player with one proven moment in the clips (an opening without names)
def first(rows, refs_=poor, span=(100.0, 900.0)): return PS.first_proof([dict(o, face=(r_ + ([0.4, 0.4, 0.03, 0.06],))[2]) for o, r_ in zip(film_of(*(r_[:2] for r_ in rows)), rows)], refs_, span and list(span))
row8 = [(plain_, 150.0 + 30 * n_) for n_ in range(8)]; got_ = first(row8); check(got_['players']['2'] == {'moments': [t_ for _, t_ in row8], 'outside': 0, 'shared': 0} and got_['one'] == [] and got_['players']['0']['moments'] == [], f'eight moments of the player: {got_}')
got_ = first([*row8, (plain_, 99.9), (plain_, 900.1), (plain_, 100.0), (plain_, 900.0)])['players']['2']; check(len(got_['moments']) == 10 and got_['outside'] == 2 and min(got_['moments']) == 100.0 and max(got_['moments']) == 900.0, f'planted: guard 1: a face before the first rally and one after the last do not count: {got_}'); got_ = first(row8, span=None)['players']['2']; check(got_['moments'] == [] and got_['outside'] == 8, 'planted: no rally is known: nothing counts')
both_ = unit(e2=0.68, e0=0.56, e70=0.47); near_ = [float(np.dot(both_, PC.mean_face(poor[k_]))) for k_ in '20']; check(PS.whose(both_, poor) == '2' and near_[1] >= PS.NEAR and near_[0] - near_[1] >= PC.OWN_LEAD, f'a face that the search gives to player 2, and that is near to player 0 too: {near_}')
got_ = first([*row8, (both_, 500.0)])['players']; check(got_['2']['shared'] == 1 and 500.0 not in got_['2']['moments'] and got_['0']['moments'] == [], f'planted: guard 2: a second player could claim it: it does not count: {got_}')
got_ = first([*row8, (face(2), 150.0, [0.6, 0.4, 0.03, 0.06])])['players']['2']; check(got_['shared'] == 2 and got_['moments'] == [t_ for _, t_ in row8[1:]], f'planted: guard 2: two faces of one picture cannot both be the player: neither counts: {got_}'); got_ = first([*row8, (face(2), 150.0, [0.405, 0.41, 0.028, 0.06])])['players']['2']; check(got_['shared'] == 0 and len(got_['moments']) == 8 and PS.two_faces([0.4, 0.4, 0.03, 0.06], [0.4, 0.47, 0.03, 0.06]) and not PS.two_faces([0.4, 0.4, 0.03, 0.06], [0.41, 0.38, 0.03, 0.06]), f'the same face from two bodies that overlap is one face: {got_}'); check(first([*row8, (other_, 500.0), (E[50], 510.0)])['players']['2'] == first(row8)['players']['2'], 'a stranger, and one who is a little like the player: no moment')
check(len(first([(plain_, 150.0 + 0.5 * n_) for n_ in range(8)])['players']['2']['moments']) == 1, 'planted: eight pictures of one moment are one moment')
odd3 = [(unit(e2=0.75, e70=0.57, e3=0.16), 150.0 + 30 * n_) for n_ in range(8)]; big3 = {**near2, '2': [*near2['2'], *(e_.tolist() for e_, _ in odd3)]}; check(PC.two_of_one(near2, ()) == set() and PC.two_of_one(big3, ()) == {'2', '3'} == set(first(odd3, near2)['one']) and len(first(odd3, near2)['players']['2']['moments']) == 8 and PC.two_of_one(big3, {'2', '3'}) == set(), 'planted: guard 3: with the moments of the film two players look like one person, and neither the clips alone nor one of the eight faces says it; the limit is the strict one: with sure names these two could be two')
chain8 = [*((unit(e2=0.8, e70=0.2, e71=0.56), 150.0 + 30 * n_) for n_ in range(7)), (unit(e2=0.62, e71=0.55, e72=0.56), 700.0)]; got_ = first(chain8)['players']['2']['moments']; check(len(got_) == 7 and len(twice(film_of(*chain8), poor)[0]) == 8, f'planted: seven of the first pass and one that only the second pass finds: seven count: {got_}')
# the whole search with it: what it keeps, what the seconds in 4K are asked against, and a list of an older run
def at_ask(n_): return 10.0 * n_ + 1 + 100 * (n_ >= 4) + 100 * (n_ >= 8)      # the pictures of an opening without names: three separate stretches of the film
def kept_run(rows_e, seen_=None, names_=None, ask_=None, limit_=None, shots_=None):
    """main() on made-up pictures, one body in each; rows_e: the numbers of the face of each. ask_: {"proof", "clips", "points"} of an opening without names. -> (the file of SEARCH_SEEN, the refs that bursts() got, the ways out; with ask_ also PORTRAIT_FILM or None, and the log)"""
    d_ = tempfile.mkdtemp(dir=T); json.dump({}, open(f'{d_}/p.json', 'w')); json.dump(poor, open(f'{d_}/f.json', 'w')); json.dump({'names': {}, 'roster': 1}, open(f'{d_}/match-1.json', 'w')); json.dump({'info': {'w': 3840, 'h': 2160}, 'size': [1280, 720], 'pictures': [[at_ask(n_) if ask_ else 10.0 * n_ + 1, [walk_]] for n_ in range(len(rows_e))]}, open(f'{d_}/point-looks.json', 'w')); json.dump({'court': court_}, open(f'{d_}/court-exact.json', 'w')); got = []; import film_clips as FCL
    det_ = types.SimpleNamespace(setInputSize=lambda s_: None, detect=lambda im: (0, np.array([[20, 20, 60, 70, 35, 45, 65, 45, 50, 60, 38, 75, 62, 75, 0.95]], np.float32))); keep = {(m, k): getattr(m, k) for m, k in ((PS, 'wanted'), (PS, 'face_print'), (PS, 'bursts'), (PS.PT, 'models'), (PS.PT, 'looks'), (PS.PT, 'face_score'), (FCL, 'probe'))}; it_ = iter(rows_e)
    PS.wanted = lambda film, info, times, threads, wrap: ((t_, np.zeros((1080, 1920, 3), np.uint8)) for t_ in times); PS.face_print = lambda *a_: next(it_); PS.bursts = lambda film, info, moments, refs_, *a_: got.append((len(moments), refs_)) or (shots_(len(got) - 1) if shots_ else []); PS.PT.models = lambda: (det_, 0); PS.PT.looks = lambda im, f: dict(L); PS.PT.face_score = lambda f: dict(G0); FCL.probe = lambda f: {'w': 3840, 'h': 2160, 'fps': 60, 'trc': ''}
    was_, argv_ = sys.modules.get('rtmlib'), sys.argv; sys.modules['rtmlib'] = types.SimpleNamespace(RTMPose=lambda *a_, **k_: None); sys.argv = ['x', d_, f'{d_}/m.json', f'{d_}/p.json', 'film', f'{d_}/f.json']; os.environ['SEARCH_SEEN'] = f'{d_}/seen.json'; names_ is None or os.environ.update(PORTRAIT_NAMES=names_)
    if seen_ is not None: json.dump(seen_, open(f'{d_}/seen.json', 'w'))
    if ask_: json.dump(ask_['proof'], open(f'{d_}/sure.json', 'w')); json.dump({'clips': ask_['clips']}, open(f'{d_}/clips.json', 'w')); ask_['points'] is None or json.dump({'points': ask_['points']}, open(f'{d_}/point-finder.json', 'w')); os.environ.update(PORTRAIT_FILM=f'{d_}/film.json', PORTRAIT_PROOF=f'{d_}/sure.json')
    if limit_ is not None: os.environ['SEARCH_LIMIT'] = str(limit_)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: PS.main()
        ans_ = json.load(open(f'{d_}/seen.json')) if os.path.exists(f'{d_}/seen.json') else None, got, [json.loads(l_[len(WO.MARK):]) for l_ in f_.getvalue().splitlines() if l_.startswith(WO.MARK)]; return (*ans_, json.load(open(f'{d_}/film.json')) if os.path.exists(f'{d_}/film.json') else None, f_.getvalue()) if ask_ else ans_
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]; sys.argv = argv_; sys.modules.pop('rtmlib'); was_ and sys.modules.update(rtmlib=was_); PS.END = None; [os.environ.pop(q_, 0) for q_ in ('SEARCH_SEEN', 'PORTRAIT_NAMES', 'PORTRAIT_FILM', 'PORTRAIT_PROOF', 'SEARCH_LIMIT')]


# ---- the film in parts: each picture once, the long stretches without a large body left out, no part longer than PART
tt = [1.0, 2.0, 3.0, 100.0, 101.0, *np.arange(200.0, 1500.0, 1.0)]; pt_ = PS.parts(tt); check(sorted(x for _, _, q in pt_ for x in q) == sorted(tt) and max(b - a for a, b, _ in pt_) <= PS.PART + 1 and pt_[0][:2] == (0.6, 3.4) and len(pt_) == 8 and all(x[1] < y[0] for x, y in zip(pt_, pt_[1:])), f'the parts of the film: {[(a, b, len(q)) for a, b, q in pt_]}')
def films(gap, times, slip=0.0, stop=None, before=lambda a: a):
    """What wanted() asks of the point finder's reader and what it gives. The film has a picture each second; slip: how far a time differs when a read starts later; before: where the key frame before a time is."""
    asked_, old, old_k = [], PF.pictures, PS.key_before; PS.key_before = lambda film, a, wrap: before(a)
    def fake(film, info, threads=2, wrap=(), a=None, b=None, fps=None):
        asked_.append((a, b))
        for t in range(0, 1600):
            if a is None or a <= t <= b: yield t + (slip if a else 0.0), np.full((2, 2, 3), t % 251, np.uint8)
            if stop is not None and t == stop: raise RuntimeError('ffmpeg failed')
    PF.pictures = fake
    try: return asked_, [(t, int(im[0, 0, 0])) for t, im in PS.wanted('film', {'key_gap': gap}, times, 1, ())]
    finally: PF.pictures, PS.key_before = old, old_k
one_, three_ = films(9.0, tt), films(1.0, tt, slip=0.004); check(len(three_[0]) == 8 and one_[1] == three_[1] == [(t, int(t) % 251) for t in tt], 'near or far key frames: the same pictures under the same times'); check(len(one_[0]) > 60 and all(a is not None and a == int(a) and b - a <= PS.PART_ALL + 1 for a, b in one_[0]) and PS.PART_ALL + PS.KEY_FAR + 1 <= 31, f'planted: a film with far key frames is never read in one piece; each part starts at a whole second, where its pictures are counted from: {one_[0][:4]}')
far_ = films(99.0, tt, before=lambda a: 0.0); check([t for t, _ in far_[1]] == [1.0, 2.0, 3.0] and all(a < PS.KEY_FAR for a, _ in far_[0]), f'planted: a film with one key frame, at its start: a later part would decode all of the film before it, so it is left out: {far_[0]}'); check(films(1.0, []) == ([], []), 'nobody is large: nothing is read')
try: films(1.0, tt, stop=250); broke = False
except RuntimeError: broke = True
check(broke, 'planted: a read that fails is not a film without players')
# ---- the best moments, apart from each other
R = [{'s': s, 't': t} for s, t in ((0.9, 10.0), (0.8, 11.0), (0.7, 14.0), (0.6, 13.0), (0.5, 40.0))]; check([o['t'] for o in PS.best_moments(R)] == [10.0, 14.0, 40.0] and [o['t'] for o in PS.best_moments(R, n=1)] == [10.0], 'moments of one second are not two moments')
# ---- the window of the film
for f in ([0.5, 0.4, 0.03, 0.07], [0.0, 0.0, 0.05, 0.1], [0.96, 0.9, 0.04, 0.1], [0.5, 0.0, 0.001, 0.002]):
    x, y, w, h = PS.window(f, 3840, 2160); check(x >= 0 and y >= 0 and x + w <= 3840 and y + h <= 2160 and all(v % 2 == 0 for v in (x, y, w, h)) and x <= f[0] * 3840 + 2 and x + w >= (f[0] + f[2]) * 3840 - 2, f'the window holds the face and stays in the film: {f} {x, y, w, h}')
# ---- room around the player
mid = PS.room([900, 500, 100, 100], 0, 0, 3840, 2160); check(mid == 1.0, 'room to all sides'); check(PS.room([900, 1950, 100, 100], 0, 0, 3840, 2160) < 0.3, 'planted: only a head over the lower edge'); check(PS.room([900, 0, 100, 100], 0, 0, 3840, 2160) < 0.3, 'planted: the hair is cut off'); check(0.2 < PS.room([50, 500, 100, 100], 0, 0, 3840, 2160) < 0.6, 'near one side: weaker, still possible')
# ---- the score is the one of portrait.py: every factor, against the player's own best
check(PS.first_score({**{'w': 70.0, 'h': 95.0}, **{k: v for k, v in dict(sharp=1000.0, aniso=0.5, eyes_dark=0.3, mouth_dark=0.1, smile=0.95, light=135.0, burnt=0.0, half=0.1, skin=0.6).items()}}, {'yaw': 1.0}, 1.0) > 0.99, 'a narrow face of 95 pixels in height is as large as a wide one')
check(PS.size_factor(95) == PS.size_factor(240) == 1.0 and 0.5 < PS.size_factor(70) < 0.6 and PS.size_factor(40) < 0.3, 'a calm face of 95 pixels is as good as a large one; a small one is not')
L = {'w': 100.0, 'sharp': 1000.0, 'aniso': 0.5, 'eyes_dark': 0.3, 'mouth_dark': 0.1, 'smile': 0.95, 'light': 135.0, 'burnt': 0.0, 'half': 0.1, 'skin': 0.6}; G0 = {'yaw': 1.0, 'pitch': 1.0, 'roll': 1.0}
Z = PS.scored([{'k': '0', 'L': {**L, **c}, 'G': dict(G0, **g), 'P': {'upright': u}, 'e': face(0), 'n': n_} for n_, c, g, u in (('closed eyes', {'eyes_dark': 0.0}, {}, 1.0), ('good', {}, {}, 1.0), ('looks away', {}, {'yaw': 0.2}, 1.0), ('in a stroke', {}, {}, 0.3), ('soft', {'sharp': 200.0}, {}, 1.0))], refs)
check(Z[0]['n'] == 'good' and Z[0]['score'] > 0.9 and all(o['score'] < 0.62 for o in Z[1:]), f"the calm face to the camera wins: {[(o['n'], round(o['score'], 2)) for o in Z]}")
Z = PS.scored([{'k': '0', 'L': {**L, 'eyes_dark': d_}, 'G': dict(G0), 'P': {'open': o_} if o_ else {}, 'e': face(0)} for d_, o_ in ((0.3, 1.0), (0.3, 1.0), (0.3, 1.0), (0.0, 0.8), (0.0, 0))], refs); by = {(o['L']['eyes_dark'], o['P'].get('open')): o for o in Z}
q = PS.scored([{'k': '0', 'L': {**L, 'w': 70.0, 'h': 95.0}, 'G': dict(G0), 'P': {}, 'e': face(0)}], refs)[0]; check(q['why']['size'] == 1.0, f"planted: a narrow face of 95 pixels in height is as large as a wide one, here too: {q['why']['size']}")
near_, weak_ = whole_film(face(0)), whole_film(weak); check(near_[1] == ['0'] and weak_ == ({}, []), f'planted: a bystander who looks like a player (0.5): no moment, no portrait, so the job takes the card with the names: {near_} {weak_}')
check(whole_film(face(0), None) == ({}, []), 'no exact court: nobody is looked for in the film')
doc_, got_, way_ = kept_run([plain_, plain_, side_, other_]); check([(r_['k'], r_['t']) for r_ in doc_['rows']] == [('2', 1.0), ('2', 11.0), ('2', 21.0)] and all(set(r_) == {'k', 't', 'face', 'body', 'others', 's'} for r_ in doc_['rows']) and [len(doc_['refs'][k]) for k in '0123'] == [3, 3, 3, 3], f'the file of step 1 has the faces of both passes, no numbers of a face beside them, and the larger set: {[(r_["k"], r_["t"]) for r_ in doc_["rows"]]}')
check([n_ for n_, _ in got_] == [0, 0, 3, 0] and all(r_ == doc_['refs'] for _, r_ in got_), 'the seconds in 4K are asked against the larger set'); check([(w_['step'], w_['used']) for w_ in way_] == [('portraits', f'a racket in the place of player {k}') for k in '0123'], f'names: a racket, as before: {way_}')
again_ = kept_run([], doc_); check(again_[0] == doc_ and [n_ for n_, _ in again_[1]] == [0, 0, 3, 0] and all(r_ == doc_['refs'] for _, r_ in again_[1]), 'a second run takes both from the file'); old_ = kept_run([], doc_['rows']); check([n_ for n_, _ in old_[1]] == [0, 0, 3, 0] and all(r_ == poor for _, r_ in old_[1]), 'the file of an older run is a list: the faces of the clips')
doc_, got_, way_ = kept_run([plain_] * 14, names_='0'); check(len(doc_['refs']['2']) == 15 and [len(got_[2][1][k]) for k in '0123'] == [3, 3, 1, 3] and np.allclose(got_[2][1]['2'][0], PC.mean_face(doc_['refs']['2'])), 'many proven faces go on as their mean: the answer is the same'); check([(w_['step'], w_['used']) for w_ in way_] == [('portrait candidates', f'no portrait of player {k}') for k in '0123'], f'no names: no racket, and nothing that stops a strict run: {way_}')
# an opening without names (PORTRAIT_FILM): the proof of the first pass goes to its file, and a film that does not prove the player ends the search before its long part
ASK = {'proof': {'0': [1.0, 12.0], '1': [3.0, 14.0], '2': [11.0], '3': [2.0, 13.0]}, 'clips': [{'a': 0, 'b': 10, 'near': [0, 1]}, {'a': 10, 'b': 20, 'near': [2, 3]}], 'points': [{'serve_t': 5.0, 'end_t': 20.0}, {'serve_t': 100.0, 'end_t': 335.0}]}
doc_, got_, way_, film_, log_ = kept_run([plain_] * 14, names_='0', ask_=ASK); check(film_['span'] == [5.0, 335.0] and film_['players']['2'] == {'moments': [at_ask(n_) for n_ in range(1, 14)], 'outside': 1, 'shared': 0} and film_['one'] == [] and doc_['proof'] == film_ and len(got_) == 4 and 'stopped' not in log_, f'the film proves the player: the search goes on, and the proof is in its file: {film_} {log_}')
doc_, got_, way_, film_, log_ = kept_run([plain_] * 11 + [side_] * 3, names_='0', ask_=ASK); check(film_['players']['2']['moments'] == [at_ask(n_) for n_ in range(1, 11)] and sum(r_['k'] == '2' for r_ in doc_['rows']) == 13, f'planted: three faces inside the match that only the second pass finds: they are for the choice of the picture, and not in the proof: {film_}')
# without names the picture is chosen inside the match only (the review of 26 December 2026): the proof and the choice stand on the same ground
early_ = {**ASK, 'proof': {**ASK['proof'], '2': [11.0, 4.0]}, 'points': [{'serve_t': 100.0, 'end_t': 400.0}]}; twin_ = unit(e2=0.95, e71=0.31); doc_, got_, way_, film_, log_ = kept_run([twin_] * 4 + [plain_] * 13, names_='0', ask_=early_)
check(sorted(r_['t'] for r_ in doc_['rows']) == [at_ask(n_) for n_ in range(4, 17)] and len(doc_['refs']['2']) == 14 and [n_ for n_, _ in got_] == [0, 0, 13, 0] and film_['players']['2']['outside'] == 4, f'planted: somebody who looks like player 2 is on the court before the first rally, in better pictures: no moment of them is chosen, and none goes to the larger set: {[r_["t"] for r_ in doc_["rows"]]} {len(doc_["refs"]["2"])} {[n_ for n_, _ in got_]} {film_["players"]["2"]} {log_}')
named_ = kept_run([twin_] * 4 + [plain_] * 13); check(len(named_[0]['rows']) == 17 and 1.0 in [r_['t'] for r_ in named_[0]['rows']], 'with four sure names the choice stays as it is: the whole film')
doc_, got_, way_, film_, log_ = kept_run([plain_] * 8, names_='0', ask_=ASK); check(got_ == [] and len(film_['players']['2']['moments']) == 7 and "player 2 has proven moments in one clip alone, and 7 moments of the film are surely this player's, 8 are needed (not counted: 1 outside the match)" in log_ and 'when the film was read' in log_, f'planted: the film does not prove the player: the search stops when the film is read, and nothing is read in 4K: {log_}')
check(kept_run([plain_] * 14, names_='0', ask_={**ASK, 'points': None})[1] == [] and kept_run([plain_] * 14, names_='0', ask_={**ASK, 'points': [{}]})[1] == [], 'planted: no list of rallies: the film proves nobody'); two_ = {**ASK, 'proof': {**ASK['proof'], '2': [11.0, 4.0]}}; check(len(kept_run([E[50]], names_='0', ask_=two_)[1]) == 4, 'rule (a) for all four: the film has nothing to prove, and the search goes on')
none_ = kept_run([plain_] * 14, names_='0', ask_={**two_, 'points': None}); check(none_[1] == [] and none_[3]['span'] is None and 'no picture of the film is taken' in none_[4] and 'stopped' not in none_[4], f'planted: rule (a) for all four, and no list of rallies: nobody can say what is inside the match, so the film is not searched and the pictures of the clips are used: {none_[4]}')
# two players who look like one person anywhere in what the card uses: nobody is shown, also when the clips prove all four
def bare_run(rows_, refs_, ask_=two_):
    was_ = poor.copy(); poor.clear(); poor.update(refs_)
    try: return kept_run(rows_, names_='0', ask_=ask_)
    finally: poor.clear(); poor.update(was_)
_e = lambda x_: unit(e2=x_, e3=(1 - x_ * x_) ** 0.5); near2_ = {**refs, '2': [E[2].tolist()], '3': [_e(0.3).tolist()]}; like_ = lambda *f_: float(np.dot(PC.mean_face([near2_['3'][0], *f_]), E[2]))
check(like_(_e(0.55)) < 0.45 < like_(_e(0.55), _e(0.55)), 'the made-up faces: one film moment is under the limit, the same moment twice is over it')
_, _, _, once_, log_ = bare_run([_e(0.55)] * 2, near2_); check(once_['one'] == [] and "'3': '1 -> 1'" in log_, f'planted: the one film moment of player 3 (the other is outside the match) counts once: {once_} {log_}')
odd_ = unit(e2=0.75, e70=0.57, e3=0.16); near3_ = {**refs, '2': [unit(e2=0.8, e70=0.6).tolist()], '3': [unit(e2=0.44, e3=0.9).tolist()]}; _, got_, _, same_, log_ = bare_run([odd_] * 14, near3_)
check(same_['one'] == ['2', '3'] and got_ == [] and 'the players 2, 3 look like one person' in log_, f'planted: all four are proven by the clips, and with the faces of the film two of them look like one person: {same_["one"]} {log_}')
rows3_ = [{'k': '2', 'e': odd_, 't': 10.0 * n_, 's': 0.5} for n_ in range(8)]; check(PS.one_person(rows3_, near3_) == {'2', '3'} and PS.one_person([], near3_) == set() and PS.one_person(rows3_[:1] * 9, near3_) == PS.one_person(rows3_[:1], near3_) and kept_run([plain_] * 14, names_='0', ask_=two_)[3]['one'] == [], 'one face for each moment, and nobody without a reason')
late_ = PS.first_proof; PS.first_proof = lambda *a_: {**late_(*a_), 'one': []}
try: check(bare_run([odd_] * 14, near3_)[3]['one'] == ['2', '3'], 'planted: the first pass says nothing of it, and the larger set of the second pass does: it is said')
finally: PS.first_proof = late_
check(stops(lambda: kept_run([plain_] * 14, names_='0', ask_=ASK, limit_=-1)) and stops(lambda: kept_run([], {'rows': [], 'refs': poor, 'proof': film_}, names_='0', ask_=two_, limit_=-1)) and len(kept_run([plain_] * 14, names_='0', ask_=ASK, limit_=600)[1]) == 4, 'planted: the time of the search is over: it stops with an error');
def shot_(who_): return lambda n_: [{'k': str(n_), 't': 50.0 + 10 * j_, 'at': (0, 0, 9, 9), 'e': e_, 'L': {'sharp': 1.0, 'eyes_dark': 0.3, 'w': 9.0}, 'G': {}, 'P': {'open': 1.0}, 'img': None} for j_, e_ in enumerate(who_[n_])]
keep_ = PS.scored; PS.scored = lambda rows, refs_: [dict(o_, score=0.5) for o_ in rows]
try:
    r_ = kept_run([plain_] * 14, names_='0', ask_=two_, shots_=shot_([[E[0]], [E[1]], [E[2]] * 6, [unit(e2=0.5, e3=0.86)] * 6])); check(r_[3]['one'] == ['2', '3'] and 'stopped, by the pictures in 4K: the players 2, 3 look like one person' in r_[4], f'planted: only the pictures in 4K look alike: {r_[4]}')
    far_, both_ = unit(e2=0.2, e3=0.98), unit(e2=0.9, e3=0.43)
    r_ = kept_run([plain_] * 14, names_='0', ask_=two_, shots_=shot_([[E[0]], [E[1]], [E[2]] * 6, [far_] * PS.CUTS + [both_] * 6])); check(PC.two_of_one({2: [E[2]], 3: [far_]}, ()) == set() and r_[3]['one'] == ['2', '3'], f'planted: only the spare pictures in 4K look like the other player: they are asked too: {r_[4]}')
finally: PS.scored = keep_
check(kept_run([], doc_['rows'], names_='0', ask_=ASK)[1] == [], 'planted: a file of step 1 of an older run has no proof')
import time; now_ = time.time(); keep_ = PS.wanted, PS.PT.models; PS.wanted = lambda *a_: iter([(1.0, np.zeros((8, 8, 3), np.uint8))]); PS.PT.models = lambda: (0, 0); PS.END = now_ - 1; check(stops(PS.in_time) and stops(lambda: PS.seen('f', looks_, refs, 1, on_)), 'the check is at each picture of the film'); PS.wanted, PS.PT.models = keep_; read_ = PS.read_second; PS.read_second = lambda *a_: 1 / 0; check(stops(lambda: PS.bursts('f', {}, [{'k': '0'}], {}, 0, 1)), 'and at each moment in 4K'); PS.read_second = read_; 
cutd_ = tempfile.mkdtemp(dir=T); late_ = {'t': 1.0, 'k': '0', 'face': [1, 1, 9, 9], 'at': (0, 0, 99, 99), 'nth': (0.0, 0), 'score': 0.5, 'img': np.zeros(9, np.uint8)}; ran_ = []; keep_ = PS.subprocess.run, PS.cutter; PS.subprocess.run = lambda *a_, **k_: ran_.append(a_) or types.SimpleNamespace(stdout='', stderr='', returncode=0); PS.cutter = lambda m_: ran_.append('model') or {'FACES': {}}
try:
    check([stops(f_) for f_ in (lambda: PS.read_again('f', {'w': 99, 'h': 99, 'trc': ''}, late_, refs, 1), lambda: PS.cut_out(cutd_, 'm', [dict(late_)]), lambda: PS.cut_all('m', [{'img': 'x', 'out': 'y'}]))] == [True] * 3 and ran_ == ['model'], f'planted: no picture is read again, no program that cuts is started and no cut is made after the time: {ran_}')
    PS.END = time.time() + 0.3; PS.subprocess.run = lambda *a_, **k_: ran_.append(k_['env']['SEARCH_END']) or time.sleep(0.4) or types.SimpleNamespace(stdout='', stderr='', returncode=1); check(stops(lambda: PS.cut_out(cutd_, 'm', [dict(late_)])) and float(ran_[-1]) == PS.END, 'planted: the time ends while the cuts are made: the program that cuts has the same clock, and what it left is no cut')
finally: PS.subprocess.run, PS.cutter = keep_
PS.END = now_ - 1; d_ = tempfile.mkdtemp(dir=T); cv2.imwrite(f'{d_}/c.png', np.full((50, 50, 4), 255, np.uint8)); cut_ = {'k': '0', 't': 1.0, 'score': 0.5, 'total': 0.5, 'cut': {'file': 'c.png', 'face': [10, 10, 20, 20]}}; check(stops(lambda: PS.mended(d_, 'm', 'f', {}, [cut_], {}, refs, 1)), 'planted: a portrait that ends straight, and no time for the repair')
import signal; PS.END = None; a_ = time.time(); PS.backstop(1); check(stops(lambda: PS.subprocess.run(['sleep', '20'])) and time.time() - a_ < 5, 'planted: one step hangs: the search is stopped from outside, and its command too'); signal.alarm(0); signal.signal(signal.SIGALRM, signal.SIG_DFL)
# a read of the film that hangs, with a lock around it: the command is then a child of the lock command and holds the pipe. Made-up commands, no film
hang_ = tempfile.mkdtemp(dir=T); info2_ = {'w': 3840, 'h': 2160, 'fps': 60, 'trc': ''}; at2_ = [{'k': '0', 't': 9.0 + 9 * i_, 'face': [0.5, 0.4, 0.02, 0.05]} for i_ in range(3)]; old_env = {k_: os.environ.get(k_) for k_ in ('COURT_FF_WRAP', 'PATH')}
def sh_(name_, text_):
    with open(f'{hang_}/{name_}', 'w') as fh: fh.write('#!/bin/sh\n' + text_)
    os.chmod(f'{hang_}/{name_}', 0o755); return f'{hang_}/{name_}'
def pids_(n_=1, s_=5):
    end_ = time.time() + s_          # the numbers that the made-up commands wrote
    while True:
        L_ = [int(x_) for x_ in open(f'{hang_}/pids').read().split()] if os.path.exists(f'{hang_}/pids') else []
        if len(L_) >= n_ or time.time() > end_: return L_
        time.sleep(0.02)
def alive_(p_):
    try: os.kill(p_, 0); return True
    except ProcessLookupError: return False
def gone_(L_, s_=2):
    end_ = time.time() + s_
    while any(map(alive_, L_)) and time.time() < end_: time.sleep(0.02)
    return not any(map(alive_, L_))
def hung(f_, limit_=None, stop_=None, wrap_=None, n_=2):
    """-> (did it end as "out of time", the seconds, the processes that ran, are they all gone)"""
    if os.path.exists(f'{hang_}/pids'): os.remove(f'{hang_}/pids')
    os.environ['COURT_FF_WRAP'] = wrap_ or ''; PS.END = None if limit_ is None else time.time() + limit_; a_ = time.time()
    try:
        if stop_: PS.backstop(stop_)
        try: f_(); out_ = False
        except PS.OutOfTime: out_ = True
        s_ = time.time() - a_; L_ = pids_(n_, 0.2 if n_ else 0); return out_, s_, L_, gone_(L_)
    finally: signal.alarm(0); signal.signal(signal.SIGALRM, signal.SIG_DFL); PS.END = None; [alive_(p_) and os.kill(p_, signal.SIGKILL) for p_ in pids_(0)]
lock_ = sh_('lock.sh', f'trap : TERM\necho $$ >> {hang_}/pids\n"$@"\necho the lock is back >> {hang_}/back\n'); stay_ = sh_('stay.sh', f"trap '' TERM\necho $$ >> {hang_}/pids\n\"$@\"\n"); sh_('ffmpeg', f'echo $$ >> {hang_}/pids\nexec sleep ${{HANG:-60}}\n'); shutil.copy(f'{hang_}/ffmpeg', f'{hang_}/ffprobe'); keep_ff = PF.ffbin; keep_g = PS.GRACE
os.environ['PATH'] = f'{hang_}:{old_env["PATH"]}'; PF.ffbin = lambda n_: f'{hang_}/{n_}'; many_ = lambda: PS.bursts('f', info2_, at2_, refs, None, 1); import local_reel; check(PS.GRACE > local_reel.SLOW, 'the lock command of the Mac has its time to give the lock back')
try:
    os.environ['HANG'] = '6'; r_ = hung(many_, stop_=1, n_=1); check(r_[0] and r_[1] < 3 and len(r_[2]) == 1 and r_[3], f'planted: a read that hangs for 6 s, and the stop from outside after 1 s: the moments in 4K do not wait for it: {r_}'); os.environ['HANG'] = '60'
    r_ = hung(many_, limit_=-1, n_=0); check(r_[0] and r_[1] < 1 and r_[2] == [], f'planted: the time is over before the first moment: no read starts: {r_}')
    slow_ = PS.read_second; went_ = []; PS.read_second = lambda *a_: went_.append(1); r_ = hung(many_, limit_=-1, n_=0); time.sleep(0.05); PS.read_second = slow_; check(r_[0] and went_ == [], 'and nobody is asked to read')
    r_ = hung(many_, stop_=1, wrap_=lock_); check(r_[0] and r_[1] < 3 and len(r_[2]) == 2 and r_[3], f'planted: the read is a child of the lock command: both are stopped: {r_}'); check(open(f'{hang_}/back').read() == 'the lock is back\n', 'and the lock command had the time to give its lock back')
    PS.GRACE = 0.3; q_ = subprocess.Popen(['sleep', '60'], start_new_session=True); p_ = type('P', (), {})(); p_.pid, p_.poll, p_.wait = q_.pid, lambda: None, q_.wait; PS.stop_read(p_); check(q_.returncode == -signal.SIGTERM, 'a command that ended just now is asked for its end, so that it is no process any more'); r_ = hung(many_, stop_=1, wrap_=stay_); check(r_[0] and r_[1] < 3 and len(r_[2]) == 2 and r_[3], f'planted: a command that does not listen to SIGTERM: {r_}'); PS.GRACE = keep_g
    for what_, f_ in (('the moments in 4K', many_), ('the key frame', lambda: PS.key_before('f', 5.0, [lock_])), ('the picture that is read again', lambda: PS.read_again('f', info2_, {**at2_[0], 'at': (0, 0, 99, 99), 'face': [9, 9, 20, 20], 'nth': (0.0, 0)}, refs, 1)),
                      ('the whole film', lambda: list(PS.wanted('f', {'key_gap': 99.0}, [50.0], 1, [lock_])))):
        r_ = hung(f_, limit_=1, wrap_=lock_); check(r_[0] and 0.9 < r_[1] < 3 and len(r_[2]) == 2 and r_[3], f'planted: a read that hangs ends with the time of the search: {what_}: {r_}')
    r_ = hung(lambda: list(PS.wanted('f', {'key_gap': 99.0}, [50.0], 1, [lock_])), stop_=1); check(r_[0] and r_[1] < 3 and len(r_[2]) == 2 and r_[3], f'planted: the stop from outside while the key frame is read: {r_}')
    r_ = hung(lambda: PS.key_before('f', 5.0, [lock_]), limit_=-1, n_=0); check(r_[0] and r_[2] == [], f'planted: no read starts after the time: {r_}')
    escape_ = [sys.executable, '-c', f"import os, time; os.fork() and os._exit(0); os.setsid(); open('{hang_}/pids', 'a').write(f'{{os.getpid()}} '); time.sleep(20)"]; r_ = hung(lambda: PS.read_film(escape_), limit_=1, n_=1); check(r_[0] and r_[1] < 3, f'planted: a process outside the group holds the pipe: nobody waits for it: {r_}')
    import threading; said_ = []
    def waits_():
        try: PS.read_film(escape_)
        except PS.OutOfTime: said_.append('out of time')
    os.remove(f'{hang_}/pids'); th_ = threading.Thread(target=waits_, daemon=True); th_.start(); L_ = pids_(); PS.stop_reads(); th_.join(3); check(not th_.is_alive() and said_ == ['out of time'], f'planted: the same, stopped out of another thread: {said_}'); [alive_(p_) and os.kill(p_, signal.SIGKILL) for p_ in L_]
    slow_ = PS.read_second; PS.read_second = lambda *a_: time.sleep(4); r_ = hung(many_, stop_=1, n_=0); PS.read_second = slow_; check(r_[0] and r_[1] < 3.2, f'planted: a read that nobody can stop: the search ends all the same: {r_}')
    r_ = PS.read_film(['/bin/sh', '-c', 'echo out; echo err >&2; exit 3']); check((r_.stdout, r_.stderr) == (b'out\n', b'err\n') and not PS.READS, f'a read that ends gives what it wrote, as before: {r_}')
    # the runner of the Mac stops the group of the search, and the read is not in it
    if os.path.exists(f'{hang_}/pids'): os.remove(f'{hang_}/pids')
    p_ = subprocess.Popen([sys.executable, '-c', f"import sys; sys.path.insert(0, '{HERE}'); import portrait_search as PS; PS.on_term(); PS.read_film(['{lock_}', 'ffmpeg'])"], env=dict(os.environ)); L_ = pids_(2, 20); p_.send_signal(signal.SIGTERM); code_ = p_.wait(10); check(code_ == 143 and len(L_) == 2 and gone_(L_), f'planted: SIGTERM ends the search, and its read with it: {code_} {L_}'); [alive_(q_) and os.kill(q_, signal.SIGKILL) for q_ in L_]
    os.mkfifo(f'{hang_}/portraits.json')          # the program itself waits here for its first file: it has its two stops by then
    def program(then, **env_):
        p_ = subprocess.Popen([sys.executable, f'{HERE}/portrait_search.py', hang_, 'm', f'{hang_}/portraits.json'], env=dict(os.environ, **env_), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); end_ = time.time() + 20; fd_ = None
        while fd_ is None and time.time() < end_ and p_.poll() is None:
            try: fd_ = os.open(f'{hang_}/portraits.json', os.O_WRONLY | os.O_NONBLOCK)
            except OSError: time.sleep(0.02)
        then(p_)
        try: said_ = p_.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired: p_.kill(); said_ = p_.communicate()[0]
        fd_ is not None and os.close(fd_); return p_.returncode, said_
    r_ = program(lambda p_: p_.send_signal(signal.SIGTERM)); check(r_[0] == 143, f'planted: the program itself takes SIGTERM: {r_}'); r_ = program(lambda p_: None, SEARCH_LIMIT='-29'); check(r_[0] == 1 and 'portrait search: out of time' in r_[1], f'planted: the program itself hangs: the stop from outside: {r_}')
finally: PF.ffbin = keep_ff; PS.GRACE = keep_g; PS.END = None; os.environ.pop('HANG', None); [os.environ.pop(k_, None) if v_ is None else os.environ.__setitem__(k_, v_) for k_, v_ in old_env.items()]
PS.END = now_ + 60; check(PS.in_time() is None, 'and not before its time'); PS.END = None; check(PS.in_time() is None, 'no limit: no check')
check('eyes' not in by[0.0, 0.8]['why'] and abs(by[0.0, 0.8]['score'] / by[0.3, 1.0]['score'] - 0.8) < 1e-6 and abs(by[0.0, None]['score'] / by[0.3, 1.0]['score'] - 0.5) < 1e-6, 'light eyes that are open lose nothing twice; where nobody looked at the lids, their darkness counts')
check(PS.first_score({**L, 'eyes_dark': 0.0}, G0, eyes=False) == PS.first_score(L, G0, eyes=False) > PS.first_score({**L, 'eyes_dark': 0.0}, G0), 'and so in the choice of one picture of a second')
# ---- open eyes: the detector on numbers
import eyes_open as EO
at_, wt_, turned_, stages_ = EO.model(); check(len(at_) == 2553 and len(stages_) == 30 and turned_.sum() == 577 and at_.min() >= 0 and at_.max() < 441, 'the detector is there, whole')
def drawn(open_, size=700):
    """A drawn face of 200 pixels: eyes with white, iris and brow, or a closed line."""
    im = np.full((size, size, 3), (150, 175, 205), np.uint8)
    for x in (300, 400):
        cv2.ellipse(im, (x, 268), (34, 8), 0, 180, 360, (60, 70, 90), 7); cv2.ellipse(im, (x, 300), (27, 13), 0, 0, 360, (225, 230, 235), -1) if open_ else None
        if open_: cv2.circle(im, (x, 300), 12, (60, 60, 70), -1); cv2.ellipse(im, (x, 300), (27, 13), 0, 180, 360, (50, 55, 70), 4)
        else: cv2.ellipse(im, (x, 304), (26, 5), 0, 0, 180, (110, 125, 150), 2)
    return cv2.GaussianBlur(im, (0, 0), 2)
a_, b_ = (EO.openness(drawn(v), (300, 300), (400, 300)) for v in (True, False)); check(a_[1] > 3 * b_[1] + 20 and a_[0] > b_[0] + 0.4, f'open eyes have many hits, closed ones few: {a_} {b_}')
turn = cv2.warpAffine(drawn(True), cv2.getRotationMatrix2D((350, 300), -15, 0.5), (700, 700), borderMode=cv2.BORDER_REPLICATE); p_ = [tuple(cv2.getRotationMatrix2D((350, 300), -15, 0.5) @ np.array([x, 300, 1.0])) for x in (300, 400)]; c_ = EO.openness(turn, *p_); check(c_[0] > 0.5, f'and so in a small face that is not level: {c_}')
q_, p0 = EO.levelled(turn, *p_)[0].astype(int), EO.levelled(drawn(True), (300, 300), (400, 300))[0].astype(int); check(np.abs(q_ - p0)[40:80].mean() < 14, f'the eyes are level before they are searched: {np.abs(q_ - p0)[40:80].mean()}'); check(EO.openness(np.full((100, 100, 3), 128, np.uint8), (30, 50), (70, 50))[0] == 0 and EO.openness(drawn(True), (2, 2), (4, 2))[0] <= 1, 'no eyes, or eyes at the corner of the picture: no error')
if hasattr(cv2, 'CascadeClassifier') and os.path.exists(os.path.join(getattr(cv2, 'data', None) and cv2.data.haarcascades or '/nowhere', 'haarcascade_eye_tree_eyeglasses.xml')):          # only a large build of OpenCV has it: the same windows pass there
    cc = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye_tree_eyeglasses.xml'); g, eyes = EO.levelled(drawn(True), (300, 300), (400, 300)); r_, _ = cc.detectMultiScale2(g, 1.05, 0, minSize=(24, 24), maxSize=(64, 64)); k_ = sum(abs(x + w / 2 - ex) < 12 and abs(y + h / 2 - ey) < 12 for x, y, w, h in r_ for ex, ey in eyes); check(0.8 * k_ <= EO.hits(g, eyes) <= 4 * k_, f'the hits of OpenCV: {k_}, here {EO.hits(g, eyes)}')
# ---- a second of the film: who it is, asked twice, and the picture with the open eyes. The models and ffmpeg have stand-ins; each picture is one grey value
asked_, opened_ = [], []
def second(who, eyes, first='0', dark=0.3, wide=200):
    """who: whose face is in each of 20 pictures; eyes: in which ones they are open; wide: the shoulders in pixels, the face has 108. -> what burst() gives for player 0"""
    KP = np.zeros((1, 17, 2)); KP[0, 5, 0] = wide
    import types; seen_ = types.SimpleNamespace(run=lambda cmd, **k: asked_.append(' '.join(cmd)) or types.SimpleNamespace(stdout=b''.join(bytes([10 + i]) * (w_ * h_ * 3) for i in range(20)), stderr=b'')); o = {'k': first, 't': 10.0, 'face': [0.5, 0.4, 0.025, 0.05], 'body': [0.4, 0.3, 0.6, 0.9], 'others': []}; w_, h_ = PS.window(o['face'], 3840, 2160)[2:]
    i_of = lambda im: int(im[0, 0, 0]) - 10; row = np.array([400, 200, 96, 108, 425, 240, 470, 240, 448, 262, 430, 285, 466, 285, 0.9], np.float32); keep = {(m, k): getattr(m, k) for m, k in ((PS, 'read_film'), (PS, 'face_print'), (PS.PT, 'models'), (PS.PT, 'detect_near'), (PS.PT, 'looks'), (PS.PT, 'pose_score'), (EO, 'openness'))}
    PS.read_film = seen_.run; PS.face_print = lambda rec, im, f: face(int(who[i_of(im)])); PS.PT.models = lambda: (0, 0); PS.PT.detect_near = lambda *a_: row.copy(); PS.PT.looks = lambda im, f: dict(L, sharp=900.0 - 10 * i_of(im), eyes_dark=dark); PS.PT.pose_score = lambda *a_: {'upright': 1.0}; EO.openness = lambda im, *a_: opened_.append(i_of(im)) or (float(i_of(im) in eyes), 0)
    try: return PS.burst('film', {'w': 3840, 'h': 2160, 'fps': 60, 'trc': 'arib-std-b67'}, o, refs, lambda im, bboxes: (KP, np.ones((1, 17))), 1)
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]
q_ = second('0' * 20, {3}, wide=84); r = second('0' * 20, {3}); check(r['nth'] == (9.5, 9) and abs(r['nth'][0] + r['nth'][1] / 60 - r['t']) < 0.001, f"which picture of the second it is, to read it again: {r['nth']} {r['t']}"); check(r['P']['front'] == 1.0 and abs(q_['P']['front'] - (84 / 108 / PS.SHOULDERS) ** 1.5) < 1e-6 and abs(q_['s'] / r['s'] - q_['P']['front']) < 1e-6, f"planted: a body that is turned to the side: {q_['P']['front']}")
kp_ = np.zeros((17, 3)); kp_[5], kp_[6] = (300, 0, 0.9), (280, 0, 0.2); check(PS.front(kp_, [0, 0, 80, 100]) == 1.0, 'shoulders that are not seen say nothing'); kp_[6] = (100, 0, 0.9); check(PS.front(kp_, [0, 0, 80, 100]) == 1.0 and 0.3 < PS.front(kp_, [0, 0, 180, 250]) < 0.4, 'against the larger side of the face')
r = second('0' * 20, {3, 4}); check(abs(r['t'] - (9.5 + 3 * 3 / 60)) < 0.01 and r['P']['open'] == 1.0, f"the picture with the open eyes, though three are sharper: {r['t']}"); check(second('0' * 20, set()) is None, 'planted: eyes that are closed all the time: no picture of this second'); r = second('0' * 20, set(), dark=0.9); check(r and r['P']['open'] == 0.3, 'a dark glass is no closed eye'); opened_.clear(); r = second('0' * 20, set(range(20))); check(abs(r['t'] - 9.5) < 0.01 and len(opened_) == 1, f'a picture that cannot win any more is not looked at: {opened_}')
check(second('1' * 20, {3}) is None, 'planted: the second is of another player'); r = second('1' * 4 + '0' * 16, {2, 5}); check(abs(r['t'] - (9.5 + 5 * 3 / 60)) < 0.01, 'planted: the best picture has the face of another player: the next one'); check(second('0' * 9 + '1' * 11, {3}) is None, 'planted: more than half of the second is another player')
# ---- planted: ffmpeg gives no picture for any moment (the lock of the Mac did not find "ffmpeg"). The search says so in a line that the job shows
import contextlib, io
said_ = io.StringIO(); keep_ = PS.read_film, PS.PT.models; PS.read_film = lambda cmd: types.SimpleNamespace(stdout=b'', stderr=b'' if '19.500' in ' '.join(cmd) else b'trace\nFileNotFoundError: no ffmpeg\n'); PS.PT.models = lambda: (0, 0)
try:
    with contextlib.redirect_stdout(said_): got_ = PS.bursts('film', {'w': 3840, 'h': 2160, 'fps': 60, 'trc': 'arib-std-b67'}, [{'k': '2', 't': 10.0 + 5 * i, 'face': [0.5, 0.4, 0.025, 0.05], 'body': [0.4, 0.3, 0.6, 0.9], 'others': []} for i in range(3)], refs, None, 1)
finally: PS.read_film, PS.PT.models = keep_
line_ = [l for l in said_.getvalue().splitlines() if l.startswith('portrait')]; check(got_ == [] and line_ == ['portrait search: 3 of 3 moments of player 2 gave no picture of the film: trace FileNotFoundError: no ffmpeg'], f'planted: no picture of the film for any moment: one line that starts with "portrait", with the last thing that ffmpeg said (the last read said nothing): {said_.getvalue()[-300:]}')
def clip_eyes(open_, dark):
    keep = {(m, k): getattr(m, k) for m, k in ((PS.PT, 'models'), (PS.PT, 'detect_near'), (PS.PT, 'looks'), (EO, 'openness'))}; cv2.imwrite(f'{T}/clip.png', np.zeros((50, 50, 3), np.uint8)); PS.PT.models = lambda: (0, 0); PS.PT.detect_near = lambda *a_: np.zeros(15); PS.PT.looks = lambda im, f: {'eyes_dark': dark}; EO.openness = lambda *a_: (open_, 0)
    try: return PS.clip_shut(f'{T}/clip.png', [10, 10, 20, 20])
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]
check(clip_eyes(0.0, 0.1) and not clip_eyes(0.6, 0.1) and not clip_eyes(0.0, 0.9) and not PS.clip_shut(f'{T}/no.png', [1, 1, 2, 2]), 'the picture of the clips has the same rule: closed eyes are no portrait')
m_ = f'{T}/shut'; os.makedirs(m_); cv2.imwrite(f'{m_}/a.png', np.zeros((50, 50, 3), np.uint8)); json.dump({'0': [{'hi': {'file': 'a.png', 'face': [1, 1, 9, 9], 't': 1.0}, 'score': 0.5}]}, open(f'{m_}/p.json', 'w')); old_, argv_ = (PS.clip_shut, PS.cut_out), sys.argv; cut_ = []
PS.clip_shut = lambda *a_: True; PS.cut_out = lambda M_, k_, rows_: cut_.extend(rows_); sys.argv = ['x', m_, f'{m_}/m.json', f'{m_}/p.json']
try:
    with contextlib.redirect_stdout(io.StringIO()) as shut_said: PS.main()
finally: (PS.clip_shut, PS.cut_out), sys.argv = old_, argv_
def ways(said): return [json.loads(l[len(WO.MARK):]) for l in said.splitlines() if l.startswith(WO.MARK)]
check([(w_['step'], w_['used'][-1], w_['why']) for w_ in ways(shut_said.getvalue())] == [('portraits', '0', 'closed eyes in the clips and no better picture in the film')] + [('portraits', k_, 'no picture where this player is sure') for k_ in '123'], f'each player without a portrait is a way out: {ways(shut_said.getvalue())}')
with contextlib.redirect_stdout(io.StringIO()) as f_: whole_film(face(0), None)
check(any(w_['used'] == 'the portraits of the clips alone' and w_['why'].startswith('court-exact.json: ') for w_ in ways(f_.getvalue())), f'no exact court to look at the whole film: {ways(f_.getvalue())}')
with contextlib.redirect_stdout(io.StringIO()) as f_: whole_film(face(0))
check(not any('court-exact' in w_['why'] for w_ in ways(f_.getvalue())), 'with one: nothing to say')
for doc_, want_ in (({'source': 'request'}, True), ({'source': 'found'}, False), (None, False)):
    if doc_: json.dump(doc_, open(f'{m_}/court-source.json', 'w'))
    elif os.path.exists(f'{m_}/court-source.json'): os.remove(f'{m_}/court-source.json')
    check(PS.drawn_court(m_) is want_, f'a court that the request brought is no fault: {doc_}')
# versus.py without the voice model, in a plain reel: the lines of the file that choose the voice
_vs = open(f'{HERE}/versus.py').read(); _vs = _vs[_vs.index("if os.environ.get('VOICE', '1') == '1' and VOICE_DIR"):_vs.index('side = None\nif LOOKED:')]
for looked_, want_ in ((False, ['announcer']), (True, [])):
    with contextlib.redirect_stdout(io.StringIO()) as f_: exec(_vs, {'os': types.SimpleNamespace(environ={}, path=os.path), 'VOICE_DIR': None, 'S': f'{T}/nothing', 'LOOKED': looked_, 'speak_files': 0, 'speak_kokoro': 0})
    check([w_['step'] for w_ in ways(f_.getvalue())] == want_, f'the plain opening without a voice says so; the one with the look has its own lines: {looked_}')
check(cut_ == [] and 'cut' not in json.load(open(f'{m_}/p.json'))['0'][0], 'planted: a player whose only picture has closed eyes: no portrait, so the racket stands there')
# ---- the cut
g = PS.asked([100, 100, 50, 60]); r = 60; check(abs(g[2] - r * PS.WIDE[0]) < 1e-9 and abs((g[0] + g[2] / 2) - 125) < 1e-9 and abs((g[1] - 1.1 * g[2]) - (100 - 1.1 * r)) < 1e-9, 'the wider cut has the same top and the same middle')
a = np.zeros((100, 40, 4), np.uint8); a[..., 3] = 200; q = a.copy(); fade = np.ones(100); fade[86:] = np.linspace(1, 0, 14) ** 0.7; q[..., 3] = (200 * fade[:, None]).astype(np.uint8); u = PS.unfade(q); check(90 < len(u) < 100 and int(u[..., 3].min()) >= 196 and int(u[..., 3].max()) <= 204, f'the fade of the old card is gone: {len(u)} {u[..., 3].min()} {u[..., 3].max()}')


def body(w=400, h=600, wide=70, down=600, loose=False, left=None):
    """A drawn cut: a head and a body. -> (RGBA, the face box)"""
    a = np.zeros((h, w, 4), np.uint8); a[..., :3] = (150, 170, 200); m = np.zeros((h, w), np.uint8); cv2.ellipse(m, (w // 2, 150), (50, 70), 0, 0, 360, 255, -1); cv2.rectangle(m, (w // 2 - wide, 200), (w // 2 + wide, down), 255, -1)
    if left is not None: cv2.rectangle(m, (0, 260), (w // 2, 330), 255, -1)
    if loose: cv2.circle(m, (40, 60), 38, 255, -1)
    a[..., 3] = m; return a, [w // 2 - 45, 100, 90, 100]


check(PS.plain('zscale=t=linear,format=yuv420p,eq=contrast=1.13') == 'zscale=t=linear,format=yuv420p' and PS.plain('format=yuv420p') == 'format=yuv420p', 'a portrait has the house curve without the contrast of the reel')
with tempfile.TemporaryDirectory() as td:
    src_ = np.random.default_rng(3).integers(60, 190, (700, 700, 3)).astype(np.uint8); cv2.imwrite(f'{td}/a.png', src_)
    def fake_portrait(k, h_):
        o_ = g_['FACES']['0'][0]['hi']['face']; r_ = o_[2]; c_ = o_[0] + r_ / 2; X0, X1 = int(max(0, c_ - 2.1 * r_)), int(min(700, c_ + 2.1 * r_)); im_ = np.full((h_, X1 - X0, 4), 7, np.uint8); im_[..., 3] = 0; im_[60:, 60:-60, 3] = 255; return im_, None
    g_ = {'FACES': {}, 'portrait': fake_portrait}; old_c = PS.cutter; PS.cutter = lambda m_: g_
    try:
        two_ = PS.cut_all('m.json', [{'i': i_, 'k': k_, 'score': s_, 'img': f'{td}/a.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/c{i_}.png'} for i_, (k_, s_) in enumerate((('0', 0.9), ('0', 0.89), ('0', 1e-9), ('1', 1e-9)))]); done_ = PS.cut_all('m.json', [{'i': 0, 'img': f'{td}/a.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/o.png'}])
    finally: PS.cutter = old_c
    check(2 not in [j_['i'] for j_ in two_] and {0, 3} <= {j_['i'] for j_ in two_}, f'a picture whose score is under the best cut of its player is not cut, and each player has a cut: {[j_["i"] for j_ in two_]}')
    x0_, y0_, x1_, y1_ = done_[0]['at']; o_ = cv2.imread(f'{td}/o.png', -1); q_ = o_[..., 3] > 250; check(q_.any() and (o_[..., :3][q_] == src_[y0_:y0_ + o_.shape[0], x0_:x1_][q_]).all(), 'the cut has the pixels of the film, not the ones that versus.py made sharper')
check(asked_ and all('tonemap' in c_ and 'eq=' not in c_ for c_ in asked_), f'the film is read with the house curve and without the contrast: {asked_[:1]}'); check(PS.MOMENTS >= 40, 'the best picture of a player was number 21 in the first look: 20 moments are too few')
GR = (40, 200, 190)      # the ball's yellow-green, BGR: also the colour of grass in the sun
gb, gf = body(); grass = gb.copy(); grass[..., :3][grass[..., 3] == 0] = GR; ballb = gb.copy(); cv2.circle(ballb, (gf[0] + gf[2] // 2, gf[1] + 3 * gf[3]), 30, (*GR, 255), -1)
check(PT.ball_in_cut(grass[..., :3], gf) > 0.3, 'the stand-in for the grass has the colour of the ball'); check(PS.ball_on(grass, gf) == 1.0, 'grass behind the player is no ball'); check(abs(PS.ball_on(ballb, gf) - 0.2) < 1e-6, 'a ball on the player is a ball')
check(PS.first_score({**L, 'ball': 0.5}, G0) == PS.first_score({**L, 'ball': 0.0}, G0) > 0, 'grass behind the player does not cost a moment its place'); check([o['score'] for o in PS.scored([{'k': '0', 'L': {**L, 'ball': b_}, 'G': dict(G0), 'P': {}, 'e': face(0)} for b_ in (0.0, 0.5)], refs)].count(0) == 0 and len({o['score'] for o in PS.scored([{'k': '0', 'L': {**L, 'ball': b_}, 'G': dict(G0), 'P': {}, 'e': face(0)} for b_ in (0.0, 0.5)], refs)}) == 1, 'nor its score')
with tempfile.TemporaryDirectory() as td:
    rows_ = [{'k': '0', 't': 1.0, 'score': 0.5, 'face': gf, 'img': cv2.imencode('.png', b_[..., :3])[1]} for b_ in (grass, ballb)]; old_run = PS.subprocess.run
    def fake_cut(c, **k):
        J = json.load(open(c[-1])); [cv2.imwrite(j_['out'], b_) for j_, b_ in zip(J, (grass, ballb))]; json.dump([dict(j_, at=[0, 0, gb.shape[1], gb.shape[0]], size=[gb.shape[1], gb.shape[0]]) for j_ in J], open(c[-1] + '.done', 'w')); return types.SimpleNamespace(stdout='', stderr='', returncode=0)
    def cut_says(run):
        PS.subprocess.run = run
        try:
            with contextlib.redirect_stdout(io.StringIO()) as f_: PS.cut_out(td, 'm.json', [dict(r_) for r_ in rows_])
            return ways(f_.getvalue())
        finally: PS.subprocess.run = old_run
    PS.subprocess.run = fake_cut
    try: PS.cut_out(td, 'm.json', rows_)
    finally: PS.subprocess.run = old_run
    check(cut_says(fake_cut) == [], 'every picture is cut: no way out')
    one_bad = lambda c, **k: (fake_cut(c), types.SimpleNamespace(stdout='no cut of x/cut-0-1.png RuntimeError no memory\n', stderr='', returncode=0))[1]; r_ = cut_says(one_bad); check([(w_['step'], w_['why']) for w_ in r_] == [('portrait candidates', 'no cut of x/cut-0-1.png RuntimeError no memory')], f'one picture that could not be cut: {r_}')
    late_ = lambda c, **k: (fake_cut(c), types.SimpleNamespace(stdout='cut', stderr='killed', returncode=-6))[1]; r_ = cut_says(late_); check([(w_['step'], w_['why']) for w_ in r_] == [('portrait candidates', 'the program that cuts stopped with -6: killed')], f'the program stopped after its answer: the cuts are there: {r_}')
    r_ = cut_says(lambda c, **k: types.SimpleNamespace(stdout='', stderr='killed', returncode=-9)); check([(w_['step'], w_['why']) for w_ in r_] == [('portraits', 'the program that cuts stopped with -9: killed')] and not os.path.exists(f'{td}/portraits/cut-jobs.json.done'), f'the program that cuts stopped, and the answer of an earlier run is not taken for its own: {r_}')
    check(rows_[0]['cut_why']['ball'] == 1.0 and abs(rows_[1]['cut_why']['ball'] - 0.2) < 1e-6 and abs(rows_[1]['total'] - 0.2 * rows_[0]['total']) < 0.02, f'the cut with a ball on the player loses its place: {[r_["total"] for r_ in rows_]}')
# ---- a cut that ends in a straight line: the player walked out of the window that was read, or the film ends in the body
_b, _f = body(); check([PS.straight(x_, f_) for x_, f_ in (body(), body(left=True), (body(left=True)[0][:, ::-1], _f), (_b[90:], [_f[0], 10, *_f[2:]]))] == [[], ['left'], ['right'], ['top']], 'planted: an arm in the left side, in the right side, and a head in the upper side; the lower side is behind the net')
_s = _b.copy(); _s[300:300 + int(PS.EDGE * 100), 0, 3] = 255; check(PS.straight(_s, _f) == [], 'a short touch is no line'); _s[300:302 + int(PS.EDGE * 100), 0, 3] = 255; check(PS.straight(_s, _f) == ['left'], 'planted: just longer than that')
film_ = cv2.resize(np.random.default_rng(5).integers(0, 255, (108, 192, 3)).astype(np.uint8), (1920, 1080), interpolation=cv2.INTER_CUBIC); info_ = {'w': 1920, 'h': 1080, 'fps': 60, 'trc': ''}; reads_ = []
def from_film(cmd, **k):
    """ffmpeg's stand-in: the window of crop= out of film_, and another picture when another one is asked."""
    c_ = ' '.join(cmd); reads_.append(c_); w_, h_, x_, y_ = map(int, re.search(r'crop=(\d+):(\d+):(\d+):(\d+)', c_).groups()); im = film_ if 'eq(n,21)' in c_ else film_[::-1]; return types.SimpleNamespace(stdout=im[y_:y_ + h_, x_:x_ + w_].tobytes(), stderr=b'')
def again_of(face_, at_, nth=(9.5, 21), film=film_, who=face(3), seen=1, reader=None, **more):
    x_, y_, w_, h_ = at_; o_ = {'k': '3', 't': 9.85, 'score': 0.4, 'nth': nth, 'at': at_, 'face': face_, 'img': cv2.imencode('.png', film[y_:y_ + h_, x_:x_ + w_])[1], 'cut': {'file': 'old'}, 'total': 0.1, 'whole': (False, False)}; o_['mark'] = PS.face_of(film[y_:y_ + h_, x_:x_ + w_], face_); o_.update(more); keep_ = PS.read_film, PS.PT.models, PS.PT.detect_near, PS.face_print; PS.read_film = reader or from_film; PS.PT.models = lambda: (0, 0); PS.PT.detect_near = lambda det, im, cx, cy, fw: seen; PS.face_print = lambda rec, im, f: who
    try:
        with contextlib.redirect_stdout(io.StringIO()): return PS.read_again('film', info_, o_, refs, 1)
    finally: PS.read_film, PS.PT.models, PS.PT.detect_near, PS.face_print = keep_
r = again_of([5.0, 100.0, 60.0, 70.0], (700, 200, 500, 600)); x_, y_, w_, h_ = r['at']; i_ = cv2.imdecode(r['img'], 1)
check((i_ == film_[y_:y_ + h_, x_:x_ + w_]).all() and [r['face'][0] + x_, r['face'][1] + y_] == [705, 300] and r['face'][2:] == [60.0, 70.0] and min(r['face'][0], w_ - r['face'][0] - 60) > 4 * 60, f'the same picture, the same face, and room on both sides of it: {r["at"]} {r["face"]}')
check((r['k'], r['t'], r['score'], r['nth'], r['whole']) == ('3', 9.85, 0.4, (9.5, 21), (False, False)) and not {'cut', 'total', 'file'} & set(r), 'the row stays the row, without its old cut'); check('-ss 9.500 -t 1.000' in reads_[-1] and '-frames:v 1' in reads_[-1] and '-threads 1' in reads_[-1], f'one picture of the same second is read: {reads_[-1]}')
check(again_of([5.0, 100.0, 60.0, 70.0], (700, 200, 500, 600), (9.5, 24)) is None, 'planted: ffmpeg gives another picture: it is not taken')
# a spare moment has no picture any more ("img" is None): the pixels of its face stay, and it goes through the same two guards
at_ = ([5.0, 100.0, 60.0, 70.0], (700, 200, 500, 600)); check(again_of(*at_, img=None) is not None and again_of(*at_, (9.5, 24), img=None) is None and again_of(*at_, img=None, film=255 - film_) is None, 'planted: a spare moment whose picture is another one, and one that comes back with every pixel turned round (255 - x): not taken')
check(again_of(*at_, img=None, mark=None) is None, 'planted: a spare moment that nobody can check is not used'); check([again_of(*at_, reader=lambda c_, n_=n_: types.SimpleNamespace(stdout=from_film(c_).stdout[:n_], stderr=b'cut off')) for n_ in (-3, 99, 0)] == [None] * 3, 'planted: ffmpeg gives a part of the picture, or nothing: it is not taken, and nothing breaks'); check([again_of(*at_, who=w_, img=i_) is None for w_ in (face(1), E[50], None) for i_ in (None, b'x')] == [True] * 6 and again_of(*at_, seen=None) is None, 'planted: the face in the picture that was read again is of another player, of a stranger, or is not found'); check(again_of([5.0, 100.0, 60.0, 70.0], (0, 200, 500, 600))['whole'] == (True, False), 'the edge of the film is known')
def mending(cuts, spare=(), clip=False):
    """mended() with drawn cuts. cuts: {player: [(total, the cut now, the cut when it is read again)]}, best first or not; a cut is "" (whole) or the side that it touches, None: no cut comes. -> (what it gives, the ways out, what was read again, the calls of cut_out)"""
    d_ = tempfile.mkdtemp(dir=T); pic = {'': body()[0], 'left': body(left=True)[0], 'right': body(left=True)[0][:, ::-1], 'both': np.maximum(body(left=True)[0], body(left=True)[0][:, ::-1])}; rows = []; read = []; calls = []
    def row(k, n, tot, now, then): return {'k': k, 't': float(n), 'score': tot, 'then': then, 'now': now, **({'clip': True} if clip else {})}
    def cut(M_, m_, R, more=''):
        calls.append((more, [(o['k'], o['t']) for o in R]))
        for o in R:
            if o['now'] is None: continue
            n_ = f"c{o['k']}-{o['t']:.0f}{more}.png"; cv2.imwrite(f'{d_}/{n_}', pic[o['now']]); o['cut'] = {'file': n_, 'face': _f}; o['total'] = o['score']
    def again(film, info, o, who_, n): read.append((o['k'], o['t'])); return None if o['then'] == 'nothing' else {**{q: v for q, v in o.items() if q not in ('cut', 'total')}, 'now': o['then']}
    rows = [row(k, n, *c) for k, q in cuts.items() for n, c in enumerate(q)]; cut(d_, '', rows); calls.clear(); extra = {}
    for n, (k, *c) in enumerate(spare): extra.setdefault(k, []).append(row(k, 50 + n, *c))
    keep_ = PS.cut_out, PS.read_again; PS.cut_out, PS.read_again = cut, again
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: got = PS.mended(d_, 'm', 'film', info_, rows, extra, refs, 1)
    finally: PS.cut_out, PS.read_again = keep_
    return {k: [(o['t'], o['cut']['file'].partition('-')[2].partition('-')[2]) for o in q if o.get('cut')] for k, q in got.items()}, ways(f_.getvalue()), read, calls
check(mending({'0': [(0.9, '', None)], '1': [(0.5, '', 'left'), (0.4, 'left', '')]}) == ({}, [], [], []), 'whole portraits: nothing is read and nothing is cut, also when a picture that did not win is cut off')
check(mending({'0': [(0.9, '', None)], '3': [(0.1, '', ''), (0.4, 'left', '')]}) == ({'3': [(1.0, 'again.png'), (0.0, '')]}, [], [('3', 1.0)], [('-again', [('3', 1.0)])]), 'planted: the best one is cut off: the same moment is read again, and only that one; the choice stays')
r = mending({'3': [(0.4, 'left', 'left'), (0.2, '', ''), (0.3, '', 'right')]}, [('3', 0.25, None, ''), ('3', 0.05, None, '')]); check(r[0] == {'3': [(50.0, 'other.png'), (1.0, 'other.png'), (51.0, 'other.png')]} and r[1] == [] and [c_[0] for c_ in r[3]] == ['-again', '-other'], f'planted: the edge of the film is in the body: the best other moment with a whole body: {r}')
r = mending({'3': [(0.4, 'left', 'left'), (0.3, '', 'right')]}); check(r[0] == {} and [(w_['step'], w_['used']) for w_ in r[1]] == [('portrait candidates', 'a cut-out that ends in a straight line')] and r[1][0]['why'].startswith('player 3 at 0.00 s: left'), f'planted: no moment has a whole body: the cut stays, and the list says it: {r}')
r = mending({'3': [(0.4, 'left', 'nothing')]}, [('3', 0.1, None, None)]); check(r[0] == {} and len(r[1]) == 1, f'planted: ffmpeg gives nothing: the cut stays, and the list says it: {r}'); r = mending({'3': [(0.4, 'left', '')]}, clip=True); check(r[0] == {} and len(r[1]) == 1 and r[2] == [], f'the picture of the clips is the whole film picture already: {r}')
r = mending({'3': [(0.4, 'both', 'left'), (0.3, '', 'right')]}); check(r[0] == {'3': [(0.0, 'again.png'), (1.0, '')]} and [w_['why'] for w_ in r[1]] == ['player 3 at 0.00 s: left; no other moment shows the whole body'], f'planted: two straight sides, and one when the picture is read again: the better cut is taken, and the list says the side that is left: {r}')
check(len(mending({'3': [(0.4, 'left', 'left')]}, [('3', 0.1, None, 'left')] * 20)[2]) == 1 + PS.OTHERS, 'not every moment of the film is cut out')
with tempfile.TemporaryDirectory() as td:          # the second call of cut_out: each row is cut, also wider, and no file of the first call goes
    old_run = PS.subprocess.run; seen_j = []
    def fake_more(c, **k): seen_j.append((os.path.basename(c[-1]), json.load(open(c[-1])))); return types.SimpleNamespace(stdout='', stderr='x', returncode=1)
    PS.subprocess.run = fake_more; rows_ = [{'k': '0', 't': 1.0, 'score': 0.5, 'face': _f, 'img': cv2.imencode('.png', _b[..., :3])[1]}]
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: PS.cut_out(td, 'm.json', rows_); PS.cut_out(td, 'm.json', rows_, '-again')
    finally: PS.subprocess.run = old_run
    (n0, j0), (n1, j1) = seen_j; check((n0, n1) == ('cut-jobs.json', 'cut-jobs-again.json') and 'wides' not in j0[0] and j0[0]['k'] == '0' and 'k' not in j1[0] and j1[0]['wides'] == [*PS.WIDE, PS.WIDER] and j0[0]['img'] != j1[0]['img'] and j0[0]['out'] != j1[0]['out'], f'{seen_j}')
    check([(w_['step'], w_['used']) for w_ in ways(f_.getvalue())] == [('portraits', 'no cut-out of any player'), ('portrait candidates', 'the cut-outs of before')], 'the second call that breaks takes no portrait away')
json.dump({'0': [{'hi': {'file': 'a.png', 'face': [1, 1, 9, 9], 't': 1.0}, 'score': 0.5}]}, open(f'{m_}/q.json', 'w')); old_, argv_ = (PS.clip_shut, PS.cut_out, PS.mended), sys.argv; sys.argv = ['x', m_, f'{m_}/m.json', f'{m_}/q.json']; PS.clip_shut = lambda *a_: False
PS.cut_out = lambda M_, k_, rows_: rows_[0].update(cut={'file': 'c.png', 'face': _f, 'open': [False, False]}, total=0.5)
try:
    with contextlib.redirect_stdout(io.StringIO()) as f_: PS.mended = lambda *a_: 1 / 0; PS.main(); had_ = json.load(open(f'{m_}/q.json')); PS.mended = lambda *a_: {'0': [dict(a_[4][0], cut={'file': 'new.png'})]}; PS.main(); now_ = json.load(open(f'{m_}/q.json'))
finally: (PS.clip_shut, PS.cut_out, PS.mended), sys.argv = old_, argv_
def late_mend(names):
    json.dump({'0': [{'hi': {'file': 'a.png', 'face': [1, 1, 9, 9], 't': 1.0}, 'score': 0.5}]}, open(f'{m_}/q.json', 'w')); old_, argv_ = (PS.clip_shut, PS.cut_out, PS.mended), sys.argv; sys.argv = ['x', m_, f'{m_}/m.json', f'{m_}/q.json']; PS.clip_shut = lambda *a_: False; PS.cut_out = lambda M_, k_, rows_: rows_[0].update(cut={'file': 'c.png', 'face': _f, 'open': [False, False]}, total=0.5)
    def out(*a_): raise PS.OutOfTime('portrait search: out of time')
    PS.mended = out; os.environ.update(PORTRAIT_NAMES=names)
    try:
        with contextlib.redirect_stdout(io.StringIO()): return stops(PS.main), 'cut' in json.load(open(f'{m_}/q.json'))['0'][0]
    finally: (PS.clip_shut, PS.cut_out, PS.mended), sys.argv = old_, argv_; del os.environ['PORTRAIT_NAMES']
check([late_mend(n_) for n_ in '01'] == [(True, False), (False, True)], 'planted: the time ends in the repair: without names the search stops and there is no portrait; with four sure names the cut-outs that are ready stay')
check(had_['0'][0]['cut']['file'] == 'c.png' and [(w_['step'], w_['used']) for w_ in ways(f_.getvalue())][0] == ('portrait candidates', 'the cut-outs of before'), 'planted: an error in the second look: the portrait of before stays, and the list says it'); check(now_['0'][0]['cut']['file'] == 'new.png', 'and what it gives is the portrait')
# the check on the finished reel looks at the files itself
edge_ = f'{T}/edges'; os.makedirs(edge_); [cv2.imwrite(f'{edge_}/{n_}.png', x_) for n_, x_ in (('ok', _b), ('l', body(left=True)[0]), ('r', body(left=True)[0][:, ::-1]), ('t', _b[90:]), ('s', _s))]; cv2.imwrite(f'{edge_}/bad.png', _b[..., :3])
def edges_(*names_, faces=True): json.dump({str(i): [{'cut': {'file': f'{n_}.png', 'face': [155, 100, 90, 100]}}] for i, n_ in enumerate(names_)}, open(f'{edge_}/portraits.json', 'w')); return LC.cut_edges({'players': [{'id': str(i), 'portrait': faces} for i in range(len(names_))]}, edge_)
check(edges_('ok', 'ok') == [] and [w_.split(':')[0] + w_.split('the')[1] for w_ in edges_('ok', 'l', 'r', 't')] == ['player 1 left side, ', 'player 2 right side, ', 'player 3 upper side, '], f'planted: a cut-out at each side of its picture: {edges_("ok", "l", "r", "t")}')
check(edges_('l', faces=False) == [] and LC.cut_edges({'kind': 'card'}, '/nowhere') == [] and len(edges_('s')) == 1 and LC.longest([0, 1, 1, 0, 1]) == 2 and LC.longest([]) == 0, 'a racket and the plain card have no cut-out; it is the longest piece that counts')
for n_ in ('bad', 'none'):
    try: edges_(n_); check(False, 'a file that cannot be read is no pass')
    except LC.Lost: check(True, '')
whole = (True, True); at = [500, 0, 900, 600]; F = lambda b, at=at, size=(3840, 2160): PS.cut_factors(b[0], b[1], at, size, whole); good, side = F(body()); check(all(v > 0.99 for v in good.values()) and side == [False, False], f'a good cut loses nothing: {good}')
check(F(body(loose=True))[0]['one'] < 0.7, 'planted: a loose piece beside the player'); check(F(body(down=280))[0]['low'] < 0.3, 'planted: a cut that ends at the chest')
arm = body(left=1); check(F(arm)[0]['arms'] == 0.25 and F(arm)[1] == [False, False], 'planted: an arm that ends in a straight line in the middle of the film'); f, o = F(arm, [0, 0, 400, 600]); check(f['arms'] == 1.0 and o == [True, False] and f['edge'] == 0.6, 'the edge of the film cuts the arm: the card stands this player at its edge')
two = body(); two[0][400:520, 5:45, 3] = 255; one = PS.alone(two[0], two[1]); check(int(one[400:520, 5:45, 3].max()) == 0 and int((one[..., 3] > 0).sum()) == int((body()[0][..., 3] > 0).sum()), 'a person in the background goes out of the cut'); two = body(); two[0][400:520, 110:122, 3] = 255; check(int(PS.alone(two[0], two[1])[400:520, 110:122, 3].min()) == 255, 'a racket close to the body stays')
hole = body(); hole[0][100:200, 160:240, 3] = 0; check(F(hole)[0]['face_in'] < 0.2, 'planted: the face is not in the cut'); top = body(); top[0][0:90, 180:220, 3] = 255; check(F(top)[0]['head'] == 0.1, 'planted: the cut goes through the head')
# ---- the cut is the one of versus.py, and versus.py still has it there
src = open(f'{HERE}/versus.py').read(); head = src.partition('# ---- the layout ----')[0]; check('def portrait(' in head and 'json.load(open(facesf))' in head and head != src, 'versus.py has its portrait() before its layout')

# ================================================================ fight_card.py
names = {'0': 'Nora', '1': 'Emil', '2': 'Tom', '3': 'Ada'}; team = {'0': 0, '1': 0, '2': 1, '3': 1}; M = {'names': names, 'team': team, 'venue': 'Court House'}
S = FC.players_of(M, {'1': [{'cut': {'file': 'x'}}], '2': [{}], '3': []}); check([[p['name'] for p in s] for s in S] == [['Nora', 'Emil'], ['Tom', 'Ada']] and [bool(p['cut']) for s in S for p in s] == [False, True, False, False], f'a player without a portrait stays in the opening: {S}')
for what, m in (('a word in the place of a name', {**M, 'names': {**names, '2': 'Player 3'}}), ('a name that is not known', {**M, 'names': {**names, '2': ''}}), ('three players', {**M, 'names': {k: v for k, v in names.items() if k != '3'}}), ('three on one side', {**M, 'team': {**team, '2': 0}}), ('no names', {}),
                ('a stand-in with an emoji', {**M, 'names': {**names, '2': 'Player 3 \U0001F3BE'}}), ('no letter of a name can be drawn', {**M, 'names': {**names, '2': '\U0001F3BE'}}), ('who.py was not sure of a name', {**M, 'roster': ['a'], 'names': {**names, '2': None}})):
    check(FC.players_of(m, {}) is None, f'planted: {what}: not this card')
check(FC.words_for(M, '2026-12-19T17:20:00+0700')['hour'] == '19 DECEMBER 2026' and FC.words_for(M, None)['hour'] == '', 'the whole date, and none when the film does not say'); w = FC.words_for(M, '2026-12-19T17:20:00+0700'); say = ' '.join(t for _, t in w['say']); check('Saturday' in say and 'Court House' in say, f'the voice says the day and the place: {say}')
e_ = {**M, 'names': {**names, '2': 'Tom \U0001F3BE'}}; q = FC.players_of(e_, {}); check(q and q[1][0]['name'] == 'Tom', f'an emoji in a name: the plate has the rest of it, and the players stay: {q}'); check(LC.strange_names({'players': [{'id': '2', 'name': 'Tom', 'side': 1}]}, e_) == [] and LC.strange_names({'players': [{'id': '2', 'name': 'Tim', 'side': 1}]}, e_) == ['Tim'], 'and the check of the reel knows it as the name of the match')
for start_, played_, day_, hour_ in (('2026-12-19T17:20:00+0700', '2026-12-19T16:30', ['SATURDAY', 'NIGHT'], '19 DECEMBER 2026'), (None, '2026-12-19T18:00', ['SATURDAY', 'NIGHT'], '19 DECEMBER 2026'), ('', '2026-12-19', ['SATURDAY', 'PADEL'], '19 DECEMBER 2026'), ('2026-12-22T09:00:00+0700', '2026-12-19T18:00', ['SATURDAY', 'NIGHT'], '19 DECEMBER 2026'), ('2026-12-19T17:20:00+0700', None, ['SATURDAY', 'NIGHT'], '19 DECEMBER 2026'), ('2026-12-19T17:20:00+0700', 'soon', ['SATURDAY', 'NIGHT'], '19 DECEMBER 2026'), (None, None, ['PADEL', 'TIME'], '')):
    o_ = FO.words_of({**M, 'played': played_}, start_); short_ = {'19 DECEMBER 2026': '19 DEC'}.get(hour_, ''); clock_ = '' if not hour_ or day_[1] == 'PADEL' else '  17:20' if (start_ or '').startswith('2026-12-19') else '  18:00'
    check((o_['day'], o_['hour']) == (day_, short_ + clock_) and ('night' in o_['say'][0][1]) == ('NIGHT' in day_) and (not hour_ or 'Saturday' in o_['say'][0][1]), f'the card without the players has the same day: film {start_}, match {played_}: {o_["day"], o_["hour"], o_["say"][0]}')
    q = FC.words_for({**M, 'played': played_}, start_); check((q['day'], q['hour']) == (day_, hour_) and (not hour_ or 'Saturday' in q['say'][0][1]) and ('night' in q['say'][0][1]) == ('NIGHT' in q['day']), f'the day of the match, then of the film, then none: film {start_}, match {played_}: {q["day"], q["hour"], q["say"][0]}')
# ---- the beats
T0 = FC.T; check(all(abs(T0[k] * 2 - round(T0[k] * 2)) < 1e-9 for k in FC.SLAMS), 'each slam is on a beat or a half beat'); check([T0[k] for k in FC.SLAMS] == sorted(T0[k] for k in FC.SLAMS) and T0['end'] == 16 and FO.T['end'] == T0['end'] if 'end' in FO.T else True, 'in their order, and as long as the other card')
line = 'Nora and Emil, together!'; k = FC.name_on(line, 4.1, 4.9, 5.5, 1.8, 0.48); check(4.1 <= k <= 4.9 and FC.name_on('Nora!', 4.1, 4.9, 5.5, 1.8, 0.48) == 4.1, 'the second name comes with its player, inside the free time'); check(FC.name_on(line, 4.1, 4.9, 99, 1.8, 0.48) == 4.9, 'the line never starts later than its last beat')
# ---- the light: two skins under other lights come near to each other
def skin(c): x = np.full((120, 120, 3), c, np.float32); x[90:] = (0.05, 0.05, 0.3); return x
lab = lambda x: np.median(cv2.cvtColor(x[40:80, 40:80].astype(np.float32), cv2.COLOR_RGB2LAB).reshape(-1, 3), 0)
p, q = skin((0.52, 0.37, 0.29)), skin((0.74, 0.60, 0.52)); a = np.ones((120, 120), np.float32); p2, q2 = (FC.tone(x, a, [30, 30, 60, 60]) for x in (p, q)); check(np.abs(lab(p2) - lab(q2))[0] < 0.5 * np.abs(lab(p) - lab(q))[0], f'one light for a dark and a light picture: {lab(p2)} {lab(q2)}'); check(p2.min() >= 0 and p2.max() <= 1 and np.isfinite(p2).all(), 'inside 0 to 1')
check(FC.tone(p, a, [300, 300, 60, 60]) is p, 'a face outside the picture changes nothing')
# ---- who stands where
class P0:
    def __init__(s, arms, op=(False, False)): s.open = op; s.ext = {'duo': {'arms': arms, 'shoulders': tuple(min(v, 150) for v in arms)}}
check(FC.flipped(P0((100, 400)), P0((400, 100)), 'duo') and not FC.flipped(P0((400, 100)), P0((100, 400)), 'duo'), 'the long arms go to the outside'); check(FC.flipped(P0((100, 100), (False, True)), P0((100, 100)), 'duo') and not FC.flipped(P0((100, 100), (True, False)), P0((100, 100)), 'duo'), 'a player that the film cuts on the right stands on the right')
x = FC.row([P0((150, 200)), P0((200, 150))], 'duo', 0, 1920, 1920, 30, 1.0); check(150 < x[0] < x[1] < 1920 - 150, f'both stand in the picture: {x}'); x = FC.row([P0((100, 200), (True, False)), P0((200, 150))], 'duo', 0, 1920, 1920, 30, 1.0); check(x[0] - 100 < 0, f'the cut arm ends outside the card: {x}')
# ---- the card, wide and tall, with two portraits, one that cannot be read and one that is missing
os.makedirs(f'{T}/portraits')
for k, c in (('0', (60, 60, 230)), ('1', (60, 200, 60))): im, fb = body(); im[215:, :, :3] = c; cv2.imwrite(f'{T}/portraits/{k}.png', im)
open(f'{T}/portraits/2.png', 'w').write('no picture'); D = {k: [{'cut': {'file': f'portraits/{k}.png', 'face': fb, 'open': [False, False]}}] for k in '012'}; sides = FC.players_of(M, D); check([bool(p['cut']) for s in sides for p in s] == [True, True, True, False], 'three of four have a portrait in the list')
beat = 0.48
for W, H in ((1280, 720), (720, 1280)):
    c = FC.Card(w, sides, T, W, H, beat); tall = H > W; check([p.has for s in c.pl for p in s] == [True, True, False, False], 'a file that cannot be read is a racket, no error'); at = lambda b: c.frame(b * beat).astype(int)
    red = lambda im: int(((im[..., 0] > 150) & (im[..., 0] > im[..., 1] * 1.6) & (im[..., 0] > im[..., 2] * 1.6)).sum()); green = lambda im: int(((im[..., 1] > 120) & (im[..., 1] > im[..., 0] * 1.6) & (im[..., 1] > im[..., 2] * 1.3)).sum())
    one, two = at(5.0), at(6.9); check(red(one) > 300 and green(two) > green(one) + 300, f'{W}x{H}: the first player stands at beat 4, the second comes at 5.5: {red(one), green(one), green(two)}')
    b = at(11.8); check(red(b) < 0.2 * red(two) and np.abs(b - at(10.2)).mean() > 4, f'{W}x{H}: the other side alone, one by one, with rackets'); four = at(13.5); check(red(four) > 100 and green(four) > 100, f'{W}x{H}: all four'); check(all(one.shape == (H, W, 3) for _ in '1'), 'the size')
    m = [float(at(v).mean()) for v in (3.9, 4.0, 4.6, 8.0, 8.5, 12.0, 12.5, 14.0, 14.4)]; check(m[1] > m[2] + 12 and m[3] > m[4] + 12 and m[5] > m[6] + 12 and m[7] > m[8] + 5, f'{W}x{H}: a flash on the slams: {[round(v) for v in m]}')
    check(c.go_y - c.go.h / 2 >= 0 and c.lap > 30 * c.u and c.chin < (c.band if not tall else c.mid1), f'{W}x{H}: GAME ON has its place under the faces')
    for s in c.pl:
        for p in s:
            for z in (p.big, p.small): check(z.w < W * 0.62, f'{W}x{H}: a plate is not wider than its place')
long = FC.Card(w, [[dict(p, name='Alexandrina Maximiliana', cut=None) for p in sides[0]], sides[1]], T, 1280, 720, beat); check(long.pl[0][0].big.w <= 0.5 * 1280 + 2 and long.frame(5 * beat).shape == (720, 1280, 3), 'a long name gets smaller')
# ---- without names (the owner, 26 December 2026): four portraits in the pairs of the play, or this card is not made
im4, fb4 = body(down=600); [cv2.imwrite(f'{T}/portraits/n{k_}.png', im4) for k_ in '0123']; D0 = {k_: [{'cut': {'file': f'portraits/n{k_}.png', 'face': fb4, 'open': [False, False]}}] for k_ in '0123'}; bare = FC.unnamed(D0, [['0', '2'], ['1', '3']])
check([[(p['id'], p['name'], p['side']) for p in s] for s in bare] == [[('0', None, 0), ('2', None, 0)], [('1', None, 1), ('3', None, 1)]] and all(p['cut'] == D0[p['id']][0]['cut'] for s in bare for p in s), f'the pairs that were asked for, and no name: {bare}')
check([FC.unnamed(d_, p_) for d_, p_ in (({k_: D0[k_] for k_ in '012'}, [['0', '1'], ['2', '3']]), ({**D0, '3': [{}]}, [['0', '1'], ['2', '3']]), ({**D0, '3': []}, [['0', '1'], ['2', '3']]), (D0, [['0', '1'], ['1', '3']]), (D0, [['0', '1', '2'], ['3']]), (D0, [['0', '1']]), (D0, [[]]), ({}, [['0', '1'], ['2', '3']]))] == [None] * 8, 'planted: three portraits, one player twice, no two pairs: not this card')
full_ = {**M, 'title_a': 'The Noras', 'title_b': 'The Toms', 'pair_a': 'Nora & Emil', 'pair_b': 'Tom & Ada', 'roster': {'names': names}}; w0 = FC.words_without_names(full_, '2026-12-19T17:20:00+0700'); all_ = json.dumps(w0)
check(not any(x_.lower() in all_.lower() for x_ in (*names.values(), 'Noras', 'Toms', 'pair')) and w0['named'] is False and [t_ for _, t_ in w0['say']] == ['Saturday night!', 'At Court House!', 'One court, two teams!', 'Game on!'] and (w0['day'], w0['place'], w0['hour']) == (['SATURDAY', 'NIGHT'], 'COURT HOUSE', '19 DECEMBER 2026'), f'no name is written or said; the day, the place and the date stay: {all_}')
for W, H in ((1280, 720), (720, 1280)):
    c = FC.Card(w0, bare, T, W, H, beat); tall = H > W; u_ = c.u; check(c.bare and all(p.has and not hasattr(p, 'big') and not hasattr(p, 'small') for s in c.pl for p in s) and not FC.Card(w, sides, T, W, H, beat).bare, 'no plate is made'); mix_ = [[dict(p, name='Nora') if n_ + j_ == 0 else p for j_, p in enumerate(s)] for n_, s in enumerate(bare)]
    try: FC.Card(w0, mix_, T, W, H, beat); mixed_ = 'drawn'
    except AttributeError: mixed_ = 'not drawn'
    check(mixed_ == 'not drawn', 'planted: one name and three players without: that is no card without names, and it is not drawn (the job takes the next one)'); lay_ = (round(c.band / u_), round((c.strip if tall else H - c.band) / u_))
    check(lay_[0] >= 980 and lay_[1] < 100, f'{W}x{H}: no tape that waits for a name: {lay_}'); drew_, spots, old_d, old_p = [], [], FC.draw, FC.Player.draw
    def spy_d(cv_, sp_, x_, y_, *a_, **k_): i_ = sp_.ink(); s_ = a_[0] if a_ else 1.0; drew_.append((id(sp_), y_ + (i_[1] - sp_.ay) * s_, y_ + (i_[3] - sp_.ay) * s_)); return old_d(cv_, sp_, x_, y_, *a_, **k_)
    def spy_p(p_, cv_, tag, x_, y_, s_=1.0, **k_): f_, full = p_.ext[tag]['face'][1] * s_, p_.sp[tag][0]; o_ = 0; spots.append((id(p_), tag, (y_ - f_) / u_, (y_ + f_) / u_, (y_ - p_.ext[tag]['top'] * s_) / u_, x_)); return old_p(p_, cv_, tag, x_, y_, s_, **k_)
    FC.draw, FC.Player.draw = spy_d, spy_p; who_ = {}; known = {id(z) for z in (c.vs, c.go, c.brand)} | {id(z) for s in c.pl for p in s for t_ in p.sp.values() for z in t_}
    try:
        for b_ in sorted({4.9, 5.1, 6.9, 9.9, 10.1, 11.7, 13.5} | {round(float(v), 1) for v in np.arange(4.1, 15.9, 0.2 if tall else 0.5)}): spots.clear(); drew_.clear(); c.frame(b_ * beat); who_[round(float(b_), 1)] = (list(spots), list(drew_))
    finally: FC.draw, FC.Player.draw = old_d, old_p
    check(all(q_[0] in known for _, d_ in who_.values() for q_ in d_), f'{W}x{H}: only the players, VS, GAME ON and the mark are drawn: no plate, no word'); ids_ = [[id(p) for p in s] for s in c.pl]
    for b_, want_ in ((4.9, ids_[0][:1]), (6.9, ids_[0]), (9.9, ids_[1][:1]), (11.7, ids_[1]), (13.5, ids_[0] + ids_[1])): check(sorted(q_[0] for q_ in who_[b_][0]) == sorted(want_), f'{W}x{H}: the beats are the same, each player on an own one: {b_}')
    every_ = [q_ for s_, _ in who_.values() for q_ in s_]; lo_, hi_ = FC.SAFE if tall else (0, c.band / u_); check(min(q_[2] for q_ in every_) >= lo_ and max(q_[3] for q_ in every_) <= hi_, f'{W}x{H}: every face is inside {lo_, hi_}: {min(q_[2] for q_ in every_):.0f} {max(q_[3] for q_ in every_):.0f}')
    if tall: vs_ = [q_ for q_ in who_[13.5][1] if q_[0] == id(c.vs)]; low_ = [q_[4] * u_ for q_ in who_[13.5][0] if q_[0] in ids_[1]]; check(len(vs_) == 1 and vs_[0][2] <= min(low_) + 12 * u_, f'VS stands over the lower row, not on a head: {vs_} {low_}'); check(all(sum(q_[0] == id(c.brand) for q_ in who_[b_][1]) >= 1 for b_ in (5.1, 10.1, 13.5)), 'the mark stands on the lowest tape from the first player on')
    named_ = FC.Card(w, FC.players_of(M, D0), T, W, H, beat); check(all(a_['duo']['face'][1] > b_['duo']['face'][1] for a_, b_ in ((c.pl[0][0].ext, named_.pl[0][0].ext),)), 'the faces are a little larger than with names')
# ---- the tool with NAMES=0: what it writes beside the opening, and when it stops
def tool(d_, pairs_, m_=full_, tall=False):
    f_ = f'{T}/bare'; json.dump(m_, open(f'{f_}-m.json', 'w')); json.dump(d_, open(f'{T}/bare-p.json', 'w')); keep = sys.argv, FO.write_video, dict(os.environ); sys.argv = ['x', f'{f_}-m.json', f'{T}/bare-p.json', f'{f_}.mp4']; os.environ.update(NAMES='0', PAIRS=pairs_, BEAT='0.48', VOICE='0', **({'TALL': '1'} if tall else {})); FO.write_video = lambda *a_: None
    os.path.exists(f'{f_}.json') and os.remove(f'{f_}.json')
    try:
        with contextlib.redirect_stdout(io.StringIO()): return json.load(open(f'{f_}.json')) if not stops(FC.main) else None
    finally: sys.argv, FO.write_video = keep[:2]; os.environ.clear(); os.environ.update(keep[2])
s_ = tool(D0, '0 2|1 3'); check(s_['kind'] == 'players' and s_['named'] is False and [(p['id'], p['name'], p['side'], p['portrait']) for p in s_['players']] == [('0', None, 0, True), ('2', None, 0, True), ('1', None, 1, True), ('3', None, 1, True)] and len(s_['hits']) == len(FC.SLAMS) and not any(x_ in json.dumps(s_) for x_ in ('Nora', 'NORA', 'Tom', 'TOM', 'Ada', 'Emil')), f'the list beside it says so, and has no name: {s_["players"]}')
check(LC.strange_names(s_, full_) == [] and LC.strange_names(s_, {}) == [] and LC.strange_names({'players': [{'id': '0', 'name': '', 'side': 0}]}, M) == [''], 'the check of the reel: no plate is no strange name; an empty plate is one')
check(tool({k_: D0[k_] for k_ in '012'}, '0 1|2 3') is None and tool(D0, '') is None and tool({**D0, '3': [{'cut': {'file': 'portraits/2.png', 'face': fb4}}]}, '0 1|2 3') is None and tool({**D0, '3': [{'cut': {'file': 'portraits/none.png', 'face': fb4}}]}, '0 1|2 3') is None, 'planted: three portraits, no pairs, a portrait file that is no picture or not there: the tool stops, and the job makes the plain card')
# ---- one first name on both sides, and twice in one pair: each plate has the colour of its own side
twins = FC.Card(w, [[dict(p, name='Sam', cut=None) for p in s] for s in sides], T, 1280, 720, beat)
def plates_of(card, b):
    """The plates that are drawn in the picture at the beat b: [(the sprite, its place x, y)]"""
    out_, old = [], FC.draw; mine = {id(z): (s_, i_) for s_, side_ in enumerate(card.pl) for i_, p_ in enumerate(side_) for z in (p_.big, p_.small)}
    def spy(cv_, sp_, x_, y_, *a_, **k_):
        if id(sp_) in mine: out_.append((mine[id(sp_)], sp_, x_, y_, cv_.shape[0]))
        return old(cv_, sp_, x_, y_, *a_, **k_)
    FC.draw = spy
    try: card.frame(b * card.B)
    finally: FC.draw = old
    return out_
flat_ = lambda z: np.median(z.a[z.a[..., 3] > 0.99][:, :3], 0); check(all(np.allclose(flat_(z), (FO.LIME, FO.WHITE)[k_], atol=0.02) for k_, side_ in enumerate(twins.pl) for p_ in side_ for z in (p_.big, p_.small)), 'lime plates for the first side, white ones for the second')
for b_, want_ in ((7.2, {(0, 0), (0, 1)}), (11.8, {(1, 0), (1, 1)}), (13.8, {(0, 0), (0, 1), (1, 0), (1, 1)})): got_ = plates_of(twins, b_); check({q_[0] for q_ in got_} == want_ and len(got_) == len(want_), f'two or four players with one name: each has an own plate at beat {b_}: {[q_[0] for q_ in got_]}')
# ---- the tall card on a phone: no face and no plate where the app has its own words, in every picture
lo_, hi_ = FC.SAFE; check((lo_, hi_) == (250, 1570), 'the rows that a phone leaves free')
for short in (False, True):          # short: a portrait that ends at the chest, so the body must be made larger to reach the tape
    im, fb = body(down=262 if short else 600); os.makedirs(f'{T}/{short}/portraits'); [cv2.imwrite(f'{T}/{short}/portraits/{k_}.png', im) for k_ in '0123']; D4 = {k_: [{'cut': {'file': f'portraits/{k_}.png', 'face': fb, 'open': [False, False]}}] for k_ in '0123'}
    c = FC.Card(w, FC.players_of(M, D4), f'{T}/{short}', 720, 1280, beat); u_ = c.u; mine = {id(p_): p_ for s_ in c.pl for p_ in s_}; rows_, worst = [], {}; old_d, old_p = FC.draw, FC.Player.draw; at_b = [0.0]
    plates = {id(z) for p_ in mine.values() for z in (p_.big, p_.small)}
    def spy_d(cv_, sp_, x_, y_, s_=1.0, *a_, **k_):
        if id(sp_) in plates: i_ = sp_.ink(); rows_.append(('plate', at_b[0], cv_, y_ + (i_[1] - sp_.ay) * s_, y_ + (i_[3] - sp_.ay) * s_, x_ + (i_[2] - sp_.ax), x_ - (sp_.ax - i_[0])))
        return old_d(cv_, sp_, x_, y_, s_, *a_, **k_)
    def spy_p(p_, cv_, tag, x_, y_, s_=1.0, **k_): f_ = p_.ext[tag]['face'][1] * s_; rows_.append(('face', at_b[0], cv_, y_ - f_, y_ + f_, 1e9, -1e9)); return old_p(p_, cv_, tag, x_, y_, s_, **k_)
    FC.draw, FC.Player.draw = spy_d, spy_p
    try:
        for i_ in range(int(4 * beat * FPS), int(16 * beat * FPS), 2 if not short else 5):
            at_b[0] = i_ / FPS / beat; k0 = len(rows_); c.frame(i_ / FPS)
            for j_ in range(k0, len(rows_)):          # a part of the picture (the tape of the first row) has its own first row
                what_, b_, cv_, y0_, y1_, x1_, x0_ = rows_[j_]; full_ = cv_
                while full_.base is not None and isinstance(full_.base, np.ndarray) and full_.base.ndim == 3 and full_.base.shape[1:] == full_.shape[1:]: full_ = full_.base
                o_ = (cv_.__array_interface__['data'][0] - full_.__array_interface__['data'][0]) / cv_.strides[0]; rows_[j_] = (what_, b_, (y0_ + o_) / u_, (min(y1_, cv_.shape[0]) + o_) / u_, x1_ > 0 and x0_ < 720)
    finally: FC.draw, FC.Player.draw = old_d, old_p
    for what_ in ('face', 'plate'):
        q_ = [r_ for r_ in rows_ if r_[0] == what_ and r_[4]]; top_, low_ = min(q_, key=lambda r_: r_[2]), max(q_, key=lambda r_: r_[3]); check(len(q_) > 40 and top_[2] >= lo_ and low_[3] <= hi_, f'tall: every {what_} between {lo_} and {hi_}, also while it comes in and shakes: rows {top_[2]:.0f} at beat {top_[1]:.1f} to {low_[3]:.0f} at beat {low_[1]:.1f}')
    if not short: check(max(r_[3] - r_[2] for r_ in rows_ if r_[0] == 'face') >= 240, 'and the faces are still large')
# ---- the tool stops, so the job makes the other card
J = lambda d, f: json.dump(d, open(f, 'w')); keep = sys.argv; J(M, f'{T}/m.json'); J({**M, 'names': {**names, '0': 'Player 1'}}, f'{T}/m2.json'); J({}, f'{T}/p0.json'); J({'2': D['2']}, f'{T}/p2.json')
for a in ((f'{T}/m2.json', f'{T}/p0.json'), (f'{T}/m.json', f'{T}/p0.json'), (f'{T}/m.json', f'{T}/p2.json')): sys.argv = ['x', *a, f'{T}/o.mp4', '1']; check(stops(FC.main), f'planted: no names, no portrait, or none that can be read: it stops: {a}')
sys.argv = keep

# ================================================================ opening_shots.py
UP = [[0, 0, 1]] * 5 + [[-20, 0, .9], [20, 0, .9], [0, 0, .9], [0, 0, .9], [-30, -90, .9], [30, 20, .9], [-15, 100, .9], [15, 100, .9]] + [[0, 200, .9]] * 4; DOWN = copy.deepcopy(UP); DOWN[9] = [-30, 60, .9]; kp = lambda q, x, y: [[a + x, b + y, c] for a, b, c in q]
check(abs(OS.lift(UP) - 0.9) < 1e-6 and OS.lift(DOWN) < 0, 'how far the hand is over the shoulders'); low = copy.deepcopy(UP); low[5][2] = 0.1; check(OS.lift(low) is None, 'shoulders that are not seen say nothing')


def track(over=UP, mate=DOWN, box=(860, 300, 1060, 800), n=90, hit=45):
    """Two near players of a clip that starts at 100 s; the first one swings: the hand is fastest at the picture `hit`."""
    f = list(range(n)); one = []
    for i in f: q = copy.deepcopy(over); q[9][0] = -30 + (120 if i >= hit else 0); q[9][1] += -min(1, abs(i - hit) / 30) * (q[9][1] - 60) if over[9][1] < 0 else 0; one.append(kp(q, 960, 400))
    return {'t0': 100.0, 'players': {'0': {'f': f, 'kp': one, 'box': [[*box, 0.9]] * n}, '1': {'f': f, 'kp': [kp(mate, 1300, 400)] * n, 'box': [[1200, 300, 1400, 800, 0.9]] * n}}}


s = OS.swings(track(), {0, 1}); hit_t = 100 + 45 / OS.SH.FPS; check(len(s) == 1 and s[0]['k'] == '0' and abs(s[0]['t'] - hit_t) < 0.05 and s[0]['over'] > 0.85, f'one overhead swing: {s}'); s = s[0]
check(OS.swings(track(over=DOWN), {0, 1}) == [], 'planted: a forehand is no overhead'); check(OS.swings(track(mate=UP), {0, 1}) == [], 'planted: both hands are up, a high five or a wrong skeleton'); check(OS.swings(track(), {1}) == [], 'planted: a player at the far end'); high = copy.deepcopy(UP); high[9][1] = -190; check(OS.swings(track(over=high), {0, 1}) == [], 'planted: an arm of two torsos is a wrong skeleton')
pt = {'serve_t': 99.0, 'dead_t': 103.0}; cl = (97.0, 106.0); snd = [(hit_t - 0.05, 12.0)]; h = OS.sure(s, snd, pt, 0.48, cl); check(h and abs(h['t'] - (hit_t - 0.05 - OS.AIR)) < 1e-6 and h['jump'] == 12.0, f'the sound says when: {h}')
for what, a in (('no sound', (s, [], pt, 0.48, cl)), ('a soft sound', (s, [(hit_t, 5.0)], pt, 0.48, cl)), ('a sound after the swing', (s, [(hit_t + 0.13, 12.0)], pt, 0.48, cl)), ('a sound long before the swing', (s, [(hit_t - 0.3, 12.0)], pt, 0.48, cl)), ('before the serve', (s, snd, {'serve_t': 102.0, 'dead_t': 103.0}, 0.48, cl)), ('after the point', (s, snd, {'serve_t': 97.0, 'dead_t': 100.0}, 0.48, cl)),
                ('a point without an end', (s, snd, {'serve_t': 97.0}, 0.48, cl)), ('the clip has no beat before it', (s, snd, pt, 0.48, (101.2, 106.0))), ('the clip has no beat after it', (s, snd, pt, 0.48, (97.0, 101.7))), ('a small player', ({**s, 'box': [900, 300, 960, 480]}, snd, pt, 0.48, cl)), ('the edge of the film cuts the player', ({**s, 'box': [0, 300, 200, 800]}, snd, pt, 0.48, cl))): check(OS.sure(*a) is None, f'planted: {what}: not sure')
big_ = {**s, 'box': [1800, 300, 2000, 800]}; check(OS.sure(big_, snd, pt, 0.48, cl) is None and OS.sure(big_, snd, pt, 0.48, cl, 2560) and OS.sure({**s, 'box': [1000, 300, 1278, 800]}, snd, pt, 0.48, cl, 1280) is None, 'the edge of the film is the edge of the picture that the track was measured in')
Hh = [{'id': i, 'who': w_, 'score': v, 't': j} for j, (i, w_, v) in enumerate((('c0', 'a', .9), ('c0', 'b', .95), ('c1', 'b', .8), ('c2', 'b', .7), ('c3', 'a', .5), ('c4', 'c', .1)))]
c3 = OS.choose(Hh); check([q['id'] for q in c3] == ['c3', 'c4', 'c0'] and len({q['who'] for q in c3}) == 3, f'three points, three players, the best one last: {c3}'); check(OS.choose(Hh[:3]) == [] and OS.choose([]) == [], 'planted: two points are not three hits'); check(len(OS.choose([{**q, 'who': 'a'} for q in Hh])) == 3, 'one player only: still three points')
for b in (0.40, 0.48000384, 0.55):
    S3, N3 = OS.frames_at(b); check(S3[0][0] == N3 - round(6 * b * FPS) == 0 and S3[-1][2] == N3 and all(x[2] == y[0] for x, y in zip(S3, S3[1:])) and all(abs((N3 - q[1]) / FPS - (6 - 2 * i - 1) * b) <= 0.51 / FPS for i, q in enumerate(S3)), f'each contact is on a beat counted from the title: {S3}')
for tall in (False, True):
    for b in ([900, 300, 1100, 800], [0, 0, 100, 400], [2700, 1300, 2880, 1620], [1000, 100, 1600, 1600]): x, y, w_, h_ = OS.view(b, 2880, 1620, tall); check(x >= 0 and y >= 0 and x + w_ <= 2880.01 and y + h_ <= 1620.01 and abs(w_ / h_ - (9 / 16 if tall else 16 / 9)) < 1e-6 and y <= b[1] and (tall or x <= b[0]), f'the window of a shot stays in the film: {tall} {b}')
b = OS.path_of(track(), '0', 100.2, 30, 1.5); check(b.shape == (30, 4) and np.allclose(b[0], [1290, 450, 1590, 1200]), 'the camera follows the box, in pixels of the clean film')

# ================================================================ look_checks.py: is it on the finished reel
D = {'n': 316, 'beat': 0.48, 'card_at': 86 / FPS, 'shots': [{'clip': 'c5', 'at': 14 / FPS}], 'hits': [{'beat': 0, 'what': 'day1'}, {'beat': 8, 'what': 'vs'}], 'players': [{'id': '0', 'name': 'Nora', 'side': 0}]}
vs = int(round((86 / FPS + 8 * 0.48) * FPS)); G = np.full(400, 90.0); G[14] = 180; G[vs] = 170; end = 316 / FPS; r = LC.hits_of(D, 0, G, 0.48, end, [(14 / FPS + 0.005, 12.0)])
check([q['what'] for q in r] == ['hit of c5', 'vs'] and r[0]['got'] == 14 and r[1]['got'] == vs and abs(r[0]['sound_s']) < 0.01 and 'sound_s' not in r[1], f'the hits are found by their flash: {r}'); check(abs(r[1]['off_s']) < 1 / FPS, f'and measured from the beat: {r}')
F2 = G.copy(); F2[14], F2[18] = 90, 180; check(LC.hits_of(D, 0, F2, 0.48, end)[0]['got'] == 18, 'planted: a flash four pictures late is found late'); F2[18] = 90; r = LC.hits_of(D, 0, F2, 0.48, end)[0]; check(r['got'] is None and r['sound_s'] is None, 'planted: no flash, no sound: said so'); check(abs(LC.hits_of(D, 0, G, 0.48, end + 0.1)[1]['off_s']) > 0.05, 'planted: an opening that ends 0.1 s off the beat')
check(LC.hits_of({'beat': 0.48}, 0, G, 0.48, end) == [], 'an opening without a list of hits has none to judge')
check(LC.strange_names(D, M) == [], 'the name of the match'); check(LC.strange_names({'players': [{'id': '0', 'name': 'Nina', 'side': 0}]}, M) == ['Nina'] and LC.strange_names({'players': [{'id': '0', 'name': 'Nora', 'side': 1}]}, M) == ['Nora'] and LC.strange_names(D, {}) == ['Nora'], 'planted: another name, the other side, a match without names'); check(LC.strange_names(D, {**M, 'roster': ['x'], 'names': {**names, '3': None}}) == ['Nora'], 'planted: who.py was not sure of all four')

# ================================================================ three hits out of a drawn film, before a drawn opening
left = ''
if shutil.which('ffmpeg') and shutil.which('ffprobe'):
    W = f'{T}/work'; os.makedirs(f'{W}/match/tracks'); run = lambda *a: subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *a], check=True); SR = 48000; at = [2.0, 6.0, 10.0]; x = np.random.default_rng(1).normal(0, 0.002, (12 * SR, 2))
    for t in at: i = int((t + OS.AIR) * SR); q = np.arange(int(0.05 * SR)) / SR; x[i:i + len(q)] += (0.6 * np.exp(-q * 90) * np.sin(2 * np.pi * 1500 * q))[:, None]
    sf.write(f'{T}/x.wav', x, SR)          # the film is dark, and one picture of 1/60 s is green at each contact: the reel must show it in the flash
    lit = '+'.join(f'between(t,{t - 0.004},{t + 0.029})' for t in at); run('-f', 'lavfi', '-i', 'color=0x303030:s=960x540:r=60000/1001:d=12', '-i', f'{T}/x.wav', '-vf', f"drawbox=c=0x20C020:t=fill:enable='{lit}'", '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-pix_fmt', 'yuv420p', '-c:a', 'aac', f'{W}/clean4k.mp4'); run('-i', f'{W}/clean4k.mp4', '-vf', 'scale=1920:1080:flags=neighbor', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'copy', f'{W}/proxy.mp4')          # the tracks are measured in the picture of the small film, 1920 wide
    J({'clips': [{'a': 4.0 * i, 'b': 4.0 * i + 4, 'near': [0, 1], 'match': 1} for i in range(3)]}, f'{W}/match/clips.json'); J({'points': [{'id': f'c{i}', 'serve_t': 4.0 * i + 0.5, 'dead_t': 4.0 * i + 3.5} for i in range(3)]}, f'{W}/match/points.json')
    for i in range(3): q = track(n=int(4 * OS.SH.FPS), hit=int(2.05 * OS.SH.FPS)); q['t0'] = 4.0 * i; J(q, f'{W}/match/tracks/c{i}.json')
    beat = 0.48; n0 = round(16 * beat * FPS); outs = []
    for k, z in (('wide', '192x108'), ('tall', '108x192')): f = f'{T}/v-{k}.mp4'; outs.append(f); run('-f', 'lavfi', '-i', f'color=0x2040A0:s={z}:r=30000/1001', '-f', 'lavfi', '-i', 'sine=300:r=48000', '-frames:v', str(n0), '-t', f'{n0 / FPS:.4f}', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', f); J({'n': n0, 'beat': beat, 'poster': 6.0, 'lines': [{'text': 'a', 'from': 1.0, 'to': 2.0}], 'hits': []}, f[:-4] + '.json')
    S3, total = OS.find(W, beat); check(total == 3 and len(S3) == 3 and all(min(abs(h['t'] - t) for t in at) < 0.02 for h in S3), f'the three hits of the film: {S3}')
    J({'clips': [{'a': 4.0 * i, 'b': 4.0 * i + 4, 'near': [0, 1], 'match': 1 + (i == 1)} for i in range(3)]}, f'{W}/match/clips.json'); check(OS.find(W, beat)[1] == 2, 'planted: a hit of the second match of the film is not in the opening of the first'); J({'clips': [{'a': 4.0 * i, 'b': 4.0 * i + 4, 'near': [0, 1]} for i in range(3)]}, f'{W}/match/clips.json'); check(OS.find(W, beat)[1] == 3, 'clips without a match are of the only one')
    sp3, n3 = OS.frames_at(beat); y = OS.sound(W, S3, sp3, n3).mean(1); low = scipy.signal.sosfilt(scipy.signal.butter(4, 160, fs=SR, output='sos'), y); e = lambda t: float(np.sqrt((low[max(0, int(t * SR)):int((t + 0.1) * SR)] ** 2).mean())); q = [(e(c_ / FPS), e(c_ / FPS - 0.2)) for _, c_, _ in sp3]; check(all(b_ > 3 * a_ and b_ > 0.03 for b_, a_ in q) and np.abs(y).max() <= 0.9, f'an impact is laid under each contact, and nothing is too loud: {q}')
    OS.add(W, outs[0], [], 2); q = json.load(open(outs[0][:-4] + '.json')); check(q['shots'] == [] and q['card_at'] == 0 and '2 sure hits' in q['no_shots'] and q['n'] == n0 and q['lines'][0]['from'] == 1.0, f'too few hits: the opening starts with its title, and says so: {q}')
    for f, tall in zip(outs, (False, True)):
        # the preset of fight_open.write_video: without its B-pictures the times jump at the join, and an older ffmpeg reads two pictures twice
        big = f[:-4] + '-b.mp4'; run('-i', f, '-vf', f"scale={'1080:1920' if tall else '1920:1080'}", '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '30', '-pix_fmt', 'yuv420p', '-c:a', 'copy', big); os.replace(big, f); OS.add(W, f, S3, total); q = json.load(open(f[:-4] + '.json')); m = q['n'] - n0; check(m == OS.frames_at(beat)[1] and abs(q['card_at'] - m / FPS) < 1e-3 and abs(q['lines'][0]['from'] - 1 - m / FPS) < 2e-3 and abs(q['poster'] - 6 - m / FPS) < 2e-3 and 'no_shots' not in q, f'the list moves with the shots: {q}')
        r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', f, '-vf', 'scale=32:32,format=rgb24', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout; V = np.frombuffer(r, np.uint8).reshape(-1, 32 * 32, 3).mean(1); check(len(V) == q['n'], f'all pictures are there: {len(V)}')
        for s_ in q['shots']: i = round(s_['at'] * FPS); check(int(V[i - 4:i + 5].mean(1).argmax()) == 4 and V[i][1] - V[i][0] > 15, f'the picture with the flash is the picture of the contact: {tall} {V[i - 2:i + 3].round()}')
        r = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,start_time', '-of', 'json', f], capture_output=True, text=True, check=True).stdout)['streams']; check(all(abs(float(q_['start_time'])) < 1e-4 for q_ in r), f'picture and sound start together: {r}')
        r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'packet=dts_time', '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout; q_ = np.diff([float(l.strip(',')) for l in r.split()]); check(len(q_) == q['n'] - 1 and np.abs(q_ - 1 / FPS).max() < 1e-4, f'no jump in the times at the join: {q_.min()} {q_.max()}')
        snd = OS.sound_of(f); check(abs(len(snd) / OS.SR - q['n'] / FPS) < 0.08, 'the sound is as long as the pictures'); rows = LC.hits_of(q, 0, V.mean(1), beat, q['n'] / FPS, [(o[0], o[1]) for o in __import__('hits').onsets(*__import__('hits').onset_series(snd))]); check(len(rows) == 3 and all(o['got'] == o['want'] and abs(o['off_s']) <= 1 / FPS and o['sound_s'] is not None and abs(o['sound_s']) < 0.05 for o in rows), f'and the check of the reel finds them on the beat, with their sound: {rows}')
        check(not [x_ for x_ in os.listdir(T) if '-shots' in x_], f'nothing is left of the join: {os.listdir(T)}')
        again = open(f, 'rb').read(); check('in it' in OS.add(W, f, S3, total) and open(f, 'rb').read() == again, 'a second run adds nothing')
    f = outs[0]; q = json.load(open(f[:-4] + '.json')); q.pop('shots'); J(q, f[:-4] + '.json'); import share; old_f, share.frames = share.frames, lambda f_: 1; was = open(f, 'rb').read()          # the join comes out wrong
    try: OS.add(W, f, S3, total); broke = False
    except RuntimeError: broke = True
    finally: share.frames = old_f
    check(broke and open(f, 'rb').read() == was and not [x_ for x_ in os.listdir(T) if '-shots' in x_], 'planted: a join that fails leaves the opening as it was, and no part files')
else: left = ', WITHOUT ffmpeg: no hit was cut out of a film'
print(f'ok {n[0]} checks{left}')
