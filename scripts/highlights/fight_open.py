"""The fight-night opening of a reel that has no faces: the day and the hour, the place, the pairs, VS, GAME ON. Flat lime and blue fields with the lines,
the net and the wire of a padel court, a racket and a ball. Every slam is on a beat of the music.

    python fight_open.py <match.json> <out.mp4>
    env: HL_HOME (fonts/, models/), TALL=1, BEAT (s, default 0.48), START (when the film began: ISO, the time at the court), PICTURE (a frame of the film)

Only what the match data says is shown. Without the names of both pairs there is no name and no word in the place of one: the card then says "ONE COURT"
and "TWO TEAMS", which is true of every match, with the ball in the place of VS. Without a start there is no day line, without a venue no venue.
NAMES=0 makes that card for a match with names too: the job asks for it when the card with the names could not be made.
It writes <out>.json too: the pictures, the beats, the lines of the announcer and where they are, "poster" (the moment with both pairs in the picture).
The sound is made from numbers (fightnight.py) and by the announcer of round_sound.py, at their own speed. The music comes later (look_mix.py).
"""
import json, math, os, re, subprocess, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fightnight as FN, gfx                                                    # noqa: E402
from fightnight import Sprite, draw, flat_text, text_mask, e_out, e_in, e_io, e_back, clamp, fit_size          # noqa: E402

FPS = 30000 / 1001; SR = 48000; IT = 'ExtraBoldItalic'            # everything is drawn at the size of the reel: 1920x1080 or 1080x1920
LIME, INK, WHITE = FN.LIME, FN.INK, np.ones(3, np.float32); BLUE = np.array([22, 84, 236], np.float32) / 255
LIME_D, BLUE_D = np.array([158, 205, 18], np.float32) / 255, np.array([12, 52, 176], np.float32) / 255
# the beats of the card; 16 of them, 7.7 s at 125 a minute
T = {'day1': 0, 'day2': 1, 'place': 2, 'hour': 3, 'a': 4, 'a_hit': 6, 'vs': 8, 'b': 9, 'b_hit': 11, 'both': 12, 'go': 14, 'out': 15.5, 'end': 16}
LV = {'slam': -17.5, 'stamp': -18.0, 'whoosh': -21.0, 'hit': -18.0, 'voice': -15.0}        # LUFS before the master of look_mix.py, as in the hand-made reel 5.1


# ---------------------------------------------------------------- what the card says
COLOURS = 'white|black|blue|red|green|yellow|orange|pink|purple|grey|gray|lime|navy'
AND = re.compile(r'\s*[&+,]\s*|\s+and\s+', re.I)            # what stands between the two players of a pair


def stand_in(s):
    """Is this a word in the place of a name? The words that the app writes for somebody without a name ("Player", "Player 3", "Team A", "?", nothing) and those of
    the engine (reel_qa.py: "Pair A", "Unknown", "TBD"), with "Team" and a letter, a number or a colour. One word alone, "White", can be a name. Pure."""
    s = ' '.join(str(s or '').split()); return not s or bool(re.fullmatch(rf'player([ _-]*[0-9]+)?|(team|pair)([ _-]*[0-9]+|[ _-]+([a-z]|{COLOURS}))|unknown|tbd|\?+', s, re.I))


def pairs_of(m):
    """-> [the words of pair A, the words of pair B], or None when the match data does not name both. A title that the players gave goes first, then the
    names of the two players of a side, when both are known. Never a stand-in. Pure."""
    names, team = m.get('names') or {}, m.get('team') or {}; out = []
    for side, key in enumerate(('title_a', 'title_b')):
        t = str(m.get(key) or '').strip(); two = [str(names[k] or '').strip() for k in sorted(names) if team.get(k) == side]
        if t and not stand_in(t) and not any(stand_in(x) for x in AND.split(t)): out.append(t)
        elif len(two) == 2 and not any(stand_in(x) for x in two): out.append(' & '.join(two))
        else: return None
    return out


def can_draw(s):
    """A name or a place as the fonts here can draw it in capitals: without its emoji, or '' when a letter has no font."""
    import script_fonts as SF
    house = f'{FN.HL}/fonts/BarlowCondensed-{IT}.ttf'; s = ' '.join(str(s or '').split())
    if not s or not os.path.exists(house): return s          # no house font: the drawer says so
    c = SF.drawable(s, house); return c if c and SF.drawable(c.upper(), house) == c.upper() else ''


def pair_text(t):
    """The words of a pair that can be drawn, or '' when one of its names cannot: half a pair is no pair."""
    names = AND.split(t); seps = AND.findall(t); left = [can_draw(x) for x in names]
    if not all(left): return ''
    return can_draw(''.join(x + y for x, y in zip(left, [*seps, ''])))


def when(start):
    """-> ('SATURDAY', 'NIGHT', '19 DEC  17:20') from the start of the film, in the time at the court, or None."""
    from datetime import datetime
    s = str(start or '').strip()
    if not s: return None
    try: d = datetime.fromisoformat(re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', s)).replace(tzinfo=None); a, b = FN.when_line(d.isoformat(' ', 'minutes')).split(' ')
    except ValueError: return None
    return a, b, f"{d.day} {'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()[d.month - 1]}  {d:%H:%M}"


def day_of(m, start):
    """-> (the start that the card shows, has it a clock?). The day of the match ("played", of the request) goes before the day of the film: a phone can lose the date of its film, or give the day of a
    copy. The same day: the clock of the film. Without "played" it is the start of the film as it is. Pure."""
    played, start = str(m.get('played') or '').strip(), str(start or '').strip()
    if when(played) and not (when(start) and start[:10] == played[:10]): start = played
    return start, bool(re.match(r'\d{4}-\d\d-\d\d[T ]\d', start))


def words_of(m, start, names=True):
    """Every word of the card, and what the announcer says: {"day", "place", "hour", "a", "b", "named", "say": [(beat, line)], "else": {line: what to say when the
    voice cannot say it}, "left_out": what no font can draw}. A side whose names cannot be drawn is "THE OTHER PAIR". names=False: a card without names and place."""
    start, clock = day_of(m, start); w = when(start); P = pairs_of(m) if names else None; venue = str(m.get('venue') or '').strip() if names else ''; lost = []

    def keep(s, f):
        c = f(s); lost.append(s) if c != ' '.join(s.split()) else None; return c
    venue = keep(venue, can_draw) if venue else ''; sides = [keep(t, pair_text) for t in P] if P else ['', '']; named = any(sides); OTHER = 'The other pair'
    day = list(w[:2]) if w else ['PADEL', 'TIME']; a, b = [t or OTHER for t in sides] if named else ('ONE COURT', 'TWO TEAMS')
    speak = lambda s: bool(re.fullmatch(r"[A-Za-zÀ-ɏ0-9 '&.+,-]+", s))          # the voice reads Latin letters only: another script is shown and not said

    def call(i):
        """What is said for a side: its names, or the names that the voice can read, or which side it is."""
        t = (a, b)[i]; two = AND.split(t); said = [x for x in two if speak(x)]
        if len(said) == len(two): return ' and '.join(two)
        return f"{' and '.join(said)}, and partner" if said else ('The first pair', 'The second pair')[i]
    hour = w[2] if w else ''; say = [(0.05, ' '.join(day).capitalize() + '!')]; other = {}
    if w and not clock: say = [(0.05, f'{day[0].capitalize()} padel!')]; day = [day[0], 'PADEL']; hour = hour.split('  ')[0]          # a day without a clock is no night and no morning
    if venue: line = f'At {venue}!' if speak(venue) else 'At the court!'; say.append((T['place'] + 0.1, line)); other[line] = 'At the court!'
    if named:
        for i, at in ((0, T['a'] + 0.1), (1, T['vs'] + 0.05)):
            s = call(i); line = ('Versus! ' if i else '') + s + (', together!' if not i and ' and ' in s and 'partner' not in s else '!'); say.append((at, line)); other[line] = ('The first pair!', 'Versus! The second pair!')[i]
    else: say.append((T['vs'] - 0.8, 'One court, two teams!'))
    say.append((T['go'] + 0.02, 'Game on!'))
    # whole phrases: two speech models heard "Versus!" and "Two teams!" alone, and a pair without "together", wrong; in these phrases they heard every word
    return {'day': day, 'place': venue.upper(), 'hour': hour, 'a': a.upper(), 'b': b.upper(), 'named': named, 'say': say, 'else': other, 'left_out': lost}


def two_lines(s):
    """The words of a pair on at most two lines, as equal as they go; "&" stays at the end of the first."""
    w = s.split(' ')
    if len(w) < 2: return [s]
    cut = [i for i in range(1, len(w)) if w[i] != '&'] or [1]; i = min(cut, key=lambda i: (w[i - 1] != '&' and '&' in w, abs(len(' '.join(w[:i])) - len(' '.join(w[i:]))))); return [' '.join(w[:i]), ' '.join(w[i:])]


# ---------------------------------------------------------------- shapes
def poly(cv, pts, col, a=1.0):
    p = np.asarray(pts, np.float64); x0, y0 = np.maximum(0, np.floor(p.min(0)).astype(int) - 2); x1, y1 = np.minimum([cv.shape[1], cv.shape[0]], np.ceil(p.max(0)).astype(int) + 3)
    if x1 <= x0 or y1 <= y0: return
    m = np.zeros((y1 - y0, x1 - x0), np.uint8); cv2.fillPoly(m, [np.round((p - [x0, y0]) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    k = m[..., None].astype(np.float32) * (a / 255); r = cv[y0:y1, x0:x1]; r *= 1 - k; r += k * np.asarray(col, np.float32)


def slab(text, size, bg, fg, pad=0.42, skew=0.22):
    """A plate with cut ends and italic letters."""
    m = text_mask(text, size, IT, 0.01, pad=2); th, tw = m.shape; h = max(int(size * 1.06), th + 8); px = int(size * pad); sk = int(h * skew); w = tw + 2 * px + sk; im = np.zeros((h + 4, w + 4), np.uint8)
    cv2.fillPoly(im, [np.array([[sk + 2, 2], [w + 2, 2], [w - sk + 2, h + 2], [2, h + 2]], np.int32)], 255, cv2.LINE_AA)
    a = im.astype(np.float32) / 255; L = np.zeros_like(a); y = (h - th) // 2 + 2; L[y:y + th, px + sk // 2:px + sk // 2 + tw] = m
    return Sprite(np.concatenate([np.asarray(bg) * (a * (1 - L))[..., None] + np.asarray(fg) * L[..., None], np.maximum(a, L)[..., None]], 2).astype(np.float32))


def fit_slab(text, size, room, *c):
    s = slab(text, size, *c)
    while s.w > room and size > 8: size *= 0.94; s = slab(text, size, *c)
    return s


def ball_sprite(r):
    n = 2 * r + 8; yy, xx = np.mgrid[0:n, 0:n].astype(np.float32); c = n / 2; a = np.clip(r - np.hypot(xx - c, yy - c) + 0.5, 0, 1); rim = np.clip(r * 0.90 - np.hypot(xx - c, yy - c) + 0.5, 0, 1)
    sh = 1.04 - 0.22 * np.clip(((xx - c) + (yy - c)) / (1.4 * r), 0, 1); seam = np.zeros((n, n), np.uint8)
    for s in (-1, 1): cv2.ellipse(seam, (int(c + s * r * 1.28), int(c)), (int(r * 0.95), int(r * 1.05)), 0, 0, 360, 255, max(2, int(r * 0.09)), cv2.LINE_AA)
    s = (seam.astype(np.float32) / 255 * rim)[..., None]; rgb = (LIME * sh[..., None]) * (1 - s) + WHITE * s; rgb = rgb * rim[..., None] + INK * (1 - rim[..., None])
    return Sprite(np.concatenate([rgb * a[..., None], a[..., None]], 2).astype(np.float32))


def racket(h, face, line, trim, dots):
    """A padel racket h pixels tall, standing up: a round face with holes, an open throat, a wound grip. The anchor is the middle of the face."""
    q = 3; H = int(h * q); W = int(h * 0.62 * q); im = np.zeros((H, W, 3), np.uint8); al = np.zeros((H, W), np.uint8); cx = W / 2; u = H; c255 = lambda c: tuple(float(v) * 255 for v in c)
    rx, ry = 0.283 * u, 0.305 * u; cy = 0.325 * u; ang = np.linspace(0, 2 * np.pi, 180)

    def head(k, low=0.0):       # a round top and sides that run down into the throat
        x = cx + (rx + k) * np.cos(ang); y = cy + (ry + k) * np.sin(ang); d = np.clip(np.sin(ang), 0, 1); return np.stack([cx + (x - cx) * (1 - 0.30 * d ** 3), y + low * d ** 4], 1)
    P = lambda *p: np.array(p, np.float64)
    def put(pts, col): z = [np.round(np.asarray(pts) * 8).astype(np.int32)]; cv2.fillPoly(im, z, c255(col), cv2.LINE_AA, 3); cv2.fillPoly(al, z, 255, cv2.LINE_AA, 3)
    gx = 0.036 * u
    put(P((cx - 0.150 * u, 0.56 * u), (cx + 0.150 * u, 0.56 * u), (cx + gx, 0.735 * u), (cx - gx, 0.735 * u)), line)
    put(P((cx - gx, 0.70 * u), (cx + gx, 0.70 * u), (cx + gx * 1.05, 0.965 * u), (cx - gx * 1.05, 0.965 * u)), line)
    put(P((cx - gx * 1.35, 0.955 * u), (cx + gx * 1.35, 0.955 * u), (cx + gx * 1.35, 0.99 * u), (cx - gx * 1.35, 0.99 * u)), trim)
    put(head(0), line); put(head(-0.026 * u), trim); put(head(-0.040 * u), face)
    band = np.zeros((H, W), np.uint8); cv2.fillPoly(band, [np.round(head(-0.040 * u) * 8).astype(np.int32)], 255, cv2.LINE_AA, 3)      # two diagonal stripes on the face, inside it
    st = np.zeros((H, W), np.uint8)
    for o in (0.0, 0.085): cv2.fillPoly(st, [np.round(P((cx - 0.4 * u, cy + (0.30 + o) * u), (cx + 0.4 * u, cy + (-0.02 + o) * u), (cx + 0.4 * u, cy + (0.035 + o) * u), (cx - 0.4 * u, cy + (0.355 + o) * u)) * 8).astype(np.int32)], 255, cv2.LINE_AA, 3)
    k = (np.minimum(band, st)[..., None] / 255.0); im = (im * (1 - k) + np.array(c255(trim)) * k).astype(np.uint8).copy()
    for i in range(-3, 4):
        for j in range(-3, 4):
            x, y = cx + i * 0.058 * u, cy - 0.015 * u + j * 0.058 * u
            if (x - cx) ** 2 + (y - cy) ** 2 < (0.19 * u) ** 2: cv2.circle(im, (int(x), int(y)), int(0.0125 * u), c255(dots), -1, cv2.LINE_AA)
    hole = P((cx - 0.062 * u, 0.655 * u), (cx + 0.062 * u, 0.655 * u), (cx, 0.725 * u)); put(P((cx - 0.105 * u, 0.62 * u), (cx + 0.105 * u, 0.62 * u), (cx + gx * .9, 0.745 * u), (cx - gx * .9, 0.745 * u)), line); cv2.fillPoly(al, [np.round(hole * 8).astype(np.int32)], 0, cv2.LINE_AA, 3)
    for i in range(6): y = (0.775 + i * 0.030) * u; cv2.line(im, (int(cx - gx), int(y + 0.018 * u)), (int(cx + gx), int(y)), c255(trim), max(1, int(0.0075 * u)), cv2.LINE_AA)
    im = cv2.resize(im, (W // q, H // q), interpolation=cv2.INTER_AREA).astype(np.float32) / 255; a = cv2.resize(al, (W // q, H // q), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    p = max(6, int(h * 0.02)); im = cv2.copyMakeBorder(im, p, p, p, p, cv2.BORDER_REPLICATE); a = cv2.copyMakeBorder(a, p, p, p, p, cv2.BORDER_CONSTANT)
    e = np.clip(cv2.GaussianBlur(cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (p | 1, p | 1))), (0, 0), 0.8), 0, 1)
    ax, ay = a.shape[1] / 2, p + 0.325 * h; sil = Sprite(np.concatenate([np.zeros(e.shape + (3,), np.float32), e[..., None]], 2).astype(np.float32), ax, ay)
    return Sprite(np.concatenate([im * a[..., None] + WHITE * (e * (1 - a))[..., None], np.maximum(e, a)[..., None]], 2).astype(np.float32), ax, ay), sil


class Card:
    def __init__(self, words, W, H, beat, picture=None):
        self.w, self.W, self.H, self.B = words, W, H, beat; tall = self.tall = H > W; self.u = u = min(W, H) / 1080
        self.mx = int(86 * u); room = W - 2 * self.mx; self.floor = int(H * (0.78 if not tall else 0.82)); self.band = int(H * (0.862 if not tall else 0.885))
        # the day, in the largest letters that fit
        size = 500 * u if not tall else 520 * u; one = min(fit_size(t, size, room, IT, -0.005) for t in words['day'])
        self.day = [flat_text(t, one if not tall else fit_size(t, size, room, IT, -0.005), c, IT, -0.005, shadow=s, sh=(0.022, 0.022)) for t, c, s in zip(words['day'], (INK, WHITE), (None, INK))]
        side = room - self._ink(self.day[1])[2] - 40 * u if not tall else room
        self.place = fit_slab(words['place'], 165 * u if not tall else 150 * u, side, INK, WHITE) if words['place'] else None; self.hour = fit_slab(words['hour'], 118 * u if self.place else 150 * u, side, BLUE, WHITE) if words['hour'] else None
        self.brand = self._brand(60 * u); self.vs = flat_text('VS', 560 * u, WHITE, IT, -0.02, outline=INK, ow=0.035, shadow=INK, sh=(0.03, 0.03))
        self.go = flat_text('GAME ON', fit_size('GAME ON', 430 * u, W * (0.80 if not tall else 0.86), IT, -0.005), LIME, IT, -0.005, outline=INK, ow=0.04, shadow=INK, sh=(0.03, 0.03))
        # the pairs, large
        rm = W * 0.62 if not tall else room; self.pair = []
        for t, c, s in ((words['a'], INK, None), (words['b'], WHITE, INK)):
            L = two_lines(t); z = min(fit_size(x, 330 * u if not tall else 300 * u, rm, IT, -0.005) for x in L); self.pair.append([flat_text(x, z, c, IT, -0.005, shadow=s, sh=(0.022, 0.022)) for x in L])
        half = W * 0.38
        self.names = [fit_slab(words[k], 104 * u, half if not tall else room, *c) for k, c in (('a', (LIME, INK)), ('b', (WHITE, INK)))] if words['named'] else None
        r = 880 * u if not tall else 860 * u; self.rk = [racket(r, np.array([44, 49, 58], np.float32) / 255, INK, LIME, LIME), racket(r, BLUE_D, INK, WHITE, WHITE)]; self.ball = ball_sprite(int(92 * u)); self.duo = None
        if picture is not None:        # one frame of the film as the floor of the first scene, in the lime of the card
            g = cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255; lo, hi = np.percentile(g, [2, 92]); g = np.clip((g - lo) / max(0.05, hi - lo), 0, 1) ** 0.8
            s = max(W / g.shape[1], H / g.shape[0]) * 1.12; g = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC); self.duo = (0.42 * np.clip(LIME_D * 0.55 * (1 - g[..., None]) + LIME * g[..., None], 0, 1) + 0.58 * LIME).astype(np.float32)

    @staticmethod
    def _ink(sp): a, b, c, d = sp.ink(); return a, b, c - a, d - b

    def _brand(self, size):
        """The mark: the app's own ball and the address, on a dark plate."""
        s = slab('kicksma.sh TV', size, INK, WHITE); n = int(s.h * 0.74); g = np.asarray(gfx.app_logo(n)).astype(np.float32) / 255; w = s.w + int(n * 0.95); im = np.zeros((s.h, w, 4), np.float32); mid = s.w // 3
        im[:, w - (s.w - mid):] = s.a[:, mid:]; im[:, mid:w - (s.w - mid)] = np.r_[INK, 1.0]; im[:, :mid] = 0; row = slab(' .' * 3, size, INK, INK).a; k = int(s.h * 0.22) + 6; im[:, k:w - (s.w - mid)] = np.r_[INK, 1.0]; im[:, :k] = row[:s.h, :k]
        im[:, w - (s.w - int(size * 0.42)):] = s.a[:, int(size * 0.42):]; y = (s.h - n) // 2; x = k + int(n * 0.10); r = im[y:y + n, x:x + n]; a = g[..., 3:4]; r[:] = r * (1 - a) + np.concatenate([g[..., :3] * a, a], 2); return Sprite(im)

    # ---- the court
    def field(self, t, team):
        """Flat colour, rays from the net, the wire of the cage, the floor with its lines."""
        W, H, u = self.W, self.H, self.u; col, dark = (LIME, LIME_D) if team == 0 else (BLUE, BLUE_D); cv = np.empty((H, W, 3), np.float32); cv[:] = col; cx, cy = W * 0.5, self.floor * 0.82; ph = t * 0.12 * (1 if team == 0 else -1); R = 1.3 * max(W, H); ray = col * 0.58 + dark * 0.42
        for k in range(12): a0 = 2 * math.pi * k / 12 + ph; a1 = a0 + math.pi / 12; poly(cv, [(cx, cy), (cx + R * math.cos(a0), cy + R * math.sin(a0)), (cx + R * math.cos(a1), cy + R * math.sin(a1))], ray)
        d = 59 * u; off = (t * 20 * u) % d; w = max(1, int(2.5 * u)); top = cv[:self.floor]
        for k in range(int(W / d) + 2):
            x = int(k * d + off - d)
            if 0 <= x < W - w: top[:, x:x + w] += (1 - top[:, x:x + w]) * 0.14
        for k in range(int(self.floor / d) + 1): y = int(k * d); top[y:y + w] += (1 - top[y:y + w]) * 0.14
        cv[self.floor:] = dark; cv[self.floor:self.floor + int(14 * u)] = WHITE; poly(cv, [(cx - 7 * u, self.floor), (cx + 7 * u, self.floor), (cx + 34 * u, H), (cx - 34 * u, H)], WHITE); return cv

    def tape(self, cv, t):
        """The net across the bottom: the white tape and the dark mesh under it. The names stand on it."""
        W, H, u, y0 = self.W, self.H, self.u, self.band; cv[y0:] = INK; d = 37 * u; off = (t * 30 * u) % d; w = max(1, int(3 * u))
        for k in range(int(W / d) + 2):
            x = int(k * d + off - d)
            if 0 <= x < W - w: cv[y0:, x:x + w] += (1 - cv[y0:, x:x + w]) * 0.11
        for k in range(1, int((H - y0) / d) + 1): y = int(y0 + k * d); cv[y:y + w] += (1 - cv[y:y + w]) * 0.11
        h = int(11 * u); cv[y0 - h:y0 + h] = WHITE; cv[y0 + int(6 * u):y0 + h] *= 0.86

    def seam(self, x, lean): return (x + lean, 0), (x - lean, self.H)
    def side(self, cv, right, x, lean):
        """The picture `right` on the right of the seam."""
        m = np.zeros(cv.shape[:2], np.uint8); a, b = self.seam(x, lean); cv2.fillPoly(m, [np.round(np.array([a, (self.W * 4, 0), (self.W * 4, self.H), b]) * 16).astype(np.int32)], 255, cv2.LINE_AA, 4); k = m[..., None].astype(np.float32) / 255; cv *= 1 - k; cv += right * k

    def net_at(self, x, y, lean, wid):
        """The left and the right edge of the net on its side at the row y, for the seam at x. Pure."""
        (a, _), (b, H) = self.seam(x, lean); m = a + (b - a) * y / H; w = wid + 30 * self.u; return m - w, m + w

    def net(self, cv, x, t, lean, wid):
        """The seam between the two teams: the net on its side."""
        (xt, _), (xb, H) = self.seam(x, lean); u = self.u; q = lambda a, b: [(xt + a, 0), (xt + b, 0), (xb + b, H), (xb + a, H)]; dx = (xb - xt) / H; (a, b), (c, d) = self.net_at(x, 0, lean, wid), self.net_at(x, H, lean, wid); poly(cv, [(a, 0), (b, 0), (d, H), (c, H)], INK)
        for k in range(-3, int(H / (37 * u)) + 3):
            y = k * 37 * u + (t * 110 * u) % (37 * u)
            for s in (-1, 1): a, b = s * wid * 0.62, s * (wid + 30 * u); poly(cv, [(xt + dx * y + a, y), (xt + dx * y + b, y), (xt + dx * y + b, y + 3.5 * u), (xt + dx * y + a, y + 3.5 * u)], WHITE, 0.5)
        for o in (-wid - 10 * u, wid + 7 * u): poly(cv, q(o, o + 3.5 * u), WHITE, 0.5)
        poly(cv, q(-wid * 0.55, wid * 0.55), WHITE); poly(cv, q(wid * 0.55 - 7 * u, wid * 0.55), INK, 0.18)

    # ---- one picture
    def shake(self, b):
        x = y = 0.0
        for k, amp in (('day1', 13), ('day2', 13), ('place', 8), ('hour', 7), ('a', 14), ('a_hit', 16), ('vs', 27), ('b', 12), ('b_hit', 16), ('both', 16), ('go', 30)):
            v = (b - T[k]) * self.B
            if 0 <= v < 0.34: z = amp * self.u * (1 - v / 0.34) ** 2; x += z * math.sin(v * 110); y += z * math.cos(v * 88)
        return x, y

    def middle(self):
        """What lands on the net between the two sides, and its size: VS between two pairs, and the ball when there are no pairs to name."""
        return (self.vs, 1.0) if self.w['named'] else (self.ball, 1.9)

    def slam(self, cv, sp, s, b, at, x, y, s0=1.6):
        """Words that land on their beat: large and fast, then still."""
        k = clamp((b - at) * self.B / 0.16 + 1)
        if k <= 0: return
        v = (b - at) * self.B; z = 1 + s0 * (1 - e_in(k)) if k < 1 else 1 + 0.04 * math.exp(-v * 9) * math.cos(v * 40) + 0.006 * (b - at); draw(cv, sp, x, y, s * z, 0, min(1, k * 1.6))

    def left(self, sp, x): i = sp.ink(); return x + sp.w / 2 - i[0]
    def right_(self, sp, x): i = sp.ink(); return x - (i[2] - sp.w / 2)
    def mid(self, sp, y): i = sp.ink(); return y + sp.h / 2 - (i[1] + i[3]) / 2

    def star(self, cv, x, y, v, col):
        """The burst of a hit: short spikes that fly out."""
        if not 0 <= v < 0.30: return
        k = e_out(v / 0.30); u = self.u
        for i in range(14): a = i * 2 * math.pi / 14 + 0.2; r0, r1 = (90 + 330 * k) * u, (90 + 330 * k + (190 if i % 2 else 110) * (1 - k)) * u; w = 13 * u * (1 - k); c, s = math.cos(a), math.sin(a); poly(cv, [(x + r0 * c - w * s, y + r0 * s + w * c), (x + r0 * c + w * s, y + r0 * s - w * c), (x + r1 * c, y + r1 * s)], col)

    def swing(self, cv, i, b, hit, x, y):
        """The racket of a side comes in, meets the ball on its beat and follows through; the ball flies at the viewer. i: the side."""
        d = 1 if i == 0 else -1; v = (b - hit) * self.B; W, u = self.W, self.u; sp, sil = self.rk[i]; come = e_out(clamp((b - hit + 2.0) / 0.8))
        rot = d * (38 - 14 * come) if v < -0.17 else d * (24 - 62 * e_in(clamp(1 + v / 0.17))) if v < 0 else d * (-38 - 14 * e_out(clamp(v / 0.35)))
        px, py = x + d * (1 - come) * W * 0.75 - d * 30 * u * (1 if v > 0 else 0) * e_out(clamp(v / 0.3)), y + 26 * u * math.sin(b * 1.3); draw(cv, sil, px + 17 * u, py + 15 * u, 1, rot, 0.30); draw(cv, sp, px, py, 1, rot, 1, blur=(min(110 * u, (1 - come) * 300 * u), 0))
        fx, fy = x - d * 150 * u, y - 30 * u                                       # where they meet
        if v < 0:
            k = clamp(1 + v / (1.15 * self.B))
            if k > 0: z = 1 - k; draw(cv, self.ball, fx - d * z * W * 0.62, fy + (-560 * z + 760 * z * z) * u, 0.55 + 0.45 * k, d * -300 * z, 1, blur=(38 * u, 16 * u))
        else:
            k = clamp(v / 0.42)
            if k < 1: draw(cv, self.ball, fx - d * k * W * 0.50, fy - k * 420 * u, 1 + 5.5 * k * k, d * 200 * k, 1, blur=(60 * u * k + 10, 30 * u * k))
            self.star(cv, fx, fy, v, WHITE)

    def frame(self, t):
        b = t / self.B; W, H, u, tall, mx = self.W, self.H, self.u, self.tall, self.mx; sx, sy = self.shake(b); lean, wid = (150 * u, 75 * u) if not tall else (110 * u, 62 * u); far = lean + wid + 60 * u
        x_in, x_out = clamp((b - (T['vs'] - 0.65)) / 0.65), clamp((b - (T['b'] - 0.45)) / 0.55)
        if b < T['a']:                                     # the day, the place, the hour
            if self.duo is not None: z = 1 + 0.02 * b; h, w = self.duo.shape[:2]; cv = cv2.warpAffine(self.duo, np.float32([[z, 0, W / 2 - z * w / 2 - 12 * b * u], [0, z, H / 2 - z * h / 2]]), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            else: cv = self.field(t, 0)
            i1, i2 = self._ink(self.day[0]), self._ink(self.day[1]); gap = 58 * u; y0 = 0.5 * (H - i1[3] - i2[3] - gap) + 34 * u if not tall else H * 0.32; y1, y2 = y0 + i1[3] / 2, y0 + i1[3] + gap + i2[3] / 2
            draw(cv, self.brand, mx + self.brand.w / 2 + sx, (y0 - 34 * u) / 2 + 10 * u + sy, 1); self.slam(cv, self.day[0], 1, b, T['day1'] - 0.0, self.left(self.day[0], mx) + sx, self.mid(self.day[0], y1) + sy); self.slam(cv, self.day[1], 1, b, T['day2'], self.left(self.day[1], mx) + sx, self.mid(self.day[1], y2) + sy)
            row = [(s, T[k]) for s, k in ((self.place, 'place'), (self.hour, 'hour' if self.place else 'place')) if s is not None]
            for j, (s, at) in enumerate(row):
                k = e_out(clamp((b - at + 0.30) * self.B / 0.24)); v = (1 - k) * W * 0.7
                if b <= at - 0.30: continue
                if not tall: X, Y = mx + i2[2] + 44 * u, (y2 - i2[3] / 2 + s.h / 2 if j == 0 and len(row) > 1 else y2 + i2[3] / 2 - s.h / 2)
                else: X, Y = mx, y2 + i2[3] / 2 + 60 * u + s.h / 2 + j * (row[0][0].h + 26 * u)
                draw(cv, s, X + s.w / 2 + v + sx, Y + sy, 1, 0, 1, blur=(min(80 * u, v * 0.12), 0))
            k = clamp((b - (T['a'] - 0.55)) / 0.55)
            if k > 0: X = -far + (W + 2 * far) * e_io(k); new = self.field(t, 0); self.tape(new, t); old = cv; cv = new; self.side(cv, old, X, lean); self.net(cv, X, t, lean, wid)
        elif b < T['both']:                                # one side, the net with VS, the other side
            def scene(i):
                c = self.field(t, i); self.tape(c, t); at, hit = (T['a'], T['a_hit']) if i == 0 else (T['b'], T['b_hit']); L = self.pair[i]; hs = [self._ink(q)[3] for q in L]; gap = 46 * u; full = sum(hs) + gap * (len(L) - 1)
                self.swing(c, i, b, hit, (W * (0.80 if i == 0 else 0.20)) if not tall else W * 0.5, H * (0.40 if not tall else 0.25)); y = (self.band * 0.5 - full / 2) if not tall else H * 0.675 - full / 2
                for j, q in enumerate(L):
                    y0 = y + hs[j] / 2 + sy; y += hs[j] + gap; X = (self.left(q, mx) if i == 0 else self.right_(q, W - mx)) if not tall else W / 2 - ((q.ink()[0] + q.ink()[2]) / 2 - q.w / 2); self.slam(c, q, 1, b, at + j * 0.75, X + sx, self.mid(q, y0))
                return c
            X = W + far + (W * 0.5 - W - far) * e_out(x_in) if b < T['b'] - 0.45 else W * 0.5 - (W * 0.5 + far) * e_in(x_out)
            if x_in <= 0: cv = scene(0)
            elif x_out >= 1: cv = scene(1)
            else: cv = scene(0); self.side(cv, scene(1), X, lean); self.net(cv, X, t, lean, wid)
            if x_in > 0 and x_out < 1: self.slam(cv, *self.middle(), b, T['vs'], X + 14 * u + sx, H * 0.46 + sy, 1.9)
            f = max(clamp(1 - (b - T['a']) * self.B / 0.10), clamp(1 - abs(b - T['vs']) * self.B / 0.09)); cv += (WHITE - cv) * (0.85 * f)
        else:                                              # both sides, VS, GAME ON
            k = e_out(clamp((b - T['both']) * self.B / 0.30)); cv, r = self.field(t, 0), self.field(t, 1); X = W * 0.5; v = (b - T['both']) * self.B; beat = 1 + 0.03 * math.exp(-((b % 1) * self.B) * 9)
            for i, c in ((0, cv), (1, r)):
                d = -1 if i == 0 else 1; x, y = (W * (0.5 + d * 0.255), H * 0.40) if not tall else (W * (0.5 + d * 0.23), H * 0.40); x += d * (1 - k) * W * 0.6; sp, sil = self.rk[i]; z = (0.98 if not tall else 0.86) * beat; rot = -d * -20 + d * 3 * math.sin(b * 1.6)
                draw(c, sil, x + 17 * u + sx, y + 15 * u + sy, z, rot, 0.30); draw(c, sp, x + sx, y + sy, z, rot, 1, blur=((1 - k) * 120 * u, 0))
            self.side(cv, r, X, lean); y = (self.band + H) / 2 + 6 * u
            for f in ((self.net, X, t, lean, wid * 0.72), (self.tape, t)) if tall or not self.names else ((self.tape, t), (self.net, X, t, lean, wid * 0.72)): f[0](cv, *f[1:])       # the mark stands in the middle of the tape: the seam ends above it
            dim = clamp((b - T['go'] + 0.1) / 0.25)
            if self.names:
                for i, s in enumerate(self.names):
                    q = e_back(clamp((b - T['both'] - 0.3 - 0.2 * i) * self.B / 0.24)); d = -1 if i == 0 else 1; px, py = (W * (0.5 + d * 0.262) + (-14 if i == 0 else 4) * u, y) if not tall else (W / 2, H * (0.665 + 0.075 * i))
                    if q > 0: draw(cv, s, float(np.clip(px, s.w / 2 + 20 * u, W - s.w / 2 - 20 * u)) + sx, py + (1 - q) * 300 * u + sy, 1)
            if tall or not self.names:
                q = e_back(clamp((b - T['both'] - 0.3) * self.B / 0.24)); s = self.brand; draw(cv, s, W / 2 + sx, y + (1 - q) * 300 * u, min(1.35, W * 0.8 / s.w)) if q > 0 else None
            if b < T['go'] - 0.05: z = 1 + 0.8 * (1 - e_out(clamp((b - T['both']) * self.B / 0.22))); draw(cv, self.middle()[0], X + 10 * u + sx, H * (0.42 if not tall else 0.40) + sy, 0.82 * self.middle()[1] * z * beat)
            if dim > 0: cv *= 1 - 0.36 * dim
            if b > T['go'] - 0.32:
                k = clamp((b - T['go'] + 0.32) / 0.32); v = (b - T['go']) * self.B; z = 1 + 2.2 * (1 - e_in(k)) if k < 1 else 1 + 0.05 * math.exp(-v * 8) * math.cos(v * 36) + 0.012 * (b - T['go']); draw(cv, self.go, W / 2 + sx, H * (0.44 if not tall else 0.41) + sy, z, 0, min(1, k * 2))
            f = max(clamp(1 - (b - T['both']) * self.B / 0.10), clamp(1 - abs(b - T['go']) * self.B / 0.08) * 0.8); cv += (WHITE - cv) * (0.85 * f)
        return np.clip(cv * 255 + 0.5, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- the sound
def said(text, models, cache=None):
    """One line of the announcer, or None when the voice cannot speak here: a reel without a line is better than no reel, and look_checks.py names the line. The file in the
    cache has a sum of the text in its name: two names that differ only in their accents are two files."""
    import hashlib, round_sound as RS
    f = f"{cache}/{re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')}-{hashlib.md5(text.encode()).hexdigest()[:6]}.wav" if cache else None
    try: return RS.announcer_line(text, models, cache=f)
    except Exception as e: print('no announcer for', text, type(e).__name__, str(e)[:200]); return None


def sound(words, beat, dur, models, cache=None):
    """-> (samples (n, 2), the lines [{"text", "from", "to"}]). The announcer is Kokoro am_onyx at its own speed; a line waits for the one before it."""
    import round_sound as RS
    rng = np.random.default_rng(3); n = int(dur * SR); S = np.zeros(n); V = np.zeros(n); at = lambda k: int(round(k * beat * SR)); hit, boom, stamp = FN.impact(rng, 0.9, 0.8, 0.0, 0.7), FN.impact(rng, 1.6, 1.0, 0.25, 0.6), FN.stamp(rng); air = FN.whoosh(rng, 0.45); ball = RS.thump(0.22, 240, 90)

    def put(D, x, i, g):
        a = max(0, i); x = np.asarray(x)[a - i:]; e = min(n, a + len(x))
        if e > a: D[a:e] += x[:e - a] * g
    fx = lambda x, k, lv, early=0.005: put(S, x, at(k) - int(early * SR), RS.gain_to(np.asarray(x)[:int(0.5 * SR)], lv))
    for k, x, d in (('day1', boom, 0), ('day2', hit, -1), ('a', hit, -1), ('vs', boom, 2), ('b', hit, -1), ('both', boom, 0), ('go', boom, 2)): fx(x, T[k], LV['slam'] + d)
    for k in ('place', 'hour'):
        if words[k]: fx(stamp, T[k] if words['place'] else T['place'], LV['stamp'], 0.01)
    for k in ('a_hit', 'b_hit'): fx(ball, T[k], LV['hit']); fx(hit, T[k], LV['hit'] - 5)
    for k in (T['a'] - 0.8, T['vs'] - 0.9, T['b'] - 0.7): fx(air, k, LV['whoosh'], 0)
    u = FN.riser(rng, 2 * beat); put(S, u, at(T['go']) - len(u), RS.gain_to(u, LV['whoosh'] - 1)); fx(FN.sub_drop(1.6), T['vs'], LV['slam'] - 4)
    lines = speech(S, V, [(at(k), text) for k, text in words['say']], words.get('else') or {}, models, cache)
    x = S + V; p = np.abs(x).max(); x = x * min(1.0, 0.89 / max(p, 1e-9)); return np.stack([x, x], 1).astype(np.float32), lines, min(1.0, 0.89 / max(p, 1e-9))


def speech(S, V, say, other, models, cache=None):
    """The lines of an opening: say [(sample, text)] into V, and S (the effects) goes down under each. A line that the voice cannot say has its other words, without
    the name. -> [{"text", "from", "to", "over_fx": dB over the effects}]"""
    import round_sound as RS
    lines = []; free = 0; n = len(V)

    def put(D, x, i, g): e = min(n, i + len(x)); D[i:e] += x[:e - i] * g
    for start, text in say if os.environ.get('VOICE', '1') == '1' else []:
        v = said(text, models, cache)
        if v is None and other.get(text, text) != text: text = other[text]; v = said(text, models, cache)
        if v is None: continue
        a = max(start, free)
        if a >= n: continue
        e = a + int(RS.audible_end(v, 30) * SR); free = e + int(0.04 * SR)
        if e > n: v = v[:max(0, n - a)]; w = min(len(v), int(0.03 * SR)); v = np.r_[v[:len(v) - w], v[len(v) - w:] * np.linspace(1, 0, w)]
        g = RS.gain_to(v[:max(1, min(e, n) - a)], LV['voice']); put(V, v, a, g); lines.append({'text': text, 'from': round(a / SR, 3), 'to': round(min(e, n) / SR, 3), 'over_fx': None}); w0 = slice(max(0, a - int(0.03 * SR)), min(e, n))
        env = np.ones(n); env[w0] = 10 ** (-11 / 20); k0 = int(0.06 * SR); env = np.convolve(np.pad(env, k0, 'edge'), np.ones(2 * k0 + 1) / (2 * k0 + 1), 'valid')[:n]; S *= env; lines[-1]['over_fx'] = round(RS.loudness(V[w0]) - RS.loudness(S[w0]), 1)
    return lines


def beats(beat):
    """How the 16 beats of the card fit the tempo: a slow track counts two of them as one of its beats. -> the beat that the card is drawn with.
    The card stays between 5 and 10 s, and it always ends on a beat of the track."""
    b = beat if 0.05 <= beat <= 5 else 0.48          # no tempo of a track
    while 16 * b > 9.8: b /= 2
    while 16 * b < 5.2: b *= 2
    return b


def write_video(frame, n, W, H, x, out):
    """The pictures frame(second) and the samples x, as one file."""
    import soundfile as sf
    from concurrent.futures import ThreadPoolExecutor
    sf.write(out + '.wav', x, SR, subtype='FLOAT')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', '30000/1001', '-i', '-', '-i', out + '.wav', '-map', '0:v', '-map', '1:a', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
                          '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-movflags', '+faststart', out], stdin=subprocess.PIPE)
    cv2.setNumThreads(1); jobs = int(os.environ.get('OPEN_JOBS') or min(6, os.cpu_count() or 1))      # a few pictures at once, written in their order
    with ThreadPoolExecutor(jobs) as ex:
        for i in range(0, n, 2 * jobs):
            for fr in ex.map(lambda j: frame(j / FPS), range(i, min(n, i + 2 * jobs))): p.stdin.write(fr.tobytes())
    p.stdin.close()
    if p.wait(): sys.exit('the opening: ffmpeg failed')
    os.remove(out + '.wav')


def write_list(out, n, beat, w, lines, poster, **more):
    """<out>.json: what is in the opening, for look_mix.py, opening_shots.py and look_checks.py. more: "kind" ("card", "players"), "hits" (each slam and its beat of the card)."""
    json.dump({'n': n, 'beat': beat, 'track_beat': float(os.environ.get('BEAT') or 0), 'named': w['named'], 'left_out': w['left_out'], 'words': {k: w[k] for k in ('day', 'place', 'hour', 'a', 'b')}, 'lines': lines, 'poster': round(poster, 3), **more}, open(os.path.splitext(out)[0] + '.json', 'w'), indent=1, ensure_ascii=False)


def main():
    match, out = sys.argv[1:3]; tall = os.environ.get('TALL') == '1'; W, H = (1080, 1920) if tall else (1920, 1080); beat = beats(float(os.environ.get('BEAT') or 0.48)); m = json.load(open(match)); w = words_of(m, os.environ.get('START'), os.environ.get('NAMES') != '0')
    pic = cv2.imread(os.environ['PICTURE']) if os.environ.get('PICTURE') and os.path.exists(os.environ['PICTURE']) else None; c = Card(w, W, H, beat, pic); n = round(16 * beat * FPS)
    x, lines, g = sound(w, beat, n / FPS - 0.03, f'{FN.HL}/models', os.environ.get('VOICES'))      # the sound ends a little before the picture, so the file is as long as its pictures
    write_video(c.frame, n, W, H, x, out); write_list(out, n, beat, w, lines, (T['go'] - 0.45) * beat, kind='card', hits=[{'beat': T[k], 'what': k} for k in ('day1', 'day2', 'a', 'vs', 'b', 'both', 'go')])
    print('wrote', out, n, 'pictures', 'names' if w['named'] else 'no names', *(['| no font for', len(w['left_out']), 'of the texts, or for a part of them'] if w['left_out'] else []))


if __name__ == '__main__': main()
