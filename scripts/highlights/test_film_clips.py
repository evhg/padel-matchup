"""Tests of film_clips.py: who cuts a stretch (the video chip or software), turned and damaged films, the clean file at half the rate. Plain asserts, no
network and no match film. The first part runs no ffmpeg. The second part cuts a small drawn film; it needs numpy and an ffmpeg with zscale (FFBIN or the
PATH), and says so when it cannot run; without a video chip it cuts by software only. A name (cuts, turned, damaged, colours) runs one part of it."""
import inspect, json, os, struct, subprocess, sys, tempfile, types

if os.environ.get('FFBIN'): os.environ['PATH'] = os.environ['FFBIN'] + os.pathsep + os.environ.get('PATH', '')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import film_clips as fc

TMP = tempfile.TemporaryDirectory(); tempfile.tempdir = os.path.join(TMP.name, "a [b]; c:d, e's"); os.mkdir(tempfile.tempdir)      # the temporary folders of the code: here, under a name with every sign that a filter graph reads as its own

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

# 1. Software, no option: the command of 24 December 2026, word for word, but for the note of the times. A machine without the chip makes the file that it made before.
SEEN = 'metadata=mode=add:key=k:value=1,metadata=mode=print:file=seen.txt,'
TONE = ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
        "zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=contrast=1.13:brightness=-0.02:saturation=1.22")
C = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
def before(tone, size, rate, rate2, half, way=('split=2[a][b]', '')): return [
    'ffmpeg', '-v', 'error', '-nostdin', '-y', '-threads', '0', '-ss', '5.000', '-t', '8.000', '-i', 'film.mov', '-filter_complex',
    f"[0:v]{SEEN}select='lt(n,358)',setpts=N/({rate})/TB,{size}{tone},{way[0]};[b]scale=1920:-2:flags=lanczos{way[1]},{half}setpts=N/({rate2})/TB[p]",
    '-map', '[a]', '-r', rate, '-c:v', 'libx264', '-preset', 'fast', '-crf', '16', '-g', '60', '-pix_fmt', 'yuv420p', *C, '-an', 'big.mp4',
    '-map', '[p]', '-r', rate2, '-c:v', 'libx264', '-preset', 'fast', '-crf', '17', '-g', '30', '-pix_fmt', 'yuv420p', *C, '-an', 'small.mp4']
EVERY2 = "select='not(mod(n,2))',"
def command(info, chip=False, width=2880, **more):
    with put(fc, CLEAN_W=width): return fc.cut_command('film.mov', 5.0, 11.0, 358, info, 'big.mp4', 'small.mp4', 'seen.txt', chip, **more)


ok(command(HLG) == before(TONE, 'scale=2880:-2:flags=lanczos,', '60000/1001', '30000/1001', EVERY2), f'an HLG film at 60: {command(HLG)}')
ok(command(HLG, width=3840) == before(TONE, '', '60000/1001', '30000/1001', EVERY2), 'at the full size')
SDR30 = {'w': 1920, 'h': 1080, 'rate': '30/1', 'fps': 30.0, 'trc': 'bt709'}
IN709 = '+accurate_rnd+full_chroma_int+bitexact:out_color_matrix=bt709,setparams=colorspace=bt709'      # the same pictures on each processor; a film that is not HDR: the filters make its pictures bt709, as C says; an older ffmpeg only writes the name
ok(command(SDR30) == before('format=yuv420p', '', '30/1', '30/1', '', (f'split=2[c][b];[c]scale=flags=bicubic{IN709}[a]', IN709)), f'a film in normal colours at 30: {command(SDR30)}')
ok(command(dict(SDR30, w=3840, h=2160)) == before('format=yuv420p', f'scale=2880:-2:flags=lanczos{IN709},', '30/1', '30/1', '', ('split=2[a][b]', IN709)), 'and one that is made smaller')
for what, got in (('10 bits', command(dict(SDR30, pix='yuv420p10le'))), ('the pictures of the video chip', command(SDR30, True))): g = got[got.index('-filter_complex') + 1]; ok(f'/TB,scale=flags=bicubic{IN709},format=yuv420p,split=2[a][b];[b]' in g and g.count(IN709) == 2, f'{what}: the kind of the pixels changes before the split, and the colours with it: {g}')
ok(command(dict(SDR30, pix='yuv420p')) == command(SDR30) and command(dict(HLG, pix='yuv420p10le')) == command(HLG), 'the tone curve of an HDR film ends in bt709 by itself: nothing is added')
ok(command(dict(HLG, half=False)) == command(HLG), 'half: False is no option')
ok(command(dict(SDR30, half=True)) == command(SDR30), 'a film at 30 has no half')

# 2. The clean file at half the rate: the pictures of the working copy, one for one.
ok([fc.half_rate(dict(HLG, **x)) for x in ({}, {'half': False}, {'half': True})] == [False, False, True], 'only when it is asked')
ok(fc.clean_fps(HLG) == HLG['fps'] and fc.clean_fps(dict(HLG, half=True)) == HLG['fps'] / 2 and fc.clean_fps(dict(SDR30, half=True)) == 30.0, 'the rate of the clean file')
rates = lambda clock, mean=None: fc.real_rate({'r_frame_rate': clock, **({'avg_frame_rate': mean} if mean else {})})
ok([rates(*x) for x in (('60/1', '30/1'), ('60/1', '50/1'), ('60/1', '58/1'), ('60/1', '594/10'), ('60/1', '0/0'), ('60/1',), ('30/1', '60/1'), ('0/0',))] == [30, 50, 58, 60, 60, 60, 30, 0], 'a film of 30 in a container of 60 has 30; a 3% VFR dip is not promoted; 1% drop keeps its rate')
ok([fc.clean_real(dict(HLG, fps=60.0, rate='60/1', **x)) for x in ({}, {'real': None}, {'real': 30.0}, {'real': 60.0, 'half': True}, {'real': 24.0, 'half': True})] == [60.0, 60.0, 30.0, 30.0, 12.0], 'and the clean file has no more than the film, halved under clean_half')
ok(fc.clean_real({'fps': 120.0, 'rate': '120/1', 'real': 60.0, 'half': True}) == 30.0, 'VFR 60-in-120 halved under clean_half has 30 real pictures a second')
ok([fc.slow_kind(f, h) for f, h in ((60.0, False), (59.94, False), (120.0, False), (60.0, True), (30.0, False), (29.97, False), (25.0, False), (50.0, False), (30.0, True), (15.0, False), (None, False))] == ['real', 'real', 'real', 'real', 'twice', 'twice', None, None, None, None, None], 'slow_kind: real, each picture twice, and refused rates')
ok([fc.slow_kind(f) for f in (24.0, 29.0, 29.6, 30.0, 31.9, 33.5, 48.0, 57.9, 59.0)] == [None, None, 'twice', 'twice', 'twice', None, None, None, None], 'each picture twice only for a film with one real picture for each step of the reel: not of 50 or 58 in a container of 60, nor of 24')
ok([fc.real_of(x) for x in ({'fps': 60.0, 'real': 30.0}, {'fps': 60.0}, {'fps': 60.0, 'real': None}, {})] == [30.0, 60.0, None, None], 'one number for the plan and the drawing: the real rate, or the clock of an older run')
with tempfile.TemporaryDirectory() as td:
    ok(fc.folder_rate(td) is None, 'a folder without stretches.json'); os.makedirs(f'{td}/match'); json.dump({'fps': 60.0, 'real': 30.0}, open(f'{td}/match/stretches.json', 'w')); ok(fc.folder_rate(td) == 30.0, 'and one with it')
# the one place that says how the slow part of a film near 30 is made: None takes it out, and changes nothing for a film of 60
_keep = fc.SLOW_UNDER_60; fc.SLOW_UNDER_60 = None; _kinds = [fc.slow_kind(f) for f in (30.0, 60.0, 50.0)]; fc.SLOW_UNDER_60 = _keep; ok(_keep == 'twice' and _kinds == [None, 'real', None], f'SLOW_UNDER_60: {_keep} {_kinds}')
for chip in (False, True):
    c = command(dict(HLG, half=True), chip); g = c[c.index('-filter_complex') + 1]
    ok(g.startswith(f"[0:v]{SEEN}select='lt(n,358)*not(mod(n,2))',setpts=N/(30000/1001)/TB,"), f'every second picture, before the work: {g}')
    ok(g.count('select=') == 1 and [c[i + 1] for i, x in enumerate(c) if x == '-r'] == ['30000/1001'] * 2, f'and not halved again: {c}')
    ok([c[i + 1] for i, x in enumerate(c) if x == '-g'] == ['30', '30'], 'a key frame each second')

# 3. The chip: it reads and writes. The size and the colours come from software's own filters, word for word.
c = command(HLG, True); g = c[c.index('-filter_complex') + 1]; soft = command(HLG); gs = soft[soft.index('-filter_complex') + 1]
ok(c.index('-hwaccel') < c.index('-i') and c[c.index('-hwaccel') + 1] == 'videotoolbox' and c.count('h264_videotoolbox') == 2 and 'libx264' not in c, f'the chip reads and writes: {c}')
ok(all(' '.join(x).count(' '.join(C)) == 2 for x in (c, command(SDR30, True), command(HLG))), 'both files have the colour tags, by both ways: an untagged film would give untagged files')
for film in (HLG, dict(HLG, trc='smpte2084'), dict(SDR30, w=3840, h=2160), dict(HLG, half=True)):
    a, b = [x[x.index('-filter_complex') + 1].split(',split=2')[0] for x in (command(film, True), command(film))]; ok(a == b, f'the clean picture is made by the same filters: {a} {b}')
ok("[b]select='not(mod(n,2))',scale=1920:-2" in g and "[b]scale=1920:-2:flags=lanczos,select=" in gs, 'the working copy of the chip: only the pictures that it keeps are made smaller')
ok(c[c.index('-threads') + 1] == '0' and c.index('-threads') < c.index('-i'), 'the threads are said, as in software')
ok([c[i + 1] for i, x in enumerate(c) if x == '-q:v'] == ['80', '80'], 'the quality of the chip: nearer to the film than the files of software')
ok(c.index('-xerror') < c.index('-i') and '-xerror' not in command(HLG), 'the chip stops at the first error; software goes on')
x = command(HLG, True, fill=True); ok('-xerror' in x and '-max_error_rate' not in x and ':start_time=0,' in x[x.index('-filter_complex') + 1], 'the chip with each picture at its own time still stops at an error')
x = command(HLG, fill=True); g = x[x.index('-filter_complex') + 1]; ok(x.index('-max_error_rate') < x.index('-i') and '-max_error_rate' not in command(HLG), 'the second try goes on to the end')
ok(g.startswith(f"[0:v]{SEEN}setpts='PTS-") and ",fps=fps=60000/1001:start_time=0,select='lt(n,358)'" in g, f'each picture at its own time, then the choice: {g}')
for a, b in (('-ss', '5.000'), ('-t', '8.000')): ok(c[c.index(a) + 1] == b and c.index(a) < c.index('-i'), 'the same time of the film')

# 4. The choice. ffmpeg is asked, not the name of the machine; CLEAN_CHIP=0 is always software.
ok([fc.chip_asked(x) for x in (None, '', 'auto', ' AUTO ', '0')] == [True] * 4 + [False], 'the values of CLEAN_CHIP')
ok(raised(fc.chip_asked, 'yes') and raised(fc.chip_asked, '1'), 'another value is an error, not a guess')
SAID = {'-hwaccels': 'Hardware acceleration methods:\nvideotoolbox\n', '-encoders': ' V....D h264_videotoolbox  VideoToolbox H.264'}
def chip_with(said):
    def sh(cmd):
        if isinstance(said, Exception): raise said
        return said[cmd[-1]]
    fc.has_chip.cache_clear()
    with put(fc, sh=sh): r = fc.has_chip()
    fc.has_chip.cache_clear(); return r


ok(chip_with(SAID) is True, 'both are there')
for k in SAID: ok(chip_with(dict(SAID, **{k: 'vulkan h264_nvenc'})) is False, f'without {k}: software')
ok(chip_with(RuntimeError('no')) is False and chip_with(OSError('no ffmpeg')) is False, 'an ffmpeg that does not answer: software')


# 5. A turned film: the size as a player shows it.
side = lambda *r: {'width': 3840, 'height': 2160, 'side_data_list': [{'side_data_type': 'DOVI configuration record'}, *({'rotation': x} for x in r)]}
ok(fc.upright({'width': 3840, 'height': 2160}) == fc.upright(side()) == (3840, 2160, False), 'no display matrix: not turned')
ok([fc.upright(side(r)) for r in (90, -90, 270, -270, '-90.00')] == [(2160, 3840, True)] * 5, 'on its side: the sides change')
ok([fc.upright(side(r)) for r in (180, -180, 0)] == [(3840, 2160, True)] * 3, 'on its head, or a mirror: the same size, and software turns it')
with put(fc, CLEAN_W=3840): ok([fc.clip_scale({'w': w, 'h': h}) for w, h in ((3840, 2160), (2160, 3840), (2560, 1440), (1440, 2560), (1920, 1080))] == [2, 2, 1, 1, 1], 'a turned film has the scale of the same film lying flat')

# 6. The times of the pictures that were read. A count alone does not show lost pictures.
F = 60000 / 1001; T = [0.004 + k / F for k in range(480)]
ok(fc.out_of_step(T, 358, F) == '' and fc.out_of_step([t + 0.0046 * (-1) ** k for k, t in enumerate(T)], 358, F) == '', 'a steady film, and one whose clock shakes by a quarter of a step')
for what, bad in (('sixty lost in the middle', T[:119] + T[179:]), ('one lost', T[:200] + T[201:]), ('the last one lost', T[:357] + T[358:]), ('the first two lost', T[2:]), ('too few', T[:357]), ('none', []),
                  ('one two times', T[:9] + T[8:]), ('a clock that runs away', [t * 1.012 for t in T]), ('no time', T[:50] + [float('nan')] + T[51:])): ok(fc.out_of_step(bad, 358, F), f'{what}: seen')
ok(fc.out_of_step([k * 1.001 / F for k in range(1800)], 1800, F) == '', 'the clock of a real phone: one step in 1000 pictures')
ok(fc.out_of_step(T[:358] + T[400:], 358, F) == '', 'what comes after the stretch does not count')
ok(fc.holes(T, 358, F) == [] and fc.holes(T[::2], 358, F) == [], 'no hole; a film with half the pictures has none either')
ok(fc.holes(T[:119] + T[179:], 358, F) == [[round(T[118], 3), round(T[179], 3)]], 'where the hole is'); ok(fc.holes(T[30:300], 358, F) == [[0.0, round(T[30], 3)], [round(T[299], 3), round(358 / F, 3)]], 'at the start and at the end')
ok(fc.in_graph('/a/b.txt') == '/a/b.txt' and fc.in_graph("a:b,c'") == "a\\\\:b\\,c\\\\\\'", f'a path in a filter graph: {fc.in_graph("a:b,c" + chr(39))}')


def stretch(info, chip=True, env=None, bad=None, lose=None, hole=None, sound_is=None, clock=1.0):
    """clean_stretch with no ffmpeg -> what it answered and the kinds of cut it ran. bad: the error of the chip's command; lose: the piece in which the chip loses a picture;
    hole: (from, to), the pictures that the film does not give; sound_is: the lengths of the sound files, one after the other; clock: how slow the clock of the film is."""
    ran = []; sound = []; F = info['fps']; lens = list(sound_is or [])
    def sh(cmd):
        if '-filter_complex' in cmd:
            ran.append(('chip ' if '-hwaccel' in cmd else '') + ('filled' if 'start_time=0' in cmd[cmd.index('-filter_complex') + 1] else '' if '-hwaccel' in cmd else 'software')); ran[-1] = ran[-1].strip(); ok(len(ran) < 5, f'the tries never end: {ran}')
            if ran[-1].startswith('chip') and bad: raise bad if isinstance(bad, Exception) else RuntimeError(bad)
            tmp = os.path.dirname(cmd[-1]); a, b = hole or (0, 0); ok(os.path.dirname(tmp) == tempfile.tempdir, f'a private folder: {tmp}')
            with open(f'{tmp}/seen.txt', 'w') as f: f.writelines(f'frame:{k} pts:{k} pts_time:{k * clock / F:.6f}\nk=1\n' for k in range(480) if not a <= k < b)
        elif 'pcm_s16le' in cmd: sound.append(cmd)
        return ''
    r = fc.Fraction(info['rate']); half = bool(info.get('half')) and r > 40
    def frames(p): n = 358 if r > 40 else 178; small = p.endswith('pp.mp4'); lost = lose and p.endswith(lose) and ran[-1].startswith('chip'); return (n // 2 if r > 40 and (small or half) else n) - (1 if lost else 0)
    with put(fc, sh=sh, frames_of=frames, has_chip=lambda: chip, CLEAN_W=2880, sound_length=lambda p: lens.pop(0) if lens else 358 / HLG['fps'] if r > 40 else 178 / 30,
             os=types.SimpleNamespace(makedirs=lambda *a, **k: None, path=os.path, environ={} if env is None else {'CLEAN_CHIP': env})):
        try: return fc.clean_stretch('film.mov', 3, 5.0, 10.98, info, 'W'), ran, sound
        except RuntimeError as e: return str(e), ran, sound        # the reason
        finally: ok(os.listdir(tempfile.tempdir) == [], 'the temporary folder is gone, also after an error')


r, ran, sound = stretch(HLG); ok(ran == ['chip'] and r['by'] == 'chip' and r['frames'] == 358 and r['i'] == 3, f'the chip where there is one: {r} {ran}')
one = sound[0]; ok(len(sound) == 1 and one[one.index('-ss') + 1] == '5.000' and one[one.index('-t') + 1] == f'{358 / HLG["fps"]:.4f}', f'the sound of the whole stretch: {one}')
r, ran, _ = stretch(HLG, chip=False); ok(ran == ['software'] and r['by'] == 'software', f'no chip: {ran}')
r, ran, _ = stretch(HLG, env='0'); ok(ran == ['software'], f'CLEAN_CHIP=0: {ran}')
r, ran, _ = stretch(dict(HLG, trc='smpte2084')); ok(ran == ['chip'], f'a PQ film: the chip too, its colours are made by the same filters: {ran}')
r, ran, _ = stretch(HLG, bad='no such surface'); ok(ran == ['chip', 'filled'] and r['by'] == 'software' and r['frames'] == 358, f'the chip cannot: software does: {ran}')
r, ran, _ = stretch(HLG, bad=ValueError('no number of pictures')); ok(ran == ['chip', 'filled'] and r['by'] == 'software', f'the chip writes a file with nothing in it, which has no number: software does: {ran}')
for piece in ('p4k.mp4', 'pp.mp4'): r, ran, _ = stretch(HLG, lose=piece); ok(ran == ['chip', 'filled'], f'the chip loses a picture of {piece}: software does: {ran}')
r, ran, _ = stretch(dict(HLG, turned=True)); ok(ran == ['software'] and r['by'] == 'software', f'a turned film: software: {ran}')
r, ran, _ = stretch(HLG, hole=(119, 179)); ok(ran == ['chip', 'filled'] and r['by'] == 'software' and [round(x * HLG['fps']) for x in r['holes'][0]] == [118, 179], f'the chip skips a place with no error: {r} {ran}')
r, ran, _ = stretch(HLG, chip=False, hole=(119, 179)); ok(ran == ['software', 'filled'] and len(r['holes']) == 1, f'software skips it too: each picture at its own time: {r} {ran}')
slow = 1 + 0.08 / 5.5; r, ran, _ = stretch(HLG, clock=slow); ok(ran == ['chip', 'chip filled'] and r['by'] == 'chip' and 'holes' not in r, f'a long stretch, the clock of the phone is too far off: the chip again, each picture at its own time: {r} {ran}')
r, ran, _ = stretch(HLG, chip=False, clock=slow); ok(ran == ['software', 'filled'] and r['by'] == 'software', f'the same by software: {r} {ran}')
r, ran, _ = stretch(HLG, hole=(100, 230)); ok(isinstance(r, str) and ran == ['chip', 'filled'], f'a hole that is too long is an error by the chip too: {r} {ran}')
r, ran, _ = stretch(HLG, chip=False, hole=(100, 230)); ok(isinstance(r, str) and 'no pictures from 6.65 to 8.84 s' in r, f'more than 2 s: an error with the time in the film: {r}')
whole = 358 / HLG['fps']; r, ran, s2 = stretch(HLG, sound_is=[whole - 0.5, whole]); ok(r['silence'] == 0.5 and len(s2) == 2 and all(x in s2[1][s2[1].index('-af') + 1] for x in ('aresample=async=1', f'apad=whole_dur={whole:.4f}')), f'lost sound: silence there: {r} {s2}')
r, ran, _ = stretch(HLG, sound_is=[whole - 0.5, whole - 0.5]); ok(isinstance(r, str) and 'the sound from 5.00 s' in r, f'and an error when that does not help: {r}')
r, ran, s2 = stretch(dict(HLG, half=True)); ok(r['frames'] == 179 and s2[0][:-1] == sound[0][:-1], f'half the pictures, the same sound: {r}')
r, ran, _ = stretch(dict(SDR30, half=True)); ok(r['frames'] == 178 and ran == ['chip'], f'a film at 30 keeps all: {r}')


# 7. The second part: real cuts of a drawn film.
def ffmpeg_can():
    try: import numpy
    except ImportError: return 'no numpy'
    try: said = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout + subprocess.run(['ffmpeg', '-hide_banner', '-encoders'], capture_output=True, text=True).stdout
    except OSError: return 'no ffmpeg'
    return next((f'no {w} in this ffmpeg' for w in ('zscale', 'libx264', 'libx265') if w not in said), None)


def drawn(path, seconds, trc):
    """A film of 60000/1001 a second whose picture k has the grey 80 + 6 * (k % 128) (of 1023) all over, but for five colour patches at the bottom; with a rising tone."""
    import numpy as np
    n = int(seconds * 60000 / 1001); w, h = 640, 360; P = [(700, 420, 640), (420, 600, 400), (560, 450, 520), (300, 500, 600), (800, 512, 512)]
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'yuv420p10le', '-s', f'{w}x{h}', '-r', '60000/1001', '-i', '-', '-f', 'lavfi', '-i', f'aevalsrc=0.5*sin(2*PI*(200+300*t)*t):s=48000:d={seconds}',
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
    with tempfile.TemporaryDirectory(dir=TMP.name) as td:
        film = f'{td}/film.mov'; drawn(film, 3.2, 'arib-std-b67'); info = fc.probe(film); ok(info['trc'] == 'arib-std-b67' and info['fps'] > 59, f'the drawn film: {info}')
        got = {}; ways = [('software', '0', False), ('software', '0', True)] + ([('chip', 'auto', False), ('chip', 'auto', True)] if fc.has_chip() else [])
        for by, env, half in ways:
            W = f'{td}/{by}{half}'; os.makedirs(W); os.environ['CLEAN_CHIP'] = env
            try: parts = [fc.clean_stretch(film, i, a, a + 1.0, dict(info, half=half), W) for i, a in enumerate((0.4, 1.8))]
            finally: del os.environ['CLEAN_CHIP']
            ok([p['by'] for p in parts] == [by] * 2, f'cut by {parts}')
            j = fc.join(W, [[0.4, 1.4], [1.8, 2.8]], dict(info, half=half), parts); st = json.load(open(f'{W}/match/stretches.json')); q = fc.probe(f'{W}/clean4k.mp4')
            ok(abs(q['fps'] - info['fps'] / (2 if half else 1)) < 0.01 and abs(st['fps'] - q['fps']) < 1e-9 and fc.frames_of(f'{W}/clean4k.mp4') == sum(p['frames'] for p in parts) == (58 if half else 116), f'{by} {half}: {q} {st} {parts}')
            ok(abs(st['real'] - q['fps']) < 0.01, f'the real rate of the clean file: {st}')
            got[by, half] = (pictures(f'{W}/clean4k.mp4'), pictures(f'{W}/proxy.mp4'), st['stretches'], j['film'], open(f'{W}/parts/a-01.wav', 'rb').read(), st['joins_raw'])
        mixed = f'{td}/mixed.mov'; subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=64x36:r=60:d=4', '-vf', "select='lt(n,20)+not(mod(n,2))'", '-fps_mode', 'vfr', '-video_track_timescale', '600', mixed], check=True); q = fc.probe(mixed)
        ok(q['fps'] == 60 and 30 < q['real'] < 34 and not fc.real_slow(q['real']), f'a real file whose clock says 60 and whose pictures are 30 a second: {q}')
        full = got['software', False]; grey = full[0][0]
        ok(np.all(np.diff(grey[:58]) > 0.3), 'each picture of the drawn film has its own grey')
        for (by, half), (big, small, st, where, wav, joins) in got.items():
            ok(st == full[2] and where == full[3] and wav == full[4], f'{by} half={half}: the same times of the clips and the same sound: {st} {where}')
            ok(json.load(open(f'{td}/{by}{half}/match/stretches.json')).get('half') is (True if half else None), 'the clean file says that it has half the pictures: the job then makes no replay'); ok(joins == [29 if half else 58], f'{by} half={half}: the join, in pictures of the clean file: {joins}')
            want = grey[::2] if half else grey      # one picture on is 1.6 greys on; the files of both ways are not the same bytes
            for im, w_, what in ((big[0], want, 'the clean file'), (small[0], grey[::2], 'the working copy, every second picture')):
                d = np.abs(im - w_); ok(d.max() <= NEAR and d.mean() < 0.4 and abs((im - w_).mean()) < 0.35, f'{by} half={half}: {what}, picture for picture: {d.max()} {d.mean()} {(im - w_).mean()}')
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
                    im, col = pictures(f'{W}/{name}.mp4'); ok(len(im) == len(w_) and np.abs(im - w_).max() <= NEAR and np.abs(col.mean(0) - full[0][1].mean(0)).max() < 1.5, f'one piece by the chip, one by software, half={half}, {name}: {len(im)} {(im - w_).round(1).tolist()}')
                last = [float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{W}/clean4k.mp4', 1.5, 0.3, fps=30000 / 1001, size=(640, 360))]; k = [float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{td}/software{half}/clean4k.mp4', 1.5, 0.3, fps=30000 / 1001, size=(640, 360))]
                ok(len(last) == len(k) and max(abs(x - y) for x, y in zip(last, k)) <= NEAR, f'and after a jump into the second piece: {last} {k}')
        if fc.has_chip():        # a PQ film by both ways
            pq = f'{td}/pq.mov'; drawn(pq, 1.4, 'smpte2084'); q = fc.probe(pq); ok(q['trc'] == 'smpte2084', f'a PQ film: {q}'); two = []
            for by, env in (('software', '0'), ('chip', 'auto')):
                W = f'{td}/pq-{by}'; os.makedirs(W); os.environ['CLEAN_CHIP'] = env
                try: part = fc.clean_stretch(pq, 0, 0.2, 1.0, q, W)
                finally: del os.environ['CLEAN_CHIP']
                ok(part['by'] == by, f'PQ, cut by {part}'); two.append(pictures(f'{W}/parts/v4k-00.mp4'))
            ok(np.abs(two[0][0] - two[1][0]).max() < NEAR and np.abs(two[0][1] - two[1][1]).max() < 1.5, f'the same greys and colours: {np.abs(two[0][0] - two[1][0]).max()} {np.abs(two[0][1] - two[1][1]).max()}')
        # the reader of the clean file (render.py asks for 30000/1001 a second) gets the same moments at both rates
        for t0 in (0.0, 0.31, 1.2):
            a, b = [[float(im[40:200, 40:-40].mean()) for t, im in people.read_frames(f'{td}/software{h}/clean4k.mp4', t0, 0.5, fps=30000 / 1001, size=(640, 360))] for h in (False, True)]
            d = [abs(x - y) for x, y in zip(a, b)]; ok(len(a) == len(b) and max(d) < 3.6 and sum(d) / len(d) < 2.2, f'from {t0}: about one film picture (1.8 greys) apart at most: {a} {b}')


NEAR = 0.8      # greys between a picture of the chip's file and the same one of software's: the filters are the same, only the encoders are not


def tags(path):
    """The size, the turn and the colour tags of a video file."""
    s = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,color_space,color_primaries,color_transfer:stream_side_data=rotation', '-of', 'json', path], capture_output=True, text=True).stdout)['streams'][0]
    return s['width'], s['height'], [x['rotation'] for x in s.get('side_data_list') or [] if 'rotation' in x], [s.get(k) for k in ('color_space', 'color_primaries', 'color_transfer')]


def pixels(path, w, h, vf=''):
    """The pictures of a file as they lie in it (ffmpeg does not turn them) -> N x h x w x 3."""
    import numpy as np
    return np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-noautorotate', '-i', path, '-vf', f'{vf}scale={w}:{h}:flags=area', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout, np.uint8).reshape(-1, h, w, 3).astype(float)


def cut_and_join(film, S, info, W, env):
    os.makedirs(W); os.environ['CLEAN_CHIP'] = env
    try: parts = [fc.clean_stretch(film, i, a, b, info, W) for i, (a, b) in enumerate(S)]
    finally: del os.environ['CLEAN_CHIP']
    ok(os.listdir(tempfile.tempdir) == [], 'no temporary folder is left'); return parts, fc.join(W, S, info, parts)


def turned():
    """A film turned by 0, 90, 180 and 270 degrees, by both ways, made smaller on the way: upright pictures, no turn left in the files. The drawn film shows which side is up: its patches are at the bottom."""
    import numpy as np
    with tempfile.TemporaryDirectory(dir=TMP.name) as td, put(fc, CLEAN_W=320):
        flat = f'{td}/flat.mov'; drawn(flat, 1.4, 'arib-std-b67'); first = None
        for turn in (0, 90, 180, 270):
            film = f'{td}/{turn}.mov'; subprocess.run(['ffmpeg', '-v', 'error', '-display_rotation', str(turn), '-i', flat, '-c', 'copy', film], check=True)
            info = fc.probe(film); side = turn in (90, 270); ok((info['w'], info['h'], info['turned']) == ((360, 640) if side else (640, 360)) + (turn != 0,), f'{turn}: the upright size: {info}'); got = {}
            for env in ('0', 'auto') if fc.has_chip() else ('0',):
                W = f'{td}/{turn}-{env}'; parts, _ = cut_and_join(film, [[0.2, 0.8]], info, W, env); ok(parts[0]['by'] == ('chip' if env == 'auto' and not turn else 'software'), f'{turn}: {parts}')
                h = 568 if side else 180; big, small = tags(f'{W}/clean4k.mp4'), tags(f'{W}/proxy.mp4')
                ok(big == (320, h, [], ['bt709'] * 3) and small == (1920, round(1920 * h / 320 / 2) * 2, [], ['bt709'] * 3), f'{turn} {env}: the size, no turn, the colour tags: {big} {small}')
                w_, h_ = (180, 320) if side else (320, 180); got[env] = pixels(f'{W}/clean4k.mp4', w_, h_)
                if first is None: first = got[env][:1]; ok(np.abs(first[0, :100].std((0, 1))).max() < 3 < first[0, 130:160].std((0, 1)).max(), 'the drawn film: the patches are at the bottom')
                want = np.rot90(first, turn // 90, (1, 2))
                for what, im in (('clean4k.mp4', got[env][:1]), ('proxy.mp4', pixels(f'{W}/proxy.mp4', w_, h_)[:1]), ('the key frame (a JPEG has its own colour matrix)', pixels(f'{W}/match/kf/000001.jpg', w_, h_))):
                    d = np.abs(im - want); lim = 20 if 'key' in what else 6; ok(np.percentile(d, 95) < lim and d.mean() < lim / 2.4, f'{turn} {env}: {what} is upright: {np.percentile(d, 95):.1f} {d.mean():.2f}')
            if len(got) == 2: d = got['auto'] - got['0']; ok(len(d) == 34 and np.abs(d).mean() < 1.5 and np.abs(d.mean((0, 1, 2))).max() < 0.8, f'{turn}: asked for the chip, against software: {np.abs(d).mean():.2f} {d.mean((0, 1, 2)).round(2)}')


def damaged():
    """A film with a damaged place: the pictures and the sound stay together, by both ways, or the cut stops with a reason."""
    import numpy as np, wave
    def spoil(src, out, kind, a, b, how):
        """The packets of one kind from a to b seconds: 'gone': no reader can take them (zeros); 'broken': the head is whole and the rest is noise."""
        d = bytearray(open(src, 'rb').read()); n = 0
        for x in json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', f'{kind}:0', '-show_entries', 'packet=pts_time,pos,size', '-of', 'json', src], capture_output=True, text=True).stdout)['packets']:
            if not a <= float(x['pts_time']) < b: continue
            p, z = int(x['pos']), int(x['size']); n += 1; q = 0 if how == 'gone' else min(40, z // 2); d[p + q:p + z] = bytes(z - q) if how == 'gone' else bytes((37 * k + n) % 251 for k in range(z - q))
        ok(n > 5, f'{n} packets spoiled'); open(out, 'wb').write(d)
    with tempfile.TemporaryDirectory(dir=TMP.name) as td:
        good = f'{td}/good.mov'; drawn(good, 4.4, 'arib-std-b67'); info = fc.probe(good); S = [[0.2, 2.2], [2.4, 3.0]]; ways = ('0', 'auto') if fc.has_chip() else ('0',)
        parts, _ = cut_and_join(good, S, info, f'{td}/ref', '0'); ok(all('holes' not in p and 'silence' not in p for p in parts), 'a good film has no hole')
        ref = [pictures(f'{td}/ref/{x}.mp4')[0] for x in ('clean4k', 'proxy')]; read = lambda p: np.frombuffer(wave.open(p).readframes(10 ** 9), '<i2').astype(float)[::2]; tone = read(f'{td}/ref/parts/a-00.wav')
        spoil(good, f'{td}/v.mov', 'v', 1.0, 1.34, 'gone'); spoil(f'{td}/v.mov', f'{td}/gone.mov', 'a', 1.0, 1.3, 'gone'); spoil(good, f'{td}/broken.mov', 'v', 1.0, 1.34, 'broken')
        for name in ('gone', 'broken'):
            for env in ways:
                W = f'{td}/{name}-{env}'; parts, _ = cut_and_join(f'{td}/{name}.mov', S, info, W, env); ok(parts[0]['by'] == 'software' and parts[1]['by'] == ('chip' if env == 'auto' else 'software') and 'holes' not in parts[1], f'{name} {env}: only the damaged stretch goes to software: {parts}')
                for x, r, f in zip(('clean4k', 'proxy'), ref, (info['fps'], info['fps'] / 2)):
                    im = pictures(f'{W}/{x}.mp4')[0]; t = 0.2 + np.arange(len(r)) / f; fine = (t < 0.95) | (t > 2.05)      # a key frame each second: after 2.0 s of the film all is well again
                    ok(len(im) == len(r) and np.abs(im - r)[fine].max() <= NEAR, f'{name} {env} {x}: every picture at its own time: {np.abs(im - r)[fine].max()} {len(im)}')
                snd = read(f'{W}/parts/a-00.wav'); ok(len(snd) == len(tone), f'{name} {env}: the sound has its length: {len(snd)} {len(tone)}')
                d = np.abs(snd - tone); ok(d[:int(.7 * 48000)].max() < 400 and d[int(1.25 * 48000):].max() < 400, f'{name} {env}: the sound after the place is at its own time: {d[int(1.25 * 48000):].max()}')
                if name == 'gone':
                    (a, b), = parts[0]['holes']; ok(0.7 < a < 0.84 and 1.1 < b < 1.9 and parts[0]['silence'] > 0.2, f'the hole and the lost sound are in the result: {parts[0]}')
                    grey = pictures(f'{W}/clean4k.mp4')[0]; k = int(a * info['fps']) + 3; ok(np.abs(np.diff(grey[k:int(b * info['fps']) - 2])).max() < 0.2, 'the picture before the hole stays')
        for env in ways:        # a stretch that starts inside the hole: its first picture waits for its own time
            W = f'{td}/inside-{env}'; parts, _ = cut_and_join(f'{td}/gone.mov', [[1.2, 2.8]], info, W, env); im = pictures(f'{W}/clean4k.mp4')[0]; t = 1.2 + np.arange(len(im)) / info['fps']
            flat_ = pictures(f'{td}/whole/clean4k.mp4')[0] if os.path.isdir(f'{td}/whole') else (cut_and_join(good, [[1.2, 2.8]], info, f'{td}/whole', '0'), pictures(f'{td}/whole/clean4k.mp4')[0])[1]
            ok(parts[0]['holes'][0][0] == 0 and len(im) == len(flat_) and np.abs(im - flat_)[t > 2.05].max() <= NEAR, f'{env}: a start inside the hole: {parts} {np.abs(im - flat_)[t > 2.05].max()}')
        # a film whose clock is 4% slow (a real phone needs more than two minutes to be as far off): the pictures and the sound of the file are at the same times, and each picture goes there
        subprocess.run(['ffmpeg', '-v', 'error', '-itsscale', '1.04', '-i', good, '-c', 'copy', f'{td}/slow.mov'], check=True); sinfo = dict(fc.probe(f'{td}/slow.mov'), rate=info['rate'], fps=info['fps'])
        for env in ways:
            W = f'{td}/slow-{env}'; parts, _ = cut_and_join(f'{td}/slow.mov', [[0.2, 3.2]], sinfo, W, env); ok(parts[0]['by'] == ('chip' if env == 'auto' else 'software') and 'holes' not in parts[0], f'{env}: the clock of the film is off, the same way cuts again: {parts}')
            im = pictures(f'{W}/clean4k.mp4')[0]; t = 0.2 + np.arange(len(im)) / info['fps']; every = pictures(f'{td}/all/clean4k.mp4')[0] if os.path.isdir(f'{td}/all') else (cut_and_join(good, [[0.0, 4.0]], info, f'{td}/all', '0'), pictures(f'{td}/all/clean4k.mp4')[0])[1]
            at = np.round(t / 1.04 * info['fps']).astype(int); d = np.min([np.abs(im - every[np.clip(at + k, 0, len(every) - 1)]) for k in (-1, 0, 1)], 0); ok(d.max() <= 1.2, f'{env}: each picture at the time of the film, to the end: {d.max()} {int(d.argmax())}')
        spoil(good, f'{td}/long.mov', 'v', 0.9, 3.4, 'gone')
        for env in ways:
            os.environ['CLEAN_CHIP'] = env; os.makedirs(f'{td}/long-{env}')
            try: said = raised(fc.clean_stretch, f'{td}/long.mov', 0, 0.2, 4.2, info, f'{td}/long-{env}')
            finally: del os.environ['CLEAN_CHIP']
            ok(said and 'the film gives no pictures from 0.' in said and os.listdir(f'{td}/long-{env}') == [] == os.listdir(tempfile.tempdir), f'too long a hole: a clear error, and no file: {said}')


def colours():
    """A film that does not say its colours: the files of the cut have the lime of the house, and the same one from an ffmpeg that does not hear "-colorspace" (6.1 of Ubuntu 24.04)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal')); import rehearse
    with tempfile.TemporaryDirectory(dir=TMP.name) as td:
        os.makedirs(f'{td}/new'); os.makedirs(f'{td}/old'); new = rehearse.lime_of_a_film(f'{td}/new'); was = os.environ['PATH']; os.environ['PATH'] = rehearse.older(td) + os.pathsep + was
        try:
            old = rehearse.lime_of_a_film(f'{td}/old')
            with put(fc, TO709=fc.TO709.replace(':out_color_matrix=bt709', '')): bare = rehearse.lime_of_a_film(f'{td}/old')
            try:
                with put(fc, TO709=''): rehearse.lime_of_a_film(f'{td}/old'); nameless = ''
            except RuntimeError as e: nameless = str(e)
        finally: os.environ['PATH'] = was
    far = lambda v: max(abs(a - b) for a, b in zip(v, rehearse.LIME)); ok(len(new) == 6 and new == old and max(map(far, new.values())) <= 6, f'the lime of a cut film: {new} {old}')
    ok(min(map(far, bare.values())) > 10, f'without the words of TO709 the older one gives the pixels of bt601, so this test can see it: {bare}'); ok('does not say that its colours are bt709' in nameless, f'and a file that does not say its name is told: {nameless}')


PARTS = {'cuts': real, 'turned': turned, 'damaged': damaged, 'colours': colours}
why = ffmpeg_can()
left = ''
if why: n = sum(inspect.getsource(f).count('ok(') for f in PARTS.values()); left = f' (the cuts of a drawn film did not run: {why}: {n} checks in {len(PARTS)} parts did not run)'
else:
    for part in sys.argv[1:] or PARTS: PARTS[part]()
print(f'ok {checks} checks{left}', file=_out)
