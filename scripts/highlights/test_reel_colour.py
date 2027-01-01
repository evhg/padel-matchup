"""Tests of reel_colour.py: the grade of a clip, the veil of a low sun, what is not sure, and the drawing (render.py) with the colours of a clip. Plain asserts,
no real film: every picture is drawn here. python scripts/highlights/test_reel_colour.py [names of the groups]      (numpy, opencv, pillow, an ffmpeg with zscale;
about a minute. What a machine does not have is said, and its part is left out: the last line then gives the number of checks that did not run.)"""
import contextlib, glob, io, json, math, os, re, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
GROUPS = sys.argv[1:] or ['maths', 'veil', 'ball', 'film', 'draw', 'drawn ball']; n = [0]; LEFT_OUT = []
def without(why, *parts):
    """These parts cannot run here: the last line says it, with the number of their checks (the places in this file where they stand)."""
    for g in [g for g in GROUPS if g in parts]: GROUPS.remove(g); LEFT_OUT.append((why, len(re.findall(r'\bok\(', open(__file__).read().split(f"if '{g}' in GROUPS:")[-1].split("\nif '")[0]))))
def last_line(): return f'ok {n[0]} checks' + (f" ({'; '.join(dict.fromkeys(w for w, _ in LEFT_OUT))}: {sum(k for _, k in LEFT_OUT)} checks in {len(LEFT_OUT)} parts did not run)" if LEFT_OUT else '')
def ok(x, what):
    n[0] += 1
    if not x: print('FAIL', str(what)[:900]); sys.exit(1)


try: import cv2, numpy as np
except ImportError: without('no numpy or no opencv here', *GROUPS); print(last_line()); sys.exit(0)
import film_clips as fc, reel_colour as rc, reel_qa
cv2.setNumThreads(1); HLG = 'arib-std-b67'; H, W = 270, 480; STATS = [0.06, 0.48, 0.925]
SKIN = [(0.80, 0.58, 0.46), (0.62, 0.42, 0.32), (0.45, 0.29, 0.21), (0.90, 0.72, 0.62)]; COURT, GRASS, SKY = (0.20, 0.38, 0.62), (0.28, 0.42, 0.22), (0.62, 0.72, 0.80)
A = lambda *c: np.array(c, np.float32)
def strong(x): return (x.max(-1) - x.min(-1)) / np.maximum(x.max(-1), 1e-4)


def scene(seed=0, move=0, light=1.0):
    """A made-up court as the plain picture (R, G, B, 0 to 1): sky, green, a blue court with white lines, dark beams and a net, and people who stand somewhere else for each seed."""
    p = np.zeros((H, W + 80, 3), np.float32); p[:110] = np.linspace(A(*SKY) * 1.1, A(*SKY) * 0.9, 110)[:, None]; p[110:150] = GRASS; p[150:] = COURT
    q = np.random.default_rng(1).random((H // 6 + 1, (W + 80) // 6 + 1, 1)).astype(np.float32); p *= 0.92 + 0.16 * cv2.resize(q, (W + 80, H), interpolation=cv2.INTER_NEAREST)[..., None]
    for x in range(20, W + 80, 62): p[30:200, x:x + 7] = (0.05, 0.05, 0.06)
    p[60:66] = (0.05, 0.05, 0.05); p[165:172] = (0.08, 0.08, 0.08); p[230:233] = (0.93, 0.93, 0.92); p[150:, 268:271] = (0.93, 0.93, 0.92); p = p[:, move:move + W].copy()
    r = np.random.default_rng(100 + seed)
    for k in range(4): x, y = int(r.integers(20, W - 40)), int(r.integers(120, 210)); p[y:y + 40, x:x + 14] = SKIN[k]
    return np.clip(p * light, 0, 1)


def side(most=(0.62, 0.46, 0.20)):
    """A veil on the right side: how much light it adds at each place."""
    x = np.clip((np.arange(W) - 180) / 260, 0, 1); return ((x * x * (3 - 2 * x))[None, :, None] * A(*most)).repeat(H, 0)


def stored(p, trc=HLG):
    """A plain picture -> the codes of the file (Y, Cb, Cr) after the last step of TONE."""
    y = p @ rc.LIGHT; q = np.round(np.stack([219 * y + 16, 224 * (p[..., 2] - y) / 1.8556 + 128, 224 * (p[..., 0] - y) / 1.5748 + 128], -1))
    if trc == HLG: q = np.stack([(q[..., 0] * 4628) // 4096 - 22, (q[..., 1] * 4997) // 4096 - 29, (q[..., 2] * 4997) // 4096 - 29], -1)       # ffmpeg's eq with the numbers of TONE (the part "film" asks ffmpeg itself)
    return np.clip(q, 0, 255).astype(np.uint8)
def shots(seed, k=6, V=None, **more):
    """The pictures of a clip: the people are at another place in each."""
    P = [scene(10 * seed + i, **more) for i in range(k)]; return np.stack([stored(p if V is None else 1 - (1 - p) * (1 - V)) for p in P])


if 'maths' in GROUPS:
    ok(rc.last_step(HLG) == (1.13, -0.02, 1.22) and rc.last_step('smpte2084') == (1, 0, 1) and rc.last_step('') == (1, 0, 1), 'the last step of the house tone is read from TONE')
    p = np.random.default_rng(0).random((60, 60, 3)).astype(np.float32) * 0.8 + 0.1; ok(np.abs(rc.plain(stored(p), HLG) - p).max() < 0.012, 'the way back to the plain picture')
    ok(abs(float(rc.plain(np.array([[0, 127, 127]], np.uint8), HLG)[0, 1]) - 0.0177) < 0.003, 'the black that a player does not show is still in the file, and it comes back')
    g = np.linspace(0, 1, 501, dtype=np.float32)[:, None].repeat(3, 1); T = {}
    for s in (STATS, [0.0, 0.3, 0.8], [0.2, 0.6, 1.0], [0.05, 0.2, 0.6]):
        o = rc.skin_guard(rc.grade(g, s)); T[str(s)] = o; ok(np.ptp(o, 1).max() < 0.002, f'grey stays grey: {s}'); ok((np.diff(o[:, 0]) >= -1e-6).all() and o.min() >= 0 and o.max() <= 0.99, f'brighter stays brighter, and nothing is cut off: {s} {o.max()}')
        ok(np.diff(o[:, 0]).max() * 500 < 2.6, f'no step in an even place (a slope over 2.6 makes bands): {s} {np.diff(o[:, 0]).max() * 500}')
    o = T[str(STATS)][:, 0]; ok(abs(o[240] - 0.49) < 0.02 and o[30] < 0.035 and o[465] > 0.95, f'black, middle and white: {o[30]} {o[240]} {o[465]}')
    ok(rc.curve(np.float32(0.5), 0.05, 0.5, 0.55) < 0.75, 'a dull film is not stretched without end')
    def out(c, s=STATS): return rc.skin_guard(rc.grade(np.array([c], np.float32), s))[0]
    for c in SKIN: x = out(c); a, b = float(rc.hue_of(A(*c))), float(rc.hue_of(x)); ok(abs(a - b) < 9 and strong(x) <= max(0.52, strong(A(*c)) + 0.04), f'skin stays skin: {c} -> {x.round(3)}, hue {a:.0f} to {b:.0f}, colour {strong(A(*c)):.2f} to {strong(x):.2f}')
    for c in SKIN: x = rc.grade(A(*c)[None], STATS)[0]; ok(strong(x) < strong(A(*c)) + 0.035, f'the grade gives skin almost no more colour: {c} {strong(A(*c))} {strong(x)}')
    ok(rc.curve(np.float32(0.15), 0.20, 0.55, 0.95) > 0.03, 'a grey black (mist, glass) is not pressed down: at most 0.10 goes to black'); ok(rc.curve(np.float32(0.70), 0.05, 0.72, 0.95) > 0.62, 'a bright film is not made dark: the middle moves by a limited step')
    x = out((0.75, 0.42, 0.28)); ok(strong(x) < 0.62 and strong(rc.skin_guard(A((0.70, 0.45, 0.32))[None])[0]) < 0.50, f'orange skin comes back: {x} {strong(x)}')
    ok(strong(rc.skin_guard(A((0.90, 0.28, 0.04))[None])[0]) > 0.80, 'vivid red and orange cloth keeps its colour')
    for c in ((0.82, 0.42, 0.16), (0.78, 0.34, 0.26), (0.62, 0.32, 0.22), (0.68, 0.22, 0.18)): x = out(c); ok(strong(x) > strong(A(*c)) - 0.01 and abs(float(rc.hue_of(x) - rc.hue_of(A(*c)))) < 1.5, f'orange and coral cloth and a red wall keep their colour: {c} {x} {strong(A(*c))} {strong(x)}')
    x = out(COURT); ok(strong(x) > strong(A(*COURT)) and strong(x) < 0.88 and abs(float(rc.hue_of(x) - rc.hue_of(A(*COURT)))) < 4, f'the court gets a clean blue, inside its range: {x}')
    for c in (GRASS, (0.25, 0.55, 0.12), (0.10, 0.50, 0.05)): x = out(c); ok(abs(float(rc.hue_of(x) - rc.hue_of(A(*c)))) < 6 and strong(x) < strong(A(*c)) + 0.12, f'grass stays grass: {c} {x} {strong(x)} {strong(A(*c))}')
    for c in ((0.95, 0.87, 0.47), (0.86, 0.90, 0.25), (0.98, 0.95, 0.40)): x = out(c); ok(strong(x) > strong(A(*c)) - 0.02 and x @ rc.LIGHT > A(*c) @ rc.LIGHT - 0.02, f'a bright yellow ball stays yellow: {c} {x} {strong(A(*c))} {strong(x)}')
    q = np.random.default_rng(2).random((4000, 3)).astype(np.float32) ** 0.7; o = rc.grade(q, STATS); far = strong(o) > 0.1; d = np.abs((rc.hue_of(o) - rc.hue_of(q) + 180) % 360 - 180)[far]
    ok(d.max() < 1 and o.max() <= 1 and o.min() >= 0, f'a strong colour is not cut off at one side: its hue stays {d.max()}')
    x = rc.table({'used': STATS})[24, 14, 10]; ok(np.abs(x - out((0.75, 0.4375, 0.3125))).max() < 1e-5 and strong(x) < 0.56, f'the table has the grade and the skin guard in it: {x}')
    ok(rc.unsure(STATS, 9) == '' and 'pictures' in rc.unsure(STATS, 3) and 'light goes' in rc.unsure([0.1, 0.2, 0.3], 9) and 'middle' in rc.unsure([0.0, 0.05, 0.9], 9) and 'middle' in rc.unsure([0.3, 0.9, 1.0], 9), 'what is not sure')
    # the curve of a film (hdr.kind), as each ffprobe writes it: an older one puts a comma behind the value when the film has side data (a phone that was held upright)
    import hdr, types; was = hdr.subprocess; kinds = {}
    for said in ('arib-std-b67\n', 'arib-std-b67,\n', 'smpte2084\n', 'smpte2084,\n', 'bt709\n', 'bt709,\n', 'unknown\n', '\n', ',\n', ''):
        hdr.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(stdout=said))
        try: kinds[said] = hdr.kind('film.mov')
        finally: hdr.subprocess = was
    ok(kinds == {**dict.fromkeys(kinds), 'arib-std-b67\n': HLG, 'arib-std-b67,\n': HLG, 'smpte2084\n': 'smpte2084', 'smpte2084,\n': 'smpte2084'}, f'the curve of a film, with a comma behind it and without: {kinds}')
    # the bright end held back: nothing burns, the light goes up all the way, and more hold gives the clouds more room
    top = {}
    for v in rc.HOLD:
        o = rc.graded(g, {'used': STATS, 'soft': v})[:, 0]; top[v] = o[470] - o[400]; ok((np.diff(o) >= -1e-6).all() and np.ptp(rc.graded(g, {'used': STATS, 'soft': v}), 1).max() < 0.002, f'held back by {v}: grey stays grey, brighter stays brighter'); ok(v == 0 or o.max() <= rc.HELD < rc.BURNT and np.diff(o[380:462]).min() > 0.0004, f'held back by {v}: under the limit, and no even white before the end {o.max()} {np.diff(o[380:462]).min()}')
        ok(abs(o[200] - top.setdefault('mid', o[200])) < 1e-6, 'only the bright half changes')
        ok(v == 0 or rc.graded(q, {'used': STATS, 'soft': v}).max() <= rc.HELD + 1e-4, f'no colour burns: {v}')
    ok(top[1.0] > top[0.5] > top[0.25], f'more hold gives the bright part more room: {top}'); x = lambda b, c: rc.graded(A(*c)[None], {'used': STATS, 'soft': 0.5, 'ball': b})[0]
    ok(strong(x(0.6, (0.90, 0.94, 0.45))) > strong(x(0, (0.90, 0.94, 0.45))) + 0.1, 'more yellow for the ball');
    # a fast or a small ball is mixed with what is behind it: it must stay as easy to see as in the house tone
    PALE = (0.62, 0.70, 0.45); share = lambda look, c, d: float(np.divide(*(np.linalg.norm(np.subtract(*rc.lab(f(np.stack([A(*c), A(*d)])[None]).astype(np.float32))[0])) for f in (lambda z: rc.graded(z, look), lambda z: rc.house(z, HLG)))))
    for behind in (COURT, GRASS, SKY, PALE, (0.35, 0.30, 0.22)):
        for c in ((0.88, 0.94, 0.08), (0.70, 0.74, 0.12)):
            for k in (0.3, 0.5):
                for b in rc.HELP[1:]: v = share({'used': STATS, 'soft': 0.5, 'ball': b}, tuple(k * A(*c) + (1 - k) * A(*behind)), behind); ok(v > 0.90, f'a blurred ball, {k} of {c} before {behind}, against the house tone: {v}')
    # two balls of real films against the house tone: a fast one before a bright green floor, and a dark dot before a warm sky
    v = share({'used': [0.10, 0.62, 0.94], 'soft': 0.25, 'ball': rc.HELP[1]}, (0.808, 0.961, 0.443), (0.745, 0.882, 0.576)); ok(v > 0.95, f'a fast ball before a green floor of nearly its colour: {v}')
    look = {'used': [0.08, 0.489, 0.938], 'soft': 0.5, 'ball': 0.4}; v = share(look, (0.90, 0.88, 0.79), (0.96, 0.93, 0.84)); o = rc.graded(A(0.96, 0.93, 0.84)[None], look)[0]; ok(v > 2 and strong(o) > 0.04 and o[0] > o[1] > o[2], f'a small dark ball before a pale warm sky, and the sky stays warm: {v} {o}')
    x4 = x(0.4, PALE); ok(strong(x4) < strong(x(0, PALE)) - 0.01 and abs(float(x4 @ rc.LIGHT - x(0, PALE) @ rc.LIGHT)) < 0.01, f'a pale green floor gets a little less colour and no more light: {x4} {x(0, PALE)}')
    ok(np.abs(x(0.6, COURT) - x(0, COURT)).max() < 1e-4 and np.abs(x(0.6, SKIN[0]) - x(0, SKIN[0])).max() < 0.002, 'and nothing else changes')
    c = stored(p); y = c.astype(float); y = np.clip(np.stack([(y[..., 0] - 16) / 219] * 3, -1) + ((y[..., 1:] - 128) / 224) @ rc.MATRIX[:, 1:].T, 0, 1); ok(np.abs(rc.house(rc.plain(c, HLG), HLG) - y).max() < 0.003, 'the house tone of the plain picture is what the file shows')
    # numbers that are no numbers
    bad = [math.nan, math.inf, -math.inf, None, '0.5', True, [0.5], -0.1, 1.1]; ok(all(not rc.numbers([0.1, x, 0.9], 3) for x in bad) and rc.numbers([0, 0.5, 1], 3) and not rc.numbers([0, 1], 3) and not rc.numbers(None, 3) and not rc.numbers('abc', 3), 'three numbers from 0 to 1, or nothing')
    ok(all(rc.unsure([0.1, x, 0.9], 9) for x in bad) and rc.unsure([0.9, 0.5, 0.1], 9) and rc.unsure([0.6, 0.5, 0.95], 9), 'a black, middle or white that is no number, or in the wrong order, is not sure')
    good = {'trc': HLG, 'used': STATS, 'soft': 0.5, 'ball': 0.2, 'far': 0.8, 'png': None}; ok(not rc.wrong(good) and all(rc.wrong(dict(good, **x)) for x in ({'soft': math.nan}, {'ball': math.inf}, {'soft': 2}, {'ball': None}, {'soft': '1'}, {'trc': 'x'}, {'far': math.nan}, {'far': 0.2}, {'far': 1.1}, {'far': None})), 'what is wrong with a look')
    # the dark end is nowhere darker than the house tone, and the light still goes up all the way
    for trc in rc.TONE:
        for s in (STATS, [0.0, 0.3, 0.8], [0.2, 0.6, 1.0], [0.08, 0.53, 0.93]):
            o, h = rc.luma(rc.graded(g, {'used': s, 'trc': trc})), rc.luma(rc.house(g, trc)); dark = (g[:, 0] < 0.45) & (h > 0.03) & (h < 1.55 * g[:, 0]); ok((o - h)[dark].min() > -0.003 and (np.diff(o) >= -1e-6).all() and np.diff(o).max() * 500 < 2.6, f'dark clothes keep their folds: {trc} {s} {(o - h)[dark].min()} {np.diff(o).max() * 500}')
    ok((rc.graded(g, {'used': [0.08, 0.53, 0.93], 'trc': HLG}) - rc.graded(g, {'used': [0.08, 0.53, 0.93]}))[80:140].min() > 0.015, 'and without the house tone they would be darker (or the check above says nothing)')
    # the far light: all of it on the upper lines, none under the net, no edge; and pale yellow gets the colour back that it takes
    w = np.ones((1080, 1, 3), np.float32); m = rc.far_lit(w, 0.7, rc.far_mask(1080, 0.5))[:, 0, 0]; ok(abs(m[0] - 0.7) < 1e-6 and m[-1] == 1 and m[640] == 1 and (np.diff(m) >= 0).all() and np.diff(m).max() < 0.004 and np.abs(rc.far_lit(w[:270], 0.7, rc.far_mask(270, 0.5))[:, 0, 0] - m[2::4]).max() < 0.01 and rc.far_lit(w, 1, rc.far_mask(1080)) is w, 'the far light')
    d = np.stack([rc.darker(g[:, 0], f) for f in (1, 0.8, 0.6)]); ok(np.abs(d[0] - g[:, 0]).max() < 1e-6 and (np.diff(d, axis=0) <= 0).all() and (np.diff(d, axis=1) >= 0).all() and d[1][250] / g[250, 0] < 0.75, 'a stronger far light is darker at every place, and in the middle tones more than in the white')
    x = [rc.graded(A(0.66, 0.70, 0.45)[None], {'used': STATS, 'trc': HLG, 'far': f})[0] for f in (1, 0.8)]; ok(strong(x[1]) > strong(x[0]) * 1.15, f'more colour for a pale ball: {x}')
    for c in (COURT, SKY, *SKIN): x = [rc.graded(A(*c)[None], {'used': STATS, 'trc': HLG, 'far': f})[0] for f in (1, 0.8)]; ok(np.abs(x[1] - x[0]).max() < 0.004, f'and for nothing else: {c} {x}')
    grey = np.random.default_rng(4).random((50, 3)) * 0.8 + 0.1; ok('black' in rc.blank(grey, grey * 0.1) and 'flat' in rc.blank(grey, grey * 0 + 0.5) and not rc.blank(grey, grey ** 1.3) and not rc.blank(grey * 0, grey * 0), 'a black or an even picture is lost, a dark film is not')
    # a dark place that turned white (a division that overflows, in an ffmpeg that is not the one of the Mac) is lost; what a grade does to a dark film, or to the darkest clips, is not
    burnt = lambda x: np.where(x @ rc.LIGHT < 0.5, 1.0, x @ rc.LIGHT)[..., None].repeat(3, -1); court = scene(3).reshape(-1, 3)
    ok('white' in rc.blank(grey, burnt(grey)) and 'white' in rc.blank(court, burnt(court)) and 'white' in rc.blank(grey, grey * 0 + 1), 'a picture whose dark places are white is lost')
    dots = np.random.default_rng(5).random((1000, 1)).repeat(3, 1) * 0.3 + 0.6; dots[:5] = 0.1; ok(not rc.blank(dots, np.where(dots < 0.5, 1.0, dots)) and not rc.blank(dots[5:], dots[5:]), 'five dark dots of a thousand that turn white are no lost picture, and a picture without a dark place is none')
    # the veil taken away by a division that overflowed (32 bits with a sign, as ffmpeg 6.1 on Linux), through the real grade: told at each step of HOLD, also when only a fifth of the picture has the veil's fault, and never for the right division
    def unveiled(p, V, torn):
        a, b = (np.round(65535 * (1 - x)).astype(np.int64) for x in (1 - (1 - p) * (1 - V), np.broadcast_to(V, p.shape))); k = 65535 * a; k = np.where(torn, (k + 2 ** 31) % 2 ** 32 - 2 ** 31, k)
        return (1 - np.clip(np.where(b > a, np.trunc(k / np.maximum(b, 1)), 65535), 0, 65535) / 65535).astype(np.float32)
    V = side(); p = scene(3); seen = rc.house(1 - (1 - p) * (1 - V), HLG); part = np.zeros((H, W, 1), bool); part[:, :W // 5] = True; ok(np.abs(unveiled(p, V, False) - p).max() < 2e-4, 'the right division gives the plain picture')
    for soft in rc.HOLD:
        for far in (1.0, 0.8, 0.65):
            o = [rc.blank(seen, rc.graded(rc.far_lit(unveiled(p, V, torn), far, rc.far_mask(H)), {'used': STATS, 'trc': HLG, 'soft': soft, 'ball': 0.6, 'far': far})) for torn in (False, True, part)]; ok('white' not in o[0] and 'white' in o[1] and ('white' in o[2] or far < 1), f'held back {soft}, far light {far}: the right division, the torn one, and one that is torn in a fifth of the picture: {o}')
    for light in (1.0, 0.6, 0.35):
        for s in (STATS, [0.0, 0.3, 0.8], [0.05, 0.2, 0.6], [0.0, 0.12, 0.4]): x = np.clip(court * light, 0, 1).astype(np.float32); why = rc.blank(rc.house(x, HLG), rc.graded(x, {'used': s, 'trc': HLG, 'soft': 0.5, 'ball': 0.6})); ok('white' not in why, f'the strongest grade is not taken for that: {light} {s} {why}')


if 'veil' in GROUPS:
    # never worse than today: clouds, the ball
    def cloudy(seed, move=0): x = scene(seed, move); k = cv2.resize(np.random.default_rng(7).random((54, 96)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)[:110, :, None]; x[:110] = np.where(x[:110].max(-1, keepdims=True) < 0.2, x[:110], A(0.93, 0.93, 0.92) - 0.09 * k.clip(0, 1)); return x
    P = np.stack([stored(cloudy(i)) for i in range(6)]); full = {'used': STATS, 'trc': HLG}; got, held = rc.pull(P, None, full); x = rc.plain(P, HLG); old, _ = rc.today(x, HLG); b0, b1, b2 = (rc.burnt(z) for z in (old, rc.graded(x, full), rc.graded(x, got)))
    ok((b1 - b0).max() > 0.3 and got['soft'] > 0 and (b2 - b0).max() <= rc.MORE, f'clouds that the full grade burns are held back until no tile burns more than today: {(b1 - b0).max()} {(b2 - b0).max()} {got} {held}'); ok(held['burnt'][1] > held['burnt'][0] + 0.1 and held['burnt'][2] <= held['burnt'][0] + rc.MORE and held['form'][2] > 0.7 * held['form'][0], f'and they keep their form: {held}')
    said = rc.said(dict(got, held=held)); ok('held back by' in said and 'burnt' in said, f'the log says it: {said}')
    # a bright sky behind a dark court: with its far light a clip passes the check at the end of the reel, and is no brighter there than today; without it the check says so
    q = np.stack([stored(scene(10 + i, light=1.2)) for i in range(6)]); got = dict(rc.look([shots(0), q], HLG)[0]['clips'][1], trc=HLG); held = got['held']; x = rc.plain(q, HLG)
    def seen_by_qa(P):
        """The numbers of `_sample_exposure_wide` (reel_qa.py), of pictures that are in no file."""
        G = np.stack([cv2.cvtColor(cv2.resize(np.round(p * 255).astype(np.uint8), (640, 360), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for p in P]); f, near = G[:, 45:187, 80:560], G[:, 187:340, 40:600]
        return reel_qa.check_exposure_samples({'p50': np.percentile(f, 50), 'p90': np.percentile(f, 90), 'clip_frac': (f >= 248).mean()}, {k: np.percentile(near, v) for k, v in (('p05', 5), ('p50', 50), ('p90', 90))})
    lit = seen_by_qa(rc.graded(rc.far_lit(x, got['far'], rc.far_mask(H)), got)); no = seen_by_qa(rc.graded(x, dict(got, far=1))); now = seen_by_qa(rc.today(x, HLG)[0])
    ok(got['far'] < 0.9 and lit['ok'] and lit['far_p90'] <= now['far_p90'] + 3 and lit['near_p05'] >= now['near_p05'] - 5, f'a backlit clip: {got["far"]} {lit}, today {now}'); ok(not no['ok'] and any('glare' in f for f in no['failures']), f'a grade with no far light is caught: {no}')
    ok('the far light is' in rc.said(got) and held['far half'][1] > held['far half'][0] + 30 and held['far half'][2] <= held['far half'][0] + 1, f'and the log says it: {held}')
    dim = [scene(i, light=0.8) for i in range(6)]; got, held = rc.pull(np.stack([stored(x * (1 - 0.9 * (x.min(-1, keepdims=True) > 0.6))) for x in dim]), None, full); ok(got['soft'] == 0 and held['burnt'][1] <= rc.MORE, f'with nothing bright in the picture the full grade stays: {got} {held}')
    lamp = [x * (1 - 0.9 * (x.min(-1, keepdims=True) > 0.6)) for x in dim]
    for x in lamp: x[186:198, 64:84] = A(0.90, 0.90, 0.89)
    q = np.stack([stored(x) for x in lamp]); got, held = rc.pull(q, None, full); x = rc.plain(q, HLG); b0, b2 = rc.burnt(rc.today(x, HLG)[0]), rc.burnt(rc.graded(x, got))
    ok(held['burnt'][1] > held['burnt'][0] + 0.1 and got['soft'] > 0 and (b2 - b0).max() <= rc.MORE, f'one lamp in one tile, too small for the form of the bright part, does not burn more than today either: {got} {held}')
    # the ball before a floor of nearly its own colour, and before each other part: as easy to see as today
    lime = lambda i: np.where((np.abs(scene(i) / A(*COURT) - 1) < 0.12).all(-1, keepdims=True), A(0.62, 0.66, 0.38), scene(i)); q = np.stack([stored(lime(i)) for i in range(6)]); got, held = rc.pull(q, None, full)
    alone = rc.pull(q, None, full, one=False)[2][0][1]; ok(alone > rc.MANY and held['hard to see'] < 0.01 and got['ball'] > 0, f'a floor near the colour of the ball: the grade alone makes the ball harder to see, and it is pulled back: {alone} {got} {held}')
    steps = lambda *e: ({}, {}, [x if isinstance(x, tuple) else (x, 0) for x in e]); a = steps(0.90, 0.99, 1); b = steps(0.80, 0.90, 0.95); alone = [rc.ball_for([x])[0][0]['ball'] for x in (a, b)]; both = [(x['ball'], h['ball'][2]) for x, h in rc.ball_for([a, b])]
    ok(alone == [0.5, 0.6] and both == [(0.6, 1), (0.6, 0.95)], f'one film, one yellow, the least that is enough for each clip: {alone} {both}'); L, V = rc.look([shots(0), shots(1), q], HLG); ok(len({r['ball'] for r in L['clips']}) == 1, L)
    x = [(0.97, 0.10), (0.96, 0.02), (0.95, 0)]; ok(rc.ball_for([steps(*x)])[0][0]['ball'] == 0.6, 'a step that leaves more places where the ball is hard to see is not enough')
    # one odd place decides nothing, and the clips with the haze of one sun get the same treatment: yellow plants in one tile, nearly the colour of the ball
    def hazy(k, s, plants=None):
        P = [scene(10 * k + i) for i in range(6)]
        for p in P if plants else []: p[120:150, 60:90] = plants
        return np.stack([stored(1 - (1 - p) * (1 - side() * s)) for p in P])
    clear3, houses = [shots(k) for k in range(3)], lambda L: [r['grade'] == 'house' for r in L['clips']]
    for c in ((0.62, 0.68, 0.22), (0.80, 0.85, 0.35)): L, V = rc.look(clear3 + [hazy(3, 1), hazy(4, 0.95, c)], HLG); ok(not any(houses(L)) and [v is not None for v in V] == [False] * 3 + [True] * 2, f'the haze goes away on both hazy clips, also with plants {c} in one: {[(r["grade"], r.get("why"), r["haze"]) for r in L["clips"]]}')
    film = clear3 + [hazy(3, 1), hazy(4, 0.95)]; real = rc.ball_for
    def hard(*h): rc.ball_for = lambda rows: [(L, dict(held, **{'hard to see': x})) for (L, held), x in zip(real(rows), h)]; L, V = rc.look(film, HLG); rc.ball_for = real; return L, V
    M = rc.MANY; L, V = hard(0, 0, 0, 0, 1.8 * M); ok(not any(houses(L)), f'the hazy clips decide together: few places in all: {L}')
    L, V = hard(0, 0, 0, 0, 2.2 * M); ok(houses(L) == [False] * 3 + [True] * 2 and all(v is None for v in V), f'and together the other way: {houses(L)}')
    for r in L['clips'][3:]: ok('of the hazy clips' in r['why'] and r['haze'].startswith('stays') and not {'used', 'soft', 'ball', 'veil', 'held'} & set(r) and r['tried']['veil'] and r['tried']['held'], f'look.json says what was done: the haze stays, and why: {r}')
    L, V = hard(0, 2.2 * M, 0, 0, 0); ok(houses(L) == [False, True, False, False, False] and 'no veil' in L['clips'][1]['haze'] and 'the ball' in L['clips'][1]['why'], f'a clear clip decides for itself: {L}')
    old = rc.MORE; rc.MORE = -1; L, V = rc.look(film, HLG); rc.MORE = old; ok(all(houses(L)) and all(v is None for v in V) and all('would burn' in r['why'] for r in L['clips']) and L['clips'][4]['haze'].startswith('stays'), f'a clip that would burn keeps the house tone, and look.json says so: {L}')
    clean = [shots(k) for k in range(5)]; L, V = rc.look(clean, HLG); ok(all(v is None for v in V) and all(r['grade'] == 'own' and 'no veil' in r['haze'] for r in L['clips']), f'a film with no haze: no veil on any clip {L}')
    S = side(); both = clean[:3] + [shots(3, V=S), shots(4, V=S * 0.95)]; L2, V2 = rc.look(both, HLG); ok([v is not None for v in V2] == [False] * 3 + [True] * 2, f'the veil is on the clips that have it: {[r["haze"] for r in L2["clips"]]}')
    ok(L2['clips'][0]['measured'] == L['clips'][0]['measured'], 'a clear clip of a hazy film is measured as before')
    true = np.median([scene(30 + i) for i in range(6)], 0); seen = np.median(rc.plain(both[3], HLG), 0); got = rc.clear(seen, V2[3]); right = np.s_[:, 380:]
    before, after = np.abs(seen - true)[right].mean((0, 1)), np.abs(got - true)[right].mean((0, 1)); ok((after < 0.45 * before)[:2].all() and after[2] < before[2], f'the veil goes: {before} {after}'); ok((got[right].mean((0, 1)) >= true[right].mean((0, 1)) - 0.02).all(), 'and not more than it: the evening stays')
    ok(np.abs(got - seen)[:, :120].max() < 0.03, 'the other side of the picture does not change'); ok(np.abs(np.diff(V2[3], axis=1)).max() < 0.012 and np.abs(np.diff(V2[3], axis=0)).max() < 0.012, 'the veil has no edge')
    big = [cv2.resize(np.median(rc.plain(q, HLG), 0), (2 * W, 2 * H), interpolation=cv2.INTER_LINEAR) for q in both]; b = rc.veil_of(3, big, [rc.edges(m) for m in big])[0]; ok(b is not None and np.abs(cv2.resize(b, (W, H), interpolation=cv2.INTER_AREA) - V2[3]).max() < 0.012, f'the veil is the same in a picture of another size: {b is not None and np.abs(cv2.resize(b, (W, H), interpolation=cv2.INTER_AREA) - V2[3]).max()}')
    ok(V2[3].max() <= 0.8 and np.abs(rc.clear(np.ones((1, 1, 3), np.float32), V2[3]) - 1).max() < 1e-6, 'white stays white'); ok(abs(L2['clips'][3]['measured'][0] - L['clips'][3]['measured'][0]) < 0.06, f'the black is measured after the veil is gone: {L2["clips"][3]} {L["clips"][3]}')
    why = lambda P: [(v is not None, r.get('haze', '')) for v, r in zip(*(lambda x: (x[1], x[0]['clips']))(rc.look(P, HLG)))]
    ok(not any(a for a, _ in why(clean[:3] + [shots(3, V=side((0.8, 0.8, 0.8)))])), 'a white veil (mist, dirty glass) is not a low sun: it stays'); ok(not any(a for a, _ in why(clean[:3] + [shots(3, V=side((0.25, 0.19, 0.08)))])), 'a weak veil stays: the evening is warm')
    x = why([shots(0), shots(3, V=S)]); ok(not any(a for a, _ in x) and 'too few' in x[1][1], f'two clips say nothing about a veil: {x}')
    x = why(clean[:2] + [shots(2, move=37), shots(3, move=37, V=S)]); ok(not any(a for a, _ in x) and 'too few' in x[3][1], f'the camera was moved: the clips before it are no measure: {x}')
    x = why(clean + [shots(5, move=37), shots(6, move=37), shots(7, move=37), shots(8, move=37, V=S)]); ok([a for a, _ in x] == [False] * 8 + [True], f'a film from two places: each place is its own measure: {x}')
    lamp = scene(3); lamp[30:200, 250:] = np.where(np.indices((170, 230))[0][..., None] // 8 % 2, A(0.75, 0.55, 0.25), lamp[30:200, 250:]); x = why(clean + [np.stack([stored(lamp)] * 6)]); ok(not x[5][0], f'light with edges (a lamp, the sun on a wall) is no veil: {x[5]}')
    spots = cv2.resize(np.random.default_rng(5).random((9, 16)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)[..., None] > 0.5
    x = why(clean + [shots(5, V=(side((1.0, 0.75, 0.33)) * (0.5 + 0.5 * spots)).clip(0, 0.95))]); ok(not x[5][0] and 'not sure' in x[5][1], f'strong warm light in spots is no veil: {x[5]}')
    x = rc.look(clean + [shots(5, V=np.ones((H, W, 1), np.float32) * A(0.62, 0.46, 0.20))], HLG)[0]['clips'][5]; ok('veil' in x and x['measured'][0] < 0.28, f'the black of a clip is measured after its veil is gone, or the grade is made for the veil: {x}')
    dark = [shots(k, light=0.06) for k in range(3)]; L, V = rc.look(dark + clean[:3], HLG); ok([r['grade'] for r in L['clips']] == ['house'] * 3 + ['own'] * 3 and all('why' in r and 'used' not in r for r in L['clips'][:3]), f'a black clip is not sure: the house tone, and why: {L}')
    L, V = rc.look([clean[0], clean[1][:2], clean[2][:0]], HLG); ok([r['grade'] for r in L['clips']] == ['own', 'house', 'house'] and '2 pictures' in L['clips'][1]['why'], f'too few pictures: {L}')
    a, b = rc.look([clean[0], shots(1, light=0.7)], HLG)[0]['clips']; ok(a['used'][1] - b['used'][1] < 0.6 * (a['measured'][1] - b['measured'][1]) and a['used'][1] > b['used'][1], f'the clips stay one film: half of each number is the film: {a} {b}')


if 'ball' in GROUPS:      # a large ball gets no extra colour, a small one all of it (`calm`)
    s = np.linspace(0, 0.12, 1201); l = rc.less(s); ok((l[s <= rc.ALL] == 0).all() and (l[s >= rc.NONE] == 1).all() and (np.diff(l) >= 0).all() and np.diff(l).max() < 0.0055, f'the extra colour goes down smoothly, no step: {np.diff(l).max()}')
    FLOOR = np.random.default_rng(5).integers(90, 120, (540, 960, 3)).astype(np.uint8); FLOOR[..., 0] += 60; FLOOR[:150, :300] = (40, 150, 160); HELPED, BARE = (0, 235, 210), (90, 225, 215)
    def fly(sides, colour, k=1, still=False, shirt=0):
        """Pictures of a ball: sides: its size in each, as the share of the height; k: how many times 960 x 540. It moves by more than itself in 1/15 s."""
        out = []
        for i, z in enumerate(sides):
            im = np.repeat(np.repeat(FLOOR, k, 0), k, 1); r = z * 540 * k / math.sqrt(math.pi); x, y = (480, 270) if still else (90 + 37 * i, 420 - 3 * i)
            if shirt: cv2.rectangle(im, ((300 + 3 * i) * k, 200 * k), ((300 + 3 * i + shirt) * k, (200 + shirt) * k), colour, -1)
            else: cv2.ellipse(im, (int(x * k), int(y * k)), (max(1, round(r * 1.5)), max(1, round(r / 1.5))), 20, 0, 360, colour, -1)
            out.append((i / 30, im))
        return out
    def run(sides, late=0, other=None, step=1 / 30, k=1, **m):
        A, B = fly(sides, HELPED, k, **m), fly(sides, BARE, k, **m); asked = []
        def plain(i, n): asked.append((i, n)); return iter((other or B)[max(0, i + late):i + late + n])
        return A, B, [x for _, x in rc.calm(iter(A), plain, 540 * k, step)], asked
    helped, bare, out, asked = run([0.012, 0.016, 0.019] * 6); ok(len(out) == 18 and all(a is o for (_, a), o in zip(helped, out)) and not asked, f'a small ball: each picture is the same object as before, and the film is not read again: {asked}')
    helped, bare, out, asked = run([0.07] * 16); mid = lambda i, k=1: (int((420 - 3 * i) * k), int((90 + 37 * i) * k)); ok(all((out[i][mid(i)] == BARE).all() for i in range(16)) and len(asked) == 1, f'a large ball has none of it, and the film is read once more, not for each picture: {asked}'); helped, bare, out, _ = run([0.07] * 2); ok(all(a is o for (_, a), o in zip(helped, out)), 'two pictures alone say nothing: they stay'); helped, bare, out, _ = run([0.07] * 16)
    ok(all((out[i][:, :max(0, mid(i)[1] - 80)] == helped[i][1][:, :max(0, mid(i)[1] - 80)]).all() and (out[i][:300] == helped[i][1][:300]).all() for i in range(16)), 'and nothing else in the picture changes')
    grow = [0.014 * 1.08 ** i for i in range(22)]; helped, bare, out, _ = run(grow); blue = [int(out[i][mid(i)][0]) for i in range(22)]; ok(blue[0] == 0 and blue[-1] == 90 and all(0 <= b - a <= 18 for a, b in zip(blue, blue[1:])), f'a ball that comes nearer by 8% in each picture: its look has no jump: {blue}')
    a, b = ([int(q[mid(i, k)][0]) for i, q in list(enumerate(run([0.034] * 8, k=k)[2]))[1:7]] for k in (1, 2)); ok(all(abs(x - y) <= 8 for x, y in zip(a, b)) and 20 < min(a) and max(a) < 70, f'the size is a share of the picture: the same at twice the size: {a} {b}')
    # a zoomed replay reads 300 of the 540 lines of the picture: the same ball, the same answer
    for share, keeps in ((0.018, True), (0.07, False)):
        a, b = ([(t, np.roll(q, -150, 0)[:300]) for t, q in fly([share] * 6, c)] for c in (HELPED, BARE)); out = list(rc.calm(iter(a), lambda i, n: iter(b[i:i + n]), 540, 1 / 30)); ok(all((p is q) == keeps for (_, p), (_, q) in zip(a, out)), f'a ball of {share} of the picture in a part of it: the extra colour stays: {keeps}')
    helped, _, out, asked = run([0] * 12, shirt=90); ok(all(a is o for (_, a), o in zip(helped, out)) and not asked, f'planted: a yellow shirt that moves slowly keeps its colour: {asked}'); helped, _, out, asked = run([0.07] * 10, still=True); ok(all(a is o for (_, a), o in zip(helped, out)), 'planted: a yellow thing that lies still too')
    def flap(colour):
        im = [q.copy() for _, q in fly([0] * 9, colour)]; [cv2.rectangle(q, (300, 200), (400 + (30 if i == 4 else 0), 320), colour, -1) for i, q in enumerate(im)]; return [(i / 30, q) for i, q in enumerate(im)]
    helped = flap(HELPED); bare = flap(BARE); out = [q for _, q in rc.calm(iter(helped), lambda i, n: iter(bare[i:i + n]), 540, 1 / 30)]; ok(all(a is o for (_, a), o in zip(helped, out)), 'planted: a part of a yellow shirt that swings out and back is no ball: the shirt has its own colour beside it')
    for late in (-1, 1): helped, bare, out, _ = run([0.07] * 16, late=late); ok(all((out[i][mid(i)] == BARE).all() for i in range(2, 14)), f'a second read that is one picture off is put right: {late}')
    wrong = [(t, np.roll(x, 5, 0)) for t, x in fly([0.07] * 16, BARE)]; helped, _, out, _ = run([0.07] * 16, other=wrong); ok(all(a is o for (_, a), o in zip(helped, out)), 'planted: a second read of other pictures is not used: the picture stays as it was')
    slow = [x for j in range(12) for x in [0.07]]; seen = []; real = rc.large_balls; rc.large_balls = lambda n, a, b: seen.append((a.shape, float(np.abs(n.astype(int) - a).max()))) or real(n, a, b); run(slow, step=1 / 60); run(slow, step=1 / 30); rc.large_balls = real; ok(len(seen) == 24, 'each picture is looked at, the first and the last too')
    x = [(i / 60, im) for i, (_, im) in enumerate(sum([[a, a] for a in fly([0.07] * 10, HELPED)], []))]; y = [(i / 60, im) for i, (_, im) in enumerate(sum([[a, a] for a in fly([0.07] * 10, BARE)], [])) ]; out = [q for _, q in rc.calm(iter(x), lambda i, n: iter(y[i:i + n]), 540, 1 / 60)]; ok(all((out[i][mid(i // 2)] == BARE).all() for i in range(4, 16)), 'at 60 pictures a second the time between the compared pictures is the same, not their number')


can = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout if any(os.access(os.path.join(d, 'ffmpeg'), os.X_OK) for d in os.environ['PATH'].split(os.pathsep)) else ''
if not all(f' {w} ' in can for w in ('zscale', 'lut3d', 'blend', 'lutyuv', 'lutrgb', 'maskedmerge')): without('no ffmpeg with zscale here', 'film', 'draw', 'drawn ball')
C709 = ['-color_range', 'tv', *fc.C709]
def ff(*a, **k): return subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', *a], check=True, capture_output=True, **k).stdout
def coded(p, w=1920, h=1080): q = cv2.resize(stored(p), (w, h), interpolation=cv2.INTER_NEAREST); return q[..., 0].tobytes() + q[::2, ::2, 1].tobytes() + q[::2, ::2, 2].tobytes()
def through(p, vf, w=960, h=540, out=None):
    """A picture of the file through filters -> R, G, B, 0 to 1."""
    o = ff('-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{w}x{h}', *C709, '-i', '-', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-', input=coded(p, w, h)); return np.frombuffer(o, np.uint8).reshape(*(out or (h, w)), 3) / 255.0
def work(D, clips, many=6, size=(1920, 1080)):
    """A work folder with a clean file of 60 pictures a second and a working copy of 30: `clips` are lists of plain pictures, each shown for 20 and 10 pictures."""
    os.makedirs(f'{D}/match', exist_ok=True); raw = b''.join(coded(p, *size) for c in clips for p in c); src = ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', '%dx%d' % size, *C709]
    for name, r, k in (('clean4k', '60000/1001', 20), ('proxy', '30000/1001', 10)):
        ff(*src, '-r', f'{int(r.split("/")[0]) // k}/1001', '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-r', r, '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '2', '-crf', '8', '-g', str(k), '-sc_threshold', '0', '-pix_fmt', 'yuv420p', *C709, '-c:a', 'aac', f'{D}/{name}.mp4', input=raw)
    s = 1001 / 3000; e = np.cumsum([0] + [len(c) * s for c in clips]); json.dump({'stretches': [[round(float(a), 3), round(float(b), 3)] for a, b in zip(e, e[1:])]}, open(f'{D}/match/stretches.json', 'w')); json.dump({'clean4k.mp4': {'start': 0.0}}, open(f'{D}/index.json', 'w'))
def quiet(f, *a):
    t = io.StringIO()
    with contextlib.redirect_stdout(t): r = f(*a)
    return r, t.getvalue()


if 'film' in GROUPS:
    with tempfile.TemporaryDirectory() as D:
        p = scene(1); S = side(); used = STATS; inside = np.s_[8:-8, 8:-8]; big = lambda x: cv2.resize(x, (960, 540), interpolation=cv2.INTER_NEAREST); flat = lambda x: cv2.blur(x.astype(np.float32), (9, 9)); L = {'trc': HLG, 'used': used, 'png': None}
        # the way back, against ffmpeg's own eq: no colour cast stays
        q = np.random.default_rng(3).integers((40, 70, 70), (210, 186, 186), (90, 160, 3)).astype(np.uint8); o = ff('-f', 'rawvideo', '-pix_fmt', 'yuv444p', '-s', '160x90', '-i', '-', '-vf', 'eq=' + fc.TONE[HLG].partition('eq=')[2], '-f', 'rawvideo', '-pix_fmt', 'yuv444p', '-', input=q.transpose(2, 0, 1).tobytes())
        d = [k * np.frombuffer(o, np.uint8).reshape(3, 90, 160)[i].astype(float) + m - q[..., i] for i, (k, m) in enumerate([rc.back(HLG)[0]] + [rc.back(HLG)[1]] * 2)]; ok(all(abs(x.mean()) < 0.03 and np.abs(x).max() < 0.6 for x in d), f'the last step of the house tone is taken back: {[(x.mean(), np.abs(x).max()) for x in d]}')
        # the filters are the maths of this file, with a veil and without one, on the whole picture and on a part of it
        want = rc.skin_guard(rc.grade(rc.plain(stored(p), HLG), used)); got = through(p, rc.filters(L, (960, 540))); d = np.abs(flat(got) - flat(big(want)))[inside]; ok(d.mean() < 0.004 and np.quantile(d, 0.99) < 0.02, f'the grade: {d.mean()} {np.quantile(d, 0.99)}')
        png = f"{D}/a veil, 'one':[x].png"; cv2.imwrite(png, np.round((1 - S)[..., ::-1] * 65535).astype(np.uint16)); LV = dict(L, png=png); hazy = 1 - (1 - p) * (1 - S)
        want = rc.skin_guard(rc.grade(rc.clear(rc.plain(stored(hazy), HLG), S), used)); all_ = through(hazy, rc.filters(LV, (960, 540))); d = np.abs(flat(all_) - flat(big(want)))[inside]; ok(d.mean() < 0.006 and np.quantile(d, 0.99) < 0.04, f'with a veil, whatever its folder is called: {d.mean()} {np.quantile(d, 0.99)}')
        part = through(hazy, 'crop=400:200:500:300,' + rc.filters(LV, (960, 540), (400, 200, 500, 300)), out=(200, 400)); ok(np.abs(part - all_[300:500, 500:900])[8:-8, 8:-8].max() < 0.03, 'a replay reads a part of the picture: the veil lies in its place there')
        # the division of the veil, to the last of 65536 steps: what ffmpeg makes of large, small and equal numbers is the sum itself
        r = np.random.default_rng(6); a, b = (r.integers(0, 65536, (3, 90, 160)) for _ in 'ab'); b[:, :8] = 0; a[:, 4:12] = 0; b[:, 20:30] = a[:, 20:30]; raw = ['-f', 'rawvideo', '-pix_fmt', 'gbrp16le', '-s', '160x90']; [open(f'{D}/{k}.raw', 'wb').write(x.astype('<u2').tobytes()) for k, x in (('a', a), ('b', b))]
        o = np.frombuffer(ff(*raw, '-i', f'{D}/a.raw', *raw, '-i', f'{D}/b.raw', '-filter_complex', rc.DIVIDE, '-f', 'rawvideo', '-pix_fmt', 'gbrp16le', '-'), '<u2').reshape(a.shape); want = np.where(b > a, 65535 * a // np.maximum(b, 1), 65535)
        ok((o == want).all() and f'[lk0][lk1]{rc.DIVIDE},' in rc.filters(LV, (960, 540)) and 'all_mode' not in rc.filters(LV, (960, 540)), f'the division of the veil: {int((o != want).sum())} of {o.size} numbers are wrong')
        # the far light lies on the plain picture, also with a veil (there the filters work on the negative), in a part of the picture, and with the net at another place
        for what, l, pic, net in (('no veil', dict(L, far=0.7), p, rc.NET), ('a veil', dict(LV, far=0.7), hazy, rc.NET), ('the net higher up', dict(LV, far=0.6), hazy, 0.4)):
            x = rc.plain(stored(pic), HLG); want = rc.graded(rc.far_lit(x if not l['png'] else rc.clear(x, S), l['far'], rc.far_mask(H, net)), l); o = through(pic, rc.filters(l, (960, 540), None, net)); d = np.abs(flat(o) - flat(big(want)))[inside]; ok(d.mean() < 0.006 and np.quantile(d, 0.99) < 0.04 and np.abs(o - through(pic, rc.filters(dict(l, far=1), (960, 540))))[:150].mean() > 0.05, f'the far light, {what}: {d.mean()} {np.quantile(d, 0.99)}')
            part = through(pic, 'crop=400:200:500:200,' + rc.filters(l, (960, 540), (400, 200, 500, 200), net), out=(200, 400)); ok(np.abs(part - o[200:400, 500:900])[8:-8, 8:-8].max() < 0.04, f'and in a part of the picture: {what} {np.abs(part - o[200:400, 500:900])[8:-8, 8:-8].max()}')
        ok(len({rc.name_of(x) for x in (L, LV, dict(L, far=0.8), dict(L, used=[0.05, 0.48, 0.925]), dict(LV, used=[0.05, 0.48, 0.925]), dict(L, soft=0.5), dict(L, ball=0.5))}) == 7 and rc.name_of(L) == rc.name_of(dict(L)), 'each look has its own name')
        ramp = np.linspace(0.45, 0.75, W, dtype=np.float32)[None, :, None].repeat(H, 0) * A(0.85, 0.95, 1.0); o = through(ramp + np.random.default_rng(0).normal(0, 0.004, ramp.shape).astype(np.float32), rc.filters(L, (960, 540))).mean(0)[:, 1]
        ok(np.abs(np.diff(cv2.blur(o[None].astype(np.float32), (9, 1))[0])[10:-10]).max() < 0.004, 'an even sky keeps its even light: no bands')
        # even places: 8 bits have no step for each light, so the light between two steps is made of points of both (dither); without it a soft sky gets bands
        g = np.linspace(0.3, 0.8, 12); q = np.repeat(np.repeat(g[None, :, None], W // 12, 1), H, 0).repeat(3, 2).astype(np.float32); o = through(q, rc.filters(L, (960, 540)))[..., 1]; want = rc.grade(rc.plain(stored(q), HLG), used)[..., 1]
        d = [255 * (o[:, 80 * i + 16:80 * i + 64].mean() - want[:, 40 * i + 8:40 * i + 32].mean()) for i in range(12)]; two = sum(len(np.unique(o[:, 80 * i + 16:80 * i + 64])) > 1 for i in range(12)); ok(two >= 6 and np.abs(np.array(d)).max() < 0.35, f'the light between two steps is kept: {two} of 12 places, {np.round(d, 2)}')
        # a whole work folder: what is measured, what is written, what `find` gives
        T = f'{D}/w'; work(T, [[scene(10 * k + i) for i in range(6)] for k in range(3)] + [[1 - (1 - scene(30 + i)) * (1 - S) for i in range(6)], [scene(40 + i, light=0.05) for i in range(6)]]); before = {f: open(f'{T}/{f}', 'rb').read() for f in ('clean4k.mp4', 'proxy.mp4', 'match/stretches.json', 'index.json')}
        L, said = quiet(rc.measure, T, HLG); clips = json.load(open(f'{T}/match/stretches.json'))['stretches']; ok([r['grade'] for r in L['clips']] == ['own'] * 4 + ['house'] and [bool(r.get('png')) for r in L['clips']] == [False] * 3 + [True, False], f'the clips of a folder: {said}')
        ok(all(open(f'{T}/{f}', 'rb').read() == b for f, b in before.items()) and sorted(os.listdir(T)) == ['clean4k.mp4', 'index.json', 'look', 'look.json', 'match', 'proxy.mp4'], 'what the other steps read does not change')
        ok(said.count('colours of clip') == 5 and 'not sure' in said.split('\n')[4] and 'taken away' in said.split('\n')[3], f'the log says which clip got which grade, and why: {said}')
        for k, (a, b) in enumerate(clips): f = rc.find(T, a + 0.2, b - 0.2); ok((f is None) == (k == 4) and (f is None or f['used'] == L['clips'][k]['used'] and bool(f['png']) == (k == 3) and (not f['png'] or os.path.exists(f['png']))), f'the look of clip {k}: {f}')
        ok(rc.find(T, clips[3][0] - 0.3, clips[3][1])['png'] and rc.find(T, 900, 901) is None and rc.find(None, 0, 1) is None and rc.find(f'{T}/match', 0, 1) is None, 'the clip that holds most of a part decides; no file, no look')
        # the colour table: made one time in a run, in a folder that goes away with the run
        f = rc.find(T, clips[0][0], clips[0][1]); made = []; real = rc.table; rc.table = lambda x: made.append(1) or real(x); a = rc.cube_of(f); k = len(made); b = rc.cube_of(dict(f)); rc.table = real; ok(a == b and k <= 1 and len(made) == k and os.path.exists(a) and rc.filters(f, (960, 540)).count(os.path.basename(a)) == 1, f'one table for one look: {a} {b} {made}')
        def full(t, path): open(path, 'w').write('LUT_3D_SIZE 33\n0 0 0\n'); raise OSError('no space left')
        real = rc.write_cube; rc.write_cube = full; x = dict(f, soft=0.123)
        try: rc.cube_of(x); ok(False, 'a full disk')
        except OSError: pass
        rc.write_cube = real; ok(open(rc.cube_of(x)).read().count('\n') == 1 + rc.GRID ** 3, 'a full disk leaves no half table for the next part of the run')
        os.makedirs(f'{D}/scratch'); r = subprocess.run([sys.executable, '-c', f"import sys; sys.path.insert(0, {HERE!r}); import os, reel_colour as rc; l = rc.sure({T!r}, {clips[3][0]}, {clips[3][1]}, {T + '/clean4k.mp4'!r}); print(bool(l), os.path.exists(rc.cube_of(l)))"], capture_output=True, text=True, env={**os.environ, 'TMPDIR': f'{D}/scratch'})
        ok(r.stdout == 'True True\n' and os.listdir(f'{D}/scratch') == [], f'no table stays behind: {r.stdout} {r.stderr} {os.listdir(f"{D}/scratch")}')
        # a wrong number or a broken file: the house tone and one line that names the cause
        text = open(f'{T}/look.json').read(); veil = f"{T}/look/{L['clips'][3]['png']}"; png = open(veil, 'rb').read(); a, b = clips[3][0] + 0.2, clips[3][1] - 0.2
        def broken(what, words, change=None, raw=None):
            """`change` of look.json (or its text) -> `sure` gives nothing, in one line with `words`."""
            x = json.loads(text)
            if change: change(x['clips'][3], x)
            open(f'{T}/look.json', 'w').write(raw if raw is not None else json.dumps(x)); r, said = quiet(rc.sure, T, a, b, f'{T}/clean4k.mp4'); open(f'{T}/look.json', 'w').write(text); open(veil, 'wb').write(png)
            ok(r is None and said.count('\n') == 1 and said.startswith('colours: the house tone for ') and words in said, f'{what}: {r} {said}')
        ok(quiet(rc.sure, T, a, b, f'{T}/clean4k.mp4')[0]['png'] == veil, 'a good look passes')
        for x in (math.nan, math.inf, -math.inf, None, '0.5', 7, -1): broken(f'a middle of {x}', 'the black, the middle and the white', lambda r, _: r['used'].__setitem__(1, x)); broken(f'a hold of {x}', 'soft and ball', lambda r, _: r.update(soft=x)); broken(f'a far light of {x}', 'the far light', lambda r, _: r.update(far=x))
        broken('two numbers', 'the black, the middle', lambda r, _: r.update(used=r['used'][:2])); broken('no numbers', 'used', lambda r, _: r.pop('used')); broken('no far light (a file of an older version)', 'far', lambda r, _: r.pop('far')); broken('no kind of light', 'trc', lambda r, L: L.pop('trc')); broken('another kind of light', 'no house tone', lambda r, L: L.update(trc='bt709'))
        broken('a time that is no number', 'a clip of look.json', lambda r, _: r.update(clip=[math.nan, 9])); broken('no clip there', 'no clip here', lambda r, L: L['clips'].pop(3)); broken('no clips', 'no clip here', lambda r, L: L['clips'].clear()); broken('a file that is cut off', 'JSON', raw=text[:len(text) // 2]); broken('an empty file', 'JSON', raw=''); broken('a list', 'TypeError', raw='[1, 2]')
        broken('a grade that nobody knows', "'Own', not 'own' or 'house'", lambda r, _: r.update(grade='Own'))
        for w, h in ((W, H - 30), (W - 30, H)): open(veil, 'wb').write(cv2.imencode('.png', np.full((h, w, 3), 50000, np.uint16))[1].tobytes()); broken(f'a veil of {w}x{h}', 'is no veil of')
        broken('a veil with no name', 'no picture of it', lambda r, _: r.pop('png')); broken('a veil that is not there', 'missing or broken', lambda r, _: r.update(png='veil-99.png'))
        for what, words, data in (('a veil that is cut off', 'veil', png[:len(png) // 3]), ('a veil that is no picture', 'missing or broken', b'x'), ('a black veil', 'is no veil', cv2.imencode('.png', np.zeros((H, W, 3), np.uint16))[1].tobytes()), ('a grey veil of 8 bits', 'is no veil', cv2.imencode('.png', np.zeros((H, W), np.uint8) + 200)[1].tobytes())): open(veil, 'wb').write(data); broken(what, words)
        real = rc.graded
        for what, words, f in (('a table that is black', 'black', lambda x, l: real(x, l) * 0.02), ('a table of one colour', 'flat', lambda x, l: real(x, l) * 0 + 0.5), ('a table with a hole', 'hole', lambda x, l: real(x, l) * math.nan)): rc.graded = f; rc.SCRATCH.clear(); broken(what, words)
        rc.graded = real; rc.SCRATCH.clear(); real = rc.filters; rc.filters = lambda *a: 'nofilter'; broken('an ffmpeg that does not have the filters', 'nofilter'); rc.filters = real
        r, said = quiet(rc.measure, T, 'bt709'); ok(r is None and not os.path.exists(f'{T}/look.json') and not os.path.exists(f'{T}/look') and 'not HDR' in said, f'a film that is not HDR keeps the colours of its phone, and an old look goes away: {said}')
        os.remove(f'{T}/proxy.mp4'); r, said = quiet(rc.measure, T, HLG); ok(r is None and not os.path.exists(f'{T}/look.json') and 'the house tone stays' in said, f'an error never stops the reel: {said}')
        # a made-up HLG film, cut by the chip and by software and joined: the same numbers, the same colours
        raw = b''.join((cv2.resize(scene(i // 6), (1280, 720), interpolation=cv2.INTER_NEAREST) * 65535).astype(np.uint16).tobytes() for i in range(30)); film = f'{D}/film.mov'
        ff('-f', 'rawvideo', '-pix_fmt', 'rgb48le', '-s', '1280x720', '-r', '6', '-i', '-', '-f', 'lavfi', '-i', 'sine=r=48000', '-shortest', '-r', '60', '-vf', 'format=gbrp16le,setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr:range=pc,zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt2020:t=arib-std-b67:m=bt2020nc:r=tv:npl=203,format=yuv420p10le',
           '-c:v', 'libx265', '-preset', 'ultrafast', '-crf', '10', '-threads', '2', '-x265-params', f'log-level=error:pools=2:keyint=60:colorprim=bt2020:transfer={HLG}:colormatrix=bt2020nc:range=limited', '-tag:v', 'hvc1', '-c:a', 'aac', film, input=raw)
        info = fc.probe(film); ok(info['trc'] == HLG, info); two = {}; old = fc.CLEAN_W; fc.CLEAN_W = 960
        for by, env in (('software', '0'), ('chip', 'auto')) if fc.has_chip() else (('software', '0'),):
            T = f'{D}/{by}'; os.makedirs(T); os.environ['CLEAN_CHIP'] = env; S2 = [[0.0, 4.9]]
            parts, said = quiet(lambda: [fc.clean_stretch(film, i, a, b, info, T) for i, (a, b) in enumerate(S2)]); ok(parts[0]['by'] == by, said); _, said = quiet(fc.join, T, S2, info, parts); del os.environ['CLEAN_CHIP']
            ok(os.path.exists(f'{T}/look.json') and 'colours of clip 0' in said, f'the join measures the colours: {said}'); f = rc.find(T, 0.5, 4.0); ok(f, f'{by}: {said}')
            o = ff('-ss', '1.02', '-i', f'{T}/clean4k.mp4', '-frames:v', '1', '-vf', rc.filters(f, (960, 540)), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'); two[by] = f['used'], np.frombuffer(o, np.uint8).reshape(540, 960, 3).astype(float)
        fc.CLEAN_W = old
        if len(two) == 2: (a, x), (b, y) = two.values(); ok(np.abs(np.array(a) - b).max() < 0.006 and np.abs(x.mean((0, 1)) - y.mean((0, 1))).max() < 0.6 and np.quantile(np.abs(cv2.blur(x - y, (15, 15))), 0.999) < 3, f'the chip and software give the same colours: {a} {b} {x.mean((0, 1)) - y.mean((0, 1))} {np.quantile(np.abs(cv2.blur(x - y, (15, 15))), [0.99, 0.999, 1])}')
        else: print('no video chip here: both ways are not compared', file=sys.stderr)


home = os.environ.get('HL_HOME') or next((p for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash'), *sorted(glob.glob(os.path.expanduser('~/kicksmash-local/*')))) if os.path.exists(os.path.join(p, 'fonts'))), None)
if not home: without('no folder with fonts/ (HL_HOME) here', 'draw', 'drawn ball')
if 'drawn ball' in GROUPS:      # render.py on a made-up film of 60 pictures a second: a ball flies past the lens in the first second, a small one in the next
    with tempfile.TemporaryDirectory() as D:
        T = f'{D}/w'; os.makedirs(f'{T}/match'); p = scene(1); raw = []
        for i in range(132):
            q = p.copy(); w, h = (13, 9) if i < 66 else (2, 2); cv2.ellipse(q, (int(-10 + 7.5 * (i % 66)), 200 - i % 66), (w, h), 0, 0, 360, (0.78, 0.84, 0.36), -1); raw.append(coded(q))
        for name, r, k in (('clean4k', '60000/1001', 1), ('proxy', '30000/1001', 2)):
            ff('-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', '1920x1080', *C709, '-r', r, '-i', '-', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264', '-preset', 'ultrafast', '-threads', '2', '-crf', '8', '-g', '30', '-pix_fmt', 'yuv420p', *C709, '-c:a', 'aac', f'{T}/{name}.mp4', input=b''.join(raw[::k]))
        J = lambda x, f: json.dump(x, open(f, 'w')); J({'clean4k.mp4': {'start': 0.0}}, f'{T}/index.json')
        def look(ball): J({'trc': HLG, 'size': [W, H], 'clips': [{'clip': [0.0, 2.2], 'grade': 'own', 'used': STATS, 'soft': 0.0, 'ball': ball, 'far': 1.0}]}, f'{T}/look.json')
        code = open(f'{HERE}/render.py').read(); line = "if not (src.look and src.look.get('ball')): return read(src, 0, None)"; ok(code.count(line) == 1, 'the line of the large ball'); before = f'{D}/render_before.py'; open(before, 'w').write(code.replace(line, 'return read(src, 0, None)').replace('os.path.dirname(os.path.abspath(__file__))', repr(HERE)))
        def draw(name, seg, by=f'{HERE}/render.py', **env):
            J(seg, f'{D}/s.json'); r = subprocess.run([sys.executable, by, f'{T}/proxy.mp4', f'{D}/s.json', f'{D}/{name}.mp4'], capture_output=True, text=True, env={**os.environ, 'HL_HOME': home, 'HIRES': T, 'CACHE': f'{D}/cache-{name}', 'GRAD_ND': '0', 'SRMIX': '0', 'COUNTER': '0', 'OMP_NUM_THREADS': '2', **env}); ok(r.returncode == 0 and 'Broken pipe' not in r.stderr, (name, (r.stdout + r.stderr)[-700:])); w, h = (270, 480) if env.get('TALL') else (480, 270)
            return np.frombuffer(ff('-i', f'{D}/{name}.mp4', '-an', '-vf', f'scale={w}:{h}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'), np.uint8).reshape(-1, h, w, 3).astype(float), r.stdout
        for what, seg, env in (('wide', {'kind': 'clip', 't0': 0.1, 't1': 1.0}, {}), ('tall', {'kind': 'clip', 't0': 0.1, 't1': 1.0}, {'TALL': '1'}), ('replay', {'kind': 'replay', 't0': 0.2, 't1': 0.9, 'zoom': 1.2, 'speed': 0.5, 'cx': 960, 'cy': 660}, {})):
            look(0.5); (new, log), (old, _) = draw('new', seg, **env), draw('old', seg, by=before, **env); look(0.0); none, _ = draw('none', seg, **env); ok(len(new) == len(old) == len(none), f'{what}: as many pictures: {len(new)} {len(old)}')
            seen = [i for i in range(3, len(new) - 5) if (np.abs(old[i] - none[i]).max(-1) > 30).sum() > 25]; left = [float(np.abs(new[i] - none[i]).max(-1)[np.abs(old[i] - none[i]).max(-1) > 30].mean() / np.abs(old[i] - none[i]).max(-1)[np.abs(old[i] - none[i]).max(-1) > 30].mean()) for i in seen]
            ok(len(seen) >= 10 and max(left) < 0.25, f'{what}: the large ball has lost its extra colour in all of {len(seen)} pictures: {max(left, default=1)}')
            if what == 'replay': ok('4K piece clean4k.mp4' in log and '59.94' in log and min(np.abs(a - b).max() for a, b in zip(new[8:-8], new[9:-7])) > 40, f'a film of 60 pictures a second keeps its replay, and each picture of it is a new one: {log[-300:]}')
        # the same film at 120 pictures a second, each picture twice: the same replay, and the ball is read again at the right moment
        look(0.5); seg = {'kind': 'replay', 't0': 0.2, 't1': 0.9, 'zoom': 1.2, 'speed': 0.5, 'cx': 960, 'cy': 660}; one, _ = draw('one', seg); os.rename(f'{T}/clean4k.mp4', f'{D}/at60.mp4'); ff('-i', f'{D}/at60.mp4', '-vf', 'fps=120000/1001', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '8', '-g', '60', '-pix_fmt', 'yuv420p', *C709, '-c:a', 'copy', f'{T}/clean4k.mp4'); two, log = draw('two', seg); os.replace(f'{D}/at60.mp4', f'{T}/clean4k.mp4')
        ok('119.88' in log and len(one) == len(two) and min(np.percentile(np.abs(one[5:-5] - two[5 + d:len(two) - 5 + d]).max((1, 2, 3)), 90) for d in (-1, 0, 1)) < 40, f"a film of 120: {[np.abs(one[5:-5] - two[5 + d:len(two) - 5 + d]).max((1, 2, 3)).round() for d in (-1, 0, 1)]}")
        for what, seg in (('clip', {'kind': 'clip', 't0': 1.2, 't1': 2.1}), ('replay', {'kind': 'replay', 't0': 1.3, 't1': 1.9, 'zoom': 1.2, 'speed': 0.5, 'cx': 960, 'cy': 660})):
            look(0.5); draw('new', seg); draw('old', seg, by=before); ok(open(f'{D}/new.mp4', 'rb').read() == open(f'{D}/old.mp4', 'rb').read(), f'{what}: with a small ball the file is the same to the last byte'); look(0.0); draw('none', seg); ok(open(f'{D}/new.mp4', 'rb').read() != open(f'{D}/none.mp4', 'rb').read(), f'{what}: and that small ball has its extra colour')
if 'draw' in GROUPS:
    if True:
        with tempfile.TemporaryDirectory() as D:
            T = f'{D}/w'; S = side(); H6 = lambda s, V=None: [scene(s + i, light=1.2 if s == 10 else 1) if V is None else 1 - (1 - scene(s + i)) * (1 - V) for i in range(6)]; work(T, [H6(0), H6(10), H6(20), H6(30, S)]); quiet(rc.measure, T, HLG); L = json.load(open(f'{T}/look.json')); c = [r['clip'] for r in L['clips']]
            def draw(name, seg, by=f'{HERE}/render.py', **env):
                json.dump(seg, open(f'{D}/{name}.json', 'w')); r = subprocess.run([sys.executable, by, f'{T}/proxy.mp4', f'{D}/{name}.json', f'{D}/{name}.mp4'], capture_output=True, text=True, env={**os.environ, "HL_HOME": home, "HIRES": T, "CACHE": f"{D}/cache", "GRAD_ND": "0", "SRMIX": "0", "COUNTER": "0", "OMP_NUM_THREADS": "2", **env}); ok(r.returncode == 0, (name, (r.stdout + r.stderr)[-700:])); log[name] = r.stdout
                tall = env.get('TALL') == '1'; w, h = (270, 480) if tall else (480, 270); o = ff('-ss', '0.6' if seg['kind'] == 'replay' else '0.3', '-i', f'{D}/{name}.mp4', '-frames:v', '1', '-vf', f'scale={w}:{h}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'); return np.frombuffer(o, np.uint8).reshape(h, w, 3) / 255.0
            log = {}
            def clip(k, **m): return {'kind': 'clip', 't0': c[k][0] + 0.1, 't1': c[k][0] + 1.0, **m}
            def replay(k): return {'kind': 'replay', 't0': c[k][0] + 0.1, 't1': c[k][0] + 0.9, 'zoom': 1.6, 'speed': 0.5, 'cx': 1200, 'cy': 600}
            court = np.s_[200:225, 380:410]; mean = lambda x, at: x[at].reshape(-1, 3).mean(0)
            def graded(k, at): p = rc.clear(np.median([rc.plain(stored(q), HLG) for q in (H6(30, S) if k == 3 else H6(10 * k))], 0), S * [rc.STRENGTH] if k == 3 else np.zeros(1)); l = dict(L['clips'][k], trc=HLG); return mean(rc.graded(rc.far_lit(p, l['far'], rc.far_mask(H)), l), at)
            wide = {k: draw(f'wide{k}', clip(k)) for k in (1, 3)}; tall = {k: draw(f'tall{k}', clip(k), TALL='1') for k in (1, 3)}; slow = {k: draw(f'slow{k}', replay(k)) for k in (1, 3)}; files = sorted(os.listdir(f'{D}/cache'))
            for k in (1, 3): ok(np.abs(mean(wide[k], court) - graded(k, court)).max() < (0.02 if k == 1 else 0.05), f'clip {k} is drawn with its own colours: {mean(wide[k], court)} {graded(k, court)}')
            still = mean(rc.graded(np.median([rc.plain(stored(q), HLG) for q in H6(30, S)], 0), dict(L['clips'][3], trc=HLG)), court); far = lambda x: np.abs(x - mean(wide[1], court))
            ok((far(mean(wide[3], court)) < 0.55 * far(still))[:2].all(), f'the hazy clip comes to the clear one: {mean(wide[1], court)} {mean(wide[3], court)}, with its veil {still}')
            sky = np.s_[35:55, 130:138]; ok(np.abs(mean(wide[1], sky) - graded(1, sky)).max() < 0.03, f'the sky gets the far light: {mean(wide[1], sky)} {graded(1, sky)}')
            # the check at the end of a reel on the drawn film: a backlit clip passes, and a look with no far light is caught
            qa = lambda f: reel_qa.check_exposure_samples(*reel_qa._sample_exposure_wide(f'{D}/{f}.mp4', [0.2, 0.4, 0.6])); good = open(f'{T}/look.json').read(); x = json.loads(good); x['clips'][1]['far'] = 1; a = qa('wide1'); open(f'{T}/look.json', 'w').write(json.dumps(x)); draw('nofar', clip(1)); open(f'{T}/look.json', 'w').write(good); b = qa('nofar')
            ok(L['clips'][1]['far'] < 0.9 and a['ok'], f'the drawn backlit clip: {a}'); ok(not b['ok'] and any('glare' in f for f in b['failures']), f'with no far light: {b}')
            for k in (1, 3):        # the same place of the court in the wide reel, in the tall one and in the replay
                a = mean(wide[k], np.s_[205:222, 235:260]); b = mean(tall[k], np.s_[324:340, 131:156]); ok(np.abs(a - b).max() < 0.03, f'wide and tall, clip {k}: {a} {b}')
                q = mean(slow[k], np.s_[225:248, 290:318]); p = mean(wide[k], np.s_[205:222, 330:350]); ok(np.abs(q - p).max() < 0.05, f'the replay of clip {k}: {q} {p}')
            # the tall reel colours only the columns that it shows: to the last bit the same picture as with the whole picture coloured
            code = open(f'{HERE}/render.py').read(); part = 'a, b = columns() if columns and src.look else (0, PW)'; ok(code.count(part) == 1, 'the line of the crop'); whole = f'{D}/render_whole.py'; open(whole, 'w').write(code.replace(part, 'a, b = 0, PW').replace('os.path.dirname(os.path.abspath(__file__))', repr(HERE)))
            for k in (1, 3): draw('whole', clip(k), by=whole, TALL='1'); ok(open(f'{D}/whole.mp4', 'rb').read() == open(f'{D}/tall{k}.mp4', 'rb').read(), f'the tall picture of clip {k} is the same with and without the crop')
            for name, seg in (('wide1', clip(1)), ('slow1', replay(1))): draw('lit', seg, GRAD_ND='1'); ok(open(f'{D}/lit.mp4', 'rb').read() == open(f'{D}/{name}.mp4', 'rb').read(), f'the light of a bright far side (exposure.py) is not changed again after the grade: {name}')
            old = draw('proxy1', dict(clip(1), t1=c[1][0] + 0.8), HIRES=f'{D}/none'); ok(np.abs(mean(old, court) - mean(wide[1], court)).max() > 0.02, 'with no folder of the look: the house tone')
            # a clip that is not sure, and a folder with no look: the same bytes as before this file was made
            os.rename(f'{T}/look.json', f'{D}/keep.json'); a = [draw('a', clip(1)), open(f'{D}/a.mp4', 'rb').read()]; draw('ar', replay(1)); plain_files = sorted(set(os.listdir(f'{D}/cache')) - set(files)); ok(len(files) == 2 and len(plain_files) == 1, f'a replay with another look is another file of the cache: {files} {plain_files}')
            L['clips'][1] = {'grade': 'house', 'why': 'x', 'clip': c[1]}; json.dump(L, open(f'{T}/look.json', 'w')); draw('a', clip(1)); ok(open(f'{D}/a.mp4', 'rb').read() == a[1], 'a clip that is not sure is drawn byte for byte as before'); draw('ar', replay(1)); ok(len(os.listdir(f'{D}/cache')) == 3, 'and its replay is the same file of the cache')
            # a broken look.json: the reel is drawn, byte for byte in the house tone, and the log names the cause
            good = open(f'{D}/keep.json').read(); x = json.loads(good); x['clips'][1]['used'][1] = math.nan
            for what, words, text in (('a number that is no number', 'the black, the middle', json.dumps(x)), ('a file that is cut off', 'JSON', good[:len(good) // 2])): open(f'{T}/look.json', 'w').write(text); draw('b', clip(1)); ok(open(f'{D}/b.mp4', 'rb').read() == a[1] and log['b'].count('colours: the house tone for') == 1 and words in log['b'], f'{what}: {log["b"]}')
            # all numbers are good and the picture would still be black (a veil that takes nearly all light): the last guard, before the drawing
            open(f'{T}/look.json', 'w').write(good); draw('c', clip(3)); os.remove(f'{T}/look.json'); draw('c0', clip(3)); open(f'{T}/look.json', 'w').write(good); veil = f"{T}/look/{json.loads(good)['clips'][3]['png']}"; png = open(veil, 'rb').read(); cv2.imwrite(veil, np.full((H, W, 3), int(0.2 * 65535), np.uint16)); draw('d', clip(3)); open(veil, 'wb').write(png)
            ok(open(f'{D}/d.mp4', 'rb').read() == open(f'{D}/c0.mp4', 'rb').read() and 'the picture is black' in log['d'] and open(f'{D}/c.mp4', 'rb').read() != open(f'{D}/c0.mp4', 'rb').read(), f'a black picture is never drawn: {log["d"]}')
            json.dump(L, open(f'{T}/look.json', 'w'))
            for name, seg in (('a', clip(1)), ('ar', replay(1))): draw('lit', seg, GRAD_ND='1'); ok(open(f'{D}/lit.mp4', 'rb').read() != open(f'{D}/{name}.mp4', 'rb').read(), f'with the house tone the bright far side gets less light, as before (or the check above says nothing): {name}')
print(last_line())
