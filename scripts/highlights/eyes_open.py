"""Are the eyes of a face open? For the portraits of the opening (portrait_search.py), on faces of 60 to 250 pixels.

The known eye detector of OpenCV (Viola and Jones; "haarcascade_eye_tree_eyeglasses", made by Shameem Hameed; its licence is in eyes_open.json) finds an open eye at many
places and sizes near each other, and a closed or a lowered one nearly nowhere. So the count of its hits on the place of the two eyes says how open they are. The job's OpenCV has
neither the detector nor its file, so it runs here on numbers: eyes_open.json holds the same trees.
"""
import json, os, threading
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__)); BASE = 20
APART = 70                    # the eyes are this many pixels apart in the picture that is searched
SIZES = [24 * 1.05 ** k for k in range(21)]          # the windows, in its pixels
REACH = 12                    # the middle of a window is this near to an eye
OPEN = (10, 60)               # hits of both eyes together: closed, surely open (40 pictures of four players: 0 to 25 closed or lowered, 57 to 374 open and to the camera)
_model, _trees = [], []
_once = threading.RLock()      # portrait_search.py looks at the eyes of some pictures at the same time: the first one makes the two lists, the others wait for it


def model():
    """-> (corner indices and weights of each feature, the stages). A feature is up to 3 rectangles of 4 corners in a window of 21 x 21 sums, upright or turned by 45 degrees."""
    with _once:
        if _model: return _model[0]
        D = json.load(open(f'{HERE}/eyes_open.json')); n = len(D['features']); at, wt, turned = np.zeros((n, 3, 4), np.int64), np.zeros((n, 3)), np.zeros(n, bool); q = BASE + 1
        for i, (t, *R) in enumerate(D['features']):
            turned[i] = bool(t)
            for j, (x, y, w, h, v) in enumerate(R): P = ((x, y), (x - h, y + h), (x + w, y + w), (x + w - h, y + w + h)) if t else ((x, y), (x + w, y), (x, y + h), (x + w, y + h)); at[i, j] = [b * q + a for a, b in P]; wt[i, j] = v
        _model.append((at, wt, turned, D['stages'])); return _model[0]


def trees():
    """model() for whole stages at once: for each stage its limit, then of its features the rows and the columns of the corners (n, 3, 4), the weights (n, 3) and which are turned (n,); then of the nodes of its trees (trees, 3)
    the next one when the number is under the cut, the one when it is not, the feature and the cut; then the leaves of the trees (trees, 4). A next one under 0 is a leaf: -1 is leaf 0."""
    with _once:
        if _trees: return _trees
        at, wt, turned, stages = model(); out = []
        for limit, T in stages:
            N = np.array([n for n, _ in T], float); ids, f = np.unique(N[..., 2].astype(int), return_inverse=True); go = N[..., :2].astype(int); go = np.where(go > 0, go, go - 1)
            out.append((limit, at[ids] // (BASE + 1), at[ids] % (BASE + 1), wt[ids], turned[ids], go[..., 0], go[..., 1], f.reshape(N.shape[:2]), N[..., 3], np.array([v for _, v in T], float)))
        _trees[:] = out; return _trees          # in one go: nobody ever sees a part of them


def windows(gray, eyes):
    """Every window near an eye, at every size: -> (the sums of all sizes in one row, the turned sums, where the first corner of each window is in them, how long a line is there, 1 / spread of the window). gray: the levelled picture; eyes: [(x, y)]."""
    A, B = [], []; at, line, spread = ([np.zeros(0, int)] for _ in range(3)); H, W = gray.shape; n = 0; d = BASE - 2
    for s in SIZES:
        k = s / BASE; w, h = int(round(W / k)), int(round(H / k)); S, S2, T = (v.astype(np.float64).ravel() for v in cv2.integral3(cv2.resize(gray, (w, h), interpolation=cv2.INTER_LINEAR)))
        for eye in eyes:
            xs, ys = (np.array([p for p in range(max(0, int((e - REACH) / k - BASE / 2)), min(m - BASE, int((e + REACH) / k - BASE / 2) + 1) + 1) if abs((p + BASE / 2) * k - e) < REACH], int) for e, m in zip(eye, (w, h)))
            o = (ys[:, None] * (w + 1) + xs).ravel(); i, j = o + w + 2, o + (BASE - 1) * (w + 1) + 1; v = [M[j + d] - M[i + d] - M[j] + M[i] for M in (S, S2)]; v = d ** 2 * v[1] - v[0] ** 2
            at.append(n + o); line.append(np.full(len(o), w + 1)); spread.append(1 / np.sqrt(np.where(v > 0, v, 1.0)))
        A.append(S); B.append(T); n += len(S)
    return tuple(map(np.concatenate, (A, B, at, line, spread)))


def hits(gray, eyes):
    """How many windows near the eyes pass every stage of the detector."""
    S, T, at, line, spread = windows(gray, eyes)
    for limit, y, x, wt, turned, under, over, f, cut, leaf in trees():
        if not len(at): break
        V = np.zeros((len(y), len(at))); here = np.zeros((len(f), len(at)), int); t = np.arange(len(f))[:, None]; w = np.arange(len(at))
        for M, m in ((S, ~turned), (T, turned)):
            a, b, c, d = np.moveaxis(M[y[m][..., None] * line + x[m][..., None] + at], 2, 0); V[m] = ((a - b - c + d) * wt[m][..., None]).sum(1) * spread
        for _ in range(f.shape[1]): n = np.maximum(here, 0); here = np.where(here < 0, here, np.where(V[f[t, n], w] < cut[t, n], under[t, n], over[t, n]))
        keep = leaf[t, -1 - here].sum(0) >= limit; at, line, spread = at[keep], line[keep], spread[keep]
    return len(at)


def levelled(img, right, left):
    """The part of a picture (BGR) with the eyes: level, APART pixels from each other, with even contrast. -> (gray, the two places)"""
    (x0, y0), (x1, y1) = right, left; d = max(1.0, float(np.hypot(x1 - x0, y1 - y0))); M = cv2.getRotationMatrix2D((float(x0 + x1) / 2, float(y0 + y1) / 2), float(np.degrees(np.arctan2(y1 - y0, x1 - x0))), APART / d); M[:, 2] += [90 - (x0 + x1) / 2, 60 - (y0 + y1) / 2]
    g = cv2.warpAffine(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), M, (180, 130), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE); return cv2.createCLAHE(2.0, (4, 4)).apply(g), [(90 - APART / 2, 60.0), (90 + APART / 2, 60.0)]


def openness(img, right, left):
    """0 (closed, lowered, or not seen) to 1 (surely open). right, left: the places of the eyes in img, as YuNet gives them."""
    n = hits(*levelled(img, right, left)); return float(np.clip((n - OPEN[0]) / (OPEN[1] - OPEN[0]), 0, 1)), n
