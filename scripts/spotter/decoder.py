"""Step 10: a decoder over time after stage 2 (no AI, no new training). Leave-one-film-out, as lofo.py.

    python decoder.py [films...]        (default: zetn match2 match4)

Input: the stage 1 marks (threshold 0.1) of the model trained on the other films, each with its stage 2 score
(verify-<others>-to-<film>.json; the windows that pose_windows.py adds near missed labelled serves are left out) and
an end guess (the half whose fastest wrist moves more over -0.5..+0.2 s).
1. Peak pick: marks with a stage 2 score of THR or more; in score order, keep a mark when no kept mark lies within W s.
2. Second serve: after each kept mark, add back the best dropped mark of the same end guess 2-8 s later (a fault and a
   second serve), at most one.
Score: one-to-one recall and precision (all, checked) within +-0.5 s and +-1 s, the marks left, and the serves lost
from those that stage 1 finds within 1 s."""
import json, sys
import numpy as np
import features as F
import lofo as LF
import stage1 as S


def end_guess(t, R, mt):
    i = int(np.argmin(abs(t - mt))); a, b = max(0, i - 5), i + 3; P = F.PER
    wf = max(R[a:b, 0 * P + 7].max(), R[a:b, 1 * P + 7].max()); wn = max(R[a:b, 2 * P + 7].max(), R[a:b, 3 * P + 7].max())
    return 'far' if wf > wn else 'near'


def marks(film):
    """[(time, stage 2 score, end guess)] for the stage 1 marks of a held-out film."""
    tr = S.others(film)
    t1, p1 = np.load(f'{S.WORK}/spotter/stage1-{tr}-to-{film}-pooled.npy')
    M1 = np.array([m for m, _ in S.marks(t1, p1, 0.1)])
    V = {round(v['cand'], 3): v['score'] for v in json.load(open(f'{S.WORK}/spotter/verify-{tr}-to-{film}.json'))}
    t, R, _ = F.load(f'{S.WORK}/spotter/pose-{film}.npz', f'{S.WORK}/{film}/snd/w0.wav')
    return [(float(m), V.get(round(float(m), 3), 0.0), end_guess(t, R, m)) for m in M1]


def decode(M, thr, w, second=True):
    C = sorted([m for m in M if m[1] >= thr], key=lambda m: -m[1]); keep = []
    for m in C:
        if all(abs(m[0] - k[0]) >= w for k in keep): keep.append(m)
    if second:
        kt = {k[0] for k in keep}; add = []
        for k in keep:
            c = [m for m in C if m[0] not in kt and m[2] == k[2] and 2.0 <= m[0] - k[0] <= 8.0]
            if c: add.append(max(c, key=lambda m: m[1]))
        keep += [m for m in dict.fromkeys(add)]
    return sorted(keep)


def score(T, L, base):
    S_ = LF.serves(L); C = [r['contact_t'] for r in S_]; ck = {i for i, m in enumerate(T) if LF.checked(m, L)}
    out = dict(marks=len(T), checked=len(ck))
    for name, tol in (('0.5s', 0.5), ('1s', 1.0)):
        hit = LF.match(T, C, tol)
        out[f'recall_{name}'] = round(len(hit) / max(1, len(C)), 3)
        out[f'prec_all_{name}'] = round(len(hit) / max(1, len(T)), 3)
        out[f'prec_checked_{name}'] = round(len(set(hit) & ck) / max(1, len(ck)), 3)
    kept = {r['contact_t'] for r in LF.found(T, L)}
    lost = sorted([r for r in base if r['contact_t'] not in kept], key=lambda r: r['contact_t'])
    out['kept_of_base'] = len(base) - len(lost)
    out['lost'] = [dict(contact_t=round(r['contact_t'], 2), end=r.get('end')) for r in lost]
    return out


def main():
    films = sys.argv[1:] or list(S.FILMS); res, best = [], []
    for film in films:
        M = marks(film); L = S.labels(film); base = LF.found([m[0] for m in M], L)
        ends = [(m[2], r['end']) for m in M for r in LF.serves(L) if abs(m[0] - r['contact_t']) <= 1.0]
        print(film, 'stage 1 marks', len(M), 'serves', len(LF.serves(L)), 'found within 1 s', len(base),
              'end guess right', sum(a == b for a, b in ends), 'of', len(ends))
        rows = []
        for second in (False, True):
            for thr in (0.1, 0.2, 0.3):
                for w in (3, 5, 8):
                    r = dict(film=film, thr=thr, w=w, second=second, serves=len(LF.serves(L)), base=len(base),
                             **score([m[0] for m in decode(M, thr, w, second)], L, base))
                    rows.append(r)
                    print(json.dumps({k: v for k, v in r.items() if k != 'lost'}))
        ok = [r for r in rows if r['kept_of_base'] >= 0.95 * len(base)]
        b = min(ok, key=lambda r: r['marks']) if ok else None
        best.append(b); res += rows
        print('BEST', film, json.dumps({k: v for k, v in b.items() if k != 'lost'}) if b else 'none keeps 95%')
    json.dump(dict(rows=res, best=best), open(f'{S.WORK}/spotter/decoder.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
