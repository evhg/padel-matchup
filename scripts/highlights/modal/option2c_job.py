"""Option A Modal CPU worker (`kicksmash-option2c`): runs Option 2C planning and Modal volume archive audit.

Supports two zero-API-spend Modal CPU entrypoints and the paid selective escalation:
  1. `--mode plan`: runs `option2c_runner.run_work_dir` on a match folder on `/vol` (zero API spend),
     writing `option2c-plan.json`, `escalate-queue.json`, and `match-stats-payload.json` atomically.
  2. `--mode archive-audit`: scans `/vol` folder weights and ages against the 1 TiB Modal free ceiling
     and outputs a safe offload manifest targeting the owner's 20 TB Google Ultra Drive (never deletes).

  3. `--mode escalate` (Option A, stage 2; escalate_run.py): the plan's weak and unread points through the 4K
     point reader (`claude-opus-5-5` by Roteo, Anthropic as the fallback), under a hard money stop, merged back
     and planned again. Without `--write --paid` it is a dry run: the jobs and the most the run can cost.

Usage:
  modal run scripts/highlights/modal/option2c_job.py --mode archive-audit
  modal run scripts/highlights/modal/option2c_job.py --mode escalate --work-dir <match folder> --video <4K film on /vol>
  modal run scripts/highlights/modal/option2c_job.py --mode plan --work-dir /vol/work/fastreel/<token>/match
"""
import json
import os
import sys
import time
import modal

HERE = os.path.dirname(os.path.abspath(__file__))
HL_LOCAL = os.path.dirname(HERE)

app = modal.App('kicksmash-option2c')
vol = modal.Volume.from_name('kicksmash-matches')

img = (
    modal.Image.debian_slim(python_version='3.11')
    .add_local_file(f'{HL_LOCAL}/honest.py', '/root/hl/honest.py')
    .add_local_file(f'{HL_LOCAL}/stamp.py', '/root/hl/stamp.py')
    .add_local_file(f'{HL_LOCAL}/stats.py', '/root/hl/stats.py')
    .add_local_file(f'{HL_LOCAL}/escalate.py', '/root/hl/escalate.py')
    .add_local_file(f'{HL_LOCAL}/rally_rank.py', '/root/hl/rally_rank.py')
    .add_local_file(f'{HL_LOCAL}/slowmo.py', '/root/hl/slowmo.py')
    .add_local_file(f'{HL_LOCAL}/movement.py', '/root/hl/movement.py')
    .add_local_file(f'{HL_LOCAL}/score_bridge.py', '/root/hl/score_bridge.py')
    .add_local_file(f'{HL_LOCAL}/pass1_score.py', '/root/hl/pass1_score.py')
    .add_local_file(f'{HL_LOCAL}/point_end.py', '/root/hl/point_end.py')
    .add_local_file(f'{HL_LOCAL}/escalate_run.py', '/root/hl/escalate_run.py')
    .add_local_file(f'{HL_LOCAL}/serve_filter.py', '/root/hl/serve_filter.py')
    .add_local_file(f'{HL_LOCAL}/pass1_extract.py', '/root/hl/pass1_extract.py')
    .add_local_file(f'{HL_LOCAL}/ball_clean.py', '/root/hl/ball_clean.py')
    .add_local_file(f'{HL_LOCAL}/score_pipeline.py', '/root/hl/score_pipeline.py')
    .add_local_file(f'{HL_LOCAL}/court_file.py', '/root/hl/court_file.py')
    .add_local_file(f'{HL_LOCAL}/ball_3d.py', '/root/hl/ball_3d.py')      # score_bridge: the camera of a court with a drift track
    .add_local_file(f'{HL_LOCAL}/script_fonts.py', '/root/hl/script_fonts.py')      # score_bridge: which names of the score box a font can draw
    .add_local_file(f'{HL_LOCAL}/last_shot.py', '/root/hl/last_shot.py')      # score_bridge: the limits of a replay on the ball after a trim
    .add_local_file(f'{HL_LOCAL}/option2c.py', '/root/hl/option2c.py')
    .add_local_file(f'{HL_LOCAL}/option2c_runner.py', '/root/hl/option2c_runner.py')
    .add_local_file(f'{HL_LOCAL}/archive_plan.py', '/root/hl/archive_plan.py')
)


@app.function(image=img, cpu=2, memory=2048, timeout=300, volumes={'/vol': vol})
def run_plan_remote(work_dir: str, score: str = '', budget_usd: float = 2.00, already_spent_usd: float = 0.0, dry: bool = True):
    sys.path.insert(0, '/root/hl')
    import option2c_runner as runner
    import score_bridge as sb

    vol.reload()
    res = runner.run_work_dir(
        work_dir=work_dir,
        score=score or None,
        budget_usd=budget_usd,
        already_spent_usd=already_spent_usd,
        write_outputs=not dry,
    )
    score_sets = {'written': False, 'level': 'none', 'points_shown': 0}
    eng = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
    if eng:
        req = runner._read_json(os.path.join(work_dir, 'request.json'), {}) or {}
        typed = (score or '').strip() or (((req.get('matches') or [{}])[0].get('score') or '').strip())
        fp = runner._read_json(os.path.join(work_dir, 'film-plan.json'), {})
        found = fp.get('rallies') if isinstance(fp, dict) else None
        built = sb.build_scorebox_file(eng, typed, found_points=found)
        score_sets = {'written': False, 'level': built['level'], 'points_shown': built['points_shown']}
        if not dry and built['score_doc'] is not None:
            runner._write_json_atomic(os.path.join(work_dir, 'score-sets.json'), built['score_doc'])
            score_sets['written'] = True
    if not dry:
        vol.commit()
    return {'dry': dry, 'work_dir': work_dir, 'summary': res['summary'], 'score_sets': score_sets}


# Stage 2 (score_pipeline.py + escalate_run.py): 4K point reader on weak-game deciders under a hard $2.00 total cap.
reader_img = (
    modal.Image.from_registry('ubuntu:24.04', add_python='3.11').apt_install('ffmpeg', 'fonts-dejavu-core')
    .pip_install('anthropic==2.14.0', 'numpy==2.4.6', 'scipy==1.17.1')
    .add_local_dir(HL_LOCAL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js'])
)
READER_SECRETS = [modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')]


@app.function(image=reader_img, cpu=4, memory=4096, timeout=1800, max_containers=4, volumes={'/vol': vol}, secrets=READER_SECRETS)
def read_point_remote(job: dict):
    """One point of the escalation plan, read from the 4K film (point_reader.read_point). A paid call."""
    sys.path.insert(0, '/root/hl')
    import point_reader

    ball_text = None
    if job.get('far_crop') and job.get('far_y'):
        try:
            import ball_far
            st = float(job['serve_t'])
            dt = float(job['dead_t'])
            t0 = max(st, dt - 5.0)
            dur = min(6.5, max(2.0, dt + 1.0 - t0))
            tr = ball_far.track(job['video'], t0, dur, crop=tuple(job['far_crop']), fps=60)
            ball_text = ball_far.describe(tr, tuple(job['far_y']))
        except Exception:
            ball_text = None

    r = point_reader.read_point(
        job['video'],
        job['serve_t'],
        job['dead_t'],
        last_hit_t=job.get('last_hit_t'),
        tmp=f"/tmp/esc-{int(job['serve_t'] * 100)}.jpg",
        ball=ball_text,
        max_sheets=int(job.get('max_sheets') or 12),
    )
    out = {k: r.get(k) for k in ('result', 'cost', 'provider', 'failures', 'sheets')}
    out['ball_used'] = bool(ball_text)
    return out


@app.function(image=reader_img, cpu=2, memory=2048, timeout=5400, volumes={'/vol': vol})
def run_escalate_remote(
    work_dir: str,
    video: str,
    score: str = '',
    budget_usd: float = 2.00,
    already_spent_usd: float = 0.0,
    modal_compute_usd: float = 0.25,
    wave_mode: str = 'two_wave',
    max_sheets: int = 12,
    reserve_usd: float = 0.15,
    batch_size: int = 4,
    max_waves: int = 8,
    skip_prior=True,
    only_ts: str = '',
    dry: bool = True,
):
    """Stage 2 + Stage 3 on a match folder via `score_pipeline.run_two_wave_escalation`.

    Repairs missing `near_pair` via `ident.json` + padel `END_SWAP` parity, reserves `modal_compute_usd` inside
    the `$2.00` total budget, runs selective 4K escalation (including `--wave adaptive` bottleneck micro-waves),
    recounts `score_engine.py`, and atomically writes `score-sets.json` ready for `fastreel.py` + `scorebox.py`.
    Without `--write --paid` it is a dry run: zero reader calls and zero files written."""
    hl = '/root/hl' if os.path.isdir('/root/hl') else HL_LOCAL
    if hl not in sys.path:
        sys.path.insert(0, hl)
    import score_pipeline as sp

    vol.reload()
    ans = sp.run_two_wave_escalation(
        work_dir=work_dir,
        video=video,
        read_batch=lambda part: list(read_point_remote.map(part)),
        score=score,
        budget_usd=budget_usd,
        modal_compute_usd=modal_compute_usd,
        already_spent_usd=already_spent_usd,
        dry=dry,
        wave_mode=wave_mode,
        hl_dir=hl,
        max_sheets=max_sheets,
        reserve_usd=reserve_usd,
        batch_size=batch_size,
        max_waves=max_waves,
        skip_prior=skip_prior,
        only_ts=only_ts or None,
    )
    if not dry and 'error' not in ans:
        vol.commit()
    return ans


@app.function(image=img, cpu=1, memory=1024, timeout=180, volumes={'/vol': vol})
def run_inspect_remote(work_dir: str, score: str = ''):
    """Zero-API, read-only diagnostic on score-engine.json + reader-points.json."""
    hl = '/root/hl' if os.path.isdir('/root/hl') else HL_LOCAL
    if hl not in sys.path:
        sys.path.insert(0, hl)
    import score_pipeline as sp

    vol.reload()
    return sp.inspect_work_dir(work_dir=work_dir, score=score)


@app.function(image=img, cpu=2, memory=2048, timeout=300, volumes={'/vol': vol})
def run_archive_audit_remote(target_fill_pct: float = 65.0):
    """Scan `/vol` top-level match/upload/reel/test folders and produce an anonymized archive offload plan."""
    sys.path.insert(0, '/root/hl')
    import archive_plan as ap

    vol.reload()
    now = time.time()
    entries = []
    for top in sorted(os.listdir('/vol')):
        top_path = os.path.join('/vol', top)
        if not os.path.isdir(top_path):
            continue
        for child in sorted(os.listdir(top_path)):
            child_path = os.path.join(top_path, child)
            total_b = 0
            newest_m = os.path.getmtime(child_path)
            if os.path.isfile(child_path):
                total_b = os.path.getsize(child_path)
            elif os.path.isdir(child_path):
                for root, _, files in os.walk(child_path):
                    for fn in files:
                        fp = os.path.join(root, fn)
                        if os.path.islink(fp):
                            continue
                        try:
                            st = os.stat(fp)
                            total_b += st.st_size
                            if st.st_mtime > newest_m:
                                newest_m = st.st_mtime
                        except OSError:
                            pass
            age_days = round(max(0.0, (now - newest_m) / 86400.0), 1)
            entries.append({
                'category': top,
                'rel_path': f'{top}/{child}',
                'bytes': total_b,
                'age_days': age_days,
            })

    plan = ap.build_archive_plan(entries, target_fill_pct=target_fill_pct)
    return {
        'volume_summary': plan['volume_summary'],
        'by_category': plan['by_category'],
        'offload_candidates_count': len(plan['candidates']),
        'offload_gib': plan['offload_gib'],
        'projected_after_pct': plan['projected_after_pct'],
    }


@app.local_entrypoint()
def main(
    mode: str = 'archive-audit',
    work_dir: str = '',
    score: str = '',
    budget: float = 2.00,
    spent: float = 0.0,
    compute: float = 0.25,
    wave: str = 'two_wave',
    max_sheets: int = 12,
    reserve: float = 0.15,
    batch_size: int = 4,
    max_waves: int = 8,
    retry_prior: bool = False,
    retry_unsure: bool = False,
    only_ts: str = '',
    write: bool = False,
    video: str = '',
    paid: bool = False,
):
    if mode == 'archive-audit':
        print(json.dumps(run_archive_audit_remote.remote(), indent=2))
        return
    if mode == 'inspect':
        if not work_dir:
            raise SystemExit('--work-dir is required for --mode inspect')
        print(json.dumps(run_inspect_remote.remote(work_dir=work_dir, score=score), indent=2))
        return
    if mode == 'plan':
        if not work_dir:
            raise SystemExit('--work-dir is required for --mode plan')
        print(json.dumps(run_plan_remote.remote(work_dir=work_dir, score=score, budget_usd=budget, already_spent_usd=spent, dry=not write), indent=2))
        return
    if mode == 'escalate':
        if not work_dir or not video:
            raise SystemExit('--work-dir and --video (the 4K film on /vol) are required for --mode escalate')
        if write != paid:
            raise SystemExit('a paid run needs both --write and --paid; with neither it is a dry run')
        if wave not in ('adaptive', 'two_wave', 'deciders', 'full'):
            raise SystemExit(f'unknown --wave: {wave}')
        skip_mode = False if retry_prior else ('decided' if retry_unsure else True)
        print(json.dumps(
            run_escalate_remote.remote(
                work_dir=work_dir,
                video=video,
                score=score,
                budget_usd=budget,
                already_spent_usd=spent,
                modal_compute_usd=compute,
                wave_mode=wave,
                max_sheets=max_sheets,
                reserve_usd=reserve,
                batch_size=batch_size,
                max_waves=max_waves,
                skip_prior=skip_mode,
                only_ts=only_ts,
                dry=not paid,
            ),
            indent=2,
        ))
        return
    raise SystemExit(f'unknown mode: {mode}')
