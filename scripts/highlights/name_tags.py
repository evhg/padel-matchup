"""Where the name tags of a clip stand, for every picture, decided before the first one is drawn. Pure: no picture is read.

    plan(track, at, sizes, view, ...) -> [{player: (x, y, tip, alpha)} for each picture]

What the reel means to show: at the start of each clip, one tag over each player who has a sure name, near or far. The names are not decided here
(who.py, track.py). A tag is there only where all of this holds, and else that player has no tag in that picture:

  1. The tracker sees the head: two or more of its five head points are clear (HEAD), and the box is no loose box at a picture edge. The pose model puts the
     head of a player whose legs alone are in the picture somewhere too, with weak points: a tag hung over empty court for that reason.
  2. The whole head and the whole tag are in the picture of the film, as the reel shows it: on all four sides, also in the window of the tall reel and in
     the cut of a slow replay. The bands of the tall reel are no part of it.
  3. The player does not stand behind a nearer one: there the tag would read as the name of the nearer one.
  4. The tag lies on no other tag, on no face of another person (also one without a name), on no title, on no corner and on nothing else that is drawn over
     the film. Two tags side by side move apart, and the pointer of each stays over its own head. A tag never moves up: there it is over somebody else,
     or under the title.
  5. It shows for SHOW seconds or more in one piece. Else it is not there at all.

The place follows the head without a delay: it is the middle of the pictures before and after. It never goes over from one body to another: where the track
does that (`swap`), the tag ends.
"""
import re
import numpy as np

W, H = 1920, 1080                    # the picture that the boxes of a track belong to
HEAD, POINTS = 0.5, 2                # a head point is clear from this confidence on, and a head has this many of them
GAP, MOVE = 10, 0.35                 # between two clear heads: at most this many pictures, and this part of the player's height
FACE = (0.07, 0.17)                  # a face: its half width and its height from the top of the head, in heights of the player
FROM, FADE = 0.3, 0.2                # s: the first tag starts here; how long it comes and goes
SHOW = 1.0 + FADE                    # s: a tag shows for this long or not at all: one second from the middle of its coming to the middle of its going
AWAY = 0.5                           # s: a tag that went comes back only after this long: else it blinks
EDGE, ABOVE, APART, CLEAR = 8, 6, 8, 5       # px: from the side of the picture; over the head; between two tags; from a face
TIP = 22                             # px from the pointer to the side of its tag, at least
JUMP = 0.15                          # heights of the player from one picture to the next: no head moves faster. It is measured on the film and by the player, so it is the
#                                      same at any size of the picture, for near and far, for any name and in any window: 4.5 heights a second is about 8 m/s. In eight
#                                      clips (9,305 steps) 99.9% of the clear heads stayed under 0.09.
SIZE = 2.5                           # a box that is so many times larger or smaller in the next sample is another body (the largest honest step in those clips: 2.1)


def says(title, name):
    """Whether a line says a name already: it is the name, or it has it as whole words. "Al" is in "Al at the net" and not in "Rally"."""
    return bool(str(name or '').strip()) and re.search(rf'(?<!\w){re.escape(str(name).strip().casefold())}(?!\w)', str(title or '').casefold()) is not None


def people(track):
    """Every person of a track file: [(player, or None without a name; the person)]."""
    return [(int(k), p) for k, p in track.get('players', {}).items() if p.get('f')] + [(None, p) for p in track.get('unlabelled') or [] if p.get('f')]


def head_points(kp):
    """The head points of one sample, (x, y, how sure) each; none for a sample that has no pose, or one of another shape."""
    try: a = np.asarray(kp, float)
    except (TypeError, ValueError): return np.zeros((0, 3))
    return a[:5] if a.ndim == 2 and len(a) >= 5 and a.shape[1] == 3 else np.zeros((0, 3))


def clear_heads(p):
    """Which samples of a person show the head for certain, inside the picture. A track without pose points (an older one) shows none."""
    loose = set(p.get('zone_only') or []); poses = p.get('kp'); poses = list(poses) if isinstance(poses, (list, tuple, np.ndarray)) else []; out = []
    for i, (f, b) in enumerate(zip(p['f'], p['box'])):
        h = b[3] - b[1]; c = [q for q in head_points(poses[i] if i < len(poses) else None) if q[2] >= HEAD]
        out.append(len(c) >= POINTS and f not in loose and all(0 < q[0] < W and 0 < q[1] < H for q in c) and np.mean([q[1] for q in c]) < b[1] + 0.5 * h)
    return np.array(out, bool)


def between(f, v, at, far):
    """v (one row for each sample f) at the pictures `at`, on the line between two samples; NaN before the first, after the last and in a gap of more than `far`."""
    f, v = np.asarray(f, float), np.asarray(v, float); out = np.full((len(at), v.shape[1]), np.nan)
    if not len(f): return out
    j = np.searchsorted(f, at); hit = (j < len(f)) & (f[np.minimum(j, len(f) - 1)] == at); mid = (j > 0) & (j < len(f)) & ~hit; out[hit] = v[j[hit]]
    a, b = j[mid] - 1, j[mid]; w = ((at[mid] - f[a]) / (f[b] - f[a]))[:, None]; out[mid] = np.where((f[b] - f[a] <= far)[:, None], (1 - w) * v[a] + w * v[b], np.nan)
    return out


def runs(ok):
    """The stretches of True: [(first, last + 1)]."""
    d = np.diff(np.r_[0, np.asarray(ok, int), 0]); return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def calm(v, sigma=3.0, half=3):
    """A line without its shake: the middle one of 7 pictures, then a soft mean. The same before and after, so it is never late."""
    v = np.asarray(v, float); m = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(v, half, mode='edge'), 2 * half + 1), 1)
    r = int(3 * sigma); g = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2); return np.convolve(np.pad(m, r, mode='edge'), g / g.sum(), mode='valid')


def ahead(v, reach=12):
    """A push (0 or more) that is there in full when it is needed, and comes and goes slowly: never less than v."""
    m = np.lib.stride_tricks.sliding_window_view(np.pad(v, reach, mode='edge'), 2 * reach + 1).max(1)
    g = np.hanning(2 * reach + 3)[1:-1]; return np.convolve(np.pad(m, reach, mode='edge'), g / g.sum(), mode='valid')


def swap(p, q, dt):
    """Whether two clear heads (x, y, height of the player), dt pictures apart, are two bodies, or a pose that slipped: farther apart than a player gets in that
    time, by the smaller of the two heights, or of quite another size."""
    small, large = sorted((max(p[2], 1.0), max(q[2], 1.0))); return bool(np.hypot(q[0] - p[0], q[1] - p[1]) > min(MOVE, JUMP * dt) * small or large > SIZE * small)


def head_line(p, at, looks_wrong=()):
    """(x, top of the head, height of the player) at the pictures `at`, NaN where the head is not sure. looks_wrong: [(from, to)], stretches that the guard of the
    names took away because the person looked like the partner (track.py). No line goes over one, or over a `swap`: there is a picture without a place at least."""
    ok = clear_heads(p); f = np.asarray(p['f'], float)[ok]; v = np.array([[*q, b[3] - b[1]] for q, b, o in zip(p['head'], p['box'], ok) if o], float).reshape(-1, 3); out = between(f, v, at, GAP)
    for i in range(1, len(f)):
        if swap(v[i - 1], v[i], f[i] - f[i - 1]) or any(a <= f[i] and f[i - 1] <= b for a, b in looks_wrong):
            cut = (at > f[i - 1]) & (at < f[i]); out[cut if cut.any() else at == f[i]] = np.nan      # two samples side by side have no picture between them: the first one of the new body goes
    for a, b in runs(np.isfinite(out[:, 0])):
        for c in range(3): out[a:b, c] = calm(out[a:b, c])
    return out


def lap(p, q, room=0.0):
    """Whether two boxes (x0, y0, x1, y1) touch, with `room` between them. A box with NaN touches nothing."""
    return bool(p[0] < q[2] + room and q[0] < p[2] + room and p[1] < q[3] + room and q[1] < p[3] + room)


def same_body(a, b):
    """Whether two boxes are one person who is in the track twice (as `same_person` of track.py)."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]); i = max(0.0, w) * max(0.0, h)
    return bool(i > 0.5 * ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i))


def behind(b, x, y, q):
    """Whether a player (box b, head at x, y) stands behind a nearer one (box q)."""
    w, h = q[2] - q[0], q[3] - q[1]; return bool(b[3] - b[1] < 0.6 * h and q[0] - 0.5 * w < x < q[2] + 0.5 * w and q[1] - 0.15 * h < y < q[3])


def pieces(ok, fps, until, stop):
    """The stretches in which one tag shows, from where it can: [(first, last + 1)]. The tags go at `until`. A player without a tag up to then, who came just before, keeps
    a first one until it has been read (not after `stop`)."""
    show, end = int(np.ceil(SHOW * fps)), int(round(until * fps)); can = [(max(a, int(round(FROM * fps))), b) for a, b in runs(ok)]; can = [(a, b) for a, b in can if a < end]
    got = [(a, min(b, end)) for a, b in can if min(b, end) - a >= show] or [(a, a + show) for a, b in can if min(b, stop) - a >= show][:1]; keep = []
    for a, b in sorted(got, key=lambda r: r[0] - r[1]):      # the longest one first
        if all(a - d >= AWAY * fps or c - b >= AWAY * fps for c, d in keep): keep.append((a, b))
    return sorted(keep)


def apart(x, w, y, h, faces, blocks, left, right):
    """The left sides of the tags of one picture, moved aside as little as it takes, and never so far that a tag leaves its pointer: then it stays where it is, and `plan` takes
    one away. x: the pointers; w, h: the sizes; y: the tops. faces[i]: the boxes that tag i must not touch. left, right: the sides of the film on the reel."""
    lo, hi = np.maximum(left + EDGE, x - w + TIP), np.minimum(right - EDGE - w, x - TIP); p = np.clip(x - w / 2, lo, hi); order = np.argsort(x, kind='stable')
    for _ in range(12):
        was = p.copy()
        for n, i in enumerate(order):
            for j in order[n + 1:]:
                over = p[i] + w[i] + APART - p[j]
                if over > 0 and y[i] < y[j] + h[j] + 4 and y[j] < y[i] + h[i] + 4: p[i] -= over / 2; p[j] += over / 2
            for q, room in (*((q, CLEAR) for q in faces[i]), *((q, 0) for q in blocks)):
                if lap((p[i], y[i], p[i] + w[i], y[i] + h[i]), q, room): p[i] = min((v for v in (q[0] - room - w[i], q[2] + room) if lo[i] <= v <= hi[i]), key=lambda v: abs(v - x[i] + w[i] / 2), default=p[i])
        p = np.clip(p, lo, hi)
        if np.abs(p - was).max() < 0.05: break
    return p


def plan(track, at, sizes, view, room, until, fps, blocks=lambda q: [], stop=None):
    """The tags of a clip: a list with, for each of its pictures, {player: (left side, upper side, pointer from the left side, alpha 0..1)} in px of the reel.

    at: the picture of the track that each picture of the clip shows (a slow replay has two or more for one). sizes: {player: (width, height) of the tag, with its pointer}: only these get one, and
    only with a track of their own: a person without a player (None) never does. view(q, x, y): a point of the film -> its place on the reel in picture q. room(q): the box (x0, y0, x1, y1) in which the
    reel shows the film in picture q: the head and the tag are whole inside it. until: s, when the tags are gone. blocks(q): the boxes of everything else that stands over the film in picture q. stop: s,
    a tag that came late does not stay longer than this."""
    out = [{} for _ in at]
    if not sizes or not len(at): return out
    N = min(len(at), int(round((until + SHOW) * fps)) + 2); at = np.asarray(at, float)[:N]; every = people(track); P, B, L = {}, [], []
    guard = [(g['id'], g['from'], g['to']) for g in track.get('guard') or [] if g.get('why') == 'look']
    for k, p in every:
        B.append(between(p['f'], p['box'], at, 30)); L.append(between(p['f'], p['head'], at, 30))
        if k is not None and k in sizes: P[k] = (len(B) - 1, head_line(p, at, [(a, b) for i, a, b in guard if i == k]))
    X, Y, OK, F = {}, {}, {}, {}; closed, film = [list(blocks(q)) for q in range(N)], [room(q) for q in range(N)]
    for k, (me, line) in P.items():
        X[k], Y[k], OK[k], F[k] = np.full(N, np.nan), np.full(N, np.nan), np.isfinite(line[:, 0]), [[] for _ in range(N)]; tw, th = sizes[k]
        for q in np.where(OK[k])[0]:
            x, y, tall = line[q]; own = B[me][q]; (X[k][q], ty), (x0, _), (x1, y1) = view(q, x, y), view(q, x - FACE[0] * tall, y), view(q, x + FACE[0] * tall, y + FACE[1] * tall); Y[k][q] = ty - th - ABOVE
            left, top, right, bottom = film[q]
            if x0 < left or x1 > right or not left + EDGE + TIP <= X[k][q] <= right - EDGE - TIP or right - left < tw + 2 * EDGE or Y[k][q] < top or y1 > bottom: OK[k][q] = False; continue
            for j in range(len(B)):
                b, s = B[j][q], L[j][q]
                if j == me or not np.isfinite(b[0]) or same_body(own, b): continue
                if behind(own, x, y, b): OK[k][q] = False; break
                hj = b[3] - b[1]; F[k][q].append((*view(q, s[0] - FACE[0] * hj, s[1]), *view(q, s[0] + FACE[0] * hj, s[1] + FACE[1] * hj)))
    order = sorted(P, key=lambda k: -np.nanmedian(P[k][1][:, 2]) if np.isfinite(P[k][1][:, 2]).any() else 0)      # the nearer player keeps the tag when there is no room for two
    last = N if stop is None else int(stop * fps)
    while True:
        R = {k: pieces(OK[k], fps, until, last) for k in order}; on = {k: np.zeros(N, bool) for k in order}; A = {k: np.zeros(N) for k in order}
        for k in order:
            for a, b in R[k]: on[k][a:b] = True
        for q in range(N):
            ks = [k for k in order if on[k][q]]
            if not ks: continue
            w, h = np.array([sizes[k] for k in ks], float).T; x = np.array([X[k][q] for k in ks])
            for k, v in zip(ks, apart(x, w, np.array([Y[k][q] for k in ks]), h, [F[k][q] for k in ks], closed[q], *film[q][::2]) - (x - w / 2)): A[k][q] = v
        for k in order:
            for a, b in R[k]: A[k][a:b] = ahead(np.maximum(A[k][a:b], 0)) - ahead(np.maximum(-A[k][a:b], 0))
        bad = []; put = [{} for _ in range(N)]
        for q in range(N):
            for k in order:
                if not on[k][q]: continue
                tw, th = sizes[k]; x0, _, x1, _ = film[q]; left = min(max(X[k][q] - tw / 2 + A[k][q], x0 + EDGE), x1 - EDGE - tw); tip = X[k][q] - left; box = (left, Y[k][q], left + tw, Y[k][q] + th)
                if not TIP - 0.5 <= tip <= tw - TIP + 0.5 or any(lap(box, o, CLEAR - 1) for o in F[k][q]) or any(lap(box, o, -0.5) for o in closed[q]) or any(lap(box, (u, v, u + sizes[j][0], v + sizes[j][1]), 2) for j, (u, v, _, _) in put[q].items()): bad.append((k, q)); continue
                s = min((min(q - a, b - 1 - q) for a, b in R[k] if a <= q < b)) / fps; put[q][k] = (left, Y[k][q], tip, min(1.0, s / FADE))
        if not bad: break
        for k, q in bad: OK[k][q] = False      # each turn takes pictures away, so it ends
    out[:N] = put; return out
