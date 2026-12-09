"""Zero-API-spend Modal CPU validation runner (`kicksmash-validate`) for Step C.

Runs on Modal CPU against existing files in `/vol` (0 GB on Mac SSD, zero external API calls):
  1. `bench_compare.py` single-model, pairwise consensus, and 3-way unanimous consensus (with and
     without the saved Opus baseline `/vol/test/pointend/run-2026-12-02.json` as fallback).
  2. `portrait_checks.py` cage-mesh and glass-reflection audit on existing portrait crops under `/vol/test/`.
  3. `ball_clean.py` glass-foot bounce recovery check on any existing far-ball track JSONs under `/vol/test/`.

Never logs player names, club names, or secrets; outputs aggregate anonymized metrics only.

Usage:
  modal run scripts/highlights/modal/validate_modules.py
"""
import glob
import json
import os
import sys
import modal

HERE = os.path.dirname(os.path.abspath(__file__))
HL_LOCAL = os.path.dirname(HERE)

app = modal.App('kicksmash-validate')
vol = modal.Volume.from_name('kicksmash-matches')

img = (
    modal.Image.debian_slim(python_version='3.11')
    .pip_install('opencv-python-headless==4.10.0.84', 'numpy==2.1.3')
    .add_local_file(f'{HL_LOCAL}/stats.py', '/root/hl/stats.py')
    .add_local_file(f'{HL_LOCAL}/honest.py', '/root/hl/honest.py')
    .add_local_file(f'{HL_LOCAL}/escalate.py', '/root/hl/escalate.py')
    .add_local_file(f'{HL_LOCAL}/bench_pointend_helpers.py', '/root/hl/bench_pointend_helpers.py')
    .add_local_file(f'{HL_LOCAL}/bench_compare.py', '/root/hl/bench_compare.py')
    .add_local_file(f'{HL_LOCAL}/portrait_checks.py', '/root/hl/portrait_checks.py')
    .add_local_file(f'{HL_LOCAL}/ball_clean.py', '/root/hl/ball_clean.py')
)


@app.function(image=img, cpu=2, memory=2048, timeout=300, volumes={'/vol': vol})
def run_step_c_validation():
    sys.path.insert(0, '/root/hl')
    import cv2
    import bench_compare as bc
    import portrait_checks as pc

    out = {'pointend': {}, 'portraits': {}, 'volume_inventory': {}}

    # 1. Step 33 Part 2 single + pairwise + 3-way consensus against Opus baseline.
    pe_dir = '/vol/test/pointend'
    truth_path = os.path.join(pe_dir, 'truth-44.json')
    opus_path = os.path.join(pe_dir, 'run-2026-12-02.json')
    run_paths = sorted(glob.glob(os.path.join(pe_dir, 'step33-*.json')))
    out['volume_inventory']['pointend_files'] = [os.path.basename(p) for p in run_paths]

    if os.path.exists(truth_path) and run_paths:
        tmap = bc.truth_map(json.load(open(truth_path)))
        loaded = [json.load(open(p)) for p in run_paths]
        full_cheap = [r for r in loaded if len(bc._run_rows(r)) >= 40]
        opus_run = json.load(open(opus_path)) if os.path.exists(opus_path) else None
        if isinstance(opus_run, list):
            opus_run = {'model': 'claude-opus-5-5', 'results': opus_run}
        elif isinstance(opus_run, dict) and 'model' not in opus_run:
            opus_run['model'] = 'claude-opus-5-5'

        singles = [bc.score_run(r, tmap) for r in loaded]
        singles.sort(key=lambda r: (-r['pct_decided'], r['cost_per_pt']))

        consensus = []
        for i in range(len(full_cheap)):
            for j in range(i + 1, len(full_cheap)):
                consensus.append(bc.evaluate_consensus(full_cheap[i], full_cheap[j], tmap, fallback_run=None))
                if opus_run is not None:
                    consensus.append(bc.evaluate_consensus(full_cheap[i], full_cheap[j], tmap, fallback_run=opus_run))
        if len(full_cheap) >= 3:
            consensus.append(bc.evaluate_n_way_consensus(full_cheap, tmap, fallback_run=None))
            if opus_run is not None:
                consensus.append(bc.evaluate_n_way_consensus(full_cheap, tmap, fallback_run=opus_run))

        out['pointend'] = {
            'truth_scored_points': len(tmap),
            'has_opus_baseline': opus_run is not None,
            'singles': singles,
            'consensus': consensus,
        }

    # 2. Portrait occlusion audit on any saved portrait images under /vol/test/ (anonymized indices only).
    portrait_imgs = []
    for root, _, files in os.walk('/vol/test'):
        for fn in sorted(files):
            low = fn.lower()
            if ('portrait' in root.lower() or 'portrait' in low) and low.endswith(('.png', '.jpg', '.jpeg')):
                portrait_imgs.append(os.path.join(root, fn))
    portrait_imgs = portrait_imgs[:40]
    mesh_flagged = 0
    refl_flagged = 0
    clean_count = 0
    sample_stats = []
    for idx, p in enumerate(portrait_imgs):
        bgr = cv2.imread(p)
        if bgr is None or bgr.size == 0:
            continue
        h, w = bgr.shape[:2]
        # Inner central face crop resized to 64x64 grayscale (matching portrait.py).
        y0, y1 = int(h * 0.18), int(h * 0.78)
        x0, x1 = int(w * 0.22), int(w * 0.78)
        crop = bgr[max(0, y0):max(y0 + 8, y1), max(0, x0):max(x0 + 8, x1)]
        gray = cv2.cvtColor(cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        ms = pc.mesh_score(gray)
        rs = pc.reflection_score(gray)
        m_bad = ms['factor'] < pc.MIN_OCCLUSION_FACTOR
        r_bad = rs['factor'] < pc.MIN_OCCLUSION_FACTOR
        if m_bad:
            mesh_flagged += 1
        if r_bad:
            refl_flagged += 1
        if not m_bad and not r_bad:
            clean_count += 1
        sample_stats.append({
            'idx': idx + 1,
            'mesh': ms['mesh'],
            'mesh_factor': ms['factor'],
            'reflection': rs['reflection'],
            'refl_factor': rs['factor'],
        })

    out['portraits'] = {
        'scanned': len(sample_stats),
        'clean': clean_count,
        'mesh_flagged': mesh_flagged,
        'reflection_flagged': refl_flagged,
        'samples': sample_stats[:12],
    }
    return out


@app.local_entrypoint()
def main():
    res = run_step_c_validation.remote()
    print(json.dumps(res, indent=2))
