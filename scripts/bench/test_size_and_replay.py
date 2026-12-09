"""Unit checks for scripts/bench/size_and_replay_helpers.py and syntax check for size_and_replay.py."""
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import size_and_replay_helpers as sr

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Sized payload hits target MB within 1% and is deterministic across calls.
p1 = sr.build_sized_payload(1.0, seed=17)
p2 = sr.build_sized_payload(1.0, seed=17)
ok(0.99 <= p1['actual_mb'] <= 1.01, f'actual_mb off target: {p1["actual_mb"]}')
ok(p1['sha256'] == p2['sha256'] and p1['needle'] in p1['body']['messages'][0]['content'], 'sized payload not deterministic')

# 2. Long-context needle probe embeds exact expected code at requested position.
lc = sr.build_long_context_probe(32_000, needle_pos_frac=0.5, seed=23)
txt = lc['body']['messages'][0]['content']
ok(lc['expected_code'] in txt and lc['approx_chars'] > 100_000, f'long context probe wrong: len={lc["approx_chars"]}')

# 3. Size limits summary separates api.roteo.ai 4 MB cap from media.roteo.ai & Anthropic 32 MB.
rows = [
    {'service': 'roteo_api', 'actual_mb': 3.5, 'status': 200},
    {'service': 'roteo_api', 'actual_mb': 4.5, 'status': 413},
    {'service': 'roteo_media', 'actual_mb': 3.5, 'status': 200},
    {'service': 'roteo_media', 'actual_mb': 16.0, 'status': 200},
    {'service': 'anthropic', 'actual_mb': 16.0, 'status': 200},
]
lim = sr.summarize_size_limits(rows)
ok(lim['roteo_api']['max_passed_mb'] == 3.5 and lim['roteo_api']['min_413_mb'] == 4.5, f'roteo_api limits wrong: {lim}')
ok(lim['roteo_media']['max_passed_mb'] == 16.0 and lim['roteo_media']['min_413_mb'] is None, f'roteo_media limits wrong: {lim}')

# 4. Agent replay summary computes tool agreement, answer agreement, and +24 input-token delta.
turns = [
    {'conv_id': 'pt1', 'turn': 1, 'service': 'roteo', 'status': 200, 'secs': 6.0, 'tool_name': 'crop', 'final_answer': '', 'usage': {'input_tokens': 524, 'cache_read_input_tokens': 0}, 'cost_usd': 0.005},
    {'conv_id': 'pt1', 'turn': 1, 'service': 'anthropic', 'status': 200, 'secs': 5.8, 'tool_name': 'crop', 'final_answer': '', 'usage': {'input_tokens': 500, 'cache_read_input_tokens': 0}, 'cost_usd': 0.035},
    {'conv_id': 'pt1', 'turn': 2, 'service': 'roteo', 'status': 200, 'secs': 5.2, 'tool_name': None, 'final_answer': 'A', 'usage': {'input_tokens': 124, 'cache_read_input_tokens': 524}, 'cost_usd': 0.004},
    {'conv_id': 'pt1', 'turn': 2, 'service': 'anthropic', 'status': 200, 'secs': 5.0, 'tool_name': None, 'final_answer': 'A', 'usage': {'input_tokens': 100, 'cache_read_input_tokens': 500}, 'cost_usd': 0.025},
]
rep = sr.summarize_agent_replay(turns)
ok(rep['paired_turns'] == 2 and rep['tool_agreement_pct'] == 100.0 and rep['answer_agreement_pct'] == 100.0, f'replay agreement wrong: {rep}')
ok(rep['input_token_delta_median'] == 24, f'expected +24 token delta: {rep}')
ok(rep['services']['roteo']['total_cost_usd'] == 0.009 and rep['services']['anthropic']['total_cost_usd'] == 0.06, f'replay costs wrong: {rep}')

# 5. size_and_replay.py compiles cleanly.
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'size_and_replay.py'), doraise=True)
ok(True, 'size_and_replay.py compiles')

print(f'ok {checks} checks')
