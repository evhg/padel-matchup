"""Tests of the player tracks (player_tracks.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_player_tracks.py      (numpy, scipy, opencv; a few seconds)

Made-up input only: a court seen through a known camera, people as boxes and keypoints placed through that camera,
clothes as colour numbers. No picture of a real place. The tool must
- give back the court place of feet it put in the picture, and of knees when the feet are under the picture;
- not take the white band of the net for the feet of a far player, but keep a player at the back glass there;
- not take the bottom of a box for the feet when a nearer person covers it, or when it is an arm at the picture edge;
- drop people outside the walls;
- drop a box that an inner tile edge cuts and keep the whole one;
- never let a tracklet hold two people when they cross, and never name a crossing with a wrong name;
- say `unsure` when the clothes do not decide, and choose the pair of each end from the clothes;
- fill a short hole, call a hole next to the picture edge `out` and any other hole `gap`;
- count jumps, and score a moment as right, wrong name, misplaced, missed, wrongly present or unsure;
- give no frame a sure wrong name when one player takes the place of another (two people linked as one, an
  occluded crossing), when a short tracklet has no votes or votes for the partner, or when two sure tracklets
  want one slot; nor in the cases of review round 2 (a middle run of the other player, a tracklet with
  half or most of its votes against its name, frames without votes at a cut, a short flip at the end of a
  tracklet, an overlap of one frame);
- give no vote for a number that is not finite, and stop with a message (or give an empty result) on empty input, `proof` included.
"""
import json, math, os, sys, tempfile, types, unittest, unittest.mock
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import player_tracks as P                                    # noqa: E402
from court_find import Camera                                # noqa: E402

YPR = (-0.4, -0.3, 0.5)   # degrees, like a phone on the back glass
CAM = Camera([853.2, 5.0, 0.0, 1.75, *np.radians(YPR), 0.0], size=(1920, 1080))
COURT = P.Court({'H': CAM.H().tolist(), 'camera': {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': list(YPR), 'k1': 0.0, 'size': [1920, 1080]}})


def person(X, Y, h=1.8, feet=True, who=0):
    """Box and keypoints (4K) of a person standing at court (X, Y)."""
    top = COURT.to_px([(X, Y)], h)[0]; bot = COURT.to_px([(X, Y)], 0.0)[0]
    w = 0.25 * (bot[1] - top[1])
    kp = np.zeros((17, 3)); kp[:, 2] = 0.9
    for i, z in ((11, 0.9), (12, 0.9), (13, 0.48), (14, 0.48), (15, 0.08), (16, 0.08), (5, 1.45), (6, 1.45)):
        kp[i, :2] = COURT.to_px([(X + (0.1 if i % 2 else -0.1), Y)], z)[0]
    return np.array([bot[0] - w / 2, top[1], bot[0] + w / 2, bot[1]]), kp


COL = {1: [0.2, 0.5, 0.47, 0.73, 0.5, 0.55], 2: [0.36, 0.48, 0.40, 0.10, 0.5, 0.51],
       3: [0.18, 0.53, 0.53, 0.12, 0.51, 0.53], 4: [0.15, 0.51, 0.46, 0.37, 0.52, 0.34]}


def col_of(p, noise=0.0, rng=None):
    """Raw Lab/255 numbers whose features (people.weigh) are those of player p."""
    f = np.array(COL[p], float) + (rng.normal(0, noise, 6) if rng is not None else 0)
    c = f.copy(); c[[1, 2, 4, 5]] = (f[[1, 2, 4, 5]] - 0.5) / 1.5 + 0.5
    return list(c) + [0.5, 0.5, 0.5]


PROTOS = {e: {str(p): {'mu': COL[p], 'sd': [0.06] * 6} for p in (1, 2, 3, 4)} for e in ('near', 'far')}


def det(X, Y, p, end, who=None, noise=0.0, rng=None, ok=(1, 1, 1)):
    b, kp = person(X, Y)
    return {'box': list(b), 'score': 0.9, 'feet': [float((b[0] + b[2]) / 2), float(b[3])], 'xy': [X, Y], 'est': False, 'end': end,
            'cut': P.cut(b), 'col': col_of(p, noise, rng), 'ok': list(ok), 'kp': 0.9, 'who': p if who is None else who}


class Geometry(unittest.TestCase):
    def test_floor_and_height(self):
        for X, Y in ((1, 3), (5, 10), (9, 18), (0.5, 19.5)):
            uv = COURT.to_px([(X, Y)])[0]
            self.assertLess(np.abs(COURT.floor(uv)[0] - (X, Y)).max(), 1e-3)
            for z in (0.48, 0.9):
                q = COURT.at_height(COURT.to_px([(X, Y)], z)[0], z)
                self.assertLess(np.abs(q - (X, Y)).max(), 1e-3)
        self.assertIsNone(COURT.at_height(COURT.to_px([(5, 10)], 1.0)[0], 2.5))   # above the camera, in front: never met

    def test_feet_from_box_and_from_knees(self):
        b, kp = person(3.0, 6.0)
        uv, xy, est = P.place(b, kp, COURT)
        self.assertFalse(est); self.assertLess(math.dist(xy, (3.0, 6.0)), 0.05)
        b, kp = person(6.0, 2.5)                     # feet under the picture, knees in it
        self.assertGreater(b[3], P.H4)
        b[3] = P.H4 - 1
        uv, xy, est = P.place(b, kp, COURT)
        self.assertTrue(est); self.assertLess(math.dist(xy, (6.0, 2.5)), 0.15)

    def test_net_band_hides_the_legs(self):
        b, kp = person(4.0, 15.0)
        b[3] = COURT.net_y((b[0] + b[2]) / 2) + 2    # the detector stops at the band
        uv, xy, est = P.place(b, kp, COURT)
        self.assertTrue(est); self.assertLess(abs(xy[1] - 15.0), 0.3)
        b, kp = person(4.0, 20.0)                    # really at the back glass: the box bottom is the feet, on the band line
        uv, xy, est = P.place(b, kp, COURT)
        self.assertTrue(est); self.assertLess(abs(xy[1] - 20.0), 0.3)

    def test_box_bottom_that_is_not_the_feet(self):
        b, kp = person(4.0, 16.0)                    # a nearer person covers the legs: the box ends at the knees
        b[3] = kp[13, 1] + 2; kp[13:, 2] = 0.1
        uv, xy, est = P.place(b, kp, COURT, hidden=True)
        self.assertTrue(est); self.assertLess(abs(xy[1] - 16.0), 0.3)
        self.assertTrue(P.hidden_by(b, [np.array([b[0] - 50, b[1] + 40, b[2] + 50, b[3] + 300])]))
        self.assertFalse(P.hidden_by(b, [np.array([b[2] + 10, b[1], b[2] + 90, b[3] + 300])]))
        b, kp = person(9.6, 4.0)                     # only an arm and a racket inside the right edge
        b[0] = P.W4 - 70; b[2] = P.W4; b[3] -= 400; kp[11:, 2] = 0.05
        self.assertIsNone(P.place(b, kp, COURT)[1])

    def test_outside_the_walls(self):
        self.assertTrue(P.in_court((0.0, 0.0))); self.assertTrue(P.in_court((10.5, 20.9)))
        self.assertFalse(P.in_court((-1.0, 5.0))); self.assertFalse(P.in_court((5.0, 21.5))); self.assertFalse(P.in_court(None))


class Tiles(unittest.TestCase):
    def test_inner_edge(self):
        class M:   # one person at x 600..700: the first tile (0..640) cuts it, the second (427..1067) has it whole
            out = [np.array([[600, 100, 640, 300, 0.9]]), np.array([[600 - 427, 100, 700 - 427, 300, 0.8]])]
            def raw(self, img): return self.out.pop(0)
        d, gone = P.tiles(M(), np.zeros((640, 1067, 3), np.uint8), (0, 427), cut_too=True)
        self.assertEqual(len(d), 1); self.assertAlmostEqual(d[0][2], 700); self.assertEqual(len(gone), 1)


class Tracks(unittest.TestCase):
    def crossing(self, rng, noise=0.02):
        """Two far players cross: A walks 2 -> 8 m, B 8 -> 2 m, at the same depth."""
        frames = []
        for k in range(60):
            xa = 2 + 6 * k / 59; xb = 8 - 6 * k / 59
            frames.append([det(xa, 15.0, 1, 'far', noise=noise, rng=rng), det(xb, 15.3, 2, 'far', noise=noise, rng=rng)])
        return frames

    def test_no_tracklet_holds_two_people(self):
        rng = np.random.default_rng(1); frames = self.crossing(rng)
        tr = P.link(frames, 2 / 29.97)
        for t in tr: self.assertEqual(len({frames[k][i]['who'] for k, i in t}), 1)
        self.assertGreater(len(tr), 2)               # the crossing ended the tracklets

    def test_crossing_names(self):
        rng = np.random.default_rng(2); frames = self.crossing(rng)
        tr = P.thin(P.link(frames, 2 / 29.97), frames)
        names = P.name_end(tr, frames, (1, 2), PROTOS)
        for t, (p, sure, conf, alt, info) in zip(tr, names):
            who = frames[t[0][0]][t[0][1]]['who']
            if sure: self.assertEqual(p, who)
        self.assertTrue(any(n[1] for n in names))

    def test_unsure_when_clothes_do_not_decide(self):
        frames = [[det(3, 15, 1, 'far')] for _ in range(20)]
        for f in frames: f[0]['col'] = col_of(1); f[0]['col'][3:6] = col_of(2)[3:6]; f[0]['ok'] = [1, 0, 1]   # shirt only
        protos = {e: {str(p): {'mu': COL[1][:3] + COL[p][3:], 'sd': [0.06] * 6} for p in (1, 2, 3, 4)} for e in ('near', 'far')}
        tr = P.link(frames, 0.067); names = P.name_end(tr, frames, (1, 2), protos)
        self.assertFalse(any(n[1] for n in names))

    def test_pair_from_clothes(self):
        rng = np.random.default_rng(3)
        dets = [det(3, 5, 1, 'near', noise=0.02, rng=rng) for _ in range(20)] + [det(3, 15, 4, 'far', noise=0.02, rng=rng) for _ in range(20)]
        near, far, m, n = P.choose_pair(dets, PROTOS)
        self.assertEqual(near, (1, 2)); self.assertEqual(far, (3, 4)); self.assertGreater(abs(m), P.PAIR_MIN)


class Holes(unittest.TestCase):
    def test_fill_out_gap(self):
        n = 40; frames = []
        for k in range(n):
            f = []
            if k < 10 or 14 <= k < 20: f.append(det(3 + 0.01 * k, 6, 3, 'near'))   # hole 10..13: short, filled
            if 29 <= k < 33:                                                         # near sights at the picture edge
                d = det(3, 6, 3, 'near'); d['box'][3] = P.H4; d['cut'] = True; f.append(d)
            frames.append(f)
        tr = P.thin(P.link(frames, 0.067), frames)
        names = P.name_end(tr, frames, (3, 4), PROTOS)
        far_frames = [[det(5, 15, 1, 'far')] if k not in range(15, 30) else [] for k in range(n)]
        ftr = P.link(far_frames, 0.067); fnames = P.name_end(ftr, far_frames, (1, 2), PROTOS)
        slots = P.assemble(n, {'near': (frames, tr, names), 'far': (far_frames, ftr, fnames)}, {'near': (3, 4), 'far': (1, 2)})
        s3 = slots[3]
        self.assertTrue(all(s3[k].get('interp') for k in range(10, 14)))
        self.assertEqual(s3[25]['state'], 'out')                    # next sight touches the edge
        self.assertEqual(s3[29]['state'], 'partly')
        self.assertTrue(all(slots[4][k]['state'] == 'out' for k in range(n)))   # never seen, near end
        self.assertEqual(slots[1][20]['state'], 'gap')               # lost in the middle of the far court
        self.assertTrue(all(slots[2][k]['state'] == 'gap' for k in range(n)))

    def test_jumps(self):
        s = {1: [{'state': 'seen', 'court': [1, 1]}, {'state': 'seen', 'court': [1, 4]}, {'state': 'gap'}], 2: [], 3: [], 4: []}
        self.assertEqual(len(P.jumps(s, 14.985)), 1)


class Ruler(unittest.TestCase):
    def test_score(self):
        t = {'state': 'in', 'x': 100, 'y': 100}
        box = {'state': 'seen', 'box': [50, 0, 150, 200]}
        self.assertEqual(P.score_moment(t, box, []), 'right')
        self.assertEqual(P.score_moment(t, {'state': 'seen', 'box': [500, 0, 600, 200]}, [{'x': 550, 'y': 100}]), 'wrong-name')
        self.assertEqual(P.score_moment(t, {'state': 'seen', 'box': [500, 0, 600, 200]}, []), 'misplaced')
        self.assertEqual(P.score_moment(t, {'state': 'gap'}, []), 'missed')
        self.assertEqual(P.score_moment(dict(t, hidden=True), {'state': 'gap'}, []), 'right')
        self.assertEqual(P.score_moment({'state': 'out'}, {'state': 'out'}, []), 'right')
        self.assertEqual(P.score_moment({'state': 'out'}, box, []), 'wrongly-present')
        self.assertEqual(P.score_moment(t, {'state': 'unsure', 'box': [50, 0, 150, 200]}, []), 'unsure')


def run_end(frames, pair=(1, 2), protos=None):
    """The naming steps of `run` for one end."""
    protos = protos or PROTOS
    tr = P.thin(P.split_flips(P.link(frames, 2 / 29.97), frames, pair, protos), frames)
    return tr, P.name_end(tr, frames, pair, protos)


def sure_wrong(frames, tr, names):
    """Frames where a sure name is not the person's."""
    return [(k, frames[k][j]['who'], nm[0]) for t, nm in zip(tr, names) if nm[1] for k, j in t if frames[k][j]['who'] != nm[0]]


class Swaps(unittest.TestCase):
    def test_one_player_takes_the_place_of_the_other(self):
        for a, b in ((50, 10), (7, 31)):
            frames = [[det(4.0, 15.0, 1 if k < a else 2, 'far')] for k in range(a + b)]
            tr, names = run_end(frames)
            self.assertEqual(sure_wrong(frames, tr, names), [], (a, b))
            slots = P.assemble(a + b, {'far': (frames, tr, names), 'near': ([[] for _ in frames], [], [])}, {'near': (3, 4), 'far': (1, 2)})
            for k in range(a + b):
                who = 1 if k < a else 2
                for p in (1, 2):
                    e = slots[p][k]
                    if e['state'] in ('seen', 'partly') and not e.get('interp'): self.assertEqual(p, who, (a, b, k))

    def test_occluded_crossing(self):
        """A walks right, B walks left; for 12 frames only one box is seen where they meet (B in front), then A is
        hidden for 10 more frames while B walks on through A's place."""
        rng = np.random.default_rng(5); frames = []
        for k in range(70):
            xa, xb = 2 + 0.1 * k, 8 - 0.1 * k
            f = []
            if k < 24 or k >= 46: f.append(det(xa, 15.0, 1, 'far', noise=0.02, rng=rng))
            f.append(det(xb, 15.1, 2, 'far', noise=0.02, rng=rng))
            frames.append(f)
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])

    def test_short_tracklets_beside_a_long_partner(self):
        def case(n, colour, ok):
            frames = [[det(2.0, 15.0, 1, 'far')] for _ in range(30)]
            for k in range(10, 10 + n):
                d = det(7.0, 15.0, colour, 'far'); d['ok'] = list(ok); frames[k].append(d)
            return run_end(frames)
        tr, names = case(2, 2, (0, 0, 0))                     # 2 frames, no vote: too short to name by exclusion
        self.assertFalse([nm for t, nm in zip(tr, names) if len(t) == 2 and nm[1]])
        tr, names = case(5, 2, (0, 0, 0))                     # 5 frames, no vote: named by exclusion
        short = [nm for t, nm in zip(tr, names) if len(t) == 5][0]
        self.assertEqual(short[:2], (2, True)); self.assertEqual(short[4]['by'], 'exclusion')
        tr, names = case(5, 1, (1, 1, 1))                     # 5 frames that vote for the partner's name
        short = [nm for t, nm in zip(tr, names) if len(t) == 5][0]
        self.assertFalse(short[1])
        tr, names = case(1, 2, (1, 1, 1))                     # one frame with a vote: not sure
        self.assertFalse([nm for t, nm in zip(tr, names) if len(t) == 1 and nm[1]])

    def test_assemble_never_moves_a_sure_name(self):
        frames = [[det(2.0, 15.0, 1, 'far'), det(7.0, 15.0, 1, 'far')] for _ in range(5)]
        tr = [[(k, 0) for k in range(5)], [(k, 1) for k in range(5)]]
        names = [(1, True, 0.9, 2, {}), (1, True, 0.9, 2, {})]          # both sure of player 1: one cannot be
        slots = P.assemble(5, {'far': (frames, tr, names), 'near': ([[] for _ in frames], [], [])}, {'near': (3, 4), 'far': (1, 2)})
        for k in range(5):
            self.assertEqual(slots[1][k]['state'], 'seen')
            self.assertEqual(slots[2][k]['state'], 'unsure'); self.assertEqual(slots[2][k]['alt'], 1)


def with_votes(d, v, who):
    """A detection whose colour vote (pair (1, 2): > 0 for player 1) is v; None: no vote."""
    d = dict(d, who=who)
    if v is None: d['ok'] = [0, 0, 0]
    else: d['v'] = v
    return d


class Adversarial(unittest.TestCase):
    """The cases of review round 2 (Adv 2, 3a, 3b, 4, 5, 7b). Each: no frame carries a sure wrong name."""
    def setUp(self):
        real = P.vote
        self.patch = unittest.mock.patch.object(P, 'vote', lambda d, pair, protos: d['v'] if 'v' in d else real(d, pair, protos))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_adv2_a_middle_run_of_the_other_player(self):
        """20 frames of player 1, then 8 frames of player 2, then 20 of player 1, linked as one tracklet."""
        frames = [[det(4.0, 15.0, 1 if k < 20 or k >= 28 else 2, 'far')] for k in range(48)]
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        mid = [nm for t, nm in zip(tr, names) if t[0][0] == 20]
        self.assertTrue(mid and mid[0][0] == 2 and mid[0][4]['piece'] == 'inner')

    def test_adv3a_half_and_half_beside_a_partner(self):
        """A 4-frame tracklet, 2 votes +6 (player 1) and 2 votes -6 (player 2), beside a 30-frame player 1."""
        frames = [[with_votes(det(2.0, 15.0, 1, 'far'), 6.0, 1)] for _ in range(30)]
        for n, k in enumerate(range(10, 14)):
            v = 6.0 if n % 2 == 0 else -6.0
            frames[k].append(with_votes(det(7.0, 15.0, 1, 'far'), v, 1 if v > 0 else 2))
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        short = [nm for t, nm in zip(tr, names) if len(t) == 4][0]
        self.assertFalse(short[1])

    def test_adv3b_most_own_votes_contradict(self):
        """A 7-frame tracklet: 5 votes for player 1 (+2.0) and 2 for player 2 (-6.0), beside a 30-frame player 1."""
        frames = [[with_votes(det(2.0, 15.0, 1, 'far'), 6.0, 1)] for _ in range(30)]
        for n, k in enumerate(range(10, 17)):
            v = -6.0 if n < 2 else 2.0
            frames[k].append(with_votes(det(7.0, 15.0, 1, 'far'), v, 1 if v > 0 else 2))
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        self.assertFalse([nm for t, nm in zip(tr, names) if t[0][0] >= 10 and t[-1][0] <= 16 and nm[1]])
        # the same votes in another order (the 2 for player 2 in the middle): still no sure name
        frames = [[with_votes(det(2.0, 15.0, 1, 'far'), 6.0, 1)] for _ in range(30)]
        for n, k in enumerate(range(10, 17)):
            v = -6.0 if n in (3, 4) else 2.0
            frames[k].append(with_votes(det(7.0, 15.0, 1, 'far'), v, 1 if v > 0 else 2))
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])

    def test_adv4_frames_without_votes_at_the_cut(self):
        """10 voted frames of player 1, 10 frames of player 2 without votes, 10 voted frames of player 2."""
        frames = [[det(4.0, 15.0, 1, 'far')] for k in range(10)] + \
                 [[with_votes(det(4.0, 15.0, 2, 'far'), None, 2)] for k in range(10)] + [[det(4.0, 15.0, 2, 'far')] for k in range(10)]
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        for t, nm in zip(tr, names):
            if any(10 <= k < 20 for k, _ in t): self.assertFalse(nm[1]); self.assertEqual(nm[4]['piece'], 'unvoted')

    def test_adv5_a_short_flip_at_the_end(self):
        """46 frames of player 1, then 3 frames of player 1 that vote -1.2 (for player 2), box overlap about 1."""
        frames = [[det(4.0, 15.0, 1, 'far')] for _ in range(46)] + [[with_votes(det(4.0, 15.0, 1, 'far'), -1.2, 1)] for _ in range(3)]
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        tail = [nm for t, nm in zip(tr, names) if t[0][0] == 46]
        self.assertTrue(tail and not tail[0][1] and tail[0][4]['lost'] == 'fragment')
        self.assertTrue([nm for t, nm in zip(tr, names) if t[0][0] == 0 and nm[:2] == (1, True)])

    def test_adv7b_a_one_frame_overlap(self):
        """10 frames of player 1 (0..9); a 50-frame tracklet without votes (9..58) that is player 2 to frame 19 and
        player 1 after it: one frame of overlap must not name the 50 frames."""
        frames = [[] for _ in range(59)]
        for k in range(10): frames[k].append(det(2.0, 15.0, 1, 'far'))
        for k in range(9, 59): frames[k].append(with_votes(det(7.0, 15.0, 2, 'far'), None, 2 if k < 20 else 1))
        tr, names = run_end(frames)
        self.assertEqual(sure_wrong(frames, tr, names), [])
        long_ = [nm for t, nm in zip(tr, names) if len(t) == 50][0]
        self.assertFalse(long_[1]); self.assertEqual(long_[4]['lost'], 'overlap')


class Numbers(unittest.TestCase):
    def test_not_finite(self):
        self.assertIsNone(P.clipv(float('nan'))); self.assertIsNone(P.clipv(float('inf'))); self.assertEqual(P.clipv(9.0), 6.0)
        d = det(3, 15, 1, 'far'); d['col'][0] = float('nan')
        self.assertIsNone(P.loglik(d, PROTOS['far']['1'])); self.assertIsNone(P.vote(d, (1, 2), PROTOS))
        bad = {'mu': COL[1], 'sd': [0.0] * 6}
        self.assertIsNone(P.loglik(det(3, 15, 1, 'far'), bad))
        self.assertIsNone(COURT.at_height((float('nan'), 100.0), 0.5))
        near, far, m, n = P.choose_pair([d], PROTOS); self.assertEqual(n, 0)

    def test_pairs_from_the_players_file(self):
        pl = {'players': [{'n': 1, 'team': 'b'}, {'n': 3, 'team': 'a'}, {'n': 2, 'team': 'b'}, {'n': 4, 'team': 'a'}]}
        self.assertEqual(P.pairs_of(pl), ((1, 2), (3, 4)))
        with self.assertRaises(SystemExit): P.pairs_of({'players': [{'n': 1, 'team': 'a'}]})


class Edges(unittest.TestCase):
    def test_net_band_without_ankle_is_estimated(self):
        b, kp = person(4.0, 16.5)
        b[3] = COURT.net_y((b[0] + b[2]) / 2) + 3; kp[11:15, 2] = 0.1   # the box ends on the band, no knees or hips
        kp[15:, 1] = b[3] - 2                                              # the pose model guesses ankles on the band
        uv, xy, est = P.place(b, kp, COURT)
        self.assertTrue(est)

    def test_sliver_at_a_side_edge(self):
        b, kp = person(9.8, 2.2)                     # only head, shoulder and arm inside the right edge
        b[0] = P.W4 - 120; b[2] = P.W4; b[3] = b[1] + 500
        kp[:, 2] = 0.6; kp[11:13, 1] = b[1] + 300     # joints squeezed into the sliver: a short torso
        kp[13:, 2] = 0.1
        uv, xy, est = P.place(b, kp, COURT)
        self.assertIsNone(xy)
        r = P.record(np.r_[b, 0.9], kp, np.full(9, 0.5), np.ones(3), False, COURT, 'near')
        self.assertIsNotNone(r); self.assertIsNone(r['xy']); self.assertEqual(r['end'], 'near'); self.assertTrue(r['cut'])

    def test_no_fill_across_partly(self):
        n = 12; frames = []
        for k in range(n):
            f = []
            if k < 4 or k >= 7:
                d = det(1.0, 3.0, 3, 'near'); d['box'][0] = 0.0; d['cut'] = True; f.append(d)
            frames.append(f)
        tr = P.link(frames, 0.067); names = P.name_end(tr, frames, (3, 4), PROTOS)
        slots = P.assemble(n, {'near': (frames, tr, names), 'far': ([[] for _ in frames], [], [])}, {'near': (3, 4), 'far': (1, 2)})
        self.assertTrue(all(not slots[3][k].get('interp') for k in range(4, 7)))
        self.assertEqual(slots[3][5]['state'], 'out')


    def test_no_fill_over_an_unsure_piece(self):
        """Player 1 sure, then 5 frames that a split made an unsure piece (slot 2), then player 1 sure again: the hole
        in slot 1 is not filled over the unsure box (that would name the box sure as player 1)."""
        frames = [[det(4.0, 15.0, 1, 'far')] for _ in range(30)]
        tr = [[(k, 0) for k in range(12)], [(k, 0) for k in range(12, 17)], [(k, 0) for k in range(17, 30)]]
        names = [(1, True, 1.0, 2, {}), (2, False, 0.5, 1, {}), (1, True, 1.0, 2, {})]
        slots = P.assemble(30, {'far': (frames, tr, names), 'near': ([[] for _ in frames], [], [])}, {'near': (3, 4), 'far': (1, 2)})
        for k in range(12, 17):
            self.assertEqual(slots[2][k]['state'], 'unsure')
            self.assertNotIn(slots[1][k]['state'], ('seen', 'partly'))

class Empty(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        import shutil; shutil.rmtree(self.d)

    def test_run_on_an_empty_video(self):
        v = os.path.join(self.d, 'empty.mp4'); open(v, 'w').close()
        with self.assertRaises(SystemExit) as c: P.run(types.SimpleNamespace(clip=v))
        self.assertIn('empty', str(c.exception.code))
        v2 = os.path.join(self.d, 'junk.mp4'); open(v2, 'w').write('not a video')
        with self.assertRaises(SystemExit): P.count_frames(v2)

    def test_read_of_a_missing_file_gives_nothing(self):
        self.assertIsNone(next(P.read(os.path.join(self.d, 'none.mp4'), 'null', (64, 36)), None))

    def test_sheet_without_frames(self):
        t = os.path.join(self.d, 't.json'); json.dump({'frames': []}, open(t, 'w'))
        with self.assertRaises(SystemExit): P.sheet(types.SimpleNamespace(tracks=t, clip='x.mp4', out=os.path.join(self.d, 's.jpg')))

    def test_measure_with_a_clip_of_no_frames(self):
        truth = os.path.join(self.d, 'truth.json')
        json.dump({'frames': [{'clip': 0, 'frame': 10, 'players': {'1': {'state': 'in', 'x': 5, 'y': 5, 'end': 'far'}, '2': {'state': 'out'},
                                                                    '3': {'state': 'out'}, '4': {'state': 'out'}}}]}, open(truth, 'w'))
        json.dump({'frames': [], 'jumps': [], 'pair': {'near': [3, 4], 'sure': False}}, open(os.path.join(self.d, 'clip-00.json'), 'w'))
        P.measure(types.SimpleNamespace(truth=truth, tracks=self.d, out=os.path.join(self.d, 'm'), label='empty'))
        m = json.load(open(os.path.join(self.d, 'm.json')))
        self.assertEqual(m['total']['missed'], 1); self.assertEqual(m['total']['right'], 3)

    def test_proof_with_a_clip_of_no_frames(self):
        json.dump({'frames': [], 'pair': {'near': [3, 4]}}, open(os.path.join(self.d, 'clip-00.json'), 'w'))
        g = os.path.join(self.d, 'g.json'); json.dump({'protos': PROTOS}, open(g, 'w'))
        court = {'H': CAM.H().tolist(), 'camera': {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': list(YPR), 'k1': 0.0, 'size': [1920, 1080]}}
        out = os.path.join(self.d, 'proof.json')
        P.proof(types.SimpleNamespace(court=court, gallery=g, tracks=self.d, clip_list='none.mp4', per=8, out=out, tmp=self.d))
        self.assertEqual(json.load(open(out))['summary']['frames'], 0)

    def test_protos_with_a_player_without_samples(self):
        items = [dict(det(3, 15, p, 'far'), id=i) for i, p in enumerate((1, 2, 3))] + [dict(det(3, 5, p, 'near'), id=3 + i) for i, p in enumerate((1, 2, 3, 4))]
        json.dump(items, open(os.path.join(self.d, 'items.json'), 'w'))
        lab = os.path.join(self.d, 'lab.json'); json.dump({str(i): p for i, p in enumerate((1, 2, 3, 1, 2, 3, 4))}, open(lab, 'w'))
        pl = os.path.join(self.d, 'pl.json'); json.dump({'players': [{'n': n, 'team': t} for n, t in ((1, 'b'), (2, 'b'), (3, 'a'), (4, 'a'))]}, open(pl, 'w'))
        with self.assertRaises(SystemExit) as c:
            P.protos(types.SimpleNamespace(dir=self.d, labels=lab, out=os.path.join(self.d, 'g.json'), players=pl))
        self.assertIn('player 4', str(c.exception.code))


class CourtOfTheTime(unittest.TestCase):
    """The court file (court_file.py): the place of a player comes from the camera of that film time."""

    def drift(self):
        zero = [0.0, 0.0, 0.0]
        return dict({'H': CAM.H().tolist(), 'camera': {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': list(YPR), 'k1': 0.0, 'size': [1920, 1080]}},
                    accuracy='exact', usable_s=[0.0, 200.0],
                    drift=[dict(t0=0.0, t1=99.9, t=50.0, ypr_delta=zero, n=9, piece=0), dict(t0=100.6, t1=200.0, t=150.0, ypr_delta=[0.5, -0.3, 0.4], n=9, piece=1)])

    def test_the_place_of_a_film_time(self):
        """A player at (3, 15) after a knock at 100 s: the court of that time gives the place; the first camera is off
        by more than 0.3 m. In the knock and past the track there is no court."""
        c = P.Court(self.drift()); turned = Camera(np.r_[CAM.p[:4], CAM.p[4:7] + np.radians([0.5, -0.3, 0.4]), 0.0], CAM.size)
        uv = turned.project([(3.0, 15.0, 0.0)])[0] * 2
        self.assertLess(np.abs(c.at(150.0).floor(uv)[0] - (3.0, 15.0)).max(), 0.02)
        self.assertGreater(np.abs(c.at(50.0).floor(uv)[0] - (3.0, 15.0)).max(), 0.3)
        self.assertIsNone(c.at(100.2)); self.assertIsNone(c.at(201.0))

    def test_run_places_nobody_without_a_camera(self):
        """`run` over the knock: the frames inside it have no person, and the file says which."""
        d = tempfile.mkdtemp(); w = lambda n, x: (json.dump(x, open(os.path.join(d, n), 'w')), os.path.join(d, n))[1]
        a = types.SimpleNamespace(clip='c.mp4', court=self.drift(), gallery=w('g.json', {'protos': PROTOS}), index=0, reuse=False, dets=None, out=os.path.join(d, 'o.json'),
                                  players=w('p.json', {'players': [{'n': n, 'team': t, 'name': str(n)} for n, t in ((1, 'b'), (2, 'b'), (3, 'a'), (4, 'a'))]}),
                                  clips=w('c.json', [{'serve_t': 101.0, 'dead_t': 103.0}]))
        seen = []
        eyes = types.SimpleNamespace(near=lambda img, court: (seen.append(court), [])[1], far=lambda img, court: [])
        with unittest.mock.patch.multiple(P, count_frames=lambda c: 60, read=lambda *x: iter(range(30)), Eyes=lambda: eyes, mem_ok=lambda: None):
            P.run(a)
        o = json.load(open(a.out)); blind = o['no_camera_frames']
        self.assertEqual(len(seen) + len(blind), 30); self.assertNotIn(None, seen); self.assertEqual(o['court_accuracy'], 'exact')
        t = [f['film_t'] for f in o['frames'] if f['n'] in blind]; self.assertGreater(min(t), 99.8); self.assertLess(max(t), 100.7)

    def test_an_old_file_is_as_before(self):
        """The court.json of IMG_7826 of 20 December 2026, and the numbers that commit 7112d17 made of it."""
        old = {'H': [[29270.47831947, 33365.53581393, -146099.09453499], [140.74560197, 18835.88501649, 50848.50359984], [-0.22372929, 34.55804352, 1.0]],
               'camera': {'f': 853.2, 'C': [4.972, -0.006, 1.75], 'ypr': [-0.372, -0.337, 0.51], 'k1': -0.00031, 'size': [1920, 1080]}, 'confidence': 0.71}
        c = P.Court(old); self.assertIs(c.at(99999.0), c); self.assertIsNone(c.accuracy)
        same = lambda got, want: self.assertLess(np.abs(np.asarray(got) - want).max(), 1e-9)       # the last bits belong to the machine
        same(c.floor([[1920, 1384], [900, 1500]]), [[4.92212021613146, 10.163146802255392], [0.6813347631935237, 7.103095770478713]])
        same(c.net_y(1500.0), 1231.1014252318205); same(c.at_height([1700, 1400], 0.48), [4.0427027811018235, 6.943661964442676])


if __name__ == '__main__':
    unittest.main()
