"""Unit checks for scripts/bench/stream_ttft_helpers.py and syntax check for stream_ttft.py."""
import json
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stream_ttft_helpers as sh

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. SSE parser extracts TTFT, total time, ITL, tokens/s, request_id, and usage cleanly.
sse_lines = [
    (10.05, 'event: message_start'),
    (10.05, 'data: ' + json.dumps({'type': 'message_start', 'message': {'id': 'msg_01', 'usage': {'input_tokens': 120, 'cache_read_input_tokens': 0}}})),
    (10.45, 'data: ' + json.dumps({'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': 'Hello '}})),
    (10.55, 'data: ' + json.dumps({'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': 'padel '}})),
    (10.65, 'data: ' + json.dumps({'type': 'content_block_delta', 'delta': {'type': 'text_delta', 'text': 'world'}})),
    (11.45, 'data: ' + json.dumps({'type': 'message_delta', 'usage': {'output_tokens': 50}})),
    (11.45, 'data: ' + json.dumps({'type': 'message_stop'})),
]
parsed = sh.parse_sse_events(sse_lines, start_t=10.0)
ok(parsed['ok'] is True and parsed['request_id'] == 'msg_01', f'parse ok/id wrong: {parsed}')
ok(parsed['ttft_s'] == 0.45 and parsed['total_s'] == 1.45, f'ttft/total wrong: {parsed}')
ok(parsed['itl_median_ms'] == 100.0 and parsed['tokens_per_s'] == 50.0, f'itl/tps wrong: {parsed}')
ok(parsed['text'] == 'Hello padel world' and parsed['usage']['input_tokens'] == 120, f'text/usage wrong: {parsed}')

# 2. SSE error event marks ok=False cleanly.
err_parsed = sh.parse_sse_events([(1.0, 'data: ' + json.dumps({'type': 'error', 'error': {'type': 'overloaded_error'}}))], start_t=0.0)
ok(err_parsed['ok'] is False and err_parsed['error']['type'] == 'overloaded_error', f'error parse wrong: {err_parsed}')

# 3. Paired Roteo vs Anthropic TTFT summary detects +24 input-token delta cleanly.
rows = [
    {'pair_id': 'r1-short', 'service': 'roteo', 'ok': True, 'ttft_s': 0.80, 'total_s': 3.0, 'tokens_per_s': 45.0, 'usage': {'input_tokens': 144}},
    {'pair_id': 'r1-short', 'service': 'anthropic', 'ok': True, 'ttft_s': 0.72, 'total_s': 2.8, 'tokens_per_s': 48.0, 'usage': {'input_tokens': 120}},
    {'pair_id': 'r2-short', 'service': 'roteo', 'ok': True, 'ttft_s': 0.86, 'total_s': 3.2, 'tokens_per_s': 42.0, 'usage': {'input_tokens': 144}},
    {'pair_id': 'r2-short', 'service': 'anthropic', 'ok': True, 'ttft_s': 0.78, 'total_s': 2.9, 'tokens_per_s': 46.0, 'usage': {'input_tokens': 120}},
]
summ = sh.summarize_ttft_runs(rows)
ok(summ['paired_count'] == 2 and summ['paired_input_token_delta_median'] == 24, f'paired +24 token delta wrong: {summ}')
ok(summ['services']['roteo']['ttft_median_s'] == 0.83 and summ['services']['anthropic']['ttft_median_s'] == 0.75, f'ttft medians wrong: {summ}')

# 4. Prompt-cache 5-turn agent loop shows realistic cache savings and hit ratio.
price_roteo_opus = {'in': 0.51, 'out': 2.42, 'cache_write': 1.01, 'cache_read': 0.039}
turns = [
    {'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 20000, 'cache_read_input_tokens': 0, 'output_tokens': 150}},
    {'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 20000, 'output_tokens': 150}},
    {'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 20000, 'output_tokens': 150}},
    {'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 20000, 'output_tokens': 150}},
    {'usage': {'input_tokens': 200, 'cache_creation_input_tokens': 0, 'cache_read_input_tokens': 20000, 'output_tokens': 150}},
]
cl = sh.analyze_cache_loop(turns, price_roteo_opus)
ok(cl['turns'] == 5 and cl['cache_hit_ratio_pct'] > 75.0, f'cache hit ratio wrong: {cl}')
ok(cl['cached_est_usd'] < cl['uncached_est_usd'] and cl['savings_pct'] > 45.0, f'cache loop savings wrong: {cl}')

# 5. stream_ttft.py compiles cleanly.
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stream_ttft.py'), doraise=True)
ok(True, 'stream_ttft.py compiles')

print(f'ok {checks} checks')
