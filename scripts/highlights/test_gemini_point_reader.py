"""Unit checks for scripts/highlights/gemini_point_reader.py."""
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gemini_point_reader as gpr

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


class _FakeResp:
    def __init__(self, obj):
        self._raw = json.dumps(obj).encode('utf-8')
    def read(self): return self._raw
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _gemini_ok_resp(answer_dict, in_tok=20000, out_tok=90, thoughts=700):
    return {
        'candidates': [{'content': {'parts': [
            {'text': 'internal thinking...', 'thought': True},
            {'text': json.dumps(answer_dict)},
        ]}}],
        'usageMetadata': {
            'promptTokenCount': in_tok,
            'candidatesTokenCount': out_tok,
            'thoughtsTokenCount': thoughts,
            'totalTokenCount': in_tok + out_tok + thoughts,
        },
    }


# 1. Pure side-to-team mapping and point_end.decide scoring.
ok(gpr.map_side_to_team('near', near_pair='A') == 'A' and gpr.map_side_to_team('far', near_pair='A') == 'B', 'side map A wrong')
ok(gpr.map_side_to_team('near', near_pair='B') == 'B' and gpr.map_side_to_team('far', near_pair='B') == 'A', 'side map B wrong')

sc_win = gpr.score_model_answer({'last': 'near', 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'double bounce'}, near_pair='A')
ok(sc_win['winner'] == 'A' and sc_win['confidence'] == 0.78, f'calibrated Gemini high confidence wrong: {sc_win}')

sc_net = gpr.score_model_answer({'last': 'near', 'touch': 'net', 'returned': None, 'sure': 'medium', 'why': 'into net'}, near_pair='A')
ok(sc_net['winner'] == 'B' and sc_net['first_touch'] == 'net' and sc_net['confidence'] == 0.72, f'net fault should award other team B: {sc_net}')

sc_low = gpr.score_model_answer({'last': 'near', 'touch': 'net', 'returned': None, 'sure': 'low', 'why': 'too blurry'}, near_pair='A')
ok(sc_low['call'] == 'unsure' and sc_low['winner'] is None, f'low confidence must abstain as unsure: {sc_low}')

# 2. Request body enforces maxOutputTokens >= 12288, thinkingConfig.thinkingBudget == 4096, videoMetadata.fps == 10.0, MEDIA_RESOLUTION_HIGH.
seen_bodies = []

def _ok_open(req, timeout=180):
    seen_bodies.append(json.loads(req.data.decode('utf-8')))
    return _FakeResp(_gemini_ok_resp({'last': 'far', 'touch': 'wall_direct', 'returned': None, 'sure': 'high', 'why': 'hit back glass'}))

res = gpr.read_point_end_gemini(
    clip_b64='AAAA',
    overview_b64='BBBB',
    user_text='Point 1',
    sys_prompt='Referee',
    near_pair='A',
    api_key='test-key',
    max_output_tokens=1024,  # must be clamped up to >= 12288
    urlopen_fn=_ok_open,
)
ok(res['ok'] is True and res['winner'] == 'A' and res['cost_usd'] > 0, f'gemini read failed: {res}')
req_body = seen_bodies[0]
ok(req_body['generationConfig']['maxOutputTokens'] == 12288, f'maxOutputTokens floor not enforced: {req_body["generationConfig"]}')
ok(req_body['generationConfig']['thinkingConfig'] == {'thinkingBudget': 4096}, f'thinkingBudget missing: {req_body["generationConfig"]}')
ok(req_body['generationConfig']['mediaResolution'] == 'MEDIA_RESOLUTION_HIGH', 'mediaResolution missing')
vid_parts = [p for p in req_body['contents'][0]['parts'] if 'videoMetadata' in p]
ok(len(vid_parts) == 1 and vid_parts[0]['videoMetadata']['fps'] == 10.0, f'videoMetadata.fps wrong: {vid_parts}')

# 3. Transient HTTP 503 retries and succeeds.
calls = []
sleeps = []

def _flaky_503(req, timeout=180):
    calls.append(1)
    if len(calls) < 2:
        raise urllib.error.HTTPError(req.full_url, 503, 'Service Unavailable', {}, None)
    return _FakeResp(_gemini_ok_resp({'last': 'near', 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'clean winner'}))

r503 = gpr.read_point_end_gemini('AAAA', None, 'Pt', 'Sys', api_key='k', urlopen_fn=_flaky_503, sleep_fn=sleeps.append, delays=(1, 2))
ok(r503['ok'] is True and r503['winner'] == 'A' and len(calls) == 2 and sleeps == [1], f'503 retry wrong: {r503}, {calls}, {sleeps}')

# 4. HTTP 429 daily quota HARD-STOPS immediately with ZERO retries and stops batch cleanly.
calls.clear()
sleeps.clear()

def _429_open(req, timeout=180):
    calls.append(1)
    raise urllib.error.HTTPError(req.full_url, 429, 'Too Many Requests', {}, None)

batch_items = [
    {'n': 1, 'serve_t': 10.0, 'clip_b64': 'A', 'user_text': 'P1', 'near_pair': 'A'},
    {'n': 2, 'serve_t': 25.0, 'clip_b64': 'B', 'user_text': 'P2', 'near_pair': 'A'},
]
b429 = gpr.read_points_batch(batch_items, 'Sys', api_key='k', budget_usd=1.0, urlopen_fn=_429_open, sleep_fn=sleeps.append)
ok(b429['stopped_reason'] == 'quota_exhausted' and b429['evaluated'] == 1 and len(calls) == 1 and sleeps == [], f'429 must hard-stop with 0 retries: {b429}, {calls}, {sleeps}')

# 5. Budget cap stops batch before exceeding budget_usd.
b_cap = gpr.read_points_batch(batch_items, 'Sys', api_key='k', budget_usd=0.005, urlopen_fn=_ok_open)
ok(b_cap['stopped_reason'] == 'budget_cap' and b_cap['evaluated'] == 1, f'budget cap should stop after 1 point (~$0.008): {b_cap}')

# 6. Incremental JSONL checkpointing + to_escalate_row adapter + merge_escalations override over higher-conf pass-1 guess.
import tempfile, escalate
with tempfile.TemporaryDirectory() as td:
    ckpt = os.path.join(td, 'gemini-ckpt.jsonl')
    seen_ns = []
    b_ck = gpr.read_points_batch(batch_items, 'Sys', api_key='k', budget_usd=1.0, urlopen_fn=_ok_open,
                                 checkpoint_path=ckpt, on_row=lambda r: seen_ns.append(r['n']))
    loaded = gpr.load_checkpoint(ckpt)
    ok(b_ck['evaluated'] == 2 and seen_ns == [1, 2] and len(loaded) == 2, (b_ck, seen_ns, loaded))
    esc_row = gpr.to_escalate_row({'serve_t': 10.0, 'dead_t': 22.0}, loaded[0])
    ok(esc_row['winner'] == 0 and esc_row['provider'] == 'gemini' and esc_row['confidence'] == 0.78 and esc_row['failures'] is None, esc_row)
    esc_med = gpr.to_escalate_row({'serve_t': 10.0, 'dead_t': 22.0}, {'winner': 'A', 'confidence': 0.72, 'cost_usd': 0.02, 'model': 'gemini-4-hydrogen'})
    m_ov = escalate.merge_escalations([{'serve_t': 10.0, 'winner': 'B', 'confidence': 0.88}], [esc_med])
    ok(m_ov['applied'] == 1 and m_ov['points'][0]['winner'] == 0 and m_ov['points'][0]['escalated'] is True, m_ov)
    esc_unsure = gpr.to_escalate_row({'serve_t': 25.0, 'dead_t': 35.0}, {'winner': None, 'confidence': 0.0, 'cost_usd': 0.01, 'error': 'HTTP 429'})
    ok(esc_unsure['winner'] is None and esc_unsure['confidence'] is None and esc_unsure['failures'][0]['error'] == 'HTTP 429', esc_unsure)

# 7. point_reader BRIEF explicitly defines high, medium, and low, forbids body-language-only medium/high calls, and supports no_play.
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'point_reader.py'), encoding='utf-8') as fh:
    pr_src = fh.read()
ok('- "high":' in pr_src and '- "medium":' in pr_src and '- "low":' in pr_src, 'point_reader BRIEF must define high/medium/low')
ok('Never set "medium" or "high" from body language alone' in pr_src, 'point_reader BRIEF must forbid body-language-only medium/high')
ok("'no_play'" in pr_src and "'none'" in pr_src, 'point_reader TOOLS must expose touch=no_play and last=none')

# 8. Structured no_play flows cleanly through score_model_answer -> to_escalate_row without ever inventing a winner.
sc_np = gpr.score_model_answer({'last': 'none', 'touch': 'no_play', 'returned': None, 'sure': 'high', 'why': 'empty court'}, near_pair='A')
ok(sc_np['no_play'] is True and sc_np['winner'] is None and sc_np['first_touch'] == 'no_play' and sc_np['call'] == 'unsure', sc_np)
sc_np_low = gpr.score_model_answer({'last': 'none', 'touch': 'no_play', 'returned': None, 'sure': 'low', 'why': 'unclear'}, near_pair='A')
ok(sc_np_low['no_play'] is False and sc_np_low['winner'] is None, sc_np_low)
er_np = gpr.to_escalate_row({'serve_t': 3840.4, 'dead_t': 3848.0}, sc_np)
ok(er_np['no_play'] is True and er_np['winner'] is None and er_np['first_touch'] == 'no_play', er_np)

print(f'ok {checks} checks')


