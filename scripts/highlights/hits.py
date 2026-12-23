"""Hits of one point: the time of each hit, the hitter (1-4), sure or unsure, and the serve.

A hit given to the wrong player sends the camera to the wrong person, so the tool says `unsure` (with `alt`, the
other player of that end) whenever the evidence does not decide; it never guesses a `sure` hitter.

The input is one entry of the points file (reel/points-v1.json: one entry for each point, with its clip, tracks,
film_offset_s, serve_t, dead_t, server and server_end). Clip time = film time - film_offset_s of the entry. The tool
works only inside [serve_t, dead_t] of the entry (the serve may be up to SERVE_WIN before serve_t).

How it works
1. Swing: the speed of the faster wrist against the middle of the hips, in torso lengths a second, at every frame
   (29.97 a second) from RTMPose keypoints (`pose`), or from the stored detections of player_tracks (15 a second).
2. Sound: sharp sounds of the 1.5-8 kHz band (a jump of the next 20 ms over the 50 ms before); each sound is moved
   back by the time it needs from the hitter to the phone (distance / 343 m/s, about 45-50 ms from the far end).
3. Candidates: the strokes of each player (runs of fast wrist), each with log-odds from its peak speed, its length,
   the partner's swing and the sound in it; and sharp sounds (J_SOUND to J_LOUD) of an end where no swing is seen.
4. Time: the sound in the stroke nearest the middle of the stroke; with no sound, the middle of the stroke.
5. Order of play (dynamic programming): hits alternate between the ends, 0.4-4 s apart; the first hit is the serve
   of the entry; a hit that no candidate shows is put in at a cost (PHANTOM). A gap of PAUSE or more is no new serve:
   every hit after it is unsure, and the output lists the gap in `long_gaps` (the entry may hold two points).
6. Hitter. A hit is sure only when the named player's own swing is seen; nothing else makes a sure hit (the `why`
   of each hit says which checks passed or failed):
   - a stroke: a pose candidate of the player that is a sure stroke (log-odds >= SURE_LLR, or >= ALONE_MIN when it is
     the only candidate of its turn), the track state seen or partly at every frame of the stroke (never unsure, out
     or gap), and the partner seen whole (state seen) over the stroke with a peak under V_QUIET and under half of the
     hitter's;
   - the serve: the server of the entry, when a pose candidate of the server is seen near serve_t, the tracks prove
     the names of the server and the partner over the window, and the partner does not swing at V_CAND or more;
   - the return of serve (the second hit, at most RETURN_MAX after the serve): the receiver on the diagonal; the rule
     makes no hit sure: a stroke of the receiver is judged as any stroke, a stroke of the partner or a sound is unsure;
   - a sound alone, a hit put in by the turn order, any hit after a long gap, and any hit without sound are unsure.

Commands (python is ~/kicksmash/venv/bin/python; F is ~/kicksmash/handoff/film-reports/IMG_7826;
          COURT is ~/kicksmash/handoff/film-reports/court-repair/IMG_7826/run2/court.json)
  pose:    hits.py pose CLIP.mp4 TRACKS.json --out POSE.json          (RTMPose at every frame; 25-55 s a clip)
  run:     hits.py run --points F/reel/points-v1.json --point 00a --pose POSE.json --court COURT --out HITS.json
           (or --dets F/tracks/detections/dets-00.json in place of --pose; --no-sound, --no-pose for tests)
  measure: hits.py measure HITS.json TRUTH.json [HITS TRUTH ...] --out PREFIX     (writes PREFIX.md, PREFIX.json)
  sheet:   hits.py sheet HITS.json --out SHEET.jpg      (a 480x480 crop of the 4K frame round each hitter, not scaled)

The pictures: the far half as a 1920x640 crop of the 4K frame, not scaled (FAR_WIN); the near half as the full
frame scaled to 1920x1080. Sound: 48 kHz.

Constants and why they have their value. "dev" = the truth of points 00a, 00b, 02, 04a and 04b (46 hits); a value
read from the dev clips is fitted to them, and only the held-out points can show how well it carries over.
  FPS 29.97          the frame rate of the clips.
  KP_OK 0.3          a keypoint under this score is a guess of the pose model (the usual cut for RTMPose).
  HOP 2.5 ms         the time step of the sound: 1/13 of a frame, 1/28 of the 0.07 s time goal.
  SOUND 343 m/s      the speed of sound at 20 C (at 30 C it is 349: 1 ms on the 50 ms of a far hit).
  band 1.5-8 kHz     racket on ball has its energy here; voices and steps are lower (spectra of dev hits).
  jump 20 ms / 50 ms a hit sound lasts 10-30 ms; the 50 ms before (5 ms apart) are the noise it is compared with.
  FADE_S 0.3 s       the clips fade the sound in over 0.25 s; the fade made a false onset at 0.045 s.
  J_MIN 4 dB         an onset under 4 dB is as common at a non-hit as at a hit (log-odds table of dev).
  sep 0.08 s         two onsets closer than 80 ms are one sound and its echo from the glass.
  V_LOW 3            torso lengths a second: a player who walks or waits moves the wrist at 1-2; a swing passes 3.
  V_CAND 4           of the 35 dev hits whose hitter's wrists are seen, 34 peak at 4.2 or more (one at 3.3).
  MERGE 0.25 s       the pose model loses the wrist in the fastest frames; that splits one stroke into runs up
                     to 0.25 s apart.
  PAD 0.1 s          the contact sound can come just after the run of fast frames (the wrist lost at contact).
  llr_pose terms     log-odds tables of the 77 strokes of dev clips 0 and 2 (27 hits): peak (pk-6.5)/1.5, length
                     (<0.2 s -1.5, >=0.4 s +1), partner ratio (<0.25 +1, >=0.5 -1.4, not seen -0.5),
                     sound in the stroke (<4 dB -1.2, >=6 dB +0.9). PRIOR -0.6 = ln(27/50).
  J_SOUND 8 dB       a sound alone (no swing seen) under 8 dB was a step or a voice in dev, not a hit.
  J_LOUD 20 dB       a sound over 20 dB was next to the phone in dev (the glass, the net post, a ball sent back):
                     it makes no candidate.
  V_QUIET 3          = V_LOW: a partner under it does not swing; a sure stroke needs the partner under it.
  NAMED seen, partly the track states whose name is proven (`unsure`: the name in the slot is not proven).
  GAP_MIN 0.4 s      the shortest flight of the ball from one end to the other: the shortest dev gaps are
                     0.65-0.77 s; one dev pair is 0.27 s apart.
  GAP_MAX 4.0 s      the longest gap of dev is 3.35 s (a lob off the back glass), with a margin.
  GAP_SOFT 2.7 s, GAP_COST 1.5   only 3 of 41 dev gaps in a rally are over 2.6 s: 1.5 for each second over.
  PAUSE 6 s          between two points the players get the ball (7.3 s and 12.9 s in dev); a rally gap is < 4 s.
  PAUSE_COST -5      = 2 x PHANTOM: inside one point a gap of PAUSE or more hides one hit or more at the same end and
                     two or more between the ends; free (0) it let the decoding skip 3 real hits of point 02.
  SERVE_WIN 0.5 s    the serve time of the clips file was within 0.1 s of the truth serve in dev; 0.5 is a margin.
  SERVE_BONUS 5      the serve candidate must win over any other candidate near the file time (10 less per s off).
  PHANTOM -2.5       a hit put in without a candidate: only when the hits round it are strong (log-odds > 2.5).
  SURE_LLR 1         log-odds of 1 (about 3 to 1), with the partner rule.
  ALONE_LLR 2, ALONE_MIN -1   when the turn order needs a hit of this end here and no other candidate comes
                     within 2 of it, a stroke down to -1 is sure.
  RECV_BACK 6 s      the receivers wait still before the serve: their side is their last place in these 6 s.
  RETURN_MAX 2 s     the returns of dev come 1.00-1.42 s after the serve, the third shots 2.34 s or more after it.
  MATCH_S 0.15 s     the brief: a found hit matches a truth hit within 0.15 s (pass 1 of the measure).
  MATCH2_S 0.65 s    pass 2 of the measure: a found hit up to 0.65 s from a truth hit is that hit at a wrong time
                     (the worst time error of dev is 0.63 s), not a hit of its own.
  TILE 480 px        a crop of the 4K frame: a far player (150-190 px) whole with the racket; a near arm and racket.

A change of one constant at a time on dev (SURE_LLR 0.5/1.5, PHANTOM -1.5/-3.5, GAP_MIN 0.25/0.5, J_SOUND 6/10,
ALONE_MIN -2/0, MERGE 0.15/0.35, V_QUIET 2.5/4, RETURN_MAX 1.5/2.5, PAUSE_COST -2.5) gave no sure hit with the wrong
player and moved the right sure hits by 2 or less.

Known limits
- The near pose runs on the frame scaled to 1920x1080. A near player is 500-1000 px high in 4K and the pose model
  takes a 192x256 picture of each person, so the scale is not expected to change what the model gets, but this is
  not proven equal to 4K.
- Many constants are fitted on the dev clips (above).
- The time of a long stroke can come from the wrong sound (a fake swing just before the real one can take its sound):
  a sure hit can then be the right player but 0.15-0.65 s off.
- A near player whose arm is out of the picture gives no swing (the hit is then a sound alone or put in by the turn
  order, mostly unsure); the last hit of a point is often missed when no hit comes after it.
- Measured on the two held-out points of the first film (34 truth hits, 20 December 2026): no sure hit with the
  wrong player; 14 right and sure within 0.15 s (41 %, the goal is 80 %); 13 right and unsure; 2 sure with a time
  0.25-0.28 s off, and one of the two is a lunge with no contact plus a wall sound; 1 sure hit is a stroke played
  after the point ended. So `sure` is safe for the name of a hitter and for the tall window. It is not good enough
  for a count of strokes or for the exact moment of a replay.
- The second pass of `measure` (0.65 s) can pair a doubled found hit with a truth hit as "late".
- Without sound no hit is sure. A hitter out of sight is never sure.
"""
import os, sys, json, glob, time, shutil, argparse, subprocess

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import court_file                                # noqa: E402

FF = '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'   # has drawtext and zscale; the ffmpeg on PATH when it is not there
if not os.path.exists(FF): FF = shutil.which('ffmpeg') or 'ffmpeg'
W4, H4 = 3840, 2160
FPS = 30000 / 1001
FAR_WIN = (976, 880, 1920, 640)
SR = 48000
HOP = 0.0025
SOUND = 343.0
KP_OK = 0.3


# ---------- the pictures: pose at every frame ----------

def _interp_boxes(T):
    """Track boxes at every clip frame: the track has every second frame; an odd frame takes the mean of its two
    neighbours when both hold the player, else the one that does. -> {player: {n: (box, state)}}."""
    step = T.get('step', 2); out = {p: {} for p in '1234'}
    for f in T['frames']:
        for p, s in f['players'].items():
            if 'box' in s: out[p][f['n']] = (np.array(s['box'], float), s['state'])
    for p in '1234':
        have = dict(out[p])
        for n in have:
            for m in range(n + 1, n + step):
                if m in have: continue
                b2 = have.get(n + step)
                out[p][m] = ((have[n][0] + b2[0]) / 2, have[n][1]) if b2 is not None else have[n]
    return out


def read(path, vf, size, ff=FF):
    cmd = [ff, '-v', 'error', '-nostdin', '-i', path, '-map', '0:v:0', '-vf', vf, '-fps_mode', 'passthrough',
           '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE); n = size[0] * size[1] * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n: break
            yield np.frombuffer(buf, np.uint8).reshape(size[1], size[0], 3)
    finally:
        if p.poll() is None: p.terminate()
        p.stdout.close(); p.wait()


def pose(a):
    if not os.environ.get('HL_HOME'):
        for d in sorted(glob.glob(os.path.expanduser('~/kicksmash-local/*/models/yolox_s.onnx')) + glob.glob(os.path.expanduser('~/kicksmash-local/*/*/models/yolox_s.onnx'))):
            os.environ['HL_HOME'] = os.path.dirname(os.path.dirname(d)); break
    from people import Finder
    f = Finder(); t0 = time.time()
    T = json.load(open(a.tracks)); B = _interp_boxes(T)
    far = set(map(str, T['pair']['far'])); near = set(map(str, T['pair']['near']))
    res = {p: {} for p in '1234'}
    x0, y0, w, h = FAR_WIN
    for n, img in enumerate(read(a.clip, f'crop={w}:{h}:{x0}:{y0}', (w, h))):
        ps = [p for p in far if n in B[p]]
        if not ps: continue
        kp = f.poses(img, np.array([B[p][n][0] - [x0, y0, x0, y0] for p in ps]))
        for p, k in zip(ps, kp):
            k = k.copy(); k[:, 0] += x0; k[:, 1] += y0; res[p][n] = k
    for n, img in enumerate(read(a.clip, 'scale=1920:1080:flags=area', (1920, 1080))):
        ps = [p for p in near if n in B[p]]
        if not ps: continue
        kp = f.poses(img, np.array([B[p][n][0] / 2 for p in ps]))
        for p, k in zip(ps, kp):
            k = k.copy(); k[:, :2] *= 2; res[p][n] = k
    out = {'clip': os.path.abspath(a.clip), 'tracks': os.path.abspath(a.tracks), 'fps': round(FPS, 4),
           'pictures': {'far': f'native 4K crop {w}x{h} at x={x0}, y={y0}, every frame (29.97 a second)',
                        'near': 'full frame scaled to 1920x1080 (area), every frame (29.97 a second)'},
           'boxes': 'the track boxes; an odd frame takes the mean box of its two neighbours',
           'seconds': round(time.time() - t0, 1),
           'players': {p: {str(n): [[round(float(v), 1) for v in q[:2]] + [round(float(q[2]), 2)] for q in k]
                           for n, k in sorted(res[p].items())} for p in '1234'}}
    with open(a.out, 'w') as fh: json.dump(out, fh, allow_nan=False)
    print(a.out, out['seconds'], 's', {p: len(res[p]) for p in res})


# ---------- the players at every frame ----------

def players_at(T, n_frames):
    """-> {p: dict(state[N] str, court[N,2], box[N,4])} at every clip frame (track frames are every second one)."""
    step = T.get('step', 2); out = {}
    for p in '1234':
        st = np.array(['gap'] * n_frames, dtype=object); xy = np.full((n_frames, 2), np.nan); bx = np.full((n_frames, 4), np.nan)
        for f in T['frames']:
            s = f['players'][p]
            for m in range(f['n'], min(f['n'] + step, n_frames)):
                st[m] = s['state']
                if s.get('court'): xy[m] = s['court']
                if s.get('box'): bx[m] = s['box']
        out[p] = {'state': st, 'court': xy, 'box': bx}
    return out


def load_pose(path, n_frames):
    """Pose file of `pose` (every frame) -> {p: kp[N,17,3]} (NaN where none)."""
    P = json.load(open(path))['players']; out = {}
    for p in '1234':
        k = np.full((n_frames, 17, 3), np.nan)
        for n, q in P.get(p, {}).items():
            if int(n) < n_frames: k[int(n)] = q
        out[p] = k
    return out


def load_dets(T, D, n_frames):
    """The stored detections of player_tracks (every second frame) -> {p: kp[N,17,3]} on the frames they have."""
    out = {p: np.full((n_frames, 17, 3), np.nan) for p in '1234'}
    for k, f in enumerate(T['frames']):
        if k >= len(D['near']): break
        dets = D['near'][k] + D['far'][k]
        for p, s in f['players'].items():
            if 'box' not in s or f['n'] >= n_frames: continue
            m = [d for d in dets if np.allclose(d['box'], s['box'], atol=0.15)]
            if m: out[p][f['n']] = m[0]['kps']
    for p in out:   # a frame between two stored frames takes their mean, so that `swing` sees a series at every frame
        k = out[p]
        for n in range(1, n_frames - 1):
            if not np.isfinite(k[n, 0, 0]) and np.isfinite(k[n - 1, 0, 0]) and np.isfinite(k[n + 1, 0, 0]):
                k[n] = (k[n - 1] + k[n + 1]) / 2
    return out


def steady(kp):
    """The wrists (9, 10) of a pose series made steady: where the model names the two wrists the other way round
    than in the frame before, they are swapped back; then each coordinate of each wrist by itself is the median of 3
    frames (one frame of pose noise is gone; a swing, which moves on, stays). NaN where that wrist is weak or the frame
    has no pose; a hidden wrist does not drop the other one."""
    w = kp[:, 9:11].copy()
    w[(w[:, :, 2] < KP_OK) | ~np.isfinite(w[:, :, 2])] = np.nan
    for n in range(1, len(w)):
        a, b = w[n - 1, :, :2], w[n, :, :2]
        if np.isfinite(a).all() and np.isfinite(b).all():
            if np.linalg.norm(b[0] - a[1]) + np.linalg.norm(b[1] - a[0]) < np.linalg.norm(b[0] - a[0]) + np.linalg.norm(b[1] - a[1]):
                w[n] = w[n, ::-1]
    out = np.full((len(w), 2, 2), np.nan)
    for n in range(1, len(w) - 1):
        for i in (0, 1):
            s = w[n - 1:n + 2, i, :2]
            if np.isfinite(s).all(): out[n, i] = np.median(s, 0)
    return out


def swing(kp, span=2, rel=False):
    """Speed of the faster wrist (torso lengths a second) at each frame, from the steady wrists (`steady`) span frames
    before and after. rel: against the middle of the hips (the run or the lunge of the whole body does not count).
    The torso is the median shoulder-to-hip length of the second around. NaN where not seen."""
    N = len(kp); v = np.full(N, np.nan); w = steady(kp)
    sh = kp[:, [5, 6], :2].mean(1); hp = kp[:, [11, 12], :2].mean(1)
    ok_t = (kp[:, [5, 6, 11, 12], 2] >= KP_OK).all(1)
    tor = np.where(ok_t, np.linalg.norm(sh - hp, axis=1), np.nan)
    if rel: w = w - np.where(ok_t[:, None], hp, np.nan)[:, None, :]
    for n in range(span, N - span):
        d = np.linalg.norm(w[n + span] - w[n - span], axis=1)   # each wrist; NaN where it is not seen
        if not np.isfinite(d).any(): continue
        tw = tor[max(0, n - 15):n + 16]; tw = tw[np.isfinite(tw)]
        if len(tw) < 3: continue
        v[n] = np.nanmax(d) / (2 * span / FPS) / np.median(tw)
    return v


# ---------- the sound ----------

FADE_S = 0.3   # the clips fade the sound in over 0.25 s: no onset is taken before 0.3 s


def load_sound(clip):
    """The clip sound, both channels, 48 kHz, or None when the clip has no sound stream."""
    if not os.path.exists(clip): sys.exit(f'{clip}: no such clip')
    cmd = [FF, '-v', 'error', '-nostdin', '-i', clip, '-map', '0:a:0?', '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-']
    r = subprocess.run(cmd, capture_output=True)
    x = np.frombuffer(r.stdout, np.float32)
    if r.returncode != 0 or len(x) < 2: return None
    return x[:len(x) // 2 * 2].reshape(-1, 2)


def onset_series(x):
    """The jump of the 1.5-8 kHz band in 2.5 ms steps: the mean power of the next 20 ms over the mean power of the
    50 ms that end 5 ms before (dB), and the level of the next 20 ms over the median of the second around (dB)."""
    from scipy.signal import butter, sosfiltfilt
    from scipy.ndimage import median_filter
    m = x.mean(1).astype(np.float64)
    if len(m) < int(0.2 * SR):   # too short for the filter and the 50 ms baseline: no onsets
        n = len(m) // int(SR * HOP); z = np.zeros(n)
        return z - 120.0, z.copy(), z.copy()
    y = sosfiltfilt(butter(4, [1500, 8000], 'bandpass', fs=SR, output='sos'), m)
    H = int(SR * HOP); n = len(y) // H
    p = (y[:n * H] ** 2).reshape(n, H).mean(1) + 1e-12
    c = np.r_[0, np.cumsum(p)]
    def mean(a, b):   # mean power of steps [i+a, i+b) for every i, clipped to the clip
        i = np.arange(n); lo = np.clip(i + a, 0, n); hi = np.clip(i + b, 0, n)
        return (c[hi] - c[lo]) / np.maximum(hi - lo, 1)
    A = 10 * np.log10(mean(0, 8) + 1e-12); B = 10 * np.log10(mean(-22, -2) + 1e-12)
    e = 10 * np.log10(p)
    jump = A - B; jump[:22] = 0
    over = A - median_filter(A, int(1.0 / HOP) | 1)
    return e, jump, over


def onsets(e, jump, over, min_jump=4.0, sep=0.08):
    """Sharp sounds: (time of the start, jump dB, level over the second around dB, level dB). The start is the first
    2.5 ms step, at most 10 ms before the highest jump, whose level passes the middle of the jump."""
    from scipy.signal import find_peaks
    pk, _ = find_peaks(np.nan_to_num(jump), height=min_jump, distance=int(sep / HOP))
    res = []
    for k in pk:
        base = e[max(0, k - 22):max(1, k - 2)]; mid = 10 * np.log10(np.mean(10 ** (base / 10))) + jump[k] / 2
        s = k
        for j in range(max(0, k - 4), min(len(e), k + 5)):
            if e[j] >= mid: s = j; break
        if s * HOP < FADE_S: continue
        res.append((s * HOP, float(jump[k]), float(over[k]), float(e[k])))
    return res


# ---------- the ruler ----------

MATCH_S = 0.15    # the brief: a found hit is right when it is within 0.15 s of a truth hit
MATCH2_S = 0.65   # the second pass: a hit up to 0.65 s off is the same hit at a wrong time, not a hit of its own


def match(found, truth, tol=MATCH_S):
    """One-to-one pairs (i found, j truth) within tol seconds, the closest pairs first."""
    pairs = sorted((abs(f['t_clip'] - t['t_clip']), i, j) for i, f in enumerate(found) for j, t in enumerate(truth)
                   if abs(f['t_clip'] - t['t_clip']) <= tol)
    used_f, used_t, out = set(), set(), []
    for d, i, j in pairs:
        if i in used_f or j in used_t: continue
        used_f.add(i); used_t.add(j); out.append((i, j))
    return out


def score_clip(found, truth, not_hits=()):
    """Rows: one for each truth hit and one for each found hit that no truth hit takes. Pass 1 matches within
    MATCH_S (the strict score); pass 2 matches what is left within MATCH2_S, only a found hit and a truth hit of the
    same end, and never a found hit that falls on a `not_hits` entry (within max(unc_s, MATCH_S)). result: 'right'
    (pass 1, right player), 'late' (pass 2, right player: right player, late or early), 'wrong' (either pass, wrong
    player), 'missed', 'extra'. An extra hit on a `not_hits` entry gets `not_hit`."""
    def on_nh(f):
        return [n for n in not_hits if abs(n['t_clip'] - f['t_clip']) <= max(n.get('unc_s') or 0.0, MATCH_S)]
    M1 = match(found, truth, MATCH_S)
    fl = [i for i in range(len(found)) if i not in {i for i, _ in M1} and not on_nh(found[i])]
    tl = [j for j in range(len(truth)) if j not in {j for _, j in M1}]
    M2 = [(i, j) for _, i, j in sorted((abs(found[i]['t_clip'] - truth[j]['t_clip']), i, j) for i in fl for j in tl
                                       if abs(found[i]['t_clip'] - truth[j]['t_clip']) <= MATCH2_S and found[i].get('end') == truth[j].get('end'))]
    used_f, used_t, M2u = set(), set(), []
    for i, j in M2:
        if i in used_f or j in used_t: continue
        used_f.add(i); used_t.add(j); M2u.append((i, j))
    M2 = M2u
    by_t = {j: (i, 1) for i, j in M1} | {j: (i, 2) for i, j in M2}
    rows = []
    for j, t in enumerate(truth):
        r = {'t_truth': t['t_clip'], 'player_truth': t['player'], 'end': t.get('end'), 'seen': t.get('seen'), 'kind': t.get('kind')}
        if j in by_t:
            i, ps = by_t[j]; f = found[i]; ok = f['player'] == t['player']
            r.update(t_found=f['t_clip'], player_found=f['player'], state=f['state'], alt=f.get('alt'), dt=round(f['t_clip'] - t['t_clip'], 3),
                     match_pass=ps, result='wrong' if not ok else ('right' if ps == 1 else 'late'))
        else:
            r.update(result='missed')
        rows.append(r)
    taken = {i for i, _ in M1} | {i for i, _ in M2}
    for i, f in enumerate(found):
        if i in taken: continue
        r = {'t_found': f['t_clip'], 'player_found': f['player'], 'state': f['state'], 'end': f.get('end'), 'seen': None, 'result': 'extra'}
        nh = on_nh(f)
        if nh: r['not_hit'] = f"{nh[0].get('what')} at {nh[0]['t_clip']}"
        rows.append(r)
    return rows


COLS = ('truth', 'right sure', 'right unsure', 'late sure', 'late unsure', 'wrong sure', 'wrong unsure', 'missed',
        'extra sure', 'extra unsure', 'extra on not_hits', 'sure over 0.15 s', 'median |dt|', 'max |dt|',
        'median |dt| all', 'max |dt| all')
COL_NOTE = ('"late": the right player, 0.15-0.65 s from the truth hit (pass 2). "wrong": the wrong player in either pass. '
            '"extra": no truth hit of the same end within 0.65 s. "extra on not_hits": extra hits on a `not_hits` entry of the truth. '
            '"sure over 0.15 s": sure hits matched only in pass 2 (late or wrong). "median/max |dt|": pass 1 only; '
            '"all": pass 1 and pass 2 together (not censored at 0.15 s).')


def summarize(rows):
    c = {k: 0 for k in COLS[:-4]}; d1 = []; d2 = []
    for r in rows:
        if r['result'] != 'extra': c['truth'] += 1
        if r['result'] in ('right', 'late', 'wrong'):
            c[f"{r['result']} {r['state']}"] += 1; d2.append(abs(r['dt']))
            if r['match_pass'] == 1: d1.append(abs(r['dt']))
            elif r['state'] == 'sure': c['sure over 0.15 s'] += 1
        elif r['result'] == 'missed': c['missed'] += 1
        else:
            c[f"extra {r['state']}"] += 1
            if r.get('not_hit'): c['extra on not_hits'] += 1
    for k, d in (('', d1), (' all', d2)):
        c[f'median |dt|{k}'] = round(float(np.median(d)), 3) if d else None
        c[f'max |dt|{k}'] = round(float(max(d)), 3) if d else None
    return c


def goals(c):
    n = max(c['truth'], 1)
    return {'no sure hit with the wrong player (both passes)': c['wrong sure'] == 0,
            'no sure hit with a time error over 0.15 s': c['sure over 0.15 s'] == 0,
            'right player (sure or unsure) >= 90 %': (c['right sure'] + c['right unsure']) / n >= 0.9,
            'right player sure >= 80 %': c['right sure'] / n >= 0.8,
            'extra sure <= 1 per 10 truth hits': c['extra sure'] <= c['truth'] / 10,
            'median time error <= 0.07 s': c['median |dt|'] is not None and c['median |dt|'] <= 0.07}


def measure(a):
    """measure HITS TRUTH [HITS TRUTH ...] --out PREFIX: the table per clip or point, per end, per kind of truth
    (contact or inferred), and in total; writes PREFIX.md and PREFIX.json."""
    if len(a.files) % 2: sys.exit('give pairs: HITS TRUTH [HITS TRUTH ...]')
    allrows = []; per = {}
    for hf, tf in zip(a.files[::2], a.files[1::2]):
        with open(hf) as fh: H = json.load(fh)
        with open(tf) as fh: T = json.load(fh)
        name = os.path.basename(tf).replace('.json', '')
        rows = score_clip(H['hits'], T['hits'], T.get('not_hits', []))
        for r in rows: r['clip'] = name
        per[name] = rows; allrows += rows
    def block(title, rows):
        out = [f'### {title}', '', '| part | ' + ' | '.join(COLS) + ' |', '|---' * (len(COLS) + 1) + '|']
        parts = [('all', rows), ('near', [r for r in rows if r.get('end') == 'near']), ('far', [r for r in rows if r.get('end') == 'far']),
                 ('truth contact', [r for r in rows if r.get('seen') == 'contact']), ('truth inferred', [r for r in rows if r.get('seen') == 'inferred'])]
        S = {}
        for k, rs in parts:
            s = summarize(rs); S[k] = s
            out.append(f'| {k} | ' + ' | '.join('-' if s[c] is None else str(s[c]) for c in COLS) + ' |')
        return out, S
    L = [f'# Hits against the truth ({a.label})' if a.label else '# Hits against the truth', '',
         f'Pass 1 matches a found hit to a truth hit within {MATCH_S} s, pass 2 matches what is left within {MATCH2_S} s (one to one,',
         'the closest first). ' + COL_NOTE + ' "extra" rows have no truth hit, so their end is the end the tool said; near and far',
         'of the other rows are the truth ends. Truth "contact" and "inferred" is the `seen` field of the truth.', '']
    res = {'match_s': MATCH_S, 'match2_s': MATCH2_S, 'clips': {}, 'rows': allrows}
    for name, rows in per.items():
        b, S = block(name, rows); L += b + ['']; res['clips'][name] = S
    b, S = block('total', allrows); L += b + ['']; res['total'] = S
    G = goals(S['all']); res['goals'] = G
    L += ['## Goals (total)', ''] + [f"- {k}: {'yes' if v else 'NO'}" for k, v in G.items()] + ['', '## Every error', '']
    for r in allrows:
        if r['result'] == 'right' and r['state'] == 'sure': continue
        L.append(f"- {r['clip']}: {r['result']} {r.get('state', '')}: truth t={r.get('t_truth')} p{r.get('player_truth')} "
                 f"({r.get('end')}, {r.get('seen')}), found t={r.get('t_found')} p{r.get('player_found')} alt={r.get('alt')}"
                 + (f", on a not_hit: {r['not_hit']}" if r.get('not_hit') else ''))
    with open(f'{a.out}.md', 'w') as fh: fh.write('\n'.join(L) + '\n')
    with open(f'{a.out}.json', 'w') as fh: json.dump(res, fh, indent=1, allow_nan=False)
    print('\n'.join(L))


# ---------- evidence at each moment ----------

def end_of(T):
    return {str(p): 'near' for p in T['pair']['near']} | {str(p): 'far' for p in T['pair']['far']}


def delay(xy, cam):
    """Seconds the sound of a hit at court place xy (metres) needs to reach the phone (contact 1.0 m up)."""
    if xy is None or not np.isfinite(xy).all() or not np.isfinite(np.asarray(cam, float)).all(): return None
    return float(np.sqrt((xy[0] - cam[0]) ** 2 + (xy[1] - cam[1]) ** 2 + (1.0 - cam[2]) ** 2) / SOUND)


# ---------- the sheet: a 4K crop of each hitter ----------

TILE = 480   # px of the 4K frame, not scaled: a far player (150-190 px) whole with his racket, a near player's arm and racket


def sheet(a):
    """For each found hit, a TILExTILE crop of the 4K frame at the hit (not scaled), round the hitter's faster wrist
    (else the top third of the box), with the hit number, the player and the state. One ffmpeg at a time."""
    import cv2
    H = json.load(open(a.hits)); T = json.load(open(H['tracks'])); N = T['n_frames_in']
    PL = players_at(T, N); K = load_pose(H['pose'], N) if H.get('pose') else None
    tiles_ = []
    for k, h in enumerate(H['hits']):
        n = min(N - 1, max(0, int(round(h['t_clip'] * FPS)))); p = str(h['player'])
        c = None
        if K is not None and np.isfinite(K[p][n, 9:11, :2]).all():
            w = K[p][n, 9:11]; c = w[int(np.argmax(w[:, 2])), :2] if w[:, 2].max() >= KP_OK else None
            if n >= 2 and np.isfinite(K[p][n - 2, 9:11, :2]).all():   # the wrist that moved more
                c = w[int(np.argmax(np.linalg.norm(w[:, :2] - K[p][n - 2, 9:11, :2], axis=1))), :2]
        b = PL[p]['box'][n]
        if c is None and np.isfinite(b).all(): c = ((b[0] + b[2]) / 2, b[1] + (b[3] - b[1]) / 3)
        if c is None:
            img = np.zeros((TILE, TILE, 3), np.uint8); note = 'not in the picture'
        else:
            x = int(min(max(c[0] - TILE / 2, 0), W4 - TILE)); y = int(min(max(c[1] - TILE / 2, 0), H4 - TILE))
            cmd = [FF, '-v', 'error', '-nostdin', '-ss', f'{n / FPS:.4f}', '-i', H['clip'], '-frames:v', '1',
                   '-vf', f'crop={TILE}:{TILE}:{x}:{y}', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
            raw = subprocess.run(cmd, capture_output=True).stdout
            img = np.frombuffer(raw, np.uint8).reshape(TILE, TILE, 3).copy() if len(raw) == TILE * TILE * 3 else np.zeros((TILE, TILE, 3), np.uint8)
            note = ''
        col = (0, 220, 0) if h['state'] == 'sure' else (0, 200, 255)
        cv2.rectangle(img, (0, 0), (TILE, 46), (0, 0, 0), -1)
        cv2.putText(img, f"#{k + 1} P{h['player']} {h['state']}{' alt P' + str(h['alt']) if h.get('alt') else ''}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.62, col, 2)
        cv2.putText(img, f"clip {h['t_clip']:.2f}s film {h['t_film']:.2f}s {h['end']} {note}", (6, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        tiles_.append(img)
    if not tiles_: sys.exit(f'{a.hits}: no hits, no sheet')
    cols = 6
    while len(tiles_) % cols: tiles_.append(np.zeros((TILE, TILE, 3), np.uint8))
    rows = [np.hstack(tiles_[i:i + cols]) for i in range(0, len(tiles_), cols)]
    cv2.imwrite(a.out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(a.out, len(H['hits']), 'hits')


# ---------- candidates, the order of play, the hitter ----------

V_LOW = 3.0
V_CAND = 4.0
MERGE = 0.25
PAD = 0.1
J_MIN = 4.0
J_SOUND = 8.0
J_LOUD = 20.0
V_QUIET = 3.0
GAP_MIN, GAP_MAX = 0.4, 4.0
GAP_SOFT, GAP_COST = 2.7, 1.5
PAUSE = 6.0
PAUSE_COST = -5.0
SERVE_WIN = 0.5
SERVE_BONUS = 5.0
PHANTOM = -2.5
SURE_LLR = 1.0
ALONE_LLR = 2.0
ALONE_MIN = -1.0
RECV_BACK = 6.0
RETURN_MAX = 2.0
PRIOR = -0.6
NAMED = ('seen', 'partly')   # track states whose name is proven (unsure: the name in the slot is not proven)


def llr_pose(pk, dur, r, j):
    """Log-odds that a swing is a stroke (see the constants table in the header)."""
    s = PRIOR + float(np.clip((pk - 6.5) / 1.5, -1.5, 3.0))
    s += -1.5 if dur < 0.2 else (0.0 if dur < 0.4 else 1.0)
    s += -0.5 if r is None else (1.0 if r < 0.25 else (0.0 if r < 0.5 else -1.4))
    s += -1.2 if j < J_MIN else (0.1 if j < 6 else 0.9)
    return s


def gap_cost(g):
    """A long time between two hits is rare (a lob that comes off the back glass): GAP_COST for each second over GAP_SOFT."""
    return max(0.0, g - GAP_SOFT) * GAP_COST


def llr_sound(j):
    """Log-odds that a sharp sound with no swing seen is a hit of an end whose hitter is not seen: from -0.5 at
    J_SOUND to +0.5 at 12 dB. A sound louder than J_LOUD makes no candidate (see `candidates`)."""
    return -0.5 + (min(j, 12.0) - J_SOUND) / 4


class Rally:
    """All evidence of one point (one entry of the points file) at every frame, and the hits from it."""
    def __init__(self, T, K, sound, cam, entry):
        self.N = N = T['n_frames_in']; self.PL = players_at(T, N)
        self.end = end_of(T); self.cam = cam; self.entry = entry
        self.mate = {p: [q for q in self.end if q != p and self.end[q] == self.end[p]][0] for p in self.end}
        self.v = {p: swing(K[p], 2, rel=True) for p in '1234'}
        self.has_sound = sound is not None
        self.on = onsets(*onset_series(sound), J_MIN) if sound is not None else []
        self.gaps = []

    def window(self):
        """[serve_t, dead_t] of the entry in clip seconds."""
        off = self.entry['film_offset']
        return self.entry['serve_t'] - off, self.entry['dead_t'] - off

    def n_of(self, t):
        if not np.isfinite(t): raise ValueError(f'time {t} is not finite')
        return int(min(self.N - 1, max(0, round(t * FPS))))

    def states(self, p, a, b):
        return set(self.PL[p]['state'][self.n_of(a):self.n_of(b) + 1])

    def named(self, p, a, b):
        """The tracks name p with a proven name (seen or partly) at every frame of [a, b]."""
        s = self.states(p, a, b); return bool(s) and s <= set(NAMED)

    def seen(self, p, a, b):
        """p is seen whole (not cut by the edge, not unsure) at every frame of [a, b]."""
        return self.states(p, a, b) == {'seen'}

    def delay_p(self, p, t):
        d = delay(self.PL[p]['court'][self.n_of(t)], self.cam)
        return d if d is not None else self.delay_end(self.end[p], t)

    def delay_end(self, end, t):
        ds = [delay(self.PL[p]['court'][self.n_of(t)], self.cam) for p in self.end if self.end[p] == end]
        ds = [d for d in ds if d is not None]
        if ds: return float(np.mean(ds))
        return 4.0 / SOUND if end == 'near' else 16.0 / SOUND

    def vmax(self, p, a, b):
        """Highest swing of p in [a, b] s, or None when p's wrists are seen in fewer than 3 frames of it."""
        seg = self.v[p][self.n_of(a):self.n_of(b) + 1]
        return float(np.nanmax(seg)) if np.isfinite(seg).sum() >= 3 else None

    def humps(self, p):
        """Runs of frames with the swing at V_LOW or more (holes of up to 2 frames bridged): (start, end, peak, centroid);
        the centroid is the middle of the run when no frame is over V_LOW."""
        v = self.v[p]; N = len(v); out = []; n = 0
        while n < N:
            if not (np.isfinite(v[n]) and v[n] >= V_LOW): n += 1; continue
            a = b = n; miss = 0; m = n + 1
            while m < N and miss <= 2:
                if np.isfinite(v[m]) and v[m] >= V_LOW: b = m; miss = 0
                else: miss += 1
                m += 1
            seg = v[a:b + 1]; w = np.where(np.isfinite(seg), np.maximum(seg - V_LOW, 0), 0)
            cen = (np.arange(a, b + 1) * w).sum() / w.sum() if w.sum() > 0 else (a + b) / 2
            out.append((a / FPS, b / FPS, float(np.nanmax(seg)), float(cen / FPS)))
            n = b + 1
        return out

    def strokes(self, p):
        """The swings of p as strokes: runs MERGE or less apart are one (the pose model loses the wrist in the
        fastest frames, which splits a stroke); the time is the centroid of the runs weighted by their peaks."""
        groups = []
        for h in self.humps(p):
            if groups and h[0] - groups[-1][-1][1] <= MERGE: groups[-1].append(h)
            else: groups.append([h])
        out = []
        for g in groups:
            pk = max(h[2] for h in g)
            if pk < V_CAND: continue
            out.append({'a': g[0][0], 'b': g[-1][1], 'pk': pk, 't': sum(h[3] * h[2] for h in g) / sum(h[2] for h in g)})
        return out

    def sound_in(self, d, a, b):
        """The highest jump (dB) of the onsets whose time less d is in [a, b]; 0 when none."""
        js = [o[1] for o in self.on if a <= o[0] - d <= b]
        return max(js) if js else 0.0

    def candidates(self):
        """Strokes of each player (pose), and sharp sounds of an end whose hitter cannot be seen (sound), inside the
        window of the entry (the serve may be up to SERVE_WIN before serve_t)."""
        t0, t1 = self.window(); lo = t0 - SERVE_WIN
        C = []
        for p in '1234':
            q = self.mate[p]
            for s in self.strokes(p):
                if not lo <= s['t'] <= t1: continue
                a, b = s['a'] - PAD, s['b'] + PAD; d = self.delay_p(p, s['t'])
                vq = self.vmax(q, a, b); r = None if vq is None else vq / s['pk']
                j = self.sound_in(d, a, b); dur = s['b'] - s['a']
                ons = [o for o in self.on if a <= o[0] - d <= b]     # the sound in the stroke nearest its centroid times it
                o = min(ons, key=lambda o: abs(o[0] - d - s['t'])) if ons else None
                t = o[0] - d if o else s['t']
                C.append({'end': self.end[p], 'p': p, 'how': 'pose', 't': t, 'llr': llr_pose(s['pk'], dur, r, j),
                          'swing': {'peak': round(s['pk'], 2), 'from': round(s['a'], 3), 'to': round(s['b'], 3), 'partner_peak': None if vq is None else round(vq, 2)},
                          'sound': {'t': round(o[0], 4), 'jump_db': round(o[1], 1), 'delay_s': round(d, 3), 'highest_jump_db': round(j, 1)} if o else None,
                          't_pose': round(s['t'], 3),
                          't_last_sound': round(max(o[0] for o in ons) - d, 4) if ons else None})
        strokes = [c for c in C if c['llr'] > 0]
        for o in self.on:
            if o[1] < J_SOUND or o[1] > J_LOUD: continue   # too soft for a racket, or next to the phone
            for end in ('near', 'far'):
                d = self.delay_end(end, o[0]); t = o[0] - d
                if not lo <= t <= t1: continue
                if any(c['end'] != end and c['swing']['from'] - PAD <= o[0] - (c['sound'] or {}).get('delay_s', d) <= c['swing']['to'] + PAD
                       for c in strokes): continue   # one sound is one event: a stroke at the other end explains it
                ps = [p for p in self.end if self.end[p] == end]
                a, b = t - 0.35, t + 0.25
                vs = {p: self.vmax(p, a, b) for p in ps}
                if any(v is not None and v >= V_CAND for v in vs.values()): continue   # a swing is seen: the pose candidate holds it
                if all(v is not None for v in vs.values()): continue                    # both seen and quiet: not this end
                C.append({'end': end, 'p': None, 'how': 'sound', 't': t, 'llr': llr_sound(o[1]),
                          'seen_quiet': [p for p in ps if vs[p] is not None and vs[p] < V_QUIET and self.seen(p, a, b)], 'swing': None,
                          'sound': {'t': round(o[0], 4), 'jump_db': round(o[1], 1), 'delay_s': round(d, 3)}})
        return sorted(C, key=lambda c: c['t'])

    def decode(self, C):
        """The order of play (the best sum of log-odds): hits alternate between the ends, GAP_MIN..GAP_MAX apart; the
        first is the serve of the entry (the server, near its time, else the entry's own time); a hit that no
        candidate shows costs PHANTOM. A gap of PAUSE or more can be crossed (PAUSE_COST), but it is no new serve:
        the hits after it are unsure (see `assign`)."""
        t0, t1 = self.window(); s_end = self.entry['server_end']; server = str(self.entry['server'])
        file_serve = {'end': s_end, 'p': server, 'how': 'file', 't': t0, 'sound': None, 'llr': 0.0, 'swing': None}
        C = [c for c in C if t0 - SERVE_WIN <= c['t'] <= t1] + [file_serve]
        C.sort(key=lambda c: c['t'])
        n = len(C); best = [-1e9] * n; prev = [None] * n
        for i, c in enumerate(C):
            dt = abs(c['t'] - t0)
            if c['end'] == s_end and dt <= SERVE_WIN and (c['how'] == 'file' or c['p'] == server or (c['how'] == 'sound' and server not in c['seen_quiet'])):
                best[i] = c['llr'] + SERVE_BONUS - 10 * dt; prev[i] = ('serve', None)
            for j in range(i):
                if best[j] <= -1e8: continue
                g = c['t'] - C[j]['t']
                if g >= PAUSE:   # first: a gap of PAUSE or more is a pause, also at the same end (no phantom hides it)
                    cand = (best[j] + c['llr'] + PAUSE_COST, ('pause', j))
                elif C[j]['end'] != c['end'] and GAP_MIN <= g <= GAP_MAX:
                    cand = (best[j] + c['llr'] - gap_cost(g), ('hit', j))
                elif C[j]['end'] == c['end'] and 2 * GAP_MIN <= g <= 2 * GAP_MAX:
                    cand = (best[j] + c['llr'] + PHANTOM - gap_cost(g / 2), ('phantom', j))
                else:
                    continue
                if cand[0] > best[i]: best[i], prev[i] = cand
        ok = [i for i in range(n) if best[i] > -1e8]
        if not ok: return []
        i = max(ok, key=lambda i: best[i]); seq = []
        while i is not None:
            how, j = prev[i]; seq.append((C[i], how)); i = j
        return seq[::-1]

    def side_of(self, p, t, back=1.5):
        """-1 or +1: the side of the centre line (x 5 m) where p stood last in the back seconds up to t, from frames
        where the tracks name p with a proven name; 0 unknown."""
        a, b = self.n_of(t - back), self.n_of(t) + 1
        ok = np.isin(self.PL[p]['state'][a:b], NAMED)
        xs = self.PL[p]['court'][a:b, 0][ok]; xs = xs[np.isfinite(xs)]
        if not len(xs) or abs(xs[-1] - 5.0) < 0.5: return 0
        return 1 if xs[-1] > 5.0 else -1

    def alone(self, seq, k, C):
        """Whether seq[k] is the only candidate of its end between the hits before and after it (GAP_MIN inside
        them) that comes near its log-odds (within ALONE_LLR): the turn order then says there is a hit of this end
        there, and no other candidate can be it."""
        c = seq[k][0]
        lo = seq[k - 1][0]['t'] + GAP_MIN if k > 0 and seq[k][1] == 'hit' else c['t'] - GAP_MAX
        hi = seq[k + 1][0]['t'] - GAP_MIN if k + 1 < len(seq) and seq[k + 1][1] == 'hit' else c['t'] + GAP_MAX
        return not any(o is not c and o['end'] == c['end'] and lo <= o['t'] <= hi and o['llr'] > c['llr'] - ALONE_LLR
                       and abs(o['t'] - c['t']) > MATCH_S for o in C)

    def receiver(self, sc, end):
        """The player of `end` on the diagonal of the server of the serve candidate sc (the serve goes cross court),
        or None when the sides are not known: the server's side at the serve, the receivers' last sides in the
        RECV_BACK seconds before it, on opposite sides of the centre line (frames with a proven name only)."""
        server = sc['p'] or str(self.entry['server'])
        ss = self.side_of(server, sc['t'])
        ps = sorted(p for p in self.end if self.end[p] == end)
        sides = {p: self.side_of(p, sc['t'], RECV_BACK) for p in ps}
        diag = [p for p in ps if ss and sides[p] == -ss]
        if len(diag) == 1 and sides[self.mate[diag[0]]] == ss: return diag[0]
        return None

    def assign(self, seq, C=()):
        """The hitter of each hit of the order of play, sure or unsure."""
        hits = []; serve = None; paused = False; self.gaps = []
        for k, (c, how) in enumerate(seq):
            if how == 'phantom':
                prev_c = seq[k - 1][0]; other = 'far' if c['end'] == 'near' else 'near'
                ps = sorted(p for p in self.end if self.end[p] == other)
                lo, hi = prev_c['t'] + GAP_MIN, c['t'] - GAP_MIN; mid = (prev_c['t'] + c['t']) / 2
                d = self.delay_end(other, mid)
                ons = [o[0] - d for o in self.on if lo <= o[0] - d <= hi]
                t = min(ons, key=lambda u: abs(u - mid)) if ons else mid
                seen = [p for p in ps if self.vmax(p, t - 0.35, t + 0.25) is not None and self.seen(p, t - 0.35, t + 0.25)]
                p = [q for q in ps if q not in seen][0] if len(seen) == 1 else ps[0]
                if serve and len(hits) == 1: p = self.receiver(serve, other) or p
                hits.append({'t': t, 'end': other, 'player': p, 'state': 'unsure', 'alt': self.mate[p],
                             'why': 'turn order: the other end must hit between; no stroke is seen (time: the sound nearest the middle)', 'cand': None})
            if how == 'pause':
                paused = True
                self.gaps.append({'from_t_clip': round(seq[k - 1][0]['t'], 3), 'to_t_clip': round(c['t'], 3), 'gap_s': round(c['t'] - seq[k - 1][0]['t'], 3)})
            if how == 'serve': serve = c
            h = self.hitter(c, how, serve, len(hits), self.alone(seq, k, C) if C else False)
            if paused and h['state'] == 'sure':
                h.update(state='unsure', alt=self.mate[h['player']],
                         why=h['why'] + f'; but after a gap of {PAUSE} s or more with no hit (the entry may hold more than one point), so unsure')
            if not self.has_sound and h['state'] == 'sure':
                h.update(state='unsure', alt=self.mate[h['player']], why=h['why'] + '; but there is no sound, so unsure')
            hits.append(h)
        return hits

    def serve_hit(self, c):
        """The serve: the server of the entry. Sure only when the server's own swing is seen near serve_t (a pose
        candidate of the server), the tracks prove the names of the server and the partner over the window, and the
        partner does not swing at V_CAND or more."""
        e = self.entry['server_end']; p = str(self.entry['server']); q = self.mate[p]; t = c['t']
        a, b = (c['swing']['from'] - PAD, c['swing']['to'] + PAD) if c['how'] == 'pose' else (t - 0.5, t + 0.3)
        vq = self.vmax(q, a, b)
        checks = {f'the server P{p} is on the {e} end': self.end.get(p) == e,
                  f'the swing of the server P{p} is seen at the serve (a pose candidate of P{p})': c['how'] == 'pose' and c['p'] == p,
                  f'the tracks prove the name of P{p} over the window': self.named(p, a, b),
                  f'the tracks prove the name of the partner P{q} over the window': self.named(q, a, b),
                  f'the partner P{q} does not swing at {V_CAND} or more': vq is None or vq < V_CAND}
        failed = [k for k, v in checks.items() if not v]
        out = {'t': t, 'end': e, 'player': p, 'cand': c}
        if failed:
            return out | {'state': 'unsure', 'alt': q, 'why': 'the serve: the server of the points file; failed: ' + '; '.join(failed)}
        return out | {'state': 'sure', 'alt': None, 'why': 'the serve: the server of the points file; ' + '; '.join(checks)}

    def sure_cand(self, c, alone):
        """The stroke is a hit for sure: log-odds of SURE_LLR or more, or the only candidate of its turn with log-odds
        of ALONE_MIN or more."""
        return c['llr'] >= SURE_LLR or (alone and c['llr'] >= ALONE_MIN)

    def span(self, c):
        if c['how'] == 'pose': return c['swing']['from'] - PAD, c['swing']['to'] + PAD
        return c['t'] - 0.35, c['t'] + 0.25

    def return_hit(self, c, sc):
        """The return of serve (the second hit, at most RETURN_MAX after the serve) goes to the receiver on the
        diagonal. The rule never makes a hit sure and never names a player who did not swing: a stroke of the receiver
        is judged as any stroke (None here); a stroke of the receiver's partner, or a sound, is unsure."""
        if c['t'] - sc['t'] > RETURN_MAX: return None
        e = c['end']; p = self.receiver(sc, e)
        if not p or (c['how'] == 'pose' and c['p'] == p): return None
        q = self.mate[p]; why = f'the return of serve: the receiver on the diagonal of the server is P{p}'
        out = {'t': c['t'], 'end': e, 'state': 'unsure', 'cand': c}
        if c['how'] == 'pose':
            return out | {'player': c['p'], 'alt': p, 'why': why + f', but the swing is of P{c["p"]}: unsure'}
        return out | {'player': p, 'alt': q, 'why': why + '; the sound alone does not show the hitter: unsure'}

    def hitter(self, c, how, serve, k, alone=False):
        """A hit is sure only when the named player's own swing is seen: a pose candidate of that player that is a
        sure stroke, with the name proven by the tracks over the stroke, and the partner seen whole over the stroke
        with a peak under V_QUIET and under half of the hitter's. Nothing else makes a sure hit."""
        e = c['end']; ps = sorted(p for p in self.end if self.end[p] == e)
        if how == 'serve' and c.get('t_last_sound') is not None:
            c = dict(c, t=c['t_last_sound'])   # a server bounces the ball before the serve: the last sound of the stroke
        if how == 'serve': return self.serve_hit(c)
        def out(p, state, why, alt=None):
            return {'t': c['t'], 'end': e, 'player': p, 'state': state, 'alt': alt if state == 'unsure' else None, 'why': why, 'cand': c}
        if serve is not None and k == 1 and how == 'hit':
            r = self.return_hit(c, serve)
            if r: return r
        a, b = self.span(c)
        if c['how'] == 'pose':
            p = c['p']; q = self.mate[p]; sw = c['swing']; pp = sw['partner_peak']
            whole = pp is not None and self.seen(q, a, b)
            checks = {f"stroke log-odds {c['llr']:.2f} (sure: >= {SURE_LLR}, or >= {ALONE_MIN} when the only candidate of its turn)": self.sure_cand(c, alone),
                      f'P{p} named by the tracks (seen or partly) over the stroke': self.named(p, a, b),
                      f'partner P{q} seen whole over the stroke': whole,
                      f"partner peak {'-' if pp is None else f'{pp:.1f}'} < {V_QUIET} and < half of {sw['peak']:.1f}": whole and pp < V_QUIET and pp / sw['peak'] < 0.5}
            failed = [k_ for k_, v in checks.items() if not v]
            if not failed: return out(p, 'sure', 'a stroke: ' + '; '.join(checks))
            return out(p, 'unsure', 'a swing, not decisive: failed: ' + '; '.join(failed), q)
        quiet = c.get('seen_quiet', [])
        if len(quiet) == 1:   # naming by elimination is a guess: never sure
            p = self.mate[quiet[0]]
            return out(p, 'unsure', f"the sound ({c['sound']['jump_db']} dB); partner P{quiet[0]} seen whole and quiet, so probably the "
                                    f"player out of sight (a sound alone is never sure)", quiet[0])
        return out(ps[0], 'unsure', 'the sound; the hitter is not seen', ps[1])


def check_entry(entry, T):
    """What is wrong with an entry of the points file (with its tracks), or None."""
    if str(entry.get('server')) not in ('1', '2', '3', '4'): return f"server {entry.get('server')!r} is not a player 1 to 4"
    if entry.get('server_end') not in ('near', 'far'): return f"server_end {entry.get('server_end')!r} is not near or far"
    if not all(np.isfinite(float(entry[k])) for k in ('serve_t', 'dead_t', 'film_offset')): return 'serve_t, dead_t or film_offset_s is not finite'
    if entry['dead_t'] <= entry['serve_t']: return 'dead_t is not after serve_t'
    if end_of(T).get(str(entry['server'])) != entry['server_end']:
        return f"the tracks put player {entry['server']} on the {end_of(T).get(str(entry['server']))} end, not on the {entry['server_end']} end"
    return None


def run(a):
    with open(a.points) as fh: P = json.load(fh)
    E = {e['point']: e for e in P['points']}
    if a.point not in E: sys.exit(f"{a.points}: no point {a.point!r} (there are {', '.join(E)})")
    e = E[a.point]; base = os.path.dirname(os.path.dirname(os.path.abspath(a.points)))
    tracks = a.tracks or os.path.join(base, e['tracks'])
    with open(tracks) as fh: T = json.load(fh)
    N = T['n_frames_in']; clip = os.path.join(base, e['clip'])
    entry = {k: e[k] for k in ('serve_t', 'dead_t', 'server', 'server_end')} | {'film_offset': e['film_offset_s']}
    bad = check_entry(entry, T)
    if bad: sys.exit(f'{a.points}, point {a.point}: {bad}')
    warnings = []
    if a.no_pose:
        K = {p: np.full((N, 17, 3), np.nan) for p in '1234'}; kp_src = 'none (--no-pose)'
    elif a.pose:
        K = load_pose(a.pose, N); kp_src = f'{a.pose} (pose at every frame, 29.97 a second)'
    elif a.dets:
        with open(a.dets) as fh: K = load_dets(T, json.load(fh), N)
        kp_src = f'{a.dets} (stored detections, every second frame)'
    else:
        sys.exit('give --pose POSE.json, --dets DETS.json or --no-pose')
    cam = court_file.load_court(a.court)['camera']['C']         # the phone's place: a turn does not change it
    if not np.isfinite(np.asarray(cam, float)).all() or len(cam) != 3: sys.exit(f'{a.court}: the camera position {cam} is not three finite numbers')
    sound = None
    if not a.no_sound:
        sound = load_sound(clip)
        if sound is None: warnings.append('the clip has no sound stream: every hit is unsure')
    else:
        warnings.append('--no-sound: every hit is unsure')
    off = e['film_offset_s']; H = []; gaps = []
    if N > 0:
        R = Rally(T, K, sound, cam, entry)
        C = R.candidates(); seq = R.decode(C); H = R.assign(seq, C); gaps = R.gaps
    else:
        warnings.append('the tracks hold no frame: no hit')
    if gaps: warnings.append(f'{len(gaps)} gap(s) of {PAUSE} s or more with no hit: the entry may hold more than one point; the hits after a gap are unsure')
    out = []
    for h in H:
        cd = h['cand'] or {}
        out.append({'t_clip': round(h['t'], 3), 't_film': round(h['t'] + off, 3), 'player': int(h['player']), 'end': h['end'],
                    'state': h['state'], 'alt': int(h['alt']) if h['alt'] else None, 'why': h['why'],
                    'evidence': {'how': cd.get('how', 'turn order'), 'log_odds': round(cd['llr'], 2) if 'llr' in cd else None,
                                 'swing': cd.get('swing'), 'sound': cd.get('sound')}})
    serve = out[0] if out else None
    res = {'point': a.point, 'clip': clip, 'tracks': os.path.abspath(tracks), 'pose': os.path.abspath(a.pose) if a.pose and not a.no_pose else None,
           'keypoints': kp_src, 'sound': 'the clip sound, both channels mixed, 48 kHz' if sound is not None else None,
           'film_offset_s': off, 'window_t_clip': [round(e['serve_t'] - off, 3), round(e['dead_t'] - off, 3)],
           'serve': {'t_clip': serve['t_clip'], 'player': serve['player'], 'state': serve['state']} if serve else None,
           'server_file': e['server'], 'n_hits': len(out), 'n_sure': sum(h['state'] == 'sure' for h in out),
           'long_gaps': gaps, 'warnings': warnings, 'hits': out}
    with open(a.out, 'w') as fh: json.dump(res, fh, indent=1, allow_nan=False)
    print(f"{a.out}: {len(out)} hits, {res['n_sure']} sure" + (f"; warnings: {'; '.join(warnings)}" if warnings else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0]); sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('pose'); p.add_argument('clip'); p.add_argument('tracks'); p.add_argument('--out', required=True)
    r = sub.add_parser('run'); r.add_argument('--points', required=True); r.add_argument('--point', required=True)
    r.add_argument('--tracks', default='', help='the tracks file (default: the one of the entry)')
    r.add_argument('--pose', default=''); r.add_argument('--dets', default=''); r.add_argument('--out', required=True)
    r.add_argument('--court', required=True, help='court.json with camera.C, the place of the phone in court metres')
    r.add_argument('--no-sound', action='store_true'); r.add_argument('--no-pose', action='store_true')
    m = sub.add_parser('measure'); m.add_argument('files', nargs='+'); m.add_argument('--out', required=True); m.add_argument('--label', default='')
    s = sub.add_parser('sheet'); s.add_argument('hits'); s.add_argument('--out', required=True)
    a = ap.parse_args()
    {'pose': pose, 'run': run, 'measure': measure, 'sheet': sheet}[a.cmd](a)


if __name__ == '__main__':
    main()
