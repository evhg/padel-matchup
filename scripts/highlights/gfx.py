"""Broadcast graphics for the highlight reel: cards, lower thirds, name tags. Kicksmash colours, Barlow Condensed."""
import bisect, math, os, numpy as np, cv2, unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import honest, script_fonts as SF

S = os.environ.get('HL_HOME') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # models/, fonts/ and match/ live here
LIME, INK, BLUE, WHITE = (200, 241, 53), (20, 22, 26), (27, 79, 216), (255, 255, 255)
W, H = 1920, 1080
_fonts = {}
# The reel can be K times as large (SCALE: 2 gives 3840x2160). Every number in this file stays a design number (the
# 1920x1080 picture, or 1080x1920). When K is not 1, the font, the canvas and the pen multiply by K: a graphic is
# drawn sharp at its final size, not enlarged afterwards. K is 1 until reel_scale() is called (build.py, render.py and
# versus.py call it).
K = 1
def reel_scale():
    """Read SCALE, the one place that does. -> K (an int when it is whole)."""
    global K
    k = float(os.environ.get('SCALE') or 1); K = int(k) if k == int(k) else k; _fonts.clear()
    return K
class _Font:
    """A font K times as large that measures in design units."""
    def __init__(self, size, weight): self.size = size; self.real = ImageFont.truetype(f'{S}/fonts/BarlowCondensed-{weight}.ttf', int(round(size * K)))
    def getbbox(self, s): return tuple(v / K for v in self.real.getbbox(s))
    def getlength(self, s): return self.real.getlength(s) / K
class _Pen:
    """ImageDraw in design units on a canvas K times as large. A box covers whole design pixels, so two boxes that
    touch in the design still touch."""
    def __init__(self, im): self.d = ImageDraw.Draw(im)
    def _box(self, b): return (b[0] * K, b[1] * K, (b[2] + 1) * K - 1, (b[3] + 1) * K - 1)
    def rectangle(self, box, fill=None): self.d.rectangle(self._box(box), fill=fill)
    def rounded_rectangle(self, box, radius, fill=None, outline=None, width=1): self.d.rounded_rectangle(self._box(box), radius * K, fill=fill, outline=outline, width=int(round(width * K)))
    def polygon(self, pts, fill=None): self.d.polygon([(x * K, y * K) for x, y in pts], fill=fill)
    def ellipse(self, box, fill=None): self.d.ellipse(self._box(box), fill=fill)
    def text(self, xy, s, font=None, fill=None): self.d.text((xy[0] * K, xy[1] * K), s, font=font.real, fill=fill)
def _pen(im): return ImageDraw.Draw(im) if K == 1 else _Pen(im)
def _sheet(mode, size, colour):
    """An empty canvas of this design size, and its pen."""
    im = Image.new(mode, (int(round(size[0] * K)), int(round(size[1] * K))), colour); return im, _pen(im)
def _over(rgb):
    """A picture of the design size as the canvas, and its pen."""
    im = Image.fromarray(rgb)
    if K != 1: im = im.resize((int(round(im.width * K)), int(round(im.height * K))), Image.BICUBIC)
    return im, _pen(im)
def font(size, weight='ExtraBold'):
    k = (size, weight)
    if k not in _fonts: _fonts[k] = ImageFont.truetype(f'{S}/fonts/BarlowCondensed-{weight}.ttf', size) if K == 1 else _Font(size, weight)
    return _fonts[k]

def text_w(s, f): return f.getbbox(s)[2]

def tracked(d, xy, s, f, fill, spacing=0):
    """Text with letter spacing."""
    x, y = xy
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill); x += f.getlength(ch) + spacing
    return x

def tracked_w(s, f, spacing): return sum(f.getlength(ch) + spacing for ch in s) - spacing

def rgba_to_bgra(im):
    a = np.array(im); return a[:, :, [2, 1, 0, 3]]

def blit(frame, bgra, x, y, alpha=1.0):
    """Alpha-blend a BGRA image onto a BGR frame at (x, y), clipped."""
    h, w = bgra.shape[:2]
    x0, y0 = max(0, x), max(0, y); x1, y1 = min(frame.shape[1], x + w), min(frame.shape[0], y + h)
    if x1 <= x0 or y1 <= y0: return
    src = bgra[y0 - y:y1 - y, x0 - x:x1 - x]
    a = (src[:, :, 3:4].astype(np.float32) / 255.0) * alpha
    dst = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (dst * (1 - a) + src[:, :, :3].astype(np.float32) * a).astype(np.uint8)

GREY, NEUTRAL = (96, 102, 112), (200, 205, 212)      # no pair: a filled tag, a line or a word on a dark ground
def of_team(team, a, b, none):
    """The colour of a pair: a for team 0, b for team 1. Any other value is a pair that nobody is sure of: never the colour of one of the two."""
    return a if team == 0 else b if team == 1 else none

def name_tag(name, team, tip=None):
    """A small pill that floats over a player's head: lime for one pair, blue for the other, grey when the pair is not sure; a pointer below, `tip` px from its
    left side (None: in the middle). It is 60 px wide or more: a name of one letter has room for its pointer too."""
    f = font(34, 'ExtraBold'); s = name.upper()
    tw = int(tracked_w(s, f, 1.5)); pad = 14; h = 46; w = max(tw + 2 * pad, 60)
    im, d = _sheet('RGBA', (w, h + 12), (0, 0, 0, 0))
    bg, fg = of_team(team, (LIME, INK), (BLUE, WHITE), (GREY, WHITE))
    d.rounded_rectangle((0, 0, w - 1, h - 1), 8, fill=bg + (255,))
    cx = w // 2 if tip is None else min(max(tip, 18), w - 18)
    d.polygon([(cx - 9, h - 1), (cx + 9, h - 1), (cx, h + 10)], fill=bg + (255,))
    tracked(d, ((w - tw) // 2, 1), s, f, fg + (255,), 1.5)
    return rgba_to_bgra(im)

def speech(text, team, width=26):
    """What a player says, as a white bubble over the head with a pointer below, in up to three lines."""
    import textwrap
    f = font(46, 'SemiBold'); lines = textwrap.wrap(text, width)[:3]; pad = 22; lh = 56
    tw = max(int(text_w(s, f)) for s in lines); w, h = tw + 2 * pad, lh * len(lines) + 2 * pad - 8
    im, d = _sheet('RGBA', (w, h + 16), (0, 0, 0, 0))
    edge = of_team(team, LIME, BLUE, NEUTRAL)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 14, fill=(255, 255, 255, 245), outline=edge + (255,), width=4)
    cx = w // 2; d.polygon([(cx - 12, h - 3), (cx + 12, h - 3), (cx, h + 14)], fill=(255, 255, 255, 245))
    for i, s in enumerate(lines): d.text((pad, pad - 8 + i * lh), s, font=f, fill=INK + (255,))
    return rgba_to_bgra(im)

def lower_third(title, sub=None, col=LIME):
    """Bottom-left: a bar in the colour, the title on ink, a smaller line under it."""
    f1, f2 = font(64, 'ExtraBold'), font(34, 'SemiBold')
    t = title.upper(); w1 = int(tracked_w(t, f1, 2)); w2 = int(tracked_w(sub.upper(), f2, 2)) if sub else 0
    w = max(w1, w2) + 64; h = 86 + (48 if sub else 0)
    im, d = _sheet('RGBA', (w + 14, h), (0, 0, 0, 0))
    d.rectangle((0, 0, 13, h - 1), fill=tuple(col) + (255,))
    d.rectangle((14, 0, w + 13, h - 1), fill=INK + (235,))
    tracked(d, (40, 4), t, f1, WHITE + (255,), 2)
    if sub: tracked(d, (40, 82), sub.upper(), f2, tuple(col) + (255,), 2)
    return rgba_to_bgra(im)

def badge(text, bg=LIME, fg=INK, size=40):
    f = font(size, 'ExtraBold'); s = text.upper(); tw = int(tracked_w(s, f, 3)); pad = 18; h = int(size * 1.35)
    im, d = _sheet('RGBA', (tw + 2 * pad, h), (0, 0, 0, 0))
    d.rectangle((0, 0, tw + 2 * pad - 1, h - 1), fill=bg + (255,))
    tracked(d, (pad, int(size * 0.02)), s, f, fg + (255,), 3)
    return rgba_to_bgra(im)

def bug(venue):
    """Top-left of every clip: nothing. A reel's picture carries no brand name, ours or a club's: TikTok's Content
    Sharing Guidelines forbid "any brand name, logo, watermark, other promotional branding, link or promotional text"
    on shared content (26 November 2026). The club and the date stay in the opening, where they are the match's own
    facts, and our brand is on the end card of the app's own reel only. A clear pixel, so every caller places it as
    before."""
    return np.zeros((1, 1, 4), np.uint8)

def darken(bg_bgr, blur=18, dim=0.38):
    im = Image.fromarray(cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2RGB)).filter(ImageFilter.GaussianBlur(blur))
    return (np.array(im).astype(np.float32) * dim).astype(np.uint8)

def centred(d, y, s, f, fill, spacing=0):
    w = tracked_w(s, f, spacing); tracked(d, ((W - w) / 2, y), s, f, fill, spacing); return w

def intro_card(bg_bgr, venue, date, pair_a, pair_b, score, kicker='MATCH HIGHLIGHTS'):
    """The opening card over a blurred frame of the court."""
    im, d = _over(darken(bg_bgr))
    centred(d, 150, kicker, font(44, 'SemiBold'), LIME, 10)
    d.rectangle((W / 2 - 60, 222, W / 2 + 60, 228), fill=LIME)
    fa = font(150, 'ExtraBold')
    centred(d, 270, pair_a.upper(), fa, WHITE, 3)
    centred(d, 438, 'VS', font(60, 'SemiBold'), LIME, 8)
    centred(d, 520, pair_b.upper(), fa, WHITE, 3)
    centred(d, 740, score, font(110, 'ExtraBold'), LIME, 12)
    centred(d, 900, '  ·  '.join(x for x in (venue, date) if x).upper(), font(40, 'SemiBold'), (200, 205, 212), 6)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def stats_card(bg_bgr, title, rows, foot=''):
    """rows: [(big number, label)], up to four across."""
    im, d = _over(darken(bg_bgr))
    centred(d, 150, title.upper(), font(72, 'ExtraBold'), WHITE, 6)
    d.rectangle((W / 2 - 60, 250, W / 2 + 60, 256), fill=LIME)
    n = len(rows); colw = W / (n + 0.6); x0 = (W - colw * n) / 2
    for i, (num, lab) in enumerate(rows):
        cx = x0 + colw * (i + 0.5)
        f = font(190, 'ExtraBold'); w = tracked_w(str(num), f, 2)
        tracked(d, (cx - w / 2, 380), str(num), f, LIME, 2)
        f2 = font(40, 'SemiBold'); w2 = tracked_w(lab.upper(), f2, 4)
        tracked(d, (cx - w2 / 2, 620), lab.upper(), f2, WHITE, 4)
    if foot: centred(d, 900, foot.upper(), font(44, 'ExtraBold'), LIME, 10)      # no brand by default (see bug)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def player_card(frame_bgr, box, name, team, sub=None):
    """A close-up of one player (the box, with room around it) on the right, the name on the left."""
    x0, y0, x1, y1 = box[:4]; bh = y1 - y0; cx = (x0 + x1) / 2
    ch = min(H, bh * 1.25); cw = ch * (900 / 1080)
    cy = (y0 + y1) / 2
    X0 = int(np.clip(cx - cw / 2, 0, frame_bgr.shape[1] - cw)); Y0 = int(np.clip(cy - ch / 2, 0, frame_bgr.shape[0] - ch))
    crop = frame_bgr[Y0:Y0 + int(ch), X0:X0 + int(cw)]
    crop = cv2.resize(crop, (900, 1080), interpolation=cv2.INTER_LANCZOS4)
    canvas = darken(frame_bgr, 24, 0.3)
    canvas[:, W - 900:] = crop
    im, d = _over(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    col = of_team(team, LIME, (120, 160, 255), NEUTRAL)
    d.rectangle((W - 900 - 14, 0, W - 900, H), fill=col)
    tracked(d, (110, 380), name.upper(), font(210, 'ExtraBold'), WHITE, 4)
    d.rectangle((114, 610, 114 + 120, 618), fill=col)
    if sub: tracked(d, (114, 650), sub.upper(), font(48, 'SemiBold'), col, 6)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def counter(n, final=False, pop=0.0, label='SHOTS'):
    """Top-right: the rally's shot count. `pop` (0..1) makes the number larger for a moment when it rises.
    With another label it is the box for any measured number (a heart rate: label "<NAME> BPM")."""
    size = int(84 * (1 + 0.22 * pop)); f = font(size, 'ExtraBold'); f2 = font(30, 'SemiBold')
    s = str(n); lab = label
    wn = int(text_w(s, f)); wl = int(tracked_w(lab, f2, 4)); w = max(150, wn + 44, wl + 44); h = 150
    im, d = _sheet('RGBA', (w, h), (0, 0, 0, 0))
    d.rectangle((0, 0, w - 1, h - 1), fill=(LIME if final else INK) + (255 if final else 225,))
    d.rectangle((0, h - 8, w - 1, h - 1), fill=(INK if final else LIME) + (255,))
    d.text(((w - wn) / 2, 44 - size * 0.42 + 6), s, font=f, fill=(INK if final else WHITE) + (255,))
    tracked(d, ((w - wl) / 2, 100), lab, f2, (INK if final else LIME) + (255,), 4)
    return rgba_to_bgra(im)

RED = (235, 64, 82)
def _heart(d, x, y, s, fill):
    """A heart of width s with its top left corner at (x, y): two discs and a point."""
    r = s / 4
    d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=fill); d.ellipse((x + 2 * r, y, x + 4 * r, y + 2 * r), fill=fill)
    d.polygon([(x + 0.12 * r, y + 1.45 * r), (x + 3.88 * r, y + 1.45 * r), (x + 2 * r, y + 3.7 * r)], fill=fill)

def stat_bubble(value, unit, label=None, team=0):
    """A measured number over a player's head: a heart, the number and its unit on ink, one small line under it, a
    pointer below. Only for a number that a device measured for this player at this moment."""
    f1, f2, f3 = font(76, 'ExtraBold'), font(34, 'ExtraBold'), font(28, 'SemiBold')
    v = str(value); wv = int(text_w(v, f1)); wu = int(tracked_w(unit.upper(), f2, 3)); wl = int(tracked_w(label.upper(), f3, 2)) if label else 0
    pad = 22; top = 46 + 12 + wv + 10 + wu; w = max(top, wl) + 2 * pad; h = 88 + (36 if label else 0)
    edge = of_team(team, LIME, BLUE, NEUTRAL)
    im, d = _sheet('RGBA', (w, h + 16), (0, 0, 0, 0))
    d.rounded_rectangle((0, 0, w - 1, h - 1), 14, fill=INK + (240,), outline=edge + (255,), width=4)
    cx = w // 2; d.polygon([(cx - 12, h - 3), (cx + 12, h - 3), (cx, h + 14)], fill=edge + (255,))
    x = (w - top) // 2
    _heart(d, x, 26, 46, RED + (255,))
    d.text((x + 58, 0), v, font=f1, fill=WHITE + (255,)); tracked(d, (x + 58 + wv + 10, 38), unit.upper(), f2, edge + (255,), 3)
    if label: tracked(d, ((w - wl) / 2, 84), label.upper(), f3, (200, 205, 212, 255), 2)
    return rgba_to_bgra(im)

def two_lines(name):
    """The name of a team on two lines, broken where the longer line is shortest: "Ana &", "Bo". The "&" ends the first line. One word stays one line."""
    w = name.split(); cuts = [i for i in range(1, len(w)) if w[i] != '&']
    return min(([' '.join(w[:i]), ' '.join(w[i:])] for i in cuts), key=lambda two: max(map(len, two)), default=[name])

NAME_ROW, NAME_X, CELL = 56, 46, 60      # the score box (design pixels): the height of a row, where the names begin, the width of a number
BOX_W = 420        # the widest box of a count (scorebox.py)
NAME_MIN = 16      # the smallest letters of a name in a box with a limit of its width: smaller ones cannot be read on a phone
def house(): return f'{S}/fonts/BarlowCondensed-ExtraBold.ttf'

def name_runs(s, size):
    """A line of names as its parts: [(text, font, one string?)]. A name that the house font has no letters for has the font of script_fonts.name_parts; a script that
    needs shaping (Thai, Arabic) is one string without letter spacing."""
    if (s, size) in _fonts: return _fonts[s, size]
    parts = _fonts[s] = _fonts.get(s) or [(SF.ltr(t), path, i, SF.shaped(t)) for t, path, i in SF.name_parts(s, house())]
    for _, path, i, _ in parts:
        if path != house() and (size, path, i) not in _fonts: _fonts[size, path, i] = ImageFont.truetype(path, size, index=i) if K == 1 else SF.ScaledFont(path, i, size, K)
    out = _fonts[s, size] = [(t, font(size, 'ExtraBold') if path == house() else _fonts[size, path, i], whole) for t, path, i, whole in parts]
    return out

def _real(f): return getattr(f, 'real', f)
def name_w(s, size, gap):
    long = lambda t, f: (lambda w: sum(w[ch] + gap for ch in t))({ch: f.getlength(ch) for ch in set(t)})
    return sum(f.getlength(t) + gap if whole else long(t, f) for t, f, whole in name_runs(s, size)) - gap

def name_ink(s, size):
    """The first row with ink of a line and the row after the last one, in real pixels from the top of the house font (all parts stand on its base line)."""
    base = _real(font(size, 'ExtraBold')).getmetrics()[0]
    rows = [(b[1] + down, b[3] + down) for t, f, whole in name_runs(s, size) for down in [base - _real(f).getmetrics()[0]] for part in ([t] if whole else t) if part.strip() for b in [_real(f).getbbox(part)]]
    return min((a for a, _ in rows), default=0), max((b for _, b in rows), default=0)

def name_places(lines, size, y):
    """Where the lines of a row of the box begin, when the row begins at y (design pixels), or None: they do not fit in it. The capitals stand in the middle of the row.
    Where an accent or a mark would then touch the edge of the row or the other line, the room that the ink leaves is shared out: over, between and under the lines."""
    cap = font(size, 'ExtraBold').getbbox('H'); mid = y + NAME_ROW / 2 - (cap[1] + cap[3]) / 2; ink = [name_ink(s, size) for s in lines]; top, end = y * K, (y + NAME_ROW) * K; clear = max(1, round(size / 10)) * K
    # on a whole pixel: Pillow cuts the top off a text that begins at a part of a pixel above the picture
    at = [y + 5 if size == 36 else round((mid + (i - (len(lines) - 1) / 2) * size) * K) / K for i in range(len(lines))]
    rows = [(math.floor(a * K + t), math.ceil(a * K + b)) for a, (t, b) in zip(at, ink)]
    if rows[0][0] >= top + K and rows[-1][1] <= end - K and all(p[1] + clear <= q[0] for p, q in zip(rows, rows[1:])): return at
    free = int((end - top - sum(b - t for t, b in ink)) // (len(lines) + 1)); at, here = [], math.ceil(top)
    for t, b in ink: here += free; at.append((here - t) / K); here += b - t
    return at if free >= clear else None

def cut_end(s):
    """What is left of a name, with "…" at the end where it was cut. Words that run from the right (Arabic, Hebrew) end at their left, so there it stands before the last of them."""
    side = [unicodedata.bidirectional(ch) for ch in s]; after = max((i + 1 for i, d in enumerate(side) if d == 'L'), default=0)
    at = next((i for i in range(after, len(s)) if side[i] in ('R', 'AL')), len(s)); return s[:at] + '…' + s[at:]

def cut_name(s, size, room):
    """A line of a name that is too long at any size, with "…" where its last word is cut: the last resort. The "&" at the end of a line stays."""
    if name_w(s, size, 0) <= room: return s
    tail = ' &' if s.endswith(' &') else ''; s = s[:len(s) - len(tail)]
    ends = [n for n in range(len(s) - 1, 0, -1) if unicodedata.category(s[n])[0] != 'M']      # never between a letter and its mark
    short = lambda n: cut_end(s[:n].rstrip()) + tail
    k = bisect.bisect_left(ends, True, key=lambda n: name_w(short(n), size, 0) <= room); return short(ends[k]) if k < len(ends) else '…'

def fit_names(names, room=math.inf):
    """The names of the two rows of a score box in `room` design pixels: -> (the lines of each row, the size of the letters, the space between them). Both rows in one
    form: one line, down to 28; then two lines, from 26 down (the smallest words of the mark of the reel have 22); then two lines with no space between the letters.
    The letters are never smaller than NAME_MIN: what is too long for that is cut (`cut_name`). A sign or a letter that no font here has is left out
    (`script_fonts.box_name`); whether a count may then have a box is asked before (`script_fonts.no_font_for`)."""
    names = [SF.box_name(n, house(), whole=False) for n in names]; one, two = [[n] for n in names], [two_lines(n) for n in names]
    fits = lambda rows, size, gap: max(name_w(s, size, gap) for lines in rows for s in lines) <= room and all(name_places(lines, size, 0) for lines in rows)
    for rows, sizes, gap in ((one, range(36, 27, -2), 2), (two, range(26, NAME_MIN - 1, -1), 2), (two, range(26, NAME_MIN - 1, -1), 0)):
        for size in sizes:
            if fits(rows, size, gap): return rows, size, gap
    short = lambda form: [[cut_name(s, NAME_MIN, room) for s in lines] for lines in form]
    # one line when the ink of two is too high for a row, and also when it is too high by itself (score_box then puts the capitals in the middle)
    return next(((rows, NAME_MIN, 0) for rows in map(short, (two, one)) if fits(rows, NAME_MIN, 0)), (short(one), NAME_MIN, 0))

def name_room(maxw, cells): return maxw - NAME_X - 20 - cells * CELL if maxw else math.inf

def same_rows(names):
    """Why these two names cannot stand in the box of a count, in plain words, or None: cut to the width of the box they are the same, and nobody can tell who leads. One
    answer for all sizes of the reel, so that the job (score_bridge.py) and the drawer (scorebox.py) say the same."""
    global K
    keep = K
    try:
        for K in (1, 1.5, 2):
            _fonts.clear(); rows = fit_names(names, name_room(BOX_W, 2))[0]
            if not honest.names_teams([' '.join(r) for r in rows]): return 'cut to the width of the box, the two teams do not have two different names'
    finally: K = keep; _fonts.clear()

def put_name(d, x, y, s, size, gap):
    base = _real(font(size, 'ExtraBold')).getmetrics()[0]
    for t, f, whole in name_runs(s, size):
        at = (x, y + (base - _real(f).getmetrics()[0]) / K)
        if whole: d.text(at, t, font=f, fill=WHITE + (255,)); x += f.getlength(t) + gap
        else: x = tracked(d, at, t, f, WHITE + (255,), gap)

def score_box(names, serving, sets, games, points, hot=None, teams=(0, 1), maxw=None):
    """Top-right: the score at this moment of the match, as on television. Two rows, one for each pair: a bar in the
    colour of the pair, a dot when that pair serves, the name, the sets won, the games of this set, the points of
    this game. `sets`, `games`: two whole numbers; `points`: two words ('0', '15', '30', '40', 'AD'), or None where
    the point score is not sure: the box then has sets and games only. `games` None: the sets alone (the owner, 5
    December 2026: the set score where the games inside a set are not sure).
    `hot`: the row whose points have just changed; that cell is white for a moment.
    `teams`: the pair of each row, for its colour; None: the bar is grey (the rows of a count are not in the order of the teams).
    `maxw`: the widest that the box may be; longer names get smaller letters, then two lines, then "…" (`fit_names`). None: as wide as the names are.
    A name in letters that the house font does not have is drawn in a font that has them (`name_runs`); what no font has is left out, never the box of a missing letter.
    A score box says a fact: it is drawn only from a score that was checked against the final score of the match, or from a count with its own proof (honest.counted)."""
    f2 = font(42, 'ExtraBold')
    rh, cw = NAME_ROW, CELL; x_name = NAME_X; cells = 1 + (games is not None) + bool(points and games is not None); many = cells * cw
    rows, size, gap = fit_names(names, name_room(maxw, cells))
    nw = max(int(name_w(s, size, gap)) for lines in rows for s in lines); x_c = x_name + nw + 20; w = x_c + many; h = 2 * rh + 2
    im, d = _sheet('RGBA', (w, h), (0, 0, 0, 0))
    for r in (0, 1):
        y = r * (rh + 2); col = of_team(teams[r], LIME, (120, 160, 255), NEUTRAL)
        d.rectangle((0, y, x_c - 1, y + rh - 1), fill=INK + (235,)); d.rectangle((0, y, 7, y + rh - 1), fill=col + (255,))
        if serving == r: d.ellipse((20, y + rh / 2 - 7, 34, y + rh / 2 + 7), fill=LIME + (255,))
        for s, at in zip(rows[r], name_places(rows[r], size, y) or [y + NAME_ROW / 2 - sum(font(size).getbbox('H')[1::2]) / 2]): put_name(d, x_name, at, s, size, gap)
        cells = ([(str(sets[r]), (44, 48, 56), (170, 176, 186)), (str(games[r]), INK, WHITE)] + ([(str(points[r]), WHITE if hot == r else LIME, INK)] if points else [])
                 if games is not None else [(str(sets[r]), INK, WHITE)])
        for i, (txt, bg, fg) in enumerate(cells):
            x = x_c + i * cw; d.rectangle((x, y, x + cw - 1, y + rh - 1), fill=tuple(bg) + (245,))
            d.text((x + (cw - text_w(txt, f2)) / 2, y + 2), txt, font=f2, fill=tuple(fg) + (255,))
    return rgba_to_bgra(im)

def app_logo(px):
    """The app's icon (src/app/icon.svg: a dark tile, a lime ball, its two seams), px real pixels wide, drawn four
    times as large and made smaller, so its curves are smooth."""
    n = px * 4; u = n / 64; im = Image.new('RGBA', (n, n), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, n - 1, n - 1), 16 * u, fill=INK + (255,)); d.ellipse((14 * u, 14 * u, 50 * u, 50 * u), fill=LIME + (255,))
    for p0, c1, c2, p3 in (((18, 22), (26, 25), (30, 30), (30, 40)), ((46, 22), (38, 25), (34, 30), (34, 40))):
        pts = [tuple(u * ((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * c1[k] + 3 * (1 - t) * t * t * c2[k] + t ** 3 * p3[k]) for k in (0, 1)) for t in np.linspace(0, 1, 24)]
        d.line(pts, fill=INK + (255,), width=int(round(3.5 * u)), joint='curve')
        for x, y in (pts[0], pts[-1]): d.ellipse((x - 1.75 * u, y - 1.75 * u, x + 1.75 * u, y + 1.75 * u), fill=INK + (255,))
    return im.resize((px, px), Image.LANCZOS)


def watermark(site, line2, tag='TV'):
    """The mark of the reel (the owner, 6 December 2026: a clip that a player takes into TikTok, Instagram or an
    editor still says where it came from; with the app's logo and the whole address, so that people see it is a web
    app). One plate: the logo, the address with a small tag, and one line of what the app does."""
    f1, f2, f3 = font(32, 'ExtraBold'), font(22, 'SemiBold'), font(20, 'ExtraBold')
    scheme, host = (site.split('://', 1) + [''])[:2] if '://' in site else ('', site)
    scheme = scheme + '://' if scheme else ''
    ws, wh, wt = tracked_w(scheme, f1, 1) if scheme else 0, tracked_w(host, f1, 1), tracked_w(tag, f3, 1.5)
    x0 = 12 + 52 + 14; top_w = ws + (1 if scheme else 0) + wh + 12 + wt + 16
    w = int(x0 + max(top_w, tracked_w(line2, f2, 0.5)) + 16); h = 76
    im, d = _sheet('RGBA', (w, h), (0, 0, 0, 0))
    d.rounded_rectangle((0, 0, w - 1, h - 1), 14, fill=INK + (228,))
    lg = app_logo(int(round(52 * K))); im.paste(lg, (int(round(12 * K)), int(round(12 * K))), lg)
    if scheme: tracked(d, (x0, 5), scheme, f1, (170, 176, 186, 255), 1)
    tracked(d, (x0 + ws + (1 if scheme else 0), 5), host, f1, WHITE + (255,), 1)
    tx = x0 + ws + (1 if scheme else 0) + wh + 12
    d.rounded_rectangle((tx, 13, tx + wt + 15, 37), 6, fill=LIME + (255,)); tracked(d, (tx + 8, 12), tag, f3, INK + (255,), 1.5)
    tracked(d, (x0, 44), line2, f2, (214, 218, 224, 255), 0.5)
    return rgba_to_bgra(im)

def _shot(im, shot_bgr, x, y, h):
    """Paste a screenshot of the app, h design pixels high, with a lime edge. -> its design width."""
    sh = Image.fromarray(cv2.cvtColor(shot_bgr, cv2.COLOR_BGR2RGB)); w = int(round(h * sh.width / sh.height))
    sh = sh.resize((int(round(w * K)), int(round(h * K))), Image.LANCZOS); e = int(round(6 * K))
    im.paste(Image.new('RGB', (sh.width + 2 * e, sh.height + 2 * e), LIME), (int(round(x * K)) - e, int(round(y * K)) - e)); im.paste(sh, (int(round(x * K)), int(round(y * K))))
    return w

def end_card(bg_bgr, line1, line2, shot_bgr=None, shot_title=None, shot_sub=None, site='kicksma.sh'):
    """The last card: the name, what a player gets, where; and, with a screenshot of the app, an invitation.
    shot_sub: one line, or a list of lines."""
    im, d = _over(darken(bg_bgr, 22, 0.24))
    if shot_bgr is None:
        centred(d, 150, 'KICKSMASH', font(185, 'ExtraBold'), LIME, 10); d.rectangle((W / 2 - 60, 370, W / 2 + 60, 376), fill=LIME)
        centred(d, 415, line1.upper(), font(70, 'ExtraBold'), WHITE, 5); centred(d, 505, line2.upper(), font(54, 'SemiBold'), LIME, 5)
        subs = [shot_sub] if isinstance(shot_sub, str) else list(shot_sub or [])
        if shot_title:
            centred(d, 635, shot_title.upper(), _fitw(shot_title.upper(), 56, 4, W - 240), WHITE, 4)
        fs = min((_fitw(t.upper(), 42, 3, W - 240, 'SemiBold') for t in subs), key=lambda f: f.size) if subs else None
        for i, t in enumerate(subs):
            centred(d, 718 + 54 * i, t.upper(), fs, (200, 205, 212), 3)
        centred(d, 920, site.upper(), font(48, 'ExtraBold'), LIME, 10)
        return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
    sw = _shot(im, shot_bgr, 1240, 150, 780); x = 130; mw = 1240 - 60 - x
    tracked(d, (x, 170), 'KICKSMASH', _fitw('KICKSMASH', 170, 8, mw), LIME, 8); d.rectangle((x + 4, 390, x + 124, 396), fill=LIME)
    tracked(d, (x, 430), line1.upper(), _fitw(line1.upper(), 76, 4, mw), WHITE, 4)
    tracked(d, (x, 530), line2.upper(), _fitw(line2.upper(), 60, 4, mw, 'SemiBold'), LIME, 4)
    subs = [shot_sub] if isinstance(shot_sub, str) else list(shot_sub or []); many = len(subs) > 1
    if shot_title: tracked(d, (x, 676 if many else 700), shot_title.upper(), _fitw(shot_title.upper(), 54, 4, mw), WHITE, 4)
    if shot_title and many: d.rectangle((x - 24, 690, x - 16, 772 + 50 * len(subs)), fill=LIME)     # one block: the invitation
    fs = min((_fitw(t.upper(), 40, 3, mw, 'SemiBold') for t in subs), key=lambda f: f.size) if subs else None
    for i, t in enumerate(subs): tracked(d, (x, (760 + 50 * i) if many else 775), t.upper(), fs, (200, 205, 212), 3)
    tracked(d, (x, 880 if len(subs) < 3 else 940), site.upper(), font(48, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def _fitw(s, size, spacing, maxw, weight='ExtraBold'):
    while size > 30 and tracked_w(s, font(size, weight), spacing) > maxw: size -= 4
    return font(size, weight)

def outro_card(bg_bgr, line1, line2, foot='kicksma.sh'):
    im, d = _over(darken(bg_bgr, 22, 0.28))
    centred(d, 330, 'KICKSMASH', font(200, 'ExtraBold'), LIME, 10)
    d.rectangle((W / 2 - 60, 580, W / 2 + 60, 586), fill=LIME)
    centred(d, 630, line1.upper(), font(56, 'SemiBold'), WHITE, 6)
    centred(d, 710, line2.upper(), font(40, 'SemiBold'), (200, 205, 212), 6)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

# ---- the vertical reel (1080 x 1920, for a phone held upright) ----
TW, TH = 1080, 1920
def _tall_bg(bg_bgr, dim=0.3):
    h, w = bg_bgr.shape[:2]; cw = int(h * TW / TH); x0 = (w - cw) // 2
    return darken(cv2.resize(bg_bgr[:, x0:x0 + cw], (TW, TH), interpolation=cv2.INTER_CUBIC), 20, dim)
def _c(d, y, s, f, fill, spacing=0):
    w = tracked_w(s, f, spacing); tracked(d, ((TW - w) / 2, y), s, f, fill, spacing)
def _fit(s, size, spacing, maxw, weight='ExtraBold'):
    while size > 40 and tracked_w(s, font(size, weight), spacing) > maxw: size -= 6
    return font(size, weight)

def intro_card_tall(bg_bgr, venue, date, pair_a, pair_b, score, kicker='MATCH HIGHLIGHTS'):
    im, d = _over(_tall_bg(bg_bgr))
    _c(d, 420, kicker, font(44, 'SemiBold'), LIME, 10); d.rectangle((TW / 2 - 60, 492, TW / 2 + 60, 498), fill=LIME)
    fa = _fit(pair_a.upper(), 150, 3, TW - 120); fb = _fit(pair_b.upper(), 150, 3, TW - 120); f = fa if fa.size < fb.size else fb
    _c(d, 580, pair_a.upper(), f, WHITE, 3); _c(d, 770, 'VS', font(60, 'SemiBold'), LIME, 8); _c(d, 870, pair_b.upper(), f, WHITE, 3)
    _c(d, 1130, score, _fit(score, 110, 10, TW - 120), LIME, 10)
    _c(d, 1330, venue.upper(), font(40, 'SemiBold'), (200, 205, 212), 6); _c(d, 1390, date.upper(), font(40, 'SemiBold'), (200, 205, 212), 6)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def stats_card_tall(bg_bgr, title, rows, foot=''):
    im, d = _over(_tall_bg(bg_bgr))
    _c(d, 330, title.upper(), _fit(title.upper(), 72, 6, TW - 120), WHITE, 6); d.rectangle((TW / 2 - 60, 430, TW / 2 + 60, 436), fill=LIME)
    for i, (num, lab) in enumerate(rows):
        cx = TW * (0.27 if i % 2 == 0 else 0.73); y = 560 + 420 * (i // 2)
        f = font(190, 'ExtraBold'); w = tracked_w(str(num), f, 2); tracked(d, (cx - w / 2, y), str(num), f, LIME, 2)
        f2 = font(40, 'SemiBold'); w2 = tracked_w(lab.upper(), f2, 4); tracked(d, (cx - w2 / 2, y + 240), lab.upper(), f2, WHITE, 4)
    if foot: _c(d, 1520, foot.upper(), font(44, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def outro_card_tall(bg_bgr, line1, line2):
    im, d = _over(_tall_bg(bg_bgr, 0.26))
    _c(d, 720, 'KICKSMASH', _fit('KICKSMASH', 200, 8, TW - 120), LIME, 8); d.rectangle((TW / 2 - 60, 950, TW / 2 + 60, 956), fill=LIME)
    _c(d, 1000, line1.upper(), _fit(line1.upper(), 52, 5, TW - 100, 'SemiBold'), WHITE, 5); _c(d, 1080, line2.upper(), font(36, 'SemiBold'), (200, 205, 212), 5)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def end_card_tall(bg_bgr, line1, line2, shot_bgr=None, shot_title=None, shot_sub=None, site='kicksma.sh'):
    im, d = _over(_tall_bg(bg_bgr, 0.24)); m = TW - 120
    _c(d, 150, 'KICKSMASH', _fit('KICKSMASH', 190, 8, m), LIME, 8); d.rectangle((TW / 2 - 60, 370, TW / 2 + 60, 376), fill=LIME)
    _c(d, 410, line1.upper(), _fitw(line1.upper(), 76, 4, m), WHITE, 4); _c(d, 505, line2.upper(), _fitw(line2.upper(), 56, 4, m, 'SemiBold'), LIME, 4)
    y = 640
    if shot_bgr is not None:
        hh = 760; ww = hh * shot_bgr.shape[1] / shot_bgr.shape[0]; _shot(im, shot_bgr, (TW - ww) / 2, y, hh); y += hh + 50
    if shot_title: _c(d, y, shot_title.upper(), _fitw(shot_title.upper(), 54, 4, m), WHITE, 4)
    subs = [shot_sub] if isinstance(shot_sub, str) else list(shot_sub or [])
    fs = min((_fitw(t.upper(), 40, 3, m, 'SemiBold') for t in subs), key=lambda f: f.size) if subs else None
    for i, t in enumerate(subs): _c(d, y + 76 + 50 * i, t.upper(), fs, (200, 205, 212), 3)
    _c(d, 1790, site.upper(), font(48, 'ExtraBold'), LIME, 10)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def player_card_tall(frame_bgr, box, name, team, sub=None):
    """The close-up fills the top two thirds; the name stands under it."""
    x0, y0, x1, y1 = box[:4]; bh = y1 - y0; cx = (x0 + x1) / 2; cy = (y0 + y1) / 2
    ch = min(frame_bgr.shape[0], bh * 1.25); cw = ch * (1080 / 1280)
    X0 = int(np.clip(cx - cw / 2, 0, frame_bgr.shape[1] - cw)); Y0 = int(np.clip(cy - ch / 2, 0, frame_bgr.shape[0] - ch))
    crop = cv2.resize(frame_bgr[Y0:Y0 + int(ch), X0:X0 + int(cw)], (1080, 1280), interpolation=cv2.INTER_LANCZOS4)
    canvas = np.zeros((TH, TW, 3), np.uint8); canvas[:] = INK[::-1]; canvas[:1280] = crop
    im, d = _over(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    col = of_team(team, LIME, (120, 160, 255), NEUTRAL)
    d.rectangle((0, 1280, TW, 1294), fill=col)
    f = _fit(name.upper(), 230, 4, TW - 140); tracked(d, (70, 1350), name.upper(), f, WHITE, 4)
    d.rectangle((74, 1620, 194, 1628), fill=col)
    if sub: tracked(d, (74, 1660), sub.upper(), font(52, 'SemiBold'), col, 6)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)

def tall_base(venue, pair_a, pair_b, score):
    """The standing frame of the vertical reel: ink, top lime bar, and compact matchup footer in the 240 px bottom band."""
    im, d = _sheet('RGB', (TW, TH), INK)
    d.rectangle((0, 0, TW, 10), fill=LIME)
    a_txt = pair_a.upper(); b_txt = pair_b.upper(); vs_txt = '  VS  '
    sz = 54
    while sz > 30 and (tracked_w(a_txt, font(sz, 'ExtraBold'), 2) + tracked_w(vs_txt, font(max(24, sz - 14), 'SemiBold'), 3) + tracked_w(b_txt, font(sz, 'ExtraBold'), 2)) > TW - 100:
        sz -= 3
    fa = font(sz, 'ExtraBold'); fvs = font(max(24, sz - 14), 'SemiBold')
    wa = tracked_w(a_txt, fa, 2); wvs = tracked_w(vs_txt, fvs, 3)
    x0 = 50; y0 = 1720
    if a_txt or b_txt:      # no pairs: who.py was not sure which match of the upload the clip is
        tracked(d, (x0, y0), a_txt, fa, LIME, 2)
        tracked(d, (x0 + wa, y0 + max(4, (sz - max(24, sz - 14)) // 2)), vs_txt, fvs, (150, 156, 165), 3)
        tracked(d, (x0 + wa + wvs, y0), b_txt, fa, (120, 160, 255), 2)
    if score:
        tracked(d, (x0, 1806), score, font(46, 'ExtraBold'), WHITE, 6)
    elif venue:
        fv = _fit(str(venue).upper(), 34, 5, TW - 100, 'SemiBold')
        tracked(d, (x0, 1812), str(venue).upper(), fv, (170, 176, 186), 5)
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)
