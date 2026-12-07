"""Music for the reels from the Epidemic Sound API (the owner, 7 December 2026: "add epidemic api for royalty free
soundtracks, 11labs is only good for voiceovers"). Search the catalogue, read a track's beats and its best part, and
fetch the track into the store's assets, where the reel job finds it by name (fastreel.py `track_of`).

usage: epidemic.py search "<words>" [bpm_min bpm_max]          a list: id, title, artists, tempo, length, moods
       epidemic.py get <trackId> <name> <dir>                  <dir>/kicksmash-music-<name>.mp3 and its .json
The API: https://api.epidemicsound.com, `Authorization: Bearer $EPIDEMIC_API_KEY` (developers.epidemicsound.com;
the specification is docs/openapi/spec.yaml there). Every `download` call that returns a track counts as one download,
a repeat too, so `get` asks once and keeps the file.

THE LICENCE DECIDES WHERE A TRACK MAY GO. The Free plan is for a prototype: 25 music downloads in all, no licence, and
a track from it may not be published. A paid plan (Scale) carries the licence for the app and its players. So `get`
writes the plan into the track's .json, and `place` puts a track of the Free plan in <dir>/trial/, which the reel job
never reads. Only EPIDEMIC_PLAN=scale (or enterprise) puts a track where a reel can use it.
Nothing here prints the key."""
import json, os, sys, time, urllib.parse, urllib.request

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


def place(folder, name, plan):
    """The file of a fetched track: the reel job's own folder only for a paid plan; a Free-plan track goes to trial/,
    which no reel reads. Pure."""
    safe = ''.join(c for c in name.lower() if c.isalnum() or c == '-')
    if not safe: raise ValueError('a track needs a name of letters, digits or "-"')
    return os.path.join(folder if (plan or '').lower() in PAID else os.path.join(folder, 'trial'), f'kicksmash-music-{safe}.mp3')


def first_track(meta):
    """One track dict from /tracks/metadata, which returns a JSON list (or a dict in older shapes). Pure."""
    if isinstance(meta, list): return meta[0] if meta else {}
    if isinstance(meta, dict): return (meta.get('tracks') or [meta])[0]
    return {}


def _get(path_or_url, key):
    url = path_or_url if path_or_url.startswith('http') else API + path_or_url
    with urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': f'Bearer {key}', 'Accept': 'application/json'}), timeout=60) as r:
        return json.load(r)


def fetch(track_id, name, folder, key, plan):
    """One track into `folder`: the file (mp3, high quality) and a .json beside it with what the job and a later
    reader need (id, title, artists, isrc, tempo, drop, plan, time). One download call. Returns the file's path."""
    out = place(folder, name, plan); os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out): return out       # a second call would count as a second download
    meta = _get('/tracks/metadata?' + urllib.parse.urlencode({'trackId': track_id}), key)
    t = first_track(meta)
    beats = _get(f'/tracks/{track_id}/beats', key).get('beats') or []
    hi = _get(f'/tracks/{track_id}/highlights', key).get('highlights') or []
    link = _get(f'/tracks/{track_id}/download?format=mp3&quality=high', key)['url']
    with urllib.request.urlopen(link, timeout=300) as r, open(out + '.part', 'wb') as f: f.write(r.read())
    os.replace(out + '.part', out)
    with open(out[:-4] + '.json', 'w') as f:
        json.dump({'source': 'epidemic sound', 'id': track_id, 'title': t.get('title'), 'artists': t.get('mainArtists'), 'isrc': t.get('isrc'),
                   'bpm': tempo_of(beats) or t.get('bpm'), 'drop': drop_of(beats, hi), 'plan': (plan or 'free').lower(),
                   'may_publish': (plan or '').lower() in PAID, 'fetched': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())},
                  f, indent=1)
    return out


if __name__ == '__main__':
    key = os.environ.get('EPIDEMIC_API_KEY')
    if not key: sys.exit('EPIDEMIC_API_KEY is not set')
    if len(sys.argv) >= 3 and sys.argv[1] == 'search':
        r = _get(search_url(sys.argv[2], *(sys.argv[3:5] if len(sys.argv) >= 5 else ())), key)
        for t in usable(r.get('tracks') or [], 60): print(line(t))
    elif len(sys.argv) == 5 and sys.argv[1] == 'get':
        print(fetch(sys.argv[2], sys.argv[3], sys.argv[4], key, os.environ.get('EPIDEMIC_PLAN', 'free')))
    else: sys.exit(__doc__)
