"""Listen for spoken scores before each point with a strong recogniser, two times: with a hint of score words and without.
usage: hear_calls2.py <audio.raw (mono f32le 48 kHz)> <audio.json> <out.json> [model=large-v3-turbo] [seconds before=12]
A hint makes the recogniser better at the words, and also more ready to invent them in noise. So a call counts only when
both passes give score words for the same window."""
import sys, os, json, re, math, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_calls

raw, af, out = sys.argv[1:4]
size = sys.argv[4] if len(sys.argv) > 4 else 'large-v3-turbo'
before = float(sys.argv[5]) if len(sys.argv) > 5 else 12.0
A = json.load(open(af)); SR = 48000; mm = np.memmap(raw, np.float32, 'r')
HINT = 'Score? Fifteen love. Thirty fifteen. Fifteen forty. Forty thirty. Thirty all. Deuce. Advantage. Five five. Four three. Love four.'
NUM = r'(love|zero|fifteen|thirty|forty|deuce|advantage|\ball\b|score|one|two|three|four|five|six|seven|\d+)'
PAIR = re.compile(NUM + r'[\s,\-–:]+' + NUM, re.I)

BACKEND = None
_fw_model = None
_mlx_mod = None
_mlx_repo = os.environ.get('MLX_WHISPER_MODEL') or f'mlx-community/whisper-{size}'
try:
    from faster_whisper import WhisperModel
    _fw_model = WhisperModel(size, device='cpu', compute_type='int8', cpu_threads=4)
    BACKEND = 'faster_whisper'
except ImportError:
    import mlx_whisper as _mlx_mod
    BACKEND = 'mlx_whisper'


def _transcribe(x, a, hint):
    if BACKEND == 'faster_whisper':
        segs, _ = _fw_model.transcribe(
            x, language='en', beam_size=5, condition_on_previous_text=False,
            vad_filter=True, initial_prompt=hint, no_speech_threshold=0.6,
        )
        return [(round(a + s.start, 1), s.text.strip(), round(float(np.exp(s.avg_logprob)), 2), round(s.no_speech_prob, 2)) for s in segs]
    # Apple Silicon mlx_whisper path with conservative RMS gate so pure background noise does not trigger hallucination loops.
    if float(np.sqrt(np.mean(x ** 2))) < 0.008:
        return []
    r = _mlx_mod.transcribe(
        x, path_or_hf_repo=_mlx_repo, language='en', condition_on_previous_text=False,
        initial_prompt=hint, no_speech_threshold=0.6,
    )
    out_segs = []
    for s in (r.get('segments') or []):
        prob = round(float(math.exp(float(s.get('avg_logprob', -1.0)))), 2)
        nsp = round(float(s.get('no_speech_prob', 0.0)), 2)
        out_segs.append((round(a + float(s.get('start', 0.0)), 1), str(s.get('text', '')).strip(), prob, nsp))
    return out_segs


res = []
pts_in = A.get('points') or []
for i, p in enumerate(pts_in):
    st = float(p.get('serve_t') if p.get('serve_t') is not None else p['firstHit'])
    prev_dead = None
    if i > 0:
        prev = pts_in[i - 1]
        prev_dead = prev.get('dead_t') if prev.get('dead_t') is not None else prev.get('lastHit')
    a, b = score_calls.call_window_for_point(prev_dead, st, min_before=before)
    x = np.array(mm[int(a * SR):int(b * SR)])[::3].astype(np.float32)
    if len(x) == 0:
        continue
    # Cap normalization gain (<= 10x) so silent pauses are never amplified into full-scale noise loops.
    p997 = float(np.percentile(np.abs(x), 99.7))
    gain = min(10.0, 0.6 / max(p997, 1e-6))
    x = np.clip(x * gain, -1.0, 1.0)
    row = {'point': i, 't': st, 'win': [a, b], 'backend': BACKEND}
    for name, hint in (('plain', None), ('hint', HINT)):
        row[name] = _transcribe(x, a, hint)
    tp = score_calls.normalize_score_homophones(score_calls._join_pass_text(row['plain']))
    th = score_calls._join_pass_text(row['hint'])
    row['call'] = bool(PAIR.search(tp)) and bool(PAIR.search(th))
    res.append(row)
    print(f"{i:3d} {int(st // 60)}:{st % 60:04.1f} {'CALL ' if row['call'] else '     '}plain: {tp[:70]!r}  hint: {th[:70]!r}", flush=True)
    json.dump(res, open(out, 'w'))
print('points', len(res), 'calls in both passes', sum(1 for r in res if r['call']), 'backend', BACKEND)
