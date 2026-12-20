"""Music for the reels from the Epidemic Sound MCP server, with the owner's own account (the owner, 20 Dec 2026:
Epidemic Sound is approved for public posts). epidemic.py (the partner REST API) stays as it is: the key of the
owner's account works only here.

usage: epidemic_mcp.py tools                                  the tools of the server and their contracts (JSON)
       epidemic_mcp.py search "<words>" [bpm_min bpm_max]     one line a track: id, title, artists, BPM, length
       epidemic_mcp.py get <recordingId> <name> <dir> [MP3|WAV]   <dir>/kicksmash-music-<name>.<ext> and its .json
       epidemic_mcp.py edit <recordingId> <seconds> <name> <dir> [MP3|WAV]   the first edit of a job to that length
       epidemic_mcp.py ready <name> <seconds> <dir>          a catalogue track (music_catalogue.json) as a ready edit:
                                                              from <dir> when it is there, else one edit download

The server: POST https://www.epidemicsound.com/a/mcp-service/mcp, JSON-RPC 2.0 (initialize, notifications/initialized,
tools/list, tools/call), `Authorization: Bearer <key>`; the answer is an event stream of `data: {...}` lines (or plain
JSON). The key comes from EPIDEMIC_SOUND_MCP_API_KEY, else from ~/.config/kicksmash/epidemic-mcp.env. It stays inside
the process: nothing here prints it, writes it to a file, or puts it in an error message.

Every download counts on the owner's account, so `get` and `edit` keep the file and ask again only with force=True.
A RETRY_LATER answer is waited out (the time the server names, at most RETRY_MAX_S) and tried again.
Each fetched file has a record beside it (<file>.json): track id, title, artists, BPM, length, the licence source
"Epidemic Sound, owner's account", the date, and for an edit the length asked and the id of the original.
The record also carries the keys that epidemic.resolve_track reads (bpm, drop, may_publish)."""
import glob, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timezone

URL = 'https://www.epidemicsound.com/a/mcp-service/mcp'
KEY_ENV = 'EPIDEMIC_SOUND_MCP_API_KEY'
KEY_FILE = os.path.expanduser('~/.config/kicksmash/epidemic-mcp.env')
LICENCE = "Epidemic Sound, owner's account"
RETRY_MAX_S = 120
EDIT_MAX_S = 300


class Error(RuntimeError):
    """An answer of the server that is an error (its text, never the key)."""


class RetryLater(Error):
    def __init__(self, msg, seconds):
        super().__init__(msg); self.seconds = seconds


def _wjson(path, obj):
    with open(path, 'w') as f: json.dump(obj, f, indent=1)


def _rjson(path):
    with open(path) as f: return json.load(f)


def read_key(env=os.environ, path=KEY_FILE):
    """The key: the environment first, else the line KEY=... of the file. None when neither has it."""
    if env.get(KEY_ENV): return env[KEY_ENV].strip()
    try:
        with open(path) as fh: lines = fh.read().splitlines()
        for ln in lines:
            ln = ln.strip()
            if ln.startswith('export '): ln = ln[7:].strip()
            if ln.startswith(KEY_ENV + '='): return ln.split('=', 1)[1].strip().strip('"').strip("'") or None
    except OSError: return None
    return None


def parse_stream(text):
    """The JSON-RPC messages of an answer: the `data:` lines of an event stream, or one plain JSON body. Pure."""
    t = (text or '').strip()
    if not t: return []
    if t[0] in '{[':
        v = json.loads(t); return v if isinstance(v, list) else [v]
    out, buf = [], []
    for ln in t.splitlines() + ['']:
        if ln.startswith('data:'): buf.append(ln[5:].lstrip())
        elif not ln.strip() and buf:
            s = '\n'.join(buf); buf = []
            if s.strip(): out.append(json.loads(s))
    return out


def retry_seconds(text, default=10.0):
    """The wait that a RETRY_LATER answer names ("retry after 12 seconds", "retryAfter": 12, 1500 ms), capped. Pure."""
    s = str(text)
    m = re.search(r'retry[_ -]?after(?:[_ -]?seconds)?["\']?\s*[:=]?\s*"?(\d+(?:\.\d+)?)\s*(ms|milliseconds|seconds|sec|s\b)?', s, re.I) or \
        re.search(r'(\d+(?:\.\d+)?)\s*(ms|milliseconds|s|sec|seconds)\b', s, re.I)
    if not m: return default
    v = float(m.group(1)); unit = (m.group(2) or 's').lower()
    if unit.startswith('m'): v /= 1000.0
    return max(0.5, min(RETRY_MAX_S, v))


def tool_payload(result):
    """The useful part of a tools/call result: structuredContent, else the JSON of its first text item, else the text.
    Raises Error (or RetryLater) when the result says it is an error. Pure."""
    if not isinstance(result, dict): return result
    texts = [c.get('text', '') for c in result.get('content') or [] if isinstance(c, dict) and c.get('type') == 'text']
    body = result.get('structuredContent')
    if body is None and texts:
        try: body = json.loads(texts[0])
        except ValueError: body = texts[0]
    blob = json.dumps(body) if not isinstance(body, str) else body
    if result.get('isError') or (isinstance(body, dict) and (body.get('error') or body.get('errors'))):
        if 'RETRY_LATER' in blob.upper() or 'RETRY LATER' in blob.upper(): raise RetryLater(blob[:600], retry_seconds(blob))
        raise Error(blob[:800])
    if isinstance(body, dict) and str(body.get('status', '')).upper() == 'RETRY_LATER': raise RetryLater(blob[:600], retry_seconds(blob))
    return body


def http_transport(url, headers, body, timeout=120):
    """POST body to url -> (status, text). The signed headers stay in this call."""
    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')


class Client:
    """One connection to the MCP server. transport(url, headers, body) -> (status, text): the real one is
    http_transport; the tests give a fake one. sleep is time.sleep (the tests give a fake one)."""

    def __init__(self, key=None, transport=http_transport, url=URL, sleep=time.sleep):
        self._key = key if key is not None else read_key()
        if not self._key: raise Error(f'no key: set {KEY_ENV} or write it into {KEY_FILE}')
        self.transport, self.url, self.sleep = transport, url, sleep; self.n = 0; self.ready = False; self.waited_s = 0.0
        self.notes = []          # what the server said beyond the data (instructions, messages about the plan)

    def _post(self, msg):
        h = {'Authorization': f'Bearer {self._key}', 'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        st, text = self.transport(self.url, h, json.dumps(msg).encode())
        if st == 401 or st == 403: raise Error(f'HTTP {st}: the key is not accepted ({(text or "")[:200]})')
        if st == 429: raise RetryLater(f'HTTP 429 {(text or "")[:200]}', retry_seconds(text))
        if st >= 400: raise Error(f'HTTP {st}: {(text or "")[:400]}')
        return parse_stream(text)

    def rpc(self, method, params=None):
        self.n += 1; msg = {'jsonrpc': '2.0', 'id': self.n, 'method': method, 'params': params or {}}
        for m in self._post(msg):
            if m.get('id') != self.n: continue
            if 'error' in m:
                e = m['error']; txt = json.dumps(e)
                if 'RETRY_LATER' in txt.upper(): raise RetryLater(txt[:600], retry_seconds(txt))
                raise Error(txt[:800])
            return m.get('result')
        raise Error(f'no answer to {method}')

    def start(self):
        if self.ready: return
        r = self.rpc('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'kicksmash-reel', 'version': '1'}})
        if isinstance(r, dict) and r.get('instructions'): self.notes.append({'instructions': r['instructions']})
        self._post({'jsonrpc': '2.0', 'method': 'notifications/initialized'}); self.ready = True

    def tools(self):
        self.start(); return (self.rpc('tools/list') or {}).get('tools', [])

    def call(self, name, args, tries=6):
        """A tool call; RETRY_LATER is waited out, up to `tries` times."""
        self.start()
        for i in range(tries):
            try: return tool_payload(self.rpc('tools/call', {'name': name, 'arguments': args}))
            except RetryLater as e:
                if i == tries - 1: raise
                self.notes.append({'retry_later': str(e)[:300], 'wait_s': e.seconds}); self.sleep(e.seconds); self.waited_s += e.seconds

    # ---- the tools a reel needs
    def search(self, term, bpm=None, seconds=None, vocals=('NO_VOCALS',), genres=None, moods=None, limit=20, extra=None):
        """SearchRecordings -> the list of recordings (dicts). bpm=(min, max); seconds=(min, max) of the length."""
        q = {'term': term}
        f = search_filter(bpm, seconds, vocals, genres, moods)
        args = {'query': q, 'first': limit}
        if f: args['filter'] = f
        if extra: args.update(extra)
        return recordings(self.call('SearchRecordings', args))

    def download_link(self, rec_id, file_type='MP3'):
        r = self.call('DownloadRecording', {'id': rec_id, 'options': {'fileType': file_type, 'stemType': 'FULL'}})
        return find_url(r), r

    def edit_job(self, rec_id, seconds, file_type='MP3', force=True, max_results=5, regions=None, poll_s=5.0, max_wait_s=600, clock=time.time):
        """EditRecording to `seconds` (at most EDIT_MAX_S) and wait for the job -> (job id, the edits: each with its id,
        duration in ms, low-quality preview link and audioRegions). No download yet: the edits are free to look at."""
        if not 0 < seconds <= EDIT_MAX_S: raise Error(f'an edit is 1 to {EDIT_MAX_S} s long, not {seconds}')
        inp = {'targetDurationMs': int(round(seconds * 1000)), 'downloadAudioFormat': file_type, 'forceDuration': bool(force),
               'maxResults': int(max_results), 'skipStems': True}
        if regions: inp['requiredRegionsAtOffsets'] = regions
        job = self.call('EditRecording', {'id': rec_id, 'input': inp})
        jid = find_key(job, ('jobId', 'id')); t0 = clock()
        while True:
            st = self.call('PollEditRecordingJob', {'id': jid})
            s = str(find_key(st, ('status',)) or '').upper()
            if s == 'COMPLETED': return jid, edits_of(st)
            if s == 'FAILED': raise Error(f'the edit failed: {json.dumps(st)[:400]}')
            if clock() - t0 > max_wait_s: raise Error('the edit took too long')
            self.sleep(poll_s)

    def current_edit(self, job_id, edit):
        """The edit of the job as the server lists it now: an edit id from an earlier poll can be gone ("Edit not
        found") while the same edit (the same audioRegions and length) is listed under a new id."""
        def sig(e): return (e.get('durationMs'), json.dumps(e.get('audioRegions'), sort_keys=True))
        eds = edits_of(self.call('PollEditRecordingJob', {'id': job_id}))
        same = [e for e in eds if sig(e) == sig(edit)]
        if not same: raise Error('the edit is no longer listed by its job: make the job again')
        return same[0]

    def edit_download_link(self, job_id, edit_id):
        r = self.call('DownloadRecordingEdit', {'jobId': job_id, 'editId': edit_id})
        return find_url(r), r


def search_filter(bpm=None, seconds=None, vocals=None, genres=None, moods=None):
    """The filter of a search (the field names of the SearchRecordings contract). Pure."""
    f = {}
    if bpm: f['bpm'] = {'min': int(bpm[0]), 'max': int(bpm[1])}
    if seconds: f['durationMS'] = {'min': int(seconds[0] * 1000), 'max': int(seconds[1] * 1000)}
    if vocals: f['vocalTypes'] = {'any': list(vocals)}
    if genres: f['genreSlugs'] = {'any': list(genres)}
    if moods: f['moodAdvancedSlugs'] = {'any': list(moods)}
    return f


def edits_of(body):
    """The edits of a COMPLETED poll answer. Pure."""
    if isinstance(body, dict):
        if isinstance(body.get('edits'), list): return body['edits']
        for v in body.values():
            r = edits_of(v)
            if r: return r
    return []


def find_key(obj, keys):
    """The first value of one of `keys` anywhere in obj (depth first). Pure."""
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and not isinstance(obj[k], (dict, list)): return obj[k]
        for v in obj.values():
            r = find_key(v, keys)
            if r is not None: return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, keys)
            if r is not None: return r
    return None


def find_url(obj):
    """The signed link in an answer (the first https address). Pure."""
    s = json.dumps(obj) if not isinstance(obj, str) else obj
    m = re.search(r'https://[^\s"\'<>]+', s)
    if not m: raise Error(f'no link in the answer: {s[:300]}')
    return m.group(0).replace('\\u0026', '&')


def _node(r):
    if not isinstance(r, dict): return r
    r = r.get('node', r)
    return r.get('recording', r) if isinstance(r.get('recording'), dict) else r


def recordings(body):
    """The recordings of a search answer: data.recordings.nodes[].recording (other nestings too). Pure."""
    if isinstance(body, list): return [_node(r) for r in body]
    if not isinstance(body, dict): return []
    for k in ('data', 'recordings', 'nodes', 'edges', 'items', 'results'):
        v = body.get(k)
        if isinstance(v, list): return [_node(r) for r in v]
        if isinstance(v, dict):
            r = recordings(v)
            if r: return r
    return []


def find_dict(obj, key):
    """The first dict under `key` anywhere in obj. Pure."""
    if isinstance(obj, dict):
        if isinstance(obj.get(key), dict): return obj[key]
        for v in obj.values():
            r = find_dict(v, key)
            if r is not None: return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_dict(v, key)
            if r is not None: return r
    return None


def page_end(body):
    """pageInfo.endCursor of a search answer when there is a next page, else None. Pure."""
    pi = find_dict(body, 'pageInfo') or {}
    return pi.get('endCursor') if pi.get('hasNextPage') else None


def summary(r):
    """The facts of one recording that a reel needs. Pure."""
    af = r.get('audioFile') or {}
    ms = af.get('durationInMilliseconds') or r.get('durationInMilliseconds') or r.get('durationMs')
    names = [c['artist']['name'] for c in r.get('credits') or [] if c.get('role') == 'MAIN_ARTIST' and (c.get('artist') or {}).get('name')]
    def slugs(k): return [g.get('slug') or g.get('displayName') for g in r.get(k) or [] if isinstance(g, dict)]
    return {'id': r.get('id'), 'title': r.get('title'), 'artists': list(dict.fromkeys(names)), 'bpm': r.get('bpm'),
            'seconds': round(ms / 1000.0, 2) if isinstance(ms, (int, float)) else None,
            'genres': slugs('genres'), 'moods': slugs('moods') + slugs('moodsAdvanced'), 'vocals': r.get('vocalType'),
            'explicit': bool(r.get('isExplicit')), 'stems': [x.get('type') for x in r.get('stems') or []],
            'preview': af.get('lqmp3Url'), 'waveform': af.get('waveformUrl')}


def es_name(url):
    """The file name that the signed link gives (response-content-disposition, ES_...), or None. Pure."""
    import urllib.parse
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get('response-content-disposition') or []
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', urllib.parse.unquote(q[0])) if q else None
    return m.group(1) if m else None


def safe_name(name):
    n = re.sub(r'[^a-z0-9-]+', '-', str(name).lower()).strip('-')
    if not n: raise ValueError(f'bad name {name!r}')
    return n


def fetch_file(url, out, opener=urllib.request.urlopen, timeout=300):
    """A signed link -> out (atomic: a .part file first). The link carries its own signature: no key is sent."""
    tmp = out + '.part'
    with opener(urllib.request.Request(url), timeout=timeout) as r, open(tmp, 'wb') as f:
        while True:
            b = r.read(1 << 20)
            if not b: break
            f.write(b)
    if os.path.getsize(tmp) < 1000: os.remove(tmp); raise Error('the file is too small: not a track')
    os.replace(tmp, out); return out


def record(facts, file, edit_of=None, edit_seconds=None, when=None):
    """The record beside a fetched file (<file>.json): what it is and where its licence comes from. Pure but for the write."""
    rec = {'file': os.path.basename(file), 'track_id': facts.get('id'), 'title': facts.get('title'), 'artists': facts.get('artists') or [],
           'bpm': facts.get('bpm'), 'seconds': facts.get('seconds'), 'genres': facts.get('genres'), 'moods': facts.get('moods'),
           'licence_source': LICENCE, 'service': 'Epidemic Sound MCP server', 'fetched': when or datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'),
           'may_publish': True, 'plan': 'owner-account'}
    if edit_of: rec.update({'edit_of': edit_of, 'edit_seconds_asked': edit_seconds})
    _wjson(file[:file.rfind('.')] + '.json', rec)
    return rec


def get(client, facts, name, folder, file_type='MP3', force=False, fetch=fetch_file):
    """Download one full recording once -> (file, record). An existing file is kept (no second download)."""
    ext = 'wav' if file_type.upper() == 'WAV' else 'mp3'; out = os.path.join(folder, f'kicksmash-music-{safe_name(name)}.{ext}')
    if os.path.exists(out) and not force: return out, _rjson(out[:-4] + '.json')
    os.makedirs(folder, exist_ok=True); url, _ = client.download_link(facts['id'], file_type.upper())
    fetch(url, out); rec = record(facts, out); rec['es_file'] = es_name(url)
    _wjson(out[:-4] + '.json', rec); return out, rec


def get_edit(client, facts, job_id, edit, name, folder, seconds_asked, force=False, fetch=fetch_file):
    """One edit of a job (from Client.edit_job), downloaded once -> (file, record). The file type is the job's
    downloadAudioFormat; the extension follows the name that the link gives (ES_....mp3 or .wav)."""
    base = os.path.join(folder, f'kicksmash-music-{safe_name(name)}')
    for ext in ('mp3', 'wav'):
        if os.path.exists(f'{base}.{ext}') and not force: return f'{base}.{ext}', _rjson(base + '.json')
    os.makedirs(folder, exist_ok=True); edit = client.current_edit(job_id, edit); url, _ = client.edit_download_link(job_id, edit['id'])
    es = es_name(url) or ''; out = f"{base}.{'wav' if es.lower().endswith('.wav') else 'mp3'}"
    fetch(url, out)
    ms = edit.get('durationMs')
    rec = record(dict(facts, seconds=round(ms / 1000.0, 2) if isinstance(ms, (int, float)) else None), out, edit_of=facts['id'], edit_seconds=seconds_asked)
    rec.update({'edit_job_id': job_id, 'edit_id': edit['id'], 'audio_regions': edit.get('audioRegions'), 'es_file': es or None})
    _wjson(base + '.json', rec); return out, rec


# ---- the house music by name: music_catalogue.json (the four tracks the owner approved, 20 Dec 2026)
CATALOGUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'music_catalogue.json')
LENGTH_TOL_S = 5.0       # an edit in the folder fits a wanted length when its real length is within +-5 s of it
TEMPO_TOL_BPM = 0.05     # an edit keeps the tempo when it measures within 0.05 BPM of the track (same_tempo)


def catalogue(path=CATALOGUE):
    """The house music: short name -> entry (track id, title, artist, BPM, drops, preview file, edit regions)."""
    return {t['name']: t for t in _rjson(path)['tracks']}


def entry(name, path=CATALOGUE):
    cat = catalogue(path)
    if name not in cat: raise Error(f'unknown music name {name!r}: the catalogue {os.path.basename(path)} has {", ".join(sorted(cat))}')
    return cat[name]


def cached_edit(e, seconds, folder, tol=LENGTH_TOL_S):
    """(file, record) of the edit of catalogue entry e in folder whose real length is nearest to `seconds` and within
    tol, else None. A refused edit (record 'refused') does not count. Reads only the folder."""
    best = None
    for p in sorted(glob.glob(os.path.join(folder, 'kicksmash-music-*.json'))):
        try: rec = _rjson(p)
        except (OSError, ValueError): continue
        if not isinstance(rec, dict) or rec.get('edit_of') != e['track_id'] or rec.get('refused'): continue
        f = os.path.join(folder, rec.get('file') or '')
        if not rec.get('file') or not os.path.isfile(f) or not isinstance(rec.get('seconds'), (int, float)): continue
        d = abs(rec['seconds'] - seconds)
        if d <= tol and (best is None or d < best[0]): best = (d, f, rec)
    return best[1:] if best else None


def ffmpeg_bin():
    return os.environ.get('FFMPEG') or next((p for p in ('/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg',) if os.path.exists(p)), 'ffmpeg')


def read_mono(path, sr=22050):
    """An audio file -> (mono float32 samples, sr), decoded by ffmpeg (audio only: no video frames)."""
    import numpy as np
    r = subprocess.run([ffmpeg_bin(), '-v', 'error', '-nostdin', '-i', path, '-vn', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32), sr


def measure_file(path):
    """-> (BPM, first beat s) of an audio file (tempo())."""
    x, sr = read_mono(path); return tempo(x, sr)


def _free_base(folder, stem):
    base = os.path.join(folder, f'kicksmash-music-{stem}'); i = 1
    while any(os.path.exists(f'{base}{"" if i == 1 else f"-{i}"}.{x}') for x in ('mp3', 'wav', 'json')): i += 1
    return f'{stem}{"" if i == 1 else f"-{i}"}'


def ready(name, seconds, folder, client=None, cat_path=CATALOGUE, tol=LENGTH_TOL_S, measure=None, fetch=fetch_file):
    """A ready music file for a reel: the catalogue track `name` as an edit of about `seconds` s -> (file, record).
    1. An edit of the track in `folder` within tol of `seconds`: used as it is, with no call to the service.
    2. Else one EditRecording job (forceDuration off, the catalogue's edit regions: the drop at the start; when the
       service fails that job, one job with the drop region only). The free preview of each edit of the job is
       measured; an edit whose tempo is not that of the track (TEMPO_TOL_BPM) or whose length is out of tol is refused.
       The first edit that passes is downloaded (one download) and measured again: a stretched file is renamed
       *-refused.* (kept: it was paid) and refused. The record beside the file gets the measured tempo and first beat.
    The client (and so the key) is made only on a miss. measure(path) -> (bpm, t0) and fetch(url, out) are for tests."""
    e = entry(name, cat_path)
    hit = cached_edit(e, seconds, folder, tol)
    if hit:
        f, rec = hit
        if rec.get('measured_bpm') is None:       # an older record: measure the file once (local, no service)
            b, t0 = (measure or measure_file)(f); rec.update({'name': name, 'measured_bpm': b, 'first_beat_s': t0, 'start_beat': 0})
            _wjson(f[:f.rfind('.')] + '.json', rec)
        return f, rec
    if not 0 < seconds <= EDIT_MAX_S: raise Error(f'an edit is 1 to {EDIT_MAX_S} s long, not {seconds}')
    measure = measure or measure_file; want = e['measured_bpm']
    c = client if client is not None else Client()
    regions = [dict(r) for r in e.get('edit_regions') or []]
    try: jid, eds = c.edit_job(e['track_id'], seconds, 'MP3', force=False, regions=regions or None)
    except RetryLater: raise
    except Error:
        if len(regions) < 2: raise
        jid, eds = c.edit_job(e['track_id'], seconds, 'MP3', force=False, regions=regions[:1])
    seen, pick = [], None
    with tempfile.TemporaryDirectory() as td:
        for i, ed in enumerate(sorted(eds, key=lambda z: abs((z.get('durationMs') or 0) / 1000.0 - seconds))):
            ms = ed.get('durationMs')
            if not isinstance(ms, (int, float)) or abs(ms / 1000.0 - seconds) > tol:
                seen.append({'edit_id': ed.get('id'), 'seconds': ms and ms / 1000.0, 'refused': 'length'}); continue
            if not ed.get('fullMixPreviewUrl'): seen.append({'edit_id': ed.get('id'), 'refused': 'no preview'}); continue
            b, _ = measure(fetch(ed['fullMixPreviewUrl'], os.path.join(td, f'preview-{i}.mp3')))
            ok = same_tempo(b, want, TEMPO_TOL_BPM)
            seen.append({'edit_id': ed.get('id'), 'seconds': round(ms / 1000.0, 2), 'preview_bpm': b, **({} if ok else {'refused': 'tempo'})})
            if ok: pick = ed; break
    if pick is None:
        raise Error(f'{name}: no edit of {seconds} s keeps the tempo of the track ({want} BPM) and the length (+-{tol} s): '
                    f'{json.dumps(seen)[:500]}; nothing was downloaded')
    facts = {'id': e['track_id'], 'title': e['title'], 'artists': [a.strip() for a in e['artist'].split(',')], 'bpm': e['bpm'],
             'genres': e.get('genres'), 'moods': e.get('moods')}
    stem = _free_base(folder, f'{name}-edit-{int(round(seconds))}')
    out, rec = get_edit(c, facts, jid, pick, stem, folder, seconds, fetch=fetch)
    b, t0 = measure(out); base = out[:out.rfind('.')]
    if not same_tempo(b, want, TEMPO_TOL_BPM):
        ext = out[out.rfind('.'):]; os.replace(out, base + '-refused' + ext); os.remove(base + '.json')
        rec.update({'file': os.path.basename(base + '-refused' + ext), 'refused': f'tempo {b} BPM, the track {want} BPM', 'name': name})
        _wjson(base + '-refused.json', rec)
        raise Error(f'{name}: the downloaded edit measures {b} BPM, the track {want} BPM: stretched, refused (kept as {os.path.basename(base)}-refused{ext})')
    if t0 > 0.9 * 60 / b: t0 = 0.0           # the first beat a few ms before 0 (the drop at the very start)
    rec.update({'name': name, 'measured_bpm': b, 'original_measured_bpm': want, 'same_tempo': True, 'first_beat_s': round(t0, 4),
                'start_beat': 0, 'length_tolerance_s': tol, 'edit_checks': seen})
    _wjson(base + '.json', rec); return out, rec


# ---- measure a track (numpy only; x is mono float, sr its rate). The reel job uses these to check a track and an edit.
def onsets(x, sr, hop=256, band=None):
    """Onset strength (positive spectral flux of the log magnitude) every `hop` samples; band=(lo, hi) Hz limits it
    (the kick: (30, 150)). Pure."""
    import numpy as np
    x = np.asarray(x, np.float32); n = 2048; w = np.hanning(n).astype(np.float32)
    m = 1 + max(0, (len(x) - n) // hop)
    fr = np.lib.stride_tricks.as_strided(x, (m, n), (x.strides[0] * hop, x.strides[0]))
    S = np.log1p(np.abs(np.fft.rfft(fr * w, axis=1)) * 10)
    if band:
        f = np.fft.rfftfreq(n, 1 / sr); S = S[:, (f >= band[0]) & (f < band[1])]
    d = np.maximum(0, np.diff(S, axis=0)).sum(1)
    return np.concatenate([[0], d]).astype(np.float64)


def tempo(x, sr, lo=100.0, hi=160.0, hop=256):
    """-> (BPM, the time of the first beat in s). The BPM is the peak of the spectrum of the kick band's onset curve
    (30-150 Hz: the full band is ruled by the hi-hats, whose off-beats cancel the beat) between lo and hi, found to
    0.002 BPM over the whole piece, so a grid that drifts shows as a wrong BPM; the phase is that of the same curve. Pure."""
    import numpy as np
    o = onsets(x, sr, hop, (30, 150)); o = o - o.mean(); t = np.arange(len(o)) * hop / sr
    def power(b): return abs((o * np.exp(-2j * np.pi * t * b / 60)).sum())
    grid = np.arange(lo, hi, 0.25); p = np.array([power(b) for b in grid])
    # a beat at half the rate is weaker in this curve; prefer the strongest, then refine
    b0 = grid[int(p.argmax())]; fine = np.arange(b0 - 0.5, b0 + 0.5, 0.002); pf = np.array([power(b) for b in fine]); b = float(fine[int(pf.argmax())])
    ph = np.angle((o * np.exp(-2j * np.pi * t * b / 60)).sum())
    period = 60 / b; t0 = ((-ph / (2 * np.pi)) * period + 1024 / sr) % period      # + half the 2048 window: the frame time is its start
    return round(b, 3), round(float(t0), 4)


def bass_share(x, sr, cut=120.0):
    """Share of the energy under `cut` Hz in the whole piece (Welch spectrum of 8192-sample blocks). Pure."""
    import numpy as np
    x = np.asarray(x, np.float64); n = 8192; w = np.hanning(n); P = None
    for i in range(0, len(x) - n, n // 2):
        s = np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2; P = s if P is None else P + s
    f = np.fft.rfftfreq(n, 1 / sr); return float(P[f < cut].sum() / P.sum())


def beat_energy(x, sr, bpm, t0, cut=150.0):
    """The energy under `cut` Hz of each beat of the grid (bpm, t0): the bass, which is what comes in at a drop. Pure."""
    import numpy as np
    x = np.asarray(x, np.float64); per = 60 / bpm; nb = int((len(x) / sr - t0) / per); out = np.zeros(nb)
    for i in range(nb):
        seg = x[int((t0 + i * per) * sr):int((t0 + (i + 1) * per) * sr)]
        if len(seg) < 16: continue
        X = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2; f = np.fft.rfftfreq(len(seg), 1 / sr)
        out[i] = X[f < cut].sum() / len(seg)
    return out


def clap_parity(x, sr, bpm, t0):
    """0 or 1: the parity of the beats that carry the clap or snare (beats 2 and 4 of a bar), from the onsets between
    1.5 and 5 kHz on the beat. A drop lands on the other parity (beat 1). Pure."""
    import numpy as np
    hop = 256; o = onsets(x, sr, hop, (1500, 5000)); per = 60 / bpm; nb = int((len(x) / sr - t0) / per)
    v = np.array([o[max(0, int(round((t0 + i * per) * sr / hop)) - 2):int(round((t0 + i * per) * sr / hop)) + 3].max(initial=0) for i in range(nb)])
    return int(v[1::2].sum() > v[0::2].sum())


def drops(x, sr, bpm, t0, after=16, before=8):
    """The drops of a piece: beats where the bass of the next `after` beats is at least 60 % of the strongest such
    stretch and at least 2.5 times the bass of the `before` beats in front. A beat on the clap's parity (a pickup hit
    on beat 4 before the drop) moves on to the next beat. -> [(time s, beat index, rise dB)] in time order, at least
    16 beats apart; the rise is that of the bass. Pure."""
    import numpy as np
    e = beat_energy(x, sr, bpm, t0); per = 60 / bpm; n = len(e)
    if n < after + before + 4: return []
    cp = clap_parity(x, sr, bpm, t0); A = np.array([e[k:k + after].mean() for k in range(n - after + 1)]); top = A.max(); out = []
    for k in range(before, n - after + 1):
        r = A[k] / (e[k - before:k].mean() + 1e-12)
        if A[k] >= 0.6 * top and r >= 2.5: out.append((k, r))
    res = []
    for k, r in out:          # the first beat of each run; on the clap's parity it is a pickup: the drop is the next beat
        if res and k - res[-1][1] < 16: continue
        k0 = k
        while k < min(n - 1, k0 + 8) and e[k] < 0.4 * A[k0]: k += 1     # the first beat where the bass really sounds
        if k % 2 == cp: k += 1
        rise = A[min(k, len(A) - 1)] / (e[max(0, k - before):k].mean() + 1e-12)
        res.append((round(t0 + k * per, 3), int(k), round(float(10 * np.log10(rise)), 1)))
    return res


def same_tempo(bpm_a, bpm_b, tol=0.05):
    """True when two measured tempi are the same (an edit that keeps the speed of the original). Pure."""
    return bpm_a is not None and bpm_b is not None and abs(float(bpm_a) - float(bpm_b)) <= tol


def line(s):
    return f"{s['id']}  {s['title']} - {', '.join(s['artists'])}  {s['bpm']} bpm  {s['seconds']} s  {', '.join(x for x in (s['genres'] or []) if x)}"


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    if a[0] == 'ready' and len(a) == 4: print(ready(a[1], float(a[2]), a[3])[0]); sys.exit(0)
    c = Client()
    if a[0] == 'tools': print(json.dumps(c.tools(), indent=1))
    elif a[0] == 'search':
        bpm = (float(a[2]), float(a[3])) if len(a) >= 4 else None
        for r in c.search(a[1], bpm=bpm): print(line(summary(r)))
    elif a[0] == 'get':
        rs = [summary(r) for r in c.search(a[1])]; f = next((s for s in rs if s['id'] == a[1]), {'id': a[1]})
        print(get(c, f, a[2], a[3], a[4] if len(a) > 4 else 'MP3')[0])
    elif a[0] == 'edit':
        jid, eds = c.edit_job(a[1], float(a[2]), a[5] if len(a) > 5 else 'MP3')
        if not eds: sys.exit('the edit job gave no edit')
        print(get_edit(c, {'id': a[1]}, jid, eds[0], a[3], a[4], float(a[2]))[0])
    else: sys.exit(__doc__)
