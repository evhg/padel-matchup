#!/usr/bin/env python3
"""WASB-HRNet (BMVC 2023, MIT License) multi-view native-4K 30 fps ball tracker + TrackNetV1 ensemble.

Architecture: 4-stage parallel multi-resolution HRNet (`nttcom/WASB-SBDT`, 1.48M params, F1=94.0% on tennis).
  - Keeps full spatial resolution across all 4 stages so tiny 4-6 px far-court padel balls are never lost
    in an 8x VGG bottleneck.
  - 3-in-3-out MIMO with 1-step sliding-window averaging (every frame's heatmap is averaged across 3
    consecutive windows `[t,t+1,t+2]`, `[t-1,t,t+1]`, `[t-2,t-1,t]`, cancelling single-frame glare jitter).
  - 2-view native-4K 30 fps (`full` + `far_center` ~1.95x crop, Standing Order 12) in streaming ring buffer
    (`< 1.5 GB` peak RAM on Mac MPS, ~10-15 s per clip).
  - Optional cross-architecture ensemble fusion (`--fuse-tracknet-raw <dir>`) fusing WASB-HRNet + cached
    TrackNetV1 raw candidates BEFORE globally optimal single-ball Viterbi DP (`ball_tracknet.link_neural_flights`).
"""

import argparse
import contextlib
import gc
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
import ball_tracknet

WASB_W = 512
WASB_H = 288
W_DESIGN = 1920.0
H_DESIGN = 1080.0

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

# Official MIT-licensed WASB-SBDT tennis checkpoint from nttcom/WASB-SBDT MODEL_ZOO.md
WASB_GDRIVE_ID = '14AeyIOCQ2UaQmbZLNQJa1H_eSwxUXk7z'
WASB_SHA256 = '9d391239ab10c733f8e5bfadf16ab72838e7a8ebc88e8ae2038501c03d42b4bb'
WASB_DOWNLOAD_URLS = [
    f'https://drive.usercontent.google.com/download?id={WASB_GDRIVE_ID}&export=download&confirm=t',
    f'https://drive.google.com/uc?export=download&id={WASB_GDRIVE_ID}',
]

DEFAULT_WEIGHTS = os.path.expanduser('~/kicksmash-local/models/wasb_tennis.pth.tar')

WASB_CFG = {
    'frames_in': 3,
    'frames_out': 3,
    'out_scales': [0],
    'MODEL': {
        'EXTRA': {
            'FINAL_CONV_KERNEL': 1,
            'PRETRAINED_LAYERS': ['*'],
            'STEM': {'INPLANES': 64, 'STRIDES': [1, 1]},
            'STAGE1': {
                'NUM_MODULES': 1, 'NUM_BRANCHES': 1, 'BLOCK': 'BOTTLENECK',
                'NUM_BLOCKS': [1], 'NUM_CHANNELS': [32], 'FUSE_METHOD': 'SUM',
            },
            'STAGE2': {
                'NUM_MODULES': 1, 'NUM_BRANCHES': 2, 'BLOCK': 'BASIC',
                'NUM_BLOCKS': [2, 2], 'NUM_CHANNELS': [16, 32], 'FUSE_METHOD': 'SUM',
            },
            'STAGE3': {
                'NUM_MODULES': 1, 'NUM_BRANCHES': 3, 'BLOCK': 'BASIC',
                'NUM_BLOCKS': [2, 2, 2], 'NUM_CHANNELS': [16, 32, 64], 'FUSE_METHOD': 'SUM',
            },
            'STAGE4': {
                'NUM_MODULES': 1, 'NUM_BRANCHES': 4, 'BLOCK': 'BASIC',
                'NUM_BLOCKS': [2, 2, 2, 2], 'NUM_CHANNELS': [16, 32, 64, 128], 'FUSE_METHOD': 'SUM',
            },
            'DECONV': {'NUM_DECONVS': 0, 'KERNEL_SIZE': [], 'NUM_BASIC_BLOCKS': 2},
        }
    },
}


def build_wasb_filtergraph(far_crop_px, sample_step=2, far_glare_rolloff=True):
    """Build single-pass FFmpeg `-filter_complex` emitting `512x576` RGB24 (View 1 stacked above View 2). Pure."""
    px, py, pw, ph = far_crop_px
    step_prefix = f'framestep={int(sample_step)},' if int(sample_step) > 1 else ''
    far_eq = ',eq=gamma=0.78:contrast=1.18:saturation=1.22' if far_glare_rolloff else ''
    return (
        f'[0:v]{step_prefix}split=2[v1][v2];'
        f'[v1]scale={WASB_W}:{WASB_H}:flags=area[s1];'
        f'[v2]crop={pw}:{ph}:{px}:{py},scale={WASB_W}:{WASB_H}:flags=area{far_eq}[s2];'
        f'[s1][s2]vstack=inputs=2[out]'
    )


def wasb_heatmap_to_candidates(prob_hm, design_box, strict_thr=0.45, loose_thr=0.18, max_cands=8):
    """Extract `(strict_cands, loose_cands)` from a `288x512` float32 probability heatmap (`[0, 1]`).

    Uses probability-weighted centroids on connected components, mapped into `1920x1080` design space.
    Scores are scaled `0..100` (`peak_prob * 100.0`) for direct compatibility with `ball_tracknet` Viterbi DP.
    Requires numpy (pure numpy connected-component BFS fallback when cv2 is absent).
    """
    import numpy as np

    hm = np.asarray(prob_hm, dtype=np.float32)
    h_hm, w_hm = hm.shape[:2]

    try:
        import cv2
        has_cv2 = True
    except Exception:
        has_cv2 = False

    def _extract(thr):
        mask = (hm >= float(thr)).astype(np.uint8)
        if not mask.any():
            return []
        cands = []
        if has_cv2:
            num, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for lb in range(1, num):
                area = int(stats[lb, cv2.CC_STAT_AREA])
                if area < 1 or area > 420:
                    continue
                x0 = int(stats[lb, cv2.CC_STAT_LEFT])
                y0 = int(stats[lb, cv2.CC_STAT_TOP])
                bw = int(stats[lb, cv2.CC_STAT_WIDTH])
                bh = int(stats[lb, cv2.CC_STAT_HEIGHT])
                sub_m = (labels[y0:y0 + bh, x0:x0 + bw] == lb)
                sub_p = hm[y0:y0 + bh, x0:x0 + bw] * sub_m
                wsum = float(sub_p.sum())
                if wsum <= 1e-6:
                    continue
                ys, xs = np.mgrid[y0:y0 + bh, x0:x0 + bw]
                cx = float((xs * sub_p).sum() / wsum) + 0.5
                cy = float((ys * sub_p).sum() / wsum) + 0.5
                pk = float(sub_p.max()) * 100.0
                xd, yd = ball_tracknet.crop_pt_to_design(cx, cy, design_box, hm_w=w_hm, hm_h=h_hm)
                cands.append((xd, yd, pk, float(area), 0.0))
        else:
            # Pure numpy BFS fallback for headless unit tests without cv2
            visited = np.zeros_like(mask, dtype=bool)
            ys_nz, xs_nz = np.nonzero(mask)
            for y_s, x_s in zip(ys_nz.tolist(), xs_nz.tolist()):
                if visited[y_s, x_s]:
                    continue
                stack = [(y_s, x_s)]
                visited[y_s, x_s] = True
                pts_c = []
                while stack:
                    cy_i, cx_i = stack.pop()
                    pts_c.append((cx_i, cy_i, float(hm[cy_i, cx_i])))
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            if dy == 0 and dx == 0:
                                continue
                            ny, nx = cy_i + dy, cx_i + dx
                            if 0 <= ny < h_hm and 0 <= nx < w_hm and mask[ny, nx] and not visited[ny, nx]:
                                visited[ny, nx] = True
                                stack.append((ny, nx))
                area = len(pts_c)
                if area < 1 or area > 420:
                    continue
                wsum = sum(p[2] for p in pts_c)
                cx = sum((p[0] + 0.5) * p[2] for p in pts_c) / max(wsum, 1e-6)
                cy = sum((p[1] + 0.5) * p[2] for p in pts_c) / max(wsum, 1e-6)
                pk = max(p[2] for p in pts_c) * 100.0
                xd, yd = ball_tracknet.crop_pt_to_design(cx, cy, design_box, hm_w=w_hm, hm_h=h_hm)
                cands.append((xd, yd, pk, float(area), 0.0))
        cands.sort(key=lambda c: -c[2])
        return cands[:int(max_cands)]

    return _extract(strict_thr), _extract(loose_thr)


def align_raw_candidates_by_time(target_t0, target_fps, target_n, src_raw_doc):
    """Map cached TrackNetV1 raw candidates `(v1_s, v2_s, v1_l, v2_l)` onto target `(t0, fps, n)` frame grid. Pure."""
    empty = [[] for _ in range(int(target_n))]
    if not isinstance(src_raw_doc, dict) or target_n <= 0:
        return empty, empty, empty, empty
    s_t0 = float(src_raw_doc.get('t0') or 0.0)
    s_fps = max(1.0, float(src_raw_doc.get('fps') or target_fps))
    v1s_in = src_raw_doc.get('v1_s') or []
    v2s_in = src_raw_doc.get('v2_s') or []
    v1l_in = src_raw_doc.get('v1_l') or []
    v2l_in = src_raw_doc.get('v2_l') or []
    n_src = max(len(v1s_in), len(v2s_in), len(v1l_in), len(v2l_in))
    if n_src == 0:
        return empty, empty, empty, empty
    max_dt = 0.65 / max(1.0, min(float(target_fps), s_fps))
    o1s, o2s, o1l, o2l = [], [], [], []
    for i in range(int(target_n)):
        ti = float(target_t0) + i / max(1.0, float(target_fps))
        fi_f = (ti - s_t0) * s_fps
        fi = int(round(fi_f))
        if 0 <= fi < n_src and abs((s_t0 + fi / s_fps) - ti) <= max_dt:
            o1s.append(v1s_in[fi] if fi < len(v1s_in) else [])
            o2s.append(v2s_in[fi] if fi < len(v2s_in) else [])
            o1l.append(v1l_in[fi] if fi < len(v1l_in) else [])
            o2l.append(v2l_in[fi] if fi < len(v2l_in) else [])
        else:
            o1s.append([])
            o2s.append([])
            o1l.append([])
            o2l.append([])
    return o1s, o2s, o1l, o2l


def build_wasb_hrnet():
    """Construct the 1.48M-parameter WASB HRNet PyTorch model (`(B, 9, 288, 512) -> (B, 3, 288, 512)`)."""
    import torch.nn as nn

    bn_mom = 0.1

    def _conv3x3(in_p, out_p, stride=1):
        return nn.Conv2d(in_p, out_p, kernel_size=3, stride=stride, padding=1, bias=False)

    class BasicBlock(nn.Module):
        expansion = 1

        def __init__(self, inplanes, planes, stride=1, downsample=None):
            super().__init__()
            self.conv1 = _conv3x3(inplanes, planes, stride)
            self.bn1 = nn.BatchNorm2d(planes, momentum=bn_mom)
            self.relu = nn.ReLU(inplace=True)
            self.conv2 = _conv3x3(planes, planes)
            self.bn2 = nn.BatchNorm2d(planes, momentum=bn_mom)
            self.downsample = downsample
            self.stride = stride

        def forward(self, x):
            res = x if self.downsample is None else self.downsample(x)
            out = self.relu(self.bn1(self.conv1(x)))
            out = self.bn2(self.conv2(out))
            return self.relu(out + res)

    class Bottleneck(nn.Module):
        expansion = 4

        def __init__(self, inplanes, planes, stride=1, downsample=None):
            super().__init__()
            self.conv1 = nn.Conv2d(inplanes, planes, 1, bias=False)
            self.bn1 = nn.BatchNorm2d(planes, momentum=bn_mom)
            self.conv2 = nn.Conv2d(planes, planes, 3, stride=stride, padding=1, bias=False)
            self.bn2 = nn.BatchNorm2d(planes, momentum=bn_mom)
            self.conv3 = nn.Conv2d(planes, planes * 4, 1, bias=False)
            self.bn3 = nn.BatchNorm2d(planes * 4, momentum=bn_mom)
            self.relu = nn.ReLU(inplace=True)
            self.downsample = downsample
            self.stride = stride

        def forward(self, x):
            res = x if self.downsample is None else self.downsample(x)
            out = self.relu(self.bn1(self.conv1(x)))
            out = self.relu(self.bn2(self.conv2(out)))
            out = self.bn3(self.conv3(out))
            return self.relu(out + res)

    class HighResolutionModule(nn.Module):
        def __init__(self, num_branches, block, num_blocks, num_inchannels, num_channels, fuse_method, multi_scale_output=True):
            super().__init__()
            self.num_inchannels = list(num_inchannels)
            self.num_branches = num_branches
            self.fuse_method = fuse_method
            self.multi_scale_output = multi_scale_output
            self.branches = nn.ModuleList([
                self._make_one_branch(i, block, num_blocks, num_channels) for i in range(num_branches)
            ])
            self.fuse_layers = self._make_fuse_layers()
            self.relu = nn.ReLU(True)

        def _make_one_branch(self, idx, block, num_blocks, num_channels, stride=1):
            ds = None
            if stride != 1 or self.num_inchannels[idx] != num_channels[idx] * block.expansion:
                ds = nn.Sequential(
                    nn.Conv2d(self.num_inchannels[idx], num_channels[idx] * block.expansion, 1, stride=stride, bias=False),
                    nn.BatchNorm2d(num_channels[idx] * block.expansion, momentum=bn_mom),
                )
            layers = [block(self.num_inchannels[idx], num_channels[idx], stride, ds)]
            self.num_inchannels[idx] = num_channels[idx] * block.expansion
            for _ in range(1, num_blocks[idx]):
                layers.append(block(self.num_inchannels[idx], num_channels[idx]))
            return nn.Sequential(*layers)

        def _make_fuse_layers(self):
            if self.num_branches == 1:
                return None
            fuse_layers = []
            for i in range(self.num_branches if self.multi_scale_output else 1):
                fl = []
                for j in range(self.num_branches):
                    if j > i:
                        fl.append(nn.Sequential(
                            nn.Conv2d(self.num_inchannels[j], self.num_inchannels[i], 1, 1, 0, bias=False),
                            nn.BatchNorm2d(self.num_inchannels[i]),
                            nn.Upsample(scale_factor=2 ** (j - i), mode='nearest'),
                        ))
                    elif j == i:
                        fl.append(None)
                    else:
                        c3s = []
                        for k in range(i - j):
                            if k == i - j - 1:
                                c3s.append(nn.Sequential(
                                    nn.Conv2d(self.num_inchannels[j], self.num_inchannels[i], 3, 2, 1, bias=False),
                                    nn.BatchNorm2d(self.num_inchannels[i]),
                                ))
                            else:
                                c3s.append(nn.Sequential(
                                    nn.Conv2d(self.num_inchannels[j], self.num_inchannels[j], 3, 2, 1, bias=False),
                                    nn.BatchNorm2d(self.num_inchannels[j]),
                                    nn.ReLU(True),
                                ))
                        fl.append(nn.Sequential(*c3s))
                fuse_layers.append(nn.ModuleList(fl))
            return nn.ModuleList(fuse_layers)

        def get_num_inchannels(self):
            return self.num_inchannels

        def forward(self, x):
            if self.num_branches == 1:
                return [self.branches[0](x[0])]
            for i in range(self.num_branches):
                x[i] = self.branches[i](x[i])
            x_fuse = []
            for i in range(len(self.fuse_layers)):
                y = x[0] if i == 0 else self.fuse_layers[i][0](x[0])
                for j in range(1, self.num_branches):
                    y = y + (x[j] if i == j else self.fuse_layers[i][j](x[j]))
                x_fuse.append(self.relu(y))
            return x_fuse

    blocks_map = {'BASIC': BasicBlock, 'BOTTLENECK': Bottleneck}

    class HRNet(nn.Module):
        def __init__(self, cfg):
            super().__init__()
            ex = cfg['MODEL']['EXTRA']
            self._frames_in = cfg['frames_in']
            self._frames_out = cfg['frames_out']
            self._out_scales = cfg['out_scales']
            st_in = ex['STEM']['INPLANES']
            st_s = ex['STEM']['STRIDES']
            self.conv1 = nn.Conv2d(3 * self._frames_in, st_in, 3, stride=st_s[0], padding=1, bias=False)
            self.bn1 = nn.BatchNorm2d(st_in, momentum=bn_mom)
            self.conv2 = nn.Conv2d(st_in, st_in, 3, stride=st_s[1], padding=1, bias=False)
            self.bn2 = nn.BatchNorm2d(st_in, momentum=bn_mom)
            self.relu = nn.ReLU(inplace=True)

            s1 = ex['STAGE1']
            b1 = blocks_map[s1['BLOCK']]
            self.layer1 = self._make_layer(b1, st_in, s1['NUM_CHANNELS'][0], s1['NUM_BLOCKS'][0])
            s1_out = b1.expansion * s1['NUM_CHANNELS'][0]

            self.stage2_cfg = ex['STAGE2']
            b2 = blocks_map[self.stage2_cfg['BLOCK']]
            nc2 = [c * b2.expansion for c in self.stage2_cfg['NUM_CHANNELS']]
            self.transition1 = self._make_transition([s1_out], nc2)
            self.stage2, pre_ch = self._make_stage(self.stage2_cfg, nc2)

            self.stage3_cfg = ex['STAGE3']
            b3 = blocks_map[self.stage3_cfg['BLOCK']]
            nc3 = [c * b3.expansion for c in self.stage3_cfg['NUM_CHANNELS']]
            self.transition2 = self._make_transition(pre_ch, nc3)
            self.stage3, pre_ch = self._make_stage(self.stage3_cfg, nc3)

            self.stage4_cfg = ex['STAGE4']
            b4 = blocks_map[self.stage4_cfg['BLOCK']]
            nc4 = [c * b4.expansion for c in self.stage4_cfg['NUM_CHANNELS']]
            self.transition3 = self._make_transition(pre_ch, nc4)
            self.stage4, pre_ch = self._make_stage(self.stage4_cfg, nc4, multi_scale_output=True)

            self.final_layers = nn.ModuleList([
                nn.Conv2d(pre_ch[s], self._frames_out, kernel_size=ex['FINAL_CONV_KERNEL'])
                for s in self._out_scales
            ])

        def _make_layer(self, block, inplanes, planes, blocks, stride=1):
            ds = None
            if stride != 1 or inplanes != planes * block.expansion:
                ds = nn.Sequential(
                    nn.Conv2d(inplanes, planes * block.expansion, 1, stride=stride, bias=False),
                    nn.BatchNorm2d(planes * block.expansion, momentum=bn_mom),
                )
            layers = [block(inplanes, planes, stride, ds)]
            inplanes = planes * block.expansion
            for _ in range(1, blocks):
                layers.append(block(inplanes, planes))
            return nn.Sequential(*layers)

        def _make_transition(self, pre_ch, cur_ch):
            tls = []
            for i in range(len(cur_ch)):
                if i < len(pre_ch):
                    if cur_ch[i] != pre_ch[i]:
                        tls.append(nn.Sequential(
                            nn.Conv2d(pre_ch[i], cur_ch[i], 3, 1, 1, bias=False),
                            nn.BatchNorm2d(cur_ch[i], momentum=bn_mom),
                            nn.ReLU(inplace=True),
                        ))
                    else:
                        tls.append(None)
                else:
                    c3s = []
                    for j in range(i + 1 - len(pre_ch)):
                        inc = pre_ch[-1]
                        outc = cur_ch[i] if j == i - len(pre_ch) else inc
                        c3s.append(nn.Sequential(
                            nn.Conv2d(inc, outc, 3, 2, 1, bias=False),
                            nn.BatchNorm2d(outc, momentum=bn_mom),
                            nn.ReLU(inplace=True),
                        ))
                    tls.append(nn.Sequential(*c3s))
            return nn.ModuleList(tls)

        def _make_stage(self, cfg_s, in_ch, multi_scale_output=True):
            blk = blocks_map[cfg_s['BLOCK']]
            mods = []
            for i in range(cfg_s['NUM_MODULES']):
                ms = bool(multi_scale_output or i < cfg_s['NUM_MODULES'] - 1)
                mods.append(HighResolutionModule(
                    cfg_s['NUM_BRANCHES'], blk, cfg_s['NUM_BLOCKS'],
                    in_ch, cfg_s['NUM_CHANNELS'], cfg_s['FUSE_METHOD'], ms,
                ))
                in_ch = mods[-1].get_num_inchannels()
            return nn.Sequential(*mods), in_ch

        def forward(self, x):
            x = self.relu(self.bn1(self.conv1(x)))
            x = self.relu(self.bn2(self.conv2(x)))
            x = self.layer1(x)
            xl = [self.transition1[i](x) if self.transition1[i] is not None else x for i in range(self.stage2_cfg['NUM_BRANCHES'])]
            yl = self.stage2(xl)
            xl = [self.transition2[i](yl[-1]) if self.transition2[i] is not None else yl[i] for i in range(self.stage3_cfg['NUM_BRANCHES'])]
            yl = self.stage3(xl)
            xl = [self.transition3[i](yl[-1]) if self.transition3[i] is not None else yl[i] for i in range(self.stage4_cfg['NUM_BRANCHES'])]
            yl = self.stage4(xl)
            return self.final_layers[0](yl[0])

    return HRNet(WASB_CFG)


def ensure_wasb_weights(weights_path=DEFAULT_WEIGHTS, allow_download=False):
    """Ensure MIT-licensed WASB tennis weights exist locally and match pinned `WASB_SHA256` (opt-in download only)."""
    wp = os.path.expanduser(str(weights_path))
    if os.path.isfile(wp) and os.path.getsize(wp) > 1_000_000:
        if not ball_tracknet.verify_sha256(wp, WASB_SHA256):
            raise RuntimeError(f'WASB weights SHA-256 mismatch at {wp} (expected {WASB_SHA256})')
        return wp
    if not allow_download:
        raise FileNotFoundError(
            f'WASB tennis weights not found at {wp}. '
            f'Download MIT weights from nttcom/WASB-SBDT (Google Drive id {WASB_GDRIVE_ID}) '
            f'or rerun with --download-weights.'
        )
    os.makedirs(os.path.dirname(os.path.abspath(wp)), exist_ok=True)
    tmp = wp + '.tmp'
    last_err = None
    for url in WASB_DOWNLOAD_URLS:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, 'wb') as out:
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
            if os.path.getsize(tmp) > 1_000_000:
                if not ball_tracknet.verify_sha256(tmp, WASB_SHA256):
                    raise RuntimeError(f'Downloaded WASB file failed SHA-256 check (expected {WASB_SHA256})')
                os.replace(tmp, wp)
                print(f'ball_wasb: verified weights at {wp} ({os.path.getsize(wp):,} bytes, sha256={WASB_SHA256})', flush=True)
                return wp
        except Exception as exc:
            last_err = exc
    if os.path.exists(tmp):
        os.remove(tmp)
    raise RuntimeError(f'Failed to download WASB tennis weights ({last_err})')


def load_wasb_model(weights_path, device):
    """Load WASB HRNet checkpoint safely (`weights_only=True` with numpy scalar allowlist for PyTorch 1.x `.pth.tar`)."""
    import numpy as np
    import torch

    model = build_wasb_hrnet()
    safe_types = []
    for mod_name in ('numpy._core.multiarray', 'numpy.core.multiarray'):
        try:
            m = __import__(mod_name, fromlist=['scalar'])
            if hasattr(m, 'scalar'):
                safe_types.append(m.scalar)
        except Exception:
            pass
    for attr in ('dtype', 'ndarray'):
        if hasattr(np, attr):
            safe_types.append(getattr(np, attr))
    for d_attr in ('Float64DType', 'Float32DType', 'Int64DType'):
        dt_mod = getattr(np, 'dtypes', None)
        if dt_mod is not None and hasattr(dt_mod, d_attr):
            safe_types.append(getattr(dt_mod, d_attr))

    ctx = (
        torch.serialization.safe_globals(safe_types)
        if hasattr(torch.serialization, 'safe_globals') and safe_types
        else contextlib.nullcontext()
    )
    with ctx:
        ckpt = torch.load(weights_path, map_location='cpu', weights_only=True)
    if isinstance(ckpt, dict):
        sd = ckpt.get('model_state_dict') or ckpt.get('state_dict') or ckpt
    else:
        sd = ckpt
    # Strip optional DataParallel `module.` prefix
    clean_sd = {
        (k[7:] if k.startswith('module.') else k): v
        for k, v in sd.items()
    }
    model.load_state_dict(clean_sd, strict=True)
    model.to(device).eval()
    return model


def _run_wasb_2view_stream(
    video_path,
    t0,
    dur,
    src_w,
    src_h,
    src_fps,
    far_crop,
    model,
    device,
    batch_size=16,
    use_fp16=True,
    strict_thr=0.45,
    loose_thr=0.18,
):
    """Stream 2-view native-4K 30 fps RGB frames through WASB HRNet with 1-step sliding-window 3-frame MIMO averaging."""
    import numpy as np
    import torch

    sample_step = 1 if float(src_fps) <= 35.0 else 2
    eff_fps = float(src_fps) / float(sample_step)

    fg = build_wasb_filtergraph(far_crop['px'], sample_step=sample_step, far_glare_rolloff=True)
    cmd = [
        'ffmpeg', '-v', 'error', '-nostdin',
        '-ss', f'{max(0.0, float(t0)):.3f}',
        '-t', f'{float(dur):.3f}',
        '-i', str(video_path),
        '-filter_complex', fg,
        '-map', '[out]',
        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-',
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = WASB_W * (WASB_H * 2) * 3
    v1_frames = []
    v2_frames = []
    try:
        while True:
            raw = proc.stdout.read(frame_bytes)
            if len(raw) < frame_bytes:
                break
            im = np.frombuffer(raw, np.uint8).reshape(WASB_H * 2, WASB_W, 3)
            v1_frames.append(im[:WASB_H].copy())
            v2_frames.append(im[WASB_H:].copy())
    finally:
        proc.stdout.close()
        proc.wait()

    n = len(v1_frames)
    if n < 3:
        return None, eff_fps, {'n_frames': n, 'v1_hits': 0, 'v2_hits': 0}

    mean_arr = np.array(IMAGENET_MEAN, dtype=np.float32).reshape(3, 1, 1)
    std_arr = np.array(IMAGENET_STD, dtype=np.float32).reshape(3, 1, 1)
    autocast_ok = bool(use_fp16 and device.type in ('mps', 'cuda'))

    def _infer_view_sliding(frames_list, design_box):
        strict_out = [[] for _ in range(n)]
        loose_out = [[] for _ in range(n)]
        hits_s = 0
        hits_l = 0
        max_p = 0.0

        # Streaming 3-slot accumulator so peak heatmap RAM is < 2 MB!
        acc_sum = {}
        acc_cnt = {}

        def _finalize(f_idx):
            nonlocal hits_s, hits_l, max_p
            if f_idx not in acc_sum:
                return
            hm_avg = acc_sum.pop(f_idx) / float(max(1, acc_cnt.pop(f_idx)))
            mp = float(hm_avg.max())
            if mp > max_p:
                max_p = mp
            sc, lc = wasb_heatmap_to_candidates(hm_avg, design_box, strict_thr=strict_thr, loose_thr=loose_thr)
            if sc:
                hits_s += 1
            if lc:
                hits_l += 1
            strict_out[f_idx] = sc
            loose_out[f_idx] = lc

        n_win = n - 2
        bs = max(1, int(batch_size))
        with torch.inference_mode():
            for start in range(0, n_win, bs):
                end = min(n_win, start + bs)
                b_len = end - start
                arr = np.empty((b_len, 9, WASB_H, WASB_W), dtype=np.float32)
                for j, wi in enumerate(range(start, end)):
                    for slot in range(3):
                        fr = frames_list[wi + slot].transpose(2, 0, 1).astype(np.float32) * (1.0 / 255.0)
                        arr[j, slot * 3:(slot + 1) * 3] = (fr - mean_arr) / std_arr
                inp = torch.from_numpy(arr).to(device)
                ctx = (
                    torch.autocast(device_type=device.type, dtype=torch.float16)
                    if autocast_ok
                    else contextlib.nullcontext()
                )
                with ctx:
                    logits = model(inp)
                probs = torch.sigmoid(logits.float()).detach().cpu().numpy()
                del inp, logits
                for j, wi in enumerate(range(start, end)):
                    for slot in range(3):
                        fi = wi + slot
                        if fi not in acc_sum:
                            acc_sum[fi] = probs[j, slot].copy()
                            acc_cnt[fi] = 1
                        else:
                            acc_sum[fi] += probs[j, slot]
                            acc_cnt[fi] += 1
                    # Frame `wi` will never appear in any window `> wi`, so finalize it immediately!
                    _finalize(wi)
                del probs
        # Finalize the last 2 tail frames
        for fi in sorted(list(acc_sum.keys())):
            _finalize(fi)
        if device.type == 'mps':
            torch.mps.empty_cache()
        elif device.type == 'cuda':
            torch.cuda.empty_cache()
        return strict_out, loose_out, hits_s, hits_l, max_p

    v1_s, v1_l, h1s, h1l, p1m = _infer_view_sliding(v1_frames, (0.0, 0.0, W_DESIGN, H_DESIGN))
    v1_frames = []
    v2_s, v2_l, h2s, h2l, p2m = _infer_view_sliding(v2_frames, far_crop['design'])
    v2_frames = []
    gc.collect()
    return (v1_s, v1_l, v2_s, v2_l), eff_fps, {
        'n_frames': n, 'v1_hits': h1s, 'v2_hits': h2s, 'v1_loose': h1l, 'v2_loose': h2l,
        'p_max': round(max(p1m, p2m), 4), 'fp16': autocast_ok,
    }


def filter_tracknet_blobs(cands_per_frame, max_area=165.0, near_max_area=300.0, near_y=575.0):
    """Strip oversized TrackNetV1 clutter blobs while respecting camera perspective.

    Far/mid-court balls (`y < near_y`) are capped at `max_area` (165 px, blocking 172-846 px clutter/glare
    blobs in AH114/AH116), while true near-court balls (`y >= near_y`, 3-5x closer to camera) allow up to
    `near_max_area` (300 px, preserving near-court serve-launch balls like c0 while keeping AH120's clean
    99.6% / 1f c0 pan and 2.42 px reprojection). Pure."""
    out = []
    lim_far = float(max_area)
    lim_near = max(lim_far, float(near_max_area))
    y_cut = float(near_y)
    for fr in (cands_per_frame or []):
        kept = []
        for c in (fr or []):
            y_v = float(c[1]) if len(c) > 1 else 0.0
            area = float(c[3]) if len(c) > 3 else 0.0
            lim = lim_near if y_v >= y_cut else lim_far
            if area <= lim:
                kept.append(c)
        out.append(kept)
    return out


def _merge_strict_with_loose(orig_s, orig_l, s_cut, merge_px=12.0):
    """Preserve all original strict peaks `>= s_cut` and union any extra loose peaks `>= s_cut` (fixes AH114 subset bug). Pure."""
    n = max(len(orig_s or []), len(orig_l or []))
    out = []
    for i in range(n):
        fs = [c for c in ((orig_s[i] if i < len(orig_s or []) else []) or []) if float(c[2]) >= s_cut]
        fl = [c for c in ((orig_l[i] if i < len(orig_l or []) else []) or []) if float(c[2]) >= s_cut]
        merged = list(fs)
        for cl in fl:
            if not any(math.hypot(float(cl[0]) - float(cs[0]), float(cl[1]) - float(cs[1])) <= merge_px for cs in merged):
                merged.append(cl)
        out.append(merged)
    return out


def filter_flights_by_wasb_support(
    flights,
    w1_s,
    w2_s,
    w1_l,
    w2_l,
    match_px=28.0,
    min_unconfirmed_len=12,
    fps=30.0,
):
    """Drop short TrackNetV1-only false flights (`wasb_sup == 0` and `len < min_unconfirmed_len`) and stationary
    upper-glass jitter while preserving every WASB-confirmed rally (including TN-strict + WASB-loose hits like
    AH114 c5 180.55), long unbroken rallies, and TN-only flights that cleanly bridge two WASB-supported flights
    in time (`<= 1.2 s`) and space (`<= 320 px`) (AH115 c2 continuity fix). Pure."""
    if not flights:
        return []
    n_f = max(len(w1_s or []), len(w2_s or []), len(w1_l or []), len(w2_l or []))
    if n_f == 0:
        return list(flights)
    wasb_pts = [[] for _ in range(n_f)]
    for lst in (w1_s, w2_s, w1_l, w2_l):
        if not lst:
            continue
        for fi, fr in enumerate(lst):
            if fi < n_f and fr:
                for c in fr:
                    if len(c) >= 2:
                        wasb_pts[fi].append((float(c[0]), float(c[1])))

    r_px = float(match_px)
    fps_f = max(1.0, float(fps))
    kept = []
    dropped = []
    for fl in flights:
        pts = fl.get('pts') or []
        if not pts:
            continue
        xs = [float(p[1]) for p in pts]
        ys = [float(p[2]) for p in pts]
        x_span = max(xs) - min(xs)
        y_mean = sum(ys) / float(len(ys))
        # Reject stationary vertical jitter on upper glass/fence (AH113 c2 91.29: x 268->269, y 177->165)
        if x_span < 12.0 and y_mean < 240.0 and len(pts) < 10:
            continue
        matched_wasb_frames = set()
        for pt in pts:
            fk = int(pt[0])
            u, v = float(pt[1]), float(pt[2])
            for df in (0, -1, 1):
                fi = fk + df
                if 0 <= fi < n_f and wasb_pts[fi]:
                    if any(math.hypot(u - wx, v - wy) <= r_px for wx, wy in wasb_pts[fi]):
                        matched_wasb_frames.add(fi)
                        break
        n_sup = len(matched_wasb_frames)
        fl_c = dict(fl)
        fl_c['wasb_sup'] = int(n_sup)
        if n_sup >= 2 or (n_sup >= 1 and len(pts) >= 6) or len(pts) >= int(min_unconfirmed_len):
            kept.append(fl_c)
        else:
            dropped.append(fl_c)

    # Pass 2 (AH115 bridging-flight rescue): keep a smooth moving TN-only flight (len >= 5, travel >= 55 px)
    # when it sits cleanly between two WASB-supported flights in time (<= 1.2 s) and space (<= 320 px).
    if dropped and len(kept) >= 2:
        kept_sorted = sorted(kept, key=lambda f: int((f.get('pts') or [[0]])[0][0]))
        rescued = []
        for dfl in dropped:
            pts = dfl.get('pts') or []
            if len(pts) < 5:
                continue
            xs = [float(p[1]) for p in pts]
            ys = [float(p[2]) for p in pts]
            trv = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
            if trv < 55.0:
                continue
            max_step = max(
                (math.hypot(float(pts[k + 1][1]) - float(pts[k][1]), float(pts[k + 1][2]) - float(pts[k][2])) / max(1, int(pts[k + 1][0]) - int(pts[k][0]))
                 for k in range(len(pts) - 1)),
                default=0.0,
            )
            if max_step > 220.0:
                continue
            f0_d, f1_d = int(pts[0][0]), int(pts[-1][0])
            p0_d = (float(pts[0][1]), float(pts[0][2]))
            p1_d = (float(pts[-1][1]), float(pts[-1][2]))
            prev_k = None
            nxt_k = None
            for kf in kept_sorted:
                kpts = kf.get('pts') or []
                if not kpts:
                    continue
                if int(kpts[-1][0]) <= f0_d:
                    prev_k = kf
                elif int(kpts[0][0]) >= f1_d and nxt_k is None:
                    nxt_k = kf
                    break
            if prev_k is None or nxt_k is None:
                continue
            if int(prev_k.get('wasb_sup') or 0) < 1 or int(nxt_k.get('wasb_sup') or 0) < 1:
                continue
            pk_end = prev_k['pts'][-1]
            nk_beg = nxt_k['pts'][0]
            dt_prev = (f0_d - int(pk_end[0])) / fps_f
            dt_next = (int(nk_beg[0]) - f1_d) / fps_f
            d_prev = math.hypot(p0_d[0] - float(pk_end[1]), p0_d[1] - float(pk_end[2]))
            d_next = math.hypot(p1_d[0] - float(nk_beg[1]), p1_d[1] - float(nk_beg[2]))
            if dt_prev <= 1.20 and dt_next <= 1.20 and d_prev <= 320.0 and d_next <= 320.0:
                dfl['wasb_bridge'] = True
                rescued.append(dfl)
        if rescued:
            kept.extend(rescued)
            kept.sort(key=lambda f: int((f.get('pts') or [[0]])[0][0]))
    return kept


def track_clip_wasb(
    work_dir,
    clip_id,
    t0,
    t1,
    model,
    device,
    court=None,
    track_json=None,
    out_npz=None,
    batch_size=16,
    use_fp16=True,
    fuse_tracknet_raw_dir=None,
    relink_only=False,
    strict_thr=0.45,
    loose_thr=0.18,
):
    """Run 2-view native-4K 30 fps WASB-HRNet (+ optional TrackNetV1 raw ensemble) and save `match/ball4k/<cid>.npz`."""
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
    raw_cache_path = os.path.join(os.path.dirname(out_npz), f'{clip_id}_wasb_raw.json')
    std_raw_path = os.path.join(os.path.dirname(out_npz), f'{clip_id}_raw.json')

    loaded_raw = False
    if relink_only and os.path.isfile(raw_cache_path):
        doc_r = json.load(open(raw_cache_path))
        t0 = float(doc_r['t0'])
        eff_fps = float(doc_r['fps'])
        dur = float(doc_r.get('dur') or max(0.5, float(t1) - float(t0)))
        s_cut = float(strict_thr) * 100.0
        l_cut = float(loose_thr) * 100.0
        raw_v1_s = doc_r.get('v1_s') or []
        raw_v2_s = doc_r.get('v2_s') or []
        w1_l = [[c for c in fr if float(c[2]) >= l_cut] for fr in (doc_r.get('v1_l') or [])]
        w2_l = [[c for c in fr if float(c[2]) >= l_cut] for fr in (doc_r.get('v2_l') or [])]
        # Preserve all cached strict peaks >= s_cut AND union promoted loose peaks >= s_cut (AH114 fix!)
        w1_s = _merge_strict_with_loose(raw_v1_s, w1_l, s_cut)
        w2_s = _merge_strict_with_loose(raw_v2_s, w2_l, s_cut)
        stats = doc_r.get('stats') or {}
        src_w, src_h = int(doc_r.get('src_w', 3840)), int(doc_r.get('src_h', 2160))
        hires_flag, far_mag = bool(doc_r.get('hires', True)), float(doc_r.get('far_mag', 1.94))
        loaded_raw = True
    else:
        src = ball_4k.resolve_hires_source(work_dir, t0, t1)
        src_w, src_h, src_fps = ball_4k._probe_video(src['file'])
        hires_flag = bool(src['hires'])
        rel_req = max(0.0, float(t0) - float(src['shift']))
        rel_snap = math.ceil(rel_req * float(src_fps) - 1e-6) / max(1.0, float(src_fps))
        t0 = round(float(src['shift']) + rel_snap, 6)
        dur = max(0.5, float(t1) - float(t0))
        far_crop = ball_tracknet.compute_far_crop_box(court, src_w, src_h)
        far_mag = far_crop['mag']
        views_out, eff_fps, stats = _run_wasb_2view_stream(
            src['file'], rel_snap, dur, src_w, src_h, src_fps, far_crop, model, device,
            batch_size=batch_size, use_fp16=use_fp16, strict_thr=strict_thr, loose_thr=loose_thr,
        )
        if not views_out:
            raise RuntimeError(f'ball_wasb: zero frames decoded for {clip_id}')
        w1_s, w1_l, w2_s, w2_l = views_out
        raw_payload = {
            'backend': 'wasb_hrnet_2view',
            't0': float(t0), 'fps': float(eff_fps), 'dur': float(dur),
            'src_w': int(src_w), 'src_h': int(src_h), 'hires': hires_flag, 'far_mag': far_mag,
            'stats': stats,
            'v1_s': ball_tracknet._round_cands_for_cache(w1_s),
            'v1_l': ball_tracknet._round_cands_for_cache(w1_l),
            'v2_s': ball_tracknet._round_cands_for_cache(w2_s),
            'v2_l': ball_tracknet._round_cands_for_cache(w2_l),
        }
        tmp_r = raw_cache_path + '.tmp'
        with open(tmp_r, 'w', encoding='utf-8') as fh:
            json.dump(raw_payload, fh)
        os.replace(tmp_r, raw_cache_path)

    n_frames = len(w1_s)
    tn_fused_used = False
    t1_s = [[] for _ in range(n_frames)]
    t2_s = [[] for _ in range(n_frames)]
    t1_l = [[] for _ in range(n_frames)]
    t2_l = [[] for _ in range(n_frames)]
    if fuse_tracknet_raw_dir:
        tn_raw_p = os.path.join(os.path.abspath(fuse_tracknet_raw_dir), f'{clip_id}_raw.json')
        if os.path.isfile(tn_raw_p):
            try:
                tn_doc = json.load(open(tn_raw_p))
                t1_s, t2_s, t1_l, t2_l = align_raw_candidates_by_time(t0, eff_fps, n_frames, tn_doc)
                t1_s = filter_tracknet_blobs(t1_s, max_area=165.0)
                t2_s = filter_tracknet_blobs(t2_s, max_area=165.0)
                t1_l = filter_tracknet_blobs(t1_l, max_area=165.0)
                t2_l = filter_tracknet_blobs(t2_l, max_area=165.0)
                tn_fused_used = True
            except Exception as exc:
                print(f'ball_wasb {clip_id}: tracknet raw fuse skipped ({exc})', flush=True)

    # Fuse WASB (v1, v2) + TrackNetV1 (v1, v2) BEFORE single-ball Viterbi DP!
    # Put WASB views last so highest-precision HRNet coordinates win when both architectures agree.
    if tn_fused_used:
        strict_fused = [
            ball_tracknet.fuse_multi_view_candidates([t1_s[i], t2_s[i], w1_s[i], w2_s[i]], court=court)
            for i in range(n_frames)
        ]
        loose_fused = [
            ball_tracknet.fuse_multi_view_candidates([t1_l[i], t2_l[i], w1_l[i], w2_l[i]], court=court)
            for i in range(n_frames)
        ]
        # Also write unified standard `<cid>_raw.json` (v1/v2=WASB, v3/v4=TrackNetV1) for ball_3d Pass-2A!
        std_payload = {
            'backend': 'wasb_tracknet_ensemble',
            't0': float(t0), 'fps': float(eff_fps), 'dur': float(dur), 'num_views': 4,
            'src_w': int(src_w), 'src_h': int(src_h), 'hires': hires_flag, 'far_mag': far_mag,
            'v1_s': ball_tracknet._round_cands_for_cache(w1_s),
            'v1_l': ball_tracknet._round_cands_for_cache(w1_l),
            'v2_s': ball_tracknet._round_cands_for_cache(w2_s),
            'v2_l': ball_tracknet._round_cands_for_cache(w2_l),
            'v3_s': ball_tracknet._round_cands_for_cache(t1_s),
            'v3_l': ball_tracknet._round_cands_for_cache(t1_l),
            'v4_s': ball_tracknet._round_cands_for_cache(t2_s),
            'v4_l': ball_tracknet._round_cands_for_cache(t2_l),
        }
    else:
        strict_fused = [
            ball_tracknet.fuse_view_candidates(w1_s[i], w2_s[i], court=court)
            for i in range(n_frames)
        ]
        loose_fused = [
            ball_tracknet.fuse_view_candidates(w1_l[i], w2_l[i], court=court)
            for i in range(n_frames)
        ]
        std_payload = {
            'backend': 'wasb_hrnet_2view',
            't0': float(t0), 'fps': float(eff_fps), 'dur': float(dur), 'num_views': 2,
            'src_w': int(src_w), 'src_h': int(src_h), 'hires': hires_flag, 'far_mag': far_mag,
            'v1_s': ball_tracknet._round_cands_for_cache(w1_s),
            'v1_l': ball_tracknet._round_cands_for_cache(w1_l),
            'v2_s': ball_tracknet._round_cands_for_cache(w2_s),
            'v2_l': ball_tracknet._round_cands_for_cache(w2_l),
        }
    tmp_std = std_raw_path + '.tmp'
    with open(tmp_std, 'w', encoding='utf-8') as sfh:
        json.dump(std_payload, sfh)
    os.replace(tmp_std, std_raw_path)

    raw_fused_hits = sum(1 for fr in strict_fused if fr)
    strict_clean = ball_tracknet.suppress_stationary_runs(strict_fused, radius_px=4.5, min_hits=5, window_frames=7)
    loose_clean = ball_tracknet.suppress_stationary_runs(loose_fused, radius_px=4.5, min_hits=5, window_frames=7)
    strict_clean, _ = ball_clean.suppress_static_clusters(strict_clean, radius_px=6.0, min_frames=12, min_span_frames=24)
    loose_clean, _ = ball_clean.suppress_static_clusters(loose_clean, radius_px=6.0, min_frames=12, min_span_frames=24)
    raw_union_hits = sum(1 for fr in strict_clean if fr)

    trf = track_json or os.path.join(match_dir, 'tracks', f'{clip_id}.json')
    frames_tr, tr_fps = None, 30.0
    if os.path.isfile(trf):
        tr = json.load(open(trf))
        tr_t0 = float(tr.get('t0') or 0.0)
        tr_fps = float(tr.get('fps') or (30000.0 / 1001.0))
        nf_tr = int(math.ceil(dur * tr_fps)) + 2
        off = int(round((float(t0) - tr_t0) * tr_fps))
        frames_tr = [track_at(tr, q + off) for q in range(nf_tr)]
        frames_tr = ball_tracknet.bridge_stationary_far_boxes(frames_tr, max_gap_frames=60, max_move_px=95.0, far_y_max=575.0)
        strict_clean = ball_tracknet.tag_body_candidates(strict_clean, frames_tr, float(t0), eff_fps, tr_fps=tr_fps)
        loose_clean = ball_tracknet.tag_body_candidates(loose_clean, frames_tr, float(t0), eff_fps, tr_fps=tr_fps)

    dp_diag = {}
    flights = ball_tracknet.link_neural_flights(
        strict_clean, loose_clean, fps=eff_fps,
        min_len=4, max_gap=6, max_interp_gap=2,
        max_step_1080=175.0, min_travel=65.0,
        diag_out=dp_diag,
    )
    before_n = len(flights)
    if frames_tr is not None:
        flights = ball_4k.filter_flights_against_boxes(
            flights, frames_tr, float(t0), float(t0), fps=tr_fps, bfps=eff_fps,
            min_open_air_pts=4, min_open_air_travel=120.0,
        )
    if tn_fused_used:
        flights = filter_flights_by_wasb_support(flights, w1_s, w2_s, w1_l, w2_l, match_px=28.0, min_unconfirmed_len=12, fps=eff_fps)

    path = np.full((n_frames, 3), np.nan, np.float32)
    for fl in sorted(flights, key=lambda f: f.get('own', 0)):
        for pt in fl.get('pts') or []:
            fk = int(pt[0])
            if 0 <= fk < n_frames:
                path[fk] = [float(pt[1]), float(pt[2]), float(pt[3])]

    src_tag = 'wasb_4k_2view_ensemble' if tn_fused_used else 'wasb_4k_2view_hrnet'
    tmp_npz = out_npz + '.tmp.npz'
    np.savez_compressed(
        tmp_npz, t0=float(t0), fps=float(eff_fps), path=path,
        flights=json.dumps(flights), source=src_tag,
    )
    os.replace(tmp_npz, out_npz)
    cov = float(np.isfinite(path[:, 0]).mean()) if n_frames > 0 else 0.0
    dt_s = round(time.time() - t_start, 1)
    print(
        f"ball_wasb {clip_id} ({src_w}x{src_h}->{eff_fps:.2f}fps, {src_tag}, far_mag={far_mag}x, "
        f"{'relink' if loaded_raw else device}, {dt_s}s): "
        f"raw_fused={raw_fused_hits} -> after_stat={raw_union_hits}/{n_frames}f ({raw_union_hits/max(1,n_frames):.1%}) -> "
        f"dp_raw={dp_diag.get('dp_raw_frames', 0)} -> kept_raw={dp_diag.get('kept_raw_frames', 0)} -> "
        f"flights={len(flights)}/{before_n} cov={cov:.1%}",
        flush=True,
    )
    return {
        'clip_id': clip_id, 'file': out_npz, 'backend': src_tag,
        'flights': len(flights), 'coverage': round(cov, 4), 'elapsed_s': dt_s, 'stats': stats,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Run WASB-HRNet 2-view native-4K 30 fps ball tracking (+ optional TrackNetV1 ensemble).')
    ap.add_argument('--work', required=True, help='Work directory containing match/points.json and court.json')
    ap.add_argument('--weights', default=DEFAULT_WEIGHTS, help='Path to WASB tennis checkpoint (.pth.tar)')
    ap.add_argument('--download-weights', action='store_true', help='Download MIT-licensed WASB tennis weights if missing')
    ap.add_argument('--clips', default='', help='Optional comma-separated clip ids (default: all)')
    ap.add_argument('--batch-size', type=int, default=16, help='Batch size (default 16; <1.5 GB RAM on MPS)')
    ap.add_argument('--fp32', action='store_true', help='Disable FP16 autocast')
    ap.add_argument('--strict-thr', type=float, default=0.45, help='Strict heatmap probability threshold (default 0.45)')
    ap.add_argument('--loose-thr', type=float, default=0.18, help='Loose heatmap probability threshold (default 0.18)')
    ap.add_argument('--fuse-tracknet-raw', default='', help='Optional dir with cached TrackNetV1 <cid>_raw.json for ensemble fusion')
    ap.add_argument('--relink-only', action='store_true', help='Skip GPU inference and relink from cached *_wasb_raw.json')
    ap.add_argument('--force', action='store_true', help='Overwrite existing ball4k/<cid>.npz')
    args = ap.parse_args(argv)

    work_dir = os.path.abspath(args.work)
    match_dir = os.path.join(work_dir, 'match')
    pts_doc = json.load(open(os.path.join(match_dir, 'points.json')))
    court = {}
    for cp in (os.path.join(match_dir, 'court.json'), os.path.join(work_dir, 'court.json')):
        if os.path.isfile(cp):
            court = court_file.load_court(cp)
            break

    only = {c.strip() for c in args.clips.split(',') if c.strip()} if args.clips else None
    model, device = None, 'relink'
    if not args.relink_only:
        wp = ensure_wasb_weights(args.weights, allow_download=bool(args.download_weights))
        device = ball_tracknet._select_device()
        model = load_wasb_model(wp, device)

    results = {}
    for pt in (pts_doc.get('points') or []):
        if not isinstance(pt, dict) or 'id' not in pt:
            continue
        cid = str(pt['id'])
        if only is not None and cid not in only:
            continue
        out_npz = os.path.join(match_dir, 'ball4k', f'{cid}.npz')
        if not args.force and not args.relink_only and os.path.isfile(out_npz):
            continue
        t0 = float(pt.get('start_t') if pt.get('start_t') is not None else pt['serve_t'])
        t1 = float(pt.get('end') if pt.get('end') is not None else (t0 + 10.0))
        results[cid] = track_clip_wasb(
            work_dir, cid, t0, t1, model, device, court=court,
            track_json=pt.get('track'), out_npz=out_npz,
            batch_size=args.batch_size, use_fp16=not args.fp32,
            fuse_tracknet_raw_dir=(args.fuse_tracknet_raw or None),
            relink_only=bool(args.relink_only),
            strict_thr=args.strict_thr, loose_thr=args.loose_thr,
        )
    print(json.dumps({'ok': True, 'clips': results}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
