"""Pure-Python helpers for Roadmap item 6 to-do #6 (Streaming TTFT) and to-do #10 (Prompt-cache agent loop).

Parses Anthropic/Roteo `/v1/messages` Server-Sent Events (SSE) streams into exact timing & token
metrics, summarizes paired Roteo-vs-Anthropic streaming comparisons, and computes prompt-cache
write/read savings over multi-turn agent loops.

Pure Python, standard library only.
"""
import json
import math
import statistics


def percentile(vals, p):
    """Linear-interpolated percentile (0..100). Pure."""
    if not vals:
        return None
    s = sorted(float(v) for v in vals)
    if len(s) == 1:
        return round(s[0], 4)
    k = (len(s) - 1) * (float(p) / 100.0)
    lo = int(math.floor(k))
    hi = min(len(s) - 1, lo + 1)
    frac = k - lo
    return round(s[lo] + (s[hi] - s[lo]) * frac, 4)


def parse_sse_events(timed_lines, start_t=0.0):
    """Parse timed SSE lines `[(t_sec, raw_line), ...]` from `/v1/messages` (`stream: true`).

    Computes:
      - `ttft_s`: time from `start_t` to the first non-empty text/thinking delta event
      - `total_s`: time from `start_t` to `message_stop` (or last event)
      - `itl_median_ms`: median inter-token-chunk latency in milliseconds
      - `tokens_per_s`: output tokens per second during generation (`output_tokens / (total_s - ttft_s)`)
      - `usage`: `{input_tokens, output_tokens, cache_creation_input_tokens, cache_read_input_tokens}`
      - `request_id`: message `id` from `message_start`
    Pure.
    """
    first_token_t = None
    last_event_t = float(start_t)
    chunk_times = []
    text_parts = []
    usage = {
        'input_tokens': 0,
        'output_tokens': 0,
        'cache_creation_input_tokens': 0,
        'cache_read_input_tokens': 0,
    }
    request_id = None
    error_event = None

    for t, raw in (timed_lines or []):
        t_val = float(t)
        line = str(raw).strip()
        if not line.startswith('data:'):
            continue
        payload = line[5:].strip()
        if not payload or payload == '[DONE]':
            continue
        try:
            ev = json.loads(payload)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        last_event_t = max(last_event_t, t_val)
        etype = ev.get('type')

        if etype == 'message_start':
            msg = ev.get('message') or {}
            request_id = msg.get('id')
            u = msg.get('usage') or {}
            for k in usage:
                if u.get(k) is not None:
                    usage[k] = int(u[k])
        elif etype == 'content_block_delta':
            delta = ev.get('delta') or {}
            txt = delta.get('text') or delta.get('thinking') or ''
            if txt:
                if first_token_t is None:
                    first_token_t = t_val
                chunk_times.append(t_val)
                text_parts.append(txt)
        elif etype == 'message_delta':
            u = ev.get('usage') or {}
            if u.get('output_tokens') is not None:
                usage['output_tokens'] = int(u['output_tokens'])
        elif etype == 'error':
            error_event = ev.get('error') or ev

    ttft_s = round(first_token_t - float(start_t), 4) if first_token_t is not None else None
    total_s = round(max(0.0, last_event_t - float(start_t)), 4)
    itls_ms = [(chunk_times[i] - chunk_times[i - 1]) * 1000.0 for i in range(1, len(chunk_times))]
    itl_med_ms = round(statistics.median(itls_ms), 2) if itls_ms else None

    gen_s = (total_s - ttft_s) if (ttft_s is not None and total_s > ttft_s) else 0.0
    tps = round(usage['output_tokens'] / gen_s, 2) if (gen_s > 0.01 and usage['output_tokens'] > 0) else None

    return {
        'ok': error_event is None and first_token_t is not None,
        'request_id': request_id,
        'ttft_s': ttft_s,
        'total_s': total_s,
        'itl_median_ms': itl_med_ms,
        'tokens_per_s': tps,
        'chunks': len(chunk_times),
        'usage': usage,
        'text': ''.join(text_parts),
        'error': error_event,
    }


def summarize_ttft_runs(rows):
    """Summarize paired Roteo vs Anthropic streaming TTFT benchmark rows. Pure."""
    by_svc = {}
    for r in (rows or []):
        svc = str(r.get('service') or 'unknown')
        by_svc.setdefault(svc, []).append(r)

    summary = {}
    for svc, items in sorted(by_svc.items()):
        ok_items = [x for x in items if x.get('ok') and x.get('ttft_s') is not None]
        ttfts = [float(x['ttft_s']) for x in ok_items]
        totals = [float(x['total_s']) for x in ok_items if x.get('total_s') is not None]
        tps_vals = [float(x['tokens_per_s']) for x in ok_items if x.get('tokens_per_s') is not None]
        in_toks = [int((x.get('usage') or {}).get('input_tokens') or 0) for x in ok_items]
        summary[svc] = {
            'calls': len(items),
            'ok': len(ok_items),
            'errors': len(items) - len(ok_items),
            'ttft_median_s': round(statistics.median(ttfts), 3) if ttfts else None,
            'ttft_p95_s': percentile(ttfts, 95) if ttfts else None,
            'total_median_s': round(statistics.median(totals), 3) if totals else None,
            'tokens_per_s_median': round(statistics.median(tps_vals), 2) if tps_vals else None,
            'input_tokens_median': int(round(statistics.median(in_toks))) if in_toks else None,
        }

    # Check paired input-token delta (e.g. Roteo +24 tokens audit) on matching body_id pairs.
    paired_deltas = []
    if 'roteo' in by_svc and 'anthropic' in by_svc:
        r_map = {x.get('pair_id'): x for x in by_svc['roteo'] if x.get('ok') and x.get('pair_id') is not None}
        a_map = {x.get('pair_id'): x for x in by_svc['anthropic'] if x.get('ok') and x.get('pair_id') is not None}
        for pid in sorted(set(r_map) & set(a_map)):
            ri = int((r_map[pid].get('usage') or {}).get('input_tokens') or 0)
            ai = int((a_map[pid].get('usage') or {}).get('input_tokens') or 0)
            paired_deltas.append(ri - ai)

    return {
        'services': summary,
        'paired_input_token_delta_median': int(round(statistics.median(paired_deltas))) if paired_deltas else None,
        'paired_count': len(paired_deltas),
    }


def analyze_cache_loop(turns, price_per_m):
    """Analyze a multi-turn prompt-cache agent loop against an uncached baseline.

    `turns`: chronological list of turn dicts with `usage` (`input_tokens`, `output_tokens`,
    `cache_creation_input_tokens`, `cache_read_input_tokens`) and optional `billed_usd`.
    `price_per_m`: dict `{'in', 'out', 'cache_write', 'cache_read'}` in USD per 1M tokens.
    Returns exact cached vs uncached cost, cache hit ratio, and savings percentage. Pure.
    """
    cached_usd = 0.0
    uncached_usd = 0.0
    billed_sum = 0.0
    has_billed = False
    total_prompt_tokens = 0
    total_cache_read = 0
    total_cache_write = 0

    for t in (turns or []):
        u = t.get('usage') or {}
        inp = int(u.get('input_tokens') or 0)
        out = int(u.get('output_tokens') or 0)
        cw = int(u.get('cache_creation_input_tokens') or 0)
        cr = int(u.get('cache_read_input_tokens') or 0)
        total_in = inp + cw + cr
        total_prompt_tokens += total_in
        total_cache_read += cr
        total_cache_write += cw

        cached_usd += (
            inp * price_per_m['in']
            + cw * price_per_m['cache_write']
            + cr * price_per_m['cache_read']
            + out * price_per_m['out']
        ) / 1_000_000.0
        uncached_usd += (
            total_in * price_per_m['in']
            + out * price_per_m['out']
        ) / 1_000_000.0
        if t.get('billed_usd') is not None:
            has_billed = True
            billed_sum += float(t['billed_usd'])

    savings_pct = round(((uncached_usd - cached_usd) / uncached_usd) * 100.0, 1) if uncached_usd > 0 else 0.0
    hit_ratio_pct = round((total_cache_read / total_prompt_tokens) * 100.0, 1) if total_prompt_tokens > 0 else 0.0
    return {
        'turns': len(turns or []),
        'total_prompt_tokens': total_prompt_tokens,
        'cache_write_tokens': total_cache_write,
        'cache_read_tokens': total_cache_read,
        'cache_hit_ratio_pct': hit_ratio_pct,
        'cached_est_usd': round(cached_usd, 6),
        'uncached_est_usd': round(uncached_usd, 6),
        'savings_pct': savings_pct,
        'billed_usd': round(billed_sum, 6) if has_billed else None,
    }
