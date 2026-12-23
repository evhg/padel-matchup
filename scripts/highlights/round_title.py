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
lime words on a slab with blue stripes. Barlow Condensed ExtraBold Italic (gfx.py: HL_HOME/fonts, SCALE).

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


def n_frames(fps=FPS):
    """Frames of the band: the last one is clear."""
    return int(math.ceil(TIMES['out1'] * fps)) + 1


def e_out(x): x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3
def e_in(x): x = min(1.0, max(0.0, x)); return x ** 3
def e_back(x):
    x = min(1.0, max(0.0, x)); c = 1.70158; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


class Title:
    def __init__(self, head, sub, final=False):
        gfx.reel_scale(); self.K = gfx.K; self.final = final
        self.col = BLUE if final else gfx.LIME
        self.head = self._words(head, 158 if final else 150, gfx.LIME if final else gfx.WHITE, gfx.INK, 10)
        self.sub = self._plate(sub, gfx.LIME, gfx.INK, 44) if sub else None
        self.sw = max(self.head.width, self.sub.width if self.sub else 0) / self.K + 240

    @staticmethod
    def _font(size, text=None):
        """Barlow Condensed ExtraBold Italic; with text that it has no letters for (a Thai or Cyrillic name in the
        facts), the first font of script_fonts.FALLBACKS that has them, else ValueError: never a missing-glyph box."""
        if text is None: return gfx.font(size, 'ExtraBoldItalic')
        import script_fonts as SF
        house = f'{gfx.S}/fonts/BarlowCondensed-ExtraBoldItalic.ttf'
        if SF.has_glyphs(house, text): return gfx.font(size, 'ExtraBoldItalic')
        p, i = SF.pick(text, house)
        from PIL import ImageFont
        return ImageFont.truetype(p, size, index=i) if gfx.K == 1 else SF.ScaledFont(p, i, size, gfx.K)

    def _words(self, text, size, fill, shadow, off):
        import script_fonts as SF
        f = self._font(size, text); text = SF.ltr(text); tw = int(f.getlength(text)); h = int(size * 1.2)
        im, d = gfx._sheet('RGBA', (tw + 40, h + 20), (0, 0, 0, 0))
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
        T = TIMES; K = self.K
        c, _ = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0))
        out = e_in((t - T['out0']) / (T['out1'] - T['out0'])); fade = 1 - out
        if t < 0 or fade <= 0.001: return c
        shake = (0.0, 0.0)
        if T['hit'] <= t < T['hit'] + 0.24:
            u = (t - T['hit']) / 0.24; shake = (11 * np.sin((t - T['hit']) * 95) * (1 - u), 7 * np.cos((t - T['hit']) * 80) * (1 - u))
        cx = BAND_W / 2 + out * 2300 + shake[0]
        ka = e_out(t / T['slab']); sw = self.sw; top, h = 18, 196
        x0 = cx - sw / 2 - (1 - ka) * 1600
        poly = [(x0 + 46, top), (x0 + sw + 46, top), (x0 + sw, top + h), (x0, top + h)]
        slab, ds = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0)); ds.polygon(poly, fill=gfx.INK + (226,))
        st, dst = gfx._sheet('RGBA', (BAND_W, BAND_H), (0, 0, 0, 0)); ph = (t * 140) % 80
        for x in range(int(x0) - 200, int(x0 + sw) + 200, 80):
            dst.polygon([(x + ph, top), (x + 30 + ph, top), (x - 30 + ph, top + h), (x - 60 + ph, top + h)], fill=self.col + (40,))
        mask, dm = gfx._sheet('L', (BAND_W, BAND_H), 0); dm.polygon(poly, fill=255)
        slab.alpha_composite(Image.composite(st, Image.new('RGBA', st.size, (0, 0, 0, 0)), mask))
        gfx._pen(slab).polygon([(x0 + 46, top), (x0 + 62, top), (x0 + 16, top + h), (x0, top + h)], fill=self.col + (255,))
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
            self._put(c, self.sub, cx - self.sub.width / K / 2 + (1 - k) * 1400, top + h - 26 + shake[1], fade)
        return c


def write_pngs(head, sub, d, final=False, fps=FPS):
    """The band of each frame as d/000.png ...; kept when d/key.json says the same title was made. -> frames."""
    os.makedirs(d, exist_ok=True); n = n_frames(fps)
    want = {'head': head, 'sub': sub, 'final': bool(final), 'n': n, 'fps': float(fps), 'K': float(os.environ.get('SCALE') or 1), 'times': TIMES}
    key = os.path.join(d, 'key.json')
    old = None
    if os.path.exists(key):
        with open(key) as f: old = json.load(f)
    if old == want and os.path.exists(os.path.join(d, f'{n - 1:03d}.png')): return n
    T = Title(head, sub, final)
    if os.path.exists(key): os.remove(key)          # a write that stops halfway leaves no key: the next call writes again
    for j in range(n): T.frame(j / fps).save(os.path.join(d, f'{j:03d}.png'), compress_level=1)
    j = n
    while os.path.exists(os.path.join(d, f'{j:03d}.png')): os.remove(os.path.join(d, f'{j:03d}.png')); j += 1   # frames of a longer title
    with open(key, 'w') as f: json.dump(want, f)
    return n


def covered_box(head, sub, t, final=False):
    """The design box (x0, y0, x1, y1) inside the band where the band is not clear at time t, or None."""
    a = np.array(Title(head, sub, final).frame(t))[:, :, 3]; K = gfx.K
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
