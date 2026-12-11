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
check('scale=1920:1080:flags=lanczos' in ew and 'bt709' in ew, ew)
check('scale=1080:1920:flags=lanczos' in et and 'bt709' in et, et)

# 4. build_layout_env wires local paths with ZERO /vol or /root/hl assumptions and toggles TALL cleanly.
env_w = lf.build_layout_env('/tmp/my-match', tall=False, scale=2, endcard='/tmp/end.png', clock_start='2026-12-03T09:32:56+07:00')
check(env_w['HL_HOME'] == '/tmp/my-match' and env_w['HIRES'] == '/tmp/my-match', env_w)
check(env_w['VERSUS'] == '/tmp/my-match/match/versus-m1' and 'TALL' not in env_w, env_w)
check(env_w['MARK'] == '1' and env_w['MISSING'] == 'skip' and env_w['CLOCK_START'] == '2026-12-03T09:32:56+07:00', env_w)

env_t = lf.build_layout_env('/tmp/my-match', tall=True, scale=2)
check(env_t['TALL'] == '1' and env_t['TALL_FOLLOW'] == '1', env_t)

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

print('ok', CHECKS, 'checks')
