"""Checks that run on any finished reel.

    import reel_checks as RC
    r = RC.still_picture(reel, start_frame, end_frame)     # the longest span where the picture does not move
    r = RC.slowed_sound(sources, [script, ...])            # every sound at speed 1.0, no speed change in the scripts

still_picture: every frame of the reel, scaled to 240x135 grey by ffmpeg; the mean absolute difference of each frame
from the one before it (0-255). A frame under `threshold` (0.15) is a frame that does not move: a camera picture of a
court has more noise than that even when the players stand still (0.23 or more measured on 4K film of a court), and a
card or a frozen frame has less (under 0.05). The answer: the longest run of such frames between start and end, in
frames and seconds, and pass when it is at most max_s (0.4 s). The owner, 20 December 2026: "each clip starting with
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
SPEED_WORDS = ['a' + 'tempo', 'a' + 'setrate', 'rubber' + 'band', 'time_' + 'stretch', 'pitch_' + 'shift']


def frame_diffs(video, size=(240, 135)):
    """-> (diffs, means): diffs[i] is frame i against frame i-1 (diffs[0] = 0), means[i] the mean grey of frame i."""
    w, h = size
    p = subprocess.Popen([FFMPEG, '-v', 'error', '-nostdin', '-i', video, '-map', '0:v:0', '-vf', f'scale={w}:{h}:flags=area,format=gray',
                          '-f', 'rawvideo', '-'], stdout=subprocess.PIPE)
    sz = w * h; prev = None; diffs = []; means = []
    while True:
        b = p.stdout.read(sz)
        if len(b) < sz: break
        fr = np.frombuffer(b, np.uint8).astype(np.int16); means.append(float(fr.mean()))
        diffs.append(0.0 if prev is None else float(np.abs(fr - prev).mean())); prev = fr
    p.wait()
    if p.returncode: raise RuntimeError(f'ffmpeg could not read {video}')
    return np.array(diffs), np.array(means)


def longest_still(diffs, start, end, threshold=0.15):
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


def still_picture(video, start_frame=1, end_frame=None, threshold=0.15, max_s=0.4, fps=30000 / 1001, diffs=None):
    if diffs is None: diffs, _ = frame_diffs(video)
    end = len(diffs) if end_frame is None else min(end_frame, len(diffs))
    start = max(1, start_frame)
    f0, n = longest_still(diffs, start, end, threshold)
    held = (n + 1) / fps if n else 0.0                    # the picture stands from the frame before the run to its end
    return {'from_frame': start, 'to_frame': end, 'threshold': threshold, 'min_diff': round(float(diffs[start:end].min()), 3) if end > start else None,
            'longest_still_frames': int(n), 'picture_held_s': round(held, 3), 'at_frame': int(f0), 'at_s': round(f0 / fps, 3),
            'max_s': max_s, 'pass': held <= max_s}


def slowed_sound(sources, scripts=()):
    speeds = [s.get('speed') for s in sources]
    bad = [s for s in sources if s.get('speed') != 1.0]
    found = []
    for path in scripts:
        with open(path) as f: text = f.read()
        for w in SPEED_WORDS:
            for m in re.finditer(re.escape(w), text):
                found.append({'script': path, 'word': w, 'line': text.count('\n', 0, m.start()) + 1})
    return {'n_sources': len(sources), 'speeds': sorted({str(s) for s in speeds}), 'not_1': bad, 'speed_words_in_scripts': found,
            'pass': bool(sources) and not bad and not found}


if __name__ == '__main__':
    if sys.argv[1] == 'still':
        a = [int(x) for x in sys.argv[3:5]]; print(json.dumps(still_picture(sys.argv[2], *a), indent=1))
    elif sys.argv[1] == 'sound':
        print(json.dumps(slowed_sound(json.load(open(sys.argv[2]))['sound_sources'], sys.argv[3:]), indent=1))
