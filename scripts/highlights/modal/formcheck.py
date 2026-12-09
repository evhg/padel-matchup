"""Step 9 Modal CPU worker (`kicksmash-formcheck`): 15-second Form Check & Match-Film technique breakdown.

Uses Apache 2.0 `MediaPipe Pose Landmarker Heavy` (33 landmarks) + OpenCV + FFmpeg on Modal CPU
(pennies per clip, zero GPU required, zero LLM guesses) to produce:
  1. `overlay.mp4`: slow-motion color-coded biomechanics video with white proportion-matched ghost
     skeleton, strobed wrist path, live phase strip, telemetry sidebar, and bottom chart recorder.
  2. `report.html`: self-contained 2-page shareable Technique Report.
  3. `report.json`: deterministic machine-readable biomechanics metrics, grades, and fixes.

Usage:
  modal run scripts/highlights/modal/formcheck.py --video /vol/test/formcheck/sample.mp4 --out-dir /vol/test/formcheck/out
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import modal

HERE = os.path.dirname(os.path.abspath(__file__))
HL = '/root/hl' if os.path.isdir('/root/hl') else os.path.dirname(HERE)
if HL not in sys.path:
    sys.path.insert(0, HL)

MODEL_URL = (
    'https://storage.googleapis.com/mediapipe-models/pose_landmarker/'
    'pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task'
)
MODEL_PATH = '/root/models/pose_landmarker_heavy.task'

app = modal.App('kicksmash-formcheck')
vol = modal.Volume.from_name('kicksmash-matches')

img = (
    modal.Image.debian_slim(python_version='3.11')
    .apt_install('ffmpeg', 'libgl1', 'libglib2.0-0', 'libegl1', 'libgles2')
    .pip_install('mediapipe>=0.10.14', 'opencv-python-headless==4.10.0.84', 'numpy==2.1.3')
    .run_commands(
        'mkdir -p /root/models',
        f'python3 -c "import urllib.request; urllib.request.urlretrieve({MODEL_URL!r}, {MODEL_PATH!r})"',
    )
    .add_local_file(f'{os.path.dirname(HERE)}/technique.py', '/root/hl/technique.py')
    .add_local_file(f'{os.path.dirname(HERE)}/technique_overlay.py', '/root/hl/technique_overlay.py')
)


def _draw_frame(bgr, frame_lm, plan, chart, frame_idx, total_frames):
    """Draw color-coded skeleton, white ghost overlay, wrist trail, phase strip, sidebar, and chart."""
    import cv2
    import technique as tech
    import technique_overlay as tov

    out = bgr.copy()
    h, w = out.shape[:2]

    # 1. White proportion-matched ideal ghost overlay near contact.
    if plan['show_ghost'] and plan['ghost']:
        g_joints = plan['ghost']['joints']
        for a, b in plan['ghost']['bones']:
            pa, pb = g_joints.get(a), g_joints.get(b)
            if pa and pb:
                cv2.line(out, (int(pa[0]), int(pa[1])), (int(pb[0]), int(pb[1])), tov.BGR_GHOST, 3, cv2.LINE_AA)

    # 2. Live player skeleton color-coded by teal/amber/magenta metric status.
    l_sh = tech._xy(frame_lm, tech.MP_L_SHOULDER)
    r_sh = tech._xy(frame_lm, tech.MP_R_SHOULDER)
    l_hip = tech._xy(frame_lm, tech.MP_L_HIP)
    r_hip = tech._xy(frame_lm, tech.MP_R_HIP)
    jmap = {
        'hip_mid': tech._mid(l_hip, r_hip),
        'shoulder_mid': tech._mid(l_sh, r_sh),
        'l_shoulder': l_sh,
        'r_shoulder': r_sh,
        'l_elbow': tech._xy(frame_lm, tech.MP_L_ELBOW),
        'r_elbow': tech._xy(frame_lm, tech.MP_R_ELBOW),
        'l_wrist': tech._xy(frame_lm, tech.MP_L_WRIST),
        'r_wrist': tech._xy(frame_lm, tech.MP_R_WRIST),
        'l_hip': l_hip,
        'r_hip': r_hip,
        'l_knee': tech._xy(frame_lm, tech.MP_L_KNEE),
        'r_knee': tech._xy(frame_lm, tech.MP_R_KNEE),
        'l_ankle': tech._xy(frame_lm, tech.MP_L_ANKLE),
        'r_ankle': tech._xy(frame_lm, tech.MP_R_ANKLE),
    }
    for bone, bgr_col in plan['bone_colors_bgr'].items():
        pa, pb = jmap.get(bone[0]), jmap.get(bone[1])
        if pa and pb:
            cv2.line(out, (int(pa[0]), int(pa[1])), (int(pb[0]), int(pb[1])), bgr_col, 4, cv2.LINE_AA)

    # 3. Strobed wrist path trail.
    trail = plan['wrist_trail']
    for i in range(1, len(trail)):
        x0, y0, _ = trail[i - 1]
        x1, y1, alpha = trail[i]
        r = max(2, int(round(6 * alpha)))
        cv2.line(out, (int(x0), int(y0)), (int(x1), int(y1)), tov.BGR_TEAL, max(2, int(4 * alpha)), cv2.LINE_AA)
        cv2.circle(out, (int(x1), int(y1)), r, tov.BGR_GHOST, -1, cv2.LINE_AA)

    # 4. Top live phase strip (`SPLIT-STEP | PREP | CONTACT | FOLLOW-THROUGH`).
    cv2.rectangle(out, (16, 16), (min(w - 16, 620), 58), (15, 23, 42), -1)
    x_cur = 28
    for pill in plan['phase_strip']:
        col = tov.BGR_TEAL if pill['active'] else tov.BGR_DIM
        cv2.putText(out, pill['label'], (x_cur, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.58, col, 2 if pill['active'] else 1, cv2.LINE_AA)
        x_cur += 145

    # 5. Right-hand telemetry sidebar.
    sb_w = min(320, w // 3)
    sb_x0 = w - sb_w - 16
    cv2.rectangle(out, (sb_x0, 16), (w - 16, min(h - 110, 48 + 34 * len(plan['sidebar']))), (15, 23, 42), -1)
    for idx, row in enumerate(plan['sidebar']):
        yy = 48 + idx * 32
        col = tov.STATUS_BGR.get(row['status'], tov.BGR_GHOST)
        cv2.putText(out, f"{row['label']}: {row['value']}", (sb_x0 + 12, yy), cv2.FONT_HERSHEY_SIMPLEX, 0.50, col, 1, cv2.LINE_AA)

    # 6. Bottom speed chart recorder with playhead & rep stamps.
    ch_x0, ch_y0 = 24, h - 96
    ch_w, ch_h = min(720, w - 48), 80
    cv2.rectangle(out, (ch_x0, ch_y0), (ch_x0 + ch_w, ch_y0 + ch_h), (15, 23, 42), -1)
    poly = chart['polyline']
    for i in range(1, len(poly)):
        p0 = (ch_x0 + int(poly[i - 1][0]), ch_y0 + int(poly[i - 1][1]))
        p1 = (ch_x0 + int(poly[i][0]), ch_y0 + int(poly[i][1]))
        cv2.line(out, p0, p1, tov.BGR_TEAL, 2, cv2.LINE_AA)
    for st in chart['stamps']:
        cv2.circle(out, (ch_x0 + int(st['x']), ch_y0 + int(st['y'])), 5, tov.BGR_AMBER, -1, cv2.LINE_AA)
    px_now = ch_x0 + int((frame_idx / max(1, total_frames - 1)) * ch_w)
    cv2.line(out, (px_now, ch_y0), (px_now, ch_y0 + ch_h), tov.BGR_GHOST, 2)
    return out


@app.function(image=img, cpu=4, memory=4096, timeout=600, volumes={'/vol': vol})
def analyze_formcheck_video(
    video_path: str,
    out_dir: str,
    handedness: str = 'right',
    height_cm: float = 175.0,
    player_name: str = 'Player',
    slow_factor: float = 0.5,
    start_s: float = 0.0,
    duration_s: float = 0.0,
    crop: str = '',
):
    """Run MediaPipe Pose Landmarker Heavy on CPU + deterministic technique math + overlay render."""
    import sys
    sys.path.insert(0, '/root/hl')
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_py
    from mediapipe.tasks.python import vision as mp_vision
    import technique as tech
    import technique_overlay as tov

    t0 = time.time()
    src_video = video_path
    tmp_clip = '/tmp/formcheck_slice.mp4'
    if start_s > 0.0 or duration_s > 0.0 or crop:
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y']
        if start_s > 0.0:
            cmd += ['-ss', f'{float(start_s):.3f}']
        cmd += ['-i', video_path]
        if duration_s > 0.0:
            cmd += ['-t', f'{float(duration_s):.3f}']
        if crop:
            cmd += ['-vf', f'crop={crop}']
        cmd += ['-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', tmp_clip]
        subprocess.run(cmd, check=True)
        src_video = tmp_clip

    cap = cv2.VideoCapture(src_video)
    if not cap.isOpened():
        raise RuntimeError(f'cannot open video: {src_video}')
    fps = cap.get(cv2.CAP_PROP_FPS) or 60.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    base_opts = mp_py.BaseOptions(model_asset_path=MODEL_PATH)
    opts = mp_vision.PoseLandmarkerOptions(
        base_options=base_opts,
        running_mode=mp_vision.RunningMode.VIDEO,
        num_poses=1,
    )

    bgr_frames = []
    lm_frames = []
    with mp_vision.PoseLandmarker.create_from_options(opts) as landmarker:
        idx = 0
        while True:
            ok_read, frame = cap.read()
            if not ok_read:
                break
            bgr_frames.append(frame)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            ts_ms = int(round((idx / fps) * 1000.0))
            res = landmarker.detect_for_video(mp_img, ts_ms)
            if res.pose_landmarks:
                pts = [(lm.x * width, lm.y * height, lm.z * width, lm.visibility) for lm in res.pose_landmarks[0]]
            else:
                pts = [(0.0, 0.0, 0.0, 0.0)] * 33
            lm_frames.append(pts)
            idx += 1
    cap.release()
    if src_video == tmp_clip and os.path.exists(tmp_clip):
        os.remove(tmp_clip)

    if not lm_frames:
        raise RuntimeError('video contained 0 frames')

    filled_all, _ = tech.estimate_cropped_feet(lm_frames, frame_h=height)
    ppc, _ = tech.calibrate_px_per_cm(filled_all, height_cm=height_cm)
    windows = tov.split_video_into_reps(filled_all, fps=fps, handedness=handedness, px_per_cm=ppc)
    rep_clips = [filled_all[s:e + 1] for s, _, e in windows]
    report = tech.analyze_session(
        rep_clips,
        fps=fps,
        handedness=handedness,
        height_cm=height_cm,
        px_per_cm=ppc,
        frame_h=height,
        player_name=player_name,
    )
    html_report = tech.render_report_html(report)

    os.makedirs(out_dir, exist_ok=True)
    report_html_path = os.path.join(out_dir, 'report.html')
    with open(os.path.join(out_dir, 'report.json'), 'w') as fh:
        json.dump(report, fh, indent=2)
    with open(report_html_path, 'w') as fh:
        fh.write(html_report)

    # Render slow-motion overlay video.
    chart = tov.chart_recorder_points(
        filled_all,
        fps=fps,
        handedness=handedness,
        px_per_cm=ppc,
        width_px=min(720, width - 48),
        height_px=80,
        peak_indices=[p for _, p, _ in windows],
    )
    raw_mp4 = '/tmp/formcheck_raw.mp4'
    out_fps = max(15.0, fps * float(slow_factor))
    writer = cv2.VideoWriter(raw_mp4, cv2.VideoWriter_fourcc(*'mp4v'), out_fps, (width, height))
    for i, bgr in enumerate(bgr_frames):
        # Match frame to nearest rep window.
        rep_idx = 0
        local_i = 0
        for wi, (s, _, e) in enumerate(windows):
            if s <= i <= e:
                rep_idx = wi
                local_i = i - s
                break
            if i > e:
                rep_idx = wi
                local_i = e - s
        plan = tov.frame_overlay_plan(report['reps'][rep_idx], local_i, rep_clips[rep_idx], handedness=handedness)
        drawn = _draw_frame(bgr, filled_all[i], plan, chart, i, len(bgr_frames))
        writer.write(drawn)
    writer.release()

    final_mp4 = os.path.join(out_dir, 'overlay.mp4')
    subprocess.run(
        ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', raw_mp4, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', final_mp4],
        check=True,
    )
    os.remove(raw_mp4)
    vol.commit()
    return {
        'elapsed_s': round(time.time() - t0, 2),
        'frames': len(bgr_frames),
        'width': width,
        'height': height,
        'fps': round(float(fps), 2),
        'reps': len(windows),
        'shot_types': [r.get('variant') or (r.get('shot') or {}).get('shot_type') for r in report['reps']],
        'kpi': report['kpi'],
        'report_html_bytes': os.path.getsize(report_html_path),
        'overlay_mp4_bytes': os.path.getsize(final_mp4),
        'out_dir': out_dir,
    }


@app.local_entrypoint()
def main(
    video: str,
    out_dir: str,
    handedness: str = 'right',
    height_cm: float = 175.0,
    player_name: str = 'Player',
    start_s: float = 0.0,
    duration_s: float = 0.0,
    crop: str = '',
):
    res = analyze_formcheck_video.remote(
        video_path=video,
        out_dir=out_dir,
        handedness=handedness,
        height_cm=height_cm,
        player_name=player_name,
        start_s=start_s,
        duration_s=duration_s,
        crop=crop,
    )
    print(json.dumps(res, indent=2))
