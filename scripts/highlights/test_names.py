"""Tests of a reel whose names are not sure (24 December 2026): no name is better than a wrong name, and nobody has to answer.
who.py runs on made-up sightings, then the plan (reel_points.py) and the plates of the opening (versus.py) on what it wrote.
usage: python3 test_names.py      (it prints one line; the notes go to stderr)"""
import contextlib, io, json, os, subprocess, sys, tempfile, types
import numpy as np, cv2
from PIL import ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import fast_points, who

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
check(np.allclose(who.match_shares([.6, .4], [(0, 1, 2, 3), (0, 2, 1, 3)], (0, 1, 2, 3), near, T2), [.6] * 3), 'the match of a clip has the share of the ways that give it that match')
check(who.match_shares([.25] * 4, perms, (0, 1, 2, 3), near, T1) == [1.0] * 3, 'one match: always sure')
full = {'names': {'0': 'P0', '1': 'P1', '2': 'P2', '3': 'P3'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'P0 & P1', 'pair_b': 'P2 & P3'}
cut = who.match_file(full, [2], [0, 1, 2])
check(cut['names'] == {'0': '', '1': '', '2': 'P2', '3': ''} and cut['team'] == {'0': 0, '1': 0, '2': 1}, cut)
check(cut['roster'] == {k: full[k] for k in ('names', 'team')} and cut['pair_a'] == 'P0 & P1' and full['names']['0'] == 'P0', 'the roster stays, and the input is not changed')


# 2. who.py from its input to its files, on made-up people: six clips, one pair near in clips 0, 1, 2 and 5, the other in 3 and 4
def sightings(M):
    r = np.random.default_rng(5); os.makedirs(f'{M}/kf'); look = r.normal(0, 1, (4, 64)); shirt = r.uniform(0, 1, (4, 9))
    names, fr, box, kp, col, emb = [], [], [], [], [], []
    for n in range(60):
        names.append(f'{n + 1:06d}.jpg')
        for j, p in enumerate((0, 1) if n // 10 in (0, 1, 2, 5) else (2, 3)):
            x, y = 400 + 700 * j + r.uniform(-90, 90), 560 + r.uniform(-60, 60)
            fr.append(n); box.append([x, y, x + 150, y + 420, .9]); kp.append(np.full((17, 3), .9)); col.append(shirt[p] + r.normal(0, .02, 9)); emb.append(look[p] + r.normal(0, .05, 64))
    for n in names: cv2.imwrite(f'{M}/kf/{n}', np.full((1080, 1920, 3), 90, np.uint8))
    np.savez(f'{M}/feat2.npz', names=np.array(names), frame=np.array(fr), box=np.array(box, np.float32), kp=np.array(kp, np.float32), col=np.array(col, np.float32), ok=np.ones((len(fr), 3), np.float32))
    np.savez(f'{M}/feat-dino.npz', frame=np.array(fr), box=np.array(box, np.float32), emb=np.array(emb, np.float32))
    open(f'{M}/kf_times.txt', 'w').write(''.join(f'{2 * k:.3f}\n' for k in range(60)))
    json.dump({'stretches': [[20 * s, 20 * (s + 1)] for s in range(6)]}, open(f'{M}/stretches.json', 'w'))


def players(*teams): return [{'id': f'p{k}', 'name': f'P{k}', 'team': t} for k, t in enumerate(teams)]


def run(answer=None, matches=None, **more):
    """who.py's main: its files. faces.py needs a model, and here there is no face to find."""
    td = tempfile.mkdtemp(dir=TMP); M = f'{td}/match'; os.makedirs(M); sightings(M)
    json.dump({'matches': matches or [{'code': 'M1', 'score': '6-4', 'players': players(0, 0, 1, 1)}], **more}, open(f'{M}/request.json', 'w'))
    argv = ['who.py', f'{M}/request.json']
    if answer: json.dump({'names': answer}, open(f'{td}/answer.json', 'w')); argv.append(f'{td}/answer.json')
    keep = sys.argv, who.subprocess, dict(os.environ)
    sys.argv, who.subprocess = argv, types.SimpleNamespace(run=lambda cmd, **k: json.dump({}, open(cmd[-1], 'w'))); os.environ['HL_HOME'] = td
    for k in ('GALLERY', 'CLEAN'): os.environ.pop(k, None)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out): who.main()
    finally: sys.argv, who.subprocess = keep[:2]; os.environ.clear(); os.environ.update(keep[2])
    J = lambda n: json.load(open(f'{M}/{n}')) if os.path.exists(f'{M}/{n}') else None
    return types.SimpleNamespace(M=M, who=J('who.json'), match=J('match-1.json'), match2=J('match-2.json'), clips=(J('clips.json') or {}).get('clips'), ask=J('names/names.json'),
                                 ident=J('ident-m1.json'), files=sorted(os.listdir(M)), log=out.getvalue())


def raw(r, name): return open(f'{r.M}/{name}').read()


# What the reel and the opening show, from the files of a run. A hand-made plan: a point, a slow look at each of the four, the end card.
def plan(r, tall=False, **point):
    tr = {'fps': 30.0, 't0': 0.0, 'players': {str(k): {'f': list(range(0, 600, 2)), 'box': [[800, 300, 1000, 800]] * 300, 'head': [[900, 300]] * 300} for k in range(4)}}
    json.dump(tr, open(f'{r.M}/t.json', 'w'))
    pts = [{'id': f'c{k}', 'match': f'{r.M}/match-1.json', 'start_t': 1.0, 'serve_t': 2.0, 'last_t': 8.0, 'dead_t': 9.0, 'end': 11.0, 'track': f'{r.M}/t.json', 'title': '', 'sub': 'Point 1', 'hits': [2.0],
            'names_sure': True, 'won': 0, 'replay': {'who': k, 't': 5.0, 'before': 1.0, 'after': 1.0, 'wide': True}, **point} for k in range(4)]
    json.dump({'points': pts}, open(f'{r.M}/points.json', 'w'))
    json.dump({'points': [{'serve_t': 2.0, 'before': {'serving': 1}}]}, open(f'{r.M}/score-sets.json', 'w'))
    work = f'{r.M}/reel-{len(os.listdir(r.M))}'
    p = subprocess.run([sys.executable, f'{HERE}/reel_points.py', 'none.mp4', f'{r.M}/points.json', f'{r.M}/match-1.json', work, 'none-out.mp4', 'plan'],
                       capture_output=True, text=True, env={**os.environ, 'HL_HOME': os.path.dirname(r.M), 'TALL': '1' if tall else '0'})
    assert p.returncode == 0, p.stderr[-2000:]
    S = [json.load(open(f'{work}/{f}')) for f in sorted(os.listdir(work)) if f.endswith('.json')]
    return [s for s in S if s['kind'] == 'clip'], [s for s in S if s['kind'] == 'replay']


def rallies(r, only=range(6)):
    """fast_points.py on a run's files: a rally of twelve hits in each clip of `only`, near players who swing, the pair of clip 0 the fastest."""
    SR = fast_points.SR; x = np.random.default_rng(1).normal(0, 1e-4, 120 * SR); os.makedirs(f'{r.M}/tracks', exist_ok=True)
    for n, c in enumerate(r.clips):
        for k in range(12 if n in only else 0): i = int((c['a'] + 3 + 1.1 * k) * SR); x[i:i + 80] += np.random.default_rng(k).normal(0, .3, 80)
        f = list(range(0, 600)); pl = {}
        for j, k in enumerate(c['near']):
            kp = np.tile(np.array([800. + 200 * j, 550., .9]), (600, 17, 1)); kp[:, 10, 0] += (500 + 100 * j) * (1 if c['near'] == r.clips[0]['near'] else .6) * np.sin(2 * np.pi * np.arange(600) / 33)      # a wrist that swings; the second player's is faster
            pl[str(k)] = {'f': f, 'box': [[700 + 200 * j, 300, 900 + 200 * j, 800]] * 600, 'head': [[800 + 200 * j, 320]] * 600, 'kp': kp.tolist()}
        json.dump({'fps': 30.0, 't0': c['a'], 'players': pl}, open(f'{r.M}/tracks/c{n}.json', 'w'))
    (np.clip(x, -1, 1) * 32767).astype(np.int16).tofile(f'{r.M}/sound16k.raw'); keep = sys.argv, dict(os.environ)
    sys.argv = ['fast_points.py', 'none.mp4', f'{r.M}/request.json', f'{r.M}/points.json']; os.environ['HL_HOME'] = os.path.dirname(r.M)
    try:
        with contextlib.redirect_stdout(sys.stderr): fast_points.main()
    finally: sys.argv = keep[0]; os.environ.clear(); os.environ.update(keep[1])
    return json.load(open(f'{r.M}/points.json'))['points']


def opening(r):
    """versus.py up to its plates, with a portrait for each player it asks for: (players with a portrait, with a plate, the two titles)."""
    src = open(f'{HERE}/versus.py').read(); head = src[:src.index('# when things happen (seconds)')].replace('P = {k: portrait(k, PH)', 'P = {k: (k,)')
    json.dump({}, open(f'{r.M}/none.json', 'w')); keep = sys.argv; sys.argv = ['versus.py', f'{r.M}/match-1.json', f'{r.M}/none.json', 'kf', 'x.mp4']; g = {'__file__': f'{HERE}/versus.py', '__name__': 'versus'}
    try: exec(compile(head, 'versus.py', 'exec'), g)
    finally: sys.argv = keep
    return {k for k in g['P'] if g['P'][k]}, {k for k in g['PLATE'] if g['PLATE'][k]}, (g['title_a'], g['title_b']), (g['A'], g['B'])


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
    faces, plates, titles, sides = opening(r)
    check(faces == set() and plates == {0, 1, 2, 3} and titles == ('P0 & P1', 'P2 & P3'), 'the opening: four plates and the two teams, and no face')
    check(plan(r, tall=True)[0][0]['names'] == [''] * 4, 'the tall reel too')

    # one answer: track 0 and so its partner are sure; the other two are partners, so their team is sure and their names are not
    r1 = run({'0': 'p2'}); nm, tm = r1.match['names'], r1.match['team']
    check([x['sure'] for x in r1.who['tracks']] == [True, True, False, False] and [round(x['confidence'], 1) for x in r1.who['tracks']] == [1, 1, .5, .5], r1.who)
    check(nm == {'0': '', '1': '', '2': 'P2', '3': 'P3'} and tm == {'0': 0, '1': 0, '2': 1, '3': 1}, (nm, tm))
    check(all(c['no_name'] == [0, 1] for c in r1.clips), 'the two players with no name')
    clips, looks = plan(r1)
    check(all(s['names'] == ['', '', 'P2', 'P3'] and s['team'] == [0, 0, 1, 1] and s['serving_team'] == 1 for s in clips), 'a sure name has its tag, and the sides are known')
    check([(s['focus_name'], s['title'], s['focus_team']) for s in looks] == [('', None, 0), ('', None, 0), ('P2', 'P2', 1), ('P3', 'P3', 1)], 'the slow look has only a sure name')
    faces, plates, _, sides = opening(r1)
    check(faces == {0, 1, 2, 3} and plates == {2, 3} and sides == ([0, 1], [2, 3]), 'four faces on their sides, and a plate only under a sure name')
    check(all(set(s['names']) == {''} for s in plan(r1, names_sure=False)[0]), 'a clip whose near pair are not partners has no names, as before')

    # all four sure: the files of the day before this change, to the byte
    a = {'0': 'p2', '1': 'p3', '2': 'p0', '3': 'p1'}; r4 = run(a)
    check(r4.who['state'] == 'sure' and r4.who['ask'] == [] and r4.ask is None and 'WHO_SURE' in r4.log, r4.who)
    check(sorted(r4.who) == ['ask', 'far_named', 'near_pairs', 'state', 'tracks'] and sorted(r4.who['tracks'][0]) == ['confidence', 'faces', 'likeness', 'name', 'player', 'sightings', 'track', 'woman'], 'no new key in who.json')
    check(raw(r4, 'match-1.json') == '{"venue": "", "date": "", "score": "6-4", "names": {"0": "P0", "1": "P1", "2": "P2", "3": "P3"}, "team": {"0": 0, "1": 0, "2": 1, "3": 1}, '
          '"pair_a": "P0 & P1", "pair_b": "P2 & P3", "title_a": "P0 & P1", "title_b": "P2 & P3"}', raw(r4, 'match-1.json'))
    check([sorted(c) for c in r4.clips] == [['a', 'b', 'far_named', 'match', 'names_sure', 'near']] * 6, 'no new key in clips.json')
    clips, looks = plan(r4)
    check(all(s['names'] == ['P0', 'P1', 'P2', 'P3'] and s['team'] == [0, 0, 1, 1] and s['serving_team'] == 1 for s in clips) and [s['title'] for s in looks] == ['P0', 'P1', 'P2', 'P3'], 'all names')
    check(opening(r4)[:2] == ({0, 1, 2, 3}, {0, 1, 2, 3}), 'four faces and four plates')
    check(raw(run(a, ask_names=True), 'who.json') == raw(r4, 'who.json'), 'with sure names the switch changes nothing')

    # fast_points.py: the same rallies and slow looks with no name, with two and with all four; the pairs still take turns
    times = {k: [(p['id'], p['start_t'], p['serve_t'], p['dead_t'], p['end'], p['title'], p['sub']) for p in rallies(x)] for k, x in (('none', r), ('two', r1), ('four', r4))}
    check(len(times['none']) == 6 and times['none'] == times['two'] == times['four'], times)
    for x in (r, r1, r4):
        got = [(p['replay']['who'], c['near']) for p, c in zip(json.load(open(f'{x.M}/points.json'))['points'], x.clips) if 'replay' in p]
        check(len(got) == 4 and {w for w, _ in got} == {0, 1, 2, 3}, f'a slow look for each player, two of each pair: {got}')

    looks = [p['id'] for p in rallies(r, only=(0, 1, 3)) if 'replay' in p]
    check(len(looks) == 2 and 'c3' in looks, f'three points, two slow looks: one for each pair, also when nobody knows which team a pair is: {looks}')

    # the switch: stop and ask, and write nothing that the next steps read
    rs = run(ask_names=True)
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
    r2s = run({'0': 'p2', '1': 'p0', '2': 'p1', '3': 'p3'}, matches=M2)
    check(all('match_sure' not in c and c['match'] == 2 for c in r2s.clips), r2s.clips)
    pts = rallies(r2s); check([p.get('sub') for p in pts] == ['Match two'] * 6 and not any('match_sure' in p for p in pts), pts)
    doc = json.load(open(f'{r2s.M}/clips.json')); doc['clips'][0].update(match_sure=False); doc['clips'][1].update(match=1); json.dump(doc, open(f'{r2s.M}/clips.json', 'w')); r2s.clips = doc['clips']
    pts = rallies(r2s)
    check([p.get('sub') or os.path.basename(p['file']) for p in pts] == ['Point 1', 'Match one', 'versus-m2-wide.mp4'] + ['Match two'] * 4, f'an opening of match two only before the first clip that is surely of it: {pts}')

# render.py: the teams of a clip, from its own line
line = next(l for l in open(f'{HERE}/render.py').read().split('\n') if l.strip().startswith('team_of_map = {')).strip().rstrip('(').rsplit(' else', 1)[0].split(' = ', 1)[1]
check(eval(line + ' else None', {'seg_team': [None, 0, 1, None]}) == {1: 0, 2: 1} and eval(line + ' else None', {'seg_team': [0, 0, 1, 1]}) == {0: 0, 1: 0, 2: 1, 3: 1}, line)
import gfx
check(gfx.tall_base('', '', '', '') is not None and np.array(gfx.tall_base('', '', '', ''))[1700:1800, :600].std() < np.array(gfx.tall_base('', 'P0 & P1', 'P2 & P3', ''))[1700:1800, :600].std(), 'no "VS" between two empty names')
print('ok', CHECKS, 'checks')
