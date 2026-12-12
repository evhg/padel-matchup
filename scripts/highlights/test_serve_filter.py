"""Unit checks for scripts/highlights/serve_filter.py (Step 1 serve candidate pruning & 60 fps contact snap)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import serve_filter as sf

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Formation scorer: near serve works BOTH with all 4 players AND with near server cropped at bottom edge!
near_4 = [
    {'zone': 'near', 'depth': 'net', 'cx': 1200},
    {'zone': 'near', 'depth': 'back', 'cx': 2500},
    {'zone': 'far', 'depth': 'back', 'cx': 1400},
    {'zone': 'far', 'depth': 'back', 'cx': 2400},
]
f1 = sf.serve_formation_score(near_4)
ok(f1['end'] == 'near' and f1['side'] == 'R' and f1['formation_score'] >= 0.90, f'4-player near serve wrong: {f1}')

near_3_cropped = [
    {'zone': 'near', 'depth': 'net', 'cx': 1200},   # partner on left -> server inferred on right ('R')!
    {'zone': 'far', 'depth': 'back', 'cx': 1400},
    {'zone': 'far', 'depth': 'back', 'cx': 2400},
]
f2 = sf.serve_formation_score(near_3_cropped)
ok(f2['end'] == 'near' and f2['side'] == 'R' and f2['formation_score'] >= 0.70, f'3-player cropped near serve must pass: {f2}')

far_4 = [
    {'zone': 'near', 'depth': 'back', 'cx': 1200},
    {'zone': 'near', 'depth': 'back', 'cx': 2500},
    {'zone': 'far', 'depth': 'net', 'cx': 2300},
    {'zone': 'far', 'depth': 'back', 'cx': 1500},   # camera-left -> far Right box ('R')
]
f3 = sf.serve_formation_score(far_4)
ok(f3['end'] == 'far' and f3['side'] == 'R' and f3['formation_score'] >= 0.90, f'far serve wrong: {f3}')

warmup_sightings = [
    {'zone': 'near', 'depth': 'back', 'cx': 1200},
    {'zone': 'near', 'depth': 'back', 'cx': 2500},
    {'zone': 'far', 'depth': 'back', 'cx': 1400},
    {'zone': 'far', 'depth': 'back', 'cx': 2400},
]
f_warm = sf.serve_formation_score(warmup_sightings)
ok(f_warm['end'] is None and f_warm['formation_score'] <= 0.15, f'warm-up baseline hitting must score low: {f_warm}')

far_mid_partner = [
    {'zone': 'near', 'depth': 'back', 'cx': 1200},
    {'zone': 'far', 'depth': 'mid', 'cx': 1100},    # far partner short of the net line
    {'zone': 'far', 'depth': 'back', 'cx': 800},    # camera-left -> far Right box ('R')
]
f4 = sf.serve_formation_score(far_mid_partner, mid_x=957)
ok(f4['end'] == 'far' and f4['side'] == 'R' and 0.6 <= f4['formation_score'] < 0.9, f'far serve with mid partner must pass: {f4}')

near_no_far = [
    {'zone': 'near', 'depth': 'net', 'cx': 700},
    {'zone': 'near', 'depth': 'back', 'cx': 1300},  # server on camera-right -> 'R'
]
f5 = sf.serve_formation_score(near_no_far, mid_x=957)
ok(f5['end'] == 'near' and f5['side'] == 'R' and f5['formation_score'] == 0.60, f'near serve with far pair unseen must pass: {f5}')

two_far_backs = [
    {'zone': 'near', 'depth': 'back', 'cx': 1200},
    {'zone': 'far', 'depth': 'back', 'cx': 800},
    {'zone': 'far', 'depth': 'back', 'cx': 1100},
]
ok(sf.serve_formation_score(two_far_backs, mid_x=957)['end'] is None, 'two far players back and nobody at a net is no serve')

# 2. 60 fps contact snapper: audio+pose agreement snaps coarse +/-1 s mark to exact contact frame!
sn1 = sf.snap_serve_to_contact(100.40, hit_times=[(99.92, 14.0), (100.80, 7.0)], wrist_peaks=[(99.94, 8.5)], fps=60.0)
ok(sn1['source'] == 'audio+pose' and abs(sn1['t'] - 99.92) < 0.001 and sn1['frame'] == int(round(99.92 * 60)), f'audio+pose snap wrong: {sn1}')
sn2 = sf.snap_serve_to_contact(100.40, hit_times=[(100.15, 11.0)], wrist_peaks=None, fps=60.0)
ok(sn2['source'] == 'audio' and abs(sn2['t'] - 100.15) < 0.001, f'audio-only snap wrong: {sn2}')
sn3 = sf.snap_serve_to_contact(100.40, hit_times=[], wrist_peaks=[], fps=60.0)
ok(sn3['source'] == 'coarse' and sn3['shift_s'] == 0.0, f'coarse fallback wrong: {sn3}')

# 3. End-to-end candidate pruning: drops warm-up, changeover break, bad formations, dedups, snaps, links 1st->2nd serve!
cands = [
    # Warm-up hits (t=10, t=22, baseline-only formation)
    {'t': 10.0, 'score': 0.85, 'sightings': warmup_sightings},
    {'t': 22.0, 'score': 0.80, 'sightings': warmup_sightings},
    # Real match starts at t=120!
    {'t': 120.3, 'score': 0.90, 'sightings': near_4, 'hits': 8},
    {'t': 121.2, 'score': 0.70, 'sightings': near_4, 'hits': 8},          # duplicate within 2.5 s -> deduped
    # Point 2: first-serve fault (1 hit) at t=145, second serve at t=152 same side -> linked into 1 played serve!
    {'t': 145.0, 'score': 0.88, 'sightings': near_3_cropped, 'hits': 1},
    {'t': 152.2, 'score': 0.92, 'sightings': near_3_cropped, 'hits': 6},
    # Point 3 at t=180
    {'t': 180.0, 'score': 0.86, 'sightings': far_4, 'hits': 7},
    # Changeover break (t=180..310 = 130 s gap): stray low-formation bounce at t=240 inside break!
    {'t': 240.0, 'score': 0.75, 'sightings': warmup_sightings, 'hits': 1},
    # Next game resumes at t=310
    {'t': 310.0, 'score': 0.91, 'sightings': far_4, 'hits': 9},
]
hits = [(120.05, 13.5), (145.10, 12.0), (152.00, 14.0), (180.12, 12.5), (310.08, 13.0)]
out = sf.filter_serve_candidates(cands, hit_times=hits, fps=60.0)
st = out['stats']
ok(st['dropped_warmup'] == 2, f'expected 2 warm-up dropped: {st}')
ok(st['dropped_break'] == 1, f'expected 1 break artifact dropped: {st}')
ok(st['fault_pairs_linked'] == 1, f'expected 1 fault pair linked: {st}')
ok(st['kept'] == 4, f'expected 4 real played serves kept, got {st["kept"]}: {out["serves"]}')
# First serve snapped cleanly from 120.3 -> 120.05
ok(abs(out['serves'][0]['t'] - 120.05) < 0.001 and out['serves'][0]['snap_source'] == 'audio', f'snap failed: {out["serves"][0]}')
# Linked second serve carries first_fault_t and is_second_serve=True
ok(out['serves'][1]['is_second_serve'] is True and abs(out['serves'][1]['first_fault_t'] - 145.10) < 0.01, f'fault link wrong: {out["serves"][1]}')

print(f'ok {checks} checks')
