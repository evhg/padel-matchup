"""Unit checks for scripts/highlights/movement.py (Steps 3, 7 & 8 homography, movement, shot speed, cards)."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import movement as mv

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Exact projective homography from synthetic perspective court corners (far narrower, near wider).
img_pts = [
    (1320.0, 712.0),   # far left corner (0, 0)
    (2520.0, 712.0),   # far right corner (10, 0)
    (3420.0, 1980.0),  # near right corner (10, 20)
    (420.0, 1980.0),   # near left corner (0, 20)
]
court_pts = [
    (0.0, 0.0),
    (10.0, 0.0),
    (10.0, 20.0),
    (0.0, 20.0),
]
H = mv.fit_homography(img_pts, court_pts)
rmse = mv.homography_rmse_m(H, img_pts, court_pts)
ok(rmse < 0.001, f'exact 4-corner homography RMSE should be ~0, got {rmse}')

# Center of court in perspective should project right onto x = 5.0 m!
cx, cy = mv.project_point(H, 1920.0, 1150.0)
ok(abs(cx - 5.0) < 0.05 and 6.0 < cy < 16.0, f'centerline projection off: ({cx}, {cy})')

# 2. Tactical padel zones (net at y=10 m).
ok(mv.court_zone(10.5) == 'net' and mv.court_zone(7.5) == 'net', 'within 3.2 m of net is net zone')
ok(mv.court_zone(14.5) == 'no_mans_land' and mv.court_zone(5.5) == 'no_mans_land', '3.2-6.2 m is no mans land')
ok(mv.court_zone(18.0) == 'back' and mv.court_zone(2.0) == 'back', 'beyond 6.2 m is back zone')

# 3. Teleport glitch removal + jitter damping + distance, zones, and quickest split-step reaction.
# Build 10 rallies of moving 15 m each -> ~150 m total active distance.
rallies = []
hit_times = []
for r in range(10):
    t_base = r * 30.0
    rally = []
    for k in range(31):
        t = t_base + k * 0.1  # 3.0 s rally at 10 Hz
        if k < 10:
            # Waiting in back zone (y=17.5 m)
            x, y = 3.0, 17.5
        elif k == 10:
            # Opponent hits at t_base + 1.0s; player accelerates forward after 0.2 s!
            hit_times.append(t)
            x, y = 3.0, 17.5
        elif k == 11:
            x, y = 3.02, 17.48
        elif k == 15:
            # Inject a single tracker teleport glitch (should be dropped cleanly!)
            rally.append((t, 9.9, 1.0))
            continue
        else:
            # Sprints forward through no man's land to the net (y: 17.5 -> 12.0 m)
            prog = (k - 11) / 19.0
            x = 3.0 + 2.5 * prog
            y = 17.5 - 5.5 * prog
        rally.append((t, x, y))
    rallies.append(rally)

st = mv.player_movement_stats(rallies, rmse_m=0.15, opponent_hit_times=hit_times)
ok(50.0 < st['distance_m'] < 70.0, f'expected ~60 m across 10 rallies, got {st["distance_m"]}')
ok(st['within_honesty_gate'] is True and st['margin'] <= 0.10, f'good calibration should pass 10% gate: {st}')
ok(abs(sum(st['zones_pct'].values()) - 100.0) < 0.3, f'zone percentages must sum to 100%: {st["zones_pct"]}')
ok(st['zones_pct']['no_mans_land'] > 10.0 and st['zones_pct']['back'] > 20.0, f'zones unexpected: {st["zones_pct"]}')
ok(st['quickest_reaction_s'] is not None and 0.1 <= st['quickest_reaction_s'] <= 0.4, f'reaction time off: {st["quickest_reaction_s"]}')

# High far-court calibration error (0.60 m RMSE) fails the 10% honesty gate cleanly!
st_noisy = mv.player_movement_stats(rallies, rmse_m=0.60)
ok(st_noisy['within_honesty_gate'] is False and st_noisy['margin'] > 0.10, f'noisy calibration must fail honesty gate: {st_noisy}')

# 4. Near-side shot speed physics + 10% honesty gate (60 fps).
# 30 m/s = 108 km/h over 0.25 s = 7.5 m travel -> dt_err = 0.0083 s -> margin ~5.2% (PASS!)
fast_shot = mv.estimate_shot_speed_kmh([(1.00, 5.0, 14.0, 2.2), (1.25, 5.0, 6.5, 1.4)], fps=60.0, pos_err_m=0.12)
ok(fast_shot['ok'] is True and 105.0 <= fast_shot['kmh'] <= 112.0 and fast_shot['margin'] <= 0.10, f'valid fast shot failed: {fast_shot}')

# Short 2-frame window at 30 fps has huge timing uncertainty (> 10%) -> REJECTED!
bad_fps_shot = mv.estimate_shot_speed_kmh([(1.00, 5.0, 14.0), (1.06, 5.0, 12.2)], fps=30.0, pos_err_m=0.12)
ok(bad_fps_shot['ok'] is False and bad_fps_shot['why'] == 'margin_above_10pct', f'uncertain shot must be rejected: {bad_fps_shot}')

# 5. Match-stats payload & 6-tile reel card builder obey MAX_MARGIN = 0.10.
engine_stats = {
    'ok': True,
    'in_a_row': {'pair': 0, 'games': 4},
    'breaks': {'by': [3, 1]},
    'on_serve': {'by_server': {'Erik': [18, 24], 'Bo': [10, 20]}},
}
payload = mv.build_match_stats_payload(
    engine_stats=engine_stats,
    longest_rally={'pair': 0, 'duration_s': 24.4, 'margin': 0.03},
    player_distances={
        'Erik': {'distance_m': 1420.0, 'margin': 0.04},
        'FarNoisy': {'distance_m': 1100.0, 'margin': 0.14},  # > 0.10 -> dropped!
    },
    fastest_shots={
        'Erik': fast_shot,
        'Bo': bad_fps_shot,  # > 0.10 -> dropped!
    },
    pair_players={0: ('Erik', 'Max'), 1: ('Bo', 'Kai')},
)
kinds = [r['kind'] for r in payload['stats']]
ok('gamesInRow' in kinds and 'breaks' in kinds and 'longestRally' in kinds and 'distance' in kinds and 'fastestShot' in kinds, f'missing expected stat kinds: {kinds}')
ok(all(r['margin'] <= 0.10 for r in payload['stats']), 'every emitted stat must satisfy margin <= 0.10')
ok(len(payload['dropped']) == 2, f'expected 2 noisy stats dropped, got {payload["dropped"]}')

tiles = mv.build_reel_stats_card(
    payload['stats'],
    player_zones={'Erik': {'net': 48.0, 'no_mans_land': 18.0, 'back': 34.0}},
    team_of={'Erik': 0, 'Max': 0, 'Bo': 1, 'Kai': 1},
)
ok(len(tiles) == 6, f'expected 6 reel card tiles, got {len(tiles)}: {tiles}')
ok(tiles[0][1] == 'Longest rally' and tiles[1][1] == 'Fastest shot' and tiles[2][0] == '1.42 km', f'tile format wrong: {tiles}')
ok(any(t[1] == 'Time at net' and t[0] == '48%' for t in tiles), f'net zone tile missing: {tiles}')

print(f'ok {checks} checks')
