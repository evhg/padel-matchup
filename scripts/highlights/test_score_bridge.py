"""Unit tests for scripts/highlights/score_bridge.py. usage: python3 -I scripts/highlights/test_score_bridge.py"""
import importlib.util
import itertools
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_bridge as sb

CHECKS = 0


def check(cond, msg=''):
    global CHECKS
    CHECKS += 1
    assert cond, msg


COURT_TILES = ('Fastest hit', 'Most distance covered', 'Top court sprint', 'Most time at net', 'Most time at back')


def exact_stats(stats):
    """Hand-made movement numbers with the fields that `_compute_track_movement_stats` gives on an exact court that covers everything."""
    return {n: {'margin': 0.03, 'left_out': 0.0, 'tracked': 1.0, 'distance_m': 0.0, 'path_m': st.get('distance_m', 0.0), 'zones_unsure': {'Most time at net': 0.0, 'Most time at back': 0.0},
                'peak_all_ms': st['peak_speed_ms'], 'sprint_feet': [(st['peak_speed_ms'],) * 2] * 2, **st}
            for n, st in stats.items()}


def _brute_ways(n, fixed, winner):
    out = []
    for ws in itertools.product((0, 1), repeat=n):
        if any(f is not None and f != w for f, w in zip(fixed, ws)):
            continue
        for mode in ('adv', 'golden', 'star'):
            a = b = 0
            ok = None
            for i, w in enumerate(ws):
                a += w == 0
                b += w == 1
                if sb._game_over(a, b, mode):
                    ok = (i == n - 1 and (0 if a > b else 1) == winner)
                    break
            if ok:
                out.append(ws)
                break
    return out


# 1. Exact mathematical equivalence of O(n^3) DP _reachable_counts vs brute-force ways() across n=4..10.
for n in (4, 5, 6, 7, 8, 10):
    for winner in (0, 1):
        for fixed in ([None] * n, [winner] + [None] * (n - 1), [None, 1 - winner] + [None] * (n - 2)):
            ws = _brute_ways(n, fixed, winner)
            bef_dp, aft_dp = sb._reachable_counts(n, fixed, winner)
            if not ws:
                check(bef_dp is None and aft_dp is None, f'mismatch on empty ways n={n}')
            else:
                for i in range(n):
                    bef_bf = {(sum(w == 0 for w in x[:i]), sum(w == 1 for w in x[:i])) for x in ws}
                    aft_bf = {(sum(w == 0 for w in x[:i + 1]), sum(w == 1 for w in x[:i + 1])) for x in ws}
                    check(bef_dp[i] == bef_bf, f'bef mismatch n={n} i={i}: {bef_dp[i]} vs {bef_bf}')
                    check(aft_dp[i] == aft_bf, f'aft mismatch n={n} i={i}: {aft_dp[i]} vs {aft_bf}')

# 2. Marathon 26-point deuce game runs instantaneously without 2^26 explosion.
bef_long, aft_long = sb._reachable_counts(26, [None] * 26, 0)
check(bef_long is not None and bef_long[0] == {(0, 0)} and (14, 12) in aft_long[-1], '26-point deuce DP failed')


def _make_game(t0, set_no, games_before, serving, winners, margin=4.5, rule='adv', conf=0.85):
    rows = []
    a = b = 0
    for i, w in enumerate(winners):
        rows.append({
            'serve_t': round(t0 + i * 22.0, 2),
            'dead_t': round(t0 + i * 22.0 + 12.0, 2),
            'set': set_no,
            'server': f'P{serving}',
            'won': w,
            'read': w,
            'confidence': conf,
            'rule': rule,
            'side': 'R' if i % 2 == 0 else 'L',
            'side_fits': True,
            'game_margin': margin,
            'before': {'serving': serving, 'sets': [0, 0], 'games': list(games_before), 'p': [a, b]},
        })
        if w == 0:
            a += 1
        else:
            b += 1
    return rows


# Build a clean 6-0 set (6 love games -> all 24 points have proven 0/15/30/40 running scores).
pts_6_0 = []
for g in range(6):
    pts_6_0.extend(_make_game(100.0 + g * 120.0, 1, [g, 0], g % 2, [0, 0, 0, 0], margin=5.0))
eng_ok = {'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_6_0}

# 3. Full proven games + running point scores tier ('points').
built = sb.build_scorebox_file(eng_ok, '6-0', found_points=26)
check(built['level'] == 'points', built['level'])
check(built['points_shown'] == 24, built['points_shown'])
check(built['score_doc']['verdict'] == 'agrees with the final score', built['score_doc']['verdict'])
# First point: 0-0 -> 15-0; fourth point: 40-0 -> next game 1-0, 0-0; last point of set: 5-0 40-0 -> set 1-0, 0-0.
r0 = built['score_doc']['points'][0]
r3 = built['score_doc']['points'][3]
r_last = built['score_doc']['points'][-1]
check(r0['before']['points'] == ['0', '0'] and r0['after']['points'] == ['15', '0'], r0)
check(r3['before']['points'] == ['40', '0'] and r3['after']['games'] == [1, 0] and r3['after']['points'] == ['0', '0'], r3)
check(r_last['before']['games'] == [5, 0] and r_last['after']['sets'] == [1, 0] and r_last['after']['games'] == [6, 0], r_last)

# 4. Weak game margins: when first & last games are weak (no proven prefix or suffix), downgrades to sets-only ('sets');
#    when only early games are weak, weak + sandwiched games stay sets-only while proven suffix games show games & points!
pts_no_cum = [dict(r) for r in pts_6_0]
for r in pts_no_cum[:4] + pts_no_cum[-4:]:
    r['game_margin'] = 1.2
eng_no_cum = {'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_no_cum}
built_sets = sb.build_scorebox_file(eng_no_cum, '6-0', found_points=26)
check(built_sets['level'] == 'sets' and built_sets['points_shown'] == 0, built_sets['level'])
check('games' not in built_sets['score_doc']['points'][0]['before'], 'sets-only must omit games')
check('points' not in built_sets['score_doc']['points'][0]['before'], 'sets-only must omit points')
check(built_sets['score_doc']['points'][0]['won'] is None, 'sets-only must omit per-point winner')

pts_suffix = [dict(r) for r in pts_6_0]
# Games 0 and 2 weak -> Game 0 weak, Game 1 sandwiched (uncertain cumulative!), Game 2 weak; Games 3..5 proven suffix!
for r in pts_suffix[:4] + pts_suffix[8:12]:
    r['game_margin'] = 1.2
eng_suffix = {'pairs': ['Pair A', 'Pair B'], 'final': '6-0', 'ok': True, 'points': pts_suffix}
built_suf = sb.build_scorebox_file(eng_suffix, '6-0', found_points=26)
check(built_suf['level'] == 'points' and built_suf['points_shown'] == 12, built_suf)
check('games' not in built_suf['score_doc']['points'][0]['before'], 'weak game 0 must stay sets-only')
check('games' not in built_suf['score_doc']['points'][4]['before'], 'sandwiched game 1 must stay sets-only')
check('games' not in built_suf['score_doc']['points'][8]['before'], 'weak game 2 must stay sets-only')
check(built_suf['score_doc']['points'][12]['before']['games'] == [3, 0], built_suf['score_doc']['points'][12])
check(built_suf['score_doc']['points'][12]['before']['points'] == ['0', '0'], built_suf['score_doc']['points'][12])

# 5. Disagreed engine or missing typed score returns level 'none' and score_doc None.
eng_bad = dict(eng_ok, ok=False)
built_bad = sb.build_scorebox_file(eng_bad, '6-0', found_points=26)
check(built_bad['level'] == 'none' and built_bad['score_doc'] is None, built_bad['level'])
built_noscore = sb.build_scorebox_file(eng_ok, '', found_points=26)
check(built_noscore['level'] == 'none' and built_noscore['tier']['why'] == 'no_score', built_noscore['tier'])

# 6. Tie-break formatting uses numeric points ('0','1',...) even if one serve-side tag glitched (0 unseen, 0 mismatches),
#    and the final tie-break point updates sets to [1, 0], games to [7, 6], and points to ['7', '2']!
tb_pts = _make_game(800.0, 1, [6, 6], 0, [0, 1, 0, 0, 1, 0, 0, 0, 0], margin=4.5, rule='tb')
tb_pts[3]['side_fits'] = False
tb_rows = sb.build_score_rows({'pairs': ['A', 'B'], 'final': '7-6', 'ok': True, 'points': tb_pts})
check(tb_rows['points'][0]['before']['points'] == ['0', '0'] and tb_rows['points'][1]['before']['points'] == ['1', '0'], tb_rows['points'][:2])
check(tb_rows['points'][2]['before']['points'] == ['1', '1'], tb_rows['points'][2])
check(tb_rows['points'][-1]['after'] == {'serving': None, 'sets': [1, 0], 'games': [7, 6], 'points': ['7', '2']}, tb_rows['points'][-1])

# 7. snap_serves_from_engine maps film serves back into proxy/clip seconds and skips serve_reader.py.
stretches = [[0.0, 30.0], [30.0, 62.0]]
film = [[95.0, 125.0], [215.0, 247.0]]
clip_pts = [
    {'id': 'c0', 'start_t': 2.0, 'serve_t': 6.5, 'last_t': 18.0, 'dead_t': 18.8},   # film est 101.5 -> snaps to engine 100.0 -> clip 5.0
    {'id': 'c1', 'start_t': 32.0, 'serve_t': 37.0, 'last_t': 50.0, 'dead_t': 50.8}, # film est 222.0 -> snaps to engine 220.0 -> clip 35.0
    {'id': 'c2', 'start_t': 65.0, 'serve_t': 70.0, 'last_t': 80.0, 'dead_t': 80.8}, # out of bounds -> stays remaining
]
snapped, remaining = sb.snap_serves_from_engine(clip_pts, eng_ok, stretches, film)
check(snapped == ['c0', 'c1'] and remaining == ['c2'], (snapped, remaining))
check(clip_pts[0]['serve_t'] == 5.0 and clip_pts[0]['start_t'] == 3.5 and clip_pts[0]['serve_source'] == 'score_engine', clip_pts[0])
check(clip_pts[1]['serve_t'] == 35.0 and clip_pts[1]['start_t'] == 33.5, clip_pts[1])

# 8. prepare_fastreel_score end-to-end: aligns clip-time points.json with film-time score-engine.json + 6-tile card.
with tempfile.TemporaryDirectory() as td:
    match_dir = os.path.join(td, 'match')
    os.makedirs(match_dir)
    json.dump({'clips': film}, open(os.path.join(td, 'film.json'), 'w'))
    json.dump({'stretches': stretches}, open(os.path.join(match_dir, 'stretches.json'), 'w'))
    json.dump({'rallies': 26}, open(os.path.join(match_dir, 'film-plan.json'), 'w'))
    json.dump(eng_ok, open(os.path.join(match_dir, 'score-engine.json'), 'w'))
    json.dump({'reel_card': [{'value': '112 km/h', 'label': 'Fastest shot', 'who': 'Ana', 'team': 0}, {'value': '412 m', 'label': 'Distance run', 'who': 'Ana', 'team': 0}, {'value': '61%', 'label': 'Time at net', 'who': 'Ana', 'team': 0}, {'value': '6', 'label': 'Games in a row', 'who': 'Aces', 'team': 0}]},
              open(os.path.join(match_dir, 'option2c-final.json'), 'w'))

    pts_doc = {
        'points': [
            {'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'dead_t': 17.0, 'won': 1},  # wrong won should be overwritten by forced 0
            {'id': 'c1', 'start_t': 33.5, 'serve_t': 35.0, 'dead_t': 47.0},
        ],
    }
    req = {'matches': [{'score': '6-0', 'title_a': 'Aces', 'title_b': 'Lobs'}]}
    prep = sb.prepare_fastreel_score(match_dir, req, pts_doc, include_numbers=True)
    check(prep['score']['shown'] is True and prep['score']['tier'] == 'points', prep['score'])
    check(prep['score']['points_shown'] == 24, prep['score'])
    check(pts_doc.get('score_box') is True and pts_doc.get('score_names') == ['Aces', 'Lobs'], pts_doc)
    check(pts_doc['points'][0]['won'] == 0 and pts_doc['points'][1]['won'] == 0, pts_doc['points'])
    check('card' in pts_doc and pts_doc['card']['rows'][0][0] == '6', pts_doc.get('card'))
    check(len(pts_doc['card']['rows']) == 1, f'a speed, metres and a time at the net with no film time and no place are not on the card: {pts_doc["card"]}')
    check(prep['score']['tiles_absent'] == dict.fromkeys(COURT_TILES, 'court not exact'), prep['score'])
    json.dump({'accuracy': 'exact', 'camera': {'size': [1920, 1080]}}, open(os.path.join(match_dir, 'court.json'), 'w'))
    prep = sb.prepare_fastreel_score(match_dir, req, {'points': [dict(p) for p in pts_doc['points']]}, include_numbers=True)
    check(prep['score']['tiles_absent']['Fastest hit'].startswith('no 3D ball: ') and all(prep['score']['tiles_absent'][k].startswith('place not covered: ') for k in ('Most distance covered', 'Most time at net')), prep['score'])
    os.remove(os.path.join(match_dir, 'court.json'))
    check(prep['score_doc']['pairs'] == ['Aces', 'Lobs'], prep['score_doc']['pairs'])

    # who.py was not sure of one player: the ready tiles of that player go, the others stay
    o2c = os.path.join(match_dir, 'option2c-final.json'); was = open(o2c).read(); json.dump({'reel_card': [{'value': '70%', 'label': 'Serve pts won', 'who': w, 'team': 0} for w in ('Ana', 'Bo Lee', 'Aces')]}, open(o2c, 'w'))
    for named, want in (('Bo Lee', ['Ana', 'Bo Lee', 'Aces']), ('', ['Ana', 'Aces'])):
        json.dump({'names': {'0': 'Ana', '1': named}, 'team': {'0': 0, '1': 0}, 'roster': {'names': {'0': 'Ana', '1': 'Bo Lee'}, 'team': {'0': 0, '1': 0}}}, open(os.path.join(match_dir, 'match-1.json'), 'w'))
        pts_un = {'points': [dict(p) for p in pts_doc['points']]}; sb.prepare_fastreel_score(match_dir, req, pts_un, include_numbers=True)
        check([r[2] for r in pts_un['card']['rows']] == want, pts_un['card'])
    # ... also when match-1.json has the first names (the request of the app) and the ready tiles have the full names; a pair is not a player
    json.dump({'reel_card': [{'value': '70%', 'label': 'Serve pts won', 'who': w, 'team': 0} for w in ('Ana Ray', 'Bo Lee', 'Bo & Ana', 'Aces')]}, open(o2c, 'w'))
    json.dump({'names': {'0': 'Ana', '1': ''}, 'team': {'0': 0, '1': 0}, 'roster': {'names': {'0': 'Ana', '1': 'Bo'}, 'team': {'0': 0, '1': 0}}}, open(os.path.join(match_dir, 'match-1.json'), 'w'))
    pts_un = {'points': [dict(p) for p in pts_doc['points']]}; sb.prepare_fastreel_score(match_dir, req, pts_un, include_numbers=True)
    check([r[2] for r in pts_un['card']['rows']] == ['Ana Ray', 'Bo & Ana', 'Aces'], pts_un['card'])
    os.remove(os.path.join(match_dir, 'match-1.json')); open(o2c, 'w').write(was)

    # Without score-engine.json, falls back cleanly to legacy honest.verdict -> no_winners and strips claims.
    os.remove(os.path.join(match_dir, 'score-engine.json'))
    pts_legacy = {'score_box': True, 'card': {'title': 'x', 'rows': []}, 'points': [{'id': 'c0', 'serve_t': 5.0, 'won': 0}]}
    prep_leg = sb.prepare_fastreel_score(match_dir, req, pts_legacy)
    check(prep_leg['score']['shown'] is False and prep_leg['score']['why'] == 'no_winners', prep_leg['score'])
    check(prep_leg['score_doc'] is None and 'score_box' not in pts_legacy and 'won' not in pts_legacy['points'][0], pts_legacy)

# 9. refine_fastreel_points enforces one-clip-one-point, filters short routine errors, downgrades false Long rally, clamps replay & attaches 4K camera call.
eng_v8 = {
    'ok': True,
    'points': [
        {'serve_t': 105.0, 'dead_t': 115.0, 'set': 1, 'won': 0},
        {'serve_t': 118.0, 'dead_t': 123.0, 'set': 1, 'won': 1},  # second serve inside clip 0's [100, 125]!
        {'serve_t': 505.0, 'dead_t': 508.0, 'set': 1, 'won': 0},  # short routine error inside clip 1
    ],
}
stretches_v8 = [[0.0, 25.0], [25.0, 50.0]]
film_v8 = [[100.0, 125.0], [500.0, 525.0]]
o2c_v8 = {'camera_calls': [{'serve_t': 105.0, 'dead_t': 114.5, 'cx': 2000, 'cy': 900, 'kind': 'far_line'}]}
pts_v8 = {
    'points': [
        {'file': 'versus-m1-wide.mp4'},  # opening card must stay untouched
        {
            'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'last_t': 19.0, 'dead_t': 20.0, 'end': 24.5,
            'hits': [5.0, 7.0, 9.0, 11.0, 13.0, 14.2, 18.5, 20.0],  # includes 2nd point hits after t=18!
            'title': 'Long rally',
            'replay': {'who': 0, 't': 16.5, 'before': 1.5, 'after': 2.0},  # extends past 17.2 next-serve trim!
        },
        {
            'id': 'c1', 'start_t': 28.5, 'serve_t': 30.0, 'last_t': 32.0, 'dead_t': 32.8, 'end': 36.0,
            'hits': [30.0, 31.8], 'title': 'Long rally',  # short routine error (<4 hits, <5s) -> filtered!
        },
    ],
}
ref = sb.refine_fastreel_points(pts_v8, engine=eng_v8, stretches=stretches_v8, film=film_v8, option2c_doc=o2c_v8)
check(ref['before'] == 2 and ref['after'] == 1 and ref['filtered_short_errors'] == 1, ref)
check(ref['camera_calls_attached'] == 1 and ref['clamped_replays'] == 1, ref)
check(pts_v8['points'][0] == {'file': 'versus-m1-wide.mp4'}, pts_v8['points'])
c0 = pts_v8['points'][1]
check(c0['id'] == 'c0' and c0['end'] <= 17.2 + 1e-6, c0)  # strictly trimmed 0.8 s before 2nd serve at t=18.0!
check(isinstance(c0['hits'], list) and all(h <= c0['dead_t'] + 0.25 for h in c0['hits']), c0['hits'])
check(c0['replay']['t'] + c0['replay']['after'] <= c0['end'] + 0.02 and 'slowmo_plan' in c0, c0['replay'])
check(c0.get('camera_call') and c0['camera_call']['crop_4k'][2:] == [1280, 720], c0.get('camera_call'))

# A replay on the ball is measured again when its clip is trimmed: the lead before the shot, the share in which the ball is seen and the end belong to the clip as it is now.
def ball_after_trim(cut=25.0, new=None, why='no shot', ways=True, t0=13.3, t1=16.0, start=0.5):
    """cut: where the film of the clip ends; its last 0.05 s are not used. At 25 s the rules leave the clip as it is, at 16 s they trim it."""
    P = {'points': [{'id': 'c0', 'start_t': start, 'serve_t': 2.0, 'last_t': 15.0, 'dead_t': 15.8, 'end': 19.0, 'hits': [2.0, 5.0, 8.0, 11.0, 15.0], 'replay': {**OLD, 't0': t0, 't1': t1}}]}
    asked = []; ball = lambda p: asked.append((p['start_t'], p['dead_t'], p['end'])) or (new, '' if new else why); ref = sb.refine_fastreel_points(P, stretches=[[0.0, cut]], **({'ball': ball} if ways else {})); return P['points'][0].get('replay'), P.get('no_replay'), asked, ref['clamped_replays']
OLD = {'on': 'ball', 't0': 13.3, 't1': 16.0, 't': 14.65, 'before': 1.35, 'after': 1.35, 'seen': .8, 'hit': 15.1}; NEW = {**OLD, 't0': 13.25, 't1': 15.95, 't': 14.6}
check(ball_after_trim() == ball_after_trim(ways=False) == (OLD, None, [], 0), ('a clip that stays as it is keeps its replay, and nobody measures', ball_after_trim()))
check(ball_after_trim(16.0, NEW) == (NEW, None, [(0.5, 15.8, 15.95)], 1), ('a clip that ends earlier now: the ball is asked with the new times', ball_after_trim(16.0, NEW)))
check(ball_after_trim(16.1, NEW)[0] == NEW and ball_after_trim(start=1.0, new=NEW)[::2] == (NEW, [(0.5, 15.8, 19.0)]), 'also when the old replay still lies in the clip, and when the start of the clip changed')
check(ball_after_trim(16.0)[:2] == (None, {'c0': 'after the trim of the clip: no shot'}), 'and when the end of the rally gives no replay any more, there is none, with the reason')
check(ball_after_trim(16.0, ways=False)[:2] == (None, {'c0': 'after the trim of the clip: nothing measured the ball replay again'}), ('nor when nobody can measure it', ball_after_trim(16.0, ways=False)))
check([ball_after_trim(new=NEW, **k)[0] for k in ({'t0': 0.4}, {'t1': 19.1})] == [NEW] * 2, 'a replay that sticks out of its clip is measured again too')
_src = [open(os.path.join(os.path.dirname(os.path.abspath(sb.__file__)), f)).read() for f in ('modal/fastreel.py', 'local_finish.py')]; check([', ball=' in s.split('score_bridge.refine_fastreel_points(')[1].split('\n\n')[0].split('\n    )')[0] for s in _src] == [True, True], 'both jobs hand over the way to measure')

# False 'Long rally' on a 9s rally with only 3 hits is downgraded to '' when unkeyed.
pts_title = {'points': [{'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'last_t': 13.5, 'dead_t': 14.2, 'end': 18.0, 'hits': [5.0, 9.0, 13.5], 'title': 'Long rally'}]}
ref_t = sb.refine_fastreel_points(pts_title, stretches=stretches_v8, film=film_v8)
check(ref_t['downgraded_titles'] == 1 and pts_title['points'][0]['title'] == '', (ref_t, pts_title))

# 10. snap_serves_from_engine falls back to matching dead_t near clip last_t when sound onset is >4s late.
pts_late = [{'id': 'c0', 'serve_t': 12.5, 'start_t': 11.0, 'last_t': 15.5}]  # film serve_t=112.5 is 7.5s late vs 105.0, dead_t=115.0 matches last_t=115.5!
snapped_late, rem_late = sb.snap_serves_from_engine(pts_late, eng_v8, stretches_v8, film_v8, tol=4.0)
check(snapped_late == ['c0'] and rem_late == [] and pts_late[0]['serve_t'] == 5.0 and pts_late[0]['serve_source'] == 'score_engine', (snapped_late, pts_late))

# 11. refine_fastreel_points drops warm-up clips occurring strictly before score-engine.json's first real serve!
eng_warm = {'ok': True, 'points': [{'serve_t': 760.5, 'dead_t': 774.0, 'set': 1, 'won': 1}]}
pts_warm = {'points': [
    {'id': 'c0', 'start_t': 2.0, 'serve_t': 4.0, 'last_t': 18.0, 'dead_t': 18.8, 'end': 23.0, 'hits': [4.0, 6.0, 8.0, 10.0, 12.0, 18.0]},
    {'id': 'c1', 'start_t': 27.0, 'serve_t': 29.0, 'last_t': 41.0, 'dead_t': 41.8, 'end': 46.0, 'hits': [29.0, 31.0, 33.0, 35.0, 37.0, 41.0]},
]}
ref_w = sb.refine_fastreel_points(pts_warm, engine=eng_warm, stretches=[[0.0, 25.0], [25.0, 50.0]], film=[[280.0, 305.0], [755.0, 780.0]])
check(ref_w['filtered_warmup'] == 1 and ref_w['after'] == 1 and pts_warm['points'][0]['id'] == 'c1', (ref_w, pts_warm))

# 12. select_scored_stretches picks strictly live-updating proven-game rows (skipping sets-only and static boxes)
#     and always includes the set-winning finale!
st_picked = sb.select_scored_stretches(eng_suffix, built_suf['score_doc'], max_clips=4)
check(len(st_picked) == 4 and all(a < b for a, b in st_picked), st_picked)
check(all(st_picked[i][1] < st_picked[i + 1][0] for i in range(len(st_picked) - 1)), st_picked)
# All picked stretches must be inside the proven suffix (games 3..5 start at t=460.0), and include final set point (~766.0)!
check(all(a >= 450.0 for a, _ in st_picked), st_picked)
check(st_picked[-1][1] >= 775.0, f'set-winning finale must be included: {st_picked}')
# A static row (before == after, no points) must be skipped cleanly.
static_doc = {'points': [{'serve_t': 500.0, 'dead_t': 515.0, 'before': {'sets': [0, 0], 'games': [3, 0]}, 'after': {'sets': [0, 0], 'games': [3, 0]}}]}
check(sb.select_scored_stretches(eng_suffix, static_doc, max_clips=4) == [], 'static score box must be skipped')

# 13. has_placeholder_names catches dummy shirt-color / Pair A labels while passing real names.
check(sb.has_placeholder_names({'matches': [{'title_a': 'Pair A', 'title_b': 'Ana & Bo', 'players': [{'name': 'White'}, {'name': 'Ana'}]}]}) == ['Pair A', 'White'], 'placeholder detection failed')
check(sb.has_placeholder_names({'matches': [{'title_a': 'Ana & Bo', 'title_b': 'Cy & Di', 'players': [{'name': 'Ana'}, {'name': 'Bo'}]}]}) == [], 'real names flagged as placeholders')

# 14. engine_point_for_clip maps a short 2.03 s set-winning tie-break point into clip time with set_point=True.
st_tb = [[0.0, 20.0], [20.0, 31.03]]
flm_tb = [[3600.0, 3620.0], [3667.47, 3678.5]]
sc_tb = {
    'points': [
        {
            'serve_t': 3605.0, 'dead_t': 3616.0, 'sure': True, 'won': 0,
            'before': {'sets': [0, 0], 'games': [6, 6], 'points': ['6', '6']},
            'after': {'sets': [0, 0], 'games': [6, 6], 'points': ['7', '6']},
        },
        {
            'serve_t': 3670.97, 'dead_t': 3673.0, 'sure': True, 'won': 1,
            'before': {'sets': [0, 0], 'games': [6, 6], 'points': ['7', '8']},
            'after': {'sets': [0, 1], 'games': [6, 7], 'points': ['7', '9']},
        },
    ],
}
ep_fin = sb.engine_point_for_clip(1, st_tb, flm_tb, engine=None, score_doc=sc_tb)
check(ep_fin is not None and ep_fin['set_point'] is True and abs(ep_fin['serve_t'] - 23.5) < 0.02 and abs(ep_fin['dead_t'] - 25.53) < 0.02, ep_fin)
ep_reg = sb.engine_point_for_clip(0, st_tb, flm_tb, engine=None, score_doc=sc_tb)
check(ep_reg is not None and ep_reg['set_point'] is False and abs(ep_reg['serve_t'] - 5.0) < 0.02, ep_reg)
check(sb.engine_point_for_clip(5, st_tb, flm_tb, engine=None, score_doc=sc_tb) is None, 'out-of-range clip returns None')

# 15. refine_fastreel_points keeps a 2.03 s set-winning tie-break point (exempt from filtered_short_errors and max_clips cap).
pts_tb = {
    'points': [
        {'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'last_t': 15.25, 'dead_t': 16.0, 'end': 19.5, 'hits': [5.0, 7.0, 9.0, 11.0, 13.0, 15.25]},
        {'id': 'c1', 'start_t': 22.0, 'serve_t': 23.5, 'last_t': 24.78, 'dead_t': 25.53, 'end': 30.5, 'hits': [23.5], 'title': 'Set point'},
    ],
}
ref_tb = sb.refine_fastreel_points(pts_tb, stretches=st_tb, film=flm_tb, score_doc=sc_tb, max_clips=1)
check(ref_tb['filtered_short_errors'] == 0 and ref_tb['after'] == 1, ref_tb)
check(pts_tb['points'][0]['id'] == 'c1' and pts_tb['points'][0].get('set_point') is True, pts_tb['points'])

# 16. refine_fastreel_points extends an early audio dead_t + end to score-engine.json's later 4K dead_t
#     so clips never cut before the point is won.
eng_ext = {'ok': True, 'points': [{'serve_t': 1005.0, 'dead_t': 1020.5, 'set': 1, 'won': 0}]}
st_ext = [[0.0, 26.0]]
flm_ext = [[1000.0, 1026.0]]
pts_ext = {
    'points': [{
        'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'last_t': 11.2, 'dead_t': 12.0, 'end': 15.5,
        'hits': [5.0, 7.0, 9.0, 11.2],
    }],
}
sb.refine_fastreel_points(pts_ext, engine=eng_ext, stretches=st_ext, film=flm_ext)
c0_ext = pts_ext['points'][0]
check(abs(c0_ext['dead_t'] - 20.5) < 0.02 and c0_ext['end'] >= 23.9, f'expected extended dead_t=20.5 & end>=23.9, got {c0_ext}')

# 17. build_proven_stats_card emits only >90%-accurate verified stats with animation metadata and drops noisy movement stats.
mv_mix = {
    'Ana': {'within_honesty_gate': True, 'active_time_s': 48.0, 'zones_pct': {'net': 42.3, 'mid': 30.0, 'back': 27.7}, 'peak_speed_ms': 4.85, 'team': 0},
    'Bo': {'within_honesty_gate': True, 'active_time_s': 42.0, 'zones_pct': {'net': 24.0, 'mid': 40.0, 'back': 36.0}, 'peak_speed_ms': 5.4, 'team': 0},
    'Noisy': {'within_honesty_gate': False, 'active_time_s': 90.0, 'zones_pct': {'net': 88.0}, 'peak_speed_ms': 8.2, 'team': 1},
    'Short': {'within_honesty_gate': True, 'active_time_s': 8.0, 'zones_pct': {'net': 75.0}, 'peak_speed_ms': 7.5, 'team': 1},
}
eng_card = {
    'ok': True,
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'points': [
        {'serve_t': 10.0 + i * 20.0, 'dead_t': 10.0 + i * 20.0 + (22.0 if i == 3 else 7.0), 'won': i % 2}
        for i in range(20)
    ],
}
sc_card = {
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'points': [
        {'serve_t': 10.0 + i * 20.0, 'dead_t': 18.0 + i * 20.0, 'sure': True, 'won': 1 if i < 9 else 0,
         'before': {'sets': [0, 0], 'games': [6, 6], 'points': ['0', '0']},
         'after': {'sets': [0, 1] if i == 15 else [0, 0], 'games': [6, 7] if i == 15 else [6, 6], 'points': ['7', '9']}}
        for i in range(16)
    ],
}
card = sb.build_proven_stats_card(eng_card, score_doc=sc_card, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats(mv_mix))
check(card is not None and card.get('animate') is True and card.get('stagger') == 0.55 and card.get('hold_after') == 2.0, card)
check(2 <= len(card['rows']) <= 6, card)
row_labels = [r[1] for r in card['rows']]
row_whos = [r[2] for r in card['rows']]
check('Longest rally' in row_labels and 'Most time at net' not in row_labels and 'Top court sprint' not in row_labels and 'Tie-break finish' in row_labels, card)
_calm17 = {k: v for k, v in mv_mix.items() if k not in ('Noisy', 'Short')}
check(['19.4 km/h', 'Top court sprint', 'Bo', 0] in sb.build_proven_stats_card(eng_card, score_doc=sc_card, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats(_calm17))['rows'], 'without the two players who can be faster, although nothing of theirs is good enough, Bo has the sprint')
check('Most time at net' in [r[1] for r in sb.build_proven_stats_card(eng_card, score_doc=sc_card, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats({k: v for k, v in mv_mix.items() if k != 'Noisy'}))['rows']], 'without the noisy player, who was more at the net, Ana has the tile')
check('Noisy' not in row_whos and 'Short' not in row_whos, card)

# prepare_fastreel_score keeps the animated proven stats card even when only a closing suffix of games is proven.
with tempfile.TemporaryDirectory() as td_suf:
    mdir_suf = os.path.join(td_suf, 'match')
    os.makedirs(mdir_suf)
    with open(os.path.join(mdir_suf, 'score-engine.json'), 'w') as f:
        json.dump(eng_suffix, f)
    with open(os.path.join(mdir_suf, 'stretches.json'), 'w') as f:
        json.dump({'stretches': [[0.0, 20.0]]}, f)
    with open(os.path.join(td_suf, 'film.json'), 'w') as f:
        json.dump({'clips': [[758.0, 778.0]]}, f)
    pts_suf = {'points': [{'id': 'c0', 'start_t': 3.0, 'serve_t': 5.0, 'dead_t': 16.0}]}
    req_suf = {'matches': [{'score': '6-0', 'title_a': 'Ana & Bo', 'title_b': 'Cy & Di'}]}
    prep_suf = sb.prepare_fastreel_score(mdir_suf, req_suf, pts_suf, include_numbers=True)
    check(prep_suf['score']['shown'] is True and 'card' in pts_suf and pts_suf['card'].get('animate') is True, (prep_suf, pts_suf))
    check('card' not in prep_suf['score']['stripped'], prep_suf['score'])

# 18. Pure stats_card_schedule timing check (without importing cv2/PIL).
import ast as _ast
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cards.py')) as _f:
    _tree = _ast.parse(_f.read())
_fn_node = next(n for n in _tree.body if isinstance(n, _ast.FunctionDef) and n.name == 'stats_card_schedule')
_ns = {}
exec(compile(_ast.Module(body=[_fn_node], type_ignores=[]), 'cards.py', 'exec'), _ns)
sched = _ns['stats_card_schedule'](6, lead=0.45, stagger=0.55, slide=0.42, hold_after=2.0, fade_out=0.25)
check(len(sched['tiles']) == 6 and sched['tiles'][0] == (0.45, 0.87) and sched['tiles'][5] == (3.2, 3.62), sched)
check(abs(sched['dur'] - 5.87) < 1e-6, sched)

# 19. Individual Serve pts won (NEVER team) + Fastest hit honesty gate.
bal_pts = []
for i in range(12):
    s_team = 0 if i < 6 else 1
    srv_name = 'Ana' if i < 6 else 'Cy'
    w_team = s_team if (i % 3 != 0) else (1 - s_team)
    bal_pts.append({'serve_t': 100.0 + i * 20.0, 'dead_t': 110.0 + i * 20.0, 'server': srv_name, 'before': {'games': [5, 5], 'serving': s_team}, 'after': {'games': [5, 5]}, 'won': w_team, 'sure': True})
for i in range(16):
    w_team = 1 if i < 9 else 0
    bal_pts.append({'serve_t': 400.0 + i * 15.0, 'dead_t': 408.0 + i * 15.0, 'before': {'games': [6, 6], 'serving': i % 2}, 'after': {'games': [6, 6]}, 'won': w_team, 'sure': True})
bal_eng = {'points': [{'serve_t': 10.0, 'dead_t': 38.0, 'won': 1, 'before': {'games': [1, 1], 'sets': [0, 0]}, 'after': {'games': [1, 2], 'sets': [0, 0]}}, *bal_pts]}
bal_card = sb.build_proven_stats_card(
    bal_eng,
    score_doc={'points': bal_pts, 'pairs': ['Pair A', 'Pair B']},
    pairs=['Ana & Bo', 'Cy & Di'],
    hardest_shot={'kmh': 118.4, 'who': 'Ana', 'team': 0, 'within_honesty_gate': True},
)
check(bal_card is not None and any(r[3] == 0 for r in bal_card['rows']) and any(r[3] == 1 for r in bal_card['rows']), bal_card)
check(all(not (r[1] == 'Serve pts won' and '&' in str(r[2])) for r in bal_card['rows']), f'Serve pts won must be individual, never a team: {bal_card}')
check(any(r[1] == 'Serve pts won' and r[2] in ('Ana', 'Cy') for r in bal_card['rows']), bal_card)
check(any(r[1] == 'Fastest hit' and r[0] == '118 km/h' and r[2] == 'Ana' for r in bal_card['rows']), bal_card)
bal_bad_shot = sb.build_proven_stats_card(
    bal_eng,
    score_doc={'points': bal_pts, 'pairs': ['Pair A', 'Pair B']},
    pairs=['Ana & Bo', 'Cy & Di'],
    hardest_shot={'kmh': 140.0, 'who': 'Ana', 'team': 0, 'within_honesty_gate': False},
)
check(all(r[1] != 'Fastest hit' for r in bal_bad_shot['rows']), bal_bad_shot)

ranked = sb.rank_best_rallies(bal_eng, score_doc={'points': bal_pts}, top_n=3)
check(len(ranked) == 3 and ranked[0]['serve_t'] == 10.0 and ranked[0]['dur_s'] == 28.0, ranked)

# 22. Relevant individual best-of stats ONLY (owner feedback 15 Dec 2026):
#     Serve pts won is strictly individual (never a team); Longest rally served is NEVER emitted;
#     Fastest hit, Most distance covered, Top court sprint, Most time at net, Most time at back, and individual
#     Serve pts won take priority, with clean match highlights (Longest rally, Average rally) filling up to 6.
md_4 = {'names': {'0': 'Ana', '1': 'Bo', '2': 'Cy', '3': 'Di'}, 'team': {'0': 0, '1': 0, '2': 1, '3': 1}}
spec_4 = [
    ('0', 0, [0, 0, 0, 0, 1], [10.0, 10.0, 10.0, 10.0, 10.0]),  # Ana: 80% Serve pts won
    ('1', 0, [0, 0, 1, 1, 1], [6.0, 6.0, 6.0, 6.0, 6.0]),       # Bo: 40% (< 50% threshold)
    ('2', 1, [1, 1, 1, 0, 0], [15.0, 15.0, 15.0, 15.0, 15.0]),  # Cy: 60% Serve pts won
    ('3', 1, [1, 1, 1, 0, 0], [9.5, 9.5, 9.5, 9.5, 9.5]),       # Di: 60% Serve pts won
]
eng_4 = {'ok': True, 'pairs': ['Ana & Bo', 'Cy & Di'], 'points': []}
sc_4 = {'pairs': ['Ana & Bo', 'Cy & Di'], 'points': []}
t_cur = 100.0
for pid, tm, wins, durs in spec_4:
    for w_pt, dur in zip(wins, durs):
        eng_4['points'].append({'serve_t': t_cur, 'dead_t': t_cur + dur, 'server': pid, 'won': w_pt})
        sc_4['points'].append({
            'serve_t': t_cur, 'dead_t': t_cur + dur, 'sure': True, 'won': w_pt,
            'before': {'sets': [0, 0], 'games': [3, 3], 'serving': tm},
            'after': {'sets': [0, 0], 'games': [3, 3]},
        })
        t_cur += 30.0
card_4 = sb.build_proven_stats_card(eng_4, score_doc=sc_4, pairs=['Ana & Bo', 'Cy & Di'], match_doc=md_4)
check(card_4 is not None and len(card_4['rows']) >= 4, card_4)
labs_4 = [r[1] for r in card_4['rows']]
whos_4 = [r[2] for r in card_4['rows']]
check('Serve pts won' in labs_4 and 'Ana' in whos_4, card_4['rows'])
check(all(not (r[1] == 'Serve pts won' and '&' in str(r[2])) for r in card_4['rows']), f'no team Serve pts won: {card_4["rows"]}')
check(all(bad not in labs_4 for bad in ('Longest rally served', 'Longest rallies', 'Most serve points', 'Toughest serve', 'Quickest points', 'Calmest pace', 'Least ground covered')), card_4['rows'])
check('Longest rally' in labs_4 and 'Average rally' in labs_4, f'clean match highlights fill remaining slots: {card_4["rows"]}')

# Movement best-of leaders across relevant categories (Ana net 62%, Bo back 55%, Cy distance 510m, Di sprint 21.6 km/h) -> all 4 win!
mv_4 = {
    'Ana': {'within_honesty_gate': True, 'active_time_s': 60.0, 'zones_pct': {'net': 62.0, 'no_mans_land': 20.0, 'back': 18.0}, 'peak_speed_ms': 4.5, 'distance_m': 420.0, 'team': 0},
    'Bo':  {'within_honesty_gate': True, 'active_time_s': 60.0, 'zones_pct': {'net': 20.0, 'no_mans_land': 25.0, 'back': 55.0}, 'peak_speed_ms': 4.2, 'distance_m': 310.0, 'team': 0},
    'Cy':  {'within_honesty_gate': True, 'active_time_s': 60.0, 'zones_pct': {'net': 45.0, 'no_mans_land': 30.0, 'back': 25.0}, 'peak_speed_ms': 5.2, 'distance_m': 510.0, 'team': 1},
    'Di':  {'within_honesty_gate': True, 'active_time_s': 60.0, 'zones_pct': {'net': 25.0, 'no_mans_land': 45.0, 'back': 30.0}, 'peak_speed_ms': 6.0, 'distance_m': 240.0, 'team': 1},
}
card_mv4 = sb.build_proven_stats_card({'ok': True, 'points': []}, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats(mv_4))
check(card_mv4 is not None, card_mv4)
whos_mv4 = [r[2] for r in card_mv4['rows']]
labs_mv4 = [r[1] for r in card_mv4['rows']]
check(all(p in whos_mv4 for p in ('Ana', 'Bo', 'Cy', 'Di')), f'all 4 positive category winners named: {card_mv4["rows"]}')
check({'Most distance covered', 'Top court sprint', 'Most time at net', 'Most time at back'}.issubset(set(labs_mv4)), card_mv4['rows'])
check(all(bad not in labs_mv4 for bad in ('Least ground covered', 'Calmest pace')), card_mv4['rows'])

# 23. 5 Hz binning removes 30 fps YOLO foot-box jitter (which inflated raw_dist & pinned margin at 0.136 > 0.10)
#     while keeping true running distance accurate and still rejecting noisy homography (rmse_m=0.55).
import movement as _mv2
raw_30fps = []
for f in range(600):   # 20 s at 30 fps moving smoothly 20 m along court with +/-0.05 m alternating frame jitter
    t_f = f / 30.0
    jit = 0.05 if (f % 2 == 0) else -0.05
    raw_30fps.append((t_f, 5.0 + jit, 10.0 + 1.0 * t_f + jit))
st_raw = _mv2.player_movement_stats([raw_30fps], rmse_m=0.18)
st_bin = _mv2.player_movement_stats([sb._bin_track_samples(raw_30fps, bin_s=0.20)], rmse_m=0.18)
st_bad_h = _mv2.player_movement_stats([sb._bin_track_samples(raw_30fps, bin_s=0.20)], rmse_m=0.55)
check(st_raw['margin'] > 0.10 and st_raw['within_honesty_gate'] is False, f'unbinned 30fps jitter should fail: {st_raw}')
check(st_bin['within_honesty_gate'] is True and st_bin['margin'] <= 0.08, f'5Hz binned track must pass cleanly: {st_bin}')
check(18.5 <= st_bin['distance_m'] <= 21.5, f'5Hz binned distance should match true 20 m: {st_bin}')
check(st_bad_h['within_honesty_gate'] is False, f'noisy homography must still fail honesty gate: {st_bad_h}')

# 24. 6-clip movement stats produce positive best-of player tiles
#     (including Most distance covered, Top court sprint, Most time at net, Most time at back) + match highlights up to 6.
mv_6clip = {
    'Ana': {'within_honesty_gate': True, 'active_time_s': 65.0, 'zones_pct': {'net': 2.0, 'no_mans_land': 30.0, 'back': 68.0}, 'peak_speed_ms': 5.97, 'distance_m': 55.0, 'team': 0},
    'Bo':  {'within_honesty_gate': True, 'active_time_s': 49.0, 'zones_pct': {'net': 3.0, 'no_mans_land': 42.0, 'back': 55.0}, 'peak_speed_ms': 2.81, 'distance_m': 38.0, 'team': 0},
    'Cy':  {'within_honesty_gate': True, 'active_time_s': 63.0, 'zones_pct': {'net': 28.0, 'no_mans_land': 40.0, 'back': 32.0}, 'peak_speed_ms': 4.11, 'distance_m': 58.0, 'team': 1},
    'Di':  {'within_honesty_gate': True, 'active_time_s': 55.0, 'zones_pct': {'net': 4.0, 'no_mans_land': 50.0, 'back': 46.0}, 'peak_speed_ms': 3.94, 'distance_m': 60.0, 'team': 1},
}
card_v7 = sb.build_proven_stats_card(eng_card, score_doc=sc_card, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats(mv_6clip))
check(card_v7 is not None and len(card_v7['rows']) == 6, card_v7)
v7_labs = [r[1] for r in card_v7['rows']]
check(len(set(v7_labs)) == 6, f'all 6 stat labels distinct: {card_v7["rows"]}')
check({'Top court sprint', 'Most distance covered', 'Most time at net', 'Most time at back'}.issubset(set(v7_labs)), card_v7['rows'])
check('Longest rally' in v7_labs and 'Tie-break finish' in v7_labs, f'match highlights stay in card: {card_v7["rows"]}')
check(all(bad not in v7_labs for bad in ('Calmest pace', 'Least ground covered', 'Toughest serve', 'Quickest points', 'Longest rally served')), card_v7['rows'])

# 25. Best-of-only rule on AH7c-style data (nobody >= 25% net, Bo 10.1 km/h): never shows <25% net or team Serve pts won,
#     caps unverified >45s merged rallies on Longest rally, and includes Most time at back + Most distance covered + Top court sprint!
mv_ah7c = {
    'Ana': {'within_honesty_gate': True, 'active_time_s': 65.0, 'zones_pct': {'net': 2.0, 'no_mans_land': 30.0, 'back': 68.0}, 'peak_speed_ms': 5.97, 'distance_m': 55.0, 'team': 0},
    'Bo':  {'within_honesty_gate': True, 'active_time_s': 49.0, 'zones_pct': {'net': 4.0, 'no_mans_land': 38.0, 'back': 58.0}, 'peak_speed_ms': 2.81, 'distance_m': 38.0, 'team': 0},
    'Cy':  {'within_honesty_gate': True, 'active_time_s': 63.0, 'zones_pct': {'net': 3.0, 'no_mans_land': 48.0, 'back': 49.0}, 'peak_speed_ms': 4.11, 'distance_m': 48.0, 'team': 1},
    'Di':  {'within_honesty_gate': True, 'active_time_s': 55.0, 'zones_pct': {'net': 5.0, 'no_mans_land': 35.0, 'back': 60.0}, 'peak_speed_ms': 3.94, 'distance_m': 60.0, 'team': 1},
}
eng_notb = {
    'ok': True,
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'points': [
        {'serve_t': 10.0 + i * 30.0, 'dead_t': 10.0 + i * 30.0 + (51.0 if i == 2 else (24.0 if i == 5 else 8.0)), 'won': i % 2}
        for i in range(22)
    ],
}
card_aplus = sb.build_proven_stats_card(eng_notb, score_doc={'points': bal_pts}, pairs=['Ana & Bo', 'Cy & Di'], movement_stats=exact_stats(mv_ah7c))
check(card_aplus is not None and len(card_aplus['rows']) == 6, card_aplus)
ap_labs = [r[1] for r in card_aplus['rows']]
ap_whos = [r[2] for r in card_aplus['rows']]
check(all(bad not in ap_labs for bad in ('Calmest pace', 'Least ground covered', 'Most time at net', 'Longest rally served')), f'no weak/worst stats: {card_aplus["rows"]}')
check('Bo' not in ap_whos, f'player with no best-of stat does not get negative dig: {card_aplus["rows"]}')
check({'Top court sprint', 'Most distance covered', 'Most time at back', 'Serve pts won', 'Longest rally'}.issubset(set(ap_labs)), card_aplus['rows'])
check(all(not (r[1] == 'Serve pts won' and '&' in str(r[2])) for r in card_aplus['rows']), f'Serve pts won strictly individual: {card_aplus["rows"]}')
lr_row = next(r for r in card_aplus['rows'] if r[1] == 'Longest rally')
check(lr_row[0] == '24s', f'unverified 51s merged audio span must not inflate Longest rally: {lr_row}')

# select_scored_stretches demotes 50s merged span below clean 18s and 14s single-point rallies.
sc_mrg = {
    'points': [
        {'serve_t': 100.0, 'dead_t': 150.0, 'before': {'sets': [0, 0], 'games': [1, 0], 'points': ['0', '0']}, 'after': {'sets': [0, 0], 'games': [1, 0], 'points': ['15', '0']}},
        {'serve_t': 200.0, 'dead_t': 218.0, 'before': {'sets': [0, 0], 'games': [2, 0], 'points': ['0', '0']}, 'after': {'sets': [0, 0], 'games': [2, 0], 'points': ['15', '0']}},
        {'serve_t': 300.0, 'dead_t': 314.0, 'before': {'sets': [0, 0], 'games': [3, 0], 'points': ['0', '0']}, 'after': {'sets': [0, 0], 'games': [3, 0], 'points': ['15', '0']}},
    ],
}
picked_mrg = sb.select_scored_stretches({'points': sc_mrg['points']}, sc_mrg, max_clips=2)
check(len(picked_mrg) == 2 and all(a >= 190.0 for a, _ in picked_mrg), f'50s merged span must be demoted below clean 18s/14s rallies: {picked_mrg}')

# 26. Unfinished final set (e.g. 6-3 4-5): final game 4-4 -> 4-5 must keep sets=[1, 0] (NOT falsely increment to [1, 1]!),
#     while a completed final set (5-3 -> 6-3) still increments sets to [1, 0].
eng_unf = {
    'ok': True,
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'final': '6-3 4-5',
    'points': [
        {'serve_t': 5000.0 + i * 15.0, 'dead_t': 5008.0 + i * 15.0, 'set': 2, 'won': 1, 'confidence': 0.95,
         'before': {'serving': 'Cy', 'sets': [1, 0], 'games': [4, 4]}}
        for i in range(4)
    ],
}
rows_unf = sb.build_score_rows(eng_unf)
check(rows_unf['points'][-1]['after']['sets'] == [1, 0] and rows_unf['points'][-1]['after']['games'] == [4, 5], rows_unf['points'][-1])
eng_fin = {
    'ok': True,
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'final': '6-3',
    'points': [
        {'serve_t': 2000.0 + i * 15.0, 'dead_t': 2008.0 + i * 15.0, 'set': 1, 'won': 0, 'confidence': 0.95,
         'before': {'serving': 'Ana', 'sets': [0, 0], 'games': [5, 3]}}
        for i in range(4)
    ],
}
rows_fin = sb.build_score_rows(eng_fin)
check(rows_fin['points'][-1]['after']['sets'] == [1, 0] and rows_fin['points'][-1]['after']['games'] == [6, 3], rows_fin['points'][-1])

# 27. Owner feedback (15 Dec 2026): Longest rally served is NEVER emitted; Longest rally appears cleanly once!
spec_dup = [
    ('0', 0, [0, 0, 0, 0, 1], [10.0, 10.0, 10.0, 10.0, 10.0]),  # Ana: 80% Serve pts won
    ('1', 0, [0, 0, 1, 1, 1], [15.0, 15.0, 15.0, 15.0, 15.0]),
    ('2', 1, [0, 1, 1, 0, 0], [32.0, 8.0, 8.0, 8.0, 8.0]),
    ('3', 1, [1, 1, 1, 0, 0], [9.0, 9.0, 9.0, 9.0, 9.0]),
]
eng_dup = {'ok': True, 'pairs': ['Ana & Bo', 'Cy & Di'], 'points': []}
sc_dup = {'pairs': ['Ana & Bo', 'Cy & Di'], 'points': []}
t_d = 200.0
for pid, tm, wins, durs in spec_dup:
    for w_pt, dur in zip(wins, durs):
        eng_dup['points'].append({'serve_t': t_d, 'dead_t': t_d + dur, 'server': pid, 'won': w_pt})
        sc_dup['points'].append({
            'serve_t': t_d, 'dead_t': t_d + dur, 'sure': True, 'won': w_pt,
            'before': {'sets': [0, 0], 'games': [2, 2], 'serving': tm},
            'after': {'sets': [0, 0], 'games': [2, 2]},
        })
        t_d += 40.0
card_dup = sb.build_proven_stats_card(eng_dup, score_doc=sc_dup, pairs=['Ana & Bo', 'Cy & Di'], match_doc=md_4)
check(card_dup is not None and len(card_dup['rows']) >= 4, card_dup)
dup_labs = [r[1] for r in card_dup['rows']]
check('Longest rally served' not in dup_labs and 'Longest rally' in dup_labs, f'must emit Longest rally once and never Longest rally served: {card_dup["rows"]}')

# 28. Step AH30a final-point handshake trim: when a clip holds the last point of a match (len(eng_pts) >= 4)
#     with a 5.4 s post-dead_t buffer containing the walk to the net, refine_fastreel_points trims end to
#     dead_t + 2.0 s (cutting ~3.4 s before the post-match greeting), while non-final clips keep dead_t + 3.5 s.
eng_end = {
    'ok': True,
    'points': [
        {'serve_t': 100.0, 'dead_t': 108.0, 'set': 1, 'won': 0},
        {'serve_t': 125.0, 'dead_t': 133.0, 'set': 1, 'won': 1},
        {'serve_t': 5027.7, 'dead_t': 5041.5, 'set': 2, 'won': 1},
        {'serve_t': 5057.6, 'dead_t': 5065.5, 'set': 2, 'won': 1},  # final match point!
    ],
}
st_end = [[0.0, 22.8], [22.8, 39.6]]
flm_end = [[5024.2, 5047.0], [5054.1, 5070.9]]
pts_end = {
    'points': [
        {'id': 'c0', 'start_t': 0.0, 'serve_t': 3.5, 'last_t': 16.5, 'dead_t': 17.3, 'end': 22.75, 'hits': [3.5, 6.0, 9.0, 12.0, 16.5]},
        {'id': 'c1', 'start_t': 22.8, 'serve_t': 26.3, 'last_t': 33.4, 'dead_t': 34.2, 'end': 39.55, 'hits': [26.3, 28.0, 30.0, 32.0, 33.4]},
    ],
}
sb.refine_fastreel_points(pts_end, engine=eng_end, stretches=st_end, film=flm_end)
c0_e, c1_e = pts_end['points']
check(abs(c0_e['end'] - (c0_e['dead_t'] + 3.5)) < 0.05, f'non-final clip should cap at dead_t + 3.5 s: {c0_e}')
check(abs(c1_e['end'] - (c1_e['dead_t'] + 2.0)) < 0.05, f'final match point must trim to dead_t + 2.0 s before net handshake: {c1_e}')

# 29. AH33 Clip 2 serve-start preservation: snap_serves_from_engine must NOT drag a ball_verified_serve 4 s backward
#     into pre-serve walking/talking, while still storing engine_serve_t so refine_fastreel_points matches the engine row!
pts_bv = [{'id': 'c0', 'start_t': 22.3, 'serve_t': 23.5, 'last_t': 35.0, 'dead_t': 35.75, 'end': 39.5, 'ball_verified_serve': True, 'hits': [23.5, 26.0, 29.0, 32.0, 35.0]}]
eng_bv = {'ok': True, 'points': [{'serve_t': 2985.3, 'dead_t': 3001.5, 'set': 2, 'won': 1}]}
st_bv = [[15.8, 41.0]]
flm_bv = [[2981.8, 3007.0]]
sn_bv, rem_bv = sb.snap_serves_from_engine(pts_bv, eng_bv, st_bv, flm_bv)
check(sn_bv == ['c0'] and abs(pts_bv[0]['serve_t'] - 23.5) < 0.01 and abs(pts_bv[0]['engine_serve_t'] - 19.3) < 0.05, pts_bv[0])
doc_bv = {'points': pts_bv}
sb.refine_fastreel_points(doc_bv, engine=eng_bv, stretches=st_bv, film=flm_bv)
check(abs(doc_bv['points'][0]['serve_t'] - 23.5) < 0.01 and abs(doc_bv['points'][0]['dead_t'] - 35.5) < 0.05, doc_bv['points'][0])

# 30. Owner Option 1 (15 Dec 2026) select_best_stretches: picks exciting 18-32 s marathons across BOTH sets
#     (including sets-only unsure games), rejects a boring 6.8 s routine net-error set point, and guarantees
#     multi-set balance + min_live_scored live-scored clips.
eng_opt1 = {
    'ok': True,
    'points': [
        {'serve_t': 1600.9, 'dead_t': 1628.9, 'set': 1, 'dp_game': 6, 'server': 'B1'},  # 28.0 s S1 G6 (sets-only)
        {'serve_t': 2429.8, 'dead_t': 2462.0, 'set': 1, 'dp_game': 8, 'server': 'B2'},  # 32.2 s S1 G8 (sets-only)
        {'serve_t': 2638.0, 'dead_t': 2644.8, 'set': 1, 'dp_game': 9, 'server': 'A1'},  # 6.8 s S1 G9 boring net-error set point!
        {'serve_t': 2985.3, 'dead_t': 2999.0, 'set': 2, 'dp_game': 1, 'server': 'B1'},  # 13.7 s S2 G1 (short live-scored)
        {'serve_t': 3451.2, 'dead_t': 3471.3, 'set': 2, 'dp_game': 3, 'server': 'B2'},  # 20.1 s S2 G3 (sets-only marathon)
        {'serve_t': 3698.1, 'dead_t': 3719.9, 'set': 2, 'dp_game': 4, 'server': 'A1'},  # 21.8 s S2 G4 (sets-only marathon)
        {'serve_t': 4301.3, 'dead_t': 4323.7, 'set': 2, 'dp_game': 7, 'server': 'B1'},  # 22.4 s S2 G7 (sets-only marathon)
        {'serve_t': 4989.8, 'dead_t': 5008.2, 'set': 2, 'dp_game': 9, 'server': 'B2'},  # 18.4 s S2 G9 (live-scored climax)
    ],
}
sc_opt1 = {
    'points': [
        {'serve_t': 1600.9, 'dead_t': 1628.9, 'sure': True, 'before': {'sets': [0, 0]}, 'after': {'sets': [0, 0]}},
        {'serve_t': 2429.8, 'dead_t': 2462.0, 'sure': True, 'before': {'sets': [0, 0]}, 'after': {'sets': [0, 0]}},
        {'serve_t': 2638.0, 'dead_t': 2644.8, 'sure': True, 'before': {'sets': [0, 0], 'games': [5, 3], 'points': ['40', '15']}, 'after': {'sets': [1, 0], 'games': [6, 3], 'points': ['0', '0']}},
        {'serve_t': 2985.3, 'dead_t': 2999.0, 'sure': True, 'before': {'sets': [1, 0], 'games': [0, 0], 'points': ['0', '0']}, 'after': {'sets': [1, 0], 'games': [0, 0], 'points': ['0', '15']}},
        {'serve_t': 3451.2, 'dead_t': 3471.3, 'sure': True, 'before': {'sets': [1, 0]}, 'after': {'sets': [1, 0]}},
        {'serve_t': 3698.1, 'dead_t': 3719.9, 'sure': True, 'before': {'sets': [1, 0]}, 'after': {'sets': [1, 0]}},
        {'serve_t': 4301.3, 'dead_t': 4323.7, 'sure': True, 'before': {'sets': [1, 0]}, 'after': {'sets': [1, 0]}},
        {'serve_t': 4989.8, 'dead_t': 5008.2, 'sure': True, 'before': {'sets': [1, 0], 'games': [4, 4], 'points': ['30', '30']}, 'after': {'sets': [1, 0], 'games': [4, 4], 'points': ['30', '40']}},
    ],
}
best_opt1_2 = sb.select_best_stretches(eng_opt1, sc_opt1, max_clips=6, min_live_scored=2)
check(len(best_opt1_2) == 6, best_opt1_2)
check(any(a <= 1600.9 <= b for a, b in best_opt1_2) and any(a <= 2429.8 <= b for a, b in best_opt1_2), f'S1 marathons missing: {best_opt1_2}')
check(not any(a <= 2638.0 <= b for a, b in best_opt1_2), f'boring 6.8s set point must not be picked: {best_opt1_2}')
check(any(a <= 2985.3 <= b for a, b in best_opt1_2) and any(a <= 4989.8 <= b for a, b in best_opt1_2), f'explicit min_live_scored=2 keeps both live-scored clips: {best_opt1_2}')

# 31. AH36 Clip 4 (+7.73 s chain shift): ball_verified_serve with engine_serve_t keeps serve_t=114.6 and tight 1.2s lead (start_t=113.4).
pts_bv2 = [{
    'id': 'c0', 'start_t': 113.4, 'serve_t': 114.6, 'engine_serve_t': 106.87,
    'last_t': 127.9, 'dead_t': 128.65, 'end': 132.15,
    'ball_verified_serve': True, 'hits': [114.6, 117.0, 120.5, 124.0, 127.9],
}]
eng_bv2 = {'points': [{'serve_t': 3698.12, 'dead_t': 3719.90, 'set': 2}]}
st_bv2 = [[103.37, 134.19]]
flm_bv2 = [[3694.62, 3725.44]]
sn_bv2, rem_bv2 = sb.snap_serves_from_engine(pts_bv2, eng_bv2, st_bv2, flm_bv2)
check(sn_bv2 == ['c0'] and abs(pts_bv2[0]['serve_t'] - 114.6) < 0.01 and abs(pts_bv2[0]['engine_serve_t'] - 106.87) < 0.05, pts_bv2[0])
doc_bv2 = {'points': pts_bv2}
sb.refine_fastreel_points(doc_bv2, engine=eng_bv2, stretches=st_bv2, film=flm_bv2)
check(abs(doc_bv2['points'][0]['serve_t'] - 114.6) < 0.01 and abs(doc_bv2['points'][0]['start_t'] - 113.4) < 0.05, doc_bv2['points'][0])

# 32. AH42 default select_best_stretches (min_live_scored=1): picks 20.1 s marathon (3451.2) over short live clip (2985.3)
#     while still keeping the live-scored climax (4989.8).
best_opt1_def = sb.select_best_stretches(eng_opt1, sc_opt1, max_clips=6)
check(len(best_opt1_def) == 6, best_opt1_def)
check(any(a <= 3451.2 <= b for a, b in best_opt1_def) and any(a <= 4989.8 <= b for a, b in best_opt1_def), f'default min_live_scored=1 must pick 20.1s marathon + climax: {best_opt1_def}')
check(not any(a <= 2985.3 <= b for a, b in best_opt1_def), f'short S2 G1 clip must not beat 20.1s marathon: {best_opt1_def}')

# 33. AH42 ball_verified_dead protection: refine_fastreel_points must NOT stretch a ball-split single point back across Point 2.
pts_split = [{
    'id': 'c0', 'start_t': 39.67, 'serve_t': 40.87, 'engine_serve_t': 40.5,
    'last_t': 54.0, 'dead_t': 54.5, 'end': 57.0,
    'ball_verified_serve': True, 'ball_verified_dead': True,
    'hits': [40.87, 44.0, 48.0, 52.0, 54.0],
}]
eng_split = {'points': [{'serve_t': 2429.8, 'dead_t': 2462.0, 'set': 1}]}
st_split = [[37.0, 76.0]]
flm_split = [[2426.3, 2465.3]]
doc_split = {'points': pts_split}
sb.refine_fastreel_points(doc_split, engine=eng_split, stretches=st_split, film=flm_split)
check(abs(doc_split['points'][0]['dead_t'] - 54.5) < 0.05 and doc_split['points'][0]['end'] <= 58.5, f'ball_verified_dead must stay at Point 1 dead ball: {doc_split["points"][0]}')

# 34. AH42 spoken game_calls anchor in honest.tiers(): a sandwiched sure game anchored by a verified spoken game call
#     (e.g. Set 2 G7 "4-2") has mathematically invariant cumulative games and appears in proven_games!
import honest as _hon
eng_anc = {
    'ok': True,
    'pairs': ['Ana & Bo', 'Cy & Di'],
    'final': '4-2',
    'locks': [{'set': 1, 'game_calls': {'3': [2, 1]}}],
    'points': [],
}
for gi, (gm_b, w_g, gm_m) in enumerate([
    ([0, 0], 0, 5.0),   # G1 sure (anchored at 0)
    ([1, 0], 0, 0.5),   # G2 unsure
    ([2, 0], 1, 0.5),   # G3 unsure
    ([2, 1], 0, 5.0),   # G4 sure AND anchored at 3 by spoken call "2-1"!
    ([3, 1], 1, 0.5),   # G5 unsure
    ([3, 2], 0, 5.0),   # G6 sure (anchored at end 6)
]):
    for pi in range(4):
        st_t = 100.0 + gi * 100.0 + pi * 15.0
        eng_anc['points'].append({
            'serve_t': st_t, 'dead_t': st_t + 6.0, 'set': 1, 'won': w_g,
            'game_margin': gm_m, 'confidence': 0.95,
            'before': {'serving': gi % 2, 'sets': [0, 0], 'games': list(gm_b)},
        })
tier_anc = _hon.tiers(['4-2'], None, engine=eng_anc, rows=sb.build_score_rows(eng_anc))
check(400.0 in tier_anc['proven_games'], f'spoken game_call anchor must prove G4 cumulative games: {tier_anc}')
check(200.0 not in tier_anc['proven_games'] and 500.0 not in tier_anc['proven_games'], f'unsure games stay excluded: {tier_anc}')

# 36. v9 normalize_reel_titles: downgrades short/medium Marathon rally labels & caps Marathon rally at max 1 per reel
pts_titles = {
    'points': [
        {'id': 'c0', 'serve_t': 10.0, 'dead_t': 21.7, 'hits': list(range(10)), 'title': 'Marathon rally'},   # 11.7s -> ''
        {'id': 'c1', 'serve_t': 40.0, 'dead_t': 61.5, 'hits': list(range(15)), 'title': 'Marathon rally'},   # 21.5s -> Long rally
        {'id': 'c2', 'serve_t': 80.0, 'dead_t': 110.0, 'hits': list(range(20)), 'title': 'Marathon rally'},  # 30.0s -> Long rally (2nd longest)
        {'id': 'c3', 'serve_t': 140.0, 'dead_t': 175.0, 'hits': list(range(24)), 'title': 'Marathon rally'}, # 35.0s -> Marathon rally (longest!)
    ],
}
t_changes = sb.normalize_reel_titles(pts_titles)
check(len(t_changes) == 3, f'expected 3 title fixes: {t_changes}')
check(pts_titles['points'][0]['title'] == '', f'c0 11.7s must clear title: {pts_titles["points"][0]}')
check(pts_titles['points'][1]['title'] == 'Long rally', f'c1 21.5s must downgrade to Long rally: {pts_titles["points"][1]}')
check(pts_titles['points'][2]['title'] == 'Long rally', f'c2 30.0s must cap to Long rally: {pts_titles["points"][2]}')
check(pts_titles['points'][3]['title'] == 'Marathon rally', f'c3 35.0s keeps Marathon rally: {pts_titles["points"][3]}')

# 37. v9 extend_active_tail_from_ball: extends c5 ending mid-point while cross-court flight continues past end_t!
import reel_qa as rq
with tempfile.TemporaryDirectory() as td_ex:
    fl_c5 = [{'pts': [[int(round((197.66 - 170.0) * 60)) + k * 2, 420.0 + 40.0 * k, 540.0, 5, 50] for k in range(24)], 'body': 0.0}]
    pts_c5 = {'points': [{'id': 'c5', 'serve_t': 178.0, 'last_t': 194.0, 'dead_t': 194.79, 'end': 198.29, 'hits': [178.0, 193.5]}]}
    ext_res = sb.extend_active_tail_from_ball(
        pts_c5, td_ex, stretches=[[0, 10]] * 5 + [[170.0, 203.0]],
        flights_by_clip={'c5': (fl_c5, 170.0, 60.0)},
    )
    check(len(ext_res) == 1 and pts_c5['points'][0]['end'] >= 200.5, f'c5 must extend past active flight 198.43: {ext_res}, {pts_c5}')
    mc_chk = rq.check_midpoint_cut(pts_c5['points'][0]['hits'], fl_c5, 170.0, 60.0, pts_c5['points'][0]['end'])
    check(mc_chk['ok'], f'extended c5 must pass check_midpoint_cut: {mc_chk}')

# 38. AH117 regression: prefer_ball3d=False ignores stale ball3d/ and reads fresh ball4k/ to extend c2 tail!
try:
    import numpy as _np_sb
except ImportError:
    _np_sb = None
if _np_sb is not None:
    with tempfile.TemporaryDirectory() as td_c2:
        os.makedirs(os.path.join(td_c2, 'ball3d'), exist_ok=True)
        os.makedirs(os.path.join(td_c2, 'ball4k'), exist_ok=True)
        # Stale ball3d has NO flight near 105.32; fresh ball4k DOES have an active cross-court flight ending at 105.32!
        fl_stale = [{'pts': [[30, 500.0, 500.0, 5, 50], [40, 750.0, 500.0, 5, 50], [50, 900.0, 500.0, 5, 50], [60, 1050.0, 500.0, 5, 50]], 'body': 0.0}]
        fl_fresh = [{'pts': [[int(round((104.80 - 75.0) * 30)) + k, 420.0 + 35.0 * k, 520.0, 5, 50] for k in range(16)], 'body': 0.0}]
        _np_sb.savez_compressed(os.path.join(td_c2, 'ball3d', 'c2.npz'), t0=75.0, fps=30.0, flights=json.dumps(fl_stale))
        _np_sb.savez_compressed(os.path.join(td_c2, 'ball4k', 'c2.npz'), t0=75.0, fps=30.0, flights=json.dumps(fl_fresh))
        pts_c2 = {'points': [{'id': 'c2', 'serve_t': 79.9, 'last_t': 101.83, 'dead_t': 101.83, 'end': 105.33}]}
        ext_c2 = sb.extend_active_tail_from_ball(pts_c2, td_c2, stretches=[[0, 10], [10, 20], [75.0, 108.0]], prefer_ball3d=False)
        check(len(ext_c2) == 1 and pts_c2['points'][0]['dead_t'] >= 106.0 and pts_c2['points'][0]['end'] >= 107.0,
              f'prefer_ball3d=False must extend c2 from fresh ball4k even when stale ball3d exists: {ext_c2}, {pts_c2}')
else:
    import inspect as _insp_sb
    check('prefer_ball3d' in _insp_sb.signature(sb.extend_active_tail_from_ball).parameters, 'extend_active_tail_from_ball must accept prefer_ball3d')
    check('prefer_ball3d' in _insp_sb.signature(sb.trim_dead_tail_from_ball_and_tracks).parameters, 'trim_dead_tail_from_ball_and_tracks must accept prefer_ball3d')
# 26. The court file (court_file.py): a player's place comes from the camera of that film time; no place where the phone moved. Only an exact
#     court gives a tile that stands on the court.
import court_file as _cf26
import math
_c26 = {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': [-0.4, -0.3, 0.5], 'k1': 0.0, 'size': [1920, 1080]}
_blk26 = lambda a, b, d, n: {'t0': a, 't1': b, 't': (a + b) / 2.0, 'ypr_delta': d, 'n': 9, 'piece': n}
_cover26 = lambda drift: {'err_floor_at': [[0.0, 10.0], [0.0, 20.0]], 'pieces': [{'t0': b['t0'], 't1': b['t1'], 'err_floor': [[[3.0, 4.0]] * 2] * 2} for b in drift]}
_two26 = [_blk26(0.0, 99.0, [0.0, 0.0, 0.0], 0), _blk26(101.0, 200.0, [0.5, -0.3, 0.4], 1)]
_drift26 = {'accuracy': 'exact', 'camera': _c26, 'usable_s': [0.0, 200.0], 'drift': _two26, **_cover26(_two26)}
_eng26 = {'points': [{'serve_t': 100.0 + 30 * k, 'dead_t': 110.0 + 30 * k, 'won': 0} for k in range(3)]}
_md26 = {'names': {'1': 'Ana'}, 'team': {'1': 0}}
def _card26(mdir, md, rule=True):
    """rule: with `_feet_jump`, or as if every reading of the feet agreed with those next to it."""
    gone, no, was = {}, [], sb._feet_jump
    if not rule: sb._feet_jump = lambda rows: {math.floor(r[0] / sb.HELD_BIN_S): 0.0 for r in rows if r[1] is not None}
    try: st = sb._compute_track_movement_stats(mdir, md, dropped=gone)
    finally: sb._feet_jump = was
    hit = sb._compute_hardest_shot(mdir, md, refused=no)
    card = sb.build_proven_stats_card(_eng26, movement_stats=st, hardest_shot=hit, match_doc=md, movement_dropped=gone)
    return st, gone, {r[1]: r for r in (card or {}).get('rows', [])}, sb.tiles_absent(card, [] if hit else no, st, gone)
def _stricter26(got, free):
    """The rule of the feet never makes anything better. got, free: `_card26` with the rule and without it."""
    (st, gone, tiles, _), (st0, gone0, tiles0, _) = got, free
    for n, a in st.items():
        b = st0.get(n)
        check(b is not None, f'{n} passes a limit only with the rule: {gone0}')
        for k in ('distance_m', 'active_time_s', 'peak_speed_ms', 'peak_all_ms'): check(a[k] <= b[k], f'{n}: {k} {b[k]} -> {a[k]}')
        for k in ('margin', 'left_out', 'path_most'): check(a[k] is None or a[k] >= b[k], f'{n}: {k} {b[k]} -> {a[k]}')
        for z, v in a['zones_unsure'].items(): check(v >= b['zones_unsure'][z], f'{n}: {z} not sure {b["zones_unsure"][z]} -> {v}')
    for label, r in tiles.items():
        check(label in tiles0 and r[2] == tiles0[label][2], f'a new tile: {r}, without the rule {tiles0}')
        if label in ('Top court sprint', 'Most distance covered'): check(_shown26(r) <= _shown26(tiles0[label]), f'{tiles0[label]} -> {r}')
_shown26 = lambda r: float(re.match(r'[0-9.]+', r[0])[0])      # the number on a tile
def _turn26(doc):
    """The same court file with the camera at the other back glass: the court turned by 180 degrees about its middle. Every picture stays the same."""
    turn = lambda c: {**c, 'C': [10.0 - c['C'][0], 20.0 - c['C'][1], c['C'][2]], 'ypr': [c['ypr'][0] + 180.0, *c['ypr'][1:]]}
    doc = {**doc, **{k: turn(doc[k]) for k in ('camera', 'camera_4k') if k in doc}}
    if 'cameras' in doc: doc['cameras'] = [turn(c) for c in doc['cameras']]
    if 'err_floor_at' in doc: doc['err_floor_at'] = [[m - v for v in at[::-1]] for m, at in zip((10.0, 20.0), doc['err_floor_at'])]
    if 'pieces' in doc: doc['pieces'] = [{**p, 'err_floor': [row[::-1] for row in p['err_floor'][::-1]]} for p in doc['pieces']]
    return doc
def _same26(a, b, near=0.12):
    """Two numbers, lists or dicts that differ by no more than their rounding."""
    if isinstance(a, dict): return isinstance(b, dict) and a.keys() == b.keys() and all(_same26(a[k], b[k], near) for k in a)
    if isinstance(a, (list, tuple)): return isinstance(b, (list, tuple)) and len(a) == len(b) and all(_same26(x, y, near) for x, y in zip(a, b))
    return a == b or None not in (sb._num(a), sb._num(b)) and abs(a - b) <= near
RULED26, TURNED26 = [], []
def _turned26(mdir, md, got):
    """The camera at the other back glass gives the same numbers and the same tiles (the hit aside: ball3d/ has places on the court)."""
    path = os.path.join(mdir, 'court.json')
    try: text = open(path).read(); doc = json.loads(text); new = _turn26(doc)
    except (OSError, ValueError, LookupError, TypeError, AttributeError): return
    if doc.get('accuracy') != 'exact': return
    try:
        json.dump(new, open(path, 'w')); other = _card26(mdir, md)
    finally: open(path, 'w').write(text)
    bare = lambda x: {n: {k: v for k, v in d.items() if k != 'sprint_feet'} for n, d in x.items()}      # of two equal steps the rounding picks one; the tile below still needs its two readings
    for a, b in zip(map(bare, got[:2]), map(bare, other[:2])): check(_same26(a, b), f'the other back glass: {a} -> {b}')
    tiles = [{k: v for k, v in x.items() if k != 'Fastest hit'} for x in (got[3], other[3])]
    check(tiles[0].keys() == tiles[1].keys(), f'the other back glass: {tiles}'); TURNED26.append(sorted(got[0]))
def _all26(mdir, md):
    """-> (movement numbers, dropped players, the card's rows by label, tiles_absent) of a match folder. Each folder that comes through here is also read without the rule of the
    feet, and with its camera at the other back glass."""
    got = _card26(mdir, md); _stricter26(got, _card26(mdir, md, rule=False)); RULED26.append(sorted(got[0])); _turned26(mdir, md, got)
    return got
with tempfile.TemporaryDirectory() as td26:
    import ball_3d as _b26
    _w26 = lambda n, x: json.dump(x, open(os.path.join(td26, n), 'w'))
    _late = _b26.camera_from_court_json({'camera': dict(_c26, ypr=[0.1, -0.6, 0.9])})[0]
    _uv26 = _late.project((3.0, 15.0, 0.0))
    _w26('court.json', _drift26)
    _f26, _why26 = sb._floor_at(td26)
    _p26 = _f26(_uv26[0], _uv26[1], 150.0)
    check(abs(_p26[0] - 3.0) < 1e-3 and abs(_p26[1] - 15.0) < 1e-3 and _why26 is None, f'the camera of 150 s: {_p26}')
    check(abs(_f26(_uv26[0], _uv26[1], 50.0)[1] - 15.0) > 0.3, 'the camera of 50 s is another one')
    check(_f26(_uv26[0], _uv26[1], 100.0) is None and _f26(_uv26[0], _uv26[1], 201.0) is None, 'no camera at the knock and past usable_s')
    # a player who stands still while the phone is knocked has not moved
    _cam0 = _b26.camera_from_court_json({'camera': _c26})[0]
    _box = lambda c: (lambda q: [q[0] - 20, q[1] - 150, q[0] + 20, q[1]])(c.project((3.0, 15.0, 0.0)))
    os.makedirs(os.path.join(td26, 'tracks'))
    _w26('tracks/c1.json', {'t0': 85.0, 'fps': 10.0, 'frames': 300, 'players': {'1': {'f': list(range(300)), 'box': [_box(_cam0 if k < 150 else _late) for k in range(300)]}}})
    _st = sb._compute_track_movement_stats(td26, _md26)
    check(_st['Ana']['distance_m'] < 0.5, f'no metres from a knock: {_st}')
    # the same run on every kind of court: 2 m/s, then 6 m/s across the court. Only the exact court gives a tile
    _at26 = lambda k: (1.0 + abs((0.2 * k) % 16.0 - 8.0) if k < 200 else 1.0 + abs((0.6 * k) % 16.0 - 8.0), 12.0 if k < 200 else min(15.0, 12.0 + 0.2 * (k - 200)))      # to Y 15 at 2 m/s: the step of 3 m in 0.1 s that was here before is no step of a body, and its noise would refuse the sprint
    _q26 = [_cam0.project((*_at26(k), 0.0)) for k in range(300)]
    _w26('tracks/c1.json', {'t0': 0.0, 'fps': 10.0, 'frames': 300, 'det_every': 2, 'players': {'1': {'f': list(range(300)), 'box': [[q[0] - 20, q[1] - 150, q[0] + 20, q[1]] for q in _q26]}}})
    os.makedirs(os.path.join(td26, 'ball3d'))
    _w26('ball3d/summary.json', {'ok': True, 'shots': [{'speed_kmh': 112.0, 'reproj_px': 1.2, 'n_obs': 15, 'hitter': '1', 'clip': 'c0', 't0': 5.0, 't1': 5.4}]})
    _w26('ball3d/c0.json', {'camera': _c26, 'arcs': [{'t0': 5.0, 't1': 5.4, 'p0': [5.0, 14.0, 1.0], 'p1': [5.0, 6.0, 1.0]}]})
    _hand26 = {'FAR_L0': 735, 'FAR_R0': 1180, 'FAR_TOP_Y': 500, 'POST_L': 510, 'POST_R': 1404, 'NET_FOOT_Y': 570, 'H': [[100.0, 0.0, 460.0], [0.0, 50.0, 200.0], [0.0, 0.0, 1.0]]}
    _still26 = {**_drift26, 'drift': [_blk26(0.0, 200.0, [0.0, 0.0, 0.0], 0)]}
    _still26.update(_cover26(_still26['drift']))
    _w26('court.json', _still26)
    _st, _, _tl, _ab = _all26(td26, _md26)
    check(set(_tl) >= set(COURT_TILES) - {'Most time at back'} and set(_ab) == {'Most time at back'}, f'an exact court: {_st} {_tl} {_ab}')
    for _name, _court in (('coarse', _cf26.coarse(_still26)), ('an old file', {'camera': _c26, 'confidence': 0.7}), ('drawn by hand', _hand26), ('no file', None)):
        _w26('court.json', _court); _w26('court-H.json', {'H': _hand26['H']}); _w26('court-find.json', {'checks': {'rms': 2.0}})
        _st, _, _tl, _ab = _all26(td26, _md26)
        check(_st == {} and not set(_tl) & set(COURT_TILES) and _ab == dict.fromkeys(COURT_TILES, 'court not exact'), f'{_name}: {_st} {_tl} {_ab}')
    _w26('court.json', dict(_still26, camera={k: v for k, v in _c26.items() if k != 'size'}))
    check(set(_all26(td26, _md26)[2]) & {'Most distance covered'}, 'an old file that does not say its size is for 1920x1080')
    for _size in ([3840, 2160], [1280, 720], [], [1920], [1920, 1080, 1], [1920, None], [1920, float('nan')]):      # the boxes of tracks/ are in a 1920x1080 picture
        _w26('court.json', dict(_still26, camera=dict(_c26, size=_size)))
        _st, _, _tl, _ab = _all26(td26, _md26)
        check(sb._floor_at(td26) == (None, 'the court is for another picture size') and _st == {} and _ab == dict.fromkeys(COURT_TILES, 'the court is for another picture size'), (_size, _st, _ab))
    # a match in a variant folder (v8d/) reads the court of the match/ beside it
    _v26 = os.path.join(td26, 'film', 'v8d', 'match'); os.makedirs(_v26); os.makedirs(os.path.join(td26, 'film', 'match'))
    json.dump(_still26, open(os.path.join(td26, 'film', 'match', 'court.json'), 'w'))
    check(sb._floor_at(_v26)[1] is None, 'the court of the match folder beside it')

# 27. A whole-film reel folder: tracks/ and ball/ count in clip time (the clock of proxy.mp4), the court in film time.
#     film.json and stretches.json: the first two clips of a real folder (m6s1-v7).
_film27 = {'clips': [[2698.87, 2722.327], [2850.28, 2880.277]]}
_str27 = {'stretches': [[0.0, 23.457], [23.457, 53.453]], 'fps': 59.94005994005994, 'scale': 2}
_turn27 = [0.5, -0.3, 0.4]
def _folder27(td, drift, usable, c0=False):
    """A reel folder with a track of clip c1: the tracker holds Ana in each picture of 23 s. c0: with a clip before it, which has no track file."""
    mdir = os.path.join(td, 'match')
    os.makedirs(os.path.join(mdir, 'tracks'))
    json.dump(_film27, open(os.path.join(td, 'film.json'), 'w'))
    json.dump({**_str27, 'stretches': [[0.0 if c0 else 23.457, 23.457], _str27['stretches'][1]]}, open(os.path.join(mdir, 'stretches.json'), 'w'))
    json.dump({'accuracy': 'exact', 'accuracy_px': 1.3, 'camera': _c26, 'usable_s': usable, 'drift': drift, **_cover26(drift)}, open(os.path.join(mdir, 'court.json'), 'w'))
    cam = _b26.camera_from_court_json({'camera': dict(_c26, ypr=[a + b for a, b in zip(_c26['ypr'], _turn27)])})[0]
    run = []
    for k in range(230):       # 2 m/s across the court and back, 23 s
        q = cam.project((3.0 + abs((0.2 * k) % 8.0 - 4.0), 15.0, 0.0))
        run.append([q[0] - 20, q[1] - 150, q[0] + 20, q[1]])
    json.dump({'t0': 23.51, 'fps': 10.0, 'frames': 230, 'players': {'1': {'f': list(range(230)), 'box': run}}}, open(os.path.join(mdir, 'tracks', 'c1.json'), 'w'))
    return mdir, cam
for _name, _drift, _use in (('usable late in the film', [_blk26(705.0, 4430.0, _turn27, 0)], [705.0, 4430.0]),
                            ('usable from the start', [_blk26(0.0, 700.0, [9.0, 9.0, 9.0], 0), _blk26(701.0, 4430.0, _turn27, 1)], [0.0, 4430.0])):
    with tempfile.TemporaryDirectory() as td27:
        _m27, _cam27 = _folder27(td27, _drift, _use)
        _q = _cam27.project((3.0, 15.0, 0.0))
        _st = sb._compute_track_movement_stats(_m27, _md26)
        check(_st and 35.0 < _st["Ana"]["distance_m"] < 46.0 and _st['Ana']['zones_pct']['no_mans_land'] == 100.0, f'{_name}: the camera of the film time: {_st}')
        _f27, _ = sb._floor_at(_m27)
        _p27 = _f27(_q[0], _q[1], 30.0, 'c1')
        check(_p27 and abs(_p27[0] - 3.0) < 1e-3 and abs(_p27[1] - 15.0) < 1e-3, f'{_name}: {_p27}')
        check(_f27(_q[0], _q[1], 30.0, 'c7') is None, 'a clip without a place in the film has no camera')
        # the floor's error is the one that the exact file states for the film time and the place
        _doc27 = json.load(open(os.path.join(_m27, 'court.json')))
        _tab27 = lambda k: [[[3.0 * k, 4.0 * k]] * 2, [[6.0 * k, 8.0 * k]] * 2]
        _doc27.update(err_floor_at=[[0.0, 10.0], [10.0, 20.0]],
                      pieces=[{'t0': b['t0'], 't1': b['t1'], 'err_floor': _tab27(5 if len(_drift) == 2 and i == 0 else 2)} for i, b in enumerate(_drift)])
        json.dump(_doc27, open(os.path.join(_m27, 'court.json'), 'w'))
        _e27 = sb._floor_error(_m27)
        check(_e27('c1', 30.0, 5.0, 10.0) == (0.06, 0.08) and _e27('c1', 30.0, 5.0, 20.0) == (0.12, 0.16) and _e27('c1', 30.0, 5.0, 9.9) is None and _e27('c7', 30.0, 5.0, 10.0) is None, _name)
        _st2 = sb._compute_track_movement_stats(_m27, _md26)
        check(_st2 and {k: v for k, v in _st2['Ana'].items() if k not in ('margin', 'path_most')} == {k: v for k, v in _st['Ana'].items() if k not in ('margin', 'path_most')}
              and abs(_st2['Ana']['margin'] - _st['Ana']['margin'] - (0.15 - 0.06) / 5) < 0.0011, f'the same numbers, the margin of the stated error: {_st} {_st2}')
        _doc27.update(err_floor_at=None); json.dump(_doc27, open(os.path.join(_m27, 'court.json'), 'w')); _g27 = {}
        check(sb._compute_track_movement_stats(_m27, _md26, dropped=_g27) == {} and _g27['Ana']['why'] == 'place not covered', f'an exact file that states no error on the floor gives no metres: {_g27}')
        json.dump({**_doc27, **_cover26(_drift)}, open(os.path.join(_m27, 'court.json'), 'w'))
        os.remove(os.path.join(td27, 'film.json'))
        check(sb._compute_track_movement_stats(_m27, _md26) == {}, 'clip time whose film time is not known is not read as film time')
# 28. The fastest hit: only from the 3D ball, on an exact court, for a film time and for places which that court covers.
_shot28 = lambda clip, t, kmh: {'clip': clip, 't0': t, 't1': t + 0.4, 'speed_kmh': kmh, 'reproj_px': 0.9, 'n_obs': 15, 'hitter': '1'}
def _hit28(shots, p0=(5.0, 14.0, 1.0), court=None, cam=None, film=True, refused=None, big=False, p1=None, names=None):
    """The fastest hit of a reel folder with those 3D shots, each from p0 to 8 m nearer (or to p1). The phone was knocked at 2858 to 2862 s of the film.
    The 3D ball of a clip has the camera of its last shot (cam: changes to it), rounded as ball_3d.py writes it."""
    with tempfile.TemporaryDirectory() as td:
        drift = [_blk26(0.0, 2858.0, [0.0, 0.0, 0.0], 0), _blk26(2862.0, 4430.0, _turn27, 1)]
        mdir, _ = _folder27(td, drift, [0.0, 4430.0], c0=True)
        doc = json.load(open(os.path.join(mdir, 'court.json')))
        row = lambda e: [e, e, e]
        doc.update(err_floor_at=[[0.0, 5.0, 10.0], [0.0, 3.0, 10.0, 20.0]],        # cm; the camera does not see the floor before Y 3 m
                   pieces=[{'t0': b['t0'], 't1': b['t1'], 'err_floor': [row(None), *[row([30.0, 40.0] if big else e) for e in ([3.0, 4.0], [3.0, 4.0], [9.0, 12.0])]]} for b in drift])
        json.dump({**doc, **(court or {})}, open(os.path.join(mdir, 'court.json'), 'w'))
        if not film: os.remove(os.path.join(td, 'film.json'))
        os.makedirs(os.path.join(mdir, 'ball3d'))
        json.dump({'ok': True, 'shots': shots}, open(os.path.join(mdir, 'ball3d', 'summary.json'), 'w'))
        for c in {s['clip'] for s in shots}:
            late = [s for s in shots if s['clip'] == c][-1]['t0'] + (2698.87 if c == 'c0' else 2850.28 - 23.457)
            of = _b26.camera_from_court_json({'camera': _cf26.camera_at({**doc, 'accuracy': 'exact'}, late if not 2858.0 <= late <= 2862.0 else 0.0)})[0].to_dict()
            json.dump({'camera': {**of, **(cam or {})}, 'arcs': [{'t0': s['t0'], 't1': s['t1'], 'p0': list(p0), 'p1': list(p1 or [p0[0], p0[1] - 8.0, 1.0])} for s in shots if s['clip'] == c]},
                      open(os.path.join(mdir, 'ball3d', c + '.json'), 'w'))
        return sb._compute_hardest_shot(mdir, names or _md26, **({} if refused is None else {'refused': refused}))
# c1 counts from 23.457 s in the clean file and from 2850.28 s in the film: 25 s is 2851.8 s, 33 s is 2859.8 s (the knock), 40 s is 2866.8 s
_h28 = _hit28([_shot28('c1', 25.0, 112.0)])
check(_h28 and _h28['kmh'] == 112.0 and _h28['who'] == 'Ana' and _h28['clip'] == 'c1' and 0.03 < _h28['margin'] < 0.05, f'an exact court that covers the hit: {_h28}')
# a player whom who.py was not sure of: the names are in "roster" only. The fastest shot of all decides, and a tile without a sure name is left out
_un28 = lambda *hide: {'names': {k: '' if k in hide else v for k, v in {'1': 'Ana', '2': 'Bo Lee'}.items()}, 'team': {k: v for k, v in {'1': 0, '2': 1}.items() if k not in hide}, 'roster': {'names': {'1': 'Ana', '2': 'Bo Lee'}, 'team': {'1': 0, '2': 1}}}
_two28 = [_shot28('c1', 25.0, 112.0), {**_shot28('c1', 27.0, 120.0), 'hitter': '2'}]      # both count: with the names the other way round the slower one is second
check(_hit28(_two28, names=_un28())['who'] == 'Bo Lee' and _hit28(_two28[:1], names=_un28('2'))['who'] == 'Ana', 'the fastest shot of a sure player keeps its tile')
check(_hit28([_two28[0], {**_two28[1], 'speed_kmh': 100.0}], names=_un28('2'))['who'] == 'Ana', 'a slower shot with no name takes nothing from the fastest')
_why28 = []
check(_hit28(_two28, names=_un28('2'), refused=_why28) is None and any(sb.NO_NAME in w for _, w in _why28), f'the second fastest is never called the fastest: {_why28}')
check(_hit28(_two28[:1], names=_un28('1', '2')) is None, 'no name is sure: no tile')
check(sb._hidden_names(_un28('2')) == {'bo lee', 'bolee', 'bo'} and sb._hidden_names(_un28()) == set() and sb._hidden_names({'names': {'1': ''}}) == set() and sb._hidden_names(None) == set(), 'who has no sure name')
_srv28 = {'points': [{'serve_t': 10.0 * k, 'server': ('Ana', 'Bo Lee', 'Cy', 'Di')[k % 4], 'won': k % 2, 'sure': True, 'before': {'games': [0, 0], 'serving': k % 2}} for k in range(40)]}
_who28 = lambda md: {r[2] for r in (sb.build_proven_stats_card({'points': []}, score_doc=_srv28, pairs=['Ana & Cy', 'Bo Lee & Di'], match_doc=md) or {}).get('rows', [])}
check([_who28(_un28(*h)) for h in ((), '2', '12')] == [{'Ana', 'Bo Lee', 'Cy', 'Di'}, {'Ana', 'Cy', 'Di'}, {'Cy', 'Di'}], [_who28(_un28(*h)) for h in ((), '2', '12')])
# a tie, also inside one step of 0.1 km/h (119.96 and 120.04 both show 120.0): a shot with no sure name blocks the tile, in either order
_tie28 = lambda sure, un, **k: [_hit28(o, names=_un28('2'), **k) for o in (lambda q: (q, q[::-1]))([_shot28('c1', 25.0, sure), {**_shot28('c1', 27.0, un), 'hitter': '2'}])]
check(_tie28(119.96, 120.04) == _tie28(120.04, 119.96) == _tie28(120.0, 120.0) == [None, None], 'the same number on the tile: nobody knows who is the fastest')
check([h and h['who'] for h in _tie28(120.06, 120.04)] == ['Ana', 'Ana'], 'one step faster: the sure player has the tile')
check([_hit28(o, names=_un28())['who'] for o in ([_shot28('c1', 25.0, 119.96), {**_shot28('c1', 27.0, 120.04), 'hitter': '2'}], [{**_shot28('c1', 27.0, 120.04), 'hitter': '2'}, _shot28('c1', 25.0, 119.96)])] == ['Bo Lee', 'Bo Lee'], 'two sure players: the raw speed decides, not the order')
# the first name in one file and the full name in another; two players with one first name are both hidden when one is
check([sb._is_hidden(w, {'bo'}) for w in ('Bo', ' bo lee ', 'Bo Kay', 'Bob', 'Lee Bo', 'Bo & Ana', 'Ana / Bo', '', None)] == [True, True, True, False, False, False, False, False, False], 'whose tile is hidden')
# one normal form for a name: no accent (one letter or a letter and a mark), small letters, and a new word at each sign
_hid28 = lambda full, *seen: [sb._is_hidden(w, sb._hidden_names({'names': {'1': 'Ana', '2': ''}, 'roster': {'names': {'1': 'Ana', '2': full}}})) for w in seen]
check(all(_hid28('Jos\u00e9', 'Jos\u00e9', 'Jose\u0301', 'JOS\u00c9', 'Jose', 'jose.', 'Jos\u00e9-Luis', 'Jose, Lee', '\uff2aose')) and not any(_hid28('Jos\u00e9', 'Joseph', 'Ana', 'Lee Jose', 'Jos\u00e9 & Ana')), 'accents')
check(all(_hid28('Bo', 'Bo-Lee', 'Bo.', 'Bo, Lee', 'BO', 'B\u00f6', 'B\u00f8')) and all(_hid28('Jo-Ann Lee', 'Jo Ann', 'JoAnn', 'Joann Lee', 'Jo-Ann', 'Jo')) and all(_hid28("O'Neil", 'O\u2019Neil', 'ONeil')), 'signs')
check(all(_hid28('\u0e01\u0e34\u0e15', '\u0e01\u0e34\u0e15')) and not any(_hid28('\u0e01\u0e34\u0e15', '\u0e01\u0e32\u0e19')) and _hid28('\u2605', '\u2605', 'Ana') == [True, False], 'other letters, and no letter at all')
# a file of an older run, or with an empty key, is read; when it does not say who has no name, no tile of one player stands
check([sb._hidden_names(d) for d in ({}, {'names': None}, {'names': {'1': 'Ana'}, 'roster': None}, {'names': {'1': 'Ana'}, 'roster': {}}, {'names': None, 'roster': {'names': {'1': 'Bo'}}})] == [set(), set(), set(), set(), {'bo'}], 'empty keys')
check([sb._is_hidden(w, sb._hidden_names(d)) for d in ({'names': {'1': ''}, 'roster': {'names': None}}, {'names': None, 'roster': None}) for w in ('Bo', 'Ana & Bo')] == [True, False] * 2, 'nobody knows who')
_nul28 = []
check(_hit28(_two28[:1], names={'names': {'1': ''}, 'team': {}, 'roster': {'names': None}}, refused=_nul28) is None and any(sb.NO_NAME in w for _, w in _nul28), f'"roster" with no names: {_nul28}')
_first28 = {'names': {'1': 'Ana', '2': ''}, 'team': {'1': 0, '2': 1}, 'roster': {'names': {'1': 'Ana', '2': 'Bo'}, 'team': {'1': 0, '2': 1}}}
_full28 = lambda md, hit=None, **k: {r[2] for r in (sb.build_proven_stats_card({'points': []}, score_doc=_srv28, pairs=['Aces', 'Lobs'], match_doc=md, hardest_shot=hit, players=[{'name': n, 'team': t} for n, t in (('Ana', 0), ('Bo Lee', 1), ('Cy', 0), ('Di', 1))], **k) or {}).get('rows', [])}
check(_full28(_first28) == {'Ana', 'Cy', 'Di'}, f'the serves of the full name: {_full28(_first28)}')
_twin28 = {'names': {'1': 'Bo Kay', '2': ''}, 'team': {'1': 0, '2': 1}, 'roster': {'names': {'1': 'Bo Kay', '2': 'Bo Lee'}, 'team': {'1': 0, '2': 1}}}
check(not {w for w in _full28(_twin28, hit={'kmh': 112.0, 'who': 'Bo Kay', 'team': 0, 'within_honesty_gate': True}) if w.startswith('Bo')}, 'no tile for either of two players with one first name')
_rows28 = sb.build_proven_stats_card(_eng26, hardest_shot=_h28, match_doc=_md26)['rows']
check(['112 km/h', 'Fastest hit', 'Ana', 0] in [list(r) for r in _rows28], f'the tile: {_rows28}')
check(_hit28([_shot28('c1', 33.0, 140.0)]) is None, 'no speed at a film time without a camera')
check(_hit28([_shot28('c1', 30.9, 140.0)]) is None, 'nor when the phone is knocked during the flight')
check(_hit28([_shot28('c1', 33.0, 140.0), _shot28('c0', 5.0, 90.0), _shot28('c1', 40.0, 101.0)])['kmh'] == 101.0, 'the fastest of the hits that have a camera')
check(_hit28([_shot28('c1', 25.0, 112.0)], p0=(5.0, 10.0, 1.0)) is None, 'the ball ends where the camera does not see the floor')
check(_hit28([_shot28('c1', 25.0, 112.0)], p0=(5.0, 20.3, 1.5)) is None, 'a ball that starts behind the far glass is not a hit')
check(_hit28([_shot28('c1', 25.0, 112.0)], cam={'C': [5.0, 0.0, 1.95]}) is None, 'a 3D ball solved with the camera of an earlier court')
check(_hit28([_shot28('c1', 25.0, 112.0)], film=False) is None, 'clip time without a place in the film')
check(_hit28([_shot28('c1', 25.0, 112.0)], court={'accuracy': 'coarse'}) is None and _hit28([_shot28('c1', 25.0, 112.0)], court={'accuracy': None}) is None, 'a court that is not exact')
for _size in ([], [1920], [1920, 1080, 1], [1920, None], [1920, float('nan')], [3840, 2160], None, 1920):
    _no28 = []
    check(_hit28([_shot28('c1', 25.0, 112.0)], cam={'size': _size}, refused=_no28) is None and _no28[0][1].startswith('no 3D ball: '), f'a 3D ball for a picture of {_size}')
check([sb._same_camera(dict(_c26, size=_a), dict(_c26, size=_b)) for _a, _b in (([1920, 1080], [1920, 1080]), ([], []), ([1920], [1920]), ([1920, 1080, 1], [1920, 1080, 1]), ([], [1920, 1080]))]
      == [True, False, False, False, False], 'a size is two numbers, on both sides')
check(_hit28([_shot28('c1', 25.0, 112.0)], court={'err_floor_at': None}) is None, 'an exact file that states no error on the floor')

# the camera of the 3D ball is that of the court at that film time, in every field, but for the rounding of the file
_of28 = {k: _c26[k] for k in ('f', 'C', 'ypr', 'k1', 'size')}
check(_hit28([_shot28('c1', 25.0, 112.0)], cam=dict(_of28, f=853.3, C=[5.0, 0.0005, 1.75], ypr=[-0.395, -0.3, 0.5])) is not None, 'the camera of the middle of the clip is the same one')
for _k, _bad in (('f', 855.0), ('f', 1500.0), ('ypr', [-0.4, -0.25, 0.5]), ('ypr', [0.1, -0.6, 0.9]), ('ypr', [-0.4, -0.3]), ('C', [5.0, 0.0, 1.752]), ('k1', 0.001), ('k2', 0.001), ('size', [3840, 2160]), ('size', None),
                 *((k, float('nan')) for k in ('f', 'k1')), *((k, [_of28[k][0], float('nan'), _of28[k][2]]) for k in ('C', 'ypr'))):
    _no28 = []
    check(_hit28([_shot28('c1', 25.0, 112.0)], cam={_k: _bad}, refused=_no28) is None and _no28[0][1].startswith('no 3D ball: '), f'another camera: {_k} {_bad}')
check(_hit28([_shot28('c1', 40.0, 112.0), _shot28('c1', 25.0, 90.0)]) ['kmh'] == 90.0, 'a 3D ball with the camera of before the knock gives no hit after it')
# every number that is checked is a finite one
for _bad in (float('nan'), float('inf'), None, 'x'):
    for _k in range(3):
        _p28 = [5.0, 14.0, 1.0]; _p28[_k] = _bad
        check(_hit28([_shot28('c1', 25.0, 112.0)], p0=_p28, p1=[5.0, 6.0, 1.0]) is None and _hit28([_shot28('c1', 25.0, 112.0)], p1=_p28) is None, f'a place with {_bad}')
    for _k in ('speed_kmh', 'reproj_px', 'n_obs', 't0', 't1'):
        _no28 = []
        _s28 = dict(_shot28('c1', 25.0, 112.0)); _good28 = _hit28([_s28])
        with tempfile.TemporaryDirectory() as td28:
            _m28, _ = _folder27(td28, [_blk26(0.0, 4430.0, [0.0, 0.0, 0.0], 0)], [0.0, 4430.0]); os.makedirs(os.path.join(_m28, 'ball3d'))
            json.dump({'ok': True, 'shots': [{**_s28, _k: _bad}]}, open(os.path.join(_m28, 'ball3d', 'summary.json'), 'w'))
            json.dump({'camera': _c26, 'arcs': [{'t0': 25.0, 't1': 25.4, 'p0': [5.0, 14.0, 1.0], 'p1': [5.0, 6.0, 1.0], **({_k: _bad} if _k in ('t0', 't1') else {})}]}, open(os.path.join(_m28, 'ball3d', 'c1.json'), 'w'))
            check(_good28 and sb._compute_hardest_shot(_m28, _md26, refused=_no28) is None and _no28 and _no28[0][1], f'{_k} = {_bad}: {_no28}')
check(_hit28([_shot28('c1', 25.0, 112.0)], p0=[5.0, 14.0], p1=[5.0, 6.0, 1.0]) is None and _hit28([_shot28('c1', 25.0, 112.0)], p0=[5.0, 14.0], p1=[5.0, 6.0]) is None, 'a place without a height')

# 28b. Never from the 2D ball: a ball in the air is not on the floor, so its speed on the floor plane is wrong with any camera.
try:
    import numpy as _np28
except ImportError:
    _np28 = None
if _np28 is not None:
    with tempfile.TemporaryDirectory() as td28:
        _m28, _cam28 = _folder27(td28, [_blk26(0.0, 4430.0, _turn27, 0)], [0.0, 4430.0])
        os.makedirs(os.path.join(_m28, 'ball'))
        _uv28 = [_cam28.project((5.0, 15.5 - 0.46 * k, 0.0)) for k in range(10)]
        _np28.savez_compressed(os.path.join(_m28, 'ball', 'c1.npz'), t0=23.51, fps=59.94, flights=json.dumps([{'pts': [[k, u, v, 5, 50] for k, (u, v) in enumerate(_uv28)], 'body': 0.0}]))
        json.dump({'t0': 23.51, 'fps': 30.0, 'frames': 30, 'players': {'1': {'f': list(range(30)), 'box': [[_uv28[0][0] - 30, _uv28[0][1] - 80, _uv28[0][0] + 30, _uv28[0][1] + 60]] * 30}}},
                  open(os.path.join(_m28, 'tracks', 'c1.json'), 'w'))
        check(sb._compute_hardest_shot(_m28, _md26) is None, f'no speed from the floor plane: {sb._compute_hardest_shot(_m28, _md26)}')

# 29. A player at a place that the exact court does not cover: no metres and no sprint from it; the zone (near the back glass) still counts.
with tempfile.TemporaryDirectory() as td29:
    _m29, _cam29 = _folder27(td29, [_blk26(0.0, 4430.0, _turn27, 0)], [0.0, 4430.0])
    _doc29 = json.load(open(os.path.join(_m29, 'court.json')))
    _seen29 = [[[3.0, 4.0]] * 3] * 3
    _doc29.update(err_floor_at=[[0.0, 5.0, 10.0], [0.0, 15.9, 16.0, 20.0]], pieces=[{'t0': 0.0, 't1': 4430.0, 'err_floor': [*_seen29, [None] * 3]}])
    json.dump(_doc29, open(os.path.join(_m29, 'court.json'), 'w'))
    _at29 = lambda k: (3.0 + 0.1 * abs((k + 40) % 80 - 40), 15.0) if k < 150 else (1.0 + 0.6 * abs((k - 138) % 24 - 12), 18.0)      # 1 m/s at Y 15; then 6 m/s at Y 18, not covered
    _box29 = lambda q: [q[0] - 20, q[1] - 150, q[0] + 20, q[1]]
    json.dump({'t0': 23.51, 'fps': 10.0, 'frames': 230, 'players': {'1': {'f': list(range(230)), 'box': [_box29(_cam29.project((*_at29(k), 0.0))) for k in range(230)]}}},
              open(os.path.join(_m29, 'tracks', 'c1.json'), 'w'))
    _st29 = sb._compute_track_movement_stats(_m29, _md26)['Ana']
    check(_st29['peak_speed_ms'] < 1.5 and _st29['active_time_s'] < 15.5, f'no sprint from a place that is not covered: {_st29}')
    check(_st29['zones_pct']['back'] > 25.0, f'the zone still counts: {_st29}')


# 30. The metres, the sprint and the zones: what a place or a time that the court does not cover does to each tile.
def _walk30(at, players=('1',), knock=None, far=None, names=None, step=1, change=None, c0=False):
    """`_all26` of a reel folder with a clip of 23 s. at(k) or {player: at(k)}: the place at 0.1 s times k. The court file covers Y 0 to 15.9 m with 4 cm along Y; behind Y 16 it
    says far, or nothing. knock: (from, to) in seconds of the clip, when the phone has no camera. step: the tracker reads every step-th picture. change: a function that
    changes the track file. c0: a clip without a track file before it. Every player has a name, also one whom the tracker never held (at: None)."""
    with tempfile.TemporaryDirectory() as td:
        film = lambda s: 2850.28 + 0.053 + s      # the film time of second s of the track
        m, cam = _folder27(td, [_blk26(0.0, film(knock[0]) if knock else 4430.0, _turn27, 0)] + ([_blk26(film(knock[1]), 4430.0, _turn27, 1)] if knock else []), [0.0, 4430.0], c0)
        doc = json.load(open(os.path.join(m, 'court.json'))); row = [[3.0, 4.0]] * 3
        doc.update(err_floor_at=[[0.0, 5.0, 10.0], [0.0, 15.9, 16.0, 20.0]], pieces=[{'t0': b['t0'], 't1': b['t1'], 'err_floor': [row, row, [far] * 3, [far] * 3]} for b in doc['drift']])
        json.dump(doc, open(os.path.join(m, 'court.json'), 'w'))
        box = lambda q: [q[0] - 20, q[1] - 150, q[0] + 20, q[1]]
        at = at if isinstance(at, dict) else {p: at for p in players}
        n = list(range(0, 230 * step, step)) if step > 1 else list(range(230))
        doc = {'t0': 23.51, 'fps': 10.0 * step, 'frames': 230 * step, 'det_every': 2 * step, 'players': {p: {'f': n, 'box': [box(cam.project((*f(k), 0.0))) for k in range(230)]} for p, f in at.items() if f}}
        if change: change(doc)
        json.dump(doc, open(os.path.join(m, 'tracks', 'c1.json'), 'w'))
        return _all26(m, names or {'names': {p: {'1': 'Ana', '2': 'Bo'}[p] for p in at}, 'team': {'1': 0, '2': 1}})
_tri30 = lambda d: 1.0 + abs((d + 8.0) % 16.0 - 8.0)      # across 8 m and back
def _gap30(gap_s, v=0.2, v_off=None, y=15.0):
    """2 m/s across the court at Y 15; from 10 s on, for gap_s, at Y 16, which the file does not cover, with v_off for each 0.1 s."""
    off = lambda k: 100 <= k < 100 + round(10 * gap_s)
    return lambda k: (_tri30((v_off if v_off and off(k) else v) * k), 16.0 if off(k) else y)
_D30, _S30, _N30, _B30 = 'Most distance covered', 'Top court sprint', 'Most time at net', 'Most time at back'
_st30, _, _t30, _a30 = _walk30(_gap30(0.0))
check(_st30['Ana']['left_out'] == 0.0 and _D30 in _t30 and _D30 not in _a30 and _st30['Ana']['path_m'] == _st30['Ana']['distance_m'], (_st30, _t30, _a30))
_st30, _, _t30, _a30 = _walk30(_gap30(0.7))
check(0.03 < _st30['Ana']['left_out'] < 0.06 and _D30 in _t30 and _D30 not in _a30, f'5% is not covered: the tile shows: {_st30} {_t30} {_a30}')
_st30, _, _t30, _a30 = _walk30(_gap30(3.4))
check(0.13 < _st30['Ana']['left_out'] < 0.19 and _st30['Ana']['within_honesty_gate'] and _D30 not in _t30, f'15%: no tile: {_st30} {_t30}')
check(_a30[_D30].startswith('margin over the limit: 1') and 'Ana' in _a30[_D30], f'and score.json says why: {_a30}')
# time without a camera is left out too, whatever the picture rate of the tracker
for _step in (1, 2, 3):
    _st30, _, _t30, _a30 = _walk30(_gap30(0.0), knock=(10.0, 13.4), step=_step)
    check(0.13 < _st30['Ana']['left_out'] < 0.19 and 3.0 < _st30['Ana']['no_camera_s'] < 4.1 and _D30 not in _t30 and _a30[_D30].startswith('margin over the limit'), f'{_step}: {_st30} {_a30}')
_st30, _, _t30, _a30 = _walk30(_gap30(1.2), knock=(5.0, 6.0))
check(_st30['Ana']['left_out'] > 0.10 and _D30 not in _t30, f'the time without a camera and the time at a place that is not covered go together: {_st30}')
_st30, _g30, _t30, _a30 = _walk30(_gap30(0.0), knock=(8.0, 23.5))
check(_g30['Ana']['why'] == 'no camera at that time' and set(_a30) == set(COURT_TILES) and all(_a30[k].startswith('no camera at that time') for k in (_D30, _S30)), (_g30, _a30))
# a player who walks where the court covers and runs where it does not: the share of the path says more than the share of the time (1.5 s, and the two steps with the 1 m to the side in 0.1 s: no body does that, so the feet there prove nothing)
_st30, _, _t30, _a30 = _walk30(_gap30(1.5, v=0.12, v_off=0.7))
check(1.0 - _st30['Ana']['active_time_s'] / 22.9 < 0.11 and _st30['Ana']['left_out'] > 0.2 and _D30 not in _t30 and _a30[_D30].startswith('margin over the limit'), f'walks and runs: {_st30} {_a30}')
check(_a30[_S30] == 'place not covered' and _st30['Ana']['peak_speed_ms'] < 3.0 < _st30['Ana']['peak_all_ms'], f'the fast part is not covered: {_st30} {_a30}')
# and the other way round: runs where the court covers and stands still where it does not
_st30 = _walk30(lambda k: (_tri30(0.2 * min(k, 190)), 15.0 if k <= 190 else 16.0))[0]
check(1.0 - _st30['Ana']['distance_m'] / _st30['Ana']['path_m'] < 0.05 and _st30['Ana']['left_out'] > 0.15, f'stands still: {_st30}')
# another place after 0.2 s without a camera: no metres and no speed across that time
_st30 = _walk30(lambda k: (3.0 if k < 101 else 5.0, 15.0), knock=(9.95, 10.15))[0]
check(_st30['Ana']['distance_m'] < 0.5 and _st30['Ana']['peak_all_ms'] < 1.0 and 0.1 < _st30['Ana']['no_camera_s'] < 0.4, f'across a knock: {_st30}')
# every third 0.25 s at a place that is not covered: the metres and the speeds do not go across it
_hop30 = lambda k: (_tri30(0.3 * k), 18.0 if int((23.51 + k / 10.0) / 0.25) % 4 == 1 else 15.0)
_st30, _g30, _t30, _a30 = _walk30(_hop30)
_n30 = {**_st30, **_g30}['Ana']
check(_D30 not in _t30 and _S30 not in _t30 and (_n30.get('left_out', 1.0) > 0.4), f'the holes are holes: {_st30} {_g30} {_t30}')
_bin30 = lambda k: int((23.51 + k / 10.0) / 0.25)
_jump30 = lambda k: (4.2, 16.0) if _bin30(k) % 8 == 0 else (3.0 + 2.4 * (_bin30(k) // 8 % 2), 15.0)      # stands still at two places; goes from one to the other in the 0.25 s that nobody sees
_st30 = _walk30(_jump30)[0]
check(_st30['Ana']['distance_m'] < 1.0 and _st30['Ana']['peak_speed_ms'] < 1.0 and _st30['Ana']['peak_all_ms'] > 2.0, f'no metres and no speed across a hole: {_st30}')
# a dropped player keeps the whole path, whatever the reason: no player with a shorter one takes the tile
_run30, _slow30 = (lambda k: (_tri30(0.35 * k), 18.0)), _gap30(0.0)
for _why, _kw in (('margin over the limit', dict(far=[60.0, 60.0])), ('place not covered', {}), ('no name for the player', dict(names={'names': {'2': 'Bo'}}))):
    for _at in ({'1': _run30, '2': _slow30}, {'2': _slow30, '1': _run30}):
        _st30, _g30, _t30, _a30 = _walk30(_at, **_kw)
        _n30 = 'player 1' if 'names' in _kw else 'Ana'
        check(set(_st30) == {'Bo'} and _g30[_n30]['why'] == _why and _g30[_n30]['path_most'] > _st30['Bo']['path_m'] > 25.0 and _D30 not in _t30 and _a30[_D30] == f'{_why}: {_n30}', (_st30, _g30, _t30, _a30))
        check(_B30 not in _t30 and _a30[_B30] == f'{_why}: {_n30}', f'nor the time at the back: {_t30} {_a30}')
check(_D30 in _walk30({'2': _slow30})[2], 'alone, Bo has the tile')
# the reason of a player with too little covered time: holes, or a clip that is too short
for _at, _n, _why in ((lambda k: (_tri30(0.2 * k), 17.0 if _bin30(k) % 3 == 1 else 15.0), 230, 'place not covered'), (_gap30(0.0), 101, 'under 10 s of play on the clips'), (_gap30(0.0), 90, 'under 10 s of play on the clips')):
    _g30 = _walk30(_at, change=lambda doc: (doc.update(frames=_n), doc['players']['1'].update({k: v[:_n] for k, v in doc['players']['1'].items()})))[1]
    check(_g30['Ana']['why'] == _why and _g30['Ana']['tracked'] > 0.99, f'{_n}: {_g30}')
# the order of the players, ties, and numbers that are not finite
_one30 = lambda **k: {'distance_m': 40.0, 'path_m': 40.0, 'path_most': 40.0, 'tracked': 1.0, 'active_time_s': 30.0, 'margin': 0.04, 'left_out': 0.0, 'within_honesty_gate': True, 'peak_speed_ms': 5.0, 'peak_all_ms': 5.0, 'sprint_feet': [(5.0, 5.0)] * 2,
                      'zones_pct': {'net': 30.0, 'back': 50.0}, 'zones_unsure': {_N30: 0.0, _B30: 0.0}, 'zones_most': {_N30: 30.0, _B30: 50.0}, 'team': 0, **k}
_every30 = lambda st, gone, f: {f(dict(a), dict(b)) for a in itertools.permutations(st.items()) for b in itertools.permutations(gone.items())}
for _st, _g, _says in (
        ({'Ana': _one30(), 'Bo': _one30(distance_m=32.0, left_out=0.2)}, {}, (None, 'margin over the limit: 20% of the path is at places or times that the court file or the tracker does not cover: Bo')),
        ({'Ana': _one30(), 'Bo': _one30(distance_m=30.0, path_m=36.0, path_most=39.9, left_out=0.2)}, {}, ('Ana', None)),
        ({'Ana': _one30(distance_m=38.0), 'Bo': _one30(distance_m=30.0, path_m=36.0, path_most=39.0, left_out=0.2)}, {}, (None, 'margin over the limit: 20% of the path is at places or times that the court file or the tracker does not cover: Bo')),      # 39 m are more than the 38 m on the tile
        ({'Ana': _one30(), 'Bo': _one30()}, {}, ('Ana', None)),
        ({'Ana': _one30(), 'Bo': _one30(path_m=39.9)}, {'Cy': {'why': 'place not covered', 'path_most': 40.0}}, (None, 'place not covered: Cy')),
        ({'Ana': _one30()}, {'Cy': {'why': 'place not covered', 'path_most': 39.9}, 'Di': {'why': 'no camera at that time', 'path_most': 12.0}}, ('Ana', None)),
        ({'Ana': _one30()}, {'Cy': {'why': 'place not covered', 'path_most': None}}, (None, 'place not covered: Cy')),
        *(({'Ana': _one30(), 'Bo': _one30(path_most=float('nan'), **{k: v})}, {}, (None, 'a number is missing or not finite: Bo')) for k in ('distance_m', 'margin', 'left_out') for v in (float('nan'), float('inf'), None)),
        *(({'Ana': _one30(**{k: float('nan')})}, {}, (None, 'a number is missing or not finite: Ana')) for k in ('distance_m', 'path_m', 'margin', 'left_out')),
        ({'Ana': _one30(tracked=0.9, left_out=0.06)}, {}, ('Ana', None)), ({'Ana': _one30(tracked=0.899)}, {}, (None, 'tracker held the player for 90% of the time: Ana')),
        ({'Ana': _one30(tracked=None)}, {}, (None, 'the length of a clip is not known: Ana')),
        ({'Ana': _one30(distance_m=24.0, path_m=24.0)}, {}, (None, 'under 25 m: Ana')), ({}, {}, (None, 'no player on the clips'))):
    check(_every30(_st, _g, sb._most_distance) == {_says}, (_every30(_st, _g, sb._most_distance), _says))
for _out, _shows in ((0.06, True), (0.061, False)):      # with the margin of 4%: the limit is 10% for both together
    check((sb._most_distance({'Ana': _one30(left_out=_out)})[1] is None) == _shows, f'{_out} of the path and 0.04')
_t30 = {r[1] for r in sb.build_proven_stats_card(_eng26, movement_stats={'Ana': _one30(left_out=0.3)}, match_doc=_md26)['rows']}
check(_S30 in _t30 and _D30 not in _t30, f'30% left out: the sprint stays, the metres go: {_t30}')

# 30b. The zone tiles: the time that can belong to the other side of the zone line is 10% of the player's time at the most.
def _ramp30(to):
    """The Y of each 0.1 s for a player who walks to the place to(i) at 4.5 m/s at the most. Feet that jump from one place to the next are not sure of their
    zone, and that is a check of its own (30b2)."""
    ys = [to(0)]
    for i in range(1, 230):
        ys.append(ys[-1] + max(-0.45, min(0.45, to(min(i + 2, 229)) - ys[-1])))
    return ys
def _line30(y, s, home, **k):
    """At home (Y), but for s seconds at Y y and 3 s at Y 14.7, between the zones."""
    ys = _ramp30(lambda i: y if 100 <= i < 100 + round(10 * s) else 14.7 if i < 30 else home)
    return _walk30(lambda i: (_tri30(0.1 * i), ys[i]), **k)
for _y, _s, _home, _tile, _unsure, _shows, _k in (
        (13.17, 5.0, 11.0, _N30, 0.22, False, {}),       # 3 cm from the line of the net zone (Y 13.2), and the court is 4 cm off there
        (13.10, 5.0, 11.0, _N30, 0.0, True, {}),         # 10 cm
        (13.17, 1.5, 11.0, _N30, 0.07, True, {}),        # 7% of the time
        (16.22, 5.0, 19.0, _B30, 0.22, False, dict(far=[3.0, 4.0])),
        (16.30, 5.0, 19.0, _B30, 0.0, True, dict(far=[3.0, 4.0])),
        (16.30, 5.0, 19.0, _B30, 0.22, False, dict(far=[3.0, 12.0])),      # the error along Y, of that place
        (17.10, 5.0, 19.0, _B30, None, None, {}),        # not covered: 0.9 m from the line of the back zone (Y 16.2)
        (15.0, 0.0, 11.0, _N30, 0.13, False, dict(knock=(10.0, 13.0)))):      # nobody knows the zone without a camera
    _st30, _g30, _t30, _a30 = _line30(_y, _s, _home, **_k)
    if _shows is None: continue
    check('Ana' in _st30, (_y, _g30))
    check(abs(_st30['Ana']['zones_unsure'][_tile] - _unsure) < 0.03 and (_tile in _t30) == _shows, f'{_y} {_tile}: {_st30} {_t30} {_a30}')
    check(_shows or (_a30[_tile].startswith('zone not sure: ') and '%' in _a30[_tile] and _a30[_tile].endswith(': Ana')), _a30)
# without a stated error: 1 m from the line. 12 s at Y 15.8 (covered, 40 cm from the line), the rest at the back
for _y, _unsure in ((17.1, 0.4), (17.3, 0.0)):
    _ys30 = _ramp30(lambda i: 15.8 if i < 125 else _y)
    _st30 = _walk30(lambda i: (_tri30(0.02 * i), _ys30[i]))[0]
    check(abs(_st30['Ana']['zones_unsure'][_B30] - (0.45 if _unsure else 0.0)) < 0.05 and _st30['Ana']['zones_unsure'][_N30] == 0.0, f'{_y}: {_st30}')
for _st, _g, _says in (
        ({'Ana': _one30(), 'Bo': _one30(zones_pct={'back': 60.0}, zones_unsure={_B30: 0.101}, zones_most={_B30: 70.1})}, {}, (None, 'zone not sure: 10% of the time is too near the zone line or without a place: Bo')),
        ({'Ana': _one30(zones_unsure={_B30: 0.10}), 'Bo': _one30(zones_pct={'back': 29.0}, zones_unsure={_B30: 0.2}, zones_most={_B30: 49.0})}, {}, ('Ana', None)),
        ({'Ana': _one30(), 'Bo': _one30(zones_pct={'back': 29.0}, zones_unsure={_B30: 0.21}, zones_most={_B30: 50.0})}, {}, (None, 'zone not sure: 21% of the time is too near the zone line or without a place: Bo')),
        ({'Ana': _one30(tracked=0.899)}, {}, (None, 'tracker held the player for 90% of the time: Ana')), ({'Ana': _one30(tracked=None, zones_most=None)}, {}, (None, 'the length of a clip is not known: Ana')),
        ({'Ana': _one30(zones_pct=None, zones_most=None)}, {}, (None, 'a number is missing or not finite: Ana')),
        ({'Ana': _one30()}, {'Cy': {'why': 'place not covered', 'zones_most': {_B30: 50.0}}}, (None, 'place not covered: Cy')),
        ({'Ana': _one30()}, {'Cy': {'why': 'no camera at that time', 'zones_most': None}}, (None, 'no camera at that time: Cy')),
        ({'Ana': _one30()}, {'Cy': {'why': 'under 10 s of play on the clips', 'zones_most': {_B30: 49.9}}}, ('Ana', None)),
        ({'Ana': _one30(zones_unsure={_B30: float('nan')})}, {}, (None, 'a number is missing or not finite: Ana')), ({'Ana': _one30(zones_unsure=None)}, {}, (None, 'a number is missing or not finite: Ana')),
        ({'Ana': _one30(zones_pct={'back': 98.5})}, {}, (None, 'over 98% of the time: Ana')), ({'Ana': _one30(zones_pct={'back': 39.0})}, {}, (None, 'no player with 40% of the time there'))):
    check(_every30(_st, _g, lambda a, b: sb._most_zone(_B30, a, b)) == {_says}, (_every30(_st, _g, lambda a, b: sb._most_zone(_B30, a, b)), _says))

# 30c. The time in which the tracker does not hold a player counts: the shares are of the whole time of the clips.
def _held30(n, p='1'):
    """The tracker holds player p in the first n of the 230 pictures of the clip."""
    return lambda doc: doc['players'][p].update({k: v[:n] for k, v in doc['players'][p].items()})
# 2 m/s; the first 3 s between the zones, then to the zone at 5 m/s. (The step of 3.7 m or 4.3 m in 0.1 s that was here before is no step of a body: the feet beside it prove nothing, and that took 8% of the path.)
_near30, _back30 = ((lambda k, y=y: (_tri30(0.2 * k), 14.7 + math.copysign(min(abs(y - 14.7), 0.5 * max(0, k % 230 - 29)), y - 14.7))) for y in (11.0, 19.0))
_run30c = lambda k: (_tri30(0.2 * k), 15.0)
for _at, _tile, _far in ((_run30c, _D30, None), (_near30, _N30, None), (_back30, _B30, [3.0, 4.0])):
    # 95% of the time: the tile stays. The share on it is of the sure time
    _st30, _g30, _t30, _a30 = _walk30(_at, change=_held30(218), far=_far)
    check(_tile in _t30 and _tile not in _a30 and 0.94 <= _st30['Ana']['tracked'] <= 0.965 and 0.03 < _st30['Ana']['left_out'] < 0.07, f'95%: {_st30} {_t30} {_a30}')
    if _tile != _D30: check(0.03 < _st30['Ana']['zones_unsure'][_tile] < 0.07 and _t30[_tile][0] == f"{round(_st30['Ana']['zones_pct'][{_N30: 'net', _B30: 'back'}[_tile]])}%" in ('85%', '86%', '87%'), (_st30, _t30))
    # 60%: no distance and no zone tile, with the reason. Not for the next player either, whom the tracker holds all the time
    for _two in ({'1': _at}, {'1': _at, '2': _at}, {'2': _at, '1': _at}):
        _st30, _g30, _t30, _a30 = _walk30(_two, change=_held30(138), far=_far)
        _says = 'tracker held the player for 60% of the time: Ana'
        check(_tile not in _t30 and _a30[_tile] == _says and 0.59 < _st30['Ana']['tracked'] < 0.605, f'60%, {sorted(_two)}: {_st30} {_t30} {_a30}')
        check(not {_D30, _N30, _B30} & set(_t30), f'none of the three: {_t30}')
        if '2' in _two: check(_st30['Bo']['tracked'] == 1.0 and _tile in _walk30({'2': _at}, far=_far)[2], 'alone, Bo has the tile')
    # a player whom the tracker holds for a few seconds, or never
    for _change, _who, _pct in ((_held30(46), lambda k: _at(k + 30), 21), (_held30(5), _at, 0), (None, None, 0)):
        _st30, _g30, _t30, _a30 = _walk30({'1': _who, '2': _at}, change=_change, far=_far)
        check(set(_st30) == {'Bo'} and _g30['Ana']['why'] == f'tracker held the player for {_pct}% of the time' and _tile not in _t30 and _a30[_tile] == _g30['Ana']['why'] + ': Ana', f'{_pct}%: {_g30} {_t30} {_a30}')
# when it can be ruled out, the next player has the tile: Ana stands between the zones for 60% of the time, so 41% at the net is the most for Ana, and Bo has 88%. The path of Ana can still be the longest
_st30, _, _t30, _a30 = _walk30({'1': lambda k: (5.0, 14.7), '2': _near30}, change=_held30(138))
check(_t30[_N30][2] == 'Bo' and 39.0 < _st30['Ana']['zones_most'][_N30] < 42.0 and _a30[_D30] == 'tracker held the player for 60% of the time: Ana', (_st30, _t30, _a30))
# a gap in the middle counts as one at the end; so do many short gaps
def _drop30(keep):
    def change(doc):
        q = doc['players']['1']; at = [i for i in range(230) if keep(i)]
        q.update({k: [v[i] for i in at] for k, v in q.items()})
    return change
_bin30c = lambda i: math.floor((23.51 + i / 10.0) / 0.25)
for _keep, _least, _most in ((lambda i: not 50 <= i < 142, 0.58, 0.62), (lambda i: i % 20 < 10, 0.4, 0.6), (lambda i: _bin30c(i) % 2 == 0, 0.49, 0.51), (lambda i: _bin30c(i) % 3, 0.65, 0.68)):
    _st30, _g30, _t30, _a30 = _walk30(_run30c, change=_drop30(_keep))
    _n30 = {**_st30, **_g30}['Ana']
    check(_least <= _n30['tracked'] <= _most and _D30 not in _t30 and _a30[_D30].startswith('tracker held the player for '), f'gaps: {_st30} {_g30} {_a30}')
# both estimates have the time: the path at the player's mean speed, and the longest path at 9.5 m/s
_st30 = _walk30(_run30c, change=_held30(138))[0]['Ana']
check(41.0 < _st30['path_m'] < 43.0 and 0.39 < _st30['left_out'] < 0.43 and 105.0 < _st30['path_most'] < 120.0, _st30)
_st30, _, _t30, _a30 = _walk30(lambda k: (_tri30(0.05 * k), 11.0), change=_held30(138))
check(_st30['Ana']['zones_pct']['net'] == 100.0 and _st30['Ana']['zones_most'][_N30] == 100.0 and 39.0 < _st30['Ana']['zones_most'][_B30] < 42.0, _st30)
# with the time without a camera, under the limit each and over it together
_st30, _, _t30, _a30 = _walk30(_run30c, change=_held30(216), knock=(5.0, 6.3))
check(_st30['Ana']['tracked'] > 0.9 and _st30['Ana']['left_out'] > 0.1 and _D30 not in _t30 and _a30[_D30].startswith('margin over the limit'), f'6% and 6%: {_st30} {_a30}')
_st30, _, _t30, _a30 = _walk30(_near30, change=_held30(216), knock=(5.0, 6.3))
check(_st30['Ana']['zones_unsure'][_N30] > 0.1 and _N30 not in _t30 and _a30[_N30].startswith('zone not sure'), f'6% and 6%: {_st30} {_a30}')
# a sprint is an event: a measured one is true for a player whom the tracker holds for 60% of the time
_st30, _, _t30, _a30 = _walk30(lambda k: (_tri30(0.5 * k), 15.0), change=_held30(138))
check(_S30 in _t30 and _D30 not in _t30 and _a30[_D30].startswith('tracker held the player for 60%'), f'the sprint stays: {_t30} {_a30}')
_a30 = _walk30(_run30c, change=_held30(46))[3]
check(_a30[_S30] == 'tracker held the player for 21% of the time', _a30)
# a clip without a track file: nobody was held there
_st30, _, _t30, _a30 = _walk30(_run30c, c0=True)
check(0.48 < _st30['Ana']['tracked'] < 0.52 and _a30[_D30] == f"tracker held the player for {_st30['Ana']['tracked']:.0%} of the time: Ana", f'{_st30} {_a30}')
# the length of a clip is not known: no share, but the sprint stays
for _bad in (dict(frames=None), dict(frames=0), dict(frames=-230), dict(frames=200), dict(frames='x'), dict(frames=float('nan'))):
    _st30, _, _t30, _a30 = _walk30(lambda k: (_tri30(0.5 * k), 11.0), change=lambda doc: doc.update(_bad))
    check(_st30['Ana']['tracked'] is None and not {_D30, _N30, _B30} & set(_t30) and _a30[_D30] == _a30[_N30] == 'the length of a clip is not known: Ana', f'{_bad}: {_st30} {_t30} {_a30}')
    check(_S30 in _t30, f'{_bad}: {_t30} {_a30}')
# ... nor when the frame numbers do not fit the pictures of the clip: outside them, not rising, twice the same, or no number
def _frames30(f, frames=230):
    """f: (i, the frame number) -> another one."""
    def change(doc):
        doc.update(frames=frames); q = doc['players']['1']; q['f'] = [f(i, n) for i, n in enumerate(q['f'])]
    return change
for _name, _f, _n in (('past the end', lambda i, n: 230 if i == 100 else n, 230), ('the last one past the end', lambda i, n: n + 1, 230), ('before the start', lambda i, n: n - 1, 230), ('all negative', lambda i, n: n - 240, -10),
                      ('not in order', lambda i, n: {50: 51, 51: 50}.get(i, n), 230), ('twice', lambda i, n: 50 if i == 51 else n, 230)):
    _st30, _, _t30, _a30 = _walk30(_run30c, change=_frames30(_f, _n))
    check(_st30['Ana']['tracked'] is None and not {_D30, _N30, _B30} & set(_t30) and _a30[_D30] == 'the length of a clip is not known: Ana', f'{_name}: {_st30} {_t30} {_a30}')
for _bad in (float('nan'), None, 'x', True):
    _st30, _g30, _t30, _a30 = _walk30(_run30c, change=_frames30(lambda i, n: _bad if i == 100 else n))
    check(not {_D30, _N30, _B30} & set(_t30) and _a30[_D30], f'{_bad}: {_st30} {_t30} {_a30}')
check(_walk30(_run30c, change=_frames30(lambda i, n: n))[0]['Ana']['tracked'] == 1.0, 'the same change without a fault')
for _n in (-100, 0):      # also a clip in which the tracker holds nobody
    _g30 = _walk30({'1': None}, change=lambda doc: doc.update(frames=_n))[1]
    check(_g30['Ana']['why'] == 'the length of a clip is not known' and _g30['Ana']['path_most'] is None, f'{_n} pictures and nobody: {_g30}')
# more than all of the time is no share
for _held, _on in ((1.0, True), (1.001, False), (2.0, False), (-0.1, False), (True, False)):
    check((sb._most_distance({'Ana': _one30(tracked=_held)}) == ('Ana', None)) == _on and (sb._most_zone(_B30, {'Ana': _one30(tracked=_held)}) == ('Ana', None)) == _on, f'tracked {_held}')
# no value is guessed for the clock: no tile that needs time, and the reason. Only a missing t0 is 0
_fast30 = lambda k: (_tri30(0.5 * k), 11.0)
for _key in ('fps', 't0'):
    for _bad in ('missing', None, 0, 0.0, -30.0, float('nan'), float('inf'), 'x', True, []):
        if _key == 't0' and _bad in ('missing', 0, -30.0): continue
        _st30, _g30, _t30, _a30 = _walk30(_fast30, change=lambda doc: doc.pop(_key) if _bad == 'missing' else doc.update({_key: _bad}))
        check(_st30 == {} and not set(COURT_TILES) & set(_t30) and all(_a30[k] == 'a file is broken: ValueError: c1.json: no clock' for k in (_D30, _S30, _N30, _B30)), f'{_key} {_bad}: {_st30} {_t30} {_a30}')
check({_D30, _S30} <= set(_walk30(_fast30, change=lambda doc: doc.pop('t0'))[2]), 'a missing t0 is 0')

# 30d. The longest path that a player can have who is not good enough: the covered metres with their margin, and all other time at 9.5 m/s.
_bo30 = lambda k: (2.0 + 0.22 * abs(k % 40 - 20), 8.0)      # 42 m
for _name, _ana, _kw in (('feet under the picture: 23 m on paper', lambda k: (3.0 + 0.12 * abs(k % 40 - 20), 18.0), {}),
                         ('38 m with a margin of 15%', lambda k: (2.0 + 0.20 * abs(k % 40 - 20), 19.5), dict(far=[53.0, 53.0]))):
    for _two in ({'1': _ana, '2': _bo30}, {'2': _bo30, '1': _ana}):
        _st30, _g30, _t30, _a30 = _walk30(_two, **_kw)
        check(set(_st30) == {'Bo'} and _D30 not in _t30 and _a30[_D30] == _g30['Ana']['why'] + ': Ana' and _g30['Ana']['path_most'] > _st30['Bo']['distance_m'], f'{_name}: {_st30} {_g30} {_t30} {_a30}')
check(_D30 in _walk30({'2': _bo30})[2], 'alone, Bo has the tile')
_g30 = _walk30({'1': lambda k: (3.0 + 0.12 * abs(k % 40 - 20), 18.0)})[1]['Ana']
check(_g30['why'] == 'place not covered' and abs(_g30['path_most'] - 23.0 * 9.5) < 1.0, f'all the time at a place that is not covered: {_g30}')
_st30 = _walk30(lambda k: (_tri30(0.2 * k), 15.0 if k < 115 else 17.0))[0]['Ana']      # 11.5 s covered: 23 m; then 11.5 s that nobody measured
check(_st30['path_most'] > _st30['distance_m'] / (1.0 - _st30['margin']) + 11.4 * 9.5, _st30)
_st30 = _walk30(_run30c, change=_drop30(lambda i: _bin30c(i) % 2 == 0))[0]['Ana']      # every second step: the metres go across the holes, the time does not
check(_st30['path_most'] > _st30['distance_m'] / (1.0 - _st30['margin']) + 11.2 * 9.5 and _st30['left_out'] > 0.45, _st30)

# 30e. A near player whom the picture does not show is "at the back" only where the film proves it, and this time never gives metres.
import court_file as _cf30
def _edge30(boxes, f=600.0, pitch=0.0, err=4.0, change=None, far=(3, 4), y=0.0):
    """A clip of 23 s (230 pictures) with a camera whose lens, tilt and place along Y are given. err: the stated error along Y (cm) at the left wall, up to Y 3.7. boxes(k, cam): the box of Ana in picture k, or None. -> as `_all26`."""
    with tempfile.TemporaryDirectory() as td:
        m, _ = _folder27(td, [_blk26(0.0, 4430.0, [0.0, 0.0, 0.0], 0)], [0.0, 4430.0])
        camera = {'f': f, 'C': [5.0, y, 1.75], 'ypr': [0.1, pitch, 0.1], 'k1': 0.0, 'size': [1920, 1080]}; cam = _b26.camera_from_court_json({'camera': camera})[0]
        doc = json.load(open(os.path.join(m, 'court.json')))
        doc.update(camera=camera, err_floor_at=[[0.0, 5.0, 10.0], [0.0, 3.7, 4.1, 20.0]], pieces=[{'t0': 0.0, 't1': 4430.0, 'err_floor': [[err and [3.0, err]] + [err and [3.0, 4.0]] * 2] * 2 + [[[3.0, 4.0]] * 3] * 2}])
        json.dump(doc, open(os.path.join(m, 'court.json'), 'w'))
        at = [(k, b) for k in range(230) for b in [boxes(k, cam)] if b]
        tr = {'t0': 23.51, 'fps': 10.0, 'frames': 230, 'far': list(far), 'unlabelled': [], 'players': {'1': {'f': [k for k, _ in at], 'box': [b for _, b in at]}}}
        if change: change(tr)
        json.dump(tr, open(os.path.join(m, 'tracks', 'c1.json'), 'w'))
        return _all26(m, {'names': {'1': 'Ana'}, 'team': {'1': 0}})
_stand30 = lambda k, cam: (lambda q: [q[0] - 60, q[1] - 500, q[0] + 60, q[1]])(cam.project((_tri30(0.1 * k), 4.5, 0.0)))      # near, in the picture, 0.7 m before the back zone
_side30, _low30 = [1700.0, 300.0, 1918.0, 900.0], [800.0, 300.0, 1000.0, 1079.0]
def _away30(before, after, a=100, b=180):
    """Out of the picture from a to b; the last box before and the first one after it are given."""
    return lambda k, cam: None if a <= k < b else before if a - 3 <= k < a else after if b <= k < b + 3 else _stand30(k, cam)
_cams30 = {k: _cf30.hidden_depth(_b26.camera_from_court_json({'camera': {'f': k[0], 'C': [5.0, 0.0, 1.75], 'ypr': [0.1, k[1], 0.1], 'k1': 0.0, 'size': [1920, 1080]}})[0].project) for k in ((600.0, 0.0), (700.0, -10.0), (853.2, -10.0))}
check([[d < 3.76 for d in _cams30[k]] for k in _cams30] == [[True, True], [True, False], [False, False]], f'three cameras: all of the hidden floor is at the back, only that under the lower edge, and nothing: {_cams30}')
_base30 = _edge30(_away30(_stand30(97, _b26.camera_from_court_json({'camera': {'f': 600.0, 'C': [5.0, 0.0, 1.75], 'ypr': [0.1, 0.0, 0.1], 'k1': 0.0, 'size': [1920, 1080]}})[0]), None))[0]['Ana']      # no edge: a plain hole
check(_base30['zone_held'] == _base30['tracked'] < 0.68 and _base30['zones_pct']['back'] == 0.0 and _base30['zones_unsure'][_B30] > 0.3, _base30)
for _a, _b in ((_side30, _side30), (_side30, _low30), (_low30, _side30)):
    _st30 = _edge30(_away30(_a, _b))[0]['Ana']
    check(_st30['zone_held'] > 0.99 and _st30['tracked'] < 0.68 and 32.0 < _st30['zones_pct']['back'] < 38.0 and _st30['zones_unsure'][_N30] < 0.05, f'out at an edge and back at one: {_st30}')
    check(_st30['left_out'] > 0.32 and _st30['distance_m'] < _base30['distance_m'] + 2.0 and abs(sum(_st30['zones_pct'].values()) - 100.0) < 0.3, f'no metres from it: {_st30}')
# each part of the rule: the time stays unsure
for _what, _k in (('only one end at an edge', dict(boxes=lambda k, cam: _away30(_side30, None)(k, cam) if k != 180 else _stand30(k, cam))),
                  ('the camera hides floor before the zone', dict(boxes=_away30(_side30, _side30), f=700.0, pitch=-10.0)),
                  ('the error of the court is too large', dict(boxes=_away30(_side30, _side30), err=70.0)),
                  ('a far player', dict(boxes=_away30(_side30, _side30), far=(1,))),
                  ('a track file that does not say who is far', dict(boxes=_away30(_side30, _side30), change=lambda tr: tr.pop('far'))),
                  ('a near person without a name all that time', dict(boxes=_away30(_side30, _side30), change=lambda tr: tr['unlabelled'].append({'zone': 'near', 'f': list(range(98, 184)), 'box': [_side30] * 86})))):
    _st30, _g30, _, _ = _edge30(**_k); _n30 = {**_st30, **_g30}['Ana']
    check(_n30['tracked'] < 0.68 and (_n30.get('zone_held') == _n30['tracked'] or 'zones_most' in _n30 and _n30['zones_most'][_N30] > 30.0), f'{_what}: {_n30}')
_st30 = _edge30(_away30(_side30, _side30), change=lambda tr: tr['unlabelled'].append({'zone': 'far', 'f': list(range(98, 184)), 'box': [_side30] * 86}))[0]['Ana']
check(_st30['zone_held'] > 0.99, 'a far person without a name takes nothing away')
_st30 = _edge30(_away30(_side30, _side30), change=lambda tr: tr['unlabelled'].append({'zone': 'near', 'f': list(range(100, 140)), 'box': [_side30] * 40}))[0]['Ana']
check(0.80 < _st30['zone_held'] < 0.85, f'half of the hole with a near person without a name: {_st30}')
# at the start and the end of a clip there is one end only
for _bx in (lambda k, cam: None if k < 60 else _side30 if k < 63 else _stand30(k, cam), lambda k, cam: None if k >= 170 else _side30 if k > 166 else _stand30(k, cam)):
    check(_edge30(_bx)[0]['Ana']['zone_held'] > 0.99, 'the start and the end')
check(_edge30(lambda k, cam: None if k < 60 else _stand30(k, cam))[0]['Ana']['zone_held'] < 0.75, 'a player who is first seen in the middle of the court')

# a box that the lower edge cuts: the feet are under the picture. "At the back" where the camera proves it, never a place for the metres
_cut30 = lambda k, cam: [_low30[0] + 20 * (k % 40), 300.0, _low30[0] + 20 * (k % 40) + 200, 1079.0] if 100 <= k < 180 else _stand30(k, cam)
for _f, _p, _back in ((600.0, 0.0, True), (700.0, -10.0, True), (853.2, -10.0, False)):
    _st30, _g30, _, _ = _edge30(_cut30, f=_f, pitch=_p); _n30 = {**_g30, **_st30}['Ana']
    check(_n30['tracked'] > 0.99 and _n30['left_out'] > 0.32 and (32.0 < _n30['zones_pct']['back'] < 38.0 and _n30['zones_unsure'][_N30] < 0.05 if _back else _n30['zones_pct']['back'] == 0.0 and _n30['zones_unsure'][_B30] > 0.3), f'{_f}, {_p}: {_n30}')
    check(_n30['peak_all_ms'] < 3.0, f'the box runs along the edge at 200 px/s: no sprint from it: {_n30}')
check(_edge30(lambda k, cam: _low30 if k % 5 else _stand30(k, cam), f=853.2, pitch=-10.0)[1]['Ana']['why'] == 'place not covered', 'not a time without a camera')
# a box with a weak pose at the side edge (`zone_only`): a zone only when its lower edge is 1 m behind the line, never a place
for _y, _back in ((2.5, True), (3.3, False), (4.5, False)):
    _weak30 = lambda k, cam: (lambda v: [1700.0, v - 500, 1918.0, v])(cam.project((8.0, _y, 0.0))[1]) if 100 <= k < 180 else _stand30(k, cam)
    _st30, _g30, _, _ = _edge30(_weak30, pitch=-3.0, change=lambda tr: tr['players']['1'].update(zone_only=list(range(100, 180)))); _n30 = {**_g30, **_st30}['Ana']
    check(_n30['left_out'] > 0.32 and (32.0 < _n30['zones_pct']['back'] < 38.0 if _back else _n30['zones_pct']['back'] == 0.0 and _n30['zones_unsure'][_B30] > 0.3), f'Y {_y}: {_n30}')
# the tile: a player who is out of the picture at the back for 30% of the time and stands there for the rest
_home30 = lambda k, cam: (lambda q: [q[0] - 60, q[1] - 500, q[0] + 60, q[1]])(cam.project((_tri30(0.1 * k), 3.0 if k > 20 else 4.5, 0.0)))
_far_out30 = lambda k, cam: None if 100 <= k < 170 else _side30 if 97 <= k < 173 else _home30(k, cam)
_st30, _, _t30, _a30 = _edge30(_far_out30, pitch=0.0)
check(_B30 in _t30 and _D30 not in _t30 and _a30[_D30] == 'tracker held the player for 70% of the time: Ana', (_st30, _t30, _a30))
_a30 = _edge30(_far_out30, change=lambda tr: tr['unlabelled'].append({'zone': 'near', 'f': list(range(98, 172)), 'box': [_side30] * 74}))[3]
check(_a30[_B30] == 'tracker held the player for 70% of the time: Ana', _a30)
_a30 = _edge30(lambda k, cam: None if 190 <= k < 220 else _far_out30(k, cam))[3]
check(_a30[_B30].startswith('the zone of the player is known for 8') and _a30[_B30].endswith('% of the time: Ana'), _a30)

# 31. Why the fastest hit is not on the card: one short reason.
def _why31(*a, **k):
    no = []; _hit28(*a, refused=no, **k); return sb.tiles_absent(None, no, {}, {})['Fastest hit']
check(_why31([]) == 'no 3D ball', _why31([]))
check(_why31([_shot28('c1', 25.0, 112.0)], court={'accuracy': 'coarse'}) == 'court not exact', 'coarse')
check(_why31([_shot28('c1', 33.0, 140.0)]) == 'no camera at that time', 'the phone was knocked')
check(_why31([_shot28('c1', 25.0, 112.0)], p0=(5.0, 20.3, 1.5)) == 'place not covered', 'behind the far glass')
check(_why31([dict(_shot28('c1', 25.0, 112.0), reproj_px=2.9), dict(_shot28('c0', 5.0, 80.0), reproj_px=2.9)], big=True) == 'margin over the limit', 'the error of the court is too large')
check(_why31([_shot28('c1', 25.0, 112.0)], cam={'C': [5.0, 0.0, 1.95]}).startswith('no 3D ball: '), 'solved with another camera')
check(_why31([_shot28('c1', 25.0, 112.0)], names={'names': {'2': 'Bo'}}) == 'no name for the player who hit it', 'nobody knows who hit it')
check(_why31([_shot28('c1', 33.0, 140.0), _shot28('c1', 25.0, 90.0)], p0=(5.0, 20.3, 1.5)) == 'no camera at that time', 'the reason of the fastest one')
# the job's own files: score.json has the reason, and the card in points.json has no new field
with tempfile.TemporaryDirectory() as td31:
    _m31, _ = _folder27(td31, [_blk26(0.0, 4430.0, _turn27, 0)], [0.0, 4430.0])
    json.dump(eng_ok, open(os.path.join(_m31, 'score-engine.json'), 'w'))
    json.dump(_md26, open(os.path.join(_m31, 'match-1.json'), 'w'))
    for _on, _says in ((True, 'no 3D ball'), (False, 'no card: the player turned the numbers off')):
        _p31 = {'points': [{'id': 'c0', 'start_t': 1.0, 'serve_t': 2.0, 'dead_t': 12.0}]}
        _s31 = sb.prepare_fastreel_score(_m31, {'matches': [{'score': '6-0', 'title_a': 'A', 'title_b': 'B'}]}, _p31, include_numbers=_on)['score']
        check(_s31['tiles_absent']['Fastest hit'] == _says, _s31)
        check(('card' in _p31) == _on and set(_p31.get('card') or {}) <= {'title', 'rows', 'animate', 'stagger', 'hold_after', 'foot'}, _p31)
    # a malformed match-1.json: the reason, and the card of the score stays
    def _prep31(text):
        open(os.path.join(_m31, 'match-1.json'), 'w').write(text); p = {'points': [{'id': 'c0', 'start_t': 1.0, 'serve_t': 2.0, 'dead_t': 12.0}]}
        return sb.prepare_fastreel_score(_m31, {'matches': [{'score': '6-0', 'title_a': 'A', 'title_b': 'B'}]}, p)['score']['tiles_absent'], {r[1] for r in p['card']['rows']}
    _was31 = _prep31(json.dumps(_md26))
    check(_D30 in _was31[1] and _D30 not in _was31[0], _was31)
    for _text in ('', '{', '[1, 2', 'null', '[]', '[1]', '3', '"x"', 'true', *(json.dumps({**_md26, k: v}) for k in ('names', 'team') for v in (None, [], ['Ana'], 'Ana', 3, True)), json.dumps({'names': {'1': [[]]}}), json.dumps({'names': {'1': 7}})):
        _ab31, _on31 = _prep31(_text)
        check(set(_ab31) == set(COURT_TILES) and all(v.startswith('a file is broken: match-1.json: ') for v in _ab31.values()) and _on31 == _was31[1] - set(COURT_TILES), f'{_text}: {_ab31} {_on31}')
        try: _doc31 = json.loads(_text)
        except ValueError: continue
        if _doc31 is None: continue
        _g31, _no31 = {}, []      # the two readers alone
        check(sb._compute_track_movement_stats(_m31, _doc31, dropped=_g31) == {} and _g31['']['why'].startswith('a file is broken'), f'{_text}: {_g31}')
        check(_hit28([_shot28('c1', 25.0, 112.0)], names=_doc31, refused=_no31) is None and 'a file is broken' in _no31[0][1] if _doc31 else True, f'{_text}: {_no31}')
    for _text in ('{}', '{"names": {}}', '{"names": {"1": null}}'):      # well formed, and no name
        check(_D30 not in _prep31(_text)[1], _text)
    os.remove(os.path.join(_m31, 'score-engine.json'))
    check(sb.prepare_fastreel_score(_m31, {}, {'points': []})['score']['tiles_absent']['Fastest hit'].startswith('no card: the score'), 'no score: no card at all')
# ... a sprint that nobody believes, and no numbers at all
_a31 = sb.tiles_absent(None, [], {'Ana': _one30(peak_speed_ms=9.4)}, {})
check(_a31['Top court sprint'] == 'a sprint of 34 km/h is over the limit of 32 km/h', _a31)
check(set(sb.tiles_absent(None, [], None, None)) == set(COURT_TILES) and set(sb.tiles_absent({'rows': None}, [], {}, None)) == set(COURT_TILES), 'None is no numbers')

# 32. A malformed file never stops the card: each field of the court, of the 3D ball and of a track, with junk in its place.
def _paths32(x, at=()):
    yield at
    for k, v in (x.items() if isinstance(x, dict) else enumerate(x[:2]) if isinstance(x, list) else ()):
        yield from _paths32(v, (*at, k))
with tempfile.TemporaryDirectory() as td32:
    _m32, _ = _folder27(td32, [_blk26(0.0, 4430.0, [0.0, 0.0, 0.0], 0)], [0.0, 4430.0])
    os.makedirs(os.path.join(_m32, 'ball3d'))
    json.dump({'ok': True, 'shots': [_shot28('c1', 25.0, 112.0)]}, open(os.path.join(_m32, 'ball3d', 'summary.json'), 'w'))
    json.dump({'camera': _c26, 'arcs': [{'t0': 25.0, 't1': 25.4, 'p0': [5.0, 14.0, 1.0], 'p1': [5.0, 6.0, 1.0]}]}, open(os.path.join(_m32, 'ball3d', 'c1.json'), 'w'))
    _tl32 = _all26(_m32, _md26)[2]
    check('Fastest hit' in _tl32 and _D30 in _tl32, _tl32)
    _seen32, _err32 = 0, sys.stderr
    sys.stderr = open(os.devnull, 'w')      # it says each broken file there
    for _file in ('court.json', 'ball3d/summary.json', 'ball3d/c1.json', 'tracks/c1.json', 'stretches.json', '../film.json'):
        _text = open(os.path.join(_m32, _file)).read()
        for _at in _paths32(json.loads(_text)):
            for _junk in (None, 'x', float('nan'), float('inf'), -1, [], {}, [[]], True):
                _doc = json.loads(_text)
                if _at:
                    _in = _doc
                    for _k in _at[:-1]: _in = _in[_k]
                    _in[_at[-1]] = _junk
                else:
                    _doc = _junk
                json.dump(_doc, open(os.path.join(_m32, _file), 'w'))
                try:
                    _st, _g, _tl, _ab = _all26(_m32, _md26)
                except Exception as _exc:
                    raise AssertionError(f'{_file} {_at} = {_junk}: {type(_exc).__name__}: {_exc}')
                assert set(_tl) & set(COURT_TILES) | set(_ab) == set(COURT_TILES) and all(_ab.values()), (_file, _at, _junk, _tl, _ab)
                assert not any(isinstance(v, float) and not math.isfinite(v) for st in _st.values() for v in st.values()), (_file, _at, _junk, _st)
                _seen32 += 1
        for _raw in ('', '{', '[1, 2'):
            open(os.path.join(_m32, _file), 'w').write(_raw)
            _ab = _all26(_m32, _md26)[3]
            assert _ab, (_file, _raw)
        open(os.path.join(_m32, _file), 'w').write(_text)
    sys.stderr = _err32
    check(_seen32 > 500, f'{_seen32} broken files')

# 33. The readings of the feet that stand next to each other must agree (`_feet_jump`): the lower edge of a box moves by itself.
_j33 = lambda ys, dt=1 / 15: sb._feet_jump([(k * dt, 5.0, y) if y is not None else (k * dt, None, None) for k, y in enumerate(ys)])
_y33 = _j33([10.0 + 0.4 * k for k in range(30)])
check(max(v for k, v in _y33.items() if 0 < k < max(_y33)) < 1e-9 and max(_y33.values()) <= 0.4 + 1e-9, 'a run of 6 m/s in a line: no jump; at its ends, with one reading beside it, the way of one step')
check(max(_j33([0.5 * 12.0 * (k / 15) ** 2 for k in range(12)])[n] for n in (0, 1)) < 0.05, 'a start at 12 m/s2 is no jump')
check(abs(max(_j33([17.0 + 0.3 * (-1) ** k for k in range(30)][1:-1]).values()) - 0.6) < 1e-9, 'the detector and the pose 0.6 m apart')
_y33 = _j33([5.0] * 8 + [6.2] + [5.0] * 7)
check(_y33[2] > 1.1 and _y33[0] == 0.0 and _y33[3] == 0.0, f'one false reading spoils its own step and not the others: {_y33}')
check(_j33([5.0, None, None, None, None, None, None, None]) == {0: math.inf}, 'a reading that stands alone proves nothing')
def _shake33(px, y, move=0.05):
    """`_walk30` of a player at Y y who walks 0.5 m/s, or runs; the lower edge of the box moves px pixels down in each third picture."""
    def change(doc):
        for k, b in enumerate(doc['players']['1']['box']):
            if k % 3 == 0: b[3] += px
    return _walk30(lambda k: (_tri30(move * k), y), far=[3.0, 4.0], change=change)
_st33, _g33, _t33, _a33 = _shake33(0.0, 8.5, move=0.45)
check(_S30 in _t33 and 15.0 < float(_t33[_S30][0].split()[0]) < 19.0, f'a run of 4.5 m/s with steady readings has its tile: {_st33} {_t33}')
_st33, _g33, _t33, _a33 = _shake33(45.0, 8.5)
check(_S30 not in _t33 and _D30 not in _t33 and _a33[_S30] == 'place not covered', f'a player who strolls behind the net with an edge that jumps: no sprint and no metres: {_st33} {_g33} {_a33}')
# feet that jump more than FEET_AGREE_M are in no zone for sure, however far from a zone line (the reviewer of 24 December 2026 made a wrong "46% Most time at net" from a
# band of half the jump: a step of the clock can hold three readings of one kind and one of the other)
check((_st33 or _g33)['Ana'].get('peak_speed_ms', 0.0) == 0.0 and (_g33 or _st33)['Ana']['zones_most'][_B30] > 90.0 and _N30 not in _t33 and _B30 not in _t33, f'no speed, and no zone: {_st33} {_g33}')
# at the far end, 6 px: no metres and no zone
_st33, _g33, _t33, _a33 = _shake33(6.0, 14.8)
check(_S30 not in _t33 and _D30 not in _t33 and _g33['Ana']['why'] == 'place not covered' and _g33['Ana']['zones_most'][_B30] > 80.0, f'far: {_st33} {_g33} {_a33}')
# readings that agree within FEET_AGREE_M: the place is at the most their distance from the true one, and that is how near the line of the zone (Y 16.2) it is not sure
for _px33, _low, _high in ((0.0, 0.0, 5.0), (-2.0, 0.0, 5.0), (-9.0, 60.0, 100.0)):
    _n33 = {**(_r33 := _shake33(_px33, 15.5))[0], **_r33[1]}['Ana']['zones_most'][_B30]
    check(_low <= _n33 <= _high, f'far, 0.7 m from the line of the zone, {_px33} px: {_n33}')
# 33b. Review of 24 December 2026, second round.
# A player who is truly never at the net (Y 6.6), with three readings of four at Y 9.5 for 8 s; the other player is truly 30% of the time at the net: no tile for the wrong one
_false33 = lambda k: (_tri30(0.1 * k), 9.5 if 100 <= k < 180 and k % 4 else 6.6)
_ys33 = _ramp30(lambda i: 8.0 if 60 <= i < 129 else 4.0)
_st33, _g33, _t33, _a33 = _walk30({'1': _false33, '2': lambda k: (_tri30(0.1 * k + 4.0), _ys33[k])}, step=3)
_n33 = {**_st33, **_g33}
check(_N30 not in _t33 and _n33['Ana']['zones_most'][_N30] > 60.0 and _a33[_N30].endswith(': Ana'), f'feet that jump across the zone line: {_n33} {_t33} {_a33}')
check(25.0 < _n33['Bo']['zones_pct']['net'] < 35.0 and _n33['Bo']['zones_unsure'][_N30] < 0.05, f'and the other player is as before: {_n33["Bo"]}')
# Readings that agree within FEET_AGREE_M, two of three of them 0.45 m on the wrong side of the zone line (Y 6.8) and the true one 5 cm before it: the step with two false
# readings has its place 0.25 m past the line. Half the distance of the readings (0.225 m) would call that sure
_near33 = lambda k: (_tri30(0.1 * k), 6.75 + 0.45 * (k % 3 > 0) if 100 <= k < 180 else 4.0 if k < 90 or k >= 190 else 6.75)
_ys33 = [_near33(k)[1] for k in range(230)]; _ys33 = _ramp30(lambda i: 4.0 if i < 90 or i >= 190 else 6.75)[:100] + _ys33[100:180] + _ramp30(lambda i: 4.0 if i < 90 or i >= 190 else 6.75)[180:]
_n33 = (lambda r: {**r[0], **r[1]})(_walk30(lambda k: (_tri30(0.1 * k), _ys33[k])))['Ana']
check('zones_unsure' in _n33 and _n33['zones_unsure'][_N30] > 0.30 and _n33['zones_pct']['net'] < 40.0, f'the whole 8 s are not sure: {_n33}')
# The fastest that another player can have been counts also a run that is too short to smooth, between two holes: no sprint tile for the slower player
_bo33 = lambda k: (2.0 + 0.65 * min(max(k - 100, 0), 7), 6.5)      # stands, runs 6.5 m/s (23.4 km/h) for 0.7 s, stands
def _hole33(a, b):
    def change(doc):       # the tracker does not hold Bo for 0.6 s before the run and after it
        p = doc['players']['2']; keep = [i for i, f in enumerate(p['f']) if not (a <= f < 100 or 108 <= f < b)]
        p.update(f=[p['f'][i] for i in keep], box=[p['box'][i] for i in keep])
    return change
_run33 = lambda k: (_tri30(0.45 * k), 8.5)      # 4.5 m/s (16.2 km/h): alone, this player has the tile (above)
for _a, _b, _tile in ((94, 114, False), (100, 108, None)):
    _st33, _g33, _t33, _a33 = _walk30({'1': _run33, '2': _bo33}, far=[3.0, 4.0], change=_hole33(_a, _b))
    _n33 = {**_st33, **_g33}['Bo']
    check(_n33['peak_all_ms'] * 3.6 > 19.0, f'a run of 23.4 km/h for 0.7 s, holes {_a} to {_b}: {_n33}')
    check(_S30 not in _t33 or _t33[_S30][2] != 'Ana', f'the slower player has no sprint tile: {_t33} {_a33}')
check(_a33.get(_S30, '').startswith(sb.SPRINT_TIE) or _t33.get(_S30, [None] * 3)[2] == 'Bo', f'{_t33} {_a33}')
# A box that the top edge of the picture cuts has its feet in the picture: a hole between two of them is a plain hole, and no time "at back"
_top30 = lambda cam: (lambda b: [b[0], 2.0, b[2], b[3]])(_stand30(97, cam))
_n33 = _edge30(lambda k, cam: None if 100 <= k < 180 else _top30(cam) if 97 <= k < 100 or 180 <= k < 183 else _stand30(k, cam))[0]['Ana']
check(_cf30.cut_off(_top30(_b26.camera_from_court_json({'camera': {'f': 600.0, 'C': [5.0, 0.0, 1.75], 'ypr': [0.1, 0.0, 0.1], 'k1': 0.0, 'size': [1920, 1080]}})[0])) == 'top', 'the box is cut by the top edge only')
check(_n33['zone_held'] == _n33['tracked'] < 0.68 and _n33['zones_pct']['back'] == 0.0, f'top edge: {_n33}')

# 34. The edge rule asks the court file for everything that it needs: at which end the camera stands, which camera and which errors that time has.
# A camera that is not at a back glass: an edge of the picture says nothing. (The other back glass: `_turned26` reads each folder of this file that way too.)
_n34 = {}
for _y in (-0.3, 0.45, 0.55, 1.2):
    _st34, _g34, _, _a34 = _edge30(_cut30, y=_y); _n34[_y] = {**_g34, **_st34}['Ana']
    check((_n34[_y]['zones_pct']['back'] > 30.0) == (_y < 0.5) and _n34[_y]['near_end'] == (_y < 0.5), (_y, _n34[_y]))
    check((sb.NO_END in _a34[_N30]) == (_y > 0.5), f'and score.json says why: {_a34}')
    check((_edge30(_away30(_side30, _side30), y=_y)[0]['Ana']['zone_held'] > 0.99) == (_y < 0.5), f'{_y}: out of the picture')
# a box that the side edge cuts and the lower edge too: the feet can be at any place beside the picture, not only under it
_corner34 = lambda k, cam: [1700.0, 300.0, 1918.0, 1079.0] if 100 <= k < 180 else _stand30(k, cam)
for (_f, _p), _back in (((600.0, 0.0), True), ((700.0, -10.0), False)):      # as `_cams30`: the second one hides floor beside the picture that is not at the back, and `_cut30` is "at back" there
    _n34 = (lambda r: {**r[1], **r[0]}['Ana'])(_edge30(_corner34, f=_f, pitch=_p))
    check((_n34['zones_pct']['back'] > 30.0) == _back and _n34['left_out'] > 0.32, f'a corner, {_f}: {_n34}')
def _ask34(at, err, asks, blocks=((0.0, 50.0), (60.0, 100.0)), **more):
    """`_hidden_is_back` of a court file with two pieces of the film. at: the depths of the table; err: for each piece its rows (one number or None for each depth, or a list for its columns); asks: the times, in order."""
    with tempfile.TemporaryDirectory() as td:
        row = lambda e: [v if v is None else [3.0, v] for v in (e if isinstance(e, list) else [e] * 5)]
        doc = {'accuracy': 'exact', 'accuracy_px': 1.3, 'camera': _cam34, 'usable_s': [0.0, 100.0], 'drift': [{**_blk26(a, b, [0, 0, 0], i), 'cam': i if 'cameras' in more else 0} for i, (a, b) in enumerate(blocks)],
               'err_floor_at': [[0.0, 2.5, 5.0, 7.5, 10.0], at], 'pieces': [{'t0': a, 't1': b, 'err_floor': [row(e) for e in rows]} for (a, b), rows in zip(blocks, err)], **more}
        json.dump(doc, open(os.path.join(td, 'court.json'), 'w')); ask = sb._hidden_is_back(td)
        return [ask('c0', t) for t in asks]
_cam34 = {'f': 600.0, 'C': [5.0, 0.0, 1.75], 'ypr': [0.1, 0.0, 0.1], 'k1': 0.0, 'size': [1920, 1080]}
_yes, _no = (True, True), (False, False)
# the same camera, but the second piece of the film states 2 m: each time has the answer of its own piece, in any order of the questions
for _asks, _says in (([10.0, 70.0, 10.0], [_yes, _no, _yes]), ([70.0, 10.0, 70.0], [_no, _yes, _no])):
    check(_ask34([0.0, 20.0], [[4.0, 4.0], [200.0, 200.0]], _asks) == _says, (_asks, _ask34([0.0, 20.0], [[4.0, 4.0], [200.0, 200.0]], _asks)))
# one piece in which the phone turns: at its end the picture hides more floor
_turn34 = [{**_blk26(0.0, 100.0, [0, 0, 0], 0), 't': 1.0}, {**_blk26(0.0, 100.0, [0, -20.0, 0], 0), 't': 99.0}]
for _asks, _says in (([5.0, 95.0], [True, False]), ([95.0, 5.0], [False, True])):
    _r34 = [r[1] for r in _ask34([0.0, 20.0], [[4.0, 4.0]], _asks, drift=_turn34, blocks=((0.0, 100.0),))]
    check(_r34 == _says, (_asks, _r34))
# two cameras that differ in the bend of the lens alone
_bent34 = {**_cam34, 'k1': 0.6}
check(not any(d < 3.76 for d in _cf30.hidden_depth(_b26.camera_from_court_json({'camera': _bent34})[0].project)[1:]), 'this lens hides more floor')
for _asks, _says in (([10.0, 70.0], [_yes, False]), ([70.0, 10.0], [False, _yes])):
    _r34 = _ask34([0.0, 20.0], [[4.0, 4.0]] * 2, _asks, cameras=[_cam34, _bent34], camera_4k=_cam34)
    check([r if w else r[1] for r, w in zip(_r34, _says)] == _says, (_asks, _r34))
# the error at the depth itself is not stated: no answer, and none is borrowed from the next row of the table. In the two outermost columns the picture ends, so there it can be missing
check(_ask34([0.0, 3.5, 3.9, 20.0], [[None, None, 4.0, 4.0]] * 2, [10.0]) == [_no], 'no error is borrowed')
check(_ask34([0.0, 3.5, 3.9, 20.0], [[[4.0, 4.0, None, 4.0, 4.0]] * 2 + [4.0, 4.0]] * 2, [10.0]) == [_no], 'nor in one column in the middle')
check(_ask34([0.0, 20.0], [[[4.0, 4.0, 4.0, 200.0, 4.0]] * 2] * 2, [10.0]) == [_no], 'the largest error along the line counts')

# 35. The rule of the feet: a steady run keeps its ends, and a piece that is too short to smooth gives no speed.
_run35 = lambda v, n=20, dt=0.1, x=1.0: [(k * dt, x + v * k * dt, 15.0) for k in range(n)]
for _v in (2.0, 6.0, 8.8):
    check(max(sb._feet_jump(_run35(_v)).values()) < 1e-6, f'a steady run of {_v} m/s has no jump, also at its ends')
    check(max(sb._feet_jump(_run35(_v)[:10] + _run35(_v)[12:]).values()) < 1e-6, 'nor beside a short hole')
check(sb._feet_jump(_run35(6.0)[:2])[0] > sb.FEET_AGREE_M, 'two readings alone do not prove a run')
check(all(v == math.inf for v in sb._feet_jump([(float(k), 5.0, 15.0) for k in range(5)]).values()), 'a reading one second away is not next to it: each of them stands alone')
check(max(sb._feet_jump([(0.3 * k, 5.0, 15.0) for k in range(5)]).values()) == 0.0, '0.3 s is next to it')
_bins35 = lambda n, v=6.0: [('c1', [(0.125 + 0.25 * k, 1.0 + v * 0.25 * k, 15.0) for k in range(n)])]
check([round(sb._top_speed(_bins35(n))[0], 6) for n in (0, 1, 2, 3, 4, 9)] == [0.0, 0.0, 0.0, 0.0, 6.0, 6.0], 'a piece of three places or fewer has no speed')
check(sb._top_speed(_bins35(2) + _bins35(3) + _bins35(4, 5.0))[0] < 5.01, 'and the pieces are not put together')
import movement as _mv35, random
for _seed in range(300):      # never faster than the peak of movement.py, also where its filter takes places out of a run
    _rng = random.Random(_seed); _x, _path = 5.0, []
    for k in range(40):
        _x += _rng.choice((0.0, 0.3, 1.0, 1.0, -1.0, 4.0 * (_rng.random() < 0.2)))
        if _rng.random() > 0.1: _path.append((0.125 + 0.25 * k, _x, 15.0))
    check(sb._top_speed([('c1', _path)])[0] <= _mv35.player_movement_stats([_path])['peak_speed_ms'] + 0.006, (_seed, _path))
check(sb._top_speed([('c1', [(0.25 * k, 1.0 if k else 4.0, 15.0) for k in range(8)])])[0] <= 3.0 + 1e-9 and sb._top_speed([('c1', [(0.25 * k, 1.0 if k < 7 else 4.0, 15.0) for k in range(8)])])[0] <= 3.0 + 1e-9, 'the end of a run gives no speed by itself')
_st35, _, _t35, _ = _walk30(lambda k: (_tri30(0.6 * k), 15.0))
check(5.5 < _st35['Ana']['peak_speed_ms'] <= 6.01 and _S30 in _t35 and _st35['Ana']['left_out'] < 0.10, f'6 m/s to and fro at 10 pictures a second: {_st35} {_t35}')

# a reading that is 2.3 m off just before a fast second: with it, the filter of movement.py drops the run. Without it the run is there, and it must not become a new speed
def _hidden35(k):
    n = math.floor((23.51 + k / 10.0) / 0.25) - 134      # the bin: the odd one is 0, and the run is in 1 to 4
    t = (23.51 + k / 10.0) - 33.75
    return (2.6 + 4.0 - abs(max(0.0, -2.0 * t - 2.5) % 8.0 - 4.0) if n < 0 else 0.3 if n == 0 else 2.6 + 7.0 * min(max(t, 0.0), 1.0), 15.0) if n < 5 else (9.6, 15.0)
_st35 = _walk30(_hidden35)[0]['Ana']
_run35b = [r for r in [(23.51 + k / 10.0, *_hidden35(k)) for k in range(230)] if not 33.5 <= r[0] < 33.75]
check(_st35['peak_speed_ms'] < 4.5 < sb._top_speed([('c1', sb._bin_track_samples([r for r in _run35b if r[0] >= 33.75], 0.25))])[0], _st35)
# odd readings make the path rough, and that is margin. Without them the margin would pass; the player must pass the limit with them too
for _dy, _why in ((0.0, None), (1.6, 'margin over the limit')):
    _st35, _g35, _, _ = _walk30(lambda k: (_tri30(0.2 * k), 17.0 + _dy * (k % 24 in (5, 6, 7))), far=[25.0, 25.0])
    check(_g35.get('Ana', {}).get('why') == _why, (_dy, _st35, _g35))
# readings that stand alone are left-out time, also when the player does not move
_st35 = _walk30(lambda k: (_tri30(0.2 * min(k, 150)), 15.0), change=_drop30(lambda i: i < 150 or i % 4 == 0))[0]['Ana']
check(_st35['left_out'] > 0.30, _st35)

# 36. The sprint tile: 10% ahead of everybody, two readings of the feet that agree, and a run that can be smoothed.
_ok36 = lambda v, **k: _one30(peak_speed_ms=v, peak_all_ms=k.pop('all', v), sprint_feet=k.pop('feet', [(v, v)] * 2), **k)
for _st, _g, _says in (
        ({'Ana': _ok36(5.5), 'Bo': _ok36(5.0)}, {}, ('Ana', None)),
        ({'Ana': _ok36(5.49), 'Bo': _ok36(5.0)}, {}, (None, 'another player can be as fast: 18.0 km/h')),
        ({'Ana': _ok36(5.5), 'Bo': _ok36(3.0, all=5.1)}, {}, (None, 'another player can be as fast: 18.4 km/h')),      # at a place that is not covered, or with feet that do not agree
        ({'Ana': _ok36(5.5)}, {'Cy': {'why': 'place not covered', 'peak_all_ms': 5.1}}, (None, 'another player can be as fast: 18.4 km/h')),
        ({'Ana': _ok36(5.5)}, {'Cy': {'why': 'place not covered', 'peak_all_ms': 4.9}}, ('Ana', None)),
        ({'Ana': _ok36(5.0, feet=[(5.2, 4.8), (5.2, 4.8)])}, {}, ('Ana', None)),
        ({'Ana': _ok36(5.0, feet=[(5.3, 4.8), (5.0, 5.0)])}, {}, (None, 'the box and the pose do not agree on the sprint: 19.1 and 17.3 km/h')),
        ({'Ana': _ok36(5.0, feet=[(5.0, 5.0), (6.0, 4.0)])}, {}, (None, 'the box and the pose do not agree on the sprint: 21.6 and 14.4 km/h')),
        *(({'Ana': _ok36(5.0, feet=f)}, {}, (None, 'the box and the pose cannot be compared at the sprint')) for f in (None, [], [None, (5.0, 5.0)], [(5.0, 5.0), None])),
        ({'Ana': _ok36(5.0, all=9.0)}, {}, (None, 'a sprint of 32 km/h is over the limit of 32 km/h')),
        ({'Ana': _ok36(3.8)}, {}, (None, 'no sprint of 14 km/h'))):
    check(_every30(_st, _g, sb._top_sprint) == {_says}, (_every30(_st, _g, sb._top_sprint), _says))
_two36 = lambda a, b, **k: _walk30({'1': lambda i: (_tri30(0.1 * a * i), 15.0), '2': lambda i: (_tri30(0.1 * b * i), 12.0)}, **k)
check(_two36(6.0, 5.2)[2][_S30][2] == 'Ana' and _two36(6.0, 5.7)[3][_S30].startswith('another player can be as fast'), (_two36(6.0, 5.2)[2:], _two36(6.0, 5.7)[2:]))
check(_two36(6.0, 3.0, change=lambda doc: doc.pop('det_every'))[3][_S30] == 'the box and the pose cannot be compared at the sprint', 'an old track file does not say which box is whose')
# one fast second in which the pose runs away from the box, 0.4 m over the second: each reading is still within 0.5 m of those next to it
def _apart36(d):
    def at(i):
        x = 2.0 + 0.45 * min(max(i - 100, 0), 12); off = d * (min(max(i - 100, 0), 12) / 12 - 0.5)
        return (x + (off if i % 2 else -off), 15.0)
    return _walk30(at)
check(_S30 in _apart36(0.0)[2], _apart36(0.0)[3])
_st36, _, _t36, _a36 = _apart36(0.4)
check(_S30 not in _t36 and _a36[_S30].startswith('the box and the pose do not agree on the sprint') and _st36['Ana']['peak_speed_ms'] * 3.6 > 14.0, (_st36, _a36))
# a fast stretch of three places between two holes: too short to smooth
_short36 = lambda i: (_tri30(0.05 * i) if not 96 <= i < 110 else 2.0 + 0.6 * (i - 96), 18.0 if 90 <= i < 96 or 104 <= i < 115 else 15.0)
_st36, _, _t36, _a36 = _walk30(_short36)
check(_st36['Ana']['peak_speed_ms'] < 1.0 < 3.0 < _st36['Ana']['peak_all_ms'] and _S30 not in _t36, (_st36, _a36))

# 37. "Only stricter" on many paths by chance, and on the real tracks of two films when they are on this Mac. `_all26` does the comparison.
import random
for _seed in range(40):
    _rng = random.Random(_seed); _p37 = {}
    for _n in ('1', '2'):
        x, y, vx, vy, _path = _rng.uniform(2, 8), _rng.uniform(11, 17), 0.0, 0.0, []
        for k in range(230):
            if _rng.random() < 0.08: vx, vy = _rng.uniform(-6, 6), _rng.uniform(-3, 3)
            x, y = min(9.5, max(0.5, x + 0.1 * vx)), min(19.0, max(10.5, y + 0.1 * vy))
            j = _rng.random() < 0.05
            _path.append((x + j * _rng.uniform(-1.5, 1.5), min(19.5, y + _rng.gauss(0, 0.08) + j * _rng.uniform(-2, 2))))
        _p37[_n] = (lambda path: lambda k: path[k])(_path)
    _gone37 = {k for k in range(230) if _rng.random() < 0.02}
    _walk30(_p37, change=_drop30(lambda i: i not in _gone37), far=_rng.choice((None, [3.0, 4.0], [40.0, 60.0])))
check(len(TURNED26) > 300, f'the other back glass: {len(TURNED26)} folders')
_real37 = os.path.expanduser(os.environ.get('REAL_TRACKS', '~/kicksmash/handoff/analysis/reel-exact-court/work/b3')); _runs37 = os.path.expanduser(os.environ.get('REAL_RUN', '~/kicksmash/handoff/analysis/tracker-far-pair/run/round1')); _n37 = 0
import glob, shutil
for _dir in sorted(glob.glob(_real37 + '/*-1080p')):
    _film = os.path.basename(_dir).split('-')[0]
    for _tracks in (None, os.path.join(_runs37, _film)):
        if _tracks and not os.path.isdir(_tracks): continue
        with tempfile.TemporaryDirectory() as td:
            shutil.copytree(_dir, td + '/work', symlinks=True); _m37 = td + '/work/match'
            for _f37 in glob.glob((_tracks or '') + '/c*.json') if _tracks else []: shutil.copy(_f37, _m37 + '/tracks/')
            _before37 = len(TURNED26); _all26(_m37, json.load(open(_m37 + '/match-1.json'))); check(len(TURNED26) == _before37 + 1, 'the court of a real film is exact'); _n37 += 1
print(f'real tracks: {_n37} folders' if _n37 else 'real tracks: none on this machine, skipped', file=sys.stderr)      # not on stdout: tests/score-bridge.test.ts reads the result line there

# ---- a count of the games from the film alone (honest.counted), behind "score_count": true
import contextlib, copy, io
_st = lambda s, g, near=0: {'sets': s, 'games': g, 'names': ['Far', 'Near'] if near else ['Near', 'Far']}      # near: the row of the pair at the near end
_sure = lambda t, b, a, p=0.995: {'serve_t': t, 'sure': True, 'p': p, 'won': None, 'before': b, 'after': a}
COUNT = {'verdict': sb.honest.COUNTED, 'pairs': ['', ''], 'points': [
    _sure(100.0, _st([0, 0], [5, 4]), _st([0, 0], [5, 4])), _sure(130.0, _st([0, 0], [5, 4]), _st([1, 0], [0, 0])),
    {'serve_t': 160.0, 'sure': False}, _sure(200.0, _st([1, 0], [0, 1]), None)]}


def spoiled(change):
    d = copy.deepcopy(COUNT); change(d); return d


check(sb.honest.counted(COUNT) and sb.honest.counted(spoiled(lambda d: d['points'][0]['before'].pop('names'))), 'a count that goes on, each row with its chance')
for _why, _change in {
        'a chance that is a yes': lambda d: d['points'][0].update(p=True), 'a chance that is a word': lambda d: d['points'][0].update(p='0.999'), 'a time that is a yes': lambda d: d['points'][0].update(serve_t=True), 'a time past all numbers': lambda d: d['points'][3].update(serve_t=10 ** 400),
        'another verdict': lambda d: d.update(verdict='agrees with the final score'), 'three pairs': lambda d: d['pairs'].append('C'), 'a pair that is no word': lambda d: d.update(pairs=['A', None]),
        'a row under the least chance': lambda d: d['points'][0].update(p=0.8999), 'no chance': lambda d: d['points'][0].pop('p'), 'a chance that is no number': lambda d: d['points'][0].update(p=float('nan')),
        'the times out of order': lambda d: d['points'][1].update(serve_t=99.0), 'two rows at one time': lambda d: d['points'][1].update(serve_t=100.0), 'a time that is no number': lambda d: d['points'][0].update(serve_t=float('nan')),
        'a set that went away': lambda d: d['points'][3]['before'].update(sets=[0, 0]), 'a game that went away': lambda d: d['points'][1]['before'].update(games=[4, 4]),
        'games again with no new set': lambda d: d['points'][1]['after'].update(sets=[0, 0]), 'eight games': lambda d: d['points'][3]['before'].update(games=[8, 7]), 'half a game': lambda d: d['points'][3]['before'].update(games=[0, 1.5]),
        'games that are a yes': lambda d: d['points'][0]['before'].update(games=[True, 0]), 'sets that are a no': lambda d: d['points'][0]['before'].update(sets=[False, 0]),
        'a time before the film': lambda d: d['points'][0].update(serve_t=-0.5), 'a time that is a no': lambda d: d['points'][0].update(serve_t=False), 'rows that are no list': lambda d: d.update(points={}), 'rows that are a word': lambda d: d.update(points=''),
        'a winner': lambda d: d['points'][0].update(won=0), 'no word on the winner': lambda d: d['points'][0].pop('won'),
        'no games': lambda d: d['points'][3]['before'].pop('games'), 'no word on the score after the ball': lambda d: d['points'][3].pop('after'), 'one name': lambda d: d['points'][0]['before'].update(names=['Near'])}.items():
    check(sb.honest.counted(spoiled(_change)) is False, _why)
check([sb.honest.counted(x) for x in (None, {}, [], {'verdict': sb.honest.COUNTED})] == [False] * 4, 'no count')
check(sb.honest.COUNT_SURE == 0.90 and sb.honest.counted(spoiled(lambda d: d['points'][0].update(p=0.90))) and sb.honest.counted(spoiled(lambda d: [r.update(p=0.9) for r in d['points'] if r['sure']])), 'the least chance is 0.90, and a row at it is shown')


SAID = []      # what the last run printed
_four = [{'id': f'p{k}', 'name': n, 'team': k // 2} for k, n in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]
# who.py: the tracks 0 and 1 are Bo and Ana (team 0), 2 and 3 are Cy and Di (team 1). Every clip has team 0 at the near end, where the first row of COUNT stands
WHO = {'state': 'sure', 'ask': [], 'tracks': [{'track': t, 'player': p, 'name': '', 'confidence': 0.99} for t, p in enumerate(('p1', 'p0', 'p2', 'p3'))], 'near_pairs': [[0, 1]] * 3}


def _count_run(req, doc=COUNT, serves=(5.0, 45.0, 85.0), film=((95.0, 125.0), (125.0, 155.0), (155.0, 185.0)), files=None, more=None, who=WHO, crowd=()):
    with tempfile.TemporaryDirectory() as td:
        m = os.path.join(td, 'match'); os.makedirs(m); J = lambda d, *f: json.dump(d, open(os.path.join(td, *f), 'w'))
        J({'clips': film}, 'film.json'); J({'stretches': [[40.0 * i, 40.0 * i + 30.0] for i in range(len(film))]}, 'match', 'stretches.json')
        if isinstance(doc, str): open(os.path.join(m, 'score-count.json'), 'w').write(doc)
        elif doc is not None: J(doc, 'match', 'score-count.json')
        os.makedirs(os.path.join(m, 'score-aside'))
        if who is not None: J(who, 'match', 'who.json')
        J({'clips': [{'crowd': True} if i in crowd else {} for i in range(len(film))]}, 'match', 'clips.json')
        for k, v in (files or {}).items(): open(os.path.join(m, k), 'wb').write(v) if isinstance(v, bytes) else J(v, 'match', k)      # bytes: the file as it is
        p = {'points': [{'id': f'c{i}', 'serve_t': s, 'won': 0, **(more or {}).get(i, {})} for i, s in enumerate(serves)], 'card': {'rows': []}, 'score_box': True, 'score_names': ['X', 'Y']}
        with contextlib.redirect_stdout(io.StringIO()) as said: got = sb.prepare_fastreel_score(m, req, p)
        SAID[:] = said.getvalue().splitlines()
        return got, p


_none = [{'code': 'A', 'score': '', 'players': _four}]
_named = lambda a, b, d=COUNT: sb.with_names(d, [a, b])
_got, _pts = _count_run({'matches': _none, 'score_count': True})
check(_got['score_doc'] == _named('Ana & Bo', 'Cy & Di') and {k: _got['score'][k] for k in ('shown', 'why', 'tier', 'points_shown')} == {'shown': True, 'why': None, 'tier': 'count', 'points_shown': 2}, ('no typed score: the box of the two rallies that the count is sure of', _got))
check(SAID == ['no box on the rally c2, served at 160.0 s: the count has no sure score for it'], ('the run names the rally with no box', SAID))
check(_pts['score_box'] is True and not {'card', 'score_names'} & set(_pts) and not any('won' in p for p in _pts['points']), ('the count gives a box and nothing else: no card, no names, no winner', _pts))
# the box names the two teams (the owner, 29 December 2026): the link between a row of the count and a team comes from the clips where the near pair is sure
check(_got['score_doc']['pairs'] == ['Ana & Bo', 'Cy & Di'] and 'Near' not in json.dumps(_got['score_doc']) and 'Far' not in json.dumps(_got['score_doc']) and 'no_box' not in _got['score'], ('no word for an end of the court goes to the drawer', _got['score_doc']))
check(COUNT['points'][0]['before']['names'] == ['Near', 'Far'] and sb.honest.counted(_got['score_doc']), 'the count that was read stays as it is, and the one with the names is still a good count')


def _teams(who=WHO, doc=COUNT, match=None, **k):
    """-> the names of the rows, or why there is no box; both as the job gives them."""
    got, p = _count_run({'matches': [dict(_none[0], **(match or {}))], 'score_count': True}, who=who, doc=doc, **k)
    why = got['score'].get('no_box')
    if why is None: return got['score_doc'] and got['score_doc']['pairs']
    check(got['score_doc'] is None and got['score']['shown'] is False and got['score']['why'] == 'no_score' and 'score_box' not in p and f'no score box: {why}' in SAID, ('no names, no box, and the run says why', got, SAID))
    return why


_near = lambda *pairs, **k: dict(WHO, near_pairs=[list(p) for p in pairs], **k)
_turned = spoiled(lambda d: [st.update(names=['Far', 'Near']) for st in (d['points'][0]['after'], d['points'][1]['before'], d['points'][1]['after'])])      # the ends change after the first rally
AB, CD = ['Ana & Bo', 'Cy & Di'], ['Cy & Di', 'Ana & Bo']
NOBODY = 'no clip says which team a row of the count is: in none is it sure which two partners stand at the near end'
check(_teams() == AB and _teams(_near((2, 3), (2, 3), (2, 3))) == CD, 'the pair at the near end is the row of the near end: several clips, one link')
check(_teams(_near((0, 1), (), ())) == AB and _teams(_near((), (2, 3), ())) == CD and _teams(_near((0, 1))) == AB, 'one clip is enough')
check(_teams(_near((0, 1), (2, 3), ()), _turned) == AB and _teams(_near((2, 3), (0, 1), ()), _turned) == CD, 'a change of ends between two clips: the other pair is near, the rows stay the same')
_why = _teams(_near((0, 1), (2, 3), ())); check(_why == 'the clips do not agree which team the first row of the count is: by c0 it is Ana & Bo and by c1 it is Cy & Di', ('two clips that say different links', _why))
check('do not agree' in _teams(_near((0, 1), (0, 1), ()), _turned), 'the ends change in the count and the same pair stays near: the two do not fit')
check(_teams(_near((0, 1), (0, 1), (2, 3))) == AB, 'the third rally has no sure row of the count, so its near pair says nothing')
for _what, _w in {'no who.json': None, 'a fast reel: nobody looked': {'state': 'left_out', 'tracks': [], 'ask': []}, 'no pairs in it': {k: v for k, v in WHO.items() if k != 'near_pairs'}, 'no near pair': _near((), (), ()), 'one near player': _near((0,), (1,), ()),
                  'one track twice': _near((0, 0), (1, 1), ()), 'three near players': _near((0, 1, 2), (0, 1, 3), ()), 'two opponents': _near((0, 2), (1, 3), ()), 'a track that is not in the list': _near((0, 9), (9, 1), ()),
                  'a track of nobody in the request': dict(WHO, tracks=[dict(t, player='x') if t['track'] == 0 else t for t in WHO['tracks']])}.items():
    check(_teams(_w) == NOBODY, ('no sure clip: no box, and the reason', _what, _teams(_w)))
# a file of the identity step that is broken or of another shape: no box, the reason, and the job goes on
UNREAD = {f: f'{f} cannot be read, so nobody knows which team a row of the count is' for f in ('who.json', 'clips.json')}
_broken = [b'{bad', b'', b'\xff\xfe', b'[' * 200000, b'"x"', b'[]', b'[1]', b'7', b'null']
for _raw in _broken[:-1]:
    check([_teams(files={f: _raw}) for f in UNREAD] == list(UNREAD.values()), ('a file that is broken', _raw[:20], [_teams(files={f: _raw}) for f in UNREAD]))
check(_teams(files={'who.json': b'null'}) == NOBODY and _teams(files={'clips.json': b'null'}) == UNREAD['clips.json'], 'null')
for _w in ({'tracks': [None]}, {'tracks': {'0': WHO['tracks'][0]}}, {'tracks': None}, {'tracks': 'x'}, {'tracks': [1]}, {'tracks': [dict(WHO['tracks'][0], track=[0])]}, {'tracks': [dict(WHO['tracks'][0], track={})]}, {'near_pairs': [None]}, {'near_pairs': [0, 1]},
           {'near_pairs': [[0, [1]]]}, {'near_pairs': [[0, None]]}, {'near_pairs': ['01']}, {'near_pairs': {'0': [0, 1]}}, {'near_pairs': 7}):
    check(_teams(dict(WHO, **_w)) == UNREAD['who.json'], ('who.json of another shape', _w, _teams(dict(WHO, **_w))))
for _c in ({}, {'clips': None}, {'clips': [None]}, {'clips': [{}, 1, {}]}, {'clips': {'0': {}}}, {'clips': 'x'}):
    check(_teams(files={'clips.json': _c}) == UNREAD['clips.json'], ('clips.json of another shape', _c, _teams(files={'clips.json': _c})))
check(_teams(dict(WHO, tracks=[dict(t, player=[t['player']]) for t in WHO['tracks']])) == NOBODY == _teams(dict(WHO, state=['sure'])), 'a player or a state that is no word: nobody is sure')
# exactly two sure partners: a third near player who is not sure, and two near players whom the request does not know
check(_teams(_near((0, 1, 2), (0, 1, 2), (), state='names', tracks=[dict(t, sure=t['track'] < 2) for t in WHO['tracks']])) == NOBODY, 'two sure partners and somebody else near')
check(_teams(_near((8, 9), (9, 8), ())) == NOBODY == _teams(_near((0, 1), (0, 1), (), tracks=[dict(t, player=f'x{t["track"]}') for t in WHO['tracks']])), 'two near players that nobody knows are no team')
# a name that is not sure ("goes_on" of who.py): only the clips where both near players are sure count
_some = lambda *sure: _near((0, 1), (2, 3), (), state='names', tracks=[dict(t, sure=t['track'] in sure) for t in WHO['tracks']])
check(_teams(_some(0, 1), _turned) == AB and _teams(_some(2, 3), _turned) == AB and _teams(_some(0, 2), _turned) == NOBODY and _teams(_some(0, 1)) == AB, 'one player of the near pair is not sure: this clip says nothing, also when it would say something else')
check(_teams(_near((0, 1), (2, 3), (), state='names')) == NOBODY, 'names that are not sure, and nobody says which')
# a clip with a fifth person proves no pair (portrait_checks.pairs_by_play), but it can object
check(_teams(crowd=(0, 1)) == NOBODY and _teams(crowd=(0,)) == AB and 'do not agree' in _teams(_near((0, 1), (2, 3), ()), crowd=(1,)), 'a clip with too many people')
# the words of the count for its rows: any capitals; other words are no end of the court
_words = lambda *w: spoiled(lambda d: [st.update(names=list(w)) for r in d['points'] if r['sure'] for st in (r['before'], r['after']) if st])
check(_teams(doc=_words('NEAR', 'far')) == AB and _teams(doc=_words('far', 'near')) == CD and [_teams(doc=_words(*w)) for w in (('Near', 'Near'), ('Left', 'Right'), ('', ''), ('Near', ''))] == [NOBODY] * 4, 'the words for the ends')
check(_teams(doc=spoiled(lambda d: [r[k].pop('names') for r in d['points'] if r['sure'] for k in ('before', 'after') if r[k]])) == NOBODY, 'a count that does not say the ends')
# the name of a team: its title from the request, else the first names of its two players; the title stays with its team when that team is the second row
check(_teams(match={'title_a': 'The Aces', 'title_b': 'Lob City'}) == ['The Aces', 'Lob City'] and _teams(_near((2, 3), (2, 3), ()), match={'title_a': 'The Aces', 'title_b': 'Lob City'}) == ['Lob City', 'The Aces'], 'the titles of the request')
check(_teams(match={'title_b': 'Lob City'}) == ['Ana & Bo', 'Lob City'] and _teams(match={'title_a': '  ', 'title_b': None}) == AB, 'a title for one team, and a title that says nothing')
check([_teams(match={'title_a': t}) for t in ('\U0001F525', '\U0001F525 \U0001F525', '...', '\u2605')] == [AB] * 4, 'a title with no letter and no digit is no title: the first names')
_people = lambda names, teams=(0, 0, 1, 1), **k: {'players': [dict({'id': f'p{i}', 'name': n, 'team': t}, **k) for i, (n, t) in enumerate(zip(names, teams))]}
check(_teams(match=_people(('Ana Maria Lopez', 'Bo Berg', 'Cy', 'Di Dahl'))) == AB == _teams(match=_people(('\U0001F525 Ana Lopez', 'Bo \U0001F525', '- Cy', 'Di'))), 'the first names only, and an emoji is no name')
check(_teams(match=_people(('Wilhelmina-Charlotte Long', 'Maximiliano', 'Cy', 'Di'))) == ['Wilhelmina-Charlotte & Maximiliano', 'Cy & Di'], 'a long name is not cut')
check(_teams(match=_people(('Ana', 'Bo', 'Cy', 'Di'), (1, 1, 2, 2))) == AB == _teams(match=_people(('Ana', 'Bo', 'Cy', 'Di'), 'aabb')) and _teams(match=_people(('Ana', 'Bo', 'Cy', 'Di'), (2, 2, 1, 1), ), who=WHO) == AB, 'the teams in the ways that a request writes them')
check(_teams(match={**_people(('Ana', 'Bo', 'Cy', 'Di'), (2, 2, 1, 1)), 'title_a': 'First', 'title_b': 'Second'}) == ['Second', 'First'], 'title_a is of the team with the lower number, as in teams_from_zero of the job')
check(_teams(dict(WHO, tracks=[dict(t, player=n) for t, n in zip(WHO['tracks'], ('Bo', 'Ana', 'Cy', 'Di'))]), match={'players': [{'name': p['name'], 'team': p['team']} for p in _four]}) == AB, 'players with no id: who.py calls them by their name')
# players whom the request does not tell apart: no names, whatever the clips say
APART = 'the request does not tell its players apart: two have the same name, or one has none'
_plain = lambda names, teams=(0, 0, 1, 1), **k: {'players': [{'name': n, 'team': t} for n, t in zip(names, teams)], **k}      # with no id
_called = lambda *names, pairs=((0, 1), (0, 1), ()): _near(*pairs, tracks=[{'track': t, **({} if n is None else {'player': n})} for t, n in enumerate(names)])
for _p, _names in (((2, 3), ('Alex', 'Bo', 'Alex', 'Di')), ((0, 1), ('Alex', 'Bo', 'Alex', 'Di')), ((0, 1), ('Alex', 'Alex', 'Cy', 'Di')), ((2, 3), ('Alex', 'Alex', 'Cy', 'Di')), ((0, 1), ('Alex', 'Bo', 'Alex ', 'Di'))):
    for _t in ({}, {'title_a': 'Aces', 'title_b': 'Lobs'}):
        check(_teams(_called(*_names, pairs=(_p, _p, ())), match=_plain(_names, **_t)) == APART, ('two players with one name and no id', _names, _p, _t))
check(_teams(match={'players': [dict(p, id='p0' if p['id'] == 'p2' else p['id']) for p in _four]}) == APART, 'one id in both teams')
_noname = {'players': [{'team': 0}] + _four[1:], 'title_a': 'Aces', 'title_b': 'Lobs'}
check([_teams(_called(w, 'p1', 'p2', 'p3'), match=_noname) for w in (None, 'None', '')] == [APART] * 3, 'a player with no id and no name is not the player of a track that has none')
check(_teams(_called(None, 'p1', 'p2', 'p3')) == NOBODY == _teams(_called('', 'p1', 'p2', 'p3')), 'a track that has no player')
check(_teams(match=_people(('Alex Ray', 'Bo', 'Alex Lee', 'Di'))) == ['Alex & Bo', 'Alex & Di'], 'the same first name and two ids: the request tells them apart')
_two = 'the request does not give two different names for the two teams'
check([_teams(match=m) for m in (_people(('Ana', 'Bo', 'Ana', 'Bo')), _people(('Ana', '', 'Cy', 'Di')), {'title_a': 'Near', 'title_b': 'Far'}, {'title_a': 'FAR'}, {'title_a': 'Aces', 'title_b': 'aces'}, _people(('Ana', '\U0001F525', 'Cy', 'Di')))] == [_two] * 6, 'names with which nobody can tell who leads')
check([_teams(match=m) for m in ({'players': []}, _people(('Ana', 'Bo', 'Cy', 'Di'), (0, 0, 0, 0)))] == ['the request does not say who plays with whom'] * 2, 'no two teams')
check([_teams(match=_people(('Ana', 'Bo', 'Cy', 'Di'), t)) for t in ((0, 0, 1, None), (0, 0, None, None), (0, 0, '', ''), (0, 0, 1, ' '), (0, 0, 1, 2))] == ['the request does not say who plays with whom'] * 5, 'a player with no team is no team of its own, and three teams are not two')
check(_teams(match={'players': [{k: v for k, v in p.items() if k != 'team' or p['id'] != 'p3'} for p in _four[:2] + _four[3:]]}) == 'the request does not say who plays with whom' == _teams(match={'players': [dict(p, no_team=True) if p['id'] == 'p3' else p for p in _four]}), 'no word on the team, also after the job has counted the teams from zero')
check(_teams(match=_people(('Ana', 'Bo', 'Cy', 'Di'), 'AaBb')) == AB, 'one team in capitals and in small letters')
# a sign that no font has goes, and the box stays; a letter that no font has: a count has no box, with the reason, and a typed score keeps all it has. The font of the app stands in for the house font
with tempfile.TemporaryDirectory() as td:
    _fonts = os.path.join(td, 'fonts'); os.makedirs(_fonts); os.symlink(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../src/lib/og/fonts/Inter-ExtraBold.ttf'), os.path.join(_fonts, 'BarlowCondensed-ExtraBold.ttf'))
    _home = sb.no_font.__defaults__; sb.no_font.__defaults__ = (_fonts,)
    _keep = sb.count_of_film.__defaults__, sb.prepare_fastreel_score.__defaults__; sb.prepare_fastreel_score.__defaults__ = (*_keep[1][:-1], _fonts)
    try:
        _fire, _lost = 'Aces \U0001F525', 'Aces \U00013000'      # an emoji; a letter (of old Egypt) that no font of the list has
        _no = f'no font of the job can draw the whole name "{_lost}"'; _far = _near((2, 3), (2, 3), ())
        check(_teams(match={'title_a': _fire}) == [_fire, 'Cy & Di'] and _teams(_far, match={'title_a': _fire}) == ['Cy & Di', _fire], 'a sign that no font has: the box stays, and the drawer leaves the sign out')
        check(_teams(match={'title_a': _lost}) == _no == _teams(_far, match={'title_a': _lost}), 'a letter that no font has, in the first row and in the second')
        _fb = sb.script_fonts.FALLBACKS; sb.script_fonts.FALLBACKS = []      # a font of the cloud image has these two signs (a Mac has none): here only the house font counts, on every machine
        check([_teams(match={'title_a': a, 'title_b': b}) for a, b in (('Aces \U0001F110', 'Aces \U0001F111'), ('\U0001F110', 'Lobs'))] == ['without the signs that no font of the job can draw, the two teams do not have two different names'] * 2, 'what is left of the names is the same, or nothing')
        sb.script_fonts.FALLBACKS = _fb
        _long = ['W' * 30 + '1', 'W' * 30 + '2']; _draws = all(importlib.util.find_spec(m_) for m_ in ('PIL', 'cv2', 'numpy'))      # without Pillow the job cannot know it, and the drawer says it
        check(_teams(match={'title_a': _long[0], 'title_b': _long[1]}) == ('cut to the width of the box, the two teams do not have two different names' if _draws else _long), 'two long names that are the same when they are cut')
        check(_teams(match={'title_a': 'W' * 30, 'title_b': 'Lobs'}) == ['W' * 30, 'Lobs'], 'one long name that is cut')
        check(_teams() == AB and _teams(match={'title_a': 'Zoë & Łukasz', 'title_b': 'Анна & Иван'}) == ['Zoë & Łukasz', 'Анна & Иван'], 'names that a font has')
        m = os.path.join(td, 'match'); os.makedirs(m); J = lambda d, *f: json.dump(d, open(os.path.join(td, *f), 'w')); J({'clips': film}, 'film.json'); J({'stretches': stretches}, 'match', 'stretches.json'); J(eng_ok, 'match', 'score-engine.json')
        _all_of = []
        for _title in ('Aces', _fire, _lost, '\U0001F525', 'A' + '\u0301' * 300):
            _p = {'points': [{'id': 'c0', 'start_t': 3.5, 'serve_t': 5.0, 'dead_t': 17.0}]}
            with contextlib.redirect_stdout(io.StringIO()) as _said: _s = sb.prepare_fastreel_score(m, {'matches': [{'score': '6-0', 'title_a': _title, 'title_b': 'Lobs'}]}, _p)
            check(_s['score']['shown'] is True and 'no_box' not in _s['score'] and _s['score']['points_shown'] > 0 and _s['score_doc'] and _p['score_box'] is True and _p['points'][0]['won'] == 0 and 'no score box' not in _said.getvalue(), ('a typed score', _title, _s['score']))
            _all_of.append((_s['score'], _p['points'], json.dumps(_p.get('card')).replace(json.dumps(_title)[1:-1], 'Aces')))
        check(_all_of[1:] == _all_of[:1] * 4 and _p['card']['rows'], ('whatever the name: the same score, the same winners, the same card', _all_of))
    finally: sb.no_font.__defaults__ = _home; sb.count_of_film.__defaults__, sb.prepare_fastreel_score.__defaults__ = _keep
_old = _count_run({'matches': _none}, doc=None)
check(_old[0]['score']['why'] == 'no_score' and _old[0]['score_doc'] is None and 'score_box' not in _old[1], 'what a film with no typed score gets today')
for _why, _r in {'the switch is off': _count_run({'matches': _none}), 'the switch is a word': _count_run({'matches': _none, 'score_count': 'true'}), 'no count in the folder': _count_run({'matches': _none, 'score_count': True}, doc=None),
                 'a count that is refused': _count_run({'matches': _none, 'score_count': True}, doc=spoiled(lambda d: d['points'][0].update(p=0.5)))}.items():
    check(_r == _old, ('as today: ' + _why, _r))
for _text in ('', 'not json', '{"verdict": "counted from the film"', '[]', 'null', '"counted from the film"', '[' * 200000):
    check(_count_run({'matches': _none, 'score_count': True}, doc=_text) == _old and 'no good match/score-count.json' in SAID[0], ('a file that is no count: refused, and the run goes on', _text[:40], SAID))
_count_run({'matches': _none}, doc='not json'); check(SAID == [], 'the switch is off: nobody reads the file, and nothing is said')
_unsure = dict(serves=(85.0,), film=((95.0, 125.0), (125.0, 155.0), (155.0, 185.0)))
check(_count_run({'matches': _none, 'score_count': True}, **_unsure) == _count_run({'matches': _none}, **_unsure), 'the only rally of the reel is one that the count is not sure of: as today')
check(_count_run({'matches': _none * 2, 'score_count': True})[0]['score_doc'] is None, 'two matches in one upload: the count is of one of them, and nobody says which')
# the job counts the rallies that the drawer gives a box (scorebox.Corner.lay): the same questions
_boxes = lambda **k: _count_run({'matches': _none, 'score_count': True}, **k)[0]['score'].get('points_shown')
check(_boxes(more={0: {'match_sure': False}}) == 1 and _boxes(more={0: {'match': 'x/match-1.json'}}) == 2 and _boxes(more={2: {'match': 'x/match-2.json'}}) is None, 'a rally of a match that is not sure has no box, and a reel with a rally of a second match has none')
check([_boxes(serves=(5.0 + d, 45.0, 85.0)) for d in (1.9, -1.9, 2.1, -2.1)] == [2, 2, 1, 1], 'a row more than 2 s from the serve is another point')
_beside = lambda t, sure_t: spoiled(lambda d: d.update(points=[{'serve_t': t, 'sure': False}, dict(d['points'][0], serve_t=sure_t)]))
check([_boxes(doc=_beside(*x), serves=(5.0,), film=((95.0, 125.0),)) for x in ((100.0, 101.5), (98.5, 100.0))] == [None, 1], 'the row of the rally is not sure: the sure row 1.5 s after it, of another point, does not give its score')
check(_boxes(serves=(5.0, 45.0, 100.0), film=((95.0, 125.0),)) == 1, 'a clip with no place in the film has no box, also when its time in the clip file is the film time of a row')
for _file in ('score-engine.json', 'score-aside/score-engine.json'):
    for _doc in ({'ok': False, 'points': []}, {}):
        check(_count_run({'matches': _none, 'score_count': True}, files={_file: _doc}) == _count_run({'matches': _none}, files={_file: _doc}), ('the older engine wins, also when a fast reel put it aside, and also when its file is empty', _file, _doc))
with tempfile.TemporaryDirectory() as td:
    _f = os.path.join(td, 'score-sets.json')
    for _text, _count_made in ((json.dumps(COUNT), True), ('{"verdict": "agrees with the final score"}', False), ('{}', False), ('[]', False), ('not json', False)):
        open(_f, 'w').write(_text); check(sb.is_count_file(_f) is _count_made, _text[:40]); sb.drop_count(td); check(os.path.exists(_f) is not _count_made, ('only a count goes away', _text[:40]))
        _a = os.path.join(td, 'score-aside', 'score-sets.json'); os.makedirs(os.path.dirname(_a), exist_ok=True); open(_a, 'w').write(_text); sb.drop_count(td); check(os.path.exists(_a) is not _count_made, ('also one that a fast reel put aside', _text[:40]))
_eng = {'score-engine.json': {'ok': False, 'points': []}}
check(_count_run({'matches': _none, 'score_count': True}, files=_eng) == _count_run({'matches': _none}, files=_eng), 'a folder with the older score engine keeps the older rules')

# ---- the row of a rally whose serve the ball moved after the count was made (honest.count_row): by the start that the finder found first, "found" of film-plan.json
_no = lambda t: {'serve_t': t, 'sure': False}
_yes = lambda t: _sure(t, _st([0, 0], [1, 0]), None)


def _row_of(serve, found, rows, film=((95.0, 125.0),), **more):
    """One rally: `serve` in film seconds, its clip starts at 95 s of the film and at 0 of the clean file. -> (the time of its row or None, the time of its serve)."""
    p = {'id': 'c0', 'serve_t': round(serve - 95.0, 3), **more}
    row, at = sb.honest.count_row(p, {'points': rows}, [p], [[0.0, 30.0]], list(film), found); return row and row['serve_t'], round(at, 3)


check(_row_of(104.4, [100.0], [_yes(80.0), _yes(100.0), _yes(130.0)]) == (100.0, 104.4), 'the serve moved 4.4 s: the row at the start that was found first')
check(_row_of(104.4, [], [_yes(100.0)]) == (None, 104.4), 'planted: without that start there is no box')
check(_row_of(104.4, [100.0], [_yes(80.0), _yes(104.4), _yes(130.0)]) == (None, 104.4), 'no row at that start: no box, also when a row stands at the serve. A count must keep its rows at the starts that were found first')
check(_row_of(112.0, [100.0], [_yes(97.5), _yes(112.0)]) == (None, 112.0) and _row_of(100.0, [110.0], [_yes(100.0)]) == (None, 100.0), 'the serve moved to the serve of another point: not the row of that one')
check(_row_of(100.0, [None], [_yes(100.0)]) == (None, 100.0), 'nobody knows the start of this rally: no box, and the serve is not asked')
check([_row_of(104.4, [100.0], r)[0] for r in ([_yes(100.0), _yes(101.5)], [_yes(98.5), _yes(100.0)], [_yes(100.0), _no(101.5)], [_yes(97.9), _yes(100.0), _yes(102.1)])] == [None, None, None, 100.0], 'two rows at the start: nobody knows which, so no box')
check([_row_of(104.4, f, [dict(_yes(100.0), sure=v)])[0] for f in ([100.0], []) for v in (1, 'yes')] == [None] * 4 and _row_of(100.0, [], [dict(_yes(100.0), sure=1)])[0] is None, 'sure is true, and no other word or number')
check(_row_of(104.4, [100.0], [_yes(100.0)], serve_t='9.4') == (100.0, 104.4) and _row_of(100.0, [], [_yes(100.0)], serve_t='5.0') == (100.0, 100.0), 'a serve that is written as text')
check([_row_of(s, [], [_yes(100.0)])[0] for s in (97.9, 98.0, 102.0, 102.1)] == [None, 100.0, 100.0, None], 'no start in the plan: the row within 2 s of the serve, as before')
check([_row_of(107.0, [f], [_yes(100.0)])[0] for f in (97.9, 98.0, 102.0, 102.1)] == [None, 100.0, 100.0, None], 'and within 2 s of the start that was found first')
check(_row_of(104.4, [100.0], [_yes(94.0), _no(100.0), _yes(105.0)]) == (None, 104.4), 'its row is not sure: no box, and not the row of the next point, which is nearer to the serve')
check(_row_of(95.5, [100.0], [_yes(95.0), _no(100.0), _yes(105.0)]) == (None, 95.5), 'and not the row of the point before it')
check(_row_of(118.4, [100.0], [_yes(100.0), _yes(118.5)]) == (100.0, 118.4) and _row_of(118.4, [100.0], [_no(100.0), _yes(118.5)]) == (None, 118.4), 'two found points that are one rally: the row of the first one only')
check(_row_of(104.4, [100.0], [_yes(9.0), _yes(100.0)]) == (100.0, 104.4), 'the time of the serve is that of the film, also when a row stands at that time of the clip')
_p1 = {'id': 'c1', 'serve_t': 49.4}; _doc1 = {'points': [_yes(100.0), _yes(130.0)]}; _in = [[0.0, 30.0], [40.0, 70.0]], [[95.0, 125.0], [125.0, 155.0]]
check([(sb.honest.count_row(_p1, _doc1, [_p1], *_in, f)[0] or {}).get('serve_t') for f in ([100.0, 130.0], [100.0], [90.0, 100.0, 130.0], [130.0, 100.0, 1.0], [])] == [130.0] + [None] * 4, 'each clip has its own start in the list, and a list of more or fewer clips has none')
check(_row_of(104.4, [100.0], [_yes(100.0)], film=())[0] is None, 'a clip with no place in the film has no box')
check([sb.honest.count_row(q, _doc1, [q], S, _in[1], [100.0, 130.0]) for q, S in ((_p1, []), (_p1, _in[0][:1]), (dict(_p1, id='c5'), _in[0]))] == [(None, 49.4)] * 3, 'nor has a clip that the clean file does not have, or a number with no clip, though the plan has its start')
check(_row_of(104.4, [100.0], [_yes(100.0)], match_sure=False)[0] is None and _row_of(104.4, [100.0], [_yes(100.0)], match='match/match-2.json')[0] is None, 'nor has a rally of another match, or of nobody knows which')
# the job: the plan of the clips in its folder, and the box of the rally that moved
_CUT = [[95.0, 125.0], [125.0, 155.0], [155.0, 185.0]]; _plan_of = lambda *f, **k: {'plan': 'points', 'rallies': 9, 'stretches': _CUT, 'serves': [[104.4, 120.0], [130.0, 150.0], [160.0, 180.0]], 'found': list(f), **k}
_moved = dict(serves=(9.4, 45.0, 85.0)); _plan = lambda *f, **k: {'film-plan.json': _plan_of(*f, **k)}; _not_used = 'the starts that were found first (match/film-plan.json) are not used: '
_boxes = lambda **k: _count_run({'matches': _none, 'score_count': True}, **k)[0]['score'].get('points_shown')
check(_boxes(**_moved) == 1 and SAID[0] == 'no box on the rally c0, served at 104.4 s: the count has no sure score for it', ('planted: the plan does not say where it was found first', SAID))
check(_boxes(files=_plan(100.0, 130.0, 160.0), **_moved) == 2 and SAID == ['no box on the rally c2, served at 160.0 s: the count has no sure score for it'], ('the rally that moved has its box again', SAID))
check(_boxes(files=_plan(100.0, None, 160.0), **_moved) == 1 and SAID[0] == 'no box on the rally c1, served at 130.0 s: the count has no sure score for it', ('nobody knows the start of c1: no box, though a row stands at its serve', SAID))
check([_boxes(files={'film-plan.json': f}) for f in ({'plan': 'longest'}, {})] == [2] * 2 and len(SAID) == 1, ('a plan that says no starts: as before, and no word on it', SAID))
for _f, _why in ((b'{', 'the file cannot be read'), (b'[' * 200000, 'the file cannot be read'), ([1], 'the file cannot be read'), ({'found': None}, 'it is not a list of times'), ({'found': 123}, 'it is not a list of times'), (_plan_of(500.0, 600.0, 700.0, stretches=[[495.0, 525.0], [595.0, 625.0], [695.0, 725.0]], serves=[[500.0, 520.0], [600.0, 620.0], [700.0, 720.0]]), 'the plan is of other clips')):
    check(_boxes(files={'film-plan.json': _f}) == 2 and SAID[0] == _not_used + _why and len(SAID) == 2, ('a plan that cannot be trusted: the job goes on as with no such starts, and says why in one line', str(_f)[:40], SAID))
with tempfile.TemporaryDirectory() as td:
    _m = os.path.join(td, 'match'); os.makedirs(_m); _good = _plan_of(100.0, 130.0, None); _told = []
    def _first(plan, clips=_CUT):
        """What `first_found` gives for this plan (text: the file as it is) and these clips of the film, and the end of its one line."""
        open(os.path.join(_m, 'film-plan.json'), 'w').write(plan if isinstance(plan, str) else json.dumps(plan)); open(os.path.join(td, 'film.json'), 'w').write(clips if isinstance(clips, str) else json.dumps({'clips': clips}))
        _told.clear(); got = sb.honest.first_found(_m, say=_told.append); check(len(_told) <= 1 and all(x.startswith(_not_used) for x in _told), _told); return got, _told[0][len(_not_used):] if _told else None
    check(sb.honest.first_found(_m, say=_told.append) == [] and not _told, 'no plan: an older run, and no word on it')
    check(_first(_good) == ([100.0, 130.0, None], None) and _first({**_good, 'found': [100, 130, 160]}) == ([100, 130, 160], None), 'the plan of these clips')
    _was = os.getcwd(); _first(_good); _here = []
    try:
        for _d, _to in ((_m, ''), (td, 'match')): os.chdir(_d); _here.append(sb.honest.first_found(_to))
    finally: os.chdir(_was)
    check(_here == [[100.0, 130.0, None]] * 2, ('a folder that is told from where the job stands', _here))
    check([_first(p) for p in ({}, {k: v for k, v in _good.items() if k != 'found'})] == [([], None)] * 2, 'a plan with no word on the starts')
    check([_first(p) for p in ('{', '', '[' * 200000, '[1]', 'null', '"found"', '7')] == [([], 'the file cannot be read')] * 7, 'a plan that cannot be read')
    _none_of = lambda why, cases: check([_first(*c) for c in cases] == [([], why)] * len(cases), (why, [_first(*c) for c in cases]))
    _none_of('it is not a list of times', [({**_good, 'found': f},) for f in (None, 123, '100', {'0': 100.0}, True, [100.0, 130.0, 'bad'], ['100', '130', '160'], [100.0, True, 160.0], [100.0, float('nan'), 160.0], [100.0, 130.0, float('inf')], [100.0, 130.0, 10 ** 400], [100.0, [130.0], 160.0])])
    _none_of('the plan does not have the clips of this reel', [({**_good, 'found': f},) for f in ([], [100.0], [100.0, 130.0], [90.0, 100.0, 130.0, 160.0])] + [({k: v for k, v in _good.items() if k != q},) for q in ('stretches', 'serves')] + [({**_good, q: v},) for q in ('stretches', 'serves') for v in (None, 5, _CUT[:2], _CUT + [[185.0, 200.0]], [[95.0], *_CUT[1:]], [[None, 125.0], *_CUT[1:]], ['ab', *_CUT[1:]], [['95', '125'], *_CUT[1:]], [None, *_CUT[1:]])]
             + [(_good, c) for c in (_CUT[:2], _CUT + [[185.0, 200.0]], [], None, 'x', '{', '[]', '[' * 200000, [[95.0, None], *_CUT[1:]])])
    os.remove(os.path.join(td, 'film.json')); _told.clear(); check(sb.honest.first_found(_m, say=_told.append) == [] and len(_told) == 1, 'nobody knows where the clips are in the film')
    _ends = lambda k, by, L=_CUT: [[x + by if (i, j) == k else x for j, x in enumerate(s)] for i, s in enumerate(L)]
    check([_first(_good, _ends((1, 1), by))[1] for by in (-0.084, 0.09, -0.11, 0.11, -30.0)] == [None, None] + ['the plan is of other clips'] * 3, 'the film may end up to two pictures of a clip beside the plan (an even number of pictures), and no more')
    check([_first(_good, _ends((i, j), 0.11))[1] for i in range(3) for j in range(2)] == ['the plan is of other clips'] * 6, 'each end of each clip counts')
    _none_of('a start does not stand at its own rally', [({**_good, 'found': f},) for f in ([160.0, 100.0, 130.0], [130.0, 100.0, 160.0], [100.0, 160.0, 130.0], [100.0, 100.0, 160.0], [120.0, 130.0, 160.0], [100.0, 119.9, 160.0], [-1.0, 130.0, 160.0], [100.0, None, 149.9], [100.0, 130.0, 180.0])])
    check([_first({**_good, 'found': f})[1] for f in ([0.0, 120.0, 150.0], [119.9, 149.9, 179.9], [None, None, None])] == [None] * 3, 'a start may stand from the dead ball of the clip before it to its own')
    with contextlib.redirect_stdout(io.StringIO()) as _out: check(sb.honest.first_found(_m) == [None] * 3, 'none known'); open(os.path.join(_m, 'film-plan.json'), 'w').write('{'); sb.honest.first_found(_m)
    check(_out.getvalue() == _not_used + 'the file cannot be read\n', 'the line goes to the log')

print('ok', CHECKS, 'checks')
