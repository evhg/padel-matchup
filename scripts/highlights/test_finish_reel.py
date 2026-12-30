"""A made-up reel of flat colours through the real `render_part` and `finish_layout` of modal/fastreel.py, with a folder in the place of the volume: an
opening, two points with names, a score box and a clock, a replay, a card of numbers, an end card, crowd and music. Every picture of the
result is looked at. Then jobs that go on after a break: older parts, one part missing, both kinds, broken files, a shorter plan.
run: HL_HOME=<folder with fonts/> python scripts/highlights/test_finish_reel.py [reel] [resume]      (ffmpeg with drawtext; about 60 seconds for each group; TEST_THREADS=2: a limit for each ffmpeg)"""
import concurrent.futures as cf, hashlib, json, os, shutil, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
if not os.environ.get('HL_HOME'):
    for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p; break
import test_budget          # noqa: F401  TEST_THREADS=2 holds every ffmpeg of this test
import cv2, numpy as np
import gfx, join_parts, scorebox
cv2.setNumThreads(1)
n = [0]; FPS = 30000 / 1001; GROUPS = sys.argv[1:] or ['reel', 'resume']; FONTS = os.path.join(os.path.realpath(os.environ['HL_HOME']), 'fonts'); SCALE = 1.5


def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)


if 'drawtext' not in subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout: sys.exit('this ffmpeg has no drawtext: the clock cannot be checked')
J = lambda d, f: json.dump(d, open(f, 'w'))
def ff(*a): subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '1', *a], check=True)
def told(f, what, s=None): return subprocess.run(['ffprobe', '-v', 'error', *(['-select_streams', s] if s else []), '-show_entries', what, '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip().strip(',')
def count(f): return int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip().strip(','))
def coded(f, s): return hashlib.md5(subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-map', f'0:{s}:0', '-c', 'copy', '-f', {'v': 'h264', 'a': 'adts'}[s], '-'], capture_output=True, check=True).stdout).hexdigest()


class Any:
    def __getattr__(self, name): return lambda *a, **k: self


def job(R, tag=''):
    """modal/fastreel.py with the folder R in the place of /vol, /work and /tmp, and this folder in the place of /root/hl."""
    src = open(f'{HERE}/modal/fastreel.py').read(); os.makedirs(f'{R}/tmp{tag}', exist_ok=True)
    for a, b in (("'/work'", f"'{R}/home{tag}'"), ("f'/work/", f"f'{R}/home{tag}/"), ('/tmp/', f'{R}/tmp{tag}/'), ('/vol', f'{R}/vol'), ('/root/hl', HERE)): src = src.replace(a, b)
    app = types.SimpleNamespace(function=lambda *a, **k: (lambda f: f), local_entrypoint=lambda *a, **k: (lambda f: f)); vol = types.SimpleNamespace(reload=lambda: None, commit=lambda: None)
    sys.modules['modal'] = types.SimpleNamespace(App=lambda *a, **k: app, Volume=types.SimpleNamespace(from_name=lambda *a, **k: vol), Secret=types.SimpleNamespace(from_dict=lambda *a, **k: 0, from_name=lambda *a, **k: 0),
                                                 Image=types.SimpleNamespace(from_registry=lambda *a, **k: Any(), debian_slim=lambda *a, **k: Any()))
    m = types.ModuleType('fastreel' + tag); m.__file__ = f'{HERE}/modal/fastreel.py'; exec(compile(src, m.__file__, 'exec'), m.__dict__); return m


GREY = (240, 246, 236)      # b, g, r of the film: light, so that one plate of the mark and two are not the same on the dark bands of the tall reel
def world(R, full=True):
    """The store of a job whose clips are cut and whose players are known: -> (the work folder, its match folder)."""
    W = f'{R}/vol/work'; M = f'{W}/match'; A = f'{R}/vol/assets'; os.makedirs(f'{M}/kf'); os.makedirs(f'{A}/cheers'); os.makedirs(f'{A}/models'); os.symlink(FONTS, f'{A}/fonts')
    os.makedirs(f'{R}/bin'); open(f'{R}/bin/python', 'w').write(f'#!/bin/bash\nexec {sys.executable} "$@"\n'); os.chmod(f'{R}/bin/python', 0o755)
    colour = '0x%02x%02x%02x' % GREY[::-1]
    # the sound of the film: silence, and a tone of 0.1 s at each whole second
    beat = "aevalsrc='0.5*sin(2*PI*900*t)*lt(mod(t,1),0.1)|0.5*sin(2*PI*900*t)*lt(mod(t,1),0.1)':s=48000"
    for f, s, r in ((f'{W}/proxy.mp4', '1920x1080', '30000/1001'), (f'{W}/clean4k.mp4', '2880x1620', '60000/1001')):
        ff('-f', 'lavfi', '-t', '9', '-i', f'color={colour}:s={s}:r={r}', '-f', 'lavfi', '-t', '9', '-i', beat, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', f)
    J({'clean4k.mp4': {'start': 0.0}}, f'{W}/index.json'); J({'clips': [[100.0, 104.0], [3700.0, 3705.0]]}, f'{W}/film.json'); J({'stretches': [[0.0, 4.0], [4.0, 9.0]]}, f'{M}/stretches.json')
    J({'film_start': '2026-12-03T09:32:56+07:00'}, f'{M}/request.json')
    J({'names': {str(i): f'P{i}' for i in range(4)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'P0 & P1', 'pair_b': 'P2 & P3', 'score': '6-4', 'date': '3 December 2026', 'venue': ''}, f'{M}/match-1.json')
    fr = list(range(270)); box = lambda x, y, h: {'f': fr, 'box': [[x, y, x + h * 0.4, y + h]] * 270, 'head': [[x + h * 0.2, y + 10]] * 270,
                                                'kp': [[[x + h * 0.2 + d, y + 0.08 * h, 0.9] for d in (0, -4, 4, -8, 8)] + [[x + h * 0.2, y + 0.5 * h, 0.9]] * 12] * 270}          # a pose with a clear head: a name tag stands only over such a head (name_tags.py)
    J({'t0': 0.0, 'fps': FPS, 'far': [2, 3], 'players': {'0': box(700, 560, 330), '1': box(1150, 560, 330), '2': box(820, 380, 110), '3': box(1040, 380, 110)}}, f'{M}/c.json')
    point = lambda i, a, **k: {'id': f'c{i}', 'serve_t': a + 0.4, 'start_t': a, 'last_t': a + 1.0, 'dead_t': a + 1.1, 'next_serve_t': a + 3.0, 'track': f'{M}/c.json', 'match_sure': True, 'title': f'Rally {i + 1}', 'won': i, 'planned': True, **k}
    P = {'points': [point(0, 0.5, **({'cheer': 'c.wav', 'replay': {'who': 0, 't': 1.59, 'before': 0.71, 'after': 0.61, 'zoom': 1.3, 'wide': True}} if full else {})), point(1, 5.0)], 'score_box': True, 'outro': 'Your match. Your highlights.'}
    if full: P['card'] = {'title': 'Numbers', 'rows': [['8', 'rallies'], ['12', 'shots'], ['31', 'seconds']], 'stagger': 0.1, 'hold_after': 0.3}
    J(P, f'{M}/points.json')
    st = lambda a, b: {'sets': [0, 0], 'serving': 0, 'games': [1, 2], 'points': [a, b]}
    J({'verdict': 'agrees with the final score', 'pairs': ['P0 & P1', 'P2 & P3'], 'points': [{'serve_t': 100.9, 'sure': True, 'before': st('0', '0'), 'after': st('15', '0'), 'won': 0}, {'serve_t': 3701.4, 'sure': True, 'before': st('30', '0'), 'after': st('30', '15'), 'won': 1, 'early': 0.2}]}, f'{M}/score-sets.json')
    open(f'{M}/kf_times.txt', 'w').write('0\n4\n'); [cv2.imwrite(f'{M}/kf/{i:06d}.jpg', np.full((1080, 1920, 3), GREY, np.uint8)) for i in (1, 2)]
    if full:
        for k, s in (('wide', '1920x1080'), ('tall', '1080x1920')): ff('-f', 'lavfi', '-t', '0.7', '-i', f'color=0x406080:s={s}:r=30000/1001', '-f', 'lavfi', '-t', '0.7', '-i', 'sine=f=300:r=48000', '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', f'{M}/versus-m1-{k}.mp4')
        ff('-f', 'lavfi', '-t', '1.5', '-i', 'anoisesrc=c=pink:r=48000:a=0.2', f'{A}/cheers/c.wav'); ff('-f', 'lavfi', '-t', '40', '-i', "aevalsrc='0.3*sin(2*PI*110*t)*lt(mod(t,0.6),0.2)':s=44100", '-ac', '2', f'{A}/kicksmash-music-bounce.mp3')
        J({'DROP': 7.2, 'BPM': 100, 'BARS': 4}, f'{A}/kicksmash-music-bounce.json')
    return W, M


def plan(m, W, tall):
    """The plan of one layout, as `run_make` asks for it. -> the segments"""
    work = f"{W}/match/{'reel-tall' if tall else 'reel'}"; e = dict(m.home(W), SCALE=str(SCALE), HIRES=W, VERSUS=f'{W}/match/versus-m1', COUNTER='0', **({'TALL': '1', 'TALL_FOLLOW': '1'} if tall else {}))
    _, log = m.sh(['python', f'{HERE}/reel_points.py', f'{W}/proxy.mp4', f'{W}/match/points.json', f'{W}/match/match-1.json', work, f'{W}/x.mp4', 'plan'], env=e)
    return work, [f'{work}/{l.strip()}' for l in log.splitlines() if l.startswith('  ') and l.strip().endswith('.json')]


def older(m):
    """The same job before 25 December 2026: a part is drawn at SCALE, with no corner."""
    keep = m.final_env; m.final_env = lambda *a: {}; return lambda: setattr(m, 'final_env', keep)


def pictures(f, box):
    """Every picture of a file, only this part of it: x, y, w, h."""
    x, y, w, h = box; raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '1', '-i', f, '-fps_mode', 'passthrough', '-vf', f'format=bgr24,crop={w}:{h}:{x}:{y}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(np.float32)


def small(im): return cv2.resize(im, None, fx=1 / SCALE, fy=1 / SCALE, interpolation=cv2.INTER_AREA).astype(np.float32)
def look(reel, work, tall, T, said=''):
    """The delivered reel against what the plan says, on every picture: the mark, the clock, the score box. The places are written here a second time."""
    WW, HH = (1080, 1920) if tall else (1920, 1080); segs = sorted(f for f in os.listdir(work) if f.endswith('.json') and f[:2].isdigit() and '.follow.' not in f); lens = [count(f'{work}/{s[:-5]}.mp4') for s in segs]
    gfx.S = os.path.dirname(FONTS); gfx.K = SCALE; gfx._fonts.clear(); big = gfx.watermark('https://kicksma.sh', 'Set up a match in 10 seconds'); cv2.imwrite(f'{T}/mark-{tall}.png', big); mark = small(big); mh, mw = mark.shape[:2]; mx, my = (40, 36) if tall else (48, 40)
    check(told(reel, 'stream=width,height', 'v:0') == f'{WW},{HH}' and count(reel) == sum(lens), ('the reel has its size and all the pictures of its parts', said, told(reel, 'stream=width,height', 'v:0'), count(reel), lens))
    at = pictures(reel, (mx - 8, my, mw + 8, mh)); plate = mark[..., 3] > 200
    def box(before, after, hot):
        st = lambda a, b: gfx.score_box(['P0 & P1', 'P2 & P3'], 0, [0, 0], [1, 2], [a, b], hot); return small(st(*(after if hot is not None else before)))
    states = {'a': box(('0', '0'), None, None), 'b': box(None, ('15', '0'), 0), 'c': box(('15', '0'), None, None), 'd': box(('30', '0'), None, None), 'e': box(None, ('30', '15'), 1), 'f': box(('30', '15'), None, None)}
    # when the box changes, in pictures of the part: 0.35 s after the dead moment, less "early", and 1.25 s of a white row
    turn = {'point0': (1.45, 'abc'), 'point1': (1.25, 'def'), 'replay0': (-9.0, 'ccc')}
    seen = {}
    def drawn(ground, marks=0, text=''):
        """A picture of one colour with the mark on it so many times, and this time of day: what the reel should look like, by a filter written here."""
        ground = [3 * int(round(v / 3)) for v in ground]; key = f"{'-'.join(map(str, ground))}-{marks}-{text.replace(':', '')}"; f = f'{T}/ref-{tall}-{key}.png'
        if not os.path.exists(f):
            x, y = ('w-tw-72', '66') if tall else (str(72 + big.shape[1] + 18 + 15), str(60 + (big.shape[0] - 54) // 2)); esc = text.replace(':', '\\:'); b_, g_, r_ = ground; g = '[0]format=yuv420p[p]'
            for q in range(marks): g += f";[{'p' if not q else f'm{q}'}][1]overlay={int(mx * SCALE)}:{int(my * SCALE)}[m{q + 1}]"
            g += f";[{f'm{marks}' if marks else 'p'}]" + (f"drawtext=fontfile={FONTS}/BarlowCondensed-ExtraBold.ttf:text='{esc}':fontsize=54:fontcolor=white:box=1:boxcolor=0x14161A@0.9:boxborderw=15:x={x}:y={y}," if text else '') + f'scale={WW}:{HH}:flags=lanczos,format=bgr24'
            ff('-f', 'lavfi', '-i', f'color=0x{r_:02x}{g_:02x}{b_:02x}:s={int(WW * SCALE)}x{int(HH * SCALE)}', '-i', f'{T}/mark-{tall}.png', '-frames:v', '1', '-filter_complex', g, f)
        if f not in seen: seen[f] = cv2.imread(f).astype(np.float32)
        return seen[f]
    cb = (WW - 40 - 130, my, 124, 48) if tall else (mx + mw + 14, my + 14, 118, 48); clocks = pictures(reel, cb); boxes = pictures(reel, (WW - 40 - 420, my, 420, 240) if tall else (WW - 48 - 420, my, 420, 180)); i = 0
    for s, ln in zip(segs, lens):
        name = s[3:-5]; d = json.load(open(f'{work}/{s}')); shown = d['kind'] in ('clip', 'replay')
        for k in range(ln):
            p = at[i + k]; ground = p[mh // 2 - 8:mh // 2 + 8, :6].mean((0, 1)); err = [float(np.abs((drawn(ground, t)[my:my + mh, mx:mx + mw] if t else ground) - p[:, 8:])[plate].mean()) for t in (0, 1, 2)]
            if shown:
                check(err[1] < 4 and err[1] < 0.7 * min(err[0], err[2]), ('the mark is on every picture of a point and a replay, once', said, name, k, err))
            elif d['kind'] != 'stats_card': check(float(np.abs(p - p.mean((0, 1))).mean()) < 9 and err[1] > 10, ('no mark on the opening and on the end card', said, name, k, err))
            if name in turn:
                t = k / FPS; sw, order = turn[name]; want = order[0] if t < sw else order[1] if t < sw + 1.25 else order[2]
                if min(abs(t - sw), abs(t - sw - 1.25)) > 0.05:
                    y = 52 if tall else 0; b = boxes[i + k]; far = {}
                    for q, im in states.items(): h, w = im.shape[:2]; r = b[y:y + h, 420 - w:420]; far[q] = float(np.abs(im[..., :3] - r)[im[..., 3] > 250].mean())
                    same = {'c': 'c', 'f': 'f'}.get(want, want); check(min(far, key=far.get) == same and far[same] < 12, ('the score box says the score of that moment', said, name, k, round(t, 2), want, {q: round(v, 1) for q, v in far.items()}))
            c = clocks[i + k]
            if d['kind'] == 'clip':
                num = int(name[5:]); film = 34376.0 + ([100.0, 3700.0][num] - [0.0, 4.0][num]) + d['t0'] + k / FPS      # 09:32:56 is 34376 s of the day
                if min(film % 1, 1 - film % 1) > 0.004:
                    hms = lambda v: f'{int(v) // 3600:02d}:{int(v) // 60 % 60:02d}:{int(v) % 60:02d}'; near = {hms(film + q): float(np.abs(drawn(ground, 0, hms(film + q))[cb[1]:cb[1] + cb[3], cb[0]:cb[0] + cb[2]] - c).mean()) for q in (-1, 0, 1)}
                    check(min(near, key=near.get) == hms(film) and near[hms(film)] < 7, ('the clock says the time at the court', said, name, k, near))
            elif d['kind'] in ('replay', 'file'): dark = float((c.max(-1) < 60).mean()); check(dark < 0.02, ('no clock on a replay and on the opening', said, name, k, dark))
        i += ln
    return segs, lens


if 'reel' in GROUPS:
    with tempfile.TemporaryDirectory() as R:
        W, M = world(R); os.environ['PATH'] = f'{R}/bin:' + os.environ['PATH']; mods = [job(R, t) for t in 'ab']; jobs = []
        for tall in (False, True):
            work, segs = plan(mods[0], W, tall); jobs += [(W, s, tall, SCALE) for s in segs]
        names = [os.path.basename(s)[3:-5] for s in segs]; check(names == ['versus', 'point0', 'replay0', 'point1', 'card', 'outro'], ('the plan has every kind of part', names))
        with cf.ThreadPoolExecutor(2) as ex: list(ex.map(lambda k: [mods[k].render_part(j) for j in jobs[k::2]], (0, 1)))
        done = {}
        for k, tall in enumerate((False, True)): done[tall] = mods[k].finish_layout((W, tall, 'bounce', True, SCALE))
        for k, tall in enumerate((False, True)):
            lay = 'tall' if tall else 'wide'; work = f"{M}/{'reel-tall' if tall else 'reel'}"; parts = [f'{work}/{s[:-5]}.mp4' for s in sorted(os.listdir(work)) if s.endswith('.json') and s[:2].isdigit() and '.follow.' not in s]; reel = f'{W}/{lay}.mp4'
            segs, lens = look(reel, work, tall, f'{R}/tmpa', lay)
            kinds = {(told(p, 'stream=codec_name,profile,level,width,height,pix_fmt,r_frame_rate,time_base,color_range,color_space,color_transfer,color_primaries,chroma_location', 'v:0'), told(p, 'stream=codec_name,sample_rate,channels', 'a:0')) for p in parts}
            check(len(kinds) == 1 and all(scorebox.has_corner(p) for p in parts), ('every part has one size, one rate and one sound, and its corner', lay, kinds))
            check([told(reel, 'stream=codec_name,sample_rate,channels', 'a:0'), told(reel, 'stream=r_frame_rate', 'v:0')] == ['aac,48000,2', '30000/1001'], ('the sound and the rate of the reel', lay, told(reel, 'stream=codec_name,sample_rate,channels', 'a:0'), told(reel, 'stream=r_frame_rate', 'v:0')))
            check(f'coded {coded(reel, "v")}' == f'coded {coded(f"{R}/tmp{"ab"[k]}/{lay}.mp4", "v")}', ('the finish encodes no picture of final parts', lay))
            join_parts.join(parts, f'{work}/list.txt', f'{R}/again.mp4'); check([coded(f'{R}/again.mp4', s) for s in 'va'] == [coded(f'{R}/tmp{"ab"[k]}/{lay}.mp4', s) for s in 'va'], ('join_parts.py is what joins the parts', lay))
            stamps = [float(x.split(',')[0]) for x in told(reel, 'packet=pts_time', 'v:0').split()]; gaps = np.diff(sorted(stamps)); check(gaps.min() > 0.03 and gaps.max() < 0.08, ('no picture is twice there or missing', lay, float(gaps.min()), float(gaps.max())))
            check(np.abs(np.array(stamps) * FPS - np.round(np.array(stamps) * FPS)).max() < 0.01, ('each picture is on the grid of the reel', lay))
            # the reel starts at 0, picture and sound: the last copy changes no picture, no count and no sound of the file that it copies, and each picture goes to the place next to its own time
            src = f'{R}/tmp{"ab"[k]}/{lay}-m.mp4'; new, old = (np.array([[float(v) for v in x.split(',')[:2]] for x in told(f, 'packet=pts_time,dts_time', 'v:0').split()]) for f in (reel, src)); first = [float(told(reel, 'stream=start_time', s)) for s in ('v:0', 'a:0')]
            check(abs(min(stamps)) < 0.001 and max(map(abs, first)) < 0.001 < old[:, 0].min(), ('the first picture of the reel is at 0, as its sound', lay, min(stamps), first, old[:, 0].min())); far = (new[:, 0] - (old[:, 0] - old[:, 0].min())) * FPS
            check(len(new) == len(old) == sum(lens) and np.abs(far).max() < 0.51, ('as many pictures, each at most half a picture from its own time', lay, len(new), len(old), float(far.min()), float(far.max())))
            check((new[:, 1] <= new[:, 0] + 1e-6).all() and (np.diff(new[:, 1]) > 0).all(), ('the pictures can be decoded in their order', lay)); check([coded(reel, s) for s in 'va'] == [coded(src, s) for s in 'va'], ('the copy changes no picture and no sound', lay))
            # the sound starts with its picture: the tone of the film is at each whole second of it
            joined = f'{R}/tmp{"ab"[k]}/{lay}.mp4'; raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', joined, '-map', '0:a:0', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout; x = np.abs(np.frombuffer(raw, np.float32))
            order = sorted(stamps)
            for s, first in zip(segs, np.cumsum([0] + lens)):
                d = json.load(open(f'{work}/{s}'))
                if d['kind'] != 'clip': continue
                t = order[first] + (np.floor(d['t0']) + 1 - d['t0']); a = int((t - 0.25) * 48000); on = a + int(np.argmax(x[a:a + 24000] > 0.1)); check(abs(on / 48000 - t) < 0.04, ('the sound of a point starts with its picture', lay, s, on / 48000 - t))
            print(lay, len(order), 'pictures', done[tall][1], flush=True)
        # a name stands over the head of its player, and the public version is the reel without its end card
        im = {q: pictures(f'{M}/reel/01-point0.mp4', (x, 440, 260, 118))[20] for q, x in (('player', 706), ('nobody', 300))}; check(im['player'].std() > 20 > 10 > im['nobody'].std(), ('the name of a player', {q: float(v.std()) for q, v in im.items()}))
        check(done[True][1]['share'][0] == 'copied' and count(f'{W}/share.mp4') == sum(lens[:-1]), ('share.mp4 is a copy', done[True][1]['share']))


if 'resume' in GROUPS:
    with tempfile.TemporaryDirectory() as R:
        W, M = world(R, full=False); os.environ['PATH'] = f'{R}/bin:' + os.environ['PATH']; m = job(R, 'a'); T = f'{R}/tmpa'
        sizes = lambda work: {f[3:-4]: (told(f'{work}/{f}', 'stream=width', 'v:0'), scorebox.has_corner(f'{work}/{f}')) for f in sorted(os.listdir(work)) if f.endswith('.mp4')}
        stamp_of = lambda work: {f: hashlib.md5(open(f'{work}/{f}', 'rb').read()).hexdigest() for f in sorted(os.listdir(work)) if f.endswith('.mp4')}
        work, segs = plan(m, W, False); draw = lambda s: m.render_part((W, s, False, SCALE)); fin = lambda: m.finish_layout((W, False, 'none', False, SCALE)); OLD, NEW = ('2880', False), ('1920', True)
        back = older(m); [draw(s) for s in segs]; back(); kept = {f: open(f'{work}/{f}', 'rb').read() for f in os.listdir(work) if f.endswith('.mp4')}; first = stamp_of(work)
        check(set(sizes(work).values()) == {OLD} and len(kept) == 3, ('a job that began before the change', sizes(work)))
        # 1. it began before the change, and all its parts are there: the older finish
        fin(); check(stamp_of(work) == first, 'whole older parts are not drawn again'); look(f'{W}/wide.mp4', work, False, T, 'older parts')
        # 2. it began before the change, and one part is missing: that part comes out as the others
        os.remove(f'{work}/01-point1.mp4'); fin(); now = stamp_of(work); check(set(sizes(work).values()) == {OLD} and [f for f in now if now[f] != first[f]] in ([], ['01-point1.mp4']), ('a missing part of an older job', sizes(work))); look(f'{W}/wide.mp4', work, False, T, 'older parts, one missing')
        # 3. both kinds on the volume: the older ones are drawn again, and the finish copies
        draw(segs[0]); one = stamp_of(work)['00-point0.mp4']; check(set(sizes(work).values()) == {OLD, NEW}, 'both kinds'); fin(); check(set(sizes(work).values()) == {NEW} and stamp_of(work)['00-point0.mp4'] == one, ('both kinds: all parts are final after it', sizes(work))); look(f'{W}/wide.mp4', work, False, T, 'both kinds')
        check(coded(f'{W}/wide.mp4', 'v') == coded(f'{T}/wide-c.mp4', 'v'), 'and no picture is encoded in the finish')
        # 4. it began after the change: one part missing, one empty, one cut off
        new = stamp_of(work); size = os.path.getsize(f'{work}/01-point1.mp4'); os.remove(f'{work}/00-point0.mp4'); open(f'{work}/01-point1.mp4', 'wb').write(b'\0' * size); open(f'{work}/02-outro.mp4', 'w').close()
        fin(); check(stamp_of(work) == new, ('a missing, a broken and an empty part of a new job', sizes(work))); look(f'{W}/wide.mp4', work, False, T, 'new parts, broken')
        # and one that says it is final but has another size: a join of two sizes is a broken film
        f = f'{work}/01-point1.mp4'; ff('-i', f, '-vf', 'scale=1280:720', '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'copy', f'{R}/small.mp4'); os.replace(f'{R}/small.mp4', f); check(sizes(work)['point1'] == ('1280', True), sizes(work))
        fin(); check(stamp_of(work) == new, ('a final part of another size', sizes(work)))
        # 5. a request that now wants the 4K master: the parts at full size again
        keep = m.master4k; m.master4k = lambda *a: True; back = lambda: setattr(m, 'master4k', keep); fin(); back(); check(set(sizes(work).values()) == {OLD}, ('full-size parts for the master', sizes(work)))
        # 6. a shorter plan than before: what is left of the longer one goes before a part is drawn
        P = json.load(open(f'{M}/points.json')); P['points'].pop(); J(P, f'{M}/points.json'); work, segs = plan(m, W, False)
        check(sorted(f for f in os.listdir(work) if f[:2].isdigit()) == ['00-point0.json', '00-point0.mp4', '01-outro.json'], ('the files of the longer plan are gone', sorted(os.listdir(work))))
        [draw(s) for s in segs]; fin(); check(set(sizes(work).values()) == {NEW} and len(sizes(work)) == 2, sizes(work)); look(f'{W}/wide.mp4', work, False, T, 'a shorter plan')
        # 7. the code of the corner is newer than a part: a final part has that corner in it and is drawn again, a part with no corner is not
        for final in (True, False):
            if not final: back = older(m); [draw(s) for s in segs]; back()
            for code in ('scorebox.py', 'stamp.py'):
                H = f'{R}/code-{final}-{code[:-3]}'; os.makedirs(H); [os.symlink(f'{HERE}/{f}', f'{H}/{f}') for f in os.listdir(HERE) if f != code]; shutil.copy(f'{HERE}/{code}', f'{H}/{code}')
                now = os.path.getmtime(f'{HERE}/{code}'); [os.utime(f'{work}/{f}', (9e8, 9e8)) for f in os.listdir(work) if f.endswith('.json')]
                late = max(os.path.getmtime(f'{HERE}/{f}') for f in os.listdir(HERE) if f.endswith('.py')) + 100; [os.utime(f'{work}/{f}', (late, late)) for f in os.listdir(work) if f.endswith(('.mp4', '.jpg', '.png'))]; os.utime(f'{H}/{code}', (late + 100, late + 100))
                e = dict(m.home(W), SCALE=str(SCALE), HIRES=W, VERSUS='', COUNTER='0', **(m.final_env(W, SCALE) if final else {}))
                p = subprocess.run([sys.executable, f'{H}/reel_points.py', f'{W}/proxy.mp4', f'{M}/points.json', f'{M}/match-1.json', work, f'{R}/x.mp4'], capture_output=True, text=True, env=e); drawn = p.stdout.count('.mp4') - 1
                check(p.returncode == 0 and all((os.path.getmtime(f'{work}/{f}') != late) == final for f in os.listdir(work) if f.endswith('.mp4')), ('a newer corner', code, final, p.stderr[-300:]))
print('ok', n[0], 'checks')
