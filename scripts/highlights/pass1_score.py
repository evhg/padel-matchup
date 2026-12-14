"""Zero-API Pass 1 deterministic score builder, END_SWAP near_pair propagation, and total-reel budget accounting.

Closes two critical gaps between raw 4K match footage and an accurate running-score reel under $2.00 total:
  1. `fill_near_pair(rows, engine=None, ident=None)`: solves Step G3's `no_near_pair` gap (24/28 skipped
     escalation points on match6 set 1) without inventing values. Uses (a) `ident.json` time-bin sightings,
     (b) same-game siblings, and (c) the padel `END_SWAP` law (pairs switch ends after odd games 1, 3, 5, ...,
     and every 6 points inside a tie-break), requiring >= 75% anchor consensus in a set before propagating.
  2. `build_pass1_reader_points(...)`: pure-Python zero-API Pass 1 signal fusion combining rally spans,
     `serve_filter.py` serve formations/sides, `flight.py`/`ball_clean.py` ball physics (`bounce`, `hitter`,
     `crossed`), post-point movement (`away`, `partners`), fence audio (`voice`), `ident.json` near pair, and
     changeover-break set splitting -> ready-to-solve `reader-points.json` for `score_engine.py`.
  3. `compute_total_budget(...)`: tracks total Modal reel cost (Modal CPU/GPU compute + any un-snapped
     `serve_reader.py` clips + selective 4K `claude-opus-5-5` escalation) strictly inside the `$2.00` cap.

Pure Python, standard library only.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import honest

NET_Y = 10.0
PAIR_LETTERS = ('A', 'B')
DEFAULT_WEIGHTS = {
    'bounce': 1.05,
    'crossed': 0.90,
    'hitter': 0.55,
    'away': 0.70,
    'partners': 0.85,
    'voice': 0.65,
}
MAX_DETECTOR_CONF = 0.88      # Never claim >= honest.SURE (0.95) from Pass 1 heuristics alone.
DEFAULT_COMPUTE_USD = 0.25    # Typical Modal CPU+GPU compute across Pass 1 + Pass 2 + Pass 3 render.
DEFAULT_SERVE_READER_USD = 0.04


def pair_index(val):
    """Normalize pair representation (`0`/`1`/`'A'`/`'B'`) to `0` or `1`, else `None`. Pure."""
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val in (0, 1) else None
    s = str(val).strip().upper()
    if s in ('0', 'A'):
        return 0
    if s in ('1', 'B'):
        return 1
    return None


def pair_letter(val):
    """Normalize pair representation to `'A'` or `'B'`, else `None`. Pure."""
    idx = pair_index(val)
    return PAIR_LETTERS[idx] if idx is not None else None


def end_swap_parity(game_idx, tb_point_idx=None):
    """Return `0` if near pair matches start of set (`p0`), or `1` if swapped (`1 - p0`), by padel rules.

    Regular games (`game_idx = 0, 1, ..., 11`): pairs swap ends after odd completed games (1, 3, 5, 7, 9, 11),
    so parity is `((game_idx + 1) // 2) % 2`.
    Tie-break (`tb_point_idx = 0, 1, ...`, played after game 12): starts on game 12's end (`(12 + 1) // 2 = 6 -> 0`)
    and swaps every 6 points (`(6 + tb_point_idx // 6) % 2`). Pure."""
    if tb_point_idx is not None:
        base = (game_idx + 1) // 2
        return (base + (int(tb_point_idx) // 6)) % 2
    return ((int(game_idx) + 1) // 2) % 2


def _nearest(rows, t, tol=4.0):
    best = None
    for r in rows or []:
        if r.get('serve_t') is None:
            continue
        d = abs(float(r['serve_t']) - float(t))
        if d <= float(tol) and (best is None or d < best[0]):
            best = (d, r)
    return best[1] if best else None


def _assign_game_slots(rows, engine=None, tol=4.0):
    """Map each row index to `(set_no, game_idx, tb_point_idx)` using `engine` if available, else server changes."""
    slots = {}
    if engine and isinstance(engine.get('points'), list):
        eng_pts = [p for p in engine['points'] if not p.get('unseen') and p.get('serve_t') is not None]
        # Track tie-break point index per set inside engine['points'] (including unseen points so 6-pt swaps stay aligned!).
        tb_counts = {}
        eng_slot_by_t = {}
        for p in engine['points']:
            s_no = int(p.get('set') or 1)
            bef = p.get('before') or {}
            gm = bef.get('games') or [0, 0]
            g_idx = int(gm[0]) + int(gm[1])
            is_tb = (p.get('rule') == 'tb') or (list(gm) == [6, 6])
            tb_i = None
            if is_tb:
                tb_i = tb_counts.get(s_no, 0)
                tb_counts[s_no] = tb_i + 1
            if not p.get('unseen') and p.get('serve_t') is not None:
                eng_slot_by_t[float(p['serve_t'])] = (s_no, g_idx, tb_i)

        for idx, r in enumerate(rows):
            if r.get('serve_t') is None:
                continue
            m = _nearest(eng_pts, r['serve_t'], tol=tol)
            if m is not None:
                slots[idx] = eng_slot_by_t[float(m['serve_t'])]
        if slots:
            return slots

    # Fallback without engine: split games whenever `server` changes within each set.
    g_by_set = {}
    last_srv = {}
    for idx, r in enumerate(rows):
        s_no = int(r.get('set') or 1)
        srv = r.get('server')
        if s_no not in g_by_set:
            g_by_set[s_no] = 0
            last_srv[s_no] = srv
        elif srv is not None and last_srv[s_no] is not None and srv != last_srv[s_no]:
            g_by_set[s_no] += 1
            last_srv[s_no] = srv
        slots[idx] = (s_no, g_by_set[s_no], None)
    return slots


def fill_near_pair(rows, engine=None, ident=None, tol=4.0, min_consensus=0.75):
    """Fill missing `near_pair` values on `reader-points.json` rows without inventing values.

    Priority:
      1. Existing `near_pair` on the row (normalized to `'A'`/`'B'`).
      2. `ident.json` bin lookup (`ident['near_pair'][int(serve_t // ident['bin'])]`).
      3. Padel `END_SWAP` parity propagation across each set from anchored rows (requires >= `min_consensus`
         agreement among all anchored rows in that set; never invents if a set has zero anchors or conflicting anchors).
    Returns `{'points': out_rows, 'filled_ident': int, 'filled_parity': int, 'still_missing': int, 'set_anchors': dict}`. Pure."""
    out = [dict(r) for r in (rows or [])]
    filled_ident = 0
    filled_parity = 0

    # Step 1: Normalize existing values, or pull from ident.json bins if present.
    ident_bins = (ident or {}).get('near_pair') if isinstance(ident, dict) else None
    ident_bin_s = float((ident or {}).get('bin') or 0.0) if isinstance(ident, dict) else 0.0

    for r in out:
        np_val = pair_letter(r.get('near_pair'))
        if np_val is not None:
            r['near_pair'] = np_val
            continue
        if ident_bins and ident_bin_s > 0 and r.get('serve_t') is not None:
            bi = min(max(0, int(float(r['serve_t']) // ident_bin_s)), len(ident_bins) - 1)
            cand = pair_letter(ident_bins[bi])
            if cand is not None:
                r['near_pair'] = cand
                r['near_pair_source'] = 'ident'
                filled_ident += 1

    # Step 2: Anchor each set's starting end `p0` via END_SWAP parity and propagate to missing rows.
    slots = _assign_game_slots(out, engine=engine, tol=tol)
    votes_by_set = {}
    for idx, r in enumerate(out):
        np_idx = pair_index(r.get('near_pair'))
        if np_idx is None or idx not in slots:
            continue
        s_no, g_idx, tb_i = slots[idx]
        p0_vote = np_idx ^ end_swap_parity(g_idx, tb_i)
        votes_by_set.setdefault(s_no, []).append(p0_vote)

    set_p0 = {}
    set_anchors = {}
    for s_no, vs in votes_by_set.items():
        n_v = len(vs)
        c0 = sum(1 for v in vs if v == 0)
        c1 = n_v - c0
        best_p0 = 0 if c0 >= c1 else 1
        agree = max(c0, c1) / n_v
        set_anchors[s_no] = {'anchors': n_v, 'consensus': round(agree, 3), 'p0': PAIR_LETTERS[best_p0] if agree >= min_consensus else None}
        if agree >= float(min_consensus):
            set_p0[s_no] = best_p0

    for idx, r in enumerate(out):
        if pair_letter(r.get('near_pair')) is not None:
            continue
        if idx not in slots:
            continue
        s_no, g_idx, tb_i = slots[idx]
        if s_no not in set_p0:
            continue
        inferred = set_p0[s_no] ^ end_swap_parity(g_idx, tb_i)
        r['near_pair'] = PAIR_LETTERS[inferred]
        r['near_pair_source'] = 'end_swap'
        filled_parity += 1

    still_missing = sum(1 for r in out if pair_letter(r.get('near_pair')) is None)
    return {
        'points': out,
        'filled_ident': filled_ident,
        'filled_parity': filled_parity,
        'still_missing': still_missing,
        'set_anchors': set_anchors,
    }


def ball_votes_pure(flights, dead_t, near_pair):
    """Pure-Python equivalent of `winner.ball(flights, dead, near_pair)` (no NumPy required). Pure."""
    out = {'bounce': 0, 'hitter': 0, 'crossed': 0}
    np_idx = pair_index(near_pair)
    if np_idx is None or dead_t is None:
        return out

    def _pair_of(y):
        return np_idx if float(y) < NET_Y else (1 - np_idx)

    def _vote(p):
        return 1 if p == 0 else -1

    dt = float(dead_t)
    bs = [f for f in (flights or []) if f.get('bounce') and dt - 1.5 <= float(f['t1']) <= dt + 0.4]
    if bs:
        out['bounce'] = -_vote(_pair_of(bs[-1]['bounce'][1]))

    hs = [f for f in (flights or []) if f.get('hitter') and dt - 2.5 <= float(f['t0']) <= dt + 0.1]
    if hs:
        h = hs[-1]
        hh_near = float(h['hitter']['at'][1]) < NET_Y
        mine = _vote(np_idx if hh_near else (1 - np_idx))
        out['hitter'] = -mine
        end = h.get('bounce') or (h.get('catcher') or {}).get('at')
        if end is not None:
            end_near = float(end[1]) < NET_Y
            out['crossed'] = -mine if end_near == hh_near else mine
    return out


def fuse_winner_votes(votes, weights=None, max_conf=MAX_DETECTOR_CONF):
    """Convert deterministic signal votes (`+1` pair A, `-1` pair B, `0` none) into `(winner_letter, confidence)`.

    Confidence is strictly capped at `max_conf` (0.88 < `honest.SURE` 0.95) so Pass 1 never bypasses
    `score_engine.py` or 4K escalation on an unforced point. Returns `(None, 0.5)` on tie/no evidence. Pure."""
    w = weights or DEFAULT_WEIGHTS
    z = sum(float(w.get(k, 0.0)) * float((votes or {}).get(k, 0)) for k in w)
    if abs(z) < 1e-9:
        return None, 0.5
    p_a = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, z))))
    winner = 'A' if p_a > 0.5 else 'B'
    conf = min(float(max_conf), max(p_a, 1.0 - p_a))
    return winner, round(conf, 3)


def assign_sets_by_breaks(rows, scores, min_break_s=90.0):
    """Assign 1-based `set` numbers onto rows that lack `set`, using the longest inter-point gaps (`>= min_break_s`).

    For a 1-set match (`"6-7"`), sets every point to `set = 1`.
    For an `S`-set match (`S >= 2`), picks the `S - 1` largest gaps >= `min_break_s` as set boundaries when available;
    otherwise leaves `set` untouched so `score_engine.py` uses game-count splitting. Pure."""
    sets = honest.sets_of(scores)
    n_sets = len(sets)
    out = [dict(r) for r in (rows or [])]
    if not out or n_sets == 0:
        return out, 0
    if all(isinstance(r.get('set'), int) for r in out):
        return out, len(out)
    if n_sets == 1:
        for r in out:
            r['set'] = 1
        return out, len(out)

    ordered_idx = sorted(range(len(out)), key=lambda i: float(out[i]['serve_t']))
    gaps = []
    for k in range(len(ordered_idx) - 1):
        a = out[ordered_idx[k]]
        b = out[ordered_idx[k + 1]]
        end_a = float(a.get('dead_t') if a.get('dead_t') is not None else a['serve_t'])
        gap = float(b['serve_t']) - end_a
        if gap >= float(min_break_s):
            gaps.append((gap, k + 1))

    if len(gaps) < n_sets - 1:
        return out, sum(1 for r in out if isinstance(r.get('set'), int))

    # Pick the S-1 largest gaps and sort their split indices chronologically.
    split_pos = sorted(pos for _, pos in sorted(gaps, key=lambda x: -x[0])[:n_sets - 1])
    cur_set = 1
    sp_i = 0
    for rank, idx in enumerate(ordered_idx):
        while sp_i < len(split_pos) and rank >= split_pos[sp_i]:
            cur_set += 1
            sp_i += 1
        out[idx]['set'] = cur_set
    return out, len(out)


def build_pass1_reader_points(
    rallies,
    serve_cands=None,
    flights=None,
    after_moves=None,
    ident=None,
    scores=None,
    weights=None,
    tol=4.0,
):
    """Build a zero-API `reader-points.json` payload from deterministic Pass 1 signals. Pure."""
    # Pre-index optional serve candidates and post-point movement signals by timestamp.
    sc_list = [{'serve_t': float(c['t']), **c} for c in (serve_cands or []) if c.get('t') is not None]
    am_list = [{'serve_t': float(a['serve_t']), **a} for a in (after_moves or []) if a.get('serve_t') is not None]

    rows = []
    for raw in sorted((rallies or []), key=lambda r: float(r['serve_t'])):
        if raw.get('serve_t') is None:
            continue
        st = round(float(raw['serve_t']), 2)
        dt = round(float(raw['dead_t']), 2) if raw.get('dead_t') is not None else None
        sc = _nearest(sc_list, st, tol=tol)
        am = _nearest(am_list, st, tol=tol)

        near = pair_letter(raw.get('near_pair'))
        if near is None and isinstance(ident, dict) and ident.get('near_pair') and float(ident.get('bin') or 0) > 0:
            bins = ident['near_pair']
            bi = min(max(0, int(st // float(ident['bin']))), len(bins) - 1)
            near = pair_letter(bins[bi])

        side = raw.get('side') or (sc.get('side') if sc else None)
        server = raw.get('server')
        if server is None and sc and sc.get('end') in ('near', 'far') and near is not None:
            srv_pair = near if sc['end'] == 'near' else ('B' if near == 'A' else 'A')
            server = srv_pair

        # Fuse zero-API winner signals: ball physics + post-point movement + audio voice.
        votes = {}
        fl_key = f'p{st:.2f}'
        if flights and dt is not None and near is not None:
            fl = flights.get(fl_key)
            if fl is None:
                # Try nearest key within 1.0 s.
                for k, v in flights.items():
                    if k.startswith('p'):
                        try:
                            if abs(float(k[1:]) - st) <= 1.0:
                                fl = v
                                break
                        except ValueError:
                            pass
            if fl:
                votes.update(ball_votes_pure(fl, dt, near))
        if am:
            for k in ('away', 'partners', 'voice'):
                if am.get(k) in (-1, 0, 1):
                    votes[k] = am[k]

        winner = pair_letter(raw.get('winner'))
        conf = raw.get('confidence')
        from_votes = False
        if winner is None:
            winner, conf = fuse_winner_votes(votes, weights=weights)
            from_votes = True
        elif conf is None:
            conf = 0.70

        row = {
            'serve_t': st,
            'dead_t': dt,
            'kind': raw.get('kind', 'point'),
            'server': server,
            'side': side if side in ('R', 'L') else None,
            'near_pair': near,
            'winner': winner,
            'confidence': round(float(conf), 3) if conf is not None else 0.5,
        }
        if from_votes and votes:
            row['source'] = 'pass1_votes'
        pose_end = raw.get('near_pose_end') if raw.get('near_pose_end') in ('near', 'far') else ((sc or {}).get('near_pose_end') if (sc or {}).get('near_pose_end') in ('near', 'far') else None)
        if pose_end:
            row['near_pose_end'] = pose_end
        if isinstance(raw.get('set'), int):
            row['set'] = raw['set']
        if votes:
            row['votes'] = votes
        rows.append(row)

    sets_assigned = 0
    if scores:
        rows, sets_assigned = assign_sets_by_breaks(rows, scores)

    filled = fill_near_pair(rows, ident=ident)
    out_rows = filled['points']

    # Backfill `server` from serve_cands end + newly propagated `near_pair` where server was still None.
    for r in out_rows:
        if r.get('server') is None and r.get('near_pair') in ('A', 'B'):
            sc = _nearest(sc_list, r['serve_t'], tol=tol)
            if sc and sc.get('end') in ('near', 'far'):
                r['server'] = r['near_pair'] if sc['end'] == 'near' else ('B' if r['near_pair'] == 'A' else 'A')

    return {
        'chunk': 'pass1',
        'points': out_rows,
        'stats': {
            'total': len(out_rows),
            'with_near_pair': sum(1 for r in out_rows if r.get('near_pair') in ('A', 'B')),
            'with_side': sum(1 for r in out_rows if r.get('side') in ('R', 'L')),
            'with_winner': sum(1 for r in out_rows if r.get('winner') in ('A', 'B')),
            'filled_ident': filled['filled_ident'],
            'filled_parity': filled['filled_parity'],
            'sets_assigned': sets_assigned,
        },
    }


def compute_total_budget(
    escalation_plan=None,
    serve_reader_clips=0,
    serve_cost_per_clip=DEFAULT_SERVE_READER_USD,
    modal_compute_usd=DEFAULT_COMPUTE_USD,
    budget_usd=2.00,
):
    """Account for EVERY dollar of a full running-score reel on Modal against the `$2.00` total cap. Pure."""
    b_total = round(float(budget_usd), 4)
    compute = round(max(0.0, float(modal_compute_usd)), 4)
    serves = round(max(0, int(serve_reader_clips)) * float(serve_cost_per_clip), 4)
    esc_est = round(float((escalation_plan or {}).get('estimated_cost_usd') or 0.0), 4)
    esc_cap = round(max(0.0, b_total - compute - serves), 4)
    projected = round(compute + serves + esc_est, 4)
    return {
        'total_budget_usd': b_total,
        'modal_compute_usd': compute,
        'serve_reader_clips': int(serve_reader_clips),
        'serve_reader_est_usd': serves,
        'escalation_budget_usd': esc_cap,
        'escalation_est_usd': esc_est,
        'projected_total_usd': projected,
        'headroom_usd': round(b_total - projected, 4),
        'under_budget': projected <= b_total + 1e-9,
    }


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def _write_json_atomic(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=2)
        fh.write('\n')
    os.replace(tmp, path)


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Pass 1 deterministic score utilities.')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p_fill = sub.add_parser('fill-near-pair', help='Propagate near_pair via ident + END_SWAP parity on a match folder.')
    p_fill.add_argument('work_dir')
    p_fill.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)

    if args.cmd == 'fill-near-pair':
        rp_path = os.path.join(args.work_dir, 'reader-points.json')
        raw = _read_json(rp_path, {})
        rows = raw['points'] if isinstance(raw, dict) and 'points' in raw else (raw if isinstance(raw, list) else [])
        engine = _read_json(os.path.join(args.work_dir, 'score-engine.json'))
        ident = _read_json(os.path.join(args.work_dir, 'ident.json'))
        res = fill_near_pair(rows, engine=engine, ident=ident)
        if args.write:
            _write_json_atomic(rp_path, {'points': res['points']})
        print(json.dumps({k: res[k] for k in ('filled_ident', 'filled_parity', 'still_missing', 'set_anchors')}, indent=2))
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(_main())
