"""Score the step 5 answers against the recorded winners: results/answers.json + key.json -> point_end.decide.
usage: pe_score.py   (points 1-30 = development, 31-44 = held out; point 11 is excluded: its truth was seen first)"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'highlights'))
from point_end import decide
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))
A = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results', 'answers.json')))
K = json.load(open(os.path.join(PE_HOME, 'pe', 'key.json')))
for name, rng in (('dev 1-30', range(1, 31)), ('held out 31-44', range(31, 45))):
    tally = {}; by_sure = {}
    for n in rng:
        x = A.get(str(n), {}); k = K[n - 1]
        if not x or 'excluded' in x: continue
        team = {'near': k['near_team'], 'far': 'B' if k['near_team'] == 'A' else 'A'}.get(x['last'])
        w = decide(team, x['touch'], x.get('returned'))
        r = 'unsure' if w == 'unsure' else 'right' if w == k['winner'] else 'wrong'
        tally[r] = tally.get(r, 0) + 1; s = by_sure.setdefault(x['sure'], {}); s[r] = s.get(r, 0) + 1
        print(f"{n:3d} {x['last']:>6} {str(x['touch']):>11} {str(x.get('returned')):>5} {x['sure']:>6} -> {w:6} key {k['winner']}  {r}")
    print(name, tally, 'by sureness', by_sure, '\n')
