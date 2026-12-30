"""Tests of a reel whose names are not sure (24 December 2026): no name is better than a wrong name, and nobody has to answer.
who.py runs on made-up sightings, then the plan (reel_points.py) and the plates of the opening (versus.py) on what it wrote.
usage: python3 test_names.py      (it prints one line; the notes go to stderr)"""
import contextlib, io, json, os, re, runpy, subprocess, sys, tempfile, types
import numpy as np, cv2
from PIL import ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import fast_points, portrait, ways_out, who

CHECKS = 0
_ttf = ImageFont.truetype
def _font(path, size, *a, **k):
    """The reel's fonts are not in the repository: the plates are then drawn with the font of the picture library."""
    try: return _ttf(path, size, *a, **k)
    except OSError: return ImageFont.load_default(size)
ImageFont.truetype = _font


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


# 1. the shares of all the ways, by hand. Tracks 0 and 1 are near in clip 0, tracks 2 and 3 in clip 1; players 0 and 1 are team 0.
T1 = [{0: 0, 1: 0, 2: 1, 3: 1}]
perms = [(0, 1, 2, 3), (1, 0, 2, 3), (2, 3, 0, 1), (3, 2, 1, 0)]
check(np.allclose(who.team_shares([.5, .45, .03, .02], perms, (0, 1, 2, 3), T1), [[.95] * 4]), 'two partners who look alike: each name has 50%, their team 95%')
check(np.allclose(who.team_shares([.25] * 4, perms, (0, 1, 2, 3), T1), [[.5] * 4]), 'nothing known: 50% for a team')
check(who.team_shares([1.0], [(0, 1, 2, 3)], (0, 1, 2, 3), [{0: 0, 1: 1}])[0][2:] == [0.0, 0.0], 'a player who is not in the match has no team in it')
T2 = [{0: 0, 1: 0, 2: 1, 3: 1}, {0: 0, 2: 0, 1: 1, 3: 1}]      # two matches of the same four, other pairs
near = [[0, 1], [2, 3], []]
check(who.clip_matches((0, 1, 2, 3), near, T2) == [0, 0, 0] and who.clip_matches((0, 2, 1, 3), near, T2) == [1, 1, 1], 'the match of a clip is the one where its near pair are partners')
check(np.allclose(who.match_shares([.6, .4], [(0, 1, 2, 3), (0, 2, 1, 3)], (0, 1, 2, 3), near, T2), [.6, .6, 0]), 'the match of a clip has the share of the ways that give it that match')
one = lambda near, tm: who.match_shares([1.0], [(0, 1, 2, 3)], (0, 1, 2, 3), near, tm)
check(one([[0, 1], [2, 3]], T1 * 2) == [0.0, 0.0], 'two matches of the same pairs: every clip fits both, so none is sure')
check(one([[0, 1], [0, 2], [1, 3]], T2 + T1) == [0.0, 1.0, 1.0], 'a clip that fits the first and the third match is not sure, a clip that fits one match is')
check(one([[0, 1], [0], [2, 3], [], [0, 2], [1]], T2) == [1.0, 1.0, 1.0, 0.0, 1.0, 0.0], 'a clip with no clear near pair: sure only between two clips of one match')
check(who.match_shares([.25] * 4, perms, (0, 1, 2, 3), near, T1) == [1.0] * 3, 'one match: always sure')
full = {'names': {'0': 'P0', '1': 'P1', '2': 'P2', '3': 'P3'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'P0 & P1', 'pair_b': 'P2 & P3'}
cut = who.match_file(full, [2], [0, 1, 2])
check(cut['names'] == {'0': '', '1': '', '2': 'P2', '3': ''} and cut['team'] == {'0': 0, '1': 0, '2': 1}, cut)
check(cut['roster'] == {k: full[k] for k in ('names', 'team')} and cut['pair_a'] == 'P0 & P1' and full['names']['0'] == 'P0', 'the roster stays, and the input is not changed')


# 2. who.py from its input to its files, on made-up people: six clips, one pair near in clips 0, 1, 2 and 5, the other in 3 and 4
SEEN = {}      # (picture, left edge of the box): who it really is
def sightings(M, mixed=(), more=()):
    """mixed: pictures in which another person (of the far pair) stands where the first near player should be. more: (picture, at which end, how far to the right) of one more person on the court."""
    r = np.random.default_rng(5); os.makedirs(f'{M}/kf'); look = r.normal(0, 1, (4, 64)); shirt = r.uniform(0, 1, (4, 9))
    names, fr, box, kp, col, emb = [], [], [], [], [], []
    for n in range(60):
        names.append(f'{n + 1:06d}.jpg')
        for j, p in enumerate((0, 1) if n // 10 in (0, 1, 2, 5) else (2, 3)):
            x, y = 400 + 700 * j + r.uniform(-90, 90), 560 + r.uniform(-60, 60); p = 2 if n in mixed and j == 0 else p; SEEN[names[n], round(x, 1)] = p
            fr.append(n); box.append([x, y, x + 150, y + 420, .9]); kp.append(np.full((17, 3), .9)); col.append(shirt[p] + r.normal(0, .02, 9)); emb.append(look[p] + r.normal(0, .05, 64))
    for n, y, *x in more: x = (x or [1500])[0]; fr.append(n); box.append([x, y, x + 150, y + (420 if y > 500 else 100), .5]); kp.append(np.full((17, 3), .9)); col.append(shirt[0] + 9); emb.append(look[0] + 9)
    for n in names: cv2.imwrite(f'{M}/kf/{n}', np.full((1080, 1920, 3), 90, np.uint8))
    np.savez(f'{M}/feat2.npz', names=np.array(names), frame=np.array(fr), box=np.array(box, np.float32), kp=np.array(kp, np.float32), col=np.array(col, np.float32), ok=np.ones((len(fr), 3), np.float32))
    np.savez(f'{M}/feat-dino.npz', frame=np.array(fr), box=np.array(box, np.float32), emb=np.array(emb, np.float32))
    open(f'{M}/kf_times.txt', 'w').write(''.join(f'{2 * k:.3f}\n' for k in range(60)))
    json.dump({'stretches': [[20 * s, 20 * (s + 1)] for s in range(6)]}, open(f'{M}/stretches.json', 'w'))


def players(*teams): return [{'id': f'p{k}', 'name': f'P{k}', 'team': t} for k, t in enumerate(teams)]


def number(p, k=0):
    """The numbers of a face of person p: pictures of one person are alike, of two people not. Person 4 is between person 0 and person 1: one person with both by SFace, and still nearer to its own faces."""
    if p == 4: v = number(0, k) + 1.2 * number(1, k); return v / np.linalg.norm(v)
    v = np.full(8, .05); v[p] = 1; v[4 + k % 4] += .2; return v / np.linalg.norm(v)


def find_faces(cmd, **k):
    """In place of faces.py: a face in every sighting that is sure of its track (its own rule), the largest number of the picture first."""
    out = {}
    for s in json.load(open(cmd[-2]))['sightings']:
        if s['conf'] >= .9 and s['margin'] >= 2.3: out.setdefault(str(s['id']), []).append({'f': s['f'], 't': s['t'], 'box': s['box'], 'face': s['box'][:2] + [90, 90]})
    json.dump(out, open(cmd[-1], 'w'))


def run(answer=None, matches=None, mixed=(), faces=None, before=None, fifth=(), known=None, **more):
    """who.py's main: its files. faces.py needs a model: here there is no face to find, or `faces` says whose face each picture, or each person, shows ({} : the person's own). known: the learned faces (GALLERY), {id or name: person}."""
    td = tempfile.mkdtemp(dir=TMP); M = f'{td}/match'; os.makedirs(M); sightings(M, mixed, fifth)
    for f in before or (): open(f'{M}/{f}', 'w').write('{}')
    json.dump({'matches': matches or [{'code': 'M1', 'score': '6-4', 'players': players(0, 0, 1, 1)}], **more}, open(f'{M}/request.json', 'w'))
    argv = ['who.py', f'{M}/request.json']
    if answer: json.dump({'names': answer}, open(f'{td}/answer.json', 'w')); argv.append(f'{td}/answer.json')
    keep = sys.argv, who.subprocess, dict(os.environ)
    sys.argv, who.subprocess = argv, types.SimpleNamespace(run=lambda cmd, **k: json.dump({}, open(cmd[-1], 'w')) if faces is None else find_faces(cmd)); os.environ['HL_HOME'] = td
    def whose(o): p = SEEN[o['f'], round(o['box'][0], 1)]; return (faces or {}).get(p, (faces or {}).get(o['f'], p))
    sys.modules['gallery'] = types.SimpleNamespace(templates=lambda kf, os_: [number(whose(o), int(o['f'][:6])) for o in os_], likeness=lambda x, y: float(np.mean((np.array(x) @ np.array(y).T).max(1))))
    for k in ('GALLERY', 'CLEAN'): os.environ.pop(k, None)
    if known: json.dump({'players': {n: {'templates': [number(p, i).tolist() for i in range(4)]} for n, p in known.items()}}, open(f'{td}/gallery.json', 'w')); os.environ['GALLERY'] = f'{td}/gallery.json'
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out): who.main()
    finally: del sys.modules['gallery']; sys.argv, who.subprocess = keep[:2]; os.environ.clear(); os.environ.update(keep[2])
    J = lambda n: json.load(open(f'{M}/{n}')) if os.path.exists(f'{M}/{n}') else None
    return types.SimpleNamespace(M=M, who=J('who.json'), match=J('match-1.json'), match2=J('match-2.json'), clips=(J('clips.json') or {}).get('clips'), ask=J('names/names.json'),
                                 ident=J('ident-m1.json'), files=sorted(os.listdir(M)), log=out.getvalue())


def raw(r, name): return open(f'{r.M}/{name}').read()


# What the reel and the opening show, from the files of a run. A hand-made plan: a point, a slow look at each of the four, the end card.
def plan(r, tall=False, work=None, doc={}, score={}, **point):
    tr = {'fps': 30.0, 't0': 0.0, 'players': {str(k): {'f': list(range(0, 600, 2)), 'box': [[800, 300, 1000, 800]] * 300, 'head': [[900, 300]] * 300} for k in range(4)}}
    json.dump(tr, open(f'{r.M}/t.json', 'w'))
    pts = [{'id': f'c{k}', 'match': f'{r.M}/match-1.json', 'start_t': 1.0, 'serve_t': 2.0, 'last_t': 8.0, 'dead_t': 9.0, 'end': 11.0, 'track': f'{r.M}/t.json', 'title': '', 'sub': 'Point 1', 'hits': [2.0],
            'names_sure': True, 'won': 0, 'replay': {'who': k, 't': 5.0, 'before': 1.0, 'after': 1.0, 'wide': True}, **point} for k in range(4)]
    json.dump({'points': pts, **doc}, open(f'{r.M}/points.json', 'w'))
    json.dump({'points': [{'serve_t': 2.0, 'before': {'serving': 1}}], **score}, open(f'{r.M}/score-sets.json', 'w'))
    work = work or f'{r.M}/reel-{len(os.listdir(r.M))}'
    p = subprocess.run([sys.executable, f'{HERE}/reel_points.py', 'none.mp4', f'{r.M}/points.json', f'{r.M}/match-1.json', work, 'none-out.mp4', 'plan'],
                       capture_output=True, text=True, env={**os.environ, 'HL_HOME': os.path.dirname(r.M), 'TALL': '1' if tall else '0'})
    assert p.returncode == 0, p.stderr[-2000:]
    S = [json.load(open(f'{work}/{f}')) for f in sorted(os.listdir(work)) if f.endswith('.json')]
    return [s for s in S if s['kind'] == 'clip'], [s for s in S if s['kind'] == 'replay']


def rallies(r, only=range(6), ball=True):
    """fast_points.py on a run's files: a rally of twelve hits in each clip of `only`, near players who swing, the pair of clip 0 the fastest. The last hit is of the near
    players in turn, and the ball lands at the far end, out of reach. ball: False: there is no ball file."""
    SR = fast_points.SR; x = np.random.default_rng(1).normal(0, 1e-4, 120 * SR); os.makedirs(f'{r.M}/tracks', exist_ok=True)
    for n, c in enumerate(r.clips):
        for k in range(12 if n in only else 0): i = int((c['a'] + 3 + 1.1 * k) * SR); x[i:i + 80] += np.random.default_rng(k).normal(0, .3, 80)
        f = list(range(0, 600)); pl = {}
        for j, k in enumerate(c['near']):
            kp = np.tile(np.array([600. + 800 * j, 550., .9]), (600, 17, 1)); kp[:, 10, 0] += (200 + 40 * j) * (1 if c['near'] == r.clips[0]['near'] else .6) * np.sin(2 * np.pi * np.arange(600) / 16.5)      # a wrist that swings; the second player's is faster
            pl[str(k)] = {'f': f, 'box': [[500 + 800 * j, 300, 700 + 800 * j, 800]] * 600, 'head': [[600 + 800 * j, 320]] * 600, 'kp': kp.tolist()}
        far = [{'id': -1 - j, 'zone': 'far', 'f': f, 'box': [[700 + 500 * j, 200, 740 + 500 * j, 300]] * 600, 'head': [[720 + 500 * j, 210]] * 600} for j in (0, 1)]
        json.dump({'fps': 30.0, 't0': c['a'], 'players': pl, 'unlabelled': far}, open(f'{r.M}/tracks/c{n}.json', 'w')); os.makedirs(f'{r.M}/ball', exist_ok=True)
        if os.path.exists(f'{r.M}/ball/c{n}.npz'): os.remove(f'{r.M}/ball/c{n}.npz')
        if not ball or n not in only: continue
        at = lambda k: (720, 250) if k % 2 == 0 else (600 + 800 * (n % 2), 640); fl = []      # who hits: the far end, a near player, ...
        for k in range(12): f0 = round((3 + 1.1 * k) * 30); m = 33 if k < 11 else 30; p, q = at(k), at(k + 1) if k < 11 else (960, 330); fl.append({'pts': [[f0 + i, p[0] + (q[0] - p[0]) * i / m, p[1] + (q[1] - p[1]) * i / m] for i in range(m + 1)], 'body': 0.0, 'f0': f0, 'f1': f0 + m, 'travel': float(np.hypot(q[0] - p[0], q[1] - p[1]))})
        np.savez(f'{r.M}/ball/c{n}.npz', flights=json.dumps(fl), t0=c['a'], fps=30.0)
    (np.clip(x, -1, 1) * 32767).astype(np.int16).tofile(f'{r.M}/sound16k.raw'); keep = sys.argv, dict(os.environ)
    sys.argv = ['fast_points.py', 'none.mp4', f'{r.M}/request.json', f'{r.M}/points.json']; os.environ['HL_HOME'] = os.path.dirname(r.M)
    try:
        with contextlib.redirect_stdout(sys.stderr): fast_points.main()
    finally: sys.argv = keep[0]; os.environ.clear(); os.environ.update(keep[1])
    return json.load(open(f'{r.M}/points.json'))['points']


def opening(r, found=(0, 1, 2, 3)):
    """versus.py up to its plates, with a portrait for each player it asks for who is in `found`: (players with a portrait, with a plate, the two titles)."""
    src = open(f'{HERE}/versus.py').read(); head = src[:src.index('# when things happen (seconds)')].replace('P = {k: portrait(k, PH)', f'P = {{k: ((k,) if k in {tuple(found)} else None)')
    json.dump({}, open(f'{r.M}/none.json', 'w')); keep = sys.argv; sys.argv = ['versus.py', f'{r.M}/match-1.json', f'{r.M}/none.json', 'kf', 'x.mp4']; g = {'__file__': f'{HERE}/versus.py', '__name__': 'versus'}
    try: exec(compile(head, 'versus.py', 'exec'), g)
    finally: sys.argv = keep
    return {k for k in g['P'] if g['P'][k]}, {k for k in g['PLATE'] if g['PLATE'][k]}, (g['title_a'], g['title_b']), (g['A'], g['B']), g['SC']


def drawn(r):
    """versus.py with no portraits, up to the announcer: (the picture at 4.9 s, when the score is there, its sound, samples a second)."""
    src = open(f'{HERE}/versus.py').read(); src = src[:src.index('# the announcer\n')].replace('P = {k: portrait(k, PH)', 'P = {k: None')
    json.dump({}, open(f'{r.M}/none.json', 'w')); keep = sys.argv; sys.argv = ['versus.py', f'{r.M}/match-1.json', f'{r.M}/none.json', 'kf', 'x.mp4']; g = {'__file__': f'{HERE}/versus.py', '__name__': 'versus'}
    try: exec(compile(src, 'versus.py', 'exec'), g)
    finally: sys.argv = keep
    return g['frame'](4.9), g['mix'], g['SR']


def no_score(r):
    """The folder of the run with a match that has no score."""
    M = f'{r.M}/no-score'; os.makedirs(M, exist_ok=True); json.dump(dict(json.load(open(f'{r.M}/match-1.json')), score=''), open(f'{M}/match-1.json', 'w')); return M


with tempfile.TemporaryDirectory() as TMP:
    # no name is sure: no person is asked, and the files name nobody
    r = run()
    check(r.who['state'] == 'names' and r.who['goes_on'] is True and r.who['ask'] == [0, 1, 2, 3], r.who)
    check([(x['confidence'], x['sure'], x['team_confidence']) for x in r.who['tracks']] == [(0.25, False, [0.5])] * 4, 'each name says how sure it is')
    check(r.ask['state'] == 'names' and [t['ask'] for t in r.ask['tracks']] == [True] * 4 and all(os.path.exists(f'{r.M}/names/face-{k}.jpg') for k in range(4)), 'the question is written as before')
    check(set(r.match['names'].values()) == {''} and r.match['team'] == {} and sorted(r.match['roster']['names'].values()) == ['P0', 'P1', 'P2', 'P3'], r.match)
    check(r.match['pair_a'] == 'P0 & P1' and r.match['score'] == '6-4', 'the text of the match stays')
    check([len(c['near']) for c in r.clips] == [2] * 6 and all(c['no_name'] == [0, 1, 2, 3] and 'match_sure' not in c for c in r.clips), r.clips)
    check(r.clips[0]['near'] == r.clips[5]['near'] and set(r.clips[0]['near']) & set(r.clips[3]['near']) == set(), 'the near pair of each clip is still known')
    check(r.ident and 'ident-m1-model.pkl' in r.files and 'faces-chosen.json' in r.files, 'the files of the next steps are there')
    clips, looks = plan(r)
    check(all(s['names'] == [''] * 4 and s['team'] == [None] * 4 and 'serving_team' not in s for s in clips), 'no tag, no side and no server')
    check(len(looks) == 4 and all(s['focus_name'] == '' and s['title'] is None and s['focus_team'] is None for s in looks), 'the slow look stays, with no name on it')
    check(all(s['foot'] == ['P0 & P1', 'P2 & P3', '6-4'] and s['won']['name'] == 'P0 & P1' for s in clips), 'the two teams as text, and who won, stay')
    faces, plates, titles, sides, _ = opening(r)
    check(faces == set() and plates == {0, 1, 2, 3} and titles == ('P0 & P1', 'P2 & P3'), 'the opening: four plates and the two teams, and no face')
    check(plan(r, tall=True)[0][0]['names'] == [''] * 4, 'the tall reel too')

    # one answer: track 0 and so its partner are sure; the other two are partners, so their team is sure and their names are not
    r1 = run({'0': 'p2'}); nm, tm = r1.match['names'], r1.match['team']
    check([x['sure'] for x in r1.who['tracks']] == [True, True, False, False] and [round(x['confidence'], 1) for x in r1.who['tracks']] == [1, 1, .5, .5], r1.who)
    check(nm == {'0': '', '1': '', '2': 'P2', '3': 'P3'} and tm == {'0': 0, '1': 0, '2': 1, '3': 1}, (nm, tm))
    check(all(c['no_name'] == [0, 1] for c in r1.clips), 'the two players with no name')
    clips, looks = plan(r1)
    check(all(s['names'] == ['', '', 'P2', 'P3'] and s['team'] == [0, 0, 1, 1] and s['serving_team'] == 1 for s in clips), 'a sure name has its tag, and the sides are known')
    check(all('serving_team' not in s for s in plan(r1, score={'verdict': 'counted from the film'})[0]), 'a count from the film alone does not know which of the two teams its rows are')
    check([(s['focus_name'], s['title'], s['focus_team']) for s in looks] == [('', None, 0), ('', None, 0), ('P2', 'P2', 1), ('P3', 'P3', 1)], 'the slow look has only a sure name')
    faces, plates, _, sides, _ = opening(r1)
    check(faces == {2, 3} and plates == {0, 1, 2, 3} and sides == ([0, 1], [2, 3]), 'a face only for a sure name, also when the team of the other two is sure; the plates stay')
    check(all(opening(r1, some)[0] == set(some) & {2, 3} and opening(r1, some)[1] == {0, 1, 2, 3} for some in ((0,), (1, 2), (0, 1, 3), (2,), ())),
          'whichever portraits are there, each face has its own plate, and no plate is alone beside a face with no plate')
    check(all(set(s['names']) == {''} for s in plan(r1, names_sure=False)[0]), 'a clip whose near pair are not partners has no names, as before')

    # the open man/woman model did not load: who.json says why, and the job puts it into its list
    keep_ = who.Woman.why; who.Woman.why = 'OSError: no model'
    try: check(run().who['no_model'] == 'OSError: no model', 'who.json has the reason')
    finally: who.Woman.why = keep_
    check('no_model' not in r1.who, 'and nothing when it loaded, or nobody asked for it')

    # a ball file, a court or tracks that cannot be read where the net line is measured: the log says so
    f_ = f'{TMP}/c1.npz'; open(f_, 'w').write('no ball'); out = io.StringIO()
    with contextlib.redirect_stdout(out): pairs_ = fast_points._ball_vertical_pairs(f_), fast_points._ball_vertical_pairs(f'{TMP}/none.npz')
    said = [json.loads(l[len(ways_out.MARK):]) for l in out.getvalue().splitlines() if l.startswith(ways_out.MARK)]; check(pairs_ == ([], []) and [(q['step'], q['why'][:8]) for q in said] == [('ball', 'c1.npz: ')], said)
    src = open(f'{HERE}/fast_points.py').read(); src = src[src.index('    net_y = 570.0\n    far_top_y = None\n'):src.index('    _raw_net_y = net_y\n')]
    with tempfile.TemporaryDirectory(dir=TMP) as d_:      # the lines of the plan that read the court and the tracks, on files that are cut off
        os.makedirs(f'{d_}/tracks'); [open(f'{d_}/{f}', 'w').write('{"H": [') for f in ('court.json', 'tracks/c0.json')]; out = io.StringIO(); env = {**vars(fast_points), 'M': d_, 'C': [{'near': [0]}]}
        with contextlib.redirect_stdout(out): exec('if True:\n' + src, env)
    said = [json.loads(l[len(ways_out.MARK):]) for l in out.getvalue().splitlines() if l.startswith(ways_out.MARK)]; check([q['step'] for q in said] == ['net line', 'tracks'] and env['net_y'] == 570.0, said)

    # all four sure: the files of the day before this change, to the byte
    a = {'0': 'p2', '1': 'p3', '2': 'p0', '3': 'p1'}; r4 = run(a)
    check(r4.who['state'] == 'sure' and r4.who['ask'] == [] and r4.ask is None and 'WHO_SURE' in r4.log, r4.who)
    check(sorted(r4.who) == ['ask', 'far_named', 'near_pairs', 'state', 'tracks'] and sorted(r4.who['tracks'][0]) == ['confidence', 'faces', 'likeness', 'name', 'player', 'sightings', 'track', 'woman'], 'no new key in who.json')
    check(raw(r4, 'match-1.json') == '{"venue": "", "date": "", "score": "6-4", "names": {"0": "P0", "1": "P1", "2": "P2", "3": "P3"}, "team": {"0": 0, "1": 0, "2": 1, "3": 1}, '
          '"pair_a": "P0 & P1", "pair_b": "P2 & P3", "title_a": "P0 & P1", "title_b": "P2 & P3"}', raw(r4, 'match-1.json'))
    check([sorted(c) for c in r4.clips] == [['a', 'b', 'far_named', 'match', 'names_sure', 'near']] * 6, 'no new key in clips.json')
    # a sign of a fifth person on the court: three at one end in two stills in a row, or five in one still (portrait_checks.pairs_by_play: such a clip proves no pair)
    check([who.crowded(*x) for x in (([2, 2, 2], [2, 2, 2]), ([2, 3, 2], [2, 1, 2]), ([3, 2, 3], [1, 2, 1]), ([2, 3, 3], [0, 0, 1]), ([1, 1], [3, 3]), ([3], [2]), ([2], [3]), ([], []))] == [False, False, False, True, True, True, True, False], 'planted: a player at the net who is one still at the other end is no fifth person')
    r5 = run(a, fifth=[(22, 560), (23, 560)]); check([c.get('crowd') for c in r5.clips] == [None, None, True, None, None, None] and [c['near'] for c in r5.clips] == [c['near'] for c in r4.clips], f'planted: a third person at the near end of clip 2 in two stills: the clip says it: {r5.clips}'); check(not any('crowd' in c for c in run(a, fifth=[(22, 560)]).clips), 'in one still alone: no sign'); r6 = run(a, fifth=[(22, 430, x) for x in (600, 800, 1000)]); check([c.get('crowd') for c in r6.clips] == [None, None, True, None, None, None] and not any('crowd' in c for c in run(a, fifth=[(22, 430, x) for x in (600, 1000)]).clips), f'planted: three people at the far end in one still, with two at the near end; and two, as in the play: {r6.clips}')
    clips, looks = plan(r4)
    check([s['hit'] for s in looks] == [5.0] * 4 and plan(r4, replay={'who': 0, 't': 5.0, 'before': 1.0, 'after': 0.3, 'wide': True})[1] == [], 'render.py knows the moment of the shot; a replay that ends before the ball has left the racket is not drawn')
    check(all(s['names'] == ['P0', 'P1', 'P2', 'P3'] and s['team'] == [0, 0, 1, 1] and s['serving_team'] == 1 for s in clips) and [s['title'] for s in looks] == ['P0', 'P1', 'P2', 'P3'], 'all names')
    check(opening(r4)[:2] == ({0, 1, 2, 3}, {0, 1, 2, 3}), 'four faces and four plates')
    check(opening(r4)[4] and not opening(types.SimpleNamespace(M=no_score(r4)))[4], 'a plate for the score, and none when there is no score')
    # and it is drawn: the plate and its swish (0.1 s with no other sound in it) with a score, none of the two without one
    (im, x, sr), (im0, x0, _) = drawn(r4), drawn(types.SimpleNamespace(M=no_score(r4))); quiet = slice(int(4.42 * sr), int(4.56 * sr))
    check(im.shape == im0.shape and np.abs(im.astype(int) - im0).max() > 100 and np.abs(x[quiet]).max() > 0.01 and np.abs(x0[quiet]).max() == 0, ('the opening with no score', np.abs(x0[quiet]).max(), np.abs(x[quiet]).max()))
    # a clip of the point finder has no line under its title; and a second run writes no plan again, so no part is drawn again (the last clip was: its fade came later)
    check([s['sub'] for s in plan(r4, sub='', planned=True)[0]] == [None] * 4 and plan(r4)[0][0]['sub'] == 'Point 1', 'no line under the title')
    again = f'{r4.M}/again'; at = lambda: [(f, os.stat(f'{again}/{f}').st_mtime_ns) for f in sorted(os.listdir(again)) if f.endswith('.json')]; end = dict(work=again, doc={'card': {'title': 'T', 'rows': [[1, 'a'], [2, 'b'], [3, 'c']]}})
    os.makedirs(f'{r4.M}/kf', exist_ok=True); cv2.imwrite(f'{r4.M}/kf/000001.jpg', np.zeros((1080, 1920, 3), np.uint8)); open(f'{r4.M}/kf_times.txt', 'w').write('6.0\n')
    plan(r4, **end); t1 = at(); check([bool(s.get('fade_audio_out')) for s in plan(r4, **end)[0]] == [False] * 3 + [True] and t1 and at() == t1, 'the same plan is not written again, and the last clip has its fade')
    check(raw(run(a, ask_names=True), 'who.json') == raw(r4, 'who.json'), 'with sure names the switch changes nothing')

    # fast_points.py: the same rallies and slow looks with no name, with two and with all four; the pairs still take turns
    times = {k: [(p['id'], p['start_t'], p['serve_t'], p['dead_t'], p['end'], p['title'], p['sub']) for p in rallies(x)] for k, x in (('none', r), ('two', r1), ('four', r4))}
    check(len(times['none']) == 6 and times['none'] == times['two'] == times['four'], times)
    for x in (r, r1, r4):
        got = [(p['replay']['who'], c['near']) for p, c in zip(json.load(open(f'{x.M}/points.json'))['points'], x.clips) if 'replay' in p]
        check(len(got) == 4 and {w for w, _ in got} == {0, 1, 2, 3}, f'a slow look for each player, two of each pair: {got}')
        for n, (p, c) in enumerate(zip(json.load(open(f'{x.M}/points.json'))['points'], x.clips)):
            if 'replay' in p: q = p['replay']; check(q['who'] == c['near'][n % 2] and abs(q['t'] - (c['a'] + 15.1)) <= 0.05 and q['t'] + q['after'] >= c['a'] + 15.1 + 1.3, f'the last shot of the point, by the player who hit it, until the ball has landed: {q}')
        no = json.load(open(f'{x.M}/points.json'))['no_replay']; check(no == {f'c{n}': '4 other points have a replay, and that is enough for this reel' for n, p in enumerate(json.load(open(f'{x.M}/points.json'))['points']) if 'replay' not in p} and len(no) == 2, f'why the other two have none: {no}')
    check(not any('replay' in p for p in rallies(r4, ball=False)) and json.load(open(f'{r4.M}/points.json'))['no_replay'] == {f'c{n}': 'the ball is not seen' for n in range(6)}, 'no ball, no proof, no slow look, and the plan says why')

    seen_ = []; real_ = fast_points.replay_of; fast_points.replay_of = lambda *a, **k: seen_.append((a, k)) or real_(*a, **k)
    try: rallies(r, only=(0,))
    finally: fast_points.replay_of = real_
    (a_, k_), = [(a, k) for a, k in seen_ if real_(*a, **k)[0]][:1]; check(not real_({**a_[0], 'ends_sure': False}, *a_[1:], **k_)[0] and not real_(a_[0], {**a_[1], 'names_sure': False}, *a_[2:], **k_)[0], 'a clip where it is not sure who is who, or who stands at which end, has no replay')
    asked_ = []; real_ = fast_points.last_shot.last_shot; fast_points.last_shot.last_shot = lambda *a: asked_.append(a[-1]) or (None, 'x')
    try: fast_points.replay_of(*a_[:8], 444.0)
    finally: fast_points.last_shot.last_shot = real_
    check(asked_ == [444.0], f'the line of the net of this court goes to last_shot.py: {asked_}')
    looks = [p['id'] for p in rallies(r, only=(0, 1, 3)) if 'replay' in p]
    check(len(looks) == 2 and 'c3' in looks, f'three points, two slow looks: one for each pair, also when nobody knows which team a pair is: {looks}')

    # the limit is 90%: a name with 85% is left out, a name with 92% stays (two partners, told apart by the man/woman voice alone)
    sexes = [{'code': 'M1', 'score': '6-4', 'players': [dict(p, **({'sex': 'fm'[k]} if k < 2 else {})) for k, p in enumerate(players(0, 0, 1, 1))]}]
    keep = who.woman_share
    for share, name in ((.85, ''), (.92, 'P0')):
        odds = (share / (1 - share)) ** (1 / who.SEX_W); who.woman_share = lambda *a: {2: odds / (1 + odds), 3: .5}
        x = run({'0': 'p2', '1': 'p3'}, matches=sexes)
        check([round(q['confidence'], 2) for q in x.who['tracks']] == [1, 1, share, share] and x.match['names']['0'] == name and (0 in x.clips[0].get('no_name', [])) == (not name), (share, x.who, x.match))
    who.woman_share = keep

    # the learned faces give the names: by the id of the player, or by the name
    of = lambda x: {k: {SEEN[s['f'], round(s['box'][0], 1)] for s in x.ident['sightings'] if s['id'] == k} for k in range(4)}
    for known in ({f'p{k}': k for k in range(4)}, {f'P{k}': k for k in range(4)}, {'P0': 1, 'P1': 0, 'P2': 3, 'P3': 2}):
        g = run(faces={}, known=known); check(g.who['state'] != 'names' and g.match['names'] == {str(k): f'P{k}' for k in range(4)} and of(g) == {int(n[1]): {p} for n, p in known.items()}, f'four names by the learned faces, and each player is the person of the entry: {known} {g.match["names"]} {of(g)}')
    g = run(faces={}, known={'zz': 0}); check(set(g.match['names'].values()) == {''}, 'nobody of the match has learned faces: no name is sure')

    # a face goes into the opening only when it is surely the player's. Picture 5 of the first near player shows somebody else.
    good = run(a, faces={}); face = lambda x: {k: v[0]['f'] for k, v in json.load(open(f'{x.M}/faces-chosen.json')).items()}
    check(set(face(good)) == {'0', '1', '2', '3'} and raw(good, 'match-1.json') == raw(r4, 'match-1.json'), face(good))
    x = run(a, mixed=(4,), faces={}); T = [s for s in json.load(open(f'{x.M}/ident-tracks.json'))['sightings'] if s['f'] == '000005.jpg']
    bad = [s for s in T if SEEN[s['f'], s['box'][0]] == 2]
    check(len(bad) == 1 and bad[0]['conf'] < .9 and all(s['conf'] >= .9 for s in T if s is not bad[0]), f'the sighting says that it is not sure of its track: {T}')
    one_face = {'000001.jpg': 2}      # the clothes say player 1 or 2 of the near pair, the face says player 3
    x = run(a, faces=one_face); check('000001.jpg' in str(json.load(open(f'{x.M}/faces-tracks.json'))) and '000001.jpg' not in face(x).values() and set(face(x)) == {'0', '1', '2', '3'}, face(x))
    x = run(a, faces={f'{n:06d}.jpg': 2 for n in list(range(1, 31)) + list(range(51, 61))}); check(set(face(x)) == {'1'}, f'every face of three tracks is of one person: nothing proves whose it is; the fourth has its own: {face(x)}')
    got = [set(face(run(ans, faces={3: 4}))) for ans in (a, {'0': 'p2'})]      # the track of player 1 shows a face that is one person with players 2 and 3 by SFace
    check(got == [{'0'}, {'0', '2', '3'}], f'all names sure: no face for the three; players 2 and 3 sure, player 1 not: only player 1 has none: {got}')

    # the switch: stop and ask, and write nothing that the next steps read
    rs = run(ask_names=True, before=('match-1.json', 'clips.json', 'ident-m1.json', 'ident-m1-model.pkl', 'faces-chosen.json'))
    check(rs.who['state'] == 'names' and 'goes_on' not in rs.who and 'sure' not in rs.who['tracks'][0] and rs.ask['state'] == 'names', rs.who)
    check(rs.match is None and rs.clips is None and rs.ident is None and 'WHO_ASK' in rs.log and 'WHO_GOES_ON' not in rs.log, rs.files)

    # two matches of the same four with other pairs: who is near does not say which match it is
    M2 = [{'code': 'M1', 'score': '6-4', 'players': players(0, 0, 1, 1)}, {'code': 'M2', 'score': '6-1', 'players': players(0, 1, 0, 1)}]
    r2 = run(matches=M2)
    check(all(c['match_sure'] is False for c in r2.clips), r2.clips)
    check(r2.match['team'] == {} and r2.match2['team'] == {}, 'and no team of either match')
    clips, looks = plan(r2, match_sure=False)
    check(all(s['foot'] == ['', '', ''] and 'won' not in s and s['team'] == [None] * 4 for s in clips + looks if s['kind'] == 'clip') and looks[0]['foot'] == ['', '', ''], 'no pairs and no score under a clip whose match is not sure')
    pts = rallies(r2); check([p.get('sub') for p in pts] == [f'Point {k}' for k in range(1, 7)] and all(p['match_sure'] is False for p in pts), pts)
    rh = run({'0': 'p2', '1': 'p3'}, matches=M2)      # two sure players; the other two are partners in match 1 and opponents in match 2
    check(rh.match['team'] == {'0': 0, '1': 0, '2': 1, '3': 1} and rh.match2['team'] == {'2': 0, '3': 1} and all('match_sure' not in c for c in rh.clips), (rh.match, rh.match2, rh.clips))
    rr = run(a, matches=[M2[0], dict(M2[0], code='M2', score='6-1')])
    check(rr.who['state'] == 'sure' and all(c['match_sure'] is False and 'no_name' not in c for c in rr.clips), f'all names sure, and a second match of the same pairs: nobody can say which match a clip is: {rr.clips}')
    clips, looks = plan(rr, match_sure=False)
    check(all(s['names'] == ['P0', 'P1', 'P2', 'P3'] and s['team'] == [None] * 4 for s in clips) and looks[0]['focus_team'] is None, 'the names stay, with no side')
    r2s = run({'0': 'p2', '1': 'p0', '2': 'p1', '3': 'p3'}, matches=M2)
    check(all('match_sure' not in c and c['match'] == 2 for c in r2s.clips), r2s.clips)
    pts = rallies(r2s); check([p.get('sub') for p in pts] == ['Match two'] * 6 and not any('match_sure' in p for p in pts), pts)
    doc = json.load(open(f'{r2s.M}/clips.json')); doc['clips'][0].update(match_sure=False); doc['clips'][1].update(match=1); json.dump(doc, open(f'{r2s.M}/clips.json', 'w')); r2s.clips = doc['clips']
    pts = rallies(r2s)
    check([p.get('sub') or os.path.basename(p['file']) for p in pts] == ['Point 1', 'Match one', 'versus-m2-wide.mp4'] + ['Match two'] * 4, f'an opening of match two only before the first clip that is surely of it: {pts}')
    # a set point is only for a clip of the match that the score is of: clip 0 is not sure, clip 1 is of match one, the others are of match two
    json.dump({'clips': [[a, a + 20] for a in range(0, 120, 20)]}, open(f'{os.path.dirname(r2s.M)}/film.json', 'w')); got = {}
    for pairs, final in ((['P0 & P1', 'P2 & P3'], '6-4'), (['P0 & P2', 'P1 & P3'], '6-1'), (['P0 & P1', 'P2 & P3'], '6-1')):
        json.dump({'pairs': pairs, 'final': final, 'points': [{'serve_t': a + 3.0, 'dead_t': a + 16.0, 'sure': True, 'before': {'sets': [0, 0]}, 'after': {'sets': [1, 0]}} for a in range(0, 120, 20)]}, open(f'{r2s.M}/score-sets.json', 'w'))
        got[pairs[0], final] = [p['id'] for p in rallies(r2s) if p.get('set_point')]
    check(got == {('P0 & P1', '6-4'): ['c1'], ('P0 & P2', '6-1'): ['c2', 'c3', 'c4', 'c5'], ('P0 & P1', '6-1'): []}, f'the set points: {got}')

# render.py: the teams of a clip, from its own line
line = next(l for l in open(f'{HERE}/render.py').read().split('\n') if l.strip().startswith('team_of_map = {')).strip().rstrip('(').rsplit(' else', 1)[0].split(' = ', 1)[1]
check(eval(line + ' else None', {'seg_team': [None, 0, 1, None]}) == {1: 0, 2: 1} and eval(line + ' else None', {'seg_team': [0, 0, 1, 1]}) == {0: 0, 1: 0, 2: 1, 3: 1}, line)
import gfx
foot = lambda *a: np.array(gfx.tall_base('', *a, ''))[1700:1800].std((0, 1)).max()
check(foot('', '') == 0 and foot('P0 & P1', 'P2 & P3') > 5, 'no "VS" and nothing else between two empty names')
line = next(l for l in open(f'{HERE}/render.py').read().split('\n') if l.strip().startswith('tags = {')).strip().split(' = ', 1)[1]
tags = eval(line, {'Art': lambda x: x, 'gfx': gfx, 'seg': {'names': ['', 'P1', '', 'P3'], 'team': [0, 0, None, 1]}})
check(set(tags) == {1, 3} and np.array_equal(tags[3], gfx.name_tag('P3', 1)), 'a tag for each name, and none for an empty name')
check("seg.get('focus_team', 0)" not in open(f'{HERE}/render.py').read(), 'a slow look with no team is not of team a')
pic = np.full((1080, 1920, 3), 90, np.uint8)
for what, draw in (('tag', lambda t: gfx.name_tag('P0', t)), ('bubble', lambda t: gfx.speech('Yes', t)), ('number', lambda t: gfx.stat_bubble(150, 'bpm', None, t)),
                   ('card', lambda t: gfx.player_card(pic, (800, 300, 1000, 800), 'P0', t, 'x')), ('tall card', lambda t: gfx.player_card_tall(pic, (800, 300, 1000, 800), 'P0', t, 'x'))):
    a, b, no = draw(0), draw(1), draw(None)
    check(not np.array_equal(no, a) and not np.array_equal(no, b) and not np.array_equal(a, b) and np.array_equal(no, draw(2)), f'{what}: no pair has a colour of its own')


# portrait.py on made-up pictures: player 1 has five moments, and the best picture of all is of player 0. A sure sighting is not enough: the face must be the player's.
def portraits(faces, conf={}, chosen=None, own=True, frames={}, match=None):
    """faces: {player: [whose face each of its moments shows]}, the first with the best score (None: the 4K film shows no face). frames: how many pictures a moment has. -> ({player: the picture chosen}, the lines it printed)"""
    with tempfile.TemporaryDirectory() as M:
        os.makedirs(f'{M}/kf'); rows = [(k, n, p) for k, v in faces.items() for n, p in enumerate(v)]; F = [f'{3 * i + 1:06d}.jpg' for i in range(len(rows))]
        for f in F: cv2.imwrite(f'{M}/kf/{f}', np.full((108, 192, 3), 90, np.uint8))
        open(f'{M}/kf_times.txt', 'w').write(''.join(f'{i:.3f}\n' for i in range(3 * len(rows)))); open(f'{M}/dets.jsonl', 'w').close(); box = [60., 20., 120., 100.]
        kp = np.tile(np.array([90., 40., .9]), (len(rows), 17, 1)); kp[:, 3, 0], kp[:, 4, 0] = 100, 60; np.savez(f'{M}/feat2.npz', box=np.array([box + [.9]] * len(rows), np.float32), kp=kp.astype(np.float32), frame=np.arange(len(rows)), names=np.array(F))
        json.dump({'sightings': [{'id': k, 'f': f, 't': 3. * i, 'box': box, 'zone': 'near', 'conf': conf.get((k, n), .99), 'margin': 4.0} for i, (f, (k, n, p)) in enumerate(zip(F, rows))]}, open(f'{M}/ident.json', 'w'))
        json.dump({str(k): [{'f': F[i], **({'own': True} if own else {})}] for k, i in (chosen or {}).items()}, open(f'{M}/chosen.json', 'w'))
        if match: json.dump(match, open(f'{M}/match-1.json', 'w'))
        face = np.array([75, 25, 30, 30, 84, 36, 96, 36, 90, 42, 85, 48, 95, 48, 0, .95], np.float32)[[*range(14), 15]]
        def video(cmd, **k): i = round((float(cmd[cmd.index('-ss') + 1]) + portrait.HALF) / 3 if cmd[cmd.index('-ss') + 1] != '0.000' else 0); return types.SimpleNamespace(stdout=io.BytesIO(np.full((frames.get(rows[i][:2], 2), 108, 192, 3), i, np.uint8).tobytes()), wait=lambda: 0)
        rec = types.SimpleNamespace(alignCrop=lambda cr, g: cr, feature=lambda cr: [number(rows[int(cr[0, 0, 0])][2], rows[int(cr[0, 0, 0])][1])])
        new = {'models': lambda: (None, rec), 'detect_near': lambda det, img, *a: None if img[0, 0, 0] < 90 and rows[int(img[0, 0, 0])][2] is None else face.copy(), 'looks': lambda img, f: {'sharp': 100., 'aniso': 1., 'eyes_dark': 1., 'mouth_dark': 0., 'smile': 1., 'light': 135. - 12 * rows[int(img[0, 0, 0])][1] - 40 * (rows[int(img[0, 0, 0])][1] > 0), 'burnt': 0., 'half': 0., 'skin': 1., 'w': 150.},
               'subprocess': types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout='{"streams": [{"width": 192, "height": 108, "r_frame_rate": "30/1"}]}'), Popen=video, PIPE=-1)}
        keep = {k: getattr(portrait, k) for k in new}, sys.argv, dict(os.environ); [setattr(portrait, k, v) for k, v in new.items()]; sys.argv = ['portrait.py', M, 'film.mp4', f'{M}/out.json', f'{M}/ident.json']
        os.environ['PORTRAIT_FALLBACK'] = f'{M}/chosen.json'; out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out): portrait.main()
        finally: [setattr(portrait, k, v) for k, v in keep[0].items()]; sys.argv = keep[1]; os.environ.clear(); os.environ.update(keep[2])
        return {k: rows[F.index(v[0]['f'])][:2] for k, v in json.load(open(f'{M}/out.json')).items() if v}, out.getvalue()


# scorebox.py on a made-up reel of two points, each with its replay: the box of which parts?
PART = json.dumps({'streams': [{'width': 1920, 'height': 1080}], 'format': {'duration': '10.0'}})      # what ffprobe says of each part
def boxes(*match_sure):
    """match_sure of each point (None: the key is not there). -> [(from, to)] of each box, in seconds of the reel; each part is 10 s."""
    with tempfile.TemporaryDirectory() as D:
        for i in range(len(match_sure)):
            json.dump({'kind': 'clip', 't0': 0., 'dead': 6.}, open(f'{D}/{2 * i:02d}-point{i}.json', 'w')); json.dump({'kind': 'replay'}, open(f'{D}/{2 * i + 1:02d}-replay{i}.json', 'w'))
        json.dump({'points': [{'id': f'c{i}', 'serve_t': 100. * i, **({} if v is None else {'match_sure': v})} for i, v in enumerate(match_sure)]}, open(f'{D}/points.json', 'w'))
        st = {'sets': [0, 0], 'serving': 0}; json.dump({'verdict': 'agrees with the final score', 'pairs': ['a', 'b'], 'points': [{'serve_t': 100. * i, 'sure': True, 'before': st, 'after': st, 'won': 0} for i in range(len(match_sure))]}, open(f'{D}/s.json', 'w'))
        cmds = []; run = lambda c, **k: (cmds.append(c), types.SimpleNamespace(returncode=0, stdout=PART if 'json' in c else '1920,1080' if 'stream=width,height' in c else '10.0'))[1]
        keep = subprocess.run, gfx.score_box, sys.argv; subprocess.run, gfx.score_box, sys.argv = run, lambda *a: np.zeros((9, 9, 4), np.uint8), ['scorebox.py', 'reel.mp4', D, f'{D}/points.json', f'{D}/s.json', 'out.mp4']
        try:
            with contextlib.redirect_stdout(io.StringIO()): runpy.run_path(f'{HERE}/scorebox.py', run_name='__main__')
        except SystemExit: return []
        finally: subprocess.run, gfx.score_box, sys.argv = keep
        return [(float(a), float(b)) for a, b in re.findall(r'between\(t,([\d.]+),([\d.]+)\)', ' '.join(next(c for c in cmds if '-filter_complex' in c)))]


check({int(a // 10) for a, _ in boxes(None, None)} == {0, 1, 2, 3}, f'a score box on each point and replay: {boxes(None, None)}')
check({int(a // 10) for a, _ in boxes(None, False)} == {0, 1} and {int(a // 10) for a, _ in boxes(False, None)} == {2, 3}, 'no score box on a point whose match is not sure, nor on its replay')
check(boxes(False, False) == [], 'no score box at all when no match is sure')
own = {0: [0] * 5, 1: [1] * 5}
check(portraits(own)[0] == {'0': (0, 0), '1': (1, 0)}, f'the best picture of each player: {portraits(own)}')
got, said = portraits({0: [0] * 5, 1: [0, 1, 1, 1, 1]}); check(got == {'0': (0, 0), '1': (1, 1)} and '1 of 5 moments left out' in said, f'the best picture is of the other player: the next one: {got} {said}')
check(portraits(own, conf={(1, 0): .33})[0]['1'] == (1, 1), 'a sighting that is not sure is not looked at')
got, _ = portraits({0: [0] * 5, 1: [0] * 5}, chosen={1: 5}); check('1' not in got, f'all the pictures of player 1 are of player 0: no portrait, and the choice of who.py does not bring one back: {got}')
check(portraits({0: [0] * 5, 1: [1]}, conf={(1, 0): .33}, chosen={1: 5})[0] == {'0': (0, 0)}, 'the choice of who.py, when its sighting is not sure: no portrait')
got, said = portraits({0: [0] * 5, 1: [0, 1, 1, 1]}, frames={(1, 0): 12}); check(got == {'0': (0, 0), '1': (1, 1)} and '1 of 4 moments left out' in said, f'one wrong moment of twelve pictures against three true ones of two: a moment counts once: {got} {said}')
one = portraits({0: [0] * 5, 1: [1, None]}, conf={(1, 0): .33}, chosen={1: 6}); check(one[0] == {'0': (0, 0), '1': (1, 1)}, f'no face in the 4K film: the choice of who.py, which passed the same checks: {one}')
check(portraits({0: [0] * 5, 1: [1, None]}, conf={(1, 0): .33}, chosen={1: 6}, own=False)[0] == {'0': (0, 0)}, 'a choice of an older run says nothing about those checks: no face')
# one person in two tracks: the two means are one person by SFace, and each face is still nearer to its own track
twin = {0: [0] * 5, 1: [4] * 5, 2: [2] * 5}; full = {str(k): f'P{k}' for k in range(3)}; ros = {'names': full, 'team': {}}
check(portraits(twin)[0] == {'2': (2, 0)} and portraits(twin, chosen={0: 0, 1: 5})[0] == {'2': (2, 0)}, f'all names sure: neither has a face, also not the choice of who.py: {portraits(twin)}')
check([set(portraits(twin, match={'names': {**full, **{str(k): '' for k in no}}, 'roster': ros})[0]) for no in ((0,), (1,), (0, 1), (2,))] == [{'1', '2'}, {'0', '2'}, {'2'}, {'2'}], 'just one of the two names is sure: that one keeps the face')


# An upload with more than one match, and one count that is proven: the box, the winner lines and the names are only for the clips of the match that the count is of.
import honest, score_bridge
PAIRS = {1: ((0, 1), (2, 3)), 2: ((0, 2), (1, 3)), 3: ((0, 3), (1, 2))}
def film(scores, final, clips, pairs=(0, 1, 2, 3), plays=(1, 2, 3), sure=None, key=True, own=None):
    """scores: the score of each match; plays: which pairs of PAIRS each match has; final: the sets of the count; pairs: the players of its two pairs; clips: [(match, set)]: a clip of that match, at the first
    point of that set of the count. -> ({clip: the names in its boxes}, points.json, score.json, the score file, {clip: the team that serves in the plan})"""
    with tempfile.TemporaryDirectory() as td:
        M = f'{td}/match'; os.makedirs(M); eng, t, at = [], 0.0, {}; won = [0, 0]
        for s, one_set in enumerate(final.split(), 1):
            a, b = map(int, one_set.split('-')); g = [0, 0]; at[s] = t + 10
            for k in range(a + b):
                w = 0 if k % 2 == 0 and g[0] < a or g[1] >= b else 1
                for q in range(4):
                    t += 10.0; eng.append({'set': s, 'serve_t': t, 'dead_t': t + 5, 'won': w, 'confidence': 1.0, 'game_margin': None, 'before': {'serving': k % 2, 'sets': list(won), 'games': list(g)}})
                g[w] += 1
            won[0 if a > b else 1] += 1
        P = lambda k: f'P{k}'; J = lambda d, f: json.dump(d, open(f, 'w'))
        side = [' & '.join(map(P, x)) for x in (pairs[:2], pairs[2:])]
        J({'ok': True, 'final': final, 'pairs': side, 'points': eng}, f'{M}/score-engine.json')
        req = {'matches': []}
        for n, sc in enumerate(scores, 1):
            A, B = PAIRS[plays[n - 1]]; ta, tb = (' & '.join(map(P, x)) for x in (A, B)); req['matches'].append({'code': f'M{n}', 'score': sc, 'title_a': ta, 'title_b': tb, 'players': [{'id': f'p{k}', 'name': P(k), 'team': int(k in B)} for k in range(4)]})
            J({'names': {str(k): P(k) for k in range(4)}, 'team': {str(k): int(k in B) for k in range(4)}, 'pair_a': ta, 'pair_b': tb, 'title_a': ta, 'title_b': tb, 'score': sc, 'date': 'today'}, f'{M}/match-{n}.json')
        J({'stretches': [[1000.0 + 20 * i, 1020.0 + 20 * i] for i in range(len(clips))]}, f'{M}/stretches.json'); J({'clips': [[at[s] - 5, at[s] + 15] for _, s in clips]}, f'{td}/film.json')
        J({'fps': 30.0, 't0': 1000.0, 'players': {}}, f'{M}/t.json')
        pts = {'points': [{'id': f'c{i}', 'match': f'{M}/match-{m}.json', 'start_t': 1003.0 + 20 * i, 'serve_t': 1005.0 + 20 * i, 'last_t': 1009.0 + 20 * i, 'dead_t': 1010.0 + 20 * i, 'end': 1013.0 + 20 * i, 'track': f'{M}/t.json', 'title': '', 'hits': [],
                           **({} if sure is None or sure[i] else {'match_sure': False})} for i, (m, _) in enumerate(clips)]}
        score_bridge.refine_fastreel_points(pts, engine=json.load(open(f'{M}/score-engine.json')), stretches=json.load(open(f'{M}/stretches.json'))['stretches'], film=json.load(open(f'{td}/film.json'))['clips'], req=req)
        res = score_bridge.prepare_fastreel_score(M, req, pts, include_numbers=True); doc = res['score_doc']; J(pts, f'{M}/points.json')
        if own: doc = own(doc)      # the score file of an older run
        if doc: J(doc, f'{M}/score-sets.json')
        p = subprocess.run([sys.executable, f'{HERE}/reel_points.py', 'none.mp4', f'{M}/points.json', f'{M}/match-1.json', f'{td}/work', 'none.mp4', 'plan'], capture_output=True, text=True, env={**os.environ, 'HL_HOME': td})
        drawn, serves = {}, {}
        for f in sorted(x for x in os.listdir(f'{td}/work') if x.endswith('.json')) if p.returncode == 0 else ():
            d = json.load(open(f'{td}/work/{f}'))
            if d['kind'] == 'clip': serves[int(re.search(r'point(\d+)', f)[1])] = (d.get('serving_team'), d.get('won', {}).get('name'))
        assert p.returncode == 0 or pts.get('card'), p.stderr[-1500:]
        for f in os.listdir(f'{td}/work'): os.remove(f'{td}/work/{f}')
        for i in range(len(clips)): json.dump({'kind': 'clip', 't0': 1003.0 + 20 * i, 'dead': 1010.0 + 20 * i}, open(f'{td}/work/{2 * i:02d}-point{i}.json', 'w')); json.dump({'kind': 'replay'}, open(f'{td}/work/{2 * i + 1:02d}-replay{i}.json', 'w'))
        if doc:
            seen, out = set(), io.StringIO(); box = lambda names, *a: (seen.add(tuple(names)), np.zeros((9, 9, 4), np.uint8))[1]
            run_ = lambda c, **k: types.SimpleNamespace(returncode=0, stdout=PART if 'json' in c else '1920,1080' if 'stream=width,height' in c else '10.0')
            keep = subprocess.run, gfx.score_box, sys.argv, dict(os.environ); subprocess.run, gfx.score_box, sys.argv = run_, box, ['scorebox.py', 'reel.mp4', f'{td}/work', f'{M}/points.json', f'{M}/score-sets.json', 'out.mp4']
            os.environ.update(FILM=f'{td}/film.json', STRETCHES=f'{M}/stretches.json', MISSING='skip')
            try:
                with contextlib.redirect_stdout(out): runpy.run_path(f'{HERE}/scorebox.py', run_name='__main__')
                parts = {int(float(a) // 10) for a in re.findall(r'^ *([\d.]+) - ', out.getvalue(), re.M)}; drawn = {k // 2: seen for k in parts}      # each part is 10 s: a point, then its replay
                assert parts == {k for i in drawn for k in (2 * i, 2 * i + 1)}, f'a replay has the box of its point, or none: {parts}'
            except SystemExit: pass
            finally: subprocess.run, gfx.score_box, sys.argv = keep[:3]; os.environ.clear(); os.environ.update(keep[3])
        return drawn, pts, res['score'], doc, serves


A1, A2, A3 = {('P0 & P1', 'P2 & P3')}, {('P0 & P2', 'P1 & P3')}, {('P0 & P3', 'P1 & P2')}
one1 = film(['6-4'], '6-4', [(1, 1), (1, 1)]); check(one1[0] == {0: A1, 1: A1} and 'match' not in one1[2] and 'match' not in one1[3] and 'card' in one1[1], f'one match: as it was: {one1[0]} {one1[2]}')
r = film(['6-4', '6-2'], '6-4 6-2', [(1, 1), (2, 2)]); check(r[0] == {0: A1} and r[3]['match'] == 1 and r[3]['final'] == '6-4' and r[2]['match'] == 1 and r[4] == {0: (0, r[4][0][1]), 1: (None, None)}, f'the count of two matches: the box of match one stays on its clip: {r[0]} {r[2]} {r[4]}')
check('card' not in r[1] and 'more than one match' in str(r[2]['tiles_absent']) and [('engine_won' in p, 'won' in p) for p in r[1]['points']][1] == (False, False), f'no card, and no winner on the clip of match two: {r[1]["points"][1]}')
three = ['6-4', '6-2', '6-3']; two_by_two = [(1, 1), (2, 2), (3, 3), (1, 1)]
r = film(three, '6-4 6-2 6-3', two_by_two); check(r[0] == {0: A1, 3: A1}, f'three matches, the count of all: {r[0]}')
r = film(three, '6-2', [(1, 1), (2, 1), (3, 1)], pairs=(0, 2, 1, 3)); check(r[0] == {} and r[2]['shown'] is False, f'the count of match two holds points of match one and three: it is not of that match alone: {r[0]} {r[2]}')
r = film(three, '6-2', [(2, 1), (2, 1)], pairs=(0, 2, 1, 3)); check(r[0] == {0: A2, 1: A2} and r[1]['score_names'] == ['P0 & P2', 'P1 & P3'] and r[3]['match'] == 2 and 'card' in r[1], f'the count of match two, on its own clips, with its own pairs: {r[0]} {r[2]}')
tiles = {t for row in r[1]['card']['rows'] for t in row if isinstance(t, str) and '&' in t}; check(tiles <= {'P0 & P2', 'P1 & P3'}, f'a card with the pairs of match two only: {tiles}')
r = film(three, '6-3', [(3, 1)], pairs=(0, 3, 1, 2)); check(r[0] == {0: A3}, f'the count of match three: {r[0]}')
NONE = {'the pairs are of match two, the score is of match one': dict(final='6-4', pairs=(0, 2, 1, 3), clips=[(1, 1)]), 'the pairs are of no match': dict(final='6-4', pairs=(0, 1, 2, 4), clips=[(1, 1)]),
        'the two sides are the other way round': dict(final='6-4', pairs=(2, 3, 0, 1), clips=[(1, 1)]), 'a match and its rematch': dict(final='6-4', plays=(1, 2, 1), clips=[(1, 1)]),
        'the count of all has the pairs of match two': dict(final='6-4 6-2 6-3', pairs=(0, 2, 1, 3), clips=two_by_two), 'the same, and every clip is of match two': dict(final='6-4 6-2 6-3', pairs=(0, 2, 1, 3), clips=[(2, 1), (2, 1)]), 'no clip of the match is in the reel': dict(final='6-4 6-2 6-3', clips=[(2, 2), (3, 3)]),
        'its only clip is not surely of it': dict(final='6-4 6-2 6-3', clips=[(1, 1), (2, 2)], sure=[False, True])}
for what, k in NONE.items():
    r = film(three, **k); check(r[0] == {} and r[2]['shown'] is False and r[2]['why'] == 'no_winners' and r[2]['match'] is None and r[3] is None and not {'score_box', 'score_names', 'card'} & set(r[1]) and all('won' not in p for p in r[1]['points']), f'{what}: {r[0]} {r[2]}')
# a score file of an older run does not say its match: only for a reel with no point of a second match
old = lambda doc: {k: v for k, v in doc.items() if k != 'match'}
check(film(['6-4', '6-2'], '6-4 6-2', [(1, 1), (2, 2)], own=old)[0] == {} and film(['6-4', '6-2'], '6-4 6-2', [(1, 1), (1, 1)], own=old)[0] == {0: A1, 1: A1}, 'a score file with no match in it')
# a set point is a claim of the score too
row = lambda t, a, b: {'serve_t': t, 'dead_t': t + 5, 'sure': True, 'before': {'sets': a}, 'after': {'sets': b}}
def set_points(req, n=2):
    pts = {'points': [{'id': f'c{i}', 'match': f'x/match-{i + 1}.json', 'serve_t': 5.0 + 20 * i, 'last_t': 9.0 + 20 * i, 'dead_t': 10.0 + 20 * i, 'end': 13.0 + 20 * i, 'hits': [6.0 + 20 * i, 7.0 + 20 * i, 8.0 + 20 * i, 9.0 + 20 * i], 'title': ''} for i in range(n)]}
    score_bridge.refine_fastreel_points(pts, stretches=[[0, 20], [20, 40]], film=[[0, 20], [500, 520]], score_doc={'pairs': ['P0 & P1', 'P2 & P3'], 'final': '6-4 6-2', 'points': [row(5.0, [0, 0], [1, 0]), row(505.0, [1, 0], [2, 0])]}, req=req)
    return [bool(p.get('set_point')) for p in pts['points']]
check(all('score_doc=sc_doc, req=req' in open(f'{HERE}/{f}').read() for f in ('modal/fastreel.py', 'local_finish.py')), 'both callers say which matches the upload has')
two_m = {'matches': [{'score': s, 'title_a': a, 'title_b': b} for s, a, b in (('6-4', 'P0 & P1', 'P2 & P3'), ('6-2', 'P0 & P2', 'P1 & P3'))]}
check([set_points(q) for q in (None, {'matches': two_m['matches'][:1]}, two_m)] == [[True, True], [True, True], [True, False]], f'the set point of match two is not known: {set_points(two_m)}')
# a file of an older run, or with an empty key, is read
import teams
w = teams.whole({'names': {'0': 'P0', '1': None}, 'team': None, 'roster': {'names': None}}); check(w['names'] == {'0': 'P0', '1': '', '2': '', '3': ''} == w['roster']['names'] and w['team'] == {} == w['roster']['team'] and 'roster' not in teams.whole({'names': None}), w)
print('ok', CHECKS, 'checks')
