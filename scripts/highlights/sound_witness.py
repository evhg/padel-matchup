#!/usr/bin/env python3
"""sound_witness.py: what does the SOUND of the film say about the contacts that the ball finder saw, and about those it missed?

  python sound_witness.py --film IN.MOV --court court.json --finder finder.json --out witness.json [--spans t0-t1,...]

A second witness beside the pictures. It reads the sound of the finder's spans (never the picture), finds each sudden sound
(an "onset"), and holds it against the contacts of the finder (ball_exact.py). It needs numpy and ffmpeg. No network is used.

WHAT "HEARD" SUPPORTS: a sudden sound came from about this distance within the window of this contact's time. So something was hit there and
then. It does NOT support the KIND: a racket, the glass, the fence and the floor can all make it. Use it for "a contact happened here", never for
"this was a racket". (Of 13 balls on the glass at the phone all 13 were heard, as loud as rackets.) The far window is 72 ms wide: a contact
whose time is wrong by up to 50 ms is often still "heard" there, by the sound of the true one.

  1. loudness   both channels added; the energy of the next 20 ms against the 60 ms before, in dB, mean of three bands
                (150-500, 500-1000, 1000-2000 Hz). An onset is a peak of 3 dB or more, 30 ms apart from a higher one.
  2. time       the first moment at which the sound (300-6000 Hz) is no longer the background (Akaike's test for two halves).
  3. echoes     marked before any match. An onset that comes 0.12 s or less after one that is as loud or louder may be its echo. A contact
                that only such an onset fits gets no lift.
  4. match      a hit at the place P is heard |P - camera| / 343 s later. The camera is the one that the court file gives for
                that time of the film. "direct": the onset is where it must be. "late" (far half only): up to 60 ms later. There the
                loudest sound is often an echo: off the roof (13.6 m high on the film of the table), or off the far glass.
  5. chances    counts of one film (CAL below), each with its base. No chance is 0 or 1. Where the place of a new film is louder
                than that film (more onsets away from the contacts), a match is worth less.

"near" is the half on the CAMERA's side of the net, whichever back wall that is. The table was counted with a phone at a back wall. For a camera
elsewhere (more than 1 m in front of a back wall, or beside the court) every number of the table is None, with why.

What it can NOT say, so it does not:
  - what kind of contact a sound was, see above.
  - that play has ended. (Tried: right within 1 s on 11 of 73 points.)
  - that a stretch hides no hit. Silence only makes a hidden hit less likely, by `miss_p`, and that is a large number.
  - for sure racket or NEAR GLASS. like_glass (sharp, and over at once) has 10 of the 13 glass balls and 2 of 96 rackets, but its two limits were
    chosen with these 13 in sight, and a racket hit very near the phone (1.5 m) sounds so too. A weak hint.

Output: {'film', 'sound' (None: the film has none; index: the stream that was read; not_read: other streams that could be read too), 'heard_means',
'speed_of_sound', 'cal', 'spans': [{'t0', 't1', 'sound' ('ok', 'part', 'none'), 'no_sound' (parts without sound), 'not_judged' (those, and up to
18 ms beside them, where an onset cannot be measured), 'rates', 'onsets', 'contacts', 'stretches'}]}. All times are film seconds, the clock of the
finder. Tests: test_sound_witness.py

How to read it:
  onsets     (.12 s before t0 to .12 s after t1) id, t (arrival at the phone), loudness (dB), sharp (dB: the first 5 ms, .5-8 kHz), tail (dB: 60-150 ms
             after, against the first 20 ms; None: the sound ends there), like_glass (tail under -4 and sharp 6 or more), side (dB, left against
             right; None: one channel), clipped (the recording was full: the loudness is a lower limit), hit_t0 and hit_t1 (when it can have been
             made, anywhere on the court). role: 'contact' (a racket contact of the finder is at the right time for it), 'echo' (it may be one:
             echo_of; a real hit can hide in it), 'unexplained'.
             An unexplained one has p_racket, the chance that it is a racket hit on this court that the finder does not have, p_near_glass,
             ball_seen (did the finder see the ball then), and for a reader with its own prior what the sound alone says: factor (hit against
             other sounds), factor_glass (hit against near glass). at_contact: a floor, net or glass contact of the finder is at the same
             moment. Those are seldom heard, so it stays unexplained.
  contacts   index (in this span, by time), finder_span and finder_index (in the finder's file), t, kind, conf, half, distance (m), expected_t. heard:
             True, False, or None with why (no place, no sound there, no camera, camera not at a back wall). maybe_echo: only a possible echo fits.
             onset (its id), path ('direct', 'late'), loudness, delay_ms, delay_error_ms (against distance / 343), p_heard_if_racket (would a real
             hit in this half be heard?), p_heard_if_other (such a floor, glass, fence or net contact), p_heard_by_chance (does a window at a random
             time inside a rally hold any onset?). Racket contacts also have:
             factor_any_contact: how much more often a contact gives this (this loudness and path) than a random time in a rally does; under 1
             when nothing was heard. factor_any_contact_careful: its careful end. Multiply the odds of "a contact happened here" by it, and
             nothing else. Both are 1 where the sound may be an echo, or where the table has no such hit (why_no_lift).
             factor_glass (near half): racket against near glass, the only number here about the kind; its base is 13.
             half_by_delay {'half', 'p', 'by', 'delay_ms'}, or None with half_by_delay_why: the half that the delay of the MATCHED sound means.
             The match has used the place already, so this repeats the place and cannot correct it. It is no third witness.
             A contact that is not heard is NOT a false contact: about 1 of 5 true near hits is silent.
  stretches  from one contact to the next, before the first and after the last (after, before: indexes of contacts). A stretch with a hole in the
             sound comes in parts, and only the part without sound has no statement. unexplained, echoes (ids; an onset whose possible hit
             times touch two stretches is in both), loudest, loudest_echo, sound: 'heard' (an unexplained onset: do NOT call it empty), 'echoes'
             (only possible echoes: a hit can hide there), 'silent' (no onset of 3 dB or more) or None (no sound to judge). miss_p: the chance
             that a hidden hit makes no onset, or only one that is taken for an echo, counted on hits that the finder missed; None: no statement.
             A reader may multiply its own doubt by miss_p, never by less.
  base, base_small    the smallest count behind any number of that entry; under 30 it is small. All of it is ONE film, one club, one phone."""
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
ECHO = .12                                          # s: a sound so soon after one that is as loud or louder may be its echo
SETTLE, CUT = .018, .005                            # s: after a part without sound, and before one, no onset can be measured
LENGTH, WIDTH = 20.0, 10.0                          # m
BEHIND = 1.0                                        # m: the phone of the table stands at a back wall. In front of it by more than this the table does not fit
BLOCK, MARGIN = 30.0, 1.0                           # s of sound worked at a time, and seen more at both sides
SMALL = 30                                          # a base under this is small
LOUDNESS_BINS = 3.0, 5.0, 8.0, 12.0                 # dB, lower edges
MEANS = 'a sudden sound came from about this distance within the window of the time of the contact: a contact happened there. Not which kind: racket, glass, fence and floor can all make it'
HALF_MEANS = 'half_by_delay repeats the place of the finder: that place chose the sound. It is no witness of its own (independent: false). Do not count it as new evidence for the half'
# THE TABLE. Counts, all of ONE film (IMG_7826: stereo, 48 kHz, phone on the near back glass, camera 1.75 m high), 28 rallies. Truth: the ball
# finder's racket contacts of confidence 0.95 or more in play, and hits labelled from pictures alone. No count uses a label whose maker heard the
# sound. Loudness bins: 3 to 5, 5 to 8, 8 to 12, 12 dB and more.
CAL = dict(
    film='IMG_7826',
    # n true hits; how many were heard at the expected time, late, or only by what may be an echo of an earlier sound, by loudness; the rest was silent
    racket=dict(near=dict(n=56, direct=[4, 10, 11, 21], late=[0, 0, 0, 0], echo=[0, 0, 0, 0]),
                far=dict(n=67, direct=[2, 6, 18, 10], late=[5, 11, 9, 0], echo=[1, 1, 0, 0])),
    # false sounds: every onset at random times INSIDE the rallies, 0.15 s or more from each racket contact of the finder and each label from pictures.
    # Echoes, near glass, unlabelled hits are all in it. high: the upper end of the 95 % range per second, over whole rallies (they do not come evenly)
    inside=dict(near=dict(seconds=371.3, count=[312, 99, 61, 49], high=[1.089, 0.357, 0.224, 0.184]),
                far=dict(seconds=371.3, count=[324, 100, 63, 48], high=[1.127, 0.359, 0.234, 0.18])),
    # unexplained onsets while the ball was seen and nobody hit it: voices, feet, other courts, the noise of the hall
    other=dict(seconds=277.0, count=[200, 61, 32, 14]),
    # balls on the near glass, found from the size of the ball in the pictures before and after: all were heard
    near_glass=dict(n=13, count=[0, 4, 2, 7]),
    # [like glass, all] of the onsets of 5 dB or more
    like_glass=dict(hit=[2, 96], other=[12, 107], near_glass=[10, 13]),
    # [right, all]: the delay of the matched sound is shorter, or longer, than that of the net; edge: within 4 ms of it
    half=dict(short=[45, 45], long=[58, 58], edge=[1, 4]),
    # [heard, all] of the finder's other contacts (floor, glass 0.95 or more, net, fence 0.8 or more)
    heard_if={'floor far': (8, 40), 'glass far': (6, 16), 'floor near': (4, 63), 'fence far': (2, 6), 'net near': (1, 6), 'fence near': (0, 2), 'net far': (0, 3), 'glass near': (13, 13)},
    # [no onset but perhaps an echo, all]: hits that the finder missed and that a label from pictures has
    silent_if_missed=[7, 14],
    # hits, and balls on the near glass, that the finder does not have, per second: where it saw no ball for 0.1 s or more, and where it saw one.
    # A base of 0: none was met in that time, and half a one is counted
    hidden=dict(unseen=dict(per_s=0.34, glass_per_s=0.34, base=24, glass_base=13, seconds=92.1),
                seen=dict(per_s=0.08, glass_per_s=0.011, base=3, glass_base=0, seconds=43.7)))


class NoSound(Exception):
    """The film has no sound stream that ffmpeg can read."""


# ---------------------------------------------------------------- the sound of the film
def probe(film, ff):
    """-> the first sound stream that can be decoded: {'index' among the sound streams, 'codec', 'channels', 'rate', 'not_read': the
    other streams that could be decoded too}. An iPhone film has a second one (apple_apac, 4 channels) that ffmpeg cannot read."""
    exe = [*ff[:-1], os.path.join(os.path.dirname(ff[-1]), 'ffprobe') if os.path.dirname(ff[-1]) else 'ffprobe']
    r = subprocess.run([*exe, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=codec_name,channels,sample_rate', '-of', 'json', film], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(f'ffprobe cannot read {film}: {r.stderr.strip()[-300:]}')
    can = [dict(index=i, codec=s['codec_name'], channels=int(s['channels']), rate=int(s.get('sample_rate') or 0)) for i, s in enumerate(json.loads(r.stdout or '{}').get('streams') or []) if s.get('codec_name') not in (None, 'unknown', 'none', 'apple_apac') and int(s.get('channels') or 0)]
    if can: return dict(can[0], not_read=[s['index'] for s in can[1:]])
    raise NoSound(f'{film} has no sound that ffmpeg can read')


def read_sound(film, stream, t0, t1, ff):
    """The sound from t0 to t1 (film seconds) -> (channels x samples at 48 kHz, True where the film has sound). Each piece goes to the
    place of its own time stamp, so that a sound track that starts late or has a hole stays in step with the pictures."""
    ch = min(2, stream['channels']); n = int(round((t1 - t0) * SR)); x = np.zeros((ch, n), np.float32); has = np.zeros(n, bool); seek = max(0., t0 - .2)
    r = subprocess.run([*ff, '-nostdin', '-hide_banner', '-loglevel', 'info', '-threads', '1', '-seek_timestamp', '1', '-ss', f'{seek:.4f}', '-to', f'{t1 + .1:.4f}', '-copyts', '-i', film, '-map', f"0:a:{stream['index']}", '-vn', '-sn', '-dn',
                        '-ac', str(ch), '-af', f'aresample={SR},ashowinfo', '-f', 'f32le', '-'], capture_output=True)
    at = [(float(m[1]), int(m[2])) for m in re.finditer(rb'pts_time:\s*(-?[0-9.]+).*?nb_samples:(\d+)', r.stderr)]; a = np.frombuffer(r.stdout[:len(r.stdout) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch).T; k = 0
    if r.returncode: raise RuntimeError(f'ffmpeg cannot read the sound of {film} from {t0:.2f} to {t1:.2f} s: {r.stderr.decode(errors="replace").strip()[-300:]}')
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


def mean_over(E, a, b, live):
    """Mean of E (bands x ms) from a to b ms after each ms, over the ms that have sound, and never under the floor; and how many ms those are."""
    n = E.shape[-1]; add = lambda v: np.concatenate([np.zeros((*v.shape[:-1], 1)), np.cumsum(v, -1)], -1); c, w = add(E * live), add(live.astype(float)); i = np.arange(n); lo, hi = np.clip(i + a, 0, n), np.clip(i + b, 0, n); k = w[hi] - w[lo]
    return (c[..., hi] - c[..., lo]) / np.maximum(k, 1) + FLOOR, k


def first_arrival(y, j, lo=0, hi=1 << 60):
    """y: the sound at 300 to 6000 Hz; j: the ms of the loudness peak -> the sample at which the background ends: the cut that
    makes the two parts, each with its own strength, most likely (45 ms before to 12 ms after the peak, and
    never over the edge of the sound: lo, hi in ms)."""
    a, b = max(0, lo, j - 45) * MS, min(len(y), min(hi, j + 12) * MS); w = y[a:b].astype(float) ** 2; n = len(w)
    if n < 12 * MS: return j * MS
    c = np.cumsum(w) + 1e-12; k = np.arange(2 * MS, n - 5 * MS); before, after = c[k] / k, (c[-1] - c[k]) / (n - k) + 1e-15
    return a + int(k[np.argmin(k * np.log(before) + (n - k) * np.log(after))])


def find_onsets(x, least=LOUD, live=None):
    """x: channels x samples at 48 kHz; live: for each ms, is there sound (None: everywhere) -> list of dicts with s (seconds from the first
    sample) and the features, in the order of time. Next to a part without sound the background is what is left of it, 10 ms or more."""
    x = np.asarray(x, float); n = x.shape[1] // MS
    if n < 200: return []
    live = np.ones(n, bool) if live is None else np.asarray(live[:n], bool).copy(); q = np.flatnonzero(np.diff(np.r_[False, live].astype(int)) > 0); ends = np.append(np.flatnonzero(np.diff(np.r_[live, False].astype(int)) < 0) + 1, n)
    for k in q: live[k:k + round(1000 * SETTLE) - 10] = False                                        # the filters swing in: that is no background
    mix = x.sum(0) / len(x); one = x
    N = x.shape[1]; m = fast_length(N + SR // 5); F = np.fft.rfft(mix, m); hit = bandpass(m, 150, 2000)
    if len(x) == 2:                                 # two channels against each other would cancel: then the stronger one alone
        e = [float((np.fft.irfft(np.fft.rfft(c, m) * hit, m)[:N] ** 2).mean()) for c in x]
        if float((np.fft.irfft(F * hit, m)[:N] ** 2).mean()) < .25 * (e[0] + e[1]) / 2: mix = x[int(e[1] > e[0])]; F = np.fft.rfft(mix, m)
    per_ms = lambda y: (y[:n * MS] ** 2).reshape(n, MS).mean(1); E = np.array([per_ms(np.fft.irfft(F * bandpass(m, *b), m)) for b in BANDS])
    (first, k1), (back, k2) = mean_over(E, 0, 20, live), mean_over(E, -60, -3, live); L = np.where(live & (k1 >= 1000 * CUT) & (k2 >= 7), dB(first / back)[:3].mean(0), 0)
    top = np.lib.stride_tricks.sliding_window_view(np.pad(L, APART, constant_values=-99.), 2 * APART + 1).max(1); js = np.flatnonzero((L == top) & (L >= least))
    if not len(js): return []
    sharp = dB(mean_over(E, 0, 5, live)[0] / mean_over(E, -25, -3, live)[0])[1:5].mean(0); after, k3 = mean_over(E, 60, 150, live); tail = np.where(k3 >= 45, dB(after / first)[:4].mean(0), np.nan); y = np.fft.irfft(F * abs(bandpass(m, 300, 6000)) ** 2, m)[:N]; full = (abs(x) >= .985).any(0); out = []
    for j in js:
        i = first_arrival(y, int(j), int(q[q <= j][-1]) + round(1000 * SETTLE) - 10, int(ends[ends > j][0])); w = one[:, j * MS:(j + 20) * MS]; e = (w ** 2).mean(1) + FLOOR
        out.append(dict(s=i / SR, loudness=round(float(L[j]), 1), sharp=round(float(sharp[j]), 1), tail=None if np.isnan(tail[j]) else round(float(tail[j]), 1), like_glass=None if np.isnan(tail[j]) else bool(tail[j] < DRY and sharp[j] >= SHARP), side=round(float(dB(e[0] / e[1])), 1) if len(one) == 2 else None, clipped=bool(full[max(0, j - 5) * MS:(j + 20) * MS].sum() >= 3)))
    return sorted(out, key=lambda o: o['s'])


def film_onsets(film, stream, t0, t1, ff):
    """-> (onsets with t in film seconds, [[a, b]] without sound, also just before t0 and after t1). A long span is worked in blocks; a peak near
    a join is seen whole by one of them."""
    out, holes = [], []; a = t0
    while a < t1:
        b = t1 if t1 - a < 1.5 * BLOCK else a + BLOCK; x, has = read_sound(film, stream, a - MARGIN, b + MARGIN, ff); ok = has & (abs(x).max(0) > 3e-5)
        ms = ok[:len(ok) // MS * MS].reshape(-1, MS).any(1); cuts = np.flatnonzero(np.diff(np.r_[0, (~ms).astype(int), 0])).tolist(); live = np.ones(len(ms), bool); t = lambda k: a - MARGIN + k / 1000; lo, hi = a - MARGIN * (a == t0), b + MARGIN * (b == t1)
        for p, q in zip(cuts[::2], cuts[1::2]):
            if q - p < 100: continue                                                                # a tenth of a second under one step of 16 bits is no sound
            live[p:q] = False
            if min(hi, t(q)) > max(lo, t(p)): holes.append([round(max(lo, t(p)), 3), round(min(hi, t(q)), 3)])
        for o in find_onsets(x, live=live):
            s = o.pop('s')
            if a <= a - MARGIN + s < b: out.append(dict(t=round(a - MARGIN + s, 4), **o))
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


def inner(p):
    """No chance is 0 or 1, not even by rounding."""
    return round(min(.9999, max(.0001, p)), 4)


def loudness_bin(v): return max(0, sum(v >= e for e in LOUDNESS_BINS) - 1)


def rate(cal, b, times=1.0):
    """Unexplained onsets per second that neither a hit nor the near glass makes, in loudness bin b, while the ball is seen."""
    return times * (cal['other']['count'][b] + .5) / cal['other']['seconds']


def by_chance(cal, half, width, times=1.0):
    """The chance that a window of this width holds any onset at a random time inside a rally, away from the known hits."""
    c = cal['inside'][half]; n = sum(c['count']); return dict(p=inner(1 - math.exp(-width * times * (n + .5) / c['seconds'])), base=n, base_small=n < SMALL)


def contact_factor(cal, half, path, b, width, times=1.0):
    """How much more often a true contact (counted on racket hits) gives such a sound in its window than a random time inside a rally does:
    (the best number, its careful end, the smallest base, does the table know such a hit). path None: silence. The careful end divides the
    lower end of the 95 % range of the hits (Wilson) by the upper end of that of the false sounds (over whole rallies)."""
    h, c = cal['racket'][half], cal['inside'][half]; n = h['n']; base = min(n, c['count'][b] if path else sum(c['count']))
    if path is None:
        k = n - sum(h['direct']) - sum(h['late']) - sum(h['echo']); f = max(.001, round(min(1., (k + 1) / (n + 2) * math.exp(width * times * sum(c['count']) / c['seconds'])), 3)); return f, f, base, True
    k = h[path][b]; r = width * times / c['seconds']
    if not k: return 1., 1., base, False
    return max(.001, round((k + .5) / (n + 2) / (r * (c['count'][b] + .5)), 3)), max(.001, round(low_end(k, n) / (width * times * c['high'][b]), 3)), base, True


def like(cal, who, b, glassy):
    """The chance that a sound of this maker ('hit', 'other', 'near_glass') is, or is not, like glass. Under 5 dB that was not counted
    (nor where the end of the sound hides the tail: None)."""
    k, n = cal['like_glass'][who]; p = (k + .5) / (n + 1); return 1. if b == 0 or glassy is None else p if glassy else 1 - p


def what_made_it(cal, o, unseen, times=1.0):
    """An onset without a contact: a racket hit that the finder does not have, the near glass, or something else? Each maker's sounds per second x the
    share of them that sound so. unseen: the finder saw no ball at that time; there it misses far more hits."""
    b, g = loudness_bin(o['loudness']), o['like_glass']; hid = cal['hidden']['unseen' if unseen else 'seen']; h, q = cal['racket'], cal['near_glass']; n = h['near']['n'] + h['far']['n']
    k = sum(h[e][w][b] for e in ('near', 'far') for w in ('direct', 'late')); hit = (k + .5) / (n + 1) * like(cal, 'hit', b, g); other = rate(cal, b, times) * like(cal, 'other', b, g); glass = (q['count'][b] + .5) / (q['n'] + 2) * like(cal, 'near_glass', b, g)
    a, c = hid['per_s'] * hit, hid['glass_per_s'] * glass; whole = a + other + c; base = min(k, cal['other']['count'][b], hid['base'], hid['glass_base'], q['n']); keep = lambda p: round(min(.95, max(.01, p)), 3)
    usual = other / sum(rate(cal, i, times) for i in range(4)); return dict(p_racket=keep(a / whole), p_near_glass=keep(c / whole), factor=max(.01, round(hit / usual, 2)), factor_glass=max(.01, round(hit / glass, 2)), base=int(base), base_small=bool(base < SMALL))


# ---------------------------------------------------------------- contacts
def camera(doc, t):
    """The place of the camera (court metres) at film time t, or None: the court file knows no camera there."""
    try: return np.array(court_file.camera_at(doc, t)['C'], float)
    except court_file.NoCamera: return None


def back_wall(C):
    """0 or 20: the y of the back wall at which (or behind which) this camera stands. None: neither. The table was counted at a back wall only."""
    if C is None or not -.5 <= C[0] <= WIDTH + .5: return None
    return 0. if C[1] <= BEHIND else LENGTH if C[1] >= LENGTH - BEHIND else None


def half_of(C, y):
    """'near': the half on the camera's own side of the net. None: the camera has no own side."""
    w = back_wall(C); return None if w is None else 'near' if abs(y - w) < LENGTH / 2 else 'far'


def place(c):
    """The place of a contact, or None: the finder gave none, or not three numbers."""
    P = c.get('P'); ok = isinstance(P, (list, tuple, np.ndarray)) and len(P) == 3 and all(isinstance(v, (int, float, np.number)) and math.isfinite(v) for v in P); return P if ok else None


def travel(C, P): return float(np.linalg.norm(np.asarray(P, float) - C)) / SOUND


def window(half, err_t=0.):
    """(from, to, latest) in seconds after distance / speed of sound. A time error over the finder's usual one makes it wider."""
    lo, hi = DIRECT_NEAR if half == 'near' else DIRECT_FAR; w = max(0., min(.05, float(err_t or 0.)) - ERR_T); return lo - w, hi + w, (None if half == 'near' else max(LATE, hi + w))


def fits(o, c):
    """-> 'direct', 'late' or None: can the onset o be the sound of the contact c?"""
    d = o['t'] - c['expected_t']; lo, hi, last = c['window']
    return 'direct' if lo <= d <= hi else 'late' if last is not None and hi < d <= last else None


def match(contacts, onsets, free):
    """One onset for one contact: possible echoes last, the direct ones first, the louder first. Fills c['onset'] and c['path']; takes the ids out of free."""
    pairs = [('echo_of' in o, path != 'direct', -o['loudness'], c['index'], c, o, path) for c in contacts for o in onsets if o['id'] in free for path in [fits(o, c)] if path]
    for *_, c, o, path in sorted(pairs, key=lambda q: q[:4]):
        if c['onset'] is None and o['id'] in free: c['onset'], c['path'] = o['id'], path; free.discard(o['id'])


def side_of_net(C, delay):
    """The delay of a sound -> (how it lies to that of a hit at the net: 'short', 'long', 'edge', the half that this means)."""
    d = delay - travel(C, (WIDTH / 2, LENGTH / 2, 1.)); return 'edge' if abs(d) < EDGE else 'short' if d < 0 else 'long', 'near' if d < 0 else 'far'


def judge(cal, court, contacts, unseen, onsets, holes, t0, t1):
    """One span. contacts: the finder's own dicts, in the order of time; unseen: its [[a, b]] without the ball -> the span of the output."""
    onsets = [dict(id=i, **o) for i, o in enumerate(sorted(onsets, key=lambda o: o['t']))]; by_id = {o['id']: o for o in onsets}; blind = [(p - CUT, q + SETTLE) for p, q in holes]; missing = lambda a, b: any(p < b and q > a for p, q in blind); out = []
    NO_WALL, NO_CAMERA = 'the camera is not at a back wall: the table does not fit', 'no camera at this time'; glass = cal['like_glass']['near_glass'][1]
    for o in onsets:                                # first of all: what comes just after a sound that is as loud or louder may be its echo
        e = max((k for k in onsets[:o['id']] if o['t'] - k['t'] <= ECHO and k['loudness'] >= o['loudness']), key=lambda k: k['loudness'], default=None)
        if e: o['echo_of'] = e['id']
    for i, c in enumerate(contacts):
        C, P = camera(court, c['t']), place(c); d = travel(C, P) if C is not None and P is not None else None; half = half_of(C, P[1]) if d is not None else None
        row = dict(index=i, t=c['t'], kind=c['kind'], conf=c.get('conf'), half=half, distance=None if d is None else round(d * SOUND, 2), expected_t=None if d is None else round(c['t'] + d, 4), heard=None, onset=None, path=None, maybe_echo=None)
        if P is None: row['why'] = 'the finder gave no place'
        elif d is None: row['why'] = NO_CAMERA
        elif half is None: row['why'] = NO_WALL
        else: row['window'] = window(half, c.get('err_t'))
        out.append(row)
    can = [r for r in out if 'why' not in r]; rackets = [r for r in can if r['kind'] == 'racket']; match(rackets, onsets, set(by_id)); taken = {r['onset'] for r in rackets}
    for o in onsets: o['role'] = 'echo' if 'echo_of' in o else 'contact' if o['id'] in taken else 'unexplained'
    others = [r for r in can if r['kind'] != 'racket']; match(others, onsets, {o['id'] for o in onsets if o['role'] == 'unexplained'})
    # a louder place than the film of the table: a match is worth less. Counted as the table was: every onset at 150 ms or more from the known hits
    cover = lambda iv: sum(q - p for p, q in merged(iv, t0, t1)); gone_s = cover(holes); hit = [(r['expected_t'] or r['t'] + .03) for r in out if r['kind'] == 'racket']; away = max(1e-6, t1 - t0 - cover([*blind, *((h - .15, h + .15) for h in hit)])); lone = [o for o in onsets if t0 <= o['t'] <= t1 and all(abs(o['t'] - h) >= .15 for h in hit)]
    usual = sum(cal['inside']['near']['count']) / cal['inside']['near']['seconds']; own = len(lone) / away; times = max(1., own / usual) if len(lone) >= 10 else 1.
    for r in can:
        lo, hi, last = r.pop('window'); o = by_id.get(r['onset']); h = cal['racket'][r['half']]; end = last or hi
        if o is None and missing(r['expected_t'] + lo, r['expected_t'] + end): r['why'] = 'no sound at this time'; continue
        r['heard'], r['maybe_echo'] = o is not None, o is not None and 'echo_of' in o; r['p_heard_if_racket'] = chance(sum(h['direct']) + sum(h['late']) + sum(h['echo']), h['n']); r['p_heard_by_chance'] = by_chance(cal, r['half'], end - lo, times); b = loudness_bin(o['loudness']) if o else 0
        if o: r.update(loudness=o['loudness'], delay_ms=round(1000 * (o['t'] - r['t']), 1), delay_error_ms=round(1000 * (o['t'] - r['expected_t']), 1), clipped=o['clipped'], like_glass=o['like_glass'])
        if r['kind'] != 'racket': k = cal['heard_if'].get(f"{r['kind']} {r['half']}"); r['p_heard_if_other'] = chance(*k) if k else None; r['base'] = min([x['base'] for x in (r['p_heard_if_racket'], r['p_heard_by_chance'], r['p_heard_if_other']) if x]); r['base_small'] = r['base'] < SMALL; continue
        f, low, base, known = contact_factor(cal, r['half'], r['path'], b, (hi - lo) if r['path'] == 'direct' else (last - hi) if r['path'] == 'late' else end - lo, times)
        if r['maybe_echo']: f = low = 1.; r['why_no_lift'] = 'this may be the echo of an earlier sound that is as loud or louder'
        elif not known: r['why_no_lift'] = 'no hit of the table was heard so late and so loud'
        r['factor_any_contact'], r['factor_any_contact_careful'] = f, low
        if o and r['half'] == 'near': r['factor_glass'] = round(like(cal, 'hit', b, o['like_glass']) / like(cal, 'near_glass', b, o['like_glass']), 2); base = min(base, glass)
        r['half_by_delay'] = None
        if o is None: r['half_by_delay_why'] = 'not heard'
        elif r['maybe_echo']: r['half_by_delay_why'] = 'the sound may be an echo'
        else:
            kind, named = side_of_net(camera(court, r['t']), o['t'] - r['t']); p = chance(*cal['half'][kind])
            if p['p'] < .5: r['half_by_delay_why'] = 'at the net the delay does not tell the half'
            else: r['half_by_delay'] = dict(half=named, by=kind, delay_ms=r['delay_ms'], independent=False, **p); base = min(base, p['base'])
        r['base'], r['base_small'] = base, base < SMALL
    for o in onsets:
        C = camera(court, o['t']); near, far = reach(C); o['hit_t0'], o['hit_t1'] = round(o['t'] - far - LATE, 4), round(o['t'] - near - DIRECT_NEAR[0], 4)
        if o['role'] != 'unexplained': continue
        dark = any(b - a >= .1 and a < o['hit_t1'] and b > o['t'] - far - DIRECT_FAR[1] for a, b in unseen); o['ball_seen'] = not dark
        if back_wall(C) is None: o.update(p_racket=None, p_near_glass=None, why=NO_CAMERA if C is None else NO_WALL)
        else: o.update(what_made_it(cal, o, dark, times))
        at = next((r for r in others if r['onset'] == o['id']), None)
        if at: o['at_contact'] = dict(index=at['index'], kind=at['kind'])
    marks = [(None, t0)] + [(i, c['t']) for i, c in enumerate(contacts)] + [(None, t1)]; stretches = []; m = chance(*cal['silent_if_missed'])
    for (i, a), (j, b) in zip(marks[:-1], marks[1:]):
        here = camera(court, (a + b) / 2); fits_here = back_wall(here) is not None; lost = merged([(p - reach(camera(court, p))[1] - DIRECT_FAR[1], q) for p, q in blind], a, b); cuts = [a, *(v for iv in lost for v in iv), b]
        for k, (p, q) in enumerate(zip(cuts[:-1], cuts[1:])):                                         # a part whose sound is missing stands apart: only that part has no statement
            if q <= p and not (a == b and k == 0): continue
            held = lambda role: [o['id'] for o in onsets if o['role'] == role and o['hit_t0'] < q and o['hit_t1'] > p]; ids, echoes = held('unexplained'), held('echo'); gone = bool(k % 2) or (a == b and any(u - reach(camera(court, u))[1] - DIRECT_FAR[1] <= a <= v for u, v in blind)); say = not gone and fits_here; top = lambda v: max((by_id[x]['loudness'] for x in v), default=None)
            stretches.append(dict(after=i, before=j, t0=p, t1=q, unexplained=ids, echoes=echoes, sound='heard' if ids else None if gone else 'echoes' if echoes else 'silent', loudest=top(ids), loudest_echo=top(echoes), miss_p=m['p'] if say else None, base=m['base'], base_small=m['base_small'], **({} if say else dict(why='no sound to judge, for all of the court or a part of it' if gone else NO_CAMERA if here is None else NO_WALL))))
    seconds = t1 - t0 - gone_s; tidy = lambda iv: [[round(p, 4), round(q, 4)] for p, q in merged(iv, t0, t1)]
    return dict(t0=t0, t1=t1, sound='none' if seconds < 1e-3 else 'part' if gone_s else 'ok', no_sound=tidy(holes), not_judged=tidy(blind), rates=dict(onsets_per_s=round(own, 2), table_per_s=round(usual, 2), used_times=round(times, 2)), onsets=onsets, contacts=out, stretches=stretches)


def merged(intervals, a, b):
    """The union of the intervals inside [a, b], in the order of time."""
    out = []
    for p, q in sorted((max(a, p), min(b, q)) for p, q in intervals):
        if q <= p: continue
        if out and p <= out[-1][1]: out[-1][1] = max(out[-1][1], q)
        else: out.append([p, q])
    return [tuple(v) for v in out]


def reach(C):
    """The shortest and the longest time that a sound of this court needs to the camera. No camera: from none to a whole diagonal."""
    if C is None: return 0., math.hypot(LENGTH, WIDTH) / SOUND
    inside = 0 <= C[0] <= WIDTH and 0 <= C[1] <= LENGTH; at = (min(WIDTH, max(0., C[0])), min(LENGTH, max(0., C[1])), C[2])
    return 0. if inside else travel(C, at), max(travel(C, (x, y, 0.)) for x in (0., WIDTH) for y in (0., LENGTH))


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
        onsets, holes = film_onsets(film, stream, t0 - ECHO, t1 + 2 * LATE, ff) if stream else ([], [[t0 - ECHO, t1 + 2 * LATE]])
        r = judge(cal, court, [c for *_, c in rows], dark, onsets, holes, t0, t1)
        for c, (_, i, k, _c) in zip(r['contacts'], rows): c['finder_span'], c['finder_index'] = i, k
        out.append(r)
    return dict(film=os.path.basename(film), sound=dict(stream, read_at=SR, read_channels=min(2, stream['channels'])) if stream else None, heard_means=MEANS, half_by_delay_means=HALF_MEANS, speed_of_sound=SOUND, cal=cal, spans=out)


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
        k = [c for c in s['contacts'] if c['kind'] == 'racket']; print(f"{s['t0']:.2f}-{s['t1']:.2f}: sound {s['sound']}, {sum(c['heard'] is True and not c['maybe_echo'] for c in k)} of {len(k)} racket contacts heard, {sum(c.get('maybe_echo') is True for c in k)} more perhaps an echo only, {sum(o['role'] == 'unexplained' for o in s['onsets'])} onsets without a contact", flush=True)


if __name__ == '__main__': main()
