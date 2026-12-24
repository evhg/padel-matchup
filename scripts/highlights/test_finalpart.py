"""Tests of the fast drawing: the bands of the vertical reel from a small picture (render.py), and a part drawn as it goes out
(FINAL): its corner, its size, and a finish that only joins. Made-up films, drawn by render.py itself and by the older steps.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_finalpart.py [names of the groups]      (ffmpeg, opencv, pillow; about 40 seconds)"""
import concurrent.futures as cf, contextlib, hashlib, io, json, os, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
if not os.environ.get('HL_HOME'):
    for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p; break
import cv2, numpy as np
import exposure, gfx, join_parts, scorebox, stamp
cv2.setNumThreads(1)
n = [0]; SOURCE = open(f'{HERE}/render.py').read(); FPS = 30000 / 1001; GROUPS = sys.argv[1:] or ['bands', 'light', 'plan', 'parts']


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
            def run(cmd, **kw): cmds.append(cmd); s = ' '.join(cmd); return types.SimpleNamespace(stdout=f'{w},{h}' if 'width,height' in s else '' if 'comment' in s else str(L), returncode=0)
            real = scorebox.subprocess; scorebox.subprocess = types.SimpleNamespace(run=run)
            try:
                with env(**ENV(D, SCALE=str(k))), contextlib.redirect_stdout(io.StringIO()): scorebox.main('reel.mp4', W, f'{D}/points.json', f'{D}/s.json', 'out.mp4')
            finally: scorebox.subprocess = real
            g = cmds[-1][cmds[-1].index('-filter_complex') + 1].split(';')
            place = lambda rows: sorted(x.split(']')[-2].split(":enable='")[0].split('gmtime')[0] + x.split('fontsize')[-1].split(':enable')[0] * ('drawtext' in x) for x in rows)
            mine = [x for name, _ in plan for x in corner(name, w, h, k)['g']]; marks = [x for x in mine if f'overlay={int((40 if h > w else 48) * k)}:{int((36 if h > w else 40) * k)}:' in x]
            check(set(place(mine)) == set(place(g)) and len(marks) == 5, ('every part has the places of the reel', w, h, set(place(mine)) ^ set(place(g)), len(marks)))
        gfx.score_box = paint
        # the box of the tall reel stands under the clock, also on a part that has no clock itself
        y = lambda name, **e: int(corner(name, 1080, 1920, 1, **e)['g'][0].split(':enable')[0].split(':')[-1]); check((y('01-point0'), y('02-replay0'), y('01-point0', CLOCK_START='')) == (88, 88, 36), ('the height of the box', y('01-point0'), y('02-replay0')))


def ff(*a): subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '1', *a], check=True)
def look(f, what, *more): return subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', *more, '-show_entries', what, '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip().strip(',')
def read(f):
    w, h = map(int, look(f, 'stream=width,height').split(',')[:2]); raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '1', '-i', f, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
def psnr(a, b): return 10 * np.log10(255 ** 2 / max(1e-9, float(np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2))))
def coded(f): return hashlib.md5(subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-map', '0:v:0', '-c', 'copy', '-f', 'h264', '-'], capture_output=True, check=True).stdout).hexdigest()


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
                check(look(p, 'stream=width,height,pix_fmt,color_space') == f'{RW},{RH},yuv420p,bt709', ('the size and the colours of a final part', p, look(p, 'stream=width,height,pix_fmt,color_space')))
                check('K' in look(p, 'packet=flags', '-read_intervals', '%+#1').split('\n')[0] and scorebox.has_corner(p), ('a final part starts with a key frame and says that it has its corner', p))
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
        # 5. an encoder that fails is an error of the drawer, never a silent part: when it stops early, and when it fails on its last picture
        r = subprocess.run([sys.executable, f'{HERE}/render.py', film, f'{D}/new-wide/03-outro.json', f'{D}/none/x.mp4'], capture_output=True, text=True, env={**os.environ, 'SCALE': '1'}); check(r.returncode != 0, 'a part that ffmpeg could not write must stop the drawer')
        ns = {'out': 'x.mp4'}; exec(SOURCE[SOURCE.index('def finish(enc):'):SOURCE.index('def ease(x)')], ns); enc = lambda code: types.SimpleNamespace(stdin=types.SimpleNamespace(close=lambda: None), wait=lambda: code)
        try: ns['finish'](enc(1)); said = ''
        except SystemExit as e: said = str(e)
        check('ffmpeg failed on x.mp4' in said and ns['finish'](enc(0)) is None and 'enc.wait()' not in SOURCE.replace('if enc.wait():', ''), 'every part waits for its encoder and looks at how it ended')

print('ok', n[0], 'checks')
