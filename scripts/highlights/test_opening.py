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
clip_reads_ = []          # the commands by which portrait.py reads the film


def proven(who, match=None, broken_=False, score={}, lean={}, **env):
    """portrait.py's main() on 4 players with 3 moments each, 2 s apart, without a model or a film. who: {player: the numbers of the face in its moments}; score: {(player, moment): the score of the detector}, else 0.95; lean: {(player, moment): how many pixels one eye is lower}. -> (portraits.json, PORTRAIT_FACES, PORTRAIT_PROOF or None)"""
    d_ = tempfile.mkdtemp(dir=T); os.makedirs(f'{d_}/kf'); rows_ = [(k, n_) for k in range(4) for n_ in range(3)]; t_ = [2.0 * i_ + 1 for i_ in range(12)]; open(f'{d_}/kf_times.txt', 'w').write('\n'.join(map(str, t_))); box_ = np.array([[50.0, 20.0, 150.0, 170.0, 0.9]] * 12, np.float32); KP = np.ones((12, 17, 3)) * 0.9; KP[:, :, 0] = np.linspace(80, 120, 17); KP[:, 3, 0], KP[:, 4, 0] = 80, 120
    names_ = [f'{i_ + 1:06d}.jpg' for i_ in range(12)]; np.savez(f'{d_}/feat2.npz', box=box_, kp=KP, frame=np.arange(12), names=np.array(names_)); open(f'{d_}/dets.jsonl', 'w').close(); [cv2.imwrite(f'{d_}/kf/{n_}', np.full((180, 320, 3), 10 * (i_ + 1), np.uint8)) for i_, n_ in enumerate(names_)]
    json.dump({'sightings': [{'id': k, 'f': names_[i_], 'zone': 'near', 'box': [50.0, 20.0, 150.0, 170.0], 'conf': 0.99, 'margin': 9.0} for i_, (k, _) in enumerate(rows_)]}, open(f'{d_}/ident-m1.json', 'w')); match is None or json.dump(match, open(f'{d_}/match-1.json', 'w'))
    row_ = np.array([80, 40, 40, 50, 90, 55, 110, 55, 100, 68, 92, 80, 108, 80, 0.95], np.float32); film_ = lambda cmd, **k: clip_reads_.append(cmd) or types.SimpleNamespace(stdout=io.BytesIO(bytes([10 * (1 + int(float(cmd[cmd.index('-ss') + 1]) // 2))]) * (320 * 180 * 3)), wait=lambda: 0)          # the picture of each moment is one grey value
    rec_ = types.SimpleNamespace(alignCrop=lambda im, f: im, feature=lambda im: [np.array(who[rows_[int(im[0, 0, 0]) // 10 - 1][0]][rows_[int(im[0, 0, 0]) // 10 - 1][1]])]); keep = {k: getattr(PT, k) for k in ('models', 'detect_near', 'looks', 'subprocess')}; argv_, env_ = sys.argv, dict(os.environ)
    PT.models = lambda: (0, rec_); PT.detect_near = lambda det, im, *a_: np.array([*row_[:7], row_[7] + lean.get(rows_[round(int(im[0, 0, 0]) / 10) - 1], 0), *row_[8:14], score.get(rows_[round(int(im[0, 0, 0]) / 10) - 1], 0.95)], np.float32); PT.looks = lambda im, f: dict(sharp=900.0, aniso=0.5, eyes_dark=0.3, mouth_dark=0.1, smile=0.95, light=135.0, burnt=0.0, half=0.1, skin=0.6, w=96.0); PT.subprocess = types.SimpleNamespace(run=lambda *a_, **k_: types.SimpleNamespace(stdout='{"streams": [{"width": 320, "height": 180, "r_frame_rate": "30/1"}]}'), Popen=film_, PIPE=-1)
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

# planted (29 December 2026): the backs of heads. The detector gives them a score under 0.85, and to SFace each looks like the other
_back = lambda i_: (lambda v: v / np.linalg.norm(v))(0.9 * E[60] + 0.2 * E[40 + i_]); backs_ = {**four_, 3: [_back(0), _back(1), own_(3, 0)]}; p_, f_, _ = proven(backs_); check(len(f_['3']) == 2 and p_['3'][0]['f'] in ('000010.jpg', '000011.jpg'), 'with scores of real faces two pictures that look alike prove each other: this is the fault')
p_, f_, _ = proven(backs_, score={(3, 0): 0.71, (3, 1): 0.79}); check(sorted(f_) == list('012') and p_['3'] == [], f'planted: two backs of a head: they prove nobody, and none of them is a portrait: {sorted(f_)}')
turned_ = {**four_, 3: [own_(3, 0), own_(3, 1), -0.95 * own_(3, 2)]}; p_, f_, _ = proven(turned_, score={(3, 2): 0.8}); check(len(f_['3']) == 2 and len(p_['3']) == 2 and len(proven(turned_)[1].get('3', [])) < 2, 'planted: one back of a head among real faces: it does not push them away')
few_ = PT.MOMENTS; PT.MOMENTS = 2
try: p_, f_, _ = proven(four_, score={(3, 0): 0.8}, lean={(3, 1): 6, (3, 2): 6}); check(sorted(f_) == list('0123') and len(f_['3']) == 2, f"planted: more sightings than moments, and the one with the best pose is perhaps the back of a head: the two sure faces are read, and they prove the player: { {k: len(v) for k, v in f_.items()} }")
finally: PT.MOMENTS = few_
p_, f_, _ = proven(four_, score={(3, 2): 0.8}); check(len(f_['3']) == 2 and sorted(o_['f'] for o_ in p_['3']) == ['000010.jpg', '000011.jpg'], f"planted: a box that is perhaps no face, with numbers like the player's: it is no portrait either: {[o_['f'] for o_ in p_['3']]}")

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
check(PS.bodies(dict(looks, pictures=[[*r, [[9] * 12 for _ in r[1]]] if r[1] else r for r in looks['pictures']])) == B, 'the colours that the point finder keeps with the bodies change nothing')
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
back_ = film_of((plain_, 10.0), (plain_, 20.0), (side_, 40.0)); back_[0]['real'] = back_[1]['real'] = False; got_ = twice(back_, poor); check(got_[1] == poor and got_[0] == [(0, '2'), (1, '2')], f'planted: boxes that are perhaps the back of a head never go to the proven faces: {got_[0]}')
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
_wrong = unit(e0=0.36, e80=0.933); _lit = lambda i_: unit(e0=0.62, e80=0.78, e81=0.05 * i_); _own0 = lambda i_: unit(e0=0.9, e80=0.42, e82=0.05 * i_); _three = {k: refs[k] for k in '012'}; _learnt = {'3': [_wrong.tolist()] * 2}; _rows = film_of(*((_lit(i_), 10.0 * i_) for i_ in range(3)), *((_own0(i_), 100 + 10.0 * i_) for i_ in range(3)))
def _again(rows, refs_, add):
    with contextlib.redirect_stdout(io.StringIO()) as f_: out_, big_ = PS.again(rows, refs_, set('0123'), add)
    return [(o['n'], o['k']) for o in out_], big_, f_.getvalue()
a_, b_ = _again(_rows, {**_three, **_learnt}, {}), _again(_rows, {**_three, **_learnt}, _learnt); check(PC.ONE_PERSON < 1 and [k for _, k in a_[0]] == ['3'] * 3 + ['0'] * 3 and 'look like one person' in a_[2], f'an entry with the faces of player 0 in another light: the first answer gives them to player 3, and the faces of the film say that the two are one person: {a_[0]}')
check([k for _, k in b_[0]] == ['0'] * len(b_[0]) and len(b_[0]) >= 3 and sorted(b_[1]) == ['0', '1', '2'] and b_[1]['0'] == refs['0'], f'planted: then the learned faces go, and the first answer that was made with them too: {b_[0]}')
c_ = _again(film_of(*((_lit(i_), 10.0 * i_) for i_ in range(12)), *((_own0(i_), 200 + 10.0 * i_) for i_ in range(3))), {**_three, '3': [*refs['3'], *_learnt['3'] * 4]}, {'3': _learnt['3'] * 4}); check('3' not in [k for _, k in c_[0]] and c_[1].get('3') == refs['3'] and 'look like one person' in c_[2], f'planted: a player with faces of the clips goes back to these alone: {c_[0]}')
only1 = {'1': [face(1, i=i_).tolist() for i_ in range(6)]}; c_ = _again([*_rows, *film_of(*((face(1), 200 + 10.0 * i_) for i_ in range(3)))], {'0': refs['0'], '2': refs['2'], **only1, **_learnt}, {**only1, **_learnt}); check([k for _, k in c_[0]].count('1') == 3 and '3' not in [k for _, k in c_[0]] and c_[1] == {'0': refs['0'], '2': refs['2'], **only1} and 'players 3 look like one person' in c_[2], f'planted: only the learned faces of the players who look like one person go; player 1, who stands on learned faces alone, keeps them and is found: {c_[0]}')
# a player who stands on learned faces alone is not a sure one, whatever the name says: the strict limit (0.45). With faces of the clips two sure names stay two up to 0.60, also when a learned face is among them
w6_ = [_wrong.tolist()] * 6; m6_ = film_of(*((unit(e0=0.7, e80=0.714, e81=0.05 * i_), 10.0 * i_) for i_ in range(3)), *((unit(e0=0.9, e82=0.4 + 0.05 * i_), 100 + 10.0 * i_) for i_ in range(3))); big6 = {'0': [*refs['0'], *(o['e'] for o in m6_[3:])], '3': [*w6_, *(o['e'] for o in m6_[:3])]}; l6_ = float(np.dot(PC.mean_face(big6['0']), PC.mean_face(big6['3']))); c_ = _again(m6_, {**_three, '3': w6_}, {'3': w6_})
check(PC.ONE_PERSON < l6_ < PC.ONE_PERSON_SURE and float(np.dot(PC.mean_face(refs['0']), _wrong)) < PC.LEARNED_OTHER and [k for _, k in c_[0]] == ['0'] * 6 and '3' not in c_[1] and 'players 3 look like one person with another player' in c_[2], f'planted: a wrong entry that is far enough from the clip faces of player 0 ({l6_:.2f} in the larger sets): it takes no face of player 0: {c_[0]}')
one_ = [unit(e2=0.5, e3=0.86, e71=0.1).tolist()]; c_ = _again(odd, {**near2, '3': [*near2['3'], *one_]}, {'3': one_}); check(PC.two_of_one({**c_[1]}, {'0', '1', '2'}) == {'3'} and 'asked again' in c_[2] and len(c_[1]['3']) == 2 and len(c_[0]) == 2, f'a player with a face of the clips and a learned one is a sure one: {c_[2]}')
check(PS.without({'0': [[1.0], [2.0]], '1': [[1.0]]}, {'0': [[2.0]], '1': [[1.0]], '2': [[3.0]]}) == {'0': [[1.0]]}, 'a player who has no face left goes')
def kept_run(rows_e, seen_=None, names_=None, ask_=None, limit_=None, shots_=None, score_=0.95, learn_=None):
    """main() on made-up pictures, one body in each; rows_e: the numbers of the face of each. ask_: {"proof", "clips", "points"} of an opening without names. -> (the file of SEARCH_SEEN, the refs that bursts() got, the ways out; with ask_ also PORTRAIT_FILM or None, and the log). score_: of the detector; learn_: (match-1.json, request.json, the gallery, and perhaps the portraits.json of before). kept_run.p: portraits.json after it, also when it stopped; kept_run.log: what it said"""
    d_ = tempfile.mkdtemp(dir=T); json.dump({}, open(f'{d_}/p.json', 'w')); json.dump(poor, open(f'{d_}/f.json', 'w')); json.dump({'names': {}, 'roster': 1}, open(f'{d_}/match-1.json', 'w')); learn_ and ([json.dump(x_, open(f'{d_}/{n_}.json', 'w')) for n_, x_ in zip(('match-1', 'request', 'gallery', 'p'), learn_)], os.environ.update(GALLERY=f'{d_}/gallery.json')); json.dump({'info': {'w': 3840, 'h': 2160}, 'size': [1280, 720], 'pictures': [[at_ask(n_) if ask_ else 10.0 * n_ + 1, [walk_]] for n_ in range(len(rows_e))]}, open(f'{d_}/point-looks.json', 'w')); json.dump({'court': court_}, open(f'{d_}/court-exact.json', 'w')); got = []; import film_clips as FCL
    det_ = types.SimpleNamespace(setInputSize=lambda s_: None, detect=lambda im: (0, np.array([[20, 20, 60, 70, 35, 45, 65, 45, 50, 60, 38, 75, 62, 75, score_]], np.float32))); keep = {(m, k): getattr(m, k) for m, k in ((PS, 'wanted'), (PS, 'face_print'), (PS, 'bursts'), (PS.PT, 'models'), (PS.PT, 'looks'), (PS.PT, 'face_score'), (FCL, 'probe'))}; it_ = iter(rows_e)
    PS.wanted = lambda film, info, times, threads, wrap: ((t_, np.zeros((1080, 1920, 3), np.uint8)) for t_ in times); PS.face_print = lambda *a_: next(it_); PS.bursts = lambda film, info, moments, refs_, *a_: got.append((len(moments), refs_)) or (shots_(len(got) - 1) if shots_ else []); PS.PT.models = lambda: (det_, 0); PS.PT.looks = lambda im, f: dict(L); PS.PT.face_score = lambda f: dict(G0); FCL.probe = lambda f: {'w': 3840, 'h': 2160, 'fps': 60, 'trc': ''}
    was_, argv_ = sys.modules.get('rtmlib'), sys.argv; sys.modules['rtmlib'] = types.SimpleNamespace(RTMPose=lambda *a_, **k_: None); sys.argv = ['x', d_, f'{d_}/m.json', f'{d_}/p.json', 'film', f'{d_}/f.json']; os.environ['SEARCH_SEEN'] = f'{d_}/seen.json'; names_ is None or os.environ.update(PORTRAIT_NAMES=names_)
    if seen_ is not None: json.dump(seen_, open(f'{d_}/seen.json', 'w'))
    if ask_: json.dump(ask_['proof'], open(f'{d_}/sure.json', 'w')); json.dump({'clips': ask_['clips']}, open(f'{d_}/clips.json', 'w')); ask_['points'] is None or json.dump({'points': ask_['points']}, open(f'{d_}/point-finder.json', 'w')); os.environ.update(PORTRAIT_FILM=f'{d_}/film.json', PORTRAIT_PROOF=f'{d_}/sure.json')
    if limit_ is not None: os.environ['SEARCH_LIMIT'] = str(limit_)
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: PS.main()
        kept_run.log = f_.getvalue(); ans_ = json.load(open(f'{d_}/seen.json')) if os.path.exists(f'{d_}/seen.json') else None, got, [json.loads(l_[len(WO.MARK):]) for l_ in f_.getvalue().splitlines() if l_.startswith(WO.MARK)]; return (*ans_, json.load(open(f'{d_}/film.json')) if os.path.exists(f'{d_}/film.json') else None, f_.getvalue()) if ask_ else ans_
    finally: kept_run.p = json.load(open(f'{d_}/p.json')); [setattr(m, k, v) for (m, k), v in keep.items()]; sys.argv = argv_; sys.modules.pop('rtmlib'); was_ and sys.modules.update(rtmlib=was_); PS.END = None; [os.environ.pop(q_, 0) for q_ in ('GALLERY', 'SEARCH_SEEN', 'PORTRAIT_NAMES', 'PORTRAIT_FILM', 'PORTRAIT_PROOF', 'SEARCH_LIMIT')]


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
R = [{'s': s, 't': t} for s, t in ((0.9, 10.0), (0.8, 11.07), (0.75, 10.5), (0.6, 8.93), (0.5, 40.0), (0.4, 12.14))]; got_ = [o['t'] for o in PS.to_read(R)]
check(got_ == [10.0, 40.0, 11.07, 8.93, 12.14], f'planted: the best second of a moment looks down, the next second smiles: it is read too, after the best moments and never twice: {got_}')
check([o['t'] for o in PS.to_read(R, 3)] == [10.0, 40.0, 11.07] and [o['t'] for o in PS.to_read(R, 1)] == [10.0] and PS.to_read([]) == [], 'no more seconds are read than the number of moments allows, and other moments go first')
# ---- the window of the film
for f in ([0.5, 0.4, 0.03, 0.07], [0.0, 0.0, 0.05, 0.1], [0.96, 0.9, 0.04, 0.1], [0.5, 0.0, 0.001, 0.002]):
    x, y, w, h = PS.window(f, 3840, 2160); check(x >= 0 and y >= 0 and x + w <= 3840 and y + h <= 2160 and all(v % 2 == 0 for v in (x, y, w, h)) and x <= f[0] * 3840 + 2 and x + w >= (f[0] + f[2]) * 3840 - 2, f'the window holds the face and stays in the film: {f} {x, y, w, h}')
# ---- room around the player
mid = PS.room([900, 500, 100, 100], 0, 0, 3840, 2160); check(mid == 1.0, 'room to all sides'); check(PS.room([900, 1950, 100, 100], 0, 0, 3840, 2160) < 0.3, 'planted: only a head over the lower edge'); check(PS.room([900, 0, 100, 100], 0, 0, 3840, 2160) < 0.3, 'planted: the hair is cut off'); check(0.2 < PS.room([50, 500, 100, 100], 0, 0, 3840, 2160) < 0.6, 'near one side: weaker, still possible')
# ---- the score is the one of portrait.py: every factor, against the player's own best
check(PS.first_score({**{'w': 70.0, 'h': 95.0}, **{k: v for k, v in dict(sharp=1000.0, aniso=0.5, eyes_dark=0.3, mouth_dark=0.1, smile=0.95, light=135.0, burnt=0.0, half=0.1, skin=0.6).items()}}, {'yaw': 1.0}, 1.0) > 0.99, 'a narrow face of 95 pixels in height is as large as a wide one')
check(PS.size_factor(95) == PS.size_factor(240) == 1.0 and 0.5 < PS.size_factor(70) < 0.6 and PS.size_factor(40) < 0.3, 'a calm face of 95 pixels is as good as a large one; a small one is not')
L = {'w': 100.0, 'sharp': 1000.0, 'aniso': 0.5, 'eyes_dark': 0.3, 'mouth_dark': 0.1, 'smile': 0.95, 'light': 135.0, 'burnt': 0.0, 'half': 0.1, 'skin': 0.6}; G0 = {'yaw': 1.0, 'pitch': 1.0, 'roll': 1.0}
def row_of(L_={}, G_={}, P_={}, like=0.8, fine=5.0, **k): return {'k': '0', 'F': PS.rated({**L, **L_}, {**G0, **G_}, P_, like), 'fine': fine, **k}
Z = PS.scored([row_of(n=n_, **c) for n_, c in (('good', {}), ('looks away', {'G_': {'yaw': 0.2}}), ('in a stroke', {'P_': {'upright': 0.3}}), ('soft', {'fine': 1.0}), ('open mouth', {'L_': {'mouth_dark': 0.3}}), ('runs', {'P_': {'still': 0.7}}), ('no smile', {'L_': {'smile': 0.7}}), ('a little like', {'like': 0.5}))])
check(Z[0]['n'] == 'good' and Z[0]['score'] > 0.8 and all(o['score'] < 0.62 * Z[0]['score'] for o in Z[1:]), f"the calm face to the camera wins: {[(o['n'], round(o['score'], 2)) for o in Z]}")
Z = PS.scored([row_of(t=t_) for t_ in (30.0, 10.0, 20.0)]); check([o['t'] for o in Z] == [10.0, 20.0, 30.0] and PS.scored([]) == [], 'two that are equal: the earlier one, in whatever order they come')
Z = PS.scored([row_of(t=float(n_), fine=v_) for n_, v_ in enumerate([0.9, *[1.0] * 8, 1.2])]); check([o['fine'] for o in Z] == [1.2, *[1.0] * 8, 0.9] and Z[0]['score'] > 1.05 * Z[1]['score'] and Z[1]['score'] > 1.03 * Z[-1]['score'], f"planted: one that is sharper than the player's good ones still gains, and one that is softer still loses: {[(o['fine'], round(o['score'], 3)) for o in Z]}")
Z = PS.scored([row_of(t=float(n_), fine=v_) for n_, v_ in enumerate([float('nan'), 1.0, 10.0])]); check([o['fine'] for o in Z[:2]] == [10.0, 1.0] and Z[0]['score'] > 2 * Z[1]['score'] and Z[2]['score'] == 0, f"planted: a sharpness that is no number: that picture is the last one, and the others keep their order: {[(o['fine'], o['score']) for o in Z]}")
check(row_of({'eyes_dark': 0.0})['F'] == row_of()['F'] and 'eyes' not in row_of()['F'], 'the darkness of the eyes does not count: light eyes that are open (`steady`) lose nothing'); check(row_of({'w': 70.0, 'h': 95.0})['F']['size'] == 1.0, 'planted: a narrow face of 95 pixels in height is as large as a wide one, here too')
# ---- no number stands on one picture: the noise of the film must not choose
check([o['t'] for o in PS.to_read([{'t': 5.0 * i, 's': 1.0 - i / 100} for i in range(70)])][-1] == 295.0, 'sixty moments of a player are read, the best ones: the end of the list is far below the good pictures')
check(PS.middle({3: 1.0, 4: 9.0, 5: 1.1, 8: 2.0}) == {3: 5.0, 4: 1.1, 5: 5.05, 8: 2.0}, f'the middle one of three, where they are there: {PS.middle({3: 1.0, 4: 9.0, 5: 1.1, 8: 2.0})}'); check(PS.nearly({1: 0.0, 2: 4.0, 3: 0.0, 7: 5.0}) == {1: 4 / 3, 2: 2.0, 3: 4 / 3, 7: 5.0} and PS.nearly({i: float(i == 5) for i in range(11)}, PS.WAYS)[5] == 6 / 16, 'the mean of the near ones, the picture itself counts most')
def sec(n=20, face_=lambda i: {}, fine=lambda i: 5.0, eyes=lambda i: 1.0, dark=0.3, mid=10, gap=4, only=None, ball=lambda i: 0.0):
    global last_; b_ = last_ = PS.steady({i: (row_of(**face_(i))['F'], fine(i), eyes(i), dark, ball(i)) for i in (only if only is not None else range(n))}, mid, gap); return b_ and b_[0]
check(sec(fine=lambda i: 9.0 if i in (11, 12, 13) else 3.0) == 10 and sec(fine=lambda i: 9.0 if i in (12, 13, 14, 15) else 3.0) == 14, 'only every fourth picture, counted from the moment of step 1, can win'); check(sec(only=(11, 12, 13), fine=lambda i: float(i)) == 13 and sec(only=()) is None, 'none of those is there: any can; no picture: none')
check([sec(only=[i for i in range(20) if i not in b_], fine=lambda i: 9.0 if i in (4, 5, 6, 7, 8) else 3.0) for b_ in ((), (6,), (6, 7))] == [6, 7, 5], 'planted: the picture of the row is not there: the next one has its place, then the one before')
top_ = lambda i: 9.0 if i in (5, 6, 7) else 5.0; check(sec(face_=lambda i: {'L_': {'w': 40.0 if i == 6 else 90.0}}, fine=top_) == 6, 'planted: the detector has a smaller box for one picture: it does not lose by it'); check(sec(fine=lambda i: 20.0 if i == 14 else 5.0 + (i == 6) * 0.2 + (i in (5, 7)) * 0.2) == 6, 'planted: the sharpness jumps in one picture: it does not win by it')
check(sec(eyes=lambda i: float(i != 6), fine=lambda i: 9.0 if i in (5, 6, 7) else 5.0) == 6 and sec(eyes=lambda i: float(i == 14) * 0.3) is None and sec(eyes=lambda i: 0.0) is None and sec(eyes=lambda i: 0.16 * (9 <= i <= 11)) is None, 'planted: the count of the eyes fails in one picture among open ones, or finds something in one among closed ones: the five pictures say it'); check(sec(eyes=lambda i: 0.0, dark=0.9) is not None, 'a dark glass is no closed eye'); sharp_ = lambda i: 9.0 if i < 12 else 3.0; check(sec(eyes=lambda i: float(i > 10), fine=sharp_) == 11 and sec(eyes=lambda i: float(i > 10), fine=sharp_, ball=lambda i: 0.3 * (i == 11)) == 14, 'planted: the last picture of a blink is the sharpest: it never wins, the open eyes right after it can')
check([sec(eyes=lambda i: v_ if i == 10 else float(i > 10), fine=sharp_) for v_ in (0.05, 0.12, 0.2, 0.3, 0.44)] == [11] * 5 and sec(eyes=lambda i: 0.3 if i == 10 else float(i < 10), fine=lambda i: 9.0 if i > 8 else 3.0) == 9, 'planted: eyes that open in the best picture: the noise says closed or half open, and the answer is the same: the wide eyes next to it')
top10_ = lambda i: 9.0 if 8 < i < 12 else 3.0; check(sec(eyes=lambda i: 0.2 if i > 10 else 0.05, fine=sharp_) in (14, 18), 'planted: closed eyes, and the next picture is hardly more open: it does not stand in'); check(sec(eyes=lambda i: 0.55 if i < 11 else 0.9, fine=top10_) == 10 and sec(eyes=lambda i: 0.4 if i < 11 else 0.55, fine=top10_) == 10 and sec(eyes=lambda i: float(i > 10), dark=0.9, fine=top10_) == 10, 'eyes in the sun that are a little wider in the next picture, and dark glasses: the picture keeps its place')
check(sec(face_=lambda i: {'G_': {'yaw': 1.0 if i in (6, 7) else 0.7}}) != 6 and sec(face_=lambda i: {'G_': {'yaw': 1.0 if 4 < i < 9 else 0.7}}) == 6, 'planted: the turn of the head jumps to its best in two pictures: they do not win by it; in four they do')
check([sec(face_=lambda i, n=n: {'G_': {n: 1.0 if i in (6, 7) else 0.7}}) != 6 for n in ('pitch', 'roll', 'reflection', 'mesh')] == [True] * 4, 'planted: so does the glass or the mesh before the face')
sec(face_=lambda i: {'P_': {'still': 1.0 if i in (10, 11) else 0.5}}); check(last_[0] == 10 and abs(last_[1]['near'] - 0.8125) < 1e-9 and last_[1]['still'] == 1.0, f'a good picture among weak ones is worth less than one among good ones: {last_}')
peak_ = lambda i: 9.0 if i in (5, 6, 7) else 3.0; check([sec(fine=peak_, ball=lambda i: 0.3 * (i in b_)) for b_ in ((), (6,), (6, 7), (5, 6, 7), range(20))] == [6, 7, 5, 2, 6], f'planted: a ball in front of the face in the best picture: the next one has its place, then the one before; a ball in all of them is no ball: {[sec(fine=peak_, ball=lambda i: 0.3 * (i in b_)) for b_ in ((), (6,), (6, 7), (5, 6, 7), range(20))]}'); check(sec(only=(11, 12, 13), fine=lambda i: float(i), ball=lambda i: 0.3 * (i == 13)) == 12, 'planted: none of every fourth is there, and a ball is in the best of the others')
lawn_ = np.full((300, 300, 3), (40, 220, 200), np.uint8); lawn_[90:220, 80:180] = (120, 150, 200); hit_ = lawn_.copy(); cv2.circle(hit_, (100, 120), 25, (40, 220, 200), -1); check(PS.ball_over(lawn_, [80, 90, 100, 130]) == 0.0 and 0.12 < PS.ball_over(hit_, [80, 90, 100, 130]) < 0.16 and PS.ball_over(lawn_, [-20, -30, 100, 130]) >= 0, f'a ball in front of the face is found, the grass behind it is not: {PS.ball_over(lawn_, [80, 90, 100, 130])} {PS.ball_over(hit_, [80, 90, 100, 130])}')
check([sec(only=(2, 6, 10), fine=lambda i: float('nan') if i == b_ else 9.0 - i / 9) for b_ in (2, 6)] == [6, 2] and sec(only=range(5, 8), fine=lambda i: float('nan')) == 6 and last_[2] == 0.0, f'planted: a sharpness that is no number does not win: {last_}')
sec(only=(9, 10, 11), face_=lambda i: {'L_': {'skin': 0.0}} if i > 9 else {}); check(last_[0] == 10 and last_[1]['skin'] == 0 and last_[1]['near'] == 1.0, f'planted: a picture that is worth nothing beside a good one: its numbers stay sane: {last_}')
check(abs(PS.open_(0) - 0.3) < 1e-9 and PS.open_(1) == 1.0 and PS.open_(0.5) > 0.8, 'half open is nearer to open')
def framed(u):
    """A face of 100 x 130 on skin, with a hard black edge just outside the inner face that portrait.looks() measures, drawn in a picture of 8 times the size; the picture is moved by u pixels."""
    big = np.full((1600, 1600, 3), 170, np.uint8); m_ = np.float32([[1, 0, 8 * u], [0, 1, 0]])
    for x in (620, 940): cv2.circle(big, (x, 750), 45, (60, 50, 40), -1)
    cv2.ellipse(big, (780, 1090), (150, 30), 0, 0, 360, (70, 60, 110), -1); cv2.rectangle(big, (0, 0), (int(8 * (50 + 18) - 4), 1600), (5, 5, 5), -1); return cv2.resize(cv2.warpAffine(big, m_, (1600, 1600), borderMode=cv2.BORDER_REPLICATE), (200, 200), interpolation=cv2.INTER_AREA)
box_ = lambda u: np.array([50 + u, 40, 100, 130, 77, 94, 117, 94, 97, 115, 80, 136, 115, 136, 0.95], np.float32); ims_ = framed(0.0); grain = np.clip(ims_.astype(int) + np.random.default_rng(1).integers(-8, 9, ims_.shape), 0, 255).astype(np.uint8); jump = lambda v: max(max(p, q) / min(p, q) for p, q in zip(v, v[1:])); old_, new_ = ([f_(ims_, box_(u)) for u in np.arange(-1.5, 1.51, 0.25)] for f_ in (lambda *a_: PS.PT.looks(*a_)['sharp'], PS.fine))
check(jump(old_) > 1.5 and jump(new_) < 1.05, f'planted: a hard edge at the rim of the face, and a box that moves by a quarter of a pixel: the old number jumps, the new one does not: {old_} {new_}'); check(abs(PS.fine(grain, box_(0)) / PS.fine(ims_, box_(0)) - 1) < 0.05, 'grain is no sharpness'); check(PS.fine(cv2.GaussianBlur(ims_, (0, 0), 3), box_(0)) < 0.5 * PS.fine(ims_, box_(0)), 'a soft face is not sharp')
check(0.6 < PS.fine(cv2.resize(ims_, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), np.append(box_(0)[:14] * 2, 0.95)) / PS.fine(ims_, box_(0)) < 1.6, 'a large face is not sharper for its size'); check(PS.fine(ims_, [-8, 120, 100, 130]) >= 0, 'a face over the edge of the picture: no error'); check([PS.fine(ims_, q_) for q_ in ([50, 180, 100, 130], [185, 40, 100, 130], [50, -125, 100, 130])] == [0.0] * 3, 'planted: the inner face is outside the picture: 0, and not no number')
near_, weak_ = whole_film(face(0)), whole_film(weak); check(near_[1] == ['0', '0'] and weak_ == ({}, []), f'planted: a bystander who looks like a player (0.5): no moment, no portrait, so the job takes the card with the names: {near_} {weak_}')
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
keep_ = PS.scored; PS.scored = lambda rows: [dict(o_, score=0.5) for o_ in rows]
try:
    r_ = kept_run([plain_] * 14, names_='0', ask_=two_, shots_=shot_([[E[0]], [E[1]], [E[2]] * 6, [unit(e2=0.5, e3=0.86)] * 6])); check(r_[3]['one'] == ['2', '3'] and 'stopped, by the pictures in 4K: the players 2, 3 look like one person' in r_[4], f'planted: only the pictures in 4K look alike: {r_[4]}')
    far_, both_ = unit(e2=0.2, e3=0.98), unit(e2=0.9, e3=0.43)
    r_ = kept_run([plain_] * 14, names_='0', ask_=two_, shots_=shot_([[E[0]], [E[1]], [E[2]] * 6, [far_] * PS.CUTS + [both_] * 6])); check(PC.two_of_one({2: [E[2]], 3: [far_]}, ()) == set() and r_[3]['one'] == ['2', '3'], f'planted: only the spare pictures in 4K look like the other player: they are asked too: {r_[4]}')
finally: PS.scored = keep_
check(kept_run([], doc_['rows'], names_='0', ask_=ASK)[1] == [], 'planted: a file of step 1 of an older run has no proof')
# planted: the detector is not sure that the box is a face: it can find a moment, and proves nothing
low_ = kept_run([plain_] * 14, score_=0.8); high_ = kept_run([plain_] * 14); check((len(low_[0]['rows']), len(low_[0]['refs']['2']), len(high_[0]['refs']['2'])) == (14, 1, 15) and 'real' not in low_[0]['rows'][0], f'{len(low_[0]["refs"]["2"])} {len(high_[0]["refs"]["2"])}'); check(kept_run([plain_] * 14, names_='0', ask_=ASK, score_=0.8)[3]['players']['2']['moments'] == [], 'planted: nor for an opening without names')
# the learned faces (GALLERY): a player whose back is to the camera in all clips has no proven face there
_crew = {'matches': [{'players': [{'id': f'p{i_}', 'name': n_} for i_, n_ in enumerate(('Nora', 'Emil', 'Tom', 'Ada'))]}]}; _mt = {'names': dict(zip('0123', ('Nora', 'Emil', 'Tom', 'Ada')))}; _known = {'players': {'p3': {'templates': [face(3, i=i_).tolist() for i_ in range(6)]}}}; was_ = poor.pop('3'); was2_, poor['2'] = poor['2'], refs['2']; face3_ = unit(e3=0.5, e20=0.18, e95=0.847)          # each other player has two faces to compare with
try:
    none_ = kept_run([face(3)] * 3); with_ = kept_run([face(3)] * 3, learn_=(_mt, _crew, _known)); check(none_[0]['rows'] == [] and [r_['k'] for r_ in with_[0]['rows']] == ['3'] * 3 and len(with_[1]) == 4 and kept_run([face(3)] * 3, learn_=(_mt, _crew, {'players': {'p3': {'templates': _known['players']['p3']['templates'][:5]}}}))[0]['rows'] == [], f'planted: no proven face in the clips: nobody looks for the player; with the learned faces the film has them: {with_[0]["rows"]}')
    check(kept_run([face(3)] * 3, learn_=({**_mt, 'roster': 1, 'names': {**_mt['names'], '3': ''}}, _crew, _known))[0]['rows'] == [] and kept_run([face(3)] * 3, names_='0', learn_=(_mt, _crew, _known))[0]['rows'] == [], 'planted: a name that is not sure, and an opening without names: no learned face is used')
    check(kept_run([face3_] * 3, learn_=(_mt, _crew, _known))[0]['rows'] == [], 'planted: a stranger who is a little like the learned faces: the limits are the same')
    check([kept_run([face(3)] * 3, learn_=x_)[0]['rows'] for x_ in ((_mt, _crew, {}), (_mt, _crew, {'players': []}), (_mt, {}, _known), (_mt, {'matches': []}, _known))] == [[]] * 4, 'planted: a gallery or a request that cannot be used: the search goes on without it')
    # the debug file never has the learned faces, and a second run with it has them again from the gallery
    L3_ = [f_ for f_ in _known['players']['p3']['templates']]; near3_ = lambda v_: any(max(abs(a_ - b_) for a_, b_ in zip(v_, PC.mean_face([f_]))) < 1e-6 for f_ in L3_); more_ = kept_run([unit(e3=0.8, e97=0.6)] * 3, learn_=(_mt, _crew, _known)); check(more_[0]['learned'] == ['3'] and len(more_[0]['refs']['3']) == 3 and not any(near3_(v_) for v_ in more_[0]['refs']['3']) and sum(near3_(v_) for v_ in more_[1][0][1]['3']) == 6 and len(more_[1][0][1]['3']) == 9, f'planted: SEARCH_SEEN has the three faces of the film and no learned one; the search itself uses both: {more_[0]["learned"]}')
    twice_ = kept_run([], seen_=more_[0], learn_=(_mt, _crew, _known)); check([n_ for n_, _ in twice_[1]] == [n_ for n_, _ in more_[1]] and sorted(map(tuple, twice_[1][0][1]['3'])) == sorted(map(tuple, more_[1][0][1]['3'])), 'and a second run with that file has them again, from the gallery'); check(sorted(kept_run([], seen_=more_[0])[1][0][1]['3']) == sorted(more_[0]['refs']['3']), 'without the gallery: the faces of the film alone')
    check(kept_run([face(0)] * 2, learn_=(_mt, _crew, _known))[0]['refs'].get('3') is None, 'a player who has learned faces alone has none in the file')
    # the faces of the film say that the entry of player 3 is player 0: main gives that to `again`
    _bad = {'players': {'p3': {'templates': [_wrong.tolist()] * 6}}}; r_ = kept_run([*(_lit(i_) for i_ in range(3)), *(_own0(i_) for i_ in range(3))], learn_=(_mt, _crew, _bad)); check('3' not in [q_['k'] for q_ in r_[0]['rows']] and len(r_[0]['rows']) >= 3 and r_[0]['learned'] == [] and len(r_[1]) == 3, f'planted: a wrong entry: nobody is found under that name, and the right player keeps the own faces: {[q_["k"] for q_ in r_[0]["rows"]]}')
    # the clips and the entry of the same id are two people: no portrait of this player, not from the film and not from the clips
    poor['3'] = refs['3']; hi_ = lambda k_: [{'hi': {'file': f'{k_}.png', 'face': [1, 1, 9, 9], 't': 1.0}, 'score': 0.5}]; _odd = {'players': {'p3': {'templates': [face(70).tolist()] * 6}}}; shut_, cut_ = PS.clip_shut, PS.cut_out; PS.clip_shut = lambda *a_: False; asked_ = []
    PS.cut_out = lambda M_, m_, R, more='': asked_.extend(o_['k'] for o_ in R) or [o_.update(cut={'file': 'c.png', 'face': [1, 1, 9, 9], 'open': [False, False]}, total=0.5) for o_ in R]; mend_, PS.mended = PS.mended, lambda *a_: {}
    try:
        r_ = kept_run([face(3)] * 3, learn_=(_mt, _crew, _odd, {'2': hi_('2'), '3': hi_('3')})); said_ = [w_['why'] for w_ in r_[2] if w_['used'].endswith('player 3')]; check(asked_ == ['2'] and len(r_[1]) == 3 and list(kept_run.p['3'][0]) == ['no'] and kept_run.p['2'][0]['from'] == 'clips' and said_ == [kept_run.p['3'][0]['no']] and 'not of one person' in said_[0], f'planted: the learned faces of the same id are of somebody else: the icon, and why in portraits.json and in the list: {kept_run.p["3"]} {said_}')
        check('3' in r_[1][0][1], 'the faces of the clips still say who the other players are not'); asked_.clear(); kept_run([face(3)] * 3, learn_=(_mt, _crew, _known, {'3': hi_('3')})); check(asked_ == ['3'], 'an entry that agrees takes nothing away')
        check(stops(lambda: kept_run([face(3)] * 3, limit_=-1, learn_=(_mt, _crew, _odd, {'3': hi_('3')}))) and list(kept_run.p['3'][0]) == ['no'], 'planted: the time of the search ends: the picture of the clips is not there any more')
        # one face of the clips that is not like the learned faces: it is left out, and so is its picture. Only the film gives the portrait
        lone_ = unit(e3=0.33, e96=0.944).tolist(); poor['3'] = [lone_]; asked_.clear(); r_ = kept_run([face(3)] * 3, learn_=(_mt, _crew, _known, {'3': hi_('3')})); check([q_['k'] for q_ in r_[0]['rows']] == ['3'] * 3 and lone_ not in r_[1][0][1]['3'] and '3' in r_[0]['learned'], f'one poor face of the clips: the learned faces find the player in the film without it: {r_[0]["learned"]}')
        check(asked_ == [] and 'not like the learned faces' in kept_run.p['3'][0]['no'], f'planted: the film gives no picture that can be cut: the picture of the face that does not count is no portrait: {asked_} {kept_run.p["3"]}'); check(stops(lambda: kept_run([face(3)] * 3, limit_=-1, learn_=(_mt, _crew, _known, {'3': hi_('3')}))) and list(kept_run.p['3'][0]) == ['no'], 'planted: and it is not there when the time of the search ends')
        check(len(r_[1]) == 4 and '3' in r_[1][0][1], f'planted: the player whose one face is left out is looked for in 4K like the others: that is the only way to a portrait: {len(r_[1])}'); check('portrait 3: the one face of the clips is not like the 6 learned faces of the player, so it is left out' in kept_run.log.splitlines(), f'and the log says that the face is left out: {kept_run.log}')
        line_ = [l_ for l_ in kept_run.log.splitlines() if l_.startswith('portrait search: how like the learned faces are:')]; check(len(line_) == 1 and 'player 3: own 0.3' in line_[0] and 'room' in line_[0], f'one line for the match has the likenesses that decide: {line_}'); check([w_ for w_ in r_[2] if 'learned faces alone' in w_['used']] == [], 'one player on learned faces alone is no way out')
        # the last check: the film gave a face, and it is the face of another player. chosen_: whose face each of the four has on the portrait
        keep_s = PS.scored; PS.scored = lambda rows: [dict(o_, score=0.5, like=0.9, why={}, face=[1, 1, 9, 9], eyes=0.3, file='portraits/f.png', cut_why={}) for o_ in rows]
        def chosen_(faces_, **k_): r_ = kept_run([face(3)] * 3, shots_=lambda n_: [dict(o_, k=q_) for q_ in [chosen_.ks[n_]] for o_ in shot_({n_: [faces_[q_]]})(n_)], **k_); return r_, {k: next(iter(kept_run.p[k][0])) for k in kept_run.p}, {w_['used'][-1]: w_['why'] for w_ in r_[2] if w_['used'].startswith('a racket')}
        try:
            chosen_.ks = ['0', '1', '2', '3']; own_ = dict(zip('0123', (face(0), face(1), face(2), face(3)))); r_, p_, w_ = chosen_(own_, learn_=(_mt, _crew, _known)); check(sorted(p_) == list('0123') and set(p_.values()) == {'f'} and w_ == {}, f'four right faces: four portraits: {p_} {w_}')
            r_, p_, w_ = chosen_({**own_, '3': face(2)}, learn_=(_mt, _crew, _known)); check(p_ == {'0': 'f', '1': 'f', '2': 'no', '3': 'no'} and set(w_) == {'2', '3'} and all(v_ == kept_run.p[k_][0]['no'] and 'not surely of this player' in v_ for k_, v_ in w_.items()) and 'portrait 3: no portrait, the face on the portrait is not surely of this player' in kept_run.log, f'planted: one face is on two portraits: the icon for both, and why in portraits.json, in the list and in the log: {p_} {w_}')
            half_ = unit(e3=0.6, e1=0.55, e88=0.58); r_, p_, w_ = chosen_({**own_, '3': half_}, learn_=(_mt, _crew, _known)); check([k_ for k_ in p_ if p_[k_] == 'no'] == ['3'] and list(w_) == ['3'], f'planted: a chosen face that is only a little nearer to its own player: the icon for this player alone: {p_} {w_}')
            r_, p_, w_ = chosen_({**own_, '3': lone_}, learn_=(_mt, _crew, _known)); check(p_['0'] == 'f' and '3' not in w_, f'the face that was left out is the own player for the last check too: {p_} {w_}')
            # the entry of 3 is player 0, and the faces of the film show it (`again` puts it aside): it says nothing against the portrait of player 0
            was3_ = poor.pop('3'); chosen_.ks = ['0', '1', '2']; own0_ = unit(e0=0.62, e80=0.78)
            keep_a = PS.again; PS.again = lambda faces_, refs_, named_, add_={}: ([], PS.without(refs_, add_))
            try: r_, p_, w_ = chosen_({**own_, '0': own0_}, learn_=(_mt, _crew, _bad)); check(p_['0'] == 'f' and '0' not in w_, f'planted: learned faces that are put aside do not speak against the player whom they show: {p_} {w_}')
            finally: PS.again = keep_a; poor['3'] = was3_
            # a picture of the clips has the same last check
            chosen_.ks = ['0', '1', '2', '3']; keep_c = PS.clip_print; seen_c = []; PS.clip_print = lambda f_, b_: seen_c.append(os.path.basename(f_)) or face(1)
            try: r_ = kept_run([face(3)] * 3, learn_=(_mt, _crew, _known, {'2': hi_('2')})); check(seen_c == ['2.png'] and list(kept_run.p['2'][0]) == ['no'] and 'not surely of this player' in kept_run.p['2'][0]['no'], f'planted: the picture of the clips shows another player: {seen_c} {kept_run.p["2"]}'); PS.clip_print = lambda f_, b_: None; kept_run([face(3)] * 3, learn_=(_mt, _crew, _known, {'2': hi_('2')})); check(kept_run.p['2'][0]['from'] == 'clips', 'a picture whose face is not found again is not judged')
            finally: PS.clip_print = keep_c
        finally: PS.scored = keep_s
        cv2.imwrite(f'{T}/print.png', np.zeros((50, 50, 3), np.uint8)); keep_c = PS.PT.models, PS.PT.detect_near, PS.face_print; PS.PT.models = lambda: ('det', 'rec'); PS.PT.detect_near = lambda d_, im_, x_, y_, w_: (d_, x_, y_, w_); PS.face_print = lambda rec_, im_, f_: (rec_, im_.shape, f_)
        try: check(PS.clip_print(f'{T}/print.png', [10, 20, 8, 6]) == ('rec', (50, 50, 3), ('det', 14.0, 23.0, 8)) and PS.clip_print(f'{T}/no.png', [1, 1, 2, 2]) is None, 'the numbers of the face on a picture of the clips: the face nearest to the box'); PS.PT.detect_near = lambda *a_: None; check(PS.clip_print(f'{T}/print.png', [10, 20, 8, 6]) is None, 'a face that is not found again has none')
        finally: PS.PT.models, PS.PT.detect_near, PS.face_print = keep_c
        # two players stand on learned faces alone: their entries can be exchanged, and the owner must see it
        was3_, was1_ = poor.pop('3'), poor.pop('1'); two_known = {'players': {**_known['players'], 'p1': {'templates': [face(1, i=i_).tolist() for i_ in range(6)]}}}; r_ = kept_run([face(3)] * 3, learn_=(_mt, _crew, two_known)); poor.update({'3': was3_, '1': was1_})
        check([(w_['step'], w_['used']) for w_ in r_[2] if 'learned faces alone' in w_['used']] == [('portrait candidates', 'the learned faces alone for the players 1, 3')], f'planted: two players without a face in the clips: the list says that nothing can show an exchange: {r_[2]}')
        poor['3'] = refs['3']
    finally: PS.clip_shut, PS.cut_out, PS.mended = shut_, cut_, mend_
    asks_, keep_l = [], PS.learned; PS.learned = lambda M_, r_: asks_.append(1) or (r_, {}, {})
    try: kept_run([face(3)], names_='0'); check(asks_ == [], 'without names nobody asks for learned faces'); kept_run([face(3)]); check(asks_ == [1], 'with names they are asked for')
    finally: PS.learned = keep_l
finally: poor['3'], poor['2'] = was_, was2_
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
q_, p0 = EO.levelled(turn, *p_)[0].astype(int), EO.levelled(drawn(True), (300, 300), (400, 300))[0].astype(int); check(np.abs(q_ - p0)[40:80].mean() < 14, f'the eyes are level before they are searched: {np.abs(q_ - p0)[40:80].mean()}'); check(EO.openness(np.full((100, 100, 3), 128, np.uint8), (30, 50), (70, 50))[0] == 0 and EO.openness(drawn(True), (2, 2), (4, 2))[0] <= 1, 'no eyes, or eyes at the corner of the picture: no error'); check(EO.hits(np.full((130, 180), 128, np.uint8), []) == 0, 'planted: no place to look at: no hit, and no error')
if hasattr(cv2, 'CascadeClassifier') and os.path.exists(os.path.join(getattr(cv2, 'data', None) and cv2.data.haarcascades or '/nowhere', 'haarcascade_eye_tree_eyeglasses.xml')):          # only a large build of OpenCV has it: the same windows pass there
    cc = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye_tree_eyeglasses.xml'); g, eyes = EO.levelled(drawn(True), (300, 300), (400, 300)); r_, _ = cc.detectMultiScale2(g, 1.05, 0, minSize=(24, 24), maxSize=(64, 64)); k_ = sum(abs(x + w / 2 - ex) < 12 and abs(y + h / 2 - ey) < 12 for x, y, w, h in r_ for ex, ey in eyes); check(0.8 * k_ <= EO.hits(g, eyes) <= 4 * k_, f'the hits of OpenCV: {k_}, here {EO.hits(g, eyes)}')
# ---- a second of the film: who it is, asked twice, and the picture with the open eyes. The models and ffmpeg have stand-ins; each picture is one grey value
asked_, opened_ = [], []
def second(who, eyes, first='0', dark=0.3, wide=200, backs=(), fps=60, ball=(), threads=1, meet=None):
    """who: whose face is in each of 20 pictures; eyes: in which ones they are open; wide: the shoulders in pixels, the face has 108; backs: in which ones the detector gives only 0.8; ball: in which ones a ball is in front of the face; meet: what each look at the eyes does first. -> what burst() gives for player 0"""
    KP = np.zeros((1, 17, 2)); KP[0, 5, 0] = wide
    import types; seen_ = types.SimpleNamespace(run=lambda cmd, **k: asked_.append(' '.join(cmd)) or types.SimpleNamespace(stdout=b''.join(bytes([10 + i]) * (w_ * h_ * 3) for i in range(20)), stderr=b'')); o = {'k': first, 't': 10.0, 'face': [0.5, 0.4, 0.025, 0.05], 'body': [0.4, 0.3, 0.6, 0.9], 'others': []}; w_, h_ = PS.window(o['face'], 3840, 2160)[2:]
    i_of = lambda im: int(im[0, 0, 0]) - 10; row = np.array([400, 200, 96, 108, 425, 240, 470, 240, 448, 262, 430, 285, 466, 285, 0.9], np.float32); keep = {(m, k): getattr(m, k) for m, k in ((PS, 'read_film'), (PS, 'face_print'), (PS.PT, 'models'), (PS.PT, 'detect_near'), (PS.PT, 'looks'), (PS.PT, 'pose_score'), (PS, 'fine'), (PS, 'ball_over'), (EO, 'openness'))}
    PS.read_film = seen_.run; PS.ball_over = lambda im, f: 0.3 * (i_of(im) in ball); PS.fine = lambda im, f: 900.0 - 10 * i_of(im); PS.face_print = lambda rec, im, f: face(int(who[i_of(im)])); PS.PT.models = lambda: (0, 0); PS.PT.detect_near = lambda det, im, *a_: np.array([*row[:14], 0.8 if i_of(im) in backs else 0.9], np.float32); PS.PT.looks = lambda im, f: dict(L, eyes_dark=dark); PS.PT.pose_score = lambda *a_: {'upright': 1.0}; EO.openness = lambda im, *a_: (meet and meet(), opened_.append(i_of(im)))[1] or (float(i_of(im) in eyes), 0)
    try: return PS.burst('film', {'w': 3840, 'h': 2160, 'fps': fps, 'trc': 'arib-std-b67'}, o, refs, lambda im, bboxes: (KP, np.ones((1, 17))), threads)
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]
import threading; two_ = threading.Barrier(2); r = second('0' * 20, range(8, 20), threads=2, meet=lambda: two_.wait(5)); check(r['nth'] == second('0' * 20, range(8, 20))['nth'] and not two_.broken, 'the eyes of two pictures are looked at at the same time, and each picture has its own'); most_ = []; run_ = []; second('0' * 20, range(20), threads=16, meet=lambda: (run_.append(1), time.sleep(0.02), most_.append(len(run_)), run_.pop())); check(max(most_) <= PS.EYES_AT_ONCE, f'and never more than {PS.EYES_AT_ONCE}: {max(most_)}')
def half_():
    for q in keep_()[3]: part_.append(len(EO._trees)); yield q
keep_ = EO.model; part_ = []; EO._trees.clear(); EO.model = lambda: (*keep_()[:3], half_()); all_ = len(EO.trees()); EO.model = keep_; check(part_ and max(part_) == 0 and all_ == len(keep_()[3]), 'planted: another thread asks for the trees while they are made: it never gets a part of them')
def cold(f, n=4):
    """n threads ask for f() at the same time, and nothing is there yet. -> (how often the file is read, how often the model is asked for, the lengths of the two lists)"""
    keep = EO.json, EO.model; bar = threading.Barrier(n); did = []; EO._model.clear(); EO._trees.clear()
    EO.json = types.SimpleNamespace(load=lambda fh: (did.append('read'), time.sleep(0.05), json.load(fh))[2]); EO.model = lambda: (did.append('model'), keep[1]())[1]
    try:
        with PS.ThreadPoolExecutor(n) as ex: got = list(ex.map(lambda _: (bar.wait(9), f())[1], range(n)))
    finally: EO.json, EO.model = keep
    return did.count('read'), did.count('model'), len(EO._model), len(EO._trees), all(g is got[0] for g in got)
r = cold(lambda: EO.trees()), cold(lambda: EO.model()); check(r == ((1, 1, 1, 30, True), (1, 4, 1, 0, True)), f'planted: four threads look at the first eyes at the same time: one reads the file and makes the trees, the others wait: {r}')
check([second('0' * 20, range(20), ball=b_)['nth'][1] for b_ in ((), (2,), (2, 3))] == [6, 9, 3], 'planted: a ball in front of the face in the best picture of a second: the next one, then the one before')
q_ = second('0' * 20, range(5), wide=84); r = second('0' * 20, range(5)); check(r['nth'] == (9.5, 6) and abs(r['nth'][0] + r['nth'][1] / 60 - r['t']) < 0.001, f"which picture of the second it is, to read it again: {r['nth']} {r['t']}"); check(r['F']['front'] == 1.0 and abs(q_['F']['front'] - (84 / 108 / PS.SHOULDERS) ** 1.5) < 1e-6, f"planted: a body that is turned to the side: {q_['F']['front']}")
kp_ = np.zeros((17, 3)); kp_[5], kp_[6] = (300, 0, 0.9), (280, 0, 0.2); check(PS.front(kp_, [0, 0, 80, 100]) == 1.0, 'shoulders that are not seen say nothing'); kp_[6] = (100, 0, 0.9); check(PS.front(kp_, [0, 0, 80, 100]) == 1.0 and 0.3 < PS.front(kp_, [0, 0, 180, 250]) < 0.4, 'against the larger side of the face')
r = second('0' * 20, range(8, 20)); check(abs(r['t'] - (9.5 + 10 * 3 / 60)) < 0.01 and r['F']['open'] == 1.0, f"the picture with the open eyes, though eight are sharper: {r['t']}"); check(second('0' * 20, set()) is None, 'planted: eyes that are closed all the time: no picture of this second'); opened_.clear(); r = second('0' * 20, set(), dark=0.9); check(r and abs(r['F']['open'] - 0.3) < 1e-9 and sorted(opened_) == list(range(20)), 'a dark glass is no closed eye, and the eyes of every picture are looked at')
check(second('1' * 20, range(20)) is None, 'planted: the second is of another player'); r = second('1' * 4 + '0' * 16, range(20)); check(abs(r['t'] - (9.5 + 6 * 3 / 60)) < 0.01, 'planted: the best picture has the face of another player: the next one'); check(second('0' * 9 + '1' * 11, range(20)) is None, 'planted: more than half of the second is another player')
r = second('0' * 20, range(20), backs=range(4)); check(abs(r['t'] - (9.5 + 6 * 3 / 60)) < 0.01 and second('0' * 20, range(20), backs=range(20)) is None, 'planted: the sharpest picture is perhaps the back of a head: the next one; and a second of nothing else is no moment'); check(second('1' * 11 + '0' * 9, range(20), backs=range(11)) is not None, 'nor does it say who is in this second')
check(second('0' * 20, range(20), fps=30)['nth'] == (9.5, 4) and r['like'] > 0.5, 'a film of 30 pictures a second: the same 0.2 seconds')
# ---- the whole choice on drawn pictures, with noise of one level as another ffmpeg gives it: the same picture each time. The box and the count of the eyes hang on the pixels, as the real ones do
def drawn_second(c, i):
    """Picture i of second c: a face of 100 x 130 that is sharpest, with the widest eyes, in picture 10; the second one is a little weaker. A dark edge stands beside the face."""
    d_ = abs(i - 10) + 1.5 * c; im = np.full((420, 420, 3), (150, 175, 205), np.uint8); [cv2.ellipse(im, (x, 160), (11, max(2, int(round(8 - d_ / 4)))), 0, 0, 360, (60, 60, 70), -1) for x in (190, 230)]
    cv2.ellipse(im, (210, 205), (22, 3), 0, 0, 360, (90, 90, 150), -1); cv2.rectangle(im, (0, 0), (175, 420), (20, 20, 20), -1); return cv2.GaussianBlur(im, (0, 0), 1.2 + 0.08 * d_)
def chosen(seed):
    rng = np.random.default_rng(seed); KP = np.zeros((1, 17, 2)); KP[0, 5, 0] = 200; out = []; keep = {(m, k): getattr(m, k) for m, k in ((PS, 'face_print'), (PS.PT, 'models'), (PS.PT, 'detect_near'), (PS.PT, 'pose_score'), (EO, 'openness'))}
    def count(im, *a_): n = 35 + (int((im[150:170, 178:242, 0] < 62).sum()) - 200) / 4 + int(im[150:170, 178:242].sum()) % 15 - 7; return float(np.clip((n - 10) / 50, 0, 1)), n
    PS.face_print = lambda rec, im, f: face(0); PS.PT.models = lambda: (0, 0); PS.PT.pose_score = lambda *a_: {'upright': 1.0}; EO.openness = count
    PS.PT.detect_near = lambda det, im, *a_: np.array([159.5 + float(im[150:170, 180:240].mean() * 40 % 1), 120, 100, 130, 190, 160, 230, 160, 210, 180, 188, 205, 232, 205, 0.95], np.float32)
    try:
        for c in (0, 1):
            F_ = [np.clip(drawn_second(c, i).astype(np.int16) + (rng.integers(-1, 2, (420, 420, 3)) if seed else 0), 0, 255).astype(np.uint8) for i in range(20)]
            o = {'k': '0', 't': 10.0 + 10 * c, 'face': [1860 / 3840, 820 / 2160, 100 / 3840, 130 / 2160], 'body': [0.4, 0.3, 0.6, 0.9], 'others': []}; out.append(PS.burst('film', {'w': 3840, 'h': 2160, 'fps': 60}, o, refs, lambda im, bboxes: (KP, np.ones((1, 17))), 1, (F_, (1700, 700, 420, 420), o['t'] - 0.5, 3, b'')))
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]
    return PS.scored(out)[0]['t']
won_ = [chosen(s_) for s_ in range(9)]; check(won_ == [10.0] * 9, f'planted: noise of one level in the film: eight tries have the winner of the film without noise: {won_}')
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
    def person(x_, y_, r_): return [(x_ + a_ * r_, y_ + b_ * r_, 0.9) for a_, b_ in ((0, 0), (-.2, -.1), (.2, -.1), (-.4, 0), (.4, 0), (-1, 1.2), (1, 1.2), (-1.2, 2.4), (1.2, 2.4), (-1.2, 3.4), (1.2, 3.4), (-.6, 3.6), (.6, 3.6), (-.6, 5.2), (.6, 5.2), (-.6, 6.6), (.6, 6.6))]
    player_ = person(350, 240, 80); g_ = {'FACES': {}, 'portrait': fake_portrait}; old_c = PS.cutter, PS.people_of; PS.cutter = lambda m_: g_; PS.people_of = lambda: lambda f_: [player_]
    try:
        two_ = PS.cut_all('m.json', [{'i': i_, 'k': k_, 'score': s_, 'img': f'{td}/a.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/c{i_}.png'} for i_, (k_, s_) in enumerate((('0', 0.9), ('0', 0.89), ('0', 1e-9), ('1', 1e-9)))]); done_ = PS.cut_all('m.json', [{'i': 0, 'img': f'{td}/a.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/o.png'}])
        # planted: somebody behind the best picture of a player, whom the outline touches: one piece, so nothing is loose. The next picture is cut, though its score is lower
        cv2.imwrite(f'{td}/b.png', src_); PS.people_of = lambda: lambda f_: [player_, person(240, 210, 50)] if f_.endswith('b.png') else [] if f_.endswith('n.png') else [player_]; cv2.imwrite(f'{td}/n.png', src_)
        every_ = [j_['i'] for j_ in PS.cut_all('m.json', [{'i': i_, 'k': '0', 'score': s_, 'every': True, 'img': f'{td}/a.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/e{i_}.png'} for i_, s_ in enumerate((0.9, 1e-9))])]; check(every_ == [0, 1], f'a job that asks for every cut gets it, also of a picture that cannot be the best: {every_}')
        with contextlib.redirect_stdout(io.StringIO()) as f_: pair_ = PS.cut_all('m.json', [{'i': i_, 'k': '0', 't': 5.0, 'score': s_, 'img': f'{td}/{n_}.png', 'face': [310.0, 200.0, 80.0, 80.0], 'out': f'{td}/p{i_}.png'} for i_, (n_, s_) in enumerate((('b', 0.9), ('n', 0.8), ('a', 0.1), ('a', 0.01)))])
    finally: PS.cutter, PS.people_of = old_c
    p0_ = cv2.imread(f'{td}/p0.png', -1); near_ = [310.0 - pair_[0]['at'][0], 200.0 - pair_[0]['at'][1], 80.0, 80.0]; check(PS.cut_factors(p0_, near_, pair_[0]['at'], pair_[0]['size'], (True, True))[0]['one'] == 1.0, 'the count of loose pieces does not see that person: this is the fault')
    check([(j_['i'], PS.one_alone(j_['others'])) for j_ in pair_] == [(0, False), (1, False), (2, True)] and pair_[0]['others'] >= PS.SECOND and pair_[1]['others'] is None and 'a cut of player 0 at 5.00 s is refused: a second person is in it' in f_.getvalue() and 'nobody can say who is in it' in f_.getvalue(), f'planted: a second person, and a picture in which nobody finds the player: refused, and they stop no other cut: {[(j_["i"], j_["others"]) for j_ in pair_]} {f_.getvalue()}')
    check([PS.one_alone(v_) for v_ in (0, 1, 2, 9, None)] == [True, True, False, False, False], 'one point alone can be a mistake of the pose')
    check(2 not in [j_['i'] for j_ in two_] and {0, 3} <= {j_['i'] for j_ in two_}, f'a picture whose score is under the best cut of its player is not cut, and each player has a cut: {[j_["i"] for j_ in two_]}')
    x0_, y0_, x1_, y1_ = done_[0]['at']; o_ = cv2.imread(f'{td}/o.png', -1); q_ = o_[..., 3] > 250; check(q_.any() and (o_[..., :3][q_] == src_[y0_:y0_ + o_.shape[0], x0_:x1_][q_]).all(), 'the cut has the pixels of the film, not the ones that versus.py made sharper')
check(asked_ and all('tonemap' in c_ and 'eq=' not in c_ for c_ in asked_), f'the film is read with the house curve and without the contrast: {asked_[:1]}'); check(PS.MOMENTS >= 40, 'the best picture of a player was number 21 in the first look: 20 moments are too few')
GR = (40, 200, 190)      # the ball's yellow-green, BGR: also the colour of grass in the sun
gb, gf = body(); grass = gb.copy(); grass[..., :3][grass[..., 3] == 0] = GR; ballb = gb.copy(); cv2.circle(ballb, (gf[0] + gf[2] // 2, gf[1] + 3 * gf[3]), 30, (*GR, 255), -1)
check(PT.ball_in_cut(grass[..., :3], gf) > 0.3, 'the stand-in for the grass has the colour of the ball'); check(PS.ball_on(grass, gf) == 1.0, 'grass behind the player is no ball'); check(abs(PS.ball_on(ballb, gf) - 0.2) < 1e-6, 'a ball on the player is a ball')
check(PS.first_score({**L, 'ball': 0.5}, G0) == PS.first_score({**L, 'ball': 0.0}, G0) > 0, 'grass behind the player does not cost a moment its place'); check(row_of({'ball': 0.5})['F'] == row_of({'ball': 0.0})['F'], 'nor its score')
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
    def fake_two(c, **k): fake_cut(c); D_ = json.load(open(c[-1] + '.done')); [d_.update(others=n_) for d_, n_ in zip(D_, (9, 0))]; json.dump(D_, open(c[-1] + '.done', 'w')); return types.SimpleNamespace(stdout='', stderr='', returncode=0)
    PS.subprocess.run = fake_two; pair_ = [dict(r_) for r_ in rows_]
    try: PS.cut_out(td, 'm.json', pair_)
    finally: PS.subprocess.run = old_run
    check([o_['cut_why']['alone'] for o_ in pair_] == [0.0, 1.0] and pair_[0]['total'] == 0 and PS.best_first(pair_, '0') == [pair_[1]], f'planted: the best picture has a second person: it is never the portrait: {[o_["total"] for o_ in pair_]}')
    one_bad = lambda c, **k: (fake_cut(c), types.SimpleNamespace(stdout='no cut of x/cut-0-1.png RuntimeError no memory\n', stderr='', returncode=0))[1]; r_ = cut_says(one_bad); check([(w_['step'], w_['why']) for w_ in r_] == [('portrait candidates', 'no cut of x/cut-0-1.png RuntimeError no memory')], f'one picture that could not be cut: {r_}')
    late_ = lambda c, **k: (fake_cut(c), types.SimpleNamespace(stdout='cut', stderr='killed', returncode=-6))[1]; r_ = cut_says(late_); check([(w_['step'], w_['why']) for w_ in r_] == [('portrait candidates', 'the program that cuts stopped with -6: killed')], f'the program stopped after its answer: the cuts are there: {r_}')
    r_ = cut_says(lambda c, **k: types.SimpleNamespace(stdout='', stderr='killed', returncode=-9)); check([(w_['step'], w_['why']) for w_ in r_] == [('portraits', 'the program that cuts stopped with -9: killed')] and not os.path.exists(f'{td}/portraits/cut-jobs.json.done'), f'the program that cuts stopped, and the answer of an earlier run is not taken for its own: {r_}')
    check(rows_[0]['cut_why']['ball'] == 1.0 and abs(rows_[1]['cut_why']['ball'] - 0.2) < 1e-6 and abs(rows_[1]['total'] - 0.2 * rows_[0]['total']) < 0.02, f'the cut with a ball on the player loses its place: {[r_["total"] for r_ in rows_]}')
# ---- who else is in a cut: the place of the cut in its picture, the outline, and which bodies are asked for
_man = lambda x_, y_, r_: [(x_ + a_ * r_, y_ + b_ * r_, 0.9) for a_, b_ in ((0, 0), (-.2, -.1), (.2, -.1), (-.4, 0), (.4, 0), (-1, 1.2), (1, 1.2), (-1.2, 2.4), (1.2, 2.4), (-1.2, 3.4), (1.2, 3.4), (-.6, 3.6), (.6, 3.6), (-.6, 5.2), (.6, 5.2), (-.6, 6.6), (.6, 6.6))]
_who = [_man(1700, 900, 60), _man(1500, 860, 60)]; _at = [1300, 700, 1900, 1400]; _cut = np.zeros((700, 600, 4), np.uint8); _cut[..., 3] = 255; _half = _cut.copy(); _half[:, :300, 3] = 0; _thin = _cut.copy(); _thin[:, :300, 3] = 128; _f0 = [1670, 870, 60, 60]
check(PS.in_cut(_who, _cut, _at, _f0) >= 10 and PS.in_cut(_who, _cut, [0, 0, 600, 700], _f0) == 0, f'planted: a second person in a cut that stands far from the corner of its picture: {PS.in_cut(_who, _cut, _at, _f0)}'); check(PS.in_cut(_who, _half, _at, _f0) == 0 and PS.in_cut(_who, _thin, _at, _f0) == 0, 'the same person, whom the outline left out')
_boxes = np.array([[100, 100, 300, 500, .95], [104, 100, 304, 500, .90], [170, 100, 370, 500, .35], [600, 100, 700, 500, .29]], np.float32); _old = {q_: sys.modules.get(q_) for q_ in ('det', 'rtmlib')}; cv2.imwrite(f'{T}/who.png', np.zeros((600, 800, 3), np.uint8))
sys.modules['det'] = types.SimpleNamespace(Yolox=lambda *a_, **k_: types.SimpleNamespace(raw=lambda im: _boxes)); sys.modules['rtmlib'] = types.SimpleNamespace(RTMPose=lambda *a_, **k_: lambda im, bboxes: (np.array([[[b_[0], b_[1]]] * 17 for b_ in bboxes]), np.full((len(bboxes), 17), .9)))
try: _got = [round(b_[0][0]) for b_ in PS.people_of()(f'{T}/who.png')]
finally: [sys.modules.pop(q_) for q_ in _old]; sys.modules.update({q_: m_ for q_, m_ in _old.items() if m_})
check(_got == [100, 170], f'planted: a person behind the player: the boxes lie over each other and the detector is not sure: still asked; the same body twice, and a box that is nearly nothing, are not: {_got}')
# ---- all cuts of a player are refused: the next moments are read again and cut
def nexts(rows, spare):
    calls_ = []; keep_ = PS.read_again, PS.cut_out; PS.read_again = lambda film, info, o, refs_, n: None if o['t'] == 13.0 else dict(o, img=b''); PS.cut_out = lambda M_, m_, R, more='': calls_.append((more, [(o['k'], o['t']) for o in R]))
    try:
        with contextlib.redirect_stdout(io.StringIO()): new_ = PS.next_ones('M', 'm', 'f', {}, rows, spare, refs, 1)
        return [(o['k'], o['t']) for o in new_], calls_
    finally: PS.read_again, PS.cut_out = keep_
_row = lambda k, tot, **m_: {'k': k, 't': 1.0, 'cut': {'file': 'x'}, 'total': tot, **m_}; _spare = lambda: {k: [{'k': k, 't': 10.0 + n_} for n_ in range(9)] for k in '0123'}; sp_ = _spare(); r = nexts([_row('0', 0.4), _row('0', 0.0), _row('1', 0.0), _row('1', 0.0), {'k': '2', 't': 1.0}, _row('3', 0.0, clip=True)], sp_)
check(r[0] == [(k_, 10.0 + n_) for k_ in '12' for n_ in range(PS.OTHERS) if n_ != 3] and r[1] == [('-next', r[0])] and [len(sp_[k_]) for k_ in '0123'] == [9, 3, 3, 9], f'planted: a player with refused cuts and one with no cut: the next moments of these two, and not of the player who has a good one: {r}'); check(nexts([_row('0', 0.4)], _spare()) == ([], []) and nexts([_row('0', 0.0)], {}) == ([], []), 'every player has a good cut, or there is no other moment: nothing is read')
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
    """mended() with drawn cuts. cuts: {player: [(score, the cut now, the cut when it is read again, the total of the cut now: the score when it is not given)]}, best first or not; a cut is "" (whole) or the side that it touches, None: no cut comes. -> (what it gives, the ways out, what was read again, the calls of cut_out)"""
    d_ = tempfile.mkdtemp(dir=T); pic = {'': body()[0], 'left': body(left=True)[0], 'right': body(left=True)[0][:, ::-1], 'both': np.maximum(body(left=True)[0], body(left=True)[0][:, ::-1])}; rows = []; read = []; calls = []
    def row(k, n, score, now, then, first=None): return {'k': k, 't': float(n), 'score': score, 'first': score if first is None else first, 'then': then, 'now': now, **({'clip': True} if clip else {})}
    def cut(M_, m_, R, more=''):
        calls.append((more, [(o['k'], o['t']) for o in R]))
        for o in R:
            if o['now'] is None: continue
            n_ = f"c{o['k']}-{o['t']:.0f}{more}.png"; cv2.imwrite(f'{d_}/{n_}', pic[o['now']]); o['cut'] = {'file': n_, 'face': _f}; o['total'] = o['score' if more else 'first']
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
r = mending({'3': [(0.4, 'left', 'left'), (0.35, 'right', '', 0.09), (0.2, '', ''), (0.3, '', 'right'), (0.32, None, '')]}, [('3', 0.31, None, 'left'), ('3', 0.25, None, '')]); check(r[0] == {'3': [(4.0, 'other.png'), (3.0, ''), (2.0, '')]} and r[2] == [('3', 0.0), ('3', 4.0), ('3', 50.0)] and [c_[0] for c_ in r[3]] == ['-again', '-other'], f'planted: the same, and a better moment that was not cut, because it could not win: it wins now, and no moment is read that cannot; a cut that is straight and weaker than a whole one is not read again: {r}')
r = mending({'3': [(0.4, 'left', 'left'), (0.2, 'left', '', 0.0)]}, [('3', 0.1, None, 'left')]); check(r[0] == {'3': [(1.0, 'last.png')]} and [c_[0] for c_ in r[3]] == ['-again', '-other', '-last'] and r[1] == [], f'planted: nothing else is whole: the picture whose first cut was refused is read again: {r}')
r = mending({'3': [(0.4, 'left', 'left'), (0.35, 'right', ''), (0.2, '', ''), (0.3, '', 'right')]}, [('3', 0.25, None, '')]); check(r == ({'3': [(1.0, 'last.png'), (3.0, ''), (2.0, '')]}, [], [('3', 0.0), ('3', 1.0)], [('-again', [('3', 0.0)]), ('-last', [('3', 1.0)])]), f'planted: the edge of the film is in the body, two other cuts are whole, and one that is better than these ends straight too: it is read again, as if the first had not been there, and it wins: {r}')
q_ = [(0.8, 'right', '', 0.2), (0.15, '', '')]; r = [mending({'3': c_})[0]['3'][0] for c_ in ([(0.9, 'left', 'left', 0.54), *q_], q_)]; check(r == [(1.0, 'last.png'), (0.0, 'again.png')], f'planted: the same moment wins with the cut at the edge of the film and without it: {r}')
r = mending({'3': [(0.07, 'left', 'left', 0.042), (0.065, 'right', '', 0.016), (0.038, None, '')]}); check(r[0] == {'3': [(2.0, 'other.png')]} and r[2] == [('3', 0.0), ('3', 2.0)], f'planted: a moment that was not cut, because the cut at the edge of the film stood before it: it is cut first, and the weak straight one, which it beats, is not read again: {r}')
check(mending({'3': [(0.4, 'left', 'left'), (0.35, 'right', '', 0.0), (0.3, '', '')]})[2] == [('3', 0.0)], 'planted: a cut that was refused, and a whole one: the refused one is not read again')
r = mending({'3': [(0.5, 'left', 'left'), *[(0.4, 'left', 'left', 0.0)] * (PS.OTHERS + 1), (0.2, 'right', '', 0.05)]}); check(r[0] == {'3': [(PS.OTHERS + 2.0, 'last.png')]} and r[1] == [], f'planted: many cuts that were refused stand before one that only ends straight: they do not take its place: {r}')
r = mending({'3': [(0.4, 'left', 'left'), (0.2, 'left', ''), (0.3, 'left', 'right')]}, [('3', 0.25, None, ''), ('3', 0.05, None, '')]); check(r[0] == {'3': [(50.0, 'other.png'), (51.0, 'other.png')]} and r[1] == [] and r[3][1:] == [('-other', [('3', 50.0), ('3', 51.0)]), ('-last', [('3', 2.0)])], f'planted: the edge of the film is in the body: the best other moment with a whole body: {r}')
r = mending({'3': [(0.4, 'left', 'left'), (0.3, 'right', 'right')]}); check(r[0] == {} and [(w_['step'], w_['used']) for w_ in r[1]] == [('portrait candidates', 'a cut-out that ends in a straight line')] and r[1][0]['why'].startswith('player 3 at 0.00 s: left'), f'planted: no moment has a whole body: the cut stays, and the list says it: {r}')
r = mending({'3': [(0.4, 'left', 'nothing')]}, [('3', 0.1, None, None)]); check(r[0] == {} and len(r[1]) == 1, f'planted: ffmpeg gives nothing: the cut stays, and the list says it: {r}'); r = mending({'3': [(0.4, 'left', '')]}, clip=True); check(r[0] == {} and len(r[1]) == 1 and r[2] == [], f'the picture of the clips is the whole film picture already: {r}')
r = mending({'3': [(0.4, 'both', 'left'), (0.3, 'right', 'right')]}); check(r[0] == {'3': [(0.0, 'again.png'), (1.0, '')]} and [w_['why'] for w_ in r[1]] == ['player 3 at 0.00 s: left; no other moment shows the whole body'], f'planted: two straight sides, and one when the picture is read again: the better cut is taken, and the list says the side that is left: {r}')
check(len(mending({'3': [(0.4, 'left', 'left')]}, [('3', 0.1, None, 'left')] * 20)[2]) == 1 + PS.OTHERS, 'not every moment of the film is cut out')
with tempfile.TemporaryDirectory() as td:          # the second call of cut_out: each row is cut, also wider, and no file of the first call goes
    old_run = PS.subprocess.run; seen_j = []
    def fake_more(c, **k): seen_j.append((os.path.basename(c[-1]), json.load(open(c[-1])))); return types.SimpleNamespace(stdout='', stderr='x', returncode=1)
    PS.subprocess.run = fake_more; rows_ = [{'k': '0', 't': 1.0, 'score': 0.5, 'face': _f, 'img': cv2.imencode('.png', _b[..., :3])[1]}]
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: PS.cut_out(td, 'm.json', rows_); PS.cut_out(td, 'm.json', rows_, '-again'); PS.cut_out(td, 'm.json', rows_, '-next'); [PS.cut_out(td, 'm.json', rows_, w_) for w_ in ('-other', '-last')]
    finally: PS.subprocess.run = old_run
    (n0, j0), (n1, j1), (n2, j2), *more_ = seen_j; check([(n_, j_[0]['every']) for n_, j_ in more_] == [('cut-jobs-other.json', True), ('cut-jobs-last.json', True)], f'for `mended` every picture is cut: {more_}'); check(n2 == 'cut-jobs-next.json' and j2[0]['k'] == '0' and j2[0]['every'] is False, f'planted: the next moments: a picture that cannot be the best is not cut, and the log knows the player: {j2}'); check((n0, n1) == ('cut-jobs.json', 'cut-jobs-again.json') and 'wides' not in j0[0] and j0[0]['k'] == '0' and 'every' not in j0[0] and j1[0]['k'] == '0' and j1[0]['every'] is True and j1[0]['wides'] == [*PS.WIDE, PS.WIDER] and j0[0]['img'] != j1[0]['img'] and j0[0]['out'] != j1[0]['out'], f'{seen_j}')
    check([(w_['step'], w_['used']) for w_ in ways(f_.getvalue())] == [('portraits', 'no cut-out of any player')] + [('portrait candidates', 'the cut-outs of before')] * 4, 'the second call that breaks takes no portrait away')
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
def refused_all(names='1', late=False, clip=None):
    """main() with a film: every cut of player 0 is refused, the first one of player 1 is good; late: the time ends when the next moments are read. clip: all next moments of player 0 are refused too, and portrait.py had a picture of the clips, whose cut is worth so much (None: there is no such picture; "shut": its eyes are closed). -> (did it stop, {player: the time of its portrait or None}, the steps of the ways out)"""
    d_ = tempfile.mkdtemp(dir=T); [json.dump(x_, open(f'{d_}/{n_}.json', 'w')) for n_, x_ in (('p', {k_: [{'hi': {'file': f'{k_}.jpg', 'face': [1, 1, 9, 9], 't': 77.0}, 'score': 0.5}] if clip is not None else [] for k_ in '01'}), ('f', {'0': [[1.0]], '1': [[1.0]]}), ('point-looks', {}), ('seen', {'rows': [], 'refs': {'0': [[1.0]], '1': [[1.0]]}}))]; import film_clips as FCL; left_ = iter('01')
    def rows_of(*a_): k_ = next(left_); return [{'k': k_, 't': float(n_), 'at': (10, 0, 50, 50), 'face': _f, 'score': 0.5, 'L': {'sharp': 1.0}, 'eyes': 0.3, 'like': 0.6, 'why': {}, 'img': b''} for n_ in range(PS.CUTS + 3)]
    def cut(M_, m_, R, more=''): [o_.update(cut={'file': 'c.png', 'face': _f, 'open': [False, False]}, cut_why={}, file='f.png', total=clip if o_.get('clip') else 0.4 if more and clip is None or o_['k'] == '1' else 0.0) for o_ in R]; more == '-clip' and tries_.append([o_['k'] for o_ in R])
    def again_(film, info, o, *a_):
        if late: raise PS.OutOfTime('portrait search: out of time')
        return dict(o)
    tries_ = refused_all.tries = []; keep = {(m, k): getattr(m, k) for m, k in ((PS, 'bursts'), (PS, 'scored'), (PS, 'cut_out'), (PS, 'read_again'), (PS, 'mended'), (PS, 'clip_shut'), (FCL, 'probe'))}; PS.clip_shut = lambda *a_: clip == 'shut'; was_, argv_ = sys.modules.get('rtmlib'), sys.argv; sys.modules['rtmlib'] = types.SimpleNamespace(RTMPose=lambda *a_, **k_: None); sys.argv = ['x', d_, f'{d_}/m.json', f'{d_}/p.json', 'film', f'{d_}/f.json']
    PS.bursts, PS.scored, PS.cut_out, PS.read_again, PS.mended, FCL.probe = rows_of, lambda r_: r_, cut, again_, lambda *a_: {}, lambda f: {'w': 3840, 'h': 2160}; os.environ.update(PORTRAIT_NAMES=names, SEARCH_SEEN=f'{d_}/seen.json')
    try:
        with contextlib.redirect_stdout(io.StringIO()) as f_: end_ = stops(PS.main)
    finally: [setattr(m, k, v) for (m, k), v in keep.items()]; sys.argv = argv_; sys.modules.pop('rtmlib'); was_ and sys.modules.update(rtmlib=was_); [os.environ.pop(q_, 0) for q_ in ('PORTRAIT_NAMES', 'SEARCH_SEEN')]
    return end_, {k: v[0]['hi']['t'] if v and v[0].get('cut') and v[0].get('from') == 'clips' else (v or [{}])[0].get('t') for k, v in json.load(open(f'{d_}/p.json')).items()}, [w_['why'] for w_ in ways(f_.getvalue()) if w_['used'].endswith('player 0')]
check(refused_all() == (False, {'0': float(PS.CUTS), '1': 0.0}, []), f'planted: all cuts of a player are refused: the search takes the next moment by itself: {refused_all()}')
check(refused_all(clip=0.3) == (False, {'0': 77.0, '1': 0.0}, []) and refused_all.tries == [['0']], f'planted: the next moments are refused too: then the picture of the clips is cut, of this player alone: {refused_all(clip=0.3)}')
check(refused_all(clip=0.0) == (False, {'0': None, '1': 0.0}, ['no picture of this player could be cut out']) and refused_all.tries == [['0']], f'planted: that cut has a second person: the icon: {refused_all(clip=0.0)}'); check(refused_all(clip='shut') == (False, {'0': None, '1': 0.0}, ['closed eyes in the clips and no better picture in the film']) and refused_all.tries == [], f'planted: closed eyes there: the icon: {refused_all(clip="shut")}')
check(refused_all(late=True) == (False, {'0': None, '1': 0.0}, ['no picture of this player could be cut out']) and refused_all('0', late=True)[:2] == (True, {'0': None, '1': None}), f'planted: the time ends there: with four sure names the other portraits stay and the racket stands for this player; without names the search stops: {refused_all(late=True)}')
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
line_ = 'FACES = ' + next(l_ for l_ in head.splitlines() if 'json.load(open(facesf))' in l_).partition('FACES = ')[2]; json.dump({'0': [{'no': 'why'}], '1': [{'f': 'a.jpg'}], '2': [], '3': None}, open(f'{T}/no.json', 'w')); g_ = {'json': json, 'facesf': f'{T}/no.json'}; exec(line_, g_); check(g_['FACES'] == {'0': [], '1': [{'f': 'a.jpg'}], '2': [], '3': []}, f'the other card has no picture of a player whose entry says why there is none: {g_["FACES"]}')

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
class P1:
    def __init__(s, half=80, has=True): s.has = has; s.ext = {'four': {'face': (half, 1.3 * half)}}
two = [P1(), P1()]; check(FC.beside_vs((1100, 1600), two, 1, 780, 1150) == (1230, 1600) and FC.beside_vs((300, 760), two, 0, 780, 1150) == (300, 700), 'wide: the inner face steps out from under VS, on both sides, and the outer player stays')
check(FC.beside_vs((1300, 1600), two, 1, 780, 1150) == (1300, 1600) and FC.beside_vs((300, 500), two, 0, 780, 1150) == (300, 500), 'a face that is clear of VS stays where it is')
check(FC.beside_vs((1100, 1300), two, 1, 780, 1150) == (1124, 1300) and FC.beside_vs((1200, 1300), [P1(), P1()], 1, 780, 1150) == (1200, 1300), 'it does not step into the face of the partner')
check(FC.beside_vs((1100, 1600), [P1(has=False), P1()], 1, 780, 1150) == (1100, 1600), 'a racket may stand behind VS')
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
# ---- the same card with a long arm to the outside: the partner is pushed to the middle, and the face there stays clear of VS
im, fb = body(down=600); h_, w_ = im.shape[:2]; far_ = np.zeros((h_, w_ + 500, 4), np.uint8); far_[:, :w_] = im; far_[330:380, w_ // 2:] = (60, 60, 230, 255); cv2.imwrite(f'{T}/portraits/a.png', im); cv2.imwrite(f'{T}/portraits/r.png', far_); cv2.imwrite(f'{T}/portraits/l.png', far_[:, ::-1])
arm_ = {k_: [{'cut': {'file': f'portraits/{f_}.png', 'face': b_, 'open': [False, False]}}] for k_, f_, b_ in (('0', 'l', [w_ + 500 - fb[0] - fb[2], *fb[1:]]), ('1', 'a', fb), ('2', 'a', fb), ('3', 'r', fb))}
c = FC.Card(w, FC.players_of(M, arm_), T, 1920, 1080, beat); seen_, old_d, old_p = [], FC.draw, FC.Player.draw
def spy_vs(cv_, sp_, x_, y_, s_=1.0, *a_, **k_):
    if sp_ is c.vs: i_ = sp_.ink(); seen_.append(('vs', x_ + (i_[0] - sp_.ax) * s_, x_ + (i_[2] - sp_.ax) * s_))
    return old_d(cv_, sp_, x_, y_, s_, *a_, **k_)
def spy_face(p_, cv_, tag, x_, y_, s_=1.0, **k_): f_ = p_.ext[tag]['face'][0] * s_; seen_.append(('face', x_ - f_, x_ + f_)); return old_p(p_, cv_, tag, x_, y_, s_, **k_)
FC.draw, FC.Player.draw = spy_vs, spy_face
try: c.frame(13.5 * beat)
finally: FC.draw, FC.Player.draw = old_d, old_p
v_ = next(q_ for q_ in seen_ if q_[0] == 'vs'); check(sum(q_[0] == 'face' for q_ in seen_) == 4 and all(q_[2] <= v_[1] or q_[1] >= v_[2] for q_ in seen_ if q_[0] == 'face'), f'wide, all four: no face under VS: {[tuple(round(z) if z != q_[0] else z for z in q_) for q_ in seen_]}')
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
# ---- the tall card: hair that stands high (and a racket): no head of the lower row over the divider or under VS, a plate is never away from its player; wide and tall: the four plates stand at one height
im, fb = body(down=600); cv2.rectangle(im, (150, 48), (250, 200), (150, 170, 200, 255), -1); os.makedirs(f'{T}/hair/portraits'); [cv2.imwrite(f'{T}/hair/portraits/{k_}.png', im) for k_ in '012']; D5 = {k_: [{'cut': {'file': f'portraits/{k_}.png', 'face': fb, 'open': [False, False]}}] for k_ in '012'}
for W, H in ((720, 1280), (1280, 720)):
    c = FC.Card(w, FC.players_of(M, D5), f'{T}/hair', W, H, beat); u_, tall = c.u, H > W; who_ = {id(p_): p_ for s_ in c.pl for p_ in s_}; of_ = {id(z): (p_, t_) for p_ in who_.values() for z, t_ in ((p_.big, 'duo'), (p_.small, 'four'))}; seen_, old_d, old_p = [], FC.draw, FC.Player.draw
    def spy_d(cv_, sp_, x_, y_, s_=1.0, *a_, **k_):
        i_ = sp_.ink()
        if id(sp_) in of_: seen_.append(('plate', of_[id(sp_)][0], x_, y_ + (cv_.__array_interface__['data'][0] - top_[0]) / cv_.strides[0]))
        if sp_ is c.vs: seen_.append(('vs', x_ + (i_[0] - sp_.ax) * s_, x_ + (i_[2] - sp_.ax) * s_, y_ + (i_[3] - sp_.ay) * s_))
        return old_d(cv_, sp_, x_, y_, s_, *a_, **k_)
    def spy_p(p_, cv_, tag, x_, y_, s_=1.0, **k_): seen_.append(('player', p_, x_, y_ - p_.ext[tag]['top'] * s_, y_ + p_.ext[tag]['face'][1] * s_, p_.ext[tag]['face'][0] * s_)); top_[0] = cv_.__array_interface__['data'][0]; return old_p(p_, cv_, tag, x_, y_, s_, **k_)
    FC.draw, FC.Player.draw = spy_d, spy_p; pics = {}; top_ = [0]
    try:
        for b_ in np.arange(4.0, 15.9, 0.1): seen_.clear(); c.frame(b_ * beat); pics[round(float(b_), 1)] = list(seen_)
    finally: FC.draw, FC.Player.draw = old_d, old_p
    heights = {b_: [q_[3] for q_ in v_ if q_[0] == 'plate'] for b_, v_ in pics.items() if 12.1 <= b_ < 14}
    if not tall: check(all(max(v_) - min(v_) < 0.5 for v_ in heights.values() if v_) and len(heights[13.5]) == 4, f'wide: the four plates always stand at one height: {[round(max(v_) - min(v_), 1) for v_ in heights.values() if v_]}'); continue
    far_ = lambda top_: types.SimpleNamespace(has=True, ext={'duo': {'top': top_ * u_, 'face': (90 * u_, 125 * u_), 'body': 700 * u_}}); y_ = [c.below(far_(q_), 'duo', c.ry[1], c.mid1 + c.strip) for q_ in (150, 260, 500)]; check(y_[0] == c.ry[1] < y_[1] < y_[2] and y_[2] + 125 * u_ < c.band - 60 * u_, f'low hair: the head stays in its place; an arm far over the head: the chin still stays over the lowest tape: {[round(q_ / u_) for q_ in y_]}')
    low2 = {id(c.pl[0][1]), id(c.pl[1][1])}; line_ = c.mid1 + c.strip; duo = [(b_, q_) for b_, v_ in pics.items() if b_ < 12 for q_ in v_ if q_[0] == 'player' and id(q_[1]) in low2 and q_[1].has]; check(len(duo) > 20 and min(q_[3] for _, q_ in duo) >= line_, f'planted: high hair: the lower head stays under the tape of the first row: {min(q_[3] for _, q_ in duo) / u_:.0f} and {line_ / u_:.0f}')
    under = [(b_, q_, z_) for b_, v_ in pics.items() if 12.7 <= b_ < 13.9 for z_ in v_ if z_[0] == 'vs' for q_ in v_ if q_[0] == 'player' and q_[1].side == 1 and q_[1].has]; check(len(under) >= 10 and all(q_[3] >= line_ and (q_[3] >= z_[3] or q_[2] - q_[5] >= z_[2] or q_[2] + q_[5] <= z_[1]) and q_[4] < c.band for _, q_, z_ in under), f'planted: nor under VS, and the chin is over the lowest tape: {[(round(q_[3] / u_), round(z_[3] / u_)) for _, q_, z_ in under][:3]}')
    away = [abs(q_[2] - z_[2]) / u_ for b_, v_ in pics.items() if b_ < 12 for q_ in v_ if q_[0] == 'plate' and id(q_[1]) in low2 for z_ in v_ if z_[0] == 'player' and z_[1] is q_[1]]; check(len(away) > 20 and max(away) < 60, f'planted: a player without a picture has a plate that is never away from the racket, also while both come in: {max(away):.0f} of 1080')
    for p_ in c.order[1]: gap = [(q_[2] - z_[2]) / u_ for b_, v_ in pics.items() if 12 <= b_ < 13.9 for q_ in v_ if q_[0] == 'plate' and q_[1] is p_ for z_ in v_ if z_[0] == 'player' and z_[1] is p_]; check(len(gap) > 15 and max(gap) - min(gap) < 20, f'planted: all four, the lower row: each plate comes in with its player and not after: {min(gap):.0f} to {max(gap):.0f} of 1080')
    b2_ = FC.T['a2'] - 0.2; early = [q_ for q_ in pics[round(b2_, 1)] if q_[0] == 'plate' and q_[1] is c.pl[0][1]]; check(len(early) == 1, f'planted: the plate of the lower player is there while the player comes in, before the beat: {len(early)}')
    first = {id(q_[1]) for q_ in pics[12.1] if q_[0] == 'plate'}; check(first == {id(p_) for p_ in c.pl[1]}, 'planted: all four: the plates of the lower row come with their players, before the plates of the upper row are up')
# ---- the tall card without names: the lower head just under VS, the chin over the words of a phone, and a cut-out that ends soon under the chin
def low_row(kind, bare, W=720, H=1280):
    """The lower row of the tall card with a cut-out of this kind for players 0, 1 and 3. -> [(size of the picture, player, its place, how high its hair goes, the lowest place of its chin, the end of its body)], the lowest row of VS, the divider, the tape; in rows of 1920, as drawn at the beats 11.9 and 13.8"""
    d_ = f'{T}/low-{kind}'; os.makedirs(f'{d_}/portraits', exist_ok=True); im_, f_ = body(down={'usual': 600, 'hair': 600, 'short': 262, 'chin': 235}[kind])
    if kind in ('hair', 'chin'): cv2.rectangle(im_, (150, 10 if kind == 'hair' else 60), (250, 200), (150, 170, 200, 255), -1)
    good_, gf_ = body(); cv2.imwrite(f'{d_}/portraits/a.png', im_); cv2.imwrite(f'{d_}/portraits/b.png', good_); E_ = {k_: [{'cut': {'file': f"portraits/{'b' if k_ == '2' else 'a'}.png", 'face': gf_ if k_ == '2' else f_, 'open': [False, False]}}] for k_ in '0123'}
    c = FC.Card(FC.words_without_names({**M, 'title_a': 'The Noras', 'title_b': 'The Toms', 'roster': {'names': names}}, '2026-12-19T17:20:00+0700') if bare else w, FC.unnamed(E_, [['0', '1'], ['2', '3']]) if bare else FC.players_of(M, E_), d_, W, H, beat); u_ = c.u; out_, vs_ = [], []; old_d, old_p = FC.draw, FC.Player.draw
    def spy_d(cv_, sp_, x_, y_, s_=1.0, *a_, **k_): sp_ is c.vs and at_[0] > 13 and vs_.append((y_ + (sp_.ink()[3] - sp_.ay) * s_) / u_); return old_d(cv_, sp_, x_, y_, s_, *a_, **k_)
    def spy_p(p_, cv_, tag, x_, y_, s_=1.0, **k_):
        if p_ in (c.pl[1] if tag == 'four' else c.pl[1][1:]): e_ = p_.ext[tag]; out_.append((tag, 'ab'[p_ is c.pl[1][0]], y_ / u_, (y_ - e_['top'] * s_) / u_, (c.low[tag, id(p_)] + 1.035 * e_['face'][1]) / u_ + 19, (y_ + e_['body'] * s_) / u_, 2 * e_['face'][1] / u_))
        return old_p(p_, cv_, tag, x_, y_, s_, **k_)
    FC.draw, FC.Player.draw = spy_d, spy_p; at_ = [0]
    try:
        for at_[0] in (11.8, 13.8): c.frame(at_[0] * beat)
    finally: FC.draw, FC.Player.draw = old_d, old_p
    low_row.c = c; return out_, max(vs_), (c.mid1 + c.strip) / u_, c.band / u_
r_, v_, line_, band_ = low_row('usual', True); q_ = [x_ for x_ in r_ if x_[0] == 'four']; check(len(q_) == 2 and all(0 <= x_[3] - v_ < 40 for x_ in q_), f'planted: without names VS stands higher, and the lower heads stand just under it, not further down: hair {[round(x_[3]) for x_ in q_]}, VS down to {v_:.0f}')
for kind_ in ('usual', 'hair', 'short'): r_, v_, line_, band_ = low_row(kind_, True); check(len(r_) == 3 and all(x_[4] <= hi_ + 1 and x_[5] >= band_ for x_ in r_), f'planted: without names, {kind_}: each chin of the lower row stays over the words of a phone ({hi_}), and the body goes down to behind the tape: {[round(x_[4]) for x_ in r_]} {[round(x_[5]) for x_ in r_]}')
c = low_row.c; up_ = types.SimpleNamespace(has=True, ext={'four': {'top': 600 * c.u, 'face': (90 * c.u, 125 * c.u), 'body': 700 * c.u}}); chin_ = c.below(up_, 'four', c.fr[1], c.mid1 + c.strip) / c.u + 1.035 * 125 + 19; check(hi_ - 5 < chin_ <= hi_ + 1, f'planted: without names, an arm far over the head: the chin comes to the words of a phone and not into them: {chin_:.0f}, {hi_}')
for bare_ in (False, True):
    for kind_ in ('short', 'chin'): r_, v_, line_, band_ = low_row(kind_, bare_); check(len(r_) == 3 and all(x_[3] >= line_ - 1 and x_[5] >= band_ and (x_[0] == 'duo' or x_[1] == 'b' or x_[3] >= v_ - 1) for x_ in r_), f"planted: {'without' if bare_ else 'with'} names, a cut-out that ends soon under the chin ({kind_}): the head does not stand over the divider or behind VS, and nobody floats over the tape: hair {[round(x_[3]) for x_ in r_]}, the divider {line_:.0f}, VS {v_:.0f}, the body {[round(x_[5]) for x_ in r_]}")
# ---- the tall card: the two heads of a row stand on one line. First the rule alone (rows of 1920 on the card without names: the tape at 1690, the words of a phone from 1570), then the cards as they are drawn
one_ = lambda top_, face_, body_, has_=True: types.SimpleNamespace(has=has_, open=(False, False), ext={'four': {'top': top_ * c.u, 'face': (0.9 * face_ * c.u, face_ * c.u), 'body': body_ * c.u, 'arms': (150 * c.u, 150 * c.u), 'shoulders': (150 * c.u, 150 * c.u)}}); under_ = lambda p_, x_: 1000 * c.u
def rows_of(*pls_): ys_, good_ = c.lower(pls_, (0, 0), under_); return [round(y_ / c.u) for y_ in ys_], good_, round(c.smaller(pls_, under_), 2)
low_hair, tall_hair, big_, arm_ = one_(192, 107.5, 900), one_(300, 107.5, 900), one_(292, 172, 371), one_(560, 107.5, 900)
for what_, pls_, want_ in (('tall hair on one side: both stand where it needs', (tall_hair, low_hair), ([1330, 1330], True, 1.0)), ('and in the other order', (low_hair, tall_hair), ([1330, 1330], True, 1.0)),
                           ('beside a racket the face keeps its place and the racket does not move', (tall_hair, one_(300, 107.5, 900, False)), ([1330, 1180], True, 1.0)), ('also a face that stands lower than the racket could', (arm_, one_(292, 172, 371, False)), ([1440, 1180], True, 1.0)),
                           ('the chin of the larger face would go into the words of a phone: both smaller, no more than is needed', (one_(389, 107.5, 900), big_), ([1373, 1373], False, 0.91)), ('and that far', (one_(460, 107.5, 900), big_), ([1373, 1373], False, 0.81)),
                           ('an arm far over the head: nobody is made small for it, and both chins are good', (arm_, big_), ([1373, 1373], False, 1.0)), ('a short body still goes down to behind the tape, and smaller would only take it lower', (arm_, one_(200, 131, 285)), ([1417, 1417], False, 1.0)),
                           ('a very large face: its chin stays over the tape', (tall_hair, one_(320, 310, 900)), ([1225, 1225], False, 0.84)), ('nobody has moved: nobody is made smaller', (one_(150, 107.5, 900), one_(200, 380, 900)), ([1180, 1180], True, 1.0)), ('and it does not go up from its place', (tall_hair, one_(390, 380, 900)), ([1180, 1180], False, 1.0))):
    got_ = rows_of(*pls_); check(all(abs(a_ - b_) <= 1 for a_, b_ in zip(got_[0], want_[0])) and got_[1:] == want_[1:], f'planted: one line for a row, {what_}: {got_}, {want_}')
def drawn(kinds_, bare, W=720, H=1280):
    """The card with a cut-out of these kinds for the players 0 to 3 (0 and 1 in the upper row), as drawn at the beat 13.8. -> (the card, [(the place of the face, its height, its lowest chin, the end of the body) of each player], in rows of 1080 x 1920 or 1920 x 1080). VS covers the same place with every font here: with a wide font it stands over the lower heads, with a narrow one between them, and then nothing has to move"""
    d_ = f'{T}/level'; os.makedirs(f'{d_}/portraits', exist_ok=True); E_ = {}
    for n_, kind_ in enumerate(kinds_):
        im_, f_ = body(down=262 if kind_ == 'short' else 600); im_ = np.vstack([np.zeros((200, *im_.shape[1:]), np.uint8), im_]); f_ = [f_[0], f_[1] + 200, *f_[2:]]
        if kind_ in ('hair', 'arm'): x_, y_ = ((150, 165) if kind_ == 'hair' else (330, 5)); cv2.rectangle(im_, (x_, y_), (x_ + (100 if kind_ == 'hair' else 40), 420), (150, 170, 200, 255), -1)
        cv2.imwrite(f'{d_}/portraits/{kind_}.png', im_); E_[str(n_)] = [{'cut': {'file': f'portraits/{kind_}.png', 'face': f_, 'open': [False, False]}}] if kind_ else []
    c = FC.Card(w0 if bare else w, FC.unnamed(E_, [['0', '1'], ['2', '3']]) if bare else FC.players_of(M, E_), d_, W, H, beat); u_, at_, old_p = c.u, {}, FC.Player.draw
    def spy_p(p_, cv_, tag, x_, y_, s_=1.0, **k_): at_[id(p_)] = y_ / u_, 2 * p_.ext[tag]['face'][1] / u_, (y_ + 1.035 * p_.ext[tag]['face'][1]) / u_ + 19, (y_ + p_.ext[tag].get('body', 0) * s_) / u_; return old_p(p_, cv_, tag, x_, y_, s_, **k_)
    FC.Player.draw = spy_p
    try: c.frame(13.8 * beat)
    finally: FC.Player.draw = old_p
    return c, [at_[id(p_)] for s_ in c.pl for p_ in s_]
vs_box_, FC.Card.vs_box = FC.Card.vs_box, lambda s_, x_, y_: (x_ - 262 * s_.u, y_ - 153 * s_.u, x_ + 273 * s_.u, y_ + 165 * s_.u)
c, q_ = drawn(('short', 'usual', 'hair', 'short'), True); check(abs(q_[0][0] - q_[1][0]) < 0.5 and abs(q_[2][0] - q_[3][0]) < 0.5 and q_[0][0] > c.fr[0] / c.u + 20, f'planted: without names, a short cut-out beside a usual one, and tall hair beside a short cut-out: the heads of each row are on one line: {[round(x_[0]) for x_ in q_]}')
keep_, FC.LEAST_BOTH = FC.LEAST_BOTH, 1.0
try: _, full_ = drawn(('short', 'usual', 'hair', 'short'), True)
finally: FC.LEAST_BOTH = keep_
k_ = [a_[1] / b_[1] for a_, b_ in zip(q_[2:], full_[2:])]; check([a_[1] for a_ in q_[:2]] == [b_[1] for b_ in full_[:2]] and 0.8 <= k_[0] < 0.98 and abs(k_[0] - k_[1]) < 0.01, f'planted: the lower row does not fit over the words of a phone, so both are smaller by one factor: {k_}'); check(max(x_[2] for x_ in q_[2:]) <= FC.SAFE[1] + 2 and min(x_[3] for x_ in q_[2:]) >= c.band / c.u, f'both chins over the words of a phone, both bodies behind the tape: {q_[2:]}')
check(np.allclose(c.xfour[1], FC.row(c.order[1], 'four', 0, c.W, c.W, 10 * c.u, c.u)), 'smaller players share the room anew'); check(abs(c.chin / c.u - max(x_[0] + x_[1] / 2 for x_ in q_[:2])) < 1.5, 'GAME ON goes under the lowest chin of the upper row')
for bare_ in (False, True):
    for other_ in ('hair', 'arm', 'short'): c, q_ = drawn(('usual', 'usual', 'usual', other_), bare_); check(abs(q_[2][0] - q_[3][0]) < 0.5 and max(x_[2] for x_ in q_[2:]) <= min(FC.SAFE[1] + 2, c.band / c.u) and min(x_[3] for x_ in q_[2:]) >= c.band / c.u and q_[0][0] == q_[1][0], f"planted: {'without' if bare_ else 'with'} names, {other_} on one side of the lower row: one line, both chins good: {[tuple(round(v_) for v_ in x_) for x_ in q_[2:]]}")
c, q_ = drawn(('short', '', 'hair', ''), False); f_ = c.pl[0][0], c.pl[1][0]; check(abs(q_[1][0] - q_[3][0] + (c.fr[1] - c.fr[0]) / c.u) < 0.5 and q_[0][0] > q_[1][0] + 20 and q_[2][0] > q_[3][0] + 20 and abs(q_[0][0] - q_[1][0] - (c.under(f_[0], 'four', c.fr[0]) - c.fr[0]) / c.u) < 0.5, f'planted: a face beside a racket: the face keeps its own place and the racket does not move: {[round(x_[0]) for x_ in q_]}')
c, q_ = drawn(('short', 'usual', 'hair', 'arm'), False, 1280, 720); check(max(x_[0] for x_ in q_) - min(x_[0] for x_ in q_) < 0.5, f'wide: all four heads are on one line: {[round(x_[0]) for x_ in q_]}')
FC.Card.vs_box = vs_box_
# ---- the tall card with players who lean: the face stands at one side of the picture. The name is under the picture, and VS is on nobody's hair (29 December 2026)
def lean(hair, w_=420, h_=900):
    """A made-up cut-out: the face near the left side, the shoulders far to the right. hair: how far it goes up over the face."""
    z = np.zeros((h_, w_, 4), np.uint8); cv2.ellipse(z, (110, 200), (55, 60 + hair), 0, 0, 360, (120, 150, 200, 255), -1); z[260:, 60:400] = (90, 160, 90, 255); return z, [60, 140, 100, 120]
os.makedirs(f'{T}/lean/portraits', exist_ok=True)
for hair in (20, 70):
    im, fb = lean(hair); [cv2.imwrite(f'{T}/lean/portraits/{k_}.png', im) for k_ in '0123']; D5 = {k_: [{'cut': {'file': f'portraits/{k_}.png', 'face': fb, 'open': [False, False]}}] for k_ in '0123'}
    c = FC.Card(w, FC.players_of(M, D5), f'{T}/lean', 720, 1280, beat); u_ = c.u; y_, s_ = c.vs_at; k_ = s_ * 1.03; i_ = c.vs.ink(); vs_ = [360 + 8 * u_ + (i_[0] - c.vs.ax) * k_, y_ + (i_[1] - c.vs.ay) * k_, 360 + 8 * u_ + (i_[2] - c.vs.ax) * k_, y_ + (i_[3] - c.vs.ay) * k_]
    def heads_in(box, side, at_=None):          # the pixels of a head of this row that are under VS, from the drawn size and place of the players (or as if they stood at at_)
        n_ = 0
        for p_, x_ in zip(c.order[side], c.xfour[side]):
            sp = p_.sp['four'][0]; Y = at_ or c.low_at(p_, 'four'); X0, Y0 = x_ - sp.ax, Y - sp.ay; r0, r1 = (0, sp.ay) if side else (sp.ay - p_.ext['four']['face'][1], sp.ay + p_.ext['four']['face'][1])
            q_ = sp.a[int(max(r0, box[1] - Y0)):int(max(0, min(r1, box[3] - Y0))), int(max(0, box[0] - X0)):int(max(0, box[2] - X0)), 3]; n_ += int((q_ > 0.5).sum())
        return n_
    old_ = [vs_[0], c.mid1 + c.strip + (i_[1] - c.vs.ay) * 0.62 * 1.03, vs_[2], c.mid1 + c.strip + (i_[3] - c.vs.ay) * 0.62 * 1.03]
    check(heads_in(vs_, 1) == heads_in(vs_, 0) == 0 and 0.4 <= s_ <= 0.62, f'hair of {hair}: VS is on no head: {vs_} {s_}'); check(hair == 20 or heads_in(old_, 1, c.fr[1]) > 50, 'planted: with the heads on their first row it would be on the hair of the lower row')
    check(vs_ == old_ and min(c.low_at(p_, 'four') for p_ in c.order[1]) > c.fr[1] + 40 * u_, f'the heads make room, so VS stands at its usual place in its usual size: {vs_} {old_}')
    got_ = plates_of(c, 13.8); check(len(got_) == 4, len(got_))
    for (side_, n_), sp_, x_, _, _ in got_:
        p_ = c.pl[side_][n_]; j_ = c.order[side_].index(p_); f_ = c.xfour[side_][j_]; l_, r_ = p_.ext['four']['arms']; want_ = (max(0, f_ - l_) + min(720, f_ + r_)) / 2
        if side_: check(abs(x_ - want_) <= 12 * u_ and abs(want_ - f_) > 30 * u_, f'the name in the lower row is under the picture, not under the face: {x_:.0f}, picture {want_:.0f}, face {f_:.0f}')
    x0_, x1_ = sorted((x_, sp_.w) for (side_, _), sp_, x_, _, _ in got_ if side_); check(x1_[0] - x0_[0] >= (x0_[1] + x1_[1]) / 2, 'two names of a row do not touch')
    (_, sp_, x_, _, _), = [q_ for q_ in plates_of(c, 5.3) if q_[0] == (0, 0)]; p_ = c.pl[0][0]; l_, r_ = p_.ext['duo']['arms']; f_ = c.xduo[0][0]; check(abs(x_ - np.clip((max(0, f_ - l_) + min(720, f_ + r_)) / 2, sp_.w / 2 + 30 * u_, 720 - sp_.w / 2 - 30 * u_)) <= 16 * u_, f'and with one player on each tape: {x_}')
# ---- hair or a racket so high that it goes behind the tape of the first row: the card does not show it there, so VS stays large and off every face
def rows_under(sp_, x_, y_, box):
    """The pixels of a player at x_, y_ inside a box of the picture."""
    X0, Y0 = x_ - sp_.ax, y_ - sp_.ay; return int((sp_.a[int(max(0, box[1] - Y0)):int(max(0, box[3] - Y0)), int(max(0, box[0] - X0)):int(max(0, box[2] - X0)), 3] > 0.5).sum())
def vs_box(c, y_, s_): k_, i_ = s_ * 1.03, c.vs.ink(); return [360 + 8 * c.u + (i_[0] - c.vs.ax) * k_, y_ + (i_[1] - c.vs.ay) * k_, 360 + 8 * c.u + (i_[2] - c.vs.ax) * k_, y_ + (i_[3] - c.vs.ay) * k_]
im, fb = lean(20); im = np.vstack([np.zeros((100, *im.shape[1:]), np.uint8), im]); im[:300, 150:230] = (90, 90, 90, 255); os.makedirs(f'{T}/high/portraits', exist_ok=True); [cv2.imwrite(f'{T}/high/portraits/{k_}.png', im) for k_ in '0123']
D6 = {k_: [{'cut': {'file': f'portraits/{k_}.png', 'face': [fb[0], fb[1] + 100, *fb[2:]], 'open': [False, False]}}] for k_ in '0123'}; c = FC.Card(w, FC.players_of(M, D6), f'{T}/high', 720, 1280, beat); y0_ = c.mid1 + c.strip
over_ = max(p_.sp['four'][0].ay - p_.sp['four'][0].ink()[1] for p_ in c.order[1]); check(max(c.low_at(p_, 'four') for p_ in c.order[1]) - over_ < y0_ - 40 * c.u, 'the racket goes behind the tape'); box = vs_box(c, *c.vs_at)
chins = [(x_, c.low_at(p_, 'four') + p_.ext['four']['face'][1], p_.ext['four']['face'][0]) for p_, x_ in zip(c.order[0], c.xfour[0])]
check(c.vs_at[1] >= 0.6 and all(box[1] >= y_ or box[0] >= x_ + f_ or box[2] <= x_ - f_ for x_, y_, f_ in chins) and y0_ - 20 * c.u <= box[3] <= y0_, f'VS is large, under the chins and right over the edge of the tape: {box} {chins} {c.vs_at}')
real_ = c.low_at; c.low_at = lambda p_, tag: 640 * c.u if p_ in c.order[0] else real_(p_, tag); y_, s_ = c.vs_place(); c.low_at = real_; chin_ = 640 * c.u + max(p_.ext['four']['face'][1] for p_ in c.order[0]); check(s_ <= 0.41 and vs_box(c, y_, s_)[1] >= chin_, f'no room at all: VS is small, and still under the chin: {vs_box(c, y_, s_)} {chin_}')
# ---- VS is the last check on the pixels: two players who lean to the middle, cut by the edge of the film. The faces stand beside VS, so no head goes down for it, and the hair is in the columns of VS
def leaners(top_, D_=None):
    """The tall card with hair that flies to the middle, from the row top_ of the cut-out on (the middle of the face is the row 200)."""
    im_, f_ = lean(20); im_[top_:260, 150:400] = (120, 150, 200, 255); d_ = f'{T}/leaners-{top_}'; os.makedirs(f'{d_}/portraits', exist_ok=True); cv2.imwrite(f'{d_}/portraits/0.png', im_); cv2.imwrite(f'{d_}/portraits/1.png', im_[:, ::-1]); g_ = [420 - f_[0] - f_[2], *f_[1:]]
    return FC.Card(w, FC.players_of(M, D_ or {k_: [{'cut': {'file': f'portraits/{int(k_) % 2}.png', 'face': (f_, g_)[int(k_) % 2], 'open': [k_ in '02', k_ in '13']}}] for k_ in '0123'}), d_, 720, 1280, beat)
def hair_in(c, box): return sum(rows_under(p_.sp['four'][0], x_, c.low_at(p_, 'four'), box) for p_, x_ in zip(c.order[1], c.xfour[1]))
c = leaners(110); u_ = c.u; y0_ = c.mid1 + c.strip; usual_ = vs_box(c, y0_, FC.VS); f_ = [(x_ - 1.2 * p_.ext['four']['face'][0], x_ + 1.2 * p_.ext['four']['face'][0]) for p_, x_ in zip(c.order[1], c.xfour[1])]
check(f_[0][1] < usual_[0] and f_[1][0] > usual_[2] and all(c.low_at(p_, 'four') < c.fr[1] + 1 for p_ in c.order[1]) and hair_in(c, usual_) > 500, f'planted: the faces stand beside VS and on their first row, and VS at its usual place is on the hair: {f_} {usual_} {hair_in(c, usual_)}')
check(c.vs_at[0] < y0_ - 10 * u_ and hair_in(c, vs_box(c, *c.vs_at)) == 0 and vs_box(c, *c.vs_at)[1] > max(c.low_at(p_, 'four') + p_.ext['four']['face'][1] for p_ in c.order[0]), f'so VS goes higher, off the hair and under the chins of the upper row: {c.vs_at} {y0_}')
keep_ = c.low; low2 = {('four', id(p_)) for p_ in c.order[1]}; down = lambda v_: {k_: y_ + v_ * (k_ in low2) for k_, y_ in keep_.items()}
for v_ in range(400):          # the first place of the heads where the hair is out of VS, and a little more
    c.low = down(v_)
    if hair_in(c, usual_) == 0: break
c.low = down(v_ + 5 * u_)
check(c.vs_place() == (y0_, FC.VS), f'hair just under VS, and not in it: VS stays, at its usual place and size: {c.vs_place()}'); c.low = keep_
seen_, old_d = [], FC.draw; FC.draw = lambda cv_, sp_, x_, y_, s_=1.0, *a_, **k_: (sp_ is c.vs and seen_.append((y_, s_)), old_d(cv_, sp_, x_, y_, s_, *a_, **k_))[1]
try: c.vs_at = c.vs_at[0], 0.5; c.frame(13.9 * beat)
finally: FC.draw = old_d
check(len(seen_) == 1 and abs(seen_[0][0] - c.vs_at[0]) < 3 * u_ and abs(seen_[0][1] - 0.5) < 0.02, f'and it is drawn where the check puts it, in that size: {seen_} {c.vs_at}')
# ---- a plate reads the last size and place of its player: one who was made smaller, and one who moved for the partner
im, fb = lean(20); im = np.vstack([np.zeros((200, *im.shape[1:]), np.uint8), im]); fb = [fb[0], fb[1] + 200, *fb[2:]]; os.makedirs(f'{T}/less/portraits', exist_ok=True); short_ = im[:620].copy(); short_[190:400, 80:140] = (120, 150, 200, 255); [cv2.imwrite(f'{T}/less/portraits/{k_}.png', z_) for k_, z_ in (('0', im), ('1', im), ('2', short_), ('3', im))]; made_, old_m = [], FC.Player.make
FC.Player.make = lambda p_, z_: (made_.append((p_.name, *z_)), old_m(p_, z_))[1]
try: c = FC.Card(w, FC.players_of(M, {k_: [{'cut': {'file': f'portraits/{k_}.png', 'face': fb, 'open': [False, False]}}] for k_ in '0123'}), f'{T}/less', 720, 1280, beat)
finally: FC.Player.make = old_m
check(any(len(q_) == 2 and q_[1] == 'four' for q_ in made_), f'a player with a short cut-out is made anew for the picture of all four: {made_}'); u_ = c.u; got_ = {q_[0]: q_[2] for q_ in plates_of(c, 13.8)}
for side_, s_ in enumerate(c.order):
    want_ = FC.under_pictures(s_, c.xfour[side_], 'four', ((0, 720), (0, 720)) if side_ else ((0, 360 - 170 * u_), (360 + 185 * u_, 720)), u_); check(all(abs(got_[side_, c.pl[side_].index(p_)] - v_) < 14 * u_ for p_, v_ in zip(s_, want_)), f'each small plate is under the player as drawn, side {side_}: {got_} {want_}')
# ---- the upper plate of a pair goes to the middle of its picture, and not further behind the hair of the player under it than the place under the face
for card_, D_ in (('lean', D5), ('high', D6)):
    c = FC.Card(w, FC.players_of(M, D_), f'{T}/{card_}', 720, 1280, beat); u_ = c.u; p_, q_ = c.pl[0]; n_ = p_.big; i_ = n_.ink(); y_ = c.mid1 + c.strip / 2 + 3 * u_; f_ = c.xduo[0][0]; fit_ = lambda v: float(np.clip(v, n_.w / 2 + 30 * u_, 720 - n_.w / 2 - 30 * u_)); X0, X = fit_(f_), fit_(FC.middle(p_, 'duo', f_, 0, 720))
    behind = lambda v: rows_under(q_.sp['duo'][0], c.xduo[0][1], c.low_at(q_, 'duo'), (v + i_[0] - n_.ax, y_ + i_[1] - n_.ay, v + i_[2] - n_.ax, y_ + i_[3] - n_.ay)); got_ = c.off_the_hair(0, n_, X, X0, y_); drawn_ = [z[2] for z in plates_of(c, 7.0) if z[0] == (0, 0)]
    check(min(X, X0) - 1 <= got_ <= max(X, X0) + 1 and behind(got_) <= behind(X0) + 60 and len(drawn_) == 1 and abs(drawn_[0] - got_) <= 16 * u_, f'{card_}: the upper plate: {X0:.0f} under the face, {X:.0f} under the picture, {got_:.0f} drawn at {drawn_}: behind the hair {behind(X0)}, {behind(X)}, {behind(got_)}')
    if card_ == 'high': check(behind(X) > behind(X0) + 200 and got_ != X and behind(got_ + (X - X0) / 20) > behind(X0), f'planted: under its picture it would go behind the racket: {behind(X0)} {behind(X)}, and it stands as near to it as it can')
# ---- the wide card of four: each name under the middle of its picture, and long names do not lie on each other
for name_, W_, H_ in (('Nora', 1280, 720), ('Alexandrina Maximiliana', 1280, 720), ('Maximiliano Wolfganghausen-Warmenstr', 1920, 1080), ('W' * 36, 1920, 1080)):
    c = FC.Card(w, [[dict(p_, name=name_) for p_ in s_] for s_ in FC.players_of(M, D5)], f'{T}/lean', W_, H_, beat); u_ = c.u; got_ = sorted((x_, sp_.w, side_, n_) for (side_, n_), sp_, x_, _, _ in plates_of(c, 13.8)); check(len(got_) == 4, got_)
    check(all(b_[0] - a_[0] >= (a_[1] + b_[1]) / 2 for a_, b_ in zip(got_, got_[1:])) and got_[0][0] - got_[0][1] / 2 >= 0 and got_[3][0] + got_[3][1] / 2 <= W_, f'wide, {name_}: no plate lies on another one or over the edge: {got_}')
    for x_, w_, side_, n_ in got_:
        p_ = c.pl[side_][n_]; f_ = c.xfour[side_][c.order[side_].index(p_)]; l_, r_ = p_.ext['four']['arms']; a_, b_ = (0, W_ / 2) if side_ == 0 else (W_ / 2, W_); want_ = (max(a_, f_ - l_) + min(b_, f_ + r_)) / 2; (x2_, w2_), = [(q_[0], q_[1]) for q_ in got_ if q_[2] == side_ and q_[3] != n_]; full_row = abs(abs(x_ - x2_) - (w_ + w2_) / 2 - 20 * u_) < 1 and (x_ - want_) * (x_ - x2_) > 0          # VS moves the inner face to the partner (beside_vs): when the pictures are nearer than two plates, the plates go apart, by no more than their space
        at_net = (want_ - x_) * (0.5 - side_) > 0 and abs(x_ - c.off_the_net(p_.small, side_, c.plate_y, 8 * u_)) < 1.5          # the picture goes over the net and its plate does not
        check(name_ != 'Nora' or abs(x_ - want_) <= 14 * u_ or full_row or at_net, f'wide: under the middle of the picture: {x_:.0f} {want_:.0f}, face {f_:.0f}, the other plate {x2_:.0f}')
for n_ in (7, 11):          # names of several lengths, because a name gets smaller in steps
    c = FC.Card(w, [[dict(p_, name='W' * (n_ + 2 * i_ + j_)) for j_, p_ in enumerate(s_)] for i_, s_ in enumerate(FC.players_of(M, D5))], f'{T}/lean', 1280, 720, beat); wide_ = [round(p_.small.w / c.u) for s_ in c.pl for p_ in s_]; check(max(wide_) <= 450, f'wide: a long name leaves 30 of its quarter of 480 free, so two of them and their space fit in a half: {wide_}')
im, fb = lean(20, 920); im[260:, 60:900] = (90, 160, 90, 255); os.makedirs(f'{T}/broad/portraits', exist_ok=True); [cv2.imwrite(f'{T}/broad/portraits/{k_}.png', im) for k_ in '0123']
c = FC.Card(w, [[dict(p_, name='Alexandrina Maximiliana') for p_ in s_] for s_ in FC.players_of(M, D5)], f'{T}/broad', 1280, 720, beat); ends_ = [(x_ - p_.small.w / 2, x_ + p_.small.w / 2) for q_, s_ in zip(c.plates, c.order) for x_, p_ in zip(q_, s_)]
check(ends_[1][1] <= 640 - 19 * c.u and ends_[2][0] >= 640 + 19 * c.u, f'wide: pictures broader than their half: the names of a pair stay in its half: {ends_}')
# ---- the wide card of four: no small plate on the net between the pairs. The net is taken from the drawing, on black and on white, and so is each plate
def inked(f, W, H):
    """The pixels that f(picture) changes."""
    out = np.zeros((H, W), bool)
    for v_ in (0.0, 1.0): q_ = np.full((H, W, 3), v_, np.float32); f(q_); out |= (abs(q_ - v_) > 2e-3).any(2)
    return out
def net_and_plates(c, b, W, H):
    """-> (the net of the picture at the beat b, {(side, place in the row): (the sprite, x, y)})"""
    nets, real_ = [], FC.FO.Card.net; c.net = lambda cv_, *a_: (nets.append(a_), real_(c, cv_, *a_))[1]
    try: got = plates_of(c, b)
    finally: del c.net
    return inked(lambda q_: real_(c, q_, *nets[-1]), W, H), {(s_, c.order[s_].index(c.pl[s_][i_])): (sp_, x_, y_) for (s_, i_), sp_, x_, y_, _ in got}
long_ = 'Alexandrina Maximiliana'
for kind_, four_, W_, H_ in (('short', ('Bo', 'Al', 'Ed', 'Cy'), 1280, 720), ('long', (long_,) * 4, 1920, 1080), ('one long, inside', ('Bo', long_, long_, 'Bo'), 1280, 720), ('one long, outside', (long_, 'Bo', 'Bo', long_), 1280, 720)):
    s_ = FC.players_of(M, D5); order_ = FC.Card(w, s_, f'{T}/lean', W_, H_, beat).order; at_ = {p_.name: four_[2 * i_ + j_] for i_, z_ in enumerate(order_) for j_, p_ in enumerate(z_)}; c = FC.Card(w, [[dict(p_, name=at_[p_['name']]) for p_ in z_] for z_ in s_], f'{T}/lean', W_, H_, beat); u_ = c.u
    full_ = {n_: FC.fit_slab(n_.upper(), 95 * u_, W_ / 4 - 30 * u_, FC.LIME, FC.INK).w for n_ in four_}; net_, got_ = net_and_plates(c, 13.8, W_, H_); wide_ = {k_: v_[0].w for k_, v_ in got_.items()}
    grow_ = lambda far: cv2.dilate(net_.astype(np.uint8), np.ones((1, 2 * round(far * u_) + 1), np.uint8)) > 0; on_ = {k_: int((inked(lambda q_: FC.draw(q_, *v_), W_, H_) & grow_(5)).sum()) for k_, v_ in got_.items()}
    check(net_[H_ - 60].sum() > 100 * u_ and len(got_) == 4 and max(on_.values()) == 0, f'{kind_}: each plate is off the net, with a small space: {on_}')
    ends_ = [[(got_[i_, j_][1] - wide_[i_, j_] / 2, got_[i_, j_][1] + wide_[i_, j_] / 2) for j_ in (0, 1)] for i_ in (0, 1)]; check(all(z_[1][0] - z_[0][1] >= 19 * u_ for z_ in ends_) and ends_[0][0][0] >= 19 * u_ and ends_[1][1][1] <= W_ - 19 * u_, f'{kind_}: two plates of a pair keep their space, and the space at the edge: {ends_}')
    inner_ = got_[0, 1]; stop_ = W_ / 2 - 20 * u_ - inner_[0].w / 2; there_ = int((inked(lambda q_: FC.draw(q_, inner_[0], stop_, inner_[2]), W_, H_) & net_).sum()); check(there_ > 500 * u_, f'planted: {kind_}: at the old limit, the middle of the picture, the plate lies on the net: {there_}')
    if kind_ == 'short': check(all(wide_[i_, j_] == full_[four_[2 * i_ + j_]] for i_, j_ in wide_), f'short names keep their size: {wide_} {full_}')
    if kind_ == 'long':
        room_ = ends_[0][1][1] - 40 * u_; old_ = FC.under_pictures(c.order[0], c.xfour[0], 'four', ((0, W_ / 2),) * 2, u_); lies_ = int((inked(lambda q_: FC.draw(q_, inner_[0], old_[1], inner_[2]), W_, H_) & net_).sum()); check(lies_ > 500 * u_, f'planted: with the old limits the plate goes onto the net: {lies_}')
        check(wide_[0, 0] < full_[long_] and wide_[0, 1] < full_[long_] and 0.86 * room_ < wide_[0, 0] + wide_[0, 1] <= room_ + 1, f'two long names do not fit beside the net, so they get smaller, and no more than they must: {wide_} {full_} {room_}')
        for b_ in (12.3, 12.4, 12.5, 12.6, 12.7, 14.0, 14.05, 14.1, 14.2, 14.3): net_, got_ = net_and_plates(c, b_, W_, H_); on_ = {k_: int((inked(lambda q_: FC.draw(q_, *v_), W_, H_) & net_).sum()) for k_, v_ in got_.items()}; check(max(on_.values(), default=0) == 0, f'not while the plates come up, and not while the picture shakes: beat {b_}: {on_}')
    if kind_.startswith('one'): check(all(wide_[i_, j_] == full_['Bo'] for i_, j_ in wide_ if four_[2 * i_ + j_] == 'Bo'), f'{kind_}: a long name does not make the short one smaller: {wide_} {full_}')
c = FC.Card(w, FC.players_of(M, D5), f'{T}/lean', 1280, 720, beat); u_ = c.u; net_, _ = net_and_plates(c, 13.8, 1280, 720)
for i_, half_ in ((0, (0, 640)), (1, (640, 1280))):          # both pairs, the inner player with the face over the middle of the picture: there the picture is cut by the net
    face_ = (740, 520)[i_]; out_, in_ = c.order[i_] if i_ == 0 else c.order[i_][::-1]; row_ = lambda other: FC.under_pictures(c.order[i_], (other, face_) if i_ == 0 else (face_, other), 'four', c.beside_net(i_), u_, half_)[::1 if i_ == 0 else -1]
    x_ = row_(half_[i_] + (60, -60)[i_]); want_ = FC.middle(in_, 'four', face_, *half_); plate_ = inked(lambda q_: FC.draw(q_, in_.small, x_[1], c.plate_y), 1280, 720); far_ = [int((plate_ & (cv2.dilate(net_.astype(np.uint8), np.ones((1, 2 * n_ + 1), np.uint8)) > 0)).sum()) for n_ in (3, 8)]
    check(abs(want_ - 640) < abs(x_[1] - 640) - 5 * u_ and far_[0] == 0 < far_[1], f'side {i_}: a plate whose picture is cut by the net stands as near to it as the net allows: {x_} {want_} {far_}')
    x2_ = row_(640 + (-80, 80)[i_]); check(abs(abs(x2_[1] - x2_[0]) - (out_.small.w + in_.small.w) / 2 - 20 * u_) < 0.01 and abs(x2_[1] - 640) >= abs(x_[1] - 640) - 0.01, f'side {i_}: and the partner makes room, before a name gets smaller: {x2_}')
near_ = types.SimpleNamespace(ext={'four': {'arms': (100, 100)}}, small=types.SimpleNamespace(w=300)); x_ = FC.under_pictures([near_, near_], [400, 500], 'four', ((0, 1080), (0, 1080)), 1.0); check(x_[1] - x_[0] >= 319.9 and x_[0] >= 170 and x_[1] <= 910, f'two pictures close together: the plates go apart: {x_}'); x_ = FC.under_pictures([near_, near_], [120, 200], 'four', ((0, 1080), (0, 1080)), 1.0); check(x_[0] >= 169 and x_[1] - x_[0] >= 319.9, f'and not over the edge: {x_}')
wide_ = types.SimpleNamespace(ext={'four': {'arms': (100, 100)}}, small=types.SimpleNamespace(w=400)); x_ = FC.under_pictures([wide_, wide_], [100, 500], 'four', ((640, 1280), (640, 1280)), 1.0); check(x_[0] - 200 >= 640 and x_[1] + 200 <= 1280, f'oversized plates still never cross the edge or the middle: {x_}')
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
check(abs(s['top'] - hit_t) < 0.05, f'and the hand is highest at the hit: {s}'); free = track()          # the free arm points at the ball, high and slow, and comes down before the hit
for i_, q_ in enumerate(free['players']['0']['kp']): q_[10][1] = 400 - float(np.clip(95 - 8 * (i_ - 24), -40, 95))
s_ = OS.swings(free, {0, 1}); check(len(s_) == 1 and abs(s_[0]['top'] - hit_t) < 0.05, f'the free arm does not say when the hit is: {s_}')
low_ = track()          # a low hand that the pose sees badly jumps about, faster than the hitting hand: it is not the hitting hand
for i_, q_ in enumerate(low_['players']['0']['kp']): q_[10] = [980 + 160 * (i_ % 2), 420, 0.4]
s_ = OS.swings(low_, {0, 1}); check(len(s_) == 1 and abs(s_[0]['top'] - hit_t) < 0.05, f'nor does a low hand: {s_}')
check(OS.sure({**s, 'top': hit_t + 0.02}, [(hit_t - 0.08, 12.0)], {'serve_t': 99.0, 'dead_t': 103.0}, 0.48, (97.0, 106.0)) is None, 'planted: a sound while the hitting hand still goes up is not the hit')
h_ = OS.sure({**s, 'top': hit_t + 0.02}, [(hit_t - 0.08, 14.0), (hit_t, 8.0)], {'serve_t': 99.0, 'dead_t': 103.0}, 0.48, (97.0, 106.0)); check(h_ and h_['jump'] == 8.0, f'the hit is taken, also when the sound before it is louder: {h_}')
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
    # each picture of a made film has its own grey: a shot shows each one once, wherever the hit is between two pictures, at 30 and at 60 pictures a second
    os.makedirs(f'{T}/grey/match/tracks'); J(track(), f'{T}/grey/match/tracks/c0.json')
    for rate_, per_ in (('30000/1001', 1), ('60000/1001', 2)):
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'color=black:s=1920x1080:r={rate_}:d=3', '-vf', 'geq=lum=16+3*mod(N\\,64):cb=128:cr=128', '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0', '-pix_fmt', 'yuv420p', f'{T}/grey/clean4k.mp4'], check=True); shutil.copy(f'{T}/grey/clean4k.mp4', f'{T}/grey/proxy.mp4')
        for off_ in (0.0, 0.007, 0.016, 0.018, 0.029):
            d_ = OS.shot(f'{T}/grey', {'id': 'c0', 'k': '0', 't': 1.0 + off_, 'box': [860, 300, 1060, 800]}, (0, 14, 29), False); g_ = np.array([float(d_(i_).mean()) for i_ in range(12)]); q_ = np.diff(g_) / (3 * 255 / 219); q_ = np.where(q_ < -20, q_ + 64, q_)
            check(np.abs(q_ - per_).max() < 0.4, f'each picture of the film once, none twice: {rate_} {off_} {q_.round(1)}')
    # a shot and the two reads of a portrait give the same pictures with the code for this processor and without it (film_clips.EXACT and NEAREST; without them 0.6 to 1.7 of 255 apart)
    os.makedirs(f'{T}/chip/match/tracks'); J(track(), f'{T}/chip/match/tracks/c0.json'); subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=2,format=yuv420p', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', f'{T}/chip/clean4k.mp4'], check=True); shutil.copy(f'{T}/chip/clean4k.mp4', f'{T}/chip/proxy.mp4')
    calls_ = []; keep_ = PS.read_film, OS.subprocess.run; real_ = subprocess.run
    def kept_(c_, **k_): calls_.append(c_); return real_(c_, **k_)
    i_ = {'w': 1920, 'h': 1080, 'fps': 30, 'trc': ''}; wide_ = next(f_ / 1920 for f_ in range(60, 400) if PS.window([0.4, 0.4, f_ / 1920, 0.1], 1920, 1080)[2] % 32 == 0); o_ = {'k': '0', 't': 1.0, 'face': [0.4, 0.4, wide_, 0.1]}      # the quick way takes only a window whose width is a whole number of blocks
    PS.read_film = lambda c_: kept_(c_, capture_output=True); OS.subprocess.run = kept_
    try: PS.read_second(f'{T}/chip/clean4k.mp4', i_, o_, 1); PS.read_again(f'{T}/chip/clean4k.mp4', i_, {**o_, 'at': (0, 0, 1920, 1080), 'face': [768, 432, wide_ * 1920, 108], 'nth': (0.5, 3)}, {}, 1); OS.shot(f'{T}/chip', {'id': 'c0', 'k': '0', 't': 1.0, 'box': [860, 300, 1060, 800]}, (0, 14, 29), False)
    finally: PS.read_film, OS.subprocess.run = keep_
    calls_ = [c_ for c_ in calls_ if 'rawvideo' in c_]; check(len(calls_) == 3, f'two reads of a portrait and one shot: {calls_}')
    for c_ in calls_:
        a_, b_ = (np.frombuffer(real_([c_[0], *more_, *c_[1:]], capture_output=True, check=True).stdout, np.uint8).astype(int) for more_ in ([], ['-cpuflags', '0'])); check(len(a_) == len(b_) > 0 and np.abs(a_ - b_).mean() < 0.002, f'the pictures hang on the processor: {np.abs(a_ - b_).mean():.3f} of 255, {c_}')
    # the three reads that choose a portrait, with that of portrait.py: the words of film_clips.NEAREST once in each, the same bytes on each processor, and they are the pictures of the quick way, by which the choice was made
    import film_clips; ask_ = list(clip_reads_[0]); ask_[ask_.index('-i') + 1] = f'{T}/chip/clean4k.mp4'; ask_[ask_.index('-ss') + 1] = '0.5'; bytes_ = lambda c_, *more_: real_([c_[0], *more_, *c_[1:]], capture_output=True, check=True).stdout
    for name_, c_ in (('read_second', calls_[0]), ('read_again', calls_[1]), ('portrait.py', ask_)):
        v_ = c_.index('-vf') + 1; word_ = f',scale=flags={film_clips.NEAREST},format=bgr24'; check(c_[v_].count(word_) == c_[v_].count('scale=') == 1 and film_clips.NEAREST == 'neighbor+accurate_rnd+bitexact', f'{name_}: the nearest colour sample and the same rounding everywhere, once: {c_[v_]}')
        a_ = bytes_(c_); check(len(a_) > 0 and a_ == bytes_(c_, '-cpuflags', '0'), f'{name_}: other bytes without the code for this processor'); quick_ = [*c_[:v_], c_[v_].replace(word_, ',format=bgr24'), *c_[v_ + 1:]]; check(a_ == bytes_(quick_, '-cpuflags', '0'), f'{name_}: not the pictures of the quick way')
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
