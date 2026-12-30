"""The round title over the live picture: "ROUND 3" and one line of facts, in the look of the opening (versus.py).

    import round_title as RT
    n = RT.write_pngs('ROUND 3', '34 SECONDS  ·  23 SHOTS  ·  ERIK SERVES', out_dir, final=False)
    # out_dir/000.png ... : RGBA bands of 1920 x BAND_H design pixels (times SCALE), one for each frame at 29.97 fps
    RT.TIMES                # when the slab comes in, the words hit, the facts arrive, all of it leaves (seconds)

Numbers and text in, overlay pictures out: nothing here knows a film. The caller lays the band over its clip
(ffmpeg overlay, from the clip's first frame) at a place where it covers no player and no ball, and puts the effects
of round_sound.py at TIMES['hit'] and TIMES['out0']. A dark slab with moving stripes slides in from the left; the
words slam in from 2.4 times their size and flash white on the hit, with a short shake; the facts come in on a lime
plate from the right; at TIMES['out0'] all of it leaves to the right and is gone at TIMES['out1']. "FINAL ROUND" has
lime words on a slab with blue stripes. `lane` is the room in which it moves: outside it nothing is drawn, so on its
way in and out the slab goes over no other text (look_place.lane). Barlow Condensed ExtraBold Italic (gfx.py: HL_HOME/fonts, SCALE).

    python round_title.py "ROUND 3" "34 SECONDS · 23 SHOTS" out.png [t ...]    # a sheet of those moments, to look
"""
import json, math, os, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx                                                     # noqa: E402

FPS = 30000 / 1001
BAND_W, BAND_H = 1920, 300
TIMES = {'slab': 0.22, 'text0': 0.10, 'hit': 0.30, 'sub0': 0.36, 'sub1': 0.60, 'out0': 1.34, 'out1': 1.60}
BLUE = (60, 110, 255)
TOP, SLAB_H, LEAN, SHAKE = 18, 196, 46, (11, 7)       # design px: the slab in its band, how far it leans, how far a hit shakes it
MARGIN = 24                                            # px between a title and the side of the picture, at least
SOFT = 48                                              # px: how softly a title goes away at the side of its lane, at most


def n_frames(fps=FPS):
    """Frames of the band: the last one is clear."""
    return int(math.ceil(TIMES['out1'] * fps)) + 1


def e_out(x): x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3
def e_in(x): x = min(1.0, max(0.0, x)); return x ** 3
def e_back(x):
    x = min(1.0, max(0.0, x)); c = 1.70158; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


class Title:
    def __init__(self, head, sub, final=False, z=1.0, dx=0.0, room=BAND_W, lane=None):
        """z: how large (1 = the size of the design); dx: how far the middle stands from the middle of the picture; room: the width of the picture. A title that
        does not fit in the room with MARGIN on each side, in its widest moment (the lean of the slab and the shake), is made smaller until it does.
        lane: (x0, y0, x1, y1) where the title may be seen while it moves, x from the middle of the band; None for a side that is open."""
        head, sub = (v and ' '.join(filter(None, map(str.strip, v.splitlines()))) for v in (head, sub))      # a title is one line: a line break in it is a space
        gfx.reel_scale(); self.K = gfx.K; self.final = final; self.dx = dx
        self.col = BLUE if final else gfx.LIME; half = room / 2 - abs(dx) - MARGIN
        for _ in range(12):
            self.z = z; self.head = self._words(head, (158 if final else 150) * z, gfx.LIME if final else gfx.WHITE, gfx.INK, 10 * z); size = 44 * z; most = max(self.head.width / self.K, 2 * half * 0.7)
            self.sub = self._plate(sub, gfx.LIME, gfx.INK, size, 26 * z, 16 * z) if sub else None
            if self.sub and self.sub.width / self.K > most: k = max(0.6, most / (self.sub.width / self.K)); self.sub = self._plate(sub, gfx.LIME, gfx.INK, size * k, 26 * z * k, 16 * z * k)
            self.sw = max(self.head.width, self.sub.width if self.sub else 0) / self.K + 240 * z; need = self.sw / 2 + (LEAN + SHAKE[0]) * z
            if need <= half: break
            z *= max(0.3, half / need * 0.995)
        self.lane = self._lane(lane) if lane and any(v is not None for v in lane) else None

    def _lane(self, lane):
        """How much of the title is seen in each column and each row of the band (0..1): all of it where it stands, softly less up to the end of its lane, nothing outside."""
        out = []
        for size, mid, i in ((BAND_W, BAND_W / 2, 0), (BAND_H, 0, 1)):
            at = (np.arange(int(round(size * self.K))) + 0.5) / self.K - mid; m = np.ones(len(at), np.float32)
            for v, stand, way in ((lane[i], self.box()[i], 1), (lane[i + 2], self.box()[i + 2], -1)):
                if v is not None: m = np.minimum(m, np.clip((at - v) * way / max(1.0, min(SOFT, (stand - v) * way)), 0, 1))
            out.append(m)
        return out

    def box(self):
        """The design box inside the band that the title needs in its widest moment: (x0, y0, x1, y1), x from the middle of the band."""
        z = self.z; return (self.dx - self.sw / 2 - SHAKE[0] * z, TOP - SHAKE[1] * z, self.dx + self.sw / 2 + (LEAN + SHAKE[0]) * z, TOP + SLAB_H * z + (-26 * z + self.sub.height / self.K if self.sub else 0) + SHAKE[1] * z)

    @staticmethod
    def _font(size, text=None):
        """Barlow Condensed ExtraBold Italic; with text that it has no letters for (a Thai or Cyrillic name in the
        facts), the first font of script_fonts.FALLBACKS that has them, else ValueError: never a missing-glyph box."""
        if text is None: return gfx.font(int(round(size)), 'ExtraBoldItalic')
        import script_fonts as SF
        house = f'{gfx.S}/fonts/BarlowCondensed-ExtraBoldItalic.ttf'; size = max(1, int(round(size)))
        if SF.has_glyphs(house, text): return gfx.font(size, 'ExtraBoldItalic')
        p, i = SF.pick(text, house)
        from PIL import ImageFont
        return ImageFont.truetype(p, size, index=i) if gfx.K == 1 else SF.ScaledFont(p, i, size, gfx.K)

    def _words(self, text, size, fill, shadow, off):
        import script_fonts as SF
        f = self._font(size, text); text = SF.ltr(text); tw = int(f.getlength(text)); h = int(size * 1.2)
        im, d = gfx._sheet('RGBA', (tw + 20 + int(2 * off), h + 20), (0, 0, 0, 0))
        d.text((10 + off, off), text, font=f, fill=shadow + (255,)); d.text((10, 0), text, font=f, fill=fill + (255,)); return im

    def _plate(self, text, bg, fg, size, pad=26, skew=16):
        import script_fonts as SF
        f = self._font(size, text); text = SF.ltr(text); tw = int(f.getlength(text)); h = int(size * 1.18)
        im, d = gfx._sheet('RGBA', (tw + 2 * pad + skew, h), (0, 0, 0, 0))
        d.polygon([(skew, 0), (tw + 2 * pad + skew, 0), (tw + 2 * pad, h), (0, h)], fill=bg + (255,))
        d.text((pad + skew // 2, -int(size * 0.06)), text, font=f, fill=fg + (255,)); return im

    def _put(self, c, img, x, y, alpha=1.0):
        K = self.K; x, y = int(round(x * K)), int(round(y * K))
        if alpha < 1: img = img.copy(); img.putalpha(img.split()[3].point(lambda v: int(v * alpha)))
        x0, y0 = max(0, x), max(0, y); x1, y1 = min(c.width, x + img.width), min(c.height, y + img.height)
        if x1 > x0 and y1 > y0: c.alpha_composite(img.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))

    def frame(self, t):
        """-> the RGBA band at t seconds from the clip's first frame."""
        c = self._frame(t)
        if self.lane is None: return c
        a = np.array(c); a[..., 3] = np.round(a[..., 3] * self.lane[0][None, :] * self.lane[1][:, None]); return Image.fromarray(a)

    def _frame(self, t):
        T = TIMES; K = self.K
        c, _ = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0))
        out = e_in((t - T['out0']) / (T['out1'] - T['out0'])); fade = 1 - out
        if t < 0 or fade <= 0.001: return c
        shake = (0.0, 0.0); z = self.z
        if T['hit'] <= t < T['hit'] + 0.24:
            u = (t - T['hit']) / 0.24; shake = (SHAKE[0] * z * np.sin((t - T['hit']) * 95) * (1 - u), SHAKE[1] * z * np.cos((t - T['hit']) * 80) * (1 - u))
        cx = BAND_W / 2 + self.dx + out * 2300 + shake[0]
        ka = e_out(t / T['slab']); sw = self.sw; top, h = TOP, SLAB_H * z
        x0 = cx - sw / 2 - (1 - ka) * 1600
        poly = [(x0 + LEAN * z, top), (x0 + sw + LEAN * z, top), (x0 + sw, top + h), (x0, top + h)]
        slab, ds = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0)); ds.polygon(poly, fill=gfx.INK + (226,))
        st, dst = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0)); ph = (t * 140) % 80
        for x in range(int(x0) - 200, int(x0 + sw) + 200, 80):
            dst.polygon([(x + ph, top), (x + 30 + ph, top), (x - 30 + ph, top + h), (x - 60 + ph, top + h)], fill=self.col + (40,))
        mask, dm = gfx._sheet('L', (BAND_W, BAND_H), 0); dm.polygon(poly, fill=255)
        slab.alpha_composite(Image.composite(st, Image.new('RGBA', st.size, (0, 0, 0, 0)), mask))
        gfx._pen(slab).polygon([(x0 + LEAN * z, top), (x0 + (LEAN + 16) * z, top), (x0 + 16 * z, top + h), (x0, top + h)], fill=self.col + (255,))
        self._put(c, slab, 0, shake[1], fade)
        if t >= T['text0']:
            k = e_out((t - T['text0']) / (T['hit'] - T['text0']))
            s = 2.4 - 1.4 * k if t < T['hit'] else 1 + 0.05 * np.exp(-(t - T['hit']) * 10) * np.cos((t - T['hit']) * 32)
            im = self.head.resize((max(2, int(self.head.width * s)), max(2, int(self.head.height * s))), Image.BILINEAR)
            a = min(1.0, (t - T['text0']) / 0.10) * fade
            hx = cx - im.width / K / 2; hy = top + 2 + self.head.height / K / 2 - im.height / K / 2 + shake[1]
            self._put(c, im, hx, hy, a)
            if T['hit'] <= t < T['hit'] + 0.14:
                fl = Image.new('RGBA', im.size, (255, 255, 255, 255)); fl.putalpha(im.split()[3])
                self._put(c, fl, hx, hy, 0.85 * (1 - (t - T['hit']) / 0.14) * fade)
        if self.sub is not None and t >= T['sub0']:
            k = e_back((t - T['sub0']) / (T['sub1'] - T['sub0']))
            self._put(c, self.sub, cx - self.sub.width / K / 2 + (1 - k) * 1400, top + h - 26 * z + shake[1], fade)
        return c


def write_pngs(head, sub, d, final=False, fps=FPS, **place):
    """The band of each frame as d/000.png ...; kept when d/key.json says the same title was made. place: z, dx, room and lane of Title. -> frames."""
    os.makedirs(d, exist_ok=True); n = n_frames(fps)
    want = {'head': head, 'sub': sub, 'final': bool(final), 'n': n, 'fps': float(fps), 'K': float(os.environ.get('SCALE') or 1), 'times': TIMES, 'place': place}
    key = os.path.join(d, 'key.json')
    old = None
    if os.path.exists(key):
        with open(key) as f: old = json.load(f)
    if old == want and os.path.exists(os.path.join(d, f'{n - 1:03d}.png')): return n
    T = Title(head, sub, final, **place)
    if os.path.exists(key): os.remove(key)          # a write that stops halfway leaves no key: the next call writes again
    for j in range(n): T.frame(j / fps).save(os.path.join(d, f'{j:03d}.png'), compress_level=1)
    j = n
    while os.path.exists(os.path.join(d, f'{j:03d}.png')): os.remove(os.path.join(d, f'{j:03d}.png')); j += 1   # frames of a longer title
    with open(key, 'w') as f: json.dump(want, f)
    return n


def covered_box(head, sub, t, final=False, **place):
    """The design box (x0, y0, x1, y1) inside the band where the band is not clear at time t, or None."""
    a = np.array(Title(head, sub, final, **place).frame(t))[:, :, 3]; K = gfx.K
    ys, xs = np.where(a > 8)
    if not len(xs): return None
    return (xs.min() / K, ys.min() / K, (xs.max() + 1) / K, (ys.max() + 1) / K)


if __name__ == '__main__':
    head, sub, out = sys.argv[1:4]; ts = [float(x) for x in sys.argv[4:]] or [0.15, 0.3, 0.9, 1.45]
    T = Title(head, sub, head.upper().startswith('FINAL'))
    ims = [T.frame(t) for t in ts]; W = ims[0].width; H = ims[0].height
    s = Image.new('RGB', (W, H * len(ims)), (90, 110, 130))
    for i, im in enumerate(ims): s.paste(im, (0, i * H), im)
    s.save(out); print(out)
