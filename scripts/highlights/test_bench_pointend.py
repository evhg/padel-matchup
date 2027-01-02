"""Unit tests for Step 33 Part 2 point-end benchmark helpers (scripts/highlights/bench_pointend_helpers.py)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_pointend_helpers as bh

checks = 0


def ok(cond, msg=''):
    global checks
    assert cond, msg
    checks += 1


# 1. parse_json handles plain JSON, markdown code fences, prose preamble, and rejects garbage.
ok(bh.parse_json('{"last":"near","touch":"net"}') == {'last': 'near', 'touch': 'net'}, 'plain json')
ok(bh.parse_json('```json\n{"last":"far","sure":"high"}\n```') == {'last': 'far', 'sure': 'high'}, 'fenced json')
ok(bh.parse_json('Here is my answer:\n{"last":"near","touch":"floor_in","returned":false}')['returned'] is False, 'preamble json')
ok(bh.parse_json('[1, 2, 3]') is None, 'array rejected')
ok(bh.parse_json('not json at all') is None, 'garbage rejected')
ok(bh.parse_json('') is None, 'empty rejected')

# 2. clip_window clamps start to serve_t - 0.5 and bounds duration cleanly.
s, d = bh.clip_window(serve_t=10.0, dead_t=20.0, pre=4.0, post=3.0)
ok((s, d) == (16.0, 7.0), f'normal window: {(s, d)}')
s, d = bh.clip_window(serve_t=10.0, dead_t=11.0, pre=4.0, post=3.0)
ok((s, d) == (9.5, 4.5), f'clamped to serve_t - 0.5: {(s, d)}')
s, d = bh.clip_window(serve_t=0.2, dead_t=0.5, pre=4.0, post=3.0)
ok(s == 0.0 and d >= 1.5, f'clamped at zero: {(s, d)}')
s, d = bh.clip_window(serve_t=10.0, dead_t=20.0, pre=6.0, post=6.0, max_dur=9.0)
ok(d == 9.0, f'max_dur cap: {d}')

# 3. crop_clip_cmd enforces Standing Order 12: unshrunk 4K crop ONLY, zero scale filter, audio kept.
cmd = bh.crop_clip_cmd('/vol/v.mp4', 16.0, 7.0, bh.CROP_4K, '/tmp/out.mp4')
vf = cmd[cmd.index('-vf') + 1]
ok(vf == 'crop=1280:720:1280:640', f'exact 4K crop: {vf}')
ok('scale' not in vf, 'no scale filter allowed')
ok('-r' not in cmd, 'keeps native 59.94/60 fps without resampling')
ok('0:a:0?' in cmd and 'aac' in cmd, 'keeps original audio track')

try:
    bh.crop_clip_cmd('/vol/v.mp4', 0, 5, {'x': -1, 'y': 0, 'w': 100, 'h': 100}, '/tmp/bad.mp4')
    ok(False, 'negative crop must raise')
except ValueError:
    ok(True, 'negative crop rejected')

# 4. gemini_request_body sets explicit videoMetadata.fps and MEDIA_RESOLUTION_HIGH and keeps default temperature.
body = bh.gemini_request_body('sys', 'user prompt', 'OV_B64', 'MP4_B64', fps=10.0)
ok(body['systemInstruction']['parts'][0]['text'] == 'sys', 'system instruction')
parts = body['contents'][0]['parts']
ok(len(parts) == 3, f'3 parts (text + overview + mp4): {len(parts)}')
ok(parts[1]['inlineData']['mimeType'] == 'image/jpeg' and parts[1]['inlineData']['data'] == 'OV_B64', 'overview jpeg')
ok(parts[2]['inlineData']['mimeType'] == 'video/mp4' and parts[2]['inlineData']['data'] == 'MP4_B64', 'video mp4')
ok(parts[2]['videoMetadata'] == {'fps': 10.0}, 'explicit video fps so Gemini does not default to 1 fps')
gc = body['generationConfig']
ok(gc['responseMimeType'] == 'application/json', 'json response mime type')
ok(gc['mediaResolution'] == 'MEDIA_RESOLUTION_HIGH', 'high media resolution')
ok('temperature' not in gc, 'keeps default temperature for Gemini 3.x/4')

# 5. gemini_extract_text skips thought parts and keeps answer text.
resp = {
    'candidates': [{'content': {'parts': [
        {'thought': True, 'text': 'internal reasoning {"last":"far"}'},
        {'text': '{"last":"near","touch":"net","returned":null,"last_hit_t":18.2,"sure":"high","why":"net"}'},
    ]}}],
    'usageMetadata': {'promptTokenCount': 20000, 'candidatesTokenCount': 120, 'thoughtsTokenCount': 400, 'totalTokenCount': 20520},
}
txt = bh.gemini_extract_text(resp)
ok(bh.parse_json(txt)['last'] == 'near', f'skipped thought part: {txt}')
u = bh.gemini_usage(resp)
ok(u == {'in': 20000, 'out': 120, 'thoughts': 400, 'total': 20520}, f'usage: {u}')
c = bh.gemini_cost_usd('gemini-3.8-flash', u)
ok(abs(c - ((20000 * 0.30 + 520 * 2.50) / 1_000_000.0)) < 1e-6, f'gemini cost: {c}')

# 6. l4_cost_usd and volume_result_path.
ok(bh.l4_cost_usd(360.0) == 0.08, f'6 min on L4 = $0.08: {bh.l4_cost_usd(360.0)}')
ok(bh.volume_result_path('gemini-3.8-flash') == '/vol/test/pointend/step33-gemini38flash.json', 'vol path gemini')
ok(bh.volume_result_path('qwen3-vl-8b') == '/vol/test/pointend/step33-qwen3vl8b.json', 'vol path qwen3-vl-8b')

# 7. summarize skips non-points and computes % of decided accurately.
truth = {
    1: {'is_point': True, 'winner': 'A'},
    2: {'is_point': True, 'winner': 'B'},
    3: {'is_point': True, 'winner': 'A'},
    4: {'is_point': False, 'winner': None},
}
rows = [
    {'n': 1, 'call': 'A', 'cost': 0.01, 'secs': 5.0, 'answer': {'last': 'near'}, 'error': None},
    {'n': 2, 'call': 'A', 'cost': 0.01, 'secs': 7.0, 'answer': {'last': 'near'}, 'error': None},
    {'n': 3, 'call': 'unsure', 'cost': 0.01, 'secs': 6.0, 'answer': None, 'error': 'HTTP 503'},
    {'n': 4, 'call': 'B', 'cost': 0.01, 'secs': 4.0, 'answer': {'last': 'far'}, 'error': None},
]
s_out = bh.summarize(rows, truth)
ok(s_out['evaluated'] == 4 and s_out['scored_points'] == 3, f'counts: {s_out}')
ok(s_out['right'] == 1 and s_out['wrong'] == 1 and s_out['not_sure'] == 1 and s_out['errors'] == 1, f'outcomes: {s_out}')
ok(s_out['pct_decided'] == 50.0, f'pct_decided: {s_out}')
ok(s_out['median_secs'] == 5.5 and s_out['total_cost'] == 0.04 and s_out['cost_per_point'] == 0.01, f'metrics: {s_out}')

# 8. Modal runner parses cleanly as valid Python syntax and exposes every supported model.
modal_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal', 'bench_pointend.py')).read()
compile(modal_src, 'modal/bench_pointend.py', 'exec')
ok('max_pixels=2560 * 1440' in modal_src, 'Qwen3-VL preserves 4K crop pixels')
ok('kicksmash-hf-cache' in modal_src, 'HF weights cached outside kicksmash-matches volume')
ok('max_containers=1' in modal_src, 'single warm L4 container cap')
ok(bh.SUPPORTED_MODELS == (*bh.GEMINI_MODELS, 'qwen3-vl-8b'), f'unexpected supported models: {bh.SUPPORTED_MODELS}')
ok('anthropic-secret' not in modal_src and 'eval_sonnet' not in modal_src, 'no anthropic road in bench_pointend')

print(f'ok {checks} checks')
