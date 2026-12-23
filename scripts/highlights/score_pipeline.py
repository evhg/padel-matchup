"""End-to-end two-wave running-score pipeline orchestrator (under $2.00 total budget including Modal compute).

Connects all pure-Python running-score stages into one testable orchestrator called by `modal/option2c_job.py`:
  0. Pre-pass repair (zero API spend): runs `pass1_score.fill_near_pair` (resolving Step G3's `no_near_pair`
     skips via `ident.json` + padel `END_SWAP` parity without inventing values) and optional `pass1_extract.backfill_dead_t`.
  1. Total-budget split (`pass1_score.compute_total_budget`): reserves `modal_compute_usd` ($0.25) inside the
     `$2.00` total budget so API + Modal compute together NEVER exceed `$2.00`.
  2. Wave 1 (Game-Decider Wave): uses `escalate.plan_decider_wave` (only the game-winning last point of each weak
     regular game + up to 3 points in weak tie-breaks) -> `escalate_run.run` under hard money stop -> merges ->
     re-runs `score_engine.py`. If `honest.tiers()['games']` is already True, stops immediately with zero Wave-2 spend.
  3. Wave 2 (Selective Fallback): ONLY if any game remains weak after Wave 1 and remaining API budget >= `RESERVE_USD`,
     runs `escalate.plan_escalations` skipping points already read in Wave 1 -> merges -> re-runs `score_engine.py`.
  4. Stage 3 scorebox artifact (`score_bridge.build_scorebox_file`): atomically writes `score-sets.json` ready for
     `fastreel.py` + `scorebox.py`, along with `option2c-final.json`, `match-stats-payload.json`, and `escalation-run.json`.

Pure Python, standard library only (plus subprocess call to `score_engine.py`).
"""
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ball_clean
import court_file
import escalate
import escalate_run as er
import option2c_runner as runner
import pass1_score as p1
import score_bridge as sb
from point_end import decide


def _recount_engine(work_dir, typed_score, hl_dir, python=None):
    """Run `score_engine.py` on `work_dir/reader-points.json` with pass-1 backup/restore on failure."""
    py = python or sys.executable
    engine_spec, why = er.engine_cmd(work_dir, typed_score, hl_dir, python=py)
    if not engine_spec:
        return why
    old = os.path.join(work_dir, 'score-engine.json')
    bak = os.path.join(work_dir, 'score-engine-pass1.json')
    if os.path.isfile(old) and not os.path.isfile(bak):
        shutil.copyfile(old, bak)
    p = subprocess.run(engine_spec[0], env=dict(os.environ, **engine_spec[1]), capture_output=True, text=True)
    if p.returncode != 0:
        if os.path.isfile(bak):
            shutil.copyfile(bak, old)
        return 'engine_failed'
    return 'done'


def _load_rallies(work_dir, video=None):
    dirs = [work_dir]
    if video:
        vdir = os.path.dirname(os.path.abspath(video))
        if vdir and vdir not in dirs:
            dirs.append(vdir)
    for d in dirs:
        for fn in ('sound-runs.json', 'rallies.json', 'film-plan.json'):
            doc = runner._read_json(os.path.join(d, fn))
            if isinstance(doc, list) and doc:
                return doc
            if isinstance(doc, dict):
                for key in ('runs', 'rallies', 'stretches'):
                    if isinstance(doc.get(key), list) and doc[key]:
                        return doc[key]
    return []


def _plan_wave(engine, api_budget_left, mode='deciders', exclude_ts=None, tol=1.0, batch_size=4, cost_per_point=None):
    """Build a Wave-1 decider, bottleneck micro-batch, round-robin, or full plan, excluding already-read times."""
    unit_cost = float(cost_per_point) if cost_per_point is not None else escalate.default_cost_per_point()
    eng_in = engine
    if exclude_ts and isinstance(engine, dict) and engine.get('points'):
        pts = []
        for row in engine['points']:
            st = row.get('serve_t')
            if st is not None and any(abs(float(st) - float(t)) <= float(tol) for t in exclude_ts):
                pts.append(dict(row, confidence=max(float(row.get('confidence') or 0.0), 0.99)))
            else:
                pts.append(row)
        eng_in = dict(engine, points=pts)

    decider_fn = getattr(escalate, 'plan_decider_wave', None)
    rr_fn = getattr(escalate, 'plan_round_robin_wave', None)
    bn_fn = getattr(escalate, 'plan_bottleneck_batch', None)
    if mode == 'bottleneck' and bn_fn is not None:
        plan = bn_fn(eng_in, budget_usd=api_budget_left, already_spent_usd=0.0, cost_per_point=unit_cost, batch_size=int(batch_size), max_per_game=max(2, int(batch_size)))
    elif mode == 'deciders' and decider_fn is not None:
        plan = decider_fn(eng_in, budget_usd=api_budget_left, already_spent_usd=0.0, cost_per_point=unit_cost)
    elif mode == 'round_robin' and rr_fn is not None:
        plan = rr_fn(eng_in, budget_usd=api_budget_left, already_spent_usd=0.0, cost_per_point=unit_cost)
    else:
        plan = escalate.plan_escalations(eng_in, budget_usd=api_budget_left, already_spent_usd=0.0, cost_per_point=unit_cost)
    if not exclude_ts:
        return plan
    kept = [
        c for c in (plan.get('selected') or [])
        if all(abs(float(c['serve_t']) - float(t)) > float(tol) for t in exclude_ts)
    ]
    unit = float(plan.get('cost_per_point') or unit_cost)
    return dict(
        plan,
        candidates=len(kept),
        selected=kept,
        deferred=0,
        estimated_cost_usd=round(len(kept) * unit, 4),
    )


def _enrich_jobs(jobs, reader_rows, max_sheets=12, far_geo=None):
    """Attach max_sheets, optional 4K far-end ball crop, and measured last_hit_t hints (never guess from dead_t)."""
    out = []
    for job in jobs or []:
        j = dict(job)
        j['max_sheets'] = int(max_sheets)
        if far_geo:
            j['far_crop'] = list(far_geo['far_crop'])
            j['far_y'] = list(far_geo['far_y'])
        st = j.get('serve_t')
        hit = None
        if st is not None:
            for r in reader_rows or []:
                rs = r.get('serve_t')
                if rs is not None and abs(float(rs) - float(st)) <= 1.0:
                    hit = r.get('last_hit_t') if r.get('last_hit_t') is not None else r.get('last_t')
                    if hit is not None:
                        break
        if hit is not None:
            j['last_hit_t'] = float(hit)
        out.append(j)
    return out


def _decided_escalated_ts(rows):
    """Return sorted serve_t values in reader-points.json that already have a decided 4K read (`escalated: True`)."""
    out = set()
    for row in rows or []:
        if not isinstance(row, dict) or not row.get('escalated') or row.get('serve_t') is None:
            continue
        try:
            out.add(round(float(row['serve_t']), 3))
        except (TypeError, ValueError):
            pass
    return sorted(out)


def _load_prior_tried_ts(work_dir):
    """Return sorted serve_t values already attempted by 4K escalation without API failure (including checkpoints)."""
    out = set()
    esc = runner._read_json(os.path.join(work_dir, 'escalation-run.json'))
    if isinstance(esc, dict):
        for t in esc.get('tried_ts') or []:
            try:
                out.add(round(float(t), 3))
            except (TypeError, ValueError):
                pass
        for row in esc.get('rows') or []:
            if not isinstance(row, dict):
                continue
            st = row.get('serve_t')
            if st is None or not row.get('provider') or row.get('failures'):
                continue
            try:
                out.add(round(float(st), 3))
            except (TypeError, ValueError):
                pass
    for row in er.load_checkpoint(os.path.join(work_dir, 'escalation-checkpoint.jsonl')):
        st = row.get('serve_t')
        if st is None or not row.get('provider') or row.get('failures'):
            continue
        try:
            out.add(round(float(st), 3))
        except (TypeError, ValueError):
            pass
    return sorted(out)


def _parse_only_ts(raw):
    """Parse comma-separated `serve_t` or `serve_t:dead_t` entries into `[(serve_t, dead_t|None)]`, deduplicated."""
    if raw is None or raw == '':
        return []
    parts = [s.strip() for s in raw.split(',')] if isinstance(raw, str) else list(raw)
    out = []
    for item in parts:
        if item == '' or item is None:
            continue
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            t, dead = float(item[0]), (float(item[1]) if item[1] is not None else None)
        elif isinstance(item, str) and ':' in item:
            a, b = item.split(':', 1)
            t, dead = float(a.strip()), float(b.strip())
        else:
            t, dead = float(item), None
        if all(abs(t - prev[0]) > 0.01 for prev in out):
            out.append((t, dead))
    return out


def _plan_only_ts(targets, rows, engine=None, tol=1.0):
    """Build a single-batch escalation plan containing only the requested serve_t points (supporting unseen `st:dt`)."""
    eng_pts = (engine or {}).get('points') or []
    rows_out = [dict(r) for r in (rows or [])]
    inserted = 0
    selected = []
    for t, explicit_dead in targets:
        base = None
        best_bd = tol + 1.0
        for r in rows_out:
            st = r.get('serve_t')
            if st is None:
                continue
            d = abs(float(st) - t)
            if d <= tol and d < best_bd:
                best_bd = d
                base = r
        if base is None and explicit_dead is not None and engine is not None:
            try:
                import pass1_extract as pe
                rec = pe.recover_unseen_from_runs(rows_out, engine=engine, runs=[(t, explicit_dead)])
                if rec['recovered_unseen'] > 0:
                    rows_out = rec['points']
                    inserted += rec['recovered_unseen']
                    base = next((r for r in rows_out if r.get('serve_t') is not None and abs(float(r['serve_t']) - t) <= tol), None)
            except ImportError:
                pass
        eng = None
        best_ed = tol + 1.0
        for r in eng_pts:
            st = r.get('serve_t')
            if st is None:
                continue
            d = abs(float(st) - t)
            if d <= tol and d < best_ed:
                best_ed = d
                eng = r
        st = float(base['serve_t']) if base is not None else (float(eng['serve_t']) if eng is not None else float(t))
        dead = (
            base.get('dead_t') if base and base.get('dead_t') is not None
            else (eng.get('dead_t') if eng and eng.get('dead_t') is not None else explicit_dead)
        )
        near = (base.get('near_pair') if base and base.get('near_pair') is not None else (eng.get('near_pair') if eng else None))
        selected.append({
            'serve_t': st,
            'dead_t': dead,
            'near_pair': near,
            'priority': 100.0,
            'reasons': ['only_ts'],
            'set': eng.get('set') if eng else (base.get('set') if base else None),
            'game_margin': eng.get('game_margin') if eng else None,
        })
    unit = float(escalate.DEFAULT_ESCALATE_COST_USD)
    plan = {
        'candidates': len(selected),
        'selected': selected,
        'deferred': 0,
        'cost_per_point': unit,
        'estimated_cost_usd': round(len(selected) * unit, 4),
        'only_ts': [float(t) for t, _ in targets],
    }
    return plan, rows_out, inserted


def run_two_wave_escalation(
    work_dir,
    video,
    read_batch,
    score='',
    budget_usd=2.00,
    modal_compute_usd=p1.DEFAULT_COMPUTE_USD,
    already_spent_usd=0.0,
    dry=True,
    wave_mode='two_wave',
    hl_dir=None,
    python=None,
    max_sheets=12,
    reserve_usd=0.15,
    batch_size=4,
    max_waves=8,
    skip_prior=True,
    only_ts=None,
):
    """Run zero-API pre-pass repair + selective 4K escalation + score_engine recount + score-sets.json build.

    `wave_mode`:
      - `'adaptive'`: iterative bottleneck micro-waves (`<= batch_size` reads -> recount -> stop on ready_for_score_box).
      - `'two_wave'` (default): Wave 1 reads game-winning deciders first, recounts, and only runs Wave 2 if
        any game is still weak and remaining API budget covers >= 1 read.
      - `'deciders'`: Wave 1 only (minimum cost).
      - `'full'`: legacy single-wave `plan_escalations`.
    """
    hl = hl_dir or os.path.dirname(os.path.abspath(__file__))
    if not os.path.isfile(video):
        return {'error': 'no_video', 'work_dir': work_dir}

    req = runner._read_json(os.path.join(work_dir, 'request.json'), {}) or {}
    court_doc = court_file.load_court(runner._read_json(os.path.join(work_dir, 'court.json'))) or req.get('court')
    far_geo = ball_clean.far_crop_from_court(court_doc)
    typed = (score or '').strip() or (((req.get('matches') or [{}])[0].get('score') or '').strip())
    engine_doc = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
    ident_doc = runner._read_json(os.path.join(work_dir, 'ident.json'))
    rows = runner._extract_list(runner._read_json(os.path.join(work_dir, 'reader-points.json'), []), 'points', 'results', 'rows')

    # Step 0: Zero-API pre-pass repair (END_SWAP near_pair propagation + measured dead_t backfill + unseen recovery).
    np_res = p1.fill_near_pair(rows, engine=engine_doc, ident=ident_doc)
    rows = np_res['points']
    dead_filled = 0
    recovered_unseen = 0
    try:
        import pass1_extract as pe
        rallies = _load_rallies(work_dir, video=video)
        if rallies:
            bf = pe.backfill_dead_t(rows, rallies=rallies)
            rows = bf['points']
            dead_filled = bf['filled_dead_t']
            if engine_doc:
                ru = pe.recover_unseen_from_runs(rows, engine=engine_doc, runs=rallies)
                rows = ru['points']
                recovered_unseen = ru['recovered_unseen']
    except ImportError:
        pass

    prepass = {
        'filled_ident': np_res['filled_ident'],
        'filled_parity': np_res['filled_parity'],
        'still_missing_near_pair': np_res['still_missing'],
        'filled_dead_t': dead_filled,
        'recovered_unseen': recovered_unseen,
    }

    # Reserve Modal compute inside total $2.00 cap so API + compute stays <= budget_usd.
    api_left = round(max(0.0, float(budget_usd) - float(modal_compute_usd) - float(already_spent_usd)), 4)
    decided_ts = _decided_escalated_ts(rows)
    if skip_prior == 'decided':
        prior_tried = decided_ts
    elif skip_prior:
        prior_tried = sorted(set(_load_prior_tried_ts(work_dir)) | set(decided_ts))
    else:
        prior_tried = []

    first = runner.run_work_dir(
        work_dir=work_dir,
        score=typed or None,
        budget_usd=float(budget_usd),
        already_spent_usd=float(modal_compute_usd) + float(already_spent_usd),
        write_outputs=False,
    )
    targets = _parse_only_ts(only_ts)
    full_plan = first['bundle']['escalation_plan']
    if targets:
        wave1_plan, rows, only_inserted = _plan_only_ts(targets, rows, engine=engine_doc)
        if only_inserted:
            prepass['recovered_unseen'] += only_inserted
    else:
        w1_mode = 'bottleneck' if wave_mode == 'adaptive' else ('full' if wave_mode == 'full' else 'deciders')
        wave1_plan = _plan_wave(engine_doc, api_left, mode=w1_mode, exclude_ts=prior_tried or None, batch_size=batch_size) if engine_doc else full_plan

    reserve_eff = float(er.RESERVE_USD if wave_mode == 'full' else reserve_usd)
    jobs_w1, skipped_w1 = er.jobs_of(wave1_plan, rows, video)
    jobs_w1 = _enrich_jobs(jobs_w1, rows, max_sheets=max_sheets, far_geo=far_geo)
    jobs_full, skipped_full = er.jobs_of(full_plan, rows, video)
    budget_report = p1.compute_total_budget(
        wave1_plan,
        serve_reader_clips=0,
        modal_compute_usd=modal_compute_usd,
        budget_usd=budget_usd,
    )

    if dry:
        worst_case_reads = min(len(jobs_w1), int((api_left + 1e-9) // reserve_eff)) if reserve_eff > 0 else len(jobs_w1)
        mean_reads = min(len(jobs_w1), int((api_left + 1e-9) // escalate.DEFAULT_ESCALATE_COST_USD))
        out_dry = {
            'dry': True,
            'wave_mode': 'only_ts' if targets else wave_mode,
            'max_sheets': int(max_sheets),
            'far_ball_enabled': bool(far_geo),
            'reserve_usd': round(reserve_eff, 4),
            'prior_tried_count': len(prior_tried),
            'prepass': prepass,
            'planned': len(wave1_plan.get('selected') or []),
            'jobs': len(jobs_w1),
            'skipped': len(skipped_w1),
            'skipped_why': sorted({s['why'] for s in skipped_w1}),
            'full_plan_jobs': len(jobs_full),
            'full_plan_skipped': len(skipped_full),
            'api_budget_left_usd': api_left,
            'reads_worst_case_reserve': worst_case_reads,
            'reads_expected_at_mean': mean_reads,
            'estimate_usd': wave1_plan.get('estimated_cost_usd'),
            'budget_report': budget_report,
            'first_pass': first['summary'],
        }
        if targets:
            out_dry['only_ts'] = [float(t) for t, _ in targets]
            out_dry['targets'] = [
                {'serve_t': j['serve_t'], 'dead_t': j['dead_t'], 'near_pair': j['near_pair']}
                for j in jobs_w1
            ]
        elif wave_mode == 'adaptive':
            out_dry['batch_size'] = int(batch_size)
            out_dry['max_waves'] = int(max_waves)
            out_dry['bottleneck_games'] = wave1_plan.get('bottleneck_games') or []
            out_dry['batch1_targets'] = [
                {'serve_t': c['serve_t'], 'set': c.get('set'), 'game': c.get('game'), 'reasons': c.get('reasons'), 'game_margin': c.get('game_margin')}
                for c in (wave1_plan.get('selected') or [])
            ]
        return out_dry

    # Paid run: persist pre-pass near_pair/dead_t/unseen repairs before Wave 1, and checkpoint every completed read.
    ckpt_path = os.path.join(work_dir, 'escalation-checkpoint.jsonl')
    if prepass['filled_ident'] + prepass['filled_parity'] + prepass['filled_dead_t'] + prepass['recovered_unseen'] > 0:
        runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': rows})

    # Wave 1 execution.
    res1 = er.run(jobs_w1, read_batch, decide, api_left, reserve=reserve_eff, checkpoint_path=ckpt_path)
    merged1 = escalate.merge_escalations(rows, res1['rows'], allow_demote=bool(targets))
    rows = merged1['points']
    runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': rows})
    recount1 = _recount_engine(work_dir, typed, hl, python=python) if res1['read'] > 0 or prepass['filled_parity'] > 0 or prepass['recovered_unseen'] > 0 else 'skipped'

    spent_total = float(res1['spent_usd'])
    all_esc_rows = list(res1['rows'])
    all_skipped = list(skipped_w1)
    read_ts = list(prior_tried) + [float(j['serve_t']) for j in jobs_w1[: res1['read']]]

    mid = runner.run_work_dir(
        work_dir=work_dir,
        score=typed or None,
        budget_usd=float(budget_usd),
        already_spent_usd=float(modal_compute_usd) + float(already_spent_usd) + spent_total,
        write_outputs=False,
    )

    waves_log = [er.summary(res1, skipped_w1, wave1_plan)]
    wave2_summ = None
    recount2 = 'not_needed'
    api_after_w1 = round(max(0.0, api_left - spent_total), 4)

    if not targets and wave_mode == 'adaptive':
        cur_mid = mid
        for _w_idx in range(2, max(2, int(max_waves)) + 1):
            if cur_mid['summary']['ready_for_score_box']:
                break
            api_now = round(max(0.0, api_left - spent_total), 4)
            if api_now < reserve_eff:
                break
            eng_cur = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
            if not eng_cur:
                break
            w_plan = _plan_wave(eng_cur, api_now, mode='bottleneck', exclude_ts=read_ts, batch_size=batch_size)
            jobs_wn, skipped_wn = er.jobs_of(w_plan, rows, video)
            jobs_wn = _enrich_jobs(jobs_wn, rows, max_sheets=max_sheets, far_geo=far_geo)
            if not jobs_wn:
                break
            res_n = er.run(jobs_wn, read_batch, decide, api_now, reserve=reserve_eff, checkpoint_path=ckpt_path)
            spent_total = round(spent_total + float(res_n['spent_usd']), 4)
            all_esc_rows.extend(res_n['rows'])
            all_skipped.extend(skipped_wn)
            read_ts.extend(float(j['serve_t']) for j in jobs_wn[: res_n['read']])
            merged_n = escalate.merge_escalations(rows, res_n['rows'])
            rows = merged_n['points']
            runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': rows})
            recount2 = _recount_engine(work_dir, typed, hl, python=python)
            w_summ = er.summary(res_n, skipped_wn, w_plan)
            waves_log.append(w_summ)
            if wave2_summ is None:
                wave2_summ = w_summ
            cur_mid = runner.run_work_dir(
                work_dir=work_dir,
                score=typed or None,
                budget_usd=float(budget_usd),
                already_spent_usd=float(modal_compute_usd) + float(already_spent_usd) + spent_total,
                write_outputs=False,
            )
            if res_n['read'] == 0:
                break
    elif not targets and wave_mode == 'two_wave' and not mid['summary']['ready_for_score_box'] and api_after_w1 >= reserve_eff:
        # Wave 2 selective fallback: ONLY if games tier is still False AND remaining API budget >= reserve_eff.
        eng_mid = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
        if eng_mid:
            wave2_plan = _plan_wave(eng_mid, api_after_w1, mode='round_robin', exclude_ts=read_ts)
            jobs_w2, skipped_w2 = er.jobs_of(wave2_plan, rows, video)
            jobs_w2 = _enrich_jobs(jobs_w2, rows, max_sheets=max_sheets, far_geo=far_geo)
            if jobs_w2:
                res2 = er.run(jobs_w2, read_batch, decide, api_after_w1, reserve=reserve_eff, checkpoint_path=ckpt_path)
                spent_total = round(spent_total + float(res2['spent_usd']), 4)
                all_esc_rows.extend(res2['rows'])
                all_skipped.extend(skipped_w2)
                merged2 = escalate.merge_escalations(rows, res2['rows'])
                rows = merged2['points']
                runner._write_json_atomic(os.path.join(work_dir, 'reader-points.json'), {'points': rows})
                recount2 = _recount_engine(work_dir, typed, hl, python=python)
                wave2_summ = er.summary(res2, skipped_w2, wave2_plan)
                waves_log.append(wave2_summ)

    final = runner.run_work_dir(
        work_dir=work_dir,
        score=typed or None,
        budget_usd=float(budget_usd),
        already_spent_usd=float(modal_compute_usd) + float(already_spent_usd) + spent_total,
        write_outputs=False,
    )
    runner._write_json_atomic(os.path.join(work_dir, 'option2c-final.json'), final['bundle'])
    runner._write_json_atomic(os.path.join(work_dir, 'match-stats-payload.json'), final['bundle']['match_stats'])

    # Stage 3: Build honesty-gated `score-sets.json` ready for `fastreel.py` + `scorebox.py`!
    eng_final = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
    film_plan = runner._read_json(os.path.join(work_dir, 'film-plan.json'), {})
    found = film_plan.get('rallies') if isinstance(film_plan, dict) else None
    matches = req.get('matches') or []
    pairs_override = (
        [matches[0]['title_a'], matches[0]['title_b']]
        if matches and matches[0].get('title_a') and matches[0].get('title_b')
        else None
    )
    sb_res = sb.build_scorebox_file(eng_final, typed, found_points=found, pairs_override=pairs_override) if eng_final else {'level': 'none', 'score_doc': None, 'points_shown': 0}
    score_sets_written = False
    if sb_res['score_doc'] is not None:
        runner._write_json_atomic(os.path.join(work_dir, 'score-sets.json'), sb_res['score_doc'])
        score_sets_written = True

    total_cost = round(float(modal_compute_usd) + float(already_spent_usd) + spent_total, 4)
    w1_summ = er.summary(res1, skipped_w1, wave1_plan)
    new_tried = [
        round(float(r['serve_t']), 3)
        for r in all_esc_rows
        if isinstance(r, dict) and r.get('serve_t') is not None and r.get('provider') and not r.get('failures')
    ]
    tried_ts = sorted(set(prior_tried) | set(new_tried))
    run_record = {
        'wave_mode': wave_mode,
        'prior_tried_count': len(prior_tried),
        'tried_ts': tried_ts,
        'prepass': prepass,
        'wave1': w1_summ,
        'wave2': wave2_summ,
        'waves': waves_log,
        'engine_recount': {'wave1': recount1, 'wave2': recount2},
        'score_sets': {'written': score_sets_written, 'level': sb_res['level'], 'points_shown': sb_res['points_shown']},
        'costs': {
            'api_spent_usd': round(spent_total, 4),
            'modal_compute_usd': round(float(modal_compute_usd), 4),
            'already_spent_usd': round(float(already_spent_usd), 4),
            'total_cost_usd': total_cost,
            'budget_usd': round(float(budget_usd), 4),
            'under_total_budget': total_cost <= float(budget_usd) + 1e-9,
        },
        'rows': all_esc_rows,
        'skipped': all_skipped,
    }
    runner._write_json_atomic(os.path.join(work_dir, 'escalation-run.json'), run_record)

    return {
        'dry': False,
        'wave_mode': wave_mode,
        'prior_tried_count': len(prior_tried),
        'prepass': prepass,
        'wave1': w1_summ,
        'wave2': wave2_summ,
        'waves': waves_log,
        'engine_recount': {'wave1': recount1, 'wave2': recount2},
        'score_sets': run_record['score_sets'],
        'costs': run_record['costs'],
        'first_pass': first['summary'],
        'final': final['summary'],
    }


def inspect_work_dir(work_dir, score=''):
    """Zero-API, read-only diagnostic for score-engine.json + reader-points.json. Never exposes names."""
    import honest
    import stats

    req = runner._read_json(os.path.join(work_dir, 'request.json'), {}) or {}
    typed = (score or '').strip() or (((req.get('matches') or [{}])[0].get('score') or '').strip())
    rp_doc = runner._read_json(os.path.join(work_dir, 'reader-points.json'), {})
    eng_doc = runner._read_json(os.path.join(work_dir, 'score-engine.json'))
    first = runner.run_work_dir(work_dir=work_dir, score=typed or None, write_outputs=False)
    prior_tried = _load_prior_tried_ts(work_dir)

    per_game = []
    tiebreak_rows = []
    mismatch_rows = []
    weak_game_points = []
    if eng_doc:
        games = stats.games_of(eng_doc)
        for idx, g in enumerate(games):
            pts = g.get('points') or []
            margins = [float(r['game_margin']) for r in pts if r.get('game_margin') is not None]
            min_m = min(margins) if margins else None
            sure_g = all('game_margin' in r and (r['game_margin'] is None or r['game_margin'] >= honest.GAME_SURE) for r in pts)
            b0 = (pts[0].get('before') or {}) if pts else {}
            per_game.append({
                'idx': idx,
                'set': g.get('set'),
                'games': list(b0.get('games') or []),
                'serving': g.get('serving'),
                'tb': bool(g.get('tb')),
                'winner': stats.winner_of(g),
                'points': len(pts),
                'unseen': sum(1 for r in pts if r.get('unseen')),
                'read': sum(1 for r in pts if r.get('read') is not None),
                'sure_conf': sum(1 for r in pts if (r.get('confidence') or 0.0) >= 0.85),
                'mismatches': sum(1 for r in pts if r.get('read') is not None and r.get('won') is not None and r.get('read') != r.get('won')),
                'min_margin': round(min_m, 4) if min_m is not None else None,
                'sure_game': bool(sure_g),
            })
            if not sure_g:
                for r in pts:
                    st = r.get('serve_t')
                    tried = st is not None and any(abs(float(st) - t) <= 1.0 for t in prior_tried)
                    weak_game_points.append({
                        'idx': idx,
                        'set': g.get('set'),
                        'games': list(b0.get('games') or []),
                        'serve_t': st,
                        'dead_t': r.get('dead_t'),
                        'won': r.get('won'),
                        'read': r.get('read'),
                        'confidence': r.get('confidence'),
                        'unseen': bool(r.get('unseen')),
                        'side_fits': r.get('side_fits'),
                        'game_margin': r.get('game_margin'),
                        'prior_tried': tried,
                    })
            for r in pts:
                if r.get('read') is not None and r.get('won') is not None and r.get('read') != r.get('won'):
                    mismatch_rows.append({
                        'idx': idx,
                        'set': g.get('set'),
                        'games': list(b0.get('games') or []),
                        'serve_t': r.get('serve_t'),
                        'dead_t': r.get('dead_t'),
                        'won': r.get('won'),
                        'read': r.get('read'),
                        'confidence': r.get('confidence'),
                        'game_margin': r.get('game_margin'),
                    })

        for r in eng_doc.get('points') or []:
            bef = r.get('before') or {}
            if r.get('rule') == 'tb' or bef.get('games') == [6, 6]:
                tiebreak_rows.append({
                    'serve_t': r.get('serve_t'),
                    'dead_t': r.get('dead_t'),
                    'set': r.get('set'),
                    'rule': r.get('rule'),
                    'games': list(bef.get('games') or []),
                    'p': list(bef.get('p') or []),
                    'serving': bef.get('serving'),
                    'near_pair': r.get('near_pair'),
                    'side': r.get('side'),
                    'won': r.get('won'),
                    'read': r.get('read'),
                    'confidence': r.get('confidence'),
                    'game_margin': r.get('game_margin'),
                    'unseen': bool(r.get('unseen')),
                    'side_fits': r.get('side_fits'),
                })

    esc_run = runner._read_json(os.path.join(work_dir, 'escalation-run.json'))
    last_run = None
    if isinstance(esc_run, dict):
        safe_rows = []
        for erow in (esc_run.get('rows') or []):
            if not isinstance(erow, dict):
                continue
            raw_res = erow.get('result') if isinstance(erow.get('result'), dict) else {}
            safe_rows.append({
                'serve_t': erow.get('serve_t'),
                'dead_t': erow.get('dead_t'),
                'winner': erow.get('winner'),
                'verdict': erow.get('verdict'),
                'confidence': erow.get('confidence'),
                'provider': erow.get('provider'),
                'sheets': erow.get('sheets'),
                'cost': erow.get('cost'),
                'failures': erow.get('failures'),
                'last': raw_res.get('last') or erow.get('last_team'),
                'touch': raw_res.get('touch') or erow.get('first_touch'),
                'returned': raw_res.get('returned') if 'returned' in raw_res else erow.get('returned'),
                'sure': erow.get('sure') if erow.get('sure') is not None else raw_res.get('sure'),
                'why': str(erow.get('why') or raw_res.get('why') or '')[:500] or None,
            })
        last_run = {
            'wave_mode': esc_run.get('wave_mode'),
            'costs': esc_run.get('costs'),
            'waves': esc_run.get('waves'),
            'rows': safe_rows,
        }

    raw_rows = runner._extract_list(rp_doc, 'points') if rp_doc is not None else []
    missing_np = sum(1 for r in raw_rows if r.get('near_pair') not in ('A', 'B', 0, 1))
    return {
        'work_dir': work_dir,
        'score_given': bool(typed),
        'engine_ok': bool(eng_doc and eng_doc.get('ok')),
        'game_sure_threshold': honest.GAME_SURE,
        'reader_rows': len(raw_rows),
        'reader_missing_near_pair': missing_np,
        'prior_tried_count': len(prior_tried),
        'summary': first['summary'],
        'per_game': per_game,
        'weak_game_points': weak_game_points,
        'mismatch_rows': mismatch_rows,
        'tiebreak_rows': tiebreak_rows,
        'last_run': last_run,
    }
