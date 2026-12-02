"""Steps 8c and 9: leave-one-film-out scores. For each held-out film: stage 1 marks (stage1-<others>-to-<film>-pooled.npy)
and stage 2 (verify-<others>-to-<film>.json) against the 4K-checked serves of that film.

    python lofo.py [films...]        (default: zetn match2 match4)

Recall: confirmed serves with a mark within the tolerance. Precision: marks that match a serve one to one within the
tolerance, over all marks ("all"), and over the marks the 4K checks cover ("checked": a serve within 1 s, or a checked
non-serve within 0.5 s). Marks that no check covers are not counted as wrong in "checked".
Tolerances: +-3 and +-1 frames (60000/1001 fps; step 8c) and +-0.25, +-0.5 and +-1 s (step 9).

Stage 2 as a filter (step 9): it keeps the stage 1 marks (threshold 0.1) whose stage 2 score is the threshold or more,
at the stage 1 time. pose_windows.py also adds a window near each labelled serve that stage 1 missed (for training);
on the test film those windows are left out here, so stage 2 is scored only on what stage 1 really found."""
import json, os, sys
import numpy as np
import stage1 as S

FR = 60000 / 1001
TOLS = [('3f', 3 / FR + 1e-6), ('1f', 1 / FR + 1e-6), ('0.25s', 0.25), ('0.5s', 0.5), ('1s', 1.0)]


def match(M, C, tol):
    """One-to-one greedy match of marks M to contacts C within tol s (closest pairs first): {mark index: contact index}."""
    P = sorted((abs(m - c), i, j) for i, m in enumerate(M) for j, c in enumerate(C) if abs(m - c) <= tol)
    out, uj = {}, set()
    for _, i, j in P:
        if i not in out and j not in uj: out[i] = j; uj.add(j)
    return out


def checked(m, L):
    return any((r['verdict'] == 'serve' and r['contact_t'] and abs(r['contact_t'] - m) <= 1.0) or
               (r['verdict'] == 'no' and abs(r['anchor'] - m) <= 0.5) for r in L)


def serves(L):
    return [r for r in L if r['verdict'] == 'serve' and r['contact_t']]


def row(M, L):
    C = [r['contact_t'] for r in serves(L)]
    ck = {i for i, m in enumerate(M) if checked(m, L)}
    out = dict(serves=len(C), marks=len(M), checked=len(ck))
    for name, tol in TOLS:
        hit = match(M, C, tol)
        out[f'recall_{name}'] = round(len(hit) / max(1, len(C)), 3)
        out[f'prec_all_{name}'] = round(len(hit) / max(1, len(M)), 3)
        out[f'prec_checked_{name}'] = round(len(set(hit) & ck) / max(1, len(ck)), 3)
    return out


def found(M, L, tol=1.0):
    """The serves (label rows) that the marks M find one to one within tol s."""
    S_ = serves(L); return [S_[j] for j in match(M, [r['contact_t'] for r in S_], tol).values()]


def main():
    films = sys.argv[1:] or list(S.FILMS); res, keep = [], []
    for te in films:
        tr = S.others(te); L = S.labels(te)
        t, p = np.load(f'{S.WORK}/spotter/stage1-{tr}-to-{te}-pooled.npy')
        M1 = np.array([m for m, _ in S.marks(t, p, 0.1)])
        res.append(dict(film=te, train=tr, stage='stage1', thr=0.1, **row(list(M1), L)))
        p2 = f'{S.WORK}/spotter/verify-{tr}-to-{te}.json'
        if not os.path.exists(p2): continue
        V = [v for v in json.load(open(p2)) if np.min(abs(M1 - v['cand'])) < 1e-3]   # real stage 1 marks only
        base = {r['id'] if 'id' in r else r['contact_t']: r for r in found(list(M1), L)}
        for thr in (0.3, 0.5, 0.7):
            M2 = [v['cand'] for v in V if v['score'] >= thr]
            kept = {r['id'] if 'id' in r else r['contact_t'] for r in found(M2, L)}
            lost = sorted([r for k, r in base.items() if k not in kept], key=lambda r: r['contact_t'])
            res.append(dict(film=te, train=tr, stage='stage2', thr=thr, windows=len(V), **row(M2, L),
                            lost=[dict(contact_t=round(r['contact_t'], 2), end=r.get('end')) for r in lost]))
        for thr in np.arange(0.99, 0.0, -0.01):                # the highest threshold that keeps >= 97% of base
            M2 = [v['cand'] for v in V if v['score'] >= thr]
            if len(found(M2, L)) >= 0.97 * len(base):
                keep.append(dict(film=te, thr=round(float(thr), 2), marks=len(M2), stage1_marks=len(V),
                                 kept=len(found(M2, L)), base=len(base))); break
    for r in res: print(json.dumps({k: v for k, v in r.items() if k != 'lost'}))
    for k in keep: print(json.dumps(k))
    json.dump(dict(rows=res, keep97=keep), open(f'{S.WORK}/spotter/lofo.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
