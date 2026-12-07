"""The Epidemic Sound client's pure parts: python3 scripts/highlights/test_epidemic.py"""
import os, sys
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
print('ok', CHECKS, 'checks')
