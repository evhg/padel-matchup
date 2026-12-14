"""Option 2C selective escalation planner and 4K camera-call extractor for the score engine.

usage: escalate.py plan <engine.json> [--budget 2.00] [--spent 0.0] [--cost 0.058] [--out plan.json]
       escalate.py camera-calls <engine.json> <reader.json> [--min-conf 0.85] [--out calls.json]

Implements two roadmap requirements (ROADMAP.md item 5, Option 2C and 3 December 2026 option 3):
  1. Selective escalation (`plan_escalations`, `merge_escalations`, `budget_summary`):
     Keeps full-reel point reading inside the owner's $2.00 budget cap by escalating ONLY the points
     that need stronger evidence after a cheap first pass + structural locks (END_SWAP, SERVE_ROT,
     serve side, typed set scores):
       - Priority 1 (`lock_misfit`): points in games flagged by END_SWAP or SERVE_ROT misfits.
       - Priority 2 (`weak_game_unsure`, `weak_game_flip`, `weak_game`): points inside games whose
         `game_margin` is below `WEAK_MARGIN` (0.5) or `GAME_SURE` (log(19) ~= 2.94), ordered by
         unsure first, then engine/reader flips, then lowest reader confidence.
       - Priority 3 (`side_misfit`): points where `side_fits` is False.
       - Priority 4 (`unsure_point`, `low_conf_flip`): remaining unsure points or low-confidence flips.
     Never escalates synthetic `unseen` points or human/narrated points with `confidence >= 1.0`.

  2. Camera calls (`find_camera_calls`):
     When the 4K rules reading is confident (`>= min_confidence`) and disagrees with either an explicit
     `played_as_winner` or the forced winner in a sure game from the players' typed set scores, emits a
     reel moment card ("The 4K camera says this ball bounced in.") while keeping the typed set scores.

Pure Python, standard library only.
"""
import argparse
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import honest

FULL_REEL_BUDGET_USD = 2.00
ROTEO_ESCALATE_COST_USD = 0.058     # measured Opus 4K point_reader.py cost/pt on Roteo
ANTHROPIC_ESCALATE_COST_USD = 0.36  # measured Opus 4K point_reader.py cost/pt on Anthropic direct (12 Dec 2026)
DEFAULT_ESCALATE_COST_USD = ROTEO_ESCALATE_COST_USD
NARRATION_COST_USD = 0.24           # measured Opus full-rally narration cost/pt
WEAK_MARGIN = 0.50                  # ROADMAP.md: weak game threshold (log units)
LOW_CONF_THRESHOLD = 0.70           # flip threshold when reader was unsure-leaning
CAMERA_CALL_MIN_CONF = 0.85         # minimum rules-reader confidence to surface a camera call
MATCH_WINDOW_S = 4.0                # serve_t matching tolerance (same as score_engine.py)


def default_cost_per_point(env=None):
    """Expected USD cost per 4K escalation read for the active primary Claude provider. Pure."""
    e = os.environ if env is None else env
    if e.get('ANTHROPIC_API_KEY'):
        return ANTHROPIC_ESCALATE_COST_USD
    return ROTEO_ESCALATE_COST_USD

_CAMERA_CALL_LINES = {
    'floor_in': 'The 4K camera says this ball bounced in.',
    'floor_out': 'The 4K camera says this ball bounced out.',
    'wall_direct': 'The 4K camera says this ball hit the glass before the bounce.',
    'net': 'The 4K camera says this ball caught the net.',
    'player': 'The 4K camera says this ball touched a player.',
}
_CAMERA_CALL_FALLBACK = 'The 4K camera calls this point the other way.'


def _game_key(row):
    """Identify which (set, game_index) a score_engine point row belongs to (1-based game index)."""
    s = int(row.get('set') or 1)
    before = row.get('before') or {}
    gm = before.get('games') or [0, 0]
    return (s, int(gm[0]) + int(gm[1]) + 1)


def _lock_misfits_by_game(engine):
    """Map (set, 1-based game_index) -> sorted list of lock misfit labels from engine['locks']."""
    out = {}
    for lk in engine.get('locks') or []:
        s = int(lk.get('set') or 1)
        for m in lk.get('end_swap_misfits') or []:
            g = int(m.get('game') or 0)
            if g > 0:
                out.setdefault((s, g), set()).add(f"end_swap:{m.get('kind', 'misfit')}")
        for m in lk.get('serve_rot_misfits') or []:
            g = int(m.get('game') or 0)
            if g > 0:
                out.setdefault((s, g), set()).add('serve_rot')
    return {k: sorted(v) for k, v in out.items()}


def _normalize_winner(val, pairs=None):
    """Normalize winner representation (0/1, 'A'/'B', or pair name) to 0 or 1, else None."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val if val in (0, 1) else None
    s = str(val).strip()
    if not s:
        return None
    low = s.lower()
    if low in ('0', 'a', 'pair_a', 'team_a'):
        return 0
    if low in ('1', 'b', 'pair_b', 'team_b'):
        return 1
    if pairs:
        for idx, name in enumerate(pairs):
            if name and low == str(name).strip().lower():
                return idx
    return None


def _pair_label(idx, pairs=None):
    if pairs and idx in (0, 1) and len(pairs) > idx and pairs[idx]:
        return str(pairs[idx])
    return 'A' if idx == 0 else 'B'


def plan_escalations(
    engine,
    budget_usd=FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    cost_per_point=DEFAULT_ESCALATE_COST_USD,
    game_sure=honest.GAME_SURE,
    weak_margin=WEAK_MARGIN,
    low_conf=LOW_CONF_THRESHOLD,
):
    """Select the highest-value points to escalate under the remaining budget cap.

    Returns a deterministic escalation plan dictionary. Pure.
    """
    budget = max(0.0, float(budget_usd))
    spent = max(0.0, float(already_spent_usd))
    remaining = max(0.0, round(budget - spent, 6))
    unit_cost = float(cost_per_point)
    if unit_cost <= 0:
        raise ValueError('cost_per_point must be > 0')
    max_calls = int(math.floor((remaining + 1e-9) / unit_cost))

    lock_map = _lock_misfits_by_game(engine)
    points = engine.get('points') or []

    # Collect per-game margins and lock misfits for reporting.
    game_info = {}
    for row in points:
        gk = _game_key(row)
        margin = row.get('game_margin')
        info = game_info.setdefault(gk, {'set': gk[0], 'game': gk[1], 'game_margin': margin, 'lock_misfits': lock_map.get(gk, [])})
        if margin is not None and (info['game_margin'] is None or margin < info['game_margin']):
            info['game_margin'] = margin

    weak_games = sorted(
        (
            info for info in game_info.values()
            if info['lock_misfits'] or (info['game_margin'] is not None and info['game_margin'] < game_sure)
        ),
        key=lambda x: (0 if x['lock_misfits'] else 1, x['game_margin'] if x['game_margin'] is not None else 999.0, x['set'], x['game']),
    )

    candidates = []
    seen_t = set()
    for row in points:
        if row.get('unseen') or row.get('serve_t') is None:
            continue
        serve_t = round(float(row['serve_t']), 3)
        if serve_t in seen_t:
            continue
        conf = row.get('confidence')
        conf_val = float(conf) if conf is not None else None
        # Human-verified or narrated truth (confidence == 1.0) never needs escalation.
        if conf_val is not None and conf_val >= 1.0:
            continue

        gk = _game_key(row)
        misfits = lock_map.get(gk, [])
        margin = row.get('game_margin')
        read_w = row.get('read')
        won = row.get('won')
        is_unsure = read_w is None
        is_flip = read_w is not None and won is not None and read_w != won
        side_bad = row.get('side_fits') is False
        is_very_weak = margin is not None and margin < weak_margin
        is_unsure_game = margin is not None and margin < game_sure

        reasons = []
        priority = None

        if misfits:
            reasons.extend(misfits)
            priority = 1
        if is_very_weak or is_unsure_game:
            if is_unsure:
                reasons.append('weak_game_unsure' if is_very_weak else 'unsure_game_unsure')
                priority = min(priority, 2) if priority is not None else 2
            elif is_flip:
                reasons.append('weak_game_flip' if is_very_weak else 'unsure_game_flip')
                priority = min(priority, 2) if priority is not None else 2
            elif is_very_weak:
                reasons.append('weak_game')
                priority = min(priority, 3) if priority is not None else 3
            elif conf_val is None or conf_val < low_conf:
                reasons.append('unsure_game_low_conf')
                priority = min(priority, 3) if priority is not None else 3
        if side_bad:
            reasons.append('side_misfit')
            priority = min(priority, 3) if priority is not None else 3
        if is_unsure and priority is None:
            reasons.append('unsure_point')
            priority = 4
        if is_flip and (conf_val is None or conf_val < low_conf) and priority is None:
            reasons.append('low_conf_flip')
            priority = 4

        if priority is None:
            continue

        seen_t.add(serve_t)
        candidates.append({
            'serve_t': serve_t,
            'dead_t': row.get('dead_t'),
            'set': gk[0],
            'game': gk[1],
            'priority': priority,
            'reasons': reasons,
            'game_margin': margin,
            'confidence': conf_val,
            'read': read_w,
            'won': won,
        })

    # Rank: priority asc, unsure before decided, lower game_margin first, lower confidence first, earlier serve_t.
    candidates.sort(
        key=lambda c: (
            c['priority'],
            0 if c['read'] is None else 1,
            c['game_margin'] if c['game_margin'] is not None else 999.0,
            c['confidence'] if c['confidence'] is not None else 0.0,
            c['serve_t'],
        )
    )

    selected = candidates[:max_calls]
    deferred = max(0, len(candidates) - len(selected))
    est_cost = round(len(selected) * unit_cost, 4)

    return {
        'ok': bool(engine.get('ok')),
        'budget_usd': round(budget, 4),
        'already_spent_usd': round(spent, 4),
        'remaining_usd': round(remaining, 4),
        'cost_per_point': round(unit_cost, 4),
        'max_calls': max_calls,
        'candidates': len(candidates),
        'selected': selected,
        'deferred': deferred,
        'estimated_cost_usd': est_cost,
        'fits_budget': deferred == 0,
        'weak_games': weak_games,
    }


def plan_decider_wave(
    engine,
    budget_usd=FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    cost_per_point=DEFAULT_ESCALATE_COST_USD,
    game_sure=honest.GAME_SURE,
    skip_min_conf=0.95,
    max_tb_points=3,
):
    """Wave-1 minimum-cost escalation plan: pick ONLY the game-winning last point of each weak game first.

    Why this cuts API spend 4x-6x on full 2-set and 3-set matches:
      In padel, the pair that wins a game MUST win its last point (`score_engine.ends_on_last`).
      One 4K `claude-opus-5-5` high-confidence read (`0.95`) on that single last point adds
      `log(0.95 / 0.05) = 2.944 >= honest.GAME_SURE (2.94)` to `game_margin` in ONE call ($0.058),
      instead of reading 6-8 points in the same weak game ($0.35-$0.46).
      For a weak tie-break (`rule == 'tb'` or `games == [6, 6]`), selects the last point plus up to
      `max_tb_points - 1` lowest-confidence points. If any game remains weak after Wave 1 + recount,
      Wave 2 falls back to `plan_escalations` inside the remaining budget. Pure.
    """
    budget = max(0.0, float(budget_usd))
    spent = max(0.0, float(already_spent_usd))
    remaining = max(0.0, round(budget - spent, 6))
    unit_cost = float(cost_per_point)
    if unit_cost <= 0:
        raise ValueError('cost_per_point must be > 0')
    max_calls = int(math.floor((remaining + 1e-9) / unit_cost))

    lock_map = _lock_misfits_by_game(engine)
    points = engine.get('points') or []

    # Group observed points in order by game key `(set, 1-based game)`.
    by_game = {}
    game_order = []
    for row in points:
        gk = _game_key(row)
        if gk not in by_game:
            by_game[gk] = {'rows': [], 'margin': row.get('game_margin'), 'is_tb': False}
            game_order.append(gk)
        g = by_game[gk]
        m = row.get('game_margin')
        if m is not None and (g['margin'] is None or m < g['margin']):
            g['margin'] = m
        before_gm = (row.get('before') or {}).get('games') or [0, 0]
        if row.get('rule') == 'tb' or list(before_gm) == [6, 6]:
            g['is_tb'] = True
        if not row.get('unseen') and row.get('serve_t') is not None:
            g['rows'].append(row)

    weak_games = []
    candidates = []
    seen_t = set()
    for gk in game_order:
        g = by_game[gk]
        misfits = lock_map.get(gk, [])
        margin = g['margin']
        is_weak = bool(misfits) or (margin is not None and margin < game_sure)
        if not is_weak or not g['rows']:
            continue
        weak_games.append({'set': gk[0], 'game': gk[1], 'game_margin': margin, 'lock_misfits': misfits})

        obs = g['rows']
        picks = []
        # Always consider the last observed point of the game (the game-winning decider).
        last_row = obs[-1]
        last_conf = float(last_row['confidence']) if last_row.get('confidence') is not None else None
        if last_row.get('vote_only') or last_conf is None or last_conf < float(skip_min_conf):
            picks.append((last_row, 'game_decider'))
        elif len(obs) >= 2:
            # Last point is already high-conf (>= 0.95) non-vote read; pick the weakest earlier point to break any remaining tie.
            earlier = [r for r in obs[:-1] if r.get('vote_only') or r.get('confidence') is None or float(r['confidence']) < float(skip_min_conf)]
            if earlier:
                weakest = min(earlier, key=lambda r: (0 if r.get('read') is None else (1 if r.get('vote_only') else 2), float(r['confidence']) if r.get('confidence') is not None else 0.0, float(r['serve_t'])))
                picks.append((weakest, 'weak_game_backup'))

        # Tie-breaks can benefit from up to `max_tb_points` reads in Wave 1.
        if g['is_tb'] and int(max_tb_points) > len(picks):
            picked_ts = {round(float(r['serve_t']), 3) for r, _ in picks}
            rest = [
                r for r in obs
                if round(float(r['serve_t']), 3) not in picked_ts
                and (r.get('vote_only') or r.get('confidence') is None or float(r['confidence']) < float(skip_min_conf))
            ]
            rest.sort(key=lambda r: (0 if r.get('read') is None else (1 if r.get('vote_only') else 2), float(r['confidence']) if r.get('confidence') is not None else 0.0, -float(r['serve_t'])))
            for r in rest[: int(max_tb_points) - len(picks)]:
                picks.append((r, 'tb_decider'))

        for row, tag in picks:
            st = round(float(row['serve_t']), 3)
            if st in seen_t:
                continue
            seen_t.add(st)
            conf = float(row['confidence']) if row.get('confidence') is not None else None
            reasons = list(misfits) + [tag]
            candidates.append({
                'serve_t': st,
                'dead_t': row.get('dead_t'),
                'set': gk[0],
                'game': gk[1],
                'priority': 1 if misfits else 2,
                'reasons': reasons,
                'is_game_last': row is last_row,
                'game_margin': margin,
                'confidence': conf,
                'read': row.get('read'),
                'won': row.get('won'),
            })

    candidates.sort(
        key=lambda c: (
            c['priority'],
            0 if c.get('is_game_last') else 1,
            c['game_margin'] if c['game_margin'] is not None else 999.0,
            c['confidence'] if c['confidence'] is not None else 0.0,
            c['serve_t'],
        )
    )
    selected = candidates[:max_calls]
    deferred = max(0, len(candidates) - len(selected))
    est_cost = round(len(selected) * unit_cost, 4)

    return {
        'ok': bool(engine.get('ok')),
        'wave': 'deciders',
        'budget_usd': round(budget, 4),
        'already_spent_usd': round(spent, 4),
        'remaining_usd': round(remaining, 4),
        'cost_per_point': round(unit_cost, 4),
        'max_calls': max_calls,
        'candidates': len(candidates),
        'selected': selected,
        'deferred': deferred,
        'estimated_cost_usd': est_cost,
        'fits_budget': deferred == 0,
        'weak_games': weak_games,
    }


def plan_round_robin_wave(
    engine,
    budget_usd=FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    cost_per_point=DEFAULT_ESCALATE_COST_USD,
    game_sure=honest.GAME_SURE,
    skip_min_conf=0.90,
    max_per_game=2,
):
    """Wave-2 round-robin planner: spreads escalation reads evenly across ALL remaining weak games.

    Round 0 selects the single highest-leverage unread point from EVERY weak game before Round 1 selects a
    second point from any game, avoiding starving later weak games under the `$2.00` total budget cap. Pure."""
    budget = max(0.0, float(budget_usd))
    spent = max(0.0, float(already_spent_usd))
    remaining = max(0.0, round(budget - spent, 6))
    unit_cost = float(cost_per_point)
    if unit_cost <= 0:
        raise ValueError('cost_per_point must be > 0')
    max_calls = int(math.floor((remaining + 1e-9) / unit_cost))

    lock_map = _lock_misfits_by_game(engine)
    points = engine.get('points') or []

    by_game = {}
    for row in points:
        gk = _game_key(row)
        info = by_game.setdefault(gk, {'set': gk[0], 'game': gk[1], 'margin': row.get('game_margin'), 'rows': []})
        m = row.get('game_margin')
        if m is not None and (info['margin'] is None or m < info['margin']):
            info['margin'] = m
        if not row.get('unseen') and row.get('serve_t') is not None:
            info['rows'].append(row)

    weak_games = []
    per_game_queues = {}
    for gk, info in by_game.items():
        misfits = lock_map.get(gk, [])
        margin = info['margin']
        if not (misfits or (margin is not None and margin < game_sure)):
            continue
        weak_games.append({'set': gk[0], 'game': gk[1], 'game_margin': margin, 'lock_misfits': misfits})
        q = []
        for row in info['rows']:
            conf = float(row['confidence']) if row.get('confidence') is not None else None
            read_w = row.get('read')
            won = row.get('won')
            is_unsure = read_w is None
            is_flip = (read_w is not None and won is not None and read_w != won)
            eff_skip = max(float(skip_min_conf), 0.95) if is_flip else float(skip_min_conf)
            if conf is not None and conf >= eff_skip:
                continue
            q.append({
                'serve_t': round(float(row['serve_t']), 3),
                'dead_t': row.get('dead_t'),
                'set': gk[0],
                'game': gk[1],
                'priority': 1 if misfits else (2 if (is_unsure or is_flip) else 3),
                'reasons': list(misfits) + ['unsure' if is_unsure else ('flip' if is_flip else 'low_conf')],
                'game_margin': margin,
                'confidence': conf,
                'read': read_w,
                'won': won,
            })
        q.sort(key=lambda c: (0 if c['read'] is None else (1 if c['read'] != c['won'] else 2),
                            c['confidence'] if c['confidence'] is not None else 0.0,
                            -c['serve_t']))
        if q:
            per_game_queues[gk] = q[: int(max_per_game)]

    weak_games.sort(key=lambda x: (0 if x['lock_misfits'] else 1, x['game_margin'] if x['game_margin'] is not None else 999.0, x['set'], x['game']))

    candidates = []
    seen_t = set()
    for rnd in range(int(max_per_game)):
        for wg in weak_games:
            gk = (wg['set'], wg['game'])
            q = per_game_queues.get(gk) or []
            if rnd < len(q):
                c = q[rnd]
                if c['serve_t'] not in seen_t:
                    seen_t.add(c['serve_t'])
                    candidates.append(c)

    selected = candidates[:max_calls]
    deferred = max(0, len(candidates) - len(selected))
    est_cost = round(len(selected) * unit_cost, 4)
    return {
        'ok': bool(engine.get('ok')),
        'wave': 'round_robin',
        'budget_usd': round(budget, 4),
        'already_spent_usd': round(spent, 4),
        'remaining_usd': round(remaining, 4),
        'cost_per_point': round(unit_cost, 4),
        'max_calls': max_calls,
        'candidates': len(candidates),
        'selected': selected,
        'deferred': deferred,
        'estimated_cost_usd': est_cost,
        'fits_budget': deferred == 0,
        'weak_games': weak_games,
    }


def plan_bottleneck_batch(
    engine,
    budget_usd=FULL_REEL_BUDGET_USD,
    already_spent_usd=0.0,
    cost_per_point=DEFAULT_ESCALATE_COST_USD,
    game_sure=honest.GAME_SURE,
    skip_min_conf=0.90,
    batch_size=4,
    max_per_game=2,
    margin_band=0.50,
):
    """Bottleneck-first micro-batch planner for adaptive recount loops.

    In `score_engine.solve_set`, every game margin on Team A is coupled to the weakest game on Team B
    (`margin(i) = delta(i) + min_{j in B} delta(j)`). One weak game on Team B drags down every Team A game.
    This planner targets the lowest-margin bottleneck games first (putting the team with fewer weak games
    at the front) and picks the highest-leverage unread points (mismatches/flips, unsure reads, deciders)
    up to `batch_size` (default 4, matching 4 parallel Modal containers) so `score_engine.py` recounts
    immediately after every small batch. Pure."""
    budget = max(0.0, float(budget_usd))
    spent = max(0.0, float(already_spent_usd))
    remaining = max(0.0, round(budget - spent, 6))
    unit_cost = float(cost_per_point)
    if unit_cost <= 0:
        raise ValueError('cost_per_point must be > 0')
    max_calls = int(math.floor((remaining + 1e-9) / unit_cost))
    cap = min(max(1, int(batch_size)), max_calls)

    lock_map = _lock_misfits_by_game(engine)
    points = engine.get('points') or []

    by_game = {}
    for row in points:
        gk = _game_key(row)
        info = by_game.setdefault(gk, {'set': gk[0], 'game': gk[1], 'margin': row.get('game_margin'), 'winner': None, 'rows': []})
        m = row.get('game_margin')
        if m is not None and (info['margin'] is None or m < info['margin']):
            info['margin'] = m
        if row.get('won') in (0, 1):
            info['winner'] = int(row['won'])
        if not row.get('unseen') and row.get('serve_t') is not None:
            info['rows'].append(row)

    weak_games = []
    per_game_queues = {}
    for gk, info in by_game.items():
        misfits = lock_map.get(gk, [])
        margin = info['margin']
        if not (misfits or (margin is not None and margin < game_sure)):
            continue
        rows_g = info['rows']
        last_t = max((float(r['serve_t']) for r in rows_g), default=None)
        weak_games.append({
            'set': gk[0],
            'game': gk[1],
            'winner': info['winner'],
            'game_margin': margin,
            'lock_misfits': misfits,
        })
        q = []
        for row in rows_g:
            conf = float(row['confidence']) if row.get('confidence') is not None else None
            read_w = row.get('read')
            won = row.get('won')
            is_flip = (read_w is not None and won is not None and read_w != won)
            is_unsure = (read_w is None)
            eff_skip = max(float(skip_min_conf), 0.95) if is_flip else float(skip_min_conf)
            if conf is not None and conf >= eff_skip:
                continue
            st_f = float(row['serve_t'])
            is_last = (last_t is not None and abs(st_f - last_t) < 1e-6)
            rank = 0 if is_flip else (1 if is_unsure else (2 if is_last else 3))
            q.append({
                'serve_t': round(st_f, 3),
                'dead_t': row.get('dead_t'),
                'set': gk[0],
                'game': gk[1],
                'priority': 1 if (misfits or is_flip) else (2 if (is_unsure or is_last) else 3),
                'reasons': list(misfits) + ['flip' if is_flip else ('unsure' if is_unsure else ('decider' if is_last else 'low_conf'))],
                'game_margin': margin,
                'confidence': conf,
                'read': read_w,
                'won': won,
                '_rank': rank,
            })
        q.sort(key=lambda c: (c['_rank'], c['confidence'] if c['confidence'] is not None else 0.0, -c['serve_t']))
        if q:
            per_game_queues[gk] = [{k: v for k, v in item.items() if k != '_rank'} for item in q[: int(max_per_game)]]

    # Count weak games per (set, winner): fixing a team with only 1 weak game lifts every weak game on the other team!
    team_weak_counts = {}
    min_margin_by_set = {}
    for wg in weak_games:
        twk = (wg['set'], wg['winner'])
        team_weak_counts[twk] = team_weak_counts.get(twk, 0) + 1
        m = wg['game_margin']
        if m is not None:
            cur = min_margin_by_set.get(wg['set'])
            if cur is None or m < cur:
                min_margin_by_set[wg['set']] = m

    def _is_bottleneck(wg):
        if wg['lock_misfits']:
            return True
        m = wg['game_margin']
        ms = min_margin_by_set.get(wg['set'])
        return m is not None and ms is not None and m <= ms + float(margin_band) + 1e-9

    def _game_sort_key(wg):
        m = wg['game_margin'] if wg['game_margin'] is not None else 999.0
        tw_cnt = team_weak_counts.get((wg['set'], wg['winner']), 99)
        return (0 if wg['lock_misfits'] else 1, round(m, 3), tw_cnt, wg['set'], wg['game'])

    bottlenecks = sorted([wg for wg in weak_games if _is_bottleneck(wg)], key=_game_sort_key)
    rest = sorted([wg for wg in weak_games if not _is_bottleneck(wg)], key=_game_sort_key)

    candidates = []
    seen_t = set()
    for group in (bottlenecks, rest):
        for rnd in range(int(max_per_game)):
            for wg in group:
                gk = (wg['set'], wg['game'])
                q = per_game_queues.get(gk) or []
                if rnd < len(q):
                    c = q[rnd]
                    if c['serve_t'] not in seen_t:
                        seen_t.add(c['serve_t'])
                        candidates.append(c)

    selected = candidates[:cap]
    deferred = max(0, len(candidates) - len(selected))
    est_cost = round(len(selected) * unit_cost, 4)
    return {
        'ok': bool(engine.get('ok')),
        'wave': 'bottleneck',
        'budget_usd': round(budget, 4),
        'already_spent_usd': round(spent, 4),
        'remaining_usd': round(remaining, 4),
        'cost_per_point': round(unit_cost, 4),
        'max_calls': max_calls,
        'batch_size': int(batch_size),
        'candidates': len(candidates),
        'selected': selected,
        'deferred': deferred,
        'estimated_cost_usd': est_cost,
        'fits_budget': len(selected) <= max_calls,
        'weak_games': weak_games,
        'bottleneck_games': bottlenecks,
    }


def _provider_family(provider):
    p = str(provider or '').strip().lower()
    if any(tok in p for tok in ('anthropic', 'roteo', 'claude', 'opus')):
        return 'claude'
    if 'gemini' in p:
        return 'gemini'
    return p


def is_no_play_read(row):
    """True when a 4K reader explicitly flagged a candidate as not a real point (`no_play` / `last='none'`). Pure."""
    if not isinstance(row, dict):
        return False
    if row.get('no_play') is True:
        return True
    touch = str(row.get('first_touch') or row.get('touch') or '').strip().lower()
    last = str(row.get('last') or row.get('last_team') or '').strip().lower()
    return touch == 'no_play' or last == 'none'


def merge_escalations(base_points, escalated_rows, match_window_s=MATCH_WINDOW_S, allow_demote=False):
    """Merge second-pass escalated reader answers into base points.json rows (returns new list).

    Matches each escalated row to the nearest base point within `match_window_s` on `serve_t`.
    - Verified `no_play` rows (`no_play_verified=True`, or 1 Opus/Claude `no_play` read — never 1 Gemini read alone,
      per Step AH15b-c) drop the false pass-1 point cleanly (`dropped_no_play`).
    - Overrides `winner` and `confidence` when the escalated row decided a winner (`winner` not None)
      and has higher confidence than the base row (or base had no winner).
    - When `allow_demote=True` (explicit targeted re-reads), a clean `sure == 'low'` answer clears a stale
      overconfident row to `winner=None, confidence=None` instead of keeping the outdated guess. Pure.
    """
    merged = [dict(p) for p in base_points]
    dropped_idxs = set()
    applied = 0
    demoted = 0
    dropped_no_play = 0
    unmatched = []

    for esc in escalated_rows:
        et = esc.get('serve_t')
        if et is None:
            continue
        et = float(et)
        best_idx = None
        best_dt = match_window_s + 1.0
        for i, bp in enumerate(merged):
            if i in dropped_idxs:
                continue
            bt = bp.get('serve_t')
            if bt is None:
                continue
            dt = abs(float(bt) - et)
            if dt <= match_window_s and dt < best_dt:
                best_dt = dt
                best_idx = i
        if best_idx is None:
            unmatched.append(et)
            continue

        # Verified no_play drop: 1 Opus/Claude read or 2 independent providers (never 1 Gemini read alone).
        verified_no_play = bool(esc.get('no_play_verified')) or (
            is_no_play_read(esc) and _provider_family(esc.get('provider')) == 'claude' and '+' not in str(esc.get('provider') or '')
        )
        if verified_no_play and esc.get('winner') is None:
            dropped_idxs.add(best_idx)
            dropped_no_play += 1
            continue

        bp = merged[best_idx]
        esc_w = esc.get('winner')
        esc_conf = float(esc['confidence']) if esc.get('confidence') is not None else None
        base_w = bp.get('winner')
        base_conf = float(bp['confidence']) if bp.get('confidence') is not None else 0.0

        # Apply when escalated decided a winner and either base was unsure, base was $0 vote-only,
        # base was not yet escalated and escalated comes from a real 4K provider, or escalated is >= confident.
        base_vote_only = (
            not bp.get('escalated')
            and base_conf < 1.0
            and (str(bp.get('source') or '').strip().lower() == 'pass1_votes' or bool(bp.get('votes')))
        )
        esc_providers = {p.strip() for p in str(esc.get('provider') or '').lower().split('+') if p.strip()}
        esc_is_4k_provider = bool(esc_providers & {'anthropic', 'roteo', 'gemini'})
        should_apply = esc_w is not None and (
            base_w is None
            or base_vote_only
            or (esc_is_4k_provider and not bp.get('escalated') and base_conf < 1.0)
            or esc_conf is None
            or esc_conf >= base_conf
        )
        if should_apply:
            bp['first_pass_winner'] = base_w
            bp['first_pass_confidence'] = bp.get('confidence')
            bp['winner'] = esc_w
            if esc_conf is not None:
                bp['confidence'] = esc_conf
            bp['escalated'] = True
            bp['source'] = '4k_read'
            bp.pop('demoted_low', None)
            bp.pop('disputed', None)
            for k in ('first_touch', 'returned', 'last_team', 'played_as_winner', 'rules_winner', 'model'):
                if k in esc and esc[k] is not None:
                    bp[k] = esc[k]
            applied += 1
        elif esc.get('disputed') and esc_w is None and base_conf < 1.0:
            bp['first_pass_winner'] = base_w
            bp['first_pass_confidence'] = bp.get('confidence')
            bp['winner'] = None
            bp['confidence'] = None
            bp['escalated'] = False
            bp['disputed'] = True
            demoted += 1
        elif allow_demote and bp.get('escalated') and esc_w is None and esc.get('sure') == 'low' and esc.get('provider') and not esc.get('failures'):
            bp['first_pass_winner'] = base_w
            bp['first_pass_confidence'] = bp.get('confidence')
            bp['winner'] = None
            bp['confidence'] = None
            bp['escalated'] = False
            bp['demoted_low'] = True
            demoted += 1

    kept_points = [p for i, p in enumerate(merged) if i not in dropped_idxs]
    return {
        'points': kept_points,
        'applied': applied,
        'demoted': demoted,
        'dropped_no_play': dropped_no_play,
        'unmatched': unmatched,
    }


_UNSEEN_CONTACT_RE = re.compile(
    r'\b('
    r'not\s+(?:clearly\s+|directly\s+)?(?:seen|visible)|'
    r'(?:did\s+not|didn\'t|cannot|can\'t|could\s+not|couldn\'t)\s+(?:clearly\s+)?see|'
    r'hard\s+to\s+see|never\s+seen|unseen|out\s+of\s+frame|'
    r'body\s+language|presumed|assumed|inferred'
    r')\b',
    re.IGNORECASE,
)


def admits_unseen_contact(why):
    """True when a reader's `why` explanation admits the decisive contact was not seen. Pure."""
    return bool(_UNSEEN_CONTACT_RE.search(str(why or '')))


def combine_independent_reads(
    rows_a,
    rows_b,
    match_window_s=MATCH_WINDOW_S,
    max_conf=0.95,
    touch_mismatch_cap=0.92,
    unseen_cap=0.90,
    both_cap=0.78,
):
    """Combine two independent 4K provider read lists (e.g. Gemini + Opus) by Bayesian log-odds.

    - Same point, BOTH decided and AGREE across distinct model families (e.g. gemini vs claude), WITH
      causal agreement (matching `first_touch` when both provide one) and NEITHER `why` admitting an
      unseen contact: sums independent log-odds (`logit(c1) + logit(c2)`), capped at `max_conf` (0.95,
      log-odds 2.944 >= `GAME_SURE` 2.94).
    - Same winner across distinct families with a SINGLE caveat (still capped below `GAME_SURE` 2.94 so
      one imperfect agreement can never force a sure game alone, but combines cleanly with other points):
        * `touch_mismatch` alone (both saw the end, named different touches, e.g. Step AC n=9, n=22):
          Bayesian sum capped at `touch_mismatch_cap` (0.92, log-odds 2.44 < 2.94).
        * `unseen_contact` alone (same touch, one `why` admits unseen detail, e.g. Step AC n=27):
          Bayesian sum capped at `unseen_cap` (0.90, log-odds 2.20 < 2.94).
    - BOTH `touch_mismatch` AND `unseen_contact` (Step AB1/AC n=4 correlated wrong-guess mode):
      zero boost — capped at `min(ca, cb, both_cap)` (0.78, log-odds 1.27).
    - Same point, BOTH decided and DISAGREE: marks `winner=None, confidence=None, disputed=True` so neither
      provider's hallucination survives.
    - Verified `no_play`: marks `no_play=True, no_play_verified=True` when 1 Opus/Claude read flags `no_play`
      OR when 2 distinct providers both flag `no_play` (never 1 Gemini read alone).
    - Same model family (e.g. Anthropic direct + Roteo relay) or single provider only: keeps the single
      provider's calibrated confidence without double-counting.
    Pure.
    """
    def _logit(p):
        p_c = min(0.99, max(0.501, float(p)))
        return math.log(p_c / (1.0 - p_c))

    def _norm_w(r):
        return _normalize_winner(r.get('winner'))

    def _family(provider):
        return _provider_family(provider)

    out = []
    used_b = set()
    agreed = 0
    capped = 0
    disputed = 0
    single = 0
    no_play_verified_n = 0

    b_list = [dict(r) for r in (rows_b or []) if isinstance(r, dict) and r.get('serve_t') is not None]
    for ra in (rows_a or []):
        if not isinstance(ra, dict) or ra.get('serve_t') is None:
            continue
        ta = float(ra['serve_t'])
        best_j = None
        best_dt = float(match_window_s) + 1.0
        for j, rb in enumerate(b_list):
            if j in used_b:
                continue
            dt = abs(float(rb['serve_t']) - ta)
            if dt <= float(match_window_s) and dt < best_dt:
                best_dt = dt
                best_j = j
        if best_j is None:
            row_a = dict(ra)
            if is_no_play_read(row_a) and _family(row_a.get('provider')) == 'claude':
                row_a.update(winner=None, confidence=None, no_play=True, no_play_verified=True)
                no_play_verified_n += 1
            elif _norm_w(row_a) is not None:
                single += 1
            out.append(row_a)
            continue

        used_b.add(best_j)
        rb = b_list[best_j]
        wa, wb = _norm_w(ra), _norm_w(rb)
        ca = float(ra['confidence']) if ra.get('confidence') is not None else None
        cb = float(rb['confidence']) if rb.get('confidence') is not None else None
        pa = str(ra.get('provider') or 'a')
        pb = str(rb.get('provider') or 'b')
        fa, fb = _family(pa), _family(pb)
        independent = fa != fb

        np_a, np_b = is_no_play_read(ra), is_no_play_read(rb)
        if (np_a and np_b and independent) or (np_a and fa == 'claude' and wb is None) or (np_b and fb == 'claude' and wa is None):
            row = dict(rb if (np_b and fb == 'claude') else ra)
            row.update(winner=None, confidence=None, provider=f'{pa}+{pb}', no_play=True, no_play_verified=True)
            out.append(row)
            no_play_verified_n += 1
            continue

        if wa is not None and wb is not None:
            if wa == wb and ca is not None and cb is not None and independent:
                ta_touch = str(ra.get('first_touch') or '').strip().lower()
                tb_touch = str(rb.get('first_touch') or '').strip().lower()
                touch_mismatch = bool(ta_touch and tb_touch and ta_touch != tb_touch)
                unseen = admits_unseen_contact(ra.get('why')) or admits_unseen_contact(rb.get('why'))
                raw_comb = 1.0 / (1.0 + math.exp(-(_logit(ca) + _logit(cb))))
                if touch_mismatch and unseen:
                    cap_val = min(ca, cb, float(both_cap))
                    row = dict(ra)
                    row.update(
                        winner=wa,
                        confidence=round(cap_val, 3),
                        provider=f'{pa}+{pb}',
                        independent_agreement=False,
                        agreement_capped_reason='touch_mismatch+unseen_contact',
                    )
                    out.append(row)
                    capped += 1
                elif touch_mismatch or unseen:
                    reason = 'touch_mismatch' if touch_mismatch else 'unseen_contact'
                    limit = float(touch_mismatch_cap) if touch_mismatch else float(unseen_cap)
                    row = dict(ra)
                    row.update(
                        winner=wa,
                        confidence=round(min(limit, raw_comb), 3),
                        provider=f'{pa}+{pb}',
                        independent_agreement=False,
                        agreement_capped_reason=reason,
                    )
                    out.append(row)
                    capped += 1
                else:
                    comb = round(min(float(max_conf), raw_comb), 3)
                    row = dict(ra)
                    row.update(
                        winner=wa,
                        confidence=comb,
                        provider=f'{pa}+{pb}',
                        independent_agreement=True,
                    )
                    out.append(row)
                    agreed += 1
            elif wa != wb:
                row = dict(ra)
                row.update(
                    winner=None,
                    confidence=None,
                    provider=f'{pa}+{pb}',
                    disputed=True,
                    sure='low',
                )
                out.append(row)
                disputed += 1
            else:
                single += 1
                out.append(dict(ra if (ca or 0.0) >= (cb or 0.0) else rb))
        elif wa is not None:
            single += 1
            out.append(dict(ra))
        elif wb is not None:
            single += 1
            out.append(dict(rb))
        else:
            out.append(dict(ra))

    for j, rb in enumerate(b_list):
        if j not in used_b:
            row_b = dict(rb)
            if is_no_play_read(row_b) and _family(row_b.get('provider')) == 'claude':
                row_b.update(winner=None, confidence=None, no_play=True, no_play_verified=True)
                no_play_verified_n += 1
            elif _norm_w(row_b) is not None:
                single += 1
            out.append(row_b)

    out.sort(key=lambda r: float(r['serve_t']))
    return {
        'rows': out,
        'agreed': agreed,
        'capped': capped,
        'disputed': disputed,
        'single': single,
        'no_play_verified': no_play_verified_n,
    }


def plan_hybrid_verify_wave(
    engine,
    gemini_rows,
    opus_rows=None,
    budget_usd=2.50,
    already_spent_usd=0.0,
    cost_per_point=None,
    max_per_game=2,
    match_window_s=MATCH_WINDOW_S,
    game_sure=honest.GAME_SURE,
):
    """Select the highest-leverage Opus verification points after a Gemini 4K sweep.

    In each weak game (`game_margin < GAME_SURE` or lock misfit), skips points already read by Opus
    (without failure) or already proven (`confidence >= 0.95`), and prioritizes:
      0. Gemini `high` with seen-contact `why` (1 agreeing Opus read -> 0.95 -> `2.944 >= GAME_SURE`,
         proving the game in 1 read; 1 disagreeing read disputes & clears a Gemini hallucination)
      1. Gemini `medium` with seen-contact `why`
      2. Other Gemini-decided points (decider/last point of game first)
      3. Gemini-unsure points (decider/last point of game first)

    Round-robins across weak games (lowest-margin bottleneck games and solo-weak teams first) so the
    minimum number of Opus calls unlocks the maximum number of sure games (and triggers N-1 arithmetic
    forcing on the final weak game of each set). Pure.
    """
    budget = max(0.0, float(budget_usd))
    spent = max(0.0, float(already_spent_usd))
    remaining = max(0.0, round(budget - spent, 6))
    unit_cost = float(cost_per_point) if cost_per_point is not None else default_cost_per_point()
    if unit_cost <= 0:
        raise ValueError('cost_per_point must be > 0')
    max_calls = int(math.floor((remaining + 1e-9) / unit_cost))

    def _match_row(rows_list, t):
        best = None
        best_dt = float(match_window_s) + 1.0
        for r in (rows_list or []):
            if not isinstance(r, dict) or r.get('serve_t') is None:
                continue
            dt = abs(float(r['serve_t']) - float(t))
            if dt <= float(match_window_s) and dt < best_dt:
                best_dt = dt
                best = r
        return best

    lock_map = _lock_misfits_by_game(engine)
    by_game = {}
    for row in (engine.get('points') or []):
        gk = _game_key(row)
        info = by_game.setdefault(gk, {'set': gk[0], 'game': gk[1], 'margin': row.get('game_margin'), 'winner': None, 'rows': []})
        m = row.get('game_margin')
        if m is not None and (info['margin'] is None or m < info['margin']):
            info['margin'] = m
        if row.get('won') in (0, 1):
            info['winner'] = int(row['won'])
        if not row.get('unseen') and row.get('serve_t') is not None:
            info['rows'].append(row)

    weak_games = []
    per_game_queues = {}
    for gk, info in by_game.items():
        misfits = lock_map.get(gk, [])
        # A skipped changeover after Game 1 of Set 2+ (common right after a set-break end swap) cannot be fixed by
        # point-winner reads; don't force an already-sure game to waste paid Opus verification calls on it.
        hard_misfits = [m for m in misfits if not (gk[0] >= 2 and gk[1] == 1 and m == 'end_swap:same_end_after_odd')]
        margin = info['margin']
        if not (hard_misfits or (margin is not None and margin < float(game_sure))):
            continue
        rows_g = info['rows']
        last_t = max((float(r['serve_t']) for r in rows_g), default=None)
        weak_games.append({
            'set': gk[0],
            'game': gk[1],
            'winner': info['winner'],
            'game_margin': margin,
            'lock_misfits': hard_misfits,
        })
        q = []
        for row in rows_g:
            st_f = float(row['serve_t'])
            conf = float(row['confidence']) if row.get('confidence') is not None else None
            if conf is not None and conf >= 0.95:
                continue
            op = _match_row(opus_rows, st_f)
            if op is not None and not op.get('failures'):
                continue
            gm = _match_row(gemini_rows, st_f)
            gw = _normalize_winner(gm.get('winner')) if gm else None
            gsure = str((gm or {}).get('sure') or '').strip().lower()
            g_unseen = admits_unseen_contact((gm or {}).get('why'))
            is_last = (last_t is not None and abs(st_f - last_t) < 1e-6)
            if gw is not None and gsure == 'high' and not g_unseen:
                rank, why_tag = 0, 'gemini_high_verify'
            elif gw is not None and gsure == 'medium' and not g_unseen:
                rank, why_tag = 1, 'gemini_med_verify'
            elif gw is not None:
                rank, why_tag = 2, 'gemini_decided_verify'
            else:
                rank, why_tag = 3, 'gemini_unsure_decider' if is_last else 'gemini_unsure_fill'
            supports_winner = (gw is not None and info['winner'] in (0, 1) and gw == info['winner'])
            opposes_winner = (gw is not None and info['winner'] in (0, 1) and gw != info['winner'])
            # Never waste paid Opus verification confirming a non-decider point Gemini ALREADY gave to the game loser:
            # confirming a loser point lowers the game's margin (proven on Set 2 G3 t=3451.2 in Step AH15b: 1.88 -> 0.94).
            # Keep opposes_winner ONLY on the decider (last point), which MUST belong to the game winner.
            if opposes_winner and not is_last:
                continue
            if len(rows_g) >= 5:
                # Step AH15b-c $0 simulation proved confirming an already-decided Gemini high/medium point on a 5+ pt
                # game adds +0 sure games, while flipping an `unsure` point adds +1: read ALL unsure points first
                # (unsure decider -> other unsure points), only falling back to decided decider/non-decider if none left.
                if is_last and gw is None:
                    lev = 0
                elif gw is None:
                    lev = 1
                elif is_last:
                    lev = 2
                else:
                    lev = 3
            else:
                # On 4-point (4-0) games every point is equally un-bypassable: pick highest-confidence winner read first.
                lev = 0 if (supports_winner or is_last) else 1
            q.append({
                'serve_t': round(st_f, 3),
                'dead_t': row.get('dead_t'),
                'set': gk[0],
                'game': gk[1],
                'priority': 1 if (rank <= 1 or is_last) else 2,
                'reasons': list(misfits) + [why_tag] + (['decider'] if is_last else []),
                'game_margin': margin,
                'gemini_winner': gw,
                'gemini_sure': gsure or None,
                '_lev': lev,
                '_rank': rank,
                '_last': 0 if is_last else 1,
            })
        q.sort(key=lambda c: (c['_lev'], c['_rank'], c['_last'], -c['serve_t']))
        if q:
            per_game_queues[gk] = [{k: v for k, v in item.items() if not k.startswith('_')} for item in q[: max(1, int(max_per_game))]]

    team_weak_counts = {}
    for wg in weak_games:
        twk = (wg['set'], wg['winner'])
        team_weak_counts[twk] = team_weak_counts.get(twk, 0) + 1

    ordered_games = sorted(
        weak_games,
        key=lambda wg: (
            0 if wg['lock_misfits'] else 1,
            team_weak_counts.get((wg['set'], wg['winner']), 99),
            round(wg['game_margin'], 3) if wg['game_margin'] is not None else 999.0,
            wg['set'],
            wg['game'],
        ),
    )

    candidates = []
    seen_t = set()
    for rnd in range(max(1, int(max_per_game))):
        for wg in ordered_games:
            gk = (wg['set'], wg['game'])
            q = per_game_queues.get(gk) or []
            if rnd < len(q):
                c = q[rnd]
                if c['serve_t'] not in seen_t:
                    seen_t.add(c['serve_t'])
                    candidates.append(c)

    selected = candidates[:max_calls]
    deferred = max(0, len(candidates) - len(selected))
    est_cost = round(len(selected) * unit_cost, 4)
    return {
        'ok': bool(engine.get('ok')),
        'wave': 'hybrid_verify',
        'budget_usd': round(budget, 4),
        'already_spent_usd': round(spent, 4),
        'remaining_usd': round(remaining, 4),
        'cost_per_point': round(unit_cost, 4),
        'max_calls': max_calls,
        'candidates': len(candidates),
        'selected': selected,
        'deferred': deferred,
        'estimated_cost_usd': est_cost,
        'fits_budget': len(selected) <= max_calls,
        'weak_games': ordered_games,
    }


def budget_summary(total_points, first_pass_cost_per_pt, escalate_rate, escalate_cost_per_pt=DEFAULT_ESCALATE_COST_USD, total_cap=FULL_REEL_BUDGET_USD):
    """Project full-match cost for a two-tier Option 2C pipeline against the $2.00 cap. Pure."""
    n = max(0, int(total_points))
    rate = min(1.0, max(0.0, float(escalate_rate)))
    esc_pts = int(round(n * rate))
    first_usd = round(n * float(first_pass_cost_per_pt), 4)
    esc_usd = round(esc_pts * float(escalate_cost_per_pt), 4)
    total_usd = round(first_usd + esc_usd, 4)
    cap = float(total_cap)
    return {
        'total_points': n,
        'escalated_points': esc_pts,
        'first_pass_usd': first_usd,
        'escalation_usd': esc_usd,
        'total_usd': total_usd,
        'cap_usd': round(cap, 4),
        'under_cap': total_usd <= cap + 1e-9,
        'headroom_usd': round(cap - total_usd, 4),
    }


def camera_call_headline(first_touch=None):
    """Return the plain-English camera-call headline for a rules touch."""
    return _CAMERA_CALL_LINES.get(first_touch, _CAMERA_CALL_FALLBACK)


def find_camera_calls(engine, reader_rows, pairs=None, min_confidence=CAMERA_CALL_MIN_CONF, game_sure=honest.GAME_SURE, match_window_s=MATCH_WINDOW_S):
    """Extract 'camera call' reel moments where confident 4K rules disagree with what was played.

    Owner decision (3 December 2026, option 3): keep the players' typed set scores, and turn each point
    where the 4K picture's rules disagree with the played call into a camera-call moment card. Pure.
    """
    pair_names = pairs or engine.get('pairs') or ['A', 'B']
    engine_pts = [r for r in (engine.get('points') or []) if not r.get('unseen') and r.get('serve_t') is not None]
    calls = []

    for row in reader_rows or []:
        rt = row.get('serve_t')
        if rt is None:
            continue
        rt = float(rt)
        conf = row.get('confidence')
        conf_val = float(conf) if conf is not None else 0.0
        if conf_val < float(min_confidence):
            continue

        rules_w = _normalize_winner(row.get('rules_winner') if row.get('rules_winner') is not None else row.get('winner'), pair_names)
        if rules_w is None:
            continue

        # Match nearest engine point within tolerance.
        eng = None
        best_dt = match_window_s + 1.0
        for ep in engine_pts:
            dt = abs(float(ep['serve_t']) - rt)
            if dt <= match_window_s and dt < best_dt:
                best_dt = dt
                eng = ep

        explicit_played = _normalize_winner(row.get('played_as_winner'), pair_names)
        played_w = None
        source = None

        if explicit_played is not None and explicit_played != rules_w:
            played_w = explicit_played
            source = 'played_as'
        elif eng is not None and eng.get('won') in (0, 1) and eng['won'] != rules_w:
            margin = eng.get('game_margin')
            if margin is None or margin >= game_sure:
                played_w = eng['won']
                source = 'typed_score'

        if played_w is None:
            continue

        first_touch = row.get('first_touch')
        rules_label = _pair_label(rules_w, pair_names)
        played_label = _pair_label(played_w, pair_names)
        calls.append({
            'serve_t': round(rt, 3),
            'dead_t': row.get('dead_t') if row.get('dead_t') is not None else (eng.get('dead_t') if eng else None),
            'set': int(eng.get('set') or row.get('set') or 1) if eng else int(row.get('set') or 1),
            'score_before': eng.get('before') if eng else None,
            'rules_winner': rules_w,
            'played_winner': played_w,
            'rules_pair': rules_label,
            'played_pair': played_label,
            'confidence': round(conf_val, 3),
            'first_touch': first_touch,
            'source': source,
            'headline': camera_call_headline(first_touch),
            'subtitle': f"Point played as {played_label}; 4K rules point to {rules_label}.",
        })

    calls.sort(key=lambda c: c['serve_t'])
    return calls


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Option 2C selective escalation planner and 4K camera-call extractor.')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_plan = sub.add_parser('plan', help='Plan selective escalations from score_engine.py output')
    p_plan.add_argument('engine_json', help='Path to score_engine.py output JSON')
    p_plan.add_argument('--budget', type=float, default=FULL_REEL_BUDGET_USD)
    p_plan.add_argument('--spent', type=float, default=0.0)
    p_plan.add_argument('--cost', type=float, default=DEFAULT_ESCALATE_COST_USD)
    p_plan.add_argument('--out', help='Optional JSON output path')

    p_cc = sub.add_parser('camera-calls', help='Extract 4K camera-call moments')
    p_cc.add_argument('engine_json', help='Path to score_engine.py output JSON')
    p_cc.add_argument('reader_json', help='Path to reader points JSON')
    p_cc.add_argument('--min-conf', type=float, default=CAMERA_CALL_MIN_CONF)
    p_cc.add_argument('--out', help='Optional JSON output path')

    args = ap.parse_args(argv)
    engine = json.load(open(args.engine_json))
    if args.cmd == 'plan':
        res = plan_escalations(engine, budget_usd=args.budget, already_spent_usd=args.spent, cost_per_point=args.cost)
    else:
        raw = json.load(open(args.reader_json))
        rows = raw['points'] if isinstance(raw, dict) and 'points' in raw else raw
        res = {'pairs': engine.get('pairs'), 'camera_calls': find_camera_calls(engine, rows, min_confidence=args.min_conf)}

    text = json.dumps(res, indent=2)
    if args.out:
        with open(args.out, 'w') as fh:
            fh.write(text + '\n')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
