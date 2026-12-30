"""ball_joins.py: is the ball in play in a pause between two found points? Then they are one rally (point_finder.py --ball).

  from ball_joins import Ball; ball = Ball(film, floor, looked['turned'], wrap); ball(1473.0, 1481.0)  ->  (True, 'in play', ...)

By a high lob all four players stand still, and the point finder can cut the rally there. How the players move cannot tell that from the talk after a point. The ball can. For the few pauses that
the finder asks about, a short cut of the film goes to ball_exact.py, which gives the places of the ball and what it touched, and `in_play` holds that against the rules of the game:
  - after a bounce the ball is hit, or it is dead: two bounces on one half (or within NET_ERROR across the net line), with no hit between them, end a point;
  - a hit goes over the net: a hit and then a bounce (or one more hit) on the same half, or a hit straight into the fence on the fly without a bounce, ends play;
  - the ball never stays away: it is measured (not bridged, conf >= CONF_MIN) in at least MIN_SEEN tenths of a second of the pause, and never unseen for longer than UNSEEN;
  - no touch comes later than a ball can fly (FLIGHT, UP), and the pause does not end with one: something touches the ball after the pause too, in time. A ball that is caught out of sight touches nothing more;
  - no serve comes in the pause or after it (`a_serve`): then the second part is a new point. A ball that came over the net to its bounce (`flew_in`) was not dropped, and the hit after it is no serve;
  - two-way play on the court: a hit in the pause with a touch on the other half before it, and after it the ball comes down on the other half and is hit again, or comes back. The last shot of a finished point and one
    tap of the dead ball back to the server are not that;
  - it is in nobody's hand in [a - HAND_MARGIN, b + HAND_MARGIN].
What is not sure is no: nothing joined is better than two points in one. A read that fails or is stopped, a time without a camera and a ball whose colour the film did not show are all "no".
What no rule of play can refuse: a dead ball that both sides send to and fro until the next rally begins with a serve that is not seen as one. That is what a knock-up looks like, and the finder asks about none of those."""
import json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)

BEFORE, AFTER = 3.0, 3.0      # s that are read before and after the pause: the hit that sends the ball into it (a lob is in the air for up to 3 s), and the touch that takes it on, or the serve that shows a new point
UNSEEN = 2.0                  # s: a lob is in the air for up to 3 s, and most of that it is in the picture; nobody picks up a dead ball and has it in play again in this time
NET = 10.0                    # m from each back glass
COURT = 10.0, 20.0            # m: the width and length of a padel court
OUTSIDE = 0.3, 2.0            # m: a touch may be read this far outside of it: by the error that the reader gives for the place, this much at least and at most (the depth of a far touch is known to a metre or two)
HAND_MARGIN = 0.5             # s before a and after b: a ball in a hand just outside the pause is a catch or a serve
END_MARGIN = 0.5              # s before b: a hit lower than SERVE_Z right at the end of the pause can be the serve of the next point
FAULT = 1.5, 1.0              # s before and after the pause in which a fault counts: later the second part may truly be over
FLIGHT, UP, MISSED = 3.2, 2.5, 1.0      # s: no ball flies for longer from a hit to the floor; none stays up for longer after a bounce; and so much more where a touch between the two was not seen
SERVE_Z, SERVE_IN = 1.5, 1.5  # m, m/s: a serve is hit low, and the ball that comes up from the drop hardly moves over the court
DROP = 7.0                    # m/s: a ball that the server drops falls from 2.5 m at most; a lob comes down faster
BALL = 0.067                  # m: the width of a ball. With its size in the picture this makes metres of pixels, for any camera
FLIES, STEP = 3.0, (.05, .2)   # m/s, s: a ball that moves slower over the picture may lie, roll or be carried; how far apart two pictures are that say so
FALL = 0.8, 4.0, 3.0          # s, m, m: so long before its bounce a ball that is dropped is with the server. One that was seen so far from there came flying; less far when it also moves to the back glass
WELL = 0.1                    # m along the court: a bounce whose place is known so well has a speed that is known too. At the far end 0.2 m is usual, and a ball that is dropped there is read with up to 7 m/s
MIN_SEEN = 10                 # tenths of a second of the pause in which the ball is measured: a stray spot is no flight, at any rate of pictures
CONF_MIN = 0.5                # least confidence of a picture or contact that proves play
NET_ERROR = 1.5               # m: two bounces within this across the net line can be on the same half (depth error near the net)
BACK = 1.6, 2.0               # s, m/s: a ball that is hit again on the same half was sent back from the other one when it has had the time to go there and come again, and comes over the net as fast as this
NO_COLOUR = 'no ball in flight shows its colour'      # a normal answer, and no fault of the read: where nobody plays, no ball flies
NAME = dict(floor='a bounce', racket='a hit')
SMALL, SMALL_FPS = 1920, 30   # px, pictures a second: what `window` reads of a larger or faster film. The cost of a read goes with the pixels


def near(c): return c['P'][1] < NET


def on_court(c):
    """Is this touch sure, and on this court? The reader says how well it knows the place."""
    err = c.get('err_m') or (0.0, 0.0); return c.get('conf', 0.0) >= CONF_MIN and all(-e <= v <= top + e for v, top, e in ((v, top, min(max(e, OUTSIDE[0]), OUTSIDE[1])) for v, top, e in zip(c['P'], COURT, err)))


def a_serve(before, c):
    """Is the touch c a serve, by what the rules ask of one: the ball drops, comes up on the same half with hardly any way over the court, and is hit low? before: the touch before it."""
    return c['kind'] == 'racket' and before is not None and before['kind'] == 'floor' and near(before) == near(c) and (before.get('v_in') or (0, 0, 0))[2] > -DROP and bool(c.get('v_in')) and c['P'][2] < SERVE_Z and (c['v_in'][0] ** 2 + c['v_in'][1] ** 2) ** .5 < SERVE_IN


def flying(seen, c, since, far):
    """In how many tenths of a second, in the time `since` before the touch c, was the ball seen in flight (FLIES) and further than `far` from the place of c? In metres across the line of sight, by the size of the ball in the picture: the way along that line does not show, so the ball was at least so far away and so fast.
    A second ball that lies or rolls somewhere is not in flight, nor is the step from one ball to another: a flight goes on for two such spans."""
    G = [f for f in seen['frames'] if 'd' in f and 'u' in f and f.get('how') not in ('held', 'bridged') and f.get('conf', 0.0) >= CONF_MIN]; size = sorted(f['d'] for f in G if abs(f['t'] - c['t']) < .3); out = set()
    if not size or 'u' not in c: return 0
    m = lambda a, b: ((a['u'] - b['u']) ** 2 + (a['v'] - b['v']) ** 2) ** .5 * BALL / size[len(size) // 2]; G = sorted((f for f in G if 0 < c['t'] - f['t'] <= since), key=lambda f: f['t'])
    after = lambda k: next((j for j in range(k + 1, len(G)) if G[j]['t'] - G[k]['t'] >= STEP[0]), None); fast = lambda i, j: j is not None and G[j]['t'] - G[i]['t'] <= STEP[1] and m(G[i], G[j]) > FLIES * (G[j]['t'] - G[i]['t'])
    for k, f in enumerate(G):
        g = after(k)
        if m(f, c) > far and fast(k, g) and fast(g, after(g)): out.add(int(round((c['t'] - f['t']) * 1000)) // 100)
    return len(out)


def flew_in(seen, before, b):
    """Did the ball come over the net to the bounce b? Then nobody let it fall there, and the hit after it is no serve: a lob that comes down deep can hardly move over the court when it comes up. before: the touch before b."""
    v = b.get('v_in'); back = bool(v) and (-v[1] if near(b) else v[1]) > BACK[1]
    shot = before is not None and before['kind'] == 'racket' and near(before) != near(b) and on_court(before) and b['t'] - before['t'] <= FLIGHT
    return flying(seen, b, *FALL[:2]) > 1 or back and (shot or (b.get('err_m') or (0, 9))[1] <= WELL or flying(seen, b, FALL[0], FALL[2]) > 1)


def sent_back(c, d):
    """Two touches on one half, and the second is a sure hit of a ball that comes over the net: a touch on the other half between them was not seen, and that is no fault."""
    return d['kind'] == 'racket' and on_court(d) and d['t'] - c['t'] >= BACK[0] and bool(d.get('v_in')) and (-d['v_in'][1] if near(d) else d['v_in'][1]) > BACK[1]


def longest(c, d):
    """The most seconds that can lie between two touches (floor or racket) with no other one, or with one that was not seen."""
    if c['kind'] == 'racket': return FLIGHT + MISSED * (d['kind'] == 'racket')      # a bounce before the next hit may be missing
    return UP if near(c) == near(d) else FLIGHT + MISSED       # over the net after a bounce: the hit is missing


def in_play(seen, a, b):
    """seen: what ball_exact.run_span gave for a time that holds a to b (film seconds, the pause) -> (is it in play all the time?, why not or 'in play')."""
    if any(f.get('how') == 'held' and a - HAND_MARGIN <= f['t'] <= b + HAND_MARGIN for f in seen['frames']): return False, 'in a hand'
    meas = sorted(f['t'] for f in seen['frames'] if a < f['t'] < b and f.get('how') not in ('held', 'bridged') and f.get('conf', 0.0) >= CONF_MIN)
    t = [a, *meas, b]; gap = max(y - x for x, y in zip(t, t[1:])); tenths = len({int(round((x - a) * 1000)) // 100 for x in meas})
    if gap > UNSEEN: return False, f'not seen for {gap:.1f} s'
    if tenths < MIN_SEEN: return False, f'seen for only {tenths / 10:.1f} s'
    every = sorted(seen['contacts'], key=lambda c: c['t']); last = None
    for c in every:
        if not a - FAULT[0] <= c['t'] <= b + FAULT[1]: continue
        if c['kind'] == 'fence' and last == 'racket': return False, f"into the fence on the fly at {c['t']:.1f} s"
        if c['kind'] in NAME: last = c['kind']
    C = [c for c in every if c['kind'] in NAME]
    for c, d in zip(C, C[1:]):      # also the touches that are not sure: a fault that may be one is one
        if a - FAULT[0] <= c['t'] and d['t'] <= b + FAULT[1] and (near(c) == near(d) and not sent_back(c, d) or c['kind'] == d['kind'] == 'floor' and abs(d['P'][1] - c['P'][1]) < NET_ERROR) and (c['kind'], d['kind']) != ('floor', 'racket'):
            return False, f"{NAME[c['kind']]} and then {NAME[d['kind']]} on the same half at {d['t']:.1f} s"
        if c['t'] < b and d['t'] > a and d['t'] - c['t'] > longest(c, d): return False, f"nothing touches it for {d['t'] - c['t']:.1f} s"
    way = [c for c in every if c['kind'] in ('floor', 'racket', 'glass', 'fence')]; serve = next((d['t'] for o, c, d in zip([None, *way], way, way[1:]) if d['t'] > a and a_serve(c, d) and not flew_in(seen, o, c)), None)
    if serve is not None: return False, f'a serve at {serve:.1f} s'
    S = [c for c in C if on_court(c)]; hits = [c for c in S if c['kind'] == 'racket' and (a < c['t'] < b - END_MARGIN or a < c['t'] < b and c['P'][2] >= SERVE_Z)]
    if not hits: return False, 'nobody hits it'

    def two_way(h):
        """The ball came from the other half, goes down or is met there, and is then hit again, or it comes back (a hit is not always seen)."""
        return any(c['t'] < h['t'] and near(c) != near(h) for c in S) and any(h['t'] < c['t'] < d['t'] and near(c) != near(h) and (d['kind'] == 'racket' or near(d) == near(h)) for c in S for d in S)
    if not any(map(two_way, hits)): return False, 'one-way ball'
    if not any(c['t'] >= b for c in S): return False, 'nothing touches it after the pause'
    return True, 'in play'


def smaller(stream):
    """What ffmpeg has to do to a film to make it as small as `window` reads it: '' when it is so already. stream: its width, height and avg_frame_rate, by ffprobe."""
    n, d = (float(v) for v in (stream.get('avg_frame_rate') or '0/0').split('/')); every = max(1, round(n / d / SMALL_FPS)) if n and d else 1; w, h = stream['width'], stream['height']; k = SMALL / max(w, h)
    return (f"select='not(mod(n\\,{every}))'," if every > 1 else '') + (f"scale='trunc(iw*{k:.6f}/2)*2':'trunc(ih*{k:.6f}/2)*2':flags=area," if k < 1 else '')


class NoColour(RuntimeError):
    """The time that was read shows no ball in flight, so its colour is not known, and a guess is no proof."""


class Ball:
    """Reads a pause of a film. floor: point_finder.Floor; turned: the small turns of the phone that the finder saw, [[film time, yaw, pitch, roll]]; wrap: the lock before each ffmpeg that reads the film;
    t0: the film time of the first picture of a copy that begins later. What was read is kept: the finder can ask twice."""

    def __init__(self, film, floor, turned=(), wrap=(), t0=0.0, ffmpeg='ffmpeg', say=None, threads=2):
        self.film, self.floor, self.turned, self.wrap, self.t0, self.ffmpeg, self.say, self.threads, self.kept = film, floor, [tuple(q) for q in turned or ()], list(wrap), t0, ffmpeg, say or (lambda *_: None), threads, {}

    def __call__(self, a, b):
        if (a, b) not in self.kept:
            try: said = in_play(self.read(a, b), a, b)
            except NoColour: said = False, NO_COLOUR
            except Exception as e: said = False, f'the ball could not be read: {type(e).__name__}: {str(e)[-200:]}'      # whatever it is: nothing is joined, and the points stay as they were found
            self.kept[a, b] = said; self.say(f"the ball from {a:.1f} to {b:.1f} s: {said[1]}")
        return self.kept[a, b]

    def camera(self, size, start=0.0):
        """-> f(ta, tb): the court camera for a picture of `size` at that time of a cut that begins at the film time `start`; where the court file has none, the nearest one, turned as the finder saw."""
        from ball_3d import Camera3D
        def at(ta, tb):
            t = (ta + tb) / 2 + start; c = self.floor.cam(t)
            if c is None:
                n = self.floor.nearest(t); by = min((q for q in self.turned if abs(q[0] - t) <= 1.5), key=lambda q: abs(q[0] - t), default=None); c = None if n is None or by is None else self.floor.cam(n)
                if c is None: return None
                c = self.floor.turned(c, by[1:4])
            k = size[0] / float(c.size[0]); p = [float(v) for v in c.p]; return Camera3D(p[0] * k, p[1:4], p[4:7], p[7], size, p[8] if len(p) > 8 else 0.0)
        return at

    def cut(self, a, b, out, small=False):
        """The seconds a to b (of the file `film`) in a file whose clock starts at a: the film, and the lock before it, are read once. A signal that ends the tool ends the read too, and the lock is given back (point_finder.ask). No picture and no pixel is left out: on 4K at 60 a second, a read of half the
        width and half the pictures saw the ball four times less often, and a wrong pause was then refused by a tenth of a second. small: at most SMALL px on the long side and about SMALL_FPS pictures a second, for `window`."""
        from point_finder import ask
        probe = os.path.join(os.path.dirname(self.ffmpeg), 'ffprobe'); said = json.loads(ask([*self.wrap, probe, '-v', 'error', *(['-select_streams', 'v:0'] if small else []), '-show_entries', 'format=start_time' + ':stream=width,height,avg_frame_rate' * small, '-of', 'json', self.film], 'the start of the film')); start = float(said['format'].get('start_time') or 0); th = str(self.threads); less = smaller(said['streams'][0]) if small else ''
        try: ask([*self.wrap, self.ffmpeg, '-v', 'error', '-nostdin', '-y', '-threads', th, '-seek_timestamp', '1', '-ss', f'{max(start, a):.4f}', '-to', f'{b:.4f}', '-copyts', '-i', self.film, '-map', '0:v:0', '-an',
                            '-vf', f'{less}setpts=PTS-{a:.4f}/TB,format=yuv420p', '-fps_mode', 'passthrough', '-c:v', 'libx264', '-threads', th, '-preset', 'ultrafast', '-qp', '8', '-g', '15', out], 'the cut of a pause')
        except RuntimeError as e: raise RuntimeError(str(e).replace('ffprobe', 'ffmpeg', 1)) from None      # `ask` was made for ffprobe

    def film_of(self, a, b, out, small=False):
        """The seconds a to b in a file of their own -> (that film, its camera, what its clock is behind, a and b on its clock). A part of it without a court camera raises."""
        import ball_exact
        first = a - .3; self.cut(first - self.t0, b + .3 - self.t0, out, *([True] if small else [])); film = ball_exact.Film(out, [self.ffmpeg]); at = self.camera((film.W, film.H), first); lo, hi = max(.3, film.start), min(b - first, film.end)      # .3: the seek of a film stops at a picture, not at a time
        if ball_exact.stretches(at, lo, hi) != [(lo, hi)]: raise RuntimeError('no court camera')
        return film, at, first, lo, hi

    def colour(self, a, b):
        """The colour of the ball in play between a and b: {'yuv', 'seen': in how many pictures, 'seen_s': how many seconds these are, 't'}, or None when the film does not show it there. For `window`."""
        import ball_exact
        d = tempfile.mkdtemp(prefix='ball-')
        try: film, at, _, lo, hi = self.film_of(a, b, os.path.join(d, 'look.mp4'), True); look, said = ball_exact.learn(film, at, [(lo, hi)])
        finally: shutil.rmtree(d, ignore_errors=True)
        return dict(yuv=[float(v) for v in look.col], seen=int(look.seen), seen_s=round(look.seen / film.fps, 2), t=(a + b) / 2) if said['source'] == 'learned' else None

    def window(self, a, b, colour):
        """What ball_exact sees from a to b (film seconds), with a colour that `colour` gave: seconds in which nobody plays do not show it."""
        import ball_exact
        d = tempfile.mkdtemp(prefix='ball-')
        try: film, at, first, lo, hi = self.film_of(a, b, os.path.join(d, 'part.mp4'), True); r = ball_exact.run_span(film, at, lo, hi, ball_exact.Look(colour['yuv'], True, colour['seen']))
        finally: shutil.rmtree(d, ignore_errors=True)
        for q in r['frames'] + r['contacts']: q['t'] += first
        return r

    def read(self, a, b):
        import ball_exact
        d = tempfile.mkdtemp(prefix='ball-')
        try:
            film, at, first, lo, hi = self.film_of(a - BEFORE, b + AFTER, os.path.join(d, 'pause.mp4'))
            look, said = ball_exact.learn(film, at, [(lo, hi)])
            if said['source'] != 'learned': raise NoColour(NO_COLOUR)
            r = ball_exact.run_span(film, at, lo, hi, look)
        finally: shutil.rmtree(d, ignore_errors=True)
        for q in r['frames'] + r['contacts']: q['t'] += first
        return r
