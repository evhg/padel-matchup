"""The sound of a round title and of a replay: effects made from numbers, and the announcer's line.

    import round_sound as RS
    w = RS.whoosh(0.34); t = RS.thump(); i = RS.impact()           # mono float arrays at RS.SR (48 kHz)
    v = RS.announcer_line('Round one!', models_dir)                # Kokoro, the voice of the opening, peak 1
    RS.loudness(x)                                                 # BS.1770 loudness of a piece (LUFS, ungated)

The effects are the ones of the opening (versus.py): whoosh, thump and boom are read from versus.py itself, so the
round titles and the opening keep one sound. versus.py is a script that runs when it is imported (it reads its
arguments and renders), so this module takes only those function definitions out of its source (ast) and runs them
here; nothing of versus.py's own run happens. impact() is the opening's boom, shorter, with a soft end.

The announcer: Kokoro (Apache 2.0, commercial use permitted), voice am_onyx, the model's speed 1.04, the small hall and
the compressor that versus.py puts on a line. Nothing is slowed, stretched or pitched: the line plays at the rate it
was made at (resampled to 48 kHz only).

    python round_sound.py <models_dir> "Round one!" out.wav     # one line, to listen to
"""
import ast, os, subprocess, sys, tempfile
import numpy as np

SR = 48000
HERE = os.path.dirname(os.path.abspath(__file__))
HALL = 'aecho=0.8:0.6:70|140:0.22|0.12,acompressor=threshold=-18dB:ratio=4:makeup=4'      # versus.py, a line of VOICE_DIR
VOICE, VOICE_SPEED = 'am_onyx', 1.04
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
_NS = None


def versus_sound(seed=7):
    """The sound functions of versus.py (band, whoosh, thump, boom, riser, chord, kick), run in their own namespace."""
    global _NS
    if _NS is not None: return _NS
    from scipy.signal import butter, lfilter
    with open(os.path.join(HERE, 'versus.py')) as f: tree = ast.parse(f.read())
    want = {'band', 'whoosh', 'thump', 'boom', 'riser', 'chord', 'kick'}
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    missing = want - {n.name for n in fns}
    if missing: raise RuntimeError(f'versus.py has no {sorted(missing)}: the opening changed its sound code')
    ns = {'np': np, 'SR': SR, 'rng': np.random.default_rng(seed), 'butter': butter, 'lfilter': lfilter}
    exec(compile(ast.Module(body=fns, type_ignores=[]), os.path.join(HERE, 'versus.py'), 'exec'), ns)
    _NS = ns; return ns


def _soft_end(x, s=0.02):
    n = min(len(x), int(s * SR)); x = np.array(x, np.float64); x[len(x) - n:] *= np.linspace(1, 0, n); return x


def whoosh(d=0.34, up=True): return _soft_end(versus_sound()['whoosh'](d, up), 0.01)
def thump(d=0.34, f0=130, f1=48): return _soft_end(versus_sound()['thump'](d, f0, f1))
def impact(d=0.75):
    """The hit of a replay: the opening's boom, 0.75 s, with a soft end."""
    return _soft_end(versus_sound()['boom'](d), 0.06)


def kweight(x):
    """BS.1770 K-weighting at 48 kHz."""
    from scipy.signal import lfilter
    b1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]; a1 = [1.0, -1.69065929318241, 0.73248077421585]
    b2 = [1.0, -2.0, 1.0]; a2 = [1.0, -1.99004745483398, 0.99007225036621]
    return lfilter(b2, a2, lfilter(b1, a1, x, axis=0), axis=0)


def loudness(x):
    """Loudness of a piece in LUFS (BS.1770, no gate): mono counts as the same sound on two channels."""
    x = np.asarray(x, np.float64)
    if x.ndim == 1: x = np.stack([x, x], 1)
    y = kweight(x); return float(-0.691 + 10 * np.log10((y ** 2).mean(0).sum() + 1e-12))


def gain_to(x, lufs):
    """The gain (a factor) that brings x to this loudness."""
    return 10 ** ((lufs - loudness(x)) / 20)


_KOK = {}
def _kokoro(models_dir):
    """The Kokoro model of models_dir/kokoro/ (loaded once)."""
    if models_dir not in _KOK:
        from kokoro_onnx import Kokoro
        _KOK[models_dir] = Kokoro(f'{models_dir}/kokoro/kokoro-v1.0.onnx', f'{models_dir}/kokoro/voices-v1.0.bin')
    return _KOK[models_dir]


def announcer_line(text, models_dir, cache=None):
    """-> the line as a mono array at 48 kHz, peak 1. cache: a .wav path (made once, read after)."""
    import soundfile as sf
    if cache and os.path.exists(cache):
        v, sr = sf.read(cache, dtype='float64'); assert sr == SR; return v
    a, sr = _kokoro(models_dir).create(text, voice=VOICE, speed=VOICE_SPEED, lang='en-us')
    with tempfile.TemporaryDirectory() as td:
        sf.write(f'{td}/a.wav', a, sr)
        raw = subprocess.run([FFMPEG, '-v', 'error', '-nostdin', '-i', f'{td}/a.wav', '-af', f'aresample={SR},{HALL}', '-ac', '1', '-f', 'f32le', '-'],
                             capture_output=True, check=True).stdout
    v = np.frombuffer(raw, np.float32).astype(np.float64); v = v / (np.abs(v).max() + 1e-9)
    if cache: os.makedirs(os.path.dirname(cache) or '.', exist_ok=True); sf.write(cache, v, SR, subtype='FLOAT')
    return v


def audible_end(x, below_peak_db=50):
    """The time (s) of the last sample within below_peak_db of the peak: where a sound is over."""
    a = np.abs(np.asarray(x)); i = np.where(a > a.max() * 10 ** (-below_peak_db / 20))[0]
    return (i[-1] + 1) / SR if len(i) else 0.0


if __name__ == '__main__':
    import soundfile as sf
    md, text, out = sys.argv[1:4]; v = announcer_line(text, md); sf.write(out, v, SR); print(out, f'{len(v) / SR:.2f} s, over at {audible_end(v):.2f} s')
