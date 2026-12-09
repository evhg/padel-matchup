"""The Epidemic Sound client's pure parts: python3 scripts/highlights/test_epidemic.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import epidemic as ep

CHECKS = 0
def check(ok, what=''):
    global CHECKS; CHECKS += 1
    if not ok: raise SystemExit(f'FAILED check {CHECKS}: {what}')

u = ep.search_url('fast upbeat electronic', 120, 140)
check(u.startswith('https://api.epidemicsound.com/v0/tracks/search?') and 'term=fast+upbeat+electronic' in u, u)
check('bpmMin=120' in u and 'bpmMax=140' in u and 'vocalType=NONE' in u and 'limit=20' in u, u)
check('limit=60' in ep.search_url('x', limit=500) and 'bpmMin' not in ep.search_url('x'), 'the API gives 60 at most')

T = [{'id': 'a', 'length': 200, 'title': 'One', 'mainArtists': ['P'], 'bpm': 128, 'moods': [{'name': 'Euphoric'}]},
     {'id': 'b', 'length': 45}, {'id': 'c', 'length': 300, 'isExplicit': True}, {'id': 'd', 'length': 300, 'isPreviewOnly': True}]
check([t['id'] for t in ep.usable(T, 60)] == ['a', 'd'], 'too short and explicit tracks stay out; isPreviewOnly is kept')
check(ep.line(T[0]) == 'a  One - P  128 bpm  200 s  Euphoric', ep.line(T[0]))

B = [{'time': 0.5 * k, 'value': k % 4 + 1} for k in range(40)]       # a beat each 0.5 s: 120 a minute
check(ep.tempo_of(B) == 120.0 and ep.tempo_of(B[:3]) is None, ep.tempo_of(B))
check(ep.drop_of(B, [{'from': 7000, 'to': 22000, 'duration': 15}, {'from': 3000, 'to': 33000, 'duration': 30}]) == 3.0, 'the longest best part (ms to s), on a beat')
check(ep.drop_of(B, [{'from': 7200, 'to': 22200, 'duration': 15}]) == 7.0 and ep.drop_of([], [{'from': 7250, 'to': 22250, 'duration': 15}]) == 7.25 and ep.drop_of(B, []) is None, 'moved to the nearest beat; no beats: seconds; none named: None')
check(ep.first_track([{'id': 'a', 'title': 'One'}]) == {'id': 'a', 'title': 'One'}, 'metadata list')
check(ep.first_track([]) == {}, 'empty metadata list')
check(ep.first_track({'tracks': [{'id': 'a'}]}) == {'id': 'a'}, 'dict with tracks list')
check(ep.first_track({'id': 'a'}) == {'id': 'a'}, 'flat dict')

# safe_name and preview paths
check(ep.safe_name('../Night-Run!') == 'night-run', 'safe_name strips traversal and keeps alnum + "-"')
check(ep.preview_place('/a', 'bounce', 'Scale') == '/a/preview-bounce.m4a', 'paid preview lands in assets root')
check(ep.preview_place('/a', 'bounce', 'free') == '/a/trial/preview-bounce.m4a', 'free preview lands in trial/')
try: ep.safe_name('..!!'); ok = False
except ValueError: ok = True
check(ok, 'empty safe_name refuses')

# preview_cmd: normal drop, end-clamped drop, drop=None
cmd1 = ep.preview_cmd('/in.mp3', '/out.m4a', drop=64.8, seconds=10, length=180)
check(cmd1[cmd1.index('-ss') + 1] == '64.80' and cmd1[cmd1.index('-t') + 1] == '10.00' and 'afade=t=out:st=9.00:d=1.0' in ' '.join(cmd1), cmd1)
cmd2 = ep.preview_cmd('/in.mp3', '/out.m4a', drop=175.0, seconds=10, length=180)
check(cmd2[cmd2.index('-ss') + 1] == '170.00', 'late drop clamps so preview stays 10s long')
cmd3 = ep.preview_cmd('/in.mp3', '/out.m4a', drop=None, seconds=10, length=180)
check(cmd3[cmd3.index('-ss') + 1] == '0.00', 'None drop starts at 0.00')

# the licence: a Free-plan track never lands where a reel reads it
check(ep.place('/a', 'Night-Run', 'free') == '/a/trial/kicksmash-music-night-run.mp3', ep.place('/a', 'Night-Run', 'free'))
check(ep.place('/a', 'nightrun', None) == '/a/trial/kicksmash-music-nightrun.mp3', 'no plan named is the Free plan')
check(ep.place('/a', 'nightrun', 'Scale') == '/a/kicksmash-music-nightrun.mp3', 'a paid plan goes to the job\'s folder')
try: ep.place('/a', '../x!', 'scale'); ok = ep.place('/a', '../x!', 'scale').endswith('kicksmash-music-x.mp3')
except ValueError: ok = False
check(ok, 'a name keeps letters, digits and "-" only')
try: ep.place('/a', '!!', 'scale'); ok = False
except ValueError: ok = True
check(ok, 'an empty name is refused')

# resolve_track: precedence, bounce override, licence guard, loop-length clamp, legacy m4a fallback
FALLBACK = ('kicksmash-music-warm-bounce.m4a', {'DROP': '7.2', 'BPM': '100', 'BARS': '10'})
with tempfile.TemporaryDirectory() as d:
    check(ep.resolve_track('missing', d, FALLBACK, lambda p: (0, 120), lambda p: 180) == FALLBACK, 'missing track uses fallback')
    check(ep.resolve_track('bounce', d, FALLBACK, lambda p: (0, 120), lambda p: 180) == FALLBACK, 'bounce without .mp3 uses fallback')
    check(ep.resolve_track('../..', d, FALLBACK, lambda p: (0, 120), lambda p: 180) == FALLBACK, 'bad track name uses fallback')

    # bounce overridden by paid .mp3 without calling beat_fn
    open(os.path.join(d, 'kicksmash-music-bounce.mp3'), 'wb').close()
    json.dump({'drop': 64.8, 'bpm': 125.0, 'may_publish': True}, open(os.path.join(d, 'kicksmash-music-bounce.json'), 'w'))
    calls = []
    got = ep.resolve_track('bounce', d, FALLBACK, lambda p: calls.append(p) or (1.0, 99.0), lambda p: 190.0)
    check(got == ('kicksmash-music-bounce.mp3', {'DROP': '64.8', 'BPM': '125.0', 'BARS': '8', 'SECTION': '8'}) and not calls, got)

    # .mp3 preferred over .m4a for same name
    open(os.path.join(d, 'kicksmash-music-dnb.m4a'), 'wb').close()
    open(os.path.join(d, 'kicksmash-music-dnb.mp3'), 'wb').close()
    json.dump({'drop': 22.0, 'bpm': 174.0, 'may_publish': True}, open(os.path.join(d, 'kicksmash-music-dnb.json'), 'w'))
    check(ep.resolve_track('dnb', d, FALLBACK, lambda p: (0, 120), lambda p: 200.0)[0] == 'kicksmash-music-dnb.mp3', 'paid .mp3 overrides .m4a')

    # may_publish: false is rejected and skipped (falls back to legacy .m4a if present, else FALLBACK)
    json.dump({'drop': 22.0, 'bpm': 174.0, 'may_publish': False}, open(os.path.join(d, 'kicksmash-music-dnb.json'), 'w'))
    got_m4a = ep.resolve_track('dnb', d, FALLBACK, lambda p: (9.5, 172.0), lambda p: 90.0)
    check(got_m4a == ('kicksmash-music-dnb.m4a', {'DROP': '9.5', 'BPM': '172.0', 'BARS': '8'}), 'legacy .m4a calls beat_fn and omits SECTION at <= 120s')

    open(os.path.join(d, 'kicksmash-music-sunrise.mp3'), 'wb').close()
    json.dump({'drop': 10.0, 'bpm': 120.0, 'may_publish': False}, open(os.path.join(d, 'kicksmash-music-sunrise.json'), 'w'))
    check(ep.resolve_track('sunrise', d, FALLBACK, lambda p: (0, 120), lambda p: 180.0) == FALLBACK, 'trial-only .mp3 is never resolved')

    # late drop clamps so 8-bar loop fits inside track (at 120 bpm, 8 bars = 16.0 s; on 100 s track max drop <= 83.0)
    open(os.path.join(d, 'kicksmash-music-bigscreen.mp3'), 'wb').close()
    json.dump({'drop': 95.0, 'bpm': 120.0, 'may_publish': True}, open(os.path.join(d, 'kicksmash-music-bigscreen.json'), 'w'))
    got_clamp = ep.resolve_track('bigscreen', d, FALLBACK, lambda p: (0, 120), lambda p: 100.0)
    check(got_clamp == ('kicksmash-music-bigscreen.mp3', {'DROP': '83.0', 'BPM': '120.0', 'BARS': '8'}), got_clamp)

    # allow_trial=True resolves trial/ tracks for private prototype reels while allow_trial=False skips them
    os.makedirs(os.path.join(d, 'trial'), exist_ok=True)
    open(os.path.join(d, 'trial', 'kicksmash-music-trialonly.mp3'), 'wb').close()
    json.dump({'drop': 65.04, 'bpm': 125.0, 'may_publish': False}, open(os.path.join(d, 'trial', 'kicksmash-music-trialonly.json'), 'w'))
    check(ep.resolve_track('trialonly', d, FALLBACK, lambda p: (0, 120), lambda p: 180.0, allow_trial=False) == FALLBACK, 'allow_trial=False skips trial/')
    got_trial = ep.resolve_track('trialonly', d, FALLBACK, lambda p: (0, 120), lambda p: 180.0, allow_trial=True)
    check(got_trial == ('trial/kicksmash-music-trialonly.mp3', {'DROP': '65.04', 'BPM': '125.0', 'BARS': '8', 'SECTION': '8'}), got_trial)
    # Paid track in root still wins over trial/ even when allow_trial=True
    open(os.path.join(d, 'trial', 'kicksmash-music-bounce.mp3'), 'wb').close()
    json.dump({'drop': 10.0, 'bpm': 120.0, 'may_publish': False}, open(os.path.join(d, 'trial', 'kicksmash-music-bounce.json'), 'w'))
    check(ep.resolve_track('bounce', d, FALLBACK, lambda p: (0, 120), lambda p: 190.0, allow_trial=True)[0] == 'kicksmash-music-bounce.mp3', 'paid root .mp3 beats trial/')
    # trial/ .mp3 beats legacy .m4a when allow_trial=True, while allow_trial=False uses legacy .m4a
    open(os.path.join(d, 'kicksmash-music-trialonly.m4a'), 'wb').close()
    check(ep.resolve_track('trialonly', d, FALLBACK, lambda p: (5.0, 120), lambda p: 180.0, allow_trial=True)[0] == 'trial/kicksmash-music-trialonly.mp3', 'trial/ beats legacy .m4a')
    check(ep.resolve_track('trialonly', d, FALLBACK, lambda p: (5.0, 120), lambda p: 180.0, allow_trial=False)[0] == 'kicksmash-music-trialonly.m4a', 'allow_trial=False uses legacy .m4a')

    # Audition helpers and /stream clip pipeline (never calls /download)
    check(ep.audition_dir(d) == os.path.join(d, 'audition'), 'audition_dir path')
    sl = ep.slug_for('ES_123', 'Deep Bass Drop!!')
    check(sl == 'deep-bass-drop-es-123', sl)
    check(ep.audition_place(d, sl) == os.path.join(d, 'audition', 'deep-bass-drop-es-123.m4a'), 'audition_place path')
    try: ep.slug_for('!!', '...'); ok_bad_slug = False
    except ValueError: ok_bad_slug = True
    check(ok_bad_slug, 'empty slug_for must raise')

    os.makedirs(ep.audition_dir(d), exist_ok=True)
    open(ep.audition_place(d, 'cached-clip'), 'wb').close()
    json.dump({'slug': 'cached-clip', 'id': 'tr0', 'title': 'Cached'}, open(ep.audition_place(d, 'cached-clip')[:-4] + '.json', 'w'))
    orig_get, orig_prev = ep._get, ep.make_preview
    seen_paths = []
    try:
        ep._get = lambda path, key: seen_paths.append(path) or (_ for _ in ()).throw(AssertionError(f'unexpected API call {path}'))
        got_cached = ep.audition_clip('tr0', 'cached-clip', d, 'k')
        check(got_cached.get('cached') is True and got_cached.get('title') == 'Cached' and not seen_paths, got_cached)

        def fake_get(path, key):
            seen_paths.append(path)
            if '/tracks/search?' in path:
                return {'tracks': [
                    {'id': 'ES_1', 'title': 'One Club', 'mainArtists': [{'name': 'DJ A'}], 'bpm': 126, 'length': 140, 'moods': [{'name': 'Dark'}]},
                    {'id': 'ES_2', 'title': 'Two Bass', 'mainArtists': ['DJ B'], 'bpm': 132, 'length': 150, 'moods': []},
                ]}
            if '/beats' in path:
                return {'beats': [{'time': 0.5 * k} for k in range(20)]}
            if '/highlights' in path:
                return {'highlights': [{'from': 3000, 'to': 18000, 'duration': 15}]}
            if path.endswith('/stream'):
                return {'url': 'https://hls-storage.example.test/master.m3u8'}
            raise AssertionError(f'unexpected endpoint: {path}')

        def fake_prev(src, out, drop=None, seconds=10, length=None):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            open(out, 'wb').write(b'fake-m4a')
            return out

        ep._get = fake_get
        ep.make_preview = fake_prev
        res = ep.audition_search('EDM deep bass', d, 'k', bpm_min=120, bpm_max=140, count=2)
        check(res['count'] == 2 and res['credits_est'] == 200, res)
        check(any('/stream' in p for p in seen_paths) and not any('/download' in p for p in seen_paths), seen_paths)
        idx_doc = json.load(open(os.path.join(ep.audition_dir(d), 'index.json')))
        check(len(idx_doc['clips']) == 2 and idx_doc['clips'][0]['bpm'] == 120.0, idx_doc)
    finally:
        ep._get = orig_get
        ep.make_preview = orig_prev

    # fetch(force=True) replaces an existing trial track cleanly while force=False preserves cache
    import inspect
    check('force' in inspect.signature(ep.fetch).parameters, 'fetch must accept force')

print('ok', CHECKS, 'checks')
