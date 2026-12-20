"""Tests of the sound of a round title (round_sound.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_round_sound.py      (numpy, scipy, soundfile, ffmpeg; seconds)

Made-up input only. The module must
- take whoosh, thump and boom from versus.py without running versus.py, and fail clearly when one is gone;
- give effects of the asked length that end quiet (no click at the end); a whoosh also starts quiet;
- measure loudness as BS.1770 does: a 997 Hz sine of peak 1 on two channels is 0 LUFS, one channel -3 LUFS;
- give a gain that brings a piece to the asked loudness;
- say where a sound is over (the last sample within 50 dB of its peak);
- make the announcer's line at the rate it was made (only when KOKORO_MODELS names a folder with kokoro/; else skipped).
"""
import os, sys, tempfile, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import round_sound as RS                                     # noqa: E402

SR = RS.SR


class Effects(unittest.TestCase):
    def test_versus_functions_are_read_not_run(self):
        ns = RS.versus_sound()
        for k in ('whoosh', 'thump', 'boom', 'band'): self.assertTrue(callable(ns[k]), k)
        self.assertNotIn('MT', ns)                           # versus.py's own run (its match file) did not happen

    def test_missing_function_is_a_clear_error(self):
        with open(os.path.join(RS.HERE, 'versus.py')) as f: src = f.read()
        with tempfile.TemporaryDirectory() as td:
            open(os.path.join(td, 'versus.py'), 'w').write(src.replace('def boom(', 'def bang('))
            here, ns = RS.HERE, RS._NS
            try:
                RS.HERE, RS._NS = td, None
                with self.assertRaises(RuntimeError): RS.versus_sound()
            finally:
                RS.HERE, RS._NS = here, ns

    def test_lengths_and_quiet_ends(self):
        for x, d in ((RS.whoosh(0.34), 0.34), (RS.thump(0.34), 0.34), (RS.impact(0.75), 0.75)):
            self.assertEqual(len(x), int(d * SR))
            peak = np.abs(x).max(); self.assertGreater(peak, 0.05)
            self.assertLess(abs(x[-1]), 1e-3 * max(1, peak))
        w = RS.whoosh(0.34); self.assertLess(np.abs(w[:240]).max(), 0.1 * np.abs(w).max())     # a whoosh swells in; a hit starts at once

    def test_impact_has_its_energy_low(self):
        x = RS.impact(); X = np.abs(np.fft.rfft(x)) ** 2; f = np.fft.rfftfreq(len(x), 1 / SR)
        self.assertGreater(X[f < 200].sum() / X.sum(), 0.5)


class Loudness(unittest.TestCase):
    def sine(self, a=1.0, n=4 * SR): return a * np.sin(2 * np.pi * 997 * np.arange(n) / SR)

    def test_bs1770_reference(self):
        s = self.sine(); self.assertAlmostEqual(RS.loudness(np.stack([s, s], 1)), 0.0, delta=0.15)
        self.assertAlmostEqual(RS.loudness(np.stack([s, 0 * s], 1)), -3.01, delta=0.15)
        self.assertAlmostEqual(RS.loudness(s), 0.0, delta=0.15)          # mono counts as two channels

    def test_gain_to(self):
        s = self.sine(0.3); g = RS.gain_to(s, -20.0); self.assertAlmostEqual(RS.loudness(s * g), -20.0, delta=0.01)

    def test_audible_end(self):
        x = np.zeros(SR); x[1000:12000] = np.sin(np.arange(11000) / 3.0); x[12000:13000] = 1e-4
        self.assertAlmostEqual(RS.audible_end(x), 12000 / SR, delta=2 / SR)


class Voice(unittest.TestCase):
    def test_line_at_its_own_rate(self):
        md = os.environ.get('KOKORO_MODELS')
        if not md or not os.path.exists(f'{md}/kokoro/kokoro-v1.0.onnx'): self.skipTest('KOKORO_MODELS not set')
        with tempfile.TemporaryDirectory() as td:
            v = RS.announcer_line('Round one!', md, cache=f'{td}/r1.wav')
            self.assertAlmostEqual(np.abs(v).max(), 1.0, places=3)
            self.assertTrue(0.6 < RS.audible_end(v) < 1.6, RS.audible_end(v))
            v2 = RS.announcer_line('Round one!', md, cache=f'{td}/r1.wav'); self.assertEqual(len(v2), len(v))


if __name__ == '__main__':
    unittest.main(verbosity=1)
