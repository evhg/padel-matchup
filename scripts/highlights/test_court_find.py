"""Tests of the court finder (court_find.py).

run: python -m unittest scripts/highlights/test_court_find.py      (numpy, scipy, opencv-python-headless; about 40 s)

Two kinds of input, and no picture of a real place in the repository:
- court_find_lines.json: the line samples court_find.py found on three stored films (numbers only), and the camera
  it fitted then. The fit must find that camera again from a start that is off.
- a made-up court, drawn here from a known camera: grey floor, white lines, the net (mesh, cord, white or black
  band), dark outside the walls. The whole finder must find the camera from the picture, and must say "not sure" when
  the picture moves, has no court, or shows two courts it cannot tell apart.
- the lines of a known camera as samples: the service line, the centre line and the band agree with a wrong focal
  length (about 1980 px, as on a film of 14 December 2026); the net's foot does not, and the fit must use it.
Where the picture cannot fix the court (no walls, a band found 18 px off, a black band over a dark mesh), the finder
may say "not sure", but it must never give a confident wrong camera.
"""
import json, math, os, sys, unittest
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_find as cf

FIX = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'court_find_lines.json')))
TRUE_CAM = [880.0, 4.9, -0.2, 2.35, math.radians(0.8), math.radians(19.8), math.radians(0.2), 0.0]


def floor_xy(cam, size=(1920, 1080)):
    """Where each pixel's ray meets the floor (court X, Y), and whether it does."""
    W, H = size; u, v = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    d = np.stack([(u - W / 2) / cam.f, (v - H / 2) / cam.f, np.ones_like(u)], -1) @ cam.R
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d[..., 2] < 0, -cam.C[2] / d[..., 2], np.inf)
    return cam.C[0] + s * d[..., 0], cam.C[1] + s * d[..., 1], np.isfinite(s)


def line_samples(cam, P):
    """The camera's picture of court points P, inside a 1920x1080 picture."""
    q, ok = cam.project(P, ok=True); q = q[ok]
    return q[(q[:, 0] > 0) & (q[:, 0] < 1920) & (q[:, 1] > 0) & (q[:, 1] < 1080)]


def all_lines(cam):
    return {'service': line_samples(cam, cf._seg((0, cf.SVC_Y, 0), (10, cf.SVC_Y, 0), 60)),
            'centre': line_samples(cam, cf._seg((5, cf.SVC_Y, 0), (5, cf.NET_Y, 0), 40)),
            'tape': line_samples(cam, cf.tape_points(41)),
            'foot': line_samples(cam, cf._seg((0, cf.NET_Y, 0), (10, cf.NET_Y, 0), 40)),
            'left': line_samples(cam, cf._seg((0, 1, 0), (0, 9.5, 0), 40)),
            'right': line_samples(cam, cf._seg((10, 1, 0), (10, 9.5, 0), 40))}


def wrong_lens(cam, obs, f=1980.0):
    """The camera with focal length f that best fits the service line, the centre line and the band alone (what the
    finder fitted before it used the net's foot: about 1980 px on a 0.5x film of 14 December 2026)."""
    L = {k: cf.fit_line(obs[k]) for k in ('service', 'centre', 'tape')}
    three = {k: obs[k] for k in L}; best = None
    for tilt in np.radians(np.arange(-4, 52, 0.05)):
        c = cf.camera_for(f, tilt, L['service'], L['centre'], L['tape'])
        if c is not None:
            r = cf.rms_of(cf.line_errors(c, three))
            if best is None or r < best[0]: best = (r, c)
    return best[1]


def draw_court(cam, seed=0, size=(1920, 1080), band=235.0, mesh=0.85, outside=60.0):
    """A made-up picture of a padel court seen by cam (k1 = 0): every pixel's ray meets the floor or the net (a mesh
    over a cord at its foot, and a band of the brightness `band` on top). mesh: how much the net darkens what is seen
    through it (0.85: a see-through mesh as on the films; 0.55: a dark one); outside: the floor outside the walls (120,
    the court's own grey: no walls to see)."""
    W, H = size; rng = np.random.default_rng(seed)
    u, v = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    d_cam = np.stack([(u - W / 2) / cam.f, (v - H / 2) / cam.f, np.ones_like(u)], -1)
    d = d_cam @ cam.R                                 # world directions (rows of R.T)
    C = cam.C
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d[..., 2] < 0, -C[2] / d[..., 2], np.inf)
    X, Y = C[0] + s * d[..., 0], C[1] + s * d[..., 1]
    img = np.full((H, W), 175.0)                      # the hall above the floor
    floor = np.isfinite(s)
    court = floor & (X >= 0) & (X <= 10) & (Y >= 0) & (Y <= 20)
    img[floor] = outside                              # outside the walls: dark
    img[court] = 120.0
    paint = court & ((np.abs(Y - cf.SVC_Y) < 0.03) | (np.abs(Y - cf.FAR_SVC_Y) < 0.03)
                     | ((np.abs(X - 5) < 0.03) & (Y > cf.SVC_Y - 0.2) & (Y < cf.FAR_SVC_Y)))
    img[paint] = 235.0
    with np.errstate(divide='ignore', invalid='ignore'):
        sn = (cf.NET_Y - C[1]) / d[..., 1]
    Xn, Zn = C[0] + sn * d[..., 0], C[2] + sn * d[..., 2]
    top = cf.NET_POST_Z - (cf.NET_POST_Z - cf.NET_MID_Z) * (1 - ((Xn - 5) / 5) ** 2)
    net = (sn > 0) & (sn < s) & (Xn >= 0) & (Xn <= 10) & (Zn >= 0) & (Zn <= top)
    img[net] *= mesh                                  # the mesh darkens what is seen through it
    with np.errstate(invalid='ignore'):               # its strands, 4.5 cm apart, and the cord along its foot
        strand = ((Xn / 0.045) % 1 < 0.3) | ((Zn / 0.045) % 1 < 0.3) | (Zn < 0.02)
    img[net & strand] *= 0.6
    img[net & (Zn > top - 0.05)] = band              # the band, white or black
    img += rng.normal(0, 4, img.shape)
    return cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


class Geometry(unittest.TestCase):
    def test_angles_undo_rot(self):
        for ypr in [(0.01, 0.33, -0.01), (-0.2, 0.1, 0.05), (0.3, 0.6, -0.2)]:
            self.assertTrue(np.allclose(cf.angles(cf.rot(*ypr)), ypr, atol=1e-9))

    def test_homography_is_the_cameras_floor(self):
        cam = cf.Camera(TRUE_CAM)
        P = np.array([(0, 10), (10, 10), (5, 3.05), (0, 20), (7, 15)], float)
        q = (cam.H() @ np.c_[P, np.ones(len(P))].T).T
        self.assertTrue(np.allclose(q[:, :2] / q[:, 2:], cam.project(P), atol=1e-6))

    def test_camera_for_gives_back_the_camera(self):
        """From the three lines alone, a known focal length and tilt give the camera back."""
        cam = cf.Camera(TRUE_CAM)
        line = lambda P: cf.fit_line(cam.project(P))
        svc = line(cf._seg((0, cf.SVC_Y, 0), (10, cf.SVC_Y, 0), 10))
        ctr = line(cf._seg((5, cf.SVC_Y, 0), (5, cf.NET_Y, 0), 10))
        tape = line(cf.tape_points(11))
        dy = cam.R[:, 1]                     # the court's Y direction in the camera: it rises by the tilt
        c2 = cf.camera_for(cam.f, math.atan2(-dy[1], dy[2]), svc, ctr, tape)
        self.assertLess(np.abs(cf.key_points(c2)[:6] - cf.key_points(cam)[:6]).max(), 3.0)   # the posts, the T, the far corners


class RecordedLines(unittest.TestCase):
    """The fit on the line samples of the stored films finds their camera again, and the checks pass."""

    def test_fit_finds_the_recorded_camera(self):
        for name, film in FIX['films'].items():
            with self.subTest(film=name):
                obs = {k: np.array(v) for k, v in film['samples'].items()}
                p = np.array(film['camera']); p[0] *= 1.06; p[5] += math.radians(1.0); p[3] += 0.1
                cam = cf.fit_camera(obs, cf.Camera(p))
                cam = cf.fit_camera(obs, cam)
                got, want = cf.key_points(cam)[:6], np.array(film['key_points'])[:6]
                self.assertLess(np.abs(got - want).max(), 8.0, name)
                j = cf.judge(cam, obs)
                self.assertTrue(j['ok'], (name, j['reason'], j['detail']))
                self.assertLess(j['checks']['rms'], 2.5)

    def test_moved_samples_are_fit_poor(self):
        """The band's samples 15 px off: the lines no longer agree with one court."""
        film = FIX['films']['film_c_wide_high']
        obs = {k: np.array(v) for k, v in film['samples'].items()}
        obs['tape'] = obs['tape'] + [0, 15]
        cam = cf.Camera(film['camera']); cam.sag = film['sag']
        j = cf.judge(cam, obs)
        self.assertFalse(j['ok']); self.assertEqual(j['reason'], 'fit_poor')

    def test_missing_wall_is_not_sure(self):
        film = FIX['films']['film_b_wide_high']
        obs = {k: np.array(v) for k, v in film['samples'].items() if k != 'right'}
        cam = cf.Camera(film['camera']); cam.sag = film['sag']
        self.assertEqual(cf.judge(cam, obs)['reason'], 'walls_not_found')

    def test_implausible_camera(self):
        film = FIX['films']['film_c_wide_high']
        p = np.array(film['camera']); p[3] = 6.0           # a lens 6 m above the floor is no phone behind the glass
        self.assertTrue(cf.camera_check(cf.Camera(p)))

    def test_court_fields_are_what_court_py_reads(self):
        film = FIX['films']['film_c_wide_high']
        cam = cf.Camera(film['camera']); cam.sag = film['sag']
        c = cf.court_fields(cam)
        for k in ('NET_FOOT_Y', 'FAR_TOP_Y', 'FAR_L0', 'FAR_R0', 'POST_L', 'POST_R', 'SIDE_SLOPE', 'WALL_OUT_Y',
                  'FAR_H0', 'FAR_H1', 'TILES', 'H', 'camera'):
            self.assertIn(k, c)
        self.assertLess(c['FAR_TOP_Y'], c['NET_FOOT_Y'])
        self.assertLess(c['POST_L'], c['FAR_L0']); self.assertLess(c['FAR_R0'], c['POST_R'])
        self.assertTrue(all(len(t) == 4 for t in c['TILES']))
        json.dumps(c)


class NetFootAndLens(unittest.TestCase):
    """The service line, the centre line and the band agree with a wrong focal length; the net's foot does not."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(TRUE_CAM); cls.obs = all_lines(cls.cam)
        rng = np.random.default_rng(0)
        cls.noisy = {k: v + rng.normal(0, 0.7, v.shape) for k, v in cls.obs.items()}
        cls.wrong = wrong_lens(cls.cam, cls.obs)

    def test_three_lines_leave_the_lens_open(self):
        e = cf.line_errors(self.wrong, self.obs)
        for k in ('service', 'centre', 'tape'):
            self.assertLess(cf.rms_of(e, (k,)), 2.0, k)           # these three agree with f 1980 ...
        self.assertGreater(cf.rms_of(e, ('foot',)), 10.0)         # ... the net's foot does not
        j = cf.judge(self.wrong, self.obs)
        self.assertFalse(j['ok']); self.assertEqual(j['reason'], 'fit_poor')
        self.assertGreater(j['checks']['lines']['foot'], cf.MAX_LINE)

    def test_the_foot_is_in_the_fit(self):
        """Without the foot, a fit from the wrong lens stays there; with it (and exact lines), it finds the lens."""
        three = {k: self.obs[k] for k in ('service', 'centre', 'tape')}
        c = cf.fit_camera(three, self.wrong); c = cf.fit_camera(three, c)
        self.assertGreater(c.f, 1500)
        four = dict(three, foot=self.obs['foot'])
        c = cf.fit_camera(four, self.wrong); c = cf.fit_camera(four, c)
        self.assertLess(abs(c.f - 880) / 880, 0.02)
        self.assertLess(np.abs(cf.key_points(c)[:6] - cf.key_points(self.cam)[:6]).max(), 3.0)

    def test_wrong_lens_start_converges_or_refuses(self):
        """From the wrong lens, on lines with 0.7 px of noise: all lines give the right lens and a sure court; without
        the walls the lens is not fixed, and the court is not sure."""
        c = cf.fit_camera(self.noisy, self.wrong); c = cf.fit_camera(self.noisy, c)
        self.assertLess(abs(c.f - 880) / 880, 0.03)
        self.assertLess(np.abs(cf.key_points(c)[:6] - cf.key_points(self.cam)[:6]).max(), 4.0)
        self.assertTrue(cf.judge(c, self.noisy)['ok'])
        nowalls = {k: v for k, v in self.noisy.items() if k not in ('left', 'right')}
        c = cf.fit_camera(nowalls, self.wrong); c = cf.fit_camera(nowalls, c)
        self.assertFalse(cf.judge(c, nowalls)['ok'])

    def test_cameras_on_net_keep_the_foot(self):
        """Each focal length of the search gives cameras that put the foot and the service line where they are."""
        L = {k: cf.fit_line(self.obs[k]) for k in ('service', 'centre', 'tape', 'foot')}
        mid = {k: self.obs[k][np.abs(self.obs[k][:, 0] - 960) < 500] for k in ('service', 'foot')}    # the lens's middle
        for f in (700.0, 880.0, 1200.0):
            cams = cf.cameras_on_net(f, L['service'], L['centre'], L['foot'], L['tape'])
            self.assertTrue(cams, f)
            for _, c in cams:
                e = cf.line_errors(c, mid)
                self.assertLess(max(cf.rms_of(e, (k,)) for k in e), 1.5, f)
        tilt, c = cf.cameras_on_net(880.0, L['service'], L['centre'], L['foot'], L['tape'])[0]
        self.assertLess(np.abs(cf.key_points(c)[:6] - cf.key_points(self.cam)[:6]).max(), 8.0)      # a start: the fit ends it

    def test_rival_of(self):
        a, b = cf.Camera(TRUE_CAM), self.wrong
        self.assertEqual(cf.rival_of([(True, 100.0, a, {}), (True, 90.0, b, {})]), 0.9)      # elsewhere, as good
        self.assertIsNone(cf.rival_of([(True, 100.0, a, {}), (True, 90.0, a, {})]))          # the same court
        self.assertIsNone(cf.rival_of([(True, 100.0, a, {}), (True, 50.0, b, {})]))          # far worse
        self.assertIsNone(cf.rival_of([(True, 100.0, a, {}), (False, 99.0, b, {})]))         # does not fit the lines
        self.assertIsNone(cf.rival_of([(True, 0.0, a, {}), (True, 0.0, b, {})]))             # no walls: no share of 0

    def test_one_strong_wall_does_not_hide_a_weak_one(self):
        """A left wall on a strong edge and a right wall on almost none: the fitted camera's score must be 0."""
        from unittest import mock
        pts = (np.zeros((10, 2)), np.tile([1.0, 0.0], (10, 1)))
        edges = iter([np.full(10, 255.8), np.full(10, 11.8)] * 2)
        with mock.patch.object(cf, '_wall_points', return_value=pts), \
             mock.patch.object(cf, '_best_edge', side_effect=lambda *a, **k: (next(edges), None)):
            self.assertAlmostEqual(cf.wall_score(None, None, None, 2), 133.8, places=1)
            self.assertEqual(cf.wall_score(None, None, None, 2, both=True), 0.0)

    def test_low_wall_score_is_refused(self):
        """Lines that fit perfectly, but walls on no edge: the walls do not fix the lens, so not sure."""
        self.assertTrue(cf.judge(self.cam, self.noisy, wall=cf.MIN_WALL_SCORE + 1)['ok'])
        j = cf.judge(self.cam, self.noisy, wall=cf.MIN_WALL_SCORE / 10)
        self.assertFalse(j['ok']); self.assertEqual(j['reason'], 'walls_not_found')


class MadeUpCourt(unittest.TestCase):
    """The whole finder on drawn pictures."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(TRUE_CAM)
        cls.frames = [draw_court(cls.cam, seed=i) for i in range(9)]

    def test_finds_the_court(self):
        rep = cf.find_court(self.frames)
        rep.pop('_whole')
        self.assertEqual(rep['status'], 'ok', (rep['reason'], rep['detail']))
        c = rep['court']; want = cf.court_fields(self.cam)
        for k in ('NET_FOOT_Y', 'FAR_TOP_Y', 'POST_L', 'POST_R', 'FAR_L0', 'FAR_R0', 'WALL_OUT_Y'):
            self.assertLessEqual(abs(c[k] - want[k]), 6, k)
        self.assertLess(abs(c['camera']['f'] - self.cam.f) / self.cam.f, 0.05)
        self.assertIn('foot', rep['checks']['lines'])            # the net's foot is one of the fitted lines

    def test_net_is_found_without_camera(self):
        """The foot (where the mesh meets the floor) and the band's middle, from the picture alone: the clearest foot
        first, and the white band among its candidates (a dark stripe may be one too: the walls decide)."""
        bg = cf.background(self.frames)
        w, th = cf.white_map(bg, tophat=True); t = cf._thresh(w)
        svc = cf.find_service_line(w, t, near_floor=th)['line']; ctr = cf.find_centre_line(w, t, svc)['line']
        nets = cf.find_net(bg, svc, ctr)
        x = np.linspace(700, 1200, 6)
        foot = self.cam.project(np.c_[np.linspace(2, 8, 50), np.full(50, cf.NET_Y)])
        band = self.cam.project(cf.tape_points(41, self.cam.sag))
        self.assertLess(np.abs(cf._y_at(nets[0]['foot']['line'], x) - np.interp(x, foot[:, 0], foot[:, 1])).max(), 1.5)
        off = lambda n: np.abs(cf._y_at(n['band']['line'], x) - np.interp(x, band[:, 0], band[:, 1])).max()
        net = min(nets, key=off)
        self.assertLess(off(net), 3.0)
        self.assertEqual(net['band']['colour'], 'bright')

    def test_black_band(self):
        """A black band (the white top-hat sees nothing there) is found as a dark stripe, and the court is sure."""
        frames = [draw_court(self.cam, seed=i, band=30.0) for i in range(9)]
        rep = cf.find_court(frames); whole = rep.pop('_whole')
        self.assertEqual(rep['status'], 'ok', (rep['reason'], rep['detail']))
        self.assertLessEqual(abs(rep['court']['NET_FOOT_Y'] - cf.court_fields(self.cam)['NET_FOOT_Y']), 3)
        self.assertLess(abs(rep['court']['camera']['f'] - self.cam.f) / self.cam.f, 0.05)

    def assert_right_or_not_sure(self, rep):
        """Never a confident wrong camera: either not sure, or the right lens and the right court."""
        if rep['status'] == 'ok':
            self.assertLess(abs(rep['court']['camera']['f'] - self.cam.f) / self.cam.f, 0.05)
            self.assertLessEqual(abs(rep['court']['NET_FOOT_Y'] - cf.court_fields(self.cam)['NET_FOOT_Y']), 3)
            self.assertLessEqual(abs(rep['court']['POST_L'] - cf.court_fields(self.cam)['POST_L']), 6)
        else:
            self.assertNotIn('court', rep)

    def test_black_band_over_dark_mesh(self):
        """A black band over a dark mesh (x0.55): a weak dark stripe beside the bright floor seen over it. The bright
        floor must not be taken for the band with a confident wrong lens."""
        frames = [draw_court(self.cam, seed=i, band=30.0, mesh=0.55) for i in range(9)]
        rep = cf.find_court(frames); rep.pop('_whole')
        self.assert_right_or_not_sure(rep)

    def test_band_off_by_18_px(self):
        """The band's samples 18 px too high or too low: the lens that fits them puts the walls on nothing."""
        orig = cf.find_net
        for dy in (-18.0, 18.0):
            def shifted(*a, **k):
                nets = orig(*a, **k)
                for n in nets:
                    L = n['band']['line'].copy(); L[2] -= L[1] * dy
                    n['band'] = dict(n['band'], line=L, pts=n['band']['pts'] + [0, dy])
                return nets
            cf.find_net = shifted
            try:
                rep = cf.find_court(self.frames); rep.pop('_whole')
            finally:
                cf.find_net = orig
            with self.subTest(dy=dy):
                self.assert_right_or_not_sure(rep)

    def test_no_walls_is_not_sure(self):
        """The floor goes on past both walls: nothing fixes the lens (noise must give no wall samples)."""
        frames = [draw_court(self.cam, seed=i, outside=120.0) for i in range(9)]
        rep = cf.find_court(frames); rep.pop('_whole')
        self.assertEqual(rep['status'], 'not_sure'); self.assertEqual(rep['reason'], 'walls_not_found')
        self.assertNotIn('court', rep)

    def test_two_courts_is_not_sure(self):
        """Two cameras put the service line, the centre line and the whole net in the same place, but their side walls
        differ (f 880 and 1056). Both pairs of wall feet are drawn the same way, as thin dark lines with the floor on
        both sides: nothing tells them apart, so the finder must say "not sure" and write no court."""
        L = lambda P: cf.fit_line(self.cam.project(P))
        svc, ctr = L(cf._seg((0, cf.SVC_Y, 0), (10, cf.SVC_Y, 0), 10)), L(cf._seg((5, cf.SVC_Y, 0), (5, cf.NET_Y, 0), 10))
        foot, tape = L(cf._seg((0, cf.NET_Y, 0), (10, cf.NET_Y, 0), 10)), L(cf.tape_points(11))
        other = cf.cameras_on_net(1.2 * self.cam.f, svc, ctr, foot, tape)[0][1]
        self.assertGreater(np.abs(cf.key_points(other)[:6] - cf.key_points(self.cam)[:6]).max(), 25)
        XA, YA, okA = floor_xy(self.cam); XB, YB, _ = floor_xy(other)
        near = okA & (YA >= -1) & (YA <= cf.NET_Y)
        frames = []
        for i in range(9):
            img = draw_court(self.cam, seed=i).astype(np.float32)
            img[near & ((XA < 0) | (XA > 10))] = 120.0           # the floor goes on past both walls
            for X in (XA, XB):
                img[near & (((X > -0.08) & (X < 0)) | ((X > 10) & (X < 10.08)))] = 60.0
            frames.append(cv2.cvtColor(np.clip(img[..., 0], 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR))
        rep = cf.find_court(frames); rep.pop('_whole')
        self.assertEqual(rep['status'], 'not_sure')
        self.assertEqual(rep['reason'], 'fit_poor'); self.assertIn('second court', rep['detail'])
        self.assertNotIn('court', rep)

    def test_phone_that_moved(self):
        M = np.float32([[1, 0, 24], [0, 1, 12]])
        frames = self.frames[:6] + [cv2.warpAffine(f, M, (1920, 1080), borderMode=cv2.BORDER_REPLICATE) for f in self.frames[6:]]
        rep = cf.find_court(frames)
        self.assertEqual(rep['status'], 'not_sure'); self.assertEqual(rep['reason'], 'moved')

    def test_no_court(self):
        rng = np.random.default_rng(1)
        frames = [np.clip(rng.normal(120, 20, (1080, 1920, 3)), 0, 255).astype(np.uint8) for _ in range(9)]
        rep = cf.find_court(frames)
        self.assertEqual(rep['status'], 'not_sure'); self.assertEqual(rep['reason'], 'lines_not_found')

    def test_video_without_ffmpeg(self):
        """No ffprobe, or a file that is no film: no frames and a reason, no crash."""
        orig = cf._ffbin
        cf._ffbin = lambda name: '/nonexistent/' + name
        try:
            frames, why = cf.video_frames('/nonexistent/film.mov')
        finally:
            cf._ffbin = orig
        self.assertEqual(frames, []); self.assertIn('cannot run', why)
        frames, why = cf.video_frames(os.path.abspath(__file__))
        self.assertEqual(frames, []); self.assertTrue(why)

    def test_too_few_frames(self):
        rep = cf.find_court(self.frames[:2])
        self.assertEqual(rep['reason'], 'too_few_frames')

    def test_majority_consensus(self):
        base = np.array([[500.0, 450.0], [1310.0, 450.0], [720.0, 368.0], [1130.0, 368.0], [960.0, 600.0], [960.0, 800.0]])
        p0_outlier = base + np.array([0.0, -45.0])
        p1_good = base.copy()
        p2_good = base + np.array([6.0, 12.0])
        self.assertEqual(cf._majority_consensus([(0, p0_outlier), (1, p1_good), (2, p2_good)], max_spread=20.0), [1, 2])
        # Reject when all 3 parts disagree by > 20 px.
        p2_far = base + np.array([25.0, 25.0])
        self.assertEqual(cf._majority_consensus([(0, p0_outlier), (1, p1_good), (2, p2_far)], max_spread=20.0), [])
        # Reject when fewer than a strict majority of parts succeeded.
        self.assertEqual(cf._majority_consensus([(0, None), (1, p1_good), (2, None)], max_spread=20.0), [])


if __name__ == '__main__':
    unittest.main()
