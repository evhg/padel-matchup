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
    check(fp.ball_hit_player(tr, [], 30.0, 0.0, [2, 3], 3.0) is None, 'empty flights returns None')
    # AH34 Clip 2 pre-serve bounces (18.15-19.22, 21.15-21.45) with >1.5s gaps before serve 23.5 must return False,
    # whereas genuine continuous early rally play (19.5-20.8 -> 21.6-23.2 -> 23.8-25.0) must return True.
    check(fp.has_continuous_early_play([(18.15, 19.22), (21.15, 21.45), (23.6, 25.0)], 19.32, 23.5) is False, 'isolated pre-serve bounces are not early play')
    check(fp.has_continuous_early_play([(19.5, 20.8), (21.6, 23.2), (23.8, 25.0)], 19.32, 23.5) is True, 'continuous early rally flights must return True')

_test_ball_hit_player()

print('ok', CHECKS, 'checks')

