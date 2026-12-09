"""Unit checks for scripts/highlights/slowmo.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slowmo

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Native 60 fps -> 2x slow-mo produces crisp 29.97 fps real-frame window clamped inside clip.
w = slowmo.plan_slowmo_window(center_t=105.0, clip_start_t=100.0, clip_end_t=106.0, pre_s=0.85, post_s=0.65, factor=2.0)
ok(w['start_t'] == 104.15 and w['end_t'] == 105.65, f'window bounds wrong: {w}')
ok(w['src_dur_s'] == 1.5 and w['out_dur_s'] == 3.0, f'durations wrong: {w}')
ok(w['setpts_expr'] == '2.00*PTS' and abs(w['out_fps'] - 29.97) < 0.05, f'fps/setpts wrong: {w}')

# 2. Clamping near clip end respects clip_end_t.
w_clamp = slowmo.plan_slowmo_window(center_t=105.9, clip_start_t=100.0, clip_end_t=106.0)
ok(w_clamp['end_t'] == 106.0 and w_clamp['start_t'] >= 100.0, f'clamp wrong: {w_clamp}')

# 3. 4K crop box stays even-aligned and inside 3840x2160.
box = slowmo.clamp_4k_crop(3800, 50, crop_w=1280, crop_h=720)
ok(box == (2560, 0, 1280, 720), f'4K crop clamp wrong: {box}')
ok(all(v % 2 == 0 for v in box), f'4K crop not even-aligned: {box}')

# 4. ffmpeg command crops native 4K pixels FIRST before scaling (Standing Order 12).
cmd_wide = slowmo.build_slowmo_ffmpeg_cmd('in.mp4', 'out.mp4', w, crop_4k=box, format_mode='wide')
vf_wide = cmd_wide[cmd_wide.index('-vf') + 1]
ok(vf_wide.startswith('crop=1280:720:2560:0,scale=1920:1080:flags=lanczos,setpts=2.00*PTS'), f'wide vf wrong: {vf_wide}')
ok('-an' in cmd_wide, 'muted slow-mo should pass -an')

cmd_tall = slowmo.build_slowmo_ffmpeg_cmd('in.mp4', 'out_tall.mp4', w, crop_4k=box, format_mode='tall', mute_audio=False)
vf_tall = cmd_tall[cmd_tall.index('-vf') + 1]
ok('pad=1080:1920' in vf_tall and '-af' in cmd_tall and 'atempo=0.5000' in cmd_tall, f'tall/audio cmd wrong: {cmd_tall}')

# 5. Replay planner prioritizes 4K camera calls, enforces min_gap_s, deduplicates clips, and fits 200 s cap.
clips = [
    {'start_t': 10.0, 'end_t': 24.0, 'dead_t': 22.0, 'score': 8.2, 'label': 'Winner smash'},
    {'start_t': 30.0, 'end_t': 42.0, 'dead_t': 40.5, 'score': 6.0, 'label': 'Close volley'},
    {'start_t': 48.0, 'end_t': 62.0, 'dead_t': 60.0, 'score': 9.5, 'label': 'Long rally'},
    {'start_t': 90.0, 'end_t': 108.0, 'dead_t': 106.0, 'score': 9.1, 'label': 'Match point'},
]
camera_calls = [
    {'serve_t': 31.0, 'dead_t': 40.5, 'confidence': 0.96, 'headline': 'Ball hit the glass first', 'subtitle': '4K rules point to Pair B.'},
]
plan = slowmo.plan_v8_replay_inserts(clips, camera_calls=camera_calls, max_replays=3, min_gap_s=20.0, max_total_reel_s=200.0)
ok(plan['fits_cap'] is True and len(plan['replays']) == 2, f'expected 2 spaced replays (40.5 camera call blocks 22.0 & 60.0 within 20s; 106.0 kept): {plan}')
kinds = [r['kind'] for r in plan['replays']]
ok(kinds == ['camera_call', 'signature_rally'], f'expected camera_call + signature_rally, got {kinds}')
ok(plan['replays'][0]['headline'] == 'Ball hit the glass first', 'camera call headline lost')

# 6. Budget cap enforcement: if base reel is already 199 s, adds 0 replays so total never exceeds 200 s.
tight = [{'start_t': 0.0, 'end_t': 199.0, 'dead_t': 195.0, 'score': 10.0}]
plan_tight = slowmo.plan_v8_replay_inserts(tight, max_total_reel_s=200.0)
ok(len(plan_tight['replays']) == 0 and plan_tight['fits_cap'] is True, f'tight budget should add 0 replays: {plan_tight}')

print(f'ok {checks} checks')
