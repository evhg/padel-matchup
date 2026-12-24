"""The parts of a reel, one after the other, in one file (reel_points.py).

The sound of a drawn part is about 0.03 s longer than its picture. A plain copy of both streams put each next sound that
much later against its picture, and it added up: 0.26 s late at the eighth clip of a real reel (25 December 2026). Here
the picture is copied as before, and the sound of each part gets the length of its place in the reel, so it starts with
its own picture. The place of a part stays the length of its file: scorebox.py, cheers.py and music.py count with it.
A sound that starts later than its picture keeps that distance, and a part with no sound gets silence as long as its place.
"""
import subprocess


def length(f): return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip())


def has_sound(f): return bool(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', f], capture_output=True, text=True, check=True).stdout.strip())


def sound_graph(lens, silent=()):
    """The filter graph: the sound of input 1, 2, 3 ... padded or cut to its length, then joined as [a]. `silent`: the numbers (from 0) of the
    parts with no sound. first_pts=0: a sound that starts late gets silence before it. Pure."""
    src = lambda i: 'anullsrc=r=48000:cl=stereo' if i in silent else f'[{i + 1}:a]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,apad'
    one = [f'{src(i)},atrim=0:{s:.6f},asetpts=PTS-STARTPTS[a{i}]' for i, s in enumerate(lens)]
    return ';'.join(one + [''.join(f'[a{i}]' for i in range(len(lens))) + f'concat=n={len(lens)}:v=0:a=1[a]'])


def join(parts, listing, out):
    """`listing`: the list file for ffmpeg (one line for each part). The picture is not encoded again."""
    if not parts: raise ValueError('no part to join: the plan of the reel is empty')
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'concat', '-safe', '0', '-i', listing, *[x for p in parts for x in ('-i', p)],
                    '-filter_complex', sound_graph([length(p) for p in parts], [i for i, p in enumerate(parts) if not has_sound(p)]), '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                    '-movflags', '+faststart', out], check=True)
