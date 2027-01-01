"""Tests of the cards that are not in gfx.py (cards.py): the end card with the result of the match.

run: HL_HOME=<folder with fonts/> ~/kicksmash/venv/bin/python scripts/highlights/test_cards.py      (pillow, opencv)

Made-up input only: a plain picture as the court, made-up names. The end card with a result must
- be the house end card itself (the same pixels) when there is no result and no score;
- draw the result and the score, and keep every word inside the 5 % safe area, also with long names;
- work at SCALE=2 (3840x2160) as at the design size;
- draw a result with Thai, Cyrillic, Chinese or Arabic names in a font that has their letters (never the box of a
  missing glyph), at SCALE 1 and 2, and refuse a result that no font here can draw.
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


class Scripts(unittest.TestCase):
    def setUp(self): os.environ['SCALE'] = '1'; gfx.reel_scale(); self.black = np.zeros((1080, 1920, 3), np.uint8)

    def tearDown(self): os.environ['SCALE'] = '1'; gfx.reel_scale()

    def test_names_in_other_scripts(self):
        import script_fonts as SF
        l1, l2, t, s = LINES
        house = f'{gfx.S}/fonts/BarlowCondensed-ExtraBold.ttf'
        for k in ('1', '2'):
            os.environ['SCALE'] = k; gfx.reel_scale(); K = gfx.K
            for res in ('สมศักดิ์ & Al beat Bo & Di', 'Анна & Al beat Bo & Di', '田中 & Al beat Bo & Di', 'علي & Bo beat Cy & Di'):      # one other script in a line: a line has one font, and only a Mac has one with all of them
                self.assertFalse(SF.has_glyphs(house, res.upper()))
                c = cards.end_card_result(np.zeros((1080, 1920, 3), np.uint8), res, '6-4  6-2', l1, l2, t, s)
                band = c[int(70 * K):int(160 * K)]
                self.assertGreater((band.max(2) > 200).sum(), 1500 * K * K, res)
                p, i = SF.pick(res.upper(), house); self.assertNotEqual(p, house); self.assertTrue(SF.has_glyphs(p, res.upper(), i))
        os.environ['SCALE'] = '1'; gfx.reel_scale()
        with self.assertRaises(ValueError): cards.end_card_result(self.black, 'ERIK \U0001F525 beat Bo', '6-4', l1, l2, t, s)

    def test_a_right_to_left_name_does_not_turn_the_result_around(self):
        """'علي & Bo beat Cy & Di' must keep the winners left of BEAT. Without a left-to-right paragraph the whole
        line is laid out from the right and reads 'BO BEAT CY & DI & علي' (review round 2)."""
        import script_fonts as SF
        from PIL import Image, ImageDraw, ImageFont
        house = f'{gfx.S}/fonts/BarlowCondensed-ExtraBold.ttf'
        def draw(s, **kw):
            p, i = SF.pick(s, house); f = ImageFont.truetype(p, 60, index=i)
            im = Image.new('L', (1400, 110), 0); ImageDraw.Draw(im).text((20, 10), s, font=f, fill=255, **kw); return np.asarray(im)
        for s in ('علي & BO BEAT CY & DI', 'علي & سارة BEAT خالد & محمد'):
            self.assertTrue(np.array_equal(draw(SF.ltr(s)), draw(s, direction='ltr')), s)      # ltr() = a forced left-to-right line
            self.assertFalse(np.array_equal(draw(SF.ltr(s)), draw(s)), s)                      # and not the line from the right
        self.assertEqual(SF.ltr('ERIK & BO'), 'ERIK & BO'); self.assertEqual(SF.ltr(SF.ltr('علي')), SF.ltr('علي'))
        l1, l2, t, s = LINES; os.environ['SCALE'] = '1'; gfx.reel_scale(); res = 'علي & Bo beat Cy & Di'
        good = cards.end_card_result(self.black, res, '6-4', l1, l2, t, s)[70:160]
        keep = SF.ltr; SF.ltr = lambda x: x
        try: bad = cards.end_card_result(self.black, res, '6-4', l1, l2, t, s)[70:160]
        finally: SF.ltr = keep
        self.assertFalse(np.array_equal(good, bad))                                            # the card goes through ltr()


if __name__ == '__main__':
    unittest.main(verbosity=1)
