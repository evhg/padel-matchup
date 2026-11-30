"""Step 7, stage 2: the contact frame at 60 fps, from the ball in real 4K pixels around the server.

The serve in padel: the server drops the ball, it bounces and rises slowly, the racket meets it under the waist,
and the ball leaves fast (a streak in one picture). So the contact is the picture before the ball's speed jumps.
For each picture of a crop (W x W real pixels, never shrunk) around the server's racket hand, over +-SPAN s:
- the ball: yellow-green pixels (HSV), the largest blob; its centre and its length (a streak is long);
- the jump: the first picture with a speed or a length over the limits after a slow ball;
- a hidden contact (the body hides the ball): the streak that comes out gives the contact LAG pictures before it.
The film is HLG; the contrast stretch of step 6 stands in for the tone-map."""
import re, subprocess
import numpy as np, cv2

FPS = 60000 / 1001
SPAN = 0.45
HSV_LO, HSV_HI = (22, 90, 110), (48, 255, 255)


def crops(film, t0, n, x0, y0, W):
    cmd = ['ffmpeg', '-v', 'info', '-nostdin', '-hwaccel', 'videotoolbox', '-ss', f'{t0:.4f}', '-i', film,
           '-frames:v', str(n), '-map', '0:v:0', '-vf', f'crop={W}:{W}:{x0}:{y0},showinfo',
           '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    p = subprocess.run(cmd, capture_output=True); k = W * W * 3
    ts = [t0 + float(m) for m in re.findall(rb'pts_time:([0-9.]+)', p.stderr)]
    ims = [cv2.convertScaleAbs(np.frombuffer(p.stdout[i * k:(i + 1) * k], np.uint8).reshape(W, W, 3), alpha=1.25, beta=-70)
           for i in range(len(p.stdout) // k)]
    if len(ts) < len(ims): ts = [t0 + i / FPS for i in range(len(ims))]
    return ims, np.array(ts[:len(ims)])


def ball(im, min_area=12, mask=None):
    """(x, y, length, area) of the largest yellow-green blob (inside mask, when given), or None."""
    m = cv2.inRange(cv2.cvtColor(im, cv2.COLOR_BGR2HSV), HSV_LO, HSV_HI)
    if mask is not None: m = cv2.bitwise_and(m, mask)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, st, cen = cv2.connectedComponentsWithStats(m)
    if n < 2: return None
    j = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    if st[j, cv2.CC_STAT_AREA] < min_area: return None
    w, h = st[j, cv2.CC_STAT_WIDTH], st[j, cv2.CC_STAT_HEIGHT]
    return float(cen[j][0]), float(cen[j][1]), float(max(w, h)) / max(1.0, float(min(w, h))), int(st[j, cv2.CC_STAT_AREA])


def track(ims, diff=40):
    """The ball in each picture, from the yellow-green pixels that move: a pixel counts only where the picture
    differs from the median picture of the window by `diff` or more (still yellow things drop out)."""
    med = np.median(np.stack(ims[::3]), 0).astype(np.int16)
    out = []
    for im in ims:
        mv = (np.abs(im.astype(np.int16) - med).max(2) >= diff).astype(np.uint8) * 255
        out.append(ball(im, mask=mv))
    return out


def runs(B, slow=0.6, min_len=4):
    """Runs of a slow ball: consecutive pictures where the ball moves less than `slow` of its own width.
    [(first, last, score)], score = length x median area (the server's ball near the racket is the largest)."""
    out = []; a = None
    for i in range(1, len(B) + 1):
        ok = i < len(B) and B[i] is not None and B[i - 1] is not None and \
            np.hypot(B[i][0] - B[i - 1][0], B[i][1] - B[i - 1][1]) < slow * 1.13 * np.sqrt(max(B[i][3], B[i - 1][3]))
        if ok and a is None: a = i - 1
        if not ok and a is not None:
            if i - a >= min_len: out.append((a, i - 1, (i - a) * float(np.median([B[k][3] for k in range(a, i)]))))
            a = None
    return out


def contact(ts, B, near=12):
    """The contact time: the last picture of the best slow run (the ball's bounce and rise before the racket
    meets it) that ends within `near` pictures of the window's middle (the stage 1 time). None when no run."""
    mid = len(B) // 2
    R = [r for r in runs(B) if abs(r[1] - mid) <= near]
    if not R: return None, 'none'
    a, b, _ = max(R, key=lambda r: r[2])
    return float(ts[b]), 'run'
