"""A close look at one player (a reaction or a replay): where render.py puts its window, and whether the player is in it.

render.py ("replay") cuts a window of 1/zoom of the picture around one player of the track, follows that player, and
holds the last place where the tracker loses him. The tall reel then shows the middle 3/4 of the window's width. On
27 November 2026 a reel from the whole film showed two close looks without their player: in one the player walked out
of the picture at the left after the point, and the window held his last box, at the edge, for 2 s of empty court; in
the other the "player" stood behind the side glass during a break, small beside the glass wall. Nothing checked the
window against the track before the part was drawn. So `framed` does what render.py does with the window, frame by
frame, and says how much of the part shows the player, and how large. A close look is drawn only when:

- the player's box is inside the shown window (`INSIDE` of its area, in the tall layout, the narrower one) in
  `SHARE` of the part's frames or more; a frame where the tracker does not hold the player counts as outside;
- the player's box is `TALL` of the window's height or more (the median over the frames that hold him): a smaller
  player is a figure in a corner, not a close look.

Measured on the ten close looks of that reel (the tall layout): the eight that show their player had him inside in 78%
to 100% of the frames, at 0.35 to 0.68 of the window's height; the two bad ones scored 8% of the frames (walked out)
and 0.30 of the height (behind the glass).

A replay of a shot has a harder rule (29 December 2026: a replay hid its own shot, the racket was behind the edge of the picture when the player
reached the ball, and the top edge cut the heads of two players in the back). `hold` moves the window so that the hitter, with the head, both hands
and the racket, is in each picture from the swing until the ball has left the racket, and so that the top edge cuts nobody's head; `fit_shot` finds
the closest look for which that works, in the wide and in the tall layout. When none does, also not the whole picture of the film, there is no replay.
render.py moves its window with the same `hold`.
Pure: numbers in, numbers out.
"""
import os
try: import numpy as np
except ImportError:
    if __name__ != '__main__': raise
    print('closeup: 0 checks, WITHOUT numpy: the windows were not checked'); raise SystemExit(0)

FPS = 30000 / 1001
W, H = 1920, 1080
ZMIN, ZMAX = 1.5, 2.0       # a window is never narrower than half the picture (README, "A close look at the far end")
SHOWN = int(os.environ.get('TALL_VIEW') or 920) / 1920   # the columns that the tall reel shows of a window (render.py TALL_VIEW, the same default)
SHARE = 0.7                 # the player inside the shown window in 70% of the frames of the part, or more
INSIDE = 0.75               # inside: 75% of the box's area in the shown window, or more
TALL = 0.33                 # the box's median height: a third of the window's height, or more
SMOOTH = 9                  # render.py smooths the window's centre over 2 * 9 + 1 frames
RACKET = 0.3                # a racket is 0.455 m, about 0.26 of a player's height: how far it gets out from a hand, with a little blur
SWING, LEFT = 0.7, 0.3      # s before and after the contact: the swing, and the ball that leaves the racket (the time of a contact is right to 0.18 s)
HAIR = 0.04                 # of a player's height: the air over a head that the top edge does not cut
BEAT = 8                    # frames: the end of a replay moves this much at the most when it goes onto the beat (look_plan.py)
LOST = 6                    # frames: a longer gap in the track within a swing hides what the player does
BALL_ZOOM = 1.4             # gentlest ball-following framing in wide layout (wider than ZMIN=1.5: no zoom on one player)
BALL_PAD = 0.08             # breathing room around the ball and player-at-ball box, as a share of picture size
BALL_SPEED = 420.0          # smooth pan speed limit (tallfollow.PLAY_SPEED, cols/s on a 1920-wide picture)
BALL_ACC = 1200.0           # smooth pan acceleration limit (tallfollow.PLAY_ACC, cols/s^2 on a 1920-wide picture)


def track_at(tr, f):
    """Each player at frame f, interpolated: box (4) followed by the head point (2). Absent when not followed there
    (more than 6 frames past either end of the track, or inside a gap of more than 30 frames)."""
    out = {}
    for k, p in tr['players'].items():
        fs = p['f']
        v = lambda j: np.array(p['box'][j] + p['head'][j])
        i = np.searchsorted(fs, f)
        if i == 0:
            if fs[0] - f <= 6: out[int(k)] = v(0)
            continue
        if i >= len(fs):
            if f - fs[-1] <= 6: out[int(k)] = v(-1)
            continue
        a, b = fs[i - 1], fs[i]
        if b - a > 30: continue
        w = (f - a) / (b - a)
        out[int(k)] = (1 - w) * v(i - 1) + w * v(i)
    return out


def height(tr, who, a, b):
    """How tall the player is in the picture between a and b (the median of the track's boxes), or None."""
    p = tr['players'].get(str(who))
    if not p: return None
    f = np.array(p['f']) / tr['fps'] + tr['t0']; m = (f >= a) & (f <= b)
    if not m.any(): return None
    box = np.array(p['box'])[m]; return float(np.median(box[:, 3] - box[:, 1]))


def zoom_for(tr, who, a, b):
    """The zoom of a close look: the player about 520 lines tall, between ZMIN and ZMAX."""
    h = height(tr, who, a, b)
    return float(np.clip(520 / max(h, 60), ZMIN, ZMAX)) if h else ZMAX


def window(zoom):
    """The size of the window (width, height) in the 1920x1080 picture."""
    return int(W / zoom) // 2 * 2, int(H / zoom) // 2 * 2


def centres(tr, focus, off, n, start=(W / 2, H / 2)):
    """The smoothed centre of the window for each of n frames from frame `off` of the track, as render.py moves it:
    the focus player's box (a little above its middle), the last one held where the tracker loses him, the first one
    held before the tracker finds him. -> (array n x 2, the frame the tracker first holds him or None)."""
    cx, cy = start; cs = []; first = None
    for k in range(n):
        b = track_at(tr, k + off).get(focus) if tr and focus is not None else None
        if b is not None:
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2 - 0.05 * (b[3] - b[1])
            if first is None: first = k
        cs.append((cx, cy))
    if first: cs[:first] = [cs[first]] * first
    c = np.array(cs, float).reshape(-1, 2)
    if len(c): c = np.stack([np.convolve(np.pad(c[:, j], SMOOTH, mode='edge'), np.ones(2 * SMOOTH + 1) / (2 * SMOOTH + 1), mode='valid') for j in (0, 1)], 1)
    return c, first


def framed(tr, who, t0, t1, zoom=None):
    """How well a close look of [t0, t1] shows player `who`: {'share': frames with the box inside the shown window over
    all frames, 'tall': the box's median height over the window's height, 'ok': both at their limits, 'zoom'}."""
    zoom = zoom or zoom_for(tr, who, t0, t1)
    cw, ch = window(zoom); n = max(int(np.ceil((t1 - t0) * FPS)), 1); off = int(round((t0 - tr['t0']) * FPS))
    c, _ = centres(tr, who, off, n)
    inside, hs = 0, []
    tail_start = max(0, int(n * 0.65))
    tail_n = max(1, n - tail_start)
    tail_in = 0
    for k in range(n):
        b = track_at(tr, k + off).get(who)
        if b is None: continue
        x0 = float(np.clip(c[k][0] - cw / 2, 0, W - cw)); y0 = float(np.clip(c[k][1] - ch / 2, 0, H - ch))
        sw = cw * SHOWN
        sx0 = float(np.clip(c[k][0] - sw / 2, x0, x0 + cw - sw)); sx1 = sx0 + sw
        area = max((b[2] - b[0]) * (b[3] - b[1]), 1.0)
        ix = max(0.0, min(b[2], sx1) - max(b[0], sx0)); iy = max(0.0, min(b[3], y0 + ch) - max(b[1], y0))
        if ix * iy / area >= INSIDE:
            inside += 1
            if k >= tail_start:
                tail_in += 1
        hs.append((b[3] - b[1]) / ch)
    share = inside / n; tall = float(np.median(hs)) if hs else 0.0; tail = tail_in / tail_n
    return {'share': round(share, 2), 'tail': round(tail, 2), 'tall': round(tall, 2), 'ok': share >= SHARE and tall >= TALL, 'zoom': round(zoom, 2)}


def hitter(tr, who, f0, f1):
    """What must be in the picture of a swing: for each frame f0..f1 the box around the player, the head and the hands, with the racket around each hand
    that the pose sees. A hand that it does not see can be anywhere around the body. -> (array n x 4, '') or (None, why)."""
    p = (tr.get('players') or {}).get(str(who))
    if not p or not p.get('f'): return None, 'the tracker does not hold the player'
    f = np.array(p['f']); box = np.array(p['box'], float)[:, :4]; at = np.arange(f0, f1 + 1); near = (f >= f0 - LOST) & (f <= f1 + LOST)
    if not near.any() or f[near][0] > f0 or f[near][-1] < f1 or np.diff(f[near]).max(initial=0) > LOST: return None, 'the tracker loses the player during the swing'
    r = RACKET * float(np.percentile(box[near, 3] - box[near, 1], 90)); out = []
    for i in np.flatnonzero(near):
        b = box[i].copy(); h = p['head'][i]; b[1] = min(b[1], h[1]); kp = p['kp'][i] if p.get('kp') else None; hands = [kp[j] for j in (9, 10)] if kp is not None and len(kp) > 10 else []
        seen = [k for k in hands if k[2] > 0.3]
        if len(seen) < 2: b += [-r, 0, r, 0]
        for x, y, _ in seen: b = np.array([min(b[0], x - r), min(b[1], y - r), max(b[2], x + r), max(b[3], y + r)])
        out.append(b)
    out = np.stack([np.interp(at, f[near], np.array(out)[:, j]) for j in range(4)], 1); out[:, 3] = np.minimum(out[:, 3], H)      # feet under the picture hide no shot
    if out[:, 0].min() < 0 or out[:, 1].min() < 0 or out[:, 2].max() > W: return None, "the edge of the film's own picture cuts the player, a hand or the racket"
    return out, ''


def heads(tr, off, n, x0=0.0, x1=float(W)):
    """The highest place of a head in each of n frames from frame `off`, over everyone whom the tracker sees, also those without a name, and who
    stands between the columns x0 and x1 there (a number, or one for each frame); inf: nobody."""
    top = np.full(n, np.inf)
    for p in [*(tr.get('players') or {}).values(), *(tr.get('unlabelled') or [])]:
        f = np.array(p.get('f') or [], int) - off; m = np.flatnonzero((f >= -LOST) & (f < n + LOST))
        if not len(m): continue
        y = np.array([min(p['box'][i][1], p['head'][i][1]) - HAIR * (p['box'][i][3] - p['box'][i][1]) for i in m]); at = np.arange(n); y = np.interp(at, f[m], y); l, r = (np.interp(at, f[m], [p['box'][i][j] for i in m]) for j in (0, 2))
        far = np.abs(at[:, None] - f[m][None]).min(1) > 15; top = np.minimum(top, np.where(far | (r <= x0) | (l >= x1), np.inf, np.maximum(y, 0)))
    return top


def hold(tr, who, c, off, hit, cw, ch, sw=None):
    """The centres `c` (n x 2, from frame `off` of the track) of a window of cw x ch, moved as little and as softly as it takes: the hitter is whole
    in it from SWING before the contact (frame `hit` of the track) to LEFT after it, and no head is cut by its top edge. sw: the width that is shown
    (the tall layout shows the middle of the window). -> (the centres, '') or (None, why)."""
    n = len(c); sw = sw or cw; c = np.array(c, float); inf = np.inf; lo, hi = np.full((n, 2), -inf), np.full((n, 2), inf)
    a, b = int(round(hit - SWING * FPS)) - off, int(round(hit + LEFT * FPS)) - off
    if a < 0 or b >= n: return None, 'the part does not hold the whole swing'
    need, why = hitter(tr, who, a + off, b + off)
    if why: return None, why
    lo[a:b + 1] = np.stack([need[:, 2] - sw / 2, need[:, 3] - ch / 2], 1); hi[a:b + 1] = np.stack([need[:, 0] + sw / 2, need[:, 1] + ch / 2], 1)
    for d, half in ((0, sw / 2), (1, ch / 2)):
        if d: hi[:, 1] = np.minimum(hi[:, 1], heads(tr, off, n, c[:, 0] - sw / 2, c[:, 0] + sw / 2) + ch / 2)      # the columns are fixed by now: a head beside the window cannot be cut by its top edge
        size = (W, H)[d]; c[:, d] = np.clip(c[:, d], half, size - half)      # where the window really stands: it does not leave the film's picture
        def soft(x): wide = np.pad(x, 2 * SMOOTH, mode='edge'); k = 2 * SMOOTH + 1; most = np.lib.stride_tricks.sliding_window_view(wide, k).max(1); return np.convolve(most, np.ones(k) / k, mode='valid')
        c[:, d] = np.clip(c[:, d] + soft(np.maximum(0, lo[:, d] - c[:, d])) - soft(np.maximum(0, c[:, d] - hi[:, d])), half, size - half)
        if (c[:, d] < lo[:, d] - 1).any() or (c[:, d] > hi[:, d] + 1).any(): return None, 'no window holds the whole swing and every head'
    return c, ''


def fit_shot(tr, who, t0, t1, hit, zoom=None, wide=False):
    """The closest look (zoom) at the shot at `hit` that shows it whole in both layouts, from `zoom` (default: `zoom_for`) out to the whole picture of the
    film. wide: a look at a small far player, not a close look. -> (zoom, '') or (None, why)."""
    z = float(zoom or zoom_for(tr, who, t0, t1)); n = max(int(np.ceil((t1 - t0) * FPS)), 1); off = int(round((t0 - tr['t0']) * FPS)); at = (hit - tr['t0']) * FPS
    if t1 - hit < LEFT + (BEAT + 1) / FPS: return None, 'the film of the point ends too soon after the shot'
    def holds(*view): return next((why for m in (n, n - BEAT, n + BEAT) for why in [hold(tr, who, centres(tr, who, off, m)[0], off, at, *view)[1]] if why), '')
    why = holds(W, H, W * SHOWN)      # the tall layout shows a replay of a shot at the full height of the film
    if why: return None, why
    while True:
        why = holds(*window(z))
        if not why: break
        if z <= 1: return None, why
        z = max(1.0, z - 0.1)
    if not wide:
        q = framed(tr, who, t0, t1, z)
        if not q['ok']: return None, f"the player is in the window in {q['share']:.0%} of the replay, at {q['tall']:.2f} of its height"
    return round(z, 3), ''


def _gauss_1d(arr, sig):
    """Zero-phase 1D Gaussian smoothing with edge padding; preserves [lo, hi] bounds by convexity. Pure."""
    if sig <= 0.1 or len(arr) <= 1: return arr.copy()
    r = max(1, int(np.ceil(3.0 * sig)))
    xs = np.arange(-r, r + 1, dtype=float)
    ker = np.exp(-0.5 * (xs / sig) ** 2); ker /= ker.sum()
    return np.convolve(np.pad(arr, r, mode='edge'), ker, mode='valid')


def _smooth_ball_axis(tgt, lo_k, hi_k, half, size, fps):
    """Smooth 1D window centre path inside [half, size - half] that holds the required corridor [lo_k, hi_k]
    and obeys the tall reel's speed (BALL_SPEED) and acceleration (BALL_ACC) limits without boundary kinks. Pure."""
    n = len(tgt)
    if half >= size / 2.0 - 1e-6 or n <= 1: return np.full(n, size / 2.0)
    if n == 2: return np.clip(tgt, half, size - half)
    d2 = np.zeros((n - 2, n), float); idx = np.arange(n - 2)
    d2[idx, idx] = 1.0; d2[idx, idx + 1] = -2.0; d2[idx, idx + 2] = 1.0
    p_mat = d2.T @ d2
    max_spd = BALL_SPEED * (size / 1920.0) / float(fps)
    max_acc = BALL_ACC * (size / 1920.0) / (float(fps) ** 2)
    lam = 250.0 * (float(fps) / 30.0) ** 4
    wt = np.ones(n, float); ref = np.clip(tgt, half, size - half); c = ref.copy()
    for _ in range(8):
        c = np.clip(np.linalg.solve(np.diag(wt) + lam * p_mat, wt * ref), half, size - half)
        under = np.maximum(0.0, lo_k - c); over = np.maximum(0.0, c - hi_k)
        if max(float(under.max()), float(over.max())) <= 2.0: break
        bad = (under > 1.0) | (over > 1.0)
        ref = np.where(bad, np.clip(c, lo_k, hi_k), ref)
        wt = np.where(bad, np.minimum(wt * 4.0, 1e5), wt)
    for sig in (0.0, 1.5, 2.5, 4.0, 6.0, 9.0, 14.0, 20.0):
        s = _gauss_1d(c, sig)
        if float(np.abs(np.diff(s)).max()) <= max_spd * 1.001 and float(np.abs(np.diff(s, 2)).max()) <= max_acc * 1.001:
            return s
    return _gauss_1d(c, 25.0)


def ball_window(tr, flights, bfps, bt0, t0, t1, fps=FPS, view_w=None, w=W, h=H, zoom=None):
    """Smooth ball-following replay window for [t0, t1]: follows the ball's real track, never leaves [0, w] x [0, h],
    keeps every player box in reach of the ball whole in the picture, and never zooms tight onto one chosen player.
    view_w: shown width for tall layout (keeps full vertical height h, widens sw up to w if a player at the ball needs it);
    None for wide layout (gentle BALL_ZOOM widened down to 1.0 as needed). Pure."""
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path: sys.path.insert(0, here)
    import last_shot
    w, h = int(w), int(h)
    fl = last_shot.real_flights(flights, bfps, bt0, tr)
    n = max(2, int(np.ceil((float(t1) - float(t0)) * float(fps))))
    ts = float(t0) + np.arange(n, dtype=float) / float(fps)
    bx = np.full(n, np.nan); by = np.full(n, np.nan)
    for fa, fb, pts in fl:
        if fb < t0 or fa > t1: continue
        pt_t = np.array([q[0] for q in pts], float)
        pt_x = np.array([q[1] for q in pts], float)
        pt_y = np.array([q[2] for q in pts], float)
        m = (ts >= fa) & (ts <= fb)
        if m.any():
            bx[m] = np.interp(ts[m], pt_t, pt_x)
            by[m] = np.interp(ts[m], pt_t, pt_y)
    ok = np.flatnonzero(~np.isnan(bx))
    if not len(ok):
        sw = float(min(w, view_w) if view_w is not None else w)
        return {'c': np.tile([w / 2.0, h / 2.0], (n, 1)), 'cw': w, 'ch': h, 'sw': sw, 'zoom': 1.0}
    bx = np.interp(np.arange(n, dtype=float), ok.astype(float), bx[ok])
    by = np.interp(np.arange(n, dtype=float), ok.astype(float), by[ok])
    rx0, rx1 = bx.copy(), bx.copy(); ry0, ry1 = by.copy(), by.copy()
    if tr:
        for k in range(n):
            for _, box, _ in last_shot.people(tr, float(ts[k])):
                if last_shot.in_reach((float(bx[k]), float(by[k])), box):
                    hp = HAIR * max(1.0, float(box[3]) - float(box[1]))
                    rx0[k] = min(rx0[k], max(0.0, float(box[0])))
                    rx1[k] = max(rx1[k], min(float(w), float(box[2])))
                    ry0[k] = min(ry0[k], max(0.0, float(box[1]) - hp))
                    ry1[k] = max(ry1[k], min(float(h), float(box[3])))
    need_w = float((rx1 - rx0).max()) + 2.0 * BALL_PAD * w
    need_h = float((ry1 - ry0).max()) + 2.0 * BALL_PAD * h
    if view_w is not None:
        cw, ch = w, h
        sw = float(min(w, max(float(view_w), np.ceil(need_w / 2.0) * 2.0)))
    else:
        z = min(float(zoom or BALL_ZOOM), BALL_ZOOM)
        z = min(z, w / max(1.0, min(float(w), need_w)), h / max(1.0, min(float(h), need_h)))
        z = max(1.0, float(z))
        cw = max(2, int(w / z) // 2 * 2); ch = max(2, int(h / z) // 2 * 2); sw = float(cw)

    def axis(r_lo, r_hi, half, size):
        lo_k = np.clip(r_hi - half, half, size - half)
        hi_k = np.clip(r_lo + half, half, size - half)
        bad = lo_k > hi_k; mid = 0.5 * (lo_k + hi_k)
        lo_k = np.where(bad, mid, lo_k); hi_k = np.where(bad, mid, hi_k)
        tgt = np.clip(0.5 * (r_lo + r_hi), lo_k, hi_k)
        return _smooth_ball_axis(tgt, lo_k, hi_k, half, size, fps)

    for _ in range(5):
        cx = axis(rx0, rx1, sw / 2.0, float(w))
        cy = axis(ry0, ry1, ch / 2.0, float(h))
        miss_x = max(0.0, float((rx1 - (cx + sw / 2.0)).max()), float(((cx - sw / 2.0) - rx0).max()))
        miss_y = max(0.0, float((ry1 - (cy + ch / 2.0)).max()), float(((cy - ch / 2.0) - ry0).max()))
        if miss_x <= 2.0 and miss_y <= 2.0: break
        if view_w is not None:
            new_sw = float(min(w, np.ceil((sw + 2.0 * miss_x + 4.0) / 2.0) * 2.0))
            if new_sw <= sw + 1e-6: break
            sw = new_sw
        else:
            grow = max((cw + 2.0 * miss_x + 4.0) / float(cw), (ch + 2.0 * miss_y + 4.0) / float(ch))
            new_z = max(1.0, float(w) / (cw * grow))
            new_cw = min(w, max(2, int(w / new_z) // 2 * 2))
            new_ch = min(h, max(2, int(h / new_z) // 2 * 2))
            if new_cw <= cw and new_ch <= ch: break
            cw, ch, sw = new_cw, new_ch, float(new_cw)
    return {'c': np.stack([cx, cy], 1), 'cw': cw, 'ch': ch, 'sw': sw, 'zoom': round(float(w) / float(cw), 3)}


def _test():
    """Made-up tracks: a player who stays, one who walks out of the picture, one who is lost, one who is small."""
    def track(boxes, fps=FPS, step=2):
        return {'fps': fps, 't0': 0.0, 'players': {'3': {'f': [k * step for k in range(len(boxes))], 'box': boxes, 'head': [[(b[0] + b[2]) / 2, b[1]] for b in boxes]}}}
    stay = track([[800, 400, 1000, 900]] * 40)
    assert framed(stay, 3, 0.5, 2.0)['ok'], framed(stay, 3, 0.5, 2.0)
    # walks out at the left: x falls 40 px a track frame, from 600 to past the edge
    out = track([[600 - 40 * k, 400, 800 - 40 * k, 900] for k in range(40)])
    r = framed(out, 3, 0.5, 2.5); assert not r['ok'] and r['share'] < SHARE, r
    # lost after 0.5 s: the window holds his last box, and the frames without him count as outside
    lost = track([[800, 400, 1000, 900]] * 8)
    r = framed(lost, 3, 0.0, 2.4); assert not r['ok'] and r['share'] < SHARE, r
    # small: 170 lines tall, at the largest zoom (540 lines of window): 0.31 of its height
    small = track([[1400, 300, 1480, 470]] * 40)
    r = framed(small, 3, 0.5, 2.0); assert not r['ok'] and r['share'] >= SHARE and r['tall'] < TALL, r
    # render.py's window for a player held all through follows him: the centre is his box's centre, a little high
    c, first = centres(stay, 3, 0, 10); assert first == 0 and abs(c[5][0] - 900) < 1 and abs(c[5][1] - 625) < 1, c[5]
    # a shot: the hitter whole, with the racket, and no head cut
    def play(x=900, far=None, hand=None):
        n = 60; b = [x - 100, 400, x + 100, 900]; kp = [[x, 600, .9]] * 17
        if hand: kp = kp[:9] + [[*hand, .9]] + kp[10:]
        tr = {'fps': FPS, 't0': 0.0, 'players': {'3': {'f': [2 * k for k in range(n)], 'box': [b] * n, 'head': [[x, 380]] * n, 'kp': [kp] * n}}}
        if far: tr['unlabelled'] = [{'id': -1, 'zone': 'far', 'f': [2 * k for k in range(n)], 'box': [far] * n, 'head': [[far[0], far[1]]] * n}]
        return tr
    z, why = fit_shot(play(), 3, 0.5, 3.0, 1.6); assert z == ZMIN and not why, (z, why)
    z, why = fit_shot(play(x=130), 3, 0.5, 3.0, 1.6); assert z is None and 'edge' in why, (z, why)      # the racket is behind the film's edge
    z, why = fit_shot(play(far=[1000, 100, 1040, 200]), 3, 0.5, 3.0, 1.6); assert z and z < ZMIN, (z, why)      # a wider look, for the head in the back
    c, why = hold(play(far=[1000, 100, 1040, 200]), 3, centres(play(), 3, 15, 75)[0], 15, 48, *window(z)); assert not why and (c[:, 1] - window(z)[1] / 2 <= 100).all(), why
    c, why = hold(play(hand=(1150, 500)), 3, np.array([[700., 600.]] * 75), 15, 48, 1280, 720); assert not why and c[33, 0] + 640 >= 1150 + 0.3 * 500 - 1, (why, c[33])      # the racket hand is far out
    z, why = fit_shot(play(), 3, 1.2, 3.0, 1.6); assert z is None and 'whole swing' in why, why
    # the top edge cuts only a head that stands in the window: one far beside it does not make the look wider, and one who walks into it does
    z, why = fit_shot(play(far=[1700, 60, 1740, 160]), 3, 0.5, 3.0, 1.6); assert z == ZMIN and not why, (z, why)
    z, why = fit_shot(play(far=[100, 60, 140, 160]), 3, 0.5, 3.0, 1.6); assert z == ZMIN and not why, (z, why)
    walk = play(far=[1700, 60, 1740, 160]); walk['unlabelled'][0].update(box=[[1700 - 14 * k, 60, 1740 - 14 * k, 160] for k in range(60)], head=[[1720 - 14 * k, 60] for k in range(60)]); t = heads(walk, 0, 120, 260, 1540); assert (t[:20] == 360).all() and (t[30:] == 56).all(), t
    # the tall reel shows 920 of the 1920 columns (render.py): a swing of 850 fits, one of 940 does not
    def wide(x): tr = play(); p = tr['players']['3']; p['kp'] = [[[900, 600, .9]] * 9 + [[900 - x, 600, .9], [900 + x, 600, .9]] + [[900, 600, .9]] * 6] * 60; return fit_shot(tr, 3, 0.5, 3.0, 1.6)[0]
    assert os.environ.get('TALL_VIEW') or (wide(275) and not wide(320)), (wide(275), wide(320))
    print('closeup: 15 checks passed')


if __name__ == '__main__':
    _test()
