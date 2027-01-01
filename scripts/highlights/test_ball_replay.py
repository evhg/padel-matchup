"""Tests for ball-following slow replays (used only when last_shot proves no hitter).
Covers:
  1. closeup.ball_window smoothness, bounds, auto-widening for player-at-ball, and resolution/fps invariance.
  2. fast_points.replay_of / ball_replay_of priority and refusal semantics.
  3. reel_points.py segment planning for ball replays (plate without name, < 1.2 s refusal) and proved-hitter invariance.
  4. render.py end-to-end rendering for ball replays (a film of 30: each picture twice; one of 60: real ones;  wide + tall, REPLAY plate without
     name/lower-third even if injected, smooth ball-following crop) AND proved-hitter ffmpeg-command invariance vs 3e7b14c0.
It needs numpy, scipy, opencv, pillow and ffmpeg. A Python without them leaves everything out and says so in its line, and so does a clone without commit 3e7b14c0 for the comparison with it.
usage: python3 test_ball_replay.py"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
try:
    import cv2, numpy as np, PIL, scipy.signal          # noqa: F401
except ImportError as e:
    print(f'ok 0 checks, WITHOUT {e.name}: the replays on the ball were not checked')
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
if not os.environ.get('HL_HOME'):          # the fonts: beside the scripts or on this Mac, as test_finalpart.py looks for them
    for p in (os.path.dirname(HERE), os.path.expanduser('~/kicksmash')):
        if os.path.exists(os.path.join(p, 'fonts')):
            os.environ['HL_HOME'] = p
            break
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import test_fonts          # noqa: F401  no house font anywhere: the font of the app stands in
import closeup
import fast_points
import film_clips
import gfx

CHECKS = 0
LEFT = ''


def check(ok, what):
    global CHECKS
    CHECKS += 1
    assert ok, what


FPS = 30000 / 1001
FF = shutil.which('ffmpeg') or '/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg'
FP = shutil.which('ffprobe') or '/opt/homebrew/opt/ffmpeg-full/bin/ffprobe'


def mk_flight(t0, t1, a, b, fps=30.0):
    f0, f1 = round(t0 * fps), round(t1 * fps)
    at = lambda f: (f - f0) / max(1, f1 - f0)
    return {'pts': [[f, a[0] + at(f) * (b[0] - a[0]), a[1] + at(f) * (b[1] - a[1])] for f in range(f0, f1 + 1)]}


def mk_track(boxes_by_id, fps=30.0, n=200, kp_by_id=None, far=()):
    players = {}
    for k, box in boxes_by_id.items():
        row = {
            'f': list(range(0, n, 2)),
            'box': [list(box)] * (n // 2),
            'head': [[0.5 * (box[0] + box[2]), box[1]]] * (n // 2),
        }
        if kp_by_id and k in kp_by_id:
            row['kp'] = kp_by_id[k]
        players[str(k)] = row
    return {'fps': fps, 't0': 0.0, 'players': players, 'far': list(far), 'ends_sure': True}


# ---------------------------------------------------------------- 1. closeup.ball_window
fl = [mk_flight(1.0, 2.2, (350, 300), (1550, 520)), mk_flight(2.25, 3.3, (1550, 520), (1100, 180))]
tr = mk_track({0: [1420, 340, 1660, 860], 1: [250, 220, 460, 740]})
for mode, vw in (('wide', None), ('tall', 920)):
    res = closeup.ball_window(tr, fl, 30.0, 0.0, 1.0, 3.5, fps=30.0, view_w=vw)
    c = res['c']; sw, ch = res['sw'], res['ch']
    x0, x1 = c[:, 0] - sw / 2.0, c[:, 0] + sw / 2.0
    y0, y1 = c[:, 1] - ch / 2.0, c[:, 1] + ch / 2.0
    check(x0.min() >= -1e-4 and x1.max() <= closeup.W + 1e-4 and y0.min() >= -1e-4 and y1.max() <= closeup.H + 1e-4, f'{mode}: never leaves film')
    check(res['zoom'] <= closeup.BALL_ZOOM + 0.01, f'{mode}: no tight zoom on one player: {res["zoom"]}')
    spd_x = float(np.abs(np.diff(c[:, 0])).max()) * 30.0
    acc_x = float(np.abs(np.diff(c[:, 0], 2)).max()) * 30.0 ** 2
    spd_y = float(np.abs(np.diff(c[:, 1])).max()) * 30.0
    acc_y = float(np.abs(np.diff(c[:, 1], 2)).max()) * 30.0 ** 2
    check(spd_x <= closeup.BALL_SPEED * 1.02 and acc_x <= closeup.BALL_ACC * 1.02, f'{mode}: smooth x: spd={spd_x:.1f} acc={acc_x:.1f}')
    check(spd_y <= closeup.BALL_SPEED * (closeup.H / 1920.0) * 1.02 and acc_y <= closeup.BALL_ACC * (closeup.H / 1920.0) * 1.02, f'{mode}: smooth y: spd={spd_y:.1f} acc={acc_y:.1f}')
    k_hit = round((2.2 - 1.0) * 30.0)
    check(x0[k_hit] <= 1420 + 2 and x1[k_hit] >= 1660 - 2 and y0[k_hit] <= 340 + 2 and y1[k_hit] >= 860 - 2, f'{mode}: player at ball whole at t=2.2')
    check(c[k_hit, 0] > c[0, 0] + 150.0, f'{mode}: window follows ball right: {c[0, 0]:.0f} -> {c[k_hit, 0]:.0f}')

tall_fl = [mk_flight(1.0, 2.8, (960, 120), (960, 750))]
tall_tr = mk_track({0: [820, 120, 1100, 980]})
res_w = closeup.ball_window(tall_tr, tall_fl, 30.0, 0.0, 1.0, 2.8, fps=30.0, view_w=None)
check(res_w['ch'] >= 860 and res_w['zoom'] < closeup.BALL_ZOOM, f'wide crop widens for tall player at ball: {res_w}')

wide_tr = mk_track({0: [500, 300, 1450, 900]})
wide_fl = [mk_flight(1.0, 2.8, (520, 500), (1400, 500))]
res_t = closeup.ball_window(wide_tr, wide_fl, 30.0, 0.0, 1.0, 2.8, fps=30.0, view_w=920)
check(res_t['sw'] > 920 and res_t['cw'] == closeup.W and res_t['ch'] == closeup.H, f'tall sw widens for wide player box: {res_t["sw"]}')

fl60 = [mk_flight(1.0, 2.8, (400, 300), (2100, 900), fps=60.0)]
tr60 = mk_track({0: [1900, 450, 2200, 1150]}, fps=60.0, n=400)
res60 = closeup.ball_window(tr60, fl60, 60.0, 0.0, 1.0, 2.8, fps=60.0, view_w=None, w=2560, h=1440)
c60 = res60['c']
check(res60['cw'] <= 2560 and res60['ch'] <= 1440 and (c60[:, 0] - res60['sw'] / 2).min() >= -1e-4 and (c60[:, 0] + res60['sw'] / 2).max() <= 2560 + 1e-4, '2560x1440@60fps bounded')

res_cap = closeup.ball_window(tr, fl, 30.0, 0.0, 1.0, 3.5, fps=30.0, view_w=None, zoom=2.0)
check(res_cap['zoom'] <= closeup.BALL_ZOOM + 0.01, f'zoom capped at BALL_ZOOM: {res_cap["zoom"]}')

# Ball accelerating into the right film wall must stay smooth (no wall-clip acceleration kink > BALL_ACC)
wall_fl = [mk_flight(1.0, 2.2, (940, 150), (980, 180)), mk_flight(2.7, 3.0, (1190, 180), (1300, 20))]
res_wall = closeup.ball_window(None, wall_fl, 30.0, 0.0, 1.0, 3.35, fps=30.0, view_w=None)
acc_wall = float(np.abs(np.diff(res_wall['c'][:, 0], 2)).max()) * 30.0 ** 2
check(acc_wall <= closeup.BALL_ACC * 1.02, f'wall approach stays smooth without clipping kink: acc={acc_wall:.1f}')

# ---------------------------------------------------------------- 2. fast_points priority & ball_replay_of
def swing(at, t, fps=30.0, n=200):
    """The pose of a player whose right hand comes past `at` at t, fast."""
    out = []
    for f in range(0, n, 2):
        kp = [[at[0], at[1] + 120, 0.9]] * 17
        kp[10] = [at[0] + max(-150.0, min(150.0, 900.0 * (f / fps - t))), at[1], 0.9]
        out.append(kp)
    return out


tr_still = tr
tr = mk_track({0: [1420, 340, 1660, 860], 1: [250, 220, 460, 740]}, kp_by_id={0: swing((1550, 520), 2.23)})
check(fast_points.ball_replay_of(tr_still, (fl, 0.0, 30.0), 0.5, 3.3, 0.0, 6.0) == (None, 'no shot is seen at the end of the rally'), 'without a swing and without a click it is no shot')
bg, bwhy = fast_points.ball_replay_of(tr, (fl, 0.0, 30.0), 0.5, 3.3, 0.0, 6.0)
check(bg is not None and bwhy == '' and bg['on'] == 'ball' and 'who' not in bg and bg['t0'] == 1.0 and bg['t1'] == 3.65 and abs(bg['hit'] - 2.25) <= 0.025 and bg['hit'] - bg['t0'] >= 0.55 and bg['seen'] >= 0.60, f'ball_replay_of valid: {bg} {bwhy}')
bg_bad, bwhy_bad = fast_points.ball_replay_of(tr, ([], 0.0, 30.0), 0.5, 3.3, 0.0, 6.0)
check(bg_bad is None and bwhy_bad == 'the ball is not seen', f'ball_replay_of refuses empty: {bg_bad} {bwhy_bad}')
# No-shot dead bounce refused through fast_points.ball_replay_of too
fl_noshot = [mk_flight(1.0, 2.2, (700, 200), (850, 300)), mk_flight(2.25, 3.3, (850, 300), (950, 320))]
bg_ns, bwhy_ns = fast_points.ball_replay_of(tr, (fl_noshot, 0.0, 30.0), 0.5, 3.3, 0.0, 6.0)
check(bg_ns is None and bwhy_ns == 'no shot is seen at the end of the rally', f'ball_replay_of refuses no-shot bounce: {bg_ns} {bwhy_ns}')

# Nobody knows who is who in this clip: the ball, without a name
got_no, ball_no, why_no = fast_points.replay_or_ball(tr, {'near': [0, 1], 'names_sure': False}, (fl, 0.0, 30.0), [], 0.5, 3.3, 0.0, 6.0)
check(got_no is None and ball_no == bg and why_no == '', f'unsure names give the ball replay: {got_no} {ball_no} {why_no}')

# ---------------------------------------------------------------- 3. reel_points & render (30 fps + 60 fps + proved-hitter invariance)
def probe_mp4(path):
    r = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-count_packets',
                        '-show_entries', 'stream=width,height,nb_read_packets', '-of', 'json', path],
                       capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)['streams'][0]
    return int(s['width']), int(s['height']), int(s['nb_read_packets'])


def make_synth_video(path, dur_s, fps_rate, w=1920, h=1080):
    """Draw a textured court-like grid with a bright red ball moving horizontally from x=400 to x=1520 over [1.0, 3.2] s."""
    n = int(round(dur_s * fps_rate))
    # Static background grid with distinctive left/right color bands so horizontal pan is measurable
    bg = np.zeros((h, w, 3), np.uint8)
    for x in range(0, w, 120):
        cv2.line(bg, (x, 0), (x, h), (70, 90, 70), 2)
    for y in range(0, h, 120):
        cv2.line(bg, (0, y), (w, y), (70, 90, 70), 2)
    bg[:, :w // 2, 0] = np.clip(bg[:, :w // 2, 0].astype(int) + 45, 0, 255).astype(np.uint8)
    bg[:, w // 2:, 1] = np.clip(bg[:, w // 2:, 1].astype(int) + 45, 0, 255).astype(np.uint8)
    rate_s = '60000/1001' if fps_rate > 45 else '30000/1001'
    p = subprocess.Popen(
        [FF, '-v', 'error', '-nostdin', '-y', '-threads', '2',
         '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', rate_s, '-i', '-',
         '-f', 'lavfi', '-t', f'{dur_s:.3f}', '-i', 'anullsrc=r=48000:cl=stereo',
         '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '18', '-pix_fmt', 'yuv420p',
         '-c:a', 'aac', '-b:a', '128k', '-shortest', path],
        stdin=subprocess.PIPE,
    )
    for i in range(n):
        t = i / fps_rate
        im = bg.copy()
        u = np.clip((t - 1.0) / 2.2, 0.0, 1.0)
        bx = int(round((400 + 1120 * u) * w / 1920.0))
        by = int(round((360 + 180 * np.sin(np.pi * u)) * h / 1080.0))
        cv2.circle(im, (bx, by), max(8, int(14 * w / 1920.0)), (30, 30, 245), -1)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    assert p.wait() == 0, f'ffmpeg synth failed on {path}'


def read_frame_at(path, sec):
    r = subprocess.run([FF, '-v', 'error', '-nostdin', '-ss', f'{sec:.3f}', '-i', path, '-frames:v', '1',
                        '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True, check=True)
    return cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR)


with tempfile.TemporaryDirectory(prefix='ballrep-') as td:
    M = os.path.join(td, 'match'); os.makedirs(os.path.join(M, 'tracks')); os.makedirs(os.path.join(M, 'ball'))
    vid30 = os.path.join(td, 'proxy.mp4')
    vid60 = os.path.join(td, 'clean4k.mp4')
    make_synth_video(vid30, 4.5, FPS, 1920, 1080)
    make_synth_video(vid60, 4.5, 2 * FPS, 1920, 1080)
    json.dump({'clean4k.mp4': {'start': 0.0}}, open(os.path.join(td, 'index.json'), 'w'))
    # Track and ball npz for c0
    n_tr = 140
    kp0 = []
    for f in range(0, n_tr, 2):
        kp = [[900, 600, 0.9]] * 17
        kp[9] = [860, 560, 0.9]; kp[10] = [940, 560, 0.9]
        kp0.append(kp)
    tr_c0 = {
        'fps': FPS, 't0': 0.0, 'ends_sure': True,
        'players': {
            '0': {'f': list(range(0, n_tr, 2)), 'box': [[800, 400, 1000, 900]] * (n_tr // 2), 'head': [[900, 390]] * (n_tr // 2), 'kp': kp0},
            '1': {'f': list(range(0, n_tr, 2)), 'box': [[1350, 400, 1550, 900]] * (n_tr // 2), 'head': [[1450, 390]] * (n_tr // 2)},
        },
        'unlabelled': [{'id': -1, 'zone': 'far', 'f': list(range(0, n_tr, 2)), 'box': [[900, 180, 960, 300]] * (n_tr // 2), 'head': [[930, 175]] * (n_tr // 2)}],
    }
    trf = os.path.join(M, 'tracks', 'c0.json'); json.dump(tr_c0, open(trf, 'w'))
    pts_b = [[f, 400 + 1120 * np.clip((f / FPS - 1.0) / 2.2, 0.0, 1.0), 360 + 180 * np.sin(np.pi * np.clip((f / FPS - 1.0) / 2.2, 0.0, 1.0))]
             for f in range(int(round(1.0 * FPS)), int(round(3.2 * FPS)) + 1)]
    fl_doc = [{'pts': pts_b, 'f0': pts_b[0][0], 'f1': pts_b[-1][0], 'travel': 1120.0, 'body': 0.0, 'own': len(pts_b)}]
    np.savez(os.path.join(M, 'ball', 'c0.npz'), t0=0.0, fps=FPS, flights=json.dumps(fl_doc))
    mt_doc = {'venue': '', 'date': '', 'score': '6-4', 'names': {'0': 'Alex', '1': 'Bo', '2': 'Cam', '3': 'Dee'},
              'team': {'0': 0, '1': 0, '2': 1, '3': 1}, 'pair_a': 'Alex & Bo', 'pair_b': 'Cam & Dee'}
    mtf = os.path.join(M, 'match-1.json'); json.dump(mt_doc, open(mtf, 'w'))
    # Plan with reel_points.py: ball replay + short ball replay refused + proved-hitter replay
    pts_plan = {
        'points': [
            {'id': 'c0', 'start_t': 0.1, 'serve_t': 0.5, 'last_t': 3.0, 'dead_t': 3.3, 'end': 4.2, 'track': trf,
             'names_sure': True, 'replay': {'on': 'ball', 't0': 1.0, 't1': 3.2, 't': 2.1, 'before': 1.1, 'after': 1.1, 'seen': 0.9, 'start_room': [0.9, 1.3]}},
            {'id': 'c1', 'start_t': 0.1, 'serve_t': 0.5, 'last_t': 3.0, 'dead_t': 3.3, 'end': 4.2, 'track': trf,
             'names_sure': True, 'replay': {'on': 'ball', 't0': 1.5, 't1': 2.4, 't': 1.95, 'before': 0.45, 'after': 0.45, 'seen': 0.9}},
            {'id': 'c2', 'start_t': 0.1, 'serve_t': 0.5, 'last_t': 3.0, 'dead_t': 3.3, 'end': 4.2, 'track': trf,
             'names_sure': True, 'replay': {'who': 0, 't': 2.1, 'before': 1.0, 'after': 1.0, 'zoom': 1.5}},
        ]
    }
    ptsf = os.path.join(M, 'points.json'); json.dump(pts_plan, open(ptsf, 'w'))
    work = os.path.join(td, 'plan-work')
    env_rp = dict(os.environ, LOOK='0', COUNTER='0')
    r_rp = subprocess.run([sys.executable, os.path.join(HERE, 'reel_points.py'), vid30, ptsf, mtf, work, os.path.join(td, 'o.mp4'), 'plan'],
                          env=env_rp, capture_output=True, text=True, check=True)
    seg_files = sorted(f for f in os.listdir(work) if f.endswith('.json'))
    rep_segs = [json.load(open(os.path.join(work, f))) for f in seg_files if 'replay' in f]
    check(len(rep_segs) == 2 and 'shorter than 1.2 s' in r_rp.stdout, f'short ball replay refused, 2 replays planned: {seg_files}')
    s_ball, s_player = rep_segs[0], rep_segs[1]
    check(s_ball['on'] == 'ball' and s_ball['focus'] is None and s_ball['focus_name'] is None and s_ball['focus_team'] is None and s_ball['title'] is None and s_ball['sub'] is None and s_ball['badge_left'] is True, f'ball seg names nobody: {s_ball}')
    check(s_ball['start_room'] == [0.9, 1.3] and 'start_room' not in s_player, f'the plan of the cuts knows where the start of a ball replay may go: {s_ball}')
    # Exact proved-hitter segment JSON invariant vs commit 3e7b14c0
    ref_dir = os.path.join(td, 'ref_3e7b14c0'); os.makedirs(ref_dir)
    for fn in os.listdir(HERE):
        src_p = os.path.join(HERE, fn)
        if os.path.isfile(src_p) and fn.endswith('.py'):
            shutil.copy2(src_p, os.path.join(ref_dir, fn))
    repo_root = os.path.dirname(os.path.dirname(HERE))
    for fn_ref in ('reel_points.py', 'render.py'):
        try: git_ref = subprocess.run(['git', '-C', repo_root, 'show', f'3e7b14c0:scripts/highlights/{fn_ref}'], capture_output=True, text=True)
        except OSError: git_ref = None      # a machine without git, as the images of the job are
        if git_ref is not None and git_ref.returncode == 0 and git_ref.stdout:
            open(os.path.join(ref_dir, fn_ref), 'w').write(git_ref.stdout)
        else:          # a shallow clone, a squash merge, or no git: the present files would be compared with themselves
            LEFT = ', WITHOUT commit 3e7b14c0: a replay with a name was not compared with it'
    pts_p_only = os.path.join(M, 'points-player.json'); json.dump({'points': [pts_plan['points'][2]]}, open(pts_p_only, 'w'))
    work_now_p = os.path.join(td, 'plan-p-now'); work_ref_p = os.path.join(td, 'plan-p-ref')
    subprocess.run([sys.executable, os.path.join(HERE, 'reel_points.py'), vid30, pts_p_only, mtf, work_now_p, os.path.join(td, 'on.mp4'), 'plan'], env=env_rp, check=True, stdout=subprocess.DEVNULL)
    seg_p_now = json.load(open(os.path.join(work_now_p, '01-replay0.json')))
    check(seg_p_now == s_player, f'the replay with a name is the same beside ball replays and alone: {seg_p_now} vs {s_player}')
    if not LEFT:
        subprocess.run([sys.executable, os.path.join(ref_dir, 'reel_points.py'), vid30, pts_p_only, mtf, work_ref_p, os.path.join(td, 'or.mp4'), 'plan'], env=env_rp, check=True, stdout=subprocess.DEVNULL)
        seg_p_ref = json.load(open(os.path.join(work_ref_p, '01-replay0.json')))
        check(seg_p_now == seg_p_ref, f'proved-hitter segment JSON identical to 3e7b14c0: {seg_p_now} vs {seg_p_ref}')

    # Render ball replay: 30 fps, each picture twice (wide + tall), injecting focus_name/title defensively to prove they are NEVER drawn!
    s_ball_def = dict(s_ball, focus_name='Alex', focus_team=0, title='Alex')
    sb_path = os.path.join(td, 'seg-ball.json'); json.dump(s_ball_def, open(sb_path, 'w'))
    env_ren = dict(os.environ, SRMIX='0', REEL_THREADS='2', CACHE=os.path.join(td, 'cache30'), GRAD_ND='0')
    out_w30 = os.path.join(td, 'ball-w30.mp4')
    out_t30 = os.path.join(td, 'ball-t30.mp4')
    subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), vid30, sb_path, out_w30], env=env_ren, check=True)
    subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), vid30, sb_path, out_t30], env=dict(env_ren, TALL='1'), check=True)
    w_w, h_w, n_w = probe_mp4(out_w30); w_t, h_t, n_t = probe_mp4(out_t30)
    want_n = int(round((3.2 - 1.0) * FPS * 2))
    check((w_w, h_w) == (1920, 1080) and abs(n_w - want_n) <= 2, f'wide 30fps ball replay shape/count: {(w_w, h_w, n_w)} vs {want_n}')
    check((w_t, h_t) == (1080, 1920) and abs(n_t - want_n) <= 2, f'tall 30fps ball replay shape/count: {(w_t, h_t, n_t)} vs {want_n}')

    for tag_n, path_m in (('wide', out_w30), ('tall', out_t30)):      # a picture that stands twice stands still: the window too, and it moves with the next one
        raw = subprocess.run([FF, '-v', 'error', '-nostdin', '-threads', '2', '-i', path_m, '-vf', 'scale=480:-2,format=gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
        g = np.frombuffer(raw, np.uint8).reshape(n_w if tag_n == 'wide' else n_t, -1).astype(np.int16); d = np.abs(np.diff(g, axis=0)).mean(1)[30:100]
        check(d[::2].max() < 0.25 * np.median(d[1::2]), f'{tag_n}: the two of a pair are the same picture, and the next pair is another: {d[::2].max():.2f} {np.median(d[1::2]):.2f}')

    # A player to hang a name on: `focus` too, whose head is in the window. The pictures are the same as without any name, to the byte.
    def pictures_of(seg, name, **env):
        seg_p = os.path.join(td, f'seg-{name}.json'); json.dump(seg, open(seg_p, 'w')); out_p = os.path.join(td, f'{name}.mp4')
        subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), vid30, seg_p, out_p], env=dict(env_ren, **env), check=True, stdout=subprocess.DEVNULL)
        return subprocess.run([FF, '-v', 'error', '-nostdin', '-i', out_p, '-map', '0:v', '-f', 'framemd5', '-'], capture_output=True, text=True, check=True).stdout
    s_short = dict(s_ball, t0=1.6, t1=2.2)
    for tag_n, env_n in (('wide', {}), ('tall', {'TALL': '1'})):
        bare, hung = pictures_of(s_short, f'bare-{tag_n}', **env_n), pictures_of(dict(s_short, focus=0, focus_name='Alex', focus_team=0, title='Alex', sub='the winning shot'), f'hung-{tag_n}', **env_n)
        check(bare == hung and bare.count('\n') > 30, f'{tag_n}: a ball replay with a player to hang the name on has no tag and no card')

    # the window goes after the ball that chose the replay: the flights for a replay of the ball file. Without them (an older file) it goes after its flights
    ball_c0 = os.path.join(M, 'ball', 'c0.npz'); older_c0 = open(ball_c0, 'rb').read(); still_c0 = json.dumps([{'pts': [[f, 300 + .1 * f, 300] for f in range(30, 96)], 'travel': 400.0, 'body': 0.0}])
    for tag_n, env_n in (('wide', {}), ('tall', {'TALL': '1'})):
        by_older = pictures_of(s_short, f'older-{tag_n}', **env_n)
        np.savez(ball_c0, t0=0.0, fps=FPS, flights=still_c0, flights_for_replay=json.dumps(fl_doc)); by_new = pictures_of(s_short, f'new-{tag_n}', **env_n)
        np.savez(ball_c0, t0=0.0, fps=FPS, flights=still_c0); by_still = pictures_of(s_short, f'still-{tag_n}', **env_n); open(ball_c0, 'wb').write(older_c0)
        check(by_new == by_older and by_new.count('\n') > 30, f'{tag_n}: the window of a ball replay follows the flights for a replay'); check(by_still != by_older, f'{tag_n}: an older ball file: its window follows its flights')

    # Verify REPLAY plate is present at BADGE_L AND no name tag or lower-third was drawn!
    f_w_mid = read_frame_at(out_w30, 1.5)
    # Lime REPLAY badge at BADGE_L = (48, 128) in wide: RGB (200, 241, 53) -> BGR (53, 241, 200)
    badge_patch = f_w_mid[128:180, 48:180]
    lime_badge = ((badge_patch[:, :, 1] > 200) & (badge_patch[:, :, 2] > 160) & (badge_patch[:, :, 0] < 100)).mean()
    check(lime_badge > 0.30, f'REPLAY lime badge present at BADGE_L: {lime_badge:.2f}')
    # Lower-third region LT = (48, 900) must have NO lime accent bar (would be at x=48..61, y=900..985)
    lt_patch = f_w_mid[905:980, 48:62]
    lime_lt = ((lt_patch[:, :, 1] > 200) & (lt_patch[:, :, 2] > 160) & (lt_patch[:, :, 0] < 100)).mean()
    check(lime_lt < 0.05, f'no lower-third bar on ball replay: {lime_lt:.2f}')
    # Player head tag region above player 0 (head at y~390 -> tag would be lime pill inside middle of court)
    # Verify wide and tall crops actually track the moving red ball (bright red pixels present near start and near end)
    for tag_n, path_m in (('wide30', out_w30), ('tall30', out_t30)):
        f0_m = read_frame_at(path_m, 0.2); f1_m = read_frame_at(path_m, 3.8)
        red0 = ((f0_m[:, :, 2] > 180) & (f0_m[:, :, 0] < 80) & (f0_m[:, :, 1] < 80)).sum()
        red1 = ((f1_m[:, :, 2] > 180) & (f1_m[:, :, 0] < 80) & (f1_m[:, :, 1] < 80)).sum()
        check(red0 >= 30 and red1 >= 30, f'{tag_n}: red ball visible near start ({red0} px) and end ({red1} px)')

    # Render ball replay on 60 fps source (HIRES): must use real frames
    out_w60 = os.path.join(td, 'ball-w60.mp4')
    r60 = subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), vid30, sb_path, out_w60],
                         env=dict(env_ren, HIRES=td, CACHE=os.path.join(td, 'cache60')), capture_output=True, text=True, check=True)
    check('4K piece clean4k.mp4' in r60.stdout and '59.94 pictures a second' in r60.stdout, f'60fps ball replay uses real pictures: {r60.stdout}')
    check(probe_mp4(out_w60)[:2] == (1920, 1080), f'60fps ball replay shape: {probe_mp4(out_w60)}')

    # Requirement 1: a proved-hitter replay of a film of 60 produces the EXACT same ffmpeg commands as on 3e7b14c0, but for one filter that came later: the one read of the film turns to R, G, B with exact rounding
    log_ff = os.path.join(td, 'ff_cmds.jsonl')
    shim_dir = os.path.join(td, 'shim'); os.makedirs(shim_dir)
    shim_ff = os.path.join(shim_dir, 'ffmpeg')
    open(shim_ff, 'w').write(
        f'#!{sys.executable}\nimport json, os, sys\n'
        f'with open({log_ff!r}, "a") as fh: fh.write(json.dumps(sys.argv[1:]) + "\\n")\n'
        f'os.execv({FF!r}, [{FF!r}, *sys.argv[1:]])\n'
    )
    os.chmod(shim_ff, os.stat(shim_ff).st_mode | stat.S_IEXEC)
    sp_path = os.path.join(td, 'seg-player.json'); json.dump(s_player, open(sp_path, 'w'))
    out_p30 = os.path.join(td, 'player-w60.mp4')
    env_shim = dict(env_ren, HIRES=td, PATH=f'{shim_dir}:{os.environ.get("PATH", "")}', CACHE=os.path.join(td, 'cache-p30'))
    subprocess.run([sys.executable, os.path.join(HERE, 'render.py'), vid30, sp_path, out_p30], env=env_shim, check=True)
    cmds_now = [json.loads(l) for l in open(log_ff)]; check(any('clean4k.mp4' in a for c in cmds_now for a in c) and len(cmds_now) >= 3, f'drawn from the film of 60: {cmds_now}')
    # Compare against render.py from commit 3e7b14c0 extracted into ref_dir (exact same inputs -> exact same ffmpeg argv!)
    if not LEFT:
        log_ref = os.path.join(td, 'ff_ref.jsonl')
        open(shim_ff, 'w').write(
            f'#!{sys.executable}\nimport json, os, sys\n'
            f'with open({log_ref!r}, "a") as fh: fh.write(json.dumps(sys.argv[1:]) + "\\n")\n'
            f'os.execv({FF!r}, [{FF!r}, *sys.argv[1:]])\n'
        )
        os.chmod(shim_ff, os.stat(shim_ff).st_mode | stat.S_IEXEC)
        out_ref = os.path.join(td, 'player-ref.mp4')
        env_ref = dict(env_ren, HIRES=td, PATH=f'{shim_dir}:{os.environ.get("PATH", "")}', CACHE=os.path.join(td, 'cache-ref'))
        subprocess.run([sys.executable, os.path.join(ref_dir, 'render.py'), vid30, sp_path, out_ref], env=env_ref, check=True)
        cmds_ref = [json.loads(l) for l in open(log_ref)]
        import re
        s_now, s_ref = os.path.splitext(out_p30)[0], os.path.splitext(out_ref)[0]
        norm = lambda lst: sorted([[re.sub(r'\.\d+\.part\.mp4$', '.<PID>.part.mp4', a.replace(s_now, '<OUT>').replace(s_ref, '<OUT>').replace('cache-p30', '<CACHE>').replace('cache-ref', '<CACHE>')) for a in c] for c in lst])
        exact = f'scale=flags=bicubic{film_clips.EXACT},format=bgr24,'; reads = [a for c in cmds_now for a in c if exact in a]
        check(len(reads) == 1 and not any(exact in a for c in cmds_ref for a in c), f'the one read of the film has exact rounding: {reads}')
        cmds_now = [[a.replace(exact, '') for a in c] for c in cmds_now]
        check(norm(cmds_now) == norm(cmds_ref), f'proved-hitter ffmpeg commands byte-identical to 3e7b14c0:\nNOW={norm(cmds_now)}\nREF={norm(cmds_ref)}')

# ---------------------------------------------------------------- 4. Examiners: reel_qa.check_replay_merit & score_bridge.refine_fastreel_points
import reel_qa
import score_bridge

pt_ball_ok = {'id': 'c0', 'start_t': 0.0, 'serve_t': 2.0, 'last_t': 15.0, 'dead_t': 15.8, 'end': 18.0,
              'won': 0, 'won_confidence': 0.40,
              'replay': {'on': 'ball', 't0': 13.5, 't1': 15.9, 't': 14.7, 'before': 1.2, 'after': 1.2, 'seen': 0.85, 'hit': 14.9}}
q_ok = reel_qa.check_replay_merit(pt_ball_ok, {0: 0, 1: 0, 2: 1, 3: 1})
check(q_ok['ok'] and q_ok['on'] == 'ball' and q_ok['who'] is None, f'ball replay passes merit even with low winner_conf: {q_ok}')
pt_ball_named = dict(pt_ball_ok, replay={**pt_ball_ok['replay'], 'who': 2})
check(not reel_qa.check_replay_merit(pt_ball_named, {0: 0, 2: 1})['ok'], 'ball replay naming a player fails merit')
pt_ball_mid = dict(pt_ball_ok, replay={**pt_ball_ok['replay'], 't0': 5.0, 't1': 7.5})
check(not reel_qa.check_replay_merit(pt_ball_mid, {0: 0, 2: 1})['ok'], 'mid-rally ball replay fails merit')

# score_bridge.refine_fastreel_points: a clip that it trims has its ball replay measured again (test_score_bridge.py has the rules one by one)
NEW = {'on': 'ball', 't0': 13.5, 't1': 15.95, 't': 14.72, 'before': 1.22, 'after': 1.23, 'seen': 0.8, 'hit': 15.0, 'ends': 'dead ball', 'start_room': [13.4, 14.4]}
pts_sb = {'points': [
    {'id': 'c0', 'start_t': 1.0, 'serve_t': 2.0, 'last_t': 15.0, 'dead_t': 15.8, 'end': 16.0, 'hits': [2.0, 5.0, 8.0, 11.0, 15.0],
     'replay': {'on': 'ball', 't0': 13.8, 't1': 16.4, 't': 15.1, 'before': 1.3, 'after': 1.3, 'seen': 0.8, 'hit': 15.0}},
    {'id': 'c1', 'start_t': 20.0, 'serve_t': 21.0, 'last_t': 26.0, 'dead_t': 26.8, 'end': 27.0, 'hits': [21.0, 23.0, 25.0, 26.0],
     'replay': {'on': 'ball', 't0': 25.8, 't1': 28.0, 't': 26.9, 'before': 1.1, 'after': 1.1, 'seen': 0.8, 'hit': 26.4}},
]}
sb_res = score_bridge.refine_fastreel_points(pts_sb, ball=lambda p: (dict(NEW), '') if p['id'] == 'c0' else (None, 'no shot is seen at the end of the rally'))
check(sb_res['clamped_replays'] == 2, f'both ball replays measured again: {sb_res}')
check(pts_sb['points'][0]['replay'] == NEW and reel_qa.check_replay_merit(pts_sb['points'][0], {0: 0, 1: 0, 2: 1, 3: 1})['ok'], f'c0 has the new one: {pts_sb["points"][0]}')
check('replay' not in pts_sb['points'][1] and pts_sb['no_replay'] == {'c1': 'after the trim of the clip: no shot is seen at the end of the rally'}, f'c1 has none any more, and the reason is there: {pts_sb}')

print(f'ok {CHECKS} checks{LEFT}')
