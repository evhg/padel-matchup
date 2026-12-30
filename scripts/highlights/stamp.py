"""The wall clock and the mark of a reel: pure helpers for scorebox.py.

The owner, 6 December 2026: players put a reel into TikTok, Instagram or an editor and choose clips there, so each
clip carries "Kicksma.sh TV" and the time of day of the point (24 hours). The clock is the film's own: the time the
film began (the camera wrote it into the file) plus the place of the clip in the film (film.json) plus the place of
the frame in the clip. Pure: numbers in, numbers out.
"""
import datetime, re

MARK = ('https://kicksma.sh', 'Set up a match in 10 seconds')


def film_start(iso):
    """The wall clock at film time 0, as seconds of that day shown as a UTC stamp: '2026-12-03T09:32:56+07:00' ->
    the stamp whose gmtime reads 09:32:56 (the offset stays in: the clock shows the time at the court). None when
    the text is no time, or a day with no time of day: that day did not begin the film at midnight."""
    if not re.search(r'\d[T ]\d\d:?\d\d', str(iso)): return None
    try: d = datetime.datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError: return None
    return d.replace(tzinfo=datetime.timezone.utc).timestamp()


def film_time(n, t, stretches, film):
    """The film time of clip time t in clip n: `stretches` are the clips in the clean file, `film` the same clips in
    the film (film.json). None when the clip has no place in the film."""
    if n is None or n < 0 or n >= len(stretches) or n >= len(film): return None
    return film[n][0] + (t - stretches[n][0])


def clip_time(n, ft, stretches, film):
    """Inverse of `film_time`: the clean/proxy clip time of original film time `ft` inside clip n, or None if outside."""
    if n is None or n < 0 or n >= len(stretches) or n >= len(film): return None
    fa, fb = film[n][0], film[n][1]
    if ft < fa - 1e-6 or ft > fb + 1e-6: return None
    return stretches[n][0] + (ft - fa)


def match_score_row(score_points, clip_serve_t, clip_idx=None, stretches=None, film=None, tol=4.0):
    """Match a reel clip's `clip_serve_t` to its row in a score log (`score-sets.json`).

    Tries original whole-film time first when `clip_idx`, `stretches`, and `film` map the clip into the film
    (required for whole-film `score_engine.py` logs whose `serve_t` is in film seconds), then falls back to
    direct clip-time lookup for legacy proxy-time score files. Returns `(row, space, matched_t)`. Pure."""
    pts = [q for q in (score_points or []) if isinstance(q, dict) and q.get('serve_t') is not None]
    ft = film_time(clip_idx, float(clip_serve_t), stretches or [], film or []) if (stretches and film) else None
    if not pts:
        return None, None, ft if ft is not None else float(clip_serve_t)
    if ft is not None:
        best_f = min(pts, key=lambda q: abs(float(q['serve_t']) - ft))
        if abs(float(best_f['serve_t']) - ft) <= float(tol):
            return best_f, 'film', ft
    ct = float(clip_serve_t)
    best_c = min(pts, key=lambda q: abs(float(q['serve_t']) - ct))
    if abs(float(best_c['serve_t']) - ct) <= float(tol):
        return best_c, 'clip', ct
    return None, None, ft if ft is not None else ct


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
