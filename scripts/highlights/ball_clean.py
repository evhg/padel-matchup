"""Pure-Python helpers for ball_far.py: static net-band suppression and glass-foot bounce recovery.

Addresses two documented far-end ball detector faults in ROADMAP.md (3-4 December 2026):
  1. Static/fluttering false spots (`suppress_static_clusters`):
     On zetn (step 18), 5 of 15 remaining false positives were printed letters on the wind-fluttering
     net band and recurring spots near stationary fixtures. A moving padel ball never stays inside an
     8 px circle across 12+ frames; suppressing tight recurring spatial clusters before `link()` removes
     these false spots cleanly without touching real ball flights.
  2. Missing floor bounces where glass meets floor (`recover_glass_foot_bounces`):
     On match2 points 22, 23, and 38, the ball disappeared for 2-6 frames right at the foot of the far
     back glass (`glass_y`), so `events()` saw no V-turn. Extrapolating the descending approach line and
     ascending departure line across a short gap recovers the turning point `(t, x, y)` and classifies
     whether the turn occurred in front of `glass_y` (`floor_in`) or on the glass (`wall_direct`).

Pure Python, standard library only (runs in CI without NumPy/SciPy; imported by ball_far.py).
"""
import math


def suppress_static_clusters(cands, radius_px=8.0, min_frames=6, min_span_frames=12):
    """Remove recurring stationary/fluttering hot-spots (e.g., printed net-band letters) from per-frame spots.

    `cands`: list per frame of `(x, y, area, score)` candidate spots from `ball_far.spots()`.
    Returns `(cleaned_cands, static_clusters)` without mutating input lists. Pure.
    """
    r2 = float(radius_px) ** 2
    clusters = []  # each: {'cx': float, 'cy': float, 'n': int, 'frames': set[int], 'min_k': int, 'max_k': int}

    for k, spots in enumerate(cands):
        for spot in spots:
            x, y = float(spot[0]), float(spot[1])
            hit = None
            best_d2 = r2 + 1.0
            for cl in clusters:
                d2 = (x - cl['cx']) ** 2 + (y - cl['cy']) ** 2
                if d2 <= r2 and d2 < best_d2:
                    best_d2 = d2
                    hit = cl
            if hit is None:
                clusters.append({'cx': x, 'cy': y, 'n': 1, 'frames': {k}, 'min_k': k, 'max_k': k})
            else:
                n = hit['n'] + 1
                hit['cx'] = (hit['cx'] * hit['n'] + x) / n
                hit['cy'] = (hit['cy'] * hit['n'] + y) / n
                hit['n'] = n
                hit['frames'].add(k)
                if k < hit['min_k']:
                    hit['min_k'] = k
                if k > hit['max_k']:
                    hit['max_k'] = k

    bad = [
        {'cx': round(cl['cx'], 1), 'cy': round(cl['cy'], 1), 'frames': len(cl['frames']), 'span': cl['max_k'] - cl['min_k']}
        for cl in clusters
        if len(cl['frames']) >= int(min_frames) and (cl['max_k'] - cl['min_k']) >= int(min_span_frames)
    ]
    if not bad:
        return [list(spots) for spots in cands], []

    drop_r2 = (float(radius_px) * 1.25) ** 2
    cleaned = []
    for spots in cands:
        keep = []
        for spot in spots:
            x, y = float(spot[0]), float(spot[1])
            if any((x - cl['cx']) ** 2 + (y - cl['cy']) ** 2 <= drop_r2 for cl in bad):
                continue
            keep.append(spot)
        cleaned.append(keep)
    return cleaned, bad


def _fit_line(pts):
    """Ordinary least-squares fit of x(t) and y(t) for [(t, x, y), ...]. Returns (ax, bx, ay, by)."""
    n = len(pts)
    tm = sum(p[0] for p in pts) / n
    xm = sum(p[1] for p in pts) / n
    ym = sum(p[2] for p in pts) / n
    denom = sum((p[0] - tm) ** 2 for p in pts)
    if denom < 1e-12:
        return 0.0, xm, 0.0, ym
    vx = sum((p[0] - tm) * (p[1] - xm) for p in pts) / denom
    vy = sum((p[0] - tm) * (p[2] - ym) for p in pts) / denom
    return vx, xm - vx * tm, vy, ym - vy * tm


def recover_glass_foot_bounces(
    frames,
    glass_y,
    max_gap_frames=8,
    min_side_pts=2,
    min_vy_px_per_s=70.0,
    band_px=55.0,
    glass_tol_px=3.0,
):
    """Recover missing floor bounces where the detector briefly loses the ball at the foot of the far glass.

    `frames`: list of `(t, (x, y) | None)` at 60 fps in full 4K coordinates.
    `glass_y`: y-coordinate of the foot of the far back glass (larger y = closer to camera / on court floor).
    Returns list of recovered bounce dicts. Pure.
    """
    n = len(frames)
    if n < 2 * min_side_pts + 1:
        return []

    out = []
    i = 0
    while i < n:
        if frames[i][1] is not None:
            i += 1
            continue
        # Found start of a None gap [gap_start, gap_end)
        gap_start = i
        while i < n and frames[i][1] is None:
            i += 1
        gap_end = i
        gap_len = gap_end - gap_start
        if gap_len < 1 or gap_len > int(max_gap_frames):
            continue
        if gap_start < min_side_pts or (n - gap_end) < min_side_pts:
            continue

        # Gather up to 4 consecutive visible frames immediately before and after the gap.
        before = []
        j = gap_start - 1
        while j >= 0 and frames[j][1] is not None and len(before) < 4:
            before.append((float(frames[j][0]), float(frames[j][1][0]), float(frames[j][1][1])))
            j -= 1
        before.reverse()

        after = []
        j = gap_end
        while j < n and frames[j][1] is not None and len(after) < 4:
            after.append((float(frames[j][0]), float(frames[j][1][0]), float(frames[j][1][1])))
            j += 1

        if len(before) < min_side_pts or len(after) < min_side_pts:
            continue

        # Must be near the glass-floor zone right around the gap.
        y_pre, y_post = before[-1][2], after[0][2]
        if abs(y_pre - glass_y) > band_px and abs(y_post - glass_y) > band_px:
            continue

        vx1, bx1, vy1, by1 = _fit_line(before)
        vx2, bx2, vy2, by2 = _fit_line(after)

        # In image coordinates, downward toward floor is vy > 0; bouncing back up is vy < 0.
        if vy1 < min_vy_px_per_s or vy2 > -min_vy_px_per_s:
            continue

        # Solve y_in(t*) == y_out(t*) -> (vy1 - vy2) * t* = by2 - by1
        dv = vy1 - vy2
        if abs(dv) < 1e-6:
            continue
        t_star = (by2 - by1) / dv
        t_lo = before[-1][0] - 0.005
        t_hi = after[0][0] + 0.005
        if not (t_lo <= t_star <= t_hi):
            continue

        y_star = vy1 * t_star + by1
        x_star = 0.5 * ((vx1 * t_star + bx1) + (vx2 * t_star + bx2))
        # Sanity check: x extrapolations must agree reasonably well (< 60 px gap).
        if abs((vx1 * t_star + bx1) - (vx2 * t_star + bx2)) > 60.0:
            continue
        # Recovered turning point must lie at or below the flanking points (true V bottom).
        if y_star < max(y_pre, y_post) - 2.0:
            continue

        dist_px = y_star - float(glass_y)
        call = 'floor_in' if dist_px >= -float(glass_tol_px) else 'wall_direct'
        out.append({
            'kind': 'recovered_bounce',
            't': round(t_star, 4),
            'x': round(x_star, 1),
            'y': round(y_star, 1),
            'dist_from_glass_px': round(dist_px, 1),
            'call': call,
            'gap_frames': gap_len,
        })

    return out


def far_crop_from_court(court, width_4k=3840, height_4k=2160):
    """Derive 4K `(far_crop, far_y)` for `ball_far.track`/`describe` from a 1920x1080 `court.json` dict. Pure.

    Returns `{'far_crop': [x0, y0, w, h], 'far_y': [glass_y, net_y]}` in 4K pixels (16-px aligned crop,
    capped to `<= 2048x800` for bounded ffmpeg RAM), or `None` if court fields are missing or implausible.
    """
    if not isinstance(court, dict):
        return None
    try:
        far_top = float(court['FAR_TOP_Y'])
        net_foot = float(court['NET_FOOT_Y'])
        post_l = float(court.get('POST_L', court.get('FAR_L0')))
        post_r = float(court.get('POST_R', court.get('FAR_R0')))
    except (KeyError, TypeError, ValueError):
        return None
    sx = float(width_4k) / 1920.0
    sy = float(height_4k) / 1080.0
    glass_y = int(round(far_top * sy))
    net_y = int(round(net_foot * sy))
    if not (0 < glass_y < net_y < height_4k) or post_r <= post_l:
        return None
    x0 = max(0, (int(round(post_l * sx)) - 48) & ~15)
    x1 = min(int(width_4k), (int(round(post_r * sx)) + 48 + 15) & ~15)
    w = min(2048, x1 - x0) & ~15
    y0 = max(0, (glass_y - 380) & ~15)
    y1 = min(int(height_4k), (net_y + 80 + 15) & ~15)
    h = min(800, y1 - y0) & ~15
    if w < 320 or h < 240:
        return None
    return {'far_crop': [x0, y0, w, h], 'far_y': [glass_y, net_y]}
