"""Unit checks for scripts/highlights/bench_compare.py and updated modal/bench_pointend.py."""
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_compare as bc

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


truth = {
    'points': [
        {'n': 1, 'owner_winner': 'A', 'rules_winner': 'A'},
        {'n': 2, 'owner_winner': 'B', 'rules_winner': 'B'},
        {'n': 3, 'owner_winner': 'A', 'rules_winner': 'B'},  # owner_winner takes priority
        {'n': 4, 'owner_winner': None, 'rules_winner': 'B'},
        {'n': 5, 'owner_winner': None, 'rules_winner': None},  # non-point (skipped)
    ]
}
tmap = bc.truth_map(truth)
ok(tmap == {1: 'A', 2: 'B', 3: 'A', 4: 'B'}, f'truth_map wrong: {tmap}')

# 1. Viable cheap Gemini run (3 right, 0 wrong, 1 not_sure -> 100% decided, $0.002/pt -> fits $2 cap!).
fast_run = {
    'model': 'gemini-3.8-flash',
    'results': [
        {'n': 1, 'call': 'A', 'cost': 0.002, 'secs': 4.1},
        {'n': 2, 'call': 'B', 'cost': 0.002, 'secs': 3.9},
        {'n': 3, 'call': 'unsure', 'cost': 0.002, 'secs': 4.5},
        {'n': 4, 'call': 'B', 'cost': 0.002, 'secs': 4.0},
        {'n': 5, 'call': 'unsure', 'cost': 0.002, 'secs': 3.8},
    ],
}
s_fast = bc.score_run(fast_run, tmap, match_points=160, cap_usd=2.00)
ok(s_fast['scored'] == 4 and s_fast['right'] == 3 and s_fast['wrong'] == 0 and s_fast['not_sure'] == 1, f'score counts wrong: {s_fast}')
ok(s_fast['pct_decided'] == 100.0 and s_fast['median_secs'] == 4.0, f'pct/median wrong: {s_fast}')

# 2. Overconfident weak model (2 right, 2 wrong -> 50% decided -> ELIMINATED).
weak_run = {
    'model': 'qwen3-vl-8b',
    'results': [
        {'n': 1, 'call': 'A', 'cost': 0.0038, 'secs': 17.0},
        {'n': 2, 'call': 'A', 'cost': 0.0038, 'secs': 17.2},
        {'n': 3, 'call': 'A', 'cost': 0.0038, 'secs': 16.9},
        {'n': 4, 'call': 'A', 'cost': 0.0038, 'secs': 17.4},
    ],
}
s_weak = bc.score_run(weak_run, tmap, escalate_cost=0.058)
ok(s_weak['pct_decided'] == 50.0 and s_weak['verdict'] == 'ELIMINATED', f'weak model should be eliminated: {s_weak}')

# 3. Hybrid cascade: fast model delegates unsure point #3 to strong model -> 4/4 right!
strong_run = {
    'model': 'gemini-4-hydrogen',
    'results': [
        {'n': 1, 'call': 'A', 'cost': 0.015},
        {'n': 2, 'call': 'B', 'cost': 0.015},
        {'n': 3, 'call': 'A', 'cost': 0.015},
        {'n': 4, 'call': 'B', 'cost': 0.015},
    ],
}
hyb = bc.evaluate_hybrid_pair(fast_run, strong_run, tmap, match_points=160, cap_usd=2.00)
ok(hyb['right'] == 4 and hyb['wrong'] == 0 and hyb['escalated'] == 1, f'hybrid cascade wrong: {hyb}')
ok(hyb['fits_cap'] is True and hyb['projected_160_usd'] < 1.50, f'hybrid should fit $2 cap: {hyb}')

# 4. Consensus of two cheap models filters out disagreements (100% decided on agreements!).
cons = bc.evaluate_consensus(fast_run, weak_run, tmap)
ok(cons['right'] == 1 and cons['wrong'] == 0 and cons['disagreed'] == 3 and cons['pct_decided'] == 100.0, f'consensus without fallback wrong: {cons}')
cons_fb = bc.evaluate_consensus(fast_run, weak_run, tmap, fallback_run=strong_run)
ok(cons_fb['right'] == 4 and cons_fb['wrong'] == 0 and cons_fb['pct_decided'] == 100.0, f'consensus with fallback wrong: {cons_fb}')

# 4b. 3-way unanimous consensus (all 3 cheap models agree -> keep; disagree -> escalate to Opus fallback).
third_run = {
    'model': 'qwen3.8-max',
    'results': [
        {'n': 1, 'call': 'A', 'cost': 0.0127},
        {'n': 2, 'call': 'B', 'cost': 0.0127},
        {'n': 3, 'call': 'B', 'cost': 0.0127},
        {'n': 4, 'call': 'B', 'cost': 0.0127},
    ],
}
opus_schema = {
    'model': 'claude-opus-5-5',
    'points': [
        {'n': 1, 'winner': 'A'},
        {'n': 2, 'winner': 'B'},
        {'n': 3, 'winner': 'A'},
        {'n': 4, 'winner': 'B'},
    ],
}
tri = bc.evaluate_n_way_consensus([fast_run, weak_run, third_run], tmap)
ok(tri['right'] == 1 and tri['wrong'] == 0 and tri['disagreed'] == 3 and tri['pct_decided'] == 100.0, f'3-way consensus wrong: {tri}')
tri_fb = bc.evaluate_n_way_consensus([fast_run, weak_run, third_run], tmap, fallback_run=opus_schema)
ok(tri_fb['right'] == 4 and tri_fb['wrong'] == 0 and tri_fb['pct_decided'] == 100.0, f'3-way consensus with Opus winner-key schema wrong: {tri_fb}')

# 5. Markdown table renders baseline + evaluated rows cleanly.
md = bc.format_markdown_table([s_fast, s_weak])
ok('claude-opus-5-5 (baseline)' in md and '`gemini-3.8-flash`' in md and '`qwen3-vl-8b`' in md, f'markdown table missing rows: {md}')

# 6. Updated modal/bench_pointend.py contains Mac worker 2's 3 fixes and compiles cleanly.
bp_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal', 'bench_pointend.py')
bp_src = open(bp_path).read()
ok("'/root/hl'" in bp_src and "'torchvision'" in bp_src and 'max_output_tokens=8192' in bp_src, 'bench_pointend.py missing Mac worker 2 fixes')
py_compile.compile(bp_path, doraise=True)
ok(True, 'bench_pointend.py compiles')

# 7. modal/validate_modules.py compiles cleanly and includes honest.py + stats.py.
vm_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'modal', 'validate_modules.py')
vm_src = open(vm_path).read()
ok('honest.py' in vm_src and 'stats.py' in vm_src, 'modal/validate_modules.py missing honest/stats deps')
py_compile.compile(vm_path, doraise=True)
ok(True, 'modal/validate_modules.py compiles')

# 8. Step C schema compatibility: `rows` + `summary.model`, list-shaped run, and `is_point: False` + `winner` truth fallback.
t_stepc = bc.truth_map([
    {'n': 1, 'winner': 'A'},
    {'n': 2, 'winner': 'B', 'is_point': False},
    {'n': 3, 'rules_winner': 'B'},
])
ok(t_stepc == {1: 'A', 3: 'B'}, f'Step C truth_map wrong: {t_stepc}')
rows_run = {
    'summary': {'model': 'gemini-3.8-flash'},
    'rows': [{'n': 1, 'call': 'A', 'cost': 0.008}, {'n': 3, 'call': 'B', 'cost': 0.008}],
}
s_rows = bc.score_run(rows_run, t_stepc)
ok(s_rows['model'] == 'gemini-3.8-flash' and s_rows['right'] == 2 and s_rows['pct_decided'] == 100.0, f'rows+summary.model parse wrong: {s_rows}')
list_fb = [{'n': 1, 'winner': 'A'}, {'n': 3, 'winner': 'B'}]
ok(len(bc._run_rows(list_fb)) == 2, 'list-shaped run_rows failed')

print(f'ok {checks} checks')
