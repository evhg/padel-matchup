"""Step 33 Part 2 benchmark: evaluate 4K point-end readers on test/pointend/truth-44.json through point_end.decide.

Runs on Modal against /vol/test/pointend/set3-clean4k.mp4 (3840x2160, 59.94 fps, T0=3615.0) using real 4K pixels
(unshrunk crops via serve_reader.sheet) and sound knocks. Keeps cumulative billed spend strictly under --budget.

usage:
  modal run scripts/highlights/modal/bench_pointend.py --model qwen3.8-max --budget 0.80 --out /tmp/bench-qwen.json
  modal run scripts/highlights/modal/bench_pointend.py --model claude-sonnet-5-5 --budget 1.25 --out /tmp/bench-sonnet.json
"""
import base64, json, modal, os, re, statistics, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HL = os.path.dirname(HERE)
app = modal.App('kicksmash-step33-bench')
vol = modal.Volume.from_name('kicksmash-matches')
SECRET = modal.Secret.from_name('roteo-secret')

img = (modal.Image.debian_slim(python_version='3.11')
       .apt_install('ffmpeg')
       .pip_install('numpy==2.1.3', 'pillow==11.0.0', 'anthropic')
       .add_local_file(f'{HL}/serve_reader.py', '/root/hl/serve_reader.py')
       .add_local_file(f'{HL}/point_reader.py', '/root/hl/point_reader.py')
       .add_local_file(f'{HL}/point_end.py', '/root/hl/point_end.py'))

T0 = 3615.0
VIDEO = '/vol/test/pointend/set3-clean4k.mp4'
TRUTH = '/vol/test/pointend/truth-44.json'
KEY = '/vol/test/pointend/key-44.json'
# Unshrunk 4K real-pixel crop covering far court, net, and upper near court of match2 (3840x2160).
CROP_4K = {'x': 1280, 'y': 640, 'w': 1280, 'h': 720}


def _parse_json(text):
    if not text: return None
    m = re.search(r'\{[\s\S]*\}', text)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None


@app.function(image=img, volumes={'/vol': vol}, timeout=60)
def load_dataset():
    truth = {p['n']: p for p in json.load(open(TRUTH))['points']}
    keys = json.load(open(KEY))
    return keys, truth


@app.function(image=img, volumes={'/vol': vol}, secrets=[SECRET], cpu=4, memory=4096, timeout=300)
def eval_qwen(item):
    import sys; sys.path.insert(0, '/root/hl')
    import serve_reader as sr, point_reader as pr
    n = item['n']
    serve_t = item['serve_t'] - T0
    dead_t = item['dead_t'] - T0
    t_start = time.time()
    n1, err1 = sr.sheet(VIDEO, max(0.0, dead_t - 3.5), 4.0, 3, 'full', f'/tmp/q1-{n}.jpg')
    b1 = base64.standard_b64encode(open(f'/tmp/q1-{n}.jpg', 'rb').read()).decode()
    os.remove(f'/tmp/q1-{n}.jpg')
    n2, err2 = sr.sheet(VIDEO, max(0.0, dead_t - 1.6), 1.6, 2.5, 'box', f'/tmp/q2-{n}.jpg', box=CROP_4K)
    b2 = base64.standard_b64encode(open(f'/tmp/q2-{n}.jpg', 'rb').read()).decode()
    os.remove(f'/tmp/q2-{n}.jpg')
    kn = pr.knocks(VIDEO, max(0.0, dead_t - 2.5), 4.5)
    sys_prompt = (pr.BRIEF.split('The tool `frames`')[0] +
                  '\nReturn ONLY a single JSON object with keys: last ("near"|"far"|"unsure"), '
                  'touch ("net"|"wall_direct"|"floor_out"|"floor_in"|"player"|"unsure"), '
                  'returned (true|false|null), last_hit_t (number|null), sure ("low"|"medium"|"high"), why (string).')
    user_content = [
        {'type': 'text', 'text': (
            f"The point starts at {serve_t:.2f} s and is over by {dead_t:.2f} s (that time can be 1 to 4 s late).\n"
            f"Sound events:\n{kn}\n\n"
            f"Sheet 1: full overview (640x360 tiles with 480px 4K grid, {n1} frames, {err1}).\n"
            f"Sheet 2: unshrunk 4K crop ({n2} frames, {err2}).\n"
            "Return strict JSON only."
        )},
        {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{b1}'}},
        {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{b2}'}},
    ]
    key = os.environ['ROTEO_API_KEY']
    body = json.dumps({
        'model': 'qwen3.8-max',
        'max_tokens': 1024,
        'response_format': {'type': 'json_object'},
        'messages': [{'role': 'system', 'content': sys_prompt}, {'role': 'user', 'content': user_content}],
    }).encode()
    req = urllib.request.Request('https://media.roteo.ai/v1/chat/completions', data=body, headers={
        'Authorization': f'Bearer {key}',
        'content-type': 'application/json',
        'User-Agent': sr.ROTEO_USER_AGENT,
    })
    cost = 0.0; usage = None; ans = None; err = None
    for k in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw_cost = r.headers.get('x-roteo-cost-usd')
                cost = float(raw_cost) if raw_cost is not None else 0.0
                resp = json.load(r)
                usage = resp.get('usage')
                txt = (resp.get('choices') or [{}])[0].get('message', {}).get('content', '')
                ans = _parse_json(txt)
                if ans is None: err = f'json_parse_failed: {txt[:200]}'
                break
        except urllib.error.HTTPError as e:
            err = f'HTTP {e.code}: {e.read(200).decode("utf-8", "replace")}'
            if e.code in (429, 500, 502, 503, 504): time.sleep(4 * (k + 1)); continue
            break
        except Exception as e:
            err = f'{type(e).__name__}: {str(e)[:200]}'
            time.sleep(4 * (k + 1))
    secs = round(time.time() - t_start, 2)
    call = pr.winner(ans, item['near_team']) if ans else 'unsure'
    return {'n': n, 'near_team': item['near_team'], 'answer': ans, 'call': call,
            'cost': round(cost, 6), 'usage': usage, 'secs': secs, 'error': err,
            'sheets': 2, 'crop': err2}


@app.function(image=img, volumes={'/vol': vol}, secrets=[SECRET], cpu=4, memory=4096, timeout=600)
def eval_sonnet(item):
    import sys; sys.path.insert(0, '/root/hl')
    import point_reader as pr
    n = item['n']
    serve_t = item['serve_t'] - T0
    dead_t = item['dead_t'] - T0
    t_start = time.time()
    env = {'ROTEO_API_KEY': os.environ['ROTEO_API_KEY']}
    r = pr.read_point(VIDEO, serve_t, dead_t, None, model='claude-sonnet-5-5', effort='high',
                      tmp=f'/tmp/s55-{n}.jpg', env=env)
    secs = round(time.time() - t_start, 2)
    ans = r.get('result')
    call = pr.winner(ans, item['near_team']) if ans else 'unsure'
    return {'n': n, 'near_team': item['near_team'], 'answer': ans, 'call': call,
            'cost': round(float(r.get('cost') or 0.0), 6), 'usage': r.get('usage'),
            'secs': secs, 'error': r.get('error'), 'sheets': r.get('sheets'), 'provider': r.get('provider')}


def summarize(rows, truth):
    right = wrong = not_sure = errors = 0
    for r in rows:
        t = truth[r['n']]
        if not t.get('is_point') or t.get('winner') is None: continue
        if r.get('error') and not r.get('answer'): errors += 1
        c = r.get('call')
        if c not in ('A', 'B'): not_sure += 1
        elif c == t['winner']: right += 1
        else: wrong += 1
    decided = right + wrong
    pct = round(100.0 * right / decided, 1) if decided else 0.0
    costs = [r['cost'] for r in rows]
    secs = [r['secs'] for r in rows]
    return {
        'evaluated': len(rows), 'scored_points': right + wrong + not_sure,
        'right': right, 'wrong': wrong, 'not_sure': not_sure, 'errors': errors,
        'pct_decided': pct,
        'median_secs': round(statistics.median(secs), 2) if secs else 0.0,
        'total_cost': round(sum(costs), 4),
        'cost_per_point': round(sum(costs) / len(rows), 5) if rows else 0.0,
    }


@app.local_entrypoint()
def main(model: str = 'qwen3.8-max', budget: float = 0.80, out: str = '/tmp/bench-pointend.json'):
    keys, truth = load_dataset.remote()
    fn = eval_qwen if model == 'qwen3.8-max' else eval_sonnet
    rows = []; spent = 0.0; stopped_budget = False
    for item in keys:
        if spent >= budget:
            stopped_budget = True
            print(f'STOP budget cap reached: spent=${spent:.4f} >= ${budget:.2f} after {len(rows)} points', flush=True)
            break
        r = fn.remote(item)
        rows.append(r); spent += r['cost']
        t = truth[r['n']]
        tw = t.get('winner')
        tag = 'skip' if not t.get('is_point') else ('OK' if r['call'] == tw else ('UNS' if r['call'] not in ('A', 'B') else 'WRONG'))
        print(f"pt {r['n']:2d}/44 | call={r['call']:7s} truth={str(tw):4s} {tag:5s} | ${r['cost']:.4f} (tot ${spent:.4f}) | {r['secs']:5.1f}s | {r.get('error') or ''}", flush=True)
    summary = summarize(rows, truth)
    summary['model'] = model
    summary['stopped_budget'] = stopped_budget
    result = {'summary': summary, 'rows': rows}
    with open(out, 'w') as f: json.dump(result, f, indent=1)
    print('\nSUMMARY:', json.dumps(summary, indent=2), flush=True)
