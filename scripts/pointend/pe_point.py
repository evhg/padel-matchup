"""Step 5 helper: the last flights of one point and two strips of real-pixel crops (the last hit, the ball's landing).
usage: pe_point.py <n> [flight index from the end, default 1] [hit|end|both]   (writes pe/p<n>-hit.png, pe/p<n>-end.png)
       pe_point.py <n> at <t0> <t1> <cx> <cy> [every]   (one free crop: pe/p<n>-at.png)
Local only: never commit a picture."""
import json, sys, os
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pe_sheet
H = PE_HOME
K = json.load(open(f'{H}/pe/key.json'))
F = json.load(open(f'{H}/pointend/flight.json')); FK = {round(float(k[1:]), 2): k for k in F}
M = {m['n']: m for m in json.load(open(f'{H}/pointend/moments.json'))}

n = int(sys.argv[1]); k = K[n - 1]; fl = F.get(FK.get(round(k['serve_t'], 2)), [])
print(f"point {n}: serve {k['serve_t']} ({k['serve_end']}), dead {k['dead_t']}, near team {k['near_team']}")
print('sound hits:', [h[0] for h in M[n]['hits']][-5:], 'last', M[n]['last_hit_t'])
for i, f in enumerate(fl[-6:]):
    h = f['hitter']; e = None if not h else ('far' if h['at'][1] > 10 else 'near')
    print(f"  [{len(fl[-6:]) - i}] {f['t0']:.2f}-{f['t1']:.2f} from {[round(v) for v in f['from']]} to {[round(v) for v in f['to']]}"
          f" hitter {e} {h and [round(v, 1) for v in h['at']]} bounce {f['bounce']}")
if len(sys.argv) > 2 and sys.argv[2] == 'at':
    t0, t1, cx, cy = map(float, sys.argv[3:7]); ev = int(sys.argv[7]) if len(sys.argv) > 7 else 3
    print(*pe_sheet.sheet(t0, t1, cx, cy, f'{H}/pe/p{n}-at.png', 640, 360, ev)); sys.exit()
j = int(sys.argv[2]) if len(sys.argv) > 2 else 1; which = sys.argv[3] if len(sys.argv) > 3 else 'both'
if not fl: sys.exit('no flights')
f = fl[-j]
if which in ('hit', 'both'):
    print(*pe_sheet.sheet(f['t0'] - 0.25, f['t0'] + 0.1, *f['from'], f'{H}/pe/p{n}-hit.png', 640, 360, 3))
if which in ('end', 'both'):
    print(*pe_sheet.sheet(f['t1'] - 0.15, f['t1'] + 0.45, *f['to'], f'{H}/pe/p{n}-end.png', 640, 360, 3))
