"""Unit tests for v8f exposure graduated ND, flash-free ending, music continuity, and winning replays (pure stdlib).

usage: python3 -I scripts/highlights/test_exposure.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exposure as exp
import score_bridge as sb

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


# 1. Evenly lit indoor/night courts stay 100% untouched (no-op).
p_even = exp.plan_graduated_nd(far_p90=155.0, near_p90=142.0, far_clip_frac=0.0)
check(p_even['active'] is False and p_even['gain_top'] == 1.0 and p_even['yellow_boost'] == 0.0, p_even)

p_bright_even = exp.plan_graduated_nd(far_p90=205.0, near_p90=190.0, far_clip_frac=0.01)
check(p_bright_even['active'] is False, p_bright_even)

# 2. AH68 sunlit backlit court (far_p90=213, near_p90=137 -> delta +76) activates graduated ND + subtle yellow vibrancy.
p_sun = exp.plan_graduated_nd(far_p90=213.0, near_p90=137.0, far_clip_frac=0.003)
check(p_sun['active'] is True, p_sun)
check(0.70 <= p_sun['gain_top'] <= 0.90, p_sun)
check(1.10 <= p_sun['gamma_top'] <= 1.32, p_sun)
check(0.14 <= p_sun['yellow_boost'] <= 0.25, p_sun)

# 3. Extreme glare (far_p90=248, clip=0.18) clamps safely above 0.68 (never turns far court black).
p_ext = exp.plan_graduated_nd(far_p90=248.0, near_p90=120.0, far_clip_frac=0.18)
check(p_ext['active'] is True and p_ext['gain_top'] >= 0.68 and p_ext['gamma_top'] <= 1.32, p_ext)

# 4. music.py keeps beat unbroken across stats_card + outro with 3.0s fade and logs stats_card_beat_min.
msrc = open(os.path.join(HERE, 'music.py'), encoding='utf-8').read()
check("('stats_card', 'card')" in msrc, 'music.py must treat stats_card as part of continuous outro beat')
check("'stats_card_beat_min'" in msrc, 'music.py must emit stats_card_beat_min for reel_qa')
check("3.0 * SR" in msrc, 'music.py must fade smoothly over 3.0 s')
check("starts = [h['hit'] for h in hits]" in msrc, 'music.py must not cut/restart track at stats_card boundary')

# 5. render.py and reel_points.py eliminate pitch-black card flashes and wire exposure.py + fade_audio_out.
rsrc = open(os.path.join(HERE, 'render.py'), encoding='utf-8').read()
check('import exposure' in rsrc and 'apply_graduated_nd' in rsrc, 'render.py must wire exposure.apply_graduated_nd')
check('0.38' in rsrc and 'fade_audio_out' in rsrc, 'render.py must soften card dim floor and support fade_audio_out')

rpsrc = open(os.path.join(HERE, 'reel_points.py'), encoding='utf-8').read()
check("'exposure.py'" in rpsrc and "'fade_audio_out'" in rpsrc, 'reel_points.py must check exposure.py mtime and fade last clip audio')

# 6. fast_points.ball_spans respects stored npz fps (safe for 60 fps ball4k files).
fpsrc = open(os.path.join(HERE, 'fast_points.py'), encoding='utf-8').read()
bs_body = fpsrc.split('def ball_spans(')[1].split('def effective_net_y(')[0]
check("d['fps']" in bs_body, 'ball_spans must read stored d[fps] for 60 fps compatibility')

# 7. _pick_winning_replay_candidates alternates teams and respects max_replays cap.
team_of = {0: 0, 1: 0, 2: 1, 3: 1}
cands = [
    {'clip_id': 'c0', 'who': 2, 't': 30.8, 'score': 4.1, 'finishing': True, 'overhead': False, 'wrist_speed': 0.12},
    {'clip_id': 'c4', 'who': 3, 't': 163.6, 'score': 3.9, 'finishing': True, 'overhead': False, 'wrist_speed': 0.11},
    {'clip_id': 'c2', 'who': 0, 't': 100.9, 'score': 3.8, 'finishing': True, 'overhead': True, 'wrist_speed': 0.19},
]
picked = sb._pick_winning_replay_candidates(cands, team_of, max_replays=2)
check(len(picked) == 2 and {team_of[x['who']] for x in picked} == {0, 1}, picked)

# 8. refine_fastreel_points attaches engine_won and won_confidence without clobbering honest.strip.
pts_doc = {
    'points': [{
        'id': 'c0', 'start_t': 13.0, 'serve_t': 14.38, 'last_t': 30.75, 'dead_t': 31.50, 'end': 35.0,
        'hits': [14.38, 16.0, 20.0, 25.0, 30.75],
    }],
}
eng_doc = {'points': [{'serve_t': 14.38, 'dead_t': 31.50, 'won': 1, 'confidence': 0.91}]}
sb.refine_fastreel_points(pts_doc, engine=eng_doc, stretches=[[10.0, 40.0]], film=[[10.0, 40.0]])
p0 = pts_doc['points'][0]
check(p0.get('engine_won') == 1 and abs(float(p0.get('won_confidence')) - 0.91) < 1e-3, p0)

# 8. AH69 regression: score_bridge has top-level math import, and select_v8f_replays runs cleanly when numpy is available
check(hasattr(sb, 'math'), 'score_bridge must import math at module top level')
import json as _json
import tempfile as _tf
try:
    import numpy as _np_chk
    with _tf.TemporaryDirectory() as _td:
        os.makedirs(os.path.join(_td, 'tracks'))
        os.makedirs(os.path.join(_td, 'ball4k'))
        _fs = list(range(0, 360))
        _kp0 = []
        for _fi in _fs:
            _pts_k = [[760.0, 540.0, 0.9]] + [[760.0, 620.0, 0.9]] * 16
            if 255 <= _fi <= 280:
                _pts_k[10] = [760.0 + 28.0 * (_fi - 255), 510.0 - 6.0 * (_fi - 255), 0.9]
            _kp0.append(_pts_k)
        with open(os.path.join(_td, 'tracks', 'c0.json'), 'w') as _fh:
            _json.dump({
                't0': 0.0, 'fps': 30.0,
                'players': {
                    '0': {'f': _fs, 'box': [[700, 500, 820, 820]] * len(_fs), 'head': [[760, 520]] * len(_fs), 'kp': _kp0},
                    '2': {'f': _fs, 'box': [[1200, 520, 1320, 840]] * len(_fs), 'head': [[1260, 540]] * len(_fs)},
                },
            }, _fh)
        _fl = [{'pts': [[int(round(8.9 * 60)) + k, 760.0 + 18.0 * k, 660.0 - 14.0 * k, 5.0, 55.0] for k in range(14)], 'travel': 300.0, 'body': 0.1}]
        _np_chk.savez_compressed(os.path.join(_td, 'ball4k', 'c0.npz'), t0=0.0, fps=60.0, flights=_json.dumps(_fl))
        _pts_r = {
            'points': [{
                'id': 'c0', 'start_t': 0.0, 'serve_t': 1.0, 'last_t': 9.0, 'dead_t': 9.8, 'end': 12.0,
                'engine_won': 0, 'won_confidence': 0.92,
                'hits': [1.0, 3.0, 5.0, 7.0, 8.9],
            }],
        }
        _rep_sel = sb.select_v8f_replays(_pts_r, _td, {0: 0, 2: 1})
        check(len(_rep_sel.get('kept') or []) == 1, f'select_v8f_replays kept winning finishing shot: {_rep_sel}')

        # AH82/AH84: trim_dead_tail_from_ball_and_tracks trims 8s post-point arm-reach high-five (dx=195px) + bounce/toss tail (c4 fix)
        _fs2 = list(range(0, 600, 2))
        _bx2_p0 = [[700, 560, 820, 880] if f < 390 else [880, 560, 1000, 880] for f in _fs2]
        _bx2_p1 = [[1250, 560, 1370, 880] if f < 390 else [1075, 595, 1195, 915] for f in _fs2]
        with open(os.path.join(_td, 'tracks', 'c4.json'), 'w') as _fh:
            _json.dump({
                't0': 0.0, 'fps': 30.0, 'far': [],
                'players': {
                    '0': {'f': _fs2, 'box': _bx2_p0},
                    '1': {'f': _fs2, 'box': _bx2_p1},
                },
            }, _fh)
        _fl4 = [
            {'pts': [[int(3.0 * 60) + k, 600.0 + 30.0 * k, 520.0 - 10.0 * k] for k in range(12)], 'travel': 360.0, 'body': 0.1},
            {'pts': [[int(9.5 * 60) + k, 320.0 + 25.0 * k, 440.0 - 15.0 * k] for k in range(14)], 'travel': 380.0, 'body': 0.1},
            # Post-point short bounce before huddle (x_span=40 < 180) must NOT hijack new_last (AH85)!
            {'pts': [[int(11.1 * 60) + k, 820.0 + 5.0 * k, 520.0 + 20.0 * k] for k in range(8)], 'travel': 170.0, 'body': 0.1},
            # Post-huddle near-court bounces/tosses (y_min=430, x_span=98 within 1.5s; horizontal toss 5s later) — ignored!
            {'pts': [[int(14.5 * 60) + k, 800.0 + 10.0 * k, 430.0 + 18.0 * k] for k in range(10)], 'travel': 210.0, 'body': 0.1},
            {'pts': [[int(18.0 * 60) + k, 668.0 - 34.0 * k, 492.0 - 5.0 * k] for k in range(11)], 'travel': 345.0, 'body': 0.1},
        ]
        _np_chk.savez_compressed(os.path.join(_td, 'ball4k', 'c4.npz'), t0=0.0, fps=60.0, flights=_json.dumps(_fl4))
        _pts_c4 = {
            'points': [{
                'id': 'c4', 'start_t': 0.0, 'serve_t': 1.0, 'last_t': 17.8, 'dead_t': 18.6, 'end': 21.5,
                'hits': [1.0, 3.0, 9.5, 11.4, 13.5, 16.0, 18.0],
            }],
        }
        _tr_rep = sb.trim_dead_tail_from_ball_and_tracks(_pts_c4, _td, team_of={0: 0, 1: 0})
        check(
            len(_tr_rep) == 1 and _pts_c4['points'][0]['last_t'] == 9.5 and _pts_c4['points'][0]['dead_t'] <= 12.6,
            f'AH85 dead-tail trim failed: {_tr_rep} {_pts_c4}',
        )
except ImportError:
    pass

# 9. AH69 regression: apply_graduated_nd broadcasts (y_cut, 1) yellow_boost across full frame width (1920)
_exp_src = open(os.path.join(HERE, 'exposure.py'), encoding='utf-8').read()
check('np.broadcast_to(1.0 + yb * m_roi[:, :, 0], s_ch.shape)' in _exp_src, 'yellow_boost must broadcast to s_ch.shape')
try:
    import cv2 as _cv2
    import numpy as _np
    _img_full = _np.full((1080, 1920, 3), 210, dtype=_np.uint8)
    _img_full[100:200, 400:600] = (40, 220, 220)  # bright yellow-green patch in far court
    _p_full = {'active': True, 'gain_top': 0.85, 'gamma_top': 1.15, 'yellow_boost': 0.25}
    _out_full = exp.apply_graduated_nd(_img_full, _p_full, net_y_frac=0.52)
    check(_out_full.shape == (1080, 1920, 3) and _out_full.dtype == _np.uint8, _out_full.shape)
except ImportError:
    pass

print('ok', CHECKS, 'checks')
