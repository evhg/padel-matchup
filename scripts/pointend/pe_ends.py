"""The flights of the last 6 s of a point (hitter end, bounce half). usage: pe_ends.py <n>"""
import json, sys
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
F = json.load(open(os.path.join(PE_HOME, 'pointend', 'flight.json'))); K = json.load(open(os.path.join(PE_HOME, 'pe', 'key.json')))
k = K[int(sys.argv[1]) - 1]; print(f"point {k['n']} serve {k['serve_t']} ({k['serve_end']}) dead {k['dead_t']} near {k['near_team']}")
for f in F.get('p%.2f' % k['serve_t'], []):
    if f['t0'] > k['dead_t'] - 6:
        h = f['hitter']; b = f['bounce']
        print(f"  {f['t0']:.2f}-{f['t1']:.2f} {[round(v) for v in f['from']]}->{[round(v) for v in f['to']]} hitter {'far' if h and h['at'][1] > 10 else 'near' if h else '-'}"
              f"{h and [round(v, 1) for v in h['at']] or ''} bounce {b and ('far' if b[1] > 10 else 'near') or '-'}{b or ''}")
