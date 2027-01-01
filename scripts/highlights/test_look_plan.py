"""The rules of the look of an automatic reel (look_plan.py, look_music.py, look_place.py, the words of fight_open.py, the size of a round title, the verdicts of
look_checks.py), on made-up numbers, with planted faults. It needs numpy, scipy, opencv, pillow and soundfile, and no ffmpeg. A Python without them leaves everything out,
and says so in its line: tests/highlights-python-ci.test.ts reads that line.
run: python scripts/highlights/test_look_plan.py"""
import atexit, copy, io, json, math, os, shutil, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
try: import cv2, numpy as np, PIL, scipy.signal, soundfile          # noqa: F401
except ImportError as e: print(f'ok 0 checks, WITHOUT {e.name}: the look of the reel was not checked'); sys.exit(0)
if not os.path.exists(os.path.join(os.environ.get('HL_HOME') or '/nowhere', 'fonts', 'BarlowCondensed-ExtraBoldItalic.ttf')):          # the font of the app stands in for the house font: the rules are the same
    T = tempfile.mkdtemp(prefix='look-plan-'); atexit.register(shutil.rmtree, T, True); os.makedirs(f'{T}/fonts'); os.environ['HL_HOME'] = T
    for w in ('Bold', 'ExtraBold', 'ExtraBoldItalic', 'Medium', 'SemiBold'): os.symlink(os.path.join(HERE, '../../src/lib/og/fonts/Inter-ExtraBold.ttf'), f'{T}/fonts/BarlowCondensed-{w}.ttf')
import fight_open as FO, look_checks as LC, look_draw as LD, look_mix as LX, look_music as LM, look_place as PL, look_plan as LP, reel_checks as RC, round_title as RT, script_fonts as SF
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

own = segs(q); own[0][1]['own_end'] = True; LP.lay(own, {'beat': 0.5}, None); W = [d['look'] for _, d in own]
check([w.get('wipe_out') for w in W] == [None, 'round', 'round', 'round', 'final', None, None] and [w.get('wipe_in') for w in W] == [None, None, 'round', 'round', 'round', 'final', None], 'an opening that ends in its own flash goes straight into the first rally; the other wipes stay')
V_, A_ = {'duration': '10.0', 'start_time': '0.0'}, {'duration': '9.5', 'start_time': '0.0'}; check(LC.apart(V_, A_) == -0.5 and LC.apart(V_, dict(A_, start_time='0.5')) == 0, 'how much earlier the sound ends')
try: LC.apart(V_, {}); known = True
except LC.Lost: known = False
check(not known, 'a file that does not say its length is not judged')

# planted: each fault has a name
base = LP.lay(segs(q), {'beat': 0.48})['parts']; names = lambda parts: {f for f, _ in LP.faults(parts)}
X = copy.deepcopy(base); X[2]['now'][1] = X[2]['film']['dead'] - 0.5; check('cut_into_the_rally' in names(X), 'planted: a cut before the ball is dead')
X = copy.deepcopy(base); X[2]['now'][0] = X[2]['film']['serve'] - 0.4; check('cut_into_the_serve' in names(X), 'planted: a cut into the swing of the serve')
X = copy.deepcopy(base); X[2]['round'], X[3]['round'] = X[3]['round'], X[2]['round']; check(names(X) == {'title_on_the_wrong_clip'}, 'planted: two titles changed places')
X = copy.deepcopy(base); X[4]['round'] = dict(X[4]['round'], final=True); check('title_on_the_wrong_clip' in names(X), 'planted: two final rounds')
X = copy.deepcopy(base); X[3].update(off_beat_s=0.1, on_beat=False); check('cut_off_the_beat' in names(X), 'planted: a cut 0.1 s off the beat')
X = copy.deepcopy(base); X[0].update(off_beat_s=0.1, on_beat=False); check(names(X) == {'cut_off_the_beat'}, 'planted: the opening ends off the beat')
X = copy.deepcopy(base); X[2]['now'][1] = X[2]['film']['dead'] - 0.006; X[2]['was'][1] = X[2]['now'][1]; X[2]['film']['until'] = X[2]['now'][1]; check('cut_into_the_rally' in names(X), 'planted: 6 ms before the ball is dead')
# the tightest film: the next serve, or the end of the clip, comes at the dead ball. The cut is never before it, on any place of the grid of pictures
for k in range(60):
    d = 22.0 + k * 0.0017; one = [('versus', {'kind': 'file', 'n': 230}), ('point0', {'kind': 'clip', 't0': 8.05, 't1': d + 0.2, 'serve_t': 10.0, 'dead': d, 'title': None, 'sub': None, 'room': [8.0, d + 0.2], 'next_serve_t': d + 0.5, 'round': {'n': 1, 'of': 1, 'final': False}})]
    q1 = LP.lay(one, {'beat': 0.48})['parts'][1]; check(q1['now'][1] >= d - 1e-4 and q1['now'][1] < d + 2 / FPS, f"the end {q1['now'][1]} is before the dead ball at {d}")
# the next serve 0.5 s after the dead ball: the cut that lay() gives is the best there is, so it is no fault; one that is before the dead ball still is
tight = [('versus', {'kind': 'file', 'n': 230}), ('point0', {'kind': 'clip', 't0': 8.05, 't1': 24.6, 'serve_t': 10.0, 'dead': 22.0, 'title': None, 'sub': None, 'room': [8.0, 25.0], 'next_serve_t': 22.5, 'round': {'n': 1, 'of': 1, 'final': False}})]
q1 = LP.lay(tight, {'beat': 0.48})['parts']; check(22.0 <= q1[1]['now'][1] < 22.07 and q1[1]['film']['until'] == 21.5 and names(q1) == {'cut_off_the_beat'}, f'the next serve is near, and no beat falls before it: {q1[1]} {LP.faults(q1)}')
X = copy.deepcopy(q1); X[1]['now'][1] = 21.95; check('cut_into_the_rally' in names(X), 'planted: before the dead ball, and the next serve is near'); X = copy.deepcopy(base); X[2]['now'][1] = X[2]['film']['dead'] + 0.3; check(names(X) == {'cut_into_the_rally'}, 'planted: no hold after the ball where the film has room for it')
# clips with little room, a serve before the clip, the next serve near
T = segs(q, room=(1.0, 0.6), tail=0.6); L = LP.lay(T, {'beat': 0.48}); c = L['parts'][1]; check(c['now'][0] >= c['film']['serve'] - 1.95 - 1e-6 and c['now'][1] <= c['film']['dead'] + 0.61, 'no room: the clip keeps its own cuts'); check('cut_into_the_rally' not in names(L['parts']), 'and it does not end before its ball is dead')
T = segs(q, room=(2.0, 1.4)); L = LP.lay(T, {'beat': 0.48}); check(names(L['parts']) == set() and all(p['now'][1] >= p['film']['dead'] + 0.7 for p in L['parts'] if p['kind'] == 'clip'), f'a film that ends 1.4 s after the ball: a shorter hold, on a beat: {LP.faults(L["parts"])}')
T = segs(q); T[2][1]['next_serve_t'] = T[2][1]['dead'] + 3.0; b = LP.lay(T, {'beat': 0.48})['parts'][2]['now'][1]; check(b <= T[2][1]['dead'] + 2.0 + 1e-6, 'a clip never reaches the next serve')
T = segs(q); T[1][1].update(t0=10.0, serve_t=0.0); L = LP.lay(T, {'beat': 0.48}); check('serve' not in L['parts'][1] and L['parts'][1]['now'][0] == 10.0, 'a clip that starts late in its rally keeps its start')
T = segs(q); T.insert(2, ('replay0', {'kind': 'replay', 't0': 5.0, 't1': 7.7, 'speed': 0.5})); L = LP.lay(T, {'beat': 0.48}); check(L['parts'][2]['on_beat'] and abs((T[2][1]['t1'] - 5.0) * 2 * FPS - T[2][1]['look']['n']) < 0.01, 'a replay ends on a beat'); check(names(L['parts']) == set(), 'and the clips after it are on the beat')
# a replay on the ball ends with the rally: its start goes to the beat, and not into a shot (`start_room`); without a beat in that room it is as long as it was
for room in ((4.4, 5.35), (4.95, 5.35), (4.4, 5.05), (4.99, 5.01)):
    T = segs(q); r = {'kind': 'replay', 'on': 'ball', 't0': 5.0, 't1': 7.7, 'speed': 0.5, 'start_room': list(room)}; T.insert(2, ('replay0', r)); L = LP.lay(T, {'beat': 0.48}); part = L['parts'][2]
    check(r['t1'] == 7.7 and room[0] - 0.006 <= r['t0'] <= room[1] + 0.006 and abs((r['t1'] - r['t0']) * 2 * FPS - r['look']['n']) < 0.01, ('the end stays, and the start is in its room', room, r)); check(part['on_beat'] == (room != (4.99, 5.01)), ('on a beat when there is one', room, part))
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
for s0 in (9.6, 9.73, 11.0, 7.68):                   # an early drop and an opening of any length: each place of the track before the serve is as many beats from the drop as the reel is from the serve
    q = [(t, f) for t, f, n in LM.pieces(dict(G, drop=6.0), s0, None, 50.0) if t < s0 - 1e-6]; w = [((s0 - t) - (6.0 - f)) / G['beat'] for t, f in q]; check(q and all(abs(v - round(v)) < 1e-3 for v in w), f'the bars before the drop are on its beat: {s0} {w}')
p = LM.pieces(dict(G, drop=6.0), 9.6, None, 50.0); check(p[0][0] == 0 and abs(next(f + 9.6 - a for a, f, m in reversed(p) if a <= 9.6 + 1e-6) - 6.0) < 1e-4, 'a drop that comes too soon for the opening is on the serve all the same, and the bars before it go round: no silence')


def whole(g, serve0, last, dur, name):
    """No hole, nothing outside the track, and it ends."""
    p, how = LM.lay(g, serve0, last, dur); end = max(float(g.get('seconds') or 0), float(g.get('end') or 0)); check(how and len(p) < LM.STEPS, f'{name}: it says how the music is laid: {how}')
    if p: check(p[0][0] == 0 and abs(p[-1][0] + p[-1][2] - dur) < 1e-3 and all(abs(a[0] + a[2] - b[0]) < 1e-4 for a, b in zip(p, p[1:])), f'{name}: a hole in the music: {p[:4]} ... {p[-2:]} of {dur}'); check(all(f >= -1e-6 and f + m <= end + 1e-3 for _, f, m in p), f'{name}: more than the track has: {p}')
    return p, how


# every length of loop, also those that went round for ever: nothing between two drops, an end before its start, no length at all
for name, g in {'nothing in the loop': dict(G, loop=[72.0, 72.0]), 'the loop ends before it starts': dict(G, loop=[72.0, 60.0]), 'no loop': {k: v for k, v in G.items() if k != 'loop'}, 'a track of 10 s': {'beat': 0.5, 'first': 0.0, 'drop': 10.0, 'drop2': 10.0, 'loop': [10.0, 10.0], 'end': 10.0},
                'a track of 5 s': {'beat': 0.5, 'first': 0.4, 'drop': 0.4, 'drop2': 0.4, 'loop': [0.4, 0.4], 'end': 4.9, 'seconds': 5.0}, 'a drop at the end': dict(G, drop=199.5, drop2=199.5, loop=[199.5, 200.0]), 'a drop before the track': dict(G, drop=-4.0), 'a second drop with nothing after it': dict(G, drop2=199.0),
                'a second drop at the start': dict(G, drop2=0.0), 'no beat to hear': dict(G, clear=3.0, seconds=200.0), 'no tempo': dict(G, beat=0.0, seconds=200.0), 'a tempo that is no number': dict(G, beat=float('nan'), seconds=200.0), 'no grid': {'file': 'x', 'seconds': 30.0}}.items():
    for a, b, dur in ((9.6, 140.0, 175.0), (9.6, None, 30.0), (0.0, 20.0, 40.0), (9.6, 12.0, 14.0), (60.0, 30.0, 20.0)): p, how = whole(g, a, b, dur, name); check(p, f'{name}: there is music')
    if name in ('no beat to hear', 'no tempo', 'a tempo that is no number', 'no grid'): check(how.startswith('the plain track, from its start'), f'{name}: {how}')
    if name.startswith('a track of 5') or name.startswith('a track of 10'): check('short' in how, f'{name}: {how}')
check(LM.lay({}, 9.6, 140.0, 175.0)[0] == [] and LM.lay({}, 9.6, 140.0, 175.0)[1].startswith('no music') and LM.lay(G, 9.6, 140.0, 0.0)[0] == [] and LM.lay(G, 9.6, None, -3.0)[0] == [], 'no track, or a reel of no length: no music, and no error')
check(LM.lay(G, 9.6, 140.0, 175.0)[1] == 'the first drop on the first serve, the second drop on the last one', 'a good track keeps both of its drops')


def made(secs, bpm=None, first_drop=0, seed=1, quiet=False):
    """A made-up track: a click on each beat and the bass from a beat on; without a tempo it is noise, or silence."""
    t = np.arange(int(secs * LM.SR)) / LM.SR
    if quiet: return np.zeros(len(t), np.float32)
    if not bpm: return (np.random.default_rng(seed).standard_normal(len(t)) * 0.2).astype(np.float32)
    b = 60 / bpm; k = np.floor(t / b); ph = t - k * b; bass = (k >= first_drop) & ((k < first_drop + 88) | (k >= first_drop + 96)); return (np.sin(2 * np.pi * 1800 * t) * np.exp(-ph * 60) * 0.1 + bass * np.sin(2 * np.pi * 62 * ph) * np.exp(-ph * 9) * 0.6).astype(np.float32)


keep = LM.decode; TR = {'5s': made(5), '10s': made(10, 120), 'noise': made(60), 'silence': made(60, quiet=True), 'nothing': made(0.3), 'good': made(120, 125, 32), 'other tempo': made(120, 95, 32)}; LM.decode = lambda f, sr, ch: TR[f]
for name in TR:
    g = LM.grid(name, 125.0, 4.0); p, how = whole(g, 9.6, 150.0, 190.0, name); json.dumps(g, default=float)
    check(bool(p) == (name != 'nothing'), f'{name}: {how}'); check((LM.usable(g) == '') == (name in ('good', 'other tempo', '10s')), f"{name}: is its beat clear? {g['clear']} {LM.usable(g)}")
    if name in ('good', 'other tempo'): check(abs(g['bpm'] - (125 if name == 'good' else 95)) < 0.05 and abs(g['drop'] - 32 * 60 / g['bpm']) < 0.05, f'{name}: its beat and its drop: {g}')
LM.decode = keep
# the mix keeps the track of the cuts
check(LX.track_grid({'grid': {'file': 'trial/c.mp3', 'beat': 0.5}}, '/vol/assets/trial/c.mp3')['beat'] == 0.5, 'the track of the cuts, also from a folder')
try: LX.track_grid({'grid': {'file': 'a.mp3', 'beat': 0.5}}, '/x/b.mp3'); said = ''
except SystemExit as e: said = str(e)
check('a.mp3' in said and 'b.mp3' in said and 'make the plan again' in said, f'planted: another track under cuts that are on the beat of the first one: {said}')
keep = LM.grid, LM.decode; LM.grid = lambda *a: (_ for _ in ()).throw(ValueError('no beat')); LM.decode = lambda f, sr, ch: np.zeros(8000 * 30, np.float32); g = LX.track_grid({}, '/x/b.mp3'); LM.grid, LM.decode = keep
check(LM.lay(g, 9.6, 140.0, 175.0)[1].startswith('the plain track') and len(LM.lay(g, 9.6, 140.0, 175.0)[0]) == 6, 'a plan without a grid and a track without a beat: the plain track, again and again')
check([LX.near(t, [(5.0, 6.0)]) for t in (4.5, 4.7, 5.5, 6.3, 6.5)] == [False, True, True, True, False], 'a hit within 0.4 s of a line is a hit by the voice')

# ---- the words of the opening
M = {'title_a': 'Nora & Emil', 'title_b': 'Tom & Nadia', 'venue': 'Center Court'}; W = FO.words_of(M, '2026-12-19T17:20:33+0700')
check(W['named'] and W['a'] == 'NORA & EMIL' and W['hour'] == '19 DEC  17:20' and W['day'] == ['SATURDAY', 'NIGHT'], f'the day and the hour are those at the court: {W}'); check([s for _, s in W['say']] == ['Saturday night!', 'At Center Court!', 'Nora and Emil, together!', 'Versus! Tom and Nadia!', 'Game on!'], 'the lines'); check([s for _, s in FO.words_of({'title_a': 'Nora&Emil', 'title_b': 'ณัฐ & Ada'}, '')['say']][-3:] == ['Nora and Emil, together!', 'Versus! Ada, and partner!', 'Game on!'] and FO.words_of({'title_a': 'The Smashers', 'title_b': 'The Lobs'}, '')['say'][1][1] == 'The Smashers!', 'a team name is said alone')
for bad in ({}, {'title_a': 'Nora & Emil'}, {'title_a': 'Player 1 & Player 2', 'title_b': 'Player 3 & Player 4'}, {'title_a': 'Team A', 'title_b': 'Team B'}, {'names': {'0': 'Nora', '1': '', '2': 'Tom', '3': 'Emil'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}, {'title_a': 'Unknown', 'title_b': 'TBD'}, {'title_a': 'Player 1 AND Player 2', 'title_b': 'player 3 And player 4'}, {'title_a': 'Nora AND Player', 'title_b': 'Tom and Ada'}, {'title_a': 'Team Blue', 'title_b': 'Team Red'}, {'title_a': 'Pair A', 'title_b': 'Pair B'}, {'title_a': '?', 'title_b': 'Tom & Ada'}):
    w = FO.words_of(bad, ''); check(not w['named'] and (w['a'], w['b']) == ('ONE COURT', 'TWO TEAMS') and not any(x in str(w).upper() for x in ('PLAYER', 'NORA', 'TEAM A', 'UNKNOWN', 'PAIR', 'TEAM BLUE', 'TOM')), f'names shown when the match has none: {bad} -> {w}')
check(FO.pairs_of({'names': {'0': 'Nora', '1': 'Emil', '2': 'Tom', '3': 'Ada'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}) == ['Nora & Emil', 'Tom & Ada'], 'the names of the players make the pairs'); check(FO.pairs_of({'title_a': 'The Teamsters', 'title_b': 'Paired Up'}) == ['The Teamsters', 'Paired Up'], 'a team name that only looks like a stand-in stays')
check(FO.when('yesterday') is None and FO.when(None) is None and FO.words_of({}, '')['hour'] == '', 'no time of the film: no day and no hour'); check(FO.two_lines('NORA & EMIL') == ['NORA &', 'EMIL'] and FO.two_lines('ONE COURT') == ['ONE', 'COURT'] and FO.two_lines('NEMIL') == ['NEMIL'], 'two lines')
check(not any('ณ' in s for _, s in FO.words_of({'title_a': 'ณัฐ & Emil', 'title_b': 'Tom & Ada'}, '')['say']), 'a name in letters that the voice cannot read is shown and not said')
for b in (0.333, 0.48, 0.6, 0.75): check(5.2 <= 16 * FO.beats(b) <= 9.8 and (FO.beats(b) / b in (0.5, 1, 2)), f'the card fits a beat of {b} s')

check(FO.pairs_of({'title_a': 'White', 'title_b': 'Black'}) == ['White', 'Black'] and FO.pairs_of({'title_a': 'Nora AND Emil', 'title_b': 'Tom and Ada'}) == ['Nora AND Emil', 'Tom and Ada'], 'one word can be a name, and capitals change nothing')
check(all(map(FO.stand_in, ('', None, '?', 'Player', 'player 12', 'PLAYER_3', 'Team A', 'team b', 'Team 2', 'Team White', 'pair b', 'Unknown', 'tbd'))) and not any(map(FO.stand_in, ('White', 'Black', 'Teamo', 'Players', 'Pat Player', 'Team Rocket', 'Opponents', 'A'))), 'the words that stand for nobody, and those that can be somebody')
check(FO.pairs_of({'names': {'0': 'Ana', '2': 'Bo', '3': 'Cy'}, 'team': {'0': 0, '2': 1, '3': 1}}) is None and FO.pairs_of({'names': {'0': 'Ana', '1': 'Di', '2': 'Bo'}, 'team': {'0': 0, '1': 0, '2': 1}}) is None, 'three of the four names are no two pairs')

# ---- a name or a place that a font cannot draw, in this order: without the sign, the stand-in of its side, the card without names
# a font of the cloud image has some of these signs, and the card then rightly draws them: here only the fonts count that have none of them, on every machine
every = list(SF.FALLBACKS); SF.FALLBACKS[:] = [(p, i) for p, i in every if os.path.exists(p) and not set(map(ord, '🎾🔥⚡🏆')) & SF.cmap(p, i)]
W = FO.words_of({'title_a': 'Nora 🎾 & Emil 🔥', 'title_b': 'Zoë ⚡ & Çağla', 'venue': 'Club 🏆 Nine'}, ''); check((W['a'], W['b'], W['place']) == ('NORA & EMIL', 'ZOË & ÇAĞLA', 'CLUB NINE') and W['named'] and len(W['left_out']) == 3, f'an emoji goes, the name with its accents stays: {W}')
W = FO.words_of({'title_a': '🎾🔥 & ⚡', 'title_b': 'Tom & Ada', 'venue': '🏆'}, ''); check((W['a'], W['b'], W['place']) == ('THE OTHER PAIR', 'TOM & ADA', '') and W['named'], f'a pair of signs only gets its stand-in, and a place of signs is left out: {W}')
W = FO.words_of({'title_a': '🎾 & Emil', 'title_b': '🔥 & Ada'}, ''); check((W['a'], W['b'], W['named']) == ('ONE COURT', 'TWO TEAMS', False), f'half a pair is no pair, and with no pair left the card has no names: {W}')
SF.FALLBACKS[:] = every
check(FO.words_of({'title_a': 'Nora & Emil', 'title_b': 'Tom & Ada', 'venue': 'Nine'}, '', names=False)['named'] is False and 'NINE' not in str(FO.words_of({'title_a': 'Nora & Emil', 'title_b': 'Tom & Ada', 'venue': 'Nine'}, '', names=False)).upper(), 'NAMES=0: nothing of the match data')
house = f"{os.environ['HL_HOME']}/fonts/BarlowCondensed-ExtraBoldItalic.ttf"; keep = list(SF.FALLBACKS); SF.FALLBACKS[:] = []; W = FO.words_of({'title_a': 'ณัฐ & สมชาย', 'title_b': 'Tom & Ada'}, ''); SF.FALLBACKS[:] = keep
check((W['a'], W['b']) == ('THE OTHER PAIR', 'TOM & ADA') and W['left_out'] == ['ณัฐ & สมชาย'], f'a machine without the font of a name: the stand-in, no error, and the result says it: {W}'); check(SF.drawable('ณัฐ', house, []) == '' and SF.drawable('Nora', house, []) == 'Nora', 'a letter is never taken out of a name')
if any(os.path.exists(f) for f, _ in SF.FALLBACKS):
    W = FO.words_of({'title_a': 'ณัฐ & สมชาย', 'title_b': 'Иван & Пётр'}, ''); check((W['a'], W['b']) == ('ณัฐ & สมชาย', 'ИВАН & ПЁТР') and W['left_out'] == [], f'Thai and Cyrillic names are drawn: {W}'); check([s for _, s in W['say']][-3:] == ['The first pair!', 'Versus! The second pair!', 'Game on!'], f"and the line is said without the names: {W['say']}")
    for t in ('ณัฐ & สมชาย', 'ИВАН & ПЁТР', 'NORA & ZOË'):       # real letters, and not the box of a sign that the font does not have
        cv = FO.fit_slab(t, 100, 900, FO.INK, FO.WHITE); f, i = SF.pick(t, house); check(cv.w > 100 and SF.missing(f, t, i) == [], (t, f))
W = FO.words_of({'title_a': 'ณัฐ & Ada', 'title_b': 'Tom & Ben', 'venue': 'สนาม'}, ''); check([s for _, s in W['say'][1:3]] == ['At the court!', 'Ada, and partner!'] or W['place'] == '' or W['a'] == 'THE OTHER PAIR', f"a name that the voice cannot say is left out, the line is not: {W['say']}")
V = np.zeros(48000 * 6); real = FO.said; FO.said = lambda text, models, cache=None: None if 'Nora' in text else np.sin(np.arange(24000) / 20.0) * 0.3
got = FO.speech(np.ones(48000 * 6) * 1e-3, V, [(0, 'Nora and Emil, together!'), (48000, 'Game on!')], {'Nora and Emil, together!': 'The first pair!'}, '', None); FO.said = real; check([q['text'] for q in got] == ['The first pair!', 'Game on!'] and got[0]['to'] <= got[1]['from'], f'the voice stops on a name: its line comes without the name: {got}')
# without names the two lines have the ball between them, and VS only when there are two pairs
for named, m in ((False, {}), (True, {'title_a': 'Nora & Emil', 'title_b': 'Tom & Ada'})):
    c = FO.Card(FO.words_of(m, ''), 1920, 1080, 0.48, None); check((c.middle()[0] is c.vs) == named, 'VS only between two names')

for m in ({}, {'title_a': 'Nora & Emil', 'title_b': 'Tom & Ada'}):          # the net ends on the tape: no white bar over and under the mark
    c = FO.Card(FO.words_of(m, ''), 1080, 1920, 0.48, None); low = c.frame(13.3 * 0.48)[c.band + 24:]; row = lambda y: int((low[y].min(-1) > 150).sum()); check(row(4) < 20 and row(len(low) - 6) < 20, ('white over or under the mark', row(4), row(len(low) - 6)))

# ---- a round title fits its picture, whatever its words are
for room in (1920, 1080):
    for head, sub in (('ROUND 1', None), ('FINAL ROUND', None), ('FINAL ROUND', 'LONG RALLY'), ('ROUND 116', 'THE LONGEST RALLY OF THE WHOLE EVENING AND ONE MORE'), ('THE VERY LAST ROUND OF THIS MATCH', None)):
        for dx in (0, 60) if room == 1920 else (0,):
            T = RT.Title(head, sub, head.startswith('FINAL'), room=room, dx=dx); lo = hi = None
            for i in range(9 if not sub else 18, 41): x = np.where(np.array(T.frame(i / FPS))[..., 3].max(0) > 20)[0]; lo, hi = min(x.min(), lo if lo is not None else 9999), max(x.max(), hi or 0)
            side = (RT.BAND_W - room) / 2; b = T.box(); check(lo / T.K - side >= RT.MARGIN - 2 and room - (hi / T.K - side) >= RT.MARGIN - 2, f'{head} | {sub} on {room}: drawn from {lo / T.K - side:.0f} to {hi / T.K - side:.0f}'); check(b[0] + 960 <= lo / T.K + 2 and b[2] + 960 >= hi / T.K - 2, 'and its box has all of it')

# ---- the place of a title: no player and not the ball under it
fr = list(range(0, 200)); CT = {'FAR_TOP_Y': 330, 'NET_FOOT_Y': 470, 'FAR_L0': 700, 'FAR_R0': 1220, 'FAR_H0': 80}; TT = {'head': 'ROUND 1', 'sub': '', 'final': False}
def film(top, x=900): return {'t0': 0.0, 'fps': FPS, 'players': {'2': {'f': fr, 'box': [[x, top, x + 40, top + 100]] * 200}, '3': {'f': fr, 'box': [[x + 200, top, x + 240, top + 100]] * 200}, '0': {'f': fr, 'box': [[700, 560, 830, 900]] * 200}}}
def over(p, top, x=900, tall=False): b = RT.Title(TT['head'], None, False, z=p['z'], dx=p['dx'], room=p['room']).box(); return p['y'] + b[3] > top and p['y'] + b[1] < top + 100 and any(960 + p['dx'] + b[0] < q + 40 and 960 + p['dx'] + b[2] > q for q in (x, x + 200))
for top in (370, 330, 290, 260, 200, 120):          # the far players, lower and higher in the picture
    p = PL.place(film(top), CT, None, 0.0, TT, False); check(p['clear'] and not over(p, top), f'far heads at {top}: the title is at {p}')
check(PL.place(film(370), CT, None, 0.0, TT, False)['z'] == 1.0 and abs(PL.place(film(370), CT, None, 0.0, TT, False)['y'] - 100) <= 12, 'nothing in the way: its full size, near the usual place'); check(over({'y': 100, 'z': 1.0, 'dx': 0, 'room': 1920}, 260), 'planted: the fixed place of before covers these players')
ball = ([{'pts': [[i, 1000.0, 180.0] for i in range(60)]}], 0.0, FPS); p, q = PL.place(film(370), CT, None, 0.0, TT, False), PL.place(film(370), CT, ball, 0.0, TT, False); b = RT.Title(TT['head'], None, False, z=q['z'], dx=q['dx']).box()
check((q['y'], q['dx'], q['z']) != (p['y'], p['dx'], p['z']) and not (q['y'] + b[1] < 180 < q['y'] + b[3] and 960 + q['dx'] + b[0] < 1000 < 960 + q['dx'] + b[2]), f'the ball flies where the title was: it goes away: {p} {q}')
check(PL.place({'t0': 0.0, 'fps': FPS, 'players': {}}, CT, None, 0.0, TT, False)['clear'], 'no player was found: it keeps away from the far court'); p = PL.place(film(370), CT, None, 0.0, dict(TT, head='FINAL ROUND', final=True), True); check(p['room'] == 1080 and p['clear'] and p['z'] < 1, f'the tall reel: {p}')
full = {'t0': 0.0, 'fps': FPS, 'players': {str(i): {'f': fr, 'box': [[i * 200, 0, i * 200 + 190, 1080]] * 200} for i in range(10)}}; p = PL.place(full, CT, None, 0.0, TT, False); check(p['clear'] is False, f'players everywhere: a place all the same, and it says that it is not clear: {p}')
# a far player that the tracker lost: the title stays off the far court. A line of the court at 0, the edge of the picture, is a line too
top_of = lambda p: p['y'] + RT.Title(TT['head'], None, False, z=p['z'], dx=p['dx'], room=p['room']).box()[3]; none = {'t0': 0.0, 'fps': FPS, 'players': {}}; one = {'t0': 0.0, 'fps': FPS, 'players': {'2': film(330, 100)['players']['2']}}          # one far player, at the side and lower
for low, track_ in ((230, none), (230, one), (190, none)):
    C2 = dict(CT, FAR_TOP_Y=low + 104); p, q = PL.place(track_, C2, None, 0.0, TT, False), PL.place(track_, None, None, 0.0, TT, False); check(p['clear'] and top_of(p) <= low < top_of(PL.place(none, None, None, 0.0, TT, False)), f'the court from {low}: the title ends at {top_of(p)}, and without a court at {top_of(q)}')
for k in ('FAR_L0', 'FAR_TOP_Y'): C2 = dict(CT, **{'FAR_TOP_Y': 334, k: 0}); rows = PL.in_the_way(none, C2, None, 0.0, False)[0]; check(len(rows) == 1 and rows[0][3] == 470, f'{k} is 0: the far court still counts: {rows}')
check(PL.in_the_way(none, {k: v for k, v in CT.items() if k != 'FAR_L0'}, None, 0.0, False)[0] == [], 'a court without one of its lines is no court')
# the way of a title: in from the left and out to the right, and never over another text (29 December 2026: it went over the clock and the score box)
def on_text(p, texts, t):
    a = np.array(RT.Title(TT['head'], 'LONG RALLY', False, z=p['z'], dx=p['dx'], room=p['room'], lane=p.get('lane')).frame(t))[..., 3]; side = int((RT.BAND_W - p['room']) / 2); H_ = 1920 if p['room'] == 1080 else 1080
    im = np.zeros((H_ + 600, RT.BAND_W), np.uint8); im[p['y'] + 200:p['y'] + 200 + RT.BAND_H] = a; return max((int(im[200 + max(0, int(b[1])):200 + int(b[3]), side + max(0, int(b[0])):side + min(p['room'], int(b[2]))].max(initial=0)) for b in texts), default=0)
ON = [i / FPS for i in range(RT.n_frames())]; WT = dict(TT, sub='LONG RALLY')
for what, tr_, tall, score in (('wide', film(370), False, True), ('wide, a wide score box', film(370), False, 700), ('wide, a long name beside the title', film(130, 400), False, True), ('tall', film(370), True, True), ('no score', film(370), False, 0)):
    p = PL.place(tr_, CT, None, 0.0, WT, tall, score, 0 if tall else 180); T_ = PL.corner(tall, score) + ([(x + 20 - 90, tr_['players']['2']['box'][0][1] - 62, x + 20 + 90, tr_['players']['2']['box'][0][1]) for x in (400, 600)] if 'name' in what else [])
    check(p['clear'] and max(on_text(p, T_, t) for t in ON) == 0, f'{what}: no picture of the title is over a text: {p}'); q = dict(p, lane=None); check(max(on_text(p, [(960 - 90, 0, 960 + 90, 1080)] if not tall else [(400, 0, 680, 1920)], t) for t in ON) == 255 == max(on_text(q, [(960 - 90, 0, 960 + 90, 1080)] if not tall else [(400, 0, 680, 1920)], t) for t in ON), f'{what}: and it is there')
    full = [i / FPS for i in range(int(RT.TIMES['sub1'] * FPS) + 8, int(RT.TIMES['out0'] * FPS))]; check(all((np.array(RT.Title(TT['head'], 'LONG RALLY', z=p['z'], dx=p['dx'], room=p['room'], lane=p['lane']).frame(t)) == np.array(RT.Title(TT['head'], 'LONG RALLY', z=p['z'], dx=p['dx'], room=p['room']).frame(t))).all() for t in full[::6]), f'{what}: where it stands nothing of it is missing')
p = PL.place(film(370), CT, None, 0.0, WT, False, True); check(max(on_text(dict(p, lane=None), PL.corner(False, True), t) for t in ON) > 100, 'planted: without its lane it goes over them')
with tempfile.TemporaryDirectory() as td_:      # and the drawer of a part draws it in its lane
    LD.overlays({'title': dict(p, **WT)}, 1920, 1080, 1, td_, 1, '0:v'); check(json.load(open(f'{td_}/title/key.json'))['place'].get('lane') == p['lane'] and p['lane'][2] is not None, 'look_draw.py hands the lane over')
check(PL.lane((400, 100, 600, 200), [(0, 90, 200, 130), (800, 0, 900, 400), (450, 230, 500, 300), (0, 500, 900, 600)], (1000, 1000)) == (212, 0, 788, 218) and PL.lane((400, 100, 600, 200), [(500, 150, 700, 170)], (1000, 1000)) == (0, 0, 1000, 1000), 'the lane: up to the next box at each side; a box under the title itself changes nothing')
check(PL.corner(False, 700)[1][0] == 1920 - 48 - 700 - PL.GAP and PL.corner(False, 100) == PL.corner(False, True) and PL.score_width({'pairs': ['NEAR', 'FAR']}) < PL.score_width({'pairs': ['NEAR', 'FAR']}, {'score_names': ['A LONG NAME & ANOTHER ONE', 'B']}) and PL.score_width(None) == 0, 'a score box with long names is wider')
check(PL.corner(True, 700)[1][0] == 1080 - 40 - 700 - PL.GAP and PL.corner(True, 420)[1][0] == 1080 - 40 - 420 - PL.GAP < PL.corner(True, True)[1][0] == PL.corner(True, 100)[1][0] == 620, 'and in the tall reel too')
# the ball or the corner gives way: a place all the same, and it says so
wall = [(0, 0, 1920, 1080)]; B1 = {1.0: (-200, 0, 200, 170), 0.52: (-100, 40, 100, 130)}; ways = [PL.choose([], b, f, B1, False)['clear'] for b, f in (([], []), (wall, []), ([], wall), (wall, wall))]; check(ways == [True, False, False, False], f'nothing, the ball, the corner, both in every place: {ways}')
check(PL.jump({'up': 0.5, 'court': 0.3}, {'up': 0.45, 'court': 0.31}) < 1.2 and PL.jump({'up': 0.19, 'court': 0.3}, {'up': 0.58, 'court': 0.28}) > PL.JUMP and PL.jump({'up': 0.5, 'court': 0.3}, {'up': 0.5, 'court': 0.1}) == 3.0 == PL.jump({'up': 0.5, 'court': 0.1}, {'up': 0.5, 'court': 0.3}), 'how many times the light changes, up or down')
check([c['id'] for c in LP.order(P, sure, lambda best, last: False)] == ['c0', 'c1', 'c2', 'c3', 'c4'] and LP.order(P, sure, lambda *a: False)[-1]['round']['final'], 'the light jumps: the order of the film, and its last clip is the final round')
seen = []; LP.order(P, sure, lambda best, last: seen.append((best['id'], last['id'])) or True); check(seen == [('c1', 'c4')], f'the best rally is asked against the clip that is last in time: {seen}')

# ---- the verdicts of the check, on the numbers of a good reel, and each of them planted wrong
good = dict(broken='', plan_faults=[], video={'width': 1920, 'height': 1080, 'pix_fmt': 'yuv420p', 'codec_name': 'h264', 'r_frame_rate': '30000/1001'}, audio={'codec_name': 'aac'}, pictures=900, planned=900, longest_step=1 / FPS, shortest_step=1 / FPS, late=0.0, wrong_parts=[], black=0, still_s=0.1, still_at=4.0, open_still_s=0.0, open_still_at=0.0, apart=[('the reel', 0.0), ('versus-m1-wide.mp4', -0.03)], lufs=-14.1, true_peak=-1.3,
            voice=[{'text': 'a', 'from_s': 1.0, 'to_s': 2.0, 'over_rest_db': 8.0}, {'text': 'b', 'from_s': 2.5, 'to_s': 3.0, 'over_rest_db': 8.0}], serves=[4.0], lines=[2, 2], sources=[{'source': 'x', 'speed': 1.0}], speed_words=[], named=True, may_name=True, words=['x'], strange=[], cut_edges=[], opening_hits=[{'what': 'hit of c0', 'want': 14, 'got': 14, 'off_s': 0.01, 'sound_s': 0.02}, {'what': 'vs', 'want': 200, 'got': 201, 'off_s': 0.01}], titles=[{'name': 'point0', 'covers': '', 'room': [300, 300]}])
J = LC.judge(good); check(len(J) == 29 and set(J.values()) == {'pass'}, f'a good reel passes each check: {J}')
line = lambda *v: [{'text': t, 'from_s': a, 'to_s': b, 'over_rest_db': d} for t, a, b, d in v]
for name, change in (('true_peak', dict(true_peak=-0.2)), ('two_lines_at_once', dict(voice=line(('a', 1, 2, 8), ('b', 1.5, 2.5, 8)))), ('black_pictures', dict(black=3)), ('still_picture', dict(still_s=1.2, still_at=10.0)), ('still_picture_in_the_opening', dict(open_still_s=0.6, open_still_at=3.0)), ('sound_not_as_long_as_the_picture', dict(apart=[('the reel', 0.0), ('versus-m1-wide.mp4', -2.0)])), ('sound_not_as_long_as_the_picture', dict(apart=[('the reel', 0.4)])), ('times_of_pictures', dict(longest_step=0.2)), ('times_of_pictures', dict(shortest_step=0.001)), ('picture_not_with_the_sound', dict(late=1 / FPS)), ('format', dict(video=dict(good['video'], pix_fmt='yuv444p'))),
                     ('format', dict(audio={'codec_name': 'mp3'})), ('loudness', dict(lufs=-18.0)), ('broken', dict(broken='it cannot be decoded')), ('count_of_pictures', dict(pictures=898)), ('pictures_of_a_part', dict(wrong_parts=[['x', 1, 2]])), ('voice_not_over_the_music', dict(voice=line(('a', 1, 2, 5.9)))), ('line_over_a_serve', dict(serves=[1.5])),
                     ('a_round_without_its_line', dict(lines=[1, 2])), ('sound_not_at_its_own_speed', dict(sources=[{'source': 'x', 'speed': 0.9}])), ('sound_not_at_its_own_speed', dict(speed_words=['atempo'])), ('names_the_match_does_not_have', dict(may_name=False)), ('names_the_match_does_not_have', dict(strange=['x'])), ('portrait_ends_in_a_straight_line', dict(cut_edges=['player 3: x'])),
                     *[(k, dict(opening_hits=[{'what': 'hit of c0', 'want': 14, 'got': 14, 'off_s': 0.0, 'sound_s': 0.0, **h}])) for k, h in (('opening_hit_off_the_beat', {'got': 16}), ('opening_hit_off_the_beat', {'off_s': 0.05}), ('opening_hit_not_seen', {'got': None}), ('opening_hit_without_its_sound', {'sound_s': None}), ('opening_hit_without_its_sound', {'sound_s': -0.08}))], ('cut_off_the_beat', dict(plan_faults=[['cut_off_the_beat', 'x']])),
                     ('title_covers_a_player', dict(titles=[{'name': 'p', 'covers': '40 px', 'room': [300, 300]}])), ('title_off_the_picture', dict(titles=[{'name': 'p', 'covers': '', 'room': [300, -12]}])),
                     ('title_without_a_free_place', dict(titles=[{'name': 'p', 'covers': '', 'room': [300, 300], 'clear': False}]))):
    J = LC.judge(dict(good, **change)); check(LC.failed(J) == [name] and J[name].startswith('fail: '), f'planted: {name}: {J}')
V = LC.verdict; check([V(q) for q in ({'ok': True}, {'ok': False, 'failures': ['a', 'b']}, {'verdict': 'PASS'}, {'verdict': 'NOT JUDGED', 'reason': 'no track'}, {'verdict': 'not judged'}, None)] ==
                      ['pass', 'fail: a; b', 'pass', 'not judged: no track', V({'verdict': 'not judged'}), 'not judged: this reel_qa.py gives no answer'] and V({'verdict': 'not judged'}).startswith('not judged'), 'a house check that is not judged is never a pass')
check(LC.not_judged({'a': 'pass', 'b': 'not judged: x', 'c': 'fail: y'}) == ['b'] and LC.failed({'a': 'pass', 'b': 'not judged: x', 'c': 'fail: y'}) == ['c'], 'not judged has its own list')
import reel_qa as RQ                              # the house checks, with the answer of reel_qa.py made up
def housed(play, fails=(), open_=(), layout='tall'):
    keep = RQ.evaluate_reel; more = {}; RQ.evaluate_reel = lambda *a, **k: {'checks': {'ending': {layout: {'ok': True}}, 'integrity': {'ok': True}, 'play': play}, 'failures': list(fails), 'not_judged': list(open_)}
    try: return LC.house('x', layout, more), more['play']
    finally: RQ.evaluate_reel = keep
blind_ = {'clip': 'c4', 'longest_s': 3.44, 'at_s': 4.44}; good_ = {'verdict': 'PASS', 'hits': 92, 'outside_film': 5, 'heard_hits': 32, 'heard_not_judged': 9, 'clips': 8, 'clips_not_judged': 0, 'longest_blind': blind_}; H_, N_ = housed(good_)
check(H_['qa_play'] == 'pass' and N_ == {'asked': True, 'verdict': 'pass', 'hits': 92, 'outside_film': 5, 'heard_hits': 32, 'heard_not_judged': 9, 'clips': 8, 'clips_not_judged': 0, 'longest_unknown': blind_}, f'a pass still says what nobody could judge, and how many hits no window can show: {N_}')
H_, N_ = housed(dict(good_, verdict='FAIL'), fails=['[tall] tall.mp4 is not higher than wide', '[c0 coverage] few balls', '[c1 play] hitter outside']); check(H_['qa_play'] == 'fail: [tall] tall.mp4 is not higher than wide; [c1 play] hitter outside', f'the lines of the tall file itself are there, those of other checks are not: {H_}')
H_, N_ = housed(dict(good_, verdict='NOT JUDGED'), open_=['[tall] there are no points to judge']); check(H_['qa_play'] == 'not judged: [tall] there are no points to judge' and N_['verdict'] == 'not judged', f'{H_}')
H_, N_ = housed(None, layout='wide'); check(set(N_) == set(housed(good_)[1]) and not N_['asked'] and N_['heard_not_judged'] is None and 'qa_play' not in H_, f'the wide reel has the same names, and says that it was not asked: {N_}')
more_ = {}; LC.house('/nowhere', 'tall', more_); check(more_['play']['asked'] and more_['play']['verdict'] == 'not judged' and more_['play']['longest_unknown'] is None, f'nothing to read: {more_}')
check(LX.LV['lufs'] == -14.0 and LX.LV['tp'] <= -1.0 and LX.LV['voice_over'] >= 7.5, 'the level of the reel, and the voice over the rest')
with tempfile.TemporaryDirectory() as d:          # the wipe before the last round is blue, the others are lime; and a part has the pictures of its plan
    import cv2; mid = lambda c: cv2.imread(LD.wipe_picture(f'{d}/w.png', c, 480, 270, 1), cv2.IMREAD_UNCHANGED)[8]; near = lambda im, c: float((np.abs(im[:, 2::-1].astype(float) - np.array(c)).max(1) < 12).mean())
    check(near(mid('round'), LD.gfx.LIME) > 0.3 > 0.01 > near(mid('round'), LD.gfx.BLUE) and near(mid('final'), LD.gfx.BLUE) > 0.3 > 0.01 > near(mid('final'), LD.gfx.LIME), 'lime for a round, blue for the final round')
    _, g, last = LD.overlays({'n': 123}, 480, 270, 1, d, 1, 'p'); check(last != 'p' and 'tpad' in g[0] and 'trim=end_frame=123' in g[0], f'a part has as many pictures as its plan: {g}')
# one title that is not found: not judged, but the fault of another title is still a fault
two = lambda covers: LC.judge(dict(good, titles=[{'name': 'p', 'covers': covers, 'room': [300, 300]}, {'name': 'q', 'lost': 'no round title'}])); J = two(''); check(J['title_covers_a_player'] == J['title_off_the_picture'] == 'not judged: q: no round title' and LC.failed(J) == [], J)
check(LC.judge(dict(good, titles=[{'name': 'q', 'lost': 'no round title', 'clear': False}]))['title_without_a_free_place'].startswith('fail: q: '), 'the plan says it, also when the title is not found')
J = two('40 px'); check(LC.failed(J) == ['title_covers_a_player'] and J['title_off_the_picture'].startswith('not judged'), J)
# a number that is missing leaves its own checks not judged, and no other
for lost, names_ in ((('true_peak',), {'true_peak'}), (('voice', 'serves', 'sources', 'lines'), {'voice_not_over_the_music', 'two_lines_at_once', 'line_over_a_serve', 'a_round_without_its_line', 'sound_not_at_its_own_speed'}), (('titles',), set(LC.TITLES)), (('named',), {'names_the_match_does_not_have'}), (('cut_edges',), {'portrait_ends_in_a_straight_line'}), (('plan_faults',), set(LC.PLAN))):
    m = LC.Measured({k: v for k, v in good.items() if k not in lost}, lost={k: 'the report cannot be read' for k in lost}); J = LC.judge(m); check({k for k, v in J.items() if v == 'not judged: the report cannot be read'} == names_ and LC.failed(J) == [] and len(J) == 29, f'{lost} is missing: {J}')
J = LC.judge(dict(good, voice='no list')); check(J['voice_not_over_the_music'].startswith('not judged') and J['loudness'] == 'pass', 'a report with nonsense in it stops nothing'); check(LC.judge(dict(good, named=None))['names_the_match_does_not_have'].startswith('not judged'), 'an opening without its list is not a pass')
check('versus.py' in LC.SOUND and 'render.py' in LC.SOUND and all(LC.slow_sound(open(f'{HERE}/{f}').read(), f) == [] for f in LC.SOUND), 'no script of the sound plays anything slower than it is, versus.py and render.py too'); word = 'ase' + 'trate=44100*0.9'; check(LC.slow_sound(f"x = '{word}'", 'versus.py') and LC.slow_sound(f"x = '{word}'", 'render.py'), 'planted: the slowed voice of before')

# ---- a picture that stands still: in the tall reel the picture of the film counts, not the bands above and below it. The pictures are made up, and the real measure reads them
class Pictures:          # what ffmpeg would give
    returncode = 0
    def __init__(self, x): self.stdout = io.BytesIO(x.tobytes())
    def wait(self): pass


log = [[]]          # what the last measure() printed


def stands(x, follow=None, size=(1080, 1920), intro=20, lengths=None, rate=FPS):
    """The numbers of measure() for a reel of an opening (`intro` pictures) and its clips. x: its pictures, 240x135 grey; follow: the list of the window (a text: the file as it is; a list: one for each clip);
    lengths: the pictures of each clip, when there are more than one; rate: the pictures a second of the file."""
    import contextlib, share
    keep = LC.facts, share.frames, RC.subprocess, RC.frame_times; lengths = lengths or [len(x) - intro]; said = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        json.dump({'parts': [{'name': 'versus', 'kind': 'file'}, *({'name': f'point{i}', 'kind': 'clip'} for i in range(len(lengths)))]}, open(f'{d}/look.json', 'w')); open(f'{d}/list.txt', 'w').write(''.join(f"file '{i}'\n" for i in range(len(lengths) + 1))); open(f'{d}/x.mp4', 'w').write('x')
        os.makedirs(f'{d}/follow')
        for i, F in enumerate(follow if isinstance(follow, list) else [follow]):
            if F == 'a folder': os.makedirs(f'{d}/follow/{i + 1:02d}-point{i}.follow.json')
            elif F is not None: open(f'{d}/follow/{i + 1:02d}-point{i}.follow.json', 'w').write(F if isinstance(F, str) else json.dumps(F))
        try:
            LC.facts = lambda f: ({'width': size[0], 'height': size[1]}, {'codec_name': 'aac'}); share.frames = lambda f: [intro, *lengths][int(f)]
            RC.subprocess = types.SimpleNamespace(Popen=lambda *a, **k: Pictures(x), PIPE=None); RC.frame_times = lambda f: (5.0 + np.arange(len(x)) / rate, 5.0 + len(x) / rate)
            with contextlib.redirect_stdout(said): return LC.measure(f'{d}/x.mp4', d, '-')
        finally: LC.facts, share.frames, RC.subprocess, RC.frame_times = keep; log[0] = [l for l in said.getvalue().splitlines() if 'still picture' in l]


dice = np.random.default_rng(7); noise = lambda n, rows: (100 + (dice.random((n, rows, 240)) < 0.11)).astype(np.uint8)         # a camera picture in which nobody moves: 0.2 from one picture to the next
wide_open, close = {'view': 920, 'views': [1200.0] * 90}, {'view': 608, 'views': [608.0] * 90}          # the picture is on the lines 34 to 100 of 135; it fills the screen
def reel(rows=(34, 101), stop=None, clock=None, all_stops=False):
    """20 pictures of an opening and 90 of a clip: the film on these lines, still bands beside it. stop: the film stands from this picture of the clip to that one. clock: a line where something changes in each picture."""
    x = np.full((110, 135, 240), 40, np.uint8); x[:20] = 60 + 9 * (np.arange(20) % 2)[:, None, None]; x[20:, rows[0]:rows[1]] = noise(90, rows[1] - rows[0])
    if stop: a, b = (20 + q for q in stop); x[a:b, slice(None) if all_stops else slice(*rows)] = x[a, slice(None) if all_stops else slice(*rows)]
    if clock is not None: x[20:, clock, :60] = 200 * (np.arange(90) % 2)[:, None]
    return x


now = lambda x, *a, **k: (lambda m: (m['still_s'], m['still_at']))(stands(x, *a, **k)); fails = lambda s: LC.judge(dict(good, still_s=s[0], still_at=s[1]))['still_picture'].startswith('fail'); at = round((20 + 31) / FPS, 2); long = round(18 / FPS, 2)
r = now(reel(), wide_open); check(r[0] == 0.0 and not fails(r), f'a film that moves a little, between still bands: {r}')
r = now(reel()); check(r[0] > 2.9 and fails(r), f'planted: without the list of the window the whole screen is measured, and the bands make it look still: {r}')
r = now(reel(stop=(30, 48), clock=10), wide_open); check(r == (long, at) and fails(r), f'the film stands for 18 pictures while a clock runs on the band: {r}')
r = now(reel(stop=(30, 48), clock=10)); check(r[0] == 0.0, f'... that the whole screen does not show: {r}')
r = now(reel(stop=(30, 48), clock=33), wide_open); check(r == (long, at), f'... also when the clock is on the last line of the band, which has a little of the film: {r}')
r = now(reel(stop=(30, 48), all_stops=True), wide_open); check(r == (long, at) and fails(r), f'everything stands: {r}')
r = now(reel(stop=(30, 40), all_stops=True), wide_open); check(not fails(r) and r[0] == round(10 / FPS, 2), f'10 pictures are not too long: {r}')
# the time is counted with the picture rate of the file: 18 pictures at 60 a second are 0.3 s, and 30 are 0.5 s
r = [now(reel(stop=(30, k)), wide_open, rate=60.0) for k in (48, 60)]; check(r == [(0.3, 0.85), (0.5, 0.85)] and [fails(q) for q in r] == [False, True], f'60 pictures a second: {r}')
# a quiet scene after the video codec: 0.1 from one picture to the next. In a clip it moves; an opening that moves so little stands still, as before
quiet = reel(); quiet[20:, 34:101] = (100 + (dice.random((90, 67, 240)) < 0.053)).astype(np.uint8); r = now(quiet, wide_open); check(r[0] == 0.0 and not fails(r), f'players who wait: {r}')
quiet[21:, 34:101] = quiet[20, 34:101]; quiet[21::2, 34:101, ::50] += 1; r = now(quiet, wide_open); check(r[0] > 2.9 and fails(r), f'... and 0.02, what the codec leaves of a picture that stands: {r}')
quiet = reel(); quiet[:20] = (100 + (dice.random((20, 135, 240)) < 0.053)).astype(np.uint8); check(stands(quiet, wide_open)['open_still_s'] == round(20 / FPS, 2), 'the opening keeps its limit')
# what is measured on the whole screen keeps the limit of before: a title that slides over a film that stands is 0.05 there. The wide reel, a tall reel without bands, and one without a list
slid = reel((0, 135), stop=(30, 48)); slid[50:69, 10:20] = 100; slid[51:69:2, 10:20, 40:120] += 2
r = [now(slid, close), now(slid), now(slid, wide_open, size=(1920, 1080))]; check(all(fails(q) and q[0] >= 0.5 for q in r), f'a film that stands under a title that moves: {r}')
full = reel((0, 135), stop=(30, 48)); r = [now(full, close), now(full), now(full, wide_open, size=(1920, 1080))]; check(r == [(long, at)] * 3, f'a tall reel without bands, one without a list, and the wide reel: the same numbers: {r}')
# a list of the window that cannot be trusted: that clip is measured on the whole screen, as before there was a list, and the log says so. Never "not judged", never an error
alive = reel(stop=(30, 48), clock=10); whole = now(alive); lists = lambda k, **m: {'view': 920, 'vx': [500.0] * k, 'views': [1200.0] * k, **m}
for what, bad in (('an empty file', ''), ('half a file', '{"view": 920, "vx": [1'), ('no object', '[]'), ('a number', '7'), ('null', 'null'), ('nothing in it', '{}'), ('no width', {'views': [1200.0] * 90}), ('a width of 0', dict(wide_open, view=0)), ('a width below 0', dict(wide_open, view=-920)),
                  ('a width that is no number', '{"view": NaN, "views": [' + ', '.join(['1200'] * 90) + ']}'), ('a width in words', dict(wide_open, view='920')), ('wider than the film', dict(wide_open, view=2400)), ('narrower than the screen', dict(wide_open, view=300)),
                  ('a width of 0 in the list', lists(90, views=[1200.0] * 89 + [0])), ('null in the list', lists(90, views=[1200.0] * 89 + [None])), ('a place that is no number', json.dumps(lists(90, vx=[float('nan')] * 90))), ('a number without an end', '{"view": 920, "vx": [1' + '0' * 400 + ']}'), ('no list', {'view': 920}), ('an empty list', lists(90, views=[])),
                  ('a list that is none', lists(90, views=1200.0)), ('one window too few', lists(89)), ('four too many', lists(94)), ('one list too short', lists(90, vx=[500.0] * 60)), ('one that keeps its width, too short', {'view': 920, 'vx': [500.0] * 60}), ('a folder', 'a folder'), ('bytes that are no text', '\x00\x01')):
    m = stands(alive, bad); check((m['still_s'], m['still_at']) == whole and 'still_s' not in m.lost and LC.judge(m)['still_picture'] == 'pass', f'{what}: the whole screen, and judged: {m.lost}')
    check(len(log[0]) == 1 and 'point0' in log[0][0] and 'whole screen' in log[0][0] and '/' not in log[0][0], f'{what}: the log says it one time, and names no folder: {log[0]}')
stands(alive); check(len(log[0]) == 1 and 'FileNotFoundError' in log[0][0], f'no list at all: the log says so too: {log[0]}'); stands(alive, size=(1920, 1080)); check(log[0] == [], 'the wide reel has no window: nothing to say')
for k in range(90, 94): check(now(alive, lists(k)) == (long, at) and log[0] == [], f'render.py plans up to three windows more than the clip gets: {k} windows for 90 pictures are the list of this clip: {log[0]}')
check(now(alive, {'view': 1200, 'vx': [500.0] * 92}) == (long, at), 'a window that keeps its width has its length from the places')
both = np.r_[reel(), alive[20:]]; r = now(both, [None, wide_open], lengths=[90, 90]); check(r[0] > 2.9 and len(log[0]) == 1 and 'point0' in log[0][0], f'two clips, and the first has no list: {r}, {log[0]}')
both = np.r_[reel((0, 135)), alive[20:]]; r = now(both, ['{', wide_open], lengths=[90, 90]); check(r == (long, round((110 + 31) / FPS, 2)) and len(log[0]) == 1, f'... a bad list of one clip leaves the measure of the other as it is, and the film that stands there is found: {r}, {log[0]}')
check(LC.window_list('/nowhere/of/a/name.json') == (None, 'FileNotFoundError: No such file or directory'), 'the reason has no folder in it')


def titled(*follow):
    """titles() for a tall reel with one clip for each list of the window (a text: the file as it is); the letters of each title are found at the place (0, 100)."""
    keep = LC.picture, LC.find
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f'{d}/follow'); json.dump({'fps': 30.0, 't0': 0.0, 'players': {}}, open(f'{d}/track.json', 'w')); parts = [{'name': f'p{i}', 'kind': 'clip', 'now': [0.0, 9.0]} for i in range(len(follow))]
        for i, F in enumerate(follow): json.dump({'track': f'{d}/track.json', 'look': {'title': {'head': 'ROUND 1', 'final': False, 'room': PL.OW}}}, open(f'{d}/{i:02d}-p{i}.json', 'w')); open(f'{d}/follow/{i:02d}-p{i}.follow.json', 'w').write(F if isinstance(F, str) else json.dumps(F))
        try: LC.picture, LC.find = (lambda *a: 'a picture'), (lambda *a: (0, 100, 0)); return LC.titles('x.mp4', d, parts, [100 * i for i in range(len(parts))])
        finally: LC.picture, LC.find = keep


r = titled('{', lists(90), wide_open, lists(90, vx=[500.0] * 40)); check(['lost' in x for x in r] == [True, False, True, True] and [x['lost'].split(': ')[1] for x in r if 'lost' in x] == ['JSONDecodeError', 'no place of the window', '90 and 40 windows'], f'a bad list leaves its own title not judged, and no other: {r}')
top = reel((0, 135), stop=(30, 48), clock=3); r = [now(top, close), now(top, wide_open, size=(1920, 1080))]; check([q[0] for q in r] == [0.0, 0.0], f'... of the whole picture, up to its edge: {r}')
check(stands(reel(), wide_open)['open_still_s'] == 0.0 and stands(np.r_[np.repeat(reel()[:1], 20, 0), reel()[20:]], wide_open)['open_still_s'] == round(20 / FPS, 2), 'the opening has its own check, on the whole screen')
v = LC.film_rows({'view': 920, 'views': [1200.0, 1080.0]}, 4); check(np.allclose(np.array(v) * 1920, [(474, 1446), (420, 1500), (420, 1500), (420, 1500)]), f'the window of each picture, and after the end of the list the last one: {v}')
check(np.allclose(np.array(LC.film_rows({'view': 920}, 1)) * 1920, [(326.087, 1593.913)], atol=0.01) and LC.film_rows(close, 1) == [(0.0, 1.0)], 'a window that keeps its width, and one that fills the screen')
r = now(reel(stop=(30, 48), clock=101), wide_open); check(r == (long, at), f'the film stands while a clock runs on the first line below it, which has a little of the film: {r}')
q = np.zeros((3, 10), int); q[1:] = [[240, 0, 0, 480, 0, 0, 0, 0, 0, 0]] * 2; r = RC.part_diffs(q, [(0.3, 0.6), (0.0, 1.0), (0.0, 1.0)]); check(list(r) == [0.0, 2.0 / 3, 0.3], f'a window that changes its size: only the lines that both pictures have: {r}')
check(list(RC.part_diffs(q, [(0.31, 0.39)] * 3)) == [0.0] * 3, 'no line to measure: that counts as still, never as a film that moves')
B = np.zeros((100, 400), bool); B[20:80, 100:300] = True; check(LC.under(B, 0, 0, [(150, 60, 190, 200)]) == 20 and LC.under(B, 0, 0, [(320, 60, 360, 200)]) == 0 and LC.under(B, 0, -50, [(150, 60, 190, 200)]) == 0, 'how much of a player is under a title, from the head down')

# ---- the wipe covers the whole picture on the cut, and is gone at both of its ends
for OW, OH in ((1920, 1080), (1080, 1920)):
    w, _, lean = LD.wipe_size(OW, OH); x = lambda part, i: eval(LD.wipe_x(part, OW, w, 1, 300).replace('n', str(i)))
    check(all(x(p, i) + lean <= 0 and x(p, i) + w - lean >= OW for p, i in (('out', 299), ('in', 0))), 'nothing of the film shows on the two pictures at the cut'); check(x('out', 300 - LD.HALF) + w < OW * 0.25 and x('in', LD.HALF - 1) > OW * 0.75, 'it comes from the left and leaves to the right')
    xs = [x('out', i) for i in range(300 - LD.HALF, 300)] + [x('in', i) for i in range(LD.HALF)]; check(np.ptp(np.diff(xs)) < 0.2 + 1e-9, 'it moves evenly over the cut')
# ---- the opening with the portraits (versus.py): with a name or a title that no font can draw it stops before it draws, and the job makes the card
with tempfile.TemporaryDirectory() as d:
    def versus(names, pair='Tom & Ada', **env):
        json.dump({'names': dict(zip('0123', names)), 'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'title_a': ' & '.join(names[:2]), 'title_b': pair, 'pair_a': '', 'pair_b': '', 'score': '', 'date': '', 'venue': ''}, open(f'{d}/m.json', 'w')); json.dump({}, open(f'{d}/f.json', 'w')); out = f'{d}/o.jpg'; os.path.exists(out) and os.remove(out)
        r = subprocess.run([sys.executable, f'{HERE}/versus.py', f'{d}/m.json', f'{d}/f.json', d, out, '1.0'], env={**{k: v for k, v in os.environ.items() if k not in ('BEAT', 'TALL', 'SCALE')}, **env}, capture_output=True, text=True); return r.returncode, os.path.exists(out), r.stderr
    r = versus(('Nora', 'Emil', 'Tom', 'Ada'), BEAT='0.48'); check(r[:2] == (0, True), f'four names: the opening is drawn: {r}'); r = versus(('Nora \U0001F3BE', 'Emil', 'Tom', 'Ada'), BEAT='0.48'); check(r[:2] == (0, True), f'a name without its emoji: {r}')
    for who, pair in ((('\U0001F3BE\U0001F525', 'Emil', 'Tom', 'Ada'), 'Tom & Ada'), (('Nora', 'Emil', 'Tom', 'Ada'), '\U0001F3BE & Ada')): r = versus(who, pair, BEAT='0.48'); check(r[0] == 1 and not r[1] and 'no font here can draw' in r[2] and 'Traceback' not in r[2], f'an empty plate never shows: {r}')
    r = versus(('\U0001F3BE', 'Emil', 'Tom', 'Ada')); check(r[:2] == (0, True), f'without the look it draws as before: {r}')
# ---- a reel with no part: the mix says so
    os.makedirs(f'{d}/w'); open(f'{d}/w/list.txt', 'w').close(); json.dump({'beat': 0.48, 'serve0': None, 'parts': []}, open(f'{d}/w/look.json', 'w')); r = subprocess.run([sys.executable, f'{HERE}/look_mix.py', f'{d}/none.mp4', f'{d}/w', '-', f'{d}/x.mp4'], capture_output=True, text=True)
    check(r.returncode == 1 and 'names no part of a reel' in r.stderr and 'Traceback' not in r.stderr, f'no part: a clear text: {r.stderr[-300:]}')
print(f'ok {n[0]} checks')
