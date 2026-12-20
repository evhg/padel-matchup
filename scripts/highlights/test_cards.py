"""Tests of the cards that are not in gfx.py (cards.py): the end card with the result of the match.

run: HL_HOME=<folder with fonts/> ~/kicksmash/venv/bin/python scripts/highlights/test_cards.py      (pillow, opencv)

Made-up input only: a plain picture as the court, made-up names. The end card with a result must
- be the house end card itself (the same pixels) when there is no result and no score;
- draw the result and the score, and keep every word inside the 5 % safe area, also with long names;
- work at SCALE=2 (3840x2160) as at the design size.
"""
import os, sys, unittest
import numpy as np

if 'HL_HOME' not in os.environ:
    for p in (os.path.expanduser('~/kicksmash-local/m6s1-v7'), os.path.expanduser('~/kicksmash-local/unseen-7788')):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p; break
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gfx, cards                                                # noqa: E402

LINES = ('A free highlights reel', 'with every game you play on kicksma.sh', 'The community builds Kicksmash',
         ['Tap "Tell us what should change"', 'on any screen.'])


def ink_box(card):
    """The box of every pixel brighter than the dark ground (the court is black here, so only words and bars count)."""
    ys, xs = np.where(card.max(2) > 40)
    return xs.min(), ys.min(), xs.max(), ys.max()


class EndCardResult(unittest.TestCase):
    def setUp(self):
        os.environ['SCALE'] = '1'; gfx.reel_scale()
        self.black = np.zeros((1080, 1920, 3), np.uint8)
        self.court = np.random.default_rng(3).integers(0, 255, (1080, 1920, 3), dtype=np.uint8)

    def test_without_a_result_it_is_the_house_card(self):
        l1, l2, t, s = LINES
        a = cards.end_card_result(self.court, None, None, l1, l2, t, s)
        b = gfx.end_card(self.court, l1, l2, None, t, s)
        self.assertTrue(np.array_equal(a, b))

    def test_result_and_score_inside_the_safe_area(self):
        l1, l2, t, s = LINES
        for result in ('Maddy & Craig beat Erik & Jamie', 'Maximiliano-Alexander & Bartholomew beat Christopher-John & Evangelina'):
            c = cards.end_card_result(self.black, result, '6-4  6-2  6-2', l1, l2, t, s)
            x0, y0, x1, y1 = ink_box(c)
            self.assertTrue(x0 >= 0.05 * 1920 and y0 >= 0.05 * 1080 and x1 <= 0.95 * 1920 and y1 <= 0.95 * 1080, (result, (x0, y0, x1, y1)))
            self.assertGreater((c[78:150].max(2) > 200).sum(), 2000, 'no result line')        # the result line is drawn
            self.assertGreater((c[170:300].max(2) > 150).sum(), 8000, 'no score')              # the score is drawn, big
        house = gfx.end_card(self.black, l1, l2, None, t, s)
        self.assertFalse(np.array_equal(c, house))

    def test_at_scale_two(self):
        os.environ['SCALE'] = '2'; gfx.reel_scale()
        try:
            l1, l2, t, s = LINES
            c = cards.end_card_result(self.black, 'Maddy & Craig beat Erik & Jamie', '6-4  6-2  6-2', l1, l2, t, s)
            self.assertEqual(c.shape, (2160, 3840, 3))
            x0, y0, x1, y1 = ink_box(c)
            self.assertTrue(x0 >= 0.05 * 3840 and y0 >= 0.05 * 2160 and x1 <= 0.95 * 3840 and y1 <= 0.95 * 2160, (x0, y0, x1, y1))
        finally:
            os.environ['SCALE'] = '1'; gfx.reel_scale()


if __name__ == '__main__':
    unittest.main(verbosity=1)
