"""Fetch licensed music tracks and 10 s previews directly onto the Modal store using Modal secret `epidemic-secret`.

deploy: modal deploy scripts/highlights/modal/epidemic.py
search: modal run scripts/highlights/modal/epidemic.py --action search --term "EDM deep bass" --bpm-min 120 --bpm-max 140
fetch:  modal run scripts/highlights/modal/epidemic.py --action fetch --track-id <id> --name bounce --plan scale
preview: modal run scripts/highlights/modal/epidemic.py --action preview --name bounce --plan scale

The Modal secret `epidemic-secret` holds `EPIDEMIC_API_KEY` (and optionally `EPIDEMIC_PLAN`, default `free`).
Free-plan tracks land under `/vol/assets/trial/`, which `fastreel.py` never reads and which never overwrite
production `/vol/assets/preview-<name>.m4a` clips. Only `plan="scale"` (or `"enterprise"`) lands in `/vol/assets/`.
"""
import importlib.util, json, modal, os

HERE = os.path.dirname(os.path.abspath(__file__))
HL = os.path.dirname(HERE)
APP = os.environ.get('EPIDEMIC_APP', 'kicksmash-epidemic')
app = modal.App(APP)
vol = modal.Volume.from_name('kicksmash-matches')
SECRET = modal.Secret.from_name('epidemic-secret')
# Put the shared client in `/root/hl/` and load via spec_from_file_location so `modal/epidemic.py` never shadows it.
image = (modal.Image.debian_slim(python_version='3.11')
         .apt_install('ffmpeg')
         .add_local_file(f'{HL}/epidemic.py', '/root/hl/epidemic.py'))


def _ep():
    path = '/root/hl/epidemic.py' if os.path.exists('/root/hl/epidemic.py') else f'{HL}/epidemic.py'
    spec = importlib.util.spec_from_file_location('epidemic_client', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@app.function(image=image, secrets=[SECRET], cpu=0.5, memory=512, timeout=120)
def search(term: str, bpm_min: int = 0, bpm_max: int = 0, vocal: str = 'NONE', limit: int = 20, min_seconds: int = 60):
    """Search Epidemic Sound without touching local secrets or the volume."""
    ep = _ep()
    key = os.environ.get('EPIDEMIC_API_KEY')
    if not key: raise RuntimeError('EPIDEMIC_API_KEY is not set in epidemic-secret')
    url = ep.search_url(term, bpm_min or None, bpm_max or None, vocal or None, limit)
    tracks = ep.usable(ep._get(url, key).get('tracks') or [], min_seconds)
    return [ep.line(t) for t in tracks]


@app.function(image=image, volumes={'/vol': vol}, secrets=[SECRET], cpu=1, memory=1024, timeout=300)
def fetch(track_id: str, name: str, plan: str = '', force: bool = False):
    """Fetch a track (mp3 + metadata json) and encode its 10 s preview directly into `/vol/assets`."""
    ep = _ep()
    safe = ep.safe_name(name)
    key = os.environ.get('EPIDEMIC_API_KEY')
    if not key: raise RuntimeError('EPIDEMIC_API_KEY is not set in epidemic-secret')
    effective_plan = (plan or os.environ.get('EPIDEMIC_PLAN') or 'free').lower()
    vol.reload()
    out = ep.fetch(track_id, safe, '/vol/assets', key, effective_plan, preview=True, force=force)
    vol.commit()
    meta = {}
    side = out[:-4] + '.json'
    if os.path.exists(side):
        with open(side) as f: meta = json.load(f)
    return {'track': out, 'preview': ep.preview_place('/vol/assets', safe, effective_plan), 'meta': meta}


@app.function(image=image, volumes={'/vol': vol}, cpu=1, memory=1024, timeout=120)
def preview(name: str, plan: str = 'scale'):
    """Rebuild `preview-<name>.m4a` on `/vol/assets` from an already fetched `.mp3` and `.json` with zero API calls."""
    ep = _ep()
    safe = ep.safe_name(name)
    vol.reload()
    src = ep.place('/vol/assets', safe, plan)
    if not os.path.exists(src): raise FileNotFoundError(f'missing track: {src}')
    meta = {}
    side = src[:-4] + '.json'
    if os.path.exists(side):
        with open(side) as f: meta = json.load(f)
    out = ep.preview_place('/vol/assets', safe, 'free' if meta.get('may_publish') is False else plan)
    ep.make_preview(src, out, drop=meta.get('drop'), length=meta.get('length'))
    vol.commit()
    return {'preview': out, 'drop': meta.get('drop'), 'bpm': meta.get('bpm'), 'may_publish': bool(meta.get('may_publish'))}


@app.function(image=image, volumes={'/vol': vol}, secrets=[SECRET], cpu=1, memory=1024, timeout=300)
def audition(term: str, bpm_min: int = 0, bpm_max: int = 0, vocal: str = 'NONE', count: int = 6, min_seconds: int = 60, seconds: int = 10):
    """Build up to `count` 10 s stream audition clips in `/vol/assets/audition/` without calling `/download`."""
    ep = _ep()
    key = os.environ.get('EPIDEMIC_API_KEY')
    if not key: raise RuntimeError('EPIDEMIC_API_KEY is not set in epidemic-secret')
    vol.reload()
    res = ep.audition_search(
        term,
        '/vol/assets',
        key,
        bpm_min=bpm_min or None,
        bpm_max=bpm_max or None,
        vocal=vocal or None,
        count=count,
        min_seconds=min_seconds,
        seconds=seconds,
    )
    vol.commit()
    return res


@app.local_entrypoint()
def main(action: str = 'search', term: str = '', track_id: str = '', name: str = '', plan: str = '', bpm_min: int = 0, bpm_max: int = 0, count: int = 6, force: bool = False):
    if action == 'search':
        if not term: raise SystemExit('search requires --term')
        for row in search.remote(term, bpm_min=bpm_min, bpm_max=bpm_max): print(row)
    elif action == 'audition':
        if not term: raise SystemExit('audition requires --term')
        print(json.dumps(audition.remote(term, bpm_min=bpm_min, bpm_max=bpm_max, count=count), indent=1))
    elif action == 'fetch':
        if not track_id or not name: raise SystemExit('fetch requires --track-id and --name')
        print(json.dumps(fetch.remote(track_id, name, plan=plan, force=force), indent=1))
    elif action == 'preview':
        if not name: raise SystemExit('preview requires --name')
        print(json.dumps(preview.remote(name, plan=plan or 'scale'), indent=1))
    else:
        raise SystemExit(f'unknown action {action!r}; choose search, fetch, preview, or audition')
