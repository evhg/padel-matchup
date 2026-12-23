"""The fight-night opening of a reel: a hook from the best shot, then the match is called like a title fight.

    python fightnight.py <opening.json> A|B <out.mp4> [--sheet sheet.jpg] [--cover cover.jpg] [--report r.json]
    python fightnight.py <opening.json> A|B <stills.jpg> --stills 1.2 3.4 ...      # frames only, to look before a render

Two concepts, chosen by the letter:
  A  "Floodlight". A dark arena. The smash plays, the picture freezes into the dark, two lights bang on, the venue is
     struck in steel, each player rises out of the dark as a rim-lit silhouette and the light finds the face. Weight
     first, then the explosion: "VS" crashes in with a shock wave and sparks, the second pair rises in blue, both pairs
     face off across a live seam, a gong, "GAME ON", and a hard cut on the last hit.
  B  "Halftone". Comic print and arcade pace: flat lime and blue fields, halftone dots, players as stickers with a thick
     white edge, a hard cut on every beat of a 140 BPM pulse, type that fills the frame, a zig-zag "VS" burst, a bell.

Inputs (numbers about one film live only in the JSON, never here):
    {"venue": "Blue Tree", "date": "19 December 2026", "start": "2026-12-19 17:30",
     "pairs": [["Erik", "Jamie"], ["Craig", "Maddy"]],
     "players": {"Erik": {"pictures": ["erik-a-cut.png", "erik-b-cut.png"]}, ...},
     "hook": {"file": "hook.mov", "hit_t": 1.10, "focus": [0.60, 0.50], "audio": true}}
  pictures: a picture of the player, best as a cut-out PNG with alpha; a picture without alpha is cut out here (rembg,
    the model CUTOUT, default birefnet-general-lite under U2NET_HOME). Concept A takes the first picture, B the second
    when there is one. Paths are relative to the JSON file.
  hook (optional): a clip of the best shot, already tone-mapped to SDR; hit_t is the second of the contact in the clip,
    focus the place of the hitter (0..1 of the width and the height). Its own sound plays up to the hit when "audio".
    Without a hook the opening starts on the dark arena.
  start (optional): the start time of the match. It gives the day line ("SATURDAY NIGHT", see when_line), because a
    reel is watched later than the match was played. Without it the opening leaves the line out. A start with a zone
    ("Z", "+07:00") needs start_tz, the venue's time zone ("Asia/Bangkok"); a start without one is the venue's time.
  Names and the venue in a script that Barlow Condensed has no letters for (Thai, Cyrillic, Chinese, Arabic) are drawn
    in the first font of script_fonts.FALLBACKS that has every letter; with none: ValueError, never empty boxes.
  A line or a hook that cannot sit on its picture (check_placed) is a ValueError at sound(), never a moved sound.
  The result is never said or shown: it belongs on the end card.

Environment: HL_HOME (models/ and fonts/, as gfx.py), FFMPEG, LOCK (a command put before every 4K ffmpeg, e.g. ff4k.sh),
VOICE=0 (no announcer), WORK (a folder for the decoded hook; default beside the output).
Every sound is made here from numbers, except the announcer (Kokoro through round_sound.announcer_line) and the hook's
own sound. The layout is a function of the width and the height: SIZE=1080x1920 gives the tall version.
"""
import json, math, os, subprocess, sys, time
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
FPS = 30000 / 1001
SR = 48000
HL = os.environ.get('HL_HOME') or os.path.dirname(HERE)
FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
LIME = np.array([200, 241, 53], np.float32) / 255; INK = np.array([20, 22, 26], np.float32) / 255
BLUE = np.array([27, 79, 216], np.float32) / 255; BLUE_LIGHT = np.array([70, 130, 255], np.float32) / 255
WHITE = np.ones(3, np.float32); STEEL = np.array([0.80, 0.84, 0.90], np.float32)


# ---------------------------------------------------------------- inputs
def load(path):
    """The opening's JSON, checked. -> dict with absolute paths, 'teams': [[name, name], [name, name]]."""
    with open(path) as f: m = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    for k in ('venue', 'date', 'pairs', 'players'):
        if k not in m: raise ValueError(f'{path}: no "{k}"')
    if len(m['pairs']) != 2 or any(len(p) not in (1, 2) for p in m['pairs']):
        raise ValueError(f'{path}: "pairs" must be two lists of one or two names')
    for k in ('venue', 'date'):
        if not isinstance(m[k], str) or not m[k].strip(): raise ValueError(f'{path}: an empty "{k}"')
    names = [str(n).strip() for p in m['pairs'] for n in p]
    if len(set(names)) != len(names): raise ValueError(f'{path}: a name twice in "pairs": {names}')
    for p in m['pairs']:
        for n in p:
            if not str(n).strip(): raise ValueError(f'{path}: an empty name in "pairs"')
            pl = m['players'].get(n)
            if not pl or not pl.get('pictures'): raise ValueError(f'{path}: no picture of {n}')
            pl['pictures'] = [p_ if os.path.isabs(p_) else os.path.join(base, p_) for p_ in pl['pictures']]
    h = m.get('hook')
    if h:
        if not os.path.isabs(h['file']): h['file'] = os.path.join(base, h['file'])
        h.setdefault('focus', [0.5, 0.5]); h.setdefault('audio', True)
    try: m['when'] = when_line(m.get('start'), m.get('start_tz'))
    except ValueError as e: raise ValueError(f'{path}: "start" {m.get("start")!r} (start_tz {m.get("start_tz")!r}): {e}')
    return m


WEEKDAYS = ('MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY')


def when_line(start, tz=None):
    """The day line of the opening from the start time of the match: '2026-12-19 17:30' -> 'SATURDAY NIGHT'.
    A start at 17:00 or later is NIGHT, 12:00 to 16:59 AFTERNOON, before 12:00 MORNING, read in the venue's time.
    A start with no zone ('2026-12-19 17:30') is the local time at the venue as written. A start with a zone ('Z' or
    an offset such as '+07:00') is first converted to tz, the venue's time zone (an IANA name, 'Asia/Bangkok': the
    match JSON's "start_tz"); with a zone and no tz: ValueError (a UTC time is not the venue's time).
    No start (None or empty) -> None: the opening leaves the line out. Anything else that is not a date with a time
    (a date alone, 'yesterday', '17:30', '2026-13-45') or an unknown tz: ValueError. Pure."""
    if start is None: return None
    s = str(start).strip()
    if not s: return None
    from datetime import datetime
    if not any(ch.isdigit() for ch in s[:4]) or len(s) < 16 or s[10] not in 'T ':
        raise ValueError(f'not a date with a time like "2026-12-19 17:30": {start!r}')
    try: d = datetime.fromisoformat(s)
    except ValueError: raise ValueError(f'not a date with a time like "2026-12-19 17:30": {start!r}') from None
    if d.tzinfo is not None:
        if not tz: raise ValueError(f'{start!r} has a time zone: the venue\'s time zone (start_tz) is needed to read its day')
        from zoneinfo import ZoneInfo
        try: z = ZoneInfo(str(tz))
        except Exception: raise ValueError(f'unknown time zone {tz!r}') from None
        d = d.astimezone(z)
    part = 'NIGHT' if d.hour >= 17 else 'AFTERNOON' if d.hour >= 12 else 'MORNING'
    return f'{WEEKDAYS[d.weekday()]} {part}'


def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def e_out(x): x = clamp(x); return 1 - (1 - x) ** 3
def e_in(x): x = clamp(x); return x ** 3
def e_io(x): x = clamp(x); return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2
def e_back(x, c=1.9):
    x = clamp(x); return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2
def snap(t): return round(t * FPS) / FPS      # the time of the nearest frame: a hit in the sound sits on its frame


# ---------------------------------------------------------------- pictures: premultiplied RGBA float32 sprites
class Sprite:
    """rgba: (h, w, 4) float32, premultiplied. ax, ay: the anchor in its pixels (what x, y of draw() mean)."""
    def __init__(self, rgba, ax=None, ay=None):
        self.a = np.ascontiguousarray(rgba, np.float32); h, w = self.a.shape[:2]
        self.ax = w / 2 if ax is None else ax; self.ay = h / 2 if ay is None else ay
    def ink(self):
        """The box of the visible part (x0, y0, x1, y1) in its pixels."""
        if not hasattr(self, '_ink'):
            ys, xs = np.where(self.a[..., 3] > 0.05); self._ink = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) if len(xs) else (0, 0, self.w, self.h)
        return self._ink
    @property
    def w(self): return self.a.shape[1]
    @property
    def h(self): return self.a.shape[0]


def sprite_from(rgb, alpha, ax=None, ay=None):
    a = alpha[..., None].astype(np.float32); return Sprite(np.concatenate([rgb * a, a], 2), ax, ay)


def draw(cv, sp, x, y, s=1.0, rot=0.0, alpha=1.0, mode='over', blur=(0.0, 0.0), mul=None, rec=None):
    """Put sprite sp on canvas cv (h, w, 3 float32) with its anchor at (x, y), scaled by s, turned by rot degrees.
    mode 'over' or 'add'. blur: the motion of this frame in pixels (dx, dy): a line blur along it. mul: a colour
    factor on the sprite's colour (the light on it). rec: a list that gets the box drawn (x0, y0, x1, y1)."""
    if alpha <= 0.002 or s <= 0.002: return
    src = sp.a; ax, ay = sp.ax, sp.ay
    if s < 0.6:                                    # make it smaller first: a warp alone aliases
        nw, nh = max(2, int(src.shape[1] * s / 0.85)), max(2, int(src.shape[0] * s / 0.85))
        src = cv2.resize(src, (nw, nh), interpolation=cv2.INTER_AREA); ax, ay = ax * nw / sp.w, ay * nh / sp.h; s = 0.85
    c, si = math.cos(math.radians(rot)) * s, math.sin(math.radians(rot)) * s
    M = np.array([[c, -si, x - c * ax + si * ay], [si, c, y - si * ax - c * ay]], np.float32)
    hh, ww = src.shape[:2]; pts = M @ np.array([[0, ww, 0, ww], [0, 0, hh, hh], [1, 1, 1, 1]], np.float32)
    bx, by = abs(blur[0]) / 2 + 2, abs(blur[1]) / 2 + 2
    x0, x1 = int(max(0, pts[0].min() - bx)), int(min(cv.shape[1], pts[0].max() + bx + 1))
    y0, y1 = int(max(0, pts[1].min() - by)), int(min(cv.shape[0], pts[1].max() + by + 1))
    if x1 <= x0 or y1 <= y0: return
    M2 = M.copy(); M2[0, 2] -= x0; M2[1, 2] -= y0
    lay = cv2.warpAffine(src, M2, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    L = math.hypot(*blur)
    if L > 2.5:
        n = int(L) | 1; k = np.zeros((n, n), np.float32); cx = n // 2
        for i in range(n):
            u = i / (n - 1) - 0.5; k[int(round(cx + u * blur[1] / L * (n - 1))), int(round(cx + u * blur[0] / L * (n - 1)))] = 1
        lay = cv2.filter2D(lay, -1, k / k.sum(), borderType=cv2.BORDER_CONSTANT)
    rgb, a = lay[..., :3], lay[..., 3:4]
    if mul is not None: rgb = rgb * np.asarray(mul, np.float32)
    reg = cv[y0:y1, x0:x1]
    if mode == 'add': reg += rgb * alpha
    else: reg *= (1 - a * alpha); reg += rgb * alpha
    if rec is not None:                            # the box of the visible letters, not of the sheet around them
        ix0, iy0, ix1, iy1 = sp.ink(); q = M @ np.array([[ix0, ix1, ix0, ix1], [iy0, iy0, iy1, iy1], [1, 1, 1, 1]], np.float32) if src is sp.a else \
            M @ np.array([[ix0 * src.shape[1] / sp.w, ix1 * src.shape[1] / sp.w] * 2, [iy0 * src.shape[0] / sp.h] * 2 + [iy1 * src.shape[0] / sp.h] * 2, [1] * 4], np.float32)
        rec.append((float(q[0].min()), float(q[1].min()), float(q[0].max()), float(q[1].max())))


def fill_poly(cv, pts, colour, alpha=1.0):
    m = np.zeros(cv.shape[:2], np.uint8); cv2.fillPoly(m, [np.round(np.asarray(pts)).astype(np.int32)], 255, cv2.LINE_AA)
    a = m[..., None].astype(np.float32) / 255 * alpha; cv *= (1 - a); cv += a * np.asarray(colour, np.float32)


def font(size, weight='ExtraBold', text=None):
    """Barlow Condensed of this weight; with text: the first font that has every glyph of it (script_fonts: Thai,
    Cyrillic, Chinese, Arabic names), ValueError when none has. Never the empty boxes of a missing glyph."""
    from PIL import ImageFont
    house = f'{HL}/fonts/BarlowCondensed-{weight}.ttf'
    if text is None: return ImageFont.truetype(house, max(4, int(round(size))))
    import script_fonts as SF
    return SF.truetype(text, house, max(4, int(round(size))))


def _width(f, text, size, track):
    """The advance of text in font f with track ems between letters; a text that needs shaping as one string."""
    import script_fonts as SF
    if SF.shaped(text): return f.getlength(SF.ltr(text))
    return sum(f.getlength(ch) for ch in text) + track * size * max(0, len(text) - 1)


def text_mask(text, size, weight='ExtraBold', track=0.0, pad=None):
    """The text as a float mask (h, w) in 0..1, size = font size in pixels, track = letter spacing in ems. A text
    that needs shaping (Thai, Arabic) is drawn as one string, without letter spacing. An empty text: ValueError."""
    from PIL import Image, ImageDraw
    import script_fonts as SF
    if not str(text).strip(): raise ValueError('an empty text cannot be drawn')
    f = font(size, weight, text); pad = int(size * 0.35) if pad is None else pad
    tw = _width(f, text, size, track)
    asc, desc = f.getmetrics(); im = Image.new('L', (int(tw + 2 * pad + size * 0.3), int(asc + desc + 2 * pad)), 0); d = ImageDraw.Draw(im)
    if SF.shaped(text): d.text((pad, pad), SF.ltr(text), font=f, fill=255)
    else:
        x = pad
        for ch in text: d.text((x, pad), ch, font=f, fill=255); x += f.getlength(ch) + track * size
    m = np.asarray(im, np.float32) / 255
    ys, xs = np.where(m > 0.02); m = m[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    return m


def fit_size(text, size, maxw, weight='ExtraBold', track=0.0):
    """The largest font size up to size at which text is at most maxw pixels wide (its ink)."""
    f = font(100, weight, text); w100 = _width(f, text, 100, track)
    return min(size, size * maxw / max(1.0, w100 * size / 100) * 0.98)


def blurm(m, sig): return cv2.GaussianBlur(m, (0, 0), max(0.3, sig))


def steel_text(text, size, tint=STEEL, edge=INK, weight='ExtraBold', track=0.02):
    """Brushed steel letters: a mirror gradient, a bevel lit from above left, a dark edge. -> Sprite."""
    m = text_mask(text, size, weight, track); h, w = m.shape
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    ys, = np.where(m.max(1) > 0.5); t0, t1 = ys.min() / h, ys.max() / h; v = np.clip((yy - t0) / max(1e-3, t1 - t0), 0, 1)
    g = np.interp(v, [0, .38, .5, .53, .78, 1], [1.0, .78, .36, .62, .88, .55]).astype(np.float32)
    xx = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    g = g * (0.94 + 0.06 * np.sin(xx * 40 + yy * 3))          # a faint brushed grain
    b = blurm(m, size * 0.025); gy, gx = np.gradient(b); lit = np.clip(-(gx * -0.55 + gy * -0.83) * size * 0.9, -1, 1)
    rgb = np.clip(g[..., None] * np.asarray(tint) + lit[..., None] * 0.35, 0, 1.2)
    k = max(1, int(size * 0.035)); out = cv2.dilate(m, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
    rgb = rgb * m[..., None] + np.asarray(edge) * (out - m)[..., None]
    a = np.clip(out, 0, 1)
    return Sprite(np.concatenate([rgb, a[..., None]], 2))


def flat_text(text, size, colour, weight='ExtraBold', track=0.02, outline=None, ow=0.05, shadow=None, sh=(0.05, 0.05)):
    """Flat letters with an outline and a hard shadow (comic print). -> Sprite."""
    m = text_mask(text, size, weight, track); pad = int(size * 0.12)
    m = np.pad(m, pad); layers = []
    full = m.copy()
    if outline is not None:
        k = max(1, int(size * ow)); full = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    rgb = np.zeros(m.shape + (3,), np.float32); a = np.zeros(m.shape, np.float32)
    if shadow is not None:
        dx, dy = int(size * sh[0]), int(size * sh[1]); s_ = np.roll(np.roll(full, dy, 0), dx, 1)
        rgb += np.asarray(shadow) * s_[..., None]; a = np.maximum(a, s_)
    if outline is not None:
        rgb = rgb * (1 - full[..., None]) + np.asarray(outline) * full[..., None]; a = np.maximum(a, full)
    rgb = rgb * (1 - m[..., None]) + np.asarray(colour) * m[..., None]; a = np.maximum(a, m)
    return Sprite(np.concatenate([rgb, a[..., None]], 2))


def stroke_text(text, size, colour, width=0.03, weight='ExtraBold', track=0.02):
    m = text_mask(text, size, weight, track); k = max(1, int(size * width))
    inner = cv2.erode(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    r = np.clip(m - inner, 0, 1); return Sprite(np.concatenate([np.asarray(colour) * r[..., None], r[..., None]], 2))


def radial(size, colour, power=2.0, ring=None):
    """A round soft light (ring=(r, width) in 0..1 for an annulus). -> Sprite for mode 'add'."""
    yy, xx = np.mgrid[-1:1:size * 1j, -1:1:size * 1j].astype(np.float32); r = np.sqrt(xx ** 2 + yy ** 2)
    v = np.clip(1 - r, 0, 1) ** power if ring is None else np.exp(-((r - ring[0]) / ring[1]) ** 2) * (r < 1)
    return Sprite(np.concatenate([np.asarray(colour) * v[..., None], np.zeros_like(v)[..., None]], 2))


def streak(length, width, colour):
    """A long thin light: an anamorphic flare or a spark. -> Sprite for mode 'add'."""
    xx = np.linspace(-1, 1, max(3, int(length)), dtype=np.float32)[None, :]; yy = np.linspace(-1, 1, max(3, int(width)), dtype=np.float32)[:, None]
    v = (1 - np.abs(xx)) ** 2.2 * np.exp(-(yy * 2.2) ** 2)
    return Sprite(np.concatenate([np.asarray(colour) * v[..., None], np.zeros_like(v)[..., None]], 2))


def beam(length, width0, width1, colour):
    """A cone of light from its tip (the anchor) downwards. -> Sprite for mode 'add'."""
    L, Wd = int(length), int(max(width0, width1)) + 4; yy = np.linspace(0, 1, L, dtype=np.float32)[:, None]
    xx = np.linspace(-1, 1, Wd, dtype=np.float32)[None, :]; half = (width0 + (width1 - width0) * yy) / Wd
    v = np.exp(-(xx / np.maximum(half, 1e-3)) ** 2 * 2.5) * (1 - yy) ** 1.2 * np.clip(yy * 12, 0, 1)
    return Sprite(np.concatenate([np.asarray(colour) * v[..., None], np.zeros_like(v)[..., None]], 2), Wd / 2, 0)


# ---------------------------------------------------------------- the players
def load_cutout(path):
    """-> RGBA uint8 of the player. A picture without alpha is cut out from its background here."""
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None: raise ValueError(f'cannot read {path}')
    if im.ndim == 3 and im.shape[2] == 4 and im[..., 3].min() < 250:
        return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)
    rgb = cv2.cvtColor(im[..., :3] if im.ndim == 3 else cv2.cvtColor(im, cv2.COLOR_GRAY2BGR), cv2.COLOR_BGR2RGB)
    os.environ.setdefault('U2NET_HOME', f'{HL}/models/u2net')
    import onnxruntime; from rembg import remove, new_session
    so = onnxruntime.SessionOptions(); so.enable_cpu_mem_arena = False
    a = np.asarray(remove(rgb, session=new_session(os.environ.get('CUTOUT', 'birefnet-general-lite'), sess_opts=so), only_mask=True))
    return np.dstack([rgb, a])


def cut_sides(alpha, frac=0.01):
    """The sides where the person runs into the edge of the picture: the cut of the camera's frame."""
    a = alpha > 128; h, w = a.shape; b = 3
    return {'left': a[:, :b].any(1).mean() > frac, 'right': a[:, -b:].any(1).mean() > frac,
            'top': a[:b].any(0).mean() > frac, 'bottom': a[-b:].any(0).mean() > frac}


def side_ramp(shape, sides, frac=0.10):
    """1 inside, falling to 0 over frac of the size at each cut side."""
    h, w = shape; r = np.ones((h, w), np.float32)
    xs = np.arange(w, dtype=np.float32); ys = np.arange(h, dtype=np.float32)
    if sides.get('left'): r *= np.clip(xs / (w * frac), 0, 1)[None, :]
    if sides.get('right'): r *= np.clip((w - 1 - xs) / (w * frac), 0, 1)[None, :]
    if sides.get('bottom'): r *= np.clip((h - 1 - ys) / (h * frac * 1.6), 0, 1)[:, None]
    if sides.get('top'): r *= np.clip(ys / (h * frac), 0, 1)[:, None]
    return r ** 1.4


class Player:
    """One player's picture, measured: the person's box, the head, the cut sides."""
    def __init__(self, name, rgba):
        self.name = name; self.rgba = rgba; a = rgba[..., 3]
        ys, xs = np.where(a > 128); self.top = ys.min(); self.box = (xs.min(), ys.min(), xs.max(), ys.max())
        top_rows = ys < self.top + 0.12 * (ys.max() - self.top); self.head_x = float(xs[top_rows].mean())
        self.sides = cut_sides(a)

    def scaled(self, height_px, cap):
        """The picture made height_px from the top of the head to its bottom, at most cap times its size. -> (rgb, a, s)."""
        s = min(cap, height_px / max(1, self.rgba.shape[0] - self.top))
        im = self.rgba[self.top:].astype(np.float32) / 255
        im = cv2.resize(im, (max(2, int(im.shape[1] * s)), max(2, int(im.shape[0] * s))), interpolation=cv2.INTER_LANCZOS4 if s > 1 else cv2.INTER_AREA)
        im = np.clip(im, 0, 1); rgb, a = im[..., :3], im[..., 3]
        if s > 1:      # real pixels, a little crisper: no invented detail
            rgb = np.clip(rgb + (rgb - blurm(rgb, 1.2 * s)) * 0.55, 0, 1)
        pad = int(0.04 * im.shape[0]); rgb = np.pad(rgb, ((pad, 0), (pad, pad), (0, 0))); a = np.pad(a, ((pad, 0), (pad, pad)))
        return rgb, a, s, pad


def treat_floodlit(pl, height_px, colour, cap=2.4, u=1.0):
    """Concept A: the player as the light finds them. -> (lit Sprite, rim Sprite); anchor: the top of the head."""
    rgb, a, s, pad = pl.scaled(height_px, cap); h, w = a.shape
    sides = dict(pl.sides); sides['bottom'] = True
    a = a * side_ramp(a.shape, sides, 0.14)
    y = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[..., None]
    g = rgb * 0.62 + y * 0.38
    g = g * np.array([0.93, 0.98, 1.06], np.float32)
    g = np.clip((g - 0.45) * 1.22 + 0.45, 0, 1)
    fall = np.clip(1.08 - np.linspace(0, 1, h, dtype=np.float32) * 0.75, 0.25, 1.1)[:, None, None]
    g = g * fall
    b = blurm(a, 0.006 * h)
    rim_l = np.clip(a - np.roll(b, int(0.008 * h), 1), 0, 1); rim_r = np.clip(a - np.roll(b, -int(0.006 * h), 1), 0, 1)
    rim_t = np.clip(a - np.roll(b, int(0.007 * h), 0), 0, 1)
    rim = (rim_l[..., None] * np.asarray(colour) * 1.5 + rim_r[..., None] * (np.asarray(colour) * 0.25 + 0.25) + rim_t[..., None] * (np.asarray(colour) * 0.4 + 0.45))
    rim = blurm(rim, 0.0015 * h) * a[..., None] ** 0.5 * fall
    rim = rim + blurm(rim, 0.008 * h) * 0.45                     # the bloom of the edge light
    lit = sprite_from(g, a, pl.head_x * s + pad, pad)
    rs = Sprite(np.concatenate([rim, np.zeros((h, w, 1), np.float32)], 2), lit.ax, lit.ay)
    return lit, rs


def halftone(shape, pitch, value, angle=22.0):
    """Round dots on a turned grid; value 0..1 is the share of ink. -> float mask."""
    h, w = shape; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    u = (xx * c + yy * s) / pitch; v = (-xx * s + yy * c) / pitch
    d = np.sqrt((u - np.round(u)) ** 2 + (v - np.round(v)) ** 2)
    r = np.sqrt(np.clip(value, 0, 1) / math.pi)
    return np.clip((r - d) * pitch * 0.8 + 0.5, 0, 1)


def treat_print(pl, height_px, colour, shadow_col, cap=2.4, u=1.0):
    """Concept B: the player as a printed sticker: a gradient map of ink, the team colour and white, halftone in the
    shadows, a thick white edge, a hard shadow, and a halftone dissolve where the camera's frame cut the person."""
    rgb, a, s, pad = pl.scaled(height_px, cap); h, w = a.shape
    rgb = cv2.bilateralFilter(rgb, 0, 0.08, 2.0 * s)
    y = np.clip(0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2], 1e-3, 1)[..., None]
    lo, hi = np.percentile(y[a > 0.5], 2), np.percentile(y[a > 0.5], 98); yn = np.clip((y - lo) / max(0.05, hi - lo), 0, 1)
    sat = y + (rgb - y) * 1.35                                                  # the print's own colours, louder
    q = np.floor(yn * 5 + 0.5) / 5 * 0.55 + yn * 0.45                         # a screen print: few tones, the face kept
    out = np.clip(sat / y * np.maximum(q, 0.02) * (hi - lo + 0.25), 0, 1)
    out = out * 0.82 + np.asarray(colour) * 0.18 * yn                         # the team's ink over the highlights
    y = yn[..., 0]
    dots = halftone(a.shape, max(4.0, 0.0105 * h), np.clip((0.5 - y) * 1.3, 0, 0.6))
    out = out * (1 - dots[..., None] * 0.55) + INK * dots[..., None] * 0.55
    sides = dict(pl.sides)
    ramp = side_ramp(a.shape, sides, 0.16)
    dissolve = halftone(a.shape, max(5.0, 0.018 * h), ramp, 45)        # dots get smaller towards the cut
    a = a * np.where(ramp < 0.999, dissolve, 1.0)
    k1 = max(2, int(0.016 * h)); k2 = max(1, int(0.006 * h))
    white = cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k1 + 1, 2 * k1 + 1)))
    white = white * np.where(ramp < 0.999, dissolve, 1.0) if any(sides.values()) else white
    ink = cv2.dilate(white, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k2 + 1, 2 * k2 + 1)))
    pd = int(0.05 * h); H2, W2 = h + pd, w + pd
    big = np.zeros((H2, W2, 4), np.float32)
    def put(rgb_, al, dx, dy):
        rg = big[dy:dy + h, dx:dx + w]; rg[..., :3] = rg[..., :3] * (1 - al[..., None]) + rgb_ * al[..., None]; rg[..., 3] = np.maximum(rg[..., 3], al)
    sh = int(0.022 * h); put(np.asarray(shadow_col), ink, sh, sh); put(INK, ink, 0, 0); put(WHITE, white, 0, 0); put(out, a, 0, 0)
    big[..., :3] *= 1.0      # colours already premultiplied by the put order over a clear sheet
    return Sprite(big, pl.head_x * s + pad, pad)


# ---------------------------------------------------------------- the hook clip
class Hook:
    """The frames of the hook clip, decoded once to a file on disk (no batch of 4K frames in memory)."""
    def __init__(self, spec, work, need_from, need_to):
        self.spec = spec; self.hit = float(spec['hit_t'])
        probe = os.path.join(os.path.dirname(FFMPEG), 'ffprobe') if os.path.dirname(FFMPEG) else 'ffprobe'
        p = subprocess.run([probe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate', '-of', 'json', spec['file']], capture_output=True, text=True, check=True)
        st = json.loads(p.stdout)['streams'][0]; self.w, self.h = st['width'], st['height']; a, b = st['r_frame_rate'].split('/'); self.fps = float(a) / float(b)
        self.t0 = max(0.0, need_from); dur = need_to - self.t0
        os.makedirs(work, exist_ok=True); self.raw = os.path.join(work, 'hook-frames.u8')
        cmd = lock() + [FFMPEG, '-v', 'error', '-nostdin', '-y', '-ss', f'{self.t0:.4f}', '-i', spec['file'], '-t', f'{dur:.4f}', '-an', '-f', 'rawvideo', '-pix_fmt', 'bgr24', self.raw]
        subprocess.run(cmd, check=True)
        n = os.path.getsize(self.raw) // (self.w * self.h * 3); self.n = n
        self.fsize = self.w * self.h * 3
        self.audio = None
        if spec.get('audio'):
            r = subprocess.run([FFMPEG, '-v', 'error', '-nostdin', '-i', spec['file'], '-vn', '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True)
            if r.returncode == 0 and r.stdout: self.audio = np.frombuffer(r.stdout, np.float32).reshape(-1, 2).astype(np.float64)

    def at(self, t):
        """The picture at t seconds of the clip, blended between its two nearest frames. -> float32 RGB 0..1."""
        f = (t - self.t0) * self.fps; i = int(np.clip(math.floor(f), 0, self.n - 1)); j = min(self.n - 1, i + 1); k = clamp(f - i)
        a = self.read(i).astype(np.float32)
        if k > 0.02 and j != i: a = a * (1 - k) + self.read(j).astype(np.float32) * k
        return np.ascontiguousarray(a[..., ::-1]) / 255

    def read(self, i):
        return np.fromfile(self.raw, np.uint8, self.fsize, offset=i * self.fsize).reshape(self.h, self.w, 3)

    def close(self):
        try: os.remove(self.raw)
        except OSError: pass


def lock(): return os.environ['LOCK'].split() if os.environ.get('LOCK') else []


def view(img, W, H, zoom, fx, fy):
    """A window of img (h, w, 3) zoom times closer, centred on (fx, fy) of the picture (0..1), at W x H."""
    h, w = img.shape[:2]; s = max(W / w, H / h) * zoom
    cx = np.clip(fx * w, W / s / 2, w - W / s / 2); cy = np.clip(fy * h, H / s / 2, h - H / s / 2)
    M = np.array([[s, 0, W / 2 - s * cx], [0, s, H / 2 - s * cy]], np.float32)
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR if zoom < 1.4 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- the sound, made from numbers
class Mix:
    def __init__(self, dur):
        self.n = int(math.ceil(dur * SR)) + SR; self.fx = np.zeros((self.n, 2)); self.vox = np.zeros((self.n, 2)); self.hits = []; self.lines = []
        self.rng = np.random.default_rng(11)
    def add(self, sig, t, gain=1.0, pan=0.0, bus='fx'):
        sig = np.asarray(sig, np.float64)
        if sig.ndim == 1: sig = np.stack([sig * math.cos((pan + 1) * math.pi / 4) * 1.414, sig * math.sin((pan + 1) * math.pi / 4) * 1.414], 1)
        i = int(round(t * SR))
        if i < 0: sig = sig[-i:]; i = 0
        j = min(self.n, i + len(sig)); b = self.fx if bus == 'fx' else self.vox
        if j > i: b[i:j] += sig[:j - i] * gain
    def line(self, key, sig, t0, span):
        """An announcer's line: kept apart, so master() can set its level over the effects under it."""
        self.lines.append((key, t0, t0 + len(sig) / SR, span, np.asarray(sig, np.float64)))


def _t(d): return np.arange(int(d * SR)) / SR


def lowpass(x, f, order=2):
    from scipy.signal import butter, lfilter
    b, a = butter(order, min(0.99, f / (SR / 2))); return lfilter(b, a, x, axis=0)
def highpass(x, f, order=2):
    from scipy.signal import butter, lfilter
    b, a = butter(order, min(0.99, f / (SR / 2)), 'high'); return lfilter(b, a, x, axis=0)
def bandpass(x, lo, hi, order=2):
    from scipy.signal import butter, lfilter
    b, a = butter(order, [lo / (SR / 2), min(0.99, hi / (SR / 2))], 'band'); return lfilter(b, a, x, axis=0)


def noise(d, rng): return rng.standard_normal(int(d * SR))


def sub_drop(d=2.2, f0=95, f1=27):
    t = _t(d); f = f1 + (f0 - f1) * np.exp(-t * 2.6); ph = 2 * np.pi * np.cumsum(f) / SR
    return np.tanh(1.8 * np.sin(ph)) * np.exp(-t * 1.25) * np.clip(t * 60, 0, 1)


def kick(d=0.32, f0=150, f1=42, click=0.5, rng=None):
    t = _t(d); f = f1 + (f0 - f1) * np.exp(-t * 32); ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.tanh(2.2 * np.sin(ph) * np.exp(-t * 9))
    if rng is not None and click: body = body + bandpass(rng.standard_normal(len(t)), 2000, 8000) * np.exp(-t * 260) * click
    return body


def impact(rng, d=1.6, weight=1.0, metal=0.0, bright=0.5, f_metal=118.0):
    """A hit with body: a sub thump, a low noise body, a crack, and (metal > 0) a ring of inharmonic partials."""
    t = _t(d); f = 32 + 85 * np.exp(-t * 11); ph = 2 * np.pi * np.cumsum(f) / SR
    sub = np.tanh(2.6 * np.sin(ph) * np.exp(-t * 2.6)) * weight
    body = lowpass(rng.standard_normal(len(t)), 420) * np.exp(-t * 11) * 2.6 * weight
    crack = highpass(rng.standard_normal(len(t)), 2400) * np.exp(-t * 55) * 0.9 * bright
    air = bandpass(rng.standard_normal(len(t)), 3500, 14000) * np.exp(-t * 4.0) * 0.18 * bright
    s = sub + body + crack + air
    if metal:
        ring = np.zeros(len(t))
        for r, g, dk in ((1, 1, 2.2), (2.76, .55, 3.1), (5.40, .33, 4.6), (8.93, .2, 6.0), (13.3, .12, 8.5), (1.52, .4, 2.8)):
            ring += g * np.sin(2 * np.pi * f_metal * r * t + rng.uniform(0, 6)) * np.exp(-t * dk)
        s = s + ring * metal * 0.5 * np.clip(t * 400, 0, 1)
    return s


def whoosh(rng, d=0.45, up=True, lo=250, hi=5000):
    n = int(d * SR); x = rng.standard_normal(n); tt = np.linspace(0, 1, n); env = np.sin(np.pi * np.clip(tt if up else 1 - tt, 0, 1) ** (0.6 if up else 1.6)) ** 1.6
    a, b = lowpass(bandpass(x, lo, hi * 0.4), 4000), bandpass(x, hi * 0.3, hi)
    w = tt if up else 1 - tt
    return (a * (1 - w) + b * w) * env * 1.4


def riser(rng, d=1.2, f0=110, f1=880):
    """A rising swell: noise opening up, and a detuned saw climbing."""
    t = _t(d); u = t / d; x = rng.standard_normal(len(t))
    nz = (bandpass(x, 400, 2500) * (1 - u) + bandpass(x, 2500, 11000) * u) * u ** 2.2
    f = f0 * (f1 / f0) ** (u ** 1.6); ph = 2 * np.pi * np.cumsum(f) / SR
    saw = sum(np.sin(k * ph * (1 + 0.004 * k)) / k for k in range(1, 9)) * 0.35
    return (nz * 0.9 + lowpass(saw, 3000) * u ** 1.5) * np.clip((d - t) * 40, 0, 1)


def reverse_swell(rng, d=0.6):
    t = _t(d); x = highpass(rng.standard_normal(len(t)), 900); return (x * np.exp(-(d - t) * 7.0))[::1] * (t / d) ** 2


def gong(rng, d=3.2, f0=82.0):
    t = _t(d); s = np.zeros(len(t))
    for r, g, dk in ((1, 1, .9), (1.483, .7, 1.2), (1.932, .55, 1.5), (2.546, .5, 1.9), (3.12, .36, 2.4), (3.89, .3, 2.9), (4.71, .2, 3.6), (6.1, .14, 4.5)):
        bend = 1 + 0.006 * np.exp(-t * 3)
        s += g * np.sin(2 * np.pi * f0 * r * bend * t + rng.uniform(0, 6)) * np.exp(-t * dk) * (1 + 0.25 * np.sin(2 * np.pi * (0.7 + r) * t))
    strike = lowpass(rng.standard_normal(len(t)), 1800) * np.exp(-t * 30) * 1.2
    return np.tanh((s * 0.55 + strike) * 1.3)


def bell(rng, d=2.4, f0=659.25):
    """A bright struck bell (FM: a carrier, a modulator at 3.5 times, the index falling)."""
    t = _t(d); I = 4.5 * np.exp(-t * 3.0)
    s = np.sin(2 * np.pi * f0 * t + I * np.sin(2 * np.pi * f0 * 3.5 * t)) * np.exp(-t * 1.6)
    s += 0.5 * np.sin(2 * np.pi * f0 * 2.0 * t + 0.6 * I * np.sin(2 * np.pi * f0 * 1.4 * t)) * np.exp(-t * 2.6)
    s += 0.35 * np.sin(2 * np.pi * f0 * 0.5 * t) * np.exp(-t * 1.2)
    return s * np.clip(t * 2000, 0, 1)


def stamp(rng, d=0.5, f0=1500, f1=180):
    """The hit of B: a bright zap falling fast, a short kick, a snap of noise."""
    t = _t(d); f = f1 + (f0 - f1) * np.exp(-t * 45); ph = 2 * np.pi * np.cumsum(f) / SR
    zap = np.sign(np.sin(ph)) * np.exp(-t * 14) * 0.25
    snap_ = bandpass(rng.standard_normal(len(t)), 1500, 9000) * np.exp(-t * 70) * 0.9
    return lowpass(zap, 5000) + kick(d, 170, 45, 0, None) * 1.1 + snap_


def hall(x, rng, decay=1.6, mix=0.3, pre=0.02, bright=6000):
    """A stereo hall: exponentially decaying noise as the impulse response."""
    from scipy.signal import fftconvolve
    n = int(decay * SR); t = np.arange(n) / SR
    irs = [lowpass(rng.standard_normal(n), bright) * np.exp(-t * 6.9 / decay) for _ in (0, 1)]
    for ir in irs: ir[:int(pre * SR)] = 0
    x = np.asarray(x); mono = x.mean(1) if x.ndim == 2 else x
    wet = np.stack([fftconvolve(mono, ir)[:len(mono)] for ir in irs], 1); wet /= (np.abs(wet).max() + 1e-9) / (np.abs(mono).max() + 1e-9)
    dry = x if x.ndim == 2 else np.stack([x, x], 1)
    return dry + wet * mix


def kweight(x):
    from scipy.signal import lfilter
    b1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]; a1 = [1.0, -1.69065929318241, 0.73248077421585]
    b2 = [1.0, -2.0, 1.0]; a2 = [1.0, -1.99004745483398, 0.99007225036621]
    return lfilter(b2, a2, lfilter(b1, a1, x, axis=0), axis=0)


def lufs(x):
    """Integrated loudness, BS.1770-4 (400 ms blocks, 75 % overlap, the -70 LUFS and the relative gate)."""
    x = np.asarray(x, np.float64)
    if x.ndim == 1: x = np.stack([x, x], 1)
    y = kweight(x) ** 2; n = int(0.4 * SR); hop = n // 4
    if len(y) < n: return -70.0
    c = np.cumsum(np.vstack([np.zeros((1, 2)), y]), 0); idx = np.arange(0, len(y) - n + 1, hop)
    z = ((c[idx + n] - c[idx]) / n).sum(1); l = -0.691 + 10 * np.log10(z + 1e-12)
    z = z[l > -70]
    if not len(z): return -70.0
    g = -0.691 + 10 * np.log10(z.mean()) - 10; l2 = -0.691 + 10 * np.log10(z + 1e-12)
    return float(-0.691 + 10 * np.log10(z[l2 > g].mean()))


def short_lufs(x):
    """Loudness of a short piece, no gate (LUFS)."""
    x = np.asarray(x, np.float64)
    if x.ndim == 1: x = np.stack([x, x], 1)
    return float(-0.691 + 10 * np.log10((kweight(x) ** 2).mean(0).sum() + 1e-12))


def true_peak(x, over=4):
    from scipy.signal import resample_poly
    return float(np.abs(resample_poly(np.asarray(x), over, 1, axis=0)).max())


def limit(x, ceiling_db=-1.3, over=4):
    """A true-peak limiter: the gain that keeps the 4x oversampled signal under the ceiling, with 1.5 ms look-ahead."""
    from scipy.signal import resample_poly
    from scipy.ndimage import minimum_filter1d
    c = 10 ** (ceiling_db / 20); up = np.abs(resample_poly(x, over, 1, axis=0)).max(1)
    pk = up.reshape(-1, over).max(1) if len(up) % over == 0 else np.pad(up, (0, over - len(up) % over)).reshape(-1, over).max(1)
    pk = pk[:len(x)]; g = np.minimum(1.0, c / np.maximum(pk, 1e-9))
    la = int(0.0015 * SR); g = minimum_filter1d(g, 2 * la + 1)
    rel = math.exp(-1 / (0.06 * SR)); cur = 1.0; gs = np.empty_like(g)
    for i in range(len(g)):                         # instant attack (the look-ahead is in g), 60 ms release
        cur = g[i] if g[i] < cur else cur * rel + g[i] * (1 - rel); gs[i] = cur
    from scipy.ndimage import uniform_filter1d
    gs = np.minimum(gs, uniform_filter1d(gs, la))
    return x * gs[:, None]


def master(mx, target=-14.0, ceiling=-2.0, duck_db=-9.0, front_db=9.0):
    """The effects ducked under the voice, each line set front_db over the ducked effects of its own span, the sum
    brought to the target loudness (BS.1770) under a true-peak ceiling (dBTP). The ceiling is -2.0 and not -1.0: the AAC
    encoder adds about 0.4 dB of peak (measured: -1.3 here gave -0.9 in the mp4). -> (mix, fx, vox, duck gain)."""
    from scipy.ndimage import uniform_filter1d
    act = np.zeros(mx.n)
    for key, t0, t1, (s0, s1), sig in mx.lines:
        a, b = int((t0 + s0 - 0.03) * SR), int((t0 + s1 + 0.06) * SR); act[max(0, a):max(0, b)] = 1
    act = uniform_filter1d(act, int(0.04 * SR)); gain = 1 - (1 - 10 ** (duck_db / 20)) * act
    fx = mx.fx * gain[:, None]; vox = mx.vox.copy()
    for key, t0, t1, (s0, s1), sig in mx.lines:
        if t0 < 0: raise ValueError(f'the line {key!r} starts at {t0:.3f} s, before the opening: it cannot be placed')
        a, b = int((t0 + s0) * SR), int((t0 + s1) * SR); i = int(round(t0 * SR)); seg = sig[:max(0, mx.n - i)]
        lv = short_lufs(seg[int(s0 * SR):int(s1 * SR)]); lf = short_lufs(fx[a:b])
        g = 10 ** (np.clip(lf + front_db - lv, -12, 30) / 20); vox[i:i + len(seg)] += seg * g
    mix = fx + vox
    for _ in range(4):
        L = lufs(mix); k = 10 ** ((target - L) / 20); mix, fx, vox = mix * k, fx * k, vox * k
        lim = limit(mix, ceiling); r = np.divide(lim, mix, out=np.ones_like(mix), where=np.abs(mix) > 1e-9)
        mix = lim; fx = fx * r; vox = vox * r
    return mix, fx, vox, gain


def announcer(text, cache_dir=None):
    """The announcer's line: Kokoro (round_sound.announcer_line: voice am_onyx at the model's natural speed, never
    slowed or pitched). VOICE=0: a quiet stand-in so a test can run without the model. -> mono at 48 kHz, peak 1."""
    if os.environ.get('VOICE', '1') == '0':
        t = _t(0.25 + 0.07 * len(text)); return np.sin(2 * np.pi * 140 * t) * np.sin(np.pi * t / t[-1]) * 0.5
    import round_sound as RS
    cache = None
    if cache_dir:
        import hashlib; cache = os.path.join(cache_dir, 'voice-' + hashlib.md5(f'{RS.VOICE}|{RS.VOICE_SPEED}|{text}'.encode()).hexdigest()[:12] + '.wav')
    return RS.announcer_line(text, f'{HL}/models', cache)


def speech_span(v, thr=0.12):
    """(first, last) second of the spoken part of a line (its envelope over thr of the peak)."""
    from scipy.ndimage import uniform_filter1d
    e = np.sqrt(np.maximum(uniform_filter1d(np.asarray(v, np.float64) ** 2, int(0.01 * SR)), 0)); e /= e.max() + 1e-9; i = np.where(e > thr)[0]
    return (i[0] / SR, i[-1] / SR) if len(i) else (0.0, len(v) / SR)


def last_word_onset(v, lo=0.15, hi=0.7):
    """The second where the next word of a short line starts ("and Jamie!": where "Jamie" starts): the strongest rise
    of the envelope between lo and hi seconds after the speech starts, before the last 0.15 s. -> seconds from the
    line's start."""
    from scipy.ndimage import uniform_filter1d
    s0, s1 = speech_span(v); hop = int(0.01 * SR)
    e = np.sqrt(np.maximum(uniform_filter1d(np.asarray(v, np.float64) ** 2, int(0.02 * SR)), 0))[::hop]; le = np.log(e + 1e-4 * e.max())
    d = np.diff(le, prepend=le[0]); d = np.convolve(d, np.ones(3) / 3, 'same')
    a, b = int((s0 + lo) / 0.01), int(max(s0 + lo + 0.05, min(s1 - 0.15, s0 + hi)) / 0.01)
    if b <= a: return s0
    return (a + int(np.argmax(d[a:b]))) * 0.01


def check_placed(c):
    """Raise ValueError, naming the input, when a sound of concept c cannot sit with its picture: a line that would
    have to start before the opening (its words start too late in the file for the call on its frame; without a hook
    the first call of Halftone is on the first frame), or a hook whose hit comes earlier in the clip than the opening
    shows the clip before the hit. Nothing is moved to make it fit: that would put a sound away from its picture."""
    for key, t0 in sorted(c.lines.items(), key=lambda kv: kv[1]):
        if t0 < 0:
            why = ' (without a hook the first call is on the first frame: give the opening a hook)' if c.hook is None and c.name == 'B' else ''
            raise ValueError(f'{type(c).__name__}: the line "{c.say[key]}" ({key}) would have to start {-t0:.3f} s before the '
                             f'opening for its words to fall on their picture{why}')
    hk = c.m.get('hook')
    if hk and c.T.get('hit') is not None and float(hk['hit_t']) < c.T['hit']:
        raise ValueError(f'the hook {os.path.basename(hk["file"])}: its hit at {float(hk["hit_t"]):.2f} s is earlier than the '
                         f'{c.T["hit"]:.2f} s of the clip that the opening shows before the hit')


def hook_sound(c, tail, fade):
    """The hook's own sound from the picture's first frame to tail s after the hit, faded out over fade s."""
    a = c.hook.audio; i0 = int(round(c.hook_t0 * SR)); need = int((c.T['hit'] + tail) * SR)
    if i0 < 0: raise ValueError(f'the hook {os.path.basename(c.m["hook"]["file"])}: its sound would start before the clip')
    seg = a[i0:i0 + need].copy()
    if len(seg) < need: raise ValueError(f'the hook {os.path.basename(c.m["hook"]["file"])}: its sound ends {(need - len(seg)) / SR:.2f} s before the cut')
    return seg, min(len(seg), int(fade * SR))


# ---------------------------------------------------------------- shared look: camera, grain, impacts
class Look:
    def __init__(self, W, H, seed):
        self.W, self.H = W, H; self.u = min(W, H) / 1080; self.rng = np.random.default_rng(seed); self.impacts = []
        g = self.rng.standard_normal((H // 2 + 8, W // 2 + 8)).astype(np.float32); self.grain = cv2.resize(blurm(g, 0.6), (W + 16, H + 16))
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        self.vig = np.clip(1.15 - 0.42 * r ** 2, 0.35, 1)[..., None].astype(np.float32)
    def hit(self, t, power, kind=''):
        self.impacts.append((snap(t), power, kind)); return snap(t)
    def shake(self, t):
        dx = dy = rot = zoom = flash = chroma = 0.0
        for t0, p, _ in self.impacts:
            if 0 <= t - t0 < 0.7:
                k = math.exp(-(t - t0) * 9.0); a = p * k * self.u
                dx += a * 26 * math.sin((t - t0) * 97 + t0 * 3) ; dy += a * 22 * math.cos((t - t0) * 83 + t0 * 5)
                rot += p * k * 0.9 * math.sin((t - t0) * 61); zoom += p * 0.045 * math.exp(-(t - t0) * 12)
                flash = max(flash, p * 0.55 * math.exp(-(t - t0) * 20)); chroma = max(chroma, p * 9 * self.u * math.exp(-(t - t0) * 14))
        return dx, dy, rot, zoom, flash, chroma
    def camera(self, img, zoom, dx, dy, rot):
        W, H = self.W, self.H
        if abs(zoom - 1) < 1e-4 and abs(dx) < 0.05 and abs(dy) < 0.05 and abs(rot) < 1e-3: return img
        M = cv2.getRotationMatrix2D((W / 2, H / 2), rot, zoom); M[0, 2] += dx; M[1, 2] += dy
        return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    def post(self, img, t, flash, chroma, grain=0.035, vignette=True):
        if chroma > 0.6:
            c = int(round(chroma)); img = img.copy(); img[..., 2] = np.roll(img[..., 2], c, 1); img[..., 0] = np.roll(img[..., 0], -c, 1)
        if flash > 0.003: img = img + (1 - img) * min(1.0, flash)
        if vignette: img = img * self.vig
        if grain:
            ox, oy = int(self.rng.integers(0, 16)), int(self.rng.integers(0, 16)); img = img + self.grain[oy:oy + self.H, ox:ox + self.W, None] * grain
        return np.clip(img, 0, 1)


# ---------------------------------------------------------------- concept A: Floodlight
class Floodlight:
    """Concept A. All places are fractions of W and H and sizes in u (the short side / 1080), so a tall picture works."""
    name = 'A'
    def __init__(self, m, W, H, work, cache=None):
        self.m = m; self.W, self.H = W, H; self.tall = H > W; L = Look(W, H, 3); self.L = L; u = L.u; self.u = u
        self.teams = m['pairs']; self.cols = [LIME, BLUE_LIGHT]; self.rng = np.random.default_rng(5)
        self.lines = {}; self.texts = []
        # ---- the voice first: the timeline follows the lines
        say = {'when': f"{m['when'].capitalize()}!"} if m.get('when') else {}      # "Saturday night!"; no start: no line
        say.update({'venue': f"At {m['venue']}!", 'vs': 'Versus!', 'go': 'Game on!'})
        for i, p in enumerate(self.teams):
            say[f'p{i}0'] = f'{p[0]}!'
            if len(p) > 1: say[f'p{i}1'] = f'and {p[1]}!'
        self.say = say; V = {k: announcer(v, cache) for k, v in say.items()}; self.V = V
        sp = {k: speech_span(v, 0.2) for k, v in V.items()}
        T = {}; hk = m.get('hook')
        T['hit'] = snap(0.70) if hk else None
        T['cut'] = snap((T['hit'] or 0) + 0.50) if hk else 0.0
        T['l1'] = T['cut']; T['l2'] = snap(T['cut'] + 0.52)                    # bank one slams on with the cut, bank two half a second later
        if 'when' in V:
            self.line('when', T['cut'] + 0.22 - sp['when'][0], T); vs0 = T['v_when'] + sp['when'][1] + 0.12
        else: vs0 = T['l2'] + 0.10                                          # no day line: the venue comes after the second bank
        on = last_word_onset(V['venue'], 0.10, 0.42)                       # "At Blue Tree!": the slam on the venue's first word
        T['venue'] = snap(vs0 + on); self.line('venue', T['venue'] - on + 0.02, T)
        T['venue_out'] = snap(max(T['venue'] + 0.95, T['v_venue'] + sp['venue'][1] + 0.15))
        t = T['venue_out'] + 0.16
        for i in (0, 1):
            if i == 1:
                T['vs'] = snap(t + 0.12); self.line('vs', T['vs'] + 0.10 - sp['vs'][0], T); t = max(T['vs'] + 0.75, T['v_vs'] + sp['vs'][1] + 0.08)
                T['b_in'] = snap(t)
            T[f'p{i}0'] = snap(t + 0.05); self.line(f'p{i}0', T[f'p{i}0'] + 0.05 - sp[f'p{i}0'][0], T)
            t = T[f'v_p{i}0'] + sp[f'p{i}0'][1] + 0.04
            if f'p{i}1' in V:
                on = last_word_onset(V[f'p{i}1']); T[f'p{i}1'] = snap(max(t + on, T[f'p{i}0'] + 0.55)); self.line(f'p{i}1', T[f'p{i}1'] - on + 0.03, T)
                t = T[f'v_p{i}1'] + sp[f'p{i}1'][1] + 0.12
            else: t += 0.25
        T['face'] = snap(t + 0.05); T['go'] = snap(T['face'] + 0.90); self.line('go', T['go'] + 0.12 - sp['go'][0], T)
        T['end_hit'] = snap(max(T['go'] + 0.72, T['v_go'] + sp['go'][1] + 0.02)); T['end'] = T['end_hit'] + 2 / FPS
        self.T = T; self.dur = T['end']
        for k, p in (('hit', 1.0), ('cut', 1.1), ('l2', 0.35), ('venue', 0.9), ('p00', 0.75), ('p01', 0.75), ('vs', 1.35), ('p10', 0.75), ('p11', 0.75), ('go', 1.4), ('end_hit', 1.0)):
            if T.get(k) is not None: L.hit(T[k], p, k)
        # ---- the hook
        self.hook = None
        if hk:
            h0 = hk['hit_t'] - T['hit']; self.hook_t0 = h0
            self.hook = Hook(hk, work, h0 - 0.05, hk['hit_t'] + 0.5 * 0.35 + 0.2)
            self.plate = self.make_plate(self.hook.at(h0))
        else:
            self.plate = np.zeros((H, W, 3), np.float32) + INK * 0.6
        # ---- type: at most 0.82 of the width, so a slam's overshoot and the slow push stay inside the safe area
        tw = W * 0.82
        wt = m.get('when')
        self.s_when = steel_text(wt, fit_size(wt, 92 * u, tw, 'SemiBold', 0.5), STEEL, INK, weight='SemiBold', track=0.5) if 'when' in say else None
        vt = m['venue'].upper(); self.s_venue = steel_text(vt, fit_size(vt, (260 if not self.tall else 200) * u, tw), STEEL, INK)
        dt = m['date'].upper(); self.s_date = flat_text(dt, fit_size(dt, 50 * u, tw, 'SemiBold', 0.35), LIME, 'SemiBold', 0.35)
        self.s_vs = steel_text('VS', 420 * u if not self.tall else 340 * u, np.array([1.0, 0.98, 0.9]), INK, weight='ExtraBoldItalic', track=0.0)
        go = 'GAME ON'; self.s_go = steel_text(go, fit_size(go, 300 * u, tw, 'ExtraBoldItalic'), np.array([1.0, 1.0, 0.95]), INK, weight='ExtraBoldItalic')
        self.s_go_glow = Sprite(np.concatenate([np.stack([blurm(self.s_go.a[..., 3], 30 * u)] * 3, 2) * LIME, np.zeros(self.s_go.a.shape[:2] + (1,), np.float32)], 2))
        self.names = {}
        for i, p in enumerate(self.teams):
            for j, n in enumerate(p):
                s = fit_size(n.upper(), (190 if len(p) > 1 else 240) * u, (W * (0.40 if len(p) > 1 else 0.8)) if not self.tall else W * 0.8)
                self.names[n] = steel_text(n.upper(), s, STEEL * 0.82 + self.cols[i] * 0.25, INK)
        # ---- lights
        self.flare = radial(int(520 * u), np.array([1.0, 0.97, 0.9]), 3.0); self.flare_l = streak(1500 * u, 22 * u, np.array([0.75, 0.9, 1.0]))
        self.beam_w = beam(1500 * u, 30 * u, 760 * u, np.array([0.55, 0.58, 0.62]))
        self.beam_c = [beam(1400 * u, 26 * u, 700 * u, c * 0.75) for c in self.cols]
        self.ring = radial(int(900 * u), np.array([1.0, 1.0, 1.0]), ring=(0.86, 0.05))
        self.spark = streak(60 * u, 7 * u, np.array([1.0, 0.85, 0.5])); self.mote = radial(int(10 * u) | 1, np.array([0.8, 0.85, 0.9]), 1.5)
        hz = self.rng.standard_normal((H // 24 + 2, W // 24 + 2)).astype(np.float32); hz = cv2.resize(blurm(hz, 2.5), (W * 2, H)); self.haze = np.clip(0.55 + hz * 0.9, 0, 1.4)[..., None]
        self.motes = np.c_[self.rng.uniform(0, W, 160), self.rng.uniform(0, H, 160), self.rng.uniform(0.3, 1, 160), self.rng.uniform(-1, 1, 160)]
        self.sparks = []
        for k in ('venue', 'vs', 'go'): self.sparks += self.make_sparks(T[k], 90 if k != 'venue' else 50, k)
        # ---- the players
        self.P = {}
        full_h = H * (0.92 if not self.tall else 0.50); face_h = H * (0.70 if not self.tall else 0.40)
        for i, p in enumerate(self.teams):
            for n in p:
                pl = Player(n, load_cutout(m['players'][n]['pictures'][0]))
                self.P[n] = {'pl': pl, 'full': treat_floodlit(pl, full_h, self.cols[i], u=u)}
        self.face_s = face_h / full_h                                      # the face-off draws the same sprite smaller
        self.rec_text = {}

    def line(self, key, t_file, T):
        self.lines[key] = t_file; T[f'v_{key}'] = t_file

    def make_plate(self, frame):
        """The venue in the dark: the hook's first picture, cold, blurred a little, nearly black."""
        im = cv2.resize(frame, (self.W, self.H), interpolation=cv2.INTER_AREA)
        y = im.mean(2, keepdims=True); im = (im * 0.35 + y * 0.65) * np.array([0.82, 0.95, 1.12], np.float32)
        im = cv2.resize(blurm(cv2.resize(im, (self.W // 8, self.H // 8), interpolation=cv2.INTER_AREA), 2.2), (self.W, self.H), interpolation=cv2.INTER_CUBIC)
        return (im * 0.75).astype(np.float32)

    def make_sparks(self, t0, n, kind):
        W, H, u = self.W, self.H, self.u; out = []
        cx, cy = (W / 2, H * (0.47 if kind != 'go' else 0.52))
        for _ in range(n):
            a = self.rng.uniform(0, 2 * math.pi) if kind != 'venue' else self.rng.uniform(math.pi * 1.05, math.pi * 1.95)
            sp = self.rng.uniform(600, 2600) * u; x0 = cx + self.rng.uniform(-0.25, 0.25) * W * (1 if kind != 'vs' else 0.3)
            out.append((t0, x0, cy + self.rng.uniform(-60, 60) * u, sp * math.cos(a), sp * math.sin(a) - 500 * u, self.rng.uniform(0.35, 0.9)))
        return out

    # ---- layout: where each player stands, by scene; functions of W and H
    def slots(self, team, scene):
        W, H, tall = self.W, self.H, self.tall; n = len(self.teams[team])
        if scene == 'full':
            if tall: return [(W * x, H * 0.10) for x in ((0.30, 0.72) if n > 1 else (0.5,))]
            return [(W * x, H * 0.05) for x in ((0.31, 0.71) if n > 1 else (0.5,))]
        if tall: return [(W * x, H * (0.06 if team == 0 else 0.53)) for x in ((0.30, 0.72) if n > 1 else (0.5,))]
        base = (0.15, 0.36) if team == 0 else (0.64, 0.85)
        return [(W * x, H * 0.20) for x in (base if n > 1 else ((base[0] + base[1]) / 2,))]

    def frame(self, t):
        T, W, H, u, L = self.T, self.W, self.H, self.u, self.L
        dx, dy, rot, zp, flash, chroma = L.shake(t)
        if self.hook is not None and t < T['cut']:
            img = self.hook_frame(t)
            return np.clip(L.post(L.camera(img, 1 + zp * 0.6, dx, dy, rot), t, flash, chroma * 0.6, 0.02, False), 0, 1)
        cv = self.arena(t)
        if t < T['venue_out'] + 0.25: self.scene_venue(cv, t)
        if T['venue_out'] - 0.05 <= t < T['face'] + 0.2: self.scene_pair(cv, t, 0)
        if T.get('b_in', 1e9) - 0.2 <= t < T['face'] + 0.2: self.scene_pair(cv, t, 1)
        if T['vs'] <= t < T['face']: self.scene_vs(cv, t)
        if t >= T['face']: self.scene_face(cv, t)
        self.draw_sparks(cv, t)
        z = 1.0 + 0.035 * clamp((t - T['cut']) / max(0.1, T['venue_out'] - T['cut'])) + zp
        if t >= T['face']: z += 0.06 * e_io((t - T['face']) / (T['go'] - T['face']))
        if t >= T['end_hit']: z += 0.22 * e_out((t - T['end_hit']) / (2 / FPS))
        img = L.camera(cv, z, dx, dy, rot)
        if t >= T['end_hit']: flash = max(flash, 0.35)
        return L.post(img, t, flash, chroma)

    def hook_frame(self, t):
        T, hk = self.T, self.m['hook']; fx, fy = hk['focus']
        if t <= T['hit']: st = self.hook_t0 + t; z = 1.0 + 0.38 * e_io(t / T['hit'])
        else:
            k = (t - T['hit']); st = hk['hit_t'] + k * 0.35; z = 1.38 + 0.30 * e_out(k / 0.12) + 0.10 * k
        img = view(self.hook.at(st), self.W, self.H, z, 0.5 + (fx - 0.5) * clamp(t / T['hit']), 0.5 + (fy - 0.5) * clamp(t / T['hit']))
        if t > T['hit']:      # the light goes out: cold, dark, the hitter's edge in lime
            k = clamp((t - T['hit']) / (T['cut'] - T['hit']))
            y = img.mean(2, keepdims=True); grade = np.clip(y * 1.2, 0, 1) ** 1.6 * STEEL * 1.1 + np.clip(y - 0.75, 0, 1) * 2.2 * LIME
            img = img * (1 - 0.85 * e_out(k * 1.4)) + grade * 0.85 * e_out(k * 1.4); img *= 1 - 0.55 * k ** 2
        return img.astype(np.float32)

    def arena(self, t):
        T, W, H, u = self.T, self.W, self.H, self.u
        lit = 0.08 + 0.10 * e_out((t - T['l1']) / 0.3) * (t >= T['l1']) + 0.10 * e_out((t - T['l2']) / 0.3) * (t >= T['l2'])
        if t >= T['l1'] and t < T['l1'] + 0.18: lit *= 0.6 + 0.4 * (int((t - T['l1']) * 60) % 2)           # the lamp catches
        cv = self.plate * (lit / 0.18) * 0.30; cv = cv.copy()
        # beams from two lamps above; they swing a little; the haze drifts through them
        sw = math.sin(t * 0.9) * 6
        for side, tl in ((0, T['l1']), (1, T['l2'])):
            if t < tl: continue
            k = e_out((t - tl) / 0.25) * (0.55 + 0.45 * (int((t - tl) * 60) % 2) if t < tl + 0.15 else 1)
            x = W * (0.18 if side == 0 else 0.82); ang = (-24 if side == 0 else 24) + (sw if side == 0 else -sw)
            if t < T['venue_out']: col = self.beam_w                  # white for the venue, the team's light for a pair
            elif t < T['b_in'] - 0.1: col = self.beam_c[0]
            elif t < T['face']: col = self.beam_c[1]
            else: col = self.beam_c[side]
            draw(cv, col, x, -H * 0.04, 1.0, ang, 0.75 * k, 'add')
            draw(cv, self.flare, x, -H * 0.02, 1.0, 0, 0.9 * k, 'add'); draw(cv, self.flare_l, x, H * 0.0, 1.0, 0, 0.6 * k, 'add')
        off = int((t * 60 * u) % W); hz = self.haze[:, off:off + W]
        cv *= (0.65 + 0.35 * hz)
        # motes in the light
        for x, y, b, ph in self.motes:
            yy = (y + t * 25 * u * b) % H; xx = x + math.sin(t * 0.8 + ph * 5) * 30 * u
            if t > T['l1']: draw(cv, self.mote, xx, yy, 0.6 + b, 0, 0.25 * b, 'add')
        # floor glow
        return cv

    def put_text(self, cv, key, sp, x, y, s=1.0, alpha=1.0, blur=(0, 0), mode='over', rest=False):
        rec = [] if rest else None; draw(cv, sp, x, y, s, 0, alpha, mode, blur, rec=rec)
        if rest and rec: self.rec_text.setdefault(key, rec[0])

    def scene_venue(self, cv, t):
        T, W, H, u = self.T, self.W, self.H, self.u
        ty = H * (0.40 if not self.tall else 0.42)
        out = e_in((t - T['venue_out']) / 0.22)
        if self.s_when is not None and t >= T['v_when']:                   # the day line, then it rises over the venue
            k = e_out((t - T['v_when'] - 0.06) / 0.5)
            s = (1.12 - 0.12 * k) * (1 + 2.2 * out)
            yk = e_out((t - T['venue']) / 0.18) if t >= T['venue'] else 0
            self.put_text(cv, 'when', self.s_when, W / 2, ty - (170 * u) * yk, s, k * (1 - out), rest=(k > 0.99 and yk > 0.99 and out == 0))
        if t >= T['venue'] - 0.10:
            k = (t - T['venue'] + 0.10) / 0.10
            s = 1.7 - 0.7 * e_in(k) if k < 1 else 1 + 0.035 * math.exp(-(t - T['venue']) * 8) * math.cos((t - T['venue']) * 34) + 0.03 * (t - T['venue'])
            s *= 1 + 3.0 * out; a = clamp(k * 2) * (1 - out)
            self.put_text(cv, 'venue', self.s_venue, W / 2, ty + 40 * u, s, a, blur=(0, 0), rest=(k >= 1 and t > T['venue'] + 0.25 and out == 0))
            # the light sweep across the steel
            sw = (t - T['venue'] - 0.15) / 0.65
            if 0 < sw < 1: self.sweep(cv, self.s_venue, W / 2, ty + 40 * u, s, sw)
            if t >= T['venue'] + 0.30:
                kd = e_out((t - T['venue'] - 0.30) / 0.35); d = self.s_date; cw = int(d.w * kd)
                if cw > 2:
                    part = Sprite(d.a[:, d.w // 2 - cw // 2:d.w // 2 + cw // 2 + 1], None, None)
                    self.put_text(cv, 'date', part, W / 2, ty + 40 * u + self.s_venue.h * 0.55 * s + 30 * u, 1.0 + 2 * out, 1 - out, rest=(kd > 0.99 and out == 0))

    def sweep(self, cv, sp, x, y, s, k):
        a = sp.a[..., 3]; h, w = a.shape; xx = np.arange(w, dtype=np.float32)[None, :]; yy = np.arange(h, dtype=np.float32)[:, None]
        pos = -0.3 * w + k * 1.6 * w; band = np.exp(-(((xx + yy * 0.5) - pos) / (0.10 * w)) ** 2) * a
        draw(cv, Sprite(np.concatenate([np.stack([band] * 3, 2) * 0.45, np.zeros((h, w, 1), np.float32)], 2)), x, y, s, 0, 1.0, 'add')

    def scene_pair(self, cv, t, team):
        T, W, H, u = self.T, self.W, self.H, self.u; p = self.teams[team]
        end = T['vs'] if team == 0 else T['face']
        out_d = 0.18 if team == 0 else 0.07                                         # pair b clears in two frames, so the face-off lands clean
        if t >= end + out_d: return
        # pair a leaves at VS (pushed to the left half and dimmed), pair b leaves at the face-off
        gone = e_in((t - end) / out_d) if t >= end else 0
        for j, n in enumerate(p):
            t_in = T[f'p{team}{j}']; P = self.P[n]; lit, rim = P['full']
            if t < t_in - 0.20: continue
            x, y = self.slots(team, 'full')[j]
            k = (t - t_in + 0.20) / 0.20                                            # rises out of the dark, lands on the hit
            yy = y + (1 - e_back(k, 1.4)) * H * 0.75 if k < 1 else y + math.sin((t - t_in) * 2) * 3 * u
            vy = 0 if k >= 1 else H * 0.75 * 3 * (1 - k) ** 2 / 0.20 / FPS
            s = 1.0 + 0.03 * clamp((t - t_in) / 1.5)
            fill = 0.06 + 0.94 * e_io((t - t_in - 0.06) / 0.45)
            xg = x + gone * W * 0.6 * (-1 if team == 0 else 1)        # pair a is blown out to the left, pair b to the right
            al = 1 - gone
            draw(cv, lit, xg, yy, s, 0, al, 'over', (0, vy * 0.6), mul=np.full(3, fill, np.float32))
            draw(cv, rim, xg, yy, s, 0, al * (0.9 + 0.5 * math.exp(-max(0, t - t_in) * 4)), 'add', (0, vy * 0.6))
            if t >= t_in:
                kn = (t - t_in) / 0.09; nm = self.names[n]
                ns = 1.45 - 0.45 * e_in(kn) if kn < 1 else 1 + 0.02 * (t - t_in)
                ny = H * (0.81 if not self.tall else 0.84)
                self.put_text(cv, f'name-{n}', nm, x, ny, ns * (1 + gone), clamp(kn * 2) * al, rest=(kn > 2 and gone == 0))
                if 0.12 < t - t_in < 0.7: self.sweep(cv, nm, x, ny, ns, (t - t_in - 0.12) / 0.58)

    def scene_vs(self, cv, t):
        T, W, H, u = self.T, self.W, self.H, self.u; k = (t - T['vs']) / 0.09
        out = e_in((t - T['b_in']) / 0.16) if t >= T['b_in'] else 0
        if t >= T['face']: out = 0; base = 0.62; y = H * 0.48
        else: base = 1.0; y = H * 0.47
        if t < T['b_in'] + 0.16 or t >= T['face']:
            s = (4.5 - 3.5 * e_in(k) if k < 1 else 1 + 0.05 * math.exp(-(t - T['vs']) * 7) * math.cos((t - T['vs']) * 30) + 0.04 * (t - T['vs'])) * base
            if t >= T['face']:
                s = base * (1 + 0.02 * math.sin(t * 9)); out = e_in((t - T['go'] + 0.08) / 0.08) if t >= T['go'] - 0.08 else 0
            self.put_text(cv, 'vs', self.s_vs, W / 2, y, s * (1 + out * 2), clamp(k * 3) * (1 - out), rest=(k > 3 and out == 0 and t < T['face']))
            r = (t - T['vs']) / 0.45
            if 0 < r < 1 and t < T['face']:
                draw(cv, self.ring, W / 2, y, 0.2 + 2.6 * e_out(r), 0, 1.2 * (1 - r), 'add')
                draw(cv, self.flare, W / 2, y, 2.5 * (1 - r) + 0.5, 0, 0.8 * (1 - r), 'add')

    def scene_face(self, cv, t):
        T, W, H, u = self.T, self.W, self.H, self.u; k = e_out((t - T['face']) / 0.22)
        # the seam: a live crack of light between the two pairs
        pts = []; n = 26; rng = np.random.default_rng(int(t * FPS))
        for i in range(n + 1):
            yy = H * i / n; xx = W / 2 + (yy - H / 2) * (0.18 if not self.tall else 0) + rng.uniform(-14, 14) * u
            pts.append((xx, yy))
        if self.tall: pts = [(W * i / n, H / 2 + rng.uniform(-14, 14) * u) for i in range(n + 1)]
        m = np.zeros((H, W), np.float32); cv2.polylines(m, [np.int32(pts)], False, 1.0, max(2, int(5 * u)), cv2.LINE_AA)
        glow = blurm(m, 18 * u) * 2.5 + m
        cv += glow[..., None] * (WHITE * 0.6 + 0.2 * (LIME + BLUE_LIGHT))[None, None, :] * k * (0.7 + 0.3 * math.sin(t * 40))
        for team in (0, 1):
            for j, n in enumerate(self.teams[team]):
                lit, rim = self.P[n]['full']; x, y = self.slots(team, 'face')[j]
                sx = (1 - k) * W * 0.5 * (-1 if team == 0 else 1)
                s = self.face_s * (1.0 + 0.04 * clamp((t - T['face']) / 1.2))
                draw(cv, lit, x + sx, y, s, 0, 1, 'over', (abs(sx) * 0.15, 0), mul=np.full(3, 0.85, np.float32))
                draw(cv, rim, x + sx, y, s, 0, 1.1, 'add')
        self.scene_vs(cv, t)
        if t >= T['go'] - 0.08:
            kg = (t - T['go'] + 0.08) / 0.08
            yy = np.arange(H, dtype=np.float32); band = np.exp(-((yy - H * 0.5) / (H * 0.16)) ** 2)[:, None, None] * 0.6 * clamp(kg * 2)
            cv *= 1 - band                                                    # a dark band, so the call reads over the four players
            s = 2.6 - 1.6 * e_in(kg) if kg < 1 else 1 + 0.04 * math.exp(-(t - T['go']) * 8) * math.cos((t - T['go']) * 36) + 0.05 * (t - T['go'])
            y = H * 0.50
            draw(cv, self.s_go_glow, W / 2, y, s, 0, 0.8 + 0.4 * math.sin(t * 30), 'add')
            self.put_text(cv, 'go', self.s_go, W / 2, y, s, clamp(kg * 3), rest=(kg > 2.5 and t < T['end_hit']))
            r = (t - T['go']) / 0.5
            if 0 < r < 1: draw(cv, self.ring, W / 2, y, 0.3 + 3.2 * e_out(r), 0, 1.3 * (1 - r), 'add')

    def draw_sparks(self, cv, t):
        g = 2200 * self.u
        for t0, x0, y0, vx, vy, life in self.sparks:
            a = t - t0
            if a < 0 or a > life: continue
            x = x0 + vx * a; y = y0 + vy * a + 0.5 * g * a * a; vyy = vy + g * a
            ang = math.degrees(math.atan2(vyy, vx)); f = 1 - a / life
            draw(cv, self.spark, x, y, 0.6 + 0.8 * f, ang, 1.4 * f, 'add')

    # ---- the sound of A
    def sound(self):
        check_placed(self); T = self.T; mx = Mix(self.dur); r = mx.rng
        if self.hook is not None and self.hook.audio is not None:
            seg, nf = hook_sound(self, 0.12, 0.10)
            seg[-nf:] *= np.linspace(1, 0, nf)[:, None] ** 2
            pk = np.abs(seg).max() + 1e-9; mx.add(seg / pk * 0.5, 0.0)
        if T['hit'] is not None:
            mx.add(impact(r, 1.4, 1.0, 0.0, 1.0), T['hit'], 0.9); mx.add(reverse_swell(r, T['cut'] - T['hit'] - 0.06), T['hit'] + 0.02, 0.35)   # it stops 40 ms before the cut: a gap, so the cut hits
        mx.add(impact(r, 2.0, 1.2, 0.8, 0.6, 96), T['cut'], 1.0); mx.add(sub_drop(2.6), T['cut'], 0.9)
        for k in ('l1', 'l2'):
            tc = _t(0.12); clack = highpass(r.standard_normal(len(tc)), 1500) * np.exp(-tc * 90) + np.sin(2 * np.pi * 2300 * tc) * np.exp(-tc * 60) * 0.4
            mx.add(clack, T[k], 0.9, -0.6 if k == 'l1' else 0.6)              # the switch of a floodlight bank: a hard clack
            hum = np.sin(2 * np.pi * 100 * _t(0.5)) * np.exp(-_t(0.5) * 6) * 0.3; mx.add(kick(0.3, 90, 40, 0.8, r) * 0.7 + np.pad(hum, (0, max(0, int(0.3 * SR) - len(hum))))[:int(0.3 * SR)], T[k], 0.8, -0.6 if k == 'l1' else 0.6)
        mx.add(riser(r, 0.55, 200, 900), T['venue'] - 0.55, 0.35)
        mx.add(impact(r, 2.0, 1.1, 1.0, 0.7, 128), T['venue'], 1.0)
        mx.add(whoosh(r, 0.4, True), T['venue_out'] - 0.25, 0.7)
        for i in (0, 1):
            for j in (0, 1):
                k = f'p{i}{j}'
                if k not in T: continue
                mx.add(whoosh(r, 0.25, True, 150, 3000), T[k] - 0.22, 0.5, -0.4 if j == 0 else 0.4)
                mx.add(impact(r, 1.3, 1.0, 0.45, 0.6, 150 if i == 0 else 112), T[k], 0.85, -0.25 if j == 0 else 0.25)
        mx.add(riser(r, 0.75, 90, 1200), T['vs'] - 0.75, 0.5)
        mx.add(impact(r, 2.6, 1.5, 1.2, 1.0, 74), T['vs'], 1.15)
        mx.add(whoosh(r, 0.35, False), T['b_in'] - 0.1, 0.6)
        mx.add(riser(r, T['go'] - T['face'], 70, 1400), T['face'], 0.55)
        mx.add(gong(r, 3.0, 78), T['go'], 0.85); mx.add(impact(r, 2.2, 1.5, 0.6, 1.0, 74), T['go'], 1.1)
        mx.add(impact(r, 0.6, 1.2, 0.0, 1.0), T['end_hit'], 1.0)
        # the pulse: a deep kick on every beat at 100 BPM from the cut to GAME ON, a drone that opens up
        b = 0.6; tt = T['cut'] + b
        while tt < T['go'] - 0.1:
            if all(abs(tt - T[k]) > 0.12 for k in ('venue', 'vs', 'p00', 'p01', 'p10', 'p11') if k in T): mx.add(kick(0.35, 120, 38, 0.2, r), snap(tt), 0.55)
            tt += b if tt < T['face'] else b / 2
        d = T['go'] - T['cut']; t_ = _t(d); ph = 2 * np.pi * 55 * t_
        drone = sum(np.sin(k * ph * (1 + 0.003 * k)) / k for k in range(1, 7)); drone = lowpass(drone, 160) + lowpass(drone, 600) * (t_ / d) ** 2
        mx.add(drone * np.clip(t_ * 2, 0, 1) * 0.22, T['cut'])
        fx = hall(mx.fx, r, 1.9, 0.22); mx.fx = fx[:mx.n]
        for key, t0 in self.lines.items():
            v = self.V[key]; mx.line(key, hall(np.stack([v, v], 1), r, 1.6, 0.18, 0.03, 5000), t0, speech_span(v))
        return mx


# ---------------------------------------------------------------- concept B: Halftone
class Halftone:
    name = 'B'
    BPM = 150
    def __init__(self, m, W, H, work, cache=None):
        self.m = m; self.W, self.H = W, H; self.tall = H > W; L = Look(W, H, 8); self.L = L; u = L.u; self.u = u
        self.teams = m['pairs']; self.cols = [LIME, BLUE]; self.rng = np.random.default_rng(9); self.rec_text = {}
        b = 60 / self.BPM; self.b = b
        say = ([('when', f"{m['when'].capitalize()}!")] if m.get('when') else []) + [('venue', f"{m['venue']}!")]
        for i, p in enumerate(self.teams):
            if i == 1: say.append(('vs', 'Versus!'))
            for j, n in enumerate(p): say.append((f'p{i}{j}', f'{n}!'))
        say.append(('go', 'Game on!')); self.say = dict(say)
        self.V = {k: announcer(v, cache) for k, v in say}; sp = {k: speech_span(v, 0.2) for k, v in self.V.items()}
        hk = m.get('hook'); T = {}; T['hit'] = snap(0.66) if hk else None; t0 = T['hit'] if hk else -b
        beat = lambda k: snap(t0 + k * b)
        T['cut'] = beat(1); self.lines = {}; k = 1; self.cuts = []
        for key, _ in say:                      # one call on a beat, then a hard cut on the next beat, then the next call
            if key == 'go': continue
            T[key] = beat(k); self.lines[key] = T[key] + 0.06 - sp[key][0]
            adv = max(2, int(math.ceil((sp[key][1] - sp[key][0] + 0.02) / b)))
            self.cuts.append(beat(k + 1)); k += adv
        T['face'] = beat(k); k += 2                                         # the face-off: two beats of riser
        T['go'] = beat(k); self.lines['go'] = T['go'] + 0.06 - sp['go'][0]
        T['end_hit'] = beat(k + 2); T['end'] = T['end_hit'] + 2 / FPS
        self.T = T; self.dur = T['end']; self.beatk = k
        if hk:
            for i, p in enumerate((1.0, 0.7, 0.7)): L.hit(T['hit'] + i * b / 4, p, 'stutter')
        for key in self.V: L.hit(T[key], 1.2 if key in ('vs', 'go') else 0.8, key)
        for c in self.cuts: L.hit(c, 0.35, 'cut')
        L.hit(T['face'], 0.6, 'face'); L.hit(T['end_hit'], 1.0, 'end')
        self.hook = None
        if hk:
            self.hook_t0 = hk['hit_t'] - T['hit']; self.hook = Hook(hk, work, self.hook_t0 - 0.05, hk['hit_t'] + 0.1)
        tw = W * 0.80
        wt = m.get('when')
        self.s_when = flat_text(wt, fit_size(wt, 400 * u, W * 0.80, 'ExtraBoldItalic'), INK, 'ExtraBoldItalic', 0.0) if 'when' in self.V else None
        vt = m['venue'].upper().split(); self.venue_words = vt
        self.s_vw = [flat_text(w_, fit_size(w_, 330 * u, tw, 'ExtraBoldItalic'), WHITE if i % 2 == 0 else LIME, 'ExtraBoldItalic', 0.0, INK, 0.05, INK, (0.05, 0.06)) for i, w_ in enumerate(vt)]
        if len(self.s_vw) > 2:
            s = fit_size(m['venue'].upper(), 300 * u, tw, 'ExtraBoldItalic'); self.s_vw = [flat_text(m['venue'].upper(), s, WHITE, 'ExtraBoldItalic', 0.0, INK, 0.05, INK)]
        dt = m['date'].upper(); self.s_date = flat_text(dt, fit_size(dt, 64 * u, W * 0.6, 'ExtraBold', 0.18), LIME, 'ExtraBold', 0.18)
        self.s_vs = flat_text('VS', 470 * u, WHITE, 'ExtraBoldItalic', 0.0, INK, 0.07, INK, (0.06, 0.07))
        self.s_go = [flat_text(w_, fit_size('GAME ON', 380 * u, tw * 0.5, 'ExtraBoldItalic'), c, 'ExtraBoldItalic', 0.0, INK, 0.06, INK, (0.05, 0.06)) for w_, c in (('GAME', LIME), ('ON', WHITE))]
        self.go_ink = [sp.ink() for sp in self.s_go]
        self.names = {}; self.bg_names = {}
        for i, p in enumerate(self.teams):
            for n in p:
                s = fit_size(n.upper(), 250 * u, W * (0.46 if not self.tall else 0.8), 'ExtraBoldItalic')
                self.names[n] = flat_text(n.upper(), s, WHITE, 'ExtraBoldItalic', 0.0, INK, 0.06, INK, (0.05, 0.06))
                big = (' ' + n.upper()) * 4; self.bg_names[n] = stroke_text(big, 560 * u, INK if i == 0 else WHITE, 0.022, 'ExtraBoldItalic', 0.0)
        self.dots = {}
        for nm in ('lime',):
            self.dots[nm] = halftone((H + int(80 * u), W + int(80 * u)), 26 * u, np.tile(np.linspace(0.02, 0.32, W + int(80 * u), dtype=np.float32)[None, :], (H + int(80 * u), 1)), 30)
        self.P = {}
        full_h = H * (0.98 if not self.tall else 0.55); half_h = H * (0.86 if not self.tall else 0.45); face_h = H * (0.62 if not self.tall else 0.36)
        for i, p in enumerate(self.teams):
            for n in p:
                pics = m['players'][n]['pictures']; pl = Player(n, load_cutout(pics[1] if len(pics) > 1 else pics[0]))
                sh = BLUE if i == 0 else LIME
                self.P[n] = {'full': treat_print(pl, full_h, self.cols[i], sh, u=u), 'half': treat_print(pl, half_h, self.cols[i], sh, u=u), 'face': treat_print(pl, face_h, self.cols[i], sh, u=u)}
        self.burst = self.make_burst(int(1500 * u))

    def make_burst(self, size):
        n = 18; pts = []
        for i in range(2 * n):
            a = math.pi * i / n; r = size / 2 * (1.0 if i % 2 == 0 else 0.62)
            pts.append((size / 2 + r * math.cos(a), size / 2 + r * math.sin(a)))
        m = np.zeros((size, size), np.uint8); cv2.fillPoly(m, [np.int32(pts)], 255, cv2.LINE_AA); a = m.astype(np.float32) / 255
        k = max(2, size // 90); inner = cv2.erode(a, np.ones((k, k), np.uint8))
        rgb = np.where(inner[..., None] > 0.5, WHITE, INK).astype(np.float32)
        return Sprite(np.concatenate([rgb * a[..., None], a[..., None]], 2))

    def field(self, colour, dots, t, dark=0.18, ang=0):
        W, H, u = self.W, self.H, self.u; cv = np.empty((H, W, 3), np.float32); cv[:] = colour
        o = int((t * 70 * u) % (26 * u * 2)); d = self.dots['lime'][o:o + H, o:o + W]
        if ang: d = d[:, ::-1]
        cv *= (1 - d[..., None] * dark); return cv

    def speed_lines(self, cv, t, cx, cy, colour, n=46, alpha=0.9, seed=0):
        W, H, u = self.W, self.H, self.u; rng = np.random.default_rng(seed + int(t * FPS)); m = np.zeros((H, W), np.uint8)
        for i in range(n):
            a = rng.uniform(0, 2 * math.pi); r0 = rng.uniform(0.28, 0.45) * max(W, H); r1 = max(W, H) * 1.1; w = rng.uniform(0.006, 0.02) * H
            p = [(cx + r0 * math.cos(a), cy + r0 * math.sin(a)), (cx + r1 * math.cos(a - w / r1), cy + r1 * math.sin(a - w / r1)), (cx + r1 * math.cos(a + w / r1), cy + r1 * math.sin(a + w / r1))]
            cv2.fillPoly(m, [np.int32(p)], 255, cv2.LINE_AA)
        a = m[..., None].astype(np.float32) / 255 * alpha; cv *= 1 - a; cv += a * colour

    def sticker(self, cv, n, kind, x, y, s=1.0, blur=(0, 0), alpha=1.0):
        draw(cv, self.P[n][kind], x, y, s, 0, alpha, 'over', blur)

    def put_text(self, cv, key, sp, x, y, s=1.0, rot=0.0, alpha=1.0, rest=False, blur=(0, 0)):
        rec = [] if rest else None; draw(cv, sp, x, y, s, rot, alpha, 'over', blur, rec=rec)
        if rest and rec: self.rec_text.setdefault(key, rec[0])

    def variant(self, t):
        """True when the last beat event before t is a cut (not a call): the picture then shows its second framing."""
        ev = [(v, 0) for k, v in self.T.items() if k in self.V] + [(c, 1) for c in self.cuts]
        ev = [e for e in ev if e[0] <= t + 1e-6]
        return bool(ev) and max(ev)[1] == 1

    def slam(self, t, t0, d=0.07, big=1.5):
        k = (t - t0) / d
        return (big - (big - 1) * e_in(k)) if k < 1 else 1 + 0.03 * math.exp(-(t - t0) * 10) * math.cos((t - t0) * 40) + 0.04 * (t - t0)

    def frame(self, t):
        T, W, H, u, L, b = self.T, self.W, self.H, self.u, self.L, self.b
        dx, dy, rot, zp, flash, chroma = L.shake(t)
        if self.hook is not None and t < T['cut']: cv = self.hook_frame(t)
        elif 'when' in T and t < T['venue']: cv = self.sc_when(t)
        elif t < T['p00']: cv = self.sc_venue(t)
        elif t < T['vs']: cv = self.sc_pair(t, 0)
        elif t < T['p10']: cv = self.sc_vs(t)
        elif t < T['face']: cv = self.sc_pair(t, 1)
        elif t < T['go']: cv = self.sc_face(t)
        else: cv = self.sc_go(t)
        z = 1 + zp + 0.025 * ((t - T['cut']) % (2 * b)) / (2 * b) + (0.18 * e_out((t - T['end_hit']) / (2 / FPS)) if t >= T['end_hit'] else 0)
        img = L.camera(cv, z, dx, dy, rot)
        if t >= T['end_hit']: flash = 0.0
        return L.post(img, t, flash * 0.8, chroma, 0.02, False)

    def hook_frame(self, t):
        T, hk, b = self.T, self.m['hook'], self.b; fx, fy = hk['focus']
        if t < T['hit']:
            img = view(self.hook.at(self.hook_t0 + t), self.W, self.H, 1.0 + 0.32 * e_io(t / T['hit']), 0.5 + (fx - 0.5) * t / T['hit'], 0.5 + (fy - 0.5) * t / T['hit'])
            return img.astype(np.float32)
        k = min(3, int((t - T['hit']) / (b / 4))); z = (1.32, 1.65, 2.05, 2.05)[k]
        img = view(self.hook.at(hk['hit_t'] + 0.004 * k), self.W, self.H, z + 0.08 * ((t - T['hit']) % (b / 4)) / (b / 4), fx, fy).astype(np.float32)
        if k >= 1:                         # print it: a gradient map of the picture in the house colours, halftone in the dark
            y = np.clip(img.mean(2) * 1.15, 0, 1)
            c0, c1, c2 = (INK, LIME * 0.6, LIME) if k == 1 else (INK, BLUE, WHITE)
            g = np.where(y[..., None] < 0.5, c0 + (c1 - c0) * (y[..., None] / 0.5), c1 + (c2 - c1) * ((y[..., None] - 0.5) / 0.5))
            dots = halftone(y.shape, 14 * self.u, np.clip(0.55 - y, 0, 0.5) * 1.2, 30)
            img = (g * (1 - dots[..., None] * 0.6) + INK * dots[..., None] * 0.6).astype(np.float32)
        if k >= 2: self.speed_lines(img, t, self.W * 0.5, self.H * 0.42, INK if k == 2 else WHITE, 40, 0.9)
        return img

    def sc_when(self, t):
        """The day line ("SATURDAY NIGHT"), only when the match JSON has a start time."""
        T, W, H, u = self.T, self.W, self.H, self.u; inv = self.variant(t)
        cv = self.field(INK if inv else LIME, 'lime', t, 0.25)
        sp = self.s_when if not inv else self.s_when_inv()
        s = self.slam(t, T['when']) * (1.03 if inv else 1.0); x = W / 2 + (-1 if inv else 1) * 50 * u * (t - T['when'])
        self.put_text(cv, 'when' + ('-cut' if inv else ''), sp, x, H * 0.5, s, -3 if inv else 0, rest=(t > T['when'] + 0.15 and (not inv or t > max(c for c in self.cuts if c <= t) + 0.1)))
        bar_w = W * 0.9 * e_out((t - T['when']) / 0.12); fill_poly(cv, [(W / 2 - bar_w / 2, H * 0.70), (W / 2 + bar_w / 2, H * 0.70), (W / 2 + bar_w / 2 - 20 * u, H * 0.73), (W / 2 - bar_w / 2 - 20 * u, H * 0.73)], LIME if inv else INK)
        return cv

    def s_when_inv(self):
        if not hasattr(self, '_winv'): w_ = self.m['when']; self._winv = flat_text(w_, fit_size(w_, 400 * self.u, self.W * 0.80, 'ExtraBoldItalic'), LIME, 'ExtraBoldItalic', 0.0)
        return self._winv

    def sc_venue(self, t):
        T, W, H, u = self.T, self.W, self.H, self.u; inv = self.variant(t)
        cv = self.field(BLUE, 'blue', t, 0.30)
        if inv: self.speed_lines(cv, t, W / 2, H * 0.45, BLUE * 0.6 + INK * 0.4, 36, 0.8, 3)
        n = len(self.s_vw); s = self.slam(t, T['venue']) * (1.06 if inv else 1)
        for i, sp in enumerate(self.s_vw):
            y = H * (0.42 if n == 1 else (0.30 + 0.30 * i)); x = W / 2 + (1 if i % 2 else -1) * 50 * u * (t - T['venue']) * (2 if inv else 1)
            self.put_text(cv, f'venue{i}', sp, x, y, s, -4 + (2 if inv else 0), rest=(t > T['venue'] + 0.15 and not inv))
        k = e_out((t - T['venue'] - 0.10) / 0.14); ty = H * 0.85; dw = self.s_date.w * 0.5 + 40 * u; x = W / 2 + (1 - k) * W * 0.8 - 30 * u * (t - T['venue'])
        if k > 0:
            fill_poly(cv, [(x - dw, ty - 52 * u), (x + dw + 24 * u, ty - 52 * u), (x + dw, ty + 52 * u), (x - dw - 24 * u, ty + 52 * u)], INK)
            self.put_text(cv, 'date', self.s_date, x, ty, 1.0, 0, rest=(k > 0.99 and not inv))
        return cv

    def sc_pair(self, t, team):
        T, W, H, u = self.T, self.W, self.H, self.u; p = self.teams[team]; col = self.cols[team]
        cv = self.field(col, 'lime', t, 0.22 if team == 0 else 0.30, team)
        two = len(p) > 1 and t >= T[f'p{team}1']
        bg = self.bg_names[p[1] if two else p[0]]; off = ((t - T[f'p{team}0']) * 420 * u) % (bg.w / 4)
        for r, yy in enumerate((0.25, 0.75) if not self.tall else (0.2, 0.5, 0.8)):
            draw(cv, bg, W / 2 + (off if r % 2 else -off), H * yy, 1.0, -6, 0.35 if team == 0 else 0.25)
        zc = 1.12 if self.variant(t) else 1.0
        if not two:
            n = p[0]; k = (t - T[f'p{team}0']) / 0.10; x0 = W * (0.36 if not self.tall else 0.5)
            x = x0 + (1 - e_out(k)) * W * 0.7 * (1 if team == 0 else -1); vx = (W * 0.7 * 3 * (1 - clamp(k)) ** 2 / 0.10 / FPS) if k < 1 else 0
            self.sticker(cv, n, 'full', x, H * 0.04 - (zc - 1) * H * 0.3, zc, (vx * 0.7, 0))
            self.name_plate(cv, n, W * (0.72 if not self.tall else 0.5), H * (0.78 if not self.tall else 0.86), T[f'p{team}0'], t, team)
        else:
            n0, n1 = p; k = (t - T[f'p{team}1']) / 0.10
            # a diagonal split: the first player on the left, the second slams in on the right
            fill_poly(cv, [(W * 0.56, 0), (W, 0), (W, H), (W * 0.44, H)], col * 0.75 + INK * 0.25, e_out(k * 1.5))
            self.sticker(cv, n0, 'half', W * 0.25, H * 0.10 - (zc - 1) * H * 0.2, zc)
            x = W * 0.73 + (1 - e_out(k)) * W * 0.6 * (1 if team == 0 else -1); vx = (W * 0.6 * 3 * (1 - clamp(k)) ** 2 / 0.10 / FPS) if k < 1 else 0
            self.sticker(cv, n1, 'half', x, H * 0.10 - (zc - 1) * H * 0.2, zc, (vx * 0.7, 0))
            fill_poly(cv, [(W * 0.555, 0), (W * 0.575, 0), (W * 0.455, H), (W * 0.435, H)], WHITE, e_out(k * 2))
            self.name_plate(cv, n0, W * 0.25, H * 0.86, T[f'p{team}0'], t, team, small=True)
            self.name_plate(cv, n1, W * 0.75, H * 0.86, T[f'p{team}1'], t, team, small=True)
        return cv

    def name_plate(self, cv, n, x, y, t0, t, team, small=False):
        sp = self.names[n]; s = self.slam(t, t0, 0.06, 1.6) * (0.62 if small else 1.0)
        self.put_text(cv, f'name-{n}' + ('-s' if small else ''), sp, x, y, s, -5, rest=(t > t0 + 0.12))

    def sc_vs(self, t):
        T, W, H, u = self.T, self.W, self.H, self.u; cv = np.empty((H, W, 3), np.float32)
        k = e_out((t - T['vs']) / 0.08); cv[:] = LIME; xs = W * 0.5
        zig = [(xs + (60 if i % 2 else -60) * u * k + (i / 14 - 0.5) * W * 0.12, H * i / 14) for i in range(15)]
        fill_poly(cv, zig + [(W, H), (W, 0)], BLUE)
        o = int((t * 70 * u) % (52 * u)); d = self.dots['lime'][o:o + H, o:o + W]; cv *= (1 - d[..., None] * 0.25)
        for team in (0, 1):
            for j, n in enumerate(self.teams[team]):
                x = W * ((0.11, 0.28) if team == 0 else (0.72, 0.89))[j if len(self.teams[team]) > 1 else 0]
                sx = (1 - e_out((t - T['vs']) / 0.15)) * W * 0.5 * (-1 if team == 0 else 1)
                self.sticker(cv, n, 'face', x + sx, H * 0.28, 1.0)
        rr = (t - T['vs']) * 40
        draw(cv, self.burst, W / 2, H * 0.47, self.slam(t, T['vs'], 0.06, 0.3) * 0.50, rr, 1.0)
        self.put_text(cv, 'vs', self.s_vs, W / 2, H * 0.47, self.slam(t, T['vs'], 0.07, 2.6), -8, rest=(t > T['vs'] + 0.15))
        return cv

    def sc_face(self, t):
        T, W, H, u, b = self.T, self.W, self.H, self.u, self.b; cv = np.empty((H, W, 3), np.float32)
        step = int((t - T['face']) / (b / 2)); inv = step % 2 == 1
        cv[:] = LIME if not inv else INK
        zig = [(W * 0.5 + (40 if i % 2 else -40) * u + (i / 14 - 0.5) * W * 0.12, H * i / 14) for i in range(15)]
        fill_poly(cv, zig + [(W, H), (W, 0)], BLUE if not inv else WHITE)
        self.speed_lines(cv, t, W / 2, H * 0.47, INK if not inv else LIME, 30, 0.35, 7)
        zz = 1 + 0.05 * step
        for team in (0, 1):
            for j, n in enumerate(self.teams[team]):
                x = W * ((0.14, 0.34) if team == 0 else (0.66, 0.86))[j if len(self.teams[team]) > 1 else 0]
                self.sticker(cv, n, 'face', W / 2 + (x - W / 2) * zz, H * 0.22, zz)
        draw(cv, self.burst, W / 2, H * 0.5, 0.42 + 0.03 * math.sin(t * 20), (t - T['face']) * 60, 1.0)
        self.put_text(cv, 'vs-small', self.s_vs, W / 2, H * 0.5, 0.55, -8)
        return cv

    def sc_go(self, t):
        T, W, H, u, b = self.T, self.W, self.H, self.u, self.b; cv = np.empty((H, W, 3), np.float32)
        last = t >= T['end_hit']                                     # the last hit: the colours swap, a hard cut to play
        cv[:] = LIME if last else INK
        self.speed_lines(cv, t, W / 2, H * 0.5, INK if last else LIME * 0.9, 60, 0.9, 11)
        draw(cv, self.burst if not last else self.burst_ink(), W / 2, H * 0.5, 0.95 + 0.05 * math.sin(t * 25), (t - T['go']) * 90, 1.0)
        g, o = self.s_go; s = self.slam(t, T['go'], 0.06, 2.2); s2 = self.slam(t, T['go'], 0.08, 2.6)
        gi, oi = self.go_ink; gw, ow = (gi[2] - gi[0]) * s, (oi[2] - oi[0]) * s2; gap = 0.06 * g.h; tot = gw + ow + gap
        xg = W / 2 - tot / 2 - (gi[0] - g.ax) * s; xo = W / 2 + tot / 2 - (oi[2] - o.ax) * s2
        self.put_text(cv, 'go-1', g, xg, H * 0.5, s, -7, rest=(t > T['go'] + 0.15 and not last))
        self.put_text(cv, 'go-2', o, xo, H * 0.5, s2, -7, rest=(t > T['go'] + 0.15 and not last))
        return cv

    def burst_ink(self):
        if not hasattr(self, '_bink'):
            a = self.burst.a.copy(); al = a[..., 3:4]; rgb = a[..., :3] / np.maximum(al, 1e-4)
            rgb = np.where(rgb.mean(2, keepdims=True) > 0.5, INK, WHITE); self._bink = Sprite(np.concatenate([rgb * al, al], 2))
        return self._bink

    def sound(self):
        check_placed(self); T, b = self.T, self.b; mx = Mix(self.dur); r = mx.rng
        if self.hook is not None and self.hook.audio is not None:
            seg, nf = hook_sound(self, 0.08, 0.06)
            seg[-nf:] *= np.linspace(1, 0, nf)[:, None]; mx.add(seg / (np.abs(seg).max() + 1e-9) * 0.5, 0.0)
        if T['hit'] is not None:
            for i in range(3): mx.add(stamp(r, 0.35, 2200 - 400 * i, 200) * (1.0 - 0.2 * i), T['hit'] + i * b / 4, 0.9)
            mx.add(impact(r, 1.0, 0.9, 0, 1.0), T['hit'], 0.8); mx.add(riser(r, T['cut'] - T['hit'], 300, 2400), T['hit'], 0.4)
        # the groove: four on the floor, an off-beat sub bass, sixteenth hats; it starts on the cut and stops on GAME ON
        notes = [55.0, 55.0, 43.65, 49.0]; k = 0; tt = T['cut']
        while tt < T['go'] - 0.02:
            mx.add(kick(0.34, 160, 40, 0.6, r), snap(tt), 0.75)
            f = notes[(k // 4) % 4]; d = b / 2 * 0.9; t_ = _t(d); ph = 2 * np.pi * f * t_
            bass = np.tanh(1.6 * sum(np.sin(h * ph) / h for h in range(1, 6))) * np.exp(-t_ * 3) * np.clip(t_ * 200, 0, 1) * np.clip((d - t_) * 60, 0, 1)
            mx.add(lowpass(bass, 260), tt + b / 2, 0.55)
            for h in range(4):
                hh = highpass(r.standard_normal(int(0.04 * SR)), 7000) * np.exp(-_t(0.04) * 120); mx.add(hh, tt + h * b / 4, 0.10 if h % 2 else 0.05, 0.3 * (1 if h % 2 else -1))
            if k % 2 == 1: mx.add(bandpass(r.standard_normal(int(0.2 * SR)), 900, 6000) * np.exp(-_t(0.2) * 22), tt, 0.35)
            if T['face'] <= tt: mx.add(kick(0.2, 200, 60, 0.4, r), tt + b / 2, 0.4)
            tt += b; k += 1
        for key in self.V:
            mx.add(stamp(r, 0.5, 1800, 160), T[key], 0.9 if key not in ('vs', 'go') else 1.1, 0.0)
            if key in ('vs', 'go'): mx.add(impact(r, 1.8, 1.3, 0.4, 1.0, 140), T[key], 1.0)
            mx.add(whoosh(r, 0.18, True, 300, 7000), T[key] - 0.16, 0.45, -0.5 if key.endswith('1') else 0.5)
        for c in self.cuts: mx.add(stamp(r, 0.25, 3000, 600) * 0.5, c, 0.5)
        mx.add(riser(r, T['go'] - T['face'], 220, 2600), T['face'], 0.5)
        mx.add(bell(r, 2.4, 659.25), T['go'], 0.55); mx.add(bell(r, 2.4, 987.77), T['go'] + 0.004, 0.25)
        mx.add(stamp(r, 0.5, 2600, 120) + impact(r, 0.5, 1.0, 0, 1.0), T['end_hit'], 1.0)
        fx = hall(mx.fx, r, 0.7, 0.12, 0.01, 8000); mx.fx = fx[:mx.n]
        for key, t0 in self.lines.items():
            v = self.V[key]; mx.line(key, hall(np.stack([v, v], 1), r, 0.6, 0.10, 0.01, 7000), t0, speech_span(v))
        return mx


CONCEPTS = {'A': Floodlight, 'B': Halftone}


# ---------------------------------------------------------------- render, sheet, checks
def to_u8(img):
    """An RGB float picture -> BGR uint8 (ffmpeg's bgr24 and OpenCV)."""
    return np.ascontiguousarray((np.clip(img[..., ::-1], 0, 1) * 255 + 0.5).astype(np.uint8))


def _part(path):
    """A temporary name beside path, with the same extension (so ffmpeg and OpenCV know the format)."""
    root, ext = os.path.splitext(path); return f'{root}.part-{os.getpid()}{ext}'


def _probe_counts(path):
    """(video frames, has audio) of a finished file, from its container (ffprobe)."""
    probe = os.path.join(os.path.dirname(FFMPEG), 'ffprobe') if os.path.dirname(FFMPEG) else 'ffprobe'
    r = subprocess.run([probe, '-v', 'error', '-show_entries', 'stream=codec_type,nb_frames', '-of', 'json', path], capture_output=True, text=True)
    if r.returncode: return 0, False
    st = json.loads(r.stdout or '{}').get('streams', [])
    v = next((x for x in st if x.get('codec_type') == 'video'), {}); a = any(x.get('codec_type') == 'audio' for x in st)
    try: return int(v.get('nb_frames') or 0), a
    except ValueError: return 0, a


def render(c, out, sheet=None, cover=None, cover_t=None, report=None, enc_extra=()):
    """Draw every frame of concept c and pipe it to ffmpeg with its sound. -> a report dict.
    Every file is written under a temporary name beside its final one and renamed only when the whole render, its
    checks and a count of the finished file (every frame, and a sound track) have succeeded. On any failure ffmpeg is
    stopped and the temporary files are removed: no half opening is ever at `out` (an older file there stays)."""
    t_start = time.time(); W, H = c.W, c.H; n = int(round(c.dur * FPS))
    mx = c.sound(); mix, fx, vox, duck = master(mx)
    mix = mix[:int(round(n / FPS * SR))]; mix[-int(0.004 * SR):] *= np.linspace(1, 0, int(0.004 * SR))[:, None]
    tmp = {k: _part(v) for k, v in (('out', out), ('sheet', sheet), ('cover', cover), ('report', report)) if v}
    wav = tmp['out'] + '.f32'; enc = None
    try:
        mix.astype(np.float32).tofile(wav)
        sheet_t = list(np.linspace(0.25, c.dur - 1 / FPS, 12)) if sheet else []
        sheet_f = [int(round(t * FPS)) for t in sheet_t]; sheet_imgs = {}
        cover_f = int(round(cover_t * FPS)) if cover_t is not None else None
        enc = subprocess.Popen(lock() + [FFMPEG, '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', '30000/1001', '-i', '-',
                               '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', wav, '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'libx264', '-preset', 'medium', '-crf', '16',
                               '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-c:a', 'aac', '-b:a', '256k',
                               '-shortest', '-movflags', '+faststart', *enc_extra, tmp['out']], stdin=subprocess.PIPE)
        small = []; last = None
        for i in range(n):
            f = to_u8(c.frame(i / FPS)); enc.stdin.write(f.tobytes())
            sm = cv2.resize(f, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32); small.append(sm)
            if i in sheet_f: sheet_imgs[i] = cv2.resize(f, (1280, 720), interpolation=cv2.INTER_AREA)
            if i == cover_f and cover: cv2.imwrite(tmp['cover'], cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 92])
            if i == n - 1: last = f
        enc.stdin.close(); enc.wait()
        if enc.returncode: raise RuntimeError(f'ffmpeg failed (exit {enc.returncode})')
        frames, audio = _probe_counts(tmp['out'])
        if not n - 1 <= frames <= n or not audio:          # -shortest can end the picture one frame early, on the sound's last AAC frame
            raise RuntimeError(f'the finished file has {frames} of {n} frames{"" if audio else " and no sound"}')
        if cover and cover_f is not None and not os.path.exists(tmp['cover']): raise RuntimeError(f'no frame at the cover time {cover_t} s')
        secs = time.time() - t_start
        if sheet:
            tiles = []
            for i in sheet_f:
                im = sheet_imgs[i].copy(); lab = f'{i / FPS:5.2f} s'
                cv2.rectangle(im, (0, 0), (190, 52), (0, 0, 0), -1); cv2.putText(im, lab, (10, 38), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 2, cv2.LINE_AA); tiles.append(im)
            cv2.imwrite(tmp['sheet'], np.vstack([np.hstack(tiles[r * 4:r * 4 + 4]) for r in range(3)]), [cv2.IMWRITE_JPEG_QUALITY, 88])
        rep = checks(c, mx, mix, fx, vox, small, last, secs)
        if report:
            with open(tmp['report'], 'w') as f: json.dump(rep, f, indent=1, default=float)
        for k in ('sheet', 'cover', 'report', 'out'):                  # the opening itself last
            if k in tmp and os.path.exists(tmp[k]): os.replace(tmp[k], {'out': out, 'sheet': sheet, 'cover': cover, 'report': report}[k])
        return rep
    except BaseException:
        if enc is not None and enc.poll() is None:
            enc.kill(); enc.wait()
        for v in tmp.values():
            if os.path.exists(v): os.remove(v)
        raise
    finally:
        if enc is not None and enc.stdin and not enc.stdin.closed:
            try: enc.stdin.close()
            except OSError: pass
        if os.path.exists(wav): os.remove(wav)


def still_spans(small, fps=FPS, thr=0.6, longest=0.7):
    """Spans where the picture does not move: the mean change between two frames (160x90, 0..255) under thr for
    longer than `longest` seconds. -> (list of (t0, t1), the per-frame change)."""
    d = [0.0] + [float(np.abs(small[i] - small[i - 1]).mean()) for i in range(1, len(small))]
    spans = []; s = None
    for i, v in enumerate(d):
        if v < thr and i > 0:
            s = i - 1 if s is None else s
        else:
            if s is not None and (i - 1 - s) / fps > longest: spans.append((s / fps, (i - 1) / fps))
            s = None
    if s is not None and (len(d) - 1 - s) / fps > longest: spans.append((s / fps, (len(d) - 1) / fps))
    return spans, d


def onset_near(x, t, win=0.1):
    """The time of the sharpest rise of the sound within win seconds of t (5 ms envelope over 120 Hz, rise in dB). -> seconds."""
    from scipy.ndimage import uniform_filter1d
    # high-passed at 120 Hz first: a sub sine at 30 to 60 Hz ripples a 5 ms envelope and reads as false onsets
    i0, i1 = int(max(0, (t - win) * SR)), int(min(len(x), (t + win) * SR)); w0 = max(0, i0 - int(0.05 * SR))   # 50 ms to settle the filter
    y = highpass(np.asarray(x[w0:i1], np.float64), 120)[i0 - w0:]
    seg = np.abs(y).max(1) if y.ndim == 2 else np.abs(y)
    e = np.sqrt(np.maximum(uniform_filter1d(seg ** 2, int(0.005 * SR)), 0))
    edb = 20 * np.log10(e[::48] + 1e-4 * (e.max() + 1e-12)); d = edb[3:] - edb[:-3]   # the steepest rise in dB over 3 ms:
    return (i0 + int(np.argmax(d)) * 48) / SR                                          # a loud tail's noise does not win


def checks(c, mx, mix, fx, vox, small, last, secs):
    W, H = c.W, c.H; rep = {'concept': c.name, 'seconds': round(c.dur, 3), 'frames': len(small), 'render_s': round(secs, 1)}
    spans, d = still_spans(small); rep['still_spans_over_0.7s'] = spans; rep['min_motion'] = round(float(np.min(d[1:])), 3)
    longest = 0; run = 0
    for v in d[1:]:
        run = run + 1 if v < 0.6 else 0; longest = max(longest, run)
    rep['longest_still_s'] = round(longest / FPS, 3)
    rep['lufs'] = round(lufs(mix), 2); rep['true_peak_dbtp'] = round(20 * math.log10(true_peak(mix) + 1e-12), 2)
    lines = []
    for key, t0, t1, (s0, s1), _ in mx.lines:
        a, b = int((t0 + s0) * SR), int((t0 + s1) * SR)
        lv, lf = short_lufs(vox[a:b]), short_lufs(fx[a:b])
        lines.append({'line': c.say[key], 'from_s': round(t0 + s0, 2), 'to_s': round(t0 + s1, 2), 'voice_lufs': round(lv, 1), 'rest_lufs': round(lf, 1), 'voice_over_rest_db': round(lv - lf, 1)})
    rep['lines'] = lines
    hits = []
    for t0, p, kind in c.L.impacts:
        if t0 >= c.dur: continue
        o = onset_near(fx, t0, 0.06); hits.append({'kind': kind, 'picture_s': round(t0, 3), 'frame': int(round(t0 * FPS)), 'sound_onset_s': round(o, 3), 'off_ms': round((o - t0) * 1000, 1)})
    rep['impacts'] = hits; rep['impacts_within_one_frame'] = sum(abs(h['off_ms']) <= 1000 / FPS for h in hits)
    rep['last_frame_mean'] = round(float(last.mean()), 1); rep['last_frame_vs_previous'] = round(d[-1], 2)
    safe = (0.05 * W, 0.05 * H, 0.95 * W, 0.95 * H); boxes = {}
    for k, (x0, y0, x1, y1) in c.rec_text.items():
        boxes[k] = {'box': [int(x0), int(y0), int(x1), int(y1)], 'inside_safe': bool(x0 >= safe[0] - 2 and y0 >= safe[1] - 2 and x1 <= safe[2] + 2 and y1 <= safe[3] + 2)}
    rep['text'] = boxes; rep['words'] = {'venue': c.m['venue'], 'names': [n for p in c.teams for n in p]}
    rep['times'] = {k: (round(v, 3) if v is not None else None) for k, v in c.T.items()}
    return rep


def stills(c, ts, out):
    tiles = [cv2.resize(to_u8(c.frame(t)), (960, int(960 * c.H / c.W)), interpolation=cv2.INTER_AREA) for t in ts]
    for im, t in zip(tiles, ts): cv2.putText(im, f'{t:.2f}', (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 255), 2)
    cols = 3 if len(tiles) > 4 else len(tiles)
    while len(tiles) % cols: tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(out, np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]), [cv2.IMWRITE_JPEG_QUALITY, 88])


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('match'); ap.add_argument('concept', choices=sorted(CONCEPTS)); ap.add_argument('out')
    ap.add_argument('--sheet'); ap.add_argument('--cover'); ap.add_argument('--cover-at', type=float); ap.add_argument('--report'); ap.add_argument('--stills', nargs='*', type=float)
    a = ap.parse_args(argv); W, H = (int(v) for v in os.environ.get('SIZE', '3840x2160').split('x'))
    m = load(a.match); work = os.environ.get('WORK') or os.path.join(os.path.dirname(os.path.abspath(a.out)), 'work')
    c = CONCEPTS[a.concept](m, W, H, work, os.path.join(work, 'voice'))
    try:
        if a.stills is not None:
            stills(c, a.stills or list(np.linspace(0, c.dur - 1 / FPS, 12)), a.out); print(json.dumps({k: (round(v, 3) if v is not None else None) for k, v in c.T.items()})); return
        ct = a.cover_at if a.cover_at is not None else c.T['go'] + 0.25
        rep = render(c, a.out, a.sheet, a.cover, ct, a.report); print(json.dumps(rep, indent=1, default=float))
    finally:
        if c.hook is not None: c.hook.close()


if __name__ == '__main__':
    main(sys.argv[1:])
