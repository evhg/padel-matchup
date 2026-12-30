"""A short check of a finished reel: no person and no list of hand-made answers is needed. Each check has a name and its own verdict:
pass, fail, or not judged with the reason. The job writes them in its result and its log; there is no overall answer.

    python look_checks.py <reel.mp4> <workdir of reel_points.py> <mix.json> [match.json]        -> a line for each check

Only a broken film stops the job ("broken": it cannot be decoded, or it has no picture, no sound or no length). Everything else goes out, with its verdicts: a report that
is missing or cannot be read, and an error in a measurement, leave their own checks "not judged".
"""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import look_plan as LP, reel_checks as RC                                                    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); SOUND = ('look_mix.py', 'look_music.py', 'fight_open.py', 'fight_card.py', 'opening_shots.py', 'round_sound.py', 'versus.py', 'render.py')


def facts(f):
    r = subprocess.run([RC.ffprobe_bin(), '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,sample_rate,start_time,duration', '-of', 'json', f], capture_output=True, text=True); s = json.loads(r.stdout or '{}').get('streams', [])
    return next((x for x in s if x['codec_type'] == 'video'), {}), next((x for x in s if x['codec_type'] == 'audio'), {})


def apart(v, a):
    """How much earlier (-) or later (+) the sound of a file ends than its pictures, s. v, a: of facts(). Pure."""
    if not all(x.get('duration') not in (None, 'N/A') for x in (v, a)): raise Lost('the file does not say how long its picture and its sound are')
    return round(sum(k * (float(x['duration']) + float(x.get('start_time') or 0)) for k, x in ((1, a), (-1, v))), 3)


PLAN = ('cut_into_the_serve', 'cut_into_the_rally', 'cut_off_the_beat', 'title_on_the_wrong_clip')
MIXED = ('voice_not_over_the_music', 'two_lines_at_once', 'line_over_a_serve', 'a_round_without_its_line', 'sound_not_at_its_own_speed')
TITLES = ('title_covers_a_player', 'title_off_the_picture', 'title_without_a_free_place')
OPENING = ('opening_hit_off_the_beat', 'opening_hit_not_seen', 'opening_hit_without_its_sound')
APART = 0.15       # s: a sound may end this much before or after its picture. The openings have 0.03 s on purpose, a finished reel 0.00
CUT_EDGE = 0.12    # face heights: a portrait whose outline runs longer than this along a side of its own picture is a body that ends in a straight line
STILL = 0.4        # s without any movement in a clip, or in an opening: no scene of a card stands still, its net and its light always move
EDGE = 12          # px of the picture that a title stays away from its sides, at least


class Lost(Exception):
    """A number that could not be measured, with the reason."""


class Measured(dict):
    """The numbers of measure(). Asking for one that could not be measured raises Lost with the reason."""
    def __init__(self, *a, lost=(), **k): super().__init__(*a, **k); self.lost = dict(lost)
    def __missing__(self, k): raise Lost(self.lost.get(k, f'{k} was not measured'))


def judge(m):
    """m: what was measured (measure()). -> {name: "pass", "fail: what" or "not judged: why"}: each check by its own name, and no sum of them. A number that is missing
    leaves only its own checks not judged. Pure."""
    bad = {}; out = {}; m = m if isinstance(m, Measured) else Measured(m)

    def need(ok, name, what):
        out.setdefault(name, 'pass'); None if ok else bad.setdefault(name, []).append(what)

    def plan():
        for name in PLAN: need(True, name, '')
        for name, what in m['plan_faults']: need(False, name, what)

    def lines():
        V = m['voice']
        for name in MIXED[:3]: need(True, name, '')
        for q in V: need(q['over_rest_db'] >= 6, 'voice_not_over_the_music', f"{q['text']} is {q['over_rest_db']:.1f} dB over the rest"); need(not any(q['from_s'] < s < q['to_s'] for s in m['serves']), 'line_over_a_serve', q['text'])
        for q, n in zip(V, V[1:]): need(q['to_s'] <= n['from_s'] + 0.02, 'two_lines_at_once', f"{q['text']} and {n['text']}")

    def names():
        if m['named'] is None: raise Lost('the opening left no list of its words')
        need(not m['named'] or m['may_name'], 'names_the_match_does_not_have', f"{m['words']}")
        need(not m['strange'], 'names_the_match_does_not_have', f"on a plate of the opening: {m['strange']}")

    def portraits():
        need(not m['cut_edges'], 'portrait_ends_in_a_straight_line', '; '.join(m['cut_edges']))

    def opening():
        for name in OPENING: need(True, name, '')
        for h in m['opening_hits']:
            if h['got'] is None: need(False, 'opening_hit_not_seen', f"{h['what']}: no flash within {REACH} pictures of picture {h['want']}"); continue
            need(abs(h['got'] - h['want']) <= 1, 'opening_hit_off_the_beat', f"{h['what']}: picture {h['got']}, planned {h['want']}"); need(abs(h['off_s']) <= 1.01 / LP.FPS, 'opening_hit_off_the_beat', f"{h['what']}: {h['off_s']:.3f} s from the beat of the track")
            if 'sound_s' in h: need(h['sound_s'] is not None and abs(h['sound_s']) <= 1.5 / LP.FPS, 'opening_hit_without_its_sound', f"{h['what']}: " + ('no sharp sound there' if h['sound_s'] is None else f"the sound is {h['sound_s']:.3f} s from the picture"))

    def titles():
        for name in TITLES: need(True, name, '')
        for t in m['titles']: need(t.get('clear', True), 'title_without_a_free_place', f"{t['name']}: a player, the ball or the corner is under it in the plan")
        lost = '; '.join(f"{t['name']}: {t['lost']}" for t in m['titles'] if t.get('lost'))[:300]
        for t in m['titles']:
            if t.get('lost'): continue
            need(not t['covers'], 'title_covers_a_player', f"{t['name']}: {t['covers']}"); need(min(t['room']) >= EDGE, 'title_off_the_picture', f"{t['name']}: {min(t['room']):.0f} px from the side of the picture")
        if lost: out.update({n: f'not judged: {lost}' for n in TITLES[:2]})         # a fault that was seen on another title stays a fault
    v, a = (dict.get(m, k) or {} for k in ('video', 'audio'))
    rows = [(('broken',), lambda: need(not m['broken'], 'broken', m['broken'])), (PLAN, plan),
            (('count_of_pictures',), lambda: need(m['pictures'] == m['planned'], 'count_of_pictures', f"{m['pictures']} pictures, the plan has {m['planned']}")),
            (('format',), lambda: need((v.get('width'), v.get('height')) in ((1920, 1080), (1080, 1920)) and v.get('pix_fmt') == 'yuv420p' and v.get('codec_name') == 'h264' and v.get('r_frame_rate') == '30000/1001' and a.get('codec_name') == 'aac', 'format', f'{v} {a}')),
            (('times_of_pictures',), lambda: need(m['longest_step'] <= 1.5 / LP.FPS and m['shortest_step'] >= 0.5 / LP.FPS, 'times_of_pictures', f"steps from {m['shortest_step']:.4f} to {m['longest_step']:.4f} s")),
            (('picture_not_with_the_sound',), lambda: need(abs(m['late']) <= 0.5 / LP.FPS, 'picture_not_with_the_sound', f"the first picture comes {m['late']:.4f} s after the sound starts")),
            (('pictures_of_a_part',), lambda: need(not m['wrong_parts'], 'pictures_of_a_part', f"{m['wrong_parts']}")), (('black_pictures',), lambda: need(m['black'] == 0, 'black_pictures', f"{m['black']} pictures")),
            (('still_picture',), lambda: need(m['still_s'] <= STILL, 'still_picture', f"{m['still_s']} s without movement in a clip, at {m['still_at']} s")),
            (('still_picture_in_the_opening',), lambda: need(m['open_still_s'] <= STILL, 'still_picture_in_the_opening', f"{m['open_still_s']} s without movement, at {m['open_still_at']} s")),
            (('sound_not_as_long_as_the_picture',), lambda: [need(abs(d) <= APART, 'sound_not_as_long_as_the_picture', f"{what}: the sound ends {abs(d):.2f} s {'before' if d < 0 else 'after'} the picture") for what, d in m['apart']]),
            (('loudness',), lambda: need(abs(m['lufs'] + 14) <= 0.5, 'loudness', f"{m['lufs']} LUFS, wanted -14")), (('true_peak',), lambda: need(m['true_peak'] <= -1.0, 'true_peak', f"{m['true_peak']} dBTP")), (MIXED[:3], lines),
            (MIXED[3:4], lambda: need(m['lines'][0] >= m['lines'][1], 'a_round_without_its_line', f"{m['lines'][0]} of {m['lines'][1]} lines")),
            (MIXED[4:], lambda: need(bool(m['sources']) and all(s.get('speed') == 1.0 for s in m['sources']) and not m['speed_words'], 'sound_not_at_its_own_speed', f"{[s for s in m['sources'] if s.get('speed') != 1.0]} {m['speed_words']}")),
            (('names_the_match_does_not_have',), names), (('portrait_ends_in_a_straight_line',), portraits), (OPENING, opening), (TITLES, titles)]
    for what, f in rows:
        try: f()
        except Exception as e:          # an answer that is not known is never a pass, and it takes no other check with it
            why = str(e) if isinstance(e, Lost) else f'{type(e).__name__}: {e}'; [(out.__setitem__(n, f'not judged: {why[:300]}'), bad.pop(n, None)) for n in what]
    return {**out, **{k: 'fail: ' + '; '.join(w) for k, w in bad.items()}}


def failed(checks):
    """The names of the checks that failed. Pure."""
    return [n for n, w in checks.items() if w.startswith('fail')]


def not_judged(checks):
    """The names of the checks that could not be judged: no failure, and no pass. Pure."""
    return [n for n, w in checks.items() if w.startswith('not judged')]


def play_numbers(play, layout):
    """What the one word of "qa_play" hides, also when it is "pass": how many hits a player outside the film played (no window can show them), how many heard hits nobody could judge, and
    the longest stretch of a point in which neither the ball nor a hit is known, with its clip and its second. play: checks.play of reel_qa.py, or None. The same names for both layouts; a number that is not known is None. Pure."""
    p = play if isinstance(play, dict) else {}; asked = layout == 'tall'
    return {'asked': asked, 'verdict': str(p.get('verdict') or 'not judged').lower() if asked else 'not asked: the wide reel shows the whole picture', 'hits': p.get('hits'), 'outside_film': p.get('outside_film'), 'heard_hits': p.get('heard_hits'),
            'heard_not_judged': p.get('heard_not_judged'), 'clips': p.get('clips'), 'clips_not_judged': p.get('clips_not_judged'), 'longest_unknown': p.get('longest_blind')}


def house(work_dir, layout, more=None):
    """The checks of reel_qa.py that need no ball and no hand-made answer, each with its own verdict: the end of the reel, the light, the words of the match, and for the
    tall reel "play" (is the player who hits in the picture?). Its other checks read ball data that is not good enough yet, so they and its overall "ok" are not used.
    more: a dict that gets "play": play_numbers()."""
    names = ('ending', 'exposure', 'integrity') if layout == 'wide' else ('ending', 'integrity', 'play'); more = {} if more is None else more; more['play'] = play_numbers(None, layout)
    try: import reel_qa; q = reel_qa.evaluate_reel(work_dir, layouts=(layout,), write_report=False); c = q['checks']
    except Exception as e: return {f'qa_{n}': f'not judged: reel_qa.py stopped: {type(e).__name__}: {str(e)[:200]}' for n in names}
    more['play'] = play_numbers(c.get('play'), layout)
    if isinstance(c.get('play'), dict): c['play'] = dict(c['play'], reason='; '.join(f for f in [*q.get('failures', []), *q.get('not_judged', [])] if reel_qa._tag(f) in ('play', 'tall')))          # its sum has the numbers, the list has the clips and the tall file itself
    return {f'qa_{n}': verdict((c.get('ending') or {}).get(layout) if n == 'ending' else c.get(n)) for n in names}


def verdict(r):
    """An answer of reel_qa.py -> "pass", "fail: what" or "not judged: why". What is not known is never a pass. Pure."""
    if not isinstance(r, dict): return 'not judged: this reel_qa.py gives no answer'
    word = str(r.get('verdict') or {True: 'pass', False: 'fail'}.get(r.get('ok'), 'not judged')).lower().replace('_', ' '); why = r.get('reason') or r.get('failures') or r.get('not_judged') or ''; why = '; '.join(map(str, why)) if isinstance(why, (list, tuple)) else str(why)
    return 'pass' if word == 'pass' else f"{word if word == 'fail' else 'not judged'}: {why or json.dumps({k: q for k, q in r.items() if isinstance(q, (int, float, str)) and k != 'verdict'})}"[:600]


def slow_sound(text, name):
    """The words in a script of the sound that change the speed of a sound. render.py plays the sound of a slow replay with volume 0 when the reel has the look: such a line is
    silent. Its way of a "fast" part is not used by the automatic reel. Pure."""
    rows = text.splitlines()
    if name == 'render.py': rows = [r for r in rows if 'chain' not in r and not r.strip().startswith('a' + 'tempo = ') and 'volume={0 if LOOK else' not in r] if 'volume={0 if LOOK else' in text else rows
    return [w for r in rows for w in RC.SPEED_WORDS if w in r]


def picture(reel, n, W, H):
    """Picture n of the reel, or None."""
    raw = subprocess.run([RC.FFMPEG, '-v', 'error', '-nostdin', '-threads', '1', '-ss', f'{n / LP.FPS - 0.004:.4f}', '-i', reel, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(H, W, 3) if len(raw) == W * H * 3 else None


def find(im, band):
    """The place of a title in a picture: its letters and its stripe are looked for everywhere, also half out of the picture. -> (x, y of the band, how many levels away)"""
    import cv2
    ys, xs = np.where(band[..., 3] > 250); x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1; half = lambda q: cv2.resize(q, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA).astype(np.float32)
    big = half(cv2.copyMakeBorder(im, 120, 120, 400, 400, cv2.BORDER_REPLICATE)); word = half(band[y0:y1, x0:x1, :3]); mask = (half(band[y0:y1, x0:x1, 3]) > 250).astype(np.float32)
    d, _, (px, py), _ = cv2.minMaxLoc(cv2.matchTemplate(big, word, cv2.TM_SQDIFF, mask=np.dstack([mask] * 3))); return 2 * px - 400 - x0, 2 * py - 120 - y0, float(np.sqrt(max(d, 0) / max(1.0, mask.sum() * 3)))


def under(al, bx, by, boxes):
    """How many px of a player, from the head down, are under the title: al: where the title is not clear; bx, by: its place."""
    worst = 0
    for b in boxes:
        u0, v0, u1, v1 = max(0, int(b[0] - bx)), max(0, int(b[1] - by)), min(al.shape[1], int(b[2] - bx)), min(al.shape[0], int(b[3] - by))
        if u1 > u0 and v1 > v0:
            rows = np.where(al[v0:v1, u0:u1].any(1))[0]
            if len(rows): worst = max(worst, int(rows.max() + 1 + v0 - (b[1] - by)))
    return worst


def titles(reel, work, parts, starts):
    """Where the round titles are on the drawn reel: [{"name", "clear", "at": (x, y) of its band, "covers": what of a player is under it, "room": px to the sides}], or "lost" with the reason. The
    letters are looked for in the picture, so the plan is not believed. Then the moments of the title are laid there, beside the players of the same moments."""
    import gfx, look_place as PL, round_title as RT
    gfx.S = os.environ.get('HL_HOME') or gfx.S; keep = gfx.K, os.environ.get('SCALE'); os.environ['SCALE'] = '1'; out = []
    try:
        for i, (row, n0) in enumerate(zip(parts, starts)):
            d = json.load(open(f"{work}/{i:02d}-{row['name']}.json")) if row['kind'] == 'clip' else {}; t = (d.get('look') or {}).get('title')
            if not t: continue
            who = {'name': row['name'], 'clear': t.get('clear') is not False}          # did the plan find a place that nothing is under?
            T = RT.Title(t['head'], t.get('sub') or None, t['final'], z=t.get('z', 1.0), dx=t.get('dx', 0), room=t.get('room', RT.BAND_W)); tall = t.get('room') == PL.OW; W, H = (1080, 1920) if tall else (1920, 1080); J = round(0.85 * LP.FPS)
            im = picture(reel, n0 + J, W, H); bx, by, far = find(im, np.array(T.frame(J / LP.FPS))) if im is not None else (0, 0, 999); F = None; fol = f"{work}/follow/{i:02d}-{row['name']}.follow.json"
            if far > 45: out.append({**who, 'lost': f'no round title in the picture ({far:.0f} levels away)'}); continue
            if tall:
                F, why = window_list(fol)
                if not (F or {}).get('vx'): out.append({**who, 'lost': f"the window of the tall reel left no list: {why or 'no place of the window'}"}); continue
            track = json.load(open(d['track'])); covers = (0, 0); room = []
            for j in range(round(RT.TIMES['slab'] * LP.FPS) + 1, int(RT.TIMES['out0'] * LP.FPS) + 1, 3):
                al = np.array(T.frame(j / LP.FPS))[..., 3] > 200; boxes = PL.at(track, row['now'][0] + j / LP.FPS)
                if F: k = min(j, len(F['vx']) - 1); w = PL.window(F['views'][k] if F.get('views') else F['view'], F['vx'][k]); boxes = [w(b) for b in boxes]
                covers = max(covers, (under(al, bx, by, boxes), j))
                if j / LP.FPS > RT.TIMES['hit']: slab = np.where(al[int(RT.TOP + 0.5 * RT.SLAB_H * T.z)])[0]; lean = RT.LEAN / 2 * T.z; room += [float(slab.min() - lean + bx), float(W - (slab.max() + 1 + lean + bx))]         # its middle row, and half of the lean
            out.append({**who, 'at': [round(float(bx), 1), round(float(by), 1)], 'covers': f'{covers[0]} px of a player from the head down, {covers[1]} pictures after the cut' if covers[0] else '', 'room': [round(min(room[::2]), 1), round(min(room[1::2]), 1)]})
    finally:
        os.environ.pop('SCALE') if keep[1] is None else os.environ.update(SCALE=keep[1]); gfx.reel_scale(); gfx.K = keep[0]
    return out


REACH = 5           # pictures on each side of a planned hit where its flash is looked for


def hits_of(D, start, means, beat, serve0, sound=None):
    """Where the hits of an opening are on the drawn reel. D: the list of the opening; start: its first picture on the reel; means: the mean grey of each picture of the reel; sound: [(s, dB)] of the sharp
    sounds in the file of the opening. A hit of the film and the slams FLASHED have a white flash: its picture is the lightest one near the plan. -> [{"what", "want", "got" (pictures), "off_s": from the
    nearest half beat of the track, counted from the first serve, "sound_s": how far the sound is from the picture}]. Pure."""
    rows = [('hit of ' + h['clip'], h['at'], True) for h in D.get('shots') or []] + [(h['what'], (D.get('card_at') or 0) + h['beat'] * D['beat'], False) for h in D.get('hits') or [] if h['what'] in FLASHED]; out = []
    for what, t, film in rows:
        want = start + int(round(t * LP.FPS)); a, b = max(0, want - REACH), min(len(means), want + REACH + 1); q = np.asarray(means[a:b], float); i = int(q.argmax()) if len(q) else 0
        got = a + i if len(q) and q[i] - np.percentile(q, 25) >= 12 else None; half = min(beat, D['beat']) / 2; off = (got if got is not None else want) / LP.FPS - serve0; row = {'what': what, 'want': want, 'got': got, 'off_s': round(off - round(off / half) * half, 4)}
        if film: near = [(d, s) for s, d in sound or [] if abs(s - t) <= 0.12]; row['sound_s'] = round(max(near)[1] - ((got if got is not None else want) - start) / LP.FPS, 4) if near else None
        out.append(row)
    return out


FLASHED = ('a', 'a1', 'vs', 'both', 'go')


def strange_names(D, match):
    """The players of an opening that the match data does not have with this name on this side, or whose name is not sure. A plate has the part of a name that the fonts can draw; an opening without names has no plate. Pure but for the fonts."""
    import fight_open
    names, team = match.get('names') or {}, match.get('team') or {}; full = lambda p: ' '.join(str(names.get(str(p['id'])) or '').split()); sure = match.get('roster') is None or all(names.get(k) for k in names)
    return [p['name'] for p in D.get('players') or [] if p['name'] is not None and (not sure or p['name'] not in (full(p), fight_open.can_draw(full(p))) or team.get(str(p['id'])) != p['side'])]


def longest(on):
    """The longest run of True. Pure."""
    q = np.flatnonzero(np.diff(np.r_[0, np.asarray(on, np.int8), 0])); return int((q[1::2] - q[::2]).max()) if len(q) else 0


def cut_edges(D, folder):
    """The portraits of an opening that end in a straight line: the picture of the cut-out has the body up to its own left, right or upper side, so there the film window or the film ended and not the player. Its lower side is
    behind the net of the card. It looks at the picture files themselves (portraits.json in folder), not at what portrait_search.py says of them."""
    import cv2
    who = [str(p['id']) for p in D.get('players') or [] if p.get('portrait')]; F = json.load(open(f'{folder}/portraits.json')) if who else {}; out = []
    for k in who:
        c = F[k][0]['cut']; im = cv2.imread(f"{folder}/{c['file']}", cv2.IMREAD_UNCHANGED)
        if im is None or im.ndim != 3 or im.shape[2] != 4: raise Lost(f'the cut-out of player {k} cannot be read')
        a = im[..., 3] > 128
        for side, on in (('left', a[:, :2].any(1)), ('right', a[:, -2:].any(1)), ('upper', a[:2].any(0))):
            if longest(on) > CUT_EDGE * c['face'][3]: out.append(f"player {k}: {longest(on)} pixels along the {side} side, the face has {c['face'][3]:.0f}")
    return out


OVER = 3            # render.py plans the window for up to so many pictures more than the clip gets


def window_list(file, n=None):
    """The list of the window that render.py leaves beside a clip of the tall reel -> (the list, ''), or (None, the reason) for one that cannot be trusted: no file, a
    file that cannot be read, no width or a width that render.py does not draw, or the windows of another clip: fewer than its `n` pictures, or more than OVER too many.
    A list that keeps one width has its length from the places. It never raises."""
    import look_place as PL
    drawn = lambda w: type(w) in (int, float) and PL.OW * PL.H / (PL.OH + 6) <= w <= PL.W          # as check_view of render.py; not true for nan
    try:
        with open(file, encoding='utf-8') as f: F = json.load(f)
    except OSError as e: return None, f'{type(e).__name__}: {e.strerror}'          # without the folders of the computer
    except (ValueError, RecursionError) as e: return None, f'{type(e).__name__}: {str(e)[:80]}'
    if not isinstance(F, dict) or not drawn(F.get('view')): return None, 'no width of the window'
    rows = [F[k] for k in ('views', 'vx') if F.get(k) is not None]
    if not rows or not all(isinstance(r, list) for r in rows): return None, 'no list of windows'
    if not all(map(drawn, F.get('views') or [])): return None, 'a width of the window that cannot be drawn'
    if not all(type(x) in (int, float) and abs(x) < 1e6 for x in F.get('vx') or []): return None, 'a place of the window that is no number'          # nan: not true
    if len(rows[0]) != len(rows[-1]) or n is not None and not n <= len(rows[0]) <= n + OVER: return None, f"{' and '.join(str(len(r)) for r in rows)} windows" + (f' for {n} pictures' if n is not None else '')
    return F, ''


def film_rows(follow, n):
    """Where the picture of the film is on the screen of the tall reel, for n pictures of a clip: [(top, bottom)] as shares of the height, and the film has the whole
    width. Above and below it are bands: a dark, soft copy of the picture that hardly moves, with the title and the clock on it. follow: the list of the window that
    render.py leaves; after its end the last window stays, as there. Pure."""
    import look_place as PL
    views = follow.get('views') or [follow['view']]; box = (0, 0, PL.W, PL.H)
    return [tuple(y / PL.OH for y in PL.window(views[min(k, len(views) - 1)])(box)[1::2]) for k in range(n)]


def measure(reel, work, mixf, matchf=None):
    """Every number that judge() needs. The film itself first: only what is wrong with the file is "broken". Then each group of numbers alone: an error in one, a report
    that is missing or cannot be read, leaves the others."""
    import fight_open, look_mix, share
    m = Measured(); v, a = facts(reel); m.update(video=v, audio=a); means = np.zeros(0); moved = np.zeros((0, 1)); t = np.zeros(0)
    try:
        if not os.path.exists(reel) or not os.path.getsize(reel): raise RuntimeError('there is no file, or it is empty')
        if not v or not a: raise RuntimeError('no picture or no sound in the file')
        t, end = RC.frame_times(reel); moved, means = RC.row_changes(reel)
        if not len(means) or not end > 0: raise RuntimeError('no picture can be read')
        m['broken'] = ''
    except (RuntimeError, OSError, subprocess.SubprocessError) as e: m['broken'] = f'{type(e).__name__}: {e}'[:300]; return m
    G = {}

    def group(names, f):
        try: m.update(f())
        except (Exception, SystemExit) as e:
            for n in names: m.lost[n] = f'{type(e).__name__}: {str(e)[:200]}'

    def steps(): s = np.diff(t); return {'longest_step': float(s.max()), 'shortest_step': float(s.min())} if len(s) else {'longest_step': 0.0, 'shortest_step': 1.0}
    def plan(): G['L'] = json.load(open(f'{work}/look.json')); return {'plan_faults': LP.faults(G['L']['parts'])}

    def parts():
        files = [l.strip()[6:-1] for l in open(f'{work}/list.txt') if l.strip().startswith("file '")]; got = [share.frames(f) for f in files]; G['at'] = np.r_[0, np.cumsum(got)]
        return {'planned': int(G['at'][-1]), 'wrong_parts': [[r['name'], int(g), r['to'] - r['from']] for r, g in zip(G['L']['parts'], got) if r.get('to') is not None and r['to'] - r['from'] != g]}

    def still(kind, name):
        """The longest time without movement in the parts of a kind. In a clip of the tall reel only the picture of the film counts, not the bands: still bands made
        a film that moves look still, and a clock on them would make a film that stands look alive. Without a list of the window that can be trusted: the whole screen
        for that clip, and the log says so. The film between two bands has its own, lower limit (`STILL_FILM`): its title is on a band. What is measured on the whole screen keeps `STILL_CARD`:
        there a title that slides over a film that stands is more than the low limit. The time is counted with the picture rate of this file."""
        best = (0, 0); tall = int(v.get('height') or 0) > int(v.get('width') or 0)
        rate = (len(t) - 1) / float(t[-1] - t[0])
        for i, (row, n0, n1) in enumerate(zip(G['L']['parts'], G['at'], G['at'][1:])):
            if row['kind'] != kind: continue
            F, why = window_list(f"{work}/follow/{i:02d}-{row['name']}.follow.json", int(n1 - n0)) if tall and kind == 'clip' else (None, ''); n0, n1 = int(n0), min(len(moved), int(n1))
            if why: print(f"look_checks: {row['name']}: the check for a still picture measures the whole screen, not the film alone: {why}", flush=True)
            spans = film_rows(F, n1 - n0) if F else [(0.0, 1.0)] * (n1 - n0); limit = RC.STILL_FILM if all(b - a < 1.0 for a, b in spans) else RC.STILL_CARD
            s, n = RC.longest_still(RC.part_diffs(moved[n0:n1], spans), 1, n1 - n0, limit); best = max(best, (n, n0 + s))
        return {f'{name}_s': round((best[0] + 1) / rate, 2) if best[0] else 0.0, f'{name}_at': round(best[1] / rate, 2)}

    def lengths():
        """The reel, and each opening in its own file: the mix fills a sound that is too short with silence, so the reel alone does not show it."""
        return {'apart': [('the reel', apart(v, a)), *((os.path.basename(f), apart(*facts(f))) for f in (os.path.splitext(p['side'])[0] + '.mp4' for p in G['L']['parts'] if p['kind'] == 'file' and p.get('side')))]}

    def mixed():
        if not os.path.exists(mixf): raise Lost('the mix left no report')
        X = json.load(open(mixf)); return {'voice': X['voice'], 'serves': X['serves'], 'sources': X['sound_sources'], 'lines': [X['lines_said'], X['lines_wanted']]}

    def opening():
        ops = [o for o in map(look_mix.side, G['L']['parts']) if o]; files = [p for p in G['L']['parts'] if p['kind'] == 'file']; m['words'] = [o.get('words') for o in ops]
        match = json.load(open(matchf)) if matchf and os.path.exists(matchf) else {}
        return {'named': any(o.get('named') for o in ops) if len(ops) == len(files) else None, 'may_name': bool(fight_open.pairs_of(match)), 'strange': [n for o in ops for n in strange_names(o, match)]}

    def edges():
        return {'cut_edges': [w for o in map(look_mix.side, G['L']['parts']) if o for w in cut_edges(o, os.path.dirname(os.path.abspath(matchf or '')))]}

    def hits():
        import hits as HT, opening_shots as OS
        out = []; L = G['L']
        for row, n0 in zip(L['parts'], G['at']):
            if row['kind'] != 'file': continue
            D = look_mix.side(row)
            if not D: raise Lost('the opening left no list of its hits')
            f = os.path.splitext(row['side'])[0] + '.mp4'
            on = [(o[0], o[1]) for o in HT.onsets(*HT.onset_series(OS.sound_of(f)))] if D.get('shots') else None; out += hits_of(D, int(n0), means, float(L['beat']), float(L['serve0'] or 0), on)
        return {'opening_hits': out}
    m.update(pictures=len(means), black=int((means < 6).sum()))
    group(('longest_step', 'shortest_step'), steps); group(('late',), lambda: {'late': float(t[0]) - float(a.get('start_time') or 0)}); group(('plan_faults',), plan); group(('planned', 'wrong_parts'), parts); group(('still_s', 'still_at'), lambda: still('clip', 'still')); group(('open_still_s', 'open_still_at'), lambda: still('file', 'open_still')); group(('apart',), lengths); group(('lufs', 'true_peak'), lambda: dict(zip(('lufs', 'true_peak'), look_mix.loud(reel))))
    group(('voice', 'serves', 'sources', 'lines'), mixed); group(('named', 'may_name', 'words', 'strange'), opening); group(('cut_edges',), edges); group(('opening_hits',), hits); group(('speed_words',), lambda: {'speed_words': [w for s in SOUND for w in slow_sound(open(f'{HERE}/{s}').read(), s)] + [p['name'] for p in G['L']['parts'] if p['kind'] == 'fast']}); group(('titles',), lambda: {'titles': titles(reel, work, G['L']['parts'], G['at'])})
    for k, w in m.lost.items():
        if w.startswith('Lost: '): m.lost[k] = w[6:]
    return m


def check(reel, work, mixf, matchf=None):
    """-> {"checks": {name: verdict}, "failed": the names that failed, "broken": is the film itself broken, and a few of the numbers}. It never raises."""
    try: m = measure(reel, work, mixf, matchf); out = judge(m)
    except Exception as e: m = Measured(broken=''); out = {'checks': f'not judged: {type(e).__name__}: {str(e)[:300]}'}
    return {'checks': out, 'failed': failed(out), 'broken': bool(m['broken']), **{k: m[k] for k in ('pictures', 'lufs', 'true_peak', 'still_s', 'titles', 'opening_hits') if k in m}}


if __name__ == '__main__':
    r = check(*sys.argv[1:5]); [print('CHECK', n, w) for n, w in r['checks'].items()]; sys.exit(1 if r['broken'] else 0)
