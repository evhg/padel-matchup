"""Tests of fast_points.py's checks of everyone on the court (court counts made by hand). Plain asserts.

usage: python3 scripts/highlights/test_fast_points.py        (numpy and scipy; prints "ok" and the number of checks)

The numbers are those of the whole film of 27 November 2026 (README, "Every clip is a point"): six points with a
player in each half 87 to 100% of the rally and 8 to 22 ball flights in each 10 s; a break with 44% and 3.0.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fast_points as fp

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


def frames(a, b, far, near, whole=None, step=1 / 3):
    """Court counts at 3 a second from a to b: `far` and `near` players in each frame, `whole` of the near ones not cut
    off by the picture's edge (all of them unless given)."""
    out, t = [], a
    while t <= b + 1e-9:
        out.append((round(t, 3), far, near, near if whole is None else whole)); t += step
    return out


# a rally: two players in each half the whole time, and 15 flights in 10 s
rally = frames(10, 20, 2, 2)
oc = fp.on_court(rally, 10, 20)
check(oc['both'] == 1.0 and oc['three'] == 1.0, f'a rally on the court {oc}')
check(fp.not_a_point(oc, [10 + i * 0.66 for i in range(15)], 10, 20) is None, 'a rally is a point')

# the break of that morning: the far half empty for most of it, two players who walk back
brk = frames(20, 32, 0, 1) + frames(32.33, 54, 1, 2)[::2] + frames(32.66, 54, 0, 2)[::2]
brk.sort()
oc = fp.on_court(brk, 20, 54)
check(oc['both'] < fp.BOTH_HALVES, f'a break: one half empty {oc}')
check(fp.not_a_point(oc, None, 20, 54) == 'half_empty', 'a break is not a point')

# both halves on the court, but almost no ball in the air: players who wait at their places
check(fp.not_a_point(fp.on_court(rally, 10, 20), [11.0, 17.0], 10, 20) == 'few_flights', 'two flights in 10 s')
# no ball step: the court decides alone; a short stretch is not judged by its flights
check(fp.not_a_point(fp.on_court(rally, 10, 20), None, 10, 20) is None, 'no ball file')
check(fp.not_a_point(fp.on_court(rally, 10, 12), [], 10, 12) is None, 'under 3 s: no flight rate')
# no court counts at all (an older work folder): nothing is left out for them
check(fp.on_court(None, 10, 20) is None and fp.not_a_point(None, None, 10, 20) is None, 'no detector files')

# the clip opens when two players are on the court, wherever they are: the far pair that serves while the near pair
# waits under the phone (the near half empty until 71.9 s, the far pair there from 66.9 s)
serve = frames(66.9, 71.5, 2, 0) + frames(71.9, 93, 2, 2)
check(abs(fp.first_on_court(serve, 66.87, 93.13) - 66.9) < 0.01, 'the far pair opens the clip')
check(fp.first_on_court(frames(20, 30, 0, 1), 20, 30) is None, 'one player is not play')
check(fp.first_on_court(serve, 80, 79) is None, 'an empty window')

# everyone in the picture although the tracker named the near pair wrongly: three or more on the court
check(fp.on_court(frames(170, 189, 2, 2), 170, 189)['three'] >= fp.ON_COURT_KEEP, 'four players on the court')
check(fp.on_court(frames(10, 20, 0, 1), 10, 20)['three'] < fp.ON_COURT_KEEP, 'one player on the court')
# 25 November 2026: the far pair small, the near pair cut off at the edges (legs, an arm and a racket): it plays, so it
# is a point, but the players are not in the picture
cut = fp.on_court(frames(144.9, 150.9, 2, 2, whole=0), 144.9, 150.9)
check(cut['both'] == 1.0 and fp.not_a_point(cut, None, 144.9, 150.9) is None, 'cut-off players still play')
check(cut['three'] < fp.ON_COURT_KEEP, 'cut-off players are not in the picture')

# The 4K key's close look (5 December 2026): only a near player that the note names, on the named side, framed.
check(fp.note_place('near right player (white T-shirt) raises both arms, celebrating') == ('near', 'right'), 'near right')
check(fp.note_place('far left player laughs') == ('far', 'left') and fp.note_place('he smiles') == (None, None), 'far, none')
two = {'fps': 30.0, 't0': 0.0, 'players': {
    '0': {'f': list(range(0, 120, 2)), 'box': [[1300, 400, 1500, 900]] * 60, 'head': [[1400, 400]] * 60},       # right
    '1': {'f': list(range(0, 120, 2)), 'box': [[300, 400, 500, 900]] * 60, 'head': [[400, 400]] * 60}}}          # left
check(fp.near_on_side(two, [0, 1], 1.0, 'right') == 0 and fp.near_on_side(two, [0, 1], 1.0, 'left') == 1, 'the side picks the player')
check(fp.near_on_side(two, [0, 1], 1.0, None) is None, 'no side, no player')
rx = fp.key_reaction(two, [0, 1], [{'t': 1.0, 'what': 'far right player shrugs'}, {'t': 1.2, 'what': 'near left player jumps, celebrating'}], 3.9)
check(rx is not None and rx['who'] == 1 and rx['t0'] == 0.8 and rx['from'] == 'key', rx)
check(fp.key_reaction(two, [0, 1], [{'t': 1.0, 'what': 'far left player laughs'}], 3.9) is None, 'a far player gets no close look')
check(fp.key_reaction(two, [0, 1], [], 3.9) is None, 'no note, no close look')

# A cheer for each point, never one twice (cheers.py refuses it): 14 points, 12 cheers on 3 December 2026.
pts14 = [{'serve_t': 0.0, 'dead_t': 10.0 + n} for n in range(14)]; pts14[3] = None; pts14[5]['dead_t'] = 2.0
ch = fp.cheer_of(pts14, [f'cheer-{k:02d}.mp3' for k in range(1, 13)])
check(len(ch) == 12 and len(set(ch.values())) == 12, ch)
check(3 not in ch and 5 not in ch and 0 in ch, '13 points, 12 cheers: the left-out point and the shortest rally get none')
check(list(ch) == sorted(ch) and ch[0] == 'cheer-01.mp3' and ch[6] == 'cheer-05.mp3', 'the cheers go in the order of the reel')
check(fp.cheer_of(pts14, []) == {} and len(fp.cheer_of(pts14[:4], ['a', 'b', 'c', 'd'])) == 3, 'no cheers, or enough')
# The title of a key point: the seconds of the key (3 December 2026: 12.0 s by the key, "9-second rally" by the hits)
check(fp.key_title(12.0, [3.0 + k for k in range(10)]) == '12-second rally', fp.key_title(12.0, [3.0 + k for k in range(10)]))
check(fp.key_title(31.3, [k * 1.5 for k in range(12)]) == '31-second rally', 'a marathon by the key')
check(fp.key_title(9.6, [k for k in range(10)]) == '', 'under 10 s: not a long rally')
check(fp.key_title(14.0, [0.0, 7.0, 12.0]) == '' and fp.key_title(22.0, [k * 4.0 for k in range(7)]) == "", 'too few hits heard')
# The slow look of a key point: the named player's named shot, or none (6 December 2026).
ks = fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, {'t': 2.0, 'who': 'Bo'})
check(ks is not None and ks['who'] == 1 and ks['t'] == 2.0 and ks['from'] == 'key', ks)
check(fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, {'t': 2.0, 'who': 'Cy'}) is None, 'not a player of the match')
check(fp.key_shot(two, {'0': 'Ana', '1': 'Bo'}, None) is None and fp.key_shot(two, {'0': 'Ana'}, {'who': 'Ana'}) is None, 'no shot, no slow look')
small = {'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': list(range(0, 120, 2)), 'box': [[900, 300, 940, 400]] * 60, 'head': [[920, 300]] * 60}}}
ws = fp.key_shot(small, {'0': 'Ana'}, {'t': 2.0, 'who': 'Ana'})
check(ws is not None and ws.get('wide') is True and ws['zoom'] == fp.WIDE_ZOOM, 'a small far player gets the wider slow look')
edge = {'fps': 30.0, 't0': 0.0, 'players': {'0': {'f': list(range(0, 120, 2)), 'box': [[1700 + 6 * k, 500, 2000 + 6 * k, 1080] for k in range(60)], 'head': [[1850, 500]] * 60}}}
check(fp.key_shot(edge, {'0': 'Ana'}, {'t': 2.0, 'who': 'Ana'}) is None, 'a near player who leaves the picture gets no slow look')
check(fp.key_shot(small, {'0': 'Ana'}, {'t': 0.4, 'who': 'Ana'}) is None, 'the tracker must hold the player from the start of the look')
rn = fp.key_reaction(two, [0, 1], [{'t': 1.2, 'what': 'laughs', 'who': 'Bo'}], 3.9, {'0': 'Ana', '1': 'Bo'})
check(rn is not None and rn['who'] == 1, rn)
check(fp.key_reaction(two, [0], [{'t': 1.2, 'what': 'laughs', 'who': 'Bo'}], 3.9, {'0': 'Ana', '1': 'Bo'}) is None, 'a named far player gets no close look')
# who.py was not sure of a name: it is '' in match-<m>.json, and a key that names that player, or nobody, gets no look at a guess
none = {'0': '', '1': 'Bo'}
check(fp.key_shot(two, none, {'t': 2.0, 'who': 'Ana'}) is None and fp.key_shot(two, none, {'t': 2.0, 'who': ''}) is None and fp.key_shot(two, none, {'t': 2.0, 'who': 'Bo'})['who'] == 1, 'the shot of a player with no name')
check(fp.key_reaction(two, [0, 1], [{'t': 1.2, 'what': 'laughs', 'who': ''}], 3.9, none) is None, 'the reaction of a player with no name')
acc = {'0': 'Ana', '1': 'Jos\u00e9-Luis'}      # one normal form: no accent, small letters, a hyphen is a space
check([(fp.key_shot(two, acc, {'t': 2.0, 'who': w}) or {}).get('who') for w in ('Jose\u0301 Luis', 'JOSE-LUIS.', 'Luis', 'Jo')] == [1, 1, None, None], 'the shot of a name with an accent')
check(fp.key_reaction(two, [0, 1], [{'t': 1.2, 'what': 'laughs', 'who': 'jose luis'}], 3.9, acc)['who'] == 1, 'the reaction of a name with an accent')
check([fp.key_shot(two, {'0': 'Ana', '1': n}, {'t': 2.0, 'who': 'Noemie'})['who'] for n in ('No\u00e9mie', 'Noe\u0301mie')] == [1, 1], 'an accent inside a name makes no second word')
two_bo = {'0': 'Bo', '1': 'B\u00f6.'}
check(fp.key_shot(two, two_bo, {'t': 2.0, 'who': 'Bo'}) is None and fp.key_reaction(two, [0, 1], [{'t': 1.2, 'what': 'laughs', 'who': 'Bo'}], 3.9, two_bo) is None, 'two players with one name: nobody knows which one')
check(fp.key_shot(two, {'0': None, '1': 'Bo'}, {'t': 2.0, 'who': 'Bo'})['who'] == 1 and fp.key_shot(two, None, {'t': 2.0, 'who': 'Bo'}) is None, 'a file with no name')

# Short 2.03 s set-winning point with 0-1 audio hits falls back cleanly to proven engine timing inside [a, b].
sv, lst, dd, rh = fp.engine_timing_fallback(20.0, 31.03, [(23.52, 8.0), (29.0, 10.0)], {'serve_t': 23.5, 'last_t': 24.78, 'dead_t': 25.53, 'set_point': True})
check(sv == 23.5 and lst == 24.78 and dd == 25.53 and len(rh) == 1, (sv, lst, dd, rh))
# AH62/AH64 effective_net_y: ignores far-only pairs (481,365)/(427,564), keeps accurate courts (570, 452) untouched,
# and refines too-low court.json (632 with near feet p02=636.6) cleanly into [570, 576]!
v8d_pairs = [(481, 365), (427, 564), (572, 356), (440, 519), (511, 441),
             (457, 675), (470, 670), (460, 680), (485, 655), (454, 665), (490, 650)]
v8d_feet = [636.6] * 5 + [796.0] * 45
ny_v8d = fp.effective_net_y(632.0, flight_ys=v8d_pairs, near_feet_ys=v8d_feet, far_top_y=480.0)
check(570.0 <= ny_v8d <= 576.0, f'AH64 v8d effective_net_y must land in [570, 576]: got {ny_v8d}')
check(fp.effective_net_y(570.0, flight_ys=[(440, 680)] * 8, far_top_y=500.0) == 570.0, 'accurate court.json 570 stays untouched')
check(fp.effective_net_y(452.0, flight_ys=[(330, 570)] * 8, far_top_y=368.0) == 452.0, 'accurate court.json 452 stays untouched')
near_feet_v8d = [598.0] * 5 + [700.0] * 45
check(570.0 <= fp.effective_net_y(632.0, flight_ys=[], near_feet_ys=near_feet_v8d, far_top_y=480.0) <= 580.0, 'near-player volley feet fallback refines 632 -> ~576')
# AH64 v8d c5 at net_y=574.6: even when return 175.01 is srv=T right on top of crossing 175.14, first_rally_chain_start
# steps once back across the 0.94 s gap to real near-court serve 173.31 (while keeping c1's 2.14 s gap blocked)!
import json, tempfile, numpy as np
with tempfile.TemporaryDirectory() as _td:
    _npz = os.path.join(_td, 'c5.npz')
    _fps_c5 = 30.0
    _fl_c5 = [
        {'f0': int(round(3.31 * _fps_c5)), 'f1': int(round(4.07 * _fps_c5)), 'travel': 254.0, 'body': 0.90,
         'pts': [[0, 1254, 1073, 6, 50], [22, 1355, 840, 6, 50]]},
        {'f0': int(round(5.01 * _fps_c5)), 'f1': int(round(5.71 * _fps_c5)), 'travel': 201.0, 'body': 0.90,
         'pts': [[0, 1096, 632, 6, 50], [21, 843, 673, 6, 50]]},
        {'f0': int(round(5.14 * _fps_c5)), 'f1': int(round(5.48 * _fps_c5)), 'travel': 239.0, 'body': 0.20,
         'pts': [[0, 1027, 622, 6, 50], [10, 856, 454, 6, 50]]},
        {'f0': int(round(6.80 * _fps_c5)), 'f1': int(round(7.40 * _fps_c5)), 'travel': 260.0, 'body': 0.20,
         'pts': [[0, 860, 480, 6, 50], [18, 1100, 720, 6, 50]]},
        {'f0': int(round(8.60 * _fps_c5)), 'f1': int(round(9.30 * _fps_c5)), 'travel': 250.0, 'body': 0.20,
         'pts': [[0, 1080, 710, 6, 50], [21, 900, 470, 6, 50]]},
    ]
    np.savez(_npz, flights=np.array(json.dumps(_fl_c5)), fps=np.array(_fps_c5), t0=np.array(170.0))
    _recs_c5 = fp.ball_flight_records(_npz, 170.0, fps=_fps_c5, net_y=574.6)
    check(_recs_c5[0][4] is True and _recs_c5[1][4] is True and _recs_c5[2][2] is True, f'AH64 c5 flags wrong: {_recs_c5[:3]}')
    _c5_srv = fp.first_rally_chain_start(_recs_c5, 170.0, 195.0, base_serve=173.0)
    check(abs(_c5_srv - 173.31) <= 0.05, f'AH64 c5 at net_y=574.6 must pick 173.31 (not 175.01): got {_c5_srv}')
# The point finder's rally ("plan": "points"): its serve and dead ball hold, inside the clip
check(fp.planned_times({'serve_t': 12.0, 'dead_t': 25.0}, 10.0, 30.0, [(11.0, 9.0), (12.1, 9.0), (24.0, 7.0), (26.0, 9.0)]) == (12.0, 24.25, 25.0, [(12.1, 9.0), (24.0, 7.0)]), 'the plan holds, and the hits are those of the rally')
check(fp.planned_times({'serve_t': 9.0, 'dead_t': 31.0}, 10.0, 30.0, []) == (10.05, 28.95, 29.7, []), 'never outside the clip')
for _b in (0.1, 0.3, 0.6, 0.8, 1.0, 5.0, 20.0):      # whatever the plan says: the serve, the last hit and the dead ball are in order and in the clip
    for _s in (-3.0, 0.0, 0.4, 2.0, 4.9, 10.0, 30.0):
        for _d in (-1.0, 0.2, 1.0, 2.1, 4.95, 15.0, 40.0):
            _sv, _l, _dd, _h = fp.planned_times({'serve_t': 100 + _s, 'dead_t': 100 + _d}, 100.0, 100.0 + _b, [(100 + .1 * k, 9.0) for k in range(300)])
            check(100.0 <= _sv < _l <= _dd <= 100.0 + _b and _dd - _sv >= min(_b, 0.5) - 0.01 and all(_sv - 0.3 <= h[0] <= _dd + 0.01 for h in _h), ('out of order', _b, _s, _d, (_sv, _l, _dd)))
# its title: never a number of seconds, and "Long rally" only from 20 s on
check([fp.planned_title(s) for s in (31.0, 20.0, 19.9, 8.0)] == ['Long rally', 'Long rally', '', ''], 'the title of a planned rally')
# and the whole script, on seven clips with no sound at all: each planned rally stays (the sound, the empty court and the 6 longest drop none); without the plan each is dropped
import subprocess, sys
with tempfile.TemporaryDirectory() as _td:
    _M = f'{_td}/match'; os.makedirs(_M); np.zeros(16000 * 140, np.int16).tofile(f'{_M}/sound16k.raw')
    json.dump({'clips': [{'a': 20.0 * k, 'b': 20.0 * k + 20, 'match': 1, 'near': [0, 1]} for k in range(7)]}, open(f'{_M}/clips.json', 'w'))
    json.dump({'names': {str(k): '' for k in range(4)}, 'team': {}}, open(f'{_M}/match-1.json', 'w')); json.dump({'matches': [{}], 'whole': True}, open(f'{_td}/r.json', 'w'))
    json.dump({'NET_FOOT_Y': 570}, open(f'{_M}/court.json', 'w'))
    json.dump({f'c{k}': {'serve_t': 20.0 * k + 2, 'dead_t': 20.0 * k + 14, 'sure': 0.9} for k in range(7)}, open(f'{_M}/plan-points.json', 'w'))
    def _run():
        q = subprocess.run([sys.executable, fp.__file__, 'none.mp4', f'{_td}/r.json', f'{_td}/p.json'], env={k: v for k, v in dict(os.environ, HL_HOME=_td).items() if k not in ('FILM', 'CHEERS')}, capture_output=True, text=True)
        check(q.returncode == 0, q.stderr[-600:]); return json.load(open(f'{_td}/p.json'))
    _p = _run(); check([p['id'] for p in _p['points']] == [f'c{k}' for k in range(7)] and _p['left_out'] == [], _p)
    _c = _p['points'][1]; check((_c['start_t'], _c['serve_t'], _c['dead_t'], _c['end'], _c['planned'], _c['title']) == (20.05, 22.0, 34.0, 39.0, True, ''), _c); check(all(p['sub'] == '' for p in _p['points']), 'no "Point 2": the number of a clip is not the number of the point in the match')
    sys.path.insert(0, os.path.dirname(os.path.abspath(fp.__file__))); import score_bridge as _sb
    _sb.refine_fastreel_points(_p, stretches=[[20.0 * k, 20.0 * k + 20] for k in range(7)], film=[[100.0 * k, 100.0 * k + 20] for k in range(7)])
    _c = _p['points'][1]; check(len(_p['points']) == 7 and (_c['start_t'], _c['serve_t'], _c['end']) == (20.05, 22.0, 39.0), ('the refine step keeps the lead of 2 s', _c))
    # the pictures say "no point" three times about clip 1: no flight of the ball, a near player for one second only, and that second is after the serve. The plan holds.
    os.makedirs(f'{_M}/ball'); os.makedirs(f'{_M}/tracks'); np.savez(f'{_M}/ball/c1.npz', flights=np.array('[]'), fps=np.array(30.0), t0=np.array(20.0))
    json.dump({'fps': 30.0, 't0': 20.0, 'players': {'0': {'f': list(range(180, 210)), 'box': [[800, 300, 1000, 800]] * 30, 'head': [[900, 300]] * 30, 'kp': np.tile(np.array([900., 550., .9]), (30, 17, 1)).tolist()}}}, open(f'{_M}/tracks/c1.json', 'w'))
    _tr = json.load(open(f'{_M}/tracks/c1.json')); check(fp.not_a_point(None, [], 22.0, 34.0) == 'few_flights' and fp.held_share(_tr, [0, 1], 22.0, 34.0) < 0.25 and fp.first_seen(_tr, [0, 1], 20.0, 34.0) == 26.0, 'each of the three rules would change clip 1')
    _p = _run(); _c = _p['points'][1]; check(len(_p['points']) == 7 and _p['left_out'] == [] and (_c['id'], _c['start_t'], _c['serve_t'], _c['dead_t'], _c['end']) == ('c1', 20.05, 22.0, 34.0, 39.0), ('a planned clip stays as it is planned', _p))
    os.remove(f'{_M}/plan-points.json'); _p = _run(); check(_p['points'] == [] and len(_p['left_out']) == 7, 'without the plan the sound decides, as before')
    # a clip with eleven hits in its sound, and a tracker that holds a near player for one second only: out of the picture. "people": false (a fast reel: the tracker knows nobody) keeps it
    os.remove(f'{_M}/ball/c1.npz'); _s = np.zeros(16000 * 140, np.int16); _t = np.arange(160)
    for _k in range(11): _i = int((22 + 1.1 * _k) * 16000); _s[_i:_i + 160] = (20000 * np.exp(-_t / 40) * np.sin(_t * 1.2)).astype(np.int16)
    _s.tofile(f'{_M}/sound16k.raw'); _p = _run(); check(_p['points'] == [] and [x for x in _p['left_out'] if x['id'] == 'c1'] == [{'id': 'c1', 'why': 'out_of_frame'}], ('the tracker does not see the players of clip 1', _p))
    _C = json.load(open(f'{_M}/clips.json')); _C['clips'][1].update(people=False, near=[]); json.dump(_C, open(f'{_M}/clips.json', 'w')); _p = _run(); check([p['id'] for p in _p['points']] == ['c1'], ('nobody is known: the tracker cannot say who is out of the picture', _p))
print('ok', CHECKS, 'checks')
