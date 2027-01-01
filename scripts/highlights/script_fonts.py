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
import os, re, struct, unicodedata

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
    ('/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf', 0),   # Hindi, Marathi, Nepali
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


def capitals(name):
    """A name as the score box writes it: in capitals, a letter and its accent as one sign where there is one."""
    return unicodedata.normalize('NFC', str(name).upper())


BETWEEN = re.compile(r'(\s*&\s*|…)')      # what stands between two names of a line, in the house font
EMOJI = re.compile('(.)\ufe0f((?:\u200d.\ufe0f?)*)', re.S)      # a sign that is asked for as an emoji, and what is joined to it


def few_marks(text):
    """A text with at most three accents on one letter, and eight marks of any kind (a Burmese letter can have four that are no accents): with hundreds of them one letter
    is higher than the score box."""
    out = []; accents = marks = 0
    for ch in text:
        kind = unicodedata.category(ch)
        if kind[0] == 'M':
            marks += 1; accents += unicodedata.combining(ch) > 0
            if marks > 8 or accents > 3 and unicodedata.combining(ch): continue
        elif kind not in ('Cc', 'Cf'): accents = marks = 0      # a sign with no picture does not begin a new letter
        out.append(ch)
    return ''.join(out)


def no_emoji(text, house):
    """A text without the signs that are asked for as an emoji (U+FE0F stands after them) and that the house font does not have: another font may have a thin picture of
    one, and would then draw the whole name. The signs that only choose or frame a picture go too."""
    stays = lambda ch: ch.isalnum() or unicodedata.category(ch)[0] == 'M' or ord(ch) in cmap(house)
    return re.sub('[\ufe0e\ufe0f\u20e3]', '', EMOJI.sub(lambda m: m[0] if stays(m[1]) else '', text))


def box_name(name, house, whole=True, fallbacks=None):
    """A name of a score box, in capitals, as the fonts here can draw it. A name that they can draw comes back as it is. Else a sign that no letter and no digit
    is (an emoji) goes when the font has no picture of it, and the "&" goes with a name of which nothing is left. A letter that no font has: ValueError with
    `whole` (a count: no name is better than a wrong name), else it goes too (a typed score never loses its box because of a name)."""
    asked = few_marks(capitals(name)); text = no_emoji(asked, house)
    try:
        name_parts(text, house, fallbacks)
        if text == asked: return text
    except ValueError: pass
    fonts = [(house, 0)] + [f for f in (FALLBACKS if fallbacks is None else fallbacks) if os.path.exists(f[0])]

    def left_of(part, path, index):
        """(letters lost, signs lost, what is left) in this font."""
        has = cmap(path, index); keep, lost, after = [], [0, 0], False      # after: what stood before it has gone, and a mark or a joiner goes with it
        for ch in part:
            kind = unicodedata.category(ch)
            if after and kind in ('Mn', 'Mc', 'Me', 'Cf'): continue
            after = kind not in ('Cc', 'Cf') and ord(ch) not in has
            if after: lost[not (ch.isalnum() or kind[0] == 'M')] += 1
            else: keep.append(ch)
        left = ' '.join(''.join(keep).split())
        if shaped(left) and not can_shape(): return len(part), 0, ''
        return *lost, left if any(ch.isalnum() for ch in left) else ''

    def best_of(part):
        """`left_of` in the first font that loses the fewest letters, then the fewest signs."""
        found = []
        for path, index in fonts:
            try: found.append(left_of(part, path, index))
            except (OSError, ValueError, struct.error): continue
        return min(found, key=lambda f: f[:2])

    out, sep, bits = '', '', BETWEEN.split(' '.join(text.split()))
    for i in range(0, len(bits), 2):
        if i and sep in ('', '…'): sep = bits[i - 1]
        letters, _, left = best_of(bits[i])
        if letters and ' ' in bits[i]:      # no font has all its words: each word in its own font, as name_parts does it
            words = [best_of(w) for w in bits[i].split()]; letters = sum(w[0] for w in words); left = ' '.join(w[2] for w in words if w[2])
        if whole and letters: raise ValueError(f'no font here can draw every letter of {name!r}')
        if left or sep == '…' and not bits[i]: out += (sep if out else '') + left; sep = ''      # an "&" waits for a name after it
    return out


def word_parts(text, house, fallbacks=None):
    """A name with its font, [(part, path, index)]: one part when a font has all of it (`pick`), else as few parts as can be, broken between words (a Thai and a
    Chinese word: on the Linux image no font has both). ValueError when no font has a whole word."""
    try: return [(text, *pick(text, house, fallbacks))]
    except ValueError:
        words = re.split(r'(\s+)', text)
        if len(words) == 1: raise
    out = []
    for i in range(0, len(words), 2):
        gap, word = words[i - 1] if i else '', words[i]
        if out:
            longer = out[-1][0] + gap + word
            try: out[-1] = (longer, *pick(longer, house, fallbacks)); continue
            except ValueError: pass
        if gap: out.append((gap, house, 0))
        if word: out.append((word, *pick(word, house, fallbacks)))
    return out


def name_parts(text, house, fallbacks=None):
    """The parts of a line of names, each with its font: [(part, path, index)]. One part in the house font when that has every letter; else each name in the
    first font that has all of it, or word by word (`word_parts`), with the "&" and the "…" between them in the house font. ValueError when no font has a whole word."""
    if not shaped(text): text = ''.join(ch for ch in text if unicodedata.category(ch) not in ('Cc', 'Cf'))      # signs with no picture of their own
    if not shaped(text) and has_glyphs(house, text): return [(text, house, 0)]
    return [p for t in BETWEEN.split(text) if t for p in word_parts(t, house, fallbacks)]


def no_font_for(names, house):
    """Why these two names cannot stand in the box of a count, in plain words, or None: a letter that no font here has, or two names that are empty or the same without
    the signs that no font has (`box_name`). The one rule for the job (score_bridge.py) and for the drawer (scorebox.py). No house font here: None, and the drawer says so."""
    import honest
    if not os.path.isfile(house): return None
    left = []
    for name in names:
        try: left.append(box_name(name, house))
        except ValueError: return f'no font of the job can draw the whole name "{name}"'
    return None if honest.names_teams(left) else 'without the signs that no font of the job can draw, the two teams do not have two different names'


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
