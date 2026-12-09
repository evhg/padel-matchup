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

# 2. Source wiring checks: score_pipeline, wave_mode, modal_compute_usd, and score-sets.json in option2c_job.py.
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'option2c_job.py')).read()
ok('sp.run_two_wave_escalation(' in src, 'run_two_wave_escalation missing')
ok("wave_mode: str = 'two_wave'" in src and "modal_compute_usd: float = 0.25" in src, 'two_wave or compute default missing')
ok("'score-sets.json'" in src and 'score_bridge.py' in src, 'score-sets.json or score_bridge mount missing')

print(f'ok {checks} checks')
