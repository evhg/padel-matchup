"""The music of the look: where the beats and the drops of a track are, and which seconds of it play under which seconds of the reel.

    g = grid(path, bpm)          {"beat", "first", "drop", "drop2", "loop", "end"}: seconds of the track
    lay(g, serve0, last, dur)    [(s of the reel, s of the track, length)] and how: the drop falls on the first serve, the second drop on the last one;
                                 a track that is too short, or that has no beat, has its own way, with a name

`beat_of` in modal/fastreel.py gives a tempo to 0.1 and the largest rise of the level in the first 20 s. On the default track that place is between
two beats, and it is not the drop: the bass comes in at 69.1 s and again at 161.3 s, after two bars without it. So the drop is looked for in the
whole track, on its beats: the bass of the four bars after it against the bass of the two bars before it.
Every piece plays at the speed that it was made at; the joins are on beats, with a cross-fade of 12 ms.
"""
import json, math, os, subprocess, sys
import numpy as np

SR, HOP = 16000, 80               # the analysis: 5 ms
NEED = 24                         # beats before the drop: the opening (16) and the first clip up to its serve (4), and one bar
OTHER = 1.3                       # how much better another tempo must fit than the one that the job gives
BARS, STEPS = 8, 4000               # beats: the least that goes round; and the most pieces of one reel (no loop here can go on for ever)
CLEAR = 5.0                       # how far the best beat stands out: 6.6 on the default track, 3.2 on noise of a minute, 4.1 on a hum, 0 on silence
RISE, NEAR = 4.0, 3.0             # dB: the bass that comes in at a drop, and how near to the loudest part of the track the bars after it are


def decode(path, sr, ch):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', path, '-map', '0:a:0', '-ac', str(ch), '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32); return x if ch == 1 else x.reshape(-1, ch)


def tempo(x, bpm):
    """-> (the length of a beat, the time of the first beat, how clear the beat is): the comb that the onsets of the whole track fit best, near bpm."""
    from scipy.signal import butter, sosfilt
    on = 0
    for band in ((30, 150), (30, 7000)):
        y = sosfilt(butter(4, band, 'band', fs=SR, output='sos'), x); n = len(y) // HOP; e = np.sqrt((y[:n * HOP].reshape(-1, HOP) ** 2).mean(1)); o = np.maximum(0, np.diff(np.log(e + 1e-3))); on = on + o / (o.std() + 1e-9)
    on = np.convolve(on, [0.5, 1, 0.5], 'same')

    def best(rates):
        top = (-1, 0, 0)
        for r in rates:
            T = 60 / r * SR / HOP; ph = np.arange(0, T, 1.0); k = np.arange(max(1, int(len(on) / T) - 1)); s = on[np.minimum(len(on) - 1, np.round(ph[:, None] + k * T).astype(int))].mean(1); j = int(s.argmax())
            if s[j] > top[0]: top = (float(s[j]), r, float(ph[j] * HOP / SR))
        return top
    near = lambda b: best(np.arange(b * 0.995, b * 1.005, 0.02)); top = near(bpm)
    for q in (4 / 5, 5 / 4, 2 / 3, 3 / 2, 3 / 4, 4 / 3):       # beat_of counts beats in a repeat of the track, and can count 4 where 5 are: 136 a minute for a track of 170
        if 80 <= bpm * q <= 180: other = near(bpm * q); top = other if other[0] > OTHER * top[0] else top
    if top[0] < CLEAR and len(on) * HOP / SR >= 20: other = best(np.arange(70, 180, 0.05)); top = near(other[1]) if other[0] > top[0] else top       # the tempo of the job fits nothing: look at all of them
    r = top[1]; fit, r, first = best(np.arange(r - 0.02, r + 0.0201, 0.002)); return 60 / r, first, float(fit)


def drops(low, need=NEED):
    """low: the level of the bass in each beat (dB). -> the beats where the bass comes in and the track is near its loudest, the first to the last. Pure."""
    low = np.asarray(low, float); after = np.array([low[b:b + 16].mean() if b + 16 <= len(low) else -99 for b in range(len(low))])
    # two bars with little bass, then a beat that is at the new level at once: a short stop of one bar is no drop, and neither is a pick-up beat
    rise = np.array([after[b] - low[b - 8:b].mean() if b >= 8 and low[b] >= after[b] - 2.5 > low[b - 1] else -99 for b in range(len(low))]); top = after.max(); out = []
    for b in np.argsort(-rise):
        if rise[b] < RISE: break
        if b >= need and after[b] >= top - NEAR and all(abs(b - q) > 16 for q in out): out.append(int(b))
    return sorted(out)


def grid(path, bpm, drop=None):
    """drop: where the job says that the drop is; it is used, on its nearest beat, only when the track has no place where the bass comes in."""
    from scipy.signal import butter, sosfilt
    x = decode(path, SR, 1); bpm = float(bpm) if bpm and 40 <= float(bpm) <= 240 else 120.0; secs = round(len(x) / SR, 3); name = os.path.basename(path)
    if secs < 1.0: return {'file': name, 'bpm': bpm, 'beat': 60 / bpm, 'first': 0.0, 'drop': 0.0, 'drop2': 0.0, 'loop': [0.0, secs], 'end': secs, 'found': 0, 'clear': 0.0, 'seconds': secs}
    beat, first, clear = tempo(x, bpm); n = int((len(x) / SR - first) / beat); lo = sosfilt(butter(4, 150, 'low', fs=SR, output='sos'), x)
    at = lambda k: int(round((first + k * beat) * SR)); lv = lambda y: np.array([10 * np.log10((y[at(k):at(k + 1)] ** 2).mean() + 1e-10) for k in range(n)]); low, full = lv(lo), lv(x)
    loud = np.where(full > np.percentile(full, 90) - 8)[0] if n > 0 else []; end = int(loud[-1]) + 1 if len(loud) else 0; found = [d for d in drops(low) if end - d >= 32]
    d1 = found[0] if found else max(0, min(end - 32, int(round(((drop or 0) - first) / beat)))); d2 = found[-1] if len(found) > 1 else d1
    stop = d2 - 32 if d2 - 32 - d1 >= 64 else end; stop = d1 + max(16, (stop - d1) // 16 * 16); T = lambda k: round(first + k * beat, 4)
    return {'file': name, 'bpm': round(60 / beat, 3), 'beat': beat, 'first': first, 'drop': T(d1), 'drop2': T(d2), 'loop': [T(d1), T(min(stop, end))], 'end': T(end), 'found': len(found), 'clear': round(clear, 2), 'seconds': secs}


def usable(g):
    """Can the music be laid on this grid? -> '' or why not: no beat that anybody hears, or fewer than two bars to go round. Pure."""
    try: beat, first, end = float(g['beat']), float(g['first']), float(g['end'])
    except (TypeError, KeyError, ValueError): return 'no grid'
    if not (math.isfinite(beat + first + end) and 0.2 <= beat <= 2.0): return 'no tempo'
    if g.get('clear') is not None and g['clear'] < CLEAR: return 'no beat to hear'
    return '' if end - first >= BARS * beat - 1e-6 else 'shorter than two bars'


def lay(g, serve0, last, dur):
    """serve0, last: the first and the last serve of the reel (last None: only one clip). -> (pieces, how): how the music is laid, in words.

    The bars before a drop play before its serve: the opening is on the way to the first drop, and the last bars before the final round on the way to the second
    one. Between them the part after the first drop goes round in whole four bars. A track that is too short for that goes round on its beats with the
    bars that it has, and one with no usable grid plays from its start, again and again. There is no hole between two pieces, and every piece is
    inside the track. Pure."""
    dur = max(0.0, float(dur)); serve0 = min(dur, max(0.0, float(serve0 or 0.0))); why = usable(g); out = []

    def run(t, until, frm, lo, hi):
        """The seconds t to until: from `frm` to `hi`, then lo to hi again and again."""
        for _ in range(STEPS):
            if t >= until - 1e-6: break
            n = min(until - t, hi - frm)
            if n > 1e-6: out.append((t, frm, n)); t += n
            elif hi - lo <= 1e-6: break
            frm = lo
        return t
    done = lambda: [(round(t, 6), round(f, 6), round(n, 6)) for t, f, n in out if n > 1e-6]
    if why:
        try: whole = float((g or {}).get('seconds') or (g or {}).get('end') or 0)
        except (TypeError, ValueError): whole = 0.0
        if not (math.isfinite(whole) and whole >= 1.0): return [], f'no music: {why}, and less than a second of sound'
        run(0.0, dur, 0.0, 0.0, whole); return done(), f'the plain track, from its start: {why}'
    beat, first, end = float(g['beat']), float(g['first']), float(g['end']); bars = lambda x, k=BARS: math.floor(x / (k * beat) + 1e-6) * k * beat
    drop, room = float(g.get('drop') or first), end - BARS * beat; there = first - 1e-6 <= drop <= room + 1e-6
    a = drop if there else first + math.floor((min(max(drop, first), room) - first) / beat + 1e-6) * beat          # a drop with no two bars after it: the last beat that has them
    b = min(float(g['loop'][1]), end) if there and g.get('loop') else end
    if b - a < BARS * beat - 1e-6: b = min(end, a + max(BARS * beat, bars(end - a)))
    b = a + max(BARS * beat, bars(b - a, 4)); short = b - a < 16 * beat - 1e-6 or not there; how = 'one drop, and the bars after it go round'
    # the second drop: two within four bars of the reel are one too many, and it needs two bars of the track on both of its sides
    d2 = float(g.get('drop2') or a); after = bars(min(end - d2, 1e9), 16) or bars(end - d2); before = min(8, math.floor((d2 - first) / beat + 1e-6)) * beat
    if last is not None and (last - serve0 < 16 * beat or last >= dur or after < BARS * beat - 1e-6 or before < beat - 1e-6): last = None
    # before the first serve: the bars before the drop. A drop that comes too soon for the opening: the bars that are there go round, on the beat
    lead = math.floor((a - first) / beat + 1e-6) * beat
    if serve0 > 1e-6:
        if a - first >= serve0 - 1e-6: out.append((0.0, a - serve0, serve0))
        else:
            lo, hi = (a - bars(lead), a) if lead >= BARS * beat - 1e-6 else (a, a + bars(b - a)); n = hi - lo; rounds = math.ceil(serve0 / n - 1e-9); skip = rounds * n - serve0
            run(0.0, serve0, lo + skip, lo, hi)
    turn = max(serve0, last - before) if last is not None else dur; t = run(serve0, turn, a, a, b)
    if last is not None:
        back = last - t; out.append((t, d2 - back, back)); run(last, dur, d2, d2, d2 + after); how = 'the first drop on the first serve, the second drop on the last one'
    return done(), 'a short track: it goes round on its beats' if short else how


def pieces(g, serve0, last, dur):
    """[(s of the reel, s of the track, length)] of lay()."""
    return lay(g, serve0, last, dur)[0]


def render(path, plan, dur, sr=48000):
    """The track laid by the plan -> (samples, 2) float32 of the length of the reel."""
    T = decode(path, sr, 2); at = lambda t: int(round(t * sr)); xf = at(0.012); N = at(dur); M = np.zeros((N + 2 * xf, 2), np.float32); r = np.linspace(0, 1, xf)[:, None]
    for t, f, n in plan:       # a piece starts 12 ms before its beat, so the attack of the beat is whole
        a, s, L = at(t), at(f), at(t + n) - at(t); h = min(xf, a, s); q = T[s - h:s + L].copy(); q = np.pad(q, ((0, max(0, L + h - len(q))), (0, 0)))
        if h == xf: q[:xf] *= r
        q[-xf:] *= r[::-1]; e = min(len(M), a - h + len(q)); M[a - h:e] += q[:e - (a - h)]
    return M[:N]


if __name__ == '__main__': print(json.dumps(grid(sys.argv[1], float(sys.argv[2])), indent=1))
