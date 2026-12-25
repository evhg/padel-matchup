"""What the look needs to see of the film: where a round title can lie, and how the light of a clip is.

    at(track, t)                                the players of a moment: [(x0, y0, x1, y1)] in the 1920x1080 picture of the film
    place(track, court, balls, a, ...)          a place for the title that lies over the first seconds of a clip: {"y", "z", "dx", "clear"}
    light(video, a, b, far_y), jump(p, q)       the light of a clip, and how many times it changes from one clip to another

A title has no fixed place: on a low camera the far players stand where it was (they lost their heads on the second film). It goes where no
player and not the ball is while it shows: above the far players when it can, a little to the side of the middle or smaller when it must.
"""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

W, H, OW, OH = 1920, 1080, 1080, 1920             # the film; the tall reel
FROM, TO = 0.0, 1.62                              # s of the clip in which the title shows (round_title.TIMES)
WANTED = {False: 100, True: 150}                  # design px from the top to the band of the title, when nothing is in its way: under the corner (scorebox.py)
VIEWS = (float(os.environ.get('TALL_VIEW') or 920), 1200.0)     # the widths of the window of the tall reel: the narrowest and the widest of tallfollow.py
SIZES = (1.0, 0.92, 0.84, 0.76, 0.68, 0.60, 0.52)     # how small a title can get: at 0.52 its letters are 80 px high
PAD, BALL, TAG = 10, 16, 62                       # px around a player, around the ball, and over a head for a name tag
JUMP = 1.5                                        # the light of two clips differs by more than this factor: the reel would jump in time


def at(track, t, reach=0.12):
    """The boxes of the players at t (s of the film), each from its nearest picture. A player that the tracker lost for more than `reach` is not in it."""
    out = []; f = (t - track['t0']) * track['fps']
    for p in [*track.get('players', {}).values(), *(track.get('unlabelled') or [])]:
        if not p.get('f'): continue
        k = int(np.abs(np.asarray(p['f'], float) - f).argmin())
        if abs(p['f'][k] - f) <= reach * track['fps'] and np.isfinite(p['box'][k]).all(): out.append(tuple(float(v) for v in p['box'][k]))
    return out


def window(view, x=None):
    """The window of the tall reel, `view` columns wide with its left side at x -> a function from a box of the film to its box on the reel (x None: the whole width)."""
    s = OW / float(view); h = OH if H * s >= OH - 6 else H * s; y0 = 0.5 * (OH - h); k = h / H
    return lambda b: (0.0 if x is None else (b[0] - x) * s, b[1] * k + y0, float(OW) if x is None else (b[2] - x) * s, b[3] * k + y0)


def in_the_way(track, court, balls, a, tall, tags=False):
    """Every box (design px of the reel) that the title of a clip must not touch, from second a of the film: (the players, the ball). In the tall reel the window
    moves and is not planned yet, so a box takes the whole width there, at the heights that every width of the window gives."""
    P, B = {}, []; ts = np.arange(a + FROM, a + TO, 0.1)
    for t in ts:
        for b in at(track, t):
            k = min(P, key=lambda q: abs(P[q][-1][0] - b[0]) + abs(P[q][-1][3] - b[3]), default=None)
            if k is None or abs(P[k][-1][0] - b[0]) + abs(P[k][-1][3] - b[3]) > 90: k = len(P); P[k] = []
            P[k].append(b)
    rows = [(min(b[0] for b in q) - PAD, min(b[1] for b in q) - (TAG if tags else PAD), max(b[2] for b in q) + PAD, max(b[3] for b in q) + PAD) for q in P.values()]
    if court and all(court.get(k) is not None for k in ('FAR_TOP_Y', 'NET_FOOT_Y', 'FAR_L0', 'FAR_R0')) and sum(b[3] < court['NET_FOOT_Y'] + 20 for b in rows) < 2:
        rows.append((court['FAR_L0'] - 20, court['FAR_TOP_Y'] - 1.3 * float(court.get('FAR_H0') or 75), court['FAR_R0'] + 20, court['NET_FOOT_Y']))          # a far player that the tracker does not have: where one stands
    for fl in balls[0] if balls else []:
        for f, x, y, *_ in fl['pts']:
            if a + FROM <= balls[1] + f / balls[2] <= a + TO: B.append((x - BALL, y - BALL, x + BALL, y + BALL))
    if not tall: return rows, B
    both = lambda b: [window(v)(b) for v in VIEWS]; wide = lambda b: (0.0, min(q[1] for q in both(b)), float(OW), max(q[3] for q in both(b)))
    return [wide(b) for b in rows], [wide(b) for b in B]


def corner(tall, score):
    """What stands in the corners of a clip (scorebox.py): the mark, the clock, the score box."""
    if tall: return [(40, 36, 400, 120), (620, 36, 1080, 214 if score else 100)]
    return [(48, 40, 600, 120)] + ([(1452, 40, 1920, 166)] if score else [])


def choose(players, ball, fixed, boxes, tall):
    """boxes: {size: the box of the title in its band, from the middle}. -> {"y", "z", "dx", "clear"}: the cheapest place that touches nothing. Smaller costs
    more than aside, and under the heads of the far players costs most. Is there no such place, the ball gives way first, then the corner; then the least
    covered place is taken. "clear" is True only when the title touches none of them. Pure."""
    from round_title import MARGIN
    RW, RH = (OW, OH) if tall else (W, H); head = min((b[1] for b in players), default=RH); want = WANTED[tall]; C = []
    for z, (x0, y0, x1, y1) in boxes.items():
        for dx in (0,) if tall else (0, 40, -40, 80, -80, 120, -120, 160, -160, 200, -200, 250, -250, 300, -300):
            if RW / 2 + x0 + dx < MARGIN - 1 or RW / 2 + x1 + dx > RW - MARGIN + 1: continue
            for y in sorted({want, *range(int(12 - y0), int(RH - 12 - y1), 4)}):
                C.append((1000 * (1 - z) + 0.5 * abs(dx) + 0.4 * abs(y - want) + (0 if y + y1 <= head else 400), z, dx, y, RW / 2 + x0 + dx, y + y0, RW / 2 + x1 + dx, y + y1))
    if not C: return {'y': want, 'z': min(boxes), 'dx': 0, 'clear': False}
    C = np.array(sorted(C)); area = lambda B: sum((np.clip(np.minimum(C[:, 6], b[2]) - np.maximum(C[:, 4], b[0]), 0, None) * np.clip(np.minimum(C[:, 7], b[3]) - np.maximum(C[:, 5], b[1]), 0, None) for b in B), np.zeros(len(C)))
    p, f, o = area(players), area(fixed), area(ball)
    for bad, clear in ((p + f + o, True), (p + f, True), (p, True)):
        i = np.where(bad <= 0)[0]
        if len(i): k = int(i[0]); break
    else: k, clear = int(np.argmin(p)), False
    return {'y': int(C[k, 3]), 'z': float(C[k, 1]), 'dx': int(C[k, 2]), 'clear': clear and bool(f[k] + o[k] <= 0)}


def place(track, court, balls, a, title, tall, score=False, tags=False):
    """-> what look_draw.py needs beside the words: {"y", "z", "dx", "room", "clear"}."""
    import round_title as RT
    players, ball = in_the_way(track, court, balls, a, tall, tags); room = OW if tall else W; boxes = {}
    for z in SIZES: T = RT.Title(title['head'], title.get('sub') or None, title['final'], z=z, room=room); boxes[round(T.z, 4)] = T.box()
    return dict(choose(players, ball, corner(tall, score), boxes, tall), room=room)


def titles(plan, court, tall, score):
    """The place of each round title of a laid plan (look_plan.lay): it goes into the "look" of its clip. A clip whose track cannot be read keeps the usual place."""
    import gfx, script_fonts as SF, tallfollow
    house = f'{gfx.S}/fonts/BarlowCondensed-ExtraBoldItalic.ttf'
    for name, d in plan:
        t = (d.get('look') or {}).get('title')
        if not t: continue
        t['sub'] = SF.drawable(t.get('sub'), house)             # a line that no font can draw is left out, and the title stays
        try: track = json.load(open(d['track']))
        except (OSError, ValueError, KeyError, TypeError): track = {'t0': 0.0, 'fps': 30.0}
        f = tallfollow.prefer_ball_path(d['track']) if d.get('track') else None; balls = tallfollow.flights_of(f) if f else None
        t.update(place(track, court, balls, d['t0'], t, tall, score, any(d.get('names') or [])))
        if not t['clear']: print('LOOK', 'no_free_place_for_the_title', name)


# ---------------------------------------------------------------- the light
def light(video, a, b, far_y, n=3):
    """The light of the seconds a to b: {"up": the part over the far wall, "court": the rest}, 0..1, linear (twice as much light is twice the number)."""
    fr = []; k = int(round(54 * far_y / H))
    for t in np.linspace(a, b, n):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-threads', '1', '-ss', f'{t:.3f}', '-i', video, '-frames:v', '1', '-vf', 'scale=96:54:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
        if len(raw) == 54 * 96 * 3: fr.append(np.frombuffer(raw, np.uint8).reshape(54, 96, 3))
    if not fr: return None
    v = np.stack(fr).astype(float) / 255; y = (np.where(v <= 0.081, v / 4.5, ((v + 0.099) / 1.099) ** (1 / 0.45)) * [0.2126, 0.7152, 0.0722]).sum(-1); up = y[:, :max(4, k - 6)]; return {'up': round(float(up.mean()), 4), 'court': round(float(y[:, min(k, 48):].mean()), 4)}


def jump(p, q):
    """How many times the light changes between two clips, 1 or more: the larger one of the upper part and the court. Pure."""
    r = [max(p[k], 0.002) / max(q[k], 0.002) for k in ('up', 'court')]; return round(max(max(x, 1 / x) for x in r), 2)
