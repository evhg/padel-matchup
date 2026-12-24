#!/usr/bin/env python3
"""sound_witness.py: what does the SOUND of the film say about the contacts that the ball finder saw, and about those it missed?

  python sound_witness.py --film IN.MOV --court court.json --finder finder.json --out witness.json [--spans t0-t1,...]

A second witness beside the pictures. It reads the sound of the finder's spans (never the picture), finds each sudden sound
(an "onset"), and holds it against the contacts of the finder (ball_exact.py). It needs numpy and ffmpeg. No network is used.
  1. loudness   both channels added; the energy of the next 20 ms against the 60 ms before, in dB, mean of three bands
                (150-500, 500-1000, 1000-2000 Hz). An onset is a peak of 3 dB or more, 30 ms apart from a higher one.
  2. time       the first moment at which the sound (300-6000 Hz) is no longer the background (Akaike's test for two halves).
  3. match      a hit at the place P is heard |P - camera| / 343 s later. The camera is the one that the court file gives for
                that time of the film. "direct": the onset is where it must be. "late" (far half only): up to 60 ms later. There the
                loudest sound is often an echo: off the roof (13.6 m high on the film of the table), or off the far glass.
  4. chances    counts of one film (CAL below), each with its base. No chance is 0 or 1. Where the place of a new film is louder
                than that film (more onsets that nothing explains), a match is worth less.

What it can NOT say, so it does not:
  - that play has ended. (Tried: right within 1 s on 11 of 73 points.)
  - that a stretch hides no hit. Silence only makes a hidden hit less likely, by `miss_p`, and that is a large number.
  - for sure racket or NEAR GLASS. The phone sits on that glass and hears every ball on it (13 of 13), as loud as a racket. Most of these
    sounds are sharp and end at once (like_glass: 10 of 13, against 2 of 97 rackets), but not all.

Output: {'film', 'sound' (None: the film has none), 'speed_of_sound', 'cal', 'spans': [{'t0', 't1', 'sound' ('ok', 'part', 'none'), 'no_sound', 'rates',
'onsets', 'contacts', 'stretches'}]}. All times are film seconds, the clock of the finder. Tests: test_sound_witness.py

How to read it:
  onsets     id, t (arrival at the phone), loudness (dB), sharp (dB: the first 5 ms, .5-8 kHz), tail (dB: 60-150 ms after, against the first
             20 ms), like_glass (tail under -4 and sharp 6 or more), side (dB, left against right; None: one channel), clipped (the recording
             was full: the loudness is a lower limit). role: 'contact' (a racket contact of the finder explains it), 'echo' (within .12 s after an
             onset that is at most 6 dB weaker: nobody can hit the ball again so soon; echo_of), 'unexplained'.
             An unexplained one has p_racket, the chance that it is a racket hit on this court that the finder does not have, p_near_glass,
             ball_seen (did the finder see the ball then), hit_t0 and hit_t1 (when it can have been hit, anywhere on the court), and for a reader
             with its own prior what the sound alone says: factor (hit against other sounds), factor_glass (hit against near glass).
             at_contact: a floor, net or glass contact of the finder is at the same moment. Those are seldom heard, so it stays unexplained.
  contacts   index (in this span, by time), finder_span and finder_index (in the finder's file), t, kind, conf, half, distance (m), expected_t. heard:
             True, False, or None with why (no sound there, or no camera). onset (its id), path ('direct', 'late'), loudness, delay_ms,
             delay_error_ms (against distance / 343), p_heard_if_racket (would a real hit in this half be heard?), p_heard_if_other (such a floor,
             glass, fence or net contact), p_heard_by_chance. factor: how much more often a racket hit gives this than chance does (this loudness
             and path; under 1 when nothing was heard), factor_low: its careful end; factor_glass (near half): racket against near glass.
             half_by_delay {'half', 'p', 'by', 'delay_ms'}: from the time of the contact alone, not from its place; None: cannot be told.
             A contact that is not heard is NOT a false contact: about 1 of 5 true near hits is silent.
  stretches  from one contact to the next, before the first and after the last (after, before: indexes of contacts): unexplained (ids; an onset whose
             possible hit times touch two stretches is in both), loudest, sound: 'heard' (do NOT call it empty), 'silent' (no onset of 3 dB or
             more) or None (no sound to judge). miss_p: the chance that a hidden hit makes no onset, counted on hits that the finder
             missed. A reader may multiply its own doubt by miss_p, never by less.
  base, base_small    the count behind the chance; under 30 it is small. All of it is ONE film, one club, one phone."""
import argparse, json, math, os, re, shlex, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
import court_file

SR, MS = 48000, 48                                  # samples per second and per ms: every film is read at this rate
SOUND = 343.0                                       # m/s, dry air at 20 degrees C. 10 degrees more or less: 1 ms at 20 m
BANDS = (150, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 8000)
LOUD = 3.0                                          # dB: the smallest onset that counts
APART = 30                                          # ms: of two peaks nearer than this the higher one stays
DRY, SHARP = -4.0, 6.0                              # dB: a tail under the first and a start over the second: like a ball on the near glass
FLOOR = 1e-8                                        # -80 dB of full scale: below it a change is no sound
DIRECT_NEAR, DIRECT_FAR = (-.006, .008), (-.012, .018)      # s round distance / 343 (odd points of the film of the table)
LATE = .060                                         # s: the echoes of a far hit come up to so much after distance / 343
ERR_T = .014                                        # s: the finder's usual time error; a contact with a larger one gets a wider window
EDGE = .004                                         # s: a delay so near to that of the net is a hit at the net, on either side
ECHO, ECHO_DB = .12, 6.0                            # s, dB: see role 'echo'
NET_Y, LENGTH, WIDTH = 10.0, 20.0, 10.0             # m
BLOCK, MARGIN = 30.0, 1.0                           # s of sound worked at a time, and seen more at both sides
SMALL = 30                                          # a base under this is small
LOUDNESS_BINS = 3.0, 5.0, 8.0, 12.0                 # dB, lower edges
# THE TABLE. Counts, all of ONE film (IMG_7826: stereo, 48 kHz, phone on the near back glass, camera 1.75 m high), 28 rallies. Truth: the ball
# finder's racket contacts of confidence 0.95 or more in play, and hits labelled from pictures alone (no label whose maker used the sound).
# Loudness bins: 3 to 5, 5 to 8, 8 to 12, 12 dB and more.
CAL = dict(
    film='IMG_7826',
    # n true hits, and how many of them were heard in the direct window and late, by loudness; the rest was silent
    racket=dict(near=dict(n=56, direct=[4, 10, 11, 21], late=[0, 0, 0, 0]), far=dict(n=67, direct=[2, 7, 18, 10], late=[6, 11, 9, 0])),
    # onsets while the ball was seen and nobody hit it: voices, feet, other courts, the noise of the hall
    other=dict(seconds=268.0, count=[182, 54, 26, 13]),
    # balls on the near glass, found from the size of the ball in the pictures before and after: all were heard
    near_glass=dict(n=13, count=[0, 4, 2, 7]),
    # [like glass, all] of the onsets of 5 dB or more
    like_glass=dict(hit=[2, 97], other=[10, 93], near_glass=[10, 13]),
    # [right, all]: the delay is shorter, or longer, than that of the net; edge: within 4 ms of it; no_match: the contact itself was not heard
    half=dict(short=[46, 46], long=[41, 41], edge=[0, 3], no_match=[1, 2]),
    # [heard, all] of the finder's other contacts (floor, glass 0.95 or more, net, fence 0.8 or more)
    heard_if={'floor near': (3, 63), 'floor far': (8, 40), 'glass far': (6, 16), 'fence near': (0, 2), 'fence far': (2, 6), 'net near': (1, 6), 'net far': (0, 3), 'glass near': (13, 13)},
    # [silent, all]: hits that the finder missed and that a label from pictures has
    silent_if_missed=[5, 14],
    # hits, and balls on the near glass, that the finder does not have, per second: where it saw no ball for 0.1 s or more, and where it saw one
    hidden=dict(unseen=dict(per_s=0.3, glass_per_s=0.32, base=22), seen=dict(per_s=0.09, glass_per_s=0.0, base=2)))


class NoSound(Exception):
    """The film has no sound stream that ffmpeg can read."""


# ---------------------------------------------------------------- the sound of the film
def probe(film, ff):
    """-> the first sound stream that can be decoded: {'index' among the sound streams, 'codec', 'channels', 'rate'}. An iPhone film
    has a second one (apple_apac, 4 channels) that ffmpeg cannot read."""
    exe = [*ff[:-1], os.path.join(os.path.dirname(ff[-1]), 'ffprobe') if os.path.dirname(ff[-1]) else 'ffprobe']
    r = subprocess.run([*exe, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=codec_name,channels,sample_rate', '-of', 'json', film], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(f'ffprobe cannot read {film}: {r.stderr.strip()[-300:]}')
    for i, s in enumerate(json.loads(r.stdout or '{}').get('streams') or []):
        if s.get('codec_name') not in (None, 'unknown', 'none', 'apple_apac') and int(s.get('channels') or 0): return dict(index=i, codec=s['codec_name'], channels=int(s['channels']), rate=int(s.get('sample_rate') or 0))
    raise NoSound(f'{film} has no sound that ffmpeg can read')


def read_sound(film, stream, t0, t1, ff):
    """The sound from t0 to t1 (film seconds) -> (channels x samples at 48 kHz, True where the film has sound). Each piece goes to the
    place of its own time stamp, so that a sound track that starts late or has a hole stays in step with the pictures."""
    ch = min(2, stream['channels']); n = int(round((t1 - t0) * SR)); x = np.zeros((ch, n), np.float32); has = np.zeros(n, bool); seek = max(0., t0 - .2)
    r = subprocess.run([*ff, '-nostdin', '-hide_banner', '-loglevel', 'info', '-threads', '1', '-seek_timestamp', '1', '-ss', f'{seek:.4f}', '-to', f'{t1 + .1:.4f}', '-copyts', '-i', film, '-map', f"0:a:{stream['index']}", '-vn', '-sn', '-dn',
                        '-ac', str(ch), '-af', f'aresample={SR},ashowinfo', '-f', 'f32le', '-'], capture_output=True)
    at = [(float(m[1]), int(m[2])) for m in re.finditer(rb'pts_time:\s*(-?[0-9.]+).*?nb_samples:(\d+)', r.stderr)]; a = np.frombuffer(r.stdout[:len(r.stdout) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch).T; k = 0
    if r.returncode and not a.size: raise RuntimeError(f'ffmpeg cannot read the sound of {film} from {t0:.2f} to {t1:.2f} s: {r.stderr.decode(errors="replace").strip()[-300:]}')
    for t, m in at:
        i = int(round((t - t0) * SR)); lo, hi = max(0, i), min(n, i + min(m, a.shape[1] - k))
        if hi > lo: x[:, lo:hi] = a[:, k + lo - i:k + hi - i]; has[lo:hi] = True
        k += m
    return x, has


# ---------------------------------------------------------------- onsets
def dB(x): return 10 * np.log10(x)


def fast_length(n):
    """The next length of the form 2^a 3^b 5^c, for a quick transform."""
    best = 2 ** math.ceil(math.log2(n)); f = 1
    while f < best:
        g = f
        while g < best:
            k = g
            while k < n: k *= 2
            best = min(best, k); g *= 3
        f *= 5
    return best


def bandpass(n, lo, hi):
    """The response of a causal Butterworth band-pass filter (third order, as scipy.signal.butter) at the n / 2 + 1 frequencies of a transform."""
    warp = lambda f: np.tan(np.pi * np.minimum(f, SR * .4999) / SR); a, b = warp(lo), warp(hi); s = 1j * warp(np.fft.rfftfreq(n, 1 / SR)) + 1e-12j; q = (s * s + a * b) / ((b - a) * s); g = np.ones(len(q), complex)
    for k in range(3): g /= q - np.exp(1j * np.pi * (2 * k + 4) / 6)
    return g


def mean_over(E, a, b):
    """Mean of E (bands x ms) from a to b ms after each ms, and never under the floor."""
    n = E.shape[-1]; c = np.concatenate([np.zeros((*E.shape[:-1], 1)), np.cumsum(E, -1)], -1); i = np.arange(n); lo, hi = np.clip(i + a, 0, n), np.clip(i + b, 0, n)
    return (c[..., hi] - c[..., lo]) / np.maximum(hi - lo, 1) + FLOOR


def first_arrival(y, j):
    """y: the sound at 300 to 6000 Hz; j: the ms of the loudness peak -> the sample at which the background ends: the cut that
    makes the two parts, each with its own strength, most likely (45 ms before to 12 ms after the peak)."""
    a, b = max(0, (j - 45) * MS), min(len(y), (j + 12) * MS); w = y[a:b].astype(float) ** 2; n = len(w)
    if n < 12 * MS: return j * MS
    c = np.cumsum(w) + 1e-12; k = np.arange(2 * MS, n - 5 * MS); before, after = c[k] / k, (c[-1] - c[k]) / (n - k) + 1e-15
    return a + int(k[np.argmin(k * np.log(before) + (n - k) * np.log(after))])


def find_onsets(x, least=LOUD):
    """x: channels x samples at 48 kHz -> list of dicts with s (seconds from the first sample) and the features, in the order of time."""
    x = np.asarray(x, float); n = x.shape[1] // MS
    if n < 200: return []
    mix = x.sum(0) / len(x); one = x
    N = x.shape[1]; m = fast_length(N + SR // 5); F = np.fft.rfft(mix, m); hit = bandpass(m, 150, 2000)
    if len(x) == 2:                                 # two channels against each other would cancel: then the stronger one alone
        e = [float((np.fft.irfft(np.fft.rfft(c, m) * hit, m)[:N] ** 2).mean()) for c in x]
        if float((np.fft.irfft(F * hit, m)[:N] ** 2).mean()) < .25 * (e[0] + e[1]) / 2: mix = x[int(e[1] > e[0])]; F = np.fft.rfft(mix, m)
    per_ms = lambda y: (y[:n * MS] ** 2).reshape(n, MS).mean(1); E = np.array([per_ms(np.fft.irfft(F * bandpass(m, *b), m)) for b in BANDS])
    first, back = mean_over(E, 0, 20), mean_over(E, -60, -3); L = dB(first / back)[:3].mean(0); L[:60] = L[n - 20:] = 0
    top = np.lib.stride_tricks.sliding_window_view(np.pad(L, APART, constant_values=-99.), 2 * APART + 1).max(1); js = np.flatnonzero((L == top) & (L >= least))
    if not len(js): return []
    sharp = dB(mean_over(E, 0, 5) / mean_over(E, -25, -3))[1:5].mean(0); tail = dB(mean_over(E, 60, 150) / first)[:4].mean(0); y = np.fft.irfft(F * abs(bandpass(m, 300, 6000)) ** 2, m)[:N]; full = (abs(x) >= .985).any(0); out = []
    for j in js:
        i = first_arrival(y, int(j)); w = one[:, j * MS:(j + 20) * MS]; e = (w ** 2).mean(1) + FLOOR
        out.append(dict(s=i / SR, loudness=round(float(L[j]), 1), sharp=round(float(sharp[j]), 1), tail=round(float(tail[j]), 1), like_glass=bool(tail[j] < DRY and sharp[j] >= SHARP), side=round(float(dB(e[0] / e[1])), 1) if len(one) == 2 else None, clipped=bool(full[max(0, j - 5) * MS:(j + 20) * MS].sum() >= 3)))
    return sorted(out, key=lambda o: o['s'])


def film_onsets(film, stream, t0, t1, ff):
    """-> (onsets with t in film seconds, [[a, b]] without sound). A long span is worked in blocks; a peak near a join is seen whole by one of them."""
    out, holes = [], []; a = t0
    while a < t1:
        b = t1 if t1 - a < 1.5 * BLOCK else a + BLOCK; x, has = read_sound(film, stream, a - MARGIN, b + MARGIN, ff); ok = has & (abs(x).max(0) > 3e-5)
        ms = ok[:len(ok) // MS * MS].reshape(-1, MS).any(1); cuts = np.flatnonzero(np.diff(np.r_[0, (~ms).astype(int), 0])).tolist(); live = np.ones(len(ms), bool); t = lambda k: a - MARGIN + k / 1000
        for p, q in zip(cuts[::2], cuts[1::2]):
            if q - p < 100: continue                                                                # a tenth of a second under one step of 16 bits is no sound
            live[p:q] = False
            if min(b, t(q)) > max(a, t(p)): holes.append([round(max(a, t(p)), 3), round(min(b, t(q)), 3)])
        dead = lambda s: not live[max(0, int(s * 1000) - 62):int(s * 1000) + 20].all()              # the edge of a hole is no onset
        for o in find_onsets(x):
            s = o.pop('s')
            if a <= a - MARGIN + s < b and not dead(s): out.append(dict(t=round(a - MARGIN + s, 4), **o))
        a = b
    joined = []
    for h in holes:
        if joined and h[0] - joined[-1][1] < .002: joined[-1][1] = h[1]
        else: joined.append(h)
    return out, joined


# ---------------------------------------------------------------- chances
def chance(k, n):
    """k of n -> a chance that is never 0 or 1 (one more of each kind is counted in)."""
    return dict(p=round((k + 1) / (n + 2), 4), base=int(n), base_small=bool(n < SMALL))


def low_end(k, n):
    """The lower end of the 95 % range of k of n (Wilson)."""
    if not n: return 0.
    p, z = k / n, 1.96; return max(0., (p + z * z / 2 / n - z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n)) / (1 + z * z / n))


def loudness_bin(v): return max(0, sum(v >= e for e in LOUDNESS_BINS) - 1)


def rate(cal, b, times=1.0):
    """Onsets per second that no hit makes, in loudness bin b."""
    return times * (cal['other']['count'][b] + .5) / cal['other']['seconds']


def factor(cal, half, path, b, width, times=1.0):
    """How much more often a racket hit gives what was heard than chance does: (the best number, its careful end). path None: silence."""
    h = cal['racket'][half]; n = h['n']
    if path is None:
        k = n - sum(h['direct']) - sum(h['late']); q = math.exp(-width * sum(rate(cal, i, times) for i in range(4))); f = (k + 1) / (n + 2) / q
        return round(min(1., f), 3), round(min(1., f), 3)
    k = h[path][b]; r = width * rate(cal, b, times); c = cal['other']['count'][b]; r_high = r * (1 + 1.96 / math.sqrt(c + 1))
    return round((k + .5) / (n + 2) / r, 1), round(low_end(k, n) / r_high, 1)


def like(cal, who, b, glassy):
    """The chance that a sound of this maker ('hit', 'other', 'near_glass') is, or is not, like glass. Under 5 dB that was not counted."""
    k, n = cal['like_glass'][who]; p = (k + .5) / (n + 1); return 1. if b == 0 else p if glassy else 1 - p


def what_made_it(cal, o, unseen, times=1.0):
    """An onset without a contact: a racket hit that the finder does not have, the near glass, or something else? Each maker's sounds per second x the
    share of them that sound so. unseen: the finder saw no ball at that time; there it misses far more hits."""
    b, g = loudness_bin(o['loudness']), o['like_glass']; hid = cal['hidden']['unseen' if unseen else 'seen']; h, q = cal['racket'], cal['near_glass']; n = h['near']['n'] + h['far']['n']
    k = sum(h[e][w][b] for e in ('near', 'far') for w in ('direct', 'late')); hit = (k + .5) / (n + 1) * like(cal, 'hit', b, g); other = rate(cal, b, times) * like(cal, 'other', b, g); glass = (q['count'][b] + .5) / (q['n'] + 2) * like(cal, 'near_glass', b, g)
    a, c = hid['per_s'] * hit, hid['glass_per_s'] * glass; whole = a + other + c; base = min(k, cal['other']['count'][b], hid['base'], q['n']); keep = lambda p: round(min(.95, max(.01, p)), 3)
    usual = other / sum(rate(cal, i, times) for i in range(4)); return dict(p_racket=keep(a / whole), p_near_glass=keep(c / whole), factor=round(hit / usual, 2), factor_glass=round(hit / glass, 2), base=int(base), base_small=bool(base < SMALL))


# ---------------------------------------------------------------- contacts
def camera(doc, t):
    """The place of the camera (court metres) at film time t, or None: the court file knows no camera there."""
    try: return np.array(court_file.camera_at(doc, t)['C'], float)
    except court_file.NoCamera: return None


def half_of(y): return 'near' if y < NET_Y else 'far'


def travel(C, P): return float(np.linalg.norm(np.asarray(P, float) - C)) / SOUND


def window(half, err_t=0.):
    """(from, to, latest) in seconds after distance / speed of sound. A time error over the finder's usual one makes it wider."""
    lo, hi = DIRECT_NEAR if half == 'near' else DIRECT_FAR; w = max(0., min(.05, float(err_t or 0.)) - ERR_T); return lo - w, hi + w, (None if half == 'near' else max(LATE, hi + w))


def fits(o, c):
    """-> 'direct', 'late' or None: can the onset o be the sound of the contact c?"""
    d = o['t'] - c['expected_t']; lo, hi, last = c['window']
    return 'direct' if lo <= d <= hi else 'late' if last is not None and hi < d <= last else None


def match(contacts, onsets, free):
    """One onset for one contact: the direct ones first, the louder first. Fills c['onset'] and c['path']; takes the ids out of free."""
    pairs = [(path != 'direct', -o['loudness'], c['index'], c, o, path) for c in contacts for o in onsets if o['id'] in free for path in [fits(o, c)] if path]
    for *_, c, o, path in sorted(pairs, key=lambda q: q[:3]):
        if c['onset'] is None and o['id'] in free: c['onset'], c['path'] = o['id'], path; free.discard(o['id'])


def half_by_delay(cal, C, t, onsets, heard=True):
    """The half of the court of a hit at time t from the delay alone. Only where the camera stands behind one half: else both have the same delays.
    heard: the sound fits the place that the finder gave. When it does not, it is as often another sound (counted apart)."""
    ends = [travel(C, (WIDTH / 2, y, 1.)) for y in (0., NET_Y, LENGTH)]; near_first = ends[0] < ends[2]
    if abs(ends[2] - ends[0]) < .5 * LENGTH / SOUND: return None
    a, b = min(ends) + DIRECT_NEAR[0], max(ends) + DIRECT_FAR[1]; q = [o for o in onsets if a <= o['t'] - t <= b]
    if not q: return None
    top = max(o['loudness'] for o in q); o = next(o for o in q if o['loudness'] >= top - ECHO_DB); short = o['t'] - t < ends[1]; kind = 'no_match' if not heard else 'edge' if abs(o['t'] - t - ends[1]) < EDGE else 'short' if short else 'long'; k, n = cal['half'][kind]
    return dict(half='near' if short == near_first else 'far', by=kind, delay_ms=round(1000 * (o['t'] - t), 1), **chance(k, n))


def judge(cal, court, contacts, unseen, onsets, holes, t0, t1):
    """One span. contacts: the finder's own dicts, in the order of time; unseen: its [[a, b]] without the ball -> the span of the output."""
    onsets = [dict(id=i, **o) for i, o in enumerate(sorted(onsets, key=lambda o: o['t']))]; by_id = {o['id']: o for o in onsets}; missing = lambda a, b: any(p < b and q > a for p, q in holes); out = []
    for i, c in enumerate(contacts):
        C = camera(court, c['t']); half = half_of(c['P'][1]); d = travel(C, c['P']) if C is not None else None; row = dict(index=i, t=c['t'], kind=c['kind'], conf=c.get('conf'), half=half, distance=None if d is None else round(d * SOUND, 2), expected_t=None if d is None else round(c['t'] + d, 4), heard=None, onset=None, path=None)
        if d is None: row['why'] = 'no camera at this time'
        else:
            row['window'] = window(half, c.get('err_t'))
            if missing(row['expected_t'] + row['window'][0], row['expected_t'] + (row['window'][2] or row['window'][1])): row['why'] = 'no sound at this time'
        out.append(row)
    can = [r for r in out if 'why' not in r]; free = set(by_id); match([r for r in can if r['kind'] == 'racket'], onsets, free); keep = []
    for o in onsets:                                # what comes just after a sound that is not much weaker is its echo
        e = next((k for k in reversed(keep) if 0 < o['t'] - k['t'] < ECHO and k['loudness'] >= o['loudness'] - ECHO_DB), None); o['role'] = 'contact' if o['id'] not in free else 'echo' if e else 'unexplained'
        if o['role'] == 'echo': o['echo_of'] = e['id']
        else: keep.append(o)
    others = [r for r in can if r['kind'] != 'racket']; match(others, onsets, {o['id'] for o in onsets if o['role'] == 'unexplained'})
    gone_s = sum(max(0., min(q, t1) - max(p, t0)) for p, q in holes); seconds = max(1e-6, t1 - t0 - gone_s); lone = [o for o in onsets if o['role'] == 'unexplained' and t0 <= o['t'] <= t1]; usual = sum(cal['other']['count']) / cal['other']['seconds']; own = len(lone) / seconds
    times = max(1., own / usual) if len(lone) >= 10 else 1.                                        # a louder place than the film of the table: a match is worth less
    for r in can:
        lo, hi, last = r.pop('window'); o = by_id.get(r['onset']); r['heard'] = o is not None; h = cal['racket'][r['half']]; r['p_heard_if_racket'] = chance(sum(h['direct']) + sum(h['late']), h['n'])
        r['p_heard_by_chance'] = round(1 - math.exp(-((last or hi) - lo) * times * usual), 4)
        if r['kind'] != 'racket': k = cal['heard_if'].get(f"{r['kind']} {r['half']}"); r['p_heard_if_other'] = chance(*k) if k else None
        if o: r.update(loudness=o['loudness'], delay_ms=round(1000 * (o['t'] - r['t']), 1), delay_error_ms=round(1000 * (o['t'] - r['expected_t']), 1), clipped=o['clipped'], like_glass=o['like_glass'])
        r['factor'], r['factor_low'] = factor(cal, r['half'], r['path'], loudness_bin(o['loudness']) if o else None, (hi - lo) if r['path'] == 'direct' else (last - hi) if r['path'] == 'late' else (last or hi) - lo, times)
        if o and r['half'] == 'near' and r['kind'] == 'racket': b = loudness_bin(o['loudness']); r['factor_glass'] = round(like(cal, 'hit', b, o['like_glass']) / like(cal, 'near_glass', b, o['like_glass']), 2)
        r['base'], r['base_small'] = h['n'], h['n'] < SMALL
        if r['kind'] == 'racket': r['half_by_delay'] = half_by_delay(cal, camera(court, r['t']), r['t'], onsets, r['heard'])
    for o in onsets:
        if o['role'] != 'unexplained': continue
        C = camera(court, o['t'])
        if C is None: near, far = 0., math.hypot(LENGTH, WIDTH) / SOUND
        else: near, far = 0. if 0 <= C[0] <= WIDTH and 0 <= C[1] <= LENGTH else travel(C, (min(WIDTH, max(0., C[0])), min(LENGTH, max(0., C[1])), C[2])), max(travel(C, (x, y, 0.)) for x in (0., WIDTH) for y in (0., LENGTH))
        o['hit_t0'], o['hit_t1'] = round(o['t'] - far - LATE, 4), round(o['t'] - near - DIRECT_NEAR[0], 4)
        dark = any(b - a >= .1 and a < o['hit_t1'] and b > o['t'] - far - DIRECT_FAR[1] for a, b in unseen); o.update(ball_seen=not dark, **what_made_it(cal, o, dark, times))
        at = next((r for r in others if r['onset'] == o['id']), None)
        if at: o['at_contact'] = dict(index=at['index'], kind=at['kind'])
    marks = [(None, t0)] + [(i, c['t']) for i, c in enumerate(contacts)] + [(None, t1)]; stretches = []
    for (i, a), (j, b) in zip(marks[:-1], marks[1:]):
        ids = [o['id'] for o in onsets if o['role'] == 'unexplained' and o['hit_t0'] < b and o['hit_t1'] > a]; m = chance(*cal['silent_if_missed']); gone = missing(a, b + LATE)
        stretches.append(dict(after=i, before=j, t0=a, t1=b, unexplained=ids, sound='heard' if ids else None if gone else 'silent', loudest=max((by_id[k]['loudness'] for k in ids), default=None), miss_p=1. if gone else m['p'], base=m['base'], base_small=m['base_small']))
    return dict(t0=t0, t1=t1, sound='none' if seconds < 1e-3 else 'part' if gone_s else 'ok', no_sound=[[max(p, t0), min(q, t1)] for p, q in holes if q > t0 and p < t1], rates=dict(unexplained_per_s=round(own, 2), table_per_s=round(usual, 2), used_times=round(times, 2)), onsets=onsets, contacts=out, stretches=stretches)


# ---------------------------------------------------------------- the command
def witness(film, court, finder, spans=None, ff=('ffmpeg',), cal=None):
    """film: a path; court, finder: a path or the document; spans: [(t0, t1)] in film seconds, None: those of the finder -> the output.
    With spans of its own a contact of the output says from which span of the finder it comes: finder_span, finder_index."""
    cal = cal or CAL; ff = list(ff); court, finder = court_file.read(court), court_file.read(finder); court_file.need(court)
    if not court.get('camera') and court.get('camera_4k'): court = dict(court, camera=court['camera_4k'])
    try: stream = probe(film, ff)
    except NoSound: stream = None
    seen = finder.get('spans') or []; out = []
    for t0, t1 in spans or [(s['t0'], s['t1']) for s in seen]:
        own = [(i, s) for i, s in enumerate(seen) if s['t0'] < t1 and s['t1'] > t0 and (spans or (s['t0'], s['t1']) == (t0, t1))]
        rows = sorted(((c['t'], i, k, c) for i, s in own for k, c in enumerate(s['contacts']) if t0 <= c['t'] <= t1), key=lambda r: r[:3]); cur = t0; dark = [tuple(u) for _, s in own for u in s.get('unseen') or []]
        for a, b in sorted((s['t0'], s['t1']) for _, s in own) + [(t1, t1)]:                        # where no finder looked, nobody saw the ball
            if a > cur: dark.append((cur, a))
            cur = max(cur, b)
        onsets, holes = film_onsets(film, stream, t0, t1 + 2 * LATE, ff) if stream else ([], [[t0, t1 + 2 * LATE]])
        r = judge(cal, court, [c for *_, c in rows], dark, onsets, holes, t0, t1)
        for c, (_, i, k, _c) in zip(r['contacts'], rows): c['finder_span'], c['finder_index'] = i, k
        out.append(r)
    return dict(film=os.path.basename(film), sound=dict(stream, read_at=SR, read_channels=min(2, stream['channels'])) if stream else None, speed_of_sound=SOUND, cal=cal, spans=out)


def spans_of(text):
    """'3324-3326,-0.2-1.5' -> [(3324.0, 3326.0), (-0.2, 1.5)]"""
    out = []
    for s in text.split(','):
        m = re.fullmatch(r'\s*(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\s*', s)
        if not m or float(m[2]) <= float(m[1]): raise SystemExit(f'--spans: "{s}" is not t0-t1 in seconds with t1 after t0')
        out.append((float(m[1]), float(m[2])))
    return out


def save(doc, path):
    """Whole or not at all: a reader never meets half a file."""
    part = f'{path}.{os.getpid()}.part'
    try:
        with open(part, 'w') as fh: json.dump(doc, fh)
        os.replace(part, path)
    finally:
        if os.path.exists(part): os.remove(part)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0]); a.add_argument('--film', required=True); a.add_argument('--court', required=True, help='court.json with an exact camera (court_find.py)')
    a.add_argument('--finder', required=True, help='the output of ball_exact.py'); a.add_argument('--out', required=True); a.add_argument('--spans', default='', help='t0-t1,t0-t1 in film seconds; empty = the spans of the finder')
    a.add_argument('--ffmpeg', default='ffmpeg', help='the command, with a lock before it if other work reads the film'); a = a.parse_args(argv)
    r = witness(a.film, a.court, a.finder, spans_of(a.spans) if a.spans else None, shlex.split(a.ffmpeg)); save(r, a.out)
    for s in r['spans']:
        k = [c for c in s['contacts'] if c['kind'] == 'racket']; print(f"{s['t0']:.2f}-{s['t1']:.2f}: sound {s['sound']}, {sum(c['heard'] is True for c in k)} of {len(k)} racket contacts heard, {sum(o['role'] == 'unexplained' for o in s['onsets'])} onsets without a contact", flush=True)


if __name__ == '__main__': main()
