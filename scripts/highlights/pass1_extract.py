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


def _resolve_server_from_agg(form, agg, pairs):
    """Resolve individual server track id from `form['end']` and classified sightings `agg`. Pure."""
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
    return server_id


def extract_serve_candidates(rallies, ident, court=None, match=None, height=1080.0, pre_window_s=4.0):
    """Score serve formations and resolve exact individual server + R/L side from `ident.json` sightings.

    Sound-based `serve_t` often lands 1.5–3.5 s after a quiet far serve (on the return), when players have
    already moved off the serve stance. Searching each keyframe across `[st - pre_window_s, st + 0.5]` and
    picking the peak pre-serve `formation_score` recovers the true server before players rush the net. Pure.
    """
    c = _court_cfg(court)
    mid_x = (c['POST_L'] + c['POST_R']) * 0.5
    by_t, times = _index_sightings(ident)
    pairs = (ident or {}).get('pairs') or []

    out = []
    for raw in sorted((rallies or []), key=lambda r: float(r['serve_t'])):
        if raw.get('serve_t') is None:
            continue
        st = float(raw['serve_t'])
        win_ts = [t for t in times if st - float(pre_window_s) <= t <= st + 0.5]

        # Build per-frame classified sightings AND a tight merged [st - 1.5, st + 0.5] fallback for 1-frame flicker.
        candidates = []
        per_id_tight = {}
        anon_tight = []
        for t in win_ts:
            frame_items = []
            for s in by_t[t]:
                cl = classify_box(s.get('box'), court=c, height=height)
                if cl is None:
                    continue
                pid = s.get('id')
                entry = dict(cl, id=pid)
                frame_items.append(entry)
                if t >= st - 1.5:
                    if pid is not None and pid >= 0:
                        per_id_tight.setdefault(pid, []).append(entry)
                    else:
                        anon_tight.append(entry)
            if frame_items:
                f_score = serve_filter.serve_formation_score(frame_items, mid_x=mid_x)
                # Prefer highest formation_score, then more players seen, then closest to st - 1.0 s.
                candidates.append((f_score['formation_score'], f_score['players_seen'], -abs(t - (st - 1.0)), f_score, frame_items))

        tight_agg = [items[-1] for items in per_id_tight.values()]
        if not tight_agg and anon_tight:
            tight_agg = anon_tight[:4]
        if tight_agg:
            t_score = serve_filter.serve_formation_score(tight_agg, mid_x=mid_x)
            candidates.append((t_score['formation_score'], t_score['players_seen'], -0.5, t_score, tight_agg))

        if candidates:
            _, _, _, form, agg = max(candidates, key=lambda x: (x[0], x[1], x[2]))
        else:
            form = serve_filter.serve_formation_score([], mid_x=mid_x)
            agg = []

        # Glare-proof near-half-only serve/receive classifier (Steps AH21-AH22): never relies on far-court boxes.
        # Evaluates pre-serve frames [st - 3.5, st - 0.2] (avoiding post-return net rushes at st..st+0.5) and requires
        # both near players visible so a single flickered box never biases near vs far (fixed AH22's 68-near / 12-far skew).
        pose_ts = [t for t in win_ts if st - 3.5 <= t <= st - 0.2] or [t for t in win_ts if st - 3.5 <= t <= st + 0.2]
        near_v = 0
        far_v = 0
        for t in pose_ts:
            near_by_id = {}
            near_anon = []
            for s in by_t[t]:
                cl = classify_box(s.get('box'), court=c, height=height)
                if cl is None or cl['zone'] != 'near':
                    continue
                pid = s.get('id')
                if pid is not None and pid >= 0:
                    near_by_id[pid] = cl
                else:
                    near_anon.append(cl)
            near_items = list(near_by_id.values()) + near_anon
            if not near_items:
                continue
            n_net = sum(1 for x in near_items if x['depth'] == 'net')
            n_mid = sum(1 for x in near_items if x['depth'] == 'mid')
            n_back = sum(1 for x in near_items if x['depth'] == 'back')
            # Near serve: partner at net is always central/visible + server at back (require both visible).
            # Far serve (near receive): one near receiver often stands at the side glass (cropped), so 0 at net +
            # >=1 at back (or 2 at mid) is a clean glare-proof far-serve signal (fixes AH23's 51-near / 15-far skew).
            if len(near_items) >= 2 and n_net == 1 and n_back >= 1:
                near_v += 1
            elif n_net == 0 and (n_back >= 1 or n_mid >= 2):
                far_v += 1
        if near_v > 0 and (far_v == 0 or near_v >= 2 * far_v):
            near_pose_end = 'near'
        elif far_v > 0 and (near_v == 0 or far_v >= 2 * near_v):
            near_pose_end = 'far'
        else:
            near_pose_end = None

        server_id = _resolve_server_from_agg(form, agg, pairs)
        cand = {
            't': round(st, 2),
            'score': form['formation_score'],
            'formation_score': form['formation_score'],
            'end': form['end'],
            'near_pose_end': near_pose_end,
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


EDGE_PARITY_BONUS_S = 15.0   # seconds of rest a split gets when it fits the Right/Left order of the next game


def _rest_s(prev, nxt):
    """Seconds of rest between two rows: the next serve minus the dead ball before it (serve to serve without one)."""
    end = prev.get('dead_t') if prev.get('dead_t') is not None else prev.get('serve_t')
    return float(nxt['serve_t']) - float(end)


def smooth_servers(rows, parity_bonus_s=EDGE_PARITY_BONUS_S):
    """Fill and repair `server` inside a set by the rule that one player serves a whole game (4 points or more).

    Rows are in time order. Inside one `set`:
      1. A lone row whose server differs from both rows next to it (or from its one neighbour at a set edge) is a
         misread: a game of one point cannot exist. Its server and side are cleared.
      2. A run of rows with no server between two rows with the SAME server takes that server.
      3. A run at the start of a set takes the next server; a run at the end of a set takes the server before it.
      4. A run between two DIFFERENT servers holds one game edge. The edge goes at the longest rest (next serve
         minus the dead ball before it): players rest longer between games than between points. A split gets
         `parity_bonus_s` more when it fits the next game's Right/Left order (a game starts from the Right).
    `score_engine.server_games` starts a new game at every change of `server`, None included, so each gap split
    a real game in two. Returns `{'points', 'filled', 'repaired'}`. Pure."""
    out = [dict(r) for r in (rows or [])]
    n = len(out)
    filled = repaired = 0

    def same_set(i, j):
        return out[i].get('set') == out[j].get('set')

    lone = []
    for i, x in enumerate(out):
        if x.get('server') is None:
            continue
        nb = [k for k in (i - 1, i + 1) if 0 <= k < n and same_set(i, k)]
        if nb and all(out[k].get('server') is not None and out[k]['server'] != x['server'] for k in nb):
            lone.append(i)
    for i in lone:
        out[i]['server'] = None
        out[i]['side'] = None
        out[i]['server_repaired'] = True
        repaired += 1

    def fill(k, srv):
        out[k]['server'] = srv
        if not out[k].get('server_repaired'):
            out[k]['server_filled'] = True

    i = 0
    while i < n:
        if out[i].get('server') is not None:
            i += 1
            continue
        j = i
        while j < n and out[j].get('server') is None and same_set(i, j):
            j += 1
        has_a = i > 0 and same_set(i - 1, i) and out[i - 1].get('server') is not None
        has_b = j < n and same_set(i, j) and out[j].get('server') is not None
        k_run = j - i
        if has_a and has_b and out[i - 1]['server'] == out[j]['server']:
            for k in range(i, j):
                fill(k, out[i - 1]['server'])
        elif has_a and has_b:
            # to_b = how many rows of the run open the next game; the edge sits before row j - to_b.
            best = None
            for to_b in range(k_run + 1):
                e = j - to_b
                score = _rest_s(out[e - 1], out[e])
                side_b = out[j].get('side')
                if side_b in ('R', 'L') and (to_b % 2 == 1) == (side_b == 'L'):
                    score += float(parity_bonus_s)
                if best is None or score > best[0]:
                    best = (score, to_b)
            to_b = best[1]
            for k in range(i, j - to_b):
                fill(k, out[i - 1]['server'])
            for k in range(j - to_b, j):
                fill(k, out[j]['server'])
        elif has_b:
            for k in range(i, j):
                fill(k, out[j]['server'])
        elif has_a:
            for k in range(i, j):
                fill(k, out[i - 1]['server'])
        i = max(j, i + 1)
    filled = sum(1 for r in out if r.get('server_filled'))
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


def filter_active_court_rallies(rallies, ident, court=None, height=1080.0, min_players=2, pad_s=1.5):
    """Drop false sound rallies on an empty court or net handshake/chat using `ident.json`.

    - Uses core frames inside `[serve_t, dead_t]` when at least 2 timestamps fall inside the span (falling back to
      `[serve_t - pad_s, dead_t + pad_s]` for sparse fixtures), preventing edge walk-offs from rescuing an empty court.
    - Glare-safe active check: keeps any rally with `>= min_players` on-court players in at least 25% of evaluated
      frames — even when only the near pair is visible (outdoor far-glass glare often hides far players in `ident.json`).
    - Tail net-huddle check: across the last 60% of `[serve_t, dead_t]`, when `>= 3` active frames occur, NO tail active
      frame has a player at `depth == 'back'`, and `>= 50%` of tail active frames show BOTH a `near` player and a `far`
      player at `depth == 'net'` (tolerating a player classed `mid` beside the net, proven in Step AH17 to drop
      post-match net chat with 0 false drops across 138 real rallies), drops the rally.
    When `ident` has fewer than 10 total sightings (e.g. sparse unit fixtures), returns all rallies untouched. Pure.
    """
    rlist = list(rallies or [])
    if not rlist or not ident or len((ident or {}).get('sightings') or []) < 10:
        return {'rallies': rlist, 'dropped_empty': 0, 'dropped_net_huddle': 0}

    c = _court_cfg(court)
    by_t, times = _index_sightings(ident)
    if not times:
        return {'rallies': rlist, 'dropped_empty': 0, 'dropped_net_huddle': 0}

    classified_by_t = {}
    for t in times:
        items = []
        for s in by_t[t]:
            cl = classify_box(s.get('box'), court=c, height=height)
            if cl is None:
                continue
            items.append((s.get('id'), cl))
        classified_by_t[t] = items

    import bisect
    kept = []
    dropped_empty = 0
    dropped_net_huddle = 0
    for r in rlist:
        st = r.get('serve_t') if isinstance(r, dict) else None
        if st is None:
            kept.append(r)
            continue
        st_f = float(st)
        dt = r.get('dead_t')
        dt_f = float(dt) if dt is not None and float(dt) > st_f else st_f + 4.0
        tail_start = st_f + 0.40 * (dt_f - st_f)

        core_lo = bisect.bisect_left(times, st_f)
        core_hi = bisect.bisect_right(times, dt_f)
        if core_hi - core_lo >= 2:
            lo_i, hi_i = core_lo, core_hi
        else:
            lo_i = bisect.bisect_left(times, st_f - float(pad_s))
            hi_i = bisect.bisect_right(times, dt_f + float(pad_s))

        n_frames = hi_i - lo_i
        seen_ids = set()
        max_anon = 0
        active_frames = 0
        tail_active_frames = 0
        tail_has_back = False
        tail_both_net_frames = 0
        for idx in range(lo_i, hi_i):
            t_cur = times[idx]
            items = classified_by_t[t_cur]
            frame_ids = set()
            anon_f = 0
            has_near_net = False
            has_far_net = False
            has_back = False
            for pid, cl in items:
                if cl['depth'] == 'back':
                    has_back = True
                elif cl['depth'] == 'net':
                    if cl['zone'] == 'near':
                        has_near_net = True
                    elif cl['zone'] == 'far':
                        has_far_net = True
                if pid is not None and pid >= 0:
                    seen_ids.add(pid)
                    frame_ids.add(pid)
                else:
                    anon_f += 1
            if anon_f > max_anon:
                max_anon = anon_f
            n_frame = len(frame_ids) + anon_f
            if n_frame >= int(min_players):
                active_frames += 1
                if t_cur >= tail_start:
                    tail_active_frames += 1
                    if has_back:
                        tail_has_back = True
                    elif has_near_net and has_far_net:
                        tail_both_net_frames += 1

        n_seen = max(len(seen_ids), max_anon)
        if n_seen < int(min_players):
            dropped_empty += 1
            continue
        if n_frames >= 3 and active_frames < max(1, math.ceil(0.25 * n_frames)):
            dropped_empty += 1
            continue
        if tail_active_frames >= 3 and not tail_has_back and (tail_both_net_frames / tail_active_frames) >= 0.50:
            dropped_net_huddle += 1
            continue
        kept.append(r)

    # Safety: never wipe out everything if ident times didn't overlap the rallies at all.
    if not kept and rlist:
        return {'rallies': rlist, 'dropped_empty': 0, 'dropped_net_huddle': 0}
    return {'rallies': kept, 'dropped_empty': dropped_empty, 'dropped_net_huddle': dropped_net_huddle}



def _parse_set_units(score):
    """Parse a typed score string like `'6-3 4-5'` or `'6-7 6-2'` into `[(games_in_set, is_tb_13th, is_super_tb), ...]`. Pure."""
    import re
    out = []
    for m in re.finditer(r'(\d+)\s*[-:]\s*(\d+)', str(score or '')):
        a, b = int(m.group(1)), int(m.group(2))
        if a == 0 and b == 0:
            continue
        is_super = max(a, b) >= 10
        if is_super:
            out.append((1, False, True))
        elif sorted([a, b]) == [6, 7]:
            out.append((13, True, False))
        else:
            out.append((a + b, False, False))
    return out


def _resolve_pair_labels(ident=None, match=None):
    """Return `([A0, A1], [B0, B1])` display labels for the two pairs from `ident['pairs']` and `match`. Pure."""
    pairs = (ident or {}).get('pairs') or []
    if len(pairs) >= 2 and len(pairs[0]) == 2 and len(pairs[1]) == 2:
        p0 = [_player_label(pid, match=match) for pid in pairs[0]]
        p1 = [_player_label(pid, match=match) for pid in pairs[1]]
        return p0, p1
    if isinstance(match, dict) and isinstance(match.get('names'), dict) and isinstance(match.get('team'), dict):
        t0 = [match['names'][k] for k, v in match['team'].items() if v == 0 and k in match['names']]
        t1 = [match['names'][k] for k, v in match['team'].items() if v == 1 and k in match['names']]
        if len(t0) == 2 and len(t1) == 2:
            return t0, t1
    return None, None


def _match_player_hint(hint, pair_a, pair_b, ident=None, match=None):
    """Resolve an optional `first_server` hint (track id, `'P1'`, or name) to one of `pair_a + pair_b`, else `None`. Pure."""
    if hint is None:
        return None
    all_p = list(pair_a) + list(pair_b)
    if hint in all_p:
        return hint
    lbl = _player_label(hint, match=match)
    if lbl in all_p:
        return lbl
    s = str(hint).strip().lower()
    for p in all_p:
        if p.lower() == s or p.split()[0].lower() == s:
            return p
    if s.startswith('p') and s[1:].isdigit():
        lbl2 = _player_label(int(s[1:]), match=match)
        if lbl2 in all_p:
            return lbl2
    return None


def _valid_cycles(pair_a, pair_b, first_hint=None):
    """All 8 valid alternating-pair 4-player padel serve rotations `[s0, s1, s2, s3]`, filtered by `first_hint`. Pure."""
    a0, a1 = pair_a
    b0, b1 = pair_b
    cycs = [
        [a0, b0, a1, b1], [a0, b1, a1, b0],
        [a1, b0, a0, b1], [a1, b1, a0, b0],
        [b0, a0, b1, a1], [b0, a1, b1, a0],
        [b1, a0, b0, a1], [b1, a1, b0, a0],
    ]
    if first_hint is not None:
        filt = [c for c in cycs if c[0] == first_hint]
        if filt:
            return filt
    return cycs


def _near_pair_int(v):
    """Normalize `near_pair` from int `0`/`1` or letter `'A'`/`'B'` to `0`/`1`, or `None`. Pure."""
    if isinstance(v, bool):
        return None
    if v in (0, 1):
        return int(v)
    if isinstance(v, str):
        s = v.strip().upper()
        if s == 'A':
            return 0
        if s == 'B':
            return 1
    return None


def _majority_near_pair(pts, lo, hi):
    c0 = c1 = 0
    for k in range(max(0, lo), min(len(pts), hi)):
        npv = _near_pair_int(pts[k].get('near_pair'))
        if npv == 0:
            c0 += 1
        elif npv == 1:
            c1 += 1
    if c0 == 0 and c1 == 0:
        return None
    return 0 if c0 >= c1 else 1


def _norm_read_winner(v):
    if isinstance(v, bool):
        return None
    if v in (0, 1):
        return int(v)
    if isinstance(v, str):
        s = v.strip().upper()
        if s in ('A', '0'):
            return 0
        if s in ('B', '1'):
            return 1
    return None


def _is_verified_read(p):
    """True when a point carries a non-vote 4K reader decision (not $0 pass-1 votes). Pure."""
    if not isinstance(p, dict):
        return False
    if p.get('vote_only') or p.get('source') == 'pass1_votes':
        return False
    w = _norm_read_winner(p.get('winner'))
    c = p.get('confidence')
    return w in (0, 1) and c is not None and float(c) >= 0.65


def _game_excess_cost(pts_slice, miss_cost=2.5, side_pen=1.5):
    """Symmetric excess log-likelihood cost (>=0.0) of treating `pts_slice` as one legal padel game.

    Computes `min(cost_if_A_wins, cost_if_B_wins) - sum(-log(max(q, 1-q)))` over `(adv, golden, star)` with 0 or 1
    unseen points. 100% symmetric between Team A and Team B (never peeks at the set score or biases game winners):
    returns `0.0` for a clean legal game with matching decider and `0` unseen points, and increases when a shifted
    same-end boundary forces an `unseen` point or reader contradiction. Pure.
    """
    n = len(pts_slice)
    if n < 3:
        return 12.0
    pr = []
    base = 0.0
    sides = []
    for p in pts_slice:
        sides.append(p.get('side') if p.get('side') in ('R', 'L') else None)
        if _is_verified_read(p):
            w = _norm_read_winner(p.get('winner'))
            c = min(0.95, max(0.55, float(p['confidence'])))
            q = c if w == 0 else (1.0 - c)
            pr.append(q)
            base -= math.log(c)
        else:
            pr.append(0.5)

    def _over(a, b, mode):
        return max(a, b) >= 4 and (abs(a - b) >= 2 or mode == 'golden' or (mode == 'star' and a + b == 11))

    def _st(a, b, mode):
        if mode == 'adv' and a >= 3 and b >= 3:
            d = a - b
            return (3 + max(d, 0), 3 + max(-d, 0))
        return (a, b)

    def _side_c(miss):
        bad = 0
        for idx, sd in enumerate(sides):
            pos = idx if (miss is None or idx < miss) else (idx + 1)
            if sd in ('R', 'L') and sd != 'RL'[pos % 2]:
                bad += 1
        return bad * side_pen

    def _cheapest_min(prs, mode):
        states = {(0, 0): 0.0}
        best_w = None
        last_i = len(prs) - 1
        for idx, q in enumerate(prs):
            new = {}
            c0 = -math.log(q) if q != 0.5 else 0.0
            c1 = -math.log(1.0 - q) if q != 0.5 else 0.0
            for (a, b), cost in states.items():
                for x, dc in ((0, c0), (1, c1)):
                    na, nb = a + (x == 0), b + (x == 1)
                    cc = cost + dc
                    if _over(na, nb, mode):
                        if idx == last_i:
                            if best_w is None or cc < best_w:
                                best_w = cc
                        continue
                    k = _st(na, nb, mode)
                    prev_v = new.get(k)
                    if prev_v is None or cc < prev_v:
                        new[k] = cc
            states = new
            if not states:
                break
        return best_w

    odd_pen = {'adv': 0.0, 'golden': 0.7, 'star': 0.7}
    best_total = None
    # Try 0 unseen points first; only scan 1 unseen point if needed or cheaper.
    cands = [(pr, None, _side_c(None))]
    for k in range(n + 1):
        cands.append((pr[:k] + [0.5] + pr[k:], k, miss_cost + _side_c(k)))
    for prs, _, price in cands:
        if best_total is not None and price + base >= best_total - 1e-6:
            continue
        for mode in ('adv', 'golden', 'star'):
            p_m = price + odd_pen[mode]
            if best_total is not None and p_m + base >= best_total - 1e-6:
                continue
            cm = _cheapest_min(prs, mode)
            if cm is not None:
                tot = p_m + cm
                if best_total is None or tot < best_total:
                    best_total = tot
    if best_total is None:
        return 12.0
    return max(0.0, best_total - base)


def decode_set_games(
    rows,
    score,
    ident=None,
    match=None,
    first_server=None,
    serve_cands=None,
    use_reads=False,
    read_weight=1.0,
):
    """Partition each set's points into the exact game count of `score` using padel's 4-player serve rotation
    and odd-game `END_SWAP` changeover rules via exact Dynamic Programming (zero API calls).

    Enforces:
      - Exact number of games per set required by the typed score (e.g. `6-3 4-5` -> 9 + 9 = 18 games).
      - Strict alternating-pair 4-player serve rotation `cyc = [A1, B1, A2, B2]` mod 4.
      - Odd-game end-change alignment (`near_pair` flips after games 1, 3, 5, 7, 9, 11; stays same after 2, 4, 6, 8, 10).
      - Observed `server`, `end` vs `near_pair`, `R/L` parity, inter-game rest duration `_rest_s` (penalizing implausibly
        short `< 15 s` same-end borders), and optional symmetric read-aware game-validity likelihood (`use_reads=True`).

    Returns `{'points', 'decoded_sets', 'cycles', 'games_decoded', 'ok'}`. Pure.
    """
    out = [dict(r) for r in (rows or [])]
    units = _parse_set_units(score)
    pair_a, pair_b = _resolve_pair_labels(ident=ident, match=match)
    if not out or not units or not pair_a or not pair_b:
        return {'points': out, 'decoded_sets': 0, 'cycles': [], 'games_decoded': 0, 'ok': False}

    # Map serve_cands by serve_t so we can also read `end` ('near'|'far') and `formation_score`.
    cand_by_t = {}
    for c in (serve_cands or []):
        if isinstance(c, dict) and c.get('t') is not None:
            cand_by_t[round(float(c['t']), 2)] = c

    # Group indices by set number (1..len(units)).
    set_groups = {}
    for idx, r in enumerate(out):
        s_num = r.get('set')
        if isinstance(s_num, int) and 1 <= s_num <= len(units):
            set_groups.setdefault(s_num, []).append(idx)
    if not set_groups and len(units) == 1:
        set_groups[1] = list(range(len(out)))
        for idx in set_groups[1]:
            out[idx]['set'] = 1

    set_a = set(pair_a)
    first_hint_s1 = _match_player_hint(
        first_server if first_server is not None else ((match or {}).get('first_server') if isinstance(match, dict) else None),
        pair_a, pair_b, ident=ident, match=match,
    )
    anchors = (match or {}).get('anchors') if isinstance(match, dict) else None

    decoded_sets = 0
    games_decoded = 0
    cycles = []
    all_ok = True

    for si, (n_games, has_tb13, is_super) in enumerate(units, start=1):
        idxs = set_groups.get(si) or []
        if not idxs:
            all_ok = False
            cycles.append(None)
            continue
        pts = [out[i] for i in idxs]
        N = len(pts)

        # Super tie-break or single unit: no regular game boundaries to decode.
        if is_super or n_games <= 1:
            decoded_sets += 1
            games_decoded += 1
            cycles.append(None)
            continue

        # Regular games have >= 4 true points; allow 3 observed rallies (with a missing-point penalty below)
        # so a 4-0 love game that missed one quiet hit in audio stays locked to real odd-game END_SWAP boundaries.
        min_reg = 3 if N >= 3 * n_games else max(1, N // (2 * n_games))
        min_tb = 7 if (has_tb13 and N >= 3 * (n_games - 1) + 7) else min_reg
        if N < (n_games - (1 if has_tb13 else 0)) * min_reg + (min_tb if has_tb13 else 0):
            all_ok = False
            cycles.append(None)
            continue

        # Precompute per-point signals and prefix sums of internal near_pair flips.
        np_arr = [_near_pair_int(p.get('near_pair')) for p in pts]
        flip_pref = [0] * (N + 1)
        last_np = None
        for k in range(N):
            fl = 1 if (np_arr[k] is not None and last_np is not None and np_arr[k] != last_np) else 0
            flip_pref[k + 1] = flip_pref[k] + fl
            if np_arr[k] is not None:
                last_np = np_arr[k]

        rest_at = [0.0] * N
        big_gap_pref = [0] * (N + 1)
        for k in range(1, N):
            rest_at[k] = _rest_s(pts[k - 1], pts[k])
            big_gap_pref[k + 1] = big_gap_pref[k] + (1 if rest_at[k] >= 90.0 else 0)
        if N > 0:
            big_gap_pref[1] = 0

        np_before = [_majority_near_pair(pts, k - 3, k) if k > 0 else None for k in range(N)]
        np_after = [_majority_near_pair(pts, k, k + 3) for k in range(N)]

        obs_srv = []
        obs_team = []
        obs_end = []
        obs_pose_end = []
        obs_side = []
        obs_wt = []
        for p in pts:
            sv = p.get('raw_server') if p.get('raw_server') is not None else (None if p.get('server_filled') else p.get('server'))
            c_info = cand_by_t.get(round(float(p['serve_t']), 2)) if p.get('serve_t') is not None else None
            if sv is None and c_info and c_info.get('server'):
                sv = c_info['server']
            obs_srv.append(sv)
            obs_team.append((0 if sv in set_a else 1) if sv in (set_a | set(pair_b)) else None)
            obs_end.append((c_info or {}).get('end'))
            pe_val = p.get('near_pose_end') if p.get('near_pose_end') in ('near', 'far') else ((c_info or {}).get('near_pose_end') if (c_info or {}).get('near_pose_end') in ('near', 'far') else None)
            obs_pose_end.append(pe_val)
            obs_side.append(p.get('side') if p.get('side') in ('R', 'L') else ((c_info or {}).get('side')))
            fsc = float((c_info or {}).get('formation_score') or 0.75)
            obs_wt.append(max(0.4, min(1.0, fsc)))

        hint_si = first_hint_s1 if si == 1 else None
        if hint_si is None and isinstance(anchors, dict):
            h_raw = anchors.get(f'set{si}_server') or anchors.get(f'set{si}_first_server')
            hint_si = _match_player_hint(h_raw, pair_a, pair_b, ident=ident, match=match)
        cand_cycles = _valid_cycles(pair_a, pair_b, first_hint=hint_si)

        best_total = None
        best_choice = None
        max_len_reg = max(24, N - (n_games - 1) * min_reg)
        NEG = -1e18

        has_np = any(v in (0, 1) for v in np_arr)
        # When glare-proof near_pose_end observations cover >= 1/3 of the set (Step AH21), serving-team alternation
        # drives game boundaries directly and social skipped changeovers are allowed via soft local END_SWAP (no rigid
        # global exp_np wall). Synthetic near_pair-only sets without near_pose_end keep global exp_np locking.
        has_pose_signal = sum(1 for e in obs_pose_end if e in ('near', 'far')) >= max(4, N // 3)
        start_nps = (None,) if has_pose_signal else ((0, 1) if has_np else (None,))

        # Optional symmetric read-aware game-validity cache (never depends on cycle or team polarity).
        # Pass side_pen=0.0 because decode_set_games already scores obs_side below (avoids double-counting noisy glare sides).
        use_read_ll = bool(use_reads) and float(read_weight) > 0.0 and sum(1 for p in pts if _is_verified_read(p)) >= max(4, N // 4)
        read_excess_cache = {}
        if use_read_ll:
            for a_i in range(N):
                for b_i in range(a_i + min_reg, min(N, a_i + max_len_reg) + 1):
                    read_excess_cache[(a_i, b_i)] = _game_excess_cost(pts[a_i:b_i], side_pen=0.0)

        for cyc in cand_cycles:
            for start_np in start_nps:
                # dp[g][i] = best score partitioning pts[0..i) into g games (1..n_games).
                dp = [[NEG] * (N + 1) for _ in range(n_games + 1)]
                prv = [[-1] * (N + 1) for _ in range(n_games + 1)]
                dp[0][0] = 0.0

                for g in range(n_games):
                    is_tb_unit = has_tb13 and (g == n_games - 1)
                    exp_srv = cyc[g % 4]
                    exp_team = 0 if exp_srv in set_a else 1
                    exp_np = (start_np ^ (((g + 1) // 2) % 2)) if (start_np is not None and not is_tb_unit) else None
                    min_l = min_tb if is_tb_unit else min_reg
                    max_l = max(30, N) if is_tb_unit else max_len_reg

                    # Precompute per-point match score for this game's expected server and court end.
                    pt_sc = [0.0] * N
                    for k in range(N):
                        sc_k = 0.0
                        if not is_tb_unit:
                            if exp_np is not None and np_arr[k] in (0, 1):
                                # Global odd-game END_SWAP schedule when near_pose_end is absent.
                                sc_k += 3.0 if np_arr[k] == exp_np else -6.0
                            if obs_pose_end[k] in ('near', 'far') and np_arr[k] in (0, 1):
                                # Glare-proof serving-team alternation from near-half stance alone (Steps AH21-AH26).
                                want_end = 'near' if np_arr[k] == exp_team else 'far'
                                sc_k += 2.2 if obs_pose_end[k] == want_end else -2.8
                            elif obs_end[k] in ('near', 'far') and np_arr[k] in (0, 1):
                                want_end = 'near' if np_arr[k] == exp_team else 'far'
                                sc_k += 1.5 if obs_end[k] == want_end else -1.2
                            if obs_srv[k] == exp_srv:
                                sc_k += (1.2 if has_pose_signal else 2.5) * obs_wt[k]
                            elif obs_team[k] == exp_team:
                                sc_k += 0.4 * obs_wt[k]
                            elif obs_team[k] is not None:
                                sc_k -= (0.8 if has_pose_signal else 1.8) * obs_wt[k]
                        pt_sc[k] = sc_k
                    pt_pref = [0.0] * (N + 1)
                    for k in range(N):
                        pt_pref[k + 1] = pt_pref[k] + pt_sc[k]

                    # Earliest and latest feasible end index `i` for game g (0-indexed -> dp[g+1][i]).
                    rem_after = n_games - 1 - g
                    min_after = (rem_after - (1 if (has_tb13 and not is_tb_unit) else 0)) * min_reg + (min_tb if (has_tb13 and not is_tb_unit) else 0)
                    lo_prev = g * min_reg
                    hi_i = N - min_after

                    for prev_i in range(lo_prev, hi_i - min_l + 1):
                        base_dp = dp[g][prev_i]
                        if base_dp <= NEG * 0.5:
                            continue
                        # Boundary score entering game g at prev_i.
                        bnd = 0.0
                        if g > 0:
                            r_gap = rest_at[prev_i]
                            bnd += min(r_gap / 12.0, 3.0)
                            if r_gap >= 90.0:
                                # Drinks break / long changeover (>= 90 s) is always a strong game border (Step AH26).
                                bnd += 2.0
                            if g % 2 == 0 and r_gap < 15.0:
                                # Same-end game changes take >= 15-18 s (Step AH19b); penalize intra-game pauses (5-14 s).
                                bnd -= 2.5 * (15.0 - r_gap) / 15.0
                                if r_gap < 10.0:
                                    bnd -= 1.5
                            # Use exact adjacent near_pair at the border when both are known (prevents prev_i+1 from
                            # stealing a changeover's +5.0 swap bonus via a 3-point majority window, Step AH26).
                            if np_arr[prev_i - 1] in (0, 1) and np_arr[prev_i] in (0, 1):
                                b_np, a_np = np_arr[prev_i - 1], np_arr[prev_i]
                            else:
                                b_np, a_np = np_before[prev_i], np_after[prev_i]
                            if b_np is not None and a_np is not None:
                                if g % 2 == 1:
                                    # After odd game (1, 3, 5, 7, ...): prefer end swap, allow skipped social swap when pose flips.
                                    bnd += 5.0 if b_np != a_np else (-1.5 if has_pose_signal else -2.5)
                                else:
                                    # After even game (2, 4, 6, 8, ...): prefer same end, but tolerate a real end swap (+1.0)
                                    # when pose flips indicate an earlier skipped social swap shifted parity (Step AH24 Set 1).
                                    bnd += 2.5 if b_np == a_np else (1.0 if has_pose_signal else -6.0)

                        i_lo = max(prev_i + min_l, lo_prev + min_l)
                        i_hi = min(prev_i + max_l, hi_i)
                        if g == n_games - 1:
                            if prev_i + min_l <= N <= prev_i + max_l:
                                iter_i = (N,)
                            else:
                                continue
                        else:
                            iter_i = range(i_lo, i_hi + 1)

                        for i in iter_i:
                            seg = pt_pref[i] - pt_pref[prev_i]
                            # Penalize internal near_pair flips and >= 90 s drinks breaks inside a single regular game:
                            # players never change ends or take a 90+ s drinks break mid-game (strictly dominates L=3 -6.5).
                            if not is_tb_unit and i > prev_i + 1:
                                int_flips = flip_pref[i] - flip_pref[prev_i + 1]
                                seg -= (14.0 if has_pose_signal else 3.5) * int_flips
                                int_breaks = big_gap_pref[i] - big_gap_pref[prev_i + 1]
                                seg -= 14.0 * int_breaks
                            # Serve-side parity: regular game starts on Right ('R'), alternating R/L/R/L.
                            if not is_tb_unit:
                                par_sc = 0.0
                                for k in range(prev_i, i):
                                    sd = obs_side[k]
                                    if sd in ('R', 'L'):
                                        par_sc += 0.7 if sd == 'RL'[(k - prev_i) % 2] else -0.4
                                seg += par_sc
                            # Mild regular game-length prior centered around ~6.5 points; penalize L < 4 enough to block
                            # same-end server noise (Test #14) while allowing real 3-seen-point games locked by an END_SWAP
                            # + pose flip (Step AH23 Set 2 G5), and gently discourage mega-merges (> 14 pts).
                            if not is_tb_unit:
                                L = i - prev_i
                                seg -= 0.04 * abs(L - 6.5)
                                if L < 4:
                                    seg -= 6.5 * (4 - L)
                                elif L > 14:
                                    seg -= 0.12 * ((L - 14) ** 2)
                                if use_read_ll:
                                    seg -= float(read_weight) * read_excess_cache.get((prev_i, i), 0.0)
                            cand_val = base_dp + bnd + seg
                            if cand_val > dp[g + 1][i]:
                                dp[g + 1][i] = cand_val
                                prv[g + 1][i] = prev_i

                if dp[n_games][N] > NEG * 0.5 and (best_total is None or dp[n_games][N] > best_total):
                    # Backtrack game boundaries.
                    bounds = []
                    cur_i = N
                    for g in range(n_games, 0, -1):
                        p_i = prv[g][cur_i]
                        bounds.append((p_i, cur_i))
                        cur_i = p_i
                    bounds.reverse()
                    best_total = dp[n_games][N]
                    best_choice = (cyc, bounds)

        if best_choice is None:
            all_ok = False
            cycles.append(None)
            continue

        cyc, bounds = best_choice
        cycles.append(list(cyc))
        decoded_sets += 1
        games_decoded += len(bounds)
        for g, (a_i, b_i) in enumerate(bounds):
            exp_srv = cyc[g % 4]
            for local_k in range(a_i, b_i):
                row_ref = out[idxs[local_k]]
                if 'raw_server' not in row_ref:
                    row_ref['raw_server'] = row_ref.get('server')
                row_ref['server'] = exp_srv
                row_ref['dp_game'] = g + 1

    return {
        'points': out,
        'decoded_sets': decoded_sets,
        'cycles': cycles,
        'games_decoded': games_decoded,
        'ok': all_ok and decoded_sets == len(units),
    }


def refine_boundaries_with_reads(rows, score, ident=None, match=None, first_server=None, serve_cands=None, read_weight=1.0):
    """Re-solve game boundaries after 4K point reads exist using symmetric padel game-validity likelihood. Pure."""
    return decode_set_games(
        rows,
        score=score,
        ident=ident,
        match=match,
        first_server=first_server,
        serve_cands=serve_cands,
        use_reads=True,
        read_weight=read_weight,
    )


def ensure_scorable_boundaries(rows, score, ident=None, match=None, first_server=None, serve_cands=None, read_weight=1.0):
    """Guarantee every set's game runs have `>= 3` observed points and match `score`'s game count after `no_play` drops.

    Prevents Step AH24's failure mode where dropping a `no_play` row from a 3-point game leaves a 2-point game that
    `score_engine.py` cannot count (`2 + 1 unseen < 4`). When all games are already scorable, returns rows untouched;
    otherwise automatically re-solves boundaries via `refine_boundaries_with_reads`. Pure.
    """
    rlist = [dict(r) for r in (rows or [])]
    units = _parse_set_units(score)
    if not rlist or not units:
        return {'points': rlist, 'repaired': False, 'reason': 'no_score_or_rows'}

    needs_repair = False
    for si, (n_games, _, is_super) in enumerate(units, start=1):
        if is_super or n_games <= 1:
            continue
        s_rows = [r for r in rlist if r.get('set') == si]
        if not s_rows and len(units) == 1:
            s_rows = rlist
        runs = []
        for r in s_rows:
            srv = r.get('server')
            if not runs or runs[-1][0] != srv:
                runs.append([srv, 0])
            runs[-1][1] += 1
        if len(runs) != n_games or any(cnt < 3 for _, cnt in runs):
            needs_repair = True
            break

    if not needs_repair:
        return {'points': rlist, 'repaired': False, 'reason': 'already_scorable'}

    ref = refine_boundaries_with_reads(
        rlist,
        score=score,
        ident=ident,
        match=match,
        first_server=first_server,
        serve_cands=serve_cands,
        read_weight=read_weight,
    )
    if ref.get('ok'):
        return {'points': ref['points'], 'repaired': True, 'reason': 'refined_after_drop', 'cycles': ref.get('cycles')}
    return {'points': rlist, 'repaired': False, 'reason': 'refine_failed'}


def _median(vals):
    if not vals:
        return 0.0
    s = sorted(vals)
    m = len(s) // 2
    return float(s[m]) if len(s) % 2 == 1 else 0.5 * (float(s[m - 1]) + float(s[m]))


def _far_pair_cleanliness(ident, t0, t1, mid_y, pair0, pair1):
    """Return `(clean_share, frames_checked)` of 1-second far-end sightings showing one clean pair in `[t0, t1]`. Pure."""
    if not ident or not pair0 or not pair1:
        return None, 0
    by_sec = {}
    for s in (ident.get('sightings') or []):
        t = s.get('t')
        if t is None:
            continue
        tf = float(t)
        if tf < t0 or tf > t1:
            continue
        box = s.get('box')
        pid = s.get('id')
        if not box or len(box) < 4 or pid is None:
            continue
        if float(box[3]) < mid_y:
            by_sec.setdefault(int(round(tf)), set()).add(pid)
    checked = 0
    clean = 0
    for ids in by_sec.values():
        if len(ids) < 2:
            continue
        checked += 1
        if ids <= pair0 or ids <= pair1:
            clean += 1
    if checked < 10:
        return None, checked
    return clean / checked, checked


def detect_match_start(rallies, ident=None, score=None, max_warmup_s=1500.0):
    """Detect match start (`start_t`, end of warm-up) automatically with ZERO human hints. Pure.

    Uses universal padel warm-up vs match-play cadence (measured on Step AH8c):
      - Warm-up has rapid back-and-forth hitting (median inter-rally gap <= 8.5 s) or continuous >= 45 s
        rallies within the opening stretch, and unstable pair formation before players take their ends.
      - Match play settles into >= 10.0 s median inter-rally gaps (players walk back, retrieve balls, set serve)
        with clean far-pair formation (>= 70% over the next 2 minutes when ident sightings are available).
      - Safety guards: never clips a film whose opening rallies already have match-play cadence, and never
        drops rallies below the typed score's minimum point floor.

    Returns `{'start_t': float, 'dropped_warmup': int, 'reason': str}`.
    """
    pts = sorted(
        [r for r in (rallies or []) if isinstance(r, dict) and r.get('serve_t') is not None],
        key=lambda r: float(r['serve_t']),
    )
    n = len(pts)
    if n < 12:
        return {'start_t': 0.0, 'dropped_warmup': 0, 'reason': 'too_few_rallies'}

    def _raw_end(p):
        st = float(p['serve_t'])
        return max(st, float(p.get('dead_t') or st), float(p.get('end') or st))

    durs = [max(0.0, _raw_end(p) - float(p['serve_t'])) for p in pts]
    gaps = [max(0.0, float(pts[i + 1]['serve_t']) - _raw_end(pts[i])) for i in range(n - 1)]

    # Early check: require a genuine short-gap warm-up cadence somewhere in the opening stretch (median gap <= 8.0 s).
    open_k = min(8, n - 1)
    open_med_gap = _median(gaps[:open_k])
    if open_med_gap > 8.5:
        return {'start_t': 0.0, 'dropped_warmup': 0, 'reason': 'no_warmup_signature'}

    # Score-aware minimum remaining rallies floor so we never over-trim a match.
    min_keep = max(10, int(0.60 * n))
    if score:
        units = _parse_set_units(score)
        need_games = sum(g for g, _, _ in units)
        if need_games > 0:
            min_keep = max(min_keep, int(3.4 * need_games))

    # Precompute median foot y2 and pair sets for optional ident far-pair stability check.
    pair0 = pair1 = None
    mid_y = None
    if isinstance(ident, dict) and isinstance(ident.get('pairs'), list) and len(ident['pairs']) >= 2:
        pair0 = set(ident['pairs'][0])
        pair1 = set(ident['pairs'][1])
        ys = [float(s['box'][3]) for s in (ident.get('sightings') or []) if s.get('box') and len(s['box']) >= 4]
        if len(ys) >= 20:
            mid_y = _median(ys)

    max_i = min(n - min_keep, n - 10)
    for i in range(1, max(1, max_i + 1)):
        t_i = float(pts[i]['serve_t'])
        if t_i > float(max_warmup_s):
            break
        # Must actually be exiting a tight warm-up cadence (pre_med <= 8.0 s) into a >= 1.4x slower match cadence.
        pre_gaps = gaps[: max(1, i - 1)] if i > 1 else gaps[:1]
        pre_med = _median(pre_gaps)
        if pre_med > 8.0:
            continue

        # Forward match-play cadence: don't trigger on trailing warm-up rallies sitting right before the break to Game 1.
        if gaps[i] < 9.0:
            continue
        if gaps[i] >= 25.0 and gaps[i - 1] <= 9.0:
            continue
        if any(gaps[k] >= 40.0 for k in range(i, min(n - 1, i + 3))):
            continue
        fwd6 = gaps[i: min(n - 1, i + 6)]
        fwd12 = gaps[i: min(n - 1, i + 12)]
        if len(fwd6) < 4:
            continue
        fwd6_med = _median(fwd6)
        fwd12_med = _median(fwd12)
        min_match_gap = max(10.0, 1.4 * pre_med)
        if fwd6_med < 10.0 or fwd12_med < min_match_gap:
            continue
        if any(durs[k] >= 45.0 for k in range(i, min(n, i + 5))):
            continue

        # Optional ident far-pair stability check shifted +30 s so Game 1 walk-in doesn't delay the true start by 1 point.
        if mid_y is not None and pair0 and pair1:
            clean_share, _ = _far_pair_cleanliness(ident, t_i + 30.0, t_i + 120.0, mid_y, pair0, pair1)
            if clean_share is not None and clean_share < 0.70:
                continue

        return {
            'start_t': round(t_i, 2),
            'dropped_warmup': i,
            'reason': 'warmup_transition',
        }

    return {'start_t': 0.0, 'dropped_warmup': 0, 'reason': 'no_transition_found'}


def filter_isolated_break_rallies(rallies, min_gap_s=90.0):
    """Drop single stray hit-around rallies stranded >= `min_gap_s` from BOTH neighbors inside a set break. Pure.

    In padel, points within a game are ~10-40 s apart; a single rally sitting >90 s after the previous point
    AND >90 s before the next point (such as a 12 s break hit-around at 2876 s during a 5.5 min set break)
    is never a match point and otherwise pollutes the first game of the following set.
    """
    pts = sorted(
        [r for r in (rallies or []) if isinstance(r, dict) and r.get('serve_t') is not None],
        key=lambda r: float(r['serve_t']),
    )
    n = len(pts)
    if n < 10:
        return {'rallies': pts, 'dropped_isolated': 0}

    kept = []
    dropped = 0
    for i, r in enumerate(pts):
        if 0 < i < n - 1:
            prev_end = float(pts[i - 1].get('dead_t') or pts[i - 1]['serve_t'])
            cur_start = float(r['serve_t'])
            cur_end = float(r.get('dead_t') or cur_start)
            next_start = float(pts[i + 1]['serve_t'])
            if (cur_start - prev_end) >= float(min_gap_s) and (next_start - cur_end) >= float(min_gap_s):
                dropped += 1
                continue
        kept.append(r)
    return {'rallies': kept, 'dropped_isolated': dropped}


def trim_dead_t_from_hits(serve_t, dead_t, hit_times, max_gap=2.8, resume_hits=3, resume_gap=2.2, pad_s=0.8):
    """Trim late `dead_t` back onto the true last rally hit using audio hit/knock timestamps ($0). Pure.

    Fixes `sensitive3`'s `endPause=4.5` tail drift where post-point ball-pickup taps extend `dead_t` 4-15 s
    after the winning shot. Keeps real mid-rally high lobs (gap <= 3.6 s followed by `>= resume_hits` rapid hits).
    Returns `{'last_hit_t': float | None, 'dead_t': float, 'trimmed_s': float}`.
    """
    st = float(serve_t)
    dt = float(dead_t)
    inside = sorted(
        float(t) for t in (hit_times or [])
        if (st - 0.5) <= float(t) <= (dt + 0.5)
    )
    if len(inside) < 2:
        return {'last_hit_t': None, 'dead_t': round(dt, 2), 'trimmed_s': 0.0}

    last_good = inside[0]
    i = 1
    while i < len(inside):
        gap = inside[i] - inside[i - 1]
        if gap <= float(max_gap):
            last_good = inside[i]
            i += 1
            continue
        run = 1
        for j in range(i + 1, len(inside)):
            if inside[j] - inside[j - 1] <= float(resume_gap):
                run += 1
            else:
                break
        if gap <= 3.6 and run >= int(resume_hits):
            last_good = inside[i]
            i += 1
            continue
        break

    cand_dead = min(dt, round(last_good + float(pad_s), 2))
    if cand_dead <= st + 0.5:
        return {'last_hit_t': round(last_good, 2), 'dead_t': round(dt, 2), 'trimmed_s': 0.0}
    trimmed = round(max(0.0, dt - cand_dead), 2)
    return {'last_hit_t': round(last_good, 2), 'dead_t': cand_dead, 'trimmed_s': trimmed}


def trim_rallies_dead_t(rallies, all_hits, max_gap=2.8, resume_hits=3, resume_gap=2.2, pad_s=0.8, min_trim_s=2.0):
    """Apply `trim_dead_t_from_hits` across a list of rally/reader rows using one sorted audio hits list. Pure."""
    hits_sorted = sorted(float(h['t'] if isinstance(h, dict) else h) for h in (all_hits or []))
    out = []
    trimmed_count = 0
    for r in (rallies or []):
        row = dict(r)
        st = row.get('serve_t')
        dt = row.get('dead_t')
        if st is not None and dt is not None and float(dt) > float(st) + 1.0 and hits_sorted:
            res = trim_dead_t_from_hits(st, dt, hits_sorted, max_gap=max_gap, resume_hits=resume_hits, resume_gap=resume_gap, pad_s=pad_s)
            if res['last_hit_t'] is not None:
                row['last_hit_t'] = res['last_hit_t']
            if res['trimmed_s'] >= float(min_trim_s):
                row['raw_dead_t'] = round(float(dt), 2)
                row['dead_t'] = res['dead_t']
                row['dead_t_trimmed_s'] = res['trimmed_s']
                trimmed_count += 1
        out.append(row)
    return {'points': out, 'trimmed': trimmed_count}




