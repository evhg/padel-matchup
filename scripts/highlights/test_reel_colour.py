"""Tests of reel_colour.py: the grade of a clip, the veil of a low sun, what is not sure, and the drawing (render.py) with the colours of a clip. Plain asserts,
no real film: every picture is drawn here. python scripts/highlights/test_reel_colour.py [names of the groups]      (numpy, opencv, pillow, an ffmpeg with zscale;
about 40 seconds. What a machine does not have is said, and its part is left out.)"""
import contextlib, io, json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
GROUPS = sys.argv[1:] or ['maths', 'veil', 'film', 'draw']; n = [0]
def ok(x, what):
    n[0] += 1
    if not x: print('FAIL', str(what)[:900]); sys.exit(1)


try: import cv2, numpy as np
except ImportError: print('ok 0 checks (no numpy or no opencv here: nothing of reel_colour.py can run)'); sys.exit(0)
import film_clips as fc, reel_colour as rc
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
    x = out((0.75, 0.36, 0.18)); ok(strong(x) < 0.62, f'orange skin comes back: {x} {strong(x)}')
    x = out(COURT); ok(strong(x) > strong(A(*COURT)) and strong(x) < 0.88 and abs(float(rc.hue_of(x) - rc.hue_of(A(*COURT)))) < 4, f'the court gets a clean blue, inside its range: {x}')
    for c in (GRASS, (0.25, 0.55, 0.12), (0.10, 0.50, 0.05)): x = out(c); ok(abs(float(rc.hue_of(x) - rc.hue_of(A(*c)))) < 6 and strong(x) < strong(A(*c)) + 0.12, f'grass stays grass: {c} {x} {strong(x)} {strong(A(*c))}')
    for c in ((0.95, 0.87, 0.47), (0.86, 0.90, 0.25), (0.98, 0.95, 0.40)): x = out(c); ok(strong(x) > strong(A(*c)) - 0.02 and x @ rc.LIGHT > A(*c) @ rc.LIGHT - 0.02, f'a bright yellow ball stays yellow: {c} {x} {strong(A(*c))} {strong(x)}')
    q = np.random.default_rng(2).random((4000, 3)).astype(np.float32) ** 0.7; o = rc.grade(q, STATS); far = strong(o) > 0.1; d = np.abs((rc.hue_of(o) - rc.hue_of(q) + 180) % 360 - 180)[far]
    ok(d.max() < 1 and o.max() <= 1 and o.min() >= 0, f'a strong colour is not cut off at one side: its hue stays {d.max()}')
    x = rc.table(STATS)[24, 12, 6]; ok(np.abs(x - out((0.75, 0.375, 0.1875))).max() < 1e-5 and strong(x) < 0.62, f'the table has the grade and the skin guard in it: {x}')
    ok(rc.unsure(STATS, 9) == '' and 'pictures' in rc.unsure(STATS, 3) and 'light goes' in rc.unsure([0.1, 0.2, 0.3], 9) and 'middle' in rc.unsure([0.0, 0.05, 0.9], 9) and 'middle' in rc.unsure([0.3, 0.9, 1.0], 9), 'what is not sure')


if 'veil' in GROUPS:
    clean = [shots(k) for k in range(5)]; L, V = rc.look(clean, HLG); ok(all(v is None for v in V) and all(r['grade'] == 'own' and 'no veil' in r['haze'] for r in L['clips']), f'a film with no haze: no veil on any clip {L}')
    S = side(); both = clean[:3] + [shots(3, V=S), shots(4, V=S * 0.95)]; L2, V2 = rc.look(both, HLG); ok([v is not None for v in V2] == [False] * 3 + [True] * 2, f'the veil is on the clips that have it: {[r["haze"] for r in L2["clips"]]}')
    ok(L2['clips'][0]['measured'] == L['clips'][0]['measured'], 'a clear clip of a hazy film is measured as before')
    true = np.median([scene(30 + i) for i in range(6)], 0); seen = np.median(rc.plain(both[3], HLG), 0); got = rc.clear(seen, V2[3]); right = np.s_[:, 380:]
    before, after = np.abs(seen - true)[right].mean((0, 1)), np.abs(got - true)[right].mean((0, 1)); ok((after < 0.45 * before)[:2].all() and after[2] < before[2], f'the veil goes: {before} {after}'); ok((got[right].mean((0, 1)) >= true[right].mean((0, 1)) - 0.02).all(), 'and not more than it: the evening stays')
    ok(np.abs(got - seen)[:, :120].max() < 0.03, 'the other side of the picture does not change'); ok(np.abs(np.diff(V2[3], axis=1)).max() < 0.012 and np.abs(np.diff(V2[3], axis=0)).max() < 0.012, 'the veil has no edge')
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


can = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True).stdout if any(os.access(os.path.join(d, 'ffmpeg'), os.X_OK) for d in os.environ['PATH'].split(os.pathsep)) else ''
if not all(f' {w} ' in can for w in ('zscale', 'lut3d', 'blend', 'lutyuv')): print('no ffmpeg with zscale: the parts "film" and "draw" are left out', file=sys.stderr); GROUPS = [g for g in GROUPS if g not in ('film', 'draw')]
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
        ok(len({rc.name_of(x) for x in (L, LV, dict(L, used=[0.05, 0.48, 0.925]), dict(LV, used=[0.05, 0.48, 0.925]))}) == 4 and rc.name_of(L) == rc.name_of(dict(L)), 'each look has its own name')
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


if 'draw' in GROUPS:
    home = os.environ.get('HL_HOME') or next((p for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')) if os.path.exists(os.path.join(p, 'fonts'))), None)
    if not home: print('no folder with fonts/ (HL_HOME): the drawing is left out', file=sys.stderr)
    else:
        with tempfile.TemporaryDirectory() as D:
            T = f'{D}/w'; S = side(); H6 = lambda s, V=None: [scene(s + i, light=1.2 if s == 10 else 1) if V is None else 1 - (1 - scene(s + i)) * (1 - V) for i in range(6)]; work(T, [H6(0), H6(10), H6(20), H6(30, S)]); quiet(rc.measure, T, HLG); L = json.load(open(f'{T}/look.json')); c = [r['clip'] for r in L['clips']]
            def draw(name, seg, **env):
                json.dump(seg, open(f'{D}/{name}.json', 'w')); r = subprocess.run([sys.executable, f'{HERE}/render.py', f'{T}/proxy.mp4', f'{D}/{name}.json', f'{D}/{name}.mp4'], capture_output=True, text=True, env={**os.environ, "HL_HOME": home, "HIRES": T, "CACHE": f"{D}/cache", "GRAD_ND": "0", "SRMIX": "0", "COUNTER": "0", "OMP_NUM_THREADS": "2", **env}); ok(r.returncode == 0, (name, (r.stdout + r.stderr)[-700:]))
                tall = env.get('TALL') == '1'; w, h = (270, 480) if tall else (480, 270); o = ff('-ss', '0.6' if seg['kind'] == 'replay' else '0.3', '-i', f'{D}/{name}.mp4', '-frames:v', '1', '-vf', f'scale={w}:{h}:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'); return np.frombuffer(o, np.uint8).reshape(h, w, 3) / 255.0
            def clip(k, **m): return {'kind': 'clip', 't0': c[k][0] + 0.1, 't1': c[k][0] + 1.0, **m}
            def replay(k): return {'kind': 'replay', 't0': c[k][0] + 0.1, 't1': c[k][0] + 0.9, 'zoom': 1.6, 'speed': 0.5, 'cx': 1200, 'cy': 600}
            court = np.s_[200:225, 380:410]; mean = lambda x, at: x[at].reshape(-1, 3).mean(0)
            def graded(k, at): p = rc.clear(np.median([rc.plain(stored(q), HLG) for q in (H6(30, S) if k == 3 else H6(10 * k))], 0), S * [rc.STRENGTH] if k == 3 else np.zeros(1)); return mean(rc.skin_guard(rc.grade(p, L['clips'][k]['used'])), at)
            wide = {k: draw(f'wide{k}', clip(k)) for k in (1, 3)}; tall = {k: draw(f'tall{k}', clip(k), TALL='1') for k in (1, 3)}; slow = {k: draw(f'slow{k}', replay(k)) for k in (1, 3)}; files = sorted(os.listdir(f'{D}/cache'))
            for k in (1, 3): ok(np.abs(mean(wide[k], court) - graded(k, court)).max() < (0.02 if k == 1 else 0.05), f'clip {k} is drawn with its own colours: {mean(wide[k], court)} {graded(k, court)}')
            still = mean(rc.skin_guard(rc.grade(np.median([rc.plain(stored(q), HLG) for q in H6(30, S)], 0), L['clips'][3]['used'])), court); far = lambda x: np.abs(x - mean(wide[1], court))
            ok((far(mean(wide[3], court)) < 0.55 * far(still))[:2].all(), f'the hazy clip comes to the clear one: {mean(wide[1], court)} {mean(wide[3], court)}, with its veil {still}')
            for k in (1, 3):        # the same place of the court in the wide reel, in the tall one and in the replay
                a = mean(wide[k], np.s_[205:222, 235:260]); b = mean(tall[k], np.s_[324:340, 131:156]); ok(np.abs(a - b).max() < 0.03, f'wide and tall, clip {k}: {a} {b}')
                q = mean(slow[k], np.s_[225:248, 290:318]); p = mean(wide[k], np.s_[205:222, 330:350]); ok(np.abs(q - p).max() < 0.05, f'the replay of clip {k}: {q} {p}')
            for name, seg in (('wide1', clip(1)), ('slow1', replay(1))): draw('lit', seg, GRAD_ND='1'); ok(open(f'{D}/lit.mp4', 'rb').read() == open(f'{D}/{name}.mp4', 'rb').read(), f'the light of a bright far side (exposure.py) is not changed again after the grade: {name}')
            old = draw('proxy1', dict(clip(1), t1=c[1][0] + 0.8), HIRES=f'{D}/none'); ok(np.abs(mean(old, court) - mean(wide[1], court)).max() > 0.02, 'with no folder of the look: the house tone')
            # a clip that is not sure, and a folder with no look: the same bytes as before this file was made
            os.rename(f'{T}/look.json', f'{D}/keep.json'); a = [draw('a', clip(1)), open(f'{D}/a.mp4', 'rb').read()]; draw('ar', replay(1)); plain_files = sorted(set(os.listdir(f'{D}/cache')) - set(files)); ok(len(files) == 2 and len(plain_files) == 1, f'a replay with another look is another file of the cache: {files} {plain_files}')
            L['clips'][1] = {'grade': 'house', 'why': 'x', 'clip': c[1]}; json.dump(L, open(f'{T}/look.json', 'w')); draw('a', clip(1)); ok(open(f'{D}/a.mp4', 'rb').read() == a[1], 'a clip that is not sure is drawn byte for byte as before'); draw('ar', replay(1)); ok(len(os.listdir(f'{D}/cache')) == 3, 'and its replay is the same file of the cache')
            for name, seg in (('a', clip(1)), ('ar', replay(1))): draw('lit', seg, GRAD_ND='1'); ok(open(f'{D}/lit.mp4', 'rb').read() != open(f'{D}/{name}.mp4', 'rb').read(), f'with the house tone the bright far side gets less light, as before (or the check above says nothing): {name}')
print(f'ok {n[0]} checks')
