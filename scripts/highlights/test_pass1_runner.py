"""Unit & round-trip tests for scripts/highlights/pass1_runner.py. usage: python3 -I scripts/highlights/test_pass1_runner.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pass1_runner as pr

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


with tempfile.TemporaryDirectory() as td:
    # Build a synthetic raw-film match folder for a 6-0 set (6 love games = 24 points) using ONLY zero-API artifacts:
    # rallies.json + ident.json (boxes + pairs + near_pair bins) + flight.json + match.json + request.json!
    json.dump({
        'pair_a': 'A', 'pair_b': 'B',
        'names': {'0': 'P0', '1': 'P1', '2': 'P2', '3': 'P3'},
        'team': {'0': 0, '1': 0, '2': 1, '3': 1},
    }, open(os.path.join(td, 'match.json'), 'w'))
    json.dump({'matches': [{'score': '6-0'}]}, open(os.path.join(td, 'request.json'), 'w'))

    serve_cycle = [0, 2, 1, 3]  # P0 (A), P2 (B), P1 (A), P3 (B)
    rallies = []
    sightings = []
    flights = {}
    t = 20.0
    near_bins = []
    for gi in range(6):
        near_p = 0 if (((gi + 1) // 2) % 2 == 0) else 1
        srv_id = serve_cycle[gi % 4]
        srv_team = 0 if srv_id in (0, 1) else 1
        srv_is_near = (srv_team == near_p)
        srv_partner = (1 - srv_id) if srv_team == 0 else (5 - srv_id)
        opp_ids = [2, 3] if srv_team == 0 else [0, 1]

        for pi in range(4):
            st = round(t, 2)
            dt = round(st + 8.0, 2)
            rallies.append({'serve_t': st, 'dead_t': dt})
            side_is_right = (pi % 2 == 0)

            # Pre-serve formation sightings at st - 0.5 s.
            if srv_is_near:
                srv_x = 1160 if side_is_right else 720
                net_x = 720 if side_is_right else 1160
                sightings.extend([
                    {'t': st - 0.5, 'id': srv_id, 'box': [srv_x - 50, 620, srv_x + 50, 910]},
                    {'t': st - 0.5, 'id': srv_partner, 'box': [net_x - 40, 440, net_x + 40, 620]},
                    {'t': st - 0.5, 'id': opp_ids[0], 'box': [780, 420, 825, 515]},
                    {'t': st - 0.5, 'id': opp_ids[1], 'box': [1050, 420, 1095, 515]},
                ])
            else:
                # Far server: camera-left (< 957) is far player's R box.
                srv_x = 800 if side_is_right else 1080
                net_x = 1040 if side_is_right else 840
                sightings.extend([
                    {'t': st - 0.5, 'id': srv_id, 'box': [srv_x - 22, 420, srv_x + 22, 515]},
                    {'t': st - 0.5, 'id': srv_partner, 'box': [net_x - 30, 420, net_x + 30, 555]},
                    {'t': st - 0.5, 'id': opp_ids[0], 'box': [680, 620, 800, 900]},
                    {'t': st - 0.5, 'id': opp_ids[1], 'box': [1120, 620, 1240, 900]},
                ])

            # Ball flight: pair A (team 0) always hits a clean winner into pair B's half!
            a_is_near = (near_p == 0)
            hitter_y = 4.0 if a_is_near else 16.0
            bounce_y = 16.0 if a_is_near else 4.0
            flights[f'p{st:.2f}'] = [{'t0': dt - 1.5, 't1': dt - 0.4, 'hitter': {'at': [5.0, hitter_y]}, 'bounce': [5.0, bounce_y]}]
            while len(near_bins) <= int(st // 10.0) + 2:
                near_bins.append(near_p)
            t += 15.0

    json.dump({'rallies': rallies}, open(os.path.join(td, 'rallies.json'), 'w'))
    json.dump({'bin': 10.0, 'near_pair': near_bins, 'pairs': [[0, 1], [2, 3]], 'sightings': sightings},
              open(os.path.join(td, 'ident.json'), 'w'))
    json.dump(flights, open(os.path.join(td, 'flight.json'), 'w'))

    # 1. Dry run extracts all 24 points, 24 servers, 24 R/L sides, 24 near_pairs, 24 winners without writing files.
    dry_res = pr.run_pass1_folder(td, score='6-0', write_outputs=False)
    check(dry_res['dry'] is True and dry_res['rallies'] == 24, dry_res)
    check(dry_res['reader_stats']['with_side'] == 24 and dry_res['reader_stats']['with_near_pair'] == 24, dry_res['reader_stats'])
    check(dry_res['reader_stats']['with_winner'] == 24, dry_res['reader_stats'])
    check(not os.path.exists(os.path.join(td, 'score-engine.json')), 'dry run must not write files')

    # 2. Full zero-API write run executes score_engine.py + option2c_runner -> solves 6-0 with 0 API spend!
    full_res = pr.run_pass1_folder(td, score='6-0', write_outputs=True)
    check(full_res['engine_status'] == 'done', full_res)
    check(full_res['option2c']['honest_tiers']['sets'] is True, full_res['option2c'])
    check(full_res['option2c']['honest_tiers']['games'] is True, f'clean 6-0 zero-API Pass 1 must prove all 6 games: {full_res["option2c"]}')
    check(full_res['option2c']['escalation_est_usd'] == 0.0, f'expected $0 escalation needed on clean 6-0: {full_res["option2c"]}')

print('ok', CHECKS, 'checks')
