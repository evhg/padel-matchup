"""Step 7, stage 1: the serve moment to about +-0.1 s, from the skeleton rows and the sound (features.py).

    python stage1.py <train films> <test film> [pooled|slots]   (films: match2, zetn, match4; data in SPOT_WORK)

<train films>: one film, or several joined by '+' (zetn+match2): their rows are pooled for training.

Training rows: the pictures within WIN s of each step 6 label (serve, feed, rally, unsure) of the training film.
Each such window holds one serve at most, so no serve that step 6 did not list becomes a negative by mistake.
A positive: a picture within POS s of a confirmed contact. Model: gradient-boosted trees (scikit-learn, BSD-3) on
the rows at the offsets OFFS (in pictures, 0.1 s each).
Test: every picture of the whole test film gets a score; a mark is a local maximum over +-PEAK s with a score of
THR or more. Out: recall of the confirmed serves within +-0.1 s and +-0.25 s, the marks near a feed, a rally shot or
an unsure label, and the marks outside every label window (to check at 4K: step 6 did not list every serve)."""
import json, os, sys
import numpy as np
import features as F

WORK = os.environ.get('SPOT_WORK', os.path.expanduser('~/kicksmash/work'))
WIN, POS, PEAK, THR = 8.0, 0.1, 1.5, 0.5
NEG = float(os.environ.get('SPOT_NEG', 0.3))                  # s around a mark the 4K check found not a serve: training negatives
FILMS = ('zetn', 'match2', 'match4')                       # leave-one-film-out: train on the others


def others(film):
    """The training films of a held-out film, joined by '+' (the name in the stage 1 file names)."""
    return '+'.join(f for f in FILMS if f != film)


OFFS = [-30, -20, -15, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3, 5, 7, 10, 15, 20]


def labels(film, rounds=(1, 2, 3, 4, 5)):
    """The labels of a film: round 1 (step 6, confirmed) and round 2 (the 4K check of stage 1 marks outside round 1:
    serves with a contact time, and marks that are not serves, verdict 'no')."""
    out = []
    if 1 in rounds:
        R = {r['id']: r for r in json.load(open(f'{WORK}/spot/round1.json'))}
        out += [dict(r, film=R[r['id']]['film'], anchor=r['contact_t'] or R[r['id']]['reader_t'], round=1)
                for r in json.load(open(f'{WORK}/spot/round1-confirmed.json')) if R[r['id']]['film'] == film]
    import glob
    for p2 in sorted(glob.glob(f'{WORK}/spot/round[2-9].json')):
        rd = int(p2[-6])
        if rd not in rounds: continue
        for r in json.load(open(p2)):
            if r['film'] != film: continue
            if r['verdict'] == 'serve' and r['contact_t']: out.append(dict(r, anchor=r['contact_t'], round=rd))
            elif r['verdict'] in ('no', 'not_serve'): out.append(dict(r, verdict='no', anchor=r['mark_t'], round=rd))
    return out


def data(film, kind='pooled'):
    t, R, s = F.load(f'{WORK}/spotter/pose-{film}.npz', f'{WORK}/{film}/snd/w0.wav')
    X = F.pooled(R, s) if kind == 'pooled' else np.stack([F.window(R, s, i, OFFS) for i in range(len(t))])
    return t, X


def target(t, L):
    y = np.zeros(len(t), int); inwin = np.zeros(len(t), bool)
    for r in L:
        if r['verdict'] == 'no': inwin |= abs(t - r['anchor']) <= NEG; continue   # a checked mark: a hard negative
        inwin |= abs(t - r['anchor']) <= WIN
        if r['verdict'] == 'serve': y[abs(t - r['contact_t']) <= POS] = 1
    return y, inwin


def marks(t, p, thr=THR):
    k = int(round(PEAK / F.STEP)); out = []
    for i in np.flatnonzero(p >= thr):
        a, b = max(0, i - k), min(len(p), i + k + 1)
        if p[i] == p[a:b].max() and not (out and t[i] - out[-1][0] < PEAK): out.append((t[i], float(p[i])))
    return out


def score(t, p, L, thr=THR):
    M = marks(t, p, thr); S = [r for r in L if r['verdict'] == 'serve']
    hit = lambda r, tol: any(abs(m - r['contact_t']) <= tol for m, _ in M)
    res = {'serves': len(S), 'found_0.1': sum(hit(r, 0.101) for r in S), 'found_0.25': sum(hit(r, 0.251) for r in S),
           'marks': len(M)}
    kind = {}
    for m, _ in M:
        no = [r for r in L if r['verdict'] == 'no' and abs(m - r['anchor']) <= 0.5]
        near = [r for r in L if r['verdict'] != 'no' and abs(m - r['anchor']) <= WIN]
        if no and not any(r['verdict'] == 'serve' and abs(m - r['contact_t']) <= 0.251 for r in near): k = 'checked_not_serve'
        elif not near: k = 'outside'
        else:
            r = min(near, key=lambda r: abs(m - r['anchor']))
            k = 'serve_ok' if r['verdict'] == 'serve' and abs(m - r['contact_t']) <= 0.251 else \
                ('serve_window_other' if r['verdict'] == 'serve' else r['verdict'])
        kind[k] = kind.get(k, 0) + 1
    res['mark_kinds'] = kind
    return res, M


def train(films, kind='pooled'):
    """The stage 1 model on the labelled windows of one or more films."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    Xs, ys = [], []
    for f in films:
        t1, X1 = data(f, kind); y1, w1 = target(t1, labels(f)); Xs.append(X1[w1]); ys.append(y1[w1])
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=7, l2_regularization=1.0,
                                       min_samples_leaf=40, class_weight='balanced', random_state=0)
    return m.fit(np.concatenate(Xs), np.concatenate(ys))


def main():
    tr, te = sys.argv[1], sys.argv[2]; kind = sys.argv[3] if len(sys.argv) > 3 else 'pooled'
    m = train(tr.split('+'), kind)
    t2, X2 = data(te, kind); L2 = labels(te)
    p = m.predict_proba(X2)[:, 1]
    np.save(f'{WORK}/spotter/stage1-{tr}-to-{te}-{kind}.npy', np.stack([t2, p]))
    for thr in (0.3, 0.5, 0.7, 0.9):
        res, _ = score(t2, p, L2, thr); print('train', tr, 'test', te, kind, 'thr', thr, json.dumps(res))


if __name__ == '__main__':
    main()
