"""rally_times.py: the serve that counts, and the moment when the ball is dead, from what the ball touched (point_finder.py --times). Standard library only.

The finder knows when players move and when it sounds like play. That is not when the rally is on: a first serve that did not count, a ball that is handed over and the talk after a point look the same to it.
Here the ball says it. ball_exact.py reads the seconds around the found start and the found end, and `runs` puts what the ball touched into stretches of play by the rules of the game:
  - a serve is hit low, behind the service line, and lands in the box across; the ball was not in play before it (`serve_of`, `runs`, `busy`, `bounced`). It is the last ball that the server drops before one goes over the net;
  - the ball is dead at its second bounce on one half, at a bounce on the half of the player who hit it, at the fence on the fly, and in a hand (`follows`, `chains`).
A time when the ball may have been dead, but nobody can say, is a doubt, and a rally with a doubt long before its end has no sure end. Where the ball was out of sight for so long that a new point can have begun, nobody knows that it is one rally (`hole`, `two`).
`begin` and `finish` say a time only when these rules prove it, else why not: the time of the finder then stays.
The rules are standard library only. The film is read by processes of this file (`Clock`), each with one rally, or one pause between two found parts of a rally (`Pauses`): they need numpy, OpenCV and ffmpeg, as ball_joins.Ball."""
import json, os, signal, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
from ball_joins import BACK, CONF_MIN, COURT, DROP, FLIGHT, MISSED, NET, NET_ERROR, OUTSIDE, SERVE_Z, UNSEEN, UP, a_serve, flew_in, flying, longest, near, on_court
from point_finder_rules import fits, score

BOX = 6.95                    # m from the net to the service line
MIDDLE = 0.7                  # m: a server who stands at the middle can hit the ball this far across it
DEEP = 2.6                    # m from the back glass: where a server usually hits the ball, when the hit itself was not seen
SLOWS = 1.1                   # a serve flies this much faster on its way than when it lands
FLIES = 1.5                   # s from the hit of a serve to its bounce, at most (they were 0.9 to 1.3): the time of a serve that is only reckoned back from a slower bounce would be wrong by a second
RETURNED = 3.0                # s from the hit of a serve to the return, at most, when its bounce was not seen: that bounce, and the time that a ball stays up after it, with the glass
OVER = 2.0                    # m/s towards the back glass of the half where it lands: the ball came over the net
OFF_NET = 1.0                 # m/s back to the hitter: the ball came off the net. One that falls over it goes on
SLOW = 5.0                    # m/s along the court: a ball that comes over the net is faster than one that the server drops as he walks
FAST = 7.0                    # m/s towards the back glass: a serve lands at 10 or more. What the server drops does not move, but at the far end it is read with up to 5
DROPS, REACH = 1.0, 1.0       # s, m: from the bounce of that ball to the hit, at most. The place of a bounce is known to 0.2 m, that of a far hit to a metre or two
FALLS = 16.0                  # m/s: no ball comes down faster than from 13 m up
KNOWN = 1.0                   # m along the court: the place of a bounce is known to 0.2 m. One that is known worse, and did not come over the net, is where the ball went out of sight, such as a lob over the edge of the picture
BESIDE = 1.0, 2               # m, tenths of a second: the server has the ball with him before he hits it. One that was seen to fly further away than this, for so long, was in play
HOLD = 0.3                    # s in a hand: less can be a ball that passes a hand
IN_HAND = 0.5                 # s after its last bounce, at most, that a ball which is next seen in a hand was dead
NOT_HIT, NEXT = 'dead: nobody hits it after its bounce', 0.5      # s after that bounce: the second one was not seen, and it comes within a second or so
SILENT = 4.5                  # s without a touch after a bounce: it was not hit
QUIET = 2.5                   # s without a touch before a serve: the ball was not in play
LONGEST = FLIGHT + MISSED      # s between two touches of a ball in play, at most: a lob, and one touch that was not seen. What lies between two touches that are further apart was not seen as play
AGAIN = 3                     # shots over the net after a time in which a touch was missed: so many prove that it was still play
HOLE = 2 * FLIGHT             # s: so far apart they can be of one rally still when the ball itself is seen between them, never away for longer than UNSEEN. Else a point can have ended there, and a new one begun
SOON = 1.0                    # s: an end that is wrong by less than this is right
G = 9.81


def over(c): return bool(c.get('v_in')) and (c['v_in'][1] if not near(c) else -c['v_in'][1]) > OVER


def holds(seen):
    """The times in which the ball is in a hand: [[from, to]]."""
    out = []
    for t in sorted(f['t'] for f in seen['frames'] if f.get('how') == 'held'):
        if out and t - out[-1][1] < .3: out[-1][1] = t
        else: out.append([t, t])
    return [q for q in out if q[1] - q[0] >= HOLD]


def in_hand(H, p, until=1e9):
    """When the ball is taken in a hand after the touch p and before until, or None. Only soon after a bounce: after a hit, or much later, the hand can be of a player who carries another ball while the one in play is out of sight."""
    return next((a for a, _ in H if p['t'] < a < min(until, p['t'] + QUIET)), None) if p['kind'] == 'floor' else None


def follows(p, c):
    """The touch c after the touch p (floor or racket) of a ball in play -> 'on', or why the ball is dead at c ('dead: ...') or was dead before it (NOT_HIT), or 'lost': what happened between them was not seen, and nobody can say."""
    gap = c['t'] - p['t']; lost = 'lost' if over(c) or p['kind'] == 'racket' else NOT_HIT      # a ball that bounced and does not come over the net again was not hit
    if gap > LONGEST: return lost
    if c['kind'] == 'fence': return 'on' if p['kind'] != 'racket' else 'dead: into the fence on the fly'
    if near(p) == near(c):
        if p['kind'] == 'racket' and c['kind'] == 'floor': return 'on' if over(c) and gap > .7 else 'dead: a hit into the own half' if gap <= FLIGHT else 'lost'
        if p['kind'] == c['kind'] == 'floor':
            fall = 2 * p['v_out'][2] / G if p.get('v_out') else 1.0
            return 'on' if over(c) and gap > max(1.2, 1.4 * fall + .2) else 'dead: a second bounce' if gap <= UP else lost
        if p['kind'] == 'floor': return 'on' if gap <= UP else lost
        return 'on' if over(c) or gap < .6 else 'lost'
    if p['kind'] == c['kind'] == 'floor' and abs(p['P'][1] - c['P'][1]) < NET_ERROR and not over(c): return 'dead: a second bounce'
    if turned(p, c): return 'dead: a hit into the own half'
    if p['kind'] == 'racket' and c['kind'] == 'floor' and gap <= FLIGHT and abs(c['P'][1] - NET) < NET_ERROR and c.get('v_in') and (c['v_in'][1] if near(c) else -c['v_in'][1]) > OFF_NET: return 'dead: a hit into the own half'      # it falls at the line of the net, and moves back to the one who hit it
    return 'on' if gap <= longest(p, c) and (over(c) or not c.get('v_in')) else lost


def turned(p, c):
    """Did the ball come from the touch p on the other half, and does it move back to the net when it falls at c? Then somebody hit it into his own half, or it came off the glass: out, or after a bounce that was not seen. It is dead at c at the latest. What a server drops is slower than FAST."""
    return c['kind'] == 'floor' and near(p) != near(c) and bool(c.get('v_in')) and (c['v_in'][1] if near(c) else -c['v_in'][1]) > FAST


def sure(c):
    """A touch that counts: on this court, a bounce at a place that is known, and with a speed that a ball can have. Across the court the place of a bounce is always known well, or it is of another court; along it, one that comes over the net is known to OUTSIDE at worst."""
    x, y = (c.get('err_m') or (0, 0))[:2]
    return c.get('conf', 0.0) >= CONF_MIN and (c['kind'] == 'fence' or c['kind'] in ('floor', 'racket') and on_court(c)) and not (c['kind'] == 'floor' and (c.get('v_in') and -c['v_in'][2] > FALLS or x > KNOWN or y > (OUTSIDE[1] if over(c) else KNOWN)))


def off_net(p, c):
    """A hit, and a bounce on the same half that moves to its back glass: sent back from the other half, or it came off the net? In less time than BACK nobody knows."""
    return p['kind'] == 'racket' and c['kind'] == 'floor' and near(p) == near(c) and c['t'] - p['t'] < BACK[0]


def on_the_fly(p, g):
    """A hit, and then the glass of the other half: the ball was out, or its bounce was not seen. Nobody knows."""
    return p['kind'] == 'racket' and g['kind'] == 'glass' and near(p) != near(g) and g['t'] - p['t'] <= LONGEST


def let_fall(b, c):
    """Is b the bounce of a ball that the server drops, and c his hit? Slow by its speed or by its way: one of the two can be misread. (ball_joins.a_serve asks for more, and proves it alone.)"""
    return b is not None and b['kind'] == 'floor' and c['kind'] == 'racket' and near(b) == near(c) and 0 < c['t'] - b['t'] < DROPS and min(abs((b.get('v_in') or (0, 0))[1]), abs(c['P'][1] - b['P'][1]) / (c['t'] - b['t'])) < SLOW


def dropped(b):
    """Can b be the bounce of a ball that the server lets fall, by its speed? One that comes over the net, or from high up, is the serve or a shot of the other side, and the hit after it is a return."""
    v = b.get('v_in') or (0, 0, 0); return not b.get('flew') and (-v[1] if near(b) else v[1]) < FAST and v[2] > -DROP


def chains(seen, until=None):
    """The touches, cut into stretches that follow from one another: [{'touch': [...], 'end': (time, why) or None, 'drop': the server dropped the ball before its first touch, 'before': the touch before it or None, 'doubt': the times when the ball may have been dead, but nobody can say}]. A stretch ends when the ball is dead, in a hand, lost from sight, or served. until: the end of the time that was read."""
    H = holds(seen); out = []; last = None
    for c in sorted((c for c in seen['contacts'] if sure(c) or c['kind'] == 'glass' and c.get('conf', 0.0) >= CONF_MIN), key=lambda c: c['t']):
        cur = out[-1] if out and out[-1]['end'] is None else None
        if c['kind'] == 'glass':
            if cur and on_the_fly(last, c): cur['doubt'].append(c['t'])
            continue
        if c['kind'] == 'floor' and flew_in(seen, last, c): c = dict(c, flew=True)
        drop = a_serve(last, c) and dropped(last); last, p = c, last; new = lambda: out.append(dict(touch=[c], end=None, drop=drop, before=p, doubt=[]))
        if cur is None:
            if c['kind'] != 'fence': new()
            continue
        h = in_hand(H, p, c['t']); said = (NOT_HIT if p['kind'] == 'floor' else 'lost') if drop else follows(p, c)
        if h is not None and said == 'on' and c['t'] - p['t'] <= UP: cur['doubt'].append(h); h = None      # the bounce, and then the hit: the hand between them can hold a second ball
        elif h is not None: said = 'dead: in a hand'
        if said.startswith('dead') and h is None and said != NOT_HIT: cur['end'] = c['t'], said[6:]; cur['touch'].append(c)      # this touch is the end of it, and begins nothing
        elif said == 'on':
            if c['kind'] != 'fence': cur['touch'].append(c); cur['doubt'] += [c['t']] * off_net(p, c)      # off the floor and onto the fence: the ball is in play as after the bounce
            else: last = p
        else:
            cur['end'] = (h, said[6:]) if h is not None else (p['t'] + NEXT, said[6:]) if said == NOT_HIT else (p['t'], said)
            if c['kind'] != 'fence': new()
    if out and out[-1]['end'] is None:
        last = out[-1]['touch'][-1]; h = in_hand(H, last)
        if h is not None: out[-1]['end'] = h, 'in a hand'
        elif last['kind'] == 'floor' and until is not None and until - last['t'] > SILENT: out[-1]['end'] = last['t'] + NEXT, NOT_HIT[6:]
    return out


def serve_of(ch):
    """Does this stretch begin with a serve? -> (its time, how that is known) or None. A serve is hit low behind the service line, and lands in the box across: over the net, and on the other side of the middle."""
    T, b = ch['touch'], ch['before']
    s = serve_of(dict(ch, touch=T[1:], before=T[0])) if len(T) > 1 and let_fall(T[0], T[1]) and dropped(T[0]) else None      # a serve that is hit back at once is no dropped ball: the hit is a return
    if s: return s
    c, n = T[0], T[1] if len(T) > 1 else None
    mid = COURT[0] / 2; box = lambda q: q['kind'] == 'floor' and abs(q['P'][1] - NET) <= BOX + .4; side = lambda x, y: x - mid if y > mid else mid - x      # side: how far x is on the same side of the middle as y
    if c['kind'] == 'racket':
        err = min((c.get('err_m') or (0, 0))[1], 1.5); deep = max(abs(c['P'][1] - NET), abs(b['P'][1] - NET) - REACH if let_fall(b, c) else 0)
        if c['P'][2] >= SERVE_Z or deep < BOX - .4 - err or n is None or near(n) == near(c): return None
        if n['t'] - c['t'] > (FLIES if n['kind'] == 'floor' else RETURNED): return serve_of(dict(touch=[n], before=c, drop=False)) if ch['drop'] else None      # the ball was still with the server: he took it again, and what he hit later was not seen
        return (c['t'], 'drop and hit') if ch['drop'] else (c['t'], 'hit and box') if box(n) and side(c['P'][0], n['P'][0]) < MIDDLE else None
    if c['kind'] == 'floor' and over(c) and box(c):
        vx, vy, vz = c['v_in']; fly = (abs(c['P'][1] - NET) + NET - DEEP) / (abs(vy) * SLOWS); x = c['P'][0] - vx * SLOWS * fly; z = -vz * fly - G / 2 * fly * fly
        if fly <= FLIES and side(x, c['P'][0]) < MIDDLE and -.5 <= x <= COURT[0] + .5 and -1.5 <= z <= 2.5: return c['t'] - fly, 'box'
    return None


def hole(seen, a, b):
    """Is the time between two touches so long that nobody can say whether they are of one rally?"""
    if b - a <= LONGEST: return False
    t = [a, *sorted(f['t'] for f in seen['frames'] if a < f['t'] < b and f.get('how') not in ('held', 'bridged') and f.get('conf', 0.0) >= CONF_MIN), b]; return b - a > HOLE or max(y - x for x, y in zip(t, t[1:])) > UNSEEN


def busy(seen, s, server):
    """Was the ball in play just before what looks like the serve s of the half `server` (is it the near one)? Then that hit is a return, or a later shot, and the serve before it was not seen: the ball touched the other half, or it was seen in flight and not with the server."""
    t = s[0]; at = next((c for c in seen['contacts'] if c['t'] == t), None) or max((f for f in seen['frames'] if 'u' in f and f['t'] < t), key=lambda f: f['t'], default=None)
    return any(0 < t - c['t'] < UNSEEN and near(c) != server for c in seen['contacts'] if c['kind'] in ('floor', 'racket') and sure(c)) or at is not None and flying(seen, dict(at, t=t), UNSEEN, BESIDE[0]) >= BESIDE[1]


def runs(seen, until=None, since=None):
    """The stretches of play, each from a serve or the first sight of the ball until it is dead: [{'serve': (time, how) or None, 'perhaps': what looks like its serve, but nobody saw what was before it, 'bounced': the ball was seen to bounce before its serve, as far as that can be asked, 'from', 'to', 'touch': its touches, 'halves': the halves from which it was sent over the net, in order,
    'doubt': as in `chains`, 'dead': (time, why) or None}]. Where the ball was only lost from sight the play goes on, if it was not for too long (`hole`). What looks like a serve is one only when the server is seen to drop the ball, or when the ball was not in play before it. since: the start of the time that was read."""
    out = []; quiet = False; was = None
    for ch in chains(seen, until):
        T = ch['touch']; s = serve_of(ch); perhaps = None
        if s and s[1] == 'box': T = [c for c in T if c['t'] > s[0]]
        if s and not ch['drop'] and busy(seen, s, near(T[0]) != (s[1] == 'box')): s = None
        if s and not (s[1] == 'drop and hit' or quiet or s[0] - (was['t'] if was else s[0] if since is None else since) > QUIET): s, perhaps = None, s
        cur = out[-1] if out and out[-1]['dead'] is None and not s and not hole(seen, was['t'], T[0]['t']) else None
        if cur is None: cur = dict(serve=s, perhaps=perhaps, bounced=bool(s) and bounced(ch, s), halves='', touch=[], doubt=[], dead=None); cur['from'] = s[0] if s else T[0]['t']; out.append(cur)
        elif near(was) != near(T[0]): cur['halves'] += 'n' if near(was) else 'f'
        cur['halves'] += ''.join('n' if near(a) else 'f' for a, b in zip(T, T[1:]) if near(a) != near(b)); cur['to'] = T[-1]['t']; was = T[-1]; cur['touch'] += T; cur['doubt'] += ch['doubt']
        if s and s[1] == 'box': cur['halves'] = ('f' if near(T[0]) else 'n') + cur['halves']      # the serve itself was not seen
        if len(cur['halves']) > 1: quiet = False
        if ch['end'] and ch['end'][1] != 'lost':
            t, why = ch['end']; t = min(t, was['t'] + IN_HAND) if why == 'in a hand' else t; cur['dead'] = t, why; quiet = True
    return out


def bounced(ch, s):
    """Was the ball seen to bounce slowly beside the server before the hit s of a serve? He must let it bounce. A return low into the box across looks like a serve too, and when the ball was not seen before it nothing else tells the two apart. Where only the bounce in the box was seen, nobody asks."""
    b, c = next(((b, c) for b, c in zip([ch['before'], *ch['touch']], ch['touch']) if c['t'] == s[0]), (None, None)); return s[1] != 'hit and box' or let_fall(b, c) and dropped(b)


def live(r): return len(r['halves']) > 1


def crosses(T): return sum(near(a) != near(b) for a, b in zip(T, T[1:]))


def missed(p, c):
    """How many shots over the net lie between two touches of a ball in play, at least, when none was seen."""
    return (p['kind'] == 'floor') + (near(p) == near(c)) if near(p) != near(c) or over(c) else 0


def breaks(T):
    """Where the play that these touches prove breaks off: [k], before the touch k. The ball was not seen as play for longer than LONGEST, or a touch was missed (nothing flies for longer than FLIGHT) and too little play follows, up to the next such time. The rally can have ended there: a dead ball is sent back, and once more, so only AGAIN shots after it are play."""
    gaps = [k for k in range(1, len(T)) if T[k]['t'] - T[k - 1]['t'] > FLIGHT]
    return [k for k, n in zip(gaps, [*gaps[1:], len(T)]) if T[k]['t'] - T[k - 1]['t'] > LONGEST or missed(T[k - 1], T[k]) + crosses(T[k:n]) < AGAIN]


def played(r):
    """The parts of a run in which the ball was seen in play: [(from, to)]. None goes over one of the `breaks`, and in each the ball goes over the net and comes back."""
    T = r['touch']; cut = [0, *breaks(T), len(T)]
    return [(T[a]['t'] if a else r['from'], T[b - 1]['t']) for a, b in zip(cut, cut[1:]) if crosses(T[a:b]) + (a == 0 and bool(r['serve']) and r['serve'][1] == 'box') > 1]


TWO, UNSEEN_END = 'two rallies were found as one', 'nobody saw the ball in play just before it'
FENCE, OWN = 'into the fence on the fly', 'a hit into the own half'


def two(R, e):
    """Do these runs hold the start of one more rally, before the end e that was found: its serve, or play again so long after the ball was dead that its serve was not seen?"""
    L = [r for r in R if live(r)]
    return any(q['from'] < e - QUIET and (q['serve'] or p['dead'] and q['from'] - p['dead'][0] > LONGEST) for p, q in zip(L, L[1:]))


def played_on(r, q, why):
    """Can the run q be the end of the rally r, which seemed dead before it? The bounce before the fence is easy to miss, and then a hit on that side sends the ball over the net. And where the ball comes to the other side in the time of one flight, the bounce on the half of the hitter was none."""
    c = q['touch'][0]; last = r['touch'][-1]
    return why == FENCE and c['kind'] == 'racket' and bool(q['halves']) and c['t'] - last['t'] <= UP or why == OWN and near(c) != near(last) and over(c) and c['t'] - r['touch'][-2]['t'] <= LONGEST


def begin(R, s, e, lo, hi):
    """The start of the rally that was found from s to e, by the runs R of the time lo to hi -> (time or None, why, where to read more: 'before', 'after' or None).
    It is the serve of the first stretch in which the ball goes over the net and comes back, and that lasts until after s."""
    r = next((r for r in R if live(r) and (r['dead'] is None or r['dead'][0] > s)), None)
    if r is None: return None, 'no rally was seen', 'after' if hi < e else None
    if r['serve'] is None: return (None, 'nobody saw what was before its serve', 'before') if r['perhaps'] else (None, 'its serve was not seen', 'before' if r['from'] < lo + QUIET else None)
    if two(R[R.index(r):], e): return None, TWO, None
    if not r['bounced']: return None, 'nobody saw the ball bounce before its serve', 'before' if r['from'] < lo + DROPS else None
    return (*r['serve'], None)


def finish(R, s, e, lo, hi):
    """The end of the rally that was found from s to e, by the runs R of the time lo to hi (s: its start, when that is sure) -> as `begin`. It must agree with e, which was found by what the players do."""
    k = next((k for k, r in enumerate(R) if (live(r) or r['halves'] and r['from'] < lo + FLIGHT) and r['to'] > s), None)
    if k is None: return None, 'no rally was seen', 'before' if lo > s else None
    r = R[k]; more = [q for q in R[k + 1:] if live(q)]
    if r['dead'] is None: return None, 'the ball was lost from sight' if hi - r['to'] > FLIGHT else 'it is still in play', 'after' if r is R[-1] and hi < e + TOO_LATE + FLIGHT else None
    if more and not more[0]['serve']: return None, 'the ball is played on after it seemed dead', None
    if hi - r['dead'][0] < FLIGHT and not more: return None, 'nobody saw what came after it', 'after' if hi < e + TOO_LATE + FLIGHT else None
    if more and more[0]['from'] < e - QUIET: return None, TWO, None
    t, why = r['dead']; q = R[k + 1] if k + 1 < len(R) else None
    if any(t - x > SOON and crosses([c for c in r['touch'] if c['t'] >= x]) < 2 for x in r['doubt']): return None, 'it may have been dead before', None      # one shot over the net can be the dead ball that somebody sends back
    if q and not q['serve'] and played_on(r, q, why): return None, 'it may have been played on', None
    if t - e > TOO_LATE: return None, 'the players had stopped long before the ball was dead', None
    if why == NOT_HIT[6:] and e - t > SOONER: return None, 'nobody was seen to hit it, but the players play on', None
    return t, why, None


SOONER, TOO_LATE = 2.5, 4.0    # s: so much before the end that was found nobody hits the ball any more, at most (that no hit was seen is the weakest of the reasons), and so much after it the ball is dead at the latest: the players had stopped
BEFORE, AFTER, LATER = 4.0, 4.0, 3.5      # s that are read before the found start and the found end, after the start, and after the end
STEP, TURNS, SEAM = 5.0, 3, 2.0           # s that are read more at a time, how often for one end of a rally, and how much two reads share: a touch near the edge of a read can be missed, so each counts up to the middle of it


SAME = 0.12                               # s: two touches of one kind that are nearer than this are one touch


def beside(A, B):
    """What was seen before a seam and after it. A touch counts once, when both saw it and also when one read has it twice: the surest one stays."""
    out = [q for q in A + B if 'kind' not in q]
    for c in sorted((q for q in A + B if 'kind' in q), key=lambda q: -q.get('conf', 0.0)):
        if not any(o.get('kind') == c['kind'] and abs(o['t'] - c['t']) < SAME for o in out): out.append(c)
    return sorted(out, key=lambda q: q['t'])


def better(c, other):
    """The touch c, or the same one as another read saw it, when that read is surer of it: near the edge of a read the flight before or after a touch is cut off, and its place is known badly. Both reads choose the same one, so it is on one side of the seam."""
    return max([c, *(o for o in other if o['kind'] == c['kind'] and abs(o['t'] - c['t']) < SAME)], key=lambda o: (o.get('conf', 0.0), -o['t'])) if 'kind' in c else c


class Eye:
    """What the ball touched in the parts of one rally that were read. read(a, b) -> {'frames', 'contacts'} in film seconds. first, last: of the film."""

    def __init__(self, read, first=0.0, last=1e9): self.read, self.first, self.last, self.parts, self.seconds = read, first, last, [], 0.0

    def look(self, a, b):
        """Reads what of a to b was not read yet, and puts it to the parts that it comes near to -> (from, to, what was seen)."""
        a, b = max(a, self.first), min(b, self.last); have = sorted((p for p in self.parts if p[0] - STEP < b and p[1] + STEP > a), key=lambda p: p[0]); lo, hi = min([a, *(p[0] for p in have)]), max([b, *(p[1] for p in have)]); at, new = lo, dict(frames=[], contacts=[]); half = SEAM / 2
        for p in [*have, (hi, hi, None)]:
            since = -1e9
            if p[0] - at > .05:      # a flight needs its pictures: a read shares some with those beside it, and the seam is the middle of that
                x, y = max(self.first, at - SEAM * (at > lo)), min(self.last, p[0] + SEAM * (p[0] < hi)); got = self.read(x, y); self.seconds += y - x
                a_, b_ = at - half if at > lo else -1e9, p[0] + half if p[0] < hi else 1e9; since = b_ if p[2] else since; seen = {k: (new[k], got[k], p[2][k] if p[2] else []) for k in new}
                for k, (A, B, C) in seen.items(): new[k] = beside([q for q in (better(q, B) for q in A) if q['t'] < a_], [q for q in (better(q, A + C) for q in B) if a_ <= q['t'] < b_])
            if p[2]:
                for k in new: new[k] = beside(new[k], [q for q in (better(q, seen[k][1]) if since > 0 else q for q in p[2][k]) if q['t'] >= since])
            at = max(at, p[1])
        self.parts = [p for p in self.parts if p not in have] + [(lo, hi, new)]; return self.parts[-1]


def times(read, s, e, first=0.0, last=1e9):
    """The true start and end of the rally that was found from s to e -> {'serve_t', 'start': how it is known, or why it is not, 'start_sure', 'end_t', 'end', 'end_sure', 'whole': it is seen as one rally from the serve to the dead ball,
    'seen_s': so many seconds of it are surely play: all of it when it is whole; else, when its serve is sure, the one stretch that begins with that serve; else the longest stretch that was seen (`played`), but nothing that comes without a serve after the ball was dead or out of sight, 'read_s'}. What is not proved keeps the time that was found. The middle is read too: two sure ends can be of two rallies, and where an end is not sure only what was seen of the rally counts."""
    eye = Eye(read, first, last); found = s, e

    def ask(rule, a, b):
        for turn in range(TURNS + 1):
            part = eye.look(a, b); got = rule(runs(part[2], part[1], part[0]), s, e, part[0], part[1])
            if got[0] is not None or got[2] is None or got[2] == 'before' and part[0] <= first or got[2] == 'after' and part[1] >= last: break
            a, b = (part[0] - STEP, part[0]) if got[2] == 'before' else (part[1], part[1] + STEP)
        return got
    t, start, _ = ask(begin, s - BEFORE, s + AFTER); start_sure = t is not None
    if start_sure: s = t
    part = eye.parts[-1]; early = finish(runs(part[2], part[1], part[0]), s, e, part[0], part[1])[0] is not None      # dead already, near its start: then all of it is read, because the finder saw more of it
    d, end, _ = ask(finish, s if early else max(s, e - BEFORE), max(e, s + 1) + LATER); end_sure = d is not None and d > s
    part = eye.look(s, d if end_sure else max(e, s + 1)); R = runs(part[2], part[1], part[0])
    if start_sure:
        t, why, _ = begin(R, s - .1, e, part[0], part[1])
        if t is None or abs(t - s) > .1: start, start_sure = why if t is None else 'two reads of it do not agree', False
    if end_sure and any(r['dead'] and abs(r['dead'][0] - d) < .1 and breaks(r['touch']) for r in R): end, end_sure = UNSEEN_END, False      # the rally can have ended in that time, and somebody sent the dead ball back
    if two([r for r in R if r['to'] > s], e): start, start_sure, end, end_sure = TWO, False, TWO, False      # nobody knows which of the two is meant
    other = next((q for q, r in zip(R, R[1:]) if live(q) and q['to'] > s and end_sure and r['from'] < d), None)      # play before that end which it does not end: it can be of another rally, or the ball was dead before it
    if other: end, end_sure = 'the ball is played on after it seemed dead' if other['dead'] else 'the ball was lost from sight before it', False
    R = [r for p in eye.parts for r in runs(p[2], p[1], p[0])]
    if start_sure: mine = [q for r in R if r['serve'] for q in played(r)[:1] if q[0] == r['from']]
    else: L = [r for r in R if live(r) and r['to'] > s]; until = next((q['from'] for p, q in zip(L, L[1:]) if not q['serve']), 1e9); mine = [q for r in R for q in played(r) if q[0] < until]
    whole = start_sure and end_sure and any(r['serve'] and abs(r['from'] - s) < .1 and r['dead'] and abs(r['dead'][0] - d) < .1 and played(r) == [(r['from'], r['to'])] for r in R); a, b = s if start_sure else found[0], d if end_sure else found[1]
    return dict(serve_t=round(a, 2), start=start, start_sure=start_sure, end_t=round(b, 2), end=end, end_sure=end_sure, whole=whole, seen_s=round(b - a if whole else max([0.0, *(min(y, b) - max(x, a) for x, y in mine)]), 1), read_s=round(eye.seconds, 1))


# ---------------------------------------------------------------- which rallies, and what changes

LOOK_S, LOOK_SEEN = 10.0, 1.0 # s in the middle of a rally in which the colour of the ball is learned, and how long the ball must be seen for a colour, all pictures together
NO_BALL = 'no rally of this film shows the colour of the ball'
FAILED = 'the ball could not be read: '      # and why: this is an error, and the job says so. That a film does not show the colour is none


def to_ask(points, limit=None):
    """The rallies whose times are asked, in the order of the reel (`score`), also those that come into it only when the ball shows that they are one whole rally. No place for one that can never be in it. -> (those to ask, those over the limit)"""
    R = sorted((p for k, p in enumerate(points) if fits(points, k) is not False), key=lambda p: (-score(p), p['serve_t'])); n = len(R) if limit is None else limit; return R[:n], R[n:]


def to_learn(rallies):
    """Where the colour of the ball is learned: in the middle of each rally that is asked -> [(from, to)]. With a colour from a minute away the ball of a whole rally was not seen: the light changes, and the learned colour with it. A rally that does not show its own takes the nearest."""
    return [(max(p['serve_t'], m - LOOK_S / 2), min(p['end_t'], m + LOOK_S / 2)) for p in rallies for m in [(p['serve_t'] + p['end_t']) / 2]]


BACKWARDS = 'its end would be before its start'


def put(points, k, t):
    """The point k with the times t. A start that lies in the point before it, or an end in the next one, is not taken: then two finds are one rally, or one of them is wrong, and that is not for here. Nor are both, when the end would then be before the start."""
    p = points[k]; was, by = points[k - 1]['end_t'] if k else -1e9, points[k + 1]['serve_t'] if k + 1 < len(points) else 1e9; t = dict(t)
    for sure_, why, key, old, ok in (('start_sure', 'start', 'serve_t', p['serve_t'], t['serve_t'] > was), ('end_sure', 'end', 'end_t', p['end_t'], t['end_t'] < by)):
        if t[sure_] and not ok: t.update({sure_: False, why: 'it reaches into the point beside it', key: old, 'whole': False, 'seen_s': 0.0})
    if t['end_t'] <= t['serve_t']: t.update(serve_t=p['serve_t'], end_t=p['end_t'], start=BACKWARDS, end=BACKWARDS, start_sure=False, end_sure=False, whole=False, seen_s=0.0)
    a, b = t['serve_t'], t['end_t']; until = b if t['end_sure'] else p['serve_t'] + p['sure_s']
    out = {**p, 'serve_t': a, 'end_t': b, 'length_s': round(b - a, 1), 'sure_s': round(max(0.0, until - a), 1), 'found_s': [p['serve_t'], p['end_t']], 'found_sure_s': p['sure_s'], 'times': {q: t[q] for q in ('start', 'start_sure', 'end', 'end_sure', 'whole', 'seen_s')}}
    if out.get('first_serve_t', -1e9) >= a - 1: del out['first_serve_t']
    return out


def failed(c): return bool(c) and c.get('why', '').startswith(FAILED)


def corrected(points, clock, limit=None, early=None):
    """The points with the true times of the rallies that can come into the reel. clock.learn(spans) -> colours; clock.times(asks, colours, done): done(k, the answer) for each as it comes. limit: so many rallies at most, None: all.
    early(points, about): after each answer but the last. -> (points, {'limit', 'asked': [{'found_s', 'serve_t', 'end_t', 'start', 'end', 'start_sure', 'end_sure', 'read_s'}], 'over_limit': [[from, to]], 'no_colour': in so many rallies the read for the colour failed (only when one did)})"""
    ask, over_ = to_ask(points, limit); out, rows, bad = list(points), [], []; about = lambda: dict(limit=limit, asked=sorted(rows, key=lambda r: r['found_s']), over_limit=sorted([p['serve_t'], p['end_t']] for p in over_), **({'no_colour': len(bad)} if bad else {})); at = {id(p): k for k, p in enumerate(points)}

    def done(k, t):
        p = ask[k]; i = at[id(p)]; t = t if 'serve_t' in t else dict(serve_t=p['serve_t'], end_t=p['end_t'], start=t['why'], end=t['why'], start_sure=False, end_sure=False, whole=False, seen_s=0.0, read_s=t.get('read_s', 0.0))
        out[i] = put(points, i, t); rows.append(dict(found_s=out[i]['found_s'], serve_t=out[i]['serve_t'], end_t=out[i]['end_t'], **{q: out[i]['times'][q] for q in ('start', 'start_sure', 'end', 'end_sure')}, read_s=t['read_s']))
        if early and len(rows) < len(ask): early(list(out), about())
    if ask:
        learned = clock.learn(to_learn(ask)); colours = [c for c in learned if c and 'yuv' in c and c['seen_s'] >= LOOK_SEEN]; why = [c['why'] if failed(c) else NO_BALL for c in learned]; bad += filter(failed, learned)
        if colours: clock.times([dict(s=p['serve_t'], e=p['end_t']) for p in ask], colours, done)
        else: [done(k, dict(why=w)) for k, w in enumerate(why)]
    return out, about()


# ---------------------------------------------------------------- the processes that read

GRACE = 15.0                  # s that a process gets to give the lock of the film back
CAPS = 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'      # one core for each process: there are more rallies than cores


class Clock:
    """Reads the ball in processes of this file, `procs` at once, one rally each. job: what they need to read the film: film, court (its file), size, turned, wrap, t0, ffmpeg, threads, first and last (film seconds)."""

    def __init__(self, job, procs=1, say=None): self.job, self.procs, self.say = job, procs, say or (lambda *_: None); self.tool = [sys.executable, '-I', os.path.abspath(__file__)]

    def many(self, asks, done):
        """One process for each of `asks`, `procs` at once; done(k, its answer) as they come. What fails says why. Whatever ends this ends them too."""
        wait, on = list(range(len(asks))), {}
        try:
            while wait or on:
                while wait and len(on) < self.procs:
                    k = wait.pop(0); out = tempfile.TemporaryFile(); p = subprocess.Popen(self.tool, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, env={**os.environ, **{v: '1' for v in CAPS}}); on[k] = p, out
                    try: p.stdin.write((json.dumps({**self.job, **asks[k]}) + '\n').encode()); p.stdin.flush()
                    except BrokenPipeError: pass      # it has ended already: below
                for k, (p, out) in list(on.items()):
                    if p.poll() is None: continue
                    out.seek(0); said = out.read().decode(errors='replace').strip(); out.close(); p.stdin.close(); del on[k]
                    try: got = json.loads(said.splitlines()[-1]) if p.returncode == 0 else None
                    except (ValueError, IndexError): got = None
                    done(k, dict(why=FAILED + f'exit {p.returncode}: {said[-200:]}') if got is None else got['said'])
                time.sleep(.05)
        finally:
            for p, _ in on.values(): p.terminate()
            end = time.monotonic() + GRACE
            for p, out in on.values():
                try: p.wait(max(.1, end - time.monotonic()))
                except subprocess.TimeoutExpired: p.kill(); p.wait()
                p.stdin.close(); out.close()

    def learn(self, spans):
        """The colour of the ball in each of the spans, as ball_joins.Ball.colour says it: None where the film does not show it. Where the read failed: {'why'}."""
        got = {}; self.many([dict(what='colour', s=a, e=b) for a, b in spans], got.__setitem__); bad = [c['why'] for c in got.values() if failed(c)]
        self.say(f"the colour of the ball: seen in {sum(bool(c) and 'yuv' in c for c in got.values())} of {len(spans)} rallies" + (f", {len(bad)} could not be read, such as: {bad[0]}" if bad else '')); return [c for _, c in sorted(got.items())]

    def times(self, asks, colours, done):
        def told(k, t):
            q = asks[k]; self.say(f"the rally from {q['s']:.1f} to {q['e']:.1f} s: " + (t['why'] if 'why' in t else f"{t['serve_t']:.1f} ({t['start']}{'' if t['start_sure'] else ': not sure'}) to {t['end_t']:.1f} ({t['end']}{'' if t['end_sure'] else ': not sure'}), {t['read_s']:.0f} s read")); done(k, t)
        self.many([dict(q, what='times', colour=min(colours, key=lambda c: abs(c['t'] - (q['s'] + q['e']) / 2))) for q in asks], told)


class Pauses:
    """Is the ball in play in the pauses between the found parts of a rally (ball_joins.Ball)? Asked by the processes of a Clock, side by side, as point_finder_rules.one_rally wants it. A process gives its memory back when it ends: a pause of a 4K film needs up to 4.7 GB."""

    def __init__(self, clock): self.clock = clock

    def many(self, pauses, done):
        def told(k, t):
            said = (False, t['why']) if isinstance(t, dict) else tuple(t); a, b = pauses[k]; self.clock.say(f"the ball from {a:.1f} to {b:.1f} s: {said[1]}"); done(k, said)
        self.clock.many([dict(what='pause', s=a, e=b) for a, b in pauses], told)


BIG = 3840 * 2160            # pixels: of such a film one pause is read at a time, up to 4.7 GB at 60 pictures a second; of a smaller one more, by its pixels
BIG_MOST = 8                 # pauses of such a film: about an hour, at 450 s each


def at_once(info, procs):
    """How many pauses of a film are read at once by a machine that reads `procs` rallies at once. The rallies are read small, the pauses in full (ball_joins.Ball.cut).
    info: what `probe` said of the film. None, in a file of an older version: then the film counts as a 4K film."""
    return max(1, min(procs, BIG // (info['w'] * info['h']))) if info else 1


def most(info, limit):
    """How many pauses are asked about at most: limit (None: all). When a film is so large that one pause is read at a time (`at_once`), BIG_MOST at the most, also when no limit is given. It hangs on the film and on no computer, so each one asks the same."""
    if info and at_once(info, 2) > 1: return limit
    return BIG_MOST if limit is None else min(limit, BIG_MOST)


def main():
    """One question, a line on standard input, and its answer as the last line of standard output. It ends when the one who asked is gone (his end of the pipe closes) and on SIGTERM, and gives the lock of the film back first."""
    def end(*_): signal.signal(signal.SIGTERM, signal.SIG_IGN); raise SystemExit(128 + signal.SIGTERM)
    signal.signal(signal.SIGTERM, end); q = json.loads(sys.stdin.readline())
    def gone(): sys.stdin.read(); os.kill(os.getpid(), signal.SIGTERM)
    threading.Thread(target=gone, daemon=True).start()
    import ball_joins, court_file, cv2
    cv2.setNumThreads(1)
    from point_finder import Floor
    ball = ball_joins.Ball(q['film'], Floor(court_file.load_court(q['court'], need_exact=True), tuple(q['size'])), q['turned'], q['wrap'], q['t0'], q['ffmpeg'], threads=q['threads'])
    try: said = ball.colour(q['s'], q['e']) if q['what'] == 'colour' else ball(q['s'], q['e']) if q['what'] == 'pause' else times(lambda a, b: ball.window(a, b, q['colour']), q['s'], q['e'], q['first'], q['last'])
    except RuntimeError as e:
        if str(e) != 'no court camera': raise
        said = dict(why='no court camera')
    signal.signal(signal.SIGTERM, signal.SIG_IGN); print(json.dumps(dict(said=said)), flush=True)


if __name__ == '__main__': main()
