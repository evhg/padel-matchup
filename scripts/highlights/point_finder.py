"""Finds every point of a padel film from one low-rate read of the picture and the sound, with no person.

usage: python point_finder.py film.MOV court.json out.json --detector yolox_s.onnx [--threads 2] [--looked seen.json] [--wrap "lock command"]
       a copy that begins later:  python point_finder.py copy.mp4 court.json out.json --t0 920 [--sound film.MOV] --detector ...      (without --sound: the sound of the copy, which begins at --t0 too)

What it writes (all times are film seconds):
  points     serve_t, end_t (the ball is dead; the players stop about 2 s later), a confidence for the point, its serve, its end and "one whole rally", and the evidence.
             first_serve_t: a first serve that did not count came before it, at that time; serve_t is then the second serve. sure_s: how long it surely is (the reel goes by it).
             serve_end: the half that serves (near, far), and serve_side: from which side, as the server sees it (right, left); each only where the pictures show it surely (score_readers.py).
             joined_s: with --ball, the parts of this rally that looked like a pause, [[from, to]]: the ball was seen in play there (point_finder_rules.one_rally).
             found_s, found_sure_s, times: with --times, for the rallies that were asked: the serve, the dead ball and the length that is sure as they were found first, and what the ball says about both (rally_times.py): start and end say how it is known or
             why it is not, start_sure and end_sure whether it is. What is not sure keeps the time that was found
             camera: "nearest" when the court file has no camera there; cut_off when the film or the camera ends inside it (such a rally is never "whole")
  match_from_s   where the match begins; what lies before it is a warm-up and no point. 0: nothing was cut. start_sure: this is the first game of the match, so a score may count from here; start_why: why that is
             not sure (point_finder_rules.warm_up). For the reel in doubt less is cut, for the score in doubt nothing is sure
  ball       only with --ball: done, limit, asked: each pause that the ball was asked about, whether it is joined, and why; over_limit: the pauses that --ball-limit left out. The file is written before the ball is read
             (done: false, nothing is joined), after each pause (done: false, the joins so far) and at the end: when the tool is stopped in between, the joins that are proved stay
  times      only with --times: done, limit, asked (each rally whose ends were asked, with what was found and what is true) and over_limit. The file is written after each rally
  not_play   warm_up, break (40 s or more without a point: change of ends, a drink) and no_camera
  reel       the best long rallies, best first, with the times of the clip. A rally that is not sure enough is left out: a wrong clip is worse than none
  sound      used, none, or the reason why it was not used. sound_holes_s: how much of it is missing between its first and its last second (damaged packets), when some is.
             sound_from_to_s: the film seconds it covers, when it starts late or ends early; the points without it say sound: "none"
  strange_film   why the numbers of this film cannot be trusted, or null. Such a film gets no reel list
  signs      what that was judged by. null: not measured. misfit: how far the bodies are from where players stand and how high they are, all measures together

How it works
  1. ffmpeg gives the key frames only (about one a second), 1280 px wide. A film with few key frames is decoded whole at one picture a second.
  2. YOLOX-s finds the bodies. Two pictures share one run: each whole and small, and the far half of each large. The camera says where the far half is.
  3. The court file (exact) turns feet into metres. Only bodies on this court count, and none that stands on one spot for minutes. The numbers are only about the game, for two bodies
     in each half: depth from the net (up to 6 m, then "at the back"), gaps, sides, speeds. How many bodies the picture shows, how large they are, and "not in view" are facts of
     the phone's place: no number says them.
     Where the court file has no camera because the phone moved a little, the picture is held against the last good one, and the nearest camera is used, turned as much.
  4. The sound gives clicks (each against its own half second) and level (against its own half minute), scaled against its own film. It is a weak witness, but it parts points.
     A sound that does not fit the pictures (another film, another start) is not used: the pictures alone decide, and a clip must then be surer. Damaged packets are kept as silence of
     the right length, so the sound after them stays in step.
  5. For each half second, windows of those numbers from 9 s before to 9 s after go to three small tree models: in play, a serve now, an end now. Their answers are the mean over SHAKES copies of the boxes,
     each with all its boxes moved a little in one way (`steady`): so a box that lies a pixel higher or lower does not cut a rally in two. That mean adds no play to what the boxes as they are show (`held`).
  6. One exact pass picks the set of points that earns the most. A point pays for each clear serve that it runs over, so a long rally starts at its own serve. Small logistic models say how sure each one is.
     A very short point is taken as a first serve that did not count when the next serve comes soon and all players stand where they stood (`second_serves`): the two are one point.
     Two parts of a rally with a damaged place of the file between them are one (`mend`), and a point that starts at such a first serve is cut at the second (`late_starts`).
     With --ball the ball is asked about each pause that a lob can have made in a long rally (point_finder_rules.to_ask), also about those between parts that `second_serves` took for a first serve that did not count.
     Where it is seen in play all the time, the two parts are one rally (ball_joins.py). No sign alone stops the question: each adds to a doubt. Without --ball no pause is read, and they stay two.
     --ball-limit N: at most N pauses, the one that looks most like a lob first; the others stay two points. Of a 4K film 8 at most, one at a time.
     With --times the ball says when the longest rallies really begin and end (rally_times.py): the serve that counts and not the one before it, and the moment when the ball is dead. --times-limit N: N rallies at most, the best of the reel first.
     The reel then goes by the length that is proved.
  7. The guard (point_finder_rules.strange) looks for a wrong camera (`stance`: do the bodies stand where players stand, and are they as high?), a detector that misses players, and points that are not like
     a match. Each has its own reason.
The rules after the numbers (warm-up, breaks, reel, refusals) are in point_finder_rules.py, and who serves is read by score_readers.py. Both must be beside this file.
The model file (point_finder_model.json) was taught on three films (IMG_7826, 942 to 5200 s, IMG_7788, 600 to 2100 s, and IMG_7679, 1500 to 3000 s), as their own phones saw them and as
virtual phones see them (point_finder_views.py). Its confidences were taught on the answers for each film by trees that did not see that film. What that is worth is in README.md, "The point finder".
Needs: numpy, scipy, OpenCV, onnxruntime, ffmpeg, court_file.py, court_find.py, det.py.
"""
import argparse, contextlib, json, math, os, queue, re, resource, select, shlex, signal, statistics, subprocess, sys, tempfile, threading, time
import numpy as np
import measured, rally_times, score_readers
from point_finder_rules import BREAK, HOLE, LEAD, NEW_SERVE, REEL_MIN, REEL_QUIET, REEL_SURE, SOON, TAIL, misfit, not_play, one_rally, reel, strange, warm_up, wrong_sound      # noqa: F401 (the callers of this file use them from here)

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
        c = court.get('camera') if isinstance(court, dict) else None
        if not isinstance(c, dict) or not all(k in c for k in ('f', 'C', 'ypr')): raise SystemExit('the court file has no camera')
        try: court_file.need(court)
        except court_file.CourtError as e: raise SystemExit(str(e))
        self.doc, self.size, self.cf, self.find = court, size, court_file, court_find; y = float(c['C'][1]); self.flip = y > NET
        if min(abs(y), abs(20 - y)) > 4: raise SystemExit(f'the camera stands {y:.1f} m along the court, not at a back glass')

    def cam(self, t):
        """The camera of film time t, or None where the court file has none (the phone moved)."""
        for a, b, *_ in self.doc.get('no_camera_s') or []:
            if a <= t <= b: return None
        try: c = self.cf.camera_at(self.doc, t)
        except self.cf.NoCamera: return None
        s = self.size[0] / float((c.get('size') or [1920, 1080])[0])
        return self.find.Camera([c['f'] * s, *c['C'], *[math.radians(v) for v in c['ypr']], c.get('k1', 0.0), c.get('k2', 0.0)], tuple(self.size))

    def nearest(self, t):
        """The film time nearest to t that has a camera, or None when no time has one."""
        D = self.doc.get('drift') or []; P = sorted({b.get('piece', 0) for b in D}); no = sorted((float(q[0]), float(q[1])) for q in self.doc.get('no_camera_s') or [])
        good = [(min(b['t0'] for b in D if b.get('piece', 0) == p), max(b['t1'] for b in D if b.get('piece', 0) == p)) for p in P] or [(-1e9, 1e9)]
        for a, b in no: good = [q for x, y in good for q in ((x, min(y, a - .01)), (max(x, b + .01), y)) if q[1] > q[0]]
        return min((min(max(t, x), y) for x, y in good), key=lambda v: abs(v - t), default=None)

    def turned(self, cam, by):
        """The camera after a small turn of the phone: by = (yaw, pitch, roll) in radians."""
        p = cam.p.copy(); p[4:7] += by; return self.find.Camera(p, cam.size)

    def turn(self, cam, still):
        """What small turn of `cam` moves the picture as seen? still: [(u, v, du, dv)], how far the still things at (u, v) moved (pixels) -> ((yaw, pitch, roll) in radians, pixels
        that each place is off after it), the places that do not fit left out one by one; or None when fewer than half of them agree."""
        Q = np.asarray(still, float).reshape(-1, 4); keep = np.arange(len(Q)); X = np.array([cam.C + 10 * self._ray(cam, q[:2]) for q in Q]).reshape(-1, 3); least = max(4, len(Q) / 2)
        while len(keep) >= least:
            by = np.zeros(3)
            for _ in range(4):
                see = lambda v: self.turned(cam, v).project(X[keep]); at = see(by); J = np.array([((see(by + d) - at) / 1e-4).ravel() for d in np.eye(3) * 1e-4]).T
                by = by + np.linalg.lstsq(J, (Q[keep, :2] + Q[keep, 2:] - at).ravel(), rcond=None)[0]
            off = np.hypot(*(self.turned(cam, by).project(X[keep]) - Q[keep, :2] - Q[keep, 2:]).T)
            if off.max() <= 3.0: return by, off
            keep = np.delete(keep, off.argmax())
        return None

    def pixel(self, cam, P):
        P = np.atleast_2d(np.asarray(P, float)).copy()
        if self.flip: P[:, 0], P[:, 1] = 10 - P[:, 0], 20 - P[:, 1]
        return cam.project(P, ok=True)

    def rays(self, cam, uv):
        """The way in which each pixel looks, in the metres of the court file: (n, 3)."""
        n = (np.asarray(uv, float).reshape(-1, 2) - cam.c) / cam.f; m = n
        for _ in range(5): r2 = (m * m).sum(1)[:, None]; m = n / (1 + cam.k1 * r2 + cam.k2 * r2 * r2)
        return m[:, :1] * cam.R[0] + m[:, 1:] * cam.R[1] + cam.R[2]

    def _ray(self, cam, uv): return self.rays(cam, uv)[0]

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

GRACE = 5.0               # s that a lock around a command has to give itself back after SIGTERM. Then SIGKILL


def ended(pid):
    """Has this child ended? It is only looked at: nobody else can get its number before somebody waits for it, so until then a signal to its group reaches the group and nobody else."""
    if hasattr(os, 'waitid'):
        try: return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
        except ChildProcessError: return True
    q = select.kqueue()       # a Mac before Python 3.13
    try: return bool(q.control([select.kevent(pid, select.KQ_FILTER_PROC, select.KQ_EV_ADD | select.KQ_EV_ONESHOT, select.KQ_NOTE_EXIT)], 1, 0))
    except ProcessLookupError: return True
    finally: q.close()


def ask(cmd, what):
    """A short command behind a lock, to its end -> what it wrote. It has a group of its own, as in `read_film` of portrait_search.py: when a signal ends this tool, the whole group gets SIGTERM, then GRACE seconds,
    then SIGKILL. A lock that is killed at once stays behind, and every other job waits for it."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try: out, err = p.communicate()
    except BaseException:
        steps, at = ((signal.SIGTERM, GRACE), (signal.SIGKILL, 0.0)), (0, None)      # `at`: the step, and until when it waits (None: its signal is not sent yet)
        while p.returncode is None:
            try:                                                                     # a second signal in here must not end this: the group would stay, with the lock
                k, end = at
                if end is None:
                    with contextlib.suppress(ProcessLookupError, PermissionError): os.killpg(p.pid, steps[k][0])          # nobody there, or only what has ended
                    at = (k, time.monotonic() + steps[k][1])
                elif time.monotonic() < end and not ended(p.pid): time.sleep(0.02)
                elif k + 1 < len(steps): at = (k + 1, None)
                else: p.wait()                                                       # only after SIGKILL: until then the number of the group is ours
            except BaseException: pass
        p.stdout.close(); p.stderr.close(); raise
    if p.returncode: raise RuntimeError(f'ffprobe failed ({what}, exit {p.returncode}): {err[-600:]}')
    return out


def probe(film, wrap=()):
    one = [*wrap, ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,color_transfer:stream_side_data=rotation:format=duration', '-of', 'json', film]
    two = [*wrap, ffbin('ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time,flags', '-of', 'csv=p=0', '-read_intervals', '%+30', film]
    j = json.loads(ask(one, 'the size and the length of the film') if wrap else subprocess.run(one, capture_output=True, text=True, check=True).stdout)
    s = j['streams'][0]; w, h = s['width'], s['height']
    if any(abs(int(d.get('rotation', 0))) % 180 == 90 for d in s.get('side_data_list', [])): w, h = h, w
    q = ask(two, 'the times of the key pictures') if wrap else subprocess.run(two, capture_output=True, text=True).stdout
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
    cmd = [*wrap, ffbin('ffmpeg'), *measured.ARGS, '-hide_banner', '-loglevel', 'info', '-nostats', '-nostdin', '-threads', str(threads), *(['-thread_type', 'slice', '-skip_frame', 'nokey'] if key else []),
           *(['-ss', f'{a:.3f}'] if a is not None else []), *(['-t', f'{b - (a or 0.0):.3f}'] if b is not None else []), '-i', film, '-map', '0:v:0', '-an',
           '-vf', f'{pre}scale={W}:{H}:flags=area,{tone}format=bgr24,showinfo=checksum=0', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=measured.env()); T = []; tail = []; more = threading.Condition(); clock = measured.Clock()

    def times():
        try:
            for l in p.stderr:
                l = l.decode('utf8', 'replace'); t = clock.time(l)
                with more:
                    if t is not None: T.append(t)
                    else: tail.append(l); del tail[:-8]
                    more.notify()
        finally:      # also when a line breaks this thread: else the reader waits for the next time for ever
            with more: T.append(None); more.notify()
    threading.Thread(target=times, daemon=True).start(); i = 0; n = W * H * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n: break
            with more:
                while len(T) <= i: more.wait(60)
            if T[i] is None: raise RuntimeError('ffmpeg gave a picture without a time')
            yield T[i] + (a or 0.0), np.frombuffer(buf, np.uint8).reshape(H, W, 3); i += 1
    except BaseException:      # nobody wants the rest, or a signal ends the tool: the read ends, and a lock around it is given back
        p.stdout.close(); p.terminate()
        try: p.wait(5)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
        raise
    if p.wait(): raise RuntimeError('ffmpeg failed: ' + ''.join(tail)[-600:])


PIECE, PIECE_ALL = 360.0, 60.0      # s of the film that one read under a lock takes: its key pictures, or all pictures when the key pictures are too far apart. Others wait for the lock, so no read holds it
                                    # longer than two minutes: 480 s of a 4K film took 87 to 92 s on a busy Mac (key pictures, bodies found meanwhile), so 360 s take about 70 s. The second number is a guess
EDGE, CLOSE = 1.0, 0.004            # s: a piece reads so much more at each end, so a picture on the border is in both; two pictures of two pieces that are so close are one, because the time of a picture is rounded
                                    # in each read (1 or 2 ms in all). Two pictures of a film are not so close: 240 pictures a second are 4.2 ms apart


def in_pieces(film, info, threads=2, wrap=(), a=None, b=None):
    """What `pictures` gives, but with a lock (wrap) in several reads, one after the other: between two of them the lock is free. The times and the pictures are the same as in one read.
    The lock stays held while the caller works on the pictures of a piece (finds the bodies): that is meant, because the read goes on meanwhile, and PIECE counts that time."""
    if not wrap: yield from pictures(film, info, threads, wrap, a, b); return
    keys = info['key_gap'] <= KEY_MAX_S; step = PIECE if keys else PIECE_ALL; end = info['seconds'] if b is None else b; c = a or 0.0; first = True; was = -math.inf
    assert keys or PIECE_ALL % 1 == EDGE % 1 == 0, 'all pictures are read at 1 a second, counted from the start of a read: only pieces of whole seconds meet the same pictures as one read'
    while True:
        last = c + step + EDGE >= end; show = pictures(film, info, threads, wrap, a if first else c - EDGE, b if last else c + step + EDGE); now = was          # was: the last picture of the pieces before
        try:
            for t, img in show:
                if (first or t >= c - CLOSE and t >= was + CLOSE) and (last or t < c + step): now = t; yield t, img
        finally: show.close()
        if last: return
        c += step; first = False; was = now


# ---------------------------------------------------------------- a phone that moved a little

GRID = (4, 3)            # places across and down where the move of the picture is measured


def small(img):
    """A picture in grey, 320 px wide: enough to measure how far the still things in it moved."""
    import cv2
    return cv2.cvtColor(cv2.resize(img, (320, int(round(320 * img.shape[0] / img.shape[1]))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)


def still_things(ref, now, width):
    """How far the still things moved from one `small` picture to another, at the places of GRID: [(u, v, du, dv)] in pixels of a picture `width` wide. A place that does not
    find itself back (a wall without edges, a player in front, another scene) gives nothing."""
    import cv2
    H, W = ref.shape; w, h = W // GRID[0], H // GRID[1]; k = width / W; win = cv2.createHanningWindow((w, h), cv2.CV_32F); out = []
    for i in range(GRID[0]):
        for j in range(GRID[1]):
            q = np.s_[j * h:(j + 1) * h, i * w:(i + 1) * w]; (dx, dy), sure = cv2.phaseCorrelate(ref[q], now[q], win)
            if sure >= .15 and abs(dx) < w / 3 and abs(dy) < h / 3: out.append(((i + .5) * w * k, (j + .5) * h * k, dx * k, dy * k))
    return out


def not_alone(pictures, turned):
    """Leaves out a match that stands alone: a phone that slid shows the court picture after picture, but after a fall about one picture in fifty fits the last good one by chance.
    Such a picture loses its bodies (None). -> the `turned` that stay."""
    by = {q[0] for q in turned}; has = [False, *(r[1] is not None for r in pictures), False]; alone = {r[0] for i, r in enumerate(pictures) if r[0] in by and not has[i] and not has[i + 2]}
    for r in pictures:
        if r[0] in alone: r[1:] = [None]
    return [q for q in turned if q[0] not in alone]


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
        """The part of the picture that holds the far half, or None when the camera does not show it."""
        W, H = self.floor.size; q = [(x, y, z) for x in (-.5, 10.5) for y in (self.SPLIT, NET, 20.3) for z in (0, 2.1)]
        uv, ok = self.floor.pixel(cam, q); uv = uv[ok]
        if not len(uv): return None
        (x0, y0), (x1, y1) = uv.min(0), uv.max(0); x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(W, int(x1) + 1), min(H, int(y1) + 1)
        return (x0, y0, x1, y1) if x1 - x0 >= 8 and y1 - y0 >= 8 else None

    def places(self, cams):
        """Where the parts of one or two pictures (a camera each) go on the sheet: [(picture 0 or 1, source box, scale, ox, oy)]."""
        W, H = self.floor.size; r = min(320 / W, 320 / H); top = math.ceil(H * r); room = (640 - top) // 2; out = [(k, (0, 0, W, H), r, 320 * k, 0) for k in range(len(cams))]
        for k, b in enumerate(self.band(c) for c in cams):
            if b: out.append((k, b, min(640 / (b[2] - b[0]), room / (b[3] - b[1]), 2.0), 0, top + room * k))
        return out

    def look(self, imgs, cams):
        """One or two pictures, each with its camera -> the boxes of each, in pixels of the picture."""
        import cv2
        W, H = self.floor.size; sheet = np.full((640, 640, 3), 114, np.uint8); L = self.places(cams); out = [[] for _ in imgs]
        for k, (x0, y0, x1, y1), s, ox, oy in L:
            c = cv2.resize(imgs[k][y0:y1, x0:x1], (max(1, int((x1 - x0) * s)), max(1, int((y1 - y0) * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR); sheet[oy:oy + c.shape[0], ox:ox + c.shape[1]] = c
        d = self.m.raw(sheet); d = d[d[:, 4] >= 0.2]; cx, cy = (d[:, 0] + d[:, 2]) / 2, (d[:, 1] + d[:, 3]) / 2
        for k, (x0, y0, x1, y1), s, ox, oy in L:
            b = d[(cx >= ox) & (cx < ox + (x1 - x0) * s) & (cy >= oy) & (cy < oy + (y1 - y0) * s)].copy()
            b[:, [0, 2]] = (b[:, [0, 2]] - ox) / s + x0; b[:, [1, 3]] = (b[:, [1, 3]] - oy) / s + y0; e = 2      # a body that an inner edge of the band cuts is in the small picture too
            b = b[~(((x0 > 0) & (b[:, 0] < x0 + e)) | ((x1 < W) & (b[:, 2] > x1 - e)) | ((y1 < H) & (b[:, 3] > y1 - e)))]; b[:, [0, 2]] = b[:, [0, 2]].clip(0, W); b[:, [1, 3]] = b[:, [1, 3]].clip(0, H)
            out[k].append(b)
        return [self.det.nms(np.concatenate(b)) if sum(map(len, b)) else np.zeros((0, 5)) for b in out]


WORKER = 'import sys; sys.path[0] = HERE; import point_finder; point_finder.work()'      # what a process of a Team runs
STUCK = 300.0            # s after which a process that is not ready, gives no answer for two pictures, or does not end, counts as lost
CAPS = 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'      # what numpy and its friends ask for their number of threads
MAX_PROCS, MAX_THREADS = 12, 32      # a process takes 0.27 GB


def work():
    """One process of a Team: it says "ready" when its detector is loaded; then pictures and cameras come in, boxes go out, until the pipe closes. It ends when its parent is gone."""
    threading.Thread(target=_with_parent, args=(int(os.environ['POINT_FINDER_PARENT']),), daemon=True).start(); import pickle, cv2
    get, put = sys.stdin.buffer, os.fdopen(os.dup(1), 'wb'); os.dup2(2, 1); cv2.setNumThreads(0)      # what a library prints must not get between the answers. 0: no threads of OpenCV
    court, size, model, threads = pickle.load(get); floor = Floor(court, size); eyes = Bodies(model, floor, threads)
    pickle.dump('ready', put, 5); put.flush()
    while True:
        try: imgs, cams = pickle.load(get)
        except EOFError: return
        pickle.dump((seen_in(eyes, imgs, [floor.find.Camera(p, size) for p in cams]), resource.getrusage(resource.RUSAGE_SELF).ru_maxrss), put, 5); put.flush()


def _with_parent(pid):
    """Ends this process at once, also in the middle of a picture, when the parent is gone (killed: it could not say goodbye)."""
    while os.getppid() == pid: time.sleep(.2)
    os._exit(3)


class Lost(RuntimeError):
    """A process of a Team gave no answer: there is no result."""


class Team:
    """`procs` processes that find bodies, each with its own detector. `give` hands over what one run of the detector needs (the same one or two pictures as in one process) and comes
    back at once, or waits while all are busy; each answer goes to its own rows, so it does not matter who is ready first. A process that dies, fails or hangs, at the start, at a
    picture or at the end, stops the whole run with an error: a short answer is worse than none. A Team is there when every process has loaded its detector."""

    def __init__(self, procs, court, size, model, threads):
        self.size, self.jobs, self.lost, self.peak, self.t = size, queue.Queue(procs), None, [0] * procs, [None] * procs; self.given = self.done = 0; self.lock = threading.Lock(); self.p, self.th, self.up = [], [], 0
        env = dict(os.environ, POINT_FINDER_PARENT=str(os.getpid()), **{k: str(threads) for k in CAPS})
        try:
            for _ in range(procs): self.p.append(subprocess.Popen([sys.executable, '-c', WORKER.replace('HERE', repr(HERE))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env))
            for k in range(procs): self.th.append(threading.Thread(target=self._serve, args=(k, (court, tuple(size), model, threads)), daemon=True)); self.th[-1].start()
            while self.up < procs: self._check(); time.sleep(.02)
        except BaseException: self.stop(); raise

    def _serve(self, k, first):
        import pickle
        p = self.p[k]
        try:
            self.t[k] = time.monotonic(); pickle.dump(first, p.stdin, 5); p.stdin.flush()
            if (word := pickle.load(p.stdout)) != 'ready': raise ValueError(f'it said {word!r:.40}, not that it is ready')
            self.t[k] = None
            with self.lock: self.up += 1
            while (job := self.jobs.get()) is not None:
                rows, imgs, cams = job; self.t[k] = time.monotonic(); pickle.dump((imgs, cams), p.stdin, 5); p.stdin.flush(); got, self.peak[k] = pickle.load(p.stdout); self.t[k] = None
                if len(got) != len(rows): raise ValueError(f'{len(got)} answers for {len(rows)} pictures')
                for row, new in zip(rows, got): row[1:] = new
                with self.lock: self.done += 1
            self.t[k] = time.monotonic(); self._shut(p); code = p.wait(); self.t[k] = None      # also a process that got no picture must end well
            if code: raise ValueError(f'it ended with code {code}')
        except Exception as e:
            if isinstance(e, (EOFError, OSError, pickle.UnpicklingError)):
                try: e = f'it ended with code {p.wait(5)}'
                except subprocess.TimeoutExpired: e = f'{type(e).__name__}: {e}'
            self.lost = self.lost or f'process {k + 1} of {len(self.p)} that finds bodies was lost ({e})'

    def _shut(self, p):
        with contextlib.suppress(OSError): p.stdin.close()

    def _check(self):
        slow = [k for k, t in enumerate(list(self.t)) if t is not None and time.monotonic() - t > STUCK]
        if slow and not self.lost: self.lost = f'process {slow[0] + 1} of {len(self.p)} that finds bodies was lost (no answer for {STUCK:g} s)'
        if self.lost: raise Lost(self.lost + ': nothing is written. Run it again, or with --procs 1')

    def _wait(self, step):
        """Tries step until it works, with an eye on the processes."""
        while True:
            self._check()
            try: return step()
            except queue.Full: pass

    def give(self, rows, imgs, cams): self._wait(lambda: self.jobs.put((rows, imgs, [c.p for c in cams]), timeout=.5)); self.given += 1

    def finish(self):
        """Waits for the last answers. -> the peak memory of the processes together, in GB."""
        for _ in self.p: self._wait(lambda: self.jobs.put(None, timeout=.5))
        while any(h.is_alive() for h in self.th): self._check(); time.sleep(.02)
        self._check()
        if self.done != self.given: raise Lost(f'{self.done} answers for {self.given} jobs: nothing is written')
        return sum(self.peak) / RSS_GB

    def stop(self):
        """No process and no thread stays, whatever they were doing. After `finish` there is nothing left to end."""
        for p in self.p: p.kill()
        for p in self.p: p.wait()
        with contextlib.suppress(queue.Empty):
            while True: self.jobs.get_nowait()
        for _ in self.th: self.jobs.put_nowait(None)
        for h in self.th:
            if h.is_alive(): h.join(5)      # the last one may not have started
        for p in self.p: self._shut(p); p.stdout.close()


RSS_GB = 1e9 if sys.platform == 'darwin' else 1e6      # ru_maxrss counts in bytes on a Mac, in KB on Linux


def peak_of(who):
    """The peak memory in GB of this process, or of the largest child that has ended."""
    return resource.getrusage(who).ru_maxrss / RSS_GB


def in_px(d):
    return [[round(float(v), 2) for v in q] for q in d]


def seen_in(eyes, imgs, cams):
    """One run of the detector -> for each picture its boxes and the colours of the bodies in them. This tool does not use the colours: they are for who reads the file of --looked."""
    return [[in_px(d), score_readers.colours(img, d)] for img, d in zip(imgs, eyes.look(imgs, cams))]


# ---------------------------------------------------------------- what one picture says

TALL, WIDE = 1.75, 0.68  # m: the body height and the box width that a box is held against (measures, not claims)
TAPE, SHARP = 0.90, 0.4  # m: the top of the net; the share of the far boxes that must end within 10 cm of height before that line is taken for the tape
DEEP = 6.0               # m from the net: further back is only "at the back". No camera place tells more: the net hides far feet, the lower edge cuts near ones
SIDE, END = 0.25, 0.4     # m outside the walls where a body is still on this court (the feet are read to about that)
BEHIND, VISIBLE, WIDEST = 23.5, (0.45, 1.35), 0.8      # m: by its width further than this is behind the far glass; the height of a hidden body against what should be in view; the width of a body against its height
STAND = 180.0            # s
MEAS = ('far_front', 'far_back', 'far_gap', 'far_mid', 'far_back_side', 'v_far', 'v_far_max', 'near_front', 'near_back', 'near_gap', 'near_mid', 'near_back_side', 'v_near', 'v_near_max', 'cross', 'front_cross')


def bodies_in(floor, cam, B):
    """The detector's boxes that stand on this court. B: (n, 5) -> (n, 7): x, y, height against a body of TALL there, cut off by the picture's edge (0 or 1), score, width against that body, feet hidden (0 or 1); nan where the box is no body of this court.
    The box of a far body often ends at the tape of the net, because the net hides the feet. The floor behind that line is 17 m to 25 m away, by the height of the phone, and it says
    nothing about the body. Its depth then comes from the width of the box (rough, but the same for every phone). That holds only for a box that can be such a body: by its width it
    stands behind the net and not behind the far glass, and it is as high as the part of a body that the tape leaves in view."""
    W, H = floor.size; B = np.asarray(B, float).reshape(-1, 5); cx, cy = floor.lens(cam); near = 5 * H / 720 * (NET - cy) / cam.f; k = (cam.C[2] - TAPE) / (NET - cy)      # k: how much lower the ray over the tape is, a metre
    x0, y0, x1, y1, s = B.T; u = (x0 + x1) / 2; w = np.maximum(x1 - x0, 1.0); h = y1 - y0; cut = y1 >= H - 3; side = (x0 <= 2) | (x1 >= W - 3)
    with np.errstate(all='ignore'):
        d = floor.rays(cam, np.c_[u, y1]); far = np.where(np.abs(d[:, 1]) > 1e-6, (NET - cam.C[1]) / d[:, 1], -1.0); net_x = cam.C[0] + far * d[:, 0]; net_x = 10 - net_x if floor.flip else net_x      # where the lower edge crosses the plane of the net, as `at_net`
        tape = ~cut & (far > 0) & (np.abs(cam.C[2] + far * d[:, 2] - TAPE) <= near); y = cy + WIDE * cam.f / w; deep = np.clip(y, 11.0, 20.0) - cy; part = h * deep / cam.f / (TALL - cam.C[2] + k * deep)      # the height of the box against what the tape leaves of a body there
        hidden = tape & (10.5 <= y) & (y <= BEHIND) & (VISIBLE[0] <= part) & (part <= VISIBLE[1])
        g = floor.rays(cam, np.c_[u, np.minimum(y1, H - 1.0)]); down = -cam.C[2] / g[:, 2]; gx, gy = cam.C[0] + g[:, 0] * down, cam.C[1] + g[:, 1] * down      # the floor under the lower edge, as `ground`
        if floor.flip: gx, gy = 10 - gx, 20 - gy
        x, y = np.where(hidden, cx + (net_x - cx) * deep / (NET - cy), gx), np.where(hidden, cy + deep, gy); good = (hidden | (g[:, 2] <= -1e-4)) & (-SIDE <= x) & (x <= 10 + SIDE) & (-1.0 <= y) & (y <= 20 + END); x, y = np.where(good, x, 5.0), np.where(good, y, NET)
        q, ok = floor.pixel(cam, np.r_[np.c_[x, np.maximum(y, .3), 0 * x], np.c_[x, np.maximum(y, .3), 0 * x + TALL]]); n = len(B); tall = q[:n, 1] - q[n:, 1]; good &= ok[:n] & ok[n:] & (tall >= 4)
        r = np.where(hidden, 1.0, h / tall); good &= (s >= np.where(y > NET, 0.3, 0.45)) & (cut | (np.where(tape, 0.75, 0.35) <= r) & (r <= np.where(tape, 1.3, 1.5))) & (~tape | hidden | (w <= WIDEST * tall))      # at the tape, but no hidden body: only one that shows its feet, and is not a wide near one
        out = np.c_[x, np.minimum(y, 20.0), r, cut | side, s, w / tall, hidden]
    out[~good] = np.nan; return out


def bodies_on_court(floor, cam, boxes):
    """`bodies_in` as a list of those that are bodies of this court: [(x, y, height, cut off, score, width, feet hidden)]."""
    return [(x, y, r, bool(c), s, w, bool(f)) for x, y, r, c, s, w, f in bodies_in(floor, cam, boxes).tolist() if x == x] if len(boxes) else []


def standers(T, S):
    """Bodies that stay on one spot for minutes: a spectator behind the glass, a poster, a bag. A player never does. -> {(picture, body)}: a body whose place (within 0.35 m to the
    side, 1.2 m in depth at the far end) holds a body in over 70 % of the pictures of STAND s, all of them about as wide."""
    out = set(); known = [i for i, P in enumerate(S) if P is not None]
    if not known: return out
    A = np.array([(T[i], i, j, p[0], p[1], p[5]) for i in known for j, p in enumerate(S[i])], float).reshape(-1, 6); tk = np.array([T[i] for i in known])
    for far in (True, False):
        B = A[(A[:, 4] > NET) == far]; w0 = -STAND
        while len(B) and w0 < tk[-1]:
            a, b = w0, w0 + STAND; w0 += STAND / 2; n = ((tk >= a) & (tk < b)).sum(); C = B[(B[:, 0] >= a) & (B[:, 0] < b)]
            if n < 40 or len(C) < .7 * n: continue
            for x in np.arange(-SIDE, 10 + SIDE + .01, .175):
                D = C[abs(C[:, 3] - x) <= .35]
                if len(D) < .7 * n: continue
                D = D[abs(D[:, 4] - np.median(D[:, 4])) <= (1.2 if far else .35)]
                if len(set(D[:, 1])) >= .7 * n: out |= {(int(i), int(j)) for i, j in D[:, 1:3]}
    return out


def slots(T, S, far):
    """The two bodies of one half, each followed through the film -> places (n, 2, 2), nan where not seen. More than two bodies: the pair that lies best on the way of the two
    before, inside the walls before outside them; the detector's score comes last."""
    X = np.full((len(T), 2, 2), np.nan); last = [None, None]

    def way(p, k): return 3.0 if last[k] is None or t - last[k][0] > 30 else math.hypot(p[0] - last[k][1], (p[1] - last[k][2]) * 0.5)
    for i, (t, P) in enumerate(zip(T, S)):
        if P is None: last = [None, None]; continue
        Q = sorted((p for p in P if (p[1] > NET) == far), key=lambda p: -p[4])
        if len(Q) > 2:
            bad = lambda p, k: min(way(p, k), 3.0) / 3 - p[4] + max(0.0, -p[0], p[0] - 10, p[1] - 19.7) * 2
            Q = list(min(((p, q) for p in Q[:6] for q in Q[:6] if p is not q), key=lambda c: bad(c[0], 0) + bad(c[1], 1)))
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


def movers(seen):
    """seen: [(t, bodies or None)] -> (times, the bodies of each picture or None), without the things that stand still for minutes."""
    T = np.array([q[0] for q in seen], float); S = [q[1] for q in seen]; no = standers(T, S)
    return T, [P if P is None else [p for j, p in enumerate(P) if (i, j) not in no] for i, P in enumerate(S)]


def places(seen, who=None):
    """seen: [(t, bodies or None)] -> (times, {far: (n, 2, 2) metres of the two bodies of that half, nan where not known}), without the things that stand still for minutes.
    who: what `movers` gave, when it is there already."""
    T, S = who or movers(seen); known = np.array([p is not None for p in S], bool)
    return T, {far: fill(T, slots(T, S, far), known, far) for far in (True, False)}


def measure(seen, at=None):
    """seen: [(t, bodies or None)] -> (times, one row of MEAS a picture; nan: not known). Only court metres and seconds, counted from the net, for two bodies in each half:
    never how many are in the picture, how large they are, or whether the picture shows them. at: what `places` gave, when it is there already."""
    T, at = at or places(seen); n = len(T); r = np.arange(n); M = np.full((n, len(MEAS)), np.nan)
    K = {k: i for i, k in enumerate(MEAS)}; back, front = {}, {}; dt = np.r_[np.nan, np.diff(T)]
    with np.errstate(all='ignore'):
        for far, nm in ((True, 'far'), (False, 'near')):
            X = at[far]; x = X[:, :, 0]; way = np.abs(X[:, :, 1] - NET); d = np.minimum(way, DEEP); two = np.isfinite(d).all(1); b = (way[:, 1] > way[:, 0]).astype(int)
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
    """The film's sound, one channel at 16 kHz (the picture is not decoded). A phone's file can hold damaged packets, half a second each time. The decoder drops them, and joined up
    the sound would run early by all that is gone, so each hole (and a late start) is filled with silence: sample k is film second k / SR. A sound without holes is the same, bit for bit."""
    b = subprocess.run([*wrap, ffbin('ffmpeg'), '-v', 'error', '-nostdin', '-i', film, '-map', '0:a:0', '-vn', '-af', 'aresample=async=1:first_pts=0', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(b.stdout, np.float32) if b.returncode == 0 and len(b.stdout) >= SR * 8 * 4 else None


def holes(x):
    """Which 10 ms of the sound are exact silence: a hole in the file that `sound_of` filled. A microphone never gives that."""
    n = len(x) // HOP; return ~np.any(np.reshape(x[:n * HOP], (n, HOP)), axis=1)


def heard_in(x):
    """-> (which 10 ms have sound, the first and the last second with sound, how many seconds are missing between them), or None for a sound track that is silent from end to end."""
    on = ~holes(x); k = np.flatnonzero(on)
    return (on, float(k[0] * HOP / SR), float((k[-1] + 1) * HOP / SR), float((~on[k[0]:k[-1]]).sum() * HOP / SR)) if len(k) else None


def quiet(on, a, b):
    """Is there no sound in more than a fifth of the time from second a to b? on: the 10 ms that have one (`heard_in`); after the end of the sound there is none."""
    i, j = int(a * SR / HOP), int(b * SR / HOP); return float(on[max(i, 0):max(j, 0)].sum()) < .8 * (j - i)


def sound_rows(x):
    """Every 10 ms and band: the clicks (dB over the half second around) and the level (dB over the 30 s around). No level of the whole film is used: a film has loud
    and quiet parts, and other courts. A hole in the sound gets the level of its two edges: nothing is heard there, and its edge is no click."""
    from scipy.signal import butter, sosfilt
    from scipy.ndimage import binary_dilation, median_filter
    C, L = [], []; n = len(x) // HOP; mute = holes(x); mute = binary_dilation(mute, iterations=3) if mute.any() else mute      # the filters ring a little into the edges
    for lo, hi in BANDS:
        sos = butter(4, [lo, hi], 'bandpass', fs=SR, output='sos'); e = np.empty(n, np.float32); zi = np.zeros((sos.shape[0], 2)); k = HOP * 100 * 60
        for a in range(0, n * HOP, k):      # a minute at a time: small memory
            y, zi = sosfilt(sos, x[a:min(a + k, n * HOP)], zi=zi); e[a // HOP:a // HOP + len(y) // HOP] = 10 * np.log10((y.reshape(-1, HOP) ** 2).mean(1) + 1e-12)
        if mute.any() and not mute.all(): i = np.arange(n); near = median_filter(e[~mute], 25); e[mute] = np.interp(i[mute], i[~mute], near)
        s = np.array([e[i:i + 100].mean() for i in range(0, n, 100)]); base = np.interp(np.arange(n), np.arange(len(s)) * 100 + 50, median_filter(s, 31))
        C.append(e - median_filter(e, 51)); L.append(e - base)
    return np.array(C, np.float32), np.array(L, np.float32)


# ---------------------------------------------------------------- one row a moment, for the two questions "is the ball in play?" and "is this a serve?"

STEP = 0.5               # s between two moments
WIN = ((-9, -5), (-5, -2.6), (-2.6, -1.1), (-1.1, 0.05), (0.05, 1.1), (1.1, 2.6), (2.6, 5), (5, 9))
SWIN = ((-6, -3), (-3, -1), (-1, 0), (0, 1), (1, 3), (3, 6))


def moments(T, M, sound, a, b, s0=0.0):
    """-> (times, rows): for every STEP the mean of each measure in the windows around it, and the loud part of the sound in its windows. s0: the film time at which the sound begins."""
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
                        w = s[max(0, int((u - s0 + lo) * 100)):max(0, int((u - s0 + hi) * 100))]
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
AGAIN = 4.0              # s after its start from which the odds of a serve inside a point speak of another serve, not of its own


def segments(play, serve, end, step=STEP, open_=3.0, w_serve=1.0, w_end=1.0, bias=0.0, w_inside=0.0, inside_from=0.0):
    """The best set of points for the three answers of each moment (play, serve, end: log odds; nan: no camera, no point there). A point from i to j earns the play odds of its
    moments, the serve odds of its first one and the end odds of j, and pays for being a point (open_). It pays for each serve that it runs over, too: w_inside for each unit of the odds over inside_from, of every moment from
    AGAIN s after its start (a weak serve costs little, a clear one more than the pause before it would). -> [(i, j)], j the first moment after it. One pass, exact."""
    n = len(play); bad = ~np.isfinite(play); s = np.r_[0, np.cumsum(np.where(bad, 0, play + bias))]; nb = np.r_[0, np.cumsum(bad)]; lo, hi, gap = (int(round(v / step)) for v in (MIN_POINT, MAX_POINT, MIN_GAP))
    first = np.where(np.isfinite(serve), serve, -9) * w_serve - open_; last = np.r_[np.where(np.isfinite(end), end, 0) * w_end, 0.0]
    over = np.r_[0, np.cumsum(np.maximum(0, np.where(np.isfinite(serve), serve, -9) - inside_from) * w_inside)]; own = int(AGAIN / step)
    best = np.zeros(n + 1); back = np.full(n + 1, -1)          # best[k]: the most that points over before k can earn
    for j in range(1, n + 1):
        best[j] = best[j - 1]; i = np.arange(max(0, j - hi), j - lo + 1)
        if not len(i): continue
        v = best[np.maximum(i - gap, 0)] + first[i] + s[j] - s[i] + last[j] - (over[j] - over[np.minimum(i + own, j)]); v[nb[j] - nb[i] > 0] = -np.inf; k = int(v.argmax())
        if v[k] > best[j]: best[j], back[j] = v[k], i[k]
    out, j = [], n
    while j > 0:
        if back[j] >= 0 and best[j] > best[j - 1]: out.append((int(back[j]), j)); j = max(int(back[j]) - gap, 0)
        else: j -= 1
    return out[::-1]


HELD = 2.5               # s: so much dead time at the start or at the end of a clip is seen by everybody


def held(seg, still):
    """The points of the mean over the moved copies (`steady`), held against the points of the boxes as they are (`still`). The mean may cut, and it may move a start or an end a little, but it proves no play. Where it says HELD s
    more of it at a start or at an end, or play in a pause that the boxes as they are show, they win: two parts then stay two, and only the ball can join them (point_finder_rules.one_rally). A part under MIN_POINT s that is left goes."""
    out = []
    for i, j in seg:
        q = [(a, b) for a, b in still if a < j and b > i]
        if q and (q[0][0] - i) * STEP >= HELD: i = q[0][0]
        if q and (j - q[-1][1]) * STEP >= HELD: j = q[-1][1]
        cut = [i, *(x for (_, b), (a, _) in zip(q, q[1:]) for x in (b, a)), j]; out += [(a, b) for a, b in zip(cut[::2], cut[1::2]) if (b - a) * STEP >= MIN_POINT]
    return out


def damaged(T, gap, sound, s0=0.0):
    """Where the file is damaged: [(from, to)] film seconds. A picture is missing (the next one comes later than usual, but not so late that nothing is known), or a hole is in the sound."""
    d = np.diff(T); out = [(float(T[i]), float(T[i + 1])) for i in np.flatnonzero((d > 1.5 * gap) & (d <= max(HOLE, 2.2 * gap)))]
    if sound is not None: e = np.diff(np.r_[0, holes(sound).astype(int), 0]); out += [(s0 + i * HOP / SR, s0 + j * HOP / SR) for i, j in zip(np.flatnonzero(e == 1), np.flatnonzero(e == -1)) if 20 <= j - i <= HOLE * SR / HOP]
    return sorted(out)


def mend(t, seg, serve, broken):
    """A damaged part of a second must not end a rally: around it a hit and a step are missing, and what comes after a hole looks a little like a start. Two found points with such a place
    at the seam are one, when the second comes within SOON s and nothing there looks like a serve (odds under NEW_SERVE, as for the reel)."""
    out = []
    for i, j in seg:
        if out:
            a, b = out[-1]; x, y = t[a] + (b - a) * STEP - 1, t[i] + 1
            if (i - b) * STEP <= SOON and (j - a) * STEP <= MAX_POINT and not np.nanmax(serve[max(0, i - 1):i + 2]) >= NEW_SERVE and any(v >= x and u <= y for u, v in broken): out[-1] = (a, j); continue
        out.append((i, j))
    return out


def sure_ends(play, end, seg, w_end=1.0):
    """For each point the end that needs no benefit of the doubt: `segments` gives play a bonus (`bias`) so that a quiet moment does not cut a rally in two, and so a dead ball that players
    knock on can belong to it. Here the odds count as they are. -> [j], never later than the found end, and 3 s after the start at the earliest."""
    out = []
    for i, j in seg:
        u = np.arange(min(i + int(3 / STEP), j), j + 1); v = np.r_[0, np.cumsum(play[i:j])][u - i] + w_end * np.where(np.isfinite(end[np.minimum(u, len(end) - 1)]), end[np.minimum(u, len(end) - 1)], 0); out.append(int(u[v.argmax()]))
    return out


FAULT, SECOND, SAME, DEEPER = 5.0, 11.0, 1.2, 1.5      # s: a first serve that did not count looks like a point this short at most, and the second serve comes this soon; m: nobody has moved further to the side; m: one of a pair is this much deeper: then we know who is at the back


def stand(T, X, t):
    """How the two of one half stand around the film time t (at a serve): (their x in metres, how far they are from the net), the one at the back first, or None when neither is known.
    One who is not known is nan. Then how much deeper the first one is, and their x from left to right: when both stand about as deep, who is "the one at the back" changes from picture
    to picture, and the middle of those x is a place where nobody stands."""
    q = (T >= t - 1.3) & (T <= t + 0.4)
    if not q.any() and len(T) and np.abs(T - t).min() <= HOLE: q = np.abs(T - t) == np.abs(T - t).min()      # a damaged place of the film: the nearest picture
    x, d = X[q][:, :, 0], np.abs(X[q][:, :, 1] - NET); two = np.isfinite(x).all(1); one = np.isfinite(x)
    if two.any(): x, d = x[two], d[two]; k = np.arange(len(x)); b = d.argmax(1); side = np.median(np.sort(x, 1), 0); x, d = np.median(np.c_[x[k, b], x[k, 1 - b]], 0), np.median(np.c_[d[k, b], d[k, 1 - b]], 0); return x, d, float(d[0] - d[1]), side
    return (x1 := np.array([np.median(x[one]), np.nan]), np.array([np.median(d[one]), np.nan]), 0.0, x1) if one.any() else None


def same_places(T, at, a, b):
    """Do all four stand at time b where they stood at time a? After a fault the server serves again from the same corner, and all wait at the same places. For a new point the server and the
    partner change sides, and so do the jobs of the two receivers. The pair then fills the same two places again, so it is not enough that somebody stands at each place (SAME to the
    side at most): in one half at least the one at the back must be at the same side as before, and the one in front too. That is known when one of the two is clearly deeper both times.
    One half is enough: the depth of the far two is rough, and after a new point both halves have changed. Three of the four must be known both times."""
    far, known, sure = [], 0, False
    for half in (True, False):
        p, q = stand(T, at[half], a), stand(T, at[half], b)
        if p is None or q is None: continue
        (x, d, deep, side), (y, e, deep2, side2) = p, q; n = min(np.isfinite(x).sum(), np.isfinite(y).sum()); known += n
        if n == 2: far += [*np.abs(side - side2)]; sure |= min(deep, deep2) >= DEEPER and np.abs(x - y).max() <= SAME
        else:      # one of them alone: the place of the one who is as deep
            if np.isfinite(y).sum() < np.isfinite(x).sum(): (x, d), (y, e) = (y, e), (x, d)
            far.append(abs(x[0] - y[int(np.nanargmin(np.abs(e - d[0])))]))
    return bool(known >= 3 and sure and max(far) <= SAME)


def second_serves(t, seg, T, at):
    """A point with a first serve that did not count is one point, and it starts at the serve that started play. The answers often hold the fault as a short point of its own, just before.
    All that belongs to one serve lies within SECOND s before it: what is earlier stays a point.
    -> (the points without those, {place in that list: the time of the first serve})"""
    out, first = [], {}
    for i, j in reversed(seg):
        nx = out[-1] if out else None
        if nx and (j - i) * STEP <= FAULT and (nx[0] - i) * STEP <= SECOND and same_places(T, at, t[i], t[nx[0]]): first[len(out) - 1] = float(t[i]); continue
        out.append((i, j))
    return out[::-1], {len(out) - 1 - k: first[k] for k in sorted(first, reverse=True)}


CLEAR, REST = -0.5, 0.0  # log odds: a serve inside a found point that may be its real start is at least this likely, and play before it is no likelier than this


def late_starts(t, seg, first, play, serve, T, at, broken=()):
    """A found point can start at a first serve that did not count and run on through the second one. It is cut there when play had stopped before a likely serve AGAIN to SECOND s after the
    start, and all stand where they stood at the start. Not over a damaged place of the file (`broken`), where play only seems to stop. The strict limits are on purpose: a wrong cut
    takes the start of a rally away. -> (the points, {place: the time of the first serve})"""
    out, first = [], dict(first)
    for q, (i, j) in enumerate(seg):
        u = [u for u in range(i + int(AGAIN / STEP) + 1, min(j - int(MIN_POINT / STEP), i + int(SECOND / STEP) + 1)) if q not in first and serve[u] >= max(CLEAR, max(serve[max(0, u - 3):u + 4])) and min(play[i + 2:u + 1]) <= REST and not any(b >= t[i] and a <= t[u] + 1 for a, b in broken) and same_places(T, at, t[i], t[u])]
        if u: first[q] = float(t[i]); i = max(u, key=lambda u: serve[u])
        out.append((i, j))
    return out, first


# ---------------------------------------------------------------- the model: small trees, answered with numpy only

MODEL = os.path.join(HERE, 'point_finder_model.json')


def trees_answer(m, X):
    """The log odds of a boosted set of trees. m: {base, trees: [[feature, limit, nan goes left, left, right, value] a node, as columns]}; feature -1: a leaf."""
    out = np.full(len(X), float(m['base'])); X = np.asfortranarray(X, dtype=float)      # a column at a time: that is much faster than a row at a time
    def says(tree, k):
        f, limit, lost, a, b, v = (c[k] for c in tree)
        if f < 0: return float(v)
        x = X[:, f]; return np.where(~(x > float(limit)) if lost else x <= float(limit), says(tree, a), says(tree, b))
    for tree in m['trees']: out += says(tree, 0)
    return out


# ---------------------------------------------------------------- what a found point is worth

EVID = ('play', 'play_low', 'serve', 'before', 'after', 'length', 'gap_before', 'gap_after', 'serve_inside', 'known', 'end')


DIP, SECOND_IN = 0.3, (3.5, 16.0)       # log odds of play that a pause between two serves falls under; s after the start of a found point in which its second serve can be


def no_second(t, play, serve, i, j, at):
    """The odds of a serve without those that may be the second serve of the same point: a found point sometimes starts at a first serve that did not count and holds the pause and the
    second serve. Such a point is no two points in one, so that serve must not count against it. A peak may be one when all four stand where they stood at the start and play has dipped before."""
    out = serve.copy(); own = i + int(AGAIN / STEP)
    for u in range(i + int(SECOND_IN[0] / STEP), min(j - 2, i + int(SECOND_IN[1] / STEP))):
        if serve[u] >= max(serve[max(0, u - 3):u + 4]) and min(play[i + 2:u + 1]) <= DIP and same_places(*at, t[i], t[u]): out[max(own, u - 3):u + 4] = -5.0
    return out


def evidence(t, play, serve, seg, T=None, end=None, at=None):
    """One row of EVID a found point (i, j): the log odds of its moments, of its serve, of the 3 s before and after it, its length, the pauses beside it (to the next point, or to the
    end of what is known), the best serve INSIDE it (two points in one?), the share of its time with a picture, and the odds of its end. at: what `places` gave; then a
    possible second serve of the same point is no serve inside it (`no_second`). What is not known counts as 0: even odds."""
    out = []; k3 = int(3 / STEP); n = len(t); mean = lambda a: float(np.mean(a[np.isfinite(a)])) if np.isfinite(a).any() else 0.0; dark = np.r_[-1, np.flatnonzero(~np.isfinite(play)), n]
    for q, (i, j) in enumerate(seg):
        p = play[i:j]; w = max(1, int(4 / STEP)); low = min(p[k:k + w].mean() for k in range(0, max(1, len(p) - w + 1))); inside = (serve if at is None else no_second(t, play, serve, i, j, at))[i + int(AGAIN / STEP):j]; inside = inside[np.isfinite(inside)]
        g0 = i - max(seg[q - 1][1] if q else 0, dark[dark < i].max() + 1); g1 = min(seg[q + 1][0] if q + 1 < len(seg) else n, dark[dark >= j].min()) - j
        kn = 1.0 if T is None else min(1.0, float(((T >= t[i]) & (T < t[i] + (j - i) * STEP)).sum()) / max(1.0, (j - i) * STEP))
        out.append([mean(p), float(low), float(np.nanmax(serve[max(0, i - 1):i + 2])), mean(play[max(0, i - k3):i]), mean(play[j:j + k3]), (j - i) * STEP, min(g0 * STEP, 60), min(g1 * STEP, 60), float(inside.max()) if len(inside) else -5.0, kn,
                    mean(end[j:j + 1]) if end is not None else 0.0])
    return np.array(out, float).reshape(-1, len(EVID))


def chance(c, E):
    """A small logistic answer: c {base, w, mean, sd} over EVID."""
    z = (E - np.array(c['mean'])) / np.array(c['sd']); return 1 / (1 + np.exp(-(c['base'] + z @ np.array(c['w']))))


# ---------------------------------------------------------------- odds that do not hang on two pixels

SHAKES, SHAKE = 48, 2.0      # the odds of each moment are the mean over so many copies of the boxes. In one copy each edge of the boxes lies a little aside, about so many pixels of the small picture. A limit such as the tape of the net moves a
                             # player by 2 to 4 m when the edge of a box moves by 2 px: one picture was then enough to cut a rally in two. The mean goes over such a limit smoothly


def moves(n):
    """How far the four edges of a box (left, top, right, bottom) are moved in each of n copies: [(4 numbers)], normal with a spread of 1, and each move has its opposite, so their mean is 0. A fixed table: a row of numbers that fills
    the space evenly (the powers of the root of x^5 = x + 1), so it needs no generator and is the same on each machine.
    A copy has ONE move, for each box of each picture. With a new one in each picture a player who stands still would seem to walk, and a dead pause would look like play."""
    r = 1.1673039782614187; half = [[round(statistics.NormalDist().inv_cdf((.5 + (k + 1) / r ** (d + 1)) % 1), 3) for d in range(4)] for k in range(n // 2)]
    return [m for q in half for m in (q, [-v for v in q])]


def steady(floor, shown, X, a, b, model):
    """The answers of the three models (play, serve, end), each the mean over the shaken copies. shown: [(film time, camera or None, boxes or None)] of all pictures; X: the rows of the boxes as they are, whose columns of the sound hold for every copy; a, b: as for `moments`."""
    out = np.zeros((3, len(X))); n = len(SWIN) * 6; seen = []; by = SHAKE * np.array(moves(SHAKES))
    for t, c, B in shown:      # all copies of a picture at once
        if c is None or B is None or not len(B): seen.append((t, None if c is None or B is None else np.zeros((0, SHAKES, 7)))); continue
        A = np.repeat(np.asarray(B, float)[:, None], SHAKES, 1); A[:, :, :4] += by; seen.append((t, bodies_in(floor, c, A.reshape(-1, 5)).reshape(len(B), SHAKES, 7)))
    for k in range(SHAKES):
        T, M = measure([(t, None if S is None else [q for q in S[:, k].tolist() if q[0] == q[0]]) for t, S in seen]); Y = moments(T, M, None, a, b)[1]; Y[:, -n:] = X[:, -n:]
        out += [trees_answer(model[m], Y) for m in ('play', 'serve', 'end')]
    return out / SHAKES


# ---------------------------------------------------------------- the whole tool

def watch(film, court, model, threads=2, wrap=(), t0=0.0, a=None, b=None, log=lambda *a: None, procs=1, read_threads=None):
    """One read of the film (with a lock: in pieces, `in_pieces`) -> what every picture shows: {size, focal, pictures: [[film time, boxes, colours] or [film time, None]], turned: [[film time, yaw, pitch, roll]]}. t0: the film time of the
    first picture of `film`, for a copy that begins later. Two small pictures are in memory at a time.
    Where the court file has no camera (the phone moved), the picture is held against the last good one (`still_things`): when the same scene is there, a little turned, its
    bodies are read with the nearest camera, turned as much. That is not good enough for a line call, but places to about a metre are all that this tool needs. A picture that
    does not show that scene, or that fits it alone (`not_alone`), has no bodies: None, a true gap.
    procs: how many processes find bodies (`Team`). There is one read of the film, the pairs of pictures are the same, and so are the answers.
    read_threads: of ffmpeg, when it is not `threads`. With several processes the read is what takes the time."""
    import cv2; cv2.setNumThreads(1)
    info = probe(film, wrap) if wrap else probe(film); k = min(1.0, LOOK_W / max(info['w'], info['h'])); size = (int(info['w'] * k) // 2 * 2, int(info['h'] * k) // 2 * 2); floor = Floor(court, size); team = eyes = None
    f = float(court['camera']['f']) * size[0] / court['camera'].get('size', [1920])[0]; out, pair, turned, early = [], [], [], []; clock = dict(read=0.0, bodies=0.0); good = [None, -1e9]      # good: a picture that has a camera, and its time

    def bodies():
        if not pair: return
        z = time.time(); find_in(*map(list, zip(*pair))); pair.clear(); clock['bodies'] += time.time() - z

    def find_in(rows, imgs, cams):
        if team: return team.give(rows, imgs, cams)
        for row, new in zip(rows, seen_in(eyes, imgs, cams)): row[1:] = new

    def moved(t, grey):
        """The turn at film time t against the nearest camera, when `grey` shows the same scene as the good picture."""
        cam = floor.cam(good[1]) if good[0] is not None else None; still = still_things(good[0], grey, size[0]) if cam else []; r = floor.turn(cam, still) if len(still) >= sum(GRID) else None
        if r is None: return None
        n = floor.nearest(t); by = floor.cam(good[1]).p[4:7] + r[0] - floor.cam(n).p[4:7]; return [round(float(v), 5) for v in by]
    show = in_pieces(film, info, read_threads or threads, wrap, None if a is None else a - t0, None if b is None else b - t0)
    try:
        if procs > 1: team = Team(procs, court, size, model, threads)
        else: eyes = Bodies(model, floor, threads)
        z = time.time()
        for t, img in show:
            clock['read'] += time.time() - z; t += t0; out.append([round(t, 3), None]); cam = floor.cam(t)
            if cam:
                if t - good[1] >= 20 or early:
                    good[:] = [small(img), t]
                    for u, row, e, im in early:      # the film began without a camera: now there is a good picture to hold those against
                        by = moved(u, e)
                        if by: turned.append([row[0], *by]); c = floor.turned(floor.cam(floor.nearest(u)), by); find_in([row], [im], [c])
                    early.clear()
            elif floor.nearest(t) is not None:
                e = small(img)
                if good[0] is None:
                    if len(early) < 60: early.append((t, out[-1], e, img.copy()))
                else:
                    by = moved(t, e)
                    if by: turned.append([out[-1][0], *by]); cam = floor.turned(floor.cam(floor.nearest(t)), by)
            if cam: pair.append((out[-1], img, cam))
            if len(pair) == 2: bodies()
            if len(out) % 500 == 0: log(f'{len(out)} pictures, film time {out[-1][0]:.0f} s')
            z = time.time()
        z = time.time(); bodies(); peak = dict(ffmpeg=round(peak_of(resource.RUSAGE_CHILDREN), 2), workers=round(team.finish(), 2)) if team else None; clock['bodies'] += time.time() - z      # the read has ended, no worker has: so far the largest child is the read
    finally:
        show.close()
        if team: team.stop()
    turned = not_alone(out, turned); return dict(size=size, focal=f, info=info, pictures=out, turned=turned, seconds={k: round(v, 1) for k, v in clock.items()}, **(dict(peak_gb=peak) if team else {}))


def stance(T, S, points):
    """Do the bodies stand where players stand, and are they as high as players are? Facts of the game that hold on every court, measured by the camera of the court file: a wrong camera
    moves some of them. Medians, nan when too few are seen. Over the pictures of the match:
      tall_near, tall_far   the height of the bodies whose feet are seen, against a body of TALL at that place
      tall_front, tall_deep  the far bodies near the net against the near ones; all far ones against the near ones: a wrong tilt and a wrong height that cancel at one depth do not at another
      tall_side    the far bodies at the left less those at the right (the camera lies on its side)
    and in play, when both of a half are seen:
      front_far, front_near  metres from the net to the one in front (with the net between them, one goes up and the other down when the camera moves)
      mid_far, mid_near      where the middle of the pair is, from the left wall
      pairs_far, pairs_near  the pictures that say so"""
    med = lambda v, least=30: float(np.median(v)) if len(v) >= least else float('nan')
    on = np.zeros(len(T), bool)
    for p in points: on |= (T >= p['serve_t'] - 1.5) & (T <= p['end_t'])
    B = np.array([(on[i], q[0], q[1], q[2]) for i, P in enumerate(S) for q in P or [] if not q[3] and not q[6]], float).reshape(-1, 4); far = B[:, 2] > NET; out = {}
    near, deep, front = (med(B[k, 3], 50) for k in (~far, far, far & (B[:, 2] < 14.5))); out.update(tall_near=near, tall_far=deep, tall_front=front / near, tall_deep=deep / near); C = B[far & (B[:, 0] > 0)]
    out['tall_side'] = med(C[C[:, 1] < 4, 3]) - med(C[C[:, 1] > 6, 3])
    for k, half in (('far', True), ('near', False)):
        X = slots(T, S, half); X = X[on & np.isfinite(X).all((1, 2))]; d = np.abs(X[:, :, 1] - NET).min(1); up = d[d < 6.5]; out['front_' + k] = med(up); out['mid_' + k] = med(X[:, :, 0].mean(1)); out['pairs_' + k] = float(len(up))
    return out


def signs(seen, t, X, play, model, points, warm):
    """What tells that the numbers of this film cannot be trusted, for the match part (from `warm` on); nan: not measured. far_seen, near_seen: the share of the two bodies of a half that
    the pictures show; the measures of `stance`; play_on: the share of the time that is in play;
    sound_lag: by how many s the sound must move to fit the play that the pictures alone show, sound_fit: how much better it fits there than where it is."""
    no = standers([u for u, _ in seen], [p for _, p in seen]); at = [(u, None if p is None else [q for j, q in enumerate(p) if (i, j) not in no]) for i, (u, p) in enumerate(seen) if u >= warm]; P = [p for _, p in at if p is not None]; n = len(SWIN) * 6; m = t >= warm; out = {}
    for far, k in ((True, 'far_seen'), (False, 'near_seen')): out[k] = float(np.mean([min(2, sum((q[1] > NET) == far for q in p)) / 2 for p in P])) if P else 0.0
    out.update(stance(np.array([u for u, _ in at], float), [p for _, p in at], points))
    out['play_on'] = sum(p['end_t'] - p['serve_t'] for p in points) / max(1.0, m.sum() * STEP); out['sound_lag'] = out['sound_fit'] = float('nan'); S = X[:, -n:]
    if S.any():
        Y = X.copy(); Y[:, -n:] = 0; g = trees_answer(model['play'], Y); c = S[:, [k for k, w in enumerate(names()[-n:]) if w.startswith('click') and w.endswith(('[-1,0]', '[0,1]', '[1,3]'))]].mean(1); ok = np.isfinite(play) & m; L = int(60 / STEP)
        if ok.sum() > 4 * L:
            g, c = (np.where(ok, v - v[ok].mean(), 0) / (v[ok].std() + 1e-9) for v in (g, c)); fit = np.array([(g[max(0, k):len(g) + min(0, k)] * c[max(0, -k):len(c) - max(0, k)]).sum() for k in range(-L, L + 1)]) / ok.sum(); k = int(fit.argmax()); out['sound_lag'] = float((k - L) * STEP); out['sound_fit'] = float(fit[k] - fit[L])
    return out


BOXES = 200              # so many boxes must be left: with 114 of them (45 min of one film) the line lies 3 to 4 pixels too low, and one pixel is 2 cm there
ONE = (.04, .08, 2.0)    # m of height, m to the side, px of width: boxes this close to each other are one thing that stays there


def tape_line(floor, shown):
    """The height over the net (m) at which the boxes of far bodies end most often, or None when no 10 cm hold SHARP of them (a phone above about 2.2 m sees the feet). shown: [(camera, boxes)].
    Only boxes count that are no whole body on the floor (by their height for the place where their lower edge would be), and no thing that stays in one place: a chair behind the far
    glass that the detector takes for a body in one picture of six gives hundreds of boxes at one height, and that is no tape. A player at the tape never stands so still: the net hides
    the feet over its whole width."""
    Z = []; W, H = floor.size
    for cam, B in shown:
        cy = floor.lens(cam)[1]
        for b in B:
            u = (b[0] + b[2]) / 2; w = max(b[2] - b[0], 1.0)
            if b[4] < .3 or b[3] >= H - 3 or b[0] <= 2 or b[2] >= W - 3 or not 11.5 <= cy + WIDE * cam.f / w <= 24: continue
            n = floor.at_net(cam, (u, b[3])); g = floor.ground(cam, (u, b[3]))
            if n is None or not (-.5 <= n[0] <= 10.5 and .3 <= n[1] <= 1.6) or g is not None and .85 <= (b[3] - b[1]) * (g[1] - cy) / cam.f / TALL <= 1.15: continue
            Z.append((n[1], n[0], w))
    Z = np.array(Z, float).reshape(-1, 3); Z = Z[Z[:, 0].argsort()]; near = np.array([(np.abs(Z[i:j] - q) <= ONE).all(1).sum() for q, i, j in zip(Z, np.searchsorted(Z[:, 0], Z[:, 0] - ONE[0]), np.searchsorted(Z[:, 0], Z[:, 0] + ONE[0], 'right'))])
    few = near < np.inf
    while (one := few & (near >= max(12, .03 * few.sum()))).any(): few &= ~one      # again without those: a thing seen 5000 times must not hide one seen 120 times
    Z = Z[few, 0]
    if len(Z) < BOXES: return None
    lo = np.arange(.3, 1.5, .02); n = np.searchsorted(Z, lo + .1) - np.searchsorted(Z, lo); k = int(n.argmax()); return float(np.median(Z[(Z >= lo[k]) & (Z < lo[k] + .1)])) if n[k] >= SHARP * len(Z) else None


def nothing(why, a=0.0, b=0.0):
    return dict(points=[], strange_film=why, warm_up_spans=[], match_from_s=0.0, start_sure=False, start_why='no_points', not_play=[dict(from_s=round(a, 1), to_s=round(b, 1), kind='no_camera')] if b > a else [], reel=[], sound='not read')


def find(looked, court, sound, model, s0=0.0, ball=None, limit=None, early=None, clock=None, clock_limit=None):
    """What the pictures show and the sound says -> the points, what is not play, the reel. s0: the film time at which the sound begins. ball(a, b): is the ball in play from a to b
    (ball_joins.Ball)? None: nobody asks. It is asked last, for the points of the match of a film that can be trusted, so all but the joined points is as without it.
    limit: about so many pauses at most (one_rally). early(answer): called with the answer without joins before the first ball is read, and with the joins so far after each read: a read takes minutes, and somebody can stop it.
    clock (rally_times.Clock): asks the ball when the rallies begin and end, after the joins, clock_limit of them at most; None: nobody asks."""
    assert model['names'] == names(), 'the model file was made for other measures'
    floor = Floor(court, tuple(looked['size'])); R = sorted({r[0]: r for r in looked['pictures']}.values(), key=lambda r: r[0])
    if len(R) < 20: return nothing(f'{len(R)} pictures were read from the film: too few')
    gap = float(np.median(np.diff([r[0] for r in R])))
    if gap > 2.5: return nothing(f'the pictures are {gap:.1f} s apart: too few to follow the players (one a second is needed)')
    by = {q[0]: q[1:] for q in looked.get('turned') or []}; seen, near, shown = [], [], []
    for r in R:
        c = floor.cam(r[0]); near.append(False)
        if c is None and r[1] is not None:      # no camera there, but the picture shows the court: the nearest camera, turned as the picture says
            n = floor.nearest(r[0]); c = None if n is None else floor.cam(n); near[-1] = c is not None
            if c is not None and r[0] in by: c = floor.turned(c, by[r[0]])
        seen.append((r[0], None if r[1] is None or c is None else bodies_on_court(floor, c, r[1]))); shown.append((r[0], c, r[1]))
    known = np.array([p is not None for _, p in seen]); a, b = float(R[0][0]), float(R[-1][0]); near = np.array(near)
    if known.mean() < .5: return nothing(f'the court file has no camera, or the picture no court, for {100 - 100 * known.mean():.0f} % of the film', a, b)
    if not any(p for _, p in seen): return nothing('no picture shows a body on the court: a wrong court file, or nobody plays')
    who = movers(seen); at = places(seen, who); T, M = measure(seen, at); ears = heard_in(sound) if sound is not None and len(sound) >= SR * 8 else None; lo, hi = (int(ears[1] * SR) if ears[1] > 1 else 0, int(round(ears[2] * SR)) if ears[2] < len(sound) / SR - 1 else len(sound)) if ears else (0, 0)
    rows = sound_rows(sound[lo:hi]) if ears else None; t, X = moments(T, M, rows, a, b, s0 + lo / SR); X = own_scale(X)      # before its first sound and after its last one the film says nothing: that is no quiet time
    heard = 'used' if ears else 'not used: the sound track of the film is silent' if sound is not None and len(sound) >= SR * 8 else 'none'; about = {}
    if ears and ears[3] >= .1: about['sound_holes_s'] = round(ears[3], 1)
    if ears and (s0 + ears[1] > a + 1 or s0 + ears[2] < b - 1): about['sound_from_to_s'] = [round(s0 + v, 1) for v in ears[1:3]]
    K = T[known]; i = np.searchsorted(K, t); far = np.minimum(np.abs(K[np.minimum(i, len(K) - 1)] - t), np.abs(K[np.maximum(i - 1, 0)] - t)); gone = far > HOLE
    def parts_by(play, serve, end):
        odds = np.where(gone, np.nan, [play, serve + model['shift'], end + model['shift']]); return odds, segments(*odds, open_=model['open'], w_serve=model['w_serve'], w_end=model['w_end'], bias=model['bias'], w_inside=model['w_inside'], inside_from=model['inside_from'])
    (play, serve, end), seg = parts_by(*steady(floor, shown, X, a, b, model)); seg = held(seg, parts_by(*(trees_answer(model[k], X) for k in ('play', 'serve', 'end')))[1])
    broken = damaged(T, gap, sound if ears else None, s0); parts = mend(t, seg, serve, broken); seg, first = second_serves(t, parts, *at); dropped = [q for q in parts if q not in seg]; seg, first = late_starts(t, seg, first, play, serve, *at, broken)
    edge = np.r_[True, gone, True]

    def points_of(seg, E, first):
        """The points of these parts, with the evidence E, and the time of a first serve where one is known."""
        sure = sure_ends(play, end, seg, model['w_end']); C = {k: chance(model['chance'][k], E) if len(seg) else [] for k in ('point', 'whole', 'serve', 'end')}; pts = []
        for q, (i, j) in enumerate(seg):
            if E[q][EVID.index('known')] * max(gap, 1.0) < 0.5: continue      # most of it lies where no picture is: the edge of a gap, not a point
            s, e = float(t[i]), float(t[i] + (j - i) * STEP); c = {k: round(float(C[k][q]), 2) for k in C}; cut = [n for n, w in (('start', edge[max(0, i - 1):i + 1].any()), ('end', edge[j + 1:j + 3].any())) if w]
            if cut: c['whole'] = 0.0; c.update({dict(start='serve', end='end')[n]: 0.0 for n in cut})      # the film or the camera ends there: nobody can say that the rally is whole
            pts.append(dict(serve_t=round(s, 2), end_t=round(e, 2), **(dict(first_serve_t=round(first[q], 2)) if q in first else {}), length_s=round(e - s, 1), sure_s=round((sure[q] - i) * STEP, 1), confidence=c['point'], confidence_serve=c['serve'], confidence_end=c['end'], confidence_whole=c['whole'],
                            **(dict(cut_off=cut) if cut else {}), **(dict(camera='nearest') if near[(T >= s) & (T <= e)].any() else {}), **(dict(sound='none') if ears and quiet(ears[0], s - s0, e - s0) else {}), evidence={k: round(float(v), 2) for k, v in zip(EVID, E[q])}))
        for p in pts:      # who serves, where the pictures show it: that tells the match from the knock-up
            f = score_readers.form(who[0], who[1], p['serve_t']); p.update({k: v for k, v in (('serve_end', f['end']), ('serve_side', f['side'])) if v})
        return pts
    pts = points_of(seg, evidence(t, play, serve, seg, K, end, at), first); hid = points_of(dropped, evidence(t, play, serve, parts, K, end, at)[[parts.index(q) for q in dropped]], {}) if ball and dropped else []      # hid: what was taken for a first serve that did not count
    start = warm_up(pts); warm = start['cut']
    for p in pts:
        if p['serve_t'] < warm: p['warm_up'] = True
    n = np.array([-1 if p is None else len(p) for _, p in seen]); dark, spans = [], []
    for k in range(len(t)):
        if gone[k]:
            if dark and t[k] - dark[-1][1] <= STEP: dark[-1][1] = float(t[k])
            else: dark.append([float(t[k]), float(t[k])])
        elif spans and t[k] - spans[-1][1] <= STEP: spans[-1][1] = float(t[k])
        else: spans.append([float(t[k]), float(t[k])])
    if spans and not gone[-1]: spans[-1][1] = b
    empty = lambda x, y: float(np.mean(n[(T >= x) & (T < y)] < 2)) if ((T >= x) & (T < y)).any() else 1.0
    match = [p for p in pts if not p.get('warm_up')]
    sg = {k: None if v != v else round(float(v), 3) for k, v in signs(seen, t, X, play, model, match, warm).items()}; h = tape_line(floor, [(c, B) for _, c, B in shown if c is not None and B is not None]); sg['tape'] = None if h is None else round(h, 2); z = misfit(model['guard'], sg); sg['misfit'] = round(z[1], 2) if z[0] else None; why = wrong_sound(model['guard'], sg)
    if why:      # the pictures alone
        def told(r): r['sound'] = why; r.get('signs', {}).update(sound_lag=sg['sound_lag'], sound_fit=sg['sound_fit']); return r
        return told(find(looked, court, None, model, ball=ball, limit=limit, early=early and (lambda r: early(told(r))), clock=clock, clock_limit=clock_limit))
    why = strange(match, model['guard'], sg)
    def answer(match, **k): return dict(points=match, strange_film=why, warm_up_spans=[[p['serve_t'], p['end_t']] for p in pts if p.get('warm_up')], match_from_s=round(warm, 1), start_sure=start['start_sure'], start_why=start['why'], not_play=not_play(match, dark, a, b, warm, empty), reel=[] if why else reel(match, sure=REEL_QUIET if rows is None else REEL_SURE, spans=spans), sound=heard, **about, signs=sg, **k)
    if not ball and not clock: return answer(match)
    nobody = lambda n: dict(limit=n, asked=[], over_limit=[]); so_far = {k: dict(done=bool(why), **nobody(n)) for k, n, on in (('ball', limit, ball), ('times', clock_limit, clock)) if on}
    if why: return answer(match, **so_far)
    if early: early(answer(match, **so_far))
    if ball:
        match, told = one_rally(match, ball, MAX_POINT, limit, early and (lambda points, about: early(answer(points, **{**so_far, 'ball': dict(done=False, **about)}))), [p for p in hid if p['serve_t'] >= warm]); so_far['ball'] = dict(done=True, **told)
        if clock and early: early(answer(match, **so_far))
    if clock: match, told = rally_times.corrected(match, clock, clock_limit, early and (lambda points, about: early(answer(points, **{**so_far, 'times': dict(done=False, **about)})))); so_far['times'] = dict(done=True, **told)
    return answer(match, **so_far)


def load(path):
    with open(path) as f: return json.load(f)


def save(doc, path, **how):
    """The whole file or the old one: who is stopped here leaves no half of it."""
    new = f'{path}.{os.getpid()}.tmp'
    try:
        with open(new, 'w') as f: json.dump(doc, f, **how)
        os.replace(new, path)
    finally:
        with contextlib.suppress(FileNotFoundError): os.remove(new)


def count(most):
    """A number of processes or threads, for argparse: 1 to `most`."""
    def read(s):
        if not re.fullmatch(r'\d{1,4}', s) or not 1 <= int(s) <= most: raise argparse.ArgumentTypeError(f'a whole number from 1 to {most}, not {s!r}')
        return int(s)
    return read


def main(argv=None):
    """SIGTERM ends the tool as Ctrl-C does: the read of the film and the processes stop first, and no file is written. With --ball the answer without joins is there when the read of the ball has begun, and after each pause the answer with the joins so far."""
    def end(*_): signal.signal(signal.SIGTERM, signal.SIG_IGN); raise SystemExit(128 + signal.SIGTERM)
    if threading.current_thread() is not threading.main_thread(): return run(argv)      # only the main thread may set it
    was = signal.signal(signal.SIGTERM, end)
    try: return run(argv)
    finally: signal.signal(signal.SIGTERM, was)


def run(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('film'); p.add_argument('court'); p.add_argument('out'); p.add_argument('--detector', default=os.path.join(os.environ.get('HL_HOME') or '.', 'models', 'yolox_s.onnx'))
    p.add_argument('--model', default=MODEL); p.add_argument('--threads', type=count(MAX_THREADS), default=2, help='of ffmpeg, and of each process that finds bodies'); p.add_argument('--procs', type=count(MAX_PROCS), default=1, help='processes that find bodies at once; the answer is the same'); p.add_argument('--read-threads', dest='read', type=count(MAX_THREADS), help='of ffmpeg, when it is not --threads')
    p.add_argument('--t0', type=float, default=0.0, help='film time of the first picture of a copy that begins later')
    p.add_argument('--sound', help='the film to take the sound from, when `film` is a copy without it'); p.add_argument('--looked', help='keep what the pictures show in this file, or use it when it is there: then the film is not read')
    p.add_argument('--ball', action='store_true', help='look at the ball in the pauses that a high lob may have made in a long rally, and join the rally there when it was in play all the time (ball_joins.py; some minutes for each such pause; side by side with --times-procs)')
    p.add_argument('--ball-limit', dest='limit', type=count(9999), metavar='N', help='with --ball: look at N pauses at most, the one that looks most like a lob first; of a 4K film never more than 8 (rally_times.BIG_MOST); not given: all, of a 4K film 8')
    p.add_argument('--times', action='store_true', help='let the ball say when the longest rallies begin and end: the serve that counts, and the moment when the ball is dead (rally_times.py; some minutes each)')
    p.add_argument('--times-procs', dest='times_procs', type=count(64), default=1, metavar='N', help='N rallies at once, a core and 1 GB for each; they share the threads for the read. With --ball: as many pauses at once, but one at a time of a 4K film (up to 4.7 GB)')
    p.add_argument('--times-limit', dest='times_limit', type=count(9999), metavar='N', help='with --times: N rallies at most, the most promising first; not given: all that can come into the reel')
    p.add_argument('--wrap', default='', help='a command to put before every ffmpeg and ffprobe that reads the film (a lock); quotes hold as in a shell. The pictures are then read in pieces, so that nobody waits long for the lock'); p.add_argument('--from', dest='a', type=float); p.add_argument('--to', dest='b', type=float)
    z = p.parse_args(argv)
    if z.limit and not z.ball: p.error('--ball-limit needs --ball')
    if z.times_limit and not z.times: p.error('--times-limit needs --times')
    wrap = shlex.split(z.wrap); import court_file; model = load(z.model); s0 = 0.0 if z.sound else z.t0; crew = {}      # the sound of a copy begins where the copy begins
    try: court = court_file.load_court(z.court, need_exact=True)
    except (court_file.CourtError, OSError, ValueError) as e: raise SystemExit(f'the court file cannot be used: {e}')
    say = lambda *a: print(*a, file=sys.stderr, flush=True); T = {}; c = time.time()
    if z.looked and os.path.exists(z.looked): looked = load(z.looked)
    else:
        try: looked = watch(z.film, court, z.detector, z.threads, wrap, z.t0, z.a, z.b, say, **(dict(procs=z.procs) if z.procs > 1 else {}), **(dict(read_threads=z.read) if z.read else {}))
        except Lost as e: raise SystemExit(str(e))
        T.update(looked['seconds']); crew = looked.pop('peak_gb', {})
        if z.looked: save(looked, z.looked)
    T['pictures_all'] = round(time.time() - c, 1); c = time.time(); x = sound_of(z.sound or z.film, wrap); T['sound_read'] = round(time.time() - c, 1); c = time.time()
    if x is None: say('no sound: the pictures alone decide')
    def write(r):
        T['points'] = round(time.time() - c, 1); me, kids = map(peak_of, (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))      # with several processes `crew` says the read and the workers apart
        r = dict(film=os.path.basename(z.film), pictures=len(looked['pictures']), run_s=T, peak_gb=dict(dict(python=round(me, 2), ffmpeg=round(kids, 2)), **crew), **r); save(r, z.out, indent=1); return r
    ball = {}; read = z.read or z.threads; t = [q[0] for q in looked['pictures']]
    job = lambda n: dict(film=os.path.abspath(z.film), court=os.path.abspath(z.court), size=looked['size'], turned=looked.get('turned') or [], wrap=wrap, t0=z.t0, ffmpeg=ffbin('ffmpeg'), threads=max(1, read // n), first=t[0] if t else 0.0, last=t[-1] if t else 0.0)
    if z.ball: n = rally_times.at_once(looked.get('info'), z.times_procs); ball.update(ball=rally_times.Pauses(rally_times.Clock(job(n), n, say)), limit=rally_times.most(looked.get('info'), z.limit), early=write)
    if z.times: ball.update(clock=rally_times.Clock(job(z.times_procs), z.times_procs, say), clock_limit=z.times_limit, early=write)
    r = write(find(looked, court, x, model, s0, **ball)); b = r.get('ball')
    if b:
        for q in b['over_limit']: say(f"the ball from {q['from_s']:.1f} to {q['to_s']:.1f} s: {q['why']}")
        say(f"the ball: asked about {len(b['asked'])} pauses, {sum(q['joined'] for q in b['asked'])} joined, {len(b['over_limit'])} over the limit")
    b = r.get('times')
    if b: say(f"the times: asked about {len(b['asked'])} rallies, both ends sure in {sum(q['start_sure'] and q['end_sure'] for q in b['asked'])}, {len(b['over_limit'])} over the limit")
    say(f"{len(r['points'])} points from {r['match_from_s']} s, {len(r['reel'])} for the reel{' (' + r['strange_film'] + ')' if r['strange_film'] else ''}; {T}, {r['peak_gb']} GB"); return r


if __name__ == '__main__': main()
