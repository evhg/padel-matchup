"""Option A (9 December 2026) two-pass Option 2C match-folder runner for Modal and CLI.

Connects a filmed match work folder (`work_dir`, e.g. `/vol/work/fastreel/<token>/match` or a test
folder on `/vol/test/`) to `option2c.run_option2c`:
  - Pass 1 (zero API spend): loads `score-engine.json` (if present), `reader-points.json` (if present),
    `points.json` (candidate rallies), and `movement.json` (distances/zones/shots), runs `option2c.run_option2c`,
    and atomically writes:
      * `option2c-plan.json`: complete honest reel plan, camera calls, slow-mo inserts, stat card
      * `escalate-queue.json`: exact subset of unsure/weak points to send to `claude-opus-5-5` inside `$2.00`
      * `match-stats-payload.json`: validated `/api/admin/match-stats` payload (`<= 10%` margin gate)
  - Pass 2 (`merge_escalated_and_replan`): merges selective `claude-opus-5-5` results back into base
    reader rows via `escalate.merge_escalated_points`, re-runs `option2c.run_option2c` (with updated
    engine if provided), and writes `option2c-final.json`.

Pure Python, standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import escalate
import option2c


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def _write_json_atomic(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=2)
        fh.write('\n')
    os.replace(tmp, path)


def _extract_list(obj, *keys):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, list):
                return v
    return []


def _pair_maps_from_request(req):
    """Extract `pair_players` and `team_of` from a fastreel `request.json` match entry. Pure."""
    matches = (req or {}).get('matches') or []
    if not matches:
        return {}, {}
    m0 = matches[0]
    by_team = {0: [], 1: []}
    team_of = {}
    for p in m0.get('players') or []:
        name = str(p.get('name') or '').strip()
        if not name:
            continue
        t_raw = p.get('team')
        t = 0 if t_raw in (0, 1, 'a', 'A') and t_raw in (0, 'a', 'A') else (0 if t_raw == 1 and all(x.get('team') in (1, 2) for x in m0.get('players') or []) else None)
        if t is None:
            if t_raw in (0, 'a', 'A'):
                t = 0
            elif t_raw in (1, 2, 'b', 'B'):
                t = 1
        if t in (0, 1):
            by_team[t].append(name)
            team_of[name] = t
    pair_players = {k: tuple(v[:2]) for k, v in by_team.items() if len(v) >= 2}
    return pair_players, team_of


def summarize_bundle(bundle):
    """Return a privacy-safe anonymized metrics summary suitable for Modal logs and GitHub issue #374. Pure."""
    esc = bundle.get('escalation_plan') or {}
    dec = bundle.get('decider_plan') or {}
    reel = bundle.get('reel') or {}
    replays = bundle.get('replay_inserts') or {}
    mstats = bundle.get('match_stats') or {}
    return {
        'ready_for_score_box': bool(bundle.get('ready_for_score_box')),
        'honest_tiers': {
            k: bundle.get('honest_tiers', {}).get(k)
            for k in ('sets', 'games', 'points', 'why')
        },
        'escalation_candidates': int(esc.get('candidates') or 0),
        'escalation_selected': len(esc.get('selected') or []),
        'escalation_deferred': int(esc.get('deferred') or 0),
        'escalation_est_usd': float(esc.get('estimated_cost_usd') or 0.0),
        'decider_candidates': int(dec.get('candidates') or 0),
        'decider_selected': len(dec.get('selected') or []),
        'decider_est_usd': float(dec.get('estimated_cost_usd') or 0.0),
        'fits_budget': bool(esc.get('fits_budget', True)),
        'camera_calls': len(bundle.get('camera_calls') or []),
        'reel_clips': len(reel.get('selected') or []),
        'slowmo_replays': len(replays.get('replays') or []),
        'total_reel_s': float(replays.get('total_reel_s') or 0.0),
        'stats_emitted': len(mstats.get('stats') or []),
        'stats_dropped': len(mstats.get('dropped') or []),
        'reel_card_tiles': len(bundle.get('reel_card') or []),
    }


def run_work_dir(
    work_dir,
    score=None,
    budget_usd=escalate.FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    escalate_cost=escalate.DEFAULT_ESCALATE_COST_USD,
    write_outputs=True,
):
    """Run Pass 1 Option 2C planning on a match work directory (zero API spend). Pure except optional atomic writes."""
    req = _read_json(os.path.join(work_dir, 'request.json'), {})
    engine = _read_json(os.path.join(work_dir, 'score-engine.json'))
    reader_raw = _read_json(os.path.join(work_dir, 'reader-points.json'), [])
    points_raw = _read_json(os.path.join(work_dir, 'points.json'), [])
    move_raw = _read_json(os.path.join(work_dir, 'movement.json'), {})

    score_str = score
    if not score_str:
        matches = req.get('matches') or []
        if matches and matches[0].get('score'):
            score_str = matches[0]['score']
        elif engine and engine.get('final'):
            score_str = engine['final']
        else:
            score_str = ''

    reader_rows = _extract_list(reader_raw, 'points', 'results', 'rows')
    candidate_points = _extract_list(points_raw, 'points', 'clips')
    pair_players, team_of = _pair_maps_from_request(req)
    if not pair_players and isinstance(move_raw.get('pair_players'), dict):
        pair_players = {int(k): tuple(v) for k, v in move_raw['pair_players'].items()}
    if not team_of and isinstance(move_raw.get('team_of'), dict):
        team_of = dict(move_raw['team_of'])

    film_plan = _read_json(os.path.join(work_dir, 'film-plan.json'), {})
    engine_seen = sum(1 for r in (engine or {}).get('points', []) if not r.get('unseen')) if engine else 0
    plan_rallies = int(film_plan.get('rallies') or 0) if isinstance(film_plan, dict) else 0
    found_points = max(plan_rallies, engine_seen, len(candidate_points))

    bundle = option2c.run_option2c(
        scores=score_str,
        engine=engine,
        reader_rows=reader_rows,
        candidate_points=candidate_points,
        player_distances=move_raw.get('player_distances'),
        player_zones=move_raw.get('player_zones'),
        fastest_shots=move_raw.get('fastest_shots'),
        pair_players=pair_players,
        team_of=team_of,
        found_points=found_points,
        budget_usd=budget_usd,
        already_spent_usd=already_spent_usd,
        escalate_cost=escalate_cost,
    )

    if write_outputs:
        _write_json_atomic(os.path.join(work_dir, 'option2c-plan.json'), bundle)
        _write_json_atomic(os.path.join(work_dir, 'escalate-queue.json'), bundle['escalation_plan'])
        _write_json_atomic(os.path.join(work_dir, 'match-stats-payload.json'), bundle['match_stats'])

    return {'bundle': bundle, 'summary': summarize_bundle(bundle)}


def merge_escalated_and_replan(
    work_dir,
    escalated_rows,
    updated_engine=None,
    score=None,
    budget_usd=escalate.FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    write_outputs=True,
):
    """Pass 2: merge selective `claude-opus-5-5` escalations into reader rows and re-plan Option 2C."""
    base_raw = _read_json(os.path.join(work_dir, 'reader-points.json'), [])
    base_rows = _extract_list(base_raw, 'points', 'results', 'rows')
    merged = escalate.merge_escalations(base_rows, escalated_rows or [])

    if write_outputs:
        _write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': merged['points']})
        if updated_engine is not None:
            _write_json_atomic(os.path.join(work_dir, 'score-engine.json'), updated_engine)

    res = run_work_dir(
        work_dir,
        score=score,
        budget_usd=budget_usd,
        already_spent_usd=already_spent_usd,
        write_outputs=False,
    )
    if write_outputs:
        _write_json_atomic(os.path.join(work_dir, 'option2c-final.json'), res['bundle'])
        _write_json_atomic(os.path.join(work_dir, 'match-stats-payload.json'), res['bundle']['match_stats'])

    return {
        'applied_escalations': merged['applied'],
        'unmatched_escalations': merged['unmatched'],
        'bundle': res['bundle'],
        'summary': res['summary'],
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Run Option 2C planning on a match work directory.')
    ap.add_argument('work_dir')
    ap.add_argument('--score', default='')
    ap.add_argument('--budget', type=float, default=escalate.FULL_REEL_BUDGET_USD)
    ap.add_argument('--spent', type=float, default=0.0)
    ap.add_argument('--no-write', action='store_true')
    args = ap.parse_args(argv)
    res = run_work_dir(
        args.work_dir,
        score=args.score or None,
        budget_usd=args.budget,
        already_spent_usd=args.spent,
        write_outputs=not args.no_write,
    )
    print(json.dumps(res['summary'], indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
