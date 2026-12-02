"""Step 11: the sound gives the points, the serve finder places the serve (no AI, no new training; leave-one-film-out).

    node scripts/highlights/audio.js <film>/snd/w0.raw spotter/audio-<film>.json 2     (once a film: all the hits)
    python sound_points.py [films...] [--before 2.5]

1. Rallies: runs of sound hits (audio.js, the production sound core, on channel 0 of the spatial track) with no gap
   over GAP s and at least MINH hits. Runs of 1-2 hits are kept aside as "short runs" (a fault, a let).
2. Play gate: keep a rally when, at a skeleton picture within +-0.3 s of its first hit, two players stand in the near
   half and two in the far half (features.players).
3. Serve: the stage 1 mark (threshold 0.1, model of the other films) from BEFORE s before the first hit to 0.5 s after
   it with the best stage 2 score; with none, the first hit itself ("sound only"). Second serve: one more mark of the
   same end guess 2-8 s before that serve, when a short run starts within 2.5 s before to 0.5 s after that mark.
Score: as decoder.py (+-0.5 s and +-1 s, all and checked, the serves lost from those stage 1 finds within 1 s); also
how far each labelled serve lies before the first hit of its rally."""
import json, sys
import numpy as np
import decoder as D
import features as F
import lofo as LF
import stage1 as S

GAP, MINH = 6.0, 3


def runs(hits, gap=GAP):
    out, cur = [], []
    for t in hits:
        if cur and t - cur[-1] > gap: out.append(cur); cur = []
        cur.append(t)
    if cur: out.append(cur)
    return out


def gate(film, starts):
    F.use(film); d = np.load(f'{S.WORK}/spotter/pose-{film}.npz'); tt, box, kp = d['t'], d['box'], d['kp']
    ok = []
    for s in starts:
        good = False
        for i in np.flatnonzero(abs(tt - s) <= 0.3):
            pl = F.players(box[i], kp[i])
            if len(pl['near']) >= 2 and len(pl['far']) >= 2: good = True; break
        ok.append(good)
    return ok


def place(M, rallies, short, before):
    """[(time, kind)] for the kept rallies; kind 'mark', 'sound only' or 'second'."""
    out = []
    for r in rallies:
        f = r[0]; c = [m for m in M if f - before <= m[0] <= f + 0.5]
        s = max(c, key=lambda m: m[1]) if c else None
        if s is None: out.append((f, 'sound only', None)); continue
        out.append((s[0], 'mark', s[2]))
        c2 = [m for m in M if m[2] == s[2] and 2.0 <= s[0] - m[0] <= 8.0
              and any(m[0] - 2.5 <= q[0] <= m[0] + 0.5 for q in short)]
        if c2: out.append((max(c2, key=lambda m: m[1])[0], 'second', s[2]))
    return sorted(set(out))


def main():
    args = sys.argv[1:]; before = 2.5
    if '--before' in args: i = args.index('--before'); before = float(args[i + 1]); del args[i:i + 2]
    films = args or list(S.FILMS); res = []
    for film in films:
        A = json.load(open(f'{S.WORK}/spotter/audio-{film}.json')); hits = [h[0] for h in A['hits']]
        R = runs(hits); rallies = [r for r in R if len(r) >= MINH]; short = [r for r in R if len(r) < MINH]
        g = gate(film, [r[0] for r in rallies]); kept = [r for r, k in zip(rallies, g) if k]
        M = D.marks(film); L = S.labels(film); base = LF.found([m[0] for m in M], L)
        P = place(M, kept, short, before); T = [p[0] for p in P]
        sc = D.score(T, L, base)
        # where the serves lie against the first hit of the next rally (before the gate)
        F0 = np.array([r[0] for r in rallies]); lead = []
        for r in LF.serves(L):
            j = np.searchsorted(F0, r['contact_t'] - 0.5)
            if j < len(F0) and F0[j] - r['contact_t'] <= 15: lead.append(F0[j] - r['contact_t'])
        lead = np.array(lead)
        row = dict(film=film, before=before, hits=len(hits), rallies=len(rallies), after_gate=len(kept), short_runs=len(short),
                   serves=len(LF.serves(L)), base=len(base), sound_only=sum(p[1] == 'sound only' for p in P),
                   second=sum(p[1] == 'second' for p in P),
                   serves_with_rally=len(lead), lead_median=round(float(np.median(lead)), 2) if len(lead) else None,
                   lead_over_2_5=int((lead > 2.5).sum()), lead_over_4=int((lead > 4.0).sum()), **sc)
        res.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != 'lost'}))
        print('  lost', ' '.join(f"{x['contact_t']:.2f}{(x['end'] or '?')[0]}" for x in row['lost']))
    json.dump(res, open(f'{S.WORK}/spotter/sound_points-{before}.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
