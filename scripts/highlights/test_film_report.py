"""Tests of the film report (film_report.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_film_report.py      (numpy, scipy, opencv; ffmpeg for the
     last test; about a minute). Everything is written to a temporary folder.

Synthetic pictures only: a padel court drawn here through a known camera (grey-blue floor, white lines, the net with
its mesh, white band and bottom cord, dark posts). The report must
- find the real lines in the picture and pass the true calibration;
- STOP a wrong calibration, also the kind that still fits the band and the service line (the 14 Dec film: a 1x
  focal length on an ultra-wide picture, so the foot of the net is far off);
- call a line that is not in the picture "not measured", never a pass;
- find the lines without the camera: a grossly wrong camera finds the same lines (and is STOP);
- never pass on missing evidence: two lines only is not OK, no line is STOP;
- see a camera that jumped or fell, and STOP only the time after it; see a 10 px jump at half time;
- keep the whole match when someone stands in front of the lens for a minute;
- say which parts of the court a camera cannot show;
- give exit 2 (STOP) on a file it cannot read, never a crash or exit 1.
"""
import json, math, os, shutil, subprocess, sys, tempfile, types, unittest, warnings
from unittest import mock
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import court_find as cf
import film_report as fr

TRUE_CAM = [880.0, 4.9, -0.2, 2.35, math.radians(0.8), math.radians(19.8), math.radians(0.2), 0.0]
# higher and further back: sees the whole court, so every check of a true film can be OK
FULL_CAM = [700.0, 4.9, -3.0, 3.0, math.radians(0.5), math.radians(24.0), math.radians(0.2), 0.0]


def tilted(p, d_pitch_deg):
    p = list(p); p[5] += math.radians(d_pitch_deg); return cf.Camera(p)


def line_at(f, s):
    """A found line (from check_calibration) at s: y at x for a flat line, x at y for a steep one."""
    return float(np.polyval(f['coef'], s))


def draw_court(cam, size=(1920, 1080), lines=True, centre=True, net=True, seed=0):
    """A made-up picture of a padel court seen by cam (k1 = 0)."""
    W, H = size; rng = np.random.default_rng(seed)
    u, v = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    d = np.stack([(u - W / 2) / cam.f, (v - H / 2) / cam.f, np.ones_like(u)], -1) @ cam.R
    C = cam.C
    with np.errstate(divide='ignore', invalid='ignore'):
        s = np.where(d[..., 2] < 0, -C[2] / d[..., 2], np.inf)
    X, Y = C[0] + s * d[..., 0], C[1] + s * d[..., 1]
    img = np.zeros((H, W, 3)); img[:] = (190, 185, 180)                  # the hall
    floor = np.isfinite(s); court = floor & (X >= 0) & (X <= 10) & (Y >= 0) & (Y <= 20)
    img[floor] = (70, 75, 70); img[court] = (165, 110, 60)               # outside the court, the court (blue)
    if lines:
        paint = court & ((np.abs(Y - cf.SVC_Y) < 0.025) | (np.abs(Y - cf.FAR_SVC_Y) < 0.025))
        if centre: paint |= court & (np.abs(X - 5) < 0.025) & (Y > cf.SVC_Y) & (Y < cf.FAR_SVC_Y)
        img[paint] = (235, 235, 235)
    if net:
        with np.errstate(divide='ignore', invalid='ignore'):
            sn = (cf.NET_Y - C[1]) / d[..., 1]
        Xn, Zn = C[0] + sn * d[..., 0], C[2] + sn * d[..., 2]
        top = cf.NET_POST_Z - (cf.NET_POST_Z - cf.NET_MID_Z) * (1 - ((Xn - 5) / 5) ** 2)
        front = (sn > 0) & (sn < s)
        netm = front & (Xn >= 0) & (Xn <= 10) & (Zn >= 0) & (Zn <= top)
        mesh = netm & (((Xn * 100) % 4.5 < 0.7) | ((Zn * 100) % 4.5 < 0.7))
        img[netm] *= 0.75; img[mesh] *= 0.35                             # the mesh: darker, and a fine grid
        img[netm & (Zn > top - 0.06)] = (240, 240, 240)                  # the white band
        img[netm & (Zn < 0.025)] = (30, 30, 30)                          # the bottom cord on the floor
        post = front & (((Xn > -0.12) & (Xn < 0)) | ((Xn > 10) & (Xn < 10.12))) & (Zn >= 0) & (Zn < 1.0)
        img[post] = (25, 25, 25)
    img += rng.normal(0, 2.0, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def wrong_but_fits_the_band(cam, f_scale=2.0):
    """A camera with another focal length that still puts the service line, the centre line and the net's band where
    they are (court_find's own fit on those three, with f held): what went wrong on the 14 Dec film."""
    obs = {'service': cam.project(cf._seg((0, cf.SVC_Y, 0), (10, cf.SVC_Y, 0), 40)),
           'centre': cam.project(cf._seg((5, cf.SVC_Y, 0), (5, cf.NET_Y, 0), 30)),
           'tape': cam.project(cf.tape_points(41, cam.sag))}
    p = cam.p.copy(); p[0] *= f_scale; p[2] -= 3.0
    free = np.ones(8, bool); free[0] = False; free[7] = False
    return cf.fit_camera(obs, cf.Camera(p), free=free)


class Calibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='film-report-test-')
        cls.cam = cf.Camera(TRUE_CAM)
        cls.bg = draw_court(cls.cam)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def lines(self, c):
        return c['measured']['lines']

    def test_true_calibration_passes(self):
        c, found = fr.check_calibration(self.bg, self.cam, self.tmp)
        L = self.lines(c)
        self.assertEqual(c['verdict'], fr.OK, c['notes'])
        for k, lim in (('net_foot', 2.0), ('net_top', 3.0), ('service_near', 1.5), ('centre', 1.5)):
            self.assertTrue(L[k]['measured'], (k, L[k]))
            self.assertLess(L[k]['error_px'], lim, k)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'overlay.jpg')))

    def test_found_lines_are_where_the_court_is(self):
        """The found foot of the net and the found band lie on the true camera's lines, not just near the model."""
        _, found = fr.check_calibration(self.bg, self.cam, self.tmp)
        for k, P in (('net_foot', [(x, cf.NET_Y, 0) for x in np.linspace(2, 8, 30)]), ('net_top', cf.tape_points(41, self.cam.sag))):
            d = np.abs(cf.poly_dist(self.cam.project(np.array(P, float)), found[k]['P']))
            self.assertLess(float(np.median(d)), 2.0, k)

    def test_tilted_calibration_stops(self):
        p = np.array(TRUE_CAM); p[5] += math.radians(1.2)
        c, _ = fr.check_calibration(self.bg, cf.Camera(p), self.tmp)
        self.assertEqual(c['verdict'], fr.STOP)
        self.assertGreater(self.lines(c)['service_near']['error_px'], fr.STOP_KEY_PX)

    def test_wrong_focal_length_that_fits_band_and_service_line_stops(self):
        wrong = wrong_but_fits_the_band(self.cam)
        c, _ = fr.check_calibration(self.bg, wrong, self.tmp)
        L = self.lines(c)
        self.assertLess(L['service_near']['error_px'], 3.0)          # the lines the wrong fit used still agree ...
        self.assertLess(L['net_top']['error_px'], 4.0)
        self.assertGreater(L['net_foot']['error_px'], fr.STOP_KEY_PX)  # ... the foot of the net does not
        self.assertEqual(c['verdict'], fr.STOP)
        self.assertIn('real line higher than model', L['net_foot']['direction'])

    def test_missing_centre_line_is_not_measured(self):
        bg = draw_court(self.cam, centre=False)
        c, _ = fr.check_calibration(bg, self.cam, self.tmp)
        self.assertFalse(self.lines(c)['centre']['measured'])
        self.assertIn('why', self.lines(c)['centre'])

    def test_picture_without_lines_or_net_stops(self):
        """No painted line and no net: the lines are 'not measured' and the verdict is STOP. (In this drawing a strip
        of dark floor beyond the court under a bright hall can pass for a net: then it is far off, also STOP.)"""
        bg = draw_court(self.cam, lines=False, net=False)
        c, _ = fr.check_calibration(bg, self.cam, self.tmp)
        L = self.lines(c)
        self.assertFalse(L['service_near']['measured']); self.assertFalse(L['centre']['measured'])
        self.assertEqual(c['verdict'], fr.STOP)

    def test_no_line_measured_stops(self):
        """A picture of an empty floor: nothing is measured, so nothing is verified: STOP (blocker 2)."""
        bg = np.clip(np.full((1080, 1920, 3), (165, 110, 60), float) + np.random.default_rng(3).normal(0, 2, (1080, 1920, 3)), 0, 255).astype(np.uint8)
        c, _ = fr.check_calibration(bg, self.cam, self.tmp)
        self.assertFalse(any(r.get('measured') for k, r in self.lines(c).items() if k in fr.PRIMARY))
        self.assertEqual(c['verdict'], fr.STOP)
        self.assertTrue(any('cannot be verified' in n for n in c['notes']), c['notes'])

    def test_camera_looking_far_too_low_stops(self):
        """Pitch 40 degrees too far down: the model's lines leave the picture; the real lines are still found, and
        the calibration is STOP, not WARN (blocker 2)."""
        c, _ = fr.check_calibration(self.bg, tilted(TRUE_CAM, 40), self.tmp)
        self.assertEqual(c['verdict'], fr.STOP)

    def test_two_net_lines_only_are_not_ok(self):
        """Only the net in the picture (no painted lines): the foot and the band agree with the camera, but the near
        service line and the centre line are not measured, so the verdict is not OK (blocker 1)."""
        bg = draw_court(self.cam, lines=False)
        c, _ = fr.check_calibration(bg, self.cam, self.tmp)
        L = self.lines(c)
        self.assertTrue(L['net_foot']['measured']); self.assertFalse(L['service_near']['measured']); self.assertFalse(L['centre']['measured'])
        self.assertEqual(c['verdict'], fr.WARN)

    def test_short_lens_beside_the_court_is_not_ok(self):
        """The reviewer's case: f 500 px (true 880) and the camera 2 m to the side. The search no longer hides the
        service line and the centre line, so they are measured, far off, and the verdict is STOP (blocker 1)."""
        p = list(TRUE_CAM); p[0] = 500.0; p[1] = 7.0
        c, _ = fr.check_calibration(self.bg, cf.Camera(p), self.tmp)
        L = self.lines(c)
        self.assertTrue(L['service_near']['measured']); self.assertTrue(L['centre']['measured'])
        self.assertEqual(c['verdict'], fr.STOP)

    def test_lines_are_found_without_the_camera(self):
        """The same picture through the true camera and through a grossly wrong one (another focal length, 1.5 m to
        the side, 4 degrees more pitch, 3 degrees of yaw): the found lines are the same within 2 px, and the wrong
        camera is STOP (point 6)."""
        p = list(TRUE_CAM); p[0] *= 1.5; p[1] += 1.5; p[5] += math.radians(4); p[4] += math.radians(3)
        _, f_true = fr.check_calibration(self.bg, self.cam, self.tmp)
        c_wrong, f_wrong = fr.check_calibration(self.bg, cf.Camera(p), self.tmp)
        self.assertEqual(c_wrong['verdict'], fr.STOP)
        for k in ('net_foot', 'net_top', 'service_near', 'centre'):
            self.assertIn(k, f_true, k); self.assertIn(k, f_wrong, k)
            P = f_true[k]['P']; s = P[:, 0] if f_true[k]['along'] == 'x' else P[:, 1]
            for v in np.linspace(s.min(), s.max(), 5):
                self.assertLess(abs(line_at(f_true[k], v) - line_at(f_wrong[k], v)), 2.0, k)

    def test_missing_net_foot_is_not_ok(self):
        """Only the service and centre lines in the picture: they agree, but the foot of the net is not measured, so
        the calibration is not verified (WARN, not OK)."""
        bg = draw_court(self.cam, net=False)
        bg[:int(self.cam.project([(5, cf.NET_Y)])[0][1]) + 3] = (165, 110, 60)     # nothing above the foot of the net
        c, _ = fr.check_calibration(bg, self.cam, self.tmp)
        L = self.lines(c)
        self.assertTrue(L['service_near']['measured']); self.assertFalse(L['net_foot']['measured'])
        self.assertEqual(c['verdict'], fr.WARN)

    def test_camera_from_pixel_fields(self):
        """A court.json with only the pixel fields (no camera, no H) gives back the camera's court."""
        doc = {k: v for k, v in cf.court_fields(self.cam).items() if k not in ('camera', 'H')}
        cam, how = fr.camera_from_court(doc)
        self.assertIn('pixel fields', how)
        P = np.array([(0, 10), (10, 10), (0, 20), (10, 20)], float)
        self.assertLess(np.abs(cam.project(P) - self.cam.project(P)).max(), 3.0)
        # the fields hold nothing of the near half: there such a camera can be a few px off (as on the 4 Dec film)
        near = np.array([(5, 3.05), (2, 3.05), (8, 3.05)], float)
        self.assertLess(np.abs(cam.project(near) - self.cam.project(near)).max(), 12.0)

    def test_camera_from_camera_field(self):
        doc = cf.court_fields(self.cam)
        cam, how = fr.camera_from_court(doc)
        self.assertEqual(how, 'court.json camera')
        self.assertLess(np.abs(cf.key_points(cam) - cf.key_points(self.cam)).max(), 1.0)


class Verdict(unittest.TestCase):
    """The rules of the calibration verdict on made-up line results."""

    def res(self, **err):
        out = {k: dict(line=k, measured=False, why='not found') for k in fr.PRIMARY}
        for k, e in err.items(): out[k] = dict(line=k, measured=True, error_px=e)
        return out

    def test_all_three_needed_lines_ok(self):
        v, notes, _, _ = fr.calibration_verdict(self.res(net_foot=1.0, service_near=1.0, centre=1.0))
        self.assertEqual(v, fr.OK, notes)

    def test_a_missing_needed_line_caps_at_warn(self):
        for miss in fr.REQUIRED:
            e = {k: 1.0 for k in fr.REQUIRED if k != miss}; e['net_top'] = 1.0
            self.assertEqual(fr.calibration_verdict(self.res(**e))[0], fr.WARN, miss)

    def test_one_line_or_none_stops(self):
        self.assertEqual(fr.calibration_verdict(self.res())[0], fr.STOP)
        self.assertEqual(fr.calibration_verdict(self.res(net_foot=1.0))[0], fr.STOP)
        self.assertEqual(fr.calibration_verdict(self.res(net_top=1.0, centre=1.0))[0], fr.STOP)    # neither foot nor service line

    def test_extra_lines_cannot_lift_stop_to_warn(self):
        """The core lines alone give a mean of 6.5 px (STOP); four extra lines near the model at 0.5 px bring the mean
        of all lines to 3.5 px, but the verdict stays STOP (second review, blocker)."""
        core = dict(net_foot=8.5, net_top=8.5, service_near=4.5, centre=4.5)
        self.assertEqual(fr.calibration_verdict(self.res(**core))[0], fr.STOP)
        v, notes, mean, mean_core = fr.calibration_verdict(self.res(**core, service_far=0.5, side_left=0.5, side_right=0.5, back_far=0.5))
        self.assertEqual((mean, mean_core), (3.5, 6.5))
        self.assertEqual(v, fr.STOP, notes)

    def test_extra_lines_cannot_lift_warn_to_ok(self):
        """Core mean 3.2 px (WARN); two side lines at 0.5 px make the mean of all lines 2.3 px: still WARN."""
        core = dict(net_foot=4.5, net_top=4.5, service_near=2.0, centre=2.0)
        self.assertEqual(fr.calibration_verdict(self.res(**core))[0], fr.WARN)
        v, notes, mean, _ = fr.calibration_verdict(self.res(**core, side_left=0.5, side_right=0.5))
        self.assertEqual(mean, 2.3)
        self.assertEqual(v, fr.WARN, notes)

    def test_extra_line_is_no_evidence(self):
        """The near service line alone is STOP; a far service line found near the model does not make it WARN."""
        self.assertEqual(fr.calibration_verdict(self.res(service_near=1.0))[0], fr.STOP)
        self.assertEqual(fr.calibration_verdict(self.res(service_near=1.0, service_far=1.0))[0], fr.STOP)

    def test_extra_line_far_off_still_lowers_the_verdict(self):
        core = dict(net_foot=1.0, net_top=1.0, service_near=1.0, centre=1.0)
        self.assertEqual(fr.calibration_verdict(self.res(**core))[0], fr.OK)
        self.assertEqual(fr.calibration_verdict(self.res(**core, service_far=20.0))[0], fr.STOP)     # its own limit
        self.assertEqual(fr.calibration_verdict(self.res(**core, side_left=40.0))[0], fr.STOP)       # the mean of all lines: 8.8 px

    def test_every_court_line_has_a_stop_limit(self):
        """A centre line 21 px off with the others right: STOP, although the mean is under 6 px (point 7)."""
        for k in ('centre', 'net_top', 'service_far', 'net_foot', 'service_near'):
            e = dict(net_foot=0.5, service_near=0.5, centre=0.5, net_top=0.5, service_far=0.5); e[k] = 21.0
            self.assertEqual(fr.calibration_verdict(self.res(**e))[0], fr.STOP, k)


class ExactVerdict(unittest.TestCase):
    """The exact camera's own numbers in the verdict: a court that claims more than its spread is STOP, a failed
    exact camera is said (WARN), and an old court.json without them is not touched."""

    def court(self, sd_z=0.003, sd_f=0.4, sd_pitch=0.01, rms=0.7, drift=True):
        return dict(camera_4k=dict(f=1663.8), exact=dict(rms_px=rms, groups=37),
                    uncertainty=dict(f_px=dict(val=1663.8, sd=sd_f), Z_m=dict(val=1.75, sd=sd_z), pitch_deg=dict(val=-0.4, sd=sd_pitch)),
                    drift=[dict(t0=0.0, t1=300.0, t=150.0, ypr_delta=[0, 0, 0], n=10)] if drift else [], usable_s=[0.0, 300.0])

    def test_good_exact_camera_is_ok(self):
        v, notes, s = fr.exact_verdict(doc=self.court()); self.assertEqual(v, fr.OK, notes); self.assertEqual(s['drift_blocks'], 1)

    def test_old_court_json_is_not_judged_here(self):
        v, notes, s = fr.exact_verdict(doc=dict(NET_FOOT_Y=600.0)); self.assertEqual(v, fr.OK); self.assertIsNone(s)

    def test_spread_over_the_limit_stops(self):
        for kw in (dict(sd_z=0.05), dict(sd_f=20.0), dict(sd_pitch=0.2)):
            v, notes, _ = fr.exact_verdict(doc=self.court(**kw)); self.assertEqual(v, fr.STOP, (kw, notes))

    def test_held_in_error_over_the_limit_stops(self):
        v, notes, _ = fr.exact_verdict(doc=self.court(rms=2.4)); self.assertEqual(v, fr.STOP); self.assertTrue(any('held-in' in n for n in notes))

    def test_no_drift_warns(self):
        v, notes, _ = fr.exact_verdict(doc=self.court(drift=False)); self.assertEqual(v, fr.WARN)

    def test_a_split_check_that_did_not_run_is_said(self):
        doc = self.court(); doc['exact']['split_check'] = 'not possible: the near half has 2 of the 3 lines it needs'
        v, notes, s = fr.exact_verdict(doc=doc); self.assertEqual(v, fr.OK); self.assertTrue(any('split check not possible' in n for n in notes), notes)
        doc['exact']['split_check'] = dict(px=3.0, sigmas=1.1); self.assertFalse(any('split' in n for n in fr.exact_verdict(doc=doc)[1]))

    def test_the_fallback_court_is_marked_coarse(self):
        """Review 1, blocker 1: the exact camera is not sure and the coarse court is written: court.json says coarse, has
        no high confidence and keeps the reason; the check says WARN with the finder's report and with the file alone."""
        coarse = dict(cf.court_fields(cf.Camera(TRUE_CAM)), confidence=0.71)
        rep = dict(status='not_sure', reason='exact_failed', coarse_court=coarse, exact=dict(status='failed', why=['net_top: off as a whole']))
        with tempfile.TemporaryDirectory() as out:
            real = cf.find_court_exact; cf.find_court_exact = lambda *a, **k: dict(rep)
            try: fr.run_court_finder([], out, 'film.mov')
            finally: cf.find_court_exact = real
            with open(os.path.join(out, 'court.json')) as fh: doc = json.load(fh)
        self.assertEqual(doc['accuracy'], 'coarse'); self.assertLessEqual(doc['confidence'], 0.3); self.assertGreaterEqual(doc['accuracy_px'], 20)
        with self.assertRaises(cf.CoarseCourt) as e: cf.load_camera(doc, need_exact=True)
        self.assertIn('net_top', str(e.exception)); self.assertEqual(fr.exact_verdict(doc=doc)[0], fr.WARN)

    def test_line_spread_over_the_limit_stops(self):
        c = self.court(); c['uncertainty']['lines_px'] = dict(sd_max=1.4); c['uncertainty']['floor_px'] = dict(sd_max=20.0)
        self.assertEqual(fr.exact_verdict(doc=c)[0], fr.OK)
        c['camera_4k']['size'] = [1920, 1080]                     # the same px in a picture of half the size are twice as much
        v, notes, _ = fr.exact_verdict(doc=c); self.assertEqual(v, fr.STOP, notes)

    def test_the_bound_and_the_measured_agreement_are_two_numbers(self):
        """The report says how far off a line can be (px and cm: for a line call) apart from how well the tracked points agree (not for one)."""
        P = [dict(t0=0.0, t1=150.0, rms_px=0.3, near_px=0.2, err_px=6.5, err_cm=1.2, err_at=[5.0, 10.5], err_share=0.6, err_lines=dict(near_service=1.2, far_service=14.0)),
             dict(t0=151.0, t1=300.0, rms_px=0.2, near_px=0.9, err_px=7.5, err_cm=1.1, err_at=[5.0, 10.5], err_share=0.7, err_lines=dict(near_service=1.3, far_service=13.0))]
        c = dict(self.court(), accuracy='exact', accuracy_px=7.5, accuracy_cm=1.2, accuracy_at=[5.0, 10.5], pieces=P); v, notes, s = fr.exact_verdict(doc=c); self.assertEqual(v, fr.OK, notes)
        b, m = s['bound'], s['measured']; self.assertEqual((b['err_px'], b['err_cm'], b['at'], b['lines_cm']), (7.5, 1.2, [5.0, 10.5], dict(near_service=1.3, far_service=14.0))); self.assertEqual((m['rms_px'], m['near_px']), (0.3, 0.9))
        a = [n for n in notes if 'the bound' in n]; o = [n for n in notes if 'measured agreement' in n]; self.assertEqual((len(a), len(o)), (1, 1), notes)
        self.assertIn('7.5 px', a[0]); self.assertIn('far service 14.0 cm', a[0]); self.assertIn('not for a line call', o[0]); self.assertNotIn('0.30', a[0]); self.assertNotIn('7.5', o[0])
        P[1]['err_share'] = 1.2; v, notes, _ = fr.exact_verdict(doc=c); self.assertEqual(v, fr.STOP, notes)      # it claims more than exact allows
        v, notes, s = fr.exact_verdict(doc=dict(self.court(), accuracy='exact', accuracy_px=1.3)); self.assertEqual(v, fr.OK); self.assertIn('does not say it in cm', ' '.join(notes)); self.assertIsNone(s['bound']['err_cm'])

    def test_failed_exact_camera_is_said(self):
        finder = dict(status='not_sure', reason='exact_failed', exact=dict(status='failed', why=['features not found: a far corner']))
        v, notes, s = fr.exact_verdict(finder)
        self.assertEqual(v, fr.WARN); self.assertTrue(any('far corner' in n for n in notes), notes); self.assertEqual(s['status'], 'failed')


class Coverage(unittest.TestCase):
    def test_ultra_wide_sees_the_court(self):
        tmp = tempfile.mkdtemp(prefix='film-report-test-')
        try:
            c = fr.check_coverage(cf.Camera(TRUE_CAM), tmp)
            s = c['measured']['shares']
            self.assertGreater(s['far_full'], 0.95)
            h = c['measured']['player_height_px']
            self.assertLess(h['far_back_glass_Y19.5'], h['net_far_side_Y10.5'])
            self.assertTrue(os.path.exists(os.path.join(tmp, 'coverage.png')))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_narrow_lens_has_named_blind_corners(self):
        """A 1x lens from behind the glass cannot show the near corners: the report names them."""
        p = list(TRUE_CAM); p[0] = 1980.0; p[2] = -3.5; p[5] = math.radians(8)
        tmp = tempfile.mkdtemp(prefix='film-report-test-')
        try:
            c = fr.check_coverage(cf.Camera(p), tmp)
            self.assertEqual(c['verdict'], fr.WARN)
            z = ' '.join(c['measured']['blind_zones'])
            self.assertIn('near-left back', z); self.assertIn('near-right back', z); self.assertIn('server', z)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class FakeFilm:
    """A film of drawn pictures: until `change` seconds the court, then the court moved by `shift` px (of a 1920
    picture), or another picture when fallen=True."""

    def __init__(self, dur=3000.0, change=None, shift=(0, 0), fallen=False, blocked=None, drift=0.0):
        self.dur = dur; self.change = change; self.shift = shift; self.fallen = fallen
        self.kept = []; self.blocked = blocked; self.drift = drift          # blocked: (t0, t1) of something in front of the lens; drift: px a second
        big = draw_court(cf.Camera(TRUE_CAM))
        self.base = big
        M = np.float32([[1, 0, shift[0]], [0, 1, shift[1]]])
        self.moved = cv2.warpAffine(big, M, (1920, 1080), borderMode=cv2.BORDER_REPLICATE)
        rng = np.random.default_rng(5)
        self.other = cv2.GaussianBlur(rng.integers(0, 255, (1080, 1920, 3)).astype(np.uint8), (0, 0), 6)

    def frame(self, t, width=1920, keep=None):
        if keep: self.kept.append((t, keep))
        img = self.base if self.change is None or t < self.change else (self.other if self.fallen else self.moved)
        if self.blocked and self.blocked[0] <= t < self.blocked[1]: img = self.other
        if self.drift:
            M = np.float32([[1, 0, self.drift * t], [0, 1, 0]])
            img = cv2.warpAffine(img, M, (1920, 1080), borderMode=cv2.BORDER_REPLICATE)
        h = int(round(width * 1080 / 1920 / 2)) * 2
        noise = np.random.default_rng(int(t)).normal(0, 2, (h, width, 3))
        return np.clip(cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA) + noise, 0, 255).astype(np.uint8)


class Steady(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='film-report-test-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_still_camera(self):
        c, rng = fr.check_steady(FakeFilm(), self.tmp)
        self.assertEqual(c['verdict'], fr.OK)
        self.assertEqual(rng, (0.0, 3000.0))

    def test_fallen_phone_stops_only_the_time_after(self):
        c, rng = fr.check_steady(FakeFilm(change=2400.0, fallen=True), self.tmp)
        self.assertEqual(c['verdict'], fr.WARN)
        self.assertAlmostEqual(rng[1], 2400.0, delta=31.0)
        self.assertEqual(rng[0], 0.0)
        r = c['measured']['ranges']
        self.assertEqual(r[0]['verdict'], fr.OK); self.assertEqual(r[-1]['verdict'], fr.STOP)
        self.assertTrue(any('changed' in e['kind'] for e in c['measured']['events']))

    def test_camera_that_jumped(self):
        c, rng = fr.check_steady(FakeFilm(change=1000.0, shift=(14, 9)), self.tmp)
        self.assertNotEqual(c['verdict'], fr.OK)
        # the longer part is after the jump: that is the usable range
        self.assertAlmostEqual(rng[0], 1000.0, delta=31.0); self.assertEqual(rng[1], 3000.0)
        self.assertEqual(c['measured']['ranges'][0]['verdict'], fr.STOP)

    def test_small_shift_is_still_steady(self):
        c, _ = fr.check_steady(FakeFilm(change=1500.0, shift=(2, 1)), self.tmp)
        self.assertEqual(c['verdict'], fr.OK)

    def test_one_odd_sample_does_not_break_the_run(self):
        runs, home = fr.steady_segments(list(range(10)), [0, 0, 0, 30, 0, 0, 0, 0, 0, 0], [0.9] * 10)
        self.assertEqual(runs, [(0, 9)])

    def test_gaps_of_three_samples_merge_four_do_not(self):
        sh = [0, 0, 30, 30, 30, 0, 0, 30, 30, 30, 30, 0, 0]
        runs, _ = fr.steady_segments(list(range(len(sh))), sh, [0.9] * len(sh))
        self.assertEqual(runs, [(0, 6), (11, 12)])

    def test_jump_at_half_time_is_seen(self):
        """The camera 10, 11 or 15 px off for the second half of the film: not OK, and half the film is STOP. (With
        the median of all samples as the reference each half matched its own ghost: blocker 4.)"""
        for d in (10, 11, 15):
            c, rng = fr.check_steady(FakeFilm(change=1500.0, shift=(d, 0)), self.tmp)
            self.assertNotEqual(c['verdict'], fr.OK, d)
            self.assertTrue(any(r['verdict'] == fr.STOP for r in c['measured']['ranges']), d)
            self.assertAlmostEqual(rng[1] - rng[0], 1500.0, delta=31.0)

    def test_slow_drift_is_seen(self):
        """A picture that slides 9 px over the film: no sample is far from the reference, but peak to peak it moves
        more than the limit inside the run, so the steady check is WARN."""
        c, rng = fr.check_steady(FakeFilm(drift=0.003), self.tmp)
        self.assertEqual(rng, (0.0, 3000.0))
        self.assertEqual(c['verdict'], fr.WARN)
        self.assertGreater(c['measured']['peak_to_peak'][0]['peak_to_peak_px'], fr.MOVE_PX)

    def test_a_minute_in_front_of_the_lens_keeps_the_match(self):
        """Someone stands in front of the lens for 60 s at minute 45: the whole film stays usable (point 12)."""
        c, rng = fr.check_steady(FakeFilm(blocked=(2700.0, 2760.0)), self.tmp)
        self.assertEqual(rng, (0.0, 3000.0))
        self.assertEqual(c['verdict'], fr.OK)

    def test_every_run_at_the_match_place_is_reported(self):
        """Blocked for 5 minutes: the time before and after are both usable, and both are in the ranges."""
        c, rng = fr.check_steady(FakeFilm(blocked=(1200.0, 1500.0)), self.tmp)
        ok = [r['range'] for r in c['measured']['ranges'] if r['verdict'] == fr.OK]
        self.assertEqual(len(ok), 2, c['measured']['ranges'])
        self.assertEqual(c['verdict'], fr.WARN)
        self.assertGreater(c['measured']['usable_share'], 0.85)

    def test_short_film_gets_enough_samples(self):
        """A 40 s film with the default 30 s between samples: still five samples or more (point 10)."""
        c, rng = fr.check_steady(FakeFilm(dur=40.0), self.tmp)
        self.assertEqual(c['verdict'], fr.OK, c['notes'])
        self.assertGreaterEqual(c['measured']['samples'], 5)


class ExactFrames(unittest.TestCase):
    """The reel job (modal/fastreel.py `court_exact`) gives the exact court tool the same frames as this report."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='film-report-test-'); self.addCleanup(shutil.rmtree, self.tmp, True)

    def film(self, w=3840, h=2160, **k):
        f = FakeFilm(**k); f.w, f.h, f.trc, f.path = w, h, None, 'film.mov'; return f

    def test_the_report_and_the_job_give_the_same_frames(self):
        class Stop(Exception): pass
        got = {}
        def finder(frames, out, film=None, kept=None, small=False): got['report'] = (list(frames), film); raise Stop()
        film = self.film(change=2400.0, fallen=True); a = types.SimpleNamespace(film='film.mov', out=self.tmp, every=fr.STEADY_EVERY, court=None, no_exact=False)
        with mock.patch.multiple(fr, Film=lambda p: film, run_court_finder=finder, check_container=lambda f: dict(verdict=fr.OK, measured={}, notes=[])):
            with self.assertRaises(Stop): fr.run(a)
            frames, why = fr.exact_frames('film.mov', self.tmp)
        self.assertIsNone(why); self.assertEqual(got['report'][1], 'film.mov')
        self.assertEqual([len(frames), len(got['report'][0])], [fr.N_BG] * 2)
        for x, y in zip(frames, got['report'][0]): self.assertTrue((x == y).all())
        self.assertTrue(all(abs(int(f[:200].mean()) - int(film.base[:200].mean())) < 3 for f in frames), 'a frame after the fall')

    def test_why_there_are_no_frames(self):
        def fatal(p): raise fr.Fatal('no video stream')
        for film, word in ((lambda p: self.film(w=2160, h=3840), 'landscape'), (fatal, 'no video stream')):
            with mock.patch.object(fr, 'Film', film): frames, why = fr.exact_frames('film.mov', self.tmp)
            self.assertEqual(frames, []); self.assertIn(word, why)
        with mock.patch.object(fr, 'Film', lambda p: self.film()), mock.patch.object(fr, 'check_steady', lambda *a: (dict(notes=['no steady stretch']), None)):
            self.assertEqual(fr.exact_frames('film.mov', self.tmp), ([], 'no steady stretch'))

    def test_a_film_of_any_width_goes_to_the_exact_court(self):
        """No width is refused here: the exact court's own checks, in px of the film's own size, say if it is good enough."""
        for w, h in ((3840, 2160), (1920, 1080), (1280, 720)):
            film = self.film(w=w, h=h); a = types.SimpleNamespace(film='film.mov', out=self.tmp, every=fr.STEADY_EVERY, court=None, no_exact=False); got = []
            with mock.patch.multiple(fr, Film=lambda p: film, check_container=lambda f: dict(verdict=fr.OK, measured={}, notes=[]), run_checks=lambda a, f, c, exact, keep: got.append((exact, bool(keep)))):
                frames, why = fr.exact_frames('film.mov', self.tmp); fr.run(a); a.court = 'court.json'; fr.run(a)
            self.assertIsNone(why, w); self.assertEqual((len(frames), got), (fr.N_BG, [(True, True), (False, False)]), w)

    def test_a_small_film_keeps_its_verdict_when_the_exact_court_fails(self):
        """At most as wide as the coarse finder's own pictures: the report, court.json and the verdict are the coarse finder's, to the last digit. A wider film, and a court that
        only the finder's second look found, say that the exact one failed (WARN)."""
        coarse = lambda: dict(status='ok', reason=None, detail='', confidence=0.7, moved_px=0.0, court=cf.court_file.coarse(dict(cf.court_fields(cf.Camera(TRUE_CAM)), confidence=0.7)), _whole=dict(camera=cf.Camera(TRUE_CAM), confidence=0.7))
        failed = lambda **more: cf._not_sure(dict(coarse(), exact=dict(status='failed', why=['too few frames']), **more)); read = lambda n: fr.read_json(os.path.join(self.tmp, n)); got = {}
        for name, rep, film, small in (('coarse', coarse(), None, True), ('small', failed(), 'f.mov', True), ('wide', failed(), 'f.mov', False), ('followed', failed(floor_followed=True), 'f.mov', True)):
            with mock.patch.multiple(cf, find_court=lambda *a: rep, find_court_exact=lambda *a, **k: rep): r, cam = fr.run_court_finder([], self.tmp, film, None, small)
            got[name] = r, read('court.json'), read('court-find.json'), fr.exact_verdict(r); self.assertIsNotNone(cam, name)
        a, b = got['coarse'], got['small']; self.assertEqual(a[1], b[1]); self.assertEqual({**a[2], 'exact_not_sure': ['too few frames']}, b[2]); self.assertEqual((a[3][0], b[3][0]), (fr.OK, fr.OK)); self.assertIn('did not run', a[3][1][0]); self.assertIn('is not sure: too few frames', b[3][1][0]); self.assertEqual(b[3][2]['why'], ['too few frames'])
        for name in ('wide', 'followed'): r, doc, _, v = got[name]; self.assertEqual((r['status'], r['reason'], doc['exact']['status'], v[0]), ('not_sure', 'exact_failed', 'failed', fr.WARN), name)

    def test_the_width_of_the_film_decides(self):
        """run_checks tells the finder which films are small: 1920 px and less."""
        class Stop(Exception): pass
        got = []
        def finder(frames, out, film=None, kept=None, small=False): got.append(small); raise Stop()
        for w, h in ((3840, 2160), (1922, 1080), (1920, 1080), (1280, 720)):
            film = self.film(w=w, h=h); a = types.SimpleNamespace(film='film.mov', out=self.tmp, every=fr.STEADY_EVERY, court=None, no_exact=False)
            with mock.patch.multiple(fr, Film=lambda p: film, run_court_finder=finder, disk_free_gb=lambda p: 99.0, check_container=lambda f: dict(verdict=fr.OK, measured={}, notes=[])):
                with self.assertRaises(Stop): fr.run(a)
        self.assertEqual(got, [False, False, True, True])

    def test_the_whole_frames_of_the_steady_check_are_kept_for_the_exact_court(self):
        """Every steady sample, nothing else; not on a full disk; the report's folder is there during the exact court and gone after it."""
        film = self.film(dur=300.0); times = fr.frame_times(film, 0.0, 299.0, every=30.0)
        with mock.patch.object(fr, 'Film', lambda p: film):
            with mock.patch.object(fr, 'disk_free_gb', lambda p: fr.KEEP_FREE_GB + 1): fr.exact_frames('film.mov', self.tmp, keep='folder')
            self.assertEqual(film.kept, [(t, 'folder') for t in times]); film.kept = []
            with mock.patch.object(fr, 'disk_free_gb', lambda p: fr.KEEP_FREE_GB - 1): fr.exact_frames('film.mov', self.tmp, keep='folder')
            fr.exact_frames('film.mov', self.tmp); self.assertEqual(film.kept, [])
        class Stop(Exception): pass
        got = {}
        def finder(frames, out, film=None, kept=None, small=False): got['kept'], got['there'] = kept, bool(kept) and os.path.isdir(kept); raise Stop()
        for no_exact in (False, True):
            a = types.SimpleNamespace(film='film.mov', out=self.tmp, every=fr.STEADY_EVERY, court=None, no_exact=no_exact); film.kept = []
            with mock.patch.multiple(fr, Film=lambda p: film, run_court_finder=finder, disk_free_gb=lambda p: 99.0, check_container=lambda f: dict(verdict=fr.OK, measured={}, notes=[])):
                with self.assertRaises(Stop): fr.run(a)
            if no_exact: self.assertEqual((got['kept'], film.kept), (None, []))
            else: self.assertTrue(got['there']); self.assertEqual({k for _, k in film.kept}, {got['kept']}); self.assertFalse(os.path.exists(got['kept']))
        with mock.patch.object(cf, 'find_court_exact', lambda *a, kept=None, **k: got.update(kept=kept) or dict(status='not_sure')): fr.run_court_finder([], self.tmp, 'film.mov', 'here')
        self.assertEqual(got['kept'], 'here')

    def test_an_hdr_film_and_an_ffmpeg_without_zscale(self):
        """No frame of it would decode: a stated reason, in the job and in the report, and not a film without a steady range."""
        info = dict(streams=[dict(codec_type='video', width=3840, height=2160, color_transfer='arib-std-b67')], format=dict(duration='600'))
        ran = []
        def run(cmd, **k):
            ran.append(cmd); out = '... scale V->V ...' if '-filters' in cmd else json.dumps(info)
            return types.SimpleNamespace(returncode=0, stdout=out, stderr='')
        fr.has_zscale.cache_clear(); self.addCleanup(fr.has_zscale.cache_clear)
        with mock.patch.object(fr.subprocess, 'run', run):
            frames, why = fr.exact_frames('film.mov', self.tmp)
            self.assertEqual(frames, []); self.assertIn('no zscale', why); self.assertIn('arib-std-b67', why)
            with self.assertRaises(fr.Fatal): fr.Film('film.mov').frame(1.0)
            info['streams'][0]['color_transfer'] = 'bt709'; self.assertIsNone(fr.Film('film.mov').frame(1.0))      # an SDR film needs no tone curve
        self.assertTrue(any('-filters' in c for c in ran))

    def test_an_ffmpeg_with_zscale(self):
        fr.has_zscale.cache_clear(); self.addCleanup(fr.has_zscale.cache_clear)
        with mock.patch.object(fr.subprocess, 'run', lambda *a, **k: types.SimpleNamespace(stdout=' .S. zscale            V->V       Apply resizing.\n')): self.assertTrue(fr.has_zscale())


class FakeContainer:
    """What check_container reads of a film, made up: ffprobe's answer, the duration, the size and the last frame."""

    def __init__(self, w=3840, h=2160, rot=0, audio=True, r_rate='60/1', avg='60/1', size_ratio=1.0, tail=True, nb=None):
        dur = 600.0; rate_v = 2.0e7
        self.path = 'fake.mov'; self.dur = dur; self.rot = rot; self.trc = None
        self.w, self.h = (h, w) if abs(rot) % 180 == 90 else (w, h); self.tail = tail
        streams = [dict(index=0, codec_type='video', codec_name='hevc', width=w, height=h, r_frame_rate=r_rate, avg_frame_rate=avg,
                        nb_frames=str(nb if nb is not None else int(dur * 60)), bit_rate=str(int(rate_v)))]
        if audio: streams.append(dict(index=1, codec_type='audio', codec_name='aac', channels=2, bit_rate='0'))
        self.info = dict(streams=streams, format=dict(duration=str(dur), size=str(int(rate_v * dur / 8 * size_ratio)), bit_rate=str(int(rate_v))))

    def frame(self, t, width=1920):
        return np.zeros((270, 480, 3), np.uint8) if self.tail else None


class Container(unittest.TestCase):
    def setUp(self):
        self.pt = fr.packet_times
        fr.packet_times = lambda path, t, span=20.0: np.arange(t, t + span, 1 / 60.0)

    def tearDown(self):
        fr.packet_times = self.pt

    def test_good_file_is_ok(self):
        c = fr.check_container(FakeContainer())
        self.assertEqual(c['verdict'], fr.OK, c['notes'])
        self.assertFalse(c['measured']['frame_intervals']['variable'])

    def test_cut_file_stays_stop(self):
        """The last seconds do not decode and the file is 90% of its size: STOP, not WARN (blocker 5)."""
        c = fr.check_container(FakeContainer(size_ratio=0.9, tail=False))
        self.assertEqual(c['verdict'], fr.STOP)
        c = fr.check_container(FakeContainer(size_ratio=0.7))
        self.assertEqual(c['verdict'], fr.STOP)
        c = fr.check_container(FakeContainer(size_ratio=0.9))
        self.assertEqual(c['verdict'], fr.WARN)

    def test_missing_audio_warns(self):
        c = fr.check_container(FakeContainer(audio=False))
        self.assertEqual(c['verdict'], fr.WARN); self.assertIn('no audio stream', c['notes'])

    def test_variable_frame_rate_is_named(self):
        rng = np.random.default_rng(0)
        fr.packet_times = lambda path, t, span=20.0: np.cumsum(np.where(rng.random(1200) < 0.05, 2 / 60.0, 1 / 60.0)) + t
        c = fr.check_container(FakeContainer(avg='59.3/1'))
        self.assertTrue(c['measured']['frame_intervals']['variable'])
        self.assertTrue(any('variable frame rate' in n for n in c['notes']))

    def test_portrait_film_stops(self):
        """A film shown upright (rotated 90 degrees): the court model needs 16:9 landscape, so STOP (point 9)."""
        c = fr.check_container(FakeContainer(rot=90))
        self.assertEqual(c['verdict'], fr.STOP); self.assertTrue(c['measured'].get('not_landscape_16_9'))

    def test_no_frame_rate_does_not_crash(self):
        c = fr.check_container(FakeContainer(r_rate='0/0', avg='0/0'))
        self.assertIn(c['verdict'], (fr.WARN, fr.STOP))


class Fatal(unittest.TestCase):
    """What ffprobe says that makes the film unreadable: STOP (Fatal), never a crash."""

    def setUp(self):
        self.probe = fr.probe

    def tearDown(self):
        fr.probe = self.probe

    def film_with(self, **vs):
        v = dict(codec_type='video', width=3840, height=2160); v.update(vs)
        fmt = dict(duration=vs.pop('duration', '600.0'))
        fr.probe = lambda path: dict(streams=[v], format=fmt)
        return fr.Film('fake.mov')

    def test_zero_size_is_fatal(self):
        for w, h in ((0, 2160), (3840, 0), (-1, 2160)):
            with self.assertRaises(fr.Fatal): self.film_with(width=w, height=h)

    def test_endless_duration_is_fatal(self):
        for d in ('nan', 'inf', 'N/A'):
            with self.assertRaises(fr.Fatal): self.film_with(duration=d)


class Summary(unittest.TestCase):
    def rep(self, cont_verdict, cont_notes, steady):
        cont = dict(verdict=cont_verdict, notes=cont_notes, measured=dict(duration='1:00:00', resolution='3840x2160', codec='hevc', fps_average=59.9,
                                                                          frame_intervals=None, hdr_transfer='arib-std-b67'))
        return dict(checks=dict(container=cont, steady=steady))

    def test_container_notes_are_in_the_summary(self):
        s = fr.summary_lines(self.rep(fr.STOP, ['the last seconds do not decode: the file may be cut short'], dict(verdict=fr.OK, measured={}, notes=[])))
        self.assertTrue(any('STOP' in x and 'do not decode' in x for x in s), s)

    def test_steady_stop_says_stop_first(self):
        st = dict(verdict=fr.STOP, notes=['the steady part is too short for a match'],
                  measured=dict(usable_ranges=[['0:00:00', '0:05:00']], usable_share=0.08))
        s = fr.summary_lines(self.rep(fr.OK, [], st))
        self.assertTrue(s[1].startswith('STOP'), s)
        self.assertIn('0:00:00 to 0:05:00', s[1])


class Cleanup(unittest.TestCase):
    """A run first removes this report's own files from an earlier run: only those, and never the --court file."""

    def test_only_our_files_go_and_never_the_court_file(self):
        tmp = tempfile.mkdtemp(prefix='film-report-test-')
        try:
            out = os.path.join(tmp, 'out'); os.makedirs(out)
            for name in ('report.json', 'overlay.jpg', 'coverage.png', 'court.json', 'who-is-who.jpg', 'players.json'):
                with open(os.path.join(out, name), 'w') as fh: fh.write('{}')
            os.symlink(out, os.path.join(tmp, 'alias'))                  # the same folder under another name
            bad = os.path.join(tmp, 'not-a-film.mov')
            with open(bad, 'w') as fh: fh.write('this is not a film')
            code = fr.main(['--film', bad, '--out', out, '--court', os.path.join(tmp, 'alias', 'court.json')])
            self.assertEqual(code, 2)
            left = set(os.listdir(out))
            self.assertIn('court.json', left)                              # the --court file, given through the alias
            self.assertIn('who-is-who.jpg', left); self.assertIn('players.json', left)
            self.assertNotIn('overlay.jpg', left); self.assertNotIn('coverage.png', left)
            # without --court, an old court.json of an earlier court finder run goes too
            fr.main(['--film', bad, '--out', out])
            left = set(os.listdir(out))
            self.assertNotIn('court.json', left); self.assertIn('who-is-who.jpg', left); self.assertIn('players.json', left)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class FakeDet:
    """A stand-in for det.py: boxes of people where the test puts them."""

    def __init__(self, boxes):
        self.boxes = boxes

    def module(self):
        m = types.ModuleType('det'); m.Yolox = lambda path: None
        m.detect = lambda model, frame, tiles, thr: self.boxes
        return m


class Players(unittest.TestCase):
    def setUp(self):
        self.cam = cf.Camera(TRUE_CAM); self.tmp = tempfile.mkdtemp(prefix='film-report-test-')
        self.fdm = fr.find_detector_model; self.det = sys.modules.get('det')
        fr.find_detector_model = lambda: 'fake-model.onnx'

    def tearDown(self):
        fr.find_detector_model = self.fdm
        if self.det is not None: sys.modules['det'] = self.det
        else: sys.modules.pop('det', None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def boxes(self, scale):
        """Players at 0.95 of 1.8 m (they crouch a little) times scale, five in each half."""
        out = []
        for X, Y in [(x, 15.0) for x in (2, 4, 5, 6, 8)] + [(x, 6.0) for x in (2, 4, 5, 6, 8)]:
            (u, v), = self.cam.project([(X, Y)])
            h = 0.95 * scale * fr.player_height_px(self.cam, X, Y)
            out.append([u - 0.2 * h, v - h, u + 0.2 * h, v, 0.9])
        return out

    def run_check(self, scale):
        sys.modules['det'] = FakeDet(self.boxes(scale)).module()
        return fr.check_players([np.zeros((1080, 1920, 3), np.uint8)], self.cam, {}, self.tmp)

    def test_right_heights_ok(self):
        c = self.run_check(1.0)
        self.assertEqual(c['verdict'], fr.OK, c['notes'])
        self.assertAlmostEqual(c['measured']['far']['measured_over_expected_p80'], 0.95, delta=0.03)
        self.assertEqual(c['measured']['near']['n'], 5)

    def test_wrong_scale_warns(self):
        """People 0.6 times the height the camera expects: the camera's scale is wrong (as on the 14 Dec film)."""
        c = self.run_check(0.63)
        self.assertEqual(c['verdict'], fr.WARN)
        self.assertTrue(any('times the height' in n for n in c['notes']))

    def test_no_model_is_skipped(self):
        fr.find_detector_model = lambda: None
        self.assertEqual(fr.check_players([np.zeros((1080, 1920, 3), np.uint8)], self.cam, {}, self.tmp)['verdict'], fr.SKIP)


class Light(unittest.TestCase):
    def setUp(self):
        self.cam = cf.Camera(TRUE_CAM); self.bg = draw_court(self.cam)

    def test_even_light_is_ok(self):
        c = fr.check_light([self.bg], self.bg, self.cam, {}, True)
        self.assertEqual(c['verdict'], fr.OK, c['notes'])
        self.assertIn('camera', c['measured']['regions_from'])

    def test_camera_on_the_court_looking_level(self):
        """A trusted camera 0.5 m inside the court, level: the near edge of the near half moves in front of it; no
        corner behind the camera reaches fillPoly (it overflowed int32 before)."""
        cam = cf.Camera([810.6, 4.97, 0.5, 1.79, 0.0, math.radians(0.1), 0.0, 0.0])
        bg = draw_court(cam)
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            c = fr.check_light([bg], bg, cam, {}, True)
        self.assertIsNotNone(c['measured']['regions']['near_half'])
        self.assertIsNotNone(c['measured']['regions']['far_half'])

    def test_net_out_of_the_picture_does_not_crash(self):
        """A camera that puts the net out of the picture, no net found, calibration not trusted: the light is still
        measured, on the two halves of the picture (blocker 3)."""
        c = fr.check_light([self.bg], self.bg, tilted(TRUE_CAM, 25), {}, False)
        self.assertIn('middle of the picture', c['measured']['regions_from'])
        self.assertIsNotNone(c['measured']['regions']['near_half'])


@unittest.skipUnless(os.path.exists(fr.FFMPEG), 'ffmpeg-full is not on this machine')
class EndToEnd(unittest.TestCase):
    """A short made-up film (40 s, 1 frame a second, silent sound) through the whole command."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='film-report-test-')
        cls.cam = cf.Camera(TRUE_CAM)
        img = draw_court(cls.cam)
        cls.film = os.path.join(cls.tmp, 'film.mp4')
        p = subprocess.Popen([fr.FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '1920x1080', '-r', '1', '-i', '-',
                              '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264', '-crf', '12',
                              '-pix_fmt', 'yuv420p', '-c:a', 'aac', cls.film], stdin=subprocess.PIPE)
        for i in range(40):
            p.stdin.write(np.clip(img.astype(np.int16) + np.random.default_rng(i).normal(0, 2, img.shape), 0, 255).astype(np.uint8).tobytes())
        p.stdin.close(); p.wait()
        cls.court = os.path.join(cls.tmp, 'court.json')
        fr.write_json(cf.court_fields(cls.cam), cls.court)
        wrong = wrong_but_fits_the_band(cls.cam)
        cls.wrong = os.path.join(cls.tmp, 'wrong.json')
        fr.write_json(cf.court_fields(wrong), cls.wrong)
        cls.down = os.path.join(cls.tmp, 'down.json')
        fr.write_json(cf.court_fields(tilted(TRUE_CAM, 25)), cls.down)
        cls.full = cf.Camera(FULL_CAM)
        cls.film_full = cls.make_film('full.mp4', draw_court(cls.full))
        cls.court_full = os.path.join(cls.tmp, 'full.json')
        fr.write_json(cf.court_fields(cls.full), cls.court_full)

    @classmethod
    def make_film(cls, name, img, n=40):
        path = os.path.join(cls.tmp, name)
        p = subprocess.Popen([fr.FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', '1920x1080', '-r', '1', '-i', '-',
                              '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264', '-crf', '12',
                              '-pix_fmt', 'yuv420p', '-c:a', 'aac', path], stdin=subprocess.PIPE)
        for i in range(n):
            p.stdin.write(np.clip(img.astype(np.int16) + np.random.default_rng(i).normal(0, 2, img.shape), 0, 255).astype(np.uint8).tobytes())
        p.stdin.close(); p.wait()
        return path

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_report(self, court, name, film=None, more=()):
        out = os.path.join(self.tmp, name)
        code = fr.main(['--film', film or self.film, '--out', out, '--every', '4', '--skip-players', *more] + (['--court', court] if court else []))
        return code, fr.read_json(os.path.join(out, 'report.json')), out

    def test_true_film_that_sees_the_whole_court_exits_0(self):
        code, rep, _ = self.run_report(self.court_full, 'full', self.film_full)
        self.assertEqual(code, 0, {k: (c['verdict'], c['notes']) for k, c in rep['checks'].items()})
        self.assertEqual(rep['verdict'], fr.OK)

    def test_without_court_json_the_court_finder_runs(self):
        code, rep, out = self.run_report(None, 'own', more=['--no-exact'])
        self.assertTrue(os.path.exists(os.path.join(out, 'court-find.json')))
        self.assertEqual(rep['checks']['calibration']['measured']['source']['court_finder']['status'], 'ok')
        self.assertTrue(os.path.exists(os.path.join(out, 'court.json')))
        self.assertEqual(rep['checks']['calibration']['verdict'], fr.OK, rep['checks']['calibration']['notes'])
        self.assertEqual(code, 1)          # the near corners are out of this camera's picture: coverage WARN

    def test_a_film_of_1920_px_asks_for_the_exact_court_too(self):
        """No width is left out. This film of 40 s has one drift sample, so no exact court: the verdict, the coarse court and the finder's status are those of a
        run without the exact court (the test above), and a note says why there is no exact one."""
        code, rep, out = self.run_report(None, 'exact'); c = rep['checks']['calibration']; doc = fr.read_json(os.path.join(out, 'court.json'))
        self.assertEqual([c['measured']['source']['court_finder'][k] for k in ('status', 'reason')], ['ok', None])
        self.assertEqual((doc['accuracy'], c['verdict'], code), ('coarse', fr.OK, 1), c['notes']); self.assertNotIn('exact', doc); self.assertTrue(any('the exact camera is not sure' in n for n in c['notes']), c['notes'])

    def test_camera_looking_down_exits_2_with_a_report(self):
        """A court.json whose camera puts the net out of the picture: STOP, exit 2, a report, no crash (blocker 3)."""
        code, rep, _ = self.run_report(self.down, 'down')
        self.assertEqual(code, 2)
        self.assertEqual(rep['checks']['calibration']['verdict'], fr.STOP)
        self.assertEqual(rep['checks']['coverage']['verdict'], fr.SKIP)
        self.assertIn('light', rep['checks'])

    def test_file_that_is_not_a_film_exits_2(self):
        bad = os.path.join(self.tmp, 'not-a-film.mov')
        with open(bad, 'w') as fh: fh.write('this is not a film')
        code, rep, _ = self.run_report(self.court, 'bad', bad)
        self.assertEqual(code, 2); self.assertEqual(rep['verdict'], fr.STOP)

    def test_sound_only_file_exits_2(self):
        snd = os.path.join(self.tmp, 'sound.m4a')
        subprocess.run([fr.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '3', '-c:a', 'aac', snd], check=True)
        code, rep, _ = self.run_report(self.court, 'sound', snd)
        self.assertEqual(code, 2); self.assertIn('no video stream', rep['checks']['container']['notes'][0])

    def test_true_court(self):
        code, rep, out = self.run_report(self.court, 'true')
        self.assertEqual(rep['checks']['calibration']['verdict'], fr.OK, rep['checks']['calibration']['notes'])
        self.assertNotEqual(code, 2)
        self.assertEqual(rep['checks']['steady']['verdict'], fr.OK)
        for f in ('report.md', 'background.jpg', 'overlay.jpg', 'coverage.png'):
            self.assertTrue(os.path.exists(os.path.join(out, f)), f)
        self.assertLessEqual(len(rep['summary']), 10)

    def test_wrong_court_exits_2(self):
        code, rep, _ = self.run_report(self.wrong, 'wrong')
        self.assertEqual(code, 2)
        self.assertEqual(rep['checks']['calibration']['verdict'], fr.STOP)
        self.assertEqual(rep['checks']['coverage']['verdict'], fr.SKIP)


if __name__ == '__main__':
    unittest.main(verbosity=2)
