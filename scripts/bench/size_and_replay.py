"""Roadmap item 6 to-do #7 (body-size limits on api.roteo.ai, media.roteo.ai, and Anthropic) & to-do #8 (agent replay).

Runs on Modal with `roteo-secret` and `anthropic-secret` (zero Mac SSD weight, identical request
bytes across services), writing raw JSON results to `$BENCH_OUT/`.

Usage:
  modal run scripts/bench/size_and_replay.py --mode limits
"""
import json
import os
import sys
import time
import modal

HERE = os.path.dirname(os.path.abspath(__file__))

app = modal.App('kicksmash-bench-limits')
img = (
    modal.Image.debian_slim(python_version='3.11')
    .pip_install('httpx==0.28.1')
    .add_local_file(f'{HERE}/size_and_replay_helpers.py', '/root/size_and_replay_helpers.py')
)

ROTEO_UA = 'claude-cli/2.1.251 (external, cli)'


@app.function(
    image=img,
    secrets=[modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')],
    timeout=900,
)
def run_size_limits(sizes_mb=None, model: str = 'claude-haiku-5-5'):
    import httpx
    sys.path.insert(0, '/root')
    import size_and_replay_helpers as sr

    steps = list(sizes_mb or sr.SIZE_STEPS_MB)
    endpoints = [
        ('roteo_api', 'https://api.roteo.ai/v1/messages', {
            'x-api-key': os.environ['ROTEO_API_KEY'],
            'anthropic-version': '2023-06-01',
            'content-type': 'application/json',
            'User-Agent': ROTEO_UA,
        }),
        ('roteo_media', 'https://media.roteo.ai/v1/messages', {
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
    for mb in steps:
        spec = sr.build_sized_payload(mb, model=model)
        raw = json.dumps(spec['body']).encode('utf-8')
        for svc, url, headers in endpoints:
            t0 = time.monotonic()
            status = None
            billed = None
            matched = False
            err = None
            try:
                r = httpx.post(url, headers=headers, content=raw, timeout=120.0)
                status = r.status_code
                billed = r.headers.get('x-roteo-cost-usd')
                if status == 200:
                    j = r.json()
                    txt = ''.join(b.get('text', '') for b in (j.get('content') or []) if b.get('type') == 'text')
                    matched = spec['needle'] in txt
                else:
                    err = r.text[:200]
            except Exception as e:
                err = f'{type(e).__name__}: {str(e)[:160]}'
            rows.append({
                'service': svc,
                'target_mb': spec['target_mb'],
                'actual_mb': spec['actual_mb'],
                'sha256': spec['sha256'],
                'status': status,
                'secs': round(time.monotonic() - t0, 2),
                'needle_matched': matched,
                'billed_usd': float(billed) if billed else None,
                'error': err,
            })
            time.sleep(1.5)

    return {'model': model, 'summary': sr.summarize_size_limits(rows), 'rows': rows}


@app.local_entrypoint()
def main(mode: str = 'limits', model: str = 'claude-haiku-5-5'):
    d = os.environ.get('BENCH_OUT', 'bench-out')
    os.makedirs(d, exist_ok=True)
    if mode != 'limits':
        raise SystemExit(f'unsupported mode: {mode}')
    res = run_size_limits.remote(model=model)
    out_path = os.path.join(d, f'size-limits-{model}.json')
    with open(out_path, 'w') as fh:
        json.dump(res, fh, indent=2)
    print(json.dumps(res['summary'], indent=2))
