"""End-to-end Option 2C Full-Reel & Fast-Reel decision orchestrator (ROADMAP.md item 5).

Connects all pure-Python highlight pipeline modules into one deterministic bundle:
  1. Honesty tiers (`honest.tiers`): decides whether the reel may show set scores, game scores,
     point scores, and per-point winner lines.
  2. Selective escalation (`escalate.plan_escalations`): identifies any remaining weak games,
     lock misfits (END_SWAP / SERVE_ROT), or unsure points strictly inside the remaining `$2.00` cap.
  3. 4K camera calls (`escalate.find_camera_calls`): surfaces confident 4K rules disagreements
     while keeping the players' typed set scores, and automatically tags them as special reel moments.
  4. v8 fast-reel selection (`rally_rank.select_reel_rallies`): enforces one-clip-one-point, rejects
     short routine errors, balances across sets, and emits chronological clips with honest titles.
  5. Honest stats & 6-tile reel card (`stats.stats_of`, `movement.build_match_stats_payload`,
     `movement.build_reel_stats_card`): enforces `MAX_MARGIN = 0.10` and strips score-dependent
     game stats when `honest.tiers()['games']` is False.

Pure Python, standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import escalate
import honest
import movement
import rally_rank
import slowmo
import stats


def _attach_camera_call_tags(candidate_points, camera_calls, match_window_s=4.0):
    """Return a copy of candidate_points where points matching a 4K camera call gain `special: 'camera_call'`."""
    out = []
    for raw in candidate_points or []:
        p = dict(raw)
        st = p.get('serve_t')
        if st is not None:
            st = float(st)
            hit = next((cc for cc in camera_calls if abs(cc['serve_t'] - st) <= match_window_s), None)
            if hit is not None:
                prev = p.get('special') or []
                specs = [prev] if isinstance(prev, str) else list(prev)
                if 'camera_call' not in specs:
                    specs.append('camera_call')
                p['special'] = specs
                p['camera_call'] = hit
        out.append(p)
    return out


def _longest_rally_from_points(points, engine=None, match_window_s=4.0):
    """Find the longest valid rally and the pair that won it (from engine if available)."""
    best = None
    for p in points or []:
        if not p.get('valid', True):
            continue
        dur = p.get('duration_s')
        if dur is None and p.get('serve_t') is not None and p.get('dead_t') is not None:
            dur = float(p['dead_t']) - float(p['serve_t'])
        if dur is None or dur < 3.0:
            continue
        if best is None or dur > best['duration_s']:
            best = {'serve_t': p.get('serve_t'), 'duration_s': round(float(dur), 1), 'pair': p.get('won'), 'margin': 0.02}

    if best and best['pair'] not in (0, 1) and engine and best.get('serve_t') is not None:
        bt = float(best['serve_t'])
        eng_pts = [r for r in (engine.get('points') or []) if not r.get('unseen') and r.get('serve_t') is not None]
        if eng_pts:
            near = min(eng_pts, key=lambda r: abs(float(r['serve_t']) - bt))
            if abs(float(near['serve_t']) - bt) <= match_window_s and near.get('won') in (0, 1):
                best['pair'] = near['won']
    return best


def run_option2c(
    scores,
    engine=None,
    reader_rows=None,
    candidate_points=None,
    player_distances=None,
    player_zones=None,
    fastest_shots=None,
    pair_players=None,
    team_of=None,
    found_points=None,
    budget_usd=escalate.FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    escalate_cost=escalate.DEFAULT_ESCALATE_COST_USD,
    max_clips=8,
    max_seconds=120.0,
    max_replays=slowmo.MAX_REPLAYS_PER_REEL,
):
    """Run the complete Option 2C decision & reel-assembly bundle. Pure."""
    score_list = [scores] if isinstance(scores, str) else list(scores or [])
    n_found = found_points if found_points is not None else (
        len(candidate_points) if candidate_points is not None else (
            sum(1 for r in (engine or {}).get('points', []) if not r.get('unseen')) if engine else 0
        )
    )

    # 1. Honesty tier gate.
    tier = honest.tiers(score_list, n_found, engine=engine)

    # 2. Selective escalation plans under remaining budget cap (legacy full queue + Wave-1 decider queue).
    empty_plan = {
        'ok': False, 'budget_usd': round(float(budget_usd), 4),
        'already_spent_usd': round(float(already_spent_usd), 4),
        'remaining_usd': max(0.0, round(float(budget_usd) - float(already_spent_usd), 4)),
        'cost_per_point': round(float(escalate_cost), 4),
        'max_calls': 0, 'candidates': 0, 'selected': [], 'deferred': 0,
        'estimated_cost_usd': 0.0, 'fits_budget': True, 'weak_games': [],
    }
    esc_plan = (
        escalate.plan_escalations(
            engine,
            budget_usd=budget_usd,
            already_spent_usd=already_spent_usd,
            cost_per_point=escalate_cost,
        )
        if engine
        else dict(empty_plan)
    )
    decider_plan = (
        escalate.plan_decider_wave(
            engine,
            budget_usd=budget_usd,
            already_spent_usd=already_spent_usd,
            cost_per_point=escalate_cost,
        )
        if engine
        else dict(empty_plan, wave='deciders')
    )

    # 3. 4K camera-call extraction.
    camera_calls = escalate.find_camera_calls(engine, reader_rows or []) if engine else []

    # 4. Automated v8 rally selection (with camera calls automatically boosted).
    tagged_points = _attach_camera_call_tags(candidate_points or [], camera_calls)
    reel = rally_rank.select_reel_rallies(tagged_points, max_clips=max_clips, max_seconds=max_seconds)

    # 5. Match stats & 6-tile reel card (strict 10% margin + honesty tier enforcement).
    # Only include score-engine game stats when every game passes honest.tiers()['games']!
    eng_stats = stats.stats_of(engine) if (engine and tier.get('games')) else None
    longest = _longest_rally_from_points(reel['selected'] or tagged_points, engine=engine if tier.get('games') else None)
    stats_payload = movement.build_match_stats_payload(
        engine_stats=eng_stats,
        longest_rally=longest,
        player_distances=player_distances,
        fastest_shots=fastest_shots,
        pair_players=pair_players,
    )
    reel_card = movement.build_reel_stats_card(
        stats_payload['stats'],
        player_zones=player_zones,
        team_of=team_of,
    )

    # Strip per-point winner claims from selected clips unless honest.tiers()['winners'] permits them.
    allowed_winners = tier.get('winners') or {}
    honest_clips = []
    for clip in reel['selected']:
        c = dict(clip)
        st = c.get('serve_t')
        w_entry = allowed_winners.get(st)
        if w_entry is not None:
            c['won'] = w_entry[0]
            c['won_source'] = w_entry[1]
        else:
            c.pop('won', None)
        honest_clips.append(c)

    # 6. Native-60fps 2x slow-motion & 4K camera-call replay inserts inside the 200 s reel cap.
    slowmo_inputs = [
        {
            'start_t': c.get('start_t', 0.0),
            'end_t': c.get('end', c.get('end_t', 0.0)),
            'dead_t': c.get('dead_t'),
            'score': c.get('score'),
            'label': c.get('title') or '',
        }
        for c in honest_clips
    ]
    replays = slowmo.plan_v8_replay_inserts(
        slowmo_inputs,
        camera_calls=camera_calls,
        max_replays=max_replays,
    )

    return {
        'ready_for_score_box': bool(tier.get('games')),
        'honest_tiers': tier,
        'escalation_plan': esc_plan,
        'decider_plan': decider_plan,
        'camera_calls': camera_calls,
        'reel': {'selected': honest_clips, 'summary': reel['summary']},
        'replay_inserts': replays,
        'match_stats': stats_payload,
        'reel_card': reel_card,
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Run the end-to-end Option 2C full-reel & fast-reel orchestrator.')
    ap.add_argument('--score', required=True, help='Typed set score string, e.g. "6-3 6-4"')
    ap.add_argument('--engine', help='Optional score_engine.py output JSON')
    ap.add_argument('--reader', help='Optional point-end reader rows JSON')
    ap.add_argument('--points', help='Optional candidate reel points JSON')
    ap.add_argument('--budget', type=float, default=escalate.FULL_REEL_BUDGET_USD)
    ap.add_argument('--spent', type=float, default=0.0)
    ap.add_argument('--out', help='Optional output JSON path')
    args = ap.parse_args(argv)

    engine = json.load(open(args.engine)) if args.engine else None
    raw_r = json.load(open(args.reader)) if args.reader else []
    reader_rows = raw_r['points'] if isinstance(raw_r, dict) and 'points' in raw_r else raw_r
    raw_p = json.load(open(args.points)) if args.points else []
    cand_pts = raw_p['points'] if isinstance(raw_p, dict) and 'points' in raw_p else raw_p

    res = run_option2c(
        scores=[args.score],
        engine=engine,
        reader_rows=reader_rows,
        candidate_points=cand_pts,
        budget_usd=args.budget,
        already_spent_usd=args.spent,
    )
    text = json.dumps(res, indent=2)
    if args.out:
        with open(args.out, 'w') as fh:
            fh.write(text + '\n')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
