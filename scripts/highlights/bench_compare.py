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
    """Map point number `n` -> truth winner ('A' | 'B'), skipping non-points."""
    pts = truth_data['points'] if isinstance(truth_data, dict) else truth_data
    out = {}
    for p in pts:
        if p.get('is_point') is False:
            continue
        w = p.get('owner_winner')
        if w is None:
            w = p.get('rules_winner')
        if w is None:
            w = p.get('winner')
        if w in ('A', 'B'):
            out[int(p['n'])] = w
    return out


def _run_rows(run_data):
    """Extract per-point row list from any benchmark JSON shape. Pure."""
    if isinstance(run_data, list):
        return run_data
    if isinstance(run_data, dict):
        return run_data.get('results') or run_data.get('rows') or run_data.get('points') or []
    return []


def _run_model(run_data):
    """Extract model name from top-level or summary dict. Pure."""
    if isinstance(run_data, dict):
        if run_data.get('model'):
            return run_data['model']
        summ = run_data.get('summary')
        if isinstance(summ, dict) and summ.get('model'):
            return summ['model']
    return 'unknown'


def _row_call(r):
    """Extract normalized point-end winner call ('A', 'B', or 'unsure') from any benchmark JSON row shape. Pure."""
    for key in ('call', 'winner', 'decided'):
        v = r.get(key)
        if v in ('A', 'B'):
            return v
    return 'unsure'


def score_run(run_data, tmap, match_points=160, escalate_cost=escalate.DEFAULT_ESCALATE_COST_USD, cap_usd=escalate.FULL_REEL_BUDGET_USD):
    """Score one Step 33 benchmark run JSON against `tmap` and project Option 2C full-match cost. Pure."""
    rows = _run_rows(run_data)
    model = _run_model(run_data)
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
        call = _row_call(r)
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
    fast_by_n = {int(r['n']): r for r in _run_rows(fast_run)}
    strong_by_n = {int(r['n']): r for r in _run_rows(strong_run)}

    right = wrong = not_sure = escalated = 0
    fast_costs = []
    strong_costs = []
    for n, truth_w in sorted(tmap.items()):
        fr = fast_by_n.get(n)
        if not fr:
            continue
        fast_costs.append(float(fr.get('cost') or 0.0))
        call = _row_call(fr)
        if call not in ('A', 'B'):
            escalated += 1
            sr = strong_by_n.get(n)
            if sr:
                strong_costs.append(float(sr.get('cost') or escalate.DEFAULT_ESCALATE_COST_USD))
                call = _row_call(sr)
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
        'fast_model': _run_model(fast_run),
        'strong_model': _run_model(strong_run),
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


def evaluate_n_way_consensus(runs, tmap, fallback_run=None, match_points=160, cap_usd=escalate.FULL_REEL_BUDGET_USD, fallback_default_cost=escalate.DEFAULT_ESCALATE_COST_USD):
    """Evaluate unanimous N-model consensus: keep unanimous 'A'/'B' calls, mark disagreements unsure or escalate to fallback. Pure."""
    maps = [{int(r['n']): r for r in _run_rows(run)} for run in runs]
    map_fb = {int(r['n']): r for r in _run_rows(fallback_run)} if fallback_run else {}

    right = wrong = not_sure = disagreed = 0
    base_cost = 0.0
    fb_cost = 0.0
    seen = 0

    for n, truth_w in sorted(tmap.items()):
        rows = [m.get(n) for m in maps]
        if any(r is None for r in rows):
            continue
        seen += 1
        base_cost += sum(float(r.get('cost') or 0.0) for r in rows)
        calls = [_row_call(r) for r in rows]
        if calls and calls[0] in ('A', 'B') and all(c == calls[0] for c in calls):
            final = calls[0]
        else:
            disagreed += 1
            rf = map_fb.get(n)
            if rf:
                fb_cost += float(rf.get('cost') if rf.get('cost') is not None else fallback_default_cost)
                final = _row_call(rf)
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
        'models': [_run_model(run) for run in runs],
        'fallback': _run_model(fallback_run) if fallback_run else None,
        'scored': seen,
        'right': right,
        'wrong': wrong,
        'not_sure': not_sure,
        'disagreed': disagreed,
        'disagree_rate_pct': round(esc_rate * 100.0, 1),
        'pct_decided': round((right / decided) * 100.0, 1) if decided else 0.0,
        'projected_160_usd': proj['total_usd'],
        'fits_cap': proj['under_cap'],
    }


def evaluate_consensus(run_a, run_b, tmap, fallback_run=None, match_points=160, cap_usd=escalate.FULL_REEL_BUDGET_USD):
    """Evaluate two cheap models in consensus: keep agreements, mark disagreements unsure (or escalate to fallback). Pure."""
    return evaluate_n_way_consensus([run_a, run_b], tmap, fallback_run=fallback_run, match_points=match_points, cap_usd=cap_usd)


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
    ap.add_argument('--fallback', default='', help='Optional strong fallback run JSON (e.g. Opus baseline) for consensus/hybrid.')
    ap.add_argument('--consensus', action='store_true', help='Also compute all pairwise and full N-way unanimous consensus ensembles.')
    ap.add_argument('--match-points', type=int, default=160)
    ap.add_argument('--cap', type=float, default=escalate.FULL_REEL_BUDGET_USD)
    ap.add_argument('--md', action='store_true')
    args = ap.parse_args(argv)

    tmap = truth_map(json.load(open(args.truth_json)))
    loaded = [json.load(open(p)) for p in args.runs]
    fb = json.load(open(args.fallback)) if args.fallback else None
    scored = [score_run(r, tmap, match_points=args.match_points, cap_usd=args.cap) for r in loaded]
    scored.sort(key=lambda r: (-r['pct_decided'], r['cost_per_pt']))

    cons_list = []
    if args.consensus and len(loaded) >= 2:
        for i in range(len(loaded)):
            for j in range(i + 1, len(loaded)):
                cons_list.append(evaluate_consensus(loaded[i], loaded[j], tmap, fallback_run=None, match_points=args.match_points, cap_usd=args.cap))
                if fb is not None:
                    cons_list.append(evaluate_consensus(loaded[i], loaded[j], tmap, fallback_run=fb, match_points=args.match_points, cap_usd=args.cap))
        if len(loaded) >= 3:
            cons_list.append(evaluate_n_way_consensus(loaded, tmap, fallback_run=None, match_points=args.match_points, cap_usd=args.cap))
            if fb is not None:
                cons_list.append(evaluate_n_way_consensus(loaded, tmap, fallback_run=fb, match_points=args.match_points, cap_usd=args.cap))

    if args.md:
        print(format_markdown_table(scored))
        if cons_list:
            print('\n| Ensemble | Fallback | Scored | Right | Wrong | Not sure | Disagreed | % decided | 160-pt USD | Fits cap |')
            print('| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |')
            for c in cons_list:
                print(
                    f"| `{' + '.join(str(m) for m in c['models'])}` | `{c['fallback'] or 'none'}` | "
                    f"{c['scored']} | {c['right']} | {c['wrong']} | {c['not_sure']} | {c['disagreed']} ({c['disagree_rate_pct']}%) | "
                    f"**{c['pct_decided']:.1f}%** | ${c['projected_160_usd']:.2f} | {'yes' if c['fits_cap'] else 'no'} |"
                )
    else:
        out = {'singles': scored, 'consensus': cons_list} if args.consensus else scored
        print(json.dumps(out, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
