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

print('ok', CHECKS, 'checks')
