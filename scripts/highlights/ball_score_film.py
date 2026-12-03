"""Score the far-end ball detector (ball_far.py: strict spots, following, gap filling; no trained check) on a film's
marked frames (a test/ball/far-labels-<film>.json file), on any computer with ffmpeg, numpy and scipy.

usage:  python3 ball_score_film.py <original 4K film> <labels.json> <film: zetn | match2 | match4>

Each marked window is cut from the original film with production's tone map (fastreel.clean_part's filter, as
clean4k.mp4), one window at a time. It holds one window of crops (about 3.4 MB a frame at 1792x640, so about 2 GB for a 10 s window;
3 December 2026: the first version of this script said 0.6 GB and took 9.07 GB, which spots() and read() no longer do;
the Mac's limit is 24 GB in all). The clocks
use each frame's real time in the film (frame_times); offsets -1, 0 and +1 are still printed, and 0 must be the best.
Prints recall and precision of the moving balls marked inside the film's far crop, and counts those above the crop.
No AI, no network."""
import json, os, subprocess, sys, tempfile
import ball_far as B

TONE = ("zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
        "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,eq=contrast=1.13:brightness=-0.02:saturation=1.22")


def window(film_path, a, b, out):
    """The window [a, b] of the original film, tone-mapped as production's clean4k.mp4."""
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '2', '-ss', f'{a:.3f}', '-t', f'{b - a:.3f}', '-i', film_path,
                    '-map', '0:v:0', '-vf', TONE, '-c:v', 'libx264', '-preset', 'fast', '-crf', '16', out], check=True)


def frame_times(film_path, a, b):
    """The real times of the frames that the cut [a, b] holds, from the film's start: the original's frame times from
    the first at or after a, with one or two more after b (a frame exactly at b may be in the cut or not). The cut
    starts at the first frame at or after a, up to one frame later than a. The Mac's step 17 (4 December 2026): the
    best clock offset was -1 for two windows and 0 for three, so one offset for the whole film was wrong for some
    windows. Reads packets only (no decoding), from a few seconds before a."""
    st = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=start_time', '-of', 'csv=p=0',
                         film_path], capture_output=True, text=True).stdout.strip()
    st = (st.splitlines() or [''])[0].split(',')[0]                # a MOV can print '0.000000,' (side data after a comma)
    start = float(st) if st not in ('', 'N/A') else 0.0
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-read_intervals', f'{max(0.0, a - 5):.3f}%{b + 2:.3f}',
                          '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', film_path], capture_output=True, text=True).stdout
    vals = (line.split(',')[0].strip() for line in out.splitlines())
    ts = sorted({float(x) - start for x in vals if x not in ('', 'N/A')})
    return [t for t in ts if t >= a]                    # the cut's frame k has time [k]; the end can hold one frame more


def score(rows, res, crop, off, tol=15.0):
    """Recall and precision over the marked rows, at a frame offset, and why each detection that is no hit was counted
    against precision ('wrong': where no ball, or another ball, was marked; 'still': on a ball marked as not moving;
    'above' / 'outside': the marked ball is above or beside the crop; 'none': no ball marked in the frame). Only
    'wrong' and 'none' are detector faults. Pure."""
    x0, y0, w, h = crop
    hit = miss = det = above = 0
    why = {'wrong': 0, 'still': 0, 'above': 0, 'outside': 0, 'none': 0}
    for r in rows:
        fr = res.get(r['point'])
        if not fr: continue
        k = min(range(len(fr)), key=lambda i: abs(fr[i][0] - r['film_t'])) + off
        if not 0 <= k < len(fr): continue
        d = fr[k][1]; lab = r['ball']; det += d is not None
        near = isinstance(lab, dict) and d is not None and ((d[0] - lab['x']) ** 2 + (d[1] - lab['y']) ** 2) ** 0.5 <= tol
        if isinstance(lab, dict) and r.get('moving', True):
            if lab['y'] < y0:
                above += 1
                if d is not None: why['above'] += 1
                continue
            if not (x0 <= lab['x'] < x0 + w and lab['y'] < y0 + h):
                if d is not None: why['outside'] += 1
                continue
            if near: hit += 1
            else:
                miss += 1
                if d is not None: why['wrong'] += 1
        elif d is not None:
            why['still' if near else 'none' if not isinstance(lab, dict) else 'wrong'] += 1
    return {'recall': round(hit / max(1, hit + miss), 3), 'precision': round(hit / max(1, det), 3), 'found': hit,
            'in_crop': hit + miss, 'above_crop': above, 'not_hits': why,
            'precision_faults_only': round(hit / max(1, hit + why['wrong'] + why['none']), 3)}


def main(film_path, labels_path, film):
    L = json.load(open(labels_path)); crop = B.FAR_CROP[film]; res = {}
    with tempfile.TemporaryDirectory() as tmp:
        for p in L['points']:
            a, b = p['window'][0] - 0.2, p['window'][1] + 0.2
            v = os.path.join(tmp, 'w.mp4'); window(film_path, a, b, v)
            fr, _ = B.read(v, 0.0, b - a, crop)
            times = frame_times(film_path, a, b)[:len(fr)]
            if len(times) < len(fr): print('point', p['point'], 'has', len(fr), 'frames but', len(times), 'frame times', flush=True)
            tr = B.fill(B.extend(B.link(B.spots(fr)), B.spots(fr, **B.LOOSE)))
            pos = B.ball_per_frame(len(fr), tr)
            res[p['point']] = [(t, (q[0] + crop[0], q[1] + crop[1]) if q else None) for t, q in zip(times, pos)]
            print('point', p['point'], len(fr), 'frames, first at', round(times[0], 4) if times else None, flush=True)
            del fr
    for off in (-1, 0, 1):
        print(film, 'offset', off, score(L['rows'], res, crop, off))


if __name__ == '__main__':
    main(*sys.argv[1:4])
