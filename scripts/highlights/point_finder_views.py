"""Shows a labelled film to other phones: what would the detector give if the phone stood higher, lower, tilted, or at the other glass? For teaching and testing point_finder.py.

world()   the bodies of a film in court metres, 2 in each half as far as they are known
phone()   the court file of a virtual phone
show()    the boxes that the detector would give there, in the pixels of that phone

What it cannot copy: a body that the real phone never saw (it is put behind the view, at the back), another match, other players, another pace, another sound, reflections, people
beside the court, a detector that is worse or better there (only a share of missed bodies), light, and the ball.
"""
import numpy as np
import point_finder as pf

HIDE = 0.7               # the share of the back bodies whose box ends at the tape of the net although the mesh shows some of the feet (counted on IMG_7826, by the width of the boxes)


def world(T, S, seed=0):
    """T: times, S: bodies_on_court of each picture (or None) -> [None or [(x, y, height ratio, width ratio, score)]]."""
    R = np.random.default_rng(seed); T = np.asarray(T, float); known = np.array([p is not None for p in S], bool); W = [None if p is None else [] for p in S]
    at = {(i, p[0], p[1]): p for i, P in enumerate(S) for p in P or []}
    for far in (True, False):
        X = pf.slots(T, S, far); F = pf.fill(T, X, known, far)
        for k in (0, 1):
            off = 0.0
            for i in np.flatnonzero(known & np.isfinite(F[:, k, 0])):
                x, y = map(float, F[i, k]); p = at.get((i, x, y)) if np.isfinite(X[i, k, 0]) else None; off = 0.8 * off + R.normal(0, .35)
                if p is None: W[i].append((x, float(np.clip(y if far else min(y, 2.2) - .7 + off, .4, 20)), 1.0, .42 if far else .5, .8))      # behind the view
                elif p[3] and not far: W[i].append((x, float(np.clip(y - .6 + off, .4, 9.9)), 1.0, .5, p[4]))      # the edge cuts it: the feet are nearer than the edge
                else: W[i].append((x, y, 1.0 if p[3] or p[6] else p[2], .5 if p[3] else p[5], p[4]))
    return W


def phone(high, down, x=5.0, yaw=0.0, f=832.0, far=False, k1=-.002):
    """high: m, down: degrees (minus: up), x: m from the left wall as this phone sees it, f: focal length for a picture 1920 px wide, far: at the other glass."""
    return dict(camera=dict(f=f, C=[10 - x if far else x, 19.95 if far else .05, high], ypr=[yaw + (180.0 if far else 0.0), down, 0.0], k1=k1, size=[1920, 1080]), accuracy='exact')


def phones(n, seed=0, high=(1.5, 3.0), down=(-5, 15), far=1 / 3):
    R = np.random.default_rng(seed)
    return [phone(R.uniform(*high), R.uniform(*down), R.uniform(4, 6), R.uniform(-4, 4), R.uniform(760, 930), bool(R.random() < far), R.uniform(-.01, .01)) for _ in range(n)]


def show(W, court, seed=0, miss=.03, size=(1280, 720)):
    """-> (floor, [None or [[x0, y0, x1, y1, score]]]) for the bodies W in court metres. miss: the share of the bodies that the detector does not find."""
    R = np.random.default_rng(seed); fl = pf.Floor(court, size); cam = fl.cam(0); w, h = size; cx, cy = fl.lens(cam); U = [(i, *b) for i, P in enumerate(W) for b in P or []]; out = [None if P is None else [] for P in W]
    if not U: return fl, out
    at = np.array([(10 - u[1], 20 - u[2]) if fl.flip else u[1:3] for u in U]); at[:, 1] = np.maximum(at[:, 1], .35); one = np.ones(len(U)); foot, ok = fl.pixel(cam, np.c_[at, 0 * one]); head, up = fl.pixel(cam, np.c_[at, pf.TALL * one])
    k = (pf.NET - cy) / np.maximum(at[:, 1] - cy, .1); tape = fl.pixel(cam, np.c_[cx + (at[:, 0] - cx) * k, pf.NET * one, pf.TAPE * one])[0][:, 1]; tall = foot[:, 1] - head[:, 1]; B = [[] for _ in W]
    for j, (i, _, _, r, wide, score) in enumerate(U):
        if not (ok[j] and up[j]) or tall[j] < 4 or R.random() < miss: continue
        y = at[j, 1]; top = foot[j, 1] - tall[j] * r; low = foot[j, 1] + R.normal(0, .8); m = (foot[j, 0] + head[j, 0]) / 2; b = max(4.0, wide * tall[j]) / 2
        if y > 14 and low > tape[j] and R.random() < HIDE * min(1, (y - 14) / 1.5): low = tape[j] + R.normal(1, 1.2)
        if low - top < 4: continue
        inside = max(0, min(m + b, w) - max(m - b, 0)) * max(0, min(low, h) - max(top, 0)) / (2 * b * (low - top))
        if inside < .15 or inside < .35 and R.random() < .5: continue
        B[i].append(([max(0.0, m - b), max(0.0, top), min(w, m + b), min(h, low), score], y))
    for i, q in enumerate(B):
        for b, y in q:           # a far body behind a near one is not found
            over = lambda c: max(0, min(b[2], c[2]) - max(b[0], c[0])) * max(0, min(b[3], c[3]) - max(b[1], c[1])) / max(1, (b[2] - b[0]) * (b[3] - b[1]))
            if max([over(c) for c, z in q if z < y - 1], default=0) < .6: out[i].append([float(v) for v in b])
    return fl, out
