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
    .add_local_file(f'{HL_LOCAL}/stats.py', '/root/hl/stats.py')
    .add_local_file(f'{HL_LOCAL}/escalate.py', '/root/hl/escalate.py')
    .add_local_file(f'{HL_LOCAL}/rally_rank.py', '/root/hl/rally_rank.py')
    .add_local_file(f'{HL_LOCAL}/slowmo.py', '/root/hl/slowmo.py')
    .add_local_file(f'{HL_LOCAL}/movement.py', '/root/hl/movement.py')
    .add_local_file(f'{HL_LOCAL}/option2c.py', '/root/hl/option2c.py')
    .add_local_file(f'{HL_LOCAL}/option2c_runner.py', '/root/hl/option2c_runner.py')
    .add_local_file(f'{HL_LOCAL}/archive_plan.py', '/root/hl/archive_plan.py')
)


@app.function(image=img, cpu=2, memory=2048, timeout=300, volumes={'/vol': vol})
def run_plan_remote(work_dir: str, score: str = '', budget_usd: float = 2.00, already_spent_usd: float = 0.0, dry: bool = True):
    sys.path.insert(0, '/root/hl')
    import option2c_runner as runner

    vol.reload()
    res = runner.run_work_dir(
        work_dir=work_dir,
        score=score or None,
        budget_usd=budget_usd,
        already_spent_usd=already_spent_usd,
        write_outputs=not dry,
    )
    if not dry:
        vol.commit()
    return {'dry': dry, 'work_dir': work_dir, 'summary': res['summary']}


# Stage 2 (escalate_run.py): the 4K point reader on the plan's points. Only these two functions hold the reader's keys.
reader_img = (
    modal.Image.from_registry('ubuntu:24.04', add_python='3.11').apt_install('ffmpeg', 'fonts-dejavu-core')
    .pip_install('anthropic==2.14.0', 'numpy==2.4.6')
    .add_local_dir(HL_LOCAL, '/root/hl', ignore=['__pycache__', 'modal', '*.md', '*.sh', '*.js'])
)
READER_SECRETS = [modal.Secret.from_name('roteo-secret'), modal.Secret.from_name('anthropic-secret')]


@app.function(image=reader_img, cpu=4, memory=4096, timeout=1800, max_containers=4, volumes={'/vol': vol}, secrets=READER_SECRETS)
def read_point_remote(job: dict):
    """One point of the escalation plan, read from the 4K film (point_reader.read_point). A paid call."""
    sys.path.insert(0, '/root/hl')
    import point_reader

    r = point_reader.read_point(job['video'], job['serve_t'], job['dead_t'], tmp=f"/tmp/esc-{int(job['serve_t'] * 100)}.jpg")
    return {k: r.get(k) for k in ('result', 'cost', 'provider', 'failures', 'sheets')}


@app.function(image=reader_img, cpu=2, memory=2048, timeout=5400, volumes={'/vol': vol})
def run_escalate_remote(work_dir: str, video: str, score: str = '', budget_usd: float = 2.00, already_spent_usd: float = 0.0, dry: bool = True):
    """Stage 2 on a match folder: the plan's points through the 4K reader under a hard money stop, merged back into
    `reader-points.json`, and the plan made again (`option2c-final.json`, `escalation-run.json`). `dry`: the jobs
    and the most the run can cost, with no reader call and nothing written."""
    sys.path.insert(0, '/root/hl')
    import escalate_run as er
    import option2c_runner as runner
    from point_end import decide

    vol.reload()
    if not os.path.isfile(video):
        return {'error': 'no_video', 'work_dir': work_dir}
    first = runner.run_work_dir(work_dir=work_dir, score=score or None, budget_usd=budget_usd, already_spent_usd=already_spent_usd, write_outputs=False)
    plan = first['bundle']['escalation_plan']
    rows = runner._extract_list(runner._read_json(os.path.join(work_dir, 'reader-points.json'), []), 'points', 'results', 'rows')
    jobs, skipped = er.jobs_of(plan, rows, video)
    left = max(0.0, budget_usd - already_spent_usd)
    if dry:
        can = min(len(jobs), int((left + 1e-9) // er.RESERVE_USD))
        return {'dry': True, 'planned': len(plan.get('selected') or []), 'jobs': len(jobs), 'skipped': len(skipped),
                'skipped_why': sorted({s['why'] for s in skipped}), 'money_left_usd': round(left, 4),
                'reads_the_money_covers': can, 'most_it_can_cost_usd': round(can * er.RESERVE_USD, 2),
                'estimate_usd': plan.get('estimated_cost_usd'), 'first_pass': first['summary']}
    res = er.run(jobs, lambda part: list(read_point_remote.map(part)), decide, left)
    import escalate
    import shutil
    import subprocess

    merged = escalate.merge_escalations(rows, res['rows'])
    runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': merged['points']})
    # the score, counted again from the merged rows: without it the weak games stay weak in the plan
    typed = score or (((runner._read_json(os.path.join(work_dir, 'request.json'), {}) or {}).get('matches') or [{}])[0].get('score') or '')
    engine, why = er.engine_cmd(work_dir, typed, '/root/hl')
    if engine:
        old = os.path.join(work_dir, 'score-engine.json')
        if os.path.isfile(old): shutil.copyfile(old, os.path.join(work_dir, 'score-engine-pass1.json'))
        p = subprocess.run(engine[0], env=dict(os.environ, **engine[1]), capture_output=True, text=True)
        if p.returncode != 0:
            why = 'engine_failed'; print(p.stderr[-600:], flush=True)
            if os.path.isfile(os.path.join(work_dir, 'score-engine-pass1.json')): shutil.copyfile(os.path.join(work_dir, 'score-engine-pass1.json'), old)
    final = runner.run_work_dir(work_dir=work_dir, score=score or None, budget_usd=budget_usd,
                                already_spent_usd=already_spent_usd + res['spent_usd'], write_outputs=False)
    runner._write_json_atomic(os.path.join(work_dir, 'option2c-final.json'), final['bundle'])
    runner._write_json_atomic(os.path.join(work_dir, 'match-stats-payload.json'), final['bundle']['match_stats'])
    summ = er.summary(res, skipped, plan)
    runner._write_json_atomic(os.path.join(work_dir, 'escalation-run.json'), {'summary': summ, 'rows': res['rows'], 'skipped': skipped, 'engine_recount': why or 'done'})
    vol.commit()
    return {'dry': False, 'escalation': summ, 'applied': merged['applied'], 'unmatched': len(merged['unmatched']),
            'engine_recount': why or 'done', 'first_pass': first['summary'], 'final': final['summary']}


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
    # Strip specific folder identifiers if desired; return anonymized category totals + safe candidate counts.
    return {
        'volume_summary': plan['volume_summary'],
        'by_category': plan['by_category'],
        'offload_candidates_count': len(plan['candidates']),
        'offload_gib': plan['offload_gib'],
        'projected_after_pct': plan['projected_after_pct'],
    }


@app.local_entrypoint()
def main(mode: str = 'archive-audit', work_dir: str = '', score: str = '', budget: float = 2.00, spent: float = 0.0, write: bool = False,
         video: str = '', paid: bool = False):
    if mode == 'archive-audit':
        print(json.dumps(run_archive_audit_remote.remote(), indent=2))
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
        print(json.dumps(run_escalate_remote.remote(work_dir=work_dir, video=video, score=score, budget_usd=budget, already_spent_usd=spent, dry=not paid), indent=2))
        return
    raise SystemExit(f'unknown mode: {mode}')
