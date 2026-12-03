"""The far-end ball detector (scripts/highlights/ball_far.py) scored on the Mac's marked frames of match2 set 3
(test/ball/far-labels-match2.json on the store: 20 points, 1,034 frames, issue 374 step 13), with its trained check for
loose spots tested leave-points-out: the 20 points in 5 groups, each group scored by a model trained on the other 15.
Found = the detection within 15 px of the mark, at the nearest frame of clean4k (time = film - 3615).
usage: modal run ball_eval.py   (CPU only, about 5 minutes; no AI calls)

3 December 2026, contrast 25, p >= 0.7: fill 0 -> recall 80.3%, precision 94.1%; fill 3 -> recall 82.7%, precision 92.6%."""
import modal, os, json
app = modal.App('kicksmash-ball-learn'); vol = modal.Volume.from_name('kicksmash-matches')
HL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
img = (modal.Image.debian_slim(python_version='3.11').apt_install('ffmpeg').pip_install('numpy==2.1.3', 'scipy==1.14.1', 'scikit-learn==1.5.2')
       .add_local_file(f'{HL}/ball_far.py', '/root/hl/ball_far.py'))
T0 = 3615.0

@app.function(image=img, volumes={'/vol': vol}, cpu=8, memory=16384, timeout=1800, max_containers=20)
def collect(job):
    p, c = job
    import sys; sys.path.insert(0, '/root/hl'); import ball_far as B
    a, b = p['window']
    fr, times = B.read('/vol/test/pointend/set3-clean4k.mp4', a - T0 - 0.1, b - a + 0.2, B.FAR_CROP['match2'])
    strict = B.spots(fr)
    loose, feats = B.spots(fr, feats=True, **{**B.LOOSE, 'contrast': c})
    return {'point': p['point'], 'times': times, 'strict': strict, 'loose': loose, 'feats': feats}

@app.function(image=img, cpu=8, memory=16384, timeout=1800)
def evaluate(data, rows):
    import sys, numpy as np; sys.path.insert(0, '/root/hl'); import ball_far as B
    from sklearn.ensemble import HistGradientBoostingClassifier
    x0, y0 = 1024, 330
    inside = lambda bb: 1024 <= bb['x'] < 2816 and 330 <= bb['y'] < 970
    lab = {}                                               # (point, k) -> label row
    for r in rows:
        d = data[r['point']]; t = r['film_t'] - T0
        k = min(range(len(d['times'])), key=lambda i: abs(d['times'][i] - t)); lab[(r['point'], k)] = r
    def spot_label(pt, k, x, y):
        r = lab.get((pt, k))
        if r is None: return None
        bb = r['ball']
        if isinstance(bb, dict):
            dd = ((x + x0 - bb['x']) ** 2 + (y + y0 - bb['y']) ** 2) ** 0.5
            return 1 if dd <= 10 and r.get('moving') else 0 if dd > 30 else None
        return 0
    pts = sorted(data); groups = [pts[i::5] for i in range(5)]
    def score(pos_by_pt):
        hit = miss = det = 0
        for (pt, k), r in lab.items():
            pos = pos_by_pt.get(pt)
            if pos is None: continue
            d = pos[k]; det += d is not None; bb = r['ball']
            if isinstance(bb, dict) and r.get('moving') and inside(bb):
                if d and ((d[0] + x0 - bb['x']) ** 2 + (d[1] + y0 - bb['y']) ** 2) ** 0.5 <= 15: hit += 1
                else: miss += 1
        return hit, miss, det
    out = {}
    for thr, gap in ((0.7, 0), (0.7, 3)):
        tot = [0, 0, 0]
        for g in groups:
            train = [p for p in pts if p not in g]
            X, y = [], []
            for pt in train:
                d = data[pt]
                for k, (cs, fs) in enumerate(zip(d['loose'], d['feats'])):
                    for c, f in zip(cs, fs):
                        l = spot_label(pt, k, c[0], c[1])
                        if l is not None: X.append(f); y.append(l)
            clf = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.08, class_weight='balanced').fit(np.array(X), np.array(y))
            pos_by_pt = {}
            for pt in g:
                d = data[pt]; seeds = [list(cs) for cs in d['strict']]
                if thr is not None:
                    for k, (cs, fs) in enumerate(zip(d['loose'], d['feats'])):
                        if fs:
                            pr = clf.predict_proba(np.array(fs))[:, 1]
                            for c, q in zip(cs, pr):
                                if q >= thr and all(((c[0] - s[0]) ** 2 + (c[1] - s[1]) ** 2) > 25 for s in seeds[k]): seeds[k].append(c)
                tr = B.extend(B.link(seeds), d['loose'])
                if gap: tr = B.fill(tr, gap)
                pos_by_pt[pt] = B.ball_per_frame(len(d['times']), tr)
            h, m, dt = score(pos_by_pt); tot[0] += h; tot[1] += m; tot[2] += dt
        name = f'p >= {thr}, fill up to {gap} frames'
        out[name] = {'recall': round(tot[0] / (tot[0] + tot[1]), 3), 'precision': round(tot[0] / max(1, tot[2]), 3), 'found': tot[0]}
    return out

@app.function(image=img, volumes={'/vol': vol}, timeout=120)
def labels():
    return json.load(open('/vol/test/ball/far-labels-match2.json'))


@app.local_entrypoint()
def main():
    L = labels.remote()
    for c in (25,):
        data = {d['point']: d for d in collect.map([(p, c) for p in L['points']])}
        for k, v in evaluate.remote(data, L['rows']).items(): print('contrast', c, k, v)
