"""The film report: what one film can support, measured from its pixels before anything is built on it.

usage: film_report.py --film <video> --out <folder> [--court <court.json>]
       Exit 0: OK, 1: WARN, 2: STOP. Writes report.json, report.md and a few JPEGs into --out.
       Without --court the court finder (court_find.py) runs on frames of the film, and its result is kept in --out.

Why: for eight days the reel was tuned on a calibration that put the foot of the net 50 px too low and a focal
length of a 1x lens on an ultra-wide film. Nobody had measured it. This report runs first on every film and stops
the run when the calibration does not match the picture. Its checks look at the pixels, never at the pipeline's
own confidence numbers or at the court finder's fit:

1. container   duration, size, frame rate (nominal, real, variable), HDR transfer, rotation, audio, truncation.
2. steady      a 480 px frame every 30 s; the shift of the whole picture (edges: roof, glass, lines) against a
               reference: a few neighbouring frames of the largest group of frames that show the same picture. The
               usable time ranges (every run at the match place; a gap of up to 3 samples, a person in front of the
               lens, does not break a run), the time of each jump, the peak-to-peak shift inside each run. A phone
               that fell is STOP for the time after the fall only.
3. background  the median of 27 frames inside the longest steady run, 1920 px wide: the players vanish.
4. calibration the court model through the calibration's camera, against the lines found in the background by
               this file without the camera: the near service line and the centre line (court_find's model-free
               finders, then white ridges along them), the net (in fixed bands of the picture: its band, light or
               dark, over the darker mesh over its foot, a brightness step). Near the model only, as extra checks:
               the far service line, the glass bases (colour edges with the floor inside). Each line: the median
               distance in px (1920 wide) of the found samples to the model line. STOP: any court line > 12 px or
               the mean > 6 px; WARN above half of those. A line not found is "not measured", never a pass: OK
               needs the foot of the net, the near service line and the centre line measured; fewer than two court
               lines, or neither the foot of the net nor the near service line, is STOP.
5. coverage    (not when 4 is STOP) a top-down map of 1 m cells: a standing 1.8 m player fully, partly or not in
               the picture; expected player heights; the blind zones in words.
6. players     the pipeline's person detector (det.py, the YOLOX model on this Mac) on 20 frames: measured heights
               of far and near people against the heights the camera expects.
7. light       far half against near half and against the view behind the far glass; clipped pixels.

A film that cannot be read (no video, no duration, not 16:9 landscape, less than 10 GB free) is STOP, exit 2.
All pixel numbers are for a 1920 px wide picture. Court frame as court_find.py: X 0..10 m across, Y 0 at the near
back glass .. 10 at the net .. 20 at the far glass, Z up. Tests: test_film_report.py (synthetic pictures only).
"""
import argparse, functools, glob, json, math, os, shutil, subprocess, sys, tempfile, time
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_file, court_find as cf
import hdr, measured

FFMPEG, FFPROBE = cf._ffbin('ffmpeg'), cf._ffbin('ffprobe')      # FFBIN, else the Mac's ffmpeg-full, else the PATH (the reel job on Modal)
W1, W_STEADY = 1920, 480
STEADY_EVERY = 30.0          # seconds between steadiness samples
KEEP_FREE_GB = 15.0          # a whole frame (about 8 MB for 4K) is kept for the exact court only while this much of the disk is free
N_BG = 27                    # frames for the background (and the court finder, and the players)
PLAYER_H = 1.80              # metres: the player of the coverage map
SVC_Y, NET_Y, FAR_SVC_Y, FAR_Y = cf.SVC_Y, cf.NET_Y, cf.FAR_SVC_Y, cf.FAR_Y

# check 2: a sample whose picture is this far (px of a 1920 picture) from the steady picture moved
MOVE_PX = 6.0
MIN_SIMILAR = 0.35           # edge correlation with the steady picture under this: another picture (fallen phone)
# check 4 (px of a 1920 picture); WARN above half of each
STOP_KEY_PX = 12.0           # each court line (PRIMARY)
STOP_MEAN_PX = 6.0           # the mean of the measured lines
MISSING_MODEL_PX = 999.0     # the error of a line found in the picture that the calibration puts outside it
NET_GAP = 15                 # px: the net's band lies at least this far above its foot (the bottom cord is closer)
PRIMARY = ('net_foot', 'net_top', 'service_near', 'service_far', 'centre')    # the court lines with a limit each
REQUIRED = ('net_foot', 'service_near', 'centre')                            # all measured, or the verdict is not OK
CORE = ('net_foot', 'net_top', 'service_near', 'centre')                     # found without the camera: the evidence
NET_UP = 0.25                # share of the picture height: the band lies at most this far above the foot
OUR_FILES = ('report.json', 'report.md', 'steady-reference.jpg', 'background.jpg', 'court-find.json', 'court.json',
             'overlay.jpg', 'overlay-net.jpg', 'coverage.png')
OK, WARN, STOP, SKIP = 'OK', 'WARN', 'STOP', 'SKIPPED'
RANK = {OK: 0, SKIP: 0, WARN: 1, STOP: 2}


# ---------------------------------------------------------------------------------------------------------------
# the machine

def read_json(path):
    with open(path) as fh: return json.load(fh)


def write_json(obj, path, **kw):
    with open(path, 'w') as fh: json.dump(obj, fh, default=float, **kw)


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, file=sys.stderr, flush=True)


def memory_free_pct():
    try:
        out = subprocess.run(['memory_pressure'], capture_output=True, text=True, timeout=20).stdout
        for line in out.splitlines():
            if 'free percentage' in line: return int(line.rsplit(':', 1)[1].strip().rstrip('%'))
    except Exception:
        pass
    return None


def wait_for_memory(step):
    """Before a heavy step: wait (up to 2 minutes) while the Mac has less than 15% of its memory free."""
    for _ in range(12):
        f = memory_free_pct()
        if f is None or f >= 15: return f
        log(f'{step}: memory free {f}%, waiting'); time.sleep(10)
    return memory_free_pct()


def disk_free_gb(path):
    return shutil.disk_usage(path).free / 1e9


# ---------------------------------------------------------------------------------------------------------------
# reading the film (ffmpeg makes the picture small; no 4K frame comes into Python)

class Fatal(Exception):
    """The film cannot be read at all: the report is STOP (exit 2) with this reason."""


def probe(film):
    r = subprocess.run([FFPROBE, '-v', 'error', '-show_entries',
                        'format=duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,pix_fmt,color_range,r_frame_rate,'
                        'avg_frame_rate,nb_frames,duration,color_transfer,color_primaries,channels,channel_layout,bit_rate:'
                        'stream_side_data=rotation:stream_tags=rotate', '-of', 'json', film],
                       capture_output=True, text=True)
    if r.returncode: raise Fatal(f'ffprobe cannot read the file: {r.stderr.strip()[:300]}')
    try: return json.loads(r.stdout)
    except ValueError: raise Fatal('ffprobe gave no readable answer')


def video_stream(info):
    return next((s for s in info.get('streams', []) if s.get('codec_type') == 'video'), None)


def rate(s):
    """'num/den' -> frames a second, 0.0 when it is missing or 0/0."""
    try:
        n, d = (float(x) for x in str(s).split('/'))
        return n / d if d else 0.0
    except ValueError:
        return 0.0


def rotation(vs):
    for sd in vs.get('side_data_list') or []:
        if 'rotation' in sd: return int(round(float(sd['rotation'])))
    return int((vs.get('tags') or {}).get('rotate', 0) or 0)


class Film:
    def __init__(self, path):
        self.path = path; self.info = probe(path); vs = video_stream(self.info)
        if vs is None: raise Fatal('the file has no video stream')
        dur = (self.info.get('format') or {}).get('duration') or vs.get('duration')
        try: self.dur = float(dur)
        except (TypeError, ValueError): raise Fatal('the file gives no duration')
        if not math.isfinite(self.dur): raise Fatal(f'the file gives no finite duration ({dur})')
        if not self.dur > 1.0: raise Fatal(f'the film is too short ({self.dur} s)')
        self.rot = rotation(vs)
        try: w, h = int(vs['width']), int(vs['height'])
        except (KeyError, TypeError, ValueError): raise Fatal('the video stream gives no picture size')
        if w <= 0 or h <= 0: raise Fatal(f'the video stream gives a picture size of {w}x{h}')
        self.w, self.h = (h, w) if abs(self.rot) % 180 == 90 else (w, h)       # as ffmpeg shows it (autorotate)
        t = vs.get('color_transfer'); self.trc = t if t in ('arib-std-b67', 'smpte2084') else None
        self.full = vs.get('color_range') == 'pc' or 'yuvj' in str(vs.get('pix_fmt'))      # full range: a kept frame would lose it

    def size_for(self, width):
        return width, int(round(width * self.h / self.w / 2)) * 2

    def vf(self, width):
        W, H = self.size_for(width)
        f = [f'scale={W}:{H}:flags=area']
        # the pipeline's tone curve (hdr.py), without the optional GRADE look
        if self.trc: f.append(f'zscale=tin={self.trc}:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,{hdr._TAIL},format=yuv420p')
        return ','.join(f)

    def frame(self, t, width=W1, keep=None):
        """One frame at t seconds (fast seek, -ss before -i), width px wide, BGR uint8; None if it does not decode.
        keep: a folder; the whole decoded frame, as the film has it, goes there too (court_find.kept_frame; not for a full-range film), and never into Python.
        Fatal for an HDR film when this ffmpeg cannot make the tone curve: no frame of it would decode."""
        if self.trc and not has_zscale():
            raise Fatal(f'the film is HDR ({self.trc}) and {FFMPEG} has no zscale for the tone curve; '
                        'set FFBIN to an ffmpeg that has it (on the Mac: /opt/homebrew/opt/ffmpeg-full/bin)')
        W, H = self.size_for(width)
        cmd = cf._ffwrap() + [FFMPEG, *measured.ARGS, '-v', 'error', '-nostdin', '-threads', '4', '-ss', f'{max(0.0, t):.3f}', '-i', self.path,
               '-map', '0:v:0', '-frames:v', '1', '-vf', self.vf(width), '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
        if self.full: keep = None
        if keep: k = cf.kept_frame(keep, t); cmd += ['-map', '0:v:0', '-frames:v', '1', '-c:v', 'ffvhuff', '-threads', '4', '-f', 'matroska', '-y', k + '.part']
        r = subprocess.run(cmd, capture_output=True, env=measured.env())
        good = r.returncode == 0 and len(r.stdout) >= W * H * 3
        if keep and os.path.isfile(k + '.part'): os.replace(k + '.part', k) if good else os.remove(k + '.part')
        if not good: return None
        return np.frombuffer(r.stdout[:W * H * 3], np.uint8).reshape(H, W, 3).copy()


@functools.lru_cache(maxsize=None)
def has_zscale():
    """Whether FFMPEG has the filter zscale (the tone curve of an HDR film)."""
    return ' zscale ' in subprocess.run([FFMPEG, '-hide_banner', '-filters'], capture_output=True, text=True).stdout


def landscape(film):
    """The court model and court_find work on a 1920x1080 landscape picture."""
    return film.h <= film.w and abs(film.w / film.h - 16 / 9) <= 0.02


def frame_times(film, t0, t1, every=None, n=None):
    if n: return list(np.linspace(t0, t1, n + 2)[1:-1])
    return list(np.arange(t0 + every / 2, t1, every))


# ---------------------------------------------------------------------------------------------------------------
# 1. container

def packet_times(film, t, span=20.0):
    r = subprocess.run([FFPROBE, '-v', 'error', '-select_streams', 'v:0', '-read_intervals', f'{t:.1f}%+{span:.1f}',
                        '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', film], capture_output=True, text=True)
    v = []
    for line in r.stdout.split():
        try: v.append(float(line.strip(',')))
        except ValueError: pass
    return np.sort(np.array(v))


def check_container(film):
    info, vs = film.info, video_stream(film.info)
    fmt = info.get('format') or {}; size = int(fmt.get('size') or 0); dur = film.dur
    avg = rate(vs.get('avg_frame_rate')); nominal = rate(vs.get('r_frame_rate')) or avg
    nb = int(vs.get('nb_frames') or 0)
    # real frame rate: the frame intervals in three windows of 20 s
    dts = []
    for t in (min(60.0, dur * 0.05), dur * 0.5, max(0.0, dur - 90)):
        p = packet_times(film.path, t)
        if len(p) > 10: dts.append(np.diff(p))
    d = np.concatenate(dts) if dts else np.zeros(0)
    vfr = None
    if len(d) and nominal > 0:
        med = float(np.median(d)); off = float(np.mean(np.abs(d - 1 / nominal) > 0.1 / nominal))
        vfr = dict(median_interval_ms=round(med * 1000, 3), min_ms=round(float(d.min()) * 1000, 2),
                   max_ms=round(float(d.max()) * 1000, 2), share_off_nominal=round(off, 4), variable=bool(off > 0.001 or abs(avg - nominal) > 0.01))
    audio = [dict(index=s['index'], codec=s.get('codec_name'), channels=s.get('channels'), layout=s.get('channel_layout'))
             for s in info['streams'] if s.get('codec_type') == 'audio']
    rates = sum(int(s.get('bit_rate') or 0) for s in info['streams'])
    expect = rates * dur / 8 if rates else None
    ratio = round(size / expect, 3) if expect and size else None
    tail = film.frame(max(0.0, dur - 1.5), W_STEADY) is not None
    m = dict(duration_s=round(dur, 2), duration=hms(dur), size_bytes=size, codec=vs.get('codec_name'),
             resolution=f"{vs['width']}x{vs['height']}", rotation_deg=film.rot, shown_as=f'{film.w}x{film.h}',
             fps_nominal=round(nominal, 3), fps_average=round(avg, 3), frames=nb, frame_intervals=vfr,
             hdr_transfer=vs.get('color_transfer'), primaries=vs.get('color_primaries'), audio=audio,
             bitrate_mbps=round(int(fmt.get('bit_rate') or 0) / 1e6, 2), size_vs_stream_bitrates=ratio, last_frame_decodes=tail)
    notes, verdict = [], OK
    worse = lambda v: max(verdict, v, key=RANK.get)
    # the court model and court_find work on a 1920x1080 landscape picture: anything else is not measured here
    portrait = film.h > film.w
    if not landscape(film):
        verdict = STOP; m['not_landscape_16_9'] = True
        notes.append(f"the picture is {film.w}x{film.h} as shown ({'portrait' if portrait else 'not 16:9'}): the court model needs a 16:9 landscape film")
    if not tail: verdict = STOP; notes.append('the last seconds do not decode: the file may be cut short')
    if ratio is not None and ratio < 0.95: verdict = worse(STOP if ratio < 0.8 else WARN); notes.append(f'the file is {ratio:.0%} of the size its bitrate says')
    if nb and avg and abs(nb / avg - dur) > 2.0: verdict = worse(WARN); notes.append('frame count and duration disagree')
    if not audio: verdict = worse(WARN); notes.append('no audio stream')
    if not nominal: verdict = worse(WARN); notes.append('the file gives no frame rate')
    if vfr and vfr['variable']: notes.append(f"variable frame rate: nominal {nominal:.2f}, average {avg:.3f} fps; frame times must come from pts, not from index/fps")
    if film.trc: notes.append(f'HDR ({film.trc}): frames need the tone curve of hdr.py')
    if min(film.w, film.h) < 2160: notes.append('below 4K: no call on the ball from this film (standing order 12)')
    return dict(verdict=verdict, measured=m, notes=notes)


def hms(t):
    t = int(round(t)); return f'{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}'


# ---------------------------------------------------------------------------------------------------------------
# 2. steady camera

def edge_image(g):
    g = cv2.GaussianBlur(g.astype(np.float32), (0, 0), 1.0)
    e = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return e


def compare_to_reference(ref_e, e, win):
    """(dx, dy) of the picture against the reference (phase correlation of the edges), and the edge correlation
    after that shift (0..1: 1 is the same picture)."""
    (dx, dy), _ = cv2.phaseCorrelate(ref_e, e, win)
    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    back = cv2.warpAffine(e, M, e.shape[::-1], borderMode=cv2.BORDER_REPLICATE)
    a, b = ref_e[8:-8, 8:-8].ravel(), back[8:-8, 8:-8].ravel()
    a = a - a.mean(); b = b - b.mean()
    return float(dx), float(dy), float((a @ b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


def steady_segments(times, shifts, sims, move_px=MOVE_PX, min_sim=MIN_SIMILAR, max_gap=3):
    """Samples -> runs of the same camera place. A sample is 'home' when its picture is within move_px of the
    reference and similar to it. Up to max_gap odd samples between two home samples (a person in front of the lens)
    do not break a run: the picture came back to the same place. -> (runs [(i0, i1)], home mask)."""
    home = (np.asarray(shifts) <= move_px) & (np.asarray(sims) >= min_sim)
    runs = []
    for i in np.flatnonzero(home):
        if runs and i - runs[-1][1] - 1 <= max_gap: runs[-1][1] = int(i)
        else: runs.append([int(i), int(i)])
    return [tuple(r) for r in runs], home


def pick_reference(grays, ok, win, move_px=MOVE_PX, n_anchor=25, window=5):
    """The steady picture: the median of a few neighbouring samples around the medoid of the largest group of
    samples that show the same picture. Not the median of all samples: with the camera at two places for half the
    film each, that is a double picture, and each half matches its own ghost. -> (reference gray, info)"""
    scale = W1 / grays[ok[0]].shape[1]
    A = sorted({ok[int(round(k))] for k in np.linspace(0, len(ok) - 1, min(n_anchor, len(ok)))})
    E = {i: edge_image(grays[i]) for i in A}
    n = len(A); sh = np.zeros((n, n)); sm = np.ones((n, n))
    for a in range(n):
        for b in range(a + 1, n):
            dx, dy, s = compare_to_reference(E[A[a]], E[A[b]], win)
            sh[a, b] = sh[b, a] = math.hypot(dx, dy) * scale; sm[a, b] = sm[b, a] = s
    near = sh <= move_px / 2
    off = ~np.eye(n, dtype=bool)
    typ = float(np.median(sm[near & off])) if (near & off).any() else 0.0
    smin = max(0.1, 0.5 * typ)
    close = near & (sm >= smin)
    cnt = close.sum(1)
    m = A[max(range(n), key=lambda a: (int(cnt[a]), float(sm[a][close[a]].mean())))]
    # the samples next to it in time that show the same picture; an odd number of them, so the median is a picture
    pos = ok.index(m); lo = max(0, min(pos - window // 2, len(ok) - window)); em = edge_image(grays[m]); keep = []
    for i in ok[lo:lo + window]:
        if i == m: keep.append(i); continue
        dx, dy, s = compare_to_reference(em, edge_image(grays[i]), win)
        if math.hypot(dx, dy) * scale <= move_px / 2 and s >= smin: keep.append(i)
    if len(keep) % 2 == 0: keep.remove(max((i for i in keep if i != m), key=lambda i: abs(i - m)))
    ref = np.median(np.stack([grays[i] for i in keep]), 0).astype(np.uint8)
    return ref, dict(medoid_sample=int(m), window_samples=[int(i) for i in keep], anchors=n, anchors_with_the_same_picture=int(cnt.max()))


def check_steady(film, out_dir, every=STEADY_EVERY, keep=None):
    """keep: a folder for the whole frames of the samples (Film.frame), which the exact court then does not read from the film again."""
    every = min(every, max(1.0, (film.dur - 1.0) / 5.0))       # a short film still gets five samples
    times = frame_times(film, 0.0, film.dur - 1.0, every=every)
    grays = []
    for k, t in enumerate(times):
        f = film.frame(t, W_STEADY, keep) if keep and disk_free_gb(keep) >= KEEP_FREE_GB else film.frame(t, W_STEADY)
        grays.append(None if f is None else cv2.cvtColor(f, cv2.COLOR_BGR2GRAY))
        if k % 20 == 0: log(f'steady: sample {k + 1}/{len(times)} at {hms(t)}')
    ok = [i for i, g in enumerate(grays) if g is not None]
    if len(ok) < 3: return dict(verdict=STOP, measured=dict(samples=len(times), decoded=len(ok)), notes=['too few frames decode']), None
    win = cv2.createHanningWindow(grays[ok[0]].shape[::-1], cv2.CV_32F)
    ref, ref_info = pick_reference(grays, ok, win)
    ref_e = edge_image(ref)
    scale = W1 / ref.shape[1]
    rows = []
    for i, t in enumerate(times):
        if grays[i] is None: rows.append(dict(t=round(t, 1), shift_px=None, dx=None, dy=None, similar=0.0)); continue
        dx, dy, s = compare_to_reference(ref_e, edge_image(grays[i]), win)
        rows.append(dict(t=round(t, 1), dx=round(dx * scale, 1), dy=round(dy * scale, 1), shift_px=round(math.hypot(dx, dy) * scale, 1), similar=round(s, 3)))
    shifts = [r['shift_px'] if r['shift_px'] is not None else 1e9 for r in rows]
    sims = [r['similar'] for r in rows]
    # the edge correlation of a steady film changes with the light (the sun, the lamps): the limit is a share of
    # its own typical value as well as an absolute floor
    typ = float(np.median([s for s in sims if s > 0])) if any(s > 0 for s in sims) else 0.0
    min_sim = max(0.2, min(MIN_SIMILAR, 0.5 * typ))
    runs, home = steady_segments(times, shifts, sims, MOVE_PX, min_sim)
    if not runs: return dict(verdict=STOP, measured=dict(samples=len(times)), notes=['no steady stretch: the camera never holds one place']), None
    half = every / 2; last = len(times) - 1
    span = lambda r: (0.0 if r[0] == 0 else times[r[0]] - half, film.dur if r[1] == last else times[r[1]] + half)
    i0, i1 = max(runs, key=lambda r: span(r)[1] - span(r)[0])
    t0, t1 = span((i0, i1))
    gap_kind = lambda j0, j1: ('picture changed or blocked (phone moved or fell, or something in front of the lens)'
                               if np.median([r['similar'] for r in rows[j0:j1 + 1]]) < min_sim else 'picture shifted')
    ranges, events, prev = [], [], 0.0
    for k, r in enumerate(runs):
        a, b = span(r)
        if a > prev:
            j0 = 0 if k == 0 else runs[k - 1][1] + 1
            why = 'camera not at its match place' if k == 0 else 'camera away from its match place: ' + gap_kind(j0, r[0] - 1)
            ranges.append(dict(range=[hms(prev), hms(a)], verdict=STOP, why=why))
            events.append(dict(kind='not steady at the start' if k == 0 else gap_kind(j0, r[0] - 1), between=[hms(times[max(0, j0 - 1)]), hms(times[r[0]])],
                               returns_later=True))
        ranges.append(dict(range=[hms(a), hms(b)], verdict=OK, why='steady at the match place'))
        prev = b
    if prev < film.dur:
        j = runs[-1][1] + 1
        ranges.append(dict(range=[hms(prev), hms(film.dur)], verdict=STOP, why='camera moved or fell: the calibration does not apply'))
        events.append(dict(kind=gap_kind(j, last), between=[hms(times[j - 1]), hms(times[j])], returns_later=False))
    # how far the picture moves inside each steady run: peak to peak of the shift (a calibration made at one end
    # of the run is this far off at the other end)
    p2p_all, drift = [], None
    for r in runs:
        R = [rows[i] for i in range(r[0], r[1] + 1) if home[i]]
        if len(R) < 2: continue
        dx = np.array([q['dx'] for q in R]); dy = np.array([q['dy'] for q in R])
        p2p_all.append(dict(range=[hms(span(r)[0]), hms(span(r)[1])], peak_to_peak_px=round(float(math.hypot(np.ptp(dx), np.ptp(dy))), 1),
                            dx_px=[round(float(dx.min()), 1), round(float(dx.max()), 1)], dy_px=[round(float(dy.min()), 1), round(float(dy.max()), 1)]))
        if r == (i0, i1) and len(R) >= 3:
            tt = np.array([q['t'] for q in R]); span_h = (tt[-1] - tt[0]) / 3600 or 1.0
            drift = dict(dx_per_hour=round(float(np.polyfit(tt, dx, 1)[0] * 3600), 2), dy_per_hour=round(float(np.polyfit(tt, dy, 1)[0] * 3600), 2),
                         max_shift_px=round(float(max(q['shift_px'] for q in R)), 1), span_h=round(span_h, 2))
    usable = sum(span(r)[1] - span(r)[0] for r in runs); share = usable / film.dur
    ok_ranges = [x['range'] for x in ranges if x['verdict'] == OK]
    notes = []
    if share < 0.3 or usable < min(600.0, 0.5 * film.dur): verdict = STOP; notes.append('the steady part is too short for a match')
    elif share < 0.999: verdict = WARN; notes.append(f"usable {', '.join(a + ' to ' + b for a, b in ok_ranges)} ({share:.0%} of the film); STOP outside it")
    else: verdict = OK
    for q in p2p_all:
        if q['peak_to_peak_px'] > MOVE_PX:
            verdict = max(verdict, WARN, key=RANK.get)
            notes.append(f"the picture moves {q['peak_to_peak_px']} px peak to peak inside the steady range {q['range'][0]} to {q['range'][1]} (limit {MOVE_PX})")
    cv2.imwrite(os.path.join(out_dir, 'steady-reference.jpg'), ref)
    m = dict(samples=len(times), every_s=round(every, 2), sample_width_px=W_STEADY, move_limit_px=MOVE_PX, similar_limit=round(min_sim, 3),
             typical_similarity=round(typ, 3), reference=ref_info, usable_from=hms(t0), usable_to=hms(t1), usable_s=[round(t0, 1), round(t1, 1)],
             usable_ranges=ok_ranges, usable_share=round(share, 3), ranges=ranges, events=events, peak_to_peak=p2p_all, drift=drift,
             samples_table=rows)
    return dict(verdict=verdict, measured=m, notes=notes), (t0, t1)


# ---------------------------------------------------------------------------------------------------------------
# 3. background

def median_frames(frames):
    """The median picture, in bands of rows (the memory of a stack of 27 float frames is not needed)."""
    H = frames[0].shape[0]; out = np.empty_like(frames[0])
    for y in range(0, H, 120):
        out[y:y + 120] = np.median(np.stack([f[y:y + 120] for f in frames]), 0).astype(np.uint8)
    return out


def court_frames(film, out_dir, every=STEADY_EVERY, keep=None):
    """Checks 2 and 3 up to the median: the frames of the longest steady run, which the court finder gets too.
    -> (the steady check, times or None when the film has no steady run, frames)"""
    steady, rng = check_steady(film, out_dir, every, keep)
    if rng is None: return steady, None, []
    wait_for_memory('background')
    t0, t1 = rng; pad = 0.02 * (t1 - t0)
    times = frame_times(film, t0 + pad, t1 - pad, n=N_BG)
    frames = [f for f in (film.frame(t, W1) for t in times) if f is not None]
    log(f'background: {len(frames)} frames')
    return steady, times, frames


def exact_frames(path, out_dir, keep=None):
    """The frames that this report gives the exact court tool for this film, for the reel job (modal/fastreel.py `court_exact`): the
    tool's usable times change with its frames, so both must give it the same ones. keep: a folder for the
    whole frames of the steady check, for find_court_exact(kept=...). -> (frames, None), or ([], why there is no exact court)"""
    try:
        film = Film(path)
        if not landscape(film): return [], f'the picture is {film.w}x{film.h}, not 16:9 landscape'
        steady, times, frames = court_frames(film, out_dir, keep=keep)
    except Fatal as e: return [], str(e)
    return frames, None if frames else 'no frame of the steady range decodes' if times else '; '.join(steady['notes'])


# ---------------------------------------------------------------------------------------------------------------
# the calibration's camera

def camera_from_court(doc):
    """court.json -> (court_find.Camera, how). The camera when court.json has one; else a camera fitted to the
    pixel fields the pipeline reads (net posts, far corners, player heights) or to its H."""
    c = doc.get('camera')
    if isinstance(c, dict) and all(k in c for k in ('f', 'C', 'ypr')):
        size = tuple(c.get('size') or (1920, 1080)); s = W1 / size[0]
        cam = cf.camera_of(dict(c, f=c['f'] * s, size=(W1, int(round(size[1] * s)))))
        return cam, 'court.json camera'
    pts = []
    if all(k in doc for k in ('POST_L', 'POST_R', 'NET_FOOT_Y', 'FAR_L0', 'FAR_R0', 'FAR_TOP_Y')):
        pts = [((0, NET_Y, 0), (doc['POST_L'], doc['NET_FOOT_Y'])), ((10, NET_Y, 0), (doc['POST_R'], doc['NET_FOOT_Y'])),
               ((0, FAR_Y, 0), (doc['FAR_L0'], doc['FAR_TOP_Y'])), ((10, FAR_Y, 0), (doc['FAR_R0'], doc['FAR_TOP_Y']))]
        how = 'fitted to the pixel fields of court.json (it has no camera)'
    elif 'H' in doc:
        Hm = np.array(doc['H'], float)
        for P in ((0, NET_Y), (10, NET_Y), (0, FAR_Y), (10, FAR_Y), (0, SVC_Y), (10, SVC_Y)):
            q = Hm @ np.array([P[0], P[1], 1.0]); pts.append(((P[0], P[1], 0), tuple(q[:2] / q[2])))
        how = 'fitted to the H of court.json (it has no camera)'
    else:
        return None, 'court.json has neither a camera nor the court fields'
    if doc.get('FAR_H0') and 'FAR_L0' in doc:
        pts.append(((5, FAR_Y, cf.PERSON), ((doc['FAR_L0'] + doc['FAR_R0']) / 2, doc['FAR_TOP_Y'] - doc['FAR_H0'])))
    if doc.get('FAR_H1') and 'POST_L' in doc:
        pts.append(((5, NET_Y, cf.PERSON), ((doc['POST_L'] + doc['POST_R']) / 2, doc['NET_FOOT_Y'] - doc['FAR_H1'])))
    cam, rms = fit_camera_to_points(pts)
    if cam is None: return None, f'{how}: no camera fits those points'
    return cam, f'{how}; point rms {rms:.1f} px'


def fit_camera_to_points(pts, size=(W1, 1080)):
    from scipy.optimize import least_squares
    P = np.array([p for p, _ in pts], float); Q = np.array([q for _, q in pts], float)

    def res(x):
        cam = cf.Camera([*x, 0.0, 0.0], size); return (cam.project(P) - Q).ravel()
    best = None
    for f0 in (700, 1000, 1500, 2000):
        for z0 in (1.5, 2.5):
            x0 = [f0, 5.0, -1.0, z0, 0.0, math.radians(15), ]
            try:
                r = least_squares(res, x0, bounds=([200, -5, -15, 0.1, -0.8, -0.5], [5000, 15, 9.9, 10, 0.8, 1.4]))
            except ValueError:
                continue
            if best is None or r.cost < best.cost: best = r
    if best is None: return None, float('nan')
    cam = cf.Camera([*best.x, 0.0, 0.0], size)
    return cam, float(np.sqrt(np.mean(res(best.x) ** 2)))


def camera_summary(cam):
    return dict(f=round(cam.f, 1), X=round(cam.C[0], 2), Y=round(cam.C[1], 2), Z=round(cam.C[2], 2),
                yaw=round(math.degrees(cam.p[4]), 2), pitch=round(math.degrees(cam.p[5]), 2),
                roll=round(math.degrees(cam.p[6]), 2), k1=round(float(cam.k1), 4),
                hfov_deg=round(2 * math.degrees(math.atan(cam.size[0] / 2 / cam.f)), 1))


def support_notes(sup, width):
    """court_find.camera_support -> lines for the report: the floor's depth per pixel at the service lines and the
    back walls, and the floor that this camera place cannot show."""
    out = []; fr = sup['floor_resolution']
    parts = [f"{k.replace('_', ' ')} {v['depth_m_per_px'] * 100:.1f} cm" if v else f"{k.replace('_', ' ')} not in the picture"
             for k, v in fr.items()]
    out.append(f'Floor depth per pixel at {width} px wide (along the court, at the centre line): ' + '; '.join(parts) + '.')
    h = sup['hidden_floor_share']
    out.append('Floor hidden: ' + '; '.join(f"{k.replace('_', ' ')}: near half {v['near']:.0%}, far half {v['far']:.0%}" for k, v in h.items())
               + ('; the camera stands outside the court, so it sees the court through a wall (glass or fence)' if sup['seen_through_a_wall'] else '') + '.')
    return out


def run_court_finder(frames, out_dir, film=None, kept=None, small=False):
    """The pipeline's court finder on our frames (in film order). Its report and court.json go to out_dir.
    kept: a folder with whole frames of the film (check_steady).
    film: the film's path for the exact camera at the film's own size (court_find.find_court_exact: a steady
    stretch, more features, a drift track). When the exact camera is not sure but the coarse court is, court.json is
    the coarse court ("accuracy": "coarse", a low confidence, an 'exact' note of why), and the calibration check says so (WARN), never silently.
    small: a film no wider than the coarse finder's own pictures (W1). The coarse court has all that such a film shows, and an exact one is only tried: when
    that fails, the answer is the coarse finder's own, a sure court as it gives it, and 'exact_not_sure' says why there is no exact one. (Not for a
    court that only the second look found, 'floor_followed': the coarse finder's first look was not sure of it.)"""
    if film is not None:
        rep = cf.find_court_exact(film, list(frames), os.path.join(out_dir, 'court-exact-work'), log=lambda m: log(m), kept=kept)
    else:
        rep = cf.find_court(list(frames))
    whole = rep.pop('_whole', {}) or {}
    if small and rep.get('reason') == 'exact_failed' and rep.get('coarse_court') and not rep.get('floor_followed'):
        court = rep.pop('coarse_court'); why = (rep.pop('exact', None) or {}).get('why')
        rep.update(status='ok', reason=None, detail='', confidence=whole.get('confidence', court['confidence']), court=court, exact_not_sure=why or ['unknown'])
    write_json(rep, os.path.join(out_dir, 'court-find.json'), indent=1)
    cam = whole.get('camera')
    if rep.get('status') == 'ok':
        write_json(rep['court'], os.path.join(out_dir, 'court.json'))
    elif rep.get('reason') == 'exact_failed' and rep.get('coarse_court'):
        doc = court_file.coarse(rep['coarse_court'], (rep.get('exact') or {}).get('why') or ['unknown'])
        write_json(doc, os.path.join(out_dir, 'court.json'))
    return rep, cam


def stated_error(court):
    """The two errors that an exact court.json holds, which are not the same thing -> ((bound, measured) or None, notes, is the bound
    over what `exact` allows). The bound is what a line call must use; the measured agreement never is."""
    P = court.get('pieces') or []; most = lambda k: max((p[k] for p in P if p.get(k) is not None), default=None)
    px = court.get('accuracy_px')
    if court_file.accuracy(court) != court_file.EXACT or (px is None and not P): return None, [], False
    lines = {k: max((p.get('err_lines') or {}).get(k, 0.0) for p in P) for k in sorted({k for p in P for k in p.get('err_lines') or {}})}; share = most('err_share')
    bound = dict(err_px=px, err_cm=court.get('accuracy_cm'), at=court.get('accuracy_at'), lines_cm=lines or None, share_of_limit=share,
                 pieces=[{k: p.get(k) for k in ('t0', 't1', 'err_px', 'err_cm', 'err_at')} for p in P] or None,
                 meaning='how far off a court line can be, a small slide of the phone that nobody saw included; a line call uses this')
    measured = dict(rms_px=most('rms_px'), near_px=most('near_px'), meaning='how well the tracked points of the film and the near lines agree with the camera; it does not say how far off a line can be')
    notes = ['exact camera, the bound (a line call uses this): ' + (f"a court line can be up to {px:.1f} px (4K) off" if px is not None else 'not stated in px')
             + ('; across the line, on the floor: ' + ', '.join(f"{k.replace('_', ' ')} {v:.1f} cm" for k, v in lines.items()) if lines else '; the file does not say it in cm')]
    if measured['rms_px'] is not None or measured['near_px'] is not None:
        notes.append('exact camera, the measured agreement (not for a line call): the tracked points lie ' + ' and '.join(f'{v:.2f} px (4K) {w}' for v, w in (
            (measured['rms_px'], 'off the camera over the whole picture'), (measured['near_px'], 'off it at the near lines')) if v is not None) + '. A slide of the phone can hide behind it')
    over = share is not None and share > 1
    if over: notes.append(f'exact camera: the bound is {share:.2f} times what exact allows ({cf.EX_LINE_CM} cm, or {cf.EX_LINE_PX} px where the paint is thinner)')
    return (bound, measured), notes, over


def exact_verdict(finder=None, doc=None):
    """The exact camera's own numbers (court_find.find_court_exact) -> (verdict, notes, summary). A court.json
    without them (an old finder, a hand calibration) gives OK and no notes: nothing to check here. STOP: a held-in
    error, a bootstrap spread or a stated error over court_find's limits (the court would claim more than it has). WARN: the exact
    camera not sure (the coarse court is checked instead), or no drift track."""
    ex = (finder or {}).get('exact'); court = doc if doc is not None else ((finder or {}).get('court') or {})
    if not ex and 'camera_4k' not in court and 'exact' not in court:
        if court_file.accuracy(court) != court_file.COARSE: return OK, [], None
        why = (finder or {}).get('exact_not_sure')
        return OK, [f"the court is coarse (the exact camera {'is not sure: ' + '; '.join(why) if why else 'did not run'}): no ball height, speed or line call may stand on it"], dict(status='not_run', **({'why': why} if why else {}))
    notes, verdict = [], OK
    worse = lambda v: max(verdict, v, key=RANK.get)
    ce = court.get('exact') or {}
    if (ex and ex.get('status') != 'ok') or ce.get('status') == 'failed':
        why = (ex or {}).get('why') or ce.get('why') or ['unknown']
        verdict = worse(WARN)
        notes.append('the exact camera is not sure (' + '; '.join(why if isinstance(why, list) else [str(why)]) + '): the coarse court is checked instead')
        return verdict, notes, dict(status='failed', why=why)
    summ = dict(status='ok', used=ce.get('used'), not_used=ce.get('not_used')); size = (court.get('camera_4k') or {}).get('size') or [3840, 2160]
    if ce.get('not_used'):
        notes.append('exact camera: court parts not used: ' + '; '.join(f'{k} ({v})' for k, v in sorted(ce['not_used'].items())))
    if isinstance(ce.get('split_check'), str):       # absent in older files; a dict when the check ran
        summ['split_check'] = ce['split_check']; notes.append(f"exact camera: split check {ce['split_check']}, so the near and the far lines did not check each other")
    rms = ce.get('rms_px')
    if rms is not None:
        rms = round(rms * 3840 / size[0], 3)         # the limits are of a 3840 px wide picture
        summ['held_in_rms_px_4k'] = rms
        if rms > cf.EX_MAX_RMS: verdict = STOP; notes.append(f'exact camera: held-in error {rms} px (limit {cf.EX_MAX_RMS})')
    unc = court.get('uncertainty')
    if not unc:
        verdict = worse(WARN); notes.append('exact camera: no bootstrap spread in court.json')
    else:
        sd = dict(Z_m=unc['Z_m']['sd'], f_share=unc['f_px']['sd'] / unc['f_px']['val'], pitch_deg=unc['pitch_deg']['sd'])
        summ['spread'] = {k: round(float(v), 5) for k, v in sd.items()}
        for k, lim in (('Z_m', cf.EX_SD['Z']), ('f_share', cf.EX_SD['f']), ('pitch_deg', cf.EX_SD['pitch'])):
            if sd[k] > lim: verdict = STOP; notes.append(f'exact camera: bootstrap spread of {k} {sd[k]:.4g} (limit {lim})')
        for k, lim, what in (('lines_px', cf.EX_FLOOR_SD, 'the painted lines'), ('floor_px', cf.EX_COARSE_PX, 'the floor')):
            v = (unc.get(k) or {}).get('sd_max')     # absent in files before the review of 23 December 2026
            if v is None: continue
            v = v * 3840 / size[0]; summ['spread'][k] = round(v, 2)
            if v > lim: verdict = STOP; notes.append(f'exact camera: the spread of {what} {v:.1f} px at 4K (limit {lim})')
    b, n, over = stated_error(court)
    if b: summ['bound'], summ['measured'] = b; notes += n
    if over: verdict = STOP
    if not court.get('drift'):
        verdict = worse(WARN); notes.append('exact camera: no drift track, so one camera stands for the whole film')
    else:
        summ['drift_blocks'] = len(court['drift']); summ['usable_s'] = court.get('usable_s')
        if court.get('no_camera_s'):
            summ['no_camera_s'] = court['no_camera_s']
            notes.append('no camera at ' + '; '.join(f'{x:.0f} to {y:.0f} s ({w})' for x, y, w in court['no_camera_s']))
    return verdict, notes, summ


# ---------------------------------------------------------------------------------------------------------------
# 4. the real lines in the background, found from its pixels

def white_ridge(bg):
    """How much each pixel looks like painted white: a white top-hat of the brightness, where the colour is pale."""
    return cf.white_map(bg)


def model_polyline(cam, P, size, margin=0):
    Q, ok = cam.project(P, ok=True)
    W, H = size
    ok &= (Q[:, 0] >= -margin) & (Q[:, 0] < W + margin) & (Q[:, 1] >= -margin) & (Q[:, 1] < H + margin)
    return Q[ok]


def _interp_along(Q, along):
    """Model polyline -> function of the running coordinate (x for a flat line, y for a steep one)."""
    a, b = (0, 1) if along == 'x' else (1, 0)
    o = np.argsort(Q[:, a]); xs, ys = Q[o, a], Q[o, b]
    return xs, ys


def robust_curve(s, v, order=1, tol=2.5, weights=None, iters=400, seed=0):
    """RANSAC of v = poly(s) of the given order on the samples: -> (coefficients, inlier mask) or (None, mask)."""
    s = np.asarray(s, float); v = np.asarray(v, float); n = len(s)
    if n < max(8, order + 3): return None, np.zeros(n, bool)
    w = np.ones(n) if weights is None else np.asarray(weights, float)
    rng = np.random.default_rng(seed); best, best_score = None, -1.0
    k = order + 1
    for _ in range(iters):
        idx = rng.choice(n, k, replace=False)
        if np.ptp(s[idx]) < 1e-6: continue
        c = np.polyfit(s[idx], v[idx], order)
        inl = np.abs(np.polyval(c, s) - v) < tol
        sc = float(w[inl].sum())
        if sc > best_score: best_score, best = sc, inl
    if best is None or best.sum() < k + 2: return None, np.zeros(n, bool)
    inl = best
    for _ in range(3):
        c = np.polyfit(s[inl], v[inl], order); inl = np.abs(np.polyval(c, s) - v) < tol
        if inl.sum() < k + 2: return None, inl
    return c, inl


def ridge_samples(w, Q, along, band, rng_s=None, step=3, exclude=None):
    """Along the model line Q, at every `step` px of the running coordinate, the strongest white ridge within
    `band` px across it: (s, v, strength). exclude(s) -> (lo, hi) of v to leave out (another line, the band)."""
    xs, ys = _interp_along(Q, along)
    H, W = w.shape
    lim_s = (W if along == 'x' else H); lim_v = (H if along == 'x' else W)
    lo_s, hi_s = max(0, int(xs.min())), min(lim_s - 1, int(xs.max()))
    if rng_s is not None: lo_s, hi_s = max(lo_s, int(rng_s[0])), min(hi_s, int(rng_s[1]))
    out = []
    for s in range(lo_s, hi_s + 1, step):
        c = float(np.interp(s, xs, ys))
        a, b = int(max(0, c - band)), int(min(lim_v - 1, c + band))
        if b - a < 6: continue
        col = (w[a:b + 1, s] if along == 'x' else w[s, a:b + 1]).astype(np.float32).copy()
        if exclude is not None:
            e = exclude(s)
            if e is not None:
                lo, hi = int(e[0]) - a, int(e[1]) - a; col[max(0, lo):max(0, hi + 1)] = 0
        i = int(col.argmax()); pk = float(col[i])
        if pk <= 0: continue
        j0, j1 = max(0, i - 4), min(len(col), i + 5); seg = col[j0:j1]; m = seg >= 0.5 * pk
        idx = np.arange(j0, j1, dtype=float)
        out.append((s, a + float(idx[m] @ seg[m] / seg[m].sum()), pk))
    return np.array(out, float).reshape(-1, 3)


def band_maps(gray, kh=21, blur=15):
    """Thin flat stripes of the picture, of both polarities: (bright stripes, dark stripes). A vertical opening
    (closing) removes stripes thinner than kh px; a flat blur keeps what runs along x (a net band, white or black,
    with or without printing) and weakens the text, the posts and the mesh."""
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, kh))
    bright = gray - cv2.morphologyEx(gray, cv2.MORPH_OPEN, k)
    dark = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, k) - gray
    return cv2.blur(bright, (blur, 1)), cv2.blur(dark, (blur, 1))


def texture_map(gray):
    """Fine texture: the mean absolute high-pass in a small window. The net's mesh has much, the floor little."""
    hp = np.abs(gray - cv2.GaussianBlur(gray, (0, 0), 1.5))
    return cv2.blur(hp, (9, 3))


def _peaks(sc, ys, n=4, rel=0.2, sep=5):
    """Up to n local maxima of a column score, at least rel of its maximum and sep px apart: [(v, strength)]."""
    if not len(sc) or sc.max() <= 0: return []
    o = np.argsort(-sc); out = []
    for i in o:
        if sc[i] < rel * sc[o[0]] or len(out) >= n: break
        if 0 < i < len(sc) - 1 and (sc[i] < sc[i - 1] or sc[i] < sc[i + 1]): continue
        if all(abs(ys[i] - v) >= sep for v, _ in out): out.append((float(ys[i]), float(sc[i])))
    return out


def foot_samples(gray, tex, lo_fn, hi_fn, rng_s, k=8, step=3, n_peaks=4):
    """Candidates for the foot of the net in each column between lo_fn(s) and hi_fn(s): where the mesh ends and the
    floor starts. Above it the picture is darker (the mesh), below it brighter (the floor): a brightness step up,
    with a bonus when the fine texture drops too (the mesh is often too fine to keep it in a median picture, so the
    texture does not decide). -> (s, v, strength), up to 4 per column."""
    H, W = gray.shape; out = []
    cols = range(max(0, int(rng_s[0])), min(W - 1, int(rng_s[1])) + 1, step)
    cand = []
    for s in cols:
        a, b = int(max(k + 7, lo_fn(s))), int(min(H - k - 8, hi_fn(s)))
        if b - a < 4: continue
        ys = np.arange(a, b + 1)
        cs = np.concatenate([[0.0], np.cumsum(gray[:, s])])
        bstep = (cs[ys + 2 + k] - cs[ys + 2]) / k - (cs[ys - 1] - cs[ys - 1 - k]) / k
        # the mesh above must be textured over most of its window and clearly more than the floor below (1.35 to
        # 2.4 times on the stored films). An edge has a short spike of fine texture of its own (about 6 rows): the
        # low quartile above and the high quartile below do not see it.
        win = np.lib.stride_tricks.sliding_window_view(tex[:, s], k)
        q25, q75 = np.percentile(win, 25, axis=1), np.percentile(win, 75, axis=1)
        t_up = q25[ys - 4 - k]; t_dn = q75[ys + 5]
        tdrop = t_up - t_dn
        cand.append((s, ys, bstep, tdrop))
    if not cand: return np.zeros((0, 3))
    sb = np.percentile(np.concatenate([np.abs(c[2]) for c in cand]), 99) + 1e-6
    st = np.percentile(np.concatenate([np.abs(c[3]) for c in cand]), 99) + 1e-6
    for s, ys, bstep, tdrop in cand:
        sc = np.where(bstep > 0, bstep / sb + 0.5 * np.maximum(tdrop, 0) / st, 0.0)
        for v, p in _peaks(sc, ys, n=n_peaks): out.append((s, v, p))
    return np.array(out, float).reshape(-1, 3)


def stripe_samples(mp, lo_fn, hi_fn, rng_s, step=3):
    """Candidates for a flat stripe (the net band) in each column between lo_fn(s) and hi_fn(s): up to 3 maxima of
    the stripe map. -> (s, v, strength)."""
    H, W = mp.shape; out = []
    for s in range(max(0, int(rng_s[0])), min(W - 1, int(rng_s[1])) + 1, step):
        a, b = int(max(0, lo_fn(s))), int(min(H - 1, hi_fn(s)))
        if b - a < 4: continue
        ys = np.arange(a, b + 1); sc = mp[a:b + 1, s].astype(np.float64)
        for v, p in _peaks(sc, ys): out.append((s, v, p))
    return np.array(out, float).reshape(-1, 3)


def flat_lines(S, tol=2.5, step=3, min_span=150, min_density=0.5, max_slope=0.15, n=4):
    """Lines in a cloud of candidate samples, one after another (RANSAC, then its samples removed): flat ones only.
    -> [dict(coef, S (its samples), y_mid, strength)], in the order found."""
    out = []; S = S.copy()
    for i in range(n):
        if len(S) < 12: break
        c, inl = robust_curve(S[:, 0], S[:, 1], 1, tol, weights=S[:, 2], seed=i)
        if c is None: break
        # one sample per column: the one nearest the line
        T = S[inl]; T = T[np.lexsort((np.abs(np.polyval(c, T[:, 0]) - T[:, 1]), T[:, 0]))]
        _, first = np.unique(T[:, 0], return_index=True); T = T[first]
        span = float(np.ptp(T[:, 0])) if len(T) > 1 else 0.0; dens = len(T) * step / max(span, 1.0)
        if span >= min_span and dens >= min_density and abs(c[0]) <= max_slope:
            mid = (T[:, 0].min() + T[:, 0].max()) / 2
            out.append(dict(coef=c, S=T, y_mid=float(np.polyval(c, mid)), strength=float(T[:, 2].sum()), span=span, density=min(1.0, dens)))
        S = S[~inl]
    return out


def edge_samples(lab, D, Q, along, band, inner, floor_tol, step=4, k=5):
    """A colour edge with the floor's colour on its inner side, near the model line (a glass base). inner: +1 when
    the court is at larger v (below / right of the line in the picture), -1 when at smaller v."""
    xs, ys = _interp_along(Q, along); H, W = D.shape
    lim_s = W if along == 'x' else H; lim_v = H if along == 'x' else W
    out = []
    for s in range(max(0, int(xs.min())), min(lim_s - 1, int(xs.max())) + 1, step):
        c = float(np.interp(s, xs, ys)); a, b = int(max(k + 1, c - band)), int(min(lim_v - k - 2, c + band))
        if b - a < 4: continue
        prof = lab[a - k - 1:b + k + 2, s] if along == 'x' else lab[s, a - k - 1:b + k + 2]
        dprof = D[a - k - 1:b + k + 2, s] if along == 'x' else D[s, a - k - 1:b + k + 2]
        cs = np.concatenate([np.zeros((1, 3)), np.cumsum(prof, 0)]); cd = np.concatenate([[0.0], np.cumsum(dprof)])
        best = (0.0, None)
        for i in range(k + 1, len(prof) - k - 1):
            lo = (cs[i] - cs[i - k]) / k; hi = (cs[i + 1 + k] - cs[i + 1]) / k
            dlo = (cd[i] - cd[i - k]) / k; dhi = (cd[i + 1 + k] - cd[i + 1]) / k
            din, dout = (dhi, dlo) if inner > 0 else (dlo, dhi)
            sc = float(np.linalg.norm(hi - lo)) * math.exp(-(din / floor_tol) ** 2) * min(1.0, dout / floor_tol)
            if sc > best[0]: best = (sc, a - k - 1 + i + 0.5)
        if best[1] is not None: out.append((s, best[1], best[0]))
    return np.array(out, float).reshape(-1, 3)


def _keep_strong(S, frac=0.3, floor=0.0):
    if not len(S): return S
    t = max(floor, frac * float(np.percentile(S[:, 2], 90)))
    return S[S[:, 2] >= t]


def measure_line(name, S, Q, along, order, tol, step=3, min_span=150, min_density=0.5, min_n=12):
    """Samples -> the found line, and the distance of its samples to the model line Q. The line counts as found
    when its samples lie on one smooth line over at least min_span px, densely (the share of the columns in its
    span that hold a sample on it). Its span is its own, not the model's: a wrong model also has wrong ends."""
    r = dict(line=name, measured=False, samples=int(len(S)))
    if len(S) < min_n: r['why'] = 'not found in the picture'; return r, None
    c, inl = robust_curve(S[:, 0], S[:, 1], order, tol, weights=S[:, 2])
    span = float(np.ptp(S[inl, 0])) if inl.sum() > 1 else 0.0
    dens = float(inl.sum()) * step / max(span, 1.0)
    r.update(inliers=int(inl.sum()), span_px=round(span), density=round(min(dens, 1.0), 2))
    if c is None or inl.sum() < min_n or span < min_span or dens < min_density:
        r['why'] = f'not found in the picture (no clean line: {int(inl.sum())} samples over {span:.0f} px, density {min(dens, 1.0):.2f})'; return r, None
    P = S[inl][:, :2] if along == 'x' else S[inl][:, 1::-1]
    fit_rms = float(np.sqrt(np.mean((np.polyval(c, S[inl, 0]) - S[inl, 1]) ** 2)))
    if len(Q) < 2:
        # the line is in the picture, but the calibration puts it out of the picture or behind the camera
        r.update(measured=True, error_px=MISSING_MODEL_PX, error_p90_px=MISSING_MODEL_PX, fit_rms_px=round(fit_rms, 2),
                 direction='the calibration puts this line outside the picture', found_from_to=[round(float(S[inl, 0].min())), round(float(S[inl, 0].max()))])
        return r, dict(P=P, coef=c, along=along)
    d = cf.poly_dist(Q, P)
    # the sign: + when the real line is lower (larger y) in the picture than the model, or further right for a steep line
    if along == 'x': sgn = np.sign(np.median(P[:, 1] - np.interp(P[:, 0], *_interp_along(Q, 'x'))))
    else: sgn = np.sign(np.median(P[:, 0] - np.interp(P[:, 1], *_interp_along(Q, 'y'))))
    r.update(measured=True, error_px=round(float(np.median(np.abs(d))), 1), error_p90_px=round(float(np.percentile(np.abs(d), 90)), 1),
             direction=('real line lower than model' if sgn > 0 else 'real line higher than model') if along == 'x'
             else ('real line right of model' if sgn > 0 else 'real line left of model'),
             fit_rms_px=round(fit_rms, 2), found_from_to=[round(float(S[inl, 0].min())), round(float(S[inl, 0].max()))])
    if along == 'x':
        mid = (S[inl, 0].min() + S[inl, 0].max()) / 2
        r['real_y_at_mid'] = round(float(np.polyval(c, mid)), 1); r['model_y_at_mid'] = round(float(np.interp(mid, *_interp_along(Q, 'x'))), 1)
        r['at_x'] = round(float(mid))
    return r, dict(P=P, coef=c, along=along)


def floor_colour(lab, pts):
    smp = np.array([lab[int(np.clip(y, 0, lab.shape[0] - 1)), int(np.clip(x, 0, lab.shape[1] - 1))] for x, y in pts])
    f0 = np.median(smp, 0); tol = max(8.0, 2.5 * float(np.percentile(np.linalg.norm(smp - f0, axis=1), 80)))
    return f0, tol


def line_points(L, along, lo, hi, step=4.0):
    """A line of court_find (a, b, c: ax + by + c = 0) as a polyline from lo to hi along x (flat) or y (steep)."""
    s = np.arange(lo, hi + 1e-6, step)
    return np.c_[s, cf._y_at(L, s)] if along == 'x' else np.c_[cf._x_at(L, s), s]


def find_net(gray, cols, lo_fn, hi_fn):
    """The net, from the pixels alone (no camera): a band (a flat stripe, light or dark) over the mesh (darker than
    the floor) over the foot (a flat edge, dark above, floor below), in the columns `cols` and between the rows
    lo_fn(x) and hi_fn(x). Candidates for the foot from the lowest up; each needs a band above it (NET_GAP px to
    NET_UP of the picture higher) and a darker mesh between them. The lowest that passes wins; among it and the others
    under the same band, the ones with a bottom cord (a thin dark line right above the foot; a shadow's edge on the
    floor has none) first. -> (foot, band, other foot candidates, other band candidates, tried) or (None, ..., tried)."""
    H, W = gray.shape
    S = foot_samples(gray, texture_map(gray), lo_fn, hi_fn, cols, n_peaks=10)
    lines = flat_lines(S, tol=3.0, min_density=0.4, n=14)
    k5 = np.ones((5, 1), np.float32) / 5
    bl, bd = band_maps(gray)
    maps = [('light', cv2.filter2D(bl, -1, k5)), ('dark', cv2.filter2D(bd, -1, k5))]
    up = NET_UP * H
    cordm = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 9))) - gray
    for L in lines:
        L['cord'] = float(np.median([cordm[max(0, int(v) - 7):max(1, int(v)), int(x)].max() for x, v, _ in L['S']]))
    smax = max([L['strength'] for L in lines] or [0.0])
    strong = [L for L in lines if L['strength'] >= 0.15 * smax]
    tried, passing = [], []
    for foot in sorted(strong, key=lambda L: -L['y_mid']):
        base = lambda s, c=foot['coef']: np.polyval(c, s)
        cands = []
        for colour, mp in maps:
            for L in flat_lines(stripe_samples(mp, lambda s: base(s) - up, lambda s: base(s) - NET_GAP, cols), tol=2.5):
                L['colour'] = colour; L['map'] = mp; cands.append(L)
        if not cands: tried.append(f"edge at y {foot['y_mid']:.0f}: no band above it"); continue
        bmax = max(L['strength'] for L in cands)
        band = max([L for L in cands if L['strength'] >= 0.4 * bmax], key=lambda L: L['y_mid'])
        # the mesh between them is darker than the floor just below the foot
        diffs = []
        for x in range(int(cols[0]), int(cols[1]), 4):
            yb, yf = np.polyval(band['coef'], x), np.polyval(foot['coef'], x)
            if yf - yb < 10: continue
            m0, m1 = int(np.clip(yb + 0.3 * (yf - yb), 0, H)), int(np.clip(yf - 3, 0, H))
            f0, f1 = int(np.clip(yf + 4, 0, H)), int(np.clip(yf + 4 + 0.4 * (yf - yb), 0, H))
            if m1 - m0 < 2 or f1 - f0 < 2: continue
            diffs.append(float(gray[f0:f1, x].mean()) - float(gray[m0:m1, x].mean()))
        dm = float(np.median(diffs)) if diffs else float('nan')
        if not np.isfinite(dm) or dm < 3:
            tried.append(f"edge at y {foot['y_mid']:.0f}: nothing darker between it and the band at y {band['y_mid']:.0f}"); continue
        passing.append((foot, band, cands))
        if len(passing) >= 4: break
    if not passing: return None, None, lines, [], tried
    # the lowest that passes, and the others under the same band (a shadow's edge below the foot has the same band
    # above it): of those, the ones with a bottom cord, when any has one
    same = [p for p in passing if abs(p[1]['y_mid'] - passing[0][1]['y_mid']) <= 6]
    cmax = max(f['cord'] for f, _, _ in same)
    if cmax >= 4.0: same = [p for p in same if p[0]['cord'] >= 0.5 * cmax]
    foot, band, cands = same[0]
    return foot, band, [L for L in lines if L is not foot], [L for L in cands if L is not band], tried


def check_calibration(bg, cam, out_dir, finder=None):
    """The model lines of the camera against the lines found in the picture. -> check dict, found lines, overlay.
    The net's foot and band, the near service line and the centre line are found without the camera (fixed search
    bands over the picture, court_find's own model-free finders): a wrong camera can neither hide them nor steer the
    search. The far service line and the glass bases are looked for near the model's lines: extra checks only."""
    H, W = bg.shape[:2]; size = (W, H)
    w = white_ridge(bg)
    gray = cv2.GaussianBlur(cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), 1.0)
    lab = cv2.cvtColor(cv2.medianBlur(bg, 5), cv2.COLOR_BGR2LAB).astype(np.float32)
    X = np.linspace(0, 10, 201)
    Mdl = {
        'net_top': cf.tape_points(201, cam.sag),
        'net_foot': np.c_[X, np.full_like(X, NET_Y), np.zeros_like(X)],
        'service_near': np.c_[X, np.full_like(X, SVC_Y), np.zeros_like(X)],
        'service_far': np.c_[X, np.full_like(X, FAR_SVC_Y), np.zeros_like(X)],
        'centre': np.c_[np.full(141, 5.0), np.linspace(SVC_Y, NET_Y, 141), np.zeros(141)],
        'side_left': np.c_[np.zeros(141), np.linspace(0, NET_Y, 141), np.zeros(141)],
        'side_right': np.c_[np.full(141, 10.0), np.linspace(0, NET_Y, 141), np.zeros(141)],
        'back_far': np.c_[X, np.full_like(X, FAR_Y), np.zeros_like(X)],
    }
    Q = {k: model_polyline(cam, P, size) for k, P in Mdl.items()}               # in the picture: drawn, searched near
    Qd = {k: model_polyline(cam, P, size, margin=W) for k, P in Mdl.items()}    # also a picture's width outside: distances
    res, found = {}, {}

    def nm(name, why):
        res[name] = dict(line=name, measured=False, why=why)

    if (H, W) != (cf.H0, cf.W0):
        for k in Mdl: nm(k, f'the picture is {W}x{H}; the line finders need {cf.W0}x{cf.H0}')
        return finish_calibration(bg, cam, out_dir, finder, Q, res, found)
    # 1. the near service line: court_find's finder (the longest flat white line in the lower 60% of the picture),
    # then its samples to the pixel along it
    wt = cf._thresh(w)
    svc = cf.find_service_line(w, wt)
    if svc is None: nm('service_near', 'not found in the picture (no long flat white line in its lower 60%)')
    else:
        S = _keep_strong(ridge_samples(w, line_points(svc['line'], 'x', 0, W - 1), 'x', 14), 0.35, 8.0)
        r, f = measure_line('service_near', S, Qd['service_near'], 'x', 2, 2.5)
        r['searched'] = 'whole picture (court_find.find_service_line), then 14 px each side of that line'
        res['service_near'] = r
        if f: found['service_near'] = f
    svc_y = (lambda s: np.polyval(found['service_near']['coef'], s)) if 'service_near' in found else (lambda s: 0.85 * H + 0 * s)
    # 2. the centre line's direction: court_find's finder (steep, white, up from the service line's T)
    ctr = cf.find_centre_line(w, wt, svc['line']) if svc is not None else None
    xc = float(np.median(ctr['pts'][:, 0])) if ctr is not None else W / 2
    # 3. the net, in fixed bands: the columns around the centre line, the rows from 20% of the picture down to the
    # service line
    cols = (max(0.08 * W, xc - 0.18 * W), min(0.92 * W, xc + 0.18 * W))
    foot, band, other_feet, other_bands, tried = find_net(gray, cols, lambda s: 0.2 * H + 0 * s, lambda s: svc_y(s) - 15)
    if foot is None:
        why = 'no net found: ' + ('; '.join(tried[:4]) if tried else 'no flat edge with a darker mesh above and the floor below')
        nm('net_foot', why); nm('net_top', why)
    else:
        # the foot to the pixel: the strongest dark-to-light edge within 6 px of that line (the bottom cord, then floor)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3); R = []
        for s0, v0, p0 in foot['S']:
            ys = np.arange(int(v0) - 6, int(v0) + 7); ys = ys[(ys > 0) & (ys < H - 1)]
            if not len(ys): continue
            col = gy[ys, int(s0)]; i = int(col.argmax())
            if col[i] > 0:
                j = np.clip([i - 1, i, i + 1], 0, len(ys) - 1); c3 = np.maximum(col[j], 0)
                R.append((s0, float((ys[j] * c3).sum() / max(c3.sum(), 1e-6)) + 0.5, p0))
        r, f = measure_line('net_foot', np.array(R, float).reshape(-1, 3), Qd['net_foot'], 'x', 1, 2.0, min_density=0.4)
        r['other_candidates_y'] = [round(L['y_mid'], 1) for L in other_feet]
        r['bottom_cord'] = round(foot['cord'], 1)
        r['searched'] = f'columns {cols[0]:.0f}-{cols[1]:.0f}, rows {0.2 * H:.0f} down to 15 px above the found service line (no camera)'
        res['net_foot'] = r
        if f: found['net_foot'] = f
        r, f = measure_line('net_top', band['S'], Qd['net_top'], 'x', 2, 2.5)
        r['band_colour'] = band['colour']
        r['other_candidates_y'] = [round(L['y_mid'], 1) for L in other_bands]
        res['net_top'] = r
        if f:
            found['net_top'] = f
            # the band's ends (the posts): follow the stripe out from the middle while most columns of a 61 px
            # window still show it (printing on the band makes short gaps; a post makes a long one)
            mp = band['map']; c = band['coef']; ref = float(np.median(band['S'][:, 2]))
            xs = np.arange(W); yv = np.round(np.polyval(c, xs)).astype(int)
            v = np.array([mp[max(0, y - 4):max(0, y + 5), x].max() if 4 <= y < H - 4 else 0.0 for x, y in zip(xs, yv)])
            on = (v >= 0.35 * ref).astype(float); occ = np.convolve(on, np.ones(61) / 61, 'same')
            ends = []
            for d in (-1, 1):
                x = int(np.clip(xc, 0, W - 1)); last = x
                while 0 <= x < W and occ[x] >= 0.35:
                    if on[x]: last = x
                    x += d
                ends.append(int(last))
            me = cam.project(cf.tape_points(2, cam.sag))
            res['net_posts'] = dict(line='net_posts', measured=True, real_x=ends, model_x=[round(float(v)) for v in me[:, 0]],
                                    error_px=round(float(max(abs(ends[0] - me[0, 0]), abs(ends[1] - me[1, 0]))), 1),
                                    why_weak='the ends of the found band: a post, printing or a rail along the side glass can move them')
    # 4. the centre line to the pixel, from the found service line up to the found foot of the net (beyond the net
    # it runs on behind the mesh)
    if ctr is None:
        nm('centre', 'not found in the picture' + ('' if svc is not None else ' (it is looked for from the near service line, which was not found)'))
    else:
        ys = ctr['pts'][:, 1]; ylo, yhi = float(ys.min()), float(ys.max())
        if 'net_foot' in found: ylo = max(ylo, float(np.polyval(found['net_foot']['coef'], xc)) + 6)
        elif 'net_top' in found: ylo = max(ylo, float(np.polyval(found['net_top']['coef'], xc)) + 6)
        yhi = min(yhi, float(svc_y(xc)) - 8)
        S = _keep_strong(ridge_samples(w, line_points(ctr['line'], 'y', 0, H - 1), 'y', 12, rng_s=(ylo, yhi)), 0.3, 6.0)
        r, f = measure_line('centre', S, Qd['centre'], 'y', 1, 2.5, min_span=60)
        r['searched'] = 'court_find.find_centre_line from the found service line, then 12 px each side of that line'
        res['centre'] = r
        if f: found['centre'] = f
    # 5. the far service line: near the model only (a check, not needed for OK)
    q = Q['service_far']; tq = Q['net_top']
    if len(q) < 10: nm('service_far', 'the model puts it outside the picture')
    else:
        top = found.get('net_top')
        band_y = (lambda s: np.polyval(top['coef'], s)) if top else (lambda s: np.interp(s, *_interp_along(tq, 'x')) if len(tq) > 1 else -1e9)
        hidden = np.mean(np.abs(q[:, 1] - band_y(q[:, 0])) < 14) if (top or len(tq) > 5) else 0
        if hidden > 0.5: nm('service_far', 'hidden behind the net band (the model puts it there)')
        else:
            S = _keep_strong(ridge_samples(w, q, 'x', 40, exclude=lambda s: (band_y(s) - 10, band_y(s) + 10)), 0.4, 8.0)
            r, f = measure_line('service_far', S, Qd['service_far'], 'x', 1, 2.5, min_density=0.6)
            r['searched'] = '40 px each side of the model line (an extra check)'
            res['service_far'] = r
            if f: found['service_far'] = f
    # the glass bases: colour edges with the floor's colour inside the court
    fl = None
    if 'centre' in found and 'net_foot' in found:
        P = found['centre']['P']; pts = []
        yN = float(np.polyval(found['net_foot']['coef'], np.median(P[:, 0])))
        for x, y in P[::2]:
            if y > yN + 20:
                for dx in (-160, -110, -60, 60, 110, 160): pts.append((x + dx, y))
        if len(pts) > 10: fl = floor_colour(lab, pts)
    if fl is None:
        for k in ('side_left', 'side_right', 'back_far'): nm(k, 'no floor colour (centre line or net foot not found)')
    else:
        D = np.linalg.norm(lab - fl[0], axis=2)
        for k, inner in (('side_left', +1), ('side_right', +1), ('back_far', +1)):
            q = Q[k]
            if len(q) < 10: nm(k, 'outside the picture'); continue
            along = 'x' if np.ptp(q[:, 0]) >= np.ptp(q[:, 1]) else 'y'
            if k == 'back_far':
                nf = found.get('net_top')
                if nf is not None and np.mean(np.abs(np.polyval(nf['coef'], q[:, 0]) - q[:, 1]) < 18) > 0.5:
                    nm(k, 'too close to the net band to tell apart'); continue
            # the court is below a flat wall line; for a steep line it is towards the picture's centre
            inn = +1 if along == 'x' else (+1 if k == 'side_left' else -1)
            S = _keep_strong(edge_samples(lab, D, q, along, 60, inn, fl[1]), 0.35)
            r, f = measure_line(k, S, q, along, 1, 3.0, step=4, min_span=100, min_density=0.5)
            if r.get('measured') and r['fit_rms_px'] > 1.6:
                r = dict(line=k, measured=False, why=f"an edge was found but it is not one clean line (rms {r['fit_rms_px']} px)")
                f = None
            # the far glass base lies above the band: an edge on the band itself is the band's edge
            if f is not None and k == 'back_far' and 'net_top' in found:
                d = float(np.median(np.polyval(found['net_top']['coef'], f['P'][:, 0]) - f['P'][:, 1]))
                if d < 8:
                    r = dict(line=k, measured=False, why=f'the edge found lies on the net band ({d:.0f} px above its middle): not the glass base')
                    f = None
            res[k] = r
            if f: found[k] = f
    return finish_calibration(bg, cam, out_dir, finder, Q, res, found)


def calibration_verdict(res, finder=None):
    """The measured lines -> (verdict, notes, mean over all measured lines, mean over the CORE lines). A line not
    measured never counts as a pass: OK needs the foot of the net, the near service line and the centre line all
    measured and all within the limits. The extra lines (looked for near the model) can only lower the verdict: the
    mean limit applies to the worse of the two means, and only CORE lines count as evidence."""
    errs = {k: r['error_px'] for k, r in res.items() if r.get('measured') and k != 'net_posts'}
    core = [errs[k] for k in CORE if k in errs]
    mean = round(float(np.mean(list(errs.values()))), 1) if errs else None
    mean_core = round(float(np.mean(core)), 1) if core else None
    worst_mean = max([m for m in (mean, mean_core) if m is not None], default=None)
    which = 'the core lines' if worst_mean is not None and worst_mean == mean_core and mean_core != mean else 'all measured lines'
    notes, verdict = [], OK
    worse = lambda v: max(verdict, v, key=RANK.get)
    for k in PRIMARY:
        if k not in errs: continue
        if errs[k] > STOP_KEY_PX: verdict = STOP; notes.append(f'{k}: {errs[k]} px off (limit {STOP_KEY_PX})')
        elif errs[k] > STOP_KEY_PX / 2: verdict = worse(WARN); notes.append(f'{k}: {errs[k]} px off (warn above {STOP_KEY_PX / 2})')
    if worst_mean is not None and worst_mean > STOP_MEAN_PX: verdict = STOP; notes.append(f'mean of {which} {worst_mean} px (limit {STOP_MEAN_PX})')
    elif worst_mean is not None and worst_mean > STOP_MEAN_PX / 2: verdict = worse(WARN); notes.append(f'mean of {which} {worst_mean} px (warn above {STOP_MEAN_PX / 2})')
    if res.get('net_posts', {}).get('measured') and res['net_posts']['error_px'] > STOP_KEY_PX:
        notes.append(f"net posts: the band's ends are {res['net_posts']['error_px']} px from the model's posts (information only: "
                     "the band can run on along a rail, so this is not in the verdict)")
    measured_core = [k for k in CORE if k in errs]
    if len(measured_core) < 2 or ('net_foot' not in errs and 'service_near' not in errs):
        verdict = STOP
        notes.append(f"the calibration cannot be verified: {len(measured_core)} core court line(s) measured ({', '.join(measured_core) or 'none'}); "
                     f"it needs at least two of {', '.join(CORE)}, among them the foot of the net or the near service line")
    missing = [k for k in REQUIRED if k not in errs]
    if missing:
        verdict = worse(WARN)
        notes.append(f"not measured: {', '.join(missing)}. OK needs {', '.join(REQUIRED)} all measured"
                     + (' (the foot of the net is the line that shows a wrong lens model; the others can agree with a wrong camera)' if 'net_foot' in missing else ''))
    if finder is not None and finder.get('status') != 'ok':
        verdict = worse(WARN)
        notes.append(f"the court finder itself was not sure ({finder.get('reason')}: {finder.get('detail')}); this is the camera of its best try")
    return verdict, notes, mean, mean_core


def finish_calibration(bg, cam, out_dir, finder, Q, res, found):
    H, W = bg.shape[:2]
    verdict, notes, mean, mean_core = calibration_verdict(res, finder)
    m = dict(lines=res, mean_error_px=mean, mean_error_core_px=mean_core, limits=dict(stop_line_px=STOP_KEY_PX, warn_line_px=STOP_KEY_PX / 2, stop_mean_px=STOP_MEAN_PX,
             warn_mean_px=STOP_MEAN_PX / 2, mean_limit_on='the worse of the mean of the core lines and the mean of all measured lines',
             core_lines=list(CORE), lines_with_a_limit=list(PRIMARY), needed_for_ok=list(REQUIRED)), camera=camera_summary(cam))
    ov = draw_overlay(bg, Q, found, res)
    cv2.imwrite(os.path.join(out_dir, 'overlay.jpg'), ov, [cv2.IMWRITE_JPEG_QUALITY, 90])
    # a close look at the net, at twice the size
    if 'net_foot' in found or 'net_top' in found or len(Q['net_foot']):
        yc = int(np.median(Q['net_foot'][:, 1])) if len(Q['net_foot']) else H // 2
        if 'net_top' in found: yc = int(np.median(found['net_top']['P'][:, 1]))
        if 'net_foot' in found: yc = int(np.median(found['net_foot']['P'][:, 1]))
        y0 = int(np.clip(yc - 135, 0, max(0, H - 270))); x0 = max(0, W // 2 - 480)
        crop = ov[y0:y0 + 270, x0:x0 + 960]
        cv2.imwrite(os.path.join(out_dir, 'overlay-net.jpg'), cv2.resize(crop, (1920, 540), interpolation=cv2.INTER_NEAREST), [cv2.IMWRITE_JPEG_QUALITY, 90])
    return dict(verdict=verdict, measured=m, notes=notes), found


def put_label(img, txt, org, scale=0.7):
    """White text on a dark box, drawn once (text drawn twice at two thicknesses smears: the advance differs)."""
    (tw, th), base = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = org
    cv2.rectangle(img, (x - 4, y - th - 5), (x + tw + 4, y + base + 3), (0, 0, 0), -1)
    cv2.putText(img, txt, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)


def draw_overlay(bg, Q, found, res):
    out = bg.copy()
    for k, q in Q.items():
        if len(q) > 1: cv2.polylines(out, [q.round().astype(np.int32)], False, (0, 0, 255), 2, cv2.LINE_AA)
    for k, f in found.items():
        for p in f['P']: cv2.circle(out, (int(round(p[0])), int(round(p[1]))), 2, (0, 255, 0), -1)
        s = f['P'][:, 0] if f['along'] == 'x' else f['P'][:, 1]
        ss = np.linspace(s.min(), s.max(), 60); vv = np.polyval(f['coef'], ss)
        pts = np.c_[ss, vv] if f['along'] == 'x' else np.c_[vv, ss]
        cv2.polylines(out, [pts.round().astype(np.int32)], False, (0, 255, 0), 1, cv2.LINE_AA)
    y = 30
    for k, r in res.items():
        put_label(out, f"{k}: {r['error_px']} px" if r.get('measured') else f'{k}: not measured', (20, y)); y += 28
    put_label(out, 'red: model of the calibration   green: line found in the pixels', (20, out.shape[0] - 20))
    return out


# ---------------------------------------------------------------------------------------------------------------
# 5. what the camera can show

ZONES = [('back', 0, 3), ('middle', 3, 7), ('net', 7, 10)]
SIDES = [('left', 0, 3), ('centre', 3, 7), ('right', 7, 10)]


def player_in_picture(cam, X, Y, h=PLAYER_H, half_w=0.3):
    """Share (0..1) of a standing player's box at (X, Y) that is inside the picture; 0 when behind the camera."""
    W, H = cam.size
    P = np.array([(X - half_w, Y, 0), (X + half_w, Y, 0), (X - half_w, Y, h), (X + half_w, Y, h), (X, Y, 0), (X, Y, h)], float)
    q, ok = cam.project(P, ok=True)
    if not ok.all(): return 0.0
    x0, x1, y0, y1 = q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max()
    area = max(1e-6, (x1 - x0) * (y1 - y0))
    ix = max(0.0, min(x1, W) - max(x0, 0)); iy = max(0.0, min(y1, H) - max(y0, 0))
    return float(ix * iy / area)


def coverage(cam):
    grid = np.zeros((20, 10))
    for yi in range(20):
        for xi in range(10): grid[yi, xi] = player_in_picture(cam, xi + 0.5, yi + 0.5)
    state = np.where(grid >= 0.999, 2, np.where(grid > 0, 1, 0))    # 2 fully, 1 partly, 0 not at all
    return grid, state


def player_height_px(cam, X, Y, h=PLAYER_H):
    q, ok = cam.project(np.array([(X, Y, 0.0), (X, Y, h)]), ok=True)
    return float(q[0, 1] - q[1, 1]) if ok.all() else None


def check_coverage(cam, out_dir):
    grid, state = coverage(cam)
    near, far = state[:10], state[10:]
    share = dict(near_full=round(float((near == 2).mean()), 2), near_part=round(float((near == 1).mean()), 2), near_none=round(float((near == 0).mean()), 2),
                 far_full=round(float((far == 2).mean()), 2), far_part=round(float((far == 1).mean()), 2), far_none=round(float((far == 0).mean()), 2))
    heights = {'far_back_glass_Y19.5': player_height_px(cam, 5, 19.5), 'net_far_side_Y10.5': player_height_px(cam, 5, 10.5),
               'net_near_side_Y9.5': player_height_px(cam, 5, 9.5), 'near_service_line_Y3.05': player_height_px(cam, 5, SVC_Y),
               'near_back_glass_Y0.5': player_height_px(cam, 5, 0.5)}
    heights = {k: (None if v is None else round(v)) for k, v in heights.items()}
    blind = []
    for half, Y0 in (('near', 0), ('far', 10)):
        for zn, a, b in ZONES:
            ya, yb = (Y0 + a, Y0 + b) if half == 'near' else (20 - b, 20 - a)     # 'back' is at the glass of that half
            for sd, c, d in SIDES:
                cells = state[ya:yb, c:d]; nfull = int((cells == 2).sum()); n = cells.size
                if nfull >= n * 0.67: continue
                none = int((cells == 0).sum())
                what = 'outside the picture' if none >= n * 0.5 else 'cut off (feet or head out of the picture)'
                extra = ' — a server there is ' + what if zn == 'back' else ''
                blind.append(f'{half}-{sd} {zn} (X {c}-{d} m, Y {ya}-{yb} m): {n - nfull} of {n} cells not fully seen, {none} not at all{extra}')
    # the map: near half at the bottom, as the camera sees it
    s = 32; img = np.full((20 * s + 40, 10 * s + 40, 3), 255, np.uint8)
    col = {2: (90, 190, 90), 1: (60, 200, 240), 0: (70, 70, 220)}
    for yi in range(20):
        for xi in range(10):
            y = 20 + (19 - yi) * s; x = 20 + xi * s
            cv2.rectangle(img, (x, y), (x + s - 1, y + s - 1), col[int(state[yi, xi])], -1)
            cv2.rectangle(img, (x, y), (x + s - 1, y + s - 1), (255, 255, 255), 1)
    for Y, c, th in ((NET_Y, (0, 0, 0), 3), (SVC_Y, (255, 255, 255), 2), (FAR_SVC_Y, (255, 255, 255), 2)):
        yy = int(20 + (20 - Y) * s); cv2.line(img, (20, yy), (20 + 10 * s, yy), c, th)
    cv2.line(img, (20 + 5 * s, int(20 + (20 - FAR_SVC_Y) * s)), (20 + 5 * s, int(20 + (20 - SVC_Y) * s)), (255, 255, 255), 2)
    cv2.putText(img, 'camera', (20 + 5 * s - 40, 20 * s + 36), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 1)
    cv2.imwrite(os.path.join(out_dir, 'coverage.png'), img)
    notes = []; verdict = OK
    if share['near_full'] < 0.8 or share['far_full'] < 0.8:
        verdict = WARN; notes.append(f"fully seen: near half {share['near_full']:.0%}, far half {share['far_full']:.0%}")
    if heights['far_back_glass_Y19.5'] is not None and heights['far_back_glass_Y19.5'] < 60:
        verdict = WARN; notes.append(f"a player at the far glass is only {heights['far_back_glass_Y19.5']} px tall")
    rows = ['  '.join(''.join('#+.'[2 - int(v)] for v in state[yi]) for _ in [0]) for yi in range(19, -1, -1)]
    return dict(verdict=verdict, measured=dict(shares=share, player_height_px=heights, blind_zones=blind,
                                               map_far_glass_at_top=rows, legend='# fully, + partly, . not in the picture'), notes=notes)


# ---------------------------------------------------------------------------------------------------------------
# 6. players as measured

def find_detector_model():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cands = [os.path.join(p, 'models', 'yolox_s.onnx') for p in (os.environ.get('HL_HOME') or '', here)]
    cands += sorted(glob.glob(os.path.expanduser('~/kicksmash-local/*/models/yolox_s.onnx')))
    cands += sorted(glob.glob(os.path.expanduser('~/kicksmash-local/*/*/models/yolox_s.onnx')))
    return next((c for c in cands if c and os.path.exists(c)), None)


def floor_point(Hi, u, v):
    """Picture pixel -> the court floor point under it, with Hi the inverse of the camera's H (k1 ignored)."""
    p = Hi @ np.array([u, v, 1.0]); return p[:2] / p[2]


def check_players(frames, cam, found, out_dir):
    path = find_detector_model()
    if path is None:
        return dict(verdict=SKIP, measured={}, notes=['the person model (yolox_s.onnx) is not on this Mac; it needs a download, so this check is skipped'])
    try:
        from det import Yolox, detect
    except Exception as e:
        return dict(verdict=SKIP, measured={}, notes=[f'the detector does not load: {e}'])
    try:
        Hi = np.linalg.inv(cam.H())
        if not np.isfinite(Hi).all(): raise ValueError('not finite')
    except Exception as e:
        return dict(verdict=SKIP, measured={}, notes=[f'the camera maps no floor to the picture ({e}): no expected heights'])
    model = Yolox(path)
    tiles = []
    try:
        tiles = [tuple(t) for t in cf.court_fields(cam)['TILES']]
    except Exception:
        pass
    W = frames[0].shape[1]
    foot_line = found.get('net_foot')
    foot_y = (lambda x: float(np.polyval(foot_line['coef'], x))) if foot_line else (lambda x: float(cam.project([(5, NET_Y)])[0][1]))
    rows = []
    for fr in frames[:20]:
        for b in detect(model, fr, tiles, 0.5):
            x0, y0, x1, y1, sc = b[:5]; cx = (x0 + x1) / 2
            if y1 > fr.shape[0] - 3 or y0 < 2 or x0 < 2 or x1 > W - 3: continue          # cut by the picture's edge
            Xf, Yf = floor_point(Hi, cx, y1)
            if not (-0.5 <= Xf <= 10.5 and -1.0 <= Yf <= 21.0): continue                   # not on this court
            half = 'far' if y1 < foot_y(cx) else 'near'
            exp = player_height_px(cam, Xf, Yf)
            rows.append(dict(half=half, h=float(y1 - y0), exp=exp, X=float(Xf), Y=float(Yf), score=float(sc)))
    if not rows:
        return dict(verdict=WARN, measured=dict(model=path, frames=min(20, len(frames))), notes=['no person found on the court'])
    out = dict(model=path, frames=min(20, len(frames)), people=len(rows))
    notes, verdict = [], OK
    for half in ('far', 'near'):
        R = [r for r in rows if r['half'] == half]
        if not R: out[half] = dict(n=0); continue
        h = np.array([r['h'] for r in R]); ratio = np.array([r['h'] / r['exp'] for r in R if r['exp']])
        out[half] = dict(n=len(R), height_px_median=round(float(np.median(h))), height_px_p80=round(float(np.percentile(h, 80))),
                         measured_over_expected_p80=round(float(np.percentile(ratio, 80)), 2) if len(ratio) else None,
                         measured_over_expected_median=round(float(np.median(ratio)), 2) if len(ratio) else None)
        q = out[half]['measured_over_expected_p80']
        # p80 of a box over a 1.8 m standing player: about 0.9-1.05 when the camera is right (players crouch, few
        # are taller); far from that the camera's scale is wrong
        if q is not None and len(ratio) >= 4 and not 0.75 <= q <= 1.2:
            verdict = WARN; notes.append(f'{half} half: people are {q:.2f} times the height the camera expects (p80)')
    out['note'] = 'expected: a 1.8 m player at the feet of each box (floor point from the camera); boxes cut by the picture edge left out'
    return dict(verdict=verdict, measured=out, notes=notes)


# ---------------------------------------------------------------------------------------------------------------
# 7. light

def check_light(frames, bg, cam, found, cal_ok):
    """The light of the far half, the near half and the view behind the far glass. With a trusted camera the regions
    come from the court model; else from the found foot of the net (or the middle of the picture) only."""
    H, W = bg.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W]
    if 'net_foot' in found: foot = np.polyval(found['net_foot']['coef'], xx[0]); src = 'found foot of the net'
    else:
        q = model_polyline(cam, np.c_[np.linspace(-2, 12, 50), np.full(50, NET_Y)], (W, H)) if cal_ok else np.zeros((0, 2))
        if len(q) >= 2: foot = np.interp(xx[0], *_interp_along(q, 'x')); src = 'camera'
        else: foot = np.full(W, H / 2.0); src = 'the middle of the picture (no net found, camera not trusted)'
    foot = np.broadcast_to(foot, (H, W))
    far = np.zeros((H, W), np.uint8); near = np.zeros((H, W), np.uint8); behind = np.zeros((H, W), np.uint8)
    if cal_ok:
        def poly(P):
            # a corner behind the camera has no picture point: such a polygon is left empty; the rest are clipped to
            # a sane range (a point far outside the picture would overflow int32)
            P = np.array(P, float)
            q = cam.project(P)
            if not (cam.cam(P)[:, 2] > 0.05).all() or not np.isfinite(q).all(): return None
            return np.clip(q, -4 * max(W, H), 5 * max(W, H)).round().astype(np.int32)
        # the near edge of the near half: 0.3 m from the back glass, or 0.5 m in front of a camera that stands on the court
        y_near = max(0.3, float(cam.C[1]) + 0.5)
        for mask, P in ((far, [(0, NET_Y), (10, NET_Y), (10, FAR_Y), (0, FAR_Y)]),
                        (near, [(0, y_near), (10, y_near), (10, NET_Y), (0, NET_Y)]),
                        (behind, [(0, FAR_Y, 0.2), (10, FAR_Y, 0.2), (10, FAR_Y, 3.0), (0, FAR_Y, 3.0)])):
            q = poly(P)
            if q is not None: cv2.fillPoly(mask, [q], 1)
    else:                     # the camera is not trusted: the halves by the foot of the net, the glass as the band above the far half
        far[(yy < foot) & (yy > foot - 0.12 * H) & (xx > 0.25 * W) & (xx < 0.75 * W)] = 1
        near[(yy > foot) & (xx > 0.1 * W) & (xx < 0.9 * W)] = 1
        behind[(yy < foot - 0.12 * H) & (yy > foot - 0.3 * H) & (xx > 0.25 * W) & (xx < 0.75 * W)] = 1
    regions = dict(far_half=far > 0, near_half=near > 0, behind_far_glass=behind > 0)
    stats = {}
    for name, m in regions.items():
        if m.sum() < 500: stats[name] = None; continue
        lum = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[m] for f in frames[:12]]
        L = np.concatenate(lum)
        stats[name] = dict(mean=round(float(L.mean()), 1), p90=round(float(np.percentile(L, 90)), 1), clipped=round(float((L >= 250).mean()), 4))
    allL = np.concatenate([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).ravel()[::7] for f in frames[:12]])
    clip_all = round(float((allL >= 250).mean()), 4)
    notes, verdict = [], OK
    f, n, b = stats.get('far_half'), stats.get('near_half'), stats.get('behind_far_glass')
    if f and n:
        d = f['mean'] - n['mean']
        if abs(d) > 40: verdict = WARN; notes.append(f'the far half is {d:+.0f} levels from the near half')
    if f and b and b['mean'] - f['mean'] > 60: verdict = WARN; notes.append(f"backlight: behind the far glass is {b['mean'] - f['mean']:+.0f} levels brighter than the far half")
    if f and f['clipped'] > 0.02: verdict = WARN; notes.append(f"{f['clipped']:.1%} of the far half is clipped")
    return dict(verdict=verdict, measured=dict(regions=stats, clipped_whole_picture=clip_all, frames=min(12, len(frames)),
                                               regions_from='camera (court model)' if cal_ok else src + ' (camera not trusted)',
                                               scale='0-255 after the tone curve of hdr.py (BT.709)'), notes=notes)


# ---------------------------------------------------------------------------------------------------------------
# the report

def summary_lines(rep):
    c = rep['checks']; out = []
    cont = c['container']['measured']
    if 'duration' not in cont: return ['STOP: ' + '; '.join(c['container'].get('notes', []))]
    out.append(f"Film: {cont['duration']} of {cont['resolution']} {cont['codec']}, {cont['fps_average']} fps average"
               f"{' (variable)' if (cont.get('frame_intervals') or {}).get('variable') else ''}, {'HDR ' + cont['hdr_transfer'] if cont.get('hdr_transfer') in ('arib-std-b67', 'smpte2084') else 'SDR'}.")
    if c['container']['verdict'] != OK:
        out.append(f"File: {c['container']['verdict']}: " + '; '.join(n for n in c['container'].get('notes', []) if not n.startswith(('HDR', 'below 4K', 'variable'))) + '.')
    st = c['steady']
    if st['verdict'] == OK: out.append('The camera holds still for the whole film.')
    elif st['verdict'] == STOP and st['measured'].get('usable_ranges'):
        rr = ', '.join(f'{a} to {b}' for a, b in st['measured']['usable_ranges'])
        out.append(f"STOP: {'; '.join(st['notes'])}. Steady at the match place only: {rr}.")
    elif st['verdict'] == SKIP: out.append('Steadiness: not measured (' + '; '.join(st.get('notes', [])) + ').')
    elif st['measured'].get('usable_ranges'):
        rr = ', '.join(f'{a} to {b}' for a, b in st['measured']['usable_ranges'])
        out.append(f"Usable: {rr} only; outside it the camera is elsewhere (STOP for that time)." if st['measured']['usable_share'] < 0.999
                   else f"The camera holds its place for the whole film, with doubts: {'; '.join(st['notes'])}.")
    else: out.append('The camera does not hold still: nothing can be measured (STOP).')
    cal = c.get('calibration')
    if cal and cal.get('measured', {}).get('lines'):
        L = cal['measured']['lines']; bits = []
        for k in ('net_foot', 'net_top', 'service_near', 'centre'):
            r = L.get(k, {}); bits.append(f"{k} {r['error_px']} px" if r.get('measured') else f'{k} not measured')
        bits.append(f"mean {cal['measured'].get('mean_error_core_px')} px (core lines), {cal['measured'].get('mean_error_px')} px (all measured); camera f {cal['measured']['camera']['f']} px")
        if cal['verdict'] == STOP and any(n.startswith('the calibration cannot be verified') for n in cal.get('notes', [])):
            out.append(f"STOP: the calibration cannot be verified from the picture ({'; '.join(bits)}). Do not build on it.")
        elif cal['verdict'] == STOP:
            out.append(f"STOP: the calibration does not match the picture ({'; '.join(bits)}). Do not build on it: fit the court again.")
        elif cal['verdict'] == WARN:
            out.append(f"The calibration roughly matches, with doubts: {'; '.join(bits)}.")
        else:
            out.append(f"The calibration matches the picture: {'; '.join(bits)}.")
    elif cal: out.append(f"Calibration: {cal['verdict']} — {'; '.join(cal.get('notes', []))}")
    cov = c.get('coverage')
    if cov and cov['verdict'] != SKIP:
        s = cov['measured']['shares']; h = cov['measured']['player_height_px']
        out.append(f"Seen in full: near half {s['near_full']:.0%}, far half {s['far_full']:.0%}. A 1.8 m player is about {h['far_back_glass_Y19.5']} px tall at the far glass, {h['net_far_side_Y10.5']} px at the net.")
        for z in cov['measured']['blind_zones'][:2]: out.append('Blind: ' + z.split(':')[0] + (' — ' + z.split(' — ')[1] if ' — ' in z else '') + '.')
    elif cov: out.append('Coverage: not computed, because the calibration is STOP or missing.')
    pl = c.get('players')
    if pl and pl['verdict'] != SKIP:
        m = pl['measured']; fh = m.get('far', {}); nh = m.get('near', {})
        out.append(f"Players measured: far {fh.get('height_px_median', '-')} px (x{fh.get('measured_over_expected_p80', '-')} of expected), near {nh.get('height_px_median', '-')} px (x{nh.get('measured_over_expected_p80', '-')}).")
    lt = c.get('light')
    if lt and lt['notes']: out.append('Light: ' + '; '.join(lt['notes']) + '.')
    return out[:10]


def write_md(rep, path):
    L = [f"# Film report: {os.path.basename(rep['film'])}", '', f"**Verdict: {rep['verdict']}** (exit {rep['exit']})  ", f"Made {rep['made']} (Thailand time).", '']
    L += ['## Summary', ''] + [f'- {s}' for s in rep['summary']] + ['']
    for name, c in rep['checks'].items():
        L += [f"## {name}: {c['verdict']}", '']
        for n in c.get('notes', []): L.append(f'- {n}')
        m = dict(c.get('measured', {})); m.pop('samples_table', None)
        if name == 'calibration' and 'lines' in m:
            L += ['', '| line | measured | error px (median) | p90 | direction | real y / model y at x | why not |', '|---|---|---|---|---|---|---|']
            for k, r in m['lines'].items():
                L.append(f"| {k} | {'yes' if r.get('measured') else 'no'} | {r.get('error_px', '')} | {r.get('error_p90_px', '')} | {r.get('direction', '')} | "
                         f"{(str(r.get('real_y_at_mid')) + ' / ' + str(r.get('model_y_at_mid')) + ' at ' + str(r.get('at_x'))) if r.get('real_y_at_mid') is not None else ''} | {r.get('why', '')} |")
            m = {k: v for k, v in m.items() if k != 'lines'}
        if name == 'coverage' and 'map_far_glass_at_top' in m:
            L += ['', '```', 'far glass'] + m.pop('map_far_glass_at_top') + ['camera (near glass)', '```', m.pop('legend', '')]
        L += ['', '```json', json.dumps(m, indent=1, default=float)[:6000], '```', '']
    st = rep['checks'].get('steady', {}).get('measured', {}).get('samples_table')
    if st:
        L += ['## steady: samples', '', '| t | dx | dy | shift px | similar |', '|---|---|---|---|---|']
        L += [f"| {hms(r['t'])} | {r['dx']} | {r['dy']} | {r['shift_px']} | {r['similar']} |" for r in st]
    with open(path, 'w') as fh: fh.write('\n'.join(L) + '\n')


def thai_now():
    os.environ['TZ'] = 'Asia/Bangkok'; time.tzset(); return time.strftime('%Y-%m-%d %H:%M')


def same_file(a, b):
    """True when the two paths name one file (symbolic links and other aliases of a folder resolved)."""
    try:
        if os.path.exists(a) and os.path.exists(b): return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.realpath(a) == os.path.realpath(b)


def finish(a, checks):
    verdict = max((c['verdict'] for c in checks.values()), key=lambda v: RANK.get(v, 0))
    rep = dict(film=os.path.abspath(a.film), made=thai_now(), verdict=verdict, exit={OK: 0, SKIP: 0, WARN: 1, STOP: 2}[verdict], checks=checks)
    rep['summary'] = summary_lines(rep)
    write_json(rep, os.path.join(a.out, 'report.json'), indent=1)
    write_md(rep, os.path.join(a.out, 'report.md'))
    print(json.dumps(dict(verdict=verdict, checks={k: c['verdict'] for k, c in checks.items()}, summary=rep['summary']), indent=1))
    return rep['exit']


def main(argv):
    ap = argparse.ArgumentParser(description='The film report: what one film can support, from its pixels.')
    ap.add_argument('--film', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--court', help='court.json of the calibration to check; without it the court finder runs')
    ap.add_argument('--every', type=float, default=STEADY_EVERY, help='seconds between steadiness samples')
    ap.add_argument('--skip-players', action='store_true', help='do not run the person detector (check 6)')
    ap.add_argument('--no-exact', action='store_true', help='without --court: the coarse court finder only, not the exact '
                    'camera at the film\'s own size (which runs by default)')
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    # this report's own files from an earlier run go first: a file a check did not write this time must not remain
    # (a court.json of an earlier court finder run beside a finder that is not sure now)
    for name in OUR_FILES:
        p = os.path.join(a.out, name)
        if os.path.isfile(p) and not (a.court and same_file(a.court, p)): os.remove(p)
    if disk_free_gb(a.out) < 10:
        print('film_report: less than 10 GB free on the disk: STOP', file=sys.stderr)
        return finish(a, dict(container=dict(verdict=STOP, measured={}, notes=['less than 10 GB free on the disk: nothing was measured'])))
    try:
        return run(a)
    except Fatal as e:
        print(f'film_report: {e}: STOP', file=sys.stderr)
        return finish(a, dict(container=dict(verdict=STOP, measured={}, notes=[str(e)])))


def run(a):
    film = Film(a.film); checks = {}
    log(f'film {a.film}: {hms(film.dur)}, {film.w}x{film.h}, {film.trc}')
    checks['container'] = check_container(film)
    if checks['container']['measured'].get('not_landscape_16_9'):
        checks['steady'] = dict(verdict=SKIP, measured={}, notes=['not measured: the picture is not 16:9 landscape'])
        return finish(a, checks)
    exact = not a.court and not getattr(a, 'no_exact', False); keep = tempfile.mkdtemp(prefix='frames-', dir=a.out) if exact else None
    try: return run_checks(a, film, checks, exact, keep)
    finally: keep and shutil.rmtree(keep, ignore_errors=True)


def run_checks(a, film, checks, exact, keep):
    """The checks after the container. exact: the exact court runs; keep: the folder for the frames that it and the steady check share."""
    checks['steady'], times, frames = court_frames(film, a.out, a.every, keep)
    bg, cam, finder, found = None, None, None, {}
    if times is not None:
        if not frames:
            checks['background'] = dict(verdict=STOP, measured=dict(frames=0), notes=['no frame of the steady range decodes'])
            checks['calibration'] = dict(verdict=STOP, measured={}, notes=['not measured: no background picture'])
        else:
            bg = median_frames(frames)
            cv2.imwrite(os.path.join(a.out, 'background.jpg'), bg, [cv2.IMWRITE_JPEG_QUALITY, 92])
            checks['background'] = dict(verdict=OK if len(frames) >= 15 else WARN,
                                        measured=dict(frames=len(frames), from_to=[hms(times[0]), hms(times[-1])], width_px=W1, file='background.jpg'),
                                        notes=[] if len(frames) >= 15 else ['few frames: players may remain in the background'])
            doc = None
            if a.court:
                try:
                    doc = court_file.load_court(a.court); cam, how = camera_from_court(doc)
                except (OSError, ValueError, KeyError, TypeError) as e:
                    cam, how = None, f'court.json cannot be read ({e})'
                src = dict(court_json=os.path.abspath(a.court), camera_from=how)
            else:
                wait_for_memory('court finder'); log('court finder: running')
                if exact: log('court finder: the exact camera at the film\'s own size (several minutes)')
                finder, cam = run_court_finder(frames, a.out, a.film if exact else None, keep, film.w <= W1)
                if cam is None and finder.get('reason') == 'exact_failed' and finder.get('coarse_court'):
                    cam = camera_from_court(finder['coarse_court'])[0]
                src = dict(court_finder=dict(status=finder.get('status'), reason=finder.get('reason'), detail=finder.get('detail'),
                                             files=['court-find.json'] + (['court.json'] if finder.get('status') == 'ok' or finder.get('coarse_court') else [])))
                how = 'the court finder (court_find.py) on the background frames'
                src['camera_from'] = how
            court_doc = doc if a.court else ((finder or {}).get('court') or (finder or {}).get('coarse_court'))
            if cam is not None and isinstance(court_doc, dict) and court_doc.get('drift') and court_doc.get('camera'):
                # the background is a median over the steady run: check the drift track's camera of its middle time
                tc = cf.camera_at(court_doc, float(np.median(times)), (bg.shape[1], bg.shape[0]))
                if tc is not None:
                    cam = tc; src['camera_at_s'] = round(float(np.median(times)), 1)
                else:
                    src['camera_at_s'] = None; src['camera_from'] += f'; the drift track has no camera at {np.median(times):.0f} s, so the reference camera is checked'
            if cam is None:
                checks['calibration'] = dict(verdict=STOP, measured=src, notes=['no camera to check: ' + (how if a.court else f"the court finder found none ({finder.get('reason')})")])
            else:
                log('calibration: measuring'); c4, found = check_calibration(bg, cam, a.out, finder)
                c4['measured']['source'] = src; checks['calibration'] = c4
                ev, en, es = exact_verdict(finder, doc if a.court else None)
                if es is not None:
                    c4['verdict'] = max(c4['verdict'], ev, key=RANK.get); c4['notes'] += en; c4['measured']['exact'] = es
    else:
        checks['calibration'] = dict(verdict=STOP, measured={}, notes=['not measured: no steady range'])
    cal = checks.get('calibration')
    cal_ok = bool(cam is not None and cal and cal['verdict'] != STOP)
    if cal_ok:
        checks['coverage'] = check_coverage(cam, a.out)
        try:
            sup = cf.camera_support(cf.scaled(cam, (film.w, film.h)) if film.w > film.h else cam)
            checks['coverage']['measured']['support'] = sup; checks['coverage']['notes'] += support_notes(sup, film.w)
        except Exception as e:
            checks['coverage']['notes'].append(f'the support numbers failed: {type(e).__name__}: {e}')
    else:
        checks['coverage'] = dict(verdict=SKIP, measured={}, notes=['not computed: the calibration is STOP (or missing), so its camera says nothing true'])
    if frames and cam is not None:
        if a.skip_players: checks['players'] = dict(verdict=SKIP, measured={}, notes=['skipped (--skip-players)'])
        else:
            log('players: detecting')
            try: checks['players'] = check_players(frames, cam, found, a.out)
            except Exception as e: checks['players'] = dict(verdict=SKIP, measured={}, notes=[f'the person check failed: {type(e).__name__}: {e}'])
        if not cal_ok: checks['players']['notes'].append('the expected heights come from a camera that is not verified: the ratio shows how wrong it is')
    if frames:
        checks['light'] = check_light(frames, bg, cam, found, cal_ok)
    # a camera that moved late in the film is WARN for the film (STOP for its time range, in check 2)
    return finish(a, checks)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
