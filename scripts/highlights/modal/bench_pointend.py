"""Step 33 Part 2: 4K point-end benchmarks on Modal against test/pointend/truth-44.json.

Supports:
  - Roteo API: qwen3.8-max, claude-sonnet-5-5 (requires Modal secret `roteo-secret`)
  - Gemini API: gemini-3.5-flash-lite, gemini-3.8-flash, gemini-4-hydrogen
    (requires Modal secret `gemini-secret`; feeds unshrunk 4K cropped 60 fps MP4 clips with audio +
     overview sheet + knocks, with explicit videoMetadata.fps and MEDIA_RESOLUTION_HIGH)
  - Open-weights on Modal L4 GPU: qwen3-vl-8b (Qwen/Qwen3-VL-8B-Instruct, Apache 2.0; warm single-GPU
    container, unshrunk 4K crop + overview + knocks, max_pixels=2560*1440, HF cache in kicksmash-hf-cache)

Examples:
  modal run scripts/highlights/modal/bench_pointend.py --model gemini-3.8-flash --limit 3
  modal run scripts/highlights/modal/bench_pointend.py --model gemini-3.8-flash --budget 0.80
  modal run scripts/highlights/modal/bench_pointend.py --model gemini-3.5-flash-lite --budget 0.50
  modal run scripts/highlights/modal/bench_pointend.py --model gemini-4-hydrogen --budget 1.00
  modal run scripts/highlights/modal/bench_pointend.py --model qwen3-vl-8b --budget 0.30
"""
import base64, json, modal, os, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HL = '/root/hl' if os.path.isdir('/root/hl') else os.path.dirname(HERE)
if HL not in sys.path:
    sys.path.insert(0, HL)

import bench_pointend_helpers as bh

app = modal.App('kicksmash-step33-bench')
vol = modal.Volume.from_name('kicksmash-matches')
hf_vol = modal.Volume.from_name('kicksmash-hf-cache', create_if_missing=True)

ROTEO_SECRET = modal.Secret.from_name('roteo-secret')
GEMINI_SECRET = modal.Secret.from_name('gemini-secret')

LOCAL_HL = os.path.dirname(HERE)
img = (modal.Image.debian_slim(python_version='3.11')
       .apt_install('ffmpeg')
       .pip_install('numpy==2.1.3', 'pillow==11.0.0', 'anthropic')
       .add_local_file(f'{LOCAL_HL}/serve_reader.py', '/root/hl/serve_reader.py')
       .add_local_file(f'{LOCAL_HL}/point_reader.py', '/root/hl/point_reader.py')
       .add_local_file(f'{LOCAL_HL}/point_end.py', '/root/hl/point_end.py')
       .add_local_file(f'{LOCAL_HL}/bench_pointend_helpers.py', '/root/hl/bench_pointend_helpers.py'))

gpu_img = (modal.Image.debian_slim(python_version='3.11')
           .apt_install('ffmpeg')
           .pip_install(
               'torch',
               'torchvision',
               'transformers>=4.57.0',
               'accelerate',
               'qwen-vl-utils',
               'pillow==11.0.0',
               'numpy==2.1.3',
               'hf-transfer',
           )
           .env({'HF_HOME': '/hf', 'HF_HUB_ENABLE_HF_TRANSFER': '1'})
           .add_local_file(f'{LOCAL_HL}/serve_reader.py', '/root/hl/serve_reader.py')
           .add_local_file(f'{LOCAL_HL}/point_reader.py', '/root/hl/point_reader.py')
           .add_local_file(f'{LOCAL_HL}/point_end.py', '/root/hl/point_end.py')
           .add_local_file(f'{LOCAL_HL}/bench_pointend_helpers.py', '/root/hl/bench_pointend_helpers.py'))

T0 = bh.T0
VIDEO = bh.VIDEO
TRUTH = bh.TRUTH
KEY = bh.KEY
CROP_4K = bh.CROP_4K


@app.function(image=img, volumes={'/vol': vol}, timeout=60)
def load_dataset():
    truth = {p['n']: p for p in json.load(open(TRUTH))['points']}
    keys = json.load(open(KEY))
    return keys, truth


@app.function(image=img, volumes={'/vol': vol}, timeout=60)
def save_results(vol_path, payload):
    os.makedirs(os.path.dirname(vol_path), exist_ok=True)
    with open(vol_path, 'w') as f:
        json.dump(payload, f, indent=1)
    vol.commit()
    return vol_path


@app.function(image=img, volumes={'/vol': vol}, secrets=[ROTEO_SECRET], cpu=4, memory=4096, timeout=300)
def eval_qwen(item):
    import sys; sys.path.insert(0, '/root/hl')
    import serve_reader as sr, point_reader as pr, bench_pointend_helpers as h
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
    sys_prompt = pr.BRIEF.split('The tool `frames`')[0] + h.JSON_SUFFIX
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
                ans = h.parse_json(txt)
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


@app.function(image=img, volumes={'/vol': vol}, secrets=[ROTEO_SECRET], cpu=4, memory=4096, timeout=600)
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


@app.function(image=img, volumes={'/vol': vol}, secrets=[GEMINI_SECRET], cpu=4, memory=4096, timeout=300)
def eval_gemini(item, model='gemini-3.8-flash', fps=10.0):
    import sys; sys.path.insert(0, '/root/hl')
    import serve_reader as sr, point_reader as pr, bench_pointend_helpers as h
    n = item['n']
    serve_t = item['serve_t'] - T0
    dead_t = item['dead_t'] - T0
    t_start = time.time()

    sheet_path = f'/tmp/g-ov-{n}.jpg'
    clip_path = f'/tmp/g-clip-{n}.mp4'
    n1, err1 = sr.sheet(VIDEO, max(0.0, dead_t - 3.5), 4.0, 3, 'full', sheet_path)
    overview_b64 = base64.standard_b64encode(open(sheet_path, 'rb').read()).decode()
    os.remove(sheet_path)

    clip_start, clip_dur = h.clip_window(serve_t, dead_t, pre=4.0, post=3.0)
    cmd = h.crop_clip_cmd(VIDEO, clip_start, clip_dur, CROP_4K, clip_path, crf=20)
    r_ff = subprocess.run(cmd, capture_output=True, text=True)
    if r_ff.returncode != 0 or not os.path.exists(clip_path):
        return {'n': n, 'near_team': item['near_team'], 'answer': None, 'call': 'unsure',
                'cost': 0.0, 'usage': None, 'secs': round(time.time() - t_start, 2),
                'error': f'ffmpeg_failed: {r_ff.stderr[:200]}'}
    clip_bytes = os.path.getsize(clip_path)
    clip_b64 = base64.standard_b64encode(open(clip_path, 'rb').read()).decode()
    os.remove(clip_path)

    kn = pr.knocks(VIDEO, max(0.0, dead_t - 2.5), 4.5)
    sys_prompt = pr.BRIEF.split('The tool `frames`')[0] + h.JSON_SUFFIX
    user_text = (
        f"The point starts at {serve_t:.2f} s and is over by {dead_t:.2f} s (that time can be 1 to 4 s late).\n"
        f"Sound events:\n{kn}\n\n"
        f"Attachment 1 (JPEG): full-court overview (640x360 tiles with 480px 4K grid, {n1} frames, {err1}).\n"
        f"Attachment 2 (MP4 with original audio): unshrunk 4K real-pixel crop (1280x720 at x=1280, y=640 of 3840x2160) "
        f"covering {clip_start:.2f} s to {clip_start + clip_dur:.2f} s ({clip_dur:.2f} s) at native 59.94 fps.\n"
        "Use both the video motion, the audio, the overview sheet (for near-side players and reactions), and the sound events.\n"
        "Return strict JSON only."
    )
    payload = h.gemini_request_body(sys_prompt, user_text, overview_b64, clip_b64, fps=fps, max_output_tokens=8192)
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
    api_key = os.environ['GEMINI_API_KEY'].strip()
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        'x-goog-api-key': api_key,
        'content-type': 'application/json',
    })

    usage = None; ans = None; err = None
    for k in range(5):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                resp = json.load(r)
                usage = h.gemini_usage(resp)
                txt = h.gemini_extract_text(resp)
                ans = h.parse_json(txt)
                if ans is None:
                    err = f'json_parse_failed: {txt[:200]}'
                else:
                    err = None
                break
        except urllib.error.HTTPError as e:
            body_err = e.read(300).decode('utf-8', 'replace')
            err = f'HTTP {e.code}: {body_err}'
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(30, 4 * (2 ** k)))
                continue
            break
        except Exception as e:
            err = f'{type(e).__name__}: {str(e)[:200]}'
            time.sleep(min(30, 4 * (k + 1)))

    secs = round(time.time() - t_start, 2)
    cost = h.gemini_cost_usd(model, usage)
    call = pr.winner(ans, item['near_team']) if ans else 'unsure'
    return {
        'n': n, 'near_team': item['near_team'], 'answer': ans, 'call': call,
        'cost': cost, 'usage': usage, 'secs': secs, 'error': err,
        'clip_bytes': clip_bytes, 'clip_dur': clip_dur, 'fps': fps, 'crop': CROP_4K,
    }


@app.cls(
    image=gpu_img,
    gpu='L4',
    cpu=4,
    memory=16384,
    timeout=1800,
    max_containers=1,
    volumes={'/vol': vol, '/hf': hf_vol},
)
class Qwen3VLBench:
    @modal.enter()
    def load(self):
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        t0 = time.time()
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(
            bh.QWEN_VL_MODEL,
            torch_dtype=torch.bfloat16,
            device_map='auto',
            attn_implementation='sdpa',
        )
        # Keep max_pixels >= 2560*1440 so unshrunk 4K crop sheets are never downscaled (Standing Order 12).
        self.processor = AutoProcessor.from_pretrained(
            bh.QWEN_VL_MODEL,
            min_pixels=256 * 28 * 28,
            max_pixels=2560 * 1440,
        )
        hf_vol.commit()
        self.load_secs = round(time.time() - t0, 2)

    @modal.method()
    def eval_one(self, item):
        import sys; sys.path.insert(0, '/root/hl')
        import torch
        from PIL import Image
        import serve_reader as sr, point_reader as pr, bench_pointend_helpers as h

        n = item['n']
        serve_t = item['serve_t'] - T0
        dead_t = item['dead_t'] - T0
        t_start = time.time()

        p1, p2 = f'/tmp/vl1-{n}.jpg', f'/tmp/vl2-{n}.jpg'
        n1, err1 = sr.sheet(VIDEO, max(0.0, dead_t - 3.5), 4.0, 3, 'full', p1)
        n2, err2 = sr.sheet(VIDEO, max(0.0, dead_t - 1.6), 1.6, 2.5, 'box', p2, box=CROP_4K)
        kn = pr.knocks(VIDEO, max(0.0, dead_t - 2.5), 4.5)

        img1 = Image.open(p1).convert('RGB')
        img2 = Image.open(p2).convert('RGB')
        os.remove(p1); os.remove(p2)

        sys_prompt = pr.BRIEF.split('The tool `frames`')[0] + h.JSON_SUFFIX
        user_text = (
            f"The point starts at {serve_t:.2f} s and is over by {dead_t:.2f} s (that time can be 1 to 4 s late).\n"
            f"Sound events:\n{kn}\n\n"
            f"Image 1: full overview (640x360 tiles with 480px 4K grid, {n1} frames, {err1}).\n"
            f"Image 2: unshrunk 4K crop ({n2} frames, {err2}).\n"
            "Return strict JSON only."
        )
        messages = [
            {'role': 'system', 'content': [{'type': 'text', 'text': sys_prompt}]},
            {'role': 'user', 'content': [
                {'type': 'image', 'image': img1},
                {'type': 'image', 'image': img2},
                {'type': 'text', 'text': user_text},
            ]},
        ]
        err = None; ans = None; usage = None
        try:
            inputs = self.processor.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                return_dict=True,
                return_tensors='pt',
            ).to(self.model.device)
            in_tok = int(inputs['input_ids'].shape[1])
            with torch.inference_mode():
                out_ids = self.model.generate(**inputs, max_new_tokens=512, do_sample=False)
            gen_ids = out_ids[:, in_tok:]
            out_tok = int(gen_ids.shape[1])
            txt = self.processor.batch_decode(gen_ids, skip_special_tokens=True)[0]
            usage = {'in': in_tok, 'out': out_tok, 'total': in_tok + out_tok}
            ans = h.parse_json(txt)
            if ans is None:
                err = f'json_parse_failed: {txt[:200]}'
        except Exception as e:
            err = f'{type(e).__name__}: {str(e)[:200]}'
        finally:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

        secs = round(time.time() - t_start, 2)
        cost = h.l4_cost_usd(secs)
        call = pr.winner(ans, item['near_team']) if ans else 'unsure'
        return {
            'n': n, 'near_team': item['near_team'], 'answer': ans, 'call': call,
            'cost': cost, 'usage': usage, 'secs': secs, 'error': err,
            'sheets': 2, 'crop': err2, 'gpu': 'L4', 'load_secs': self.load_secs,
        }


@app.local_entrypoint()
def main(
    model: str = 'gemini-3.8-flash',
    budget: float = 0.80,
    limit: int = 0,
    fps: float = 10.0,
    out: str = '',
    save_vol: bool = True,
):
    if model not in bh.SUPPORTED_MODELS:
        raise ValueError(f'unsupported model {model!r}; expected one of {bh.SUPPORTED_MODELS}')
    keys, truth = load_dataset.remote()
    if limit > 0:
        keys = keys[:limit]

    qwen_vl = Qwen3VLBench() if model == 'qwen3-vl-8b' else None
    rows = []; spent = 0.0; stopped_budget = False
    for item in keys:
        if spent >= budget:
            stopped_budget = True
            print(f'STOP budget cap reached: spent=${spent:.4f} >= ${budget:.2f} after {len(rows)} points', flush=True)
            break
        if model == 'qwen3.8-max':
            r = eval_qwen.remote(item)
        elif model == 'claude-sonnet-5-5':
            r = eval_sonnet.remote(item)
        elif model in bh.GEMINI_MODELS:
            r = eval_gemini.remote(item, model=model, fps=fps)
        else:
            r = qwen_vl.eval_one.remote(item)
        rows.append(r); spent += float(r.get('cost') or 0.0)
        t = truth[r['n']]
        tw = t.get('winner')
        tag = 'skip' if not t.get('is_point') else ('OK' if r['call'] == tw else ('UNS' if r['call'] not in ('A', 'B') else 'WRONG'))
        print(f"pt {r['n']:2d}/{len(keys)} | call={r['call']:7s} truth={str(tw):4s} {tag:5s} | ${r['cost']:.4f} (tot ${spent:.4f}) | {r['secs']:5.1f}s | {r.get('error') or ''}", flush=True)

    summary = bh.summarize(rows, truth)
    summary['model'] = model
    summary['stopped_budget'] = stopped_budget
    if model in bh.GEMINI_MODELS:
        summary['fps'] = fps
        summary['input_format'] = f'3840x2160 59.94 fps unshrunk 1280x720 crop MP4 (sampled {fps:g} fps) + audio + overview + knocks'
    elif model == 'qwen3-vl-8b':
        summary['hf_model'] = bh.QWEN_VL_MODEL
        summary['gpu'] = 'L4'
        summary['input_format'] = '3840x2160 59.94 fps unshrunk 1280x720 crop + overview + knocks (max_pixels=2560x1440)'

    result = {'summary': summary, 'rows': rows}
    if not out:
        out = f'/tmp/bench-{bh.model_slug(model)}.json'
    with open(out, 'w') as f:
        json.dump(result, f, indent=1)
    if save_vol and limit == 0:
        vp = save_results.remote(bh.volume_result_path(model), result)
        print(f'SAVED VOLUME: {vp}', flush=True)
    print(f'SAVED LOCAL:  {out}', flush=True)
    print('\nSUMMARY:', json.dumps(summary, indent=2), flush=True)
