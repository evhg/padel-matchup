"""Tests of the fast drawing: the bands of the vertical reel from a small picture (render.py), and a part drawn as it goes out
(FINAL): its corner, its size, and a finish that only joins. Made-up films, drawn by render.py itself and by the older steps.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_finalpart.py [names of the groups]      (ffmpeg, opencv, pillow; about 50 seconds; TEST_THREADS=2: a limit for each ffmpeg)"""
import concurrent.futures as cf, contextlib, hashlib, io, json, os, shutil, subprocess, sys, tempfile, types, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
if not os.environ.get('HL_HOME'):
    for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p; break
import test_budget          # noqa: F401  TEST_THREADS=2 holds every ffmpeg of this test
try: import cv2, numpy as np, PIL          # noqa: F401
except ImportError as e: print(f'ok 0 checks, WITHOUT {e.name}: the fast drawing was not checked'); sys.exit(0)
import test_fonts          # noqa: F401  no house font anywhere: the font of the app stands in
import exposure, film_clips, gfx, join_parts, scorebox, stamp, ways_out
PY = sys.executable
cv2.setNumThreads(1)
n = [0]; SOURCE = open(f'{HERE}/render.py').read(); FPS = 30000 / 1001; GROUPS = sys.argv[1:] or ['bands', 'light', 'plan', 'ends', 'broken', 'parts', 'lime', 'chip', 'place']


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


if 'ends' in GROUPS:      # the window of a replay of a shot holds the racket hand of the hitter and the head of a player in the back, also when the way to the ball does not
    import closeup, textwrap
    block = textwrap.dedent(SOURCE[SOURCE.index("    if tr and seg.get('hit') is not None"):SOURCE.index('    def origin(cc, r=1):')]); fr = list(range(0, 120, 2)); kp = [[900, 600, .9]] * 17; kp[9] = [1150, 500, .9]
    tr_ = {'fps': FPS, 't0': 0.0, 'players': {'3': {'f': fr, 'box': [[800, 400, 1000, 900]] * 60, 'head': [[900, 380]] * 60, 'kp': [kp] * 60}}, 'unlabelled': [{'id': -1, 'f': fr, 'box': [[1000, 200, 1040, 300]] * 60, 'head': [[1020, 200]] * 60}]}
    ns = dict(tr=tr_, seg={'hit': 1.6, 'focus': 3}, FPS=FPS, TALL=False, W=1920, TALL_VIEW=810, cw=1280, ch=720, off=15, centres=closeup.centres, c=np.array([[700.0, 650.0]] * 75), os=os, segf='x.json', ways_out=ways_out); exec(block, ns)
    check((ns['c'][20:40, 0] + 640 >= 1300 - 1).all() and (ns['c'][:, 1] - 360 <= 200).all(), ('the window of a replay', ns['c'][33]))
if 'ends' in GROUPS:      # which file the pictures of a part come from, when the part ends near the end of the 4K piece
    with tempfile.TemporaryDirectory() as td:
        made = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '1', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=4']; code = ['-c:v', 'libx264', '-preset', 'ultrafast', '-g', '15', '-pix_fmt', 'yuv420p']
        subprocess.run([*made, *code, '-movflags', '+faststart', f'{td}/whole.mp4'], check=True)
        size = os.path.getsize(f'{td}/whole.mp4'); open(f'{td}/cut.mp4', 'wb').write(open(f'{td}/whole.mp4', 'rb').read()[:int(size * 0.8)])      # it still says 4 s
        subprocess.run([*made[:-1], 'testsrc2=s=320x180:r=30:d=3.4', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=4', *code, '-c:a', 'aac', f'{td}/sound.mkv'], check=True)      # its sound is longer, and the file says 4 s
        ns = {'os': types.SimpleNamespace(environ={'HIRES': td}, path=os.path), 'json': json, 'film_clips': film_clips, 'subprocess': subprocess, 'FPS': FPS, 'video': 'v', 'W': 1, 'H': 1, 'PW': 1, 'PH': 1, 'K': 1, 'HDR': None, 'hdr': types.SimpleNamespace(kind=lambda f: None), 'reel_colour': types.SimpleNamespace(sure=lambda *a: None), 'ways_out': ways_out}
        exec(SOURCE[SOURCE.index('from types import SimpleNamespace'):SOURCE.index('def pictures(')], ns)
        def hires(name, t1, start=0.0):
            json.dump({name: {'start': start}}, open(f'{td}/index.json', 'w'))
            with contextlib.redirect_stdout(io.StringIO()): return ns['source'](start + 1.0, start + t1).hires
        check([hires('whole.mp4', t) for t in (2.0, 3.85, 3.95, 4.0, 4.05, 9.0)] == [True, True, True, True, False, False], 'a part that ends 0.05 s before the piece is drawn from it, and one that ends after it is not')
        check(hires('whole.mp4', 3.95, 7.3) and not hires('whole.mp4', 4.05, 7.3), 'on the clock of the match')
        check([hires('cut.mp4', t) for t in (2.0, 3.85, 3.95)] == [True, False, False] and ns['probe'](f'{td}/cut.mp4')[3] == 4.0, 'a file that says 4 s and whose last pictures are gone: the working video')
        check([hires('sound.mkv', t) for t in (3.35, 3.6, 3.85)] == [True, False, False] and ns['probe'](f'{td}/sound.mkv')[3] > 3.9, 'and one whose sound is longer than its pictures')
        # the plan (film_clips.real_slow, which takes the slow parts out) and the drawing agree on which film is good for a slow part
        got = {}
        for r in ('25', '30000/1001', '50', '59', '60000/1001', '60', '120'):
            subprocess.run([*made[:-1], f'testsrc2=s=64x36:r={r}:d=3', *code, f'{td}/r.mp4'], check=True); json.dump({'r.mp4': {'start': 0.0}}, open(f'{td}/index.json', 'w'))
            with contextlib.redirect_stdout(io.StringIO()): got[r] = (ns['source'](1.0, 2.0, FPS / film_clips.SLOW).hires, film_clips.real_slow(ns['probe'](f'{td}/r.mp4')[2]))
        check(got == {r: (r in ('60000/1001', '60', '120'),) * 2 for r in got}, got); json.dump({'whole.mp4': {'start': 0.0}}, open(f'{td}/index.json', 'w'))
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
    def told(a, b):
        """How far two pictures are apart, for the line of a failure."""
        d = np.abs(a.astype(int) - b.astype(int)); at = np.argwhere(d.max(-1)) if d.any() else np.zeros((1, 2), int); return f'most {d.max()}, mean {d.mean():.5f}, {(d > 0).mean():.3%} of the numbers, in the rows {at[:, 0].min()} to {at[:, 0].max()} and the columns {at[:, 1].min()} to {at[:, 1].max()} of {a.shape[1]}'
    def machine(N, real=cv2.cvtColor):
        """OpenCV of a machine that works on N columns at a time (a Mac 16, one of the cloud 64): what is left of a row it counts one by one, 1 level different."""
        def f(im, code, *a, **k):
            out = real(im, code, *a, **k); n = im.shape[1]
            if code == cv2.COLOR_HSV2BGR and n % N: out = out.copy(); rest = im[:, n // N * N:]; out[:, n // N * N:] = np.concatenate([real(rest[:, i:i + 1].copy(), code) for i in range(rest.shape[1])], 1)
            return out
        return f
    def once(k):
        """Is the way of OpenCV from HSV to BGR the same twice, and in how many columns of a row of 928 does it differ from a row of 1920? For the line of a failure."""
        hsv = cv2.cvtColor(court(k), cv2.COLOR_BGR2HSV); a = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR); b = cv2.cvtColor(hsv[:, :928].copy(), cv2.COLOR_HSV2BGR); return f"twice the same: {np.array_equal(a, cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR))}, columns that differ: {np.nonzero((a[:, :928] != b).any((0, 2)))[0].tolist()}"
    for k, N in ((1, 16), (1.5, 16), (1, 64), (1.5, 64)):
        cv2.cvtColor, own = machine(N) if N > 16 else cv2.cvtColor, cv2.cvtColor; im = court(k); im.flags.writeable = False; keep = hashlib.md5(im.tobytes()).hexdigest(); whole = exposure.apply_graduated_nd(im, plan, net_y_frac=0.52)
        for x, w in ((None, None), (0.0, 920.0), (400.3, 1003.7), (999.9, 920.0), (1300.4, 619.6), (0.0, 1920.0)):
            for fill in ('blur', 'plain'):
                d = drawer(k, TALL_FILL=fill)
                if x is not None: d['set_window'](x, w)
                got = d['stage'](d['far_light'](im, plan)); want = d['stage'](whole.copy()); check(np.array_equal(got, want), ('the light on the columns of the window is the light on the whole picture', k, x, w, fill, f'{N} columns at a time', d['window_columns'](), told(got, want), '' if np.array_equal(got, want) else once(k)))
        a, b = drawer(k)['window_columns'](); check(b - a <= 1024 * k + 32 and np.array_equal(drawer(k)['far_light'](im, plan)[:, :a], im[:, :a]), ('only the window is worked on', k, a, b))
        check(hashlib.md5(im.tobytes()).hexdigest() == keep, 'the picture of the film is not written on')
        wide = drawer(k, TALL='0'); check(np.array_equal(wide['far_light'](im, plan), whole), 'the wide picture gets the light everywhere'); cv2.cvtColor = own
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
        def counting(rows, name, film='film.json', pairs=('Pair A', 'Pair B')):
            J({'verdict': 'counted from the film', 'pairs': list(pairs), 'points': rows}, f'{D}/count.json'); seen_.clear()
            with env(**ENV(D, MARK='0', CLOCK_START='', FILM=f'{D}/{film}')), tempfile.TemporaryDirectory(dir=D) as t:
                gfx.K = 1; gfx._fonts.clear(); return scorebox.part_corner(f'{W}/{name}.json', f'{D}/points.json', f'{D}/count.json', 1920, 1080, 1, t, 2, 'p')[1], list(seen_)
        games = lambda a, b, **k: {'sets': [0, 0], 'games': [a, b], **k}
        row_ = lambda t, a, b: {'serve_t': t, 'sure': True, 'p': 0.999, 'won': None, 'before': a, 'after': b}
        # the clips c0, c1, c2 are served at 0, 100 and 200 of the clean file: 1000, 1600 and 2200 of the film
        base = [row_(1000.0, games(2, 1), games(3, 1)), row_(1600.0, games(3, 1), None)]
        g, s_ = counting(base, '01-point0'); check(len(g) == 2 and [x[2] for x in s_] == [[2, 1], [3, 1]] and s_[0][0] == ['Pair A', 'Pair B'] and s_[0][3] == {'teams': (None, None), 'maxw': scorebox.BOX_W}, ('the games before and after, and no colour of a pair', g, s_))
        g, s_ = counting(base, '02-replay0'); check([x[2] for x in s_] == [[3, 1]] and len(g) == 1, ('the replay has the games after its point', g, s_))
        g, s_ = counting(base, '03-point1'); check(len(g) == 1 and 'between(t,0.000,0.849)' in g[0] and [x[:1] + x[2:3] for x in s_] == [(['Pair A', 'Pair B'], [3, 1])], ('nobody knows the games after it: the box goes away 0.35 s after the dead ball', g, s_))
        ends = [row_(1000.0, games(2, 1, names=['Near', 'Far']), games(3, 1, names=['Far', 'Near'])), row_(1600.0, games(3, 1, names=['Far', 'Near']), None)]
        check([x[0] for name in ('01-point0', '02-replay0', '03-point1') for x in counting(ends, name)[1]] == [['Pair A', 'Pair B']] * 4, 'the words of a state for the ends of the court are never drawn')
        for pairs in (['', ''], ['Near', 'Far'], ['FAR', 'NEAR'], ['Ana & Bo', ''], ['Ana & Bo', 'near'], ['Ana & Bo', 'ANA & BO']):
            try: counting(ends, '01-point0', pairs=pairs); said = ''
            except SystemExit as e: said = str(e)
            check(said == 'no score box: the count has no names of the two teams' and not seen_, ('a count without two names is not drawn', pairs, said))
        check(counting([row_(1000.0, games(2, 1), None)], '02-replay0') == ([], []), 'and the replay of such a point has no box')
        check(counting([{'serve_t': 1000.0, 'sure': False}, *base[1:]], '01-point0') == ([], []) == counting([{'serve_t': 1000.0, 'sure': False}, *base[1:]], '02-replay0'), 'a point that the count is not sure of: no box, no box on its replay, and the reel goes on')
        check(counting([row_(100.0, games(2, 1), games(2, 1))], '03-point1') == ([], []), 'a row at 100 s of the film is not the clip at 100 s of the clean file')
        check(counting(base, '01-point0', film='none.json') == ([], []), 'a clip with no place in the film gets no box')
        for far, box in ((1.9, True), (-1.9, True), (2.1, False), (-2.1, False), (3.9, False)):
            check(bool(counting([row_(1600.0 + far, games(2, 1), games(2, 1))], '03-point1')[0]) == box, ('a row more than 2 s away is another point', far))
        # the whole reel drawn in one pass (a 4K master, and the job of the Mac): a clip that ends just after the dead ball gives its box to no other part
        def spans(rows, *lens):
            J({'verdict': 'counted from the film', 'pairs': ['Pair A', 'Pair B'], 'points': rows}, f'{D}/count.json'); names = ['01-point0', '03-point1', '02-replay0', '04-point2'][:len(lens)]
            with env(**ENV(D, MARK='0', CLOCK_START='')): c = scorebox.Corner(f'{D}/points.json', f'{D}/count.json')
            c.P['points'][2]['match_sure'] = True; got = c.lay([f'{W}/{n}.json' for n in names], lens); return [(round(a, 2), round(b, 2), st['games']) for a, b, st, _ in got[0]], got[3]
        unsure = {'serve_t': 1600.0, 'sure': False}
        got, said_ = spans([base[0], unsure], 0.7, 4.0); check(got == [(0.0, 0.7, [2, 1])] and len(said_) == 1 and '1600.0' in said_[0], ('the part ends before the box changes', got, said_))
        got, _ = spans([base[0], unsure], 1.5, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 1.5, [3, 1])], ('the part ends 0.65 s after the box changes', got))
        got, _ = spans([row_(1000.0, games(2, 1), None), unsure], 0.7, 4.0); check(got == [(0.0, 0.7, [2, 1])], ('nobody knows the score after it', got))
        got, _ = spans(base, 4.0, 4.0, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 4.0, [3, 1]), (4.0, 4.85, [3, 1])], ('a point with a known score, then one that nobody knows the score after: its replay has no box, not that of the point before', got))
        got, said_ = spans([base[0], unsure, row_(1601.5, games(3, 1), games(4, 1))], 4.0, 4.0); check(got == [(0.0, 0.85, [2, 1]), (0.85, 4.0, [3, 1])] and len(said_) == 1, ('the sure row 1.5 s after the row of the point is of another point', got, said_))
        # the ball moved the serve of c1 by 4.4 s after the count was made: the plan of the clips, beside their stretches, says where it was found first (honest.first_found). The job says as many boxes as are drawn
        import score_bridge
        late = json.load(open(f'{D}/points.json')); late['points'][1]['serve_t'] = 104.4; late['points'][2]['match_sure'] = True; J(late, f'{D}/late.json'); os.makedirs(f'{D}/match'); J({'stretches': [[0.0, 3.0]] * 3}, f'{D}/match/stretches.json')
        who_ = {'state': 'sure', 'ask': [], 'tracks': [{'track': t, 'player': f'p{t}', 'name': '', 'confidence': 0.99} for t in range(4)], 'near_pairs': [[0, 1]] * 3}; J(who_, f'{D}/match/who.json'); J({'clips': [{}] * 3}, f'{D}/match/clips.json')
        asked = {'score_count': True, 'matches': [{'code': 'A', 'score': '', 'players': [{'id': f'p{k}', 'name': q, 'team': k // 2} for k, q in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]}]}; ends = lambda a, b: games(a, b, names=['Near', 'Far'])
        def both(rows, plan):
            J({'verdict': 'counted from the film', 'pairs': ['', ''], 'points': rows}, f'{D}/match/score-count.json')
            if plan is None: os.path.exists(f'{D}/match/film-plan.json') and os.remove(f'{D}/match/film-plan.json')
            else: J(plan, f'{D}/match/film-plan.json')
            with contextlib.redirect_stdout(io.StringIO()): doc, boxes, _ = score_bridge.count_of_film(f'{D}/match', asked, late)
            J(doc, f'{D}/match/sets.json')
            with env(**ENV(D, MARK='0', CLOCK_START='', STRETCHES=f'{D}/match/stretches.json')): got = scorebox.Corner(f'{D}/late.json', f'{D}/match/sets.json').lay([f'{W}/{q}.json' for q in ('01-point0', '03-point1', '04-point2')], [4.0] * 3)[0]
            return boxes, [next((st['games'] for a, _, st, _ in got if a == at), None) for at in (0.0, 4.0, 8.0)]
        rows_ = [row_(1000.0, ends(2, 1), None), row_(1600.0, ends(3, 1), None), row_(2200.0, ends(3, 2), None)]; plan_ = lambda *f, **k: {'stretches': [[1000.0 + 500 * i, 1100.0 + 500 * i] for i in range(3)], 'serves': [[1000.0, 1010.0], [1604.4, 1620.0], [2200.0, 2210.0]], 'found': list(f), **k}; first_ = plan_(1000.0, 1600.0, 2200.0)
        check(both(rows_, first_) == (3, [[2, 1], [3, 1], [3, 2]]), ('the row at the start that was found first, in the job and in the drawing', both(rows_, first_)))
        check([both(rows_, p) for p in (None, {'plan': 'longest'})] == [(2, [[2, 1], None, [3, 2]])] * 2, ('planted: without that start neither has the box', both(rows_, None)))
        check(both([rows_[0], row_(1604.4, ends(3, 1), None), rows_[2]], first_) == (2, [[2, 1], None, [3, 2]]), 'no row at that start: no box in both, also when a row stands at the serve')
        check(both(rows_, plan_(1000.0, 1600.0, None)) == (2, [[2, 1], [3, 1], None]), 'nobody knows the start of the last rally: no box in both, though a row stands at its serve')
        check([both(rows_, p) for p in (plan_(1600.0, 1000.0, 2200.0), plan_(1000.0, 1600.0), {'found': 5}, plan_(1000.0, 1600.0, 2200.0, stretches=[[0.0, 100.0]] * 3), [1])] == [(2, [[2, 1], None, [3, 2]])] * 5, 'a plan that cannot be trusted: both do as with no such starts')
        check(both([rows_[0], {'serve_t': 1600.0, 'sure': False}, row_(1605.0, ends(3, 1), None), rows_[2]], first_) == (2, [[2, 1], None, [3, 2]]), 'a row that is not sure: no box in both, and not the one of the next point')
        check(both([rows_[0], rows_[1], row_(1604.5, ends(4, 1), None)], first_) == (2, [[2, 1], [3, 1], None]), 'one rally of two found points: the row of the first one, in both')
        with env(**ENV(D)): os.environ.pop('STRETCHES'); check(scorebox.Corner(f'{D}/late.json', f'{D}/match/sets.json').found == [], 'a drawer that is not told where the stretches are has no starts, and goes on')
        with env(**ENV(D, STRETCHES=f'{D}/match/stretches.json')), contextlib.redirect_stdout(io.StringIO()) as told_:
            J([1], f'{D}/match/film-plan.json'); check(scorebox.Corner(f'{D}/late.json', f'{D}/s.json').found == [] and told_.getvalue() == '', 'the box of the older engine has no use for them, and no word on them'); scorebox.Corner(f'{D}/late.json', f'{D}/match/sets.json'); check(told_.getvalue().count('\n') == 1, told_.getvalue())
        # a count gives no winner and no points, and its names are its own, whatever else lies in the files
        J({**json.load(open(f'{D}/points.json')), 'score_names': ['Name A', 'Name B']}, f'{D}/named.json'); J({'verdict': 'counted from the film', 'pairs': ['Pair A', 'Pair B'], 'points': base}, f'{D}/count.json')
        with env(**ENV(D)): check([scorebox.Corner(f'{D}/named.json', f'{D}/{f}').names for f in ('count.json', 's.json')] == [['Pair A', 'Pair B'], ['Name A', 'Name B']], 'the names in points.json are for the box of the older engine only')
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
        # the names of the teams in the box of a count: whole, inside the room that the titles of the clips leave free, on both reels and at each size of the reel
        import look_place
        room = {False: 1920 - 48 - look_place.corner(False, True)[1][0], True: 1080 - 40 - look_place.corner(True, True)[1][0]}; check(set(room.values()) == {scorebox.BOX_W}, ('the box is as wide as the free corner', room))
        check(40 + gfx.watermark(*stamp.MARK).shape[1] <= 1080 - 40 - scorebox.BOX_W, 'on the tall reel the widest box is beside the mark')
        short, long_, title = ['Al & Bo', 'Cy & Di'], ['Christopher & Bartholomew', 'Wilhelmina & Maximiliano'], ['The Ladies of the Late Lob', 'Unstoppables']
        box = lambda names, **k: gfx.score_box(names, None, [0, 0], [2, 1], None, teams=(None, None), **k)
        for k in (1, 1.5, 2):
            gfx.K = k; gfx._fonts.clear()
            check(np.array_equal(box(short, maxw=scorebox.BOX_W), box(short)), ('names that fit look as before', k))
            for names in (short, long_, title, ['Al & Bo', long_[0]], ['A' * 16, 'Bo'], ['Bartholomew & Bartholomew & Bart', 'Al & Bo']):
                im = box(names, maxw=scorebox.BOX_W); check(im.shape[1] <= scorebox.BOX_W * k and im.shape[0] == box(short).shape[0], ('never wider than its room, and as high as before', names, k, im.shape))
                rows, size, _ = gfx.fit_names(names, 234); check([' '.join(r) for r in rows] == [n.upper() for n in names] and max(map(len, rows)) <= 2, ('whole names, on two lines at most', rows, size))
                white = (im[..., :3].min(-1) > 200)[:, int(46 * k):-int(121 * k)]; check(not white[int(56 * k):int(58 * k)].any() and not white[0].any() and not white[-1].any(), ('no letter leaves its row', names, k))
            for m in range(7, 19):      # every line has the whole height of its letters: the stem of the first H of each of the four lines
                names = [f"{'H' * m} {'H' * m}"] * 2; rows, size, _ = gfx.fit_names(names, 234); f = gfx.font(size); q = np.zeros((200, 200, 3), np.uint8); im_ = gfx.Image.fromarray(q); gfx.ImageDraw.Draw(im_).text((20, 50), 'H', font=getattr(f, 'real', f), fill=(255,) * 3)
                tall_of = lambda a: [len(s) for s in ''.join('#' if v else ' ' for v in (a[..., :3].min(-1) > 128).any(1)).split()]; got = tall_of(box(names, maxw=scorebox.BOX_W)[:, int(46 * k):int((46 + size / 2) * k)])
                check(got == tall_of(np.asarray(im_)) * 2 * len(rows[0]), ('no line loses a row of its letters', k, size, got, tall_of(np.asarray(im_))))
        gfx.K = 1; gfx._fonts.clear()
        check(gfx.two_lines('ANA & BO') == ['ANA &', 'BO'] and gfx.two_lines('UNSTOPPABLES') == ['UNSTOPPABLES'] and gfx.two_lines('THE LADIES OF THE LATE LOB') == ['THE LADIES OF', 'THE LATE LOB'], 'where a name is broken')
        tall_ = lambda n: gfx.font(n, 'ExtraBold'); edge = gfx.tracked_w('CHRISTOPHER & BARTHOLOMEW', tall_(28), 2)
        check([gfx.fit_names(long_[:1] * 2, r) for r in (edge, edge - 1)] == [([['CHRISTOPHER & BARTHOLOMEW']] * 2, 28, 2), ([['CHRISTOPHER &', 'BARTHOLOMEW']] * 2, 26, 2)], 'one line as long as its letters are 28 high, then two lines')
        check(len(gfx.fit_names(['Al & Bo', long_[0]], 234)[0][0]) == 2, 'both rows in one form')
        # a typed score keeps its place in the row: the capitals begin 5 design pixels under the top of the row and as far as the font says
        white = (gfx.score_box(['HHH', 'HHH'], None, [0, 0], [2, 1], None)[..., :3].min(-1) > 200)[:, 46:90].any(1); top = 5 + gfx.font(36).getbbox('H')[1]
        check([int(np.argmax(white[a:])) for a in (0, 58)] == [top] * 2, ('the height of the names of a typed score', top, np.nonzero(white)[0]))
        # one long word (32: the longest title that a player can choose, TEAM_MAX of modal/serve.py): never wider than the room, whatever the letters; whole while it can be
        # with letters of 16, then with "…" at its end; the name beside it is not smaller than 16 either
        for k in (1, 1.5, 2):
            gfx.K = k; gfx._fonts.clear()
            for word in ('W' * 32, 'M' * 32, 'A' * 32, 'Supercalifragilisticexpialidociouspadelteam12', 'W' * 45, 'W' * 28 + ' & Bo', 'W' * 60 + ' & ' + 'M' * 60, 'W' * 120):
                for names in ([word, 'Bo'], ['Bo', word])[:1 + (k == 1)]:
                    im = box(names, maxw=scorebox.BOX_W); rows, size, gap = gfx.fit_names(names, 234); own = rows[names.index(word)]
                    check(im.shape[1] <= scorebox.BOX_W * k, ('never wider than its room', word, k, im.shape)); check(rows[names.index('Bo')] == ['BO'] and size >= 16, ('the other name is whole, and no letter is smaller than 16', word, k, size))
                    check(''.join(own).replace(' ', '') == word.upper().replace(' ', '') or size == 16 and gap == 0 and all(s.replace(' &', '').endswith('…') and len(s) > 9 for s in own if s != 'BO'), ('whole, or cut at its end', word, k, own, size))
            check(gfx.fit_names(['W' * 60 + ' & Bo', 'Al'], 234)[0][0][0].endswith('… &'), 'the "&" stays')
            check(gfx.fit_names(['W' * 32, 'Bo'], 234)[0][0][0].endswith('W…'), ('32 wide letters are cut', k)); own = np.nonzero((box(['W' * 32, 'Bo'], maxw=scorebox.BOX_W)[..., :3].min(-1) > 128)[int(60 * k):, int(46 * k):int(80 * k)].any(1))[0]; check(own[-1] - own[0] + 1 >= 10 * k, ('the short name beside it can be read', k, own))
            check(gfx.fit_names(['A' * 32, 'Bo'])[1:] == (36, 2) and box(['A' * 32, 'Bo']).shape[1] >= gfx.name_w('A' * 32, 36, 2) * k, 'a typed score has no limit, so it has its large letters')
            many = next(n_ for n_ in range(10, 200) if gfx.name_w('A' * n_, 16, 2) > 234); rows, size, gap = gfx.fit_names(['A' * many, 'Bo'], 234); check(rows[0] == ['A' * many] and gap == 0 and size > 16, ('whole without the space between its letters, before anything is cut', k, many, rows, size, gap))
        # the ink of a name stays in its row, all of it, and the lines of a row do not touch: capitals with accents, signs under the line, two lines
        def ink(im, k, right): a = im[..., :3].astype(int); return (np.abs(a - a[int(3 * k), int(40 * k)]).sum(-1) * (im[..., 3] > 0))[:, int(44 * k):right]
        def alone(rows, size, gap, k):
            """The ink of the same lines, each on a large sheet of its own: what stands in the box when nothing is cut off."""
            total = 0
            for s in [s for r in rows for s in r]:
                im, d = gfx._sheet('RGBA', (420, 200), gfx.INK + (235,)); gfx.put_name(d, 46, 80, s, size, gap); total += ink(gfx.rgba_to_bgra(im), k, None).sum()
            return int(total)
        for k in (1, 1.5, 2):
            gfx.K = k; gfx._fonts.clear()
            for names in (['Éléonore-Åsa & François-Özgür', 'Çiğdem-Ümit & Ångström-Ñuño'], ['Ẵngström-Ẫnna & Ẵngström-Ẫnna'] * 2, ['Jacqueline, Quincy & Ågot, Çelik'] * 2, ['Åsa & Bo', 'Ça & Él'], ['The Ängels of Århus', 'Los Niños de la Peña']):
                for maxw in (scorebox.BOX_W, 330):
                    im = box(names, maxw=maxw); rows, size, gap = gfx.fit_names(names, maxw - 186); a = ink(im, k, im.shape[1] - int(122 * k)); one, two = a[:int(56 * k)], a[int(58 * k):]
                    check(not any(x.any() for r in (one, two) for x in (r[0], r[-1])), ('no ink at the edge of a row', names, k, size)); plain = [''.join(c for c in unicodedata.normalize('NFD', n) if c != ',' and unicodedata.category(c)[0] != 'M') for n in names]; check(size >= gfx.fit_names(plain, maxw - 186)[1] - 4, ('and the letters stay as large as without the accents, or nearly', names, size, gfx.fit_names(plain, maxw - 186)[1]))
                    check(abs(int(one.sum() + two.sum()) - alone(rows, size, gap, k)) <= 0.002 * alone(rows, size, gap, k), ('nothing of a letter is cut off, and no two lines touch', names, k, size, int(one.sum() + two.sum()), alone(rows, size, gap, k)))
                    if len(rows[0]) == 2:
                        for own, lines in zip((one, two), rows): check(len(''.join('#' if v else ' ' for v in own.any(1)).split()) >= 2, ('a clear row of pixels between the two lines', lines, k, size))
        # names in other alphabets: in a font that has their letters, as script_fonts.py picks it; a script that needs shaping is one string, from left to right for the row
        SF = gfx.SF; gfx.K = 1; gfx._fonts.clear()
        def as_pillow(text, size=36):
            """The word drawn by Pillow alone, the font by the rule of script_fonts.py: the ink from its first column on."""
            p, i = SF.pick(text, gfx.house()); f = gfx.ImageFont.truetype(p, size, index=i); im = gfx.Image.new('RGBA', (600, 200), gfx.INK + (235,)); d = gfx.ImageDraw.Draw(im); y = 80 + gfx.font(size).getmetrics()[0] - f.getmetrics()[0]
            if SF.shaped(text): d.text((46, y), SF.ltr(text), font=f, fill=(255,) * 4)
            else: gfx.tracked(d, (46, y), text, f, (255,) * 4, 2)
            return ink(gfx.rgba_to_bgra(im), 1, 420)
        for first, second in (('สมชาย', 'ณัฐ'), ('กิตติ์', 'Bo'), ('ИЯ', 'ЩЁ'), ('أحمد', 'محمد'), ('Ana', 'สมชาย'), ('أحمد 1', 'Bo'), ('أحمد Bo', 'Cy')):
            for typed in (True, False):
                im = box([f'{first} & {second}', 'Cy & Di'], **({} if typed else {'maxw': scorebox.BOX_W})); a = ink(im, 1, None); rows, size, _ = gfx.fit_names([f'{first} & {second}', 'Cy & Di'], *([] if typed else [234])); check(len(rows[0]) == 1, (first, second, 'one line')); want = as_pillow(first.upper(), size); w = int(np.nonzero(want.any(0))[0].max()) + 1; y = 80 - gfx.name_places(rows[0], size, 0)[0]
                check(im.shape[0] == 114 and np.array_equal(a[1:55, :w], want[int(y) + 1:int(y) + 55, :w]) and want.sum() > 0, ('the first name of the row, as Pillow draws it alone', first, typed)); check(typed or im.shape[1] <= scorebox.BOX_W, (first, im.shape))
                check(all(SF.has_glyphs(p, t, i) for t, p, i in SF.name_parts(f'{first} & {second}'.upper(), gfx.house())), ('every letter has its picture', first, second))
        for k in (1, 2):      # where name_ink says that the ink of a line is, there it is, in every font
            gfx.K = k; gfx._fonts.clear()
            for line in ('ACES', 'สมชาย', 'กิตติ์ & BO', 'أحمد', '王伟', 'ЩЁ', 'ÅÇ'):
                for size in (36, 18):
                    im, d = gfx._sheet('RGBA', (600, 200), gfx.INK + (235,)); gfx.put_name(d, 46, 80, line, size, 2); on = np.nonzero(ink(gfx.rgba_to_bgra(im), k, None).any(1))[0]; a, b = gfx.name_ink(line, size)
                    check(abs(on[0] - 80 * k - a) <= 1 and abs(on[-1] + 1 - 80 * k - b) <= 1, ('the ink of a line', line, size, k, (on[0] - 80 * k, on[-1] + 1 - 80 * k), (a, b)))
        for k in (1, 1.5, 2):
            gfx.K = k; gfx._fonts.clear()
            for names in (['สมศักดิ์-กิตติ์พงศ์ & ณัฐวุฒิ-ปิ๊บปี้', 'ฤทธิ์ชัย-ญาญ่า & Bartholomew-José'], ['Александра-Йована & Щукина-Ёлка', 'Ana & Bo'], ['أحمد-عبدالرحمن-الطويل & محمد-عبداللطيف-القصير', 'Ana & Bo'], ['ก' * 90, 'Щ' * 90], ['ب' * 90, 'Bo']):
                im = box(names, maxw=scorebox.BOX_W); a = ink(im, k, im.shape[1] - int(122 * k)); check(im.shape[1] <= scorebox.BOX_W * k and not any(a[int(y * k)].any() for y in (0, 56, 57, 58)) and not a[int(56 * k) - 1].any() and not a[-1].any(), ('a long name in other letters stays in its row and in its room', names, k))
                for n_, lines in enumerate(gfx.fit_names(names, 234)[0]): check(len(lines) == 1 or len(''.join('#' if v else ' ' for v in a[int(58 * n_ * k):int((58 * n_ + 56) * k)].any(1)).split()) >= 2, ('and its two lines do not touch', lines, k))
        gfx.K = 1; gfx._fonts.clear()
        check(gfx.cut_name('ب' * 90, 16, 234)[0] == '…' and gfx.cut_name('กี่' * 60, 16, 234)[-2:] == unicodedata.normalize('NFC', 'กี่')[-1] + '…', 'the end of an Arabic word is at its left, and a letter keeps its marks')
        for word in ('कि' * 60, 'का' * 60, 'กี่' * 60):      # also a mark that has a width of its own
            try: SF.pick(word, gfx.house())
            except ValueError as e: check(False, ('the job draws a name in this script', word[:2], str(e)[-120:], 'the fonts of the list that are here', [p for p, _ in SF.FALLBACKS if os.path.exists(p)], 'and those that are not', [p for p, _ in SF.FALLBACKS if not os.path.exists(p)]))
            for room_ in range(200, 236): kept = gfx.cut_name(word, 16, room_)[:-1]; check(word.startswith(kept) and unicodedata.category(word[len(kept)])[0] != 'M', ('no cut between a letter and its mark', word[:2], room_, kept[-3:]))
        # the "…" stands where the last word is cut: at the left of a word that runs from the right, also after a Latin word, and at the right of a Latin word after an Arabic one
        far = 'أحمد-عبدالرحمن-الطويل-الأول-الثاني-الثالث'
        for name, want in ((far, '…' + far), ('ACES-' + far, 'ACES-…' + far), ('ACES ' + far, 'ACES …' + far), (far + ' &', '…' + far), ('أحمد SUPERCALIFRAGILISTICEXPIALIDOCIOUS', None), ('W' * 40, None)):
            got = gfx.cut_name(name, 16, 234); check(got.count('…') == 1 and gfx.name_w(got, 16, 0) <= 234 and got.endswith(' &') == name.endswith(' &'), ('one "…", and in the room', got)); got = got.removesuffix(' &')
            check(want.startswith(got) if want else got.endswith('…') and name.startswith(got[:-1]), ('the "…" is at the cut', name, got))
        check(np.array_equal(box(['Jose\u0301 & Bo', 'Cy\u200b & Di']), box(['José & Bo', 'Cy & Di'])), 'an accent that is a sign of its own, and a sign without a picture')
        # a sign that no font has goes, and the rest of the name stays; the letters of a name stay all of them, or (a count) ValueError
        FIRE, LOST = '\U0001F525', '\U00013000'      # an emoji; a letter (of old Egypt) that no font of the list has
        has_ = lambda c: any(os.path.exists(p) and c in SF.cmap(p, i) for p, i in SF.FALLBACKS); HEART = next((chr(c) for c in (0x2764, 0x2602, 0x2668, 0x260E, 0x2702) if c not in SF.cmap(gfx.house()) and has_(c)), '\u2764') + '\ufe0f'      # an emoji of which another font has a thin picture
        for name, want in (('Aces ' + HEART, 'ACES'), (HEART + ' & Bo', 'BO'), ('Ana ' + HEART + ' & Bo', 'ANA & BO'), ('Ana & ' + HEART, 'ANA'), ('Aces ' + HEART + '\u200d' + FIRE, 'ACES'), (HEART, ''), ('\u00a9\ufe0f Aces', '\u00a9 ACES'), ('1\ufe0f\u20e3 Team', '1 TEAM'), ('สมชาย\ufe0f', 'สมชาย'), ('ปี่\ufe0f', 'ปี่'),
                           ('Ana ' + FIRE + ' & ', 'ANA'), ('Ana ' + FIRE + ' &  & Bo', 'ANA & BO'), ('Ana & ' + FIRE + ' & Bo', 'ANA & BO'), ('Ana… ' + FIRE + ' & Bo', 'ANA & BO'), ('Ana ' + FIRE + '…', 'ANA…'),
                           ('Aces ' + FIRE, 'ACES'), (FIRE + 'Aces' + FIRE + FIRE + ' Club', 'ACES CLUB'), ('Ana ' + FIRE + ' & ' + FIRE + 'Bo', 'ANA & BO'), ('Ana & ' + FIRE, 'ANA'), (FIRE + ' & Bo', 'BO'), (FIRE, ''), (FIRE + ' & ' + FIRE, ''), (FIRE + ' -', ''),
                           ('Aces \U0001F469\U0001F3FD\u200d\U0001F680', 'ACES'), ('Team 1\ufe0f\u20e3 ' + FIRE, 'TEAM 1'), ('Zoë ' + FIRE + ' & สมชาย' + FIRE, 'ZOË & สมชาย'), ('กิตติ์ ' + FIRE, 'กิตติ์'), ('Анна' + FIRE + ' & أحمد', 'АННА & أحمد'), ('Ana…' + FIRE, 'ANA'), ("O'Neil & Smith-Jones " + FIRE, "O'NEIL & SMITH-JONES"), ('Ana  &  Bo', 'ANA  &  BO')):
            for whole in (True, False): check(SF.box_name(name, gfx.house(), whole) == unicodedata.normalize('NFC', want), ('what is left of a name', name, whole, SF.box_name(name, gfx.house(), whole)))
        for name, want in (('Aces ' + LOST, 'ACES'), ('Ana & ' + LOST + 'Bo' + FIRE, 'ANA & BO'), (LOST, ''), (LOST + '\u0301 Bo', 'BO')):
            check(SF.box_name(name, gfx.house(), False) == want, ('a typed score draws what can be drawn', name, SF.box_name(name, gfx.house(), False)))
            try: said = SF.box_name(name, gfx.house())
            except ValueError as e: said = str(e)
            check('no font here can draw every letter' in said, ('a count does not leave a letter out', name, said))
        check([p for t, p, i in SF.name_parts(SF.box_name('Aces ' + HEART, gfx.house()), gfx.house())] == [gfx.house()] and np.array_equal(box(['Aces ' + HEART, 'Bo']), box(['Aces', 'Bo'])), 'an emoji does not give the whole name another font')
        # two alphabets in one name, and no font that has both (the Linux image; here the fonts that have two of them are taken away): each word in its own font
        wide_ = list(SF.FALLBACKS); two_of = lambda p, i: sum(ord(c) in SF.cmap(p, i) for c in 'ส王') + sum(ord(c) in SF.cmap(p, i) for c in 'أ王') > 2
        SF.FALLBACKS[:] = [(p, i) for p, i in wide_ if os.path.exists(p) and not two_of(p, i)]; gfx._fonts.clear()
        try:
            parts = lambda s: [t for t, _, _ in SF.name_parts(s, gfx.house())]
            for name, want in (('สมชาย 王伟', ['สมชาย', ' ', '王伟']), ('أحمد 王伟', ['أحمد', ' ', '王伟']), ('أحمد محمد 王伟', ['أحمد محمد', ' ', '王伟']), ('王伟 สมชาย & BO', ['王伟', ' ', 'สมชาย', ' & ', 'BO'])):
                check([SF.box_name(name, gfx.house(), w) for w in (True, False)] == [name] * 2 and parts(name) == want and all(SF.has_glyphs(p, t, i) for t, p, i in SF.name_parts(name, gfx.house())), ('a word, a font; the words of one alphabet stay together', name, parts(name)))
                check(SF.no_font_for([name, 'Bo Li'], gfx.house()) is None and [SF.box_name(f'{name} {FIRE}', gfx.house(), w) for w in (True, False)] == [name] * 2 and SF.box_name(f'{name} {LOST}', gfx.house(), False) == name, ('a count has its box, and a typed score loses no half of a name', name))
                im = box([name, 'Bo'], maxw=scorebox.BOX_W); a = ink(im, 1, im.shape[1] - 122); check(im.shape[1] <= scorebox.BOX_W and not a[0].any() and not a[55:59].any(), ('in its room and in its row', name)); one, gap = gfx.fit_names([name, 'Bo'], 234)[1:]
                if len(gfx.fit_names([name, 'Bo'], 234)[0][0]) == 1:
                    w = int(gfx.name_w(want[0], one, gap)); alone_ = ink(box([want[0], 'Bo']) if one == 36 else im, 1, None); check(np.array_equal(a[:56, :w - 2], alone_[:56, :w - 2]) and a[:56, w + 12:].any(), ('the first word as it is alone, and the second one beside it', name))
        finally: SF.FALLBACKS[:] = wide_; gfx._fonts.clear()
        # hundreds of marks on one letter: no crash, the name beside it stays large, and a name that people have keeps all its marks
        for mark in ('\u0301', '\u0323\u0301', '\u0301\u200d', '\u0e34\u0e49', '\u093e'):
            for stack in (4, 20, 300):
                for typed in ({}, {'maxw': scorebox.BOX_W}):
                    names = ['A' + mark * stack, 'Bo']; size = gfx.fit_names(names, *([234] if typed else []))[1]; im = box(names, **typed); a = ink(im, 1, im.shape[1] - 122)
                    check(size >= 16 and not any(a[y].any() for y in (0, 55, 56, 57, 58, 113)), ('stacked marks', ascii(mark), stack, typed, size))
        check(SF.few_marks('A' + '\u0301' * 9 + 'B\u0301' + 'C' + '\u0301\u200d' * 9) == 'A' + '\u0301' * 3 + 'B\u0301' + 'C' + '\u0301\u200d' * 3 + '\u200d' * 6 and SF.few_marks('ก' + '\u0e34' * 300) == 'ก' + '\u0e34' * 8, 'three accents on a letter, and eight marks of any kind')
        for name in ('ကျော်', 'ကြွှေး', 'กิตติ์', 'ปี่', 'Ẵ', 'A\u0323\u0302\u0301', 'مُحَمَّد', 'शक्ति', 'བསྒྲུབས'): check(SF.few_marks(name) == name, ('a name of people keeps its marks', name))
        keep_, SF.few_marks = SF.few_marks, lambda t: t      # and when a letter is higher than the row all the same
        try:
            for typed in ({}, {'maxw': scorebox.BOX_W}):
                for stack in (20, 300): check(box(['A' + '\u0301' * stack, 'Bo'], **typed).shape[0] == 114 and gfx.fit_names(['A' + '\u0301' * stack, 'Bo'], *([234] if typed else []))[1] == 16, ('no crash, and no letter smaller than 16', stack, typed))
        finally: SF.few_marks = keep_
        can, SF.can_shape = SF.can_shape, lambda: False
        try: check(SF.box_name('Ana & สมชาย', gfx.house(), False) == 'ANA' and 'whole name' in SF.no_font_for(['Ana & สมชาย', 'Bo'], gfx.house()), 'a machine that cannot shape Thai: a typed score has the other name, a count has no box')
        finally: SF.can_shape = can
        for k in (1, 2):
            gfx.K = k; gfx._fonts.clear()
            for typed in ({}, {'maxw': scorebox.BOX_W}): check(np.array_equal(box(['Aces ' + FIRE, 'Ana & ' + FIRE + ' Bo'], **typed), box(['Aces', 'Ana & Bo'], **typed)) and np.array_equal(box([FIRE, 'Kings'], **typed), box(['', 'Kings'], **typed)), ('the same picture as without the sign, and an empty name', k, typed))
        gfx.K = 1; gfx._fonts.clear()
        # the box of a typed score stays, whatever its names; a count with a letter that no font has, or with two names that are then the same or empty, has none, and the run says why
        J({'verdict': 'counted from the film', 'pairs': ['Aces', 'Kings'], 'points': base}, f'{D}/plain.json'); whole_ = 'no font of the job can draw the whole name "Aces ' + LOST + '"'; same_ = 'without the signs that no font of the job can draw, the two teams do not have two different names'
        SQ = '\U0001F110', '\U0001F111'      # "A" and "B" in brackets, as one sign: a word for name_words, a sign for the fonts. A font of the cloud image has both (none of a Mac's list): `drawn` counts only the fonts that have none of the two
        def drawn(names, count):
            J({**json.load(open(f'{D}/points.json')), 'score_names': names}, f'{D}/fire.json'); J({'verdict': 'counted from the film', 'pairs': names, 'points': base}, f'{D}/count.json')
            fonts_ = list(SF.FALLBACKS); SF.FALLBACKS[:] = [(p, i) for p, i in fonts_ if os.path.exists(p) and not {ord(x) for x in SQ} & SF.cmap(p, i)]; gfx._fonts.clear()
            with env(**ENV(D)), tempfile.TemporaryDirectory(dir=D) as t, contextlib.redirect_stdout(io.StringIO()) as out:
                try: ins = scorebox.part_corner(f'{W}/01-point0.json', f'{D}/fire.json', f'{D}/{"count" if count else "s"}.json', 1920, 1080, 1, t, 2, 'p')[0]
                finally: SF.FALLBACKS[:] = fonts_; gfx._fonts.clear()
                return [gfx.cv2.imread(x) for x in ins[1::2] if 'score-' in x], [os.path.basename(x) for x in ins[1::2]], out.getvalue().strip()
        equal = lambda p, q: len(p) == len(q) > 0 and all(np.array_equal(x, y) for x, y in zip(p, q))
        for count, names, left in ((False, ['Aces ' + FIRE, 'Kings'], ['Aces', 'Kings']), (False, ['Aces ' + LOST, 'Kings'], ['Aces', 'Kings']), (False, [FIRE, 'Kings'], ['', 'Kings']), (False, [LOST, FIRE], ['', '']), (False, ['Aces ' + SQ[0], 'Aces ' + SQ[1]], ['Aces', 'Aces']), (True, ['Aces ' + FIRE, 'Kings'], ['Aces', 'Kings'])):
            got, want = drawn(names, count), drawn(left, count); check(equal(got[0], want[0]) and got[1:] == want[1:] and got[1][-1] == 'mark.png' and not got[2], ('the box stays, with what is left of the names', names, count, got[1:], want[1:]))
        for names, why in ((['Aces ' + LOST, 'Kings'], whole_), (['Kings', 'Aces ' + LOST], whole_), (['Aces ' + SQ[0], 'Aces ' + SQ[1]], same_), ([SQ[0], 'Kings'], same_)):
            got = drawn(names, True); check(got[1] == ['mark.png'] and got[2] == f'no score box: {why}', ('a count: no box, and why; the mark stays', names, got[1:]))
        # two names that are the same when they are cut: a count has no box, a typed score keeps it; at every size of the reel the same answer, and the size stays as it was
        cut_ = 'cut to the width of the box, the two teams do not have two different names'; LONG = ['W' * 30 + '1', 'W' * 30 + '2']
        got = drawn(LONG, True); check(got[1] == ['mark.png'] and got[2] == f'no score box: {cut_}', ('two rows that nobody can tell apart', got[1:])); check(drawn(LONG, False)[1][-1] == 'mark.png' and len(drawn(LONG, False)[0]) > 0 and drawn(LONG, False)[2] == '', 'a typed score keeps its box')
        for k in (1, 1.5, 2):
            gfx.K = k; gfx._fonts.clear(); check([gfx.same_rows(n) for n in (LONG, ['W' * 60, 'W' * 61], ['W' * 30 + ' & Ana', 'W' * 30 + ' & Bo'], ['1' + 'W' * 30, '2' + 'W' * 30], ['Ana & Bo', 'Cy & Di'], long_)] == [cut_, cut_, None, None, None, None] and gfx.K == k, ('which names are the same', k))
        gfx.K = 1; gfx._fonts.clear()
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
    import time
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
        # a replay at half speed of a film of 30 pictures a second: each picture twice, and up to the last pair they move; only at the end of the film do the last ones stand still. And a player has one label
        ff('-f', 'lavfi', '-t', '2', '-i', 'color=0x305070:s=1920x1080:r=30000/1001', '-f', 'lavfi', '-t', '2', '-i', 'color=0xE0E0E0:s=300x1080:r=30000/1001', '-f', 'lavfi', '-t', '2', '-i', 'sine=f=700:r=48000', '-filter_complex', "[0][1]overlay=x='200+20*n':y=0:shortest=1", '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', f'{D}/moves.mp4')
        J({'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': list(range(60)), 'box': [[860, 300, 1060, 800]] * 60, 'head': [[960, 320]] * 60}}}, f'{D}/tracks/c1.json'); still = film; film = f'{D}/moves.mp4'
        def slow_of(t0, t1, env={}, **k):
            n = int((t1 - t0) * 2 * FPS + 1e-6); J({'kind': 'replay', 't0': t0, 't1': t1, 'speed': 0.5, 'zoom': 1.0, 'cx': 960, 'cy': 540, 'look': {'n': n}, **k}, f'{w}/06-slow.json'); shutil.rmtree(f'{D}/seen', ignore_errors=True); rc, said = draw(seg=f'{w}/06-slow.json', out=f'{w}/06-slow.mp4', SRMIX='0', CACHE=f'{D}/seen', **env); check(rc == 0, said[-600:]); kept = [count(f'{D}/seen/{f}') for f in os.listdir(f'{D}/seen')]; check(kept == [round((t1 - t0) * 2 * FPS)], ('the slow pictures that are kept: those that the replay shows, not the ones that were read beside them', kept))
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', f'{w}/06-slow.mp4', '-vf', 'scale=480:270,format=gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout; V = np.frombuffer(raw, np.uint8).reshape(-1, 270, 480).astype(float); check(len(V) == n if k.get('look', 1) else n - 2 <= len(V) <= n + 1, ('the pictures of the plan', len(V), n)); return V
        steps_of = lambda V: np.abs(np.diff(V[:, 80:160], axis=0)).mean((1, 2)); V = slow_of(0.3, 1.3); q = steps_of(V); stand, move = q[::2], q[1::2]; check(move[-3:].min() > 0.4 * np.median(move) > 0.2 > 2 * stand.max(), ('each picture stands twice, and the last ones move as the others do', q[-6:].round(2), round(float(np.median(move)), 2), stand.max()))
        slow_of(0.3, 1.3, look=None)
        # a 4K piece of 60 and one of 120 pictures a second give the same replay: at half speed, not at a quarter
        at = {}; keys = {}
        for r in (60, 120):
            os.makedirs(f'{D}/hi{r}'); ff('-f', 'lavfi', '-t', '2', '-i', f'color=0x305070:s=1920x1080:r={r}000/1001', '-f', 'lavfi', '-t', '2', '-i', f'color=0xE0E0E0:s=300x1080:r={r}000/1001', '-filter_complex', "[0][1]overlay=x='200+600*t':y=0:shortest=1", '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', f'{D}/hi{r}/piece.mp4'); J({'piece.mp4': {'start': 0.0}}, f'{D}/hi{r}/index.json')
            at[r] = (slow_of(0.3, 1.3, env={'HIRES': f'{D}/hi{r}'})[:, 100, 20:460] > 150).argmax(1).astype(float)      # the left edge of the bar, inside the lime frame of a replay
            keys[r] = os.listdir(f'{D}/seen')
        check(all(abs(v[-1] - v[0] - 150) < 6 and (np.diff(v) > 0).mean() > 0.9 for v in at.values()) and np.abs(at[60] - at[120]).max() <= 3 and keys[60] != keys[120], ('a film of 120', {r: (v[0], v[-1]) for r, v in at.items()}, keys))
        # a 4K piece of 60 and one of 30 pictures a second are both drawn from the piece at the full size of a 4K master, with real pictures only and no way out
        log60 = f'{D}/cmd60.log'; bin60 = fake('log60', f'echo "$*" >> {log60}; exec $R "$@"')
        J({'kind': 'replay', 't0': 0.3, 't1': 0.8, 'speed': 0.5, 'zoom': 1.5, 'cx': 960, 'cy': 540, 'look': {'n': int(0.5 * 2 * FPS + 1e-6)}}, f'{w}/06-slow.json'); shutil.rmtree(f'{D}/seen', ignore_errors=True)
        rc, said = draw(bin60, seg=f'{w}/06-slow.json', out=f'{w}/06-slow.mp4', SRMIX='0', CACHE=f'{D}/seen', HIRES=f'{D}/hi60'); check(rc == 0 and 'minterpolate' not in open(log60).read(), ('a replay of a film of 60', rc, open(log60).read()[:300]))
        os.makedirs(f'{D}/hi30_4k'); ff('-f', 'lavfi', '-t', '1.5', '-i', 'color=0x305070:s=3840x2160:r=30000/1001', '-f', 'lavfi', '-t', '1.5', '-i', 'color=0xE0E0E0:s=600x2160:r=30000/1001', '-filter_complex', "[0][1]overlay=x='400+1200*t':y=0:shortest=1", '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', f'{D}/hi30_4k/piece.mp4'); J({'piece.mp4': {'start': 0.0}}, f'{D}/hi30_4k/index.json')
        log30 = f'{D}/cmd30.log'; bin30 = fake('log30', f'echo "$*" >> {log30}; exec $R "$@"')
        shutil.rmtree(f'{D}/seen', ignore_errors=True); rc, said = draw(bin30, seg=f'{w}/06-slow.json', out=f'{w}/06-slow.mp4', SRMIX='0', SCALE='2', REEL_THREADS='2', CACHE=f'{D}/seen', HIRES=f'{D}/hi30_4k')
        c30 = open(log30).read(); check(rc == 0 and 'source: 4K piece piece.mp4' in said and 'minterpolate' not in c30 and '-s 3840x2160' in c30 and '4K source' not in said and [count(f'{D}/seen/{f}') for f in os.listdir(f'{D}/seen')] == [round(0.5 * 2 * FPS)], ('4K30: each picture twice, cut from the 4K piece, and all the pictures of the replay', rc, said[-400:], c30[:400]))
        who = {'track': f'{D}/tracks/c1.json', 'focus': 0, 'focus_name': 'Nora', 'focus_team': 0}; low = lambda V: V[len(V) // 2, 225:262, 10:120]
        bare, name, more = (low(slow_of(0.3, 0.8, **k)) for k in (who, {**who, 'title': 'Nora'}, {**who, 'title': 'Nora', 'sub': 'the winning shot'})); check(min(np.abs(bare - name).max(), np.abs(bare - more).max()) > 40, ('the line in the corner has the name for the whole replay, also when it says only the name (then no tag: test_name_tags.py); a line with more words stays', np.abs(bare - name).max(), np.abs(bare - more).max()))
        check(np.abs(low(slow_of(0.3, 0.8, title='Nora')) - bare).max() > 40, 'without a tag the card stays'); film = still; os.remove(f'{w}/06-slow.mp4')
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
        # The older way leaves each change of colours to ffmpeg, whose quick way rounds down (film_clips.EXACT): three encodes of it were up to 4 of 255 too dark. What is compared here is the drawing, so the older way gets an ffmpeg that rounds exactly.
        exact = 'bicubic' + film_clips.EXACT; os.makedirs(f'{D}/exact'); real = shutil.which('ffmpeg'); older = f'{D}/exact' + os.pathsep + os.environ['PATH']
        with open(f'{D}/exact/ffmpeg', 'w') as fh: fh.write(f'#!/bin/bash\na=(); g=; while [ $# -gt 1 ]; do a+=("$1"); case "$1" in -vf|-filter_complex) a+=("sws_flags={exact};$2"); g=1; shift;; esac; shift; done\n[ "$g" ] || a+=(-sws_flags {exact})\nexec "{real}" "${{a[@]}}" "$1"\n')
        os.chmod(f'{D}/exact/ffmpeg', 0o755)
        for k, s in (('wide', '2880x1620'), ('tall', '1620x2880')): ff('-f', 'lavfi', '-t', '0.5', '-i', f'color=0x406080:s={s}:r=30000/1001', '-f', 'lavfi', '-t', '0.5', '-i', 'sine=f=300:r=48000', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', f'{D}/versus-{k}.mp4')
        PLAN = [('00-versus', {'kind': 'file', 'path': f'{D}/versus-wide.mp4', 'path_tall': f'{D}/versus-tall.mp4'}), ('01-point0', {'kind': 'clip', 't0': 0.3, 't1': 1.7, 'dead': 0.8, 'names': [], 'team': [], 'hits': []}),
                ('02-replay0', {'kind': 'replay', 't0': 0.5, 't1': 0.9, 'zoom': 1.5, 'cx': 900, 'cy': 500}), ('03-outro', {'kind': 'card', 'dur': 0.6})]
        def draw(job):
            how, lay, name = job; w = f'{D}/{how}-{lay}'; e = {**os.environ, **ENV(D, SCALE=K, SRMIX='0', CACHE=f'{D}/cache-{how}-{lay}', COUNTER='0'), **({'TALL': '1'} if lay == 'tall' else {})}
            if not has_text: e['CLOCK_START'] = ''
            if how == 'new': e.update(FINAL=f'{D}/points.json', FINAL_SCORE=f'{D}/s.json')
            else: e['PATH'] = older
            r = subprocess.run([sys.executable, f'{HERE}/render.py', film, f'{w}/{name}.json', f'{w}/{name}.mp4'], capture_output=True, text=True, env=e)
            return None if r.returncode == 0 and os.path.exists(f'{w}/{name}.mp4') else (job, r.stderr[-1500:])
        jobs = [(how, lay, name) for how in ('old', 'new') for lay in ('wide', 'tall') for name, _ in PLAN]
        for how, lay, name in jobs:
            w = f'{D}/{how}-{lay}'; os.makedirs(w, exist_ok=True); d = dict(dict(PLAN)[name]); d.update({'image': f"{D}/card{'-tall' if lay == 'tall' else ''}.png"} if d['kind'] == 'card' else {}); J(d, f'{w}/{name}.json')
        with cf.ThreadPoolExecutor(3) as ex: bad = [r for r in ex.map(draw, jobs) if r]
        check(not bad, bad)
        def box(work, reel, out, score='s.json'):
            """scorebox.py on a joined reel, as the finish runs it."""
            return subprocess.run([sys.executable, f'{HERE}/scorebox.py', reel, work, f'{D}/points.json', f'{D}/{score}', out, '16'], capture_output=True, text=True, env={**os.environ, **ENV(D, SCALE=K), 'PATH': older, **({} if has_text else {'CLOCK_START': ''})})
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
            ff('-i', f'{D}/old-{lay}-s.mp4', '-vf', f'scale={size}:flags=lanczos{film_clips.EXACT}', '-fps_mode', 'passthrough', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-an', f'{D}/o.mp4')
            A, B = read(f'{D}/o.mp4'), read(f'{D}/new-{lay}-s.mp4')
            gfx.K = 1; gfx._fonts.clear(); mk = gfx.watermark(*stamp.MARK); mh, mw = mk.shape[:2]; ex, ey = (40, 36) if lay == 'tall' else (48, 40); start = np.cumsum([0] + pk)
            if len(A) != len(B):      # the older encode closed the small gaps between the parts with a copy of a picture
                A = np.concatenate([read(f'{D}/o.mp4')[:0]] + [A[i:i + 1] for i in [min(range(len(A)), key=lambda j: abs(j - len(A) * q / len(B))) for q in range(len(B))]])
            for part, kind in enumerate(('file', 'clip', 'replay', 'card')):
                a, b = start[part], start[part + 1]; mid = (a + b) // 2; at = B[a:b, ey:ey + mh, ex:ex + mw].astype(np.float32)
                p = psnr(A[mid], B[mid]); check(p > 38, ('the picture is the older one', lay, kind, p))
                dm = np.abs(A[mid].reshape(-1, 3).mean(0) - B[mid].reshape(-1, 3).mean(0)).max(); check(dm < 0.3, ('the colours are the older ones', lay, kind, float(dm)))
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

if 'lime' in GROUPS:      # the colours of a part that goes out are those of its name, also from an ffmpeg that does not hear "-colorspace" (6.1 of Ubuntu 24.04)
    sys.path.insert(0, f'{HERE}/modal'); import rehearse; got = {}; far = lambda v: max(abs(a - b) for a, b in zip(v, rehearse.LIME))
    with tempfile.TemporaryDirectory() as D:
        for how in ('new', 'old'):
            os.makedirs(f'{D}/{how}'); was = os.environ['PATH']; os.environ['PATH'] = (rehearse.older(D) + os.pathsep if how == 'old' else '') + was
            try: got[how] = {**rehearse.lime_of_a_part(f'{D}/{how}'), **rehearse.lime_of_an_opening(f'{D}/{how}')}
            finally: os.environ['PATH'] = was
    check(len(got['new']) == 4 and got['new'] == got['old'] and max(map(far, got['new'].values())) <= 2, ('the lime of a part, drawn larger and with a look at its size, and of an opening with a look and without one', got))
    check(SOURCE.count("+ film_clips.TO709") == 1 and film_clips.TO709 == '+accurate_rnd+full_chroma_int+bitexact:out_color_matrix=bt709,setparams=colorspace=bt709', 'the last step of the graph names the colours')

if 'chip' in GROUPS:      # a part has the same pictures on each machine: drawn with the code for this processor, and by an ffmpeg that leaves it out. Without film_clips.EXACT they are 0.1 to 1.2 of 255 apart
    sys.path.insert(0, f'{HERE}/modal'); import rehearse
    with tempfile.TemporaryDirectory() as D:
        def ff(*a): subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *a], check=True)
        def J(x, f): json.dump(x, open(f, 'w'))
        C = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv']; made = lambda f, w, h, r, d: ff('-f', 'lavfi', '-i', f'testsrc2=s={w}x{h}:r={r}:d={d},format=rgb24', '-f', 'lavfi', '-i', f'sine=f=500:r=48000:d={d}', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', *C, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '10', '-c:a', 'aac', '-ac', '2', f)
        made(f'{D}/film.mp4', 1920, 1080, '30000/1001', 1.2); os.makedirs(f'{D}/hires'); made(f'{D}/hires/clean4k.mp4', 2880, 1620, '60000/1001', 1.2); J({'clean4k.mp4': {'start': 0.0}}, f'{D}/hires/index.json'); os.makedirs(f'{D}/hires4k'); ff('-i', f'{D}/hires/clean4k.mp4', '-t', '0.7', '-vf', 'scale=3840:2160:flags=neighbor,noise=alls=12:all_seed=5', *C, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '14', '-an', f'{D}/hires4k/clean4k.mp4'); J({'clean4k.mp4': {'start': 0.0}}, f'{D}/hires4k/index.json'); made(f'{D}/open.mp4', 1920, 1080, '30000/1001', 0.3); J({'points': [{'id': 'c0', 'serve_t': 0.3, 't0': 0.2, 't1': 0.6, 'end_t': 0.5}]}, f'{D}/points.json')
        cv2.imwrite(f'{D}/card.png', court(1.5)); os.makedirs(f'{D}/bin'); rehearse.plain_ffmpeg(f'{D}/bin'); clip = {'kind': 'clip', 't0': 0.2, 't1': 0.5, 'dead': 0.4, 'names': [], 'team': [], 'hits': []}; again = {'kind': 'replay', 't0': 0.2, 't1': 0.4, 'zoom': 1.4, 'speed': 0.5, 'cx': 960, 'cy': 600}
        A = {'a clip from the 4K file': (clip, 1.5, 'hires'), 'a clip from the 4K file, made smaller': (clip, 1, 'hires4k'), 'a clip from the working copy': (clip, 1, False), 'a replay from the 4K file': (again, 1.5, 'hires'), 'a replay from the working copy': (again, 1, False),
             'a card': ({'kind': 'card', 'dur': 0.3, 'image': f'{D}/card.png'}, 1.5, False), 'an opening': ({'kind': 'file', 'path': f'{D}/open.mp4'}, 1.5, False), 'an opening with a look': ({'kind': 'file', 'path': f'{D}/open.mp4', 'look': {'n': 8}}, 1.5, False)}
        def raw(f): return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-map', '0:v:0', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-'], capture_output=True, check=True).stdout, np.uint8).astype(int)
        def part(name, no):
            s, k, hires = A[name]; w = f'{D}/{list(A).index(name)}{no}'; os.makedirs(w); f = f'{w}/00-{"point0" if s["kind"] in ("clip", "replay") else "part"}'; J(s, f + '.json')
            env = dict(os.environ, PATH=f'{D}/bin' + os.pathsep + os.environ['PATH'], NO_CHIP=no, SCALE=str(k), SRMIX='0', COUNTER='0', MISSING='skip', MARK='1', CLOCK_START='', FINAL=f'{D}/points.json', FINAL_SCORE='-', CACHE=f'{w}/cache', **({'HIRES': f'{D}/{hires}'} if hires else {})); env.pop('TALL', None)
            r = subprocess.run([PY, f'{HERE}/render.py', f'{D}/film.mp4', f + '.json', f + '.mp4'], capture_output=True, text=True, env=env); check(r.returncode == 0, (name, r.stderr[-500:])); return raw(f + '.mp4')
        with cf.ThreadPoolExecutor(2) as P: B = {q: [P.submit(part, q, no) for no in ('', '1')] for q in A}; B = {q: [x.result() for x in v] for q, v in B.items()}
    for q, (a, b) in B.items(): check(len(a) == len(b) > 0, (q, 'the number of pictures', len(a), len(b))); d = np.abs(a - b); print(f'{q}: mean {d.mean():.4f}, most {d.max()}, {(d > 0).mean():.2%} of the numbers'); check(d.mean() < 0.002, ('the pictures hang on the processor', q, float(d.mean()), int(d.max())))

if 'place' in GROUPS:      # the colour of a part stands where its light stands: marks of 24 px, half of them on an odd column, as a card, an opening and a clip from a film as a phone writes it (colour samples at the left)
    with tempfile.TemporaryDirectory() as D:
        def ff(*a, **k): return subprocess.run(['ffmpeg', '-v', 'error', '-y', *a], check=True, capture_output=True, **k).stdout
        def J(x, f): json.dump(x, open(f, 'w'))
        spots = [(300 + 97 * i, 200 + 51 * i) for i in range(12)]; dyes = [(200, 60, 60), (60, 200, 60), (60, 60, 200), (200, 60, 200), (60, 200, 200), (200, 200, 60)]
        def marks(k):
            im = np.full((int(1080 * k), int(1920 * k), 3), 60, np.uint8)
            for i, (x, y) in enumerate(spots): im[int(y * k):int((y + 24) * k), int((x - 12) * k):int((x + 12) * k)] = dyes[i % 6]
            return im
        for k in (1, 2): cv2.imwrite(f'{D}/card-{k}.png', marks(k)[..., ::-1])
        C = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-chroma_sample_location', 'left']
        ff('-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '1920x1080', '-r', '30000/1001', '-i', '-', '-f', 'lavfi', '-i', 'sine=f=500:r=48000:d=1.2', '-vf', f'scale=flags=bicubic{film_clips.EXACT}+full_chroma_inp:out_color_matrix=bt709:out_h_chr_pos=0,format=yuv420p', *C, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '4', '-c:a', 'aac', '-ac', '2', f'{D}/film.mp4', input=marks(1).tobytes() * 36)
        J({'points': [{'id': 'c0', 'serve_t': 0.3, 't0': 0.2, 't1': 0.6, 'end_t': 0.5}]}, f'{D}/points.json')
        def off(f, at):
            """How far the colour of the marks stands beside their light, in pixels of the reel (+ is to the right). Each centre is weighed over all pixels of a mark: no threshold for an edge."""
            a = np.frombuffer(ff('-ss', str(at), '-i', f, '-frames:v', '1', '-vf', f'scale=flags=bicubic{film_clips.EXACT}:in_color_matrix=bt709:in_h_chr_pos=0,format=rgb24', '-f', 'rawvideo', '-'), np.uint8).reshape(1080, 1920, 3).astype(float); Y = a @ [0.2126, 0.7152, 0.0722]; got = [[], []]
            for x, y in spots:
                for which, p in ((0, Y), (1, a[..., 0] - Y), (1, a[..., 2] - Y)):
                    w = p[y - 15:y + 39, x - 30:x + 30]; w = np.abs(w - np.median(w)); w[w < 1.5] = 0
                    if w.sum() > 200: got[which].append(float((w.sum(0) * (np.arange(60) + 0.5)).sum() / w.sum()) - 30)
            return float(np.mean(got[1]) - np.mean(got[0]))
        for name, s, k in (('a card drawn at 1920', {'kind': 'card', 'dur': 1.2, 'image': f'{D}/card-1.png'}, 1), ('a card drawn at 3840', {'kind': 'card', 'dur': 1.2, 'image': f'{D}/card-2.png'}, 2), ('an opening', {'kind': 'file', 'path': f'{D}/film.mp4'}, 1), ('a clip', {'kind': 'clip', 't0': 0.2, 't1': 0.5, 'dead': 0.4, 'names': [], 'team': [], 'hits': []}, 1)):
            w = f'{D}/{name.replace(" ", "-")}'; os.makedirs(w); f = f'{w}/00-{"point0" if s["kind"] == "clip" else "part"}'; J(s, f + '.json')
            env = dict(os.environ, SCALE=str(k), SRMIX='0', COUNTER='0', MISSING='skip', MARK='1', CLOCK_START='', FINAL=f'{D}/points.json', FINAL_SCORE='-', CACHE=f'{w}/cache'); [env.pop(x, None) for x in ('TALL', 'HIRES')]
            r = subprocess.run([PY, f'{HERE}/render.py', f'{D}/film.mp4', f + '.json', f + '.mp4'], capture_output=True, text=True, env=env); check(r.returncode == 0, (name, r.stderr[-500:])); far = off(f + '.mp4', 0.6 if s['kind'] == 'card' else 0.15);      # a card comes up out of the black
            print(f'{name}: the colour is {far:+.3f} px beside its light'); check(abs(far) < 0.2, ('the colour stands beside its light', name, far))
print('ok', n[0], 'checks')
