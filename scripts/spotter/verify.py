"""Step 7, stage 2: for each stage 1 candidate, "serve or not" and the contact time, from skeletons at 20 a second
(pose_windows.py) and the sound at 5 ms.

    python verify.py <train films> <test film>      (train films joined by '+'; data in SPOT_WORK)

Per picture of a candidate window: the 52 slot numbers of features.rows() (the pictures of the window only), the
sound over 2 kHz (dB over its 1 s median, maximum within the picture's 0.05 s), and for each half the deepest
player's lower wrist against the hip. A picture's row stacks its neighbours at OFFS pictures (0.05 s each).
Model: gradient-boosted trees; target: the picture nearest a labelled contact (and its two neighbours).
A candidate's score is its best picture's score; the contact time is that picture's time.
Training candidates: those with a label (serve within 1 s, or a checked non-serve within 0.5 s); others are left out.
Test: every candidate of the test film; recall and precision against the labels, within +-3 and +-1 frames."""
import json, os, sys
import numpy as np
import features as F
import stage1 as S

OFFS = [-12, -8, -6, -4, -3, -2, -1, 0, 1, 2, 3, 4, 6, 8, 12]
FR = 60000 / 1001


def sound_env(film):
    import soundfile as sf
    from scipy.ndimage import median_filter
    from scipy.signal import butter, sosfilt
    x, sr = sf.read(f'{S.WORK}/{film}/snd/w0.wav', dtype='float32')
    hop = sr // 200
    y = sosfilt(butter(4, 2000, 'highpass', fs=sr, output='sos'), x)
    e = 10 * np.log10(np.add.reduceat(y ** 2, np.arange(0, len(y) - hop + 1, hop)) / hop + 1e-12)
    return (e - median_filter(e, 201)).astype(np.float32)


def deep_wrist(box, kp):
    """For each half: the deepest player's lower wrist height against the hip, in box heights (0 when none)."""
    pl = F.players(box, kp); out = []
    for z in ('far', 'near'):
        if not pl[z]: out += [0.0, 0.0]; continue
        p = min(pl[z], key=lambda q: q[1]) if z == 'far' else max(pl[z], key=lambda q: q[1])
        k, h = p[3], p[2]; hip = (k[11, 1] + k[12, 1]) / 2
        out += [(max(k[9, 1], k[10, 1]) - hip) / h, 1.0]
    return out


def windows(film):
    F.use(film)
    with np.load(f'{S.WORK}/spotter/win-{film}.npz') as z: d = {k: z[k] for k in z.files}   # once, into memory
    env = sound_env(film)
    C, I, T = d['cand'], d['i'], d['t']; rows = []
    for ci in range(len(C)):
        k = np.flatnonzero(I == ci)
        if len(k) < 10: rows.append(None); continue
        t = T[k]; R = F.rows(t, d['box'][k], d['kp'][k])
        j0 = np.clip((t * 200).astype(int), 0, len(env) - 10)
        snd = np.max(np.stack([env[j0 + q] for q in range(10)]), 0)
        dw = np.array([deep_wrist(d['box'][q], d['kp'][q]) for q in k], np.float32)
        base = np.hstack([R, snd[:, None], dw])
        X = np.stack([np.concatenate([base[np.clip(i + np.array(OFFS), 0, len(t) - 1)].ravel(), [(t[i] - C[ci])]])
                      for i in range(len(t))])
        rows.append((t, X))
    return C, rows


def label(C, L):
    """For each candidate: ('serve', contact) when a labelled serve lies within 1 s, ('no', None) when a checked
    non-serve lies within 0.5 s (and no serve), else (None, None)."""
    S_ = [r for r in L if r['verdict'] == 'serve' and r['contact_t']]
    N_ = [r for r in L if r['verdict'] in ('no', 'feed', 'rally')]
    out = []
    for c in C:
        s = [r for r in S_ if abs(r['contact_t'] - c) <= 1.0]
        if s: out.append(('serve', min(s, key=lambda r: abs(r['contact_t'] - c))['contact_t']))
        elif any(abs(r['anchor'] - c) <= 0.5 for r in N_): out.append(('no', None))
        else: out.append((None, None))
    return out


def main():
    from sklearn.ensemble import HistGradientBoostingClassifier
    tr, te = sys.argv[1], sys.argv[2]
    X, y = [], []
    pairs = []
    for f in tr.split('+'):
        C1, W1 = windows(f); pairs += list(zip(W1, label(C1, S.labels(f))))
    for w, (v, c) in pairs:
        if w is None or v is None: continue
        t, Xw = w
        if v == 'serve':
            j = int(np.argmin(abs(t - c))); yy = np.zeros(len(t), int); yy[max(0, j - 1):j + 2] = 1
        else: yy = np.zeros(len(t), int)
        X.append(Xw); y.append(yy)
    X, y = np.vstack(X), np.concatenate(y)
    m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40,
                                       l2_regularization=1.0, class_weight='balanced', random_state=0).fit(X, y)
    C2, W2 = windows(te); L2 = S.labels(te); Y2 = label(C2, L2)
    res = []
    for ci, w in enumerate(W2):
        if w is None: res.append((C2[ci], 0.0, C2[ci])); continue
        t, Xw = w; p = m.predict_proba(Xw)[:, 1]; j = int(np.argmax(p)); res.append((C2[ci], float(p[j]), float(t[j])))
    json.dump([dict(cand=float(c), score=s, t=tt, truth=v, contact=cc) for (c, s, tt), (v, cc) in zip(res, Y2)],
              open(f'{S.WORK}/spotter/verify-{tr}-to-{te}.json', 'w'))
    report(res, Y2, L2, tr, te)


def report(res, Y, L, tr, te):
    S_ = [r for r in L if r['verdict'] == 'serve' and r['contact_t']]; r1 = [r for r in S_ if r['round'] == 1]
    for thr in (0.3, 0.5, 0.7, 0.9):
        M = [(c, s, t) for c, s, t in res if s >= thr]
        Mt = np.array([t for _, _, t in M]) if M else np.zeros(0)
        def found(rs, tol): return sum(len(Mt) and np.min(abs(Mt - r['contact_t'])) <= tol / FR + 1e-6 for r in rs)
        kinds = {}
        for (c, s, t), (v, cc) in zip(res, Y):
            if s < thr: continue
            k = 'unknown' if v is None else ('no' if v == 'no' else ('serve+-3' if abs(t - cc) <= 3 / FR + 1e-6 else 'serve_off'))
            kinds[k] = kinds.get(k, 0) + 1
        print(f'train {tr} test {te} thr {thr}: marks {len(M)} {kinds} | all serves {len(S_)}: +-3f {found(S_, 3)} +-1f {found(S_, 1)}'
              f' +-0.25s {found(S_, 15)} | round 1 {len(r1)}: +-3f {found(r1, 3)} +-1f {found(r1, 1)}')


if __name__ == '__main__':
    main()
