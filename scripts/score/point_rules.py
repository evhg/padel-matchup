"""Padel point-end rules from an ordered list of ball contacts, with honest uncertainty.

This module sits between a 3D ball/contact finder and `decode.py`. It takes one point's
metadata (server, court ends, optional weak evidence) and an ordered list of ball contacts
(each with position, standard deviation, confidence, and unseen gaps) and computes:
  - whether the point ended (`ended`, `p_ended`),
  - how it ended (`reason` from a fixed list, plus `reason_probs`),
  - who won (`p_win` for teams `'A'` and `'B'`, matching `decode.py`),
  - whether the call is sure (`sure`, default threshold 0.99 for a running score),
  - what evidence carried the call (`evidence`), and when not sure, what is missing (`missing`),
  - a `decode_obs` dict ready to pass directly into `decode.decode()`.

Why `SURE_THRESHOLD = 0.99`?
  `decode.py` gates the running score at 0.99 expected accuracy (`gate_share=0.99`,
  `gate_point=0.99`). A confident wrong call is the worst outcome: requiring
  P(outcome right from ball evidence) >= 0.99 means fewer than 1 in 100 sure calls may
  be wrong (on a 1D Gaussian line call, this corresponds to distance >= 2.326 * sigma).

Court geometry (standard FIP padel court, metres):
  - Width:  x in [0, 10], centre service line at x = 5.0.
  - Length: y in [0, 20], net at y = 10.0.
      * Near half: y in [0, 10), near back glass at y = 0.0.
      * Far half:  y in (10, 20], far back glass at y = 20.0.
  - Net height: 0.88 m at the centre (x = 5.0), rising linearly to 0.92 m at the posts
    (x = 0.0 and x = 10.0).
  - Service lines: 6.95 m from the net (near service line y = 3.05 m; far service line
    y = 16.95 m).
  - Walls: glass back walls (3 m high, wire fence 3-4 m) and side glass extending 4 m from
    each back wall, with wire fence along the middle 12 m and above stepped glass.

Uncertainty formula (1D Gaussian line / region probability):
  For a contact coordinate with mean `v` and standard deviation `s > 0`, the probability
  that the true coordinate lies in `[lo, hi]` is:
      P(lo <= V <= hi) = Phi((hi - v) / s) - Phi((lo - v) / s),
  where Phi(z) = 0.5 * (1 + erf(z / sqrt(2))).
  For a 2D box `[x0, x1] x [y0, y1]`, assuming independent x and y errors:
      P(in box) = P(x0 <= X <= x1) * P(y0 <= Y <= y1).
  [to check: official lines are 5 cm wide and count as IN, and the ball contact patch adds
  ~1-2 cm; here lines are modelled as exact outer-edge geometric boundaries so a distance
  `d` from the outer edge maps directly via Phi(d / sigma).]

Implemented padel rules (in our own words; items needing verification are marked `[to check]`):
  Rule 1 (Court & Lines):
    Play occurs on the 20 x 10 m court split at y = 10 m by the net. Lines belong to the
    area they bound (a ball touching a line is IN).
  Rule 2 (Serve Delivery & Two Serves):
    Each point allows up to two serves (first serve, then second serve), struck underhand
    after bouncing behind the service line [to check: waist/hip-height strike limit and
    foot-fault rules require player-body pose and are not judged from ball contacts alone].
    A first-serve fault does not end the point; a second-serve fault (double fault) loses
    the point for the serving team. If the serve number is unknown, a serve fault cannot
    give a sure point end.
  Rule 3 (Serve Target Box, Let, and Wire Fence):
    A serve must clear the net and bounce first inside the diagonally opposite service box:
      - From near end (y < 10): right side ('R', x > 5) -> far-left box x in [0, 5], y in [10, 16.95];
        left side ('L', x < 5) -> far-right box x in [5, 10], y in [10, 16.95].
      - From far end (y > 10): right side ('R', x < 5) -> near-right box x in [5, 10], y in [3.05, 10];
        left side ('L', x > 5) -> near-left box x in [0, 5], y in [3.05, 10].
    If the serve bounces outside the diagonal box, or hits glass/fence before bouncing, or
    hits the net and fails to cross or lands outside the box, it is a serve fault.
    If the serve touches the net and bounces cleanly inside the diagonal box, and does NOT
    touch the wire fence before a second bounce, it is a let (replayed, point does not end)
    [to check: net post hit on serve is a fault rather than a let under FIP rules; net
    contact here represents the net mesh/band].
    After a legal bounce in the service box, hitting the glass wall is legal, but hitting
    the wire fence before the second bounce is a serve fault (even if the serve touched the
    net first, and even if it bounced off glass before the fence) [to check: confirm both
    net+in+fence and in+glass+fence remain faults under current FIP wording].
    A receiver may not volley a serve before its first bounce (hitting a serve on the fly
    loses the point for the receiving team) [to check: if the serve hit the net first and
    then struck the receiver before bouncing, confirm whether FIP calls a let or server point].
    [to check: a serve bouncing in the box and exiting through the court doorway is a let
    when out-of-court play is allowed and a fault otherwise.]
  Rule 4 (Rally — Own Side, Own Glass, Own Fence, and Net):
    During a rally, a player may play the ball off their own glass wall so it rebounds over
    the net (legal). Hitting the ball directly into their own wire fence before it crosses
    the net is a fault (`glass_or_fence_before_floor`) [to check: confirm own-glass legal
    and own-fence illegal on a return stroke].
    Hitting the ball directly onto the hitter's own floor before crossing the net loses the
    point (`out`).
    Hitting the net so the ball stays/drops on the hitter's side loses the point (`net`).
    A rally shot that clips the net and crosses into the opponent's half stays in play.
  Rule 5 (Rally — First Bounce on Opponents' Side):
    After crossing the net, a rally shot must bounce on the opponents' floor inside the
    court before touching the opponents' glass, opponents' wire fence, or any surface
    outside the court. Touching opponents' glass or fence before a bounce loses the point
    for the hitter (`glass_or_fence_before_floor`); landing directly outside the court
    without bouncing in loses the point (`out`). After one legal bounce on the opponents'
    floor, touching the opponents' glass or wire fence is legal and play continues.
  Rule 6 (Two Bounces & Comeback Shots):
    If the ball bounces a second time on the floor before the receiving team hits it back,
    the receiving team loses the point (`two_bounces`). This includes a comeback smash that
    bounces on the receivers' floor, rebounds off their glass back over the net, and bounces
    a second time untouched on the hitters' floor.
  Rule 7 (Ball Leaving the Court):
    If a ball leaves the court after a legal bounce on the opponents' floor: when
    `allow_out_of_court` is False, the hitter wins immediately (`not_returned`); when
    `allow_out_of_court` is True, the opponents may play it back before its second bounce,
    and if they do not return it, the hitter wins (`not_returned` / `two_bounces`).
    If a ball leaves the court without bouncing legally on the opponents' floor first, the
    hitter loses (`out`).
  Rule 8 (Body Touch):
    If a live ball touches any player's body or clothing (anything other than the racket),
    either on the fly or after one bounce, that player's team immediately loses (`body`).
    Touching the ball after the point is already dead does not overturn the end.
  Rule 9 (Touching a Ball Heading Out & Double Hits):
    If a player's racket touches a live ball that would otherwise have gone out (e.g. toward
    the back glass), the ball stays live and that player becomes the new hitter.
    [to check: deliberate double hits or partner-to-partner touches are faults, whereas an
    accidental double touch in one continuous swing is allowed in FIP padel; because two
    close detector fires can reflect one swing and two spaced hits by the same team can
    reflect a dropped opponent volley, consecutive same-team hits are treated conservatively.]
  Rule 10 (Unreturned Ball & Honesty on Gaps / Missing Contacts):
    After a single legal bounce with no observed second bounce, the point is called
    `not_returned` only to the degree supported by continuous observation (`followed_for`
    in view, `played_on=False`, and no trailing `ball_left_picture` or `unseen` gap).
    An `unseen` gap while the ball is live shifts probability mass to `unknown`, strictly
    lowering confidence and never raising it. A missing decisive contact (e.g. ending on a
    racket hit) yields `unknown`.
  Rule 11 (Weak Evidence & Scoring Scope):
    Post-point behaviour (celebration, apology, etc.) is weak evidence: it may only nudge
    open/unknown ball mass, can never overturn a ball call, and can never make a call sure.
    A racket tap between partners moves nothing (partners tap after won AND lost points).
    A change of ends or a new server confirms a game ended (moving `p_ended` only), never
    who won the point. Golden point, advantage, star point, and tie-breaks belong to
    `decode.py`.
"""
import math

# ---------------------------------------------------------------- constants
TEAMS = ('A', 'B')
PLAYERS = ('A1', 'A2', 'B1', 'B2')

COURT_WIDTH = 10.0
COURT_LENGTH = 20.0
NET_Y = 10.0
NET_H_CENTER = 0.88
NET_H_POST = 0.92
NET_CLEAR_MARGIN = 0.06  # ball radius (~3.3 cm) + tape thickness: below h_net - 0.06 cannot cross
SERVICE_DIST = 6.95
NEAR_SERVICE_Y = NET_Y - SERVICE_DIST   # 3.05 m
FAR_SERVICE_Y = NET_Y + SERVICE_DIST    # 16.95 m
CENTER_X = 5.0

SURE_THRESHOLD = 0.99
UNSEEN_LAMBDA = 2.0      # 1/s hazard rate of a hidden decisive event during a live unseen span
FOLLOW_TAU = 0.60        # s scale for P(not_returned) = 1 - exp(-(t / FOLLOW_TAU)^2) when in view & played_on=False
WEAK_MAX_STRENGTH = 0.78 # weak behaviour alone can never exceed this probability (never reaches 0.99)
REACH_SIGMA_Y = 0.35     # m uncertainty around y=10 when inferring team from y without explicit `who`

CONTACT_KINDS = ('racket', 'floor', 'glass', 'fence', 'net', 'body', 'unseen')
REASONS = (
    'net',
    'out',
    'glass_or_fence_before_floor',
    'two_bounces',
    'not_returned',
    'body',
    'serve_fault',
    'let',
    'unknown',
)
RACKET_TAP_KINDS = frozenset(('racket_tap', 'tap', 'partner_tap', 'paddle_tap'))


# ---------------------------------------------------------------- math & geometry
def norm_cdf(z):
    """Standard normal CDF Phi(z) = 0.5 * (1 + erf(z / sqrt(2)))."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def p_interval(v, s, lo, hi):
    """P(lo <= V <= hi) for V ~ Normal(v, s^2). Returns None if v is None."""
    if v is None:
        return None
    if s is None or s <= 0.0:
        return 1.0 if (lo <= v <= hi) else 0.0
    p = norm_cdf((hi - v) / s) - norm_cdf((lo - v) / s)
    return min(1.0, max(0.0, p))


def p_half(y, sy, end):
    """P(Y on `end` half of the net y=10) for Y ~ Normal(y, sy^2). Returns None if y is None."""
    if y is None:
        return None
    if sy is None or sy <= 0.0:
        if end == 'near':
            return 1.0 if y < NET_Y else (0.0 if y > NET_Y else 0.5)
        return 1.0 if y > NET_Y else (0.0 if y < NET_Y else 0.5)
    p_near = norm_cdf((NET_Y - y) / sy)
    return p_near if end == 'near' else (1.0 - p_near)


def net_height_at(x):
    """Net top height (m) at court width x in [0, 10]: 0.88 m at centre, 0.92 m at posts."""
    if x is None:
        return NET_H_CENTER
    frac = min(1.0, abs(float(x) - CENTER_X) / CENTER_X)
    return NET_H_CENTER + (NET_H_POST - NET_H_CENTER) * frac


def half_y_bounds(end):
    """-> (y_lo, y_hi) for the 'near' or 'far' half inside the court."""
    return (0.0, NET_Y) if end == 'near' else (NET_Y, COURT_LENGTH)


def service_box_bounds(server_end, serve_side):
    """Target diagonal service box ((x0, x1), (y0, y1)) given server's end ('near'/'far')
    and serve side ('R' = server's right, 'L' = server's left)."""
    if server_end == 'near':
        y_bounds = (NET_Y, FAR_SERVICE_Y)
        x_bounds = (0.0, CENTER_X) if serve_side == 'R' else (CENTER_X, COURT_WIDTH)
    else:
        y_bounds = (NEAR_SERVICE_Y, NET_Y)
        x_bounds = (CENTER_X, COURT_WIDTH) if serve_side == 'R' else (0.0, CENTER_X)
    return x_bounds, y_bounds


def other_team(team):
    return 'B' if team == 'A' else 'A'


def norm_team(val, players=None):
    """Normalize team/player labels ('A', 'a', 'A1', player name via `players`) -> 'A', 'B', or None."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        if val in (0, 1):
            return TEAMS[val]
        return None
    s = str(val).strip()
    if not s:
        return None
    if players:
        for k, v in players.items():
            if s.lower() == str(k).strip().lower():
                return norm_team(v)
    u = s.upper()
    if u in ('A', 'TEAM_A', 'PAIR_A', 'A1', 'A2'):
        return 'A'
    if u in ('B', 'TEAM_B', 'PAIR_B', 'B1', 'B2'):
        return 'B'
    return None


def _parse_ends(point):
    """Return {'near': 'A'|'B', 'far': 'B'|'A'} from `ends` or `near_team`."""
    ends = point.get('ends')
    if isinstance(ends, dict):
        near = norm_team(ends.get('near'))
        far = norm_team(ends.get('far'))
        if near and not far:
            far = other_team(near)
        elif far and not near:
            near = other_team(far)
        if near in TEAMS and far in TEAMS and near != far:
            return {'near': near, 'far': far}
    nt = norm_team(point.get('near_team') or point.get('team_near'))
    if nt in TEAMS:
        return {'near': nt, 'far': other_team(nt)}
    return None


def _pos_std(c):
    """Extract (x, y, z, sx, sy, sz) from a contact dict."""
    pos = c.get('pos')
    std = c.get('std')
    x = c.get('x', pos[0] if pos and len(pos) > 0 else None)
    y = c.get('y', pos[1] if pos and len(pos) > 1 else None)
    z = c.get('z', pos[2] if pos and len(pos) > 2 else None)
    sx = c.get('sx', std[0] if std and len(std) > 0 else None)
    sy = c.get('sy', std[1] if std and len(std) > 1 else None)
    sz = c.get('sz', std[2] if std and len(std) > 2 else None)
    x = None if x is None else float(x)
    y = None if y is None else float(y)
    z = None if z is None else float(z)
    sx = None if sx is None else max(0.0, float(sx))
    sy = None if sy is None else max(0.0, float(sy))
    sz = None if sz is None else max(0.0, float(sz))
    return x, y, z, sx, sy, sz


def _resolve_who(c, ends, players, missing=None, idx=None):
    """Return {'A': pA, 'B': pB, 'unknown': pU} summing to 1.0 for a racket or body contact.

    Cross-checks an explicit `who` label against the contact's court half `(y, sy)` when
    both are available: if they agree, keeps the caller's `who_p` (never inflates certainty);
    if they conflict (e.g. labeled team A while standing deep in team B's half), fuses with
    position likelihood so a mislabelled player does not produce a confident wrong call.
    """
    who = c.get('who')
    who_p = c.get('who_p')
    _, y, _, _, sy, _ = _pos_std(c)

    def _check_pos_conflict(w_dist):
        if ends is None or y is None:
            return w_dist
        # Skip conflict check if ball is outside the court (e.g. exterior play)
        x, _, _, _, _, _ = _pos_std(c)
        if x is not None and (x < -0.2 or x > COURT_WIDTH + 0.2):
            return w_dist
        eff_sy = math.hypot(sy or 0.0, REACH_SIGMA_Y)
        p_near = p_half(y, eff_sy, 'near')
        nt = ends['near']
        ft = ends['far']
        # Small floor (0.01) for rare cross-half reach/play
        p_pos = {nt: 0.01 + 0.98 * p_near, ft: 0.01 + 0.98 * (1.0 - p_near)}
        top_t = 'A' if w_dist['A'] >= w_dist['B'] else 'B'
        if w_dist[top_t] > 0.5 and p_pos[top_t] < 0.15:
            # Explicit label contradicts court half: fuse via Bayes' rule
            uA = w_dist['A'] * p_pos['A']
            uB = w_dist['B'] * p_pos['B']
            tot = uA + uB
            if tot > 0.0:
                if missing is not None:
                    missing.append(f'who={top_t} conflicts with court position y={y:.2f} m at contact {idx}')
                return {'A': uA / tot, 'B': uB / tot, 'unknown': 0.0}
        return w_dist

    if isinstance(who, dict):
        if 'A' in who or 'B' in who or 'a' in who or 'b' in who:
            pA = max(0.0, float(who.get('A', who.get('a', 0.0))))
            pB = max(0.0, float(who.get('B', who.get('b', 0.0))))
            tot = pA + pB
            if tot > 1.0:
                pA, pB = pA / tot, pB / tot
                return _check_pos_conflict({'A': pA, 'B': pB, 'unknown': 0.0})
            return _check_pos_conflict({'A': pA, 'B': pB, 'unknown': max(0.0, 1.0 - tot)})
        team = norm_team(who.get('team') or who.get('player'), players)
        p = who.get('p', who_p)
        if team in TEAMS:
            p = 1.0 if p is None else min(1.0, max(0.0, float(p)))
            return _check_pos_conflict({team: p, other_team(team): 1.0 - p, 'unknown': 0.0})
    else:
        team = norm_team(who, players)
        if team in TEAMS:
            p = 1.0 if who_p is None else min(1.0, max(0.0, float(who_p)))
            return _check_pos_conflict({team: p, other_team(team): 1.0 - p, 'unknown': 0.0})
    # Infer from y position if ends are known
    if ends and y is not None:
        eff_sy = math.hypot(sy or 0.0, REACH_SIGMA_Y)
        p_near = p_half(y, eff_sy, 'near')
        nt = ends['near']
        return {nt: p_near, other_team(nt): 1.0 - p_near, 'unknown': 0.0}
    return {'A': 0.0, 'B': 0.0, 'unknown': 1.0}


def _resolve_serve_side(point, first_racket, server_end):
    """Return {'R': pR, 'L': pL} summing to 1.0 for the serve side."""
    ss = point.get('serve_side')
    if ss is None and first_racket is not None:
        ss = first_racket.get('serve_side')
    if isinstance(ss, str):
        u = ss.strip().upper()
        if u in ('R', 'RIGHT'):
            return {'R': 1.0, 'L': 0.0}
        if u in ('L', 'LEFT'):
            return {'R': 0.0, 'L': 1.0}
    elif isinstance(ss, (int, float)) and not isinstance(ss, bool):
        pR = min(1.0, max(0.0, float(ss)))
        return {'R': pR, 'L': 1.0 - pR}
    # Infer from first racket contact's x coordinate
    if first_racket is not None and server_end in ('near', 'far'):
        x, _, _, sx, _, _ = _pos_std(first_racket)
        if x is not None:
            # From near end, right is x > 5; from far end, right is x < 5.
            if sx is None or sx <= 0.0:
                p_gt5 = 1.0 if x > CENTER_X else (0.0 if x < CENTER_X else 0.5)
            else:
                p_gt5 = 1.0 - norm_cdf((CENTER_X - x) / sx)
            pR = p_gt5 if server_end == 'near' else (1.0 - p_gt5)
            return {'R': pR, 'L': 1.0 - pR}
    return {'R': 0.5, 'L': 0.5}


def _resolve_serve_number(point):
    """Return (p_first, p_second) for whether a serve is 1st or 2nd serve."""
    sn = point.get('serve_number')
    if sn == 1:
        return 1.0, 0.0
    if sn == 2:
        return 0.0, 1.0
    if isinstance(sn, dict):
        p1 = max(0.0, float(sn.get(1, sn.get('1', 0.0))))
        p2 = max(0.0, float(sn.get(2, sn.get('2', 0.0))))
        tot = p1 + p2
        if tot > 0:
            return p1 / tot, p2 / tot
    return 0.5, 0.5


def _server_info(point, players):
    """Extract (server_vec_4 or None, server_team_pA or None) for decode.py."""
    sv = point.get('server')
    if sv is None:
        return None, None
    if isinstance(sv, (list, tuple)) and len(sv) == 4:
        arr = [max(0.0, float(v)) for v in sv]
        s = sum(arr)
        if s > 0:
            arr = [v / s for v in arr]
            return arr, arr[0] + arr[1]
    if isinstance(sv, dict):
        if 'probs' in sv and len(sv['probs']) == 4:
            arr = [max(0.0, float(v)) for v in sv['probs']]
            s = sum(arr)
            if s > 0:
                arr = [v / s for v in arr]
                return arr, arr[0] + arr[1]
        pl = sv.get('player')
        p = sv.get('p', sv.get('confidence', 1.0))
        p = min(1.0, max(0.0, float(p)))
        if isinstance(pl, str) and pl.upper() in PLAYERS:
            idx = PLAYERS.index(pl.upper())
            rem = (1.0 - p) / 3.0
            arr = [p if i == idx else rem for i in range(4)]
            return arr, arr[0] + arr[1]
        if 'A' in sv or 'B' in sv or 'a' in sv or 'b' in sv:
            pA = max(0.0, float(sv.get('A', sv.get('a', 0.0))))
            pB = max(0.0, float(sv.get('B', sv.get('b', 0.0))))
            if pA + pB > 0:
                return None, pA / (pA + pB)
        tm = norm_team(sv.get('team') or pl, players)
        if tm in TEAMS:
            return None, (p if tm == 'A' else 1.0 - p)
    elif isinstance(sv, str):
        u = sv.strip().upper()
        if u in PLAYERS:
            idx = PLAYERS.index(u)
            arr = [0.99 if i == idx else 0.01 / 3.0 for i in range(4)]
            return arr, (0.99 if idx < 2 else 0.01)
        tm = norm_team(sv, players)
        if tm in TEAMS:
            return None, (0.99 if tm == 'A' else 0.01)
    return None, None


# ---------------------------------------------------------------- state machine
# State tuple formats:
#   ('before_first_hit',)
#   ('live', hitter, phase, bounces, net_touched, serve_side, opp_glass_hit, left_court)
#   ('ended', winner, reason)
#   ('let',)
#   ('first_serve_fault',)
#   ('unknown',)
def _is_terminal(st):
    return st[0] in ('ended', 'let', 'first_serve_fault', 'unknown')


def _add(dist, st, w):
    if w > 0.0:
        dist[st] = dist.get(st, 0.0) + w


def _serve_fault_transition(nxt, w, hitter, p_first, p_second):
    if p_first > 0.0:
        _add(nxt, ('first_serve_fault',), w * p_first)
    if p_second > 0.0:
        _add(nxt, ('ended', other_team(hitter), 'serve_fault'), w * p_second)


def _describe_line_uncertainty(x, y, sx, sy, x0, x1, y0, y1, labels):
    """Build a plain-English missing-info note when a bounce is close to a boundary relative to std."""
    notes = []
    if y is not None and sy is not None and sy > 0.0:
        dy0 = abs(y - y0)
        dy1 = abs(y - y1)
        if dy0 <= dy1:
            d, line_name = dy0, labels[2]
        else:
            d, line_name = dy1, labels[3]
        if d / sy < 2.4:
            notes.append(f'bounce is {d:.2f} m from {line_name} and depth std is {sy:.2f} m')
    if x is not None and sx is not None and sx > 0.0:
        dx0 = abs(x - x0)
        dx1 = abs(x - x1)
        if dx0 <= dx1:
            d, line_name = dx0, labels[0]
        else:
            d, line_name = dx1, labels[1]
        if d / sx < 2.4:
            notes.append(f'bounce is {d:.2f} m from {line_name} and width std is {sx:.2f} m')
    return notes


def _has_rally_continuation(contacts, idx, ended_reasons, ends, players):
    """Detect whether contacts after `idx` show a live rally continuing (contradicting a
    supposed point end at `idx`, which implies an earlier contact was dropped).

    A single casual dead-ball knockback after the point ends is normal and NOT flagged.
    Flagged when:
      1. Two or more confident racket hits occur after `idx`, OR
      2. A supposed end is followed by a confident racket hit AND subsequent live-rally
         contacts (floor/glass/fence/net/body) consistent with play continuing (e.g.
         glass->racket->contact without dead drop, serve-volley->contact, comeback->racket->contact,
         or net/own-floor->racket->contact across the net).
    """
    rest = contacts[idx + 1:]
    if not rest:
        return False
    racket_indices = [j for j, c in enumerate(rest) if c.get('kind') == 'racket' and float(c.get('conf', 1.0)) >= 0.5]
    if len(racket_indices) >= 2:
        return True
    if len(racket_indices) == 1:
        rj = racket_indices[0]
        r_contact = rest[rj]
        after_r = [c for c in rest[rj + 1:] if c.get('kind') in ('floor', 'glass', 'fence', 'net', 'body') and float(c.get('conf', 1.0)) >= 0.5]
        if not after_r:
            return False
        # Glass/fence fault followed directly by a racket hit (no floor drop first) and a shot:
        if ('glass_or_fence_before_floor' in ended_reasons or 'serve_glass_or_fence' in ended_reasons) and rj == 0:
            return True
        # Serve volley fault followed by a shot:
        if 'serve_volley' in ended_reasons:
            return True
        # Comeback bounce followed by a racket hit and another contact:
        if 'comeback' in ended_reasons:
            return True
        # Net or own-floor fault followed by a racket hit and a live contact (e.g. body/net/opposite half):
        if ('net' in ended_reasons or 'out' in ended_reasons):
            _, ry, _, _, _, _ = _pos_std(r_contact)
            for ac in after_r:
                ak = ac.get('kind')
                if ak in ('net', 'body'):
                    return True
                _, ay, _, _, _, _ = _pos_std(ac)
                if ry is not None and ay is not None and ((ry < NET_Y) != (ay < NET_Y)):
                    return True
            if rj == 0 and len(after_r) >= 2:
                return True
    return False


def _step_single_kind(dist, kind, c, idx, point, ends, players, team_end, p_first, p_second,
                      is_first_racket, prev_hit_t, seen_prior_in_court_bounce, allow_out_of_court, evidence, missing):
    """Apply one concrete contact `kind` to the state distribution `dist` -> new distribution."""
    nxt = {}
    x, y, z, sx, sy, sz = _pos_std(c)
    t = c.get('t')
    t = None if t is None else float(t)
    dt_hit = (t - prev_hit_t) if (t is not None and prev_hit_t is not None) else None

    if kind == 'unseen':
        dur = c.get('duration')
        if dur is None and c.get('t_end') is not None and t is not None:
            dur = max(0.0, float(c['t_end']) - t)
        if dur is None:
            q_hide = 0.5
            dur_note = 'unknown length'
        else:
            dur = max(0.0, float(dur))
            q_hide = 1.0 - math.exp(-UNSEEN_LAMBDA * dur)
            dur_note = f'{dur:.2f} s'
        had_live = False
        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
            else:
                had_live = True
                _add(nxt, ('unknown',), w * q_hide)
                _add(nxt, st, w * (1.0 - q_hide))
        if had_live and q_hide > 0.0:
            missing.append(f'unseen gap ({dur_note}) while ball was live')
        return nxt

    if kind == 'racket':
        who_dist = _resolve_who(c, ends, players, missing=missing, idx=idx)
        if who_dist['unknown'] > 0.01:
            missing.append(f'racket hitter unknown at contact {idx}')
        elif max(who_dist['A'], who_dist['B']) < 0.99:
            missing.append(f'racket hitter uncertain ({who_dist["A"]:.2f} A / {who_dist["B"]:.2f} B) at contact {idx}')
        # Only treat the first racket hit as a serve if explicitly marked `is_serve`, OR if
        # point-level serve metadata is present AND no prior in-court bounce occurred (which
        # would indicate the actual serve hit was dropped before this return).
        starts_serve = bool(
            c.get('is_serve') is True
            or (
                is_first_racket
                and c.get('is_serve') is not False
                and not seen_prior_in_court_bounce
                and (
                    point.get('starts_with_serve')
                    or point.get('serve_number') is not None
                    or point.get('serve_side') is not None
                )
            )
        )
        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                if who_dist['unknown'] > 0.0:
                    _add(nxt, ('unknown',), w * who_dist['unknown'])
                for tm in TEAMS:
                    wt = w * who_dist[tm]
                    if wt <= 0.0:
                        continue
                    if starts_serve:
                        s_end = team_end[tm]
                        side_dist = _resolve_serve_side(point, c, s_end)
                        if max(side_dist['R'], side_dist['L']) < 0.99:
                            missing.append('serve side (left vs right) is uncertain')
                        for sd, psd in side_dist.items():
                            _add(nxt, ('live', tm, 'serve', 0, False, sd, False, False), wt * psd)
                    else:
                        _add(nxt, ('live', tm, 'rally', 0, False, None, False, False), wt)
                continue
            # Live state
            _, hitter, phase, bounces, net_touched, s_side, opp_glass, left_court = st
            if who_dist['unknown'] > 0.0:
                _add(nxt, ('unknown',), w * who_dist['unknown'])
            for tm in TEAMS:
                wt = w * who_dist[tm]
                if wt <= 0.0:
                    continue
                if phase == 'serve' and bounces == 1 and net_touched:
                    # Serve touched net, bounced in box, hit before wire fence -> let
                    _add(nxt, ('let',), wt)
                elif phase == 'serve' and bounces == 0 and tm == other_team(hitter):
                    # Receiver volleyed the serve before it bounced
                    if net_touched:
                        # Ambiguous FIP edge case [to check]: split conservatively if net was touched
                        _add(nxt, ('let',), wt * 0.5)
                        _add(nxt, ('ended', hitter, 'not_returned'), wt * 0.5)
                    else:
                        _add(nxt, ('ended', hitter, 'not_returned'), wt)
                        evidence.append(f'receiver ({tm}) struck serve before first bounce')
                elif tm == other_team(hitter):
                    # Legal return by opponent (volley in rally, or groundstroke after 1 bounce)
                    if left_court and not allow_out_of_court:
                        _add(nxt, ('ended', hitter, 'not_returned'), wt)
                    else:
                        _add(nxt, ('live', tm, 'rally', 0, False, None, False, False), wt)
                else:
                    # Same team hit twice in a row without an observed opponent hit
                    if bounces == 0 and dt_hit is not None and dt_hit <= 0.35:
                        # Could be single continuous swing / detector double-fire: keep live
                        _add(nxt, st, wt)
                    else:
                        _add(nxt, ('unknown',), wt)
                        missing.append(f'consecutive hits by team {tm} without opponent contact (possible missed hit)')
        return nxt

    if kind == 'body':
        who_dist = _resolve_who(c, ends, players, missing=missing, idx=idx)
        if who_dist['unknown'] > 0.01:
            missing.append(f'player hit by ball is unknown at contact {idx}')
        elif max(who_dist['A'], who_dist['B']) < 0.99:
            missing.append(f'body-touch team uncertain ({who_dist["A"]:.2f} A / {who_dist["B"]:.2f} B) at contact {idx}')
        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, _, _, _ = st
            if who_dist['unknown'] > 0.0:
                _add(nxt, ('unknown',), w * who_dist['unknown'])
            for tm in TEAMS:
                wt = w * who_dist[tm]
                if wt <= 0.0:
                    continue
                if phase == 'serve' and bounces == 0 and net_touched and tm == other_team(hitter):
                    # [to check: serve net-cord hitting receiver before bounce]
                    _add(nxt, ('let',), wt * 0.5)
                    _add(nxt, ('ended', other_team(tm), 'body'), wt * 0.5)
                else:
                    _add(nxt, ('ended', other_team(tm), 'body'), wt)
        return nxt

    if kind == 'net':
        h_net = net_height_at(x)
        z_thresh = h_net - NET_CLEAR_MARGIN
        if z is None:
            p_stays = 0.0
        elif sz is None or sz <= 0.0:
            p_stays = 1.0 if z < z_thresh else 0.0
        else:
            p_stays = norm_cdf((z_thresh - z) / sz)
        # Keep the ball live with net_touched=True so any subsequent floor/wall/racket contact
        # observes which side of the net it actually went to. Only if no landing contact follows
        # will `_resolve_end_of_contacts` use `net_p_stays` to decide mesh-stop vs unknown.
        net_tag = round(p_stays, 6)
        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, opp_glass, left_court = st
            if bounces == 0:
                prev_p = net_touched if isinstance(net_touched, float) else (0.0 if net_touched else 0.0)
                _add(nxt, ('live', hitter, phase, 0, max(prev_p, net_tag) if net_tag > 0.0 else True, s_side, opp_glass, left_court), w)
            else:
                # Touched net AFTER bouncing legally on opponent's floor: NEVER a serve let!
                # A net touch after a bounce (and especially after opponent's glass) usually
                # means an unobserved opponent return hit the net -> mark uncertain if opp_glass
                # was hit, else keep live without setting serve net_touched=True.
                if opp_glass or (dt_hit is not None and dt_hit > 0.9):
                    _add(nxt, ('unknown',), w)
                    missing.append(f'net contact after floor bounce at contact {idx} (possible missed return hit)')
                else:
                    _add(nxt, ('live', hitter, phase, bounces, net_touched, s_side, opp_glass, left_court), w)
        return nxt

    if kind == 'floor':
        if x is None or y is None:
            for st, w in dist.items():
                if _is_terminal(st) or st[0] == 'before_first_hit':
                    _add(nxt, st, w)
                else:
                    _add(nxt, ('unknown',), w)
            missing.append(f'floor bounce position (x, y) missing at contact {idx}')
            return nxt

        px_in = p_interval(x, sx, 0.0, COURT_WIDTH)
        py_near = p_interval(y, sy, 0.0, NET_Y)
        py_far = p_interval(y, sy, NET_Y, COURT_LENGTH)
        p_in_near = px_in * py_near
        p_in_far = px_in * py_far
        p_out_court = max(0.0, 1.0 - p_in_near - p_in_far)

        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                # Pre-serve bounce or bounce before first seen hit: stay before_first_hit
                _add(nxt, st, w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, opp_glass, left_court = st
            h_end = team_end[hitter]
            r_end = 'far' if h_end == 'near' else 'near'
            p_opp = p_in_far if r_end == 'far' else p_in_near
            p_own = p_in_near if h_end == 'near' else p_in_far

            if phase == 'serve' and bounces == 0:
                (bx0, bx1), (by0, by1) = service_box_bounds(h_end, s_side)
                p_box = p_interval(x, sx, bx0, bx1) * p_interval(y, sy, by0, by1)
                p_flt = max(0.0, 1.0 - p_box)
                if 0.005 < p_box < 0.995:
                    y_lbl = ('the near service line (y=3.05 m)', 'the net (y=10.00 m)') if r_end == 'near' else ('the net (y=10.00 m)', 'the far service line (y=16.95 m)')
                    x_lbl = ('the left wall (x=0.00 m)', 'the centre service line (x=5.00 m)') if bx0 == 0.0 else ('the centre service line (x=5.00 m)', 'the right wall (x=10.00 m)')
                    missing.extend(_describe_line_uncertainty(x, y, sx, sy, bx0, bx1, by0, by1, x_lbl + y_lbl))
                if p_box > 0.0:
                    _add(nxt, ('live', hitter, 'serve', 1, bool(net_touched), s_side, False, False), w * p_box)
                if p_flt > 0.0:
                    if not net_touched and dt_hit is not None and dt_hit > 1.25:
                        _add(nxt, ('unknown',), w * p_flt)
                        missing.append(f'long delay ({dt_hit:.2f} s) before serve bounce (possible missed first bounce)')
                    else:
                        _serve_fault_transition(nxt, w * p_flt, hitter, p_first, p_second)
                        if p_first > 0.0 and p_second > 0.0:
                            missing.append('serve number unknown (could be 1st serve fault or double fault)')
            elif phase == 'serve' and bounces == 1:
                if net_touched:
                    # Reached 2nd bounce without hitting wire fence -> let
                    _add(nxt, ('let',), w)
                else:
                    if p_opp + p_out_court > 0.0:
                        _add(nxt, ('ended', hitter, 'two_bounces'), w * (p_opp + p_out_court))
                    if p_own > 0.0:
                        if opp_glass:
                            _add(nxt, ('ended', hitter, 'two_bounces'), w * p_own)
                        else:
                            _add(nxt, ('unknown',), w * p_own)
                            missing.append(f'floor bounce switched halves without an observed return at contact {idx}')
            elif phase == 'rally' and bounces == 0:
                if 0.005 < p_opp < 0.995:
                    y0, y1 = half_y_bounds(r_end)
                    y_lbl = ('the near back wall (y=0.00 m)', 'the net (y=10.00 m)') if r_end == 'near' else ('the net (y=10.00 m)', 'the far back wall (y=20.00 m)')
                    missing.extend(_describe_line_uncertainty(x, y, sx, sy, 0.0, COURT_WIDTH, y0, y1, ('the left wall (x=0.00 m)', 'the right wall (x=10.00 m)') + y_lbl))
                if p_opp > 0.0:
                    _add(nxt, ('live', hitter, 'rally', 1, False, None, False, False), w * p_opp)
                if p_own > 0.0:
                    rsn = 'net' if net_touched else 'out'
                    _add(nxt, ('ended', other_team(hitter), rsn), w * p_own)
                if p_out_court > 0.0:
                    # Guard against a dropped opponent volley sending the ball out on hitter's own half
                    p_own_side = p_half(y, sy, h_end)
                    if p_own_side is not None and p_own_side > 0.8 and dt_hit is not None and dt_hit > 0.9:
                        _add(nxt, ('unknown',), w * p_out_court)
                        missing.append(f'long delay ({dt_hit:.2f} s) before out-of-court bounce on hitter side (possible missed opponent hit)')
                    else:
                        _add(nxt, ('ended', other_team(hitter), 'out'), w * p_out_court)
            else:
                # phase == 'rally' and bounces == 1
                if p_opp + p_out_court > 0.0:
                    _add(nxt, ('ended', hitter, 'two_bounces'), w * (p_opp + p_out_court))
                if p_own > 0.0:
                    if opp_glass:
                        # Legal comeback smash rebounding off opponent's glass back over the net
                        _add(nxt, ('ended', hitter, 'two_bounces'), w * p_own)
                    else:
                        # Ball moved from opponent's floor to hitter's floor with no glass or hit
                        _add(nxt, ('unknown',), w * p_own)
                        missing.append(f'floor bounce switched halves without an observed return at contact {idx}')
        return nxt

    if kind in ('glass', 'fence'):
        for st, w in dist.items():
            if _is_terminal(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, opp_glass, left_court = st
            h_end = team_end[hitter]
            r_end = 'far' if h_end == 'near' else 'near'
            p_opp_w = p_half(y, sy, r_end)
            if p_opp_w is None:
                # Try explicit wall_side hint if y was omitted
                ws = c.get('wall_side')
                if ws == r_end:
                    p_opp_w = 1.0
                elif ws == h_end:
                    p_opp_w = 0.0
                else:
                    _add(nxt, ('unknown',), w)
                    missing.append(f'{kind} contact half (near vs far) unknown at contact {idx}')
                    continue
            p_own_w = 1.0 - p_opp_w
            if 0.005 < p_opp_w < 0.995 and y is not None and sy:
                missing.append(f'{kind} contact is {abs(y - NET_Y):.2f} m from the net and depth std is {sy:.2f} m')

            if phase == 'serve' and bounces == 0:
                _serve_fault_transition(nxt, w, hitter, p_first, p_second)
                if p_first > 0.0 and p_second > 0.0:
                    missing.append('serve number unknown (could be 1st serve fault or double fault)')
            elif phase == 'serve' and bounces == 1:
                if kind == 'fence':
                    # After bouncing in the service box, hitting the wire fence before 2nd bounce is a FAULT
                    _serve_fault_transition(nxt, w, hitter, p_first, p_second)
                    if p_first > 0.0 and p_second > 0.0:
                        missing.append('serve number unknown (could be 1st serve fault or double fault)')
                else:
                    # Glass after legal serve bounce is fine
                    _add(nxt, ('live', hitter, 'serve', 1, net_touched, s_side, True, left_court), w * p_opp_w)
                    if p_own_w > 0.0:
                        _add(nxt, ('unknown',), w * p_own_w)
            elif phase == 'rally' and bounces == 0:
                if p_opp_w > 0.0:
                    _add(nxt, ('ended', other_team(hitter), 'glass_or_fence_before_floor'), w * p_opp_w)
                if p_own_w > 0.0:
                    # Guard against a dropped opponent volley hitting hitter's back glass/fence >0.7s later
                    if dt_hit is not None and dt_hit > 0.7:
                        _add(nxt, ('unknown',), w * p_own_w)
                        missing.append(f'long delay ({dt_hit:.2f} s) before own-side {kind} contact (possible missed opponent hit)')
                    elif kind == 'glass':
                        # Playing off hitter's own glass is legal in padel
                        _add(nxt, st, w * p_own_w)
                    else:
                        # Hitting hitter's own wire fence before crossing the net is a fault
                        _add(nxt, ('ended', other_team(hitter), 'glass_or_fence_before_floor'), w * p_own_w)
            else:
                # phase == 'rally' and bounces == 1: legal off opponent's glass or fence
                if p_opp_w > 0.0:
                    new_opp_glass = opp_glass or (kind == 'glass')
                    _add(nxt, ('live', hitter, 'rally', 1, net_touched, None, new_opp_glass, left_court), w * p_opp_w)
                if p_own_w > 0.0:
                    if opp_glass:
                        _add(nxt, st, w * p_own_w)
                    else:
                        _add(nxt, ('unknown',), w * p_own_w)
                        missing.append(f'{kind} contact switched halves without an observed return at contact {idx}')
        return nxt

    # Unrecognized contact kind: route live states conservatively to unknown
    for st, w in dist.items():
        _add(nxt, st if _is_terminal(st) else ('unknown',), w)
    missing.append(f'unrecognized contact kind {kind!r} at contact {idx}')
    return nxt


def _apply_exited_court(dist, allow_out_of_court, p_first, p_second):
    """Apply an exterior court exit (`exited_court=True`) to live states."""
    nxt = {}
    for st, w in dist.items():
        if _is_terminal(st) or st[0] == 'before_first_hit':
            _add(nxt, st, w)
            continue
        _, hitter, phase, bounces, net_touched, s_side, opp_glass, _ = st
        if bounces == 0:
            # Left court without bouncing legally on opponent's floor first -> out / serve fault
            if phase == 'serve':
                _serve_fault_transition(nxt, w, hitter, p_first, p_second)
            else:
                _add(nxt, ('ended', other_team(hitter), 'out'), w)
        else:
            # Left court after a legal bounce on opponent's floor
            if phase == 'serve':
                # [to check: serve exiting door is let if out-of-court play allowed, fault otherwise]
                if allow_out_of_court:
                    _add(nxt, ('let',), w)
                else:
                    _serve_fault_transition(nxt, w, hitter, p_first, p_second)
            elif allow_out_of_court:
                _add(nxt, ('live', hitter, phase, 1, net_touched, s_side, opp_glass, True), w)
            else:
                _add(nxt, ('ended', hitter, 'not_returned'), w)
    return nxt


def _resolve_end_of_contacts(dist, point, allow_out_of_court, missing):
    """Resolve any probability mass still in live states after the final contact."""
    followed_for = point.get('followed_for')
    followed_for = None if followed_for is None else max(0.0, float(followed_for))
    played_on = point.get('played_on')
    ball_left_picture = bool(point.get('ball_left_picture', False))
    exited_court = bool(point.get('exited_court', False))

    if exited_court:
        p_first, p_second = _resolve_serve_number(point)
        dist = _apply_exited_court(dist, allow_out_of_court, p_first, p_second)

    out = {}
    noted_b0 = noted_b1_play = noted_b1_pic = noted_b1_short = noted_b1_open = False

    for st, w in dist.items():
        if _is_terminal(st):
            _add(out, st, w)
            continue
        if st[0] == 'before_first_hit':
            _add(out, ('unknown',), w)
            if not noted_b0:
                missing.append('no deciding racket hit or landing contact was seen')
                noted_b0 = True
            continue
        _, hitter, phase, bounces, net_touched, _, _, left_court = st
        if bounces == 0:
            p_stays = net_touched if isinstance(net_touched, float) else 0.0
            if p_stays > 0.0:
                p_first, p_second = _resolve_serve_number(point)
                if phase == 'serve':
                    _serve_fault_transition(out, w * p_stays, hitter, p_first, p_second)
                else:
                    _add(out, ('ended', other_team(hitter), 'net'), w * p_stays)
            if 1.0 - p_stays > 0.0:
                _add(out, ('unknown',), w * (1.0 - p_stays))
                if not noted_b0:
                    if net_touched:
                        missing.append('ball touched the net tape but which side it fell on was not seen')
                    else:
                        missing.append('ball was lost after a racket hit; where it landed was not seen')
                    noted_b0 = True
            continue

        # bounces == 1
        if phase == 'serve' and net_touched:
            if ball_left_picture:
                _add(out, ('let',), w * 0.6)
                _add(out, ('unknown',), w * 0.4)
                if not noted_b1_pic:
                    missing.append('ball left the picture after serve net-in bounce (wire fence touch not ruled out)')
                    noted_b1_pic = True
            elif played_on is False and (followed_for is None or followed_for >= 1.2):
                p_let = 1.0 if (followed_for is not None and followed_for >= 1.2) else 0.85
                _add(out, ('let',), w * p_let)
                _add(out, ('unknown',), w * (1.0 - p_let))
                if p_let < 0.99 and not noted_b1_short:
                    missing.append('follow duration after serve net-in bounce is unknown')
                    noted_b1_short = True
            elif played_on is True:
                _add(out, ('let',), w * 0.5)
                _add(out, ('unknown',), w * 0.5)
            else:
                p_let = (1.0 - math.exp(-((followed_for / FOLLOW_TAU) ** 2))) if followed_for is not None else 0.7
                p_let = min(0.95, p_let)
                _add(out, ('let',), w * p_let)
                _add(out, ('unknown',), w * (1.0 - p_let))
                if not noted_b1_short:
                    missing.append('ball was not followed long enough after serve net-in bounce to rule out wire fence')
                    noted_b1_short = True
            continue

        # Normal rally or legal serve after 1 bounce, no 2nd bounce observed
        if played_on is True:
            _add(out, ('unknown',), w)
            if not noted_b1_play:
                missing.append('players played on after the bounce; the return hit was not seen')
                noted_b1_play = True
        elif ball_left_picture:
            # Never sure when ball left the camera picture while still live after 1 bounce
            p_nr = 0.70 if (played_on is False and followed_for is not None and followed_for >= 1.2) else 0.30
            _add(out, ('ended', hitter, 'not_returned'), w * p_nr)
            _add(out, ('unknown',), w * (1.0 - p_nr))
            if not noted_b1_pic:
                missing.append('ball left the picture after the bounce; a return or second bounce was not seen')
                noted_b1_pic = True
        elif played_on is False:
            if followed_for is None:
                p_nr = 0.70
                if not noted_b1_short:
                    missing.append('follow duration after the bounce is unknown; second bounce not seen')
                    noted_b1_short = True
            else:
                p_nr = 1.0 - math.exp(-((followed_for / FOLLOW_TAU) ** 2))
                if p_nr < SURE_THRESHOLD and not noted_b1_short:
                    missing.append(f'ball was only followed for {followed_for:.2f} s after the bounce; second bounce not seen')
                    noted_b1_short = True
            _add(out, ('ended', hitter, 'not_returned'), w * p_nr)
            _add(out, ('unknown',), w * (1.0 - p_nr))
        else:
            # played_on is None (don't know if players stopped playing)
            if followed_for is None:
                p_nr = 0.0
                if not noted_b1_open:
                    missing.append('no second bounce, return, follow duration, or play-stop status after the bounce')
                    noted_b1_open = True
            else:
                # Cap below SURE_THRESHOLD because we do not know whether play stopped
                p_nr = 0.85 * (1.0 - math.exp(-((followed_for / FOLLOW_TAU) ** 2)))
                if not noted_b1_open:
                    missing.append('second bounce not seen and whether play stopped is unknown')
                    noted_b1_open = True
            _add(out, ('ended', hitter, 'not_returned'), w * p_nr)
            _add(out, ('unknown',), w * (1.0 - p_nr))

    return out


# ---------------------------------------------------------------- weak evidence & output
def _apply_weak_evidence(m_A, m_B, m_open, m_not_ended, weak, evidence, players):
    """Apply optional weak evidence (`behaviour`, `change_of_ends`, `new_server`).

    Rules:
      - A racket tap between partners moves NOTHING (partners tap after won AND lost points).
      - Non-tap behaviour may only nudge `m_open` (what the ball left open), can never
        overturn a ball call, and can never make a call sure.
      - `change_of_ends` and `new_server` confirm that a game (and thus a point) ended
        (nudging `p_ended` only), never who won.
    """
    p_A_ball = m_A + 0.5 * m_open
    p_B_ball = m_B + 0.5 * m_open
    ended_mass_ball = m_A + m_B + m_open
    if ended_mass_ball > 0.0:
        ball_p_win_A = p_A_ball / ended_mass_ball
    else:
        ball_p_win_A = 0.5

    p_win_A = ball_p_win_A
    p_ended = 1.0 - m_not_ended

    if not isinstance(weak, dict):
        return p_win_A, p_ended

    # 1. Behaviour (dict or list of dicts)
    beh_raw = weak.get('behaviour')
    beh_list = beh_raw if isinstance(beh_raw, list) else ([beh_raw] if isinstance(beh_raw, dict) else [])
    for b in beh_list:
        if not isinstance(b, dict):
            continue
        kind = str(b.get('kind') or '').strip().lower()
        if kind in RACKET_TAP_KINDS:
            evidence.append('racket tap ignored (partners tap after won and lost points)')
            continue
        w_team = norm_team(b.get('winner'), players)
        if w_team not in TEAMS:
            continue
        raw_p = float(b.get('p', 0.65))
        raw_p = min(WEAK_MAX_STRENGTH, max(0.5, raw_p))
        if raw_p <= 0.5 or m_open <= 1e-9:
            if m_open <= 1e-9:
                evidence.append(f'weak behaviour ({kind or "reaction"}) not applied: ball contacts already decided')
            continue
        # Never overturn or weaken a clear ball lean
        if m_A > m_B + 0.05 and w_team == 'B':
            evidence.append(f'weak behaviour ({kind or "reaction"} for B) ignored: conflicts with ball evidence for A')
            continue
        if m_B > m_A + 0.05 and w_team == 'A':
            evidence.append(f'weak behaviour ({kind or "reaction"} for A) ignored: conflicts with ball evidence for B')
            continue
        # Apply ONLY to the open mass `m_open`
        open_pA = raw_p if w_team == 'A' else (1.0 - raw_p)
        p_win_A = (m_A + m_open * open_pA) / ended_mass_ball
        evidence.append(f'weak behaviour ({kind or "reaction"} for {w_team}, p={raw_p:.2f}) nudged open ball mass')

    # 2. Change of ends / new server: confirms game/point ended, NEVER shifts winner
    if weak.get('change_of_ends'):
        p_ended = max(p_ended, 0.99 if p_ended >= 0.5 else min(0.95, p_ended + 0.45))
        evidence.append('change of ends confirms game ended (does not indicate winner)')
    if weak.get('new_server'):
        p_ended = max(p_ended, 0.99 if p_ended >= 0.5 else min(0.95, p_ended + 0.45))
        evidence.append('new server confirms game ended (does not indicate winner)')

    return p_win_A, min(1.0, max(0.0, p_ended))


def to_decode_obs(point, result):
    """Build a single point observation dict compatible with `scripts/score/decode.decode()`."""
    players = point.get('players')
    ends = _parse_ends(point)
    obs = {
        'win': float(result['p_win']['A']),
        'real': float(result['p_ended']),
    }
    contacts = point.get('contacts') or []
    start = point.get('start')
    end = point.get('end')
    if start is None and contacts:
        ts = [float(c['t']) for c in contacts if c.get('t') is not None]
        if ts:
            start = min(ts)
            if end is None:
                end = max(ts)
    if start is not None:
        obs['start'] = float(start)
    if end is not None:
        obs['end'] = float(end)

    srv_vec, srv_pA = _server_info(point, players)
    if srv_vec is not None:
        obs['server'] = srv_vec
    elif srv_pA is not None:
        obs['server_team'] = srv_pA

    if srv_pA is not None and ends is not None:
        obs['near'] = srv_pA if ends['near'] == 'A' else (1.0 - srv_pA)

    ss = point.get('serve_side')
    if isinstance(ss, str):
        u = ss.strip().upper()
        if u in ('R', 'RIGHT'):
            obs['side'] = 0.99
        elif u in ('L', 'LEFT'):
            obs['side'] = 0.01
    elif isinstance(ss, (int, float)) and not isinstance(ss, bool):
        obs['side'] = float(ss)

    if point.get('call') is not None:
        obs['call'] = point['call']
    if point.get('pause') is not None:
        obs['pause'] = float(point['pause'])
    return obs


def _dedup(seq):
    seen, out = set(), []
    for item in seq:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ---------------------------------------------------------------- public entrypoint
def evaluate_point(point, sure_threshold=SURE_THRESHOLD, miss_rate=0.0):
    """Evaluate one padel point from its metadata and ordered list of ball contacts.

    Args:
        point: dict with keys:
          - `ends`: {'near': 'A'|'B', 'far': 'B'|'A'} (or `near_team`: 'A'|'B')
          - `contacts`: ordered list of contact dicts (`t`, `kind`, `who`, `who_p`,
            `x`/`y`/`z` or `pos`, `sx`/`sy`/`sz` or `std`, `conf`, `kind_probs`,
            `duration`/`t_end` for `unseen`, `is_serve`, `exited_court`)
          - optional `server`, `serve_side`, `serve_number` (1, 2, or None),
            `starts_with_serve`, `allow_out_of_court` (default False), `players`,
            `followed_for`, `played_on`, `ball_left_picture`, `exited_court`,
            `weak` ({`behaviour`, `change_of_ends`, `new_server`}),
            `start`, `end`, `call`, `pause`, `miss_rate` (unflagged silent-drop rate).
        sure_threshold: probability threshold for marking a call `sure` (default 0.99).
        miss_rate: optional unflagged silent contact-drop probability in [0, 1] (default 0.0;
            also read from `point.get('miss_rate')` if provided). When > 0, transitions that
            a single silent missed contact can flip (e.g. glass/fence before floor, or a
            serve ending without an observed net touch) shift `miss_rate` mass to `unknown`.

    Returns:
        dict with keys: `ended`, `p_ended`, `reason`, `reason_probs`, `p_win`,
        `ball_p_win`, `winner`, `sure`, `sure_threshold`, `evidence`, `missing`,
        `decode_obs`.
    """
    evidence = []
    missing = []
    players = point.get('players')
    ends = _parse_ends(point)
    contacts = list(point.get('contacts') or [])
    allow_out_of_court = bool(point.get('allow_out_of_court', False))

    if ends is None:
        missing.append('court ends (which team is at the near vs far end) are missing')
        res = {
            'ended': False,
            'p_ended': 0.5,
            'reason': 'unknown',
            'reason_probs': {r: (1.0 if r == 'unknown' else 0.0) for r in REASONS},
            'p_win': {'A': 0.5, 'B': 0.5},
            'ball_p_win': {'A': 0.5, 'B': 0.5},
            'winner': None,
            'sure': False,
            'sure_threshold': float(sure_threshold),
            'evidence': [],
            'missing': _dedup(missing),
        }
        res['decode_obs'] = to_decode_obs(point, res)
        return res

    team_end = {ends['near']: 'near', ends['far']: 'far'}
    p_first, p_second = _resolve_serve_number(point)
    eff_miss = float(point.get('miss_rate', miss_rate) or 0.0)
    eff_miss = min(1.0, max(0.0, eff_miss))

    dist = {('before_first_hit',): 1.0}
    seen_racket = False
    seen_prior_in_court_bounce = False
    prev_hit_t = None

    for idx, c in enumerate(contacts):
        kind = c.get('kind')
        conf = float(c.get('conf', 1.0))
        conf = min(1.0, max(0.0, conf))
        if kind != 'unseen' and 0.0 < conf < 0.99:
            # Record uncertain existence if live mass is present
            if any(not _is_terminal(s) for s in dist):
                missing.append(f'uncertain {kind} contact at index {idx} (conf={conf:.2f})')

        # Kind probability mixture (defaults to {kind: 1.0})
        kp = c.get('kind_probs')
        if isinstance(kp, dict) and kp:
            tot_kp = sum(max(0.0, float(v)) for v in kp.values())
            if tot_kp > 0.0:
                kind_mix = {k: max(0.0, float(v)) / tot_kp for k, v in kp.items() if float(v) > 0.0}
                if len(kind_mix) > 1 and any(not _is_terminal(s) for s in dist):
                    parts = ', '.join(f'{k}={v:.2f}' for k, v in sorted(kind_mix.items()))
                    missing.append(f'ambiguous contact kind at index {idx} ({parts})')
            else:
                kind_mix = {kind: 1.0}
        else:
            kind_mix = {kind: 1.0}

        is_first_racket = (not seen_racket) and ('racket' in kind_mix)
        live_before = sum(w for s, w in dist.items() if not _is_terminal(s))

        if kind == 'unseen' and not kp:
            # Unseen gaps always apply directly (conf controls probability the gap occurred)
            if conf >= 1.0:
                dist = _step_single_kind(
                    dist, 'unseen', c, idx, point, ends, players, team_end,
                    p_first, p_second, False, prev_hit_t, seen_prior_in_court_bounce, allow_out_of_court, evidence, missing,
                )
            elif conf > 0.0:
                d_yes = _step_single_kind(
                    dist, 'unseen', c, idx, point, ends, players, team_end,
                    p_first, p_second, False, prev_hit_t, seen_prior_in_court_bounce, allow_out_of_court, evidence, missing,
                )
                merged = {}
                for s, w in dist.items():
                    _add(merged, s, w * (1.0 - conf))
                for s, w in d_yes.items():
                    _add(merged, s, w * conf)
                dist = merged
        else:
            merged = {}
            if conf < 1.0:
                for s, w in dist.items():
                    _add(merged, s, w * (1.0 - conf))
            if conf > 0.0:
                for k_i, pk_i in kind_mix.items():
                    d_k = _step_single_kind(
                        dist, k_i, c, idx, point, ends, players, team_end,
                        p_first, p_second, is_first_racket, prev_hit_t, seen_prior_in_court_bounce, allow_out_of_court, evidence, missing,
                    )
                    for s, w in d_k.items():
                        _add(merged, s, w * conf * pk_i)
            dist = merged

        if c.get('exited_court'):
            dist = _apply_exited_court(dist, allow_out_of_court, p_first, p_second)

        if not seen_racket and 'floor' in kind_mix and conf >= 0.5:
            _, fy, _, _, _, _ = _pos_std(c)
            if fy is not None and NEAR_SERVICE_Y <= fy <= FAR_SERVICE_Y:
                seen_prior_in_court_bounce = True

        if 'racket' in kind_mix and conf >= 0.5:
            seen_racket = True
            if c.get('t') is not None:
                prev_hit_t = float(c['t'])

        # Check for post-end rally continuation contradiction: if almost all live mass just
        # terminated at `idx`, yet later contacts show a live rally continuing, flag dropped contact.
        live_after = sum(w for s, w in dist.items() if not _is_terminal(s))
        if live_before > 0.05 and live_after < 0.05:
            ended_reasons = {s[2] for s in dist if s[0] == 'ended'}
            if kind == 'racket' and 'not_returned' in ended_reasons:
                ended_reasons.add('serve_volley')
            if kind in ('glass', 'fence') and (any(s[0] == 'first_serve_fault' for s in dist) or 'serve_fault' in ended_reasons):
                ended_reasons.add('serve_glass_or_fence')
            if kind == 'floor' and 'two_bounces' in ended_reasons:
                # Detect if this two_bounces came via a comeback onto the hitter's own half
                _, fy, _, _, _, _ = _pos_std(c)
                for s in dist:
                    if s[0] == 'ended' and s[2] == 'two_bounces' and fy is not None:
                        if (team_end[s[1]] == 'near') == (fy < NET_Y):
                            ended_reasons.add('comeback')
                            break
            if _has_rally_continuation(contacts, idx, ended_reasons, ends, players):
                # Contradicted end: move ended/non-unknown terminal mass into unknown
                unk_dist = {}
                for s, w in dist.items():
                    _add(unk_dist, ('unknown',), w)
                dist = unk_dist
                missing.append(f'later rally contacts contradict point end at contact {idx} (possible missed contact)')
                break

    # Resolve any remaining live states after the final contact
    dist = _resolve_end_of_contacts(dist, point, allow_out_of_court, missing)

    # If the caller reports a nonzero silent contact-drop rate (`miss_rate`), discount
    # outcomes that a single silently missed contact (e.g. a missed bounce before glass, or
    # a missed net touch on a serve) can flip.
    if eff_miss > 0.0:
        vuln_reasons = {'glass_or_fence_before_floor', 'serve_fault', 'out'}
        had_serve = any(c.get('is_serve') for c in contacts) or point.get('serve_number') is not None
        if had_serve:
            vuln_reasons.update(('two_bounces', 'not_returned'))
        discounted = {}
        any_disc = False
        for st, w in dist.items():
            if (st[0] == 'ended' and st[2] in vuln_reasons) or st[0] == 'first_serve_fault':
                _add(discounted, st, w * (1.0 - eff_miss))
                _add(discounted, ('unknown',), w * eff_miss)
                any_disc = True
            else:
                _add(discounted, st, w)
        dist = discounted
        if any_disc and eff_miss >= 0.01:
            missing.append(f'ball finder silent contact-miss rate ({eff_miss:.2f}) leaves a missed bounce or net touch possible')

    # Normalize total mass for numerical hygiene
    tot = sum(dist.values())
    if tot > 0.0:
        dist = {s: w / tot for s, w in dist.items()}
    else:
        dist = {('unknown',): 1.0}

    # Aggregate probabilities over outcomes and reasons
    reason_probs = {r: 0.0 for r in REASONS}
    m_A = 0.0
    m_B = 0.0
    m_open = 0.0
    m_let = 0.0
    m_first_flt = 0.0

    for st, w in dist.items():
        tag = st[0]
        if tag == 'ended':
            _, winner, rsn = st
            reason_probs[rsn] += w
            if winner == 'A':
                m_A += w
            else:
                m_B += w
        elif tag == 'let':
            reason_probs['let'] += w
            m_let += w
        elif tag == 'first_serve_fault':
            reason_probs['serve_fault'] += w
            m_first_flt += w
        else:
            reason_probs['unknown'] += w
            m_open += w

    m_not_ended = m_let + m_first_flt
    ended_mass = m_A + m_B + m_open
    ball_p_win_A = ((m_A + 0.5 * m_open) / ended_mass) if ended_mass > 1e-12 else 0.5
    ball_p_win_B = 1.0 - ball_p_win_A

    # Ball-only sureness check (weak evidence can NEVER make a call sure)
    ball_p_ended = 1.0 - m_not_ended
    p_win_A, p_ended = _apply_weak_evidence(
        m_A, m_B, m_open, m_not_ended, point.get('weak'), evidence, players,
    )
    p_win_B = 1.0 - p_win_A

    # Primary reason
    best_reason = max(REASONS, key=lambda r: reason_probs[r])

    # Determine ended / winner / sure
    if m_not_ended > 0.5 and p_ended < 0.5:
        ended = False
        winner = None
        p_win_A, p_win_B = 0.5, 0.5
        ball_p_win_A, ball_p_win_B = 0.5, 0.5
        # Sure non-end only for clean let or clean 1st-serve fault (never for unknown)
        sure = (best_reason == 'let' and m_let >= sure_threshold) or (
            best_reason == 'serve_fault' and m_first_flt >= sure_threshold
        )
        if best_reason == 'let':
            evidence.append(f'serve touched net and landed in service box without wire fence (p={m_let:.3f})')
        elif best_reason == 'serve_fault':
            evidence.append(f'first-serve fault does not end the point (p={m_first_flt:.3f})')
    else:
        # Check if point actually had no end (e.g. played_on=True -> m_open == 1.0 and played_on True)
        if point.get('played_on') is True and m_A + m_B < 0.5:
            ended = False
            p_ended = min(p_ended, 0.25)
            winner = None
            sure = False
        else:
            weak_d = point.get('weak') if isinstance(point.get('weak'), dict) else {}
            ended = bool(p_ended >= 0.5 and (m_A + m_B > 0.0 or weak_d.get('change_of_ends') or weak_d.get('new_server')))
            if not ended and m_open >= 0.5:
                p_ended = 0.5 if not weak_d.get('change_of_ends') and not weak_d.get('new_server') else p_ended
            if p_win_A > p_win_B + 1e-12:
                winner = 'A'
            elif p_win_B > p_win_A + 1e-12:
                winner = 'B'
            else:
                winner = None
            # Joint ball-only probability P(ended AND winner) must reach sure_threshold
            p_ball_joint = ball_p_ended * max(ball_p_win_A, ball_p_win_B)
            sure = bool(ended and best_reason != 'unknown' and p_ball_joint >= sure_threshold)
            if winner and best_reason != 'unknown':
                evidence.append(f'ball contacts indicate team {winner} won via {best_reason} (p={max(ball_p_win_A, ball_p_win_B):.3f})')

    if not sure and not missing:
        if m_open > 0.01:
            missing.append('ball contacts leave the ending open')
        elif m_not_ended > 0.5:
            missing.append(f'non-end probability {max(m_let, m_first_flt):.3f} is below sure threshold {sure_threshold:.2f}')
        elif m_not_ended > 0.01 and ended:
            missing.append('cannot rule out let or first-serve fault')
        else:
            missing.append(f'ball-only probability {ball_p_ended * max(ball_p_win_A, ball_p_win_B):.3f} is below sure threshold {sure_threshold:.2f}')

    res = {
        'ended': ended,
        'p_ended': float(p_ended),
        'reason': best_reason,
        'reason_probs': {r: float(reason_probs[r]) for r in REASONS},
        'p_win': {'A': float(p_win_A), 'B': float(p_win_B)},
        'ball_p_win': {'A': float(ball_p_win_A), 'B': float(ball_p_win_B)},
        'winner': winner,
        'sure': sure,
        'sure_threshold': float(sure_threshold),
        'evidence': _dedup(evidence),
        'missing': [] if sure else _dedup(missing),
    }
    res['decode_obs'] = to_decode_obs(point, res)
    return res
