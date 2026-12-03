"""Tests of ball_score_film.score on made-up marks: one row of each kind. No film. usage: python3 test_ball_score_film.py"""
import ball_score_film as F

crop = (100, 100, 400, 200)
rows = [{'point': 1, 'film_t': 0.0, 'ball': {'x': 200, 'y': 150}, 'moving': True},      # found: a hit
        {'point': 1, 'film_t': 0.1, 'ball': {'x': 200, 'y': 150}, 'moving': False},     # a still ball, found
        {'point': 1, 'film_t': 0.2, 'ball': None},                                      # no ball, a spot found
        {'point': 1, 'film_t': 0.3, 'ball': {'x': 200, 'y': 50}, 'moving': True},       # the ball above the crop
        {'point': 1, 'film_t': 0.4, 'ball': {'x': 200, 'y': 150}, 'moving': True},       # a spot in the wrong place
        {'point': 1, 'film_t': 0.5, 'ball': {'x': 200, 'y': 150}, 'moving': True}]      # missed, nothing found
res = {1: [(0.0, (201, 151)), (0.1, (200, 150)), (0.2, (300, 200)), (0.3, (200, 120)), (0.4, (400, 250)), (0.5, None)]}
s = F.score(rows, res, crop, 0)
assert s['found'] == 1 and s['in_crop'] == 3 and s['above_crop'] == 1, s
assert s['not_hits'] == {'wrong': 1, 'still': 1, 'above': 1, 'outside': 0, 'none': 1}, s
assert s['precision'] == 0.2 and s['precision_faults_only'] == round(1 / 3, 3), s   # 5 spots, 1 hit; 3 count as faults
assert F.score(rows, res, crop, -1)['found'] == 0                                      # one frame early: the hit is gone
print('ok 4 checks')
