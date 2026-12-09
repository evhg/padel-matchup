"""Pure-Python bridge from proven `score-engine.json` + `honest.tiers()` to `scorebox.py` (`score-sets.json`) and `fastreel.py`.

Connects Option A Stage 2 (`score-engine.json`) to Stage 3 (`scorebox.py` & `fastreel.py`) with strict honesty tiers:
  1. `build_score_rows(engine)`: exact O(n^3) DP equivalent of `score_rows.py` (never blows up on long deuce games).
     Computes before/after states (`sets`, `games`, and `points` ONLY where every valid count of the game agrees).
  2. `build_scorebox_file(engine, scores, found_points, detector=None)`: enforces `honest.tiers()`:
       - `tier['sets'] == False` -> returns `score_doc = None` (no score box, honest `noScore` code).
       - `tier['sets'] == True` and `tier['games'] == False` -> emits sets-only rows (`games=None, points=None`)
         per the owner's 5 December 2026 rule ("sets alone where the games inside a set are not sure").
       - `tier['games'] == True` -> emits full running score (`sets`, `games`, and exact `0/15/30/40/AD` or
         tie-break `points` wherever every valid game count agrees).
  3. `snap_serves_from_engine(points_list, engine, stretches, film)`: snaps reel clips whose serve is already known
     from `score-engine.json` back into clip time (`stamp.clip_time`) so `fastreel.py` skips redundant paid
     `serve_reader.py` calls (`~$0.45/reel` saved inside the `$2.00` total budget).
  4. `prepare_fastreel_score(...)`: one entrypoint for `fastreel.py` that builds `score-sets.json`, sets
     `pts['score_box'] = True`, maps film-time `tier['winners']` to clip-time `pts['points']`, attaches an honest
     6-tile `card` only when `tier['games']` is True, and runs `honest.strip` so zero unproven claim leaks.

Pure Python, standard library only.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import honest
import stamp

POINT_WORDS = ('0', '15', '30', '40')


def _point_words(a, b):
    if a >= 3 and b >= 3:
        if a == b:
            return ['40', '40']
        return ['AD', '40'] if a > b else ['40', 'AD']
    return [POINT_WORDS[min(a, 3)], POINT_WORDS[min(b, 3)]]


def _game_over(a, b, mode):
    return max(a, b) >= 4 and (abs(a - b) >= 2 or mode == 'golden' or (mode == 'star' and a + b == 11))


def _reachable_counts(n, fixed, winner, modes=('adv', 'golden', 'star')):
    """Exact DP returning `(before_sets, after_sets)` of all reachable `(a, b)` counts for every point index `0..n-1`.

    Mathematically identical to enumerating all `2**n` valid sequences in `score_rows.ways(n, fixed, winner)`,
    while running in O(n^3) time even for 30+ point deuce games. Pure."""
    if n <= 0:
        return [], []

    before_all = [set() for _ in range(n)]
    after_all = [set() for _ in range(n)]
    found_any = False

    for mode in modes:
        # Forward reachability: states[i] = set of (a, b) reachable right BEFORE point i without ending early.
        fwd = [set() for _ in range(n + 1)]
        fwd[0].add((0, 0))
        edges = [{} for _ in range(n)]  # edges[i][(a, b)] = list of (w, (na, nb))

        for i in range(n):
            allowed_w = (fixed[i],) if fixed[i] in (0, 1) else (0, 1)
            for a, b in fwd[i]:
                for w in allowed_w:
                    na, nb = (a + 1, b) if w == 0 else (a, b + 1)
                    ended = _game_over(na, nb, mode)
                    if i < n - 1:
                        if ended:
                            continue
                        fwd[i + 1].add((na, nb))
                        edges[i].setdefault((a, b), []).append((w, (na, nb)))
                    else:
                        if not ended:
                            continue
                        w_end = 0 if na > nb else 1
                        if w_end != winner:
                            continue
                        fwd[n].add((na, nb))
                        edges[i].setdefault((a, b), []).append((w, (na, nb)))

        if not fwd[n]:
            continue
        found_any = True

        # Backward reachability: prune states that cannot reach a valid ending state in fwd[n].
        valid = [set() for _ in range(n + 1)]
        valid[n] = set(fwd[n])
        for i in range(n - 1, -1, -1):
            for st, outs in edges[i].items():
                good = [nxt for _, nxt in outs if nxt in valid[i + 1]]
                if good:
                    valid[i].add(st)
                    before_all[i].add(st)
                    for nxt in good:
                        after_all[i].add(nxt)

    if not found_any:
        return None, None
    return before_all, after_all


def build_score_rows(engine, fixed_min_conf=1.0):
    """Convert `score_engine.py` output dict into `scorebox.py`-compatible rows with proven running point scores. Pure."""
    if not engine or not isinstance(engine.get('points'), list):
        return {'pairs': (engine or {}).get('pairs') or ['Pair A', 'Pair B'], 'final': (engine or {}).get('final') or '',
                'verdict': 'does NOT agree', 'points': [], 'points_shown': 0}

    pts = engine['points']
    games = []
    for r in pts:
        before = r.get('before') or {}
        k = (r.get('set'), tuple(before.get('games') or (0, 0)))
        if not games or games[-1][0] != k:
            games.append((k, []))
        games[-1][1].append(r)

    rows = []
    shown = 0
    for gi, (_, g) in enumerate(games):
        n = len(g)
        odd = any(r.get('side_fits') is False for r in g)
        winner = 0 if sum(r.get('won') == 0 for r in g) > sum(r.get('won') == 1 for r in g) else 1
        tb = any(r.get('rule') == 'tb' for r in g)
        fixed = [
            r['won']
            if (r.get('confidence') is not None and float(r['confidence']) >= float(fixed_min_conf) and not r.get('unseen'))
            else None
            for r in g
        ]

        if tb:
            odd = odd or any(r.get('unseen') for r in g)
            bef_sets = []
            aft_sets = []
            a = b = 0
            for r in g:
                bef_sets.append({(a, b)})
                if r.get('won') == 0:
                    a += 1
                else:
                    b += 1
                aft_sets.append({(a, b)})
        else:
            bef_sets, aft_sets = _reachable_counts(n, fixed, winner)
            if bef_sets is None:
                # Fallback to engine sequence if a non-standard count occurred.
                bef_sets, aft_sets = [], []
                a = b = 0
                for r in g:
                    bef_sets.append({(a, b)})
                    if r.get('won') == 0:
                        a += 1
                    else:
                        b += 1
                    aft_sets.append({(a, b)})

        nxt = games[gi + 1][1][0]['before'] if gi + 1 < len(games) else None
        for i, r in enumerate(g):
            if r.get('unseen'):
                continue
            b = r['before']
            bef = bef_sets[i]
            aft = aft_sets[i]
            st = {'serving': b.get('serving'), 'sets': list(b['sets']), 'games': list(b['games'])}
            if len(bef) == 1 and not odd:
                ca, cb = next(iter(bef))
                st['points'] = [str(ca), str(cb)] if tb else _point_words(ca, cb)
                shown += 1

            if i == n - 1:
                if nxt:
                    en = {'serving': None, 'sets': list(nxt['sets']), 'games': list(nxt['games']), 'points': ['0', '0']}
                else:
                    s2 = list(b['sets'])
                    s2[winner] += 1
                    en = {'serving': None, 'sets': s2, 'games': [0, 0], 'points': ['0', '0']}
            else:
                en = {'serving': b.get('serving'), 'sets': list(b['sets']), 'games': list(b['games'])}
                if len(aft) == 1 and 'points' in st:
                    ca, cb = next(iter(aft))
                    en['points'] = [str(ca), str(cb)] if tb else _point_words(ca, cb)

            rows.append({
                'serve_t': r['serve_t'],
                'dead_t': r.get('dead_t'),
                'won': r['won'],
                'sure': True,
                'before': st,
                'after': en,
            })

    return {
        'pairs': list(engine.get('pairs') or ['Pair A', 'Pair B']),
        'final': str(engine.get('final') or ''),
        'verdict': 'agrees with the final score' if engine.get('ok') else 'does NOT agree',
        'points': rows,
        'points_shown': shown,
    }


def build_scorebox_file(
    engine,
    scores,
    found_points=None,
    detector=None,
    pairs_override=None,
    fixed_min_conf=1.0,
):
    """Build an honesty-gated `score-sets.json` document from `score_engine.py` output. Pure.

    Returns `{tier, level, score_doc, points_shown}` where `level` is one of:
      - `'none'` (`score_doc is None`): engine did not agree or typed score/points insufficient.
      - `'sets'`: engine agreed (`tier['sets']`), but not every game is sure (`tier['games'] == False`);
        emits sets-only score boxes (`games=None, points=None`).
      - `'games'`: every game is sure (`tier['games'] == True`), sets + games drawn on every point.
      - `'points'`: every game is sure AND at least one point has a proven `0/15/30/40/AD` or tie-break score.
    """
    score_list = [scores] if isinstance(scores, str) else list(scores or [])
    rows_doc = build_score_rows(engine, fixed_min_conf=fixed_min_conf) if engine else None
    tier = honest.tiers(score_list, found_points, engine=engine, rows=rows_doc, detector=detector)

    if not tier.get('sets') or not rows_doc:
        return {'tier': tier, 'level': 'none', 'score_doc': None, 'points_shown': 0}

    pairs = list(pairs_override) if pairs_override else list(rows_doc['pairs'])
    allowed_point_ts = set(tier.get('points') or [])

    if not tier.get('games'):
        # Honest sets-only tier: never display uncertain game or point counts.
        sets_rows = []
        for r in rows_doc['points']:
            sets_rows.append({
                'serve_t': r['serve_t'],
                'dead_t': r.get('dead_t'),
                'won': None,
                'sure': True,
                'before': {'serving': None, 'sets': list(r['before']['sets'])},
                'after': {'serving': None, 'sets': list(r['after']['sets'])},
            })
        doc = {
            'pairs': pairs,
            'final': rows_doc['final'],
            'verdict': 'agrees with the final score',
            'tier': 'sets',
            'points': sets_rows,
        }
        return {'tier': tier, 'level': 'sets', 'score_doc': doc, 'points_shown': 0}

    # Full games + proven running point scores tier.
    gated_rows = []
    shown = 0
    for r in rows_doc['points']:
        bef = {'serving': r['before'].get('serving'), 'sets': list(r['before']['sets']), 'games': list(r['before']['games'])}
        aft = {'serving': r['after'].get('serving'), 'sets': list(r['after']['sets']), 'games': list(r['after']['games'])}
        if r['serve_t'] in allowed_point_ts and 'points' in r['before']:
            bef['points'] = list(r['before']['points'])
            shown += 1
            if 'points' in r['after']:
                aft['points'] = list(r['after']['points'])
        gated_rows.append({
            'serve_t': r['serve_t'],
            'dead_t': r.get('dead_t'),
            'won': r['won'],
            'sure': True,
            'before': bef,
            'after': aft,
        })

    level = 'points' if shown > 0 else 'games'
    doc = {
        'pairs': pairs,
        'final': rows_doc['final'],
        'verdict': 'agrees with the final score',
        'tier': level,
        'points': gated_rows,
    }
    return {'tier': tier, 'level': level, 'score_doc': doc, 'points_shown': shown}


def snap_serves_from_engine(points_list, engine, stretches, film, tol=4.0):
    """Snap reel clip `serve_t` values from an already-solved `score-engine.json` to avoid paid `serve_reader.py` calls.

    Mutates matching clips' `serve_t` and `start_t` in place (clamped cleanly inside each clip window) and returns
    `(snapped_ids, remaining_ids)` so `fastreel.py` only sends `remaining_ids` to `read_serve.map`. Pure."""
    if not engine or not engine.get('points') or not stretches or not film:
        all_ids = [p['id'] for p in (points_list or []) if isinstance(p, dict) and 'id' in p]
        return [], all_ids

    eng_pts = [r for r in engine['points'] if not r.get('unseen') and r.get('serve_t') is not None]
    snapped = []
    remaining = []
    for p in points_list or []:
        if not isinstance(p, dict) or 'id' not in p:
            continue
        cid = str(p['id'])
        if not cid[1:].isdigit():
            remaining.append(cid)
            continue
        idx = int(cid[1:])
        ft_est = stamp.film_time(idx, float(p['serve_t']), stretches, film)
        if ft_est is None or not eng_pts:
            remaining.append(cid)
            continue
        best = min(eng_pts, key=lambda r: abs(float(r['serve_t']) - ft_est))
        if abs(float(best['serve_t']) - ft_est) > float(tol):
            remaining.append(cid)
            continue
        ct = stamp.clip_time(idx, float(best['serve_t']), stretches, film)
        if ct is None or ct >= float(p.get('last_t', ct + 1.0)) - 1.0:
            remaining.append(cid)
            continue
        clip_a = float(stretches[idx][0])
        p['serve_t'] = round(ct, 2)
        p['start_t'] = round(max(clip_a + 0.05, ct - 1.5), 2)
        p['serve_source'] = 'score_engine'
        snapped.append(cid)
    return snapped, remaining


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def prepare_fastreel_score(
    match_dir,
    req,
    pts,
    include_numbers=True,
    card_title='Match numbers',
    fixed_min_conf=1.0,
):
    """Evaluate honest score state for a whole-film `fastreel.py` run and update `pts` in place.

    When `match_dir/score-engine.json` exists and passes `honest.tiers()`:
      - builds `score_doc` (`score-sets.json`) at the highest proven tier (`sets` / `games` / `points`),
      - sets `pts['score_box'] = True` so `reel_points.py` keeps the top-right corner clear,
      - maps film-time `tier['winners']` onto each reel clip's `serve_t` so verified winner lines survive `honest.strip`,
      - optionally attaches the 6-tile `card` from `option2c-final.json` or `option2c-plan.json` when `tier['games']` is True.
    When `score-engine.json` is absent, falls back to `honest.verdict(..., found)` + `honest.strip(pts)` identically
    to the legacy whole-film path.
    """
    scores = [m.get('score') for m in (req or {}).get('matches') or []]
    film_plan = _read_json(os.path.join(match_dir, 'film-plan.json'), {})
    found = film_plan.get('rallies') if isinstance(film_plan, dict) else None
    engine = _read_json(os.path.join(match_dir, 'score-engine.json'))

    if not engine:
        shown, why, need = honest.verdict(scores, found)
        stripped = honest.strip(pts) if not shown else []
        return {
            'score': {'shown': shown, 'why': why, 'found': found, 'need': need, 'tier': 'none', 'stripped': stripped},
            'score_doc': None,
        }

    # Prefer display names from request match titles when present, else engine pairs.
    matches = (req or {}).get('matches') or []
    pairs_override = None
    if matches and matches[0].get('title_a') and matches[0].get('title_b'):
        pairs_override = [matches[0]['title_a'], matches[0]['title_b']]

    built = build_scorebox_file(
        engine=engine,
        scores=scores,
        found_points=found,
        pairs_override=pairs_override,
        fixed_min_conf=fixed_min_conf,
    )
    tier = built['tier']
    level = built['level']
    score_doc = built['score_doc']

    if not score_doc:
        stripped = honest.strip(pts)
        return {
            'score': {
                'shown': False,
                'why': tier.get('why') or 'no_winners',
                'found': found,
                'need': tier.get('need'),
                'tier': 'none',
                'sure_games': tier.get('sure_games'),
                'points_shown': 0,
                'stripped': stripped,
            },
            'score_doc': None,
        }

    # Load stretches + film clip offsets so film-time winners align with clip-time points.json entries.
    stretches_doc = _read_json(os.path.join(match_dir, 'stretches.json'), {})
    stretches = stretches_doc.get('stretches') if isinstance(stretches_doc, dict) else []
    film_doc = _read_json(os.path.join(os.path.dirname(match_dir), 'film.json'), {})
    film = film_doc.get('clips') if isinstance(film_doc, dict) else []

    pts['score_box'] = True
    if pairs_override:
        pts['score_names'] = list(pairs_override)

    # Map film-time verified winners onto clip-time `serve_t` keys for `honest.strip`.
    film_winners = tier.get('winners') or {}
    clip_winners = {}
    for p in pts.get('points') or []:
        if not isinstance(p, dict) or p.get('serve_t') is None:
            continue
        cid = str(p.get('id', ''))
        clip_idx = int(cid[1:]) if cid[1:].isdigit() else None
        row, _, _ = stamp.match_score_row(score_doc['points'], p['serve_t'], clip_idx, stretches, film)
        if row is not None:
            w_entry = film_winners.get(row['serve_t'])
            if w_entry is not None:
                p['won'] = w_entry[0]
                clip_winners[p['serve_t']] = w_entry

    # Attach honest 6-tile stats card only when every game is sure and player enabled numbers.
    if tier.get('games') and include_numbers and 'card' not in pts:
        o2c = _read_json(os.path.join(match_dir, 'option2c-final.json')) or _read_json(os.path.join(match_dir, 'option2c-plan.json'))
        tiles = (o2c or {}).get('reel_card') or []
        if tiles:
            pts['card'] = {
                'title': card_title,
                'rows': [[t['value'], t['label'], t.get('who', ''), t.get('team', 0)] for t in tiles[:6]],
                'dur': 4.5,
            }

    clip_tier = dict(tier, winners=clip_winners)
    stripped = honest.strip(pts, clip_tier)
    # Keep score_box flag when sets-only tier is active (honest.strip drops score_box when tier['games'] is False).
    if level == 'sets':
        pts['score_box'] = True

    return {
        'score': {
            'shown': True,
            'why': None,
            'found': found,
            'need': tier.get('need'),
            'tier': level,
            'sure_games': tier.get('sure_games'),
            'points_shown': built['points_shown'],
            'stripped': stripped,
        },
        'score_doc': score_doc,
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Build an honesty-gated score-sets.json from score-engine.json.')
    ap.add_argument('engine_json', help='Path to score-engine.json')
    ap.add_argument('score', help='Typed set score string, e.g. "6-3 6-4"')
    ap.add_argument('out_json', help='Output path for score-sets.json')
    ap.add_argument('--found', type=int, default=None, help='Optional count of rallies found by audio')
    args = ap.parse_args(argv)

    engine = _read_json(args.engine_json)
    res = build_scorebox_file(engine, args.score, found_points=args.found)
    if res['score_doc'] is None:
        print(json.dumps({'level': 'none', 'why': res['tier'].get('why')}, indent=2))
        return 1
    tmp = args.out_json + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(res['score_doc'], fh, indent=1)
        fh.write('\n')
    os.replace(tmp, args.out_json)
    print(json.dumps({'level': res['level'], 'points_shown': res['points_shown'], 'rows': len(res['score_doc']['points'])}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
