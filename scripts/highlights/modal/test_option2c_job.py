"""Unit tests for scripts/highlights/modal/option2c_job.py using lightweight modal stub."""
import json
import os
import sys
import tempfile
import types


class _DummyImage:
    def apt_install(self, *a, **k): return self
    def pip_install(self, *a, **k): return self
    def add_local_dir(self, *a, **k): return self
    def add_local_file(self, *a, **k): return self


class _DummyVol:
    def __init__(self):
        self.reloads = 0
        self.commits = 0
    def reload(self): self.reloads += 1
    def commit(self): self.commits += 1


class _DummyApp:
    def __init__(self, *a, **k): pass
    def function(self, *a, **k): return lambda fn: fn
    def local_entrypoint(self, *a, **k): return lambda fn: fn


_vol = _DummyVol()
_modal = types.ModuleType('modal')
_modal.App = _DummyApp
_modal.Volume = types.SimpleNamespace(from_name=lambda *a, **k: _vol)
_modal.Secret = types.SimpleNamespace(from_name=lambda *a, **k: object())
_modal.Image = types.SimpleNamespace(from_registry=lambda *a, **k: _DummyImage(), debian_slim=lambda *a, **k: _DummyImage())
sys.modules['modal'] = _modal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import option2c_job

checks = 0


def ok(cond, msg=''):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Dry run on missing video returns clean error without committing volume.
with tempfile.TemporaryDirectory() as td:
    ans = option2c_job.run_escalate_remote(work_dir=td, video=os.path.join(td, 'missing.mov'), dry=True)
    ok(ans.get('error') == 'no_video' and _vol.commits == 0, ans)

    insp_empty = option2c_job.run_inspect_remote(work_dir=td, score='6-4')
    ok(insp_empty.get('engine_ok') is False and insp_empty.get('reader_rows') == 0, insp_empty)

with tempfile.TemporaryDirectory() as td_tb:
    json.dump({'points': [{
        'serve_t': 123.4, 'dead_t': 130.0, 'set': 1, 'server': 'HiddenName', 'rule': 'tb',
        'before': {'serving': 0, 'games': [6, 6], 'p': [2, 1]},
        'near_pair': 'A', 'side': 'R', 'won': 0, 'read': 1, 'confidence': 0.9, 'game_margin': 1.1,
    }], 'ok': True, 'final': '7-6', 'pairs': ['A', 'B']}, open(os.path.join(td_tb, 'score-engine.json'), 'w'))
    insp_tb = option2c_job.run_inspect_remote(work_dir=td_tb, score='7-6')
    ok(insp_tb.get('engine_ok') is True and len(insp_tb.get('tiebreak_rows') or []) == 1, insp_tb)
    ok('HiddenName' not in json.dumps(insp_tb), insp_tb)

# 2. Source wiring checks: score_pipeline, wave_mode, modal_compute_usd, last_hit_t, max_sheets, and inspect mode.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'option2c_job.py')).read()
ok('sp.run_two_wave_escalation(' in src, 'run_two_wave_escalation missing')
ok("wave_mode: str = 'two_wave'" in src and "modal_compute_usd: float = 0.25" in src, 'two_wave or compute default missing')
ok("'score-sets.json'" in src and 'score_bridge.py' in src, 'score-sets.json or score_bridge mount missing')
ok("last_hit_t=job.get('last_hit_t')" in src and "max_sheets=int(job.get('max_sheets') or 12)" in src, 'read_point_remote cost controls missing')
ok('max_sheets: int = 12' in src and 'def run_inspect_remote' in src and "mode == 'inspect'" in src, 'inspect mode or max_sheets arg missing')
ok('score_pipeline.py' in src and 'serve_filter.py' in src and 'ball_clean.py' in src, 'score_pipeline, serve_filter, or ball_clean mount missing')
# The plan image carries only the files it names: each of them must import with nothing else of the folder beside it.
import re, shutil, subprocess
with tempfile.TemporaryDirectory() as td_img:
    hl = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = re.findall(r"add_local_file\(f'\{HL_LOCAL\}/(\w+)\.py'", src)
    for n in names: shutil.copy(os.path.join(hl, n + '.py'), td_img)
    run = subprocess.run([sys.executable, '-c', 'import ' + ', '.join(names)], cwd=td_img, capture_output=True, text=True)
    ok('court_file' in names and run.returncode == 0, run.stderr[-400:])
    # A court with a drift track: score_bridge takes its camera from ball_3d.py. The plan image has no numpy.
    blk = lambda a, b, n: {'t0': a, 't1': b, 't': (a + b) / 2.0, 'ypr_delta': [0.0, 0.0, 0.0], 'piece': n}
    os.makedirs(os.path.join(td_img, 'match'))
    json.dump({'accuracy': 'exact', 'camera': {'f': 853.2, 'C': [5.0, 0.0, 1.75], 'ypr': [0.0, 0.0, 0.0], 'k1': 0.0, 'size': [1920, 1080]},
               'drift': [blk(0.0, 100.0, 0)]}, open(os.path.join(td_img, 'match', 'court.json'), 'w'))
    code = "import sys; sys.modules['numpy'] = None; import score_bridge as sb; f, _ = sb._floor_at('match'); print(f(960.0, 800.0, 50.0), f(960.0, 800.0, 150.0))"
    run = subprocess.run([sys.executable, '-c', code], cwd=td_img, capture_output=True, text=True)
    ok(run.returncode == 0 and run.stdout.startswith('(5.0') and run.stdout.strip().endswith('None'), run.stdout + run.stderr[-400:])
ok('import ball_far' in src and 'scipy==1.17.1' in src and 'ball=ball_text' in src, 'ball_far 60fps tracking wiring missing')
ok("'adaptive'" in src and 'batch_size: int = 4' in src and 'max_waves: int = 8' in src, 'adaptive wave wiring missing')
ok('skip_prior=True' in src and 'retry_prior: bool = False' in src and 'retry_unsure: bool = False' in src and "'decided'" in src, 'skip_prior/retry_unsure wiring missing')
ok("only_ts: str = ''" in src and 'only_ts=only_ts or None' in src, 'only_ts wiring missing')
ok('reserve_usd: float = 0.15' in src and 'reserve: float = 0.15' in src, 'reserve CLI wiring missing')
ok("READER_SECRETS = [modal.Secret.from_name('anthropic-secret')]" in src, 'READER_SECRETS must hold only anthropic-secret')

print(f'ok {checks} checks')
