"""Step 8 & Option 2C slow-motion replay planner and 4K camera-call ffmpeg builder.

Uses native 60 fps (`59.94 fps`) camera frames slowed 2x (`setpts=2.0*PTS`) down to crisp 30 fps
real frames (never synthetic frame interpolation / optical-flow smear) and preserves full unshrunk
4K crops (`Standing Order 12`: crop at native 4K before any output scaling) for disputed close calls.

Pure Python, standard library only.
"""
import math

DEFAULT_SRC_FPS = 59.94
DEFAULT_SLOW_FACTOR = 2.0
MAX_REEL_TOTAL_S = 200.0
MIN_REPLAY_GAP_S = 20.0
MAX_REPLAYS_PER_REEL = 3


def plan_slowmo_window(
    center_t,
    clip_start_t,
    clip_end_t,
    pre_s=0.85,
    post_s=0.65,
    factor=DEFAULT_SLOW_FACTOR,
    src_fps=DEFAULT_SRC_FPS,
):
    """Compute a clamped 2x real-frame slow-motion replay window around `center_t`. Pure."""
    c_start = float(clip_start_t)
    c_end = float(clip_end_t)
    if c_end <= c_start:
        raise ValueError('clip_end_t must be greater than clip_start_t')
    fac = max(1.25, min(4.0, float(factor)))
    fps = max(24.0, float(src_fps))
    center = max(c_start, min(c_end, float(center_t)))

    win_start = max(c_start, center - max(0.2, float(pre_s)))
    win_end = min(c_end, center + max(0.2, float(post_s)))
    src_dur = max(0.25, win_end - win_start)
    out_dur = round(src_dur * fac, 3)
    out_fps = round(fps / fac, 3)

    return {
        'start_t': round(win_start, 3),
        'end_t': round(win_end, 3),
        'center_t': round(center, 3),
        'src_dur_s': round(src_dur, 3),
        'out_dur_s': out_dur,
        'factor': round(fac, 2),
        'src_fps': round(fps, 3),
        'out_fps': out_fps,
        'setpts_expr': f'{fac:.2f}*PTS',
        'audio_tempo': round(1.0 / fac, 4),
    }


def clamp_4k_crop(cx, cy, crop_w=1280, crop_h=720, frame_w=3840, frame_h=2160):
    """Return an even-aligned unshrunk 4K crop box `(x, y, w, h)` centered near `(cx, cy)`. Pure."""
    fw, fh = int(frame_w), int(frame_h)
    w = min(fw, max(320, int(crop_w) & ~1))
    h = min(fh, max(240, int(crop_h) & ~1))
    x = int(round(float(cx) - w / 2.0))
    y = int(round(float(cy) - h / 2.0))
    x = max(0, min(fw - w, x)) & ~1
    y = max(0, min(fh - h, y)) & ~1
    return (x, y, w, h)


def build_slowmo_ffmpeg_cmd(
    video_path,
    out_path,
    window,
    crop_4k=None,
    format_mode='wide',
    mute_audio=True,
):
    """Build a deterministic ffmpeg CLI list for a 2x slow-motion or 4K camera-call replay clip.

    Crucially applies any `crop_4k=(x, y, w, h)` FIRST on the native 4K pixels before scaling
    to the reel canvas (`1920x1080` wide or `1080x1920` tall), keeping full 4K optical detail. Pure.
    """
    vf_parts = []
    if crop_4k is not None:
        x, y, w, h = [int(v) for v in crop_4k]
        vf_parts.append(f'crop={w}:{h}:{x}:{y}')

    if format_mode == 'tall':
        # Scale cropped 4K highlight cleanly to fill 1080w letterboxed/padded onto 1080x1920.
        vf_parts.append('scale=1080:-2:flags=lanczos')
        vf_parts.append('pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x0f172a')
    else:
        vf_parts.append('scale=1920:1080:flags=lanczos')

    vf_parts.append(f"setpts={window['setpts_expr']}")
    vf = ','.join(vf_parts)

    cmd = [
        'ffmpeg', '-nostdin', '-v', 'error', '-y',
        '-ss', f"{window['start_t']:.3f}",
        '-i', str(video_path),
        '-t', f"{window['src_dur_s']:.3f}",
        '-vf', vf,
        '-r', f"{min(30.0, window['out_fps']):.2f}",
    ]
    if mute_audio:
        cmd.append('-an')
    else:
        cmd += ['-af', f"atempo={window['audio_tempo']:.4f}", '-c:a', 'aac', '-b:a', '128k']

    cmd += [
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
        '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
        str(out_path),
    ]
    return cmd


def plan_v8_replay_inserts(
    selected_clips,
    camera_calls=None,
    max_replays=MAX_REPLAYS_PER_REEL,
    min_gap_s=MIN_REPLAY_GAP_S,
    max_total_reel_s=MAX_REEL_TOTAL_S,
    factor=DEFAULT_SLOW_FACTOR,
    src_fps=DEFAULT_SRC_FPS,
):
    """Choose up to `max_replays` slow-motion replay inserts for a v8 reel without blowing the 200 s cap.

    Priority:
      1. Confident 4K camera-call disagreements (`escalate.find_camera_calls`) matched to a selected clip.
      2. Highest-scoring signature rallies from `rally_rank.py` (`score` or `duration_s`).
    Enforces `min_gap_s` separation across match time and zero duplicate points. Pure.
    """
    clips = list(selected_clips or [])
    base_dur = sum(max(0.0, float(c.get('end_t', 0.0)) - float(c.get('start_t', 0.0))) for c in clips)
    remaining_budget_s = max(0.0, float(max_total_reel_s) - base_dur)

    # Index clips by start/end so camera calls attach cleanly to the containing or nearest clip.
    candidates = []
    used_centers = set()

    for cc in (camera_calls or []):
        dead_t = cc.get('dead_t') if cc.get('dead_t') is not None else cc.get('serve_t')
        if dead_t is None:
            continue
        dt = float(dead_t)
        host = None
        for idx, c in enumerate(clips):
            if float(c.get('start_t', 0.0)) - 2.0 <= dt <= float(c.get('end_t', 0.0)) + 2.0:
                host = (idx, c)
                break
        if host is None:
            continue
        idx, c = host
        win = plan_slowmo_window(
            center_t=dt,
            clip_start_t=c['start_t'],
            clip_end_t=c['end_t'],
            pre_s=0.95,
            post_s=0.55,
            factor=factor,
            src_fps=src_fps,
        )
        candidates.append({
            'kind': 'camera_call',
            'priority': 0,
            'rank_score': float(cc.get('confidence') or 0.9),
            'clip_index': idx,
            'center_t': win['center_t'],
            'window': win,
            'headline': cc.get('headline') or 'Camera call',
            'subtitle': cc.get('subtitle') or '',
            'first_touch': cc.get('first_touch'),
        })

    for idx, c in enumerate(clips):
        c_start = float(c.get('start_t', 0.0))
        c_end = float(c.get('end_t', 0.0))
        if c_end - c_start < 1.5:
            continue
        # Peak action is near dead_t if known, else 0.75 s before clip end (right on the finishing shot).
        center = float(c['dead_t']) if c.get('dead_t') is not None else (c_end - 0.75)
        win = plan_slowmo_window(
            center_t=center,
            clip_start_t=c_start,
            clip_end_t=c_end,
            pre_s=0.80,
            post_s=0.60,
            factor=factor,
            src_fps=src_fps,
        )
        candidates.append({
            'kind': 'signature_rally',
            'priority': 1,
            'rank_score': float(c.get('score') or (c_end - c_start)),
            'clip_index': idx,
            'center_t': win['center_t'],
            'window': win,
            'headline': '2x slow-mo replay',
            'subtitle': c.get('label') or '',
            'first_touch': None,
        })

    candidates.sort(key=lambda item: (item['priority'], -item['rank_score'], item['center_t']))

    chosen = []
    added_s = 0.0
    used_clips = set()
    for cand in candidates:
        if len(chosen) >= int(max_replays):
            break
        if cand['clip_index'] in used_clips:
            continue
        if any(abs(cand['center_t'] - prev) < float(min_gap_s) for prev in used_centers):
            continue
        dur = cand['window']['out_dur_s']
        if added_s + dur > remaining_budget_s + 1e-6:
            continue
        chosen.append(cand)
        used_clips.add(cand['clip_index'])
        used_centers.add(cand['center_t'])
        added_s += dur

    chosen.sort(key=lambda item: item['center_t'])
    return {
        'base_reel_s': round(base_dur, 2),
        'added_slowmo_s': round(added_s, 2),
        'total_reel_s': round(base_dur + added_s, 2),
        'fits_cap': (base_dur + added_s) <= float(max_total_reel_s) + 1e-6,
        'replays': chosen,
    }
