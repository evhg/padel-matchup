"""Tests of the court finder (court_find.py).

run: python -m unittest scripts/highlights/test_court_find.py      (numpy, scipy, opencv-python-headless; about 10 minutes)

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
- made-up films (DrawnFilm): drawn courts with a slide of the phone, a change of the light or a bad stretch in them, for
  the whole of find_court_exact.
"""
import json, math, os, shutil, subprocess, sys, tempfile, unittest, unittest.mock, warnings
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_file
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


def draw_court(cam, seed=0, size=(1920, 1080), band=235.0, mesh=0.85, outside=60.0, corners=False, fine=1, strand=0.3, noise=4.0):
    """A made-up picture of a padel court seen by cam (k1 = 0): every pixel's ray meets the floor or the net (a mesh
    over a cord at its foot, and a band of the brightness `band` on top). mesh: how much the net darkens what is seen
    through it (0.85: a see-through mesh as on the films; 0.55: a dark one); outside: the floor outside the walls (120,
    the court's own grey: no walls to see); corners: a far wall 3 m high (grey 150) with a dark post, 6 cm wide, just
    outside each far corner. strand: how thick the net's strands are (of the 4.5 cm between them); noise: the sensor's. fine: each pixel is the mean of
    fine x fine rays, blurred a little, as a lens and a sensor give it; with 1 it is one ray, and a far line thinner than a pixel is there
    or not by chance, or a strand of the net hides all of it: no camera makes such a picture."""
    W, H = size; rng = np.random.default_rng(seed)
    if fine > 1:                                       # some rows at a time: the memory of one plain picture
        img = np.concatenate([cv2.resize(_draw(cam, (W, H), np.arange(a * fine, min(H, a + H // 9) * fine), fine, band, mesh, outside, corners, strand), (W, min(H, a + H // 9) - a),
                                         interpolation=cv2.INTER_AREA) for a in range(0, H, H // 9)]); img = cv2.GaussianBlur(img, (0, 0), 0.7)
    else: img = _draw(cam, size, np.arange(H), 1, band, mesh, outside, corners, strand)
    img += rng.normal(0, noise, img.shape)
    return cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def _draw(cam, size, rows, fine, band, mesh, outside, corners, strand):
    """draw_court without noise: the ray of each fine pixel of these fine rows. -> grey, float"""
    W, H = size; at = lambda i: (i - (fine - 1) / 2) / fine
    u, v = np.meshgrid(at(np.arange(W * fine, dtype=float)), at(rows.astype(float)))   # pixel i at i, as cv2 samples it
    nx, ny = (u - W / 2) / cam.f, (v - H / 2) / cam.f
    if cam.k1:                                         # undo the lens bend: the ray of each pixel
        ux, uy = nx.copy(), ny.copy()
        for _ in range(30):
            k = 1 + cam.k1 * (ux ** 2 + uy ** 2); ux, uy = nx / k, ny / k
        nx, ny = ux, uy
    d_cam = np.stack([nx, ny, np.ones_like(u)], -1)
    d = d_cam @ cam.R                                 # world directions (rows of R.T)
    C = cam.C
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d[..., 2] < 0, -C[2] / d[..., 2], np.inf)
    X, Y = C[0] + s * d[..., 0], C[1] + s * d[..., 1]
    img = np.full(u.shape, 175.0)                     # the hall above the floor
    floor = np.isfinite(s)
    court = floor & (X >= 0) & (X <= 10) & (Y >= 0) & (Y <= 20)
    img[floor] = outside                              # outside the walls: dark
    img[court] = 120.0
    if corners:
        with np.errstate(divide='ignore', invalid='ignore'):
            sw = (cf.FAR_Y - C[1]) / d[..., 1]
        Xw, Zw = C[0] + sw * d[..., 0], C[2] + sw * d[..., 2]
        hit = (sw > 0) & ((sw < s) | ~np.isfinite(s)) & (Zw >= 0) & (Zw <= 3.0)
        img[hit & (Xw >= 0) & (Xw <= 10)] = 150.0
        img[hit & (((Xw >= -0.06) & (Xw < 0)) | ((Xw > 10) & (Xw <= 10.06)))] = 40.0
        with np.errstate(divide='ignore', invalid='ignore'):     # posts at the near corners too (no wall drawn there)
            s0 = (0.0 - C[1]) / d[..., 1]
        X0, Z0 = C[0] + s0 * d[..., 0], C[2] + s0 * d[..., 2]
        img[(s0 > 0) & ((s0 < s) | ~np.isfinite(s)) & (Z0 >= 0) & (Z0 <= 3.0) & (((X0 >= -0.06) & (X0 < 0)) | ((X0 > 10) & (X0 <= 10.06)))] = 40.0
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
        wire = ((Xn / 0.045) % 1 < strand) | ((Zn / 0.045) % 1 < strand) | (Zn < 0.02)
    img[net & wire] *= 0.6
    img[net & (Zn > top - 0.05)] = band              # the band, white or black
    return img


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



# ---------------------------------------------------------------------------------------------------------------
# the exact camera (find_court_exact): synthetic cameras with known answers

CAM4K = [1663.6, 4.993, 0.085, 1.741, math.radians(-0.608), math.radians(-0.412), math.radians(0.337), -0.0005]


def exact_groups(cam, noise=0.3, seed=0, plumbs=True, n=40):
    """The feature groups that cam (the film's own size) sees, every sample moved by Gaussian noise (px)."""
    rng = np.random.default_rng(seed); W, H = cam.size; out = {}
    for name, P3 in cf.LINES3.items():
        D = P3 if name != 'net_top' else cf.top_points(200)
        if name != 'net_top':
            a, b = P3[0], P3[-1]; D = cf._seg(a + 0.05 * (b - a), b - 0.05 * (b - a), 300)
        q, ok = cam.project(D, ok=True); q = q[ok]
        q = q[(q[:, 0] > 40) & (q[:, 0] < W - 40) & (q[:, 1] > 40) & (q[:, 1] < H - 40)]
        if len(q) < 5: continue
        q = q[np.linspace(0, len(q) - 1, min(n, len(q))).astype(int)]
        out[name] = dict(kind='line', P3=P3, pts=q + rng.normal(0, noise, q.shape))
    if plumbs:
        for k, (wall, s) in enumerate([('X0', 6.0), ('X0', 8.0), ('X10', 6.0), ('X10', 8.0), ('Y20', 2.0), ('Y20', 8.0), ('X0', 1.5), ('X10', 1.5)]):
            B = (0.0, s) if wall == 'X0' else (10.0, s) if wall == 'X10' else (s, cf.FAR_Y)
            Z = np.linspace(0.3, 3.0, 25)
            q, ok = cam.project(np.c_[np.full(25, B[0]), np.full(25, B[1]), Z], ok=True)
            q = q[ok & (q[:, 0] > 40) & (q[:, 0] < W - 40) & (q[:, 1] > 40) & (q[:, 1] < H - 40)]
            if len(q) >= 8:
                out[f'plumb_{k}'] = dict(kind='plumb', wall=wall, s=s + rng.normal(0, 0.3), pts=q + rng.normal(0, noise, q.shape))
    return out


def off_camera(cam):
    """A start off the true camera as the coarse finder leaves it: 3% in f, 5 cm in height, 0.3 deg in pitch."""
    p = cam.p.copy(); p[0] *= 1.03; p[3] += 0.05; p[2] -= 0.1; p[5] += math.radians(0.3); p[4] += math.radians(0.2); p[6] -= math.radians(0.2)
    return cf.Camera(p, cam.size)


class Exact(unittest.TestCase):
    """The exact fit, its spread and its checks, on synthetic cameras with known answers."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(CAM4K, (3840, 2160))

    def run_fit(self, groups, boot=30):
        cam, g, keep, e = cf.fit_robust(groups, off_camera(self.cam))
        unc = cf.uncertainty(cf.bootstrap(g, keep, cam, boot), cam)
        ok, why = cf.exact_judge(cam, g, keep, e, unc, saw(self.cam, 1.0))
        return cam, unc, ok, why

    def test_recovers_f_height_pitch(self):
        """A low phone (1.74 m, pitch -0.4 deg) as on IMG_7826: f within 0.2%, height within 1 cm, pitch within
        0.02 deg, the distance from the glass (free) within 3 cm; the spread is small and the checks pass."""
        cam, unc, ok, why = self.run_fit(exact_groups(self.cam))
        self.assertLess(abs(cam.f / self.cam.f - 1), 0.002)
        self.assertLess(abs(cam.C[2] - self.cam.C[2]), 0.01)
        self.assertLess(abs(math.degrees(cam.p[5] - self.cam.p[5])), 0.02)
        self.assertLess(abs(cam.C[1] - self.cam.C[1]), 0.03)
        self.assertLess(np.abs(cf.key_points(cam) - cf.key_points(self.cam)).max(), 1.5)
        self.assertTrue(ok, why)
        self.assertLess(unc['Z_m']['sd'], 0.015); self.assertLess(unc['pitch_deg']['sd'], 0.035)   # the net's height is in it, and walls that are not parallel

    def test_recovers_a_high_phone(self):
        """A high phone looking down (2.2 m, pitch 12 deg, as on IMG_7788): the same tolerances."""
        true = cf.Camera([1690.0, 4.9, 0.02, 2.2, math.radians(1.0), math.radians(12.0), math.radians(0.6), 0.001], (3840, 2160))
        p = true.p.copy(); p[0] *= 0.97; p[3] -= 0.06; p[5] -= math.radians(0.4)
        cam, g, keep, e = cf.fit_robust(exact_groups(true, seed=3), cf.Camera(p, true.size))
        self.assertLess(abs(cam.f / true.f - 1), 0.002)
        self.assertLess(abs(cam.C[2] - true.C[2]), 0.01)
        self.assertLess(abs(math.degrees(cam.p[5] - true.p[5])), 0.02)

    def test_plumb_lines_carry_no_height(self):
        """A plumb line's place along its wall is free: its start may be 1 m off and the camera is still found."""
        g = exact_groups(self.cam, seed=1)
        for n in g:
            if g[n]['kind'] == 'plumb': g[n]['s'] += 1.0
        cam, unc, ok, why = self.run_fit(g)
        self.assertLess(abs(cam.f / self.cam.f - 1), 0.002); self.assertTrue(ok, why)

    def test_wall_edges_inside_their_walls(self):
        """Every wall foot edge 6 cm inside its wall (a kick plate): the camera is still found (f within 0.3%, height
        within 1.5 cm) and each wall's inset comes out near 6 cm."""
        g = exact_groups(self.cam, seed=8)
        walls = [n for n in cf.WALL_PLANE if cf.WALL_PLANE[n] != 'Z']
        for n in walls:
            if n in g:
                Q, ok = self.cam.project(cf._inset(g[n]['P3'], cf.WALL_PLANE[n], 0.06), ok=True)
                g[n]['pts'] = np.array([Q[ok][np.argmin(np.linalg.norm(Q[ok] - q, axis=1))] for q in g[n]['pts']])
        cam, unc, ok, why = self.run_fit(g)
        self.assertLess(abs(cam.f / self.cam.f - 1), 0.003); self.assertLess(abs(cam.C[2] - self.cam.C[2]), 0.015)
        ins = [g[n].get('inset') for n in walls if n in g]
        self.assertTrue(all(i is not None and abs(i - 0.06) < 0.02 for i in ins), ins)

    def test_a_wrong_band_edge_is_set_aside(self):
        """The band's bottom edge taken for its top (6 px under it): the camera is still right (f within 0.2%,
        height within 1 cm; the net's top is then set aside or outweighed) or not sure, never confidently wrong."""
        g = exact_groups(self.cam, seed=2); g['net_top']['pts'] = g['net_top']['pts'] + [0, 6.0]
        cam, unc, ok, why = self.run_fit(g)
        self.assertTrue(ok or why)
        if ok:
            self.assertLess(abs(cam.f / self.cam.f - 1), 0.002); self.assertLess(abs(cam.C[2] - self.cam.C[2]), 0.01)

    def test_one_line_across_is_failed(self):
        """Only one line across the court (the near service line) and no corner: the length and the width are
        not measured, so not sure, whatever the fit says."""
        g = {k: v for k, v in exact_groups(self.cam, seed=4).items() if k not in cf.ACROSS or k == 'near_service'}
        g = {k: v for k, v in g.items() if k not in cf.CORNERS}
        cam, unc, ok, why = self.run_fit(g)
        self.assertFalse(ok); self.assertTrue(any('lines across' in w for w in why) and any('corner' in w for w in why), why)

    def test_few_noisy_features_are_failed(self):
        """Six samples a group, 2.5 px of noise, no plumb lines: the error or the spread is over its limit."""
        g = exact_groups(self.cam, noise=2.5, seed=5, plumbs=False, n=6)
        cam, unc, ok, why = self.run_fit(g)
        self.assertFalse(ok, (unc, why))

    def assertTrueOrNotSure(self, cam, unc, ok, why, true, what):
        """The finish line of the review: the true camera within 3 stated standard deviations, or "not sure"."""
        if not ok: self.assertTrue(why, what); return False
        for i, k in enumerate(('f_px', 'X_m', 'Y_m', 'Z_m', 'yaw_deg', 'pitch_deg', 'roll_deg')):
            t = math.degrees(true.p[i]) if k.endswith('deg') else true.p[i]
            self.assertLess(abs(unc[k]['val'] - t), 3 * unc[k]['sd'], (what, k, unc[k], t))
        return True

    def warped(self, warp, seed=10):
        """The features of a court that is not the book's: warp(group, court points) -> where they really are."""
        rng = np.random.default_rng(seed); out = {}
        for n, P3 in cf.LINES3.items():
            a, b = P3[0], P3[-1]; D = cf.top_points(200) if n == 'net_top' else cf._seg(a + 0.05 * (b - a), b - 0.05 * (b - a), 300)
            q, ok = self.cam.project(warp(n, np.array(D, float)), ok=True); q = q[ok]
            q = q[(q[:, 0] > 40) & (q[:, 0] < 3800) & (q[:, 1] > 40) & (q[:, 1] < 2120)]
            if len(q) >= 5: q = q[np.linspace(0, len(q) - 1, 40).astype(int)]; out[n] = dict(kind='line', P3=P3, pts=q + rng.normal(0, 0.3, q.shape))
        return out

    def test_a_court_off_the_book_is_within_the_spread(self):
        """Review 1, blocker 6: a net 2 cm low or high, a court of 19.90 or 20.15 m, and one 15 cm narrower. The points
        fit well, so the noise alone gives a tiny spread; the stated one must hold the truth, or the tool is not sure."""
        def net(dz): return lambda n, P: P + [0, 0, dz] if n == 'net_top' else P
        def length(L): return lambda n, P: P * [1, L / 20.0, 1]
        def width(W): return lambda n, P: (P - [5, 0, 0]) * [W / 10.0, 1, 1] + [5, 0, 0]
        sure = 0
        for what, warp in (('net -2 cm', net(-0.02)), ('net +2 cm', net(0.02)), ('19.90 m', length(19.9)), ('20.15 m', length(20.15)), ('9.85 m wide', width(9.85))):
            sure += self.assertTrueOrNotSure(*self.run_fit(self.warped(warp)), self.cam, what)
        self.assertGreaterEqual(sure, 2)               # "not sure" for all of them would be no answer

    def test_a_second_bend_term_is_within_the_spread(self):
        """Review 1, blocker 6: a lens with a second bend term (k2), which one term cannot follow."""
        for k1, k2 in ((-0.01, 0.005), (-0.03, 0.015), (-0.08, 0.04)):
            true = cf.Camera([*CAM4K[:7], k1], (3840, 2160)); true.k2 = k2
            cam, unc, ok, why = self.run_fit(exact_groups(true, seed=17))
            self.assertTrueOrNotSure(cam, unc, ok, why, true, (k1, k2))

    def test_a_line_is_known_where_its_samples_lie(self):
        """The spread of a painted line's own picture (lines_px) does not take the step that leaves this line out: on
        IMG_7826 two runs with nearly the same samples gave 1.3 and 3.1 px at the near end of the centre line, as that
        step passed 2 sigma or not. The camera's own spread keeps the step."""
        g = exact_groups(self.cam, seed=3); cam, g, keep, e = cf.fit_robust(g, off_camera(self.cam)); fp = cf.feature_points(g, keep)
        real = cf.spread_parts; cov, steps, excess = real(g, keep, cam); step = np.zeros(len(cov)); step[1] = 0.02      # 2 cm aside
        cf.spread_parts = lambda *a: (cov, dict(steps, centre_near=step), dict(excess, centre_near=2.3))
        try:
            b = cf.bootstrap(g, keep, cam, 60); full, own = (cf.uncertainty(b, cam, fp, o) for o in (None, cf.own_draws(g, keep, cam, 60)))
        finally: cf.spread_parts = real
        self.assertGreater(full['lines_px']['sd_max'], 3.0); self.assertLess(own['lines_px']['sd_max'], cf.EX_FLOOR_SD)
        self.assertEqual(own['floor_px'], full['floor_px']); self.assertEqual(own['X_m'], full['X_m'])

    def test_a_line_off_as_a_whole_is_not_sure(self):
        """Review 1, blocker 6 (c): a painted line measured 4 px off everywhere (a shadow along it): the errors have a
        pattern, so the court is not sure, or the true camera is inside the spread."""
        g = exact_groups(self.cam, seed=15); g['far_service']['pts'] = g['far_service']['pts'] + [0, 4.0]
        cam, unc, ok, why = self.run_fit(g)
        self.assertFalse(ok); self.assertTrue(any('far_service' in w or 'near and the far' in w for w in why), why)

    def test_the_near_and_the_far_half_are_two_solves(self):
        """Review 1, blocker 5: the check inside the film shares no feature between its two solves. On one court they
        agree; with the near half of another court (the net and all before it 6% larger in the picture) they do not."""
        g = exact_groups(self.cam, seed=3); cam, g2, keep, e = cf.fit_robust(g, off_camera(self.cam))
        self.assertLess(cf.split_check(g2, keep, cam, 20)['sigmas'], cf.EX_LOO_MAX)
        g = exact_groups(self.cam, seed=3)
        for n in cf.NEAR_HALF:
            if n in g: g[n]['pts'] = (g[n]['pts'] - self.cam.c) * 1.06 + self.cam.c      # at 4% the answer is at the limit itself: 3.16 on a Mac, 2.93 on Linux, 2.92 with 80 draws; at 6% it is 4.6
        keep = {n: np.ones(len(v['pts']), bool) for n, v in g.items()}
        self.assertGreater(cf.split_check(g, keep, self.cam, 20)['sigmas'], cf.EX_LOO_MAX)

    def test_a_split_check_that_did_not_run_is_said(self):
        """Review 2, smaller point 3: with fewer than 3 lines in a half there is no split check; the result says so."""
        g = exact_groups(self.cam, seed=3); cam, g2, keep, e = cf.fit_robust(g, off_camera(self.cam)); info = {}
        cf.exact_judge(cam, g2, keep, e, None, None, info); self.assertLess(info['split_check']['sigmas'], cf.EX_LOO_MAX)
        for n in ('wall_left_near', 'wall_right_near', 'wall_near', 'net_foot'): g2.pop(n, None)
        cf.exact_judge(cam, g2, keep, e, None, None, info)
        self.assertEqual(info['split_check'], 'not possible: the near half has 2 of the 3 lines it needs')

    def test_the_seed_is_not_a_witness(self):
        """Review 1, blocker 5: exact_camera hands the judge only rough courts it did not start from. The start is in
        the list here (as a caller could do) and must not come through."""
        seen = []; judge, measure = cf.exact_judge, cf.measure_features
        def spy(cam, groups, keep, e, unc, coarse=None, info=None, **more):
            seen.append(list(coarse if isinstance(coarse, (list, tuple)) else [coarse])); return judge(cam, groups, keep, e, unc, coarse, info, **more)
        start = off_camera(self.cam); other = cf.Camera(self.cam.p, self.cam.size)
        class Store: size = (3840, 2160)
        cf.exact_judge = spy; cf.measure_features = lambda *a, **k: (exact_groups(self.cam, seed=6), 20.0)
        try: cf.exact_camera(Store(), start, boot=5, coarse=[start, other])
        finally: cf.exact_judge, cf.measure_features = judge, measure
        self.assertEqual(len(seen), 1); self.assertFalse(any(c is start for c in seen[0])); self.assertTrue(any(c is other for c in seen[0]))

    def test_a_rough_court_vetoes_as_far_as_it_is_good(self):
        """A rough court that is itself far off the lines it saw, and over 40 px (4K) off on the floor, says nothing against an exact camera that
        lies on those lines. One that saw other lines does. Two of them: the camera must agree with both. One that says nothing of its
        lines proves nothing."""
        g = exact_groups(self.cam, seed=6); cam, g, keep, e = cf.fit_robust(g, off_camera(self.cam)); unc = cf.uncertainty(cf.bootstrap(g, keep, cam, 10), cam)
        judge = lambda *c: cf.exact_judge(cam, g, keep, e, unc, list(c)); n = lambda why: sum('coarse court' in w for w in why)
        own = saw(self.cam, 1.0); poor = turned_by(self.cam, 0.0, 1.5); poor.samples = own.samples; self.assertGreater(cf.floor_apart(cam, poor), cf.EX_COARSE_PX); d, o = cf.rough_fit(cam, poor); self.assertGreater(o, 2 * d)
        self.assertEqual(judge(own, poor), (True, []))
        far, other = saw(turned_by(self.cam, 2.0), 1.0), saw(turned_by(self.cam, -2.0), 1.0); ok, why = judge(far, own); self.assertFalse(ok); self.assertEqual(n(why), 1, why)
        ok, why = judge(far, other); self.assertFalse(ok); self.assertEqual(n(why), 2, why)
        ok, why = judge(cf.Camera(self.cam.p, self.cam.size)); self.assertFalse(ok); self.assertEqual(n(why), 1, why)

    def test_side_walls_taken_too_wide(self):
        """A bright strip half a metre outside each side wall, taken for the wall's foot by a phone low on the glass: every other check
        passes, because the paint says nothing about the court's width, and the walls would lie 150 px (4K) off. Only the court that the rough finder
        saw refuses it."""
        true = phone('low', (1920, 1080)); im = beside(true, 0.5); st = cf.TileStore([[im]], true.size); sol = cf.solve(im); self.assertTrue(sol['ok'], sol)
        wide = lambda x: -0.5 + 1.1 * x; wrong = locked_on(true, [((x, y, 0.0), (wide(x), y, 0.0)) for x in (0, 2.5, 5, 7.5, 10) for y in (3.05, 6.5, 10, 13.5, 16.95, 20)])
        free, held = (cf.exact_camera(st, wrong, 'bright', im, 40, None, c) for c in (None, [cf.rough_court(sol, true.size)]))
        self.assertTrue(free['ok'], free['why']); self.assertGreater(cf.floor_apart(free['camera'], true) * 2, 50); self.assertFalse(held['ok']); self.assertEqual(len(held['why']), 1); self.assertIn('not the same court', held['why'][0])
        r = cf.exact_camera(st, true, 'bright', im, 40, None, [cf.rough_court(sol, true.size)]); self.assertFalse(any('coarse' in w for w in r['why']), r['why'])
        self.assertNoFreePass(true, free['camera'], 150)

    def assertNoFreePass(self, true, wrong, px):
        """A rough court with so much noise (RMS near MAX_RMS) that this wrong camera lies less than three times as far off its lines as
        it does itself is still a witness: each of its lines says, in cm on the floor, that the camera is wrong. The true camera agrees with it."""
        self.assertAlmostEqual(cf.floor_apart(wrong, true) * 3840 / true.size[0], px, delta=0.12 * px); passed = 0
        for noise in (2.6, 3.7, 3.9):
            for seed in range(6):
                k = saw(true, noise, seed); d, own = cf.rough_fit(wrong, k); passed += own <= cf.MAX_RMS and d <= cf.EX_ROUGH * own
                self.assertIsNotNone(cf.rough_off(wrong, k), (noise, seed, d, own)); self.assertIsNone(cf.rough_off(true, k), (noise, seed))
                if d <= cf.EX_ROUGH * own: self.assertIn('wall foot', cf.rough_off(wrong, k))
        self.assertGreater(passed, 0)               # the first limit alone lets it through

    def test_a_court_too_narrow_and_a_rough_court_with_much_noise(self):
        """Review of 24 December 2026, blocker 1: a court painted 35 or 50 cm too narrow, 68 and 96 px (4K) off on the floor of the films' own place."""
        for name, w, px in (('film', 9.65, 68), ('film', 9.5, 96)):
            with self.subTest(w):
                self.cam = phone(name); wrong = self.run_fit(self.warped(lambda n, P: (P - [5, 0, 0]) * [w / 10.0, 1, 1] + [5, 0, 0]))[0]; self.assertNoFreePass(self.cam, wrong, px)

    def test_a_poor_rough_court_does_not_refuse_the_right_camera(self):
        """Five phones, rough courts of every quality the finder lets through (MAX_RMS), half of them with one wall taken 3 to 6 px (1920) aside: the
        right camera is their court. What the rough finder takes for the net's foot lies 12 to 14 cm (2 px) off on three films: that is no other court."""
        for name in ('film', 'low', '1x_close', 'high', 'side'):
            true = phone(name); rng = np.random.default_rng(5)
            for k in range(30):
                c = saw(true, rng.uniform(0.5, 3.6), k)
                if k % 2: c.samples['right'] = c.samples['right'] + [rng.uniform(3.0, 6.0), 0.0]
                fit = cf.fit_camera(c.samples, cf.scaled(true, (1920, 1080))); q = cf.rough_court(dict(camera=fit, samples=c.samples), true.size)
                if cf.rough_fit(true, q)[1] <= cf.MAX_RMS: self.assertIsNone(cf.rough_off(true, q), (name, k, cf.rough_lines(true, q)))
        true = phone('film'); c = saw(true, 1.0); c.samples['foot'] = c.samples['foot'] + [0.0, 2.0]; self.assertIsNone(cf.rough_off(true, c)); self.assertGreater(cf.rough_lines(true, c)['foot'][1], 9)
        c.samples['foot'] = c.samples['foot'] + [0.0, 2.0]; self.assertIn("net's foot", cf.rough_off(true, c))

    def test_a_fit_on_a_wrong_line_is_not_exact(self):
        """The fit starts from a court whose lines are taken for others (as a rough court that is itself wrong would start it), beside a second
        court: it finds the true one, or it is not sure. (All cases and six phones: court-repair/run7-report.md.)"""
        true = phone('film', (1920, 1080)); im = beside(true, 1.0, 12.0); st = cf.TileStore([[im]], true.size); sol = cf.solve(im); self.assertTrue(sol['ok'], sol); rough = cf.rough_court(sol, true.size)
        X = np.linspace(0, 10, 9); row = lambda y, Y, fx=lambda x: x: [((x, y, 0.0), (fx(x), Y, 0.0)) for x in X]; lines = lambda fx=lambda x: x, **o: sum([row(y, o.get(n, y), fx) for n, y in dict(near=3.05, net=10.0, far=16.95, wall=20.0).items() if o.get(n, y)], [])
        cases = {'far service line on the far wall foot': lines(far=20.0, wall=None), 'far wall foot on the far service line': lines(far=None, wall=16.95), 'net on the far service line': lines(net=16.95, far=None),
                 'near service line on the near wall foot': lines(near=0.01), 'all one line farther': row(3.05, 10.0) + row(10.0, 16.95) + row(16.95, 20.0), 'the next court': lines(lambda x: x + 12), 'one side wall of the next court': lines(lambda x: 1.2 * x)}
        starts = {k: locked_on(true, v) for k, v in cases.items()}; p = true.p.copy(); p[1], p[2], p[4] = 10 - p[1], 20 - p[2], p[4] + math.pi; starts['turned round'] = cf.Camera(p, true.size); right = 0
        for name, c in starts.items():
            r = cf.exact_camera(st, c, 'bright', im, 40, None, [rough])
            if r['ok']: right += 1; self.assertLess(cf.floor_apart(true, r['camera']) * 2, 5.0, name)
            else: self.assertTrue(r['why'], name)
        self.assertGreaterEqual(right, 2)

    def test_a_wall_foot_not_parallel_to_its_wall(self):
        """The edge found at a wall's foot runs from the plate to the frame, so it is not parallel to the wall. Its inset cannot take that, and
        a slope of 1 or 3 px is what such an edge does (LINE_BIAS): it weighs less than an error of the offset alone, the
        camera is sure, and the true one lies within three of its stated spreads."""
        cam = cf.Camera(CAM4K, (3840, 2160)); flat = {k: (cf.EX_BIAS, 0.0, 0.0) for k in cf.LINE_BIAS}
        for px in (1.0, 3.0):
            g = exact_groups(cam, seed=31); g['wall_right_far']['pts'][:, 0] += px * np.linspace(-1, 1, len(g['wall_right_far']['pts'])); c, g, keep, e = cf.fit_robust(g, off_camera(cam))
            v = cf.spread_parts(g, keep, c)[2]['wall_right_far']
            with unittest.mock.patch.object(cf, 'LINE_BIAS', flat): self.assertLess(v, 0.8 * cf.spread_parts(g, keep, c)[2]['wall_right_far'])
            b = cf.bootstrap(g, keep, c, 60); self.assertLess(np.abs((c.p[:7] - cam.p[:7]) / b.std(0, ddof=1)[:7]).max(), 3.0)
            ok, why = cf.exact_judge(c, g, keep, e, cf.uncertainty(b, c, cf.feature_points(g, keep), cf.own_draws(g, keep, c, 60))); self.assertTrue(ok, why)

    def test_the_shape_of_a_line_s_error(self):
        u = cf.line_shape(np.c_[np.linspace(100, 900, 40), np.linspace(500, 520, 40)]); self.assertTrue(np.allclose(u @ u.T, np.eye(3), atol=1e-9))
        x = np.linspace(-1, 1, 40); e = 2 + 3 * x - x * x; self.assertLess(np.abs(e - (u @ e) @ u).max(), 1e-6)
        self.assertEqual(np.linalg.norm(cf.line_shape(np.array([[0.0, 0.0], [9.0, 0.0]])), axis=1).round(6).tolist(), [1, 1, 0])


def look_at(C, target, f, size=(3840, 2160), roll=0.0, k1=0.0, lift=0.0):
    """A camera at C whose picture centre looks at target (court metres; lift: the target that far above the centre,
    as a share of the picture height). Yaw and pitch solved numerically, so no angle convention is assumed here."""
    from scipy.optimize import least_squares
    def r(a):
        c = cf.Camera([f, *C, a[0], a[1], roll, k1], size); q = c.project([target])[0]
        return [(q[0] - size[0] / 2) / f, (q[1] - size[1] / 2 * (1 + lift)) / f]
    best = None
    for y0 in np.linspace(-math.pi, math.pi, 13):
        a = least_squares(r, [y0, 0.3], bounds=([-4, -0.8], [4, 1.5]))
        c = cf.Camera([f, *C, a.x[0], a.x[1], roll, k1], size)
        _, ok = c.project([target], ok=True)
        if ok[0] and (best is None or a.cost < best[0]): best = (a.cost, a.x)
    return cf.Camera([f, *C, best[1][0], best[1][1], roll, k1], size)


def far_cameras():
    """Synthetic cameras well away from IMG_7826's phone (low, centred, behind the near glass, 0.5x lens, 4K)."""
    W, H = 3840, 2160; hf = lambda deg, w=W: w / 2 / math.tan(math.radians(deg) / 2)
    return {
        'corner': look_at((-1.5, -1.5, 2.6), (5.5, 9.0, 0.0), hf(100)),
        'side': look_at((-2.5, 10.0, 3.2), (5.0, 10.0, 0.0), hf(105), k1=-0.02),
        'high_tilted_15': cf.Camera([hf(105), 5.0, -0.4, 3.0, 0.0, math.radians(15.0), 0.0, -0.005], (W, H)),
        'rolled_3': cf.Camera([*CAM4K[:6], math.radians(3.0), CAM4K[7]], (W, H)),
        'narrow_60': look_at((5.2, -0.3, 2.0), (5.0, 12.0, 0.0), hf(60)),
        'wide_120': look_at((4.6, 0.05, 1.6), (5.0, 9.0, 0.0), hf(120), k1=-0.025),   # -0.06 folds before the corners
        'small_1920': cf.Camera([CAM4K[0] / 2, *CAM4K[1:]], (1920, 1080)),
        'portrait': look_at((5.0, -0.3, 2.2), (5.0, 9.0, 0.0), hf(70, 2160), size=(2160, 3840)),
        'inside_high': look_at((8.0, 2.0, 4.0), (4.0, 12.0, 0.0), hf(90)),
    }


def turned_by(cam, yaw, pitch=0.0):
    p = cam.p.copy(); p[4:6] += np.radians([yaw, pitch]); return cf.Camera(p, cam.size)


def saw(cam, noise, seed=0):
    """A rough court with this camera and the samples of the lines it saw (px at 1920, with noise)."""
    rng = np.random.default_rng(seed); c = cf.scaled(cam, (1920, 1080)); S = {}
    for k in ('service', 'centre', 'tape', 'foot', 'left', 'right'):
        q, ok = c.project(cf.model_of(k, c), ok=True); ok &= (q >= 0).all(1) & (q < c.size).all(1); S[k] = q[ok] + rng.normal(0, noise, (ok.sum(), 2))
    return cf.rough_court(dict(camera=c, samples=S), cam.size)


def beside(cam, strip, next_court=None):
    """A drawn picture with a bright strip on the floor `strip` m outside each side wall, and, when asked, a second court on both sides."""
    L = dict(fine=3, strand=0.07, noise=1.5); im = with_texture(cam, draw_court(cam, 1, cam.size, corners=True, **L)).copy(); W, H = cam.size; u, v = np.meshgrid(np.arange(W, dtype=float), np.arange(H, dtype=float)); nx, ny = (u - W / 2) / cam.f, (v - H / 2) / cam.f; ux, uy = nx, ny
    for _ in range(30): k = 1 + cam.k1 * (ux ** 2 + uy ** 2); ux, uy = nx / k, ny / k
    d = np.stack([ux, uy, np.ones_like(u)], -1) @ cam.R
    with np.errstate(all='ignore'): s = np.where(d[..., 2] < 0, -cam.C[2] / d[..., 2], np.nan); X, Y = cam.C[0] + s * d[..., 0], cam.C[1] + s * d[..., 1]
    out = (Y > 0) & (Y < 20) & ~((X > -0.1) & (X < 10.1))
    for dx in (-next_court, next_court) if next_court else ():
        p = cam.p.copy(); p[1] -= dx; m = out & (X > dx - 0.05) & (X < dx + 10.05); im[m] = draw_court(cf.Camera(p, cam.size), 4, cam.size, **L)[m]
    im[out & ((np.abs(X + strip) < 0.05) | (np.abs(X - 10 - strip) < 0.05))] = 200; return im


def locked_on(true, pairs):
    """The camera that puts each court point of the pairs where the true camera has the other: a fit whose lines were taken for others."""
    from scipy.optimize import least_squares
    A, B = (np.array([p[i] for p in pairs], float) for i in (0, 1)); q, ok = true.project(B, ok=True); ok &= (q > -200).all(1) & (q < np.array(true.size) + 200).all(1)
    lo, hi = np.r_[0.3 * true.f, -25, -25, 0.2, -9, -0.8, -0.8, -0.3], np.r_[3 * true.f, 35, 45, 25, 9, 1.5, 0.8, 0.3]
    r = least_squares(lambda x: (cf.Camera(x, true.size).project(A[ok]) - q[ok]).ravel() / 50, np.clip(true.p[:8], lo + 1e-6, hi - 1e-6), bounds=(lo, hi), x_scale=np.r_[100, 1, 1, 1, .1, .1, .1, .05], loss='soft_l1', max_nfev=400)
    return cf.Camera(r.x, true.size)


def off_by(cam):
    """The start the coarse finder would give (that is its job; here a guess): 3% in f, 5 cm in place, 0.3 deg."""
    p = cam.p.copy(); p[0] *= 1.03; p[1] += 0.05; p[2] -= 0.05; p[3] += 0.05; p[4:7] += math.radians(0.3)
    return cf.Camera(p, cam.size)


def floor_error(a, b, feats=None):
    """The largest distance (px, the picture's own size) between two cameras on the court's lines in a's picture,
    where measured samples back them (cf.supported; with no samples given: everywhere in the picture)."""
    P = cf.court_lines3(); q1, ok = cf.supported(a, P, feats); q2 = b.project(P)
    return float(np.linalg.norm(q1[ok] - q2[ok], axis=1).max()) if ok.any() else np.inf


class AnyCamera(unittest.TestCase):
    """Cameras far from the present one: each is recovered within the tolerances, or the result is a clear "not
    sure" with a reason. A confident wrong camera fails the test."""

    def check(self, name, true, cam, ok, why, tol_f=0.005, tol_z=0.02, tol_px=2.0, feats=None):
        sc = true.size[0] / 3840.0
        if not ok:
            self.assertTrue(why, name); return 'not sure: ' + '; '.join(why)
        err = floor_error(true, cam, feats)
        self.assertLess(abs(cam.f / true.f - 1), tol_f, (name, cam.f, true.f))
        self.assertLess(abs(cam.C[2] - true.C[2]), tol_z, (name, cam.C, true.C))
        self.assertLess(err, tol_px, (name, err))                 # px of the picture's own size
        return f'recovered: f {cam.f / true.f - 1:+.4f}, height {cam.C[2] - true.C[2]:+.3f} m, floor {err:.2f} px'

    def test_features_of_far_cameras(self):
        """The fit and its checks on the features each camera sees (0.3 px of noise), from a start 3% off: f within
        0.5%, height within 2 cm, the court lines within 2 px (the picture's own size) where samples back them."""
        out = {}
        for name, true in far_cameras().items():
            with self.subTest(name):
                g = exact_groups(true, seed=11)
                cam, g2, keep, e = cf.fit_robust(g, off_by(true))
                unc = cf.uncertainty(cf.bootstrap(g2, keep, cam, 20), cam, cf.feature_points(g2, keep))
                ok, why = cf.exact_judge(cam, g2, keep, e, unc)      # the start is 3% off on purpose: no coarse check
                out[name] = self.check(name, true, cam, ok, why, feats=cf.feature_points(g2, keep))
        print('\n'.join(f'  {k}: {v}' for k, v in out.items()), file=sys.stderr)
        self.assertGreaterEqual(sum(v.startswith('recovered') for v in out.values()), 6, out)

    def test_support_numbers(self):
        """The floor's metres per pixel and the hidden floor: a far camera sees the far floor coarser, a camera
        behind the near glass loses part of the near floor out of the picture, and one beyond the side wall sees
        the court through a wall."""
        s = cf.camera_support(cf.Camera(CAM4K, (3840, 2160)))
        fr = s['floor_resolution']
        self.assertGreater(fr['far_service']['depth_m_per_px'], fr['near_service']['depth_m_per_px'])
        self.assertGreater(s['hidden_floor_share']['outside_the_picture']['near'], 0.05)
        self.assertFalse(s['seen_through_a_wall'])
        self.assertTrue(cf.camera_support(far_cameras()['side'])['seen_through_a_wall'])


class ExactPicture(unittest.TestCase):
    """measure_features on a drawn court (the picture as tiles, never whole in the finder): the camera is found."""

    def test_measures_and_fits_a_drawn_court(self):
        cam = cf.Camera(TRUE_CAM)
        img = draw_court(cam, seed=7, corners=True, **LOOK)
        tiles = [[img[r * 270:(r + 1) * 270, c * 480:(c + 1) * 480].copy() for c in range(4)] for r in range(4)]
        store = cf.TileStore(tiles, (1920, 1080))
        p = cam.p.copy(); p[0] *= 1.02; p[3] += 0.03; p[5] += math.radians(0.2)
        r = cf.exact_camera(store, cf.Camera(p), 'bright', None, boot=10)
        got = r['camera']
        self.assertLess(abs(got.f / cam.f - 1), 0.01, r['stats'])
        self.assertLess(abs(got.C[2] - cam.C[2]), 0.03)
        self.assertLess(np.abs(cf.key_points(got)[:6] - cf.key_points(cam)[:6]).max(), 1.5)
        for n in ('near_service', 'net_foot', 'net_top', 'far_service', 'corner_left', 'corner_right'):
            self.assertIn(n, r['groups'])
        self.assertTrue(r['ok'], r['why'])


    def test_drawn_courts_from_far_cameras(self):
        """Drawn courts (1920 px pictures, as tiles) seen from cameras far from the present one: measured and fitted
        from a start 1% off, each is recovered (f within 1%, height within 3 cm, the court lines within 2 px where
        samples back them) or not sure with a reason; never confidently wrong."""
        out = {}
        for name in ('high_tilted_15', 'wide_120', 'portrait', 'corner', 'side'):
            with self.subTest(name):
                t4 = far_cameras()[name]; W, H = t4.size; size = (W // 2, H // 2)
                true = cf.scaled(t4, size) if W > H else cf.Camera([t4.f / 2, *t4.p[1:]], size)
                img = draw_court(true, seed=9, size=size, corners=True)
                ty, tx = size[1] // 4, size[0] // 4
                tiles = [[img[r * ty:(r + 1) * ty, c * tx:(c + 1) * tx].copy() for c in range(4)] for r in range(4)]
                p = true.p.copy(); p[0] *= 1.01; p[3] += 0.03; p[5] += math.radians(0.2)
                r = cf.exact_camera(cf.TileStore(tiles, size), cf.Camera(p, size), 'bright', None, boot=20)
                if r['camera'] is None or not r['ok']:
                    self.assertTrue(r['why']); out[name] = 'not sure: ' + '; '.join(r['why'])[:150]; continue
                got = r['camera']; err = floor_error(true, got, cf.feature_points(r['groups'], r['keep']))
                self.assertLess(abs(got.f / true.f - 1), 0.01, name); self.assertLess(abs(got.C[2] - true.C[2]), 0.03, name)
                self.assertLess(err, 2.0, (name, err))
                out[name] = f'recovered: f {got.f / true.f - 1:+.4f}, height {got.C[2] - true.C[2]:+.3f} m, lines {err:.2f} px; not used: {sorted(r["not_used"])}'
        print('\n'.join(f'  {k}: {v}' for k, v in out.items()), file=sys.stderr)

    def test_no_corner_is_failed(self):
        """The same court with no far corner to see: the walls' foot edges alone leave the width open, so not sure."""
        cam = cf.Camera(TRUE_CAM)
        img = draw_court(cam, seed=7)
        tiles = [[img[r * 270:(r + 1) * 270, c * 480:(c + 1) * 480].copy() for c in range(4)] for r in range(4)]
        p = cam.p.copy(); p[0] *= 1.02; p[3] += 0.03; p[5] += math.radians(0.2)
        r = cf.exact_camera(cf.TileStore(tiles, (1920, 1080)), cf.Camera(p), 'bright', None, boot=10)
        self.assertFalse(r['ok']); self.assertTrue(any('a corner' in w for w in r['why']), r['why'])


class Drift(unittest.TestCase):
    """The drift track: shifts of the boxes -> a turn, blocks, the camera of a film time."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(CAM4K, (3840, 2160))
        cls.boxes = [(300, 700, 480, 240), (1700, 850, 480, 240), (3100, 700, 480, 240), (200, 300, 480, 240)]

    def test_phase_shift_sign_and_size(self):
        rng = np.random.default_rng(0)
        tex = cv2.GaussianBlur(rng.normal(128, 40, (300, 560)).astype(np.float32), (0, 0), 1.5)
        M = np.float32([[1, 0, 1.3], [0, 1, -0.7]])
        a = np.clip(tex[30:270, 40:520], 0, 255).astype(np.uint8)
        b = np.clip(cv2.warpAffine(tex, M, (560, 300), flags=cv2.INTER_CUBIC)[30:270, 40:520], 0, 255).astype(np.uint8)
        dx, dy, r = cf.phase_shift(a, b)
        self.assertAlmostEqual(dx, 1.3, delta=0.1); self.assertAlmostEqual(dy, -0.7, delta=0.1); self.assertGreater(r, 0.5)

    def shifts(self, turn_deg):
        p = self.cam.p.copy(); p[4:7] += np.radians(turn_deg); c2 = cf.Camera(p, self.cam.size)
        d = []
        for (x, y, w, h) in self.boxes:
            u = np.array([x + w / 2, y + h / 2]); nx, ny = (u - self.cam.c) / self.cam.f
            P = self.cam.C + 10 * (self.cam.R.T @ np.array([nx, ny, 1.0])); d.append(c2.project([P])[0] - self.cam.project([P])[0])
        return np.array(d)

    def turn(self, d):
        J = cf.rotation_jacobian(self.cam, self.boxes); P, q0 = cf.box_points(self.cam, self.boxes)
        x, rms, n = cf.solve_turn(J, d, np.ones(len(self.boxes)))
        return cf.refine_turn(self.cam, P, q0, d, np.ones(len(self.boxes), bool), x), x, n

    def test_turn_from_shifts(self):
        """A planted turn of (0.05, -0.2, 0.4) deg is found again within 0.005 deg from the boxes' shifts (0.05 px
        of noise); the linear answer alone is off by more at the corners, the exact one is not."""
        want = np.array([0.05, -0.2, 0.4])
        d = self.shifts(want) + np.random.default_rng(1).normal(0, 0.05, (len(self.boxes), 2))
        x, lin, n = self.turn(d)
        self.assertTrue(np.allclose(np.degrees(x), want, atol=0.005), np.degrees(x))
        self.assertTrue(np.allclose(np.degrees(lin), want, atol=0.03), np.degrees(lin))

    def test_a_box_that_disagrees_is_left_out(self):
        want = np.array([0.0, 0.1, -0.2])
        d = self.shifts(want); d[1] += [6.0, -4.0]                 # a player in front of one box
        x, lin, n = self.turn(d)
        self.assertEqual(n, 3); self.assertTrue(np.allclose(np.degrees(x), want, atol=0.002), np.degrees(x))

    def test_planted_drift_track(self):
        """A phone that creeps linearly (roll +0.4 deg and pitch -0.2 deg over 3000 s): the track of 300 s blocks gives
        the picture of every film time within 0.5 px at the far banner, and no camera outside the track."""
        times = np.arange(915.0, 5220.0, 30.0); J = cf.rotation_jacobian(self.cam, self.boxes)
        rate = np.array([0.0, -0.2, 0.4]) / 3000.0; t_ref = 3400.0
        turns = []
        for t in times:
            x, _, _ = cf.solve_turn(J, self.shifts(rate * (t - t_ref)), np.ones(len(self.boxes))); turns.append(x)
        drift = cf.drift_blocks(times, turns, 900.0, 5235.0)
        self.assertGreater(len(drift), 10)
        doc = dict(cf.court_fields(cf.scaled(self.cam, (1920, 1080))), drift=drift)
        banner = np.array([(5.0, 20.0, 3.3)])
        for t in (1005.0, 2400.0, 4440.0, 5180.0):
            p = self.cam.p.copy(); p[4:7] += np.radians(rate * (t - t_ref)); want = cf.Camera(p, self.cam.size).project(banner)[0]
            got = cf.camera_at(doc, t, (3840, 2160)).project(banner)[0]
            self.assertLess(np.abs(got - want).max(), 0.5, t)
        self.assertIsNone(cf.camera_at(doc, 100.0)); self.assertIsNone(cf.court_at(doc, 6000.0))
        c = cf.court_at(doc, 4440.0); self.assertIn('NET_FOOT_Y', c); self.assertNotIn('drift', c)

    def test_a_fall_at_the_end_is_cut(self):
        """A steady phone that turns 1 deg in its last sample (it falls): the track ends before that sample, and the
        film time there has no camera, not a wrong one. A fast creep (pitch 0.5 deg in 600 s) gets blocks shorter
        than 300 s."""
        times = list(np.arange(15.0, 3000.0, 30.0))
        turns = [np.radians([0.0, 0.0, 0.0]) for _ in times]
        for j, t in enumerate(times):
            if 1800 <= t < 2400: turns[j] = np.radians([0.0, -0.5 * (t - 1800) / 600, 0.0])
            elif t >= 2400: turns[j] = np.radians([0.0, -0.5, 0.0])
        turns[-1] = np.radians([0.0, -0.5, 1.0])
        drift, usable = cf.track_blocks(self.cam, times, turns, [0.0, 3000.0])
        self.assertLess(usable[1], times[-1]); self.assertIsNone(turns[-1])
        doc = dict(cf.court_fields(cf.scaled(self.cam, (1920, 1080))), drift=drift)
        self.assertIsNone(cf.camera_at(doc, times[-1]))
        short = [b for b in drift if 1800 <= b['t'] < 2400]
        self.assertTrue(short and all(b['t1'] - b['t0'] < 300 for b in short), drift)
        got = cf.turn_at(drift, 2100.0); self.assertAlmostEqual(got[1], -0.25, delta=0.03)

    def knocked(self, at=1500.0, turn=(0.5, -0.3, 0.4)):
        times = list(np.arange(15.0, 3000.0, 30.0)); return times, [np.radians(turn if t >= at else [0.0, 0.0, 0.0]) for t in times]

    def test_a_knock_is_a_step(self):
        """Review 1, blocker 3: a phone knocked once at 1500 s. Before and after it the camera is right to 0.1 px; at
        no time does the track give a camera between the two; around the knock there is no camera."""
        times, turns = self.knocked()
        drift, usable = cf.track_blocks(self.cam, times, turns, [0.0, 3000.0])
        doc = dict(cf.court_fields(cf.scaled(self.cam, (1920, 1080))), drift=drift, camera_4k=dict(f=self.cam.f, C=list(self.cam.C),
                   ypr=np.degrees(self.cam.p[4:7]).tolist(), k1=self.cam.k1, size=[3840, 2160]))
        P = np.array([(0.0, 20.0, 0.0), (10.0, 20.0, 0.0), (5.0, 3.05, 0.0)]); p = self.cam.p.copy(); p[4:7] += np.radians([0.5, -0.3, 0.4])
        after = cf.Camera(p, self.cam.size)
        for t in np.arange(5.0, 3000.0, 5.0):
            got = cf.camera_at(doc, t, (3840, 2160))
            if got is None: self.assertTrue(1480 <= t <= 1520, t); continue
            err = np.abs(got.project(P) - (self.cam if t < 1500 else after).project(P)).max(); self.assertLess(err, 0.1, t)
        self.assertIsNone(cf.camera_at(doc, 1500.0))

    def test_the_time_of_a_knock_is_found(self):
        """Review 1, blocker 3: samples every 30 s, a knock at 1504.3 s: more frames are read between the two samples
        until the step is known to a second, few of them, and only there."""
        times, turns = self.knocked(1504.3); asked = []

        def measure(a, b, t):
            asked.append(t); return dict(t=t, turn=np.radians([0.5, -0.3, 0.4]) if t >= 1504.3 else np.zeros(3))
        got = cf.locate_jumps(self.cam, [dict(t=t, turn=x) for t, x in zip(times, turns)], measure)
        self.assertLess(len(asked), 12); self.assertTrue(all(1485 < t < 1515 for t in asked), asked)
        drift, usable, none = cf.track_pieces(self.cam, [s['t'] for s in got], [s['turn'] for s in got], [0.0, 3000.0])
        self.assertEqual(len(none), 1); a, b, why = none[0]
        self.assertLessEqual(a, 1504.3); self.assertGreaterEqual(b, 1504.3); self.assertLess(b - a, 1.5)
        # no picture between the two samples: the whole span has no camera
        got = cf.locate_jumps(self.cam, [dict(t=t, turn=x) for t, x in zip(times, turns)], lambda a, b, t: None)
        _, _, none = cf.track_pieces(self.cam, [s['t'] for s in got], [s['turn'] for s in got], [0.0, 3000.0])
        self.assertEqual([none[0][0], none[0][1]], [1485.0, 1515.0])

    def test_old_court_json_has_no_drift(self):
        """A court.json of the old finder (no drift): camera_at gives its camera at any time."""
        doc = cf.court_fields(cf.Camera(TRUE_CAM))
        c = cf.camera_at(doc, 1234.0)
        self.assertTrue(np.allclose(c.p, cf.Camera(TRUE_CAM).p, atol=1e-3))

    def test_steady_stretch(self):
        """The window of 300 s that moves least is chosen, not the one at the start."""
        times = np.arange(15.0, 3000.0, 30.0)
        sh = np.zeros((len(times), 2, 2)); sh[:, :, 1] = (0.002 * (times - 1500.0) ** 2 / 1000.0)[:, None]
        a, b, p2p = cf.steady_stretch(times, sh, np.ones(len(times), bool))
        self.assertLess(abs((a + b) / 2 - 1500.0), 60.0); self.assertLess(p2p, 0.1)

    def test_usable_runs(self):
        good = np.array([0, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0, 1, 1], bool)
        self.assertEqual(cf.usable_runs(good, 3), [(1, 6), (11, 12)])


def with_texture(cam, img, seed=5):
    """The drawn picture with a hall behind the court: soft blotches on the plane of the far wall (Y 20 m), up to 12 m high,
    so that the high drift boxes have something to match, and none within 0.7 m of a far corner, where an edge of one could
    pass for the corner. They move with the camera as the world does."""
    W, H = cam.size; f = np.random.default_rng(seed).normal(0, 1, (400, 1200)).astype(np.float32); f = cv2.GaussianBlur(f, (0, 0), 2.0); f *= 45 / f.std()
    u, v = np.meshgrid(np.arange(W, dtype=float), np.arange(H, dtype=float)); d = np.stack([(u - W / 2) / cam.f, (v - H / 2) / cam.f, np.ones_like(u)], -1) @ cam.R
    with np.errstate(divide='ignore', invalid='ignore'): s = (cf.FAR_Y - cam.C[1]) / d[..., 1]
    X, Z = cam.C[0] + s * d[..., 0], cam.C[2] + s * d[..., 2]; hit = (s > 0) & (Z > 1.2) & (Z < 12) & (np.abs(X) > 0.7) & (np.abs(X - 10) > 0.7)
    t = cv2.remap(f, ((X + 25) * 20).astype(np.float32), (Z * 20).astype(np.float32), cv2.INTER_LINEAR, borderValue=0)
    return np.clip(img + np.where(hit, t, 0)[..., None], 0, 255).astype(np.uint8)


def phone(name, size=(3840, 2160)):
    """Other phones and places than the three films' (a 0.5x lens on the back glass): a 1x lens near and far, a phone low on the glass,
    one low and 1.5 m behind it, one high and steep, one at the side; 'film': the films' own place."""
    if name == 'film': return cf.scaled(cf.Camera(TRUE_CAM), size)
    C, at, f, k1 = {'1x_far': ((5, -3.0, 2.2), (5, 10, 0), 3100, 0.0), '1x_close': ((5, -0.5, 1.8), (5, 10, 0), 3100, 0.0), 'low': ((5, 0.0, 1.5), (5, 9, 0), 1650, -0.02),
                    'low_back': ((5, -1.5, 1.5), (5, 9, 0), 1650, -0.02), 'high': ((5, -1.8, 3.8), (5, 10, 0), 1650, -0.02), 'side': ((8.5, -0.5, 2.3), (5, 10, 0), 1650, -0.02)}[name]
    return cf.scaled(look_at(C, at, f, k1=k1), size)


LOOK = dict(fine=3, strand=0.07)          # a picture as a lens and a sensor give it, and a net of 3 mm cord


class AnyPhone(unittest.TestCase):
    """What "exact" promises (EX_LINE_CM on the court floor) comes from the film's own camera, whatever the phone, its lens, its place and the
    film's size. Drawn courts only."""

    @staticmethod
    def tracker(cam, seed=1, unc=None, **look):
        """A Tracker of this camera on a drawn picture, with high boxes on the far wall."""
        W, H = cam.size; q = cam.project([(x, 20.0, z) for x, z in ((0.5, 2.5), (2.5, 2.8), (4.5, 2.5), (5.5, 2.5), (7.5, 2.8), (9.5, 2.5))]); w, h = W // 8, W // 16
        high = [(int(np.clip(x - w / 2, 0, W - w)), int(np.clip(y - h / 2, 0, H - h)), w, h) for x, y in q if 0 <= x < W and 0 <= y < H]
        return cf.Tracker(cam, high, cf.floor_boxes(cam), cf.TileStore([[draw_court(cam, seed, cam.size, corners=True, **look)]], cam.size), unc=unc)

    @staticmethod
    def still(tr, noise=0.15, seed=1):
        rng = np.random.default_rng(seed); return tr.judge([{k: float(rng.normal(0, noise * tr.sc)) for k in tr.G}])

    def exact(self, cam):
        """The camera from one drawn picture (as clean as a median of 15 frames), and the block of a still phone. -> (exact_camera's answer, Tracker, judge_block's answer)"""
        im = with_texture(cam, draw_court(cam, 1, cam.size, corners=True, noise=1.5, **LOOK)); st = cf.TileStore([[im]], cam.size); small = st.small(1920)
        p = cam.p.copy(); p[0] *= 1.01; p[1:4] += (0.03, -0.03, 0.03); p[4:7] += math.radians(0.1)          # a start as the rough finder gives it
        r = cf.exact_camera(st, cf.Camera(p, cam.size), 'bright', small, 100); self.assertTrue(r['ok'], r['why']); g = r['camera']
        tr = cf.Tracker(g, cf.drift_boxes(g, small), cf.floor_boxes(g), st, unc=r['uncertainty']); return r, tr, self.still(tr)

    def test_a_clean_camera_is_exact(self):
        """A 1x lens near and far, a phone 1.5 m high, a high steep one, one at the side, and the films' own place in 1280 px: each is exact, and
        every floor place lies within the cm that the piece states for it. (The rough finder does not find a court from the side, so a
        film of that one ends before this.)"""
        for name, size in (('1x_far', (3840, 2160)), ('1x_close', (1920, 1080)), ('low', (1920, 1080)), ('high', (1920, 1080)), ('side', (3840, 2160)), ('film', (1280, 720))):
            with self.subTest(name):
                cam = phone(name, size); r, tr, (why, facts) = self.exact(cam); self.assertIsNone(why, facts); self.assertLessEqual(facts['err_share'], 1.0); self.assertLessEqual(facts['err_cm'], 2 * cf.EX_LINE_CM)
                P = cf.floor_places(); q, ok = cam.project(P, ok=True); ok &= (q >= 0).all(1) & (q < size).all(1); F = np.array([[np.nan] * 2 if c is None else c for row in facts['err_floor'] for c in row]); self.assertTrue(np.isnan(F[~ok]).all(), name)
                off = np.abs(np.einsum('nij,nj->ni', cf.floor_scale(cam, P), r['camera'].project(P) - q)) * 100; n = ok & ~np.isnan(F[:, 0]); self.assertGreater(n.sum(), 60)
                self.assertTrue((off[n] <= F[n]).all(), (name, (off[n] / F[n]).max()))

    def test_a_whole_film_of_a_1x_lens(self):
        """The whole way (rough court, stretch, exact camera, track) on a drawn 1920 px film of a 1x lens half a metre behind the glass."""
        cam = phone('1x_close', (1920, 1080)); rep = DrawnFilm([(0, cam, True)], 1500.0, noises=9, **LOOK).court(100); self.assertEqual(rep['status'], 'ok', rep.get('detail')); d = rep['court']
        self.assertEqual((d['usable_s'], d['no_camera_s'], len(d['pieces'])), ([0.0, 1500.0], [], 1)); self.assertLess(floor_error(cam, cf.camera_at(d, 700.0, cam.size)) / (1920 / 3840), d['accuracy_px'])
        self.assertEqual((d['accuracy_cm'], d['accuracy_at']), (d['pieces'][0]['err_cm'], d['pieces'][0]['err_at'])); self.assertLessEqual(d['accuracy_cm'], cf.EX_LINE_CM)

    def test_the_limit_is_the_cameras(self):
        """The review of the merged court: a 1x lens states over 7 px although its lines are right to half of their paint, so 7 px was the
        limit of one lens. The paint is what counts: that lens is exact, and a phone low and far behind the glass, whose near line is
        thin, is not, with fewer px. (Each with the spread that its own drawn 4K picture gives: 0.8 and 1.2 px.)"""
        a, b = (self.tracker(phone(n), unc=dict(lines_px=dict(sd_max=sd, lines={k: sd for k in cf.PAINT}))) for n, sd in (('1x_close', 0.8), ('low_back', 1.2)))
        (w1, f1), (w2, f2) = self.still(a), self.still(b); self.assertIsNone(w1, f1); self.assertGreater(f1['err_px'], 7.0); self.assertLess(f1['err_cm'], cf.EX_LINE_CM)
        self.assertIn('more than exact allows', w2 or '', f2); self.assertIn(f'or {cf.EX_LINE_PX} px', w2); self.assertGreater(f2['err_share'], 1.0); self.assertGreater(f1['err_px'], f2['err_px'])

    def test_the_stated_cm_holds(self):
        """Rows alone, slides of 2 to 16 mm with a turn, a warm lens and noise, boxes missing: a block that passes is, at every painted line
        and across it, within the cm it states, for each of these phones; and any court line within its px."""
        rng = np.random.default_rng(4111); n = 0
        for name in ('1x_far', 'low', 'high', 'side'):
            tr = self.tracker(phone(name, (1920, 1080)), **LOOK); keys = list(tr.G); D = np.array([tr.G[k] for k in keys]); lines = tr.promise['lines']
            for i in range(200):
                v = rng.normal(size=3); v *= rng.uniform(0.002, 0.016) / np.linalg.norm(v); f = float(rng.normal(0, 0.0015)); u = rng.random(len(keys)) >= (0, 0.25)[i % 2]
                r = (D[:, 4:] @ v + D[:, 3] * f + rng.normal(0, (0.15, 0.3)[i // 2 % 2] * tr.sc, len(keys)))[u]; x, _, _ = cf._robust(D[u][:, :4], r, cf.EX_ROW_PX * tr.sc, cf.EX_TURN_SD)
                why, facts = tr.judge([dict(zip([k for k, w in zip(keys, u) if w], r - D[u][:, :4] @ x))])
                if why is not None: continue
                n += 1; m = np.r_[-x[:3], f - x[3], v]; self.assertLessEqual(float(np.linalg.norm(tr.L @ m, axis=1).max()) / tr.sc, facts['err_px'], (name, i))
                for line, (P, R, half, sd) in lines.items(): self.assertLessEqual(float((np.abs(R @ m) / half).max()) * cf.EX_LINE_CM, facts['err_lines'][line] + 0.05, (name, i, line))
        self.assertGreaterEqual(n, 80)

    def test_the_numbers_do_not_hang_on_the_films_size(self):
        """One phone filmed in 4K, 1920 and 1280 px: the same block states the same numbers (all px are those of a 4K picture), and the same
        move of the phone is a jump, or cuts a block, in all three."""
        out = []
        for size in ((3840, 2160), (1920, 1080), (1280, 720)):
            tr = self.tracker(phone('low', size)); keep = [k for k in tr.G if k[0] == 'high' or k[1] in ('near_service', 'net_foot', 'net_top')]; self.assertGreaterEqual(len(keep), 15)
            G = tr.G; tr.G = {k: G[k] for k in keep}; _, f = self.still(tr, 0.0); f2 = tr.judge([{k: 0.4 * tr.sc * (-1) ** i for i, k in enumerate(sorted(keep, key=str))}])[1]
            times = list(np.arange(15.0, 900.0, 30.0)); t = lambda px: np.array([px / 1650 if s > 450 else 0.0 for s in times])
            cuts = [len({b['piece'] for b in cf.track_blocks(tr.cam, times, [np.array([v, 0, 0]) for v in t(px)], [0.0, 900.0])[0]}) for px in (1.2, 3.0)]
            out.append((f['err_px'], f2['rms_px'], cuts))
        for e, r, cuts in out: self.assertAlmostEqual(e, out[0][0], delta=0.25); self.assertAlmostEqual(r, out[0][1], delta=0.06); self.assertEqual(cuts, [1, 2])


class DrawnFilm:
    """A film (Film4K's four uses of one) of drawn courts. shots: [(from this time, camera, far corners drawn?)]; light(t,
    picture) may change a frame; noises: so many frames have their own noise; look: draw_court's."""

    def __init__(self, shots, dur, light=None, noises=3, **look):
        self.shots, self.dur, self.light, self.size, self.pics, self.n, self.noises, self.look = shots, dur, light, shots[0][1].size, {}, 0, noises, look; self.reads = 0

    def frame(self, t):
        i = max(k for k, s in enumerate(self.shots) if s[0] <= t); key = (i, int(t) % 3 if self.noises == 3 else int(t / 7.3) % self.noises)
        if key not in self.pics: self.pics[key] = with_texture(self.shots[i][1], draw_court(self.shots[i][1], 10 * i + key[1], self.size, corners=self.shots[i][2], **self.look))
        return self.pics[key] if self.light is None else self.light(t, self.pics[key])

    def grab(self, t, boxes, keep=False):
        im = self.frame(t); out = [im[y:y + h, x:x + w].copy() for x, y, w, h in boxes]
        if not keep: return out
        self.n += 1; files = [os.path.join(self.work, f'd{self.n}_{i}.png') for i in range(len(out))]
        for f, x in zip(files, out): cv2.imwrite(f, x)
        return files

    def small(self, t): return cv2.resize(self.frame(t), (1920, 1080), interpolation=cv2.INTER_AREA if self.size[0] >= 1920 else cv2.INTER_CUBIC)

    def court(self, boot=10):
        def opened(path, work, kept=None): self.work = work; return self
        with unittest.mock.patch.object(cf, 'Film4K', opened):
            return cf.find_court_exact('drawn', [self.small(t) for t in np.linspace(0.03, 0.97, 27) * self.dur], None, None, boot)


class WholeFilm(unittest.TestCase):
    """find_court_exact on drawn films (1920 px): what a slide of the phone and a change of the light do to the track."""

    def moved(self, dC, deg=(0.0, 0.0, 0.0)):
        p = cf.Camera(TRUE_CAM).p.copy(); p[1:4] += dC; p[4:7] += np.radians(deg); return cf.Camera(p)

    def off(self, doc, t, cam):
        got = cf.camera_at(doc, t, cam.size); return None if got is None else floor_error(cam, got)

    def test_a_slide_starts_a_new_camera(self):
        """At 900 s the phone slides 2 cm sideways and 1 cm down and turns a little: not a turn. The place is fitted again:
        two cameras, both right, each on its own side of the slide, and none in between."""
        a, b = self.moved([0, 0, 0]), self.moved([0.02, 0.0, -0.01], (0.1, -0.05, 0.1))
        rep = DrawnFilm([(0, a, True), (900, b, True)], 1500.0).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        self.assertEqual(len(doc['cameras']), 2, rep['exact']['refits']); self.assertEqual([p['cam'] for p in sorted(doc['pieces'], key=lambda p: p['t0'])].count(1), 1, doc['pieces'])
        for t in (100.0, 500.0, 860.0): self.assertLess(self.off(doc, t, a), 2.0, t)
        for t in (940.0, 1200.0, 1450.0): self.assertLess(self.off(doc, t, b), 2.0, t)
        self.assertIsNone(cf.camera_at(doc, 900.0)); self.assertTrue(any(x[0] <= 900 <= x[1] for x in doc['no_camera_s']), doc['no_camera_s'])
        C = [np.array(c['C']) for c in doc['cameras']]; self.assertGreater(np.linalg.norm(C[0] - C[1]), 0.005)
        self.assertTrue(all(p['rms_px'] < 0.5 and p['near_px'] <= cf.EX_NEAR_PX for p in doc['pieces']), doc['pieces'])

    def test_a_slide_with_a_bad_new_fit_has_no_camera(self):
        """The same slide, but after it the far corners are not to be seen: the new fit does not pass exact_judge, so there
        is no camera after the slide, and the time before it keeps its own."""
        a, b = self.moved([0, 0, 0]), self.moved([0.02, 0.0, -0.01], (0.1, -0.05, 0.1))
        rep = DrawnFilm([(0, a, True), (900, b, False)], 1500.0).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        self.assertNotIn('cameras', doc); self.assertTrue(rep['exact']['refits'] and not any(r['ok'] for r in rep['exact']['refits']), rep['exact']['refits'])
        self.assertLess(self.off(doc, 500.0, a), 2.0)
        for t in (910.0, 1200.0, 1450.0): self.assertIsNone(cf.camera_at(doc, t), t)

    def test_the_last_seconds_after_a_knock_have_no_camera(self):
        """A knock 90 s before the end: three samples of the regular step are left, and the ones read to find the knock. That does not show a phone at
        rest (EX_PIECE_BLOCKS), so the camera ends at the knock."""
        a, b = self.moved([0, 0, 0]), self.moved([0, 0, 0], (0.3, -0.1, 0.1))
        rep = DrawnFilm([(0, a, True), (1410, b, True)], 1500.0).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        self.assertEqual(len(doc['pieces']), 1, doc['pieces']); self.assertLess(self.off(doc, 1380.0, a), 2.0); self.assertLessEqual(doc['usable_s'][1], 1410.0)
        for t in (1415.0, 1450.0, 1490.0): self.assertIsNone(cf.camera_at(doc, t), t)

    def test_a_zoom_is_not_a_warm_lens(self):
        """At 1290 s the picture grows by 3% (a zoom, another crop): the place is the same, and one focal length would explain the picture. The
        camera holds before it, and there is none after it: the first one ends there, and a new fit is not of the same lens."""
        a = self.moved([0, 0, 0]); p = a.p.copy(); p[0] *= 1.03; b = cf.Camera(p)
        rep = DrawnFilm([(0, a, True), (1290, b, True)], 1500.0).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        for t in (100.0, 700.0, 1250.0): self.assertLess(self.off(doc, t, a), 2.0, t)
        for t in (1290.0, 1320.0, 1450.0): self.assertIsNone(cf.camera_at(doc, t), t)
        self.assertTrue(any('not the same lens' in str(r['why']) for r in rep['exact']['refits']), rep['exact']['refits'])

    def test_a_frame_lost_when_the_floor_is_read_again(self):
        """The floor boxes are read a second time (the rough camera put them beside the lines), and two frames that gave a picture the first
        time give none now: those samples are left out, and the track goes on."""
        a = self.moved([0, 0, 0]); film = DrawnFilm([(0, a, True)], 1500.0); real, high = film.grab, []

        def grab(t, boxes, keep=False):
            if not keep and not high: high.extend(boxes[:3])                                   # the first read: high boxes, then floor boxes
            return None if not keep and boxes[0] != high[0] and int(t) in (105, 735) else real(t, boxes, keep)
        film.grab = grab
        with unittest.mock.patch.object(cf, 'boxes_off', lambda *_: 1.0): rep = film.court()
        self.assertEqual(rep['status'], 'ok', rep.get('detail')); t = [s['t'] for s in rep['exact']['drift_samples']]
        self.assertNotIn(105.0, t); self.assertNotIn(735.0, t); self.assertEqual(len(t), 48); self.assertLess(self.off(rep['court'], 735.0, a), 2.0)

    def test_the_light_is_not_a_motion(self):
        """The hall lights come on slowly (gain and offset), and the edge of a shadow goes over the near floor on one side.
        The phone does not move: one piece, the whole film, and the camera stays."""
        a = self.moved([0, 0, 0]); W, H = a.size

        def light(t, im):
            k = 1.0 + 0.25 * math.sin(t / 400); out = im * k + 12 * math.cos(t / 300); x = int(W * (0.05 + 0.30 * t / 1500))
            out[int(H * 0.72):, :x] *= 0.6; return np.clip(out, 0, 255).astype(np.uint8)
        rep = DrawnFilm([(0, a, True)], 1500.0, light).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        self.assertEqual(len(doc['pieces']), 1, doc['pieces']); self.assertEqual(doc['usable_s'], [0.0, 1500.0]); self.assertEqual(doc['no_camera_s'], [])
        for t in np.linspace(20, 1480, 12):
            self.assertLess(cf.corner_move(cf.camera_of(doc['camera_4k']), np.radians(cf.turn_at(doc['drift'], t)), np.zeros(3)), 0.1, t); self.assertLess(self.off(doc, t, a), 2.0, t)

    def test_a_bad_stretch_is_not_the_last_word(self):
        """In the first half of the film the far corners are not to be seen, and it is the steadier half. Its fit is refused;
        the next stretch gives the camera, and that camera holds for the first half too."""
        a, b = self.moved([0, 0, 0]), self.moved([0, 0, 0], (0.02, 0.0, 0.0))
        rep = DrawnFilm([(0, a, False)] + [(750 + 45 * k, (a, b)[k % 2], True) for k in range(17)], 1500.0).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail'))
        tried = rep['exact']['tried']; self.assertGreater(len(tried), 1, tried); self.assertTrue(tried[0]['why'] and not tried[-1]['why'], tried)
        self.assertEqual(rep['court']['usable_s'], [0.0, 1500.0]); self.assertLess(self.off(rep['court'], 100.0, a), 2.0)

    def test_a_worn_floor_does_not_change_the_stretch(self):
        """The first half is the steadier one, but its floor is worn: the first look has no rough court of it and takes the next stretch. That passes, so nobody looks at the
        first half again. With the second half worn too, the second look takes the steadiest stretch, says so, and looked at all of them before."""
        a, b = self.moved([0, 0, 0]), self.moved([0, 0, 0], (0.02, 0.0, 0.0)); Y = floor_y(a); shots = [(0, a, True)] + [(750 + 45 * k, (a, b)[k % 2], True) for k in range(17)]
        rep = DrawnFilm(shots, 1500.0, lambda t, im: tinted(im, Y, slow) if t < 750 else im).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); ex = rep['exact']
        self.assertGreater(ex['stretch_s'][0], 600.0); self.assertEqual([t.get('look') for t in ex['tried']], [None] * len(ex['tried'])); self.assertNotIn('second_look', ex); self.assertNotIn('floor_followed', rep); self.assertTrue(ex['tried'][0]['why'])
        real = cf.find_court; first = lambda frames, **k: {x: v for x, v in real(frames, **k).items() if x != 'floor_followed'}          # as if the whole film's court were the first look's
        with unittest.mock.patch.object(cf, 'find_court', first): rep = DrawnFilm(shots, 1500.0, lambda t, im: tinted(im, Y, slow)).court()
        self.assertEqual(rep['status'], 'ok', rep.get('detail')); ex = rep['exact']; self.assertLess(ex['stretch_s'][0], 600.0); looks_ = [t.get('look') for t in ex['tried']]; self.assertEqual(looks_, [None] * (len(looks_) - 1) + [2]); self.assertGreaterEqual(len(looks_), 3); self.assertTrue(ex['second_look'])


def floor_y(cam):
    """How far along the court (m) each pixel of the picture meets the floor before the net; NaN elsewhere."""
    u, v = np.meshgrid(np.arange(1920, dtype=float), np.arange(1080, dtype=float)); d = np.stack([(u - 960) / cam.f, (v - 540) / cam.f, np.ones_like(u)], -1) @ cam.R
    with np.errstate(divide='ignore', invalid='ignore'): t = -cam.C[2] / d[..., 2]; Y = cam.C[1] + t * d[..., 1]
    return np.where((t > 0) & (Y > 0) & (Y < cf.NET_Y), Y, np.nan)


def tinted(im, Y, how, light=(1.0, 1.0, 1.0)):
    """A picture with the floor's colour (not its brightness) changed by how(Y) grey levels: more blue, less red; then the light (BGR)."""
    k = np.nan_to_num(how(Y)); out = im.astype(float); out[..., 0] += k; out[..., 2] -= k; return np.clip(out * light, 0, 255).astype(np.uint8)


slow = lambda Y: 45 * np.clip((Y - cf.SVC_Y) / (cf.NET_Y - cf.SVC_Y), 0, 1)          # worn at the service line, clean at the net
LIGHTS = {'day': (1.0, 1.0, 1.0), 'dusk': (0.4, 0.4, 0.4), 'lamps': (0.72, 0.92, 1.0)}


class WornFloor(unittest.TestCase):
    """The net's foot on a floor that is another colour at the net than at the service line (sand and wear near the phone): the second look."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(TRUE_CAM); cls.bg = cf.background([draw_court(cls.cam, seed=i) for i in range(5)]); cls.Y = floor_y(cls.cam)

    def tinted(self, how, light=(1.0, 1.0, 1.0)): return tinted(self.bg, self.Y, how, light)

    def off(self, r): return np.abs(cf.key_points(r['camera'])[:6] - cf.key_points(self.cam)[:6]).max()

    sudden = staticmethod(lambda Y: 45.0 * (Y > cf.NET_Y - 1.2))

    def test_a_slow_change_is_followed(self):
        """The first look has no net on such a floor; the second finds the foot, passes every check of the first, and says that it was one."""
        bg = self.tinted(slow); self.assertFalse(cf.solve(bg)['ok']); r = cf.solve(bg, True)
        self.assertTrue(r['ok'], (r['reason'], r['detail'])); self.assertTrue(r['checks']['floor_followed']); self.assertLess(self.off(r), 6.0)

    def test_the_light_and_the_size_do_not_count(self):
        """The same floor in daylight, at dusk and under lamps, in a film of 1920, 1280 and 960 px: a slow change is followed, and one edge anywhere on the way
        from where the floor at the service line is measured (0.7 m of it) to the foot is not."""
        for name, light in LIGHTS.items():
            for W in (1920, 1280, 960):
                small = lambda how: cf._load(cv2.resize(self.tinted(how, light), (W, W * 9 // 16), interpolation=cv2.INTER_AREA)); r = cf.solve(small(slow), True)
                self.assertTrue(r['ok'], (name, W, r['detail'])); self.assertLess(self.off(r), 6.0, (name, W))
            for at in (3.8, 4.2, 5.5, 8.8): self.assertFalse(cf.solve(self.tinted(lambda Y: 45.0 * (Y > at), light), True)['ok'], (name, at))

    def test_the_way_from_the_foot_to_the_line(self):
        """The strips go all the way: with a slow change, and an edge of half of it just over the service line, 24 px from it, the floor does not go on. And with less than FLOOR_LEAST strips of 4 rows there is nothing to follow."""
        T = self.cam.project([(5.0, cf.SVC_Y, 0.0)])[0][1]; rows = np.arange(1080)[:, None] * np.ones(1920)
        self.assertFalse(cf.solve(tinted(self.bg, self.Y, lambda Y: np.where(rows < T - 24, 25.0 + slow(Y) / 2, 0.0) * np.isfinite(Y)), True)['ok'])
        bg = self.tinted(slow); foot = self.cam.project([(5.0, cf.NET_Y, 0.0)])[0][1]; k = (T - foot - 16) / 4
        for least, ok in ((int(k) - 2, True), (int(k) + 2, False)):
            with unittest.mock.patch.multiple(cf, FLOOR_LEAST=least, FLOOR_STRIPS=10 ** 6, FLOOR_STEP=0.9): self.assertEqual(cf.solve(bg, True)['ok'], ok, least)
        for strips, ok in ((7, False), (8, True)):          # FLOOR_LEAST as it is
            with unittest.mock.patch.multiple(cf, FLOOR_STRIPS=strips, FLOOR_STEP=0.9): self.assertEqual(cf.solve(bg, True)['ok'], ok, strips)

    def test_the_way_ends_at_the_floor_of_the_line(self):
        """A floor that changes slowly all the way, and in its last 14 rows, in steps as small, on to another colour than the floor at the service line has: no strip
        differs from the next, but the last one is not that floor."""
        T = self.cam.project([(5.0, cf.SVC_Y, 0.0)])[0][1]; rows = np.arange(1080)[:, None] * np.ones(1920)
        for more, ok in ((0, True), (16, False)): self.assertEqual(cf.solve(self.tinted(lambda Y: slow(Y) - more * np.clip((rows - (T - 26)) / 14, 0, 1) * np.isfinite(Y)), True)['ok'], ok, more)

    def test_a_sudden_change_is_not(self):
        """Another floor begins 1.2 m before the net: that is an edge of something, not one floor. The same answer as before."""
        bg = self.tinted(self.sudden); r = cf.solve(bg, True); self.assertFalse(r['ok']); self.assertEqual((r['reason'], r['detail']), tuple(cf._solve(bg)[k] for k in ('reason', 'detail')))

    def test_how_slow_is_slow(self):
        """The limit from both sides: the whole change within 3 of the 30 strips on the way (a third of it in one) is an edge, within 5 of them it is one floor."""
        T, F = (self.cam.project([(5.0, y, 0.0)])[0][1] for y in (cf.SVC_Y, cf.NET_Y)); rows = np.arange(1080)[:, None] * np.ones(1920)
        for strips, ok in ((2.7, False), (5.0, True)):
            h = strips * (T - F) / 30; how = lambda Y: 45 * np.clip(((T + F + h) / 2 - rows) / h, 0, 1) * np.isfinite(Y); self.assertEqual(cf.solve(self.tinted(how), True)['ok'], ok, strips)

    def test_a_sure_first_look_is_the_answer(self):
        """A court that the first look is sure of is not looked at again; a second look that is not sure changes nothing; with no service line there is none; and
        nobody gets one who does not ask."""
        real = cf._solve; asked = []

        def spy(bg, follow=False): asked.append(follow); return real(bg, follow)
        with unittest.mock.patch.object(cf, '_solve', spy):
            r = cf.solve(self.bg, True); self.assertTrue(r['ok']); self.assertNotIn('floor_followed', r['checks']); self.assertEqual(asked, [False]); asked.clear()
            self.assertFalse(cf.solve(np.full_like(self.bg, 90), True)['ok']); self.assertEqual(asked, [False]); asked.clear()
            self.assertFalse(cf.solve(self.tinted(slow))['ok']); self.assertEqual(asked, [False])
        bad = dict(ok=False, reason='first', detail='', checks={}); worse = dict(ok=False, reason='second', detail='', checks={})
        with unittest.mock.patch.object(cf, '_solve', lambda bg, follow=False: worse if follow else bad): self.assertEqual(cf.solve(self.bg, True)['reason'], 'first')

    def test_a_whole_film_gets_its_second_look_as_a_whole(self):
        """find_court. A film that the first look is sure of keeps its court to the last digit, also when a part of it has a worn floor and another place, which only a
        second look sees (it would call the phone moved). All of it worn: the second look gives the court and says so. And a phone that moved, a film with too few
        frames or parts that give two courts get none: there was no line that was not seen."""
        p = self.cam.p.copy(); p[4] += math.radians(1.2); other = cf.Camera(p); worn = tinted(draw_court(other, seed=2), floor_y(other), slow); self.assertTrue(cf.solve(worn, True)['ok']); film = [self.bg] * 10 + [worn] * 5
        a, b = cf.find_court(film), cf.find_court(film, follow=False); self.assertEqual(a['status'], 'ok', a['detail']); self.assertNotIn('floor_followed', a); self.assertEqual(json.dumps({k: v for k, v in a.items() if k != '_whole'}, default=str), json.dumps({k: v for k, v in b.items() if k != '_whole'}, default=str))
        film = [self.tinted(slow)] * 15; r = cf.find_court(film); self.assertEqual((r['status'], r['floor_followed']), ('ok', True), r['detail']); self.assertLess(self.off(r['_whole']), 6.0); self.assertEqual(cf.find_court(film, follow=False)['status'], 'not_sure')
        self.assertNotIn('floor_followed', cf.find_court([np.full_like(self.bg, 90)] * 9))
        for first, looks in ((dict(reason='moved'), 1), (dict(reason='too_few_frames'), 1), (dict(reason='lines_not_found', spread_px=cf.MAX_SPREAD + 1), 1), (dict(reason='lines_not_found', spread_px=None), 2), (dict(reason='walls_not_found', spread_px=cf.MAX_SPREAD), 2)):
            n = []
            with unittest.mock.patch.object(cf, '_find_court', lambda *a: n.append(1) or dict(first, status='not_sure')): self.assertEqual(cf.find_court([])['reason'], first['reason'])
            self.assertEqual(len(n), looks, first)


# a phone about 2.1 m high at the back glass: the net's band covers the far service line from wall to wall
LOW = [861.0, 5.09, 0.14, 2.108, math.radians(-4.66), math.radians(20.89), math.radians(-2.63), 0.0]


def low(z=2.108, size=(1920, 1080), roll=-2.63):
    p = list(LOW); p[0] *= size[0] / 1920; p[3] = z; p[6] = math.radians(roll); return cf.Camera(p, size)


class AnySize(unittest.TestCase):
    """Films of 16:9 whose sides do not divide by the number of tiles."""

    def test_the_tiles_cover_the_picture(self):
        """Every pixel lies in one tile, and every crop but the last of a row or a column begins and ends at an even one (ffmpeg, halved colour). For a 4K film
        nothing changes."""
        for W, H in ((3840, 2160), (1920, 1080), (1366, 768), (1365, 767), (1280, 720), (960, 540), (854, 480), (852, 480)):
            B = cf.tile_boxes((W, H)); n = np.zeros((H, W), int); im = np.random.default_rng(1).integers(0, 255, (H, W, 3), np.uint8)
            for x, y, w, h in sum(B, []): n[y:y + h, x:x + w] += 1; self.assertEqual((x % 2, y % 2, w % 2 if x + w < W else 0, h % 2 if y + h < H else 0), (0, 0, 0, 0))
            self.assertTrue((n == 1).all(), (W, H)); st = cf.TileStore([[im[y:y + h, x:x + w] for x, y, w, h in r] for r in B], (W, H)); self.assertTrue((st.crop(0, 0, W, H) == im).all())
            for x, y in ((W - 20, H - 20), (W - 5, H - 5), (-7, -7), (B[0][3][0] - 9, B[3][0][1] - 9)):
                want = np.zeros((20, 20, 3), np.uint8); X, Y = max(x, 0), max(y, 0); p = im[Y:y + 20, X:x + 20]; want[Y - y:Y - y + p.shape[0], X - x:X - x + p.shape[1]] = p; self.assertTrue((st.crop(x, y, 20, 20) == want).all(), (W, H, x, y))
            self.assertEqual(st.small(1920).shape, (1080, 1920, 3), (W, H))
        self.assertEqual(cf.tile_boxes((3840, 2160)), [[(960 * c, 540 * r, 960, 540) for c in range(4)] for r in range(4)])

    def test_an_odd_side(self):
        """ffmpeg leaves out the last column or row of an odd side: the store repeats the one before it."""
        im = np.random.default_rng(1).integers(0, 255, (767, 1365, 3), np.uint8); B = cf.tile_boxes((1365, 767)); st = cf.TileStore([[im[y:y + h // 2 * 2, x:x + w // 2 * 2] for x, y, w, h in r] for r in B], (1365, 767))
        got = st.crop(0, 0, 1365, 767); self.assertTrue((got[:-1, :-1] == im[:-1, :-1]).all()); self.assertTrue((got[:, -1] == got[:, -2]).all() and (got[-1] == got[-2]).all())

    def film(self, size, dur=900.0):
        """A whole film of this size: a right court, or "not sure" with its reason."""
        cam = phone('film', size); rep = DrawnFilm([(0, cam, True)], dur, noise=1.5, **LOOK).court()
        if rep['status'] == 'ok': self.assertLess(floor_error(cam, cf.camera_at(rep['court'], dur / 2, size)), 2.0); return True
        self.assertEqual(rep['reason'], 'exact_failed', rep.get('detail')); self.assertTrue(rep['exact']['why']); self.assertIn('coarse_court', rep); return False

    def test_a_few_rows_more_or_less(self):
        """Films that film_report.landscape takes for 16:9 and whose picture of 1920 px is not 1080 rows high: the rough finder gets 1080, and the film ends with a right court or "not sure" with its reason."""
        for size in ((1920, 1088), (1360, 768), (848, 480), (1920, 1072), (1280, 712)):
            with self.subTest(size):
                im = np.random.default_rng(1).integers(0, 255, (size[1], size[0], 3), np.uint8); small = cf.TileStore([[im[y:y + h, x:x + w] for x, y, w, h in r] for r in cf.tile_boxes(size)], size).small(1920)
                self.assertEqual(small.shape, (1080, 1920, 3)); self.assertLess(np.abs(small.astype(int) - cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA)).max(), 2); self.film(size, 300.0)
        im = cv2.resize(draw_court(cf.Camera(TRUE_CAM), seed=1), (1920, 1088)); self.assertEqual(cf.background([im]).shape, (1080, 1920, 3)); self.assertTrue(cf.solve(im)['ok'])          # and so does whoever gives such a picture itself
        self.assertEqual(cf.TileStore([[np.zeros((1200, 1920, 3), np.uint8)]], (1920, 1200)).small(1920).shape, (1200, 1920, 3))          # 16:10 is not 16:9

    def test_1366(self): self.film((1366, 768))

    def test_1280(self): self.film((1280, 720))

    def test_960(self): self.film((960, 540))

    def test_854(self): self.film((854, 480))


def near(cam):
    """A start a little beside the camera."""
    p = cam.p.copy(); p[0] *= 1.01; p[1:4] += (0.03, -0.03, 0.03); p[4:7] += math.radians(0.1); return cf.Camera(p, cam.size)


def far_drawn(cam, far=cf.FAR_SVC_Y, corners=True, light=(1.0, 1.0, 1.0)):
    """The picture of the court with its far service line painted `far` m from the near end."""
    with unittest.mock.patch.object(cf, 'FAR_SVC_Y', far): im = draw_court(cam, 1, cam.size, corners=corners, noise=1.5, **LOOK)
    return cf.TileStore([[np.clip(with_texture(cam, im) * np.array(light), 0, 255).astype(np.uint8)]], cam.size)


def looks(store, start, boot=20, **more):
    """As a film gets them (_find_court_exact): the first look, and when it is refused the second."""
    small = store.small(1920); r = cf.exact_camera(store, start, 'bright', small, boot, **more)
    if r['ok'] or not r['near_band']: return r
    v = cf.exact_camera(store, start, 'bright', small, boot, band=True, **more); return v if v['ok'] else r


class HiddenFarLine(unittest.TestCase):
    """The far service line behind the net's band: the band's white is not that line, and without it the far end of the court and the open floor speak."""

    @classmethod
    def setUpClass(cls):
        cls.cam = low(); cls.start = near(cls.cam); cls.store = cls.drawn(); cls.small = cls.store.small(1920)
        cls.first, cls.r = (cf.exact_camera(cls.store, cls.start, 'bright', cls.small, 20, band=b) for b in (False, True))

    @classmethod
    def drawn(cls, far=cf.FAR_SVC_Y, corners=True): return far_drawn(cls.cam, far, corners)

    def judged(self, cam=None, groups=None, keep=None, **more):
        """What exact_judge says of a camera on the features of the right picture (as the second look measured them)."""
        cam = cam or self.r['camera']; g = groups or self.r['groups']; keep = keep or self.r['keep']; e = cf._resid(cam, g, {n: x.get('s', 0.0) for n, x in g.items()}); more.setdefault('hidden', cf.open_line(self.store, cam, self.r['band_px']))
        return cf.exact_judge(cam, g, keep, e, self.r['uncertainty'], band_h=self.r['band_px'], **more)

    def test_the_band_is_not_the_line(self):
        """The first look reads the band as the line and is refused; the second is sure without it, right, and says so. Both say that the line is hidden."""
        self.assertFalse(self.first['ok']); self.assertIn('far_service', self.first['groups']); self.assertTrue(any('far_service' in w for w in self.first['why']), self.first['why']); self.assertTrue(self.first['hidden'] and self.first['near_band'])
        r = self.r; self.assertTrue(r['ok'], r['why']); self.assertTrue(r['hidden'] and r['near_band']); self.assertNotIn('far_service', r['groups']); self.assertIn("net's band", r['not_used']['far_service'])
        self.assertLess(floor_error(self.cam, r['camera'], cf.feature_points(r['groups'], r['keep'])), 1.0)
        self.assertNotIn('far_service', r['uncertainty']['lines_px']['lines']); self.assertIn('near_service', r['uncertainty']['lines_px']['lines'])     # no promise for a line that nobody sees

    def test_the_first_look_does_not_pass_on_the_band(self):
        """From 2.0 and 2.05 m the band's white fits the camera as well as the line would. The first look has no other reason against it, and yet it does not pass: the second decides, and its camera is the better one."""
        for z in (2.0, 2.05):
            c = low(z); st = far_drawn(c); a, b = (cf.exact_camera(st, near(c), 'bright', st.small(1920), 20, band=band) for band in (False, True)); off = lambda r: floor_error(c, r['camera'], cf.feature_points(r['groups'], r['keep']))
            self.assertFalse(a['ok']); self.assertEqual(len(a['why']), 1, a['why']); self.assertIn('its own white was read as that line', a['why'][0]); self.assertTrue(a['near_band']); self.assertTrue(b['ok'], b['why']); self.assertLess(off(b), off(a)); self.assertNotIn('far_service', b['groups'])
        c = low(2.2); st = far_drawn(c); r = cf.exact_camera(st, near(c), 'bright', st.small(1920), 20); self.assertTrue(r['ok'] and r['hidden'], r['why']); self.assertNotIn('far_service', r['groups'])          # no such sample: nothing against the first look

    def test_no_fit_of_the_second_look_sees_the_band(self):
        """Neither the rough pass nor the fine one: a first fit that leans on the band's white puts the second one beside the lines."""
        real = cf.fit_robust; got = []

        def spy(groups, start): got.append('far_service' in groups); return real(groups, start)
        with unittest.mock.patch.object(cf, 'fit_robust', spy): cf.exact_camera(self.store, self.start, 'bright', self.small, 0, band=True); n = len(got); cf.exact_camera(self.store, self.start, 'bright', self.small, 0)
        self.assertGreaterEqual(n, 2); self.assertEqual(got[:2], [False, False]); self.assertIn(True, got[n:])

    def test_the_track_does_not_follow_the_band(self):
        """The Tracker keeps no row for the hidden line: the band's stripe moves with the net, metres nearer. Nor for a box that it hides in part."""
        r = self.r; boxes = cf.floor_boxes(r['camera']); high = AnyPhone.tracker(self.cam, **LOOK).high; rows = lambda h: {n for _, n in cf.Tracker(r['camera'], high, boxes, self.store, unc=r['uncertainty'], band_h=h).zero}
        self.assertIn('far_service', rows(None)); self.assertEqual(rows(r['band_px']), rows(None) - {'far_service'}); real = cf.on_the_band; some = lambda cam, q, h, *a: real(cam, q, h, *a) & (np.arange(len(q)) == 0)
        with unittest.mock.patch.object(cf, 'on_the_band', some): self.assertEqual(rows(r['band_px']), rows(None) - {'far_service'})
        self.assertEqual([('far_service' in cf.Tracker(r['camera'], high, boxes, self.store, band_h=h).promise['lines']) for h in (None, r['band_px'])], [True, False])

    def test_a_line_beside_the_band_is_refused(self):
        """The line painted 1.05 m farther (seen over the net) or 1.45 m nearer (seen through the mesh): the picture is not that of the camera's court. In
        daylight, at dusk and under lamps."""
        for name, light in dict(LIGHTS, yellow=(0.25, 0.8, 1.0)).items():
            for far in (cf.FAR_SVC_Y + 1.05, cf.FAR_SVC_Y - 1.45):
                st = far_drawn(self.cam, far, light=light); seen, cannot = cf.open_line(st, self.cam, self.r['band_px']); self.assertIsNone(cannot); self.assertGreater(seen, 1.5 * cf.EX_OPEN_LINE, (name, far))
            st = far_drawn(self.cam, light=light); seen, cannot = cf.open_line(st, self.cam, self.r['band_px']); self.assertIsNone(cannot); self.assertLess(seen, 0.75 * cf.EX_OPEN_LINE, name)
        for far in (cf.FAR_SVC_Y + 1.05, cf.FAR_SVC_Y - 1.45): self.assertFalse(looks(self.drawn(far), self.start)['ok'], far)

    def test_the_limit_of_the_open_line(self):
        """At the limit is over it, and a picture that cannot say it is refused with the reason."""
        for hidden, sure in (((cf.EX_OPEN_LINE - 0.01, None), True), ((cf.EX_OPEN_LINE, None), False), ((0.0, 'too small'), False)):
            ok, why = self.judged(hidden=hidden); self.assertEqual(ok, sure, why)
        self.assertIn('too small', why[0])

    def test_what_a_line_beside_the_band_is(self):
        """It goes over most of the court's width: three quarters of it is one, half of it is not. And the line itself, seen at the band's edge from 2.24 m, is none, and neither is a strand of the net."""
        right, wrong = (far_drawn(self.cam, cf.FAR_SVC_Y + d).tile(0, 0) for d in (0, -1.6))
        for x, line in ((5.2, False), (7.6, True)):
            im = right.copy(); k = int(self.cam.project([(x, cf.FAR_SVC_Y - 1.6, 0.0)])[0][0]); im[:, :k] = wrong[:, :k]; v, why = cf.open_line(cf.TileStore([[im]], self.cam.size), self.cam, 9.2); self.assertIsNone(why); self.assertEqual(v >= cf.EX_OPEN_LINE, line, (x, v))
        for share, line in ((0.4, False), (0.6, True)):          # paint worn to six tenths is still a line; at four tenths the picture says no more than a worn floor does
            im = (right + share * (wrong.astype(float) - right)).round().astype(np.uint8); v = cf.open_line(cf.TileStore([[im]], self.cam.size), self.cam, 9.2)[0]; self.assertEqual(v >= cf.EX_OPEN_LINE, line, (share, v))
        c = low(2.24); self.assertLess(cf.open_line(far_drawn(c), c, 9.2)[0], 0.2)
        with unittest.mock.patch.dict(LOOK, strand=0.3): self.assertLess(cf.open_line(far_drawn(self.cam), self.cam, 9.2)[0], 0.2)          # thick strands of the net are all alike: none stands over the others

    def test_a_picture_that_cannot_say_it(self):
        """No paint of the near half to compare with, the open floor out of the picture, or too few px of it, or a line there under a level of the picture: no
        measure is not a no."""
        c, bh = self.cam, self.r['band_px']; self.assertIsNone(cf.open_line(self.store, c, bh)[1])
        self.assertIn('no painted line', cf.open_line(cf.TileStore([[np.full((1080, 1920, 3), 90, np.uint8)]], c.size), c, bh)[1])
        with unittest.mock.patch.object(cf, 'OPEN_NEAR', 5.6): self.assertIn('under the band the floor in the open is too small', cf.open_line(self.store, c, bh)[1])
        self.assertIn('too small', cf.open_line(self.store, c, 60.0)[1])
        faint = far_drawn(c, light=(0.02, 0.02, 0.02)); self.assertIsNotNone(cf.open_line(faint, c, bh)[1])
        with unittest.mock.patch.object(cf, 'OPEN_LEVEL', 200.0): self.assertIn('levels over the floor', cf.open_line(self.store, c, bh)[1])
        paint = cf.own_paint(self.store, c); self.assertTrue((paint > 60).all(), paint)
        with unittest.mock.patch.multiple(cf, OPEN_PLACES=46, own_paint=lambda *a: paint): self.assertIn('(45 places across the court', cf.open_line(self.store, c, bh)[1])

    def test_a_strip_too_narrow_for_its_blur(self):
        """At 4K a line is a blur of 6 px: 4 px of floor in the open have no row with floor beside it, and nobody looked. That is said, and the court is refused; a line that a narrow strip does show still counts. In 1920 px the same strip is enough."""
        c = low(size=(3840, 2160)); st = far_drawn(c, cf.FAR_SVC_Y - 1.5)
        for near_net, least, said in ((1.5, 4, None), (5.7, 4, '0 rows of it to compare'), (5.7, 0.9, '0 rows of it to compare'), (5.5, 4, 'too narrow in the picture (8 px')):
            with unittest.mock.patch.multiple(cf, OPEN_NEAR=near_net, OPEN_ROWS=least): seen, cannot = cf.open_line(st, c, 10.0)
            self.assertTrue(cannot is None if said is None else said in cannot, (near_net, least, cannot)); self.assertEqual(seen >= 1, near_net < 5.7, (near_net, seen))
        self.assertFalse(self.judged(hidden=(0.0, cannot))[0]); c = low(1.95, (3840, 2160)); seen, cannot = cf.open_line(far_drawn(c, 19.2), c, 9.5); self.assertGreater(seen, 1.0)
        with unittest.mock.patch.object(cf, 'OPEN_ROWS', 4.5): v, cannot = cf.open_line(far_drawn(c, 19.2), c, 9.5); self.assertIn('over the net', cannot); self.assertEqual(v, seen)
        with unittest.mock.patch.object(cf, 'OPEN_NEAR', 4.8): self.assertIsNone(cf.open_line(self.store, self.cam, 9.2)[1])

    def test_a_floor_that_gets_lighter_is_no_line(self):
        """The floor beyond the line gets 3 levels lighter with every row up to the far wall, or darker. At the edges of the open floor there are rows on one side only: they go on as they do there, so no row stands out."""
        im = self.store.tile(0, 0).astype(float); up = np.clip(self.cam.project([(5.0, cf.FAR_SVC_Y, 0.0)])[0][1] - np.arange(1080), 0, 40)[:, None, None]
        for by in (3, -3): v, cannot = cf.open_line(cf.TileStore([[np.clip(im + by * up, 0, 255).astype(np.uint8)]], self.cam.size), self.cam, 9.2); self.assertIsNone(cannot); self.assertLess(v, 0.2, by)

    def test_every_place_of_the_line_is_measured_or_hidden(self):
        """From 2.05 to 2.35 m the band covers the line, in whole or in part, and from 2.2 m on the measuring leaves it out before anybody asks (the net's top edge
        is no line). The right court is declared hidden there, or, from 2.3 m, its line is measured; with the line 1.25 m farther or 1.55 m nearer there is no court."""
        for z in (2.05, 2.2, 2.3):
            c = low(z); r = looks(far_drawn(c), near(c)); self.assertTrue(r['ok'], (z, r['why'])); self.assertEqual(r['hidden'], z < 2.3); self.assertEqual("behind the net's band" in r['not_used'].get('far_service', ''), z < 2.3); self.assertTrue(r['hidden'] or r['keep']['far_service'].sum() >= 5)
            for dy in (1.25, -1.55): self.assertFalse(looks(far_drawn(c, cf.FAR_SVC_Y + dy), near(c))['ok'], (z, dy))

    def test_a_wide_film_that_passes_stays_as_it_was(self):
        """A 4K film from 2.05 m: the first look reads the band as the line and passes, as it did before anybody asked, and nothing of the answer changes. The same film in 1920 px had
        no exact court before: there the line is declared hidden. But a line as bright as paint beside the band is another court, also in 4K."""
        c = low(2.05, (3840, 2160)); st = far_drawn(c); said = []; r = cf.exact_camera(st, near(c), 'bright', st.small(1920), 20, said.append); self.assertTrue(r['ok'], r['why']); self.assertFalse(r['hidden']); self.assertTrue(r['near_band']); self.assertNotIn('hidden_floor', r); self.assertNotIn('far_service', r['not_used'])
        self.assertIn('far_service', r['uncertainty']['lines_px']['lines']); self.assertTrue(any('as ever on a film of this size' in m for m in said), said)
        for seen, sure in ((0.99, True), (1.0, False)):
            with unittest.mock.patch.object(cf, 'open_line', lambda *a: (seen, 'cannot')): self.assertEqual(cf.exact_camera(st, near(c), 'bright', st.small(1920), 20)['ok'], sure, seen)
        for dy in (1.1, -1.5): self.assertFalse(looks(far_drawn(c, cf.FAR_SVC_Y + dy), near(c))['ok'], dy)
        c = low(2.05); r = looks(far_drawn(c), near(c)); self.assertTrue(r['ok'], r['why']); self.assertTrue(r['hidden'])

    def test_a_wide_film_stays_as_it_was_only_there(self):
        """Only the first look of a wide film, and only with a line that it measured: without one, and in a second look, a line behind the band is said to be hidden (in part, from 2.205 m)."""
        real = cf.measure_features

        def without(*a): g, bh = real(*a); g.pop('far_service', None); return g, bh
        c = low(2.05, (3840, 2160)); st = far_drawn(c)
        with unittest.mock.patch.object(cf, 'measure_features', without): self.assertTrue(cf.exact_camera(st, near(c), 'bright', st.small(1920), 20)['hidden'])
        c = low(2.205, (3840, 2160)); st = far_drawn(c); r = cf.exact_camera(st, near(c), 'bright', st.small(1920), 20, band=True); self.assertIn('far_service', r['groups']); self.assertTrue(r['hidden'])

    def test_a_line_in_the_open_must_be_found(self):
        """From 2.7 m the line lies in the open. A court without it there is refused (nobody measured the far half's paint); with it, it is sure and not hidden."""
        c = low(2.7); r = looks(far_drawn(c), near(c)); self.assertTrue(r['ok'], r['why']); self.assertFalse(r['hidden'] or r['near_band']); self.assertIn('far_service', r['groups']); self.assertNotIn('hidden_floor', r)
        real = cf.measure_features

        def without(*a): g, bh = real(*a); g.pop('far_service', None); return g, bh
        with unittest.mock.patch.object(cf, 'measure_features', without): v = looks(far_drawn(c), near(c))
        self.assertFalse(v['ok']); self.assertTrue(any('far service line is not found' in w for w in v['why']), v['why'])

    def test_a_line_that_is_hidden_in_part(self):
        """From 2.24 m the net's sag shows the middle of the line over the band. The line is hidden, all of its checks run, the samples beside the band are judged by themselves,
        and the box of the track that lies on the band is not followed."""
        c = low(2.24); self.assertTrue(cf.band_hides(c, 5.0)); on = cf.on_the_band(c, cf.far_line_places(c), 5.0); self.assertTrue(0 < on.sum() < len(on), on.sum())
        r = looks(far_drawn(c), near(c)); self.assertTrue(r['ok'] and r['hidden'], r['why']); self.assertGreaterEqual(r['keep']['far_service'].sum(), 5); self.assertNotIn('far_service', r['not_used'])          # the part in the open is used
        self.assertFalse(looks(far_drawn(c, cf.FAR_SVC_Y + 1.5), near(c))['ok'])
        real = cf.measure_features          # 7.5 m of the line stand out of the band here, but so near its edge that they are one blur with it: not finding them is no refusal

        def without(*a): g, bh = real(*a); g.pop('far_service', None); return g, bh
        with unittest.mock.patch.object(cf, 'measure_features', without): v = looks(far_drawn(c), near(c)); self.assertFalse(any('far service line is not found' in w for w in v['why']), v['why']); self.assertTrue(v['hidden']); self.assertIn(', in part', v['not_used']['far_service'])
        q = cf.far_line_places(v['camera']); self.assertGreaterEqual((~cf.on_the_band(v['camera'], q, v['band_px'])).sum(), cf.EX_SEEN)
        g = {n: dict(x) for n, x in self.r['groups'].items()}; q = self.r['camera'].project(np.c_[np.linspace(1, 9, 30), np.full(30, cf.FAR_SVC_Y)]); q[:12, 1] -= 15; g['far_service'] = dict(kind='line', P3=cf.LINES3['far_service'], pts=q)
        for away, said in ((4, False), (6, True)):          # of the 12 samples beside the band so many are set aside; the 18 on it do not make that a small share
            keep = dict(self.r['keep'], far_service=np.r_[np.arange(12) >= away, np.ones(18, bool)]); why = self.judged(groups=g, keep=keep)[1]; self.assertEqual(any("beside the net's band set aside" in w for w in why), said, (away, why))
        for on_it in (True, False):          # 2 m of the line in the open, and every sample on the band: nobody found it where it should lie
            with unittest.mock.patch.multiple(cf, on_the_band=lambda cam, q, h, edge=1: np.arange(len(q)) >= 20, behind_the_band=lambda *a: np.full(30, on_it)): why = self.judged(groups=g, keep=dict(self.r['keep'], far_service=np.ones(30, bool)), hidden=(0.0, None))[1]
            self.assertEqual(any('far service line is not found' in w for w in why), on_it, why)

    def test_no_error_is_stated_where_nobody_sees(self):
        """The zone behind the band: its floor cells are empty, the file says from where to where and how deep it is, and court_file.floor_error raises there. The
        zone holds every place where a line could lie that the check beside the band does not refuse."""
        r = self.r; z = r['hidden_floor']; self.assertLess(z['y'][0], cf.FAR_SVC_Y - 0.5); self.assertGreater(z['y'][1], cf.FAR_SVC_Y + 0.5); self.assertGreater(z['depth_m'], 1.0); self.assertLessEqual(z['depth_m'], z['y'][1] - z['y'][0])
        self.assertIn(f"{z['y'][0]} to {z['y'][1]} m", r['not_used']['far_service']); self.assertFalse(cf.band_hides(low(3.2), 5.0))
        for dy in (-1.2, 1.1): self.assertFalse(z['y'][0] <= cf.FAR_SVC_Y + dy <= z['y'][1]); self.assertGreaterEqual(cf.open_line(self.drawn(cf.FAR_SVC_Y + dy), r['camera'], r['band_px'])[0], cf.EX_OPEN_LINE, dy)

    def test_no_place_of_the_zone_has_an_error(self):
        """All over the stated zone court_file.floor_error raises, and no block of the track is held to a painted line there, so accuracy_at lies outside. From 2.108 m, and from 2.24 m, where the
        net's sag shows the middle of the far service line over the band."""
        c = low(2.24)
        for r in (self.r, looks(far_drawn(c), near(c))):
            a, b = r['hidden_floor']['y']; unc = r['uncertainty']; doc = dict(accuracy=court_file.EXACT, err_floor_at=[list(v) for v in cf.FLOOR_AT], pieces=[dict(t0=0.0, t1=100.0, err_floor=unc['floor_cm'])])
            for x in np.arange(0, 10.01, 0.5):
                for y in np.r_[np.arange(a, b, 0.05), b]:
                    with self.assertRaises(court_file.CourtError, msg=(x, y)): court_file.floor_error(doc, x, y)
            self.assertTrue(court_file.floor_error(doc, 5.0, 13.5)); self.assertNotIn('far_service', unc['lines_px']['lines']); L = cf.promise_rows(r['camera'], unc, r['band_px'])['lines']; self.assertNotIn('far_service', L)
            for n, v in L.items(): self.assertFalse(((np.round(v[0][:, 1], 2) >= a) & (np.round(v[0][:, 1], 2) <= b)).any(), n)
            self.assertGreater(L['centre_far'][0][:, 1].max(), a - 0.15); P = cf.LINES3['centre_far']; self.assertEqual(cf.in_hidden_floor(r['camera'], P, r['band_px']).tolist(), [a <= round(y, 2) <= b for y in P[:, 1]])
        for y, want in (([15.0, 16.9], [False, True, True, True, False]), ([17.0, 18.0], [False, False, False, True, True])):          # to the cm, as the file states it; and the line itself, too
            with unittest.mock.patch.object(cf, 'hidden_floor', lambda *a: dict(y=y, depth_m=1.0)): self.assertEqual(cf.in_hidden_floor(self.cam, np.c_[np.zeros(5), [14.99, 14.996, 15.0, 16.95, 17.0]], 9.2).tolist(), want)

    def test_the_length_is_asked_with_what_is_free(self):
        """A court of the book's length whose centre line lies 4 cm to the side, or whose lens has a second bend, as the fit found: asked for the length, it is the book's. (With that measure held at the book's, 6 and 10 cm off.)"""
        r = self.r; zero = dict.fromkeys(cf.NUISANCE, 0.0)
        for nu, k2 in ((dict(zero, centre_line=0.04), 0.0), (zero, 0.03)):
            c = cf.Camera([*r['camera'].p[:8], k2], r['camera'].size); c.nu = nu; g = {n: dict(x) for n, x in r['groups'].items() if n in cf.LINES3}
            for n in g: P = cf.LINES3[n]; g[n]['pts'] = c.project(cf._dims(P, n, nu))[((g[n]['pts'][:, None] - r['camera'].project(P)[None]) ** 2).sum(2).argmin(1)]
            self.assertLess(abs(cf.asked_length(g, {n: np.ones(len(x['pts']), bool) for n, x in g.items()}, c)), 0.02, (nu, k2))

    def test_a_court_of_another_length_is_refused(self):
        """Without the far line only the net and the far end hold the length. The fit is asked for it, on the samples of courts 20 and 30 cm short or long:
        not the book's. 5 cm is within what a court may differ, and a court whose far line is seen is not asked."""
        shift = {'net_foot': 0.5, 'net_top': 0.5, 'centre_far': 0.0, 'wall_far': 1.0, 'corner_left': 1.0, 'corner_right': 1.0}; c = self.r['camera']
        for d, sure in ((-0.3, False), (-0.2, False), (0.05, True), (0.2, False), (0.3, False)):
            g = {n: dict(x) for n, x in self.r['groups'].items()}
            for n, k in shift.items():
                if n in g: P = cf.LINES3[n].copy(); Q = P.copy(); Q[:, 1] += k * d; a, b = c.project(P), c.project(Q); i = ((g[n]['pts'][:, None] - a[None]) ** 2).sum(2).argmin(1); g[n]['pts'] = g[n]['pts'] + (b - a)[i]
            keep = {n: np.ones(len(x['pts']), bool) for n, x in g.items()}; long = cf.asked_length(g, keep, c); self.assertEqual(abs(long) <= cf.EX_LENGTH, sure, (d, long)); self.assertTrue(sure or np.sign(long) == np.sign(d), (d, long))
            for hidden, asked in (((0.0, None), True), (None, False)): self.assertEqual(any('comes out' in w for w in self.judged(groups=g, keep=keep, hidden=hidden)[1]), asked and not sure, d)

    def test_no_far_end_is_refused(self):
        """No far corner in the picture: one kind of feature shows the far end, and that is not enough without the far line."""
        st = self.drawn(corners=False); v = cf.exact_camera(st, self.start, 'bright', st.small(1920), 20, band=True); self.assertFalse(v['ok']); self.assertTrue(v['hidden'])
        g = {n: x for n, x in self.r['groups'].items() if n not in cf.FAR_END}; far = [n for n in cf.FAR_END if n in self.r['groups']]; self.assertGreaterEqual(len(far), 2)
        for some, sure in ((far[:1], False), (far[:2], True)):
            h = dict(g, **{n: self.r['groups'][n] for n in some}); keep = {n: self.r['keep'][n] for n in h}
            why = self.judged(groups=h, keep=keep, hidden=(0.0, None))[1]; self.assertEqual(any('far end' in w for w in why), not sure, why)
            self.assertFalse(any('far end' in w for w in self.judged(groups=h, keep=keep, hidden=None)[1]))          # asked only when the line is hidden

    def test_a_shifted_scaled_or_mirrored_court_is_refused(self):
        """The right camera passes; the same with its court shifted, its picture scaled, or itself mirrored left to right does not. From such a start the
        fit comes back to the right court or is not sure."""
        ok, why = self.judged(); self.assertTrue(ok, why); c = self.r['camera'].p
        wrong = {'0.1 m to the side': (1, 0.1, 1), '0.1 m along': (2, 0.1, 1), '0.05 m up': (3, 0.05, 1), 'scaled by 2%': (0, 0.0, 1.02), 'scaled by 0.95': (0, 0.0, 0.95)}; cams = {}
        for name, (i, add, by) in wrong.items(): p = c.copy(); p[i] = p[i] * by + add; cams[name] = cf.Camera(p)
        p = c.copy(); p[1] = 10 - p[1]; p[4] *= -1; p[6] *= -1; cams['mirrored'] = cf.Camera(p)
        for name, cam in cams.items():
            with self.subTest(name): self.assertFalse(self.judged(cam)[0], name)
        for name in ('0.1 m along', 'scaled by 0.95', 'mirrored'):
            with self.subTest('start: ' + name):
                r = looks(self.store, cams[name])
                if r['ok']: self.assertLess(floor_error(self.cam, r['camera'], cf.feature_points(r['groups'], r['keep'])), 2.0, name)          # as in AnyCamera

    def test_a_wrong_court_of_the_whole_film_calls_the_witness(self):
        """The whole film's rough court is wrong, and the second look has that as its only reason against the stretch: the witness is asked, and decides (Slides.test_the_witness)."""
        p = self.cam.p.copy(); p[2] += 0.35; wrong = cf.Camera(p); sol = cf.solve(self.small); wrong.samples = {k: np.asarray(v, float) + (0.0, 12.0) for k, v in sol['samples'].items() if v is not None and len(v)}; wrong.feats = np.concatenate(list(wrong.samples.values()))
        times = np.arange(15.0, 1500.0, 30.0); film = unittest.mock.Mock(size=self.cam.size); asked = []
        with unittest.mock.patch.object(cf, 'find_court', lambda fr, follow: asked.append(follow) or dict(status='ok', _whole=sol)):
            first, r = (cf.first_camera(film, self.store, wrong, {}, times, np.zeros((len(times), 4, 2)), np.ones(len(times), bool), (600.0, 900.0), 20, lambda *a: None, second) for second in (False, True))
        self.assertFalse(first['ok']); self.assertNotIn('witness', first); self.assertEqual(asked, [True]); self.assertTrue(r['ok'], r['why']); self.assertEqual(r['witness']['status'], 'ok')

    def test_where_the_net_is(self):
        """under_the_top: the pixels between a point of the net and the net's top over it, for a camera low, high, rolled or with a lens bend; no answer beside the posts."""
        for cam in (self.cam, cf.Camera(CAM4K, (3840, 2160)), cf.Camera(self.cam.p[:7].tolist() + [-0.05])):
            for x in (1.0, 5.0, 8.5):
                top = cf.NET_POST_Z - cf.TOP_SAG * (1 - ((x - 5) / 5) ** 2); q = cam.project(np.array([(x, cf.NET_Y, z) for z in (top + 0.2, top, top - 0.05, 0.1)])); u = cf.under_the_top(cam, q)
                self.assertTrue(np.allclose(u, np.linalg.norm(q - q[1], axis=1) * (-1, 1, 1, 1), atol=0.05), (x, u))
            self.assertTrue(np.isnan(cf.under_the_top(cam, cam.project(np.array([(-0.5, cf.NET_Y, 0.5), (10.5, cf.NET_Y, 0.5)])))).all())
        q = self.cam.project(np.array([(5.0, cf.NET_Y, z) for z in (0.88, 0.85, 0.5)])); self.assertEqual(cf.on_the_band(self.cam, q, 8.0).tolist(), [True, True, False])
        self.assertFalse(cf.on_the_band(self.cam, np.array([[-4000.0, 500.0]]), 8.0).any())
        m = cf.BAND_BLUR * self.cam.size[0] / 3840.0 + 2; q = self.cam.project(np.array([(5.0, cf.NET_Y, cf.NET_POST_Z - cf.TOP_SAG)])) - (0, 1.5 * m); self.assertEqual([bool(cf.on_the_band(self.cam, q, 8.0, e)[0]) for e in (1, 2)], [False, True])
        p = self.cam.p.copy(); p[4] += math.radians(40); q = cf.far_line_places(cf.Camera(p)); self.assertTrue(0 < len(q) < 97, len(q)); self.assertTrue(((q >= 0) & (q < (1920, 1080))).all())          # a phone turned away sees a part of the line
        lines = lambda *a: set(cf.promise_rows(self.cam, None, *a)['lines']); self.assertEqual(lines() - lines(8.0), {'far_service'})          # no block of the track is held to a line that nobody sees
        Y = np.arange(cf.NET_Y, cf.FAR_Y, 0.01); D = [Y[cf.on_the_band(self.cam, self.cam.project(np.c_[np.full(len(Y), x), Y]), 8.0)] for x in range(11)]; z = cf.hidden_floor(self.cam, 8.0); D = [d for d in D if len(d)]          # the zone: as deep as at its deepest place
        self.assertLess(min(np.ptp(d) for d in D), max(np.ptp(d) for d in D) - 0.05); self.assertAlmostEqual(z["depth_m"], max(np.ptp(d) for d in D), delta=0.03); self.assertAlmostEqual(z['y'][0], min(d[0] for d in D), delta=0.1); self.assertAlmostEqual(z['y'][1], max(d[-1] for d in D), delta=0.1)

    def test_only_what_lies_on_the_band_goes(self):
        """Samples of the far line go only where they lie on the band and the camera puts the line behind it; what is left is judged, and a line in the open stays whole."""
        line = lambda cam: cam.project(np.c_[np.linspace(1, 9, 30), np.full(30, cf.FAR_SVC_Y), np.zeros(30)]); mk = lambda q: {'far_service': dict(kind='line', P3=cf.LINES3['far_service'], pts=q)}
        g = mk(line(self.cam)); self.assertTrue(cf.behind_the_band(self.cam, g, 8.0).all()); cf.off_the_band(self.cam, g, 8.0); self.assertNotIn('far_service', g)
        for n, left in ((10, 10), (5, 5), (4, None)):                                                              # stripes 25 px over the net; four are no line
            q = line(self.cam); q[:n, 1] -= 25; g = mk(q); cf.off_the_band(self.cam, g, 8.0); self.assertEqual(len(g['far_service']['pts']) if g else None, left)
        for high in (1.0, 3.2):                                                                                  # from lower or higher the line is beside the band
            p = self.cam.p.copy(); p[3] = high; cam = cf.Camera(p); g = mk(line(cam)); cf.off_the_band(cam, g, 8.0); self.assertEqual(len(g['far_service']['pts']), 30, high)
        q = cam.project(cf.top_points(61)[5:-5]) + [0, 3.0]; g = mk(q); self.assertTrue(cf.on_the_band(cam, q, 8.0).all())      # the band's white, but this camera (3.2 m) sees the
        cf.off_the_band(cam, g, 8.0); self.assertEqual(len(g['far_service']['pts']), len(q))                                 # line beside it: these samples stay and speak against it
        g = {}; cf.off_the_band(self.cam, g, 8.0); self.assertEqual(len(cf.behind_the_band(self.cam, g, 8.0)), 0)

    def test_a_phone_that_slid_into_the_band(self):
        """The film's camera (2.34 m) sees the far service line; before 900 s the phone stood 10 cm lower and the band hid it. The first look has a camera, and the fit for the time
        before gets the second look by itself. Only one camera has a hidden floor: the file states no zone for the film, and floor_error says it for each time."""
        a, b = low(2.24), low(2.34); rep = DrawnFilm([(0, a, True), (900, b, True)], 1500.0, noise=1.5, **LOOK).court(); self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']; self.assertNotIn('second_look', rep['exact'])
        self.assertEqual(len(doc['cameras']), 2, rep['exact']['refits']); z = rep['exact']['refits'][0]['hidden_floor']['y']; self.assertNotIn('hidden_floor', doc); self.assertTrue(z[0] < cf.FAR_SVC_Y < z[1])
        for t, cam in ((100.0, a), (800.0, a), (1000.0, b), (1450.0, b)): self.assertLess(floor_error(cam, cf.camera_at(doc, t, cam.size)), 2.0, t)
        for t in (None, 100.0):
            with self.assertRaises(court_file.CourtError) as e: court_file.floor_error(doc, 5.0, cf.FAR_SVC_Y, t)
            self.assertNotIsInstance(e.exception, court_file.NoCamera)
        self.assertTrue(court_file.floor_error(doc, 5.0, cf.FAR_SVC_Y, 1400.0))

    def test_a_film_from_there(self):
        """The whole of find_court_exact on a drawn film from this place, with a slide of the phone at 900 s (2 cm sideways, 3 cm up): two cameras, both right, and
        neither track follows the band. The stated zone is what neither camera sees; nowhere in it an error is stated, at no time. A far service line of which the fit kept
        too few samples is not used, and is listed so once."""
        p = self.cam.p.copy(); p[1:4] += (0.02, 0.0, 0.03); p[4:7] += np.radians((0.1, -0.05, 0.1)); b = cf.Camera(p); real = cf.Tracker; told = []

        def spy(*a, **k): told.append(k.get('band_h')); return real(*a, **k)
        exact = cf.exact_camera

        def few(*a, **k):
            r = exact(*a, **k)
            if r['ok']: r['groups']['far_service'] = dict(kind='line', P3=cf.LINES3['far_service'], pts=r['camera'].project(cf.LINES3['far_service'][20:25])); r['keep']['far_service'] = np.arange(5) > 0
            return r
        with unittest.mock.patch.multiple(cf, Tracker=spy, exact_camera=few): rep = DrawnFilm([(0, self.cam, True), (900, b, True)], 1500.0, noise=1.5, **LOOK).court()
        self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']; self.assertEqual(len(doc['cameras']), 2, rep['exact']['refits']); self.assertEqual(len(told), 2); self.assertTrue(all(told), told)
        for t, cam in ((100.0, self.cam), (800.0, self.cam), (1000.0, b), (1450.0, b)): self.assertLess(floor_error(cam, cf.camera_at(doc, t, cam.size)), 2.0, t)
        tried = rep['exact']['tried']; self.assertGreaterEqual(len(tried), 2); self.assertEqual([t.get('look') for t in tried], [None] * (len(tried) - 1) + [2], tried); self.assertTrue(rep['exact']['second_look']); self.assertTrue(all("net's band" in f['not_used']['far_service'] for f in rep['exact']['refits'] if f['ok']))
        self.assertIn("net's band", doc['exact']['not_used']['far_service']); self.assertNotIn('far_service', doc['exact']['used']); self.assertIn('centre_far', doc['exact']['used'])
        zones = [f['hidden_floor']['y'] for f in rep['exact']['refits']]; self.assertEqual(len(zones), 1); y = doc['hidden_floor']['y']; self.assertEqual(y[1], zones[0][1]); self.assertGreater(y[0], zones[0][0]); self.assertLessEqual(doc['hidden_floor']['depth_m'], rep['exact']['refits'][0]['hidden_floor']['depth_m']); self.assertFalse(y[0] <= doc['accuracy_at'][1] <= y[1], doc['accuracy_at'])
        for t in (None, 100.0, 1400.0):
            for x in (0.0, 5.0, 10.0):
                for v in (*y, sum(y) / 2):
                    with self.assertRaises(court_file.CourtError): court_file.floor_error(doc, x, v, t)
        z = doc['hidden_floor']; self.assertIn('no error', z['why']); self.assertTrue(z['y'][0] < cf.FAR_SVC_Y - 0.5 < cf.FAR_SVC_Y + 0.5 < z['y'][1]); self.assertIn(f"{z['depth_m']:.0f}", ('1', '2'))
        for y, there in ((cf.SVC_Y, True), (cf.NET_Y, True), (cf.FAR_SVC_Y, False), (cf.FAR_SVC_Y + 0.5, False), (cf.FAR_SVC_Y - 0.5, False)):
            if there: self.assertGreater(min(court_file.floor_error(doc, 5.0, y, 500.0)), 0.0)
            else:
                with self.assertRaises(court_file.CourtError): court_file.floor_error(doc, 5.0, y, 500.0)


class Slides(unittest.TestCase):
    """Tracker and judge_block on drawn 4K courts: a turn is a turn, a slide never is, one bad box decides nothing."""

    @classmethod
    def setUpClass(cls):
        cls.cam = cf.Camera(CAM4K, (3840, 2160)); cls.high = [(240, 480, 480, 240), (1000, 420, 480, 240), (1440, 500, 480, 240), (2000, 430, 480, 240), (2640, 420, 480, 240), (3120, 480, 480, 240)]
        cls.W = []
        for (x, y, w, h) in cls.high:                                                # where each high box looks: the first of the glass walls
            d = cls.cam.R.T @ np.array([*((np.array([x + w / 2, y + h / 2]) - cls.cam.c) / cls.cam.f), 1.0])
            s = [(v - cls.cam.C[a]) / d[a] for a, v in ((0, 0.0), (0, 10.0), (1, 20.0)) if abs(d[a]) > 1e-9]; cls.W.append(cls.cam.C + min(v for v in s if v > 0) * d)
        cls.W = np.array(cls.W); cls.floor = cf.floor_boxes(cls.cam); cls.tr = cf.Tracker(cls.cam, cls.high, cls.floor, cls.pic(cls.cam, 1))

    @staticmethod
    def pic(cam, seed):
        im = draw_court(cam, seed, cam.size, corners=True); return cf.TileStore([[im]], cam.size)

    def sample(self, move, df=0.0):
        p = self.cam.p.copy(); p[1:7] += move; p[0] *= 1 + df; true = cf.Camera(p, self.cam.size); pic = self.pic(true, 2)
        d = true.project(self.W) - self.cam.project(self.W) + np.random.default_rng(3).normal(0, 0.15, (len(self.high), 2))
        return true, self.tr.sample(0.0, d, [pic.crop(*b) for b in self.floor], [np.zeros(4)])

    def test_a_turn_is_a_turn(self):
        """A turn, and a turn with 0.3% more focal length (a warm lens): accepted, the court lines right to half a pixel."""
        for move, df in ((np.radians([0.2, -0.15, 0.3]), 0.0), (np.radians([0.5, -0.4, 0.6]), 0.003)):
            true, s = self.sample([0, 0, 0, *move], df); why, facts = self.tr.judge([s['e']] * 3)
            self.assertIsNone(why, facts); self.assertLess(floor_error(true, cf.turned(self.cam, s['turn'])), 0.6); self.assertAlmostEqual(s['turn'][3], df, delta=0.0003)

    def test_a_warm_lens_has_a_limit(self):
        """Review of the whole match, finding 1: 0.5% of focal length is a warm lens, and the track has it. 1.5% or more (a zoom, a
        crop, another lens) is not: no turn, however well the whole picture fits it."""
        for df in (0.005, -0.005, 0.008):
            true, s = self.sample([0.0] * 6, df); self.assertAlmostEqual(s['turn'][3], df, delta=0.0003); why, facts = self.tr.judge([s['e']] * 3)
            self.assertIsNone(why, facts); self.assertLess(floor_error(true, cf.turned(self.cam, s['turn'])), facts['err_px'])
        for df in (0.015, 0.03, 0.05, 0.08, -0.015, -0.03, -0.05): self.assertIsNone(self.sample([0.0] * 6, df)[1], df)

    def test_the_prior_of_the_focal_length_is_not_an_outlier(self):
        """Rows that ask for 5% more focal length do not switch the prior off: with few of them it holds."""
        A = np.c_[np.eye(4)[:, :3], np.zeros(4)]; A[3, 3] = 20.0; x, _, _ = cf._robust(A, np.array([0, 0, 0, 1.0]), 0.5, cf.EX_TURN_SD)
        self.assertLess(abs(x[3]), 0.001); x, _, _ = cf._robust(A, np.array([0, 0, 0, 1.0]), 0.5, cf.EX_TURN_SD, [0, 0, 0, 0.02]); self.assertAlmostEqual(x[3], 0.02, delta=0.001)

    def test_a_block_with_a_focal_ramp_is_cut(self):
        """The focal length runs 0.5% up in one block of 300 s, with no turn: the block is cut, and the camera between its parts is right
        to 1.5 px. The same ramp over 3000 s needs no cut."""
        times = list(np.arange(5.0, 900.0, 10.0)); f = lambda t: 0.005 * float(np.clip((t - 300) / 300, 0, 1)); drift, _ = cf.track_blocks(self.cam, times, [np.array([0, 0, 0, f(t)]) for t in times], [0.0, 900.0])
        self.assertGreaterEqual(sum(300 <= b['t'] <= 600 for b in drift), 4, drift)
        for t in np.arange(10, 890, 20.0): self.assertLess(cf.corner_move(self.cam, np.array([0, 0, 0, f(t)]), np.array([0, 0, 0, court_file._state(drift, t)[1][3] - 1])), 1.5, t)
        times = list(np.arange(15.0, 3000.0, 30.0)); drift, _ = cf.track_blocks(self.cam, times, [np.array([0, 0, 0, 0.005 * t / 3000]) for t in times], [0.0, 3000.0]); self.assertEqual(len(drift), 10)

    def test_the_stated_error_holds(self):
        """Review of the whole match, finding 2: the number of a block that passes is not smaller than its true error. Drawn slides of
        3 to 20 mm in any direction with a turn and a warm lens; then many more as rows alone (noise 0.15 and 0.3 px, boxes
        missing) for this camera and a high one farther back. The error: the worst place of the court's floor lines."""
        rng = np.random.default_rng(4111); n = 0

        def drawn(cam): return cf.Tracker(cam, self.high, cf.floor_boxes(cam), self.pic(cam, 1))
        off = lambda tr, true, x: float(np.linalg.norm(cf.turned(tr.cam, x).project(P) - true.project(P), axis=1).max())
        P = cf.court_lines3(); q, ok = self.cam.project(P, ok=True); P = P[ok & (q >= 0).all(1) & (q < self.cam.size).all(1)]
        for i in range(24):
            v = rng.normal(size=3); v *= rng.uniform(0.003, 0.012) / np.linalg.norm(v); true, s = self.sample([*v, *np.radians(rng.normal(0, 0.15, 3))], float(rng.normal(0, 0.0015)))
            if s is None: continue
            why, facts = self.tr.judge([s['e']] * 3)
            if why is None: n += 1; self.assertLessEqual(off(self.tr, true, s['turn']), facts['err_px'], (v, facts))
        self.assertGreaterEqual(n, 6)
        q = self.cam.p.copy(); q[2:4] += [-1.5, 0.8]; q[5] -= math.radians(5)
        for tr in (self.tr, drawn(cf.Camera(q, self.cam.size))):
            keys = list(tr.G); D = np.array([tr.G[k] for k in keys]); n = 0
            for i in range(400):
                v = rng.normal(size=3); v *= rng.uniform(0.002, 0.016) / np.linalg.norm(v); f = float(rng.normal(0, 0.0015)); u = rng.random(len(keys)) >= (0, 0.25)[i % 2]
                r = (D[:, 4:] @ v + D[:, 3] * f + rng.normal(0, (0.15, 0.3)[i // 2 % 2], len(keys)))[u]; x, _, _ = cf._robust(D[u][:, :4], r, cf.EX_ROW_PX, cf.EX_TURN_SD)
                why, facts = tr.judge([dict(zip([k for k, w in zip(keys, u) if w], r - D[u][:, :4] @ x))])
                if why is None: n += 1; self.assertLessEqual(float(np.linalg.norm(tr.L[:, :, 4:] @ v + tr.L[:, :, 3] * f - tr.L[:, :, :4] @ x, axis=1).max()), facts['err_px'], (i, v, facts))
            self.assertGreaterEqual(n, 40)

    def test_the_cameras_own_spread_is_in_the_number(self):
        """The same block, with a camera whose own spread is 0 px and then 1 px: the stated number holds both."""
        _, s = self.sample([0, 0, 0, *np.radians([0.1, -0.1, 0.1])]); e = [s['e']] * 3; j = lambda sd: cf.judge_block(e, self.tr.G, self.tr.near, self.tr.L, self.tr.sc, sd)
        a, b = j(0.0), j(1.0); self.assertIsNone(a[0]); self.assertIsNone(b[0]); self.assertAlmostEqual(b[1]['err_px'], math.hypot(a[1]['err_px'], 2.0), delta=0.02)

    def test_a_hidden_slide_and_the_noise_add_up(self):
        """Review of 24 December 2026, part 4: the slide that a block can hide and two standard deviations of its noise are added, not taken in quadrature
        (the noise can hide the rest of a longer slide). So the number grows in a straight line with the slide that is allowed."""
        rng = np.random.default_rng(8); _, s = self.sample([0, 0, 0, *np.radians([0.1, -0.1, 0.1])]); e = [{k: v + rng.normal(0, 0.45) for k, v in s['e'].items()}] * 3
        keys = list(self.tr.G); D = np.array([self.tr.G[k] for k in keys]); near = np.array([self.tr.near[k] for k in keys]); R = np.concatenate([v[1] for v in self.tr.promise['lines'].values()])
        def at(k):
            with unittest.mock.patch.object(cf, 'EX_SLIDE_ANY', k * cf.EX_SLIDE_ANY):
                why, facts = cf.judge_block(e, self.tr.G, self.tr.near, self.tr.L, self.tr.sc); self.assertIsNone(why, facts); return np.r_[facts['err_px'], sum(cf.block_error(D, near, 0.45, self.tr.L)), cf.row_error(D, near, 0.45, R)]
        a, b, c = at(1), at(3), at(5); self.assertLess(np.abs(a + c - 2 * b)[0], 0.02); self.assertLess(np.abs(a + c - 2 * b)[1:].max(), 1e-6)
        self.assertGreater((a - (c - a) / 4).min(), 0.1)                     # what is left without a slide: the noise is a part worth having

    def test_a_ray_along_a_side_wall(self):
        """A high box that looks along a side wall from outside the court: what it shows is some metres behind the court at the most, not
        kilometres (its slide row would say that nothing moves there)."""
        for yaw in (-0.0005, 0.0005):
            p = self.cam.p.copy(); p[1:3] = [9.99, -1.0]; p[4:7] = [yaw, 0.0, 0.0]; cam = cf.Camera(p, self.cam.size); tr = cf.Tracker(cam, [(1680, 500, 480, 240)], cf.floor_boxes(cam), self.pic(cam, 1))
            self.assertGreater(np.abs(tr.G[('high', 0, 0)][4]), 0.5 * cam.f / 21.0)

    def test_a_slide_is_not_a_turn(self):
        """Review 1, blocker 4: a pure slide of 1 cm sideways, up or down, or 2 cm along the court, or more, is never taken for
        a turn. Nor is one along the line of sight to the near service line, which moves that line little."""
        for m in ([0.01, 0, 0], [-0.01, 0, 0], [0.03, 0, 0], [0, 0, -0.01], [0, 0, 0.01], [0, 0, -0.03], [0, 0.02, 0], [0, -0.02, 0], [0, 0.06, 0],
                  [0, -0.0125, 0.0079], [0, -0.025, 0.0158], [0, 0.025, -0.0158], [0.007, 0.01, -0.005]):
            true, s = self.sample([*m, 0, 0, 0])
            if s is None: continue
            why, facts = self.tr.judge([s['e']] * 3); self.assertIsNotNone(why, (m, facts))

    def test_one_bad_near_box_does_not_reject(self):
        """One near box 6 px off (a shadow, a bag on the line): dropped, and the block keeps its turn. Two of them do not
        agree with the rest any more: no turn. With one near box left, a slide is not ruled out."""
        _, s = self.sample([0, 0, 0, *np.radians([0.1, -0.1, 0.1])]); e = s['e']; near = sorted({k[0] for k in e if self.tr.near[k]}); self.assertGreaterEqual(len(near), 4)
        off = lambda bad: [{k: v + (6.0 if k[0] in bad else 0.0) for k, v in e.items()}] * 3
        for b in near:
            why, facts = self.tr.judge(off([b])); self.assertIsNone(why, (b, facts)); self.assertEqual(facts['dropped'], 1); self.assertLess(facts['rms_px'], 0.5)
        why, _ = self.tr.judge(off(near[:2])); self.assertIsNotNone(why)
        why, _ = self.tr.judge([{k: v for k, v in e.items() if k[0] not in near[1:]}] * 3); self.assertIsNotNone(why)

    def test_the_light_does_not_move_a_line(self):
        """The same frame darker, brighter, with an offset, and with a shadow's edge over one near box: the same turn to 0.3 px
        at the picture's corners, and accepted."""
        pic = self.pic(self.cam, 4); d = np.zeros((len(self.high), 2)); crops = [pic.crop(*b).astype(float) for b in self.floor]; near = sorted({k[0] for k, v in self.tr.near.items() if v})[0]

        def shadow(i, c):
            if i == near: c = c.copy(); c[:, : c.shape[1] // 2] *= 0.55
            return c
        for name, f in (('dark', lambda i, c: 0.6 * c), ('bright', lambda i, c: 1.08 * c), ('offset', lambda i, c: 0.8 * c + 30), ('shadow', shadow)):
            s = self.tr.sample(0.0, d, [np.clip(f(i, c), 0, 255).astype(np.uint8) for i, c in enumerate(crops)], [np.zeros(4)])
            self.assertIsNotNone(s, name); self.assertLess(np.abs(self.tr._px(s['turn'])).max(), 0.3, name); self.assertIsNone(self.tr.judge([s['e']] * 3)[0], name)

    def test_a_rejected_block_claims_no_time(self):
        """A block whose middle does not hold is halved down to what holds, and a piece ends at its last good sample: nothing
        between it and a rejected time has a camera."""
        times = list(np.arange(15.0, 900.0, 30.0)); ok = lambda js: ('slid' if any(400 < times[j] < 500 for j in js) else None, dict(rms_px=0.1, near_px=0.1))
        drift, _, none = cf.track_pieces(self.cam, times, [np.zeros(4) for _ in times], [0.0, 900.0], ok)
        at = lambda t: cf.turn_at(drift, t)
        self.assertIsNotNone(at(100.0)); self.assertIsNotNone(at(800.0)); self.assertEqual(len({b['piece'] for b in drift}), 2)
        for t in np.arange(406.0, 500.0, 5.0): self.assertIsNone(at(t), t)
        for P in court_file._pieces(drift): self.assertTrue(all(any(abs(b[k] - t) < 0.1 for t in times) or b[k] in (0.0, 900.0) for b, k in ((P[0], 't0'), (P[-1], 't1'))), P)
        self.assertTrue(any('slid' in n[2] for n in none), none)

    def test_a_short_piece_is_no_camera(self):
        """Review of 24 December 2026, part 3: on IMG_7826 the last 7.5 s before the phone fell passed as three blocks of two or three samples, all
        of them read because the phone moved. A piece needs four samples of the regular step (two blocks of two), and extra ones between
        them are no evidence. Before a rejected time, after it, or at the end of the film."""
        def track(times, bad, dur, step=30.0, knock=600.0):
            ok = lambda js: ('slid' if any(bad[0] <= times[j] <= bad[1] for j in js) else None, dict(rms_px=0.1, near_px=0.1)); return cf.track_pieces(self.cam, times, [np.array([0, 0, 0.01 * (t > knock), 0]) for t in times], [0.0, dur], ok, None, step)
        every = list(np.arange(15.0, 600.0, 30.0)); end = [*every, 603.75, 605.6, 607.5, 609.4, 611.25]                                       # the tail: dense samples after a slide
        drift, usable, none = track(end, (550.0, 600.0), 615.0); self.assertEqual(len({b['piece'] for b in drift}), 1, drift); self.assertLess(usable[1], 550.0); self.assertTrue(any('too short' in n[2] for n in none), none)
        drift, _, _ = track(end, (550.0, 600.0), 615.0, None); self.assertEqual(len({b['piece'] for b in drift}), 2)                             # what it was before
        for n in (2, 3, 4, 5):                                             # n samples of the step after a knock
            drift, _, _ = track(every, (-2.0, -1.0), 600.0, knock=every[-n] - 1.0); self.assertEqual(len({b['piece'] for b in drift}), 2 if n >= 2 * cf.EX_PIECE_BLOCKS else 1, (n, drift))
        drift, _, none = track(every, (100.0, 300.0), 600.0); self.assertGreater(drift[0]['t0'], 300.0); self.assertTrue(any(n[0] == 15.0 and 'too short' in n[2] for n in none), none)

    def test_a_new_fit_has_the_same_lens(self):
        unc = dict(f_px=dict(sd=2.0)); f = lambda k: cf.Camera([self.cam.f * k, *self.cam.p[1:]], self.cam.size)
        self.assertIsNone(cf.same_lens(f(1.004), unc, self.cam, unc)); self.assertIn('not the same lens', cf.same_lens(f(1.03), unc, self.cam, unc))

    def test_a_new_fit_follows_the_floor_only_in_a_second_look(self):
        import types
        T = [30.0 * k for k in range(11)]; first = types.SimpleNamespace(colour='bright'); film = types.SimpleNamespace(size=(1920, 1080))
        for second in (False, True):
            asked = []
            with unittest.mock.patch.multiple(cf, steady_stretch=lambda *a: (0.0, 300.0, 0.1), median_tiles=lambda *a: types.SimpleNamespace(small=lambda w: None), solve=lambda im, follow=False: asked.append((follow, cf.PALE_S[0])) or dict(ok=False, reason='none')):
                r, tr = cf.refit(film, first, None, [0.0, 300.0], T, [1] * len(T), np.zeros((len(T), 3, 2)), '', lambda m: None, 0, second)
            self.assertEqual((asked, r['ok'], tr, cf.PALE_S[0]), ([(second, 110), (second, cf.PALE_S_WARM)], False, None, 110))

    def test_the_witness(self):
        """The whole film's rough court is wrong (it holds the time before play). Then the finder's court of the frames like the
        stretch decides: it agrees with the exact camera, or the camera is not sure."""
        times = np.arange(15.0, 1500.0, 30.0); moves = np.zeros((len(times), 4, 2)); p = self.cam.p.copy(); p[0] *= 1.25; wrong = cf.Camera(p, self.cam.size); small = cf.scaled(self.cam, (1920, 1080)); asked = []

        class Film:
            size = self.cam.size
            def small(self, t): asked.append(t); return np.zeros((2, 2, 3), np.uint8)
        store = unittest.mock.Mock(); store.small.return_value = None
        for k, want in ((small, True), (cf.scaled(wrong, (1920, 1080)), False)):
            seen = saw(k, 1.0).samples
            r = dict(ok=False, camera=self.cam, why=['far from the rough court'])
            with unittest.mock.patch.object(cf, 'solve', lambda im, follow=False: dict(ok=True, camera=small)), unittest.mock.patch.object(cf, 'exact_camera', lambda *a, **q: dict(r, why=list(r['why']))), \
                 unittest.mock.patch.object(cf, 'find_court', lambda fr, follow: dict(status='ok', _whole=dict(camera=k, samples=seen))):
                got = cf.first_camera(Film(), store, wrong, {}, times, moves, np.ones(len(times), bool), (600.0, 900.0), 5, lambda *a: None)
            self.assertEqual(got['ok'], want, got['why'])
        self.assertTrue(asked and all(not 600 <= t <= 900 for t in asked))


# court.json of IMG_7826 as the finder of 20 December 2026 wrote it (numbers only), and what the readers of commit
# 7112d17 made of it
OLD_COURT = json.loads('''{"NET_FOOT_Y": 694, "FAR_TOP_Y": 620, "FAR_L0": 753, "FAR_R0": 1180, "POST_L": 541, "POST_R": 1395, "SIDE_SLOPE": 0.35, "WALL_OUT_Y": 882, "FAR_H0": 73, "FAR_H1": 145,
 "TILES": [[488, 429, 640, 400], [808, 429, 640, 400], [0, 440, 640, 640], [1280, 440, 640, 640]],
 "H": [[29270.47831947, 33365.53581393, -146099.09453499], [140.74560197, 18835.88501649, 50848.50359984], [-0.22372929, 34.55804352, 1.0]],
 "camera": {"f": 853.2, "C": [4.972, -0.006, 1.75], "ypr": [-0.372, -0.337, 0.51], "k1": -0.00031, "size": [1920, 1080]}, "confidence": 0.71}''')


def drift_court(knock=1500.0, end=3000.0, turn=(0.5, -0.3, 0.4)):
    """An exact court.json with a drift track: one turn until `knock`, another after it, usable until `end`."""
    cam = cf.Camera(CAM4K, (3840, 2160)); zero = [0.0, 0.0, 0.0]
    doc = dict(cf.court_fields(cf.scaled(cam, (1920, 1080))), accuracy='exact', accuracy_px=1.3, confidence=0.7, usable_s=[0.0, end],
               camera_4k=dict(f=cam.f, C=cam.C.tolist(), ypr=np.degrees(cam.p[4:7]).tolist(), k1=cam.k1, size=[3840, 2160]))
    doc['drift'] = [dict(t0=0.0, t1=knock - 1, t=(knock - 1) / 2, ypr_delta=zero, n=9, piece=0),
                    dict(t0=knock + 1, t1=end, t=(knock + 1 + end) / 2, ypr_delta=list(turn), n=9, piece=1)]
    return doc


class Readers(unittest.TestCase):
    """court_file: the one way to read a court (review 1, blockers 1 and 2). The readers themselves: test_ball_3d.py,
    test_player_tracks.py, test_score_bridge.py."""

    def test_a_rough_court_says_so(self):
        """The finder's own court is coarse: the word, the error beside it, no high confidence, and a clear error for a
        reader that needs the exact camera."""
        cam = cf.Camera(TRUE_CAM); rep = cf.find_court([draw_court(cam, seed=i) for i in range(9)])
        self.assertEqual(rep['status'], 'ok', rep.get('detail')); doc = rep['court']
        self.assertEqual(doc['accuracy'], 'coarse'); self.assertGreaterEqual(doc['accuracy_px'], 20); self.assertLessEqual(doc['confidence'], 0.3)
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, 'court.json')
            with open(f, 'w') as fh: json.dump(doc, fh)
            self.assertIsInstance(cf.load_camera(f), cf.Camera)
            with self.assertRaises(cf.CoarseCourt) as e: cf.load_camera(f, need_exact=True)
            self.assertIn('coarse', str(e.exception))
            with self.assertRaises(cf.CoarseCourt): court_file.load_court(f, need_exact=True)

    def test_the_fallback_of_7112d17_is_coarse(self):
        """The files that film_report wrote before this review (the coarse court with exact.status failed)."""
        doc = dict(OLD_COURT, exact=dict(status='failed', why=['net_top: held-in error']))
        self.assertEqual(court_file.accuracy(doc), 'coarse')
        with self.assertRaises(cf.CoarseCourt) as e: cf.load_camera(doc, need_exact=True)
        self.assertIn('net_top', str(e.exception))

    def test_the_camera_of_a_film_time(self):
        doc = drift_court(); P = [(5.0, 16.95, 0.0)]
        a, b = (cf.load_camera(doc, t, need_exact=True, size=(3840, 2160)) for t in (700.0, 2200.0))
        self.assertLess(np.abs(a.project(P) - cf.Camera(CAM4K, (3840, 2160)).project(P)).max(), 0.05)
        self.assertGreater(np.abs(a.project(P) - b.project(P)).max(), 5.0)
        for t in (-1.0, 1500.0, 3001.0):
            with self.assertRaises(cf.NoCamera): cf.load_camera(doc, t)
            with self.assertRaises(cf.NoCamera): court_file.load_court(doc, t)
        with self.assertRaises(cf.NoCamera): court_file.camera_at(doc, 1490.0, 1510.0)        # a rally with the knock in it
        for a, b in ((1490.0, 1510.0), (2200.0, 700.0)):                                         # ... and the two times in the other order
            with self.assertRaises(cf.NoCamera): court_file.camera_at(doc, b, a)
        self.assertEqual(court_file.camera_at(doc, 900.0, 700.0), court_file.camera_at(doc, 700.0, 900.0))
        late = court_file.load_court(doc, 2200.0)                                                # for a reader that knows no drift
        self.assertNotEqual(late['NET_FOOT_Y'], doc['NET_FOOT_Y']); self.assertNotIn('drift', late)

    def test_a_warm_lens_and_a_second_camera(self):
        """The two new fields of a drift block (24 December 2026): f_scale (the focal length of that time) and cam (which of
        cameras, after a slide). A file without them is read as before; a rally with the slide in it has no camera."""
        doc = drift_court(); a = cf.Camera(CAM4K, (3840, 2160)); p = a.p.copy(); p[1:4] += [0.05, 0.0, -0.03]; b = cf.Camera(p, a.size)
        before = court_file.camera_at(doc, 700.0); doc['cameras'] = [doc['camera_4k'], cf._cam_doc(b)]
        doc['drift'][0]['f_scale'] = 0.997; doc['drift'][1].update(cam=1, ypr_delta=[0.0, 0.0, 0.0])
        g = cf.camera_at(doc, 700.0, a.size); self.assertAlmostEqual(g.f / a.f, 0.997, 5); self.assertTrue(np.allclose(g.C, a.C, atol=1e-3)); self.assertAlmostEqual(before['f'] * 0.997, court_file.camera_at(doc, 700.0)['f'], 1)
        g = cf.camera_at(doc, 2200.0, a.size); self.assertAlmostEqual(g.f, b.f, 1); self.assertTrue(np.allclose(g.C, b.C, atol=1e-3))
        self.assertLess(np.abs(g.project([(5.0, 3.05, 0.0)]) - b.project([(5.0, 3.05, 0.0)])).max(), 0.05)
        with self.assertRaises(cf.NoCamera): court_file.camera_at(doc, 1490.0, 1510.0)

    def test_the_stated_error_of_a_film_time(self):
        """A block says its own error (err_px); a reader gets that of its time: of the two blocks a turn between them comes from, the
        larger. A file that does not say it gives accuracy_px."""
        doc = drift_court(); self.assertEqual(court_file.error_px(doc, 700.0), 1.3); self.assertEqual(court_file.load_court(doc, 700.0)['accuracy_px'], 1.3)
        z = [0.0, 0.0, 0.0]; doc['drift'] = [dict(t0=300.0 * i, t1=300.0 * (i + 1), t=300.0 * i + 150, ypr_delta=z, err_px=e, piece=int(i == 3)) for i, e in enumerate((3.0, 5.0, 4.0, 2.0))]
        doc['accuracy_px'] = 5.0
        for t, e in ((10.0, 3.0), (150.0, 3.0), (200.0, 5.0), (450.0, 5.0), (700.0, 5.0), (760.0, 4.0), (890.0, 4.0), (1000.0, 2.0)): self.assertEqual(court_file.error_px(doc, t), e, t); self.assertEqual(court_file.load_court(doc, t)['accuracy_px'], e)
        self.assertEqual(court_file.error_px(doc, 10.0, 500.0), 5.0); self.assertEqual(court_file.error_px(doc), 5.0)
        with self.assertRaises(cf.NoCamera): court_file.error_px(doc, 1300.0)
        self.assertEqual(court_file.error_px(dict(accuracy='coarse', accuracy_px=40.0), 5.0), 40.0)

    def test_the_error_on_the_floor_at_a_place_and_a_film_time(self):
        """What a call of a ball in or out asks: cm along X and Y at that place, of the piece of that time, between the places of the table.
        Never a guess: a coarse or an older file, a time without a camera and a place that no camera sees raise."""
        doc = drift_court(); fe = court_file.floor_error
        with self.assertRaises(cf.CourtError): fe(doc, 5.0, 3.05, 700.0)                          # an older file: it does not say it
        doc['err_floor_at'] = [[0.0, 5.0, 10.0], [0.0, 3.0, 17.0]]; row = lambda k: [[None] * 3, [[4.0 * k, 1.0 * k], [1.0 * k, 1.0 * k], [4.0 * k, 1.0 * k]], [[6.0 * k, 15.0 * k]] * 3]
        doc['pieces'] = [dict(t0=0.0, t1=1499.0, err_floor=row(1)), dict(t0=1501.0, t1=3000.0, err_floor=row(2))]
        self.assertEqual(fe(doc, 5.0, 3.0, 700.0), (1.0, 1.0)); self.assertEqual(fe(doc, 2.5, 3.0, 700.0), (2.5, 1.0)); self.assertEqual(fe(doc, 10.0, 10.0, 700.0), (5.0, 8.0))
        self.assertEqual(fe(doc, 5.0, 3.0, 2200.0), (2.0, 2.0)); self.assertEqual(fe(doc, 5.0, 3.0), (2.0, 2.0)); self.assertEqual(fe(doc, 10.0, 17.0, 700.0), (6.0, 15.0))
        for t, t1 in ((1500.0, None), (1490.0, 1510.0), (3001.0, None)):
            with self.assertRaises(cf.NoCamera): fe(doc, 5.0, 3.0, t, t1)
        with self.assertRaises(cf.CourtError): fe(doc, 5.0, 2.0, 700.0)                           # one of the places around it is not seen
        with self.assertRaises(cf.CoarseCourt): fe(court_file.coarse(doc), 5.0, 3.0, 700.0)
        for x, y in ((-5.0, 10.0), (-0.01, 10.0), (10.01, 10.0), (5.0, 17.01), (5.0, -1.0), (float('nan'), 10.0)):      # outside the court: not the number of its edge
            with self.assertRaises(cf.CourtError): fe(doc, x, y, 700.0)
        alone = {k: v for k, v in doc.items() if k != 'drift'}                                     # pieces without a track: each piece still says its own time
        self.assertEqual(fe(alone, 5.0, 3.0, 700.0), (1.0, 1.0))
        for t, t1 in ((1500.0, None), (1400.0, 1600.0), (9999.0, None)):
            with self.assertRaises(cf.NoCamera): fe(alone, 5.0, 3.0, t, t1)

    def test_a_place_that_the_camera_does_not_see_has_no_bound(self):
        """Review of 24 December 2026, blocker 2: a phone low on the glass sees no floor in front of it, and a table that gives cm there reads as if it
        did. Each place of the table is a number where the picture has it and None elsewhere, for any phone; floor_error then raises."""
        for name in ('film', 'low', '1x_close', 'high', 'side'):
            cam = phone(name); P = cf.floor_places(); q, ok = cam.project(P, ok=True); seen = ok & (q >= 0).all(1) & (q < cam.size).all(1); self.assertTrue(0 < (~seen).sum() < len(P), name)
            B = cf.floor_scale(cam, P); self.assertTrue(np.isnan(B[~seen]).all(), name); self.assertTrue(np.isfinite(B[seen]).all(), name)
            D = drift_court()['drift'][0]; block = dict(D, **{k: 1.0 for k in ('rms_px', 'near_px', 'err_px', 'err_cm', 'err_share')}, err_at=[5.0, 3.05], err_lines={}, err_floor=cf._grid(np.abs(B).sum(2) * 1000))
            doc = dict(accuracy='exact', drift=[block], pieces=[cf.piece_doc([dict(block)])], err_floor_at=[list(v) for v in cf.FLOOR_AT], camera=cf._cam_doc(cam))
            for (x, y, _), s in zip(P, seen):
                if s: self.assertGreater(min(court_file.floor_error(doc, x, y, 5.0)), 0, (name, x, y))
                else: self.assertRaises(cf.CourtError, court_file.floor_error, doc, x, y, 5.0)

    def test_the_film_time_of_a_clip(self):
        """Review 2, blocker A: a reel folder counts in clip time. The numbers: two clips of a real folder (m6s1-v7)."""
        with tempfile.TemporaryDirectory() as d:
            m = os.path.join(d, 'match'); v = os.path.join(d, 'v8d'); os.makedirs(m); os.makedirs(v)
            self.assertEqual(court_file.film_clock(m)('c1', 26.96), 26.96)               # neither file: the film itself
            def w(name, doc):
                with open(os.path.join(d, name), 'w') as fh: json.dump(doc, fh)
            w('match/stretches.json', {'stretches': [[0.0, 23.457], [23.457, 53.453]]})
            with self.assertRaises(cf.NoCamera): court_file.film_clock(m)('c1', 26.96)   # one of the two: not known
            w('film.json', {'clips': [[2698.87, 2722.327], [2850.28, 2880.277]]})
            for folder in (m, v):                                                          # a variant folder has the clips of match/
                at = court_file.film_clock(folder)
                self.assertAlmostEqual(at('c0', 3.5), 2702.37, 6); self.assertAlmostEqual(at('c1', 26.96), 2853.783, 6)
                for clip in ('c2', 'x', None):
                    with self.assertRaises(cf.NoCamera): at(clip, 3.5)

    def test_an_old_file_is_read_as_before(self):
        self.assertIs(court_file.load_court(OLD_COURT, 1234.0, need_exact=True), OLD_COURT)
        self.assertIs(court_file.camera_at(OLD_COURT, 99999.0), OLD_COURT['camera'])
        want = [853.2, 4.972, -0.006, 1.75, -0.006492624817418906, -0.005881759579220891, 0.00890117918517108, -0.00031]
        self.assertLess(np.abs(cf.load_camera(OLD_COURT, 1234.0, need_exact=True).p - want).max(), 1e-12)

    def test_a_second_bend_term_is_kept(self):
        cam = cf.Camera([853.0, 5.0, 0.0, 1.75, 0.0, 0.0, 0.0, -0.02, 0.008]); doc = cf.court_fields(cam)
        self.assertTrue(np.allclose(cf.load_camera(doc).project([(1.0, 4.0, 0.0)]), cam.project([(1.0, 4.0, 0.0)]), atol=0.1))


class PickTrack(unittest.TestCase):
    """pick_track tries only the tracks that can win (_may_win). Its answer is the answer of all of them."""

    def cases(self, n=250, seed=3):
        rng = np.random.default_rng(seed)
        for _ in range(n):
            kind, tol = int(rng.integers(5)), float(rng.choice([0.5, 2, 6, 15])); s = np.sort(rng.uniform(0, rng.choice([1, 10, 500, 3000]), int(rng.integers(1, 60)))) + rng.choice([0, 1000])
            if kind == 1: s = np.round(s)                 # places that are equal
            if kind == 2: s = s[::-1].copy()
            u = (s - s.mean()) / (np.ptp(s) + 1e-9); track = np.stack([np.ones(len(s)), u, u * u], 1) @ rng.normal(0, [3 * tol, 2 * tol, tol]); C = []
            for i in range(len(s)):
                o = rng.uniform(-10 * tol, 10 * tol, int(rng.integers(0, 7)))
                if len(o) and rng.random() < 0.7: o[0] = track[i] + rng.normal(0, tol / 3)
                if kind == 3: o = np.round(o)             # many equal scores
                if kind == 4: o = np.round(o / tol) * tol / 2      # offsets on the limit
                C.append([(float(v), 1.0) for v in o])
            yield s, C, tol

    def test_the_same_answer_as_with_every_track(self):
        tried = [0, 0, 0]; may = cf._may_win; found = 0
        def count(s, O, hyps, *a): r = may(s, O, hyps, *a); tried[0] += len(r); tried[1] += len(hyps); return r
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')               # polyfit through equal places
            for s, C, tol in self.cases():
                with unittest.mock.patch.object(cf, '_may_win', count): a = cf.pick_track(s, C, tol)
                with unittest.mock.patch.object(cf, '_may_win', lambda s, O, hyps, *a: hyps): b = cf.pick_track(s, C, tol)
                self.assertTrue(np.array_equal(a, b), (s, C, tol, a, b)); found += int((b >= 0).sum() > 5)
        self.assertGreater(found, 60); self.assertLess(tried[0], 0.3 * tried[1])


    def test_a_track_through_two_places_close_together_is_always_tried(self):
        """The quick score is not good enough there, so pick_track itself decides."""
        s = np.r_[np.linspace(0, 400, 9), 499.9, 500.0]; O = [np.zeros(1) for _ in s]; close, wide = ((0, 0), (9, 0), (10, 0)), ((0, 0), (5, 0), (10, 0)); O[0] = np.array([0.0, 3.0])
        self.assertEqual(cf._may_win(s, O, [((1, 0),), ((0, 1),), close, wide], 2.0, 500.0), [((1, 0),), close, wide])
        O[9] = np.array([8.0]); self.assertIn(close, cf._may_win(s, O, [((1, 0),), close], 2.0, 500.0))

    def test_a_track_needs_a_tenth_of_the_line(self):
        """Places 12% apart make a track, places 8% apart do not: the same limit as in pick_track."""
        s = np.array([0.0, 40.0, 60.0, 500.0]); O = [np.zeros(1) for _ in s]
        self.assertEqual(cf._may_win(s, O, [((0, 0), (1, 0)), ((0, 0), (2, 0))], 2.0, 500.0), [((0, 0), (2, 0))])


class KeptFrames(unittest.TestCase):
    """A frame that the steady check kept gives the same crops as the film, and the film is not read again."""

    @classmethod
    def setUpClass(cls):
        said = subprocess.run([cf._ffbin('ffmpeg'), '-hide_banner', '-filters'], capture_output=True, text=True).stdout if shutil.which(cf._ffbin('ffmpeg')) else ''
        if 'zscale' not in said: raise unittest.SkipTest('no ffmpeg with zscale')
        cls.tmp = tempfile.mkdtemp(prefix='court-find-test-'); cls.addClassCleanup(shutil.rmtree, cls.tmp, True)

    def film(self, name, pix, *enc, rot=0):
        f = os.path.join(self.tmp, name + '.mov')
        subprocess.run([cf._ffbin('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=2048x1152:r=30:d=1.2,noise=alls=8:allf=t', '-pix_fmt', pix, *enc, '-threads', '2', f], check=True)
        if rot: subprocess.run([cf._ffbin('ffmpeg'), '-v', 'error', '-y', '-display_rotation', str(rot), '-i', f, '-c', 'copy', f + '.mov'], check=True); f += '.mov'
        return f

    def test_the_same_crops_and_no_read_of_the_film(self):
        import film_report as fr
        hlg = ('-c:v', 'libx265', '-x265-params', 'log-level=error:pools=2:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited', '-color_primaries', 'bt2020', '-color_trc', 'arib-std-b67', '-colorspace', 'bt2020nc', '-color_range', 'tv')
        films = [('hlg', self.film('hlg', 'yuv420p10le', *hlg)), ('sdr', self.film('sdr', 'yuv420p', '-c:v', 'libx264', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv')), ('turned', self.film('turned', 'yuv420p', '-c:v', 'libx264', rot=180)),
                 ('full', self.film('full', 'yuvj420p', '-c:v', 'libx264', '-color_range', 'pc'))]
        boxes = [(0, 0, 256, 128), (1002, 502, 256, 128), (1700, 900, 300, 200)]
        for name, f in films:
            k, w = (os.path.join(self.tmp, name + x) for x in ('-kept', '-work')); os.makedirs(k); os.makedirs(w)
            film = fr.Film(f); a, b = film.frame(0.7, 480), film.frame(0.7, 480, k); self.assertTrue((a == b).all(), name)
            self.assertEqual(os.listdir(k), [] if name == 'full' else ['0.700.mkv'], name)
            old, new = cf.Film4K(f, w), cf.Film4K(f, w, k); A, B = old.grab(0.7, boxes), new.grab(0.7, boxes)
            self.assertEqual((old.reads, new.reads), (1, int(name == 'full')), name)
            for x, y in zip(A, B): self.assertTrue((x == y).all(), name)
            C, D = old.grab(0.2, boxes), new.grab(0.2, boxes)          # a time that was not kept comes from the film
            self.assertEqual(new.reads, 1 + int(name == 'full')); self.assertTrue(all((x == y).all() for x, y in zip(C, D)) and not (A[1] == C[1]).all(), name)
            with open(cf.kept_frame(k, 0.7), 'w') as h: h.write('broken')
            r = new.reads; E = new.grab(0.7, boxes)
            self.assertEqual(new.reads, r + 1, name); self.assertTrue(all((x == y).all() for x, y in zip(A, E)), 'a kept frame that does not decode: the film')
            self.assertIsNone(new.grab(9.0, boxes))

    def test_only_a_whole_frame_is_kept(self):
        """An ffmpeg that fails, or gives too few bytes, leaves nothing in the folder."""
        import film_report as fr
        film = fr.Film(self.film('small', 'yuv420p', '-c:v', 'libx264')); k = os.path.join(self.tmp, 'small-kept'); os.makedirs(k); W, H = film.size_for(480)
        for code, size, there in ((1, W * H * 3, []), (0, W * H * 3 - 1, []), (0, W * H * 3, ['0.700.mkv'])):
            def run(cmd, **kw):
                with open(cmd[-1], 'w') as h: h.write('a part of a frame')
                return subprocess.CompletedProcess(cmd, code, bytes(size), b'')
            with unittest.mock.patch.object(fr.subprocess, 'run', run): got = film.frame(0.7, 480, k)
            self.assertEqual((os.listdir(k), got is None), (there, not there), (code, size))

    def test_a_full_range_film_keeps_nothing(self):
        """Also when only the name of the pixel format says it."""
        import film_report as fr
        s = dict(codec_type='video', width=3840, height=2160, r_frame_rate='30/1', avg_frame_rate='30/1')
        for more, full in (({}, False), ({'color_range': 'tv', 'pix_fmt': 'yuv420p'}, False), ({'color_range': 'pc', 'pix_fmt': 'yuv420p'}, True), ({'pix_fmt': 'yuvj420p'}, True)):
            with unittest.mock.patch.object(fr, 'probe', lambda p: {'streams': [dict(s, **more)], 'format': {'duration': '9'}}): self.assertEqual(fr.Film('film.mov').full, full, more)

    def test_the_folder_goes_to_the_drift_track(self):
        got = {}
        class Seen(Exception): pass
        def opened(path, work, kept=None): got['kept'] = kept; raise Seen()
        with unittest.mock.patch.object(cf, 'Film4K', opened), unittest.mock.patch.object(cf, 'find_court', lambda f: dict(status='ok', _whole=dict(camera=1))):
            with self.assertRaises(Seen): cf.find_court_exact('film.mov', [np.zeros((4, 4, 3), np.uint8)], None, kept='folder')
        self.assertEqual(got['kept'], 'folder')


def warm_sandy(im):
    """Warm floodlights on a neutral/sandy floor: painted white lines drop in blue (`B < floor`), so
    min(B, G, R) inverts painted lines (-35) while luminance (_gray) stays strongly positive (+98)
    and walls, corners, and net keep their exact contrast."""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)
    out = im.astype(np.float32).copy()
    is_paint = np.clip((g - 180.0) / 40.0, 0.0, 1.0)
    out[..., 0] = out[..., 0] - 150.0 * is_paint
    return np.clip(out, 0, 255).astype(np.uint8)


class WarmLightAndRefit(unittest.TestCase):
    """Warm floodlights (painted lines warmer than a sandy floor) and refits whose steadiest stretch has zero-mean wobble."""

    def test_warm_light_white_map_keeps_lines_and_refuses_saturated_stripes(self):
        """With the warm-lamp limit (PALE_S_WARM), painted white lines under warm floodlights (HSV S ~ 107) stay
        strong in white_map and solve(), while a strongly saturated stripe (S = 235) stays zero; the default limit
        stays at 110."""
        cam = cf.Camera(TRUE_CAM)
        bg = draw_court(cam, seed=2)
        # Warm lamp tint (B=0.58, G=0.88, R=1.0) gives painted lines HSV S ~ 107
        warm = np.clip(bg.astype(np.float32) * np.array([0.58, 0.88, 1.0], np.float32), 0, 255).astype(np.uint8)
        q = cam.project(cf._seg((2.0, cf.SVC_Y, 0.0), (8.0, cf.SVC_Y, 0.0), 40)).astype(int)
        w0, th0 = cf.white_map(warm, tophat=True)
        self.assertLess(float(w0[q[:, 1], q[:, 0]].mean() / max(th0[q[:, 1], q[:, 0]].mean(), 1e-6)), 0.15)
        with unittest.mock.patch.object(cf, 'PALE_S', [cf.PALE_S_WARM]):
            w, th = cf.white_map(warm, tophat=True)
            ratio = float(w[q[:, 1], q[:, 0]].mean() / max(th[q[:, 1], q[:, 0]].mean(), 1e-6))
            self.assertGreater(ratio, 0.75)
            sol = cf.solve(warm, True)
            self.assertTrue(sol['ok'], (sol.get('reason'), sol.get('detail')))
            self.assertLess(np.abs(cf.key_points(sol['camera'])[:6] - cf.key_points(cam)[:6]).max(), 6.0)
            # Strongly saturated stripe (S = 235) must remain suppressed to 0 even with PALE_S_WARM
            sat = np.full((120, 200, 3), (120, 120, 120), np.uint8)
            sat[58:63, :] = (20, 210, 250)
            self.assertEqual(float(cf.white_map(sat)[58:63, 40:160].max()), 0.0)

    def test_pale_orange_line_does_not_mislead_rough_court(self):
        """A pale orange stripe (HSV S between 107 and 235, here S = 115..125) 60 cm behind the near service line
        is rejected by the default white_map limit (110) so solve() keeps the true court; a wide limit everywhere
        (150 or 200) mistakes it for the service line."""
        cam = cf.Camera(TRUE_CAM)
        base = draw_court(cam, seed=2)
        quad = cam.project(np.array([(0.0, cf.SVC_Y + 0.575, 0.0), (10.0, cf.SVC_Y + 0.575, 0.0),
                                     (10.0, cf.SVC_Y + 0.625, 0.0), (0.0, cf.SVC_Y + 0.625, 0.0)])).astype(np.int32)
        for sat in (115, 125):
            lo = 245.0 * (1.0 - sat / 255.0)
            col = (int(round(lo)), int(round((lo + 245.0) / 2.0 + 15.0)), 245)
            im = base.copy()
            cv2.fillConvexPoly(im, quad, col, lineType=cv2.LINE_AA)
            with self.subTest(sat=sat):
                sol = cf.solve(im, True)
                self.assertTrue(sol['ok'], (sol.get('reason'), sol.get('detail')))
                self.assertLess(np.abs(cf.key_points(sol['camera'])[:6] - cf.key_points(cam)[:6]).max(), 8.0)

    def test_warm_light_stripe_measure_and_tracker(self):
        """Under warm floodlights on a sandy blue floor where min(B, G, R) is lower on the paint than on the floor,
        _measure_line uses luminance: exact_camera and Tracker succeed at 1920 and 4K, and still refuse a 2 cm slide."""
        for cam in (cf.Camera(TRUE_CAM), cf.Camera(CAM4K, (3840, 2160))):
            size = cam.size
            with self.subTest(size=size):
                day_im = with_texture(cam, draw_court(cam, seed=3, size=size, corners=True, noise=1.5, **LOOK))
                warm_im = warm_sandy(day_im)
                st_day = cf.TileStore([[day_im]], size)
                st_warm = cf.TileStore([[warm_im]], size)
                p = cam.p.copy(); p[0] *= 1.01; p[3] += 0.02; p[5] += math.radians(0.15)
                r = cf.exact_camera(st_warm, cf.Camera(p, size), 'bright', st_warm.small(1920), boot=15)
                self.assertTrue(r['ok'], r['why'])
                self.assertIn('near_service', r['groups'])
                self.assertGreaterEqual(int(r['keep']['near_service'].sum()), 20)
                self.assertLess(floor_error(cam, r['camera'], cf.feature_points(r['groups'], r['keep'])), 1.5 * size[0] / 1920.0)
                # Tracker built on daylight median accepts warm-lit still frame and refuses a 2 cm slide
                high = cf.drift_boxes(cam, st_day.small(1920))
                floor = cf.floor_boxes(cam)
                tr = cf.Tracker(cam, high, floor, st_day)
                d0 = np.zeros((len(high), 2))
                s = tr.sample(100.0, d0, [st_warm.crop(*b) for b in floor], [np.zeros(4)])
                self.assertIsNotNone(s)
                why, facts = tr.judge([s['e']] * 3)
                self.assertIsNone(why, facts)
                # Real 2 cm slide under the same warm floodlights is still refused
                for slide in ([0.02, 0.0, 0.0], [0.0, 0.02, 0.0]):
                    ps = cam.p.copy(); ps[1:4] += slide; moved = cf.Camera(ps, size)
                    warm_m = warm_sandy(with_texture(moved, draw_court(moved, seed=4, size=size, corners=True, noise=1.5, **LOOK)))
                    st_m = cf.TileStore([[warm_m]], size)
                    dm = np.array([cf.phase_shift(m, cv2.cvtColor(st_m.crop(*b), cv2.COLOR_BGR2GRAY))[:2] for m, b in zip(tr.med, high)])
                    sm = tr.sample(200.0, dm, [st_m.crop(*b) for b in floor], [np.zeros(4)])
                    self.assertIsNotNone(sm, (size, slide))
                    why_m, _ = tr.judge([sm['e']] * 3)
                    self.assertIsNotNone(why_m, (size, slide))

    def test_refit_retries_warm_lamps_and_checks_rough_witness(self):
        """refit() retries solve() with PALE_S_WARM when 110 finds no court (and restores PALE_S even if solve raises);
        it refuses a fit when solve() is not ok (even with a camera) or when its first start disagrees with the rough witness."""
        import types
        cam = cf.Camera(TRUE_CAM)
        day_im = with_texture(cam, draw_court(cam, seed=3, corners=True, noise=1.5, **LOOK))
        warm_im = np.clip(day_im.astype(np.float32) * np.array([0.58, 0.88, 1.0], np.float32), 0, 255).astype(np.uint8)
        st_day = cf.TileStore([[day_im]], cam.size)
        st_warm = cf.TileStore([[warm_im]], cam.size)
        high = cf.drift_boxes(cam, st_day.small(1920)); floor = cf.floor_boxes(cam)
        tr0 = cf.Tracker(cam, high, floor, st_day, 'bright', (0.0, 300.0))
        unc0 = dict(f_px=dict(sd=2.0))
        film = types.SimpleNamespace(size=cam.size)
        T = [30.0 * k for k in range(11)]
        shifts = np.zeros((len(T), len(high), 2))
        crops = [1] * len(T)

        # 1. Warm-lamp stretch fails solve at 110, succeeds on refit's 150 retry, and restores PALE_S to 110
        self.assertFalse(cf.solve(st_warm.small(1920), True)['ok'])
        with unittest.mock.patch.object(cf, 'median_tiles', lambda *a: st_warm):
            r, tr = cf.refit(film, tr0, unc0, [0.0, 300.0], T, crops, shifts, '', lambda m: None, 15, True)
        self.assertTrue(r['ok'], r['why'])
        self.assertIsNotNone(tr)
        self.assertLess(floor_error(cam, r['camera'], cf.feature_points(r['groups'], r['keep'])), 2.0)
        self.assertEqual(cf.PALE_S[0], 110)

        # 2. If the 150 retry raises, PALE_S is still restored to 110
        calls = [0]
        def raising_solve(im, follow=False):
            calls[0] += 1
            if calls[0] == 1: return dict(ok=False, reason='lines_not_found')
            raise RuntimeError('boom')
        with unittest.mock.patch.object(cf, 'median_tiles', lambda *a: st_day), \
             unittest.mock.patch.object(cf, 'solve', raising_solve):
            with self.assertRaises(RuntimeError):
                cf.refit(film, tr0, unc0, [0.0, 300.0], T, crops, shifts, '', lambda m: None, 5, False)
        self.assertEqual(cf.PALE_S[0], 110)

        # 3. Rough court not ok, even with a camera present, must be refused
        sol_ok = cf.solve(st_day.small(1920), False)
        self.assertTrue(sol_ok['ok'])
        sol_bad = dict(sol_ok, ok=False, reason='fit_poor')
        with unittest.mock.patch.object(cf, 'median_tiles', lambda *a: st_day), \
             unittest.mock.patch.object(cf, 'solve', lambda im, follow=False: sol_bad):
            r_bad, tr_bad = cf.refit(film, tr0, unc0, [0.0, 300.0], T, crops, shifts, '', lambda m: None, 15, False)
        self.assertFalse(r_bad['ok'])
        self.assertIsNone(tr_bad)

        # 4. First start lands on a court that disagrees with the stretch's rough witness, and the rough start itself
        #    cannot fit the picture: refit must refuse
        p_off = cam.p.copy(); p_off[2] += 0.65
        wrong_cam = cf.Camera(p_off, cam.size)
        wrong_samples = {k: np.asarray(v, float) + (0.0, 22.0) for k, v in sol_ok['samples'].items() if v is not None and len(v)}
        sol_other = dict(sol_ok, camera=wrong_cam, samples=wrong_samples)
        with unittest.mock.patch.object(cf, 'median_tiles', lambda *a: st_day), \
             unittest.mock.patch.object(cf, 'solve', lambda im, follow=False: sol_other):
            r_w, tr_w = cf.refit(film, tr0, unc0, [0.0, 300.0], T, crops, shifts, '', lambda m: None, 15, False)
        self.assertFalse(r_w['ok'], r_w.get('why'))
        self.assertIsNone(tr_w)

    def test_refit_accepts_oscillating_stretch_and_refuses_wrong_or_sliding(self):
        """After a slide, a stretch with small zero-mean pitch oscillation (> 2 * EX_STEADY_PX * sc peak to peak)
        is accepted by refit when the median fit and drift blocks pass; a wrong camera, a zoom, or a continuous slide is refused."""
        base = cf.Camera(TRUE_CAM)
        def shifted(dC, deg=(0.0, 0.0, 0.0), fmul=1.0):
            p = base.p.copy(); p[0] *= fmul; p[1:4] += dC; p[4:7] += np.radians(deg); return cf.Camera(p)

        # Case A: 2 cm slide at 900 s, then smooth zero-mean pitch oscillation (+/-0.65 px in 1920 -> p2p ~ 1.3 px > 1.0 px limit,
        # step-to-step < 0.4 px so drift blocks hold cleanly)
        a = base
        b_mid = shifted([0.02, 0.0, -0.01], (0.0, 0.0, 0.0))
        wave = lambda k: 0.043 * math.sin(2.0 * math.pi * k / 10.0)
        shots = [(0.0, a, True)] + [(900.0 + 30.0 * k, shifted([0.02, 0.0, -0.01], (0.0, wave(k), 0.0)), True) for k in range(20)]
        rep = DrawnFilm(shots, 1500.0, noise=1.5, **LOOK).court()
        self.assertEqual(rep['status'], 'ok', rep.get('detail'))
        doc = rep['court']
        self.assertEqual(len(doc.get('cameras') or []), 2, rep['exact']['refits'])
        self.assertTrue(any(r['ok'] for r in rep['exact']['refits']), rep['exact']['refits'])
        self.assertLess(floor_error(a, cf.camera_at(doc, 300.0, a.size)), 2.0)
        self.assertLess(floor_error(b_mid, cf.camera_at(doc, 1200.0, a.size)), 2.0)
        self.assertIsNone(cf.camera_at(doc, 900.0))

        # Case B1: zoom (+3% focal length) with the same oscillation at 1290 s is still refused by same_lens
        shots_z = [(0.0, a, True)] + [(1290.0 + 30.0 * k, shifted([0.0, 0.0, 0.0], (0.0, wave(k), 0.0), fmul=1.03), True) for k in range(7)]
        rep_z = DrawnFilm(shots_z, 1500.0, noise=1.5, **LOOK).court()
        self.assertEqual(rep_z['status'], 'ok', rep_z.get('detail'))
        self.assertNotIn('cameras', rep_z['court'])
        self.assertTrue(any('not the same lens' in str(r.get('why')) for r in rep_z['exact']['refits']), rep_z['exact']['refits'])

        # Case B2: continuous slide after 1260 s (4 mm sideways + 4 mm down every 30 s) must not be accepted as one camera
        shots_c = [(0.0, a, True)] + [(1260.0 + 30.0 * k, shifted([0.02 + 0.004 * k, 0.0, -0.01 - 0.004 * k]), True) for k in range(8)]
        rep_c = DrawnFilm(shots_c, 1500.0, noise=1.5, **LOOK).court()
        self.assertEqual(rep_c['status'], 'ok', rep_c.get('detail'))
        doc_c = rep_c['court']
        covered_after = sum(1 for t in np.arange(1290.0, 1480.0, 30.0) if cf.camera_at(doc_c, float(t)) is not None)
        self.assertEqual(covered_after, 0, doc_c.get('pieces'))

    def test_steady_note_scales_limit_to_picture_width(self):
        """On a 1920 px film, the note about steadiest stretch movement states the scaled limit (0.5 px), not 1.0."""
        a = cf.Camera(TRUE_CAM)
        p = a.p.copy(); p[5] += math.radians(0.05)       # ~ 0.75 px in 1920 (between 0.5 and 1.0)
        b = cf.Camera(p)
        shots = [(30.0 * k, (a, b)[k % 2], True) for k in range(20)]
        rep = DrawnFilm(shots, 600.0).court()
        self.assertEqual(rep['status'], 'ok', rep.get('detail'))
        notes = rep['exact'].get('notes') or []
        self.assertTrue(any('more than 0.5' in n for n in notes), notes)
        self.assertFalse(any('more than 1.0' in n for n in notes), notes)


if __name__ == '__main__':
    unittest.main()
