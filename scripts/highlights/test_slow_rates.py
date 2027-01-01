"""A slow replay of films of several rates, through the job's own steps: a drawn film (a white bar that goes 300 pixels a second) -> film_clips.clean_stretch and join -> fastreel.no_slow_parts
-> render.py as the job calls it. In each picture of the replay: where is the bar, and does it move? What reel.json says ("real", "twice", or why there is none) must be what is drawn.
It needs numpy, scipy, opencv, pillow and ffmpeg; a Python without them leaves everything out and says so in its line.
usage: python3 test_slow_rates.py [name of a film ...]      (about 20 seconds)"""
import json, os, subprocess, sys, tempfile
try: import cv2, numpy as np, PIL, scipy.signal          # noqa: F401
except ImportError as e: print(f'ok 0 checks, WITHOUT {e.name}: the slow replays of drawn films were not checked'); sys.exit(0)
HL = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HL, f'{HL}/modal']
import test_budget, test_fonts          # noqa: F401
import film_clips, rehearse; fastreel = rehearse.job()      # fastreel.py with a stand-in for the package modal, which not every machine has (and "import modal" would then find the folder of that name)
os.environ['CLEAN_CHIP'] = '0'; n = [0]; X0, V, T0, T1 = 300, 300.0, 1.0, 2.6; STEP = V * 1001 / 60000      # what the bar goes from one picture of the replay to the next: 5 pixels of the film
FILMS = {'60': ('60000/1001', None), '30': ('30000/1001', None), '30 in 60': ('60/1', "select='lt(n,16)+not(mod(n,2))'"), '58 in 60': ('60/1', "select='not(eq(mod(n,30),7))'"), '50 in 60': ('60/1', "select='not(eq(mod(n,6),3))'")}
WANT = {'60': 'real', '30': 'twice', '30 in 60': 'twice', '58 in 60': 'the film has 58 pictures a second', '50 in 60': 'the film has 50 pictures a second'}


def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)


def film(path, clock, keep):
    """clock: 'n/d'. keep: which pictures of that clock the film really has."""
    a, b = map(int, clock.split('/')); back = cv2.GaussianBlur(cv2.resize(np.random.default_rng(1).integers(40, 150, (68, 120, 3), np.uint8), (1920, 1080), interpolation=cv2.INTER_CUBIC), (0, 0), 3)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '1920x1080', '-r', clock, '-i', '-', '-f', 'lavfi', '-t', '4.2', '-i', 'sine=440:r=48000', *(['-vf', keep, '-fps_mode', 'vfr', '-enc_time_base', '1/60000'] if keep else []),
                          '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12', '-threads', '2', '-pix_fmt', 'yuv420p', '-video_track_timescale', '60000', '-c:a', 'aac', path], stdin=subprocess.PIPE)
    for i in range(int(4.2 * a / b)): im = back.copy(); x = X0 + V * i * b / a; cv2.rectangle(im, (int(x * 16), 480 * 16), (int((x + 40) * 16), 600 * 16), (255, 255, 255), -1, shift=4); p.stdin.write(im.tobytes())
    p.stdin.close(); assert p.wait() == 0; return path


def bar(path):
    """Where the bar is in each picture of the replay, in pixels of the reel."""
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-threads', '2', '-i', path, '-vf', 'crop=1920:60:0:510,format=gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    k = np.clip(np.frombuffer(raw, np.uint8).reshape(-1, 60, 1920).mean(1).astype(float) - 175, 0, None); return (k * np.arange(1920)).sum(1) / np.maximum(k.sum(1), 1e-6)


with tempfile.TemporaryDirectory(prefix='rates-') as td:
    for name in sys.argv[1:] or FILMS:
        W = f'{td}/w'; M = f'{W}/match'; subprocess.run(['rm', '-rf', W], check=True); os.makedirs(M); video = film(f'{td}/film.mov', *FILMS[name]); info = film_clips.probe(video)
        film_clips.join(W, [(0.0, 4.0)], info, [film_clips.clean_stretch(video, 0, 0.0, 4.0, info, W)], stills=False, look=False)
        json.dump({'points': [{'id': 'c0', 'replay': {'who': 0, 't': 2.0, 'before': 2.0 - T0, 'after': T1 - 2.0}}]}, open(f'{M}/points.json', 'w'))
        fastreel.no_slow_parts(M); says = fastreel.replays_of(M).get('c0'); why = fastreel.no_replay_of(M).get('c0')
        if WANT[name] not in ('real', 'twice'): check(says is None and WANT[name] in why and 'replay' not in json.load(open(f'{M}/points.json'))['points'][0], f'{name}: no replay, and reel.json says why: {says} {why}'); continue
        check(says == {'pictures': WANT[name], 'on': 'player'} and why is None, f'{name}: {says} {why}')
        json.dump({'kind': 'replay', 't0': T0, 't1': T1, 'speed': 0.5, 'zoom': 1.0, 'badge': None}, open(f'{W}/seg.json', 'w')); log = f'{W}/ffmpeg.log'; real = subprocess.run(['which', 'ffmpeg'], capture_output=True, text=True).stdout.strip()
        os.makedirs(f'{W}/bin'); open(f'{W}/bin/ffmpeg', 'w').write(f'#!/bin/bash\necho "$*" >> "{log}"\nexec "{real}" "$@"\n'); os.chmod(f'{W}/bin/ffmpeg', 0o755)
        r = subprocess.run([sys.executable, f'{HL}/render.py', f'{W}/proxy.mp4', f'{W}/seg.json', f'{W}/out.mp4'], capture_output=True, text=True, env=dict(os.environ, HIRES=W, SCALE='1', SRMIX='0', CACHE=f'{W}/cache', COUNTER='0', REEL_THREADS='2', GRAD_ND='0', PATH=f"{W}/bin:{os.environ['PATH']}"))
        check(r.returncode == 0 and '4K piece clean4k.mp4' in r.stdout, f'{name}: drawn from the clean file: {r.stdout[-300:]} {r.stderr[-600:]}')
        check('minterpolate' not in open(log).read(), f'{name}: no picture is made up')
        x = bar(f'{W}/out.mp4'); check(abs(len(x) - (T1 - T0) * 60000 / 1001) <= 1.5, f'{name}: the replay has its pictures: {len(x)}'); hold = 2 if WANT[name] == 'twice' else 1
        if hold == 2: m = len(x) // 2 * 2; check(np.abs(x[1:m:2] - x[:m:2]).max() < 0.2 * STEP, f'{name}: each picture stands twice, from the first one on: {np.abs(x[1:m:2] - x[:m:2]).max():.2f}'); x = x[::2]
        step = np.diff(x); usual = float(np.median(step)); check(0.8 * STEP * hold < usual < 1.1 * STEP * hold, f'{name}: at half speed: {usual:.2f} pixels a picture')
        check((step < 0.4 * usual).sum() == 0 and (step > 1.6 * usual).sum() == 0, f'{name}: and no more than that stands still, and none jumps: {step.min():.2f} to {step.max():.2f}, usual {usual:.2f}')
        fit = np.polyfit(np.arange(len(x)), x, 1); check(np.abs(x - np.polyval(fit, np.arange(len(x)))).max() < 0.5 * usual, f'{name}: the bar goes on evenly: {np.abs(x - np.polyval(fit, np.arange(len(x)))).max():.2f}')
print('ok', n[0], 'checks')
