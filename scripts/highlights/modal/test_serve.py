"""Unit checks for scripts/highlights/modal/serve.py pure helpers and retry/cleanup hardening."""
import os
import sys
import types
import urllib.error

# Lightweight modal stub so serve.py pure helpers run in CI without the modal SDK installed.
class _DummyImage:
    def pip_install(self, *args, **kwargs): return self
    def add_local_file(self, *args, **kwargs): return self

class _DummyApp:
    def __init__(self, *args, **kwargs): pass
    def function(self, *args, **kwargs): return lambda fn: fn

_modal = types.ModuleType('modal')
_modal.App = _DummyApp
_modal.Volume = types.SimpleNamespace(from_name=lambda *a, **k: object())
_modal.Secret = types.SimpleNamespace(from_dict=lambda *a, **k: object())
_modal.Image = types.SimpleNamespace(debian_slim=lambda *a, **k: _DummyImage())
_modal.Cron = lambda *a, **k: object()
_modal.concurrent = lambda *a, **k: (lambda fn: fn)
_modal.asgi_app = lambda *a, **k: (lambda fn: fn)
sys.modules['modal'] = _modal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. file_ext sanitizes filenames safely.
ok(serve.file_ext('IMG_1234.MOV') == 'mov', 'MOV should normalize to mov')
ok(serve.file_ext('../../etc/passwd.sh') == 'mov', 'non-video ext should fall back to mov')
ok(serve.file_ext('clip.mp4') == 'mp4', 'mp4 should keep mp4')

# 2. byte_range parses standard Range headers and rejects out-of-bounds.
ok(serve.byte_range('bytes=0-99', 1000) == (0, 99), 'explicit range wrong')
ok(serve.byte_range('bytes=500-', 1000) == (500, 999), 'open-ended range wrong')
ok(serve.byte_range('bytes=-200', 1000) == (800, 999), 'suffix range wrong')
ok(serve.byte_range('bytes=1200-1500', 1000) == 'bad', 'out-of-bounds range must be bad')
ok(serve.byte_range('invalid', 1000) is None, 'non-range header should return None')

# 3. clean_choices sanitizes team names, defaults booleans & unknown music to bounce.
ch = serve.clean_choices({'teams': ['  Pair\nOne  ', ''], 'crowd': False, 'music': 'unknown'})
ok(ch == {'teams': ['Pair One', None], 'crowd': False, 'numbers': True, 'music': 'bounce'}, f'clean_choices wrong: {ch}')

# 4. clean_times validates clip spans and ISO timestamp.
ct = serve.clean_times({'clips': [[1.2346, 5.5], [10, 5], [-1, 2]], 'recordedAt': '2026-12-08T10:00:00Z', 'recordedFrom': 'film'})
ok(ct == {'clips': [[1.235, 5.5]], 'recordedAt': '2026-12-08T10:00:00Z', 'recordedFrom': 'film'}, f'clean_times wrong: {ct}')

# 5. names_error rejects duplicate player assignments across asked and guessed tracks.
asked = {
    'players': [{'id': 'p1'}, {'id': 'p2'}],
    'tracks': [{'track': 1, 'ask': True}, {'track': 2, 'ask': False, 'guess': 'p1'}],
}
ok(serve.names_error(asked, {'1': 'p1'}) == 'twice', 'duplicate player must return twice')
ok(serve.names_error(asked, {'1': 'p2'}) is None, 'valid unique assignment should pass')

# 6. tell_retry retries transient 502/network errors and succeeds on retry.
orig_tell = serve.tell
calls = []
sleeps = []

def _flaky_tell(path, body, timeout=30):
    calls.append((path, body))
    if len(calls) < 3:
        raise urllib.error.HTTPError('https://kicksma.sh/api/reel/upload', 502, 'Bad Gateway', {}, None)
    return 200, {'ok': True}

try:
    serve.tell = _flaky_tell
    st, ans = serve.tell_retry('/api/reel/upload', {'bytes': 123}, attempts=3, delays=(1, 2), sleep_fn=sleeps.append)
    ok(st == 200 and ans == {'ok': True} and len(calls) == 3 and sleeps == [1, 2], f'tell_retry transient recovery wrong: {st}, {calls}, {sleeps}')

    # 7. tell_retry NEVER retries 4xx client errors (fails immediately on attempt 1).
    calls.clear()
    sleeps.clear()

    def _bad_req(path, body, timeout=30):
        calls.append(path)
        raise urllib.error.HTTPError('https://kicksma.sh/api/reel/upload', 401, 'Unauthorized', {}, None)

    serve.tell = _bad_req
    got_401 = False
    try:
        serve.tell_retry('/api/reel/upload', {}, attempts=3, delays=(1, 2), sleep_fn=sleeps.append)
    except urllib.error.HTTPError as e:
        got_401 = (e.code == 401)
    ok(got_401 and len(calls) == 1 and sleeps == [], f'4xx should not retry: {calls}, {sleeps}')
finally:
    serve.tell = orig_tell

# 8. Atomic writes & orphan temp cleanup are present in serve.py source.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'serve.py')).read()
ok("usage.json.tmp" in src and "meta.json.tmp" in src, 'atomic temp writes missing from serve.py')
ok("os.remove(tmp_out)" in src and "tell_retry('/api/reel/upload'" in src, 'assemble cleanup or tell_retry missing')

# 9. Audition slug validation and FastAPI route precedence before /music/{track}.
ok(serve.audition_slug_ok('deep-bass-tr1') is True, 'valid audition slug rejected')
ok(not serve.audition_slug_ok('../etc') and not serve.audition_slug_ok('Upper') and not serve.audition_slug_ok('') and not serve.audition_slug_ok('a' * 65), 'unsafe audition slug must fail')
ok(src.index("@api.get('/music/audition')") < src.index("@api.get('/music/{track}')"), '/music/audition must precede /music/{track}')
ok(src.index("@api.get('/music/audition/{slug}')") < src.index("@api.get('/music/{track}')"), '/music/audition/{slug} must precede /music/{track}')

# 10. The daily job never deletes a reel (the owner, 19 December 2026: "Stop the deletion for reels"); a match video goes after 7 days.
ok(serve.KEEP_DAYS == {'uploads': 7}, f'only uploads/ may have days: {serve.KEEP_DAYS}')
# 11. A folder in reels/ with no .mp4 is not a reel (faces for "who is who", a failed run): it goes after 30 days.
ok(serve.NO_REEL_DAYS == 30, 'a folder with no reel goes after 30 days')
ok(serve.sweep_goes('reels', 400, ['tall.mp4', 'wide.mp4', 'poster.jpg']) is False, 'a reel must stay at 400 days')
ok(serve.sweep_goes('reels', 400, ['TALL.MP4']) is False, 'an .MP4 in capitals is a reel too')
ok(serve.sweep_goes('reels', 31, ['names.json', 'face-1.jpg']) is True, 'a folder with no reel must go at 31 days')
ok(serve.sweep_goes('reels', 29, ['names.json', 'face-1.jpg']) is False, 'a folder with no reel stays at 29 days')
ok(serve.sweep_goes('uploads', 8, ['video.mov', 'meta.json']) is True, 'a match video must go at 8 days')
ok(serve.sweep_goes('uploads', 6, ['video.mov']) is False, 'a match video stays at 6 days')
ok(serve.sweep_goes('courts', 999, ['court.json']) is False, 'the job never deletes outside uploads/ and reels/')

print(f'ok {checks} checks')
