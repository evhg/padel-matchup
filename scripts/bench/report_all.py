"""Reproducible report analyzers for Roadmap item 6 (Roteo against Anthropic public benchmark).

usage:
  report_all.py probe <probe-*.jsonl ...> [--md]
  report_all.py ratecurve <ratecurve.json> [--md]
  report_all.py billing <billing-roteo.json> [--md]

Every headline number is derived deterministically from the raw logs alone (ROADMAP.md item 6 rules):
  - `summarize_probe`: uptime % excluding our own wallet/limit events (`balance`, `limit`), error
    breakdown (`rate`, `server`, `network`, `auth`, `client`), median/p95 latency, model-mismatch
    checks, and Roteo vs Anthropic input-token delta (+24 token check).
  - `summarize_ratecurve`: success rate, 429 count, and median latency per concurrency level (1, 2, 4, 8).
  - `summarize_billing`: derives exact per-1M token unit charges (input, output, cache write 5m/1h,
    cache read, and minimum-per-request floor) from `billing.py` (`x-roteo-cost-usd`).

Pure Python, standard library only.
"""
import argparse
import json
import math
import statistics

# Error kinds that belong to our own account/wallet, not service downtime (probe.py).
OWN_ACCOUNT_ERRORS = frozenset({'balance', 'limit'})


def _percentile(vals, pct):
    if not vals:
        return None
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(math.ceil((pct / 100.0) * len(s))) - 1))
    return round(s[idx], 2)


def summarize_probe(rows):
    """Aggregate 15-minute uptime probe JSONL rows by (service, model). Pure."""
    buckets = {}
    # Track paired calls at the same timestamp (~within 120 s) to measure input-token delta (Roteo - Anthropic).
    by_model_pair = {}

    for r in rows:
        svc = str(r.get('service') or 'unknown')
        model = str(r.get('model') or 'unknown')
        key = (svc, model)
        b = buckets.setdefault(key, {
            'service': svc, 'model': model, 'total': 0, 'ok': 0, 'own_account': 0,
            'service_errors': 0, 'errors': {}, 'secs': [], 'billed_total': 0.0, 'billed_n': 0,
            'answered_mismatch': 0,
        })
        b['total'] += 1
        err = r.get('error')
        status = r.get('status')
        if status == 200 and not err:
            b['ok'] += 1
            if r.get('secs') is not None:
                b['secs'].append(float(r['secs']))
            ans = r.get('answered_by')
            if ans and model not in str(ans):
                b['answered_mismatch'] += 1
        elif err in OWN_ACCOUNT_ERRORS:
            b['own_account'] += 1
            b['errors'][err] = b['errors'].get(err, 0) + 1
        else:
            b['service_errors'] += 1
            ek = str(err or f'http_{status}')
            b['errors'][ek] = b['errors'].get(ek, 0) + 1

        if r.get('billed') is not None:
            b['billed_total'] += float(r['billed'])
            b['billed_n'] += 1

        if status == 200 and r.get('in') is not None and r.get('at') is not None:
            slot = int(round(float(r['at']) / 300.0))
            by_model_pair.setdefault((model, slot), {})[svc] = int(r['in'])

    token_deltas = {}
    for (model, _slot), pair in by_model_pair.items():
        if 'roteo' in pair and 'anthropic' in pair:
            token_deltas.setdefault(model, []).append(pair['roteo'] - pair['anthropic'])

    summary = []
    for (svc, model), b in sorted(buckets.items()):
        eligible = b['total'] - b['own_account']
        uptime_pct = round((b['ok'] / eligible) * 100.0, 2) if eligible > 0 else None
        summary.append({
            'service': svc,
            'model': model,
            'total_calls': b['total'],
            'eligible_calls': eligible,
            'ok': b['ok'],
            'own_account_excluded': b['own_account'],
            'service_errors': b['service_errors'],
            'uptime_pct': uptime_pct,
            'median_secs': round(statistics.median(b['secs']), 2) if b['secs'] else None,
            'p95_secs': _percentile(b['secs'], 95),
            'billed_usd': round(b['billed_total'], 4) if b['billed_n'] else None,
            'answered_mismatch': b['answered_mismatch'],
            'error_breakdown': dict(sorted(b['errors'].items())),
        })

    deltas_out = {
        m: {
            'pairs': len(ds),
            'median_delta_tokens': statistics.median(ds),
            'min_delta': min(ds),
            'max_delta': max(ds),
        }
        for m, ds in sorted(token_deltas.items())
    }
    return {'rows': summary, 'roteo_minus_anthropic_input_tokens': deltas_out}


def summarize_ratecurve(records):
    """Summarize concurrency rate-limit test records grouped by concurrency level (`n` or `concurrency`). Pure."""
    by_n = {}
    for r in records:
        lvl = int(r.get('concurrency') or r.get('n') or 1)
        b = by_n.setdefault(lvl, {'concurrency': lvl, 'calls': 0, 'ok': 0, 'rate_429': 0, 'other_err': 0, 'secs': [], 'retry_after': []})
        b['calls'] += 1
        st = r.get('status')
        if st == 200:
            b['ok'] += 1
            if r.get('secs') is not None:
                b['secs'].append(float(r['secs']))
        elif st == 429:
            b['rate_429'] += 1
            if r.get('retry_after') is not None:
                b['retry_after'].append(float(r['retry_after']))
        else:
            b['other_err'] += 1

    out = []
    for lvl, b in sorted(by_n.items()):
        out.append({
            'concurrency': lvl,
            'calls': b['calls'],
            'ok': b['ok'],
            'ok_pct': round((b['ok'] / max(1, b['calls'])) * 100.0, 1),
            'rate_429': b['rate_429'],
            'other_err': b['other_err'],
            'median_secs': round(statistics.median(b['secs']), 2) if b['secs'] else None,
            'median_retry_after_s': round(statistics.median(b['retry_after']), 1) if b['retry_after'] else None,
        })
    return out


def summarize_billing(records):
    """Derive effective per-1M token USD rates and minimum request floor per model from `billing.py` output. Pure."""
    by_model = {}
    for r in records:
        if r.get('status') != 200 or r.get('billed') is None:
            continue
        m = str(r.get('model') or 'unknown')
        by_model.setdefault(m, {})[str(r.get('name') or '')] = {
            'billed': float(r['billed']),
            'usage': r.get('usage') or {},
        }

    out = {}
    for m, calls in sorted(by_model.items()):
        res = {'model': m}
        if 'tiny' in calls:
            res['min_request_usd'] = round(calls['tiny']['billed'], 6)

        in_rate = None
        if 'large, no cache' in calls:
            c = calls['large, no cache']
            inp = float(c['usage'].get('input_tokens') or 0)
            if inp > 1000:
                in_rate = (c['billed'] / inp) * 1_000_000.0
                res['input_per_1m_usd'] = round(in_rate, 4)

        if 'long answer' in calls:
            c = calls['long answer']
            out_t = float(c['usage'].get('output_tokens') or 0)
            in_t = float(c['usage'].get('input_tokens') or 0)
            if out_t > 100:
                in_est = (in_t * (in_rate or 0.0)) / 1_000_000.0
                res['output_per_1m_usd'] = round(max(0.0, c['billed'] - in_est) / out_t * 1_000_000.0, 4)

        for key, label in (('large, cache write 5m', 'cache_write_5m_per_1m_usd'), ('large, cache write 1h', 'cache_write_1h_per_1m_usd')):
            if key in calls:
                c = calls[key]
                cw = float(c['usage'].get('cache_creation_input_tokens') or 0)
                if cw > 1000:
                    res[label] = round((c['billed'] / cw) * 1_000_000.0, 4)

        if 'large, cache read' in calls:
            c = calls['large, cache read']
            cr = float(c['usage'].get('cache_read_input_tokens') or 0)
            if cr > 1000:
                res['cache_read_per_1m_usd'] = round((c['billed'] / cr) * 1_000_000.0, 4)

        if 'cache_write_5m_per_1m_usd' in res and 'input_per_1m_usd' in res and res['input_per_1m_usd'] > 0:
            res['cache_write_5m_ratio'] = round(res['cache_write_5m_per_1m_usd'] / res['input_per_1m_usd'], 2)
        if 'cache_write_1h_per_1m_usd' in res and 'input_per_1m_usd' in res and res['input_per_1m_usd'] > 0:
            res['cache_write_1h_ratio'] = round(res['cache_write_1h_per_1m_usd'] / res['input_per_1m_usd'], 2)

        out[m] = res
    return out


def format_probe_markdown(summary):
    lines = [
        '| Service | Model | Calls | Excl. own acct | Service errs | Uptime | Median s | p95 s |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for r in summary['rows']:
        up = f"{r['uptime_pct']:.2f}%" if r['uptime_pct'] is not None else '—'
        med = f"{r['median_secs']:.2f}" if r['median_secs'] is not None else '—'
        p95 = f"{r['p95_secs']:.2f}" if r['p95_secs'] is not None else '—'
        lines.append(f"| {r['service']} | `{r['model']}` | {r['total_calls']} | {r['own_account_excluded']} | {r['service_errors']} | **{up}** | {med} | {p95} |")
    return '\n'.join(lines)


def _load_jsonl(paths):
    rows = []
    for p in paths:
        with open(p) as fh:
            for line in fh:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Reproducible report analyzers for scripts/bench/.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p1 = sub.add_parser('probe')
    p1.add_argument('files', nargs='+')
    p1.add_argument('--md', action='store_true')

    p2 = sub.add_parser('ratecurve')
    p2.add_argument('file')

    p3 = sub.add_parser('billing')
    p3.add_argument('file')

    args = ap.parse_args(argv)
    if args.cmd == 'probe':
        res = summarize_probe(_load_jsonl(args.files))
        print(format_probe_markdown(res) if args.md else json.dumps(res, indent=2))
    elif args.cmd == 'ratecurve':
        print(json.dumps(summarize_ratecurve(json.load(open(args.file))), indent=2))
    else:
        print(json.dumps(summarize_billing(json.load(open(args.file))), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
