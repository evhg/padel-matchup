"""The colours of a reel, measured on the film itself: a grade for each clip, and the orange veil of a low sun taken away.

The cut (film_clips.py) gives every film one fixed tone curve, TONE: the "house tone". It is a safe start and not the end: a dull hour
stays dull, and when the sun stands low before the camera, the lens lays an orange veil over a side of the picture. `measure` looks at
about one picture a second of each clip and writes what it found to <work>/look.json, with <work>/look/veil-NN.png where a clip has a
veil. render.py asks `find` for its clip and puts `filters` behind its read of the film: the wide reel, the tall reel and the replays
get the same colours. The files clean4k.mp4, proxy.mp4 and match/kf/ do not change, so every step that looks for the court, the ball,
the players and the end of a point sees the pictures it always saw.

What is sure and what is not: a clip whose measurement is not sure keeps the house tone, picture for picture as without this file, and
look.json says why. No number here belongs to a venue, a phone or an hour: the film is compared with itself.
"""
import atexit, hashlib, json, math, os, shutil, subprocess, tempfile
import numpy as np
from film_clips import TONE, in_graph, probe

WIDE = 480                # the pictures are measured at this width
MOST = 12                 # pictures of a clip that are measured, at most, spread over the clip
FEW = 4                   # a clip with fewer pictures than this is not measured
GRID = 33                 # points on each side of the colour table
MATRIX = np.array([[1, 0, 1.5748], [1, -0.187324, -0.468124], [1, 1.8556, 0]], np.float32)       # BT.709: Y, Cb, Cr -> R, G, B
LIGHT = np.array([0.2126, 0.7152, 0.0722], np.float32)


# ----- the house tone of TONE, and the way back to the picture before its last step

def last_step(trc):
    """(contrast, brightness, saturation) of the step "eq" at the end of TONE, or (1, 0, 1). The black below it is still in the file: the file
    keeps codes under 16, which a player shows as black. Pure."""
    eq = TONE.get(trc, '').rpartition('eq=')[2] if 'eq=' in TONE.get(trc, '') else ''
    v = dict(x.split('=') for x in eq.split(':') if x); return tuple(float(v.get(k, d)) for k, d in (('contrast', 1), ('brightness', 0), ('saturation', 1)))


def back(trc):
    """[(k, m) for the light, (k, m) for the colour]: the code before `last_step` is k * code + m. It is the sum of ffmpeg's eq (vf_eq.c) the other way: eq counts in whole
    numbers and drops the rest, so every colour comes out about one code too green, and a code of the file stands for its middle. Pure."""
    def way(x, y): c = int(x * 4096); return 4096 / c, (0.5 - ((int(100 * y + 100 + 1e-6) * 511) // 200 - 128 - c // 32)) * 4096 / c
    c, b, s = last_step(trc); return [(1.0, 0.0) if (x, y) == (1, 0) else way(x, y) for x, y in ((c, b), (s, 0))]


def plain(yuv, trc):
    """Pictures of the file (uint8 Y, Cb, Cr on the last axis) -> R, G, B from 0 to 1 as they were before `last_step`. Pure."""
    (k, m), (j, n) = back(trc); q = yuv.astype(np.float32); y = (k * q[..., 0] + m - 16) / 219; uv = (j * q[..., 1:] + n - 128) / 224
    return np.clip(np.concatenate([y[..., None], uv], -1) @ MATRIX.T, 0, 1)


def house(x, trc):
    """The way of `plain` forward again: R, G, B before `last_step` -> as the house tone shows them. Pure."""
    (k, m), (j, n) = back(trc); q = x @ np.linalg.inv(MATRIX).T; y = (219 * q[..., :1] + 16 - m) / k; uv = (224 * q[..., 1:] + 128 - n) / j
    return np.clip(np.concatenate([(y - 16) / 219, (uv - 128) / 224], -1) @ MATRIX.T, 0, 1).astype(np.float32)


def undo(trc):
    """The filters that do what `plain` does, on 16 bits. Pure."""
    f = lambda k, m: f"'clip(val*{k:.6f}+{256 * m:.2f},0,65535)'"; y, uv = back(trc); step = '' if (y, uv) == ((1, 0), (1, 0)) else f'lutyuv=y={f(*y)}:u={f(*uv)}:v={f(*uv)},'
    return f'format=yuv420p16le,{step}zscale=min=bt709:pin=bt709:tin=bt709:rin=tv:m=gbr:p=bt709:t=bt709:r=pc,format=gbrp16le'


# ----- the grade: a curve from the black, the middle and the white that were measured, and a little more colour

SKIN_MOST = 0.42          # the strongest colour that skin keeps in full: a low sun and lamps make it orange

def luma(x): return x @ LIGHT


def points(rgb):
    """Black, middle and white of pictures: the 0.5, 50 and 99 per cent points of their light. Pure."""
    return [round(float(v), 4) for v in np.percentile(luma(rgb.reshape(-1, 3)), [0.5, 50, 99])]


TOP = 0.99                # the most of red, green and blue: a little air for the encoder
HELD = 0.930              # and when the bright end is held back: under BURNT, with room for the sharpening of render.py


def curve(y, black, mid, white, soft=0.0, s=0.20, to=0.49, least=None):
    """Light -> light: the black to 0.02 and the white to 0.97 (a stretch of 1.4 times at most), the middle near `to`, and a soft S round it. soft (0 to 1) holds
    the bright end back: its top comes down to HELD (all the way from 0.25 on), and step by step its S goes away and turns round, so the light between the
    clouds and behind the glass gets more of the room. least: (k, m) of `back`, and the dark half (up to 0.45 of the light, less and less up to 0.75) is then nowhere darker than
    the house tone shows it: dark clothes near the camera keep their folds. Pure."""
    b = min(black, 0.10); w = max(white, b + 0.72); x = np.clip((y - b) / (w - b), 0, 1)
    g = np.clip(np.log(to) / np.log(np.clip((mid - b) / (w - b), 0.05, 0.95)), 0.80, 1.15); x = x ** g; top = 1 - (1 - (HELD - 0.012) / 0.976) * np.minimum(1, 4 * soft)
    o = 0.012 + 0.976 * np.where(x < to, to * (x / to) ** (1 + s), to + (top - to) * (1 - ((1 - x) / (1 - to)) ** (1 + s * (1 - 1.75 * soft))))
    return o if least is None else o + np.maximum(((219 * y + 16 - least[1]) / least[0] - 16) / 219 - o, 0) * np.clip((0.75 - y) / 0.3, 0, 1)


def hue_of(x): return np.degrees(np.arctan2(np.sqrt(3) * (x[..., 1] - x[..., 2]), 2 * x[..., 0] - x[..., 1] - x[..., 2]))


def in_range(y, c, TOP=TOP):
    """Light `y` (under TOP) with the colour `c` round it: a colour too strong for its light gets weaker, so no part is cut off and the hue stays. A bright
    yellow keeps its colour and gives some light: the ball under a lamp stays yellow. A pale warm sky gives a fifth of that light only, or a small dark ball before it is gone. Pure."""
    c = c * np.minimum(1, y / np.maximum(-c.min(-1, keepdims=True), 1e-5)); x = y + c
    weaker = y + c * np.minimum(1, (TOP - y) / np.maximum(c.max(-1, keepdims=True), 1e-5)); darker = x * np.minimum(1, TOP / np.maximum(x.max(-1, keepdims=True), 1e-5))
    real = 0.2 + 0.8 * np.clip(((x.max(-1) - x.min(-1)) / np.maximum(x.max(-1), 1e-4) - 0.15) / 0.2, 0, 1); return weaker + (darker - weaker) * (np.exp(-((hue_of(c) - 62) / 22) ** 4) * real)[..., None]


def ball_hue(hue, up=20):
    """How near a hue is to that of a ball: 1 in the middle, 0 outside. up: how far it reaches to the green. Pure."""
    off = hue - 65; return np.exp(-(off / np.where(off > 0, up, 14)) ** 4)


def yellow(x):
    """How much a colour is the yellow of a ball: 0 to 1. It reaches farther to the green, because a green court lights the ball. Pure."""
    top = x.max(-1); return ball_hue(hue_of(x)) * np.clip(((top - x.min(-1)) / np.maximum(top, 1e-4) - 0.42) / 0.12, 0, 1)


def grade(x, stats, soft=0.0, ball=0.0, more=1.30, least=None, pale=0.0):
    """R, G, B of the plain picture -> graded. Weak colours get more; skin gets almost nothing, and grass that is strong already gets less. soft: see `curve`.
    ball: more colour and light for the yellow of a ball, and a little less colour for pale green, a floor that it flies past. Pale yellow gets no less: a fast or a small ball is
    mixed with what is behind it and is pale too. pale: this much more colour for pale yellow, as the far light of `exposure.py` gives it. Pure."""
    y = luma(x); own = yellow(x); x = x * (np.minimum(curve(y, *stats, soft * (1 - own), least=least) / np.maximum(y, 1e-4), 1.6) * (1 + 0.25 * ball * own))[..., None]       # the hue stays; dark points are not lifted more than 1.6 times
    y = luma(x)[..., None]; top = x.max(-1); strong = (top - x.min(-1)) / np.maximum(top, 1e-4); hue = hue_of(x)
    skin = np.exp(-((hue - 28) / 22) ** 2); grass = np.exp(-((hue - 105) / 32) ** 2) * np.clip((strong - 0.35) / 0.3, 0, 1)
    k = 1 + (more - 1) * (1.35 - 0.9 * np.clip(strong, 0, 1)) * (1 - 0.85 * skin) * (1 - grass) - 0.10 * grass
    k = k * (1 + pale * ball_hue(hue, 27) * np.clip((strong - 0.08) / 0.08, 0, 1) * np.clip((top - 0.25) / 0.15, 0, 1))
    green = np.exp(-((hue - 100) / 22) ** 4) * (1 - np.clip((strong - 0.40) / 0.2, 0, 1)); k = k * (1 + ball * own) * (1 - 0.65 * min(ball, 0.2) * green); top = TOP + (HELD - TOP) * min(1, 4 * soft)
    return in_range(np.clip(y, 0, top), (x - y) * k[..., None], top)


def skin_guard(x, most=SKIN_MOST, to=25.0):
    """Skin stays skin: in its hues (0 to 40 degrees) a colour stronger than `most` comes back towards it, the hue goes half the way to `to`,
    and it gets a little lighter. A red or orange that is stronger than skin gets is cloth or a wall: from 0.56 on it is let go, and from 0.70 on it stays as it is. Pure."""
    y = luma(x)[..., None]; top = x.max(-1); d = np.maximum(top - x.min(-1), 1e-5); strong = d / np.maximum(top, 1e-4); hue = hue_of(x)
    w = np.exp(-((hue - 17) / 15) ** 4) * np.clip((strong - 0.30) / 0.15, 0, 1) * np.clip((top - 0.25) / 0.20, 0, 1) * (1 - np.clip((strong - 0.56) / 0.14, 0, 1))
    s = np.where(strong > most, most + (strong - most) * 0.35, strong); h = np.clip(hue + (to - hue) * 0.5, 0, 59.9); low = top * (1 - s)
    q = np.stack([top, low + (top - low) * h / 60, low], -1); q = q * np.minimum(0.55 + 0.45 * y / np.maximum(luma(q)[..., None], 1e-4), np.maximum(HELD / np.maximum(top, 1e-4), 1)[..., None])
    return np.clip(x + (q - x) * w[..., None], 0, 1)


def graded(x, look):
    """The plain picture -> the picture of the clip. look: "used" (black, middle, white), "soft" and "ball" of `grade`, "trc" for its dark end, "far" for its pale yellow (the far light itself: `far_lit`). Pure."""
    return skin_guard(grade(x, look['used'], look.get('soft', 0), look.get('ball', 0), least=back(look['trc'])[0] if look.get('trc') in TONE else None, pale=PALE * (1 - look.get('far', 1))))


def table(look):
    """The colour table [r][g][b] of a clip. Pure."""
    g = np.linspace(0, 1, GRID, dtype=np.float32); return graded(np.stack(np.meshgrid(g, g, g, indexing='ij'), -1), look)


def write_cube(t, path):
    rows = np.round(t.transpose(2, 1, 0, 3).reshape(-1, 3), 5).tolist()       # red changes fastest
    with open(path, 'w') as f: f.write(f'LUT_3D_SIZE {len(t)}\n' + ''.join('%.5f %.5f %.5f\n' % tuple(r) for r in rows))


# ----- the veil: an even warm light that a low sun lays over a side of the picture

STRENGTH = np.array([0.86, 0.72, 0.62], np.float32)       # of the red, the green and the blue of the veil that is taken away: the evening stays in the picture
LEAST = 0.45              # of red, at the strongest place: a weaker veil stays
VIEWS = 3                 # clips with the same view in a like light: with fewer nothing says what the dark things look like without a veil
SAME = 0.5                # how alike the edges of two such clips are (1: the same). One film from sun to dusk: 0.63 and more; dusk and lamps: under 0.48
LEFT = 0.45               # the share of the difference that a veil may leave unexplained: more is another light, not a veil

def soft(x, sigma):
    import cv2; return cv2.GaussianBlur(x, (0, 0), sigma, borderType=cv2.BORDER_REPLICATE)


def edges(m):
    """The fine lines of a picture, each place at its own strength: a veil or another light does not change them much. Pure."""
    y = luma(m); d = y - soft(y, 4); d = d / (np.sqrt(soft(d * d, 16)) + 0.01); return (d - d.mean()) / (d.std() + 1e-6)


def alike(a, b):
    """How alike the `edges` of two clips are, with the camera up to a step of the small picture off: a phone sinks a little on its stand. Pure."""
    return max(float((np.roll(a, (y, x), (0, 1)) * b).mean()) for y in (-1, 0, 1) for x in (-1, 0, 1))


def veil_of(k, M, E):
    """The veil on clip `k`: (V, '') with V the share of light it adds at each place, for red, green and blue; or (None, why there is none). A black beam
    is not black under a veil, so the dark things of the clip are compared with the same things in the clearest clips of the same view. M: the
    median picture of each clip (nobody stays in it), E: their `edges`. Pure."""
    near = [m for m, e in zip(M, E) if alike(E[k], e) > SAME]
    if len(near) < VIEWS: return None, f'{len(near)} clips with this view in a like light: too few to know a veil'
    ref = np.sort(np.stack(near), 0)[:max(1, len(near) // 3)].mean(0); m = M[k]; dark = ref.max(2); g = m.shape[1] / 480
    v = np.clip(1 - (1 - m) / np.maximum(1 - ref, 0.02), 0, 0.9); w = (np.clip((0.45 - dark) / 0.25, 0, 1) ** 1.5 * np.clip(dark * 50, 0, 1) + 1e-4)[..., None]
    V = soft(v * w, 26 * g) / soft(np.repeat(w, 3, 2), 26 * g)
    warm = np.clip((V[..., 0] - V[..., 2]) / np.maximum(V[..., 0], 1e-3) * 2.5, 0, 1) * np.clip((V[..., 0] - 0.04) / 0.10, 0, 1); V = soft(V * warm[..., None], 12 * g)
    most = float((V * STRENGTH)[..., 0].max())
    if most < LEAST: return None, f'no veil ({most:.2f} of red at the most, {LEAST} is the least)'
    there = w * (V[..., :1] > 0.5 * V[..., 0].max()); off = lambda x: float((np.abs(x - ref) * there).sum()); left = off(1 - (1 - m) / (1 - V)) / max(off(m), 1e-6)
    if left > LEFT: return None, f'not sure: a veil leaves {left:.0%} of the difference, so it is another light'
    return np.clip(V * STRENGTH, 0, 0.8), ''


def clear(x, V): return np.clip(1 - (1 - x) / (1 - V), 0, 1)


# ----- the far light: behind a dark court stands a bright sky, and the grade alone would leave the upper half of the picture brighter than `exposure.py` shows it today

NET = 560 / 1080          # where the net stands in the picture when no court is known, as in render.py

def far_mask(h, net=NET):
    """Where the far light lies on a picture of `h` lines: 1 on the upper part, 0 under the net, and a soft step between them. Pure."""
    import exposure; return exposure._vertical_mask(h, net)[..., 0]


def darker(x, far):
    """What the far light makes of plain light: `far` of the white, and of the middle a little less, so that clouds and the far court keep their depth. Pure."""
    return far * np.clip(x, 0, 1) ** (1 + BEND * (1 - far))


def far_lit(x, far, mask):
    """Plain pictures with the far light on them. mask: `far_mask`, or the part of it that belongs to the lines of x. Pure."""
    return x if far == 1 else x + (darker(x, far) - x) * mask[..., None].astype(np.float32)


def far_p90(P):
    """How bright the far half of pictures is, as `exposure.py` and the check at the end of a reel measure it: 90 of 100 points are under it (0 to 255)."""
    import exposure; return float(np.median([exposure.measure_frame_exposure(p)[0]['p90'] for p in np.round(P[..., ::-1] * 255).astype(np.uint8)]))


def far_half(x, look, far):
    """How bright the far half of the pictures is with the grade and a far light. x: the plain pictures; each third point of the upper part is enough for it. Pure."""
    h = x.shape[1]; x = x[:, ::3, ::3]; up = int(0.65 * x.shape[1]); o = graded(far_lit(x[:, :up], far, far_mask(h)[::3][:up]), dict(look, far=far))
    return far_p90(np.concatenate([o, np.zeros_like(x[:, up:])], 1))


def far_light(x, look, most):
    """The least far light with which the far half of the graded pictures is no brighter than `most`: 1 is none, FAR is the most that there is. It lies on the plain picture, before
    the colours: a sky that is made darker after them is grey."""
    if far_half(x, look, 1.0) <= most + 3: return 1.0          # nobody sees 3 of 255
    a, b = FAR, 1.0
    for _ in range(7): m = (a + b) / 2; a, b = (a, m) if far_half(x, look, m) > most else (m, b)
    return round(a, 3)


FAR = 0.5                 # the most that the far light takes: half
BEND = 1.0                # how much `darker` bends the light: 0.8 of the white goes with a gamma of 1.2, about what `exposure.py` has
PALE = 1.4                # with the far light a ball before the far half loses contrast: more colour for pale yellow gives it back, this much for each part of the light that is gone


# ----- never worse than the house tone: what burns out, what keeps its form, and the ball

BURNT = 244.5 / 255       # a red, green or blue from here on is burnt: the form is gone
MORE = 0.005              # the share of a tile that may burn more than it does today
FORM = 0.90               # of the form that the bright part has today, or of the most that this grade can give it: less, and the bright end comes down further
TILES = (9, 16)
BALLS = np.array([[0.88, 0.94, 0.08], [0.70, 0.74, 0.12], [0.90, 0.94, 0.45], [0.50, 0.53, 0.10]], np.float32)      # a ball near, with the light behind it, far away, in the shade

def today(x, trc, plan=None):
    """Plain pictures as render.py shows them without this file: the house tone, and the far light of exposure.py -> (R, G, B, its plan)."""
    import exposure
    p = np.round(house(x, trc)[..., ::-1] * 255).astype(np.uint8); plan = plan or exposure.plan_exposure_from_frames(list(p))
    return np.stack([exposure.apply_graduated_nd(z, plan) for z in p])[..., ::-1].astype(np.float32) / 255, plan


def lab(x):
    import cv2; return cv2.cvtColor(np.ascontiguousarray(x, np.float32).reshape(-1, x.shape[-2], 3), cv2.COLOR_RGB2LAB).reshape(x.shape)


def burnt(P):
    """The share of burnt pixels in each tile of pictures. Pure."""
    m = (P > BURNT).any(-1).mean(0); (a, b), (h, w) = TILES, m.shape; return m[:h // a * a, :w // b * b].reshape(a, h // a, b, w // b).mean((1, 3))


def form(P):
    """How much the colour changes from pixel to pixel. Pure."""
    l = lab(P); return np.linalg.norm(l[:, 1:, 1:] - l[:, :-1, 1:], axis=-1) + np.linalg.norm(l[:, 1:, 1:] - l[:, 1:, :-1], axis=-1)


def bright(X):
    """Where the bright even things are (clouds, what stands in the sun behind the glass), with no beam or net in them. Pure."""
    import cv2; k = np.ones((5, 5), np.uint8); return np.stack([cv2.erode((cv2.erode(luma(x), k) > 0.62).astype(np.uint8) * (soft(luma(x), 2) > 0.72), k)[1:, 1:] > 0 for x in X])


EYE = 0.98                # a ball this much as easy to see as today is as good as today: no more yellow is needed
FAINT = (0.35, 1.0)       # how much of a pixel is ball: a fast or a small one is mixed with what is behind it, a slow one near the camera is not
WEAK, EASY = 0.90, 40.0    # a ball is harder to see where it has under this share of the contrast of today; but a difference (Lab) over EASY is easy to see in any case
MANY = 0.08               # the share of the places where a ball may be harder to see. More: the grade is no good for the clip, and the house tone stays. One odd place decides nothing
SEEN = 100.0              # a colour difference (Lab) that no eye misses, that of black and white: the ball needs no more
HOLD = [0.0, 0.25, 0.5, 0.75, 1.0]
HELP = [0.0, 0.5, 0.6]       # the first is the grade alone, to compare. 0.5 is the least: a real blurred ball before a green floor needs it, and it costs no other thing its colour

def pull(q, V, look, one=True):
    """Holds the grade of a clip back until it is nowhere worse than what is shown today: no tile burns more, the bright part keeps its form, and a ball, sharp or blurred,
    is as easy to see before the tiles. q: the pictures of the clip, V: its veil or None -> (`look` with "soft" and "ball", what was measured: [today, the grade as it was, now]). one: False gives the row
    for `ball_for`, which then looks at all clips of the film. Pure."""
    q = q[np.unique(np.linspace(0, len(q) - 1, 4).round().astype(int))]; trc = look['trc']; seen = plain(q, trc); off = lambda x, V: x if V is None else clear(x, V); x = off(seen, V); old, plan = today(seen, trc)
    was, there = burnt(old), bright(x); there = there if there.mean() > 0.005 else None; shape = lambda o: float(np.median(form(o)[there])) if there is not None else 0.0
    most = far_p90(old); dim = lambda f: far_lit(x, f, far_mask(x.shape[1]))
    def light(v): f = far_light(x, dict(look, soft=v), most); o = graded(dim(f), dict(look, soft=v, far=f)); b = burnt(o); return float((b - was).max()), shape(o), float(b.max()), f
    f0 = shape(old); R = [(v, *light(v)) for v in HOLD]; fine = [r for r in R if r[1] <= MORE] or R[-1:]
    best = next(r for r in fine if r[2] >= FORM * min(f0, max(r[2] for r in fine))); L = dict(look, soft=best[0], far=best[4])
    # the ball: each tile is one colour, and a ball lies on it
    (a, b), (h, w) = TILES, x.shape[1:3]; m = np.median(seen, 0); T = np.stack([[np.median(m[h * i // a:h * (i + 1) // a, w * j // b:w * (j + 1) // b].reshape(-1, 3), 0) for j in range(b)] for i in range(a)])
    at = (slice(None), slice(h // a // 2, h // a * a, h // a), slice(w // b // 2, w // b * b, w // b)); v = None if V is None else V[at[1:]]
    C = [np.broadcast_to(c, T.shape) if v is None else 1 - (1 - c) * (1 - v) for c in BALLS]; put = np.stack([T] + [T + f * (c - T) for f in FAINT for c in C]).astype(np.float32)
    apart = lambda o: np.linalg.norm(o[1:] - o[:1], axis=-1); d0 = apart(lab(today(put.repeat(h // a, 1).repeat(w // b, 2), trc, plan)[0][at])); put = far_lit(off(put, v).astype(np.float32), best[4], far_mask(h)[at[1]])
    def eye(b): d = apart(lab(graded(put, dict(L, ball=b)))); return float(np.percentile(np.minimum(d, SEEN) / np.minimum(np.maximum(d0, 1), SEEN), 5)), float(((d < WEAK * d0) & (d < EASY)).mean())
    r3 = lambda *x: [round(float(z), 3) for z in x]; held = {'burnt': r3(was.max(), R[0][3], best[3]), 'burns more': r3(best[1])[0], 'form': r3(f0, R[0][2], best[2]), 'far half': r3(most, far_half(x, L, 1.0), far_half(x, L, best[4]))}
    row = L, held, [eye(b) for b in HELP]; return ball_for([row])[0] if one else row


def ball_for(rows):
    """One "ball" for all clips of a film, or the court changes its colour a little from clip to clip: the least that is enough for each of them. rows: (look, what was
    measured, at each step of HELP: the share of today's contrast that a ball has before the worst places (5 of 100), the share of the places where it is harder to see)
    -> [(look, what was measured)]. Pure."""
    def enough(S): fine = [(i, e) for i, (e, hard) in enumerate(S) if i and hard <= min(h for _, h in S[1:]) + 0.005]; return next(i for i, e in fine if e >= min(EYE, max(e for _, e in fine) - 0.005))
    i = max((enough(S) for *_, S in rows), default=1)
    return [(dict(L, ball=HELP[i]), dict(held, **{'ball': [1.0, round(S[0][0], 3), round(S[i][0], 3)], 'hard to see': round(S[i][1], 3)})) for L, held, S in rows]


# ----- the measurement of a film

def pictures(path, a, b, size):
    """The key pictures of [a, b) of a file (about one a second), small, as uint8 Y, Cb, Cr."""
    w, h = size
    o = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-skip_frame', 'nokey', '-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', path, '-an', '-vf', f'scale={w}:{h}:flags=area,format=yuv444p',
                        '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    q = np.frombuffer(o, np.uint8).reshape(-1, 3, h, w); return q[np.unique(np.linspace(0, len(q) - 1, min(len(q), MOST)).round().astype(int))].transpose(0, 2, 3, 1) if len(q) else q.reshape(0, h, w, 3)


def numbers(x, n, low=0.0, high=1.0):
    """Are these `n` numbers, each from `low` to `high`? Not a number, endless and a text are not. Pure."""
    return isinstance(x, (list, tuple)) and len(x) == n and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and low <= v <= high for v in x)


def unsure(stats, n):
    """Why the numbers of a clip are not good enough for a grade, or ''. Pure."""
    if not numbers(stats, 3) or not stats[0] <= stats[1] <= stats[2]: return f'the black, the middle and the white are {stats}'
    b, m, w = stats
    if n < FEW: return f'{n} pictures, {FEW} wanted'
    if w - b < 0.35: return f'the light goes from {b:.2f} to {w:.2f} only'
    if not 0.12 < m < 0.80: return f'the middle of the light is at {m:.2f}'
    return ''


def look(P, trc):
    """The look of a film: P has the pictures of each clip (`pictures`). -> ({"film", "clips"}, the veil of each clip or None). The black, the middle and the white
    are half those of the film (the middle one of its clips) and half those of the clip, both after the veil is gone: the clips stay one film. Pure."""
    M, bad = [], []
    for q in P: x = plain(q, trc); bad.append(unsure(points(x) if len(q) else [0, 0.5, 1], len(q))); M.append(None if bad[-1] else np.median(x, 0))
    at = [k for k, why in enumerate(bad) if not why]; E = [edges(M[k]) for k in at]; rows, V = [], [None] * len(P)      # a clip that is not sure is no measure for the others
    for k, q in enumerate(P):
        if bad[k]: rows.append({'grade': 'house', 'why': bad[k]}); continue
        V[k], haze = veil_of(at.index(k), [M[i] for i in at], E); x = plain(q, trc); s = points(clear(x, V[k]) if V[k] is not None else x)
        rows.append({'grade': 'own', 'measured': s, 'haze': haze or 'taken away', **({} if V[k] is None else {'veil': [round(float(v), 3) for v in V[k].reshape(-1, 3).max(0)]})})
    own = [r['measured'] for r in rows if r['grade'] == 'own']; film = np.median(own, 0) if own else None
    at = [k for k, r in enumerate(rows) if r['grade'] == 'own']; used = lambda r: [round(float(x), 4) for x in 0.5 * film + 0.5 * np.array(r['measured'])]
    for k, (got, held) in zip(at, ball_for([pull(P[k], V[k], {'trc': trc, 'used': used(rows[k])}, one=False) for k in at])):
        rows[k].update({x: got[x] for x in ('used', 'soft', 'ball', 'far')}, held=held)
    hazy = [k for k in at if V[k] is not None]; many = lambda K: float(np.mean([rows[k]['held']['hard to see'] for k in K]))      # clips with the haze of one sun are one thing: all of them or none, or the reel jumps from orange to blue
    for k, hard in [(k, many(hazy if k in hazy else [k])) for k in at]:
        more = rows[k]['held']['burns more']; why = f'the bright end would burn {more:.1%} more of a tile than today' if more > MORE else f"the ball would be harder to see before {hard:.0%} of the places{' of the hazy clips' if k in hazy else ''}" if hard > MANY else ''
        if why: r = rows[k]; rows[k] = {'grade': 'house', 'why': why, 'haze': r['haze'] if V[k] is None else 'stays: the clip keeps the house tone', 'tried': {x: r[x] for x in r if x not in ('grade', 'haze')}}; V[k] = None
    return {'film': None if film is None else [round(float(x), 4) for x in film], 'clips': rows}, V


def said(r):
    """What `pull` did to a clip, for the log. Pure."""
    b, f, e = (r['held'][k] for k in ('burnt', 'form', 'ball')); t = []
    if r['far'] < 1: a = r['held']['far half']; t.append(f"the far light is {r['far']:g} (the far half: today {a[0]:.0f}, with the grade alone {a[1]:.0f}, now {a[2]:.0f} of 255)")
    if r['soft']: t.append(f"the bright end is held back by {r['soft']:g} (burnt, the worst tile: today {b[0]:.1%}, the full grade {b[1]:.1%}, now {b[2]:.1%}; form of the bright part {f[0]}, {f[1]}, {f[2]})")
    if r['ball']: t.append(f"more yellow for the ball by {r['ball']:g}")
    if r['ball'] or e[2] < EYE: t.append(f"before the worst places the ball is {e[2]:.0%} as easy to see as today, {e[1]:.0%} with the grade alone; harder to see before {r['held']['hard to see']:.1%} of the places")
    return ', '.join(t) or 'nothing to hold back'


def measure(W, trc, clips=None):
    """Measures the clips of a work folder and writes W/look.json (and W/look/). It is called where clean4k.mp4 is made and nowhere else: a folder
    whose parts were drawn without a look then never gets one half way. It never stops a reel: with an error the house tone stays."""
    import cv2; d = f'{W}/look'; shutil.rmtree(d, ignore_errors=True)
    if os.path.exists(f'{W}/look.json'): os.remove(f'{W}/look.json')
    try:
        clips = clips or json.load(open(f'{W}/match/stretches.json'))['stretches']
        if trc not in TONE: print('colours: the film is not HDR, so its phone has made the colours: they stay', flush=True); return None
        i = probe(f'{W}/proxy.mp4'); size = (WIDE, max(2, round(WIDE * i['h'] / i['w'])))
        L, V = look([pictures(f'{W}/proxy.mp4', a, b, size) for a, b in clips], trc); L.update(trc=trc, size=list(size)); os.makedirs(d)
        for k, (r, c) in enumerate(zip(L['clips'], clips)):
            r['clip'] = c
            if V[k] is not None: r['png'] = f'veil-{k:02d}.png'; cv2.imwrite(f"{d}/{r['png']}", np.round((1 - V[k])[..., ::-1] * 65535).astype(np.uint16))
            print(f"colours of clip {k}: " + (f"its own grade {r['used']}, veil: {r['haze']}{' ' + str(r['veil']) if 'veil' in r else ''}; {said(r)}" if r['grade'] == 'own' else f"the house tone, not sure: {r['why']}"), flush=True)
        json.dump(L, open(f'{W}/look.json', 'w'), indent=1, allow_nan=False); return L
    except Exception as e: print(f'colours: not measured, the house tone stays: {e!r}'[:400], flush=True); return None


# ----- a large ball. The extra yellow is there so that a small ball far away can be seen. A ball near the lens is large and smeared, needs no help, and with it looks painted

ALL, NONE = 0.020, 0.050  # the size of a ball: the side of a square as large as it, as a share of the height of the picture. Up to ALL it keeps all of the extra colour (a ball beside a near player has
                          # 0.016), from NONE on it has none (more than nine times the area of that ball), and between them it goes down smoothly
LINES = 540               # the pictures are searched at this height
APART = 1 / 15            # s: a ball in flight is somewhere else after this time, also when it is smeared over the whole time of a picture; a yellow shirt still lies over itself
GOLD = (22, 105, 80)      # the least hue, strength and light (OpenCV) of the yellow of a graded ball: a paler one gets no extra colour from `grade`, so there is nothing to take away
MOVED = 40                # of 255: this much another colour is another thing

def less(side):
    """How much of the extra colour a ball of this size loses: 0 to 1, with no step and no corner. Pure."""
    x = np.clip((np.asarray(side, np.float32) - ALL) / (NONE - ALL), 0, 1); return x * x * (3 - 2 * x)


def large_balls(now, before, after):
    """Where the extra colour goes away, and how much of it: a map of 0 to 1 as large as the pictures, or None: nowhere. now, before, after: B, G, R of the whole picture LINES high, or a part of it (a zoomed replay), APART from each other.
    A ball is yellow, and at its place there was another thing before and there is another one after. A yellow thing of which only an edge moved (a shirt) has its own colour beside that edge: it stays as it is. Pure."""
    import cv2; h = LINES; hs = cv2.cvtColor(now, cv2.COLOR_BGR2HSV); gold = cv2.inRange(hs, GOLD, (48, 255, 255))
    if np.count_nonzero(gold) <= (ALL * h) ** 2: return None
    m = gold.copy()
    for o in (before, after): m[cv2.absdiff(now, o).max(2) <= MOVED] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)); n, lab, st, _ = cv2.connectedComponentsWithStats(m); out = None
    for j in range(1, n):
        w = float(less(np.sqrt(st[j][4]) / h))
        if w < 0.01: continue          # under one step of 255: nobody sees it, and the film is not read again for it
        x, y, a, b = st[j][:4]; x0, y0, x1, y1 = max(0, x - 12), max(0, y - 12), x + a + 12, y + b + 12; me = (lab[y0:y1, x0:x1] == j).astype(np.uint8); see = now[y0:y1, x0:x1]
        ring = (cv2.dilate(me, np.ones((9, 9), np.uint8)) > 0) & (cv2.dilate(me, np.ones((3, 3), np.uint8)) == 0); own = np.median(see[me > 0], 0)
        same = float(((np.abs(see[ring] - own).max(1) <= MOVED) & (gold[y0:y1, x0:x1][ring] > 0)).mean()) if ring.any() else 0.0; w *= float(np.clip((0.15 - same) / 0.10, 0, 1))      # 30 large balls of a film: 0.00; shirts, arms and grass: 0.06 to 0.67
        if w < 0.01: continue
        soft = cv2.GaussianBlur(cv2.dilate(me, np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 1.5) * w
        if out is None: out = np.zeros(now.shape[:2], np.float32)
        out[y0:y1, x0:x1] = np.maximum(out[y0:y1, x0:x1], soft)
    return out


def calm(pics, plain, high, step):
    """The pictures `pics` ((t, B G R), graded with the extra colour of the ball) -> the same, and where a large ball is, that ball without it (`large_balls`). Every other picture goes through as it came,
    the same object. plain(i, n): n pictures from the i-th one on, graded without the extra colour; it is read only where a large ball is. high: the height of the whole picture, of which
    these can be a part. step: s from one picture to the next. Near an end of them there is a picture APART at one side only, and that one counts."""
    import cv2; far = max(1, round(APART / step)); Q = []; first = 0; it = iter(pics); done = False; k = 0; read = [None, 0]       # Q: (t, picture, small picture) from number `first` on
    def small(im): return cv2.resize(im, (max(1, round(im.shape[1] * LINES / high)), max(1, round(im.shape[0] * LINES / high))), interpolation=cv2.INTER_AREA)
    def shut():
        for _ in read[0] or (): pass       # to its end, it is short: an ffmpeg that is cut off writes errors into the log
        read[0] = None
    def other(i, now, w):
        """The i-th picture without the extra colour, or None. The same picture of the film is the same in all that is not yellow (0.09 of 255 apart; the next one 0.65 or more), so another one is found out;
        and in a very quiet picture the ball itself says it: it is in the same place.
        A read can begin one picture off, so it begins one early, and a read that is off is begun again."""
        q = now[2]; hs = cv2.cvtColor(q, cv2.COLOR_BGR2HSV); core = (w > 0.5 * w.max()) & (cv2.inRange(hs, GOLD, (48, 255, 255)) > 0); still = cv2.inRange(hs, (15, 60, 0), (75, 255, 255)) == 0
        for new in ((False, True) if read[0] and 0 <= i - read[1] <= 20 else (True,)):
            if new: shut(); read[:] = [iter(plain(max(0, i - 1), 24)), max(0, i - 1)]
            for _ in range(i - read[1] + 3):
                p = next(read[0], None)
                if p is None: break
                if p[1].shape != now[1].shape or not still.any(): continue
                o = small(p[1])
                if cv2.absdiff(o, q).max(2)[still].mean() < 0.25 and (cv2.inRange(cv2.cvtColor(o, cv2.COLOR_BGR2HSV), (18, 40, 60), (52, 255, 255))[core] > 0).mean() > 0.7: read[1] = i + 1; return p[1]
        shut(); return None
    while True:
        while not done and first + len(Q) <= k + far:
            x = next(it, None)
            if x is None: done = True
            else: Q.append((*x, small(x[1])))
        if k >= first + len(Q): shut(); return
        now = Q[k - first]; at = [Q[j - first][2] for j in (k - far, k + far) if first <= j < first + len(Q)]
        w = large_balls(now[2], at[0], at[-1]) if at else None; p = other(k, now, w) if w is not None else None
        if p is None: yield now[0], now[1]
        else:
            H, W = now[1].shape[:2]; ys, xs = np.nonzero(w > 0.002); r = high / LINES; x0, x1, y0, y1 = max(0, int(xs.min() * r) - 2), min(W, int((xs.max() + 1) * r) + 3), max(0, int(ys.min() * r) - 2), min(H, int((ys.max() + 1) * r) + 3)
            im = np.array(now[1]); v = cv2.resize(w, (W, H), interpolation=cv2.INTER_LINEAR)[y0:y1, x0:x1, None]; old = im[y0:y1, x0:x1].astype(np.float32); im[y0:y1, x0:x1] = np.round(old + (p[y0:y1, x0:x1] - old) * v).astype(np.uint8); yield now[0], im
        k += 1
        while first < k - far: Q.pop(0); first += 1


# ----- the drawing. A wrong number, a broken file or a filter that this ffmpeg does not have gives the house tone and one line in the log, never a black picture
# and never a reel that stops.

def find(W, t0, t1):
    """The look of the clip that holds most of [t0, t1] (seconds of clean4k.mp4), or None: the house tone."""
    p = os.path.join(W or '', 'look.json')
    if not W or not os.path.exists(p): return None
    try:
        L = json.load(open(p)); r = max(L['clips'], key=lambda r: min(t1, r['clip'][1]) - max(t0, r['clip'][0]), default=None)
        for x in L['clips']:
            if not numbers(x['clip'], 2, 0, 1e7): raise ValueError(f"a clip of look.json is at {x['clip']}")
        if not r or min(t1, r['clip'][1]) <= max(t0, r['clip'][0]): raise ValueError('look.json has no clip here')
        if r['grade'] == 'house': return None                # it was not sure: `measure` has said why
        if r['grade'] != 'own': raise ValueError(f"the grade of the clip is {r['grade']!r}, not 'own' or 'house'")
        look = {'trc': L['trc'], **{k: r[k] for k in ('used', 'soft', 'ball', 'far')}, 'png': os.path.join(W, 'look', r['png']) if r.get('png') else None, 'size': L.get('size')}
        if 'veil' in r and not look['png']: raise ValueError('the clip has a veil and no picture of it')
        why = wrong(look)
        if why: raise ValueError(why)
        return look
    except Exception as e: print(f'colours: the house tone for {t0:.2f}-{t1:.2f}: {e!r}'[:400], flush=True); return None


def wrong(look):
    """What is wrong with the numbers or the veil of a look, or ''."""
    if look['trc'] not in TONE: return f"no house tone is known for {look['trc']!r}"
    if unsure(look['used'], FEW): return f"look.json: {unsure(look['used'], FEW)}"
    if not numbers([look['soft'], look['ball']], 2): return f"look.json: soft and ball are {look['soft'], look['ball']}"
    if not numbers([look['far']], 1, FAR, 1): return f"look.json: the far light is {look['far']}"
    if look['png']:
        import cv2; v = cv2.imread(look['png'], cv2.IMREAD_UNCHANGED)
        if v is None: return f"{look['png']} is missing or broken"
        if v.dtype != np.uint16 or v.ndim != 3 or v.shape[2] != 3 or [v.shape[1], v.shape[0]] != look['size'] or v.min() < 0.19 * 65535: return f"{look['png']} is no veil of {look['size']}: {v.dtype} {v.shape}, from {v.min()}"
    t = table(look); return '' if np.isfinite(t).all() and t.min() >= 0 and t.max() <= 1 else 'the colour table has a hole'


def sure(W, t0, t1, path, shift=0.0):
    """The look of [t0, t1] (`find`) after the last guard before the drawing: one picture of the film (`path`, whose first picture is at `shift`), small, with the colours and
    without them (its time starts at 0: a picture from before the asked time has a time under 0, and "blend" would leave the veil out). None (the house tone) when ffmpeg cannot make it, or when it is black, white or one flat colour and the house tone is not."""
    look = find(W, t0, t1); at = (t0 + t1) / 2 - shift
    if not look: return None
    try:
        d = [np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-noaccurate_seek', '-ss', f'{max(0, at):.3f}', '-skip_frame', 'nokey', '-i', path, '-frames:v', '1', '-an', '-vf',
                                           ','.join([f'scale={WIDE}:{WIDE * 9 // 16}:flags=area,setpts=PTS-STARTPTS'] + f), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout, np.uint8).reshape(-1, 3) / 255.0
             for f in ([], [filters(look, (WIDE, WIDE * 9 // 16))])]
        if len(d[0]) != len(d[1]) or not len(d[0]): raise ValueError('no picture')
        why = blank(*d)
        if why: raise ValueError(why)
        return look
    except Exception as e: print(f"colours: the house tone for {t0:.2f}-{t1:.2f}: the grade did not pass its check: {getattr(e, 'stderr', None) or e!r}"[:400], flush=True); return None


WHITE = HELD - 0.03       # a dark place (under half of the light) that is brighter than this has been lost. No grade does that (at most 1.6 times the light; 0.03% of all dark colours with the strongest one). A division that
WHITES = 0.05             # overflowed does, but the grade then holds its white back to HELD: 7% of the dark places and more are over WHITE, at each step of HOLD


def blank(old, new):
    """Has the grade lost the picture? old, new: the same picture with the house tone and with the grade -> why, or ''. Pure."""
    a, b = luma(old), luma(new)
    if a.mean() > 0.03 and b.mean() < 0.4 * a.mean(): return f'the picture is black: its light goes from {a.mean():.2f} to {b.mean():.2f}'
    dark = a < 0.5
    if dark.mean() > 0.01 and (b[dark] > WHITE).mean() > WHITES: return f'dark places are white: {(b[dark] > WHITE).mean():.0%} of them'
    if a.std() > 0.02 and b.std() < 0.4 * a.std(): return f'the picture is one flat colour: its light spreads {a.std():.3f}, then {b.std():.3f}'
    return ''


def name_of(look):
    """A short name that changes with the look and with this file: for the names of files that were made with it."""
    veil = open(look['png'], 'rb').read() if look['png'] else b''
    return hashlib.md5(json.dumps([look['used'], look.get('soft', 0), look.get('ball', 0), look.get('far', 1), TONE[look['trc']]]).encode() + open(__file__, 'rb').read() + veil).hexdigest()[:12]


SCRATCH = []              # the folder of the colour tables of this run: it goes away with the run

def scratch():
    if not SCRATCH: SCRATCH.append(tempfile.mkdtemp(prefix='look-')); atexit.register(shutil.rmtree, SCRATCH[0], True)
    return SCRATCH[0]


def cube_of(look):
    """The colour table of a look as a file, made one time in a run."""
    f = os.path.join(scratch(), f'{name_of(look)}.cube')
    if not os.path.exists(f): t = table(look); write_cube(t[::-1, ::-1, ::-1] if look['png'] else t, f + '.part'); os.replace(f + '.part', f)       # with a veil the table starts from the negative; a full disk leaves no half table
    return f


def mask_file(net):
    """`far_mask` as a picture for the filters, made one time in a run."""
    import cv2; f = os.path.join(scratch(), f'far-{net:.4f}.png')
    if not os.path.exists(f):
        if not cv2.imwrite(f + '.part.png', np.round(far_mask(1080, net)[..., None] * 65535).astype(np.uint16).repeat(16, 1).repeat(3, 2)): raise OSError(f'{f} cannot be written')
        os.replace(f + '.part.png', f)
    return f


# The veil goes away with a division on 16 bits, A / B of the whole, written out: ffmpeg counts it with real numbers. Its own "blend=all_mode=divide" counts with whole ones of 32 bits, which are too
# small for it: the Mac's ffmpeg 9.1 is right, 6.1 makes every dark place white, and a 9.1 that was built another way gives 43105 for 45000 / 60000 and not 49151. Nobody gets an error.
DIVIDE = "blend=all_expr='if(gt(B,A),65535*A/B,65535)'"


def filters(look, size, cut=None, net=NET):
    """The filters that give the pictures of the file their colours, as normal R, G, B. size: (width, height) of the whole picture where the filters stand; cut: the
    part (width, height, x, y) that is left of it there, so the veil and the far light lie in their place. net: where the net is, as a share of the height."""
    end = f'lut3d=file={in_graph(cube_of(look))}:interp=tetrahedral,zscale=min=gbr:rin=pc:m=gbr:r=pc:d=ordered,format=gbrp'
    lies = lambda f: f"movie={in_graph(f)},scale={size[0]}:{size[1]}:flags=bicubic,format=gbrp16le" + (',crop=%d:%d:%d:%d' % tuple(cut) if cut else ''); far = look.get('far', 1)
    way = undo(look['trc'])
    if look['png']: way += f",negate[lk0];{lies(look['png'])}[lk1];[lk0][lk1]{DIVIDE}"
    if far < 1:           # `far_lit`; with a veil the picture is a negative here
        v = '(1-val/65535)' if look['png'] else '(val/65535)'; new = f'{far}*pow({v},{1 + BEND * (1 - far):.5f})'; new = f"'65535*{f'(1-{new})' if look['png'] else new}'"
        way += f"[lk2];[lk2]split[lk3][lk4];[lk4]lutrgb=r={new}:g={new}:b={new}[lk5];{lies(mask_file(net))}[lk6];[lk3][lk5][lk6]maskedmerge"
    return f'{way},{end}'
