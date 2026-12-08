"""The far-end ball: where the ball in play is, frame by frame, in the far half of the 4K film at 60 fps (roadmap item 4,
building block "far-end ball, 60 fps": found in 90% of frames near the end of a point, tested on marked 4K frames).

Why: the point-end reader could not decide most points because it did not know where the ball flew; the Mac's recipe
decided nearly every point because it did (3 December 2026). No trained model first: the camera stands still, so the
ball in play is the small bright-yellow thing that MOVES. Order 12 (CLAUDE.md): real 4K pixels only, never a proxy.

The steps, for each frame k of the far crop (real pixels, every frame at 60 fps):
  1. moving: the pixel differs from frame k-GAP AND from frame k+GAP (balls lying still and the background drop out;
     a moving player leaves a large blob, removed in step 3);
  2. ball colour, measured: the ball is the brightest green in the picture, with red nearly equal to green and blue
     low (BALL_G, BALL_RG, B <= 0.6 min(R, G)). The first try (3 December 2026) used min(R, G) - B and found faces and
     knees; the second used a loose hue and found the lime court where a leg had moved. Skin, the court, the lines,
     the glass and the net tape all fail the measured limits;
  3. a dot or a short streak: AREA_MIN..AREA_MAX pixels, not too long (a ball high by the side glass is much larger
     than one on the far court);
  4. a track: spots in nearby frames (at most LINK_GAP frames apart) within the reach of a ball (MAX_STEP px a frame)
     join into tracks; a track of fewer than MIN_TRACK spots, or whose median step is under MIN_SPEED px a frame (a face,
     a knee, a racket drifting), is not the ball. In each frame the spot of the longest track wins.
Pure numpy and scipy.ndimage (BSD); ffmpeg reads the film. No GPL or AGPL code.

usage:  track(video, t0, dur, crop=FAR_CROP['match2']) -> {'fps', 't0', 'frames': [{'t', 'ball': (x, y) | None, ...}]}
"""
import os, subprocess, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ball_clean as _bc

W, H = 3840, 2160
# The rows of the far half in the 4K frame: the foot of the far back glass, the foot of the net. match2: the glass foot
# measured by the Mac at 4K (y 709-713 at x 2111, step 14) and here (the floor starts at row 720 at x 2111, 3 December
# 2026); geo.py's 640 was about 70 px too high. zetn is the same court. match4: geo.py's values, NOT checked. The camera
# moves a little during a film, so a court finder must measure these in each frame in the end.
FAR_Y = {'zetn': (712, 905), 'match2': (712, 905), 'match4': (1040, 1230)}
# x, y, w, h of the far half in the 4K frame, per film (geo.py on mac/spotter). A new film needs the court finder.
FAR_CROP = {'zetn': (1024, 330, 1792, 640), 'match2': (1024, 330, 1792, 640), 'match4': (960, 760, 1792, 560)}
GAP = 2              # frames before and after for the motion test (1/30 s at 60 fps)
MOTION = 22          # grey-level change that counts as moving, both ways
# Measured on match2 set 3 (clean4k, 3 December 2026), red, green, blue: the ball 236,253,126 and 237,255,0 (R/G 0.93);
# the lime court 181,218,102 and 190,236,128 (R/G 0.81-0.83); the centre line 212,228,152 (too much blue); the net tape
# 245,255,217. So the ball is the brightest green in the picture with red nearly equal to green. Limits with a margin:
BALL_G = 235         # green at least this
BALL_RG = 88         # red at least 0.88 of green (percent)
BALL_B = 60          # blue at most 0.60 of min(red, green) (percent)
# A moving blob larger than PLAYER_AREA px is a player (or a racket and arm); court uncovered by a moving leg lies next to
# one, so spots within PLAYER_PAD px of such a blob are dropped. 0 turns the test off.
PLAYER_AREA = 0
PLAYER_PAD = 0
AREA_MIN, AREA_MAX = 2, 1200
LONG_MAX = 70        # px: a streak longer than this is not a ball
MIN_SPEED = 3.0      # px a frame, the median step of a track
MAX_STEP = 70        # px a frame: about 30 m/s at the far service line (7 cm a pixel)
LINK_GAP = 3         # frames a track may miss (behind a player, a blink of the motion test)
MIN_TRACK = 4


def read(video, t0, dur, crop, fps=60):
    """The crop of every frame from t0 for dur seconds, RGB uint8 (n, h, w, 3), and the frame times (t0 + k / fps).
    The frames go straight from ffmpeg into one array, frame by frame: capture_output held every byte twice while it
    joined them, which was half of the peak memory on a 20 s window."""
    x, y, w, h = crop
    size = w * h * 3
    cap = int(dur * fps) + 4
    fr = np.empty((cap, h, w, 3), np.uint8)
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-ss', f'{max(0.0, t0):.3f}', '-t', f'{dur:.3f}', '-i', video,
                          '-map', '0:v:0', '-vf', f'crop={w}:{h}:{x}:{y}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = 0
    while True:
        if n == cap:                                    # more frames than asked (a variable frame rate): grow
            fr = np.concatenate([fr, np.empty((cap // 2, h, w, 3), np.uint8)]); cap = len(fr)
        view = memoryview(fr[n].reshape(-1)); got = 0
        while got < size:
            k = p.stdout.readinto(view[got:])
            if not k: break
            got += k
        if got < size: break
        n += 1
    p.stdout.close(); p.wait()
    fr = fr[:n]
    return fr, [max(0.0, t0) + k / fps for k in range(n)]


FEATURES = ('area', 'r', 'g', 'b', 'rg', 'bmin', 'motion', 'motion_mean', 'ring', 'long', 'fill', 'y', 'ycontrast')
# A pale ball high in front of the white back wall fails every colour limit (point 1 of the marked set lost a whole lob,
# 12 frames), but it is still more yellow than the pixels round it. With contrast (in LOOSE only), a moving spot whose
# min(R, G) - B is that much above its 15 px neighbourhood is a loose spot too; the trained check decides. Never for the
# strict spots that start tracks: on 3 December 2026 a default of 25 here reached them too and precision fell from 93%
# to 81%.
YC_SIZE = 15


def spots(frames, g=None, rg=None, b=None, feats=False, contrast=None):
    """The candidate spots of each frame: a list per frame of (x, y, area, score), in crop pixels. The colour limits
    default to the strict ones (BALL_G, BALL_RG, BALL_B). With feats, also a parallel list per frame of the measures
    in FEATURES (for the trained check). Pure.

    Memory: only the frames k - GAP, k and k + GAP are widened to int16 at a time. On 3 December 2026 the whole-window
    int16 copy and its grey, colour and yellow planes took one process to 9.07 GB on a 20 s window (the estimate had
    said 0.6 GB); now the window itself (uint8, from read) is the only large array."""
    g = BALL_G if g is None else g; rg = BALL_RG if rg is None else rg; b = BALL_B if b is None else b
    contrast = contrast or 0
    from scipy import ndimage
    greys = {}

    def grey_of(j):
        if j not in greys:
            fj = frames[j].astype(np.int16); greys[j] = (fj[..., 0] + fj[..., 1]) // 2
        return greys[j]

    out = [[] for _ in range(len(frames))]
    fout = [[] for _ in range(len(frames))]
    for k in range(GAP, len(frames) - GAP):
        for j in [j for j in greys if j < k - GAP]: del greys[j]
        gk = grey_of(k)
        moving = np.minimum(np.abs(gk - grey_of(k - GAP)), np.abs(gk - grey_of(k + GAP)))
        fk = frames[k].astype(np.int16)
        R, G, Bl = fk[..., 0], fk[..., 1], fk[..., 2]
        lo = np.minimum(R, G)
        ballish = (G >= g) & (R * 100 >= G * rg) & (Bl * 100 <= lo * b)
        yellow = lo - Bl
        local = None
        if contrast or feats:
            local = yellow - ndimage.uniform_filter(yellow.astype(np.float32), YC_SIZE)
        mask = (moving > MOTION) & (ballish | ((local > contrast) if contrast else False))
        if not mask.any(): continue
        if PLAYER_AREA:
            blobs, nb = ndimage.label(moving > MOTION, structure=np.ones((3, 3)))
            if nb:
                sizes = ndimage.sum_labels(np.ones_like(blobs), blobs, index=np.arange(1, nb + 1))
                big = np.isin(blobs, np.nonzero(sizes > PLAYER_AREA)[0] + 1)
                if big.any(): mask &= ~ndimage.binary_dilation(big, iterations=PLAYER_PAD)
        lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
        if n == 0 or n > 400: continue                       # nothing, or a flash over the whole picture
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            sub = lab[sl] == i; area = int(sub.sum())
            if not AREA_MIN <= area <= AREA_MAX: continue
            hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            if max(hh, ww) > LONG_MAX: continue
            ys, xs = np.nonzero(sub)
            cy, cx = sl[0].start + ys.mean(), sl[1].start + xs.mean()
            score = float(yellow[sl][sub].mean() + moving[sl][sub].mean())
            out[k].append((float(cx), float(cy), area, score))
            if feats:
                px = fk[sl][sub]; r_, g_, b_ = (float(v) for v in px.mean(0))
                y0, y1 = max(0, sl[0].start - 6), sl[0].stop + 6; x0, x1 = max(0, sl[1].start - 6), sl[1].stop + 6
                ring = gk[y0:y1, x0:x1].astype(float); inner = gk[sl][sub].astype(float).mean()
                fout[k].append((area, r_, g_, b_, r_ / max(1.0, g_), b_ / max(1.0, min(r_, g_)), float(moving[sl][sub].max()),
                                float(moving[sl][sub].mean()), inner - float(ring.mean()), max(hh, ww) / max(1.0, area ** 0.5),
                                area / float(hh * ww), float(cy), float(local[sl][sub].mean())))
    return (out, fout) if feats else out


def link(cands):
    """Tracks through the candidates: each spot joins the best track that ended at most LINK_GAP frames before it,
    within MAX_STEP px for each frame of the gap (straight on from the track's last speed when it has one). Returns
    tracks as lists of (frame, x, y). Pure."""
    tracks = []                                              # each: list of (k, x, y)
    for k, cs in enumerate(cands):
        taken = set()
        for x, y, area, score in sorted(cs, key=lambda c: -c[3]):
            best, bd = None, None
            for ti, tr in enumerate(tracks):
                if ti in taken: continue
                k0, x0, y0 = tr[-1]; g = k - k0
                if not 1 <= g <= LINK_GAP: continue
                if len(tr) >= 2:                             # where it should be now, at its last speed
                    k1, x1, y1 = tr[-2]; vx, vy = (x0 - x1) / (k0 - k1), (y0 - y1) / (k0 - k1)
                    px, py = x0 + vx * g, y0 + vy * g
                    d = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
                    if d > MAX_STEP * 0.6 * g: continue
                else:
                    d = ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5
                    if d > MAX_STEP * g: continue
                if bd is None or d < bd: best, bd = ti, d
            if best is None: tracks.append([(k, x, y)])
            else: tracks[best].append((k, x, y)); taken.add(best)
    def speed(t):
        steps = [((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 / (k1 - k0) for (k0, x0, y0), (k1, x1, y1) in zip(t, t[1:])]
        return float(np.median(steps)) if steps else 0.0
    return [t for t in tracks if len(t) >= MIN_TRACK and speed(t) >= MIN_SPEED]


# Following a track (3 December 2026): the strict colour finds the ball in about 45% of labelled frames at 94% precision;
# looser colour finds more, but false spots flood in (precision under 50%). So the strict tracks start, and each track
# is followed frame by frame with the LOOSE spots, only within GATE px (plus GATE_GROW px a missed frame) of where it
# must be at its last speed. Far from a track the loose spots are never used.
LOOSE = dict(g=225, rg=81, b=80, contrast=25)
GATE = 18
GATE_GROW = 10
FOLLOW_MISS = 3      # frames a followed track may miss before it stops


def extend(tracks, loose):
    """Each track followed forwards and backwards through the loose spots, inside the gate. Returns new tracks. Pure."""
    def walk(tr, step):
        tr = list(tr) if step > 0 else list(reversed(tr))
        miss = 0
        while miss <= FOLLOW_MISS:
            k1, x1, y1 = tr[-1]; k0, x0, y0 = tr[-2] if len(tr) >= 2 else tr[-1]
            dk = (k1 - k0) or step; vx, vy = (x1 - x0) / dk * step, (y1 - y0) / dk * step
            k = k1 + step * (miss + 1)
            if not 0 <= k < len(loose): break
            g = miss + 1
            px, py = x1 + vx * g, y1 + vy * g
            best = min(loose[k], key=lambda c: (c[0] - px) ** 2 + (c[1] - py) ** 2, default=None)
            if best and ((best[0] - px) ** 2 + (best[1] - py) ** 2) ** 0.5 <= GATE + GATE_GROW * miss:
                tr.append((k, best[0], best[1])); miss = 0
            else:
                miss += 1
        return tr if step > 0 else list(reversed(tr))
    out = []
    for tr in tracks:
        fwd = walk(tr, 1)
        both = walk(fwd, -1)
        out.append(sorted(set(both)))
    return out


FILL_GAP = 3          # frames: a gap inside a track up to this is filled from the curve through its neighbours


def fill(tracks, max_gap=FILL_GAP):
    """Short gaps inside each track (the ball behind the net tape or a player, at the racket) filled with a quadratic
    through up to three spots on each side (a straight line when there are fewer). Returns new tracks. Pure."""
    out = []
    for tr in tracks:
        tr = sorted(tr); new = list(tr)
        for i in range(len(tr) - 1):
            ka, kb = tr[i][0], tr[i + 1][0]
            if not 1 < kb - ka <= max_gap + 1: continue
            near = tr[max(0, i - 2):i + 4]
            ks = np.array([p[0] for p in near], float); xs = np.array([p[1] for p in near]); ys = np.array([p[2] for p in near])
            deg = 2 if len(near) >= 4 else 1
            cx, cy = np.polyfit(ks, xs, deg), np.polyfit(ks, ys, deg)
            for k in range(ka + 1, kb): new.append((k, float(np.polyval(cx, k)), float(np.polyval(cy, k))))
        out.append(sorted(new))
    return out


def ball_per_frame(n, tracks):
    """One ball position (or None) per frame: the spot of the longest track in that frame. Pure."""
    pos = [None] * n; size = [0] * n
    for tr in tracks:
        for k, x, y in tr:
            if len(tr) > size[k]: pos[k], size[k] = (x, y), len(tr)
    return pos


def track(video, t0, dur, crop=FAR_CROP['match2'], fps=60, follow=True, clean_static=True):
    """The ball in the far half from t0 for dur seconds: one row a frame, in full-frame 4K pixels."""
    frames, times = read(video, t0, dur, crop, fps)
    cands = spots(frames)
    static_removed = []
    if clean_static:
        cands, static_removed = _bc.suppress_static_clusters(cands)
    tracks = link(cands)
    if follow:
        loose = spots(frames, **LOOSE)
        if clean_static:
            loose, _ = _bc.suppress_static_clusters(loose)
        tracks = extend(tracks, loose)
    pos = ball_per_frame(len(frames), tracks)
    x0, y0 = crop[0], crop[1]
    rows = [{'t': round(t, 4), 'ball': (round(p[0] + x0, 1), round(p[1] + y0, 1)) if p else None, 'spots': len(c)}
            for t, p, c in zip(times, pos, cands)]
    return {'fps': fps, 't0': t0, 'crop': list(crop), 'tracks': len(tracks), 'static_suppressed': len(static_removed), 'frames': rows}


# Events in the track (3 December 2026: the Mac decided bounce-or-glass at the far end from the ball's picture height: a
# floor bounce turns it down then up, a "V"; and a paddle touch from a bend in the per-frame path).
V_DROP = 5.0         # px: the picture height falls at least this over the 3 found frames before the turn ...
V_RISE = 5.0         # ... and rises at least this over the 3 after it (point 38's fall was only 1.5 px a frame)
BEND = 6.0           # px a frame, and ...
BEND_SHARE = 0.35    # ... this share of the ball's speed: a change of velocity this large is a bend (a fast ball jitters)
EVENT_GAP = 10       # frames: the 3 found frames on a side may spread over this many (point 38: 2 of 6 found before the V)


def events(frames):
    """Bounces (a V turn of the picture height) and bends (a sudden change of velocity) in a list of (t, x, y or None),
    one row a frame. Uses runs of 3 found frames on each side. Returns [(kind, t, x, y)]. Pure."""
    pts = [(i, t, b) for i, (t, b) in enumerate(frames) if b]
    out = []
    for j in range(3, len(pts) - 3):
        a, m, c = pts[j - 3], pts[j], pts[j + 3]
        if m[0] - a[0] > EVENT_GAP or c[0] - m[0] > EVENT_GAP: continue   # too many missed frames to judge
        vin = ((m[2][0] - a[2][0]) / (m[0] - a[0]), (m[2][1] - a[2][1]) / (m[0] - a[0]))
        vout = ((c[2][0] - m[2][0]) / (c[0] - m[0]), (c[2][1] - m[2][1]) / (c[0] - m[0]))
        lowest = m[2][1] >= max(p[2][1] for p in pts[j - 3:j + 4])
        if lowest and m[2][1] - a[2][1] >= V_DROP and m[2][1] - c[2][1] >= V_RISE:
            out.append(('bounce', m[1], m[2][0], m[2][1]))
            continue
        dv = ((vout[0] - vin[0]) ** 2 + (vout[1] - vin[1]) ** 2) ** 0.5
        speed = max((vin[0] ** 2 + vin[1] ** 2) ** 0.5, (vout[0] ** 2 + vout[1] ** 2) ** 0.5)
        if dv >= BEND and dv >= BEND_SHARE * speed:
            out.append(('bend', m[1], m[2][0], m[2][1]))
    bounces = [e[1] for e in out if e[0] == 'bounce']           # a bounce turns the velocity too: no bend beside it
    out = [e for e in out if e[0] == 'bounce' or all(abs(e[1] - b) > 0.06 for b in bounces)]
    merged = []                                                # one event for a run of neighbouring frames
    for e in out:
        if merged and merged[-1][0] == e[0] and e[1] - merged[-1][1] < 0.1:
            prev = merged[-1]
            if e[0] == 'bounce' and e[3] > prev[3]: merged[-1] = e     # the lowest point of the V
            continue
        merged.append(e)
    return merged


def describe(result, far_y, every=3):
    """The far-end ball as text for the point-end reader: a summary, then the position every `every` frames (20 a second
    at 60 fps) in 4K pixels. Pure."""
    glass, net = far_y
    seen = [(r['t'], r['ball']) for r in result['frames'] if r['ball']]
    head = [f"The far-end ball, found by a detector on the 4K film at 60 fps (it finds the ball in about 80% of frames where a "
            f"person sees it, and is right about 93% of the time it marks one). Pixels of the 3840x2160 frame: y {glass} is the "
            f"foot of the far back glass, y {net} the foot of the net; a larger y is nearer the camera. 'none' = not found "
            f"(the ball in the near half, hidden, out of the picture, or missed)."]
    if not seen:
        return '\n'.join(head + ['The detector did not find the ball in the far half in this window.'])
    t_last, (x_last, y_last) = seen[-1]
    tail = [b for t, b in seen if t >= t_last - 0.25]
    dy = (tail[-1][1] - tail[0][1]) if len(tail) >= 2 else 0.0
    way = 'towards the net (coming back)' if dy > 8 else 'away from the net (towards the far glass)' if dy < -8 else 'with little change in depth'
    head.append(f"First seen {seen[0][0]:.2f} s, last seen {t_last:.2f} s at x {x_last:.0f}, y {y_last:.0f}, moving {way} in its last 0.25 s.")
    frame_pairs = [(r['t'], r['ball']) for r in result['frames']]
    ev = events(frame_pairs)
    bounce_ts = [e[1] for e in ev if e[0] == 'bounce']
    for kind, t, x, y in ev:
        if kind == 'bounce':
            where = 'at the net' if abs(y - net) <= 20 else f'{y - glass:+.0f} px from the foot of the far back glass (+ is in front of it)'
            head.append(f"Event: a FLOOR BOUNCE (the picture height turns down then up) at {t:.2f} s, x {x:.0f}, y {y:.0f}: {where}.")
        else:
            head.append(f"Event: a sudden change of speed or direction at {t:.2f} s, x {x:.0f}, y {y:.0f} (a hit, a touch, the glass or the net).")
    for rb in _bc.recover_glass_foot_bounces(frame_pairs, glass_y=glass):
        if all(abs(rb['t'] - bt) > 0.12 for bt in bounce_ts):
            head.append(f"Event: RECOVERED GLASS-FOOT TURN ({rb['call']}, {rb['gap_frames']}-frame gap) at {rb['t']:.2f} s, x {rb['x']:.0f}, y {rb['y']:.0f}: {rb['dist_from_glass_px']:+.0f} px from the foot of the far back glass.")
    rows = [f"t={r['t']:.2f} " + (f"x={r['ball'][0]:.0f} y={r['ball'][1]:.0f}" if r['ball'] else 'none') for r in result['frames'][::every]]
    return '\n'.join(head + rows)
