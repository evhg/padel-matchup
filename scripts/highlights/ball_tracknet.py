"""2-View Native 4K Neural Ball Tracker (TrackNet / BallTrackerNet on MPS/CUDA/CPU).

Standing Order 12: real 4K pixels only — never shrinks the far court to 1080p before cropping.
For each selected reel clip (~20–25 s, ~150 s total across 6 clips), this module:
  1. Uses a single native-4K FFmpeg filtergraph to emit TWO synchronized 640x360 views stacked vertically
     (`640x720` bgr24 stream — 18x less pipe traffic than raw 4K, zero aspect-ratio distortion):
       - View 1 (Full court): full 3840x2160 -> 640x360 (catches near-court drives, deep corners,
         racket-adjacent blurred balls, and high lobs).
       - View 2 (Unshrunk 4K Far-Court Crop): exact 16:9 crop of the native 4K far half + net + lob sky
         derived from `court.json` (~2.0x linear / 4.0x area pixel magnification on the far net, solving
         sunlit far-net volleys against white back glass).
  2. Runs pretrained 3-frame temporal `BallTrackerNet` (TrackNet V1 tennis ball weights, MIT license,
     10.7M params, 9-channel BGR input `(f, f-dt, f-2*dt)`) in batched inference on Apple Silicon MPS
     (or CUDA/CPU), ~60–90 s total for 6 clips vs ~19 min for classical CPU color-blob tracking.
  3. Extracts ALL Gaussian heatmap connected components (never dropping elongated motion streaks or
     multi-blob frames as HoughCircles does):
       - Strict candidates (`hm >= 127`) seed parabolic flights.
       - Loose candidates (`40 <= hm < 127`) extend/bridge flights without seeding roof-truss noise.
  4. Maps View 1 + View 2 detections into 1920x1080 design space, fuses overlapping detections (boosting
     2-view confirmations), filters out-of-court zones and static clusters (`ball_clean`), links clean
     parabolic flights (`ball_4k.link_60fps_flights(..., allow_loose_seeds=False)`), filters body-stuck
     false flights (`ball_4k.filter_flights_against_boxes`), and writes atomic drop-in
     `match/ball4k/<clip_id>.npz` (`source='tracknet_4k_2view'`).

Pure stdlib at import time (CI tests run without torch/cv2/numpy).
usage: python3 ball_tracknet.py --work <work_dir> [--clips c0,c1,...] [--force] [--batch-size 16]
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import ball_4k
import ball_clean
import court_file

W_DESIGN, H_DESIGN = 1920.0, 1080.0
TN_W, TN_H = 640, 360

DEFAULT_WEIGHTS_PATH = os.path.expanduser('~/kicksmash-local/models/tracknet_tennis.pt')
# Published PyTorch TrackNet V1 tennis weights from yastrebksv/TrackNet (10.7M BallTrackerNet).
# Every entry MUST carry a pinned 64-hex SHA-256; unhashed URLs are forbidden.
EXPECTED_WEIGHTS_SHA256 = 'c735bc1a1b13a35f179c6492f778ef4ebb9bffd512a96f4d970b32e076653076'
WEIGHT_MIRRORS = (
    (
        # Original yastrebksv/TrackNet README pretrained release (Google Drive)
        'https://drive.usercontent.google.com/download?id=1XEYZ4myUN7QT-NeBYJI0xteLsvs-ZAOl&export=download&confirm=t',
        EXPECTED_WEIGHTS_SHA256,
    ),
    (
        # Byte-identical MIT-licensed mirror pinned to the exact same SHA-256
        'https://huggingface.co/kjfk/tracknet-tennis-ball-mirror/resolve/main/tracknet_tennis.pt',
        EXPECTED_WEIGHTS_SHA256,
    ),
)
MIN_WEIGHTS_BYTES = 30_000_000


def verify_sha256(path, expected_hex):
    """Return True iff `expected_hex` is a valid 64-hex SHA-256 and `path` matches it. Pure."""
    if not expected_hex or len(str(expected_hex).strip()) != 64:
        return False
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower() == str(expected_hex).strip().lower()


def resolve_weights_path(weights_path=None):
    """Resolve local path for cached TrackNet weights. Pure."""
    if weights_path:
        return os.path.abspath(os.path.expanduser(str(weights_path)))
    env_p = os.environ.get('TRACKNET_WEIGHTS', '').strip()
    if env_p:
        return os.path.abspath(os.path.expanduser(env_p))
    return DEFAULT_WEIGHTS_PATH


def ensure_weights(weights_path=None, timeout_s=120, allow_download=False):
    """Return path to local pretrained TrackNet weights.

    Never downloads silently: requires either a pre-placed local file at `weights_path`
    (`~/kicksmash-local/models/tracknet_tennis.pt`) or explicit `allow_download=True` (`--download-weights`),
    in which case every downloaded file MUST pass pinned SHA-256 verification before placement.
    """
    dst = resolve_weights_path(weights_path)
    if os.path.isfile(dst) and os.path.getsize(dst) >= MIN_WEIGHTS_BYTES:
        return dst
    if not allow_download:
        raise FileNotFoundError(
            f'TrackNet weights not found at {dst}. Place the verified yastrebksv/TrackNet weights there '
            'or pass --download-weights after owner approval.'
        )
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.tmp'
    last_err = None
    for url, expected_sha in WEIGHT_MIRRORS:
        if not expected_sha or len(str(expected_sha).strip()) != 64:
            raise RuntimeError(f'refusing unhashed TrackNet weights URL: {url}')
        try:
            print(f'ball_tracknet: downloading SHA-256-pinned weights -> {dst} from {url}', flush=True)
            req = urllib.request.Request(url, headers={'User-Agent': 'kicksmash-ball-tracknet/1.0'})
            with urllib.request.urlopen(req, timeout=timeout_s) as resp, open(tmp, 'wb') as out_fh:
                while True:
                    buf = resp.read(1024 * 1024)
                    if not buf:
                        break
                    out_fh.write(buf)
            size = os.path.getsize(tmp)
            if size < MIN_WEIGHTS_BYTES:
                raise RuntimeError(f'downloaded file too small ({size} bytes)')
            if not verify_sha256(tmp, expected_sha):
                raise RuntimeError(f'SHA-256 mismatch for {url}')
            os.replace(tmp, dst)
            print(f'ball_tracknet: verified weights ready ({size / (1024 * 1024):.1f} MB, sha256 ok)', flush=True)
            return dst
        except Exception as exc:
            last_err = exc
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            print(f'ball_tracknet: mirror failed ({url}): {exc}', flush=True)
    raise RuntimeError(f'failed to download verified TrackNet weights to {dst}: {last_err}')


def is_available(weights_path=None, allow_download=False):
    """Return True if PyTorch + OpenCV + NumPy are importable and verified weights already exist locally."""
    if os.environ.get('BALL_BACKEND', '').strip().lower() in ('cv4k', 'classical', 'blob'):
        return False
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import torch  # noqa: F401
    except Exception:
        return False
    dst = resolve_weights_path(weights_path)
    if os.path.isfile(dst) and os.path.getsize(dst) >= MIN_WEIGHTS_BYTES:
        return True
    return bool(allow_download)


def compute_far_crop_box(court, src_w, src_h):
    """Compute an exact 16:9 native-4K far-court crop box from `court.json` (Standing Order 12).

    Returns dict with:
      - `px`: `(x, y, w, h)` integer pixels in source `src_w x src_h` (even dimensions, inside bounds)
      - `design`: `(x0, y0, x1, y1)` exact float rectangle in 1920x1080 design coordinates
      - `mag`: linear pixel magnification relative to full-court view (typically ~1.9–2.2x)
    Pure.
    """
    c = court or {}
    far_l = float(c.get('FAR_L0', 555.0))
    far_r = float(c.get('FAR_R0', 1365.0))
    far_top = float(c.get('FAR_TOP_Y', 310.0))
    net_y = float(c.get('NET_FOOT_Y', 574.0))

    cx = 0.5 * (far_l + far_r)
    span_x = max(400.0, far_r - far_l)
    w_des = max(840.0, min(1100.0, span_x + 180.0))
    h_des = w_des * (9.0 / 16.0)

    x0 = max(0.0, min(W_DESIGN - w_des, cx - 0.5 * w_des))
    x1 = x0 + w_des
    # Cover far lob sky above far glass down to below the net foot (mid-court volleys)
    y1 = min(H_DESIGN, max(net_y + 100.0, far_top + h_des - 110.0))
    y0 = max(0.0, y1 - h_des)
    y1 = min(H_DESIGN, y0 + h_des)

    sx = float(src_w) / W_DESIGN
    sy = float(src_h) / H_DESIGN
    pw = max(64, int(round((x1 - x0) * sx)) & ~1)
    ph = max(36, int(round((y1 - y0) * sy)) & ~1)
    pw = min(pw, int(src_w) & ~1)
    ph = min(ph, int(src_h) & ~1)
    px = max(0, min(int(src_w) - pw, int(round(x0 * sx)) & ~1))
    py = max(0, min(int(src_h) - ph, int(round(y0 * sy)) & ~1))

    dx0 = px / sx
    dy0 = py / sy
    dx1 = (px + pw) / sx
    dy1 = (py + ph) / sy
    return {
        'px': (px, py, pw, ph),
        'design': (round(dx0, 3), round(dy0, 3), round(dx1, 3), round(dy1, 3)),
        'mag': round(W_DESIGN / max(1.0, dx1 - dx0), 2),
    }


def crop_pt_to_design(x_hm, y_hm, design_box, hm_w=TN_W, hm_h=TN_H):
    """Map a `(x_hm, y_hm)` point in a `640x360` TrackNet heatmap back into `1920x1080` design space. Pure."""
    x0, y0, x1, y1 = design_box
    xd = float(x0) + (float(x_hm) / float(hm_w)) * (float(x1) - float(x0))
    yd = float(y0) + (float(y_hm) / float(hm_h)) * (float(y1) - float(y0))
    return xd, yd


def in_playable_zone(x, y, court=None):
    """Return True if `(x, y)` in 1920x1080 design space lies inside the court + lob sky envelope.

    Rejects adjacent-court balls and ceiling/roof trusses outside the upper side boundaries while
    preserving all near-court corners (`x in [0, 1920]` for `y >= net_y - 50`) and high lobs. Pure.
    """
    c = court or {}
    far_l = float(c.get('FAR_L0', 555.0))
    far_r = float(c.get('FAR_R0', 1365.0))
    net_y = float(c.get('NET_FOOT_Y', 574.0))
    if y < 14.0 or y > H_DESIGN - 4.0 or x < 2.0 or x > W_DESIGN - 2.0:
        return False
    if y >= net_y - 50.0:
        return True
    # Above the net line, taper allowed horizontal envelope smoothly from full width at net_y - 50
    # to [far_l - 280, far_r + 280] near the top of the frame (keeps side-glass lobs, drops side roofs/courts).
    frac = max(0.0, min(1.0, (net_y - 50.0 - y) / max(100.0, net_y - 120.0)))
    x_min = max(0.0, (far_l - 280.0) * frac)
    x_max = min(W_DESIGN, W_DESIGN - (W_DESIGN - (far_r + 280.0)) * frac)
    return x_min <= x <= x_max


def fuse_view_candidates(v1_cands, v2_cands, court=None, merge_dist_px=24.0, max_per_frame=10):
    """Fuse View 1 (full-court) and View 2 (4K far-crop) candidates for a single frame in 1920x1080 space.

    Each candidate is `(x, y, score, area, in_body)`.
    - Filters both views with `in_playable_zone`.
    - When View 1 and View 2 agree within `merge_dist_px`, merges them using the higher-precision
      View 2 coordinate and boosts score by `1.25x` (dual-view confirmation!).
    - Keeps unique View 2 far-court detections (e.g. far-net volleys missed in View 1) AND unique
      View 1 near/corner/lob detections.
    Pure.
    """
    v1 = [c for c in (v1_cands or []) if in_playable_zone(c[0], c[1], court)]
    v2 = [c for c in (v2_cands or []) if in_playable_zone(c[0], c[1], court)]
    used_v1 = set()
    fused = []
    for c2 in v2:
        best_i = None
        best_d = float(merge_dist_px)
        for i, c1 in enumerate(v1):
            if i in used_v1:
                continue
            d = math.hypot(float(c2[0]) - float(c1[0]), float(c2[1]) - float(c1[1]))
            if d <= best_d:
                best_d = d
                best_i = i
        if best_i is not None:
            used_v1.add(best_i)
            c1 = v1[best_i]
            sc = max(float(c2[2]), float(c1[2])) * 1.25
            fused.append((float(c2[0]), float(c2[1]), sc, float(c2[3]), 0.0))
        else:
            fused.append((float(c2[0]), float(c2[1]), float(c2[2]), float(c2[3]), 0.0))
    for i, c1 in enumerate(v1):
        if i not in used_v1:
            fused.append((float(c1[0]), float(c1[1]), float(c1[2]), float(c1[3]), 0.0))
    fused.sort(key=lambda c: -float(c[2]))
    return fused[: int(max_per_frame)]


def compute_multi_crop_boxes(court, src_w, src_h, num_views=4):
    """Compute native-4K 16:9 crop boxes for multi-view TrackNet inference (Standing Order 12).

    Returns list of cropped view dicts (excluding View 1 full-court):
      - View 2 (`far_center`): existing `compute_far_crop_box` (~1.95x mag)
      - When `num_views >= 4`:
        - View 3 (`far_left`): ~2.8x native-4K ultra-zoom on far-left court + net + lob sky
        - View 4 (`far_right`): ~2.8x native-4K ultra-zoom on far-right court + net + lob sky
    Pure.
    """
    v2 = compute_far_crop_box(court, src_w, src_h)
    v2['name'] = 'far_center'
    if int(num_views) <= 2:
        return [v2]

    c = court or {}
    far_l = float(c.get('FAR_L0', 555.0))
    far_r = float(c.get('FAR_R0', 1365.0))
    far_top = float(c.get('FAR_TOP_Y', 310.0))
    net_y = float(c.get('NET_FOOT_Y', 574.0))
    cx = 0.5 * (far_l + far_r)

    w_des = 680.0
    h_des = w_des * (9.0 / 16.0)  # 382.5 design px -> ~2.82x linear (8x area) magnification over View 1!
    y1 = min(H_DESIGN, max(net_y + 75.0, far_top + h_des - 95.0))
    y0 = max(0.0, y1 - h_des)

    sx = float(src_w) / W_DESIGN
    sy = float(src_h) / H_DESIGN

    def _box(x0_req, name):
        x0 = max(0.0, min(W_DESIGN - w_des, float(x0_req)))
        pw = max(64, int(round(w_des * sx)) & ~1)
        ph = max(36, int(round(h_des * sy)) & ~1)
        pw = min(pw, int(src_w) & ~1)
        ph = min(ph, int(src_h) & ~1)
        px = max(0, min(int(src_w) - pw, int(round(x0 * sx)) & ~1))
        py = max(0, min(int(src_h) - ph, int(round(y0 * sy)) & ~1))
        dx0, dy0 = px / sx, py / sy
        dx1, dy1 = (px + pw) / sx, (py + ph) / sy
        return {
            'name': name,
            'px': (px, py, pw, ph),
            'design': (round(dx0, 3), round(dy0, 3), round(dx1, 3), round(dy1, 3)),
            'mag': round(W_DESIGN / max(1.0, dx1 - dx0), 2),
        }

    # Overlap ~220 design px across court center so cross-court far shots confirm in multiple views
    v3 = _box(min(far_l - 120.0, cx + 110.0 - w_des), 'far_left')
    v4 = _box(max(far_r + 120.0 - w_des, cx - 110.0), 'far_right')
    return [v2, v3, v4]


def fuse_multi_view_candidates(views_cands, court=None, merge_dist_px=24.0, max_per_frame=12):
    """Fuse candidates across `N >= 2` views ordered lowest-mag -> highest-mag `[v1, v2, v3, v4]`.

    Merges matching candidates within `merge_dist_px`, keeping the highest-magnification view's exact
    sub-pixel coordinate and boosting score by `1.25x` (2-view confirmation) or `1.42x` (3+ views). Pure.
    """
    if not views_cands:
        return []
    # Process highest-magnification views FIRST so merged coordinates keep sharpest native-4K precision
    ordered = [
        [c for c in (vc or []) if in_playable_zone(c[0], c[1], court)]
        for vc in reversed(views_cands)
    ]
    clusters = []  # [x, y, max_sc, area, views_count]
    for vc in ordered:
        for c in vc:
            cx, cy, sc, ar = float(c[0]), float(c[1]), float(c[2]), float(c[3])
            best_i = None
            best_d = float(merge_dist_px)
            for idx, cl in enumerate(clusters):
                d = math.hypot(cx - cl[0], cy - cl[1])
                if d <= best_d:
                    best_d = d
                    best_i = idx
            if best_i is not None:
                cl = clusters[best_i]
                cl[2] = max(cl[2], sc)
                cl[4] += 1
            else:
                clusters.append([cx, cy, sc, ar, 1])
    fused = []
    for cx, cy, sc, ar, cnt in clusters:
        boost = 1.42 if cnt >= 3 else (1.25 if cnt == 2 else 1.0)
        fused.append((cx, cy, sc * boost, ar, 0.0))
    fused.sort(key=lambda c: -float(c[2]))
    return fused[: int(max_per_frame)]


def build_multiview_filtergraph(crop_px_list, sample_step=2, far_glare_rolloff=True):
    """Build single-pass FFmpeg `-filter_complex` emitting `640 x (360*(1+len(crop_px_list)))` stacked views. Pure."""
    n_views = 1 + len(crop_px_list)
    step_prefix = f'framestep={int(sample_step)},' if int(sample_step) > 1 else ''
    far_eq = ',eq=gamma=0.78:contrast=1.18:saturation=1.22' if far_glare_rolloff else ''
    splits = ''.join(f'[v{i}]' for i in range(1, n_views + 1))
    parts = [f'[0:v]{step_prefix}split={n_views}{splits}']
    parts.append(f'[v1]scale={TN_W}:{TN_H}:flags=area[s1]')
    for idx, (px, py, pw, ph) in enumerate(crop_px_list, start=2):
        parts.append(f'[v{idx}]crop={pw}:{ph}:{px}:{py},scale={TN_W}:{TN_H}:flags=area{far_eq}[s{idx}]')
    stacks = ''.join(f'[s{i}]' for i in range(1, n_views + 1))
    parts.append(f'{stacks}vstack=inputs={n_views}[out]')
    return ';'.join(parts)


def build_2view_filtergraph(far_crop_px, sample_step=2, far_glare_rolloff=True):
    """Build FFmpeg `-filter_complex` string emitting `640x720` (View 1 stacked above View 2).

    When `far_glare_rolloff=True` (default), applies a gentle highlight roll-off + saturation lift
    to View 2 (`eq=gamma=0.78:contrast=1.18:saturation=1.22`) so sunlit far-net volleys stand out
    against bright white back glass with zero extra Python compute. Pure.
    """
    return build_multiview_filtergraph([far_crop_px], sample_step=sample_step, far_glare_rolloff=far_glare_rolloff)


def merge_flight_sets(
    primary_flights,
    secondary_flights,
    primary_t0,
    primary_fps,
    secondary_t0,
    secondary_fps,
    n_frames,
    min_gap_s=0.15,
):
    """Fill blind gaps in `primary_flights` using non-overlapping segments from `secondary_flights`.

    Maps each secondary point `(f_sec, x, y, r, pk)` into primary frame indices `f_pri` and retains
    only contiguous secondary runs whose timestamps are `>= min_gap_s` away from every primary ball
    point (`>= 4` pts), preserving primary detections untouched. Pure.
    """
    pfps = max(1.0, float(primary_fps))
    sfps = max(1.0, float(secondary_fps))
    pt0 = float(primary_t0)
    st0 = float(secondary_t0)
    nf = max(0, int(n_frames))
    out = [dict(fl) for fl in (primary_flights or [])]
    if not secondary_flights or nf == 0:
        return out

    # Mark occupied primary frames (+/- min_gap_s)
    pad_f = max(1, int(round(float(min_gap_s) * pfps)))
    occ = [False] * nf
    for fl in out:
        for pt in (fl.get('pts') or []):
            fk = int(pt[0])
            lo = max(0, fk - pad_f)
            hi = min(nf - 1, fk + pad_f)
            for q in range(lo, hi + 1):
                occ[q] = True

    added = []
    for fl in (secondary_flights or []):
        pts_s = fl.get('pts') or []
        if len(pts_s) < 4:
            continue
        # Map secondary points to primary frame index (deduplicate per primary frame, keeping highest score)
        by_f = {}
        for pt in pts_s:
            t_sec = st0 + float(pt[0]) / sfps
            fk = int(round((t_sec - pt0) * pfps))
            if not (0 <= fk < nf) or occ[fk]:
                continue
            r_val = float(pt[3]) if len(pt) > 3 else 4.0
            pk_val = float(pt[4]) if len(pt) > 4 else 20.0
            prev = by_f.get(fk)
            if prev is None or pk_val > prev[4]:
                by_f[fk] = [fk, round(float(pt[1]), 2), round(float(pt[2]), 2), round(r_val, 2), round(pk_val, 1)]
        if len(by_f) < 4:
            continue
        # Split into contiguous sub-runs (allow <= 3-frame gaps inside a run)
        keys = sorted(by_f.keys())
        runs = []
        cur = [by_f[keys[0]]]
        for k_prev, k_cur in zip(keys, keys[1:]):
            if k_cur - k_prev <= 4:
                cur.append(by_f[k_cur])
            else:
                runs.append(cur)
                cur = [by_f[k_cur]]
        runs.append(cur)
        for run in runs:
            if len(run) < 4:
                continue
            xs = [p[1] for p in run]
            ys = [p[2] for p in run]
            trv = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
            if trv < 30.0:
                continue
            added.append({
                'f0': int(run[0][0]),
                'f1': int(run[-1][0]),
                'pts': run,
                'n': len(run),
                'travel': round(trv, 1),
                'res': float(fl.get('res', 2.0)),
                'peak': round(sum(p[4] for p in run) / len(run), 1),
                'fill': round(len(run) / max(1.0, float(run[-1][0] - run[0][0] + 1)), 3),
                'body': float(fl.get('body', 0.0)),
                'own': len(run),
                'fused_from': 'secondary',
            })
            for p in run:
                occ[int(p[0])] = True

    merged = out + added
    merged.sort(key=lambda fl: int(fl.get('f0', 0)))
    return merged


def _build_tracknet_model(out_channels=256):
    """Instantiate exact `yastrebksv/TrackNet` `BallTrackerNet` (10.7M params, Conv->ReLU->BN)."""
    import torch.nn as nn

    class ConvBlock(nn.Module):
        def __init__(self, in_channels, out_channels, kernel_size=3, pad=1, stride=1, bias=True):
            super().__init__()
            self.block = nn.Sequential(
                nn.Conv2d(in_channels, out_channels, kernel_size, stride=stride, padding=pad, bias=bias),
                nn.ReLU(),
                nn.BatchNorm2d(out_channels),
            )

        def forward(self, x):
            return self.block(x)

    class BallTrackerNet(nn.Module):
        def __init__(self, out_ch=256):
            super().__init__()
            self.out_channels = out_ch
            self.conv1 = ConvBlock(9, 64)
            self.conv2 = ConvBlock(64, 64)
            self.pool1 = nn.MaxPool2d(2, 2)
            self.conv3 = ConvBlock(64, 128)
            self.conv4 = ConvBlock(128, 128)
            self.pool2 = nn.MaxPool2d(2, 2)
            self.conv5 = ConvBlock(128, 256)
            self.conv6 = ConvBlock(256, 256)
            self.conv7 = ConvBlock(256, 256)
            self.pool3 = nn.MaxPool2d(2, 2)
            self.conv8 = ConvBlock(256, 512)
            self.conv9 = ConvBlock(512, 512)
            self.conv10 = ConvBlock(512, 512)
            self.ups1 = nn.Upsample(scale_factor=2)
            self.conv11 = ConvBlock(512, 256)
            self.conv12 = ConvBlock(256, 256)
            self.conv13 = ConvBlock(256, 256)
            self.ups2 = nn.Upsample(scale_factor=2)
            self.conv14 = ConvBlock(256, 128)
            self.conv15 = ConvBlock(128, 128)
            self.ups3 = nn.Upsample(scale_factor=2)
            self.conv16 = ConvBlock(128, 64)
            self.conv17 = ConvBlock(64, 64)
            self.conv18 = ConvBlock(64, self.out_channels)
            self.softmax = nn.Softmax(dim=1)

        def forward(self, x):
            bs = x.size(0)
            x = self.pool1(self.conv2(self.conv1(x)))
            x = self.pool2(self.conv4(self.conv3(x)))
            x = self.pool3(self.conv7(self.conv6(self.conv5(x))))
            x = self.conv10(self.conv9(self.conv8(x)))
            x = self.conv13(self.conv12(self.conv11(self.ups1(x))))
            x = self.conv15(self.conv14(self.ups2(x)))
            x = self.conv18(self.conv17(self.conv16(self.ups3(x))))
            return x.reshape(bs, self.out_channels, -1)

    return BallTrackerNet(out_ch=out_channels)


def _select_device(requested='auto'):
    import torch

    req = str(requested or 'auto').strip().lower()
    if req != 'auto':
        return torch.device(req)
    if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available():
        return torch.device('mps')
    if torch.cuda.is_available():
        return torch.device('cuda')
    return torch.device('cpu')


def load_tracknet_model(weights_path=None, device='auto', allow_download=False):
    """Load pretrained `BallTrackerNet` onto MPS/CUDA/CPU in eval mode using strictly safe `weights_only=True`."""
    import torch

    wpath = ensure_weights(weights_path, allow_download=allow_download)
    dev = _select_device(device)
    model = _build_tracknet_model(out_channels=256)
    sd = torch.load(wpath, map_location='cpu', weights_only=True)
    if isinstance(sd, dict):
        if 'state_dict' in sd and isinstance(sd['state_dict'], dict):
            sd = sd['state_dict']
        elif 'model_state_dict' in sd and isinstance(sd['model_state_dict'], dict):
            sd = sd['model_state_dict']
    model.load_state_dict(sd, strict=True)
    model = model.to(dev)
    model.eval()
    return model, dev


def suppress_stationary_runs(cands_by_frame, radius_px=5.0, min_hits=4, window_frames=6):
    """Remove short-run stationary detections (e.g. a spare ball on the floor visible for 4–10 frames).

    Any candidate that has `>= min_hits` frames (including itself) with a candidate inside `radius_px`
    within `+/- window_frames` is stationary (`< 1.5 px/frame`) and dropped BEFORE linking, while
    moving balls (including lob apexes with horizontal speed and serve tosses) pass untouched. Pure.
    """
    n = len(cands_by_frame or [])
    if n == 0:
        return []
    r2 = float(radius_px) ** 2
    win = max(1, int(window_frames))
    req = max(2, int(min_hits))
    out = []
    for f in range(n):
        kept = []
        lo = max(0, f - win)
        hi = min(n - 1, f + win)
        for c in (cands_by_frame[f] or []):
            cx, cy = float(c[0]), float(c[1])
            hits = 1
            for g in range(lo, hi + 1):
                if g == f:
                    continue
                for oc in (cands_by_frame[g] or []):
                    dx = float(oc[0]) - cx
                    dy = float(oc[1]) - cy
                    if dx * dx + dy * dy <= r2:
                        hits += 1
                        break
                if hits >= req:
                    break
            if hits < req:
                kept.append(c)
        out.append(kept)
    return out


def tag_body_candidates(cands_by_frame, frames_tr, t0, bfps, tr_fps=30.0, pad_frac=0.08):
    """Tag candidate `in_body` (`c[4] = 1.0` if inside any padded player box else `0.0`). Pure."""
    if not frames_tr:
        return cands_by_frame
    n_tr = len(frames_tr)
    bf = max(1.0, float(bfps))
    tf = max(1.0, float(tr_fps))
    out = []
    for f, pool in enumerate(cands_by_frame or []):
        q = int(round((float(f) / bf) * tf))
        fmap = frames_tr[q] if (0 <= q < n_tr) else None
        if not fmap:
            out.append(list(pool or []))
            continue
        tagged = []
        for c in (pool or []):
            bx, by = float(c[0]), float(c[1])
            inb = 0.0
            for box in fmap.values():
                if len(box) < 4:
                    continue
                x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
                pw = (x1 - x0) * float(pad_frac)
                ph = (y1 - y0) * float(pad_frac)
                if (x0 - pw) <= bx <= (x1 + pw) and (y0 - ph) <= by <= (y1 + ph):
                    inb = 1.0
                    break
            tagged.append((float(c[0]), float(c[1]), float(c[2]), float(c[3]), inb))
        out.append(tagged)
    return out


def bridge_stationary_far_boxes(frames_tr, max_gap_frames=60, max_move_px=95.0, far_y_max=575.0):
    """Bridge short backlit far-court player-box dropouts (<=2 s, <=95 px shift) without altering near/sprinting players. Pure."""
    if not frames_tr:
        return frames_tr
    out = [dict(fm or {}) for fm in frames_tr]
    n = len(out)
    seen_ids = set()
    for fm in out:
        for pid in fm.keys():
            seen_ids.add(pid)
    gap_lim = max(1, int(max_gap_frames))
    move_lim = float(max_move_px)
    y_lim = float(far_y_max)
    for pid in seen_ids:
        pres = [i for i in range(n) if pid in out[i] and len(out[i][pid]) >= 4]
        for j in range(len(pres) - 1):
            a, b = pres[j], pres[j + 1]
            gap = b - a - 1
            if gap <= 0 or gap > gap_lim:
                continue
            ba = out[a][pid]
            bb = out[b][pid]
            ya = 0.5 * (float(ba[1]) + float(ba[3]))
            yb = 0.5 * (float(bb[1]) + float(bb[3]))
            if ya > y_lim or yb > y_lim:
                continue
            xa = 0.5 * (float(ba[0]) + float(ba[2]))
            xb = 0.5 * (float(bb[0]) + float(bb[2]))
            if math.hypot(xb - xa, yb - ya) > move_lim:
                continue
            span = float(b - a)
            for k in range(a + 1, b):
                w = (k - a) / span
                out[k][pid] = [
                    (1.0 - w) * float(ba[0]) + w * float(bb[0]),
                    (1.0 - w) * float(ba[1]) + w * float(bb[1]),
                    (1.0 - w) * float(ba[2]) + w * float(bb[2]),
                    (1.0 - w) * float(ba[3]) + w * float(bb[3]),
                ]
    return out


def link_neural_flights(
    strict_cands,
    loose_cands=None,
    fps=30.0,
    min_len=4,
    max_gap=4,
    max_interp_gap=2,
    max_step_1080=175.0,
    min_travel=65.0,
    diag_out=None,
):
    """Globally optimal Single-Ball Viterbi DP tracker for sparse TrackNet `p_ball` detections.

    Enforces padel's physical single-ball invariant:
      - STRICTLY AT MOST ONE flight/point per frame (zero overlapping competing tracks).
      - Velocity-proportional ballistic tolerance `(28 + 0.22 * speed) * dt` and dt-proportional
        speed limit so fast near-court drives (>105 px/f) survive 1–3 frame occlusions.
      - Allows floor/glass bounces and rapid net volleys while downweighting body-interior candidates.
      - ZERO invented straight-line bridges: only bridges 1-frame (`<= 110 px`) or 2-frame
        (`<= 120 px`, i.e., `<= 40 px/frame`) internal micro-gaps; never bridges >= 3 empty frames.
    Pure.
    """
    n = len(strict_cands or [])
    if n < 3:
        return []
    loose = loose_cands if loose_cands is not None else [[] for _ in range(n)]
    fps_scale = 30.0 / max(15.0, float(fps))
    gap_lim = max(1, min(6, int(round(float(max_gap) / fps_scale))))
    interp_lim = max(0, min(2, int(max_interp_gap)))

    # Build per-frame candidate pool: (x, y, score, area, in_body, tier)
    pools = []
    for f in range(n):
        pf = []
        for c in (strict_cands[f] or [])[:5]:
            pf.append((float(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]) if len(c) > 4 else 0.0, 0))
        for c in (loose[f] or [])[:3]:
            pf.append((float(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]) if len(c) > 4 else 0.0, 1))
        pools.append(pf)

    def _emit(c):
        sc, inb, tier = c[2], c[4], c[5]
        if tier == 0:
            return (12.0 + 0.22 * sc) if inb > 0.5 else (28.0 + 0.45 * sc)
        return -15.0 if inb > 0.5 else (18.0 + 0.30 * sc)

    START_COST = 28.0
    dp = []
    prev_ptr = []
    best_absent = [0.0] * n
    absent_src = [('none', -1, -1)] * n

    for f in range(n):
        pf = pools[f]
        dp_f = [-1e18] * len(pf)
        pr_f = [None] * len(pf)
        prev_abs = best_absent[f - 1] if f > 0 else 0.0

        for k, c in enumerate(pf):
            em = _emit(c)
            if em <= -10.0:
                continue
            best_sc = -1e18
            best_p = None
            if c[5] == 0:
                st_sc = prev_abs + em - START_COST
                if st_sc > best_sc:
                    best_sc = st_sc
                    best_p = ('start', f - 1, -1)

            cx, cy = c[0], c[1]
            for fp in range(max(0, f - gap_lim), f):
                dt = f - fp
                # Scale max step with dt so fast drives (>105 px/f) survive 1-5 frame occlusions
                max_d = min(560.0, float(max_step_1080) * float(dt) * (1.0 if dt <= 2 else 0.78)) * fps_scale
                dp_p = dp[fp]
                pr_p = prev_ptr[fp]
                pf_p = pools[fp]
                for kp, cp in enumerate(pf_p):
                    if dp_p[kp] <= -1e17:
                        continue
                    d = math.hypot(cx - cp[0], cy - cp[1])
                    if d > max_d:
                        continue
                    gap_pen = 9.0 * float(dt - 1) * fps_scale
                    vel_win = max(3, int(round(3.0 / fps_scale)))
                    bnc_win = max(2, int(round(2.0 / fps_scale)))
                    pp = pr_p[kp]
                    if pp is not None and pp[0] == 'cont' and (fp - pp[1]) <= vel_win:
                        fpp, kpp = pp[1], pp[2]
                        cpp = pools[fpp][kpp]
                        dfp = float(fp - fpp)
                        vx = (cp[0] - cpp[0]) / dfp
                        vy = (cp[1] - cpp[1]) / dfp
                        sp = math.hypot(vx, vy)
                        pred_x = cp[0] + vx * float(dt)
                        pred_y = cp[1] + vy * float(dt)
                        err = math.hypot(cx - pred_x, cy - pred_y)
                        err_lim = (30.0 + 0.24 * min(sp, 180.0)) * float(dt) * fps_scale
                        if err <= err_lim:
                            trans = 22.0 - 0.50 * (err / float(dt)) - gap_pen
                        elif dt <= bnc_win and d <= (175.0 if dt <= (bnc_win // 2) else 235.0) * fps_scale:
                            # Genuine floor/glass bounce or rapid net-volley reversal
                            trans = -6.0 - 0.08 * d - gap_pen
                        else:
                            continue
                    else:
                        if dt > vel_win:
                            continue
                        trans = 8.0 - 0.13 * (d / float(dt)) - gap_pen
                    cand_sc = dp_p[kp] + em + trans
                    if cand_sc > best_sc:
                        best_sc = cand_sc
                        best_p = ('cont', fp, kp)

            dp_f[k] = best_sc
            pr_f[k] = best_p

        dp.append(dp_f)
        prev_ptr.append(pr_f)

        b_sc = prev_abs
        b_src = ('prev', f - 1, -1)
        for k, sc_k in enumerate(dp_f):
            if sc_k > b_sc:
                b_sc = sc_k
                b_src = ('end', f, k)
        best_absent[f] = b_sc
        absent_src[f] = b_src

    # Exact backtracking -> strictly non-overlapping single-ball segments
    segments = []
    cur_f = n - 1
    while cur_f >= 0:
        kind, f_ref, k_ref = absent_src[cur_f]
        if kind == 'end':
            seg = []
            ff, kk = f_ref, k_ref
            next_f = -1
            while ff >= 0 and kk >= 0:
                c = pools[ff][kk]
                seg.append((ff, c[0], c[1], c[3], c[2], c[4], c[5]))
                ptr = prev_ptr[ff][kk]
                if ptr is None or ptr[0] == 'start':
                    next_f = ptr[1] if ptr is not None else (ff - 1)
                    break
                ff, kk = ptr[1], ptr[2]
            seg.reverse()
            segments.append(seg)
            cur_f = next_f
        elif kind == 'prev':
            cur_f = f_ref
        else:
            break
    segments.reverse()

    def _build_flight(seg, neighbour_ok=False):
        xs = [p[1] for p in seg]
        ys = [p[2] for p in seg]
        bbox_trv = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) if len(seg) >= 2 else 0.0
        path_trv = sum(math.hypot(xs[k + 1] - xs[k], ys[k + 1] - ys[k]) for k in range(len(seg) - 1))
        body_mean = sum(float(p[5]) for p in seg) / float(len(seg))
        pts_filled = []
        for idx_i, p in enumerate(seg):
            pts_filled.append([
                int(p[0]),
                round(float(p[1]), 2),
                round(float(p[2]), 2),
                round(math.sqrt(max(1.0, float(p[3]))), 2),
                round(float(p[4]), 1),
            ])
            if idx_i + 1 < len(seg) and interp_lim > 0:
                fa, fb = seg[idx_i][0], seg[idx_i + 1][0]
                gap_len = fb - fa - 1
                if 1 <= gap_len <= interp_lim:
                    xa, ya, sa = seg[idx_i][1], seg[idx_i][2], seg[idx_i][4]
                    xb, yb, sb = seg[idx_i + 1][1], seg[idx_i + 1][2], seg[idx_i + 1][4]
                    dist_ab = math.hypot(xb - xa, yb - ya)
                    # Strictly forbid invented bridges: only interpolate short micro-gaps with small step
                    max_interp_d = 110.0 if gap_len == 1 else 120.0
                    if dist_ab <= max_interp_d:
                        span_ab = float(fb - fa)
                        for fk in range(fa + 1, fb):
                            alpha = (fk - fa) / span_ab
                            pts_filled.append([
                                int(fk),
                                round(xa + alpha * (xb - xa), 2),
                                round(ya + alpha * (yb - ya), 2),
                                4.0,
                                round(0.85 * (sa + alpha * (sb - sa)), 1),
                            ])
        pts_filled.sort(key=lambda r: r[0])
        peaks = sorted(float(p[4]) for p in seg)
        peak_med = peaks[len(peaks) // 2]
        f0_tr, f1_tr = int(pts_filled[0][0]), int(pts_filled[-1][0])
        fl_d = {
            'f0': f0_tr,
            'f1': f1_tr,
            'pts': pts_filled,
            'n': len(pts_filled),
            'raw_n': len(seg),
            'travel': round(bbox_trv, 1),
            'path_travel': round(path_trv, 1),
            'res': 1.5,
            'peak': round(peak_med, 1),
            'fill': round(len(seg) / max(1.0, float(f1_tr - f0_tr + 1)), 3),
            'body': round(body_mean, 3),
            'own': len(pts_filled),
        }
        if neighbour_ok:
            fl_d['neighbour_ok'] = True
        return fl_d

    dp_raw_frames = sum(len(seg) for seg in segments)
    dropped_short = 0
    dropped_travel = 0
    dropped_body = 0
    flights = []
    short_pool = []
    for seg in segments:
        xs = [p[1] for p in seg]
        ys = [p[2] for p in seg]
        bbox_trv = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) if len(seg) >= 2 else 0.0
        path_trv = sum(math.hypot(xs[k + 1] - xs[k], ys[k + 1] - ys[k]) for k in range(len(seg) - 1))
        strict_cnt = sum(1 for p in seg if p[6] == 0)
        body_mean = sum(float(p[5]) for p in seg) / float(len(seg))
        y_mean = sum(ys) / float(len(ys))
        # Standalone clean 3-frame open-air fast shot (>= 45 px far court, >= 65 px near court) passes directly
        fast_3_trv = 45.0 if y_mean < 580.0 else 65.0
        fast_3 = (len(seg) == 3 and strict_cnt == 3 and body_mean <= 0.25 and bbox_trv >= fast_3_trv)
        # Clean open-air 4+ frame segments in glare need >= 2 strict peaks AND (>=50% strict or >=90 px travel)
        req_strict = 2 if (len(seg) >= int(min_len) and body_mean <= 0.25 and (strict_cnt * 2 >= len(seg) or bbox_trv >= 90.0)) else max(2, int(min_len) - 1)
        if not fast_3 and (len(seg) < int(min_len) or strict_cnt < req_strict):
            # Hold clean open-air 2-3 frame bursts for neighbour-support check against validated flights
            min_nb_trv = 12.0 if y_mean < 580.0 else (18.0 if len(seg) == 3 else 24.0)
            if 2 <= len(seg) <= 3 and strict_cnt >= 2 and body_mean <= 0.25 and bbox_trv >= min_nb_trv:
                short_pool.append(seg)
            else:
                dropped_short += len(seg)
            continue
        # Far-court lob apexes & soft volleys (y_mean < 580, open air) travel 28-64 px across 4-6 frames
        far_open_air = (y_mean < 580.0 and body_mean <= 0.25 and strict_cnt >= 2)
        req_travel = 28.0 if far_open_air else float(min_travel)
        if max(bbox_trv, 0.7 * path_trv) < req_travel:
            dropped_travel += len(seg)
            continue
        if body_mean >= 0.70 and bbox_trv < 220.0:
            dropped_body += len(seg)
            continue
        # Reject short vertical downward hand->shoes false tracks on untracked far-court players
        x_span = (max(xs) - min(xs)) if xs else 0.0
        y_span = (max(ys) - min(ys)) if ys else 0.0
        dy_net = (ys[-1] - ys[0]) if len(ys) >= 2 else 0.0
        if (
            len(seg) < 10
            and 380.0 <= y_mean <= 575.0
            and x_span <= 35.0
            and dy_net > 25.0
            and y_span > 1.3 * max(1.0, x_span)
            and bbox_trv < 85.0
        ):
            dropped_body += len(seg)
            continue
        flights.append(_build_flight(seg, neighbour_ok=False))

    # Promote clean open-air 2-3 frame bursts that sit near their immediate temporal neighbour flight
    # (<=18 frames / 0.60 s, reachable speed) without inventing any synthetic bridge points across the gap!
    nb_gap_lim = max(10, int(round(18.0 / fps_scale)))
    promoted_nb = 0
    for _pass in range(3):
        if not short_pool or not flights:
            break
        remaining = []
        changed = False
        for seg in short_pool:
            sf0, sf1 = seg[0][0], seg[-1][0]
            sx0, sy0 = seg[0][1], seg[0][2]
            sx1, sy1 = seg[-1][1], seg[-1][2]
            left_fl = None
            right_fl = None
            for fl in flights:
                if fl['f1'] < sf0 and (left_fl is None or fl['f1'] > left_fl['f1']):
                    left_fl = fl
                elif fl['f0'] > sf1 and (right_fl is None or fl['f0'] < right_fl['f0']):
                    right_fl = fl
            ok_nb = False
            if left_fl is not None:
                dt_nb = sf0 - left_fl['f1']
                if 1 <= dt_nb <= nb_gap_lim:
                    lp = left_fl['pts'][-1]
                    d_nb = math.hypot(sx0 - float(lp[1]), sy0 - float(lp[2]))
                    if d_nb <= min(680.0, 145.0 * float(dt_nb)) * fps_scale:
                        ok_nb = True
            if not ok_nb and right_fl is not None:
                dt_nb = right_fl['f0'] - sf1
                if 1 <= dt_nb <= nb_gap_lim:
                    rp = right_fl['pts'][0]
                    d_nb = math.hypot(float(rp[1]) - sx1, float(rp[2]) - sy1)
                    if d_nb <= min(680.0, 145.0 * float(dt_nb)) * fps_scale:
                        ok_nb = True
            if ok_nb:
                flights.append(_build_flight(seg, neighbour_ok=True))
                promoted_nb += len(seg)
                changed = True
            else:
                remaining.append(seg)
        short_pool = remaining
        if not changed:
            break
    dropped_short += sum(len(seg) for seg in short_pool)

    if isinstance(diag_out, dict):
        diag_out.update({
            'dp_raw_frames': dp_raw_frames,
            'kept_raw_frames': sum(fl['raw_n'] for fl in flights),
            'promoted_short_nb': promoted_nb,
            'dropped_short': dropped_short,
            'dropped_travel': dropped_travel,
            'dropped_body_dp': dropped_body,
        })
    flights.sort(key=lambda fl: fl['f0'])
    return flights


def _heatmap_to_candidates(hm_u8, design_box, strict_thr=60, loose_thr=26, max_cands=8):
    """Extract `(strict, loose)` candidate lists in 1920x1080 design space from a `360x640` uint8 `p_ball` map.

    `hm_u8` encodes `round(p_ball * 255)` where `p_ball = 1 - P(class 0)` over all 255 ball-intensity classes.
    - `strict_thr=60` (`p_ball >= 0.235`): confident ball peak (seeds neural chains).
    - `loose_thr=26` (`p_ball >= 0.10`): softer ball peak (continues active chains across brief occlusions).
    """
    import cv2
    import numpy as np

    hmax = int(hm_u8.max())
    if hmax < int(loose_thr):
        return [], []

    sx_area = ((design_box[2] - design_box[0]) / float(TN_W)) * ((design_box[3] - design_box[1]) / float(TN_H))

    def _extract_cc(mask, cap):
        nc, lab, st, _ = cv2.connectedComponentsWithStats(mask, 8)
        out = []
        if nc <= 1:
            return out
        for j in range(1, nc):
            x, y, w, h, area = st[j]
            if area < 2 or area > 1400 or max(w, h) > 72:
                continue
            sub = hm_u8[y:y + h, x:x + w].astype(np.float32) * (lab[y:y + h, x:x + w] == j)
            wsum = float(sub.sum())
            if wsum <= 0.0:
                continue
            pk = float(sub.max())
            cx = x + float((sub.sum(0) * np.arange(w, dtype=np.float32)).sum() / wsum)
            cy = y + float((sub.sum(1) * np.arange(h, dtype=np.float32)).sum() / wsum)
            xd, yd = crop_pt_to_design(cx, cy, design_box)
            sc = pk * 0.4
            out.append((xd, yd, sc, max(2.0, float(area) * sx_area), 0.0))
        out.sort(key=lambda c: -c[2])
        return out[:cap]

    strict_m = (hm_u8 >= int(strict_thr)).astype(np.uint8)
    strict_c = _extract_cc(strict_m, max_cands)
    loose_m = ((hm_u8 >= int(loose_thr)) & (hm_u8 < int(strict_thr))).astype(np.uint8)
    loose_c = _extract_cc(loose_m, max_cands)
    return strict_c, loose_c


def _run_tracknet_stream(
    video_path,
    t0,
    dur,
    src_w,
    src_h,
    src_fps,
    crop_views,
    model,
    device,
    batch_size=16,
    full_60fps=False,
    use_fp16=True,
):
    """Stream N-view (2 or 4) native-4K frames through FFmpeg and run batched TrackNet `p_ball` inference."""
    import contextlib
    import numpy as np
    import torch

    # Accept either a single legacy far_crop dict or a list of cropped view dicts
    crops = [crop_views] if isinstance(crop_views, dict) else list(crop_views)
    n_views = 1 + len(crops)

    sample_step = 1 if (full_60fps or float(src_fps) <= 35.0) else 2
    eff_fps = float(src_fps) / float(sample_step)
    temporal_dt = 2 if (full_60fps and float(src_fps) > 45.0) else 1

    fg = build_multiview_filtergraph([c['px'] for c in crops], sample_step=sample_step, far_glare_rolloff=True)
    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin',
        '-ss', f'{max(0.0, float(t0)):.3f}',
        '-t', f'{float(dur):.3f}',
        '-i', str(video_path),
        '-filter_complex', fg,
        '-map', '[out]',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-',
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = TN_W * (TN_H * n_views) * 3

    view_frames = [[] for _ in range(n_views)]
    try:
        while True:
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            im = np.frombuffer(raw, np.uint8).reshape(TN_H * n_views, TN_W, 3)
            for vi in range(n_views):
                view_frames[vi].append(im[vi * TN_H:(vi + 1) * TN_H].copy())
    finally:
        proc.stdout.close()
        proc.wait()

    n = len(view_frames[0])
    if n == 0:
        return (), eff_fps, {'n_frames': 0, 'v1_hits': 0, 'v2_hits': 0, 'hm_max': 0, 'p50_hits': 0, 'p15_hits': 0}

    design_boxes = [(0.0, 0.0, W_DESIGN, H_DESIGN)] + [c['design'] for c in crops]
    autocast_ok = bool(use_fp16 and device.type in ('mps', 'cuda'))

    def _infer_view(frames_list, design_box):
        strict_out = [[] for _ in range(n)]
        loose_out = [[] for _ in range(n)]
        hits_s = 0
        hits50 = 0
        hits15 = 0
        hm_max_seen = 0
        bs = max(1, int(batch_size))
        with torch.inference_mode():
            for start in range(0, n, bs):
                end = min(n, start + bs)
                b_len = end - start
                arr = np.empty((b_len, 9, TN_H, TN_W), dtype=np.float32)
                for j, idx in enumerate(range(start, end)):
                    f0 = frames_list[idx]
                    f1 = frames_list[max(0, idx - temporal_dt)]
                    f2 = frames_list[max(0, idx - 2 * temporal_dt)]
                    arr[j, 0:3] = f0.transpose(2, 0, 1) * (1.0 / 255.0)
                    arr[j, 3:6] = f1.transpose(2, 0, 1) * (1.0 / 255.0)
                    arr[j, 6:9] = f2.transpose(2, 0, 1) * (1.0 / 255.0)
                inp = torch.from_numpy(arr).to(device)
                ctx = (
                    torch.autocast(device_type=device.type, dtype=torch.float16)
                    if autocast_ok
                    else contextlib.nullcontext()
                )
                with ctx:
                    logits = model(inp)
                logits_f = logits.float()
                log_p0 = logits_f[:, 0, :] - torch.logsumexp(logits_f, dim=1)
                p_ball = (1.0 - torch.exp(log_p0)).clamp_(0.0, 1.0)
                hms = (p_ball * 255.0).round().to(torch.uint8).detach().cpu().numpy()
                del inp, logits, logits_f, log_p0, p_ball
                for j, idx in enumerate(range(start, end)):
                    hm = hms[j].reshape(TN_H, TN_W)
                    m_v = int(hm.max())
                    if m_v > hm_max_seen:
                        hm_max_seen = m_v
                    if m_v >= 128:
                        hits50 += 1
                    if m_v >= 38:
                        hits15 += 1
                    sc, lc = _heatmap_to_candidates(hm, design_box)
                    if sc:
                        hits_s += 1
                    strict_out[idx] = sc
                    loose_out[idx] = lc
        if device.type == 'mps':
            torch.mps.empty_cache()
        elif device.type == 'cuda':
            torch.cuda.empty_cache()
        return strict_out, loose_out, hits_s, hits50, hits15, hm_max_seen

    import gc
    strict_all = []
    loose_all = []
    stats_out = {'n_frames': n, 'num_views': n_views, 'hm_max': 0, 'fp16': autocast_ok}
    for vi in range(n_views):
        vs, vl, hs, h50, h15, vmax = _infer_view(view_frames[vi], design_boxes[vi])
        strict_all.append(vs)
        loose_all.append(vl)
        stats_out[f'v{vi + 1}_hits'] = hs
        stats_out[f'v{vi + 1}_p50'] = h50
        stats_out[f'v{vi + 1}_p15'] = h15
        if vmax > stats_out['hm_max']:
            stats_out['hm_max'] = vmax
        # Release frames eagerly to keep peak RAM low on 4-view 60fps clips
        view_frames[vi] = []
        gc.collect()
    return (strict_all, loose_all), eff_fps, stats_out


def _round_cands_for_cache(cands_by_frame):
    return [
        [[round(float(c[0]), 2), round(float(c[1]), 2), round(float(c[2]), 1), round(float(c[3]), 1), round(float(c[4]), 1)] for c in fr]
        for fr in cands_by_frame
    ]


def track_clip_tracknet(
    work_dir,
    clip_id,
    t0,
    t1,
    model,
    device,
    court=None,
    track_json=None,
    out_npz=None,
    batch_size=8,
    full_60fps=False,
    use_fp16=True,
    fuse_dir=None,
    relink_only=False,
    num_views=2,
):
    """Run N-view (2 or 4) native-4K TrackNet `p_ball` tracking (or <1 s relink) and save `match/ball4k/<clip_id>.npz`."""
    import numpy as np
    from closeup import track_at

    t_start = time.time()
    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    if out_npz is None:
        out_dir = os.path.join(match_dir, 'ball4k')
        os.makedirs(out_dir, exist_ok=True)
        out_npz = os.path.join(out_dir, f'{clip_id}.npz')
    else:
        os.makedirs(os.path.dirname(os.path.abspath(out_npz)), exist_ok=True)
    raw_cache_path = os.path.join(os.path.dirname(out_npz), f'{clip_id}_raw.json')

    loaded_raw = False
    if relink_only and os.path.isfile(raw_cache_path):
        doc_r = json.load(open(raw_cache_path))
        t0 = float(doc_r['t0'])
        eff_fps = float(doc_r['fps'])
        dur = float(doc_r.get('dur') or max(0.5, float(t1) - float(t0)))
        strict_views = [doc_r['v1_s'], doc_r['v2_s']]
        loose_views = [doc_r['v1_l'], doc_r['v2_l']]
        for k_v in (3, 4):
            if f'v{k_v}_s' in doc_r:
                strict_views.append(doc_r[f'v{k_v}_s'])
                loose_views.append(doc_r.get(f'v{k_v}_l') or [[] for _ in range(len(doc_r['v1_s']))])
        n_views_used = len(strict_views)
        stats = doc_r.get('stats') or {'n_frames': len(strict_views[0]), 'v1_hits': 0, 'v2_hits': 0, 'v1_p50': 0, 'v2_p50': 0, 'v1_p15': 0, 'v2_p15': 0, 'hm_max': 255, 'fp16': True}
        src_w, src_h, hires_flag, far_mag = int(doc_r.get('src_w', 3840)), int(doc_r.get('src_h', 2160)), bool(doc_r.get('hires', True)), float(doc_r.get('far_mag', 1.94))
        loaded_raw = True
    else:
        src = ball_4k.resolve_hires_source(work_dir, t0, t1)
        src_w, src_h, src_fps = ball_4k._probe_video(src['file'])
        hires_flag = bool(src['hires'])
        # Snap seek timestamp to the exact source frame grid (matching FFmpeg `-ss` frame selection, AH107 finding iii)
        rel_req = max(0.0, float(t0) - float(src['shift']))
        rel_snap = math.ceil(rel_req * float(src_fps) - 1e-6) / max(1.0, float(src_fps))
        t0 = round(float(src['shift']) + rel_snap, 6)
        dur = max(0.5, float(t1) - float(t0))
        crop_views = compute_multi_crop_boxes(court, src_w, src_h, num_views=num_views)
        far_mag = max(c['mag'] for c in crop_views)

        views_out, eff_fps, stats = _run_tracknet_stream(
            src['file'], rel_snap, dur,
            src_w, src_h, src_fps, crop_views, model, device,
            batch_size=batch_size, full_60fps=full_60fps, use_fp16=use_fp16,
        )
        if not views_out:
            raise RuntimeError(f'ball_tracknet: zero frames decoded for {clip_id} from {src["file"]}')
        strict_views, loose_views = views_out
        n_views_used = len(strict_views)
        raw_payload = {
            't0': float(t0),
            'fps': float(eff_fps),
            'dur': float(dur),
            'num_views': int(n_views_used),
            'src_w': int(src_w),
            'src_h': int(src_h),
            'hires': hires_flag,
            'far_mag': far_mag,
            'stats': stats,
        }
        for vi in range(n_views_used):
            raw_payload[f'v{vi + 1}_s'] = _round_cands_for_cache(strict_views[vi])
            raw_payload[f'v{vi + 1}_l'] = _round_cands_for_cache(loose_views[vi])
        tmp_raw = raw_cache_path + '.tmp'
        with open(tmp_raw, 'w', encoding='utf-8') as rfh:
            json.dump(raw_payload, rfh)
        os.replace(tmp_raw, raw_cache_path)

    n_frames = len(strict_views[0])
    if n_views_used <= 2:
        strict_fused = [fuse_view_candidates(strict_views[0][i], strict_views[1][i], court=court) for i in range(n_frames)]
        loose_fused = [fuse_view_candidates(loose_views[0][i], loose_views[1][i], court=court) for i in range(n_frames)]
    else:
        strict_fused = [fuse_multi_view_candidates([sv[i] for sv in strict_views], court=court) for i in range(n_frames)]
        loose_fused = [fuse_multi_view_candidates([lv[i] for lv in loose_views], court=court) for i in range(n_frames)]
    raw_fused_hits = sum(1 for fr in strict_fused if fr)

    # 1. Remove both short-run stationary spare balls (scaled for 30 vs 60 fps) and long-span static clusters
    st_r = 4.5 if eff_fps <= 35.0 else 3.5
    st_hits = 5 if eff_fps <= 35.0 else 9
    st_win = 7 if eff_fps <= 35.0 else 13
    strict_clean = suppress_stationary_runs(strict_fused, radius_px=st_r, min_hits=st_hits, window_frames=st_win)
    loose_clean = suppress_stationary_runs(loose_fused, radius_px=st_r, min_hits=st_hits, window_frames=st_win)
    min_f_static = 12 if eff_fps <= 35.0 else 22
    min_span_static = 24 if eff_fps <= 35.0 else 44
    strict_clean, _ = ball_clean.suppress_static_clusters(
        strict_clean, radius_px=6.0, min_frames=min_f_static, min_span_frames=min_span_static
    )
    loose_clean, _ = ball_clean.suppress_static_clusters(
        loose_clean, radius_px=6.0, min_frames=min_f_static, min_span_frames=min_span_static
    )
    raw_union_hits = sum(1 for fr in strict_clean if fr)

    # 2. Load player boxes BEFORE DP so body-interior candidates are downweighted inside Viterbi
    trf = track_json or os.path.join(match_dir, 'tracks', f'{clip_id}.json')
    frames_tr, tr_fps = None, 30.0
    if os.path.isfile(trf):
        tr = json.load(open(trf))
        tr_t0 = float(tr.get('t0') or 0.0)
        tr_fps = float(tr.get('fps') or (30000.0 / 1001.0))
        nf_tr = int(math.ceil(dur * tr_fps)) + 2
        off = int(round((float(t0) - tr_t0) * tr_fps))
        frames_tr = [track_at(tr, q + off) for q in range(nf_tr)]
        frames_tr = bridge_stationary_far_boxes(frames_tr, max_gap_frames=60, max_move_px=95.0, far_y_max=575.0)
        strict_clean = tag_body_candidates(strict_clean, frames_tr, float(t0), eff_fps, tr_fps=tr_fps)
        loose_clean = tag_body_candidates(loose_clean, frames_tr, float(t0), eff_fps, tr_fps=tr_fps)

    # 3. Globally optimal Single-Ball Viterbi DP (<=1 flight/frame, zero invented bridges!)
    dp_diag = {}
    flights = link_neural_flights(
        strict_clean, loose_clean, fps=eff_fps,
        min_len=4, max_gap=(10 if eff_fps > 45.0 else 6), max_interp_gap=(3 if eff_fps > 45.0 else 2),
        max_step_1080=175.0, min_travel=65.0,
        diag_out=dp_diag,
    )

    before_n = len(flights)
    before_raw_f = sum(int(fl.get('raw_n', fl.get('n', 0))) for fl in flights)
    if frames_tr is not None:
        flights = ball_4k.filter_flights_against_boxes(
            flights, frames_tr, float(t0), float(t0), fps=tr_fps, bfps=eff_fps,
            min_open_air_pts=(3 if eff_fps <= 35.0 else 4),
            min_open_air_travel=65.0,
        )
    after_box_raw_f = sum(int(fl.get('raw_n', fl.get('n', 0))) for fl in flights)

    fused_added = 0
    if fuse_dir:
        sec_npz = os.path.join(os.path.abspath(fuse_dir), f'{clip_id}.npz')
        if os.path.isfile(sec_npz):
            try:
                sd = np.load(sec_npz, allow_pickle=True)
                sraw = sd['flights']
                sraw = sraw.item() if sraw.ndim == 0 else list(sraw)
                s_fl = json.loads(sraw) if isinstance(sraw, str) else list(sraw)
                n_pre = len(flights)
                merged_fl = merge_flight_sets(
                    flights, s_fl, float(t0), float(eff_fps),
                    float(sd['t0']), float(sd['fps']), n_frames,
                )
                if frames_tr is not None:
                    merged_fl = ball_4k.filter_flights_against_boxes(
                        merged_fl, frames_tr, float(t0), float(t0), fps=tr_fps, bfps=eff_fps,
                        min_open_air_pts=(3 if eff_fps <= 35.0 else 4),
                        min_open_air_travel=65.0,
                    )
                flights = merged_fl
                fused_added = max(0, len(flights) - n_pre)
            except Exception as exc:
                print(f'ball_tracknet {clip_id}: fuse_dir skipped ({exc})', flush=True)

    path = np.full((n_frames, 3), np.nan, np.float32)
    for fl in sorted(flights, key=lambda f: f.get('own', 0)):
        for pt in fl.get('pts') or []:
            fk = int(pt[0])
            if 0 <= fk < n_frames:
                path[fk] = [float(pt[1]), float(pt[2]), float(pt[3])]

    tmp_npz = out_npz + '.tmp.npz'
    vtag = f'{n_views_used}view'
    src_tag = (f'tracknet_4k_{vtag}_neural' if hires_flag else f'tracknet_proxy_{vtag}_neural') + ('_fused' if fused_added > 0 else '')
    np.savez_compressed(
        tmp_npz,
        t0=float(t0),
        fps=float(eff_fps),
        path=path,
        flights=json.dumps(flights),
        source=src_tag,
    )
    os.replace(tmp_npz, out_npz)
    cov = float(np.isfinite(path[:, 0]).mean()) if n_frames > 0 else 0.0
    raw_cov = raw_union_hits / float(max(1, n_frames))
    dt_s = round(time.time() - t_start, 1)
    dp_raw_f = int(dp_diag.get('dp_raw_frames', 0))
    kept_raw_f = int(dp_diag.get('kept_raw_frames', 0))
    prom_nb = int(dp_diag.get('promoted_short_nb', 0))
    dr_short = int(dp_diag.get('dropped_short', 0))
    dr_trv = int(dp_diag.get('dropped_travel', 0))
    dr_body_dp = int(dp_diag.get('dropped_body_dp', 0))
    dr_body_box = max(0, before_raw_f - after_box_raw_f)
    print(
        f"ball_tracknet {clip_id} ({src_w}x{src_h}->{eff_fps:.2f}fps, {vtag}, far_mag={far_mag}x, {'relink' if loaded_raw else device}, {dt_s}s): "
        f"raw_fused={raw_fused_hits} -> after_stat={raw_union_hits}/{n_frames}f ({raw_cov:.1%}) -> "
        f"dp_raw={dp_raw_f} -> kept_raw={kept_raw_f} (nb_prom=+{prom_nb} short=-{dr_short} trv=-{dr_trv} body_dp=-{dr_body_dp}) -> "
        f"after_box={after_box_raw_f} (-{dr_body_box}) "
        f"flights={len(flights)}/{before_n}(+{fused_added}) cov={cov:.1%}",
        flush=True,
    )
    return {
        'clip_id': clip_id,
        'file': out_npz,
        'backend': src_tag,
        'num_views': n_views_used,
        'flights': len(flights),
        'dropped_body': max(0, before_n - (len(flights) - fused_added)),
        'fused_added': fused_added,
        'raw_fused_hits': raw_fused_hits,
        'after_stat_hits': raw_union_hits,
        'dp_raw_frames': dp_raw_f,
        'kept_raw_frames': kept_raw_f,
        'promoted_short_nb': prom_nb,
        'after_box_raw_frames': after_box_raw_f,
        'dropped_short': dr_short,
        'dropped_travel': dr_trv,
        'dropped_body_dp': dr_body_dp,
        'dropped_body_box': dr_body_box,
        'raw_union_cov': round(raw_cov, 4),
        'coverage': round(cov, 4),
        'v1_hits': stats.get('v1_hits', 0),
        'v2_hits': stats.get('v2_hits', 0),
        'v3_hits': stats.get('v3_hits', 0),
        'v4_hits': stats.get('v4_hits', 0),
        'v1_p50': stats.get('v1_p50', 0),
        'v2_p50': stats.get('v2_p50', 0),
        'v1_p15': stats.get('v1_p15', 0),
        'v2_p15': stats.get('v2_p15', 0),
        'n_frames': n_frames,
        'hm_max': stats.get('hm_max', 0),
        'elapsed_s': dt_s,
    }


def _cached_source_tag(npz_path):
    try:
        import numpy as np

        d = np.load(npz_path, allow_pickle=True)
        return str(d['source'].item() if d['source'].ndim == 0 else d['source']) if 'source' in d else ''
    except Exception:
        return ''


def _cached_is_tracknet(npz_path):
    src = _cached_source_tag(npz_path)
    return ('neural' in src) or src.startswith('wasb_')


def clip_infer_window(point, stretches=None):
    """Choose tight `[t0, t1]` around a clip's active window `[start_t - 1.5, max(end, dead_t) + 1.5]`. Pure."""
    cid = str((point or {}).get('id') or '')
    idx = int(cid[1:]) if cid[1:].isdigit() else None
    st_a, st_b = None, None
    if stretches and idx is not None and 0 <= idx < len(stretches):
        st_a, st_b = float(stretches[idx][0]), float(stretches[idx][1])
    p_lo = point.get('start_t') if point.get('start_t') is not None else point.get('serve_t')
    p_hi = point.get('end') if point.get('end') is not None else point.get('dead_t')
    if p_lo is not None and p_hi is not None:
        a = max(0.0, float(p_lo) - 1.5)
        b = max(float(p_hi), float(point.get('dead_t') or p_hi)) + 1.5
        if st_a is not None and st_b is not None:
            a = max(st_a, a)
            b = min(st_b, b)
        if b > a + 1.0:
            return round(a, 3), round(b, 3)
    if st_a is not None and st_b is not None:
        return round(st_a, 3), round(st_b, 3)
    a = max(0.0, float(p_lo or 0.0) - 1.5)
    b = float(p_hi or (a + 20.0)) + 1.5
    return round(a, 3), round(b, 3)


def ensure_tracknet_for_points(
    work_dir,
    pts_doc,
    stretches=None,
    force=False,
    weights_path=None,
    device='auto',
    batch_size=16,
    full_60fps=False,
    allow_download=False,
    use_fp16=True,
    fuse_dir=None,
    relink_only=False,
    num_views=2,
):
    """Ensure `match/ball4k/cN.npz` exists with native-4K TrackNet neural tracks for every clip in `pts_doc`."""
    work_dir = os.path.abspath(work_dir)
    match_dir = os.path.join(work_dir, 'match')
    court_f = os.path.join(work_dir, 'court.json')
    court = court_file.load_court(court_f) if os.path.isfile(court_f) else {}
    code_mtime = max(
        os.path.getmtime(os.path.abspath(__file__)),
        os.path.getmtime(os.path.abspath(ball_4k.__file__)),
    )

    todo = []
    results = []
    for p in (pts_doc or {}).get('points') or []:
        if not isinstance(p, dict) or 'id' not in p:
            continue
        cid = str(p['id'])
        out_npz = os.path.join(match_dir, 'ball4k', f'{cid}.npz')
        if not force and not relink_only and os.path.isfile(out_npz):
            src_tag = _cached_source_tag(out_npz)
            if src_tag.startswith('wasb_'):
                results.append({'clip_id': cid, 'file': out_npz, 'cached': True, 'backend': src_tag})
                continue
            if os.path.getmtime(out_npz) >= code_mtime and ('neural' in src_tag):
                results.append({'clip_id': cid, 'file': out_npz, 'cached': True, 'backend': f'tracknet_4k_{int(num_views)}view_neural'})
                continue
        a, b = clip_infer_window(p, stretches=stretches)
        todo.append((cid, a, b, p.get('track'), out_npz))

    if not todo:
        return results

    need_model = any(
        not (relink_only and os.path.isfile(os.path.join(os.path.dirname(out_npz), f'{cid}_raw.json')))
        for cid, _, _, _, out_npz in todo
    )
    model, dev = load_tracknet_model(weights_path=weights_path, device=device, allow_download=allow_download) if need_model else (None, 'relink')
    for cid, a, b, trk, out_npz in todo:
        res = track_clip_tracknet(
            work_dir, cid, a, b, model, dev,
            court=court, track_json=trk, out_npz=out_npz,
            batch_size=batch_size, full_60fps=full_60fps,
            use_fp16=use_fp16, fuse_dir=fuse_dir,
            relink_only=relink_only,
            num_views=num_views,
        )
        results.append(res)
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description='Run 2-view or 4-view native-4K TrackNet neural ball tracking on MPS/CUDA/CPU.')
    ap.add_argument('--work', required=True, help='Work directory containing clean4k.mp4, court.json, and match/')
    ap.add_argument('--clips', default='', help='Optional comma-separated clip IDs (e.g. c0,c4); default: all clips in points.json')
    ap.add_argument('--force', action='store_true', help='Recompute existing match/ball4k/cN.npz files')
    ap.add_argument('--relink-only', action='store_true', help='Re-link flights in <1s from cached match/ball4k/cN_raw.json without re-running MPS')
    ap.add_argument('--weights', default=None, help='Path to TrackNet .pt weights (default ~/kicksmash-local/models/tracknet_tennis.pt)')
    ap.add_argument('--download-weights', action='store_true', help='Download SHA-256-pinned weights if missing (requires owner OK)')
    ap.add_argument('--device', default='auto', help='PyTorch device: auto (prefers mps), mps, cuda, or cpu')
    ap.add_argument('--batch-size', type=int, default=8, help='Batch size for TrackNet forward pass (default 8; safe under 6 GB MPS RAM)')
    ap.add_argument('--views', type=int, default=2, choices=[2, 4], help='Number of native-4K views (2=full+far, 4=full+far+far_left+far_right ultra-zoom)')
    ap.add_argument('--full-60fps', action='store_true', help='Infer all 60 fps frames (dt=2 stride) instead of native 30 fps')
    ap.add_argument('--no-fp16', action='store_true', help='Disable FP16 autocast on MPS/CUDA (force FP32 forward)')
    ap.add_argument('--fuse-dir', default=None, help='Optional directory of classical ball4k cN.npz files to fill remaining blind gaps')
    args = ap.parse_args(argv)

    work_dir = os.path.abspath(args.work)
    match_dir = os.path.join(work_dir, 'match')
    pts = json.load(open(os.path.join(match_dir, 'points.json')))
    st_f = os.path.join(match_dir, 'stretches.json')
    stretches = (json.load(open(st_f)).get('stretches') or []) if os.path.isfile(st_f) else []
    wanted = {x.strip() for x in args.clips.split(',') if x.strip()}
    if wanted:
        pts = {'points': [p for p in (pts.get('points') or []) if isinstance(p, dict) and p.get('id') in wanted]}

    t0_all = time.time()
    res = ensure_tracknet_for_points(
        work_dir, pts, stretches=stretches, force=args.force,
        weights_path=args.weights, device=args.device,
        batch_size=args.batch_size, full_60fps=args.full_60fps,
        allow_download=args.download_weights,
        use_fp16=not args.no_fp16,
        fuse_dir=args.fuse_dir,
        relink_only=args.relink_only,
        num_views=args.views,
    )
    print('BALL_TRACKNET_DONE', json.dumps({'elapsed_s': round(time.time() - t0_all, 1), 'clips': res}), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
