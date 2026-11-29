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

# the providers: Roteo first when its key is set, then Anthropic; none without keys
names = lambda env: [x['name'] for x in sr.providers(env)]
check(names({'ROTEO_API_KEY': 'k', 'ANTHROPIC_API_KEY': 'k'}) == ['roteo', 'anthropic'], 'Roteo first')
check(names({'ANTHROPIC_API_KEY': 'k'}) == ['anthropic'], 'Anthropic alone')
check(names({'ROTEO_API_KEY': ''}) == [], 'an empty key is no key')
check(sr.providers({'ROTEO_API_KEY': 'k'})[0]['base_url'] == 'https://api.roteo.ai', 'the Roteo address')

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
    sr._read_with, calls = fake({'roteo': (None, 'APIStatusError: 402'), 'anthropic': ({'serve_t': 209.3, 'confidence': 0.8}, None)})
    r = sr.read_clip('v.mp4', 197.4, 232.1, 227.8, env=both)
    check(calls == ['roteo', 'anthropic'] and r['provider'] == 'anthropic', r)
    check(r['failures'] == [{'provider': 'roteo', 'error': 'APIStatusError: 402'}] and r['cost'] == 0.04 and r['sheets'] == 10, r)
    sr._read_with, calls = fake({'roteo': (None, None), 'anthropic': ({'serve_t': 1.0, 'confidence': 1}, None)})
    r = sr.read_clip('v.mp4', 0, 10, 9, env=both)
    check(calls == ['roteo'] and r['provider'] == 'roteo' and r['result'] is None and r['failures'] == [], 'no serve found is an answer')
    sr._read_with, calls = fake({'roteo': (None, 'APIConnectionError'), 'anthropic': (None, 'APIConnectionError')})
    r = sr.read_clip('v.mp4', 0, 10, 9, env=both)
    check(r['result'] is None and r['provider'] is None and len(r['failures']) == 2, 'both down: the clip keeps its opening')
    check(sr.read_clip('v.mp4', 0, 10, 9, env={})['result'] is None, 'no key: no answer, no error')
finally:
    sr._read_with = keep

# Roteo carries its user agent and its body limit; Anthropic carries neither
ro, an = sr.providers({'ROTEO_API_KEY': 'k', 'ANTHROPIC_API_KEY': 'k'})
check(ro['headers'] == {'User-Agent': sr.ROTEO_USER_AGENT} and ro['max_body'] == sr.ROTEO_MAX_BODY and ro['retries'] == sr.ROTEO_RETRIES, ro)
check(an['headers'] == {} and an['max_body'] is None, an)

# the sheet budget: no limit, no cap; the budget shrinks as sheets are sent; every turn fits under the limit
check(sr.sheet_cap(None, 10**7, 13) is None, 'no limit, no cap')
first = sr.sheet_cap(3_300_000, 0, 0)
check(first == int((3_300_000 - 300_000) / 14 * 3 / 4), first)
sent = 0
for calls in range(sr.MAX_SHEETS):          # each sheet uses its whole cap: the last request still fits
    sent += sr.sheet_cap(3_300_000, sent, calls) * 4 / 3
check(sent <= 3_300_000 - 300_000 + 1, f'all sheets {sent:.0f} bytes of base64')
check(sr.sheet_cap(3_300_000, 3_100_000, 13) == 0, 'no room: zero')

print('ok', CHECKS, 'checks')
