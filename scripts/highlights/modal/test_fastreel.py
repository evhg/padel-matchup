"""Unit checks for scripts/highlights/modal/fastreel.py pure helpers and Report.post retry hardening."""
import io
import json
import os
import sys
import tempfile
import types
import urllib.error
import urllib.request

# Lightweight modal stub so fastreel.py pure helpers run in CI without the modal SDK installed.
class _DummyImage:
    def apt_install(self, *a, **k): return self
    def pip_install(self, *a, **k): return self
    def add_local_dir(self, *a, **k): return self
    def add_local_file(self, *a, **k): return self
    def run_commands(self, *a, **k): return self

class _DummyApp:
    def __init__(self, *a, **k): pass
    def function(self, *a, **k): return lambda fn: fn
    def local_entrypoint(self, *a, **k): return lambda fn: fn

_modal = types.ModuleType('modal')
_modal.App = _DummyApp
_modal.Volume = types.SimpleNamespace(from_name=lambda *a, **k: object())
_modal.Secret = types.SimpleNamespace(from_dict=lambda *a, **k: object(), from_name=lambda *a, **k: object())
_modal.Image = types.SimpleNamespace(from_registry=lambda *a, **k: _DummyImage(), debian_slim=lambda *a, **k: _DummyImage())
sys.modules['modal'] = _modal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fastreel

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. teams_from_zero normalizes 1/2 and a/b to 0/1 in place.
req_num = {'matches': [{'players': [{'team': 1}, {'team': 2}, {'team': 1}, {'team': 2}]}]}
fastreel.teams_from_zero(req_num)
ok([p['team'] for p in req_num['matches'][0]['players']] == [0, 1, 0, 1], '1/2 normalization failed')

req_ab = {'matches': [{'players': [{'team': 'a'}, {'team': 'B'}]}]}
fastreel.teams_from_zero(req_ab)
ok([p['team'] for p in req_ab['matches'][0]['players']] == [0, 1], 'a/B normalization failed')

# 2. choices_of reads valid player choices and falls back cleanly on missing/malformed files.
with tempfile.TemporaryDirectory() as td:
    cpath = os.path.join(td, 'choices.json')
    ok(fastreel.choices_of({'choices': cpath}, {'music': 'dnb'})['music'] == 'dnb', 'default music fallback wrong')
    with open(cpath, 'w') as fh:
        json.dump({'teams': ['Aces', ''], 'crowd': False, 'numbers': True, 'music': 'sunrise'}, fh)
    got = fastreel.choices_of({'choices': cpath}, {'music': 'bounce'})
    ok(got == {'teams': ['Aces', None], 'crowd': False, 'numbers': True, 'music': 'sunrise'}, f'choices_of wrong: {got}')

# 3. Report.post in dry mode returns 'dry' without making network calls.
r_dry = fastreel.Report({'dry': True, 'matches': [{'code': 'AB12'}]}, 25)
ok(r_dry.post({'code': 'AB12', 'token': 'secret-token-xyz'}) == 'dry', 'dry mode should return dry')

# 4. Report.post retries transient HTTP 502 on critical final reel token delivery and succeeds.
os.environ['KICKSMASH_URL'] = 'https://kicksma.sh'
orig_urlopen = urllib.request.urlopen


class _FakeResp:
    def __init__(self, status=200):
        self.status = status
    def __enter__(self): return self
    def __exit__(self, *a): return False


calls = []
sleeps = []


def _flaky_urlopen(req, timeout=20):
    calls.append((req.full_url, timeout))
    if len(calls) < 3:
        raise urllib.error.HTTPError(req.full_url, 502, 'Bad Gateway', {}, None)
    return _FakeResp(200)


try:
    urllib.request.urlopen = _flaky_urlopen
    rep = fastreel.Report({'dry': False, 'report': 'jwt-token', 'matches': [{'code': 'AB12'}]}, 25)
    st = rep.post({'code': 'AB12', 'host': 'https://host', 'token': 'tok-123'}, delays=(1, 2, 3), sleep_fn=sleeps.append)
    ok(st == 200 and len(calls) == 3 and sleeps == [1, 2], f'critical reel token retry wrong: {st}, {calls}, {sleeps}')

    # 5. Report.post NEVER retries HTTP 4xx errors on critical deliveries.
    calls.clear()
    sleeps.clear()

    def _401_urlopen(req, timeout=20):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 401, 'Unauthorized', {}, None)

    urllib.request.urlopen = _401_urlopen
    st401 = rep.post({'code': 'AB12', 'host': 'https://host', 'token': 'tok-123'}, delays=(1, 2), sleep_fn=sleeps.append)
    ok(st401 == 'failed: HTTP 401' and len(calls) == 1 and sleeps == [], f'4xx should not retry: {st401}, {calls}, {sleeps}')

    # 6. Progress posts try only once even on 502 (non-blocking).
    calls.clear()
    sleeps.clear()
    urllib.request.urlopen = _flaky_urlopen
    stp = rep.post({'code': 'AB12', 'progress': {'pct': 50, 'step': 'follow'}}, delays=(1, 2), sleep_fn=sleeps.append)
    ok(stp == 'failed: HTTP 502' and len(calls) == 1 and sleeps == [], f'progress should not retry: {stp}, {calls}, {sleeps}')
finally:
    urllib.request.urlopen = orig_urlopen

# 7. Atomic writes for reel.json and names-answer.json exist in fastreel.py source.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fastreel.py')).read()
ok('reel.json.tmp' in src and "ans_path + '.tmp'" in src, 'atomic writes missing from fastreel.py')

print(f'ok {checks} checks')
