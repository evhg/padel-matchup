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
                    g2 = list(b['games'])
                    g2[winner] += 1
                    # Increment sets ONLY when this final game actually completes a set (6-0..6-4, 7-5, 7-6 TB),
                    # never on an unfinished timed set like 4-5 in "6-3 4-5".
                    set_done = tb or (g2[winner] >= 6 and (g2[winner] - g2[1 - winner] >= 2 or g2[winner] >= 7))
                    if set_done:
                        s2[winner] += 1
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
        lookup_st = float(p['engine_serve_t']) if p.get('engine_serve_t') is not None else float(p['serve_t'])
        ft_est = stamp.film_time(idx, lookup_st, stretches, film)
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
        if p.get('ball_verified_serve') and abs(float(p['serve_t']) - ct) > 0.8:
            p['engine_serve_t'] = round(ct, 2)
            p['serve_source'] = 'ball_verified'
        else:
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


def _invert_3x3(H):
    """Invert a 3x3 matrix in pure Python, returning None if singular. Pure."""
    if not H or len(H) != 3 or any(len(r) != 3 for r in H):
        return None
    a, b, c = float(H[0][0]), float(H[0][1]), float(H[0][2])
    d, e, f = float(H[1][0]), float(H[1][1]), float(H[1][2])
    g, h, i = float(H[2][0]), float(H[2][1]), float(H[2][2])
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        return None
    inv_det = 1.0 / det
    return [
        [(e * i - f * h) * inv_det, (c * h - b * i) * inv_det, (b * f - c * e) * inv_det],
        [(f * g - d * i) * inv_det, (a * i - c * g) * inv_det, (c * d - a * f) * inv_det],
        [(d * h - e * g) * inv_det, (b * g - a * h) * inv_det, (a * e - b * d) * inv_det],
    ]


def _ensure_img_to_court_H(h_doc):
    """Return a 3x3 picture-pixel -> court-metre homography from `court-H.json`.

    Accepts either an explicit `H_img_to_court` key, or `court_find.py`'s `H` (which maps court metres ->
    picture pixels) by auto-inverting when `(960, 700)` projects inside the court only after inversion. Pure.
    """
    import movement as mv
    if not isinstance(h_doc, dict):
        return None
    explicit = h_doc.get('H_img_to_court')
    if explicit and len(explicit) == 3:
        return explicit
    H = h_doc.get('H')
    if not H or len(H) != 3:
        return None
    p_dir = mv.project_point(H, 960.0, 700.0)
    if p_dir and -2.0 <= p_dir[0] <= mv.COURT_W_M + 2.0 and -2.0 <= p_dir[1] <= mv.COURT_L_M + 2.0:
        return H
    H_inv = _invert_3x3(H)
    if H_inv:
        p_inv = mv.project_point(H_inv, 960.0, 700.0)
        if p_inv and -2.0 <= p_inv[0] <= mv.COURT_W_M + 2.0 and -2.0 <= p_inv[1] <= mv.COURT_L_M + 2.0:
            return H_inv
    return H


def _bin_track_samples(pts, bin_s=0.20):
    """Downsample high-rate (e.g. 30 fps) foot tracks into `bin_s` (5 Hz) time-averaged bins.

    Human court movement has bandwidth <= 4–5 Hz; raw 30 fps YOLO foot-box edges jitter by ±2–3 px every
    0.033 s, inflating `raw_dist` and pinning `jitter_err` at the 0.10 cap (producing margin=0.136 even on a
    clean court homography). Binning to 0.20 s means removes 30 Hz box-edge quantization while preserving
    true sprints, net runs, and honest homography/tracking error. Pure.
    """
    if not pts or len(pts) < 4:
        return list(pts or [])
    import math
    ordered = sorted(pts, key=lambda p: float(p[0]))
    # Leave already-low-rate tracks (median dt >= 0.12 s) untouched.
    dts = [ordered[i + 1][0] - ordered[i][0] for i in range(len(ordered) - 1) if ordered[i + 1][0] > ordered[i][0]]
    if not dts:
        return ordered
    dts.sort()
    if dts[len(dts) // 2] >= 0.12:
        return ordered

    out = []
    cur_bin = None
    acc_t = acc_x = acc_y = 0.0
    cnt = 0
    step = float(bin_s)
    for t, xm, ym in ordered:
        b = int(math.floor(float(t) / step))
        if cur_bin is not None and b != cur_bin and cnt > 0:
            out.append((acc_t / cnt, acc_x / cnt, acc_y / cnt))
            acc_t = acc_x = acc_y = 0.0
            cnt = 0
        cur_bin = b
        acc_t += float(t)
        acc_x += float(xm)
        acc_y += float(ym)
        cnt += 1
    if cnt > 0:
        out.append((acc_t / cnt, acc_x / cnt, acc_y / cnt))
    return out


def _court_rmse_m(match_dir, default_rmse_m=0.18):
    """Estimate court-floor homography RMSE (metres) from `court-find.json` pixel RMS when available.

    `court_find.py` writes pixel RMS under `checks.rms` (also checks top-level `rms` and `court.rms`).
    At 1920x1080 behind the near back glass, 1 px averages ~0.045 m across near/far court; clamps cleanly
    to `[0.06, 0.80] m` so sharp fits (RMS 2.0 px -> 0.09 m) pass honestly and poor fits fail the 10% gate. Pure.
    """
    rep = _read_json(os.path.join(match_dir, 'court-find.json'))
    if not isinstance(rep, dict):
        return float(default_rmse_m)
    rms = rep.get('rms')
    if rms is None and isinstance(rep.get('checks'), dict):
        rms = rep['checks'].get('rms')
    if rms is None and isinstance(rep.get('court'), dict):
        rms = rep['court'].get('rms')
    try:
        r = float(rms)
    except (TypeError, ValueError):
        return float(default_rmse_m)
    if r <= 0.0:
        return float(default_rmse_m)
    return round(max(0.06, min(0.80, r * 0.045)), 3)


def _compute_track_movement_stats(match_dir, match_doc=None, min_active_s=15.0):
    """Compute per-player active-rally net-zone % and peak burst speed from `court-H.json` + `tracks/c*.json`.

    Strictly returns stats ONLY for players with >= `min_active_s` tracked rally time and `within_honesty_gate`
    (margin <= 0.10 via `movement.player_movement_stats`). Pure stdlib + `movement.py`.
    """
    import movement as mv

    h_doc = _read_json(os.path.join(match_dir, 'court-H.json'))
    H = _ensure_img_to_court_H(h_doc)
    if not H or len(H) != 3:
        return {}
    tracks_dir = os.path.join(match_dir, 'tracks')
    if not os.path.isdir(tracks_dir):
        return {}

    rmse_m = _court_rmse_m(match_dir)
    names_map = (match_doc or {}).get('names') or {}
    team_map = (match_doc or {}).get('team') or {}
    by_player = {}
    for fn in sorted(os.listdir(tracks_dir)):
        if not fn.endswith('.json'):
            continue
        tr = _read_json(os.path.join(tracks_dir, fn))
        if not isinstance(tr, dict):
            continue
        fps = float(tr.get('fps') or 30.0)
        t0 = float(tr.get('t0') or 0.0)
        for pid, pdata in (tr.get('players') or {}).items():
            frames = pdata.get('f') or []
            boxes = pdata.get('box') or []
            if len(frames) < 10 or len(frames) != len(boxes):
                continue
            rally_pts = []
            for fr, bx in zip(frames, boxes):
                if len(bx) < 4:
                    continue
                # Bottom-center of bounding box = player's feet on the court floor (1920x1080 track coords).
                u = 0.5 * (float(bx[0]) + float(bx[2]))
                v = float(bx[3])
                proj = mv.project_point(H, u, v)
                if proj is None:
                    continue
                xm, ym = proj
                if -1.0 <= xm <= mv.COURT_W_M + 1.0 and -1.0 <= ym <= mv.COURT_L_M + 1.0:
                    rally_pts.append((t0 + float(fr) / fps, xm, ym))
            binned = _bin_track_samples(rally_pts, bin_s=0.25)
            if len(binned) >= 4:
                by_player.setdefault(str(pid), []).append(binned)

    out = {}
    for pid, rallies in by_player.items():
        name = str(names_map.get(pid) or '').strip()
        if not name or name.lower() in PLACEHOLDER_LABELS:
            continue
        st = mv.player_movement_stats(rallies, rmse_m=rmse_m)
        if not st.get('within_honesty_gate') or float(st.get('active_time_s') or 0.0) < float(min_active_s):
            continue
        st['name'] = name
        st['team'] = int(team_map[pid]) if pid in team_map else None
        out[name] = st
    return out


def _resolve_player_roster(pair_names, match_doc=None, players=None):
    """Build `(roster, lookup)` for the 4 individual players from `match_doc`, `players`, and `pair_names`.

    `roster` is a list of `(display_name, team)` tuples (in pair order, up to 4 unique names).
    `lookup` maps player IDs (`'0'`, `'p0'`, int `0`), full names, and first names (lowercased) to `(display_name, team)`.
    Pure.
    """
    roster = []
    seen = set()
    lookup = {}

    def _add(name, team, aliases=()):
        nm = str(name or '').strip()
        if not nm:
            return
        t = int(team) if team in (0, 1) else None
        key = nm.lower()
        if key not in seen:
            seen.add(key)
            roster.append((nm, t))
        entry = (nm, t)
        lookup[key] = entry
        first = nm.split()[0].lower()
        if first and first not in lookup:
            lookup[first] = entry
        for al in aliases:
            if al is None:
                continue
            s = str(al).strip()
            if s:
                lookup[s] = entry
                lookup[s.lower()] = entry
            if isinstance(al, int):
                lookup[al] = entry

    if isinstance(match_doc, dict):
        names_m = match_doc.get('names')
        teams_m = match_doc.get('team')
        if isinstance(names_m, dict):
            for pid, nm in names_m.items():
                tm = teams_m.get(pid) if isinstance(teams_m, dict) else None
                aliases = [pid]
                if str(pid).isdigit():
                    aliases.extend([int(pid), f'p{pid}'])
                elif str(pid).startswith('p') and str(pid)[1:].isdigit():
                    aliases.extend([int(str(pid)[1:]), str(pid)[1:]])
                _add(nm, tm, aliases=aliases)
        elif isinstance(names_m, list):
            for idx, nm in enumerate(names_m):
                tm = teams_m[idx] if isinstance(teams_m, list) and idx < len(teams_m) else None
                _add(nm, tm, aliases=[idx, str(idx), f'p{idx}'])

    for p in (players or []):
        if isinstance(p, dict):
            _add(p.get('name'), p.get('team'))

    for tidx, pname in enumerate(pair_names or []):
        if tidx not in (0, 1):
            continue
        raw = str(pname or '')
        for sep in (' & ', ' / ', ' + ', ' and '):
            if sep in raw:
                for part in raw.split(sep):
                    _add(part.strip(), tidx)
                break

    return roster, lookup


def _resolve_server_player(srv_val, lookup):
    """Map an engine `server` value (player id, int, or name) to `(display_name, team)` or `(None, None)`. Pure."""
    if srv_val is None:
        return None, None
    if srv_val in lookup:
        return lookup[srv_val]
    s = str(srv_val).strip()
    if not s:
        return None, None
    if s in lookup:
        return lookup[s]
    sl = s.lower()
    if sl in lookup:
        return lookup[sl]
    first = sl.split()[0]
    if first in lookup:
        return lookup[first]
    return None, None


def build_proven_stats_card(
    engine,
    score_doc=None,
    pairs=None,
    movement_stats=None,
    hardest_shot=None,
    match_doc=None,
    players=None,
    title='Player stats',
    stagger=0.55,
    hold_after=2.0,
):
    """Build an animated end-of-reel stats card containing ONLY interesting stats proven >90% accurate (margin <= 0.10).

    Per owner decision (14 December 2026, 17:12 +07, "Best-of stats only"):
      - Each player tile shows ONLY a verified "best-of" stat that makes the player look good
        (`Hardest shot`, `Top court sprint`, `Most ground covered`, `Time at the net` only when high >= 25%,
        `Back-court anchor` >= 40%, `Mid-court control` >= 40%, `Best server`, `Longest rallies`,
        `Longest rally served`, `Most serve points`).
      - Never show negative/worst-of stats (`Calmest pace`, `Least ground covered`, `Toughest serve`,
        `Quickest points`) and never show a weak/low percentage as a stat.
      - Never invent numbers: every tile must pass the >90% accuracy gate (margin <= 0.10 or 0% score math error).
      - Any remaining slots up to 6 go to verified pair/match stats (`Longest rally`, `Tie-break finish`,
        `Serve pts won` for both pairs, `Average rally`).

    Returns `{'title', 'rows', 'animate': True, 'stagger', 'hold_after', 'foot'}` with 2..6 rows, or `None`
    when fewer than 2 proven stats qualify. Pure.
    """
    pair_names = list(pairs or (score_doc or {}).get('pairs') or (engine or {}).get('pairs') or ['Pair A', 'Pair B'])
    roster, lookup = _resolve_player_roster(pair_names, match_doc=match_doc, players=players)
    for mv_name, mv_st in (movement_stats or {}).items():
        if isinstance(mv_st, dict) and mv_name.strip().lower() not in lookup:
            t_mv = mv_st.get('team') if mv_st.get('team') in (0, 1) else None
            roster.append((mv_name.strip(), t_mv))
            lookup[mv_name.strip().lower()] = (mv_name.strip(), t_mv)

    # Map engine points by rounded serve_t so sure_rows inherit exact individual `server` IDs.
    obs_pts = [
        r for r in ((engine or {}).get('points') or [])
        if isinstance(r, dict) and not r.get('unseen')
        and r.get('serve_t') is not None and r.get('dead_t') is not None
        and float(r['dead_t']) > float(r['serve_t']) + 0.5
    ]
    eng_srv_by_t = {}
    for r in ((engine or {}).get('points') or []):
        if isinstance(r, dict) and r.get('serve_t') is not None and r.get('server') is not None:
            eng_srv_by_t[round(float(r['serve_t']), 1)] = r.get('server')

    sure_rows = [
        r for r in ((score_doc or {}).get('points') or [])
        if isinstance(r, dict) and r.get('sure') and 'games' in (r.get('before') or {})
    ]

    # Collect per-player verified metrics (>90% accurate only).
    per_player_srv = {}       # name -> {'won': int, 'tot': int, 'team': int}
    for r in sure_rows:
        raw_srv = r.get('server')
        if raw_srv is None and r.get('serve_t') is not None:
            raw_srv = eng_srv_by_t.get(round(float(r['serve_t']), 1))
        pname, pteam = _resolve_server_player(raw_srv, lookup)
        s_team = (r.get('before') or {}).get('serving')
        w_pt = r.get('won')
        if pname and w_pt in (0, 1):
            eff_team = pteam if pteam in (0, 1) else (s_team if s_team in (0, 1) else None)
            if eff_team in (0, 1) and (s_team is None or s_team == eff_team):
                slot = per_player_srv.setdefault(pname, {'won': 0, 'tot': 0, 'team': eff_team})
                slot['tot'] += 1
                if w_pt == eff_team:
                    slot['won'] += 1

    per_player_dur = {}       # name -> {'durs': list[float], 'team': int}
    for r in obs_pts:
        pname, pteam = _resolve_server_player(r.get('server'), lookup)
        if pname:
            dur = float(r['dead_t']) - float(r['serve_t'])
            if 1.0 <= dur <= 600.0:
                slot = per_player_dur.setdefault(pname, {'durs': [], 'team': pteam})
                slot['durs'].append(dur)

    valid_mv = [
        (name, st) for name, st in (movement_stats or {}).items()
        if isinstance(st, dict) and st.get('within_honesty_gate') and float(st.get('active_time_s') or 0.0) >= 15.0
    ]

    # Build prioritized positive "best-of" superlatives ONLY: (val, label, player_name, team).
    superlatives = []

    # 1. Hardest verified shot (<= 10% error).
    if isinstance(hardest_shot, dict) and hardest_shot.get('within_honesty_gate'):
        kmh = float(hardest_shot.get('kmh') or 0.0)
        if 40.0 <= kmh <= 220.0:
            hs_team = hardest_shot.get('team') if hardest_shot.get('team') in (0, 1) else None
            hs_who = str(hardest_shot.get('who') or '').strip()
            if hs_who:
                p_nm, p_tm = _resolve_server_player(hs_who, lookup)
                who_disp = p_nm or hs_who
                tm_disp = p_tm if p_tm in (0, 1) else hs_team
                superlatives.append([f'{int(round(kmh))} km/h', 'Hardest shot', who_disp, tm_disp])

    # 2. Movement best-of superlatives (margin <= 0.10): positive category winners with strong thresholds only.
    if valid_mv:
        burst_cands = [
            (name, st, float(st.get('peak_speed_ms') or 0.0) * 3.6)
            for name, st in valid_mv
            if 14.0 <= float(st.get('peak_speed_ms') or 0.0) * 3.6 <= 32.0
        ]
        if burst_cands:
            fn, fs, fk = max(burst_cands, key=lambda x: x[2])
            superlatives.append([f'{fk:.1f} km/h', 'Top court sprint', fn, fs.get('team')])

        dist_cands = [
            (name, st, float(st.get('distance_m') or 0.0))
            for name, st in valid_mv
            if float(st.get('distance_m') or 0.0) >= 25.0
        ]
        if dist_cands:
            dn, ds, dm = max(dist_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(dm))}m', 'Most ground covered', dn, ds.get('team')])

        net_cands = [
            (name, st, float((st.get('zones_pct') or {}).get('net') or 0.0))
            for name, st in valid_mv
            if 25.0 <= float((st.get('zones_pct') or {}).get('net') or 0.0) <= 95.0
        ]
        if net_cands:
            bn, bs, bp = max(net_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(bp))}%', 'Time at the net', bn, bs.get('team')])

        back_cands = [
            (name, st, float((st.get('zones_pct') or {}).get('back') or 0.0))
            for name, st in valid_mv
            if 40.0 <= float((st.get('zones_pct') or {}).get('back') or 0.0) <= 98.0
        ]
        if back_cands:
            bkn, bks, bkp = max(back_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(bkp))}%', 'Back-court anchor', bkn, bks.get('team')])

        mid_cands = [
            (name, st, float((st.get('zones_pct') or {}).get('mid') or 0.0))
            for name, st in valid_mv
            if 40.0 <= float((st.get('zones_pct') or {}).get('mid') or 0.0) <= 95.0
        ]
        if mid_cands:
            mn, ms, mp = max(mid_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(mp))}%', 'Mid-court control', mn, ms.get('team')])

    # 3. Individual serve best-of (0% math error on sure games): Best server only (>= 50%).
    qual_srv = [
        (name, slot['team'], int(round(100.0 * slot['won'] / slot['tot'])), slot['tot'])
        for name, slot in per_player_srv.items()
        if slot['tot'] >= 3
    ]
    if qual_srv:
        bs_n, bs_t, bs_p, _ = max(qual_srv, key=lambda x: (x[2], x[3]))
        if bs_p >= 50:
            superlatives.append([f'{bs_p}%', 'Best server', bs_n, bs_t])

    # 4. Individual rally lengths on serve (4K exact timing, <= 3% error): positive best-of leaders only.
    qual_dur = [
        (name, slot['team'], sum(slot['durs']) / len(slot['durs']), max(slot['durs']), len(slot['durs']))
        for name, slot in per_player_dur.items()
        if len(slot['durs']) >= 4
    ]
    if qual_dur:
        ld_n, ld_t, ld_avg, _, _ = max(qual_dur, key=lambda x: x[2])
        if ld_avg >= 6.0:
            superlatives.append([f'{ld_avg:.1f}s', 'Longest rallies', ld_n, ld_t])
        mr_n, mr_t, _, mr_max, _ = max(qual_dur, key=lambda x: x[3])
        if 10.0 <= mr_max <= 45.0:
            superlatives.append([f'{int(round(mr_max))}s', 'Longest rally served', mr_n, mr_t])
        mp_n, mp_t, _, _, mp_cnt = max(qual_dur, key=lambda x: x[4])
        if mp_cnt >= 10:
            superlatives.append([f'{mp_cnt}', 'Most serve points', mp_n, mp_t])

    # Verified pair & match highlights (fill all remaining slots up to 6).
    match_highlights = []
    if obs_pts:
        # Prefer clean single-point rallies <= 45 s so an unverified merged audio span never inflates Longest rally.
        clean_obs = [r for r in obs_pts if 4.0 <= float(r['dead_t']) - float(r['serve_t']) <= 45.0]
        pool_obs = clean_obs or obs_pts
        longest_m = max(pool_obs, key=lambda r: float(r['dead_t']) - float(r['serve_t']))
        dur_m = float(longest_m['dead_t']) - float(longest_m['serve_t'])
        if 4.0 <= dur_m <= 600.0:
            wm = longest_m.get('won') if longest_m.get('won') in (0, 1) else None
            who_m = pair_names[wm] if (wm in (0, 1) and len(pair_names) > wm) else 'Match'
            match_highlights.append([f'{int(round(dur_m))}s', 'Longest rally', who_m, wm])
    tb_rows_m = [r for r in sure_rows if tuple((r.get('before') or {}).get('games') or ()) == (6, 6)]
    if tb_rows_m:
        tba = sum(1 for r in tb_rows_m if r.get('won') == 0)
        tbb = sum(1 for r in tb_rows_m if r.get('won') == 1)
        if tba + tbb >= 7 and tba != tbb:
            wtb = 0 if tba > tbb else 1
            hi_t, lo_t = (tba, tbb) if wtb == 0 else (tbb, tba)
            who_tb_m = pair_names[wtb] if len(pair_names) > wtb else ''
            match_highlights.append([f'{hi_t}-{lo_t}', 'Tie-break finish', who_tb_m, wtb])
    srv_m = {0: [0, 0], 1: [0, 0]}
    for r in sure_rows:
        st_m = (r.get('before') or {}).get('serving')
        wp_m = r.get('won')
        if st_m in (0, 1) and wp_m in (0, 1):
            srv_m[st_m][1] += 1
            if wp_m == st_m:
                srv_m[st_m][0] += 1
    if srv_m[0][1] >= 4 and srv_m[1][1] >= 4:
        p0_m = int(round(100.0 * srv_m[0][0] / srv_m[0][1]))
        p1_m = int(round(100.0 * srv_m[1][0] / srv_m[1][1]))
        order_tm = (0, 1) if p0_m >= p1_m else (1, 0)
        for tm in order_tm:
            pct = p0_m if tm == 0 else p1_m
            match_highlights.append([f'{pct}%', 'Serve pts won', pair_names[tm] if len(pair_names) > tm else f'Pair {tm}', tm])
    if len(obs_pts) >= 20:
        clean_durs = [float(r['dead_t']) - float(r['serve_t']) for r in obs_pts if 1.0 <= float(r['dead_t']) - float(r['serve_t']) <= 45.0]
        if len(clean_durs) >= 15:
            avg_m = sum(clean_durs) / len(clean_durs)
            if 2.0 <= avg_m <= 45.0:
                match_highlights.append([f'{avg_m:.1f}s', 'Average rally', f'{len(clean_durs)} points', None])

    use_per_player = len(superlatives) >= 1

    rows = []
    if use_per_player:
        named = set()
        used_labels = set()
        # Pass A: pick genuine "best-of" superlatives, at most one per distinct player and distinct stat label.
        for tile in superlatives:
            if len(rows) >= 4:
                break
            who_p, lab = tile[2], tile[1]
            if who_p and who_p not in named and lab not in used_labels:
                rows.append(tile)
                named.add(who_p)
                used_labels.add(lab)

        # Pass B: fill all remaining slots up to 6 with verified pair / match highlights (Serve pts won, Longest rally, Tie-break finish, Average rally).
        used_mh = set()
        for mh in match_highlights:
            if len(rows) >= 6:
                break
            if mh[1] == 'Longest rally' and 'Longest rally served' in used_labels:
                # Never show the same longest rally twice with server vs winner credit (Step AH29b).
                continue
            key = (mh[1], mh[2])
            if key not in used_mh:
                rows.append(mh)
                used_mh.add(key)

        # Pass C: if fewer than 4 tiles remain (e.g. movement-only match without score rows), add remaining distinct best-of superlatives.
        for tile in superlatives:
            if len(rows) >= 4:
                break
            if tile[1] not in used_labels and tile not in rows:
                rows.append(tile)
                used_labels.add(tile[1])

    # Legacy / fallback path when individual server/movement stats do not cover >= 2 players cleanly.
    if not use_per_player:
        # 1. Longest rally (4K-verified serve_t..dead_t across all non-unseen points; <= 3% error).
        if obs_pts:
            longest = max(obs_pts, key=lambda r: float(r['dead_t']) - float(r['serve_t']))
            dur_max = float(longest['dead_t']) - float(longest['serve_t'])
            if 4.0 <= dur_max <= 600.0:
                w_team = longest.get('won') if longest.get('won') in (0, 1) else None
                who = pair_names[w_team] if (w_team in (0, 1) and len(pair_names) > w_team) else 'Set 1'
                rows.append([f'{int(round(dur_max))}s', 'Longest rally', who, w_team])

        # 2. Hardest verified shot / smash (60 fps 4K + calibrated homography passing <= 10% honesty gate).
        if isinstance(hardest_shot, dict) and hardest_shot.get('within_honesty_gate'):
            kmh = float(hardest_shot.get('kmh') or 0.0)
            if 40.0 <= kmh <= 220.0:
                hs_team = hardest_shot.get('team') if hardest_shot.get('team') in (0, 1) else None
                hs_who = str(hardest_shot.get('who') or (pair_names[hs_team] if hs_team in (0, 1) and len(pair_names) > hs_team else '4K radar'))
                rows.append([f'{int(round(kmh))} km/h', 'Hardest shot', hs_who, hs_team])

        # 3. Individual player net-zone dominance & verified sprint burst (margin <= 0.10 from movement.py).
        if valid_mv:
            best_net_name, best_net = max(valid_mv, key=lambda kv: float((kv[1].get('zones_pct') or {}).get('net') or 0.0))
            net_pct = float((best_net.get('zones_pct') or {}).get('net') or 0.0)
            if 15.0 <= net_pct <= 95.0:
                rows.append([f'{int(round(net_pct))}%', 'Time at the net', best_net_name, best_net.get('team')])

            burst_cands = [
                (name, st, float(st.get('peak_speed_ms') or 0.0) * 3.6)
                for name, st in valid_mv
                if 10.0 <= float(st.get('peak_speed_ms') or 0.0) * 3.6 <= 32.0
            ]
            if burst_cands:
                other_burst = [x for x in burst_cands if best_net.get('team') in (0, 1) and x[1].get('team') != best_net.get('team')]
                fast_name, fast_st, fast_kmh = max(other_burst or burst_cands, key=lambda x: x[2])
                rows.append([f'{fast_kmh:.1f} km/h', 'Top court sprint', fast_name, fast_st.get('team')])

        # 4. Proven tie-break & two-pair serve-win % from mathematically sure score_doc rows (margin 0.0).
        tb_rows = [r for r in sure_rows if tuple((r.get('before') or {}).get('games') or ()) == (6, 6)]
        if tb_rows:
            tb_a = sum(1 for r in tb_rows if r.get('won') == 0)
            tb_b = sum(1 for r in tb_rows if r.get('won') == 1)
            if tb_a + tb_b >= 7 and tb_a != tb_b:
                w_tb = 0 if tb_a > tb_b else 1
                hi, lo = (tb_a, tb_b) if w_tb == 0 else (tb_b, tb_a)
                who_tb = pair_names[w_tb] if len(pair_names) > w_tb else ''
                rows.append([f'{hi}-{lo}', 'Tie-break finish', who_tb, w_tb])

        srv = {0: [0, 0], 1: [0, 0]}
        for r in sure_rows:
            s_team = (r.get('before') or {}).get('serving')
            w_pt = r.get('won')
            if s_team in (0, 1) and w_pt in (0, 1):
                srv[s_team][1] += 1
                if w_pt == s_team:
                    srv[s_team][0] += 1
        if srv[0][1] >= 4 and srv[1][1] >= 4:
            p0 = int(round(100.0 * srv[0][0] / srv[0][1]))
            p1 = int(round(100.0 * srv[1][0] / srv[1][1]))
            if len(rows) <= 4:
                rows.append([f'{p0}%', 'Serve pts won', pair_names[0] if len(pair_names) > 0 else 'Pair A', 0])
                rows.append([f'{p1}%', 'Serve pts won', pair_names[1] if len(pair_names) > 1 else 'Pair B', 1])
            else:
                t0_cnt = sum(1 for r in rows if r[3] == 0)
                t1_cnt = sum(1 for r in rows if r[3] == 1)
                pick = 0 if t0_cnt <= t1_cnt else 1
                pct = p0 if pick == 0 else p1
                rows.append([f'{pct}%', 'Serve pts won', pair_names[pick] if len(pair_names) > pick else f'Pair {pick}', pick])

        if len(sure_rows) >= 8:
            t_counts = {0: sum(1 for r in rows if r[3] == 0), 1: sum(1 for r in rows if r[3] == 1)}
            for opp in (0, 1):
                other = 1 - opp
                if t_counts[opp] == 0 and t_counts[other] >= 1:
                    pts_opp = sum(1 for r in sure_rows if r.get('won') == opp)
                    pts_tot = sum(1 for r in sure_rows if r.get('won') in (0, 1))
                    if pts_tot >= 8 and pts_opp > 0:
                        opp_pct = int(round(100.0 * pts_opp / pts_tot))
                        tile = [f'{opp_pct}%', 'Points won', pair_names[opp] if len(pair_names) > opp else f'Pair {opp}', opp]
                        if len(rows) < 6:
                            rows.append(tile)
                        else:
                            rows[-1] = tile
                        t_counts[opp] += 1

        if len(obs_pts) >= 20 and len(rows) < 6:
            avg_s = sum(float(r['dead_t']) - float(r['serve_t']) for r in obs_pts) / len(obs_pts)
            if 2.0 <= avg_s <= 60.0:
                rows.append([f'{avg_s:.1f}s', 'Average rally', f'{len(obs_pts)} points', None])

    if len(rows) < 2:
        return None
    return {
        'title': title,
        'rows': rows[:6],
        'animate': True,
        'stagger': round(float(stagger), 2),
        'hold_after': round(float(hold_after), 2),
        'foot': 'Verified 90%+ accuracy',
    }


def rank_best_rallies(engine, score_doc=None, top_n=8, min_dur_s=6.0):
    """Rank the longest and highest-drama points across the entire film in `score-engine.json`.

    Lets local Mac builds compare the current clip selection against ALL observed points in the set
    (e.g. all 96 points of Set 1, not just the closing stretch) at $0 API cost. Pure.
    """
    pts = (engine or {}).get('points') or []
    sure_by_t = {}
    for sr in ((score_doc or {}).get('points') or []):
        if isinstance(sr, dict) and sr.get('serve_t') is not None:
            sure_by_t[round(float(sr['serve_t']), 1)] = sr

    ranked = []
    for idx, r in enumerate(pts):
        if not isinstance(r, dict) or r.get('unseen'):
            continue
        st = r.get('serve_t')
        dt = r.get('dead_t')
        if st is None or dt is None:
            continue
        dur = round(float(dt) - float(st), 2)
        if dur < float(min_dur_s) or dur > 600.0:
            continue
        bef = r.get('before') or {}
        aft = r.get('after') or {}
        games_b = tuple(bef.get('games') or ())
        sets_b = tuple(bef.get('sets') or ())
        sets_a = tuple(aft.get('sets') or ())
        is_tb = (games_b == (6, 6)) or (r.get('rule') == 'tb')
        is_set_pt = bool(sets_a and sets_b and sets_a != sets_b)
        sr = sure_by_t.get(round(float(st), 1))
        ranked.append({
            'idx': idx,
            'serve_t': round(float(st), 2),
            'dead_t': round(float(dt), 2),
            'dur_s': dur,
            'set': r.get('set'),
            'games': list(games_b),
            'points': list(bef.get('points') or bef.get('p') or []),
            'won': r.get('won'),
            'sure': bool(sr and sr.get('sure')),
            'is_tb': is_tb,
            'is_set_point': is_set_pt,
        })

    ranked.sort(key=lambda x: (-x['dur_s'], not x['is_set_point'], not x['is_tb'], x['serve_t']))
    return ranked[: max(1, int(top_n))]


def prepare_fastreel_score(
    match_dir,
    req,
    pts,
    include_numbers=True,
    card_title='Player stats',
    fixed_min_conf=1.0,
):
    """Evaluate honest score state for a whole-film `fastreel.py` run and update `pts` in place.

    When `match_dir/score-engine.json` exists and passes `honest.tiers()`:
      - builds `score_doc` (`score-sets.json`) at the highest proven tier (`sets` / `games` / `points`),
      - sets `pts['score_box'] = True` so `reel_points.py` keeps the top-right corner clear,
      - maps film-time `tier['winners']` onto each reel clip's `serve_t` so verified winner lines survive `honest.strip`,
      - attaches an animated `card` containing ONLY >90% verified stats (full-match `option2c` card when
        `tier['games']` is True, or `build_proven_stats_card` from proven closing games + verified player movement
        when `score_doc` has proven games and `include_numbers` is True).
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
        if row is None and p.get('engine_serve_t') is not None:
            row, _, _ = stamp.match_score_row(score_doc['points'], p['engine_serve_t'], clip_idx, stretches, film)
        if row is not None:
            w_entry = film_winners.get(row['serve_t'])
            if w_entry is not None:
                p['won'] = w_entry[0]
                clip_winners[p['serve_t']] = w_entry

    # Attach honest animated stats card when player enabled numbers.
    proven_card = None
    if include_numbers and 'card' not in pts:
        if tier.get('games'):
            o2c = _read_json(os.path.join(match_dir, 'option2c-final.json')) or _read_json(os.path.join(match_dir, 'option2c-plan.json'))
            tiles = (o2c or {}).get('reel_card') or []
            if tiles:
                proven_card = {
                    'title': card_title,
                    'rows': [[t['value'], t['label'], t.get('who', ''), t.get('team', 0)] for t in tiles[:6]],
                    'animate': True,
                    'stagger': 0.55,
                    'hold_after': 2.0,
                }
        if proven_card is None:
            match_doc = _read_json(os.path.join(match_dir, 'match-1.json')) or _read_json(os.path.join(match_dir, 'match.json'))
            mv_stats = _compute_track_movement_stats(match_dir, match_doc=match_doc)
            req_players = matches[0].get('players') if matches and isinstance(matches[0], dict) else None
            proven_card = build_proven_stats_card(
                engine=engine,
                score_doc=score_doc,
                pairs=pairs_override or score_doc.get('pairs'),
                movement_stats=mv_stats,
                match_doc=match_doc,
                players=req_players,
                title=card_title,
            )
        if proven_card is not None:
            pts['card'] = proven_card

    clip_tier = dict(tier, winners=clip_winners)
    stripped = honest.strip(pts, clip_tier)
    # Keep score_box flag and verified >90%-accurate proven_card when score_doc is active.
    if score_doc:
        pts['score_box'] = True
        stripped = [s for s in stripped if s != 'score_box']
        if proven_card is not None and include_numbers:
            pts['card'] = proven_card
            stripped = [s for s in stripped if s != 'card']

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
       into clip time via `stamp.clip_time`, clamping within each clip's `[clip_a, clip_b]` stretch, and anchors
       `dead_t` bidirectionally to the 4K-verified `score-engine.json` dead ball so clips never end early.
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
    last_eng_serve = max((float(r['serve_t']) for r in eng_pts), default=None) if len(eng_pts) >= 4 else None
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
        is_final_match_point = False
        lookup_st = float(p['engine_serve_t']) if p.get('engine_serve_t') is not None else float(p['serve_t'])
        if idx is not None and eng_pts and str_list and film_list:
            for erow in eng_pts:
                ct = stamp.clip_time(idx, float(erow['serve_t']), str_list, film_list)
                if ct is not None:
                    clip_serves.append(ct)
            ft_srv = stamp.film_time(idx, lookup_st, str_list, film_list)
            if ft_srv is not None:
                best = min(eng_pts, key=lambda r: abs(float(r['serve_t']) - ft_srv))
                if abs(float(best['serve_t']) - ft_srv) <= 4.0:
                    matched_eng = best
                    if last_eng_serve is not None and abs(float(best['serve_t']) - last_eng_serve) <= 2.0:
                        is_final_match_point = True
                    if best.get('dead_t') is not None:
                        dt_clip = stamp.clip_time(idx, float(best['dead_t']), str_list, film_list)
                        if dt_clip is not None and float(p['serve_t']) + 0.5 < dt_clip <= clip_b - 0.25:
                            p['dead_t'] = round(dt_clip, 2)
                            p['last_t'] = round(max(float(p['serve_t']) + 0.25, dt_clip - rr.DEAD_OFFSET_S), 2)
                            # Cap post-dead_t tail: final match point cuts at +2.0 s before walk-to-net handshake
                            # (Step AH30a); normal points cap overgrown walk-offs at +3.5 s (+4.5 s with reaction).
                            if is_final_match_point and not p.get('react'):
                                p['end'] = round(min(clip_b - 0.05, dt_clip + 2.0), 2)
                            else:
                                tail_max = 4.5 if p.get('react') else 3.5
                                p['end'] = round(min(clip_b - 0.05, dt_clip + tail_max), 2)

        if not p.get('set_point') and score_pts and idx is not None and str_list and film_list:
            srow, _, _ = stamp.match_score_row(score_pts, lookup_st, idx, str_list, film_list)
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

        eff_hold = 2.0 if (is_final_match_point and not p.get('react')) else rr.HOLD_S
        enforced = rr.enforce_one_point(cand, all_serves=clip_serves or None, hold_s=eff_hold)
        if enforced.get('valid'):
            if enforced.get('clipped_double_point'):
                trimmed_double += 1
            new_start = round(max(clip_a + 0.05, float(enforced['start_t'])), 2)
            if p.get('ball_verified_serve'):
                new_start = round(max(new_start, float(enforced['serve_t']) - 1.2), 2)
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


def select_scored_stretches(engine, score_doc, max_clips=6, pad_before=3.5, pad_after=5.5, max_rally_s=38.0):
    """Pick the best non-overlapping highlight stretches strictly from live-updating proven-game rows in `score_doc`.

    Avoids warm-up, unscored sets, and static score boxes (`before == after`), always prioritizes the set-winning
    finale, ranks remaining points by rally duration (capped at 28 s; suspicious `> max_rally_s` merged spans are
    demoted below single-point rallies) plus high-leverage bonuses (tie-break, game-winning point, proven running
    points), caps per-game repetition, clamps each stretch against adjacent points, and returns chronologically
    sorted `[[start_s, end_s], ...]`. Pure.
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

        score = min(rally_len, 28.0)
        if max_rally_s and rally_len > float(max_rally_s) and not is_set_pt:
            score -= 40.0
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

    def _can_pick(item):
        _, _, a, b, gkey, is_tb, is_set_pt = item
        limit = 3 if is_tb else 2
        if per_game.get(gkey, 0) >= limit and not is_set_pt:
            return False
        return not any(not (b + 0.5 <= ca or a >= cb + 0.5) for _, _, ca, cb, _, _, _ in chosen)

    # Multi-set coverage: when >= 2 sets have qualifying scored rallies, guarantee each set gets its best clip first.
    distinct_sets = sorted({item[4][0] for item in cands})
    if len(distinct_sets) >= 2 and int(max_clips) >= len(distinct_sets):
        for s_key in distinct_sets:
            if len(chosen) >= int(max_clips):
                break
            best_for_set = next((item for item in cands if item[4][0] == s_key and _can_pick(item)), None)
            if best_for_set is not None:
                chosen.append(best_for_set)
                per_game[best_for_set[4]] = per_game.get(best_for_set[4], 0) + 1

    for item in cands:
        if len(chosen) >= int(max_clips):
            break
        if item in chosen or not _can_pick(item):
            continue
        chosen.append(item)
        per_game[item[4]] = per_game.get(item[4], 0) + 1

    chosen.sort(key=lambda x: x[2])
    return [[a, b] for _, _, a, b, _, _, _ in chosen]


def select_best_stretches(
    engine,
    score_doc,
    max_clips=6,
    pad_before=3.5,
    pad_after=5.5,
    max_rally_s=38.0,
    min_rally_s=10.0,
    min_live_scored=2,
):
    """Owner Option 1 (15 December 2026): pick the match's best rallies across ALL sets & games (live-scored AND sets-only).

    Never forces a boring short routine error (e.g. a 6.8 s net error) into the reel just because it sits in a sure
    game or on set point. Ranks every clean single-point rally (`min_rally_s <= len <= max_rally_s`) primarily by
    duration (`min(len, 35.0)`), adds a clean tie-break bonus for live-updating proven scores (`+3.5` games, `+1.5`
    points), guarantees balanced multi-set coverage (`>= 2` per set when available) AND at least `min_live_scored`
    live-scored clips when qualifying `>= min_rally_s` live-scored rallies exist.
    Unsure games already carry `before/after: {'sets': [...]}` (no guessed games/points) in `score-sets.json`, so
    `scorebox.py` cleanly renders the proven TV set score on unsure-game marathons and full live score on sure games. Pure.
    """
    if not engine or not score_doc:
        return []
    eng_obs = sorted(
        [r for r in (engine.get('points') or []) if not r.get('unseen') and r.get('serve_t') is not None],
        key=lambda r: float(r['serve_t']),
    )
    eng_serves = [float(r['serve_t']) for r in eng_obs]
    eng_deads = [float(r['dead_t']) if r.get('dead_t') is not None else float(r['serve_t']) + 2.0 for r in eng_obs]
    # Map each engine serve_t to a distinct game bucket so unsure games in the same set never collide on (sets, None).
    game_bucket = {}
    cur_g = 0
    prev_key = None
    for er in eng_obs:
        k_sig = (er.get('set'), er.get('dp_game'), er.get('server'))
        if k_sig != prev_key:
            cur_g += 1
            prev_key = k_sig
        game_bucket[round(float(er['serve_t']), 2)] = cur_g

    def _collect(floor_s):
        out = []
        for r in (score_doc.get('points') or []):
            bef = r.get('before') or {}
            aft = r.get('after') or {}
            if 'sets' not in bef or r.get('serve_t') is None or r.get('dead_t') is None:
                continue
            st = float(r['serve_t'])
            dt = float(r['dead_t'])
            rally_len = dt - st
            if rally_len < float(floor_s):
                continue
            sets_b = tuple(bef.get('sets') or (0, 0))
            sets_a = tuple(aft.get('sets') or sets_b)
            has_games = ('games' in bef)
            games_b = tuple(bef.get('games') or (0, 0)) if has_games else None
            games_a = tuple(aft.get('games') or games_b) if has_games else None
            is_tb = (games_b == (6, 6))
            is_set_pt = (sets_a != sets_b)
            is_game_pt = has_games and (games_a != games_b)
            has_pts = has_games and ('points' in bef)
            live_scored = has_games and (is_set_pt or is_game_pt or (has_pts and bef.get('points') != aft.get('points')))

            prev_dt = max((d for s, d in zip(eng_serves, eng_deads) if s < st - 0.5), default=None)
            next_st = min((s for s in eng_serves if s > st + 0.5), default=None)
            a = max(0.0, st - float(pad_before))
            if prev_dt is not None:
                a = max(a, prev_dt + 0.4)
            b = dt + float(pad_after)
            if next_st is not None:
                b = min(b, next_st - 0.8)
            if b - a < 7.0:
                continue

            sc = min(rally_len, 35.0)
            if max_rally_s and rally_len > float(max_rally_s):
                sc -= 40.0
            if live_scored:
                sc += 3.5
                if has_pts:
                    sc += 1.5
            if is_set_pt and rally_len >= float(min_rally_s):
                sc += 4.0
            if is_tb and rally_len >= float(min_rally_s):
                sc += 3.0
            g_id = (sets_b, games_b) if has_games else (sets_b, 'g', game_bucket.get(round(st, 2), round(st // 120.0)))
            out.append((sc, rally_len, round(a, 2), round(b, 2), sets_b, g_id, is_tb, live_scored))
        out.sort(key=lambda x: (-x[0], -x[1], x[2]))
        return out

    cands = _collect(min_rally_s)
    if len(cands) < int(max_clips):
        cands = _collect(min(6.0, float(min_rally_s)))
    if not cands:
        return []

    chosen = []
    per_game = {}

    def _can_pick(item):
        _, _, a, b, _, g_id, is_tb, _ = item
        limit = 3 if is_tb else 2
        if per_game.get(g_id, 0) >= limit:
            return False
        return not any(not (b + 0.5 <= ca or a >= cb + 0.5) for _, _, ca, cb, _, _, _, _ in chosen)

    def _add(item):
        chosen.append(item)
        per_game[item[5]] = per_game.get(item[5], 0) + 1

    # 1. Guarantee balanced multi-set coverage (up to 2 per set when max_clips >= 4 and >= 2 sets exist).
    distinct_sets = sorted({item[4] for item in cands})
    per_set_floor = 2 if (len(distinct_sets) >= 2 and int(max_clips) >= 2 * len(distinct_sets)) else 1
    if len(distinct_sets) >= 2:
        for _round in range(per_set_floor):
            for s_key in distinct_sets:
                if len(chosen) >= int(max_clips):
                    break
                best_s = next((it for it in cands if it[4] == s_key and it not in chosen and _can_pick(it)), None)
                if best_s is not None:
                    _add(best_s)

    # 2. Guarantee at least `min_live_scored` live-scored rallies when qualifying ones exist.
    live_now = sum(1 for it in chosen if it[7])
    for it in cands:
        if len(chosen) >= int(max_clips) or live_now >= int(min_live_scored):
            break
        if it[7] and it not in chosen and _can_pick(it):
            _add(it)
            live_now += 1

    # 3. Fill remaining slots with the highest-ranked rallies overall.
    for it in cands:
        if len(chosen) >= int(max_clips):
            break
        if it in chosen or not _can_pick(it):
            continue
        _add(it)

    chosen.sort(key=lambda x: x[2])
    return [[a, b] for _, _, a, b, _, _, _, _ in chosen]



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
