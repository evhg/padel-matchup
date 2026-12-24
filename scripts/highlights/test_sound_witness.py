#!/usr/bin/env python3
"""Checks of sound_witness.py with sounds that are made here: nothing is read but these. Plain asserts, needs numpy and ffmpeg.
    python test_sound_witness.py [witness.json ...]     (a python with numpy; FFMPEG=/path/to/ffmpeg when it is not on the PATH)
Every output that is made here is also walked number by number (walk). Files that are named are walked too: outputs of real films."""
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


CHANCES = {'p', 'p_racket', 'p_near_glass', 'miss_p'}; RATIOS = {'factor', 'factor_glass', 'factor_any_contact', 'factor_any_contact_careful'}


def walk(v, at='', key=''):
    """-> what is wrong in an output: a chance of 0 or 1, a ratio of 0, a number that is none, a small base without its mark, a contact whose base hides a smaller one."""
    if isinstance(v, dict):
        bad = [w for k, x in v.items() if k != 'cal' for w in walk(x, f'{at}.{k}', k)]
        if 'base' in v and v['base_small'] is not (v['base'] < 30): bad.append(f'{at}: base {v["base"]}, base_small {v["base_small"]}')
        if key == 'contact' and 'base' in v and v['base'] > min([x['base'] for x in v.values() if isinstance(x, dict) and 'base' in x]): bad.append(f'{at}: a smaller base inside')
        if key == 'contact' and v.get('factor_any_contact_careful', 0) > v.get('factor_any_contact', 0): bad.append(f'{at}: the careful end is the higher one')
        return bad
    if isinstance(v, (list, tuple)): return [w for i, x in enumerate(v) for w in walk(x, f'{at}[{i}]', 'contact' if key == 'contacts' else '')]
    if isinstance(v, float) and not math.isfinite(v): return [f'{at}: {v}']
    if key in CHANCES and v is not None and not 0 < v < 1: return [f'{at}: a chance of {v}']
    return [f'{at}: a ratio of {v}'] if key in RATIOS and not v > 0 else []


WRONG = []


def ask(x, doc, find, **kw):
    """The whole output, walked."""
    d = W.witness(x if isinstance(x, str) else film(x), doc, find, ff=(FF,), **kw); WRONG.extend(walk(json.loads(json.dumps(d)))); return d


def run(x, contacts=(), unseen=(), doc=None, t1=6., **kw): return ask(x, doc or court(), finder(list(contacts), 0., t1, unseen), **kw)['spans'][0]


def ons(t, loudness, **kw): return dict(dict(t=t, loudness=loudness, sharp=8., tail=-1., like_glass=False, side=0., clipped=False), **kw)


def judge(contacts, onsets, holes=(), unseen=(), doc=None, t0=0., t1=6., cal=None):
    """The judgement alone, on onsets that are given."""
    d = W.judge(cal or W.CAL, doc or court(), contacts, list(unseen), onsets, list(holes), t0, t1); WRONG.extend(walk(json.loads(json.dumps(d)))); return d


def lift(c, key='factor_any_contact'): return .97 * c[key] / (.97 * c[key] + .03)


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
check(c['heard'] is False and c['onset'] is None and 0 < c['factor_any_contact'] < 1 and c['half_by_delay'] is None and c['half_by_delay_why'] == 'not heard', f'a silent contact is not heard, and that says little: {c}')
check(a['factor_any_contact'] > a['factor_any_contact_careful'] > 20 and a['p_heard_by_chance']['p'] < .05, f'a loud match in time is worth much: {a}')
check(a['p_heard_if_racket']['p'] < b['p_heard_if_racket']['p'] and a['p_heard_if_racket']['base'] == W.CAL['racket']['near']['n'] and a['base'] == 13 and a['base_small'], 'near and far have their own chances and bases')
check(r['onsets'][a['onset']]['role'] == 'contact' and a['onset'] != b['onset'] and a['loudness'] == r['onsets'][a['onset']]['loudness'], 'the onset of a contact')
check('window' not in a and 'p_heard_if_other' not in a, 'no inner fields in the output')

r = run(knock(knock(room(6), 1. + flies(FAR) + .04, .1), 3. + flies(NEAR) + .04, .1), [contact(1., FAR), contact(3., NEAR)]); a, b = r['contacts']
check(a['path'] == 'late' and near(a['delay_error_ms'], 40, 2), f'a far hit may be heard by its echo: {a}')
check(b['heard'] is False and any(q['role'] == 'unexplained' and q['loudness'] > 8 for q in r['onsets']), 'a near hit may not: the onset stays without a contact')
check(a['factor_any_contact'] < W.contact_factor(W.CAL, 'far', 'direct', 3, .03)[0], 'late is worth less than direct')
r = run(knock(room(6), 1. + flies(NEAR) + .018, .1), [contact(1., NEAR, err_t=.030)]); check(r['contacts'][0]['heard'], 'a contact with a large time error gets a wider window')
r = run(knock(room(6), 1. + flies(NEAR) + .018, .1), [contact(1., NEAR)]); check(not r['contacts'][0]['heard'], 'one with the usual error does not')
r = run(knock(room(6), 1. + flies(NEAR), .1), [contact(1., NEAR), contact(1.005, NEAR)]); check([c['heard'] for c in r['contacts']].count(True) == 1, 'one onset is the sound of one contact')
r = run(knock(knock(room(6), 1. + flies(FAR), .02), 1.05 + flies(FAR), .1), [contact(1., FAR)]); check(r['contacts'][0]['path'] == 'direct', 'direct goes before a louder late one')

other = (2., -3., 4.); P = (8., 12., 1.); r = run(knock(room(6), 2. + flies(P, other), .1), [contact(2., P)], doc=court(other)); check(r['contacts'][0]['heard'] and abs(r['contacts'][0]['delay_error_ms']) < 2, 'the place of the camera comes from the court file')
r = run(knock(room(6), 2. + flies(P, other), .1), [contact(2., P)]); check(abs(r['contacts'][0].get('delay_error_ms') or 99) > 8, 'with another camera the same sound does not fit so well')
moved = court(drift=[dict(t=1., t0=0., t1=2., ypr_delta=[0, 0, 0], piece=0, cam=0), dict(t=4., t0=3., t1=5., ypr_delta=[0, 0, 0], piece=1, cam=1)], cameras=[dict(f=1660., C=[5., .1, 1.75], ypr=[0, 0, 0], size=[3840, 2160]), dict(f=1660., C=[1., -4., 1.75], ypr=[0, 0, 0], size=[3840, 2160])])
r = run(room(6), [contact(1., NEAR), contact(2.5, NEAR), contact(4., NEAR)], doc=moved)['contacts']; check(near(r[0]['distance'], math.dist(NEAR, (5., .1, 1.75)), .01) and near(r[2]['distance'], math.dist(NEAR, (1., -4., 1.75)), .01), 'a phone that was moved: each time has its own camera')
check(r[1]['heard'] is None and 'camera' in r[1]['why'], 'no camera at that time: not heard is not said')
coarse = court(); coarse['accuracy'] = 'coarse'
try: W.witness(film(room(1)), coarse, finder([]), ff=(FF,)); check(False, 'a coarse court is refused')
except court_file.CoarseCourt: check(True, '')

# ---------------------------------------------------------------- onsets without a contact, and the stretches
x = room(6)
for t in (.5, 2., 5.): knock(x, t, .12)
r = run(x, [contact(1., NEAR), contact(3.5, FAR)], unseen=[(1.7, 2.3)]); u = [q for q in r['onsets'] if q['role'] == 'unexplained' and q['loudness'] > 8]; s = [q for q in r['stretches'] if q['miss_p'] is not None]
check(len(u) == 3 and [near(q['t'], t, .002) for q, t in zip(u, (.5, 2., 5.))] == [True] * 3, 'loud knocks without a contact are listed')
check([(q['after'], q['before']) for q in s] == [(None, 0), (0, 1), (1, None)] and r['stretches'][0]['t0'] == 0 and s[0]['t0'] < .02 and r['stretches'][-1]['t1'] == 6, 'before the first, between, after the last')
check(all(q['sound'] == 'heard' and u[i]['id'] in q['unexplained'] and q['loudest'] >= u[i]['loudness'] for i, q in enumerate(s)), 'a stretch with a loud onset is never empty')
check([q['ball_seen'] for q in u] == [True, False, True] and u[1]['p_racket'] > u[0]['p_racket'], 'where the finder saw no ball a missed hit is more likely')
check(all(q['hit_t0'] < q['t'] - 20 / 343 and q['t'] - .01 < q['hit_t1'] <= q['t'] + .01 for q in u), 'the times at which it can have been hit')
check(all(.01 <= q[k] <= .95 and q['base_small'] and q['base'] < 30 for q in u for k in ('p_racket', 'p_near_glass')), 'chances with their small base')
r = run(knock(room(6), 3.012, .12), [contact(3., NEAR, 'floor')]); u = next(q for q in r['onsets'] if q['loudness'] > 8); k = r['contacts'][0]
check(u['role'] == 'unexplained' and u.get('at_contact') == dict(index=0, kind='floor'), 'a floor bounce does not explain a loud onset')
check(k['heard'] in (True, False) and 'factor_any_contact' not in k and k['p_heard_if_other']['p'] < .15 < k['p_heard_if_racket']['p'] and k['p_heard_if_other']['base'] == 63, 'a floor bounce is seldom heard')
check(all(q['sound'] == 'heard' for q in r['stretches'] if q['miss_p'] is not None), 'an onset that may lie on both sides of a contact is in both stretches')
r = run(glass(room(6), 3., .3), unseen=[(2.5, 3.5)]); u = next(q for q in r['onsets'] if q['loudness'] > 8); check(u['p_near_glass'] > .8 > u['p_racket'] and u['factor_glass'] < .3, f'a sound like glass: {u}')
r = run(glass(room(6), 3. + flies(NEAR), .3), [contact(3., NEAR)])['contacts'][0]; q = run(knock(room(6), 3. + flies(NEAR), .1), [contact(3., NEAR)])['contacts'][0]; check(r['like_glass'] and r['factor_glass'] < .3 and q['factor_glass'] > 2, 'a near racket contact that sounds like glass is told apart')
r = run(knock(knock(knock(room(6), 2., .1), 2.06, .2, seed=8), 2.3, .4, seed=9)); q = [k for k in r['onsets'] if k['loudness'] > 4]; check([k['role'] for k in q] == ['unexplained', 'echo', 'unexplained'] and q[1]['echo_of'] == q[0]['id'], f'60 ms later: an echo; 300 ms later: another sound: {q}')
r = run(knock(knock(room(6), 2., .01), 2.08, .3, seed=8)); q = [k for k in r['onsets'] if near(k['t'], 2.08, .003)]; check(q and q[0]['role'] == 'unexplained', 'a louder sound is never an echo')
r = run(room(6, .001) * (1 + 0 * np.arange(6 * SR)), [contact(2., NEAR)]); quiet = [q for q in r['stretches'] if q['sound'] == 'silent']; check(all(not q['unexplained'] and q['loudest'] is None and .1 < q['miss_p'] < 1 and q['base_small'] for q in quiet), 'silence keeps the measured chance of a miss')
text = json.dumps({k: v for k, v in r.items()}); check(not any(w in text for w in ('"end"', 'dead', 'stopped', 'empty', 'play')), 'nothing about the end of play')

# ---------------------------------------------------------------- films without sound, in part or at all
x = np.zeros((2, 6 * SR)); r = run(x, [contact(2., NEAR)]); check(r['sound'] == 'none' and r['contacts'][0]['heard'] is None and all(q['sound'] is None and q['miss_p'] is None for q in r['stretches']) and not r['onsets'], f'a mute film says nothing: {r}')
x = knock(room(6), 5., .1); x[:, 2 * SR:4 * SR] = 0; r = run(x, [contact(1., NEAR), contact(3., NEAR), contact(4.9, NEAR)]); check(r['sound'] == 'part' and len(r['no_sound']) == 1 and near(r['no_sound'][0][0], 2, .06) and near(r['no_sound'][0][1], 4, .06), f"the hole is told: {r['no_sound']}")
check([c['heard'] for c in r['contacts']] == [False, None, False] and not any(1.9 < q['t'] < 4.05 for q in r['onsets']) and [(round(q['t0'], 1), round(q['t1'], 1)) for q in r['stretches'] if q['miss_p'] is None and .5 < q['t0'] < 5.5] == [(1.9, 3.), (3., 4.)] and sum(q['miss_p'] is not None for q in r['stretches']) == 4, 'in the hole nothing is said, beside it all is said as ever, and its edge is no onset')
x = knock(room(6, channels=1), 1. + flies(FAR), .1); r = run(x, [contact(1., FAR)]); check(r['contacts'][0]['heard'] and r['onsets'][r['contacts'][0]['onset']]['side'] is None, 'one channel is enough')
mute = os.path.join(TMP, 'mute.mov'); subprocess.run([FF, '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=black:s=32x32:r=10:d=6', '-c:v', 'mpeg4', mute], check=True); d = ask(mute, court(), finder([contact(1., NEAR)])); r = d['spans'][0]; check(d['sound'] is None and r['sound'] == 'none' and r['contacts'][0]['heard'] is None and r['contacts'][0]['why'] and r['stretches'][0]['sound'] is None, 'a film without a sound stream')

# ---------------------------------------------------------------- the clock, long spans, a loud place, the command
late = film(knock(room(4), 1., .1), delay=.7); st = W.probe(late, (FF,)); o, holes = W.film_onsets(late, st, 0., 4., (FF,)); q = max(o, key=lambda q: q['loudness']); check(near(q['t'], 1.7, .002) and holes and near(holes[0][1], .7, .06), f'a sound track that starts late keeps its time: {q}, {holes}')
x = room(9)
for t in (1., 2.9995, 3.001, 4.7, 6.02, 8.): knock(x, t, .1)
p = film(x, ('-c:a', 'aac', '-b:a', '192k')); st = W.probe(p, (FF,)); one, _ = W.film_onsets(p, st, .5, 8.5, (FF,)); block, W.BLOCK = W.BLOCK, 1.; many, _ = W.film_onsets(p, st, .5, 8.5, (FF,)); W.BLOCK = block
check([q['loudness'] for q in one] == [q['loudness'] for q in many] and all(near(a['t'], b['t'], .001) for a, b in zip(one, many)) and any(near(q['t'], 4.7, .002) for q in one), 'the joins of the blocks lose nothing and count nothing twice')
calm = run(knock(room(6), 1. + flies(NEAR), .1), [contact(1., NEAR)]); x = knock(room(6), 1. + flies(NEAR), .1)
for t in np.arange(1.5, 5.9, .2): knock(x, t, .05, seed=int(100 * t))
r = run(x, [contact(1., NEAR)]); check(r['rates']['used_times'] > 2 and r['contacts'][0]['factor_any_contact'] < .5 * calm['contacts'][0]['factor_any_contact'] and calm['rates']['used_times'] <= r['rates']['used_times'], f"in a loud place a match is worth less: {r['rates']}")
low = copy.deepcopy(W.CAL); low['racket']['near'] = dict(n=0, direct=[0] * 4, late=[0] * 4, echo=[0] * 4); check(all(0 < W.chance(k, m)['p'] < 1 for k, m in ((0, 0), (0, 9), (9, 9), (400, 400))) and W.chance(3, 29)['base_small'] and not W.chance(3, 30)['base_small'] and W.contact_factor(low, 'near', 'direct', 3, .014)[:2] == (1., 1.), 'no chance is 0 or 1')
for e, h in W.CAL['racket'].items(): check(sum(h['direct']) + sum(h['late']) + sum(h['echo']) <= h['n'], f'the table adds up: {e}')

p = film(knock(knock(room(6), 1. + flies(NEAR), .1), 4., .1)); paths = {k: os.path.join(TMP, k + '.json') for k in ('court', 'finder', 'out')}; json.dump(court(), open(paths['court'], 'w')); json.dump(finder([contact(1., NEAR), contact(5., FAR)]), open(paths['finder'], 'w')); cmd = ['--film', p, '--court', paths['court'], '--finder', paths['finder'], '--out', paths['out'], '--ffmpeg', FF]
subprocess.run([sys.executable, os.path.join(W.HERE, 'sound_witness.py'), *cmd], check=True, capture_output=True); d = json.load(open(paths['out'])); check(len(d['spans']) == 1 and d['spans'][0]['contacts'][0]['heard'] and d['film'] == os.path.basename(p) and d['sound']['channels'] == 2 and d['cal']['film'] == 'IMG_7826', 'the command writes the file')
subprocess.run([sys.executable, os.path.join(W.HERE, 'sound_witness.py'), *cmd, '--spans', '3.5-4.5,4.5-7'], check=True, capture_output=True); d = json.load(open(paths['out'])); a, b = d['spans']; check(not a['contacts'] and a['stretches'][0]['sound'] == 'heard' and [(c['index'], c['finder_span'], c['finder_index']) for c in b['contacts']] == [(0, 0, 1)], 'spans of its own')
check(W.spans_of('3-4.5,-0.2-1') == [(3., 4.5), (-.2, 1.)], '--spans')
try: W.spans_of('5-4'); check(False, 'a span that ends before it starts')
except SystemExit: check(True, '')

# ---------------------------------------------------------------- an echo confirms nothing
real, false = contact(1., NEAR), contact(1.055, NEAR); d = judge([real, false], [ons(1.0092, 18.), ons(1.0642, 12.5)]); a, b = d['contacts']
check(a['heard'] and not a['maybe_echo'] and lift(a) > .99, 'the true contact keeps its lift')
check(b['maybe_echo'] is True and b['factor_any_contact'] <= 1 and b['factor_any_contact_careful'] <= 1 and 'echo' in b['why_no_lift'] and b['half_by_delay'] is None, f'a false contact on the echo of the true one gets none: {b}')
d = judge([false], [ons(1.0092, 18.), ons(1.0642, 12.5)])['contacts'][0]; check(d['maybe_echo'] and d['factor_any_contact'] <= 1, 'nor when nobody matched the first sound')
d = judge([false], [ons(1.0092, 12.5), ons(1.0642, 12.5)])['contacts'][0]; check(d['maybe_echo'], 'as loud is enough for an echo')
d = judge([false], [ons(1.0092, 12.4), ons(1.0642, 12.5)])['contacts'][0]; check(d['maybe_echo'] is False and d['factor_any_contact'] > 1, 'louder is not an echo')
d = judge([false], [ons(.9435, 18.), ons(1.0642, 12.5)])['contacts'][0]; check(d['maybe_echo'] is False, 'after .12 s no echo')
P = (4., 15., 1.2); e = 1 + flies(P); d = judge([contact(1., P)], [ons(e - .05, 15.), ons(e, 14.), ons(e + .05, 14.5), ons(e + .055, 6.)])['contacts'][0]; check(d['maybe_echo'], 'all that fits may be an echo')
d = judge([contact(1., P)], [ons(e - .09, 15.), ons(e, 14.), ons(e + .05, 9.)])['contacts'][0]; check(d['maybe_echo'] and d['path'] == 'direct', 'of two possible echoes the direct one')
d = judge([contact(1., P)], [ons(e - .09, 15.), ons(e, 14.), ons(e + .05, 14.6)])['contacts'][0]; check(d['maybe_echo'] is False and d['path'] == 'late', 'a sound that is no echo goes before a possible one')

# ---------------------------------------------------------------- the numbers of the factor, by hand from a table of its own
T = copy.deepcopy(W.CAL); T['racket'] = dict(near=dict(n=98, direct=[9, 19, 29, 39], late=[0] * 4, echo=[0] * 4), far=dict(n=198, direct=[19, 29, 39, 49], late=[9, 9, 9, 0], echo=[1, 0, 0, 0]))
T['inside'] = dict(near=dict(seconds=100., count=[200, 100, 50, 24], high=[3., 2., 1., .5]), far=dict(seconds=100., count=[400, 200, 100, 49], high=[5., 3., 2., 1.]))
f, low, base, known = W.contact_factor(T, 'near', 'direct', 3, .014); check(near(f, (39.5 / 100) / (.014 * .245), .01) and near(low, W.low_end(39, 98) / (.014 * .5), .01) and base == 24 and known, f'near, 12 dB: {f}, {low}, {base}')
f, low, base, known = W.contact_factor(T, 'far', 'direct', 2, .030); check(near(f, (39.5 / 200) / (.030 * 1.005), .01) and near(low, W.low_end(39, 198) / (.030 * 2.), .01) and base == 100, f'far, 8 dB: {f}, {low}, {base}')
check(W.contact_factor(T, 'far', 'direct', 2, .030, 2.)[0] == round(39.5 / 200 / (.060 * 1.005), 3), 'twice the noise, half the factor')
f, low, base, known = W.contact_factor(T, 'far', 'late', 3, .042); check((f, low, known) == (1., 1., False), 'a late hit of 12 dB was never counted: unknown, no lift')
d = judge([contact(1., P)], [ons(e + .04, 15.)], cal=T)['contacts'][0]; check(d['path'] == 'late' and d['factor_any_contact'] == d['factor_any_contact_careful'] == 1 and d['why_no_lift'], 'and the output says so')
f, low, *_ = W.contact_factor(T, 'near', None, 0, .014); check(near(f, (3 / 100) * math.exp(.014 * 3.74), .001) and f == low, f'silence: {f}')
d = judge([contact(1., NEAR), contact(3., FAR)], [ons(1 + flies(NEAR), 15.), ons(3 + flies(FAR), 9.)], cal=T)['contacts']; check(near(d[0]['factor_any_contact'], (39.5 / 100) / (.014 * .245), .01) and near(d[1]['factor_any_contact'], (39.5 / 200) / (.030 * 1.005), .01), 'each half has its own row')
check(d[0]['base'] == 13 and d[0]['base_small'] and d[1]['base'] == min(100, W.CAL['half']['long'][1]) and not d[1]['base_small'], f"the smallest base counts: {d[0]['base']}, {d[1]['base']}")
d = judge([contact(3., FAR)], [ons(3 + flies(FAR), 15.)], cal=dict(T, inside=dict(T['inside'], far=dict(seconds=100., count=[400, 200, 100, 29], high=[5., 3., 2., 1.]))))['contacts'][0]; check(d['base'] == 29 and d['base_small'], 'a small count of false sounds makes the base small')
check([W.loudness_bin(v) for v in (3., 4.9, 5., 7.9, 8., 11.9, 12., 30.)] == [0, 0, 1, 1, 2, 2, 3, 3], 'the loudness bins')
check('not which kind' in W.MEANS.lower(), 'the output says what "heard" means')
check(W.by_chance(W.CAL, 'near', .014, 1e-6)['p'] > 0 and W.by_chance(W.CAL, 'far', .072, 1e4)['p'] < 1 and W.by_chance(W.CAL, 'far', .072)['base'] == sum(W.CAL['inside']['far']['count']), 'a chance is never rounded to 0 or 1, and has its base')

# ---------------------------------------------------------------- the windows, and the time of an onset
for ms, path in ((-14, None), (-10, 'direct'), (16, 'direct'), (20, 'late'), (58, 'late'), (62, None)): d = judge([contact(1., P)], [ons(e + ms / 1000, 10.)])['contacts'][0]; check(d['path'] == path and d['heard'] is (path is not None), f'far, {ms} ms: {path}')
for ms, path in ((-7, None), (-5, 'direct'), (7, 'direct'), (9, None)): d = judge([contact(1., NEAR)], [ons(1 + flies(NEAR) + ms / 1000, 10.)])['contacts'][0]; check(d['path'] == path, f'near, {ms} ms: {path}')
T0 = [1.0003 + .4137 * k for k in range(10)]; x = room(6)
for k, t in enumerate(T0): knock(x, t, .1, ring=.03, tail=.05, seed=50 + k)
q = [o for o in W.find_onsets(x) if o['loudness'] >= 8]; e1 = np.array([o['s'] for o in q]) - T0 if len(q) == 10 else np.ones(1); check(abs(np.median(e1)) < .0004 and abs(e1).max() < .001, f'the time of a knock is right within 0.4 ms: {np.round(1000 * e1, 2)}')
x = room(6); n1 = int(.012 * SR)
for k, t in enumerate(T0): i = int(t * SR); x[:, i:i + 9600] += .1 * np.random.default_rng(k).normal(0, 1, 9600) * np.minimum(1, np.arange(9600) / n1) * np.exp(-np.arange(9600) / SR / .03)
q = [o for o in W.find_onsets(x) if o['loudness'] >= 8]; e2 = np.array([min(o['s'] - t for t in T0 if abs(o['s'] - t) < .05) for o in q]); check(len(q) >= 9 and .0003 < np.median(e2) < .0018, f'a soft start is timed at its beginning, not at the loudest ms: {np.round(1000 * e2, 1)}')
y = room(3); y[1] = knock(y[1:], 1.5, .1)[0]; q = max(W.find_onsets(y), key=lambda q: q['loudness']); check(near(q['s'], 1.5, .001) and q['loudness'] > 8 and q['side'] < -8, f'a sound on the second channel only is heard: {q}')
y = room(4); y[0] = knock(y[:1], 1., .1)[0]; y[1] = knock(y[1:], 2.5, .1)[0]; q = [o for o in W.find_onsets(y) if o['loudness'] > 8]; check(len(q) == 2 and near(q[0]['s'], 1., .001) and near(q[1]['s'], 2.5, .001) and near(q[0]['loudness'], q[1]['loudness'], 1.5), f'one sound on each channel: both are heard, as loud: {q}')

# ---------------------------------------------------------------- the half from the delay
deep = (5., 18., 1.); d = run(knock(knock(room(6), 2.015, .014, seed=17), 2. + flies(deep) + .04, .15, seed=18), [contact(2., deep)])['contacts'][0]; check(d['path'] == 'late' and d['half_by_delay']['half'] == 'far' and near(d['half_by_delay']['delay_ms'], 92, 2), f'a late far hit after a small noise: far, not near: {d}')
P1 = (5., 10.4, 1.); d = judge([contact(2., P1)], [ons(2 + flies(P1), 12.)])['contacts'][0]; check(d['heard'] and d['half_by_delay'] is None and 'net' in d['half_by_delay_why'], 'at the net no half is named')
check(all(q.get('half_by_delay') is None or q['half_by_delay']['p'] >= .5 for y in np.arange(.5, 20, .5) for ms in (-5, 0, 7, 15, 45) for q in judge([contact(2., (5., y, 1.))], [ons(2 + flies((5., y, 1.)) + ms / 1000, 12.)])['contacts']), 'a half is never named with a chance under one half')

# ---------------------------------------------------------------- the camera on the other back wall, and beside the court
flip = lambda P: (P[0], 20 - P[1], P[2]); mine = [contact(1., NEAR), contact(2., FAR), contact(3., (5., .5, 1.)), contact(4., deep), contact(4.6, FAR, 'glass'), contact(5., NEAR, 'floor')]; other = [dict(c, P=list(flip(c['P']))) for c in mine]
x = [ons(1 + flies(NEAR), 14.), ons(1.06, 8.), ons(2 + flies(FAR) + .04, 9.), ons(3 + flies((5., .5, 1.)), 16., like_glass=True, tail=-6.), ons(3.5, 13.), ons(4 + flies(deep) - .01, 7.), ons(5.4, 6.)]
a, b = judge(mine, x, unseen=[(3.3, 3.7)]), judge(other, x, unseen=[(3.3, 3.7)], doc=court((5., 19.9, 1.75))); near_same = lambda u, v: json.dumps(u) == json.dumps(v)
check(near_same(a, b) and [c['half'] for c in b['contacts']] == ['near', 'far', 'near', 'far', 'far', 'near'] and b['contacts'][2]['factor_glass'] < .3, 'the mirrored scene gives the same output to the last number')
check(near_same(a, judge([dict(c, P=[10 - c['P'][0], *c['P'][1:]]) for c in other], x, unseen=[(3.3, 3.7)], doc=court((5., 19.9, 1.75)))), 'and so does the scene that is turned round')
for C in ((5., 10., 3.), (-2., 10., 2.), (5., 4., 2.), (14., .1, 2.)):
    d = judge(mine, x, doc=court(C)); check(all(c['heard'] is None and c['half'] is None and 'back wall' in c['why'] and c['distance'] > 0 for c in d['contacts']) and all(o['p_racket'] is None and o['p_near_glass'] is None and o['why'] for o in d['onsets'] if o['role'] == 'unexplained') and all(q['miss_p'] is None and q['why'] for q in d['stretches']), f'a camera at {C}: no number of the table')
check(W.back_wall(np.array((5., -3., 3.))) == 0 and W.back_wall(np.array((5., 20.2, 2.))) == 20 and W.back_wall(None) is None, 'behind a back wall')

# ---------------------------------------------------------------- a loud sound never vanishes
d = judge([contact(1., NEAR), contact(2., FAR)], [ons(1.0092, 20.), ons(1.095, 25.)], t1=3.); q = d['stretches'][1]; check(d['onsets'][1]['role'] == 'unexplained' and q['sound'] == 'heard' and q['loudest'] == 25 and q['unexplained'] == [1], f'86 ms after a contact and louder: heard: {q}')
d = judge([contact(1., NEAR), contact(2., FAR)], [ons(1.0092, 20.), ons(1.095, 19.)], t1=3.); q = d['stretches'][1]; check(d['onsets'][1]['role'] == 'echo' and q['sound'] == 'echoes' and q['echoes'] == [1] and q['loudest_echo'] == 19 and q['loudest'] is None, f'a possible echo is listed as one, and the stretch is not silent: {q}')
rng = np.random.default_rng(4); lost = 0
for _ in range(150):
    c = [contact(t, NEAR if rng.random() < .5 else FAR) for t in np.sort(rng.uniform(.2, 5.8, 5))]; o = [ons(t, float(rng.integers(3, 25))) for t in np.sort(rng.uniform(0, 6, 12))]; d = judge(c, o); told = {k for q in d['stretches'] for k in q['unexplained'] + q['echoes']} | {q['onset'] for q in d['contacts']}; lost += len({q['id'] for q in d['onsets']} - told) + sum(q['sound'] == 'silent' and any(o['role'] != 'contact' and q['t0'] <= o['t'] - .03 < q['t1'] for o in d['onsets']) for q in d['stretches'])
check(lost == 0, 'in 150 made spans every onset is told by a contact or a stretch, and no stretch with one is silent')
for codec in (('-c:a', 'pcm_s16le'), ('-c:a', 'aac', '-b:a', '192k')):
    r = run(film(knock(knock(room(4), .045, .1, tail=.1, seed=21), .300, .1, seed=22), codec), [contact(.0358, NEAR), contact(.2908, NEAR)], t1=4.); q = [o['t'] for o in r['onsets'] if o['loudness'] > 6]; check(len(q) >= 2 and near(q[0], .045, .002) and near(q[1], .300, .002) and all(c['heard'] for c in r['contacts']), f'45 ms after the start of the film: {q}, {r["contacts"]}')
    check(r['not_judged'][0][0] == 0 and r['not_judged'][0][1] < .042 and all((s['miss_p'] is None) == (s['t1'] <= r['not_judged'][0][1] + 1e-6 or s['t0'] > 3.9) for s in r['stretches']), f"only the first ms have no statement: {r['not_judged']}, {r['stretches']}")
r = run(knock(room(4), .006, .25, seed=21), [contact(.002, (5., .6, 1.5))], t1=4.); check(r['contacts'][0]['heard'] is None and r['contacts'][0]['why'] and r['not_judged'], 'in the first 18 ms no onset can be measured: that is told')
r = run(knock(knock(room(4), 3.92, .04, tail=.05, seed=23), 3.99, .1, seed=24), [contact(3.911, NEAR), contact(3.981, NEAR), contact(3.999, NEAR)], t1=4.); q = [o['t'] for o in r['onsets'] if o['loudness'] > 6]; check(len(q) >= 2 and near(q[-1], 3.99, .002) and [c['heard'] for c in r['contacts']] == [True, True, None], f'10 ms before the end of the film: {q}, {r["contacts"]}')
r = run(room(4), [contact(1., NEAR)], t1=4.); q = r['stretches']; m = W.chance(*W.CAL['silent_if_missed'])['p']; check(r['sound'] == 'ok' and r['no_sound'] == [] and [s['miss_p'] for s in q] == [None, m, m, None] and q[2]['t0'] == 1 and near(q[2]['t1'], 3.91, .02) and q[3]['t1'] == 4 and q[3]['sound'] is None, f'the clean sound before the end of the film keeps its result: {q}')
r = run(room(4)[:, :3 * SR], [contact(1., NEAR)], t1=6.); check(r['sound'] == 'part' and len(r['no_sound']) == 1 and near(r['no_sound'][0][0], 3, .002) and r['no_sound'][0][1] == 6, f"a sound that ends before the span: its real length: {r['no_sound']}")

# ---------------------------------------------------------------- contacts without a place, a broken ffmpeg, two sound streams
for bad in ({}, dict(P=None), dict(P=[5., 3.]), dict(P=[5., float('nan'), 1.]), dict(P='x')):
    b = dict(t=2., kind='racket', conf=.97, **bad); d = judge([contact(1., NEAR), b, contact(3., FAR)], [ons(1 + flies(NEAR), 14.), ons(3 + flies(FAR), 14.)])['contacts']; check(d[1]['heard'] is None and 'place' in d[1]['why'] and d[1]['distance'] is None and d[0]['heard'] and d[2]['heard'], f'a contact with {bad}: no answer for it, the others keep theirs')
tool = os.path.join(TMP, 'tool'); os.makedirs(tool); probe = os.path.join(os.path.dirname(FF), 'ffprobe')
for name, text in (('ffprobe', f'exec "{probe}" "$@"'), ('ffmpeg', f'"{FF}" "$@"; exit 1')):
    with open(os.path.join(tool, name), 'w') as fh: fh.write('#!/bin/sh\n' + text + '\n')
    os.chmod(os.path.join(tool, name), 0o755)
try: W.witness(film(room(2)), court(), finder([], t1=2.), ff=(os.path.join(tool, 'ffmpeg'),)); check(False, 'an ffmpeg that fails after it gave sound must raise')
except RuntimeError as err: check('cannot read the sound' in str(err), str(err))
one, two, both = film(room(3)), film(knock(room(3, seed=2), 1. + flies(NEAR), .2)), os.path.join(TMP, 'both.mov'); subprocess.run([FF, '-loglevel', 'error', '-y', '-i', one, '-i', two, '-map', '0:v', '-map', '0:a', '-map', '1:a', '-c', 'copy', both], check=True); d = ask(both, court(), finder([contact(1., NEAR)], t1=3.)); check(d['sound']['index'] == 0 and d['sound']['not_read'] == [1] and d['spans'][0]['contacts'][0]['heard'] is False and ask(one, court(), finder([], t1=3.))['sound']['not_read'] == [], 'two sound streams: the first is read, and the output says so')

# ---------------------------------------------------------------- what is not in the table stays open
o = [ons(2., 20., like_glass=True, tail=-6.)]; s, u = judge([], o)['onsets'][0], judge([], o, unseen=[(1.7, 2.3)])['onsets'][0]; check(s['ball_seen'] and .01 < s['p_near_glass'] < u['p_near_glass'] and s['base'] == 0 and s['base_small'], f'near glass while the ball was seen: unknown, not impossible: {s}')

# ---------------------------------------------------------------- every number of every output
for path in sys.argv[1:]: WRONG += [f'{os.path.basename(path)}{w}' for w in walk(json.load(open(path)))]
check(walk(dict(a=dict(p=1.), b=dict(miss_p=0.), base=3, base_small=False, c=float('nan'), factor=0.)) and len(walk(dict(a=dict(p=1.), b=dict(miss_p=0.), base=3, base_small=False, c=float('nan'), factor=0.))) == 5, 'the walk finds what is wrong')
# -------- review round 2
x = np.zeros((2, 6 * SR)); r = run(x, [contact(0., NEAR), contact(2., NEAR), contact(2., NEAR), contact(6., NEAR)]); check(len(r['stretches']) >= 5 and all(q['sound'] is None and q['miss_p'] is None and q.get('why') for q in r['stretches']), f"a mute film says nothing, also in a stretch of no length: {[(q['t0'], q['t1'], q['sound'], q['miss_p']) for q in r['stretches']]}")
x = room(6); x[:, 2 * SR:4 * SR] = 0; r = run(x, [contact(3., NEAR), contact(3., NEAR), contact(5., NEAR), contact(5., NEAR)]); z = [q for q in r['stretches'] if q['t0'] == q['t1']]; check(len(z) == 2 and z[0]['sound'] is None and z[0]['miss_p'] is None and z[0].get('why') and z[1]['sound'] == 'silent' and z[1]['miss_p'] is not None, f'two contacts at one time: nothing is said in a hole, and beside it all is said as ever: {z}')
d = ask(knock(room(6), 1. + flies(FAR), .1), court(), finder([contact(1., FAR)])); h = d['spans'][0]['contacts'][0]['half_by_delay']; check(h and h['independent'] is False and 'no witness of its own' in d['half_by_delay_means'], f'the half from the delay says that it is no witness of its own: {h}')
none = copy.deepcopy(W.CAL); none['racket']['far']['echo'] = [0] * 4; check(sum(W.CAL['racket']['far']['echo']) > 0 and W.contact_factor(W.CAL, 'far', None, 0, .072)[0] < W.contact_factor(none, 'far', None, 0, .072)[0], 'a far hit that was heard only as an echo does not count as silent')
d = judge([contact(.2 + .3 * i, NEAR) for i in range(15)], [ons(4.8 + .1 * i, 5.) for i in range(12)]); check(near(d['rates']['onsets_per_s'], 12 / 1.5, .4), f"the rate of lone sounds counts only the time away from the hits: {d['rates']}")
check(not WRONG, f'{len(WRONG)} wrong numbers: {WRONG[:5]}')
if sys.argv[1:]: print(f'{len(sys.argv) - 1} files walked')

print(f'ok {CHECKS} checks')
