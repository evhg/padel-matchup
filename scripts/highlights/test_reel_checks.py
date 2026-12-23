"""Tests of the checks on a finished reel (reel_checks.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_reel_checks.py      (numpy, ffmpeg; a few seconds)

Made-up input only: small test videos of ffmpeg (a moving pattern with noise, and the same with a frozen piece).
The checks must
- find no still picture in a moving video;
- find a frozen piece of 0.6 s and fail it, pass a frozen piece of 0.27 s, and look only inside the frames asked;
- count a run of k still frames as a picture that stands for k + 1 frames;
- fail a sound source whose speed is not 1.0, fail a script that holds a speed filter, and pass a clean plan;
- fail an empty list of sources (a check that saw nothing does not pass).
- fail what it did not measure: an empty span, a video of one frame, no frame times, frame times that do not match;
- measure in seconds from the frame times of the file: a freeze of 0.6 s at 15 fps fails, one of 0.3 s at 60 fps
  passes, and one frame that a variable-rate file shows for 1.5 s fails;
- fail a speed of True (not the number 1.0) and a sound check with no script read.
"""
import os, subprocess, sys, tempfile, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reel_checks as RC                                     # noqa: E402

FF = os.environ.get('FFMPEG', 'ffmpeg')


def video(path, freeze_s=0.0, at_s=1.0, total_s=2.5, rate='30000/1001', vf_extra='', out_args=()):
    """A test pattern at `rate` fps that moves, with camera-like noise; frozen for freeze_s from at_s."""
    a, _, b = rate.partition('/'); r = float(a) / float(b or 1)
    vf = 'noise=alls=10:allf=t'
    if freeze_s:          # the frozen piece: frame n0 - 1 shown nf more times (loop), the rest moves on
        n0 = int(round(at_s * r)); nf = int(round(freeze_s * r))
        vf += f',loop=loop={nf}:size=1:start={n0 - 1},setpts=N/({rate})/TB'
    subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=320x180:rate={rate}:duration={total_s}',
                    '-vf', vf + vf_extra, *out_args, '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', path], check=True)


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


class NotMeasured(unittest.TestCase):
    """A check that measured nothing fails and says so."""
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(); d = cls.td.name
        cls.moving = f'{d}/moving.mp4'; video(cls.moving, total_s=2.0)
        cls.one = f'{d}/one.mp4'
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=30000/1001:d=0.04',
                        '-frames:v', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', cls.one], check=True)

    @classmethod
    def tearDownClass(cls): cls.td.cleanup()

    def no(self, r):
        self.assertFalse(r['pass'], r); self.assertIn('not measured', r['reason'])

    def test_empty_span_and_one_frame(self):
        self.no(RC.still_picture(self.moving, 500, 600))
        self.no(RC.still_picture(self.moving, 30, 30))
        self.no(RC.still_picture('none.mp4', diffs=np.array([])))
        self.no(RC.still_picture('none.mp4', diffs=np.array([0.0]), fps=30))
        self.no(RC.still_picture(self.one))

    def test_frame_times_that_do_not_match(self):
        self.no(RC.still_picture('none.mp4', diffs=np.ones(10)))                      # no file: no frame times
        self.no(RC.still_picture('x', diffs=np.ones(10), times=(np.arange(9) / 30, 0.4)))
        self.assertTrue(RC.still_picture('x', diffs=np.ones(10), times=(np.arange(10) / 30, 10 / 30))['pass'])


class FrameRate(unittest.TestCase):
    """Seconds from the frame times of the file, not from a fixed 29.97."""
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory(); d = cls.td.name
        cls.f15 = f'{d}/f15.mp4'; video(cls.f15, 0.6, rate='15')               # 9 more frames: 10 frames of 1/15 s
        cls.f60 = f'{d}/f60.mp4'; video(cls.f60, 0.28, rate='60')              # 17 more frames: 18 frames of 1/60 s
        cls.vfr = f'{d}/vfr.mp4'; video(cls.vfr, rate='30', total_s=2.0, vf_extra=',setpts=if(gte(N\\,20)\\,PTS+1.5/TB\\,PTS)',
                                         out_args=('-fps_mode', 'vfr'))

    @classmethod
    def tearDownClass(cls): cls.td.cleanup()

    def test_15_fps_freeze_fails(self):
        r = RC.still_picture(self.f15); self.assertFalse(r['pass'], r); self.assertAlmostEqual(r['picture_held_s'], 10 / 15, delta=0.04)
        self.assertAlmostEqual(r['fps'], 15, delta=0.1)

    def test_60_fps_short_freeze_passes(self):
        r = RC.still_picture(self.f60); self.assertTrue(r['pass'], r); self.assertAlmostEqual(r['picture_held_s'], 18 / 60, delta=0.03)

    def test_one_frame_shown_long_fails(self):
        r = RC.still_picture(self.vfr); self.assertFalse(r['pass'], r); self.assertGreater(r['picture_held_s'], 1.4)
        self.assertEqual(r['longest_still_frames'], 0)


class Sound(unittest.TestCase):
    def test_not_measured_and_true(self):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_checks.py')
        r = RC.slowed_sound([{'source': 'music', 'speed': 1.0}]); self.assertFalse(r['pass']); self.assertIn('not measured', r['reason'])
        self.assertFalse(RC.slowed_sound([{'source': 'music', 'speed': True}], [here])['pass'])
        self.assertFalse(RC.slowed_sound([{'source': 'music'}], [here])['pass'])
        self.assertTrue(RC.slowed_sound([{'source': 'music', 'speed': 1}], [here])['pass'])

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
