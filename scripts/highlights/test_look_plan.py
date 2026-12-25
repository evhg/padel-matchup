"""The rules of the look of an automatic reel (look_plan.py, look_music.py, the words of fight_open.py), on made-up numbers, with planted faults.
run: python scripts/highlights/test_look_plan.py"""
import copy, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import fight_open as FO, look_draw as LD, look_music as LM, look_plan as LP
n = [0]; FPS = LP.FPS


def check(ok, what):
    n[0] += 1
    if not ok: print('FAIL', what); sys.exit(1)


# ---- the order of the rounds
P = [{'id': f'c{i}', 'serve_t': 100.0 * i, 'last_t': 100.0 * i + s - 1, 'dead_t': 100.0 * i + s, 'title': 'Long rally' if s >= 20 else ''} for i, s in enumerate((20.5, 25.0, 19.0, 27.5, 16.5))]
sure = {'c0': .89, 'c1': .86, 'c2': .97, 'c3': .64, 'c4': .94}
q = LP.order(P, sure); check([c['id'] for c in q] == ['c0', 'c2', 'c3', 'c4', 'c1'], 'the longest SURE rally is last: c3 is longer and not sure')
check([LP.title(c['round']) for c in q] == ['ROUND 1', 'ROUND 2', 'ROUND 3', 'ROUND 4', 'FINAL ROUND'], 'the titles count up and the last one is the final round')
check([LP.call(c['round']) for c in q] == ['Round one!', 'Round two!', 'Round three!', 'Round four!', 'The final round!'], 'the lines of the announcer'); check('round' not in P[0], 'the points that come in stay as they are')
check([c['id'] for c in LP.order(P, {})] == ['c0', 'c1', 'c2', 'c3', 'c4'], 'nothing is sure: the order of the film'); check(LP.order(P, {})[-1]['round']['final'], 'and still a final round')
check(LP.title(LP.order(P[:1], sure)[0]['round']) == 'ROUND 1', 'one clip alone is no final round')
two = LP.order(P[:2] + [{'file': 'x.mp4'}] + P[2:], sure); check([c.get('id') for c in two] == ['c0', 'c1', None, 'c3', 'c4', 'c2'] and [c['round']['n'] for c in two if c.get('round')] == [1, 2, 1, 2, 3], 'a second match has its own rounds')
check(LP.call({'n': 17, 'final': False}) == 'Round 17!', 'a round without a word for its number')


def segs(points, room=(2.0, 3.0), opening=True, tail=2.6):
    s = [('versus', {'kind': 'file', 'n': 230})] if opening else []
    for i, c in enumerate(points):
        s.append((f'point{i}', {'kind': 'clip', 't0': c['serve_t'] - 1.95, 't1': c['dead_t'] + tail, 'serve_t': c['serve_t'], 'dead': c['dead_t'], 'title': c['title'] or None, 'sub': None, 'round': c['round'], 'room': [c['serve_t'] - room[0], c['dead_t'] + room[1]]}))
    return s + [('outro', {'kind': 'card', 'dur': 5.0})]


# ---- the cuts, for tempos from slow to fast
for bpm in (80, 100, 118.3, 125, 140, 174):
    beat = 60 / bpm; S = segs(q); L = LP.lay(S, {'beat': beat}, None); C = [p for p in L['parts'] if p['kind'] == 'clip']
    check(LP.faults(L['parts']) == [], f'{bpm}: no fault, {LP.faults(L["parts"])}')
    for p in C:
        a, b = p['now']; s, d = p['film']['serve'], p['film']['dead']; k = (p['to'] / FPS - L['serve0']) / beat; m = (p['serve'] - L['serve0']) / beat
        check(abs(k - round(k)) * beat <= 0.5 / FPS + 1e-3, f'{bpm}: the end of {p["name"]} is on a beat'); check(abs(m - round(m)) * beat < 0.002, f'{bpm}: the serve of {p["name"]} is on a beat')
        check(a >= s - 2.0 and s - a >= LP.LEAD_MIN and b >= d + LP.TAIL_MIN and b <= d + 3.0, f'{bpm}: {p["name"]} moves only in the spare seconds'); check(abs((b - a) * FPS - (p['to'] - p['from'])) < 0.01, f'{bpm}: whole pictures')
    check(all(x['to'] == y['from'] for x, y in zip(L['parts'], L['parts'][1:])), 'the parts follow each other'); W = [d['look'] for _, d in S]
    check([w.get('wipe_out') for w in W] == ['round', 'round', 'round', 'round', 'final', None, None] and [w.get('wipe_in') for w in W] == [None, 'round', 'round', 'round', 'round', 'final', None], 'a wipe on each cut between moving parts, none to the end card')
    check(W[5]['title'] == {'head': 'FINAL ROUND', 'sub': 'LONG RALLY', 'final': True} and S[5][1]['title'] is None, 'the words of a clip stand under its round title, once')

# planted: each fault has a name
base = LP.lay(segs(q), {'beat': 0.48})['parts']; names = lambda parts: {f for f, _ in LP.faults(parts)}
X = copy.deepcopy(base); X[2]['now'][1] = X[2]['film']['dead'] - 0.5; check('cut_into_the_rally' in names(X), 'planted: a cut before the ball is dead')
X = copy.deepcopy(base); X[2]['now'][0] = X[2]['film']['serve'] - 0.4; check('cut_into_the_serve' in names(X), 'planted: a cut into the swing of the serve')
X = copy.deepcopy(base); X[2]['round'], X[3]['round'] = X[3]['round'], X[2]['round']; check(names(X) == {'title_on_the_wrong_clip'}, 'planted: two titles changed places')
X = copy.deepcopy(base); X[4]['round'] = dict(X[4]['round'], final=True); check('title_on_the_wrong_clip' in names(X), 'planted: two final rounds')
X = copy.deepcopy(base); X[3].update(off_beat_s=0.1, on_beat=False); check('cut_off_the_beat' in names(X), 'planted: a cut 0.1 s off the beat')
# clips with little room, a serve before the clip, the next serve near
T = segs(q, room=(1.0, 0.6), tail=0.6); L = LP.lay(T, {'beat': 0.48}); c = L['parts'][1]; check(c['now'][0] >= c['film']['serve'] - 1.95 - 1e-6 and c['now'][1] <= c['film']['dead'] + 0.61, 'no room: the clip keeps its own cuts'); check('cut_into_the_rally' not in names(L['parts']), 'and it does not end before its ball is dead')
T = segs(q, room=(2.0, 1.4)); L = LP.lay(T, {'beat': 0.48}); check(names(L['parts']) == set() and all(p['now'][1] >= p['film']['dead'] + 0.7 for p in L['parts'] if p['kind'] == 'clip'), f'a film that ends 1.4 s after the ball: a shorter hold, on a beat: {LP.faults(L["parts"])}')
T = segs(q); T[2][1]['next_serve_t'] = T[2][1]['dead'] + 3.0; b = LP.lay(T, {'beat': 0.48})['parts'][2]['now'][1]; check(b <= T[2][1]['dead'] + 2.0 + 1e-6, 'a clip never reaches the next serve')
T = segs(q); T[1][1].update(t0=10.0, serve_t=0.0); L = LP.lay(T, {'beat': 0.48}); check('serve' not in L['parts'][1] and L['parts'][1]['now'][0] == 10.0, 'a clip that starts late in its rally keeps its start')
T = segs(q); T.insert(2, ('replay0', {'kind': 'replay', 't0': 5.0, 't1': 7.7, 'speed': 0.5})); L = LP.lay(T, {'beat': 0.48}); check(L['parts'][2]['on_beat'] and abs((T[2][1]['t1'] - 5.0) * 2 * FPS - T[2][1]['look']['n']) < 0.01, 'a replay ends on a beat'); check(names(L['parts']) == set(), 'and the clips after it are on the beat')
T = segs(q, tail=6.0, room=(2.0, 8.0)); check(LP.lay(T, {'beat': 0.48})['parts'][1]['now'][1] <= T[1][1]['dead'] + LP.TAIL_MAX + 0.25, 'no long wait after the dead ball')
T = segs(q); T.insert(-1, ('card', {'kind': 'stats_card'})); L = LP.lay(T, {'beat': 0.48}); check(len(L['parts']) == len(T) and all('look' in d for _, d in T), 'a card of numbers has no length in the plan')

# ---- the music
low = np.full(400, -12.0); low[96:144] = -13; low[132:144] = -25; low[142] = -11; low[144:260] = -7; low[200:204] = -14; low[320:336] = -22; low[336:] = -7
check(LM.drops(low) == [144, 336], f'the bass comes in twice; a pick-up beat and a stop of one bar are no drops: {LM.drops(low)}'); check(LM.drops(np.full(400, -7.0)) == [], 'a flat track has no drop')
G = {'beat': 0.5, 'first': 0.0, 'drop': 72.0, 'drop2': 168.0, 'loop': [72.0, 152.0], 'end': 200.0}
for last, dur in ((140.0, 175.0), (12.0, 60.0), (300.0, 400.0)):
    p = LM.pieces(G, 9.6, last, dur); check(abs(sum(x[2] for x in p) - dur) < 1e-4 and p[0][0] == 0, 'the music has no hole'); check(all(abs(a[0] + a[2] - b[0]) < 1e-4 for a, b in zip(p, p[1:])), 'one piece after the other')
    track = lambda t: next(f + t - a for a, f, m in reversed(p) if a <= t + 1e-6); check(abs(track(9.6) - 72.0) < 1e-4, 'the drop is on the first serve'); check(abs(track(last) - 168.0) < 1e-4 or last == 12.0, 'the second drop is on the last serve')
    check(all(f >= 0 and f + m <= 200.0 + 1e-6 for _, f, m in p), 'only what the track has'); check(all(abs((f - a) / 0.5 - round((f - a) / 0.5) - ((72.0 - 9.6) / 0.5 - round((72.0 - 9.6) / 0.5))) < 1e-3 for a, f, _ in p if a < last - 4.1), 'every join is on a beat')
check(LM.pieces(dict(G, drop=6.0), 9.6, None, 50.0)[0] == (3.6, 0.0, 6.0), 'a track with a short start begins later, and its drop is still on the serve')

# ---- the words of the opening
M = {'title_a': 'Nora & Emil', 'title_b': 'Tom & Nadia', 'venue': 'Center Court'}; W = FO.words_of(M, '2026-12-19T17:20:33+0700')
check(W['named'] and W['a'] == 'NORA & EMIL' and W['hour'] == '19 DEC  17:20' and W['day'] == ['SATURDAY', 'NIGHT'], f'the day and the hour are those at the court: {W}'); check([s for _, s in W['say']] == ['Saturday night!', 'At Center Court!', 'Nora and Emil, together!', 'Versus! Tom and Nadia!', 'Game on!'], 'the lines'); check([s for _, s in FO.words_of({'title_a': 'Nora&Emil', 'title_b': 'ณัฐ & Ada'}, '')['say']][-3:] == ['Nora and Emil, together!', 'Versus!', 'Game on!'] and FO.words_of({'title_a': 'The Smashers', 'title_b': 'The Lobs'}, '')['say'][1][1] == 'The Smashers!', 'a team name is said alone')
for bad in ({}, {'title_a': 'Nora & Emil'}, {'title_a': 'Player 1 & Player 2', 'title_b': 'Player 3 & Player 4'}, {'title_a': 'Team A', 'title_b': 'Team B'}, {'names': {'0': 'Nora', '1': '', '2': 'Tom', '3': 'Emil'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}, {'title_a': 'Unknown', 'title_b': 'Opponents'}):
    w = FO.words_of(bad, ''); check(not w['named'] and (w['a'], w['b']) == ('ONE COURT', 'TWO TEAMS') and not any(x in str(w).upper() for x in ('PLAYER', 'NORA', 'TEAM A', 'UNKNOWN', 'OPPONENT')), f'names shown when the match has none: {bad} -> {w}')
check(FO.pairs_of({'names': {'0': 'Nora', '1': 'Emil', '2': 'Tom', '3': 'Ada'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}) == ['Nora & Emil', 'Tom & Ada'], 'the names of the players make the pairs'); check(FO.pairs_of({'title_a': 'The Teamsters', 'title_b': 'Paired Up'}) == ['The Teamsters', 'Paired Up'], 'a team name that only looks like a stand-in stays')
check(FO.when('yesterday') is None and FO.when(None) is None and FO.words_of({}, '')['hour'] == '', 'no time of the film: no day and no hour'); check(FO.two_lines('NORA & EMIL') == ['NORA &', 'EMIL'] and FO.two_lines('ONE COURT') == ['ONE', 'COURT'] and FO.two_lines('NEMIL') == ['NEMIL'], 'two lines')
check(not any('ณ' in s for _, s in FO.words_of({'title_a': 'ณัฐ & Emil', 'title_b': 'Tom & Ada'}, '')['say']), 'a name in letters that the voice cannot read is shown and not said')
for b in (0.333, 0.48, 0.6, 0.75): check(5.2 <= 16 * FO.beats(b) <= 9.8 and (FO.beats(b) / b in (0.5, 1, 2)), f'the card fits a beat of {b} s')

# ---- the wipe covers the whole picture on the cut, and is gone at both of its ends
for OW, OH in ((1920, 1080), (1080, 1920)):
    w, _, lean = LD.wipe_size(OW, OH); x = lambda part, i: eval(LD.wipe_x(part, OW, w, 1, 300).replace('n', str(i)))
    check(all(x(p, i) + lean <= 0 and x(p, i) + w - lean >= OW for p, i in (('out', 299), ('in', 0))), 'nothing of the film shows on the two pictures at the cut'); check(x('out', 300 - LD.HALF) + w < OW * 0.25 and x('in', LD.HALF - 1) > OW * 0.75, 'it comes from the left and leaves to the right')
    xs = [x('out', i) for i in range(300 - LD.HALF, 300)] + [x('in', i) for i in range(LD.HALF)]; check(np.ptp(np.diff(xs)) < 0.2 + 1e-9, 'it moves evenly over the cut')
print(f'ok {n[0]} checks')
