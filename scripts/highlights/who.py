"""Who is who in a fast reel, with no person: four people from their clothes, names from faces and pairs.

usage: who.py <request.json> [<answer.json>]          (HL_HOME is the work folder; the files below are in match/)

In:  feat2.npz, feat-dino.npz (the sightings of the frames at 3 a second: run_det.py, cands.py, feat2.py, feat.py),
     kf_times.txt, stretches.json ({"stretches": [[a, b], ...]}: the clips of the phone in the clean file),
     court.json, kf/ (the frames). The request names the players of each match (fastreel.py's start request).
     GALLERY: the face templates of players (gallery.py); CLEAN: the clean 4K file, for the face pictures.
     <answer.json>: {"names": {"<track>": "<player id>"}}, the players' answer to names.json.
Out: who.json: each track, its player, how sure. match-<m>.json, ident-m<m>.json, ident-m<m>-colours.json,
     ident-m<m>-model.pkl (what track.py reads), faces-chosen.json (versus.py), clips.json (each stretch: its match, its
     near pair). When a name is not sure, also names/names.json and names/face-<track>.jpg, a question for the app. Nobody
     has to answer it: the files are written all the same, and match-<m>.json leaves out what is not sure (`match_file`).
     "ask_names": true in the request is the old way: with a name that is not sure, only who.json and the question.

How, and why (ident.py and ident3.py needed a person; this does not):
1. A clip of the phone is one point, so its near pair does not change inside it. In each clip the near sightings
   split into two people: two people in one frame are never one person. Then the people of all clips join into at
   most four tracks by their clothes and looks, and the two people of one clip never join.
2. The far pair of a clip is the two tracks that are not near. Which far person is which is decided clip by clip, by
   three independent voices, each against the same tracks at the near end: the look (DINO), the colour of the shirt,
   and man or woman (CLIP; it speaks only for a pair of a man and a woman, by the near end's own reading, so the
   request's "sex" is not needed). A clip gets far names when two voices or more speak and all that speak agree;
   otherwise its far players get no name: no name is better than a wrong name (`far_verdict`). On the clips of
   25 November 2026 the old rule (two voices, in 75% of the clips) named no far player; this one named 7 of 8 clips,
   all right by eye, and left the eighth (two women at the far end, colours 0.08 apart) without names.
3. The names: every way to give the four names to the tracks gets a score from the faces (gallery.py's templates of
   the players, where a player has them), from the man/woman split (when the request says who is a man and who is a
   woman), and from the pairs (the near pair of a clip are partners in its match). How sure a name is, is its share
   of the scores of all ways. A name under SURE is not shown anywhere: no name is better than a wrong name. The team of
   a track and the match of a clip get their share from the same ways (`team_shares`, `match_shares`), and the same limit.
"""
import sys, os, json, pickle, itertools, subprocess, numpy as np, cv2
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portrait_checks

SURE = 0.9               # a name, a team or a match below this share of all the ways is left out of the reel
FACE_W, FACE_0 = 15.0, 0.30   # a face: 15 per unit of cosine over 0.30 (SFace calls two faces one person from 0.363)
PAIR_W = 6.0             # a clip whose near pair are not partners in any match: this much less
SEX_W = 3.0              # the man/woman split: this many times the log of the model's probability
LOOK_0, COLOUR_0 = 0.05, 0.05   # a far voice inside this dead zone says nothing (the look, the colour of the shirt)
SEX_GAP = 0.5            # the man/woman voice speaks for a far pair only when its two tracks differ this much at the near end
SEX_0 = 0.3              # ... and inside this dead zone it says nothing
CLEAR = (0.15, 0.15, 0.6)   # the look, the colour, man/woman: how far a voice must go to name a far pair alone (far_verdict, exact court only)
FAR_W = 1.0              # pair first: the weight of the far pairs' looks against the near pairs'
LOOK_W = 0.1             # the weight of the look (DINO) beside the clothes' colours, when people are grouped. The look
                         # follows the side of the court more than the person: on the film of 3 December 2026 the near
                         # left and near right players were 15.6 apart in the look and the two men of one pair 11.9, while
                         # the shirt colour kept them 2.1 apart with a spread of 0.5. At 0.3 two clips where the men had
                         # changed sides gave one name to both; at 0.1 every clip of 3 and 4 December joins the right
                         # person, and without a key the clips also group by pair, not by the light (test_who_pairs.py).


def pair_first(persons, pm, far=None, groups=None):
    """The four tracks of one match, pair first (5 December 2026). `persons`: [(clip, sightings)], the near people of
    each clip; `pm`: their mean look. In each clip the near pair is one pair of the match, so the clips with two near
    people split into two groups by the look of the pair (both people, matched either way), and then the two people of
    each group split across its clips, the two of one clip never together. A person thus keeps one partner. On the films
    of 3 and 4 December 2026 the join by look alone gave one track to two people of different pairs who were never near
    in the same clip (their shirts looked alike) and two tracks to one person. -> clusters (lists of indices into
    persons), or None when fewer than two clips have two near people. Clips with one near person: their person joins
    the closest track. `far`: {clip: (look, look)}, the two far people of a clip. Two clips are of one group when their
    near pairs AND their far pairs look alike: when a player's look changes (the light, a jacket), the near pair alone
    can look like the other pair, but the far end still shows the other pair. `groups`: {clip: 'A' | 'B'}, which pair
    is near in each clip, when a key says it (a person's or a model's 4K key): the clips then split by it, not by look.
    On the film of 4 December 2026 the light and the phone's angle changed after set 1, and the looks split the clips
    into set 1 and the rest, not into the two pairs; a key avoids that. Pure."""
    by = {}
    for k, (s, _) in enumerate(persons): by.setdefault(s, []).append(k)
    two = [v[:2] for v in by.values() if len(v) >= 2]
    if len(two) < 2: return None
    d = lambda i, j: float(np.linalg.norm(pm[i] - pm[j]))
    def cd(a, b):     # two clips' pairs: the cheaper of the two ways to match their people
        return min(d(a[0], b[0]) + d(a[1], b[1]), d(a[0], b[1]) + d(a[1], b[0]))
    far = far or {}; fl = lambda x, y: float(np.linalg.norm(x - y))
    def fd(s, t):     # the far pairs of two clips, the same way (0 when a clip has none)
        if s not in far or t not in far: return 0.0
        (a0, a1), (b0, b1) = far[s], far[t]
        return min(fl(a0, b0) + fl(a1, b1), fl(a0, b1) + fl(a1, b0))
    cs = [persons[q[0]][0] for q in two]
    n = len(two); D = np.array([[cd(two[i], two[j]) + FAR_W * fd(cs[i], cs[j]) for j in range(n)] for i in range(n)])
    g = [[i] for i in range(n)]                         # average linkage down to two groups of clips
    if groups:
        g = [[i for i in range(n) if groups.get(cs[i]) == x] for x in ('A', 'B')]
        rest = [i for i in range(n) if groups.get(cs[i]) not in ('A', 'B')]
        if not g[0] or not g[1]: return None
        for i in rest: g[min((0, 1), key=lambda x: np.mean(D[i, g[x]]))].append(i)
    while len(g) > 2:
        x, i, j = min(((np.mean(D[np.ix_(g[i], g[j])]), i, j) for i in range(len(g)) for j in range(i + 1, len(g))), key=lambda q: q[0])
        g[i] = g[i] + g[j]; del g[j]
    out = []
    for grp in g:
        pairs = [two[i] for i in grp]
        seed = max(pairs, key=lambda q: d(q[0], q[1]))
        cen = [pm[seed[0]].copy(), pm[seed[1]].copy()]
        for _ in range(10):
            lab = [[], []]
            for a, b in pairs:
                keep = np.linalg.norm(pm[a] - cen[0]) + np.linalg.norm(pm[b] - cen[1]); swap = np.linalg.norm(pm[a] - cen[1]) + np.linalg.norm(pm[b] - cen[0])
                x, y = (a, b) if keep <= swap else (b, a); lab[0].append(x); lab[1].append(y)
            cen = [np.mean([pm[k] for k in lab[c]], 0) for c in (0, 1)]
        out += lab
    used = {k for c in out for k in c}
    for k in range(len(persons)):                       # a clip with one near person
        if k in used: continue
        s = persons[k][0]
        ok = [c for c in range(len(out)) if not any(persons[q][0] == s for q in out[c])]
        if ok: out[min(ok, key=lambda c: np.linalg.norm(pm[k] - np.mean([pm[q] for q in out[c]], 0)))].append(k)
    return out


def crowded(near, far):
    """Do the stills of one clip show more people on the court than the play has? near, far: how many people stand at each end, still after still. Five at one moment; or three at one end in two stills in a row: in one still alone
    a player at the net can have the feet at the wrong end. A sign of a fifth person, and not more: somebody who takes the place of a player is not seen. Pure."""
    return any(a + b > 4 for a, b in zip(near, far)) or any(min(x[i:i + 2]) > 2 for x in (near, far) for i in range(len(x) - 1))


def main():
    Z = os.environ['HL_HOME']; M = f'{Z}/match'
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import court
    REQ = json.load(open(sys.argv[1])); ANS = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and os.path.exists(sys.argv[2]) else {}
    # the players: one list for all the matches of the upload, in the order the request names them
    players, team_of = [], []
    for m in REQ['matches']:
        tm = {}
        for p in m['players']:
            pid = str(p.get('id') or p['name'])
            if pid not in [q['id'] for q in players]: players.append({'id': pid, 'name': p['name'], 'sex': p.get('sex')})
            tm[[q['id'] for q in players].index(pid)] = int(p['team'])
        team_of.append(tm)
    NP = len(players)
    z = np.load(f'{M}/feat2.npz'); zd = np.load(f'{M}/feat-dino.npz')
    names, fr, box, kp, col, ok = z['names'], z['frame'], z['box'], z['kp'], z['col'], z['ok']; N = len(box)
    assert (zd['frame'] == fr).all() and np.allclose(zd['box'], box), 'feat2 and feat-dino must list the same sightings'
    emb = zd['emb']
    T = np.array([float(x) for x in open(f'{M}/kf_times.txt')])
    STR = json.load(open(f'{M}/stretches.json'))['stretches']
    cuts = [a for a, b in STR] + [STR[-1][1]]
    t = np.array([T[int(str(n)[:6]) - 1] for n in names])[fr]
    st = np.searchsorted(cuts, t, side='right') - 1; st[(t >= cuts[-1])] = -1
    CT = [court.at(x) for x in t]                          # the court of the film at each sighting's time (court.py)
    zn = np.array([c.zone(b) or '' for c, b in zip(CT, box)]); h = box[:, 3] - box[:, 1]; cx = (box[:, 0] + box[:, 2]) / 2; fy = box[:, 3]
    # not people: a weak pose, a box in the same place in many frames, two boxes on one person (as ident3.py)
    static, many = things(box, [c.proven(b) for c, b in zip(CT, box)])
    dup = np.zeros(N, bool)
    for f in np.unique(fr):
        g = sorted(np.where(fr == f)[0], key=lambda i: -box[i, 4])
        for a in range(len(g)):
            for b in range(a + 1, len(g)):
                A, B = box[g[a]], box[g[b]]; iw = min(A[2], B[2]) - max(A[0], B[0]); ih = min(A[3], B[3]) - max(A[1], B[1])
                if iw > 0 and ih > 0 and iw * ih > 0.7 * min((A[2] - A[0]) * (A[3] - A[1]), (B[2] - B[0]) * (B[3] - B[1])): dup[g[b]] = True
    person = (kp[:, :, 2].mean(1) >= 0.4) & ~static & ~dup & (ok[:, 0] > 0) & (zn != '') & (st >= 0)
    print('sightings', N, 'people', int(person.sum()), 'near', int((person & (zn == 'near')).sum()), 'far', int((person & (zn == 'far')).sum()), 'clips', len(STR))
    pca = PCA(min(48, int(person.sum()) - 1), random_state=0).fit(emb[person])
    pemb = pca.transform(emb)
    c9 = col.copy(); c9[:, 3:6] *= ok[:, 1:2]; c9[:, 6:9] *= ok[:, 2:3]
    X = np.concatenate([c9 * 4.0, ok[:, 1:3], pemb[:, :32] * LOOK_W], 1)     # the look for clustering (LOOK_W)

    def split2(idx):
        """The sightings of one end of one clip as two people: two in one frame are two people."""
        frames = {}
        for i in sorted(idx, key=lambda i: -box[i, 4]): frames.setdefault(int(fr[i]), []).append(i)
        two = [g[:2] for g in frames.values() if len(g) >= 2]
        if not two:
            return {i: 0 for i in idx}
        p0 = max(two, key=lambda p: np.linalg.norm(X[p[0]] - X[p[1]]))
        cen = [X[p0[0]].copy(), X[p0[1]].copy()]; lab = {}
        for _ in range(10):
            lab = {}
            for g in frames.values():
                if len(g) >= 2:
                    a, b = g[0], g[1]
                    keep = np.linalg.norm(X[a] - cen[0]) + np.linalg.norm(X[b] - cen[1]); swap = np.linalg.norm(X[a] - cen[1]) + np.linalg.norm(X[b] - cen[0])
                    lab[a], lab[b] = (0, 1) if keep <= swap else (1, 0)
                    for i in g[2:]: lab[i] = -1
                else:
                    lab[g[0]] = int(np.linalg.norm(X[g[0]] - cen[1]) < np.linalg.norm(X[g[0]] - cen[0]))
            cen = [X[[i for i, v in lab.items() if v == k]].mean(0) if any(v == k for v in lab.values()) else cen[k] for k in (0, 1)]
        return lab

    # 1. near: two people in each clip, then at most four tracks over all clips
    persons = []          # [clip, indices]
    for s in range(len(STR)):
        idx = np.where(person & (zn == 'near') & (st == s))[0]
        if len(idx) < 3: continue
        lab = split2(idx)
        for k in (0, 1):
            ii = np.array([i for i, v in lab.items() if v == k], int)
            if len(ii) >= 3: persons.append((s, ii))
    pm = [X[ii].mean(0) for _, ii in persons]
    cl = [[k] for k in range(len(persons))]
    farp = {}                                   # the two far people of each clip, for the pair first
    for s in range(len(STR)):
        idx = np.where(person & (zn == 'far') & (st == s))[0]
        if len(idx) < 4: continue
        lab = split2(idx); sl = [[i for i, v in lab.items() if v == k] for k in (0, 1)]
        if min(len(x) for x in sl) >= 2: farp[s] = tuple(X[x].mean(0) for x in sl)
    # a key's near pair of each clip ({"<clip>": "A" | "B"}), when the job has one (fastreel.py, a 4K key)
    KN = {int(k): v for k, v in json.load(open(f'{M}/key-near.json')).items()} if os.path.exists(f'{M}/key-near.json') else None
    PF = pair_first(persons, pm, farp, KN) if len(REQ['matches']) == 1 else None      # one match: one pairing, so the pair first

    def cdist(a, b):
        if {persons[k][0] for k in a} & {persons[k][0] for k in b}: return np.inf
        return float(np.mean([np.linalg.norm(pm[i] - pm[j]) for i in a for j in b]))
    merges = []
    if PF: cl = [c for c in PF if c]; print('tracks pair first:', [len(c) for c in cl], 'people')
    while not PF and len(cl) > 1:
        d, i, j = min(((cdist(cl[i], cl[j]), i, j) for i in range(len(cl)) for j in range(i + 1, len(cl))), key=lambda x: x[0])
        if not np.isfinite(d) or len(cl) <= 4: break
        merges.append(round(d, 2)); cl[i] = cl[i] + cl[j]; del cl[j]
    cl.sort(key=lambda c: -sum(len(persons[k][1]) for k in c))
    K = len(cl)
    ident = np.full(N, -1)
    near_of = {s: [] for s in range(len(STR))}
    for k, c in enumerate(cl):
        for q in c: ident[persons[q][1]] = k; near_of[persons[q][0]].append(k)
    apart = min((cdist(cl[i], cl[j]) for i in range(K) for j in range(i + 1, K) if np.isfinite(cdist(cl[i], cl[j]))), default=np.inf)
    print('tracks', K, 'sightings', [int((ident == k).sum()) for k in range(K)], 'merges up to', max(merges, default=0), 'closest two tracks', round(apart, 2))
    print('near pair of each clip', [sorted(near_of[s]) for s in range(len(STR))])

    # 2. far: the two tracks that are not near; which is which, clip by clip, only where the voices agree
    far_lab = {}; far_clips = []; sexn = {}
    if K == 4:
        groups = []
        for s in range(len(STR)):
            if len(near_of[s]) != 2: continue
            pair = tuple(k for k in range(4) if k not in near_of[s])
            idx = np.where(person & (zn == 'far') & (st == s))[0]
            if len(idx) < 4: continue
            lab = split2(idx)
            sl = [np.array([i for i, v in lab.items() if v == k], int) for k in (0, 1)]
            if min(len(x) for x in sl) >= 2: groups.append((s, pair, sl))
        nmean = {k: (X[ident == k].mean(0), pemb[ident == k][:, :32].mean(0), c9[ident == k][:, :3].mean(0)) for k in range(4)}
        # voice 3: man or woman (CLIP), the near end's reading of each track against the far person's own reading. The
        # request's "sex" is not needed: the near end, where a player is large, says which track of the pair is the woman.
        woman = Woman() if groups else None
        if woman and woman.ok:
            sexn = {k: v for k, v in ((k, woman.share(f'{M}/kf', names, fr, box, near_crops(ident, k, h))) for k in range(4)) if v is not None}
            print('woman share at the near end', {k: round(v, 2) for k, v in sexn.items()})
        for s, (a, b), (s0, s1) in groups:
            # voice 1: the look (DINO); voice 2: the colour of the shirt. Each against the same tracks at the near end.
            v = []
            for key in (1, 2):
                f0 = (pemb[s0][:, :32] if key == 1 else c9[s0][:, :3]).mean(0); f1 = (pemb[s1][:, :32] if key == 1 else c9[s1][:, :3]).mean(0)
                keep = np.linalg.norm(f0 - nmean[a][key]) + np.linalg.norm(f1 - nmean[b][key]); swap = np.linalg.norm(f0 - nmean[b][key]) + np.linalg.norm(f1 - nmean[a][key])
                v.append((swap - keep) / (swap + keep + 1e-9))
            w = None
            if woman and woman.ok and a in sexn and b in sexn and abs(sexn[a] - sexn[b]) >= SEX_GAP:
                w0, w1 = (woman.share(f'{M}/kf', names, fr, box, far_crops(x, h)) for x in (s0, s1))
                if w0 is not None and w1 is not None: w = (w0 - w1) * np.sign(sexn[a] - sexn[b]); v.append(w)
            alone = all(floor_share([CT[i].proven(box[i]) for i in x]) for x in (s0, s1))
            named, side = far_verdict(v, alone)
            print(f'far c{s}: tracks {a},{b} look {v[0]:+.3f} colour {v[1]:+.3f} man/woman ' + (f'{w:+.2f}' if w is not None else 'silent') + f' -> {"names" if named else "no names"}')
            if named:
                o = (a, b) if side > 0 else (b, a)
                for i in s0: far_lab[i] = o[0]
                for i in s1: far_lab[i] = o[1]
                far_clips.append(s)
        print('far: clips with far names', len(far_clips), 'of', len(groups), far_clips)
    far_named = bool(far_clips)

    # 3. the names
    G = {'players': {}}
    if os.environ.get('GALLERY') and os.path.exists(os.environ['GALLERY']): G = json.load(open(os.environ['GALLERY']))
    def gal_key(p):
        """The gallery's entry of a player: by id, then by first name (one letter may differ: "Jon", "John")."""
        if p['id'] in G['players']: return p['id']
        for n in G['players']:
            if edits(n.lower(), p['name'].lower()) <= (1 if len(p['name']) >= 4 else 0): return n
        return None
    # faces of each track (faces.py reads the near sightings of an ident file). A track can hold a few pictures of somebody
    # else, so each sighting says how sure it is of its own track, and faces.py takes only the sure ones.
    own, gap = sure_of(look_feats(col, ok, emb, pca), np.where(ident >= 0)[0], ident, K)
    json.dump({'sightings': [{'f': str(names[fr[i]]), 't': round(float(t[i]), 2), 'box': [round(float(v), 1) for v in box[i]], 'zone': 'near', 'id': int(ident[i]), 'conf': round(float(own[i]), 3), 'margin': round(float(gap[i]), 2)}
                             for i in range(N) if ident[i] >= 0]}, open(f'{M}/ident-tracks.json', 'w'))
    here = os.path.dirname(os.path.abspath(__file__))
    subprocess.run([sys.executable, f'{here}/faces.py', f'{M}/kf', f'{M}/feat2.npz', f'{M}/ident-tracks.json', f'{M}/faces-tracks.json'], check=True, capture_output=True)
    FT = json.load(open(f'{M}/faces-tracks.json'))
    score = np.zeros((K, NP)); like = {}
    if any(gal_key(p) for p in players):
        import gallery
        for k in range(K):
            tk = gallery.templates(f'{M}/kf', FT.get(str(k), []))
            for j, p in enumerate(players):
                g = gal_key(p)
                if g and tk:
                    L = gallery.likeness(tk, [np.array(x) for x in G['players'][g]['templates']]); like[(k, j)] = round(L, 3)
                    score[k, j] += FACE_W * (L - FACE_0)
    print('faces of each track', {k: len(FT.get(str(k), [])) for k in range(K)}, 'likeness', like)
    sexp = {}
    if any(p.get('sex') in ('m', 'f') for p in players):
        sexp = sexn or woman_share(f'{M}/kf', names, fr, box, ident, K, h)
        for k, pw in sexp.items():
            for j, p in enumerate(players):
                if p.get('sex') in ('m', 'f'): score[k, j] += SEX_W * np.log(max(1e-3, pw if p['sex'] == 'f' else 1 - pw))
        print('woman share of each track', {k: round(v, 2) for k, v in sexp.items()})
    pairs_seen = [tuple(near_of[s]) for s in range(len(STR)) if len(near_of[s]) == 2]
    ans_names = ANS.get('names') or {}
    if ans_names:
        err = validate_answer_pairs(ans_names, players, team_of, pairs_seen, K)
        if err:
            raise SystemExit(f'who.py refused invalid answer.json: {err}')
    for k, pid in ans_names.items():
        j = [p['id'] for p in players].index(str(pid)) if str(pid) in [p['id'] for p in players] else None
        if j is not None and int(k) < K: score[int(k)] += -50; score[int(k), j] += 100     # a player's answer decides
    ways = []
    for perm in itertools.permutations(range(NP), K):
        v = sum(score[k, perm[k]] for k in range(K))
        for a, b in pairs_seen:
            if not any(perm[a] in tm and perm[b] in tm and tm[perm[a]] == tm[perm[b]] for tm in team_of): v -= PAIR_W
        ways.append((v, perm))
    vs = np.array([v for v, _ in ways]); w = np.exp(vs - vs.max()); w /= w.sum()
    best = ways[int(np.argmax(vs))][1]
    conf = [float(sum(wi for wi, (_, p) in zip(w, ways) if p[k] == best[k])) for k in range(K)]
    ask = [k for k in range(K) if conf[k] < SURE]
    who = {'tracks': [{'track': k, 'player': players[best[k]]['id'], 'name': players[best[k]]['name'], 'confidence': round(conf[k], 3), 'sightings': int((ident == k).sum()),
                       'faces': len(FT.get(str(k), [])), 'likeness': {players[j]['id']: v for (kk, j), v in like.items() if kk == k}, 'woman': round(sexp[k], 2) if k in sexp else None} for k in range(K)],
           'far_named': bool(far_named), 'state': 'names' if ask else 'sure', 'ask': ask, 'near_pairs': [sorted(near_of[s]) for s in range(len(STR))]}
    if Woman.why: who['no_model'] = Woman.why      # the job says it in "fallbacks"
    teams = team_shares(w, [p for _, p in ways], best, team_of)
    if ask and not REQ.get('ask_names'):       # the job goes on without the names that are not sure
        who['goes_on'] = True
        for k, x in enumerate(who['tracks']): x.update(sure=k not in ask, team_confidence=[round(q[k], 3) for q in teams])
    json.dump(who, open(f'{M}/who.json', 'w'), indent=1)
    print(json.dumps({'state': who['state'], 'tracks': [(x['track'], x['name'], x['confidence']) for x in who['tracks']]}))
    if ask:
        face_pictures(M, FT, ident, names, fr, box, t, K, players, best, conf, ask, REQ)
        if REQ.get('ask_names'):               # nothing of a run before that went on may stay in use
            for f in os.listdir(M):
                if f in ('clips.json', 'faces-chosen.json') or f.startswith(('match-', 'ident-m')): os.remove(f'{M}/{f}')
            return
    # 4. the files of track.py, versus.py and reel_points.py, with the player of each track as its id. With a name that is
    # not sure, the id is only a number that keeps one person apart from the other three: match-<m>.json has no name for it.
    pid = np.full(N, -1)
    for i in range(N):
        if ident[i] >= 0: pid[i] = best[ident[i]]
        elif i in far_lab: pid[i] = best[far_lab[i]]
    near = [near_of[s] for s in range(len(STR))]; clip_match = clip_matches(best, near, team_of)
    match_sure = [v >= SURE for v in match_shares(w, [p for _, p in ways], best, near, team_of)]
    for mi, m in enumerate(REQ['matches']):
        tm = team_of[mi]; mt = {'venue': REQ.get('venue') or '', 'date': '', **({'played': REQ['date']} if REQ.get('date') else {}), 'score': m.get('score') or '',
                               'names': {str(j): players[j]['name'] for j in range(NP)}, 'team': {str(j): tm.get(j, 0) for j in range(NP)}}
        ta = ' & '.join(players[j]['name'] for j in range(NP) if tm.get(j) == 0); tb = ' & '.join(players[j]['name'] for j in range(NP) if tm.get(j) == 1)
        mt.update({'pair_a': ta, 'pair_b': tb, 'title_a': m.get('title_a') or ta, 'title_b': m.get('title_b') or tb})
        if ask: mt = match_file(mt, [best[k] for k in range(K) if k not in ask], [best[k] for k in range(K) if teams[mi][k] >= SURE])
        json.dump(mt, open(f'{M}/match-{mi + 1}.json', 'w'))
    # A clip's names are sure only when its near pair are partners (27 November 2026: in five of eight clips of a whole
    # film the near "pair" was two opponents, because a track held two people, and the clip named the wrong pair).
    # A clip that is not sure has no names at all: no tag, no name over a close look, no far names (reel_points.py).
    names_sure = [len(near_of[s]) == 2 and any(all(best[k] in tm for k in near_of[s]) and tm[best[near_of[s][0]]] == tm[best[near_of[s][1]]] for tm in team_of)
                  for s in range(len(STR))]
    far_clips = [s for s in far_clips if names_sure[s]]
    def at(s, end): return [int((person & (fr == f) & (zn == end)).sum()) for f in np.unique(fr[st == s])]
    crowd = [crowded(at(s, 'near'), at(s, 'far')) for s in range(len(STR))]      # portrait_checks.pairs_by_play: such a clip proves no pair
    no_name = {'no_name': sorted(set(range(NP)) - {best[k] for k in range(K) if k not in ask})} if ask else {}      # missing.py says it under the reel
    json.dump({'clips': [{'a': a, 'b': b, 'match': clip_match[s] + 1, 'near': [best[k] for k in near_of[s]], 'far_named': s in far_clips, 'names_sure': names_sure[s],
                          **no_name, **({} if match_sure[s] else {'match_sure': False}), **({'crowd': True} if crowd[s] else {})}
                         for s, (a, b) in enumerate(STR)],
               'far_named': bool(far_clips)}, open(f'{M}/clips.json', 'w'), indent=1)
    ident_files(M, N, names, fr, box, col, ok, emb, pca, t, st, zn, person, pid, static, many, STR, clip_match, near_of, best, far_clips, team_of, NP)
    # the face of each player when portrait.py finds none: the first that is surely the player's own (own_face)
    chosen, proved = {}, {}; E = face_numbers(f'{M}/kf', {k: FT.get(str(k), []) for k in range(K)})
    for k in range(K):
        good = [o for n, (o, e) in enumerate(E[k]) if portrait_checks.own_face(e, [x for q, (_, x) in enumerate(E[k]) if q != n], [[x for _, x in E[j]] for j in range(K) if j != k])]
        if good: chosen[str(best[k])] = [dict(good[0], own=True)]
        elif FT.get(str(k)): print(f'track {k}: no face that is surely its own')
        proved[k] = [e for o, e in E[k] if o in good or not good]
    for k in portrait_checks.two_of_one(proved, {k for k in range(K) if k not in ask}):
        if chosen.pop(str(best[k]), None): print(f'track {k}: no face, another track has the face of the same person')
    json.dump(chosen, open(f'{M}/faces-chosen.json', 'w'))      # "own": the face passed both checks; portrait.py takes no other one
    print('WHO_GOES_ON' if ask else 'WHO_SURE')


def look_feats(col, ok, emb, pca):
    """-> f(indices): the clothes and the look of these sightings, as the models of track.py read them."""
    def feats(idx):
        c = col[idx].copy(); c[:, 3:6] *= ok[idx, 1:2]; c[:, 6:9] *= ok[idx, 2:3]
        return np.concatenate([c * 4.0, ok[idx, 1:3], pca.transform(emb[idx]) * 0.6], 1)
    return feats


def sure_of(feats, idx, ident, K):
    """How sure each sighting is of its own track: (share, margin), as "conf" and "margin" of ident-m<m>.json. A model learns the
    tracks from all their sightings, so a picture of another person in a track gets a low share. One track alone: nothing to
    compare with, so nothing is sure."""
    conf, margin = np.zeros(len(ident)), np.zeros(len(ident))
    if len(np.unique(ident[idx])) < 2: return conf, margin
    Q = learn(feats, idx, ident[idx], idx, K)[2]
    conf[idx] = Q[np.arange(len(idx)), ident[idx]]; margin[idx] = lead(Q)
    return conf, margin


def learn(feats, idx, who, sel, n):
    """A model of who is who from the sightings `idx` (`who`: 0 to n - 1), and its shares for the sightings `sel`."""
    sc = StandardScaler().fit(feats(idx)); clf = LogisticRegression(C=0.5, max_iter=3000).fit(sc.transform(feats(idx)), who)
    Q = np.full((len(sel), n), 1e-3); Q[:, clf.classes_] = clf.predict_proba(sc.transform(feats(sel)))
    return sc, clf, Q


def lead(Q):
    """How far the best share is from the second, as a logarithm."""
    srt = np.sort(Q, 1); return np.log(srt[:, -1] + 1e-6) - np.log(srt[:, -2] + 1e-6)


def face_numbers(frames, faces):
    """{track: [(face, its 128 numbers or None)]} of the faces that faces.py found (gallery.py, SFace)."""
    if not any(faces.values()): return {k: [] for k in faces}
    import gallery
    return {k: [(o, (gallery.templates(frames, [o]) or [None])[0]) for o in v] for k, v in faces.items()}


def clip_matches(perm, near, team_of):
    """The match (0, 1, ...) of each clip when the tracks are the players `perm`: the one in which its near pair are partners. Pure.
    near: the tracks of the near pair of each clip; team_of: [{player: team}] of each match."""
    out = []
    for tracks in near:
        nr = [perm[k] for k in tracks]; m = None
        if len(nr) == 2:
            fits = [mi for mi, tm in enumerate(team_of) if all(x in tm for x in nr) and tm[nr[0]] == tm[nr[1]]]
            m = fits[0] if len(fits) == 1 else (out[-1] if out and out[-1] in fits else (fits[0] if fits else None))
        out.append(m)
    for s in range(len(near)):       # a clip with no clear near pair keeps the match of the clip before it (or after it)
        if out[s] is None: out[s] = next((out[x] for x in list(range(s - 1, -1, -1)) + list(range(s + 1, len(near))) if out[x] is not None), 0)
    return out


def team_shares(w, perms, best, team_of):
    """How sure the team of each track is, for each match: the share of all the ways (w) that give the track any player of the
    team it has in the best way. Two partners who look alike can both be not sure while their team is. Pure."""
    return [[float(sum(wi for wi, p in zip(w, perms) if tm.get(p[k]) == tm.get(b))) if b in tm else 0.0 for k, b in enumerate(best)] for tm in team_of]


def match_shares(w, perms, best, near, team_of):
    """How sure the match of each clip is: the share of all the ways (w) that give the clip the match of the best way, and no
    other match. A clip whose near pair are partners in two matches is of neither for sure. Pure."""
    if len(team_of) == 1: return [1.0] * len(near)
    got = [only_matches(p, near, team_of) for p in perms]
    return [float(sum(wi for wi, g in zip(w, got) if g[s] == m)) for s, m in enumerate(clip_matches(best, near, team_of))]


def only_matches(perm, near, team_of):
    """The one match that each clip fits when the tracks are the players `perm`, or None. A clip with no clear near pair is of a
    match only when the clear clips before and after it are both of that match. Pure."""
    fits = [[mi for mi, tm in enumerate(team_of) if len(x) == 2 and all(perm[k] in tm for k in x) and tm[perm[x[0]]] == tm[perm[x[1]]]] for x in near]
    out = [f[0] if len(f) == 1 else None for f in fits]
    for s, f in enumerate(fits):
        if f: continue
        a, b = (next((out[x] for x in r if fits[x]), None) for r in (range(s - 1, -1, -1), range(s + 1, len(near))))
        if a is not None and a == b: out[s] = a
    return out


def match_file(mt, named, teamed):
    """match-<m>.json when a name is not sure. "names" is empty for each player who is not in `named`, and "team" has no entry
    for a player who is not in `teamed`: what reads them can show no guess. "roster" keeps the four names and their teams
    as the match has them, for text that points at nobody in the picture (the opening, versus.py). Pure."""
    return dict(mt, names={j: v if int(j) in named else '' for j, v in mt['names'].items()}, team={j: v for j, v in mt['team'].items() if int(j) in teamed},
                roster={'names': mt['names'], 'team': mt['team']})


def validate_answer_pairs(ans_names, players, team_of, pairs_seen, num_tracks=None):
    """Validate an `<answer.json>` track->player map against observed 2-track near pairs.

    Refuses stale or mismatched answers (e.g. from a different stretch/run whose track IDs changed) that either:
      - assign the same player id to two different tracks, or
      - map two tracks seen together as a near pair onto players who are NEVER partners in any match (`team_of`).
    Returns None when valid, else a clear error string. Pure."""
    if not ans_names:
        return None
    id_to_idx = {str(p['id']): idx for idx, p in enumerate(players or [])}
    track_to_idx = {}
    seen_players = {}
    for k_raw, pid in ans_names.items():
        try:
            k = int(k_raw)
        except (TypeError, ValueError):
            continue
        if num_tracks is not None and (k < 0 or k >= int(num_tracks)):
            continue
        j = id_to_idx.get(str(pid))
        if j is None:
            continue
        if j in seen_players and seen_players[j] != k:
            return f"duplicate player {pid!r} assigned to tracks {seen_players[j]} and {k}"
        seen_players[j] = k
        track_to_idx[k] = j
    for a, b in (pairs_seen or []):
        if a in track_to_idx and b in track_to_idx:
            pa, pb = track_to_idx[a], track_to_idx[b]
            if not any(pa in tm and pb in tm and tm[pa] == tm[pb] for tm in (team_of or [])):
                return (
                    f"observed near pair tracks ({a}, {b}) mapped to non-partners "
                    f"({players[pa]['id']}, {players[pb]['id']}); track order does not match this run"
                )
    return None


def edits(a, b):
    """The number of letters to add, remove or change to make a into b (Levenshtein). Pure."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def ident_files(M, N, names, fr, box, col, ok, emb, pca, t, st, zn, person, pid, static, many, STR, clip_match, near_of, best, far_clips, team_of, NP):
    """ident-m<m>.json, -colours.json and -model.pkl for track.py, as ident3.py wrote them. "far_clips": the spans of the
    clips whose far players have names (track.py names a far player only there, from the labelled far sightings)."""
    far_named = bool(far_clips)
    feats = look_feats(col, ok, emb, pca)
    MODELS = {}; P = np.zeros((N, NP)); margin = np.zeros(N)
    for zz in ('near', 'far'):
        if zz == 'far' and not far_named: continue
        si = np.where(person & (zn == zz) & (pid >= 0))[0]
        if len(np.unique(pid[si])) < 2: continue
        sel = np.where(person & (zn == zz))[0]; sc, clf, Q = learn(feats, si, pid[si], sel, NP); P[sel] = Q
        MODELS[zz] = (sc, clf); margin[sel] = lead(Q)
    static_boxes = still_boxes(box, static, many)
    cn = []
    for k in range(NP):
        row = []
        for part in range(3):
            m = (pid == k) & (zn == 'near') & (ok[:, part] > 0)
            row += np.median(col[m][:, part * 3:part * 3 + 3], 0).tolist() if m.sum() > 10 else [0, 0, 0]
        cn.append(row)
    nb = int(STR[-1][1]) + 2
    for mi, tm in enumerate(team_of):
        S0 = [s for s in range(len(STR)) if clip_match[s] == mi]
        if not S0: continue
        pa = sorted(j for j in tm if tm[j] == 0); pb = sorted(j for j in tm if tm[j] == 1)
        first = next((s for s in S0 if len(near_of[s]) == 2), S0[0])
        near0 = sorted(best[k] for k in near_of[first]) if len(near_of[first]) == 2 else pa
        pairs = [near0, pb if near0 == pa else pa] if near0 in (pa, pb) else [pa, pb]
        npair = np.zeros(nb, int); sure = np.zeros(nb, bool)
        for b in range(nb):
            s = next((s for s in S0 if STR[s][0] <= b + 0.5 < STR[s][1]), None)
            if s is None or len(near_of[s]) != 2: continue
            nb_ = sorted(best[k] for k in near_of[s])
            if nb_ not in pairs: continue      # two opponents at one end: a track holds two people, so no end is sure
            npair[b] = pairs.index(nb_); sure[b] = True
        pre = f'{M}/ident-m{mi + 1}'
        sights = [{'f': str(names[fr[i]]), 't': round(float(t[i]), 2), 'box': [round(float(v), 1) for v in box[i]], 'zone': str(zn[i]), 'id': int(pid[i]),
                   'conf': round(float(P[i, pid[i]]) if pid[i] >= 0 else 0, 3), 'margin': round(float(margin[i]), 2)} for i in range(N) if person[i] and st[i] in S0]
        fc = [STR[s] for s in far_clips if s in S0]
        json.dump({'pairs': pairs, 'bin': 1.0, 'near_pair': npair.tolist(), 'sure': sure.tolist(), 'static_boxes': static_boxes, 'far_named': bool(fc), 'far_clips': fc,
                   'sightings': sights}, open(pre + '.json', 'w'))
        json.dump({'near': cn}, open(pre + '-colours.json', 'w'))
        pickle.dump({'pca': pca, 'models': MODELS, 'pairs': pairs}, open(pre + '-model.pkl', 'wb'))
        print('wrote', pre, 'pairs', pairs, 'clips', S0)


def things(box, proven, most=25):
    """-> (which sightings are no person, how many pictures have a box at the place of each). No person: a box at the same place in more than `most` pictures. But on the exact court's floor nothing but people stands
    (proven: `At.proven` of each box): a player who waits for eight seconds is no thing, and someone who waits behind the glass still is one. Pure."""
    box = np.asarray(box, float); cell = np.stack([(box[:, 0] + box[:, 2]) / 2 // 10, box[:, 3] // 10, (box[:, 3] - box[:, 1]) // 10], 1).astype(int)
    _, inv, cnt = np.unique(cell, axis=0, return_inverse=True, return_counts=True)
    many = cnt[inv.ravel()]
    return (many > most) & ~np.array(proven, bool), many


def still_boxes(box, static, many):
    """One box for each thing that `things` found, the most seen first: boxes that overlap by half in width and height are one thing. Pure."""
    out = []
    for i in np.argsort(-np.asarray(many)):
        if not static[i]: continue      # not "break": on the exact court a player who waits can have the most pictures of all
        b = box[i]
        if not any(min(b[2], q[2]) - max(b[0], q[0]) > 0.5 * (b[2] - b[0]) and min(b[3], q[3]) - max(b[1], q[1]) > 0.5 * (b[3] - b[1]) for q in out): out.append([float(v) for v in b[:4]])
    return out


def floor_share(on, least=0.5):
    """Whether one far person of a clip stands on the exact court: `At.proven` of each of their sightings. A sighting at a time without a camera (None)
    proves nothing, so the whole clip is not proven then. Pure."""
    return bool(on) and None not in on and sum(on) >= least * len(on)


def far_verdict(v, alone=False):
    """One clip's far names from its voices, as (named, side): side > 0 keeps the split's order, < 0 swaps it. v holds the
    look and the colour, and the man/woman voice when it speaks. A voice inside its dead zone says nothing; the clip gets
    names only when two voices or more speak and every one that speaks says the same.
    alone (both people of the clip are proven on the exact court's floor, `floor_share`): one voice is enough when it speaks clearly
    (CLEAR) and the others say nothing. A voice that disagrees still takes the names away. Pure."""
    zones = [LOOK_0, COLOUR_0, SEX_0][:len(v)]
    said = [np.sign(x) for x, z in zip(v, zones) if abs(x) > z]
    clear = alone and len(said) == 1 and any(abs(x) > c for x, c in zip(v, CLEAR))
    if len(set(said)) != 1 or not (len(said) >= 2 or clear): return False, 0
    return True, int(said[0])


def near_crops(ident, k, h):
    """The largest near sightings of track k (at most 12): the man/woman reading where a player is large."""
    return sorted(np.where(ident == k)[0], key=lambda i: -h[i])[:12]


def far_crops(idx, h):
    """The largest sightings of one far person in one clip (at most 12)."""
    return sorted(idx, key=lambda i: -h[i])[:12]


class Woman:
    """The man/woman split: an open image-text model (CLIP, MIT licence), loaded once. Optional: without it, ok is False."""
    why = None      # why the last one did not load

    def __init__(self):
        self.ok = False
        try:
            import torch
            from transformers import CLIPModel, CLIPProcessor
            name = os.environ.get('CLIP', 'openai/clip-vit-base-patch32')
            self.torch, self.model, self.proc = torch, CLIPModel.from_pretrained(name).eval(), CLIPProcessor.from_pretrained(name)
            self.ok = True
        except Exception as e:
            Woman.why = f'{type(e).__name__}: {str(e)[:200]}'; print('no man/woman model:', Woman.why)

    def share(self, frames, names, fr, box, idx):
        """The median probability of "a woman" over the crops of the sightings idx, or None."""
        crops = []
        for i in idx:
            im = cv2.imread(f'{frames}/{names[fr[i]]}'); b = box[i].astype(int)
            c = im[max(0, b[1]):b[3], max(0, b[0]):b[2]]
            if c.size: crops.append(cv2.cvtColor(c, cv2.COLOR_BGR2RGB))
        if not crops: return None
        with self.torch.no_grad():
            x = self.proc(text=['a photo of a man playing padel', 'a photo of a woman playing padel'], images=crops, return_tensors='pt', padding=True)
            p = self.model(**x).logits_per_image.softmax(-1)[:, 1].numpy()
        return float(np.clip(np.median(p), 0.02, 0.98))


def woman_share(frames, names, fr, box, ident, K, h, woman=None):
    """The man/woman split of each track: CLIP on the largest near sightings. Optional."""
    woman = woman or Woman()
    if not woman.ok: return {}
    out = {}
    for k in range(K):
        v = woman.share(frames, names, fr, box, near_crops(ident, k, h))
        if v is not None: out[k] = v
    return out


def face_pictures(M, FT, ident, names, fr, box, t, K, players, best, conf, ask, REQ):
    """names/face-<track>.jpg (a square around the face, from the 4K file where it is there) and names/names.json."""
    d = f'{M}/names'; os.makedirs(d, exist_ok=True)
    clean = os.environ.get('CLEAN')
    tracks = []
    for k in range(K):
        fc = (FT.get(str(k)) or [None])[0]
        if fc:
            x, y, w, hh = fc['face']; tt = fc['t']; s = 3.0 * max(w, hh); cxy = (x + w / 2, y + hh / 2 + 0.25 * hh)
        else:       # no face to the camera: the largest sighting of the track
            i = max(np.where(ident == k)[0], key=lambda i: box[i, 3] - box[i, 1]); b = box[i]; tt = float(t[i])
            s = max(b[2] - b[0], b[3] - b[1]) * 0.6; cxy = ((b[0] + b[2]) / 2, b[1] + s / 2)
        img, K4 = None, 1
        if clean and os.path.exists(clean):
            r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{tt:.3f}', '-i', clean, '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True)
            img = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR) if r.stdout else None
            if img is not None: K4 = img.shape[1] / 1920
        if img is None:
            img = cv2.imread(f"{M}/kf/{fc['f'] if fc else names[fr[max(np.where(ident == k)[0], key=lambda i: box[i, 3] - box[i, 1])]]}"); K4 = 1
        x0, y0 = int(max(0, (cxy[0] - s / 2) * K4)), int(max(0, (cxy[1] - s / 2) * K4)); S = int(s * K4)
        crop = img[y0:y0 + S, x0:x0 + S]
        if crop.size: cv2.imwrite(f'{d}/face-{k}.jpg', cv2.resize(crop, (360, 360), interpolation=cv2.INTER_AREA if crop.shape[0] > 360 else cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 88])
        tracks.append({'track': k, 'face': f'face-{k}.jpg', 'guess': players[best[k]]['id'], 'confidence': round(conf[k], 3), 'ask': k in ask})
    upload = REQ.get('upload') or ''
    json.dump({'v': 1, 'state': 'names', 'upload': upload, 'players': [{'id': p['id'], 'name': p['name']} for p in players], 'tracks': tracks,
               'answer': {'method': 'POST', 'path': f'/u/{upload}/names', 'body': {'names': {str(k): '<player id>' for k in ask}}}}, open(f'{d}/names.json', 'w'), indent=1)
    print('WHO_ASK', ask)


if __name__ == '__main__':
    main()
