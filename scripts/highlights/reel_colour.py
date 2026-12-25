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
import hashlib, json, os, shutil, subprocess, tempfile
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


def curve(y, black, mid, white, s=0.20, to=0.49):
    """Light -> light: the black to 0.02 and the white to 0.97 (a stretch of 1.4 times at most), the middle near `to`, and a soft S round it. Pure."""
    b = min(black, 0.10); w = max(white, b + 0.72); x = np.clip((y - b) / (w - b), 0, 1)
    g = np.clip(np.log(to) / np.log(np.clip((mid - b) / (w - b), 0.05, 0.95)), 0.80, 1.15); x = x ** g; a = 1 + s
    return 0.012 + 0.976 * np.where(x < to, to * (x / to) ** a, 1 - (1 - to) * ((1 - x) / (1 - to)) ** a)


def hue_of(x): return np.degrees(np.arctan2(np.sqrt(3) * (x[..., 1] - x[..., 2]), 2 * x[..., 0] - x[..., 1] - x[..., 2]))


TOP = 0.99                # the most of red, green and blue: a little air for the encoder

def in_range(y, c):
    """Light `y` (under TOP) with the colour `c` round it: a colour too strong for its light gets weaker, so no part is cut off and the hue stays. A bright
    yellow keeps its colour and gives some light: the ball under a lamp stays yellow. Pure."""
    c = c * np.minimum(1, y / np.maximum(-c.min(-1, keepdims=True), 1e-5)); x = y + c
    weaker = y + c * np.minimum(1, (TOP - y) / np.maximum(c.max(-1, keepdims=True), 1e-5)); darker = x * np.minimum(1, TOP / np.maximum(x.max(-1, keepdims=True), 1e-5))
    return weaker + (darker - weaker) * np.exp(-((hue_of(c) - 62) / 22) ** 4)[..., None]


def grade(x, stats, more=1.30):
    """R, G, B of the plain picture -> graded. Weak colours get more; skin gets almost nothing, and grass that is strong already gets less. Pure."""
    y = luma(x); x = x * np.minimum(curve(y, *stats) / np.maximum(y, 1e-4), 1.6)[..., None]       # the hue stays; dark points are not lifted more than 1.6 times
    y = luma(x)[..., None]; top = x.max(-1); strong = (top - x.min(-1)) / np.maximum(top, 1e-4); hue = hue_of(x)
    skin = np.exp(-((hue - 28) / 22) ** 2); grass = np.exp(-((hue - 105) / 32) ** 2) * np.clip((strong - 0.35) / 0.3, 0, 1)
    k = 1 + (more - 1) * (1.35 - 0.9 * np.clip(strong, 0, 1)) * (1 - 0.85 * skin) * (1 - grass) - 0.10 * grass
    return in_range(np.clip(y, 0, TOP), (x - y) * k[..., None])


def skin_guard(x, most=SKIN_MOST, to=25.0):
    """Skin stays skin: in its hues (0 to 40 degrees) a colour stronger than `most` comes back towards it, the hue goes half the way to `to`,
    and it gets a little lighter. A very strong red or orange is cloth, not skin, and mostly stays. Pure."""
    y = luma(x)[..., None]; top = x.max(-1); d = np.maximum(top - x.min(-1), 1e-5); strong = d / np.maximum(top, 1e-4); hue = hue_of(x)
    w = np.exp(-((hue - 17) / 15) ** 4) * np.clip((strong - 0.30) / 0.15, 0, 1) * np.clip((top - 0.25) / 0.20, 0, 1) * (1 - 0.7 * np.clip((strong - 0.82) / 0.1, 0, 1))
    s = np.where(strong > most, most + (strong - most) * 0.35, strong); h = np.clip(hue + (to - hue) * 0.5, 0, 59.9); low = top * (1 - s)
    q = np.stack([top, low + (top - low) * h / 60, low], -1); q = q * (0.55 + 0.45 * y / np.maximum(luma(q)[..., None], 1e-4))
    return np.clip(x + (q - x) * w[..., None], 0, 1)


def table(stats):
    """The colour table [r][g][b] of a clip. Pure."""
    g = np.linspace(0, 1, GRID, dtype=np.float32); return skin_guard(grade(np.stack(np.meshgrid(g, g, g, indexing='ij'), -1), stats))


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
    ref = np.sort(np.stack(near), 0)[:max(1, len(near) // 3)].mean(0); m = M[k]; dark = ref.max(2); g = WIDE / 480
    v = np.clip(1 - (1 - m) / np.maximum(1 - ref, 0.02), 0, 0.9); w = (np.clip((0.45 - dark) / 0.25, 0, 1) ** 1.5 * np.clip(dark * 50, 0, 1) + 1e-4)[..., None]
    V = soft(v * w, 26 * g) / soft(np.repeat(w, 3, 2), 26 * g)
    warm = np.clip((V[..., 0] - V[..., 2]) / np.maximum(V[..., 0], 1e-3) * 2.5, 0, 1) * np.clip((V[..., 0] - 0.04) / 0.10, 0, 1); V = soft(V * warm[..., None], 12 * g)
    most = float((V * STRENGTH)[..., 0].max())
    if most < LEAST: return None, f'no veil ({most:.2f} of red at the most, {LEAST} is the least)'
    there = w * (V[..., :1] > 0.5 * V[..., 0].max()); off = lambda x: float((np.abs(x - ref) * there).sum()); left = off(1 - (1 - m) / (1 - V)) / max(off(m), 1e-6)
    if left > LEFT: return None, f'not sure: a veil leaves {left:.0%} of the difference, so it is another light'
    return np.clip(V * STRENGTH, 0, 0.8), ''


def clear(x, V): return np.clip(1 - (1 - x) / (1 - V), 0, 1)


# ----- the measurement of a film

def pictures(path, a, b, size):
    """The key pictures of [a, b) of a file (about one a second), small, as uint8 Y, Cb, Cr."""
    w, h = size
    o = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-skip_frame', 'nokey', '-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', path, '-an', '-vf', f'scale={w}:{h}:flags=area,format=yuv444p',
                        '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    q = np.frombuffer(o, np.uint8).reshape(-1, 3, h, w); return q[np.unique(np.linspace(0, len(q) - 1, min(len(q), MOST)).round().astype(int))].transpose(0, 2, 3, 1) if len(q) else q.reshape(0, h, w, 3)


def unsure(stats, n):
    """Why the numbers of a clip are not good enough for a grade, or ''. Pure."""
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
    for r in rows:
        if r['grade'] == 'own': r['used'] = [round(float(x), 4) for x in 0.5 * film + 0.5 * np.array(r['measured'])]
    return {'film': None if film is None else [round(float(x), 4) for x in film], 'clips': rows}, V


def measure(W, trc, clips=None):
    """Measures the clips of a work folder and writes W/look.json (and W/look/). It is called where clean4k.mp4 is made and nowhere else: a folder
    whose parts were drawn without a look then never gets one half way. It never stops a reel: with an error the house tone stays."""
    import cv2; d = f'{W}/look'; shutil.rmtree(d, ignore_errors=True)
    if os.path.exists(f'{W}/look.json'): os.remove(f'{W}/look.json')
    try:
        clips = clips or json.load(open(f'{W}/match/stretches.json'))['stretches']
        if trc not in TONE: print('colours: the film is not HDR, so its phone has made the colours: they stay', flush=True); return None
        i = probe(f'{W}/proxy.mp4'); size = (WIDE, max(2, round(WIDE * i['h'] / i['w'])))
        L, V = look([pictures(f'{W}/proxy.mp4', a, b, size) for a, b in clips], trc); L['trc'] = trc; os.makedirs(d)
        for k, (r, c) in enumerate(zip(L['clips'], clips)):
            r['clip'] = c
            if V[k] is not None: r['png'] = f'veil-{k:02d}.png'; cv2.imwrite(f"{d}/{r['png']}", np.round((1 - V[k])[..., ::-1] * 65535).astype(np.uint16))
            print(f"colours of clip {k}: " + (f"its own grade {r['used']}, veil: {r['haze']}{' ' + str(r['veil']) if 'veil' in r else ''}" if r['grade'] == 'own' else f"the house tone, not sure: {r['why']}"), flush=True)
        json.dump(L, open(f'{W}/look.json', 'w'), indent=1); return L
    except Exception as e: print(f'colours: not measured, the house tone stays: {e!r}'[:400], flush=True); return None


# ----- the drawing

def find(W, t0, t1):
    """The look of the clip that holds most of [t0, t1] (seconds of clean4k.mp4), or None: the house tone."""
    p = os.path.join(W or '', 'look.json')
    if not W or not os.path.exists(p): return None
    L = json.load(open(p)); r = max(L['clips'], key=lambda r: min(t1, r['clip'][1]) - max(t0, r['clip'][0]), default=None)
    if not r or r['grade'] != 'own' or min(t1, r['clip'][1]) <= max(t0, r['clip'][0]): return None
    return {'trc': L['trc'], 'used': r['used'], 'png': os.path.join(W, 'look', r['png']) if r.get('png') else None}


def name_of(look):
    """A short name that changes with the look: for the names of files that were made with it."""
    veil = open(look['png'], 'rb').read() if look['png'] else b''
    return hashlib.md5(json.dumps([table(look['used']).round(4).tolist(), look['trc']]).encode() + veil).hexdigest()[:12]


def filters(look, size, cut=None):
    """The filters that give the pictures of the file their colours, as normal R, G, B. size: (width, height) of the whole picture where the filters stand; cut: the
    part (width, height, x, y) that is left of it there, so the veil lies in its place. The table goes into the temporary folder."""
    cube = os.path.join(tempfile.gettempdir(), f"look-{name_of(look)}.cube"); part = f'{cube}.{os.getpid()}'; t = table(look['used'])
    write_cube(t[::-1, ::-1, ::-1] if look['png'] else t, part); os.replace(part, cube)      # with a veil the table starts from the negative
    end = f'lut3d=file={in_graph(cube)}:interp=tetrahedral,zscale=min=gbr:rin=pc:m=gbr:r=pc:d=ordered,format=gbrp'
    if not look['png']: return f"{undo(look['trc'])},{end}"
    veil = f"movie={in_graph(look['png'])},scale={size[0]}:{size[1]}:flags=bicubic,format=gbrp16le" + (',crop=%d:%d:%d:%d' % tuple(cut) if cut else '')
    return f"{undo(look['trc'])},negate[lk0];{veil}[lk1];[lk0][lk1]blend=all_mode=divide,{end}"
