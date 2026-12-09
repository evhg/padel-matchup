"""Music for the reels from the Epidemic Sound API (the owner, 7 December 2026: "add epidemic api for royalty free
soundtracks, 11labs is only good for voiceovers"). Search the catalogue, read a track's beats and its best part, and
fetch the track into the store's assets, where the reel job finds it by name (fastreel.py `track_of`).

usage: epidemic.py search "<words>" [bpm_min bpm_max]          a list: id, title, artists, tempo, length, moods
       epidemic.py get <trackId> <name> <dir> [--preview]      <dir>/kicksmash-music-<name>.mp3 and its .json
       epidemic.py preview <name> <dir>                        <dir>/preview-<name>.m4a from an existing .mp3
The API: https://api.epidemicsound.com, `Authorization: Bearer $EPIDEMIC_API_KEY` (developers.epidemicsound.com;
the specification is docs/openapi/spec.yaml there). Every `download` call that returns a track counts as one download,
a repeat too, so `get` asks once and keeps the file.

THE LICENCE DECIDES WHERE A TRACK MAY GO. The Free plan is for a prototype: 25 music downloads in all, no licence, and
a track from it may not be published. A paid plan (Scale) carries the licence for the app and its players. So `get`
writes the plan into the track's .json, and `place` puts a track of the Free plan in <dir>/trial/, which the reel job
never reads. Only EPIDEMIC_PLAN=scale (or enterprise) puts a track where a reel can use it.
Nothing here prints the key."""
import json, os, subprocess, sys, time, urllib.parse, urllib.request

API = 'https://api.epidemicsound.com/v0'
PAID = ('scale', 'enterprise')


def search_url(term, bpm_min=None, bpm_max=None, vocal='NONE', limit=20):
    """The address of a search: words in the player's own language (the API's search is semantic), an optional tempo
    range, and no sung voice by default (a reel carries the sound of the match). Pure."""
    q = [('term', term), ('limit', str(max(1, min(int(limit), 60)))), ('sort', 'Relevance')]
    if bpm_min: q.append(('bpmMin', str(int(bpm_min))))
    if bpm_max: q.append(('bpmMax', str(int(bpm_max))))
    if vocal: q.append(('vocalType', vocal))
    return f'{API}/tracks/search?' + urllib.parse.urlencode(q)


def usable(tracks, seconds=0):
    """The tracks of a search answer that a reel can carry: at least `seconds` long and not explicit. Epidemic Sound sets
    `isPreviewOnly: true` on search results even when downloadable (known API issue), so that flag is ignored. The order
    of the answer (its relevance) stays. Pure."""
    return [t for t in tracks if (t.get('length') or 0) >= seconds and not t.get('isExplicit')]


def line(t):
    """One track as one line of text. Pure."""
    who = ', '.join(a if isinstance(a, str) else a.get('name', '') for a in t.get('mainArtists') or [])
    return f"{t['id']}  {t.get('title', '')} - {who}  {t.get('bpm', '?')} bpm  {t.get('length', '?')} s  " + ', '.join(m['name'] for m in t.get('moods') or [])


def tempo_of(beats):
    """Beats a minute from the API's beat times (the median gap of the beats; None with fewer than four). Pure."""
    ts = sorted(b['time'] for b in beats or [])
    gaps = sorted(b - a for a, b in zip(ts, ts[1:]) if b - a > 0.05)
    return round(60.0 / gaps[len(gaps) // 2], 1) if len(gaps) >= 3 else None


def drop_of(beats, highlights):
    """Where the reel's first cut lands in the track: the start of its best part (the API's "highlights": the most
    used section, where `from`/`to` are milliseconds and `duration` is seconds), moved to the nearest beat. None when
    the API names no part. Pure."""
    if not highlights: return None
    start = min(highlights, key=lambda h: -(h.get('duration') or 0))['from'] / 1000.0
    ts = [b['time'] for b in beats or []]
    return round(min(ts, key=lambda t: abs(t - start)), 2) if ts else round(start, 2)


def safe_name(name):
    """Letters, digits and '-' only, lowercase; raises ValueError when empty. Pure."""
    safe = ''.join(c for c in (name or '').lower() if c.isalnum() or c == '-')
    if not safe: raise ValueError('a track needs a name of letters, digits or "-"')
    return safe


def place(folder, name, plan):
    """The file of a fetched track: the reel job's own folder only for a paid plan; a Free-plan track goes to trial/,
    which no reel reads. Pure."""
    safe = safe_name(name)
    return os.path.join(folder if (plan or '').lower() in PAID else os.path.join(folder, 'trial'), f'kicksmash-music-{safe}.mp3')


def preview_place(folder, name, plan):
    """The 10-second preview file for the match page's "Hear" button: paid plan in `folder`, Free plan in `folder`/trial/. Pure."""
    safe = safe_name(name)
    return os.path.join(folder if (plan or '').lower() in PAID else os.path.join(folder, 'trial'), f'preview-{safe}.m4a')


def preview_cmd(src, out, drop=None, seconds=10, length=None):
    """ffmpeg command for a normalized, faded preview clip starting near `drop`. Pure."""
    secs = max(1.0, float(seconds))
    start = max(0.0, float(drop)) if drop is not None else 0.0
    if length is not None and float(length) > 0:
        start = min(start, max(0.0, float(length) - secs))
    fade_out = max(0.0, secs - 1.0)
    af = f'loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=in:st=0:d=0.3,afade=t=out:st={fade_out:.2f}:d=1.0'
    return ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-ss', f'{start:.2f}', '-t', f'{secs:.2f}', '-i', src, '-vn',
            '-af', af, '-ar', '48000', '-ac', '2', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', out]


def make_preview(src, out, drop=None, seconds=10, length=None):
    """Encode a 10-second `.m4a` preview atomically via a `.part.m4a` sibling so ffmpeg keeps the MP4 muxer."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = out[:-4] + '.part.m4a' if out.endswith('.m4a') else out + '.part.m4a'
    r = subprocess.run(preview_cmd(src, tmp, drop=drop, seconds=seconds, length=length), capture_output=True, text=True)
    if r.returncode != 0:
        try: os.remove(tmp)
        except OSError: pass
        raise RuntimeError(f'preview failed: {(r.stdout + r.stderr)[-800:]}')
    os.replace(tmp, out)
    return out


def resolve_track(name, assets, fallback, beat_fn, dur_fn, allow_trial=False):
    """Resolve `name` inside `assets` to `(rel_filename, env)` for music.py.

    Order:
      1. Paid/licensed `kicksmash-music-<name>.mp3` in `assets/` (`may_publish` not False).
      2. When `allow_trial=True` (private non-commercial prototype reels; public `share.mp4` uses match sound only):
         `trial/kicksmash-music-<name>.mp3` or a `may_publish: false` `.mp3` in `assets/`.
      3. Legacy `kicksmash-music-<name>.m4a` in `assets/`.
      4. `fallback`.
    Clamps `DROP` when needed so `music.py`'s 8-bar loop fits inside the track."""
    try: safe = safe_name(name)
    except ValueError: return fallback

    candidates = [(f'kicksmash-music-{safe}.mp3', False)]
    if allow_trial:
        candidates.append((f'trial/kicksmash-music-{safe}.mp3', True))
    candidates.append((f'kicksmash-music-{safe}.m4a', False))

    has_root_mp3 = os.path.exists(os.path.join(assets, f'kicksmash-music-{safe}.mp3'))
    for cand, is_trial_dir in candidates:
        path = os.path.join(assets, cand)
        if not os.path.exists(path): continue
        meta = {}; side = f'{path[:-4]}.json'
        if os.path.exists(side) and (cand.endswith('.mp3') or not has_root_mp3):
            with open(side) as sf: meta = json.load(sf)
            if meta.get('may_publish') is False and not allow_trial:
                continue
        if is_trial_dir and not allow_trial:
            continue
        drop, bpm = meta.get('drop'), meta.get('bpm')
        if drop is None or not bpm:
            b_drop, b_bpm = beat_fn(path)
            if drop is None: drop = b_drop
            if not bpm: bpm = b_bpm
        raw_dur = dur_fn(path)
        dur = float(raw_dur if raw_dur is not None else (meta.get('length') or 0))
        loop_s = 8 * 4 * (60.0 / float(bpm))
        if dur > 0 and float(drop) + loop_s > dur - 1.0:
            drop = round(max(0.0, dur - loop_s - 1.0), 2)
        env = {'DROP': str(drop), 'BPM': str(bpm), 'BARS': '8'}
        if dur > 120: env['SECTION'] = '8'
        return cand, env
    return fallback


def first_track(meta):
    """One track dict from /tracks/metadata, which returns a JSON list (or a dict in older shapes). Pure."""
    if isinstance(meta, list): return meta[0] if meta else {}
    if isinstance(meta, dict): return (meta.get('tracks') or [meta])[0]
    return {}


def audition_dir(folder):
    """Directory holding temporary 10-second Epidemic Sound stream auditions under `folder`. Pure."""
    return os.path.join(folder, 'audition')


def slug_for(track_id, title=''):
    """URL-safe lowercase slug matching `^[a-z0-9][a-z0-9-]{0,63}$` for an audition clip. Pure."""
    import re
    tid = re.sub(r'[^a-z0-9]+', '-', str(track_id or '').lower()).strip('-')
    tpart = re.sub(r'[^a-z0-9]+', '-', str(title or '').lower()).strip('-')
    if tpart and tid:
        keep_t = max(0, 63 - len(tid))
        tpart = tpart[:keep_t].strip('-')
        raw = f'{tpart}-{tid}' if tpart else tid
    else:
        raw = tpart or tid
    raw = re.sub(r'-+', '-', raw).strip('-')[:64].strip('-')
    if not raw or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', raw):
        raise ValueError('audition slug needs letters or digits')
    return raw


def audition_place(folder, slug):
    """Path to one 10-second audition `.m4a` file inside `audition/`. Pure."""
    return os.path.join(audition_dir(folder), f'{safe_name(slug)}.m4a')


def _get(path_or_url, key):
    url = path_or_url if path_or_url.startswith('http') else API + path_or_url
    with urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': f'Bearer {key}', 'Accept': 'application/json'}), timeout=60) as r:
        return json.load(r)


def stream_url(track_id, key):
    """Fetch temporary HLS `.m3u8` stream URL (`100` Free credits vs `1,000` for `/download`)."""
    return _get(f'/tracks/{track_id}/stream', key)['url']


def audition_clip(track_id, slug, folder, key, drop=None, length=None, seconds=10, track_meta=None):
    """Encode a 10 s normalised audition `.m4a` via `/tracks/{id}/stream` (never calls `/download`)."""
    safe = safe_name(slug)
    out = audition_place(folder, safe)
    side = out[:-4] + '.json'
    if os.path.exists(out) and os.path.exists(side):
        with open(side, encoding='utf-8') as sf:
            return {**json.load(sf), 'cached': True}
    t = dict(track_meta or {})
    if not t:
        meta = _get('/tracks/metadata?' + urllib.parse.urlencode({'trackId': track_id}), key)
        t = dict(first_track(meta))
    beats = _get(f'/tracks/{track_id}/beats', key).get('beats') or []
    hi = _get(f'/tracks/{track_id}/highlights', key).get('highlights') or []
    if drop is None:
        drop = drop_of(beats, hi)
    if length is None:
        length = t.get('length')
    hls_url = stream_url(track_id, key)
    make_preview(hls_url, out, drop=drop, seconds=seconds, length=length)
    moods = [m.get('name') if isinstance(m, dict) else str(m) for m in (t.get('moods') or [])]
    artists = [a.get('name') if isinstance(a, dict) else str(a) for a in (t.get('mainArtists') or [])]
    info = {
        'slug': safe,
        'id': str(track_id),
        'title': t.get('title') or '',
        'artists': [a for a in artists if a],
        'bpm': tempo_of(beats) or t.get('bpm'),
        'length': t.get('length'),
        'drop': drop,
        'moods': [m for m in moods if m],
        'seconds': int(seconds),
        'source': 'epidemic sound stream audition',
        'may_publish': False,
        'created': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp_side = side + '.tmp'
    with open(tmp_side, 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=1)
    os.replace(tmp_side, side)
    return info


def audition_search(term, folder, key, bpm_min=None, bpm_max=None, vocal='NONE', count=6, min_seconds=60, seconds=10):
    """Search Epidemic Sound and build up to `count` (1-10) 10 s audition `.m4a` clips + `index.json` via `/stream`."""
    n = max(1, min(int(count), 10))
    url = search_url(term, bpm_min, bpm_max, vocal, limit=max(20, n * 3))
    tracks = usable(_get(url, key).get('tracks') or [], min_seconds)[:n]
    clips = []
    for t in tracks:
        tid = t.get('id')
        if not tid:
            continue
        slug = slug_for(tid, t.get('title') or '')
        clips.append(audition_clip(tid, slug, folder, key, length=t.get('length'), seconds=seconds, track_meta=t))
    adir = audition_dir(folder)
    os.makedirs(adir, exist_ok=True)
    idx_path = os.path.join(adir, 'index.json')
    idx_tmp = idx_path + '.tmp'
    fresh = sum(1 for c in clips if not c.get('cached'))
    doc = {
        'term': term,
        'count': len(clips),
        'credits_est': fresh * 100,
        'updated': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'clips': clips,
    }
    with open(idx_tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, indent=1)
    os.replace(idx_tmp, idx_path)
    return {'term': term, 'count': len(clips), 'credits_est': fresh * 100, 'clips': clips}


def fetch(track_id, name, folder, key, plan, preview=False, force=False):
    """One track into `folder`: the file (mp3, high quality) and a .json beside it with what the job and a later
    reader need (id, title, artists, isrc, length, tempo, drop, plan, time), plus a 10 s preview when `preview` is true.
    One download call. Pass `force=True` to replace an existing track file with a new track_id. Returns the file's path."""
    out = place(folder, name, plan); os.makedirs(os.path.dirname(out), exist_ok=True)
    side = out[:-4] + '.json'
    prev = preview_place(folder, name, plan) if preview else None
    if not force and os.path.exists(out):
        if preview:
            meta = {}
            if os.path.exists(side):
                with open(side) as sf: meta = json.load(sf)
            eff = 'free' if meta.get('may_publish') is False else plan
            prev = preview_place(folder, name, eff)
            if not os.path.exists(prev): make_preview(out, prev, drop=meta.get('drop'), length=meta.get('length'))
        return out       # a second call would count as a second download
    meta = _get('/tracks/metadata?' + urllib.parse.urlencode({'trackId': track_id}), key)
    t = first_track(meta)
    beats = _get(f'/tracks/{track_id}/beats', key).get('beats') or []
    hi = _get(f'/tracks/{track_id}/highlights', key).get('highlights') or []
    link = _get(f'/tracks/{track_id}/download?format=mp3&quality=high', key)['url']
    with urllib.request.urlopen(link, timeout=300) as r, open(out + '.part', 'wb') as f: f.write(r.read())
    os.replace(out + '.part', out)
    info = {'source': 'epidemic sound', 'id': track_id, 'title': t.get('title'), 'artists': t.get('mainArtists'), 'isrc': t.get('isrc'),
            'length': t.get('length'), 'bpm': tempo_of(beats) or t.get('bpm'), 'drop': drop_of(beats, hi),
            'plan': (plan or 'free').lower(), 'may_publish': (plan or '').lower() in PAID,
            'fetched': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    with open(side + '.tmp', 'w') as f: json.dump(info, f, indent=1)
    os.replace(side + '.tmp', side)
    if preview: make_preview(out, prev, drop=info['drop'], length=info.get('length'))
    return out


if __name__ == '__main__':
    plan = os.environ.get('EPIDEMIC_PLAN', 'free')
    if len(sys.argv) == 4 and sys.argv[1] == 'preview':
        src = place(sys.argv[3], sys.argv[2], plan); side = src[:-4] + '.json'
        if not os.path.exists(src): sys.exit(f'missing track: {src}')
        meta = {}
        if os.path.exists(side):
            with open(side) as sf: meta = json.load(sf)
        eff = 'free' if meta.get('may_publish') is False else plan
        print(make_preview(src, preview_place(sys.argv[3], sys.argv[2], eff), drop=meta.get('drop'), length=meta.get('length')))
        sys.exit(0)
    key = os.environ.get('EPIDEMIC_API_KEY')
    if not key: sys.exit('EPIDEMIC_API_KEY is not set')
    if len(sys.argv) >= 3 and sys.argv[1] == 'search':
        r = _get(search_url(sys.argv[2], *(sys.argv[3:5] if len(sys.argv) >= 5 else ())), key)
        for t in usable(r.get('tracks') or [], 60): print(line(t))
    elif len(sys.argv) in (4, 5, 7) and sys.argv[1] == 'audition':
        cnt = int(sys.argv[4]) if len(sys.argv) >= 5 else 6
        bmin, bmax = (int(sys.argv[5]), int(sys.argv[6])) if len(sys.argv) == 7 else (None, None)
        print(json.dumps(audition_search(sys.argv[2], sys.argv[3], key, bpm_min=bmin, bpm_max=bmax, count=cnt), indent=1))
    elif len(sys.argv) in (5, 6, 7) and sys.argv[1] == 'get' and all(a in ('--preview', '--force') for a in sys.argv[5:]):
        print(fetch(sys.argv[2], sys.argv[3], sys.argv[4], key, plan, preview='--preview' in sys.argv[5:], force='--force' in sys.argv[5:]))
    else: sys.exit(__doc__)
