"""Where the reel host downloads a pasted link from: Google Drive, Dropbox or iCloud Drive (the owner, 2 December 2026:
"Dropbox and iCloud", until Kicksmash has its own app). Pure and standard library only, so serve.py and the tests share it.

A source is a dict that serve.py keeps in uploads/<token>/link.json:
  {"kind": "drive",   "file": "<Drive file id>"}       shared with "anyone with the link"
  {"kind": "dropbox", "url":  "https://www.dropbox.com/scl/fi/..."}   any shared link; a free account's daily share
                                                        (20 GB) is smaller than a match, so it fails there
  {"kind": "icloud",  "id":   "<iCloud Drive share id>"}  a Files app link with "Anyone with the link"
The iCloud way is Apple's own web page's (records/resolve on CloudKit's public database): not a published API, so it
can stop working with no notice. Its download address lives a short time, so every new try asks for a fresh one.
"""
import json, re, urllib.parse, urllib.request

DRIVE_FILE = re.compile(r'[A-Za-z0-9_-]{20,100}')
ICLOUD_ID = re.compile(r'[A-Za-z0-9_-]{10,80}')
DROPBOX_HOSTS = ('www.dropbox.com', 'dropbox.com')
ICLOUD_RESOLVE = 'https://ckdatabasews.icloud.com/database/1/com.apple.cloudkit/production/public/records/resolve'


def dropbox_url(url):
    """The direct download of a Dropbox shared link (dl=1, the rest of the query kept: rlkey is the link's key), or None
    when it is not a shared file of Dropbox."""
    try: u = urllib.parse.urlsplit(str(url))
    except ValueError: return None
    if u.scheme != 'https' or u.hostname not in DROPBOX_HOSTS or u.username or u.password: return None
    if not re.match(r'^/(s|scl/fi)/[A-Za-z0-9_-]+/', u.path): return None
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in ('dl', 'raw')] + [('dl', '1')]
    return urllib.parse.urlunsplit(('https', 'www.dropbox.com', u.path, urllib.parse.urlencode(q), ''))


def source_of(body):
    """The source a request to /u/<token>/link names, checked, or None. {"file": id} alone is a Drive file (the shape
    before 2 December 2026, which a Kicksmash still on the old code sends)."""
    if not isinstance(body, dict): return None
    kind = body.get('kind') or ('drive' if 'file' in body else None)
    if kind == 'drive':
        f = str(body.get('file', ''))
        return {'kind': 'drive', 'file': f} if DRIVE_FILE.fullmatch(f) else None
    if kind == 'dropbox':
        u = dropbox_url(body.get('url', ''))
        return {'kind': 'dropbox', 'url': u} if u else None
    if kind == 'icloud':
        i = str(body.get('id', ''))
        return {'kind': 'icloud', 'id': i} if ICLOUD_ID.fullmatch(i) else None
    return None


def icloud_file_url(answer, name='video.mov'):
    """The download address in CloudKit's answer to records/resolve, or None (a folder, a link not shared with anyone,
    Apple's answer changed). Apple puts ${f} where the file's name goes."""
    try:
        u = answer['results'][0]['rootRecord']['fields']['fileContent']['value']['downloadURL']
    except (KeyError, IndexError, TypeError):
        return None
    return u.replace('${f}', urllib.parse.quote(name)) if isinstance(u, str) and u.startswith('https://') else None


def download_url(src, opener=urllib.request.urlopen):
    """The address to download the film from, now. For iCloud this asks Apple, so call it again for every new try.
    Raises ValueError when the link gives no file."""
    if src['kind'] == 'drive':
        return f"https://drive.usercontent.google.com/download?id={src['file']}&export=download&confirm=t"
    if src['kind'] == 'dropbox':
        return src['url']
    if src['kind'] == 'icloud':
        req = urllib.request.Request(ICLOUD_RESOLVE, data=json.dumps({'shortGUIDs': [{'value': src['id']}]}).encode(),
                                     headers={'content-type': 'text/plain', 'User-Agent': 'kicksmash-reels'}, method='POST')
        with opener(req, timeout=30) as r:
            u = icloud_file_url(json.loads(r.read()))
        if not u: raise ValueError('iCloud gave no file: share it from Files with "Anyone with the link"')
        return u
    raise ValueError(f"unknown kind {src.get('kind')!r}")
