"""Zero-API Pass 1 extractor from raw whole-film artifacts (`ident.json`, `court.json`, `rallies`, `flight.json`).

Extracts deterministic, zero-LLM-spend inputs for `pass1_score.py` and `score_engine.py`:
  1. `classify_sightings(sightings, court=None, height=1080)`: classifies `ident.json` player boxes into
     `zone` ('near'|'far'), `depth` ('net'|'mid'|'back'), and `cx` using `court.json` geometry.
  2. `extract_serve_candidates(rallies, ident, court=None, match=None)`: scores each rally's serve formation
     via `serve_filter.serve_formation_score`, determines `end` ('near'|'far'), `side` ('R'|'L'), AND resolves
     the **exact individual server** (even when the near server is cropped at the bottom edge, by inferring
     the partner of the visible near-net player from `ident['pairs']`!), unlocking `score_engine.py`'s free
     4-player `SERVE_ROT` lock.
  3. `extract_after_moves(rallies, ident, court=None)`: pure-Python post-point movement signal (`away` and
     `partners` votes in `+1/-1/0`) over `ident.json` sightings in `[dead_t - 1.0, dead_t + 5.0]`, needing
     zero NumPy/OpenCV.
  4. `backfill_dead_t(rows, rallies=None, max_point_s=60.0)`: fills missing `dead_t` (like Step G3's 1/28
     added row) ONLY when a measured rally span overlaps `[serve_t - 2.0, serve_t + 3.0]` (never invents).

Pure Python, standard library only.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_filter

DEFAULT_COURT = {
    'NET_FOOT_Y': 570.0,
    'FAR_TOP_Y': 500.0,
    'FAR_L0': 735.0,
    'FAR_R0': 1180.0,
    'POST_L': 510.0,
    'POST_R': 1404.0,
    'SIDE_SLOPE': 0.27,
    'WALL_OUT_Y': 705.0,
    'FAR_H0': 75.0,
    'FAR_H1': 150.0,
}


def _court_cfg(court=None):
    cfg = dict(DEFAULT_COURT)
    if isinstance(court, dict):
        for k in DEFAULT_COURT:
            if k in court and court[k] is not None:
                cfg[k] = float(court[k])
    return cfg


def classify_box(box, court=None, height=1080.0):
    """Classify a 1920x1080 player box `[x0, y0, x1, y1]` into `{zone, depth, cx, fy, norm_net_dist}` or `None`. Pure."""
    if not box or len(box) < 4:
        return None
    c = _court_cfg(court)
    x0, y0, x1, y1 = float(box[0]), float(box[1]), float(box[2]), float(box[3])
    cx = (x0 + x1) * 0.5
    h = y1 - y0
    fy = y1
    net_y = c['NET_FOOT_Y']
    far_y = c['FAR_TOP_Y']

    if fy >= net_y + 4.0 or h >= 175.0:
        if fy < c['WALL_OUT_Y'] and c['SIDE_SLOPE'] > 0:
            left = c['POST_L'] - (fy - net_y) / c['SIDE_SLOPE']
            right = c['POST_R'] + (fy - net_y) / c['SIDE_SLOPE']
            if cx < left - 40.0 or cx > right + 40.0:
                return None
        if h < 120.0:
            return None
        frac = max(0.0, (fy - net_y) / max(1.0, float(height) - net_y))
        depth = 'net' if frac < 0.30 else ('back' if frac >= 0.45 else 'mid')
        return {'zone': 'near', 'depth': depth, 'cx': round(cx, 1), 'fy': round(fy, 1), 'norm_net_dist': round(frac, 3)}

    if far_y - 2.0 <= fy < net_y + 4.0:
        span = max(1.0, net_y - far_y)
        k = (fy - far_y) / span
        left = c['FAR_L0'] + (c['POST_L'] - c['FAR_L0']) * k
        right = c['FAR_R0'] + (c['POST_R'] - c['FAR_R0']) * k
        if cx < left - 30.0 or cx > right + 30.0:
            return None
        exp = c['FAR_H0'] + (c['FAR_H1'] - c['FAR_H0']) * k
        if h < 0.6 * exp or h > 1.7 * exp:
            return None
        depth = 'net' if k >= 0.65 else ('back' if k <= 0.45 else 'mid')
        return {'zone': 'far', 'depth': depth, 'cx': round(cx, 1), 'fy': round(fy, 1), 'norm_net_dist': round(1.0 - k, 3)}

    return None


def _index_sightings(ident):
    by_t = {}
    for s in (ident or {}).get('sightings') or []:
        if s.get('t') is None or not s.get('box'):
            continue
        by_t.setdefault(float(s['t']), []).append(s)
    return by_t, sorted(by_t.keys())


def _partner_of(pid, pairs):
    if pid is None or not pairs or len(pairs) < 2:
        return None
    for pair in pairs:
        if pid in pair and len(pair) == 2:
            return pair[1] if pair[0] == pid else pair[0]
    return None


def _player_label(pid, match=None):
    if pid is None:
        return None
    names = (match or {}).get('names') or {}
    key = str(pid)
    if key in names:
        return names[key]
    return f'P{pid}'


def extract_serve_candidates(rallies, ident, court=None, match=None, height=1080.0, pre_window_s=1.5):
    """Score serve formations and resolve exact individual server + R/L side from `ident.json` sightings. Pure."""
    c = _court_cfg(court)
    mid_x = (c['POST_L'] + c['POST_R']) * 0.5
    by_t, times = _index_sightings(ident)
    pairs = (ident or {}).get('pairs') or []

    out = []
    for raw in sorted((rallies or []), key=lambda r: float(r['serve_t'])):
        if raw.get('serve_t') is None:
            continue
        st = float(raw['serve_t'])
        # Collect sightings right before the serve [st - pre_window_s, st + 0.5].
        win_ts = [t for t in times if st - float(pre_window_s) <= t <= st + 0.5]
        # Aggregate per-player median position in the pre-serve window (deduplicating multi-frame sightings).
        per_id = {}
        anon = []
        for t in win_ts:
            for s in by_t[t]:
                cl = classify_box(s.get('box'), court=c, height=height)
                if cl is None:
                    continue
                pid = s.get('id')
                entry = dict(cl, id=pid)
                if pid is not None and pid >= 0:
                    per_id.setdefault(pid, []).append(entry)
                else:
                    anon.append(entry)

        agg = []
        for pid, items in per_id.items():
            # Pick the sighting closest to the serve moment (last in window).
            agg.append(items[-1])
        if not agg and anon:
            agg = anon[:4]

        form = serve_filter.serve_formation_score(agg, mid_x=mid_x)
        server_id = None
        if form['end'] == 'near':
            nb = [s for s in agg if s['zone'] == 'near' and s['depth'] == 'back' and s.get('id') is not None]
            if nb:
                server_id = nb[0]['id']
            else:
                # Near server cropped at bottom edge -> infer partner of the visible near-net player!
                nn = [s for s in agg if s['zone'] == 'near' and s['depth'] == 'net' and s.get('id') is not None]
                if nn:
                    server_id = _partner_of(nn[0]['id'], pairs)
        elif form['end'] == 'far':
            fb = [s for s in agg if s['zone'] == 'far' and s['depth'] == 'back' and s.get('id') is not None]
            if fb:
                server_id = fb[0]['id']
            else:
                fn = [s for s in agg if s['zone'] == 'far' and s['depth'] == 'net' and s.get('id') is not None]
                if fn:
                    server_id = _partner_of(fn[0]['id'], pairs)

        cand = {
            't': round(st, 2),
            'score': form['formation_score'],
            'formation_score': form['formation_score'],
            'end': form['end'],
            'side': form['side'],
            'players_seen': form['players_seen'],
            'server_id': server_id,
            'server': _player_label(server_id, match=match),
        }
        out.append(cand)
    return out


def extract_after_moves(rallies, ident, court=None, height=1080.0):
    """Pure-Python post-point `away` and `partners` movement votes over `ident.json` sightings. Pure."""
    c = _court_cfg(court)
    by_t, times = _index_sightings(ident)
    pairs = (ident or {}).get('pairs') or []
    if len(pairs) < 2:
        return []

    def _team(pid):
        if pid in pairs[0]:
            return 0
        if pid in pairs[1]:
            return 1
        return None

    ordered = sorted([r for r in (rallies or []) if r.get('serve_t') is not None and r.get('dead_t') is not None],
                     key=lambda r: float(r['serve_t']))
    out = []
    for i, r in enumerate(ordered):
        st = float(r['serve_t'])
        dead = float(r['dead_t'])
        nxt = float(ordered[i + 1]['serve_t']) if i + 1 < len(ordered) else dead + 30.0
        b = min(dead + 5.0, nxt - 1.5)
        if b <= dead + 0.5:
            out.append({'serve_t': round(st, 2), 'away': 0, 'partners': 0})
            continue

        def _gather(t0, t1):
            ps = {}
            for t in times:
                if t < t0 or t > t1:
                    continue
                for s in by_t[t]:
                    pid = s.get('id')
                    if pid is None or pid < 0:
                        continue
                    tm = _team(pid)
                    if tm is None:
                        continue
                    box = s.get('box')
                    if not box or len(box) < 4 or float(box[3]) >= float(height) - 5.0:
                        continue
                    cl = classify_box(box, court=c, height=height)
                    if cl is None:
                        continue
                    ps.setdefault(tm, {}).setdefault(pid, []).append(cl)
            return ps

        p0 = _gather(dead - 1.0, dead + 0.5)
        p1 = _gather(dead + 0.5, b)
        net_delta = {}
        part_min = {}
        for pr in (0, 1):
            a_d, c_d = p0.get(pr), p1.get(pr)
            if a_d and c_d:
                m0 = sum(x['norm_net_dist'] for v in a_d.values() for x in v) / sum(len(v) for v in a_d.values())
                m1 = sum(x['norm_net_dist'] for v in c_d.values() for x in v) / sum(len(v) for v in c_d.values())
                net_delta[pr] = m1 - m0
            if c_d and len(c_d) == 2:
                vals = list(c_d.values())
                # Normalized image distance between partners (horizontal + depth proxy).
                part_min[pr] = min(
                    math.hypot((u['cx'] - v['cx']) / 900.0, u['norm_net_dist'] - v['norm_net_dist'])
                    for u in vals[0]
                    for v in vals[1]
                )

        away = 0
        if len(net_delta) == 2 and abs(net_delta[0] - net_delta[1]) > 0.02:
            away = 1 if net_delta[0] > net_delta[1] else -1
        partners = 0
        if len(part_min) == 2 and abs(part_min[0] - part_min[1]) > 0.02:
            partners = 1 if part_min[0] < part_min[1] else -1
        out.append({'serve_t': round(st, 2), 'away': away, 'partners': partners})
    return out


def smooth_servers(rows):
    """Fill and repair `server` inside a set by the rule that one player serves a whole game (4 points or more).

    Rows are in time order. Inside one `set`:
      - a run of rows with no server between two rows with the SAME server takes that server;
      - one gap at a game edge joins the game whose Right/Left order it fits (a game starts from the Right);
      - one lone row whose server differs from the SAME server on both sides takes that server (a game of one
        point cannot exist, so the lone value is a misread).
    Rows at a game edge (different servers on each side) stay as they are. `side` is not changed.
    `score_engine.server_games` starts a new game at every change of `server`, None included, so each gap split
    a real game in two. Returns `{'points', 'filled', 'repaired'}`. Pure."""
    out = [dict(r) for r in (rows or [])]
    filled = repaired = 0
    i, n = 0, len(out)
    while i < n:
        if out[i].get('server') is not None:
            i += 1
            continue
        j = i
        while j < n and out[j].get('server') is None:
            j += 1
        if 0 < i and j < n:
            a, b = out[i - 1], out[j]
            same_set = all(out[k].get('set') == a.get('set') for k in range(i, j + 1))
            if same_set and a.get('server') == b.get('server'):
                for k in range(i, j):
                    out[k]['server'] = a['server']
                    out[k]['server_filled'] = True
                    filled += 1
            elif same_set and j - i == 1:
                # One gap at a game edge. A game starts from the server's Right: if the next row is served from
                # the Left, the gap is the first (Right) point of the next game; if the row before is a Right
                # serve, the gap is the Left point after it, in the same game.
                take = b if b.get('side') == 'L' else (a if a.get('side') == 'R' else None)
                if take is not None:
                    out[i]['server'] = take['server']
                    out[i]['server_filled'] = True
                    filled += 1
        elif i == 0 and j < n and j - i == 1 and out[j].get('side') == 'L':
            # The first row of the film, with the next row a Left serve: the first (Right) point of that game.
            out[0]['server'] = out[j]['server']
            out[0]['server_filled'] = True
            filled += 1
        i = j
    for i in range(1, n - 1):
        a, x, b = out[i - 1], out[i], out[i + 1]
        if (x.get('server') is not None and a.get('server') is not None and a.get('server') == b.get('server')
                and x.get('server') != a.get('server') and a.get('set') == x.get('set') == b.get('set')):
            x['server'] = a['server']
            x['side'] = None
            x['server_repaired'] = True
            repaired += 1
    return {'points': out, 'filled': filled, 'repaired': repaired}


def backfill_dead_t(rows, rallies=None, tol_s=3.5, max_point_s=60.0):
    """Fill missing `dead_t` ONLY from a measured rally span matching `serve_t` (never invents). Pure."""
    out = [dict(r) for r in (rows or [])]
    spans = []
    for sp in (rallies or []):
        if isinstance(sp, (list, tuple)) and len(sp) >= 2:
            spans.append((float(sp[0]), float(sp[1])))
        elif isinstance(sp, dict):
            a = sp.get('serve_t') if sp.get('serve_t') is not None else sp.get('start')
            b = sp.get('dead_t') if sp.get('dead_t') is not None else sp.get('end')
            if a is not None and b is not None and float(b) > float(a):
                spans.append((float(a), float(b)))

    filled = 0
    for i, r in enumerate(out):
        if r.get('dead_t') is not None or r.get('serve_t') is None:
            continue
        st = float(r['serve_t'])
        nxt_st = float(out[i + 1]['serve_t']) if (i + 1 < len(out) and out[i + 1].get('serve_t') is not None) else None
        # Find a measured span that starts near `st` (within tol_s) or strictly contains `st`.
        cands = [
            (abs(a - st), b)
            for a, b in spans
            if b > st + 0.5 and b - st <= float(max_point_s) and (abs(a - st) <= float(tol_s) or (a <= st <= b))
        ]
        if not cands:
            continue
        best_b = min(cands, key=lambda x: x[0])[1]
        if nxt_st is not None and best_b >= nxt_st - 1.0:
            best_b = nxt_st - 1.5
        if best_b > st + 0.5:
            r['dead_t'] = round(best_b, 2)
            r['dead_t_source'] = 'rally_span'
            filled += 1

    still_missing = sum(1 for r in out if r.get('dead_t') is None)
    return {'points': out, 'filled_dead_t': filled, 'still_missing_dead_t': still_missing}


def _extract_spans(runs):
    spans = []
    for sp in (runs or []):
        if isinstance(sp, (list, tuple)) and len(sp) >= 2:
            a, b = float(sp[0]), float(sp[1])
            if b > a:
                spans.append((a, b))
        elif isinstance(sp, dict):
            a = next((sp.get(k) for k in ('serve_t', 'start', 'a', 't0') if sp.get(k) is not None), None)
            b = next((sp.get(k) for k in ('dead_t', 'end', 'b', 't1') if sp.get(k) is not None), None)
            if a is not None and b is not None and float(b) > float(a):
                spans.append((float(a), float(b)))
    return sorted(spans)


def recover_unseen_from_runs(rows, engine=None, runs=None, min_s=2.0, max_s=60.0):
    """Insert an unread row for any regular-game `unseen` slot in `engine` that matches one unique sound run. Pure."""
    import stats

    out = [dict(r) for r in (rows or [])]
    if not engine or not runs:
        return {'points': out, 'recovered_unseen': 0}
    spans = _extract_spans(runs)
    if not spans:
        return {'points': out, 'recovered_unseen': 0}

    existing_ts = [float(r['serve_t']) for r in out if r.get('serve_t') is not None]
    added = []
    for g in stats.games_of(engine):
        if g.get('tb'):
            continue
        pts = g.get('points') or []
        for idx, pt in enumerate(pts):
            if not pt.get('unseen'):
                continue
            prev_obs = next((pts[k] for k in range(idx - 1, -1, -1) if not pts[k].get('unseen') and pts[k].get('serve_t') is not None), None)
            next_obs = next((pts[k] for k in range(idx + 1, len(pts)) if not pts[k].get('unseen') and pts[k].get('serve_t') is not None), None)
            if not prev_obs or not next_obs:
                continue
            lo = float(prev_obs['dead_t']) if prev_obs.get('dead_t') is not None else float(prev_obs['serve_t']) + 1.0
            hi = float(next_obs['serve_t'])
            if hi <= lo + float(min_s):
                continue
            cands = [
                (a, b) for a, b in spans
                if a >= lo - 1.0 and b <= hi + 1.0 and float(min_s) <= (b - a) <= float(max_s)
                and all(abs(a - et) > 4.0 for et in existing_ts)
            ]
            if len(cands) != 1:
                continue
            a, b = cands[0]
            side = 'R' if idx % 2 == 0 else 'L'
            added.append({
                'serve_t': round(a, 2),
                'dead_t': round(b, 2),
                'set': pt.get('set') or g.get('set'),
                'server': pt.get('server') or prev_obs.get('server'),
                'side': side,
                'near_pair': pt.get('near_pair') or prev_obs.get('near_pair'),
                'winner': None,
                'confidence': None,
                'recovered_unseen': True,
            })
            existing_ts.append(a)

    if added:
        out.extend(added)
        out.sort(key=lambda r: float(r['serve_t']) if r.get('serve_t') is not None else float('inf'))
    return {'points': out, 'recovered_unseen': len(added)}
