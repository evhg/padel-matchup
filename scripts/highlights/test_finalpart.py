"""Tests of the fast drawing: the bands of the vertical reel from a small picture (render.py), and a part drawn as it goes out
(FINAL): its corner, its size, and a finish that only joins. Made-up films, drawn by render.py itself and by the older steps.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_finalpart.py [names of the groups]      (ffmpeg, opencv, pillow; about 50 seconds; TEST_THREADS=2: a limit for each ffmpeg)"""
import concurrent.futures as cf, contextlib, hashlib, io, json, os, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
if not os.environ.get('HL_HOME'):
    for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p; break
import test_budget          # noqa: F401  TEST_THREADS=2 holds every ffmpeg of this test
import cv2, numpy as np
import exposure, gfx, join_parts, scorebox, stamp, ways_out
PY = sys.executable
cv2.setNumThreads(1)
n = [0]; SOURCE = open(f'{HERE}/render.py').read(); FPS = 30000 / 1001; GROUPS = sys.argv[1:] or ['bands', 'light', 'plan', 'ends', 'broken', 'parts']


def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)


def drawer(k, **env):
    """The stage of render.py at the scale k (render.py is a script: its own lines are run here)."""
    part = SOURCE[SOURCE.index("TALL = os.environ.get('TALL') == '1'"):SOURCE.index('# where the standing graphics go')]
    g = types.SimpleNamespace(reel_scale=lambda: k, LIME=(1, 2, 3), tall_base=lambda *a: np.zeros((int(1920 * k), int(1080 * k), 3), np.uint8), blit=None)
    ns = {'os': types.SimpleNamespace(environ={'TALL': '1', **env}), 'np': np, 'cv2': cv2, 'gfx': g, 'seg': {}, 'W': 1920, 'H': 1080, 'exposure': exposure, 'NET_Y_FRAC': 0.52}
    exec(part, ns); return ns


rng = np.random.default_rng(3); small_noise = rng.integers(0, 256, (54, 96, 3), np.uint8).astype(np.uint8)
def court(k, shift=0.0):
    """A picture with large and small things in it, the same one at every scale."""
    im = cv2.resize(small_noise, (int(1920 * k), int(1080 * k)), interpolation=cv2.INTER_CUBIC)
    for i in range(12): cv2.line(im, (int((160 * i + shift) * k), 0), (int((160 * i + 300 + shift) * k), int(1080 * k)), (255, 255, 255), max(1, int(4 * k)))
    return im
def exact(crop, h, k, top):
    """The band by its definition: the mirror at its full size, the full blur of 22 design pixels, 0.42 of the light."""
    s = crop[:h * 2] if top else crop[crop.shape[0] - h * 2:]
    b = cv2.resize(cv2.flip(s, 0), (crop.shape[1], h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    return cv2.GaussianBlur(b, (0, 0), 22.0 * k) * 0.42
def edges(d): return d['px'](d['VY']), d['px'](d['VY'] + d['VH'])


if 'ends' in GROUPS:      # which file the pictures of a part come from, when the part ends near the end of the 4K piece
    with tempfile.TemporaryDirectory() as td:
        made = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '1', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=4']; code = ['-c:v', 'libx264', '-preset', 'ultrafast', '-g', '15', '-pix_fmt', 'yuv420p']
        subprocess.run([*made, *code, '-movflags', '+faststart', f'{td}/whole.mp4'], check=True)
        size = os.path.getsize(f'{td}/whole.mp4'); open(f'{td}/cut.mp4', 'wb').write(open(f'{td}/whole.mp4', 'rb').read()[:int(size * 0.8)])      # it still says 4 s
        subprocess.run([*made[:-1], 'testsrc2=s=320x180:r=30:d=3.4', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=4', *code, '-c:a', 'aac', f'{td}/sound.mkv'], check=True)      # its sound is longer, and the file says 4 s
        ns = {'os': types.SimpleNamespace(environ={'HIRES': td}, path=os.path), 'json': json, 'subprocess': subprocess, 'FPS': FPS, 'video': 'v', 'W': 1, 'H': 1, 'PW': 1, 'PH': 1, 'K': 1, 'HDR': None, 'hdr': types.SimpleNamespace(kind=lambda f: None), 'reel_colour': types.SimpleNamespace(sure=lambda *a: None), 'ways_out': ways_out}
        exec(SOURCE[SOURCE.index('from types import SimpleNamespace'):SOURCE.index('def pictures(')], ns)
        def hires(name, t1, start=0.0):
            json.dump({name: {'start': start}}, open(f'{td}/index.json', 'w'))
            with contextlib.redirect_stdout(io.StringIO()): return ns['source'](start + 1.0, start + t1).hires
        check([hires('whole.mp4', t) for t in (2.0, 3.85, 3.95, 4.0, 4.05, 9.0)] == [True, True, True, True, False, False], 'a part that ends 0.05 s before the piece is drawn from it, and one that ends after it is not')
        check(hires('whole.mp4', 3.95, 7.3) and not hires('whole.mp4', 4.05, 7.3), 'on the clock of the match')
        check([hires('cut.mp4', t) for t in (2.0, 3.85, 3.95)] == [True, False, False] and ns['probe'](f'{td}/cut.mp4')[3] == 4.0, 'a file that says 4 s and whose last pictures are gone: the working video')
        check([hires('sound.mkv', t) for t in (3.35, 3.6, 3.85)] == [True, False, False] and ns['probe'](f'{td}/sound.mkv')[3] > 3.9, 'and one whose sound is longer than its pictures')
        # the working copy in a reel that is drawn larger is a way out: soft pictures. At its own size it is not
        def says(k, t1):
            ns['K'] = k; json.dump({'whole.mp4': {'start': 0.0}}, open(f'{td}/index.json', 'w'))
            with contextlib.redirect_stdout(io.StringIO()) as f: ns['source'](1.0, t1)
            return [json.loads(l[len(ways_out.MARK):]) for l in f.getvalue().splitlines() if l.startswith(ways_out.MARK)]
        check(says(2, 3.0) == says(1, 9.0) == [] and says(2, 9.0) == [{'step': '4K source', 'used': 'the working copy of 1080 lines, enlarged 2 times', 'why': '1.00-9.00: no 4K piece holds this window'}], says(2, 9.0))
        os.remove(f'{td}/index.json'); ns['K'] = 1.5
        with contextlib.redirect_stdout(io.StringIO()) as f: ns['source'](1.0, 2.0)
        check('"4K source"' in f.getvalue() and 'there is no 4K file of the clips' in f.getvalue(), 'no 4K file at all')

if 'bands' in GROUPS:
    at_one = {}
    for k in (1, 1.5, 2):
        for x, w in ((400.0, 920.0), (333.3, 1003.7), (250.0, 1200.0)):
            d = drawer(k); d['set_window'](x, w); im = court(k); out = d['stage'](im.copy()); a, b = edges(d); H, W = int(1920 * k), int(1080 * k)
            check(out.shape == (H, W, 3) and out.dtype == np.uint8 and 0 < a < b < H, ('the size of the stage', k, w, out.shape))
            plain = drawer(k, TALL_FILL='plain'); plain['set_window'](x, w); q = plain['stage'](im.copy())
            check(np.array_equal(out[a:b], q[a:b]), ('the picture between the bands is not touched', k, w))
            for name, got, want in (('top', out[:a], exact(out[a:b], a, k, True)), ('low', out[b:], exact(out[a:b], H - b, k, False))):
                e = got.astype(np.float32) + 0.5 - want
                check(abs(float(e.mean())) < 0.25 and float(np.abs(e).mean()) < 0.6 and float(np.abs(e).max()) < 6, ('the band is the blurred mirror', name, k, w, float(e.mean()), float(np.abs(e).mean()), float(np.abs(e).max())))
                at_one.setdefault((name, w), []).append(cv2.resize(got, (270, 100), interpolation=cv2.INTER_AREA).astype(float))
        flat = np.full((int(1080 * k), int(1920 * k), 3), 200, np.uint8); d = drawer(k); d['set_window'](400.0, 1003.7); out = d['stage'](flat); a, b = edges(d); r = np.concatenate([out[:a], out[b:]])
        check(int(r.min()) >= 83 and int(r.max()) <= 84, ('a flat picture gives a flat band: no dark column, no dark row', k, int(r.min()), int(r.max())))
        still = drawer(k)['stage'](court(k)); d = drawer(k); a = d['px'](d['VY']); b = a + d['px'](d['VH'])      # the window that never moves has the same bands
        check(max(float(np.abs(still[:a].astype(np.float32) + 0.5 - exact(still[a:b], a, k, True)).mean()), float(np.abs(still[b:].astype(np.float32) + 0.5 - exact(still[a:b], still.shape[0] - b, k, False)).mean())) < 0.6, ('the still window', k))
    for key, v in at_one.items(): check(max(float(np.abs(v[0] - o).max()) for o in v[1:]) < 2.5 and max(float(np.abs(v[0] - o).mean()) for o in v[1:]) < 0.5, ('the same band at SCALE 1, 1.5 and 2', key, [float(np.abs(v[0] - o).max()) for o in v[1:]]))
    # a slow window: the band changes from picture to picture as much as the exact one does, and no more
    for k in (1, 1.5):
        d = drawer(k); steps = []; last = None
        for i in range(14):
            d['set_window'](400.0 + 0.7 * i, 960.0 + 1.9 * i); out = d['stage'](court(k)); a, b = edges(d); now = [out[a - 200:a].astype(np.float32), exact(out[a:b], a, k, True)[a - 200:a]]
            if last is not None: steps.append([float(np.abs(p - q).mean()) for p, q in zip(now, last)])
            last = now
        s = np.array(steps); check((s[:, 0] < s[:, 1] + 0.25).all(), ('no flicker in a band', k, s.round(3).tolist()))

if 'light' in GROUPS:
    plan = {'active': True, 'gain_top': 0.8, 'gamma_top': 1.2, 'yellow_boost': 0.2}
    for k in (1, 1.5):
        im = court(k); im.flags.writeable = False; keep = hashlib.md5(im.tobytes()).hexdigest(); whole = exposure.apply_graduated_nd(im, plan, net_y_frac=0.52)
        for x, w in ((None, None), (0.0, 920.0), (400.3, 1003.7), (999.9, 920.0), (1300.4, 619.6), (0.0, 1920.0)):
            for fill in ('blur', 'plain'):
                d = drawer(k, TALL_FILL=fill)
                if x is not None: d['set_window'](x, w)
                got = d['stage'](d['far_light'](im, plan)); check(np.array_equal(got, d['stage'](whole.copy())), ('the light on the columns of the window is the light on the whole picture', k, x, w, fill))
        a, b = drawer(k)['window_columns'](); check(b - a < 1000 * k and np.array_equal(drawer(k)['far_light'](im, plan)[:, :a], im[:, :a]), ('only the window is worked on', k, a, b))
        check(hashlib.md5(im.tobytes()).hexdigest() == keep, 'the picture of the film is not written on')
        wide = drawer(k, TALL='0'); check(np.array_equal(wide['far_light'](im, plan), whole), 'the wide picture gets the light everywhere')
    check(SOURCE.index('set_window(follow[q], follow_w[q])') < SOURCE.index('img = far_light(img, nd_params)') < SOURCE.index('fr = stage(img if'), 'first the window of the frame, then its light, then the stage')

J = lambda d, f: json.dump(d, open(f, 'w'))
def points(D, count=3, score=True, sure=(True, True, True)):
    """The files of a made-up match in D: points.json, s.json, film.json and stretches.json."""
    J({'points': [{'id': f'c{i}', 'serve_t': 100.0 * i, 'match_sure': sure[i]} for i in range(count)]}, f'{D}/points.json')
    st = lambda a, b: {'sets': [a, b], 'serving': a % 2, 'games': [a, b]}
    J({'verdict': 'agrees with the final score', 'pairs': ['A & B', 'C & D'], 'points': [{'serve_t': 100.0 * i, 'sure': True, 'before': st(i, 0), 'after': st(i + 1, 0), 'won': 0} for i in range(count)]}, f'{D}/s.json')
    J({'clips': [[1000.0 + 500 * i, 1100.0 + 500 * i] for i in range(count)]}, f'{D}/film.json'); J({'stretches': [[0.0, 3.0], [0.0, 3.0], [0.0, 3.0]][:count]}, f'{D}/stretches.json')
ENV = lambda D, **k: {'MISSING': 'skip', 'MARK': '1', 'CLOCK_START': '2026-12-03T09:32:56+07:00', 'FILM': f'{D}/film.json', 'STRETCHES': f'{D}/stretches.json', **k}


told = lambda w, h, secs, corner=False: json.dumps({'streams': [{'width': w, 'height': h}], 'format': {'duration': str(secs), 'tags': {'comment': scorebox.TAG} if corner else {}}})      # what ffprobe says of a part


class env:
    """These words in the environment, for a while."""
    def __init__(self, **k): self.k = k
    def __enter__(self): self.old = dict(os.environ); os.environ.update(self.k)
    def __exit__(self, *a): os.environ.clear(); os.environ.update(self.old)


if 'plan' in GROUPS:
    with tempfile.TemporaryDirectory() as D:
        W = f'{D}/reel'; os.makedirs(W); points(D, sure=(True, True, False))
        plan = [('00-versus', 'file'), ('01-point0', 'clip'), ('02-replay0', 'replay'), ('03-point1', 'clip'), ('04-point2', 'clip'), ('05-replay2', 'replay'), ('06-outro', 'card')]
        for name, kind in plan: J({'kind': kind, 't0': 0.5, 'dead': 1.0}, f'{W}/{name}.json')
        J({}, f'{W}/01-point0.follow.json')
        shown = []; paint = gfx.score_box; gfx.score_box = lambda names, serving, sets, games, pts, hot: (shown.append((list(sets), hot)), paint(names, serving, sets, games, pts, hot))[1]
        def corner(name, w=2880, h=1620, k=1.5, score='s.json', **e):
            with env(**ENV(D, **e)), tempfile.TemporaryDirectory(dir=D) as t:
                gfx.K = k; gfx._fonts.clear(); shown.clear(); ins, g, last = scorebox.part_corner(f'{W}/{name}.json', f'{D}/points.json', f'{D}/{score}' if score != '-' else '-', w, h, k, t, 2, 'p')
                return {'files': [os.path.basename(x) for x in ins[1::2]], 'size': [cv2.imread(x).shape[:2][::-1] for x in ins[1::2]], 'g': g, 'last': last}
        c = corner('01-point0')
        check(len(c['files']) == 4 and c['files'][-1] == 'mark.png' and len(c['g']) == 5 and c['g'][0].startswith('[p][') and c['last'] == 'c0', ('a point: three states of the score, the mark, the clock', c))
        check("enable='between(t,0.000,0.850)'" .replace('0.850', '0.849') in c['g'][0] and "between(t,0.850,2.099)" in c['g'][1] and "between(t,2.100," in c['g'][2], ('the box changes 0.35 s after the dead moment, in the time of the part', c['g'][:3]))
        check('overlay=72:60:' in c['g'][3] and '[5:v]' in c['g'][3] and "between(t,0.000,35999.999)" in c['g'][3] and [f'[{i + 2}:v]' in c['g'][i] for i in range(3)] == [True] * 3, ('the mark: its place, its input, and on from the first picture', c['g'][3]))
        want = stamp.film_start('2026-12-03T09:32:56+07:00') + 1000.5; check(f'gmtime\\:{want:.3f}' in c['g'][4], ('the clock of the part', want, c['g'][4]))
        r = corner('02-replay0'); check(len(r['files']) == 2 and r['g'][0].startswith('[p][2:v]') and 'drawtext' not in ''.join(r['g']), ('a replay: the score after its point, the mark, no clock', r))
        corner('03-point1'); a = list(shown); corner('02-replay0'); check(a == [([1, 0], None), ([2, 0], None), ([2, 0], None)] and shown == [([1, 0], None)], ('the score before and after the point; the replay has the one after it', a, shown))
        want = stamp.film_start('2026-12-03T09:32:56+07:00') + 1500.5; check(f'gmtime\\:{want:.3f}' in corner('03-point1')['g'][-1], 'the clock of the second clip')
        for name in ('04-point2', '05-replay2'): check(corner(name)['files'] == ['mark.png'], ('a match that is not sure: no score box, the mark stays', name))
        for name in ('00-versus', '06-outro'): check(corner(name) == {'files': [], 'size': [], 'g': [], 'last': 'p'}, ('nothing on the opening and on a card', name))
        c = corner('01-point0', score='-'); check(c['files'] == ['mark.png'] and len(c['g']) == 2, 'no score file: the mark and the clock')
        c = corner('01-point0', score='-', MARK='0', CLOCK_START=''); check(c['g'] == [] and c['last'] == 'p', 'nothing asked for: nothing drawn')
        # the same numbers as the reel's own pass, which has the times of the reel
        for (w, h) in ((2880, 1620), (1620, 2880), (1920, 1080), (2160, 3840)):
            k = max(w, h) / 1920; cmds = []; L = 10.0
            def run(cmd, **kw): cmds.append(cmd); s = ' '.join(cmd); return types.SimpleNamespace(stdout=told(w, h, L) if 'json' in cmd else f'{w},{h}' if 'width,height' in s else str(L), returncode=0)
            real = scorebox.subprocess; scorebox.subprocess = types.SimpleNamespace(run=run)
            try:
                with env(**ENV(D, SCALE=str(k))), contextlib.redirect_stdout(io.StringIO()): scorebox.main('reel.mp4', W, f'{D}/points.json', f'{D}/s.json', 'out.mp4')
            finally: scorebox.subprocess = real
            g = cmds[-1][cmds[-1].index('-filter_complex') + 1].split(';')
            place = lambda rows: sorted(x.split(']')[-2].split(":enable='")[0].split('gmtime')[0] + x.split('fontsize')[-1].split(':enable')[0] * ('drawtext' in x) for x in rows)
            mine = [x for name, _ in plan for x in corner(name, w, h, k)['g']]; marks = [x for x in mine if f'overlay={int((40 if h > w else 48) * k)}:{int((36 if h > w else 40) * k)}:' in x]
            check(set(place(mine)) == set(place(g)) and len(marks) == 5, ('every part has the places of the reel', w, h, set(place(mine)) ^ set(place(g)), len(marks)))
        # a count of the games from the film alone (honest.counted): the box only where a row is sure, and only until nobody knows the score
        seen_ = []; gfx.score_box = lambda *a, **k: (seen_.append((a[0], a[2], a[3], k)), paint(*a, **k))[1]
        def counting(rows, name, film='film.json'):
            J({'verdict': 'counted from the film', 'pairs': ['Pair A', 'Pair B'], 'points': rows}, f'{D}/count.json'); seen_.clear()
            with env(**ENV(D, MARK='0', CLOCK_START='', FILM=f'{D}/{film}')), tempfile.TemporaryDirectory(dir=D) as t:
                gfx.K = 1; gfx._fonts.clear(); return scorebox.part_corner(f'{W}/{name}.json', f'{D}/points.json', f'{D}/count.json', 1920, 1080, 1, t, 2, 'p')[1], list(seen_)
        games = lambda a, b, **k: {'sets': [0, 0], 'games': [a, b], **k}
        row_ = lambda t, a, b: {'serve_t': t, 'sure': True, 'p': 0.999, 'won': None, 'before': a, 'after': b}
        # the clips c0, c1, c2 are served at 0, 100 and 200 of the clean file: 1000, 1600 and 2200 of the film
        base = [row_(1000.0, games(2, 1), games(3, 1)), row_(1600.0, games(3, 1, names=['Near', 'Far']), None)]
        g, s_ = counting(base, '01-point0'); check(len(g) == 2 and [x[2] for x in s_] == [[2, 1], [3, 1]] and s_[0][0] == ['Pair A', 'Pair B'] and s_[0][3] == {'teams': (None, None)}, ('the games before and after, and no colour of a pair', g, s_))
        g, s_ = counting(base, '02-replay0'); check([x[2] for x in s_] == [[3, 1]] and len(g) == 1, ('the replay has the games after its point', g, s_))
        g, s_ = counting(base, '03-point1'); check(len(g) == 1 and 'between(t,0.000,0.849)' in g[0] and [x[:1] + x[2:3] for x in s_] == [(['Near', 'Far'], [3, 1])], ('nobody knows the games after it: the box goes away 0.35 s after the dead ball; a state can have its own labels', g, s_))
        check(counting([row_(1000.0, games(2, 1), None)], '02-replay0') == ([], []), 'and the replay of such a point has no box')
        check(counting([{'serve_t': 1000.0, 'sure': False}, *base[1:]], '01-point0') == ([], []) == counting([{'serve_t': 1000.0, 'sure': False}, *base[1:]], '02-replay0'), 'a point that the count is not sure of: no box, no box on its replay, and the reel goes on')
        check(counting([row_(100.0, games(2, 1), games(2, 1))], '03-point1') == ([], []), 'a row at 100 s of the film is not the clip at 100 s of the clean file')
        check(counting(base, '01-point0', film='none.json') == ([], []), 'a clip with no place in the film gets no box')
        for far, box in ((1.9, True), (-1.9, True), (2.1, False), (-2.1, False), (3.9, False)):
            check(bool(counting([row_(1600.0 + far, games(2, 1), games(2, 1))], '03-point1')[0]) == box, ('a row more than 2 s away is another point', far))
        # the whole reel drawn in one pass (a 4K master, and the job of the Mac): a clip that ends just after the dead ball gives its box to no other part
        def spans(rows, *lens):
            J({'verdict': 'counted from the film', 'pairs': ['', ''], 'points': rows}, f'{D}/count.json'); names = ['01-point0', '03-point1', '02-replay0', '04-point2'][:len(lens)]
            with env(**ENV(D, MARK='0', CLOCK_START='')): c = scorebox.Corner(f'{D}/points.json', f'{D}/count.json')
            c.P['points'][2]['match_sure'] = True; got = c.lay([f'{W}/{n}.json' for n in names], lens); return [(round(a, 2), round(b, 2), st['games']) for a, b, st, _ in got[0]], got[3]
        unsure = {'serve_t': 1600.0, 'sure': False}
        got, said_ = spans([base[0], unsure], 0.7, 4.0); check(got == [(0.0, 0.7, [2, 1])] and len(said_) == 1 and '1600.0' in said_[0], ('the part ends before the box changes', got, said_))
        got, _ = spans([base[0], unsure], 1.5, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 1.5, [3, 1])], ('the part ends 0.65 s after the box changes', got))
        got, _ = spans([row_(1000.0, games(2, 1), None), unsure], 0.7, 4.0); check(got == [(0.0, 0.7, [2, 1])], ('nobody knows the score after it', got))
        got, _ = spans(base, 4.0, 4.0, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 4.0, [3, 1]), (4.0, 4.85, [3, 1])], ('a point with a known score, then one that nobody knows the score after: its replay has no box, not that of the point before', got))
        got, said_ = spans([base[0], unsure, row_(1601.5, games(3, 1), games(4, 1))], 4.0, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 4.0, [3, 1])] and len(said_) == 1, ('the sure row 1.5 s after the row of the point is of another point', got, said_))
        # a count gives no winner, no points and no name of a player, whatever else lies in the files
        J({**json.load(open(f'{D}/points.json')), 'score_names': ['Name A', 'Name B']}, f'{D}/named.json'); J({'verdict': 'counted from the film', 'pairs': ['Pair A', 'Pair B'], 'points': base}, f'{D}/count.json')
        with env(**ENV(D)): check([scorebox.Corner(f'{D}/named.json', f'{D}/{f}').names for f in ('count.json', 's.json')] == [['Pair A', 'Pair B'], ['Name A', 'Name B']], 'the names of the players are for the box of the older engine only')
        cells = []; gfx.score_box = lambda *a, **k: (cells.append(a[4:]), paint(*a, **k))[1]
        got = counting([{**row_(1000.0, games(2, 1, points=['15', '0']), games(3, 1, points=['30', '0'])), 'early': 5.0}], '01-point0')[0]
        check(cells == [(None, None)] * 2 and 'between(t,0.000,0.849)' in got[0], ('no cell of the points, and the box changes 0.35 s after the dead ball', cells, got))
        # a score file that cannot be read or that has no verdict: a word on why, and no traceback
        for text in ('{bad', '', '[1]', '"hi"', 'null', '{}', '{"a": 1}', '{"verdict": null}', '{"verdict": ["agrees with the final score"]}', '[' * 200000):
            open(f'{D}/broken.json', 'w').write(text); said = ''
            try: scorebox.Corner(f'{D}/points.json', f'{D}/broken.json')
            except SystemExit as e: said = str(e)
            check(said.startswith('no score box: the log '), ('a broken score file', text[:40], said))
        try: counting([row_(1000.0, games(2, 1), games(1, 1))], '01-point0'); said = ''
        except SystemExit as e: said = str(e)
        check('no score box: the log counted from the film' in said, ('a count that goes back is refused', said))
        gfx.score_box = paint; gfx.K = 1; gfx._fonts.clear()
        bars = lambda **k: [tuple(int(v) for v in gfx.score_box(['', ''], None, [0, 0], [2, 1], None, **k)[y, 3, :3][::-1]) for y in (28, 86)]
        check(bars() == [tuple(gfx.LIME), (120, 160, 255)] and bars(teams=(None, None)) == [tuple(gfx.NEUTRAL)] * 2, ('the bars of a count are grey, those of the older engine have the colours of the teams; a box with no words is fine', bars(), bars(teams=(None, None))))
        # the clock on both reels, by its own words: which font, which size, where, from when to when
        for w, h, x, y in ((2880, 1620, None, None), (1620, 2880, 'w-tw-72', '66')):
            t = [x_ for x_ in corner('01-point0', w, h)['g'] if 'drawtext' in x_]
            check(len(t) == 1 and 'BarlowCondensed-ExtraBold.ttf' in t[0] and ':fontsize=54:' in t[0] and "between(t,0.000," in t[0] and (x is None or f':x={x}:y={y}:' in t[0]), ('one clock on a point of each reel', w, h, t))
        # "early" in the score file: the box changes that long before
        s = json.load(open(f'{D}/s.json')); s['points'][0]['early'] = 0.3; J(s, f'{D}/early.json'); g = corner('01-point0', score='early.json')['g']
        check("between(t,0.000,0.549)" in g[0] and "between(t,0.550," in g[1], ('a second, short point after the one that counts: the box changes earlier', g[:2]))
        # an earlier, longer plan in the folder: its files are not parts of this reel
        J({'kind': 'clip', 't0': 0.5, 'dead': 1.0}, f'{W}/07-point3.json'); before = corner('01-point0'); check(len(before['files']) == 4, 'a clip of a point that the points file does not have is no part of the reel')
        J({'kind': 'clip', 't0': 0.5, 'dead': 1.0}, f'{W}/01-point1.json'); open(f'{W}/list.txt', 'w').write(''.join(f"file '/elsewhere/{name}.mp4'\n" for name, _ in plan if name != '04-point2'))
        check([os.path.basename(x)[:-5] for x in scorebox.planned(W, {'points': [0] * 9})] == [name for name, _ in plan if name != '04-point2'], 'the list of the plan says which files are its parts')
        check(corner('02-replay0')['g'][0] == r['g'][0], 'the score of a replay comes from its own point, not from a file that stayed')
        try: corner('01-point1'); said = ''
        except SystemExit as e: said = str(e)
        check('01-point1.json is not in the plan' in said, ('a part that is not in the plan is not drawn', said))
        os.remove(f'{W}/list.txt'); os.remove(f'{W}/01-point1.json'); os.remove(f'{W}/07-point3.json')
        # what scorebox.py does with the parts: each one says itself what it is
        def finish(kinds, last=10.0, score='s.json', work=W):
            """kinds: (width, height, has it its corner) of each part, or None for a file that cannot be read. -> (what it said, the encode or the copy)"""
            names = [name for name, _ in plan] if work == W else ['00-point0']; cmds = []
            def run(cmd, **kw):
                cmds.append(cmd); name = os.path.basename(cmd[-1])[:-4]
                if 'json' in cmd: q = kinds[names.index(name)]; return types.SimpleNamespace(returncode=int(q is None), stdout=told(q[0], q[1], last if name == names[-1] else 10.0, q[2]) if q else '{}')
                return types.SimpleNamespace(returncode=0, stdout='1920,1080' if 'width,height' in ' '.join(cmd) else '10.0')
            real = scorebox.subprocess; scorebox.subprocess = types.SimpleNamespace(run=run); told_ = io.StringIO()
            try:
                with env(**ENV(D, SCALE='1')), contextlib.redirect_stdout(told_): scorebox.main('reel.mp4', work, f'{D}/points.json', f'{D}/{score}', 'out.mp4')
            except SystemExit as e: return str(e), None
            finally: scorebox.subprocess = real
            return told_.getvalue(), cmds[-1]
        new, old, big = (1920, 1080, True), (1920, 1080, False), (2880, 1620, False)
        said, cmd = finish([new] * 7); check('are copied' in said and 'copy' in cmd and '-filter_complex' not in cmd, ('all parts have their corner: a copy', said))
        said, cmd = finish([old] * 7); check('spans' in said and '-filter_complex' in cmd, ('no part has its corner: it is drawn', said))
        said, cmd = finish([big] + [new] * 5 + [big]); check(cmd is None and '00-versus, 06-outro' in said and '5 of 7' in said and 'copied' not in said, ('an older opening and card, that show no corner, are parts of the other kind too', said))
        said, cmd = finish([new] * 6 + [old]); check(cmd is None and 'these have none: 06-outro' in said, ('the same size does not make them one kind', said))
        said, cmd = finish([big] + [old] * 6); check(cmd is None and '2 sizes' in said and '2880x1620: 00-versus' in said, ('parts of two sizes with no corner', said))
        said, cmd = finish([new] * 6 + [(1080, 1920, True)]); check(cmd is None and '1080x1920: 06-outro' in said, ('parts of two sizes with a corner', said))
        said, cmd = finish([new, None] + [new] * 5); check(cmd is None and 'missing or broken: 01-point0' in said, ('a part that cannot be read', said))
        one = f'{D}/one'; os.makedirs(one); J({'kind': 'clip', 't0': 0.2, 'dead': 1.0}, f'{one}/00-point0.json')
        said, cmd = finish([new], last=1.6, work=one); check('are copied' in said and cmd, ('a short last clip: the box would change back after its end, and that says nothing about the part', said))
        # a clock with no font would come out in another one
        with env(**ENV(D, MARK='0')):
            keep, gfx.S = gfx.S, f'{D}/nothing'
            try: scorebox.part_corner(f'{W}/01-point0.json', f'{D}/points.json', '-', 1920, 1080, 1, D, 2, 'p'); said = ''
            except SystemExit as e: said = str(e)
            finally: gfx.S = keep
            check('no font for the clock' in said, 'no font: an error, not another font')
        # the box of the tall reel stands under the clock, also on a part that has no clock itself
        y = lambda name, **e: int(corner(name, 1080, 1920, 1, **e)['g'][0].split(':enable')[0].split(':')[-1]); check((y('01-point0'), y('02-replay0'), y('01-point0', CLOCK_START='')) == (88, 88, 36), ('the height of the box', y('01-point0'), y('02-replay0')))


def ff(*a): subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '1', *a], check=True)
def look(f, what, *more): return subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', *more, '-show_entries', what, '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip().strip(',')
def read(f):
    w, h = map(int, look(f, 'stream=width,height').split(',')[:2]); raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '1', '-i', f, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
def psnr(a, b): return 10 * np.log10(255 ** 2 / max(1e-9, float(np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2))))
def coded(f): return hashlib.md5(subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-map', '0:v:0', '-c', 'copy', '-f', 'h264', '-'], capture_output=True, check=True).stdout).hexdigest()


if 'broken' in GROUPS:
    # A drawer that fails leaves nothing that looks like a part (25 December 2026): the encoder stops at once, in the middle, on its last
    # picture, or ends well with too few pictures; the drawer itself stops in the middle.
    import shutil, time
    with tempfile.TemporaryDirectory() as D:
        points(D, 1); film = f'{D}/film.mp4'; real = shutil.which('ffmpeg'); T = f'{D}/temp'; w = f'{D}/reel'; os.makedirs(T); os.makedirs(w)
        ff('-f', 'lavfi', '-t', '2', '-i', 'color=0x305070:s=1920x1080:r=30000/1001', '-f', 'lavfi', '-t', '1.6', '-i', 'sine=f=700:r=48000', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', film)
        clip = {'kind': 'clip', 't0': 0.2, 't1': 1.2, 'dead': 0.6, 'names': [], 'team': [], 'hits': []}; J(clip, f'{w}/00-point0.json')
        def fake(name, body):
            """An ffmpeg that does `body` when it is the encoder of a part, and is the real one for all else."""
            d = f'{D}/bin-{name}'; os.makedirs(d); open(f'{d}/ffmpeg', 'w').write(f'#!/bin/bash\nR={real}; O="${{@: -1}}"\nif [[ "$*" == *"-i -"* ]]; then\n{body}\nfi\nexec $R "$@"\n'); os.chmod(f'{d}/ffmpeg', 0o755); return d
        def draw(bin_='', seg=f'{w}/00-point0.json', final=True, out=f'{w}/00-point0.mp4', **e):
            e = {**os.environ, **ENV(D, SCALE='1', COUNTER='0', CLOCK_START='', TMPDIR=T), **({'FINAL': f'{D}/points.json', 'FINAL_SCORE': '-'} if final else {}), 'PATH': f'{bin_}:' * bool(bin_) + os.environ['PATH'], **e}
            r = subprocess.run([PY, f'{HERE}/render.py', film, seg, out], capture_output=True, text=True, env=e); return r.returncode, r.stdout + r.stderr
        left = lambda: sorted(x for x in os.listdir(w) if x.endswith('.mp4')) + sorted(x for x in os.listdir(T) if x.startswith('corner-'))
        count = lambda f: int(look(f, 'stream=nb_read_packets', '-count_packets'))
        ways = {'start': ': > "$O"; exit 1', 'middle': 'head -c 20000000 > /dev/null; printf half > "$O"; exit 1', 'end': 'cat > /dev/null; printf "no moov" > "$O"; echo "No space left on device" >&2; exit 1',
                'short': '$R "${@:1:$#-1}" -frames:v 9 "$O"; exit 0', 'empty': 'cat > /dev/null; : > "$O"; exit 0',
                'whole': '$R "$@"; exit 1'}      # every picture is in the file, and ffmpeg still says that something went wrong
        for name, body in ways.items():
            d = fake(name, body)
            for final in (True, False):
                rc, said = draw(d, final=final); check(rc != 0 and left() == [] and 'render.py: ' in said and '00-point0.mp4' in said, ('an encoder that breaks: an error, and no file', name, final, rc, left(), said[-300:]))
        check('has 9 pictures and should have 29' in draw(f'{D}/bin-short')[1], 'the error says how many pictures are missing')
        rc, said = draw(); check(rc == 0 and left() == ['00-point0.mp4'] and count(f'{w}/00-point0.mp4') == 29 and f'wrote {w}/00-point0.mp4' in said, ('a good part has its place, and nothing else stays', rc, left(), said[-300:]))
        good = open(f'{w}/00-point0.mp4', 'rb').read(); draw(f'{D}/bin-end'); check(open(f'{w}/00-point0.mp4', 'rb').read() == good, 'a drawing that fails does not touch the part that was there')
        os.remove(f'{w}/00-point0.mp4')
        # the drawer stops in the middle: the encoder is stopped first, and only then its pictures go
        d = fake('slow', f'cat > /dev/null; for a in "$@"; do case "$a" in *.png) [ -e "$a" ] || echo "$a" >> {D}/gone;; esac; done; exit 0')
        J({**clip, 'meter': {'label': 'x', 'points': [[0.5]]}}, f'{w}/01-bad.json')      # a number with no value: the drawing of the first picture raises
        rc, said = draw(d, seg=f'{w}/01-bad.json', out=f'{w}/01-bad.mp4'); time.sleep(0.7)
        check(rc != 0 and 'Traceback' in said and left() == [] and not os.path.exists(f'{D}/gone'), ('the drawer stops: no part, no picture, and an encoder that did not miss its pictures', rc, left(), os.path.exists(f'{D}/gone'), said[-200:]))
        ns = {}; exec(SOURCE[SOURCE.index('def drop(enc):'):SOURCE.index('def feed(')], ns); did = []; step = lambda x: lambda: did.append(x)
        ns['drop'](types.SimpleNamespace(poll=lambda: None, kill=step('kill'), wait=step('wait'), pictures=types.SimpleNamespace(cleanup=step('pictures away')))); check(did == ['kill', 'wait', 'pictures away'], ('the order at the end', did))
        # the ways out of the tall window, in the log of the drawer: the ball file is broken, the plan of the play has no time, and the pictures come from the working copy
        os.makedirs(f'{D}/tracks'); os.makedirs(f'{D}/ball'); J({'fps': 30.0, 't0': 0.0, 'players': {str(k): {'f': list(range(0, 60)), 'box': [[300 + 500 * k, 300, 500 + 500 * k, 800]] * 60, 'head': [[400 + 500 * k, 320]] * 60} for k in range(3)}}, f'{D}/tracks/c0.json')
        J({**clip, 'track': f'{D}/tracks/c0.json', 'serve_t': 0.3}, f'{w}/04-tall.json'); told = lambda said: {(q['step'], q['why']) for q in (json.loads(l[len(ways_out.MARK):]) for l in said.splitlines() if l.startswith(ways_out.MARK))}
        tall = lambda **e: draw(seg=f'{w}/04-tall.json', out=f'{w}/04-tall.mp4', TALL='1', TALL_FOLLOW='1', **e); open(f'{D}/ball/c0.npz', 'w').write('no ball'); rc, said = tall(SCALE='1.5', SRMIX='0'); got = told(said)
        check(rc == 0 and [k for k, _ in sorted(got)][:2] == ['4K source', 'ball'] and any(k == 'ball' and y.startswith('c0.npz: ') for k, y in got), ('a broken ball file and no 4K file', rc, got, said[-600:]))
        # the same file in a wide part with fire on the ball, and in a tall replay
        rows = lambda said: [(q['step'], q['used']) for q in (json.loads(l[len(ways_out.MARK):]) for l in said.splitlines() if l.startswith(ways_out.MARK))]; J({**clip, 'kind': 'replay', 't1': 0.5, 'zoom': 1.5, 'cx': 900, 'cy': 500, 'track': f'{D}/tracks/c0.json'}, f'{w}/05-slow.json')
        fire = lambda: draw(seg=f'{w}/04-tall.json', out=f'{w}/04-tall.mp4', FIRE_BALL='1'); slow = lambda: draw(seg=f'{w}/05-slow.json', out=f'{w}/05-slow.mp4', TALL='1', TALL_FOLLOW='1', SRMIX='0')
        for run, used in ((fire, 'no fire on the ball'), (slow, 'a replay without the ball')): rc, said = run(); check(rc == 0 and rows(said) == [('ball', used)], ('a broken ball file is in the list here too', used, rc, rows(said), said[-600:]))
        np.savez(f'{D}/ball/c0.npz', flights=json.dumps([]), fps=30.0, t0=0.0)
        for run in (fire, slow): rc, said = run(); check(rc == 0 and rows(said) == [], ('and a good one is not', rc, rows(said), said[-600:]))
        os.remove(f'{w}/05-slow.mp4'); rc, said = tall(); a = told(said); check(rc == 0 and not any(k in ('ball', '4K source') for k, _ in a), ('the ball was not seen: no fault of the file', a))
        late = f'{D}/late'; os.makedirs(late); open(f'{late}/sitecustomize.py', 'w').write('import sys\nclass F:\n    def find_spec(self, name, path, target=None):\n        if name == "scipy.optimize": raise ImportError("no solver here")\nsys.meta_path.insert(0, F())\n')
        rc, said = tall(PYTHONPATH=late); b = told(said); check(rc == 0 and any(k == 'tall window' for k, _ in b) and 'tallfollow.window: ball-first' in said, ('no plan of the play: the older window, and the list has it', rc, b, said[-600:]))
        rc, said = tall(TALL_PLAN='ball'); check(rc == 0 and not any(k == 'tall window' for k, _ in told(said)), 'the older window that somebody asked for is no way out'); os.remove(f'{w}/04-tall.mp4')
        # the sound of the film ends before the clip: the part ends with it, and that is no fault; a film that is over is one
        J({**clip, 't0': 1.0, 't1': 2.0, 'dead': 1.3}, f'{w}/02-late.json'); rc, said = draw(seg=f'{w}/02-late.json', out=f'{w}/02-late.mp4'); check(rc == 0 and 16 <= count(f'{w}/02-late.mp4') <= 18, ('a clip at the end of the film', rc, said[-300:]))
        J({**clip, 't0': 2.5, 't1': 3.5, 'dead': 2.8}, f'{w}/02-late.json'); os.remove(f'{w}/02-late.mp4'); check(draw(seg=f'{w}/02-late.json', out=f'{w}/02-late.mp4')[0] != 0 and left() == [], 'a clip after the end of the film is no part')
        # a file made elsewhere, at 60 pictures a second and with no sound, and one of another size at SCALE=1
        ff('-f', 'lavfi', '-t', '0.7', '-i', 'color=0x604030:s=1280x720:r=60', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', f'{D}/elsewhere.mp4')
        J({'kind': 'file', 'path': f'{D}/elsewhere.mp4', 'path_tall': f'{D}/elsewhere.mp4'}, f'{w}/03-part.json'); f = f'{w}/03-part.mp4'; many = []
        for final in (True, False):
            rc, said = draw(seg=f'{w}/03-part.json', out=f, final=final); many.append(count(f)); check(rc == 0 and look(f, 'stream=width,height,r_frame_rate') == '1920,1080,30000/1001' and 20 <= many[-1] <= 23 and scorebox.has_corner(f) == final, ('a file made elsewhere gets the size and the rate of the reel', final, look(f, 'stream=width,height,r_frame_rate'), count(f), said[-300:]))
        check(many[0] == many[1], ('as many pictures as in the older way', many))
        ff('-f', 'lavfi', '-t', '0.7', '-i', 'color=0x604030:s=1920x1080:r=30000/1001', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', f'{D}/elsewhere.mp4')
        rc, _ = draw(seg=f'{w}/03-part.json', out=f, final=False); check(rc == 0 and open(f, 'rb').read() == open(f'{D}/elsewhere.mp4', 'rb').read(), 'one that has the size already is taken as it is')


if 'parts' in GROUPS:
    has_text = 'drawtext' in subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout
    if not has_text: print('this ffmpeg has no drawtext: the clock is not checked on pictures')
    with tempfile.TemporaryDirectory() as D:
        points(D, 1); film = f'{D}/film.mp4'; K = '1.5'
        ff('-f', 'lavfi', '-t', '2.2', '-i', 'gradients=s=1920x1080:r=30000/1001:c0=0x203040:c1=0x708090:x0=0:y0=0:x1=1900:y1=1000:speed=0.00001:seed=5', '-f', 'lavfi', '-t', '2.2', '-i', 'sine=f=700:r=48000', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', film)
        cv2.imwrite(f'{D}/card.png', np.full((1620, 2880, 3), (60, 90, 40), np.uint8)); cv2.imwrite(f'{D}/card-tall.png', np.full((2880, 1620, 3), (60, 90, 40), np.uint8))
        for k, s in (('wide', '2880x1620'), ('tall', '1620x2880')): ff('-f', 'lavfi', '-t', '0.5', '-i', f'color=0x406080:s={s}:r=30000/1001', '-f', 'lavfi', '-t', '0.5', '-i', 'sine=f=300:r=48000', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', f'{D}/versus-{k}.mp4')
        PLAN = [('00-versus', {'kind': 'file', 'path': f'{D}/versus-wide.mp4', 'path_tall': f'{D}/versus-tall.mp4'}), ('01-point0', {'kind': 'clip', 't0': 0.3, 't1': 1.7, 'dead': 0.8, 'names': [], 'team': [], 'hits': []}),
                ('02-replay0', {'kind': 'replay', 't0': 0.5, 't1': 0.9, 'zoom': 1.5, 'cx': 900, 'cy': 500}), ('03-outro', {'kind': 'card', 'dur': 0.6})]
        def draw(job):
            how, lay, name = job; w = f'{D}/{how}-{lay}'; e = {**os.environ, **ENV(D, SCALE=K, SRMIX='0', CACHE=f'{D}/cache-{how}-{lay}', COUNTER='0'), **({'TALL': '1'} if lay == 'tall' else {})}
            if not has_text: e['CLOCK_START'] = ''
            if how == 'new': e.update(FINAL=f'{D}/points.json', FINAL_SCORE=f'{D}/s.json')
            r = subprocess.run([sys.executable, f'{HERE}/render.py', film, f'{w}/{name}.json', f'{w}/{name}.mp4'], capture_output=True, text=True, env=e)
            return None if r.returncode == 0 and os.path.exists(f'{w}/{name}.mp4') else (job, r.stderr[-1500:])
        jobs = [(how, lay, name) for how in ('old', 'new') for lay in ('wide', 'tall') for name, _ in PLAN]
        for how, lay, name in jobs:
            w = f'{D}/{how}-{lay}'; os.makedirs(w, exist_ok=True); d = dict(dict(PLAN)[name]); d.update({'image': f"{D}/card{'-tall' if lay == 'tall' else ''}.png"} if d['kind'] == 'card' else {}); J(d, f'{w}/{name}.json')
        with cf.ThreadPoolExecutor(3) as ex: bad = [r for r in ex.map(draw, jobs) if r]
        check(not bad, bad)
        def box(work, reel, out, score='s.json'):
            """scorebox.py on a joined reel, as the finish runs it."""
            return subprocess.run([sys.executable, f'{HERE}/scorebox.py', reel, work, f'{D}/points.json', f'{D}/{score}', out, '16'], capture_output=True, text=True, env={**os.environ, **ENV(D, SCALE=K), **({} if has_text else {'CLOCK_START': ''})})
        for lay, size, (RW, RH) in (('wide', '1920:1080', (1920, 1080)), ('tall', '1080:1920', (1080, 1920))):
            reels = {}
            for how in ('old', 'new'):
                w = f'{D}/{how}-{lay}'; parts = [f'{w}/{name}.mp4' for name, _ in PLAN]; open(f'{w}/list.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts)); reels[how] = f'{D}/{how}-{lay}.mp4'; join_parts.join(parts, f'{w}/list.txt', reels[how])
                r = box(w, reels[how], f'{D}/{how}-{lay}-s.mp4'); check(r.returncode == 0 and 'SCOREBOX_DONE' in r.stdout, r.stderr[-800:])
            # 1. the new parts are the delivered picture
            new = [f'{D}/new-{lay}/{name}.mp4' for name, _ in PLAN]
            for p in new:
                check(look(p, 'stream=width,height,pix_fmt,color_range,color_space,color_transfer,color_primaries,chroma_location') == f'{RW},{RH},yuv420p,tv,bt709,bt709,bt709,left', ('the size and the colours of a final part', p, look(p, 'stream=width,height,pix_fmt,color_range,color_space,color_transfer,color_primaries,chroma_location')))
                check('K' in look(p, 'packet=flags', '-read_intervals', '%+#1').split('\n')[0] and scorebox.has_corner(p), ('a final part starts with a key frame and says that it has its corner', p))
            asked = SOURCE[SOURCE.index('FINAL_X264 = ['):SOURCE.index('def final_args(')]; check("'-color_range', 'tv'" in asked, 'the range is asked for by name: the ffmpeg of this test writes it also without the word')
            check(not any(scorebox.has_corner(p.replace('/new-', '/old-')) for p in new), 'a part of the older way does not say so')
            check(len({look(p, 'stream=profile,level,has_b_frames,r_frame_rate,time_base') for p in new}) == 1, 'all the parts of one kind, also the file and the card: a join by copy holds')
            pk = [int(look(p, 'stream=nb_read_packets', '-count_packets')) for p in new]; old_pk = [int(look(p.replace('/new-', '/old-'), 'stream=nb_read_packets', '-count_packets')) for p in new]
            check(pk == old_pk and int(look(reels['new'], 'stream=nb_read_packets', '-count_packets')) == sum(pk), ('as many pictures as before, and the join has them all', pk, old_pk))
            sec = lambda f, s: float(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', s, '-show_entries', 'stream=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.strip().strip(','))
            check(all(abs(sec(p, 'a:0') - sec(p.replace('/new-', '/old-'), 'a:0')) < 0.03 and abs(sec(p, 'v:0') - sec(p.replace('/new-', '/old-'), 'v:0')) < 0.001 for p in new), 'the sound and the picture of a part are as long as before')
            # 2. the older finish on the new reel copies the pictures: no second mark, no second encode
            check(coded(f'{D}/new-{lay}-s.mp4') == coded(reels['new']) and 'copied' in box(f'{D}/new-{lay}', reels['new'], f'{D}/x.mp4').stdout, 'not one picture of a final reel is encoded again')
            # 3. the pictures: the older way, all three encodes, against the new one
            ff('-i', f'{D}/old-{lay}-s.mp4', '-vf', f'scale={size}:flags=lanczos', '-fps_mode', 'passthrough', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-an', f'{D}/o.mp4')
            A, B = read(f'{D}/o.mp4'), read(f'{D}/new-{lay}-s.mp4')
            gfx.K = 1; gfx._fonts.clear(); mk = gfx.watermark(*stamp.MARK); mh, mw = mk.shape[:2]; ex, ey = (40, 36) if lay == 'tall' else (48, 40); start = np.cumsum([0] + pk)
            if len(A) != len(B):      # the older encode closed the small gaps between the parts with a copy of a picture
                A = np.concatenate([read(f'{D}/o.mp4')[:0]] + [A[i:i + 1] for i in [min(range(len(A)), key=lambda j: abs(j - len(A) * q / len(B))) for q in range(len(B))]])
            for part, kind in enumerate(('file', 'clip', 'replay', 'card')):
                a, b = start[part], start[part + 1]; mid = (a + b) // 2; at = B[a:b, ey:ey + mh, ex:ex + mw].astype(np.float32)
                p = psnr(A[mid], B[mid]); check(p > 38, ('the picture is the older one', lay, kind, p))
                dm = np.abs(A[mid].reshape(-1, 3).mean(0) - B[mid].reshape(-1, 3).mean(0)).max(); check(dm < 0.8, ('the colours are the older ones', lay, kind, float(dm)))
                if kind in ('clip', 'replay'):
                    like = [psnr(at[i], at[len(at) // 2]) for i in range(len(at))]; check(min(like) > 32, ('the mark stands on every picture, the first and the last too', lay, kind, int(np.argmin(like)), min(like)))
                    for t in (a, mid, b - 1):      # the left half and the right half each at the same pixel as before: the same place and the same size
                        o, g = A[t].mean(2), B[t].mean(2)
                        for half, x0, x1 in (('left', ex, ex + mw // 2), ('right', ex + mw // 2, ex + mw)):
                            off = {(dy, dx): float(np.abs(o[ey:ey + mh, x0:x1] - g[ey + dy:ey + mh + dy, x0 + dx:x1 + dx]).mean()) for dy in range(-2, 3) for dx in range(-2, 3)}
                            check(min(off, key=off.get) == (0, 0) and off[0, 0] < 4, ('the mark stands where it stood, to the pixel', lay, kind, half, min(off, key=off.get), off[0, 0]))
                    right = (slice(ey, ey + 190), slice(RW - ex - 330, RW - ex)); check(float(np.abs(A[mid][right].astype(float) - B[mid][right]).mean()) < 4, ('the score box and the clock at the right', lay, kind))
                else: check(float(at.std(axis=(1, 2)).max()) < 3, ('no mark on the opening and on a card', lay, kind))
        # 4. half of the parts of each kind: no reel with a corner that is missing or doubled
        w = f'{D}/mixed'; os.makedirs(w)
        for name, _ in PLAN: J(json.load(open(f'{D}/new-wide/{name}.json')), f'{w}/{name}.json'); os.symlink(f"{D}/{'old' if 'replay' in name else 'new'}-wide/{name}.mp4", f'{w}/{name}.mp4')
        r = box(w, f'{D}/new-wide.mp4', f'{D}/x.mp4'); check(r.returncode != 0 and 'draw the parts again' in r.stderr, ('parts of two kinds are refused', r.returncode, r.stderr[-300:]))

print('ok', n[0], 'checks')
