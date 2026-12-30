"""Unit tests for scripts/highlights/local_finish.py (pure stdlib, zero Modal imports).

usage: python3 scripts/highlights/test_local_finish.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import local_finish as lf

CHECKS = 0


def check(cond, what):
    global CHECKS
    assert cond, what
    CHECKS += 1


# 1. local_finish.py must never import modal (owner policy: local Mac only until all goals are met).
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'local_finish.py'), encoding='utf-8').read()
check('import modal' not in src and 'from modal' not in src, 'local_finish.py must not import modal')

# 2. parse_layouts handles defaults, ordering, deduplication, and invalid input.
check(lf.parse_layouts('wide,tall') == ['wide', 'tall'], 'default layouts')
check(lf.parse_layouts('tall, wide, tall') == ['tall', 'wide'], 'dedup and order')
try:
    lf.parse_layouts('square')
    raise AssertionError('expected ValueError')
except ValueError:
    CHECKS += 1

# 3. encode_args matches production 1080p BT.709 profile for wide and tall.
ew = lf.encode_args(False)
et = lf.encode_args(True)
ew_s = ' '.join(ew)
et_s = ' '.join(et)
check('scale=1920:1080:flags=lanczos' in ew_s and 'setparams=colorspace=bt709' in ew_s and 'bt709' in ew, ew)
check('scale=1080:1920:flags=lanczos' in et_s and 'setparams=colorspace=bt709' in et_s and 'bt709' in et, et)

# 4. build_layout_env wires local paths with ZERO /vol or /root/hl assumptions and toggles TALL cleanly.
env_w = lf.build_layout_env('/tmp/my-match', tall=False, scale=2, endcard='/tmp/end.png', clock_start='2026-12-03T09:32:56+07:00')
check(env_w['HL_HOME'] == '/tmp/my-match' and env_w['HIRES'] == '/tmp/my-match', env_w)
check(env_w['VERSUS'] == '/tmp/my-match/match/versus-m1' and 'TALL' not in env_w, env_w)
check(env_w['MARK'] == '1' and env_w['MISSING'] == 'skip' and env_w['CLOCK_START'] == '2026-12-03T09:32:56+07:00', env_w)

env_t = lf.build_layout_env('/tmp/my-match', tall=True, scale=2)
check(env_t['TALL'] == '1' and env_t['TALL_FOLLOW'] == '1', env_t)
check(env_t['TALL_PLAN'] == 'ball', 'the drawer plans with the window that the check before the drawing judged')
check([lf.build_layout_env('/tmp/my-match', tall=True, tall_view=v, tall_fill=f)['TALL_PLAN'] for v, f in ((608, None), (920, 'blur'), (None, 'plain'))] == ['ball'] * 3, 'with each width and each fill')
os.environ['TALL_PLAN'] = 'ball'
check(lf.build_layout_env('/tmp/my-match', tall=False)['LOOK'] == '0' == lf.build_layout_env('/tmp/my-match', tall=True)['LOOK'], 'a match/look.json of the job is not used at all: its titles and cuts belong to the sound of look_mix.py')
check('TALL_PLAN' not in lf.build_layout_env('/tmp/my-match', tall=False), 'the wide film has no tall plan')
del os.environ['TALL_PLAN']

# 5. run_local_finish refuses placeholder names before invoking any subprocess.
with tempfile.TemporaryDirectory() as td:
    os.makedirs(os.path.join(td, 'match'))
    lf.write_json_atomic(os.path.join(td, 'match', 'request.json'), {
        'require_real_names': True,
        'matches': [{'score': '6-7', 'title_a': 'Pair A', 'title_b': 'Ana & Bo', 'players': [{'name': 'White'}]}],
    })
    try:
        lf.run_local_finish(td)
        raise AssertionError('expected RuntimeError on placeholder names')
    except RuntimeError as exc:
        check('placeholder names' in str(exc), str(exc))

# 6. ensure_ffmpeg_drawtext accepts working ffmpeg, falls back to ffmpeg-full bin, or fails fast when missing.
env_ok, bin_ok = lf.ensure_ffmpeg_drawtext(
    env={'PATH': '/usr/bin'},
    which_fn=lambda name, path=None: '/usr/bin/ffmpeg',
    has_drawtext_fn=lambda p: p == '/usr/bin/ffmpeg',
    extra_bins=(),
)
check(bin_ok == '/usr/bin/ffmpeg' and env_ok['PATH'] == '/usr/bin', (env_ok, bin_ok))

with tempfile.TemporaryDirectory() as td:
    fake_bin = os.path.join(td, 'ffmpeg')
    open(fake_bin, 'w').write('#!/bin/sh\n')
    os.chmod(fake_bin, 0o755)
    env_fb, bin_fb = lf.ensure_ffmpeg_drawtext(
        env={'PATH': '/usr/bin'},
        which_fn=lambda name, path=None: '/usr/bin/ffmpeg',
        has_drawtext_fn=lambda p: p == fake_bin,
        extra_bins=(td,),
    )
    check(bin_fb == fake_bin and env_fb['PATH'].startswith(td + os.pathsep), (env_fb, bin_fb))

try:
    lf.ensure_ffmpeg_drawtext(
        env={'PATH': '/usr/bin'},
        which_fn=lambda name, path=None: '/usr/bin/ffmpeg',
        has_drawtext_fn=lambda p: False,
        extra_bins=(),
    )
    raise AssertionError('expected RuntimeError when drawtext is missing')
except RuntimeError as exc:
    check('drawtext' in str(exc) and 'ffmpeg-full' in str(exc), str(exc))

# 7. cleanup_stale_tempdirs deletes only old ks-local-finish-* dirs, and _SignalSafeTempDir cleans up on exit.
with tempfile.TemporaryDirectory() as td:
    old_dir = os.path.join(td, 'ks-local-finish-old')
    new_dir = os.path.join(td, 'ks-local-finish-new')
    other_dir = os.path.join(td, 'other-old')
    for d in (old_dir, new_dir, other_dir):
        os.makedirs(d)
    os.utime(old_dir, (1000.0, 1000.0))
    os.utime(other_dir, (1000.0, 1000.0))
    os.utime(new_dir, (9900.0, 9900.0))
    removed = lf.cleanup_stale_tempdirs(base_dir=td, max_age_s=3600, now=10000.0)
    check(removed == [old_dir] and not os.path.exists(old_dir), removed)
    check(os.path.isdir(new_dir) and os.path.isdir(other_dir), 'fresh and unrelated dirs preserved')

with lf._SignalSafeTempDir() as sp:
    check(os.path.isdir(sp), 'signal-safe tempdir exists inside block')
check(not os.path.exists(sp), 'signal-safe tempdir cleaned up on exit')

import inspect
check(inspect.signature(lf.run_local_finish).parameters['make_share'].default is False, 'make_share defaults to False locally')

# 8. AH47 infer_music_params auto-detects bounce (4.385s/100 BPM) vs Rebellious Way (65.04s/125 BPM) and respects overrides.
mp_b = lf.infer_music_params('/Users/erik/kicksmash-local/kicksmash-music-bounce.mp3')
check(mp_b == {'bpm': '100', 'drop': '4.385', 'bars': '10', 'section': '0'}, mp_b)
mp_r = lf.infer_music_params('/Users/erik/kicksmash-local/rebellious-way.mp3')
check(mp_r == {'bpm': '125.0', 'drop': '65.04', 'bars': '8', 'section': '8'}, mp_r)
mp_ov = lf.infer_music_params('kicksmash-music-bounce.mp3', drop='12.5')
check(mp_ov['drop'] == '12.5' and mp_ov['bpm'] == '100', mp_ov)
env_ab = lf.build_layout_env('/tmp/my-match', tall=True, tall_view=608, tall_fill='blur')
check(env_ab['TALL_VIEW'] == '608' and env_ab['TALL_FILL'] == 'blur', env_ab)

# 9. AH55 .follow.json safety: scorebox/cheers/music ignore *.follow.json and render.py writes them under follow/.
_here = os.path.dirname(os.path.abspath(__file__))
for _fn in ('scorebox.py', 'cheers.py', 'music.py'):
    _src = open(os.path.join(_here, _fn)).read()
    check("not s.endswith('.follow.json')" in _src, f'{_fn} must skip *.follow.json in segment glob')
_rnd_src = open(os.path.join(_here, 'render.py')).read()
check("'follow'" in _rnd_src and ".follow.json" in _rnd_src, 'render.py must write .follow.json into follow/ subdir')

# 10. AH126 fixes: discover_music_file auto-finds rebellious/bounce soundtracks, render.py skips body-filter on ball3d & matches dw.max() serve wrist speed.
with tempfile.TemporaryDirectory() as td_m:
    w_m = os.path.join(td_m, 'unseen', 'v9')
    os.makedirs(w_m)
    os.makedirs(os.path.join(td_m, 'assets', 'music'))
    b_mp3 = os.path.join(td_m, 'assets', 'music', 'kicksmash-music-bounce.mp3')
    open(b_mp3, 'wb').write(b'ID3')
    check(lf.discover_music_file(w_m) == os.path.abspath(b_mp3), 'discover_music_file must prefer local assets/music over ~/kicksmash-local')
    r_mp3 = os.path.join(td_m, 'rebellious-way.mp3')
    open(r_mp3, 'wb').write(b'ID3')
    check(lf.discover_music_file(w_m, search_home=False) == os.path.abspath(r_mp3), 'discover_music_file must prefer rebellious-way.mp3')
check("== 'ball3d'" in _rnd_src and "dw.max() / max(hgt_p, 1.0)" in _rnd_src, 'render.py must skip body-filter on ball3d and match reel_qa dw.max() serve wrist speed')
_tn_src = open(os.path.join(_here, 'ball_tracknet.py')).read()
check("startswith('wasb_')" in _tn_src, 'ball_tracknet.py must preserve cached wasb_* files instead of overwriting with TrackNetV1')

# 11. A score file that an earlier run made from a count of the games ("score_count") is never read or drawn again: it goes before the first step, and
#     comes back only when this run has a good count. The score file of the older engine stays.
import contextlib
import io
import json

_state = {'sets': [0, 0], 'games': [2, 1], 'names': ['Near', 'Far']}
_who = {'state': 'sure', 'tracks': [{'track': k, 'player': f'p{k}'} for k in range(4)], 'near_pairs': [[2, 3], [0, 1]]}
_count = {'verdict': 'counted from the film', 'pairs': ['', ''], 'points': [
    {'serve_t': 101.0, 'sure': True, 'p': 0.999, 'won': None, 'before': _state, 'after': _state}, {'serve_t': 131.0, 'sure': False}]}
_stale = dict(_count, points=[dict(_count['points'][0], before={'sets': [0, 0], 'games': [0, 0]})])
_older = {'verdict': 'agrees with the final score', 'pairs': ['A', 'B'], 'points': []}
_boxed = lf.score_bridge.with_names(_count, ['Cy & Di', 'Ana & Bo'])      # the pair at the near end of the first clip is the first row


def finish(files, font=False, **req):
    """run_local_finish with stand-ins for its programs -> (the score file when the first step starts, the one that the corner is drawn from, both None when
    there is none; the report of the score; what it printed)."""
    seen = {}
    with tempfile.TemporaryDirectory() as td:
        m = os.path.join(td, 'match')
        os.makedirs(m)
        put = lambda name, doc: lf.write_json_atomic(os.path.join(td, name), doc)
        sets = lambda: lf.load_json(os.path.join(m, 'score-sets.json'))
        put('match/request.json', {'require_real_names': False, 'matches': [{'code': 'M1', 'score': '', 'players': [{'id': f'p{k}', 'name': n, 'team': k // 2} for k, n in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]}], **req})
        put('match/who.json', _who)
        put('match/stretches.json', {'stretches': [[0.0, 20.0], [20.0, 40.0]], 'scale': 1})
        put('film.json', {'clips': [[100.0, 120.0], [130.0, 150.0]]})
        open(os.path.join(td, 'proxy.mp4'), 'w').close()
        for name, doc in files.items():
            put('match/' + name, doc)
        if font:      # the font of the app stands in for the house font, in the folder of the match alone
            os.makedirs(os.path.join(td, 'fonts'))
            os.symlink(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../src/lib/og/fonts/Inter-ExtraBold.ttf'), os.path.join(td, 'fonts', 'BarlowCondensed-ExtraBold.ttf'))

        def run(cmd, env=None):
            name = os.path.basename(cmd[1])
            if name == 'fast_points.py':
                seen['first'] = sets()
                put('match/points.json', {'points': [{'id': f'c{i}', 'serve_t': 20.0 * i + 1, 'last_t': 20.0 * i + 11, 'dead_t': 20.0 * i + 12, 'start_t': 20.0 * i, 'end': 20.0 * i + 15} for i in (0, 1)]})
            elif name == 'scorebox.py':
                seen['drawn'] = None if cmd[5] == '-' else lf.load_json(cmd[5])
            if cmd[-1].endswith('.mp4'):
                open(cmd[-1], 'w').close()
            return 0.0, ''
        old = {k: getattr(lf, k) for k in ('_run', '_duration', 'ensure_ffmpeg_drawtext', 'discover_music_file', 'cleanup_stale_tempdirs')}
        path, home = os.environ['PATH'], os.environ.pop('HL_HOME', None)
        trims = {k: getattr(lf.score_bridge, k) for k in ('trim_dead_tail_from_ball_and_tracks', 'extend_active_tail_from_ball')}      # they need numpy, and there is no ball here
        for k in trims:
            setattr(lf.score_bridge, k, lambda *a, **kw: [])
        lf._run, lf._duration, lf.discover_music_file, lf.cleanup_stale_tempdirs = run, (lambda p: 1.0), (lambda *a, **k: None), (lambda *a, **k: [])
        lf.ensure_ffmpeg_drawtext = lambda *a, **k: (dict(os.environ), 'ffmpeg')
        try:
            with contextlib.redirect_stdout(io.StringIO()) as said:
                rep = lf.run_local_finish(td, layouts=('wide',), run_ball4k=False, run_qa=False)
        finally:
            os.environ['PATH'] = path
            if home is not None:
                os.environ['HL_HOME'] = home
            for k, v in old.items():
                setattr(lf, k, v)
            for k, v in trims.items():
                setattr(lf.score_bridge, k, v)
    finish.last, finish.final = rep['last_score'], rep['final_score']
    return seen['first'], seen['drawn'], rep['score'], said.getvalue()


_first, _drawn, _score, _said = finish({'score-sets.json': _count, 'score-count.json': _count})
check(_first is None and _drawn is None and _score['shown'] is False, ('the switch is off: the count of an earlier run is not read and not drawn', _first, _drawn, _score))
check(finish({'score-sets.json': _count})[:3] == finish({})[:3], 'as in a folder that never had one')
_first, _drawn, _score, _said = finish({'score-sets.json': _stale, 'score-count.json': _count}, score_count=True)
check(_first is None and _drawn == _boxed and _score['tier'] == 'count' and _score['points_shown'] == 1, ('a new count: the old file goes, and this run makes it again', _first, _drawn, _score))
check('no box on the rally c1, served at 131.0 s' in _said, ('the run names the rally with no box', _said))
finish({'score-count.json': _count}, score_count=True, film_start='2026-12-28T18:02:38+07:00')
check(finish.last['shown'] is True and finish.last['from'] == 'count' and finish.last['clock'] == '18:04', ('the report says that the card of the last sure score is there, with the time at the court', finish.last))
finish({'score-count.json': _count})
check(finish.last == {'shown': False, 'from': None, 'why': lf.score_bridge.NO_COUNT}, ('and why it is not there', finish.last))
check(finish.final == {'shown': False, 'why': 'the match has no typed result'}, finish.final)
finish({'score-count.json': _count}, score_count=True, matches=[{'code': 'M1', 'score': '4-6 7-5 6-3', 'players': [{'id': f'p{k}', 'name': n, 'team': k // 2} for k, n in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]}])
check(finish.final == {'shown': True, 'why': None, 'names': ['Ana & Bo', 'Cy & Di'], 'sets': [[4, 6], [7, 5], [6, 3]], 'decided': True, 'open': False} and finish.last['shown'] is False, ('a typed result: its card, and not that of the count', finish.final, finish.last))
_first, _drawn, _score, _said = finish({'score-sets.json': _stale, 'score-count.json': dict(_count, verdict='x')}, score_count=True)
check(_first is None and _drawn is None and _score['shown'] is False, ('a count that is refused: no box, and not the old one', _first, _drawn, _score))
_first, _drawn, _score, _said = finish({'score-sets.json': _stale, 'score-count.json': _count, 'who.json': dict(_who, near_pairs=[[0, 2], [1, 3]])}, score_count=True)
check(_drawn is None and _score['shown'] is False and _score['no_box'].startswith('no clip says') and f"no score box: {_score['no_box']}" in _said, ('nobody knows which team a row is: no box, and the reason', _drawn, _score, _said))
_titled = lambda title: finish({'score-count.json': _count}, font=True, score_count=True, matches=[{'code': 'M1', 'score': '', 'title_a': title, 'players': [{'id': f'p{k}', 'name': n, 'team': k // 2} for k, n in enumerate(('Ana', 'Bo', 'Cy', 'Di'))]}])
_first, _drawn, _score, _said = _titled('Aces \U00013000')      # a letter (of old Egypt) that no font of the list has
check(_drawn is None and _score['no_box'] == 'no font of the job can draw the whole name "Aces \U00013000"', ('the job asks the fonts in the folder of the match', _drawn, _score))
check((_titled('Aces')[1] or {}).get('pairs') == ['Cy & Di', 'Aces'], 'a name that they can draw')
check(finish({'score-sets.json': _older})[:2] == (_older, _older), 'the score file of the older engine stays, as before')

print('ok', CHECKS, 'checks')
