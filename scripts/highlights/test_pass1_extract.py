"""Unit tests for scripts/highlights/pass1_extract.py. usage: python3 -I scripts/highlights/test_pass1_extract.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pass1_extract as pe

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


# 1. classify_box cleanly separates near net/back, far net/back, and off-court spectators.
c_near_net = pe.classify_box([680, 440, 760, 620])   # fy=620 (< 570 + 0.30*510 = 723), h=180 -> near net
c_near_back = pe.classify_box([1120, 620, 1240, 910])  # fy=910 (>= 800), h=290 -> near back (right side)
c_far_net = pe.classify_box([850, 420, 910, 555])    # fy=555 (k=55/70=0.78 >= 0.65), h=135 -> far net
c_far_back = pe.classify_box([780, 420, 825, 515])   # fy=515 (k=15/70=0.21 <= 0.45), h=95 -> far back (camera-left = R)
c_spectator = pe.classify_box([50, 450, 130, 610])   # outside left wall -> None
check(c_near_net['zone'] == 'near' and c_near_net['depth'] == 'net', c_near_net)
check(c_near_back['zone'] == 'near' and c_near_back['depth'] == 'back', c_near_back)
check(c_far_net['zone'] == 'far' and c_far_net['depth'] == 'net', c_far_net)
check(c_far_back['zone'] == 'far' and c_far_back['depth'] == 'back', c_far_back)
check(c_spectator is None, f'spectator must be None: {c_spectator}')

# 2. extract_serve_candidates identifies exact server ID & R/L side, INCLUDING cropped-edge near server via partner!
ident = {
    'pairs': [[0, 1], [2, 3]],
    'sightings': [
        # Rally 1 (t=100.0): Near player 0 serves from Right back, partner 1 at net, far pair 2 & 3 deep back.
        {'t': 99.5, 'id': 0, 'box': [1120, 620, 1240, 910]},
        {'t': 99.5, 'id': 1, 'box': [680, 440, 760, 620]},
        {'t': 99.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 99.5, 'id': 3, 'box': [1050, 420, 1095, 515]},
        # Rally 2 (t=130.0): Near server cropped off bottom! Only near-net partner 1 (on camera-right -> server on L!) + far back 2 & 3 visible.
        {'t': 129.5, 'id': 1, 'box': [1120, 440, 1200, 620]},
        {'t': 129.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 129.5, 'id': 3, 'box': [1050, 420, 1095, 515]},
        # Rally 3 (t=160.0): Far player 2 serves from camera-left (far player's Right box), partner 3 at far net, near 0 & 1 deep back.
        {'t': 159.5, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 159.5, 'id': 3, 'box': [1020, 420, 1080, 555]},
        {'t': 159.5, 'id': 0, 'box': [680, 620, 800, 900]},
        {'t': 159.5, 'id': 1, 'box': [1120, 620, 1240, 900]},
    ],
}
match = {'names': {'0': 'Alex', '1': 'Bo', '2': 'Carl', '3': 'Dan'}}
cands = pe.extract_serve_candidates(
    [{'serve_t': 100.0}, {'serve_t': 130.0}, {'serve_t': 160.0}],
    ident,
    match=match,
)
check(cands[0]['end'] == 'near' and cands[0]['side'] == 'R' and cands[0]['server'] == 'Alex', cands[0])
check(cands[1]['end'] == 'near' and cands[1]['side'] == 'L' and cands[1]['server'] == 'Alex', cands[1])
check(cands[2]['end'] == 'far' and cands[2]['side'] == 'R' and cands[2]['server'] == 'Carl', cands[2])

# 3. extract_after_moves detects pair 0 walking away from net and coming closer together (fist bump) -> +1/+1.
ident_after = {
    'pairs': [[0, 1], [2, 3]],
    'sightings': [
        # At dead ball (t=110.0): pair 0 near net, pair 1 at far back.
        {'t': 110.0, 'id': 0, 'box': [680, 440, 760, 620]},
        {'t': 110.0, 'id': 1, 'box': [1140, 440, 1220, 620]},
        {'t': 110.0, 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': 110.0, 'id': 3, 'box': [1060, 420, 1105, 515]},
        # After dead ball (t=112.5): pair 0 retreats to back AND meets in middle (hand slap), pair 1 walks toward net to fetch ball!
        {'t': 112.5, 'id': 0, 'box': [880, 620, 980, 910]},
        {'t': 112.5, 'id': 1, 'box': [930, 620, 1030, 910]},
        {'t': 112.5, 'id': 2, 'box': [800, 420, 860, 555]},
        {'t': 112.5, 'id': 3, 'box': [1040, 420, 1100, 555]},
    ],
}
am = pe.extract_after_moves([{'serve_t': 100.0, 'dead_t': 110.0}], ident_after)
check(len(am) == 1 and am[0]['away'] == 1 and am[0]['partners'] == 1, am)

# 4. backfill_dead_t fills missing dead_t ONLY from measured rally spans and never invents unmeasured timestamps.
rows = [
    {'serve_t': 100.0, 'dead_t': 112.0},
    {'serve_t': 130.0, 'dead_t': None},   # matches measured rally [129.0, 141.5]
    {'serve_t': 200.0, 'dead_t': None},   # no matching span -> stays None
]
bf = pe.backfill_dead_t(rows, rallies=[[129.0, 141.5], [250.0, 265.0]])
check(bf['filled_dead_t'] == 1 and bf['still_missing_dead_t'] == 1, bf)
check(bf['points'][1]['dead_t'] == 141.5 and bf['points'][1]['dead_t_source'] == 'rally_span', bf['points'][1])
check(bf['points'][2]['dead_t'] is None, 'must not invent dead_t without measured rally')

# smooth_servers: one player serves a whole game, so gaps and lone misreads are repaired inside a set.
def row(t, srv, side=None, st=1, dead=None):
    return {'serve_t': t, 'dead_t': dead if dead is not None else t + 8.0, 'server': srv, 'side': side, 'set': st}
sm = pe.smooth_servers([
    row(100, 'P5', 'R'),                                        # lone misread at the set start (next row differs)
    row(120, 'P0', 'L'), row(140, None), row(160, 'P0', 'L'),   # inner gap between equal servers
    row(180, 'P0', 'R'), row(200, 'P0', 'L'),
    row(240, None), row(255, None),                             # edge run: long rest before 240 -> both open P2
    row(270, 'P2', 'R'), row(290, 'P2', 'L'),
    row(310, 'P1', 'R'),                                        # lone misread between two equal servers
    row(330, 'P2', 'L'), row(350, None),                        # run at the set end takes the server before it
    row(500, 'P3', 'R', st=2),
])
srv = [r['server'] for r in sm['points']]
check(srv[0] == 'P0' and sm['points'][0]['side'] is None, f'lone first row is a misread: {srv}')
check(srv[1:6] == ['P0'] * 5, srv)
check(srv[6:8] == ['P2', 'P2'], f'edge goes at the longest rest: {srv}')
check(srv[10] == 'P2', f'lone misread inside a game is repaired: {srv}')
check(srv[12] == 'P2' and srv[13] == 'P3', f'set-end run takes the server before it, never the next set: {srv}')
check(sm['repaired'] == 2 and sm['filled'] == 4, sm)   # repaired rows are counted once, as repaired
# Same rests everywhere: the Right/Left order of the next game decides (a game starts from the Right).
par = pe.smooth_servers([row(0, 'P0', 'R', dead=8), row(20, None, dead=28), row(40, 'P2', 'L', dead=48)])
check(par['points'][1]['server'] == 'P2', f'next game served from the Left: the gap is its first point: {par}')
par2 = pe.smooth_servers([row(0, 'P0', 'R', dead=8), row(20, None, dead=28), row(40, 'P2', 'R', dead=48)])
check(par2['points'][1]['server'] == 'P0', f'next game served from the Right: the gap ends the game before: {par2}')

# 5. filter_active_court_rallies drops empty-court break rallies while keeping real rallies.
ident_brk = {
    'pairs': [[0, 1], [2, 3]],
    'sightings': [
        # Active rallies around t=100..112 and t=500..512 (need >= 10 sightings total).
        *[{'t': t, 'id': 0, 'box': [700, 620, 790, 860]} for t in (100, 102, 104, 106, 500, 502, 504, 506)],
        *[{'t': t, 'id': 1, 'box': [1150, 620, 1240, 860]} for t in (100, 102, 104, 106, 500, 502, 504, 506)],
        # Empty break at t=300..310 (only 1 walking person).
        {'t': 302.0, 'id': 0, 'box': [700, 620, 790, 860]},
    ],
}
act = pe.filter_active_court_rallies(
    [{'serve_t': 100.0, 'dead_t': 108.0}, {'serve_t': 300.0, 'dead_t': 308.0}, {'serve_t': 500.0, 'dead_t': 508.0}],
    ident_brk,
)
check(act['dropped_empty'] == 1 and len(act['rallies']) == 2 and act['rallies'][0]['serve_t'] == 100.0 and act['rallies'][1]['serve_t'] == 500.0, act)

# 6. decode_set_games recovers exact 9-game 4-player rotation + odd-game END_SWAP boundaries on a noisy 6-3 set
#    even when far servers are mostly missing or misread as P0 (reproducing IMG_7788.MOV failure mode!).
ident_dp = {'pairs': [[0, 1], [2, 3]]}
true_cyc = ['P1', 'P3', 'P0', 'P2']   # A1, B1, A2, B2
dp_rows = []
t_cur = 700.0
for g in range(9):
    # Odd-game end swaps: pair 0 is near in game 0, pair 1 in games 1..2, pair 0 in games 3..4, etc.
    np_g = ((g + 1) // 2) % 2
    true_srv = true_cyc[g % 4]
    n_pts = 5 + (g % 2)   # 5 or 6 points per game
    for k in range(n_pts):
        # Corrupt most far serves (P2/P3) to None or misread 'P0' to prove END_SWAP + rotation DP recovers them!
        if true_srv in ('P2', 'P3'):
            obs = true_srv if k == 2 else ('P0' if k == 0 else None)
        else:
            obs = true_srv if k in (0, 2, 4) else None
        dp_rows.append({
            'serve_t': t_cur,
            'dead_t': t_cur + 7.0,
            'set': 1,
            'server': obs,
            'side': 'RL'[k % 2] if k in (0, 1, 3) else None,
            'near_pair': np_g,
        })
        t_cur += 16.0
    t_cur += 38.0   # inter-game changeover / rest gap

dp_res = pe.decode_set_games(dp_rows, score='6-3', ident=ident_dp, match={'first_server': 1})
check(dp_res['ok'] is True and dp_res['games_decoded'] == 9 and dp_res['cycles'] == [true_cyc], dp_res)
# Verify every single game boundary and every server matches the true 4-player cycle!
dec_games = []
for r in dp_res['points']:
    if not dec_games or r['server'] != dec_games[-1][0]['server']:
        dec_games.append([])
    dec_games[-1].append(r)
check(len(dec_games) == 9, f'expected 9 games, got {len(dec_games)}')
check([g[0]['server'] for g in dec_games] == [true_cyc[i % 4] for i in range(9)], [g[0]['server'] for g in dec_games])
check([len(g) for g in dec_games] == [5 + (i % 2) for i in range(9)], [len(g) for g in dec_games])

# 7. Real pass1_score.py emits near_pair as 'A'/'B' strings (not 0/1 ints); decode_set_games must normalize
#    'A'/'B' so odd-game END_SWAP locks snap every boundary cleanly with 0 mixed-near-pair games.
ab_rows = []
t_ab = 100.0
for g in range(9):
    np_str = 'A' if (((g + 1) // 2) % 2 == 0) else 'B'
    n_pts = 5 if g % 2 == 0 else 6
    for k in range(n_pts):
        ab_rows.append({
            'serve_t': t_ab,
            'dead_t': t_ab + 6.0,
            'set': 1,
            'server': None,
            'near_pair': np_str,
        })
        t_ab += 12.0   # uniform gap (no rest hint) so ONLY 'A'/'B' near_pair drives odd-game locks!
dp_ab = pe.decode_set_games(ab_rows, score='6-3', ident=ident_dp)
check(dp_ab['ok'] is True and dp_ab['games_decoded'] == 9, dp_ab)
ab_games = []
for r in dp_ab['points']:
    if not ab_games or r['dp_game'] != ab_games[-1][0]['dp_game']:
        ab_games.append([])
    ab_games[-1].append(r)
check(len(ab_games) == 9, f'expected 9 games, got {len(ab_games)}')
# Every single decoded regular game must have a pure (non-mixed) near_pair matching the odd-game schedule!
check(all(len({p['near_pair'] for p in gm}) == 1 for gm in ab_games), [[{p['near_pair'] for p in gm} for gm in ab_games]])
check([gm[0]['near_pair'] for gm in ab_games] == ['A' if (((g + 1) // 2) % 2 == 0) else 'B' for g in range(9)], [gm[0]['near_pair'] for gm in ab_games])

# 8. Love game with 1 missed quiet hit (3 observed rallies in Game 1, and 7 rallies across Games 4+5 at one end)
#    stays locked to real END_SWAP boundaries with 0 mixed-near-pair games (impossible when min_reg=4!).
miss_rows = []
t_ms = 100.0
miss_lens = [3, 5, 5, 4, 3, 5, 5, 5, 5]   # Game 1 alone (3 pts at A) & Games 4+5 (7 pts at A) both require L=3!
for g, n_pts in enumerate(miss_lens):
    np_str = 'A' if (((g + 1) // 2) % 2 == 0) else 'B'
    for _ in range(n_pts):
        miss_rows.append({'serve_t': t_ms, 'dead_t': t_ms + 6.0, 'set': 1, 'server': None, 'near_pair': np_str})
        t_ms += 14.0
dp_miss = pe.decode_set_games(miss_rows, score='6-3', ident=ident_dp)
check(dp_miss['ok'] is True and dp_miss['games_decoded'] == 9, dp_miss)
miss_games = []
for r in dp_miss['points']:
    if not miss_games or r['dp_game'] != miss_games[-1][0]['dp_game']:
        miss_games.append([])
    miss_games[-1].append(r)
check(all(len({p['near_pair'] for p in gm}) == 1 for gm in miss_games), [[{p['near_pair'] for p in gm} for gm in miss_games]])
check([gm[0]['near_pair'] for gm in miss_games] == ['A' if (((g + 1) // 2) % 2 == 0) else 'B' for g in range(9)], [gm[0]['near_pair'] for gm in miss_games])
check(len(miss_games[0]) == 3 and len(miss_games[3]) + len(miss_games[4]) == 7, [len(gm) for gm in miss_games])

# 9. detect_match_start: automatically finds warm-up end (short ~6.5s gaps + 68s warm-up block -> >=13s match gaps
#    + clean far-pair formation), and returns 0.0 when a film starts directly in match play (zero Game 1 clipping).
warm_rallies = []
t_w = 184.0
for k in range(16):
    dur = 68.0 if k == 3 else 11.5
    warm_rallies.append({'serve_t': t_w, 'dead_t': t_w + dur})
    t_w += dur + (44.0 if k == 15 else 6.5)
first_match_t = round(t_w, 2)
for k in range(70):
    dur = 12.0 if k % 3 else 20.0
    warm_rallies.append({'serve_t': t_w, 'dead_t': t_w + dur})
    t_w += dur + 13.8
# Ident sightings: noisy far pair during warm-up (< first_match_t), clean far pair (2,3) after first_match_t.
ident_warm = {'pairs': [[0, 1], [2, 3]], 'sightings': []}
for sec in range(200, int(first_match_t) + 180, 2):
    # Near pair at y2=880, far pair at y2=420 (mixed 0+2 in 50% of warmup frames, pure 2+3 after match start).
    ident_warm['sightings'].append({'t': float(sec), 'id': 0, 'box': [700, 620, 780, 880]})
    ident_warm['sightings'].append({'t': float(sec), 'id': 1, 'box': [1120, 620, 1200, 880]})
    far_ids = (0, 2) if (sec < first_match_t and (sec // 2) % 2 == 0) else (2, 3)
    ident_warm['sightings'].append({'t': float(sec), 'id': far_ids[0], 'box': [780, 260, 830, 420]})
    ident_warm['sightings'].append({'t': float(sec), 'id': far_ids[1], 'box': [1050, 260, 1100, 420]})

det_w = pe.detect_match_start(warm_rallies, ident=ident_warm, score='6-3 4-5')
check(det_w['reason'] == 'warmup_transition' and det_w['dropped_warmup'] == 16 and abs(det_w['start_t'] - first_match_t) < 0.1, det_w)

# Film with NO warm-up (starts directly at match cadence ~13.5 s gaps, <= 24 s rallies): must keep start_t = 0.0!
no_warm = []
t_nw = 15.0
for k in range(60):
    dur = 11.0 + (k % 5) * 2.5
    no_warm.append({'serve_t': t_nw, 'dead_t': t_nw + dur})
    t_nw += dur + 13.5
det_nw = pe.detect_match_start(no_warm, score='6-3')
check(det_nw['start_t'] == 0.0 and det_nw['dropped_warmup'] == 0 and det_nw['reason'] == 'no_warmup_signature', det_nw)

# 3 Dec (match5)-style film: steady ~9.9s opening gaps with one 52s rally and ~10.1s later gaps -> MUST NOT clip!
steady_long = []
t_sl = 532.0
for k in range(80):
    dur = 52.0 if k == 5 else 10.0
    gap = 9.9 if k < 21 else 10.1
    steady_long.append({'serve_t': t_sl, 'dead_t': t_sl + dur})
    t_sl += dur + gap
det_sl = pe.detect_match_start(steady_long, score='6-4 6-4')
check(det_sl['start_t'] == 0.0 and det_sl['dropped_warmup'] == 0, f'steady 9.9s->10.1s match must not clip: {det_sl}')

# 14 Dec-style ident transition: far pair stays noisy until 25s AFTER first_match_t, then 100% clean -> still hits exact first_match_t!
ident_late = {'pairs': [[0, 1], [2, 3]], 'sightings': []}
for sec in range(200, int(first_match_t) + 180, 2):
    ident_late['sightings'].append({'t': float(sec), 'id': 0, 'box': [700, 620, 780, 880]})
    ident_late['sightings'].append({'t': float(sec), 'id': 1, 'box': [1120, 620, 1200, 880]})
    far_ids = (0, 2) if (sec < first_match_t + 25.0 and (sec // 2) % 2 == 0) else (2, 3)
    ident_late['sightings'].append({'t': float(sec), 'id': far_ids[0], 'box': [780, 260, 830, 420]})
    ident_late['sightings'].append({'t': float(sec), 'id': far_ids[1], 'box': [1050, 260, 1100, 420]})
det_late = pe.detect_match_start(warm_rallies, ident=ident_late, score='6-3 4-5')
check(det_late['dropped_warmup'] == 16 and abs(det_late['start_t'] - first_match_t) < 0.1, det_late)

# 10. filter_isolated_break_rallies drops a stray hit-around stranded inside a 5.5-min set break (>= 90 s both sides)
#     without touching real opening/closing points of Set 1 or Set 2.
brk_rallies = [
    *[{'serve_t': 2550.0 + i * 20.0, 'dead_t': 2559.0 + i * 20.0} for i in range(6)],   # Set 1 close ..2659
    {'serve_t': 2876.1, 'dead_t': 2888.3},                                               # isolated break tap!
    *[{'serve_t': 2985.3 + i * 20.0, 'dead_t': 2994.0 + i * 20.0} for i in range(6)],   # Set 2 open 2985.3..
]
iso_res = pe.filter_isolated_break_rallies(brk_rallies)
check(iso_res['dropped_isolated'] == 1 and len(iso_res['rallies']) == 12, iso_res)
check(all(abs(r['serve_t'] - 2876.1) > 1.0 for r in iso_res['rallies']), iso_res)

# 11. trim_dead_t_from_hits strips post-point ball-pickup tap chains (+4..15s late dead_t in sensitive3) while
#     preserving genuine mid-rally high lobs (>= 3 rapid hits resuming after a ~3.1s lob).
late_1 = pe.trim_dead_t_from_hits(100.0, 109.2, [100.0, 101.1, 102.3, 103.6, 104.9, 109.2])
check(late_1['last_hit_t'] == 104.9 and late_1['dead_t'] == 105.7 and late_1['trimmed_s'] >= 3.4, late_1)

late_15 = pe.trim_dead_t_from_hits(200.0, 219.5, [200.0, 201.2, 202.5, 203.8, 205.0, 208.6, 209.4, 213.5, 217.3, 219.5])
check(late_15['last_hit_t'] == 205.0 and late_15['dead_t'] == 205.8 and late_15['trimmed_s'] >= 13.5, late_15)

high_lob = pe.trim_dead_t_from_hits(300.0, 310.5, [300.0, 301.1, 302.2, 305.3, 306.4, 307.5, 308.7, 309.9])
check(high_lob['last_hit_t'] == 309.9 and high_lob['trimmed_s'] == 0.0, high_lob)

tr_batch = pe.trim_rallies_dead_t(
    [{'serve_t': 100.0, 'dead_t': 109.2}, {'serve_t': 300.0, 'dead_t': 310.5}],
    [{'t': t} for t in [100.0, 101.1, 102.3, 103.6, 104.9, 109.2, 300.0, 301.1, 302.2, 305.3, 306.4, 307.5, 308.7, 309.9]],
)
check(tr_batch['trimmed'] == 1 and tr_batch['points'][0]['dead_t'] == 105.7 and tr_batch['points'][1]['dead_t'] == 310.5, tr_batch)

# 12. court_crop_4k produces an even-aligned unshrunk 2560x1440 4K crop centered on court.json.
import bench_pointend_helpers as bh
c_def = bh.court_crop_4k()
check(c_def == {'x': 640, 'y': 720, 'w': 2560, 'h': 1440}, c_def)
c_7788 = bh.court_crop_4k({'cx': 1903, 'net_y': 1264})
check(c_7788['w'] == 2560 and c_7788['h'] == 1440 and c_7788['x'] == 622 and c_7788['y'] == 716, c_7788)

# 13. Quadratic long-game guard in decode_set_games prevents dumping 20+ points into a single regular game
#     (reproducing Step AH13a where Set 1 Game 9 absorbed 25 points in the same-end G8+G9 block).
long_rows = []
t_lg = 100.0
lg_lens = [6, 6, 6, 6, 6, 6, 6, 12, 12]   # G8+G9 share near_pair 'A' with 24 points total
for g, n_pts in enumerate(lg_lens):
    np_str = 'A' if (((g + 1) // 2) % 2 == 0) else 'B'
    for k in range(n_pts):
        # Add mild server noise in G8 that used to push 8 points from G8 into G9 when L>12 had only 0.04/pt penalty!
        obs = 'P0' if (g == 7 and k >= 4) else None
        long_rows.append({'serve_t': t_lg, 'dead_t': t_lg + 6.0, 'set': 1, 'server': obs, 'near_pair': np_str})
        t_lg += 14.0
dp_lg = pe.decode_set_games(long_rows, score='6-3', ident=ident_dp)
check(dp_lg['ok'] is True and dp_lg['games_decoded'] == 9, dp_lg)
lg_games = []
for r in dp_lg['points']:
    if not lg_games or r['dp_game'] != lg_games[-1][0]['dp_game']:
        lg_games.append([])
    lg_games[-1].append(r)
check(max(len(gm) for gm in lg_games) <= 15, f'no regular game should absorb 20+ points: {[len(gm) for gm in lg_games]}')

# 14. Same-end 9-point game pair (G4+G5) with server noise never collapses to 3+6 (min 4 points per regular game
#     unless forced by an END_SWAP changeover as in Test #8).
no3_rows = []
t_n3 = 100.0
for g, n_pts in enumerate([6, 6, 6, 4, 5, 6, 6, 6, 6]):
    np_str = 'A' if (((g + 1) // 2) % 2 == 0) else 'B'
    for k in range(n_pts):
        # Corrupt the 4th point of G4 to look like G5's server; -14.0 penalty must keep G4 >= 4!
        obs = 'P3' if (g == 3 and k == 3) else None
        no3_rows.append({'serve_t': t_n3, 'dead_t': t_n3 + 6.0, 'set': 1, 'server': obs, 'near_pair': np_str})
        t_n3 += 14.0
dp_n3 = pe.decode_set_games(no3_rows, score='6-3', ident=ident_dp)
check(dp_n3['ok'] is True and dp_n3['games_decoded'] == 9, dp_n3)
n3_games = []
for r in dp_n3['points']:
    if not n3_games or r['dp_game'] != n3_games[-1][0]['dp_game']:
        n3_games.append([])
    n3_games[-1].append(r)
check(min(len(gm) for gm in n3_games) >= 4, f'same-end noise must never create a 3-point game: {[len(gm) for gm in n3_games]}')

# 15. Trimmed warm-up dead_t (film_plan.js trimTrailingHits) + >=40s break before Game 1 (reproducing Step AH14a's
#     578.1 / 619.7 -> 692.28 regression) must still land on exact Game 1 start, not 2 warm-up rallies early!
trim_warm = []
t_tw = 184.0
for k in range(14):
    trim_warm.append({'serve_t': t_tw, 'dead_t': t_tw + 5.0, 'end': t_tw + 11.5})
    t_tw += 11.5 + 6.5
# Two trailing warm-up rallies with shortened dead_t followed by a 60s break to Game 1 (578.1 / 619.7 -> 692.28 shape).
trim_warm.append({'serve_t': 578.1, 'dead_t': 584.0, 'end': 595.0})
trim_warm.append({'serve_t': 619.7, 'dead_t': 625.0, 'end': 635.0})
t_g1 = 692.28
for k in range(70):
    trim_warm.append({'serve_t': t_g1 + k * 25.0, 'dead_t': t_g1 + k * 25.0 + 11.0, 'end': t_g1 + k * 25.0 + 11.0})
det_tw = pe.detect_match_start(trim_warm, score='6-3 4-5')
check(det_tw['reason'] == 'warmup_transition' and det_tw['dropped_warmup'] == 16 and abs(det_tw['start_t'] - 692.28) < 0.05, det_tw)

# 16. filter_active_court_rallies is glare-safe (keeps near-only active rallies and near-at-net volleys when glare hides
#     far players), drops empty-court adjacent audio, and drops walk-to-net tail-60% handshakes (both halves at net).
ident_np = {'pairs': [[0, 1], [2, 3]], 'sightings': []}
# Real rally 1 (t=100..108): normal rally with near + far visible.
for t in range(100, 109):
    ident_np['sightings'].extend([
        {'t': float(t), 'id': 0, 'box': [700, 620, 780, 900] if t < 103 else [700, 440, 780, 620]},
        {'t': float(t), 'id': 1, 'box': [1120, 440, 1200, 620]},
        {'t': float(t), 'id': 2, 'box': [780, 420, 825, 515]},
        {'t': float(t), 'id': 3, 'box': [1050, 420, 1095, 515]},
    ])
# Real rally 1b (t=150..158): sun glare hides far pair, 2 near players active at net/back -> MUST BE KEPT!
for t in range(150, 159):
    ident_np['sightings'].extend([
        {'t': float(t), 'id': 0, 'box': [700, 440, 780, 620]},   # near net
        {'t': float(t), 'id': 1, 'box': [1120, 440, 1200, 620]}, # near net (near-only volley with far hidden by glare)
    ])
# False rally 2 (t=200..208): empty court (nearby-court audio), only 1 stray frame at t=200 of 1 pair walking off.
ident_np['sightings'].extend([
    {'t': 199.0, 'id': 0, 'box': [700, 620, 780, 900]},
    {'t': 199.0, 'id': 1, 'box': [1120, 620, 1200, 900]},
    {'t': 200.0, 'id': 0, 'box': [700, 620, 780, 900]},
    {'t': 201.0, 'id': 0, 'box': [50, 450, 130, 610]},   # off-court spectator
    {'t': 204.0, 'id': 0, 'box': [50, 450, 130, 610]},
    {'t': 207.0, 'id': 0, 'box': [50, 450, 130, 610]},
])
# False rally 3 (t=400..410): post-match net chat / handshake — players walk forward (t=400..403), then zero back
# players and near-net + far-net (even with a partner classed far-mid) in >=50% of tail frames -> MUST DROP!
for t in range(400, 411):
    if t < 404:
        ident_np['sightings'].extend([
            {'t': float(t), 'id': 0, 'box': [700, 620, 780, 900]},   # near back walking forward
            {'t': float(t), 'id': 1, 'box': [1120, 620, 1200, 900]},
            {'t': float(t), 'id': 2, 'box': [780, 420, 825, 515]},   # far back walking forward
            {'t': float(t), 'id': 3, 'box': [1050, 420, 1095, 515]},
        ])
    else:
        ident_np['sightings'].extend([
            {'t': float(t), 'id': 0, 'box': [700, 440, 780, 620]},   # near net
            {'t': float(t), 'id': 1, 'box': [1120, 440, 1200, 620]}, # near net
            {'t': float(t), 'id': 2, 'box': [850, 420, 910, 555]},   # far net
            {'t': float(t), 'id': 3, 'box': [1020, 420, 1080, 538]}, # far mid (k=38/70=0.54) standing beside net
        ])
act_np = pe.filter_active_court_rallies(
    [
        {'serve_t': 100.0, 'dead_t': 108.0},
        {'serve_t': 150.0, 'dead_t': 158.0},
        {'serve_t': 200.0, 'dead_t': 208.0},
        {'serve_t': 400.0, 'dead_t': 410.0},
    ],
    ident_np,
)
check(
    act_np['dropped_empty'] == 1 and act_np['dropped_net_huddle'] == 1
    and [r['serve_t'] for r in act_np['rallies']] == [100.0, 150.0],
    act_np,
)

# 17. refine_boundaries_with_reads (symmetric game-validity likelihood + short same-end gap penalty):
#     reproduces a same-end pair (G2/G3) where intra-game pauses are 6s and the true changeover is 24s;
#     with 4K point reads present, snaps cleanly to the exact 6+6 legal boundary with 0 decider contradictions!
se_rows = []
t_se = 100.0
# 3-game synthetic set ("2-1" -> G1 at end A [4 pts, A wins], G2 at end B [6 pts, B wins 4-2], G3 at end B [6 pts, A wins 4-2]).
se_spec = [
    ('A', [0, 0, 0, 0], 40.0),          # G1 (4-0 A), 40s end-swap changeover
    ('B', [1, 0, 1, 0, 1, 1], 24.0),    # G2 (4-2 B), 24s same-end changeover
    ('B', [0, 1, 0, 1, 0, 0], 0.0),     # G3 (4-2 A)
]
for np_str, wins, gap_after in se_spec:
    for wi, w in enumerate(wins):
        se_rows.append({
            'serve_t': round(t_se, 2),
            'dead_t': round(t_se + 7.0, 2),
            'set': 1,
            'server': None,
            'near_pair': np_str,
            'winner': w,
            'confidence': 0.85,
            'side': 'RL'[wi % 2] if wi in (0, 2) else None,
        })
        t_se += 7.0 + (gap_after if wi == len(wins) - 1 else 6.0)
ref_res = pe.refine_boundaries_with_reads(se_rows, score='2-1', ident=ident_dp)
check(ref_res['ok'] is True and ref_res['games_decoded'] == 3, ref_res)
ref_games = []
for r in ref_res['points']:
    if not ref_games or r['dp_game'] != ref_games[-1][0]['dp_game']:
        ref_games.append([])
    ref_games[-1].append(r)
check([len(gm) for gm in ref_games] == [4, 6, 6], f'expected exact [4, 6, 6] boundaries: {[len(gm) for gm in ref_games]}')
check(pe._game_excess_cost(ref_games[1]) == 0.0 and pe._game_excess_cost(ref_games[2]) == 0.0, 'clean games must have 0 excess cost')
# Shifted slice (7 pts ending on G3's A-won first point) must carry a clear excess cost > 2.0!
shifted_g2 = se_rows[4:11]
check(pe._game_excess_cost(shifted_g2) >= 2.0, f'shifted 7-pt slice must be penalized: {pe._game_excess_cost(shifted_g2)}')

# 18. Glare-proof near_pose_end + skipped social end swap (reproducing Step AH21 IMG_7788.MOV Set 1 G7/G8/G9):
#     even with ZERO far-court sightings (glare) and players staying at end A for 3 consecutive games
#     (near serve -> far serve -> near serve), extract_serve_candidates + decode_set_games must split all 3 games
#     at exact serve-end transitions instead of smashing them into 2 games!
glare_ident = {'pairs': [[0, 1], [2, 3]], 'sightings': []}
glare_rallies = []
t_g = 100.0
# 5-game set ("3-2"): G1 (A, near, 5), G2 (B, near, 5), G3 (A, near, 8), G4 (A, far, 10), G5 (A, near, 7) -> skipped swap!
glare_spec = [
    ('A', 'near', 5, 45.0),
    ('B', 'near', 5, 45.0),
    ('A', 'near', 8, 20.0),
    ('A', 'far', 10, 37.0),
    ('A', 'near', 7, 0.0),
]
for np_str, pose_e, n_pts, gap_after in glare_spec:
    for pi in range(n_pts):
        glare_rallies.append({'serve_t': round(t_g, 2), 'dead_t': round(t_g + 6.0, 2), 'set': 1, 'near_pair': np_str, 'server': None})
        # ONLY near-half sightings (far half 100% hidden by outdoor glare!)
        if pose_e == 'near':
            glare_ident['sightings'].extend([
                {'t': round(t_g - 1.0, 2), 'id': 0, 'box': [1120, 620, 1240, 910]},  # near back (server)
                {'t': round(t_g - 1.0, 2), 'id': 1, 'box': [680, 440, 760, 620]},    # near net (partner)
            ])
        else:
            glare_ident['sightings'].extend([
                {'t': round(t_g - 1.0, 2), 'id': 0, 'box': [700, 620, 800, 910]},    # near back (receiver 1)
                {'t': round(t_g - 1.0, 2), 'id': 1, 'box': [1120, 620, 1220, 910]},  # near back (receiver 2)
            ])
        t_g += 6.0 + (gap_after if pi == n_pts - 1 else 10.0)
glare_cands = pe.extract_serve_candidates(glare_rallies, glare_ident)
check(len(glare_cands) == 35 and all(c['near_pose_end'] in ('near', 'far') for c in glare_cands), glare_cands[:3])
dp_glare = pe.decode_set_games(glare_rallies, score='3-2', ident=glare_ident, serve_cands=glare_cands)
check(dp_glare['ok'] is True and dp_glare['games_decoded'] == 5, dp_glare)
g_lens = []
for r in dp_glare['points']:
    if not g_lens or r['dp_game'] != g_lens[-1][0]:
        g_lens.append([r['dp_game'], 0])
    g_lens[-1][1] += 1
check([cnt for _, cnt in g_lens] == [5, 5, 8, 10, 7], f'expected exact [5, 5, 8, 10, 7] across skipped social swap: {g_lens}')
# Regression guard (Step AH22): far serve with 2 near receivers at mid/back at st-2.0, plus a post-return rush to net
# at st+0.1 (or a lone single near-net box), must stay 'far' (never falsely labeled 'near')!
far_rush_ident = {'pairs': [[0, 1], [2, 3]], 'sightings': [
    {'t': 498.0, 'id': 0, 'box': [700, 560, 790, 760]},   # near mid (fy=760)
    {'t': 498.0, 'id': 1, 'box': [1120, 560, 1210, 760]}, # near mid (fy=760) -> both deep/mid, 0 at net -> FAR!
    {'t': 499.0, 'id': 1, 'box': [1120, 440, 1200, 620]}, # single near-net box flicker (len < 2 -> ignored!)
    {'t': 500.1, 'id': 0, 'box': [700, 620, 790, 900]},   # post-return rush at st+0.1 (outside [st-3.5, st-0.2]!)
    {'t': 500.1, 'id': 1, 'box': [1120, 440, 1200, 620]},
]}
fr_cand = pe.extract_serve_candidates([{'serve_t': 500.0}], far_rush_ident)[0]
check(fr_cand['near_pose_end'] == 'far', f'far serve with post-return rush must stay far: {fr_cand}')

# 19. Step AH23c Set 2 ground-truth regression:
#     (a) Far serve with 1 near receiver cropped at side glass (only 1 near-back box visible, 0 at net) -> 'far'!
#     (b) 9-game Set 2 with skipped G1 swap, 3-seen-point G5 right before 260s drinks-break end change, and 24s G8->G9
#         split decodes to exact [7, 5, 6, 9, 3, 7, 7, 11, 8] without merging G4+G5 onto an even end-swap!
crop_far_ident = {'pairs': [[0, 1], [2, 3]], 'sightings': [
    {'t': 598.5, 'id': 0, 'box': [700, 620, 790, 900]},   # only 1 near-back receiver visible (partner cropped at side glass)
]}
cf_cand = pe.extract_serve_candidates([{'serve_t': 600.0}], crop_far_ident)[0]
check(cf_cand['near_pose_end'] == 'far', f'cropped single near-back receiver must be far: {cf_cand}')

s2_spec = [
    ('B', 'near', 7, 21.5),   # G1 (B near, B serves; skipped swap after G1!)
    ('B', 'far',  5, 17.3),   # G2 (B near, A serves)
    ('B', 'near', 6, 66.0),   # G3 (B near, B serves; END CHANGE after G3)
    ('A', 'near', 9, 19.0),   # G4 (A near, A serves)
    ('A', 'far',  3, 260.0),  # G5 (A near, B serves; 3 seen pts before drinks break 1 + END CHANGE!)
    ('B', 'far',  7, 15.0),   # G6 (B near, A serves)
    ('B', 'near', 7, 260.0),  # G7 (B near, B serves; drinks break 2 + END CHANGE!)
    ('A', 'near', 11, 24.2),  # G8 (A near, A serves; 24.2s gap before G9)
    ('A', 'far',  8, 0.0),    # G9 (A near, B serves)
]
s2_rows = []
t_s2 = 2985.0
for np_str, pe_val, n_pts, gap_after in s2_spec:
    for pi in range(n_pts):
        s2_rows.append({'serve_t': round(t_s2, 2), 'dead_t': round(t_s2 + 6.0, 2), 'set': 1, 'near_pair': np_str, 'near_pose_end': pe_val, 'server': None})
        t_s2 += 6.0 + (gap_after if pi == n_pts - 1 else 10.0)
dp_s2 = pe.decode_set_games(s2_rows, score='4-5', ident=ident_dp)
check(dp_s2['ok'] is True and dp_s2['games_decoded'] == 9, dp_s2)
s2_lens = []
for r in dp_s2['points']:
    if not s2_lens or r['dp_game'] != s2_lens[-1][0]:
        s2_lens.append([r['dp_game'], 0])
    s2_lens[-1][1] += 1
check([cnt for _, cnt in s2_lens] == [7, 5, 6, 9, 3, 7, 7, 11, 8], f'expected exact AH23c Set 2 game lengths: {s2_lens}')

# 20. ensure_scorable_boundaries repairs a set where dropping a no_play point shrank a 3-pt game to 2 pts
#     (Step AH24 pass-1 failure mode) while returning untouched rows when every game already has >= 3 pts.
ok_chk = pe.ensure_scorable_boundaries(dp_s2['points'], score='4-5', ident=ident_dp)
check(ok_chk['repaired'] is False and ok_chk['reason'] == 'already_scorable', ok_chk)
# Drop 1 point from the 3-point G5 -> G5 shrinks to 2 pts -> ensure_scorable_boundaries must repair it!
broken_s2 = [dict(r) for r in dp_s2['points'] if not (r['dp_game'] == 5 and r['serve_t'] == dp_s2['points'][27]['serve_t'])]
rep_chk = pe.ensure_scorable_boundaries(broken_s2, score='4-5', ident=ident_dp)
check(rep_chk['repaired'] is True and rep_chk['reason'] == 'refined_after_drop', rep_chk)
rep_runs = []
for r in rep_chk['points']:
    if not rep_runs or rep_runs[-1][0] != r['server']:
        rep_runs.append([r['server'], 0])
    rep_runs[-1][1] += 1
check(len(rep_runs) == 9 and min(c for _, c in rep_runs) >= 3, rep_runs)

# 21. Step AH26a drinks-break + exact-border end-swap regression:
#     A 3-seen-point game (G5) followed by a 259 s drinks break + near_pair flip (A->B) at G6 start must NEVER
#     swallow the first point after the drinks break (even when the second point of G6 sits 5.4 s later and noisy
#     side labels are present under use_reads=True).
s2_break_rows = []
t_bk = 3546.0
# 4-game mini-set ("2-2"): G1 (A, near, 4), G2 (A, far, 3, then 259.1 s drinks break + end change A->B!),
# G3 (B, far, 6, with 5.4 s gap between pts 0 and 1), G4 (B, near, 5).
bk_spec = [
    ('A', 'near', 4, [10, 10, 10, 19.0]),
    ('A', 'far',  3, [9, 9, 259.1]),
    ('B', 'far',  6, [5.4, 11, 13, 9, 12, 19.0]),
    ('B', 'near', 5, [8, 12, 10, 9, 0.0]),
]
for g_i, (np_s, pe_v, cnt, gaps) in enumerate(bk_spec):
    for pi in range(cnt):
        w_val = 'A' if (g_i in (0, 2) and pi < 4) else 'B'
        s2_break_rows.append({
            'serve_t': round(t_bk, 2),
            'dead_t': round(t_bk + 6.0, 2),
            'set': 1,
            'near_pair': np_s,
            'near_pose_end': None if (g_i == 2 and pi == 0) else pe_v,
            'side': 'L',  # intentionally noisy side labels to verify no double-count in read_excess_cache
            'server': None,
            'winner': w_val,
            'confidence': 0.78 if w_val else None,
        })
        t_bk += 6.0 + gaps[pi]
dp_bk = pe.refine_boundaries_with_reads(s2_break_rows, score='2-2', ident=ident_dp)
check(dp_bk['ok'] is True and dp_bk['games_decoded'] == 4, dp_bk)
bk_lens = []
for r in dp_bk['points']:
    if not bk_lens or r['dp_game'] != bk_lens[-1][0]:
        bk_lens.append([r['dp_game'], 0])
    bk_lens[-1][1] += 1
check([c for _, c in bk_lens] == [4, 3, 6, 5], f'drinks-break + end-change must never be swallowed into 3-pt game: {bk_lens}')

print('ok', CHECKS, 'checks')


