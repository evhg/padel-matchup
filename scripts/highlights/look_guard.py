"""The guard of the names: does the body in a track look like the player whose name it carries, all along the track?

A name goes to a whole tracklet at once (track.py), from the sum of all its pictures. So a stretch in which the tracklet stands
on the partner, or a clip in which who.py swapped the two far players for some seconds, kept a wrong name. The guard looks at each
stretch by itself and takes the name away where the look says the partner. It never gives a name: no name is better than a wrong name.

The look is the shirt (the median colour of the torso, people.py), against the two people of the same end of the same clip:
- `scale` needs no names. In the frames that show both partners it takes the difference of their two shirts. Only the direction,
  who of the two is the lighter one, comes from the near end, where the players are large.
- `looks` puts each picture on that scale: +1 is the player's own shirt, -1 the partner's, 0 the middle. Where the picture shows both
  partners, it is the difference of the two shirts in that same picture ("pair"): the two stand in the same light, so the haze of the
  net and the glass goes out of it. Where it shows one of them only, it is the shirt against the middle of the clip ("one"): weaker,
  because haze, a racket before the chest or the glass moves one colour, so it needs more to speak.
- `wrong` is a running median over 0.4 s to each side: one odd picture changes nothing.
Partners in like shirts give no scale (`SEEN`): the guard is blind there. Then the far pair gets no names on the exact court
(track.py), and at the near end the votes of the near model (clothes and look, track.py) take the place of the shirt.

Measured on 6 clips of IMG_7788 and 6 of IMG_7705 (24 December 2026), on tracks whose every key picture was right by eye; the
numbers are in the README ("The guard of the names"). Tests: test_look_guard.py. Pure: numbers in, numbers out."""
import numpy as np

SEEN = 0.17        # how far apart two shirts must be (Lab, each axis 0 to 1). Pairs in a light and a dark shirt: 0.24 to 0.86; two in black: 0.06 to 0.12
MIN_PAIRS = 10     # frames that show both partners, at the least: a scale from fewer is a guess
HALF = 12          # frames of the clip (0.4 s) to each side of a picture: with one picture in 4 frames, the median of 7
MIN_LOOKS = 3      # pictures in that window, at the least
PAIR_0 = 0.0       # a window of pairs under this looks like the partner. 6811 windows on right names: the lowest is +0.32, so swapped names give -0.32 or less
ONE_0 = -0.5       # a window of single looks must go this far. 610 windows on right names: the lowest is -0.47 (haze); 3 in 100 are under +0.5, so 3 in 100 wrong ones pass
VOTE_1 = 3.9       # the near model's vote (difference of two logs) of a sure picture: votes are divided by it


def scale(seen, delta):
    """The two shirts of one end of one clip, without names. seen: [(frame, shirt)] of every person at that end; delta: the shirt of
    player a minus the shirt of player b at the near end. -> (mid, d, gap): the middle of the two shirts, the direction from b to a (length 1) and
    how far they are apart; or None: the shirts are too alike, or too few frames show both."""
    delta = np.asarray(delta, float)
    if np.linalg.norm(delta) < SEEN: return None
    by = {}
    for f, c in seen: by.setdefault(f, []).append(np.asarray(c, float))
    two = [v for v in by.values() if len(v) == 2]
    if len(two) < MIN_PAIRS: return None
    diff = np.median([(x - y) * (1 if (x - y) @ delta >= 0 else -1) for x, y in two], 0); gap = np.linalg.norm(diff)
    return (np.median([(x + y) / 2 for x, y in two], 0), diff / gap, gap) if gap >= SEEN else None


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
    sc = scale([x for tr in tracks for x in tr], delta); out = []
    for i, k in enumerate(names):
        if k not in (a, b): L = []
        elif sc: L = looks(tracks, i, sc, k == a)
        else: L = [(f, float(np.clip(v / VOTE_1, -1, 1)), True) for f, v in votes[i]] if votes else []
        out.append(wrong(L))
    return sc is not None, out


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
