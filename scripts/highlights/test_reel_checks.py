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
- fail a speed of True (not the number 1.0) and a sound check with no script read;
- measure a part of the picture: noise between still bands moves, and a film that stands under a clock that runs does not.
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

    def test_limit_of_a_clip(self):
        """Measured on the film rows of finished clips (H.264), in ten-thousandths. Players who wait, a dark picture with little grain; and a picture that is the same for 30 frames, coded two times."""
        waits = [157, 76, 67, 155, 483, 476, 201, 487, 675, 272, 303, 700, 322, 76, 76, 148, 259, 104, 107, 271, 396, 157, 168, 364, 752, 114, 111, 265, 271, 119, 112, 266, 146, 68, 347, 153, 151, 69, 69, 154]
        stands = [1408, 647, 3065, 1036, 1089, 2641, 2251, 2791, 176, 75, 72, 182, 4, 1, 2, 10, 601, 471, 759, 933, 6, 3, 2, 9, 177, 45, 44, 194, 0, 1, 0, 1, 0, 0, 0, 0, 2247, 382, 1277, 1140]
        for d, limit, long in ((waits, None, False), (waits, 0.15, True), (stands, None, True), (stands, 0.015, False)):
            q = np.r_[0, np.array(d) / 1e4]; n = RC.longest_still(q, 1, len(q), *([] if limit is None else [limit]))[1]
            self.assertEqual((n + 1) / 29.97 > 0.4, long, (limit, n))
        self.assertEqual((RC.STILL_FILM, RC.STILL_CARD), (0.03, 0.15))

    def test_a_card_keeps_its_limit(self):
        q = np.r_[0, np.full(30, 0.1)]; r = RC.still_picture('', diffs=q, fps=30.0)
        self.assertFalse(r['pass'], r); self.assertEqual(r['threshold'], 0.15)
        self.assertAlmostEqual(RC.longest_held(q, np.arange(31) / 30.0, 31 / 30.0, 1, 31)[0], 31 / 30.0)


class Part(unittest.TestCase):
    """The film on the middle part (40%) of a tall picture, with bands above and below it."""
    def rows(self, d, film, clock):
        """film: a filter for the middle; clock: a box that changes its light in each frame, on the upper band."""
        f = f'{d}/x.mp4'; r = '30000/1001'
        subprocess.run([FF, '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', f'color=c=gray:s=270x240:r={r}:d=1.5', '-f', 'lavfi', '-i', f'color=c=black:s=100x60:r={r}:d=1.5', '-filter_complex',
                        f"[0]{film},pad=270:600:0:180:color=0x202020[a];[1]geq=lum='if({clock}*mod(N,2),200,30)':cb=128:cr=128[b];[a][b]overlay=20:20", '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv420p', f], check=True)
        return RC.row_changes(f)[0], RC.frame_diffs(f)[0]

    def test_bands_and_clock(self):
        part = [(0.3, 0.7)] * 200
        with tempfile.TemporaryDirectory() as d:
            for film, clock, still_part, still_whole in (('noise=alls=2:allf=t', 0, False, True), ('null', 1, True, False), ('null', 0, True, True)):
                rows, whole = self.rows(d, film, clock); q = RC.part_diffs(rows, part[:len(rows)])
                self.assertEqual([RC.longest_still(x, 1, len(x), 0.15)[1] > 30 for x in (q, whole)], [still_part, still_whole], (film, clock, np.median(q), np.median(whole)))
                self.assertTrue(np.array_equal(RC.part_diffs(rows, [(0.0, 1.0)] * len(rows)), whole))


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
