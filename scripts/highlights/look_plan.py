"""The plan of the look of an automatic reel: which rally closes it, the round titles, and each cut on a beat of the music. Numbers in, numbers
out: no picture and no sound is read here, so every rule of the look has a test (test_look_plan.py).

    order(points, sure, may)     the longest sure rally goes last and is the FINAL ROUND, when `may` agrees; the rest stay in the order of the film
    lay(segs, look, first_n)     t0 and t1 of each clip, so that its serve and both of its cuts are on a beat; the titles; the wipes
    faults(segs, plan)           what is wrong with a plan: a cut inside a rally, a title on the wrong clip, a cut off the beat

How a clip gets on the beat. The beats of the reel count from the first serve: the drop of the music is there (look_music.py). A clip starts whole
beats before its own serve, so the serve is on a beat too, and it ends on the beat nearest to the end that reel_points.py chose. Only the spare
seconds move: at least LEAD_MIN stays before the serve and at least TAIL_MIN after the dead ball, inside the film that the job cut for the clip
("room"), and never into the next serve. A clip with no beat in its spare seconds keeps its own end, and the plan says "on_beat": false.
A cut is on the picture nearest to its beat, so it is at most half a picture (0.017 s) from it.
"""
import math

FPS = 30000 / 1001
SURE = 0.65                       # the point finder's own number for a rally. On two films: 0.68 and more had the right end (0.4 s from the hand-made reel), 0.64 was 5 s late
LEAD, LEAD_MIN = 1.95, 1.2        # s before the serve: wanted (the round title is over at 1.6 s), and the least (the server's swing is in the picture)
TAIL_MIN = 1.7                    # s after the dead ball: the hold of the hand-made reel 5.1
TAIL_LESS = (1.2, 0.7)            # s after the dead ball, when the film of the clip is over before TAIL_MIN
TAIL_MAX = 3.0                    # s after the dead ball: more is waiting. Words that a viewer can hear ("says") keep their clip longer
WIPE = 0.62                       # s of a wipe, half of it on each side of the cut
WORDS = 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen'.split()
MOVING = ('file', 'clip', 'replay')       # the parts that a wipe goes between; a card of numbers and the end card stand still


def seconds(c):
    """The length of the rally of a point, from its serve to its dead ball."""
    return float(c.get('dead_t') or c['last_t'] + 1.0) - float(c['serve_t'])


def order(points, sure, may=None):
    """-> the points in the order of the reel, each with "round": {"n", "of", "final"}. sure: {id of the point: 0..1}, from the point finder. An item with a
    "file" (the opening of a second match) divides the reel: each match has its own rounds and its own final round. With no sure rally the
    order stays, and the last clip is the final round all the same. may(the best rally, the clip that would be before it) -> bool is asked before a rally
    is moved (look_place.py: does the light jump?); None: always. Pure: the points are copies."""
    out, group = [], []

    def close():
        best = max((c for c in group if (sure.get(str(c.get('id'))) or 0) >= SURE), key=seconds, default=None)
        if best is not None and best is not group[-1] and may is not None and not may(best, group[-1]): best = None
        rows = [c for c in group if c is not best] + ([best] if best is not None else [])
        out.extend(dict(c, round={'n': i + 1, 'of': len(rows), 'final': len(rows) > 1 and i == len(rows) - 1}) for i, c in enumerate(rows)); group.clear()
    for c in points:
        if c.get('file'): close(); out.append(dict(c))
        else: group.append(c)
    close(); return out


def title(r):
    """The words of a round title."""
    return 'FINAL ROUND' if r['final'] else f"ROUND {r['n']}"


def call(r):
    """What the announcer says. "The final round!": a speech model heard "Final round!" wrong over the music (the hand-made reel 5.1)."""
    return 'The final round!' if r['final'] else f"Round {WORDS[r['n'] - 1] if r['n'] <= len(WORDS) else r['n']}!"


def serve_in(d):
    """Is the serve of this clip in the seconds that it can show? (A clip can start late in a rally.)"""
    a, b = d.get('room') or (d['t0'], d['t1']); return d.get('serve_t') is not None and a <= d['serve_t'] <= d['t1'] and d['t0'] <= d['serve_t']


def lay(segs, look, first_n=None):
    """segs: [(name, the plan of the part)] in the order of the reel; look: {"beat": seconds}; first_n: the pictures of the opening. Changes t0 and t1 of
    the clips and gives each part "look": {"n": pictures, "title", "wipe_in", "wipe_out"}. -> {"beat", "serve0": the first serve on the clock of
    the reel, "parts": [{"name", "kind", "from", "to" (pictures), "serve", "dead" (s of the reel), "on_beat", "was", "now"}]}."""
    beat = float(look['beat']); eps = 0.5 / FPS; at = 0; s0 = None; parts = []
    time = lambda n: n / FPS
    for j, (name, d) in enumerate(segs):
        k = d['kind']; L = d['look'] = {}; row = {'name': name, 'kind': k, 'from': at}
        if k == 'file': L['n'] = int(first_n if j == 0 and first_n else d['n'])
        elif k == 'clip':
            a, b = d.get('room') or (d['t0'], d['t1']); t0, t1 = d['t0'], d['t1']; row['was'] = [t0, t1]; dead = d['dead']; t1 = min(t1, max([dead + TAIL_MAX] + [q['t1'] + 0.5 for q in d.get('says') or []]))
            serve = d['serve_t'] if serve_in(d) else None
            if serve is not None:
                most = serve - a - 1 / FPS           # the spare film before the serve, and one picture for the edge
                if s0 is None: lead = [i * beat for i in range(1, 40)]
                else: i0 = math.floor((time(at) - s0) / beat); lead = [s0 + i * beat - time(at) for i in range(i0, i0 + 40)]
                lead = [x for x in lead if LEAD_MIN <= x <= most]
                if lead: t0 = serve - min(lead, key=lambda x: abs(x - LEAD))
                row['serve_on_beat'] = bool(lead)
                if s0 is None: s0 = time(at) + serve - t0
            elif s0 is None: s0 = time(at)           # no serve to see: the beats count from the cut
            end = min(b - 1 / FPS, d['next_serve_t'] - 1.0 if d.get('next_serve_t') else b)
            cut = lambda t: time(at) + t - t0        # film -> reel
            for least in (TAIL_MIN, *TAIL_LESS):     # a film that ends soon after the ball gives a shorter hold, and still a beat
                i0 = math.floor((cut(min(dead + least, t1)) - s0) / beat); can = []
                for i in range(i0, i0 + 60):
                    n = round((s0 + i * beat) * FPS) - at; t = t0 + time(n)
                    if dead + least <= t <= end and n > 0: can.append((abs(t - t1), n))
                if can: break
            # no beat in the spare seconds: its own end, and never before the ball is dead (up to the next whole picture: down was 6 ms too early)
            n = min(can)[1] if can else max(1, math.ceil((max(dead, min(t1, end)) - t0) * FPS - 1e-6))
            d['t0'], d['t1'] = round(t0, 4), round(t0 + time(n), 4); L['n'] = n; row.update(now=[d['t0'], d['t1']], dead=round(cut(dead), 3), film={'serve': d.get('serve_t'), 'dead': dead, 'until': round(end, 3)})
            if serve is not None: row['serve'] = round(cut(serve), 4)
            r = d.get('round')
            if r:
                L['title'] = {'head': title(r), 'sub': '' if d.get('sub') else (d.get('title') or '').upper(), 'final': r['final']}; L['say'] = call(r); row['round'] = r
                if not d.get('sub'): d['title'] = None          # its words stand under the round title: one graphic, not two at the same time
        elif k == 'replay':
            v = float(d.get('speed', 0.5)); n = int((d['t1'] - d['t0']) / v * FPS + 1e-6)
            room = d.get('start_room'); fits = lambda m: room[0] - 0.005 <= d['t1'] - time(m) * v <= room[1] + 0.005 if room else m > 0.6 * n
            if s0 is not None:                       # a replay ends on a beat too: up to half a beat more or less of it
                i = round((time(at + n) - s0) / beat); near = sorted((round((s0 + q * beat) * FPS) - at for q in ((i - 1, i, i + 1) if room else (i,))), key=lambda m: abs(m - n))
                n = next((m for m in near if fits(m)), n)
            if room: d['t0'] = round(d['t1'] - time(n) * v, 4)      # one on the ball keeps its end, the end of the rally: its start moves, as far as no shot is cut (last_shot.ball_replay)
            else: d['t1'] = round(d['t0'] + time(n) * v, 4)
            L['n'] = n
        elif k == 'card':
            L['n'] = int(float(d['dur']) * FPS + 1e-6)
            if d.get('to_beat') and s0 is not None:      # a card with another part after it stays up to the next beat, and never less than its own time
                L['n'] = round((s0 + math.ceil((time(at + L['n']) - s0) / beat - 1e-6) * beat) * FPS) - at; d['dur'] = round(time(L['n']), 4)
        else: L['n'] = None                          # the card of numbers knows its own length
        if L['n'] is None: row['to'] = None; parts.append(row); _rest(segs[j + 1:], parts); break
        at += L['n']; row['to'] = at; parts.append(row)
        if s0 is not None: row['off_beat_s'] = round(time(at) - (s0 + round((time(at) - s0) / beat) * beat), 4); row['on_beat'] = abs(row['off_beat_s']) <= eps + 1e-4
    for (n0, a), (n1, b) in zip(segs, segs[1:]):
        # an opening that ends in its own zoom and flash ("own_end") goes straight into the first rally: a wipe would cover them
        colour = 'final' if (b.get('round') or {}).get('final') else 'round'
        if a['kind'] in MOVING and b['kind'] in MOVING and not a.get('own_end'): a['look']['wipe_out'] = b['look']['wipe_in'] = colour
    if parts and parts[0]['kind'] == 'file' and s0 is not None and parts[0]['to'] is not None:      # the first cut is before the first serve: now its beat is known
        off = time(parts[0]['to']) - s0; parts[0]['off_beat_s'] = round(off - round(off / beat) * beat, 4); parts[0]['on_beat'] = abs(parts[0]['off_beat_s']) <= eps + 1e-4
    return {'beat': beat, 'serve0': s0, 'parts': parts}


def _rest(segs, parts):
    """The parts after one whose length only its drawer knows: they have a plan, and no place yet."""
    for name, d in segs: d['look'] = {'n': int(float(d['dur']) * FPS + 1e-6) if d['kind'] == 'card' else None}; parts.append({'name': name, 'kind': d['kind'], 'from': None, 'to': None})


def faults(parts):
    """What is wrong with a laid plan, as (name of the check, what), or []: a serve or a dead ball outside its clip, too little time around them, a
    title on the wrong clip, a cut that is not on a beat. parts: the "parts" of lay()."""
    out = []; clips = [p for p in parts if p['kind'] == 'clip']; group = []
    for p in clips:
        a, b = p['now']; s, dead = p['film']['serve'], p['film']['dead']
        if p.get('serve') is not None and not a + LEAD_MIN - 0.01 <= s: out.append(('cut_into_the_serve', f"{p['name']} starts at {a}, its serve is at {s}"))
        if b < dead - 1e-3 or b < dead + min(TAIL_MIN, TAIL_MIN if p['film']['until'] >= dead + TAIL_MIN else TAIL_LESS[-1], max(0.0, min(p['was'][1], p['film']['until']) - dead)) - 2.5 / FPS: out.append(('cut_into_the_rally', f"{p['name']} ends at {b}, its ball is dead at {dead}"))
        if p.get('on_beat') is False: out.append(('cut_off_the_beat', f"the end of {p['name']} is {p['off_beat_s']} s from a beat"))
    if parts and parts[0].get('on_beat') is False: out.append(('cut_off_the_beat', f"the end of the opening is {parts[0]['off_beat_s']} s from a beat"))
    for p in parts + [{'kind': 'file'}]:
        if p['kind'] == 'clip': group.append(p)
        elif p['kind'] == 'file' and group:
            for i, q in enumerate(group):
                want = {'n': i + 1, 'of': len(group), 'final': len(group) > 1 and i == len(group) - 1}
                if q.get('round') != want: out.append(('title_on_the_wrong_clip', f"{q['name']} is round {q.get('round')} and should be {want}"))
            group = []
    return out
