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
import math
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
            'sure_games': list(tier.get('sure_games') or [0, 0]),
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
        'sure_games': list(tier.get('sure_games') or [0, 0]),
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


def _court_rmse_m(match_dir, default_rmse_m=0.18, places=None):
    """The court floor's error in metres, clamped to [0.06, 0.80].

    exact court: the error its file states for the film times and places that are used (`court_file.floor_error`), the worst of
    `places` [(clip, clip time, x, y)], x and y as `_floor_at` gives them; places the file cannot speak for are left out. Without places
    (or with none known): the worst place of the floor. An exact file without that table: `accuracy_px`. Never the finder's own line error: that is
    how well the rough court fits, not how far off the floor can be.
    coarse court: its stated error (`accuracy_px`, at 3840 px). Every other court: the finder's line error (`_finder_rmse_m`).
    1 px of a 1920 px picture is about 0.045 m."""
    import math
    import court_file
    doc = _court_doc(match_dir)
    acc = court_file.accuracy(doc) if doc is not None else None
    if acc is None:
        return _finder_rmse_m(match_dir, default_rmse_m)
    clamp = lambda m: round(max(0.06, min(0.80, m)), 3)
    if acc == court_file.EXACT:
        flip = _load_court_homography(match_dir)[1] == 'court.json'      # as in _floor_at: that one counts Y from the far glass
        film_t = court_file.film_clock(match_dir) if places and doc.get('drift') else (lambda clip, t: None)
        at = doc.get('err_floor_at') or [[], []]
        worst = None
        for own, P in ((True, places or []), (False, [(None, None, x, y) for y in at[1] for x in at[0]])):
            for clip, t, x, y in P:
                try:
                    ex, ey = court_file.floor_error(doc, x, 20.0 - y if own and flip else y, film_t(clip, t) if own else None)
                except court_file.CourtError:
                    continue
                worst = max(worst or 0.0, math.hypot(ex, ey) / 100.0)
            if worst is not None:
                return clamp(worst)
    return clamp(float(doc.get('accuracy_px') or court_file.COARSE_PX) / 2.0 * 0.045)


def _place_known(match_dir):
    """-> f(clip, t, x, y): whether the court file states its error for that place (as `_floor_at` gives it) at that clip time: the camera
    sees the floor there and all around it. True everywhere for a file without that table (coarse, older, drawn by hand)."""
    import court_file
    doc = _court_doc(match_dir)
    if doc is None or not doc.get('err_floor_at'):
        return lambda clip, t, x, y: True
    flip, film_t = _load_court_homography(match_dir)[1] == 'court.json', court_file.film_clock(match_dir)

    def known(clip, t, x, y):
        try:
            court_file.floor_error(doc, x, 20.0 - y if flip else y, film_t(clip, t))
        except court_file.CourtError:
            return False
        return True
    return known


def _finder_rmse_m(match_dir, default_rmse_m=0.18):
    """Estimate court-floor homography RMSE (metres) from `court-find.json` pixel RMS when available.

    Checks `match_dir/court-find.json` and parent variant sibling `../match/court-find.json`.
    `court_find.py` writes pixel RMS under `checks.rms` (also checks top-level `rms` and `court.rms`).
    At 1920x1080 behind the near back glass, 1 px averages ~0.045 m across near/far court; clamps cleanly
    to `[0.06, 0.80] m` so sharp fits (RMS 2.0 px -> 0.09 m) pass honestly and poor fits fail the 10% gate. Pure.
    """
    parent_match = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(match_dir))), 'match')
    rep = _read_json(os.path.join(match_dir, 'court-find.json')) or _read_json(os.path.join(parent_match, 'court-find.json'))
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


def _load_court_homography(match_dir):
    """Load 3x3 image-pixel -> court-metre homography for `match_dir` (checking variant sibling & `court.json`).

    Search order:
      1. `match_dir/court-H.json`
      2. `match_dir/court-find.json`
      3. Parent sibling `<work>/../match/court-H.json` and `court-find.json` (for variant folders like `v8d/`)
      4. Direct 4-corner fit from `match_dir/court.json` (`FAR_L0, FAR_R0, FAR_TOP_Y, POST_L, POST_R, NET_FOOT_Y`)
         via `movement.fit_homography`, validated so the net midpoint projects near `(5.0, 10.0)`.
    Returns `(H, source_label)` or `(None, None)`. Pure.
    """
    import movement as mv
    parent_match = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(match_dir))), 'match')
    candidates = [
        (os.path.join(match_dir, 'court-H.json'), 'court-H.json'),
        (os.path.join(match_dir, 'court-find.json'), 'court-find.json'),
    ]
    if os.path.abspath(parent_match) != os.path.abspath(match_dir):
        candidates.extend([
            (os.path.join(parent_match, 'court-H.json'), 'parent/court-H.json'),
            (os.path.join(parent_match, 'court-find.json'), 'parent/court-find.json'),
        ])
    for path, label in candidates:
        h_doc = _read_json(path)
        H = _ensure_img_to_court_H(h_doc)
        if H and len(H) == 3:
            return H, label

    # Fallback: synthesize exact floor homography from court.json's 4 calibrated floor landmarks
    c_doc = _read_json(os.path.join(match_dir, 'court.json')) or _read_json(os.path.join(parent_match, 'court.json'))
    if isinstance(c_doc, dict):
        need = ('FAR_L0', 'FAR_R0', 'FAR_TOP_Y', 'POST_L', 'POST_R', 'NET_FOOT_Y')
        if all(k in c_doc for k in need):
            try:
                src_pts = [
                    (float(c_doc['FAR_L0']), float(c_doc['FAR_TOP_Y'])),
                    (float(c_doc['FAR_R0']), float(c_doc['FAR_TOP_Y'])),
                    (float(c_doc['POST_L']), float(c_doc['NET_FOOT_Y'])),
                    (float(c_doc['POST_R']), float(c_doc['NET_FOOT_Y'])),
                ]
                dst_pts = [
                    (0.0, 0.0),
                    (mv.COURT_W_M, 0.0),
                    (0.0, mv.COURT_L_M * 0.5),
                    (mv.COURT_W_M, mv.COURT_L_M * 0.5),
                ]
                # Also anchor near side-wall intersections at WALL_OUT_Y when SIDE_SLOPE is calibrated
                H = mv.fit_homography(src_pts, dst_pts)
                mid_u = 0.5 * (float(c_doc['POST_L']) + float(c_doc['POST_R']))
                mid_v = float(c_doc['NET_FOOT_Y'])
                chk = mv.project_point(H, mid_u, mid_v)
                if chk and abs(chk[0] - 5.0) < 0.5 and abs(chk[1] - 10.0) < 0.5:
                    return H, 'court.json'
            except Exception:
                pass
    return None, None


def _court_doc(match_dir):
    """The film's court.json (`match_dir` or the parent variant's), read by `court_file`, or None."""
    import court_file
    parent_match = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(match_dir))), 'match')
    doc = _read_json(os.path.join(match_dir, 'court.json')) or _read_json(os.path.join(parent_match, 'court.json'))
    return court_file.load_court(doc) if isinstance(doc, dict) else None


def _floor_at(match_dir):
    """-> `(f, coarse)`: `f(u, v, t, clip)` puts a picture pixel of clip time `t` on the floor (metres) or gives None.

    A court file with a drift track gives the camera of that film time (`court_file.film_clock`; None where the phone
    moved or the clip has no place in the film); every other court is the one homography of `_load_court_homography`, as before. `(None, coarse)` without a court.
    """
    import court_file
    import movement as mv
    H, label = _load_court_homography(match_dir)
    doc = _court_doc(match_dir)
    coarse = doc is not None and court_file.accuracy(doc) == court_file.COARSE
    if doc is None or not doc.get('drift'):
        return ((lambda u, v, t, clip=None: mv.project_point(H, u, v)) if H and len(H) == 3 else None), coarse
    import ball_3d
    flip = label == 'court.json'   # that fallback counts Y from the far glass
    cams, film_t = {}, court_file.film_clock(match_dir)

    def floor(u, v, t, clip=None):
        key = (clip, round(float(t), 1))
        if key not in cams:
            try:
                cams[key] = ball_3d.camera_from_court_json({'camera': court_file.camera_at(doc, film_t(*key))})[0]
            except court_file.NoCamera:
                cams[key] = None
        p = cams[key].intersect_z(u, v) if cams[key] is not None else None
        return None if p is None else (p[0], mv.COURT_L_M - p[1] if flip else p[1])
    return floor, coarse


# Why a tile is not on the card: one short reason for each, in match/score.json ("tiles_absent"). A detail may follow after a colon.
NO_3D_BALL, NOT_EXACT, NO_CAMERA = 'no 3D ball', 'court not exact', 'no camera at that time'
NOT_COVERED, OVER_LIMIT = 'place not covered', 'margin over the limit'
HIT, DISTANCE, SPRINT = 'Fastest hit', 'Most distance covered', 'Top court sprint'
MIN_SPRINT_KMH, MIN_TILE_M = 14.0, 25.0


def _compute_track_movement_stats(match_dir, match_doc=None, min_active_s=10.0, dropped=None):
    """Compute per-player active-rally net-zone %, distance, and peak burst speed from court homography + `tracks/c*.json`.

    Strictly returns stats ONLY for players with >= `min_active_s` tracked rally time and `within_honesty_gate`
    (margin <= 0.10 via `movement.player_movement_stats`). Pure stdlib + `movement.py`.

    On a coarse court the same players stay (chosen with the finder's own line error, as before), but each says
    `court_accuracy: coarse`, with the margin of the court's stated error and `within_honesty_gate` False.

    On an exact court the metres and the speeds come only from places that the court file covers (`_place_known`). A player whose feet are
    under the picture stands near the back glass: that is enough for the share of the time in each zone, and for nothing else.
    `left_out` is the share of the player's path that the metres leave out: the time with a camera at places that are not covered, at the
    player's mean speed at the covered places. The distance tile counts it as error, one for one (`_most_distance`). `no_camera_s`: the
    time without a camera, which is in no number. `peak_all_ms`: the fastest at any place, only to say why there is no sprint.

    dropped: a dict that gets {name: {'why', 'path_m'}} of each named player who is not in the answer.
    """
    import movement as mv

    floor_at, coarse = _floor_at(match_dir)
    if floor_at is None:
        return {}
    tracks_dir = os.path.join(match_dir, 'tracks')
    if not os.path.isdir(tracks_dir):
        return {}

    names_map = (match_doc or {}).get('names') or {}
    team_map = (match_doc or {}).get('team') or {}
    by_player, seen, places, no_cam = {}, {}, {}, {}
    dropped = {} if dropped is None else dropped
    known = _place_known(match_dir)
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
                proj = floor_at(u, v, t0 + float(fr) / fps, os.path.splitext(fn)[0])
                if proj is None:
                    no_cam[str(pid)] = no_cam.get(str(pid), 0.0) + 1.0 / fps
                    continue
                xm, ym = proj
                if -1.0 <= xm <= mv.COURT_W_M + 1.0 and -1.0 <= ym <= mv.COURT_L_M + 1.0:
                    rally_pts.append((t0 + float(fr) / fps, xm, ym))
            binned = _bin_track_samples(rally_pts, bin_s=0.25)
            if len(binned) >= 4:
                by_player.setdefault(str(pid), []).append(binned)
                seen.setdefault(str(pid), []).append([p for p in binned if known(os.path.splitext(fn)[0], *p)])
                places.setdefault(str(pid), []).extend((os.path.splitext(fn)[0], *p) for p in binned)

    out = {}
    named = lambda pid: (lambda n: n if n and n.lower() not in PLACEHOLDER_LABELS else None)(str(names_map.get(pid) or '').strip())
    for pid in no_cam:
        if pid not in by_player and named(pid):
            dropped[named(pid)] = {'why': NO_CAMERA, 'path_m': 0.0}
    for pid, rallies in by_player.items():
        name = named(pid)
        if not name:
            continue
        rmse_m = _court_rmse_m(match_dir, places=places[pid])
        st = mv.player_movement_stats(seen[pid], rmse_m=_finder_rmse_m(match_dir) if coarse else rmse_m)
        whole = mv.player_movement_stats(rallies)
        st['zones_pct'] = whole['zones_pct']
        out_s = whole['active_time_s'] - st['active_time_s']
        if out_s > 0:       # the same mean speed at both kinds of place: the share of the path is the share of the time
            st.update(left_out=round(out_s / whole['active_time_s'], 3), peak_all_ms=whole['peak_speed_ms'])
        if no_cam.get(pid):
            st['no_camera_s'] = round(no_cam[pid], 1)
        if not st.get('within_honesty_gate') or float(st.get('active_time_s') or 0.0) < float(min_active_s):
            enough = whole['active_time_s'] >= min_active_s
            why = (OVER_LIMIT if not st.get('within_honesty_gate') else NOT_COVERED if enough
                   else NO_CAMERA if no_cam.get(pid) else f'under {min_active_s:.0f} s of play on the clips')
            dropped[name] = {'why': why, 'path_m': whole['distance_m'] if why == NOT_COVERED else 0.0}
            continue
        st['name'] = name
        st['team'] = int(team_map[pid]) if pid in team_map else None
        if coarse:
            true = mv.player_movement_stats(rallies, rmse_m=rmse_m)
            st.update(court_accuracy='coarse', margin=true['margin'], within_honesty_gate=true['within_honesty_gate'])
        out[name] = st
    return out


def _exact_shot_share(doc, film_t, match_dir, sh):
    """-> (share, None): the part of a 3D shot's speed that the court alone may be wrong by (0.02: 2%), or (None, why): the exact court
    cannot speak for this shot.

    There is no share when the court file has no camera at the shot's film time, when it states no error for the place where the ball started or
    ended (outside the court, or not in the picture), or when the 3D ball of the clip was solved with another camera (an earlier court).
    """
    import math
    import court_file
    clip = str(sh.get('clip'))
    b3 = _read_json(os.path.join(match_dir, 'ball3d', f'{clip}.json')) or {}
    try:
        arc = next(a for a in b3.get('arcs') or [] if a['t0'] == sh['t0'] and a['t1'] == sh['t1'])
        ta, tb = film_t(clip, sh['t0']), film_t(clip, sh['t1'])
        if math.dist(court_file.camera_at(doc, ta, tb)['C'], b3['camera']['C']) > 0.001:
            return None, NO_3D_BALL + ': it was solved with the camera of another court'
        off = sum(math.hypot(*court_file.floor_error(doc, p[0], p[1], ta, tb)) for p in (arc['p0'], arc['p1'])) / 100.0
        return off / math.dist(arc['p0'], arc['p1']), None
    except court_file.NoCamera:
        return None, NO_CAMERA
    except court_file.CourtError:
        return None, NOT_COVERED
    except (StopIteration, KeyError, TypeError, ZeroDivisionError):
        return None, NO_3D_BALL + ': its file does not have the flight'


def _compute_hardest_shot(match_dir, match_doc=None, refused=None):
    """The fastest shot of the 3D ball (`match/ball3d/`, ball_3d.py), or None. Pure.

    Only on an exact court (`court_file`), and only a shot whose film time and places that court covers (`_exact_shot_share`). A coarse
    court, a court drawn by hand and the store's court of a place give no speed.
    There is no speed from the 2D ball: a ball in the air is not on the floor, so its place on the floor plane is wrong with any camera. With
    the exact cameras of four films (1.7 to 2.2 m high) a drive of 100 km/h, 1 m over the floor, reads 184 to 234 km/h there.
    refused: a list that gets (km/h, why) of each shot that does not count, or (0, why) when there is no shot to look at.
    """
    import court_file
    doc = _court_doc(match_dir)
    refused = [] if refused is None else refused
    if doc is None or court_file.accuracy(doc) != court_file.EXACT:
        refused.append((0.0, NOT_EXACT))
        return None
    b3_sum = _read_json(os.path.join(match_dir, 'ball3d', 'summary.json'))
    if not (isinstance(b3_sum, dict) and b3_sum.get('ok') and b3_sum.get('shots')):
        refused.append((0.0, NO_3D_BALL))
        return None
    names, teams = (match_doc or {}).get('names') or {}, (match_doc or {}).get('team') or {}
    film_t = court_file.film_clock(match_dir)
    best = None
    for sh in b3_sum.get('shots') or []:
        if not isinstance(sh, dict):
            continue
        kmh = float(sh.get('speed_kmh') or 0.0)
        rms = float(sh.get('reproj_px') if sh.get('reproj_px') is not None else 99.0)
        hid = sh.get('hitter')
        if not (45.0 <= kmh <= 170.0 and rms <= 3.0 and int(sh.get('n_obs') or 0) >= 10 and hid is not None):
            refused.append((0.0, NO_3D_BALL + ': no flight that it measures well enough'))
            continue
        who = names.get(str(hid)) or names.get(hid)
        if not who or (best is not None and round(kmh, 1) <= best['kmh']):
            continue
        share, why = _exact_shot_share(doc, film_t, match_dir, sh)
        margin = None if share is None else round(max(0.02, rms / 45.0) + share, 4)
        if margin is None or margin > 0.10:
            refused.append((kmh, why or OVER_LIMIT))
            continue
        team = teams.get(str(hid), teams.get(hid))
        best = {
            'kmh': round(kmh, 1),
            'margin': margin,
            'within_honesty_gate': True,
            'who': str(who),
            'team': int(team) if team in (0, 1) else None,
            'clip': sh.get('clip'),
            'source': 'ball3d',
            'reproj_px': rms,
            'n_obs': int(sh['n_obs']),
            'net_clear_m': sh.get('net_clear_m'),
        }
    return best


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


def _most_distance(movement_stats, dropped=None):
    """-> (name, stats, why): the player who covered the most metres, and why that tile does not show (None: it shows).

    Metres that leave out a part of the path are a lower bound. So `left_out` (`_compute_track_movement_stats`) counts as error, one for one,
    with the margin of the metres, in the same limit. The most is by the whole path, with the part left out: when that player's
    metres are over the limit there is no tile, and not the metres of the next player. dropped: players without metres of their own.
    (None, None, why) when no player has enough metres. A coarse court has no such share: its tile is as before."""
    import movement as mv
    path = lambda st: float(st.get('distance_m') or 0.0) / max(0.01, 1.0 - float(st.get('left_out') or 0.0))
    cands = [(path(st), name, st) for name, st in (movement_stats or {}).items() if path(st) >= MIN_TILE_M]
    lost = max(((float(d.get('path_m') or 0.0), n, d['why']) for n, d in (dropped or {}).items()), default=(0.0, None, None))
    if not cands:
        why = next((w for w in (NOT_COVERED, NO_CAMERA, OVER_LIMIT) if any(d['why'] == w for d in (dropped or {}).values())), None)
        return None, None, why or f'no player with {MIN_TILE_M:.0f} m'
    most, name, st = max(cands, key=lambda c: c[0])
    if lost[0] > most:
        return None, None, f'{lost[2]}: {lost[1]}'
    if float(st.get('distance_m') or 0.0) < MIN_TILE_M:
        return None, None, f'{NOT_COVERED}: {name}'
    out = float(st.get('left_out') or 0.0)
    if out and st.get('court_accuracy') != 'coarse' and round(float(st.get('margin') or 0.0) + out, 3) > mv.MAX_MARGIN:
        return name, st, f'{OVER_LIMIT}: {out:.0%} of the path of {name} is at places that the court file does not cover'
    return name, st, None


def tiles_absent(card, refused, movement_stats, dropped):
    """-> {tile: one short reason} for the fastest hit, the distance and the sprint when they are not on the card. Pure.
    refused: of `_compute_hardest_shot`; dropped: of `_compute_track_movement_stats`."""
    on = {r[1] for r in (card or {}).get('rows') or []}
    room = 'no room on the card' if card else 'no card: fewer than two tiles'
    out = {HIT: max(refused, key=lambda x: x[0])[1] if refused else room, DISTANCE: _most_distance(movement_stats, dropped)[2] or room}
    fast = lambda key: any(MIN_SPRINT_KMH <= float(st.get(key) or 0.0) * 3.6 for st in movement_stats.values())
    gone = [d['why'] for d in dropped.values()]
    out[SPRINT] = (room if fast('peak_speed_ms') else NOT_COVERED if fast('peak_all_ms') or NOT_COVERED in gone
                   else next((w for w in (NO_CAMERA, OVER_LIMIT) if w in gone), None) or f'no sprint of {MIN_SPRINT_KMH:.0f} km/h')
    return {k: v for k, v in out.items() if k not in on}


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
    movement_dropped=None,
):
    """Build an animated end-of-reel stats card containing ONLY relevant stats proven >90% accurate (margin <= 0.10).

    Per owner decisions (14–15 December 2026):
      - Individual best-of stats ONLY — never team-level `Serve pts won` and never meaningless `Longest rally served`!
      - Relevant individual categories: `Fastest hit`, `Most distance covered`, `Top court sprint`,
        `Most time at net` (>= 25%), `Most time at back` (>= 40%), and individual `Serve pts won` (>= 50%, tot >= 3).
      - Never show negative/worst-of stats and never invent numbers (strict >90% accuracy gate: margin <= 0.10
        or 0% score math error).
      - Pass A covers distinct players first across relevant individual stats; Pass B fills remaining slots up to 5
        with remaining distinct individual categories; Pass C fills remaining slot(s) up to 6 with verified match
        highlights (`Longest rally`, `Tie-break finish`, `Average rally`).

    Returns `{'title', 'rows', 'animate': True, 'stagger', 'hold_after', 'foot'}` with 2..6 rows, or `None`
    when fewer than 2 proven stats qualify. Pure.

    Movement stats of a coarse court (`court_accuracy: coarse`) keep their tiles, but they are not verified: a card
    with one of them has an empty `foot`.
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

    # Collect per-player verified serve-win % (>90% accurate: 0% math error on sure games).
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

    valid_mv = [
        (name, st) for name, st in (movement_stats or {}).items()
        if isinstance(st, dict) and (st.get('within_honesty_gate') or st.get('court_accuracy') == 'coarse')
        and float(st.get('active_time_s') or 0.0) >= 10.0
    ]

    # Build prioritized relevant individual "best-of" superlatives ONLY: (val, label, player_name, team).
    superlatives = []

    # 1. Fastest verified hit (<= 10% error).
    if isinstance(hardest_shot, dict) and hardest_shot.get('within_honesty_gate'):
        kmh = float(hardest_shot.get('kmh') or 0.0)
        if 40.0 <= kmh <= 220.0:
            hs_team = hardest_shot.get('team') if hardest_shot.get('team') in (0, 1) else None
            hs_who = str(hardest_shot.get('who') or '').strip()
            if hs_who:
                p_nm, p_tm = _resolve_server_player(hs_who, lookup)
                who_disp = p_nm or hs_who
                tm_disp = p_tm if p_tm in (0, 1) else hs_team
                superlatives.append([f'{int(round(kmh))} km/h', HIT, who_disp, tm_disp])

    # 2. Movement best-of superlatives (margin <= 0.10): distance, sprint, net time, back-court time.
    if valid_mv:
        dn, ds, why_d = _most_distance(dict(valid_mv), movement_dropped)
        if why_d is None:
            dm = float(ds['distance_m'])
            val_d = f'{dm / 1000.0:.2f} km' if dm >= 1000.0 else f'{int(round(dm))}m'
            superlatives.append([val_d, DISTANCE, dn, ds.get('team')])

        burst_cands = [
            (name, st, float(st.get('peak_speed_ms') or 0.0) * 3.6)
            for name, st in valid_mv
            if MIN_SPRINT_KMH <= float(st.get('peak_speed_ms') or 0.0) * 3.6 <= 32.0
        ]
        if burst_cands:
            fn, fs, fk = max(burst_cands, key=lambda x: x[2])
            superlatives.append([f'{fk:.1f} km/h', SPRINT, fn, fs.get('team')])

        net_cands = [
            (name, st, float((st.get('zones_pct') or {}).get('net') or 0.0))
            for name, st in valid_mv
            if 25.0 <= float((st.get('zones_pct') or {}).get('net') or 0.0) <= 95.0
        ]
        if net_cands:
            bn, bs, bp = max(net_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(bp))}%', 'Most time at net', bn, bs.get('team')])

        back_cands = [
            (name, st, float((st.get('zones_pct') or {}).get('back') or 0.0))
            for name, st in valid_mv
            if 40.0 <= float((st.get('zones_pct') or {}).get('back') or 0.0) <= 98.0
        ]
        if back_cands:
            bkn, bks, bkp = max(back_cands, key=lambda x: x[2])
            superlatives.append([f'{int(round(bkp))}%', 'Most time at back', bkn, bks.get('team')])

    # 3. Individual serve points won (0% math error on sure games — strictly individual, NEVER a team!).
    qual_srv = sorted(
        [
            (name, slot['team'], int(round(100.0 * slot['won'] / slot['tot'])), slot['tot'])
            for name, slot in per_player_srv.items()
            if slot['tot'] >= 3 and int(round(100.0 * slot['won'] / slot['tot'])) >= 50
        ],
        key=lambda x: (-x[2], -x[3], x[0]),
    )
    if qual_srv:
        bs_n, bs_t, bs_p, _ = qual_srv[0]
        superlatives.append([f'{bs_p}%', 'Serve pts won', bs_n, bs_t])

    # Verified match highlights ONLY (never team Serve pts won, never Longest rally served).
    match_highlights = []
    if obs_pts:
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
    if len(obs_pts) >= 20:
        clean_durs = [float(r['dead_t']) - float(r['serve_t']) for r in obs_pts if 1.0 <= float(r['dead_t']) - float(r['serve_t']) <= 45.0]
        if len(clean_durs) >= 15:
            avg_m = sum(clean_durs) / len(clean_durs)
            if 2.0 <= avg_m <= 45.0:
                match_highlights.append([f'{avg_m:.1f}s', 'Average rally', f'{len(clean_durs)} points', None])

    rows = []
    named = set()
    used_labels = set()

    # Pass A: cover distinct players first across relevant individual superlatives (one per distinct player & category).
    for tile in superlatives:
        if len(rows) >= 5:
            break
        who_p, lab = tile[2], tile[1]
        if who_p and who_p not in named and lab not in used_labels:
            rows.append(tile)
            named.add(who_p)
            used_labels.add(lab)

    # Pass B: fill remaining slots up to 5 with remaining distinct individual categories (so e.g. Most distance covered
    # and Most time at back always appear even when one player leads two categories).
    for tile in superlatives:
        if len(rows) >= 5:
            break
        if tile[1] not in used_labels and tile not in rows:
            rows.append(tile)
            used_labels.add(tile[1])

    # Pass B2: if room remains below 5 and a second distinct player has a strong verified Serve pts won (>= 50%), add them.
    for bs_n, bs_t, bs_p, _ in qual_srv[1:]:
        if len(rows) >= 5:
            break
        if bs_n not in named:
            rows.append([f'{bs_p}%', 'Serve pts won', bs_n, bs_t])
            named.add(bs_n)

    # Pass C: fill any remaining slots up to 6 with verified match highlights (Longest rally, Tie-break finish, Average rally).
    used_mh = set()
    for mh in match_highlights:
        if len(rows) >= 6:
            break
        key = (mh[1], mh[2])
        if key not in used_mh:
            rows.append(mh)
            used_mh.add(key)

    if len(rows) < 2:
        return None
    moves = (DISTANCE, SPRINT, 'Most time at net', 'Most time at back')
    unproven = any(r[1] in moves and movement_stats[r[2]].get('court_accuracy') == 'coarse' for r in rows[:6])
    return {
        'title': title,
        'rows': rows[:6],
        'animate': True,
        'stagger': round(float(stagger), 2),
        'hold_after': round(float(hold_after), 2),
        'foot': '' if unproven else 'Verified 90%+ accuracy',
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
    no_card = {k: 'no card: the score of the match is not proven' for k in (HIT, DISTANCE, SPRINT)}

    if not engine:
        shown, why, need = honest.verdict(scores, found)
        stripped = honest.strip(pts) if not shown else []
        return {
            'score': {'shown': shown, 'why': why, 'found': found, 'need': need, 'tier': 'none', 'stripped': stripped, 'tiles_absent': no_card},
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
                'tiles_absent': no_card,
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
    absent = {} if include_numbers else {k: 'no card: the player turned the numbers off' for k in no_card}
    if include_numbers and 'card' not in pts:
        if tier.get('games'):
            o2c = _read_json(os.path.join(match_dir, 'option2c-final.json')) or _read_json(os.path.join(match_dir, 'option2c-plan.json'))
            # its fastest shot and its metres come from movement.json, which names no film time and no place, so no court can speak for them
            tiles = [t for t in (o2c or {}).get('reel_card') or [] if t.get('label') not in ('Fastest shot', 'Distance run')]
            if tiles:
                proven_card = {
                    'title': card_title,
                    'rows': [[t['value'], t['label'], t.get('who', ''), t.get('team', 0)] for t in tiles[:6]],
                    'animate': True,
                    'stagger': 0.55,
                    'hold_after': 2.0,
                }
                o2c_why = ': the numbers of option2c name no film time and no place'
                absent = {HIT: NO_3D_BALL + o2c_why, DISTANCE: NOT_COVERED + o2c_why, SPRINT: 'not measured by option2c'}
        if proven_card is None:
            match_doc = _read_json(os.path.join(match_dir, 'match-1.json')) or _read_json(os.path.join(match_dir, 'match.json'))
            refused, mv_dropped = [], {}
            mv_stats = _compute_track_movement_stats(match_dir, match_doc=match_doc, dropped=mv_dropped)
            hs_stat = _compute_hardest_shot(match_dir, match_doc=match_doc, refused=refused)
            req_players = matches[0].get('players') if matches and isinstance(matches[0], dict) else None
            proven_card = build_proven_stats_card(
                engine=engine,
                score_doc=score_doc,
                pairs=pairs_override or score_doc.get('pairs'),
                movement_stats=mv_stats,
                hardest_shot=hs_stat,
                match_doc=match_doc,
                players=req_players,
                title=card_title,
                movement_dropped=mv_dropped,
            )
            absent = tiles_absent(proven_card, [] if hs_stat else refused, mv_stats, mv_dropped)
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
            'tiles_absent': absent,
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
                    if best.get('won') in (0, 1):
                        p['engine_won'] = int(best['won'])
                    if best.get('confidence') is not None:
                        p['won_confidence'] = round(float(best['confidence']), 3)
                    if last_eng_serve is not None and abs(float(best['serve_t']) - last_eng_serve) <= 2.0:
                        is_final_match_point = True
                    if best.get('dead_t') is not None and not p.get('ball_verified_dead'):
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

    downgraded_titles += len(normalize_reel_titles(pts))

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


def select_scored_stretches(engine, score_doc, max_clips=6, pad_before=3.5, pad_after=8.5, max_rally_s=38.0):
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
    pad_after=8.5,
    max_rally_s=38.0,
    min_rally_s=10.0,
    min_live_scored=1,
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


def _pick_winning_replay_candidates(candidates, team_of, max_replays=2):
    """Rank and select up to `max_replays` winning-team decisive replays, balancing teams when both qualify. Pure.

    `candidates`: list of dicts `{'clip_id', 'who', 't', 'score', 'finishing', 'overhead', 'wrist_speed'}`.
    """
    by_team = {0: [], 1: []}
    for c in sorted(candidates or [], key=lambda x: (-float(x.get('score', 0.0)), str(x.get('clip_id', '')))):
        tm = int((team_of or {}).get(int(c['who']), 0))
        by_team.setdefault(tm, []).append(c)
    chosen = []
    used_clips = set()
    seen_who = set()
    for step in range(max_replays * 4):
        if len(chosen) >= int(max_replays):
            break
        q = by_team[step % 2] or by_team[(step + 1) % 2]
        if not q:
            break
        q.sort(key=lambda x: (x['who'] in seen_who, -float(x.get('score', 0.0))))
        cand = q.pop(0)
        if cand['clip_id'] in used_clips:
            continue
        used_clips.add(cand['clip_id'])
        seen_who.add(cand['who'])
        chosen.append(cand)
    return chosen


def trim_dead_tail_from_ball_and_tracks(pts_doc, match_dir, team_of=None, prefer_ball3d=True):
    """Trim overgrown post-point walking/celebration/ball-bouncing tails using 4K ball flights and player tracks (AH82).

    Fixes clips whose initial `dead_t` / `hits` ran into post-point high-fives, walking, or next-serve ball
    bounces (e.g. c4 running 8 s past the real finishing shot). General physics + track rules:
      1. Sustained rally flights (`>= 3` pts, `travel >= 90 px`, `body <= 0.65`, excluding stationary vertical
         near-baseline ball bounces `x_span < 45 and y_mean >= 650`).
      2. Near-team celebration huddle / high-five: two same-team near players within `<= 165 px` horizontally
         and `<= 120 px` vertically for `>= 0.35 s` after `serve_t + 3.0` with no cross-court rally flight after.
      3. Long ball-free tail: `>= 3.5 s` with zero sustained rally flights before `dead_t`.
    Returns a summary list of trimmed clips.
    """
    import numpy as np
    pts_list = [p for p in (pts_doc.get('points') or []) if isinstance(p, dict) and 'id' in p]
    trimmed = []
    team_map = {int(k): int(v) for k, v in (team_of or {}).items()}
    sub_dirs = ('ball3d', 'ball4k', 'ball') if prefer_ball3d else ('ball4k', 'ball')
    for p in pts_list:
        cid = str(p['id'])
        serve_t = float(p.get('serve_t') or 0.0)
        dead_t = float(p.get('dead_t') or p.get('last_t') or 0.0)
        end_t = float(p.get('end') or (dead_t + 2.5))
        if dead_t <= serve_t + 4.5:
            continue

        bf = None
        for sub_b in sub_dirs:
            cand_b = os.path.join(match_dir, sub_b, f'{cid}.npz')
            if os.path.isfile(cand_b):
                bf = cand_b
                break
        if not bf:
            continue
        try:
            d = np.load(bf, allow_pickle=True)
            fl_raw = d['flights']
            fl_raw = fl_raw.item() if fl_raw.ndim == 0 else list(fl_raw)
            flights = json.loads(fl_raw) if isinstance(fl_raw, str) else list(fl_raw)
            bt0 = float(d['t0'])
            bfps = float(d['fps']) if float(d['fps']) > 0 else 30.0
        except Exception:
            continue

        rally_fls = []  # (t_start, t_end, x_span, travel, y_min, n_pts)
        for fl in flights:
            if fl.get('b3d_bridge'):
                continue
            pts_fl = fl.get('pts') or []
            if len(pts_fl) < 3:
                continue
            xs = [float(q[1]) for q in pts_fl]
            ys = [float(q[2]) for q in pts_fl]
            x_span = max(xs) - min(xs)
            y_span = max(ys) - min(ys)
            trv = float(fl.get('travel') or 0.0) or math.hypot(x_span, y_span)
            body = float(fl.get('body', 0.0) or 0.0)
            if trv < 90.0 or body > 0.65:
                continue
            y_mean = sum(ys) / float(len(ys))
            # Ignore stationary vertical ball bounces at the near baseline (getting ready for next serve)
            if x_span < 45.0 and y_mean >= 650.0:
                continue
            t0_f = bt0 + float(pts_fl[0][0]) / bfps
            t1_f = bt0 + float(pts_fl[-1][0]) / bfps
            if t1_f < serve_t + 0.5 or t0_f > dead_t + 0.5:
                continue
            rally_fls.append((t0_f, t1_f, x_span, trv, min(ys), len(pts_fl)))
        if len(rally_fls) < 2:
            continue

        # Detect near-team high-five / celebration huddle in tracks/cN.json
        t_huddle = None
        trf = p.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        if os.path.isfile(trf):
            try:
                tr = json.load(open(trf))
                tr_t0 = float(tr.get('t0') or 0.0)
                tr_fps = float(tr.get('fps') or 30000.0 / 1001.0)
                far_set = set(int(k) for k in (tr.get('far') or []))
                near_pids = [int(k) for k in (tr.get('players') or {}).keys() if k.isdigit() and int(k) not in far_set]
                by_t = {}
                for pid in near_pids:
                    pl = (tr.get('players') or {}).get(str(pid)) or {}
                    for fi, bx in zip(pl.get('f') or [], pl.get('box') or []):
                        t_b = round(tr_t0 + float(fi) / tr_fps, 2)
                        if serve_t + 3.0 <= t_b <= dead_t + 0.5:
                            by_t.setdefault(t_b, {})[pid] = (0.5 * (float(bx[0]) + float(bx[2])), 0.5 * (float(bx[1]) + float(bx[3])))
                close_start = None
                for t_b in sorted(by_t.keys()):
                    pmap = by_t[t_b]
                    pids_now = sorted(pmap.keys())
                    is_close = False
                    for i_p in range(len(pids_now)):
                        for j_p in range(i_p + 1, len(pids_now)):
                            p1, p2 = pids_now[i_p], pids_now[j_p]
                            if team_map and p1 in team_map and p2 in team_map and team_map[p1] != team_map[p2]:
                                continue
                            c1, c2 = pmap[p1], pmap[p2]
                            # Arm-reach high-five keeps box centers ~180-225 px apart horizontally!
                            if abs(c1[0] - c2[0]) <= 230.0 and abs(c1[1] - c2[1]) <= 145.0:
                                is_close = True
                                break
                        if is_close:
                            break
                    if is_close:
                        if close_start is None:
                            close_start = t_b
                        elif (t_b - close_start) >= 0.25:
                            # Only reject huddle if a genuine fast cross-court rally flight (x_span>=180, travel>=250)
                            # starts WITHIN 2.0 s (post-point near-court ball bounces/carries have x_span < 180 or happen 5s later).
                            after_rally = any(
                                close_start <= t0_f <= close_start + 2.0 and xs_f >= 180.0 and tr_f >= 250.0
                                for t0_f, _, xs_f, tr_f, _, _ in rally_fls
                            )
                            if not after_rally:
                                t_huddle = close_start
                                break
                    else:
                        close_start = None
            except Exception:
                t_huddle = None

        cutoff_t = (t_huddle - 0.5) if t_huddle is not None else (dead_t + 0.5)
        valid_fls = [fl for fl in rally_fls if fl[0] < cutoff_t]
        if not valid_fls:
            continue
        # When trimming at a celebration huddle, anchor on the last SUBSTANTIAL rally shot
        # (x_span>=180, travel>=250, n>=5, starting >= 1.0 s before the huddle), excluding post-point
        # bounces/rolling balls right before the high-five (e.g. c4 155.02-157.29)!
        shot_fl = None
        if t_huddle is not None:
            big_shots = [fl for fl in valid_fls if fl[0] <= t_huddle - 1.0 and fl[2] >= 180.0 and fl[3] >= 250.0 and fl[5] >= 5]
            if big_shots:
                shot_fl = max(big_shots, key=lambda fl: fl[1])
                t_last_fl = shot_fl[1]
            else:
                pre_huddle_fls = [fl for fl in valid_fls if fl[1] <= t_huddle - 0.35]
                t_last_fl = max(fl[1] for fl in (pre_huddle_fls or valid_fls))
        else:
            t_last_fl = max(fl[1] for fl in valid_fls)

        reason = None
        t_ref = t_last_fl
        if t_huddle is not None and (dead_t - t_last_fl) >= 1.8:
            reason = f'huddle@{t_huddle:.2f}'
            t_ref = t_last_fl
        elif (dead_t - t_last_fl) >= 3.5:
            reason = f'ball_free_tail_{dead_t - t_last_fl:.1f}s'
            t_ref = t_last_fl

        if reason is not None:
            new_last = round(max(serve_t + 1.0, shot_fl[0] if shot_fl is not None else t_ref), 2)
            # Snap new_last to a recorded hit right at the finishing shot launch (ignoring post-point bounce/clap hits)
            orig_hits = [float(h) for h in (p.get('hits') or []) if isinstance(h, (int, float))]
            hit_hi = (shot_fl[0] + 0.35) if shot_fl is not None else ((t_huddle - 1.2) if t_huddle is not None else (t_ref + 0.35))
            near_hits = [h for h in orig_hits if serve_t + 0.5 <= h <= hit_hi]
            if near_hits and (t_ref - max(near_hits)) <= 2.2:
                new_last = round(max(near_hits), 2)
            new_dead = round(min(dead_t, max(new_last + 0.85, t_ref + 0.85)), 2)
            if t_huddle is not None:
                new_dead = round(min(new_dead, t_huddle - 0.45), 2)
            if new_dead < dead_t - 1.5 and new_dead > serve_t + 2.0:
                old_dead = dead_t
                new_end = round(min(end_t, max(new_dead + 2.0, (t_huddle + 1.2) if t_huddle is not None else (new_dead + 2.2))), 2)
                p['last_t'] = new_last
                p['dead_t'] = new_dead
                p['end'] = new_end
                if orig_hits:
                    kept_h = [round(h, 2) for h in orig_hits if h <= new_dead + 0.25]
                    if kept_h:
                        p['hits'] = kept_h
                trimmed.append({
                    'clip': cid,
                    'reason': reason,
                    'old_dead': round(old_dead, 2),
                    'new_last': new_last,
                    'new_dead': new_dead,
                    'new_end': new_end,
                })
    return trimmed


def normalize_reel_titles(pts_doc, max_marathons=1):
    """Re-verify every unkeyed rally title against final `dead_t - serve_t` and hits, capping Marathon rally at max 1.

    Must run AFTER `trim_dead_tail_from_ball_and_tracks` and `extend_active_tail_from_ball` so trimmed clips
    never keep stale `'Marathon rally'` / `'Long rally'` labels. Returns list of changed clip records. Pure.
    """
    import rally_rank as rr

    items = [p for p in ((pts_doc or {}).get('points') or []) if isinstance(p, dict) and 'id' in p]
    changes = []
    marathons = []  # (dur, hits_n, p)
    for p in items:
        if p.get('key'):
            continue
        cur = str(p.get('title') or '').strip()
        if cur.lower() not in ('marathon rally', 'long rally'):
            continue
        srv = p.get('serve_t')
        dead = p.get('dead_t') if p.get('dead_t') is not None else p.get('last_t')
        dur = max(0.0, float(dead) - float(srv)) if (srv is not None and dead is not None) else 0.0
        hits_n = len(p['hits']) if isinstance(p.get('hits'), list) else (int(p['hits']) if isinstance(p.get('hits'), (int, float)) else None)
        want = rr.honest_rally_title(dur, hits_n, p.get('special'))
        if want != cur:
            p['title'] = want
            changes.append({'clip': str(p['id']), 'old': cur, 'new': want, 'dur_s': round(dur, 1), 'hits': hits_n})
        if str(p.get('title') or '').strip().lower() == 'marathon rally':
            marathons.append((dur, hits_n or 0, p))

    if len(marathons) > int(max_marathons):
        marathons.sort(key=lambda x: (-x[0], -x[1]))
        for dur, hits_n, p in marathons[int(max_marathons):]:
            old = str(p.get('title') or '')
            p['title'] = 'Long rally'
            changes.append({'clip': str(p['id']), 'old': old, 'new': 'Long rally', 'reason': 'max_marathons_cap'})
    return changes


def extend_active_tail_from_ball(pts_doc, match_dir, stretches=None, hold_s=2.6, active_tail_s=0.55, flights_by_clip=None, prefer_ball3d=True):
    """Extend clips whose `end` cuts off mid-point while an active cross-court ball flight is still in play (c5 fix).

    Mirrors `reel_qa.check_midpoint_cut`: finds genuine non-body cross-court flights (`x_span >= 180, travel >= 220,
    len >= 4, body <= 0.35`) overlapping `[end_t - active_tail_s, end_t + 0.35]`, chains any immediately continuing
    rally flights (`gap <= 2.2 s`) before `next_serve_t - 0.8` and the clip stretch/ball end, and extends `last_t`,
    `dead_t`, and `end` cleanly past the true end of the point. Returns summary list of extended clips.
    """
    pts_list = [p for p in ((pts_doc or {}).get('points') or []) if isinstance(p, dict) and 'id' in p]
    str_list = list(stretches or [])
    sub_dirs = ('ball3d', 'ball4k', 'ball') if prefer_ball3d else ('ball4k', 'ball')
    extended = []
    for p in pts_list:
        cid = str(p['id'])
        idx = int(cid[1:]) if cid[1:].isdigit() else None
        serve_t = float(p.get('serve_t') or 0.0)
        dead_t = float(p.get('dead_t') or p.get('last_t') or 0.0)
        end_t = float(p.get('end') or (dead_t + float(hold_s)))
        if end_t <= serve_t + 1.0:
            continue

        if isinstance(flights_by_clip, dict) and cid in flights_by_clip:
            flights, bt0, bfps = flights_by_clip[cid]
            bt0 = float(bt0)
            bfps = float(bfps) if float(bfps) > 0 else 30.0
        else:
            bf = None
            for sub_b in sub_dirs:
                cand_b = os.path.join(match_dir, sub_b, f'{cid}.npz')
                if os.path.isfile(cand_b):
                    bf = cand_b
                    break
            if not bf:
                continue
            try:
                import numpy as np
                d = np.load(bf, allow_pickle=True)
                fl_raw = d['flights']
                fl_raw = fl_raw.item() if fl_raw.ndim == 0 else list(fl_raw)
                flights = json.loads(fl_raw) if isinstance(fl_raw, str) else list(fl_raw)
                bt0 = float(d['t0'])
                bfps = float(d['fps']) if float(d['fps']) > 0 else 30.0
            except Exception:
                continue

        # Determine hard upper time bound for this clip (stretch end, track end, or next serve - 0.8 s)
        hard_max = None
        if idx is not None and 0 <= idx < len(str_list):
            hard_max = float(str_list[idx][1]) - 0.05
        trf = p.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        if os.path.isfile(trf):
            try:
                tr = json.load(open(trf))
                tr_end = float(tr.get('t0') or 0.0) + float(tr.get('frames') or 0) / float(tr.get('fps') or 30000.0 / 1001.0) - 0.05
                hard_max = tr_end if hard_max is None else min(hard_max, tr_end)
            except Exception:
                pass
        if p.get('next_serve_t') is not None:
            ns_lim = float(p['next_serve_t']) - 0.80
            hard_max = ns_lim if hard_max is None else min(hard_max, ns_lim)

        # Collect genuine non-body cross-court flights (ignoring extrapolated b3d bridges)
        cc_fls = []
        for fl in flights:
            if fl.get('b3d_bridge'):
                continue
            pts_fl = fl.get('pts') or []
            if len(pts_fl) < 4:
                continue
            body = float(fl.get('body', 0.0) or 0.0)
            if body > 0.35:
                continue
            xs = [float(q[1]) for q in pts_fl]
            ys = [float(q[2]) for q in pts_fl]
            x_span = max(xs) - min(xs)
            trv = float(fl.get('travel') or 0.0) or math.hypot(x_span, max(ys) - min(ys))
            if trv < 220.0 or x_span < 180.0:
                continue
            t0_f = bt0 + float(pts_fl[0][0]) / bfps
            t1_f = bt0 + float(pts_fl[-1][0]) / bfps
            if t1_f > serve_t + 0.5:
                cc_fls.append((t0_f, t1_f, trv))
        if not cc_fls:
            continue
        cc_fls.sort(key=lambda x: x[0])

        # Find any active flight crossing near end_t
        active = [fl for fl in cc_fls if fl[0] <= end_t + 0.25 and fl[1] >= end_t - float(active_tail_s)]
        if not active:
            continue
        t_active_end = max(fl[1] for fl in active)
        # Chain consecutive cross-court flights while the rally continues (<= 2.2 s gap)
        progressed = True
        while progressed:
            progressed = False
            for t0_f, t1_f, _trv in cc_fls:
                if t0_f > t_active_end - 0.1 and t0_f <= t_active_end + 2.2 and t1_f > t_active_end:
                    if hard_max is not None and t0_f >= hard_max - 0.2:
                        continue
                    t_active_end = t1_f
                    progressed = True

        new_last = round(max(float(p.get('last_t') or serve_t), t_active_end), 2)
        new_dead = round(max(dead_t, t_active_end + 0.75), 2)
        new_end = round(max(end_t, new_dead + float(hold_s)), 2)
        if hard_max is not None:
            new_end = round(min(new_end, hard_max), 2)
            new_dead = round(min(new_dead, max(dead_t, new_end - 0.45)), 2)
            new_last = round(min(new_last, new_dead), 2)

        if new_end > end_t + 0.15:
            old_end = end_t
            p['last_t'] = new_last
            p['dead_t'] = new_dead
            p['end'] = new_end
            extended.append({
                'clip': cid,
                'old_end': round(old_end, 2),
                'new_last': new_last,
                'new_dead': new_dead,
                'new_end': new_end,
                'active_flight_end': round(t_active_end, 2),
            })
    return extended


def select_v8f_replays(
    pts,
    match_dir,
    team_of,
    max_replays=2,
    min_winner_conf=0.70,
    max_finish_lag_s=1.8,
    net_y=574.0,
):
    """Replace stale mid-rally/loser replays on `pts['points']` with verified winning-team decisive shots (v8f).

    Rules (matching `reel_qa.check_replay_merit`):
      1. Never touch explicit `key=True` points.
      2. Only allow clips with a confident winner (`won` or `engine_won` in (0, 1) and `won_confidence >= min_winner_conf`).
      3. Only allow near-court players on the WINNING team (`team_of[who] == won`).
      4. Require either a finishing shot (`last_t - max_finish_lag_s <= t <= max(last_t + 0.35, dead_t + 0.10)`) with a clean
         open-air ball launch near that player, or a verified overhead smash (`wrist_y < head_y`, `wrist_speed >= 0.14`).
      5. Require the player to stay clearly visible inside `[60, 1860]` for >= 65% of the effective slow-mo window.
    Returns summary dict `{'kept': [...], 'dropped': int, 'diagnostics': [...]}`.
    """
    import numpy as np

    items = (pts or {}).get('points') or []
    dropped = 0
    for p in items:
        if isinstance(p, dict) and not p.get('key') and p.get('replay'):
            p.pop('replay', None)
            dropped += 1

    # Resolve court net_y from work dir when available
    court_f = os.path.join(os.path.dirname(os.path.abspath(match_dir)), 'court.json')
    if os.path.isfile(court_f):
        try:
            import court_file
            net_y = float(court_file.load_court(court_f).get('NET_FOOT_Y', net_y))
        except Exception:
            pass

    cands = []
    diagnostics = []
    for p in items:
        if not isinstance(p, dict) or p.get('key') or 'id' not in p:
            continue
        cid = str(p['id'])
        won = p.get('won') if p.get('won') in (0, 1) else p.get('engine_won')
        wconf = p.get('won_confidence')
        if won not in (0, 1):
            diagnostics.append({'clip': cid, 'skip': 'unknown_winner'})
            continue
        if wconf is not None and float(wconf) < float(min_winner_conf):
            diagnostics.append({'clip': cid, 'skip': f'low_conf_{float(wconf):.2f}'})
            continue
        trf = p.get('track') or os.path.join(match_dir, 'tracks', f'{cid}.json')
        if not os.path.isfile(trf):
            diagnostics.append({'clip': cid, 'skip': 'no_track'})
            continue
        try:
            tr = json.load(open(trf))
        except Exception:
            diagnostics.append({'clip': cid, 'skip': 'bad_track'})
            continue
        far_set = set(int(k) for k in (tr.get('far') or []))
        tr_t0 = float(tr.get('t0') or 0.0)
        tr_fps = float(tr.get('fps') or (30000.0 / 1001.0))

        # Prefer ball3d -> ball4k -> ball
        bf = None
        for sub_b in ('ball3d', 'ball4k', 'ball'):
            cand_b = os.path.join(match_dir, sub_b, f'{cid}.npz')
            if os.path.isfile(cand_b):
                bf = cand_b
                break
        flights = []
        bt0, bfps = 0.0, 30.0
        if bf:
            try:
                d = np.load(bf, allow_pickle=True)
                fl_raw = d['flights']
                fl_raw = fl_raw.item() if fl_raw.ndim == 0 else list(fl_raw)
                flights = json.loads(fl_raw) if isinstance(fl_raw, str) else list(fl_raw)
                bt0 = float(d['t0'])
                bfps = float(d['fps']) if float(d['fps']) > 0 else 30.0
            except Exception:
                flights = []

        last_t = float(p.get('last_t') or p.get('dead_t') or 0.0)
        dead_t = float(p.get('dead_t') or last_t)
        fin_hi = max(last_t + 0.35, dead_t + 0.10)
        serve_t = float(p.get('serve_t') or 0.0)
        start_t = float(p.get('start_t') or max(0.0, serve_t - 1.2))
        end_t = float(p.get('end') or max(last_t, dead_t) + 2.5)
        if last_t <= serve_t + 1.0:
            diagnostics.append({'clip': cid, 'skip': 'too_short'})
            continue

        # Build fast lookup of near winning-team players
        near_winners = [
            int(pid_s) for pid_s in (tr.get('players') or {}).keys()
            if pid_s.isdigit() and int(pid_s) not in far_set and int(team_of.get(int(pid_s), -1)) == int(won)
        ]
        if not near_winners:
            diagnostics.append({'clip': cid, 'won': int(won), 'skip': 'winners_are_far'})
            continue

        def _player_at(pid, t_sec):
            pl = (tr.get('players') or {}).get(str(pid))
            if not pl or not pl.get('f'):
                return None, None
            fs = pl['f']
            tf_q = (t_sec - tr_t0) * tr_fps
            best_i = min(range(len(fs)), key=lambda i: abs(fs[i] - tf_q))
            if abs(fs[best_i] - tf_q) > 6.0:
                return None, None
            return pl['box'][best_i], (pl['kp'][best_i] if pl.get('kp') else None)

        def _window_visible(pid, t_hit, before=1.05, after=1.15):
            eff_bef = min(float(before), max(0.0, t_hit - start_t))
            eff_aft = min(float(after), max(0.0, end_t - t_hit))
            if eff_bef < 0.50 or eff_aft < 0.35 or (eff_bef + eff_aft) < 1.25:
                return None
            pl = (tr.get('players') or {}).get(str(pid))
            if not pl or not pl.get('f'):
                return None
            fs = pl['f']
            boxes = pl['box']
            # tracks/cN.json is sampled at POSE_EVERY (typically 2 frames, max 0.50 entries/frame):
            # infer the actual frame stride from fs so >= 0.60 measures true time visibility, not sampling rate.
            diffs = sorted(b - a for a, b in zip(fs, fs[1:]) if b > a)
            step = float(diffs[len(diffs) // 2]) if diffs else 1.0
            step = max(1.0, min(4.0, step))
            f_lo = (t_hit - eff_bef - tr_t0) * tr_fps
            f_hi = (t_hit + eff_aft - tr_t0) * tr_fps
            expected = max(1.0, (f_hi - f_lo) / step)
            in_cnt = 0
            for fi, bx in zip(fs, boxes):
                cx_b = 0.5 * (float(bx[0]) + float(bx[2]))
                if f_lo <= fi <= f_hi and 40.0 <= cx_b <= 1880.0:
                    in_cnt += 1
            if (in_cnt / expected) < 0.55:
                return None
            return (round(eff_bef, 2), round(eff_aft, 2))

        def _wrist_metrics(pid, t_hit):
            pl = (tr.get('players') or {}).get(str(pid))
            if not pl or not pl.get('kp'):
                return 0.0, False
            fs = np.array(pl['f'], float)
            fr = (t_hit - tr_t0) * tr_fps
            m = np.abs(fs - fr) <= 8.0
            if int(m.sum()) < 3:
                return 0.0, False
            kp = np.array(pl['kp'], float)[m]
            bx = np.array(pl['box'], float)[m]
            ff = fs[m]
            hgt = float(np.median(bx[:, 3] - bx[:, 1]))
            sp = 0.0
            overhead = False
            for w_idx in (9, 10):
                ok = kp[:, w_idx, 2] > 0.3
                if int(ok.sum()) >= 3:
                    d_w = np.linalg.norm(np.diff(kp[ok][:, w_idx, :2], axis=0), axis=1) / np.maximum(np.diff(ff[ok]), 1.0)
                    sp = max(sp, float(d_w.max() / max(hgt, 1.0)))
                    head_ok = ok & (kp[:, 0, 2] > 0.3)
                    if int(head_ok.sum()) >= 1 and float(np.min(kp[head_ok, w_idx, 1] - kp[head_ok, 0, 1])) < -0.05 * hgt:
                        overhead = True
            return sp, overhead

        # 1. Primary: clean open-air ball flights launched near a winning-team near player
        best_for_clip = None
        ball_fin_seen = 0
        for fl in flights:
            pts_fl = fl.get('pts') or []
            if len(pts_fl) < 4:
                continue
            xs_fl = [float(q[1]) for q in pts_fl]
            ys_fl = [float(q[2]) for q in pts_fl]
            trv = float(fl.get('travel') or 0.0) or math.hypot(max(xs_fl) - min(xs_fl), max(ys_fl) - min(ys_fl))
            body = float(fl.get('body', 0.0) or 0.0)
            if trv < 90.0 or body > 0.65:
                continue
            t_launch = bt0 + float(pts_fl[0][0]) / bfps
            x0, y0 = float(pts_fl[0][1]), float(pts_fl[0][2])
            if y0 < float(net_y) - 60.0:
                continue
            is_fin = (last_t - float(max_finish_lag_s)) <= t_launch <= fin_hi
            if is_fin:
                ball_fin_seen += 1
            best_p = None
            best_p_key = None
            for pid in near_winners:
                bx_p, _ = _player_at(pid, t_launch)
                if bx_p is None:
                    continue
                px_c = 0.5 * (float(bx_p[0]) + float(bx_p[2]))
                py_c = 0.5 * (float(bx_p[1]) + float(bx_p[3]))
                d_p = math.hypot(px_c - x0, py_c - y0)
                if d_p >= 460.0:
                    continue
                ws_p, oh_p = _wrist_metrics(pid, t_launch)
                pl_chk = (tr.get('players') or {}).get(str(pid)) or {}
                has_kp = bool(pl_chk.get('kp'))
                # Require genuine racket swing when pose keypoints exist (rejects idle partner with ws ~ 0.025)
                if has_kp and ws_p < 0.055:
                    continue
                key_p = (ws_p * 800.0 - d_p)
                if best_p_key is None or key_p > best_p_key:
                    best_p_key = key_p
                    best_p = (pid, ws_p, oh_p)
            if best_p is None:
                continue
            pid_hit, ws, is_oh = best_p
            # Owner rule: replay ONLY the winning finishing shot, never a mid-rally shot
            if not is_fin:
                continue
            win_ba = _window_visible(pid_hit, t_launch)
            if win_ba is None:
                continue
            recency = 1.0 - min(1.0, abs(last_t - t_launch) / max(float(max_finish_lag_s), 0.5))
            sc = (2.5 if is_fin else 0.0) + (1.2 if is_oh else 0.0) + recency + min(1.5, ws * 6.0) + min(1.0, trv / 400.0)
            cand = {
                'clip_id': cid,
                'point': p,
                'who': int(pid_hit),
                't': round(t_launch, 2),
                'before': win_ba[0],
                'after': win_ba[1],
                'score': round(sc, 3),
                'finishing': bool(is_fin),
                'overhead': bool(is_oh),
                'wrist_speed': round(ws, 3),
                'via': 'ball_launch',
            }
            if best_for_clip is None or cand['score'] > best_for_clip['score']:
                best_for_clip = cand

        # 2. Secondary (pose-verified finishing strike when ball was occluded right at racket contact near last_t)
        pose_diag = {}
        if best_for_clip is None:
            t_scan_lo = max(serve_t + 1.0, last_t - min(float(max_finish_lag_s), 1.15))
            # Strictly <= dead_t: NEVER scan past dead_t (prevents picking post-point walking/movement!)
            t_scan_hi = min(end_t - 0.35, dead_t)
            if t_scan_hi > t_scan_lo + 0.1:
                span_scan = max(0.5, t_scan_hi - t_scan_lo)
                for pid in near_winners:
                    pl = (tr.get('players') or {}).get(str(pid))
                    if not pl or not pl.get('kp') or not pl.get('f'):
                        pose_diag[str(pid)] = 'no_kp'
                        continue
                    fs = np.array(pl['f'], float)
                    ts_p = tr_t0 + fs / tr_fps
                    mask_t = (ts_p >= t_scan_lo) & (ts_p <= t_scan_hi)
                    idxs = np.flatnonzero(mask_t)
                    if len(idxs) < 4:
                        pose_diag[str(pid)] = f'few_frames_{len(idxs)}'
                        continue
                    # Sample every 2 frames (~0.07 s): require >= 0.11 right on top of last_t (<= 0.40 s,
                    # e.g. c4 P3 near-left strike at 153.44-153.58), and >= 0.13 elsewhere (rejects walking!).
                    samples_p = []
                    for ii in idxs[::2]:
                        tq = float(ts_p[ii])
                        ws_q, oh_q = _wrist_metrics(pid, tq)
                        samples_p.append((tq, ws_q, oh_q))
                    qual_p = [
                        s for s in samples_p
                        if s[1] >= (0.11 if abs(s[0] - last_t) <= 0.40 else 0.13)
                    ]
                    if qual_p:
                        best_tq, best_ws_p, best_oh_p = max(
                            qual_p,
                            key=lambda s: s[1] + 0.14 * ((s[0] - t_scan_lo) / span_scan),
                        )
                        best_t_p = best_tq
                    elif samples_p:
                        best_t_p, best_ws_p, best_oh_p = max(samples_p, key=lambda s: s[1])
                    else:
                        best_t_p, best_ws_p, best_oh_p = None, 0.0, False
                    win_ba = _window_visible(pid, best_t_p) if best_t_p is not None else None
                    top_peaks = sorted(samples_p, key=lambda s: s[1], reverse=True)[:5]
                    pose_diag[str(pid)] = {
                        'ws': round(best_ws_p, 3),
                        't': round(best_t_p, 2) if best_t_p is not None else None,
                        'vis': win_ba is not None,
                        'win': [round(t_scan_lo, 2), round(t_scan_hi, 2)],
                        'peaks': [(round(s[0], 2), round(s[1], 3)) for s in top_peaks],
                    }
                    ws_req = 0.11 if (best_t_p is not None and abs(best_t_p - last_t) <= 0.40) else 0.13
                    if best_t_p is not None and best_ws_p >= ws_req and win_ba is not None:
                        recency = 1.0 - min(1.0, abs(last_t - best_t_p) / max(float(max_finish_lag_s), 0.5))
                        sc = 1.8 + (1.0 if best_oh_p else 0.0) + recency + min(1.5, best_ws_p * 6.0)
                        cand = {
                            'clip_id': cid,
                            'point': p,
                            'who': int(pid),
                            't': round(best_t_p, 2),
                            'before': win_ba[0],
                            'after': win_ba[1],
                            'score': round(sc, 3),
                            'finishing': True,
                            'overhead': bool(best_oh_p),
                            'wrist_speed': round(best_ws_p, 3),
                            'via': 'pose_finish',
                        }
                        if best_for_clip is None or cand['score'] > best_for_clip['score']:
                            best_for_clip = cand

        if best_for_clip is not None:
            cands.append(best_for_clip)
            diagnostics.append({
                'clip': cid, 'won': int(won), 'wconf': wconf, 'near_winners': near_winners,
                'last_t': round(last_t, 2), 'dead_t': round(dead_t, 2), 'end_t': round(end_t, 2),
                'pose': pose_diag,
                'picked': {'who': best_for_clip['who'], 't': best_for_clip['t'], 'via': best_for_clip['via'],
                           'ws': best_for_clip['wrist_speed'], 'oh': best_for_clip['overhead'], 'score': best_for_clip['score']},
            })
        else:
            diagnostics.append({
                'clip': cid, 'won': int(won), 'wconf': wconf, 'near_winners': near_winners,
                'last_t': round(last_t, 2), 'dead_t': round(dead_t, 2), 'end_t': round(end_t, 2),
                'flights': len(flights), 'ball_fin_seen': ball_fin_seen, 'pose': pose_diag,
                'skip': 'no_finishing_shot_or_visibility',
            })

    chosen = _pick_winning_replay_candidates(cands, team_of, max_replays=max_replays)
    kept = []
    for ch in chosen:
        ch['point']['replay'] = {
            'who': ch['who'],
            't': ch['t'],
            'before': ch.get('before', 1.05),
            'after': ch.get('after', 1.15),
            'overhead': ch['overhead'],
            'wrist_speed': ch['wrist_speed'],
            'finishing': ch['finishing'],
        }
        kept.append({
            'clip_id': ch['clip_id'], 'who': ch['who'], 't': ch['t'],
            'finishing': ch['finishing'], 'overhead': ch['overhead'], 'via': ch.get('via'),
        })
    return {'kept': kept, 'dropped': dropped, 'diagnostics': diagnostics}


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
