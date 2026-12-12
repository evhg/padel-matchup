"""Tests of serve_reader.py's rule for moving a clip's opening (apply_serves). Plain asserts, no model, no network.

usage: python3 scripts/highlights/test_serve_reader.py        (prints "ok" and the number of checks)

The times are those of the trial of 28 November 2026 on the film of 24 November: the reader found the serve of clip c5 at
209.3 (marked by eye at 209.29; the sound's opening was 199.94, 9 s of waiting) and of c6 at 266.05 (the sound's opening
233.5, 32 s of waiting).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_reader as sr

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


def pts():
    return [{'id': 'c5', 'start_t': 199.94, 'serve_t': 201.44, 'last_t': 227.84},
            None, {'file': 'versus-m2-wide.mp4'},
            {'id': 'c6', 'start_t': 233.5, 'serve_t': 235.0, 'last_t': 274.64},
            {'id': 'c7', 'start_t': 280.73, 'serve_t': 282.14, 'last_t': 303.26}]


WIN = {5: (197.43, 232.1), 6: (232.1, 280.68), 7: (280.68, 318.72)}

# a sure serve inside the clip moves the opening to 1.5 s before it
p = pts(); moved = sr.apply_serves(p, WIN, {'c5': {'serve_t': 209.3, 'confidence': 0.8}, 'c6': {'serve_t': 266.05, 'confidence': 0.7}})
check(moved == ['c5', 'c6'], f'moved {moved}')
check(p[0]['start_t'] == 207.8 and p[0]['serve_t'] == 209.3 and p[0]['serve_by'] == 'reader', p[0])
check(p[3]['start_t'] == 264.55, p[3])
check(p[4]['start_t'] == 280.73 and 'serve_by' not in p[4], 'a clip with no answer keeps its opening')

# no answer, an unsure answer, "no serve", or a serve too near the last shot or outside the clip: nothing moves
for ans, why in [({'serve_t': None, 'confidence': 0.9}, 'no serve in the clip'),
                 ({'serve_t': 209.3, 'confidence': 0.3}, 'unsure'),
                 ({'serve_t': 225.5, 'confidence': 0.9}, 'within 3 s of the last shot'),
                 ({'serve_t': 190.0, 'confidence': 0.9}, 'before the clip'),
                 ({}, 'the reader failed')]:
    p = pts(); check(sr.apply_serves(p, WIN, {'c5': ans}) == [] and p[0]['start_t'] == 199.94, why)

# the opening never goes before the clip's first frame
p = pts(); sr.apply_serves(p, WIN, {'c7': {'serve_t': 281.0, 'confidence': 0.9}})
check(p[4]['start_t'] == round(280.68 + 0.05, 2), p[4])

# the providers: Anthropic direct first when its key is set, then Roteo as fallback; none without keys (owner, 12 Dec 2026)
names = lambda env: [x['name'] for x in sr.providers(env)]
check(names({'ROTEO_API_KEY': 'k', 'ANTHROPIC_API_KEY': 'k'}) == ['anthropic', 'roteo'], 'Anthropic first, Roteo fallback')
check(names({'ANTHROPIC_API_KEY': 'k'}) == ['anthropic'], 'Anthropic alone')
check(names({'ROTEO_API_KEY': 'k'}) == ['roteo'], 'Roteo alone')
check(names({'ROTEO_API_KEY': ''}) == [], 'an empty key is no key')
check(sr.providers({'ROTEO_API_KEY': 'k'})[0]['base_url'] == 'https://media.roteo.ai', 'the Roteo address')

# a provider that fails hands the clip to the next; a provider that works but finds no serve does not
def fake(outcomes):
    calls = []
    def run(prov, *args):
        calls.append(prov['name']); res, err = outcomes[prov['name']]
        return {'result': res, 'sheets': 5, 'usage': {}, 'cost': 0.02, 'error': err}
    return run, calls
both = {'ROTEO_API_KEY': 'k', 'ANTHROPIC_API_KEY': 'k'}
keep = sr._read_with
try:
    sr._read_with, calls = fake({'anthropic': (None, 'APIStatusError: 429'), 'roteo': ({'serve_t': 209.3, 'confidence': 0.8}, None)})
    r = sr.read_clip('v.mp4', 197.4, 232.1, 227.8, env=both)
    check(calls == ['anthropic', 'roteo'] and r['provider'] == 'roteo', r)
    check(r['failures'] == [{'provider': 'anthropic', 'error': 'APIStatusError: 429'}] and r['cost'] == 0.04 and r['sheets'] == 10, r)
    sr._read_with, calls = fake({'anthropic': (None, None), 'roteo': ({'serve_t': 1.0, 'confidence': 1}, None)})
    r = sr.read_clip('v.mp4', 0, 10, 9, env=both)
    check(calls == ['anthropic'] and r['provider'] == 'anthropic' and r['result'] is None and r['failures'] == [], 'no serve found is an answer')
    sr._read_with, calls = fake({'anthropic': (None, 'APIConnectionError'), 'roteo': (None, 'APIConnectionError')})
    r = sr.read_clip('v.mp4', 0, 10, 9, env=both)
    check(r['result'] is None and r['provider'] is None and len(r['failures']) == 2, 'both down: the clip keeps its opening')
    check(sr.read_clip('v.mp4', 0, 10, 9, env={})['result'] is None, 'no key: no answer, no error')
finally:
    sr._read_with = keep

# Anthropic carries optional workspace header; Roteo carries its user agent and media.roteo.ai URL
an, ro = sr.providers({'ROTEO_API_KEY': 'k', 'ANTHROPIC_API_KEY': 'k'})
check(ro['headers'] == {'User-Agent': sr.ROTEO_USER_AGENT} and ro['max_body'] == sr.ROTEO_MAX_BODY and ro['retries'] == sr.ROTEO_RETRIES, ro)
# media.roteo.ai, never api.roteo.ai: api refuses a body over 4 MB (413). The roadmap said media from 30 November 2026
# and the code said api until 3 December 2026; this check keeps them the same.
check(ro['base_url'] == 'https://media.roteo.ai' and sr.ROTEO_MAX_BODY > 4_000_000, (ro['base_url'], sr.ROTEO_MAX_BODY))
check(an['headers'] == {} and an['max_body'] == sr.ANTHROPIC_MAX_BODY and an['timeout'] == sr.READER_TIMEOUT_S, an)
check(sr.providers({'ANTHROPIC_API_KEY': 'k', 'ANTHROPIC_WORKSPACE_ID': 'ws-1', 'READER_TIMEOUT_S': '90'})[0]['headers'] == {'anthropic-workspace-id': 'ws-1'}, 'workspace header forwarded')
check(sr.providers({'ANTHROPIC_API_KEY': 'k', 'READER_TIMEOUT_S': '90'})[0]['timeout'] == 90.0, 'READER_TIMEOUT_S override')

# the sheets of the 4K film: a box at its real pixels when it fits, shrunk when it does not; the full view at 1/6
vf, tw, th, cols, rows, cap, note = sr.layout('box', {'x': 1200, 'y': 450, 'w': 640, 'h': 360})
check(vf == 'crop=640:360:1200:450' and (tw, th, cap) == (640, 360, 16) and 'real pixels' in note, note)
vf, tw, th, cols, rows, cap, note = sr.layout('box', {'x': 0, 'y': 0, 'w': 3840, 'h': 2160})
check('scale=' in vf and tw <= 2560 and th <= 1440 and cap == 1 and 'shrunk' in note, note)
vf, *_ = sr.layout('box', {'x': 3700, 'y': 2100, 'w': 640, 'h': 360})
check(vf == 'crop=640:360:3200:1800', 'a box past the edge moves inside the frame')
check(sr.layout('full')[1:6] == (640, 360, 4, 3, 12) and sr.layout('box', None)[5] == 12, 'no box: the full view')

# pruning: the newest sheets that fit the budget keep their images; older ones become text; text stays
def turn(size): return {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 'x', 'content': [
    {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': 'a' * size}}, {'type': 'text', 'text': 'n frames'}]}]}
msgs = [{'role': 'user', 'content': 'task'}] + [turn(1_000_000) for _ in range(5)]
check(sr.prune(msgs, 3_000_000) == 3_000_000, 'three sheets fit')
imgs = [any(c.get('type') == 'image' for c in m['content'][0]['content']) for m in msgs[1:]]
check(imgs == [False, False, True, True, True], imgs)
check(msgs[1]['content'][0]['content'][0]['text'].startswith('[this sheet was removed') and msgs[0]['content'] == 'task', 'older sheets become text')

# Sheets that come in the first message (the point reader's two ready sheets) count too, and go first when they are the
# oldest: the run of 3 December 2026 sent 4.0 to 4.5 MB to Roteo (413) because they were never counted.
def img(size): return {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': 'b' * size}}
msgs = [{'role': 'user', 'content': [{'type': 'text', 'text': 'task'}, img(1_500_000), {'type': 'text', 'text': 'ready'}, img(1_500_000)]}] + \
       [{'role': 'assistant', 'content': 'x'}] + [turn(1_000_000) for _ in range(2)]
kept = sr.prune(msgs, 3_600_000)
body = sum(len(c['source']['data']) for m in msgs if isinstance(m['content'], list) for b in m['content'] if isinstance(b, dict)
           for c in ([b] if b.get('type') == 'image' else b.get('content', []) if isinstance(b.get('content'), list) else []) if c.get('type') == 'image')
check(kept == body == 3_500_000, (kept, body))
check([b.get('type') for b in msgs[0]['content']] == ['text', 'text', 'text', 'image'], 'the oldest ready sheet becomes text, the newer one stays')
check(all(any(c.get('type') == 'image' for c in m['content'][0]['content']) for m in msgs[2:]), 'the newest sheets stay')

# max_images=2 caps conversation context to the newest 2 sheets even under a huge byte budget (point_reader contract).
msgs2 = [{'role': 'user', 'content': [{'type': 'text', 'text': 'task'}, img(100_000), {'type': 'text', 'text': 'ready'}, img(100_000)]}] + \
        [{'role': 'assistant', 'content': 'x'}] + [turn(100_000) for _ in range(3)]
kept2 = sr.prune(msgs2, 10_000_000, max_images=2)
check(kept2 == 200_000, f'expected 200k kept for 2 sheets, got {kept2}')
check([b.get('type') for b in msgs2[0]['content']] == ['text', 'text', 'text', 'text'], 'both old ready sheets pruned')
check([any(c.get('type') == 'image' for c in m['content'][0]['content']) for m in msgs2[2:]] == [False, True, True], 'only newest 2 tool sheets stay')

print('ok', CHECKS, 'checks')
