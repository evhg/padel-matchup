"""Zero-API local on-court motion & net-air activity scorer for candidate sound rallies (`rally_motion.py`).

Separates real padel rallies from false sound-only pass-1 detections (empty court with nearby-court audio,
players stretching/standing still, end-of-set racket taps, post-match net chats) using strict inward-masked
court-interior frame differences at 4 fps via `ffmpeg` (works natively on 4K HDR `.MOV` and SDR `.mp4`).

Pure geometry & summary helpers use standard library only (tested in cloud CI without numpy/cv2);
`measure_rally_motion` / `analyze_video_rallies` import `numpy` lazily on Mac/worker machines.
"""
import argparse
import concurrent.futures
import json
import math
import os
import statistics
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pass1_extract as pe


def court_x_bounds(y_1080, court=None, inset_frac=0.05):
    """Return `(left_x, right_x)` in 1920x1080 coords strictly inside the court walls at row `y_1080`.

    Applies an inward margin `inset_frac` (default 5% of court width on each side) so people walking
    outside the glass/fence (e.g. adjacent-court noise like Step AH17 `3840.4 s`) are excluded. Pure.
    """
    c = pe._court_cfg(court)
    net_y = c['NET_FOOT_Y']
    far_y = c['FAR_TOP_Y']
    y = float(y_1080)
    if y < far_y:
        lx, rx = c['FAR_L0'], c['FAR_R0']
    elif y <= net_y:
        k = (y - far_y) / max(1.0, net_y - far_y)
        lx = c['FAR_L0'] + (c['POST_L'] - c['FAR_L0']) * k
        rx = c['FAR_R0'] + (c['POST_R'] - c['FAR_R0']) * k
    else:
        slope = c['SIDE_SLOPE'] if c['SIDE_SLOPE'] > 0 else 0.27
        dy = min(y, c['WALL_OUT_Y']) - net_y
        lx = c['POST_L'] - dy / slope
        rx = c['POST_R'] + dy / slope
        if y > c['WALL_OUT_Y']:
            extra = (y - c['WALL_OUT_Y']) / slope
            lx = max(0.0, lx - extra)
            rx = min(1920.0, rx + extra)
    w = max(0.0, rx - lx)
    pad = w * max(0.0, min(0.35, float(inset_frac)))
    lx = max(0.0, lx + pad)
    rx = min(1920.0, rx - pad)
    if rx <= lx:
        return 0.0, 0.0
    return round(lx, 1), round(rx, 1)


def _percentile(vals, p):
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    if len(s) == 1:
        return s[0]
    idx = max(0.0, min(len(s) - 1.0, (float(p) / 100.0) * (len(s) - 1)))
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def summarize_motion_series(court_fracs, near_fracs, far_fracs, air_fracs, sharp_fracs, fps=4.0):
    """Aggregate per-frame-pair motion fractions into compact scalar diagnostics for one rally. Pure."""
    n = len(court_fracs or [])
    if n == 0:
        return {
            'pairs': 0,
            'court_med': 0.0,
            'court_p80': 0.0,
            'court_max': 0.0,
            'near_p80': 0.0,
            'far_p80': 0.0,
            'air_p90': 0.0,
            'air_max': 0.0,
            'sharp_p80': 0.0,
            'fast_spikes': 0,
            'active_frac': 0.0,
            'tail_ratio': 0.0,
        }
    cf = [float(x) for x in court_fracs]
    nf = [float(x) for x in (near_fracs or [0.0] * n)]
    ff = [float(x) for x in (far_fracs or [0.0] * n)]
    af = [float(x) for x in (air_fracs or [0.0] * n)]
    sf = [float(x) for x in (sharp_fracs or [0.0] * n)]

    mid = max(1, n // 2)
    first_med = statistics.median(cf[:mid])
    tail_med = statistics.median(cf[mid:]) if n > 1 else first_med
    tail_ratio = round(tail_med / max(1e-5, first_med), 3) if first_med > 1e-5 else (1.0 if tail_med > 1e-5 else 0.0)

    return {
        'pairs': n,
        'court_med': round(statistics.median(cf), 5),
        'court_p80': round(_percentile(cf, 80), 5),
        'court_max': round(max(cf), 5),
        'near_p80': round(_percentile(nf, 80), 5),
        'far_p80': round(_percentile(ff, 80), 5),
        'air_p90': round(_percentile(af, 90), 5),
        'air_max': round(max(af), 5),
        'sharp_p80': round(_percentile(sf, 80), 5),
        'fast_spikes': sum(1 for x in sf if x >= 0.008),
        'active_frac': round(sum(1 for x in cf if x >= 0.012) / n, 3),
        'tail_ratio': tail_ratio,
    }


def filter_motion_rallies(
    rallies,
    motion_rows,
    min_near_p80=0.0035,
    min_court_p80=0.002,
    min_court_max=0.004,
    match_window_s=2.0,
):
    """Drop candidate rallies with near-zero on-court interior motion (empty court, net handshakes, post-match chats).

    Step AH19a measured `near_p80 >= 0.00559` across all 80 Gemini-decided real rallies on outdoor glare footage,
    while empty courts (`0.00000`), post-match net chats (`0.00008`), and end-of-set racket taps (`0.00038`) collapse
    below `min_near_p80 = 0.0035` (`1.6x` below the lowest real rally, `9x` above racket taps).
    Rallies with no matching motion measurement are kept untouched (conservative). Pure.
    """
    rlist = list(rallies or [])
    if not rlist or not motion_rows:
        return {'rallies': rlist, 'dropped_motion': 0, 'dropped_ts': []}
    m_list = [r for r in motion_rows if isinstance(r, dict) and r.get('serve_t') is not None and int(r.get('pairs') or 0) >= 2]
    kept = []
    dropped_ts = []
    for r in rlist:
        st = r.get('serve_t') if isinstance(r, dict) else None
        if st is None:
            kept.append(r)
            continue
        st_f = float(st)
        best = None
        best_dt = float(match_window_s) + 1.0
        for mr in m_list:
            dt = abs(float(mr['serve_t']) - st_f)
            if dt <= float(match_window_s) and dt < best_dt:
                best_dt = dt
                best = mr
        if best is not None:
            low_near = (best.get('near_p80') is not None and float(best['near_p80']) < float(min_near_p80))
            low_court = (float(best.get('court_p80') or 0.0) < float(min_court_p80) and float(best.get('court_max') or 0.0) < float(min_court_max))
            if low_near or low_court:
                dropped_ts.append(round(st_f, 2))
                continue
        kept.append(r)
    if not kept and rlist:
        return {'rallies': rlist, 'dropped_motion': 0, 'dropped_ts': []}
    return {'rallies': kept, 'dropped_motion': len(dropped_ts), 'dropped_ts': dropped_ts}


def _build_masks_np(width=960, height=540, court=None, inset_frac=0.05):
    """Build boolean NumPy masks `(court_mask, near_mask, far_mask, air_mask)` at `(height, width)`."""
    import numpy as np
    c = pe._court_cfg(court)
    sx = width / 1920.0
    sy = height / 1080.0
    net_y_px = int(round(c['NET_FOOT_Y'] * sy))
    far_y_px = int(round(c['FAR_TOP_Y'] * sy))
    air_top_px = max(0, int(round((c['FAR_TOP_Y'] - 140.0) * sy)))

    court_m = np.zeros((height, width), dtype=bool)
    near_m = np.zeros((height, width), dtype=bool)
    far_m = np.zeros((height, width), dtype=bool)
    air_m = np.zeros((height, width), dtype=bool)

    for y in range(height):
        y_1080 = y / sy
        lx_1080, rx_1080 = court_x_bounds(y_1080, court=c, inset_frac=inset_frac)
        x0 = max(0, min(width, int(round(lx_1080 * sx))))
        x1 = max(0, min(width, int(round(rx_1080 * sx))))
        if x1 <= x0:
            continue
        if air_top_px <= y < net_y_px:
            air_m[y, x0:x1] = True
        if y >= far_y_px:
            court_m[y, x0:x1] = True
            if y >= net_y_px:
                near_m[y, x0:x1] = True
            else:
                far_m[y, x0:x1] = True
    return court_m, near_m, far_m, air_m


def measure_rally_motion(video, serve_t, dead_t, masks, width=960, height=540, fps=4.0, max_span_s=18.0):
    """Decode grayscale frames across `[serve_t, min(dead_t, serve_t + max_span_s)]` via ffmpeg and score motion."""
    import numpy as np
    st = max(0.0, float(serve_t))
    dt = float(dead_t) if (dead_t is not None and float(dead_t) > st) else st + 5.0
    dur = max(1.5, min(float(max_span_s), dt - st))
    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin',
        '-ss', f'{st:.3f}', '-t', f'{dur:.3f}',
        '-i', str(video), '-an', '-sn',
        '-vf', f'fps={float(fps):g},scale={int(width)}:{int(height)},format=gray',
        '-f', 'rawvideo', '-',
    ]
    proc = subprocess.run(cmd, capture_output=True)
    raw = proc.stdout or b''
    frame_bytes = int(width) * int(height)
    n_frames = len(raw) // frame_bytes
    if n_frames < 2:
        return {'serve_t': round(st, 2), 'dead_t': round(dt, 2), **summarize_motion_series([], [], [], [], [], fps=fps)}

    arr = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape(n_frames, height, width)
    court_m, near_m, far_m, air_m = masks
    c_den = max(1, int(court_m.sum()))
    n_den = max(1, int(near_m.sum()))
    f_den = max(1, int(far_m.sum()))
    a_den = max(1, int(air_m.sum()))

    court_fracs, near_fracs, far_fracs, air_fracs, sharp_fracs = [], [], [], [], []
    for i in range(n_frames - 1):
        diff = np.abs(arr[i + 1].astype(np.int16) - arr[i].astype(np.int16))
        mv = diff > 18
        court_fracs.append(float((mv & court_m).sum()) / c_den)
        near_fracs.append(float((mv & near_m).sum()) / n_den)
        far_fracs.append(float((mv & far_m).sum()) / f_den)
        air_fracs.append(float(((diff > 24) & air_m).sum()) / a_den)
        sharp_fracs.append(float(((diff > 32) & court_m).sum()) / c_den)

    return {
        'serve_t': round(st, 2),
        'dead_t': round(dt, 2),
        **summarize_motion_series(court_fracs, near_fracs, far_fracs, air_fracs, sharp_fracs, fps=fps),
    }


def analyze_video_rallies(video, rallies, court=None, width=960, height=540, fps=4.0, workers=4, inset_frac=0.05):
    """Score on-court motion across all rallies in parallel using local ffmpeg decode ($0 API)."""
    masks = _build_masks_np(width=width, height=height, court=court, inset_frac=inset_frac)
    items = []
    for r in (rallies or []):
        if isinstance(r, dict) and r.get('serve_t') is not None:
            items.append((float(r['serve_t']), r.get('dead_t')))
        elif isinstance(r, (list, tuple)) and len(r) >= 2:
            items.append((float(r[0]), float(r[1])))
    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
        futs = [ex.submit(measure_rally_motion, video, st, dt, masks, width, height, fps) for st, dt in items]
        for fut in futs:
            out.append(fut.result())
    out.sort(key=lambda x: x['serve_t'])
    return out


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Zero-API on-court motion scorer for candidate sound rallies.')
    ap.add_argument('video')
    ap.add_argument('rallies_json')
    ap.add_argument('--court', default=None)
    ap.add_argument('--fps', type=float, default=4.0)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--out', default=None)
    args = ap.parse_args(argv)

    raw = json.load(open(args.rallies_json))
    rallies = raw if isinstance(raw, list) else (raw.get('rallies') or raw.get('points') or [])
    court = json.load(open(args.court)) if args.court and os.path.isfile(args.court) else None
    rows = analyze_video_rallies(args.video, rallies, court=court, fps=args.fps, workers=args.workers)
    doc = {'count': len(rows), 'fps': args.fps, 'rows': rows}
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, indent=2)
    else:
        print(json.dumps(doc, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
