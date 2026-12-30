"""The readers of the game score: from the places of the four players at a serve to who serves. No model that learned a player, no name and no typed score: only rules of the game.

What each reader says at a serve, and when it is sure (what is not sure is None, never a guess):
  end    which half serves. The pair that serves has one player at the net and one at the back; the pair that receives has both at the back.
  side   from which side the server serves, as the server sees it. The player at the back of that pair is the server.

The pictures and the bodies are those that point_finder.py reads anyway, about one a second: `form` looks at the 4 s around a serve. The film is not read again.
`form` needs the standard library only; `colours`, what the clothes of a body look like, needs numpy and OpenCV."""
from bisect import bisect_left
from statistics import median

NET, MIDDLE = 10.0, 5.0        # m: the court is 20 m long and 10 m wide
AT_NET = (0.8, 5.3)            # m from the net: the partner of the server stands here. A receiver waits behind the service line, at 7 m
AROUND = (-3.0, 1.0)           # s around the serve: all four stand at their places for some seconds before it, and the server is still at the back just after it
VOTES, SHARE = 2, 0.3          # an end is sure when at least so many pictures say it more than say the other end, and so large a share of all of them
CENTRE = 0.3                   # m: a server this close to the centre line can be at either side of it: no answer


def formation(bodies):
    """One picture. bodies: [(x, y, height, cut off, score, width, feet hidden)] (point_finder.bodies_on_court)
    -> (those at the net and those at the back of the near half, the same of the far half), the best two of each half."""
    out = []
    for far in (False, True):
        P = sorted((p for p in bodies if (p[1] > NET) == far and -.2 <= p[0] <= 10.2), key=lambda p: -p[4] + (0.5 if p[1] > 19.6 else 0))[:2]      # at the far glass: often somebody behind it
        up = [p for p in P if AT_NET[0] <= abs(p[1] - NET) <= AT_NET[1] and not (p[6] if far else p[3] and NET - p[1] > 5)]      # a far body whose feet the net hides has a rough depth: it proves nothing
        out += [up, [p for p in P if p not in up]]
    return out


def who_serves(bodies):
    """One picture: 1 when the near half stands as a pair that serves, -1 for the far half, 0 when neither does or both do."""
    near, _, far, _ = formation(bodies); return 1 if len(near) == 1 and not far else -1 if len(far) == 1 and not near else 0


def form(T, S, t):
    """How the players stand around the serve at film time t. T: the times of the pictures, in order; S: the bodies of each, or None
    -> dict(end 'near' | 'far' | None, side 'right' | 'left' | None (as the server sees it), x: metres from the left wall of the picture, votes, of: the pictures)."""
    P = [S[i] for i in range(bisect_left(T, t + AROUND[0]), bisect_left(T, t + AROUND[1])) if S[i] is not None]; V = [who_serves(p) for p in P]; k = sum(V)
    if abs(k) < VOTES or abs(k) < SHARE * len(V): return dict(end=None, side=None, x=None, votes=k, of=len(V))
    near = k > 0; back = [formation(p)[1 if near else 3] for p, v in zip(P, V) if v == (1 if near else -1)]; X = [b[0][0] for b in back if b]; x = float(median(X)) if X else None
    return dict(end='near' if near else 'far', side=None if x is None or abs(x - MIDDLE) < CENTRE else 'right' if (x > MIDDLE) == near else 'left', x=x, votes=k, of=len(V))


# ---------------------------------------------------------------- the colours of a body

PARTS = ((0.0, 0.12), (0.2, 0.42), (0.5, 0.64), (0.7, 0.85))      # hair, shirt, shorts, legs: from the top of the body to its feet
NONE = -1                      # the colour of a part that is too small to have one


def colours(img, boxes):
    """The usual colour (the median, in Lab, 0 to 255) of the four PARTS of each body: 12 whole numbers a body, NONE where a part is under 2 pixels."""
    import cv2, numpy as np
    H, W = img.shape[:2]; out = []
    for b in boxes:
        x0, y0, x1, y1 = map(float, b[:4]); w, h = x1 - x0, y1 - y0; row = []; u, v = int(round(max(0, x0 + .3 * w))), int(round(min(W, x1 - .3 * w)))
        for p, q in PARTS:
            i, j = int(round(max(0, y0 + p * h))), int(round(min(H, y0 + q * h)))
            row += [NONE] * 3 if v - u < 2 or j - i < 2 else [int(c) for c in np.median(cv2.cvtColor(img[i:j, u:v], cv2.COLOR_BGR2LAB).reshape(-1, 3), 0)]
        out.append(row)
    return out
