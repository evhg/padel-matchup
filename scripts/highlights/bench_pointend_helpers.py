"""Pure helpers for Step 33 Part 2 point-end benchmarks (Gemini 4K 60 fps clips + Qwen3-VL-8B + Roteo).

Kept Modal-free and Torch-free so unit tests and CI verify the 4K crop command, Gemini video payload
(with explicit videoMetadata.fps and MEDIA_RESOLUTION_HIGH), token/cost accounting, JSON extraction,
and accuracy summary without needing GPU libraries locally.
"""
import json, re, statistics

T0 = 3615.0
VIDEO = '/vol/test/pointend/set3-clean4k.mp4'
TRUTH = '/vol/test/pointend/truth-44.json'
KEY = '/vol/test/pointend/key-44.json'

# Unshrunk 4K real-pixel crop covering far court, net, and upper near court of match2 (3840x2160).
CROP_4K = {'x': 1280, 'y': 640, 'w': 1280, 'h': 720}
# Full-court unshrunk 4K crop (2560x1440): covers far glass through near baseline at the same per-frame Gemini cost
# (proven in Step AH12a on unseen IMG_7788.MOV, recovering 3/10 near-court unsure points with zero extra API spend).
WIDE_CROP_4K = {'x': 640, 'y': 720, 'w': 2560, 'h': 1440}


def court_crop_4k(court=None, frame_w=3840, frame_h=2160, w=2560, h=1440):
    """Compute an unshrunk 4K crop (`w x h`, even coords) centered on `court.json` from far glass to near baseline. Pure."""
    fw, fh = int(frame_w), int(frame_h)
    cw = min(int(w), fw) & ~1
    ch = min(int(h), fh) & ~1
    cx = fw // 2
    y_top = fh - ch  # default 720 on 4K -> covers y=720..2160 (far glass to near baseline)
    if isinstance(court, dict):
        # Support explicit centre_x/net_y or homography/lines metadata if present.
        if court.get('cx') is not None:
            cx = int(round(float(court['cx'])))
        elif court.get('center_x') is not None:
            cx = int(round(float(court['center_x'])))
        if court.get('net_y') is not None:
            # Place net roughly 38% down from top of crop so both far back glass and near baseline fit.
            y_top = int(round(float(court['net_y']) - 0.38 * ch))
    x = max(0, min(fw - cw, int(round(cx - cw / 2.0)))) & ~1
    y = max(0, min(fh - ch, y_top)) & ~1
    return {'x': x, 'y': y, 'w': cw, 'h': ch}

GEMINI_MODELS = (
    'gemini-3.5-flash-lite',
    'gemini-3.8-flash',
    'gemini-4-hydrogen',
)
QWEN_VL_MODEL = 'Qwen/Qwen3-VL-8B-Instruct'
SUPPORTED_MODELS = ('qwen3.8-max', 'claude-sonnet-5-5', *GEMINI_MODELS, 'qwen3-vl-8b')

# Modal L4 GPU rate ($/hr) for wall-clock compute cost tracking during open-weights runs.
L4_USD_PER_HOUR = 0.80

# Conservative list-price estimates ($ per 1M tokens) for Gemini token-cost tracking; actual AI Studio
# billing uses credits and exact token counts are always logged beside the estimate.
GEMINI_PRICE_PER_M = {
    'gemini-3.5-flash-lite': {'in': 0.10, 'out': 0.40},
    'gemini-3.8-flash': {'in': 0.30, 'out': 2.50},
    'gemini-4-hydrogen': {'in': 0.50, 'out': 3.00},
}

JSON_SUFFIX = (
    '\nCall touch="net" ONLY when you clearly see the ball hit the net and rebound back into the hitter\'s half '
    'or visibly shake the net tape; if you do not clearly see a net rebound, do NOT guess "net" (set sure="low").'
    '\nIf NO real point is played in the clip (empty court, players walking/stretching between points, net handshake '
    'or chat, no rally), return last="none", touch="no_play", returned=null, sure="high" or "medium".'
    '\nReturn ONLY a single JSON object with keys: last ("near"|"far"|"none"|"unsure"), '
    'touch ("net"|"wall_direct"|"floor_out"|"floor_in"|"player"|"no_play"|"unsure"), '
    'returned (true|false|null), last_hit_t (number|null), sure ("low"|"medium"|"high"), why (string).'
)


def parse_json(text):
    """Extract the first valid JSON object from a model reply (handles markdown fences and preamble)."""
    if not text:
        return None
    s = text.strip()
    if s.startswith('```'):
        s = re.sub(r'^```(?:json)?\s*', '', s)
        s = re.sub(r'\s*```$', '', s)
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r'\{[\s\S]*\}', s)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def clip_window(serve_t, dead_t, pre=4.0, post=3.0, min_dur=1.5, max_dur=9.0):
    """Return (start, dur) in seconds around a point's end (last hit + ball landing + 3 s reactions)."""
    floor_t = max(0.0, float(serve_t) - 0.5)
    start = max(floor_t, float(dead_t) - float(pre))
    end = max(start + float(min_dur), float(dead_t) + float(post))
    dur = min(float(max_dur), end - start)
    return round(start, 3), round(dur, 3)


def crop_clip_cmd(video, start, dur, crop, out_path, crf=20):
    """Build an ffmpeg command cutting an UNSHRUNK 4K real-pixel crop at native 60 fps with audio intact.

    Never applies a `scale` filter (Standing Order 12: full 4K pixels are the minimum for ball/line calls).
    """
    x, y, w, h = int(crop['x']), int(crop['y']), int(crop['w']), int(crop['h'])
    if w <= 0 or h <= 0 or x < 0 or y < 0:
        raise ValueError(f'invalid crop: {crop}')
    return [
        'ffmpeg', '-v', 'error', '-nostdin', '-y',
        '-ss', f'{float(start):.3f}', '-t', f'{float(dur):.3f}',
        '-i', str(video),
        '-map', '0:v:0', '-map', '0:a:0?',
        '-vf', f'crop={w}:{h}:{x}:{y}',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(int(crf)), '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '128k',
        '-movflags', '+faststart',
        str(out_path),
    ]


def gemini_request_body(sys_prompt, user_text, overview_b64, clip_b64, fps=10.0,
                        media_resolution='MEDIA_RESOLUTION_HIGH', max_output_tokens=2048,
                        thinking_budget=None):
    """Build a Gemini generateContent JSON request carrying an unshrunk 4K cropped MP4 clip + overview sheet.

    Explicitly sets `videoMetadata.fps` (Gemini defaults to 1 FPS otherwise) and `MEDIA_RESOLUTION_HIGH`,
    keeping default temperature per Gemini 3.x/4 guidance. When `thinking_budget` is set, caps internal
    thinking tokens via `thinkingConfig.thinkingBudget` so JSON output is never truncated.
    """
    parts = [{'text': user_text}]
    if overview_b64:
        parts.append({'inlineData': {'mimeType': 'image/jpeg', 'data': overview_b64}})
    parts.append({
        'inlineData': {'mimeType': 'video/mp4', 'data': clip_b64},
        'videoMetadata': {'fps': float(fps)},
    })
    gen_cfg = {
        'responseMimeType': 'application/json',
        'mediaResolution': media_resolution,
        'maxOutputTokens': int(max_output_tokens),
    }
    if thinking_budget is not None and int(thinking_budget) > 0:
        gen_cfg['thinkingConfig'] = {'thinkingBudget': int(thinking_budget)}
    return {
        'systemInstruction': {'parts': [{'text': sys_prompt}]},
        'contents': [{'role': 'user', 'parts': parts}],
        'generationConfig': gen_cfg,
    }


def gemini_extract_text(resp):
    """Extract non-thought answer text from a Gemini generateContent response dict."""
    cands = resp.get('candidates') or []
    if not cands:
        return ''
    parts = ((cands[0].get('content') or {}).get('parts')) or []
    out = [p.get('text', '') for p in parts if not p.get('thought') and p.get('text')]
    return '\n'.join(out).strip()


def gemini_usage(resp):
    """Normalize token usage counts from a Gemini generateContent response."""
    u = resp.get('usageMetadata') or {}
    return {
        'in': int(u.get('promptTokenCount') or 0),
        'out': int(u.get('candidatesTokenCount') or 0),
        'thoughts': int(u.get('thoughtsTokenCount') or 0),
        'total': int(u.get('totalTokenCount') or 0),
    }


def gemini_cost_usd(model, usage):
    """Conservative USD estimate from Gemini token counts (0.0 if usage is empty)."""
    if not usage:
        return 0.0
    p = GEMINI_PRICE_PER_M.get(model, {'in': 0.50, 'out': 3.00})
    in_tok = int(usage.get('in') or 0)
    out_tok = int(usage.get('out') or 0) + int(usage.get('thoughts') or 0)
    return round((in_tok * p['in'] + out_tok * p['out']) / 1_000_000.0, 6)


def l4_cost_usd(secs, rate=L4_USD_PER_HOUR):
    """Estimated Modal L4 GPU compute cost in USD for `secs` of GPU wall-clock time."""
    return round(max(0.0, float(secs)) * float(rate) / 3600.0, 6)


def model_slug(model):
    """Filesystem-safe slug for saving benchmark JSON files on Modal volume."""
    return re.sub(r'[^a-z0-9]+', '', model.lower())


def volume_result_path(model):
    """Canonical path on kicksmash-matches volume for a Step 33 Part 2 benchmark JSON."""
    return f'/vol/test/pointend/step33-{model_slug(model)}.json'


def summarize(rows, truth):
    """Score rows against truth-44.json through point_end.decide outcomes."""
    right = wrong = not_sure = errors = 0
    for r in rows:
        t = truth[r['n']]
        if not t.get('is_point') or t.get('winner') is None:
            continue
        if r.get('error') and not r.get('answer'):
            errors += 1
        c = r.get('call')
        if c not in ('A', 'B'):
            not_sure += 1
        elif c == t['winner']:
            right += 1
        else:
            wrong += 1
    decided = right + wrong
    pct = round(100.0 * right / decided, 1) if decided else 0.0
    costs = [float(r.get('cost') or 0.0) for r in rows]
    secs = [float(r.get('secs') or 0.0) for r in rows]
    return {
        'evaluated': len(rows),
        'scored_points': right + wrong + not_sure,
        'right': right,
        'wrong': wrong,
        'not_sure': not_sure,
        'errors': errors,
        'pct_decided': pct,
        'median_secs': round(statistics.median(secs), 2) if secs else 0.0,
        'total_cost': round(sum(costs), 4),
        'cost_per_point': round(sum(costs) / len(rows), 5) if rows else 0.0,
    }
