"""The music of the look: where the beats and the drops of a track are, and which seconds of it play under which seconds of the reel.

    g = grid(path, bpm)          {"beat", "first", "drop", "drop2", "loop", "end"}: seconds of the track
    pieces(g, serve0, last, dur)  [(s of the reel, s of the track, length)]: the drop falls on the first serve, the second drop on the last one

`beat_of` in modal/fastreel.py gives a tempo to 0.1 and the largest rise of the level in the first 20 s. On the default track that place is between
two beats, and it is not the drop: the bass comes in at 69.1 s and again at 161.3 s, after two bars without it. So the drop is looked for in the
whole track, on its beats: the bass of the four bars after it against the bass of the two bars before it.
Every piece plays at the speed that it was made at; the joins are on beats, with a cross-fade of 12 ms.
"""
import json, os, subprocess, sys
import numpy as np

SR, HOP = 16000, 80               # the analysis: 5 ms
NEED = 24                         # beats before the drop: the opening (16) and the first clip up to its serve (4), and one bar
OTHER = 1.3                       # how much better another tempo must fit than the one that the job gives
RISE, NEAR = 4.0, 3.0             # dB: the bass that comes in at a drop, and how near to the loudest part of the track the bars after it are


def decode(path, sr, ch):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', path, '-map', '0:a:0', '-ac', str(ch), '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32); return x if ch == 1 else x.reshape(-1, ch)


def tempo(x, bpm):
    """-> (the length of a beat, the time of the first beat): the comb that the onsets of the whole track fit best, near bpm."""
    from scipy.signal import butter, sosfilt
    on = 0
    for band in ((30, 150), (30, 7000)):
        y = sosfilt(butter(4, band, 'band', fs=SR, output='sos'), x); n = len(y) // HOP; e = np.sqrt((y[:n * HOP].reshape(-1, HOP) ** 2).mean(1)); o = np.maximum(0, np.diff(np.log(e + 1e-3))); on = on + o / (o.std() + 1e-9)
    on = np.convolve(on, [0.5, 1, 0.5], 'same')

    def best(rates):
        top = (-1, 0, 0)
        for r in rates:
            T = 60 / r * SR / HOP; ph = np.arange(0, T, 1.0); k = np.arange(int(len(on) / T) - 1); s = on[np.minimum(len(on) - 1, np.round(ph[:, None] + k * T).astype(int))].mean(1); j = int(s.argmax())
            if s[j] > top[0]: top = (float(s[j]), r, float(ph[j] * HOP / SR))
        return top
    near = lambda b: best(np.arange(b * 0.995, b * 1.005, 0.02)); top = near(bpm)
    for q in (4 / 5, 5 / 4, 2 / 3, 3 / 2, 3 / 4, 4 / 3):       # beat_of counts beats in a repeat of the track, and can count 4 where 5 are: 136 a minute for a track of 170
        if 80 <= bpm * q <= 180: other = near(bpm * q); top = other if other[0] > OTHER * top[0] else top
    r = top[1]; _, r, first = best(np.arange(r - 0.02, r + 0.0201, 0.002)); return 60 / r, first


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
    x = decode(path, SR, 1); beat, first = tempo(x, bpm); n = int((len(x) / SR - first) / beat); lo = sosfilt(butter(4, 150, 'low', fs=SR, output='sos'), x)
    at = lambda k: int(round((first + k * beat) * SR)); lv = lambda y: np.array([10 * np.log10((y[at(k):at(k + 1)] ** 2).mean() + 1e-10) for k in range(n)]); low, full = lv(lo), lv(x)
    loud = np.where(full > np.percentile(full, 90) - 8)[0]; end = int(loud[-1]) + 1; found = [d for d in drops(low) if end - d >= 32]
    d1 = found[0] if found else max(0, min(end - 32, int(round(((drop or 0) - first) / beat)))); d2 = found[-1] if len(found) > 1 else d1
    stop = d2 - 32 if d2 - 32 - d1 >= 64 else end; stop = d1 + max(16, (stop - d1) // 16 * 16); T = lambda k: round(first + k * beat, 4)
    return {'file': os.path.basename(path), 'bpm': round(60 / beat, 3), 'beat': beat, 'first': first, 'drop': T(d1), 'drop2': T(d2), 'loop': [T(d1), T(min(stop, end))], 'end': T(end), 'found': len(found)}


def pieces(g, serve0, last, dur):
    """serve0, last: the first and the last serve of the reel (last None: only one clip). The bars before a drop play before its serve: the opening is on
    the way to the first drop, and the last bar before the final round on the way to the second one. Between them the part after the first drop goes round
    in whole four bars. Pure."""
    beat = g['beat']; a, b = g['loop']; out = []
    if last is not None and last - serve0 < 16 * beat: last = None          # two drops within four bars are one too many
    start = max(0.0, serve0 - (g['drop'] - g['first'])); out.append((start, g['drop'] - (serve0 - start), serve0 - start)) if serve0 > start else None
    turn = max(serve0, last - 8 * beat) if last is not None else dur; t = serve0

    def run(t, until, frm, lo, hi):
        while t < until - 1e-6:
            n = min(until - t, hi - frm)
            if n > 1e-6: out.append((t, frm, n)); t += n
            frm = lo
        return t
    t = run(t, turn, a, a, b)
    if last is not None:
        back = min(last - t, g['drop2'] - g['first']); n = max(1, int((g['end'] - g['drop2']) / (16 * beat) + 1e-3)) * 16 * beat
        out.append((last - back, g['drop2'] - back, back)); run(last, dur, g['drop2'], g['drop2'], g['drop2'] + n)
    return [(round(t, 6), round(f, 6), round(n, 6)) for t, f, n in out if n > 1e-6]


def render(path, plan, dur, sr=48000):
    """The track laid by the plan -> (samples, 2) float32 of the length of the reel."""
    T = decode(path, sr, 2); at = lambda t: int(round(t * sr)); xf = at(0.012); N = at(dur); M = np.zeros((N + 2 * xf, 2), np.float32); r = np.linspace(0, 1, xf)[:, None]
    for t, f, n in plan:       # a piece starts 12 ms before its beat, so the attack of the beat is whole
        a, s, L = at(t), at(f), at(t + n) - at(t); h = min(xf, a, s); q = T[s - h:s + L].copy(); q = np.pad(q, ((0, max(0, L + h - len(q))), (0, 0)))
        if h == xf: q[:xf] *= r
        q[-xf:] *= r[::-1]; e = min(len(M), a - h + len(q)); M[a - h:e] += q[:e - (a - h)]
    return M[:N]


if __name__ == '__main__': print(json.dumps(grid(sys.argv[1], float(sys.argv[2])), indent=1))
