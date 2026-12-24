#!/usr/bin/env python3
"""Checks of sound_witness.py with sounds that are made here: nothing is read but these. Plain asserts, needs numpy and ffmpeg.
    python3 test_sound_witness.py          (FFMPEG=/path/to/ffmpeg when it is not on the PATH)"""
import atexit, copy, json, math, os, shutil, subprocess, sys, tempfile, wave
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_file
import sound_witness as W

CHECKS = 0
SR = 48000
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'


def check(ok, msg):
    global CHECKS
    CHECKS += 1
    if not ok: raise SystemExit(f'FAILED {CHECKS}: {msg}')


def near(a, b, tol): return abs(a - b) <= tol


# ---------------------------------------------------------------- made sounds
def room(seconds, level=.004, seed=1, channels=2):
    """The noise of a hall: channels x samples."""
    return np.random.default_rng(seed).normal(0, level, (channels, int(seconds * SR))).astype(float)


def knock(x, t, size, ring=.012, tail=1., seed=5):
    """A hit at t: noise that dies in `ring` s, and the room after it (`tail` of the size, dies in .5 s)."""
    n = int(1.2 * SR); s = np.arange(n) / SR; r = np.random.default_rng(seed); a = r.normal(0, 1, n) * np.exp(-s / ring) + tail * r.normal(0, 1, n) * np.exp(-s / .5); i = int(round(t * SR)); m = min(n, x.shape[1] - i); x[:, i:i + m] += size * a[:m]
    return x


def glass(x, t, size): return knock(x, t, size, ring=.006, tail=.02)


TMP = tempfile.mkdtemp(prefix="sound_witness_"); COUNT = 0; atexit.register(shutil.rmtree, TMP, True)


def film(x, codec=('-c:a', 'pcm_s16le'), delay=0.):
    """A film of these sounds, with a small black picture as any film has."""
    global COUNT
    COUNT += 1; wav, out = (os.path.join(TMP, f'{COUNT}{e}') for e in ('.wav', '.mov')); x = np.atleast_2d(x)
    with wave.open(wav, 'wb') as w: w.setnchannels(len(x)); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).round().astype('<i2').T.tobytes())
    subprocess.run([FF, '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f'color=black:s=32x32:r=10:d={x.shape[1] / SR + delay}', '-itsoffset', str(delay), '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'mpeg4', *codec, out], check=True); return out


def court(C=(5., .1, 1.75), **more): return dict(camera=dict(f=830., C=list(C), ypr=[0., 0., 0.], size=[1920, 1080]), accuracy='exact', **more)


def contact(t, P, kind='racket', conf=.97, err_t=.012): return dict(t=t, P=list(P), kind=kind, conf=conf, err_t=err_t)


def finder(contacts, t0=0., t1=6., unseen=()): return dict(spans=[dict(t0=t0, t1=t1, contacts=sorted(contacts, key=lambda c: c['t']), unseen=[list(u) for u in unseen], frames=[])])


def flies(P, C=(5., .1, 1.75)): return math.dist(P, C) / 343.


def run(x, contacts=(), unseen=(), doc=None, t1=6., **kw): return W.witness(film(x), doc or court(), finder(list(contacts), 0., t1, unseen), ff=(FF,), **kw)['spans'][0]


NEAR, FAR = (6., 3., 1.), (4., 15., 1.2)

# ---------------------------------------------------------------- the filter and the onsets
n = 48000; f = np.fft.rfftfreq(n, 1 / SR); g = W.bandpass(n, 500, 1000); at = lambda hz: abs(g[int(hz)])
check(near(at(707), 1, .01) and near(at(500), .707, .01) and near(at(1000), .707, .01) and at(100) < .01 and at(8000) < .01, 'the band-pass filter passes its band and is 3 dB down at the edges')
ring = np.fft.irfft(g, n); check((ring[-2000:] ** 2).sum() < 1e-6 * (ring ** 2).sum(), 'it is causal: nothing comes before the sound')
check(all(W.fast_length(k) >= k and W.fast_length(k) < 1.13 * k for k in (1000, 48001, 2985984, 3000001)) and W.fast_length(48000) == 48000, 'fast_length')

x = knock(knock(room(5), 1.2345, .03), 3.1, .12); o = W.find_onsets(x); big = [q for q in o if q['loudness'] >= 8]
check(len(big) == 2 and near(big[0]['s'], 1.2345, .0015) and near(big[1]['s'], 3.1, .0015), f'two knocks are found at their time: {big}')
check(big[1]['loudness'] > big[0]['loudness'] + 8, f"twelve dB more is louder: {[q['loudness'] for q in big]}")
check(not any(q['like_glass'] or q['clipped'] for q in big), 'a knock with a ring is not like glass, and not clipped')
check(all(q['loudness'] >= W.LOUD for q in o) and len(o) < 12, f'noise makes few onsets: {len(o)}')
q = max(W.find_onsets(glass(room(3), 1.5, .2)), key=lambda q: q['loudness']); check(q['like_glass'] and q['tail'] < -4 and q['sharp'] >= 6, f'a dry sharp knock is like glass: {q}')
y = knock(room(3), 1.5, .1); y[1] *= .25; q = max(W.find_onsets(y), key=lambda q: q['loudness']); check(near(q['side'], 12, 1.5), f'left is 12 dB louder: {q}')
y = knock(room(3, channels=1), 1.5, .1); y = np.concatenate([y, -y]); q = max(W.find_onsets(y), key=lambda q: q['loudness'], default=None); check(q and near(q['s'], 1.5, .0015) and q['loudness'] > 10, f'two channels against each other do not cancel: {q}')
q = max(W.find_onsets(np.clip(knock(room(3, .03), 1.5, 1.2), -1, 1)), key=lambda q: q['loudness']); check(q['clipped'] and near(q['s'], 1.5, .0015), f'a full recording is marked and timed: {q}')
check(W.find_onsets(np.zeros((2, SR))) == [] and W.find_onsets(np.zeros((1, 10))) == [], 'nothing in, nothing out')
q = [k for k in W.find_onsets(knock(knock(room(3), 1.5, .1), 1.512, .1, seed=8)) if k['loudness'] >= 8]; check(len(q) == 1, f'two knocks 12 ms apart are one onset: {q}')

# ---------------------------------------------------------------- contacts
r = run(knock(knock(room(6), 1. + flies(NEAR), .1), 3. + flies(FAR), .06), [contact(1., NEAR), contact(3., FAR), contact(4.5, NEAR)]); a, b, c = r['contacts']
check(a['heard'] and b['heard'] and a['path'] == b['path'] == 'direct', 'a near and a far hit are heard')
check(near(a['expected_t'], 1 + flies(NEAR), 1e-3) and near(b['distance'], math.dist(FAR, (5., .1, 1.75)), .01), 'the distance to the phone')
check(abs(a['delay_error_ms']) < 2 and abs(b['delay_error_ms']) < 2 and near(b['delay_ms'], 1000 * flies(FAR), 2), f"the delay: {a['delay_error_ms']}, {b['delay_error_ms']}")
check(a['half_by_delay']['half'] == 'near' and b['half_by_delay']['half'] == 'far' and .8 < b['half_by_delay']['p'] < 1, 'the delay gives the half')
check(c['heard'] is False and c['onset'] is None and 0 < c['factor'] < 1 and c['half_by_delay'] is None, f'a silent contact is not heard, and that says little: {c}')
check(a['factor'] > a['factor_low'] > 20 and a['p_heard_by_chance'] < .05, f'a loud match in time is worth much: {a}')
check(a['p_heard_if_racket']['p'] < b['p_heard_if_racket']['p'] and a['p_heard_if_racket']['base'] == W.CAL['racket']['near']['n'] and not a['base_small'], 'near and far have their own chances and bases')
check(r['onsets'][a['onset']]['role'] == 'contact' and a['onset'] != b['onset'] and a['loudness'] == r['onsets'][a['onset']]['loudness'], 'the onset of a contact')
check('window' not in a and 'p_heard_if_other' not in a, 'no inner fields in the output')

r = run(knock(knock(room(6), 1. + flies(FAR) + .04, .1), 3. + flies(NEAR) + .04, .1), [contact(1., FAR), contact(3., NEAR)]); a, b = r['contacts']
check(a['path'] == 'late' and near(a['delay_error_ms'], 40, 2), f'a far hit may be heard by its echo: {a}')
check(b['heard'] is False and any(q['role'] == 'unexplained' and q['loudness'] > 8 for q in r['onsets']), 'a near hit may not: the onset stays without a contact')
check(a['factor'] < W.factor(W.CAL, 'far', 'direct', 3, .03)[0], 'late is worth less than direct')
r = run(knock(room(6), 1. + flies(NEAR) + .018, .1), [contact(1., NEAR, err_t=.030)]); check(r['contacts'][0]['heard'], 'a contact with a large time error gets a wider window')
r = run(knock(room(6), 1. + flies(NEAR) + .018, .1), [contact(1., NEAR)]); check(not r['contacts'][0]['heard'], 'one with the usual error does not')
r = run(knock(room(6), 1. + flies(NEAR), .1), [contact(1., NEAR), contact(1.005, NEAR)]); check([c['heard'] for c in r['contacts']].count(True) == 1, 'one onset is the sound of one contact')
r = run(knock(knock(room(6), 1. + flies(FAR), .02), 1.05 + flies(FAR), .1), [contact(1., FAR)]); check(r['contacts'][0]['path'] == 'direct', 'direct goes before a louder late one')

other = (2., -3., 4.); P = (8., 12., 1.); r = run(knock(room(6), 2. + flies(P, other), .1), [contact(2., P)], doc=court(other)); check(r['contacts'][0]['heard'] and abs(r['contacts'][0]['delay_error_ms']) < 2, 'the place of the camera comes from the court file')
r = run(knock(room(6), 2. + flies(P, other), .1), [contact(2., P)]); check(abs(r['contacts'][0].get('delay_error_ms') or 99) > 8, 'with another camera the same sound does not fit so well')
r = run(knock(room(6), 2. + flies(NEAR, (5., 20., 2.)), .1), [contact(2., NEAR)], doc=court((5., 20., 2.))); check(W.half_by_delay(W.CAL, np.array((5., 20., 2.)), 2., r['onsets'])['half'] == 'near', 'a phone behind the other half: a long delay is the near half')
r = run(knock(room(6), 2.05, .1), [contact(2., NEAR)])['contacts'][0]; check(not r['heard'] and r['half_by_delay']['half'] == 'far' and r['half_by_delay']['p'] < .7 and r['half_by_delay']['base_small'], 'a sound that does not fit the place gives the half with little weight')
P = (5., 10.4, 1.); r = run(knock(room(6), 2. + flies(P), .1), [contact(2., P)])['contacts'][0]; check(r['heard'] and r['half_by_delay']['by'] == 'edge' and r['half_by_delay']['p'] < .9 and r['half_by_delay']['base_small'], 'a hit at the net: the delay hardly tells the half')
r = run(room(1), t1=1.); check(W.half_by_delay(W.CAL, np.array((-1., 10., 2.)), 2., r['onsets']) is None, 'a phone beside the net: the delay cannot tell the half')
moved = court(drift=[dict(t=1., t0=0., t1=2., ypr_delta=[0, 0, 0], piece=0, cam=0), dict(t=4., t0=3., t1=5., ypr_delta=[0, 0, 0], piece=1, cam=1)], cameras=[dict(f=1660., C=[5., .1, 1.75], ypr=[0, 0, 0], size=[3840, 2160]), dict(f=1660., C=[1., -4., 1.75], ypr=[0, 0, 0], size=[3840, 2160])])
r = run(room(6), [contact(1., NEAR), contact(2.5, NEAR), contact(4., NEAR)], doc=moved)['contacts']; check(near(r[0]['distance'], math.dist(NEAR, (5., .1, 1.75)), .01) and near(r[2]['distance'], math.dist(NEAR, (1., -4., 1.75)), .01), 'a phone that was moved: each time has its own camera')
check(r[1]['heard'] is None and 'camera' in r[1]['why'], 'no camera at that time: not heard is not said')
coarse = court(); coarse['accuracy'] = 'coarse'
try: W.witness(film(room(1)), coarse, finder([]), ff=(FF,)); check(False, 'a coarse court is refused')
except court_file.CoarseCourt: check(True, '')

# ---------------------------------------------------------------- onsets without a contact, and the stretches
x = room(6)
for t in (.5, 2., 5.): knock(x, t, .12)
r = run(x, [contact(1., NEAR), contact(3.5, FAR)], unseen=[(1.7, 2.3)]); u = [q for q in r['onsets'] if q['role'] == 'unexplained' and q['loudness'] > 8]; s = r['stretches']
check(len(u) == 3 and [near(q['t'], t, .002) for q, t in zip(u, (.5, 2., 5.))] == [True] * 3, 'loud knocks without a contact are listed')
check([(q['after'], q['before']) for q in s] == [(None, 0), (0, 1), (1, None)] and s[0]['t0'] == 0 and s[-1]['t1'] == 6, 'before the first, between, after the last')
check(all(q['sound'] == 'heard' and u[i]['id'] in q['unexplained'] and q['loudest'] >= u[i]['loudness'] for i, q in enumerate(s)), 'a stretch with a loud onset is never empty')
check([q['ball_seen'] for q in u] == [True, False, True] and u[1]['p_racket'] > u[0]['p_racket'], 'where the finder saw no ball a missed hit is more likely')
check(all(q['hit_t0'] < q['t'] - 20 / 343 and q['t'] - .01 < q['hit_t1'] <= q['t'] + .01 for q in u), 'the times at which it can have been hit')
check(all(.01 <= q[k] <= .95 and q['base_small'] and q['base'] < 30 for q in u for k in ('p_racket', 'p_near_glass')), 'chances with their small base')
r = run(knock(room(6), 3.012, .12), [contact(3., NEAR, 'floor')]); u = next(q for q in r['onsets'] if q['loudness'] > 8); k = r['contacts'][0]
check(u['role'] == 'unexplained' and u.get('at_contact') == dict(index=0, kind='floor'), 'a floor bounce does not explain a loud onset')
check(k['heard'] in (True, False) and k['p_heard_if_other']['p'] < .15 < k['p_heard_if_racket']['p'] and k['p_heard_if_other']['base'] == 63, 'a floor bounce is seldom heard')
check(all(q['sound'] == 'heard' for q in r['stretches']), 'an onset that may lie on both sides of a contact is in both stretches')
r = run(glass(room(6), 3., .3), unseen=[(2.5, 3.5)]); u = next(q for q in r['onsets'] if q['loudness'] > 8); check(u['p_near_glass'] > .8 > u['p_racket'] and u['factor_glass'] < .3, f'a sound like glass: {u}')
r = run(glass(room(6), 3. + flies(NEAR), .3), [contact(3., NEAR)])['contacts'][0]; q = run(knock(room(6), 3. + flies(NEAR), .1), [contact(3., NEAR)])['contacts'][0]; check(r['like_glass'] and r['factor_glass'] < .3 and q['factor_glass'] > 2, 'a near racket contact that sounds like glass is told apart')
r = run(knock(knock(knock(room(6), 2., .1), 2.06, .3, seed=8), 2.3, .6, seed=9)); q = [k for k in r['onsets'] if k['loudness'] > 4]; check([k['role'] for k in q] == ['unexplained', 'echo', 'unexplained'] and q[1]['echo_of'] == q[0]['id'], f'60 ms later: an echo; 300 ms later: another sound: {q}')
r = run(knock(knock(room(6), 2., .01), 2.08, .3, seed=8)); q = [k for k in r['onsets'] if near(k['t'], 2.08, .003)]; check(q and q[0]['role'] == 'unexplained', 'a much louder sound is never an echo')
r = run(room(6, .001) * (1 + 0 * np.arange(6 * SR)), [contact(2., NEAR)]); quiet = [q for q in r['stretches'] if q['sound'] == 'silent']; check(all(not q['unexplained'] and q['loudest'] is None and .1 < q['miss_p'] < 1 and q['base_small'] for q in quiet), 'silence keeps the measured chance of a miss')
text = json.dumps({k: v for k, v in r.items()}); check(not any(w in text for w in ('"end"', 'dead', 'stopped', 'empty', 'play')), 'nothing about the end of play')

# ---------------------------------------------------------------- films without sound, in part or at all
x = np.zeros((2, 6 * SR)); r = run(x, [contact(2., NEAR)]); check(r['sound'] == 'none' and r['contacts'][0]['heard'] is None and all(q['sound'] is None and q['miss_p'] == 1 for q in r['stretches']) and not r['onsets'], f'a mute film says nothing: {r}')
x = knock(room(6), 5., .1); x[:, 2 * SR:4 * SR] = 0; r = run(x, [contact(1., NEAR), contact(3., NEAR), contact(4.9, NEAR)]); check(r['sound'] == 'part' and len(r['no_sound']) == 1 and near(r['no_sound'][0][0], 2, .06) and near(r['no_sound'][0][1], 4, .06), f"the hole is told: {r['no_sound']}")
check([c['heard'] for c in r['contacts']] == [False, None, False] and not any(1.9 < q['t'] < 4.05 for q in r['onsets']) and r['stretches'][1]['sound'] in (None, 'heard') and r['stretches'][2]['miss_p'] == 1, 'in the hole nothing is said, and its edge is no onset')
x = knock(room(6, channels=1), 1. + flies(FAR), .1); r = run(x, [contact(1., FAR)]); check(r['contacts'][0]['heard'] and r['onsets'][r['contacts'][0]['onset']]['side'] is None, 'one channel is enough')
mute = os.path.join(TMP, 'mute.mov'); subprocess.run([FF, '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=black:s=32x32:r=10:d=6', '-c:v', 'mpeg4', mute], check=True); d = W.witness(mute, court(), finder([contact(1., NEAR)]), ff=(FF,)); r = d['spans'][0]; check(d['sound'] is None and r['sound'] == 'none' and r['contacts'][0]['heard'] is None and r['contacts'][0]['why'] and r['stretches'][0]['sound'] is None, 'a film without a sound stream')

# ---------------------------------------------------------------- the clock, long spans, a loud place, the command
late = film(knock(room(4), 1., .1), delay=.7); st = W.probe(late, (FF,)); o, holes = W.film_onsets(late, st, 0., 4., (FF,)); q = max(o, key=lambda q: q['loudness']); check(near(q['t'], 1.7, .002) and holes and near(holes[0][1], .7, .06), f'a sound track that starts late keeps its time: {q}, {holes}')
x = room(9)
for t in (1., 2.9995, 3.001, 4.7, 6.02, 8.): knock(x, t, .1)
p = film(x, ('-c:a', 'aac', '-b:a', '192k')); st = W.probe(p, (FF,)); one, _ = W.film_onsets(p, st, .5, 8.5, (FF,)); block, W.BLOCK = W.BLOCK, 1.; many, _ = W.film_onsets(p, st, .5, 8.5, (FF,)); W.BLOCK = block
check([q['loudness'] for q in one] == [q['loudness'] for q in many] and all(near(a['t'], b['t'], .001) for a, b in zip(one, many)) and any(near(q['t'], 4.7, .002) for q in one), 'the joins of the blocks lose nothing and count nothing twice')
calm = run(knock(room(6), 1. + flies(NEAR), .1), [contact(1., NEAR)]); x = knock(room(6), 1. + flies(NEAR), .1)
for t in np.arange(1.5, 5.9, .2): knock(x, t, .05, seed=int(100 * t))
r = run(x, [contact(1., NEAR)]); check(r['rates']['used_times'] > 2 and r['contacts'][0]['factor'] < .5 * calm['contacts'][0]['factor'] and calm['rates']['used_times'] <= r['rates']['used_times'], f"in a loud place a match is worth less: {r['rates']}")
low = copy.deepcopy(W.CAL); low['racket']['near'] = dict(n=0, direct=[0] * 4, late=[0] * 4); check(all(0 < W.chance(k, m)['p'] < 1 for k, m in ((0, 0), (0, 9), (9, 9), (400, 400))) and W.chance(3, 29)['base_small'] and not W.chance(3, 30)['base_small'] and W.factor(low, 'near', 'direct', 3, .014)[0] > 0, 'no chance is 0 or 1')
for e, h in W.CAL['racket'].items(): check(sum(h['direct']) + sum(h['late']) <= h['n'], f'the table adds up: {e}')

p = film(knock(knock(room(6), 1. + flies(NEAR), .1), 4., .1)); paths = {k: os.path.join(TMP, k + '.json') for k in ('court', 'finder', 'out')}; json.dump(court(), open(paths['court'], 'w')); json.dump(finder([contact(1., NEAR), contact(5., FAR)]), open(paths['finder'], 'w')); cmd = ['--film', p, '--court', paths['court'], '--finder', paths['finder'], '--out', paths['out'], '--ffmpeg', FF]
subprocess.run([sys.executable, os.path.join(W.HERE, 'sound_witness.py'), *cmd], check=True, capture_output=True); d = json.load(open(paths['out'])); check(len(d['spans']) == 1 and d['spans'][0]['contacts'][0]['heard'] and d['film'] == os.path.basename(p) and d['sound']['channels'] == 2 and d['cal']['film'] == 'IMG_7826', 'the command writes the file')
subprocess.run([sys.executable, os.path.join(W.HERE, 'sound_witness.py'), *cmd, '--spans', '3.5-4.5,4.5-7'], check=True, capture_output=True); d = json.load(open(paths['out'])); a, b = d['spans']; check(not a['contacts'] and a['stretches'][0]['sound'] == 'heard' and [(c['index'], c['finder_span'], c['finder_index']) for c in b['contacts']] == [(0, 0, 1)], 'spans of its own')
check(W.spans_of('3-4.5,-0.2-1') == [(3., 4.5), (-.2, 1.)], '--spans')
try: W.spans_of('5-4'); check(False, 'a span that ends before it starts')
except SystemExit: check(True, '')

print(f'ok {CHECKS} checks')
