#!/usr/bin/env python3
"""One output file of the ball finder -> the input of the point-end rules (point_rules.evaluate_point).

  python scripts/score/from_finder.py ball.json court.json meta.json      prints the point and what the rules say

This file only translates. It reads the JSON of the finder (scripts/highlights/ball_exact.py), never its code, and it
decides nothing: a value that the finder does not give is "not given" to the rules (they answer "not sure" and say why),
never a value of our own. `point['adapter']['not_given']` lists every such value.

meta, the facts of the point that do not come from the ball:
  near_team     'a' or 'b' (or ends={'near': .., 'far': ..}): who stands at y < 10 in this game
  server_team   'a' or 'b'; or server_end ('near' / 'far'), from which the team follows
  serve_t       film time of the serve, serve_unc_s: its error (SERVE_UNC_S when it is not given)
  optional and passed on as they are: serve_number, serve_side, played_on, t_stop, t_stop_s, eps, allow_out_of_court,
                exited_court, exit_via, weak

What becomes what:
  contact       t, kind, and the place P in the court frame with err_m, one standard deviation, as the finder states them.
                No err_m on a floor, wall or net contact: derived from the court file (place_error). No place: not given.
  conf          the finder's chance that there is a contact. Not given -> None, which the rules read as a doubt: without
                the key they would take the contact as certain.
  kind_probs    as given. What the finder keeps back (its kinds sum to 0.98) goes to the kind 'other', which the rules send
                to "unknown". Without it they would stretch 0.98 to 1.
  link_p        on each contact for the stretch before it, on the point for the stretch after the last one (link_after).
  miss_rate     the finder states none. The rules read it only where a stretch has no link_p, yet refuse every sure call
                without it. So: every contact has its link_p -> miss_rate 1.0, the worst value there is (a stretch without
                a link_p, such as the one after the last contact, is then surely missed). One contact without link_p -> not given.
  who           the chance of each team from y, its error and the reach over the net that the rules use (REACH_SIGMA_Y).
  the serve     the racket contact at the server's end that is nearest to serve_t, within 3 errors of it, and that can be
                a serve (_not_a_serve: a ball in the hand is not one). What the finder saw before it (the server bounces
                the ball) is before the point and is left out. No such contact: nothing is marked as a serve, and the time
                of the serve is a gap in the list. A refused
                contact is no hit of the rally either: it is left out, and adapter['serve_refused'] says why.
  unseen        the stretches that the finder states and that no link_p prices: link_p already prices the time without a
                place inside its own stretch, so a gap there is not told a second time. unseen='all' tells every one of
                them, cut at the contacts inside it. One missed frame is not a gap: the places on
                both sides of it are one flight or they are not, and that is what link_p says.
  followed_for  from the last contact to the last sight of the ball (all: to the first stated gap after the contact).
  untouched_p   passed on from a contact that has it (the word of a gap solver; the finder has none today).
  ball_left_picture  True when the last two places, drawn on for one frame, leave the picture. Else not given.
The finder says nothing on: played_on, exited_court, exit_via, body contacts. They stay not given.

Pure standard library. Tests: test_from_finder.py"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HIGHLIGHTS = os.path.join(os.path.dirname(HERE), 'highlights')
for _p in (HIGHLIGHTS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import court_file
import point_rules as PR

SERVE_UNC_S = 0.4      # s: the largest error that the label file of IMG_7826 states for a serve time (0.1 to 0.4)
SERVE_SIGMAS = 3.0     # how many of these errors the serve contact may be away
WORST_MISS = 1.0       # see miss_rate above: it can only make a call less sure
TRACK_PX = 1.25        # px at 3840 wide: the finder's place error (94.5% within 3 px on its dev film = this per axis)
BALL_R = 0.033         # m
SURFACE_SD = 0.01      # m: across a surface that was touched the place is known; what is left is the ball's squash
PASS_ON = ('serve_number', 'serve_side', 'played_on', 't_stop', 't_stop_s', 'eps', 'allow_out_of_court', 'exited_court', 'exit_via', 'weak', 'start', 'end', 'call', 'pause')
UNSEEN_MODES = ('outside_links', 'all')
ONE_FRAME = 2.2        # frames: one missed frame is a stretch of two frame times; 0.2 for the rounding of the times
HELD = 'held'          # the word in `how` with which the finder marks a ball that a hand holds
G = 9.81


def _num(v):
    f, ok = PR._safe_float(v)
    return f if ok else None


def _three(c, *names):
    """The first of these fields that holds three finite numbers, or None."""
    for n in names:
        v = c.get(n)
        if isinstance(v, (list, tuple)) and len(v) == 3 and all(_num(x) is not None for x in v):
            return [float(x) for x in v]
    return None


# ---------------------------------------------------------------- the court file
def _axis(c):
    """The axis across the surface that this contact touched: 2 floor, 0 side wall, 1 back wall or net, None: no surface."""
    if c.get('kind') == 'floor':
        return 2
    if c.get('kind') == 'net':
        return 1
    if c.get('kind') in ('glass', 'fence'):
        return {'left': 0, 'right': 0, 'near': 1, 'far': 1}.get(c.get('wall_side') or str(c.get('surface', '')).split(' ')[-1])
    return None


def place_error(court, c, P):
    """One standard deviation (m) of the place P of a contact on a known surface, from the court file: the pixel error is
    the court's stated error at that time and the finder's place error together (root of the sum of squares); the camera
    of that time turns it into metres along the surface. None: no surface, no exact camera, or the camera sees the
    surface edge-on. The court's error is what a line can be off at its worst place, so this error is on the large side."""
    ax = _axis(c)
    if court is None or ax is None:
        return None
    try:
        court_file.need(court)
        cam = court_file.camera_at(court, c['t'])
        err = court_file.error_px(court, c['t'])
    except court_file.CourtError:
        return None
    if err is None:
        return None
    from ball_3d import Camera3D
    W, H = cam.get('size') or (1920, 1080)
    cam = Camera3D(cam['f'], cam['C'], [math.radians(x) for x in cam['ypr']], cam.get('k1') or 0.0, (W, H), cam.get('k2') or 0.0)
    px = math.hypot(float(err), TRACK_PX) * W / 3840.0
    along = [i for i in range(3) if i != ax]
    J, h = [], 0.01
    for i in along:
        a, b = list(P), list(P)
        a[i] -= h
        b[i] += h
        a, b = cam.project(a), cam.project(b)
        if a is None or b is None:
            return None
        J.append([(b[0] - a[0]) / (2 * h), (b[1] - a[1]) / (2 * h)])
    a, b, d = J[0][0] ** 2 + J[0][1] ** 2, J[0][0] * J[1][0] + J[0][1] * J[1][1], J[1][0] ** 2 + J[1][1] ** 2
    det = a * d - b * b
    if det <= 1e-6 * a * d:
        return None
    sd = [SURFACE_SD] * 3
    sd[along[0]], sd[along[1]] = px * math.sqrt(d / det), px * math.sqrt(a / det)
    return sd


# ---------------------------------------------------------------- the pieces
def _span_of(finder, serve_t):
    spans = [s for s in finder.get('spans') or [] if s['t0'] <= serve_t <= s['t1']]
    if not spans:
        raise ValueError(f'the finder file has no span with the serve at {serve_t:.2f} s')
    return max(spans, key=lambda s: s['t1'] - s['t0'])


def _contact(c, i, ends, court):
    """One contact of the finder -> (one contact of the rules, what the finder did not give for it)."""
    not_given = []
    kind, tag = c.get('kind'), f'contact {i} ({c.get("kind")} at {c["t"]:.2f} s)'
    out = {'t': float(c['t']), 'kind': kind, 'conf': _num(c.get('conf')), 'finder_i': i}
    if out['conf'] is None:
        not_given.append(f'{tag}: conf')
    kp = {k: float(v) for k, v in (c.get('kind_probs') or {}).items() if _num(v) is not None and float(v) > 0.0}
    if not kp and _num(c.get('kind_p')) is not None:
        kp = {kind: float(c['kind_p'])}
    if kp:
        rest = 1.0 - sum(kp.values())
        if rest > 1e-6:
            kp['other'] = rest
        out['kind_probs'] = kp
    else:
        out['kind_probs'] = {kind: 0.5, 'other': 0.5}         # a kind that nobody stands for is no better than a coin
        not_given.append(f'{tag}: the chance of its kind')
    if _num(c.get('link_p')) is not None:
        out['link_p'] = float(c['link_p'])
    else:
        not_given.append(f'{tag}: link_p')
    P, sd = _three(c, 'P', 'pos'), _three(c, 'err_m', 'std')
    if P is None:
        not_given.append(f'{tag}: place')
    else:
        out['x'], out['y'], out['z'] = P
        if sd is None or min(sd) < 0.0:
            sd = place_error(court, c, P)
            if sd is not None:
                out['std_from'] = 'court file'
        if sd is not None:
            out['sx'], out['sy'], out['sz'] = sd
        else:
            not_given.append(f'{tag}: error of the place')
    if _num(c.get('untouched_p')) is not None:
        out['untouched_p'] = float(c['untouched_p'])
    if c.get('wall_side'):
        out['wall_side'] = c['wall_side']
    out['is_serve'] = False
    if 'racket' in out['kind_probs']:
        if ends and 'sy' in out:
            p = PR.p_half(out['y'], math.hypot(out['sy'], PR.REACH_SIGMA_Y), 'near')
            out['who'] = {ends['near']: p, ends['far']: 1.0 - p}
        elif kind == 'racket':
            not_given.append(f'{tag}: which team hit')
    return out, not_given


def _not_a_serve(c, after, end):
    """Why this racket contact of the finder cannot be the serve from `end` ('near', 'far', or None), or None.
    after: the contact that follows it. A serve flies to the net (rule 6.5); a ball in the hand, or one that the
    server drops or taps on the ground, comes down on the server's own half."""
    if HELD in str(c.get('how') or '').lower():
        return 'the finder says that a hand holds the ball'
    if end is None:
        return None
    if after is not None and after.get('kind') == 'floor' and _three(after, 'P', 'pos'):
        if (_three(after, 'P', 'pos')[1] < PR.NET_Y) == (end == 'near'):
            return 'the next contact is a bounce on the half of the server'
    P, v = _three(c, 'P', 'pos'), _three(c, 'v_out')
    if P is not None and v is not None:
        fall = (v[2] + math.sqrt(v[2] ** 2 + 2 * G * max(0.0, P[2]))) / G
        if abs(PR.NET_Y - P[1]) > (v[1] if end == 'near' else -v[1]) * fall:       # no air drag: the true flight is shorter
            return 'with the speed after it the ball falls before the net'
    return None


def _find_serve(contacts, raw, serve_t, unc, server, end):
    """-> (index of the serve or None, [(finder index, why it is refused)]). The racket contact at the server's end nearest
    to serve_t, within SERVE_SIGMAS errors, that can be a serve. raw: the contacts as the finder wrote them."""
    refused = []
    for _, i in sorted((abs(c['t'] - serve_t), i) for i, c in enumerate(contacts) if c['kind'] == 'racket'):
        c, k = contacts[i], contacts[i]['finder_i']
        if abs(c['t'] - serve_t) > SERVE_SIGMAS * unc or (server is not None and (c.get('who') or {}).get(server, 0.0) < 0.5):
            continue
        why = _not_a_serve(raw[k], raw[k + 1] if k + 1 < len(raw) else None, end)
        if why is None:
            return i, refused
        refused.append((k, why))
    return None, refused


def _less(gaps, covers):
    """The gaps without the parts that lie in one of the covers."""
    for a, b in covers:
        gaps = [(x, y) for g in gaps for x, y in ((g[0], min(g[1], a)), (max(g[0], b), g[1])) if y - x > 1e-6]
    return gaps


def _gaps(span, start, times, shortest):
    """The unseen stretches after `start` that are longer than `shortest`: joined where they overlap, then cut at the
    contacts inside them."""
    out = []
    for a, b in sorted((max(float(a), start), float(b)) for a, b in span.get('unseen') or [] if float(b) > start):
        if out and a <= out[-1][1] + 1e-6:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    out = [g for g in out if g[1] - g[0] > shortest]
    for t in times:
        out = [p for a, b in out for p in ([[a, t], [t, b]] if a + 1e-6 < t < b - 1e-6 else [[a, b]])]
    return [(a, b) for a, b in out]


def _leaves_picture(span, film):
    """True when the ball was last seen on its way out of the picture (its next place, drawn on, is outside)."""
    f, W, H = span.get('frames') or [], (film or {}).get('width'), (film or {}).get('height')
    if len(f) < 2 or not W or not H or span['t1'] - f[-1]['t'] < 0.05:
        return False
    a, b = f[-2], f[-1]
    dt = b['t'] - a['t']
    if not 0.0 < dt < 0.05:
        return False
    r = float(b.get('d') or 0.0) / 2
    u, v = 2 * b['u'] - a['u'], 2 * b['v'] - a['v']
    return not (r <= u <= W - r and r <= v <= H - r)


# ---------------------------------------------------------------- the adapter
def from_finder(finder, court, meta, unseen='outside_links'):
    """-> the `point` for point_rules.evaluate_point. finder, court: a path or the loaded JSON (court None: no court file)."""
    if unseen not in UNSEEN_MODES:
        raise ValueError(f'unseen is one of {UNSEEN_MODES}')
    finder, court, not_given = court_file.read(finder), court_file.read(court), []
    serve_t = float(meta['serve_t'])
    unc = _num(meta.get('serve_unc_s')) or SERVE_UNC_S
    ends = PR._parse_ends(meta)
    if ends is None:
        not_given.append('which team is at which end')
    server = PR.norm_team(meta.get('server_team'))
    if server is None and ends and meta.get('server_end') in ('near', 'far'):
        server = ends[meta['server_end']]
    if server is None:
        not_given.append('the server')
    span = _span_of(finder, serve_t)
    first = serve_t - SERVE_SIGMAS * unc
    every = [_contact(c, i, ends, court) for i, c in enumerate(span.get('contacts') or [])]
    listed = [c for c, _ in every if c['t'] >= first]
    end = next((e for e, t in (ends or {}).items() if t == server), None) or meta.get('server_end')
    k, refused = _find_serve(listed, span.get('contacts') or [], serve_t, unc, server, end)
    if k is None:
        not_given.append(f'the serve: no racket contact at the server\'s end within {SERVE_SIGMAS * unc:.1f} s of {serve_t:.2f} s')
        listed = [c for c in listed if c['finder_i'] not in {i for i, _ in refused}]
    else:
        listed = listed[k:]
        listed[0]['is_serve'] = True
    used = {c['finder_i'] for c in listed}
    not_given += [w for c, notes in every if c['finder_i'] in used for w in notes]

    start = listed[0]['t'] if k is not None else serve_t
    tail = span.get('link_after') or {}
    tail_p = _num(tail.get('link_p'))
    fps = _num((finder.get('film') or {}).get('fps'))
    shortest = ONE_FRAME / fps if fps else 0.0
    gaps = _gaps(span, start, [c['t'] for c in listed], shortest)
    seen_to = _num(tail.get('t1'))
    if unseen == 'outside_links':
        covers = [(a['t'], b['t']) for a, b in zip(listed, listed[1:]) if 'link_p' in b]
        if listed and tail_p is not None and seen_to is not None:
            covers.append((listed[-1]['t'], seen_to))
        gaps = _less(gaps, covers)
    rows = [{'t': a, 'kind': 'unseen', 'duration': b - a, 't_end': b} for a, b in gaps]
    if k is None and not any(a <= serve_t + unc and b >= serve_t - unc for a, b in gaps):
        rows.append({'t': serve_t, 'kind': 'unseen', 'why': 'the serve was not found here'})      # a gap of no known length

    point = {'contacts': sorted(listed + rows, key=lambda c: (c['t'], c['kind'] == 'unseen'))}
    if ends:
        point['ends'] = ends
    if server:
        point['server'] = {'team': server}
    if fps:
        point['frame_dt'] = 1.0 / fps
    if tail_p is not None:
        point['link_p'] = tail_p
    else:
        not_given.append('link_p after the last contact')
    if listed and all('link_p' in c for c in listed):
        point['miss_rate'] = WORST_MISS
    else:
        not_given.append('miss_rate (a contact has no link_p, or there is no contact)')
    if listed and seen_to is not None:
        last = listed[-1]['t']
        stop = [a for a, b in _gaps(span, last, [last], shortest)] if unseen == 'all' else []
        point['followed_for'] = max(0.0, min([seen_to, *stop]) - last)
    else:
        not_given.append('followed_for')
    if _leaves_picture(span, finder.get('film')):
        point['ball_left_picture'] = True
    for key in PASS_ON:
        if meta.get(key) is not None:
            point[key] = meta[key]
    not_given += [key for key in ('played_on', 't_stop', 'exited_court', 'serve_number') if key not in point]
    point['adapter'] = {'unseen': unseen, 'serve': None if k is None else listed[0]['finder_i'], 'serve_refused': refused,
                        'before_serve': [c['finder_i'] for c, _ in every if c['finder_i'] not in used],
                        'span': [span['t0'], span['t1']], 'not_given': not_given}
    return point


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if len(a) not in (3, 4):
        raise SystemExit('usage: from_finder.py ball.json court.json meta.json [outside_links|all]')
    with open(a[2]) as fh:
        meta = json.load(fh)
    point = from_finder(a[0], a[1], meta, *a[3:])
    json.dump({'point': point, 'result': PR.evaluate_point(point)}, sys.stdout, indent=1)
    print()


if __name__ == '__main__':
    main()
