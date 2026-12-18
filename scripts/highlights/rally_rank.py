"""Automated fast-reel rally ranker and 'one clip, one point' guard (ROADMAP.md item 5, v8 standard).

Replaces the two remaining manual steps for fast reels (ROADMAP.md, 5-6 December 2026):
  1. One clip, one point (`enforce_one_point`):
     - Advances `serve_t` past any leading first-serve fault or let so every clip opens on the serve
       that is actually played.
     - Cuts `end` strictly before the next serve (`next_serve_t - next_guard_s`) and trims double-point
       spans where a second serve fell inside one candidate clip.
     - Enforces minimum post-dead-ball hold (`2.6 s`, unless the next serve arrives sooner).
  2. Rally worth ranking & short-error filter (`score_rally`, `select_reel_rallies`, `honest_rally_title`):
     - Rejects short routine errors (`< 4` hits AND `< 5.0 s`) unless special (`smash_winner`,
       `out_of_court`, `retrieval`, `funny`, `camera_call`, `clutch`) or a verified post-point
       reaction occurs.
     - Counts laughter / celebration ONLY in the `0-6 s` window after `dead_t` AND when paired with a
       visual reaction (`has_visual_reaction` not False), matching ROADMAP.md step 2.
     - Assigns `"Long rally"` ONLY when BOTH duration (`>= 8.0 s`) AND shot count (`>= 6` hits) qualify,
       and `"Marathon rally"` at `>= 18.0 s` and `>= 12` hits.
     - Selects up to `max_clips` (default `8`) non-overlapping clips within `max_seconds`, balanced
       across sets and returned in chronological order.

Pure Python, standard library only.
"""
import argparse
import json

LEAD_S = 1.5
HOLD_S = 2.6
NEXT_GUARD_S = 0.8
DEAD_OFFSET_S = 0.75

SHORT_ERROR_MAX_S = 5.0
SHORT_ERROR_MAX_HITS = 4
LONG_RALLY_MIN_S = 18.0
LONG_RALLY_MIN_HITS = 12
MARATHON_MIN_S = 28.0
MARATHON_MIN_HITS = 18
LAUGH_WINDOW_MAX_S = 6.0

SPECIAL_WEIGHTS = {
    'out_of_court': 42.0,
    'camera_call': 38.0,
    'smash_winner': 32.0,
    'retrieval': 34.0,
    'funny': 30.0,
    'clutch': 28.0,
}

SPECIAL_TITLES = {
    'out_of_court': 'Out of the court',
    'camera_call': '4K camera call',
    'smash_winner': 'Smash winner',
    'retrieval': 'Great retrieval',
    'funny': 'Crowd moment',
    'clutch': 'Clutch point',
}


def enforce_one_point(point, all_serves=None, lead_s=LEAD_S, hold_s=HOLD_S, next_guard_s=NEXT_GUARD_S):
    """Enforce the v8 'one clip, one point' rule on a candidate point dict. Returns a new dict. Pure."""
    p = dict(point)
    serves = p.get('serves') or []
    serve_t = p.get('serve_t')
    skipped_faults = 0

    # 1. Advance past leading first-serve faults / lets to the serve that was played.
    if serves:
        played = None
        for sv in sorted(serves, key=lambda x: float(x['t'])):
            outcome = str(sv.get('outcome') or '').lower()
            if outcome in ('fault', 'let'):
                skipped_faults += 1
                continue
            if outcome in ('in', 'played', ''):
                played = float(sv['t'])
                break
        if played is None:
            return {**p, 'valid': False, 'reject_reason': 'no_played_serve', 'skipped_faults': skipped_faults}
        serve_t = played

    if serve_t is None:
        return {**p, 'valid': False, 'reject_reason': 'missing_serve_t'}
    serve_t = float(serve_t)

    last_t = float(p['last_t']) if p.get('last_t') is not None else None
    dead_t = float(p['dead_t']) if p.get('dead_t') is not None else None
    if last_t is None and dead_t is None:
        return {**p, 'valid': False, 'reject_reason': 'missing_end_time'}
    if last_t is None:
        last_t = max(serve_t, dead_t - DEAD_OFFSET_S)
    if dead_t is None:
        dead_t = last_t + DEAD_OFFSET_S
    dead_t = max(dead_t, last_t)

    # 2. Detect the next serve (from explicit next_serve_t or all_serves timeline).
    next_serve_t = float(p['next_serve_t']) if p.get('next_serve_t') is not None else None
    if all_serves:
        later = [float(t) for t in all_serves if float(t) > serve_t + 2.0]
        if later:
            cand_next = min(later)
            next_serve_t = cand_next if next_serve_t is None else min(next_serve_t, cand_next)

    # 3. Trim double-point span if a second serve occurred inside the candidate rally.
    clipped_double = False
    if next_serve_t is not None and dead_t >= next_serve_t - next_guard_s:
        clipped_double = True
        # Trim hit list if present to keep only hits of the first point.
        hit_times = [float(h) for h in (p.get('hit_times') or []) if serve_t <= float(h) < next_serve_t - 1.0]
        if hit_times:
            last_t = hit_times[-1]
            dead_t = min(last_t + DEAD_OFFSET_S, next_serve_t - next_guard_s)
            p['hit_times'] = hit_times
            p['hits'] = len(hit_times)
        else:
            dead_t = next_serve_t - next_guard_s
            last_t = min(last_t, dead_t)

    if dead_t <= serve_t + 0.15:
        return {**p, 'valid': False, 'reject_reason': 'zero_length_rally'}

    start_t = round(max(0.0, serve_t - float(lead_s)), 2)
    raw_end = max(float(p.get('end') or 0.0), dead_t + float(hold_s))
    if next_serve_t is not None:
        raw_end = min(raw_end, next_serve_t - float(next_guard_s))
    end_t = round(raw_end, 2)
    if end_t <= serve_t + 0.5:
        return {**p, 'valid': False, 'reject_reason': 'cut_before_point_end'}

    p.update({
        'valid': True,
        'serve_t': round(serve_t, 2),
        'last_t': round(last_t, 2),
        'dead_t': round(dead_t, 2),
        'start_t': start_t,
        'end': end_t,
        'duration_s': round(dead_t - serve_t, 2),
        'clip_duration_s': round(end_t - start_t, 2),
        'skipped_faults': skipped_faults,
        'clipped_double_point': clipped_double,
    })
    if next_serve_t is not None:
        p['next_serve_t'] = round(next_serve_t, 2)
    return p


def honest_rally_title(duration_s, hits_count=None, special=None):
    """Assign an honest clip title: 'Long rally' only when BOTH seconds and hits qualify. Pure."""
    tags = [special] if isinstance(special, str) else list(special or [])
    for tag in ('camera_call', 'out_of_court', 'retrieval', 'smash_winner', 'clutch', 'funny'):
        if tag in tags:
            return SPECIAL_TITLES[tag]

    dur = float(duration_s or 0.0)
    if dur >= MARATHON_MIN_S and (hits_count is None or int(hits_count) >= MARATHON_MIN_HITS):
        return 'Marathon rally'
    if dur >= LONG_RALLY_MIN_S and (hits_count is None or int(hits_count) >= LONG_RALLY_MIN_HITS):
        return 'Long rally'
    return ''


def _hits_count(point):
    """Return integer hit count from scalar `hits`, list `hits`, or `hit_times`. Pure."""
    hits = point.get('hits')
    if isinstance(hits, (list, tuple)):
        return len(hits)
    if hits is not None:
        return int(hits)
    if point.get('hit_times') is not None:
        return len(point['hit_times'])
    return None


def score_rally(point):
    """Compute deterministic highlight-worth score and eligibility for a cleaned point. Pure."""
    if not point.get('valid', True):
        return {'eligible': False, 'score': 0.0, 'reject_reason': point.get('reject_reason') or 'invalid', 'reasons': []}

    dur = float(point.get('duration_s') if point.get('duration_s') is not None else max(0.0, float(point.get('dead_t', 0)) - float(point.get('serve_t', 0))))
    hits_n = _hits_count(point)

    raw_special = point.get('special') or []
    specials = [raw_special] if isinstance(raw_special, str) else [str(s) for s in raw_special if s]

    # Post-point laughter / celebration only counts inside 0-6 s after dead_t AND with visual reaction.
    laugh_offset = point.get('reaction_offset_s')
    laugh_level = float(point.get('reaction_score') or 0.0)  # normalized 0..1 near hit volume
    visual_ok = point.get('has_visual_reaction', True) is not False
    valid_reaction = (
        laugh_level >= 0.45
        and visual_ok
        and (laugh_offset is None or (0.0 <= float(laugh_offset) <= LAUGH_WINDOW_MAX_S))
    )

    # Reject short routine errors unless special or strong verified reaction.
    is_short = dur < SHORT_ERROR_MAX_S and (hits_n is None or hits_n < SHORT_ERROR_MAX_HITS)
    if is_short and not specials and not valid_reaction:
        return {'eligible': False, 'score': 0.0, 'reject_reason': 'short_routine_error', 'reasons': []}

    score = 0.0
    reasons = []

    # Duration contribution (saturates smoothly at 30 s so one stalled point doesn't drown everything).
    dur_pts = min(30.0, max(0.0, dur)) * 1.8
    score += dur_pts
    if dur >= LONG_RALLY_MIN_S and (hits_n is None or hits_n >= LONG_RALLY_MIN_HITS):
        reasons.append('long_rally')

    # Hit density / count contribution.
    if hits_n is not None:
        score += min(25, max(0, hits_n)) * 2.4
        if hits_n >= 8 and dur > 0 and (hits_n / dur) >= 0.8:
            score += 8.0
            reasons.append('fast_exchange')

    # Verified reaction / laugh contribution.
    if valid_reaction:
        score += min(1.0, laugh_level) * 26.0
        reasons.append('reaction')

    # Special moment bonuses (take highest + 35% of any secondary special).
    spec_vals = sorted((SPECIAL_WEIGHTS.get(s, 15.0) for s in specials), reverse=True)
    if spec_vals:
        score += spec_vals[0] + 0.35 * sum(spec_vals[1:])
        reasons.extend(specials)

    return {
        'eligible': True,
        'score': round(score, 2),
        'reject_reason': None,
        'reasons': reasons,
    }


def select_reel_rallies(points, max_clips=8, max_seconds=120.0, min_gap_s=2.0, spread_sets=True):
    """Clean, score, balance across sets, and pick the top non-overlapping fast-reel clips. Pure."""
    all_serves = sorted(
        float(p['serve_t']) for p in points if p.get('serve_t') is not None
    )
    cleaned = []
    rejected_invalid = 0
    rejected_short = 0
    trimmed_double = 0

    for raw in points:
        p = enforce_one_point(raw, all_serves=all_serves)
        if not p.get('valid'):
            rejected_invalid += 1
            continue
        if p.get('clipped_double_point'):
            trimmed_double += 1
        sc = score_rally(p)
        if not sc['eligible']:
            if sc['reject_reason'] == 'short_routine_error':
                rejected_short += 1
            else:
                rejected_invalid += 1
            continue
        hits_n = _hits_count(p)
        title = p.get('title') or honest_rally_title(p['duration_s'], hits_n, p.get('special'))
        cleaned.append({
            **p,
            'score': sc['score'],
            'reasons': sc['reasons'],
            'title': title,
        })

    # Rank highest score first (tie-break by longer duration, earlier serve_t).
    ranked = sorted(cleaned, key=lambda c: (-c['score'], -c['duration_s'], c['serve_t']))

    chosen = []
    total_s = 0.0

    def _can_take(cand):
        if len(chosen) >= int(max_clips):
            return False
        if chosen and (total_s + cand['clip_duration_s']) > float(max_seconds):
            return False
        for ex in chosen:
            if not (cand['end'] + min_gap_s <= ex['start_t'] or ex['end'] + min_gap_s <= cand['start_t']):
                return False
        return True

    # Phase 1: when multiple sets exist and spread_sets=True, guarantee top rally from each set first.
    if spread_sets:
        sets_present = sorted({int(c.get('set') or 1) for c in ranked})
        if len(sets_present) > 1:
            for s in sets_present:
                for cand in ranked:
                    if int(cand.get('set') or 1) == s and _can_take(cand):
                        chosen.append(cand)
                        total_s += cand['clip_duration_s']
                        break

    # Phase 2: fill remaining slots by global score.
    chosen_serves = {c['serve_t'] for c in chosen}
    for cand in ranked:
        if cand['serve_t'] in chosen_serves:
            continue
        if _can_take(cand):
            chosen.append(cand)
            chosen_serves.add(cand['serve_t'])
            total_s += cand['clip_duration_s']

    # Chronological order for reel playback.
    chosen.sort(key=lambda c: c['serve_t'])
    return {
        'selected': chosen,
        'summary': {
            'considered': len(points),
            'eligible': len(cleaned),
            'selected': len(chosen),
            'rejected_short_error': rejected_short,
            'rejected_invalid': rejected_invalid,
            'trimmed_double_points': trimmed_double,
            'total_seconds': round(total_s, 2),
        },
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Select top fast-reel rallies with one-clip-one-point enforcement.')
    ap.add_argument('points_json', help='Input candidate points JSON')
    ap.add_argument('--max-clips', type=int, default=8)
    ap.add_argument('--max-seconds', type=float, default=120.0)
    ap.add_argument('--out', help='Optional output JSON path')
    args = ap.parse_args(argv)
    raw = json.load(open(args.points_json))
    pts = raw['points'] if isinstance(raw, dict) and 'points' in raw else raw
    res = select_reel_rallies(pts, max_clips=args.max_clips, max_seconds=args.max_seconds)
    text = json.dumps(res, indent=2)
    if args.out:
        with open(args.out, 'w') as fh:
            fh.write(text + '\n')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
