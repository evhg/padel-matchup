"""Roteo's rate limit (benchmark to-do 2): 24 small Opus 5.5 calls at 1, 2, 4 and 8 at a time, no retries. Counts 429s and
their retry-after. usage: modal run ratecurve.py. Result of 29 November 2026 in ROADMAP.md, item 6."""
import modal, json, time
app = modal.App('kicksmash-roteo-rate')
img = modal.Image.debian_slim(python_version='3.11').pip_install('httpx')

@app.function(image=img, secrets=[modal.Secret.from_name('roteo-secret')], timeout=1800)
def curve():
    import httpx, os, concurrent.futures as cf
    H = {'x-api-key': os.environ['ROTEO_API_KEY'], 'anthropic-version': '2023-06-01', 'content-type': 'application/json', 'user-agent': 'claude-cli/2.1.251 (external, cli)'}
    body = {'model': 'claude-opus-5-5', 'max_tokens': 200, 'output_config': {'effort': 'low'}, 'messages': [{'role': 'user', 'content': 'Reply with one word: padel'}]}
    def call(_):
        t = time.time(); r = httpx.post('https://api.roteo.ai/v1/messages', headers=H, json=body, timeout=120)
        return r.status_code, round(time.time() - t, 2), r.headers.get('retry-after'), {k: v for k, v in r.headers.items() if 'ratelimit' in k.lower()}
    out = {}
    for n in (1, 2, 4, 8):
        t = time.time()
        with cf.ThreadPoolExecutor(n) as ex: rs = list(ex.map(call, range(24)))
        out[n] = {'ok': sum(1 for r in rs if r[0] == 200), '429': sum(1 for r in rs if r[0] == 429), 'other': [r[0] for r in rs if r[0] not in (200, 429)],
                  'wall_s': round(time.time() - t, 1), 'p50_s': sorted(r[1] for r in rs)[12], 'retry_after': sorted({r[2] for r in rs if r[2]}), 'rl_headers': next((r[3] for r in rs if r[3]), {})}
        time.sleep(20)
    return out

@app.local_entrypoint()
def main(): print(json.dumps(curve.remote(), indent=1))
