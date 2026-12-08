"""Tests of links.py: which pasted links the reel host can download, and from where.
usage: python3 test_links.py"""
import io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import links as L

CHECKS = 0


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


FILE = '1wU0wpbaw7tytUSKn0etfleH2mKPAoKhN'
# Drive: the old shape {"file"} and the new one
check(L.source_of({'file': FILE}) == {'kind': 'drive', 'file': FILE}, 'old Drive shape')
check(L.source_of({'kind': 'drive', 'file': FILE}) == {'kind': 'drive', 'file': FILE}, 'new Drive shape')
check(L.source_of({'file': 'short'}) is None and L.source_of({'file': '../x' * 10}) is None, 'bad Drive id')
check(L.download_url({'kind': 'drive', 'file': FILE}).startswith('https://drive.usercontent.google.com/download?id=' + FILE), 'Drive address')

# "Choose from Google Drive": the refresh token kept, checked; the Drive API with a fresh token every try
TOK = '1//0gAbCdEfGhIjKlMnOpQrStUvWxYz-0123456789'
check(L.source_of({'kind': 'drive', 'file': FILE, 'refresh': TOK}) == {'kind': 'drive', 'file': FILE, 'refresh': TOK}, 'refresh kept')
for bad in ('', 'has space in it', 'x' * 2001, 42, 'short'):
    check(L.source_of({'kind': 'drive', 'file': FILE, 'refresh': bad}) is None, f'bad refresh {bad!r}')
seen = []
def fresh():
    seen.append(1); return f'ya29.t{len(seen)}'
r1 = L.request_for({'kind': 'drive', 'file': FILE, 'refresh': TOK}, 0, fresh)
check(r1.full_url == f'https://www.googleapis.com/drive/v3/files/{FILE}?alt=media&supportsAllDrives=true', r1.full_url)
check(r1.get_header('Authorization') == 'Bearer ya29.t1' and r1.get_header('Range') is None, 'first try: token, no range')
r2 = L.request_for({'kind': 'drive', 'file': FILE, 'refresh': TOK}, 1000, fresh)
check(r2.get_header('Authorization') == 'Bearer ya29.t2' and r2.get_header('Range') == 'bytes=1000-', 'next try: fresh token, range')
try:
    L.request_for({'kind': 'drive', 'file': FILE, 'refresh': TOK}, 0, None); check(False, 'no access function')
except ValueError:
    check(True, 'no access function')
r3 = L.request_for({'kind': 'drive', 'file': FILE}, 5)
check(r3.full_url.startswith('https://drive.usercontent.google.com/') and r3.get_header('Authorization') is None and r3.get_header('Range') == 'bytes=5-', 'shared link: no token')

# Dropbox: dl=1, the rlkey kept, dl=0 and raw dropped, other hosts and pages refused
new = 'https://www.dropbox.com/scl/fi/abc123XYZ/IMG_7679.MOV?rlkey=k3y&st=s1&dl=0'
got = L.dropbox_url(new)
check(got == 'https://www.dropbox.com/scl/fi/abc123XYZ/IMG_7679.MOV?rlkey=k3y&st=s1&dl=1', got)
check(L.dropbox_url('https://dropbox.com/s/abc123/match.mov?dl=0') == 'https://www.dropbox.com/s/abc123/match.mov?dl=1', 'old /s/ link')
check(L.dropbox_url('https://www.dropbox.com/s/abc123/match.mov?raw=1') == 'https://www.dropbox.com/s/abc123/match.mov?dl=1', 'raw dropped')
for bad in ('http://www.dropbox.com/s/abc/m.mov', 'https://www.dropbox.com/home', 'https://evil.com/s/abc/m.mov',
            'https://www.dropbox.com.evil.com/s/abc/m.mov', 'https://user:pw@www.dropbox.com/s/abc/m.mov', 'not a link'):
    check(L.dropbox_url(bad) is None, bad)
check(L.source_of({'kind': 'dropbox', 'url': new})['url'].endswith('dl=1'), 'Dropbox source')
check(L.source_of({'kind': 'dropbox', 'url': 'https://www.dropbox.com/home'}) is None, 'Dropbox page refused')

# iCloud Drive: the id checked, the address from Apple's answer, ${f} filled, a fresh address each time
ICL = '0a1B2c3D4e5F6g7H8i9J0kLmN'
check(L.source_of({'kind': 'icloud', 'id': ICL}) == {'kind': 'icloud', 'id': ICL}, 'iCloud source')
check(L.source_of({'kind': 'icloud', 'id': 'a/b'}) is None and L.source_of({'kind': 'onedrive', 'url': 'x'}) is None, 'refused')
answer = {'results': [{'rootRecord': {'fields': {'fileContent': {'value': {'downloadURL': 'https://cvws.icloud-content.com/B/abc/${f}?o=1'}}}}}]}
check(L.icloud_file_url(answer) == 'https://cvws.icloud-content.com/B/abc/video.mov?o=1', 'iCloud address')
check(L.icloud_file_url({'results': []}) is None and L.icloud_file_url({'results': [{'rootRecord': {'fields': {}}}]}) is None, 'no file')
check(L.icloud_file_url({'results': [{'rootRecord': {'fields': {'fileContent': {'value': {'downloadURL': 'http://x/${f}'}}}}}]}) is None, 'http refused')

sent = []


class Answer(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def opener(req, timeout=0):
    sent.append((req.full_url, json.loads(req.data)))
    return Answer(json.dumps(answer).encode())


u = L.download_url({'kind': 'icloud', 'id': ICL}, opener=opener)
check(u.endswith('/video.mov?o=1') and sent == [(L.ICLOUD_RESOLVE, {'shortGUIDs': [{'value': ICL}]})], sent)
try:
    L.download_url({'kind': 'icloud', 'id': ICL}, opener=lambda req, timeout=0: Answer(b'{"results": []}'))
    check(False, 'no file must raise')
except ValueError:
    check(True, 'no file raises')

print('ok', CHECKS, 'checks')
