"""Step 33 Part 2 multi-model comparison and Option 2C hybrid evaluator.

usage: bench_compare.py <truth-44.json> <step33-*.json ...> [--match-points 160] [--cap 2.00] [--md]

Evaluates single-model and two-tier hybrid (cheap first pass + selective strong escalation on
unsure/disagreed points) accuracy, latency, and projected full-match cost against the owner's
Opus baseline (94.6% of decided, $0.058/pt) and $2.00 full-reel budget cap.

Pure Python, standard library only.
"""
import argparse
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_pointend_helpers as bh
import escalate

OPUS_BASELINE = {
    'model': 'claude-opus-5-5 (baseline)',
    'scored': 43,
    'right': 35,
    'wrong': 2,
    'not_sure': 6,
    'pct_decided': 94.6,
    'pct_all': 81.4,
    'cost_per_pt': 0.058,
    'median_secs': None,
}


def truth_map(truth_data):
    """Map point number `n` -> truth winner ('A' | 'B'), skipping non-points (owner_winner/rules_winner None)."""
    pts = truth_data['points'] if isinstance(truth_data, dict) else truth_data
    out = {}
    for p in pts:
        w = p.get('owner_winner') if p.get('owner_winner') is not None else p.get('rules_winner')
        if w in ('A', 'B'):
            out[int(p['n'])] = w
    return out


def score_run(run_data, tmap, match_points=160, escalate_cost=escalate.DEFAULT_ESCALATE_COST_USD, cap_usd=escalate.FULL_REEL_BUDGET_USD):
    """Score one Step 33 benchmark run JSON against `tmap` and project Option 2C full-match cost. Pure."""
    rows = run_data.get('results') or run_data.get('points') or []
    model = run_data.get('model') or 'unknown'
    right = wrong = not_sure = errors = 0
    secs = []
    costs = []

    for r in rows:
        n = int(r['n'])
        if r.get('error'):
            errors += 1
        if r.get('secs') is not None:
            secs.append(float(r['secs']))
        if r.get('cost') is not None:
            costs.append(float(r['cost']))
        if n not in tmap:
            continue
        call = r.get('call')
        if call in ('A', 'B'):
            if call == tmap[n]:
                right += 1
            else:
                wrong += 1
        else:
            not_sure += 1

    scored = right + wrong + not_sure
    decided = right + wrong
    pct_decided = round((right / decided) * 100.0, 1) if decided else 0.0
    pct_all = round((right / scored) * 100.0, 1) if scored else 0.0
    not_sure_rate = (not_sure / scored) if scored else 0.0
    cost_per_pt = round(sum(costs) / len(rows), 5) if rows else 0.0
    med_s = round(statistics.median(secs), 2) if secs else None

    # Option 2C hybrid projection: cheap first pass on all points + Opus escalation on not_sure + 5% weak-game buffer.
    proj_standalone = round(match_points * cost_per_pt, 2)
    esc_rate = min(1.0, not_sure_rate + 0.05)
    hybrid_budget = escalate.budget_summary(
        total_points=match_points,
        first_pass_cost_per_pt=cost_per_pt,
        escalate_rate=esc_rate,
        escalate_cost_per_pt=escalate_cost,
        total_cap=cap_usd,
    )

    if pct_decided >= 90.0 and hybrid_budget['under_cap']:
        verdict = 'VIABLE_WINNER'
    elif pct_decided >= 85.0 and hybrid_budget['under_cap']:
        verdict = 'CANDIDATE'
    elif not hybrid_budget['under_cap']:
        verdict = 'OVER_BUDGET'
    else:
        verdict = 'ELIMINATED'

    return {
        'model': model,
        'evaluated': len(rows),
        'scored': scored,
        'right': right,
        'wrong': wrong,
        'not_sure': not_sure,
        'errors': errors,
        'pct_decided': pct_decided,
        'pct_all': pct_all,
        'median_secs': med_s,
        'cost_per_pt': cost_per_pt,
        'standalone_160_usd': proj_standalone,
        'hybrid_160_usd': hybrid_budget['total_usd'],
        'fits_cap': hybrid_budget['under_cap'],
        'verdict': verdict,
    }


def evaluate_hybrid_pair(fast_run, strong_run, tmap, match_points=160, cap_usd=escalate.FULL_REEL_BUDGET_USD):
    """Evaluate a two-tier cascade: fast model first; escalate only its `unsure`/error points to strong model. Pure."""
    fast_by_n = {int(r['n']): r for r in (fast_run.get('results') or [])}
    strong_by_n = {int(r['n']): r for r in (strong_run.get('results') or [])}

    right = wrong = not_sure = escalated = 0
    fast_costs = []
    strong_costs = []
    for n, truth_w in sorted(tmap.items()):
        fr = fast_by_n.get(n)
        if not fr:
            continue
        fast_costs.append(float(fr.get('cost') or 0.0))
        call = fr.get('call')
        if call not in ('A', 'B'):
            escalated += 1
            sr = strong_by_n.get(n)
            if sr:
                strong_costs.append(float(sr.get('cost') or 0.0))
                call = sr.get('call')
        if call in ('A', 'B'):
            if call == truth_w:
                right += 1
            else:
                wrong += 1
        else:
            not_sure += 1

    scored = right + wrong + not_sure
    decided = right + wrong
    fast_unit = sum(fast_costs) / max(1, len(fast_costs))
    strong_unit = (sum(strong_costs) / len(strong_costs)) if strong_costs else escalate.DEFAULT_ESCALATE_COST_USD
    esc_rate = escalated / max(1, scored)
    proj = escalate.budget_summary(match_points, fast_unit, esc_rate, strong_unit, cap_usd)
    return {
        'fast_model': fast_run.get('model'),
        'strong_model': strong_run.get('model'),
        'scored': scored,
        'right': right,
        'wrong': wrong,
        'not_sure': not_sure,
        'escalated': escalated,
        'escalate_rate_pct': round(esc_rate * 100.0, 1),
        'pct_decided': round((right / decided) * 100.0, 1) if decided else 0.0,
        'projected_160_usd': proj['total_usd'],
        'fits_cap': proj['under_cap'],
    }


def evaluate_consensus(run_a, run_b, tmap, fallback_run=None, match_points=160, cap_usd=escalate.FULL_REEL_BUDGET_USD):
    """Evaluate two cheap models in consensus: keep agreements, mark disagreements unsure (or escalate to fallback). Pure."""
    map_a = {int(r['n']): r for r in (run_a.get('results') or [])}
    map_b = {int(r['n']): r for r in (run_b.get('results') or [])}
    map_fb = {int(r['n']): r for r in (fallback_run.get('results') or [])} if fallback_run else {}

    right = wrong = not_sure = disagreed = 0
    base_cost = 0.0
    fb_cost = 0.0
    seen = 0

    for n, truth_w in sorted(tmap.items()):
        ra, rb = map_a.get(n), map_b.get(n)
        if not ra or not rb:
            continue
        seen += 1
        base_cost += float(ra.get('cost') or 0.0) + float(rb.get('cost') or 0.0)
        ca, cb = ra.get('call'), rb.get('call')
        if ca in ('A', 'B') and ca == cb:
            final = ca
        else:
            disagreed += 1
            rf = map_fb.get(n)
            if rf:
                fb_cost += float(rf.get('cost') or 0.0)
                final = rf.get('call')
            else:
                final = 'unsure'
        if final in ('A', 'B'):
            if final == truth_w:
                right += 1
            else:
                wrong += 1
        else:
            not_sure += 1

    decided = right + wrong
    unit_base = base_cost / max(1, seen)
    unit_fb = (fb_cost / disagreed) if (fallback_run and disagreed) else 0.0
    esc_rate = disagreed / max(1, seen)
    proj = escalate.budget_summary(match_points, unit_base, esc_rate if fallback_run else 0.0, unit_fb, cap_usd)
    return {
        'models': [run_a.get('model'), run_b.get('model')],
        'fallback': fallback_run.get('model') if fallback_run else None,
        'scored': seen,
        'right': right,
        'wrong': wrong,
        'not_sure': not_sure,
        'disagreed': disagreed,
        'pct_decided': round((right / decided) * 100.0, 1) if decided else 0.0,
        'projected_160_usd': proj['total_usd'],
        'fits_cap': proj['under_cap'],
    }


def format_markdown_table(rows, include_baseline=True):
    """Render a clean Markdown comparison table suitable for ROADMAP.md and issue #374. Pure."""
    lines = [
        '| Model | Scored | Right | Wrong | Not sure | % decided | Median s/pt | Cost/pt | 160-pt hybrid | Verdict |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ]
    if include_baseline:
        b = OPUS_BASELINE
        lines.append(
            f"| {b['model']} | {b['scored']} | {b['right']} | {b['wrong']} | {b['not_sure']} | "
            f"**{b['pct_decided']:.1f}%** | — | ${b['cost_per_pt']:.4f} | $9.28 (full) | Reference |"
        )
    for r in rows:
        ms = f"{r['median_secs']:.1f} s" if r['median_secs'] is not None else '—'
        lines.append(
            f"| `{r['model']}` | {r['scored']} | {r['right']} | {r['wrong']} | {r['not_sure']} | "
            f"**{r['pct_decided']:.1f}%** | {ms} | ${r['cost_per_pt']:.5f} | ${r['hybrid_160_usd']:.2f} | {r['verdict']} |"
        )
    return '\n'.join(lines)


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Compare Step 33 Part 2 point-end benchmark JSON files.')
    ap.add_argument('truth_json')
    ap.add_argument('runs', nargs='+')
    ap.add_argument('--match-points', type=int, default=160)
    ap.add_argument('--cap', type=float, default=escalate.FULL_REEL_BUDGET_USD)
    ap.add_argument('--md', action='store_true')
    args = ap.parse_args(argv)

    tmap = truth_map(json.load(open(args.truth_json)))
    scored = [score_run(json.load(open(p)), tmap, match_points=args.match_points, cap_usd=args.cap) for p in args.runs]
    scored.sort(key=lambda r: (-r['pct_decided'], r['cost_per_pt']))
    if args.md:
        print(format_markdown_table(scored))
    else:
        print(json.dumps(scored, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
