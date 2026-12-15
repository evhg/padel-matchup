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

_test_ball_hit_player()

# AH42 static checks (zero numpy/cv2 required): music.py syncs to serve_t & respects talk_end; wide end_card draws shot_title/sub.
_here = os.path.dirname(os.path.abspath(__file__))
_mus_src = open(os.path.join(_here, 'music.py')).read()
check("d['t0'] <= c['serve_t'] <= d['t1']" in _mus_src, 'music.py must sync to serve_t whenever serve lies in [t0, t1]')
check("max(int(talk_end * SR), i0)" in _mus_src, 'music.py fallback must never start music before talk_end')
_gfx_src = open(os.path.join(_here, 'gfx.py')).read()
_ec_body = _gfx_src.split('def end_card(')[1].split('def _fitw(')[0]
check('shot_title' in _ec_body.split('if shot_bgr is None:')[1].split('return cv2.cvtColor')[0], 'wide end_card must render shot_title/shot_sub even when shot_bgr is None')

print('ok', CHECKS, 'checks')


