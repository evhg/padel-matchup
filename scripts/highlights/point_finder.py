"""Finds every point of a padel film from one low-rate read of the picture and the sound, with no person.

usage: python point_finder.py film.MOV court.json out.json --detector yolox_s.onnx [--threads 2] [--looked seen.json] [--wrap "lock command"]
       a copy that begins later, without sound:  python point_finder.py copy.mp4 court.json out.json --t0 920 --sound film.MOV --detector ...

What it writes (all times are film seconds):
  points     serve_t, end_t (the players stop: about 3 s after the ball is dead), a confidence for the point, its serve, its end and "one whole rally", and the evidence
  not_play   warm_up, break (40 s or more without a point: change of ends, a drink) and no_camera
  reel       the best long rallies, best first, with the times of the clip. A rally that is not sure enough is left out: a wrong clip is worse than none

How it works
  1. ffmpeg gives the key frames only (about one a second), 1280 px wide. A film with few key frames is decoded whole at one picture a second.
  2. YOLOX-s finds the bodies. Two pictures share one run: each whole and small, and the far half of each large. The camera says where the far half is.
  3. The court file (exact) turns feet into metres. The numbers are only about the game, for two bodies in each half: depth from the net (up to 6 m, then "at the back"), gaps,
     sides, speeds. How many bodies the picture shows, how large they are, and "not in view" are facts of the phone's place: no number says them.
  4. The sound gives clicks (each against its own half second) and level (against its own half minute), scaled against its own film. It is a weak witness, but it parts points.
  5. For each half second, windows of those numbers from 9 s before to 9 s after go to three small tree models: in play, a serve now, an end now.
  6. One exact pass picks the set of points that earns the most. Small logistic models say how sure each one is.
  7. A film where the usual serve or the usual play has low odds is "strange": it gets no reel list, and the reason.
The model file (point_finder_model.json) was taught on one film (IMG_7826, 942 to 2362 s), as its own phone saw it and as many virtual phones see it
(point_finder_views.py). What that is worth on a real second film is in README.md, "The point finder".
Needs: numpy, scipy, OpenCV, onnxruntime, ffmpeg, court_file.py, det.py.
"""
import argparse, json, math, os, re, resource, subprocess, sys, tempfile, threading, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LOOK_W = 1280            # the pictures are read at this width (1/3 of 4K): a far player is 50 to 100 px high there
KEY_MAX_S = 1.6          # key frames alone are enough when they come at least this often; else the film is decoded whole at 1 picture a second
NET = 10.0               # the net, metres from the near glass


def ffbin(name):
    p = '/opt/homebrew/opt/ffmpeg-full/bin/' + name
    return p if os.path.exists(p) else name


# ---------------------------------------------------------------- the camera

class Floor:
    """Court metres <-> pixels of the small pictures, for any film time. The near glass (where the camera stands) is y = 0 here, whatever end the court
    file counts from; x is 0 at the left of the picture."""

    def __init__(self, court, size):
        import court_file, court_find
        court_file.need(court); self.doc, self.size, self.cf, self.find = court, size, court_file, court_find
        y = float(court['camera']['C'][1]); self.flip = y > NET
        if min(abs(y), abs(20 - y)) > 4: raise SystemExit(f'the camera stands {y:.1f} m along the court, not at a back glass')

    def cam(self, t):
        """The camera of film time t, or None where the court file has none (the phone moved)."""
        for a, b, *_ in self.doc.get('no_camera_s') or []:
            if a <= t <= b: return None
        try: c = self.cf.camera_at(self.doc, t)
        except self.cf.NoCamera: return None
        s = self.size[0] / float((c.get('size') or [1920, 1080])[0])
        return self.find.Camera([c['f'] * s, *c['C'], *[math.radians(v) for v in c['ypr']], c.get('k1', 0.0), c.get('k2', 0.0)], tuple(self.size))

    def pixel(self, cam, P):
        P = np.atleast_2d(np.asarray(P, float)).copy()
        if self.flip: P[:, 0], P[:, 1] = 10 - P[:, 0], 20 - P[:, 1]
        return cam.project(P, ok=True)

    def _ray(self, cam, uv):
        n = (np.asarray(uv, float) - cam.c) / cam.f; m = n.copy()
        for _ in range(5): r2 = float(m @ m); m = n / (1 + cam.k1 * r2 + cam.k2 * r2 * r2)
        return cam.R.T @ np.array([m[0], m[1], 1.0])

    def ground(self, cam, uv):
        """The floor place of a pixel, or None above the horizon."""
        d = self._ray(cam, uv)
        if d[2] > -1e-4: return None
        P = cam.C + d * (-cam.C[2] / d[2]); x, y = float(P[0]), float(P[1])
        return (10 - x, 20 - y) if self.flip else (x, y)

    def at_net(self, cam, uv):
        """Where the ray of a pixel crosses the plane of the net: (x, height above the floor), or None when it never does."""
        d = self._ray(cam, uv); k = (NET - cam.C[1]) / d[1] if abs(d[1]) > 1e-6 else -1.0
        if k <= 0: return None
        P = cam.C + k * d; return float(10 - P[0] if self.flip else P[0]), float(P[2])

    def lens(self, cam):
        """The place of the lens over the floor, counted as `pixel` counts."""
        return (10 - cam.C[0], 20 - cam.C[1]) if self.flip else (cam.C[0], cam.C[1])


# ---------------------------------------------------------------- the pictures

def probe(film):
    j = json.loads(subprocess.run([ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,color_transfer:stream_side_data=rotation:format=duration', '-of', 'json', film],
                                  capture_output=True, text=True, check=True).stdout)
    s = j['streams'][0]; w, h = s['width'], s['height']
    if any(abs(int(d.get('rotation', 0))) % 180 == 90 for d in s.get('side_data_list', [])): w, h = h, w
    q = subprocess.run([ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time,flags', '-of', 'csv=p=0', '-read_intervals', '%+30', film], capture_output=True, text=True).stdout
    keys = sorted(float(l.split(',')[0]) for l in q.splitlines() if ',K' in l)
    gap = max(np.diff(keys)) if len(keys) > 2 else 99.0
    return dict(w=w, h=h, seconds=float(j['format']['duration']), key_gap=float(gap), hdr=s.get('color_transfer') if s.get('color_transfer') in ('arib-std-b67', 'smpte2084') else None)


def pictures(film, info, threads=2, wrap=(), a=None, b=None, fps=None):
    """(time, BGR picture LOOK_W wide) for the key frames of the film (or, with fps, all frames thinned to fps, from a to b). ffmpeg scales: no large picture comes here."""
    k = min(1.0, LOOK_W / max(info['w'], info['h'])); W, H = int(info['w'] * k) // 2 * 2, int(info['h'] * k) // 2 * 2
    tone = ''
    if info.get('hdr'):          # to normal colours AFTER the picture is made small (hdr.py's curve): the detector knows such pictures; some ms a picture
        import hdr
        tone = f"zscale=tin={info['hdr']}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,{hdr._TAIL},"
    key = fps is None and info['key_gap'] <= KEY_MAX_S; pre = f'fps={fps or 1},' if not key else ''
    cmd = [*wrap, ffbin('ffmpeg'), '-hide_banner', '-loglevel', 'info', '-nostats', '-nostdin', '-threads', str(threads), *(['-thread_type', 'slice', '-skip_frame', 'nokey'] if key else []),
           *(['-ss', f'{a:.3f}'] if a is not None else []), *(['-t', f'{b - a:.3f}'] if b is not None else []), '-i', film, '-map', '0:v:0', '-an',
           '-vf', f'{pre}scale={W}:{H}:flags=area,{tone}format=bgr24,showinfo=checksum=0', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE); T = []; tail = []; more = threading.Condition()

    def times():
        for l in p.stderr:
            l = l.decode('utf8', 'replace'); m = re.search(r'\bn: *\d+ .*pts_time:([-\d.]+)', l)
            with more:
                if m: T.append(float(m.group(1)))
                else: tail.append(l); del tail[:-8]
                more.notify()
        with more: T.append(None); more.notify()
    threading.Thread(target=times, daemon=True).start(); i = 0; n = W * H * 3
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n: break
        with more:
            while len(T) <= i: more.wait(60)
        if T[i] is None: raise RuntimeError('ffmpeg gave a picture without a time')
        yield T[i] + (a or 0.0), np.frombuffer(buf, np.uint8).reshape(H, W, 3); i += 1
    if p.wait(): raise RuntimeError('ffmpeg failed: ' + ''.join(tail)[-600:])


# ---------------------------------------------------------------- the bodies

class Bodies:
    """The person detector (det.py, YOLOX-s), one run for two pictures: a 640 x 640 sheet holds both pictures small (the near bodies are large) and, large, of each
    the band from SPLIT metres on (the far half and the net). The bands come from the camera."""
    SPLIT = 6.0

    def __init__(self, model, floor, threads=2):
        import det, onnxruntime as ort; self.det, self.floor = det, floor
        o = ort.SessionOptions(); o.intra_op_num_threads = threads; o.inter_op_num_threads = 1
        self.m = det.Yolox.__new__(det.Yolox); self.m.s = ort.InferenceSession(model, o, providers=['CPUExecutionProvider'])
        self.m.inp = self.m.s.get_inputs()[0].name; self.m.h = self.m.w = 640; self.m.grids = None

    def band(self, cam):
        W, H = self.floor.size; q = [(x, y, z) for x in (-.5, 10.5) for y in (self.SPLIT, NET, 20.3) for z in (0, 2.1)]
        uv, ok = self.floor.pixel(cam, q); uv = uv[ok]; (x0, y0), (x1, y1) = uv.min(0), uv.max(0)
        return max(0, int(x0)), max(0, int(y0)), min(W, int(x1) + 1), min(H, int(y1) + 1)

    def places(self, cam):
        """Where the parts go on the sheet: [(picture 0 or 1, source box, scale, ox, oy)]."""
        W, H = self.floor.size; r = min(320 / W, 320 / H); top = math.ceil(H * r); x0, y0, x1, y1 = self.band(cam); room = (640 - top) // 2
        s = min(640 / (x1 - x0), room / (y1 - y0), 2.0)
        return [(k, (0, 0, W, H), r, 320 * k, 0) for k in (0, 1)] + [(k, (x0, y0, x1, y1), s, 0, top + room * k) for k in (0, 1)]

    def look(self, imgs, cam):
        """One or two pictures with one camera -> the boxes of each, in pixels of the picture."""
        import cv2
        W, H = self.floor.size; sheet = np.full((640, 640, 3), 114, np.uint8); L = [p for p in self.places(cam) if p[0] < len(imgs)]; out = [[] for _ in imgs]
        for k, (x0, y0, x1, y1), s, ox, oy in L:
            c = cv2.resize(imgs[k][y0:y1, x0:x1], (max(1, int((x1 - x0) * s)), max(1, int((y1 - y0) * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR); sheet[oy:oy + c.shape[0], ox:ox + c.shape[1]] = c
        d = self.m.raw(sheet); d = d[d[:, 4] >= 0.2]; cx, cy = (d[:, 0] + d[:, 2]) / 2, (d[:, 1] + d[:, 3]) / 2
        for k, (x0, y0, x1, y1), s, ox, oy in L:
            b = d[(cx >= ox) & (cx < ox + (x1 - x0) * s) & (cy >= oy) & (cy < oy + (y1 - y0) * s)].copy()
            b[:, [0, 2]] = (b[:, [0, 2]] - ox) / s + x0; b[:, [1, 3]] = (b[:, [1, 3]] - oy) / s + y0; e = 2      # a body that an inner edge of the band cuts is in the small picture too
            b = b[~(((x0 > 0) & (b[:, 0] < x0 + e)) | ((x1 < W) & (b[:, 2] > x1 - e)) | ((y1 < H) & (b[:, 3] > y1 - e)))]; b[:, [0, 2]] = b[:, [0, 2]].clip(0, W); b[:, [1, 3]] = b[:, [1, 3]].clip(0, H)
            out[k].append(b)
        return [self.det.nms(np.concatenate(b)) if sum(map(len, b)) else np.zeros((0, 5)) for b in out]


# ---------------------------------------------------------------- what one picture says

TALL, WIDE = 1.75, 0.68  # m: the body height and the box width that a box is held against (measures, not claims)
TAPE = 0.90              # m: the top of the net
DEEP = 6.0               # m from the net: further back is only "at the back". No camera place tells more: the net hides far feet, the lower edge cuts near ones
MEAS = ('far_front', 'far_back', 'far_gap', 'far_mid', 'far_back_side', 'v_far', 'v_far_max', 'near_front', 'near_back', 'near_gap', 'near_mid', 'near_back_side', 'v_near', 'v_near_max', 'cross', 'front_cross')


def bodies_on_court(floor, cam, boxes):
    """The detector's boxes that stand on this court: [(x, y, height against a body of TALL there, cut off by the picture's edge, score, width against that body, feet hidden)].
    The box of a far body often ends at the tape of the net, because the net hides the feet. The floor behind that line is 17 m to 25 m away, by the height of the phone, and it says
    nothing about the body. Its depth then comes from the width of the box (rough, but the same for every phone)."""
    W, H = floor.size; out = []; cx, cy = floor.lens(cam); near = 5 * H / 720 * (NET - cy) / cam.f
    for b in boxes:
        u = (b[0] + b[2]) / 2; cut = b[3] >= H - 3; s = float(b[4]); n = None if cut else floor.at_net(cam, (u, b[3])); side = bool(b[0] <= 2 or b[2] >= W - 3)
        if n and abs(n[1] - TAPE) <= near and b[2] - b[0] < WIDE * cam.f / 4:
            y = min(max(cy + WIDE * cam.f / max(b[2] - b[0], 1), 13.0), 20.0); x = cx + (n[0] - cx) * (y - cy) / (NET - cy); r, hidden = 1.0, True
        else:
            g = floor.ground(cam, (u, min(b[3], H - 1.0))); r, hidden = None, False
            if g is None or not -1.0 <= g[1] <= 22.5: continue
            x, y = g
        if not -0.7 <= x <= 10.7: continue
        q, ok = floor.pixel(cam, [(x, max(y, .3), 0), (x, max(y, .3), TALL)]); tall = float(q[0, 1] - q[1, 1])
        if not ok.all() or tall < 4: continue
        if r is None: r = float((b[3] - b[1]) / tall)
        if s < (0.3 if y > NET else 0.45) or not cut and not 0.35 <= r <= 1.5: continue
        out.append((x, min(y, 20.0), r, cut or side, s, float((b[2] - b[0]) / tall), hidden))
    return out


def slots(T, S, far):
    """The two bodies of one half, each followed through the film -> places (n, 2, 2), nan where not seen."""
    X = np.full((len(T), 2, 2), np.nan); last = [None, None]

    def way(p, k): return 3.0 if last[k] is None or t - last[k][0] > 30 else math.hypot(p[0] - last[k][1], (p[1] - last[k][2]) * 0.5)
    for i, (t, P) in enumerate(zip(T, S)):
        if P is None: last = [None, None]; continue
        Q = sorted((p for p in P if (p[1] > NET) == far), key=lambda p: -p[4])[:2]
        if len(Q) == 2: o = (0, 1) if way(Q[0], 0) + way(Q[1], 1) <= way(Q[0], 1) + way(Q[1], 0) else (1, 0)
        else: o = (0,) if Q and way(Q[0], 0) <= way(Q[0], 1) else (1,)
        for p, k in zip(Q, o): X[i, k] = p[:2]; last[k] = (t, p[0], p[1])
    return X


HOLD = {True: 4.0, False: 15.0}      # s: a body of the far (near) half that is not seen for this long is still on the court


def fill(T, X, known, far):
    """A body that is not in the picture is missing data, not a fact of the game: it is put on the way between its two sightings. A near one is then behind the view, so at
    the back. known: the pictures that have a camera; nothing is filled over one that has none."""
    F = X.copy(); hole = np.cumsum(~known)
    for k in (0, 1):
        j = np.flatnonzero(np.isfinite(X[:, k, 0]))
        for a, b in zip(j, j[1:]):
            if b - a < 2 or T[b] - T[a] > HOLD[far] or hole[b] > hole[a]: continue
            w = ((T[a + 1:b] - T[a]) / (T[b] - T[a]))[:, None]; F[a + 1:b, k] = X[a, k] * (1 - w) + X[b, k] * w
            if not far and T[b] - T[a] > 2.5: F[a + 1:b, k, 1] = np.minimum(F[a + 1:b, k, 1], NET - DEEP)
    return F


def measure(seen):
    """seen: [(t, bodies or None)] -> (times, one row of MEAS a picture; nan: not known). Only court metres and seconds, counted from the net, for two bodies in each half:
    never how many are in the picture, how large they are, or whether the picture shows them."""
    T = np.array([q[0] for q in seen], float); S = [q[1] for q in seen]; known = np.array([p is not None for p in S], bool); n = len(T); r = np.arange(n); M = np.full((n, len(MEAS)), np.nan)
    K = {k: i for i, k in enumerate(MEAS)}; back, front = {}, {}; dt = np.r_[np.nan, np.diff(T)]
    with np.errstate(all='ignore'):
        for far, nm in ((True, 'far'), (False, 'near')):
            X = fill(T, slots(T, S, far), known, far); x = X[:, :, 0]; way = np.abs(X[:, :, 1] - NET); d = np.minimum(way, DEEP); two = np.isfinite(d).all(1); b = (way[:, 1] > way[:, 0]).astype(int)
            put = lambda k, v: M.__setitem__((slice(None), K[k]), v)      # one of two not known: the number is not known
            put(nm + '_front', d.min(1)); put(nm + '_back', d.max(1)); put(nm + '_gap', np.abs(x[:, 0] - x[:, 1])); put(nm + '_mid', np.abs(x.mean(1) - 5))
            back[nm], front[nm] = np.where(two, x[r, b], np.nan), np.where(two, x[r, 1 - b], np.nan); put(nm + '_back_side', np.abs(back[nm] - 5))
            v = np.full((n, 2), np.nan); v[1:] = np.hypot(np.diff(x, axis=0), np.diff(d, axis=0) * (0.5 if far else 1.0)); v /= dt[:, None]; v[~(dt < 3)] = np.nan      # depth is read half as well at the far end
            top = np.fmax(v[:, 0], v[:, 1]); M[:, K['v_' + nm]] = np.minimum(np.where(np.isfinite(v).all(1), v.mean(1), top), 8); M[:, K[f'v_{nm}_max']] = np.minimum(top, 8)
        M[:, K['cross']] = np.abs(back['far'] - back['near']); M[:, K['front_cross']] = np.abs(front['far'] - front['near'])      # a serve goes from corner to corner
    return T, M


# ---------------------------------------------------------------- what the sound says

SR = 16000; HOP = 160    # 10 ms
BANDS = ((200, 1000), (1000, 2500), (2500, 7500))


def sound_of(film, wrap=()):
    """The film's sound, one channel at 16 kHz (the picture is not decoded)."""
    b = subprocess.run([*wrap, ffbin('ffmpeg'), '-v', 'error', '-nostdin', '-i', film, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(b.stdout, np.float32) if b.returncode == 0 and len(b.stdout) > SR * 8 else None


def sound_rows(x):
    """Every 10 ms and band: the clicks (dB over the half second around) and the level (dB over the 30 s around). No level of the whole film is used: a film has loud
    and quiet parts, and other courts."""
    from scipy.signal import butter, sosfilt
    from scipy.ndimage import median_filter
    C, L = [], []; n = len(x) // HOP
    for lo, hi in BANDS:
        sos = butter(4, [lo, hi], 'bandpass', fs=SR, output='sos'); e = np.empty(n, np.float32); zi = np.zeros((sos.shape[0], 2)); k = HOP * 100 * 60
        for a in range(0, n * HOP, k):      # a minute at a time: small memory
            y, zi = sosfilt(sos, x[a:min(a + k, n * HOP)], zi=zi); e[a // HOP:a // HOP + len(y) // HOP] = 10 * np.log10((y.reshape(-1, HOP) ** 2).mean(1) + 1e-12)
        s = np.array([e[i:i + 100].mean() for i in range(0, n, 100)]); base = np.interp(np.arange(n), np.arange(len(s)) * 100 + 50, median_filter(s, 31))
        C.append(e - median_filter(e, 51)); L.append(e - base)
    return np.array(C, np.float32), np.array(L, np.float32)


# ---------------------------------------------------------------- one row a moment, for the two questions "is the ball in play?" and "is this a serve?"

STEP = 0.5               # s between two moments
WIN = ((-9, -5), (-5, -2.6), (-2.6, -1.1), (-1.1, 0.05), (0.05, 1.1), (1.1, 2.6), (2.6, 5), (5, 9))
SWIN = ((-6, -3), (-3, -1), (-1, 0), (0, 1), (1, 3), (3, 6))


def moments(T, M, sound, a, b):
    """-> (times, rows): for every STEP the mean of each measure in the windows around it, and the loud part of the sound in its windows."""
    t = np.arange(a, b, STEP); X = []; ok = np.isfinite(M); V = np.where(ok, M, 0)
    cs, cn = np.vstack([np.zeros(M.shape[1]), V.cumsum(0)]), np.vstack([np.zeros(M.shape[1]), ok.cumsum(0)])
    for lo, hi in WIN:
        i, j = np.searchsorted(T, t + lo), np.searchsorted(T, t + hi)
        with np.errstate(all='ignore'): X.append((cs[j] - cs[i]) / np.where(cn[j] > cn[i], cn[j] - cn[i], np.nan))
    if sound is None: X.append(np.full((len(t), len(SWIN) * 6), np.nan))
    else:
        for lo, hi in SWIN:
            for S in sound:
                for s in S:
                    r = np.full(len(t), np.nan)
                    for k, u in enumerate(t):
                        w = s[max(0, int((u + lo) * 100)):max(0, int((u + hi) * 100))]
                        if len(w) >= 50: m = max(1, len(w) // 20); r[k] = np.partition(w, -m)[-m:].mean()
                    X.append(r[:, None])
    return t, np.round(np.hstack(X), 3).astype(np.float32)      # a mean of many 6.0 is 5.9999997 or 6.0: no tree may split on that


def own_scale(X):
    """The columns of the sound against their own film (mean 0, spread 1): each phone and each hall has other contrasts. A film without sound: all 0, nothing to say."""
    c = len(SWIN) * 6; Y = X[:, -c:]; X = X.copy()
    if not np.isfinite(Y).any(): X[:, -c:] = 0; return X
    X[:, -c:] = np.round(np.nan_to_num((Y - np.nanmean(Y, 0)) / (np.nanstd(Y, 0) + 1e-6)), 3); return X


def names():
    return [f'{m}[{lo},{hi}]' for lo, hi in WIN for m in MEAS] + [f'{k}{i}[{lo},{hi}]' for lo, hi in SWIN for k in ('click', 'level') for i in range(3)]


# ---------------------------------------------------------------- moments -> points

MIN_POINT, MAX_POINT, MIN_GAP = 1.5, 80.0, 3.0       # s: a point is this long at least and at most, and this far from the next serve


def segments(play, serve, end, step=STEP, open_=3.0, w_serve=1.0, w_end=1.0, bias=0.0):
    """The best set of points for the three answers of each moment (play, serve, end: log odds; nan: no camera, no point there). A point from i to j earns the play odds of its
    moments, the serve odds of its first one and the end odds of j, and pays for being a point (open_). -> [(i, j)], j the first moment after it. One pass, exact."""
    n = len(play); bad = ~np.isfinite(play); s = np.r_[0, np.cumsum(np.where(bad, 0, play + bias))]; nb = np.r_[0, np.cumsum(bad)]; lo, hi, gap = (int(round(v / step)) for v in (MIN_POINT, MAX_POINT, MIN_GAP))
    first = np.where(np.isfinite(serve), serve, -9) * w_serve - open_; last = np.r_[np.where(np.isfinite(end), end, 0) * w_end, 0.0]
    best = np.zeros(n + 1); back = np.full(n + 1, -1)          # best[k]: the most that points over before k can earn
    for j in range(1, n + 1):
        best[j] = best[j - 1]; i = np.arange(max(0, j - hi), j - lo + 1)
        if not len(i): continue
        v = best[np.maximum(i - gap, 0)] + first[i] + s[j] - s[i] + last[j]; v[nb[j] - nb[i] > 0] = -np.inf; k = int(v.argmax())
        if v[k] > best[j]: best[j], back[j] = v[k], i[k]
    out, j = [], n
    while j > 0:
        if back[j] >= 0 and best[j] > best[j - 1]: out.append((int(back[j]), j)); j = max(int(back[j]) - gap, 0)
        else: j -= 1
    return out[::-1]


# ---------------------------------------------------------------- the model: small trees, answered with numpy only

MODEL = os.path.join(HERE, 'point_finder_model.json')


def trees_answer(m, X):
    """The log odds of a boosted set of trees. m: {base, trees: [[feature, limit, nan goes left, left, right, value] a node, as columns]}; feature -1: a leaf."""
    out = np.full(len(X), float(m['base'])); r = np.arange(len(X))
    for f, th, nl, a, b, v in m['trees']:
        f, th, nl, a, b, v = np.array(f), np.array(th, float), np.array(nl, bool), np.array(a), np.array(b), np.array(v, float); k = np.zeros(len(X), int)
        while (f[k] >= 0).any():
            x = X[r, np.maximum(f[k], 0)]; left = np.where(np.isnan(x), nl[k], x <= th[k]); k = np.where(f[k] < 0, k, np.where(left, a[k], b[k]))
        out += v[k]
    return out


# ---------------------------------------------------------------- what a found point is worth

EVID = ('play', 'play_low', 'serve', 'before', 'after', 'length', 'gap_before', 'gap_after', 'serve_inside', 'known')


def evidence(t, play, serve, seg, T=None):
    """One row of EVID a found point (i, j): the log odds of its moments, of its serve, of the 3 s before and after it, its length, the pauses beside it, the best
    serve INSIDE it (two points in one?), and the share of its time with a picture."""
    out = []; k3 = int(3 / STEP); n = len(t); safe = lambda a: float(np.mean(a)) if len(a) else -3.0
    for q, (i, j) in enumerate(seg):
        p = play[i:j]; w = max(1, int(4 / STEP)); low = min(p[k:k + w].mean() for k in range(0, max(1, len(p) - w + 1))); inside = serve[i + int(4 / STEP):j]
        g0 = (i - seg[q - 1][1]) * STEP if q else 60.0; g1 = (seg[q + 1][0] - j) * STEP if q + 1 < len(seg) else 60.0
        kn = 1.0 if T is None else min(1.0, float(((T >= t[i]) & (T < t[i] + (j - i) * STEP)).sum()) / max(1.0, (j - i) * STEP))
        nn = lambda a: a[np.isfinite(a)]
        out.append([safe(p), float(low), float(np.max(serve[max(0, i - 1):i + 2])), safe(nn(play[max(0, i - k3):i])), safe(nn(play[j:j + k3])), (j - i) * STEP, min(g0, 60), min(g1, 60), float(inside.max()) if len(inside) else -5.0, kn])
    return np.array(out).reshape(-1, len(EVID))


def chance(c, E):
    """A small logistic answer: c {base, w, mean, sd} over EVID."""
    z = (E - np.array(c['mean'])) / np.array(c['sd']); return 1 / (1 + np.exp(-(c['base'] + z @ np.array(c['w']))))


# ---------------------------------------------------------------- what is not play

BREAK = 40.0              # s with no point: a break (change of ends, a drink, a knock-up). Between two points of a game it is 5 to 35 s


def warm_up_end(points, first=1200.0, margin=0.5, least=20.0):
    """The film time at which the match begins. In a knock-up the ball is in play as in a match, but the odds of its "points" (a serve, play, the weakest play) are lower than
    those of the points of the match, and a break ends it. So: of the breaks in the first `first` s, the one before which the points lack the most against the usual point of
    this film (its median after `first`, less `margin`). They must lack `least` in all, else there was no knock-up: 0.0."""
    v = np.array([p['evidence']['serve'] + p['evidence']['play'] + p['evidence']['play_low'] for p in points]); late = np.array([p['serve_t'] >= first for p in points], bool)
    if late.sum() < 10: return 0.0            # too short a film to know what is usual
    c = np.r_[0.0, np.cumsum(v - (np.median(v[late]) - margin))]
    k = min([0] + [k for k in range(1, len(points)) if not late[k] and points[k]['serve_t'] - points[k - 1]['end_t'] >= BREAK], key=lambda k: c[k])
    return float(points[k]['serve_t']) if c[k] <= -least else 0.0


def not_play(points, dark, t0, t1, warm, empty):
    """[{from, to, kind, ...}]: no_camera, warm_up, break. `empty` (a, b) -> the share of the pictures with fewer than two bodies on the court."""
    out = [dict(zip(('from_s', 'to_s', 'kind'), (round(a, 1), round(b, 1), 'no_camera'))) for a, b in dark]
    if warm > t0 + 5: out.append(dict(from_s=round(t0, 1), to_s=round(warm, 1), kind='warm_up'))
    cur = max(t0, warm)
    for p in [*points, dict(serve_t=t1, end_t=t1)]:
        parts = [(cur, p['serve_t'])]
        for a, b in dark: parts = [q for x, y in parts for q in ((x, min(y, a)), (max(x, b), y)) if q[1] > q[0]]
        out += [dict(from_s=round(a, 1), to_s=round(b, 1), kind='break', court_empty=round(empty(a, b), 2)) for a, b in parts if b - a >= BREAK]; cur = max(cur, p['end_t'])
    return sorted(out, key=lambda q: q['from_s'])


# ---------------------------------------------------------------- the reel

LEAD, TAIL = 2.0, 5.0     # s: a clip starts this long before the serve and runs this long after the dead ball
REEL_MIN, REEL_SURE = 12.0, 0.6   # s, and the least confidence that the clip holds one whole rally


def reel(points, length=REEL_MIN, sure=REEL_SURE):
    """The best long rallies, best first. Only points that are `sure` enough: a wrong clip is worse than none. A clip never reaches into the point beside it."""
    out = []
    for k, p in enumerate(points):
        n = p['end_t'] - p['serve_t']
        if n < length or p['confidence_whole'] < sure or p.get('warm_up'): continue
        a, b = p['serve_t'] - LEAD, p['end_t'] + TAIL
        if k: a = max(a, min(points[k - 1]['end_t'] + 0.5, p['serve_t'] - 0.5))
        if k + 1 < len(points): b = min(b, max(points[k + 1]['serve_t'] - 1.0, p['end_t'] + 0.5))
        out.append(dict(serve_t=p['serve_t'], end_t=p['end_t'], length_s=round(n, 1), clip=[round(max(0, a), 2), round(b, 2)], confidence=p['confidence_whole'], score=round(n * p['confidence_whole'], 2)))
    return sorted(out, key=lambda r: -r['score'])


def strange(points, least):
    """Does this film look like what the model knows? `least`: {a name of EVID: the least usual odds}. The usual odds of a serve, and of the ball in play, fall when the model
    does not know what it sees (a wrong court file, bodies that the detector misses, another kind of view). -> the reason in words, or None. A strange film gets no reel list:
    its confidences come from films that the model knows, so they say nothing here."""
    if not points: return 'no point was found'
    v = {k: float(np.median([p['evidence'][k] for p in points])) for k in least}; low = [f'{dict(serve="a serve", play="play")[k]} {v[k]:.2f}, least {least[k]:.2f}' for k in least if v[k] < least[k]]
    return f'the film does not look like the films that the model knows (usual odds of {"; ".join(low)}): no reel from it' if low else None


# ---------------------------------------------------------------- the whole tool

def watch(film, court, model, threads=2, wrap=(), t0=0.0, a=None, b=None, log=lambda *a: None):
    """One read of the film -> what every picture shows: {size, focal, pictures: [[film time, boxes or None]]}. t0: the film time of the first picture of `film`, for a copy
    that begins later. Two small pictures are in memory at a time."""
    import cv2; cv2.setNumThreads(1)
    info = probe(film); k = min(1.0, LOOK_W / max(info['w'], info['h'])); size = (int(info['w'] * k) // 2 * 2, int(info['h'] * k) // 2 * 2); floor = Floor(court, size); eyes = Bodies(model, floor, threads)
    f = float(court['camera']['f']) * size[0] / court['camera'].get('size', [1920])[0]; out, pair = [], []; clock = dict(read=0.0, bodies=0.0)

    def bodies():
        if not pair: return
        z = time.time(); cam = floor.cam(pair[0][0][0]); got = eyes.look([img for _, img in pair], cam) if cam else [None] * len(pair)
        for (row, _), d in zip(pair, got): row[1] = d if d is None else [[round(float(v), 2) for v in q] for q in d]
        pair.clear(); clock['bodies'] += time.time() - z
    z = time.time()
    for t, img in pictures(film, info, threads, wrap, None if a is None else a - t0, None if b is None else b - t0):
        clock['read'] += time.time() - z; out.append([round(t + t0, 3), None]); pair.append((out[-1], img))
        if len(pair) == 2: bodies()
        if len(out) % 500 == 0: log(f'{len(out)} pictures, film time {out[-1][0]:.0f} s')
        z = time.time()
    bodies(); return dict(size=size, focal=f, info=info, pictures=out, seconds={k: round(v, 1) for k, v in clock.items()})


def find(looked, court, sound, model):
    """What the pictures show and the sound says -> the points, what is not play, the reel."""
    floor = Floor(court, tuple(looked['size'])); R = looked['pictures']
    cams = [floor.cam(r[0]) for r in R]; seen = [(r[0], None if r[1] is None or c is None else bodies_on_court(floor, c, r[1])) for r, c in zip(R, cams)]
    T, M = measure(seen); a, b = float(T[0]), float(T[-1]); t, X = moments(T, M, sound_rows(sound) if sound is not None else None, a, b); X = own_scale(X)
    assert model['names'] == names(), 'the model file was made for other measures'
    play, serve, end = trees_answer(model['play'], X), trees_answer(model['serve'], X) + model['shift'], trees_answer(model['end'], X) + model['shift']
    known = np.array([p is not None for _, p in seen]); i = np.searchsorted(T, t).clip(0, len(T) - 1); gone = ~known[i] | (np.abs(T[i] - t) > 3)
    play[gone] = np.nan; seg = segments(play, serve, end, open_=model['open'], w_serve=model['w_serve'], w_end=model['w_end'], bias=model['bias'])
    E = evidence(t, play, serve, seg, T[known]); C = {k: chance(model['chance'][k], E) if len(seg) else [] for k in ('point', 'whole', 'serve', 'end')}; pts = []
    for q, (i, j) in enumerate(seg):
        s, e = float(t[i]), float(t[i] + (j - i) * STEP); c = {k: round(float(C[k][q]), 2) for k in C}
        pts.append(dict(serve_t=round(s, 2), end_t=round(e, 2), length_s=round(e - s, 1), confidence=c['point'], confidence_serve=round(c['serve'] * c['point'], 2), confidence_end=round(c['end'] * c['point'], 2), confidence_whole=c['whole'],
                        evidence={k: round(float(v), 2) for k, v in zip(EVID, E[q])}))
    warm = warm_up_end(pts)
    for p in pts:
        if p['serve_t'] < warm: p['warm_up'] = True
    n = np.array([-1 if p is None else len(p) for _, p in seen]); dark = []
    for k in np.flatnonzero(~known):
        if dark and T[k] - dark[-1][1] < 3: dark[-1][1] = float(T[k])
        else: dark.append([float(T[k]), float(T[k])])
    empty = lambda x, y: float(np.mean(n[(T >= x) & (T < y)] < 2)) if ((T >= x) & (T < y)).any() else 1.0
    match = [p for p in pts if not p.get('warm_up')]
    why = strange(match, model['guard'])
    return dict(points=match, strange_film=why, warm_up_spans=[[p['serve_t'], p['end_t']] for p in pts if p.get('warm_up')], match_from_s=round(warm, 1), not_play=not_play(match, dark, a, b, warm, empty), reel=[] if why else reel(match))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('film'); p.add_argument('court'); p.add_argument('out'); p.add_argument('--detector', default=os.path.join(os.environ.get('HL_HOME') or '.', 'models', 'yolox_s.onnx'))
    p.add_argument('--model', default=MODEL); p.add_argument('--threads', type=int, default=2); p.add_argument('--t0', type=float, default=0.0, help='film time of the first picture of a copy that begins later')
    p.add_argument('--sound', help='the film to take the sound from, when `film` is a copy without it'); p.add_argument('--looked', help='keep what the pictures show in this file, or use it when it is there: then the film is not read')
    p.add_argument('--wrap', default='', help='a command to put before every ffmpeg that reads the pictures (a lock)'); p.add_argument('--from', dest='a', type=float); p.add_argument('--to', dest='b', type=float)
    z = p.parse_args(argv); import court_file; court = court_file.load_court(z.court, need_exact=True); model = json.load(open(z.model)); say = lambda *a: print(*a, file=sys.stderr, flush=True); T = {}; c = time.time()
    if z.looked and os.path.exists(z.looked): looked = json.load(open(z.looked))
    else:
        looked = watch(z.film, court, z.detector, z.threads, z.wrap.split(), z.t0, z.a, z.b, say); T.update(looked['seconds'])
        if z.looked: json.dump(looked, open(z.looked, 'w'))
    T['pictures_all'] = round(time.time() - c, 1); c = time.time(); x = sound_of(z.sound or z.film); T['sound_read'] = round(time.time() - c, 1); c = time.time()
    if x is None: say('no sound: the pictures alone decide')
    r = find(looked, court, x, model); T['points'] = round(time.time() - c, 1)
    me, kids = (resource.getrusage(w).ru_maxrss / (1e9 if sys.platform == 'darwin' else 1e6) for w in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
    r = dict(film=os.path.basename(z.film), pictures=len(looked['pictures']), run_s=T, peak_gb=dict(python=round(me, 2), ffmpeg=round(kids, 2)), **r)
    json.dump(r, open(z.out, 'w'), indent=1); say(f"{len(r['points'])} points from {r['match_from_s']} s, {len(r['reel'])} for the reel{' (' + r['strange_film'] + ')' if r['strange_film'] else ''}; {T}, {r['peak_gb']} GB"); return r


if __name__ == '__main__': main()
