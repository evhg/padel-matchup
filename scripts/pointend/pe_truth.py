"""Truth of dev points (1-30 only) with every name replaced by its team letter. usage: pe_truth.py <n> [n ...]"""
import json, re, sys
import os
PE_HOME = os.environ.get('PE_HOME', os.path.expanduser('~/kicksmash/work/match2'))   # the local work folder (film, store files)
t = json.load(open(os.path.join(PE_HOME, 'pointend', 'truth.json')))['points']
K = json.load(open(os.path.join(PE_HOME, 'pe', 'key.json')))
S = sorted(set(p['server'] for p in t)); TEAM = {0: 'A', 1: 'B', 2: 'A', 3: 'B'}
names = {}
for i, s in enumerate(S):
    for w in re.findall(r"[A-Za-z']+", s):
        if len(w) > 2: names[w.lower()] = f'[{TEAM[i]}{i}]'
def red(x):
    return re.sub(r"[A-Za-z']+", lambda m: names.get(m.group(0).lower(), m.group(0)), x or '')
for n in map(int, sys.argv[1:]):
    if n > 30: print(n, 'held out'); continue
    p = t[n - 1]; k = K[n - 1]
    print(n, 'winner', k['winner'], 'near', k['near_team'], '|', red(p['how']), '|', red(p.get('how_before', '')))
