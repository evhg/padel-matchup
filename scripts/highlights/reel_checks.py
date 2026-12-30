"""Checks that run on any finished reel.

    import reel_checks as RC
    r = RC.still_picture(reel, start_frame, end_frame)     # the longest span where the picture does not move
    r = RC.slowed_sound(sources, [script, ...])            # every sound at speed 1.0, no speed change in the scripts

still_picture: every frame of the reel, scaled to 240x135 grey by ffmpeg; the mean absolute difference of each frame
from the one before it (0-255). A frame under `threshold` (`STILL_CARD`, 0.15) is a frame that does not move: a camera picture of a
court has more noise than that even when the players stand still (0.23 or more measured on 4K film of a court), and a
card or a frozen frame has less (under 0.05). In a finished clip that is not so: the small picture and the video codec take most of
the noise away, and a quiet scene has 0.02 to 0.3. There the limit is `STILL_FILM` (`longest_still`). The answer: the longest run of such frames between start and end, in
frames and seconds (from the frame times of the file: the films are variable-rate), and pass when it is at
most max_s (0.4 s). A span with no pair of frames, or no frame times, is not measured: a fail, never a pass. The owner, 20 December 2026: "each clip starting with
a static card is boring and breaks the flow".

slowed_sound: the owner, 20 December 2026: "sounds or music played at 0.5x speed I think is always bad for a reel."
sources: one dictionary for each sound in the reel with its 'speed' (as the reel's plan lists them); pass only when
each is 1.0 and no script named holds an ffmpeg filter that changes the speed or pitch of sound (the tempo filter,
the sample-rate filter, the rubber band filter) or librosa's time stretch.

    python reel_checks.py still <reel.mp4> [start_frame end_frame]
    python reel_checks.py sound <plan.json> <script.py ...>      (plan.json with a list 'sound_sources')
"""
import json, os, re, subprocess, sys
import numpy as np

FFMPEG = os.environ.get('FFMPEG', 'ffmpeg')
# the words are put together here so this file does not hold them itself
STILL_CARD = 0.15      # an opening or a card: something on it always moves, and a picture under this stands. And a clip that is measured on the whole screen, title and all
# The film alone, between the bands of a clip of the finished tall reel. 20 made scenes of players who wait (30 and 60 pictures a second, light and dark, with and without a title on the band) go under 0.0347 for at most 0.4 s;
# 70 stretches of 1 s of one picture (made scenes and real clips, coded once and twice) stay under 0.0194 for longer than that: the noise of the codec
STILL_FILM = 0.03
SPEED_WORDS = ['a' + 'tempo', 'a' + 'setrate', 'rubber' + 'band', 'time_' + 'stretch', 'pitch_' + 'shift']


def ffprobe_bin():
    """ffprobe beside FFMPEG when it is there, else the one on the path."""
    d, b = os.path.split(FFMPEG)
    p = os.path.join(d, b.replace('ffmpeg', 'ffprobe')) if 'ffmpeg' in b else ''
    return p if p and os.path.exists(p) else 'ffprobe'


def frame_diffs(video, size=(240, 135)):
    """-> (diffs, means): diffs[i] is frame i against frame i-1 (diffs[0] = 0), means[i] the mean grey of frame i."""
    rows, means = row_changes(video, size)
    return rows.sum(1) / float(size[0] * size[1]), means


def row_changes(video, size=(240, 135)):
    """-> (rows, means): rows[i, y] is the sum of the differences of line y of the small picture, frame i against frame i-1 (whole numbers, rows[0] = 0),
    means[i] the mean grey of frame i. Every frame of the file once (passthrough: no frame is added or dropped to make a constant rate)."""
    w, h = size
    p = subprocess.Popen([FFMPEG, '-v', 'error', '-nostdin', '-i', video, '-map', '0:v:0', '-vf', f'scale={w}:{h}:flags=area,format=gray',
                          '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    sz = w * h; prev = None; rows = []; means = []
    try:
        while True:
            b = p.stdout.read(sz)
            if len(b) < sz: break
            fr = np.frombuffer(b, np.uint8).astype(np.int16); means.append(float(fr.mean()))
            rows.append(np.abs(fr - (fr if prev is None else prev)).reshape(h, w).sum(1, dtype=np.int64)); prev = fr
    finally:
        p.stdout.close(); p.wait()
    if p.returncode: raise RuntimeError(f'ffmpeg could not read {video}')
    return np.array(rows, np.int64).reshape(-1, h), np.array(means)


def part_diffs(rows, spans, width=240):
    """The mean difference of each frame from the one before it, as frame_diffs(), of a part of the picture only: the lines of the small picture that
    lie whole inside the part in both frames. rows: of row_changes(); spans: for each frame (top, bottom), as shares of the height. (0, 1) is the whole
    picture and gives the numbers of frame_diffs(). The lines keep their size, so the threshold means the same.
    A frame with no such line was not measured: 0, as one that stands. Pure."""
    h = rows.shape[1]; a = np.ceil(np.asarray([s[0] for s in spans], float) * h - 1e-6).astype(int); b = np.floor(np.asarray([s[1] for s in spans], float) * h + 1e-6).astype(int)
    out = np.zeros(len(rows))
    for i in range(len(rows)):
        top, end = max(a[i], a[max(0, i - 1)]), min(b[i], b[max(0, i - 1)])
        if end > top: out[i] = rows[i, top:end].sum() / float(width * (end - top))
    return out


def frame_times(video):
    """-> (start time of each frame in s, in the order shown; the end time of the last frame) from the packets of the
    first video stream (ffprobe; no decode). The films are variable-rate: a frame lasts until the next one starts."""
    r = subprocess.run([ffprobe_bin(), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time,duration_time',
                        '-of', 'csv=p=0', video], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(f'ffprobe could not read {video}')
    rows = []
    for ln in r.stdout.splitlines():
        f = [x for x in ln.strip().split(',') if x]
        try: rows.append((float(f[0]), float(f[1]) if len(f) > 1 else 0.0))
        except (ValueError, IndexError): continue
    rows.sort()
    t = np.array([a for a, _ in rows], np.float64)
    end = rows[-1][0] + rows[-1][1] if rows else 0.0
    if len(t) > 1 and end <= t[-1]: end = t[-1] + float(np.median(np.diff(t)))
    return t, end


def longest_still(diffs, start, end, threshold=STILL_FILM):
    """The longest run of frames in [start, end) whose difference from the frame before is under threshold
    -> (first frame of the run, length in frames). A run of k such frames is a picture that stands for k + 1 frames."""
    best = (start, 0); s = None
    for f in range(start, end):
        still = diffs[f] < threshold
        if still and s is None: s = f
        if s is not None and (not still or f == end - 1):
            n = (f - s) if not still else (f - s + 1)
            if n > best[1]: best = (s, n)
            s = None
    return best


def longest_held(diffs, times, t_end, start, end, threshold=STILL_CARD):
    """The longest time that one picture stands on the screen between frame start - 1 and frame end - 1: a picture
    starts at a frame that moves (or at start - 1) and stands until the next frame that moves. With frame times this
    also finds one frame that the file shows for a long time. -> (seconds, first frame, last frame)."""
    best = (-1.0, start - 1, start - 1); a = start - 1
    for f in range(start, end + 1):
        if f == end or diffs[f] >= threshold:
            stop = times[f] if f < len(times) else t_end
            if stop - times[a] > best[0]: best = (float(stop - times[a]), a, f - 1)
            a = f
    return best


def _fail(out, reason): out.update({'pass': False, 'reason': reason}); return out


def still_picture(video, start_frame=1, end_frame=None, threshold=STILL_CARD, max_s=0.4, fps=None, diffs=None, times=None):
    """The longest time that the picture stands still in frames [start_frame, end_frame) of the reel, in seconds from
    the frame times of the file (fps=<n> instead: a constant rate; times=(start times, end time): given). Not measured
    (no pair of frames in the span, no frame times, or frame times that do not match the frames) is a fail."""
    if diffs is None: diffs, _ = frame_diffs(video)
    diffs = np.asarray(diffs, np.float64)
    end = len(diffs) if end_frame is None else min(end_frame, len(diffs))
    start = max(1, start_frame)
    out = {'from_frame': start, 'to_frame': end, 'threshold': threshold, 'min_diff': None, 'longest_still_frames': 0,
           'picture_held_s': None, 'at_frame': None, 'at_s': None, 'max_s': max_s, 'pass': False}
    if end <= start: return _fail(out, f'not measured: no pair of frames between frame {start} and frame {end} ({len(diffs)} frames)')
    if times is not None: t, t_end = np.asarray(times[0], np.float64), float(times[1])
    elif fps: t = np.arange(len(diffs)) / float(fps); t_end = len(diffs) / float(fps)
    else:
        try: t, t_end = frame_times(video)
        except (OSError, RuntimeError) as e: return _fail(out, f'not measured: no frame times ({e})')
    if len(t) != len(diffs) or not np.all(np.isfinite(t)) or (len(t) > 1 and np.any(np.diff(t) <= 0)) or t_end <= t[-1]:
        return _fail(out, f'not measured: {len(t)} frame times for {len(diffs)} frames')
    f0, n = longest_still(diffs, start, end, threshold)
    held, a, b = longest_held(diffs, t, t_end, start, end, threshold)
    at = a + 1 if b > a else a                       # as longest_still: the first frame that does not move
    out.update({'min_diff': round(float(diffs[start:end].min()), 3), 'longest_still_frames': int(n), 'picture_held_s': round(held, 3),
                'at_frame': int(at), 'at_s': round(float(t[at] - t[0]), 3), 'picture_from_s': round(float(t[a] - t[0]), 3), 'fps': round((len(t) - 1) / float(t[-1] - t[0]), 3) if len(t) > 1 else None,
                'pass': held <= max_s})
    if not out['pass']: out['reason'] = f'the picture stands still for {held:.2f} s from {out["at_s"]:.2f} s (at most {max_s} s)'
    return out


def slowed_sound(sources, scripts=()):
    """Pass only when there is at least one source, each says speed 1.0 (a number, not True), and at least one script
    was read and holds no speed filter. Nothing to look at is not a pass."""
    speeds = [s.get('speed') for s in sources]
    bad = [s for s in sources if isinstance(s.get('speed'), bool) or not isinstance(s.get('speed'), (int, float)) or s.get('speed') != 1.0]
    found = []
    for path in scripts:
        with open(path) as f: text = f.read()
        for w in SPEED_WORDS:
            for m in re.finditer(re.escape(w), text):
                found.append({'script': path, 'word': w, 'line': text.count('\n', 0, m.start()) + 1})
    out = {'n_sources': len(sources), 'speeds': sorted({str(s) for s in speeds}), 'not_1': bad, 'speed_words_in_scripts': found,
           'n_scripts': len(scripts), 'pass': bool(sources) and bool(scripts) and not bad and not found}
    if not sources: out['reason'] = 'not measured: no sound source'
    elif not scripts: out['reason'] = 'not measured: no script read'
    elif bad or found: out['reason'] = 'a sound source not at speed 1.0' if bad else 'a speed filter in a script'
    return out


if __name__ == '__main__':
    if sys.argv[1] == 'still':
        a = [int(x) for x in sys.argv[3:5]]; print(json.dumps(still_picture(sys.argv[2], *a), indent=1))
    elif sys.argv[1] == 'sound':
        print(json.dumps(slowed_sound(json.load(open(sys.argv[2]))['sound_sources'], sys.argv[3:]), indent=1))
