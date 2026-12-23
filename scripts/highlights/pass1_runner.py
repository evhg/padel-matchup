"""Zero-API Pass 1 match-folder runner (`pass1_runner.py`).

Connects `pass1_extract.py`, `serve_filter.py`, `pass1_score.py`, `score_engine.py`, and `option2c_runner.py`
into a single zero-LLM-spend entrypoint for any raw filmed match folder on `/vol` or local disk:
  1. Loads rally spans (`rallies.json`, `film-plan.json`, or `points.json`), `ident.json`, `court.json`,
     optional `flight.json`, `match.json`, and `request.json`.
  2. Extracts exact 4-player `server` (unlocking `SERVE_ROT`), `R`/`L` serve `side`, and post-point
     movement votes (`away`, `partners`) via `pass1_extract.py`.
  3. Builds `reader-points.json` via `pass1_score.build_pass1_reader_points` (with `END_SWAP` `near_pair`
     propagation and break-based set splitting) and measured `dead_t` backfill.
  4. When `match.json` and a typed final score exist (and `write_outputs=True`), runs `score_engine.py`
     to write `score-engine.json` and runs `option2c_runner.run_work_dir` to write `option2c-plan.json`
     and `escalate-queue.json`.

Pure Python, standard library only (plus subprocess call to `score_engine.py`).
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_file
import escalate_run as er
import option2c_runner as runner
import pass1_extract as pe
import pass1_score as p1


def _load_rallies(work_dir):
    """Load rally spans as `[{'serve_t': float, 'dead_t': float}, ...]` from available Pass 1 files."""
    ral = runner._read_json(os.path.join(work_dir, 'rallies.json'))
    raw_list = ral if isinstance(ral, list) else ((ral or {}).get('rallies') or (ral or {}).get('points'))
    if not raw_list:
        fp = runner._read_json(os.path.join(work_dir, 'film-plan.json'), {})
        if isinstance(fp, dict) and isinstance(fp.get('stretches'), list):
            raw_list = fp['stretches']
    if not raw_list:
        pts = runner._read_json(os.path.join(work_dir, 'points.json'), {})
        raw_list = runner._extract_list(pts, 'points', 'clips')

    out = []
    for item in raw_list or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            a, b = float(item[0]), float(item[1])
            if b > a:
                out.append({'serve_t': round(a, 2), 'dead_t': round(b, 2)})
        elif isinstance(item, dict):
            a = item.get('serve_t') if item.get('serve_t') is not None else item.get('start')
            b = item.get('dead_t') if item.get('dead_t') is not None else item.get('end')
            if a is not None:
                row = dict(item, serve_t=round(float(a), 2))
                if b is not None and float(b) > float(a):
                    row['dead_t'] = round(float(b), 2)
                out.append(row)
    out.sort(key=lambda r: float(r['serve_t']))
    return out


def run_pass1_folder(
    work_dir,
    score='',
    write_outputs=True,
    budget_usd=2.00,
    modal_compute_usd=p1.DEFAULT_COMPUTE_USD,
    hl_dir=None,
    python=None,
    start_t=None,
    rotation_dp='auto',
):
    """Run zero-API Pass 1 extraction, signal fusion, `score_engine.py`, and Option 2C planning on `work_dir`."""
    hl = hl_dir or os.path.dirname(os.path.abspath(__file__))
    py = python or sys.executable
    req = runner._read_json(os.path.join(work_dir, 'request.json'), {}) or {}
    typed = (score or '').strip() or (((req.get('matches') or [{}])[0].get('score') or '').strip())

    rallies = _load_rallies(work_dir)
    ident = runner._read_json(os.path.join(work_dir, 'ident.json'))
    court = court_file.load_court(runner._read_json(os.path.join(work_dir, 'court.json')))
    flight = runner._read_json(os.path.join(work_dir, 'flight.json'))
    match = runner._read_json(os.path.join(work_dir, 'match.json'))
    start_source = 'none'
    eff_start = float(start_t) if start_t is not None else float((match or {}).get('start_t') or 0.0)
    if eff_start > 0.0:
        start_source = 'cli' if start_t is not None else 'match_json'
    else:
        auto_st = pe.detect_match_start(rallies, ident=ident, score=typed or None)
        if auto_st['start_t'] > 0.0:
            eff_start = float(auto_st['start_t'])
            start_source = f"auto:{auto_st['reason']}"
    if eff_start > 0.0:
        rallies = [r for r in rallies if float(r['serve_t']) >= eff_start - 2.0]

    act = pe.filter_active_court_rallies(rallies, ident, court=court)
    rallies = act['rallies']

    mot_doc = runner._read_json(os.path.join(work_dir, 'motion.json'))
    mot_rows = mot_doc if isinstance(mot_doc, list) else ((mot_doc or {}).get('rows') or [])
    if mot_rows:
        import rally_motion as rm
        mot_res = rm.filter_motion_rallies(rallies, mot_rows)
        rallies = mot_res['rallies']
    else:
        mot_res = {'dropped_motion': 0}

    iso = pe.filter_isolated_break_rallies(rallies)
    rallies = iso['rallies']

    serve_cands = pe.extract_serve_candidates(rallies, ident, court=court, match=match) if (rallies and ident) else []
    after_moves = pe.extract_after_moves(rallies, ident, court=court) if (rallies and ident) else []

    # Attach exact individual server resolved from ident sightings onto rallies when rallies lack server.
    srv_by_t = {c['t']: c for c in serve_cands}
    enriched_rallies = []
    for r in rallies:
        row = dict(r)
        sc = srv_by_t.get(round(float(row['serve_t']), 2))
        if sc:
            if row.get('server') is None and sc.get('server'):
                row['server'] = sc['server']
            if row.get('side') is None and sc.get('side'):
                row['side'] = sc['side']
            if row.get('near_pose_end') is None and sc.get('near_pose_end') in ('near', 'far'):
                row['near_pose_end'] = sc['near_pose_end']
        enriched_rallies.append(row)

    built = p1.build_pass1_reader_points(
        enriched_rallies,
        serve_cands=serve_cands,
        flights=flight,
        after_moves=after_moves,
        ident=ident,
        scores=typed or None,
    )
    bf = pe.backfill_dead_t(built['points'], rallies=rallies)
    sm = pe.smooth_servers(bf['points'])
    reader_rows = sm['points']

    # Check whether smoothed servers already match the typed score's exact game count; if not (or forced),
    # run the zero-API 4-player rotation + odd-game END_SWAP dynamic program.
    dp_info = {'used': False, 'ok': False, 'games_decoded': 0, 'cycles': []}
    if typed and rotation_dp in ('auto', 'always'):
        units = pe._parse_set_units(typed)
        need_games = sum(g for g, _, _ in units)
        # Count contiguous server runs per set in smoothed reader_rows.
        have_games = 0
        prev_key = None
        for r in reader_rows:
            cur_key = (r.get('set'), r.get('server'))
            if cur_key != prev_key:
                have_games += 1
                prev_key = cur_key
        if rotation_dp == 'always' or (need_games > 0 and have_games != need_games):
            dp_res = pe.decode_set_games(
                reader_rows,
                score=typed,
                ident=ident,
                match=match,
                serve_cands=serve_cands,
            )
            if dp_res['ok']:
                reader_rows = dp_res['points']
                dp_info = {
                    'used': True,
                    'ok': True,
                    'games_decoded': dp_res['games_decoded'],
                    'cycles': dp_res['cycles'],
                }

    engine_status = 'skipped_dry'
    o2c_summary = None
    if write_outputs:
        runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'chunk': 'pass1', 'points': reader_rows})
        engine_spec, why = er.engine_cmd(work_dir, typed, hl, python=py)
        if engine_spec:
            p = subprocess.run(engine_spec[0], env=dict(os.environ, **engine_spec[1]), capture_output=True, text=True)
            engine_status = 'done' if p.returncode == 0 else 'engine_failed'
        else:
            engine_status = why or 'skipped'
        o2c_res = runner.run_work_dir(
            work_dir=work_dir,
            score=typed or None,
            budget_usd=float(budget_usd),
            already_spent_usd=float(modal_compute_usd),
            write_outputs=True,
        )
        o2c_summary = o2c_res['summary']

    return {
        'dry': not write_outputs,
        'rallies': len(rallies),
        'dropped_empty_court': act['dropped_empty'],
        'dropped_net_huddle': act.get('dropped_net_huddle', 0),
        'dropped_motion': mot_res.get('dropped_motion', 0),
        'dropped_isolated_break': iso['dropped_isolated'],
        'start_t': eff_start,
        'start_t_source': start_source,
        'reader_stats': built['stats'],
        'filled_dead_t': bf['filled_dead_t'],
        'servers_filled': sm['filled'],
        'servers_repaired': sm['repaired'],
        'rotation_dp': dp_info,
        'engine_status': engine_status,
        'option2c': o2c_summary,
    }


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Run zero-API Pass 1 extraction + score_engine + Option 2C plan.')
    ap.add_argument('work_dir')
    ap.add_argument('--score', default='')
    ap.add_argument('--start-t', type=float, default=None)
    ap.add_argument('--rotation-dp', choices=['auto', 'always', 'off'], default='auto')
    ap.add_argument('--budget', type=float, default=2.00)
    ap.add_argument('--compute', type=float, default=p1.DEFAULT_COMPUTE_USD)
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    res = run_pass1_folder(
        args.work_dir,
        score=args.score,
        write_outputs=args.write,
        budget_usd=args.budget,
        modal_compute_usd=args.compute,
        start_t=args.start_t,
        rotation_dp=args.rotation_dp,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
