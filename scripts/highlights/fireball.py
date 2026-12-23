"""The ball on fire: a broadcast "fireball" drawn over the real ball path (FIRE_BALL=1 in render.py).

Two parts:
  1. `fire_trail(...)`: which recent ball points may carry the fire at a moment. Only real observed points of a ball
     flight (never a physics bridge `b3d_bridge`, never a gap fill), the newest at most ~2 source frames old, at most
     `tail_s` of tail, broken at a teleport (> 250 px for one source frame), away from the frame edges, and not a
     slow "ball" on a player or a tail that lies on one player (a hand, a wrist, a leg). A wrong fire on a head or
     the net is worse than a missing one.
  2. `draw_fireball(frame, trail_xy, scale, seed)`: the look. A white-yellow hot core at the ball, an orange-to-red
     flame tail along the path that tapers and fades, a dark smoke wisp at the far end, a soft additive glow and a
     few embers. All work happens in a small ROI around the trail (never the whole frame). The flicker comes from
     `seed` only, so the same seed gives the same pixels (seed it with `seed_of(t)` of the frame time).

Pure numpy + cv2. `draw_fireball` changes `frame` in place inside the ROI and returns it.
"""
import math

import numpy as np

# The same edge limits as tallfollow.clean_ball_track (frame-edge false detections on glass, benches, the bottom edge).
EDGE_LO, EDGE_HI = 80.0, 1840.0
EDGE_Y_LO, EDGE_Y_HI = 40.0, 1040.0
JUMP_PX = 250.0          # a step longer than this for one source frame is a teleport: the tail breaks there
FILL_SIZE = 4.0          # ball_4k / ball_tracknet write size 4.0 on the points they fill between detections
MIN_OBS = 5              # a flight needs this many observed points before it can burn
MIN_TRAVEL = 40.0        # ... and this much travel (source px)
MAX_BODY = 0.5           # ... and at most this share of its points inside player boxes (unverified flights)
MIN_PATH = 10.0          # the tail must move at least this far (source px): a still "ball" is a light or a head
HEAD_SLOW = 8.0          # px per source frame: slower than this inside a player box = no fire (a hand, a head)
BODY_SHARE = 0.75        # a tail with this share of its points inside the same player box is a body part, not a ball
TURN_DEG = 75.0          # the tail breaks where the path turns more than this (a bounce): no V-shaped flame


def depth_scale(v):
    """How big the flame is for a flight whose lowest point on screen is source row `v` (1080 px). A flight that
    stays in the far half (it bounces and is hit there) is far from the camera; a flight that comes down near the
    camera is close. The row of the ball itself is no cue: a lob near the camera is high in the picture.
    0.7 for a far flight (row ~350) to 1.15 for one that reaches row ~950."""
    return float(np.clip(0.7 + 0.45 * (float(v) - 350.0) / 600.0, 0.7, 1.15))


def depth_scale_3d(dist_m, focal_px=1150.0):
    """True 3D perspective flame scale matching real tennis/padel ball diameter (6.54 cm).

    `draw_fireball` renders core radius `4.2 * sc`, so returning `r_ball_1080 / 4.2` keeps the burning core
    locked 1:1 to the real tennis ball's apparent size from far wall (~4 px) to near court (~12 px). Pure."""
    r_ball_1080 = float(focal_px) * 0.0327 / max(2.8, float(dist_m))
    return float(np.clip(r_ball_1080 / 4.2, 0.48, 1.85))


def seed_of(t):
    """A deterministic seed from a frame time in seconds (a re-render gives identical flicker)."""
    return int(round(float(t) * 1000.0)) & 0x7FFFFFFF


# --------------------------------------------------------------------------------------------------------------------
# 1. The points that may burn
# --------------------------------------------------------------------------------------------------------------------

def _observed(p):
    return len(p) < 4 or abs(float(p[3]) - FILL_SIZE) > 1e-6


def _inside_edges(u, v):
    return EDGE_LO <= u <= EDGE_HI and EDGE_Y_LO <= v <= EDGE_Y_HI


def _flight_ok(fl, verified_only):
    if fl.get('b3d_bridge'):
        return False
    if verified_only and not fl.get('b3d_verified'):
        return False
    if not fl.get('b3d_verified') and float(fl.get('body') or 0.0) > MAX_BODY:
        return False
    return True


def fire_trail(flights, t, bt0, bfps, tail_s=0.22, max_age_frames=2.0, boxes=None, verified_only=False):
    """The burning tail at match time `t`: `([(age_frac, u, v), ...] oldest -> newest in source 1920x1080 px, strength,
    depth)`. `depth` is `depth_scale` of the flight (multiply the flame scale with it).

    `([], 0.0, 1.0)` when nothing may burn. `boxes`: the player boxes `[x1, y1, x2, y2, ...]` at `t` (source px), for the
    head guard. `verified_only`: only 3D-verified flights (replays). The head is interpolated between two observed
    points of the same flight that bracket `t` (no extrapolation). `strength` (0..1) fades the fire in over the first
    points of a flight and out when the newest point gets old, so it never pops on or off. Pure.
    """
    bfps = max(1.0, float(bfps))
    t = float(t)
    best, best_key = None, None
    for fl in (flights or []):
        if not _flight_ok(fl, verified_only):
            continue
        obs = [(float(bt0) + float(p[0]) / bfps, float(p[0]), float(p[1]), float(p[2]))
               for p in (fl.get('pts') or []) if len(p) >= 3 and _observed(p) and _inside_edges(float(p[1]), float(p[2]))]
        if len(obs) < MIN_OBS:
            continue
        xs = [o[2] for o in obs]; ys = [o[3] for o in obs]
        if math.hypot(max(xs) - min(xs), max(ys) - min(ys)) < MIN_TRAVEL:
            continue
        obs.sort(key=lambda o: o[0])
        # the newest observed point at or before t
        i = -1
        for k, o in enumerate(obs):
            if o[0] <= t + 0.25 / bfps:
                i = k
            else:
                break
        if i < 0:
            continue
        age_f = (t - obs[i][0]) * bfps
        if age_f > max_age_frames:
            continue
        head = (obs[i][2], obs[i][3])
        if age_f > 0 and i + 1 < len(obs):
            nxt = obs[i + 1]
            gap = nxt[1] - obs[i][1]
            if 0 < gap <= 2.5 and math.hypot(nxt[2] - obs[i][2], nxt[3] - obs[i][3]) <= JUMP_PX * gap:
                w = min(1.0, max(0.0, (t - obs[i][0]) / (nxt[0] - obs[i][0])))
                head = (obs[i][2] + w * (nxt[2] - obs[i][2]), obs[i][3] + w * (nxt[3] - obs[i][3]))
                age_f = 0.0
        # walk back from the head; stop at the tail length, a teleport or a hole of more than 3 frames
        chain = [(t, head[0], head[1])]
        prev_f, prev_u, prev_v = obs[i][1] + max(0.0, (t - obs[i][0]) * bfps), head[0], head[1]
        for k in range(i, -1, -1):
            tp, fk, u, v = obs[k]
            if tp < t - tail_s:
                break
            df = max(prev_f - fk, 0.0)
            if df > 3.0:
                break
            if math.hypot(u - prev_u, v - prev_v) > JUMP_PX * max(1.0, df):
                break
            if (u, v) != (prev_u, prev_v):
                chain.append((tp, u, v))
            prev_f, prev_u, prev_v = fk, u, v
        if len(chain) < 2:
            continue
        chain.reverse()
        # break at a sharp turn (the bounce on the floor or a wall): keep the part after the last turn
        for k in range(len(chain) - 2, 0, -1):
            ax, ay = chain[k][1] - chain[k - 1][1], chain[k][2] - chain[k - 1][2]
            bx, by = chain[k + 1][1] - chain[k][1], chain[k + 1][2] - chain[k][2]
            na, nb = math.hypot(ax, ay), math.hypot(bx, by)
            if na > 1e-6 and nb > 1e-6 and (ax * bx + ay * by) / (na * nb) < math.cos(math.radians(TURN_DEG)):
                chain = chain[k:]
                break
        path = sum(math.hypot(chain[k + 1][1] - chain[k][1], chain[k + 1][2] - chain[k][2]) for k in range(len(chain) - 1))
        if path < MIN_PATH:
            continue
        # head speed (px per source frame) from the last observed step
        dt_last = max(1e-3, (chain[-1][0] - chain[-2][0]) * bfps)
        spd = math.hypot(chain[-1][1] - chain[-2][1], chain[-1][2] - chain[-2][2]) / dt_last
        if boxes and _body_false(chain, spd, boxes):
            continue
        n_obs_so_far = i + 1
        strength = min(1.0, n_obs_so_far / 3.0) * max(0.0, min(1.0, 1.0 - max(0.0, age_f - 0.5) / (max_age_frames + 0.5)))
        trail = [(max(0.0, min(1.0, (t - tp) / max(1e-4, tail_s))), u, v) for tp, u, v in chain]
        key = (len(trail), -age_f)
        if best_key is None or key > best_key:
            best, best_key = (trail, strength, depth_scale(max(ys))), key
    return best if best is not None else ([], 0.0, 1.0)


def _in_box(u, v, b, pad=0.08):
    x1, y1, x2, y2 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
    bw, bh = x2 - x1, y2 - y1
    return bw > 0 and bh > 0 and x1 - pad * bw <= u <= x2 + pad * bw and y1 - pad * bh <= v <= y2 + pad * bh


def _body_false(chain, spd, boxes):
    """True when the head sits on a player (padded box), or half the tail lies on one player. A wrong flame on a leg,
    an arm or a racket is worse than a missing one (owner review, 19 Dec 2026: a flame ran down a leg), so a ball in
    front of a player does not burn. `spd` is kept for the call signature."""
    u, v = chain[-1][1], chain[-1][2]
    for b in boxes:
        if _in_box(u, v, b):
            return True
        if sum(1 for _, cu, cv in chain if _in_box(cu, cv, b)) >= 0.5 * len(chain):
            return True
    return False


def _cam_from_b3d_doc(b3d_doc):
    """Build a `ball_3d.Camera3D` from a `ball3d/<cid>.json` dict (or None). Pure."""
    if not isinstance(b3d_doc, dict):
        return None
    cam_d = b3d_doc.get('camera')
    if not isinstance(cam_d, dict) or not all(k in cam_d for k in ('f', 'C', 'ypr')):
        return None
    import ball_3d
    ypr_rad = [math.radians(float(a)) for a in cam_d['ypr']]
    sz = cam_d.get('size') or [ball_3d.W0, ball_3d.H0]
    return ball_3d.Camera3D(float(cam_d['f']), cam_d['C'], ypr_rad, k1=float(cam_d.get('k1', 0.0)), size=sz, k2=float(cam_d.get('k2') or 0.0))


def fire_trail_3d(b3d_doc, t, tail_s=0.20, play_t0=None, play_t1=None, samples=14, cam=None, allow_blind_sim=True):
    """Continuous 3D-physics-locked fireball trail from `ball3d/<cid>.json` at exact timestamp `t`.

    Drives the fireball directly from `continuous_arcs` (observed 4K + guided-TrackNet + 3D physics bridges)
    so the burning tennis ball stays 100% continuous from `serve_t` to `dead_t` with zero mid-rally on/off
    blinking (owner decision Option 1, 19 Dec 2026), scales 1:1 with true apparent tennis-ball size via 3D
    camera distance + focal length, and renders longer `sim_blind` bridges with a slightly softer flame
    (`0.72` vs `1.0` observed / `0.92` tight bridge). Pass `allow_blind_sim=False` only to hide `sim_blind`.
    Breaks only the flame tail at physical bounce/strike kinks (`TURN_DEG`) while keeping the fiery ball core
    lit continuously through every bounce and hit.
    Returns `([(age_frac, u1080, v1080), ...], strength, depth_scale)`. Pure (no cv2).
    """
    if not isinstance(b3d_doc, dict):
        return [], 0.0, 1.0
    arcs = b3d_doc.get('continuous_arcs') or []
    if not arcs:
        return [], 0.0, 1.0
    cam_obj = cam if cam is not None else _cam_from_b3d_doc(b3d_doc)
    if cam_obj is None:
        return [], 0.0, 1.0

    import ball_3d

    t = float(t)
    t_lo = float(play_t0) if play_t0 is not None else (
        float(b3d_doc['play_t0']) if b3d_doc.get('play_t0') is not None else float(arcs[0]['t0'])
    )
    t_hi = float(play_t1) if play_t1 is not None else (
        float(b3d_doc['play_t1']) if b3d_doc.get('play_t1') is not None else float(arcs[-1]['t1'])
    )
    if t < t_lo - 1e-3 or t > t_hi + 1e-3:
        return [], 0.0, 1.0

    def _is_blind(arc):
        if arc is None:
            return True
        return str(arc.get('source') or '') == 'sim_blind' or (arc.get('sim_confident') is False)

    def _arc_idx_at(tk):
        for idx, a in enumerate(arcs):
            if float(a['t0']) - 1e-3 <= tk <= float(a['t1']) + 1e-3:
                return idx, a
        return -1, None

    head_idx, head_arc = _arc_idx_at(t)
    if head_arc is None:
        return [], 0.0, 1.0
    src = str(head_arc.get('source') or 'observed')
    head_blind = _is_blind(head_arc)
    if not allow_blind_sim and head_blind:
        return [], 0.0, 1.0
    if src.startswith('sim_') and float(head_arc.get('max_z_m') or 0.0) > 6.5:
        return [], 0.0, 1.0

    head_ev = ball_3d.evaluate_arc(head_arc, t)
    head_uv = ball_3d.evaluate_arc_2d(cam_obj, head_arc, t)
    if head_uv is None:
        return [], 0.0, 1.0
    hu, hv = float(head_uv[0]), float(head_uv[1])
    if not (-40.0 <= hu <= ball_3d.W0 + 40.0 and -40.0 <= hv <= ball_3d.H0 + 40.0):
        return [], 0.0, 1.0

    # True 3D camera distance + focal length -> 1:1 apparent tennis-ball flame size
    dist_m = math.sqrt(sum((float(head_ev['pos'][k]) - float(cam_obj.C[k])) ** 2 for k in range(3)))
    dp = depth_scale_3d(dist_m, focal_px=float(getattr(cam_obj, 'f', 1150.0)))

    # Sample evenly backwards across [max(t_lo, t - tail_s) .. t]
    n_s = max(4, int(samples))
    t_start = max(t_lo, t - float(tail_s))
    chain = []
    for k in range(n_s):
        tk = t_start + (t - t_start) * k / float(max(1, n_s - 1))
        _, ak = _arc_idx_at(tk)
        if ak is None or (not allow_blind_sim and _is_blind(ak)):
            chain = []
            continue
        uvk = ball_3d.evaluate_arc_2d(cam_obj, ak, tk)
        if uvk is None:
            continue
        uk, vk = float(uvk[0]), float(uvk[1])
        if chain and math.hypot(uk - chain[-1][1], vk - chain[-1][2]) > 240.0:
            chain = [(tk, uk, vk)]
        else:
            chain.append((tk, uk, vk))

    # Break ONLY the tail at sharp physical bounce/strike kinks so the flame never forms a V
    for k in range(len(chain) - 2, 0, -1):
        ax, ay = chain[k][1] - chain[k - 1][1], chain[k][2] - chain[k - 1][2]
        bx, by = chain[k + 1][1] - chain[k][1], chain[k + 1][2] - chain[k][2]
        na, nb = math.hypot(ax, ay), math.hypot(bx, by)
        if na > 1e-4 and nb > 1e-4 and (ax * bx + ay * by) / (na * nb) < math.cos(math.radians(TURN_DEG)):
            chain = chain[k:]
            break

    # Right on the exact millisecond of serve/bounce/strike, synthesize a tiny tangent tail behind outgoing velocity
    # so the glowing fiery ball core stays 100% continuous (zero 1-frame flicker)!
    if len(chain) < 2 or math.hypot(chain[-1][1] - chain[0][1], chain[-1][2] - chain[0][2]) < 3.0:
        dt_e = 0.025
        p_back, _ = ball_3d.propagate_state(head_ev['pos'], head_ev['vel'], -dt_e, drag_k=float(head_arc.get('drag_k', ball_3d.DRAG_K)))
        uv_back = cam_obj.project(p_back)
        if uv_back is not None and math.hypot(hu - uv_back[0], hv - uv_back[1]) >= 1.0:
            chain = [(max(t_lo, t - dt_e), float(uv_back[0]), float(uv_back[1])), (t, hu, hv)]
        else:
            chain = [(max(t_lo, t - dt_e), hu, hv + 6.0), (t, hu, hv)]

    # Smooth fade-in at serve_t (0.08 s), fade-out at dead_t (0.12 s), and smooth soft brightness on sim_blind bridges
    fade_in = min(1.0, max(0.25, (t - t_lo) / 0.08))
    fade_out = min(1.0, max(0.25, (t_hi - t) / 0.12))
    if not allow_blind_sim:
        if head_idx > 0 and _is_blind(arcs[head_idx - 1]):
            fade_in = min(fade_in, max(0.08, (t - float(head_arc['t0'])) / 0.10))
        if head_idx + 1 < len(arcs) and _is_blind(arcs[head_idx + 1]):
            fade_out = min(fade_out, max(0.08, (float(head_arc['t1']) - t) / 0.10))
        base_st = 1.0 if src in ('observed', 'guided_tracknet', 'guided_4k') else 0.92
    else:
        if head_blind:
            base_st = 0.72
            # Smooth 0.10 s brightness ramp at edges touching observed/confident arcs (never a harsh pop)
            if head_idx > 0 and not _is_blind(arcs[head_idx - 1]):
                u_e = min(1.0, max(0.0, (t - float(head_arc['t0'])) / 0.10))
                base_st = max(base_st, 0.95 - 0.23 * u_e)
            if head_idx + 1 < len(arcs) and not _is_blind(arcs[head_idx + 1]):
                u_e = min(1.0, max(0.0, (float(head_arc['t1']) - t) / 0.10))
                base_st = max(base_st, 0.95 - 0.23 * u_e)
        else:
            base_st = 1.0 if src in ('observed', 'guided_tracknet', 'guided_4k') else 0.92
    strength = base_st * min(fade_in, fade_out)

    trail = [(max(0.0, min(1.0, (t - tp) / max(1e-4, float(tail_s)))), u, v) for tp, u, v in chain]
    return trail, strength, dp


# --------------------------------------------------------------------------------------------------------------------
# 2. The look
# --------------------------------------------------------------------------------------------------------------------

def _palette():
    """256 BGR colours (0..255 float) for heat 0..1: black -> deep red -> red-orange -> orange -> yellow -> white."""
    stops = [(0.00, (0, 0, 0)), (0.16, (8, 14, 110)), (0.34, (6, 42, 215)), (0.52, (10, 105, 255)),
             (0.70, (30, 175, 255)), (0.84, (110, 232, 255)), (0.94, (215, 250, 255)), (1.00, (255, 255, 255))]
    h = np.linspace(0.0, 1.0, 256)
    xs = [s[0] for s in stops]
    lut = np.stack([np.interp(h, xs, [s[1][c] for s in stops]) for c in range(3)], axis=1).astype(np.float32)
    return lut


FIRE_LUT = _palette()
GLOW_BGR = np.array([20, 110, 255], np.float32)      # the additive halo: hot orange
EMBER_BGR = np.array([70, 200, 255], np.float32)


def _resample(xy, step):
    """Points along the polyline `xy` (head first) every `step` px: positions, s in 0..1 (head -> tail), normals."""
    seg = np.diff(xy, axis=0)
    ln = np.hypot(seg[:, 0], seg[:, 1])
    cum = np.concatenate([[0.0], np.cumsum(ln)])
    L = float(cum[-1])
    n = int(max(8, min(420, math.ceil(L / max(step, 1e-3)) + 1)))
    d = np.linspace(0.0, L, n)
    x = np.interp(d, cum, xy[:, 0]); y = np.interp(d, cum, xy[:, 1])
    tx = np.gradient(x); ty = np.gradient(y)
    tn = np.hypot(tx, ty) + 1e-6
    nx, ny = -ty / tn, tx / tn
    return x, y, d / max(L, 1e-6), nx, ny, L


def draw_fireball(frame_bgr, trail_xy, scale=1.0, seed=0, strength=1.0, max_len=None, clip_y=None):
    """Draw the fireball. `trail_xy`: `[(age_frac, x, y), ...]` oldest -> newest in `frame_bgr` px (the newest is
    the ball). `scale`: output px for one px of the 1920x1080 source (the ball is ~8-14 source px wide). `clip_y`:
    optional `(y_min, y_max)` clamping the glow/embers cleanly inside the court picture (never spilling into blurred
    tall-reel borders). Changes the frame in place inside a small ROI and returns it."""
    if frame_bgr is None or not trail_xy or len(trail_xy) < 2 or strength <= 0.01:
        return frame_bgr
    import cv2
    pts = [(float(a), float(x), float(y)) for a, x, y in trail_xy if np.isfinite(x) and np.isfinite(y)]
    if len(pts) < 2:
        return frame_bgr
    H, W = frame_bgr.shape[:2]
    sc = max(0.25, float(scale))
    rng = np.random.default_rng(int(seed) & 0x7FFFFFFF)

    xy = np.array([[p[1], p[2]] for p in pts[::-1]], np.float64)       # head first
    keep = np.concatenate([[True], np.hypot(*np.diff(xy, axis=0).T) > 1e-3])
    xy = xy[keep]
    if len(xy) < 2:
        xy = np.vstack([xy, xy[-1:] + [0.0, 1.0]])
    # a flame of a sensible length: proportional to a real burning tennis ball
    max_len = float(max_len) if max_len else 85.0 * sc
    min_len = 14.0 * sc
    seg_l = np.hypot(*np.diff(xy, axis=0).T)
    cum = np.concatenate([[0.0], np.cumsum(seg_l)])
    if cum[-1] > max_len:
        j = int(np.searchsorted(cum, max_len))
        w = (max_len - cum[j - 1]) / max(seg_l[j - 1], 1e-6)
        xy = np.vstack([xy[:j], xy[j - 1] + w * (xy[j] - xy[j - 1])])
    elif cum[-1] < min_len:
        d = xy[-1] - xy[0]
        nd = float(np.hypot(*d))
        d = d / nd if nd > 1e-3 else np.array([0.0, -1.0])
        xy = np.vstack([xy, xy[0] + d * min_len])
    hx, hy = float(xy[0, 0]), float(xy[0, 1])

    r_head = 4.2 * sc
    glow_sig = 3.2 * sc
    x, y, s, nx, ny, L = _resample(xy, max(0.55, 0.9 * sc))
    # flame licks: a sideways wobble that grows toward the tail, and a slight rise (fire goes up)
    ph1, ph2 = rng.uniform(0, 2 * math.pi, 2)
    k1, k2 = rng.uniform(1.4, 2.2), rng.uniform(3.0, 4.6)
    wob = (0.50 * np.sin(2 * math.pi * k1 * s + ph1) + 0.25 * np.sin(2 * math.pi * k2 * s + ph2)) * r_head * 0.75 * s ** 1.1
    rise = -0.08 * L * s ** 2
    fx = x + nx * wob; fy = y + ny * wob + rise
    flick = 0.88 + 0.12 * np.sin(2 * math.pi * rng.uniform(2.0, 5.0) * s + rng.uniform(0, 6.28))
    rad = r_head * (1.0 + 0.14 * np.exp(-((s - 0.10) / 0.10) ** 2)) * (1.0 - s) ** 0.95 * flick + 0.4 * sc
    heat = (0.14 + 0.86 * (1.0 - s) ** 1.7) * (0.92 + 0.08 * flick)

    # the ROI around everything (the glow and the drifting embers included)
    pad = int(math.ceil(r_head * 1.4 + 2.4 * glow_sig + 4 * sc))
    x0 = int(math.floor(min(fx.min(), x.min()))) - pad; x1 = int(math.ceil(max(fx.max(), x.max()))) + pad
    y0 = int(math.floor(min(fy.min(), y.min()))) - pad - int(8 * sc); y1 = int(math.ceil(max(fy.max(), y.max()))) + pad
    y_lo_c = max(0, int(clip_y[0])) if clip_y is not None else 0
    y_hi_c = min(H, int(clip_y[1])) if clip_y is not None else H
    X0, Y0, X1, Y1 = max(0, x0), max(y_lo_c, y0), min(W, x1), min(y_hi_c, y1)
    if X1 - X0 < 2 or Y1 - Y0 < 2:
        return frame_bgr
    rw, rh = X1 - X0, Y1 - Y0
    # The fire is soft, so its layers are built at a working resolution of about 1.4 px per source px and enlarged;
    # only the final blend runs at the full resolution of the ROI.
    ws = min(1.0, 1.4 / sc)
    lw, lh = max(2, int(math.ceil(rw * ws))), max(2, int(math.ceil(rh * ws)))
    wsc = sc * ws              # working px for one source px
    SH = 4                     # sub-pixel bits for cv2 drawing
    mul = float(1 << SH) * ws

    def P(px, py):
        return (int(round((px - X0) * mul)), int(round((py - Y0) * mul)))

    def R(r):
        return max(1, int(round(r * mul)))

    # heat map (8-bit for anti-aliased discs), tail first so the hotter head overwrites
    hm = np.zeros((lh, lw), np.uint8)
    # two thin tongues that split from the body toward the tail
    for side in (-1.0, 1.0):
        ph = rng.uniform(0, 2 * math.pi)
        tw = side * r_head * (0.45 + 0.75 * s) * s * (0.8 + 0.4 * np.sin(2 * math.pi * rng.uniform(1.5, 3.0) * s + ph))
        tx_, ty_ = fx + nx * tw, fy + ny * tw - 0.04 * L * s ** 2
        for k in range(len(s) - 1, -1, -2):
            if s[k] < 0.15:
                break
            r = max(0.5 * sc, rad[k] * 0.40)
            cv2.circle(hm, P(tx_[k], ty_[k]), R(r), int(255 * heat[k] * 0.72), -1, cv2.LINE_AA, SH)
    for k in range(len(s) - 1, -1, -1):
        cv2.circle(hm, P(fx[k], fy[k]), R(max(0.5 * sc, rad[k])), int(255 * heat[k]), -1, cv2.LINE_AA, SH)
    # the hot core: the ball itself, white
    cv2.circle(hm, P(hx, hy), R(r_head * 0.95), 255, -1, cv2.LINE_AA, SH)
    h = hm.astype(np.float32) * (1.0 / 255.0)

    # turbulence: coarse random noise, smoothly enlarged, bites the cooler edges and the tail (licks, not blotches)
    cell = max(3, int(round(4.0 * wsc)))
    gw, gh = lw // cell + 2, lh // cell + 2
    noise = cv2.resize(rng.uniform(0.45, 1.0, (gh, gw)).astype(np.float32), (gw * cell, gh * cell), interpolation=cv2.INTER_CUBIC)[:lh, :lw]
    yy, xx = np.ogrid[0:lh, 0:lw]
    cxw, cyw = (hx - X0) * ws, (hy - Y0) * ws
    keepc = np.exp(-(((xx - cxw) ** 2 + (yy - cyw) ** 2) / (2.0 * r_head * ws) ** 2)).astype(np.float32)
    h *= keepc + (1.0 - keepc) * (1.0 - (1.0 - noise) * (1.0 - 0.6 * h))
    h = cv2.GaussianBlur(h, (0, 0), max(0.45, 0.7 * wsc))

    # smoke: a soft dark wisp past the far end, drifting up
    sm = np.zeros((lh, lw), np.uint8)
    for k in range(len(s)):
        if s[k] < 0.55:
            continue
        a = (s[k] - 0.55) / 0.45
        cv2.circle(sm, P(fx[k], fy[k] - 4 * sc * a), R(rad[k] * 1.3 + 1.2 * sc), int(105 * a), -1, cv2.LINE_AA, SH)
    smoke = cv2.GaussianBlur(sm.astype(np.float32) * (1.0 / 255.0), (0, 0), max(0.8, 2.2 * wsc)) * 0.45

    # the glow, at a quarter of the working size
    q = 4
    g = cv2.resize(h, (max(1, lw // q), max(1, lh // q)), interpolation=cv2.INTER_AREA)
    g = cv2.GaussianBlur(g, (0, 0), max(0.8, glow_sig * ws / q))
    g = cv2.resize(g, (lw, lh), interpolation=cv2.INTER_LINEAR)

    # embers: a few small hot sparks peeling off the tail and drifting up
    n_e = int(rng.integers(2, 6))
    sp = np.zeros((lh, lw), np.uint8)
    for _ in range(n_e):
        se = float(rng.uniform(0.2, 1.0))
        k = min(len(s) - 1, int(se * (len(s) - 1)))
        off = float(rng.normal(0.0, 1.0)) * rad[k] * 1.2 + math.copysign(rad[k] * 0.7, float(rng.uniform(-1, 1)))
        ex = fx[k] + nx[k] * off + float(rng.normal(0.0, 1.4 * sc))
        ey = fy[k] + ny[k] * off - float(rng.uniform(2.0, 8.0)) * sc * se
        er = float(rng.uniform(0.45, 0.95)) * sc
        cv2.circle(sp, P(ex, ey), R(er), int(255 * rng.uniform(0.75, 1.0)), -1, cv2.LINE_AA, SH)
    spf = sp.astype(np.float32) * (1.0 / 255.0)
    spf = np.clip(spf + 1.6 * cv2.GaussianBlur(spf, (0, 0), 1.6 * wsc), 0.0, 1.2)

    # The layers: keep (what is left of the picture) and add (the light of the fire).
    # 1. smoke darkens, 2. the flame is laid over (saturated colour on any background), 3. glow, core and embers add.
    st = float(max(0.0, min(1.0, strength)))
    hi = np.clip(h * 255.0, 0, 255).astype(np.uint8)
    alpha = np.clip(h * 2.4, 0.0, 1.0) * (0.94 * st)
    keep = (1.0 - smoke * st) * (1.0 - alpha)
    add = FIRE_LUT[hi] * alpha[..., None]
    add += np.outer(np.minimum(g * 1.3, 1.0) * (0.72 * st), GLOW_BGR).reshape(lh, lw, 3)
    add += np.outer(spf * st, EMBER_BGR).reshape(lh, lw, 3)
    add += (np.clip(h - 0.80, 0.0, 1.0) * (1.8 * 255.0 * st))[..., None]
    # the blend at full resolution runs on 8-bit layers (saturating cv2 arithmetic: fast)
    keep8 = cv2.convertScaleAbs(keep, alpha=255.0)
    add8 = cv2.convertScaleAbs(add)
    if (lw, lh) != (rw, rh):
        keep8 = cv2.resize(keep8, (rw, rh), interpolation=cv2.INTER_LINEAR)
        add8 = cv2.resize(add8, (rw, rh), interpolation=cv2.INTER_LINEAR)
    roi = frame_bgr[Y0:Y1, X0:X1]
    frame_bgr[Y0:Y1, X0:X1] = cv2.add(cv2.multiply(roi, cv2.cvtColor(keep8, cv2.COLOR_GRAY2BGR), scale=1.0 / 255.0), add8)
    return frame_bgr
