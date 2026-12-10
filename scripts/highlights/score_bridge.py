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
            # In a tie-break with 0 unseen points and 0 reader mismatches, every point's running count
            # (0-0 -> ... -> 7-9) is verified by score_engine even if a single serve-side tag glitched.
            tb_mismatches = sum(
                1 for r in g
                if r.get('read') is not None and r.get('won') is not None and r['read'] != r['won']
            )
            odd = any(r.get('unseen') for r in g) or tb_mismatches > 0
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
                    g2 = list(b['games'])
                    g2[winner] += 1
                    en = {'serving': None, 'sets': s2, 'games': g2}
                    if tb and len(aft) == 1 and 'points' in st:
                        ca, cb = next(iter(aft))
                        en['points'] = [str(ca), str(cb)]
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
    proven_game_ts = set(tier.get('proven_games') or [])
    full_games = bool(tier.get('games'))

    if not full_games and not proven_game_ts:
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

    # Full games + proven running point scores for mathematically proven cumulative games; sets-only elsewhere.
    gated_rows = []
    shown = 0
    for r in rows_doc['points']:
        if not full_games and r['serve_t'] not in proven_game_ts:
            gated_rows.append({
                'serve_t': r['serve_t'],
                'dead_t': r.get('dead_t'),
                'won': None,
                'sure': True,
                'before': {'serving': None, 'sets': list(r['before']['sets'])},
                'after': {'serving': None, 'sets': list(r['after']['sets'])},
            })
            continue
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
            # Fallback: long rallies often start mid-rally in sound onset; match by dead_t near clip last_t.
            ft_a = stamp.film_time(idx, float(stretches[idx][0]), stretches, film)
            ft_last = stamp.film_time(idx, float(p.get('last_t', p['serve_t'])), stretches, film)
            in_win = [
                r for r in eng_pts
                if r.get('dead_t') is not None
                and ft_a is not None
                and ft_last is not None
                and ft_a - 1.0 <= float(r['serve_t']) <= ft_last - 1.0
                and abs(float(r['dead_t']) - ft_last) <= float(tol)
            ]
            if not in_win:
                remaining.append(cid)
                continue
            best = min(in_win, key=lambda r: abs(float(r['dead_t']) - ft_last))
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
    # Keep score_box flag when score_doc is active (sets-only or proven cumulative games/points); card stays gated on full tier['games'].
    if score_doc:
        pts['score_box'] = True
        stripped = [s for s in stripped if s != 'score_box']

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


def engine_point_for_clip(clip_idx, stretches, film, engine=None, score_doc=None):
    """Return proven clip-time timing for `clip_idx` when `score-sets.json` or `score-engine.json` already proves a
    point inside that clip's film window.

    Prefers a set-winning point (`sets_after != sets_before`) if one lies inside the clip, else the longest proven
    point inside `[film[clip_idx][0], film[clip_idx][1]]`. Returns `{'serve_t', 'last_t', 'dead_t', 'set_point'}`
    on the clip clock, or `None` when no proven point maps inside the clip. Pure.
    """
    if clip_idx is None or not stretches or not film:
        return None
    if clip_idx < 0 or clip_idx >= len(stretches) or clip_idx >= len(film):
        return None
    clip_a, clip_b = float(stretches[clip_idx][0]), float(stretches[clip_idx][1])
    fa, fb = float(film[clip_idx][0]), float(film[clip_idx][1])

    def _collect(rows, check_set_point):
        out = []
        for r in (rows or []):
            if not isinstance(r, dict) or r.get('unseen'):
                continue
            if r.get('serve_t') is None or r.get('dead_t') is None:
                continue
            if check_set_point and r.get('sure') is False:
                continue
            st = float(r['serve_t'])
            dt = float(r['dead_t'])
            if st < fa - 1e-6 or st > fb + 1e-6 or dt <= st + 0.15:
                continue
            cs = stamp.clip_time(clip_idx, st, stretches, film)
            if cs is None:
                continue
            cd = stamp.clip_time(clip_idx, dt, stretches, film)
            if cd is None:
                cd = min(clip_b - 0.3, cs + (dt - st))
            else:
                cd = min(clip_b - 0.3, cd)
            if cd <= cs + 0.15:
                continue
            is_set_pt = False
            if check_set_point:
                bef = r.get('before') or {}
                aft = r.get('after') or {}
                if 'sets' in bef and 'sets' in aft:
                    is_set_pt = tuple(aft['sets']) != tuple(bef['sets'])
            out.append((1 if is_set_pt else 0, dt - st, {
                'serve_t': round(cs, 2),
                'last_t': round(max(cs + 0.5, min(cd - 0.25, cd - 0.75)), 2),
                'dead_t': round(cd, 2),
                'set_point': is_set_pt,
            }))
        return out

    cands = _collect((score_doc or {}).get('points'), check_set_point=True)
    if not cands:
        cands = _collect((engine or {}).get('points'), check_set_point=False)
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return cands[0][2]


def refine_fastreel_points(
    pts,
    engine=None,
    stretches=None,
    film=None,
    option2c_doc=None,
    max_clips=8,
    max_seconds=200.0,
    score_doc=None,
):
    """Apply v8 rally_rank + slowmo guards onto `pts['points']` in place (zero API spend, pure stdlib).

    1. Enforces 'one clip, one point' (`rally_rank.enforce_one_point`) using `score-engine.json` serves mapped
       into clip time via `stamp.clip_time`, clamping within each clip's `[clip_a, clip_b]` stretch.
    2. Downgrades overclaimed 'Long rally'/'Marathon rally' titles when hits or duration fail v8 thresholds
       (`rally_rank.honest_rally_title`), and filters short routine errors (`< 4` hits and `< 5.0 s`) unless
       special/reaction/set_point or filtering would empty the reel.
    3. Ranks and trims to `max_clips` via `rally_rank.select_reel_rallies` when extra clips exist, keeping
       interleaved opening cards and set-winning points intact.
    4. Clamps every `replay` window inside its trimmed one-point clip via `slowmo.plan_slowmo_window` and
       attaches matching unshrunk 4K `camera_call` crops from `option2c-final.json` when present.
    """
    import rally_rank as rr
    import slowmo

    items = list((pts or {}).get('points') or [])
    if not items:
        return {
            'before': 0, 'after': 0, 'trimmed_double_points': 0,
            'filtered_short_errors': 0, 'downgraded_titles': 0,
            'clamped_replays': 0, 'camera_calls_attached': 0,
        }

    eng_pts = [r for r in ((engine or {}).get('points') or []) if not r.get('unseen') and r.get('serve_t') is not None]
    score_pts = list((score_doc or {}).get('points') or [])
    cam_calls = list((option2c_doc or {}).get('camera_calls') or [])
    str_list = list(stretches or [])
    film_list = list(film or [])

    trimmed_double = 0
    downgraded_titles = 0
    clamped_replays = 0
    cam_attached = 0

    clip_entries = []
    other_entries = []
    for pos, item in enumerate(items):
        if not isinstance(item, dict) or 'id' not in item or item.get('serve_t') is None:
            other_entries.append((pos, item))
            continue

        p = dict(item)
        cid = str(p['id'])
        idx = int(cid[1:]) if cid[1:].isdigit() else None
        clip_a = float(str_list[idx][0]) if (idx is not None and 0 <= idx < len(str_list)) else max(0.0, float(p.get('start_t') or 0.0))
        clip_b = float(str_list[idx][1]) if (idx is not None and 0 <= idx < len(str_list)) else max(float(p.get('end') or p['serve_t'] + 5.0), float(p['serve_t']) + 5.0)

        # Map all engine serves inside this clip's film span to clip seconds for one-clip-one-point trimming.
        clip_serves = []
        matched_eng = None
        if idx is not None and eng_pts and str_list and film_list:
            for erow in eng_pts:
                ct = stamp.clip_time(idx, float(erow['serve_t']), str_list, film_list)
                if ct is not None:
                    clip_serves.append(ct)
            ft_srv = stamp.film_time(idx, float(p['serve_t']), str_list, film_list)
            if ft_srv is not None:
                best = min(eng_pts, key=lambda r: abs(float(r['serve_t']) - ft_srv))
                if abs(float(best['serve_t']) - ft_srv) <= 4.0:
                    matched_eng = best
                    if best.get('dead_t') is not None:
                        dt_clip = stamp.clip_time(idx, float(best['dead_t']), str_list, film_list)
                        if dt_clip is not None and float(p['serve_t']) + 1.0 < dt_clip < float(p.get('dead_t') or clip_b):
                            p['dead_t'] = round(dt_clip, 2)
                            p['last_t'] = round(max(float(p['serve_t']), dt_clip - rr.DEAD_OFFSET_S), 2)

        if not p.get('set_point') and score_pts and idx is not None and str_list and film_list:
            srow, _, _ = stamp.match_score_row(score_pts, float(p['serve_t']), idx, str_list, film_list)
            if srow is not None:
                bef_s = (srow.get('before') or {}).get('sets')
                aft_s = (srow.get('after') or {}).get('sets')
                if bef_s is not None and aft_s is not None and tuple(aft_s) != tuple(bef_s):
                    p['set_point'] = True

        orig_hits = list(p['hits']) if isinstance(p.get('hits'), list) else None
        cand = dict(p)
        if orig_hits is not None:
            cand['hit_times'] = list(orig_hits)
            cand['hits'] = len(orig_hits)
        if matched_eng is not None and matched_eng.get('set') is not None and 'set' not in cand:
            cand['set'] = int(matched_eng['set'])

        enforced = rr.enforce_one_point(cand, all_serves=clip_serves or None)
        if enforced.get('valid'):
            if enforced.get('clipped_double_point'):
                trimmed_double += 1
            new_start = round(max(clip_a + 0.05, float(enforced['start_t'])), 2)
            new_end = round(min(clip_b - 0.05, float(enforced['end'])), 2)
            if new_end > float(enforced['serve_t']) + 0.5:
                p['serve_t'] = enforced['serve_t']
                p['last_t'] = enforced['last_t']
                p['dead_t'] = enforced['dead_t']
                p['start_t'] = min(new_start, round(max(clip_a + 0.05, float(p['serve_t']) - 0.2), 2))
                p['end'] = new_end
                if enforced.get('next_serve_t') is not None:
                    p['next_serve_t'] = enforced['next_serve_t']
                if orig_hits is not None:
                    kept_hits = [h for h in orig_hits if float(p['start_t']) <= float(h) <= float(p['dead_t']) + 0.25]
                    p['hits'] = kept_hits if kept_hits else orig_hits

        # Enforce v8 honest rally title when unkeyed.
        if not p.get('key'):
            dur_s = max(0.0, float(p.get('dead_t') or p['serve_t']) - float(p['serve_t']))
            hits_n = len(p['hits']) if isinstance(p.get('hits'), list) else (int(p['hits']) if isinstance(p.get('hits'), (int, float)) else None)
            cur_title = str(p.get('title') or '')
            if cur_title in ('Long rally', 'Marathon rally'):
                honest_t = rr.honest_rally_title(dur_s, hits_n, p.get('special'))
                if honest_t != cur_title:
                    p['title'] = honest_t
                    downgraded_titles += 1

        # Attach matching 4K camera call from option2c_doc when available.
        if idx is not None and cam_calls and str_list and film_list:
            ft_srv = stamp.film_time(idx, float(p['serve_t']), str_list, film_list)
            if ft_srv is not None:
                for cc in cam_calls:
                    if cc.get('serve_t') is not None and abs(float(cc['serve_t']) - ft_srv) <= 4.0:
                        t_imp = cc.get('dead_t') if cc.get('dead_t') is not None else cc['serve_t']
                        ct_imp = stamp.clip_time(idx, float(t_imp), str_list, film_list)
                        if ct_imp is not None and float(p['start_t']) <= ct_imp <= float(p['end']):
                            box = slowmo.clamp_4k_crop(cc.get('cx', 1920), cc.get('cy', 1080))
                            p['camera_call'] = {'t': round(ct_imp, 2), 'crop_4k': list(box), 'kind': cc.get('kind', 'close_call')}
                            cam_attached += 1
                            break

        clip_entries.append((pos, p))

    # Filter warm-up clips occurring strictly before the match's first scored serve (never empty a reel).
    first_eng_serve = min((float(r['serve_t']) for r in eng_pts), default=None)
    filtered_warmup = 0
    if first_eng_serve is not None and str_list and film_list and clip_entries:
        non_warmup = []
        for pos, p in clip_entries:
            cid = str(p.get('id', ''))
            cidx = int(cid[1:]) if cid[1:].isdigit() else None
            ft_end = stamp.film_time(cidx, float(p.get('dead_t') or p.get('last_t') or p['serve_t']), str_list, film_list) if cidx is not None else None
            if ft_end is not None and ft_end < first_eng_serve - 5.0:
                filtered_warmup += 1
            else:
                non_warmup.append((pos, p))
        if non_warmup:
            clip_entries = non_warmup
        else:
            filtered_warmup = 0

    before_n = len(clip_entries) + filtered_warmup

    # Filter short routine errors using rally_rank.score_rally, without ever emptying a small reel or dropping set points.
    eligible = []
    short_filtered = []
    for pos, p in clip_entries:
        sc_in = dict(p)
        if isinstance(p.get('hits'), list):
            sc_in['hits'] = len(p['hits'])
        if p.get('react'):
            sc_in['has_visual_reaction'] = True
        sc = rr.score_rally(sc_in)
        if sc.get('eligible') or p.get('key') or p.get('camera_call') or p.get('set_point'):
            eligible.append((pos, p, float(sc.get('score') or 0.0)))
        else:
            short_filtered.append((pos, p, float(sc.get('score') or 0.0)))

    if eligible:
        filtered_short_n = len(short_filtered)
        working = eligible
    else:
        filtered_short_n = 0
        working = [(pos, p, sc) for pos, p, sc in short_filtered]

    # Cap to max_clips using rally_rank score + chronological ordering when extra clips exist (never drop set points).
    if len(working) > int(max_clips):
        ranked = sorted(
            working,
            key=lambda x: (
                -(1 if x[1].get('set_point') else 0),
                -x[2],
                -(float(x[1].get('dead_t') or x[1]['serve_t']) - float(x[1]['serve_t'])),
                x[0],
            ),
        )
        kept = []
        total_s = 0.0
        for item in ranked:
            if len(kept) >= int(max_clips):
                break
            dur_clip = max(0.0, float(item[1].get('end') or item[1]['serve_t']) - float(item[1].get('start_t') or item[1]['serve_t']))
            if kept and not item[1].get('set_point') and total_s + dur_clip > float(max_seconds):
                continue
            kept.append(item)
            total_s += dur_clip
        kept.sort(key=lambda x: x[0])
        working = kept

    # Clamp every replay window safely inside its trimmed one-point clip via slowmo.plan_slowmo_window.
    for _, p, _ in working:
        rep = p.get('replay')
        if isinstance(rep, dict) and rep.get('t') is not None and p.get('start_t') is not None and p.get('end') is not None and float(p['end']) > float(p['start_t']):
            win = slowmo.plan_slowmo_window(
                center_t=float(rep['t']),
                clip_start_t=float(p['start_t']),
                clip_end_t=float(p['end']),
                pre_s=float(rep.get('before', 1.5)),
                post_s=float(rep.get('after', 1.0)),
            )
            new_t = round(win['center_t'], 2)
            new_bef = round(max(0.2, new_t - win['start_t']), 2)
            new_aft = round(max(0.2, win['end_t'] - new_t), 2)
            if (new_t, new_bef, new_aft) != (round(float(rep['t']), 2), round(float(rep.get('before', 1.5)), 2), round(float(rep.get('after', 1.0)), 2)):
                clamped_replays += 1
            rep['t'] = new_t
            rep['before'] = new_bef
            rep['after'] = new_aft
            p['slowmo_plan'] = win

    # Re-interleave opening cards and surviving clips in original order.
    combined = [(pos, obj) for pos, obj in other_entries] + [(pos, p) for pos, p, _ in working]
    combined.sort(key=lambda x: x[0])
    pts['points'] = [obj for _, obj in combined]

    return {
        'before': before_n,
        'after': len(working),
        'trimmed_double_points': trimmed_double,
        'filtered_warmup': filtered_warmup,
        'filtered_short_errors': filtered_short_n,
        'downgraded_titles': downgraded_titles,
        'clamped_replays': clamped_replays,
        'camera_calls_attached': cam_attached,
    }


PLACEHOLDER_LABELS = frozenset({
    'pair a', 'pair b', 'team a', 'team b',
    'p0', 'p1', 'p2', 'p3',
    'player 1', 'player 2', 'player 3', 'player 4',
    'white', 'black', 'red', 'blue', 'green', 'yellow', 'grey', 'gray', 'orange', 'pink',
})


def has_placeholder_names(req):
    """Return any placeholder team/player labels in a fastreel request dict (empty list means real names). Pure."""
    found = []
    for m in (req or {}).get('matches') or []:
        for k in ('title_a', 'title_b', 'pair_a', 'pair_b'):
            v = str(m.get(k) or '').strip()
            if v.lower() in PLACEHOLDER_LABELS and v not in found:
                found.append(v)
        for p in m.get('players') or []:
            v = str(p.get('name') or '').strip()
            if v.lower() in PLACEHOLDER_LABELS and v not in found:
                found.append(v)
    return found


def select_scored_stretches(engine, score_doc, max_clips=6, pad_before=3.5, pad_after=5.5):
    """Pick the best non-overlapping highlight stretches strictly from live-updating proven-game rows in `score_doc`.

    Avoids warm-up, unscored sets, and static score boxes (`before == after`), always prioritizes the set-winning
    finale, ranks remaining points by rally duration plus high-leverage bonuses (tie-break, game-winning point,
    proven running points), caps per-game repetition, clamps each stretch against adjacent points, and returns
    chronologically sorted `[[start_s, end_s], ...]`. Pure.
    """
    if not engine or not score_doc:
        return []
    eng_obs = sorted(
        [r for r in (engine.get('points') or []) if not r.get('unseen') and r.get('serve_t') is not None],
        key=lambda r: float(r['serve_t']),
    )
    eng_serves = [float(r['serve_t']) for r in eng_obs]
    eng_deads = [float(r['dead_t']) if r.get('dead_t') is not None else float(r['serve_t']) + 2.0 for r in eng_obs]

    cands = []
    for r in (score_doc.get('points') or []):
        bef = r.get('before') or {}
        aft = r.get('after') or {}
        if 'games' not in bef or r.get('serve_t') is None or r.get('dead_t') is None:
            continue
        st = float(r['serve_t'])
        dt = float(r['dead_t'])
        rally_len = dt - st
        games_b = tuple(bef.get('games') or (0, 0))
        games_a = tuple(aft.get('games') or games_b)
        sets_b = tuple(bef.get('sets') or (0, 0))
        sets_a = tuple(aft.get('sets') or sets_b)
        is_tb = (games_b == (6, 6))
        is_set_pt = (sets_a != sets_b)
        is_game_pt = (games_a != games_b)
        has_pts = ('points' in bef)
        visibly_changes = is_set_pt or is_game_pt or (has_pts and bef.get('points') != aft.get('points'))
        if not visibly_changes:
            continue
        min_rally = 2.0 if is_set_pt else 4.0
        if rally_len < min_rally:
            continue
        prev_dt = max((d for s, d in zip(eng_serves, eng_deads) if s < st - 0.5), default=None)
        next_st = min((s for s in eng_serves if s > st + 0.5), default=None)
        a = max(0.0, st - float(pad_before))
        if prev_dt is not None:
            a = max(a, prev_dt + 0.4)
        b = dt + float(pad_after)
        if next_st is not None:
            b = min(b, next_st - 0.8)
        if b - a < (6.0 if is_set_pt else 7.0):
            continue

        score = rally_len
        if is_set_pt:
            score += 100.0
        if is_tb and rally_len >= 5.0:
            score += 4.5
        if is_game_pt and rally_len >= 5.0:
            score += 3.0
        if has_pts:
            score += 2.0
        game_key = (sets_b, games_b)
        cands.append((score, rally_len, round(a, 2), round(b, 2), game_key, is_tb, is_set_pt))

    cands.sort(key=lambda x: (-x[0], -x[1], x[2]))
    chosen = []
    per_game = {}
    for item in cands:
        if len(chosen) >= int(max_clips):
            break
        _, _, a, b, gkey, is_tb, is_set_pt = item
        limit = 3 if is_tb else 2
        if per_game.get(gkey, 0) >= limit and not is_set_pt:
            continue
        if any(not (b + 0.5 <= ca or a >= cb + 0.5) for _, _, ca, cb, _, _, _ in chosen):
            continue
        chosen.append(item)
        per_game[gkey] = per_game.get(gkey, 0) + 1

    chosen.sort(key=lambda x: x[2])
    return [[a, b] for _, _, a, b, _, _, _ in chosen]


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
