"""Fair benchmark, part 1 (the owner, 29 November 2026: "give the same inputs and same instructions, byte for byte, to
each api"). For each of the 24 marked clips: one frozen request (3 fixed sheets: a scan of the clip and near and far
zooms on its first 4.8 s), written once to the store with its SHA-256. Each body goes 5 times to each service, as the
same bytes, in random order; no prompt cache; same headers but the key and Roteo's required user agent.

The bodies of 29 November 2026 are frozen on the store with their SHA-256 (test/bench/fair/); the run stage reads them,
so a later run sends the same bytes. The build stage is how they were made: three sheets of the 1080p proxy at 480 px
(the serve reader of that day). The bodies compare the two services on identical input; they are not a test of
resolution (CLAUDE.md, standing order 12).

usage: modal run fair.py --stage build   then   modal run fair.py --stage run      (BENCH_OUT: where results go, ./bench-out)
Out: test/bench/fair/<clip>.json on the store (bodies) and the manifest of their SHA-256 (test/bench/fair-manifest.json),
$BENCH_OUT/fair-results.json."""
import modal, json, os, time, hashlib, base64, random, subprocess
app = modal.App('kicksmash-fair-bench')
vol = modal.Volume.from_name('kicksmash-matches')
img = modal.Image.debian_slim(python_version='3.11').apt_install('ffmpeg').pip_install('httpx')
OUT = os.environ.get('BENCH_OUT', 'bench-out')
# the sheets of the serve reader of 29 November 2026 (serve_reader.py before the 4K change), kept here so the build
# stage stays as it ran
VIEWS = {'full': 'scale=480:-2', 'near': 'crop=1920:760:0:320,scale=480:-2', 'far': 'crop=960:360:480:200,scale=480:-2'}


def sheet(video, t, dur, fps, view, out):
    fps = max(0.5, min(float(fps), 15.0)); n = max(1, min(24, int(float(dur) * fps))); cols = 6 if n > 12 else 4; rows = -(-n // cols)
    lab = "drawtext=text='%{eif\\:(t+" + f"{max(0.0, float(t)):g}" + ")*100\\:d}':x=5:y=5:fontsize=22:fontcolor=yellow:box=1:boxcolor=black"
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{max(0.0, float(t)):g}', '-i', video, '-t', f'{n / fps + 0.05:g}', '-vf',
                    f"fps={fps:g},{VIEWS[view]},{lab},tile={cols}x{rows}", '-frames:v', '1', '-q:v', '5', out], capture_output=True, text=True)


MODEL, EFFORT, REPEATS = 'claude-opus-5-5', 'medium', 5
ASK = """These three sheets of frames are from one clip of a padel doubles match, filmed by one phone behind the middle of
the NEAR back glass. Sheet 1: the whole clip at a few frames a second (full view). Sheet 2: the first 4.8 s of the
clip at 5 frames a second, near half enlarged. Sheet 3: the same 4.8 s, far half enlarged. Each frame is labelled with
its time in hundredths of a second (12345 = 123.45 s).

{task}

Call the tool `answer` once. Give serve_t as the contact time of the serve in seconds, or null when you cannot see a
serve that starts this point."""
ANSWER = {'name': 'answer', 'description': 'The serve that starts the point shown, or none. Call once.',
          'input_schema': {'type': 'object', 'properties': {'serve_t': {'type': ['number', 'null']}, 'end': {'type': ['string', 'null'], 'enum': ['near', 'far', None]},
                                                            'confidence': {'type': 'number'}, 'why': {'type': 'string'}},
                           'required': ['serve_t', 'end', 'confidence', 'why'], 'additionalProperties': False}}
H = {'roteo': ('https://api.roteo.ai/v1/messages', 'ROTEO_API_KEY'), 'anthropic': ('https://api.anthropic.com/v1/messages', 'ANTHROPIC_API_KEY')}


@app.function(image=img, volumes={'/vol': vol}, cpu=2, memory=2048, timeout=900, max_containers=8)
def build(c):
    a, b, last = c['a'], c['b'], c['last_t']; end = min(b, last + 1.0); span = max(1.0, end - a)
    sheets = [(a, span, min(5.0, 24 / span), 'full'), (a, 4.8, 5, 'near'), (a, 4.8, 5, 'far')]
    content = []
    for i, (t, dur, fps, view) in enumerate(sheets):
        out = f'/tmp/{c["set"]}-{c["clip"]}-{i}.jpg'; sheet('/vol/' + c['video'], t, dur, fps, view, out)
        content.append({'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/jpeg', 'data': base64.standard_b64encode(open(out, 'rb').read()).decode()}})
    task = (f"The clip runs from {a:.2f} s to {b:.2f} s. The point it shows ends with its last shot at about {last:.2f} s. "
            "Find the serve that starts this point, or say there is none in these frames.")
    content.append({'type': 'text', 'text': ASK.format(task=task)})
    body = {'model': MODEL, 'max_tokens': 16000, 'output_config': {'effort': EFFORT}, 'tools': [ANSWER],
            'messages': [{'role': 'user', 'content': content}]}
    raw = json.dumps(body, sort_keys=True, separators=(',', ':')).encode()
    name = f"{c['set']}-{c['clip']}"; os.makedirs('/vol/test/bench/fair', exist_ok=True)
    open(f'/vol/test/bench/fair/{name}.json', 'wb').write(raw); vol.commit()
    return {'name': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


@app.function(image=img, volumes={'/vol': vol}, secrets=[modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')],
              cpu=1, memory=1024, timeout=1800, max_containers=8)
def call(job):
    import httpx
    name, sha, rep, order = job
    raw = open(f'/vol/test/bench/fair/{name}.json', 'rb').read()
    assert hashlib.sha256(raw).hexdigest() == sha, 'the body changed'
    out = []
    for prov in order:          # both services in the same minute, in a random order
        url, key = H[prov]
        hdr = {'x-api-key': os.environ[key], 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}
        if prov == 'roteo': hdr['user-agent'] = 'claude-cli/2.1.251 (external, cli)'      # Roteo's request until its fix
        t = time.time()
        try:
            r = httpx.post(url, headers=hdr, content=raw, timeout=600); dt = time.time() - t
            j = r.json() if 'json' in r.headers.get('content-type', '') else {}
            ans = next((blk['input'] for blk in j.get('content', []) if blk.get('type') == 'tool_use' and blk.get('name') == 'answer'), None)
            out.append({'name': name, 'rep': rep, 'prov': prov, 'status': r.status_code, 'secs': round(dt, 2), 'model': j.get('model'), 'stop': j.get('stop_reason'),
                        'usage': j.get('usage'), 'answer': ans, 'error': (j.get('error') or {}).get('message') if r.status_code != 200 else None,
                        'request_id': r.headers.get('request-id') or r.headers.get('x-request-id')})
        except Exception as e:
            out.append({'name': name, 'rep': rep, 'prov': prov, 'status': None, 'secs': round(time.time() - t, 2), 'error': f'{type(e).__name__}: {str(e)[:120]}'})
    return out


@app.local_entrypoint()
def main(stage: str = 'build'):
    import tempfile
    B = OUT; os.makedirs(B, exist_ok=True)
    if stage == 'build':
        tmp = tempfile.mkdtemp()
        subprocess.run(['modal', 'volume', 'get', 'kicksmash-matches', 'test/servecheck/clips.json', f'{tmp}/c.json'], check=True, capture_output=True)
        clips = json.load(open(f'{tmp}/c.json')); man = {}
        for r in build.map(clips): man[r['name']] = r; print(r, flush=True)
        for c in clips: man[f"{c['set']}-{c['clip']}"].update({k: c[k] for k in ('set', 'clip', 'a', 'b', 'last_t')})
        json.dump(man, open(f'{B}/fair-manifest.json', 'w'), indent=1)
        subprocess.run(['modal', 'volume', 'put', '--force', 'kicksmash-matches', f'{B}/fair-manifest.json', 'test/bench/fair-manifest.json'], check=True, capture_output=True)
        return
    if not os.path.exists(f'{B}/fair-manifest.json'):         # the frozen manifest of 29 November 2026
        subprocess.run(['modal', 'volume', 'get', 'kicksmash-matches', 'test/bench/fair-manifest.json', f'{B}/fair-manifest.json'], check=True, capture_output=True)
    man = json.load(open(f'{B}/fair-manifest.json')); rng = random.Random(29112026)
    jobs = [(n, m['sha256'], rep, rng.sample(['roteo', 'anthropic'], 2)) for rep in range(REPEATS) for n, m in man.items()]
    rng.shuffle(jobs); res = []
    for rows in call.map(jobs):
        res += rows; print(' | '.join(f"{x['prov']} {x['status']} {x['secs']}s {(x.get('answer') or {}).get('serve_t')}" for x in rows), rows[0]['name'], rows[0]['rep'], flush=True)
    json.dump(res, open(f'{B}/fair-results.json', 'w'), indent=1)
