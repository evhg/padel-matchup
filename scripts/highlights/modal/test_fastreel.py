"""Unit checks for scripts/highlights/modal/fastreel.py pure helpers and Report.post retry hardening."""
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import urllib.error
import urllib.request

# Lightweight modal stub so fastreel.py pure helpers run in CI without the modal SDK installed.
class _DummyImage:
    def env(self, *a, **k): return self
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

req_gap = {'matches': [{'players': [{'team': 1}, {'team': 1}, {'team': None}, {}, {'team': ' '}]}]}
fastreel.teams_from_zero(req_gap)
ok([bool(p.get('no_team')) for p in req_gap['matches'][0]['players']] == [False, False, True, True, True] and not any('no_team' in p for r in (req_num, req_ab) for p in r['matches'][0]['players']), 'a player with no team is not told from the others')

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
        return [(j[0], {'result': {'serve_t': 12.5, 'sure': 'high'}, 'cost': 0.055, 'sheets': 7, 'provider': 'anthropic', 'failures': []}) for j in jobs]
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
          'camera': {'C': [5.0, 0.0, 2.0]}, 'camera_4k': {'C': [5.0, 0.0, 2.0]}, 'accuracy_cm': 1.2, 'accuracy_at': [8.8, 3.05], 'uncertainty': {'n_boot': 100}, 'exact': {'rms_px': 0.7}, 'drift': [{'t0': 0.0, 't1': 5400.0}], 'pieces': [{'t0': 0.0, 't1': 5400.0}], 'err_floor_at': [[0.0, 10.0], [0.0, 20.0]], 'hidden_floor': {'y': [15.5, 17.8], 'depth_m': 2.2}}


LEFT = []      # the files in the folder after the last `court_run`, also when it stopped
def court_run(req, exact, finder='ok', again=None, place=None):
    """court_of in a new match folder: what it returned, the files it left, and how many times each tool ran. again: `exact` of a second run."""
    calls = {'finder': 0, 'exact': 0}; LEFT.clear()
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
            LEFT[:] = sorted(os.listdir(td))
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
# strict: the court of the place is not written, so the next run in this folder looks for its own court again
try: court_run({'place': 'club', 'strict': True}, None, finder='not_sure', place=_EXACT); stop = ''
except RuntimeError as e: stop = str(e)
ok(stop.startswith('strict: the step "court" failed') and 'court-find.json' in LEFT and not {'court.json', 'court-source.json', 'court-H.json'} & set(LEFT), f'strict stops before the court of the place is written: {stop!r} {LEFT}')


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


# A phone's cut: the step "clips" measures the colours of each clip (film_clips.colours), one time, when the clean files and the times of the clips are there.
def cut_run(ready=False):
    """run_make with a phone's cut, up to the court -> what `colours` got and what it found: [(is it the work folder, the kind of light, the clips, is the clean file there)], and "court" after them."""
    seen = []
    with tempfile.TemporaryDirectory() as td:
        W = os.path.join(td, 'work'); M = os.path.join(W, 'match'); os.makedirs(M); film = os.path.join(td, 'film.mov'); open(film, 'w').close(); clean = os.path.join(W, 'clean4k.mp4')
        def join(*a): open(clean, 'w').close(); return {'seconds': 10.0}
        if ready: join(); json.dump({'stretches': [[0, 10]]}, open(f'{M}/stretches.json', 'w'))
        def colours(w, trc): seen.append((w == W, trc, json.load(open(f'{M}/stretches.json'))['stretches'], os.path.exists(clean)))
        def court_of(*a): seen.append('court'); raise _Stop()
        import film_clips
        new = {'probe': lambda v: {'w': 3840, 'h': 2160, 'fps': 60.0, 'trc': 'arib-std-b67'}, 'cuts': types.SimpleNamespace(remote=lambda v: {'fps': 60.0, 'flashes': [], 'frames': 600, 'joins': [240]}), 'clean_part': types.SimpleNamespace(map=lambda jobs: [1 for _ in jobs]),
               'join_clean': types.SimpleNamespace(remote=join), 'court_of': court_of, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None),
               'paths': lambda req: {'W': W, 'video': film, 'choices': os.path.join(td, 'choices.json'), 'answer': '', 'reels': td, 'up': None}}
        keep = {k: getattr(fastreel, k) for k in new}; real = film_clips.colours; film_clips.colours = colours
        for k, v in new.items(): setattr(fastreel, k, v)
        try: fastreel.run_make({'dry': True, 'matches': [{'code': 'M1', 'players': []}]})
        except _Stop: pass
        finally:
            film_clips.colours = real
            for k, v in keep.items(): setattr(fastreel, k, v)
    return seen


m = cut_run(); ok(m == [(True, 'arib-std-b67', [[0.0, 4.0], [4.0, 10.0]], True), 'court'], f"a phone's cut: the colours are measured once, on the finished clean files, before the court: {m}")
m = cut_run(ready=True); ok(m == ['court'], f'the clips of an earlier run have their colours already: {m}')
hand = open(os.path.join(os.path.dirname(os.path.abspath(fastreel.__file__)), 'fullclips.py')).read(); need = {'film_clips.py'}
while True:         # what film_clips.py takes from this folder, and what that takes
    more = {f'{x}.py' for f in need for x in re.findall(r'(?:^|\n|: ) *(?:import|from) (\w+)', open(os.path.join(fastreel.HL, f)).read()) if os.path.exists(os.path.join(fastreel.HL, f'{x}.py'))} | need
    if more == need: break
    need = more
ok({'reel_colour.py', 'exposure.py'} <= need and all(f"'{f}'" in hand for f in need) and all(p in hand for p in fastreel.PY if p.startswith(('numpy', 'opencv-contrib'))), f'the cut by hand has all files and packages that the colours need, or its reel stays in the house tone: {need}')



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
rep, seen = exact_run([], 'no steady stretch')
ok(seen['tool'] is None and rep['status'] == 'not_sure', f'no frames: the tool does not run: {seen}')
r = court_run({}, rep)
ok(r.court == _COARSE and r.source['exact']['why'] == ['no_frames: no steady stretch'], f'and court-source.json says why: {r.source}')

# "plan": "points": the rallies of the point finder. The best by score, at most 8 and 200 s, in the order of the film; a stretch never runs over the next.
def rally(s, e, sure, a=None, b=None): return {'serve_t': s, 'end_t': e, 'clip': [s - 2 if a is None else a, e + 3 if b is None else b], 'confidence': sure, 'score': round((e - s) * sure, 2)}


p2 = fastreel.stretches_of_points({'points': [{}] * 30, 'reel': [rally(300, 320, 0.9), rally(100, 115, 0.8), rally(500, 512, 0.7)]})
ok(p2 == {'plan': 'points', 'rallies': 30, 'stretches': [[98, 118], [298, 323], [498, 515]], 'serves': [[100, 115], [300, 320], [500, 512]], 'found': [None] * 3, 'sure': [0.8, 0.9, 0.7]},
   f"the plan of the points: the finder's own clips, the end is the dead ball: {p2}")
# "found": where the finder found each rally first, before the ball moved its serve (the row of the count of the score stands there)
FIRST = [{'serve_t': 96.0, 'end_t': 99.0, 'found_s': [90.0, 99.0]}, {'serve_t': 104.374, 'end_t': 109, 'found_s': [1.0, 2.0]}, {'serve_t': 104.374, 'end_t': 115, 'found_s': [100.004, 114.0]}, {'serve_t': 300, 'end_t': 320}, {'serve_t': 480.0, 'end_t': 512, 'found_s': [2.0, 3.0]}, {'serve_t': 500, 'end_t': 512, 'found_s': [495.5, 512.5]}]
moved_ = [rally(500, 512, 0.7), rally(300, 320, 0.9), rally(104.374, 115, 0.8), rally(700, 715, 0.7)]
w = fastreel.stretches_of_points({'points': FIRST, 'reel': moved_}); ok(w['found'] == [100.0, 300, 495.5, None] and [s[0] for s in w['serves']] == [104.37, 300, 500, 700], f'the start that was found first, of the point with the same serve and the same end; the serve when the ball was not asked; None when there is no such point: {w}')
w = fastreel.stretches_of_points({'points': FIRST, 'reel': moved_}, warm_up=[[0.0, 200.0]]); ok(w['found'] == [300, 495.5, None] and len(w['serves']) == 3, f'a rally that is left out has no start in the list: {w}')
ok([fastreel.stretches_of_points({'reel': [rally(300, 320, 0.9)], **k})['found'] for k in ({}, {'points': None})] == [[None]] * 2, 'an answer with no list of points: nobody knows it')
start = lambda s, e, *P: fastreel.found_start({'serve_t': s, 'end_t': e}, [dict(zip(('serve_t', 'end_t', 'found_s'), p)) if isinstance(p, tuple) else p for p in P])
ok([start(104.37, 120, (104.374, 120.0, [100.0, 119])), start(104.374, 120.0, (104.37, 120.004, [100.0, 119])), start('104.37', '120.0', (104.37, 120.0, [100.0, 119])), start(104.37, 120.0, ('104.374', '120', [100.0, 119]))] == [100.0] * 4, 'the two times are the same after the same rounding on both sides, also as text')
ok([start(104.37, 120.0, (104.38, 120.0, [100.0, 119])), start(104.37, 120.0, (104.37, 120.01, [100.0, 119])), start(104.37, 120.0)] == [None] * 3, 'another serve, another end, no point: nobody knows it')
ok([start(104.0, 120.0, (104.0, 120.0, [100.0, 119]), (104.0, 120.0, [103.0, 121])), start(104.0, 120.0, (104.001, 120.0, [100.0, 119]), (104.0, 120.0))] == [None] * 2, 'two points with the same times: nobody knows which')
ok(start(104.0, 120.0, None, 5, 'x', [104.0, 120.0], {}, {'serve_t': None, 'end_t': 'x'}, (104.0, 120.0, [100.0, 119])) == 100.0, 'what is no point is passed over')
ok([start(300.004, 320.0, (300.004, 320.0, *f)) for f in ((), (None,), ([],))] == [300.0] * 3 and start('300.004', 320.0, (300.004, 320.0)) == 300.0, 'the ball was not asked: the serve, as the plan rounds it')
ok(start(4.4, 15.0, (4.4, 15.0, [0.0, 12.0])) == 0.0 and [start(104.0, 120.0, (104.0, 120.0, [x, 119])) for x in ('100.004', 100, 99.996)] == [100.0] * 3, 'a start at the first picture of the film; and one as text or as a whole number')
ok([start(104.0, 120.0, (104.0, 120.0, f)) for f in ([float('nan'), 119], [float('inf'), 119], ['x', 119], [None, 119], [[1], 2], [10 ** 400, 5], 100.0, '100', {'0': 100.0})] == [None] * 9, 'a start that is no time: nobody knows it')
import point_finder_rules as _rules      # what the finder really writes: its own reel list, made of points of which the ball moved one
_pt = lambda s, e, **k: dict(serve_t=s, end_t=e, sure_s=e - s, confidence_whole=.9, evidence=dict(serve=3.0), **k); _own = [_pt(100.0, 120.0), _pt(154.38, 178.0, found_s=[150.0, 176.0], found_sure_s=26.0, times=dict(start_sure=True, end_sure=True, whole=True, seen_s=23.6)), _pt(200.0, 215.0)]
w = fastreel.stretches_of_points(json.loads(json.dumps({'points': _own, 'reel': _rules.reel(_own)}))); ok(w['found'] == [100.0, 150.0, 200.0] and w['serves'][1] == [154.38, 178.0], f'and so from the file of the finder: {w}')
many = fastreel.stretches_of_points({'points': [], 'reel': [rally(100 * k, 100 * k + 12 + 0.1 * k, 0.9) for k in range(1, 13)]})
ok(len(many['stretches']) == 8 and many['serves'][0][0] == 500, f'the 8 best: {many}')
long_ = fastreel.stretches_of_points({'points': [], 'reel': [rally(100 * k, 100 * k + 40, 0.9) for k in range(1, 7)] + [rally(900, 912, 0.6)]})
ok(sum(b - a for a, b in long_['stretches']) <= 200 and long_['serves'][-1][0] == 900, f'200 s at most, and a shorter rally still fits: {long_}')
huge = fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 350, 0.9), rally(500, 520, 0.9), rally(600, 795, 0.8)]})
ok(huge['stretches'] == [[598, 798]] and len(huge['bad_clips']) == 1 and 'longer than 200 s' in huge['bad_clips'][0], f'one rally longer than the limit is no reel of its own, not even as the best; one of 200 s fits: {huge}')
beside = fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 114, 0.9, b=114.6), rally(115.5, 130, 0.9, a=114.5)]})
ok(beside['stretches'] == [[98, 114.5], [114.5, 133]], f'the next rally begins at once: no overlap: {beside}')
ok(fastreel.stretches_of_points({'reel': []})['stretches'] == [], 'no sure rally: no stretch')
# "warm_up": a rally whose serve is in a part that the request calls a warm-up is no clip, however good, and the reel still gets its best
WARM = [rally(40, 70, 0.9), rally(180, 215, 0.9), rally(300, 320, 0.9), rally(500, 512, 0.7)]
w = fastreel.stretches_of_points({'points': [], 'reel': WARM}, warm_up=[[0.0, 280.0]])
ok(w['serves'] == [[300, 320], [500, 512]] and w['warm_up'] == [[0.0, 280.0]] and w['in_warm_up'] == [40, 180] and 'bad_clips' not in w, f'the two best rallies are in the warm-up: they stay out, and the plan says so: {w}')
ok(fastreel.stretches_of_points({'points': [], 'reel': WARM}) == fastreel.stretches_of_points({'points': [], 'reel': WARM}, warm_up=[]) and 'warm_up' not in fastreel.stretches_of_points({'points': [], 'reel': WARM}), 'no warm-up in the request: the plan is as before, with no new key')
ok([fastreel.stretches_of_points({'points': [], 'reel': [rally(s_, s_ + 20, 0.9)]}, warm_up=[[100.0, 280.0]])['serves'] for s_ in (99.9, 100, 279.9, 280)] == [[[99.9, 119.9]], [], [], [[280, 300]]],
   'the serve decides, from the first second of the part to just before its last')
ok(fastreel.stretches_of_points({'points': [], 'reel': [rally(270, 300, 0.9), rally(282, 300, 0.9, a=262)]}, warm_up=[[0.0, 280.0]])['serves'] == [[282, 300]], 'a rally that begins in the warm-up and ends after it is out; one whose clip begins there and whose serve does not is in')
w = fastreel.stretches_of_points({'points': [], 'reel': [rally(100 * k, 100 * k + 12 + 0.1 * k, 0.9) for k in range(1, 13)]}, warm_up=[[0.0, 450.0], [1150.0, 1250.0]])
ok(len(w['stretches']) == 7 and w['serves'][0][0] == 500 and w['in_warm_up'] == [100, 200, 300, 400, 1200], f'two parts, and the best are chosen after the warm-up is out: {w}')
ok(fastreel.warm_up_of({}) == [] and fastreel.warm_up_of(None) == [] and fastreel.warm_up_of({'warm_up': []}) == [] and fastreel.warm_up_of({'warm_up': [[0, 280.5], (300, 310)]}) == [[0.0, 280.5], [300.0, 310.0]], 'the parts of the request, as numbers')
ok(json.dumps(fastreel.warm_up_of({'warm_up': [[0, 280]]})) == '[[0.0, 280.0]]' and json.dumps(fastreel.stretches_of_points({'reel': []}, warm_up=((0.0, 5.0),))['warm_up']) == '[[0.0, 5.0]]', 'in a file they are decimals in lists, so a kept plan compares with the next request')
w = fastreel.stretches_of_points({'points': [], 'reel': [rally(300, 320, 0.9), rally(180, 215, 0.9), rally(40, 45, 0.5), rally(500, 512, 0.7)]}, warm_up=[[0.0, 280.0]])
ok(w['in_warm_up'] == [40, 180], f'the serves left out are in the order of the film: {w}')
w = fastreel.stretches_of_points({'points': [], 'reel': [rally(300, 320, 0.9)]}, warm_up=[[0.0, 280.0]])
ok(w['warm_up'] == [[0.0, 280.0]] and w['in_warm_up'] == [] and w['serves'] == [[300, 320]], f'a warm-up with no rally in it: the plan still says the parts: {w}')
ok([fastreel.stretches_of_points({'points': [], 'reel': [rally(s_, s_ + 20, 0.9)]}, warm_up=[[0.0, 280.0]])['serves'] for s_ in (279.996, 280.004)] == [[], [[280.0, 300.0]]], 'the serve as the finder wrote it decides, not the serve rounded for the cut')
ok([fastreel.stretches_of_points({'points': [], 'reel': [rally(s_, s_ + 20, 0.9)]}, warm_up=[[100.0, 280.0]])['serves'] for s_ in (99.996, 100.004)] == [[[100.0, 120.0]], []], 'and so at the begin of a part')
for odd in (None, 0, '', False, {}, ((0, 280),), [[0, True]], [[float('nan'), 5]], [[float('-inf'), 5]], [[-0.5, 5]], [[-1e-9, 5]], 280, '280', [280], [[280]], [[0, 280, 300]], [[280, 0]], [[5, 5]], [[-1, 5]], [[0, nan_]] if (nan_ := float('nan')) else None, [[0, float('inf')]], [[True, 5]], [['0', '5']], {'0': 280}, [[0, 280], 300]):
    try: fastreel.warm_up_of({'warm_up': odd}); said = ''
    except ValueError as e: said = str(e)
    ok(said.startswith('"warm_up" in the request must be a list of [from, to]'), f'a warm-up of another shape is an error, not an empty list: {odd!r} {said!r}')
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


def film_run(req, rep=None, found=None, before=None, heard=[[10, 20]], cuts=None, **door):
    """whole_film with made-up steps -> what it did. rep: the report of court_exact (an exception is raised); found: the point finder's output; heard: the
    stretches of the sound plan. "clips" and "used" are read from the last commit: what a job that starts again finds."""
    did = {'sound': 0, 'finder': [], 'cut': None, 'cancel': 0, 'half': []}
    def exact():
        if isinstance(rep, Exception): raise rep
        return rep
    def points(video, court, M, until):
        did['finder'].append(court); did['until'] = until - fastreel.time.time()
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
        try: did['out'] = fastreel.whole_film({'video': 'film.mov'}, td, M, fastreel.Report({'dry': True, 'matches': []}, 30), req=req, exact=fastreel.once(exact), **door)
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

# a film of 60+ keeps its plan byte-identical ('real'); one of 30 real pictures (not clean_half) shows each one twice ('twice') and has no slow reaction; every other rate, clean_half and an unknown one strip all slow parts.
# reel.json "replays" says for each replay which pictures ('real'|'twice'), on whom ('player'|'ball') and, on the ball, where it ends.
with tempfile.TemporaryDirectory() as td:
    P_ = {'card': 1, 'points': [{'id': 'c0', 'replay': {'who': 0, 't': 1}, 'react': {'t0': 1}}, {'id': 'c1', 'replay': {'on': 'ball', 't0': 1.2, 't1': 3.4, 'ends': 'ball lost'}}, None, {'id': 'c2'}]}
    raw_p = json.dumps(P_).encode(); says_ = lambda how: {'c0': {'pictures': how, 'on': 'player'}, 'c1': {'pictures': how, 'on': 'ball', 'ends': 'ball lost'}}
    def slow_(st): json.dump(st, open(f'{td}/stretches.json', 'w')); open(f'{td}/points.json', 'wb').write(raw_p); return fastreel.no_slow_parts(td), json.load(open(f'{td}/points.json'))
    for st_ in ({'fps': 60000 / 1001}, {'fps': 60.0}, {'fps': 59.4}, {'fps': 120.0}, {'fps': 60.0, 'half': True}, {'fps': 59.94, 'real': 59.94, 'half': True}, {'fps': 60.0, 'real': 60.0}):
        r_, _ = slow_(st_); ok(r_ is None and open(f'{td}/points.json', 'rb').read() == raw_p and fastreel.replays_of(td) == says_('real'), f'60+ fps byte-same plan: {st_} {r_} {fastreel.replays_of(td)}')
    for st_ in ({'fps': 60.0, 'real': 30.0}, {'fps': 60.0, 'real': 31.9}, {'fps': 30000 / 1001}):
        r_, now = slow_(st_); ok(r_ == {'mode': 'twice', 'kept': ['c0', 'c1'], 'left_out': {'replay': 0, 'react': 1}, 'why': r_['why']} and 'shows each picture twice' in r_['why'] and fastreel.replays_of(td) == says_('twice') and fastreel.no_replay_of(td) == {}, f'near 30: {st_} {r_} {now}')
        ok(now == {'card': 1, 'points': [{'id': 'c0', 'replay': {**P_['points'][0]['replay'], 'how': 'twice'}}, {'id': 'c1', 'replay': {**P_['points'][1]['replay'], 'how': 'twice'}}, None, {'id': 'c2'}]}, f'the replays keep their times, and the plan says how they are drawn: {now}')
        open(f'{td}/points.json', 'wb').write(raw_p); ok(fastreel.replays_of(td) == says_('twice'), 'a plan that does not say it: by the rate of the film')
    film_clips.SLOW_UNDER_60 = None
    try: r_, now = slow_({'fps': 30.0}); r60_, _ = slow_({'fps': 60.0})
    finally: film_clips.SLOW_UNDER_60 = 'twice'
    ok(r60_ is None and r_['left_out'] == {'replay': 2, 'react': 1} and 'mode' not in r_ and 'twice' not in r_['why'] and '30 pictures a second' in r_['why'] and now['no_replay'] == {'c0': r_['why'], 'c1': r_['why']} and not any('replay' in p for p in now['points'] if p), f'SLOW_UNDER_60 None: no slow part, and the reason in words: {r_} {now}')
    for st_ in ({'fps': 30000 / 1001, 'half': True}, {'fps': 15.0}, {'fps': None}, {'fps': 60.0, 'real': 50.0}, {'fps': 60.0, 'real': 57.9}, {'fps': 60.0, 'real': 35.0}, {'fps': 25.0}, {'fps': 50.0}, {'fps': 59.0}):
        json.dump(st_, open(f'{td}/stretches.json', 'w')); open(f'{td}/points.json', 'wb').write(raw_p); r_ = fastreel.no_slow_parts(td); now = json.load(open(f'{td}/points.json'))
        ok(r_['left_out'] == {'replay': 2, 'react': 1} and ('clean_half' in r_['why']) == ('half' in st_) and fastreel.replays_of(td) == {} and set(now.pop('no_replay').values()) == {r_['why']} and (not st_.get('real') or f"{st_['real']:.0f} pictures a second" in r_['why']) and now == {'card': 1, 'points': [{'id': 'c0'}, {'id': 'c1'}, None, {'id': 'c2'}]}, f'refused rates: {st_} {r_} {now}')
# a replay that the plan of the parts leaves out, and a point with no replay: reel.json says both
sh_ = fastreel.sh; row_ = {'step': 'replay', 'used': 'no replay of this shot', 'why': 'point 2: x'}; said_ = [{'step': 'a', 'used': 'b', 'why': 'c'}]
fastreel.sh = lambda cmd, env=None, check=True: (0, '  00-point0.json\nWAY OUT ' + json.dumps(row_) + '\n')
try: ok(fastreel.parts_of('/w', 2, {}, said_) == [('/w', '/w/match/reel/00-point0.json', False, 2), ('/w', '/w/match/reel-tall/00-point0.json', True, 2)] == fastreel.parts_of('/w', 2, {}) and said_[1:] == [row_], f'the parts, and one row for both layouts: {said_}')
finally: fastreel.sh = sh_
with tempfile.TemporaryDirectory() as td:
    for doc_, want in (({'points': []}, {}), ({'no_replay': {'c1': 'the ball is not seen'}}, {'c1': 'the ball is not seen'})): json.dump(doc_, open(f'{td}/points.json', 'w')); ok(fastreel.no_replay_of(td) == want, f'{want}')
src_ = open(fastreel.__file__).read().split('\ndef run_make(')[1]; ok("'no_replay': no_replay_of(M)" in src_ and "'replays': replays_of(M)" in src_, 'reel.json has replays and no_replay'); ok("'fps': fps, 'real': min(fps, info.get('real') or fps)," in src_, 'a film that comes cut also says how many real pictures a second it has'); ok(src_.index('points_of(W, env)') < src_.index('refined(pts, W, M, req)') < src_.index('slow = no_slow_parts(M)') < src_.index('parts_of(W, scale, env, by_points)'), 'after the points are made, before the parts are planned')

# the rate of the sound of a film, as each ffprobe writes it: an older one puts a comma behind the value when the stream has side data
def rate_heard(said):
    asked = []; stop = RuntimeError('enough')
    def sh(c, *a, **k): asked.append(c[c.index('-ar') + 1]); raise stop
    new = {'sh': sh, 'few_threads': lambda n: None, 'vol': types.SimpleNamespace(reload=lambda: None), 'subprocess': types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout=said))}; keep = {k: getattr(fastreel, k) for k in new}
    [setattr(fastreel, k, v) for k, v in new.items()]
    try: fastreel.film_sound('film.mov')
    except RuntimeError as e: return asked[0] if e is stop else str(e)
    finally: [setattr(fastreel, k, v) for k, v in keep.items()]
ok([rate_heard(x) for x in ('48000\n', '48000,\n')] == ['48000'] * 2 and 'no sound' in rate_heard('\n') and 'no sound' in rate_heard(''), 'the rate of the sound, with a comma behind it and without')

# the size of a turned film, as film_clips.probe gives it
def probed(side, mean='0/0'):
    run_ = fastreel.subprocess.run; s_ = {'width': 3840, 'height': 2160, 'r_frame_rate': '60000/1001', 'avg_frame_rate': mean, 'color_transfer': 'arib-std-b67', 'pix_fmt': 'yuv420p10le', **({'side_data_list': [{'side_data_type': 'DOVI configuration record'}, *side]} if side is not None else {})}
    def run(cmd, **k):      # as ffprobe: only what the command asks for is in the answer
        want = {w.split('=')[0]: w.split('=')[1].split(',') for w in cmd[cmd.index('-show_entries') + 1].split(':')}; return types.SimpleNamespace(stdout=json.dumps({'streams': [{q: v for q, v in s_.items() if q in want['stream'] or q == 'side_data_list' and 'rotation' in want.get('stream_side_data', ())}]}), returncode=0)
    fastreel.subprocess.run = run
    try: return [fastreel.probe('film.mov'), film_clips.probe('film.mov')]
    finally: fastreel.subprocess.run = run_
import film_clips
for side, want in ((None, (3840, 2160, False)), ([], (3840, 2160, False)), ([{'rotation': -90}], (2160, 3840, True)), ([{'rotation': 90}], (2160, 3840, True)), ([{'rotation': 270}], (2160, 3840, True)), ([{'rotation': 180}], (3840, 2160, True))):
    a_, b_ = probed(side); ok(a_ == b_ and (a_['w'], a_['h'], a_['turned']) == want, f'{side}: {a_} {b_}')
ok(a_['pix'] == 'yuv420p10le', 'and the kind of the pixels, for the colours of the cut'); a_, b_ = probed(None, '30000/1001'); ok(a_ == b_ and abs(a_['real'] - 29.97) < 0.01 and a_['fps'] > 59, f'both read the real rate: {a_} {b_}')
ok(all('avg_frame_rate' in open(m_.__file__).read().split('def probe(')[1][:900] for m_ in (fastreel, film_clips)), 'and ask for it')
f = film_run({'plan': 'points'}, EXACT_REP, FOUND)
ok(f['sound'] == 0 and f['finder'] == [{'accuracy': 'exact'}] and f['cut'] == [[98, 118], [298, 323]] and f['clips']['c1']['serve_t'] == 22.0 and f['used'] == {'asked': 'points', 'used': 'points'}, f'the switch: {f}')
ok(f['wait'] == fastreel.POINTS_WAIT and f['cancel'] == 0, f'the finder has a limit in time: {f}')
ok(0 <= fastreel.POINTS_WAIT - fastreel.BALL_STOP - f['until'] < 60 and fastreel.BALL_STOP >= fastreel.FINDER_GRACE + 60, f'and it knows when the job stops to wait: it ends the ball step before that, with the time to give its answer: {f}')
# the ball in the pauses: the counts are in the plan, the result and reel.json; a ball step that was stopped is a way out
pause_ = lambda k, joined: {'from_s': k, 'to_s': k + 4, 'joined': joined, 'why': 'why'}; over_ = {'from_s': 70, 'to_s': 74, 'why': 'not asked: over the limit'}
BALL = {'done': True, 'limit': 4, 'asked': [pause_(10, True), pause_(20, False), pause_(30, False), pause_(40, True)], 'over_limit': [over_]}; COUNTS = {'limit': 4, 'asked': 4, 'joined': 2, 'over_limit': 1}
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball=BALL)); ok(f['used'] == {'asked': 'points', 'used': 'points', 'ball': COUNTS} and f['out']['ball'] == COUNTS and 'ways_out' not in f['out'], f'how many pauses were asked, joined and over the limit: {f}')
f = film_run({'plan': 'points', 'strict': True}, EXACT_REP, dict(FOUND, ball={'done': False, 'limit': 4, 'asked': [], 'over_limit': []}, ball_stopped='the time of the step was over')); stop_ = {'limit': 4, 'joined': 0, 'stopped': 'the time of the step was over'}
ok(f['sound'] == 0 and f['cut'] == [[98, 118], [298, 323]] and f['used'] == {'asked': 'points', 'used': 'points', 'ball': stop_} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('ball in the pauses', 'the time of the step was over')], f'stopped at the ball: the points are used, also by a strict job, and the result says it: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball={'done': False, 'limit': 4, 'asked': [pause_(10, True), pause_(20, False)], 'over_limit': []}, ball_stopped='late')); ok(f['out']['ball'] == {'limit': 4, 'joined': 1, 'stopped': 'late'} and len(f['out']['ways_out']) == 1, f'the joins that were proved before the stop stay, and are counted: {f}')
grey_ = dict(pause_(10, False), why='no ball in flight shows its colour'); f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball={'done': True, 'limit': 4, 'asked': [grey_], 'over_limit': []})); ok(f['out']['ball'] == {'limit': 4, 'asked': 1, 'joined': 0, 'over_limit': 0} and 'ways_out' not in f['out'] and repr(grey_['why']) in open(os.path.join(os.path.dirname(fastreel.__file__), '..', 'ball_joins.py')).read(), f'a pause where no ball flies does not show its colour: a normal no, and no way out: {f}')
ok(fastreel.ball_counts(FOUND) is None and 'ball' not in film_run({'plan': 'points'}, EXACT_REP, FOUND)['out'] and fastreel.ball_counts({'ball': dict(BALL, asked=[], over_limit=[])}) == {'limit': 4, 'asked': 0, 'joined': 0, 'over_limit': 0}, 'an answer without the ball has no counts; no pause is a count too')
err_ = lambda k: {'from_s': k, 'to_s': k + 4, 'joined': False, 'why': 'the ball could not be read: RuntimeError: broke'}
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball={'done': True, 'limit': 4, 'asked': [err_(10), err_(20)], 'over_limit': []}))
ok(f['out']['ball'] == {'limit': 4, 'asked': 2, 'joined': 0, 'over_limit': 0, 'errors': 2} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('ball in the pauses', '2 of 2 pauses could not be read')], f'ball reads that all broke are counted and leave a way out: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball={'done': True, 'limit': 4, 'asked': [pause_(10, True), err_(20)], 'over_limit': [over_]}))
ok(f['out']['ball'] == {'limit': 4, 'asked': 2, 'joined': 1, 'over_limit': 1, 'errors': 1} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('ball in the pauses', '1 of 2 pauses could not be read')], f'one broken ball read is counted and leaves a way out too: {f}')
# the times of the rallies: the same, and the clips go by the length that is proved
end_ = lambda k, a=True, b=True, why='drop and hit': {'found_s': [k, k + 20], 'serve_t': k, 'end_t': k + 20, 'start': why, 'end': why, 'start_sure': a, 'end_sure': b, 'read_s': 20.0}; TIMES = {'done': True, 'limit': 14, 'asked': [end_(10), end_(40, b=False), end_(80)], 'over_limit': [[200, 210]]}
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, ball=BALL, times=TIMES)); ok(f['used'] == {'asked': 'points', 'used': 'points', 'ball': COUNTS, 'times': {'limit': 14, 'asked': 3, 'sure': 2, 'over_limit': 1}} and 'ways_out' not in f['out'] and fastreel.times_counts(FOUND) is None, f'how many rallies were asked, and in how many both ends are sure: {f}')
f = film_run({'plan': 'points', 'strict': True}, EXACT_REP, dict(FOUND, ball=BALL, times=dict(TIMES, done=False), times_stopped='late')); ok(f['out']['times'] == {'limit': 14, 'asked': 3, 'sure': 2, 'stopped': 'late'} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('times of the rallies', 'late')] and f['sound'] == 0, f'stopped there: the times so far are used, and the result says it: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, times=dict(TIMES, asked=[end_(10), end_(40, False, False, 'the ball could not be read: exit 1')]))); ok(f['out']['times'] == {'limit': 14, 'asked': 2, 'sure': 1, 'over_limit': 1, 'errors': 1} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('times of the rallies', '1 of 2 rallies could not be read')], f'a read that broke is a way out: {f}')
dark = dict(TIMES, asked=[end_(10, False, False, 'the ball could not be read: exit 137')], no_colour=1); f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, times=dark)); ok(f['out']['times'] == {'limit': 14, 'asked': 1, 'sure': 0, 'over_limit': 1, 'errors': 1, 'no_colour': 1} and [(w['step'], w['why']) for w in f['out']['ways_out']] == [('times of the rallies', '1 of 1 rallies could not be read'), ('colour of the ball', 'in 1 of 1 rallies it could not be read')], f'the reads for the colour broke: the result says it: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, times=dict(dark, done=False), times_stopped='late')); ok([w['why'] for w in f['out']['ways_out']] == ['late', '1 of 1 rallies could not be read', 'in 1 of 1 rallies it could not be read'], f'stopped, and reads that broke before that: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, times=dict(TIMES, asked=[end_(10, False, False, 'no rally of this film shows the colour of the ball')]))); ok(f['out']['times'] == {'limit': 14, 'asked': 1, 'sure': 0, 'over_limit': 1} and 'ways_out' not in f['out'], f'a film that does not show the colour is no error: {f}')
by_ = {'points': [], 'reel': [dict(rally(100, 115, .9), score=99.0, proved=0.0), dict(rally(200, 215, .9), score=1.0, proved=15.0), dict(rally(300, 315, .9), score=2.0, proved=12.0), dict(rally(400, 415, .9), score=98.0, proved=0.0)]}; ok([fastreel.stretches_of_points(by_, clips=n)['serves'] for n in (1, 2, 3)] == [[[200, 215]], [[200, 215], [300, 315]], [[100, 115], [200, 215], [300, 315]]], 'the proved length chooses first, and then the score')
ok(fastreel.TIMES_RALLIES == 20 and fastreel.TIMES_WAIT >= 1.5 * 57 * 60 * fastreel.TIMES_RALLIES / 20 * 4 / fastreel.TIMES_PROCS, 'the ball is asked about 20 rallies, and the wait is half as long again as that took on the Mac, 4 at once')
# The limits. The seconds of the longest call of each step on the Mac (a film of about two hours, 25 December 2026) at 2.5 times slower, and 60 s for the start of the machine
MAC = {'court_exact': 720, 'film_points': 540, 'film_stretch': 77, 'film_join': 59, 'players': 262, 'ball': 59, 'follow': 414, 'openings': 1034, 'opening_hits': 18, 'render_part': 195, 'finish_layout': 70}
LIMITS = {n: eval(t, vars(fastreel)) for t, n in re.findall(r'^@app\.function\(.*?timeout=([\w +*]+).*\)\ndef (\w+)\(', open(fastreel.__file__).read(), re.M)}
ok(set(MAC) < set(LIMITS) and all(LIMITS[k] >= 2.5 * s + 60 for k, s in MAC.items()), f'no step is cut when Modal is 2.5 times slower than the Mac: {LIMITS}')
ok(LIMITS['court_exact'] >= fastreel.EXACT_WAIT >= 2.5 * MAC['court_exact'] + 60 and LIMITS['film_points'] >= fastreel.POINTS_WAIT >= 2.5 * MAC['film_points'] + 60 + fastreel.BALL_WAIT + fastreel.TIMES_WAIT, 'and the job waits as long for the two steps that it does not wait for without an end')
mac_ = open(os.path.join(os.path.dirname(fastreel.__file__), '..', 'local_reel.py')).read(); ok(int(re.search(r"environ\.get\('POINT_BALL_LIMIT'\) or '(\d+)'", mac_)[1]) == fastreel.BALL_WAIT + fastreel.TIMES_WAIT, 'the ball has as much time on the Mac as in the job')
gb_ = {n: int(m) / 1024 for m, n in re.findall(r'^@app\.function\(.*?memory=(\d+).*\)\ndef (\w+)\(', open(fastreel.__file__).read(), re.M)}; import rally_times as rt_; n_ = lambda w, h: rt_.at_once(dict(w=w, h=h), fastreel.TIMES_PROCS); most_ = max(max(n_(w, h) * 4.7 * w * h / (3840 * 2160) for w, h in ((3840, 2160), (2560, 1440), (1920, 1080))), fastreel.TIMES_PROCS * 1.8) + 1.5
ok(n_(3840, 2160) == 1 and gb_['film_points'] >= most_ and most_ <= 9.0, f'the points have the memory for the pauses that are read at once, one of a 4K film, and then for all rallies that are read at once, beside the finder itself; and the 9 GB that the Mac counts are enough too: {gb_} {most_}')
import point_finder_rules as rules_; ok(rules_.REEL_OF == fastreel.POINT_CLIPS, 'the finder counts as many rallies in a reel as the job takes')
ok(fastreel.BALL_PAUSES >= 14 and fastreel.BALL_WAIT >= rt_.most(dict(w=3840, h=2160), fastreel.BALL_PAUSES) * 450, 'the limit is over what any film needed, so that no place in a list decides a rally, and the wait is for the most of a 4K film, one at a time')
ok(LIMITS['court_exact'] >= fastreel.EXACT_WAIT + 300 and LIMITS['film_points'] >= fastreel.POINTS_WAIT + 300, f'the machine outlives the wait by five minutes or more: the job gives the reason, not the machine: {LIMITS}')
ok(fastreel.POINTS_WAIT - fastreel.BALL_WAIT - fastreel.TIMES_WAIT >= 2.5 * MAC['film_points'] * 180 / 116 + 60, f'the finder gets the time for a film of three hours (the measured one has 116 minutes): {fastreel.POINTS_WAIT}')
AFTER = 2.5 * sum(MAC[k] for k in ('film_join', 'players', 'openings', 'opening_hits', 'render_part', 'finish_layout')) + 2.5 * 150 + 240      # the cut in software, the cold starts
ok(LIMITS['make'] >= fastreel.EXACT_WAIT + fastreel.POINTS_WAIT + AFTER and LIMITS['resume'] >= LIMITS['make'] + 300, f'the whole job has room for all of it, and resume outlives make: {AFTER} {LIMITS}')
for why, rep_, found_ in (('no_exact_court', {'status': 'not_sure'}, FOUND), ('no_exact_court', {'status': 'ok', 'court': {'accuracy': 'coarse'}}, FOUND), ('no_exact_court', dict(EXACT_REP, status='not_sure'), FOUND), ('strange_film: odd', EXACT_REP, dict(FOUND, strange_film='odd', reel=[])),
                          ('no_sure_rally', EXACT_REP, dict(FOUND, reel=[])), ('failed: RuntimeError: broke', EXACT_REP, RuntimeError('broke')), ('failed: TimeoutError: late', TimeoutError('late'), FOUND),
                          (f'failed: TimeoutError: film_points: no answer in {fastreel.POINTS_WAIT} s (TimeoutError)', EXACT_REP, TimeoutError()),
                          ('no_usable_clip: 1 left out, the first: clip 98.00 to nan, serve 100.00, end 115.00: not a number', EXACT_REP, dict(FOUND, reel=[rally(100, 115, 0.9, b=nan)]))):
    f = film_run({'plan': 'points'}, rep_, found_, before={'plan-points.json': {'c0': {}}})
    ok(f['sound'] == 1 and f['cut'] == [[10, 20]] and f['clips'] is None and f['used'] == {'asked': 'points', 'used': 'longest', 'why': why} and f['out']['points_why'] == why, f'the sound plan takes over and the result says why: {why}: {f}')
    ok(f['cancel'] == (1 if isinstance(found_, Exception) else 0), f'a finder that gave no answer is stopped: {f}')
# "strict": the job stops there, before a clip is cut, and names the step that failed; the page gets the last 240 letters of the error
def stops(run):
    try: run()
    except RuntimeError as e: return str(e)
    return ''


for step_, why, rep_, found_ in (('court', 'line_doubt', {'status': 'not_sure', 'exact': {'status': 'failed', 'why': ['line_doubt']}}, FOUND), ('court', 'failed: TimeoutError: late', TimeoutError('late'), FOUND), ('court', 'no_frames: odd', {'status': 'not_sure', 'reason': 'no_frames', 'detail': 'odd'}, FOUND),
                                 ('point finder', 'strange_film: odd', EXACT_REP, dict(FOUND, strange_film='odd', reel=[])), ('point finder', 'no_sure_rally', EXACT_REP, dict(FOUND, reel=[])), ('point finder', 'failed: RuntimeError: broke', EXACT_REP, RuntimeError('broke' * 100))):
    said = stops(lambda: film_run({'plan': 'points', 'strict': True}, rep_, found_)); ok(said.startswith(f'strict: the step "{step_}" failed: {why}') and len(said) <= 240 and said.endswith(')'), f'strict: {len(said)} {said!r}')
ok(film_run({'plan': 'points', 'strict': True}, EXACT_REP, FOUND)['cut'] == [[98, 118], [298, 323]] and all(film_run({'plan': 'points', 'strict': x}, TimeoutError('late'), FOUND)['sound'] == 1 for x in ('true', 1, False)), 'strict changes nothing when all went well, and a word is not true')
f = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, reel=FOUND['reel'] + [rally(200, 215, 0.9, b=nan)]))
ok(f['used']['used'] == 'points' and f['cut'] == [[98, 118], [298, 323]] and len(f['out']['bad_clips']) == 1, f'one broken clip: the others stay, and the result names it: {f}')
_plan = fastreel.stretches_of_points; fastreel.stretches_of_points = lambda found, **k: dict(_plan(found, **k), stretches=[[5, 9], [8, 12]])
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
# "warm_up" in a whole run: the request's parts reach the finder's plan, the plan keeps them, and a kept plan with other parts is made again
FOUND_W = dict(FOUND, reel=FOUND['reel'] + [rally(40, 75, 0.9)])
ok(film_run({'plan': 'points'}, EXACT_REP, FOUND_W)['cut'] == [[38, 78], [98, 118], [298, 323]], 'without "warm_up" the long early rally is in the reel')
f = film_run({'plan': 'points', 'warm_up': [[0, 90]]}, EXACT_REP, FOUND_W)
ok(f['cut'] == [[98, 118], [298, 323]] and f['out']['warm_up'] == [[0.0, 90.0]] and f['out']['in_warm_up'] == [40] and f['used']['used'] == 'points', f'with it the rally stays out: {f}')
kept_w = fastreel.stretches_of_points(FOUND_W, warm_up=[[0.0, 90.0]])
f = film_run({'plan': 'points', 'warm_up': [[0, 90]]}, EXACT_REP, RuntimeError('not again'), before={'film-plan.json': kept_w})
ok(f['out']['plan'] == 'points' and not f['finder'] and f['cut'] == [[98, 118], [298, 323]], f'a second run with the same warm-up keeps the plan: {f}')
for req_w, before_w, cut_w in (({'plan': 'points', 'warm_up': [[0, 110]]}, kept_w, [[298, 323]]), ({'plan': 'points'}, kept_w, [[38, 78], [98, 118], [298, 323]]), ({'plan': 'points', 'warm_up': [[0, 90]]}, dict(p2), [[98, 118], [298, 323]])):
    f = film_run(req_w, EXACT_REP, FOUND_W, before={'film-plan.json': before_w})
    ok(len(f['finder']) == 1 and f['cut'] == cut_w, f"a kept plan with another warm-up than the request's is made again: {req_w} {f}")
f = film_run({'plan': 'points', 'warm_up': [[0, 400]]}, EXACT_REP, FOUND_W)
ok(f['sound'] == 1 and f['used']['why'] == 'no_rally_after_warm_up: all 3 usable rallies are in the warm-up of the request', f'every rally in the warm-up: the reason says so: {f}')
f = film_run({'plan': 'points', 'warm_up': [[0, 400]]}, EXACT_REP, dict(FOUND_W, reel=FOUND_W['reel'] + [rally(500, 500.5, 0.9)]))
ok(f['used']['why'].startswith('no_rally_after_warm_up: all 3 usable rallies'), f'and also beside a broken clip: the warm-up took every usable rally: {f}')
f = film_run({'plan': 'points', 'warm_up': [[0, 30]]}, EXACT_REP, dict(FOUND_W, reel=[rally(500, 500.5, 0.9)]))
ok(f['used']['why'].startswith('no_usable_clip: 1 left out'), f'only a broken clip, and none in the warm-up: the old reason: {f}')
said = stops(lambda: film_run({'plan': 'points', 'strict': True, 'warm_up': [[0, 400]]}, EXACT_REP, FOUND_W)); ok(said.startswith('strict: the step "point finder" failed: no_rally_after_warm_up'), f'and a strict job stops there: {said!r}')
for req_w in ({'plan': 'points', 'warm_up': 280}, {'warm_up': [[280, 0]]}):
    try: film_run(req_w, EXACT_REP, FOUND_W); said = ''
    except ValueError as e: said = str(e)
    ok(said.startswith('"warm_up" in the request must be'), f'a warm-up of another shape stops the job, with or without the switch: {req_w} {said!r}')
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
# a work folder with clips of a run with another warm-up: the clips stay, and the result does not call them the point finder's
for req_w, plan_w, same_w in ((dict(on, warm_up=[[0, 90]]), {}, False), (on, {'warm_up': [[0.0, 90.0]], 'in_warm_up': [40.0]}, False), (dict(on, warm_up=[[0, 90]]), {'warm_up': [[0.0, 90.0]], 'in_warm_up': [40.0]}, True),
                               (dict(on, warm_up=[[0, 80]]), {'warm_up': [[0.0, 90.0]], 'in_warm_up': [40.0]}, False), (dict(on, warm_up=[]), {}, True), (on, {'warm_up': [], 'in_warm_up': []}, True), (dict(on, warm_up=[(0, 90)]), {'warm_up': [[0.0, 90.0]], 'in_warm_up': []}, True)):
    u = used_now(req_w, {'film-plan.json': dict(p2, **plan_w), 'plan-points.json': PP})
    ok(u == {'asked': 'points', 'used': 'points'} if same_w else u['used'] is None and u['why'].startswith('clips_kept: this work folder has its clips from an earlier run with the warm-up'), f'kept clips and the warm-up of the request: {req_w} {plan_w} {u}')
m = make_run(dict(on, warm_up=[[0, 90]]), before={**CLIPS, 'match/plan-points.json': PP}); u = used_now(dict(on, warm_up=[[0, 90]]), m['disk'])
ok(u['used'] is None and u['why'].startswith('clips_kept'), f'a whole job on such a folder: the result says it: {u}')
ok('clips_kept' in stops(lambda: make_run(dict(on, warm_up=[[0, 90]], strict=True), go=True, before={**CLIPS, 'match/plan-points.json': PP})), 'and a strict job stops')
for req_w in (dict(on, warm_up='BAD'), dict(off, warm_up=None), {'warm_up': [[5, 1]]}):
    try: make_run(req_w, before={**CLIPS, 'match/plan-points.json': PP}); said = ''
    except ValueError as e: said = str(e)
    ok(said.startswith('"warm_up" in the request must be'), f'a wrong warm-up stops the job at once, also with clips of an earlier run and for a reel that is not of a whole film: {req_w} {said!r}')
ok([used_now(on, d)['why'].split(':')[0] for d in ({}, {'film-plan.json': {'plan': 'request'}}, {'film-plan.json': {'plan': 'scored'}}, {'film-plan.json': {'plan': 'longest', 'points_why': 'no_sure_rally'}})] == ['no_film_plan', 'clips_kept', 'clips_kept', 'no_sure_rally'], 'always a reason; clips of an earlier request are not called stretches of this one')
ok([used_now(dict(on, **more), {'film-plan.json': {'plan': was}})['why'] for more, was in (({'stretches': [[0, 5]]}, 'request'), ({'prefer_scored_clips': True}, 'scored'))] == ['stretches_in_request', 'scored_clips_first'], 'this request gave the stretches, or asked for the scored clips first')
ok(fastreel.stretches_of_points({'points': [], 'reel': [rally(100, 101, 0.9)]})['serves'] == [[100, 101]], 'a rally of 1 s is a clip')

# the point finder's own step: its threads for numpy too, unless the machine says another number, and the length of the film
def points_run(*until, more=(), **env):
    seen = {}; new = {'finder_run': lambda cmd, env, out, until, most: seen.update(cmd=cmd, env=env, how=(os.path.basename(out), until, most)) or (3, '', {'reel': []}), 'write_json': lambda d, p: None, 'film_length': lambda v: 900.0, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None)}
    keep, was = {k: getattr(fastreel, k) for k in new}, dict(os.environ)
    with tempfile.TemporaryDirectory() as td:
        [os.environ.pop(k, None) for k in ('POINT_BALL_LIMIT', 'POINT_THREADS', 'POINT_PROCS', 'POINT_READ_THREADS', 'POINT_TIMES_PROCS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')]; os.environ.update(env); [setattr(fastreel, k, v) for k, v in new.items()]
        try: seen['out'] = fastreel.film_points('film.mov', {}, td, *until)
        finally: os.environ.clear(); os.environ.update(was); [setattr(fastreel, k, v) for k, v in keep.items()]
    return seen['cmd'][seen['cmd'].index('--threads') + 1], seen['env']['OPENBLAS_NUM_THREADS'], seen['env']['OMP_NUM_THREADS'], 'PATH' in seen['env'], seen['out'], *(seen['cmd'][seen['cmd'].index(o) + 1] for o in ('--procs', '--read-threads')), seen['env']['VECLIB_MAXIMUM_THREADS'], *(seen[k] for k in more)


ok(points_run()[:5] == ('4', '4', '4', True, {'reel': [], 'seconds': 3, 'film_s': 900.0}) and points_run(POINT_THREADS='2', OMP_NUM_THREADS='1')[:3] == ('2', '2', '1'), f'the threads of the finder: {points_run()}')
ok(points_run()[5:] == ('1', '4', '4') and points_run(POINT_THREADS='2')[5:] == ('1', '2', '2') and points_run(POINT_PROCS='3', POINT_READ_THREADS='5', POINT_THREADS='1')[5:] == ('3', '5', '1'), 'the processes that find bodies and the threads of the read: as before, or what the machine says')
ok(points_run(POINT_PROCS='', POINT_READ_THREADS='', POINT_THREADS='') == points_run() and points_run(POINT_READ_THREADS='', POINT_THREADS='3')[5:] == ('1', '3', '3'), 'an empty setting is no setting')
cmd_, how_ = points_run(5000.0, more=('cmd', 'how'))[-2:]; ok(cmd_[cmd_.index('--ball'):] == ['--ball', '--ball-limit', str(fastreel.BALL_PAUSES), '--times', '--times-limit', str(fastreel.TIMES_RALLIES), '--times-procs', '4'] and points_run(POINT_TIMES_PROCS='6', more=('cmd',))[-1][-1] == '6' and cmd_[1:3] == ['/root/hl/point_finder.py', 'film.mov'] and cmd_[4].endswith('/point-finder.json') and how_ == ('point-finder.json', 5000.0, 0.0), f'the finder looks at the ball, in 4 pauses at most and at the ends of the longest rallies, and its answer is read where it writes it: {cmd_} {how_}')
ok(points_run(POINT_BALL_LIMIT='7200', more=('how',))[-1] == ('point-finder.json', None, 7200.0), 'where no job waits with a clock, the ball step has its own limit')

# a finder that is stopped, or breaks, in the ball step still gives its points: those that it wrote before the ball
FINDER = """import json, os, signal, sys, time
out, how = sys.argv[1:3]
def write(done, n):
    with open(out + '.new', 'w') as f: json.dump({'points': [n], 'ball': {'done': done or how == 'later', 'limit': 4, 'asked': [], 'over_limit': []}, **({'times': {'done': done}} if how in ('later', 'breaks') else {})}, f)
    os.replace(out + '.new', out)
def end(*_):
    open(out + '.term', 'w').close()
    if how != 'deaf': raise SystemExit(143)
signal.signal(signal.SIGTERM, end); print('it began', flush=True)
if how == 'early': print('no detector', file=sys.stderr); sys.exit(3)
if how == 'silent': sys.exit(0)
if how == 'slow': time.sleep(2.5)
write(False, 'without joins')
if how == 'breaks': print('the ball broke', file=sys.stderr); sys.exit(5)
while how in ('hangs', 'deaf', 'later'): time.sleep(.1)
write(True, 'with joins'); print('done')
"""
def finder(how, old=False, **k):
    """-> (what finder_run gives or raises, whether the finder was asked to end, the seconds)"""
    with tempfile.TemporaryDirectory() as td:
        open(f'{td}/f.py', 'w').write(FINDER); out = f'{td}/point-finder.json'; a = fastreel.time.time()
        if old: json.dump({'points': ['old'], 'ball': {'done': True, 'limit': 4, 'asked': [], 'over_limit': []}}, open(out, 'w'))
        try: r = fastreel.finder_run([sys.executable, f'{td}/f.py', out, how], dict(os.environ), out, **k)
        except RuntimeError as e: r = str(e)
        return r, os.path.exists(out + '.term'), fastreel.time.time() - a


(t_, said_, got_), term, _ = finder('fine', old=True, until=fastreel.time.time() + 600, most=600.0); ok(got_ == {'points': ['with joins'], 'ball': {'done': True, 'limit': 4, 'asked': [], 'over_limit': []}} and not term and 'it began' in said_ and 'done' in said_ and t_ >= 0, f'a finder that ends by itself: its last answer: {got_} {said_!r}')
r, term, s_ = finder('hangs', until=fastreel.time.time() + 3); ok(r[2]['points'] == ['without joins'] and r[2]['ball_stopped'] == 'the time of the step was over' and term and s_ < 25, f'the time of the job is over in the ball step: the answer without joins, and the finder is asked to end: {r} {term} {s_:.1f}')
r, term, s_ = finder('hangs', old=True, most=1.0); ok(r[2]['points'] == ['without joins'] and r[2]['ball_stopped'] == 'no end after 1 s' and term and s_ < 25, f'the same by its own limit: {r} {term} {s_:.1f}')
r, term, _ = finder('later', most=1.0); ok(r[2]['times_stopped'] == 'no end after 1 s' and 'ball_stopped' not in r[2] and term, f'stopped after the joins, at the times of the rallies: {r}')
r, term, _ = finder('slow', old=True, until=fastreel.time.time() - 5); ok(isinstance(r, tuple) and r[2]['points'] in (['with joins'], ['without joins']) and 'points' in r[2], f'before the first answer nobody stops it, also when the time is over and an older file is there: {r}')
keep_g, fastreel.FINDER_GRACE = fastreel.FINDER_GRACE, 1
try: r, term, s_ = finder('deaf', most=1.0); ok(r[2]['points'] == ['without joins'] and term and s_ < 25, f'one that does not end when it is asked is killed: {r} {s_:.1f}')
finally: fastreel.FINDER_GRACE = keep_g
r, _, _ = finder('breaks', old=True); ok(r[2]['points'] == ['without joins'] and r[2]['ball_stopped'].startswith('the finder ended with 5: ') and 'the ball broke' in r[2]['ball_stopped'] and r[2]['times_stopped'] == r[2]['ball_stopped'], f'it breaks at the ball: the points stay, and the reason is there: {r}')
r, _, _ = finder('early', old=True); ok(isinstance(r, str) and r.startswith('python point_finder.py failed: ') and 'no detector' in r, f'it breaks before its first answer: no points, and an answer of an earlier run is none: {r}')
r, _, _ = finder('silent', old=True); ok(isinstance(r, str) and 'wrote no answer' in r, f'nor when it ends well and writes nothing: {r}')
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

# the threads: the first line of each step, and as many as the cores that it asks for
STEPS_ = re.findall(r'^@app\.function\(.*?cpu=([\d.]+).*\)\ndef (\w+)\(.*\):\n((?:    .*\n|\n)+)', open(fastreel.__file__).read(), re.M); FIRST_ = {n: re.search(r'^    few_threads\((\d+)\)$', b, re.M) for _, n, b in STEPS_}
ok(len(STEPS_) == 19 and {n for n in FIRST_ if not FIRST_[n]} == {'resume', 'read_serve'} and all(FIRST_[n].group(1) == c for c, n, _ in STEPS_ if FIRST_[n]), f'each step sets its threads, as many as its cores: {[(n, c, FIRST_[n] and FIRST_[n].group(1)) for c, n, _ in STEPS_]}')
with tempfile.TemporaryDirectory() as td:
    import subprocess as _sp; open(f'{td}/cv2.py', 'w').write('n = 99\ndef setNumThreads(k):\n    global n; n = k\n'); open(f'{td}/onnxruntime.py', 'w').write('class SessionOptions: intra_op_num_threads = inter_op_num_threads = 0\nclass InferenceSession:\n    def __init__(self, path, sess_options=None, providers=None, **k): self.o, self.p = sess_options, providers\n')
    see = "import os, cv2, onnxruntime as o, concurrent.futures as cf; s = o.InferenceSession('m'); print(cv2.n, getattr(s.o, 'intra_op_num_threads', 0), s.p, cf.ThreadPoolExecutor(64)._max_workers, *[os.environ.get(k) for k in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'OPEN_JOBS')], flush=True)"
    body = [x for x in __import__('ast').parse(open(fastreel.__file__).read()).body if getattr(x, 'name', None) == 'few_threads']; src = open(fastreel.__file__).read().split('\n')[body[0].lineno - 1:body[0].end_lineno]
    prog = f'import os, sys, subprocess\nTHREADS = {fastreel.THREADS!r}\n' + '\n'.join(src) + f"\nfew_threads(4, {fastreel.HL!r}); few_threads(9, {fastreel.HL!r})\n{see}\nsubprocess.run([sys.executable, '-c', {see!r}])\n"
    env_ = {k: v for k, v in os.environ.items() if not k.endswith('_NUM_THREADS') and k not in ('REEL_THREADS', 'REEL_BIN', 'OPEN_JOBS')}; run_ = lambda **e: _sp.run([sys.executable, '-c', prog], capture_output=True, text=True, env=dict(env_, PYTHONPATH=td, **e))
    if sys.version_info >= (3, 10):
        r_ = run_(); ok(r_.stdout.split('\n')[:2] == ["0 4 ['CPUExecutionProvider'] 64 4 4 4", "0 4 ['CPUExecutionProvider'] 4 4 4 4"], f"the step itself and a program that it starts: OpenCV, a model, a pool (not Modal's own), OpenMP: {r_.stdout} {r_.stderr[-900:]}")
        r_ = run_(REEL_THREADS='2'); ok(r_.stdout.split('\n')[:2] == ['99 0 None 64 None None None'] * 2, f'on the Mac the runner has set the threads, and the step changes nothing: {r_.stdout} {r_.stderr[-500:]}')
# no download in a run: the image with the model goes offline after its download line, and it proves it with the model
_src = open(fastreel.__file__).read().split('\nwho_image = ')[1].split('\n\n')[0]; ok(_src.count('.run_commands(') == 2 and _src.index("run_commands(") < _src.index(".env({'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1'})") < _src.rindex('.run_commands(') < _src.index('.add_local_dir('), 'the model is loaded once from the net and once without it')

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
    return [x.split(':')[0] for x in cmds[0][cmds[0].index('-filter_complex') + 1].replace('[b]', ',').split(',') if x.startswith('scale=') and x[6].isdigit()]


ok([cut_width(*x) for x in ((3840, 3840), (2880, 3840), (2880, 1920), (3840, 5312))] == [['scale=1920'], ['scale=2880', 'scale=1920'], ['scale=1920'], ['scale=3840', 'scale=1920']], 'only a film that is wider than the clean file is made smaller')


COMMITS = []      # of the last runs: (the steps so far, the files of the match) at each commit of the volume
SAVED_POINTS = []      # of the last runs: the text of points.json at each commit of the volume (None: not there yet)


# The whole job from the start to reel.json, with every step and every command written down instead of run.
def full_run(job=fastreel, files=None, clips=((0, 5), (5, 9)), over=None, logs=None, choices=None, who=None, known=None, **req):
    """-> (every step, command and post in its order, the answer, reel.json, the files that later steps read). The folder of the run reads as <T>."""
    seen, back, near = [], {}, 1; logs = logs or {}      # over: {the name of a step: what it answers here}; logs: {a program: its log, 'clips': the ways out of that step}; choices: the text of choices.json; who: more of the answer of who.py; known: more of its who.json
    with tempfile.TemporaryDirectory() as td:
        W = os.path.join(td, 'work'); M = os.path.join(W, 'match'); os.makedirs(os.path.join(M, 'names')); film = os.path.join(td, 'film.mov'); open(film, 'w').close(); choices is None or open(os.path.join(td, 'choices.json'), 'w').write(choices); J = lambda doc, name: json.dump(doc, open(os.path.join(M, name), 'w'))
        say = lambda *x: seen.append(json.loads(json.dumps(x, default=str).replace(td, '<T>')))
        for n, doc in (files or {}).items(): J(doc, n)
        def sh(cmd, env=None, check=True):
            say('run', cmd, {k: v for k, v in (env or {}).items() if k not in os.environ or os.environ[k] != v}); name = os.path.basename(cmd[1]) if len(cmd) > 1 else ''
            if name == 'fast_points.py': J({'points': [{'id': f'c{n}', 'last_t': b - 1, 'serve_t': a + 1, 'dead_t': b - 0.5, 'start_t': a, 'end': b} for n, (a, b) in enumerate(clips)], 'left_out': [], 'card': {'tiles': []}}, 'points.json')
            return 1.0, '  00-versus.json\n  01-point0.json\nsegments' if name == 'reel_points.py' else logs.get(name, '')
        def step(name, out):
            def one(*a): say(name, *a); return out(*a)
            def later(*a): say(name + ' starts', *a); r = out(*a); return types.SimpleNamespace(get=lambda timeout=None: (say(name + ' is waited for'), r)[1], cancel=lambda: None)
            return types.SimpleNamespace(remote=one, spawn=later, map=lambda jobs: [one(j) for j in jobs])
        def find(W_, req_, ans):
            J(req_, 'request.json'); J({'state': 'names', 'goes_on': True, **(known or {})}, 'who.json'); J({'clips': [{'a': a, 'b': b, 'match': near, 'near': [0, 1], 'far_named': False, 'no_name': [0, 1, 2, 3]} for a, b in clips]}, 'clips.json')
            [J({}, f'{k}-m{m}.json') for k in ('ident',) for m in (1, 2)]; [J({}, f'match-{m}.json') for m in (1, 2)]; [J({'kind': 'players', 'named': True, 'poster': 4.6}, f'versus-m1-{k}.json') for k in ('wide', 'tall') if f'versus-m1-{k}.json' not in (files or {})]; J({}, 'names/names.json'); return {'who': {'state': 'names', 'ask': [0, 1], **(who or {})}, 'times': {'who': 1}, 'log': 'who'}
        def cut(P, W_, M_, R, req=None, exact=None, **more): say('clips', *more); open(f'{W}/clean4k.mp4', 'w').close(); J({'stretches': clips, 'fps': 60.0, 'scale': 2}, 'stretches.json'); json.dump({'clips': clips}, open(f'{W}/film.json', 'w')); return {'plan': 'x', 'ways_out': logs.get('clips', [])}
        info = {'w': 3840, 'h': 2160, 'rate': '60/1', 'fps': 60.0, 'trc': ''}; clipmod = types.SimpleNamespace(**{k: getattr(film_clips, k) for k in ('real_of', 'real_slow', 'near_30', 'slow_kind', 'SHOWN', 'SLOW', 'SLOW_UNDER_60')}, clip_scale=lambda i: 2, probe=lambda p: (say('probe', p), info)[1])
        new = {'sh': sh, 'whole_film': cut, 'court_exact': step('court_exact', lambda v: _PASS), 'court_of': lambda req_, M_, exact=None: (say('court'), exact and exact(), {'source': 'found'})[2], 'players': step('players', find),
               'openings': step('openings', lambda *a: {'portraits': 1, 'log': [], 'openings': []}), 'opening': step('opening', lambda j: [j[1], j[2], 1, [], 'card']), 'opening_hits': step('opening_hits', lambda *a: ['no shots']), 'follow': step('follow', lambda j: (j[1], 1.0, '')), 'ball': step('ball', lambda j: (j[1], 1.0)),
               'read_serve': step('read_serve', lambda j: (j[0], {'result': None, 'sheets': 0, 'cost': 0.0})), 'render_part': step('render_part', lambda j: (os.path.basename(j[1]), 1.0)), 'finish_layout': step('finish_layout', lambda j: (j[1], {}, 9.0)),
               'home': lambda W_: {'HL_HOME': '/work'}, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: (COMMITS.append((names_of(seen), sorted(os.listdir(M)))), SAVED_POINTS.append(open(f'{M}/points.json').read() if os.path.exists(f'{M}/points.json') else None))), 'pysecrets': types.SimpleNamespace(token_urlsafe=lambda n: 'token'),
               'paths': lambda r: {'W': W, 'video': film, 'choices': os.path.join(td, 'choices.json'), 'answer': '', 'reels': os.path.join(td, 'reels'), 'up': None}}
        new.update({k: step(k, v) if k not in ('court_of', 'whole_film', 'look_track', 'openings_to_make', 'look_of', 'no_slow_parts', 'track_of', 'look_music_of', 'vol', 'score_phase1', 'score_phase2', 'score_rest') else v for k, v in (over or {}).items()})
        os.environ.setdefault('REELS_HOST', 'https://reels.test'); keep = {k: getattr(job, k) for k in new}; post = job.Report.post; job.Report.post = lambda self, body, **k: say('post', {k: v if k != 'progress' else v['step'] for k, v in body.items()})
        was = sys.modules.get('film_clips'); sys.modules['film_clips'] = clipmod
        for k, v in new.items(): setattr(job, k, v)
        try: got = job.run_make({'dry': True, 'whole': True, 'matches': [{'code': 'M1', 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]}], **req})
        finally:
            job.Report.post = post
            for k, v in keep.items(): setattr(job, k, v)
            if was is None: del sys.modules['film_clips']
            else: sys.modules['film_clips'] = was
        reel = json.load(open(os.path.join(td, 'reels', 'token', 'reel.json'))); reel.pop('made'); got.pop('clock')
        for n in sorted(os.listdir(M)):
            if n.endswith('.json'): back[n] = json.loads(open(os.path.join(M, n)).read().replace(td, '<T>'))
    return seen, json.loads(json.dumps(got).replace(td, '<T>')), reel, back


names_of = lambda run: [x[0] if x[0] != 'run' else os.path.basename(x[1][1]) if x[1][0] == 'python' else x[1][0] for x in run if x[0] != 'post']
plan_steps = ['fast_points.py']; parts_steps = ['reel_points.py', 'reel_points.py'] + ['render_part'] * 4 + ['finish_layout'] * 2 + ['cp', 'cp', 'ffmpeg', 'ffmpeg']
N_, answer, reel, files = full_run()
ok(names_of(N_) == ['court_exact starts', 'clips', 'court', 'court_exact is waited for', 'players', 'cp', 'openings starts', 'ball starts', 'ball starts', 'follow', 'follow', 'ball is waited for', 'ball is waited for', *plan_steps, 'openings is waited for', 'opening_hits', *parts_steps],
   f'the normal job: its steps and their order: {names_of(N_)}')
ok(reel['names'] == answer['names'] == {'shown': True, 'why': 'the names are sure'}, f'the normal job says that the names are in the opening: {reel}'); ok(reel['portraits'] == answer['portraits'] == {'shown': True, 'why': 'the names are sure'}, f'and that the players are in the opening: {reel}')
run_of = lambda run, name: [x for x in run if x[0] == name or x[0] == 'run' and name in str(x[1])]
ok(run_of(N_, 'fast_points.py')[0][1:] == [['python', '/root/hl/fast_points.py', '<T>/work/proxy.mp4', '<T>/work/match/request.json', '<T>/work/match/points.json'], {'HL_HOME': '/work', 'CHEERS': '/vol/assets/cheers', 'ENDCARD': '/vol/assets/endcard/feedback.png', 'FILM': '<T>/work/film.json'}], 'the command of the plan')
E_ = {'HL_HOME': '/work', 'CHEERS': '/vol/assets/cheers', 'ENDCARD': '/vol/assets/endcard/feedback.png', 'SCALE': '2', 'HIRES': '<T>/work', 'VERSUS': '<T>/work/match/versus-m1', 'COUNTER': '0'}; C_ = ['python', '/root/hl/reel_points.py', '<T>/work/proxy.mp4', '<T>/work/match/points.json', '<T>/work/match/match-1.json']
ok([x[1:] for x in run_of(N_, 'reel_points.py')] == [[C_ + ['<T>/work/match/reel', '/tmp/x.mp4', 'plan'], E_], [C_ + ['<T>/work/match/reel-tall', '/tmp/x.mp4', 'plan'], dict(E_, TALL='1', TALL_FOLLOW='1')]], 'the commands of the parts, wide and tall')
ok([x[1] for x in run_of(N_, 'render_part')] == [['<T>/work', f'<T>/work/match/{d}/{s}', d == 'reel-tall', 2] for d in ('reel', 'reel-tall') for s in ('00-versus.json', '01-point0.json')] and run_of(N_, 'openings starts')[0][1:] == ['<T>/work', '1', 2, 'glass'], 'the jobs of the drawing and of the openings')

# the paid reader of the serve: only with "read_serves": true. Else no call, and no clip start moves, also not with the answers of an earlier paid run in the folder
import serve_reader as _sr
def _reads(cached=False, **req):
    """A run of which the reader is sure of a serve at 2 s in each clip -> (the steps, the starts of the clips, what the log of the job says)."""
    def one(j): return j[0], {'result': {'serve_t': j[2] + 2.0, 'confidence': 0.95}, 'sheets': 1, 'cost': 0.1, 'provider': 'anthropic'}
    asked = []; real = _sr.apply_serves, fastreel.cached_serve_reads
    _sr.apply_serves = lambda pts, win, got: [p.update(serve_t=got[p['id']]['serve_t'], serve_by='reader') for p in pts if got.get(p.get('id'))] and len(got)
    fastreel.cached_serve_reads = lambda path, jobs, run: (asked.extend(jobs), real[1](None, jobs, lambda todo: run(todo) and [one(j) for j in todo]))[1]
    old = {'points.json': {'points': [{'id': 'c0', 'serve_t': 3.3, 'last_t': 4, 'serve_by': 'reader'}, {'id': 'c1', 'serve_t': 7.7, 'last_t': 8, 'serve_by': 'reader'}]}, 'serves-cache.json': {'c0:0.00:5.00:4.00': {'result': {'serve_t': 3.3}}, 'c1:5.00:9.00:8.00': {'result': {'serve_t': 7.7}}}} if cached else {}
    try:
        import contextlib, io
        _buf = io.StringIO()
        with contextlib.redirect_stdout(_buf): run, _, _, files_ = full_run(files=old, **req)
        if req.get('read_serves') is True: ok("'by': {'anthropic': 2, 'cache': 0, None: 0}" in _buf.getvalue(), _buf.getvalue())
    finally: _sr.apply_serves, fastreel.cached_serve_reads = real
    return names_of(run).count('read_serve'), len(asked), [p['serve_t'] for p in files_['points.json']['points']]


for how in ({}, {'read_serves': False}, {'read_serves': 'true'}, {'read_serves': 1}):
    for old in (False, True): ok(_reads(old, **how) == (0, 0, [1, 6]), f'the paid reader is off: no call, no clip start moves: {how}, an earlier run: {old}: {_reads(old, **how)}')
r_ = _reads(read_serves=True); ok(r_ == (2, 2, [2.0, 7.0]), f'"read_serves": true asks it for each clip, and the starts move: {r_}')
_src = open(fastreel.__file__).read(); _rs_dec = _src[:_src.index('def read_serve(')].splitlines()[-1]; ok(_src.count('read_serve.map') == 1 and '.remote(' not in ''.join(l for l in _src.splitlines() if 'read_serve' in l) and _src.count("secrets=[modal.Secret.from_name('anthropic-secret')]") == 1 and "secrets=[modal.Secret.from_name('anthropic-secret')]" in _rs_dec, 'one place calls the reader, and the serve reader function gets the key')

# the honest rules on the points (`refined`): once, after the serves, with every file that the job has; what they change is what the parts are planned from
import score_bridge
for reel_ in ({}, {'reel': 'fast'}):
    asked = []; balls = []; real = score_bridge.refine_fastreel_points
    def rules(pts, **k): balls.append(k.pop('ball')); asked.append(json.loads(json.dumps([pts, k]))); pts['points'][0]['title'] = 'by the rules'; return {'ruled': 1}
    score_bridge.refine_fastreel_points = rules; docs = {'score-engine.json': {'e': 1}, 'score-sets.json': {'s': 1}, 'option2c-plan.json': {'o': 1}}
    try: got_ = full_run(files=docs, **reel_)[3]; full_run(files={**docs, 'option2c-final.json': {'o': 2}}, **reel_); full_run(**reel_)
    finally: score_bridge.refine_fastreel_points = real
    was_fp = sys.modules.get('fast_points'); sys.modules['fast_points'] = types.SimpleNamespace(ball_replay_after=lambda M, p: (os.path.basename(M), p))
    try: ok([b('p') for b in balls] == [('match', 'p')] * 3, 'the rules get the way to measure a ball replay again, in the folder of the match')
    finally: sys.modules.pop('fast_points') if was_fp is None else sys.modules.update(fast_points=was_fp)
    k = [x[1] for x in asked]; ok(len(asked) == 3 and [p['id'] for p in asked[0][0]['points']] == ['c0', 'c1'] and got_['points.json']['points'][0].get('title') == 'by the rules', f'the rules run once in a run, and points.json keeps what they say: {asked}')
    ok(all(x['stretches'] == x['film'] == [[0, 5], [5, 9]] and x['req']['matches'][0]['code'] == 'M1' for x in k), f'the rules get the clips and the request: {k}')
    ok([(x['engine'], x['score_doc'], x['option2c_doc']) for x in k] == ([(None, None, None)] * 3 if reel_ else [({'e': 1}, {'s': 1}, {'o': 1}), ({'e': 1}, {'s': 1}, {'o': 2}), (None, None, None)]), f'and the files of the score, the final one before the plan; a fast reel has none: {k}')

# the ways out: reel.json and the answer have the same list, always; "strict" stops at the steps of STRICT_STEPS
ok(reel['fallbacks'] == answer['fallbacks'] == [{'step': 'beat of the music', 'used': 'plain cuts and the older sound', 'why': reel['fallbacks'][0]['why']}], f'the track is not there in this test, and the list says so: {reel}')
BEAT_ = {'look_track': lambda *a: None}; W_O = fastreel.way_out; BAD_ = {'source': 'found', 'accuracy': 'coarse', 'exact': {'status': 'failed', 'why': ['line_doubt', 'few']}}; OPEN_ = lambda **went: lambda *a: {'portraits': 1, 'log': [], 'openings': [], 'went': went}
def ways(over=None, files=None, **k): r = full_run(over={**BEAT_, **(over or {})}, files=files, **k); assert r[2]['fallbacks'] == r[1]['fallbacks']; return [(x['step'], x['why']) for x in r[2]['fallbacks']]


ok(ways() == [] and full_run(over=BEAT_)[2]['fallbacks'] == [], 'nothing failed: the list is there, and empty')
ROWS_ = (('court', {'court_of': lambda *a: BAD_}, 'line_doubt; few'), ('court', {'court_of': lambda *a: {'source': 'place', 'accuracy': 'coarse', 'reason': 'dark', 'detail': 'night', 'exact': {'status': 'not_run', 'why': ['x']}}}, 'dark: night'),
         ('portraits', {'openings': OPEN_(portraits=[W_O('portraits', 'x', 'no memory')])}, 'no memory'), ('opening', {'openings': OPEN_(**{'1': [W_O('opening', 'card', 'no font')] * 2})}, 'no font'), ('opening', {'opening_hits': lambda *a: 'no shots: RuntimeError: no picture'}, 'RuntimeError: no picture'))
for step_, over_, why in ROWS_:
    ok(ways(over_) == [(step_, why)], f'the list has it: {step_} {ways(over_)}'); said = stops(lambda: ways(over_, strict=True)); ok(said.startswith(f'strict: the step "{step_}" failed: {why}'), f'strict stops: {step_} {said!r}')
for step_, over_, why in (('beat of the music', {'look_track': lambda *a: 'no track'}, 'no track'), ('public version', {'finish_layout': lambda j: (j[1], {'share': 'failed: no room'} if j[1] else {}, 9.0)}, 'failed: no room'),
                          ('colours', {'render_part': lambda j: (os.path.basename(j[1]), 1.0, *(['colours: the house tone for 1.00-2.00: odd'] if j[2] and 'point0' in j[1] else []))}, 'reel-tall/01-point0.json: colours: the house tone for 1.00-2.00: odd')):
    ok(ways(over_) == ways(over_, strict=True) == [(step_, why)], f'in the list, and no stop with strict: {step_} {ways(over_)}')
ok(ways({'court_of': lambda *a: {'source': 'found', 'accuracy': 'coarse', 'exact': {'status': 'not_run', 'why': ["a phone's cut"]}}}, strict=True) == ways({'court_of': lambda *a: {'source': 'request'}}, strict=True) == [], "a phone's cut has no exact court, and a drawn court was asked for: no way out")
ok(ways(files={'film-plan.json': {'plan': 'longest', 'stretches': []}}, plan='points') == [('point finder', 'clips_kept: this work folder has its clips from an earlier run with the plan "longest"')] and 'point finder' in stops(lambda: ways(files={'film-plan.json': {'plan': 'longest'}}, plan='points', strict=True)), 'the clips of an earlier run by the sound: also a way out')
ok(fastreel.plan_ways_out({'asked': 'points', 'used': 'request', 'why': 'x'}) == fastreel.plan_ways_out(None) == [], 'rallies that the request names are what was asked for')
r_ = full_run(over={**BEAT_, 'openings': OPEN_(**{'1': [W_O('opening', 'card', 'no font')]})}); ok(r_[3]['ways-out.json'] == {'clips': [], 'portraits': [], '1': [W_O('opening', 'card', 'no font')], 'parts': {}} and names_of(r_[0]) == names_of(N_), f"the next run on this folder reads how the opening went, and no step changed: {r_[3]['ways-out.json']}")
KEPT_ = {'openings_to_make': lambda *a: []}; OLD_ = {'ways-out.json': {'1': [W_O('opening', 'card', 'no font')], 'parts': {'reel/01-point0.json': ['colours: the house tone: odd']}}, 'versus-m1-wide.mp4': {}, 'versus-m1-wide.json': {'poster': 5.1}}
ok(ways(KEPT_, OLD_) == [('opening', 'no font')] and ways(KEPT_) == [('opening of an earlier run', 'that run did not write how it was drawn')] == ways(KEPT_, strict=True), f'a second run that skips the openings still says how they went: {ways(KEPT_, OLD_)}')
gone_ = []; real = fastreel.stop_if_strict; fastreel.stop_if_strict = lambda req, rows: (gone_.append(sorted(x for x in os.listdir(os.path.dirname(HERE_[0])) if x.startswith('versus'))) if rows and rows[0]['step'] != 'players' else None, real(req, rows))[1]; HERE_ = ['']
try: stops(lambda: ways({**KEPT_, 'court_of': lambda r, M, *a: (HERE_.__setitem__(0, f'{M}/x'), {'source': 'request'})[1]}, OLD_, strict=True))
finally: fastreel.stop_if_strict = real
ok(gone_ == [[]], f'strict: the poorer opening of an earlier run goes away before the job stops, so the next run draws it again: {gone_}')
with tempfile.TemporaryDirectory() as td:
    ok([x['step'] for x in fastreel.colour_ways_out(td, 'arib-std-b67')] == ['colours'] and fastreel.colour_ways_out(td, 'bt709') == [], 'an HDR film without its colours'); open(f'{td}/look.json', 'w').close(); ok(fastreel.colour_ways_out(td, 'arib-std-b67') == [], 'and with them')
ok(fastreel.ways_out_text([]).startswith('ways out: none') and fastreel.ways_out_text([W_O('court', 'x', 'a\nb')]).splitlines() == ['ways out: 1', '- court: x. Why: a b'], 'the last lines of the log')

# a second run that draws one opening again keeps what the other openings said, and "strict" still sees it
TWO_ = {'matches': [{'code': c, 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]} for c in ('M1', 'M2')]}; FAILED_ = {'ways-out.json': {'1': [W_O('opening', 'card', 'match 1 failed earlier')]}}
AGAIN_ = {'openings_to_make': lambda *a: [2], 'openings': OPEN_(portraits=[], **{'2': [W_O('announcer', 'no voice', 'x')]})}
ok(ways(AGAIN_, FAILED_, **TWO_) == [('opening', 'match 1 failed earlier'), ('announcer', 'x')] and 'match 1 failed earlier' in stops(lambda: ways(AGAIN_, FAILED_, strict=True, **TWO_)), f'the opening of match 1 was not drawn again: {ways(AGAIN_, FAILED_, **TWO_)}')
ok(ways({'openings_to_make': lambda *a: [1, 2], 'openings': OPEN_(portraits=[])}, FAILED_, **TWO_) == [], 'it was drawn again, and well: the old word goes'); ok(ways(AGAIN_, {}, **TWO_)[0] == ('opening of an earlier run', 'that run did not write how it was drawn'), 'and an opening of which nobody wrote how it was drawn is in the list')
# a part that this reel does not have any more
OLD_PART = {'ways-out.json': {'parts': {'reel/99-removed.json': ['colours: the house tone: stale'], 'reel/01-point0.json': ['colours: the house tone: old']}}}; r_ = full_run(over=BEAT_, files=OLD_PART); ok(r_[2]['fallbacks'] == [] and r_[3]['ways-out.json']['parts'] == {}, f'every part is drawn or asked for in each run, so only what they say now counts: {r_[3]["ways-out.json"]}')

# "reel": "fast"
COMMITS.clear(); Q, answer, reel, files = full_run(reel='fast')
HITS_SEE = []; full_run(matches=[{'code': 'M1', 'score': '6-4 6-3', 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]}], over={'opening_hits': lambda W_: (HITS_SEE.append((open(f'{W_}/match/points.json').read(), SAVED_POINTS[-1] if SAVED_POINTS else None)), ['no shots'])[1]})
ok(len(HITS_SEE) == 1 and HITS_SEE[0][0] == HITS_SEE[0][1], 'the points, with the score of this run in them, are saved on the volume before another machine reads them for the hits of the opening, and before the reload after it')
LATE_ = ['court', 'court_exact is waited for']; ok(names_of(Q) == ['court_exact starts', 'clips', *LATE_, 'opening starts', 'opening starts', 'ball starts', 'ball starts', 'follow', 'follow', 'ball is waited for', 'ball is waited for', *plan_steps, 'opening is waited for', 'opening is waited for', 'opening_hits', *parts_steps],
   f'a fast reel: no step for the people; the openings beside the tracks, when the stills of the clips are there: {names_of(Q)}')
COMMITS.clear(); Q0 = full_run(reel='fast', look=False)[0]; ok(names_of(Q0)[:7] == ['court_exact starts', 'probe', 'opening starts', 'opening starts', 'clips', *LATE_] and names_of(Q0).count('opening starts') == 2 and sorted(names_of(Q0) + ['opening_hits']) == sorted(names_of(Q) + ['probe']), f'the plain openings need the match file only, so they start beside the court: {names_of(Q0)}')
ok(any('match-1.json' in f and 'opening starts' not in n for n, f in COMMITS), f'and the match file is on the volume before: {COMMITS}')
said = [x[1] for x in run_of(Q, 'post') if 'token' in x[1]]; ok(reel['names'] == {'shown': False, 'why': 'fast_reel'} == answer['names'] == said[0].get('names') and 'far_names_unsure' not in reel['missing'] + said[0]['missing'], f'it says that the names are left out, and why, also to the app; no name was unsure: {reel} {said}')
ok(all('names' not in x[1] for x in run_of(N_, 'post')) and 'far_names_unsure' in [x[1] for x in run_of(N_, 'post') if 'token' in x[1]][0]['missing'], 'the normal job posts what it did')
ok([x[1] for x in run_of(Q, 'opening starts')] == [['<T>/work', 1, t, 2, 'glass'] for t in (False, True)] and [x[1] for x in run_of(Q, 'follow')] == [['<T>/work', 0, 0, 5, 1], ['<T>/work', 1, 5, 9, 1]], 'the jobs of the openings and of the tracks')
ok(run_of(Q, 'post') and [x[1].get('progress') for x in run_of(Q, 'post') if 'progress' in x[1]] == [x[1].get('progress') for x in run_of(N_, 'post') if 'progress' in x[1]], 'the page hears the same steps')
ok(any('match-1.json' in f and 'opening starts' not in n for n, f in COMMITS), f'the match file is on the volume before another machine makes an opening from it: {COMMITS}')
mt = files['match-1.json']; ok(set(mt['names'].values()) == {''} and mt['team'] == {} and mt['roster'] == {'names': {str(k): f'N{k}' for k in range(4)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}} and mt['title_a'] == 'N0 & N1' and mt['pair_b'] == 'N2 & N3', f'the match file of a match in which nobody is known: {mt}')
ok(files['clips.json']['clips'][1] == {'a': 5, 'b': 9, 'match': 1, 'near': [], 'far_named': False, 'names_sure': False, 'no_name': [0, 1, 2, 3], 'people': False} and files['portraits.json'] == {} and files['request.json']['reel'] == 'fast', f"the clips: {files['clips.json']}")
two = {'matches': [{'code': f'M{m}', 'title_a': 'X', 'players': [{'id': f'p{m}{k}', 'name': f'N{m}{k}', 'team': k // 2} for k in range(4)]} for m in (1, 2)]}
_, _, _, files = full_run(reel='fast', **two); c = files['clips.json']['clips'][0]; ok(c['match_sure'] is False and c['no_name'] == list(range(8)) and [files[f'match-{m}.json']['roster'] for m in (1, 2)] == [{'names': {str(k): f'N{m}{k}' for k in range(4)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}} for m in (1, 2)] and files['match-2.json']['pair_b'] == 'N22 & N23' and files['match-2.json']['title_a'] == 'X' and set(files) >= {'ident-m1.json', 'ident-m2.json'}, f'two matches: each has its own four players, and nobody knows which match a clip is of: {c}')
same = {'matches': [{'code': f'M{m}', 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': t} for k, t in enumerate(T)]} for m, T in ((1, (0, 0, 1, 1)), (2, (0, 1, 1, 0)))]}; _, _, _, files = full_run(reel='fast', **same)
ok([files[f'match-{m}.json']['roster']['team'] for m in (1, 2)] == [{'0': 0, '1': 0, '2': 1, '3': 1}, {'0': 0, '1': 1, '2': 1, '3': 0}] and files['match-2.json']['pair_a'] == 'N0 & N3', 'the same four in other pairs')
ok(names_of(full_run(reel='full')[0]) == names_of(N_), 'only "fast" is the fast reel')
with tempfile.TemporaryDirectory() as td:
    json.dump({'points': []}, open(f'{td}/score-engine.json', 'w')); ok('score-engine.json' in full_run(score_dir=td)[3] and 'score-engine.json' not in full_run(reel='fast', score_dir=td)[3], 'a fast reel takes no score from the store')
real_score = fastreel.apply_whole_film_score; fastreel.apply_whole_film_score = lambda M, req, include_numbers=False: {'shown': True, 'why': 'ok'}
ok(full_run(files={'score-sets.json': {}})[2]['score']['shown'] is True and 'score-sets.json' not in full_run(files={'score-sets.json': {}}, reel='fast')[3], 'the score files of a normal run are out of sight for a fast reel'); fastreel.apply_whole_film_score = real_score
# a folder with the score files of an earlier run gives the same fast reel as a fresh one: every step, every file, what the app hears
SURE = {'score-engine.json': {'ok': True, 'pairs': ['A', 'B'], 'final': '6-4 6-3', 'points': [{'serve_t': 1.0, 'dead_t': 4.5, 'won': 0, 'confidence': 1.0, 'set': 0, 'before': {'sets': [0, 0], 'games': [0, 0]}}]},
        'score-sets.json': {'verdict': 'agrees with the final score', 'pairs': ['A', 'B'], 'points': []}, 'option2c-plan.json': {'camera_calls': []}, 'option2c-final.json': {'camera_calls': []}}
typed = {'matches': [{'code': 'M1', 'score': '6-4 6-3', 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]}]}
fresh = full_run(reel='fast', **typed); ok(fresh[2]['score']['why'] == 'no_winners' == [x[1] for x in run_of(fresh[0], 'post') if 'token' in x[1]][0]['noScore'], f"the match has a score, and nobody knows the winners: {fresh[2]['score']}")
for doc in ({k: SURE[k]} for k in SURE): ok(full_run(files=doc, reel='fast', **typed) == fresh, f'{list(doc)} of an earlier run in the folder')
ok(full_run(files=SURE, reel='fast', **typed) == fresh and 'card' not in fresh[3]['points.json'] and not any('engine' in str(k) or k in ('serve_source', 'won', 'won_confidence') for p in fresh[3]['points.json']['points'] for k in p), f"all of them: {fresh[3]['points.json']}")
with tempfile.TemporaryDirectory() as td:
    here = lambda d='': {f: open(f'{td}{d}/{f}').read() for f in SURE if os.path.exists(f'{td}{d}/{f}')}
    ok(fastreel.score_files_aside(td, True) == [] and os.listdir(td) == [], 'nothing there: nothing made')
    for f in SURE: open(f'{td}/{f}', 'w').write('1')
    ok(set(fastreel.score_files_aside(td, True)) == set(SURE) and here() == {} and len(here('/score-aside')) == 4 and fastreel.score_files_aside(td, True) == [], 'aside, once'); open(f'{td}/score-sets.json', 'w').write('2')
    ok(fastreel.score_files_aside(td, False) == [] and here() == {'score-sets.json': '2'} and here('/score-aside') == {}, f'a newer set of one file in match/: it wins, and the older set goes away whole: {here()} {here("/score-aside")}')
    os.remove(f'{td}/score-sets.json'); [open(f'{td}/{f}', 'w').write('1') for f in SURE]; fastreel.score_files_aside(td, True); ok(set(fastreel.score_files_aside(td, False)) == set(SURE) and here() == {f: '1' for f in SURE} and here('/score-aside') == {}, f'a normal run has them all back: {here()}')
    fastreel.score_files_aside(td, True); open(f'{td}/score-engine.json', 'w').write('2'); ok(fastreel.score_files_aside(td, True) == ['score-engine.json'] and here() == {} and here('/score-aside') == {'score-engine.json': '2'}, f'a newer set before the next fast reel: only that set waits: {here("/score-aside")}')
    ok(fastreel.score_files_aside(td, False) == ['score-engine.json'] and here() == {'score-engine.json': '2'} == {**here(), **here('/score-aside')}, f'and only that one comes back: {here()}')

with tempfile.TemporaryDirectory() as td:
    r = {'reel': 'fast', 'matches': two['matches'][:1]}; fastreel.nobody_known(r, td); names = sorted(os.listdir(td)); [os.utime(f'{td}/{x}', (1, 1)) for x in names]; fastreel.nobody_known(r, td)
    ok([x for x in names if os.path.getmtime(f'{td}/{x}') != 1] == [] and sorted(os.listdir(td)) == names, 'the same files are not written again: the tracks of an earlier start stay good')
    json.dump({'clips': []}, open(f'{td}/clips.json', 'w')); ok(not fastreel.who_cache_valid(td, r) and 'ident-m1.json' in names, 'a normal run in this folder asks who.py')
    I = json.load(open(f'{td}/ident-m1.json')); import pickle; K = pickle.load(open(f'{td}/ident-m1-model.pkl', 'rb')); ok(I['sure'] == [True] and I['near_pair'] == [0] and I['sightings'] == [] and I['far_clips'] == [] and K['models'] == {} and I['pairs'] == [list(p) for p in K['pairs']], f'track.py: no model, so no name: {I}')
    ok('played' not in json.load(open(f'{td}/match-1.json')) and json.load(open(f'{td}/match-1.json'))['venue'] == '', 'no date and no venue in the request: none in the match'); os.makedirs(f'{td}/2'); fastreel.nobody_known(dict(r, venue='Court House', date='2030-01-05T19:00'), f'{td}/2'); q = json.load(open(f'{td}/2/match-1.json')); ok((q['venue'], q['played'], q['date']) == ('Court House', '2030-01-05T19:00', ''), f'the place and the time of the match go to the opening: {q}')
    r['matches'][0]['title_a'] = 'New'; fastreel.nobody_known(r, td); ok(os.path.getmtime(f'{td}/match-1.json') != 1 and os.path.getmtime(f'{td}/ident-m1.json') == 1, 'a new title: only the match file is new')
    # the match file of nobody known: no name, no team, the roster whole; the step imports no who.py, so it runs where numpy and cv2 are not (the test of CI is such a place)
    D = json.load(open(f'{td}/match-1.json')); ok(set(D['names'].values()) == {''} and len(D['names']) == 4 and D['team'] == {} and sorted(D['roster']['names'].values()) == sorted(p['name'] for p in r['matches'][0]['players']) and len(D['roster']['team']) == 4, f'nobody is named and the roster is whole: {D}')
    src = open(os.path.join(os.path.dirname(os.path.abspath(fastreel.__file__)), 'fastreel.py')).read(); body = src[src.index('def nobody_known('):src.index('def nobody_in_clips(')]; ok('import who' not in body and 'who.' not in body.replace('who.json', '').replace('who.py', '').replace('who.match_file(mt, [], [])', ''), 'the step of a fast reel needs no who.py')
    try:
        import numpy, cv2; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(fastreel.__file__)))); import who as who_; ok(who_.match_file({**{k: v for k, v in D.items() if k != 'roster'}, **D['roster']}, [], []) == D, 'the same file as who.match_file gives when nobody is named')
    except ImportError: pass
    # the openings that a run still needs
    open(f'{td}/match-2.json', 'w').close(); os.utime(f'{td}/match-1.json', (5, 5)); of = lambda clips=(): fastreel.openings_to_make(td, 2, [{'match': m} for m in clips], False)
    ok(of() == [1] and of((2,)) == [1, 2], 'the first match always, another one when a clip is of it')
    for k in ('wide', 'tall'): open(f'{td}/versus-m1-{k}.mp4', 'w').close(); os.utime(f'{td}/versus-m1-{k}.mp4', (5, 5)); ok(of((2,)) == ([1, 2] if k == 'wide' else [2]), 'both files are there: not again')
    os.utime(f'{td}/versus-m1-tall.mp4', (4, 4)); ok(of() == [1], 'older than the match file: again')


def one_step(name, job, files):
    """A step of the job with its commands written down: the commands and their environments."""
    seen = []
    with tempfile.TemporaryDirectory() as td:
        [(os.makedirs(f'{td}/match/{k}'), open(f'{td}/match/{k}/list.txt', 'w').close()) for k in ('reel', 'reel-tall')]
        for n, doc in files.items(): (json.dump(doc, open(f'{td}/match/{n}', 'w')) if n.endswith('.json') else open(f'{td}/match/{n}', 'w').write(doc))
        keep = {k: getattr(fastreel, k) for k in ('sh', 'home', 'vol', 'duration')}; new = {'sh': lambda c, env=None, check=True: (seen.append((c, env)), (1.0, ''))[1], 'home': lambda W: {}, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None), 'duration': lambda f: 1.0}
        for k, v in new.items(): setattr(fastreel, k, v)
        mv = os.replace; os.replace = lambda a, b: None
        try: getattr(fastreel, name)((td, *job))
        finally:
            os.replace = mv
            for k, v in keep.items(): setattr(fastreel, k, v)
    return seen


face = {'0': [{'f': '000002.jpg'}]}
ok([c[0] for c, _ in one_step('opening', (1, False, 2, 'glass'), {'portraits.json': {}, 'request.json': {'look': False}})] == ['python', 'cp'], 'an opening with no face needs no stills')
s = one_step('opening', (1, False, 2, 'glass'), {'portraits.json': face, 'kf_times.txt': '0.0\n0.333\n', 'request.json': {'look': False}}); ok(s[0][0][0] == 'ffmpeg' and '0.333' in s[0][0], f'an opening with a face reads its picture at its time: {s[0]}')
for how, want in (({}, 'score-sets.json'), ({'reel': 'fast'}, '-')):
    s = one_step('finish_layout', (False, 'none', False, 1), {'score-sets.json': {}, 'request.json': how}); c = next(c for c, _ in s if 'scorebox.py' in str(c)); ok(os.path.basename(c[5]) == want, f'the score box, {how}: {c}')

# the cut of a whole film in pieces: its graph is the one of film_clips.py, also for a film that is not HDR
def piece_graph(info):
    seen = []; new = {'sh': lambda c, env=None, check=True: (seen.append(c), (1.0, ''))[1], 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None), 'few_threads': lambda n: None}
    keep = {k: getattr(fastreel, k) for k in new}; [setattr(fastreel, k, v) for k, v in new.items()]
    try: fastreel.clean_part(('film.mov', 0, 60, [], dict({'w': 3840, 'h': 2160, 'rate': '60/1', 'fps': 60.0}, **info), 'a.mp4', 'b.mp4'))
    finally: [setattr(fastreel, k, v) for k, v in keep.items()]
    return seen[0][seen[0].index('-filter_complex') + 1]
for info_ in ({'trc': ''}, {'trc': '', 'w': 5120, 'h': 2880}, {'trc': 'bt709', 'pix': 'yuv420p10le'}, {'trc': 'arib-std-b67', 'pix': 'yuv420p10le'}):
    g_ = piece_graph(info_); look_, split_, to_ = film_clips.clean_graph(dict({'w': 3840}, **info_), 3840)
    ok(f"/TB,{look_},{split_};[b]scale=1920:-2:flags=lanczos{to_}," in g_ and bool(to_) == (info_['trc'] != 'arib-std-b67') and g_.count(film_clips.TO709) == 2 * bool(to_), f'the colours of a piece: {info_} {g_}')

# The parts as they go out (25 December 2026): render.py draws the corner and the 1080p picture, and the finish only joins.
import re as _re
_hl = os.path.dirname(os.path.dirname(os.path.abspath(fastreel.__file__))); _box, _draw = open(f'{_hl}/scorebox.py').read(), open(f'{_hl}/render.py').read()
ok(f"TAG = '{fastreel.DRAWN}'" in _box and 'comment={scorebox.TAG}' in _draw, 'the job looks for the comment that render.py writes')
_last = _re.search(r'FINAL_X264 = (\[.*?\])', _draw, _re.S)[1]
ok(all(x in eval(_last) for x in fastreel.C709) and eval(_last)[eval(_last).index('-pix_fmt') + 1] == 'yuv420p', 'a final part has the colours of the reel')


PART = []      # the answer of the last render_part of `finishing`
def finishing(tall, tags, scale=1.5, request=None, sets=False, music='none', crowd=False, logs=None, look=False, joins=()):
    """render_part and finish_layout with stand-ins for the programs. joins: the parts that the join draws. tags: the comment of each part, None for a file that cannot be read. -> (the environment that render.py got, [(program, command, environment)] of the finish)"""
    with tempfile.TemporaryDirectory() as W:
        M = f'{W}/match'; work = f"{M}/{'reel-tall' if tall else 'reel'}"; os.makedirs(work); json.dump(request or {}, open(f'{M}/request.json', 'w'))
        if sets: open(f'{M}/score-sets.json', 'w').write('{}')
        if look: open(f'{work}/look.json', 'w').write('{"grid": {"file": "a.mp3", "bpm": 120, "drop": 4}}')
        parts = [f'{work}/{i:02d}-point{i}.mp4' for i in range(len(tags))]; [open(p, 'w').close() for p in parts]; open(f'{work}/list.txt', 'w').write(''.join(f"file '{p}'\n" for p in parts))
        cmds = []; name = lambda c: os.path.basename(c[1]) if c[0] == 'python' else c[0]
        def sh(cmd, env=None, check=True):
            cmds.append((next((os.path.basename(x) for x in cmd if x.endswith('.py')), cmd[0]), list(cmd), dict(env or {})))
            for x in joins if cmds[-1][0] == 'reel_points.py' else (): open(f'{work}/{x}', 'w').write('soft'); os.utime(f'{work}/{x}', (9e8, 9e8))
            return 0.0, (logs or {}).get(cmds[-1][0], '')
        wide = lambda cmd: '2880,' * any('stream=width' in x for x in cmd)
        run = lambda cmd, **k: types.SimpleNamespace(stdout=(wide(cmd) + tags[parts.index(cmd[-1])] + '\n') if cmd[-1] in parts and tags[parts.index(cmd[-1])] is not None else '', stderr='', returncode=int(cmd[-1] in parts and tags[parts.index(cmd[-1])] is None))
        share = types.SimpleNamespace(body=lambda w: (7, True), key_args=lambda n: ['-force_key_frames', f'expr:eq(n,{n})'], cut=lambda *a: ('copied', 1.0))
        new = {'sh': sh, 'home': lambda W: {'HL_HOME': '/work'}, 'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: None), 'duration': lambda p: 1.0, 'sheet': lambda *a: None, 'look_check': lambda *a: {},
               'subprocess': types.SimpleNamespace(run=run)}
        keep = {k: getattr(fastreel, k) for k in new}; replace = os.replace; held = sys.modules.get('share'); path = list(sys.path)
        [setattr(fastreel, k, v) for k, v in new.items()]; sys.modules['share'] = share; os.replace = lambda a, b: None
        try: PART[:] = fastreel.render_part((W, f'{work}/00-point0.json', tall, scale)); drawn = cmds.pop(0)[2]; cmds.clear(); times = fastreel.finish_layout((W, tall, music, crowd, scale))[1]
        finally:
            [setattr(fastreel, k, v) for k, v in keep.items()]; os.replace = replace; sys.path[:] = path; sys.modules.pop('share')
            if held is not None: sys.modules['share'] = held
        short = lambda e: {k: v.replace(W, 'W') if isinstance(v, str) else v for k, v in e.items()}
        return short(drawn), [(a, [x.replace(W, 'W') for x in b], short(c)) for a, b, c in cmds], times


_done = fastreel.DRAWN; _want = dict(FINAL='W/match/points.json', FINAL_SCORE='-', MISSING='skip', MARK='1', CLOCK_START='', FILM='W/film.json', STRETCHES='W/match/stretches.json')
for _tall in (False, True):
    drawn, cmds, times = finishing(_tall, [_done, _done]); size = 'scale=1080:1920' if _tall else 'scale=1920:1080'
    ok({k: drawn.get(k) for k in _want} == _want and drawn['SCALE'] == '1.5' and ('TALL' in drawn) == _tall, f'the drawing step makes the part as it goes out: {drawn}')
    ok(drawn['SRMIX'] == cmds[0][2].get('SRMIX') == '0', 'no part asks for the upscale model, which no machine of the job has, also not a part that the join draws again')
    ok([c for c in cmds if 'libx264' in c[1]] == [] and all(c[1][c[1].index('-c:v') + 1] == 'copy' for c in cmds if c[0] == 'ffmpeg'), 'the finish encodes no picture')
    ok([c[0] for c in cmds][:3] == ['reel_points.py', 'ffmpeg', 'scorebox.py'] and {k: cmds[0][2].get(k) for k in _want} == _want, 'a part that the join has to draw again comes out as the others')
    ok([c for c in cmds if c[0] == 'scorebox.py'][0][2].get('MARK') == '1' and '1080p' in times and 'corner' in times, 'the steps keep their names in the report')
    for tags in ([_done, ''], ['', ''], []):      # an older part among them, only older parts, no part: the finish does its work as before
        last = [c for c in finishing(_tall, tags)[1] if c[0] == 'ffmpeg'][-1][1]
        ok(f'{size}:flags=lanczos{film_clips.TO709}' in last, f'and their pictures are made bt709 by the filter, not only by name: {last}')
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
    rows = [q for q in ast.parse(open(f).read()).body if getattr(q, 'name', None) in want or isinstance(q, ast.Assign) and getattr(q.targets[0], 'id', None) in want]; assert len(rows) == 4; exec(compile(ast.Module(rows, []), f, 'exec'), m.__dict__); m.can_draw = lambda s: ''.join(c for c in s if ord(c) < 0x2000).strip(); return m


WENT = []      # the ways out of the last `_open`
_REAL, _STAND = ('Nora', 'Emil', 'Tom', 'Ada'), ('Player 1', 'Player 2', 'Player 3', 'Player 4')
PROOF = {str(k): [1.0 + k % 2, 5.0, 12.0 if k < 2 else 22.0, 23.0 if k > 1 else 13.0] for k in range(4)}; CLIPS = [{'a': 0, 'b': 10, 'match': 1, 'near': [1]}, {'a': 10, 'b': 20, 'match': 1, 'near': [1, 0]}, {'a': 20, 'b': 30, 'match': 1, 'near': [2, 3]}]      # what portrait.py proves without names
def _open(broken=(), full=False, tall=False, on=True, grid=True, names=_REAL, title=None, words=None, cut=4, req=None, log='wrote', proof=None, clips=CLIPS, m=1, film=None, faces=False, png=b'\x89PNG\r\n\x1a\n....IEND\xaeB`\x82'):
    def sh(cmd, env, T):
        way = 'faces' if 'versus.py' in cmd[1] else ('players without names' if env.get('NAMES') == '0' else 'players') if 'fight_card.py' in cmd[1] else 'card without names' if env.get('NAMES') == '0' else 'card'
        if way in broken: raise RuntimeError(f'{way}: no font here can draw it')
        open(f'{T}/tmp/v.mp4', 'w').write(way); _J({'track_beat': float(env.get('BEAT') or 0)}, f'{T}/tmp/v.json') if env.get('BEAT') else None; return 1.0, log
    def f(M, W, said):
        _J({'names': {str(i): names[i] for i in range(4)} if full else {}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, **({'title_a': title, 'title_b': title} if title else {})}, f'{M}/match-1.json'); _J({str(i): [{'f': 'x', 'hi': 'x', **({'cut': {'file': 'c.png'}} if i < cut else {})}] for i in range(4)} if full else {}, f'{M}/portraits.json'); os.remove(f'{M}/portraits.json') if faces is None else faces is False or open(f'{M}/portraits.json', 'w').write(faces); open(f'{M}/kf_times.txt', 'w').write('0\n'); _J({**(req or {}), **({} if on else {'look': False})}, f'{M}/request.json')
        if png is not None: open(f'{M}/c.png', 'wb').write(png)
        if grid: _J({'beat': 0.5, 'file': 'a.mp3'}, f'{M}/look-music.json')
        if proof: _J(proof, f'{M}/portraits-sure.json'); _J({'clips': clips}, f'{M}/clips.json'); film is None or _J(film, f'{M}/portraits-film.json')
        if m != 1: shutil.copy(f'{M}/match-1.json', f'{M}/match-{m}.json')
        v = f"{M}/versus-m{m}-{'tall' if tall else 'wide'}"; open(v + '.mp4', 'w').write('old'); _J({'old': 1}, v + '.json')
        if 'copy' in broken:          # the disk is full: a copy leaves the half of a file
            was = fastreel.sh
            def half(cmd, **k):
                if cmd[0] == 'cp': open(cmd[2], 'w').write('half'); raise RuntimeError('no space left')
                return was(cmd, **k)
            fastreel.sh = half
        r = fastreel.opening((W, m, tall, 1.5, 'glass')); WENT[:] = r[-2]; return r[-1], open(v + '.mp4').read() if os.path.exists(v + '.mp4') else None, _R(v + '.json') if os.path.exists(v + '.json') else None, [c for c in said if c[0].endswith('.py')]
    return look_job(f, sh, fight_open=words or _words())


for _full, _first in ((False, 'card'), (True, 'players')):
    ok(_open(full=_full)[:3] == (_first, _first, {'track_beat': 0.5}), f'the opening of a match with names and faces: {_full}'); ok(_open(('players', 'card'), _full)[:3] == ('card without names', 'card without names', {'track_beat': 0.5}), 'it fails: the card without names')
    r = _open((_first, 'card', 'card without names'), _full); ok(r[:3] == ('none', None, None) and len(r[3]) == 2 + _full, f'that fails too: no opening, no old file in its place, and no error: {r}')
r = _open(('players',), True); ok(r[:3] == ('card', 'card', {'track_beat': 0.5}) and [c[0] for c in r[3]] == ['fight_card.py', 'fight_open.py'] and r[3][1][2].get('NAMES') != '0', f'the portraits fail: the card with the names, and the result says so: {r}')
ok([(x['step'], x['used']) for x in WENT] == [('opening', 'card')] and WENT[0]['why'] == 'match 1, wide, players: RuntimeError: players: no font here can draw it', f'and it is a way out, with its reason: {WENT}')
_open(('players', 'card', 'card without names'), True, tall=True); ok([x['used'] for x in WENT] == ['card', 'card without names', 'no opening, in both layouts'] and all('match 1, tall' in x['why'] for x in WENT), f'each one that fails is there: {WENT}')
_open(full=True); ok(WENT == [], 'nothing failed: no way out')
for _names, _n in ((('Nora', '', 'Tom', 'Ada'), 3), (_STAND, 0), (('Nora', 'Emil', '', ''), 2)):
    _open(full=True, names=_names); ok([(x['step'], x['used'], x['why']) for x in WENT] == [('players', 'the plain card, without the players', f'match 1: {_n} of 4 names are sure: the request has no real name for each of the four, or not two pairs. No portraits: nobody proved the portraits in the clips: FileNotFoundError')], f'fewer than four sure names: the plain card is in the list: {WENT}')
PLAYERS_ = list(WENT); _open(full=False); ok([x['step'] for x in WENT] == ['players'] and '0 of 4' in WENT[0]['why'], f'{WENT}')
ok(fastreel.names_why({'ask': [1, 3], 'tracks': [{'track': 0, 'confidence': 0.99}, {'track': 1, 'confidence': 0.614}, {'track': 3}]}) == 'who.py is not sure of person 1 (0.61), person 3', 'why, and no name of a player in it')
for how_, stops_ in (({}, False), ({'strict': True}, False), ({'need_names': True}, False), ({'strict': True, 'need_names': 'yes'}, False), ({'strict': True, 'need_names': True}, True)):
    go_ = lambda: ways({'openings': OPEN_(**{'1': PLAYERS_})}, who={'ask': []}, **how_)
    ok((stops(go_).startswith('strict: the step "players" failed: match 1: 2 of 4') if stops_ else go_() == [('players', PLAYERS_[0]['why'])]), f'the plain card is in the list, and strict stops only with "need_names": {how_}')
_seen = []; ok(stops(lambda: ways({'openings': lambda *a: _seen.append(1)}, strict=True, need_names=True)).startswith('strict: the step "players" failed: who.py is not sure of person 0, person 1') and not _seen, 'and it stops when who.py is done, before an opening is drawn')
_open(full=True, cut=0); ok([(x['step'], x['used']) for x in WENT] == [('opening', 'the card with the names')], f'four names and no portrait at all: a way out: {WENT}'); _open(full=True, words=types.ModuleType('fight_open')); ok('cannot be judged' in WENT[0]['why'], f'{WENT}')
# the owner, 26 December 2026: not all four names are sure, and four portraits and both pairs are: the portraits in their pairs, without a name
for _names in (('Nora', '', 'Tom', 'Ada'), _STAND, ('', '', '', '')):
    for _tall in (False, True):
        r = _open(full=True, names=_names, proof=PROOF, tall=_tall); ok(r[:3] == ('players without names', 'players without names', {'track_beat': 0.5}) and [c[0] for c in r[3]] == ['fight_card.py'], f'four sure portraits: the opening with them: {_names} {r}')
        _e = r[3][0][2]; ok(_e['NAMES'] == '0' and _e['PAIRS'] == '0 1|2 3' and _e['BEAT'] == '0.5' and (_e.get('TALL') == '1') == _tall and _e['VOICES'] and r[3][0][1][3].endswith('portraits.json'), f'without names, in the pairs of the play: {_e}')
        ok([(x['step'], x['used']) for x in WENT] == [('players', 'portraits without names')] and WENT[0]['why'] == f'match 1: {sum(1 for x in _names if x and x not in _STAND)} of 4 names are sure: the request has no real name for each of the four, or not two pairs. Portraits: player 0, 1, 2, 3: proven moments in two or more clips', f'and the list says it, with the proof of each player: {WENT}')
ok('NAMES' not in _open(full=True, proof=PROOF)[3][0][2] and 'PAIRS' not in _open(full=True, proof=PROOF)[3][0][2] and WENT == [], 'four sure names: the names, as before, and no way out')
_swap = [dict(c, near=n) for c, n in zip(CLIPS, ([], [0, 2], [1, 3]))]; ok(_open(full=True, names=_STAND, proof={'0': [1, 12], '2': [2, 14], '1': [3, 22], '3': [4, 24]}, clips=_swap)[3][0][2]['PAIRS'] == '0 2|1 3', 'planted: the request has 0 and 1 in one team, the play has 0 with 2: the play is right')
for _what, _k, _no in (('three cut-outs', dict(cut=3, proof=PROOF), 'no portrait is cut out of player 3'), ('no cut-out', dict(cut=0, proof=PROOF), 'no portrait is cut out of player 0, 1, 2, 3'), ('three proven faces', dict(proof={**PROOF, '2': []}), '3 of 4 players have a face that is surely their own: not player 2'),
                       ('pairs that nobody saw', dict(proof=PROOF, clips=CLIPS[:2]), 'the pairs are not sure: no clip has a proven face of both player 2 and player 3'), ('all clips are of the second match', dict(proof=PROOF, clips=[dict(c, match=2) for c in CLIPS], req={'matches': [{}, {}]}), 'the request has 2 matches, and without names nobody knows which clip is of which'),
                       ('two moments of one clip', dict(proof={**PROOF, '3': [22.0, 23.0]}), 'player 3 has proven moments in one clip alone, and the search in the film gave no proof'), ('two of the four are one person', dict(proof=PROOF, film={'span': [0, 900], 'players': {}, 'one': ['0', '2']}), 'the players 0, 2 look like one person'),
                       ('two matches in the film', dict(proof=PROOF, clips=[*CLIPS, {'a': 30, 'b': 40, 'match': 2, 'near': [0, 1]}]), 'the pairs are not sure: the film has more than one match'),
                       ('the picture of a cut-out is not there', dict(proof=PROOF, png=None), 'no portrait is cut out of player 0, 1, 2, 3'), ('the picture is cut off', dict(proof=PROOF, png=b'\x89PNG\r\n\x1a\n....'), 'no portrait is cut out of player 0, 1, 2, 3'), ('the file is another kind of picture', dict(proof=PROOF, png=b'GIF89a......IEND\xaeB`\x82'), 'no portrait is cut out of player 0, 1, 2, 3'), ('the picture is empty', dict(proof=PROOF, png=b''), 'no portrait is cut out of player 0, 1, 2, 3'),
                       ('the second match', dict(proof=PROOF, m=2), 'only the first match has portraits'), ('a proof that nobody can read', dict(proof=[1]), 'nobody proved the portraits in the clips: AttributeError')):
    r = _open(full=True, names=('Nora', '', 'Tom', 'Ada'), **_k); ok(r[0] == 'card' and [c[0] for c in r[3]] == ['fight_open.py'] and [(x['step'], x['used']) for x in WENT] == [('players', 'the plain card, without the players')] and WENT[0]['why'].endswith(f'. No portraits: {_no}'), f'planted: {_what}: the plain card: {r[0]} {WENT}')
# a player with one proven moment in the clips needs the film (portraits-film.json, the first pass of the search)
ONE_, FILM_ = {**PROOF, '1': [13.0]}, {'span': [0.0, 900.0], 'players': {'1': {'moments': [60.0 * n for n in range(9)], 'outside': 0, 'shared': 0}}, 'one': []}
r = _open(full=True, names=_STAND, proof=ONE_, film=FILM_); ok(r[0] == 'players without names' and WENT[0]['why'].endswith('. Portraits: player 0, 2, 3: proven moments in two or more clips; player 1: proven moments in one clip and 9 moments of the film'), f'the film proves the player: the portraits, and the list says how: {r[0]} {WENT}')
for _what, _film_, _no in (('the search failed', None, 'the search in the film gave no proof'), ('seven moments', {**FILM_, 'players': {'1': {'moments': [60.0 * n for n in range(7)]}}}, "7 moments of the film are surely this player's, 8 are needed"), ('one break of the play', {**FILM_, 'players': {'1': {'moments': [599.5, 607.0, 615.0, 624.0, 633.0, 642.0, 651.0, 660.05]}}}, 'the 8 moments of the film are in 1 separate stretch, 3 are needed')):
    r = _open(full=True, names=_STAND, proof=ONE_, film=_film_); ok(r[0] == 'card' and [x['used'] for x in WENT] == ['the plain card, without the players'] and WENT[0]['why'].endswith(f'. No portraits: player 1 has proven moments in one clip alone, and {_no}'), f'planted: {_what}: the plain card, and the guard that failed: {r[0]} {WENT}')
ok(_open(full=True, names=_STAND, proof=ONE_, film=[1])[0] == 'card', 'planted: a proof of the film that nobody can read: the plain card')
# portraits.json that is missing, cut off, or something else (the review of 26 December 2026): never a crash, and the list says it
for _bad in (None, '{"0": [', '{"0":[null],"1":[{}],"2":[{}],"3":[{}]}', '[]', '5', '{"0": 5}', '{"0": null}', ''):
    for _names, _how, _step in ((_STAND, 'card', 'players'), (_REAL, 'card', 'opening')):
        r = _open(full=True, names=_names, proof=PROOF, faces=_bad); ok(r[0] == _how and [c[0] for c in r[3]] == ['fight_open.py'] and [x['step'] for x in WENT] == [_step] and 'portraits.json cannot be read: ' in WENT[0]['why'], f'planted: portraits.json is {_bad}: the plain card, and a line for it: {r[0]} {WENT}')
r = _open(('players without names',), full=True, names=_STAND, proof=PROOF); ok(r[0] == 'card' and [(x['step'], x['used']) for x in WENT] == [('players', 'the plain card, without the players'), ('opening', 'card')] and WENT[0]['why'].endswith('No portraits: the opening with them could not be drawn') and 'players without names: RuntimeError' in WENT[1]['why'], f'it cannot be drawn: the plain card, and both reasons: {WENT}')
r = _open(('players without names', 'card', 'card without names'), full=True, names=_STAND, proof=PROOF); ok(r[:3] == ('none', None, None) and WENT[0]['used'] == 'the plain card, without the players', f'nothing can be drawn: {r[:3]} {WENT}')
ok(_open(full=True, names=_STAND, proof=PROOF, req={'reel': 'fast'})[0] == 'card' and WENT == [], f'a fast reel asks nobody: the card, and no way out, as before: {WENT}')


def _says(wide, tall, rows=(), fast=False, **k):
    def f(M, W, said): [d is None or _J(d, f'{M}/versus-m1-{k}.json') for k, d in (('wide', wide), ('tall', tall))]; return fastreel.opening_says(M, fast, list(rows), **k)
    return look_job(f)


_ALL, _BARE, _CARD = {'kind': 'players', 'named': True}, {'kind': 'players', 'named': False}, {'kind': 'card', 'named': False}; _row = lambda used, why: W_O('players', used, why)
ok(_says(_ALL, _ALL) == {k: {'shown': True, 'why': 'the names are sure'} for k in ('names', 'portraits')}, 'four names: both are in it, and both are said')
ok(_says(_BARE, _BARE, [_row('portraits without names', 'match 1: 2 of 4 names are sure: x')]) == {'names': {'shown': False, 'why': 'match 1: 2 of 4 names are sure: x'}, 'portraits': {'shown': True, 'why': 'four sure portraits in two sure pairs'}}, 'portraits without names')
ok(_says(_BARE, _BARE, [_row('portraits without names', 'match 1: 2 of 4 names are sure: x. Portraits: player 0: y')] * 2) == {'names': {'shown': False, 'why': 'match 1: 2 of 4 names are sure: x'}, 'portraits': {'shown': True, 'why': 'four sure portraits in two sure pairs: player 0: y'}}, 'and what proved each player')
_no = _row('the plain card, without the players', 'match 1: 2 of 4 names are sure: x. No portraits: the pairs are not sure: y'); ok(_says(_CARD, _CARD, [_no, _no]) == {'names': {'shown': False, 'why': 'match 1: 2 of 4 names are sure: x'}, 'portraits': {'shown': False, 'why': 'the pairs are not sure: y'}}, 'the plain card: both reasons, apart')
ok(_says(_BARE, _CARD, [_row('portraits without names', 'n. Portraits: z'), _no])['portraits'] == {'shown': False, 'why': 'the pairs are not sure: y', 'wide': True, 'tall': False} and _says(_ALL, _CARD)['names'] == {'shown': False, 'why': 'the opening left no list of what is in it', 'wide': True, 'tall': False}, 'planted: one layout has them and the other has not: that is no yes')
_roster = dict(_CARD, named=True); ok(_says(_roster, _roster, [_no, _no]) == {'names': {'shown': True, 'why': 'the card has the names of the request; match 1: 2 of 4 names are sure: x'}, 'portraits': {'shown': False, 'why': 'the pairs are not sure: y'}}, 'planted: the plain card with the names of the request, and two of the four are not sure: both are said')
_two = _says(_BARE, _roster, [_row('portraits without names', 'match 1: 2 of 4 names are sure: x. Portraits: z'), _row('the plain card, without the players', 'match 1: 2 of 4 names are sure: x. No portraits: the opening with them could not be drawn')])
ok(_two == {'names': {'shown': False, 'why': 'match 1: 2 of 4 names are sure: x', 'wide': False, 'tall': True}, 'portraits': {'shown': False, 'why': 'the opening with them could not be drawn', 'wide': True, 'tall': False}}, f'planted: the wide opening has four portraits and the tall one has the card with the names: each layout is said: {_two}')
_old = W_O('opening of an earlier run', 'as it is in the folder', 'that run did not write how it was drawn'); _was = 'opening of an earlier run: that run did not write how it was drawn'
ok(_says(_CARD, _CARD, [_old], earlier=True) == {k: {'shown': False, 'why': _was, 'earlier_run': True} for k in ('names', 'portraits')} and _says(_ALL, _ALL, [_old], earlier=True) == {k: {'shown': True, 'why': _was, 'earlier_run': True} for k in ('names', 'portraits')} and _says(_BARE, _BARE, [_old], earlier=True)['portraits']['why'] == _was, 'planted: the opening of an earlier run is never told as the one of this run, and the reason is the right one')
ok(_says(dict(_CARD, named=True), dict(_CARD, named=True), [W_O('opening', 'the card with the names', 'no portrait is cut out')]) == {'names': {'shown': True, 'why': 'the names are sure'}, 'portraits': {'shown': False, 'why': 'no portrait is cut out'}}, 'the card with the names')
ok(_says(None, None) == {k: {'shown': False, 'why': 'the opening left no list of what is in it'} for k in ('names', 'portraits')} and _says([1], _ALL)['portraits']['shown'] is False, 'no opening, or a list that nobody can read: no yes')
ok(_says(_ALL, _ALL, fast=True) == {k: {'shown': False, 'why': 'fast_reel'} for k in ('names', 'portraits')}, 'a fast reel: its own reason, for both')
# four portraits, and no real name for each player: the card, which has the words for that
for _names, _title in ((_STAND, None), (_STAND, 'The girls'), (('Nora', 'Emil', 'Tom', 'Player'), None), (('Nora', 'Emil', 'Tom', 'Player'), 'The girls'), (('Nora', '?', 'Tom', 'Ada'), None), (('Nora', '', 'Tom', 'Ada'), None)):
    r = _open(full=True, names=_names, title=_title); ok(r[0] == 'card' and [c[0] for c in r[3]] == ['fight_open.py'], f'a word in the place of a name: no portraits: {_names} {_title} {r}')
ok(_open(full=True, title='The girls')[0] == 'players' and _open(full=True, title='Team A')[0] == 'players', 'real names, with a title or a word in its place: the portraits')
ok([_open(full=True, cut=k)[0] for k in (4, 3, 1, 0)] == ['players'] * 3 + ['card'], 'a player without a portrait gets a racket on the same card; with no portrait at all it is the card with the names')
ok(_open(full=True, names=('Nora \U0001F3BE', 'Emil', 'Tom', 'Ada'))[0] == 'players' and _open(full=True, names=('\U0001F3BE', 'Emil', 'Tom', 'Ada'))[0] == 'card', 'an emoji beside a name takes nothing away; a name of an emoji alone is none')
r = _open(('copy',), True); ok(r[:3] == ('none', None, None), f'planted: every copy breaks off: no opening, and no half of one in its place: {r}')
ok(_open(full=True, words=types.ModuleType('fight_open'))[0] == 'card', 'the names cannot be judged: the card, and the job goes on')
_c = _open(full=True)[3]; ok(len(_c) == 1 and _c[0][0] == 'fight_card.py' and _c[0][1][3].endswith('portraits.json') and _c[0][2]['BEAT'] == '0.5' and _c[0][2]['VOICES'] and 'TALL' not in _c[0][2], f'the opening with the players is on the beat of the track, and versus.py is not in it: {_c}')
ok(_open(full=True, tall=True)[3][0][2]['TALL'] == '1', 'the tall one is told so')
_c = _open(full=True, tall=True, on=False, grid=False); ok(_c[0] == 'faces' and _c[2] is None and 'BEAT' not in _c[3][0][2] and _c[3][0][2]['TALL'] == '1' and len(_c[3]) == 1, f'the look is off: versus.py alone, with its own sound, and no list of an earlier opening: {_c}')
ok(_open(full=False, on=False, grid=False)[3][0][0] == 'versus.py', 'and so for a match without faces')
ok(_open(full=True, on=False, grid=False, faces=json.dumps({'0': [{'no': 'why'}], '1': [{'f': 'x', 'hi': 'x'}]}))[0] == 'faces', 'planted: a player whose entry says why there is no portrait: no still is read for this player')
_c = _open(full=True, faces=json.dumps({**{k: [{'f': 'x', 'hi': 'x', 'cut': {'file': 'c.png'}}] for k in '012'}, '3': [{'no': 'why'}]})); ok(_c[0] == 'players', f'and the card with the players comes: that player has the racket: {_c[0]}')
try: _open(('faces',), True, on=False, grid=False); _stop = False
except RuntimeError: _stop = True
ok(_stop, 'the old path stops as it did')


def _pairs(M, W, said):
    fs = [f'{M}/versus-m{m}-{k}.{x}' for m in (1, 2) for k in ('wide', 'tall') for x in ('mp4', 'json')]; [open(f, 'w').close() for f in fs]
    r = fastreel.openings_as_pairs(M, [(1, False, 1.0, [], 'card'), (1, True, 1.0, [], 'none'), (2, False, 1.0, [], 'players'), (2, True, 1.0, [], 'players')])
    ok(r == {'1': 'no opening: it could not be drawn', '2': {'wide': 'players', 'tall': 'players'}} and [os.path.exists(f) for f in fs] == [False] * 4 + [True] * 4, f'one layout without its opening: none for both, and the result says it: {r}')
    said.clear(); fastreel.poster(M, W, 'wide', 'x', 'out.jpg'); ok('T/work/wide.mp4' in said[0][1], f'no opening: the poster comes from the reel: {said}'); said.clear(); open(f'{M}/versus-m1-tall.mp4', 'w').close(); fastreel.poster(M, W, 'tall', 'x', 'out.jpg'); ok('T/work/match/versus-m1-tall.mp4' in said[0][1], 'with an opening it comes from there')


look_job(_pairs)
def _fast_pairs(M, W, said):      # a fast reel starts its openings without the step "openings": the same rule for both layouts
    fs = [f'{M}/versus-m1-{k}.mp4' for k in ('wide', 'tall')]; [open(f, 'w').close() for f in fs]
    for how in ('none', 'card'):
        fastreel.opening = types.SimpleNamespace(spawn=lambda j: types.SimpleNamespace(get=lambda: [j[1], j[2], 1.0, [], how if j[2] else 'card']))
        r = fastreel.openings_of({'reel': 'fast'}, W, [1], 2).get(); ok(r['which'] == {'1': {'wide': 'card', 'tall': 'card'} if how == 'card' else 'no opening: it could not be drawn'} and [os.path.exists(f) for f in fs] == [how == 'card'] * 2, f'{r}'); [open(f, 'w').close() for f in fs]


look_job(_fast_pairs)


def _new(M, W, said):
    def put(f, t, d=None): _J(d or {}, f); os.utime(f, (t, t))
    v = [f'{M}/versus-m1-{k}' for k in ('wide', 'tall')]; new = lambda on=True: fastreel.opening_is_new(M, 1, on); put(f'{M}/match-1.json', 100); ok(not new(), 'no files: draw it')
    put(f'{M}/look-music.json', 100, {'beat': 0.5}); [(put(x + '.mp4', 200), put(x + '.json', 200, {'track_beat': 0.5})) for x in v]; ok(new(), 'both files are newer, on this beat: keep them')
    put(f'{M}/look-music.json', 300, {'beat': 0.5}); ok(not new(), 'a newer look-music.json: draw it again'); put(f'{M}/look-music.json', 100, {'beat': 0.48}); ok(not new(), 'another beat: draw it again'); put(f'{M}/look-music.json', 100, {'beat': 0.5})
    os.remove(v[1] + '.json'); ok(not new(), 'an opening without its list is of the plain reel'); os.remove(f'{M}/look-music.json'); ok(not new(False), 'the look is off now: the opening with a beat has no music, so draw the plain one'); os.remove(v[0] + '.json'); ok(new(False), 'a plain opening for a plain reel stays')
    put(f'{M}/match-1.json', 300); ok(not new(False), 'newer names: draw it again')


look_job(_new)


# the search for the portraits in the whole film, and the three hits before the opening: neither stops the job
def _film(whole=True, there=True, broken='', on=True, names=_REAL, plan=None, looks=False, log='', proof=None, film=None, left=None):
    def sh(cmd, env, T):
        if proof and 'portrait.py' in cmd[2]: ok(not os.path.exists(f'{T}/work/match/portraits-sure.json'), 'the proof of an earlier run is gone'); env.get('PORTRAIT_PROOF') and _J(proof, env['PORTRAIT_PROOF'])
        if 'portrait_search.py' in cmd[2]: ok(not os.path.exists(f'{T}/work/match/portraits-film.json'), 'the proof of the film of an earlier run is gone'); film and _J(film, env['PORTRAIT_FILM'])
        if broken and 'portrait_search.py' in cmd[2]: raise RuntimeError(broken)
        return 2.0, 'wrote\nportrait 0: the clips\nwhole film: 9 pictures\nother\n' + log * ('portrait_search.py' in cmd[2])
    def f(M, W, said):
        if plan: _J({'plan': plan}, f'{M}/film-plan.json')
        if looks: _J({}, f'{M}/point-looks.json')
        if proof: _J({'clips': CLIPS}, f'{M}/clips.json'); _J(PROOF, f'{M}/portraits-sure.json'); _J(FILM_, f'{M}/portraits-film.json')
        _J({'video': 'f.mov', 'whole': whole, **({} if on else {'look': False})}, f'{M}/request.json'); _J({'names': {str(i): x for i, x in enumerate(names)}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}, f'{M}/match-1.json')
        fastreel.paths = lambda r, T=os.path.dirname(os.path.dirname(M)): {'video': f'{T}/f.mov'}
        if there: open(f'{os.path.dirname(os.path.dirname(M))}/f.mov', 'w').close()
        fastreel.opening = types.SimpleNamespace(map=lambda jobs: [(j[1], j[2], 1.0, [], 'none') for j in jobs]); r = fastreel.openings(W, '1'); left is None or left.append(os.path.exists(f'{M}/portraits-film.json')); return r, [c for c in said if c[0].startswith('portrait')]
    return look_job(f, sh, fight_open=_words())


r, _c = _film(); ok([c[0] for c in _c] == ['portrait.py', 'portrait_search.py'] and _c[0][2]['PORTRAIT_FACES'].endswith('portraits-faces.json') and _c[1][1][6].endswith('f.mov') and os.path.basename(_c[1][1][7]) == os.path.basename(_c[0][2]['PORTRAIT_FACES']), f'the proven faces of the clips go to the search in the whole film: {_c}')
ok(r['portraits'] == 4.0 and r['log'][1:] == ['portrait 0: the clips', 'whole film: 9 pictures'], f'and its lines are in the result: {r}')
ok([len(_film(*a)[1][1][1]) for a in ((False, True), (True, False))] == [6, 6], 'a film that is not whole, or is not there: the portraits of the clips are cut out, and nothing is searched')
for _names in (('Nora', '', '', ''), ('Nora', 'Emil', 'Tom', ''), ('', '', '', ''), _STAND, ('Nora', 'Emil', 'Tom', '\U0001F3BE')): r, _c = _film(names=_names); ok([c[0] for c in _c] == ['portrait.py'] and 'not needed' in r['log'][-1], f'without four sure names no opening can show a face: nothing is searched: {_names} {r["log"]}')
for _names in (('Nora', 'Emil', 'Tom', ''), _STAND):
    r, _c = _film(names=_names, proof=PROOF); ok([c[0] for c in _c] == ['portrait.py', 'portrait_search.py'] and [c[2].get('PORTRAIT_NAMES') for c in _c] == ['0', '0'] and _c[0][2]['PORTRAIT_PROOF'].endswith('/match/portraits-sure.json') and r['went']['portraits'] == [], f'names that are not sure, four proven players and two pairs: the search runs, and neither program leans on a name: {_c}')
r, _c = _film(names=_STAND, proof=ONE_); ok([c[0] for c in _c] == ['portrait.py', 'portrait_search.py'] and _c[1][2]['PORTRAIT_FILM'].endswith('/match/portraits-film.json') and _c[1][2]['PORTRAIT_PROOF'] == _c[0][2]['PORTRAIT_PROOF'] and 1600 < int(_c[1][2]['SEARCH_LIMIT']) <= fastreel.PORTRAITS_BY == 1680 and 'PORTRAIT_FILM' not in _c[0][2], f'one player has one proven moment: the film can still prove them, so the search runs, with a limit of time: {_c}')
os.environ['REEL_SEARCH_LIMIT'] = '7200'; ok(all(7100 < int(x) <= 7200 for x in (_film(names=_STAND, proof=ONE_)[1][1][2]['SEARCH_LIMIT'], _film()[1][1][2]['SEARCH_LIMIT'])), 'the Mac gives more time, because it waits for the film; with four sure names too'); os.environ['REEL_SEARCH_LIMIT'] = '-5'; ok(_film()[1][1][2]['SEARCH_LIMIT'] == '1', 'planted: portrait.py took all of the time: the search ends itself at once'); del os.environ['REEL_SEARCH_LIMIT']
# one time for the whole opening: the portraits, one step that hangs (backstop: 30 s), and the drawing at its own limit fit into the hour of `openings`
_src = open(fastreel.__file__).read(); _limit = lambda name: int(__import__('re').search(r'timeout=(\d+)[^\n]*\ndef ' + name + r'\(', _src).group(1)); ok(fastreel.PORTRAITS_BY + 30 + _limit('opening') <= _limit('openings') - 60 and _limit('openings') == 3600, f"{fastreel.PORTRAITS_BY} + 30 + {_limit('opening')} in {_limit('openings')}")
# "strict" without "need_names": no portraits is the normal case of new players. Only a search that breaks off stops the run
_late = 'python portrait_search.py failed: x\nportrait search: out of time'; _say = lambda *a: '\nWAY OUT ' + json.dumps(dict(zip(('step', 'used', 'why'), a)))
for _what, _k, _steps in (('the search ran out of its time', dict(broken=_late), ['players']), ('no exact court', dict(log=_say('portrait candidates', 'the portraits of the clips alone', 'court-exact.json: FileNotFoundError')), ['portrait candidates']), ('no looks of the point finder', dict(plan='points'), ['players']), ('the film is not there', dict(there=False), ['players']),
                          ('a cut-out is missing', dict(log=_say('portrait candidates', 'no portrait of player 2', 'no picture of this player could be cut out')), ['portrait candidates']), ('the search broke off', dict(broken='no memory'), ['portraits']), ('the program that cuts broke off', dict(log=_say('portraits', 'no cut-out of any player', 'it stopped with -9')), ['portraits'])):
    _w = _film(names=_STAND, proof=PROOF, film=FILM_, **_k)[0]['went']['portraits']; ok([x['step'] for x in _w] == _steps, f'{_what}: {_w}')
    for _need, _stop in ((False, _steps == ['portraits']), (True, _steps != ['portrait candidates'])):
        _r = stops(lambda: fastreel.stop_if_strict({'strict': True, **({'need_names': True} if _need else {})}, _w)); ok(bool(_r) is _stop, f'planted: strict, need_names {_need}: {_what}: {_r}')
_w = _film(broken=_late)[0]['went']['portraits'][0]; ok((_w['step'], _w['used']) == ('portraits', 'the portraits of the clips alone') and 'portrait search: out of time' in _w['why'], f'with four sure names a search that ran out of its time is a fault, as any other that breaks off, and the list says what the opening shows: {_w}')
_left = []; _film(names=_STAND, proof=ONE_, film=FILM_, left=_left); r, _c = _film(names=_STAND, proof=ONE_, film=FILM_, broken='no memory', left=_left); ok(_left == [True, False] and r['went']['portraits'][0]['why'].startswith('the search stopped'), f'planted: the search stops after it wrote its proof: the proof goes away, and no card shows a face: {_left} {r}')
r, _c = _film(names=_STAND, proof={**PROOF, '1': []}); ok([c[0] for c in _c] == ['portrait.py'] and r['log'][-1].endswith('no portraits without names: 3 of 4 players have a face that is surely their own: not player 1'), f'planted: three proven players: nothing is searched, and the log says why: {r["log"]}')
_c = _film(proof=PROOF)[1]; ok([c[0] for c in _c] == ['portrait.py', 'portrait_search.py'] and not any(k in c[2] for c in _c for k in ('PORTRAIT_NAMES', 'PORTRAIT_PROOF', 'PORTRAIT_FILM')), f'four sure names: the commands are as they were: {_c}'); ok(_c[1][2].get('GALLERY') == fastreel.GALLERY and not any('GALLERY' in c[2] for n_ in (_STAND, ('Nora', 'Emil', 'Tom', '')) for c in _film(names=n_, proof=PROOF)[1]), 'the learned faces go to the search with four sure names, and to nothing without them'); ok('PORTRAIT_NAMES' not in _film(on=False, names=_STAND)[1][0][2], 'the look is off: as it was')
r, _c = _film(broken='no memory'); ok(r['log'][-1] == 'portrait search: stopped' and r['portraits'] == 2.0, f'the search stops: the job goes on: {r}'); ok([(x['step'], x['why']) for x in r['went']['portraits']] == [('portraits', 'the search stopped: RuntimeError: no memory')] and r['went']['1'] == [] and _film()[0]['went'] == {'portraits': [], '1': []}, f"and says it: {r['went']}"); ok([c[0] for c in _film(on=False)[1]] == ['portrait.py'], 'the look is off: no search')
# the answers that an earlier run paid for: only a run that asks the reader may take them
def _seed(**k):
    real, got = fastreel.seed_serve_cache_from_points, []; fastreel.seed_serve_cache_from_points = lambda *a: got.append(a)
    try: full_run(**k)
    finally: fastreel.seed_serve_cache_from_points = real
    return bool(got)


ok(not _seed() and not _seed(read_serves='yes') and _seed(read_serves=True), 'with the reader off the old answers are not looked up either')


def _shots(files, broken=False, kind='players'):
    def sh(cmd, env, T):
        if broken: raise RuntimeError('no picture')
        return 1.0, 'x\nSHOTS {"sure": 4}\nSHOTS wide three shots'
    def f(M, W, said): [_J({'kind': kind}, f'{M}/versus-m1-{k}') for k in files]; return fastreel.opening_hits(W), said
    return look_job(f, sh)


_all = ('wide.mp4', 'wide.json', 'tall.mp4', 'tall.json'); r, _c = _shots(_all); ok(r == ['{"sure": 4}', 'wide three shots'] and _c[0][0] == 'opening_shots.py' and [os.path.basename(x) for x in _c[0][1][3:]] == ['versus-m1-wide.mp4', 'versus-m1-tall.mp4'], f'the shots go before both openings, from one choice: {r} {_c}')
ok(all(isinstance(_shots([x for x in _all if x != k])[0], str) and not _shots([x for x in _all if x != k])[1] for k in _all), 'an opening or its list is missing: no shots, no error'); ok(_shots(_all, True)[0].startswith('no shots: RuntimeError'), 'it stops: the opening starts with its title')
ok(_shots(_all, kind='card') == ('no opening with the players: no shots', []) == _shots(_all, kind=None), 'planted: the card with the names is the one of before: no shot goes before it')


# the check of the finished reel: "failed" has the house checks too, and only a broken film stops the job
PLAY = {'asked': True, 'verdict': 'pass', 'heard_not_judged': 9, 'longest_unknown': {'clip': 'c4', 'longest_s': 3.44, 'at_s': 4.44}}


def _people(threads, many=None):
    """The step "players" up to the detectors, with stand-ins: the thread numbers that each of the detectors gets."""
    got = []
    class Popen:
        def __init__(self, cmd, env=None, **k): got.append(env); open(cmd[-1], 'w').close()
        def wait(self): return 0
    def f(M, W, said):
        for n in range(8): open(f'{M}/kf/{n:06d}.jpg', 'w').close()
        _J({}, f'{M}/who.json'); fastreel.home = lambda W: dict({k: str(threads) for k in fastreel.THREADS} if threads else {}, HL_HOME='/work'); fastreel.subprocess = types.SimpleNamespace(Popen=Popen, DEVNULL=-3); fastreel.few_threads = lambda n: None; fastreel.players(W, {}, ''); return said
    keep = os.environ.pop('PEOPLE_PROCS', None)
    if many: os.environ['PEOPLE_PROCS'] = str(many)
    try: said = look_job(f)
    finally:
        os.environ.pop('PEOPLE_PROCS', None)
        if keep: os.environ['PEOPLE_PROCS'] = keep
    return got, said


_g, _s = _people(16); ok(len(_g) == 4 and all(e[k] == '4' for e in _g for k in fastreel.THREADS) and sum(int(e['OMP_NUM_THREADS']) for e in _g) == 16, f'four detectors beside each other have the 16 cores of the step together, not 16 each: {_g}')
ok([c[2]['OMP_NUM_THREADS'] for c in _s if c[0] in ('cands.py', 'feat.py')] == ['16', '16'], f'a program that runs alone keeps them all: {_s}')
ok({e['OMP_NUM_THREADS'] for e in _people(5, 2)[0]} == {'2'} and {e['OMP_NUM_THREADS'] for e in _people(2, 4)[0]} == {'1'} and _people(None)[0] == [{'HL_HOME': '/work'}] * 4, 'another number of detectors, fewer cores than detectors, and no number at all')


def _check(first, house):
    LC = types.SimpleNamespace(check=lambda *a: {'checks': dict(first), 'failed': [k for k, v in first.items() if v.startswith('fail')], 'broken': first['broken'].startswith('fail')}, house=lambda W, k, more=None: (more.update(play=dict(PLAY)) if more is not None else None, dict(house))[1],
                               failed=lambda c: [k for k, v in c.items() if v.startswith('fail')], not_judged=lambda c: [k for k, v in c.items() if v.startswith('not judged')])
    return look_job(lambda M, W, said: fastreel.look_check(W, 'tall', 'x.mp4'), look_checks=LC)


ok(_check({'broken': 'pass', 'loudness': 'fail: -18'}, {'qa_play': 'fail: c0', 'qa_ending': 'pass'})['failed'] == ['loudness', 'qa_play'], 'a failed house check is in the list')
ok(_check({'broken': 'pass', 'loudness': 'not judged: no report'}, {})['failed'] == [], 'what is not judged is no failure, and the job goes on')
# ... and reel.json has, for each layout, what a pass does not say: the names that nobody could judge, and the numbers of the play
_r = _check({'broken': 'pass', 'loudness': 'not judged: no report'}, {'qa_play': 'pass'}); ok(_r['not_judged'] == ['loudness'] and _r['play'] == PLAY, f'what is hidden behind the words: {_r}')
_j = fastreel.checks_of([('wide', {'checks': {'checks': {'broken': 'pass'}, 'failed': [], 'not_judged': [], 'play': {'asked': False}}}, 9.0), ('tall', {'checks': _r}, 9.0)])
ok(_j == {'checks': {'wide': {'broken': 'pass'}, 'tall': _r['checks']}, 'not_judged': {'wide': [], 'tall': ['loudness']}, 'play': {'wide': {'asked': False}, 'tall': PLAY}}, f'both layouts: {_j}')
ok(fastreel.checks_of([('wide', {}, 9.0), ('tall', {}, 9.0)]) == {} and '**judged,' in open(fastreel.__file__).read().split("reel.json.tmp', 'w')")[1][:1500], 'the plain reel has no checks; the file of the reel gets them')
try: _check({'broken': 'fail: it cannot be decoded'}, {}); _stop = False
except RuntimeError as e: _stop = 'cannot be decoded' in str(e)
ok(_stop, 'a broken film stops the job')
# ---- the ways out that the programs of the engine say (ways_out.py) or that a step sees itself: each one happens here in its step, and is then in reel.json
import contextlib, io, ways_out
def line(*row):
    """What ways_out.say writes."""
    with contextlib.redirect_stdout(io.StringIO()) as f: ways_out.say(*row)
    return f.getvalue()


def part(*rows): finishing(True, [_done], logs={'render.py': 'source: x\n' + ''.join(line(*r) for r in rows) + 'wrote\n'}); return list(PART[2:])
def in_part(rows): return {'render_part': lambda j: (os.path.basename(j[1]), 1.0, *(rows if j[2] and 'point0' in j[1] else []))}
def ended(tall=False, **k): return finishing(tall, [_done] * 2, request=k.pop('request', {'film_start': '2026-12-03T09:32:56+07:00'}), **k)[2]
def ending(tall=False, **k): return ended(tall, **k).get('ways_out', [])
def at_end(rows): return {'finish_layout': lambda j: (j[1], {'ways_out': rows}, 9.0)}


ok(ways_out.MARK == fastreel.SAID and fastreel.told('a\n' + line('ball', 'x', 'y\nz') * 2 + 'colours: x') == [W_O('ball', 'x', 'y z')], 'the job reads the lines that the programs write, each one once')
ok([x['why'] for x in fastreel.told(line('ball', 'x', "No such file: '/Users/some one/work/ball/c0.npz'") + line('ball', 'x', 'no /home/someone/work/c1.json, 3/4 of http://a/b/c'))] == ["No such file: 'c0.npz'", 'no c1.json, 3/4 of http://a/b/c'], 'a path in the list has only its last name: a folder can carry the name of a person')
for text_, want_ in (('cannot open /Users/some one/work/c0.npz', 'cannot open c0.npz'), ('no "/Users/a\'b/work/c0.npz"', 'no "c0.npz"'), ("/Users/a'b c/work/c0.npz: x", 'c0.npz: x'), ("can't read '/x y/q.json' or \"/o'x/w.json\"", "can't read 'q.json' or \"w.json\""),
                     ('/a/b.json and 3/4 of /d e/f.mov', 'b.json and 3/4 of f.mov'), ('/a/b c.mov to /d/e/f.mov', 'b c.mov to f.mov')):
    ok(fastreel.told(line('ball', 'x', text_))[0]['why'] == want_, f'a folder with a space or an apostrophe in its name: {text_} {fastreel.told(line("ball", "x", text_))}')
# a line that nobody can read is a way out of its own, and never stops a reel
GOOD_ = line('ball', 'x', 'y'); TORN_ = {'cut off': GOOD_[:-8], 'the errors of a program on the same line': GOOD_.rstrip() + 'Traceback (most recent call last)', 'no JSON': 'WAY OUT of memory', 'a list': 'WAY OUT ["a", "b", "c"]', 'null': 'WAY OUT null', 'nothing': 'WAY OUT ',
                                         'a key is missing': 'WAY OUT {"step": "portraits"}', 'a word that is no text': 'WAY OUT {"step": "portraits", "used": 3, "why": "y"}', 'very deep': 'WAY OUT ' + '[' * 200000}
for what_, l_ in TORN_.items():
    r_ = fastreel.told(f'a\n{l_}\n{GOOD_}'); ok(r_ == [W_O('log', 'a line of the log that nobody can read', l_[:200]), W_O('ball', 'x', 'y')], f'{what_}: {str(r_)[:300]}')
    ok([x[0] for x in ways(logs={'fast_points.py': l_ + '\n'}, strict=True)] == ['log'], f'and the reel is made, also with strict: {what_}')
ok(fastreel.told('WAY OUT {"step": "ball", "used": "x", "why": "y", "clip": 3}') == [W_O('ball', 'x', 'y')], 'a word more than the job knows'); ok(len(fastreel.told('WAY OUT ' + 'x' * 5000)[0]['why']) == 200, 'the first 200 characters')
r_ = fastreel.sh([sys.executable, '-c', f'import sys; sys.stdout.write({GOOD_.rstrip()!r}); sys.stdout.flush(); sys.stderr.write("Traceback")'])[1]; ok(r_ == GOOD_ + 'Traceback' and fastreel.told(r_) == [W_O('ball', 'x', 'y')], f'the errors of a program begin on a line of their own: {r_!r}')
ok([fastreel.both(*x) for x in (('', 'e'), ('o', ''), ('o\n', 'e'), ('', ''))] == ['e', 'o', 'o\ne', ''], 'and nothing else changes')
for doc_ in ([], None, 'x', 3): ok(ways(files={'ways-out.json': doc_}) == [], f'a list of an earlier run that is no list of ways out: {doc_!r}')
SOFT_ = ('4K source', 'the working copy of 1080 lines, enlarged 2 times', '3.00-9.00: no 4K piece holds this window'); ok(part(SOFT_) == [W_O(*SOFT_)] and part() == [], f'{PART}')
ok(ways(in_part(part(SOFT_))) == [('4K source', f'reel-tall/01-point0.json: {SOFT_[2]}')], 'a part from the 1080p copy'); COMMITS.clear(); said = stops(lambda: ways(in_part(part(SOFT_)), strict=True))
ok(said.startswith('strict: the step "4K source" failed: reel-tall/01-point0.json') and 'finish_layout' not in COMMITS[-1][0], f'strict stops at it, before the finish: {said}')
def soft_run(over, strict=True):
    """A run whose steps leave their parts on the disk, and which stops with "strict" -> (the parts that are there at the last commit, are they there when the job stops?)"""
    got = []; there = lambda M: sorted(f'{d}/{f}' for d in ('reel', 'reel-tall') for f in os.listdir(f'{M}/{d}')); at = ['']
    def court(r, M, *a):
        at[0] = M
        for d in ('reel', 'reel-tall'): os.makedirs(f'{M}/{d}'); [open(f'{M}/{d}/{x}.mp4', 'w').close() for x in ('00-versus', '01-point0')]
        return {'source': 'request'}
    class Seen(list):
        def append(self, x): got.append(there(at[0]) if at[0] else [])
    global COMMITS; keep = COMMITS; COMMITS = Seen(); real = fastreel.stop_if_strict; end = []
    fastreel.stop_if_strict = lambda req, rows: (end.append(there(at[0])) if any(r['step'] == '4K source' for r in rows) else None, real(req, rows))[1]
    try: said = stops(lambda: ways({'court_of': court, **over}, **({'strict': True} if strict else {})))
    finally: fastreel.stop_if_strict = real; COMMITS = keep
    return said, got[-1], end
ALL_ = ['reel-tall/00-versus.mp4', 'reel-tall/01-point0.mp4', 'reel/00-versus.mp4', 'reel/01-point0.mp4']; LEFT_ = [x for x in ALL_ if x != 'reel-tall/01-point0.mp4']
said, last_, end_ = soft_run(in_part(part(SOFT_))); ok('"4K source" failed' in said and last_ == LEFT_ and end_ == [LEFT_], f'strict: the soft part goes away before the job stops, and the volume knows it, so the next run draws it again: {last_} {end_}')
r_ = [ended(tall=t, logs={'reel_points.py': line(*SOFT_)}, joins=('01-point1.mp4', '02-new.mp4')).get('soft') for t in (False, True)]; ok(r_ == [[f'{d}/01-point1.mp4', f'{d}/02-new.mp4'] for d in ('reel', 'reel-tall')] and 'soft' not in ended(joins=('01-point1.mp4',)), f'the join says which parts it drew when one is soft: {r_}')
ROWS_4K = part(SOFT_); JOIN_ = {'finish_layout': lambda j: (j[1], {'ways_out': ROWS_4K, 'soft': ['reel-tall/01-point0.mp4', 'reel-tall/09-gone.mp4']} if j[1] else {}, 9.0)}
said, last_, end_ = soft_run(JOIN_); ok('"4K source" failed' in said and last_ == LEFT_ and end_ == [LEFT_], f'strict: also a soft part that the join drew: {last_} {end_}')
said, last_, _ = soft_run(JOIN_, strict=False); ok(said == '' and last_ == ALL_, f'without strict every part stays: {said} {last_}')
for row_ in (('tall window', 'the older window, which goes after the ball alone', 'TimeoutError: the plan took too long'), ('ball', 'a tall window without the ball', 'c0.npz: BadZipFile: x')):
    ok(ways(in_part(part(row_))) == ways(in_part(part(row_)), strict=True) == [(row_[0], f'reel-tall/01-point0.json: {row_[2]}')], f'in the list for its clip, and no stop: {row_}')
ok(ending() == [] and ending(look=True, music='one') == [], 'nothing failed in the finish')
SAYS_ = "LOOK_MIX {'lufs': -14.0, 'music_how': '%s'}"
for rows_, step_, why_ in ((ending(look=True, music='one', logs={'look_mix.py': 'no announcer for Match point! OSError no model\n' + SAYS_ % 'one drop'}), 'announcer', 'no announcer for Match point! OSError no model'),
                           (ending(look=True, music='one', logs={'look_mix.py': 'LOOK_MIX no grid of the track: ValueError x'}), 'beat of the music', 'LOOK_MIX no grid of the track: ValueError x'),
                           (ending(look=True, music='one', logs={'look_mix.py': SAYS_ % 'no music: the track is silent'}), 'music', 'no music: the track is silent'),
                           (ending(request={}), 'clock', 'neither the request nor the film says when it began'),
                           (ending(logs={'reel_points.py': 'colours: the house tone for 1.00-2.00: odd'}), 'colours', 'colours: the house tone for 1.00-2.00: odd')):
    ok([(x['step'], x['why']) for x in rows_] == [(step_, why_)] and ways(at_end(rows_)) == ways(at_end(rows_), strict=True) == [(step_, why_)], f'in the finish: {step_} {rows_}')
_mixer, _fight = open(f'{_hl}/look_mix.py').read(), open(f'{_hl}/fight_open.py').read(); ok("print('LOOK_MIX no grid of the track:'" in _mixer and "'no music: the track is silent'" in _mixer and "print('LOOK_MIX', {k: J[k] for k in ('lufs', 'true_peak', 'seconds', 'music_how')})" in _mixer and "print('no announcer for', text" in _fight, 'the words that the job looks for are the ones that the programs write')
ok(ending(look=True, music='none', logs={'look_mix.py': SAYS_ % 'no music'}) == [], 'a player who chose no music gets none: no way out')
rows_ = ending(logs={'reel_points.py': line(*SOFT_)}); ok([x['step'] for x in rows_] == ['4K source'] and '"4K source" failed' in stops(lambda: ways(at_end(rows_), strict=True)), 'a soft part that the join drew itself stops strict too, before the reel goes out')
# the tracks and the choices
def _store(name): return {'one': 'a.mp3', 'bounce': fastreel.TRACKS['bounce'][0]}.get(name, fastreel.TRACKS['bounce'][0]), {}
ok([ways({'track_of': _store}, music=m) for m in ('one', 'bounce', 'none', 'warm-bounce')] == [[]] * 4 and ways({'track_of': _store}, music='zzz') == [('music', 'the store has no track "zzz"')], 'a track that the store does not have')
ok(ways({'look_music_of': lambda M, m: ('one', 'the track was changed')}) == [('music', 'the track was changed')], 'a change of the track that comes too late')
ok(ways(upload='tok') == [('choices', 'no choices.json beside the upload')] and ways(upload='tok', choices='{"music": "bounce"}') == [], 'no choices of the player'); ok(ways(choices='{"mus') == [('choices', 'choices.json cannot be read: JSONDecodeError')] and ways(choices='[]')[0][0] == 'choices', 'choices that nobody can read')
# the cheers: off until the job can prove their timing, whatever somebody asks for
def cheers(**k): r = full_run(over=BEAT_, **k); return [x[1][3] for x in run_of(r[0], 'finish_layout')], [x for x in r[2]['fallbacks']]
NO_CHEERS_ = [W_O('cheers', 'no cheers', 'the timing of the cheers is not proven yet')]
ok(fastreel.CHEERS_TIMING_PROVEN is False and fastreel.CHOICES['crowd'] is False, 'nobody has proven the timing of the cheers')
for how_ in ({'crowd': True}, {'choices': '{"crowd": true}'}, {'crowd': False, 'choices': '{"crowd": true}'}, {'crowd': True, 'strict': True}): ok(cheers(**how_) == ([False, False], NO_CHEERS_), f'asked for, and off, and the list says so once: {how_} {cheers(**how_)}')
for how_ in ({}, {'crowd': False}, {'choices': '{"music": "bounce"}'}, {'crowd': True, 'choices': '{"crowd": false}'}): ok(cheers(**how_) == ([False, False], []), f'nobody asked for cheers: no way out: {how_} {cheers(**how_)}')
fastreel.CHEERS_TIMING_PROVEN = True
try: ok(cheers(crowd=True) == ([True, True], []) and cheers(crowd=False) == ([False, False], []), 'one constant turns them on again')
finally: fastreel.CHEERS_TIMING_PROVEN = False
# the clips
_r = film_run({'plan': 'points'}, EXACT_REP, dict(FOUND, reel=FOUND['reel'] + [rally(400, 415, 0.9, b=nan)]))['out']['ways_out']; ok([x['step'] for x in _r] == ['rallies'] and 'not a number' in _r[0]['why'] and ways(logs={'clips': _r}) == ways(logs={'clips': _r}, strict=True) == [('rallies', _r[0]['why'])], f'a clip of the finder that cannot be right: {_r}')
_r = fastreel.clips_ways_out({}, {3: {'holes': [[1, 2]]}}); ok(ways(logs={'clips': _r}) == [('film', 'clip 3: {"holes": [[1, 2]]}')], f'a film with a hole: {_r}')
with tempfile.TemporaryDirectory() as td:
    json.dump({'clips': [{'grade': 'own'}, {'grade': 'house', 'why': 'the bright end would burn'}]}, open(f'{td}/look.json', 'w')); _r = fastreel.colour_ways_out(td, 'arib-std-b67'); ok(ways(logs={'clips': _r}) == [('colours', 'clip 1: the bright end would burn')] and fastreel.colour_ways_out(td, 'bt709') == [], f'a clip whose own colours were refused: {_r}')
# the plan of the reel
ok(ways(logs={'fast_points.py': line('ball', 'x', 'c0.npz: y')}) == [('ball', 'c0.npz: y')], 'fast_points.py could not read the ball of a clip')
ok(ways({'no_slow_parts': lambda M: {'left_out': {'replay': 2, 'react': 0}, 'why': 'clean_half: too few pictures'}}) == [('replays', 'clean_half: too few pictures')] and ways({'no_slow_parts': lambda M: {'left_out': {'replay': 0, 'react': 0}, 'why': 'x'}}) == ways({'no_slow_parts': lambda M: {'mode': 'twice', 'kept': ['c0'], 'left_out': {'replay': 0, 'react': 1}, 'why': 'x'}}) == [], 'a reel without its replays; one that shows each picture twice has them')
def _dark(M, W, said):
    sys.modules['look_place'] = types.SimpleNamespace(JUMP=1.5, light=lambda *a: None, jump=None); rows = []; fastreel.look_last(W, 'auto', [], rows)({'id': 'c0', 'serve_t': 5, 'dead_t': 6}, {'id': 'c1', 'serve_t': 1, 'last_t': 2}); return rows
_l = {'best_rally_last': look_job(_dark, look_place=types.SimpleNamespace())}; ok(ways({'look_of': lambda W: _l}) == [('best rally last', 'the light of c0 or c1 could not be measured'), ('best rally last', 'court.json: no FAR_TOP_Y: FileNotFoundError')], f'the light decides, and nobody could measure it: {_l}')
ok(ways({'look_of': lambda W: {'best_rally_last': [_far['auto'][1], _far[False][1]]}}) == [], 'the light was measured, or the request decides')
ok(ways(KEPT_, {**OLD_, 'versus-m1-wide.json': {}}) == [('opening', 'no font'), ('poster', 'versus-m1-wide.json has no moment for it: KeyError')] and ways(KEPT_, {**OLD_, 'versus-m1-wide.json': {}}, look=False) == [('opening', 'no font')], 'an opening with the look that does not say its moment; a plain one never does')
# the portraits
for how_, why_ in ((dict(there=False), 'the whole film is not there'), (dict(plan='points'), 'point-looks.json of the point finder is not there'), (dict(log=line('portraits', 'the other cut-outs', 'no cut of x')), 'no cut of x')):
    _r = _film(**how_)[0]['went']; ok([(x['step'], x['why']) for x in _r['portraits']] == [('portraits', why_)], f'{how_} {_r}'); ok(ways({'openings': OPEN_(**_r)}) == [('portraits', why_)] and f'"portraits" failed: {why_}' in stops(lambda: ways({'openings': OPEN_(**_r)}, strict=True)), f'in the list, and strict stops: {why_}')
ok(_film(plan='points', looks=True)[0]['went']['portraits'] == _film(whole=False, there=False)[0]['went']['portraits'] == [], "all is there, or a phone's cut: no way out")
_open(on=False, grid=False, log=line('announcer', 'an opening without a voice', 'no model')); ok([x['step'] for x in WENT] == ['announcer'] and ways({'openings': OPEN_(**{'1': list(WENT)})}) == [('announcer', 'no model')], f'the plain opening without its voice: {WENT}')
_open(full=True, log='no announcer for Game on! OSError x'); ok([(x['step'], x['why']) for x in WENT] == [('announcer', 'no announcer for Game on! OSError x')], f'a line of the opening without its voice: {WENT}')
_open(full=False, req={'reel': 'fast'}); ok(WENT == [], 'a fast reel asks for no names')
ok(ways(who={'no_model': 'OSError: x'}) == ways(who={'no_model': 'OSError: x'}, strict=True) == [('man/woman model', 'OSError: x')], 'the man/woman model did not load (who.py says it in who.json)')
with contextlib.redirect_stdout(io.StringIO()) as _f: ways()
ok('THE APP DOES NOT KNOW THIS REEL: match M1' in _f.getvalue(), 'a post of the address that did not arrive is a line of its own at the end of the log')
# the fonts of a name in Thai, Cyrillic or Chinese are in the image of the job
_src = open(fastreel.__file__).read(); _py = {p.split('==')[0]: p.split('==')[1] for p in fastreel.PY}; _cv = {k: v for k, v in _py.items() if k.startswith('opencv')}
ok(set(_cv) == {'opencv-python', 'opencv-contrib-python'} and len(set(_cv.values())) == 1 and f".pip_install('opencv-contrib-python=={_cv['opencv-contrib-python']}', extra_options='--force-reinstall --no-deps')\n" in _src, f'both OpenCV packages of rtmlib have one version, and the contrib one is laid last: {_cv}')
_hand = open(os.path.join(os.path.dirname(os.path.abspath(fastreel.__file__)), 'fullclips.py')).read(); ok(re.findall(r"add_python='([\d.]+)'", _hand) == ['3.12'], 'fullclips.py, which cuts with the same film_clips.py, has the same Python')
ok(set(re.findall(r"add_python='([\d.]+)'", _src)) == {'3.12'} and all('==' in p for g in re.findall(r"\.pip_install\((['\"].*?)\)", _src) for p in re.findall(r"'([a-z][\w.-]*(?:==[\w.]+)?)'", g.split('index_url')[0].split('extra_options')[0])), 'one Python for all machines, and no package without its version')
_apt = next(l for l in _src.splitlines() if l.startswith('base = ')); ok(all(f"'{p}'" in _apt for p in ('fonts-noto-core', 'fonts-noto-cjk', 'fonts-thai-tlwg', 'libraqm0', 'libfribidi0')), f'the fonts of the image: {_apt}')

# ---- "score_count": true: the games of match/score-count.json in the box, with no typed score (honest.counted)
import copy
_state = {'sets': [0, 0], 'games': [2, 1], 'names': ['Near', 'Far']}
_count = {'verdict': 'counted from the film', 'pairs': ['', ''], 'points': [{'serve_t': 1.0, 'sure': True, 'p': 0.999, 'won': None, 'before': _state, 'after': _state}, {'serve_t': 6.0, 'sure': False}]}
_known = {'state': 'sure', 'tracks': [{'track': k, 'player': f'p{k}'} for k in range(4)], 'near_pairs': [[2, 3], [0, 1]]}      # who.py is sure: the players p2 and p3 are near in the first clip
_with = lambda **k: full_run(files={'score-count.json': _count, **k.pop('files', {})}, **{'known': _known, **k})
import score_bridge as _sb; _boxed = _sb.with_names(_count, ['N2 & N3', 'N0 & N1'])
for _kind in ({}, {'reel': 'fast'}):      # a fast reel never has the box (below); the rest is the same for both
    _run, _ans, _reel, _files = _with(score_count=True, **_kind); _fast = bool(_kind)
    ok(_fast or _files.get('score-sets.json') == _boxed and _reel['score'] == {'shown': True, 'why': None, 'found': None, 'need': None, 'tier': 'count', 'points_shown': 1}, f'{_kind}: the count is the score file of the box: {_reel["score"]}')
    ok(_fast or _files['points.json'].get('score_box') is True and 'no_score' not in _reel['missing'] and all('noScore' not in x[1] for x in run_of(_run, 'post')), f'{_kind}: the app hears of no missing score')
    _off = _with(**_kind); ok('score-sets.json' not in _off[3] and _off[2]['score']['shown'] is False and _off[2]['score']['why'] == 'no_score', f'{_kind}: the switch is off by default')
    _plain = full_run(known=_known, **_kind); _off[3].pop('score-count.json'); ok(_off == _plain, f'{_kind}: without the switch the file changes nothing: every step, every file, what the app hears')
    # the score file of an earlier run with the switch does not stay for a run without it, and does not push out an older set that waits aside
    fastreel.score_files_aside = lambda M, fast, real=fastreel.score_files_aside: (_there.append(os.path.exists(f'{M}/score-sets.json')), real(M, fast))[1]; _there = []
    _again = full_run(files={'score-sets.json': _count}, known=_known, **_kind); fastreel.score_files_aside = fastreel.score_files_aside.__defaults__[0]; ok(_there == [False], f'{_kind}: it goes before the older set comes back or goes aside'); ok(_again == _plain, f'{_kind}: a count of an earlier run goes away')
    ok(_with(files={'score-sets.json': dict(_count, points=[])}, score_count=True, **_kind)[3].get('score-sets.json') == (None if _fast else _boxed), f'{_kind}: and is made again, but for a fast reel')
# the card "the last sure score on film" (cards.last_score): with a count and no typed result; points.json has it before the parts are planned, and reel.json says from what it is, or why it is not there
_last = lambda **k: (lambda r: (r[3]['points.json'].get('last_score'), r[2]['last_score'], r))(_with(**{'score_count': True, 'film_start': '2026-12-28T18:02:38+07:00', **k}))
_card, _says, _run = _last(); _want = {'names': ['N2 & N3', 'N0 & N1'], 'sets': [], 'running': [2, 1], 'clock': '18:02'}
ok(_card == _want and _says == {'shown': True, 'from': 'count', 'why': None, 'film_s': 1.0, **_want}, f'the card and what reel.json says: {_card} {_says}')
_typed = [{'code': 'M1', 'score': '6-4 6-2', 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]}]
_card, _says, _run = _last(matches=_typed); ok(_card is None and _says == {'shown': False, 'from': 'typed result', 'why': 'the match has a typed result'}, f'a typed result: {_card} {_says}')
_want = {'names': ['N0 & N1', 'N2 & N3'], 'sets': [[6, 4], [6, 2]], 'decided': True, 'open': False}      # the card "final score", in each kind of reel: a typed result needs no count and no names of the identity step
for _kind in ({}, {'reel': 'fast'}, {'score_count': False}): _run, _ans, _reel, _files = _with(**{'score_count': True, 'matches': _typed, **_kind}); ok(_files['points.json'].get('final_score') == _want and 'last_score' not in _files['points.json'] and _reel['final_score'] == {'shown': True, 'why': None, **_want}, f'{_kind}: a typed result has its card: {_reel["final_score"]}')
_run, _ans, _reel, _files = _with(score_count=True, matches=[dict(_typed[0], score='6-4 7-4')]); ok('final_score' not in _files['points.json'] and 'last_score' in _files['points.json'] and _reel['final_score'] == {'shown': False, 'why': 'the typed result "6-4 7-4" has a last set that no such match can have'} and _reel['last_score']['shown'], f'a typed text that is no result: the card of the count: {_reel["final_score"]}')
# and the clips of a phone (no whole film): the step "clips" is done here, so the job goes on from its files
fastreel.drop_count = lambda M, real=fastreel.drop_count: (open(f'{M}/../clean4k.mp4', 'w').close(), real(M))[1]
try: _clips = [full_run(whole=False, files={'stretches.json': {'stretches': [[0, 5], [5, 9]], 'scale': 2}}, **k) for k in ({'matches': _typed}, {})]
finally: fastreel.drop_count = fastreel.drop_count.__defaults__[0]
ok([r[3]['points.json'].get('final_score') for r in _clips] == [_want, None] and [r[2]['final_score']['why'] for r in _clips] == [None, 'the match has no typed result'] and not any(r[2]['whole'] for r in _clips), f'clips: a typed result has its card: {[r[2]["final_score"] for r in _clips]}')
_run, _ans, _reel, _files = full_run(known=_known); ok(not {'final_score', 'last_score'} & set(_files['points.json']) and _reel['final_score'] == {'shown': False, 'why': 'the match has no typed result'} and _reel['last_score'] == {'shown': False, 'from': None, 'why': _sb.NO_COUNT}, 'no typed result and no count: points.json has no card of the score, and reel.json says why')
ok(_last(reel='fast')[0] is None and _last(reel='fast')[1]['shown'] is False and _last(score_count=False)[:2] == (None, {'shown': False, 'from': None, 'why': _sb.NO_COUNT}), 'a fast reel has no names, so no card; and without the switch there is none')
# the rows of the box are named by the identity step, with the titles of the request or of the player's choices; a reel whose clips do not say it has no box, and reel.json says why
_teams = lambda **k: (lambda r: (r[3].get('score-sets.json') or {}).get('pairs') or r[2]['score'].get('no_box'))(_with(score_count=True, **k))
_own = [{'code': 'M1', 'title_a': 'The Aces', 'title_b': '', 'players': [{'id': f'p{k}', 'name': f'N{k} Long', 'team': 1 + k // 2} for k in range(4)]}]
ok(_teams(matches=_own) == ['N2 & N3', 'The Aces'] and _teams(choices='{"teams": [null, "Lob City"]}') == ['Lob City', 'N0 & N1'], f'a title of the request, and one that the player chose: {_teams(matches=_own)}')
_nobody = 'no clip says which team a row of the count is: in none is it sure which two partners stand at the near end'
for _why, _k in {'the names are not sure': {'known': {}}, 'the near pair is two opponents': {'known': dict(_known, near_pairs=[[0, 2], [1, 3]])}, 'a fast reel looks for nobody': {'reel': 'fast'}}.items():
    _run, _ans, _reel, _files = _with(score_count=True, **_k)
    ok('score-sets.json' not in _files and 'score_box' not in _files['points.json'] and {k: _reel['score'][k] for k in ('shown', 'why', 'tier', 'points_shown', 'no_box')} == {'shown': False, 'why': 'no_score', 'tier': 'none', 'points_shown': 0, 'no_box': _nobody}, f'{_why}: {_reel["score"]}')
_gap = [{'code': 'M1', 'players': [{'id': f'p{k}', 'name': f'N{k}', **({'team': 1} if k < 2 else {})} for k in range(4)]}]; ok(_teams(matches=_gap) == 'the request does not say who plays with whom', f'two players with no team are not a team, also after the teams are counted from zero: {_teams(matches=_gap)}')
with tempfile.TemporaryDirectory() as td:      # the font of the app stands in for the house font in the store
    os.makedirs(f'{td}/fonts'); os.symlink(os.path.join(_hl, '../../src/lib/og/fonts/Inter-ExtraBold.ttf'), f'{td}/fonts/BarlowCondensed-ExtraBold.ttf'); _assets, fastreel.ASSETS = fastreel.ASSETS, td
    try: _run, _ans, _reel, _files = _with(score_count=True, matches=[dict(_own[0], title_a='Aces \U00013000')]); ok('score-sets.json' not in _files and _reel['score']['no_box'] == 'no font of the job can draw the whole name "Aces \U00013000"' and [_teams(matches=[dict(_own[0], title_a=t)]) for t in ('The Aces', 'Aces \U0001F525', '\U0001F525')] == [['N2 & N3', 'The Aces'], ['N2 & N3', 'Aces \U0001F525'], ['N2 & N3', 'N0 & N1']], f'a letter that no font of the store can draw, and an emoji: {_reel["score"]}'); _same = _with(score_count=True, matches=[dict(_own[0], title_a='W' * 30 + '1', title_b='W' * 30 + '2')])[2]['score'].get('no_box'); ok(_same == ('cut to the width of the box, the two teams do not have two different names' if all(importlib.util.find_spec(m) for m in ('PIL', 'cv2', 'numpy')) else None), f'two names that are the same when they are cut, in reel.json: {_same}')
    finally: fastreel.ASSETS = _assets
_two = dict(_count, points=[_count['points'][0], dict(_count['points'][0], serve_t=6.0)]); _run, _ans, _reel, _files = _with(files={'score-count.json': _two}, score_count=True)
ok('score-sets.json' not in _files and _reel['score']['no_box'] == 'the clips do not agree which team the first row of the count is: by c1 it is N0 & N1 and by c0 it is N2 & N3', f'the ends did not change in the count, and the other pair is near: {_reel["score"]}')
for how, want in (({'reel': 'fast', 'score_count': True}, '-'), ({'score_count': True}, 'score-sets.json'), ({'reel': 'fast', 'score_count': 1}, '-')):
    s = one_step('finish_layout', (False, 'none', False, 1), {'score-sets.json': {}, 'request.json': how}); c = next(c for c, _ in s if 'scorebox.py' in str(c)); ok(os.path.basename(c[5]) == want, f'the score box, {how}: {c}')
with tempfile.TemporaryDirectory() as td:
    for _text, _stays in ((json.dumps(_count), False), ('{"verdict": "agrees with the final score"}', True), ('{}', True), ('[]', True), ('not json', True)):
        open(f'{td}/score-sets.json', 'w').write(_text); fastreel.drop_count(td); ok(os.path.exists(f'{td}/score-sets.json') == _stays, f'only a count goes away: {_text[:40]}')
    os.remove(f'{td}/score-sets.json'); fastreel.drop_count(td)      # no file: nothing to do
# a normal run does not bring back a count that a fast reel put aside, and a run with no good count leaves none; the score file of the older engine stays in both
_older = {'verdict': 'agrees with the final score', 'pairs': ['A', 'B'], 'points': []}
for _doc, _stays in ((_count, False), (_older, True)):
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(f'{td}/score-aside'); json.dump(_doc, open(f'{td}/score-aside/score-sets.json', 'w')); fastreel.drop_count(td); fastreel.score_files_aside(td, False)
        ok(os.path.exists(f'{td}/score-sets.json') == _stays, f'what waits aside: {_doc["verdict"]}')
    for _how, _file in (({}, _count), ({'score_count': True}, {'verdict': 'x'}), ({'score_count': True}, dict(_count, points=[]))):
        with tempfile.TemporaryDirectory() as td:
            for f, x in (('points.json', {'points': [{'id': 'c0', 'serve_t': 1.0}]}), ('score-sets.json', _doc), ('score-count.json', _file)): json.dump(x, open(f'{td}/{f}', 'w'))
            _s = fastreel.apply_whole_film_score(td, {'matches': [{'score': ''}], **_how}, include_numbers=False)
            ok(_s['shown'] is False and os.path.exists(f'{td}/score-sets.json') == _stays, f'no good count in this run, {_how}: {_doc["verdict"]}')
# "score_dir" brings the count too, by the rules of the other score files, and only with the switch
_put = lambda d, f, doc, at=None: (json.dump(doc, open(f'{d}/{f}', 'w')), at and os.utime(f'{d}/{f}', (at, at)))
with tempfile.TemporaryDirectory() as td:
    a, b = f'{td}/a', f'{td}/b'; os.makedirs(a); _put(a, 'score-count.json', _count, 1000); _put(a, 'score-sets.json', _older, 1000); seed = lambda **k: fastreel.seed_score_dir({'score_dir': a, **k}, b)
    ok(seed() == ['score-sets.json'] and os.listdir(b) == ['score-sets.json'], 'the switch is off: the count stays where it is'); os.remove(f'{b}/score-sets.json')
    for no in (False, 1, 'true', None): ok(seed(reel='fast', score_count=no) == [] == os.listdir(b), f'only true turns it on: {no!r}')
    ok(seed(reel='fast', score_count=True) == ['score-count.json'] == os.listdir(b) and json.load(open(f'{b}/score-count.json')) == _count, 'a fast reel takes the count, and no other score file')
    ok(seed(score_count=True) == ['score-sets.json'] and seed(score_count=True) == [], 'a normal reel takes both; a file that is there already is not copied again')
    _put(b, 'score-count.json', {'mine': 1}, 2000); ok(seed(score_count=True) == [] and json.load(open(f'{b}/score-count.json')) == {'mine': 1}, 'a newer count in the match folder stays')
    _put(a, 'score-count.json', _count, 3000); ok(seed(score_count=True) == ['score-count.json'] and json.load(open(f'{b}/score-count.json')) == _count, 'a newer count in score_dir comes in its place')
    _put(a, 'score-sets.json', _count, 4000000000); ok(seed() == [] and json.load(open(f'{b}/score-sets.json')) == _older, 'a score-sets.json that a run made from a count is not brought back this way')
with tempfile.TemporaryDirectory() as td:
    _put(td, 'score-count.json', _count)
    for _kind in ({}, {'reel': 'fast'}):
        _got = full_run(score_dir=td, score_count=True, known=_known, **_kind); ok(_got[3]['score-count.json'] == _count and (_got[3].get('score-sets.json') == _boxed and _got[2]['score']['tier'] == 'count' or bool(_kind) and _got[2]['score']['no_box'] == _nobody), f'{_kind}: the whole way from score_dir to the box, or to the reason: {_got[2]["score"]}')
        _same = _with(score_count=True, **_kind); [x[3].pop('request.json') for x in (_got, _same)]; ok(_got[2:] == _same[2:], f'{_kind}: the same reel as with the file in the match folder')
        _got = full_run(score_dir=td, **_kind); ok({'score-count.json', 'score-sets.json'} & set(_got[3]) == set() and _got[2]['score']['why'] == 'no_score', f'{_kind}: the switch is off: not copied, no box')
    _put(td, 'score-sets.json', _count); ok('score-sets.json' not in full_run(score_dir=td)[3], 'the box of an earlier run does not come in from score_dir')
# the older engine wins: with its file in the folder the switch changes nothing, also in a fast reel, where that file waits aside
for _kind in ({}, {'reel': 'fast'}):
    _a, _b = (_with(files=SURE, **_kind, **typed, **k) for k in ({}, {'score_count': True})); ok(_b[2]['score'] == _a[2]['score'] and _b[3].get('score-sets.json') == _a[3].get('score-sets.json') and _b[3]['points.json'] == _a[3]['points.json'], f"{_kind}: the older engine wins: {_b[2]['score']}")
# a file that is no count: the reel is made, with no box
ok(_with(files={'score-count.json': ['x']}, score_count=True)[2] == full_run(known=_known)[2], 'a file that is refused: the same reel.json as without the switch')

# ---- "score_chain": the running score from a private module (score_door.py). The module here is the stand-in of test_score_door.py, called as a program, through the functions of the job
import threading, time
import test_score_door as TD
CLAIMS = TD.Shared(); _made = []; _modal.Dict = types.SimpleNamespace(from_name=lambda *a, **k: _made.append((a, k)) or CLAIMS)      # what all machines share. Everything above here ran without it
CHAIN = {'plan': 'points', 'score_chain': TD.ASK}; PLAN_ = {'film-plan.json': {'plan': 'points'}, 'plan-points.json': {}, 'point-finder.json': {'points': [], 'mine': 1}}


def chain_run(switches=None, there=True, kept=PLAN_, **k):
    """full_run with the module -> (as full_run, what the module was asked, with the finder's file of each call). switches: how it behaves; there=False: no folder of it."""
    asked = []; was = os.environ.pop(TD.D.VARIABLE, None)
    def of(name):
        def call(*a, halt): r = getattr(fastreel, '_' + name)(*a); asked[:] = TD.calls(next(x for x in a if str(x).endswith('/score'))); return r
        return TD.Threaded(call)
    names = ('score_phase1', 'score_phase2', 'score_rest'); [setattr(fastreel, '_' + n, getattr(fastreel, n)) for n in names]
    with tempfile.TemporaryDirectory() as td:
        if there: os.environ[TD.D.VARIABLE] = TD.module(td, **{'count': _count, **(switches or {})})
        try: got = full_run(files={**kept, **k.pop('files', {})}, over={**{n: of(n) for n in names}, **k.pop('over', {})}, **{'known': _known, **{a: b for a, b in {**CHAIN, **k}.items() if b is not None}})
        finally:
            os.environ.pop(TD.D.VARIABLE, None)
            if was is not None: os.environ[TD.D.VARIABLE] = was
    return got, asked


_says_no = lambda reel: [r for r in reel['fallbacks'] if r['step'] == 'running score']
_whats = lambda asked: [c['what'] for c in asked if c.get('begins') and c['what'] != 'check']
_COST = {'requests': 3, 'dollars': {'list': 0.5}}; _saves = lambda clean, late=0: {'saves': {'clean': clean, 'open_files': late}}
# without the key: no door, no call, and the same steps, files, reel.json and answer as with a module that is there
_none, _asked = chain_run(score_chain=None); _today = full_run(files=PLAN_, known=_known, plan='points')
ok(_none == _today and _asked == [] and 'chain' not in _none[2]['score'] and 'door' not in str(_none[0][:3]), 'without "score_chain" the job is the one of today')
ok(fastreel.score_door_of({}, None, None, 0) is None and _made == [] and CLAIMS.asked == [], 'and it does not even look for the module, and nothing is made that the machines share')
# the whole way: two phases beside the job, phase 3 with the finder's file of this job, the count in the box
(_run, _ans, _reel, _files), _asked = chain_run()
ok(_whats(_asked) == ['phase1', 'phase2', 'phase3', 'cost'] and _files['score-count.json'] == _count and _files['score-sets.json'] == _boxed, f'the count of the module is the score file of the box: {_whats(_asked)}')
ok([c['what'] for c in _asked if c.get('begins')][:2] == ['check', 'phase1'] and _made and all(k == {'create_if_missing': True} for _, k in _made) and CLAIMS.d == {}, f'the machine is checked first, and at the end no claim is left: {_made[:1]} {CLAIMS.d}')
ok(_reel['score'] == {'shown': True, 'why': None, 'found': None, 'need': None, 'tier': 'count', 'points_shown': 1, 'chain': {**_COST, **_saves(6)}} and _says_no(_reel) == [] and _files['points.json']['score_box'] is True, f"reel.json has the score and what it cost: {_reel['score']}")
ok([c['args']['--finder'].split('/work/')[1] for c in _asked if c['what'] == 'phase3'] == ['match/point-finder.json'] * 2 and all(c['args'].get('--film', 'film.mov').endswith('film.mov') for c in _asked), f"phase 3 gets the finder's file of this job: {_asked}")
ok([x for x in _run if x[0] == 'clips'] == [['clips', 'door']], 'the step "clips" gets the module, for its warm-up')
ok(_files['request.json'].get('report') is None and [c['cores'] for c in _asked if c.get('begins')] == ['8', '8', '8', '2', '2'], 'the cores of each function')
# the other transport that pays goes the same way, and each call hears only what is its own, on a machine that has the secrets of both
_both = {k: 'made up' for k in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'RUNNER_WALLET_KEY', 'RUNNER_WALLET_KEY_FILE', 'RUNNER_URL')}; _was = dict(os.environ); os.environ.update(_both)
try: (_run2, _ans2, _reel2, _files2), _asked2 = chain_run(score_chain=dict(TD.ASK, transport='runner'))
finally: os.environ.clear(); os.environ.update(_was)
_machine = {x for x in _was if x.startswith(('ANTHROPIC', 'CLAUDE_CODE_USE', 'RUNNER_'))} - set(_both)      # what the machine has by itself under such a name (a CI machine calls its own things RUNNER_...): no key of ours
_mine = ['RUNNER_URL', 'RUNNER_WALLET_KEY', 'RUNNER_WALLET_KEY_FILE']; ok(_reel2['score'] == _reel['score'] and [(c['what'], [n for n in c['names'] if n not in _machine]) for c in _asked2 if c.get('begins')] == [('check', _mine), ('phase1', _mine), ('phase2', _mine), ('phase3', []), ('cost', [])], f"a reel with the transport runner: {_reel2['score']} {_asked2}")
_keep = fastreel.score_save; fastreel.score_save = lambda: 'volume busy'
try: _busy = chain_run()[0][2]
finally: fastreel.score_save = _keep
ok(_busy['score'] == {**_reel['score'], 'chain': {**_COST, **_saves(0, 6)}}, f"saves that end in the error of open files are in reel.json, and change nothing else: {_busy['score']}")
_seen = {}
def _look(req_, P_, M_, t0, real=fastreel.score_door_of): r = real(req_, P_, M_, t0); _seen.update(json.load(open(f"{P_['W']}/score/request.json")), until=r.until - t0); return r
_keep = fastreel.score_door_of; fastreel.score_door_of = _look; chain_run(report='a key', warm_up=[[1, 2]]); fastreel.score_door_of = _keep
ok('report' not in _seen and _seen['score_chain'] == TD.ASK and _seen['warm_up'] == [[1, 2]] and _seen['until'] == fastreel.MAKE_LIMIT - 6000, f'the request of the module has the limit in dollars, and not the key of the posts: {_seen}')
# each way to fail: the reel is there, with no box, the reason in reel.json, and what was used
for _sw, _word, _want in (({'phase1': 'fail'}, 'phase1: the film is too dark', ['phase1', 'cost']), ({'phase2': 'fail'}, 'phase2: the film is too dark', ['phase1', 'phase2', 'cost']), ({'phase3': 'fail'}, 'phase3: the film is too dark', ['phase1', 'phase2', 'phase3', 'cost']),
                          ({'phase1': 'broken'}, 'phase1: phase1 gave no answer', ['phase1', 'cost']), ({'phase2': 'crash'}, 'phase2: phase2 gave no answer', ['phase1', 'phase2', 'cost']), ({'phase3': 'exit'}, 'phase3: phase3 says yes, but', ['phase1', 'phase2', 'phase3', 'cost']),
                          ({'box': []}, 'phase3: it must leave score-count.json', ['phase1', 'phase2', 'phase3', 'cost']), ({'box': ['score-count.json', 'score-engine.json']}, 'phase3: it must leave score-count.json and no other', ['phase1', 'phase2', 'phase3', 'cost'])):
    (_run, _ans, _reel, _files), _asked = chain_run(_sw, score_count=True, files={'score-count.json': _count}); _why = _reel['score'].get('no_box', '')
    _cut = {'cut': True} if 'gave no answer' in _word else {}; _n = _reel['score']['chain'].pop('saves'); ok(_n['clean'] >= 2 * (len(_want) - 1) and _n['open_files'] == 0, f'{_sw}: the saves of each phase that ran: {_n}')
    ok(_whats(_asked) == _want and _why.startswith(_word) and _reel['score']['chain'] == {**_COST, **_cut} and _reel['score']['shown'] is False, f"{_sw}: {_whats(_asked)} {_reel['score']}")
    ok(_says_no(_reel) == _says_no(_ans) == [{'step': 'running score', 'used': 'a reel with no score box', 'why': f'no running score: {_why}'}], f"{_sw}: one line in the ways out: {_reel['fallbacks']}")
    ok('score-sets.json' not in _files and 'score-count.json' not in _files and _files['score-count.before.json'] == _count and 'score_box' not in _files['points.json'] and names_of(_run)[-1] == 'ffmpeg', f'{_sw}: no box, also not of the count of an earlier run, and the reel is made: {sorted(_files)}')
(_run, _ans, _reel, _files), _asked = chain_run({'check': 'fail'}); _why = 'phase1: this machine cannot run it: the film is too dark'
ok(_whats(_asked) == ['cost'] and _reel['score']['no_box'] == _why and _says_no(_reel) == [{'step': 'running score', 'used': 'a reel with no score box', 'why': f'no running score: {_why}'}] and names_of(_run)[-1] == 'ffmpeg', f"a machine that fails its check: no phase, the reason, and the reel: {_reel['score']}")
(_run, _ans, _reel, _files), _asked = chain_run(there=False); ok('no score module' in _reel['score']['no_box'] and len(_says_no(_reel)) == 1 and _asked == [] and 'no score module' in _reel['score']['chain']['why'], f"no module on this machine: {_reel['score']}")
(_run, _ans, _reel, _files), _asked = chain_run({'count': dict(_count, points=[])}); ok(_reel['score']['no_box'].startswith('the module made its count, but') and _says_no(_reel) == [] and not _reel['score']['shown'], f"a count with no sure score: the reason, and no step failed: {_reel['score']}")
(_run, _ans, _reel, _files), _asked = chain_run(known={}); ok(_reel['score']['no_box'] == _nobody and _says_no(_reel) == [], f"the reason of the box itself stays: {_reel['score']}")
fastreel.seed_score_dir = lambda req_, M_, real=fastreel.seed_score_dir: [] if str(req_.get('score_dir')).endswith('/box') else real(req_, M_)
(_run, _ans, _reel, _files), _asked = chain_run(); fastreel.seed_score_dir = fastreel.seed_score_dir.__defaults__[0]; ok('could not be copied' in _reel['score']['no_box'] and 'score-sets.json' not in _files, f"a score file that does not arrive: {_reel['score']}")
# refused before any call
for _more, _word in (({'score_chain': {'form': 'plain', 'transport': 'anthropic'}}, 'max_dollars'), ({'score_chain': {'form': 'plain', 'transport': 'runner'}}, 'transport "runner" pays'), ({'score_chain': dict(TD.ASK, form='session')}, 'needs the form'), ({'reel': 'fast'}, 'fast reel'), ({'plan': None}, 'point finder'), ({'stretches': [[0, 5]]}, 'point finder'),
                     ({'matches': [{'code': c, 'players': [{'id': f'p{k}', 'name': f'N{k}', 'team': k // 2} for k in range(4)]} for c in ('M1', 'M2')]}, 'more than one match')):
    (_run, _ans, _reel, _files), _asked = chain_run(**_more); ok(_asked == [] and _word in _reel['score']['no_box'] and len(_says_no(_reel)) == 1 and _reel['score']['chain'] == {'why': _reel['score']['no_box']} and ['clips'] in _run, f"{_more}: nothing is called, and nothing is paid: {_reel['score']}")
_D = lambda **r: fastreel.score_door_of({'score_chain': TD.ASK, 'plan': 'points', 'matches': [{}], **r}, {'W': _t.name, 'video': 'f'}, _t.name, 0)
_t = tempfile.TemporaryDirectory(); ok(_D().why == 'only a whole film has a running score' and _D(whole=True).on, "a phone's cut has no running score"); CLAIMS.d.clear(); _t.cleanup()
# a score that the request brings itself wins, and the module is not asked
with tempfile.TemporaryDirectory() as td:
    json.dump(_count, open(f'{td}/score-count.json', 'w')); (_run, _ans, _reel, _files), _asked = chain_run(score_dir=td, score_count=True)
    ok(_asked == [] and _reel['score']['tier'] == 'count' and 'no_box' not in _reel['score'] and 'was not asked' in _reel['score']['chain']['why'] and _says_no(_reel) == [], f"the score of the request wins: {_reel['score']}")
(_run, _ans, _reel, _files), _asked = chain_run(files=SURE, **typed); ok(_asked == [] and 'score-engine.json' in _reel['score']['chain']['why'] and _reel['score']['shown'], f"and so does an engine's score in the folder: {_reel['score']}")
# the clips are not those of the point finder: the module is given up
(_run, _ans, _reel, _files), _asked = chain_run(kept={'film-plan.json': {'plan': 'longest', 'points_why': 'no_exact_court'}}); ok('phase3' not in _whats(_asked) and 'not those of the point finder: no_exact_court' in _reel['score']['no_box'], f"other rallies: {_whats(_asked)} {_reel['score']}")
_halt = threading.Event(); _call = types.SimpleNamespace(get=lambda timeout: _halt.wait(30) and 1 / 0, cancel=_halt.set); _at = time.time()
_reel = full_run(files={'film-plan.json': {'plan': 'longest', 'points_why': 'no_sure_rally'}}, over={k: types.SimpleNamespace(spawn=lambda *a: _call) for k in ('score_phase1', 'score_phase2', 'score_rest')}, known=_known, **CHAIN)[2]
ok(_halt.is_set() and time.time() - _at < 15 and 'no_sure_rally' in _reel['score']['no_box'], f"and nobody waits for it then: {time.time() - _at:.0f} s {_reel['score']}")
# however the job ends, the module ends with it
try: full_run(files=PLAN_, known=_known, over={'vol': types.SimpleNamespace(reload=lambda: None, commit=lambda: 1 / 0)}, **CHAIN); _gone = 'no error'
except ZeroDivisionError: _gone = dict(CLAIMS.d)
ok(_gone == {}, f'also one that fails before the module starts gives its claim back: {_gone}')
_door = types.SimpleNamespace(on=True, start=lambda: None, give_up=lambda why: _gone.append(why)); _gone = []; _keep = fastreel.score_door_of; fastreel.score_door_of = lambda *a: _door
try: full_run(over={'whole_film': lambda *a, **k: 1 / 0}); _gone.append('no error')
except ZeroDivisionError: pass
finally: fastreel.score_door_of = _keep
ok(_gone == ['the job is over'], f'a job that fails stops the module: {_gone}')

# a phone's cut has a reel.json without the part of the score: with the module in its request it says why there is no box
_clips = {'stretches.json': {'stretches': [[0, 5], [5, 9]], 'scale': 2}}; fastreel.drop_count = lambda M, real=fastreel.drop_count: (open(f'{M}/../clean4k.mp4', 'w').close(), real(M))[1]      # the step "clips" is done
try: (_run, _ans, _reel, _files), _asked = chain_run(whole=False, kept=_clips); _bare = full_run(whole=False, files=_clips, known=_known)[2]
finally: fastreel.drop_count = fastreel.drop_count.__defaults__[0]
_why = 'only a whole film has a running score'; ok(_asked == [] and _reel['score'] == {'shown': False, 'no_box': _why, 'chain': {'why': _why}} and len(_says_no(_reel)) == 1 and 'score' not in _bare, f"a phone's cut: {_reel['score']}")

# one job at a time for one film, and what a phase spends is on the volume
class _Vol:
    def __init__(self, load=lambda: None, save=lambda: None): self.did, self.load, self.save = [], load, save
    def reload(self): self.did.append('reload'); self.load()
    def commit(self): self.did.append('commit'); self.save()
def _with(vol, f):
    keep = fastreel.vol; fastreel.vol = vol
    try: return f()
    finally: fastreel.vol = keep
def _claims():
    with tempfile.TemporaryDirectory() as td:
        W = os.path.realpath(td); M, D = f'{W}/match', f'{W}/score'; [os.makedirs(x) for x in (M, D)]; video = f'{W}/film.mov'; open(video, 'w').close(); json.dump({'score_chain': 'of the first job'}, open(f'{D}/request.json', 'w'))
        of = lambda **r: fastreel.score_door_of({'score_chain': TD.ASK, 'plan': 'points', 'matches': [{}], 'whole': True, **r}, {'W': W, 'video': video}, M, 0); kept = lambda: json.load(open(f'{D}/request.json'))['score_chain']
        other = TD.D.Claim(CLAIMS, [video, '/another/folder']); other.take(); go = threading.Event(); t = threading.Thread(target=lambda: [other.renew() for _ in iter(lambda: go.wait(0.1), True)], daemon=True); t.start(); d = of(); go.set(); t.join()
        ok(d.on is False and 'another start' in d.why and d.claim is None and kept() == 'of the first job' and set(CLAIMS.d) == {video, '/another/folder'}, f'the second job hears why, and writes nothing into the folder: {d.why} {CLAIMS.d}')
        other.drop(); d = of(); ok(d.on and kept() == TD.ASK and set(CLAIMS.d) == {video, D} and d.claim.holds(), f'the claim is on the film and on the folder: {CLAIMS.d}'); job = d.claim.me; d.give_up('x'); ok(CLAIMS.d == {}, 'and goes with the door')
        CLAIMS.down = True; d = of(); CLAIMS.down = False; ok(d.on is False and 'nobody can say' in d.why and 'ConnectionError' in d.why, f'no answer about the claims: the module is not called: {d.why}')
        ok(of(score_chain=dict(TD.ASK, max_dollars=10 ** 400)).on is False and of(whole=False).on is False and CLAIMS.d == {}, 'a request that is refused makes no claim')
        os.environ[TD.D.VARIABLE] = TD.module(f'{W}/module')
        try:
            v = _Vol(); r = _with(v, lambda: fastreel.score_step('phase2', video, D)); ok(r['ok'] and v.did[0] == 'reload' and v.did[1:] == ['commit', 'commit'], f'loaded first, saved before and after: {v.did}')
            v = _Vol(save=lambda: 1 / 0); r = _with(v, lambda: fastreel.score_step('phase2', video, D)); ok(not r['ok'] and 'takes no save' in r['why'], f'no save, no phase: {r}')
            for f in (fastreel.score_phase1, fastreel.score_phase2): n = len(TD.calls(D)); r = _with(_Vol(), lambda: f(video, D, job)); ok('is over' in r['why'] and len(TD.calls(D)) == n, f'a phase of a job that is gone does not start: {r}')
        finally: del os.environ[TD.D.VARIABLE]
        def says(e): return _Vol(save=lambda: (_ for _ in ()).throw(e))
        ok(_with(_Vol(), fastreel.score_save) is None, 'a clean save')
        for x in ('there are open files preventing the operation: phase2.log', 'Volume busy', 'volume busy'): ok(_with(says(RuntimeError(x)), fastreel.score_save) == x, f'the save was done, only the load after it was not, and who saves hears it: {x}')
        for e in (RuntimeError('conflict'), RuntimeError('the server is busy'), OSError('open files'), OSError('volume busy')):
            try: _with(says(e), fastreel.score_save); got = None
            except Exception as x: got = x
            ok(got is e, f'another error is one: {got}')
        # phase 3 worked on another machine: its box is there only after a load
        box = f'{D}/box'; seen = []; keep = fastreel.seed_score_dir; fastreel.seed_score_dir = lambda req_, M_: ['score-count.json']; req_ = {}
        def load(): os.makedirs(box, exist_ok=True); open(f'{box}/score-count.json', 'w').close()
        d = types.SimpleNamespace(count=lambda finder: box, why=None)
        try: _with(_Vol(load=load), lambda: fastreel.score_from(d, req_, M))
        finally: fastreel.seed_score_dir = keep
        ok(req_ == {'score_count': True} and d.why is None, f'the box of the other machine is seen: {d.why}')
with TD.Times(BEAT=0.2, STALE=2): _claims()

# the warm-up of phase 1 is in the plan of the clips: the job asks for it when the finder is ready, and a kept plan is compared with it
_REST = {'points': [], 'strange_film': None, 'reel': [rally(300, 320, 0.9), rally(100, 115, 0.8)], 'seconds': 7}
class _Door:
    on = True
    def __init__(self, w): self.w, self.asked = w, 0
    def warm_up(self, req):
        self.asked += 1
        if 'warm_up' not in req: req['warm_up'] = self.w
        return req
_free = film_run({'plan': 'points'}, EXACT_REP, _REST); _d = _Door([[0, 200]]); f = film_run({'plan': 'points'}, EXACT_REP, _REST, door=_d)
ok(len(_free['cut']) == 2 and f['cut'] == [c for c in _free['cut'] if c[0] > 200] and len(f['cut']) == 1 and f['out']['warm_up'] == [[0.0, 200.0]] and _d.asked == 1 and f['used']['used'] == 'points', f"the rally of the warm-up is not cut: {f['cut']} {_free['cut']} {f['used']}")
f = film_run({'plan': 'points', 'warm_up': [[299, 330]]}, EXACT_REP, _REST, door=_Door([[0, 200]])); ok(f['cut'] == [c for c in _free['cut'] if c[0] < 200] and f['out']['warm_up'] == [[299.0, 330.0]], f"the warm-up of the request wins: {f['cut']}")
_kept = {'film-plan.json': {'plan': 'points', 'rallies': 5, 'stretches': [[290, 330]], 'serves': [[300, 320]], 'sure': [0.9], 'warm_up': [[0.0, 200.0]]}}
f = film_run({'plan': 'points'}, EXACT_REP, _REST, before=_kept, door=_Door([[0, 200]])); ok(f['finder'] == [] and f['cut'] == [[290, 330]], f'a kept plan with the same warm-up stays: {f}')
f = film_run({'plan': 'points'}, EXACT_REP, _REST, before=_kept, door=_Door([[0, 50]])); ok(len(f['finder']) == 1 and f['out']['warm_up'] == [[0.0, 50.0]], f'one with another warm-up is made again: {f}')
(_run, _ans, _reel, _files), _asked = chain_run({'warm_up': [[0, 7]]}, kept={**PLAN_, 'film-plan.json': {'plan': 'points', 'warm_up': [[0.0, 7.0]]}}); ok(_reel['plan']['used'] == 'points', f"and reel.json compares the plan with it: {_reel['plan']}")
(_run, _ans, _reel, _files), _asked = chain_run({'warm_up': [[0, 7]]}, warm_up=[[0, 9]], kept={**PLAN_, 'film-plan.json': {'plan': 'points', 'warm_up': [[0.0, 9.0]]}}); ok(_reel['plan']['used'] == 'points' and _reel['score']['tier'] == 'count', f"the request's own stays: {_reel['plan']}")

# the images and the functions: without the variable each image is that of today; with it the score module has an image of its own, and no other image changes
class _Layers:
    def __init__(self, did=()): self.did = did
    def __getattr__(self, name):
        if name.startswith('__'): raise AttributeError(name)
        return lambda *a, **k: _Layers(self.did + ((name, a, tuple(sorted(k.items(), key=str))),))
def _defined(folder):
    """fastreel.py read again with this folder in the variable -> (its images, the options of each function)."""
    made = {}; app = types.SimpleNamespace(function=lambda **k: lambda fn: made.__setitem__(fn.__name__, k) or fn, local_entrypoint=lambda *a, **k: lambda fn: fn); keep = _modal.App, _modal.Image, _modal.Secret, os.environ.pop(TD.D.VARIABLE, None)
    _modal.App, _modal.Image, _modal.Secret = lambda *a, **k: app, types.SimpleNamespace(from_registry=lambda *a, **k: _Layers((('from', a, tuple(k.items())),))), types.SimpleNamespace(from_dict=lambda d: 'settings', from_name=lambda n: n)
    if folder: os.environ[TD.D.VARIABLE] = folder
    try: spec = importlib.util.spec_from_file_location('fastreel_again', fastreel.__file__); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    finally:
        _modal.App, _modal.Image, _modal.Secret = keep[:3]; os.environ.pop(TD.D.VARIABLE, None)
        if keep[3] is not None: os.environ[TD.D.VARIABLE] = keep[3]
    return m, made
_m, _f = _defined(None); _n, _g = _defined(os.path.dirname(fastreel.__file__)); _x, _ = _defined('/no/such/folder'); IM = ('base', 'image', 'reader_image', 'sound_image', 'who_image')
ok(_m.score_image is _m.image and _x.score_image is _x.image and 'root/score' not in str([getattr(_m, i).did for i in IM]), 'no folder: the functions of the module have the image of the job, and nothing private is in it')
ok([getattr(_m, i).did for i in IM] == [getattr(_n, i).did for i in IM], 'a folder changes no image of the job')
_new = [x for x in _n.score_image.did if x not in _n.image.did]; ok([x[0] for x in _new] == ['apt_install', 'run_commands', 'pip_install', 'env', 'add_local_dir'] and _new[0][1] == ('python3', 'procps', 'fonts-dejavu-core') and _new[3][1] == ({TD.D.VARIABLE: '/root/score'},) and _new[4][1] == (os.path.dirname(fastreel.__file__), '/root/score') and _new[4][2] == (('ignore', ['**/__pycache__']),) and [x[0] for x in _n.score_image.did].index('env') < [x[0] for x in _n.score_image.did].index('add_local_dir'), f'the image of the module: {_new}')
# the ffmpeg of the job: each image puts the pinned build over the one of apt, in the next layer, and nothing behind it brings the other one back: a later layer of apt is followed at once by the check of the four paths
for _i in (*IM, 'score_image'):
    _did = getattr(_n, _i).did; _at = [k for k, x in enumerate(_did) if x[0] == 'run_commands' and x[1] == (fastreel.FFMPEG_SETUP,)]; ok(len(_at) == 1 and _did[_at[0] - 1][0] == 'apt_install' and set(fastreel.FFMPEG_APT) <= set(_did[_at[0] - 1][1]) and not any('ffmpeg' in x[1] for x in _did[_at[0]:]) and all(_did[k + 1][:2] == ('run_commands', (fastreel.FFMPEG_CHECK,)) for k, x in enumerate(_did) if x[0] == 'apt_install' and k > _at[0]), f'the ffmpeg of {_i}: {[x[0] for x in _did]}')
ok(all(_src.count(x) == 1 for x in (fastreel.FFMPEG_VERSION, fastreel.FFMPEG_URL, fastreel.FFMPEG_SHA256)) and re.fullmatch('[0-9a-f]{64}', fastreel.FFMPEG_SHA256) and fastreel.FFMPEG_VERSION.rsplit('-', 1)[0] in fastreel.FFMPEG_URL and all(x in fastreel.FFMPEG_SETUP for x in (f'"{fastreel.FFMPEG_URL}"', fastreel.FFMPEG_SHA256, 'sha256sum -c')) and fastreel.FFMPEG_SETUP.endswith('; ' + fastreel.FFMPEG_CHECK) and f'= "{fastreel.FFMPEG_VERSION}"' in fastreel.FFMPEG_CHECK, 'its version, its address and its sum stand in one place')
ok([x for x in re.findall(r"[^\n]*/usr/bin/ff[^\n]*", _src) if not x.startswith('FFMPEG_CHECK = ')] == [], 'nothing names the program of apt')
def _cloud(yes, f):
    """f() on a machine whose environment says that it is one of Modal, or not."""
    was = os.environ.pop('MODAL_IS_REMOTE', None); os.environ.update({'MODAL_IS_REMOTE': '1'} if yes else {})
    try: return f()
    finally: os.environ.pop('MODAL_IS_REMOTE', None); os.environ.update({'MODAL_IS_REMOTE': was} if was is not None else {})
ok((_cloud(True, fastreel.on_cloud), _cloud(False, fastreel.on_cloud)) == (True, False), 'the variable of Modal says where the job runs')
def _asked(said, cloud=True, code=0):
    """`make` with a made-up ffmpeg -> (what it printed, its error, did the work start?, what Kicksmash heard)."""
    did, heard = [], []
    def run(cmd, **k):
        if not cloud: raise AssertionError('asked on a Mac')
        if said.get(cmd[0]) is None: raise FileNotFoundError(f'no {cmd[0]}')
        return types.SimpleNamespace(stdout=said[cmd[0]] + '\nbuilt with gcc\n', stderr='a library is not here\n' if code else '', returncode=code)
    new = {'subprocess': types.SimpleNamespace(run=run), 'few_threads': lambda n: None, 'run_make': lambda req: did.append(req) or 'made', 'Report': lambda req, n: types.SimpleNamespace(fail=heard.append)}; keep = {k: getattr(fastreel, k) for k in new}; [setattr(fastreel, k, v) for k, v in new.items()]
    try:
        with contextlib.redirect_stdout(io.StringIO()) as o: _cloud(cloud, lambda: fastreel.make({'a': 1})); err = ''
    except RuntimeError as e: err = str(e)
    finally: [setattr(fastreel, k, v) for k, v in keep.items()]
    return o.getvalue(), err, bool(did), heard
_says = lambda v, p='ffmpeg': f'{p} version {v} Copyright (c) 2000-2026 the FFmpeg developers'; _v = fastreel.FFMPEG_VERSION; _both = {'ffmpeg': _says(_v), 'ffprobe': _says(_v, 'ffprobe')}
ok(_asked(_both) == (f'ffmpeg and ffprobe {_v}\n', '', True, []), f'the log of a job starts with the version of its ffmpeg: {_asked(_both)}')
for _bad in (dict(_both, ffmpeg=_says('6.1.1-3ubuntu5')), dict(_both, ffprobe=_says('6.1.1-3ubuntu5', 'ffprobe')), dict(_both, ffmpeg=_says(_v + '-2')), dict(_both, ffmpeg=None), dict(_both, ffmpeg='')):
    o_, err_, did_, heard_ = _asked(_bad); ok(not did_ and not o_ and _v in err_ and 'of this machine is not' in err_ and len(heard_) == 1, f'another ffmpeg: the job stops before any work, and says it: {_bad} {err_} {heard_}')
ok(_asked({}, cloud=False) == ('', '', True, []), 'on a Mac nobody asks: the job takes the ffmpeg of the Mac')
o_, err_, did_, heard_ = _asked(_both, code=127); ok(not did_ and len(heard_) == 1 and 'exit code 127' in err_ and 'a library is not here' in err_, f'a program that says the version and fails is not the pinned one, and the error has its words: {err_}')
# the other images: each function of them asks before its first work. `_g` has the image of each function, so a new one on another image has to come into this list
_others = {'film_sound': ('v',), 'players': ('w', {}, 'a'), 'read_serve': (('c0', 'v', 0, 1, 1),), 'score_phase1': ('v', 'd'), 'score_phase2': ('v', 'd'), 'score_rest': ('cost', 'v', 'd')}; _before = []
ok({k for k, v in _g.items() if v['image'] is not _n.image} == set(_others), f"the functions of the other images: {sorted(k for k, v in _g.items() if v['image'] is not _n.image)}")
def _stop(): raise InterruptedError('asked first')
_keep = {k: getattr(fastreel, k) for k in ('pinned_ffmpeg', 'few_threads', 'vol', 'sh', 'home')}; fastreel.pinned_ffmpeg = _stop; fastreel.few_threads = lambda n: None; fastreel.vol = types.SimpleNamespace(reload=lambda: _before.append('vol')); fastreel.sh = fastreel.home = lambda *a, **k: _before.append('work')
for _name, _a in _others.items():
    try: getattr(fastreel, _name)(*_a); _why = 'nothing'
    except BaseException as e: _why = f'{type(e).__name__}: {e}'
    ok(_why == 'InterruptedError: asked first' and not _before, f'{_name} looks at its ffmpeg before any work: {_why} {_before}')
[setattr(fastreel, k, v) for k, v in _keep.items()]
ok({k: v['image'] is _n.score_image for k, v in _g.items() if 'score' in k} == dict.fromkeys(('score_phase1', 'score_phase2', 'score_rest'), True) and all(v['image'] is not _n.score_image for k, v in _g.items() if 'score' not in k), 'only its three functions have it')
ok({k for k, v in _f.items() if 'anthropic-secret' in (v.get('secrets') or [])} == {'read_serve', 'score_phase1', 'score_phase2'} and 'secrets' not in _f['score_rest'], 'the key that pays: the two phases with a model, and the reader of the serve')
ok({k: v['secrets'] for k, v in _f.items() if 'runner-secret' in (v.get('secrets') or [])} == dict.fromkeys(('score_phase1', 'score_phase2'), ['anthropic-secret', 'runner-secret']), f"the key of the runner: only the two phases with a model, beside the other one: { {k: v.get('secrets') for k, v in _f.items()} }")
ok([(_f[k]['cpu'], _f[k]['memory'], _f[k]['timeout']) for k in ('score_phase1', 'score_phase2')] == [(8, 16384, 7200), (8, 8192, 7200)] and _f['make']['timeout'] == 19800 and _f['make']['secrets'] == ['settings'], 'the machines of the two phases, and the job as before')

print(f'ok {checks} checks', file=_out, flush=True)      # at once: at its end Python writes only what is in sys.stdout, and that is another one here
