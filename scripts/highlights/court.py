"""Where a detected person stands, for a camera on the back glass of a padel court (1920x1080 picture).

The numbers below were measured on the frames of the first match (a phone at 1x, low on the glass): the
net's foot at y 570, the net posts at x 510 and x 1404, the far glass on the floor at y 500. The far half
of the court is a trapezoid behind the net; the near half opens towards the camera. A person whose feet
are outside both is not a player (next court, bar, benches).

Another camera place has other numbers. Put them in match/court.json of the work folder (HL_HOME, or the
folder the pipeline runs in); a key that is not there keeps its value from this file.

court_find.py finds these numbers for each film from its frames (the net, the white lines, the side walls; README
"The court finder").

The exact court of the film ("accuracy": "exact", measured for pictures of 1920x1080) gives more, and only then:
- the numbers of each time: `at(t)`, t = the time in the clips' file (proxy.mp4). The phone turns a little during a film,
  and a knock moves the picture. At a time without a camera the numbers of the file are used, and nothing is exact there;
- the floor place of a pair of feet in metres (`At.place`), so a box can be proven to stand on the court (`At.proven`);
- detector tiles that reach the lower edge of the picture (`to_the_edge`). The tiles in court.json start at the net and are
  640 px high; on IMG_7705 they end at y 949, and the boxes of the near players stopped there and not at their feet.
Without an exact court everything is as it was.
"""
import os
import court_file
from court_file import cut_off, FEET_CUT      # which picture edge cuts a box, and the edges past which a person can leave the picture

C = dict(
    NET_FOOT_Y=570,
    FAR_TOP_Y=500,           # the far back glass meets the floor
    FAR_L0=735, FAR_R0=1180,     # far corners at FAR_TOP_Y
    POST_L=510, POST_R=1404,     # net posts at NET_FOOT_Y
    SIDE_SLOPE=0.27,         # the near side walls drop this much in y per pixel of x from the posts outwards
    WALL_OUT_Y=705,          # the near side walls leave the picture at about this y
    FAR_H0=75, FAR_H1=150,   # a standing player's height in pixels at the far glass, and at the net
)
W0, H0 = 1920, 1080          # the pictures that the detector and the tracker read
FEET_PX = 5                  # px of these pictures: how far the lower edge of a box can lie from the feet. The detector and the pose put it 4 to 5 px apart on a far player
TILES = None                 # the detector's tiles for this camera place ("TILES" in court.json: [[x, y, w, h], ...])


def is_exact(doc):
    """Whether court.json is the camera measured on this film, for pictures of the size that the tracker reads."""
    c = doc.get('camera') if isinstance(doc, dict) else None
    return bool(c) and court_file.accuracy(doc) == court_file.EXACT and list(c.get('size') or []) == [W0, H0]


def to_the_edge(tiles, W=W0, H=H0):
    """The tiles, with those that reach furthest down (the sides of the near half) made high enough to reach the lower edge of
    the picture, and as wide as they are high: the detector shrinks a tile to 640x640, so the width costs nothing. A tile that ends
    above the edge drops each box that its lower edge cuts and keeps one that stops just over it: feet at a place where no feet are."""
    low = max(y + h for _, y, _, h in tiles)
    out = []
    for x, y, w, h in tiles:
        if y + h == low < H:
            h = H - y; k = min(W, max(w, h)); x = W - k if x + w >= W else x; w = min(k, W - x)
        out.append((x, y, w, h))
    return out


_f = os.path.join(os.environ.get('HL_HOME') or '.', 'match', 'court.json')
_doc = None                  # the exact court of this film, or None
if os.path.exists(_f):
    _j = court_file.load_court(_f); C.update({k: v for k, v in _j.items() if k in C}); TILES = [tuple(t) for t in _j['TILES']] if _j.get('TILES') else None
    if is_exact(_j): _doc = _j; TILES = TILES and to_the_edge(TILES)
EXACT = _doc is not None      # this film has the exact court
NET_FOOT_Y, FAR_TOP_Y, FAR_L0, FAR_R0 = C['NET_FOOT_Y'], C['FAR_TOP_Y'], C['FAR_L0'], C['FAR_R0']
POST_L, POST_R, SIDE_SLOPE, WALL_OUT_Y, FAR_H0, FAR_H1 = C['POST_L'], C['POST_R'], C['SIDE_SLOPE'], C['WALL_OUT_Y'], C['FAR_H0'], C['FAR_H1']


class At:
    """The court at one time: `f` its pixel numbers (as C), `cam` its camera (ball_3d.Camera3D), or None: not exact."""

    def __init__(self, f, cam=None):
        self.f, self.cam, self.exact = f, cam, cam is not None

    def place(self, b):
        """The floor place (x, y) in metres of the middle of the box's lower edge: x from the left wall, y from the near back glass. None
        without an exact camera."""
        p = self.cam.intersect_z((b[0] + b[2]) / 2, b[3]) if self.cam else None
        return p and p[:2]

    def proven(self, b):
        """Whether the feet of this box are inside the lines for certain: the place that it shows, and those with its lower edge FEET_PX higher
        and FEET_PX to each side. Higher only: a box reaches under the feet more than it ends over them, and a person just behind the far glass then
        reads as one just before it. On 12 clips 53% or more of the pictures of a far player's track are proven, and 7% or fewer of a spectator's. None
        without an exact camera: nobody can check it."""
        if not self.cam: return None
        at = [self.place(b)] + [self.place([b[0] + k, b[1], b[2] + k, b[3] - FEET_PX]) for k in (-FEET_PX, FEET_PX)]
        return all(p is not None and 0 <= p[0] <= 10 and 0 <= p[1] <= 20 for p in at)

    def zone(self, b):
        """b = [x0,y0,x1,y1,...] -> 'near', 'far' or None."""
        c = self.f; x0, y0, x1, y1 = b[:4]
        cx, h, fy = (x0 + x1) / 2, y1 - y0, y1
        if fy >= c['NET_FOOT_Y'] + 4 or h >= 175:
            # near half: inside the side walls, until they leave the picture
            if fy < c['WALL_OUT_Y']:
                left = c['POST_L'] - (fy - c['NET_FOOT_Y']) / c['SIDE_SLOPE']
                right = c['POST_R'] + (fy - c['NET_FOOT_Y']) / c['SIDE_SLOPE']
                if cx < left - 40 or cx > right + 40: return None
            return 'near' if h >= 120 else None
        if c['FAR_TOP_Y'] - 2 <= fy < c['NET_FOOT_Y'] + 4:
            k = (fy - c['FAR_TOP_Y']) / (c['NET_FOOT_Y'] - c['FAR_TOP_Y'])
            left = c['FAR_L0'] + (c['POST_L'] - c['FAR_L0']) * k
            right = c['FAR_R0'] + (c['POST_R'] - c['FAR_R0']) * k
            if cx < left - 30 or cx > right + 30: return None
            # a standing player's height follows the feet's place: about 75 px at the far glass, 150 at the net
            exp = c['FAR_H0'] + (c['FAR_H1'] - c['FAR_H0']) * k
            if h < 0.6 * exp or h > 1.7 * exp: return None
            return 'far'
        return None


ALWAYS = At(C)               # the numbers of the file, for a reader without a time
_seen, _film = {}, None


def film_time(t):
    """(clip, time in the film) of time t in the clips' file (stretches.json, film.json: court_file.film_clock). The time is None when it is not known."""
    global _film
    if _film is None:
        M = os.path.dirname(_f); p = os.path.join(M, 'stretches.json')
        _film = (court_file.film_clock(M), (court_file.read(p).get('stretches') or []) if os.path.exists(p) else [])
    clock, st = _film
    n = next((i for i, (a, b) in enumerate(st) if a <= t < b), max(0, len(st) - 1))
    try: return n, clock(f'c{n}', t)
    except court_file.NoCamera: return n, None


def at(t=None):
    """The court at time t of the clips' file. Without an exact court, or at a time without a camera: `ALWAYS`."""
    if _doc is None or t is None: return ALWAYS
    t = round(float(t), 1); n, ft = film_time(t)
    if (n, t) not in _seen:
        import ball_3d
        try:
            if ft is None: raise court_file.NoCamera(f'no film time for {t}')
            c = court_file.load_court(_doc, ft)
            _seen[n, t] = At({x: float(c[x]) for x in C}, ball_3d.camera_from_court_json({'camera': court_file.camera_at(_doc, ft)})[0])
        except court_file.NoCamera: _seen[n, t] = ALWAYS
    return _seen[n, t]


def zone(b, W=1920, H=1080, t=None):
    """b = [x0,y0,x1,y1,...] -> 'near', 'far' or None. t: the time in the clips' file, for the exact court of that time."""
    return at(t).zone(b)
