"""Tests of film_clips.py: who cuts a stretch (the video chip or software), the clean file at half the rate, the colour table. Plain asserts, no
network and no match film. The first part runs no ffmpeg. The second part cuts a small drawn film; it needs numpy and an ffmpeg with zscale (FFBIN or the
PATH), and says so when it cannot run."""
import json, os, subprocess, sys, tempfile, types

if os.environ.get('FFBIN'): os.environ['PATH'] = os.environ['FFBIN'] + os.pathsep + os.environ.get('PATH', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TMP = tempfile.TemporaryDirectory()            # the code writes to /tmp/stretch-00: here it gets a folder of its own, so that two runs do not meet
fc = types.ModuleType('film_clips'); fc.__file__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'film_clips.py')
exec(compile(open(fc.__file__).read().replace('/tmp/', TMP.name + '/'), fc.__file__, 'exec'), fc.__dict__)

checks = 0
_out, sys.stdout = sys.stdout, sys.stderr      # what the code prints is a note: stdout gets the one line of the result


def ok(cond, msg):
    global checks
    if not cond: raise AssertionError(msg)
    checks += 1


class put:
    """Names of a module replaced for a while."""
    def __init__(self, mod, **new): self.mod, self.new = mod, new
    def __enter__(self): self.old = {k: getattr(self.mod, k) for k in self.new}; [setattr(self.mod, k, v) for k, v in self.new.items()]
    def __exit__(self, *a): [setattr(self.mod, k, v) for k, v in self.old.items()]


def raised(f, *a):
    try: f(*a)
    except (ValueError, RuntimeError) as e: return str(e) or 'yes'


HLG = {'w': 3840, 'h': 2160, 'rate': '60000/1001', 'fps': 60000 / 1001, 'trc': 'arib-std-b67'}

# 1. Software, no option: the command of 24 December 2026, word for word. A machine without the chip makes the file that it made before.
TONE = ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
        "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=contrast=1.13:brightness=-0.02:saturation=1.22")
C = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
def before(tone, size, rate, rate2, half): return [
    'ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '0', '-ss', '5.000', '-t', '8.000', '-i', 'film.mov', '-filter_complex',
    f"[0:v]select='lt(n,358)',setpts=N/({rate})/TB,{size}{tone},split=2[a][b];[b]scale=1920:-2:flags=lanczos,{half}setpts=N/({rate2})/TB[p]",
    '-map', '[a]', '-r', rate, '-c:v', 'libx264', '-preset', 'fast', '-crf', '16', '-g', '60', '-pix_fmt', 'yuv420p', *C, '-an', 'big.mp4',
    '-map', '[p]', '-r', rate2, '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-g', '30', '-pix_fmt', 'yuv420p', *C, '-an', 'small.mp4']
EVERY2 = "select='not(mod(n,2))',"
def command(info, cube=None, width=2880):
    with put(fc, CLEAN_W=width): return fc.cut_command('film.mov', 5.0, 11.0, 358, info, 'big.mp4', 'small.mp4', cube)


ok(command(HLG) == before(TONE, 'scale=2880:-2:flags=lanczos,', '60000/1001', '30000/1001', EVERY2), f'an HLG film at 60: {command(HLG)}')
ok(command(HLG, width=3840) == before(TONE, '', '60000/1001', '30000/1001', EVERY2), 'at the full size')
SDR30 = {'w': 1920, 'h': 1080, 'rate': '30/1', 'fps': 30.0, 'trc': 'bt709'}
ok(command(SDR30) == before('format=yuv420p', '', '30/1', '30/1', ''), f'a film in normal colours at 30: {command(SDR30)}')
ok(command(dict(HLG, half=False)) == command(HLG), 'half: False is no option')
ok(command(dict(SDR30, half=True)) == command(SDR30), 'a film at 30 has no half')

# 2. The clean file at half the rate: the pictures of the working copy, one for one.
ok([fc.half_rate(dict(HLG, **x)) for x in ({}, {'half': False}, {'half': True})] == [False, False, True], 'only when it is asked')
ok(fc.clean_fps(HLG) == HLG['fps'] and fc.clean_fps(dict(HLG, half=True)) == HLG['fps'] / 2 and fc.clean_fps(dict(SDR30, half=True)) == 30.0, 'the rate of the clean file')
for cube in (None, 'x.cube'):
    c = command(dict(HLG, half=True), cube); g = c[c.index('-filter_complex') + 1]
    ok(g.startswith("[0:v]select='lt(n,358)*not(mod(n,2))',setpts=N/(30000/1001)/TB,"), f'every second picture, before the work: {g}')
    ok(g.count('select=') == 1 and [c[i + 1] for i, x in enumerate(c) if x == '-r'] == ['30000/1001'] * 2, f'and not halved again: {c}')
    ok([c[i + 1] for i, x in enumerate(c) if x == '-g'] == ['30', '30'], 'a key frame each second')

# 3. The chip: it reads, makes smaller and writes. The colours go through the table, and a film in normal colours through none.
c = command(HLG, 'x.cube'); g = c[c.index('-filter_complex') + 1]
ok(c.index('-hwaccel') < c.index('-i') and c[c.index('-hwaccel') + 1] == 'videotoolbox' and c.count('h264_videotoolbox') == 2 and 'libx264' not in c, f'the chip reads and writes: {c}')
ok('scale_vt=2880:-2,hwdownload,format=p010le,' in g and 'lut3d=file=x.cube' in g and 'tonemap' not in g and ',scale=2880' not in g, f'the chip makes it smaller, then the table: {g}')
ok("[b]select='not(mod(n,2))',scale=1920:-2" in g, 'the working copy: only the pictures that it keeps are made smaller')
ok('scale_vt' not in command(HLG, 'x.cube', 3840)[c.index('-filter_complex') + 1], 'no scaling at the full size')
g = command(SDR30, '')[c.index('-filter_complex') + 1]
ok('lut3d' not in g and 'hwdownload,format=nv12,format=yuv420p' in g, f'a film in normal colours keeps its colours: {g}')
for a, b in (('-ss', '5.000'), ('-t', '8.000')): ok(c[c.index(a) + 1] == b and c.index(a) < c.index('-i'), 'the same time of the film')

# 4. The choice. ffmpeg is asked, not the name of the machine; CLEAN_CHIP=0 is always software.
ok([fc.chip_asked(x) for x in (None, '', 'auto', ' AUTO ', '0')] == [True] * 4 + [False], 'the values of CLEAN_CHIP')
ok(raised(fc.chip_asked, 'yes') and raised(fc.chip_asked, '1'), 'another value is an error, not a guess')
SAID = {'-hwaccels': 'Hardware acceleration methods:\nvideotoolbox\n', '-filters': ' .. scale_vt  V->V  Scale', '-encoders': ' V....D h264_videotoolbox  VideoToolbox H.264'}
def chip_with(said):
    def sh(cmd):
        if isinstance(said, Exception): raise said
        return said[cmd[-1]]
    fc.has_chip.cache_clear()
    with put(fc, sh=sh): r = fc.has_chip()
    fc.has_chip.cache_clear(); return r


ok(chip_with(SAID) is True, 'all three are there')
for k in SAID: ok(chip_with(dict(SAID, **{k: 'vulkan h264_nvenc scale'})) is False, f'without {k}: software')
ok(chip_with(RuntimeError('no')) is False and chip_with(OSError('no ffmpeg')) is False, 'an ffmpeg that does not answer: software')


def stretch(info, chip=True, env=None, bad=None, lose=None):
    """clean_stretch with no ffmpeg -> what it answered and the kinds of cut it ran. bad: the error of the chip's command; lose: the piece in which the chip loses a picture."""
    ran = []; sound = []
    def sh(cmd):
        if '-filter_complex' in cmd:
            ran.append('chip' if '-hwaccel' in cmd else 'software')
            if ran[-1] == 'chip' and bad: raise RuntimeError(bad)
        elif 'pcm_s16le' in cmd: sound.append(cmd)
        return ''
    r = fc.Fraction(info['rate']); half = bool(info.get('half')) and r > 40
    def frames(p): n = 358 if r > 40 else 178; small = p.endswith('pp.mp4'); lost = lose and p.endswith(lose) and ran[-1] == 'chip'; return (n // 2 if r > 40 and (small or half) else n) - (1 if lost else 0)
    with put(fc, sh=sh, frames_of=frames, has_chip=lambda: chip, tone_table=lambda trc, path: path, CLEAN_W=2880,
             os=types.SimpleNamespace(makedirs=lambda *a, **k: None, environ={} if env is None else {'CLEAN_CHIP': env})):
        return fc.clean_stretch('film.mov', 3, 5.0, 10.98, info, 'W'), ran, sound


r, ran, sound = stretch(HLG); ok(ran == ['chip'] and r['by'] == 'chip' and r['frames'] == 358 and r['i'] == 3, f'the chip where there is one: {r} {ran}')
one = sound[0]; ok(len(sound) == 1 and one[one.index('-ss') + 1] == '5.000' and one[one.index('-t') + 1] == f'{358 / HLG["fps"]:.4f}', f'the sound of the whole stretch: {one}')
r, ran, _ = stretch(HLG, chip=False); ok(ran == ['software'] and r['by'] == 'software', f'no chip: {ran}')
r, ran, _ = stretch(HLG, env='0'); ok(ran == ['software'], f'CLEAN_CHIP=0: {ran}')
r, ran, _ = stretch(dict(HLG, trc='smpte2084')); ok(ran == ['software'], f'a PQ film: software: {ran}')
r, ran, _ = stretch(HLG, bad='no such surface'); ok(ran == ['chip', 'software'] and r['by'] == 'software' and r['frames'] == 358, f'the chip cannot: software does: {ran}')
for piece in ('p4k.mp4', 'pp.mp4'): r, ran, _ = stretch(HLG, lose=piece); ok(ran == ['chip', 'software'], f'the chip loses a picture of {piece}: software does: {ran}')
r, ran, s2 = stretch(dict(HLG, half=True)); ok(r['frames'] == 179 and s2 == sound, f'half the pictures, the same sound: {r}')
r, ran, _ = stretch(dict(SDR30, half=True)); ok(r['frames'] == 178 and ran == ['chip'], f'a film at 30 keeps all: {r}')


# 5. The second part: real cuts of a drawn film.
def ffmpeg_can():
    try: import numpy
    except ImportError: return 'no numpy'
    try: said = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout + subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True).stdout
    except OSError: return 'no ffmpeg'
    return next((f'no {w} in this ffmpeg' for w in ('zscale', 'libx264', 'libx265', 'lut3d') if w not in said), None)


def drawn(path, seconds, trc):
    """A film of 60000/1001 a second whose picture k has the grey 80 + 6 * (k % 128) (of 1023) all over, but for five colour patches; with a tone."""
    import numpy as np
    n = int(seconds * 60000 / 1001); w, h = 640, 360; P = [(700, 420, 640), (420, 600, 400), (560, 450, 520), (300, 500, 600), (800, 512, 512)]
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'yuv420p10le', '-s', f'{w}x{h}', '-r', '60000/1001', '-i', '-', '-f', 'lavfi', '-i', f'sine=440:r=48000:d={seconds}',
           '-vf', f'setparams=range=tv:color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc', '-c:v', 'libx265', '-preset', 'ultrafast', '-threads', '2',
           '-x265-params', f'log-level=error:crf=4:keyint=60:pools=2:colorprim=bt2020:transfer={trc}:colormatrix=bt2020nc:range=limited', '-tag:v', 'hvc1', '-c:a', 'aac', path]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(n):
        Y = np.full((h, w), 80 + 6 * (k % 128), '<u2'); U = np.full((h // 2, w // 2), 512, '<u2'); V = U.copy()
        for i, (y, u, v) in enumerate(P): Y[240:, 128 * i:128 * i + 128] = y; U[120:, 64 * i:64 * i + 64] = u; V[120:, 64 * i:64 * i + 64] = v
        p.stdin.write(Y.tobytes() + U.tobytes() + V.tobytes())
    p.stdin.close(); assert p.wait() == 0


def pictures(path, w=640):
    """The pictures of a file, 640x360 -> N x (Y, Cb, Cr) of the grey part and of the middle of each patch."""
    import numpy as np
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vf', f'scale={w}:360:flags=area,format=yuv444p', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(-1, 3, 360, w).astype(float)
    return a[:, 0, 40:200, 40:-40].mean((1, 2)), np.stack([a[:, :, 270:330, 128 * i + 32:128 * i + 96].mean((2, 3)) for i in range(5)], 1)


def real():
    import numpy as np, people
    with tempfile.TemporaryDirectory() as td:
        film = f'{td}/film.mov'; drawn(film, 3.2, 'arib-std-b67'); info = fc.probe(film); ok(info['trc'] == 'arib-std-b67' and info['fps'] > 59, f'the drawn film: {info}')
        got = {}; ways = [('software', '0', False), ('software', '0', True)] + ([('chip', 'auto', False), ('chip', 'auto', True)] if fc.has_chip() else [])
        for by, env, half in ways:
            W = f'{td}/{by}{half}'; os.makedirs(W); os.environ['CLEAN_CHIP'] = env
            try: parts = [fc.clean_stretch(film, i, a, a + 1.0, dict(info, half=half), W) for i, a in enumerate((0.4, 1.8))]
            finally: del os.environ['CLEAN_CHIP']
            ok([p['by'] for p in parts] == [by] * 2, f'cut by {parts}')
            j = fc.join(W, [[0.4, 1.4], [1.8, 2.8]], dict(info, half=half), parts); st = json.load(open(f'{W}/match/stretches.json')); q = fc.probe(f'{W}/clean4k.mp4')
            ok(abs(q['fps'] - info['fps'] / (2 if half else 1)) < 0.01 and abs(st['fps'] - q['fps']) < 1e-9 and fc.frames_of(f'{W}/clean4k.mp4') == sum(p['frames'] for p in parts) == (58 if half else 116), f'{by} {half}: {q} {st} {parts}')
            got[by, half] = (pictures(f'{W}/clean4k.mp4'), pictures(f'{W}/proxy.mp4'), st['stretches'], j['film'], open(f'{W}/parts/a-01.wav', 'rb').read(), st['joins_raw'])
        full = got['software', False]; grey = full[0][0]
        ok(np.all(np.diff(grey[:58]) > 0.3), 'each picture of the drawn film has its own grey')
        for (by, half), (big, small, st, where, wav, joins) in got.items():
            ok(st == full[2] and where == full[3] and wav == full[4], f'{by} half={half}: the same times of the clips and the same sound: {st} {where}')
            ok(joins == [29 if half else 58], f'{by} half={half}: the join, in pictures of the clean file: {joins}')
            want = grey[::2] if half else grey      # one picture on is 1.6 greys on; the chip's table is at most 2 off in one picture, and right in the mean
            for im, w_, what in ((big[0], want, 'the clean file'), (small[0], grey[::2], 'the working copy, every second picture')):
                d = np.abs(im - w_); ok(d.max() <= (0.6 if by == 'software' else 2.1) and d.mean() < 0.7 and abs((im - w_).mean()) < 0.35, f'{by} half={half}: {what}, picture for picture: {d.max()} {d.mean()} {(im - w_).mean()}')
            ok(np.abs(big[1].mean(0) - full[0][1].mean(0)).max() < 1.5, f'{by} half={half}: the colours of the patches: {np.abs(big[1].mean(0) - full[0][1].mean(0)).max(0)}')
        if fc.has_chip():        # the chip did one piece and software the other: the joined file reads like the others
            for half in (False, True):
                W = f'{td}/mixed{half}'; os.makedirs(W); parts = []
                for i, (a, env) in enumerate(((0.4, 'auto'), (1.8, '0'))):
                    os.environ['CLEAN_CHIP'] = env
                    try: parts.append(fc.clean_stretch(film, i, a, a + 1.0, dict(info, half=half), W))
                    finally: del os.environ['CLEAN_CHIP']
                fc.join(W, [[0.4, 1.4], [1.8, 2.8]], dict(info, half=half), parts); want = grey[::2] if half else grey
                for name, w_ in (('clean4k', want), ('proxy', grey[::2])):
                    im, col = pictures(f'{W}/{name}.mp4'); ok(len(im) == len(w_) and np.abs(im - w_).max() <= 2.1 and np.abs(col.mean(0) - full[0][1].mean(0)).max() < 1.5, f'one piece by the chip, one by software, half={half}, {name}: {len(im)} {(im - w_).round(1).tolist()}')
                last = [float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{W}/clean4k.mp4', 1.5, 0.3, fps=30000 / 1001, size=(640, 360))]; k = [float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{td}/software{half}/clean4k.mp4', 1.5, 0.3, fps=30000 / 1001, size=(640, 360))]
                ok(len(last) == len(k) and max(abs(x - y) for x, y in zip(last, k)) <= 2.1, f'and after a jump into the second piece: {last} {k}')
        # the reader of the clean file (render.py asks for 30000/1001 a second) gets the same moments at both rates
        for t0 in (0.0, 0.31, 1.2):
            a, b = [[float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{td}/software{h}/clean4k.mp4', t0, 0.5, fps=30000 / 1001, size=(640, 360))] for h in (False, True)]
            d = [abs(x - y) for x, y in zip(a, b)]; ok(len(a) == len(b) and max(d) < 3.6 and sum(d) / len(d) < 2.2, f'from {t0}: about one film picture (1.8 greys) apart at most: {a} {b}')
        for trc in ('arib-std-b67',):        # the table against the curve itself, on flat colours: the table holds it (a PQ film does not use it)
            rng = np.random.default_rng(2); px = [np.kron(rng.integers(lo, hi, (12, 20)), np.ones((8, 8), int)).astype('<u2') for lo, hi in ((100, 900), (440, 584), (440, 584))]
            tags = f'setparams=range=tv:color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc,'
            def through(vf):
                r = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'yuv444p10le', '-s', '160x96', '-i', '-', '-vf', tags + vf + ',format=yuv444p', '-f', 'rawvideo', '-'], input=np.stack(px).tobytes(), capture_output=True)
                return np.frombuffer(r.stdout, np.uint8).reshape(3, 12, 8, 20, 8).astype(float)[:, :, 3:5, :, 3:5].mean((2, 4))
            d = through(fc.table_filters(fc.tone_table(trc, f'{td}/{trc}.cube'))) - through(fc.TONE[trc])
            ok(np.abs(d.mean((1, 2))).max() < 0.6 and np.percentile(np.abs(d), 95) < 2.5, f'{trc}: mean {d.mean((1, 2)).round(2)}, 95% {np.percentile(np.abs(d), 95):.2f}')
        hlg = fc.TONE['arib-std-b67']; new = f'{td}/new.cube'
        for more in (hlg.partition('eq=')[0] + 'hue=h=20', hlg + ',hue=h=20'):
            with put(fc, TONE={'arib-std-b67': more}): ok(raised(fc.tone_table, 'arib-std-b67', new) == 'this curve does not fit into the table' and not os.path.exists(new), 'a curve with a step that the table does not know is an error: software then')


why = ffmpeg_can()
if why: print(f'the cuts of a drawn film did not run: {why}', file=sys.stderr)
else: real()
print(f'ok {checks} checks', file=_out)
