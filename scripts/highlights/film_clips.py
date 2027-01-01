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
# C709 only names the colours. Since ffmpeg 7.1 the first of these options also makes ffmpeg turn the pictures into them; an older one (6.1 of Ubuntu 24.04) writes the name on pixels of
# bt601, without an error. So a graph says it itself: these words go on right behind the flags of a `scale`. Pictures that are bt709 already stay as they are.
# EXACT goes on right behind the name of the method in the "flags" of a "scale" that turns colours (yuv into R, G, B, or one kind of yuv into another: that goes through R, G, B with 8 bits). Without
# it ffmpeg takes its quick way, which rounds down by an amount that hangs on the processor and on the width: up to 3 of 255 darker. With it each machine gives the same pictures.
# All three words are needed: on x86 "accurate_rnd" alone is worse than nothing (5 of 255), and without "full_chroma_int" the machines agree on a lime that is 4 levels off.
EXACT = '+accurate_rnd+full_chroma_int+bitexact'
# NEAREST is the whole "flags" of the reads that choose a portrait (portrait.py, portrait_search.py). Their scores hang on each pixel, and their choice was made with ffmpeg's quick way, which gives
# two rows and two columns of light the one colour sample that stands nearest. So they take the nearest sample too and do not mix samples as EXACT does, which gives other winners. The two other words
# make the rounding the same on each processor: these are the pictures of the quick way without code for the processor.
NEAREST = 'neighbor+accurate_rnd+bitexact'
TO709 = EXACT + ':out_color_matrix=bt709,setparams=colorspace=bt709'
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


LOST = 0.015      # a phone loses a few pictures (up to 1.5%); 3-5% VFR dips or 50-in-60 stay at their average rate


def probe(path):
    """The size of the pictures as a player shows them (upright), the rate and the curve. "turned": the film has a display matrix, so its
    pictures lie on their side or on their head in the file. "real": `real_rate`."""
    s = json.loads(sh(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate,avg_frame_rate,color_transfer,pix_fmt:stream_side_data=rotation', '-of', 'json', path]))['streams'][0]
    n, d = s['r_frame_rate'].split('/'); w, h, turned = upright(s)
    return {'w': w, 'h': h, 'rate': s['r_frame_rate'], 'fps': float(n) / float(d), 'real': real_rate(s), 'trc': s.get('color_transfer', ''), 'turned': turned, 'pix': s.get('pix_fmt', '')}


def real_rate(stream):
    """How many pictures a second a video stream of ffprobe really has: the lower one of the two rates that it states, its clock and its average. A film of 30 in a container of 60 has 30.
    An average that is less than LOST under the clock is a film that lost some pictures, not one of another rate: it keeps the clock. Pure."""
    clock, mean = (float(n) / float(d) if float(d) else 0.0 for n, d in (str(stream.get(k) or '0/0').split('/') for k in ('r_frame_rate', 'avg_frame_rate')))
    return mean if 0 < mean < (1 - LOST) * clock else clock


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


def clean_real(info):
    """The real pictures a second of clean4k.mp4: not more than the film has, halved when clean_half takes every second picture. Pure."""
    real = (info.get('real') or info['fps']) / (2 if half_rate(info) else 1)
    return min(clean_fps(info), real)


SHOWN = 30000 / 1001      # the pictures a second of a reel (render.py FPS)
SLOW = 0.5                # the speed of a replay and of a slow reaction (reel_points.py)
NEAR_30 = 0.1             # how far the real rate may be over SHOWN for a film "near 30": a phone film of 30 in a container of 60 can begin with some pictures at 60
SLOW_UNDER_60 = 'twice'   # the slow part of a film near 30: 'twice' shows each real picture twice; None: no slow part. No picture is made up: a small fast ball would become two (README.md)

def real_slow(fps, speed=SLOW):
    """Whether a part at `speed` has a real picture of the film for each picture that the reel shows: a film of `fps` gives it fps * speed real ones a second. The limit is the rate of the reel
    itself, because between it and nothing there is one good place only, half of it (`near_30`): with 50 a second one picture in six stands twice, a jerk that an eye sees in a flying ball.
    1% is left for the rate of a phone, as render.py `source` leaves it. An unknown rate is not enough. Pure."""
    return isinstance(fps, (int, float)) and math.isfinite(fps) and fps * speed >= 0.99 * SHOWN


def near_30(fps, speed=SLOW):
    """Whether a film under `real_slow` has a real picture for each picture at the reel's rate, so that at half speed each one stands twice, all alike. A film of 50 or 58 a second has not: read at
    that rate some of its pictures stand twice or are left out, and so are those of 24 or 25. Pure."""
    return not real_slow(fps, speed) and isinstance(fps, (int, float)) and math.isfinite(fps) and (1 - LOST) * SHOWN <= fps <= (1 + NEAR_30) * SHOWN


def real_of(st):
    """The real pictures a second of clean4k.mp4, from stretches.json: the one number by which the plan (fastreel.py `no_slow_parts`) and the drawing (render.py `source`) take the way of a slow part.
    A file without "real" is of an older run: its clock. None: not known. Pure."""
    return st.get('real', st.get('fps'))


def folder_rate(W):
    """`real_of` the match folder W, or None when it has no stretches.json."""
    p = os.path.join(W, 'match', 'stretches.json')
    if not os.path.exists(p): return None
    with open(p) as f: return real_of(json.load(f))


def slow_kind(fps, half=False, speed=SLOW):
    """How a slow replay is made from a clean file with `fps` real pictures a second: 'real' (one real picture for each that the reel shows), SLOW_UNDER_60 for a film near 30 ('twice': each real
    picture twice), or None (refused: clean_half dropped pictures, the rate is unknown, or it is another one: `near_30`). Pure."""
    if real_slow(fps, speed): return 'real'
    return SLOW_UNDER_60 if near_30(fps, speed) and not half else None


# ----- the video chip of a Mac (VideoToolbox): it reads the film and writes H.264. The size and the colours are software's own filters

def chip_asked(text):
    """CLEAN_CHIP: nothing or "auto" (the chip where this ffmpeg has it), or "0" (always software). Pure."""
    t = (text or 'auto').strip().lower()
    if t not in ('auto', '0'): raise ValueError(f'CLEAN_CHIP={text} is not "auto" or "0"')
    return t == 'auto'


@functools.lru_cache(maxsize=None)
def has_chip():
    """Whether this ffmpeg can read and write with the video chip. It asks ffmpeg, not the name of the machine."""
    try: said = [sh(['ffmpeg', '-hide_banner', x]).split() for x in ('-hwaccels', '-encoders')]
    except (OSError, RuntimeError): return False
    return all(w in s for w, s in zip(('videotoolbox', 'h264_videotoolbox'), said))


def in_graph(path):
    """A path as a value inside a filter graph: ffmpeg reads it two times, so its special signs get a backslash two times. Pure."""
    for signs in ("\\':", "\\'[],;"): path = ''.join('\\' + c if c in signs else c for c in path)
    return path


# ----- the pictures of the film that are really there

HOLE_MAX = 2.0           # seconds. A hole in the film up to this long shows the picture before it; a longer one stops the cut
DRIFT_MAX = 0.06         # seconds that the picture may run away from the sound. The clock of a phone is not exact: 0.013 to 0.027 s in 30 s (25 December 2026)
CLOCK = 'the clock of the film'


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
        if abs(t[k] - t[0] - k) > DRIFT_MAX * fps: return f'{CLOCK} is {abs(t[k] - t[0] - k) / fps:.3f} s off at {times[k]:.2f} s'
    return ''


def holes(times, n, fps):
    """Where a stretch of `n` pictures has none in the film: [from, to] in seconds from its start, longer than two steps. Pure."""
    end = n / fps; t = [0.0] + [x for x in times if 0 <= x < end] + [end]
    return [[round(a, 3), round(b, 3)] for a, b in zip(t, t[1:]) if (b - a) * fps > 2.5]


def clean_graph(info, width, chip=False):
    """(what stands before the split into the clean piece and the working copy, the split, the words behind the `scale` of the working copy), for pictures of the film that become a clean piece at
    most `width` wide, in bt709. The curve of an HDR film (TONE) ends there; the pictures of another film are turned into it once, in the same place in which ffmpeg 9.1 did it unasked: with the first
    change of size or of the kind of pixels, and when nothing changes before the split, in each of the two files by itself. Pure."""
    tone = TONE.get(info['trc'], 'format=yuv420p'); to = '' if info['trc'] in TONE else TO709
    if info['w'] > width: return f'scale={width}:-2:flags=lanczos{to},{tone}', 'split=2[a][b]', to
    if not to: return tone, 'split=2[a][b]', to
    if chip or info.get('pix', 'yuv420p') != 'yuv420p': return f'scale=flags=bicubic{to},{tone}', 'split=2[a][b]', to       # the video chip gives nv12
    return tone, f'split=2[c][b];[c]scale=flags=bicubic{to}[a]', to


def cut_command(video, start, end, n, info, big, prox, seen, chip=False, fill=False):
    """The ffmpeg command of one stretch: `n` pictures of the film from `start`, as the clean piece `big` and the 1080p piece `prox`. Both are bt709, and the graph itself turns the colours into it
    (`clean_graph`: the curve of an HDR film, or TO709): C709 behind it gives the files their names only, and no version of ffmpeg has to guess from these names that it must turn something. The file
    `seen` gets the film's time of each picture that was read (`seen_times`). chip: the video chip reads the film and writes the files, and
    stops at the first error (-xerror); the size and the colours come from the same filters as in software. fill: the pictures go to their
    own time, and where the film has none the picture before stays; in software no share of errors stops it then."""
    look, split, to = clean_graph(info, CLEAN_W, chip); r = Fraction(info['rate']); halve = r > 40; r2 = r / 2 if halve else r; half = half_rate(info)
    every = "*not(mod(n,2))" if half else ''; rate = f'{r2.numerator}/{r2.denominator}' if half else info['rate']
    if chip: read = ['-xerror', '-hwaccel', 'videotoolbox', '-threads', '0']; enc = lambda q, sw: ['-c:v', 'h264_videotoolbox', '-q:v', str(q)]
    else: read = [*(['-max_error_rate', '1'] if fill else []), '-threads', '0']; enc = lambda q, sw: ['-c:v', 'libx264', '-preset', 'fast', '-crf', str(sw)]
    small = f'scale=1920:-2:flags=lanczos{to},'; second = "select='not(mod(n,2))'," if halve and not half else ''; small = second + small if chip else small + second     # first the choice, then the work
    times = f'metadata=mode=add:key=k:value=1,metadata=mode=print:file={in_graph(seen)},'
    first = f'STARTPTS*TB*({info["rate"]})'      # the first picture, in steps after the start: its part of a step is only where the start fell between two pictures
    if fill: times += f"setpts='PTS-({first}-gte({first},1.5)*floor({first}))/({info['rate']})/TB',fps=fps={info['rate']}:start_time=0,"
    graph = f"[0:v]{times}select='lt(n,{n}){every}',setpts=N/({rate})/TB,{look},{split};[b]{small}setpts=N/({r2.numerator}/{r2.denominator})/TB[p]"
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
    there is one; when the chip cannot (another kind of film, a damaged place), software does. A turned film goes to software. A long stretch, where
    the clock of the phone is too far off the sound, is cut again by the same way with each picture at its own time.
    Pictures or sound that the film has lost do not shorten the stretch (`cut_command` fill, `cut_sound`), or the two would part.
    info["half"]: the 4K piece at half the rate too."""
    import time
    a = time.time(); n = even_frames(start, end, info['fps']); half = half_rate(info); halve = Fraction(info['rate']) > 40
    want = (n // 2 if half else n, n // 2 if halve else n); say = lambda text: print(f'stretch {i}: {text}', flush=True)
    chip = chip_asked(os.environ.get('CLEAN_CHIP')) and not info.get('turned') and has_chip()
    with tempfile.TemporaryDirectory(prefix='stretch-') as tmp:
        big, prox, seen = f'{tmp}/p4k.mp4', f'{tmp}/pp.mp4', f'{tmp}/seen.txt'
        def cut(chip, fill):
            sh(cut_command(video, start, end, n, info, big, prox, seen, chip, fill)); t = seen_times(seen); gaps = holes(t, n, info['fps']) if fill else []
            for x, y in gaps:
                if y - x > HOLE_MAX: raise RuntimeError(f'stretch {i}: the film gives no pictures from {start + x:.2f} to {start + y:.2f} s (a damaged place, or its end). One picture cannot stay for {y - x:.1f} s: choose a stretch without this place')
            got = frames_of(big), frames_of(prox); why = '' if fill else out_of_step(t, n, info['fps'])
            if got != want: raise RuntimeError(f'stretch {i}: {got[0]} pictures and {got[1]} in the working copy, {want[0]} and {want[1]} wanted')
            if why: raise RuntimeError(f'the pictures are not one after the other: {why}')
            return gaps
        who = lambda chip: 'the video chip' if chip else 'software'; ways = [(chip, False), (False, True)]
        while True:
            chip, fill = ways.pop(0)
            try: gaps = cut(chip, fill); break
            except (RuntimeError, ValueError) as e:
                if chip and not fill and CLOCK in str(e): ways.insert(0, (True, True))
                if not ways: raise
                say(f'{who(chip)} did not do it, {who(ways[0][0])} puts each picture at its own time now: {str(e)[-300:]}')
        for x, y in gaps: say(f'the film gives no pictures from {start + x:.2f} to {start + y:.2f} s: the one before stays for {y - x:.2f} s')
        lost = cut_sound(video, start, n / info['fps'], f'{tmp}/a.wav')
        if lost: say(f'the film has lost {lost} s of sound here: silence takes its place')
        d = f'{W}/parts'; os.makedirs(d, exist_ok=True)
        for src, name in ((big, f'v4k-{i:02d}.mp4'), (prox, f'vp-{i:02d}.mp4'), (f'{tmp}/a.wav', f'a-{i:02d}.wav')): sh(['cp', src, f'{d}/{name}'])
    how = 'chip' if chip else 'software'; took = round(time.time() - a, 1); say(f'{want[0]} pictures by {who(chip)} in {took} s')
    return {'i': i, 'frames': want[0], 'by': how, 'seconds': took, **({'holes': gaps} if gaps else {}), **({'silence': lost} if lost else {})}


def colours(W, trc):
    """The colours of each clip, measured (reel_colour.py), for the drawing. Without numpy or opencv the house tone stays."""
    try: import reel_colour
    except ImportError as e: print(f'colours: not measured, the house tone stays: {e}', flush=True); return
    reel_colour.measure(W, trc)


def join(W, stretches, info, parts, stills=True, look=True):
    """The pieces into clean4k.mp4 and proxy.mp4 with the sound, 3 frames a second, and stretches.json (as the job's
    join_clean), film.json: where each clip sits in the film, and look.json: its colours (reel_colour.py). stills=False: without the 3 frames a second
    (local_reel.py, when nothing reads them). look=False: without the colours (the folder of some clips only: the colours need all of them)."""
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
    json.dump({'stretches': [[round(edges[i] / fps, 3), round(edges[i + 1] / fps, 3)] for i in range(n)], 'joins_raw': edges[1:-1], 'flashes_raw': [], 'fps': fps, 'real': clean_real(info),
               'scale': clip_scale(info), **({'half': True} if half_rate(info) else {})}, open(f'{M}/stretches.json', 'w'))
    film = [[round(s, 3), round(s + p['frames'] / fps, 3)] for (s, _), p in zip(stretches, parts)]
    json.dump({'clips': film}, open(f'{W}/film.json', 'w'))
    if look: colours(W, info['trc'])
    return {'clean4k': round(d4, 2), 'proxy': round(dp, 2), 'frames3': k, 'film': film}
