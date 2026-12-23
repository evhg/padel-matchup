"""Native 4K 60 fps full-court padel ball tracker for selected highlight clips (v8f).

Standing Order 12: real 4K pixels only — 1080p `ball.py` achieved only 19–48% rally ball coverage on sunlit
4K matches and produced false tracks on moving wrists, rackets, skirts, and heads (AH68).

For each selected reel clip (~20–25 s, ~150 s total across 6 clips), this module:
  1. Streams native 4K 60 fps frames (`3840x2160 @ 59.94 fps`) from `clean4k.mp4` (or matching 4K piece in
     `index.json`) with a 9-frame rolling buffer (~250 MB peak RAM).
  2. Extracts two-cue ball candidates in 4K and maps coordinates into 1920x1080 design space (100% drop-in
     with `tallfollow.py`, `render.py`, `score_bridge.py`, and `reel_qa.py`):
       - Cue A (Strict): moving yellow-green + local yellow contrast (`yellow - local_mean(yellow)`) so pale
         balls against sunlit white back glass are detected.
       - Cue B (Loose): compact moving high-lob / fast-streak blobs against bright sky/glass, used to extend
         strict tracks or form smooth open-air parabolic arcs.
  3. Suppresses static fluttering clusters (`ball_clean.suppress_static_clusters`: net letters, lights).
  4. Links 60 fps parabolic flights, extends bidirectionally through loose spots, fills short <= 4-frame gaps,
     and REJECTS player-box-interior false flights (`>= 55%` inside any player box from `tracks/cN.json`
     without sustained open-air travel), eliminating wrist/leg/skirt/racket/head false positives.
  5. Writes `match/ball4k/cN.npz` with `flights`, `path`, `t0`, `fps`, `source='4k'`.

Pure stdlib at import time (pure helpers run in CI without numpy/cv2). Heavy CV runs only in `track_clip_4k`.
usage: python3 ball_4k.py --work <work_dir> [--clips c0,c1,...] [--force]
"""
import argparse
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ball_clean
import court_file

W_DESIGN, H_DESIGN = 1920.0, 1080.0


def filter_flights_against_boxes(
    flights,
    track_frames,
    t0,
    bt0,
    fps=30.0,
    bfps=59.94,
    pad_frac=0.12,
    max_body_frac=0.75,
    soft_body_frac=0.55,
    min_flight_travel=160.0,
    min_open_air_pts=4,
    min_open_air_travel=120.0,
):
    """Reject false flights stuck inside player bounding boxes (wrists, legs, skirts, rackets, heads).

    Rejects a flight if:
      - `>= max_body_frac` (0.75) of checked points lie inside any player box (padded by `pad_frac=0.12`), OR
      - `>= soft_body_frac` (0.55) lie inside a player box AND total flight travel `< min_flight_travel` (160 px),
    UNLESS it exits into open air with `>= min_open_air_pts` consecutive outside-box points traveling
    `>= min_open_air_travel` px (preserving real serves & fast volleys crossing a player silhouette). Pure.
    """
    n_tr = len(track_frames or [])
    if n_tr == 0:
        return list(flights or [])
    fps_f = max(1.0, float(fps))
    bfps_f = max(1.0, float(bfps))
    kept = []
    for fl in (flights or []):
        pts = fl.get('pts') or []
        nb_ok = bool(fl.get('neighbour_ok'))
        if len(pts) < 2:
            continue
        if len(pts) == 2 and not nb_ok:
            continue
        xs_all = [float(p[1]) for p in pts if len(p) >= 3]
        ys_all = [float(p[2]) for p in pts if len(p) >= 3]
        tot_trv = math.hypot(max(xs_all) - min(xs_all), max(ys_all) - min(ys_all)) if len(xs_all) >= 2 else 0.0
        y_avg = (sum(ys_all) / float(len(ys_all))) if ys_all else 999.0
        req_3_trv = 45.0 if y_avg < 580.0 else 65.0
        if len(pts) == 3 and not nb_ok and tot_trv < req_3_trv:
            continue
        checked = 0
        inside = 0
        cur_open = []
        best_open = []
        for p in pts:
            if len(p) < 3:
                continue
            fr_t = float(bt0) + float(p[0]) / bfps_f
            q = int(round((fr_t - float(t0)) * fps_f))
            if not (0 <= q < n_tr):
                cur_open.append((float(p[1]), float(p[2])))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)
                continue
            fmap = track_frames[q] or {}
            if not fmap:
                cur_open.append((float(p[1]), float(p[2])))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)
                continue
            checked += 1
            bx, by = float(p[1]), float(p[2])
            hit = False
            for box in fmap.values():
                if len(box) < 4:
                    continue
                x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                pw = (x1 - x0) * float(pad_frac)
                ph = (y1 - y0) * float(pad_frac)
                if (x0 - pw) <= bx <= (x1 + pw) and (y0 - ph) <= by <= (y1 + ph):
                    hit = True
                    break
            if hit:
                inside += 1
                cur_open = []
            else:
                cur_open.append((bx, by))
                if len(cur_open) > len(best_open):
                    best_open = list(cur_open)

        if len(pts) <= 3:
            if inside == 0:
                kept.append(fl)
            continue
        if checked < 4:
            kept.append(fl)
            continue
        frac = inside / float(checked)
        is_body_stuck = (frac >= float(max_body_frac)) or (frac >= float(soft_body_frac) and tot_trv < float(min_flight_travel))
        if not is_body_stuck:
            kept.append(fl)
            continue
        # Allow only if it has a clean open-air exit arc (e.g., serve launched from near body)
        if len(best_open) >= int(min_open_air_pts):
            trv_open = math.hypot(best_open[-1][0] - best_open[0][0], best_open[-1][1] - best_open[0][1])
            if trv_open >= float(min_open_air_travel):
                kept.append(fl)
    return kept


def resolve_hires_source(work_dir, t0, t1):
    """Find the best 4K video file covering `[t0, t1]` via `index.json` or `clean4k.mp4`, else `proxy.mp4`. Pure-ish."""
    idx_path = os.path.join(work_dir, 'index.json')
    if os.path.isfile(idx_path):
        try:
            idx = json.load(open(idx_path))
            for name, entry in sorted(idx.items()):
                fpath = os.path.join(work_dir, name)
                if not os.path.isfile(fpath):
                    continue
                start = float(entry.get('start', 0.0))
                if start > float(t0) + 0.05:
                    continue
                dur = entry.get('dur')
                if dur is None:
                    r = subprocess.run(
                        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', fpath],
                        capture_output=True, text=True,
                    )
                    if r.returncode == 0 and r.stdout.strip():
                        dur = float(r.stdout.strip().splitlines()[0])
                if dur is None or float(t1) <= start + float(dur) + 0.2:
                    return {'file': fpath, 'shift': start, 'hires': True}
        except Exception:
            pass
    c4k = os.path.join(work_dir, 'clean4k.mp4')
    if os.path.isfile(c4k):
        return {'file': c4k, 'shift': 0.0, 'hires': True}
    proxy = os.path.join(work_dir, 'proxy.mp4')
    return {'file': proxy, 'shift': 0.0, 'hires': False}


def _probe_video(path):
    r = subprocess.run(
        [
            'ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height,r_frame_rate',
            '-of', 'json', path,
        ],
        capture_output=True, text=True, check=True,
    )
    st = json.loads(r.stdout)['streams'][0]
    a, b = st['r_frame_rate'].split('/')
    return int(st['width']), int(st['height']), float(a) / float(b)


def _fit_poly(ts, vals, deg=2):
    """Pure-Python 1D polynomial fit (deg 1 or 2) for linking without requiring numpy at import time."""
    n = len(ts)
    if n < 2:
        return (vals[-1], 0.0, 0.0)
    if deg == 1 or n < 3:
        tm = sum(ts) / n
        vm = sum(vals) / n
        den = sum((t - tm) ** 2 for t in ts)
        if den < 1e-9:
            return (vm, 0.0, 0.0)
        b = sum((t - tm) * (v - vm) for t, v in zip(ts, vals)) / den
        return (vm - b * tm, b, 0.0)
    # Normal equations for quadratic c0 + c1*t + c2*t^2 centered around t0 for numerical stability
    t0 = ts[0]
    u = [t - t0 for t in ts]
    s0 = float(n)
    s1 = sum(u)
    s2 = sum(x * x for x in u)
    s3 = sum(x * x * x for x in u)
    s4 = sum(x * x * x * x for x in u)
    y0 = sum(vals)
    y1 = sum(x * v for x, v in zip(u, vals))
    y2 = sum(x * x * v for x, v in zip(u, vals))
    # 3x3 Gaussian elimination
    A = [[s0, s1, s2, y0], [s1, s2, s3, y1], [s2, s3, s4, y2]]
    for i in range(3):
        piv = max(range(i, 3), key=lambda r: abs(A[r][i]))
        A[i], A[piv] = A[piv], A[i]
        if abs(A[i][i]) < 1e-12:
            return _fit_poly(ts, vals, deg=1)
        div = A[i][i]
        for j in range(i, 4):
            A[i][j] /= div
        for r in range(3):
            if r != i:
                fac = A[r][i]
                for j in range(i, 4):
                    A[r][j] -= fac * A[i][j]
    c0, c1, c2 = A[0][3], A[1][3], A[2][3]
    # Shift back: c0 + c1*(t-t0) + c2*(t-t0)^2
    return (c0 - c1 * t0 + c2 * t0 * t0, c1 - 2.0 * c2 * t0, c2)


def _eval_poly(c, t):
    return c[0] + c[1] * t + c[2] * t * t


def link_60fps_flights(
    strict_cands,
    loose_cands=None,
    fps=59.94,
    min_len=5,
    max_step_1080=135.0,
    max_miss=7,
    fill_gap=6,
    allow_loose_seeds=True,
    allow_skip1_seeds=False,
):
    """Link per-frame 1920x1080-space ball candidates into smooth parabolic flights (pure Python).

    `strict_cands`: list per frame of `(x, y, score, area, in_body)`.
    `loose_cands`: optional list per frame of `(x, y, score, area, in_body)` used to extend strict
    tracks, fill short occlusions, and (when `allow_loose_seeds=True`) seed clean open-air parabolic
    arcs (`in_body == 0`, `>= 6` pts, `>= 85 px` travel). Neural trackers pass `allow_loose_seeds=False`
    and `allow_skip1_seeds=True` so 1-frame misses never drop valid ballistic arcs while loose peaks
    only bridge occlusions. Pure.
    """
    n = len(strict_cands or [])
    if n < min_len:
        return []
    loose = loose_cands if loose_cands is not None else [[] for _ in range(n)]
    is_30 = float(fps) <= 35.0
    scale_step = float(max_step_1080) * (60.0 / max(24.0, float(fps)))

    def _collect_seeds(pool_src, tier_id, open_air_only=False):
        out_s = []
        # Always check consecutive triples (0, 1, 2); optionally check 1-frame-gap triples (0, 1, 3) and (0, 2, 3)
        patterns = ((1, 2),) if not (allow_skip1_seeds and not open_air_only) else ((1, 2), (1, 3), (2, 3))
        for i in range(n - 2):
            A = pool_src[i]
            if not A:
                continue
            for db, dd in patterns:
                if i + dd >= n:
                    continue
                B = pool_src[i + db]
                D = pool_src[i + dd]
                if not (B and D):
                    continue
                gap_bonus = 0.0 if (db == 1 and dd == 2) else 0.35
                for ka, a in enumerate(A):
                    if open_air_only and float(a[4]) > 0.0:
                        continue
                    for kb, b in enumerate(B):
                        if open_air_only and float(b[4]) > 0.0:
                            continue
                        vx = (b[0] - a[0]) / float(db)
                        vy = (b[1] - a[1]) / float(db)
                        s = math.hypot(vx, vy)
                        if s < (3.0 if open_air_only else 0.8) or s > scale_step:
                            continue
                        dt_bd = float(dd - db)
                        px = b[0] + vx * dt_bd
                        py = b[1] + vy * dt_bd
                        base_t = (3.0 if open_air_only else (4.8 if is_30 else 3.5))
                        slope_t = 0.24 if is_30 else 0.18
                        tol = (base_t + slope_t * s) * (1.25 if (db > 1 or dt_bd > 1.0) else 1.0)
                        for kd, d in enumerate(D):
                            if open_air_only and float(d[4]) > 0.0:
                                continue
                            err = math.hypot(d[0] - px, d[1] - py)
                            if err <= tol:
                                sc = gap_bonus + err / tol - 0.002 * (a[2] + b[2] + d[2])
                                out_s.append((sc, [(i, tier_id, ka, a), (i + db, tier_id, kb, b), (i + dd, tier_id, kd, d)]))
        out_s.sort(key=lambda x: x[0])
        return out_s

    used_strict = set()
    used_loose = set()
    raw_flights = []

    def _grow(seed_pts):
        tr = list(seed_pts)
        for direction in (1, -1):
            miss = 0
            while miss < int(max_miss):
                last = tr[-1] if direction == 1 else tr[0]
                f = last[0] + direction * (miss + 1)
                if not (0 <= f < n):
                    break
                tail = tr[-7:] if direction == 1 else tr[:7]
                ts = [float(p[0]) for p in tail]
                xs = [float(p[3][0]) for p in tail]
                ys = [float(p[3][1]) for p in tail]
                deg = 2 if len(tail) >= 5 else 1
                cx = _fit_poly(ts, xs, deg)
                cy = _fit_poly(ts, ys, deg)
                pred_x, pred_y = _eval_poly(cx, float(f)), _eval_poly(cy, float(f))
                v = math.hypot(
                    _eval_poly(cx, float(last[0])) - _eval_poly(cx, float(last[0] - direction)),
                    _eval_poly(cy, float(last[0])) - _eval_poly(cy, float(last[0] - direction)),
                )
                tol = (6.5 + 0.24 * v + 3.8 * miss) if is_30 else (5.0 + 0.18 * v + 3.0 * miss)
                best = None
                for tier, pool, used_set, t_mult in ((0, strict_cands[f], used_strict, 1.0), (1, loose[f], used_loose, 0.90)):
                    for k_idx, cand in enumerate(pool):
                        if (f, k_idx) in used_set:
                            continue
                        d = math.hypot(cand[0] - pred_x, cand[1] - pred_y)
                        if d <= tol * t_mult and (best is None or (tier, d) < (best[0], best[1])):
                            best = (tier, d, k_idx, cand)
                    if best is not None and best[0] == 0:
                        break
                if best is None:
                    miss += 1
                    continue
                item = (f, best[0], best[2], best[3])
                if direction == 1:
                    tr.append(item)
                else:
                    tr.insert(0, item)
                miss = 0
        return tr

    def _accept_seeds(seeds_list, loose_seeded=False):
        req_len = max(int(min_len), 6) if loose_seeded else int(min_len)
        req_trv = 85.0 if loose_seeded else 28.0
        for _, sd in seeds_list:
            if any(((p[0], p[2]) in (used_loose if p[1] == 1 else used_strict)) for p in sd):
                continue
            tr = _grow(sd)
            n_pts = len(tr)
            if n_pts < req_len:
                continue
            xs = [p[3][0] for p in tr]
            ys = [p[3][1] for p in tr]
            ts = [float(p[0]) for p in tr]
            travel = math.hypot(xs[-1] - xs[0], ys[-1] - ys[0])
            span = ts[-1] - ts[0] + 1.0
            fill_r = n_pts / span
            if travel < req_trv or fill_r < (0.50 if loose_seeded else 0.42):
                continue
            body_mean = sum(float(p[3][4]) for p in tr) / n_pts
            if loose_seeded and body_mean > 0.20:
                continue
            # Reject loose-only false arcs high in outer roof trusses / adjacent courts
            if loose_seeded and max(ys) < 340.0 and (min(xs) < 420.0 or max(xs) > 1500.0):
                continue
            cx = _fit_poly(ts, xs, 2 if n_pts >= 5 else 1)
            cy = _fit_poly(ts, ys, 2 if n_pts >= 5 else 1)
            res = math.sqrt(sum((_eval_poly(cx, t) - x) ** 2 + (_eval_poly(cy, t) - y) ** 2 for t, x, y in zip(ts, xs, ys)) / n_pts)
            res_lim = (4.0 + 0.02 * travel) if loose_seeded else (4.5 + 0.025 * travel)
            if res > res_lim:
                continue
            for f, tier, k_idx, _ in tr:
                if tier == 0:
                    used_strict.add((f, k_idx))
                else:
                    used_loose.add((f, k_idx))
            pts_filled = []
            for idx_i, p in enumerate(tr):
                pts_filled.append([int(p[0]), round(float(p[3][0]), 2), round(float(p[3][1]), 2), round(math.sqrt(max(1.0, float(p[3][3]))), 2), round(float(p[3][2]), 1)])
                if idx_i + 1 < len(tr):
                    fa, fb = tr[idx_i][0], tr[idx_i + 1][0]
                    if 1 < fb - fa <= int(fill_gap) + 1:
                        sub = tr[max(0, idx_i - 2):min(len(tr), idx_i + 4)]
                        st_ = [float(q[0]) for q in sub]
                        sx_ = [float(q[3][0]) for q in sub]
                        sy_ = [float(q[3][1]) for q in sub]
                        fcx = _fit_poly(st_, sx_, 2 if len(sub) >= 4 else 1)
                        fcy = _fit_poly(st_, sy_, 2 if len(sub) >= 4 else 1)
                        for fk in range(fa + 1, fb):
                            pts_filled.append([int(fk), round(_eval_poly(fcx, float(fk)), 2), round(_eval_poly(fcy, float(fk)), 2), 4.0, round(float(p[3][2]) * 0.8, 1)])
            pts_filled.sort(key=lambda r: r[0])
            peaks = sorted(float(p[3][2]) for p in tr)
            peak_med = peaks[len(peaks) // 2]
            raw_flights.append({
                'f0': int(pts_filled[0][0]),
                'f1': int(pts_filled[-1][0]),
                'pts': pts_filled,
                'n': len(pts_filled),
                'travel': round(travel, 1),
                'res': round(res, 2),
                'peak': round(peak_med, 1),
                'fill': round(fill_r, 3),
                'body': round(body_mean, 3),
            })

    _accept_seeds(_collect_seeds(strict_cands, 0, open_air_only=False), loose_seeded=False)
    if allow_loose_seeds:
        _accept_seeds(_collect_seeds(loose, 1, open_air_only=True), loose_seeded=True)

    # Assign frame ownership (strongest flight wins overlapping frames)
    raw_flights.sort(key=lambda fl: fl['f0'])
    owner = [-1] * n
    order = sorted(range(len(raw_flights)), key=lambda j: -(raw_flights[j]['n'] * max(1.0, raw_flights[j]['peak'])))
    for j in order:
        for pt in raw_flights[j]['pts']:
            f = int(pt[0])
            if 0 <= f < n and owner[f] < 0:
                owner[f] = j
    for j, fl in enumerate(raw_flights):
        fl['own'] = sum(1 for pt in fl['pts'] if 0 <= int(pt[0]) < n and owner[int(pt[0])] == j)
    return raw_flights


def _extract_4k_candidates(video_path, t0, dur, width, height, fps, net_y_design=574.0):
    """Stream frames from `video_path` with a 9-frame rolling buffer and return `(strict_cands, loose_cands)` in 1920x1080 space."""
    import cv2
    import numpy as np

    sx = W_DESIGN / float(width)
    sy = H_DESIGN / float(height)
    area_scale = (float(width) / W_DESIGN) * (float(height) / H_DESIGN)
    min_area = max(3, int(round(3.0 * area_scale)))
    max_area = int(round(900.0 * area_scale))
    max_dim = int(round(120.0 * (float(width) / W_DESIGN)))
    ker_body = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))
    body_area_thr = int(round(650.0 * area_scale))
    net_y_src = int(round(float(net_y_design) / sy))
    blur_k = 25 if width >= 3000 else 15

    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin',
        '-ss', f'{max(0.0, float(t0)):.3f}',
        '-t', f'{float(dur):.3f}',
        '-i', str(video_path),
        '-map', '0:v:0',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-',
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = width * height * 3

    Y_buf = {}
    G_buf = {}
    LAG = 4
    n = 0
    done = 0
    strict_all = []
    loose_all = []

    def _get(buf, idx):
        lo_k = min(buf)
        hi_k = max(buf)
        return buf[min(max(idx, lo_k), hi_k)]

    def _process(i):
        g_cur = _get(G_buf, i)
        # Moving-body mask (large moving person regions)
        m_a = cv2.absdiff(g_cur, _get(G_buf, i - 2))
        m_b = cv2.absdiff(g_cur, _get(G_buf, i + 2))
        mov_min = cv2.min(m_a, m_b)
        mov_max = cv2.max(m_a, m_b)
        bm = (mov_max > 15).astype(np.uint8)
        bm = cv2.morphologyEx(bm, cv2.MORPH_CLOSE, ker_body)
        n_cc, lab_b, st_b, _ = cv2.connectedComponentsWithStats(bm, 8)
        big = np.zeros(n_cc, np.uint8)
        if n_cc > 1:
            big[1:] = st_b[1:, cv2.CC_STAT_AREA] >= body_area_thr
        body_mask = cv2.dilate(big[lab_b], ker_body)

        # Cue A (Strict): temporal yellow diff + local yellow contrast (catches sunlit far-court balls!)
        y_cur = _get(Y_buf, i)
        dy2 = y_cur - np.maximum(_get(Y_buf, i - 2), _get(Y_buf, i + 2))
        dy4 = y_cur - np.maximum(_get(Y_buf, i - 4), _get(Y_buf, i + 4))
        dy = np.clip(np.maximum(dy2, dy4), 0, 255).astype(np.uint8)
        y_blur = cv2.boxFilter(y_cur.astype(np.float32), -1, (blur_k, blur_k))
        y_loc = np.clip(y_cur.astype(np.float32) - y_blur, 0, 255).astype(np.uint8)

        strict_m = (((dy >= 9) & (mov_min >= 6)) | ((y_loc >= 10) & (mov_min >= 9))).astype(np.uint8)
        strict_sc = np.maximum(dy, y_loc)

        # Cue B (Loose): compact moving blobs across the ENTIRE court (catches bright-sky lobs AND fast blurred near drives!)
        loose_m = ((mov_min >= 12) & (strict_m == 0)).astype(np.uint8)

        def _extract(mask, score_img, cap):
            nc, lab, st, _ = cv2.connectedComponentsWithStats(mask, 8)
            out = []
            if nc <= 1:
                return out
            # Vectorized pre-filter in numpy: NEVER drop a 4K frame just because nc > 600 small noise specks exist!
            areas = st[1:, cv2.CC_STAT_AREA]
            ws = st[1:, cv2.CC_STAT_WIDTH]
            hs = st[1:, cv2.CC_STAT_HEIGHT]
            max_wh = np.maximum(ws, hs)
            min_wh = np.maximum(1, np.minimum(ws, hs))
            keep_m = (
                (areas >= min_area)
                & (areas <= max_area)
                & (max_wh <= max_dim)
                & ((max_wh <= 6.0 * min_wh) | (areas <= min_area * 4))
            )
            valid_ids = np.flatnonzero(keep_m) + 1
            if len(valid_ids) == 0:
                return out
            if len(valid_ids) > 160:
                # Keep the most compact ball-sized blobs first if a noisy frame has many valid CCs
                # (prefer areas near typical 4K padel ball ~12..180 px^2)
                order_v = np.argsort(np.abs(areas[valid_ids - 1].astype(np.float32) - 40.0 * area_scale))
                valid_ids = valid_ids[order_v[:160]]
            for j in valid_ids:
                x, y, w, h, area = st[j]
                sub = score_img[y:y + h, x:x + w] * (lab[y:y + h, x:x + w] == j)
                pk = float(sub.max())
                wsum = float(sub.sum()) + 1e-6
                cx = x + float((sub.sum(0) * np.arange(w)).sum() / wsum)
                cy = y + float((sub.sum(1) * np.arange(h)).sum() / wsum)
                inb = float(body_mask[min(height - 1, int(cy)), min(width - 1, int(cx))])
                out.append((cx * sx, cy * sy, pk, float(area) / area_scale, inb))
            out.sort(key=lambda c: -c[2] * min(1.0, c[3] / 8.0))
            return out[:cap]

        strict_all.append(_extract(strict_m, strict_sc, 24))
        loose_all.append(_extract(loose_m, mov_min, 28))

    try:
        while True:
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            im = np.frombuffer(raw, np.uint8).reshape(height, width, 3)
            b = im[:, :, 0].astype(np.int16)
            g = im[:, :, 1].astype(np.int16)
            r = im[:, :, 2].astype(np.int16)
            Y_buf[n] = np.minimum(r, g) - b
            G_buf[n] = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            n += 1
            while done + LAG < n:
                _process(done)
                for buf in (Y_buf, G_buf):
                    for k_old in [k for k in buf if k < done - LAG]:
                        del buf[k_old]
                done += 1
        while done < n:
            _process(done)
            done += 1
    finally:
        proc.stdout.close()
        proc.wait()

    # Suppress static fluttering clusters (lights, net letters) in 1920x1080 space before linking
    strict_clean, _ = ball_clean.suppress_static_clusters(strict_all, radius_px=6.0, min_frames=8, min_span_frames=18)
    loose_clean, _ = ball_clean.suppress_static_clusters(loose_all, radius_px=6.0, min_frames=8, min_span_frames=18)
    return strict_clean, loose_clean


def track_clip_4k(work_dir, clip_id, t0, t1, track_json=None, out_npz=None, net_y=574.0):
    """Run native 4K 60 fps full-court ball tracking for one clip and save `match/ball4k/<clip_id>.npz`."""
    import numpy as np
    from closeup import track_at

    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    if out_npz is None:
        out_dir = os.path.join(match_dir, 'ball4k')
        os.makedirs(out_dir, exist_ok=True)
        out_npz = os.path.join(out_dir, f'{clip_id}.npz')
    else:
        os.makedirs(os.path.dirname(os.path.abspath(out_npz)), exist_ok=True)

    src = resolve_hires_source(work_dir, t0, t1)
    w, h, fps = _probe_video(src['file'])
    dur = max(0.5, float(t1) - float(t0))
    strict_c, loose_c = _extract_4k_candidates(src['file'], float(t0) - src['shift'], dur, w, h, fps, net_y_design=net_y)
    flights = link_60fps_flights(strict_c, loose_c, fps=fps)

    # Filter out player-box-interior false flights using tracks/cN.json when present
    trf = track_json or os.path.join(match_dir, 'tracks', f'{clip_id}.json')
    before_n = len(flights)
    if os.path.isfile(trf):
        tr = json.load(open(trf))
        tr_t0 = float(tr.get('t0') or 0.0)
        tr_fps = float(tr.get('fps') or (30000.0 / 1001.0))
        nf_tr = int(math.ceil(dur * tr_fps)) + 2
        off = int(round((float(t0) - tr_t0) * tr_fps))
        frames_tr = [track_at(tr, q + off) for q in range(nf_tr)]
        flights = filter_flights_against_boxes(flights, frames_tr, float(t0), float(t0), fps=tr_fps, bfps=fps)

    n_frames = len(strict_c)
    path = np.full((n_frames, 3), np.nan, np.float32)
    for fl in sorted(flights, key=lambda f: f.get('own', 0)):
        for pt in fl.get('pts') or []:
            fk = int(pt[0])
            if 0 <= fk < n_frames:
                path[fk] = [float(pt[1]), float(pt[2]), float(pt[3])]

    tmp_npz = out_npz + '.tmp.npz'
    np.savez_compressed(
        tmp_npz,
        t0=float(t0),
        fps=float(fps),
        path=path,
        flights=json.dumps(flights),
        source=('4k' if src['hires'] else 'proxy'),
    )
    os.replace(tmp_npz, out_npz)
    cov = float(np.isfinite(path[:, 0]).mean()) if n_frames > 0 else 0.0
    print(
        f"ball_4k {clip_id} ({w}x{h}@{fps:.2f}fps, {'4K' if src['hires'] else 'proxy'}): "
        f"{len(flights)}/{before_n} flights kept after box filter, coverage={cov:.1%} ({int(np.isfinite(path[:, 0]).sum())}/{n_frames}f)",
        flush=True,
    )
    return {'clip_id': clip_id, 'file': out_npz, 'flights': len(flights), 'dropped_body': before_n - len(flights), 'coverage': round(cov, 4)}


def ensure_ball4k_for_points(work_dir, pts_doc, stretches=None, force=False, backend='auto'):
    """Ensure `match/ball4k/cN.npz` exists for every clip in `pts_doc` ($0 API).

    When `backend` is `'auto'` (default) or `'tracknet'`, prefers the 2-view native-4K neural tracker
    (`ball_tracknet.ensure_tracknet_for_points` on MPS/CUDA/CPU) and falls back cleanly to classical
    4K color/motion tracking (`track_clip_4k`) only if PyTorch or weights are unavailable.
    """
    bk = str(backend or os.environ.get('BALL_BACKEND', 'auto')).strip().lower()
    if bk in ('auto', 'tracknet'):
        try:
            import ball_tracknet
            if ball_tracknet.is_available():
                return ball_tracknet.ensure_tracknet_for_points(work_dir, pts_doc, stretches=stretches, force=force)
        except Exception as exc:
            if bk == 'tracknet':
                raise
            print(f'ball_4k: TrackNet unavailable ({exc}); falling back to classical 4K tracker', flush=True)

    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    court_f = os.path.join(work_dir, 'court.json')
    code_mtime = os.path.getmtime(os.path.abspath(__file__))
    net_y = 574.0
    if os.path.isfile(court_f):
        try:
            net_y = float(court_file.load_court(court_f).get('NET_FOOT_Y', net_y))
        except Exception:
            pass
    results = []
    for p in (pts_doc or {}).get('points') or []:
        if not isinstance(p, dict) or 'id' not in p:
            continue
        cid = str(p['id'])
        out_npz = os.path.join(match_dir, 'ball4k', f'{cid}.npz')
        if os.path.isfile(out_npz) and not force and os.path.getmtime(out_npz) >= code_mtime:
            results.append({'clip_id': cid, 'file': out_npz, 'cached': True})
            continue
        idx = int(cid[1:]) if cid[1:].isdigit() else None
        if stretches and idx is not None and 0 <= idx < len(stretches):
            a, b = float(stretches[idx][0]), float(stretches[idx][1])
        else:
            a = max(0.0, float(p.get('start_t') or p.get('serve_t') or 0.0) - 1.0)
            b = float(p.get('end') or p.get('dead_t') or a + 20.0) + 1.0
        res = track_clip_4k(work_dir, cid, a, b, track_json=p.get('track'), out_npz=out_npz, net_y=net_y)
        results.append(res)
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description='Run native 4K full-court ball tracking for selected highlight clips.')
    ap.add_argument('--work', required=True, help='Work directory containing clean4k.mp4 and match/')
    ap.add_argument('--clips', default='', help='Optional comma-separated clip IDs (e.g. c0,c3); default: all clips in points.json')
    ap.add_argument('--force', action='store_true', help='Recompute existing match/ball4k/cN.npz files')
    ap.add_argument('--backend', default='auto', choices=('auto', 'tracknet', 'cv4k'), help='Ball tracker backend (default: auto -> 2-view 4K TrackNet on MPS)')
    args = ap.parse_args(argv)
    work_dir = os.path.abspath(args.work)
    match_dir = os.path.join(work_dir, 'match')
    pts = json.load(open(os.path.join(match_dir, 'points.json')))
    st_doc = json.load(open(os.path.join(match_dir, 'stretches.json'))) if os.path.isfile(os.path.join(match_dir, 'stretches.json')) else {}
    stretches = st_doc.get('stretches') or []
    wanted = {x.strip() for x in args.clips.split(',') if x.strip()}
    if wanted:
        pts = {'points': [p for p in (pts.get('points') or []) if isinstance(p, dict) and p.get('id') in wanted]}
    res = ensure_ball4k_for_points(work_dir, pts, stretches=stretches, force=args.force, backend=args.backend)
    print('BALL4K_DONE', json.dumps(res), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
