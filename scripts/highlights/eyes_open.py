"""Are the eyes of a face open? For the portraits of the opening (portrait_search.py), on faces of 60 to 250 pixels.

The known eye detector of OpenCV (Viola and Jones; "haarcascade_eye_tree_eyeglasses", made by Shameem Hameed; its licence is in eyes_open.json) finds an open eye at many
places and sizes near each other, and a closed or a lowered one nearly nowhere. So the count of its hits on the place of the two eyes says how open they are. The job's OpenCV has
neither the detector nor its file, so it runs here on numbers: eyes_open.json holds the same trees.
"""
import json, os
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__)); BASE = 20
APART = 70                    # the eyes are this many pixels apart in the picture that is searched
SIZES = [24 * 1.05 ** k for k in range(21)]          # the windows, in its pixels
REACH = 12                    # the middle of a window is this near to an eye
OPEN = (10, 60)               # hits of both eyes together: closed, surely open (40 pictures of four players: 0 to 25 closed or lowered, 57 to 374 open and to the camera)
_model = []


def model():
    """-> (corner indices and weights of each feature, the stages). A feature is up to 3 rectangles of 4 corners in a window of 21 x 21 sums, upright or turned by 45 degrees."""
    if not _model:
        D = json.load(open(f'{HERE}/eyes_open.json')); n = len(D['features']); at, wt, turned = np.zeros((n, 3, 4), np.int64), np.zeros((n, 3)), np.zeros(n, bool); q = BASE + 1
        for i, (t, *R) in enumerate(D['features']):
            turned[i] = bool(t)
            for j, (x, y, w, h, v) in enumerate(R): P = ((x, y), (x - h, y + h), (x + w, y + w), (x + w - h, y + w + h)) if t else ((x, y), (x + w, y), (x, y + h), (x + w, y + h)); at[i, j] = [b * q + a for a, b in P]; wt[i, j] = v
        _model.append((at, wt, turned, D['stages']))
    return _model[0]


def windows(gray, eyes):
    """Every window near an eye, at every size: -> (sums (n, 441), turned sums (n, 441), 1 / spread (n,)). gray: the levelled picture; eyes: [(x, y)]."""
    A, B, N = [], [], []; H, W = gray.shape; q = np.arange(BASE + 1)
    for s in SIZES:
        k = s / BASE; w, h = int(round(W / k)), int(round(H / k)); im = cv2.resize(gray, (w, h), interpolation=cv2.INTER_LINEAR); S, S2, T = (v.astype(np.float64) for v in cv2.integral3(im))
        for ex, ey in eyes:
            xs = [x for x in range(max(0, int((ex - REACH) / k - BASE / 2)), min(w - BASE, int((ex + REACH) / k - BASE / 2) + 1) + 1) if abs((x + BASE / 2) * k - ex) < REACH]; ys = [y for y in range(max(0, int((ey - REACH) / k - BASE / 2)), min(h - BASE, int((ey + REACH) / k - BASE / 2) + 1) + 1) if abs((y + BASE / 2) * k - ey) < REACH]
            for y in ys:
                for x in xs:
                    box = lambda M: M[y + BASE - 1, x + BASE - 1] - M[y + 1, x + BASE - 1] - M[y + BASE - 1, x + 1] + M[y + 1, x + 1]; v = (BASE - 2) ** 2 * box(S2) - box(S) ** 2
                    A.append(S[np.ix_(y + q, x + q)].ravel()); B.append(T[np.ix_(y + q, x + q)].ravel()); N.append(1 / np.sqrt(v) if v > 0 else 1.0)
    return (np.array(A), np.array(B), np.array(N)) if A else (np.zeros((0, 441)), np.zeros((0, 441)), np.zeros(0))


def hits(gray, eyes):
    """How many windows near the eyes pass every stage of the detector."""
    at, wt, turned, stages = model(); S, T, spread = windows(gray, eyes); ones = np.array([1, -1, -1, 1.0])
    for limit, trees in stages:
        if not len(S): break
        total = np.zeros(len(S)); val = {}

        def f(i):
            if i not in val: val[i] = ((T if turned[i] else S)[:, at[i].ravel()].reshape(-1, 3, 4) @ ones @ wt[i]) * spread
            return val[i]
        for nodes, leaves in trees:
            here = np.zeros(len(S), int); done = np.zeros(len(S), bool)          # a node says left or right: a number over 0 is the next node, 0 and less a leaf
            for k, (a, b, i, cut) in enumerate(nodes):
                m = (here == k) & ~done
                if not m.any(): continue
                go = np.where(f(i) < cut, a, b)[m]; here[m] = go; total[m] += np.where(go <= 0, np.array(leaves)[np.maximum(0, -go)], 0.0); done[m] = go <= 0
        keep = total >= limit; S, T, spread = S[keep], T[keep], spread[keep]
    return len(S)


def levelled(img, right, left):
    """The part of a picture (BGR) with the eyes: level, APART pixels from each other, with even contrast. -> (gray, the two places)"""
    (x0, y0), (x1, y1) = right, left; d = max(1.0, float(np.hypot(x1 - x0, y1 - y0))); M = cv2.getRotationMatrix2D((float(x0 + x1) / 2, float(y0 + y1) / 2), float(np.degrees(np.arctan2(y1 - y0, x1 - x0))), APART / d); M[:, 2] += [90 - (x0 + x1) / 2, 60 - (y0 + y1) / 2]
    g = cv2.warpAffine(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), M, (180, 130), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE); return cv2.createCLAHE(2.0, (4, 4)).apply(g), [(90 - APART / 2, 60.0), (90 + APART / 2, 60.0)]


def openness(img, right, left):
    """0 (closed, lowered, or not seen) to 1 (surely open). right, left: the places of the eyes in img, as YuNet gives them."""
    n = hits(*levelled(img, right, left)); return float(np.clip((n - OPEN[0]) / (OPEN[1] - OPEN[0]), 0, 1)), n
