"""Adaptive spatial backlit exposure recovery and subtle ball-color vibrancy (v8f).

AH68 empirical test on 4K HLG sunlit footage proved that global tone-map changes (`desat=0.4`,
`npl=250/350`) either strip the yellow ball's saturation or crush near-court shadows.
Instead, this module applies a purely SPATIAL, auto-adaptive fix:
  1. Measures far-court (`y < net_y`) vs near-court (`y >= net_y`) 90th-percentile luminance.
  2. When — and ONLY when — the far court is genuinely backlit (`far_p90 > 190` and
     `far_p90 - near_p90 > 25`), applies a seamless cosine-feathered vertical graduated ND
     darkening + highlight compression across the upper half (`y <= net_y`), fading cleanly to
     zero at `net_y + 90` so the near court is 100% untouched.
  3. Optionally adds a subtle optical yellow-green vibrancy boost (`+18%` saturation strictly on
     yellow-green hues H in [20..46] in OpenCV HSV) so the real padel ball stands out naturally
     without painting synthetic overlays.

Pure stdlib at import time (`plan_graduated_nd` runs in CI without numpy/cv2).
"""
import math


def plan_graduated_nd(
    far_p90,
    near_p90,
    far_clip_frac=0.0,
    min_far_p90=190.0,
    min_delta=25.0,
    target_delta=40.0,
    target_far_p90=180.0,
):
    """Compute adaptive graduated-ND parameters from measured court luminance. Pure.

    Returns a dict:
      - `active`: bool (`False` on evenly lit indoor/night courts -> exact no-op)
      - `gain_top`: float in `[0.66, 1.0]` multiplicative darkening at top of far court
      - `gamma_top`: float in `[1.0, 1.32]` highlight compression gamma at top of far court
      - `yellow_boost`: float in `[0.0, 0.25]` subtle selective yellow-green saturation boost
    """
    fp = float(far_p90)
    np90 = float(near_p90)
    clip = float(far_clip_frac or 0.0)
    delta = fp - np90
    if fp <= float(min_far_p90) and clip <= 0.03:
        return {'active': False, 'gain_top': 1.0, 'gamma_top': 1.0, 'yellow_boost': 0.0, 'delta_p90': round(delta, 1)}
    if delta <= float(min_delta) and fp <= 220.0 and clip <= 0.05:
        return {'active': False, 'gain_top': 1.0, 'gamma_top': 1.0, 'yellow_boost': 0.0, 'delta_p90': round(delta, 1)}

    # Compute target far_p90 that respects both absolute ceiling and far-near balance.
    want_p90 = min(float(target_far_p90), np90 + float(target_delta))
    want_p90 = max(145.0, min(want_p90, fp))
    raw_gain = want_p90 / max(fp, 1.0)
    # Clamp gain gently so far court never looks unnaturally dark (-0.6 stops max).
    gain_top = max(0.68, min(0.92, raw_gain))
    # Extra gentle highlight gamma roll-off proportional to backlight severity.
    sev = max(0.0, min(1.0, (delta - float(min_delta)) / 65.0 + clip * 2.0))
    gamma_top = round(1.0 + 0.24 * sev, 3)
    yellow_boost = round(0.14 + 0.10 * sev, 3)
    return {
        'active': True,
        'gain_top': round(gain_top, 3),
        'gamma_top': gamma_top,
        'yellow_boost': yellow_boost,
        'delta_p90': round(delta, 1),
    }


def measure_frame_exposure(img_bgr, net_y_frac=0.52):
    """Measure `(far_stats, near_stats)` on a single BGR frame."""
    import cv2
    import numpy as np
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    split = max(int(h * 0.15), min(int(h * 0.80), int(round(h * float(net_y_frac)))))
    y_top = int(h * 0.12)
    y_bot = int(h * 0.94)
    x_l_f, x_r_f = int(w * 0.12), int(w * 0.88)
    x_l_n, x_r_n = int(w * 0.06), int(w * 0.94)
    far_roi = gray[y_top:split, x_l_f:x_r_f]
    near_roi = gray[split:y_bot, x_l_n:x_r_n]
    far_st = {
        'p50': float(np.percentile(far_roi, 50)),
        'p90': float(np.percentile(far_roi, 90)),
        'clip_frac': float(np.mean(far_roi >= 248)),
    }
    near_st = {
        'p05': float(np.percentile(near_roi, 5)),
        'p50': float(np.percentile(near_roi, 50)),
        'p90': float(np.percentile(near_roi, 90)),
    }
    return far_st, near_st


def plan_exposure_from_frames(frames_bgr, net_y_frac=0.52):
    """Aggregate exposure measurements across sample frames and return a graduated-ND plan."""
    import numpy as np
    f_p90s, n_p90s, clips = [], [], []
    for im in (frames_bgr or []):
        if im is None:
            continue
        fst, nst = measure_frame_exposure(im, net_y_frac=net_y_frac)
        f_p90s.append(fst['p90'])
        n_p90s.append(nst['p90'])
        clips.append(fst['clip_frac'])
    if not f_p90s:
        return {'active': False, 'gain_top': 1.0, 'gamma_top': 1.0, 'yellow_boost': 0.0, 'delta_p90': 0.0}
    return plan_graduated_nd(
        float(np.median(f_p90s)),
        float(np.median(n_p90s)),
        far_clip_frac=float(np.median(clips)),
    )


_MASK_CACHE = {}


def _vertical_mask(h, net_y_frac=0.52):
    """Smooth cosine-feathered vertical mask (float32, shape (h, 1, 1)): 1.0 in far half, 0.0 in near half."""
    import numpy as np
    key = (int(h), round(float(net_y_frac), 3))
    cached = _MASK_CACHE.get(key)
    if cached is not None:
        return cached
    y_net = int(round(h * float(net_y_frac)))
    y0 = max(0, y_net - int(round(h * 0.05)))
    y1 = min(h, y_net + int(round(h * 0.09)))
    ys = np.arange(h, dtype=np.float32)
    m = np.zeros(h, dtype=np.float32)
    m[:y0] = 1.0
    if y1 > y0:
        u = (ys[y0:y1] - float(y0)) / float(y1 - y0)
        m[y0:y1] = 0.5 * (1.0 + np.cos(math.pi * u))
    res = m[:, None, None]
    _MASK_CACHE[key] = res
    return res


def apply_graduated_nd(img_bgr, params, net_y_frac=0.52):
    """Apply seamless far-court graduated ND + optional subtle yellow-green ball vibrancy to one BGR frame.

    Near court (`m == 0`) is byte-for-byte untouched. Fast (~3-5 ms on 1080p/4K).
    """
    if not params or not params.get('active'):
        return img_bgr
    import cv2
    import numpy as np

    h, w = img_bgr.shape[:2]
    m = _vertical_mask(h, net_y_frac=net_y_frac)
    nz = np.nonzero(m[:, 0, 0] > 1e-4)[0]
    y_cut = int(nz[-1]) + 1 if nz.size else 0
    if y_cut <= 0:
        return img_bgr

    out = img_bgr.copy()
    roi = out[:y_cut]
    m_roi = m[:y_cut]  # shape (y_cut, 1, 1)

    gain = float(params.get('gain_top', 0.82))
    gamma = float(params.get('gamma_top', 1.15))
    lut_key = (round(gain, 4), round(gamma, 4))
    lut = _MASK_CACHE.get(lut_key)
    if lut is None:
        x = np.arange(256, dtype=np.float32) / 255.0
        dark_curve = np.clip((x ** gamma) * gain, 0.0, 1.0) * 255.0
        lut = np.clip(np.round(dark_curve), 0, 255).astype(np.uint8)
        _MASK_CACHE[lut_key] = lut
    roi_dark = cv2.LUT(roi, lut)
    blended = (roi.astype(np.float32) * (1.0 - m_roi) + roi_dark.astype(np.float32) * m_roi)
    roi_u8 = np.clip(blended, 0, 255).astype(np.uint8)

    # Approach A: subtle selective yellow-green vibrancy on real padel ball hues (no synthetic painting!)
    yb = float(params.get('yellow_boost', 0.0))
    if yb > 0.01:
        hsv = cv2.cvtColor(roi_u8, cv2.COLOR_BGR2HSV)
        h_ch = hsv[:, :, 0]
        s_ch = hsv[:, :, 1]
        v_ch = hsv[:, :, 2]
        # OpenCV Hue 0..179: padel ball yellow-green lives cleanly in 20..46
        ymask = (h_ch >= 20) & (h_ch <= 46) & (s_ch >= 32) & (v_ch >= 85)
        if np.any(ymask):
            boost = np.broadcast_to(1.0 + yb * m_roi[:, :, 0], s_ch.shape)
            s_new = s_ch.astype(np.float32)
            s_new[ymask] = np.minimum(255.0, s_new[ymask] * boost[ymask])
            hsv[:, :, 1] = s_new.astype(np.uint8)
            roi_u8 = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    out[:y_cut] = roi_u8
    return out
