"""Step 8c: leave-one-film-out scores. For each held-out film: stage 1 marks (stage1-<others>-to-<film>-pooled.npy)
and stage 2 picks (verify-<others>-to-<film>.json) against the 4K-checked serves of that film.

    python lofo.py [films...]        (default: zetn match2 match4)

Recall: confirmed serves with a mark within +-3 and +-1 frames (60000/1001 fps) of the contact.
Precision: marks that match a serve one to one within the same tolerance, over all marks ("all"), and over the
marks the 4K checks cover ("checked": a serve within 1 s, or a checked non-serve within 0.5 s). Marks that no
check covers are not counted as wrong in "checked"."""
import json, os, sys
import numpy as np
import stage1 as S

FR = 60000 / 1001


def match(M, C, tol):
    """One-to-one greedy match of marks M to contacts C within tol s (closest pairs first). The matched mark indices."""
    P = sorted((abs(m - c), i, j) for i, m in enumerate(M) for j, c in enumerate(C) if abs(m - c) <= tol)
    ui, uj = set(), set()
    for _, i, j in P:
        if i not in ui and j not in uj: ui.add(i); uj.add(j)
    return ui


def checked(m, L):
    return any((r['verdict'] == 'serve' and r['contact_t'] and abs(r['contact_t'] - m) <= 1.0) or
               (r['verdict'] == 'no' and abs(r['anchor'] - m) <= 0.5) for r in L)


def row(name, M, L):
    C = [r['contact_t'] for r in L if r['verdict'] == 'serve' and r['contact_t']]
    ck = [i for i, m in enumerate(M) if checked(m, L)]
    out = dict(stage=name, serves=len(C), marks=len(M), checked=len(ck))
    for f in (3, 1):
        hit = match(M, C, f / FR + 1e-6)
        out[f'recall_{f}f'] = round(len(hit) / max(1, len(C)), 3)
        out[f'prec_all_{f}f'] = round(len(hit) / max(1, len(M)), 3)
        out[f'prec_checked_{f}f'] = round(len(hit & set(ck)) / max(1, len(ck)), 3)
    for s in (0.25, 1.0):                                  # candidate recall: the window that stage 2 gets
        out[f'recall_{s}s'] = round(sum(any(abs(m - c) <= s for m in M) for c in C) / max(1, len(C)), 3)
    return out


def main():
    films = sys.argv[1:] or list(S.FILMS); res = []
    for te in films:
        tr = S.others(te); L = S.labels(te)
        p1 = f'{S.WORK}/spotter/stage1-{tr}-to-{te}-pooled.npy'
        if os.path.exists(p1):
            t, p = np.load(p1)
            for thr in (0.1, 0.5):
                res.append(dict(film=te, train=tr, thr=thr, **row('stage1', [m for m, _ in S.marks(t, p, thr)], L)))
        p2 = f'{S.WORK}/spotter/verify-{tr}-to-{te}.json'
        if os.path.exists(p2):
            V = json.load(open(p2))
            for thr in (0.5, 0.7):
                res.append(dict(film=te, train=tr, thr=thr, **row('stage2', [v['t'] for v in V if v['score'] >= thr], L)))
    for r in res: print(json.dumps(r))
    json.dump(res, open(f'{S.WORK}/spotter/lofo.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
