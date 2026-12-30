"""The last shot of a point, and only when the job can prove who played it.

    shot, why = last_shot(tr, flights, bfps, bt0, hit, sounds, serve, dead, end, net_y)

A replay shows the shot that ends the point (the owner's standing rule). The older rule took the fastest wrist of a near player at any hit of the
rally: a defence in the middle of it was shown as the shot of the point. So this looks from the dead ball back to the first moment that can be a hit,
and that one must be proven. The proof, with what the job has (the sounds, the flights of the ball, the boxes and the hands of the players):

- each later sound and each later turn of the ball has another cause: the ball is seen at that moment, out of reach of every player (a bounce, the
  glass, the net), and both players of the other end are seen, so that nobody who may play the ball is out of sight;
- at the shot the ball turns at one near player (`hit`: fast_points.ball_hit_player), no other player can reach it, and it is seen to leave;
- that turn is a racket and not the floor beside the player (`struck`): the ball goes away over the net or towards it, and a turn under the middle of
  the body, where a ball also bounces, has the hand that swings at it;
- until the ball has landed at the far end twice, out of reach, it is never out of sight for so long that a far player can have hit it (`could_hit`). A
  bounce on the floor comes down and goes up. A ball that leaves the picture at the top is not dead: on a real film most of them came back;
- a flight that starts at that racket and ends beside the same end is no second shot: one end may not hit twice;
- and shortly after the dead ball it does not go on to a player: then the point went on. A ball that lay still and is picked up does not count.

What is not proven is no last shot: no replay is better than a wrong one. `why` says in plain words what the proof lacks. All limits are seconds, or shares
of a player's height, so that they hold for each camera and each rate of pictures. Pure, the standard library only.
"""

UNSEEN = 0.65      # s: the shortest flight from one end to the other that was measured (hits.py, GAP_MIN)
SAME = 0.3         # s: moments this near to the shot are the shot itself
AT = 0.12          # s: the ball "is seen at" a sound when a flight has a place this near to it
AFTER = 1.5        # s after the dead ball in which a turn of the ball at a player says that the point went on
REST = 0.35        # s: a longer pause between two flights is no bounce: the ball is lost, or it lies still
REACH = 0.35       # of the height of a player's box: how far an arm with a racket gets out of it
SWING = 1.0        # heights a second: a hand slower than this hangs or is held out (the replay asks for 2.4 later: fast_points.MIN_REPLAY_WRIST_SPEED)
HAND = 0.45        # of the height: the ball is at a hand that swings. A racket is 0.26 long; the rest is the way of the hand while the time of the contact is 0.05 s off
PARTNER = 0.55     # of the height: another player whose box is this near to the ball can have hit it too: the reach, and 0.2 for an arm that the box cut off and the way of the ball in 0.05 s
CONTACT = 0.08     # s: a hand that moves this near to the turn of the ball moves at the ball; later it is a player who goes on (the pose is read each 0.07 s)
LOW = 0.5          # of the height, from the head down: lower than this the floor in front of a player and the player are at one place in the picture
TRAVEL, BODY = 0.15, 0.55      # a real flight: longer than this share of the height of the player beside it (not a spot that stands still), and not one inside a player
SHORT = 0.1        # s: a shorter flight proves nothing. At a far player it is still a doubt
SEEN, LOST, RUN = 0.2, 1.0, 2.0      # s: a box this near in time is where a player is; one who is lost for less than LOST is between the two boxes, and gets RUN heights a second away from there
TURN = 0.4         # of the speed: a smaller change is the same flight
SETTLE = 0.35      # s of the ball after its first landing that a replay shows
BALL_MIN_SPAN = 1.5       # s: shortest replay span (same minimum as fast_points.py replay_of)
BALL_MAX_SPAN = 2.7       # s: longest replay span (same default span as reel_points.py: 1.7 + 1.0 s)
BALL_MIN_SHARE = 0.60     # share of frames in [t0, t1] with observed ball: leaves room for SETTLE (13-23%) and one short contact/net occlusion (~20%), refuses guessed/blind spans
BALL_DEAD_TOL = 0.25      # s after dead in which a flight still belongs to the rally finish (same tolerance as last_shot), and before it in which the ball is seen up to the dead ball
BALL_HIT_LEAD = 0.55      # s of film time before the seen hit so the full swing is shown (1.1 s at 0.5x slow-mo)
BALL_AFTER = 0.3          # s of film after the shot that a ball replay needs, or the shot is not shown (score_bridge.py and reel_qa.py read it too)
BALL_HIT_SPEED = 0.8      # heights/s: minimum outgoing launch speed of a struck ball (excludes gravity apexes & dead dribbles)
BALL_SMASH_SPEED = 4.0    # heights/s: outgoing launch speed confirming a shot across a short smash occlusion (REST < gap <= UNSEEN)


def rows_of(tr):
    """Everyone in the track: [(id, the rows, at the far end?)]. A person without a name has an id below 0."""
    far = {int(k) for k in tr.get('far') or []}
    return [(int(k), p, int(k) in far) for k, p in tr['players'].items()] + [(int(p.get('id', -1)), p, p.get('zone') == 'far') for p in tr.get('unlabelled') or []]


def people(tr, t):
    """Everyone whom the tracker sees at t: [(id, box, at the far end?)]. One who is lost for a moment (behind the post of the net, behind another player) has the box
    between the last and the next one, larger by the way that a player can run from there."""
    f = (t - tr['t0']) * tr['fps']; out = []
    for k, p, at_far in rows_of(tr):
        F = p['f'] if p.get('f') else []
        if not F: continue
        i = min(range(len(F)), key=lambda j: abs(F[j] - f)); off = abs(F[i] - f) / tr['fps']
        if off <= SEEN + 1e-6: out.append((k, p['box'][i], at_far)); continue
        j = i + 1 if F[i] < f else i - 1
        if j >= len(F) or (F[j] < f) == (F[i] < f) or abs(F[j] - F[i]) / tr['fps'] > LOST: continue
        w = abs(f - F[i]) / abs(F[j] - F[i]); b = [(1 - w) * u + w * v for u, v in zip(p['box'][i][:4], p['box'][j][:4])]; r = RUN * off * (b[3] - b[1]) / (1 + 2 * REACH)      # the reach out of the larger box is larger too: together they are the way and the reach
        out.append((k, [b[0] - r, b[1] - r, b[2] + r, b[3] + r], at_far))
    return out


def from_reach(xy, box):
    """How far a place is from where the racket of this player gets; 0: in reach."""
    r = REACH * (box[3] - box[1]); dx, dy = max(box[0] - r - xy[0], xy[0] - box[2] - r, 0), max(box[1] - r - xy[1], xy[1] - box[3] - r, 0); return (dx * dx + dy * dy) ** 0.5


def in_reach(xy, box): return from_reach(xy, box) == 0


def way(a, b): return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def scale(tr, t, xy):
    """How large things are at a place: the height of the player who can reach it, or of the one whose feet are nearest to it in depth. Nobody seen: 288, which makes TRAVEL 0.04 of the 1080 lines of the picture."""
    who = people(tr, t) if tr else []; return min((not in_reach(xy, b), abs(b[3] - xy[1]), b[3] - b[1]) for _, b, _ in who)[2] if who else 288.0


class Flight(tuple):
    """(start, end, [(t, x, y), ...]). `cut`: the end of it that is only the place where balllink.py cut a longer path, 'start' or 'end'; '' for a flight that nobody cut."""
    cut = ''


def real_flights(flights, bfps, bt0, tr=None, doubts=False):
    """The real flights as [(start, end, [(t, x, y), ...])] (`Flight`), in the order of their start. doubts: also the short ones that begin or end at a far player: they can be a shot of that player."""
    out = []
    for f in flights or []:
        p = [(bt0 + float(q[0]) / bfps, float(q[1]), float(q[2])) for q in f.get('pts') or [] if len(q) >= 3]
        if len(p) < 2 or float(f.get('body') or 0) > BODY: continue
        far = way(p[0][1:], p[-1][1:]) if f.get('travel') is None else float(f['travel'])
        if far < TRAVEL * scale(tr, *(lambda t, *xy: (t, xy))(*p[0])): continue
        if p[-1][0] - p[0][0] >= SHORT - 1e-6 or (doubts and any(at_far and in_reach(q[1:], b) for q in (p[0], p[-1]) for _, b, at_far in people(tr, q[0]))): out.append(Flight((p[0][0], p[-1][0], p))); out[-1].cut = f.get('cut') or ''
    return sorted(out)


def speed(p, last):
    """How the ball moves at the last or the first place of a flight: (x, y) in pixels a second, over 0.2 s."""
    q = p[-1] if last else p[0]; o = [x for x in p if abs(x[0] - q[0]) <= 0.2 + 1e-6]
    o = (o[0] if len(o) > 1 else p[-2]) if last else (o[-1] if len(o) > 1 else p[1]); dt = (o[0] - q[0]) or 1.0
    return (o[1] - q[1]) / dt, (o[2] - q[2]) / dt


def turned(a, b):
    """Whether the ball turned or was slowed down between two flights (the floor, the glass), so that they are not one flight that the camera lost for a moment."""
    u, v = speed(a[2], True), speed(b[2], False); return way(u, v) > TURN * way(u, (0, 0))


def only_a_cut(a, b):
    """Whether the ball seems to turn between two flights at a place where balllink.py cut a path: that place is a choice of the cut and no sign of a hit, also when the other half is gone."""
    return getattr(a, 'cut', '') == 'end' or getattr(b, 'cut', '') == 'start'


def clear_dropout(tr, a, b, u):
    """Whether a sound at u inside a short dropout [a[1], b[0]] (<= REST) cannot be a shot by any player."""
    gap = b[0] - a[1]
    if not (a[1] < u < b[0] and gap <= REST): return False
    who = people(tr, u)
    if sum(far for _, _, far in who) < 2: return False
    w = (u - a[1]) / gap; p0, p1 = a[2][-1][1:], b[2][0][1:]
    mid = (p0[0] + w * (p1[0] - p0[0]), p0[1] + w * (p1[1] - p0[1]))
    va, vb = max(1.0, way(speed(a[2], True), (0, 0))), max(1.0, way(speed(b[2], False), (0, 0)))
    return not any(in_reach(mid, box) or in_reach(p0, box) or in_reach(p1, box) or gap >= from_reach(p0, box) / va + from_reach(p1, box) / vb for _, box, _ in who)


def could_hit(tr, a, b, until):
    """Whether a far player can have hit the ball between the flight `a` and the next one `b` (None: none until `until`) while it was out of sight: it needs the time to get into reach, and from there to where it is seen again."""
    t, *xy = a[2][-1]; g = (b[0] if b else until) - t
    if g >= UNSEEN: return True
    far = [box for _, box, at_far in people(tr, t) if at_far]; fast = lambda p, last: max(1.0, way(speed(p, last), (0, 0)))
    if len(far) < 2: return g >= SAME
    return any(g >= from_reach(xy, box) / fast(a[2], True) + (from_reach(b[2][0][1:], box) / fast(b[2], False) if b else 0) for box in far)


def wrist_near(tr, k, t, xy, h):
    """Whether player k has a visible wrist within HAND * h of xy in the 0.1 s around t."""
    p = next((q for j, q, _ in rows_of(tr) if j == k), None) or {}; F = p.get('f') or []; kp = p.get('kp') or []
    return any(abs(F[i] / tr['fps'] + tr['t0'] - t) <= 0.1 and len(kp[i]) > w and kp[i][w][2] > 0.3 and way(kp[i][w][:2], xy) <= HAND * h
               for i in range(min(len(F), len(kp))) for w in (9, 10))


def swings_at(tr, who, t, xy, h):
    """Whether the faster hand of the player swings, and is at the ball in the 0.1 s around t."""
    p = tr['players'].get(str(who)) or {}; F = p.get('f') or []; kp = p.get('kp') or []; best = (0.0, False)
    for w in (9, 10):
        q = [(F[i] / tr['fps'] + tr['t0'], kp[i][w][0], kp[i][w][1]) for i in range(min(len(F), len(kp))) if len(kp[i]) > w and kp[i][w][2] > 0.3 and abs(F[i] / tr['fps'] + tr['t0'] - t) <= 0.2]
        if len(q) >= 2: best = max(best, (max(way(u[1:], v[1:]) / max(v[0] - u[0], 1e-6) for u, v in zip(q, q[1:])), any(abs(u[0] - t) <= 0.1 and way(u[1:], xy) <= HAND * h for u in q)))
    return best[0] >= SWING * h and best[1]


def hand_at_ball(tr, k, t, xy, h):
    """Whether a hand of player k (named or unlabelled) swings at the ball at t: from one pose to the next it moves with SWING or more, and one of the two is within HAND * h of xy
    and CONTACT of t. A pose that shows no hand proves nothing. Pure."""
    p = next((q for j, q, _ in rows_of(tr) if j == k), None) or {}
    F = p.get('f') or []; kp = p.get('kp') or []; at = lambda u: abs(u[0] - t) <= CONTACT + 1e-6 and way(u[1:], xy) <= HAND * h
    for w in (9, 10):
        q = [(F[i] / tr['fps'] + tr['t0'], kp[i][w][0], kp[i][w][1])
             for i in range(min(len(F), len(kp)))
             if len(kp[i]) > w and kp[i][w][2] > 0.3 and abs(F[i] / tr['fps'] + tr['t0'] - t) <= 0.2]
        if any((at(u) or at(v)) and way(u[1:], v[1:]) >= SWING * max(h, 1.0) * (v[0] - u[0]) for u, v in zip(q, q[1:])): return True
    return False


def struck(tr, who, t, xy, out, net, apex=False):
    """'' when the turn of the ball at a near player is a racket, or why it can be the floor beside the player. out: the flight that leaves; net: the line of the net's foot in the picture."""
    box = next((b for k, b, _ in people(tr, t) if k == who), None)
    if box is None: return 'the tracker does not see the player at the shot'
    h = box[3] - box[1]; low = xy[1] > box[1] + LOW * h; hand = swings_at(tr, who, t, xy, h); there = out[2][-1][2] <= net and not apex
    if not there and out[2][-1][2] >= xy[1]: return 'the ball does not go to the other end'
    if not there and (low or not hand): return 'the ball turns beside the player and is not seen to go over the net: it can be the floor'
    if not hand: return 'no hand swings at the ball: it can be the floor'
    if apex: return 'the ball turns downward above the net line with no bounce sound: it may not have crossed the net'
    return ''


def last_shot(tr, flights, bfps, bt0, hit, sounds, serve, dead, end, net_y=None):
    """hit(t) -> (the near player at whom the ball turns at t, the moment), or (None or -1, None). sounds: the times of the clicks. net_y: the foot of the net in the
    picture; None: in the middle between the feet of the two ends. -> ({'who', 't', 'until': the end of what a replay should show}, '') or (None, why)."""
    fl = real_flights(flights, bfps, bt0, tr)
    if not fl: return None, 'the ball is not seen'
    turns = sorted(x for a, b, p in real_flights(flights, bfps, bt0, tr, doubts=True) for x in ((a, p[0][1:]), (b, p[-1][1:])))
    at = lambda t: min(((abs(q[0] - t), q[1:]) for _, _, p in fl for q in p), default=(9, None))
    say = lambda t: f'{t - serve:.1f} s after the serve'

    def other_cause(t, xy):
        """Why the moment t, with the ball at xy, may be a hit all the same, or ''."""
        who = people(tr, t)
        if any(in_reach(xy, b) for _, b, _ in who): return f'{say(t)} the ball is at a player, and it is not proven who hits it'
        return '' if sum(far for _, _, far in who) >= 2 else f'{say(t)} the ball turns, and not both players of the far end are seen'

    moments = sorted([(t, None) for t in sounds if serve + 0.8 <= t <= dead + 0.25] + [(t, xy) for t, xy in turns if serve + 0.8 <= t <= dead + 0.25], key=lambda m: m[0])
    shot, held, unseen = None, None, []
    for t, xy in reversed(moments):
        who, t_hit = hit(t)
        if who is not None and who >= 0: shot = (int(who), float(t_hit if t_hit is not None else t)); break
        if xy is None:
            off, xy = at(t)
            if off > AT: unseen.append(t); continue
        why = other_cause(t, xy); who_t = people(tr, t)
        if why and not held and any(not at_far and in_reach(xy, b) for _, b, at_far in who_t) and not any(at_far and in_reach(xy, b) for _, b, at_far in who_t): held = (t, why); continue      # only the near end can reach it: is it the end of the shot itself?
        if why: return None, why
    if not shot: return None, 'no shot of a near player is proven'
    who, t = shot; _, xy = at(t)
    if any(k != who and (from_reach(xy, b) <= (PARTNER - REACH) * (b[3] - b[1]) or wrist_near(tr, k, t, xy, b[3] - b[1])) for k, b, _ in people(tr, t)):      # a little more than the reach: the pose can have lost the hand that hits
        return None, f'{say(t)} two players can reach the ball'
    out = [f for f in fl if -0.1 <= f[0] - t <= SAME and f[1] > t + AT]
    if not out: return None, f'the ball is not seen to leave the racket {say(t)}'
    if held and held[0] != min(out)[1]: return None, held[1]
    if net_y is None: feet = [[b[3] for _, b, at_far in people(tr, t) if at_far == e] for e in (True, False)]; net_y = (max(feet[0]) + max(feet[1])) / 2 if all(feet) else 0.0
    if held and min(out)[2][-1][2] <= net_y and sum(far for _, _, far in people(tr, held[0])) < 2: return None, held[1]
    line = [f for f in fl if f[0] >= min(out)[0]]
    nxt = line[1] if len(line) > 1 and line[1][0] - line[0][1] <= REST else None
    apex = bool(nxt and len(line) == 2 and speed(nxt[2], False)[1] > 0 and not any(abs(s - line[0][1]) <= AT for s in sounds))
    why = struck(tr, who, t, xy, min(out), net_y, apex)
    if why: return None, f'{say(t)} {why}'
    bounces = 0; dead_at = None
    for f, g in zip(line, [*line[1:], None]):
        if could_hit(tr, f, g if g and g[0] < dead else None, dead): return None, f'the ball is out of sight from {say(f[1])}, and somebody else can have hit it'
        if g and g[0] - f[1] <= REST and f[2][-1][2] <= net_y and turned(f, g) and speed(f[2], True)[1] > 0 > speed(g[2], False)[1]:
            bounces += 1      # it comes down and goes up: the floor. The glass, the tape of the net and the top of an arc turn a ball in another way
            if bounces == 2: dead_at = g[0]; break      # a second far bounce out of reach ends the point. Out at the top of the picture proves nothing: it comes back
    for u in unseen:
        if u <= t or (dead_at is not None and u >= dead_at): continue
        if any(clear_dropout(tr, f, g, u) for f, g in zip(line, line[1:])): continue
        return None, f'a sound {say(u)} can be a shot, and the ball is not seen then'
    for x, xy in turns:
        if not dead + 0.25 < x <= min(end, dead + AFTER) or not any(in_reach(xy, b) for _, b, _ in people(tr, x)): continue
        first = next((i for i in range(len(line) - 1, 0, -1) if line[i][0] <= x and line[i][0] - line[i - 1][1] >= REST), None)      # the flight with which the ball began to move again
        still = False
        if first is not None and line[first][0] > dead:      # it lay still: it starts where it was, out of reach, and nobody can have hit it in a short pause
            f, g = line[first - 1], line[first]; a, b = f[2][-1][1:], g[2][0][1:]
            still = way(a, b) <= scale(tr, g[0], b) and not any(in_reach(b, q) for _, q, _ in people(tr, g[0])) and not (g[0] - f[1] < UNSEEN and could_hit(tr, f, g, x))
        if not still: return None, f'the ball is at a player again {say(x)}: the point may go on'
    return {'who': who, 't': round(t, 2), 'until': round(min(end, min(out)[1] + SETTLE), 2)}, ''


def ball_seen_share(flights, a, b, bfps, bt0):
    """Share of frames in [a, b] where an observed ball point is present in `flights` (already filtered by `real_flights`).
    Uses distinct frame indices at `bfps` so overlapping flights never exceed 1.0 and every frame rate behaves identically. Pure."""
    dur = float(b) - float(a)
    if dur <= 0 or not bfps or float(bfps) <= 0: return 0.0
    bfps_f = float(bfps); bt0_f = float(bt0); eps = 0.5 / bfps_f
    n_f = max(1, int(round(dur * bfps_f)))
    seen = {int(round((q[0] - bt0_f) * bfps_f)) for _, _, pts in flights for q in pts if a - eps <= q[0] <= b + eps}
    return min(1.0, len(seen) / float(n_f))


def ball_hits(tr, rally_fl, sounds=None):
    """Seen hits in `rally_fl`: [(t_hit, out_idx), ...] in time order. Uses the same tracked-ball & box/wrist evidence
    as `last_shot`, without naming who.

    - Direct turn (`gap <= REST`, `turned`): ball turns at a player's box or wrist (`in_reach` or `wrist_near`), leaves
      with real shot speed (`>= BALL_HIT_SPEED * h`, not a gravity apex or dead dribble), and a hand swings at it
      (`hand_at_ball`): beside a player who stands, the floor and the glass turn the ball too, and they click. Where the
      pose shows no hand there is no proof, whatever is heard and however fast the ball leaves (README.md).
    - Short smash occlusion (`REST < gap <= UNSEEN`, `turned`): incoming flight ends at a player whose hand swings at it, and
      the outgoing flight reverses direction (`u·v < 0`) with either a click at contact or a fast launch (`>= BALL_SMASH_SPEED * scale`).
    - Never at the place where a path was only cut (`only_a_cut`): two halves meet there though nothing may have happened to the ball.
    Pure."""
    if not tr or len(rally_fl) < 2: return []
    snd = list(sounds or [])
    out = []
    for i in range(1, len(rally_fl)):
        prv, cur = rally_fl[i - 1], rally_fl[i]
        gap = cur[0] - prv[1]
        if gap > UNSEEN + 1e-6 or only_a_cut(prv, cur) or not turned(prv, cur): continue
        if cur[1] - cur[0] < SHORT - 1e-6: continue
        u = speed(prv[2], True); v = speed(cur[2], False)
        sv = way(v, (0, 0))
        if gap <= REST + 1e-6:
            t_hit, xy = cur[0], cur[2][0][1:]
            who_at = [(k, bx) for k, bx, _ in people(tr, t_hit)
                      if in_reach(xy, bx) or wrist_near(tr, k, t_hit, xy, bx[3] - bx[1])]
            if not who_at and gap > 0:
                t_hit, xy = prv[1], prv[2][-1][1:]
                who_at = [(k, bx) for k, bx, _ in people(tr, t_hit)
                          if in_reach(xy, bx) or wrist_near(tr, k, t_hit, xy, bx[3] - bx[1])]
            if not who_at: continue
            h_ref = min(bx[3] - bx[1] for _, bx in who_at)
            if sv < BALL_HIT_SPEED * max(h_ref, 1.0): continue
            if not any(hand_at_ball(tr, k, t_hit, xy, bx[3] - bx[1]) for k, bx in who_at): continue
            out.append((t_hit, i))
        else:
            t_hit, xy = prv[1], prv[2][-1][1:]
            who_at = [(k, bx) for k, bx, _ in people(tr, t_hit)
                      if in_reach(xy, bx) or wrist_near(tr, k, t_hit, xy, bx[3] - bx[1])]
            if not who_at: continue
            if u[0] * v[0] + u[1] * v[1] >= 0: continue
            if not any(hand_at_ball(tr, k, t_hit, xy, bx[3] - bx[1]) for k, bx in who_at): continue
            sc_out = scale(tr, cur[0], cur[2][0][1:])
            if not (any(abs(s - t_hit) <= AT for s in snd) or sv >= BALL_SMASH_SPEED * max(sc_out, 1.0)): continue
            out.append((t_hit, i))
    return out


def ball_replay(tr, flights, bfps, bt0, serve, dead, start, end, sounds=None):
    """A slow replay span on the ball alone, used only when `last_shot` proves no hitter. Names nobody.

    It shows the end of the rally. When the ball is seen up to the dead ball (`BALL_DEAD_TOL`), it ends there, plus `SETTLE`
    ('ends': 'dead ball'); when not, where the last seen flight ends ('ends': 'ball lost'). Every ball replay shows a
    shot: a tracked turn of the ball at a player's box or wrist (`ball_hits`), not longer than `BALL_MAX_SPAN` before the
    dead ball. The start goes by the end: at most `BALL_MAX_SPAN` before it, and it cuts no shot: it is `BALL_HIT_LEAD`
    or more before each shot (the swing), or `BALL_AFTER` or more after it. ->
    `({'on': 'ball', 't0', 't1', 'seen', 'hit': the last shot, 'ends', 'start_room': [from, to], where the start may go}, '')`
    or `(None, why)`. Pure, stdlib only."""
    fl = real_flights(flights, bfps, bt0, tr); no_shot = 'no shot is seen at the end of the rally'
    if not fl: return None, 'the ball is not seen'
    rally_fl = [f for f in fl if f[0] <= dead + BALL_DEAD_TOL and f[1] >= serve]
    if not rally_fl: return None, 'the ball is not seen in the rally'
    last = max(f[1] for f in rally_fl)
    if dead - last > BALL_MIN_SPAN: return None, f'the ball is not seen in the last {dead - last:.1f} s of the rally'
    hits = [t for t, _ in ball_hits(tr, rally_fl, sounds=sounds)]
    if not hits: return None, no_shot
    ends = 'dead ball' if last >= dead - BALL_DEAD_TOL - 1e-6 else 'ball lost'; stop = float(dead) if ends == 'dead ball' else last
    if end < stop - 0.005: return None, 'the clip ends before the end of the rally'
    b = round(min(float(end), stop + SETTLE) if ends == 'dead ball' else stop, 2); floor_a = max(float(start), float(serve))
    shot = max((t for t in hits if t <= b), default=None)
    if shot is None or dead - shot > BALL_MAX_SPAN + 1e-6 or b - shot < BALL_AFTER - 1e-6: return None, no_shot
    if b - floor_a < BALL_MIN_SPAN - 1e-6: return None, f'the rally end is too short for a replay ({max(0.0, b - floor_a):.2f} s, need {BALL_MIN_SPAN:.1f} s)'
    lo_a, hi_a = max(floor_a, round(b - BALL_MAX_SPAN, 2)), min(round(b - BALL_MIN_SPAN, 2), round(shot - BALL_HIT_LEAD, 2))
    cand_as = {round(hi_a, 2), *(round(f[0], 2) for f in rally_fl), *(round(t - BALL_HIT_LEAD, 2) for t in hits), *(round(t + BALL_AFTER, 2) for t in hits)}
    if any(f[0] <= lo_a + 1e-6 and f[1] > lo_a + 1e-6 for f in rally_fl): cand_as.add(round(lo_a, 2))
    cand_as = [a for a in cand_as if lo_a - 1e-6 <= a <= hi_a + 1e-6 and not any(t - BALL_HIT_LEAD + 0.006 < a < t + BALL_AFTER - 0.006 for t in hits)]      # 0.006: the two decimals
    if not cand_as: return None, 'no start before the last shot shows each shot whole' if hi_a >= lo_a - 1e-6 else no_shot
    share, _, a = max((round(ball_seen_share(rally_fl, a, b, bfps, bt0), 3), round(b - a, 2), a) for a in cand_as)
    if share < BALL_MIN_SHARE - 1e-9: return None, f'the ball is seen in only {share:.0%} of the end of the rally (need {BALL_MIN_SHARE:.0%})'
    room = [max([lo_a] + [round(t + BALL_AFTER, 2) for t in hits if t < a]), min([hi_a] + [round(t - BALL_HIT_LEAD, 2) for t in hits if t > a])]
    return {'on': 'ball', 't0': a, 't1': b, 'seen': share, 'hit': round(shot, 2), 'ends': ends, 'start_room': room}, ''
