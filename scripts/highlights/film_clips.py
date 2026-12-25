"""The clean clips of a reel from the whole film: each stretch decoded from the camera file, then joined into what the
reel job's step "clips" writes. The work of `modal/fullclips.py` (by hand) and of `modal/fastreel.py` (a whole film,
with no person); each Modal function there reloads the store, calls one of these, and commits.

A phone cuts its stretches out of the film without decoding, and the reel job then finds the joins and the flash-backs
of that cut. With the whole film on the store there is nothing to repair: each stretch is decoded from the camera file
from the key frame before it, and encoded once. `join` writes what `run_make` looks for before it skips the step
"clips": clean4k.mp4, proxy.mp4, index.json, match/stretches.json, match/kf/ and match/kf_times.txt, and film.json
(where each clip sits in the film).

A copy of the stretches made with `ffmpeg -c copy` and joined does not work as the job's "video" (27 November 2026):
a stretch cut inside a group of pictures gives "Invalid data found" at each join, each machine then counts other
pictures, and the job stops with "clean file 196.20 s, working copy 196.06 s".
"""
import functools, os, json, math, subprocess, tempfile, wave
from fractions import Fraction

# The curves of an HDR film into normal video, and the colour tags of every file the job writes (fastreel.py too)
TONE = {'arib-std-b67': ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                         "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=contrast=1.13:brightness=-0.02:saturation=1.22"),
        'smpte2084': ("zscale=tin=smpte2084:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                      "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")}
CHIP_Q = (80, 80)         # the quality of the chip's encoder, 1 to 100: the clean file, the 1080p copy
C709 = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
# The width of clean4k.mp4. On the Mac a smaller one (CLEAN_WIDTH=2880) keeps full 4K pictures out of Python and halves the
# disk: ffmpeg scales. The parts of the reel are then drawn at that width (stretches.json "scale").
def clean_width(text):
    """The width of clean4k.mp4 from CLEAN_WIDTH: a multiple of 32, or the next one below. Then 9/16 of it is even too, and x264 takes both
    the wide and the tall picture (2000 would be 1125 high). Pure."""
    w = int(text or 3840) // 32 * 32
    if w <= 0: raise ValueError(f'CLEAN_WIDTH={text} is not a width')
    return w


CLEAN_W = clean_width(os.environ.get('CLEAN_WIDTH'))


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0: raise RuntimeError(f"{os.path.basename(cmd[0])} failed: {(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def probe(path):
    """The size of the pictures as a player shows them (upright), the rate and the curve. "turned": the film has a display matrix, so its
    pictures lie on their side or on their head in the file."""
    s = json.loads(sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,color_transfer:stream_side_data=rotation', '-of', 'json', path]))['streams'][0]
    n, d = s['r_frame_rate'].split('/'); w, h, turned = upright(s)
    return {'w': w, 'h': h, 'rate': s['r_frame_rate'], 'fps': float(n) / float(d), 'trc': s.get('color_transfer', ''), 'turned': turned}


def upright(stream):
    """(width, height, turned) of a video stream of ffprobe, as a player shows it. Pure."""
    turn = [x['rotation'] for x in stream.get('side_data_list') or [] if 'rotation' in x]; w, h = stream['width'], stream['height']
    return (h, w, True) if turn and round(float(turn[0])) % 180 == 90 else (w, h, bool(turn))


def frames_of(path):
    return int(sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', path]).strip().strip(','))


def even_frames(start, end, fps):
    """How many pictures a stretch keeps: an even number, so the working copy (every second picture) keeps the clock."""
    return max(2, int((end - start) * fps) // 2 * 2)


def checked(stretches):
    """The stretches in the order of the film, or ValueError: each number is a number, none empty, none over the next. Pure."""
    S = sorted([float(a), float(b)] for a, b in stretches)
    if not all(math.isfinite(x) for s in S for x in s): raise ValueError('a stretch has a time that is not a number')
    if not S or any(b <= a for a, b in S) or any(S[i][1] > S[i + 1][0] for i in range(len(S) - 1)):
        raise ValueError('the stretches must not be empty and must not overlap')
    return S


def clip_scale(info):
    """How many times 1920x1080 the parts of the reel are drawn: 2 for a 4K film, less when CLEAN_W is smaller. Pure."""
    s = 2 if min(info['w'], info['h']) >= 2000 or max(info['w'], info['h']) >= 3000 else 1
    return s if CLEAN_W >= 1920 * s else CLEAN_W / 1920


def half_rate(info):
    """Whether the clean file keeps every second picture: asked for (info["half"], the request's "clean_half"), and the film has more than 40 a second. Pure."""
    return bool(info.get('half')) and Fraction(info['rate']) > 40


def clean_fps(info):
    """The pictures a second of clean4k.mp4: the film's, or half of them (`half_rate`). Pure."""
    return info['fps'] / 2 if half_rate(info) else info['fps']


# ----- the video chip of a Mac (VideoToolbox): it reads the film, makes the picture smaller and writes H.264

def chip_asked(text):
    """CLEAN_CHIP: nothing or "auto" (the chip where this ffmpeg has it), or "0" (always software). Pure."""
    t = (text or 'auto').strip().lower()
    if t not in ('auto', '0'): raise ValueError(f'CLEAN_CHIP={text} is not "auto" or "0"')
    return t == 'auto'


@functools.lru_cache(maxsize=None)
def has_chip():
    """Whether this ffmpeg can read, scale and write with the video chip. It asks ffmpeg, not the name of the machine."""
    try: said = [sh(['ffmpeg', '-hide_banner', x]).split() for x in ('-hwaccels', '-filters', '-encoders')]
    except (OSError, RuntimeError): return False
    return all(w in s for w, s in zip(('videotoolbox', 'scale_vt', 'h264_videotoolbox'), said))


TABLE_N = 41             # places on each side of the colour table: with 65 the cut takes 13% longer, and no eye sees the gain


def _through(vf, planes, fmt, out_fmt):
    """Three planes (numpy, height x width) through ffmpeg's own filters, as three planes."""
    import numpy as np
    h, w = planes[0].shape; t = {'yuv444p': np.uint8, 'yuv444p16le': '<u2'}
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'rawvideo', '-pix_fmt', fmt, '-s', f'{w}x{h}', '-i', '-', '-vf', vf, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', out_fmt, '-'],
                       input=np.stack(planes).astype(t[fmt]).tobytes(), capture_output=True)
    if r.returncode or len(r.stdout) != 3 * h * w * np.dtype(t[out_fmt]).itemsize: raise RuntimeError(f'the colour table failed: {r.stderr.decode()[-500:]}')
    return np.frombuffer(r.stdout, t[out_fmt]).reshape(3, h, w)


SCALER_LOSS = 0.2        # of a 10 bit step: the chip's scaler gives Cb and Cr back this much too low (0.19 to 0.23, at all sizes and colours, as soon as a picture has any noise)


def tone_table(trc, path, lift=0.0):
    """The curve TONE[trc] as one 3D table, a .cube file. The curve looks at one pixel at a time, so a table holds it. ffmpeg itself runs
    a grid of colours through it. The table goes from the film's R, G, B (not yet light: the film's own curve) to the clean file's Y, Cb, Cr
    (in the places G, B, R: `table_filters`). Its sides must be R, G, B: the curve takes the largest of the three, so it has a crease
    where two are equal, and there the pieces of the table meet too. With the sides Y, Cb, Cr bright places came out 1 level too dark.
    lift: what the pictures have lost in Cb and Cr before the table, in 10 bit steps (SCALER_LOSS)."""
    import numpy as np
    head, _, tail = TONE[trc].partition(',format=yuv420p'); tail = tail.strip(',')
    if not head or (tail and (not tail.startswith('eq=') or ',' in tail)): raise ValueError('this curve does not fit into the table')
    g = np.arange(TABLE_N) / (TABLE_N - 1); b_, g_, r_ = np.meshgrid(g, g, g, indexing='ij')      # the order of a .cube file: R is the fastest
    y = 0.2627 * r_ + 0.678 * g_ + 0.0593 * b_; flat = lambda a: np.clip(np.round(a * 65472), 0, 65535).reshape(TABLE_N * TABLE_N, TABLE_N)       # BT.2020; 0 .. 1023 of 10 bits, in 16 bits (`table_filters`)
    film = f'setparams=range=tv:color_primaries=bt2020:color_trc={trc}:colorspace=bt2020nc'
    run = lambda c: _through(f'{film},{head},format=yuv444p16le', [flat(y), flat(c + (b_ - y) / 1.8814), flat(c + (r_ - y) / 1.4746)], 'yuv444p16le', 'yuv444p16le') / 256.0
    out = run(512 / 1023)
    if lift: out[1:] = run((512 + lift) / 1023)[1:]        # only Cb and Cr: in Y it would move the crease away from the places of the table
    if tail:        # eq works on 8 bits and cuts the rest off: its steps, made smooth, give the same mean
        x = np.arange(256); stairs = _through(tail, [np.tile(x, (16, 1))] * 3, 'yuv444p', 'yuv444p')[:, 0].astype(float)
        smooth = [np.convolve(np.pad(s, 4, mode='edge'), np.ones(9) / 9, 'valid') for s in stairs]
        for s, q in zip(stairs, smooth): q[:5], q[-5:] = s[:5], s[-5:]
        out = np.stack([np.interp(o, x, q) for o, q in zip(out, smooth)])
    out = np.clip((out * 16 + 0.5) / 4095, 0, 1)        # lut3d cuts off below its last bit (12 bits): half a step more
    with open(path + '.part', 'w') as f:
        f.write(f'LUT_3D_SIZE {TABLE_N}\n'); np.savetxt(f, np.stack([out[2], out[0], out[1]], -1).reshape(-1, 3), fmt='%.6f')
    os.replace(path + '.part', path)
    return path


def in_graph(path):
    """A path as a value inside a filter graph: ffmpeg reads it two times, so its special signs get a backslash two times. Pure."""
    for signs in ("\\':", "\\'[],;"): path = ''.join('\\' + c if c in signs else c for c in path)
    return path


def table_filters(cube):
    """The filters from 10 bit pictures of an HDR film (p010) to the clean file's yuv420p through the table: to R, G, B with the matrix of
    BT.2020, then the table, which gives Y, Cb, Cr in the places G, B, R; these only change their names. The first step reads the numbers as if
    they used the full range (rin=pc). They do not, and the table knows it: this leaves room for colours brighter than white, which R, G, B would cut off."""
    return (f'format=yuv420p10le,zscale=min=bt2020nc:rin=pc:m=gbr:r=pc,format=gbrp12le,lut3d=file={in_graph(cube)}:interp=tetrahedral,'
            'mergeplanes=map0s=0:map0p=0:map1s=0:map1p=1:map2s=0:map2p=2:format=yuv444p12le,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p')


# ----- the pictures of the film that are really there

HOLE_MAX = 2.0           # seconds. A hole in the film up to this long shows the picture before it; a longer one stops the cut
DRIFT_MAX = 0.06         # seconds. The clock of a phone is not exact: a good film was 0.027 s off after 28 s (measured on 25 December 2026)


def seen_times(path):
    """The times (s, from the start of the stretch) of the pictures that the reader gave, from the file of `cut_command`. No file: no picture."""
    if not os.path.exists(path): return []
    with open(path) as f: return [float(x.split('pts_time:')[1]) for x in f if 'pts_time:' in x]


def out_of_step(times, n, fps):
    """Why the first `n` pictures are not the `n` pictures from the start of the stretch, or ''. A count does not show it: when pictures are
    lost at a damaged place, later ones fill the number. So: the first is at the start, each is one step after the one before, and the clock of the film does not run away (DRIFT_MAX). Pure."""
    t = [x * fps for x in times[:n]]
    if len(t) < n: return f'{len(t)} pictures read, {n} wanted'
    if not -0.5 < t[0] < 1.5: return f'the first picture is {times[0]:.2f} s after the start'
    for k in range(1, n):
        if not 0 < t[k] - t[k - 1] < 1.6: return f'after {times[k - 1]:.2f} s the next picture is {times[k] - times[k - 1]:.3f} s on'
        if abs(t[k] - t[0] - k) > DRIFT_MAX * fps: return f'at {times[k]:.2f} s the pictures are {abs(t[k] - t[0] - k) / fps:.3f} s off'
    return ''


def holes(times, n, fps):
    """Where a stretch of `n` pictures has none in the film: [from, to] in seconds from its start, longer than two steps. Pure."""
    end = n / fps; t = [0.0] + [x for x in times if 0 <= x < end] + [end]
    return [[round(a, 3), round(b, 3)] for a, b in zip(t, t[1:]) if (b - a) * fps > 2.5]


def cut_command(video, start, end, n, info, big, prox, seen, cube=None, fill=False):
    """The ffmpeg command of one stretch: `n` pictures of the film from `start`, as the clean piece `big` and the 1080p piece `prox`. The file
    `seen` gets the film's time of each picture that was read (`seen_times`). cube: the colour table ('' for a film in normal colours), and
    then the video chip does the work, and stops at the first error (-xerror); None: software. fill (software): the pictures go to their
    own time, and where the film has none the picture before stays; no share of errors stops it."""
    chip = cube is not None; tone = TONE.get(info['trc'], 'format=yuv420p'); r = Fraction(info['rate']); halve = r > 40; r2 = r / 2 if halve else r; half = half_rate(info)
    every = "*not(mod(n,2))" if half else ''; rate = f'{r2.numerator}/{r2.denominator}' if half else info['rate']
    if chip:
        size = f'scale_vt={CLEAN_W}:-2,' if info['w'] > CLEAN_W else ''
        look = size + ('hwdownload,format=p010le,' + table_filters(cube) if cube else 'hwdownload,format=nv12,format=yuv420p')
        read = ['-xerror', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld']; enc = lambda q, sw: ['-c:v', 'h264_videotoolbox', '-q:v', str(q)]
    else:
        look = (f'scale={CLEAN_W}:-2:flags=lanczos,' if info['w'] > CLEAN_W else '') + tone
        read = [*(['-max_error_rate', '1'] if fill else []), '-threads', '0']; enc = lambda q, sw: ['-c:v', 'libx264', '-preset', 'fast', '-crf', str(sw)]
    small = 'scale=1920:-2:flags=lanczos,'; second = "select='not(mod(n,2))'," if halve and not half else ''; small = second + small if chip else small + second     # first the choice, then the work
    times = f'metadata=mode=add:key=k:value=1,metadata=mode=print:file={in_graph(seen)},'
    first = f'STARTPTS*TB*({info["rate"]})'      # the first picture, in steps after the start: its part of a step is only where the start fell between two pictures
    if fill: times += f"setpts='PTS-({first}-gte({first},1.5)*floor({first}))/({info['rate']})/TB',fps=fps={info['rate']}:start_time=0,"
    graph = f"[0:v]{times}select='lt(n,{n}){every}',setpts=N/({rate})/TB,{look},split=2[a][b];[b]{small}setpts=N/({r2.numerator}/{r2.denominator})/TB[p]"
    return ['ffmpeg', '-v', 'error', '-nostdin', '-y', *read, '-ss', f'{start:.3f}', '-t', f'{end - start + 2:.3f}', '-i', video, '-filter_complex', graph,
            '-map', '[a]', '-r', rate, *enc(CHIP_Q[0], 16), '-g', '30' if half else '60', '-pix_fmt', 'yuv420p', *C709, '-an', big,
            '-map', '[p]', '-r', f'{r2.numerator}/{r2.denominator}', *enc(CHIP_Q[1], 17), '-g', '30', '-pix_fmt', 'yuv420p', *C709, '-an', prox]


def sound_length(path):
    with wave.open(path) as f: return f.getnframes() / f.getframerate()


def cut_sound(video, start, seconds, path):
    """The sound of a stretch -> how many seconds of it the film does not have. Lost sound would pull the rest forward: silence takes its place."""
    cmd = lambda *more: ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-ss', f'{start:.3f}', '-t', f'{seconds:.4f}', '-i', video, '-map', '0:a:0', '-vn', *more, '-ar', '48000', '-ac', '2', '-c:a', 'pcm_s16le', path]
    sh(cmd()); lost = seconds - sound_length(path)
    if abs(lost) < 0.03: return 0
    sh(cmd('-af', f'aresample=async=1:min_hard_comp=0.01:first_pts=0,apad=whole_dur={seconds:.4f}')); left = seconds - sound_length(path)
    if abs(left) >= 0.03: raise RuntimeError(f'the sound from {start:.2f} s of the film is {seconds - left:.2f} s long, {seconds:.2f} s wanted')
    return round(lost, 2)


def clean_stretch(video, i, start, end, info, W):
    """One stretch of the film as a 4K piece and a 1080p piece at half the frame rate, and its sound, in W/parts/. The video chip cuts it where
    there is one; when the chip cannot (another kind of film, a damaged place), software does. A turned film goes to software: ffmpeg turns
    its pictures upright there, and not on the chip. A PQ film too: its table was never compared on a real film.
    Pictures or sound that the film has lost do not shorten the stretch (`cut_command` fill, `cut_sound`), or the two would part.
    info["half"]: the 4K piece at half the rate too."""
    import time
    a = time.time(); n = even_frames(start, end, info['fps']); half = half_rate(info); halve = Fraction(info['rate']) > 40
    want = (n // 2 if half else n, n // 2 if halve else n); say = lambda text: print(f'stretch {i}: {text}', flush=True); gaps = []
    chip = chip_asked(os.environ.get('CLEAN_CHIP')) and not info.get('turned') and info['trc'] != 'smpte2084' and has_chip()
    with tempfile.TemporaryDirectory(prefix='stretch-') as tmp:
        big, prox, seen = f'{tmp}/p4k.mp4', f'{tmp}/pp.mp4', f'{tmp}/seen.txt'
        def cut(cube=None, fill=False):
            sh(cut_command(video, start, end, n, info, big, prox, seen, cube, fill)); t = seen_times(seen); gaps = holes(t, n, info['fps']) if fill else []
            for x, y in gaps:
                if y - x > HOLE_MAX: raise RuntimeError(f'stretch {i}: the film gives no pictures from {start + x:.2f} to {start + y:.2f} s (a damaged place, or its end). One picture cannot stay for {y - x:.1f} s: choose a stretch without this place')
            got = frames_of(big), frames_of(prox); why = '' if fill else out_of_step(t, n, info['fps'])
            if got != want: raise RuntimeError(f'stretch {i}: {got[0]} pictures and {got[1]} in the working copy, {want[0]} and {want[1]} wanted')
            if why: raise RuntimeError(f'the pictures are not one after the other: {why}')
            return gaps
        try: cut((tone_table(info['trc'], f'{tmp}/tone.cube', SCALER_LOSS if info['w'] > CLEAN_W else 0.0) if info['trc'] in TONE else '') if chip else None)
        except (RuntimeError, ValueError) as e:
            say(f'{"the video chip" if chip else "software"} did not do it, software puts each picture at its own time now: {str(e)[-300:]}'); chip = False; gaps = cut(fill=True)
        for x, y in gaps: say(f'the film gives no pictures from {start + x:.2f} to {start + y:.2f} s: the one before stays for {y - x:.2f} s')
        lost = cut_sound(video, start, n / info['fps'], f'{tmp}/a.wav')
        if lost: say(f'the film has lost {lost} s of sound here: silence takes its place')
        d = f'{W}/parts'; os.makedirs(d, exist_ok=True)
        for src, name in ((big, f'v4k-{i:02d}.mp4'), (prox, f'vp-{i:02d}.mp4'), (f'{tmp}/a.wav', f'a-{i:02d}.wav')): sh(['cp', src, f'{d}/{name}'])
    how = 'chip' if chip else 'software'; took = round(time.time() - a, 1); say(f'{want[0]} pictures by {"the video chip" if chip else how} in {took} s')
    return {'i': i, 'frames': want[0], 'by': how, 'seconds': took, **({'holes': gaps} if gaps else {}), **({'silence': lost} if lost else {})}


def join(W, stretches, info, parts, stills=True):
    """The pieces into clean4k.mp4 and proxy.mp4 with the sound, 3 frames a second, and stretches.json (as the job's
    join_clean), and film.json: where each clip sits in the film. stills=False: without the 3 frames a second (local_reel.py, when nothing reads them)."""
    n = len(stretches); fps = clean_fps(info); M = f'{W}/match'; kf = f'{M}/kf'; os.makedirs(kf, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='film-join-') as tmp:
        for kind in ('v4k', 'vp', 'a'):
            with open(f'{tmp}/{kind}.txt', 'w') as f:
                for i in range(n): f.write(f"file '{W}/parts/{kind}-{i:02d}.{'wav' if kind == 'a' else 'mp4'}'\n")
        sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', f'{tmp}/a.txt', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', f'{tmp}/a.m4a'])
        for kind, name in (('v4k', 'clean4k.mp4'), ('vp', 'proxy.mp4')):
            sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', f'{tmp}/{kind}.txt', '-i', f'{tmp}/a.m4a', '-map', '0:v', '-map', '1:a', '-c', 'copy', '-shortest',
                '-movflags', '+faststart', f'{tmp}/{name}'])
            sh(['cp', f'{tmp}/{name}', f'{W}/{name}'])
        dur = lambda p: float(sh(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]).strip())
        d4, dp, fp = dur(f'{tmp}/clean4k.mp4'), dur(f'{tmp}/proxy.mp4'), probe(f'{tmp}/proxy.mp4')['fps']
        if abs(d4 - dp) > 0.1 or not 29 < fp < 31: raise RuntimeError(f'clean file {d4:.2f} s, working copy {dp:.2f} s at {fp:.2f} a second')
        if stills: sh(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', f'{tmp}/proxy.mp4', '-vf', "select='not(mod(n,10))'", '-fps_mode', 'passthrough', '-q:v', '2', f'{kf}/%06d.jpg'])
    json.dump({'clean4k.mp4': {'start': 0.0}}, open(f'{W}/index.json', 'w'))
    k = len([x for x in os.listdir(kf) if x.endswith('.jpg')])
    open(f'{M}/kf_times.txt', 'w').write(''.join(f'{i * 10 / fp:.3f}\n' for i in range(k)))
    edges = [0]
    for p in parts: edges.append(edges[-1] + p['frames'])
    json.dump({'stretches': [[round(edges[i] / fps, 3), round(edges[i + 1] / fps, 3)] for i in range(n)], 'joins_raw': edges[1:-1], 'flashes_raw': [], 'fps': fps,
               'scale': clip_scale(info), **({'half': True} if half_rate(info) else {})}, open(f'{M}/stretches.json', 'w'))
    film = [[round(s, 3), round(s + p['frames'] / fps, 3)] for (s, _), p in zip(stretches, parts)]
    json.dump({'clips': film}, open(f'{W}/film.json', 'w'))
    return {'clean4k': round(d4, 2), 'proxy': round(dp, 2), 'frames3': k, 'film': film}
