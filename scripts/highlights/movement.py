"""Steps 3, 7 & 8: Court homography, player movement stats, near-side shot speed, and honest reel stat cards.

Implements deterministic court-coordinate math and match-stat card assembly (ROADMAP.md item 5):
  1. 2D projective homography (`fit_homography`, `project_point`, `homography_rmse_m`):
     Maps 4K image pixel coordinates `(u, v)` onto FIP official padel court metres
     (`x in [0, 10]`, `y in [0, 20]`, net at `y = 10.0`, service lines at `3.05 m` and `16.95 m`).
  2. Smoothed player movement stats (`smooth_track`, `player_movement_stats`):
     Rejects teleport glitches (`> 9.5 m/s`), damps pixel-jitter inflation with 3-point smoothing,
     measures active-rally distance run (m), tactical zone shares (`net`, `no_mans_land`, `back`),
     peak burst speed, quickest split-step reaction time, and honest relative uncertainty `margin`.
  3. Near-side shot speed (`estimate_shot_speed_kmh`):
     Linear velocity fit with propagated timing (`0.5 / fps`) and spatial uncertainty; enforces the
     owner's 10% honesty gate (`MAX_MARGIN = 0.10`, `20-250 km/h`, matching `src/lib/domain/matchStatKinds.ts`).
  4. Stats payload & reel card builders (`build_match_stats_payload`, `build_reel_stats_card`):
     Emits validated `/api/admin/match-stats` rows and 6-tile `cards.py` `stats_grid` rows, dropping
     any stat whose uncertainty exceeds `MAX_MARGIN = 0.10`.

Pure Python, standard library only.
"""
import math

# Official FIP padel court geometry (metres).
COURT_W_M = 10.0
COURT_L_M = 20.0
NET_Y_M = 10.0
SERVICE_FROM_NET_M = 6.95
FAR_SERVICE_Y_M = NET_Y_M - SERVICE_FROM_NET_M    # 3.05 m from far back glass
NEAR_SERVICE_Y_M = NET_Y_M + SERVICE_FROM_NET_M   # 16.95 m from far back glass

# Tactical zones (distance from net in metres).
NET_ZONE_MAX_M = 3.2
NO_MANS_LAND_MAX_M = 6.2

# Honesty & physics bounds (kept in sync with src/lib/domain/matchStatKinds.ts).
MAX_MARGIN = 0.10
MAX_SPRINT_MS = 9.5        # padel sprint ceiling; jumps faster than this are tracker glitches
MIN_SHOT_KMH = 20.0
MAX_SHOT_KMH = 250.0
MIN_DISTANCE_M = 100.0
MAX_DISTANCE_M = 20000.0


def _solve_linear(A, b):
    """Solve n x n linear system A x = b via Gaussian elimination with partial pivoting. Pure."""
    n = len(b)
    M = [list(map(float, A[i])) + [float(b[i])] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise ValueError('singular homography correspondences')
        if piv != col:
            M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= div
        for r in range(n):
            if r == col:
                continue
            fac = M[r][col]
            if fac != 0.0:
                for j in range(col, n + 1):
                    M[r][j] -= fac * M[col][j]
    return [M[i][n] for i in range(n)]


def fit_homography(src_pts, dst_pts):
    """Fit 3x3 projective homography H mapping image (u, v) -> court (x, y) from >= 4 correspondences.

    Uses normalized Direct Linear Transform (exact for 4 points, least-squares normal equations for > 4).
    Returns 3x3 list of floats with H[2][2] == 1.0. Pure.
    """
    if len(src_pts) != len(dst_pts) or len(src_pts) < 4:
        raise ValueError('need at least 4 matched point pairs')

    rows = []
    rhs = []
    for (u, v), (x, y) in zip(src_pts, dst_pts):
        u, v, x, y = float(u), float(v), float(x), float(y)
        rows.append([u, v, 1.0, 0.0, 0.0, 0.0, -x * u, -x * v])
        rhs.append(x)
        rows.append([0.0, 0.0, 0.0, u, v, 1.0, -y * u, -y * v])
        rhs.append(y)

    # Normal equations (A^T A) h = A^T b (works cleanly for both 4 exact points and > 4 overdetermined points).
    ata = [[0.0] * 8 for _ in range(8)]
    atb = [0.0] * 8
    for r, val in zip(rows, rhs):
        for i in range(8):
            atb[i] += r[i] * val
            for j in range(8):
                ata[i][j] += r[i] * r[j]
    h = _solve_linear(ata, atb)
    return [
        [h[0], h[1], h[2]],
        [h[3], h[4], h[5]],
        [h[6], h[7], 1.0],
    ]


def project_point(H, u, v):
    """Project image pixel (u, v) through 3x3 homography H to court (x_m, y_m). Pure."""
    u, v = float(u), float(v)
    w = H[2][0] * u + H[2][1] * v + H[2][2]
    if abs(w) < 1e-12:
        raise ValueError('point lies on horizon')
    x = (H[0][0] * u + H[0][1] * v + H[0][2]) / w
    y = (H[1][0] * u + H[1][1] * v + H[1][2]) / w
    return (x, y)


def homography_rmse_m(H, src_pts, dst_pts):
    """Root-mean-square reprojection error in court metres across correspondences. Pure."""
    if not src_pts:
        return 0.0
    sq = 0.0
    for (u, v), (x, y) in zip(src_pts, dst_pts):
        px, py = project_point(H, u, v)
        sq += (px - x) ** 2 + (py - y) ** 2
    return round(math.sqrt(sq / len(src_pts)), 4)


def court_zone(y_m):
    """Classify a court y-coordinate (0..20 m, net at 10 m) into 'net', 'no_mans_land', or 'back'. Pure."""
    d_net = abs(float(y_m) - NET_Y_M)
    if d_net <= NET_ZONE_MAX_M:
        return 'net'
    if d_net <= NO_MANS_LAND_MAX_M:
        return 'no_mans_land'
    return 'back'


def smooth_track(samples, max_speed_ms=MAX_SPRINT_MS):
    """Remove tracker teleport glitches and apply 3-point smoothing on [(t, x_m, y_m), ...]. Pure."""
    pts = sorted(((float(t), float(x), float(y)) for t, x, y in samples), key=lambda p: p[0])
    if len(pts) <= 2:
        return pts

    # 1. Glitch filter: drop impossible teleports (> max_speed_ms).
    clean = [pts[0]]
    for t, x, y in pts[1:]:
        dt = t - clean[-1][0]
        if dt <= 1e-6:
            continue
        dist = math.hypot(x - clean[-1][1], y - clean[-1][2])
        if dist / dt <= float(max_speed_ms):
            clean.append((t, x, y))

    if len(clean) <= 2:
        return clean

    # 2. 3-point weighted moving average (0.25, 0.50, 0.25) preserving endpoints.
    out = [clean[0]]
    for i in range(1, len(clean) - 1):
        t0, x0, y0 = clean[i - 1]
        t1, x1, y1 = clean[i]
        t2, x2, y2 = clean[i + 1]
        # Only smooth across contiguous rally samples (<= 0.5 s gap).
        if (t1 - t0) <= 0.5 and (t2 - t1) <= 0.5:
            sx = 0.25 * x0 + 0.50 * x1 + 0.25 * x2
            sy = 0.25 * y0 + 0.50 * y1 + 0.25 * y2
            out.append((t1, sx, sy))
        else:
            out.append((t1, x1, y1))
    out.append(clean[-1])
    return out


def player_movement_stats(rally_tracks, rmse_m=0.15, opponent_hit_times=None):
    """Compute active-rally movement stats across one or more rally tracks for a player.

    `rally_tracks`: list of rallies, each a list of `(t, x_m, y_m)` samples.
    `rmse_m`: court homography calibration error in metres (contributes to distance margin).
    `opponent_hit_times`: optional list of opponent impact timestamps (s) for split-step reaction time.
    Pure.
    """
    total_dist = 0.0
    raw_dist = 0.0
    active_time = 0.0
    zone_time = {'net': 0.0, 'no_mans_land': 0.0, 'back': 0.0}
    peak_speed = 0.0
    reaction_times = []
    hit_ts = sorted(float(h) for h in (opponent_hit_times or []))

    for raw_rally in rally_tracks or []:
        if len(raw_rally) < 2:
            continue
        raw_sorted = sorted(((float(t), float(x), float(y)) for t, x, y in raw_rally), key=lambda p: p[0])
        for (t0, x0, y0), (t1, x1, y1) in zip(raw_sorted, raw_sorted[1:]):
            dt = t1 - t0
            if 1e-6 < dt <= 0.5:
                step = math.hypot(x1 - x0, y1 - y0)
                if step / dt <= MAX_SPRINT_MS:
                    raw_dist += step

        sm = smooth_track(raw_sorted)
        speeds = []
        for (t0, x0, y0), (t1, x1, y1) in zip(sm, sm[1:]):
            dt = t1 - t0
            if dt <= 1e-6 or dt > 0.5:
                continue
            step = math.hypot(x1 - x0, y1 - y0)
            spd = step / dt
            total_dist += step
            active_time += dt
            zone_time[court_zone(0.5 * (y0 + y1))] += dt
            if spd > peak_speed:
                peak_speed = spd
            speeds.append((t1, spd))

        # Quickest split-step / first-step reaction after an opponent hit (0.08..0.85 s window).
        if hit_ts and len(speeds) >= 2:
            for ht in hit_ts:
                if not (sm[0][0] <= ht <= sm[-1][0]):
                    continue
                for idx in range(1, len(speeds)):
                    t_prev, s_prev = speeds[idx - 1]
                    t_cur, s_cur = speeds[idx]
                    if t_cur < ht + 0.08 or t_cur > ht + 0.85:
                        continue
                    accel = (s_cur - s_prev) / max(1e-3, t_cur - t_prev)
                    if accel >= 1.8 and s_cur >= 1.2:
                        reaction_times.append(round(t_cur - ht, 3))
                        break

    # Relative uncertainty margin: homography scale error + residual jitter difference.
    cal_err = min(0.15, float(rmse_m) / 5.0)   # 0.15 m RMSE -> 3% base margin; 0.60 m RMSE -> 12% (> 10%!)
    jitter_err = 0.0
    if raw_dist > 1.0 and total_dist > 1.0:
        jitter_err = min(0.10, abs(raw_dist - total_dist) / total_dist * 0.25)
    margin = round(cal_err + jitter_err, 3)

    zones_pct = {
        k: round((v / active_time) * 100.0, 1) if active_time > 0 else 0.0
        for k, v in zone_time.items()
    }
    return {
        'distance_m': round(total_dist, 1),
        'active_time_s': round(active_time, 1),
        'margin': margin,
        'within_honesty_gate': margin <= MAX_MARGIN,
        'zones_pct': zones_pct,
        'peak_speed_ms': round(peak_speed, 2),
        'quickest_reaction_s': min(reaction_times) if reaction_times else None,
    }


def estimate_shot_speed_kmh(ball_samples, fps=60.0, pos_err_m=0.12):
    """Estimate near-side shot speed (km/h) with propagated timing & spatial uncertainty.

    `ball_samples`: list of `(t, x_m, y_m)` or `(t, x_m, y_m, z_m)` immediately after impact.
    Returns dict with `kmh`, `margin`, `ok` (True iff 20..250 km/h and margin <= 0.10). Pure.
    """
    pts = sorted(ball_samples or [], key=lambda p: float(p[0]))
    if len(pts) < 2:
        return {'ok': False, 'kmh': None, 'margin': None, 'why': 'too_few_samples'}

    p0, p1 = pts[0], pts[-1]
    t0, t1 = float(p0[0]), float(p1[0])
    dt = t1 - t0
    if dt < 0.04 or dt > 0.60:
        return {'ok': False, 'kmh': None, 'margin': None, 'why': 'bad_window'}

    dx = float(p1[1]) - float(p0[1])
    dy = float(p1[2]) - float(p0[2])
    dz = (float(p1[3]) - float(p0[3])) if len(p0) >= 4 and len(p1) >= 4 else 0.0
    dist_m = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist_m < 0.5:
        return {'ok': False, 'kmh': None, 'margin': None, 'why': 'too_short'}

    speed_ms = dist_m / dt
    kmh = round(speed_ms * 3.6, 1)

    # Propagated relative uncertainty from +/-0.5 frame timing error and +/-pos_err_m spatial error.
    dt_err = 0.5 / max(1.0, float(fps))
    rel_t = (math.sqrt(2.0) * dt_err) / dt
    rel_d = (math.sqrt(2.0) * float(pos_err_m)) / dist_m
    margin = round(math.hypot(rel_t, rel_d), 3)

    if kmh < MIN_SHOT_KMH or kmh > MAX_SHOT_KMH:
        return {'ok': False, 'kmh': kmh, 'margin': margin, 'why': 'out_of_range'}
    if margin > MAX_MARGIN:
        return {'ok': False, 'kmh': kmh, 'margin': margin, 'why': 'margin_above_10pct'}
    return {'ok': True, 'kmh': kmh, 'margin': margin, 'why': None}


def build_match_stats_payload(
    engine_stats=None,
    longest_rally=None,
    player_distances=None,
    fastest_shots=None,
    pair_players=None,
):
    """Assemble validated `/api/admin/match-stats` stat rows enforcing `MAX_MARGIN = 0.10`.

    `pair_players`: dict `{0: (p0_name, p1_name), 1: (p2_name, p3_name)}` for pair stats.
    Returns `{'stats': [...], 'dropped': [...]}` ready for `/api/admin/match-stats`. Pure.
    """
    rows = []
    dropped = []
    pairs = pair_players or {}

    # 1. Pair stats from score_engine / stats.py (exact counts -> margin 0.0).
    if engine_stats and engine_stats.get('ok'):
        ir = engine_stats.get('in_a_row') or {}
        games_run = int(ir.get('games') or 0)
        if ir.get('pair') in pairs and 2 <= games_run <= 24:
            a, b = pairs[ir['pair']]
            rows.append({'kind': 'gamesInRow', 'player': a, 'partner': b, 'value': games_run, 'margin': 0.0})

        br = (engine_stats.get('breaks') or {}).get('by') or []
        for idx, count in enumerate(br):
            c_int = int(count)
            if idx in pairs and 1 <= c_int <= 40:
                a, b = pairs[idx]
                rows.append({'kind': 'breaks', 'player': a, 'partner': b, 'value': c_int, 'margin': 0.0})

        on_serve = (engine_stats.get('on_serve') or {}).get('by_server') or {}
        for name, (won, total) in on_serve.items():
            if name and total >= 4:
                pct = max(0.0, min(100.0, round((won / total) * 100.0, 1)))
                rows.append({'kind': 'servePointsWon', 'player': name, 'value': pct, 'margin': 0.0})

    # 2. Longest rally (pair stat, 3..600 s).
    if longest_rally and 3.0 <= float(longest_rally.get('duration_s') or 0.0) <= 600.0 and longest_rally.get('pair') in pairs:
        a, b = pairs[longest_rally['pair']]
        margin = float(longest_rally.get('margin') if longest_rally.get('margin') is not None else 0.02)
        if margin <= MAX_MARGIN:
            rows.append({'kind': 'longestRally', 'player': a, 'partner': b, 'value': round(float(longest_rally['duration_s']), 1), 'margin': round(margin, 2)})
        else:
            dropped.append({'kind': 'longestRally', 'why': 'margin_above_10pct'})

    # 3. Player distance run (individual stat, 100..20000 m, margin <= 0.10).
    for name, st in (player_distances or {}).items():
        d = float(st.get('distance_m') or 0.0)
        m = float(st.get('margin') if st.get('margin') is not None else 1.0)
        if m > MAX_MARGIN:
            dropped.append({'kind': 'distance', 'player': name, 'why': 'margin_above_10pct'})
        elif MIN_DISTANCE_M <= d <= MAX_DISTANCE_M:
            rows.append({'kind': 'distance', 'player': name, 'value': round(d, 1), 'margin': round(m, 2)})

    # 4. Fastest shot (individual stat, 20..250 km/h, margin <= 0.10).
    for name, sh in (fastest_shots or {}).items():
        if sh.get('ok') and sh.get('kmh') is not None and MIN_SHOT_KMH <= float(sh['kmh']) <= MAX_SHOT_KMH and float(sh.get('margin') or 0.0) <= MAX_MARGIN:
            rows.append({'kind': 'fastestShot', 'player': name, 'value': round(float(sh['kmh']), 1), 'margin': round(float(sh['margin']), 2)})
        else:
            dropped.append({'kind': 'fastestShot', 'player': name, 'why': sh.get('why') or 'rejected'})

    return {'stats': rows[:60], 'dropped': dropped}


def build_reel_stats_card(payload_rows, player_zones=None, team_of=None, pair_labels=None):
    """Build up to 6 tiles for `cards.py` `stats_grid` from validated stat rows + tactical zones. Pure."""
    team_map = team_of or {}
    tiles = []

    def _pair_name(r):
        return f"{r['player']} & {r['partner']}" if r.get('partner') else r['player']

    by_kind = {}
    for r in payload_rows:
        by_kind.setdefault(r['kind'], []).append(r)

    if 'longestRally' in by_kind:
        top = max(by_kind['longestRally'], key=lambda r: r['value'])
        tiles.append((f"{int(round(top['value']))}s", 'Longest rally', _pair_name(top), team_map.get(top['player'])))

    if 'fastestShot' in by_kind:
        top = max(by_kind['fastestShot'], key=lambda r: r['value'])
        tiles.append((f"{int(round(top['value']))} km/h", 'Fastest shot', top['player'], team_map.get(top['player'])))

    if 'distance' in by_kind:
        top = max(by_kind['distance'], key=lambda r: r['value'])
        km = top['value'] / 1000.0
        val_str = f"{km:.2f} km" if km >= 1.0 else f"{int(round(top['value']))} m"
        tiles.append((val_str, 'Distance run', top['player'], team_map.get(top['player'])))

    if 'gamesInRow' in by_kind:
        top = max(by_kind['gamesInRow'], key=lambda r: r['value'])
        tiles.append((str(int(top['value'])), 'Games in a row', _pair_name(top), team_map.get(top['player'])))

    if 'breaks' in by_kind:
        top = max(by_kind['breaks'], key=lambda r: r['value'])
        tiles.append((str(int(top['value'])), 'Breaks of serve', _pair_name(top), team_map.get(top['player'])))

    if player_zones:
        # Highlight highest net-zone presence (or lowest no-man's-land time) if room remains.
        best_net = max(player_zones.items(), key=lambda kv: kv[1].get('net', 0.0))
        if best_net[1].get('net', 0.0) > 0:
            tiles.append((f"{int(round(best_net[1]['net']))}%", 'Time at net', best_net[0], team_map.get(best_net[0])))

    if 'servePointsWon' in by_kind and len(tiles) < 6:
        top = max(by_kind['servePointsWon'], key=lambda r: r['value'])
        tiles.append((f"{int(round(top['value']))}%", 'Serve pts won', top['player'], team_map.get(top['player'])))

    return tiles[:6]
