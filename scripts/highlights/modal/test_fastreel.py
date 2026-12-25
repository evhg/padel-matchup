"""Unit checks for scripts/highlights/modal/fastreel.py pure helpers and Report.post retry hardening."""
import io
import json
import os
import shutil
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
_out, sys.stdout = sys.stdout, sys.stderr      # what the job prints is a note: stdout gets the one line of the result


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
    c_req = fastreel.choices_of({'choices': cpath}, {'music': 'bounce', 'crowd': False, 'numbers': False})
    ok(c_req['crowd'] is False and c_req['numbers'] is False, f'choices_of ignored request crowd/numbers: {c_req}')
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

# 7. Atomic writes & score_bridge serve-snapping / running-score wiring exist in fastreel.py source.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fastreel.py')).read()
ok('reel.json.tmp' in src and "ans_path + '.tmp'" in src, 'atomic writes missing from fastreel.py')
ok('score_bridge.snap_serves_from_engine(' in src and 'apply_whole_film_score(' in src, 'score_bridge wiring missing from fastreel.py')
ok('score_bridge.select_scored_stretches(' in src and 'score_bridge.has_placeholder_names(' in src, 'scored stretches or placeholder guard missing from fastreel.py')

# 8. Dry run with publish_private routes reels to /vol/reels and seed_score_dir copies score artifacts safely.
p_priv = fastreel.paths({'dry': True, 'publish_private': True, 'out': 'test/proto', 'video': 'match6/video.mov'})
ok(p_priv['reels'] == '/vol/reels' and p_priv['W'] == '/vol/test/proto/work', p_priv)
p_iso = fastreel.paths({'dry': True, 'out': 'test/proto', 'video': 'match6/video.mov'})
ok(p_iso['reels'] == '/vol/test/proto/reels', p_iso)
with tempfile.TemporaryDirectory() as td_seed:
    src_d = os.path.join(td_seed, 'src'); dst_d = os.path.join(td_seed, 'dst'); os.makedirs(src_d)
    json.dump({'ok': True}, open(os.path.join(src_d, 'score-engine.json'), 'w'))
    json.dump({'tier': 'points'}, open(os.path.join(src_d, 'score-sets.json'), 'w'))
    copied = fastreel.seed_score_dir({'score_dir': src_d}, dst_d)
    ok(copied == ['score-engine.json', 'score-sets.json'] and os.path.isfile(os.path.join(dst_d, 'score-engine.json')), copied)
    ok(fastreel.seed_score_dir({'score_dir': src_d}, dst_d) == [], 'unchanged files must not be overwritten')
    # When score_dir produces a newer recount (e.g. Step M2 lifting sets -> games), refresh atomically on re-render.
    ss_src = os.path.join(src_d, 'score-sets.json')
    json.dump({'tier': 'games'}, open(ss_src, 'w'))
    newer = os.path.getmtime(os.path.join(dst_d, 'score-sets.json')) + 5.0
    os.utime(ss_src, (newer, newer))
    refreshed = fastreel.seed_score_dir({'score_dir': src_d}, dst_d)
    ok(refreshed == ['score-sets.json'] and json.load(open(os.path.join(dst_d, 'score-sets.json')))['tier'] == 'games', refreshed)
    # cached_serve_reads avoids paying twice on cached re-renders.
    cache_p = os.path.join(dst_d, 'serves-cache.json')
    calls = []
    def fake_map(jobs):
        calls.append(len(jobs))
        return [(j[0], {'result': {'serve_t': 12.5, 'sure': 'high'}, 'cost': 0.055, 'sheets': 7, 'provider': 'roteo', 'failures': []}) for j in jobs]
    j_list = [('c0', 'v.mp4', 0.0, 25.0, 22.0), ('c1', 'v.mp4', 25.0, 50.0, 47.0)]
    g1, c1 = fastreel.cached_serve_reads(cache_p, j_list, fake_map)
    ok(c1 == 0 and calls == [2] and round(sum(v['cost'] for v in g1.values()), 3) == 0.11, (g1, c1, calls))
    g2, c2 = fastreel.cached_serve_reads(cache_p, j_list, fake_map)
    ok(c2 == 2 and calls == [2] and sum(v['cost'] for v in g2.values()) == 0.0 and g2['c0']['result']['serve_t'] == 12.5, (g2, c2, calls))
    # seed_serve_cache_from_points converts legacy reader serves from points.json into serves-cache.json ($0 re-render).
    leg_pts = os.path.join(dst_d, 'legacy-points.json')
    leg_cache = os.path.join(dst_d, 'legacy-cache.json')
    json.dump({'points': [
        {'id': 'c0', 'serve_t': 11.4, 'last_t': 22.0, 'serve_by': 'reader'},
        {'id': 'c1', 'serve_t': 30.0, 'last_t': 47.0, 'serve_by': 'engine'},
    ]}, open(leg_pts, 'w'))
    seeded_n = fastreel.seed_serve_cache_from_points(leg_pts, leg_cache, {0: (0.0, 25.0), 1: (25.0, 50.0)})
    ok(seeded_n == 1, seeded_n)
    g3, c3 = fastreel.cached_serve_reads(leg_cache, [j_list[0]], fake_map)
    ok(c3 == 1 and g3['c0']['result']['serve_t'] == 11.4 and g3['c0']['cost'] == 0.0, (g3, c3))

# 8. apply_whole_film_score writes atomic score-sets.json when score-engine.json passes honest.tiers(),
#    and falls back to no_winners + strips claims when score-engine.json is absent.
with tempfile.TemporaryDirectory() as td:
    mdir = os.path.join(td, 'match')
    os.makedirs(mdir)
    pts_6_0 = []
    for g in range(6):
        for i in range(4):
            pts_6_0.append({
                'serve_t': round(100.0 + g * 120.0 + i * 20.0, 2),
                'dead_t': round(100.0 + g * 120.0 + i * 20.0 + 10.0, 2),
                'set': 1, 'server': f'P{g % 2}', 'won': 0, 'read': 0, 'confidence': 0.9,
                'rule': 'adv', 'side': 'R' if i % 2 == 0 else 'L', 'side_fits': True, 'game_margin': 5.0,
                'before': {'serving': g % 2, 'sets': [0, 0], 'games': [g, 0], 'p': [i, 0]},
            })
    json.dump({'clips': [[95.0, 125.0]]}, open(os.path.join(td, 'film.json'), 'w'))
    json.dump({'stretches': [[0.0, 30.0]]}, open(os.path.join(mdir, 'stretches.json'), 'w'))
    json.dump({'rallies': 26}, open(os.path.join(mdir, 'film-plan.json'), 'w'))
    json.dump({'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_6_0},
              open(os.path.join(mdir, 'score-engine.json'), 'w'))
    json.dump({'points': [{'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'dead_t': 15.0}]},
              open(os.path.join(mdir, 'points.json'), 'w'))
    req = {'matches': [{'score': '6-0', 'title_a': 'Aces', 'title_b': 'Lobs'}]}
    sc = fastreel.apply_whole_film_score(mdir, req, include_numbers=True)
    ok(sc['shown'] is True and sc['tier'] == 'points' and sc['points_shown'] == 24, f'apply_whole_film_score wrong: {sc}')
    ok(os.path.isfile(os.path.join(mdir, 'score-sets.json')), 'score-sets.json must be written when proven')
    pts_after = json.load(open(os.path.join(mdir, 'points.json')))
    ok(pts_after.get('score_box') is True and pts_after['points'][0]['won'] == 0, f'points.json not updated: {pts_after}')

    # Without score-engine.json -> legacy fallback (no_winners, score_box stripped).
    os.remove(os.path.join(mdir, 'score-engine.json'))
    sc_leg = fastreel.apply_whole_film_score(mdir, req, include_numbers=True)
    ok(sc_leg['shown'] is False and sc_leg['why'] == 'no_winners', f'legacy fallback wrong: {sc_leg}')
    pts_leg = json.load(open(os.path.join(mdir, 'points.json')))
    ok('score_box' not in pts_leg and 'won' not in pts_leg['points'][0], f'legacy claims not stripped: {pts_leg}')

# 9. who_cache_valid skips redundant who.py only when state=='sure', matches are identical, and names-answer is not newer.
with tempfile.TemporaryDirectory() as td_who:
    m_req = {'matches': [{'code': 'M1', 'score': '6-7', 'title_a': 'Ana & Bo', 'title_b': 'Cy & Di'}]}
    ok(fastreel.who_cache_valid(td_who, m_req) is False, 'empty dir must not hit who cache')
    json.dump({'state': 'sure'}, open(os.path.join(td_who, 'who.json'), 'w'))
    json.dump(m_req, open(os.path.join(td_who, 'request.json'), 'w'))
    json.dump({'clips': []}, open(os.path.join(td_who, 'clips.json'), 'w'))
    json.dump({}, open(os.path.join(td_who, 'ident-m1.json'), 'w'))
    json.dump({}, open(os.path.join(td_who, 'match-1.json'), 'w'))
    ok(fastreel.who_cache_valid(td_who, m_req) is True, 'matching sure state must hit who cache')
    changed_req = {'matches': [{'code': 'M1', 'score': '6-7', 'title_a': 'New Name', 'title_b': 'Cy & Di'}]}
    ok(fastreel.who_cache_valid(td_who, changed_req) is False, 'changed matches must invalidate who cache')
    ans_f = os.path.join(td_who, 'names-answer.json')
    json.dump({'names': {'0': '1'}}, open(ans_f, 'w'))
    newer_t = os.path.getmtime(os.path.join(td_who, 'who.json')) + 5.0
    os.utime(ans_f, (newer_t, newer_t))
    ok(fastreel.who_cache_valid(td_who, m_req, ans_f) is False, 'newer names-answer must invalidate who cache')
    # names that are not sure: valid only when who.py wrote the files of the next steps ("goes_on"), and until there is a newer file of known faces
    for doc, valid in (({'state': 'names'}, False), ({'state': 'names', 'goes_on': True}, True)):
        json.dump(doc, open(os.path.join(td_who, 'who.json'), 'w'))
        ok(fastreel.who_cache_valid(td_who, m_req) is valid, f'who cache of {doc}')
    who_t = os.path.getmtime(os.path.join(td_who, 'who.json'))
    for dt, valid in ((-5.0, True), (0.0, False), (5.0, False)):
        os.utime(ans_f, (who_t + dt, who_t + dt))
        ok(fastreel.who_cache_valid(td_who, m_req, '', ans_f) is valid and fastreel.who_cache_valid(td_who, m_req, ans_f) is valid, f'known faces, or an answer, {dt} s after who.json')
    ok(fastreel.who_cache_valid(td_who, dict(m_req, ask_names=True)) is False, 'a run that must ask does not use the work of a run that went on')
    json.dump({'state': 'sure'}, open(os.path.join(td_who, 'who.json'), 'w')); os.utime(ans_f, (who_t + 99, who_t + 99))
    ok(fastreel.who_cache_valid(td_who, dict(m_req, ask_names=True)) is True, 'with sure names there is nothing to ask')
    ok(fastreel.who_cache_valid(td_who, m_req, '', ans_f) is True, 'new faces change nothing when every name is sure')

# court_of: court-source.json says the confidence that court.json has (a court of the plain finder is coarse: 0.3 at the most).
with tempfile.TemporaryDirectory() as td_c:
    def _finder(cmd, **k):
        court = {'H': [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 'accuracy': 'coarse', 'confidence': 0.3}
        json.dump(court, open(os.path.join(td_c, 'court.json'), 'w'))
        json.dump({'status': 'ok', 'confidence': 0.85, 'court': court}, open(os.path.join(td_c, 'court-find.json'), 'w'))
        return types.SimpleNamespace(stdout='', stderr='', returncode=0)
    _sub = fastreel.subprocess
    fastreel.subprocess = types.SimpleNamespace(run=_finder)
    try: src_c = fastreel.court_of({}, td_c)
    finally: fastreel.subprocess = _sub
    ok(src_c['source'] == 'found' and src_c['confidence'] == 0.3 and json.load(open(os.path.join(td_c, 'court-source.json')))['confidence'] == 0.3, src_c)

# court_of with the exact court of the film (a whole film): exact passes, exact refused, no answer, a drawn court, a cut, a second run, the store's court.
_COARSE = {'H': [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 'accuracy': 'coarse', 'accuracy_px': 40.0, 'confidence': 0.3}
_EXACT = {'H': [[2, 0, 0], [0, 2, 0], [0, 0, 1]], 'accuracy': 'exact', 'accuracy_px': 6.0, 'confidence': 0.9, 'usable_s': [0.0, 5400.0], 'no_camera_s': [[2858.0, 2862.0]],
          'camera': {'C': [5.0, 0.0, 2.0]}, 'camera_4k': {'C': [5.0, 0.0, 2.0]}, 'accuracy_cm': 1.2, 'accuracy_at': [8.8, 3.05], 'uncertainty': {'n_boot': 100}, 'exact': {'rms_px': 0.7}, 'drift': [{'t0': 0.0, 't1': 5400.0}], 'pieces': [{'t0': 0.0, 't1': 5400.0}], 'err_floor_at': [[0.0, 10.0], [0.0, 20.0]]}


def court_run(req, exact, finder='ok', again=None, place=None):
    """court_of in a new match folder: what it returned, the files it left, and how many times each tool ran. again: `exact` of a second run."""
    calls = {'finder': 0, 'exact': 0}
    with tempfile.TemporaryDirectory() as td:
        def find(cmd, **k):
            calls['finder'] += 1
            if finder != 'ok': json.dump({'status': 'not_sure', 'reason': 'few_lines', 'detail': 'x'}, open(os.path.join(td, 'court-find.json'), 'w'))
            else:
                json.dump(_COARSE, open(os.path.join(td, 'court.json'), 'w'))
                json.dump({'status': 'ok', 'confidence': 0.85, 'court': _COARSE}, open(os.path.join(td, 'court-find.json'), 'w'))
            return types.SimpleNamespace(stdout='', stderr='', returncode=0)

        def call(x):
            def f():
                calls['exact'] += 1
                if isinstance(x, Exception): raise x
                return json.loads(json.dumps(x))
            return f if x is not None else None
        keep = fastreel.subprocess, fastreel.os.path.exists, getattr(fastreel, 'open', None)
        fastreel.subprocess = types.SimpleNamespace(run=find)
        if place:      # /vol/courts/<place>.json is on the store: here it is a file in the folder
            json.dump(place, open(os.path.join(td, 'store.json'), 'w')); at = lambda q: os.path.join(td, 'store.json') if str(q).startswith('/vol/courts/') else q
            fastreel.os.path.exists = lambda q, _e=keep[1]: _e(at(q)); fastreel.open = lambda q, *a, **k: open(at(q), *a, **k)
        try:
            out = fastreel.court_of(req, td, call(exact)); first = dict(calls)
            out2 = fastreel.court_of(req, td, call(again)) if again is not None else None
        finally:
            fastreel.subprocess, fastreel.os.path.exists = keep[:2]
            if place: del fastreel.open
        doc = lambda n: json.load(open(os.path.join(td, n))) if os.path.exists(os.path.join(td, n)) else None
        return types.SimpleNamespace(out=out, out2=out2, calls=first, calls2=calls, court=doc('court.json'), source=doc('court-source.json'), H=doc('court-H.json'), report=doc('court-exact.json'))


_PASS = {'status': 'ok', 'court': _EXACT, 'exact': {'status': 'ok'}, 'seconds': 400}
_REFUSED = {'status': 'ok', 'court': _COARSE, 'exact': {'status': 'failed', 'why': ['the phone moved at 40 places']}, 'seconds': 400}
r = court_run({}, _PASS)
ok(r.court == _EXACT and r.H == {'H': _EXACT['H']} and r.calls == {'finder': 0, 'exact': 1}, f'exact passes: court.json is the exact file with its drift track, and the finder does not run: {r}')
ok(r.source == r.out and r.out['source'] == 'found' and r.out['accuracy'] == 'exact' and r.out['no_camera_s'] == [[2858.0, 2862.0]] and r.report['status'] == 'ok', f'exact passes: court-source.json: {r.source}')
r = court_run({}, _REFUSED)
ok(r.court == _COARSE and r.calls == {'finder': 1, 'exact': 1} and r.H == {'H': _COARSE['H']}, f'exact refused: the coarse court of the finder: {r}')
ok(r.source['source'] == 'found' and r.source['accuracy'] == 'coarse' and r.source['confidence'] == 0.3 and r.source['exact']['status'] == 'failed' and r.source['exact']['why'] == ['the phone moved at 40 places'], f'exact refused: court-source.json says why: {r.source}')
r = court_run({}, {'status': 'not_sure', 'reason': 'few_lines', 'detail': 'the back glass is not in the picture', 'seconds': 3})
ok(r.court == _COARSE and r.source['exact']['why'] == ['few_lines: the back glass is not in the picture'], f'the exact tool found no court: {r.source}')
r = court_run({}, TimeoutError('no answer in 1200 s'))
ok(r.court == _COARSE and r.source['exact']['status'] == 'failed' and 'TimeoutError: no answer in 1200 s' in r.source['exact']['why'][0], f'no answer in time: coarse, with the reason: {r.source}')
drawn = {'H': [[3, 0, 0], [0, 3, 0], [0, 0, 1]], 'lines': {'net': 1}}
r = court_run({'court': drawn}, _PASS)
ok(r.court == drawn and r.source['source'] == 'request' and r.calls == {'finder': 0, 'exact': 0}, f'a court that a person drew stays: {r}')
# an exact court that is not measured on this film, in the request or in the store: coarse, with the confidence of a coarse court and without the fields of its fit
_OTHER = {'H': _EXACT['H'], 'camera': _EXACT['camera'], 'accuracy': 'coarse', 'accuracy_px': 40.0, 'confidence': 0.3}
r = court_run({'court': _EXACT}, _PASS)
ok({k: v for k, v in r.court.items() if k != 'exact'} == _OTHER and r.court['exact']['status'] == 'failed' and 'request' in r.court['exact']['why'] and r.source == {'source': 'request', 'accuracy': 'coarse'}, f'an exact court in the request: {r}')
r = court_run({}, None)
ok(r.court == _COARSE and r.source['exact']['status'] == 'not_run' and 'film time' in r.source['exact']['why'][0], f"a phone's cut: {r.source}")
r = court_run({}, _PASS, again=_REFUSED)
ok(r.court == _EXACT and r.out2 == r.source and r.out2['accuracy'] == 'exact' and r.calls2 == {'finder': 0, 'exact': 1}, f'a second run keeps the exact court: {r}')
r = court_run({}, _REFUSED, again=_PASS)
ok(r.court == _COARSE and r.out2 == r.source and r.out2['accuracy'] == 'coarse' and r.calls2 == {'finder': 1, 'exact': 1}, f'a second run keeps the coarse court: {r}')
r = court_run({'place': 'club'}, _REFUSED, finder='not_sure', place=_EXACT)
ok(r.source['source'] == 'place' and r.source['reason'] == 'few_lines' and r.source['exact']['status'] == 'failed', f"the store's court: {r.source}")
ok({k: v for k, v in r.court.items() if k != 'exact'} == _OTHER and r.court['exact']['status'] == 'failed' and r.source['accuracy'] == 'coarse', f'a court that is exact for another film is coarse for this one: {r.court}')
try: court_run({}, _REFUSED, finder='not_sure'); stop = ''
except RuntimeError as e: stop = str(e)
ok('few_lines' in stop and 'no court lines' in stop, f'no court at all stops the job: {stop!r}')


# run_make starts the exact court of a whole film beside the step "clips", and `court_of` gets its answer with a limit in time.
class _Stop(Exception): pass


def make_run(req, chosen=False, answer=_PASS, stuck=False, go=False, before=None):
    """answer: what the wait gives (an exception is raised). stuck: cancel fails too. go: the run goes on after the court, to the step that finds the players.
    before: files that the work folder has. -> "disk": what is on the volume when the run stops, by its last commit."""
    seen = {'spawn': [], 'timeout': None, 'cancel': 0, 'order': []}
    with tempfile.TemporaryDirectory() as td:
        film = os.path.join(td, 'film.mov'); open(film, 'w').close(); os.makedirs(os.path.join(td, 'work', 'match'))
        open(os.path.join(td, 'work', 'clean4k.mp4'), 'w').close(); json.dump({'stretches': [[0, 5]]}, open(os.path.join(td, 'work', 'match', 'stretches.json'), 'w'))
        if chosen: json.dump({'source': 'found'}, open(os.path.join(td, 'work', 'match', 'court-source.json'), 'w'))
        for f, d in (before or {}).items(): json.dump(d, open(os.path.join(td, 'work', f), 'w'))
        def commit(): seen['disk'] = {f: json.load(open(os.path.join(td, 'work', 'match', f))) for f in ('film-plan.json', 'plan-points.json') if os.path.exists(os.path.join(td, 'work', 'match', f))}
        def get(timeout=None):
            seen['timeout'] = timeout
            if isinstance(answer, Exception): raise answer
            return answer
        def cancel():
            seen['cancel'] += 1
            if stuck: raise RuntimeError('no such call')
        def spawn(v): seen['spawn'].append(v == film); return types.SimpleNamespace(get=get, cancel=cancel)
        def court_of(req, M, exact=None):
            try: seen['exact'] = exact and exact()
            except Exception as e: seen['exact'] = e
            seen['order'].append('court')
            if not go: raise _Stop()
            json.dump({'accuracy': 'exact'}, open(f'{M}/court.json', 'w'))
        def find(W, req, ans): seen['order'].append('players, court ' + json.load(open(f'{W}/match/court.json'))['accuracy']); raise _Stop()
        new = {'players': types.SimpleNamespace(remote=find), 'court_exact': types.SimpleNamespace(spawn=spawn), 'court_of': court_of, 'vol': types.SimpleNamespace(reload=lambda: None, commit=commit),
               'paths': lambda req: {'W': os.path.join(td, 'work'), 'video': film, 'choices': os.path.join(td, 'choices.json'), 'answer': '', 'reels': td, 'up': None}}
        keep = {k: getattr(fastreel, k, None) for k in new}
        for k, v in new.items(): setattr(fastreel, k, v)
        try: fastreel.run_make(dict({'dry': True, 'matches': [{'code': 'M1', 'players': []}]}, **req))
        except _Stop: pass
        finally:
            for k, v in keep.items(): setattr(fastreel, k, v)
    return seen


m = make_run({'whole': True})
ok(m['spawn'] == [True] and m['timeout'] == fastreel.EXACT_WAIT and m['exact'] == _PASS and m['cancel'] == 0, f'a whole film: {m}')
m = make_run({'whole': True}, answer=TimeoutError())
ok(m['cancel'] == 1 and str(m['exact']) == f'court_exact: no answer in {fastreel.EXACT_WAIT} s (TimeoutError)', f'a time limit with no text gets one: {m}')
for stuck in (False, True):
    m = make_run({'whole': True}, answer=TimeoutError('no answer'), stuck=stuck)
    ok(m['cancel'] == 1 and isinstance(m['exact'], TimeoutError), f'no answer in time: the call is cancelled, and court_of gets the reason: {m}')
ok(make_run({'whole': True, 'court': drawn})['spawn'] == [] and make_run({'whole': True}, chosen=True)['spawn'] == [] and make_run({})['spawn'] == [], 'a drawn court, a court that is chosen, and a cut start no exact court')
ok(make_run({'whole': True}, go=True)['order'] == ['court', 'players, court exact'], 'the court file is there before the step that finds the players: who.py and track.py read it')



# The names step: the job goes on with names that are not sure, and no page asks a player; "ask_names" stops it, as before.
def names_run(ask, near=1, **req):
    """run_make from the step "players" to the openings: what it posted, what it returned, the matches that get an opening, the files beside the upload."""
    seen = {'posts': [], 'openings': None}
    with tempfile.TemporaryDirectory() as td:
        W = os.path.join(td, 'work'); M = os.path.join(W, 'match'); os.makedirs(os.path.join(M, 'names')); film = os.path.join(td, 'film.mov'); open(film, 'w').close(); open(os.path.join(W, 'clean4k.mp4'), 'w').close()
        J = lambda doc, name: json.dump(doc, open(os.path.join(M, name), 'w'))
        J({'stretches': [[0, 5]]}, 'stretches.json'); J({'tracks': []}, 'names/names.json')
        def find(W_, req_, ans):
            if not (ask and req_.get('ask_names')): J({'clips': [{'a': 0, 'b': 5, 'match': near, 'near': [0, 1]}]}, 'clips.json'); J({}, f'ident-m{near}.json'); [J({}, f'match-{m}.json') for m in (1, 2)]
            return {'who': {'state': 'names' if ask else 'sure', 'ask': ask}, 'times': {}, 'log': ''}
        def opens(W_, matches, *a): seen['openings'] = matches; raise _Stop()
        new = {'players': types.SimpleNamespace(remote=find), 'court_of': lambda *a: {}, 'openings': types.SimpleNamespace(spawn=opens), 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None),
               'paths': lambda r: {'W': W, 'video': film, 'choices': os.path.join(td, 'choices.json'), 'answer': '', 'reels': td, 'up': None}}
        os.environ.setdefault('REELS_HOST', 'https://reels.test'); keep = {k: getattr(fastreel, k) for k in new}; post = fastreel.Report.post; fastreel.Report.post = lambda self, body, **k: seen['posts'].append(body)
        for k, v in new.items(): setattr(fastreel, k, v)
        try: seen['result'] = fastreel.run_make({'dry': True, 'matches': [{'code': 'M1', 'players': []}, {'code': 'M2', 'players': []}], **req})
        except _Stop: seen['result'] = 'goes on'
        finally:
            fastreel.Report.post = post
            for k, v in keep.items(): setattr(fastreel, k, v)
        seen['asked'] = os.path.exists(os.path.join(td, 'test', 'names.json'))
    seen['waits'] = [b for b in seen['posts'] if 'waiting' in (b.get('progress') or {})]
    return seen


n = names_run([0, 1, 2, 3])
ok(n['result'] == 'goes on' and n['waits'] == [] and n['asked'], f'no name is sure: the question is written, nobody waits for an answer: {n}')
ok([b['progress']['step'] for b in n['posts']][-2:] == ['players', 'players'] and n['openings'] == '1', f'the step "players" is done for both matches: {n}')
n = names_run([0, 1, 2, 3], ask_names=True)
ok(n['result']['state'] == 'names' and n['openings'] is None and len(n['waits']) == 2 and n['waits'][0]['progress']['waiting'] == 'names' and n['asked'], f'the switch: the job stops and asks: {n}')
n = names_run([], ask_names=True)
ok(n['result'] == 'goes on' and n['waits'] == [] and not n['asked'], f'the switch with sure names: {n}')
n = names_run([0], near=2)
ok(n['openings'] == '1,2', f'the first match always has its opening, the poster and versus.jpg come from it: {n}')

# court_exact gives the tool the frames that the film report picks (film_report.exact_frames), and does not run it without them.
def exact_run(frames, why):
    seen = {'film_report': None, 'tool': None}
    def pick(path, out, keep=None): seen['film_report'] = path; seen['kept'] = [keep, os.path.isdir(keep)]; return frames, why
    def tool(path, fr=None, work=None, log=None, kept=None): seen['tool'] = (path, fr); seen['given'] = [kept, os.path.isdir(kept)]; return dict(_PASS, _whole={'camera': object()})
    new = {'film_report': types.SimpleNamespace(exact_frames=pick), 'court_find': types.SimpleNamespace(find_court_exact=tool)}
    keep = {k: sys.modules.get(k) for k in new}; sys.modules.update(new); v = fastreel.vol; fastreel.vol = types.SimpleNamespace(reload=lambda: None)
    try: return fastreel.court_exact('film.mov'), seen
    finally:
        fastreel.vol = v
        for k, m in keep.items():
            if m is None: del sys.modules[k]
            else: sys.modules[k] = m


rep, seen = exact_run(['f1', 'f2'], None)
ok(seen['kept'] == seen['given'] and seen['kept'][1] and not os.path.exists(seen['kept'][0]), f'the whole frames of the steady check go to the tool, still there, and are gone after it: {seen}')
ok((seen['film_report'], seen['tool']) == ('film.mov', ('film.mov', ['f1', 'f2'])) and rep['court'] == _EXACT and '_whole' not in rep and 'frames_seconds' in rep, f'the frames of the film report: {seen} {rep}')
rep, seen = exact_run([], 'the film is 1920 px wide')
ok(seen['tool'] is None and rep['status'] == 'not_sure', f'no frames: the tool does not run: {seen}')
r = court_run({}, rep)
ok(r.court == _COARSE and r.source['exact']['why'] == ['no_frames: the film is 1920 px wide'], f'and court-source.json says why: {r.source}')

# "plan": "points": the rallies of the point finder. The best by score, at most 8 and 200 s, in the order of the film; a stretch never runs over the next.
def rally(s, e, sure, a=None, b=None): return {'serve_t': s, 'end_t': e, 'clip': [s - 2 if a is None else a, e + 3 if b is None else b], 'confidence': sure, 'score': round((e - s) * sure, 2)}


p2 = fastreel.stretches_of_points({'points': [{}] * 30, 'reel': [rally(300, 320, 0.9), rally(100, 115, 0.8), rally(500, 512, 0.7)]})
ok(p2 == {'plan': 'points', 'rallies': 30, 'stretches': [[98, 118], [298, 323], [498, 515]], 'serves': [[100, 115], [300, 320], [500, 512]], 'sure': [0.8, 0.9, 0.7]},
   f"the plan of the points: the finder's own clips, the end is the dead ball: {p2}")
many = fastreel.stretches_of_points({'points': [], 'reel': [rally(100 * k, 100 * k + 12 + 0.1 * k, 0.9) for k in range(1, 13)]})
ok(len(many['stretches']) == 8 and many['serves'][0][0] == 500, f'the 8 best: {many}')
long_ = fastreel.stretches_of_points({'points': [], 'reel': [rally(100 * k, 100 * k + 40, 0.9) for k in range(1, 7)] + [rally(900, 912, 0.6)]})
ok(sum(b - a for a, b in long_['stretches']) <= 200 and long_['serves'][-1][0] == 900, f'200 s at most, and a shorter rally still fits: {long_}')
huge = fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 350, 0.9), rally(500, 520, 0.9), rally(600, 795, 0.8)]})
ok(huge['stretches'] == [[598, 798]] and len(huge['bad_clips']) == 1 and 'longer than 200 s' in huge['bad_clips'][0], f'one rally longer than the limit is no reel of its own, not even as the best; one of 200 s fits: {huge}')
beside = fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 114, 0.9, b=114.6), rally(115.5, 130, 0.9, a=114.5)]})
ok(beside['stretches'] == [[98, 114.5], [114.5, 133]], f'the next rally begins at once: no overlap: {beside}')
ok(fastreel.stretches_of_points({'reel': []})['stretches'] == [], 'no sure rally: no stretch')
# odd clips: only the odd one is left out, with the reason, and every plan can be cut
import film_clips
nan, inf, GOOD = float('nan'), float('inf'), rally(300, 320, 0.9)
for what, r in (('no length', rally(100, 115, 0.9, a=100, b=100)), ('the end before the start', rally(100, 115, 0.9, a=120, b=100)), ('no length after rounding', rally(100.001, 100.002, 0.9, a=100.001, b=100.003)),
                ('no start', rally(100, 115, 0.9, a=nan)), ('no end', rally(100, 115, 0.9, b=nan)), ('no limit', rally(100, 115, 0.9, b=inf)), ('no serve', rally(nan, 115, 0.9, a=98, b=118)), ('no dead ball', rally(100, nan, 0.9, b=118)),
                ('no score', dict(rally(100, 115, 0.9), score=nan)), ('no sureness', dict(rally(100, 115, 0.9), confidence=nan)), ('the dead ball before the serve', rally(115, 100, 0.9, a=98, b=118)),
                ('the serve before the clip', rally(100, 115, 0.9, a=101)), ('the dead ball after the clip', rally(100, 115, 0.9, b=114)), ('before the film', rally(-20, -5, 0.9)), ('after the film', rally(1000, 1015, 0.9)),
                ('the dead ball after the film', rally(890, 901, 0.9)), ('a rally of 0.08 s', rally(100, 100.08, 0.9)), ('no clip', {k: v for k, v in rally(100, 115, 0.9).items() if k != 'clip'}),
                ('a clip of one number', dict(rally(100, 115, 0.9), clip=[98])), ('a clip of three numbers', dict(rally(100, 115, 0.9), clip=[98, 118, 5])), ('a score that is nothing', dict(rally(100, 115, 0.9), score=None)),
                ('a serve that is a word', dict(rally(100, 115, 0.9), serve_t='soon')), ('no clip at all', None)):
    for reel in ([r, GOOD], [GOOD, r]):
        x = fastreel.stretches_of_points({'points': [], 'film_s': 900.0, 'reel': reel})
        ok(x['stretches'] == [[298, 323]] and x['serves'] == [[300, 320]] and len(x['bad_clips']) == 1 and film_clips.checked(x['stretches']), f'{what}: {x}')
x = fastreel.stretches_of_points({'points': [], 'film_s': 900.0, 'reel': [rally(1, 15, 0.9), rally(880, 899, 0.9)]})
ok(x['stretches'] == [[0, 18], [878, 899.9]] and 'bad_clips' not in x, f'a clip that hangs over an edge of the film is cut there: {x}')
ok(fastreel.stretches_of_points({'points': [], 'reel': [rally(5000, 5020, 0.9)]})['stretches'] == [[4998, 5023]], 'the length of the film is not known: no clip is judged by it')
for a2, s2, e2 in ((98, 101, 116), (103, 105, 125), (90, 95, 101), (99, 104, 110)):      # the same start, a serve or a dead ball inside the better rally, a rally inside it
    x = fastreel.stretches_of_points({'points': [], 'reel': [rally(s2, e2, 0.5, a=a2), rally(100, 115, 0.9), GOOD]})
    ok(x['serves'] == [[100, 115], [300, 320]] and 'at the same time' in x['bad_clips'][0], f'two rallies at one time: the better one stays: {x}')
x = fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 114, 0.9, b=114.5), rally(114.2, 130, 0.9, a=113.7)]})
ok(x['stretches'] == [[98, 114], [114, 133]] and 'bad_clips' not in x, f'the next clip begins before the dead ball: the border is the dead ball: {x}')
for bad_ in ([[nan, 5]], [[0, nan]], [[0, inf]], [[5, 5]], [[0, 9], [8, 12]], []):
    try: film_clips.checked(bad_); stop = None
    except ValueError as e: stop = str(e)
    ok(stop, f'no cut list: {bad_}')
cp = fastreel.clip_points(p2, [[0.0, 20.0], [20.0, 45.0], [45.0, 62.0]], [[98.0, 118.0], [298.0, 323.0], [498.0, 515.0]])
ok(cp == {'c0': {'serve_t': 2.0, 'dead_t': 17.0, 'sure': 0.8}, 'c1': {'serve_t': 22.0, 'dead_t': 42.0, 'sure': 0.9},
          'c2': {'serve_t': 47.0, 'dead_t': 59.0, 'sure': 0.7}}, f'film time to clip time: {cp}')


def film_run(req, rep=None, found=None, before=None, heard=[[10, 20]], cuts=None):
    """whole_film with made-up steps -> what it did. rep: the report of court_exact (an exception is raised); found: the point finder's output; heard: the
    stretches of the sound plan. "clips" and "used" are read from the last commit: what a job that starts again finds."""
    did = {'sound': 0, 'finder': [], 'cut': None, 'cancel': 0, 'half': []}
    def exact():
        if isinstance(rep, Exception): raise rep
        return rep
    def points(video, court, M):
        did['finder'].append(court)
        def get(timeout=None):
            did['wait'] = timeout
            if isinstance(found, Exception): raise found
            return found
        def cancel(): did['cancel'] += 1
        return types.SimpleNamespace(get=get, cancel=cancel)
    def sound(video): did['sound'] += 1; return {'plan': 'longest', 'rallies': 9, 'stretches': heard}
    def join(W, S, info, parts):
        did['cut'] = [list(x) for x in S]; did['half'].append(info.get('half')); at = 0.0; st = []
        for a, b in S: st.append([at, at + b - a]); at += b - a
        json.dump({'stretches': st}, open(f'{W}/match/stretches.json', 'w')); return {'clean4k': 1, 'proxy': 1, 'frames3': 1, 'film': did['cut']}
    def commit(): shutil.rmtree(f'{td}/disk', ignore_errors=True); shutil.copytree(M, f'{td}/disk')
    new = {'vol': types.SimpleNamespace(reload=lambda: None, commit=commit), 'film_points': types.SimpleNamespace(spawn=points), 'film_sound': types.SimpleNamespace(remote=sound),
           'film_stretch': types.SimpleNamespace(map=lambda jobs: [did['half'].append(j[4].get('half')) or {'i': j[1], 'seconds': 1, **(cuts[j[1]] if cuts else {})} for j in jobs]), 'film_join': types.SimpleNamespace(remote=join), 'probe': lambda v: {}}
    keep = {k: getattr(fastreel, k) for k in new}
    with tempfile.TemporaryDirectory() as td:
        M = f'{td}/match'; os.makedirs(M)
        for f, d in (before or {}).items(): json.dump(d, open(f'{M}/{f}', 'w'))
        for k, v in new.items(): setattr(fastreel, k, v)
        try: did['out'] = fastreel.whole_film({'video': 'film.mov'}, td, M, fastreel.Report({'dry': True, 'matches': []}, 30), req=req, exact=fastreel.once(exact))
        finally:
            for k, v in keep.items(): setattr(fastreel, k, v)
        D = f'{td}/disk'; did['clips'] = json.load(open(f'{D}/plan-points.json')) if os.path.exists(f'{D}/plan-points.json') else None; did['used'] = fastreel.plan_used(req, D)
    return did


EXACT_REP = {'status': 'ok', 'court': {'accuracy': 'exact'}}; FOUND = {'points': [{'serve_t': k} for k in range(5)], 'strange_film': None, 'reel': [rally(300, 320, 0.9), rally(100, 115, 0.8)], 'seconds': 7}
f = film_run({}, EXACT_REP, FOUND)
ok(f['sound'] == 1 and not f['finder'] and f['clips'] is None and f['used'] is None and f['out']['plan'] == 'longest', f'without the switch nothing changes: {f}')
ok([film_run(r, EXACT_REP, FOUND)['half'] for r in ({}, {'clean_half': False}, {'clean_half': 'false'}, {'clean_half': True})] == [[False] * 2] * 3 + [[True] * 2], 'clean_half goes to each cut and to the join; a word is not true')
CUTS = [{'by': 'chip'}, {'by': 'software', 'holes': [[1.0, 2.0]], 'silence': 0.5}, {'by': 'chip'}]
f = film_run({}, EXACT_REP, FOUND, heard=[[10, 20], [30, 40], [50, 60]], cuts=CUTS)['out']
ok(f['by'] == {'chip': 2, 'software': 1} and f['damaged'] == {1: {'holes': [[1.0, 2.0]], 'silence': 0.5}}, f'the result says who cut and what the film has lost: {f}')
f = film_run({}, EXACT_REP, FOUND)['out']; ok(f['by'] == {'?': 1} and 'damaged' not in f, f'an older cut does not say it: {f}')

# clean_half: no replay and no slow reaction, and the result says why
with tempfile.TemporaryDirectory() as td:
    P_ = {'card': 1, 'points': [{'id': 'c0', 'replay': {'t': 1}, 'react': {'t0': 1}}, {'id': 'c1', 'replay': {'t': 2}}, None, {'id': 'c2'}]}
    for st_, want in (({'fps': 59.94}, None), ({'fps': 29.97, 'half': True}, {'replay': 2, 'react': 1})):
        json.dump(st_, open(f'{td}/stretches.json', 'w')); json.dump(P_, open(f'{td}/points.json', 'w')); r_ = fastreel.no_slow_parts(td); now = json.load(open(f'{td}/points.json'))
        ok((r_ is None and now == P_) if want is None else (r_['left_out'] == want and 'clean_half' in r_['why'] and now == {'card': 1, 'points': [{'id': 'c0'}, {'id': 'c1'}, None, {'id': 'c2'}]}), f'the slow parts: {st_} {r_} {now}')
src_ = open(fastreel.__file__).read(); ok(src_.index('/root/hl/fast_points.py') < src_.index('slow = no_slow_parts(M)') < src_.index('/root/hl/reel_points.py'), 'after the points are made, before the parts are planned')

# the size of a turned film, as film_clips.probe gives it
def probed(side):
    run_ = fastreel.subprocess.run; s_ = {'width': 3840, 'height': 2160, 'r_frame_rate': '60000/1001', 'color_transfer': 'arib-std-b67', **({'side_data_list': [{'side_data_type': 'DOVI configuration record'}, *side]} if side is not None else {})}
    fastreel.subprocess.run = lambda *a, **k: types.SimpleNamespace(stdout=json.dumps({'streams': [s_]}), returncode=0)
    try: return [fastreel.probe('film.mov'), film_clips.probe('film.mov')]
    finally: fastreel.subprocess.run = run_
import film_clips
for side, want in ((None, (3840, 2160, False)), ([], (3840, 2160, False)), ([{'rotation': -90}], (2160, 3840, True)), ([{'rotation': 90}], (2160, 3840, True)), ([{'rotation': 270}], (2160, 3840, True)), ([{'rotation': 180}], (3840, 2160, True))):
    a_, b_ = probed(side); ok(a_ == b_ and (a_['w'], a_['h'], a_['turned']) == want, f'{side}: {a_} {b_}')
f = film_run({'plan': 'points'}, EXACT_REP, FOUND)
ok(f['sound'] == 0 and f['finder'] == [{'accuracy': 'exact'}] and f['cut'] == [[98, 118], [298, 323]] and f['clips']['c1']['serve_t'] == 22.0 and f['used'] == {'asked': 'points', 'used': 'points'}, f'the switch: {f}')
ok(f['wait'] == fastreel.POINTS_WAIT < 5400 - fastreel.EXACT_WAIT - 1800 and f['cancel'] == 0, f'the finder has a limit in time that leaves the job 30 minutes: {f}')
for why, rep_, found_ in (('no_exact_court', {'status': 'not_sure'}, FOUND), ('no_exact_court', {'status': 'ok', 'court': {'accuracy': 'coarse'}}, FOUND), ('no_exact_court', dict(EXACT_REP, status='not_sure'), FOUND), ('strange_film: odd', EXACT_REP, dict(FOUND, strange_film='odd', reel=[])),
                          ('no_sure_rally', EXACT_REP, dict(FOUND, reel=[])), ('failed: RuntimeError: broke', EXACT_REP, RuntimeError('broke')), ('failed: TimeoutError: late', TimeoutError('late'), FOUND),
                          (f'failed: TimeoutError: film_points: no answer in {fastreel.POINTS_WAIT} s (TimeoutError)', EXACT_REP, TimeoutError()),
                          ('no_usable_clip: 1 left out, the first: clip 98.00 to nan, serve 100.00, end 115.00: not a number', EXACT_REP, dict(FOUND, reel=[rally(100, 115, 0.9, b=nan)]))):
    f = film_run({'plan': 'points'}, rep_, found_, before={'plan-points.json': {'c0': {}}})
    ok(f['sound'] == 1 and f['cut'] == [[10, 20]] and f['clips'] is None and f['used'] == {'asked': 'points', 'used': 'longest', 'why': why} and f['out']['points_why'] == why, f'the sound plan takes over and the result says why: {why}: {f}')
    ok(f['cancel'] == (1 if isinstance(found_, Exception) else 0), f'a finder that gave no answer is stopped: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, reel=FOUND['reel'] + [rally(200, 215, 0.9, b=nan)]))
ok(f['used']['used'] == 'points' and f['cut'] == [[98, 118], [298, 323]] and len(f['out']['bad_clips']) == 1, f'one broken clip: the others stay, and the result names it: {f}')
_plan = fastreel.stretches_of_points; fastreel.stretches_of_points = lambda found: dict(_plan(found), stretches=[[5, 9], [8, 12]])
try: f = film_run({'plan': 'points'}, EXACT_REP, FOUND)
finally: fastreel.stretches_of_points = _plan
ok(f['cut'] == [[10, 20]] and f['used']['why'].startswith('failed: ValueError: the stretches must not'), f'a plan that cannot be cut never reaches the cut: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, FOUND, before={'film-plan.json': dict(p2, stretches=[[1, nan]])})
ok(len(f['finder']) == 1 and f['cut'] == [[98, 118], [298, 323]], f'a kept plan that cannot be cut is made again: {f}')
for req_, heard_, text in (({}, [], 'the sound of the film gave no stretch'), ({'stretches': [[5, 5]]}, [], 'the plan "request" cannot be cut'), ({}, [[5, 9], [8, 12]], 'the plan "longest" cannot be cut')):
    try: film_run(req_, heard=heard_); stop = ''
    except RuntimeError as e: stop = str(e)
    ok(stop.startswith(text), f'the error names the plan that is wrong: {stop!r}')
f = film_run({}, EXACT_REP, FOUND, before={'film-plan.json': dict(p2)})
ok(f['out']['plan'] == 'longest' and f['clips'] is None, f'a kept plan of the point finder is not used without the switch: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, RuntimeError('not again'), before={'film-plan.json': dict(p2)})
ok(f['out']['plan'] == 'points' and not f['finder'] and len(f['clips']) == 3, f'a second run keeps the plan: {f}')
f = film_run({'plan': 'points', 'stretches': [[1, 9]]}, EXACT_REP, FOUND)
ok(f['out']['plan'] == 'request' and not f['finder'], f'stretches in the request come first: {f}')
# A run on a work folder that has its clips already. The volume decides (its last commit), and "plan" can be another one than when the clips were cut.
CLIPS = {'match/film-plan.json': dict(p2, stretches=p2['stretches'][:1], serves=p2['serves'][:1], sure=[0.8]), 'match/stretches.json': {'stretches': [[0.0, 20.0]]}, 'film.json': {'clips': [[98.0, 118.0]]}}; PP = {'c0': {'serve_t': 2.0, 'dead_t': 17.0, 'sure': 0.8}}
def used_now(req, disk):
    with tempfile.TemporaryDirectory() as td:
        for f, d in disk.items(): json.dump(d, open(f'{td}/{f}', 'w'))
        return fastreel.plan_used(req, td)


on, off = {'whole': True, 'plan': 'points'}, {'whole': True}
for old in ({}, {'match/plan-points.json': PP}, {'match/plan-points.json': {'c0': {'serve_t': 9.0}}}):      # the job stopped before the file was there; it is there; it is of other clips
    m = make_run(on, before={**CLIPS, **old}); ok(m['disk'].get('plan-points.json') == PP and used_now(on, m['disk']) == {'asked': 'points', 'used': 'points'}, f'the clips of the finder, and the switch is on: {m}')
m = make_run(off, before={**CLIPS, 'match/plan-points.json': PP})
ok('plan-points.json' not in m['disk'] and used_now(off, m['disk']) is None, f'the switch is off now: the old file is gone: {m}')
m = make_run(on, before={**CLIPS, 'match/film-plan.json': {'plan': 'longest', 'stretches': [[98, 118]]}, 'match/plan-points.json': PP}); u = used_now(on, m['disk'])
ok('plan-points.json' not in m['disk'] and u['used'] == 'longest' and u['why'].startswith('clips_kept'), f'the clips are of the sound plan: the finder does not run, and the result says why: {m} {u}')
ok(used_now(on, {'film-plan.json': dict(p2)})['used'] is None and used_now(on, {'film-plan.json': dict(p2)})['why'].startswith('no_points_file'), 'no file: the sound chose the rallies, whatever the plan says')
ok([used_now(on, d)['why'].split(':')[0] for d in ({}, {'film-plan.json': {'plan': 'request'}}, {'film-plan.json': {'plan': 'scored'}}, {'film-plan.json': {'plan': 'longest', 'points_why': 'no_sure_rally'}})] == ['no_film_plan', 'clips_kept', 'clips_kept', 'no_sure_rally'], 'always a reason; clips of an earlier request are not called stretches of this one')
ok([used_now(dict(on, **more), {'film-plan.json': {'plan': was}})['why'] for more, was in (({'stretches': [[0, 5]]}, 'request'), ({'prefer_scored_clips': True}, 'scored'))] == ['stretches_in_request', 'scored_clips_first'], 'this request gave the stretches, or asked for the scored clips first')
ok(fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 101, 0.9)]})['serves'] == [[100, 101]], 'a rally of 1 s is a clip')

# the point finder's own step: its threads for numpy too, unless the machine says another number, and the length of the film
def points_run(**env):
    seen = {}; new = {'sh': lambda cmd, env=None: seen.update(cmd=cmd, env=env) or (3, ''), 'write_json': lambda d, p: None, 'film_length': lambda v: 900.0, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None)}
    keep, was = {k: getattr(fastreel, k) for k in new}, dict(os.environ)
    with tempfile.TemporaryDirectory() as td:
        json.dump({'reel': []}, open(f'{td}/point-finder.json', 'w')); [os.environ.pop(k, None) for k in ('POINT_THREADS', 'POINT_PROCS', 'POINT_READ_THREADS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')]; os.environ.update(env); [setattr(fastreel, k, v) for k, v in new.items()]
        try: seen['out'] = fastreel.film_points('film.mov', {}, td)
        finally: os.environ.clear(); os.environ.update(was); [setattr(fastreel, k, v) for k, v in keep.items()]
    return seen['cmd'][seen['cmd'].index('--threads') + 1], seen['env']['OPENBLAS_NUM_THREADS'], seen['env']['OMP_NUM_THREADS'], 'PATH' in seen['env'], seen['out'], *(seen['cmd'][seen['cmd'].index(o) + 1] for o in ('--procs', '--read-threads')), seen['env']['VECLIB_MAXIMUM_THREADS']


ok(points_run()[:5] == ('4', '4', '4', True, {'reel': [], 'seconds': 3, 'film_s': 900.0}) and points_run(POINT_THREADS='2', OMP_NUM_THREADS='1')[:3] == ('2', '2', '1'), f'the threads of the finder: {points_run()}')
ok(points_run()[5:] == ('1', '4', '4') and points_run(POINT_THREADS='2')[5:] == ('1', '2', '2') and points_run(POINT_PROCS='3', POINT_READ_THREADS='5', POINT_THREADS='1')[5:] == ('3', '5', '1'), 'the processes that find bodies and the threads of the read: as before, or what the machine says')
ok(points_run(POINT_PROCS='', POINT_READ_THREADS='', POINT_THREADS='') == points_run() and points_run(POINT_READ_THREADS='', POINT_THREADS='3')[5:] == ('1', '3', '3'), 'an empty setting is no setting')
_sub = fastreel.subprocess
for said, want in (({'streams': [{'duration': '899.5'}], 'format': {'duration': '900.1'}}, 899.5), ({'streams': [{}], 'format': {'duration': '900.1'}}, 900.1)):
    fastreel.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout=json.dumps(said)))
    try: ok(fastreel.film_length('film.mov') == want, 'the length of the picture, not of a longer sound')
    finally: fastreel.subprocess = _sub
calls = []; one = fastreel.once(lambda: calls.append(1) or 'x'); ok(one() == 'x' and one() == 'x' and calls == [1], 'the exact court is asked for once')
bad = fastreel.once(lambda: calls.append(1) or 1 / 0); got = []
for _ in range(2):
    try: bad()
    except ZeroDivisionError: got.append(1)
ok(got == [1, 1] and len(calls) == 2, 'and its error is kept too: nobody waits twice')

# the width of the clean file: the job's own is 4K and the parts are drawn at 2; a smaller one on the Mac lowers the scale with it
ok(film_clips.clip_scale({'w': 3840, 'h': 2160}) == 2 and film_clips.clip_scale({'w': 1920, 'h': 1080}) == 1, 'the scale of a 4K and of a 1080p film')
film_clips.CLEAN_W = 2880; ok(film_clips.clip_scale({'w': 3840, 'h': 2160}) == 1.5 and film_clips.clip_scale({'w': 1920, 'h': 1080}) == 1, 'a clean file 2880 wide'); film_clips.CLEAN_W = 3840
for text, w in ((None, 3840), ('', 3840), ('2880', 2880), ('2560', 2560), ('1920', 1920), ('2000', 1984), ('2879', 2848)):
    ok(film_clips.clean_width(text) == w and w * 9 / 16 % 2 == 0, f'CLEAN_WIDTH={text}: a width with an even height')
for text in ('0', '20', '-1920'):
    try: film_clips.clean_width(text); stop = False
    except ValueError: stop = True
    ok(stop, f'CLEAN_WIDTH={text} is an error')
def cut_width(clean, film):
    """The `scale` filters of clean_stretch for the clean file and for the working copy; no ffmpeg runs."""
    cmds = []; new = {'sh': lambda cmd: cmds.append(cmd) or '', 'frames_of': lambda p: 30 if p.endswith('pp.mp4') else 60, 'CLEAN_W': clean, 'seen_times': lambda p: [k / 60 for k in range(60)],
                       'sound_length': lambda p: 1.0, 'os': types.SimpleNamespace(makedirs=lambda *a, **k: None, path=os.path, environ={'CLEAN_CHIP': '0'})}
    keep = {k: getattr(film_clips, k) for k in new}; [setattr(film_clips, k, v) for k, v in new.items()]
    try: film_clips.clean_stretch('film.mov', 0, 5.0, 6.0, {'w': film, 'h': film * 9 // 16, 'rate': '60/1', 'fps': 60.0, 'trc': ''}, 'W')
    finally: [setattr(film_clips, k, v) for k, v in keep.items()]
    return [x.split(':')[0] for x in cmds[0][cmds[0].index('-filter_complex') + 1].replace('[b]', ',').split(',') if x.startswith('scale=')]


ok([cut_width(*x) for x in ((3840, 3840), (2880, 3840), (2880, 1920), (3840, 5312))] == [['scale=1920'], ['scale=2880', 'scale=1920'], ['scale=1920'], ['scale=3840', 'scale=1920']], 'only a film that is wider than the clean file is made smaller')

# The parts as they go out (25 December 2026): render.py draws the corner and the 1080p picture, and the finish only joins.
import re as _re
_hl = os.path.dirname(os.path.dirname(os.path.abspath(fastreel.__file__))); _box, _draw = open(f'{_hl}/scorebox.py').read(), open(f'{_hl}/render.py').read()
ok(f"TAG = '{fastreel.DRAWN}'" in _box and 'comment={scorebox.TAG}' in _draw, 'the job looks for the comment that render.py writes')
_last = _re.search(r'FINAL_X264 = (\[.*?\])', _draw, _re.S)[1]
ok(all(x in eval(_last) for x in fastreel.C709) and eval(_last)[eval(_last).index('-pix_fmt') + 1] == 'yuv420p', 'a final part has the colours of the reel')


def finishing(tall, tags, scale=1.5, request=None, sets=False, music='none', crowd=False):
    """render_part and finish_layout with stand-ins for the programs. tags: the comment of each part, None for a file that cannot be read. -> (the environment that render.py got, [(program, command, environment)] of the finish)"""
    with tempfile.TemporaryDirectory() as W:
        M = f'{W}/match'; work = f"{M}/{'reel-tall' if tall else 'reel'}"; os.makedirs(work); json.dump(request or {}, open(f'{M}/request.json', 'w'))
        if sets: open(f'{M}/score-sets.json', 'w').write('{}')
        parts = [f'{work}/{i:02d}-point{i}.mp4' for i in range(len(tags))]; [open(p, 'w').close() for p in parts]; open(f'{work}/list.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts))
        cmds = []; name = lambda c: os.path.basename(c[1]) if c[0] == 'python' else c[0]
        def sh(cmd, env=None, check=True): cmds.append((next((os.path.basename(x) for x in cmd if x.endswith('.py')), cmd[0]), list(cmd), dict(env or {}))); return 0.0, ''
        wide = lambda cmd: '2880,' * any('stream=width' in x for x in cmd)
        run = lambda cmd, **k: types.SimpleNamespace(stdout=(wide(cmd) + tags[parts.index(cmd[-1])] + '\n') if cmd[-1] in parts and tags[parts.index(cmd[-1])] is not None else '', stderr='', returncode=int(cmd[-1] in parts and tags[parts.index(cmd[-1])] is None))
        share = types.SimpleNamespace(body=lambda w: (7, True), key_args=lambda n: ['-force_key_frames', f'expr:eq(n,{n})'], cut=lambda *a: ('copied', 1.0))
        new = {'sh': sh, 'home': lambda W: {'HL_HOME': '/work'}, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None), 'duration': lambda p: 1.0, 'sheet': lambda *a: None,
               'subprocess': types.SimpleNamespace(run=run)}
        keep = {k: getattr(fastreel, k) for k in new}; replace = os.replace; held = sys.modules.get('share'); path = list(sys.path)
        [setattr(fastreel, k, v) for k, v in new.items()]; sys.modules['share'] = share; os.replace = lambda a, b: None
        try: fastreel.render_part((W, f'{work}/00-point0.json', tall, scale)); drawn = cmds.pop(0)[2]; cmds.clear(); times = fastreel.finish_layout((W, tall, music, crowd, scale))[1]
        finally:
            [setattr(fastreel, k, v) for k, v in keep.items()]; os.replace = replace; sys.path[:] = path; sys.modules.pop('share')
            if held is not None: sys.modules['share'] = held
        short = lambda e: {k: v.replace(W, 'W') if isinstance(v, str) else v for k, v in e.items()}
        return short(drawn), [(a, [x.replace(W, 'W') for x in b], short(c)) for a, b, c in cmds], times


_done = fastreel.DRAWN; _want = dict(FINAL='W/match/points.json', FINAL_SCORE='-', MISSING='skip', MARK='1', CLOCK_START='', FILM='W/film.json', STRETCHES='W/match/stretches.json')
for _tall in (False, True):
    drawn, cmds, times = finishing(_tall, [_done, _done]); size = 'scale=1080:1920' if _tall else 'scale=1920:1080'
    ok({k: drawn.get(k) for k in _want} == _want and drawn['SCALE'] == '1.5' and ('TALL' in drawn) == _tall, f'the drawing step makes the part as it goes out: {drawn}')
    ok([c for c in cmds if 'libx264' in c[1]] == [] and all(c[1][c[1].index('-c:v') + 1] == 'copy' for c in cmds if c[0] == 'ffmpeg'), 'the finish encodes no picture')
    ok([c[0] for c in cmds][:3] == ['reel_points.py', 'ffmpeg', 'scorebox.py'] and {k: cmds[0][2].get(k) for k in _want} == _want, 'a part that the join has to draw again comes out as the others')
    ok([c for c in cmds if c[0] == 'scorebox.py'][0][2].get('MARK') == '1' and '1080p' in times and 'corner' in times, 'the steps keep their names in the report')
    for tags in ([_done, ''], ['', ''], []):      # an older part among them, only older parts, no part: the finish does its work as before
        last = [c for c in finishing(_tall, tags)[1] if c[0] == 'ffmpeg'][-1][1]
        ok('libx264' in last and any(x.startswith(size) for x in last) and ('expr:eq(n,7)' in last) == _tall, f'parts that are not final get the 1080p encode: {tags} {last}')
    last = [c for c in cmds if c[0] == 'ffmpeg'][-1][1]; ok(last[last.index('-bsf:v') + 1] == fastreel.GRID, 'the copy puts each picture on the grid of the reel')
    # a job that goes on: a part that is missing comes out as the parts that are there; one final part among them, and all become final
    for tags, final in (([], True), ([_done, _done], True), (['', ''], False), (['', None], False), ([_done, ''], True), (['', _done], True), ([None, None], True), ([_done, None], True)):
        ok(('FINAL' in finishing(_tall, tags)[1][0][2]) == final, f'the kind of a part that the finish has to draw: {tags}')
    drawn, cmds, _ = finishing(_tall, ['', ''], scale=2, request={'master4k': True})
    ok('FINAL' not in drawn and 'FINAL' not in cmds[0][2] and sum('libx264' in c[1] for c in cmds) == 1 and any(c[1][-1].endswith('-4k.mp4') for c in cmds), 'a 4K master: the parts stay at full size, and the reel is made as before')
    ok('FINAL' in finishing(_tall, [_done], scale=1.5, request={'master4k': True})[0] and 'FINAL' in finishing(_tall, [_done], scale=2)[0], 'the wish for a master counts only at the 4K scale, and the 4K scale alone is no wish')
    drawn, cmds, _ = finishing(_tall, [_done], sets=True, request={'film_start': '2026-12-03T09:32:56+07:00'})
    ok(drawn['FINAL_SCORE'] == 'W/match/score-sets.json' and drawn['CLOCK_START'] == '2026-12-03T09:32:56+07:00' and 'W/match/score-sets.json' in [c for c in cmds if c[0] == 'scorebox.py'][0][1], 'the sets and the clock go to the drawing step and to the finish')

# ---- the look of the automatic reel: the switch, the track, the opening, the best rally last, the check of the finished reel
def look_job(f, sh=None, **mods):
    """f(M, W, said) in a made-up work folder, with stand-ins: sh for the programs, mods for the modules of the engine. said: every command and its environment.
    `fastreel` is a copy of the module here, with a folder of its own in the place of /tmp."""
    global fastreel
    with tempfile.TemporaryDirectory() as T:
        W = f'{T}/work'; M = f'{W}/match'; A = f'{T}/assets'; os.makedirs(f'{M}/kf'); os.makedirs(f'{A}/trial'); os.makedirs(f'{T}/tmp'); said = []; real = fastreel
        fastreel = types.ModuleType('fastreel'); fastreel.__file__ = real.__file__; exec(compile(open(real.__file__).read().replace('/tmp/', f'{T}/tmp/'), real.__file__, 'exec'), fastreel.__dict__)
        for t in ('a.mp3', 'b.mp3', 'trial/c.mp3'): open(f'{A}/{t}', 'w').write('x' * len(t))
        def run(cmd, env=None, check=True):
            said.append((next((os.path.basename(x) for x in cmd if x.endswith('.py')), cmd[0]), [x.replace(T, 'T') for x in cmd], dict(env or {})))
            if cmd[0] == 'cp': shutil.copy(cmd[1], cmd[2]) if os.path.exists(cmd[1]) else None; return 0.0, ''
            return sh(cmd, dict(env or {}), T) if sh else (0.0, '')
        new = {'sh': run, 'home': lambda W: {}, 'ASSETS': A, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None), 'track_of': lambda n: ({'one': 'a.mp3', 'bounce': 'a.mp3', 'two': 'b.mp3', 'tryout': 'trial/c.mp3'}[n], {'BPM': '120', 'DROP': '4'})}
        held = {k: sys.modules.get(k) for k in mods}; path = list(sys.path); [setattr(fastreel, k, v) for k, v in new.items()]; sys.modules.update(mods)
        try: return f(M, W, said)
        finally:
            fastreel = real; sys.path[:] = path
            for k, v in held.items(): sys.modules.pop(k); sys.modules.update({k: v} if v is not None else {})


_J = lambda d, f: json.dump(d, open(f, 'w')); _R = lambda f: json.load(open(f)); _made = []
_grid = types.SimpleNamespace(grid=lambda f, bpm, drop: _made.append(os.path.basename(f)) or {'file': os.path.basename(f), 'beat': 0.5, 'bpm': 120.0, 'drop': 4.0, 'drop2': 8.0, 'clear': 6.0})


def _tracks(M, W, said):
    f = f'{M}/look-music.json'; fastreel.look_track(M, 'one'); G = _R(f); ok(G['file'] == 'a.mp3' and G['choice'] == 'one' and G['beat'] == 0.5, f'the grid of the track: {G}')
    fastreel.look_track(M, 'one'); ok(_made == ['a.mp3'], 'the same track is measured once')
    fastreel.look_track(M, 'tryout'); fastreel.look_track(M, 'tryout'); ok(_R(f)['file'] == 'trial/c.mp3' and _made == ['a.mp3', 'c.mp3'], f'a track in a folder is measured once too: {_made}')
    open(f'{fastreel.ASSETS}/trial/c.mp3', 'w').write('another file with this name'); fastreel.look_track(M, 'tryout'); ok(len(_made) == 3, 'another file with the same name is measured again')
    # the choice changes while the reel is made: the cuts are on the beat of the first track
    fastreel.look_track(M, 'one'); ok(fastreel.look_music_of(M, 'one') == ('one', None) and fastreel.look_music_of(M, 'none') == ('none', None) and fastreel.look_music_of(M, 'bounce') == ('bounce', None), 'the track of the plan, no music, and another name of the same file are fine')
    got, why = fastreel.look_music_of(M, 'two'); ok(got == 'one' and 'two' in why and 'a.mp3' in why and 'next run' in why, f'another track is refused with a clear text: {got} {why}')
    fastreel.look_track(M, 'none'); ok(fastreel.look_music_of(M, 'two')[0] == 'none' and fastreel.look_music_of(M, 'one') == ('one', None), 'a reel that was planned without music keeps no music, or gets the track of its beat')
    fastreel.look_track(M, 'two'); ok(_R(f)['file'] == 'b.mp3', 'a new run makes the grid of the new track')
    # the switch
    _J({}, f'{M}/look.json'); fastreel.look_track(M, 'two', False); ok(not os.path.exists(f) and not os.path.exists(f'{M}/look.json'), 'the look is off: no beat and no plan of an earlier run stay'); ok(fastreel.look_music_of(M, 'one') == ('one', None), 'and every track is free')
    _J({}, f'{M}/look.json'); _J({'points': [{'id': 'c0'}]}, f'{M}/points.json'); ok(fastreel.look_of(W) is None and not os.path.exists(f'{M}/look.json') and _R(f'{M}/points.json') == {'points': [{'id': 'c0'}]}, 'without a beat the points stay as they are, in the order of the film')


look_job(_tracks, look_music=_grid, look_plan=types.SimpleNamespace())
ok([fastreel.look_on(r) for r in ({}, {'look': True}, {'look': None}, {'look': False})] == [True, True, True, False], 'the look is on unless the request says false')


def _mix(M, W, said):
    os.makedirs(f'{M}/reel'); _J({'grid': {'file': 'trial/c.mp3', 'bpm': 124.99, 'drop': 9.5}}, f'{M}/reel/look.json')
    _, track, _ = fastreel.look_finish(W, 'wide', 'in.mp4', 'two', {}); c = said[-1]; ok(track[0] == 'trial/c.mp3' and c[1][4].endswith('assets/trial/c.mp3') and (c[2]['BPM'], c[2]['DROP']) == ('124.99', '9.5'), f'the mix gets the track of the cuts, whatever the choice is now: {c}')
    ok(fastreel.look_finish(W, 'wide', 'in.mp4', 'none', {})[1] == ['-', {}] and said[-1][1][4] == '-', 'no music stays no music')


look_job(_mix)


# the best rally last: only when the light of the two clips is near enough (auto), always, or never
def _last(up, court):
    def f(M, W, said):
        _J({'FAR_TOP_Y': 300}, f'{M}/court.json'); lights = {10.0: {'up': 0.2, 'court': 0.3}, 50.0: {'up': up, 'court': court}}; place = types.SimpleNamespace(JUMP=1.5, light=lambda v, a, b, far: lights[a], jump=lambda p, q: max(max(p[k] / q[k], q[k] / p[k]) for k in p))
        sys.modules['look_place'] = place; best, last = {'id': 'c0', 'serve_t': 50.0, 'dead_t': 60.0}, {'id': 'c1', 'serve_t': 10.0, 'last_t': 20.0}; out = {}
        for how in ('auto', 'always', 'never', True, False, 'nonsense'): rows = []; out[how] = (fastreel.look_last(W, how, [], rows)(best, last), rows[0])
        return out
    return look_job(f, look_place=types.SimpleNamespace())


_near, _far = _last(0.22, 0.29), _last(0.6, 0.29); ok([_near[k][0] for k in ('auto', 'always', 'never')] == [True, True, False] and [_far[k][0] for k in ('auto', 'always', 'never')] == [False, True, False], 'three values: a jump of the light keeps the order of the film, unless the request says always')
ok(_far['auto'][1]['times'] > 2.9 and _far['auto'][1]['limit'] == 1.5 and _far['auto'][1]['moved'] is False and _far['auto'][1]['light_best']['up'] == 0.6, f"the numbers and the decision go into the result: {_far['auto'][1]}")
ok((_far[True][1]['how'], _far[False][1]['how'], _far['nonsense'][1]['how']) == ('always', 'never', 'auto'), 'true and false work too, and any other word is auto')


# the opening: each way that fails gives the next one, and the job goes on. The rule for a real name is the one of fight_open.py, taken from its file: this test has no numpy
def _words():
    import ast, re; f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'fight_open.py'); m = types.ModuleType('fight_open'); m.re = re; want = {'COLOURS', 'AND', 'stand_in', 'pairs_of'}
    rows = [q for q in ast.parse(open(f).read()).body if getattr(q, 'name', None) in want or isinstance(q, ast.Assign) and getattr(q.targets[0], 'id', None) in want]; assert len(rows) == 4; exec(compile(ast.Module(rows, []), f, 'exec'), m.__dict__); return m


_REAL, _STAND = ('Nora', 'Emil', 'Tom', 'Ada'), ('Player 1', 'Player 2', 'Player 3', 'Player 4')
def _open(broken=(), full=False, tall=False, on=True, grid=True, names=_REAL, title=None, words=None, cut=4):
    def sh(cmd, env, T):
        way = 'faces' if 'versus.py' in cmd[1] else 'players' if 'fight_card.py' in cmd[1] else 'card without names' if env.get('NAMES') == '0' else 'card'
        if way in broken: raise RuntimeError(f'{way}: no font here can draw it')
        open(f'{T}/tmp/v.mp4', 'w').write(way); _J({'track_beat': float(env.get('BEAT') or 0)}, f'{T}/tmp/v.json') if env.get('BEAT') else None; return 1.0, 'wrote'
    def f(M, W, said):
        _J({'names': {str(i): names[i] for i in range(4)} if full else {}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, **({'title_a': title, 'title_b': title} if title else {})}, f'{M}/match-1.json'); _J({str(i): [{'f': 'x', 'hi': 'x', **({'cut': {'file': 'c.png'}} if i < cut else {})}] for i in range(4)} if full else {}, f'{M}/portraits.json'); open(f'{M}/kf_times.txt', 'w').write('0\n'); _J({} if on else {'look': False}, f'{M}/request.json')
        if grid: _J({'beat': 0.5, 'file': 'a.mp3'}, f'{M}/look-music.json')
        v = f"{M}/versus-m1-{'tall' if tall else 'wide'}"; open(v + '.mp4', 'w').write('old'); _J({'old': 1}, v + '.json')
        r = fastreel.opening((W, 1, tall, 1.5, 'glass')); return r[-1], open(v + '.mp4').read() if os.path.exists(v + '.mp4') else None, _R(v + '.json') if os.path.exists(v + '.json') else None, [c for c in said if c[0].endswith('.py')]
    return look_job(f, sh, fight_open=words or _words())


for _full, _first in ((False, 'card'), (True, 'players')):
    ok(_open(full=_full)[:3] == (_first, _first, {'track_beat': 0.5}), f'the opening of a match with names and faces: {_full}'); ok(_open(('players', 'card'), _full)[:3] == ('card without names', 'card without names', {'track_beat': 0.5}), 'it fails: the card without names')
    r = _open((_first, 'card', 'card without names'), _full); ok(r[:3] == ('none', None, None) and len(r[3]) == 2 + _full, f'that fails too: no opening, no old file in its place, and no error: {r}')
r = _open(('players',), True); ok(r[:3] == ('card', 'card', {'track_beat': 0.5}) and [c[0] for c in r[3]] == ['fight_card.py', 'fight_open.py'] and r[3][1][2].get('NAMES') != '0', f'the portraits fail: the card with the names, and the result says so: {r}')
# four portraits, and no real name for each player: the card, which has the words for that
for _names, _title in ((_STAND, None), (_STAND, 'The girls'), (('Nora', 'Emil', 'Tom', 'Player'), None), (('Nora', 'Emil', 'Tom', 'Player'), 'The girls'), (('Nora', '?', 'Tom', 'Ada'), None), (('Nora', '', 'Tom', 'Ada'), None)):
    r = _open(full=True, names=_names, title=_title); ok(r[0] == 'card' and [c[0] for c in r[3]] == ['fight_open.py'], f'a word in the place of a name: no portraits: {_names} {_title} {r}')
ok(_open(full=True, title='The girls')[0] == 'players' and _open(full=True, title='Team A')[0] == 'players', 'real names, with a title or a word in its place: the portraits')
ok([_open(full=True, cut=k)[0] for k in (4, 3, 1, 0)] == ['players'] * 3 + ['card'], 'a player without a portrait gets a racket on the same card; with no portrait at all it is the card with the names')
ok(_open(full=True, words=types.ModuleType('fight_open'))[0] == 'card', 'the names cannot be judged: the card, and the job goes on')
_c = _open(full=True)[3]; ok(len(_c) == 1 and _c[0][0] == 'fight_card.py' and _c[0][1][3].endswith('portraits.json') and _c[0][2]['BEAT'] == '0.5' and _c[0][2]['VOICES'] and 'TALL' not in _c[0][2], f'the opening with the players is on the beat of the track, and versus.py is not in it: {_c}')
ok(_open(full=True, tall=True)[3][0][2]['TALL'] == '1', 'the tall one is told so')
_c = _open(full=True, tall=True, on=False, grid=False); ok(_c[0] == 'faces' and _c[2] is None and 'BEAT' not in _c[3][0][2] and _c[3][0][2]['TALL'] == '1' and len(_c[3]) == 1, f'the look is off: versus.py alone, with its own sound, and no list of an earlier opening: {_c}')
ok(_open(full=False, on=False, grid=False)[3][0][0] == 'versus.py', 'and so for a match without faces')
try: _open(('faces',), True, on=False, grid=False); _stop = False
except RuntimeError: _stop = True
ok(_stop, 'the old path stops as it did')


def _pairs(M, W, said):
    fs = [f'{M}/versus-m{m}-{k}.{x}' for m in (1, 2) for k in ('wide', 'tall') for x in ('mp4', 'json')]; [open(f, 'w').close() for f in fs]
    r = fastreel.openings_as_pairs(M, [(1, False, 1.0, [], 'card'), (1, True, 1.0, [], 'none'), (2, False, 1.0, [], 'players'), (2, True, 1.0, [], 'players')])
    ok(r == {'1': 'no opening: it could not be drawn', '2': {'wide': 'players', 'tall': 'players'}} and [os.path.exists(f) for f in fs] == [False] * 4 + [True] * 4, f'one layout without its opening: none for both, and the result says it: {r}')
    said.clear(); fastreel.poster(M, W, 'wide', 'x', 'out.jpg'); ok('T/work/wide.mp4' in said[0][1], f'no opening: the poster comes from the reel: {said}'); said.clear(); open(f'{M}/versus-m1-tall.mp4', 'w').close(); fastreel.poster(M, W, 'tall', 'x', 'out.jpg'); ok('T/work/match/versus-m1-tall.mp4' in said[0][1], 'with an opening it comes from there')


look_job(_pairs)


def _new(M, W, said):
    def put(f, t, d=None): _J(d or {}, f); os.utime(f, (t, t))
    v = [f'{M}/versus-m1-{k}' for k in ('wide', 'tall')]; new = lambda on=True: fastreel.opening_is_new(M, 1, on); put(f'{M}/match-1.json', 100); ok(not new(), 'no files: draw it')
    put(f'{M}/look-music.json', 100, {'beat': 0.5}); [(put(x + '.mp4', 200), put(x + '.json', 200, {'track_beat': 0.5})) for x in v]; ok(new(), 'both files are newer, on this beat: keep them')
    put(f'{M}/look-music.json', 300, {'beat': 0.5}); ok(not new(), 'a newer look-music.json: draw it again'); put(f'{M}/look-music.json', 100, {'beat': 0.48}); ok(not new(), 'another beat: draw it again'); put(f'{M}/look-music.json', 100, {'beat': 0.5})
    os.remove(v[1] + '.json'); ok(not new(), 'an opening without its list is of the plain reel'); os.remove(f'{M}/look-music.json'); ok(not new(False), 'the look is off now: the opening with a beat has no music, so draw the plain one'); os.remove(v[0] + '.json'); ok(new(False), 'a plain opening for a plain reel stays')
    put(f'{M}/match-1.json', 300); ok(not new(False), 'newer names: draw it again')


look_job(_new)


# the search for the portraits in the whole film, and the three hits before the opening: neither stops the job
def _film(whole=True, there=True, broken=False, on=True):
    def sh(cmd, env, T):
        if broken and 'portrait_search.py' in cmd[2]: raise RuntimeError('no memory')
        return 2.0, 'wrote\nportrait 0: the clips\nwhole film: 9 pictures\nother'
    def f(M, W, said):
        _J({'video': 'f.mov', 'whole': whole, **({} if on else {'look': False})}, f'{M}/request.json')
        fastreel.paths = lambda r, T=os.path.dirname(os.path.dirname(M)): {'video': f'{T}/f.mov'}
        if there: open(f'{os.path.dirname(os.path.dirname(M))}/f.mov', 'w').close()
        fastreel.opening = types.SimpleNamespace(map=lambda jobs: [(j[1], j[2], 1.0, [], 'none') for j in jobs]); r = fastreel.openings(W, '1'); return r, [c for c in said if c[0].startswith('portrait')]
    return look_job(f, sh)


r, _c = _film(); ok([c[0] for c in _c] == ['portrait.py', 'portrait_search.py'] and _c[0][2]['PORTRAIT_FACES'].endswith('portraits-faces.json') and _c[1][1][6].endswith('f.mov') and os.path.basename(_c[1][1][7]) == os.path.basename(_c[0][2]['PORTRAIT_FACES']), f'the proven faces of the clips go to the search in the whole film: {_c}')
ok(r['portraits'] == 4.0 and r['log'][1:] == ['portrait 0: the clips', 'whole film: 9 pictures'], f'and its lines are in the result: {r}')
ok([len(_film(*a)[1][1][1]) for a in ((False, True), (True, False))] == [6, 6], 'a film that is not whole, or is not there: the portraits of the clips are cut out, and nothing is searched')
r, _c = _film(broken=True); ok(r['log'][-1] == 'portrait search: stopped' and r['portraits'] == 2.0, f'the search stops: the job goes on: {r}'); ok([c[0] for c in _film(on=False)[1]] == ['portrait.py'], 'the look is off: no search')


def _shots(files, broken=False):
    def sh(cmd, env, T):
        if broken: raise RuntimeError('no picture')
        return 1.0, 'x\nSHOTS {"sure": 4}\nSHOTS wide three shots'
    def f(M, W, said): [open(f'{M}/versus-m1-{k}', 'w').close() for k in files]; return fastreel.opening_hits(W), said
    return look_job(f, sh)


_all = ('wide.mp4', 'wide.json', 'tall.mp4', 'tall.json'); r, _c = _shots(_all); ok(r == ['{"sure": 4}', 'wide three shots'] and _c[0][0] == 'opening_shots.py' and [os.path.basename(x) for x in _c[0][1][3:]] == ['versus-m1-wide.mp4', 'versus-m1-tall.mp4'], f'the shots go before both openings, from one choice: {r} {_c}')
ok(all(isinstance(_shots([x for x in _all if x != k])[0], str) and not _shots([x for x in _all if x != k])[1] for k in _all), 'an opening or its list is missing: no shots, no error'); ok(_shots(_all, True)[0].startswith('no shots: RuntimeError'), 'it stops: the opening starts with its title')


# the check of the finished reel: "failed" has the house checks too, and only a broken film stops the job
def _check(first, house):
    LC = types.SimpleNamespace(check=lambda *a: {'checks': dict(first), 'failed': [k for k, v in first.items() if v.startswith('fail')], 'broken': first['broken'].startswith('fail')}, house=lambda W, k: dict(house), failed=lambda c: [k for k, v in c.items() if v.startswith('fail')])
    return look_job(lambda M, W, said: fastreel.look_check(W, 'tall', 'x.mp4'), look_checks=LC)


ok(_check({'broken': 'pass', 'loudness': 'fail: -18'}, {'qa_play': 'fail: c0', 'qa_ending': 'pass'})['failed'] == ['loudness', 'qa_play'], 'a failed house check is in the list')
ok(_check({'broken': 'pass', 'loudness': 'not judged: no report'}, {})['failed'] == [], 'what is not judged is no failure, and the job goes on')
try: _check({'broken': 'fail: it cannot be decoded'}, {}); _stop = False
except RuntimeError as e: _stop = 'cannot be decoded' in str(e)
ok(_stop, 'a broken film stops the job')
# the fonts of a name in Thai, Cyrillic or Chinese are in the image of the job
_src = open(fastreel.__file__).read(); _apt = next(l for l in _src.splitlines() if l.startswith('base = ')); ok(all(f"'{p}'" in _apt for p in ('fonts-noto-core', 'fonts-noto-cjk', 'fonts-thai-tlwg', 'libraqm0', 'libfribidi0')), f'the fonts of the image: {_apt}')

print(f'ok {checks} checks', file=_out)
