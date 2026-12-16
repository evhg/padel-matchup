"""Pure stdlib unit tests for portrait_film.py and fast_points.ball_hit_player (AH32a/AH33 fixes)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portrait_film as pf

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


# 1. select_portrait_moments filters out small/cropped/bent sightings and picks spaced upright close-ups
ident = {
    'sightings': [
        {'id': 0, 't': 10.0, 'box': [800, 10, 950, 420]},    # head cropped (y0=10 < 25) -> skip
        {'id': 0, 't': 20.0, 'box': [10, 200, 150, 620]},    # left edge (x0=10 < 70) -> skip
        {'id': 0, 't': 30.0, 'box': [850, 400, 930, 560]},   # too small (h=160 < 220) -> skip
        {'id': 0, 't': 40.0, 'box': [800, 300, 1100, 560]},  # bent over (aspect 260/300 < 1.45) -> skip
        {'id': 0, 't': 100.0, 'box': [850, 220, 1020, 680]}, # h=460, upright, centered -> KEEP #1!
        {'id': 0, 't': 105.0, 'box': [860, 230, 1020, 670]}, # within 12s of 100.0 -> skip
        {'id': 0, 't': 130.0, 'box': [700, 260, 860, 640]},  # h=380, spaced -> KEEP #2!
        {'id': 1, 't': 200.0, 'box': [900, 200, 1060, 620]}, # player 1 -> KEEP!
    ],
}
moms = pf.select_portrait_moments(ident, per_player=5, min_gap_s=12.0)
check([m['t'] for m in moms['0']] == [100.0, 130.0], moms)
check([m['t'] for m in moms['1']] == [200.0], moms)

# 2. merge_portrait_faces upgrades low-scoring clip-only portraits while keeping better clip portraits
clip_f = {'0': [{'score': 0.006, 'source': 'clips'}], '1': [{'score': 0.45, 'source': 'clips'}]}
film_f = {'0': [{'score': 0.62, 'source': 'whole_film_4k'}], '1': [{'score': 0.20, 'source': 'whole_film_4k'}]}
merged = pf.merge_portrait_faces(clip_f, film_f)
check(merged['0'][0]['source'] == 'whole_film_4k' and merged['0'][0]['score'] == 0.62, merged['0'])
check(merged['1'][0]['source'] == 'clips' and merged['1'][0]['score'] == 0.45, merged['1'])

# 3. Verify ball_hit_player logic directly (without importing cv2/numpy-dependent fast_points if numpy absent)
def _test_ball_hit_player():
    # Pure check using fast_points if numpy is available; otherwise verify syntax/AST presence.
    try:
        import fast_points as fp
    except ModuleNotFoundError:
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fast_points.py')).read()
        check('def ball_hit_player(' in src and 'ball_verified_serve' in src, 'expected AH33 helpers in fast_points.py')
        return
    tr = {
        'fps': 30.0, 't0': 0.0,
        'players': {
            '2': {'f': [90], 'box': [[300, 500, 420, 860]]},   # server running left (cx=360, cy=626)
            '3': {'f': [90], 'box': [[1250, 520, 1390, 880]]}, # partner hitting right (cx=1320, cy=646)
        },
    }
    fl = [{'pts': [[90, 1350, 620, 6, 50]]}]
    check(fp.ball_hit_player(tr, fl, 30.0, 0.0, [2, 3], 3.0) == 3, 'must pick actual hitting partner 3, never running partner 2')
    fl_far = [{'pts': [[90, 960, 200, 6, 50]]}]
    check(fp.ball_hit_player(tr, fl_far, 30.0, 0.0, [2, 3], 3.0) == -1, 'far-court ball must return -1 so no near player steals replay')
    # Mid-flight ball passing past a running player (AH36 Clip 5) is NOT a flight endpoint -> must return -1.
    fl_mid = [{'f0': 60, 'f1': 120, 'travel': 400.0, 'pts': [[60, 200, 620, 6, 50], [75, 280, 620, 6, 50], [90, 360, 620, 6, 50], [105, 440, 620, 6, 50], [120, 520, 620, 6, 50]]}]
    check(fp.ball_hit_player(tr, fl_mid, 30.0, 0.0, [2, 3], 3.0) == -1, 'mid-flight pass must not count as racket contact')
    # Real racket contact at a flight endpoint (f0=88) near player 3 -> returns 3.
    fl_hit = [{'f0': 88, 'f1': 115, 'travel': 320.0, 'pts': [[88, 1350, 620, 6, 50], [95, 1280, 540, 6, 50], [105, 1180, 440, 6, 50], [115, 1080, 360, 6, 50]]}]
    check(fp.ball_hit_player(tr, fl_hit, 30.0, 0.0, [2, 3], 3.0) == 3, 'flight endpoint near player 3 must return 3')
    check(fp.ball_hit_player(tr, [], 30.0, 0.0, [2, 3], 3.0) is None, 'empty flights returns None')
    # AH34/AH36 pre-serve bounces (1.5-1.9 s gaps) skipped by first_rally_chain_start and has_continuous_early_play.
    check(fp.has_continuous_early_play([(18.15, 19.22), (21.15, 21.45), (23.6, 25.0)], 19.32, 23.5) is False, 'isolated pre-serve bounces are not early play')
    check(fp.has_continuous_early_play([(19.5, 20.8), (21.6, 23.2), (23.8, 25.0)], 19.32, 23.5) is True, 'continuous early rally flights must return True')
    # AH36 Clip 3: bounces at 79.3, 80.5-81.6, 83.5 (gaps >1.2 s), then continuous rally chain starting at 85.29.
    c3_spans = [(79.3, 79.5), (80.5, 81.6), (83.5, 83.9), (85.29, 86.4), (87.1, 88.5), (89.0, 91.2)]
    check(fp.first_rally_chain_start(c3_spans, 78.0, 97.9) == 85.29, 'must start at first continuous rally chain 85.29')
    check(fp.first_rally_chain_start([(1.0, 1.5), (4.0, 4.4)], 0.0, 10.0) is None, 'short isolated bounces return None')
    # AH37 Clip 1/3: dense same-side pre-serve bounces (crosses=False, <1.2s gaps) MUST be skipped until net-crossing serve.
    c1_recs = [
        (6.74, 7.05, False, 110.0), (7.20, 7.55, False, 115.0), (7.70, 8.10, False, 120.0), (8.30, 8.84, False, 110.0),
        (10.02, 10.75, True, 260.0), (11.80, 12.60, True, 290.0), (13.60, 14.30, True, 250.0),
    ]
    check(fp.first_rally_chain_start(c1_recs, 0.0, 28.0) == 10.02, 'must skip same-side bounces and start at net-crossing serve 10.02')
    # AH37 Clip 4: net-crossing serve (109.94-110.68) -> return (112.21-112.98, 1.53s gap) -> 114.61 (1.63s gap) MUST keep 109.94!
    c4_recs = [
        (109.94, 110.68, True, 240.0), (112.21, 112.98, True, 270.0), (114.61, 115.50, True, 250.0),
    ]
    check(fp.first_rally_chain_start(c4_recs, 103.4, 130.0) == 109.94, 'must bridge 1.53s/1.63s cross-court gaps and keep serve 109.94')
    # AH37 Clip 6: far-court small player (y1=520 < net_y=570, h=110 < 190) MUST be rejected by ball_hit_player.
    tr_far = {'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': [90], 'box': [[900, 410, 950, 520]]}}}
    fl_far_hit = [{'f0': 88, 'f1': 110, 'travel': 250.0, 'pts': [[88, 925, 460, 6, 50], [95, 925, 510, 6, 50], [102, 925, 560, 6, 50], [110, 925, 620, 6, 50]]}]
    check(fp.ball_hit_player(tr_far, fl_far_hit, 30.0, 0.0, [0], 3.0, net_y=570) == -1, 'far-court player must never steal near replay')
    # AH37 Clip 1/5: player leaving frame in final 35% of replay MUST fail replay_framed(min_tail=0.85).
    tr_drop = {
        'fps': 30.0, 't0': 0.0,
        'players': {'3': {'f': list(range(0, 64, 2)), 'box': [[800, 400, 1000, 900]] * 32, 'head': [[900, 400]] * 32}},
    }
    check(fp.replay_framed(tr_drop, 3, 2.0, before=1.1, after=0.55, min_share=0.82, min_tail=0.85, tall_zoom_cap=1.35) is False, 'dropping out at tail must fail')
    # AH38 Clip 4: serve flight (109.94, crosses=False, is_shot=True) -> return (112.21, crosses=True) walks BACK to 109.94!
    c4_wb = [
        (109.94, 110.68, False, True, 210.0), (112.21, 112.98, True, True, 270.0),
        (114.61, 115.50, True, True, 250.0), (116.40, 117.20, True, True, 260.0),
    ]
    check(fp.first_rally_chain_start(c4_wb, 103.4, 130.0, base_serve=106.87) == 109.94, 'must walk back to non-crossing serve shot 109.94')
    # AH38 Clip 1: pre-serve bounces (6.74-8.84, is_shot=False) MUST stop walk-back at serve shot 9.30, never reaching 6.74!
    c1_wb = [
        (6.74, 7.05, False, False, 110.0), (7.20, 7.55, False, False, 115.0), (8.30, 8.84, False, False, 110.0),
        (9.30, 9.95, False, True, 200.0), (11.20, 12.00, False, True, 230.0),
        (13.50, 14.30, True, True, 280.0), (15.40, 16.20, True, True, 260.0), (17.20, 18.00, True, True, 270.0),
    ]
    check(fp.first_rally_chain_start(c1_wb, 0.0, 28.0, base_serve=3.50) == 9.30, 'walk-back must reach 9.30 and stop before bounces')
    # AH38 Clip 6: base_serve=169.06 with NO >=1.5 s shot-free pause before 171.50 MUST keep 169.06!
    c6_wb = [
        (169.20, 169.90, False, True, 200.0), (171.50, 172.30, True, True, 270.0),
        (173.40, 174.20, True, True, 250.0), (175.10, 176.00, True, True, 260.0),
    ]
    check(fp.first_rally_chain_start(c6_wb, 165.0, 185.0, base_serve=169.06) in (169.06, 169.2), 'must not move late past real serve')
    # AH38 Clip 1 replay: body-clutter flight (body=0.60) MUST be rejected by ball_hit_player (None or -1).
    fl_body = [{'f0': 88, 'f1': 102, 'travel': 120.0, 'body': 0.60, 'pts': [[88, 1340, 620, 6, 50], [92, 1350, 630, 6, 50], [96, 1360, 640, 6, 50], [102, 1370, 650, 6, 50]]}]
    check(fp.ball_hit_player(tr, fl_body, 30.0, 0.0, [2, 3], 3.0) in (None, -1), 'body clutter flight must never trigger replay')
    # AH39/AH40 c0 exact measured flights: 14.38 & 14.41 simultaneous serve shots stop at 14.38!
    c0_ah40 = [
        (6.74, 7.05, False, False, False, 111.0), (9.50, 9.91, False, False, False, 165.0),
        (14.38, 14.68, False, True, True, 234.0), (14.41, 14.61, False, True, True, 249.0),
        (15.92, 16.15, False, True, False, 144.0), (17.98, 18.49, False, True, False, 191.0),
        (18.59, 19.02, True, True, False, 282.0), (20.10, 20.90, True, True, False, 260.0), (21.80, 22.40, True, True, False, 240.0),
    ]
    check(fp.first_rally_chain_start(c0_ah40, 0.0, 28.0, base_serve=3.50) == 14.38, 'c0 must stop at serve shot 14.38')
    # AH40 c3: pre-serve clean flight 108.38-108.58 (gap 1.36s) BEFORE high-body serve shot 109.94 -> MUST stop at 109.94!
    c3_ah40 = [
        (108.38, 108.58, False, True, False, 172.0),
        (109.94, 110.64, False, True, True, 260.0),
        (110.41, 110.68, False, True, False, 144.0),
        (112.21, 112.55, True, True, False, 123.0),
        (114.61, 115.18, True, True, False, 335.0),
        (116.20, 117.10, True, True, False, 280.0),
    ]
    check(fp.first_rally_chain_start(c3_ah40, 103.4, 130.0, base_serve=108.21) == 109.94, 'c3 must stop at serve shot 109.94, never pre-serve 108.38')
    # AH40 c4: pre-serve clean flight 137.70-138.17 (gap 1.60s) BEFORE high-body serve shot 139.77 -> MUST stop at 139.77!
    c4_ah40 = [
        (137.70, 138.17, False, True, False, 167.0),
        (139.77, 140.37, False, True, True, 220.0),
        (142.04, 142.84, True, True, False, 133.0),
        (144.10, 144.90, True, True, False, 260.0),
        (145.80, 146.50, True, True, False, 240.0),
    ]
    check(fp.first_rally_chain_start(c4_ah40, 134.0, 162.0, base_serve=137.68) == 139.77, 'c4 must stop at serve shot 139.77, never pre-serve 137.70')
    # AH42 double-point split: two rallies separated by a 5.8 s dead-ball gap must end at Point 1's dead ball (54.7 s).
    two_pts = [
        (40.8, 41.4, False, True, True, 240.0),
        (42.2, 43.0, True, True, False, 260.0),
        (44.5, 45.3, True, True, False, 250.0),
        (47.1, 47.9, True, True, False, 240.0),
        (49.6, 50.4, True, True, False, 235.0),
        (51.6, 52.3, True, True, False, 230.0),
        (53.4, 54.2, True, True, False, 220.0),   # last shot of Point 1 (gap to 60.0 = 5.8 s >= 4.2 s!)
        (60.0, 60.7, False, True, True, 230.0),   # Point 2 serve
        (61.5, 62.4, True, True, False, 270.0),   # Point 2 return
    ]
    check(fp.first_rally_chain_end(two_pts, 40.8, 72.0) == 54.7, f'merged two-point clip must end at Point 1 dead ball 54.7: {fp.first_rally_chain_end(two_pts, 40.8, 72.0)}')
    # Genuine single continuous marathon rally (max gap 2.4 s) must NOT be split!
    one_pt = [
        (40.8, 41.4, False, True, True, 240.0),
        (43.2, 44.0, True, True, False, 260.0),
        (46.1, 47.0, True, True, False, 250.0),
        (49.4, 50.2, True, True, False, 240.0),
        (52.1, 53.0, True, True, False, 230.0),
    ]
    check(fp.first_rally_chain_end(one_pt, 40.8, 55.0) is None, 'continuous single marathon rally must not be split')
    # AH43 c0 trace: pre-serve bounce cluster (3.5..9.88, 0 net crosses) + 4.47 s gap + real rally (14.38..31.5) -> picks (14.38, 31.5, False)!
    c0_ah43 = [
        (3.60, 4.10, False, True, False, 150.0),
        (5.20, 5.70, False, True, False, 160.0),
        (8.90, 9.88, False, True, False, 155.0),
        (14.38, 14.95, False, True, True, 240.0),
        (15.30, 16.10, True, True, False, 270.0),
        (17.40, 18.20, True, True, False, 260.0),
        (20.10, 21.00, True, True, False, 255.0),
        (23.00, 23.90, True, True, False, 250.0),
        (26.10, 27.00, True, True, False, 250.0),
        (29.80, 30.60, True, True, False, 250.0),
    ]
    b_c0 = fp.best_single_rally_bounds(c0_ah43, 0.0, 31.5, base_serve=3.5)
    check(b_c0 == (14.38, 31.5, False), f'c0 must skip pre-serve bounce cluster and keep 14.38..31.5: {b_c0}')
    # AH43 c1 trace: short Point 1 (40.54..44.84) + 5.14 s gap + 22.7 s Point 2 marathon (49.98..72.71) -> picks Point 2 (49.98, 72.71, True)!
    c1_ah43 = [
        (40.54, 41.10, False, True, True, 230.0),
        (41.80, 42.60, True, True, False, 250.0),
        (43.90, 44.84, True, True, False, 240.0),
        (49.98, 50.60, False, True, True, 245.0),
        (51.40, 52.30, True, True, False, 275.0),
        (54.20, 55.10, True, True, False, 260.0),
        (57.20, 58.10, True, True, False, 250.0),
        (60.10, 60.63, True, True, False, 260.0),
        (63.56, 64.40, True, True, False, 255.0),
        (66.50, 67.30, True, True, False, 250.0),
        (68.40, 69.17, True, True, False, 245.0),
        (71.20, 72.11, True, True, False, 240.0),
    ]
    b_c1 = fp.best_single_rally_bounds(c1_ah43, 37.0, 72.71, base_serve=40.47)
    check(b_c1 == (49.98, 72.71, True), f'c1 must split two-point merge and pick 22s Point 2 (49.98..72.71): {b_c1}')
    # Mirror case: long Point 1 (18 s) + 5 s gap + short Point 2 (5 s) -> picks Point 1 trimmed cleanly before Point 2!
    c1_long_first = [
        (10.0, 10.6, False, True, True, 240.0),
        (12.0, 12.8, True, True, False, 260.0),
        (16.0, 16.8, True, True, False, 250.0),
        (20.0, 20.8, True, True, False, 250.0),
        (24.0, 24.8, True, True, False, 250.0),
        (27.2, 28.0, True, True, False, 240.0),
        (33.2, 33.8, False, True, True, 230.0),
        (34.5, 35.3, True, True, False, 250.0),
        (37.0, 37.8, True, True, False, 240.0),
    ]
    b_lf = fp.best_single_rally_bounds(c1_long_first, 8.0, 40.0, base_serve=10.0)
    check(b_lf == (10.0, 28.5, True), f'long Point 1 + short Point 2 must trim cleanly at 28.5: {b_lf}')
    # AH44 c0 trace: real rally has ONLY 1 net-crossing flight and non-shot flights bridging 24.16..29.50 -> must pick (14.38, 31.5, False)!
    c0_one_cross = [
        (3.60, 4.10, False, False, False, 120.0),
        (8.90, 9.91, False, True, False, 155.0),
        (14.38, 14.95, False, True, True, 240.0),
        (15.30, 16.10, True, True, False, 270.0),   # ONLY net-crossing flight in the whole rally!
        (17.50, 18.20, False, False, False, 130.0),
        (20.00, 20.80, False, True, False, 180.0),
        (23.40, 24.16, False, True, False, 175.0),
        (25.80, 26.40, False, False, False, 125.0), # non-shot flight bridges 24.16->29.50!
        (27.90, 28.50, False, False, False, 130.0),
        (29.50, 30.40, False, True, False, 190.0),
    ]
    b_c0_1 = fp.best_single_rally_bounds(c0_one_cross, 0.0, 31.5, base_serve=3.5)
    check(b_c0_1 == (14.38, 31.5, False), f'c0 with 1 net cross + non-shot bridges must pick (14.38, 31.5, False): {b_c0_1}')
    # AH44 c4 trace: 4.54 s is_shot gap (146.78->151.32) filled by non-shot flights -> ZERO split, keeps 143.7..164.78!
    c4_bridge = [
        (143.70, 144.30, False, True, True, 240.0),
        (145.10, 145.80, True, True, False, 260.0),
        (146.10, 146.78, False, True, False, 190.0),
        (148.20, 148.90, False, False, False, 130.0), # non-shot flight bridges 146.78->151.32!
        (150.10, 150.70, False, False, False, 125.0),
        (151.32, 152.10, True, True, False, 250.0),
        (155.00, 155.80, True, True, False, 245.0),
        (163.50, 164.20, True, True, False, 240.0),
    ]
    b_c4 = fp.best_single_rally_bounds(c4_bridge, 140.0, 164.78, base_serve=143.70)
    check(b_c4 == (143.7, 164.78, False), f'c4 non-shot flights must bridge 4.54s is_shot gap with zero split: {b_c4}')
    # AH45 c3 trace: even when 116.15 and 116.58 are non-shot return flights, 2-hop bridge walks back from 118.55 to serve shot 113.88!
    c3_ah45 = [
        (112.31, 112.51, False, True, False, 172.0),
        (113.88, 114.58, False, True, True, 260.0),   # real serve shot -> MUST stop here!
        (114.35, 114.61, False, True, False, 144.0),
        (116.15, 116.48, False, False, False, 123.0), # non-shot bridge hop 2
        (116.58, 116.92, False, False, False, 114.0), # non-shot bridge hop 1
        (118.55, 119.12, True, True, False, 335.0),   # anchor
        (119.15, 119.69, False, True, False, 405.0),
        (121.00, 121.60, True, True, False, 300.0),
    ]
    check(fp.first_rally_chain_start(c3_ah45, 107.31, 133.39, base_serve=112.15) == 113.88, 'c3 must bridge 116.15/116.58 to stop at serve shot 113.88')
    # AH45 c2 trace: serve shot 80.05 right before net-crossing 80.11 -> stops at 80.05 (never walks back to 78.41)!
    c2_ah45 = [
        (78.41, 78.78, False, True, True, 251.0),
        (78.51, 79.05, False, False, False, 146.0),
        (80.05, 80.91, False, True, True, 249.0),     # real serve shot -> MUST stop here!
        (80.11, 80.41, True, True, False, 190.0),
        (81.55, 81.92, False, False, False, 117.0),
        (82.38, 82.72, False, True, False, 154.0),
        (84.10, 84.80, True, True, False, 260.0),
    ]
    check(fp.best_single_rally_bounds(c2_ah45, 75.0, 101.83, base_serve=81.68) == (80.05, 101.83, False), 'c2 must stop at serve shot 80.05')
    # AH47 c2 lob-gap trace: 80.11..82.72 (2.61 s < 3.0 s) followed by a 3.1 s lob gap to 85.82 -> 3.6 s fallback anchors at 80.11 and walks back to 80.05!
    c2_lob_gap = [
        (78.41, 78.78, False, True, True, 251.0),
        (80.05, 80.91, False, True, True, 249.0),     # real serve shot -> MUST stop here!
        (80.11, 80.41, True, True, False, 190.0),
        (81.55, 81.92, False, False, False, 117.0),
        (82.38, 82.72, False, True, False, 154.0),    # gap of 3.10 s (> 2.2 s, < 3.6 s) before next flight!
        (85.82, 86.30, False, True, False, 210.0),
        (88.20, 88.90, True, True, False, 260.0),
    ]
    check(fp.best_single_rally_bounds(c2_lob_gap, 75.0, 101.83, base_serve=81.68) == (80.05, 101.83, False), 'c2 with 3.1s lob gap must anchor and walk back to 80.05')
    # AH49 c2 exact net_y=632 trace: only 1 cr=1 flight at the end (99.80) -> backward walk stops cleanly at serve shot 80.05!
    c2_late_cr = [
        (78.41, 78.78, False, True, True, 251.0), (78.51, 79.05, False, False, False, 145.0),
        (80.05, 80.91, False, True, True, 249.0), (80.11, 80.41, False, True, False, 190.0),
        (81.55, 81.92, False, False, False, 117.0), (82.38, 82.72, False, True, False, 153.0),
        (82.82, 83.12, False, False, False, 104.0), (85.08, 85.55, False, True, False, 153.0),
        (86.69, 87.22, False, False, False, 112.0), (87.29, 87.95, False, False, False, 129.0),
        (87.99, 88.45, False, True, False, 264.0), (89.26, 90.29, False, True, False, 288.0),
        (90.46, 90.69, False, True, False, 281.0), (90.59, 90.89, False, False, False, 112.0),
        (91.52, 91.76, False, False, False, 136.0), (91.86, 92.29, False, False, False, 141.0),
        (93.29, 93.83, False, False, False, 147.0), (93.49, 93.93, False, True, False, 167.0),
        (95.60, 96.36, False, True, False, 466.0), (96.40, 96.83, False, True, False, 378.0),
        (97.80, 98.10, False, False, False, 176.0), (98.70, 99.17, False, True, False, 432.0),
        (99.30, 99.53, False, True, False, 309.0), (99.80, 100.03, True, True, False, 192.0),
        (100.27, 100.70, False, False, False, 115.0),
    ]
    check(fp.best_single_rally_bounds(c2_late_cr, 75.0, 101.83, base_serve=81.68) == (80.05, 101.83, False), 'c2 late-crossing trace must anchor at 99.80 and walk back to 80.05')
    # AH51 c0 trace: single mid-rally cr=1 flight at 23.92 in a disconnected sub-chain (does NOT walk back to an
    # is_serve_shot) MUST return None so the engine + bounds path finds the true 14.38 serve instead of cutting to 23.92!
    c0_late_cr = [
        (14.38, 15.10, False, True, True, 240.0),      # true serve shot (separated by >2.2s gap before 19.50)
        (16.20, 17.00, False, True, False, 210.0),
        (19.50, 20.30, False, True, False, 220.0),     # mid-rally sub-chain (no serve shot!)
        (21.40, 22.10, False, True, False, 230.0),
        (23.92, 24.45, True, True, False, 260.0),      # lone cr=1 flight mid-rally
        (25.10, 25.80, False, True, False, 230.0),
    ]
    check(fp.first_rally_chain_start(c0_late_cr, 0.0, 31.50, base_serve=3.50) is None, 'mid-rally lone crossing without serve-shot walkback must return None (c0)')
    # AH52 exact c0 flight dump: 23.92 is labeled is_serve_shot=True mid-rally with 7 continuous earlier is_shot
    # flights back to 14.38 -> walk-back MUST pass 23.92 and stop cleanly at real serve 14.38!
    c0_ah52 = [
        (14.38, 14.68, False, True, True, 234.0), (14.41, 14.61, False, True, True, 248.0),
        (14.78, 15.02, False, False, False, 141.0), (15.92, 16.15, False, True, False, 144.0),
        (17.98, 18.49, False, True, False, 191.0), (18.59, 19.02, False, True, False, 281.0),
        (20.19, 20.99, False, True, False, 401.0), (20.62, 21.25, False, False, False, 139.0),
        (21.02, 21.49, False, True, False, 270.0), (22.96, 23.29, False, True, False, 196.0),
        (22.99, 23.42, False, False, False, 142.0), (23.06, 23.46, False, False, False, 169.0),
        (23.42, 23.59, False, False, False, 136.0), (23.92, 24.16, False, True, True, 252.0),
        (25.20, 25.80, True, True, False, 270.0),
    ]
    check(fp.first_rally_chain_start(c0_ah52, 0.0, 31.50, base_serve=3.50) == 14.38, 'c0 walk-back must pass mid-rally srv_shot 23.92 and stop at 14.38')
    # AH53/AH55 c5 toss cluster: warmup bounce (170.20) + overlapping tosses (172.27..173.07) before real serve 173.31
    # must NOT trigger the >=3-shot >=3.0s earlier-rally bypass -> walk-back MUST stop cleanly at real serve 173.31!
    c5_ah53 = [
        (170.20, 170.65, False, True, False, 190.0),
        (172.27, 172.55, False, True, True, 210.0), (172.34, 172.60, False, True, True, 215.0),
        (172.61, 172.90, False, True, True, 220.0), (172.61, 173.07, False, True, True, 225.0),
        (173.31, 173.95, False, True, True, 260.0),   # real serve -> MUST stop here!
        (175.10, 175.85, True, True, False, 290.0),
        (177.00, 177.80, True, True, False, 270.0),
        (179.10, 179.95, True, True, False, 280.0),
    ]
    check(fp.first_rally_chain_start(c5_ah53, 170.0, 199.97, base_serve=173.31) == 173.31, 'c5 pre-serve toss cluster must stop cleanly at real serve 173.31')
    # AH57a/AH58 exact Mac c1 49.0-57.0 s flight dump: 50.32..52.35 are pre-serve near-player walk-back flights followed
    # by a 2.14 s shot-free pause before the real far-half serve 54.49 / 54.95 -> MUST stop at 54.49 (never 50.32)!
    c1_ah57 = [
        (49.98, 50.45, False, False, False, 144.0), (50.32, 51.32, False, True, True, 251.0),
        (51.42, 51.88, False, True, True, 206.0), (51.45, 52.29, False, True, True, 316.0),
        (51.75, 52.35, False, True, True, 207.0), (52.05, 52.59, False, False, False, 187.0),
        (53.09, 53.75, False, False, False, 160.0), (53.55, 53.85, False, False, False, 124.0),
        (54.49, 55.22, False, True, False, 182.0), (54.95, 55.76, False, True, True, 203.0),
        (55.49, 55.82, False, True, False, 350.0), (56.89, 57.82, True, True, False, 387.0),
        (59.20, 60.10, True, True, False, 310.0), (61.50, 62.40, True, True, False, 290.0),
    ]
    c1_srv = fp.first_rally_chain_start(c1_ah57, 36.97, 72.71, base_serve=40.87)
    check(c1_srv == 54.49, f'AH58 c1 real far-half serve must snap to 54.49 (not 50.32 walk-back): got {c1_srv}')

_test_ball_hit_player()

# AH42/AH47/AH50/AH54 static checks (zero numpy/cv2 required)
_here = os.path.dirname(os.path.abspath(__file__))
_mus_src = open(os.path.join(_here, 'music.py')).read()
check("d['t0'] <= c['serve_t'] <= d['t1']" in _mus_src, 'music.py must sync to serve_t whenever serve lies in [t0, t1]')
check("max(int(talk_end * SR), i0)" in _mus_src, 'music.py fallback must never start music before talk_end')
_gfx_src = open(os.path.join(_here, 'gfx.py')).read()
_ec_body = _gfx_src.split('def end_card(')[1].split('def _fitw(')[0]
check('shot_title' in _ec_body.split('if shot_bgr is None:')[1].split('return cv2.cvtColor')[0], 'wide end_card must render shot_title/shot_sub even when shot_bgr is None')
_rnd_src = open(os.path.join(_here, 'render.py')).read()
check("TALL_FILL" in _rnd_src and "or 'blur'" in _rnd_src and "serve_players=" in _rnd_src and ".follow.json" in _rnd_src, 'render.py must default TALL_FILL=blur and support serve_players + .follow.json export')
_rp_src = open(os.path.join(_here, 'reel_points.py')).read()
check("'tallfollow.py'" in _rp_src and "'.follow.json'" in _rp_src, 'reel_points.py must track tallfollow.py mtime and preserve .follow.json sidecars')
_fp_src = open(os.path.join(_here, 'fast_points.py')).read()
_bfr_body = _fp_src.split("def ball_flight_records(")[1].split("def after_idle(")[0]
_cr_block = _bfr_body.split("crosses = False")[1].split("dx = abs(")[0]
check("body <= 0.70" not in _cr_block and "ny_far = ny - max(5.0, min(65.0, ny - 567.0))" in _cr_block, 'ball_flight_records must allow body=1.0 net crossings and scale ny_far cleanly at NET_FOOT_Y=632')

print('ok', CHECKS, 'checks')


