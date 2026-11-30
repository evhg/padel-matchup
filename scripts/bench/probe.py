"""Uptime probe for the Roteo against Anthropic benchmark (ROADMAP.md, "Next, in order", item 6; the owner, 29 November
2026). Every 15 minutes, one small call to each service with each model, the same bytes to both. Each result is one
line in test/bench/probe/<UTC date>.jsonl on the store: the time, the service, the model, the HTTP status, the error
type, the seconds, the model that answered and the tokens. No retries: a probe measures, it does not try hard.

Roteo needs a Claude Code user agent until its fix (serve_reader.ROTEO_USER_AGENT); the Anthropic call sends the
default one. An Anthropic call refused for the account's spend limit is recorded as "limit", not as down time.

deploy: modal deploy scripts/bench/probe.py        once, by hand: modal run scripts/bench/probe.py
"""
import json, os, time
import modal

app = modal.App('kicksmash-bench-probe')
vol = modal.Volume.from_name('kicksmash-matches')
image = modal.Image.debian_slim(python_version='3.11').pip_install('httpx==0.28.1')
MODELS = ('claude-haiku-5-5', 'claude-opus-5-5')
SERVICES = {'roteo': ('https://api.roteo.ai/v1/messages', 'ROTEO_API_KEY'), 'anthropic': ('https://api.anthropic.com/v1/messages', 'ANTHROPIC_API_KEY')}
ROTEO_USER_AGENT = 'claude-cli/2.1.251 (external, cli)'


def body(model):
    return json.dumps({'model': model, 'max_tokens': 300, 'output_config': {'effort': 'low'},
                       'messages': [{'role': 'user', 'content': 'Reply with one word: padel'}]}, sort_keys=True, separators=(',', ':')).encode()


def kind(status, text):
    """The error type of a failed call: limit (the account's spend limit), balance (402: our Roteo wallet under its 2.00
    minimum, as on 30 November 2026 at about 00:30 Bangkok time; ours, not the service's), rate (429), auth, server,
    client, network."""
    if status is None: return 'network'
    if status == 402: return 'balance'
    if status == 429: return 'rate'
    if status in (401, 403): return 'auth'
    if status >= 500: return 'server'
    if 'usage limit' in text.lower(): return 'limit'
    return 'client'


@app.function(image=image, volumes={'/vol': vol}, schedule=modal.Cron('*/15 * * * *'), timeout=300,
              secrets=[modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')])
def probe():
    import httpx
    rows = []
    for model in MODELS:
        raw = body(model)
        for name, (url, key) in SERVICES.items():
            h = {'x-api-key': os.environ.get(key, ''), 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}
            if name == 'roteo': h['user-agent'] = ROTEO_USER_AGENT
            t = time.time(); status, text, j, billed = None, '', {}, None
            try:
                r = httpx.post(url, headers=h, content=raw, timeout=60); status, text = r.status_code, r.text[:300]
                j = r.json() if 'json' in r.headers.get('content-type', '') else {}
                billed = r.headers.get('x-roteo-cost-usd')            # Roteo's charge for this call (from 30 November 2026)
            except Exception as e:
                text = f'{type(e).__name__}: {str(e)[:120]}'
            u = j.get('usage') or {}
            rows.append({'at': round(t, 1), 'service': name, 'model': model, 'status': status, 'secs': round(time.time() - t, 2),
                         'error': None if status == 200 else kind(status, text), 'answered_by': j.get('model'),
                         'in': u.get('input_tokens'), 'out': u.get('output_tokens'), 'billed': None if billed is None else float(billed)})
    os.makedirs('/vol/test/bench/probe', exist_ok=True)
    with open(f"/vol/test/bench/probe/{time.strftime('%Y-%m-%d', time.gmtime())}.jsonl", 'a') as f:
        for r in rows: f.write(json.dumps(r) + '\n')
    vol.commit()
    return rows


@app.local_entrypoint()
def main():
    for r in probe.remote(): print(r)
