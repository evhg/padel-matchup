"""The guard of the names: does the body in a track look like the player whose name it carries, all along the track?

A name goes to a whole tracklet at once (track.py), from the sum of all its pictures. So a stretch in which the tracklet stands
on the partner, or a clip in which who.py swapped the two far players for some seconds, kept a wrong name. The guard looks at each
stretch by itself and takes the name away where the look says the partner. It never gives a name: no name is better than a wrong name.

The look is the shirt (the median colour of the torso, people.py), against the two people of the same end of the same clip:
- `scale` needs no names. For each two tracks it takes the median of the difference of their shirts, over the frames that show both. It asks
  nothing of a single frame: two equal shirts with noise give a median of nothing. Only who of the two is who comes from the near end, where
  the players are large. The two ends must agree on that direction, or there is no scale: the light at one end can turn it round.
- `looks` puts each picture on that scale: +1 is the player's own shirt, -1 the partner's, 0 the middle. Where the picture shows both
  partners, it is the difference of the two shirts in that same picture ("pair"): the two stand in the same light, so the haze of the
  net and the glass goes out of it. Where it shows one of them only, it is the shirt against the middle of the clip ("one"): weaker,
  because haze, a racket before the chest or the glass moves one colour, so it needs more to speak.
- `wrong` is a running median over 0.4 s to each side: one odd picture changes nothing.
- `unchecked` is for the far end. After the two far players came close to each other, after a hole in the track, and after the partner went out of
  sight, nobody knows whether the track is still on the same body. The name comes back at the first window of pairs that says so.
Partners in like shirts give no scale (`SEEN`): the guard is blind there, and also where the noise is as large as the difference. Then the far pair gets no names on the exact court
(track.py), and at the near end the votes of the near model (clothes and look, track.py) take the place of the shirt.

Measured on 6 clips of IMG_7788 and 6 of IMG_7705 (24 December 2026), on tracks whose every key picture was right by eye; the
numbers are in the README ("The guard of the names"). Tests: test_look_guard.py. Pure: numbers in, numbers out."""
import numpy as np

SEEN = 0.17        # how far apart two shirts must be (Lab, each axis 0 to 1). Pairs in a light and a dark shirt: 0.24 to 0.86; two in black: 0.06 to 0.14
MIN_PAIRS = 10     # frames that show both partners, at the least: a scale from fewer is a guess
SURE = 5           # the difference must be this many times its own error (the noise of the frames). 12 clips: 31 to 99 times for pairs that differ
AGREE = 0.9        # the cosine between the direction at this end and at the near end, at the least (26 degrees). 12 clips: 0.98 to 1.00 for pairs that differ, 0.80 to 0.83 for two in black
TINT = 0.03        # a difference in colour (without the lightness) at the near end that counts by itself: the light changes the lightness first
HALF = 12          # frames of the clip (0.4 s) to each side of a picture: with one picture in 4 frames, the median of 7
MIN_LOOKS = 3      # pictures in that window, at the least
PAIR_0 = 0.0       # a window of pairs under this looks like the partner. 6811 windows on right names: the lowest is +0.32, so swapped names give -0.32 or less
ONE_0 = -0.5       # a window of single looks must go this far. 610 windows on right names: the lowest is -0.47 (haze); 3 in 100 are under +0.5, so 3 in 100 wrong ones pass
CLOSE = 0.5        # two boxes with less than this many box widths between them are close: a body moves that far between two pictures of the detector
HOLE = 12          # frames without a sample: the longest that track.py carries a tracklet over
VOTE_1 = 3.9       # the near model's vote (difference of two logs) of a sure picture: votes are divided by it


def scale(tracks, delta):
    """The two shirts of one end of one clip, without names. tracks: [[(frame, shirt)]] of every track at that end; delta: the shirt of
    player a minus the shirt of player b at the near end. -> (mid, d, gap): the middle of the two shirts, the direction from b to a (length 1) and
    how far they are apart; or None: the shirts are too alike, too few frames show both, the noise is too large, or this end does not agree with the near
    end on the direction."""
    delta = np.asarray(delta, float); near = np.linalg.norm(delta)
    if near < SEEN: return None
    T = [{f: np.asarray(c, float) for f, c in tr} for tr in tracks]; n = {}
    for t in T:
        for f in t: n[f] = n.get(f, 0) + 1
    diffs, mids = [], []
    for i, x in enumerate(T):
        for y in T[i + 1:]:
            fs = [f for f in x if f in y and n[f] == 2]
            if len(fs) < MIN_LOOKS: continue
            v = np.array([x[f] - y[f] for f in fs]); diffs.append(v if np.median(v, 0) @ delta >= 0 else -v); mids += [(x[f] + y[f]) / 2 for f in fs]
    if len(mids) < MIN_PAIRS: return None
    v = np.concatenate(diffs); diff = np.median(v, 0); gap = np.linalg.norm(diff)
    if gap < SEEN: return None
    d = diff / gap; err = 1.25 * 1.4826 * np.median(np.abs(v - diff), 0) / np.sqrt(len(v))      # the error of a median, along each axis
    tint, was = diff[1:], delta[1:]
    if gap < SURE * np.linalg.norm(err) or d @ delta < AGREE * near: return None
    if np.linalg.norm(was) >= TINT and tint @ was < 0 and np.linalg.norm(tint) > SURE * np.linalg.norm(err[1:]): return None
    return np.median(mids, 0), d, gap


def looks(tracks, i, sc, is_a):
    """The looks of track i. tracks: [[(frame, shirt)]] of every track at that end, clear shirts only; is_a: track i has the name of player a.
    -> [(frame, look, whether it is a pair)]."""
    mid, d, gap = sc; by = {}
    for j, tr in enumerate(tracks):
        if j != i:
            for f, c in tr: by.setdefault(f, []).append(np.asarray(c, float))
    out, sign = [], 1 if is_a else -1
    for f, c in tracks[i]:
        c = np.asarray(c, float); o = by.get(f, [])
        v = (c - o[0]) @ d / gap if len(o) == 1 else (c - mid) @ d / (gap / 2)
        out.append((f, float(np.clip(v * sign, -1, 1)), len(o) == 1))
    return out


def wrong(L):
    """L: [(frame, look, pair)] of one track. -> [(first frame, last frame)] of the stretches that look like the partner. A window with
    enough pairs is judged by its pairs alone."""
    L = sorted(L); fs = np.array([x[0] for x in L]); vs = np.array([x[1] for x in L]); two = np.array([x[2] for x in L], bool)
    out, last = [], False
    for f in fs:
        m = np.abs(fs - f) <= HALF; p = m & two
        if p.sum() >= MIN_LOOKS: bad = np.median(vs[p]) < PAIR_0
        else: bad = m.sum() >= MIN_LOOKS and np.median(vs[m]) < ONE_0
        if bad and last: out[-1][1] = int(f)
        elif bad: out.append([int(f)] * 2)
        last = bad
    return [tuple(x) for x in out]


def check(tracks, names, a, b, delta, votes=None):
    """One end of one clip. tracks: [[(frame, shirt)]]; names: the name of each track (-1: none); a, b: the partners; delta: as `scale`;
    votes: [[(frame, vote for its own name minus vote for the partner)]], for an end without a scale. -> (whether the shirts can tell the partners
    apart, [[(first frame, last frame)] for each track])."""
    sc = scale(tracks, delta); out = []
    for i, k in enumerate(names):
        if k not in (a, b): L = []
        elif sc: L = looks(tracks, i, sc, k == a)
        else: L = [(f, float(np.clip(v / VOTE_1, -1, 1)), True) for f, v in votes[i]] if votes else []
        out.append(wrong(L))
    return sc is not None, out


def breaks(s, others):
    """The frames of a track after which nobody knows whether it is still on the same body: the last sample before a hole, the last one of each time
    in which another track is close, and the last one at which another track was in the picture. s: its samples [(frame, box, ...)]; others: those of
    the other people at that end."""
    at = {}
    for o in others:
        for x in o: at.setdefault(x[0], []).append(x[1])
    fs = [x[0] for x in s]; far_apart = lambda F: {a for a, b in zip(F, F[1:] + [np.inf]) if b - a > HOLE}
    near = [f for f, b, *_ in s if any(min(b[2], q[2]) - max(b[0], q[0]) > -CLOSE * (b[2] - b[0] + q[2] - q[0]) / 2 and min(b[3], q[3]) > max(b[1], q[1]) for q in at.get(f, []))]
    return sorted(far_apart(fs) | far_apart(near) | far_apart(sorted(at)))


def unchecked(L, s, others):
    """The samples (indexes of s) of a named far track that no window of pairs has checked since the last break (`breaks`), or since the
    start of the track. L: its looks; s, others: as `breaks`. A window counts only the pairs after the break."""
    out, cuts = [], [-1, *breaks(s, others), np.inf]
    for lo, hi in zip(cuts, cuts[1:]):
        P = [(f, v) for f, v, pair in sorted(L) if pair and lo < f <= hi]
        good = [f for f, _ in P if len(w := [v for g, v in P if abs(g - f) <= HALF]) >= MIN_LOOKS and np.median(w) >= PAIR_0]
        out += [i for i, x in enumerate(s) if lo < x[0] <= hi and x[0] < (good[0] if good else np.inf)]
    return out


def take_out(fs, stretch, seen):
    """Which samples `fs` (frames) of a track the wrong stretches cover, as a list of index lists, one for each stretch: all the samples
    after the last good look before the stretch and before the first good look after it. seen: the frames of the track's looks."""
    out = []
    for lo, hi in stretch:
        lo = max([f for f in seen if f < lo], default=-1); hi = min([f for f in seen if f > hi], default=10 ** 9)
        out.append([i for i, f in enumerate(fs) if lo < f < hi])
    return out


def goes_on(a, b, most=8):
    """Whether one tracklet goes on where the other ends, on the same body, so that both can have one name. a, b: their samples [(frame, box, ...)].
    They share `most` frames at the most, and their boxes overlap in each picture that both have (0.3: one of them can be half a body). On IMG_7705 c1 a box of half a
    body started a second tracklet 6 frames before the first one ended, and the first 4 s lost their name."""
    lap = min(a[-1][0], b[-1][0]) - max(a[0][0], b[0][0]); fa = {x[0]: x[1] for x in a}

    def iou(p, q):
        w, h = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1]); i = max(0.0, w) * max(0.0, h)
        return i / ((p[2] - p[0]) * (p[3] - p[1]) + (q[2] - q[0]) * (q[3] - q[1]) - i)
    both = [iou(fa[x[0]], x[1]) for x in b if x[0] in fa]
    return lap <= most and len(both) > 0 and min(both) >= 0.3
