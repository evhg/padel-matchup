"""Roadmap item 6 to-do #6: Streaming TTFT (time to first token) & tokens/s on Roteo vs Anthropic.

Sends identical SSE-streaming `/v1/messages` request bodies byte-for-byte to both services on Modal
(secrets `roteo-secret` and `anthropic-secret`), logs every request id, TTFT, ITL, tokens/s, and
billed cost, and writes `$BENCH_OUT/stream-ttft.json`.

Usage:
  modal run scripts/bench/stream_ttft.py --rounds 5
"""
import json
import os
import sys
import time
import modal

HERE = os.path.dirname(os.path.abspath(__file__))

app = modal.App('kicksmash-bench-ttft')
img = (
    modal.Image.debian_slim(python_version='3.11')
    .pip_install('httpx==0.28.1')
    .add_local_file(f'{HERE}/stream_ttft_helpers.py', '/root/stream_ttft_helpers.py')
)

ROTEO_UA = 'claude-cli/2.1.251 (external, cli)'
PROMPTS = [
    ('short', 'List 5 concise padel doubles positioning rules as numbered bullet points.', 256),
    ('medium', 'Explain the tactical differences between a bandeja, a vibora, and a flat smash in padel.', 512),
]


@app.function(
    image=img,
    secrets=[modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')],
    timeout=900,
)
def run_ttft(model: str = 'claude-opus-5-5', rounds: int = 5):
    import httpx
    sys.path.insert(0, '/root')
    import stream_ttft_helpers as sh

    endpoints = [
        ('roteo', 'https://api.roteo.ai/v1/messages', {
            'x-api-key': os.environ['ROTEO_API_KEY'],
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
            'User-Agent': ROTEO_UA,
        }),
        ('anthropic', 'https://api.anthropic.com/v1/messages', {
            'x-api-key': os.environ['ANTHROPIC_API_KEY'],
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
        }),
    ]

    rows = []
    for rnd in range(1, max(1, int(rounds)) + 1):
        for tag, prompt, max_tok in PROMPTS:
            pair_id = f'r{rnd}-{tag}'
            body_bytes = json.dumps({
                'model': model,
                'max_tokens': max_tok,
                'stream': True,
                'messages': [{'role': 'user', 'content': prompt}],
            }).encode('utf-8')
            for svc, url, headers in endpoints:
                t0 = time.monotonic()
                timed_lines = []
                status = None
                billed = None
                err = None
                try:
                    with httpx.stream('POST', url, headers=headers, content=body_bytes, timeout=120.0) as resp:
                        status = resp.status_code
                        billed = resp.headers.get('x-roteo-cost-usd')
                        if status == 200:
                            for line in resp.iter_lines():
                                timed_lines.append((time.monotonic(), line))
                        else:
                            err = f'HTTP {status}: {resp.read().decode("utf-8", "replace")[:200]}'
                except Exception as e:
                    err = f'{type(e).__name__}: {str(e)[:160]}'

                parsed = sh.parse_sse_events(timed_lines, start_t=t0) if not err else {'ok': False, 'error': err}
                rows.append({
                    'pair_id': pair_id,
                    'round': rnd,
                    'prompt_tag': tag,
                    'model': model,
                    'service': svc,
                    'status': status,
                    'billed_usd': float(billed) if billed else None,
                    'ok': parsed.get('ok', False),
                    'request_id': parsed.get('request_id'),
                    'ttft_s': parsed.get('ttft_s'),
                    'total_s': parsed.get('total_s'),
                    'itl_median_ms': parsed.get('itl_median_ms'),
                    'tokens_per_s': parsed.get('tokens_per_s'),
                    'usage': parsed.get('usage'),
                    'error': parsed.get('error'),
                })
                time.sleep(1.5)

    return {'model': model, 'rounds': rounds, 'summary': sh.summarize_ttft_runs(rows), 'rows': rows}


@app.local_entrypoint()
def main(model: str = 'claude-opus-5-5', rounds: int = 5):
    d = os.environ.get('BENCH_OUT', 'bench-out')
    os.makedirs(d, exist_ok=True)
    res = run_ttft.remote(model=model, rounds=rounds)
    out_path = os.path.join(d, f'stream-ttft-{model}.json')
    with open(out_path, 'w') as fh:
        json.dump(res, fh, indent=2)
    print(json.dumps(res['summary'], indent=2))
