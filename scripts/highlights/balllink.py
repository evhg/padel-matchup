"""Join the ball candidates of a clip into flights: smooth paths that only a thrown or hit ball makes.

usage: balllink.py <cand.npz> <out.npz>      (adds 'path' [frame: x, y, width or nan], 'flights' and 'flights_for_replay' to the candidates)
A flight ends where the ball changes its way suddenly: a racket, the floor, the glass. The place and the time where two
flights meet is a 'junction'. Clutter (arms, shoes, the next court) seldom makes six points in a row on one smooth curve.
'flights_for_replay': the same flights and, beside them, the long ways that are no parabola in the picture, such as a lob that comes towards
the camera. Such a way is cut in two (`halves`), and there two flights meet though the ball did not turn: 'cut' says at which end of a half, 'start' or
'end', and last_shot.py finds no shot there. Only a slow replay on the ball, without a name, reads them, its choice (fast_points.py) and its window
(render.py): a replay with a name reads 'flights', and so does the tall window, which takes each end of a flight for a sign of a hit.
"""
import sys, os, json, numpy as np
MAXSTEP, MINLEN = 230.0, 6
def fit(ts, ps, deg=2):
    ts = np.asarray(ts, float); ps = np.asarray(ps, float); d = min(deg, len(ts) - 1)
    return [np.polyfit(ts, ps[:, k], d) for k in (0, 1)]
def at(co, t): return np.array([np.polyval(co[0], t), np.polyval(co[1], t)])
def grow(C, seed, used):
    """seed: [(frame, index)] of three points. Extend both ways while the next point is where the curve says."""
    tr = list(seed)
    for direction in (1, -1):
        miss = 0
        while miss < 3:
            last = tr[-1] if direction == 1 else tr[0]
            f = last[0] + direction * (miss + 1)
            if f < 0 or f >= len(C): break
            tail = tr[-6:] if direction == 1 else tr[:6]
            ts = [p[0] for p in tail]; ps = [C[p[0], p[1], :2] for p in tail]
            co = fit(ts, ps, 2 if len(tail) >= 5 else 1); pred = at(co, f)
            v = np.linalg.norm(at(co, last[0]) - at(co, last[0] - direction)); tol = 4.0 + 0.16 * v + 2.0 * miss
            best = None
            for k in range(C.shape[1]):
                c = C[f, k]
                if not np.isfinite(c[0]): break
                if (f, k) in used: continue
                d = np.linalg.norm(c[:2] - pred)
                if d <= tol and (best is None or d < best[0]): best = (d, k)
            if best is None: miss += 1; continue
            if direction == 1: tr.append((f, best[1]))
            else: tr.insert(0, (f, best[1]))
            miss = 0
    return tr
def quality(C, tr):
    ts = np.array([p[0] for p in tr], float); ps = np.array([C[p[0], p[1], :2] for p in tr]); pk = np.array([C[p[0], p[1], 2] for p in tr])
    travel = np.linalg.norm(ps[-1] - ps[0]); span = ts[-1] - ts[0] + 1
    res = 0.0
    if len(tr) >= 4:
        co = fit(ts, ps, 2); res = float(np.sqrt(np.mean([np.sum((at(co, t) - p) ** 2) for t, p in zip(ts, ps)])))
    return {'n': len(tr), 'travel': float(travel), 'res': res, 'peak': float(np.median(pk)), 'fill': len(tr) / span, 'body': float(np.mean([C[p[0], p[1], 7] for p in tr]))}
BODY = 0.55      # more of a path than this on a player: an arm or a leg, unless it goes far and fast. last_shot.py leaves such a flight out (its BODY)
def ball_like(q):
    """Every test of a path but the one of its smoothness."""
    if q['n'] < MINLEN or q['travel'] < 22 or q['fill'] < 0.6: return False
    # an arm or a leg also moves on a smooth curve, but inside the moving body and not far
    return os.environ.get('NOBODY') == '1' or q['body'] <= BODY or (q['travel'] >= 110 and q['travel'] / q['n'] >= 9)
def smooth(q): return q['res'] <= 3.5 + 0.02 * q['travel']
def halves(C, tr):
    """A path cut in two where two parabolas, one for each half, leave the least over: a rule of the path alone, that does not ask which
    cut would pass. A half has MINLEN places or more, so a path of less than two times that is not cut: -> [] then, else the two halves."""
    over = lambda h: quality(C, h)['res'] ** 2 * len(h)
    cuts = [(over(tr[:i]) + over(tr[i:]), i) for i in range(MINLEN, len(tr) - MINLEN + 1)]
    return [tr[:min(cuts)[1]], tr[min(cuts)[1]:]] if cuts else []
def link(C):
    """-> (the flights, the ways beside them that are for a replay only), each as [(places, numbers), ...]."""
    n, K = C.shape[:2]; seeds = []
    for i in range(n - 2):
        A = [(k, C[i, k]) for k in range(K) if np.isfinite(C[i, k, 0])]; B = [(k, C[i + 1, k]) for k in range(K) if np.isfinite(C[i + 1, k, 0])]
        D = [(k, C[i + 2, k]) for k in range(K) if np.isfinite(C[i + 2, k, 0])]
        for ka, a in A:
            for kb, b in B:
                v = b[:2] - a[:2]; s = np.linalg.norm(v)
                if s < 1.5 or s > MAXSTEP: continue
                pred = b[:2] + v
                for kd, d in D:
                    e = np.linalg.norm(d[:2] - pred)
                    if e <= 3.0 + 0.14 * s: seeds.append((e / (3.0 + 0.14 * s) - 0.002 * (a[2] + b[2] + d[2]), [(i, ka), (i + 1, kb), (i + 2, kd)]))
    seeds.sort(key=lambda s: s[0])
    used = set(); flights = []; more = []; rough = []
    for _, sd in seeds:
        if any(p in used for p in sd): continue
        tr = grow(C, sd, used); q = quality(C, tr)
        if not ball_like(q): continue
        if smooth(q): used.update(tr); flights.append((tr, q))
        else: rough.append(sd)
    # The paths that failed for their smoothness alone, after all others: they take only places that are still free, so no flight is lost by
    # it, and they are kept apart: a replay on the ball reads them, nothing else does. Each half goes through the same tests. A half that fails is
    # not cut again: no path starts at a place of one that was cut (`tried`), and of one that grows into such places no half is kept that is mostly those.
    tried = set()
    for sd in rough:
        if any(p in used or p in tried for p in sd): continue
        tr = grow(C, sd, used); q = quality(C, tr)
        if not ball_like(q): continue
        good = [(tr, q)]
        if not smooth(q):
            two = [(h, {**quality(C, h), 'cut': end}) for h, end in zip(halves(C, tr), ('end', 'start')) if 2 * sum(p in tried for p in h) <= len(h)]
            good = [(h, z) for h, z in two if ball_like(z) and smooth(z)]; tried.update(tr)
        # both halves are good and the ball flies on: no cut in the air, where nothing happens. It stays where the ball comes back (a lob from below),
        # and where a half lies on a player: in the mean of the whole nobody would see that
        if len(good) == 2 and q['travel'] >= max(z['travel'] for _, z in good) and all(z['body'] <= BODY for _, z in good): good = [(tr, q)]
        for h, z in good: used.update(h); more.append((h, z))
    return flights, more
def one_ball(C, fl):
    """The flights as the file has them, in the order of their start, and the place of the ball in each picture: where two flights claim the same one, the better one keeps it."""
    fl = sorted(fl, key=lambda f: f[0][0][0]); out = []
    path = np.full((len(C), 3), np.nan, np.float32); owner = np.full(len(C), -1)
    order = sorted(range(len(fl)), key=lambda j: -(fl[j][1]['n'] * fl[j][1]['peak']))
    for j in order:
        tr, q = fl[j]
        for f, k in tr:
            if owner[f] < 0: owner[f] = j; path[f] = [C[f, k, 0], C[f, k, 1], C[f, k, 5]]
    for j, (tr, q) in enumerate(fl):
        own = sum(1 for f, k in tr if owner[f] == j)
        out.append({'f0': int(tr[0][0]), 'f1': int(tr[-1][0]), 'pts': [[int(f), float(C[f, k, 0]), float(C[f, k, 1]), float(C[f, k, 5]), float(C[f, k, 2])] for f, k in tr], 'own': own, **q})
    return out, path
if __name__ == '__main__':
    z = np.load(sys.argv[1]); C = z['cand']; flights, more = link(C); out, path = one_ball(C, flights); replay, _ = one_ball(C, flights + more)
    np.savez_compressed(sys.argv[2], cand=C, t0=z['t0'], fps=z['fps'], path=path, flights=json.dumps(out), flights_for_replay=json.dumps(replay))
    print('flights', len(out), 'frames with the ball', int(np.isfinite(path[:, 0]).sum()), 'of', len(C), 'flights for a replay', len(replay))
    for o in out: print(f"  {o['f0']:4d}-{o['f1']:4d} n {o['n']:3d} travel {o['travel']:6.0f} res {o['res']:.1f} peak {o['peak']:.0f} body {o['body']:.2f} own {o['own']}")
