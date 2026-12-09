"""Option A Modal CPU worker (`kicksmash-option2c`): runs Option 2C planning and Modal volume archive audit.

Supports two zero-API-spend Modal CPU entrypoints (plus future live Opus selective escalation):
  1. `--mode plan`: runs `option2c_runner.run_work_dir` on a match folder on `/vol` (zero API spend),
     writing `option2c-plan.json`, `escalate-queue.json`, and `match-stats-payload.json` atomically.
  2. `--mode archive-audit`: scans `/vol` folder weights and ages against the 1 TiB Modal free ceiling
     and outputs a safe offload manifest targeting the owner's 20 TB Google Ultra Drive (never deletes).

Usage:
  modal run scripts/highlights/modal/option2c_job.py --mode archive-audit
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
def main(mode: str = 'archive-audit', work_dir: str = '', score: str = '', budget: float = 2.00, spent: float = 0.0, write: bool = False):
    if mode == 'archive-audit':
        print(json.dumps(run_archive_audit_remote.remote(), indent=2))
        return
    if mode == 'plan':
        if not work_dir:
            raise SystemExit('--work-dir is required for --mode plan')
        print(json.dumps(run_plan_remote.remote(work_dir=work_dir, score=score, budget_usd=budget, already_spent_usd=spent, dry=not write), indent=2))
        return
    raise SystemExit(f'unknown mode: {mode}')
