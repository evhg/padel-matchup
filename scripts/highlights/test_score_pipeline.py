"""End-to-end tests for scripts/highlights/score_pipeline.py (real score_engine.py + score_bridge.py + stamp.py).
usage: python3 -I scripts/highlights/test_score_pipeline.py
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_pipeline as sp
import stamp

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


def _make_match_folder(td):
    """Build a realistic 1-set match folder ('6-4', 10 games, 50 points) with noisy weak games AND 80% missing near_pair."""
    mdir = os.path.join(td, 'match')
    os.makedirs(mdir)
    video = os.path.join(td, 'video.mov')
    open(video, 'wb').close()

    # Match metadata using canonical pair names matching score_engine.py.
    json.dump({
        'pair_a': 'A', 'pair_b': 'B',
        'names': {'0': 'P0', '1': 'P1', '2': 'P2', '3': 'P3'},
        'team': {'0': 0, '1': 0, '2': 1, '3': 1},
    }, open(os.path.join(mdir, 'match.json'), 'w'))
    json.dump({'matches': [{'score': '6-4', 'title_a': 'Aces', 'title_b': 'Lobs'}]},
              open(os.path.join(mdir, 'request.json'), 'w'))

    set_winners = [0, 0, 1, 0, 1, 0, 1, 0, 1, 0]  # 6-4
    serve_cycle = ['P0', 'P2', 'P1', 'P3']
    rows = []
    truth = {}
    t = 100.0
    for gi, gw in enumerate(set_winners):
        srv = serve_cycle[gi % 4]
        true_near = 'A' if (((gi + 1) // 2) % 2 == 0) else 'B'
        # Games 0, 3, 7 are love games (4 pts -> proven 0/15/30/40 point scores!); others 5 pts.
        seq = [gw, gw, gw, gw] if gi in (0, 3, 7) else [1 - gw, gw, gw, gw, gw]
        noisy = gi in (1, 2, 5, 6)  # 4 weak games!
        for pi, w in enumerate(seq):
            st = round(t, 2)
            dt = round(st + 9.0, 2)
            truth[st] = (w, true_near)
            read_w = (1 - w) if (noisy and pi in (0, 2, 4)) else w
            conf = 0.58 if noisy else 0.85
            # Only anchor near_pair on 2 games out of 10 (80% missing -> tests Step G3 END_SWAP repair!).
            rows.append({
                'serve_t': st, 'dead_t': dt, 'set': 1, 'server': srv,
                'side': 'R' if pi % 2 == 0 else 'L',
                'near_pair': true_near if (pi == 0 and gi in (0, 4)) else None,
                'winner': read_w, 'confidence': conf,
            })
            t += 20.0

    rp_path = os.path.join(mdir, 'reader-points.json')
    eng_path = os.path.join(mdir, 'score-engine.json')
    json.dump({'points': rows}, open(rp_path, 'w'))
    json.dump({'rallies': len(rows) + 4, 'stretches': [[95.0, 120.0]]}, open(os.path.join(mdir, 'film-plan.json'), 'w'))

    hl = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ, HL_MATCH=os.path.join(mdir, 'match.json'))
    subprocess.run([sys.executable, os.path.join(hl, 'score_engine.py'), eng_path, '6-4', rp_path],
                   env=env, check=True, capture_output=True)
    return mdir, video, truth


with tempfile.TemporaryDirectory() as td:
    mdir, video, truth = _make_match_folder(td)

    seen_jobs = []

    def fake_read_batch(jobs):
        out = []
        for j in jobs:
            seen_jobs.append(dict(j))
            w, np_letter = truth[round(j['serve_t'], 2)]
            # Map true winner (0='A', 1='B') to point_reader's last='near'|'far' + floor_in + returned=False.
            w_letter = 'A' if w == 0 else 'B'
            last_end = 'near' if w_letter == np_letter else 'far'
            out.append({
                'result': {'last': last_end, 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'clean winner'},
                'cost': 0.058,
                'provider': 'anthropic',
                'sheets': 4,
            })
        return out

    # 1. Dry run repairs 100% of missing near_pair in memory, spends $0, and projects strictly under $2.00 total!
    dry_res = sp.run_two_wave_escalation(mdir, video, fake_read_batch, score='6-4', budget_usd=2.00, dry=True)
    check(dry_res['dry'] is True, dry_res)
    check(dry_res['max_sheets'] == 12 and dry_res['reserve_usd'] == 0.15, dry_res)
    check(dry_res['prepass']['still_missing_near_pair'] == 0 and dry_res['prepass']['filled_parity'] > 0, dry_res['prepass'])
    check(dry_res['skipped'] == 0 and dry_res['jobs'] > 0, dry_res)
    check(dry_res['budget_report']['under_budget'] is True, dry_res['budget_report'])
    check(dry_res['first_pass']['ready_for_score_box'] is False, dry_res['first_pass'])
    check(not os.path.exists(os.path.join(mdir, 'score-sets.json')), 'dry run must write nothing')

    # 2. Paid run executes under $2.00 total, flips ready_for_score_box -> True, and writes score-sets.json!
    paid_res = sp.run_two_wave_escalation(mdir, video, fake_read_batch, score='6-4', budget_usd=2.00, dry=False)
    check(paid_res['dry'] is False, paid_res)
    check(paid_res['costs']['under_total_budget'] is True, paid_res['costs'])
    check(paid_res['costs']['total_cost_usd'] <= 2.00, paid_res['costs'])
    check(paid_res['final']['ready_for_score_box'] is True, paid_res['final'])
    check(paid_res['score_sets']['written'] is True and paid_res['score_sets']['level'] == 'points', paid_res['score_sets'])
    check(paid_res['score_sets']['points_shown'] >= 12, f'love games must show proven point scores: {paid_res["score_sets"]}')

    # 3. Verify written score-sets.json aligns cleanly with a reel clip in proxy seconds via stamp.match_score_row!
    sc_doc = json.load(open(os.path.join(mdir, 'score-sets.json')))
    check(sc_doc['pairs'] == ['Aces', 'Lobs'] and sc_doc['verdict'] == 'agrees with the final score', sc_doc['pairs'])
    row, space, _ = stamp.match_score_row(sc_doc['points'], 5.0, clip_idx=0, stretches=[[0.0, 25.0]], film=[[95.0, 120.0]])
    check(row is not None and space == 'film' and row['before']['points'] == ['0', '0'] and row['after']['points'] == ['15', '0'], row)

    # 4. Every submitted escalation job carried max_sheets=10 and omitted guessed last_hit_t when unmeasured.
    check(len(seen_jobs) > 0, 'expected seen escalation jobs')
    check(all(j.get('max_sheets') == 12 and 'last_hit_t' not in j for j in seen_jobs), seen_jobs[:2])

    # 5. inspect_work_dir returns anonymized per_game margins and captures tiebreak rows without leaking names.
    insp = sp.inspect_work_dir(mdir, score='6-4')
    check(insp['engine_ok'] is True and len(insp['per_game']) == 10, insp)
    check(all('server' not in g and 'min_margin' in g and 'sure_game' in g for g in insp['per_game']), insp['per_game'])
    check(insp['tiebreak_rows'] == [], insp['tiebreak_rows'])

    with tempfile.TemporaryDirectory() as td_tb:
        mdir_tb, _, _ = _make_match_folder(td_tb)
        eng_tb_path = os.path.join(mdir_tb, 'score-engine.json')
        eng_tb = json.load(open(eng_tb_path))
        eng_tb['points'].append({
            'serve_t': 999.1, 'dead_t': 1007.1, 'set': 1, 'server': 'Alice', 'rule': 'tb',
            'before': {'serving': 0, 'games': [6, 6], 'p': [3, 3]},
            'near_pair': 'A', 'side': 'R', 'won': 0, 'read': 1, 'confidence': 0.91,
            'game_margin': 1.2, 'unseen': False, 'side_fits': True,
        })
        json.dump(eng_tb, open(eng_tb_path, 'w'))
        tb_insp = sp.inspect_work_dir(mdir_tb, score='6-4')
        check(len(tb_insp['tiebreak_rows']) == 1 and tb_insp['tiebreak_rows'][0]['serve_t'] == 999.1, tb_insp)
        check('Alice' not in json.dumps(tb_insp) and 'server' not in tb_insp['tiebreak_rows'][0], tb_insp)

    # 6. When Wave 1 leaves weak games unresolved, Wave 2 triggers via round_robin and reads across weak games.
    with tempfile.TemporaryDirectory() as td2:
        mdir2, video2, truth2 = _make_match_folder(td2)
        w1_count = [dry_res['jobs']]
        w2_ts = []

        def wave2_read_batch(jobs):
            out = []
            for j in jobs:
                if w1_count[0] > 0:
                    w1_count[0] -= 1
                    out.append({'result': {'last': 'near', 'touch': 'floor_in', 'returned': False, 'sure': 'low', 'why': 'unclear'}, 'cost': 0.058, 'provider': 'anthropic', 'sheets': 4})
                else:
                    w2_ts.append(round(j['serve_t'], 2))
                    w, np_letter = truth2[round(j['serve_t'], 2)]
                    w_letter = 'A' if w == 0 else 'B'
                    last_end = 'near' if w_letter == np_letter else 'far'
                    out.append({'result': {'last': last_end, 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'clean winner'}, 'cost': 0.058, 'provider': 'anthropic', 'sheets': 4})
            return out

        res_w2 = sp.run_two_wave_escalation(mdir2, video2, wave2_read_batch, score='6-4', budget_usd=2.00, dry=False)
        check(res_w2['wave2'] is not None and res_w2['wave2']['read'] > 0 and len(w2_ts) > 0, res_w2)
        check(res_w2['costs']['under_total_budget'] is True, res_w2['costs'])

    # 7. Adaptive bottleneck micro-waves dry-run exposes batch1_targets and paid run stops as soon as ready_for_score_box flips True!
    with tempfile.TemporaryDirectory() as td3:
        mdir3, video3, truth3 = _make_match_folder(td3)
        dry_ad = sp.run_two_wave_escalation(mdir3, video3, fake_read_batch, score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive', batch_size=4)
        check(dry_ad['dry'] is True and dry_ad['wave_mode'] == 'adaptive' and dry_ad['jobs'] <= 4, dry_ad)
        check(len(dry_ad.get('batch1_targets') or []) == dry_ad['jobs'], dry_ad)

        def adaptive_batch(jobs):
            out = []
            for j in jobs:
                w, np_letter = truth3[round(j['serve_t'], 2)]
                w_letter = 'A' if w == 0 else 'B'
                last_end = 'near' if w_letter == np_letter else 'far'
                out.append({'result': {'last': last_end, 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'clean'}, 'cost': 0.058, 'provider': 'anthropic', 'sheets': 4})
            return out

        res_ad = sp.run_two_wave_escalation(mdir3, video3, adaptive_batch, score='6-4', budget_usd=1.00, dry=False, wave_mode='adaptive', batch_size=4)
        check(res_ad['final']['ready_for_score_box'] is True and res_ad['costs']['under_total_budget'] is True, res_ad)
        check(len(res_ad.get('waves') or []) >= 1 and res_ad['score_sets']['level'] in ('games', 'points'), res_ad)
        insp_ad = sp.inspect_work_dir(mdir3, score='6-4')
        check(isinstance(insp_ad.get('mismatch_rows'), list) and insp_ad.get('last_run') is not None, insp_ad)
        check(insp_ad['last_run']['wave_mode'] == 'adaptive' and len(insp_ad['last_run']['rows']) > 0, insp_ad['last_run'])
        check(isinstance(insp_ad.get('weak_game_points'), list) and insp_ad.get('prior_tried_count', 0) > 0, insp_ad)

    # 8. Cross-run prior-tried memory: a follow-up run skips points already attempted cleanly (including sure=low),
    # retries points that had API failures, and inspect_work_dir lists weak_game_points with prior_tried flag.
    with tempfile.TemporaryDirectory() as td4:
        mdir4, video4, _ = _make_match_folder(td4)
        insp_before = sp.inspect_work_dir(mdir4, score='6-4')
        check(len(insp_before.get('weak_game_points') or []) > 0, insp_before)
        dry_first = sp.run_two_wave_escalation(mdir4, video4, lambda jobs: [], score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive')
        check(dry_first['prior_tried_count'] == 0 and len(dry_first['batch1_targets']) > 0, dry_first)
        first_t = dry_first['batch1_targets'][0]['serve_t']
        second_t = dry_first['batch1_targets'][1]['serve_t'] if len(dry_first['batch1_targets']) > 1 else first_t + 10.0
        # Record first_t as a clean sure=low read and second_t as a transient API failure.
        with open(os.path.join(mdir4, 'escalation-run.json'), 'w') as f:
            json.dump({
                'wave_mode': 'adaptive',
                'rows': [
                    {'serve_t': first_t, 'winner': None, 'provider': 'anthropic', 'failures': None, 'sure': 'low'},
                    {'serve_t': second_t, 'winner': None, 'provider': None, 'failures': [{'provider': 'anthropic', 'error': '429'}]},
                ],
            }, f)
        dry_skip = sp.run_two_wave_escalation(mdir4, video4, lambda jobs: [], score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive')
        skip_ts = [c['serve_t'] for c in dry_skip['batch1_targets']]
        check(dry_skip['prior_tried_count'] == 1 and first_t not in skip_ts, (first_t, skip_ts))
        dry_retry = sp.run_two_wave_escalation(mdir4, video4, lambda jobs: [], score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive', skip_prior=False)
        retry_ts = [c['serve_t'] for c in dry_retry['batch1_targets']]
        check(dry_retry['prior_tried_count'] == 0 and first_t in retry_ts, (first_t, retry_ts))
        insp_after = sp.inspect_work_dir(mdir4, score='6-4')
        marked = [r for r in insp_after['weak_game_points'] if r['serve_t'] is not None and abs(float(r['serve_t']) - first_t) <= 1.0]
        check(len(marked) == 1 and marked[0]['prior_tried'] is True, marked)
        # Adding court.json enables 4K far-ball crop enrichment automatically.
        with open(os.path.join(mdir4, 'court.json'), 'w') as f:
            json.dump({'FAR_TOP_Y': 368, 'NET_FOOT_Y': 452, 'POST_L': 503, 'POST_R': 1315}, f)
        dry_ball = sp.run_two_wave_escalation(mdir4, video4, lambda jobs: [], score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive')
        check(dry_ball['far_ball_enabled'] is True and dry_ball['max_sheets'] == 12, dry_ball)
        # skip_prior='decided' skips rows already marked escalated=True while retrying prior unsure (sure=low) rows!
        rp_path = os.path.join(mdir4, 'reader-points.json')
        rp_doc = json.load(open(rp_path))
        for r in rp_doc['points']:
            if abs(float(r['serve_t']) - second_t) <= 0.5:
                r['escalated'] = True
        json.dump(rp_doc, open(rp_path, 'w'))
        dry_dec = sp.run_two_wave_escalation(mdir4, video4, lambda jobs: [], score='6-4', budget_usd=1.00, dry=True, wave_mode='adaptive', skip_prior='decided')
        dec_ts = [c['serve_t'] for c in dry_dec['batch1_targets']]
        check(first_t in dec_ts and second_t not in dec_ts, (first_t, second_t, dec_ts))

        # 9. only_ts isolates strictly the requested serve_t points (even if already escalated=True at 0.85)
        # and runs a single batch without triggering Wave 2 or adaptive follow-ups.
        dry_only = sp.run_two_wave_escalation(
            mdir4, video4, lambda jobs: [], score='6-4', budget_usd=0.75, dry=True,
            wave_mode='adaptive', only_ts=f'{first_t},{second_t}',
        )
        check(dry_only['wave_mode'] == 'only_ts' and dry_only['jobs'] == 2, dry_only)
        check([t['serve_t'] for t in dry_only['targets']] == [first_t, second_t], dry_only['targets'])

        called_only = []
        def only_batch(jobs):
            for j in jobs:
                called_only.append(j['serve_t'])
            return [
                {'result': {'last': 'near', 'touch': 'floor_in', 'returned': False, 'sure': 'high', 'why': 'recheck'},
                 'cost': 0.08, 'provider': 'anthropic', 'sheets': 5}
                for _ in jobs
            ]
        paid_only = sp.run_two_wave_escalation(
            mdir4, video4, only_batch, score='6-4', budget_usd=0.75, dry=False,
            wave_mode='adaptive', only_ts=f'{first_t},{second_t}',
        )
        check(called_only == [first_t, second_t], called_only)
        check(paid_only['wave2'] is None and len(paid_only['waves']) == 1, paid_only)
        check(paid_only['wave1']['read'] == 2 and paid_only['wave1']['decided'] == 2, paid_only['wave1'])

        # 10. only_ts targeted re-read returning a clean sure='low' demotes a stale escalated row to winner=None,
        #     while preserving a first-pass (non-escalated) row.
        def low_batch(jobs):
            return [
                {'result': {'last': 'far', 'touch': 'unsure', 'returned': None, 'sure': 'low', 'why': 'hidden at net foot'},
                 'cost': 0.06, 'provider': 'anthropic', 'sheets': 6}
                for _ in jobs
            ]
        # Ensure first_t is escalated=True (from test #9) and find a first-pass non-escalated point to verify it is preserved.
        rp_pre = json.load(open(os.path.join(mdir4, 'reader-points.json')))['points']
        fp_row = next(r for r in rp_pre if not r.get('escalated') and r.get('winner') is not None)
        fp_t, fp_w = float(fp_row['serve_t']), fp_row['winner']
        demote_res = sp.run_two_wave_escalation(
            mdir4, video4, low_batch, score='6-4', budget_usd=0.75, dry=False,
            wave_mode='adaptive', only_ts=f'{first_t},{fp_t}',
        )
        check(demote_res['wave1']['read'] == 2 and demote_res['wave1']['decided'] == 0, demote_res['wave1'])
        rp_after = json.load(open(os.path.join(mdir4, 'reader-points.json')))['points']
        dem_row = [r for r in rp_after if abs(float(r['serve_t']) - first_t) <= 0.5][0]
        kept_row = [r for r in rp_after if abs(float(r['serve_t']) - fp_t) <= 0.5][0]
        check(dem_row['winner'] is None and dem_row['confidence'] is None and dem_row.get('demoted_low') is True, dem_row)
        check(kept_row['winner'] == fp_w and not kept_row.get('demoted_low'), kept_row)

        # 11. Unseen slot recovery via only_ts 'serve_t:dead_t' inserts the missing point with inherited metadata and reads it!
        eng_u_path = os.path.join(mdir4, 'score-engine.json')
        eng_u = json.load(open(eng_u_path))
        # Inject an unseen slot between the first two points of game 0 (100.0..109.0 and 120.0..129.0 -> gap 112.0..118.0).
        eng_u['points'].insert(1, {
            'serve_t': None, 'dead_t': None, 'set': 1, 'server': 'P0', 'rule': 'adv',
            'before': {'serving': 0, 'games': [0, 0], 'p': [1, 0]},
            'near_pair': 'A', 'side': None, 'won': 0, 'read': None, 'confidence': None,
            'game_margin': 1.5, 'unseen': True, 'side_fits': True,
        })
        json.dump(eng_u, open(eng_u_path, 'w'))
        dry_u = sp.run_two_wave_escalation(
            mdir4, video4, lambda jobs: [], score='6-4', budget_usd=0.50, dry=True,
            only_ts='112.0:118.0',
        )
        check(dry_u['jobs'] == 1 and dry_u['prepass']['recovered_unseen'] == 1, dry_u)
        check(dry_u['targets'] == [{'serve_t': 112.0, 'dead_t': 118.0, 'near_pair': 'A'}], dry_u['targets'])

print('ok', CHECKS, 'checks')
