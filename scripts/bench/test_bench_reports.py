"""Unit checks for scripts/bench/report_all.py (Roadmap item 6 benchmark analyzers)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report_all as ra

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Uptime probe summary: excludes own-account balance (402) and limit events from uptime %, catches +24 token delta.
probe_rows = [
    {'at': 1000.0, 'service': 'roteo', 'model': 'claude-opus-5-5', 'status': 200, 'secs': 10.2, 'error': None, 'answered_by': 'claude-opus-5-5', 'in': 41, 'out': 5, 'billed': 0.001},
    {'at': 1012.0, 'service': 'anthropic', 'model': 'claude-opus-5-5', 'status': 200, 'secs': 9.8, 'error': None, 'answered_by': 'claude-opus-5-5', 'in': 17, 'out': 5, 'billed': None},
    {'at': 1900.0, 'service': 'roteo', 'model': 'claude-opus-5-5', 'status': 402, 'secs': 0.4, 'error': 'balance', 'answered_by': None, 'in': None, 'out': None, 'billed': None},
    {'at': 2800.0, 'service': 'roteo', 'model': 'claude-opus-5-5', 'status': 503, 'secs': 1.5, 'error': 'server', 'answered_by': None, 'in': None, 'out': None, 'billed': None},
    {'at': 2810.0, 'service': 'anthropic', 'model': 'claude-opus-5-5', 'status': 400, 'secs': 0.6, 'error': 'limit', 'answered_by': None, 'in': None, 'out': None, 'billed': None},
]
ps = ra.summarize_probe(probe_rows)
by_svc = {r['service']: r for r in ps['rows']}
ok(by_svc['roteo']['own_account_excluded'] == 1 and by_svc['roteo']['eligible_calls'] == 2, f'402 balance must be excluded from uptime: {by_svc["roteo"]}')
ok(by_svc['roteo']['uptime_pct'] == 50.0 and by_svc['roteo']['service_errors'] == 1, f'roteo uptime wrong: {by_svc["roteo"]}')
ok(by_svc['anthropic']['own_account_excluded'] == 1 and by_svc['anthropic']['uptime_pct'] == 100.0, f'anthropic limit must be excluded: {by_svc["anthropic"]}')
ok(ps['roteo_minus_anthropic_input_tokens']['claude-opus-5-5']['median_delta_tokens'] == 24, f'expected +24 token delta: {ps}')
md = ra.format_probe_markdown(ps)
ok('| roteo | `claude-opus-5-5`' in md and '**100.00%**' in md, f'markdown table off: {md}')

# 2. Rate-limit curve summary grouped by concurrency level.
rc_rows = [
    {'concurrency': 1, 'status': 200, 'secs': 10.0},
    {'concurrency': 1, 'status': 200, 'secs': 11.0},
    {'concurrency': 8, 'status': 200, 'secs': 12.5},
    {'concurrency': 8, 'status': 429, 'retry_after': 6.0},
    {'concurrency': 8, 'status': 429, 'retry_after': 10.0},
]
rc = ra.summarize_ratecurve(rc_rows)
ok(len(rc) == 2 and rc[0]['ok_pct'] == 100.0 and rc[1]['rate_429'] == 2 and rc[1]['median_retry_after_s'] == 8.0, f'ratecurve summary wrong: {rc}')

# 3. Billing rate derivation from x-roteo-cost-usd matches ROADMAP.md measured Opus 5.5 rates!
billing_rows = [
    {'name': 'tiny', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.0010', 'usage': {'input_tokens': 41, 'output_tokens': 5}},
    {'name': 'large, no cache', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.0102', 'usage': {'input_tokens': 20000, 'output_tokens': 4}},
    {'name': 'large, cache write 5m', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.0202', 'usage': {'input_tokens': 10, 'cache_creation_input_tokens': 20000, 'output_tokens': 4}},
    {'name': 'large, cache write 1h', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.0202', 'usage': {'input_tokens': 10, 'cache_creation_input_tokens': 20000, 'output_tokens': 4}},
    {'name': 'large, cache read', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.00078', 'usage': {'input_tokens': 10, 'cache_read_input_tokens': 20000, 'output_tokens': 4}},
    {'name': 'long answer', 'model': 'claude-opus-5-5', 'status': 200, 'billed': '0.001956', 'usage': {'input_tokens': 40, 'output_tokens': 800}},
]
bs = ra.summarize_billing(billing_rows)['claude-opus-5-5']
ok(bs['min_request_usd'] == 0.001, f'min floor wrong: {bs}')
ok(abs(bs['input_per_1m_usd'] - 0.51) < 0.005, f'input rate wrong: {bs}')
ok(abs(bs['cache_write_5m_per_1m_usd'] - 1.01) < 0.005 and bs['cache_write_5m_ratio'] == 1.98, f'cache write rate wrong: {bs}')
ok(abs(bs['cache_read_per_1m_usd'] - 0.039) < 0.002, f'cache read rate wrong: {bs}')
ok(abs(bs['output_per_1m_usd'] - 2.42) < 0.02, f'output rate wrong: {bs}')

print(f'ok {checks} checks')
