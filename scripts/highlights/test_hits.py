"""Tests of the hits of a rally (hits.py).

run: ~/kicksmash/venv/bin/python scripts/highlights/test_hits.py      (numpy, scipy, ffmpeg; a few seconds)

Made-up input only: wrists as numbers, clicks in made-up noise, tracks as small dictionaries, a black test video.
No picture and no sound of a real place. The tool must
- read the speed of a swing, and not count one frame of pose noise or a swap of the left and right wrists; read one
  wrist when the other is hidden;
- find the start of a sharp sound in noise to 5 ms, not take a slow rise of the noise or the fade-in for a click, and
  not fail on a sound that is too short or a clip with no sound;
- give each hit the time the sound left the hitter (the sound needs 1 ms for each 0.343 m), the sound in the stroke;
- keep the order of play inside the window of its entry: hits alternate between the ends, a missing hit of the other
  end is put in as unsure; after a gap of PAUSE or more every hit is unsure and the gap is listed;
- give the return of serve to the receiver on the diagonal of the server, but never over a stronger swing of the
  other player and never as sure on a candidate that is not sure;
- name a hitter `sure` only when the player's own swing is seen: a sure stroke of that player, the name proven by the
  tracks over the stroke, the partner seen whole with a peak under V_QUIET and under half of the hitter's; the serve
  only with the server's own swing, both names proven and the partner not swinging; the return-of-serve rule (only
  close after the serve) never makes a hit sure; a sound alone is never sure; else `unsure` with `alt`;
- give a clear error for an entry whose server is not 1 to 4 or not on the stated end;
- make no candidate of a sound over J_LOUD; make no sure hit without sound or with empty tracks;
- measure in two passes (0.15 s, then 0.65 s at the same end, not on `not_hits`): right / late / wrong / missed /
  extra, sure and unsure apart, the extra hits on `not_hits`, the goals.
"""
import contextlib, io, json, os, subprocess, sys, tempfile, types, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hits as H                                             # noqa: E402

FPS = H.FPS
CAM = (5.0, 0.0, 1.75)


def body(n, x=1000.0, y=1000.0, torso=50.0):
    """Keypoints of a standing person (n frames): shoulders, hips, wrists by the hips."""
    k = np.zeros((n, 17, 3)); k[:, :, 2] = 0.9
    k[:, 5, :2] = (x - 15, y); k[:, 6, :2] = (x + 15, y)
    k[:, 11, :2] = (x - 10, y + torso); k[:, 12, :2] = (x + 10, y + torso)
    k[:, 9, :2] = (x - 20, y + torso); k[:, 10, :2] = (x + 20, y + torso)
    return k


class Swing(unittest.TestCase):
    def test_speed_in_torso_lengths(self):
        k = body(40)
        for n in range(40): k[n, 10, 0] += 10 * n     # the right wrist moves 10 px a frame, torso 50 px
        v = H.swing(k, 2)
        self.assertAlmostEqual(v[20], 10 * FPS / 50, places=3)

    def test_one_frame_of_noise_does_not_count(self):
        k = body(40); k[20, 9, :2] += 60               # one frame: the left wrist jumps and comes back
        v = H.swing(k, 2)
        self.assertLess(np.nanmax(v[18:23]), 1e-6)
        self.assertTrue(np.isnan(v[0]) and np.isnan(v[-1]))

    def test_swapped_wrists_do_not_count(self):
        k = body(40); k[25:, [9, 10]] = k[25:, [10, 9]]  # from frame 25 the model names the wrists the other way
        self.assertLess(np.nanmax(H.swing(k, 2)), 1e-6)

    def test_relative_to_the_hips(self):
        k = body(40)
        for n in range(40): k[n, :, 0] += 8 * n         # the whole body runs: no swing against the hips
        self.assertLess(np.nanmax(H.swing(k, 2, rel=True)), 1e-6)
        self.assertGreater(np.nanmax(H.swing(k, 2, rel=False)), 4)

    def test_weak_wrists_are_not_read(self):
        k = body(40); k[:, 9:11, 2] = 0.1
        self.assertTrue(np.isnan(H.swing(k, 2)).all())

    def test_one_hidden_wrist_does_not_drop_the_other(self):
        k = body(40); k[:, 9, 2] = 0.1                 # the left wrist is hidden all the time
        for n in range(40): k[n, 10, 0] += 10 * n
        self.assertAlmostEqual(H.swing(k, 2)[20], 10 * FPS / 50, places=3)


def noise(sec, rng, level=0.01):
    return rng.normal(0, level, (int(sec * H.SR), 2)).astype(np.float32)


def click(x, t, amp=0.3, ms=15, rng=None):
    rng = rng or np.random.default_rng(1)
    a = int(t * H.SR); n = int(ms / 1000 * H.SR)
    x[a:a + n] += (amp * rng.normal(0, 1, (n, 1)) * np.exp(-np.arange(n) / (n / 4))[:, None]).astype(np.float32)


class Sound(unittest.TestCase):
    def test_click_start_to_5_ms(self):
        rng = np.random.default_rng(0); x = noise(3.0, rng)
        for t in (0.8, 1.6, 2.3): click(x, t)
        got = [o[0] for o in H.onsets(*H.onset_series(x), H.J_MIN)]
        self.assertEqual(len(got), 3, got)
        for t, g in zip((0.8, 1.6, 2.3), got): self.assertLess(abs(g - t), 0.005)

    def test_slow_rise_is_no_click(self):
        rng = np.random.default_rng(0); x = noise(3.0, rng)
        ramp = np.clip((np.arange(len(x)) / H.SR - 1.0) / 1.0, 0, 1)[:, None] * 5 + 1   # the noise grows 15 dB in 1 s
        x = (x * ramp).astype(np.float32)
        self.assertEqual(H.onsets(*H.onset_series(x), H.J_MIN), [])

    def test_fade_in_is_no_click(self):
        rng = np.random.default_rng(0); x = noise(2.0, rng); click(x, 0.1); click(x, 1.0)
        got = [o[0] for o in H.onsets(*H.onset_series(x), H.J_MIN)]
        self.assertEqual(len(got), 1, got); self.assertAlmostEqual(got[0], 1.0, delta=0.005)

    def test_too_short_a_sound_gives_no_onset(self):
        for n in (0, 10, 100, 2000):
            self.assertEqual(H.onsets(*H.onset_series(np.zeros((n, 2), np.float32)), H.J_MIN), [])

    def test_clip_without_sound_stream(self):
        with tempfile.TemporaryDirectory() as d:
            f = f'{d}/silent.mp4'
            subprocess.run([H.FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=64x64:d=0.5', '-an', f], check=True)
            self.assertIsNone(H.load_sound(f))

    def test_delay(self):
        self.assertAlmostEqual(H.delay(np.array([5.0, 17.15]), (5.0, 0.0, 1.0)), 0.05, places=4)
        self.assertIsNone(H.delay(np.array([np.nan, 3.0]), (5.0, 0.0, 1.0)))
        self.assertIsNone(H.delay(np.array([5.0, 3.0]), (np.nan, 0.0, 1.0)))


# near 3 (serving, behind the service line) and 4 (at the net); far 1 and 2 in the middle of their half
PLACES = {'1': (3.0, 15.0), '2': (7.0, 15.0), '3': (7.0, 2.0), '4': (3.0, 8.0)}
ENTRY = {'serve_t': 101.0, 'dead_t': 200.0, 'server': 3, 'server_end': 'near', 'film_offset': 100.0}


def tracks(n, places=PLACES, near=(3, 4), far=(1, 2), states=None):
    """A track file: every second frame, each player standing at places[p] (court metres); states {p: f(t)} gives
    the state at clip time t (default seen); `out` and `gap` have no box and no place."""
    fr = []
    for k in range(0, n, 2):
        pl = {}
        for p in '1234':
            st = (states or {}).get(p, lambda t: 'seen')(k / FPS)
            pl[p] = {'state': st} if st in ('out', 'gap') else {'state': st, 'box': [0, 0, 10, 10], 'court': list(places[p])}
        fr.append({'n': k, 't': k / FPS, 'players': pl})
    return {'n_frames_in': n, 'step': 2, 'film_offset_s': 100.0, 'pair': {'near': list(near), 'far': list(far)}, 'frames': fr}


def between(a, b, inside, outside='seen'):
    return lambda t: inside if a <= t <= b else outside


def rally(T, swings, sounds=(), entry=None):
    """A Rally whose swing speeds are given: swings {p: [(t, v) or (t, v, half width in frames), ...]} as triangles
    that rise to v at t (half width 10 frames: a stroke of 0.4-0.5 s); no swing elsewhere (0.5 torso/s), NaN where
    the player is out or in a gap. sounds: onsets (t, jump dB, over dB, level dB)."""
    N = T['n_frames_in']; R = H.Rally.__new__(H.Rally)
    R.N = N; R.PL = H.players_at(T, N); R.end = H.end_of(T); R.cam = CAM
    R.mate = {p: [q for q in R.end if q != p and R.end[q] == R.end[p]][0] for p in R.end}
    R.entry = entry or ENTRY
    R.v = {}
    for p in '1234':
        v = np.full(N, 0.5)
        v[np.isin(R.PL[p]['state'], ['out', 'gap'])] = np.nan
        for sw in swings.get(p, []):
            t, s = sw[:2]; w = sw[2] if len(sw) > 2 else 10; n = int(round(t * FPS))
            for k in range(-w, w + 1):
                if 0 <= n + k < N: v[n + k] = max(0.5, s * (1 - abs(k) / w))
        R.v[p] = v
    R.on = list(sounds); R.has_sound = True; R.gaps = []
    return R


def hits_of(R):
    C = R.candidates()
    return R.assign(R.decode(C), C)


def at(H_, t, tol=0.15):
    return [h for h in H_ if abs(h['t'] - t) <= tol]


def snd(t, p, j=10.0, places=PLACES):
    """An onset at the phone of a hit of p at clip time t."""
    return (t + H.delay(np.array(places[p]), CAM), j, 10.0, -20.0)


FOUR = {'3': [(1.0, 9)], '1': [(2.0, 9)], '4': [(3.2, 8)], '2': [(4.5, 12)]}


class Order(unittest.TestCase):
    def test_alternation_and_hitters(self):
        H_ = hits_of(rally(tracks(300), FOUR))
        self.assertEqual([h['player'] for h in H_], ['3', '1', '4', '2'])
        self.assertTrue(all(h['state'] == 'sure' for h in H_), [h['why'] for h in H_])
        self.assertEqual([h['end'] for h in H_], ['near', 'far', 'near', 'far'])

    def test_hit_time_is_the_sound_in_the_stroke(self):
        H_ = hits_of(rally(tracks(300), FOUR, [snd(3.32, '4')]))
        self.assertAlmostEqual(H_[2]['t'], 3.32, places=3)
        self.assertAlmostEqual(H_[1]['t'], 2.0, delta=0.04)     # no sound in the stroke: the centre of the stroke

    def test_missing_hit_is_put_in_unsure(self):
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '1': [(2.0, 9)], '2': [(4.5, 12)]}))   # no near hit at 3.2
        self.assertEqual([h['end'] for h in H_], ['near', 'far', 'near', 'far'])
        self.assertEqual(H_[2]['state'], 'unsure'); self.assertIsNotNone(H_[2]['alt'])

    def test_only_inside_the_window_of_the_entry(self):
        entry = dict(ENTRY, serve_t=101.0, dead_t=105.0)
        H_ = hits_of(rally(tracks(300), FOUR | {'1': [(2.0, 9), (6.0, 12)], '4': [(3.2, 8)]}, entry=entry))
        self.assertTrue(H_ and all(h['t'] <= 5.0 for h in H_), [h['t'] for h in H_])

    def test_a_pause_at_the_same_end_is_not_hidden(self):
        R = rally(tracks(400), {'3': [(1.0, 9)], '1': [(2.0, 9)], '2': [(9.3, 12)], '4': [(10.5, 12)]})
        H_ = hits_of(R)
        self.assertEqual(len(R.gaps), 1, [(h['t'], h['player']) for h in H_])
        self.assertTrue(all(h['state'] == 'unsure' for h in H_ if h['t'] > 9), [h['why'] for h in H_])

    def test_a_long_gap_is_no_new_serve(self):
        T = tracks(400)
        R = rally(T, {'3': [(1.0, 9)], '1': [(2.0, 9)], '4': [(9.0, 12)], '2': [(10.2, 12)]})
        H_ = hits_of(R)
        late = [h for h in H_ if h['t'] > 8]
        self.assertTrue(late); self.assertTrue(all(h['state'] == 'unsure' for h in late), [h['why'] for h in late])
        self.assertEqual(len(R.gaps), 1); self.assertGreaterEqual(R.gaps[0]['gap_s'], H.PAUSE)

    def test_no_sure_hit_without_sound(self):
        R = rally(tracks(300), FOUR); R.has_sound = False
        self.assertTrue(all(h['state'] == 'unsure' for h in hits_of(R)))


class Hitter(unittest.TestCase):
    def test_weak_stroke_with_a_rival_is_unsure(self):
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '1': [(2.0, 9)], '4': [(3.2, 7), (3.8, 7)], '2': [(4.8, 12)]}))
        near = [h for h in H_ if h['end'] == 'near' and 3.0 < h['t'] < 4.0]
        self.assertEqual(len(near), 1); self.assertEqual(near[0]['state'], 'unsure')

    def test_return_of_serve_needs_the_receivers_own_clean_swing(self):
        # server 3 at x 7: the receiver is 1 at x 3. Its own clean swing is sure (the alternation test); with 2 as
        # fast it is not, whichever swing the decoding takes
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '1': [(2.0, 9)], '2': [(2.0, 9)], '4': [(3.2, 9)]}))
        self.assertEqual(H_[1]['state'], 'unsure'); self.assertEqual({H_[1]['player'], H_[1]['alt']}, {'1', '2'})

    def test_return_rule_names_no_player_who_did_not_swing(self):
        # (a) receiver 1 seen whole and quiet, partner 2 seen at the serve and out of sight after it, a 12 dB sound
        # at the time of the return
        T = tracks(300, states={'2': lambda t: 'out' if t > 1.5 else 'seen'})
        H_ = hits_of(rally(T, {'3': [(1.0, 9)], '4': [(3.2, 12)]}, [snd(2.0, '1', 12.0)]))
        self.assertFalse([h for h in H_ if h['state'] == 'sure' and h['end'] == 'far'], [(h['player'], h['why']) for h in H_])
        # (b) the same sound as the fourth shot, 2.6 s after the serve, when the return and the third shot are missed
        H_ = hits_of(rally(T, {'3': [(1.0, 9)], '4': [(4.8, 12)]}, [snd(3.6, '1', 12.0)]))
        self.assertFalse([h for h in H_ if h['state'] == 'sure' and h['end'] == 'far'], [(h['player'], h['why']) for h in H_])
        # (c) 2 swings 6.5 and the receiver 1 moves 7.0 on the return
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '1': [(2.0, 7.0)], '2': [(2.0, 6.5)], '4': [(3.2, 12)]}))
        self.assertFalse([h for h in H_ if h['state'] == 'sure' and h['end'] == 'far'], [(h['player'], h['why']) for h in H_])

    def test_return_rule_only_close_after_the_serve(self):
        # the first far hit comes 2.6 s after the serve, a clean swing of 2 (the receiver is 1): the return and the
        # third shot were missed, so the rule must not judge this hit
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '2': [(3.6, 12)], '4': [(4.8, 12)]}))
        h = at(H_, 3.6)[0]
        self.assertEqual((h['player'], h['state']), ('2', 'sure'), h['why'])

    def test_return_by_an_unproven_name_is_not_sure(self):
        T = tracks(300, states={'1': between(1.7, 2.3, 'unsure')})
        h = at(hits_of(rally(T, FOUR)), 2.0)[0]
        self.assertEqual((h['player'], h['state']), ('1', 'unsure'))

    def test_return_rule_never_replaces_a_stronger_swing(self):
        # the review case: far server 2 deep at y 17.5; near 4 swings with peak 11, the diagonal 3 moves at 3.2
        places = {'1': (3.0, 12.0), '2': (7.0, 17.5), '3': (3.0, 2.0), '4': (7.0, 2.0)}
        entry = dict(ENTRY, server=2, server_end='far')
        for gap in (1.0, 8.0):
            H_ = hits_of(rally(tracks(400, places), {'2': [(1.0, 9)], '4': [(1.0 + gap, 11)], '3': [(1.0 + gap, 3.2)]}, entry=entry))
            self.assertFalse([h for h in H_ if h['player'] == '3' and h['state'] == 'sure'], [(h['player'], h['why']) for h in H_])
            self.assertTrue(set(h['player'] for h in at(H_, 1.0 + gap)) <= {'4'})
            if gap < H.PAUSE: self.assertEqual([h['player'] for h in at(H_, 1.0 + gap)], ['4'])

    def test_return_rule_needs_a_sure_candidate(self):
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9)], '1': [(2.0, 5)], '4': [(3.6, 12)]}))
        ret = [h for h in H_ if h['end'] == 'far' and h['t'] < 3.0]
        self.assertEqual(len(ret), 1); self.assertEqual(ret[0]['state'], 'unsure')

    def test_partner_swings_as_fast_is_unsure(self):
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9), (3.2, 8)], '1': [(2.0, 9)], '4': [(3.2, 9)], '2': [(4.5, 12)]}))
        near = at(H_, 3.2)
        self.assertEqual(len(near), 1); self.assertEqual(near[0]['state'], 'unsure')
        self.assertEqual({near[0]['player'], near[0]['alt']}, {'3', '4'})

    def test_big_fake_of_the_partner_is_not_sure(self):
        # 4 blocks softly (peak 5.5), 3 makes a big fake swing (peak 12) at the same time
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9), (3.2, 12)], '1': [(2.0, 9)], '4': [(3.2, 5.5)], '2': [(4.5, 12)]}))
        near = at(H_, 3.2)
        self.assertEqual(len(near), 1); self.assertEqual(near[0]['state'], 'unsure', near[0]['why'])
        self.assertIn('peak', near[0]['why'])

    def test_partner_quiet_but_half_as_fast_is_unsure(self):
        # partner 3 under V_QUIET (2.95) but more than half of the hitter's 5.8; the stroke itself is long and has a sound
        H_ = hits_of(rally(tracks(300), {'3': [(1.0, 9), (3.2, 2.95)], '1': [(2.0, 9)], '4': [(3.2, 5.8, 20)], '2': [(4.5, 12)]},
                           [snd(3.2, '4')]))
        near = at(H_, 3.2)
        self.assertEqual(len(near), 1); self.assertEqual(near[0]['player'], '4'); self.assertEqual(near[0]['state'], 'unsure', near[0]['why'])

    def test_partner_not_seen_is_never_sure(self):
        T = tracks(300, states={'2': lambda t: 'out'})
        for peak in (7, 14):
            far = [h for h in hits_of(rally(T, {'3': [(1.0, 9)], '1': [(2.0, peak)], '4': [(3.2, 12)]})) if h['end'] == 'far'][0]
            self.assertEqual((far['player'], far['state'], far['alt']), ('1', 'unsure', '2'))

    def test_unproven_track_name_is_not_sure(self):
        T = tracks(300, states={'4': between(2.9, 3.5, 'unsure')})
        h = at(hits_of(rally(T, FOUR)), 3.2)[0]
        self.assertEqual((h['player'], h['state']), ('4', 'unsure'))

    def test_partner_cut_by_the_edge_is_not_seen_whole(self):
        T = tracks(300, states={'3': between(2.9, 3.5, 'partly')})
        h = at(hits_of(rally(T, FOUR)), 3.2)[0]
        self.assertEqual((h['player'], h['state']), ('4', 'unsure'))


SOUND_ENTRY = dict(ENTRY, server=4)
SOUND_SWINGS = {'4': [(1.0, 9)], '1': [(2.0, 9)], '2': [(4.5, 12)]}
SOUND_PLACES = {'1': (3.0, 15.0), '2': (7.0, 15.0), '3': (7.0, 8.0), '4': (3.0, 2.0)}   # server 4 behind the line


class SoundAlone(unittest.TestCase):
    def run_it(self, j, states):
        T = tracks(300, SOUND_PLACES, states=states)
        return at(hits_of(rally(T, SOUND_SWINGS, [snd(3.0, '3', j, SOUND_PLACES)], entry=SOUND_ENTRY)), 3.0, 0.2)

    def test_sound_alone_is_never_sure(self):
        for st in ({'3': lambda t: 'out'}, {'3': lambda t: 'gap'}, {'3': lambda t: 'out' if t < 2.9 or t > 3.1 else 'unsure'}):
            near = self.run_it(14.0, st)
            self.assertEqual(len(near), 1); self.assertEqual((near[0]['player'], near[0]['state'], near[0]['alt']), ('3', 'unsure', '4'))

    def test_sound_with_negative_log_odds_is_not_sure(self):
        near = self.run_it(9.0, {'3': lambda t: 'out'})
        self.assertTrue(all(h['state'] == 'unsure' for h in near))

    def test_very_loud_sound_makes_no_candidate(self):
        R = rally(tracks(300, SOUND_PLACES, states={'3': lambda t: 'out'}), SOUND_SWINGS, [snd(3.0, '3', 25.0, SOUND_PLACES)], entry=SOUND_ENTRY)
        self.assertEqual([c for c in R.candidates() if c['how'] == 'sound'], [])

    def test_quiet_partner_must_be_seen_whole(self):
        near = self.run_it(14.0, {'3': lambda t: 'out', '4': between(2.5, 3.5, 'partly')})
        self.assertTrue(all(h['state'] == 'unsure' for h in near), [h['why'] for h in near])

    def test_seen_and_quiet_vetoes_a_sound(self):
        self.assertEqual([c for c in rally(tracks(300), {}, [(2.0, 14.0, 10.0, -20.0)]).candidates() if c['how'] == 'sound'], [])


class Serve(unittest.TestCase):
    def test_serve_needs_the_servers_own_swing(self):
        h = hits_of(rally(tracks(300), FOUR))[0]
        self.assertEqual((h['player'], h['state']), ('3', 'sure'))
        # the review case: the file names 3, 3 stands idle at y 3.2, 4 swings (peak 12, 14 dB) at y 3.6
        places = dict(PLACES, **{'3': (7.0, 3.2), '4': (3.0, 3.6)})
        H_ = hits_of(rally(tracks(300, places), {'4': [(1.0, 12)], '1': [(2.0, 9)], '2': [(3.2, 9)]}, [snd(1.0, '4', 14.0, places)]))
        self.assertFalse([h for h in H_ if h['player'] == '3' and h['state'] == 'sure'], [(h['player'], h['why']) for h in H_])
        h = hits_of(rally(tracks(300), {'1': [(2.0, 9)], '4': [(3.2, 9)]}))[0]   # no swing at the serve
        self.assertEqual((h['player'], h['state']), ('3', 'unsure'))

    def test_serve_needs_proven_names(self):
        for p in '34':                                        # the server, then the partner, unsure at the serve
            h = hits_of(rally(tracks(300, states={p: between(0.4, 1.5, 'unsure')}), FOUR))[0]
            self.assertEqual((h['player'], h['state'], h['alt']), ('3', 'unsure', '4'))

    def test_serve_partner_must_not_swing(self):
        h = hits_of(rally(tracks(300), FOUR | {'4': [(1.0, 4.2), (3.2, 8)]}))[0]
        self.assertEqual((h['player'], h['state']), ('3', 'unsure'))
        self.assertIn('does not swing', h['why'])

    def test_bad_server_is_a_clear_error(self):
        T = tracks(30)
        self.assertIn('not a player', H.check_entry(dict(ENTRY, server=7), T))
        self.assertIn('not near or far', H.check_entry(dict(ENTRY, server_end='left'), T))
        self.assertIn('far end', H.check_entry(dict(ENTRY, server=1), T))
        self.assertIsNone(H.check_entry(ENTRY, T))

    def test_empty_tracks_give_no_sure_hit(self):
        T = tracks(300, states={p: (lambda t: 'gap') for p in '1234'})
        H_ = hits_of(rally(T, {}))
        self.assertTrue(H_); self.assertTrue(all(h['state'] == 'unsure' for h in H_))


def walk(k, n, t, peak, torso=50.0, w=10):
    """Move the right wrist of keypoints k so that its speed rises to peak torso lengths a second at t and back."""
    c = int(round(t * FPS)); x = 0.0
    for m in range(c - w, n):
        if m < 0: continue
        sp = peak * max(0.0, 1 - abs(m - c) / w) * torso / FPS
        x += sp; k[m, 10, 0] += x


class Whole(unittest.TestCase):
    def test_through_rally_init(self):
        n = 300; T = tracks(n); K = {p: body(n, 800.0 * int(p)) for p in '1234'}
        for p, t in (('3', 1.0), ('1', 2.0), ('4', 3.2), ('2', 4.5)): walk(K[p], n, t, 10.0)
        x = noise(n / FPS, np.random.default_rng(3))
        for p, t in (('3', 1.0), ('1', 2.0), ('4', 3.2), ('2', 4.5)): click(x, snd(t + 0.05, p)[0])
        R = H.Rally(T, K, x, CAM, ENTRY)
        H_ = hits_of(R)
        self.assertEqual([h['player'] for h in H_], ['3', '1', '4', '2'], [h['why'] for h in H_])
        for h, t in zip(H_[1:], (2.05, 3.25, 4.55)): self.assertAlmostEqual(h['t'], t, delta=0.01)

    def test_run_without_pose_and_sound(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(f'{d}/reel')
            with open(f'{d}/tracks.json', 'w') as fh: json.dump(tracks(300) | {'clip': f'{d}/none.mp4'}, fh)
            pts = {'points': [{'point': 'x', 'clip': 'none.mp4', 'tracks': 'tracks.json', 'film_offset_s': 100.0, 'serve_t': 101.0,
                               'dead_t': 109.0, 'server': 3, 'server_end': 'near'}]}
            with open(f'{d}/reel/points.json', 'w') as fh: json.dump(pts, fh)
            with open(f'{d}/court.json', 'w') as fh: json.dump({'camera': {'C': list(CAM)}}, fh)
            a = types.SimpleNamespace(points=f'{d}/reel/points.json', point='x', tracks='', pose='', dets='', out=f'{d}/h.json',
                                      court=f'{d}/court.json', no_sound=True, no_pose=True)
            with contextlib.redirect_stdout(io.StringIO()): H.run(a)
            with open(a.out) as fh: r = json.load(fh)
            self.assertTrue(all(h['state'] == 'unsure' for h in r['hits'])); self.assertTrue(r['warnings'])
            with open(f'{d}/court.json', 'w') as fh: json.dump({'camera': {'C': [np.nan, 0, 1]}}, fh)
            with self.assertRaises(SystemExit): H.run(a)
            a.no_pose = False
            with self.assertRaises(SystemExit): H.run(a)       # no --pose, no --dets: a clear error

    def test_flat_hump_has_its_time_in_the_middle(self):
        R = rally(tracks(300), {}); R.v['1'][:] = 0.5; R.v['1'][60:66] = H.V_LOW
        (a, b, pk, cen), = R.humps('1')
        self.assertAlmostEqual(cen, (a + b) / 2)

    def test_time_that_is_not_finite_is_a_clear_error(self):
        with self.assertRaises(ValueError): rally(tracks(30), {}).n_of(float('nan'))


class Ruler(unittest.TestCase):
    TRUTH = [{'t_clip': 1.0, 'player': 3, 'end': 'near', 'seen': 'contact'},
             {'t_clip': 2.0, 'player': 1, 'end': 'far', 'seen': 'contact'},
             {'t_clip': 3.0, 'player': 4, 'end': 'near', 'seen': 'inferred'},
             {'t_clip': 4.0, 'player': 2, 'end': 'far', 'seen': 'contact'},
             {'t_clip': 5.0, 'player': 3, 'end': 'near', 'seen': 'contact'}]

    def test_score(self):
        found = [{'t_clip': 1.05, 'player': 3, 'state': 'sure', 'end': 'near'},
                 {'t_clip': 1.95, 'player': 2, 'state': 'unsure', 'alt': 1, 'end': 'far'},
                 {'t_clip': 3.3, 'player': 4, 'state': 'sure', 'end': 'near'},        # 0.3 s off: late
                 {'t_clip': 4.0, 'player': 2, 'state': 'sure', 'end': 'far'},
                 {'t_clip': 4.1, 'player': 2, 'state': 'unsure', 'end': 'far'},       # a second one at the same hit
                 {'t_clip': 5.4, 'player': 4, 'state': 'sure', 'end': 'near'},        # 0.4 s off and the wrong player
                 {'t_clip': 7.0, 'player': 1, 'state': 'sure', 'end': 'far'}]         # on a not_hit
        nh = [{'t_clip': 7.05, 'unc_s': 0.1, 'what': 'bounce'}]
        s = H.summarize(H.score_clip(found, self.TRUTH, nh))
        self.assertEqual((s['truth'], s['right sure'], s['wrong unsure'], s['late sure'], s['wrong sure'], s['missed'],
                          s['extra sure'], s['extra unsure'], s['extra on not_hits'], s['sure over 0.15 s']), (5, 2, 1, 1, 1, 0, 1, 1, 1, 2))
        self.assertAlmostEqual(s['median |dt|'], 0.05); self.assertAlmostEqual(s['max |dt| all'], 0.4)
        g = H.goals(s)
        self.assertFalse(g['no sure hit with the wrong player (both passes)']); self.assertFalse(g['no sure hit with a time error over 0.15 s'])

    def test_pass_2_same_end_and_not_on_not_hits(self):
        truth = [{'t_clip': 1.0, 'player': 3, 'end': 'near', 'seen': 'contact'}, {'t_clip': 3.0, 'player': 1, 'end': 'far', 'seen': 'contact'}]
        found = [{'t_clip': 1.4, 'player': 1, 'state': 'sure', 'end': 'far'},         # other end: not the near hit, extra
                 {'t_clip': 3.4, 'player': 1, 'state': 'sure', 'end': 'far'}]         # on a not_hit: not late, extra
        s = H.summarize(H.score_clip(found, truth, [{'t_clip': 3.45, 'unc_s': 0.1, 'what': 'lunge'}]))
        self.assertEqual((s['late sure'], s['wrong sure'], s['missed'], s['extra sure'], s['extra on not_hits']), (0, 0, 2, 2, 1))

    def test_closest_pair_first(self):
        found = [{'t_clip': 1.10}, {'t_clip': 1.0}]
        truth = [{'t_clip': 1.0}, {'t_clip': 1.2}]
        self.assertEqual(sorted(H.match(found, truth)), [(0, 1), (1, 0)])

    def test_measure_files(self):
        with tempfile.TemporaryDirectory() as d:
            hf, tf = f'{d}/h.json', f'{d}/hits-clip-09.json'
            with open(hf, 'w') as fh: json.dump({'hits': [{'t_clip': 1.0, 'player': 3, 'state': 'sure', 'end': 'near'}]}, fh)
            with open(tf, 'w') as fh: json.dump({'hits': [{'t_clip': 1.02, 'player': 3, 'end': 'near', 'seen': 'contact'}], 'not_hits': []}, fh)
            out = f'{d}/m'
            with contextlib.redirect_stdout(io.StringIO()):
                H.measure(types.SimpleNamespace(files=[hf, tf], out=out, label='test'))
            with open(out + '.json') as fh: r = json.load(fh)
            self.assertEqual(r['total']['all']['right sure'], 1); self.assertTrue(all(r['goals'].values()))
            with open(out + '.md') as fh: self.assertIn('hits-clip-09', fh.read())


if __name__ == '__main__':
    unittest.main()
