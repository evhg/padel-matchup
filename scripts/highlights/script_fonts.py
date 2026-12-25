"""A font that can draw every letter of a text: the house font (Barlow Condensed) when it can, else the first font of
FALLBACKS that has every glyph, else a clear error. A name in Thai, Cyrillic, Chinese or Arabic must never come out as
the empty boxes of a missing glyph (.notdef): Pillow draws those with no error.

    import script_fonts as SF
    path, index = SF.pick(text, house_path)        # ValueError when no font has every glyph
    f = SF.truetype(text, house_path, size)         # the ImageFont of that font
    SF.shaped(text)                                 # True: draw the text as one string (Thai, Arabic: shaping, no
                                                    # letter spacing), never one letter at a time

The glyphs of a font come from its cmap table, read here (formats 4 and 12, .ttf, .otf and .ttc): no extra package.
FALLBACKS holds fonts of this Mac (macOS) and of the app's Linux image; only the ones on the machine count. On the Linux
image (Ubuntu 24.04) the fonts come from the packages fonts-noto-core, fonts-noto-cjk and fonts-thai-tlwg, and Pillow
shapes Thai and Arabic only with libraqm and libfribidi (features.check('raqm')); without them a text that needs
shaping is an error, not a wrong picture.
"""
import os, struct, unicodedata

# (path, index in a collection): bold faces first, a wide one last. The first that has every glyph of the text wins.
FALLBACKS = [
    # macOS
    ('/System/Library/Fonts/Supplemental/Tahoma Bold.ttf', 0),          # Latin, Cyrillic, Greek, Thai, Arabic
    ('/System/Library/Fonts/Hiragino Sans GB.ttc', 2),                   # Chinese, Japanese kana, Latin, Cyrillic (W6)
    ('/System/Library/Fonts/Supplemental/Arial Unicode.ttf', 0),         # nearly every script (regular weight)
    # the app's Linux image (Ubuntu 24.04; see the module text for the packages)
    ('/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf', 0),             # Latin, Cyrillic, Greek
    ('/usr/share/fonts/truetype/tlwg/Loma-Bold.ttf', 0),                 # Thai with Latin
    ('/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf', 0),         # Thai
    ('/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf', 0),       # Arabic
    ('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 0),          # Chinese, Japanese, Korean, Latin, Cyrillic
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 0),         # Latin, Cyrillic, Greek, some Arabic
]

_cmaps = {}


def _table(data, base, tag):
    n = struct.unpack_from('>H', data, base + 4)[0]
    for i in range(n):
        t, _, off, ln = struct.unpack_from('>4sIII', data, base + 12 + 16 * i)
        if t == tag: return off, ln
    return None


def cmap(path, index=0):
    """The code points that font `path` (face `index` of a collection) maps to a glyph. Cached."""
    k = (os.path.realpath(path), index)
    if k in _cmaps: return _cmaps[k]
    with open(path, 'rb') as f: data = f.read()
    base = 0
    if data[:4] == b'ttcf':
        n = struct.unpack_from('>I', data, 8)[0]
        if not 0 <= index < n: raise ValueError(f'{path} has {n} faces, not face {index}')
        base = struct.unpack_from('>I', data, 12 + 4 * index)[0]
    t = _table(data, base, b'cmap')
    if t is None: raise ValueError(f'{path}: no cmap table')
    c0 = t[0]; out = set()
    for i in range(struct.unpack_from('>H', data, c0 + 2)[0]):
        pid, eid, off = struct.unpack_from('>HHI', data, c0 + 4 + 8 * i)
        if (pid, eid) == (3, 0) or pid not in (0, 3): continue          # a symbol map or another platform
        s = c0 + off; fmt = struct.unpack_from('>H', data, s)[0]
        if fmt == 4:
            seg = struct.unpack_from('>H', data, s + 6)[0] // 2
            ends = struct.unpack_from(f'>{seg}H', data, s + 14); starts = struct.unpack_from(f'>{seg}H', data, s + 16 + 2 * seg)
            deltas = struct.unpack_from(f'>{seg}h', data, s + 16 + 4 * seg); ro = s + 16 + 6 * seg
            ranges = struct.unpack_from(f'>{seg}H', data, ro)
            for j in range(seg):
                a, b = starts[j], ends[j]
                if a == 0xFFFF: continue
                for c in range(a, b + 1):
                    if ranges[j] == 0: g = (c + deltas[j]) & 0xFFFF
                    else:
                        p = ro + 2 * j + ranges[j] + 2 * (c - a); g = struct.unpack_from('>H', data, p)[0]
                        if g: g = (g + deltas[j]) & 0xFFFF
                    if g: out.add(c)
        elif fmt == 12:
            n = struct.unpack_from('>I', data, s + 12)[0]
            for j in range(n):
                a, b, g = struct.unpack_from('>III', data, s + 16 + 12 * j)
                out.update(range(a + (1 if g == 0 else 0), b + 1))
    _cmaps[k] = frozenset(out); return _cmaps[k]


def _needed(text):
    return {ch for ch in str(text) if unicodedata.category(ch) not in ('Cc', 'Cf')}


def missing(path, text, index=0):
    """The letters of text that the font has no glyph for (sorted). Spaces count; control and format marks do not."""
    m = cmap(path, index); return sorted(ch for ch in _needed(text) if ord(ch) not in m)


def has_glyphs(path, text, index=0): return not missing(path, text, index)


def shaped(text):
    """True when the text must be drawn as one string by a shaping engine: Thai and the scripts of India and South
    East Asia, Arabic and Hebrew (right to left), or any combining mark. Letter spacing would break it."""
    for ch in str(text):
        o = ord(ch)
        if unicodedata.category(ch) in ('Mn', 'Mc', 'Me') or unicodedata.bidirectional(ch) in ('R', 'AL'): return True
        if 0x0900 <= o <= 0x0FFF or 0x1000 <= o <= 0x109F or 0x1780 <= o <= 0x17FF: return True
    return False


def ltr(text):
    """A shaped text with a left-to-right paragraph direction (a LEFT-TO-RIGHT MARK in front; it draws nothing).
    Without it a line that starts with an Arabic or Hebrew name is laid out from the right as a whole, and
    "A & B beat C & D" then reads with the winners and the losers in each other's place. The name itself still
    runs right to left. A text that needs no shaping comes back unchanged."""
    text = str(text)
    return text if not shaped(text) or text.startswith('‎') else '‎' + text


def can_shape():
    from PIL import features
    return bool(features.check('raqm'))


def pick(text, house, fallbacks=None):
    """(path, index) of the font for text: house (a path) when it has every glyph, else the first of fallbacks that is
    on this machine and has every glyph. ValueError when none has, or when the text needs shaping that this Pillow
    cannot do."""
    if shaped(text) and not can_shape():
        raise ValueError(f'{text!r} needs text shaping (Thai, Arabic): this Pillow has no libraqm')
    if has_glyphs(house, text): return house, 0
    for p, i in (FALLBACKS if fallbacks is None else fallbacks):
        if os.path.exists(p):
            try:
                if has_glyphs(p, text, i): return p, i
            except (OSError, ValueError, struct.error): continue
    raise ValueError(f'no font here can draw {text!r}: {os.path.basename(house)} and the fallbacks have no glyph for '
                     f'{"".join(missing(house, text))!r}')


def drawable(text, house, fallbacks=None):
    """The part of a text that a font of this machine can draw, or '' when that is nothing: the whole text when one font has all of it, else the text
    without the signs that no font has (an emoji), else also without the other symbols, so that one font can draw what is left. A letter is
    never taken out of a name: a name with a letter that no font has comes back as ''."""
    text = ' '.join(str(text or '').split())

    def ok(t):
        try: pick(t, house, fallbacks); return bool(t)
        except (ValueError, OSError, struct.error): return False
    if ok(text): return text
    fonts = [(house, 0)] + [f for f in (FALLBACKS if fallbacks is None else fallbacks) if os.path.exists(f[0])]

    def has(ch):
        for p, i in fonts:
            try:
                if has_glyphs(p, ch, i): return True
            except (OSError, ValueError, struct.error): continue
        return False
    joins = {'\u200d', '\ufe0e', '\ufe0f', '\u20e3'}          # what holds the parts of an emoji together
    symbol = lambda ch: ch in joins or unicodedata.category(ch) in ('So', 'Sk', 'Cs', 'Co', 'Cn')
    for gone in (lambda ch: ch in joins or symbol(ch) and not has(ch), symbol):
        left = ' '.join(''.join(ch for ch in text if not gone(ch)).split())
        if any(ch.isalnum() for ch in left) and ok(left): return left
    return ''


def truetype(text, house, size, fallbacks=None):
    """The ImageFont that draws every letter of text at `size` pixels (pick)."""
    from PIL import ImageFont
    p, i = pick(text, house, fallbacks)
    return ImageFont.truetype(p, max(1, int(round(size))), index=i)


class ScaledFont:
    """A font K times as large that measures in design units (as gfx._Font), for a fallback font."""
    def __init__(self, path, index, size, K):
        from PIL import ImageFont
        self.size = size; self.K = K; self.real = ImageFont.truetype(path, max(1, int(round(size * K))), index=index)
    def getbbox(self, s): return tuple(v / self.K for v in self.real.getbbox(s))
    def getlength(self, s): return self.real.getlength(s) / self.K
