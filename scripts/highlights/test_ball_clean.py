"""Unit checks for scripts/highlights/ball_clean.py and syntax verification for ball_far.py."""
import os
import py_compile
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ball_clean as bc

checks = 0


def ok(cond, msg):
    global checks
    if not cond:
        raise AssertionError(msg)
    checks += 1


# 1. Static net-band text cluster (jittering within +/- 3 px across 20 frames) is suppressed while real moving ball stays.
cands = []
for k in range(30):
    spots = []
    # Real moving ball crossing from x=200 to x=650 at 15 px/frame
    spots.append((200.0 + k * 15.0, 420.0 - k * 2.0, 18, 120.0))
    # Printed net-band letter flickering around (810, 560) on even frames
    if k % 2 == 0:
        jitter = (k % 3) - 1
        spots.append((810.0 + jitter * 1.5, 560.0 - jitter, 14, 95.0))
    cands.append(spots)

cleaned, removed = bc.suppress_static_clusters(cands)
ok(len(removed) == 1, f'expected 1 static net-band cluster removed, got {removed}')
ok(abs(removed[0]['cx'] - 810.0) < 3.0 and abs(removed[0]['cy'] - 560.0) < 3.0, f'wrong cluster centroid: {removed[0]}')
# Every single moving ball spot must survive intact!
ok(all(len(cleaned[k]) == 1 and abs(cleaned[k][0][0] - (200.0 + k * 15.0)) < 0.1 for k in range(30)), 'moving ball must never be removed')
# Input cands must not be mutated.
ok(len(cands[0]) == 2, 'suppress_static_clusters must not mutate input')

# 2. A slow lob pausing briefly near its apex for 5 frames (< min_span_frames=12) is NOT suppressed.
lob = [[] for _ in range(25)]
for k in range(25):
    # Parabolic apex around k=12, stays within 5 px for frames 10..14 (span 4 < 12)
    x = 500.0 + (k - 12) * 3.5
    y = 200.0 + 0.6 * ((k - 12) ** 2)
    lob[k].append((x, y, 12, 100.0))
cleaned_lob, removed_lob = bc.suppress_static_clusters(lob)
ok(removed_lob == [] and all(len(s) == 1 for s in cleaned_lob), f'slow lob apex should not be removed: {removed_lob}')

# 3. Recover missing floor bounce where ball disappears for 4 frames right at far glass foot (glass_y=712).
fps = 60.0
glass_y = 712.0
# True V bounce at t = 10.0 / 60s, x = 2110, y = 732 (+20 px in front of glass -> floor_in!)
frames_in = []
for k in range(21):
    t = k / fps
    if 8 <= k <= 11:
        frames_in.append((t, None))  # 4-frame dropout over bright glass foot
    else:
        dt = (k - 10.0) / fps
        x = 2110.0 + 40.0 * dt
        y = 732.0 - 240.0 * abs(dt)  # descends at +240 px/s, bounces up at -240 px/s
        frames_in.append((t, (x, y)))

rec_in = bc.recover_glass_foot_bounces(frames_in, glass_y=glass_y)
ok(len(rec_in) == 1, f'expected 1 recovered floor bounce, got {rec_in}')
ok(rec_in[0]['call'] == 'floor_in', f'expected floor_in, got {rec_in[0]}')
ok(abs(rec_in[0]['y'] - 732.0) < 1.5 and abs(rec_in[0]['x'] - 2110.0) < 2.0, f'recovered coords off: {rec_in[0]}')
ok(abs(rec_in[0]['dist_from_glass_px'] - 20.0) < 1.5 and rec_in[0]['gap_frames'] == 4, f'dist/gap off: {rec_in[0]}')

# 4. Ball turning ABOVE glass_y (y=696 < 712 - 3 -> wall_direct!).
frames_wall = []
for k in range(21):
    t = k / fps
    if 9 <= k <= 11:
        frames_wall.append((t, None))
    else:
        dt = (k - 10.0) / fps
        x = 2050.0 + 20.0 * dt
        y = 696.0 - 200.0 * abs(dt)
        frames_wall.append((t, (x, y)))

rec_wall = bc.recover_glass_foot_bounces(frames_wall, glass_y=glass_y)
ok(len(rec_wall) == 1 and rec_wall[0]['call'] == 'wall_direct', f'expected wall_direct, got {rec_wall}')

# 5. Monotonic downward trajectory across a gap (no bounce) emits nothing.
frames_straight = [(k / fps, None if 8 <= k <= 10 else (2000.0, 680.0 + k * 4.0)) for k in range(20)]
ok(bc.recover_glass_foot_bounces(frames_straight, glass_y=glass_y) == [], 'monotonic fall is not a bounce')

# 6. Gap larger than max_gap_frames (e.g. 12 frames) is ignored safely.
frames_big_gap = []
for k in range(30):
    t = k / fps
    if 8 <= k <= 19:
        frames_big_gap.append((t, None))
    else:
        dt = (k - 14.0) / fps
        frames_big_gap.append((t, (2100.0, 730.0 - 240.0 * abs(dt))))
ok(bc.recover_glass_foot_bounces(frames_big_gap, glass_y=glass_y) == [], 'gap > max_gap_frames should not extrapolate')

# 7. far_crop_from_court maps 1080p court.json into 4K far-half ball tracking geometry safely.
geo = bc.far_crop_from_court({'FAR_TOP_Y': 368, 'NET_FOOT_Y': 452, 'POST_L': 503, 'POST_R': 1315})
ok(geo is not None and geo['far_y'] == [736, 904], f'bad far_y: {geo}')
x0, y0, w, h = geo['far_crop']
ok(0 <= x0 < 1006 and 320 <= w <= 2048 and 240 <= h <= 800 and y0 < 736 and y0 + h > 904, f'bad far_crop: {geo}')
ok(bc.far_crop_from_court({'FAR_TOP_Y': 500, 'NET_FOOT_Y': 400, 'POST_L': 500, 'POST_R': 1300}) is None, 'inverted y must fail')
ok(bc.far_crop_from_court({}) is None, 'empty court must return None')

# 8. ball_far.py compiles cleanly with zero syntax errors.
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ball_far.py'), doraise=True)
ok(True, 'ball_far.py compiles')

print(f'ok {checks} checks')
