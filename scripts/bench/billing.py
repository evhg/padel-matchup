"""Roteo's real charges, from x-roteo-cost-usd (30 November 2026): a tiny call (the minimum), the same large prompt
uncached, cache write (5 minutes and 1 hour), cache read, and a long answer. usage: modal run billing.py
Out: $BENCH_OUT/billing-roteo.json. Result of 30 November 2026 in ROADMAP.md, item 6 (to-do 10, the Roteo half)."""
import modal, json, os
app = modal.App('kicksmash-bench-billing')
img = modal.Image.debian_slim(python_version='3.11').pip_install('httpx')
@app.function(image=img, secrets=[modal.Secret.from_name('roteo-secret')], timeout=900)
def run():
    import os, httpx, time, random
    key = os.environ['ROTEO_API_KEY']; H = {'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json', 'User-Agent': 'claude-cli/2.1.251 (external, cli)'}
    rnd = random.Random(7); words = ' '.join(rnd.choice(['padel', 'serve', 'glass', 'net', 'lob', 'volley', 'smash', 'bandeja', 'vibora', 'court']) for _ in range(16000))
    out = []
    def call(name, model, system, user, max_tokens=16, ttl=None):
        body = {'model': model, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': user}]}
        if system is not None:
            blk = {'type': 'text', 'text': system}
            if ttl: blk['cache_control'] = {'type': 'ephemeral', 'ttl': ttl}
            body['system'] = [blk]
        r = httpx.post('https://api.roteo.ai/v1/messages', headers=H, json=body, timeout=120)
        j = r.json(); u = j.get('usage', {})
        out.append({'name': name, 'model': model, 'status': r.status_code, 'billed': r.headers.get('x-roteo-cost-usd'), 'usage': {k: u.get(k) for k in ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')}})
        time.sleep(2)
    for m in ('claude-haiku-5-5', 'claude-opus-5-5'):
        tag = f'{m[7:12]}-{rnd.randint(0, 10**9)} '            # a fresh prefix each run, so no old cache is hit
        call('tiny', m, None, 'Say ok.')
        call('large, no cache', m, tag + 'A' + words, 'Say ok.')
        call('large, cache write 5m', m, tag + 'B' + words, 'Say ok.', ttl='5m')
        call('large, cache read', m, tag + 'B' + words, 'Say ok.', ttl='5m')
        call('large, cache write 1h', m, tag + 'C' + words, 'Say ok.', ttl='1h')
        call('long answer', m, None, 'Write 400 words about padel.', max_tokens=800)
    return out
@app.local_entrypoint()
def main():
    d = os.environ.get('BENCH_OUT', 'bench-out'); os.makedirs(d, exist_ok=True)
    out = run.remote(); json.dump(out, open(f'{d}/billing-roteo.json', 'w'), indent=1)
    for o in out: print(o['model'][7:12], o['name'], o['status'], o['billed'], o['usage'])
