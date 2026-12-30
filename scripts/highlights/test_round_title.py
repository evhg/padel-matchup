"""Tests of the round title over the live picture (round_title.py).

run: HL_HOME=<a work folder with fonts/> ~/kicksmash/venv/bin/python scripts/highlights/test_round_title.py   (pillow; seconds)
Without fonts (HL_HOME/fonts/BarlowCondensed-ExtraBoldItalic.ttf) the tests are skipped and say so.

Made-up titles only. The title must
- have a band of 1920 x BAND_H design pixels, SCALE times as large;
- be clear before it starts and after it leaves (the last frame), and never reach the band's lower edge;
- stand whole and centred inside the picture while it is full, and be off to the right when it has gone;
- show the words large before the hit and at their size after it; show the facts only after TIMES['sub0'];
- write one picture for each frame, and not make them again for the same title; make them again for another frame
  rate, and leave no frame of a longer title behind;
- draw facts with a Thai or Cyrillic name in a font that has its letters, and refuse a name no font here can draw.
"""
import os, sys, tempfile, unittest
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = 'fonts/BarlowCondensed-ExtraBoldItalic.ttf'
if not os.path.exists(os.path.join(os.environ.get('HL_HOME', ''), FONT)):
    for d in (os.path.expanduser('~/kicksmash-local/unseen-7788'),):
        if os.path.exists(os.path.join(d, FONT)): os.environ['HL_HOME'] = d; break
HAVE = os.path.exists(os.path.join(os.environ.get('HL_HOME', ''), FONT))
os.environ['SCALE'] = '1'
sys.path.insert(0, HERE)
import round_title as RT                                     # noqa: E402

HEAD, SUB = 'ROUND 7', '21 SECONDS  ·  17 SHOTS  ·  ALEX SERVES'


@unittest.skipUnless(HAVE, 'no Barlow Condensed fonts: set HL_HOME to a folder with fonts/')
class Title(unittest.TestCase):
    def alpha(self, t, head=HEAD, sub=SUB, final=False): return np.array(RT.Title(head, sub, final).frame(t))[:, :, 3]

    def test_band_size(self):
        self.assertEqual(RT.Title(HEAD, SUB).frame(0.9).size, (RT.BAND_W, RT.BAND_H))

    def test_clear_before_and_after(self):
        self.assertEqual(self.alpha(-0.01).max(), 0)
        self.assertEqual(self.alpha((RT.n_frames() - 1) / RT.FPS).max(), 0)
        for t in np.arange(0, RT.TIMES['out1'], 0.05):
            a = self.alpha(t); self.assertEqual(a[-1].max(), 0, t)

    def test_full_title_is_whole_and_centred(self):
        x0, y0, x1, y1 = RT.covered_box(HEAD, SUB, 0.9)
        self.assertGreater(x0, 0); self.assertLess(x1, RT.BAND_W); self.assertAlmostEqual((x0 + x1) / 2, RT.BAND_W / 2, delta=40)
        self.assertLess(y1, RT.BAND_H - 10)

    def test_leaves_to_the_right(self):
        b = RT.covered_box(HEAD, SUB, RT.TIMES['out0'] + 0.8 * (RT.TIMES['out1'] - RT.TIMES['out0']))
        self.assertTrue(b is None or b[0] > RT.BAND_W / 2, b)

    def test_slam_and_facts(self):
        g = RT.Title(HEAD, SUB)
        early, late = np.array(g.frame(0.15))[:, :, 3], np.array(g.frame(0.9))[:, :, 3]
        lime_rows = lambda t: (np.array(g.frame(t))[:, :, 1] > 200) & (np.array(g.frame(t))[:, :, 2] < 120)   # the lime plate
        self.assertFalse(lime_rows(RT.TIMES['sub0'] - 0.02)[218:].any())
        self.assertTrue(lime_rows(0.9)[218:].any())
        self.assertGreater((early > 8).sum(), 0)

    def test_final_round_is_lime_words(self):
        a = np.array(RT.Title('FINAL ROUND', SUB, True).frame(0.9)); b = np.array(RT.Title('FINAL ROUND', SUB, False).frame(0.9))
        lime = lambda im: ((im[:, :, 1] > 200) & (im[:, :, 0] > 150) & (im[:, :, 2] < 120))[:150].sum()
        self.assertGreater(lime(a), 5 * lime(b) + 100)

    def test_a_line_break_is_a_space(self):
        want = np.array(RT.Title('LONG RALLY', SUB).frame(0.9))
        for head in ('LONG\nRALLY', 'LONG \r\n RALLY\n', 'LONG\n\nRALLY'): self.assertTrue((np.array(RT.Title(head, SUB).frame(0.9)) == want).all(), head)
        self.assertTrue((np.array(RT.Title(HEAD, 'A\nB').frame(0.9)) == np.array(RT.Title(HEAD, 'A B').frame(0.9))).all()); self.assertIsNone(RT.Title(HEAD, None).sub)

    def test_pngs_once(self):
        with tempfile.TemporaryDirectory() as td:
            n = RT.write_pngs(HEAD, SUB, td); self.assertEqual(n, RT.n_frames())
            self.assertEqual(len([f for f in os.listdir(td) if f.endswith('.png')]), n)
            m = os.path.getmtime(os.path.join(td, '000.png')); RT.write_pngs(HEAD, SUB, td)
            self.assertEqual(os.path.getmtime(os.path.join(td, '000.png')), m)

    def test_pngs_per_frame_rate_and_no_stale_frames(self):
        with tempfile.TemporaryDirectory() as td:
            n = RT.write_pngs(HEAD, SUB, td, fps=30000 / 1001); m = os.path.getmtime(os.path.join(td, '000.png'))
            open(os.path.join(td, f'{n + 3:03d}.png'), 'wb').close(); open(os.path.join(td, f'{n:03d}.png'), 'wb').close()
            RT.write_pngs(HEAD, SUB, td, fps=30.0)                     # the same count of frames, another rate: made again
            self.assertNotEqual(os.path.getmtime(os.path.join(td, '000.png')), m)
            self.assertFalse(os.path.exists(os.path.join(td, f'{n:03d}.png')))

    def test_names_in_other_scripts(self):
        import script_fonts as SF
        house = f'{RT.gfx.S}/fonts/BarlowCondensed-ExtraBoldItalic.ttf'
        for sub in ('21 SECONDS  ·  สมศักดิ์ SERVES', '21 SECONDS  ·  АННА SERVES'):
            self.assertFalse(SF.has_glyphs(house, sub))
            g = RT.Title(HEAD, sub); self.assertNotEqual(g._font(44, sub).getlength(sub), RT.gfx.font(44, 'ExtraBoldItalic').getlength(sub))
            self.assertGreater((np.array(g.frame(0.9))[:, :, 3] > 8).sum(), 1000)
        with self.assertRaises(ValueError): RT.Title(HEAD, 'ERIK \U0001F525 SERVES')


if __name__ == '__main__':
    unittest.main(verbosity=1)
