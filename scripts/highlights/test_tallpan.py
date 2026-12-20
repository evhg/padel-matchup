"""Tests of tallpan.py and tallpan_render.py on made-up input (no picture of a real place, no ffmpeg).

python test_tallpan.py
"""
import argparse, inspect, json, math, os, sys, tempfile, unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tallpan as tp            # noqa: E402
import tallpan_render as tr     # noqa: E402

FPS = tp.FPS
W = tp.W_B


def tracks(dur, place, n_step=2):
    """Made-up player_tracks output. place(p, t) -> (state, box or None)."""
    N = int(dur * FPS); frames = []
    for n in range(0, N, n_step):
        t = n / FPS; pl = {}
        for p in '1234':
            st, b = place(p, t)
            pl[p] = {'state': st} if b is None else {'state': st, 'box': list(b)}
        frames.append({'n': n, 't': round(t, 3), 'players': pl})
    return {'n_frames_in': N, 'step': n_step, 'frames': frames, 'pair': {'near': [3, 4], 'far': [1, 2]}}


def standard(p, t):
    """Far players in the middle, near players at the two sides (as in the film)."""
    return {'1': ('seen', (2200, 1100, 2280, 1300)), '2': ('seen', (1600, 1100, 1680, 1300)),
            '3': ('seen', (3000, 1100, 3500, 2100)), '4': ('seen', (300, 1100, 800, 2100))}[p]


def entry(server=2, serve_t=2.0, dead_t=17.0):
    """A points-file entry; film time = clip time + 100."""
    return {'point': 'test', 'film_offset_s': 100.0, 'serve_t': 100.0 + serve_t, 'dead_t': 100.0 + dead_t, 'server': server}


def hit(t, p, state='sure', alt=None, end='near'):
    return {'t_clip': t, 'player': p, 'state': state, 'alt': alt, 'end': end, 'why': 'test'}


def run(Tj, hits, preset='calm', over=None, e=None, width=W):
    T = tp.Tracks(Tj)
    return T, tp.plan(T, {'hits': hits}, e or entry(), preset, over, width)


def inside(b, x, w):
    return b[0] >= x - 1e-6 and b[2] <= x + w + 1e-6


def mj_path(n, moves, x0):
    """A made-up path: moves = [(start s, duration s, dx)]."""
    t = np.arange(n) / FPS; x = np.full(n, float(x0)); cur = float(x0)
    for s, T, d in moves:
        sel = t >= s
        x[sel] = cur + d * tp.mj((t[sel] - s) / T); cur += d
    return x


class Limits(unittest.TestCase):
    def test_limits_hold_on_random_input(self):
        rng = np.random.default_rng(1)
        for trial in range(24):
            boxes = {p: rng.uniform(0, 3500) for p in '1234'}
            wid = {p: rng.uniform(40, 900) for p in '1234'}
            drift = {p: rng.uniform(-300, 300) for p in '1234'}
            def place(p, t, boxes=boxes, wid=wid, drift=drift):
                x0 = float(np.clip(boxes[p] + drift[p] * math.sin(t), -100, 3800))
                st = 'seen' if rng.random() > 0.1 else rng.choice(['partly', 'unsure', 'gap', 'out'])
                return st, (x0, 1000, x0 + wid[p], 1400)
            Tj = tracks(20, place)
            hs = [hit(float(t), int(rng.integers(1, 5)), str(rng.choice(['sure', 'unsure'])), int(rng.integers(1, 5)))
                  for t in np.sort(rng.uniform(0, 20, int(rng.integers(3, 25))))]
            preset = ['calm', 'follow'][trial % 2]; width = [tp.W_B, tp.W_C][(trial // 2) % 2]
            over = None
            if trial % 3 == 2:
                over = {'VMAX': float(rng.uniform(50, 3000)), 'AMAX': float(rng.uniform(50, 4000)), 'TURN_GAP': float(rng.uniform(0, 5)),
                        'DEAD': float(rng.uniform(0, 300))}
            T, PL = run(Tj, hs, preset, over=over, e=entry(server=int(rng.integers(1, 5))), width=width)
            P = dict(tp.PRESETS[preset]); P.update(over or {})
            x = np.array(PL['x'])
            self.assertTrue(np.isfinite(x).all())
            self.assertTrue((x >= 0).all() and (x <= tp.W4 - width).all())
            for m in PL['moves']:
                self.assertGreaterEqual(abs(m['x1'] - m['x0']), P['DEAD'] - 1e-6)
            self.assertTrue(tp.limits_ok(PL), PL['check'])
            json.dumps(PL, allow_nan=False)

    def test_no_movement_at_zero_speed(self):
        Tj = tracks(20, standard)
        _, PL = run(Tj, [hit(4, 4), hit(6, 1, end='far'), hit(8, 3)], 'follow', over={'VMAX': 0.0})
        self.assertEqual(len(set(PL['x'])), 1)

    def test_follow_goes_to_a_sure_near_hitter(self):
        Tj = tracks(20, standard)
        _, PL = run(Tj, [hit(5, 4)], 'follow', e=entry(server=1))   # the server's place keeps the window right of player 4
        n = round(5 * FPS)
        self.assertLessEqual(PL['x'][n], 300.0 + 1e-6)   # player 4's box starts at 300
        self.assertTrue(PL['moves'] and PL['moves'][0]['holds'][0]['players'] == [4])

    def test_plan_covers_only_the_point(self):
        Tj = tracks(30, standard)
        _, PL = run(Tj, [hit(1.0, 4), hit(9, 4), hit(25, 3)], 'follow', e=entry(server=1, serve_t=6.0, dead_t=12.0))
        self.assertEqual(PL['frame0'], round(4.0 * FPS))
        self.assertEqual(PL['frame0'] + PL['n_frames'] - 1, round(14.5 * FPS))
        self.assertEqual([e['t'] for e in PL['events']], [9.0])   # the hits at 1 s and 25 s are outside the point


class WholeTurns(unittest.TestCase):
    """Blocker 5: every turn's gap is measured from the moves, also when there is one turn."""
    def test_whip_pan_fails_the_turn_gap(self):
        x = mj_path(300, [(2.0, 0.5, 200.0), (2.6, 0.5, -200.0)], 800.0)
        c = tp.calm_numbers(x)
        self.assertEqual(c['turns'], 1)
        self.assertAlmostEqual(c['min_turn_gap_s'], 0.6, delta=0.07)
        self.assertFalse(tp.check_limits(x, tp.PRESETS['calm'])['turn_gap_ok'])
        self.assertFalse(tp.check_limits(x, tp.PRESETS['follow'])['turn_gap_ok'])

    def test_a_legal_move_of_exactly_the_dead_band_passes(self):
        P = tp.PRESETS['calm']
        x = np.round(mj_path(300, [(2.0, 3.0, P['DEAD'])], 800.0), tp.X_DEC)
        ck = tp.check_limits(x, P)
        self.assertTrue(ck['dead_band_ok'], ck); self.assertEqual(ck['moves'], 1)
        x = np.round(mj_path(300, [(2.0, 3.0, P['DEAD'] - 5)], 800.0), tp.X_DEC)
        self.assertFalse(tp.check_limits(x, P)['dead_band_ok'])

    def test_the_speed_slack_is_relative(self):
        P = dict(tp.PRESETS['calm'], VMAX=50.0, AMAX=1e9)
        d = 100.0; T = tp.MJ_V * d / 50.0   # peak speed exactly 50 px/s
        self.assertTrue(tp.check_limits(np.round(mj_path(400, [(1.0, T, d)], 500.0), 3), P)['speed_ok'])
        self.assertFalse(tp.check_limits(np.round(mj_path(400, [(1.0, T / 1.05, d)], 500.0), 3), P)['speed_ok'])


class Evidence(unittest.TestCase):
    def test_the_planner_reads_no_pose(self):
        """Blocker 2: the override of an unsure hit by a 'clear swing' is gone; the planner has no pose input."""
        self.assertNotIn('pose', inspect.signature(tp.plan).parameters)
        self.assertFalse(hasattr(tp, 'wrist_speed') or hasattr(tp, 'peak'))

    def test_unsure_hit_never_moves_the_window(self):
        Tj = tracks(20, standard)
        hs = [hit(t, 3 if k % 2 else 4, 'unsure', alt=4 if k % 2 else 3) for k, t in enumerate(np.arange(4, 17, 1.3))]
        for preset in ('calm', 'follow'):
            _, PL = run(Tj, hs, preset)
            self.assertEqual(PL['moves'], [])
            self.assertEqual(len(set(PL['x'])), 1)
            self.assertTrue(all('unsure' in s['why'] for s in PL['skipped']))

    def test_no_move_in_progress_during_the_flight_to_an_unsure_hit(self):
        Tj = tracks(20, standard)
        hs = [hit(9.0, 4), hit(6.0, 3, 'unsure', alt=4)]
        _, PL = run(Tj, hs, 'follow', e=entry(server=1))
        for m in PL['moves']:
            self.assertFalse(m['t0'] < 6.0 + tp.STILL_S and m['t1'] > 6.0 - tp.FLIGHT_MAX, m)

    def test_still_span_uses_raw_times(self):
        """Blocker 3: an unsure hit at 5.9996 s (6.000 when rounded) keeps its whole flight still."""
        Tj = tracks(20, standard)
        hs = [hit(3.0, 4), hit(5.9996, 3, 'unsure', alt=4), hit(6.5, 3)]
        for preset in ('follow', 'calm'):
            _, PL = run(Tj, hs, preset, e=entry(server=4))
            for m in PL['moves']:
                self.assertFalse(m['t0'] < 5.9996 + tp.STILL_S and m['t1'] > 3.0, (preset, m))

    def test_unknown_place_gives_no_target(self):
        for state in ('unsure', 'gap', 'out'):
            def place(p, t, state=state):
                return (state, (300, 1100, 800, 2100) if state == 'unsure' else None) if p == '4' else standard(p, t)
            Tj = tracks(20, place)
            _, PL = run(Tj, [hit(5, 4), hit(9, 4), hit(13, 4)], 'follow')
            self.assertEqual(PL['moves'], [], state)
            self.assertTrue(all(state in s['why'] for s in PL['skipped']), PL['skipped'])

    def test_partners_close_together_are_held_both(self):
        def place(p, t):
            if p == '1': return 'seen', (2600, 1100, 2680, 1300)
            if p == '2': return 'seen', (2900, 1100, 2980, 1300)
            return standard(p, t)
        Tj = tracks(20, place)
        _, PL = run(Tj, [hit(6.0, 1, 'unsure', alt=2, end='far')], 'follow', e=entry(server=4))
        self.assertTrue(PL['moves'])
        self.assertEqual(sorted(PL['moves'][0]['holds'][0]['players']), [1, 2])


class GridGap(unittest.TestCase):
    """Blocker 1: an interval narrower than the grid is still found, and serve.held says what the path does."""
    def test_server_box_1771_to_1780_wide_is_held(self):
        rng = np.random.default_rng(5)
        cases = [(31.5, 1811.5)] + [(float(a), float(a) + float(wd)) for a, wd in zip(rng.uniform(0, 2000, 12), rng.uniform(1771, 1780, 12))]
        for (a, b) in cases:
            def place(p, t, a=a, b=b):
                return ('seen', (a, 1000, b, 2100)) if p == '2' else standard(p, t)
            Tj = tracks(12, place)
            for preset in ('calm', 'follow'):
                T, PL = run(Tj, [hit(6.0, 3)], preset, e=entry(server=2, dead_t=8.0))
                self.assertEqual(PL['serve']['held'], 'full', (a, b, PL['serve']))
                n_end = round((2.0 + tp.SERVE_POST) * FPS)
                for n in range(0, n_end):
                    self.assertTrue(inside((a, 0, b), PL['x'][n], W), (a, b, PL['x'][n]))

    def test_server_too_wide_is_reported(self):
        def place(p, t):
            return ('seen', (500, 1000, 2400, 2100)) if p == '2' else standard(p, t)
        _, PL = run(tracks(12, place), [], 'calm', e=entry(server=2, dead_t=8.0))
        self.assertFalse(PL['serve']['held'] == 'full', PL['serve'])

    def test_target_in_a_narrow_interval_is_held(self):
        def place(p, t):   # player 3: 1780 px wide, so the window has one place for it: x = 985.5 (not on the grid)
            return ('seen', (1015.5, 1000, 2795.5, 2100)) if p == '3' else standard(p, t)
        T, PL = run(tracks(12, place), [hit(6.0, 3)], 'follow', e=entry(server=1, dead_t=8.0))
        ev = PL['events'][0]
        self.assertEqual(ev['held'], 'full', PL['events'])
        self.assertTrue(inside((1015.5, 0, 2795.5), PL['x'][round(6.0 * FPS)], W))


class WrongWay(unittest.TestCase):
    """Blocker 4: with perfect input (the hits are the truth, all sure) the plan makes no wrong-way move."""
    def perfect(self, Tj, truth, preset, server, width=W):
        T, PL = run(Tj, [dict(h, state='sure') for h in truth], preset, e=entry(server=server), width=width)
        tr_ = {'hits': [{'t_clip': h['t_clip'], 'player': h['player'], 'end': 'near'} for h in truth]}
        return tp.measure_clip(PL, T, tr_), PL

    def test_move_past_a_wide_target_does_not_leave_it_behind(self):
        def place(p, t):
            if p == '2': return 'seen', (1000, 1000, 2300, 2100)
            return standard(p, t)
        Tj = tracks(14, place)
        truth = [{'t_clip': 7.0, 'player': 2}, {'t_clip': 7.6, 'player': 3}, {'t_clip': 8.6, 'player': 3}]
        for preset in ('follow', 'calm'):
            m, PL = self.perfect(Tj, truth, preset, server=4)
            self.assertEqual(m['wrong_way'], 0, (preset, m['wrong_way_moves'], PL['moves']))

    def test_random_perfect_input_has_no_wrong_way_move(self):
        rng = np.random.default_rng(11); total_moves = 0
        for trial in range(30):
            c = {p: rng.uniform(100, 3500) for p in '1234'}; wid = {p: rng.uniform(60, 1300) for p in '1234'}
            amp = {p: rng.uniform(0, 400) for p in '1234'}; ph = {p: rng.uniform(0, 6) for p in '1234'}
            def place(p, t, c=c, wid=wid, amp=amp, ph=ph):
                x0 = float(np.clip(c[p] + amp[p] * math.sin(0.4 * t + ph[p]), 0, 3800 - wid[p]))
                return 'seen', (x0, 1000, x0 + wid[p], 2000)
            Tj = tracks(20, place)
            ts = np.sort(rng.uniform(2.6, 18.5, int(rng.integers(4, 14))))
            truth = [{'t_clip': float(t), 'player': int(rng.integers(1, 5))} for t in ts]
            preset = ['follow', 'calm'][trial % 2]
            m, PL = self.perfect(Tj, truth, preset, server=int(rng.integers(1, 5)), width=[tp.W_B, tp.W_C][trial % 3 == 0])
            total_moves += len(PL['moves'])
            self.assertEqual(m['wrong_way'], 0, (trial, m['wrong_way_moves'], PL['moves']))
        self.assertGreater(total_moves, 20)   # the test is not empty: the plans do move


class Serve(unittest.TestCase):
    def test_server_inside_from_the_first_frame_until_after_the_serve(self):
        rng = np.random.default_rng(7)
        for trial in range(16):
            sx = float(rng.uniform(0, 3300)); sw = float(rng.uniform(60, 500)); server = int(rng.integers(1, 5))
            def place(p, t, sx=sx, sw=sw, server=server):
                if p == str(server): return 'seen', (sx + 30 * math.sin(t), 1100, sx + sw + 30 * math.sin(t), 1500)
                return standard(p, t)
            Tj = tracks(15, place)
            hs = [hit(float(t), int(rng.integers(1, 5))) for t in np.arange(2.8, 14, 1.2)]
            for preset in ('calm', 'follow'):
                T, PL = run(Tj, hs, preset, e=entry(server=server, dead_t=12.0))
                x = np.array(PL['x']); n_end = int((2.0 + tp.SERVE_POST) * FPS)
                self.assertEqual(len(set(x[:n_end + 1])), 1, 'no move before the end of the serve')
                self.assertEqual(PL['serve']['held'], 'full')
                for n in range(0, n_end, 2):
                    st, b = T.at(str(server), n / FPS)
                    self.assertTrue(inside(b, x[n], W))


class BadInput(unittest.TestCase):
    """Blocker 8: a clear error, never a non-finite number in the output."""
    def test_non_finite_input_cannot_reach_the_output(self):
        def place(p, t):
            if p == '3' and int(t * 10) % 3 == 0: return 'seen', (float('nan'), 1100, 3500, 2100)
            if p == '4' and int(t * 10) % 4 == 0: return 'seen', (300, 1100, float('inf'), 2100)
            return standard(p, t)
        Tj = tracks(15, place)
        Tj['frames'][5]['t'] = float('nan')
        hs = [hit(float('nan'), 3), hit(float('inf'), 4), hit(5.0, 4), hit(7.0, 3), {'t_clip': 'x', 'player': 1}, None,
              hit(9.0, 'nan'), hit(11.0, 3, 'unsure', alt=None)]
        for preset in ('calm', 'follow'):
            _, PL = run(Tj, hs, preset, e=entry(dead_t=12.0))
            self.assertTrue(np.isfinite(PL['x']).all())
            json.dumps(PL, allow_nan=False)
        with self.assertRaises(ValueError):
            run(Tj, [], 'calm', e=dict(entry(), serve_t=float('nan')))

    def test_bad_limits_and_weights_are_refused(self):
        Tj = tracks(12, standard)
        for k, v in (('VMAX', float('nan')), ('AMAX', -1.0), ('TURN_GAP', float('inf')), ('T_EASY', float('inf')),
                     ('DEAD', float('nan')), ('LAMBDA', float('inf')), ('C_MOVE', -0.1), ('C_TURN', float('nan')), ('LAMBDA', 'x')):
            with self.assertRaises(ValueError, msg=(k, v)):
                run(Tj, [hit(5, 4)], 'calm', over={k: v}, e=entry(dead_t=8.0))
        with self.assertRaises(ValueError):
            run(Tj, [hit(5, 4)], 'calm', e=entry(dead_t=8.0), width=0)
        _, PL = run(Tj, [hit(5, 4)], 'calm', over={'VMAX': float('inf'), 'AMAX': float('inf')}, e=entry(dead_t=8.0))
        json.dumps(PL, allow_nan=False)

    def test_oracle_without_truth_and_empty_paths(self):
        T = tp.Tracks(tracks(12, standard))
        with self.assertRaises(ValueError):
            tp.baseline('oracle', T, entry(dead_t=8.0), None)
        with self.assertRaises(ValueError):
            tp.measure_clip({'w': W, 'x': []}, T, {'hits': []})
        with self.assertRaises(ValueError):
            tr.xs_for({'w': W, 'x': []}, 'B')
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'plan.json')
            with open(p, 'w') as fh: json.dump({'w': W, 'x': []}, fh)
            with self.assertRaises(ValueError):
                tr.render(argparse.Namespace(plan=p, clip='none.mp4', layout='B', out=os.path.join(d, 'o.mp4')))


class Measure(unittest.TestCase):
    def test_hold_and_wrong_way(self):
        Tj = tracks(10, standard); T = tp.Tracks(Tj)
        N = Tj['n_frames_in']; t = np.arange(N) / FPS
        x = mj_path(N, [(3.0, 1.0, 500.0)], 1000.0)   # a move to the right (away from player 4)
        truth = {'hits': [{'t_clip': 2.0, 'player': 1, 'end': 'far', 'kind': 'serve'},
                          {'t_clip': 5.0, 'player': 4, 'end': 'near'},
                          {'t_clip': 7.0, 'player': 2, 'end': 'far'}]}
        m = tp.measure_clip({'w': W, 'x': x.tolist()}, T, truth)
        h = tp.hold_summary(m['rows'])
        self.assertEqual((h['serve']['full'], h['near']['full'], h['far']['full']), (1, 0, 1))
        self.assertEqual(m['wrong_way'], 1)
        self.assertEqual(m['calm']['moves'], 1)

    def test_wrong_way_to_the_left(self):
        Tj = tracks(10, standard); T = tp.Tracks(Tj); N = Tj['n_frames_in']
        x = mj_path(N, [(3.0, 1.0, -500.0)], 1500.0)   # a move to the left, away from player 3
        m = tp.measure_clip({'w': W, 'x': x.tolist()}, T, {'hits': [{'t_clip': 5.0, 'player': 3, 'end': 'near'}]})
        self.assertEqual(m['wrong_way'], 1)
        x = mj_path(N, [(3.0, 1.0, 500.0)], 1000.0)    # to the right, toward player 3: not wrong
        m = tp.measure_clip({'w': W, 'x': x.tolist()}, T, {'hits': [{'t_clip': 5.0, 'player': 3, 'end': 'near'}]})
        self.assertEqual(m['wrong_way'], 0)

    def test_hold_tolerance_is_half_a_pixel(self):
        Tj = tracks(10, standard); T = tp.Tracks(Tj); N = Tj['n_frames_in']
        for x0, held in ((1660.0, True), (1659.6, True), (1659.0, False), (1655.0, False)):   # player 3 ends at 3500 = 1660 + 1840
            m = tp.measure_clip({'w': W, 'x': [x0] * N}, T, {'hits': [{'t_clip': 5.0, 'player': 3, 'end': 'near'}]})
            self.assertEqual(m['rows'][0]['full'], held, x0)

    def test_hold_is_over_the_stroke(self):
        """Blocker 6: a window that holds the hitter at the hit but leaves him during the stroke does not count."""
        Tj = tracks(10, standard); T = tp.Tracks(Tj); N = Tj['n_frames_in']
        x = np.full(N, 0.0); x[round(5.1 * FPS):] = 600.0   # player 4 (300-800) held until 5.1 s, then out
        m = tp.measure_clip({'w': W, 'x': x.tolist()}, T, {'hits': [{'t_clip': 5.0, 'player': 4, 'end': 'near'}]})
        r = m['rows'][0]
        self.assertTrue(r['full_at_hit']); self.assertFalse(r['full'])
        x = np.full(N, 1700.0); x[:round(2.3 * FPS)] = 0.0    # the server (player 4) is out 0.2 s after the serve
        m = tp.measure_clip({'w': W, 'x': x.tolist()}, T, {'hits': [{'t_clip': 2.0, 'player': 4, 'end': 'near', 'kind': 'serve'}]})
        self.assertTrue(m['rows'][0]['full_at_hit']); self.assertFalse(m['rows'][0]['full'])

    def test_unmeasured_hit_is_not_held(self):
        Tj = tracks(10, lambda p, t: ('out', None) if p == '3' else standard(p, t)); T = tp.Tracks(Tj)
        m = tp.measure_clip({'w': W, 'x': [2000.0] * Tj['n_frames_in']}, T, {'hits': [{'t_clip': 5.0, 'player': 3, 'end': 'near'}]})
        h = tp.hold_summary(m['rows'])['near']
        self.assertEqual((h['n'], h['measured'], h['full']), (1, 0, 0))

    def test_table_has_the_unmeasured_wrong_way_column(self):
        self.assertIn('wrong way not measured', tp.TABLE_HEAD)


class Round3(unittest.TestCase):
    """The blockers of the second review."""
    def test_serve_not_measured_is_never_full(self):
        """Blocker 3: a server seen only at 0.0-0.15 s and unsure at the serve is `not measured`, never `full`."""
        def place(p, t):
            if p == '2': return ('seen', (2600, 1000, 2700, 1300)) if t <= 0.15 else ('unsure', (2600, 1000, 2700, 1300))
            return standard(p, t)
        _, PL = run(tracks(12, place), [hit(5.0, 3)], 'calm', e=entry(server=2, dead_t=8.0))
        self.assertTrue(PL['serve']['held'].startswith('not measured'), PL['serve'])
        def place2(p, t):   # known at the serve, but a gap in the serve span
            if p == '2': return ('gap', None) if 0.5 < t < 1.0 else ('seen', (2600, 1000, 2700, 1300))
            return standard(p, t)
        _, PL = run(tracks(12, place2), [hit(5.0, 3)], 'calm', e=entry(server=2, dead_t=8.0))
        self.assertTrue(PL['serve']['held'].startswith('not measured'), PL['serve'])

    def test_a_span_with_an_unknown_frame_is_not_held(self):
        """Blocker 4: a hitter seen on one frame of the stroke is not held; the summary counts the span apart."""
        def place(p, t):
            if p == '4': return ('seen', (300, 1100, 800, 2100)) if abs(t - 5.0) < 0.05 else ('unsure', (300, 1100, 800, 2100))
            return standard(p, t)
        Tj = tracks(10, place); T = tp.Tracks(Tj)
        m = tp.measure_clip({'w': W, 'x': [0.0] * Tj['n_frames_in']}, T, {'hits': [{'t_clip': 5.0, 'player': 4, 'end': 'near'},
                                                                                  {'t_clip': 2.0, 'player': 4, 'end': 'near', 'kind': 'serve'}]})
        r = [q for q in m['rows'] if not q['serve']][0]
        self.assertTrue(r['measured'] and r['full_at_hit']); self.assertFalse(r['full']); self.assertFalse(r['span_measured'])
        h = tp.hold_summary(m['rows'])
        self.assertEqual((h['all']['full'], h['all']['span_not_measured']), (0, 1))

    def test_no_wrong_way_at_a_frame_boundary(self):
        """Blocker 5: a hit between a frame and the start of a move in the same frame is still the next target."""
        def place(p, t):
            return {'1': ('seen', (3600, 1100, 3800, 1300)), '2': ('seen', (1600, 1100, 1680, 1300)),
                    '3': ('seen', (2000, 1100, 2400, 2100)), '4': ('seen', (300, 1100, 800, 2100))}[p]
        Tj = tracks(20, place); moved = 0
        for n in range(300, 312, 2):
            s_ = (n + 0.6) / FPS; ti = (n + 0.3) / FPS; tk = s_ + 1.2   # the move would start at s_, in frame n
            truth = [(s_ - tp.POST, 3), (ti, 4), (tk, 1), (tk + 1.2, 1), (tk + 2.4, 1)]
            T, PL = run(Tj, [hit(t, p) for t, p in truth], 'follow', e=entry(server=3, dead_t=18.0))
            m = tp.measure_clip(PL, T, {'hits': [{'t_clip': t, 'player': p, 'end': 'near'} for t, p in truth]})
            self.assertEqual(m['wrong_way'], 0, (n, m['wrong_way_moves'], PL['moves']))
            moved += len(PL['moves'])
        self.assertGreater(moved, 0)

    def test_still_over_a_long_lob_to_an_unsure_hit(self):
        """Blocker 6: a 3.8 s lob to an unsure hit keeps the window still over the whole flight."""
        def place(p, t):   # the near players 1500 px apart: a short move would hold player 3
            return {'3': ('seen', (2300, 1100, 2700, 2100)), '4': ('seen', (800, 1100, 1200, 2100))}.get(p) or standard(p, t)
        Tj = tracks(20, place)
        hs = [hit(4.0, 4), hit(7.8, 3, 'unsure', alt=4), hit(8.6, 3), hit(9.6, 3)]
        for preset in ('follow', 'calm'):
            _, PL = run(Tj, hs, preset, e=entry(server=4))
            for m in PL['moves']:
                self.assertFalse(m['t0'] < 7.8 + tp.STILL_S and m['t1'] > 4.0, (preset, m))

    def test_bad_alt_gives_no_target(self):
        """Blocker 7: alt = the player, alt = an opponent, or a partner not known on every frame: no target."""
        def close(p, t):
            if p == '1': return 'seen', (2600, 1100, 2680, 1300)
            if p == '2': return 'seen', (2900, 1100, 2980, 1300)
            return standard(p, t)
        def flaky(p, t):
            if p == '2': return ('seen', (2900, 1100, 2980, 1300)) if abs(t - 6.0) < 0.05 else ('unsure', (2900, 1100, 2980, 1300))
            return close(p, t)
        for place, alt in ((close, 1), (close, 3), (close, 4), (flaky, 2)):
            _, PL = run(tracks(20, place), [hit(6.0, 1, 'unsure', alt=alt, end='far')], 'follow', e=entry(server=4))
            self.assertEqual(PL['moves'], [], (alt, PL['moves'])); self.assertEqual(PL['events'], [])
        Tj = tracks(20, close); del Tj['pair']   # no pair in the tracks file: no target
        _, PL = run(Tj, [hit(6.0, 1, 'unsure', alt=2, end='far')], 'follow', e=entry(server=4))
        self.assertEqual(PL['events'], [])

    def test_no_move_before_the_end_of_the_serve(self):
        """A calm move that starts right at serve + SERVE_POST: x is still on every frame up to that time, and
        still_before_serve_end says so (it looks at the frames up to the floor of that time)."""
        def place(p, t):
            return {'3': ('seen', (2300, 1100, 2700, 2100)), '4': ('seen', (800, 1100, 1200, 2100))}.get(p) or standard(p, t)
        rng = np.random.default_rng(4); moved = 0
        for trial in range(12):
            st = float(rng.uniform(2.0, 3.0))
            hs = [hit(st + 2.8, 3), hit(st + 4.0, 3), hit(st + 5.2, 3)]   # 2.0 s free for the move: it starts at serve + 0.5
            _, PL = run(tracks(20, place), hs, 'calm', e=entry(server=4, serve_t=st, dead_t=st + 7))
            n_end = int(math.floor((st + tp.SERVE_POST) * FPS + 1e-9)) - PL['frame0']
            self.assertEqual(len(set(PL['x'][:n_end + 1])), 1, (st, PL['moves']))
            self.assertTrue(PL['serve']['still_before_serve_end'], (st, PL['moves']))
            moved += any(abs(m['t0'] - (st + tp.SERVE_POST)) < 1e-3 for m in PL['moves'])
        self.assertGreater(moved, 3)

    def test_a_move_keeps_a_target_it_passes_as_a_stay_would(self):
        """(a): a move that passes over a target makes it no worse than a stay (without the rule, the move to the hits
        at 7.64 s and 7.93 s keeps only the middle 60% of player 3 at 3.4 s)."""
        hs = [hit(3.4, 3), hit(4.15, 2, end='far'), hit(5.39, 2, end='far'), hit(7.64, 1, end='far'), hit(7.93, 2, end='far')]
        _, PL = run(tracks(12, standard), hs, 'calm', e=entry(server=3, dead_t=10.0))
        ev = [e for e in PL['events'] if abs(e['t'] - 3.4) < 1e-6][0]
        self.assertEqual(ev['held'], 'full', (PL['moves'], PL['events']))


# ---------- the video check on made-up frames ----------

def smooth_noise(rng, h, w, sigma=2.0):
    import cv2
    a = rng.uniform(0, 255, (h, w)).astype(np.float32)
    a = cv2.GaussianBlur(a, (0, 0), sigma)
    return (a - a.mean()) / a.std() * 40 + 128


class VideoCheck(unittest.TestCase):
    """check() on made-up strip frames and places; the planted faults must fail."""
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(2)
        cls.w = W; cls.sw = tr.SMALL_W
        cls.scene = smooth_noise(rng, 60, int(tp.W4 * cls.sw / W) + 20)   # the back wall at the scale of the strip
        cls.ref = smooth_noise(rng, tr.REF_H, tr.REF_W, 1.5)              # the whole frame at 1080x608
        n = 240
        cls.xs = mj_path(n, [(1.0, 3.0, 900.0), (5.0, 2.0, -300.0)], 400.0)

    def frames(self, xs, gain=None):
        """Strip frames of the window at xs: the scene shifted by the Fourier shift theorem (exact sub-pixel), then cut."""
        F = np.fft.fft(self.scene, axis=1); fx = np.fft.fftfreq(self.scene.shape[1]); out = []
        for q, x in enumerate(xs):
            off = x * self.sw / self.w
            f = np.real(np.fft.ifft(F * np.exp(2j * np.pi * fx * off), axis=1))[:, :self.sw].astype(np.float32)
            out.append(f if gain is None else f * gain[q])
        return out

    def pan(self, x, cut_w=None, dy=0.0):
        """The pan picture of a window at x (cut_w 4K columns wide, scaled to 1080 px), from the made-up whole frame."""
        import cv2
        s = tr.REF_W / tp.W4; cw = self.w if cut_w is None else cut_w
        M = np.float32([[s * cw / 1080, 0, s * x], [0, s * tp.H4 / 1268, dy]])
        return cv2.warpAffine(self.ref, M, (1080, 1268), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)

    def places(self, xs, idx, cut_w=None, dy=0.0, gain=None):
        return {int(i): tr.place_of(self.ref * (1 if gain is None else gain[i]), self.pan(xs[i], cut_w, dy) * (1 if gain is None else gain[i]), self.w)
                for i in idx}

    def check(self, xs_video, places=None, plan=None, fr=None):
        plan = self.xs if plan is None else plan
        fr = self.frames(xs_video) if fr is None else fr
        rep = tr.analyse(fr, plan, self.w, None, self.places(xs_video, tr.place_targets(fr)) if places is None else places)
        json.dumps(rep, allow_nan=False)
        return rep

    def right_places(self, fr=None):
        return self.places(self.xs, tr.place_targets(self.frames(self.xs) if fr is None else fr))

    def test_the_right_video_passes(self):
        rep = self.check(self.xs)
        self.assertTrue(rep['pass'], rep['fail'])
        self.assertLess(rep['rms_diff_px'], 0.5)
        for p in rep['places']: self.assertLess(abs(p['video_x'] - p['plan_x']), 4.0); self.assertLess(abs(p['half_err_px']), 2.0)

    def test_a_constant_offset_fails(self):
        rep = self.check(self.xs + 500)
        self.assertFalse(rep['pass']); self.assertTrue(any('planned place' in f for f in rep['fail']), rep['fail'])

    def test_a_slow_pan_fails(self):
        slow = self.xs[0] + 0.1 * (self.xs - self.xs[0])
        rep = self.check(slow, places=self.right_places())   # the places of the right video: only the motion can fail
        self.assertFalse(rep['pass']); self.assertTrue(any('summed path' in f for f in rep['fail']), rep['fail'])

    def test_a_jolt_fails(self):
        v = self.xs.copy(); v[150:] += 6.0
        rep = self.check(v, places=self.right_places())
        self.assertFalse(rep['pass']); self.assertEqual(rep['n_jolts'], 1)

    def test_an_rms_over_the_limit_fails(self):
        v = self.xs + np.where(np.arange(len(self.xs)) % 2, 0.99, -0.99)   # each step 1.98 px off: RMS 2.04 over the limit, every frame under the jolt limit (deterministic: fixed seeds)
        rep = self.check(v, places=self.right_places())
        self.assertFalse(rep['pass']); self.assertTrue(any('RMS' in f for f in rep['fail']), rep['fail'])
        self.assertEqual(rep['n_jolts'], 0)

    def test_a_lag_fails(self):
        v = np.r_[[self.xs[0]] * 2, self.xs[:-2]]   # the video two frames late
        rep = self.check(v, places=self.right_places())
        self.assertFalse(rep['pass']); self.assertTrue(any('lags' in f for f in rep['fail']), rep['fail'])

    def test_a_black_video_fails(self):
        fr = self.frames(self.xs)
        for i in range(int(0.1 * len(fr)), len(fr)): fr[i] = np.zeros_like(fr[i])
        rep = tr.analyse(fr, self.xs, self.w, None, self.right_places())
        self.assertFalse(rep['pass']); json.dumps(rep, allow_nan=False)

    def test_blank_frames_only_in_the_fades(self):
        fr = self.frames(self.xs); n = len(fr)
        fr[0] = np.zeros_like(fr[0]); fr[-1] = np.zeros_like(fr[-1])
        ok = np.zeros(n, bool); ok[:tr.FADE_N] = True; ok[-tr.FADE_N:] = True
        pl = self.right_places(fr)
        self.assertTrue(tr.analyse(fr, self.xs, self.w, ok, pl)['pass'])
        fr[100] = np.zeros_like(fr[100])
        rep = tr.analyse(fr, self.xs, self.w, ok, pl)
        self.assertFalse(rep['pass']); self.assertTrue(any('blank frames outside' in f for f in rep['fail']), rep['fail'])

    def fade(self, n):
        g = np.ones(n); g[:7] = np.arange(1, 8) / 8; g[-7:] = np.arange(7, 0, -1) / 8; return g

    def test_the_fades_are_checked(self):
        """Blocker 2: a crop 600 px wrong, with a jolt, inside the fade frames fails; the right fade passes."""
        n = len(self.xs); g = self.fade(n); ok = np.zeros(n, bool); ok[:tr.FADE_N] = True; ok[-tr.FADE_N:] = True
        fr = self.frames(self.xs, g)
        rep = tr.analyse(fr, self.xs, self.w, ok, self.places(self.xs, tr.place_targets(fr), gain=g))
        self.assertTrue(rep['pass'], rep['fail'])
        self.assertTrue(set(range(1, 7)) <= set(rep['fade_frames']))
        for bad in (np.r_[self.xs[:5] + 600, self.xs[5:]], np.r_[self.xs[:-4], self.xs[-4:] - 600]):
            fr = self.frames(bad, g)
            rep = tr.analyse(fr, self.xs, self.w, ok, self.places(bad, tr.place_targets(fr), gain=g))
            self.assertFalse(rep['pass'])
        # the place must be measured at the first and the last visible frames
        fr = self.frames(self.xs, g)
        pl = {i: p for i, p in self.places(self.xs, tr.place_targets(fr), gain=g).items() if 10 < i < n - 10}
        rep = tr.analyse(fr, self.xs, self.w, ok, pl)
        self.assertFalse(rep['pass']); self.assertTrue(any('first visible' in f for f in rep['fail']), rep['fail'])
        self.assertTrue(any('last visible' in f for f in rep['fail']), rep['fail'])

    def test_brightness_steps_outside_the_fades_fail(self):
        g = np.ones(len(self.xs)); g[100:110] = np.linspace(0.5, 0.95, 10)
        fr = self.frames(self.xs, g)
        rep = tr.analyse(fr, self.xs, self.w, None, self.right_places(fr))
        self.assertFalse(rep['pass']); self.assertTrue(any('brightness' in f for f in rep['fail']), rep['fail'])

    def test_a_video_cut_with_another_width_fails(self):
        """Blocker 1: a pan cut 1778 px wide checked against an 1840 plan (and the reverse) fails on the halves."""
        for cut, w in ((tp.W_C, tp.W_B), (tp.W_B, tp.W_C)):
            for x in (300.0, 1000.0, 1900.0):
                p = tr.place_of(self.ref, self.pan(x, cut), w)
                self.assertGreater(abs(p['half_err_px']), tr.HALF_PX, (cut, w, x, p))
        rep = self.check(self.xs, places=self.places(self.xs, tr.place_targets(self.frames(self.xs)), cut_w=tp.W_C))
        self.assertFalse(rep['pass']); self.assertTrue(any('another window width' in f for f in rep['fail']), rep['fail'])

    def test_a_picture_at_another_height_is_not_found(self):
        p = tr.place_of(self.ref, self.pan(800.0, dy=12.0), self.w)
        self.assertIsNone(p['x'], p)
        rep = self.check(self.xs, places=self.places(self.xs, tr.place_targets(self.frames(self.xs)), dy=12.0))
        self.assertFalse(rep['pass'])

    def test_short_and_empty_videos_fail_without_a_crash(self):
        for n in (0, 1, 6):
            rep = tr.analyse(self.frames(self.xs[:n]), self.xs[:max(n, 1)], self.w, None, {})
            self.assertFalse(rep['pass']); json.dumps(rep, allow_nan=False)
        blank = [np.zeros((60, self.sw), np.float32)] * len(self.xs)
        rep = tr.analyse(blank, self.xs, self.w, None, {i: {'x': None, 'score': 0.0} for i in range(5)})
        self.assertFalse(rep['pass']); json.dumps(rep, allow_nan=False)
        rep = tr.analyse(self.frames(self.xs), [], self.w, None, {})
        self.assertFalse(rep['pass'])

    def test_places_must_be_measured(self):
        rep = self.check(self.xs, places={})
        self.assertFalse(rep['pass'])
        low = {i: dict(p, score=0.2) for i, p in self.right_places().items()}
        self.assertFalse(self.check(self.xs, places=low)['pass'])

    def test_place_of_finds_the_window(self):
        for x in (0.0, 333.3, 1000.0, 2000.0):
            p = tr.place_of(self.ref, self.pan(x), self.w)
            self.assertGreater(p['score'], 0.9); self.assertAlmostEqual(p['x'], x, delta=4.0); self.assertLess(abs(p['half_err_px']), 2.0)

    def test_xs_for(self):
        self.assertEqual(tr.xs_for({'w': 1840, 'x': [0.4, 1.6, 1999.6, 2100.0]}, 'B').tolist(), [0, 2, 2000, 2000])
        self.assertEqual(tr.xs_for({'w': 1778, 'x': [10.0, 2061.7, 2100.0]}, 'C').tolist(), [10, 2062, 2062])
        with self.assertRaises(ValueError):
            tr.xs_for({'w': 1840, 'x': [10.0]}, 'C')
        with self.assertRaises(ValueError):
            tr.xs_for({'w': 1840, 'x': [float('nan')]}, 'B')

    def test_check_exits_with_an_error_when_the_video_fails(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'plan.json')
            with open(p, 'w') as fh: json.dump({'w': 1840, 'x': [10.0] * 20}, fh)
            r = subprocess.run([sys.executable, tr.__file__, 'check', os.path.join(d, 'none.mp4'), p, '--layout', 'C'], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('"pass": false', r.stdout)


@unittest.skipUnless(os.path.exists(tr.FF) or tr.shutil.which('ffmpeg'), 'no ffmpeg')
class EndToEnd(unittest.TestCase):
    """render and check with ffmpeg on a made-up 4K clip with no sound (2 s, a still texture; ffmpeg scales it up)."""
    def test_render_and_check_a_clip_with_no_sound(self):
        import cv2, subprocess
        rng = np.random.default_rng(9)
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, 'tex.png'); clip = os.path.join(d, 'clip.mp4')
            cv2.imwrite(img, np.clip(smooth_noise(rng, 540, 960, 1.2), 0, 255).astype(np.uint8))
            tr.wait_free()
            subprocess.run([tr.FF, '-nostdin', '-v', 'error', '-y', '-loop', '1', '-i', img, '-t', '2', '-r', '30000/1001',
                            '-vf', 'scale=3840:2160:flags=bicubic,format=yuv420p', '-c:v', 'h264_videotoolbox', '-b:v', '20M', clip], check=True)
            self.assertFalse(tr.has_audio(clip))
            n = 60; x = mj_path(n, [(0.3, 1.2, 400.0)], 500.0)
            for L, w in (('B', tp.W_B), ('C', tp.W_C)):
                plan = os.path.join(d, f'plan-{L}.json'); out = os.path.join(d, f'{L}.mp4')
                with open(plan, 'w') as fh: json.dump({'w': w, 'frame0': 0, 'clip_frames': n, 'x': np.round(x, 3).tolist()}, fh)
                import contextlib, io
                with contextlib.redirect_stdout(io.StringIO()):
                    tr.render(argparse.Namespace(plan=plan, clip=clip, layout=L, out=out))
                    rep = tr.check(argparse.Namespace(video=out, plan=plan, layout=L, clip=clip, out=None))
                self.assertTrue(rep['pass'], (L, rep['fail']))


class Shift(unittest.TestCase):
    def test_phase_correlation_finds_a_made_up_shift(self):
        rng = np.random.default_rng(3)
        base = rng.uniform(0, 255, (200, 1200)).astype(np.float32)
        from numpy.fft import fft, ifft
        for true in (0.0, 1.0, -3.5, 7.25):
            a = base[:, 300:780]
            fx = np.fft.fftfreq(base.shape[1])
            b_full = np.real(ifft(fft(base, axis=1) * np.exp(-2j * np.pi * fx * true), axis=1)).astype(np.float32)
            b = b_full[:, 300:780]
            self.assertAlmostEqual(tr.tile_shift(a, b), true, delta=0.15)


if __name__ == '__main__':
    unittest.main()
