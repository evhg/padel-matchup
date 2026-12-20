"""Cut the tall (1080x1920) preview of one point from a tallpan.py plan, and check the finished video against the plan.

ffmpeg does all the picture work: `trim` cuts the frames of the plan (frame0 to frame0 + n_frames - 1 of the clip),
`sendcmd` gives the `crop` filter the plan's x at every frame, so no 4K frame passes through Python. 29.97 fps, H.264
(h264_videotoolbox, VBITRATE), the clip's sound cut to the same span (AAC).

Layouts (the plan must be made for the window width of the layout: tallpan.py plan --width):
  B "pan":          the window, 1840x2160 of the 4K frame at x, scaled to 1080x1268, in the middle; plain dark bands
                    of 326 px above and below.
  C "strip + pan":  the whole wide frame scaled to 1080x608 at the top; below it the window, 1778x2160 of the 4K frame
                    at x, scaled to 1080x1312. No bands.

The check (`check`) does not take the motion from the plan. It measures the finished video and compares:
  1. The motion. ffmpeg cuts the top STRIP_SHARE of the pan picture (the back wall and the glass, above the far players'
     heads), scales it to SMALL_W px wide grey frames, and Python measures the sideways shift between each two frames
     by phase correlation (sub-pixel peak; the median of three overlapping tiles, so one player who walks through one
     tile does not move the result). 4K px = shift x window width / SMALL_W. Against the plan's step of each frame:
     the RMS difference (at most RMS_PX), the largest difference of one frame (at most JOLT_PX), the largest difference
     of the two summed paths (at most the larger of PATH_PX and PATH_SHARE of the planned distance), and the lag.
  2. The place. The left half and the right half of the pan picture, each at the exact scale of a 1080x608 picture
     of the whole frame, are found in that picture by normalised cross-correlation (cv2.matchTemplate): for layout C
     in the strip at the top of the same video frame, for layout B in the clip's frame of the same number scaled down
     by ffmpeg (--clip). Both halves must be found at the right height (MATCH_DY), the right half must be w/2 to the
     right of the left half within HALF_PX (a video cut with another window width fails), the score must be
     PLACE_SCORE or more, and the place must be within PLACE_PX of the plan's x: on PLACE_N frames spread over the video
     (at least PLACE_MIN measured, none off), and on at least one frame of each end group (from the first visible frame
     to the end of the fade-in, and from the start of the fade-out to the last visible frame).
  3. The frames. The video has as many frames as the plan, at least MIN_FRAMES; a blank frame (grey-level spread under
     BLANK_SD) or a frame whose brightness steps (more than BRIGHT_STEP from the frame before: a fade) is allowed only
     in the clip's own fades (FADE_N frames at each end of the clip). Only such a frame is left out of the motion (the
     check measured a false step of 3.1 px at the fade-out of point 02, layout B), and at least half of the frame
     steps must be measured.
  Each part that cannot be measured is a failure with its reason ("not measured never counts as a pass").

Constants
  VBITRATE 12M        about 12 Mbit/s.
  BAND 0x101010       plain dark bands (layout B).
  STRIP_SHARE 0.35    the top 35% of the pan picture: 0-756 of the 2160 rows of the 4K frame; the far players' heads
                      are at 1040 or lower, a near player's head on a smash at about 760 (track boxes of the dev clips).
  SMALL_W 480         grey frames at most 480 px wide (1 px = 3.8 4K px for layout B).
  BLANK_SD 3          grey levels: a picture with less spread is blank (the fades of the clips are black).
  FADE_N 8            frames: the clips fade in and out over 0.25 s (7.5 frames).
  MIN_FRAMES 8        frames: fewer cannot give a lag (+-3 frames) and a path.
  JOLT_PX 2.5         4K px in one frame: 4x the 99th percentile of the measured difference on the still frames of the
                      round-1 renders (0.57 px); a planned step is 6-8 px (calm) to 50 px (follow), so a video that
                      moves at 70% of the plan or less on a calm move fails.
  RMS_PX 2.0          4K px over all measured frames.
  PATH_PX 15, PATH_SHARE 0.10   the summed path of the video against the plan.
  PLACE_N 5, PLACE_MIN 3, PLACE_PX 15, PLACE_SCORE 0.5   the absolute place (1 px of the 1080 px picture = 3.6 4K px).
  HALF_PX 8           4K px: the distance of the two halves - w/2. The 12 right videos of tall-v2 measure -2.2 to
                      +0.7 px; videos cut 1778 wide against a 1840 plan (and the reverse) measure 21 to 44 px.
  BRIGHT_STEP 6       grey levels of the mean from one frame to the next: the fades of the clips step 13 to 22, the
                      other frames of the 12 right videos 2.9 at most (a pan to a brighter part of the hall).
  END_MAX 12          frames of each end group that are decoded for the place check (a fade is 7 frames).
  MATCH_M 16, MATCH_DY 6   rows cut from the top and bottom of each half (so it can be found up to 16 rows higher or
                      lower); a half found more than 6 rows off is found at another height: not the same picture.

Commands (python is ~/kicksmash/venv/bin/python)
  render:  tallpan_render.py render PLAN.json CLIP.mp4 --layout B|C --out OUT.mp4
  check:   tallpan_render.py check OUT.mp4 PLAN.json --layout B|C [--clip CLIP.mp4 (needed for B)] [--out REPORT.json]
           (exit code 1 when the video fails). A clip with no sound stream gives a preview with no sound.
"""
import os, sys, json, math, argparse, subprocess, tempfile, shutil

import numpy as np

FF = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg' if os.path.exists('/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg') else (shutil.which('ffmpeg') or 'ffmpeg')
FFPROBE = os.path.join(os.path.dirname(FF), 'ffprobe') if os.path.exists(os.path.join(os.path.dirname(FF), 'ffprobe')) else (shutil.which('ffprobe') or 'ffprobe')
FPS = 30000 / 1001
W4, H4 = 3840, 2160
VBITRATE = '12M'
BAND = '0x101010'
STRIP_SHARE = 0.35
SMALL_W = 480
BLANK_SD = 3.0
FADE_N = 8
MIN_FRAMES = 8
JOLT_PX = 2.5
RMS_PX = 2.0
PATH_PX, PATH_SHARE = 15.0, 0.10
PLACE_N, PLACE_MIN, PLACE_PX, PLACE_SCORE = 5, 3, 15.0, 0.5
HALF_PX = 8.0
BRIGHT_STEP = 6.0
END_MAX = 12
MATCH_M, MATCH_DY = 16, 6
REF_W, REF_H = 1080, 608           # the whole frame at the scale of layout C's strip
LAYOUTS = {   # window width, output pan box (x, y, w, h)
    'B': {'w': 1840, 'pan': (0, 326, 1080, 1268)},
    'C': {'w': 1778, 'pan': (0, 608, 1080, 1312)},
}


def xs_for(plan, layout):
    """The plan's x as whole 4K columns for the crop filter. The plan must be made for the layout's window width."""
    L = LAYOUTS[layout]; x = np.asarray(plan.get('x') or [], float)
    if not len(x): raise ValueError('the plan has no x')
    if not np.isfinite(x).all(): raise ValueError('the plan has a non-finite x')
    if abs(float(plan.get('w', -1)) - L['w']) > 1e-6:
        raise ValueError(f"the plan is for a window of {plan.get('w')} px; layout {layout} needs {L['w']} (tallpan.py plan --width {L['w']})")
    return np.clip(np.round(x), 0, W4 - L['w']).astype(int)


def busy_4k():
    """Is another ffmpeg (not the RTSP streams of the other app) running? -> bool."""
    try:
        pids = subprocess.run(['pgrep', '-x', 'ffmpeg'], capture_output=True, text=True).stdout.split()
        for p in pids:
            c = subprocess.run(['ps', '-o', 'command=', '-p', p], capture_output=True, text=True).stdout
            if c and 'rtsp' not in c: return True
    except OSError:
        pass
    return False


def wait_free():
    import time
    while busy_4k(): time.sleep(20)


def render(a):
    with open(a.plan) as fh: plan = json.load(fh)
    L = LAYOUTS[a.layout]; xs = xs_for(plan, a.layout)
    f0 = int(plan.get('frame0', 0)); n = len(xs)
    tmp = tempfile.mkdtemp(prefix='tallpan-')
    cmd_f = os.path.join(tmp, 'cmds.txt')
    with open(cmd_f, 'w') as fh:   # a command at each frame, 1 ms before the frame's time, so that it is on that frame
        for i, v in enumerate(xs):
            fh.write(f"{max(0.0, i / FPS - 0.001):.4f} crop@pan x {v};\n")
    cut = f"trim=start_frame={f0}:end_frame={f0 + n},setpts=PTS-STARTPTS"
    crop = f"sendcmd=f='{cmd_f}',crop@pan=w={L['w']}:h={H4}:x={xs[0]}:y=0:exact=1"
    if a.layout == 'B':
        fc = f"[0:v]{cut},{crop},scale=1080:1268:flags=lanczos,pad=1080:1920:0:326:color={BAND},setsar=1,format=yuv420p[v]"
    else:
        fc = (f"[0:v]{cut},split[a][b];[a]scale={REF_W}:{REF_H}:flags=lanczos[top];[b]{crop},scale=1080:1312:flags=lanczos[bot];"
              f"[top][bot]vstack,setsar=1,format=yuv420p[v]")
    sound = has_audio(a.clip)   # a clip with no sound stream gives a video with no sound
    if sound: fc += f";[0:a]atrim=start={f0 / FPS:.6f}:duration={n / FPS:.6f},asetpts=PTS-STARTPTS[a]"
    cmd = ([FF, '-nostdin', '-y', '-v', 'error', '-i', a.clip, '-filter_complex', fc, '-map', '[v]'] + (['-map', '[a]'] if sound else []) +
           ['-c:v', 'h264_videotoolbox', '-b:v', VBITRATE, '-maxrate', '16M', '-bufsize', '24M', '-profile:v', 'high', '-r', '30000/1001'] +
           (['-c:a', 'aac', '-b:a', '192k'] if sound else []) + ['-movflags', '+faststart', a.out])
    try:
        wait_free(); subprocess.run(cmd, check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(a.out)


# ---------- reading the video (I/O) ----------

def raw_frames(cmd, w, h):
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL); n = w * h; out = []
    while True:
        b = p.stdout.read(n)
        if len(b) < n: break
        out.append(np.frombuffer(b, np.uint8).reshape(h, w).astype(np.float32))
    p.stdout.close(); p.wait()
    return out


def strip_frames(video, layout):
    x, y, w, h = LAYOUTS[layout]['pan']; hs = int(h * STRIP_SHARE) // 2 * 2
    sh = int(round(hs * SMALL_W / w / 2)) * 2
    return raw_frames([FF, '-nostdin', '-v', 'error', '-i', video, '-map', '0:v:0', '-vf',
                       f'crop={w}:{hs}:{x}:{y},scale={SMALL_W}:{sh}:flags=area,format=gray', '-fps_mode', 'passthrough',
                       '-f', 'rawvideo', '-'], SMALL_W, sh)


def select_frames(src, idx, vf, w, h):
    sel = '+'.join(f'eq(n\\,{int(i)})' for i in idx)
    return raw_frames([FF, '-nostdin', '-v', 'error', '-i', src, '-map', '0:v:0', '-vf', f"select='{sel}',{vf},format=gray",
                       '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], w, h)


def place_frames(video, layout, idx, clip=None, frame0=0):
    """-> (refs, pans): grey pictures of the whole frame (1080x608) and of the pan picture at the frames idx."""
    x, y, w, h = LAYOUTS[layout]['pan']
    pans = select_frames(video, idx, f'crop={w}:{h}:{x}:{y}', w, h)
    if layout == 'C':
        refs = select_frames(video, idx, f'crop={REF_W}:{REF_H}:0:0', REF_W, REF_H)
    else:
        wait_free()   # a 4K decode
        refs = select_frames(clip, [frame0 + i for i in idx], f'scale={REF_W}:{REF_H}:flags=area', REF_W, REF_H)
    return refs, pans


# ---------- the measures (pure) ----------

def shift(a, b, win):
    """Sideways shift (px) of picture b against a by phase correlation, sub-pixel; positive = content moved right."""
    A = np.fft.rfft2((a - a.mean()) * win); B = np.fft.rfft2((b - b.mean()) * win)
    R = B * np.conj(A); R /= np.abs(R) + 1e-9
    c = np.fft.irfft2(R, s=a.shape)
    iy, ix = np.unravel_index(np.argmax(c), c.shape)
    def sub(m1, m0, p1):
        d = m1 - 2 * m0 + p1
        return 0.0 if abs(d) < 1e-12 else 0.5 * (m1 - p1) / d
    W = c.shape[1]
    dx = ix + sub(c[iy, (ix - 1) % W], c[iy, ix], c[iy, (ix + 1) % W])
    if dx > W / 2: dx -= W
    return float(dx), float(c[iy, ix])


def tile_shift(a, b):
    """The median of the shifts of three overlapping tiles (left half, middle half, right half)."""
    h, w = a.shape; tw = w // 2
    win = np.outer(np.hanning(h), np.hanning(tw)).astype(np.float32)
    return float(np.median([shift(a[:, s:s + tw], b[:, s:s + tw], win)[0] for s in (0, (w - tw) // 2, w - tw)]))


def half_template(pan, w, right):
    """The left (or right) half of the pan picture at the scale of the 1080x608 picture of the whole frame (exact
    scale, no rounding of the size), without the top and bottom MATCH_M rows."""
    import cv2
    s = REF_W / W4; ph, pw = pan.shape; k = pw / (w * s)          # pan px per ref px
    tw, th = int(math.floor(w * s / 2)), int(math.floor(H4 * s))
    p = cv2.GaussianBlur(pan.astype(np.float32), (0, 0), max(0.5, 0.5 * k))
    M = np.float32([[k, 0, pw / 2 if right else 0.0], [0, ph / (H4 * s), 0]])
    t = cv2.warpAffine(p, M, (tw, th), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    return t[MATCH_M:th - MATCH_M]


def match(ref, t):
    """-> (x, y, score) of the best NCC match of template t in ref, x sub-pixel."""
    import cv2
    c = np.nan_to_num(cv2.matchTemplate(ref, t, cv2.TM_CCOEFF_NORMED), nan=-1.0)
    iy, ix = np.unravel_index(int(np.argmax(c)), c.shape); sc = float(c[iy, ix]); dx = 0.0
    if 0 < ix < c.shape[1] - 1:
        d = c[iy, ix - 1] - 2 * c[iy, ix] + c[iy, ix + 1]
        if abs(d) > 1e-12: dx = 0.5 * (c[iy, ix - 1] - c[iy, ix + 1]) / d
    return ix + dx, int(iy), sc


def place_of(ref, pan, w):
    """Find the pan picture (a window of w 4K columns) in a 1080x608 picture of the whole frame. The left half and the
    right half are found apart: the right half must lie w/2 to the right of the left half (HALF_PX), so a video cut
    with another window width fails. -> dict x (4K px of the left edge, or None), score (the lower of the two),
    half_err_px (distance of the halves - w/2, 4K px), why (when x is None)."""
    s = REF_W / W4
    if pan is None or ref is None or pan.size == 0 or ref.size == 0: return {'x': None, 'score': 0.0, 'half_err_px': None, 'why': 'no picture'}
    r = ref.astype(np.float32)
    tl, tr_ = half_template(pan, w, False), half_template(pan, w, True)
    if tl.std() < BLANK_SD or tr_.std() < BLANK_SD or r.std() < BLANK_SD:
        return {'x': None, 'score': 0.0, 'half_err_px': None, 'why': 'blank picture'}
    xl, yl, sl = match(r, tl); xr, yr, sr = match(r, tr_)
    sc = min(sl, sr); err = (xr - xl) / s - w / 2
    if abs(yl - MATCH_M) > MATCH_DY or abs(yr - MATCH_M) > MATCH_DY:   # found at another height: not the same picture
        return {'x': None, 'score': sc, 'half_err_px': err, 'why': f'found at another height ({yl - MATCH_M}, {yr - MATCH_M} px)'}
    return {'x': float((xl + xr) / 2 / s - w / 4), 'score': sc, 'half_err_px': float(err), 'why': None}


def clean(v):
    """JSON-safe: no NaN or infinity (-> None), numpy -> Python."""
    if isinstance(v, dict): return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [clean(x) for x in v]
    if isinstance(v, (np.bool_, bool)): return bool(v)
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (float, np.floating)): return round(float(v), 3) if math.isfinite(v) else None
    return v


def frame_classes(fr):
    """-> (blank, bright_step): per frame, is the picture blank; does its brightness step from the frame before (a fade)."""
    m = np.array([float(f.mean()) for f in fr]); sd = np.array([float(f.std()) for f in fr])
    blank = sd < BLANK_SD
    step = np.r_[False, np.abs(np.diff(m)) > BRIGHT_STEP] if len(fr) else np.zeros(0, bool)
    return blank, step


def end_groups(fr):
    """The frames at the two ends where the place must be found: from the first visible (not blank) frame to the first
    frame after the fade-in (brightness steps), and the same at the end. -> (start frames, end frames)."""
    blank, step = frame_classes(fr); n = len(fr)
    vis = [i for i in range(n) if not blank[i]]
    if not vis: return [], []
    a = vis[0]; i = a
    while i + 1 < n and step[i + 1]: i += 1
    b = vis[-1]; j = b
    while j - 1 >= 0 and step[j]: j -= 1
    return [q for q in range(a, i + 1) if not blank[q]], [q for q in range(j, b + 1) if not blank[q]]


def place_index(n, blank=None):
    """PLACE_N frames spread over the video, not blank."""
    cand = [i for i in range(n) if blank is None or not blank[i]]
    if not cand: return []
    q = np.linspace(0.1, 0.9, PLACE_N)
    return sorted({cand[int(round(v * (len(cand) - 1)))] for v in q})


def place_targets(fr):
    """The frames where the check finds the place: PLACE_N spread over the video, and the first END_MAX frames of each
    end group (the fade-in from the first visible frame, the fade-out to the last visible frame)."""
    blank, _ = frame_classes(fr); g0, g1 = end_groups(fr)
    return sorted(set(place_index(len(fr), blank)) | set(g0[:END_MAX]) | set(g1[-END_MAX:]))


def analyse(fr, xs, w, blank_ok=None, places=None):
    """The check, on numbers only. fr: grey strip frames of the video; xs: the plan's x per frame (4K px);
    w: window width; blank_ok: per frame, may it be blank or fade (the clip's own fades); places: {frame: place_of()}.
    -> report dict with 'pass' and 'fail' (the reasons)."""
    xs = np.asarray(xs, float); fails = []; rep = {'frames_video': len(fr), 'frames_plan': int(len(xs))}
    places = places or {}
    if not len(xs) or not np.isfinite(xs).all():
        return clean({**rep, 'pass': False, 'fail': ['the plan has no x (or a non-finite x)']})
    if len(fr) != len(xs): fails.append(f'the video has {len(fr)} frames, the plan {len(xs)}')
    n = min(len(fr), len(xs))
    if n < MIN_FRAMES:
        return clean({**rep, 'pass': False, 'fail': fails + [f'{n} frames: fewer than {MIN_FRAMES}, the motion is not measured']})
    fr = fr[:n]
    bo = np.zeros(n, bool) if blank_ok is None else np.asarray(blank_ok, bool)[:n]
    blank, step = frame_classes(fr)
    bad_blank = np.where(blank & ~bo)[0]
    if len(bad_blank): fails.append(f'{len(bad_blank)} blank frames outside the fades of the clip (first {int(bad_blank[0])})')
    bad_step = np.where(step & ~blank & ~bo)[0]
    if len(bad_step): fails.append(f'the brightness steps on {len(bad_step)} frames outside the fades of the clip (first {int(bad_step[0])})')
    k = w / fr[0].shape[1]
    ok = np.r_[False, ~blank[1:] & ~blank[:-1] & ~step[1:]]   # a step is measured unless a picture is blank or the brightness steps
    meas = np.full(n, np.nan)
    for i in np.where(ok)[0]:
        meas[i] = -tile_shift(fr[i - 1], fr[i]) * k   # content right = window left
    plan_d = np.r_[0.0, np.diff(xs[:n])]
    rep.update(px_per_small_px=k, frame_steps_measured=int(ok.sum()), blank_frames=[int(i) for i in np.where(blank)[0]],
               fade_frames=[int(i) for i in np.where(step & ~blank)[0]])
    if ok.sum() < max(MIN_FRAMES - 1, 0.5 * (n - 1)):
        fails.append(f'only {int(ok.sum())} of {n - 1} frame steps are measured (blank pictures or fades)')
    if ok.sum():
        diff = meas[ok] - plan_d[ok]; ad = np.abs(diff)
        rms = float(np.sqrt(np.mean(diff ** 2)))
        cm, cp = np.cumsum(meas[ok]), np.cumsum(plan_d[ok])
        path_d = float(np.abs(cm - cp).max()); plan_dist = float(np.abs(plan_d[ok]).sum())
        path_lim = max(PATH_PX, PATH_SHARE * plan_dist)
        jolts = [{'frame': int(i), 't': i / FPS, 'video_px': meas[i], 'plan_px': plan_d[i]}
                 for i in np.where(ok)[0] if abs(meas[i] - plan_d[i]) > JOLT_PX]
        still = ok & (np.abs(plan_d) < 0.5)
        rep.update(max_abs_diff_px=float(ad.max()), p99_abs_diff_px=float(np.percentile(ad, 99)), rms_diff_px=rms,
                   max_video_step_when_plan_still_px=float(np.abs(meas[still]).max()) if still.any() else None,
                   plan_distance_px=plan_dist, video_distance_px=float(np.abs(meas[ok]).sum()),
                   plan_total_px=float(cp[-1]), video_total_px=float(cm[-1]), max_path_diff_px=path_d, path_limit_px=path_lim,
                   jolts=jolts[:20], n_jolts=len(jolts))
        if rms > RMS_PX: fails.append(f'RMS difference {rms:.2f} px > {RMS_PX}')
        if jolts: fails.append(f'{len(jolts)} frames differ from the plan by more than {JOLT_PX} px (first at frame {jolts[0]["frame"]})')
        if path_d > path_lim: fails.append(f'the summed path differs by {path_d:.1f} px > {path_lim:.1f}')
        if np.abs(plan_d).max() > 0:
            idx = np.arange(3, n - 3); idx = idx[ok[idx] & ok[idx - 3] & ok[np.minimum(idx + 3, n - 1)]]
            if len(idx):
                lags = {lag: float(np.sqrt(np.mean((meas[idx] - plan_d[idx - lag]) ** 2))) for lag in range(-3, 4)}
                best = min(lags, key=lags.get); rep.update(best_lag_frames=best, rms_by_lag=lags)
                if best != 0: fails.append(f'the video lags the plan by {best} frames')
            else:
                fails.append('the lag is not measured'); rep['best_lag_frames'] = None
        else:
            rep['best_lag_frames'] = None   # a still plan has no lag to measure
    else:
        fails.append('no frame step is measured')
    pl = []
    for i in sorted(places):
        p = places[i] or {}; xf = p.get('x'); sc = float(p.get('score') or 0.0); he = p.get('half_err_px')
        exp = float(xs[i]) if 0 <= i < n else None
        good = xf is not None and exp is not None and math.isfinite(xf) and sc >= PLACE_SCORE
        width_ok = he is not None and math.isfinite(he) and abs(he) <= HALF_PX
        pl.append({'frame': int(i), 'plan_x': exp, 'video_x': xf, 'score': sc, 'half_err_px': he, 'measured': bool(good),
                   'width_ok': bool(width_ok), 'ok': bool(good and width_ok and abs(xf - exp) <= PLACE_PX), 'why': p.get('why')})
    rep['places'] = pl
    meas_pl = [p for p in pl if p['measured']]
    if len(meas_pl) < PLACE_MIN: fails.append(f'the place of the window is measured on {len(meas_pl)} frames, fewer than {PLACE_MIN}')
    wid = [p for p in meas_pl if not p['width_ok']]
    if wid: fails.append(f"the two halves of the pan picture are not {w / 2:.0f} px apart on {len(wid)} frames (frame {wid[0]['frame']}: "
                         f"{wid[0]['half_err_px']:+.1f} px): the video is cut with another window width")
    off = [p for p in meas_pl if p['width_ok'] and abs(p['video_x'] - p['plan_x']) > PLACE_PX]
    if off: fails.append(f"the window is not at the planned place on {len(off)} frames (frame {off[0]['frame']}: video {off[0]['video_x']:.0f}, plan {off[0]['plan_x']:.0f})")
    by = {p['frame']: p for p in pl}
    for name, grp in zip(('first', 'last'), end_groups(fr)):
        if not grp:
            fails.append(f'the {name} visible frame is not found (all frames blank)'); continue
        if not any(by.get(i, {}).get('ok') for i in grp):
            fails.append(f"the place of the window is not measured at the {name} visible frames {grp[0]}-{grp[-1]}")
    rep.update(pass_=not fails, fail=fails)
    rep['pass'] = rep.pop('pass_')
    return clean(rep)


def has_audio(clip):
    try:
        out = subprocess.run([FFPROBE, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', clip],
                             capture_output=True, text=True).stdout
        return bool(out.strip())
    except OSError:
        return False


def check(a):
    with open(a.plan) as fh: plan = json.load(fh)
    L = LAYOUTS[a.layout]
    try:
        xs = xs_for(plan, a.layout).astype(float)
    except ValueError as e:
        rep = {'video': a.video, 'plan': a.plan, 'layout': a.layout, 'pass': False, 'fail': [str(e)]}
        print(json.dumps(rep))
        if a.out: json.dump(rep, open(a.out, 'w'), indent=1)
        return rep
    fr = strip_frames(a.video, a.layout)
    f0 = int(plan.get('frame0', 0)); nclip = int(plan.get('clip_frames') or (f0 + len(xs)))
    ci = f0 + np.arange(len(xs)); blank_ok = (ci < FADE_N) | (ci >= nclip - FADE_N)
    idx = place_targets(fr[:min(len(fr), len(xs))])
    places = {}
    if idx and (a.layout == 'C' or a.clip):
        refs, pans = place_frames(a.video, a.layout, idx, a.clip, f0)
        for q, i in enumerate(idx):
            places[i] = place_of(refs[q], pans[q], L['w']) if q < len(refs) and q < len(pans) else {'x': None, 'score': 0.0, 'why': 'frame not decoded'}
    rep = analyse(fr, xs, L['w'], blank_ok, places)
    if a.layout == 'B' and not a.clip: rep['fail'].append('layout B needs --clip for the place check'); rep['pass'] = False
    rep = {'video': a.video, 'plan': a.plan, 'layout': a.layout, **rep}
    print(json.dumps({k: v for k, v in rep.items() if k not in ('jolts', 'rms_by_lag', 'blank_frames', 'places')}))
    if a.out: json.dump(rep, open(a.out, 'w'), indent=1, allow_nan=False)
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0]); sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('render'); r.add_argument('plan'); r.add_argument('clip'); r.add_argument('--layout', choices=list(LAYOUTS), required=True); r.add_argument('--out', required=True)
    c = sub.add_parser('check'); c.add_argument('video'); c.add_argument('plan'); c.add_argument('--layout', choices=list(LAYOUTS), required=True)
    c.add_argument('--clip'); c.add_argument('--out')
    a = ap.parse_args()
    try:
        rep = {'render': render, 'check': check}[a.cmd](a)
    except ValueError as err:
        raise SystemExit(f'error: {err}')
    if a.cmd == 'check' and not rep.get('pass'):
        sys.exit(1)


if __name__ == '__main__':
    main()
