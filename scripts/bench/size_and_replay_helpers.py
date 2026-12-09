"""Pure-Python helpers for Roadmap item 6 to-do #7 (body-size & long-context limits) and to-do #8 (multi-turn agent replay).

Builds deterministic payload-size probes (targeting `api.roteo.ai` 4 MB vs `media.roteo.ai` 32 MB vs
`api.anthropic.com` 32 MB), deterministic long-context needle-in-haystack prompts, and turn-by-turn
agent-replay analyzers comparing Roteo against Anthropic on identical frozen conversation transcripts.

Pure Python, standard library only.
"""
import hashlib
import json
import random
import statistics

SIZE_STEPS_MB = (1.0, 3.5, 4.5, 8.0, 16.0)
CONTEXT_STEPS_TOKENS = (32_000, 64_000, 128_000)


def build_sized_payload(target_mb, model='claude-haiku-5-5', seed=17):
    """Build a deterministic `/v1/messages` JSON body whose UTF-8 byte length sits within ~1% of `target_mb`. Pure."""
    target_bytes = max(1024, int(round(float(target_mb) * 1024 * 1024)))
    needle = f'KS-LIMIT-{seed}-{int(round(float(target_mb) * 10))}'
    prefix = f'Remember this exact marker: {needle}. Answer ONLY with the marker.\n\n'
    base_body = {
        'model': model,
        'max_tokens': 32,
        'messages': [{'role': 'user', 'content': prefix}],
    }
    overhead = len(json.dumps(base_body).encode('utf-8'))
    pad_len = max(0, target_bytes - overhead)
    chunk = 'padel court glass net volley smash lob serve '  # 45 ASCII bytes
    reps = pad_len // len(chunk)
    rem = pad_len % len(chunk)
    filler = (chunk * reps) + chunk[:rem]
    body = {
        'model': model,
        'max_tokens': 32,
        'messages': [{'role': 'user', 'content': prefix + filler}],
    }
    raw = json.dumps(body).encode('utf-8')
    return {
        'target_mb': float(target_mb),
        'actual_bytes': len(raw),
        'actual_mb': round(len(raw) / (1024.0 * 1024.0), 3),
        'needle': needle,
        'sha256': hashlib.sha256(raw).hexdigest(),
        'body': body,
    }


def build_long_context_probe(target_tokens, needle_pos_frac=0.5, model='claude-opus-5-5', seed=23):
    """Build a deterministic long-context needle-in-haystack prompt (~4 chars/token) with exact expected code. Pure."""
    rnd = random.Random(int(seed) + int(target_tokens))
    vocab = ('padel', 'serve', 'bandeja', 'vibora', 'smash', 'volley', 'glass', 'fence', 'court', 'lob', 'tiebreak', 'deuce')
    # ~1.3 tokens per simple word; build `n_words` proportional to target_tokens.
    n_words = max(100, int(round(int(target_tokens) * 0.78)))
    words = [rnd.choice(vocab) for _ in range(n_words)]
    code = f'PADEL-{seed}-{int(target_tokens)}-{rnd.randint(1000, 9999)}'
    insert_at = max(1, min(len(words) - 1, int(round(len(words) * float(needle_pos_frac)))))
    needle_sentence = f' IMPORTANT_MATCH_CODE={code} '
    text = ' '.join(words[:insert_at]) + needle_sentence + ' '.join(words[insert_at:])
    return {
        'target_tokens': int(target_tokens),
        'needle_pos_frac': float(needle_pos_frac),
        'expected_code': code,
        'approx_chars': len(text),
        'body': {
            'model': model,
            'max_tokens': 48,
            'messages': [{
                'role': 'user',
                'content': f'Find the value of IMPORTANT_MATCH_CODE in the log below and reply with ONLY that code.\n\n{text}',
            }],
        },
    }


def summarize_size_limits(rows):
    """Summarize largest accepted MB and first HTTP 413 MB per service/endpoint. Pure."""
    by_svc = {}
    for r in (rows or []):
        svc = str(r.get('service') or 'unknown')
        by_svc.setdefault(svc, []).append(r)

    out = {}
    for svc, items in sorted(by_svc.items()):
        ok_mbs = [float(x['actual_mb']) for x in items if x.get('status') == 200]
        r413_mbs = [float(x['actual_mb']) for x in items if x.get('status') == 413]
        out[svc] = {
            'tested': len(items),
            'passed_200': len(ok_mbs),
            'rejected_413': len(r413_mbs),
            'max_passed_mb': round(max(ok_mbs), 3) if ok_mbs else None,
            'min_413_mb': round(min(r413_mbs), 3) if r413_mbs else None,
        }
    return out


def summarize_agent_replay(turns):
    """Compare paired Roteo vs Anthropic multi-turn agent replay results (to-do #8).

    Each turn row has: `{'conv_id', 'turn', 'service', 'status', 'secs', 'tool_name', 'final_answer', 'usage', 'cost_usd'}`.
    Computes per-service success rate, median turn latency, total cost, and exact paired agreement
    on tool selection (`tool_name`) and final answers across identical conversation prefixes. Pure.
    """
    by_svc = {}
    paired = {}
    for row in (turns or []):
        svc = str(row.get('service') or 'unknown')
        by_svc.setdefault(svc, []).append(row)
        key = (str(row.get('conv_id') or ''), int(row.get('turn') or 0))
        paired.setdefault(key, {})[svc] = row

    svc_summary = {}
    for svc, items in sorted(by_svc.items()):
        ok_items = [x for x in items if x.get('status') == 200]
        secs = [float(x['secs']) for x in ok_items if x.get('secs') is not None]
        costs = [float(x['cost_usd']) for x in ok_items if x.get('cost_usd') is not None]
        cache_reads = sum(int((x.get('usage') or {}).get('cache_read_input_tokens') or 0) for x in ok_items)
        svc_summary[svc] = {
            'turns': len(items),
            'ok': len(ok_items),
            'errors': len(items) - len(ok_items),
            'median_turn_s': round(statistics.median(secs), 2) if secs else None,
            'total_cost_usd': round(sum(costs), 4),
            'cache_read_tokens': cache_reads,
        }

    compared = 0
    tool_agree = 0
    answer_agree = 0
    token_deltas = []
    for key, pair in sorted(paired.items()):
        r = pair.get('roteo')
        a = pair.get('anthropic')
        if not r or not a or r.get('status') != 200 or a.get('status') != 200:
            continue
        compared += 1
        if r.get('tool_name') == a.get('tool_name'):
            tool_agree += 1
        if (r.get('final_answer') or '').strip() == (a.get('final_answer') or '').strip():
            answer_agree += 1
        ri = int((r.get('usage') or {}).get('input_tokens') or 0)
        ai = int((a.get('usage') or {}).get('input_tokens') or 0)
        token_deltas.append(ri - ai)

    return {
        'services': svc_summary,
        'paired_turns': compared,
        'tool_agreement_pct': round((tool_agree / compared) * 100.0, 1) if compared else 0.0,
        'answer_agreement_pct': round((answer_agree / compared) * 100.0, 1) if compared else 0.0,
        'input_token_delta_median': int(round(statistics.median(token_deltas))) if token_deltas else None,
    }
