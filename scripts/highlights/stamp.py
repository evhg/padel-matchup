"""The wall clock and the mark of a reel: pure helpers for scorebox.py.

The owner, 6 December 2026: players put a reel into TikTok, Instagram or an editor and choose clips there, so each
clip carries "Kicksma.sh TV" and the time of day of the point (24 hours). The clock is the film's own: the time the
film began (the camera wrote it into the file) plus the place of the clip in the film (film.json) plus the place of
the frame in the clip. Pure: numbers in, numbers out.
"""
import datetime

MARK = ('https://kicksma.sh', 'Set up a match in 10 seconds')


def film_start(iso):
    """The wall clock at film time 0, as seconds of that day shown as a UTC stamp: '2026-12-03T09:32:56+07:00' ->
    the stamp whose gmtime reads 09:32:56 (the offset stays in: the clock shows the time at the court). None when
    the text is no time."""
    try: d = datetime.datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError: return None
    return d.replace(tzinfo=datetime.timezone.utc).timestamp()


def film_time(n, t, stretches, film):
    """The film time of clip time t in clip n: `stretches` are the clips in the clean file, `film` the same clips in
    the film (film.json). None when the clip has no place in the film."""
    if n >= len(stretches) or n >= len(film): return None
    return film[n][0] + (t - stretches[n][0])


def clock_offsets(clips, stretches, film, start):
    """For each point clip of the reel (at: its start in the reel, n: its clip, t0: its first clip time) the number to
    add to the reel's time for the wall clock. -> [(at, offset)]; a clip with no place in the film gets none."""
    out = []
    for at, n, t0 in clips:
        f = film_time(n, t0, stretches, film)
        if f is not None and start is not None: out.append((at, start + f - at))
    return out


def hms(stamp):
    return datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime('%H:%M:%S')


def change_time(at, t0, dead, early=None):
    """The time in the reel at which the score box changes: 0.35 s after the dead moment of the clip that starts at
    `at` in the reel and at `t0` in its source. `early` (seconds): the score changed that long before the dead moment,
    because the clip holds a second, short point after it. Never before the clip is half a second old. Pure."""
    return max(at + 0.5, at + dead - t0 + 0.35 - (early or 0.0))
