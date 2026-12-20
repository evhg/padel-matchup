"""Tests of the checks on a finished reel (reel_checks.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_reel_checks.py      (numpy, ffmpeg; a few seconds)

Made-up input only: small test videos of ffmpeg (a moving pattern with noise, and the same with a frozen piece).
The checks must
- find no still picture in a moving video;
- find a frozen piece of 0.6 s and fail it, pass a frozen piece of 0.27 s, and look only inside the frames asked;
- count a run of k still frames as a picture that stands for k + 1 frames;
- fail a sound source whose speed is not 1.0, fail a script that holds a speed filter, and pass a clean plan;
- fail an empty list of sources (a check that saw nothing does not pass).
"""
import os, subprocess, sys, tempfile, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reel_checks as RC                                     # noqa: E402

FF = os.environ.get('FFMPEG', 'ffmpeg')


def video(path, freeze_s=0.0, at_s=1.0, total_s=2.5):
    """A 30000/1001 fps test pattern that moves, with camera-like noise; frozen for freeze_s from at_s."""
    vf = 'noise=alls=10:allf=t'
    if freeze_s:          # the frozen piece: frame n0 - 1 shown nf more times (loop), the rest moves on
        n0 = int(round(at_s * 30000 / 1001)); nf = int(round(freeze_s * 30000 / 1001))
        vf += f',loop=loop={nf}:size=1:start={n0 - 1},setpts=N/(30000/1001)/TB'
    subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=320x180:rate=30000/1001:duration={total_s}',
                    '-vf', vf, '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', path], check=True)


class Still(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(); d = cls.td.name
        cls.moving = f'{d}/moving.mp4'; video(cls.moving)
        cls.long = f'{d}/long.mp4'; video(cls.long, 0.6)
        cls.short = f'{d}/short.mp4'; video(cls.short, 0.27)

    @classmethod
    def tearDownClass(cls): cls.td.cleanup()

    def test_moving_video_has_no_still(self):
        r = RC.still_picture(self.moving); self.assertTrue(r['pass'], r); self.assertEqual(r['longest_still_frames'], 0)
        self.assertGreater(r['min_diff'], 0.15)

    def test_long_freeze_fails(self):
        r = RC.still_picture(self.long); self.assertFalse(r['pass'], r)
        self.assertAlmostEqual(r['picture_held_s'], 0.6 + 1 / 29.97, delta=0.04)
        self.assertAlmostEqual(r['at_s'], 1.0, delta=0.05)

    def test_short_freeze_passes(self):
        r = RC.still_picture(self.short); self.assertTrue(r['pass'], r); self.assertGreater(r['longest_still_frames'], 5)

    def test_only_the_frames_asked(self):
        r = RC.still_picture(self.long, 60, 75); self.assertTrue(r['pass'], r); self.assertEqual(r['longest_still_frames'], 0)

    def test_run_counting(self):
        d = np.array([0, 1, 0.01, 0.01, 0.01, 1, 0.01, 1.0])
        self.assertEqual(RC.longest_still(d, 1, len(d)), (2, 3))
        self.assertEqual(RC.longest_still(np.array([0, 1, 1, 0.0, 0.0]), 1, 5), (3, 2))     # a run at the end counts


class Sound(unittest.TestCase):
    def test_sources_and_scripts(self):
        with tempfile.TemporaryDirectory() as td:
            clean = f'{td}/clean.py'; open(clean, 'w').write("af = 'aresample=48000,aecho=0.8:0.6:70:0.2'\n")
            dirty = f'{td}/dirty.py'; open(dirty, 'w').write("x = 1\naf = '" + 'a' + "tempo=0.5'\n")
            ok = [{'source': 'music', 'speed': 1.0}, {'source': 'match', 'speed': 1.0}]
            self.assertTrue(RC.slowed_sound(ok, [clean])['pass'])
            r = RC.slowed_sound(ok, [clean, dirty]); self.assertFalse(r['pass']); self.assertEqual(r['speed_words_in_scripts'][0]['line'], 2)
            self.assertFalse(RC.slowed_sound(ok + [{'source': 'replay', 'speed': 0.5}], [clean])['pass'])
            self.assertFalse(RC.slowed_sound([], [clean])['pass'])
            self.assertTrue(RC.slowed_sound(ok, [os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_checks.py')])['pass'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
