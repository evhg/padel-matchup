"""Step 7, stage 1: one feature row every 0.1 s of a film, from the skeletons (pose_pass.py) and the sound.

The court in the 4K picture is set for each film in geo.py (use(film)); zetn and match2:
- far half: feet at y FAR_Y (beyond y 640 stands the far glass and the people behind it);
- near half: feet under the net foot (y about 905-930) down to the picture's bottom; a near server can be cut by
  the bottom edge or stand outside a side edge.
The foot y of a slot is a depth from 0 (far back glass) through 0.5 (net) to 1 (picture bottom), so that films with
another camera height give comparable numbers.
Each picture keeps up to two players in each half (the two with the most confident skeletons), sorted by x.
A player gives 12 numbers: foot x and y, box height, the two wrists against the hips (x, y, in box heights), the
wrist speed, the foot speed (both in box heights a second), the cut flag (box at the picture edge) and the
skeleton confidence. A missing player gives zeros and a "present" flag of 0.
The sound: the band over 2 kHz of the spatial track (channel 0), dB over its own 1 s median, the maximum in each
0.1 s step (stage 1 timing only; the serve hit is weak: near serves about 4 dB, far serves no clear peak).
Pure functions except load()."""
import numpy as np
import geo as G

FAR_Y = (640, 905)
NEAR_Y0 = 905
W, H = 3840, 2160
STEP = 0.1
PER = 13                    # numbers per player slot (12 + present)


def use(film):
    """Set the court of a film (geo.py)."""
    global FAR_Y, NEAR_Y0
    g = G.get(film); FAR_Y, NEAR_Y0 = g['far_y'], g['near_y0']


def depth(y):
    """0 at the far back glass, 0.5 at the net foot, 1 at the picture bottom."""
    if y < NEAR_Y0: return 0.5 * (y - FAR_Y[0]) / (FAR_Y[1] - FAR_Y[0])
    return 0.5 + 0.5 * (y - NEAR_Y0) / (H - NEAR_Y0)


def foot(kp, box):
    """The middle of the feet: the ankles when sure, else the bottom of the box."""
    a, b = kp[15], kp[16]
    if a[2] > 0.3 and b[2] > 0.3: return (a[0] + b[0]) / 2, max(a[1], b[1])
    return (box[0] + box[2]) / 2, box[3]


def players(box, kp, conf=0.35):
    """The people of one picture on the court: {'far': [...], 'near': [...]}, each a list of (x, y, h, kp, box, cut),
    duplicates (feet under 40 px apart) merged, at most two a half, sorted by x."""
    out = {'far': [], 'near': []}
    seen = []
    for b, k in sorted(zip(box, kp), key=lambda z: -z[0][4]):
        if b[4] < conf: continue
        x, y = foot(k, b)
        if any(abs(x - sx) < 40 and abs(y - sy) < 40 for sx, sy in seen): continue
        seen.append((x, y))
        h = max(b[3] - b[1], 1.0)
        cut = float(b[3] > H - 8 or b[0] < 8 or b[2] > W - 8)
        if FAR_Y[0] <= y < FAR_Y[1]: out['far'].append((x, y, h, k, b, cut))
        elif y >= NEAR_Y0 or cut: out['near'].append((x, y, h, k, b, cut))
    for z in out:
        out[z] = sorted(sorted(out[z], key=lambda p: -float(np.mean(p[3][:, 2])))[:2], key=lambda p: p[0])
    return out


def slot(p, prev, dt):
    """The 13 numbers of one player (see the module text); prev: the same slot in the picture before, or None."""
    if p is None: return np.zeros(PER, np.float32)
    x, y, h, k, b, cut = p
    hip = (k[11, :2] + k[12, :2]) / 2
    lw, rw = (k[9, :2] - hip) / h, (k[10, :2] - hip) / h
    ws = fs = 0.0
    if prev is not None:
        px, py, ph, pk, _, _ = prev
        ws = max(np.linalg.norm(k[9, :2] - pk[9, :2]), np.linalg.norm(k[10, :2] - pk[10, :2])) / h / dt
        fs = np.hypot(x - px, y - py) / h / dt
    return np.array([x / W, depth(y), h / H, lw[0], lw[1], rw[0], rw[1], min(ws, 20), min(fs, 20), cut,
                     float(np.mean(k[:, 2])), 0.0, 1.0], np.float32)


def rows(t, box, kp):
    """One row of 4 slots (far 1, far 2, near 1, near 2) for each picture. The slot of the picture before is the
    nearest player of the same half (for the speeds)."""
    R = np.zeros((len(t), 4 * PER), np.float32); last = {'far': [], 'near': []}
    for i in range(len(t)):
        pl = players(box[i], kp[i]); dt = t[i] - t[i - 1] if i else STEP
        for zi, z in enumerate(('far', 'near')):
            for s in range(2):
                p = pl[z][s] if s < len(pl[z]) else None
                prev = None
                if p is not None and last[z]:
                    prev = min(last[z], key=lambda q: np.hypot(q[0] - p[0], q[1] - p[1]))
                    if np.hypot(prev[0] - p[0], prev[1] - p[1]) > 0.6 * p[2]: prev = None
                R[i, (zi * 2 + s) * PER:(zi * 2 + s + 1) * PER] = slot(p, prev, max(dt, 1e-3))
            last[z] = pl[z]
    return R


def sound_steps(x, sr, t):
    """The band over 2 kHz in dB over its 1 s median, the maximum in each 0.1 s step that starts at t."""
    from scipy.ndimage import median_filter
    from scipy.signal import butter, sosfilt
    hop = sr // 200                                       # 5 ms
    y = sosfilt(butter(4, 2000, 'highpass', fs=sr, output='sos'), x)
    e = 10 * np.log10(np.add.reduceat(y ** 2, np.arange(0, len(y) - hop + 1, hop)) / hop + 1e-12)
    o = e - median_filter(e, 201)
    i0 = np.clip((t * 200).astype(int), 0, len(o) - 20)
    return np.max(np.stack([o[i0 + k] for k in range(20)]), 0).astype(np.float32)


def window(R, s, i, offs):
    """The stacked features of picture i: R and the sound at each offset (in pictures) of offs."""
    n = len(R); j = np.clip(i + np.array(offs), 0, n - 1)
    return np.concatenate([R[j].ravel(), s[j]])


def load(pose_npz, wav):
    import soundfile as sf
    use(G.film_name(pose_npz))
    d = np.load(pose_npz); t = d['t']
    x, sr = sf.read(wav, dtype='float32')
    return t, rows(t, d['box'], d['kp']), sound_steps(x, sr, t)


WINS = [(-40, -20), (-20, -10), (-10, 0), (0, 3), (3, 8), (8, 15), (15, 30)]


def wmean(v, a, b):
    """For each picture i: the mean of v over the pictures [i + a, i + b)."""
    n = len(v); C = np.r_[0, np.cumsum(v)]; i = np.arange(n)
    lo, hi = np.clip(i + a, 0, n), np.clip(i + b, 0, n)
    return (C[hi] - C[lo]) / np.maximum(hi - lo, 1)


def pooled(R, s):
    """Features that do not depend on which slot a player is in (better with few serves):
    the sound at -3..+3 pictures; the summed foot speed and the largest wrist speed, mean in each WINS window;
    for each half: the depth and side gap between the two players (formation) in three windows before the moment,
    and each slot's mean place over the second before."""
    sl = lambda k, j: R[:, k * PER + j]
    fs = sum(sl(k, 8) * sl(k, 12) for k in range(4)); ws = np.max(np.stack([sl(k, 7) for k in range(4)]), 0)
    cols = [np.roll(s, -k) for k in range(-3, 4)] + [wmean(fs, a, b) for a, b in WINS] + [wmean(ws, a, b) for a, b in WINS]
    for z in (0, 2):
        both = sl(z, 12) * sl(z + 1, 12)
        dep, side = np.abs(sl(z, 1) - sl(z + 1, 1)) * both, np.abs(sl(z, 0) - sl(z + 1, 0)) * both
        cols += [wmean(dep, a, b) for a, b in WINS[1:4]] + [wmean(side, a, b) for a, b in WINS[1:4]]
        for j in (0, 1): cols += [wmean(sl(z + j, 0), -10, 0), wmean(sl(z + j, 1), -10, 0)]
    return np.stack(cols, 1).astype(np.float32)
