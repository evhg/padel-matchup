#!/usr/bin/env python3
"""Unit tests for scripts/highlights/ball_wasb.py (pure stdlib + numpy; optional torch shape check)."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np
import ball_tracknet
import ball_wasb

N = 0


def check(cond, msg=''):
    global N
    N += 1
    assert cond, f'check {N} failed: {msg}'


court = {'FAR_L0': 555.0, 'FAR_R0': 1365.0, 'FAR_TOP_Y': 310.0, 'NET_FOOT_Y': 574.0}

# 1. 2-view RGB filtergraph matches WASB 512x288 native-4K far crop
far = ball_tracknet.compute_far_crop_box(court, 3840, 2160)
fg = ball_wasb.build_wasb_filtergraph(far['px'], sample_step=2, far_glare_rolloff=True)
check('split=2[v1][v2]' in fg and 'scale=512:288:flags=area' in fg and 'vstack=inputs=2[out]' in fg and 'framestep=2,' in fg, fg)

# 2. wasb_heatmap_to_candidates extracts weighted centroid and maps accurately into 1920x1080 design space
hm = np.zeros((288, 512), dtype=np.float32)
# Strong peak centered at (256, 144) -> exact center of full view (960, 540)
for dy in range(-2, 3):
    for dx in range(-2, 3):
        hm[144 + dy, 256 + dx] = 0.90 * np.exp(-0.25 * (dx * dx + dy * dy))
# Weak glare peak at (100, 100) -> loose only
hm[100, 100] = 0.28
sc, lc = ball_wasb.wasb_heatmap_to_candidates(hm, (0.0, 0.0, 1920.0, 1080.0), strict_thr=0.45, loose_thr=0.18)
check(len(sc) == 1, f'expected 1 strict candidate, got {sc}')
check(len(lc) == 2, f'expected 2 loose candidates, got {lc}')
check(abs(sc[0][0] - 961.875) < 3.0 and abs(sc[0][1] - 541.875) < 3.0 and sc[0][2] >= 89.0, f'bad centroid/score: {sc[0]}')

# 3. align_raw_candidates_by_time aligns cached TrackNetV1 raw candidates onto WASB frame grid accurately
tn_raw = {
    't0': 10.0,
    'fps': 30.0,
    'v1_s': [[], [[900.0, 400.0, 75.0, 10.0, 0.0]], []],
    'v2_s': [[], [[901.0, 401.0, 82.0, 12.0, 0.0]], []],
    'v1_l': [[], [], []],
    'v2_l': [[], [], []],
}
a1s, a2s, a1l, a2l = ball_wasb.align_raw_candidates_by_time(10.0, 30.0, 3, tn_raw)
check(len(a1s) == 3 and len(a1s[1]) == 1 and len(a2s[1]) == 1 and len(a1s[0]) == 0, (a1s, a2s))
# Cross-architecture fusion boosts score when WASB + TrackNet agree and prefers WASB coordinate
fused = ball_tracknet.fuse_multi_view_candidates([
    a1s[1],
    a2s[1],
    [(899.5, 399.5, 84.0, 9.0, 0.0)],  # WASB v1
    [(899.2, 399.8, 86.0, 8.0, 0.0)],  # WASB v2 (highest priority)
], court=court)
check(len(fused) == 1 and abs(fused[0][0] - 899.2) < 1e-3 and fused[0][2] > 86.0 * 1.35, f'ensemble fusion failed: {fused}')

# 4. Security & safety invariants: weights_only=True only, pinned SHA-256, no silent downloads, valid ball_tracknet refs
import re
with open(os.path.join(HERE, 'ball_wasb.py'), 'r', encoding='utf-8') as fh:
    src_w = fh.read()
check('weights_only=False' not in src_w and 'weights_only=True' in src_w, 'weights_only=True required in ball_wasb.py')
check(isinstance(ball_wasb.WASB_SHA256, str) and len(ball_wasb.WASB_SHA256) == 64, 'pinned 64-hex WASB_SHA256 required')
for attr in sorted(set(re.findall(r'ball_tracknet\.([A-Za-z_][A-Za-z0-9_]*)', src_w))):
    check(hasattr(ball_tracknet, attr), f'ball_wasb references missing ball_tracknet.{attr}')
missing = False
try:
    ball_wasb.ensure_wasb_weights('/tmp/nonexistent-ks-wasb-weights.pth.tar', allow_download=False)
except FileNotFoundError:
    missing = True
check(missing, 'ensure_wasb_weights must refuse silent download when allow_download=False')

# 5. Optional PyTorch HRNet architecture + parameter count sanity check (runs on Mac/GPU envs with torch)
try:
    import torch
    m = ball_wasb.build_wasb_hrnet().eval()
    n_params = sum(p.numel() for p in m.parameters())
    check(1_200_000 <= n_params <= 1_800_000, f'unexpected HRNet param count: {n_params}')
    with torch.no_grad():
        y = m(torch.zeros((1, 9, 288, 512)))
    check(tuple(y.shape) == (1, 3, 288, 512), f'unexpected HRNet output shape: {tuple(y.shape)}')
except ImportError:
    pass

print(f'ok {N} checks')
