"""Tests of the fight-night opening (fightnight.py).

run: HL_HOME=<folder with fonts/> ~/kicksmash/venv/bin/python scripts/highlights/test_fightnight.py      (numpy, opencv,
pillow, scipy, ffmpeg; about half a minute)

Made-up input only: players drawn as shapes on a clear sheet, no hook, a stand-in voice (VOICE=0), small pictures.
No picture and no sound of a real place. The opening must
- refuse a JSON without a picture of a player, with a pair that is not one or two names, or without a venue;
- make the day line from the local start time ("SATURDAY NIGHT"), leave it out without a start time, never "tonight";
- work for any names and any shape: wide and tall, a long name, one player in a pair; every word inside the 5 % safe
  area at rest; the times of the plan in order and every hit on the time of a frame;
- make its sound at -14 LUFS (BS.1770 gated) with a true peak under -1 dBTP, and put the voice in front of the effects;
- find a picture that stands still for more than 0.7 s, and not call a moving picture still;
- find the start of a click to 5 ms, and the second word of a line;
- know where the camera's frame cut a person, and fade the picture out there;
- render a short opening to an mp4 with sound, whose last frame is not black; Halftone with a hook too;
- leave nothing playable at the output when the render fails halfway (and no temporary file);
- read the day of a start with a zone ("Z", "+07:00") in the venue's time zone; refuse a text that is not a date
  with a time, and a zone without the venue's time zone;
- refuse a line or a hook that cannot sit on its picture (a clear error that names it), never a negative index;
- draw a name in Thai, Cyrillic, Chinese or Arabic in a font that has its letters (never the box of a missing glyph),
  and refuse a name that no font here can draw;
- refuse an empty venue or date and a name twice.
"""
import json, math, os, subprocess, sys, tempfile, unittest
import numpy as np, cv2

if 'HL_HOME' not in os.environ:
    for p in (os.path.expanduser('~/kicksmash-local/m6s1-v7'),):
        if os.path.exists(os.path.join(p, 'fonts')): os.environ['HL_HOME'] = p
os.environ['VOICE'] = '0'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fightnight as FN                                         # noqa: E402

FFMPEG = FN.FFMPEG


def person(path, w=300, h=520, colour=(40, 90, 200), touch_left=False):
    """A made-up player: a head and a body on a clear sheet; touch_left: the body runs into the left edge."""
    im = np.zeros((h, w, 4), np.uint8)
    cv2.circle(im, (w // 2, 70), 45, (200, 170, 150, 255), -1)
    cv2.rectangle(im, (0 if touch_left else w // 2 - 90, 120), (w // 2 + 90, h - 1), colour + (255,), -1)
    cv2.rectangle(im, (w // 2 - 20, 60), (w // 2 - 10, 70), (20, 20, 20, 255), -1); cv2.rectangle(im, (w // 2 + 10, 60), (w // 2 + 20, 70), (20, 20, 20, 255), -1)
    cv2.imwrite(path, cv2.cvtColor(im, cv2.COLOR_RGBA2BGRA)); return path


def match(d, names=(('Ann', 'Bo'), ('Cy', 'Di')), venue='Test Court', start='2030-01-05 18:00', **kw):
    """A made-up match JSON. start: the local start time (a Saturday evening), or None for a JSON without one."""
    players = {}
    for i, p in enumerate(names):
        for j, n in enumerate(p):
            players[n] = {'pictures': [person(os.path.join(d, f'{n}.png'), colour=(40 + 60 * i, 90, 200 - 60 * j), touch_left=(j == 0))]}
    m = {'venue': venue, 'date': '5 January 2030', 'pairs': [list(p) for p in names], 'players': players}; m.update(kw)
    if start is not None: m['start'] = start
    f = os.path.join(d, 'm.json')
    with open(f, 'w') as fh: json.dump(m, fh)
    return f


class Inputs(unittest.TestCase):
    def test_refuses_bad_json(self):
        with tempfile.TemporaryDirectory() as d:
            f = match(d)
            with open(f) as fh: m = json.load(fh)
            for bad in ({**m, 'pairs': [['Ann', 'Bo', 'Cy'], ['Di']]}, {k: v for k, v in m.items() if k != 'venue'},
                        {**m, 'players': {k: v for k, v in m['players'].items() if k != 'Di'}}, {**m, 'pairs': [['Ann', ' '], ['Cy', 'Di']]}):
                g = os.path.join(d, 'bad.json')
                with open(g, 'w') as fh: json.dump(bad, fh)
                with self.assertRaises(ValueError): FN.load(g)

    def test_paths_are_relative_to_the_json(self):
        with tempfile.TemporaryDirectory() as d:
            m = FN.load(match(d)); self.assertTrue(all(os.path.isabs(p) and os.path.exists(p) for n in m['players'].values() for p in n['pictures']))

    def test_day_line_from_the_start_time(self):
        """A reel is watched later than the match: the day line says the weekday and the part of the day, never "tonight"."""
        cases = {'2026-12-19 17:30': 'SATURDAY NIGHT', '2026-12-19 17:00': 'SATURDAY NIGHT', '2026-12-19 23:59': 'SATURDAY NIGHT',
                 '2026-12-19 16:59': 'SATURDAY AFTERNOON', '2026-12-19 12:00': 'SATURDAY AFTERNOON',
                 '2026-12-19 11:59': 'SATURDAY MORNING', '2026-12-21 00:00': 'MONDAY MORNING', '2026-12-20T09:15': 'SUNDAY MORNING',
                 }
        for s, want in cases.items(): self.assertEqual(FN.when_line(s), want, s)
        for none in (None, '', '   '): self.assertIsNone(FN.when_line(none), repr(none))    # no start: no line
        for bad in ('Saturday evening', 'yesterday', '17:30', '2026-13-45', '2026-12-19', '2026-12-19 25:00'):
            with self.assertRaises(ValueError, msg=bad): FN.when_line(bad)

    def test_day_line_in_the_venue_time_zone(self):
        """A start with a zone is read in the venue's time zone: 10:30 UTC is 17:30 in Bangkok."""
        cases = {('2026-12-19T10:30:00Z', 'Asia/Bangkok'): 'SATURDAY NIGHT', ('2026-12-19T23:30:00Z', 'Asia/Bangkok'): 'SUNDAY MORNING',
                 ('2026-12-20T01:00:00Z', 'America/New_York'): 'SATURDAY NIGHT', ('2026-12-19T17:30:00+07:00', 'Asia/Bangkok'): 'SATURDAY NIGHT',
                 ('2026-12-19T17:30:00+07:00', 'Europe/Amsterdam'): 'SATURDAY MORNING', ('2026-12-19 17:30', 'Asia/Bangkok'): 'SATURDAY NIGHT'}
        for (s, tz), want in cases.items(): self.assertEqual(FN.when_line(s, tz), want, (s, tz))
        for s, tz in (('2026-12-19T10:30:00Z', None), ('2026-12-19T17:30:00+07:00', None), ('2026-12-19T10:30:00Z', 'Mars/Base')):
            with self.assertRaises(ValueError, msg=(s, tz)): FN.when_line(s, tz)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(FN.load(match(d, start='2026-12-19T10:30:00Z', start_tz='Asia/Bangkok'))['when'], 'SATURDAY NIGHT')
            with self.assertRaises(ValueError): FN.load(match(d, start='2026-12-19T10:30:00Z'))

    def test_refuses_empty_venue_date_and_a_name_twice(self):
        with tempfile.TemporaryDirectory() as d:
            for kw in ({'venue': ''}, {'venue': '   '}, {'date': ''}):
                f = match(d)
                with open(f) as fh: m = json.load(fh)
                m.update(kw)
                with open(f, 'w') as fh: json.dump(m, fh)
                with self.assertRaises(ValueError, msg=kw): FN.load(f)
            with self.assertRaises(ValueError): FN.load(match(d, names=(('Alex', 'Bo'), ('Alex', 'Di'))))

    def test_load_gives_the_day_line_or_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(FN.load(match(d))['when'], 'SATURDAY NIGHT')
            self.assertIsNone(FN.load(match(d, start=None))['when'])
            with self.assertRaises(ValueError): FN.load(match(d, start='half past five'))


class Layout(unittest.TestCase):
    def check(self, cls, W, H, names, venue='Test Court', start='2030-01-05 18:00'):
        with tempfile.TemporaryDirectory() as d:
            m = FN.load(match(d, names, venue, start)); c = cls(m, W, H, d)
            ts = [v for k, v in c.T.items() if v is not None and not k.startswith('v_')]
            for t0, _, kind in c.L.impacts: self.assertAlmostEqual(t0 * FN.FPS, round(t0 * FN.FPS), places=6, msg=kind)
            self.assertGreater(c.dur, 3.0); self.assertLess(c.dur, 14.0)
            for t in np.arange(0, c.dur, 1 / FN.FPS):
                f = c.frame(float(t)); self.assertEqual(f.shape, (H, W, 3)); self.assertTrue(np.isfinite(f).all())
            safe = (0.05 * W, 0.05 * H, 0.95 * W, 0.95 * H)
            self.assertTrue(c.rec_text, 'no word was drawn at rest')
            for k, (x0, y0, x1, y1) in c.rec_text.items():
                self.assertTrue(x0 >= safe[0] - 2 and y0 >= safe[1] - 2 and x1 <= safe[2] + 2 and y1 <= safe[3] + 2, f'{cls.__name__} {W}x{H} "{k}" at {(x0, y0, x1, y1)}')
            return c, ts

    def test_floodlight_wide_and_tall(self):
        c, ts = self.check(FN.Floodlight, 384, 216, (('Ann', 'Bo'), ('Cy', 'Di')))
        T = c.T; order = ['cut', 'l1', 'v_when', 'venue', 'venue_out', 'p00', 'p01', 'vs', 'b_in', 'p10', 'p11', 'face', 'go', 'end_hit', 'end']
        self.assertEqual([T[k] for k in order], sorted(T[k] for k in order))
        self.assertEqual(c.say['when'], 'Saturday night!'); self.assertIn('when', c.rec_text)        # said, and drawn at rest
        c, _ = self.check(FN.Floodlight, 216, 384, (('Ann', 'Bo'), ('Cy', 'Di'))); self.assertIn('when', c.rec_text)

    def test_halftone_wide_and_tall(self):
        c, _ = self.check(FN.Halftone, 384, 216, (('Ann', 'Bo'), ('Cy', 'Di')))
        calls = [c.T[k] for k in ('when', 'venue', 'p00', 'p01', 'vs', 'p10', 'p11', 'face', 'go', 'end_hit')]
        self.assertEqual(calls, sorted(calls))
        beats = np.diff(calls) / c.b; self.assertTrue(np.allclose(beats, np.round(beats), atol=0.15), beats)    # every call on the beat
        self.assertEqual(c.say['when'], 'Saturday night!'); self.assertTrue(any(k.startswith('when') for k in c.rec_text))
        c, _ = self.check(FN.Halftone, 216, 384, (('Ann', 'Bo'), ('Cy', 'Di'))); self.assertTrue(any(k.startswith('when') for k in c.rec_text))

    def test_without_a_start_time_the_day_line_is_left_out(self):
        for cls in (FN.Floodlight, FN.Halftone):
            for W, H in ((384, 216), (216, 384)):
                c, _ = self.check(cls, W, H, (('Ann', 'Bo'), ('Cy', 'Di')), start=None)
                self.assertNotIn('when', c.say); self.assertNotIn('when', c.T); self.assertNotIn('v_when', c.T)
                self.assertFalse(any(k.startswith('when') for k in c.rec_text), cls.__name__)
                self.assertIn('venue', c.rec_text if cls is FN.Floodlight else {k[:5]: 1 for k in c.rec_text})
                if cls is FN.Floodlight:
                    T = c.T; order = ['cut', 'l2', 'venue', 'venue_out', 'p00', 'vs', 'face', 'go', 'end_hit', 'end']
                    self.assertEqual([T[k] for k in order], sorted(T[k] for k in order))

    def test_no_word_tonight(self):
        """The opening never says or shows "tonight": a reel is watched on a later day."""
        with open(FN.__file__) as fh: src = fh.read().lower()
        self.assertNotIn('tonight', src)

    def test_long_names_and_a_single_player(self):
        self.check(FN.Floodlight, 384, 216, (('Maximiliano-Alexander', 'Bo'), ('Cy',)), 'The Very Long Padel Club Of Somewhere')
        self.check(FN.Halftone, 384, 216, (('Maximiliano-Alexander', 'Bo'), ('Cy',)), 'The Very Long Padel Club Of Somewhere')


class Sound(unittest.TestCase):
    def test_master_level_and_voice_in_front(self):
        mx = FN.Mix(6.0); r = mx.rng
        for t in np.arange(0.2, 5.5, 0.6): mx.add(FN.impact(r, 1.2, 1.0, 0.5), t, 1.0)
        v = np.sin(2 * np.pi * 180 * FN._t(1.0)) * np.sin(np.pi * FN._t(1.0)) * 0.3; mx.line('x', np.stack([v, v], 1), 2.0, (0.1, 0.9))
        mix, fx, vox, duck = FN.master(mx)
        self.assertAlmostEqual(FN.lufs(mix), -14.0, delta=0.5)
        self.assertLessEqual(20 * math.log10(FN.true_peak(mix)), -1.0)
        a, b = int(2.2 * FN.SR), int(2.8 * FN.SR)
        self.assertGreaterEqual(FN.short_lufs(vox[a:b]) - FN.short_lufs(fx[a:b]), 6.0)

    def test_lufs_of_a_known_tone(self):
        x = np.sin(2 * np.pi * 997 * FN._t(5.0)) * 10 ** (-20 / 20)          # 997 Hz, peak -20 dBFS, on both channels: -20 LUFS
        self.assertAlmostEqual(FN.lufs(np.stack([x, x], 1)), -20.0, delta=0.2)

    def test_onset_of_a_click(self):
        x = np.random.default_rng(1).standard_normal((FN.SR * 2, 2)) * 0.001; i = int(1.234 * FN.SR); x[i:i + 2000] += 0.8 * np.exp(-np.arange(2000) / 300)[:, None]
        self.assertLess(abs(FN.onset_near(x, 1.25) - 1.234), 0.005)

    def test_second_word(self):
        t = FN._t(1.2); v = np.zeros(len(t))
        for a, b in ((0.10, 0.28), (0.40, 0.95)): v += np.sin(2 * np.pi * 150 * t) * ((t > a) & (t < b))
        self.assertLess(abs(FN.last_word_onset(v) - 0.40), 0.03)


class Pictures(unittest.TestCase):
    def test_still_spans(self):
        rng = np.random.default_rng(2); moving = [rng.uniform(0, 255, (90, 160, 3)).astype(np.float32) for _ in range(60)]
        self.assertEqual(FN.still_spans(moving)[0], [])
        still = moving[:10] + [moving[10]] * 30 + moving[40:]
        sp = FN.still_spans(still)[0]; self.assertEqual(len(sp), 1); self.assertGreater(sp[0][1] - sp[0][0], 0.7)

    def test_cut_sides_and_fade(self):
        with tempfile.TemporaryDirectory() as d:
            pl = FN.Player('Ann', FN.load_cutout(person(os.path.join(d, 'a.png'), touch_left=True)))
            self.assertTrue(pl.sides['left']); self.assertFalse(pl.sides['right']); self.assertTrue(pl.sides['bottom'])
            lit, rim = FN.treat_floodlit(pl, 400, FN.LIME)
            a = lit.a[..., 3]; self.assertLess(a[:, :3].max(), 0.05); self.assertLess(a[-3:].max(), 0.05)
            sp = FN.treat_print(pl, 400, FN.LIME, FN.BLUE); self.assertGreater(sp.a[..., 3].max(), 0.99)

    def test_text_fits(self):
        s = FN.fit_size('BLUE TREE', 400, 1000); m = FN.text_mask('BLUE TREE', s)
        ys, xs = np.where(m > 0.5); self.assertLessEqual(xs.max() - xs.min(), 1000)


def hook_clip(path, seconds=2.0):
    """A made-up hook: a moving test pattern with a tone, 320x180, with sound."""
    subprocess.run([FFMPEG, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=320x180:rate=30000/1001:duration={seconds}',
                    '-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={seconds}', '-c:v', 'libx264', '-crf', '20',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', path], check=True)
    return path


class Placing(unittest.TestCase):
    """A sound that cannot sit on its picture is a clear error that names it, at sound(), not a crash in master()."""
    def test_halftone_without_a_hook(self):
        with tempfile.TemporaryDirectory() as d:
            for start in ('2030-01-05 18:00', None):
                c = FN.Halftone(FN.load(match(d, start=start)), 320, 180, d)
                with self.assertRaises(ValueError) as cm: c.sound()
                self.assertIn('give the opening a hook', str(cm.exception)); self.assertIn('!"', str(cm.exception))

    def test_a_line_with_silence_in_front(self):
        orig = FN.announcer
        FN.announcer = lambda text, cache_dir=None: np.concatenate([np.zeros(int(0.30 * FN.SR)), orig(text, cache_dir)])
        try:
            with tempfile.TemporaryDirectory() as d:
                c = FN.Floodlight(FN.load(match(d)), 320, 180, d)
                with self.assertRaises(ValueError) as cm: c.sound()
                self.assertIn('Saturday night!', str(cm.exception))
        finally: FN.announcer = orig

    def test_master_refuses_a_line_before_the_start(self):
        mx = FN.Mix(2.0); v = np.ones((4800, 2)) * 0.1; mx.line('venue', v, -0.02, (0.0, 0.1))
        with self.assertRaises(ValueError) as cm: FN.master(mx)
        self.assertIn('venue', str(cm.exception))

    def test_a_hook_hit_too_early(self):
        with tempfile.TemporaryDirectory() as d:
            hk = hook_clip(os.path.join(d, 'hook.mp4'))
            for cls in (FN.Floodlight, FN.Halftone):
                c = cls(FN.load(match(d, hook={'file': hk, 'hit_t': 0.30})), 320, 180, d)
                try:
                    with self.assertRaises(ValueError) as cm: c.sound()
                    self.assertIn('hook.mp4', str(cm.exception)); self.assertIn('0.30', str(cm.exception))
                finally: c.hook.close()
            c = FN.Floodlight(FN.load(match(d, hook={'file': hk, 'hit_t': 1.0})), 320, 180, d)       # in time: it plays
            try: self.assertGreater(np.abs(c.sound().fx[:int(0.5 * FN.SR)]).max(), 0.01)
            finally: c.hook.close()


class Scripts(unittest.TestCase):
    """Names in a script that Barlow Condensed cannot draw: a font that can, never the box of a missing glyph."""
    NAMES = {'thai': 'สมศักดิ์', 'cyrillic': 'АЛЕКСАНДР', 'cjk': '田中太郎', 'arabic': 'علي'}

    def test_house_font_lacks_them_and_the_mask_is_not_a_box(self):
        import script_fonts as SF
        house = f'{FN.HL}/fonts/BarlowCondensed-ExtraBold.ttf'
        from PIL import ImageFont
        hf = ImageFont.truetype(house, 80); box = np.asarray(hf.getmask('\u0378'))          # an unassigned code point: the .notdef box
        for k, n in self.NAMES.items():
            self.assertFalse(SF.has_glyphs(house, n), k)
            self.assertTrue(np.array_equal(np.asarray(hf.getmask(n[0])), box), k)          # the house font would draw the box
            p, i = SF.pick(n, house); self.assertNotEqual(p, house); self.assertTrue(SF.has_glyphs(p, n, i), k)
            f = FN.font(80, 'ExtraBold', n)
            for ch in n:
                if not SF.shaped(ch): self.assertFalse(np.array_equal(np.asarray(f.getmask(ch)), box), (k, ch))
            m = FN.text_mask(n, 80); self.assertGreater((m > 0.5).sum(), 200, k)
        self.assertTrue(SF.has_glyphs(house, 'JOSÉ ŁUKASZ SØREN')); self.assertEqual(SF.pick('JOSÉ', house)[0], house)
        with self.assertRaises(ValueError): FN.text_mask('ERIK \U0001F525', 80)       # no font here has it: an error, no box

    def test_cmap_reader_matches_fonttools(self):
        import script_fonts as SF
        try: from fontTools.ttLib import TTFont
        except ImportError: self.skipTest('no fontTools')
        for p, i in [(f'{FN.HL}/fonts/BarlowCondensed-ExtraBold.ttf', 0)] + [f for f in SF.FALLBACKS if os.path.exists(f[0])]:
            self.assertEqual(set(SF.cmap(p, i)), set(TTFont(p, fontNumber=i, lazy=True).getBestCmap()), p)

    def test_thai_names_in_an_opening(self):
        with tempfile.TemporaryDirectory() as d:
            m = FN.load(match(d, names=(('สมชาย', 'Erik'), ('АННА', '田中')), venue='บลูทรี Court'))
            for cls in (FN.Floodlight, FN.Halftone):
                c = cls(m, 384, 216, d)
                for t in (c.T['venue'] + 0.3, c.T['p00'] + 0.3, c.T['p10'] + 0.3): self.assertTrue(np.isfinite(c.frame(t)).all())


class Render(unittest.TestCase):
    def test_a_failure_halfway_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            c = FN.Floodlight(FN.load(match(d)), 320, 180, d); out = os.path.join(d, 'half.mp4'); orig = c.frame; k = [0]
            def boom(t):
                k[0] += 1
                if k[0] == 45: raise RuntimeError('a crash on frame 45')
                return orig(t)
            c.frame = boom
            with self.assertRaises(RuntimeError): FN.render(c, out, os.path.join(d, 'half-s.jpg'), os.path.join(d, 'half-c.jpg'), 0.5, os.path.join(d, 'half.json'))
            self.assertEqual([f for f in os.listdir(d) if f.startswith('half')], [])

    def test_halftone_with_a_hook(self):
        with tempfile.TemporaryDirectory() as d:
            hk = hook_clip(os.path.join(d, 'hook.mp4'))
            c = FN.Halftone(FN.load(match(d, hook={'file': hk, 'hit_t': 1.0})), 320, 180, d); out = os.path.join(d, 'b.mp4')
            try: rep = FN.render(c, out)
            finally: c.hook.close()
            self.assertTrue(os.path.exists(out)); self.assertEqual(rep['frames'], int(round(c.dur * FN.FPS)))
            self.assertAlmostEqual(rep['lufs'], -14, delta=0.6); self.assertEqual([f for f in os.listdir(d) if '.part-' in f], [])

    def test_small_render_with_sound(self):
        with tempfile.TemporaryDirectory() as d:
            m = FN.load(match(d)); c = FN.Floodlight(m, 320, 180, d); out = os.path.join(d, 'o.mp4')
            rep = FN.render(c, out, os.path.join(d, 's.jpg'), os.path.join(d, 'c.jpg'), c.T['go'] + 0.2)
            self.assertTrue(os.path.exists(out) and os.path.exists(os.path.join(d, 's.jpg')) and os.path.exists(os.path.join(d, 'c.jpg')))
            probe = os.path.join(os.path.dirname(FFMPEG), 'ffprobe') if os.path.dirname(FFMPEG) else 'ffprobe'
            p = subprocess.run([probe, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', out], capture_output=True, text=True)
            self.assertIn('audio', p.stdout); self.assertIn('video', p.stdout)
            self.assertGreater(rep['last_frame_mean'], 30); self.assertAlmostEqual(rep['lufs'], -14, delta=0.6); self.assertLessEqual(rep['true_peak_dbtp'], -1.0)
            self.assertEqual(rep['still_spans_over_0.7s'], [])


if __name__ == '__main__':
    unittest.main(verbosity=1)
