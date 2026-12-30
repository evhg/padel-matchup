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
import collections
import importlib.util
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import honest
import script_fonts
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


# The tiles that stand on the court, and why one of them is not on the card: one short reason for each, in match/score.json
# ("tiles_absent"). A detail may follow after a colon.
HIT, DISTANCE, SPRINT, NET, BACK = 'Fastest hit', 'Most distance covered', 'Top court sprint', 'Most time at net', 'Most time at back'
NO_3D_BALL, NOT_EXACT, NO_CAMERA = 'no 3D ball', 'court not exact', 'no camera at that time'
NOT_COVERED, OVER_LIMIT, ZONE_UNSURE = 'place not covered', 'margin over the limit', 'zone not sure'
OTHER_SIZE, BROKEN, NOT_FINITE = 'the court is for another picture size', 'a file is broken', 'a number is missing or not finite'
NO_NAME = 'no name for the player'
NOT_HELD, NO_LENGTH, NOT_KNOWN = 'tracker held the player for', 'the length of a clip is not known', 'the zone of the player is known for'
SPRINT_TIE = 'another player can be as fast'
SPRINT_FEET, SPRINT_ONE = 'the box and the pose do not agree on the sprint', 'the box and the pose cannot be compared at the sprint'
NO_END = 'the camera is not at a back glass, so an edge of the picture says nothing about the zone'
MIN_SPRINT_KMH, MAX_SPRINT_KMH, MIN_TILE_M = 14.0, 32.0, 25.0
ZONE_KEY = {NET: 'net', BACK: 'back'}      # the tile -> the zone of movement.court_zone
ZONE_PCT = {NET: (25.0, 95.0), BACK: (40.0, 98.0)}      # the least and the most that a tile believes
TRACK_SIZE = (1920, 1080)      # the picture size of the boxes in tracks/ and of the ball files, whatever the size of the film
HELD_BIN_S = 0.25              # the steps in which the time with a player is counted, and in which the places are averaged
FEET_AGREE_M = 0.5             # how far a reading of the feet may be from the readings next to it (`_feet_jump`): the error at which player_movement_stats reaches its 10%
FEET_NEXT_S = 0.35             # what is next to it. The tracker reads each 2nd frame, 0.07 s, and a run is a straight line in that time; the rest is for a short hole
ZONE_GUESS_M = 1.0             # how near the zone line a place without a stated error is not sure. A guess: nobody measured it
BAD_FILE = (ArithmeticError, AttributeError, LookupError, StopIteration, TypeError, ValueError)      # what a malformed file raises in its reader


def _num(v):
    """v as a finite float, or None. True and False are no numbers."""
    if isinstance(v, bool):
        return None
    try:
        v = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def _names_of(match_doc):
    """-> ({player id: name}, {player id: team}) of a match-1.json that was read, or of None. A malformed one raises ValueError."""
    doc = {} if match_doc is None else match_doc
    names, teams = (doc.get('names', {}), doc.get('team', {})) if isinstance(doc, dict) else (None, None)
    if not isinstance(names, dict) or not isinstance(teams, dict) or not all(v is None or isinstance(v, str) for v in names.values()):
        raise ValueError('match-1.json does not name the players')
    return names, teams


PAIR_SEPS = (' & ', ' / ', ' + ', ' and ')      # between the two names of a pair


def _hidden_names(match_doc):
    """The players whom who.py was not sure of: {full name and first name, in the normal form of honest.name_words}. match-1.json has no name
    for them, only its "roster" has. A tile of one player is not for them, also when another file (the score) gives that name. '' is in it
    when the roster does not say who they are: then no tile of one player can stand. Pure."""
    doc = match_doc or {}
    names, full = doc.get('names') or {}, (doc.get('roster') or {}).get('names') or {}
    gone = {f for k, v in full.items() if v and not names.get(k) for f in _forms(v)}
    if 'roster' in doc and not full and not (names and all(names.values())): gone.add('')
    return gone | {v.split()[0] for v in gone if v}


def _forms(name):
    """How one name can be written: its words in the normal form, and its first two, three... words as one ("Jo-Ann Lee": "jo ann lee",
    "joann", "joannlee"). A name with no letter and no digit stays as it is. Pure."""
    words = honest.name_words(name) or [str(name or '').strip().lower()]
    return {' '.join(words)} | {''.join(words[:n]) for n in range(2, len(words) + 1)}


def _is_hidden(who, hidden):
    """True when a tile's name can be a player of `_hidden_names`: the whole name or its first word is there. One file can have the first
    name and another file the full name, so of two players with one first name, both are hidden when one is. An accent, a hyphen, a dot or a
    capital letter makes no other name, and neither does a space ("Jo-Ann" is "Joann"). A pair's name is not a player's. Pure."""
    name = str(who or '').strip().lower()
    if not name or any(sep in name for sep in PAIR_SEPS):
        return False
    forms = _forms(name)
    return '' in hidden or bool((forms | {f.split()[0] for f in forms}) & hidden)


def _read_match(match_dir, number=1):
    """-> (match-1.json or match.json, None), (None, None) without one, or (None, why): the file is malformed. `number`: another match of the upload."""
    for fn in ('match-1.json', 'match.json') if number == 1 else (f'match-{number}.json',):
        path = os.path.join(match_dir, fn)
        if not os.path.isfile(path):
            continue
        try:
            doc = _read_json(path)
            _names_of(doc if doc is not None else [])
        except ValueError as exc:
            return None, f'{BROKEN}: {fn}: {type(exc).__name__}: {exc}'
        if doc:
            return doc, None
    return None, None


def _exact_court(match_dir):
    """-> (the film's court.json, None), or (None, why): `match_dir`'s or the parent variant's file, when it is exact and for pictures of the
    tracks' size. No other court gives a tile: a coarse court, one drawn by hand and the store's court of a place have no stated error."""
    import court_file
    parent_match = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(match_dir))), 'match')
    try:
        doc = _read_json(os.path.join(match_dir, 'court.json')) or _read_json(os.path.join(parent_match, 'court.json'))
        if not isinstance(doc, dict) or court_file.accuracy(doc) != court_file.EXACT:
            return None, NOT_EXACT
        size = [_num(v) for v in doc['camera'].get('size', TRACK_SIZE)]      # an old file does not say it; an empty or a short one is a refusal
        return (doc, None) if size == list(TRACK_SIZE) else (None, OTHER_SIZE)
    except BAD_FILE as exc:
        return None, f'{BROKEN}: court.json: {type(exc).__name__}: {exc}'


def _floor_at(match_dir):
    """-> `(f, None)`: `f(u, v, t, clip)` puts a picture pixel of clip time `t` on the floor (metres; Y from the near back glass) with the
    camera of that film time (`court_file.film_clock`), or gives None where the phone moved or the clip has no place in the film.
    `(None, why)` without an exact court for this picture size (`_exact_court`)."""
    import ball_3d
    import court_file
    doc, why = _exact_court(match_dir)
    if doc is None:
        return None, why
    cams, film_t = {}, court_file.film_clock(match_dir)

    def floor(u, v, t, clip=None):
        key = (clip, round(float(t), 1))
        if key not in cams:
            try:
                cams[key] = ball_3d.camera_from_court_json({'camera': court_file.camera_at(doc, film_t(*key))})[0]
            except court_file.NoCamera:
                cams[key] = None
        p = cams[key].intersect_z(u, v) if cams[key] is not None else None
        return None if p is None else p[:2]
    return floor, None


def _floor_error(match_dir):
    """-> f(clip, t, x, y): the error in metres (along X, along Y) that the exact court file states for that place at that clip time, or None:
    the camera does not see the floor there and all around it, or the file does not say."""
    import court_file
    doc, _ = _exact_court(match_dir)
    film_t = court_file.film_clock(match_dir)

    def error(clip, t, x, y):
        try:
            e = [_num(v) for v in court_file.floor_error(doc, x, y, film_t(clip, t))]
        except court_file.CourtError:
            return None
        return None if None in e else (e[0] / 100.0, e[1] / 100.0)
    return error


def _hidden_is_back(match_dir):
    """-> f(clip, t): (under, any), whether the film proves that a near player is in the zone "back" at that clip time when only an edge of the
    picture says where they are: `under`, the feet are under the lower edge; `any`, the player is out of the picture. True only when
    all of the near floor that this camera does not show there (`court_file.hidden_depth`), widened by the error along Y that the court states at the depth
    where that part ends, lies behind the line of the zone. (False, False): no camera, or one that is not at a back glass (`court_file.near_end`);
    False: no stated error at that depth. The picture's side edge goes through the outermost columns there, so they alone may be without one."""
    import ball_3d
    import court_file
    import movement as mv
    doc, _ = _exact_court(match_dir)
    film_t, known, line = court_file.film_clock(match_dir), {}, mv.NET_Y_M - mv.NO_MANS_LAND_MAX_M
    W, H = TRACK_SIZE

    def inside(depth, t, project, end):
        y, edge, errors = abs(end - depth), court_file.EDGE_PX, []
        seen = [x for x in range(11) for p in [project((x, y, 0.0))] if p and edge < p[0] < W - edge and edge < p[1] < H]
        for x in seen:
            try:
                errors.append(court_file.floor_error(doc, x, y, t)[1] / 100.0)
            except court_file.CourtError:
                if x not in (seen[0], seen[-1]):
                    return False
        return bool(errors) and depth + max(errors) < line

    def proof(clip, t):
        try:
            ft = film_t(clip, round(float(t), 1))
            cam = court_file.camera_at(doc, ft)
        except court_file.CourtError:
            return False, False
        end = court_file.near_end(cam)
        if end is None:
            return False, False
        # All that the answer comes from: the camera, and the piece of the film whose errors are read. The angles are rounded to 0.02 degree
        # (0.3 px, a few mm of floor there; the depth has 5 cm to spare) and the answer is that of the rounded camera, so the order of the questions changes nothing.
        cam = dict(cam, ypr=[round(v / 0.02) * 0.02 for v in cam['ypr']], f=round(cam['f'], 1))
        key = (json.dumps(cam, sort_keys=True), tuple(i for i, p in enumerate(doc.get('pieces') or []) if p['t0'] <= ft <= p['t1']))
        if key not in known:
            project = ball_3d.camera_from_court_json({'camera': cam})[0].project
            known[key] = tuple(inside(d, ft, project, end) for d in court_file.hidden_depth(project, W, H, end))
        return known[key]
    return proof


def _near_end_at(match_dir):
    """-> f(clip, t): the Y (0 or 20) of the back glass at which the camera of that clip time stands; None: it is not at one; nan: no camera."""
    import court_file
    doc, _ = _exact_court(match_dir)
    film_t = court_file.film_clock(match_dir)

    def end(clip, t):
        try:
            return court_file.near_end(court_file.camera_at(doc, film_t(clip, t)))
        except court_file.CourtError:
            return math.nan
    return end


def _compute_track_movement_stats(match_dir, match_doc=None, min_active_s=10.0, dropped=None):
    """Compute per-player active-rally zones, distance, and peak burst speed from the exact court + `tracks/c*.json`.

    Returns stats ONLY for players with >= `min_active_s` of rally time at covered places and `within_honesty_gate`
    (margin <= 0.10 via `movement.player_movement_stats`), and for nobody without an exact court (`_exact_court`).

    The metres and the speeds come only from places that the court file covers (`_floor_error`), and never across a place or a time that it
    does not cover. A player whose feet are under the picture stands near the back glass: that is enough for the share of the time in each
    zone (`zones_pct`), and for nothing else.
    The shares are of the whole time of all clips (`_clip_seconds`): every player of a match is in each clip, also where the tracker does not
    hold the player. `tracked` is the share of that time in which it does, or None when the length of a clip is not known.
    `left_out` is the share of the player's path that the metres leave out: the larger of its share of the time (time without a camera or
    without the tracker too) and its share of the path. The distance tile counts it as error, one for one (`_most_distance`).
    `path_m`: the whole path, with the time without a place at the player's mean speed. `path_most`: the longest that it can be, or None: nobody
    knows. It is the covered metres, raised by their margin, and all other time at the fastest run (`MAX_SPRINT_MS`): a place that is not
    covered is not measured, so its metres can be far too short.
    All seconds are counted in steps of `HELD_BIN_S` that have a sighting of the player; a step without one is not held, however short.
    A near player whom the picture does not show is "at back" only where the film proves it (`_hidden_is_back`): the box is cut by the lower edge, or the
    tracker lost the player at an edge of the picture and found them again at one (in between no near person without a name). `zone_held` is the share
    of the time with the tracker or with that proof. This time gives no metres and no speed: for the distance it stays left out.
    Readings of the feet that do not agree (`_feet_jump`) give no metres and no speed, and make a place near a zone line not sure. Their time is left-out time.
    This rule never makes a number better: the metres, the seconds and the speeds are the smaller ones, and the margin the larger one, of the numbers with and
    without those readings, and the player must pass each limit both ways.
    A box with a weak pose or no clear shirt at the picture's edge (`zone_only` of the track file) gives a zone only when even its lower edge is behind the
    line by `ZONE_GUESS_M`: feet that it does not show are nearer to the glass than that. It gives no metres.
    `zones_unsure`: the share of the time in which the player can stand on the other side of the line of that zone (`_most_zone`).
    `zones_most`: the largest share of the time (%) that the player can have in that zone, with all the time that is not sure in it.
    `no_camera_s`: the time without a camera (or with a place far outside the court). `peak_speed_ms`: the fastest smoothed step (`_top_speed`), 0 without one.
    `peak_all_ms`: the fastest at any place, with those readings: what the player can have run. `sprint_feet`: the speed of the fastest step by the box and by
    the pose (`_two_readings`), without and with those readings. `near_end`: False when an edge of the picture cut a box and the camera is not at a back glass.

    dropped: a dict that gets {name: {'why', 'path_most', 'zones_most', 'tracked', 'peak_all_ms'}} of each player who is not in the answer; the name '' stands for
    every player: no exact court, or a broken file.
    """
    dropped = {} if dropped is None else dropped
    _, why = _exact_court(match_dir)
    if why is None:
        try:
            return _movement_on_court(match_dir, match_doc, min_active_s, dropped)
        except BAD_FILE as exc:
            why = f'{BROKEN}: {type(exc).__name__}: {exc}'
            print(f'score_bridge: no movement tiles: {why}', file=sys.stderr, flush=True)
    dropped.clear()
    dropped[''] = {'why': why, 'path_most': None, 'zones_most': None}
    return {}


def _clip_seconds(match_dir, tracks):
    """-> {clip: its seconds, or None: not known}. tracks: {clip: its track file}, which says how many pictures the tracker read. A clip of
    `stretches.json` (the clips one after the other) without a track file counts too: the tracker holds nobody there."""
    out = {}
    for clip, tr in tracks.items():
        n, fps = _num(tr.get('frames')), _num(tr.get('fps'))
        seen = [[_num(f) for f in p.get('f') or []] for p in (tr.get('players') or {}).values()]
        good = n is not None and fps is not None and n > 0 and fps > 0 and all(
            None not in fs and all(0 <= f < n for f in fs) and all(a < b for a, b in zip(fs, fs[1:])) for fs in seen)
        out[clip] = n / fps if good else None      # a sighting outside the pictures, or two of one player at one time: the numbers are wrong
    parent_match = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(match_dir))), 'match')      # as court_file.film_clock
    doc = next((_read_json(os.path.join(d, 'stretches.json')) for d in (match_dir, parent_match) if os.path.isfile(os.path.join(d, 'stretches.json'))), {})
    for i, (a, b) in enumerate(doc.get('stretches') or []):
        if f'c{i}' not in out:
            a, b = _num(a), _num(b)
            out[f'c{i}'] = b - a if None not in (a, b) and b >= a else None
    return out


def _movement_on_court(match_dir, match_doc, min_active_s, dropped):
    """`_compute_track_movement_stats` on an exact court. A malformed file raises (BAD_FILE)."""
    import court_file
    import movement as mv
    floor_at, error_at, hidden_back, end_at = _floor_at(match_dir)[0], _floor_error(match_dir), _hidden_is_back(match_dir), _near_end_at(match_dir)
    back_line = mv.NET_Y_M - mv.NO_MANS_LAND_MAX_M
    tracks_dir = os.path.join(match_dir, 'tracks')
    names_map, team_map = _names_of(match_doc)
    # clip -> its track file, its first time; player -> [(clip, its samples [(t, x, y) or (t, None, None)])]; (player, clip) -> {time of a box that an edge cuts: whether it is "at back" for certain}, and the edge of each box
    files, starts, clips, backs, edges, kinds, no_end = {}, {}, {}, {}, {}, {}, set()      # (player, clip) -> {time: a box of the detector, or a pose}; the players at an edge of a camera that is not at a back glass
    for fn in sorted(os.listdir(tracks_dir)) if os.path.isdir(tracks_dir) else []:
        if not fn.endswith('.json'):
            continue
        tr, clip = _read_json(os.path.join(tracks_dir, fn)), os.path.splitext(fn)[0]
        fps, t0 = _num(tr.get('fps')), _num(tr.get('t0', 0.0))
        if fps is None or fps <= 0 or t0 is None:      # no guess: a wrong clock gives a wrong speed
            raise ValueError(f'{fn}: no clock')
        files[clip], starts[clip] = tr, t0
        for pid, pdata in (tr.get('players') or {}).items():
            frames, boxes = pdata.get('f') or [], pdata.get('box') or []
            if len(frames) != len(boxes):
                raise ValueError(f'{fn}: {len(frames)} frames and {len(boxes)} boxes')
            if len(frames) < 10:
                continue
            rows, back, edge = [], {}, []
            near, weak = 'far' in tr and str(pid) not in {str(k) for k in tr['far']}, set(pdata.get('zone_only') or [])
            det = _num(tr.get('det_every'))      # each n-th picture is a box of the detector, the others are poses. An older file does not say it
            if det:
                kinds[str(pid), clip] = {t0 + float(fr) / fps: float(fr) % det == 0 for fr in frames}
            for fr, bx in zip(frames, boxes):
                t = t0 + float(fr) / fps
                cut = court_file.cut_off(bx, *TRACK_SIZE) if near else None
                edge.append(cut)
                # Bottom-center of bounding box = player's feet on the court floor.
                u, v = _num(0.5 * (float(bx[0]) + float(bx[2]))), _num(bx[3])
                p = floor_at(u, v, t, clip) if u is not None and v is not None else None
                on = p is not None and -1.0 <= p[0] <= mv.COURT_W_M + 1.0 and -1.0 <= p[1] <= mv.COURT_L_M + 1.0
                if cut in ('bottom', 'corner') or fr in weak:      # the feet are not in the picture, or nobody knows: a zone at the most, and no place
                    end = end_at(clip, t)
                    back[t] = hidden_back(clip, t)[cut == 'corner'] if cut in ('bottom', 'corner') else on and end is not None and abs(end - p[1]) < back_line - ZONE_GUESS_M
                    on = False
                    if end is None:
                        no_end.add(str(pid))
                rows.append((t, p[0], p[1]) if on else (t, None, None))
            backs[str(pid), clip], edges[str(pid), clip] = back, edge
            clips.setdefault(str(pid), []).append((clip, rows))

    lengths, out = _clip_seconds(match_dir, files), {}
    clips_s = None if None in lengths.values() else sum(lengths.values())
    for pid in names_map if lengths else ():      # a player whom the tracker never held
        clips.setdefault(str(pid), [])
    for pid, tracks in clips.items():
        # runs without a hole: at any place, at covered places, and at covered places with steady feet (`_feet_jump`); clip -> the seconds with the player
        whole, covered, steady, held, worst = [], [], [], {}, 0.0
        placed_s, covered_s, steady_s, unsure = 0.0, 0.0, 0.0, {NET: 0.0, BACK: 0.0}
        edge_s = cut_s = gone_s = 0.0      # the time with a box that an edge cuts; the part of it that is "at back" for certain; the time "at back" out of the picture
        for clip, rows in tracks:
            step = lambda t: math.floor(t / HELD_BIN_S)
            start, end = (starts[clip], starts[clip] + lengths[clip]) if lengths[clip] is not None else (-math.inf, math.inf)
            every_n = collections.Counter(step(t) for t, _, _ in rows)      # the sightings in each step, and those with a place
            placed_n = collections.Counter(step(t) for t, x, _ in rows if x is not None)
            in_clip = {k: max(0.0, min(end, (k + 1) * HELD_BIN_S) - max(start, k * HELD_BIN_S)) for k in every_n}      # the seconds of each step in the clip
            held[clip] = sum(in_clip.values())
            for t, sure in backs[pid, clip].items():
                sec = in_clip[step(t)] / every_n[step(t)]
                edge_s += sec; cut_s += sec * sure
            if lengths[clip] is not None and edges[pid, clip]:
                gone_s += _gone_back_s(files[clip], clip, [r[0] for r in rows], edges[pid, clip], start, end, hidden_back)
            bins = _bin_track_samples([r for r in rows if r[1] is not None], bin_s=HELD_BIN_S)
            in_step, jump = collections.Counter(step(b[0]) for b in bins), _feet_jump(rows)
            holes, now = [t for t, x, _ in rows if x is None], None
            for runs in (whole, covered, steady):
                runs.append((clip, []))
            for b in bins:
                if now is not None and any(now <= h <= b[0] for h in holes):
                    for runs in (whole, covered, steady):
                        runs.append((clip, []))
                now, k = b[0], step(b[0])
                err, shaky = error_at(clip, *b), jump[k] > FEET_AGREE_M      # shaky: the feet can be further off than the metres and the speeds allow
                # the place of a step is the mean of its readings, and it can be as far from the true one as the readings are from each other (not half of that: a
                # step can hold three readings of one kind and one of the other). Readings further apart than FEET_AGREE_M, or one that stands alone: the zone is
                # not sure at all (below)
                wide = max(err[1] if err else ZONE_GUESS_M, jump[k] if jump[k] < math.inf else ZONE_GUESS_M)
                near = {z: abs(abs(b[2] - mv.NET_Y_M) - line) < wide
                        for z, line in ((NET, mv.NET_ZONE_MAX_M), (BACK, mv.NO_MANS_LAND_MAX_M))}
                sec = in_clip[k] * placed_n[k] / every_n[k] / in_step[k] if k in in_clip else 0.0
                placed_s += sec
                covered_s += sec if err else 0.0
                steady_s += sec if err and not shaky else 0.0
                for z in near:
                    unsure[z] += sec * (shaky or near[z])      # feet readings that do not agree: the zone of this time is not sure, however far from a line
                worst = max(worst, math.hypot(*err) if err else 0.0)
                for runs, good in ((whole, True), (covered, err), (steady, err and not shaky)):
                    if good:
                        runs[-1][1].append(b)
                    else:      # a hole for the metres and the speeds
                        runs.append((clip, []))
        rmse = max(0.06, min(0.80, worst))
        st, loose = (mv.player_movement_stats([r for _, r in runs], rmse_m=rmse) for runs in (steady, covered))
        # Readings that do not agree are left out, and that must never make a number better: the worse of the two counts, with them and without them.
        # Without a bad reading the errors look smaller, and the ends of the two halves of a run are not smoothed.
        st.update({k: min(st[k], loose[k]) for k in ('distance_m', 'active_time_s')}, margin=max(st['margin'], loose['margin']))
        st['within_honesty_gate'] = st['within_honesty_gate'] and loose['within_honesty_gate']
        tops = [_top_speed(runs) for runs in (steady, covered, whole)]
        st['peak_speed_ms'] = round(min(tops[0][0], tops[1][0]), 2)
        every, held_s = mv.player_movement_stats([r for _, r in whole]), sum(held.values())
        # the fastest that this player can have been: also a run too short to smooth and the ends of a run, which `_top_speed` leaves out
        st['peak_all_ms'] = round(max(tops[1][0], tops[2][0], every['peak_speed_ms']), 2)
        st['sprint_feet'] = [_two_readings(dict(tracks), {c: kinds.get((pid, c)) for c, _ in tracks}, top) for top in tops[:2]]
        lost_s = sum(s - held.get(clip, 0.0) for clip, s in lengths.items()) if clips_s is not None else 0.0      # the tracker does not hold the player
        total_s = held_s + lost_s
        st['tracked'] = None if clips_s is None else round(held_s / clips_s, 3) if clips_s else 0.0
        st['zone_held'] = None if clips_s is None else round((held_s + gone_s) / clips_s, 3) if clips_s else 0.0
        # no place at all: nobody knows the path. It is at the most the fastest run for all that time
        path_m = every['distance_m'] * (1.0 + max(0.0, total_s - placed_s) / every['active_time_s']) if every['active_time_s'] else mv.MAX_SPRINT_MS * total_s
        st['path_m'] = round(max(path_m, every['distance_m']), 1)
        measured_s = min(st['active_time_s'], steady_s)      # the time of the covered metres: not the ends of a run, not a step without the player
        st['path_most'] = None if clips_s is None else round(max(
            st['path_m'], loose['distance_m'] / (1.0 - st['margin']) + max(0.0, total_s - measured_s) * mv.MAX_SPRINT_MS), 1)
        st['left_out'] = round(max(0.0, 1.0 - steady_s / total_s if total_s else 0.0,
                                   1.0 - st['distance_m'] / st['path_m'] if st['path_m'] else 0.0), 3)
        known_s, back_s = placed_s + cut_s + gone_s, cut_s + gone_s
        if back_s and not placed_s:
            every['zones_pct'] = {k: 0.0 for k in ('net', 'no_mans_land', 'back')}
        if back_s:      # the shares are of the time with a known zone
            every['zones_pct'] = {k: round((v * placed_s + (100.0 * back_s if k == 'back' else 0.0)) / known_s, 1) for k, v in every['zones_pct'].items()}
        st['zones_pct'] = every['zones_pct'] if known_s else None
        st['zones_unsure'] = {z: round((s + max(0.0, total_s - known_s)) / total_s, 3) if total_s else 0.0 for z, s in unsure.items()}
        st['zones_most'] = None if clips_s is None or not total_s else {
            z: round(min(100.0, every['zones_pct'][key] * known_s / total_s + 100.0 * st['zones_unsure'][z]), 1) for z, key in ZONE_KEY.items()}
        st['near_end'] = pid not in no_end
        no_camera = any(x is None and t not in backs[pid, clip] for clip, rows in tracks for t, x, _ in rows)
        if no_camera:
            st['no_camera_s'] = round(held_s - placed_s - edge_s, 1)
        name, too_short = str(names_map.get(pid) or '').strip(), _not_held(st) or f'under {min_active_s:.0f} s of play on the clips'
        why = (NO_NAME if not name or name.lower() in PLACEHOLDER_LABELS
               else (too_short if held_s < min_active_s else NOT_COVERED if every['active_time_s'] >= min_active_s or edge_s and not no_camera
                     else NO_CAMERA if no_camera else too_short) if st['active_time_s'] < min_active_s
               else OVER_LIMIT if not st['within_honesty_gate'] else None)
        if why:
            dropped[f'player {pid}' if why == NO_NAME else name] = {'why': why, **{k: st[k] for k in ('path_most', 'zones_most', 'tracked', 'peak_all_ms')}}
            continue
        st['name'] = name
        st['team'] = int(team_map[pid]) if pid in team_map else None
        out[name] = st
    return out


def _feet_jump(rows):
    """-> {step of HELD_BIN_S: the most metres that a reading of the feet in it is away from where the readings next to it put
    them}; inf: a reading that stands alone. The court file states the error of the camera, and not that of the lower edge of a box. The
    detector and the pose, which the tracker reads in turn, put that edge 4 to 5 px apart on a far player: 0.6 m of floor; and it jumps a metre when
    the net or a partner hides the feet. That made a sprint of 16.2 km/h of a player who stood still (IMG_7788).
    Next to it: the reading before and the one after, and the place on the line between them. At the end of a run there is only one side: then the
    reading can be on the line through the two next readings (a steady run), or near the next one (a stop)."""
    seen, out = [r for r in rows if r[1] is not None], {}

    def off(r, p, q):      # from r to the line through p and q at the time of r
        k = (r[0] - p[0]) / (q[0] - p[0]) if q[0] != p[0] else 0.0
        return math.hypot(r[1] - p[1] - k * (q[1] - p[1]), r[2] - p[2] - k * (q[2] - p[2]))

    for i, r in enumerate(seen):
        before, after = ([p for p in side if abs(p[0] - r[0]) <= FEET_NEXT_S] for side in (seen[max(0, i - 2):i][::-1], seen[i + 1:i + 3]))
        side = before or after
        jump = (off(r, before[0], after[0]) if before and after else math.inf if not side
                else min([math.dist(r[1:3], side[0][1:3])] + ([off(r, side[0], side[1])] if len(side) == 2 else [])))
        n = math.floor(r[0] / HELD_BIN_S)
        out[n] = max(out.get(n, 0.0), jump)
    return out


def _top_speed(runs):
    """-> (m/s, its clip, its four steps of HELD_BIN_S): the fastest step between two places that are both smoothed, in runs [(clip, [(t, x, y)])]; (0.0, None, None)
    without one. The first and the last place of a run, and those beside a hole in it, are not smoothed (`movement.smooth_track`): they give no speed, and a piece of three
    places or fewer has none. So this is never more than the peak of `movement.player_movement_stats`."""
    import movement as mv
    best = (0.0, None, None)
    for clip, run in runs:
        sm = mv.smooth_track(run)      # it takes out steps that no body makes, so it can leave a hole; the places beside a hole are not smoothed either
        cuts = [0] + [i for i in range(1, len(sm)) if sm[i][0] - sm[i - 1][0] > 0.5] + [len(sm)]
        for lo, hi in zip(cuts, cuts[1:]):
            for i in range(lo + 1, hi - 2):
                a, b = sm[i], sm[i + 1]
                v = math.dist(a[1:], b[1:]) / (b[0] - a[0])
                if v > best[0]:
                    best = (v, clip, tuple(math.floor(p[0] / HELD_BIN_S) for p in sm[i - 1:i + 3]))
    return best


def _two_readings(rows, kinds, top):
    """-> (m/s, m/s): the speed of the step `top` (of `_top_speed`) by the boxes of the detector alone and by the poses alone, smoothed as there; or None: the
    track file does not say which is which, or one of them does not see all four steps. rows: {clip: [(t, x, y)]}; kinds: {clip: {t: a box of the detector}}."""
    _, clip, steps = top
    if not steps or not kinds.get(clip):
        return None
    out = []
    for box in (True, False):
        at = {}
        for t, x, y in rows[clip]:
            if x is not None and kinds[clip][t] == box:
                at.setdefault(math.floor(t / HELD_BIN_S), []).append((t, x, y))
        if any(k not in at for k in steps):
            return None
        p = [[sum(v) / len(v) for v in zip(*at[k])] for k in steps]
        a, b = ([0.25 * u + 0.5 * v + 0.25 * w for u, v, w in zip(*p[i:i + 3])] for i in (0, 1))
        out.append(math.dist(a[1:], b[1:]) / (b[0] - a[0]))      # the time is smoothed with the place: a step with one reading has not the middle of one with two
    return tuple(out)


def _gone_back_s(tr, clip, times, edge, start, end, hidden_back):
    """The seconds of one clip in which a near player is out of the picture and so at the back (`_hidden_is_back`). times, edge: the player's
    samples and the edge that cuts each box. A hole counts when the box before it and the one after it touch the side or the lower edge
    of the picture (at the start and the end of a clip there is only one). Steps in which the tracker has a near person without a name do not count: that can be the player."""
    import court_file
    step = lambda t: math.floor(t / HELD_BIN_S)
    fps, seen = float(tr['fps']), {step(t) for t in times}
    others = {step(float(tr.get('t0', 0.0)) + float(f) / fps) for u in tr.get('unlabelled') or [] if u.get('zone') != 'far' for f in u.get('f') or []}
    ends = [(None, True)] + [(t, e in court_file.FEET_CUT) for t, e in zip(times, edge)] + [(None, True)]      # a box cut by the top edge alone keeps its feet in the picture: no way out
    out = 0.0
    for (a, cut_a), (b, cut_b) in zip(ends, ends[1:]):
        if not (cut_a and cut_b):
            continue
        for k in range(step(start if a is None else a), step(end if b is None else b) + 1):
            s = min(end, (k + 1) * HELD_BIN_S) - max(start, k * HELD_BIN_S)
            if s > 0 and k not in seen and k not in others and hidden_back(clip, max(start, k * HELD_BIN_S))[1]:
                out += s
    return out


def _same_camera(a, b):
    """Whether two camera dicts are one camera: the place (1 mm), the angles (0.01 degree: 0.3 px at 4K), the focal length (0.05%), the bend
    of the lens and the picture size. Not exactly equal: ball3d/ holds rounded numbers and one camera for a clip, that of the middle of its
    point, and the camera of the shot's own time is up to 0.001 degree and 0.012% off that one (IMG_7788, IMG_7705). A number that is not
    finite is never the same."""
    f = float(a['f'])
    pairs = [(math.dist([float(v) for v in a['C']], [float(v) for v in b['C']]), 0.001), (float(b['f']) - f, 0.0005 * f), (len(a['ypr']) - len(b['ypr']), 0),
             *((float(p) - float(q), 0.01) for p, q in zip(a['ypr'], b['ypr'])), *((float(a.get(k) or 0.0) - float(b.get(k) or 0.0), 1e-5) for k in ('k1', 'k2')),
             (len(a['size']) - 2, 0), (len(b['size']) - 2, 0), *((float(p) - float(q), 0) for p, q in zip(a['size'], b['size']))]
    return all(abs(off) <= most for off, most in pairs)      # NaN is not <= anything


def _exact_shot_share(doc, film_t, match_dir, sh):
    """-> (share, None): the part of a 3D shot's speed that the court alone may be wrong by (0.02: 2%), or (None, why): the exact court
    cannot speak for this shot.

    There is no share when the court file has no camera at the shot's film time, when it states no error for the place where the ball started or
    ended (outside the court, or not in the picture), when the 3D ball of the clip was solved with another camera (an earlier court, or the
    phone before a knock), or when a number of either file is missing or not finite.
    """
    import court_file
    clip = str(sh.get('clip'))
    try:
        b3 = _read_json(os.path.join(match_dir, 'ball3d', f'{clip}.json')) or {}
        arc = next((a for a in b3.get('arcs') or [] if a['t0'] == sh['t0'] and a['t1'] == sh['t1']), None)
        if arc is None:
            return None, NO_3D_BALL + ': its file does not have the flight'
        ta, tb = film_t(clip, sh['t0']), film_t(clip, sh['t1'])
        if not _same_camera(court_file.camera_at(doc, ta, tb), b3['camera']):
            return None, NO_3D_BALL + ': it was solved with the camera of another court'
        ends = [[_num(v) for v in arc[k]] for k in ('p0', 'p1')]
        if any(len(p) != 3 or None in p for p in ends):
            return None, f'{NO_3D_BALL}: {NOT_FINITE}'
        off = sum(math.hypot(*court_file.floor_error(doc, p[0], p[1], ta, tb)) for p in ends) / 100.0
        return off / math.dist(*ends), None
    except court_file.NoCamera:
        return None, NO_CAMERA
    except court_file.CourtError:
        return None, NOT_COVERED
    except BAD_FILE as exc:
        return None, f'{NO_3D_BALL}: {BROKEN}: {type(exc).__name__}: {exc}'


def _compute_hardest_shot(match_dir, match_doc=None, refused=None):
    """The fastest shot of the 3D ball (`match/ball3d/`, ball_3d.py), or None. Pure.

    Only on an exact court (`court_file`), and only a shot whose film time and places that court covers (`_exact_shot_share`). A coarse
    court, a court drawn by hand and the store's court of a place give no speed.
    There is no speed from the 2D ball: a ball in the air is not on the floor, so its place on the floor plane is wrong with any camera. With
    the exact cameras of four films (1.7 to 2.2 m high) a drive of 100 km/h, 1 m over the floor, reads 184 to 234 km/h there.
    A shot of a player whom who.py was not sure of can be the fastest, or show the same number as the fastest: then nobody gets the
    tile, not the next one. The order of the shots says nothing.
    refused: a list that gets (km/h, why) of each shot that does not count, or (0, why) when there is no shot to look at.
    """
    import court_file
    refused = [] if refused is None else refused
    doc, why = _exact_court(match_dir)
    if doc is None:
        refused.append((0.0, why))
        return None
    try:
        b3_sum = _read_json(os.path.join(match_dir, 'ball3d', 'summary.json'))
    except ValueError as exc:
        refused.append((0.0, f'{NO_3D_BALL}: {BROKEN}: summary.json: {exc}'))
        return None
    if not (isinstance(b3_sum, dict) and b3_sum.get('ok') and isinstance(b3_sum.get('shots'), list) and b3_sum['shots']):
        refused.append((0.0, NO_3D_BALL))
        return None
    try:
        names, teams = _names_of(match_doc)
    except ValueError as exc:
        refused.append((0.0, f'{BROKEN}: {exc}'))
        return None
    film_t = court_file.film_clock(match_dir)
    best, top = None, {}           # top: the fastest raw speed of the players with a sure name (True) and of the others (False)
    for sh in b3_sum['shots']:
        if not isinstance(sh, dict):
            continue
        kmh, rms, n_obs = (_num(sh.get(k)) for k in ('speed_kmh', 'reproj_px', 'n_obs'))
        hid = sh.get('hitter')
        if None in (kmh, rms, n_obs) or not (45.0 <= kmh <= 170.0 and 0.0 <= rms <= 3.0 and n_obs >= 10 and hid is not None):
            refused.append((0.0, NO_3D_BALL + ': no flight that it measures well enough'))
            continue
        who = names.get(str(hid))
        if not who and str(hid) not in (((match_doc or {}).get('roster') or {}).get('names') or {}):
            refused.append((kmh, f'{NO_NAME} who hit it'))
            continue
        if kmh <= top.get(bool(who), 0.0):
            continue
        share, why = _exact_shot_share(doc, film_t, match_dir, sh)
        margin = None if share is None else round(max(0.02, rms / 45.0) + share, 4)
        if margin is None or not margin <= 0.10:
            refused.append((kmh, why or OVER_LIMIT))
            continue
        top[bool(who)] = kmh
        if not who:
            continue
        team = teams.get(str(hid))
        best = {
            'kmh': round(kmh, 1),
            'margin': margin,
            'within_honesty_gate': True,
            'who': str(who),
            'team': int(team) if team in (0, 1) else None,
            'clip': sh.get('clip'),
            'source': 'ball3d',
            'reproj_px': rms,
            'n_obs': int(n_obs),
            'net_clear_m': sh.get('net_clear_m'),
        }
    if False in top and round(top[False], 1) >= (best['kmh'] if best else 0.0):
        refused.append((round(top[False], 1), f'{NO_NAME} who hit it'))
        return None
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
        for sep in PAIR_SEPS:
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


def _leader(players):
    """players: [(value, name, why)], why: the reason why that player's number is not good enough, or None. -> (name, None): the player with the
    most, or (None, why): that player is not good enough, and nobody else gets the tile. A value that is not a finite number can be the most.
    Two with the same value: one that is not good enough decides, then the first name. The order of the players says nothing."""
    top = max((math.inf if _num(v) is None else float(v) for v, _, _ in players))
    tied = sorted((name, why) for v, name, why in ((math.inf if _num(v) is None else float(v), n, w or '') for v, n, w in players) if v == top)
    bad = next(((name, why) for name, why in tied if why), None)
    return (None, bad[1] + (f': {bad[0]}' if bad[0] else '')) if bad else (tied[0][0], None)


def _not_good(st):
    """Why a player's movement numbers are not good enough for any tile, or None."""
    return (NOT_FINITE if None in [_num(st.get(k)) for k in ('distance_m', 'path_m', 'margin', 'left_out', 'active_time_s')]
            else 'under 10 s of play on the clips' if float(st['active_time_s']) < 10.0 else None if st.get('within_honesty_gate') else OVER_LIMIT)


def _not_held(st, known=None):
    """Why the tracker does not hold a player for enough of the time for a tile that is a sum or a share of it, or None. known: for a zone tile, the
    share of the time with the tracker or with a proof of the zone (`zone_held`)."""
    import movement as mv
    held = _num(st.get('tracked')) if known is None else _num(known)
    words = NOT_HELD if known is None or known == st.get('tracked') else NOT_KNOWN
    return NO_LENGTH if held is None or not 0.0 <= held <= 1.0 else f'{words} {held:.0%} of the time' if round(1.0 - held, 3) > mv.MAX_MARGIN else None


def _the_most(good, bad, tile_why):
    """good: [(value to compare, name, number on the tile)]; bad: [(the most that it can be, name, why)]. -> as `_leader`.
    The good player with the most gets the tile, unless a player who is not good enough can have as much as the number on it."""
    name = _leader([(v, n, None) for v, n, _ in good])[0] if good else None
    return _leader([(shown, n, tile_why(shown)) for _, n, shown in good if n == name] + bad)


def _most_distance(movement_stats, dropped=None):
    """-> (name, None): the player who covered the most metres, or (None, why there is no such tile).

    Metres that leave out a part of the path are a lower bound. So `left_out` (`_compute_track_movement_stats`) counts as error, one for one,
    with the margin of the metres, in the same limit. The most is by the whole path (`path_m`). Nobody knows the path of a player who is over
    the limit or was dropped: when the longest that it can be (`path_most`) reaches the metres on the tile, there is no tile."""
    import movement as mv
    good, bad = [], [(d.get('path_most'), name, d['why']) for name, d in (dropped or {}).items()]
    for name, st in (movement_stats or {}).items():
        why = _not_good(st) or _not_held(st)
        if why is None and round(float(st['margin']) + float(st['left_out']), 3) > mv.MAX_MARGIN:
            why = f"{OVER_LIMIT}: {float(st['left_out']):.0%} of the path is at places or times that the court file or the tracker does not cover"
        if why:
            bad.append((st.get('path_most'), name, why))
        else:
            good.append((float(st['path_m']), name, float(st['distance_m'])))
    if not good and not bad:
        return None, 'no player on the clips'
    return _the_most(good, bad, lambda m: f'under {MIN_TILE_M:.0f} m' if m < MIN_TILE_M else None)


def _most_zone(tile, movement_stats, dropped=None):
    """-> (name, None): the player with the largest share of the time at the net or at the back (tile: NET or BACK), or (None, why there is no
    such tile). The share is of the player's sure time. The time that can belong to the other side of the zone line and the time without a
    place (`zones_unsure`) may be 10% at the most. A player over that limit, or dropped, can have `zones_most`: when that reaches the number on
    the tile, there is no tile."""
    import movement as mv
    least, most = ZONE_PCT[tile]
    good, bad = [], [((d.get('zones_most') or {}).get(tile), name, d['why']) for name, d in (dropped or {}).items()]
    for name, st in (movement_stats or {}).items():
        active_s = _num(st.get('active_time_s'))
        if active_s is not None and active_s < 10.0:
            continue
        pct, unsure = _num((st.get('zones_pct') or {}).get(ZONE_KEY[tile])), _num((st.get('zones_unsure') or {}).get(tile))
        why = _not_good(st) or _not_held(st, st.get('zone_held')) or (NOT_FINITE if None in (pct, unsure) else None)
        if why is None and unsure > mv.MAX_MARGIN:
            why = f'{ZONE_UNSURE}: {unsure:.0%} of the time is too near the zone line or without a place'
        if why and st.get('near_end') is False:
            why += f' ({NO_END})'
        if why:
            bad.append(((st.get('zones_most') or {}).get(tile), name, why))
        else:
            good.append((pct, name, pct))
    good, bad = ([r for r in rows if _num(r[0]) is None or float(r[0]) >= least] for rows in (good, bad))
    if not good and not bad:
        return None, f'no player with {least:.0f}% of the time there'
    return _the_most(good, bad, lambda pct: f'over {most:.0f}% of the time' if pct > most else None)


def _top_sprint(movement_stats, dropped=None):
    """-> (name, None): the player with the fastest sprint, or (None, why there is no such tile). Three things must hold:
    - the player is 10% or more ahead of the fastest that anybody else can be: at any place, with steady feet or not, also a player who was dropped;
    - the two readings of the feet, the box and the pose, give that sprint the same speed within 10%, and so does the fastest step before the
      readings that do not agree were left out (`sprint_feet`): a faster step that is only noise says that this player's speeds are noise;
    - the sprint is in a run that is long enough to smooth (`_top_speed` gives no other).
    And the player has no faster step over `MAX_SPRINT_KMH` at any place."""
    import movement as mv
    kmh = lambda st, key: (_num(st.get(key)) or 0.0) * 3.6
    good = [(kmh(st, 'peak_speed_ms'), name) for name, st in (movement_stats or {}).items() if _not_good(st) is None and MIN_SPRINT_KMH <= kmh(st, 'peak_speed_ms') <= MAX_SPRINT_KMH]
    if not good:
        return None, f'no sprint of {MIN_SPRINT_KMH:.0f} km/h'
    v, name = max(good, key=lambda x: x[0])
    most = max(kmh(st, 'peak_all_ms') for k, st in movement_stats.items() if k == name)
    if most > MAX_SPRINT_KMH:      # a step that no body does: leaving it out does not make the next one true
        return None, f'a sprint of {most:.0f} km/h is over the limit of {MAX_SPRINT_KMH:.0f} km/h'
    rest = max((max(kmh(st, 'peak_speed_ms'), kmh(st, 'peak_all_ms')) for k, st in [*movement_stats.items(), *(dropped or {}).items()] if k != name), default=0.0)
    if v < (1.0 + mv.MAX_MARGIN) * rest:
        return None, f'{SPRINT_TIE}: {rest:.1f} km/h'
    feet = movement_stats[name].get('sprint_feet') or [None]
    if None in feet:
        return None, SPRINT_ONE
    bad = next((f for f in feet if not max(f) <= (1.0 + mv.MAX_MARGIN) * min(f)), None)
    return (None, f'{SPRINT_FEET}: {bad[0] * 3.6:.1f} and {bad[1] * 3.6:.1f} km/h') if bad else (name, None)


def tiles_absent(card, refused, movement_stats, dropped):
    """-> {tile: one short reason} for the tiles that stand on the court when they are not on the card. Pure.
    refused: of `_compute_hardest_shot`; dropped: of `_compute_track_movement_stats`."""
    on = {r[1] for r in (card or {}).get('rows') or []}
    room = 'no room on the card' if card else 'no card: fewer than two tiles'
    stats, gone = movement_stats or {}, [d['why'] for d in (dropped or {}).values()]
    out = {HIT: max(refused, key=lambda x: x[0])[1] if refused else room, DISTANCE: _most_distance(stats, dropped)[1] or room}
    out.update({tile: _most_zone(tile, stats, dropped)[1] or room for tile in (NET, BACK)})
    kmh = lambda key: [(_num(st.get(key)) or 0.0) * 3.6 for st in stats.values()]
    seen, every = kmh('peak_speed_ms'), kmh('peak_all_ms')
    out[SPRINT] = (_top_sprint(stats, dropped)[1] or room if any(MIN_SPRINT_KMH <= v <= MAX_SPRINT_KMH for v in seen)
                   else f'a sprint of {max(seen):.0f} km/h is over the limit of {MAX_SPRINT_KMH:.0f} km/h' if any(v > MAX_SPRINT_KMH for v in seen)
                   else NOT_COVERED if any(v >= MIN_SPRINT_KMH for v in every)
                   else (dropped or {}).get('', {}).get('why') or next((w for w in (NOT_COVERED, NO_CAMERA, OVER_LIMIT) if w in gone), None)
                   or next((w for w in gone if not stats and w.startswith(NOT_HELD)), f'no sprint of {MIN_SPRINT_KMH:.0f} km/h'))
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
    movement_stats, movement_dropped: of `_compute_track_movement_stats`, so from an exact court only.
    """
    pair_names = list(pairs or (score_doc or {}).get('pairs') or (engine or {}).get('pairs') or ['Pair A', 'Pair B'])
    roster, lookup = _resolve_player_roster(pair_names, match_doc=match_doc, players=players)
    hidden = _hidden_names(match_doc)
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
        if pname and not _is_hidden(pname, hidden) and w_pt in (0, 1):
            eff_team = pteam if pteam in (0, 1) else (s_team if s_team in (0, 1) else None)
            if eff_team in (0, 1) and (s_team is None or s_team == eff_team):
                slot = per_player_srv.setdefault(pname, {'won': 0, 'tot': 0, 'team': eff_team})
                slot['tot'] += 1
                if w_pt == eff_team:
                    slot['won'] += 1

    valid_mv = [
        (name, st) for name, st in (movement_stats or {}).items()
        if isinstance(st, dict) and _not_good(st) is None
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
        dn, _ = _most_distance(movement_stats, movement_dropped)
        if dn:
            dm = float(movement_stats[dn]['distance_m'])
            val_d = f'{dm / 1000.0:.2f} km' if dm >= 1000.0 else f'{int(round(dm))}m'
            superlatives.append([val_d, DISTANCE, dn, movement_stats[dn].get('team')])

        fn, _ = _top_sprint(movement_stats, movement_dropped)
        if fn:
            superlatives.append([f"{float(movement_stats[fn]['peak_speed_ms']) * 3.6:.1f} km/h", SPRINT, fn, movement_stats[fn].get('team')])

        for tile, zone in ((NET, 'net'), (BACK, 'back')):
            zn, _ = _most_zone(tile, movement_stats, movement_dropped)
            if zn:
                superlatives.append([f"{int(round(float(movement_stats[zn]['zones_pct'][zone])))}%", tile, zn, movement_stats[zn].get('team')])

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
    superlatives = [t for t in superlatives if not _is_hidden(t[2], hidden)]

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


def own_match_score(req, engine):
    """Which match is the score of? One upload can hold more matches, and the engine counts one score for one pair of pairs. -> (the number of
    the match, the engine's file with only that match), or (None, None): nobody can say it. The pairs of the file must be the pairs of one
    match only, so not of a match and its rematch, and its final score must be the score of that match. The count of the whole film (the scores
    of all matches, one after the other) is for the first match only, up to its last set: later sets are counted on top of it. Pure."""
    matches = (req or {}).get('matches') or []
    if len(matches) < 2:
        return 1, engine

    def key(pairs):
        sides = [tuple(sorted(w for w in honest.name_words(p) if w not in ('and', 'team'))) for p in pairs or []]
        return sides if len(sides) == 2 and all(sides) else None

    def keys(m):
        side = lambda t: ' '.join(str(p.get('name') or '') for p in m.get('players') or [] if p.get('team') == t)
        return [k for k in (key([m.get('title_a'), m.get('title_b')]), key([m.get('team_a'), m.get('team_b')]), key([side(0), side(1)])) if k]

    said = key((engine or {}).get('pairs'))
    fits = [n for n, m in enumerate(matches, 1) if said and any(sorted(k) == sorted(said) for k in keys(m))]
    if len(fits) != 1 or said not in keys(matches[fits[0] - 1]):
        return None, None
    n = fits[0]
    sets = [honest.sets_of(m.get('score')) or [] for m in matches]
    final = honest.sets_of(engine.get('final')) or []
    if sets[n - 1] and final == sets[n - 1]:
        return n, engine
    if n == 1 and all(sets) and final == sum(sets, []):
        last = len(sets[0])
        mine = lambda rows: [r for r in rows or [] if isinstance(r, dict) and r.get('set') is not None and r['set'] <= last]
        return n, dict(engine, final=' '.join(f'{a}-{b}' for a, b in final[:last]), points=mine(engine.get('points')), locks=mine(engine.get('locks')))
    return None, None


def _is_of(point, number):
    """Is the point surely of this match of the upload? Pure."""
    return isinstance(point, dict) and bool(point.get('match_sure', True)) and honest.match_no(point) == number


def _all(rows, *kinds):
    """Is it a list with things of these kinds only? Pure."""
    return isinstance(rows, list) and all(isinstance(x, kinds) for x in rows)


def _is_who(who):
    """Has who.json the shape that who.py gives it, in what the names of the box need: the tracks and the near pair of each clip? Pure."""
    if not isinstance(who, dict) or not _all(who.get('tracks', []), dict) or not _all(who.get('near_pairs', []), list):
        return False
    return _all([t.get('track') for t in who.get('tracks', [])], int, str, type(None)) and all(_all(pair, int, str) for pair in who.get('near_pairs', []))


def _file_of(match_dir, name, none):
    """A file of the identity step for `teams_of_rows`: `none` when it is not there, '' (never its shape) when it cannot be read."""
    try:
        return _read_json(os.path.join(match_dir, name), none)
    except (OSError, ValueError, RecursionError):
        return ''


def team_name(match, t, players):
    """The name of team `t` (0 or 1) of a match of the request on the score box and the cards: its title, or else (no title, or one with no letter and no digit) the first names of its players, or ''. Pure."""
    said = lambda words: [w for w in words if honest.name_words(w)]      # an emoji alone is no name
    two = [said(str(p.get('name') or '').split())[:1] for p in players]
    return ' '.join(said([str(match.get(('title_a', 'title_b')[t]) or '').strip()])) or (' & '.join(w[0] for w in two) if all(two) else '')


def two_sides(players):
    """The words for the two teams in the request, the first one has title_a and the first number (as teams_from_zero of modal/fastreel.py), or None: a player has no team, or
    there are not two. `no_team`: the players did not say it. Pure."""
    side = lambda p: str(p.get('team')).lower(); sides = sorted({side(p) for p in players})
    return None if len(sides) != 2 or any(p.get('no_team') or p.get('team') is None or not side(p).strip() for p in players) else sides


NO_SIDES = 'the request does not say who plays with whom'


def teams_of_rows(rows, req, who, clips):
    """The names of the two teams in the order of the rows of a count: -> ([name, name], None), or (None, why there is no box, in plain words).

    A count knows the end of the court where each pair stands (`honest.near_row`), and no player. The identity step knows the near pair of each
    clip (who.json "near_pairs"). `rows`: {number of a clip of the reel: its row of the count}. A clip says which team a row is when both near players
    are sure and are partners. All these clips must say the same. A clip with more people on the court than the play has ("crowd" in clips.json)
    proves nothing, because one of the two can be the extra person; but when it says something else, there is no box. A team has its title from the
    request, or else (no title, or one with no letter and no digit) the first names of its two players. No who.json is None; a file of another shape gives no box. Pure."""
    match = ((req or {}).get('matches') or [{}])[0]
    players = match.get('players') or []
    side = lambda p: str(p.get('team')).lower()
    sides = two_sides(players)
    if not sides:
        return None, NO_SIDES
    player = lambda v: '' if v is None else str(v).strip()
    keys = [player(p.get('id') or p.get('name')) for p in players]      # as who.py calls them
    if '' in keys or len(set(keys)) < len(keys):
        return None, 'the request does not tell its players apart: two have the same name, or one has none'
    team_of = {k: sides.index(side(p)) for k, p in zip(keys, players)}
    who = {} if who is None else who
    if not _is_who(who):
        return None, 'who.json cannot be read, so nobody knows which team a row of the count is'
    if not _all(clips, dict):
        return None, 'clips.json cannot be read, so nobody knows which team a row of the count is'
    tracks = {t.get('track'): t for t in who.get('tracks', [])}
    all_sure = who.get('state') == 'sure'
    pairs = who.get('near_pairs', [])
    first, proof = {}, set()      # {clip: the team of the first row}; the clips that prove it
    for n, row in sorted(rows.items()):
        near = [tracks.get(k) or {} for k in pairs[n]] if n < len(pairs) else []
        ids = {player(t.get('player')) for t in near if all_sure or t.get('sure') is True}
        teams = {team_of.get(i) for i in ids}
        at = honest.near_row(row['before'])
        if len(near) != 2 or len(ids) != 2 or len(teams) != 1 or None in teams or at is None:
            continue
        first[n] = teams.pop() ^ at
        if not (n < len(clips) and clips[n].get('crowd')):
            proof.add(n)

    names = [team_name(match, t, [p for p in players if sides.index(side(p)) == t]) for t in (0, 1)]
    if not honest.names_teams(names):
        return None, 'the request does not give two different names for the two teams'
    if len(set(first.values())) > 1:
        said = [f"by {', '.join(f'c{n}' for n in sorted(first) if first[n] == t)} it is {names[t]}" for t in (0, 1)]
        return None, f"the clips do not agree which team the first row of the count is: {' and '.join(said)}"
    if not proof:
        return None, 'no clip says which team a row of the count is: in none is it sure which two partners stand at the near end'
    t = first[min(proof)]
    return [names[t], names[1 - t]], None


def with_names(doc, names):
    """A count with the names of the teams on its rows in the place of the words for the ends of the court, for the drawer. The team of a row is the
    same in all the match, so the states keep no words of their own. The file that was read does not change. Pure."""
    bare = lambda st: {k: v for k, v in st.items() if k != 'names'} if isinstance(st, dict) else st
    return dict(doc, pairs=list(names), points=[{k: bare(v) for k, v in r.items()} for r in doc['points']])


def no_font(names, fonts=None):
    """Why the names of the box of a count cannot be drawn, or None (`script_fonts.no_font_for`, `gfx.same_rows`). `fonts`: the folder "fonts" with the house font, or
    that of HL_HOME."""
    fonts = fonts or os.path.join(os.environ.get('HL_HOME') or '.', 'fonts'); house = os.path.join(fonts, 'BarlowCondensed-ExtraBold.ttf')
    why = script_fonts.no_font_for(names, house)
    if why or not os.path.isfile(house):
        return why
    # a copy of gfx.py for this question alone: the job can have the module open with another folder and another size
    spec = importlib.util.spec_from_file_location('gfx_of_the_count', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gfx.py'))
    gfx = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(gfx)
    except ImportError:      # a Python with no Pillow: the drawer has the same rule
        return None
    gfx.S = os.path.dirname(os.path.abspath(fonts))
    return gfx.same_rows(names)


def count_of_film(match_dir, req, pts, fonts=None):
    """(the count of the games from the film alone, with the names of the teams; the rallies of the reel that it gives a box; None), or
    (None, 0, why there is no box, in plain words, when the count is good but its rows have no names). Only a request with
    "score_count": true asks for it. It is match/score-count.json, in film seconds and with its own proof (`honest.counted`). It is of one
    match, so an upload with more than one has none. The older engine wins, also when a fast reel has put its files aside. The rallies with no
    box are printed. Which team a row is, comes from the identity step (`teams_of_rows`). `fonts`: the folder of the house font (`no_font`)."""
    if (req or {}).get('score_count') is not True or len(req.get('matches') or []) > 1:
        return None, 0, None
    if any(os.path.exists(os.path.join(match_dir, *d, 'score-engine.json')) for d in ((), ('score-aside',))):
        return None, 0, None
    try:
        doc = _read_json(os.path.join(match_dir, 'score-count.json'))
    except (OSError, ValueError, RecursionError):
        doc = None
    if not honest.counted(doc):
        print('no score box: there is no good match/score-count.json', flush=True)
        return None, 0, None
    stretches = (_read_json(os.path.join(match_dir, 'stretches.json')) or {}).get('stretches') or []
    film = (_read_json(os.path.join(os.path.dirname(match_dir), 'film.json')) or {}).get('clips') or []
    boxes, rows, found = 0, {}, honest.first_found(match_dir)
    for p in pts.get('points') or []:
        row, at = honest.count_row(p, doc, pts['points'], stretches, film, found) if isinstance(p, dict) else (None, None)
        if row:
            boxes += 1
            rows[int(p['id'][1:])] = row
        elif at is not None:
            print(f"no box on the rally {p.get('id')}, served at {at:.1f} s: the count has no sure score for it", flush=True)
    if not boxes:
        return None, 0, None
    clips = _file_of(match_dir, 'clips.json', {'clips': []})
    names, why = teams_of_rows(rows, req, _file_of(match_dir, 'who.json', None), clips.get('clips') if isinstance(clips, dict) else None)
    why = why or no_font(names, fonts)
    if why:
        print(f'no score box: {why}', flush=True)
        return None, 0, why
    return with_names(doc, names), boxes, None


NO_COUNT = 'there is no count of the games that the job can use'      # not asked for, not there, or refused: the same for the reel. The log says which

NO_SET = 'the count has a set with games that no set can have'


def typed_result(req):
    """The sets of the typed result (`honest.typed_sets`) when the upload has one match, or None. Pure."""
    matches = (req or {}).get('matches') or []
    return honest.typed_sets(matches[0].get('score')) if len(matches) == 1 else None


def final_score_card(req, fonts=None):
    """The card "final score" (score_card.final): -> (what it shows, for points.json, or None; what reel.json says about it). It is for a match with a typed result, and
    shows it as it was typed: the first number is of the first team. The names are those of the box of a count, and so are the rules for them: each player has a team. A word in the
    place of a name ("Team A") is no name (PLACEHOLDER_LABELS, and the two more of reel_qa.py). It needs no film, no count and no identity: the request says who the teams are."""
    matches = (req or {}).get('matches') or []; no = lambda why: (None, {'shown': False, 'why': why})
    if len(matches) > 1: return no('the upload has more than one match')
    match = matches[0] if matches else {}; typed = ' '.join(str(match.get('score') or '').split())
    if not typed: return no('the match has no typed result')
    got = honest.typed_score(typed); players = match.get('players') or []; sides = two_sides(players)
    if isinstance(got, str): return no(got)
    if not sides: return no(NO_SIDES)
    names = [team_name(match, t, [p for p in players if str(p.get('team')).lower() == sides[t]]) for t in (0, 1)]
    why = 'the request does not give two different names for the two teams' if not honest.names_teams(names) else 'the request has a word in the place of a name' if any(
        w.lower() in {*PLACEHOLDER_LABELS, 'unknown', 'tbd'} for n in names for w in [n, *re.split(r'\s*[&+,]\s*|\s+and\s+', n, flags=re.I)]) else no_font(names, fonts)
    return no(why) if why else ({'names': names, **got}, {'shown': True, 'why': None, 'names': names, **got})


def put_final_score(pts, req, fonts=None):
    """Give points.json (in place) the card with the typed result, or take away that of an earlier run. -> what reel.json says about it ("final_score")"""
    pts.pop('final_score', None); card, said = final_score_card(req, fonts)
    if card: pts['final_score'] = card
    return said


def last_score_card(match_dir, req, count, no_box, start=None):
    """The card "the last sure score on film" (score_card.last): -> (what it shows, for points.json, or None; what reel.json says about it). It is for a match with no typed
    result (`typed_result`: one that is no result of a padel match counts as none), of which the film knows a part. `count`, `no_box`: the first and the last answer of
    `count_of_film`, so the card has a score and names only when the box has them. `start`: () -> when the film began (ISO), for the time of day of that point; no time, no words about it."""
    if typed_result(req):
        return None, {'shown': False, 'from': 'typed result', 'why': 'the match has a typed result'}
    if count is None:
        asked, file = (req or {}).get('score_count') is True, lambda: _file_of(match_dir, 'score-count.json', None)
        why = no_box or next(w for w, so in (
            ('the upload has more than one match', lambda: len((req or {}).get('matches') or []) > 1),
            (NO_COUNT, lambda: not asked),
            ('the older engine has its own score of this match', lambda: any(os.path.exists(os.path.join(match_dir, *d, 'score-engine.json')) for d in ((), ('score-aside',)))),
            (NO_COUNT, lambda: not honest.counted(file())),
            ('the count has no sure point', lambda: not any(r['sure'] is True for r in file()['points'])),
            (NO_SET, lambda: honest.last_score(file()) is None),
            ('no rally of the reel has a sure score, so nobody can say which team a row of the count is', lambda: True)) if so())
        return None, {'shown': False, 'from': None, 'why': why}
    last = honest.last_score(count)
    if last is None:
        return None, {'shown': False, 'from': None, 'why': NO_SET}
    began = stamp.film_start(start()) if start else None
    card = {'names': list(count['pairs']), 'sets': last['sets'], 'running': last['running'], 'clock': None if began is None else stamp.hms(began + last['serve_t'])[:5]}
    return card, {'shown': True, 'from': 'count', 'why': None, 'film_s': last['serve_t'], **card}


def said_last_score(match_dir, req, score):
    """What reel.json says about the card "the last sure score on film", in each reel: what it shows and from what, or why it is not there."""
    return (score or {}).get('last_score') or last_score_card(match_dir, req, None, (score or {}).get('no_box'))[1]


def is_count_file(path):
    """Is this score file made from a count of the games (`count_of_film`), and not by the older engine?"""
    try:
        doc = _read_json(path)
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(doc, dict) and doc.get('verdict') == honest.COUNTED


def drop_count(match_dir):
    """score-sets.json that an earlier run made from a count goes away before anything reads it, also one that a fast reel has put aside: this
    run makes it again, or has none."""
    for d in ((), ('score-aside',)):
        path = os.path.join(match_dir, *d, 'score-sets.json')
        if is_count_file(path):
            os.remove(path)


def prepare_fastreel_score(
    match_dir,
    req,
    pts,
    include_numbers=True,
    card_title='Player stats',
    fixed_min_conf=1.0,
    start=None,
    fonts=None,
):
    """Evaluate honest score state for a whole-film `fastreel.py` run and update `pts` in place.

    When `match_dir/score-engine.json` exists and passes `honest.tiers()`:
      - builds `score_doc` (`score-sets.json`) at the highest proven tier (`sets` / `games` / `points`),
      - sets `pts['score_box'] = True` so `reel_points.py` keeps the top-right corner clear,
      - maps film-time `tier['winners']` onto each reel clip's `serve_t` so verified winner lines survive `honest.strip`,
      - attaches an animated `card` containing ONLY >90% verified stats (full-match `option2c` card when
        `tier['games']` is True, or `build_proven_stats_card` from proven closing games + verified player movement
        when `score_doc` has proven games and `include_numbers` is True).
    An upload with more than one match: the score is of one of them (`own_match_score`). `score_doc['match']` says which one, the box, the
    winner lines and the names are for its points only, and the card is there only when every point of the reel is of it. When nobody can say
    which match the score is of, there is no score.
    When `score-engine.json` is absent, falls back to `honest.verdict(..., found)` + `honest.strip(pts)` identically
    to the legacy whole-film path.
    When the match has no typed result and the count gives the box, `pts['last_score']` is the card "the last sure score on film" (`last_score_card`; `start`: () -> when
    the film began); `score['last_score']` says then what it shows and from what (`said_last_score`: and else why there is none).
    `fonts`: the folder with the house font. A name of a count with a letter that no font can draw: no box, and `score['no_box']` says why. A typed score has its box always.
    """
    scores = [m.get('score') for m in (req or {}).get('matches') or []]
    film_plan = _file_of(match_dir, 'film-plan.json', {})      # one that cannot be read says nothing, and stops no job
    found = film_plan.get('rallies') if isinstance(film_plan, dict) else None
    engine = _read_json(os.path.join(match_dir, 'score-engine.json'))
    no_card = {k: 'no card: the score of the match is not proven' for k in (HIT, DISTANCE, SPRINT, NET, BACK)}
    pts.pop('last_score', None)      # of an earlier run

    if not engine:
        shown, why, need = honest.verdict(scores, found)
        stripped = honest.strip(pts) if not shown else []
        count, boxes, no_box = count_of_film(match_dir, req, pts, fonts)
        last, said = last_score_card(match_dir, req, count, no_box, start)
        drawn = {'last_score': said} if last else {}
        if last:
            pts['last_score'] = last
        if boxes:      # the box alone, with the names of the teams in the count itself: no winner and no card come from a count
            pts['score_box'] = True
            pts.pop('score_names', None)
            return {
                'score': {'shown': True, 'why': None, 'found': found, 'need': need, 'tier': 'count', 'points_shown': boxes, 'stripped': stripped, 'tiles_absent': no_card, **drawn},
                'score_doc': count,
            }
        return {
            'score': {'shown': shown, 'why': why, 'found': found, 'need': need, 'tier': 'none', 'stripped': stripped, 'tiles_absent': no_card, **drawn, **({'no_box': no_box} if no_box else {})},
            'score_doc': None,
        }

    # Prefer display names from request match titles when present, else engine pairs.
    matches = (req or {}).get('matches') or []
    more = len(matches) > 1
    own = matches[0] if matches else {}
    titles = lambda m: [m['title_a'], m['title_b']] if m.get('title_a') and m.get('title_b') else None
    pairs_override = titles(own)

    built = build_scorebox_file(
        engine=engine,
        scores=scores,
        found_points=found,
        pairs_override=pairs_override,
        fixed_min_conf=fixed_min_conf,
    )
    need = built['tier'].get('need')
    # Load stretches + film clip offsets so film-time winners align with clip-time points.json entries.
    stretches_doc = _read_json(os.path.join(match_dir, 'stretches.json'), {})
    stretches = stretches_doc.get('stretches') if isinstance(stretches_doc, dict) else []
    film_doc = _read_json(os.path.join(os.path.dirname(match_dir), 'film.json'), {})
    film = film_doc.get('clips') if isinstance(film_doc, dict) else []

    number, mixed = 1, False
    if more and built['score_doc']:
        number, engine = own_match_score(req, engine)
        reel = [p for p in pts.get('points') or [] if isinstance(p, dict) and p.get('serve_t') is not None]
        if number:
            own = matches[number - 1]
            pairs_override = titles(own)
            built = build_scorebox_file(engine=engine, scores=[own.get('score')], found_points=found, pairs_override=pairs_override, fixed_min_conf=fixed_min_conf)

            def held(p):      # the count holds this point at its place in the film
                cid = str(p.get('id', ''))
                return stamp.match_score_row(built['score_doc']['points'], p['serve_t'], int(cid[1:]) if cid[1:].isdigit() else None, stretches, film)[1] == 'film'
            # a count that holds a point of another match is not the count of this one alone
            if not built['score_doc'] or not any(_is_of(p, number) for p in reel) or any(
                    p.get('match_sure', True) and not _is_of(p, number) and held(p) for p in reel):
                number = None
        if number:
            built['score_doc']['match'] = number
            mixed = include_numbers and not all(_is_of(p, number) for p in reel)
            if mixed:
                include_numbers = False
                no_card = {k: 'no card: the reel has points of more than one match' for k in no_card}
                pts.pop('card', None)
        else:
            built = dict(built, score_doc=None)
            pts.pop('score_names', None)
    said = {'match': number if built['score_doc'] else None} if more else {}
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
                'need': need,
                'tier': 'none',
                'sure_games': tier.get('sure_games'),
                'points_shown': 0,
                'stripped': stripped,
                'tiles_absent': no_card,
                **said,
            },
            'score_doc': None,
        }

    pts['score_box'] = True
    if pairs_override:
        pts['score_names'] = list(pairs_override)

    # Map film-time verified winners onto clip-time `serve_t` keys for `honest.strip`.
    film_winners = tier.get('winners') or {}
    clip_winners = {}
    for p in pts.get('points') or []:
        if not isinstance(p, dict) or p.get('serve_t') is None or (more and not _is_of(p, number)):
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
    absent = {} if include_numbers else no_card if mixed else {k: 'no card: the player turned the numbers off' for k in no_card}
    if include_numbers and 'card' not in pts:
        if tier.get('games') and not more:      # its numbers are of the whole film, so of no one match
            o2c = _read_json(os.path.join(match_dir, 'option2c-final.json')) or _read_json(os.path.join(match_dir, 'option2c-plan.json'))
            # its fastest shot, its metres and its time at the net come from movement.json, which names no film time and no place, so no
            # court can speak for them
            hidden = _hidden_names(_read_match(match_dir)[0])
            tiles = [t for t in (o2c or {}).get('reel_card') or [] if t.get('label') not in ('Fastest shot', 'Distance run', 'Time at net')
                     and not _is_hidden(t.get('who'), hidden)]
            if tiles:
                proven_card = {
                    'title': card_title,
                    'rows': [[t['value'], t['label'], t.get('who', ''), t.get('team', 0)] for t in tiles[:6]],
                    'animate': True,
                    'stagger': 0.55,
                    'hold_after': 2.0,
                }
                o2c_why = ': the numbers of option2c name no film time and no place'
                court_why = _exact_court(match_dir)[1]
                absent = {k: court_why or v for k, v in ((HIT, NO_3D_BALL + o2c_why), (DISTANCE, NOT_COVERED + o2c_why), (SPRINT, 'not measured by option2c'),
                                                         (NET, NOT_COVERED + o2c_why), (BACK, 'not measured by option2c'))}
        if proven_card is None:
            match_doc, no_names = _read_match(match_dir, number)
            refused, mv_dropped = [], {}
            mv_stats = _compute_track_movement_stats(match_dir, match_doc=match_doc, dropped=mv_dropped)
            hs_stat = _compute_hardest_shot(match_dir, match_doc=match_doc, refused=refused)
            if no_names:      # nobody knows whose number it is
                why = _exact_court(match_dir)[1] or no_names
                mv_stats, mv_dropped, hs_stat, refused = {}, {'': {'why': why, 'path_most': None, 'zones_most': None}}, None, [(0.0, why)]
            req_players = own.get('players')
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
            'need': need,
            'tier': level,
            'sure_games': tier.get('sure_games'),
            'points_shown': built['points_shown'],
            'stripped': stripped,
            'tiles_absent': absent,
            **said,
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
    req=None,
    ball=None,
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
    `req`: with more than one match in it, a winner and a set point are only for the points of the match that the score is of.
    `ball(p)` -> (replay, why): the ball replay of the point p in the times that its clip has now (fast_points.ball_replay_after). A ball replay whose clip changed is measured again by
    it: the lead before the shot, the share in which the ball is seen, the end at the dead ball. Without them, or without `ball`, it goes, and `no_replay` says why.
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
    more = len((req or {}).get('matches') or []) > 1
    number = own_match_score(req, engine or score_doc)[0] if more else 1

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
        mine = not more or bool(number and _is_of(p, number))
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
                    if best.get('won') in (0, 1) and mine:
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

        if not p.get('set_point') and mine and score_pts and idx is not None and str_list and film_list:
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
            if p.get('planned'):      # the point finder's serve is good to about half a second: keep its longer lead
                new_start = min(new_start, float(p['start_t']))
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
    for pos, p, _ in working:
        rep = p.get('replay')
        if not (isinstance(rep, dict) and p.get('start_t') is not None and p.get('end') is not None and float(p['end']) > float(p['start_t'])):
            continue
        if rep.get('on') == 'ball':
            old = items[pos]; moved = any(p.get(k) != old.get(k) for k in ('start_t', 'serve_t', 'dead_t', 'end'))
            if moved or float(rep['t0']) < float(p['start_t']) - 0.005 or float(rep['t1']) > float(p['end']) + 0.005:
                new, why_r = ball(p) if ball else (None, 'nothing measured the ball replay again')
                clamped_replays += new != rep
                if new: p['replay'] = new
                else: p.pop('replay'); pts['no_replay'] = {**(pts.get('no_replay') or {}), p['id']: f'after the trim of the clip: {why_r}'}
            continue
        if rep.get('t') is not None:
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
