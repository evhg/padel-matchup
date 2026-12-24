"""Padel point-end rules from an ordered list of ball contacts, with honest uncertainty.

This module sits between a 3D ball/contact finder and `decode.py`. It takes one point's
metadata (server, court ends, optional weak evidence) and an ordered list of ball contacts
(each with position, standard deviation, confidence, optional `link_p`, and unseen gaps)
and computes:
  - whether the point ended (`ended`, `p_ended`),
  - how it ended (`reason` from a fixed list, plus `reason_probs`),
  - who won (`p_win` for teams `'A'` and `'B'`, matching `decode.py`),
  - whether the call is sure (`sure`, default threshold 0.99 for a running score),
  - what evidence carried the call (`evidence`), and when not sure, what is missing (`missing`),
  - a `decode_obs` dict ready to pass directly into `decode.decode()`.

Why `SURE_THRESHOLD = 0.99`?
  `decode.py` gates the running score at 0.99 expected accuracy (`gate_share=0.99`,
  `gate_point=0.99`). A confident wrong call is the worst outcome: requiring the ball-proven
  probability of the called outcome to be >= 0.99 means fewer than 1 in 100 sure calls may
  be wrong (on a 1D Gaussian line call, this corresponds to distance >= 2.326 * sigma).

Honest silent-miss accounting (`miss_rate` and `link_p`):
  A single silently missed contact (e.g. a missed bounce before glass, a missed racket return
  off the glass creating a fake comeback, or a missed net touch turning a let into an ace)
  can flip the winner. Therefore `miss_rate` has NO default: if `miss_rate` is not provided
  (as a single float or a dict per kind: floor, racket, glass, fence, net, body), `sure` is
  always False and `missing` explains why.
  To keep the sure share high when a finder occasionally misses contacts, each contact may
  carry `link_p` (and the point may carry top-level `link_p` for the stretch after the last
  contact): the probability that NO contact was missed in the preceding flight stretch (from
  a physical trajectory fit). Where `link_p` is present, `1 - link_p` replaces `miss_rate`
  on that stretch; where `link_p` is absent, `miss_rate` is used.

Court geometry (standard FIP padel court, metres):
  - Width:  x in [0, 10], centre service line at x = 5.0.
  - Length: y in [0, 20], net at y = 10.0.
      * Near half: y in [0, 10), near back glass at y = 0.0.
      * Far half:  y in (10, 20], far back glass at y = 20.0.
  - Court dimension tolerance: `COURT_TOLERANCE_FRAC = 0.005` (0.5%: up to 10 cm on 20 m
    length, 5 cm on 10 m width per FIP rules; not added to `sx`/`sy` automatically).
  - Net height: 0.88 m at the centre (x = 5.0), rising linearly to 0.92 m at the posts
    (x = 0.0 and x = 10.0).
  - Service lines: 6.95 m from the net (near service line y = 3.05 m; far service line
    y = 16.95 m).

Uncertainty formula (1D Gaussian line / region probability):
  For a contact coordinate with mean `v` and standard deviation `s > 0`, the probability
  that the true coordinate lies in `[lo, hi]` is:
      P(lo <= V <= hi) = Phi((hi - v) / s) - Phi((lo - v) / s),
  where Phi(z) = 0.5 * (1 + erf(z / sqrt(2))).
  For a 2D box `[x0, x1] x [y0, y1]`, assuming independent x and y errors:
      P(in box) = P(x0 <= X <= x1) * P(y0 <= Y <= y1).
  Lines are 5 cm wide and count as good (FIP Rule 7c); the contact patch adds ~1-2 cm and is
  not separately modelled, so distance `d` from the outer edge maps directly via Phi(d / sigma).

What is NOT judged here (cannot be seen from ball contacts alone):
  - A player or racket touching the net.
  - A deliberate double hit or carry, or both partners hitting the ball (accidental single-motion
    double hits are legal; two consecutive same-team hits without a contact between go to `unknown`).
  - A thrown racket.
  - A foot fault or striking a serve above waist height.
  - Roof or overhead fixture touches.

Implemented padel rules (official FIP Rules of Padel, in force 1 January 2026):
  Rule 1 (Court & Lines):
    20 x 10 m court split at y = 10 m by the net. Lines belong to the area they bound (Rule 7.1c).
  Rule 2 (Two Serves & Serve Delivery):
    Up to two serves per point (first serve, then second serve; Rule 9.2b/c, Rule 13.1q). A
    first-serve fault does not end the point; a second-serve fault (double fault) loses the
    point for the serving team. A single contact list may hold multiple serves (fault then
    second serve, let then replay, or double fault): a later racket contact with `is_serve=True`
    restarts from serve 2 after a first-serve fault or the same serve number after a let. Any
    non-serve racket contact after a let or first-serve fault (when no dominant live branch
    exists) yields `unknown`.
  Rule 3 (Serve Target Box, Net Serve / Let, Body, Wire Fence, and Exits):
    A serve must clear the net and bounce first inside the diagonally opposite service box (Rule 6.5):
      - Near end (y < 10): right ('R', x > 5) -> x in [0, 5], y in [10, 16.95];
        left ('L', x < 5) -> x in [5, 10], y in [10, 16.95].
      - Far end (y > 10): right ('R', x < 5) -> x in [5, 10], y in [3.05, 10];
        left ('L', x > 5) -> x in [0, 5], y in [3.05, 10].
    - Misses box (Rule 7.1c), hits glass/fence before bouncing, hits net and fails to cross or
      lands out, or hits the server or server's partner without a net touch (Rule 7.1d): service fault.
    - Touches the net or supporting posts and lands in the diagonal service box (Rule 9.1a):
      `"net"` (let, replay) as long as it does not touch the metallic fence before the second
      bounce (in the 2026 FIP rules, there is no gate-exit exception for a net serve: a net
      serve landing in the box without hitting the wire fence is simply `"net"` / replay).
      If a serve after touching the net or posts hits ANY player (Rule 9.1b) or lands in the
      box and is played or hits a player before touching the fence (Rule 9.1a): `"net"` (replay).
    - Without a net touch, hitting a receiving player or their racket before bouncing gives the
      server the point (Rule 8.5: `body` or `not_returned`).
    - After a legal bounce in the service box: glass is fine; touching the wire fence before
      the second bounce is a service fault (Rule 7.1e, even after glass).
    - Leaving the court after bouncing in the service box without a net touch (`exited_court=True`, `exit_via`):
        * Outside play authorized (Rule 13.1e, 16): `'back_wall'` wins at once for server;
          `'door'` or `'fence'` stays live (server wins on 2nd bounce or opponent error;
          receiver may return from outside); `None` splits so calls depending on it are not sure.
        * No outside play authorized: `'door'` is a serve fault (Rule 7.1f); `'fence'` or
          `'back_wall'` is NOT a fault and wins at once for server (Rule 7.1f + Rule 13.1d);
          `None` splits fault vs win so the call is not sure.
  Rule 4 (Rally — Own Side, Own Glass, Own Fence, and Net):
    Playing off the hitter's own glass wall so the ball crosses the net is legal (Rule 14.1b).
    Hitting the hitter's own wire fence before crossing is a fault (`glass_or_fence_before_floor`,
    Rule 13.1l). Dropping onto the hitter's own floor before crossing loses the point (`own_floor`,
    Rule 13.1l; or `net` if the ball touched the net first). Clipping the net or posts and
    crossing stays in play (Rule 14.1e). Volleying a ball clearly on the opponent's side of the
    net before it crosses -> `unknown` (Rule 13.1f reach-over fault possible).
  Rule 5 (Rally — First Bounce on Opponents' Side):
    After crossing, a rally shot must bounce on the opponents' floor inside the court before
    touching their glass or wire fence (`glass_or_fence_before_floor`, Rule 13.1g/13.1h) or
    landing outside the court (`out`). After one legal bounce, opponents' glass and wire fence
    are legal (Rule 14.1c).
  Rule 6 (Two Bounces & Comeback Shots):
    A second floor bounce before the receiving team returns the ball loses the point for the
    receiving team (`two_bounces`, Rule 13.1c), including a comeback smash rebounding off
    opponents' glass back over the net (Rule 14.1g). Comebacks are always treated as vulnerable
    to a missed opponent racket hit.
  Rule 7 (Rally — Ball Leaving the Court):
    Leaving the court without bouncing legally on opponents' floor first -> `out`.
    Leaving after a legal bounce: without outside play, hitter wins at once (`not_returned`,
    Rule 13.1d). With outside play authorized (Rule 13.1e, 14.1j, 16): `'back_wall'` wins at
    once for hitter; `'door'` or `'fence'` stays live until 2nd bounce or return; `exit_via=None`
    splits so calls depending on `exit_via` are not sure.
  Rule 8 (Body Touch in a Rally):
    A live ball touching any player's body or clothing (on the fly or after one bounce)
    immediately loses the point for that player's team (`body`, Rule 13.1j/13.1k/14.1a).
  Rule 9 (Touching a Ball Heading Out):
    A player's racket touching a live ball heading out keeps it live and makes that player the
    new hitter.
  Rule 10 (Order, Double Finds, Gaps, and Unreturned Balls):
    Contacts are sorted by `t`. Same-kind finds close in time and space are merged into one
    contact taking the higher `conf` (never the product). Different-kind contacts within 1.5
    frames (`1.5 * frame_dt`) are evaluated in both orders at 50% each. Live `unseen` gaps
    shift probability mass to `unknown`, strictly lowering confidence. After one legal bounce
    with no observed 2nd bounce, `not_returned` requires continuous in-view follow (`followed_for`,
    `played_on=False`, not `ball_left_picture`). `played_on=True` never gives a sure end.
    A hit k that the other team answered across the net, and whose answer k+1 the first team answered too (k+2), lets the
    rules drop the doubt from before it, for the price `eps` and as far as both answers are certain (`_forget_start`,
    `_settle`). An end that was seen before k stays in the sum. For the last exchange ONE answer is enough, for the higher price
    `eps1` (`_last_exchange`). Three or more bounces that fit one ball that nobody touched say only that no hit is hidden between
    them: `link_p` inside the row goes up to that chance, and nothing else changes (`_train`, `_with_train`). Play had stopped by
    `t_stop`: contacts after it are not rally contacts, and it proves nothing about those before it (`_with_t_stop`). A hit after it
    may still be the return of a ball that is up. Where one wrong contact would turn the
    outcome, the call stays open (`_one_contact_doubt`). README.md says what stays open.
  Rule 11 (Weak Evidence & Scoring Scope):
    Non-tap behaviour nudges only open ball mass (combined in log-odds, capped below sure),
    never overturns a ball call, and never creates a sure call. Partner racket taps move
    nothing. `change_of_ends` and `new_server` move `p_ended` only, never `p_win`, and conflict
    with a sure `let`/`first_serve_fault`. Scoring progression belongs to `decode.py`.
"""
import copy
import math

# ---------------------------------------------------------------- constants
TEAMS = ('A', 'B')
PLAYERS = ('A1', 'A2', 'B1', 'B2')

COURT_WIDTH = 10.0
COURT_LENGTH = 20.0
COURT_TOLERANCE_FRAC = 0.005  # FIP 0.5% court dimension tolerance (0.10 m on length, 0.05 m on width)
NET_Y = 10.0
NET_H_CENTER = 0.88
NET_H_POST = 0.92
NET_CLEAR_MARGIN = 0.06  # ball radius (~3.3 cm) + tape thickness: below h_net - 0.06 cannot cross
SERVICE_DIST = 6.95
NEAR_SERVICE_Y = NET_Y - SERVICE_DIST   # 3.05 m
FAR_SERVICE_Y = NET_Y + SERVICE_DIST    # 16.95 m
CENTER_X = 5.0

SURE_THRESHOLD = 0.99
DEFAULT_FRAME_DT = 1.0 / 59.94          # 59.94 fps default frame time (s)
CLOSE_ORDER_FRAMES = 1.5                # different-kind contacts closer than 1.5 frames branch 50/50
DUP_MAX_FRAMES = 5.0                    # same-kind contacts within 5 frames & DUP_MAX_DIST_M merge into 1
DUP_MAX_S = 0.10                        # ... and never more than 0.10 s apart (at 30 fps 5 frames are 0.167 s: a real low second bounce)
DUP_MAX_DIST_M = 0.60                   # max spatial distance (m) to merge a duplicate same-kind find

# Guesses to be measured on film (both exposed as optional inputs to evaluate_point):
UNSEEN_LAMBDA = 2.0      # 1/s hazard rate of a hidden decisive event during a live unseen span (guess; measure on film)
FOLLOW_TAU = 0.60        # s scale for P(not_returned) = 1 - exp(-(t / FOLLOW_TAU)^2) (guess; measure on film)

# Likelihood ratio of seeing play go on if the point had really stopped: players stop on a fault.
# It is used ONCE for the doubt about a serve fault, at the return of the serve (not once per hit:
# later hits are no new proof, and with no umpire people often hit a long serve back), and only when
# the ball evidence already favoured a good serve. It also scales the miss risk carried into each
# later rally hit. A guess: measure it on film (how often a dead ball is hit on) before trusting it.
PLAY_AFTER_SERVE_FAULT_LR = 0.10

# Forgetting before an answered hit (see `_forget_start`). The longest time between two hits of a live rally:
# measured 0.27 to 3.47 s on 173 pairs of IMG_7826 (development film). The speed is a limit of physics, not
# a sign of a tap-back: no padel shot averages 45 m/s from racket to racket.
VERIFIED_MAX_S = 3.5
VERIFIED_MAX_SPEED = 45.0

# What a sure call may rest on. One wrong contact must not make a confident wrong call, whatever `conf` the
# finder states for it. So where the outcome changes when ONE stated contact is wrong, that contact counts for
# at most 1 - ONE_CONTACT_DOUBT, and the call stays open. A guess at the size of the finder's present doubt
# (its `conf` stops at 0.97). The size does not matter to `sure`, as long as it is over 1 - SURE_THRESHOLD.
ONE_CONTACT_DOUBT = 0.03
# One bounce after the last hit, no second one, and nobody says whether they played on: the last hit is a winner, or it is
# the knock of a ball that was dead because the hit BEFORE it was the winner. The two lists are the same, and the winners
# are opposite. If 40% of the points have such a knock, half of them by the team that lost, the call is right in 0.6 of
# 0.8 = 0.75, and 0.75 = 0.5 + 0.5 / 2 (what is open counts as a coin). The share is a guess. `played_on` or `t_stop` settles it.
NOBODY_KNOWS_IF_PLAYED_ON = 0.5
# A ball that nobody touches (`_train`): the time to the next bounce is about TRAIN_RATIO of the time before it, along one line, at a
# speed that drops. Measured on the parts of 12 rows of bounces that fit, on one film (two rows are the same play): 38 ratios, median 0.81,
# standard deviation 0.163, all 38 used. 18 more ratios lie in parts that do not fit (a knock or a missing contact inside).
# Physics says the same: a ball keeps 0.73 to 0.76 of its speed in the drop test of the FIP and more in a slower bounce. The rest are guesses.
TRAIN_RATIO, TRAIN_RATIO_SD = 0.80, 0.163
TRAIN_TIME_SD = 0.012     # s: the error of one time between two bounces
TRAIN_FIRST_S = 1.0       # s: the longest first time of a train (measured: 0.39 to 0.84 s). In 1.0 s the ball rises 1.2 m; a live ball rises more, and a hit may hide there
TRAIN_SHORT_S = 0.15      # s: a ball that is up for less rises under 3 cm: it rolls, and such times say nothing
TRAIN_KEEPS, TRAIN_KEEPS_SD = 0.8, 0.2    # the share of its speed along the floor that a ball keeps in a bounce
TRAIN_UP_SD = (0.03, 0.10)                # s and share: how far the time to the next bounce is from 2 v / g, with v the speed up after the bounce (`vz_out`)
TRAIN_OTHER_S = 3.0       # s: when a hit lies between two bounces, each time up to this is as probable as the next ...
TRAIN_OTHER_M2 = 50.0     # m2: ... and each place in this area (4 m around the last bounce)
TRAIN_PRIOR = 0.5         # before the look at the times and places
GRAVITY = 9.81
SECOND_BOUNCE_S = 2.5     # s: a ball that bounced once is down again by then (it would go up at 12.3 m/s and rise 7.7 m; the fastest of 287 bounces of the film went up at 10.0 m/s, 2.03 s)
WALL_GAIN = 1.2          # a ball does not leave the glass or the fence faster than it came, all three directions together. The rest over 1.0 is for spin that turns into speed (a guess)
KIND_CONFUSIONS = {'floor': ('racket',), 'racket': ('floor',), 'net': ('fence',), 'fence': ('net', 'glass'), 'glass': ('fence',),
                   'body': ('racket',)}
DUST = 2.0                # live states that hold less than this are joined when only their miss risk differs (`_join_dust`). 2.0 joins all of them: weak contacts in a row otherwise double the states (60 of them filled 20 GB). 0 joins none, for the test that both give the same.
NET_DROP_S = 1.2          # s between two bounces of a ball that dropped at the net (a rebound of 1.7 m; the tape is at 0.92 m)

WEAK_MAX_STRENGTH = 0.78  # weak behaviour alone can never exceed this probability (never reaches 0.99)
REACH_SIGMA_Y = 0.35      # m uncertainty around y=10 when inferring team from y without explicit `who`

CONTACT_KINDS = ('racket', 'floor', 'glass', 'fence', 'net', 'body', 'unseen')
NON_UNSEEN_KINDS = ('racket', 'floor', 'glass', 'fence', 'net', 'body')
EXIT_VIAS = ('door', 'fence', 'back_wall')
REASONS = (
    'net',
    'out',
    'own_floor',
    'glass_or_fence_before_floor',
    'two_bounces',
    'not_returned',
    'body',
    'serve_fault',
    'let',
    'unknown',
)
RACKET_TAP_KINDS = frozenset(('racket_tap', 'tap', 'partner_tap', 'paddle_tap'))


# ---------------------------------------------------------------- math & safe parsing
def norm_cdf(z):
    """Standard normal CDF Phi(z) = 0.5 * (1 + erf(z / sqrt(2)))."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _safe_float(v):
    """Parse finite float; return (val, ok) where ok=False for non-numeric or NaN/Inf.
    Returns (None, True) when v is None."""
    if v is None:
        return None, True
    if isinstance(v, bool):
        return None, False
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None, False
    if not math.isfinite(f):
        return None, False
    return f, True


def p_interval(v, s, lo, hi):
    """P(lo <= V <= hi) for V ~ Normal(v, s^2). Returns None if v or s is None/invalid."""
    if v is None or s is None or s < 0.0:
        return None
    if s == 0.0:
        return 1.0 if (lo <= v <= hi) else 0.0
    p = norm_cdf((hi - v) / s) - norm_cdf((lo - v) / s)
    return min(1.0, max(0.0, p))


def p_half(y, sy, end):
    """P(Y on `end` half of the net y=10) for Y ~ Normal(y, sy^2). Returns None if y or sy is None/invalid."""
    if y is None or sy is None or sy < 0.0:
        return None
    if sy == 0.0:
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


def _norm_exit_via(val):
    if val is None:
        return None
    s = str(val).strip().lower()
    return s if s in EXIT_VIAS else None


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
    """Extract (x, y, z, sx, sy, sz, bad_fields) safely from a contact dict."""
    bad = []
    pos = c.get('pos')
    std = c.get('std')
    if pos is not None and not isinstance(pos, (list, tuple)):
        bad.append('pos')
        pos = None
    if std is not None and not isinstance(std, (list, tuple)):
        bad.append('std')
        std = None

    raw_x = c.get('x', pos[0] if pos and len(pos) > 0 else None)
    raw_y = c.get('y', pos[1] if pos and len(pos) > 1 else None)
    raw_z = c.get('z', pos[2] if pos and len(pos) > 2 else None)
    raw_sx = c.get('sx', std[0] if std and len(std) > 0 else None)
    raw_sy = c.get('sy', std[1] if std and len(std) > 1 else None)
    raw_sz = c.get('sz', std[2] if std and len(std) > 2 else None)

    x, ok = _safe_float(raw_x)
    if not ok:
        bad.append('x')
    y, ok = _safe_float(raw_y)
    if not ok:
        bad.append('y')
    z, ok = _safe_float(raw_z)
    if not ok:
        bad.append('z')
    sx, ok = _safe_float(raw_sx)
    if not ok or (sx is not None and sx < 0.0):
        bad.append('sx')
        sx = None
    sy, ok = _safe_float(raw_sy)
    if not ok or (sy is not None and sy < 0.0):
        bad.append('sy')
        sy = None
    sz, ok = _safe_float(raw_sz)
    if not ok or (sz is not None and sz < 0.0):
        bad.append('sz')
        sz = None
    return x, y, z, sx, sy, sz, bad


def _parse_miss_rate(mr_arg, point_mr, missing):
    """Parse `miss_rate` (no default). Accepts a single float or a dict per kind.
    Returns (mr_dict or None, is_valid_complete).
    """
    raw = mr_arg if mr_arg is not None else point_mr
    if raw is None:
        missing.append('miss_rate not provided (silent contact-drop risk is unknown)')
        return None, False
    if isinstance(raw, dict):
        out = {}
        ok_all = True
        for k in NON_UNSEEN_KINDS:
            if k not in raw or raw[k] is None:
                out[k] = None
                ok_all = False
            else:
                v, ok = _safe_float(raw[k])
                if not ok or v < 0.0 or v > 1.0:
                    out[k] = None
                    ok_all = False
                    missing.append(f'invalid miss_rate for {k!r}')
                else:
                    out[k] = v
        if not ok_all:
            missing.append('miss_rate dict is missing one or more contact kinds')
        return out, ok_all
    v, ok = _safe_float(raw)
    if not ok or v is None or v < 0.0 or v > 1.0:
        missing.append('invalid miss_rate value (must be in [0, 1])')
        return None, False
    return {k: v for k in NON_UNSEEN_KINDS}, True


def _stretch_miss_risk(c, vuln_kinds, mr_dict, missing, label=''):
    """Return (risk in [0, 1], known_bool) for missing a contact of `vuln_kinds` in the stretch
    leading into `c` (or point dict for the post-last-contact stretch).
    Uses `1 - link_p` when valid `link_p` is present; otherwise uses `mr_dict` for `vuln_kinds`.
    """
    if isinstance(c, dict) and 'link_p' in c and c.get('link_p') is not None:
        lp, ok = _safe_float(c.get('link_p'))
        if ok and 0.0 <= lp <= 1.0:
            return 1.0 - lp, True
        missing.append(f'invalid link_p {label}'.strip())
        return 0.5, False
    if mr_dict is None:
        return 0.0, False
    prod_ok = 1.0
    for k in vuln_kinds:
        mk = mr_dict.get(k)
        if mk is None:
            missing.append(f'miss_rate missing for contact kind {k!r}')
            return 0.5, False
        prod_ok *= (1.0 - mk)
    return min(1.0, max(0.0, 1.0 - prod_ok)), True


def _resolve_who(c, ends, players, missing=None, idx=None):
    """Return (who_dist, who_p_known) where who_dist = {'A': pA, 'B': pB, 'unknown': pU}.

    - Missing or NaN `who_p` on a bare team/player label sets `who_p_known=False` (caller
      must not mark sure when the call depends on this contact).
    - Cross-checks explicit `who` against court half `(y, sy)`: if they conflict while inside
      the court, routes to Bayes-fused posterior (or `unknown` if `who_p == 1.0`).
    """
    who = c.get('who')
    raw_wp = c.get('who_p')
    x, y, _, _, sy, _, bad_pos = _pos_std(c)

    def _check_pos_conflict(w_dist, wp_known):
        if ends is None or y is None or 'y' in bad_pos:
            return w_dist, wp_known
        if x is not None and (x < -0.2 or x > COURT_WIDTH + 0.2):
            return w_dist, wp_known
        eff_sy = math.hypot(sy if sy is not None else 0.0, REACH_SIGMA_Y)
        p_near = p_half(y, eff_sy, 'near')
        nt = ends['near']
        ft = ends['far']
        p_pos = {nt: 0.01 + 0.98 * p_near, ft: 0.01 + 0.98 * (1.0 - p_near)}
        top_t = 'A' if w_dist['A'] >= w_dist['B'] else 'B'
        if w_dist[top_t] > 0.5 and p_pos[top_t] < 0.15:
            uA = w_dist['A'] * p_pos['A']
            uB = w_dist['B'] * p_pos['B']
            if missing is not None:
                missing.append(f'who={top_t} conflicts with court position y={y:.2f} m at contact {idx}')
            # If caller claimed 100% certainty (other team == 0), a direct half contradiction is unknown
            if w_dist[other_team(top_t)] <= 0.0:
                return {'A': 0.0, 'B': 0.0, 'unknown': 1.0}, False
            tot = uA + uB
            if tot > 0.0:
                return {'A': uA / tot, 'B': uB / tot, 'unknown': 0.0}, wp_known
            return {'A': 0.0, 'B': 0.0, 'unknown': 1.0}, False
        return w_dist, wp_known

    if isinstance(who, dict):
        if 'A' in who or 'B' in who or 'a' in who or 'b' in who:
            pA, okA = _safe_float(who.get('A', who.get('a', 0.0)))
            pB, okB = _safe_float(who.get('B', who.get('b', 0.0)))
            if not okA or not okB or pA is None or pB is None or pA < 0.0 or pB < 0.0:
                if missing is not None:
                    missing.append(f'invalid who probability dict at contact {idx}')
                return {'A': 0.0, 'B': 0.0, 'unknown': 1.0}, False
            tot = pA + pB
            if tot > 1.0:
                return _check_pos_conflict({'A': pA / tot, 'B': pB / tot, 'unknown': 0.0}, True)
            return _check_pos_conflict({'A': pA, 'B': pB, 'unknown': max(0.0, 1.0 - tot)}, True)
        team = norm_team(who.get('team') or who.get('player'), players)
        p_raw = who.get('p', raw_wp)
        if team in TEAMS:
            if p_raw is None:
                if missing is not None:
                    missing.append(f'who_p missing at contact {idx}')
                return _check_pos_conflict({team: 1.0, other_team(team): 0.0, 'unknown': 0.0}, False)
            p, ok = _safe_float(p_raw)
            if not ok or p < 0.0 or p > 1.0:
                if missing is not None:
                    missing.append(f'who_p invalid/NaN at contact {idx}')
                return _check_pos_conflict({team: 1.0, other_team(team): 0.0, 'unknown': 0.0}, False)
            return _check_pos_conflict({team: p, other_team(team): 1.0 - p, 'unknown': 0.0}, True)
    else:
        team = norm_team(who, players)
        if team in TEAMS:
            if raw_wp is None:
                if missing is not None:
                    missing.append(f'who_p missing at contact {idx}')
                return _check_pos_conflict({team: 1.0, other_team(team): 0.0, 'unknown': 0.0}, False)
            p, ok = _safe_float(raw_wp)
            if not ok or p < 0.0 or p > 1.0:
                if missing is not None:
                    missing.append(f'who_p invalid/NaN at contact {idx}')
                return _check_pos_conflict({team: 1.0, other_team(team): 0.0, 'unknown': 0.0}, False)
            return _check_pos_conflict({team: p, other_team(team): 1.0 - p, 'unknown': 0.0}, True)

    # Infer from y position if ends and valid (y, sy) are known
    if ends and y is not None and sy is not None and 'y' not in bad_pos and 'sy' not in bad_pos:
        eff_sy = math.hypot(sy, REACH_SIGMA_Y)
        p_near = p_half(y, eff_sy, 'near')
        nt = ends['near']
        return {nt: p_near, other_team(nt): 1.0 - p_near, 'unknown': 0.0}, True
    return {'A': 0.0, 'B': 0.0, 'unknown': 1.0}, False


def _resolve_serve_side(point, first_racket, server_end, missing):
    """Return ({'R': pR, 'L': pL} or None on contradiction, side_known)."""
    ss = point.get('serve_side')
    if ss is None and isinstance(first_racket, dict):
        ss = first_racket.get('serve_side')

    explicit_pR = None
    if isinstance(ss, str):
        u = ss.strip().upper()
        if u in ('R', 'RIGHT'):
            explicit_pR = 1.0
        elif u in ('L', 'LEFT'):
            explicit_pR = 0.0
    elif ss is not None and not isinstance(ss, bool):
        f, ok = _safe_float(ss)
        if ok and 0.0 <= f <= 1.0:
            explicit_pR = f
        else:
            missing.append('invalid serve_side value')

    pos_pR = None
    if isinstance(first_racket, dict) and server_end in ('near', 'far'):
        x, _, _, sx, _, _, bad = _pos_std(first_racket)
        if x is not None and sx is not None and 'x' not in bad and 'sx' not in bad:
            p_gt5 = (1.0 if x > CENTER_X else (0.0 if x < CENTER_X else 0.5)) if sx == 0.0 else (1.0 - norm_cdf((CENTER_X - x) / sx))
            pos_pR = p_gt5 if server_end == 'near' else (1.0 - p_gt5)

    # Check contradiction between explicit serve_side and server's x position (B6 case 5d)
    if explicit_pR is not None and pos_pR is not None:
        if (explicit_pR > 0.8 and pos_pR < 0.2) or (explicit_pR < 0.2 and pos_pR > 0.8):
            x = first_racket.get('x')
            missing.append(f'serve_side disagrees with server position x={x}')
            return None, False

    if explicit_pR is not None:
        return {'R': explicit_pR, 'L': 1.0 - explicit_pR}, True
    if pos_pR is not None:
        return {'R': pos_pR, 'L': 1.0 - pos_pR}, True
    return {'R': 0.5, 'L': 0.5}, False


def _resolve_serve_number(point, missing):
    """Return (p_first, p_second) for whether a serve starts on 1st or 2nd serve.
    Accepts int 1/2, numeric string '1'/'2', or dict {1: p1, 2: p2}.
    """
    sn = point.get('serve_number')
    if sn is None:
        return 0.5, 0.5
    if isinstance(sn, bool):
        missing.append('invalid serve_number (bool)')
        return 0.5, 0.5
    if isinstance(sn, str):
        s = sn.strip()
        if s == '1':
            return 1.0, 0.0
        if s == '2':
            return 0.0, 1.0
        missing.append(f'invalid serve_number {sn!r}')
        return 0.5, 0.5
    if isinstance(sn, (int, float)):
        if sn == 1:
            return 1.0, 0.0
        if sn == 2:
            return 0.0, 1.0
        missing.append(f'invalid serve_number {sn!r}')
        return 0.5, 0.5
    if isinstance(sn, dict):
        p1, ok1 = _safe_float(sn.get(1, sn.get('1', 0.0)))
        p2, ok2 = _safe_float(sn.get(2, sn.get('2', 0.0)))
        if ok1 and ok2 and p1 is not None and p2 is not None and p1 >= 0.0 and p2 >= 0.0 and (p1 + p2) > 0.0:
            tot = p1 + p2
            return p1 / tot, p2 / tot
        missing.append('invalid serve_number dict')
    return 0.5, 0.5


def _server_info(point, players):
    """Extract (server_vec_4 or None, server_team_pA or None) for decode.py and consistency checks."""
    sv = point.get('server')
    if sv is None:
        return None, None
    if isinstance(sv, (list, tuple)) and len(sv) == 4:
        arr = []
        for v in sv:
            f, ok = _safe_float(v)
            if not ok or f is None or f < 0.0:
                return None, None
            arr.append(f)
        s = sum(arr)
        if s > 0.0:
            arr = [v / s for v in arr]
            return arr, arr[0] + arr[1]
    if isinstance(sv, dict):
        if 'probs' in sv and isinstance(sv['probs'], (list, tuple)) and len(sv['probs']) == 4:
            arr = []
            for v in sv['probs']:
                f, ok = _safe_float(v)
                if not ok or f is None or f < 0.0:
                    return None, None
                arr.append(f)
            s = sum(arr)
            if s > 0.0:
                arr = [v / s for v in arr]
                return arr, arr[0] + arr[1]
        pl = sv.get('player')
        p, ok = _safe_float(sv.get('p', sv.get('confidence', 1.0)))
        if not ok or p is None:
            p = 1.0
        p = min(1.0, max(0.0, p))
        if isinstance(pl, str) and pl.upper() in PLAYERS:
            idx = PLAYERS.index(pl.upper())
            rem = (1.0 - p) / 3.0
            arr = [p if i == idx else rem for i in range(4)]
            return arr, arr[0] + arr[1]
        if 'A' in sv or 'B' in sv or 'a' in sv or 'b' in sv:
            pA, okA = _safe_float(sv.get('A', sv.get('a', 0.0)))
            pB, okB = _safe_float(sv.get('B', sv.get('b', 0.0)))
            if okA and okB and pA is not None and pB is not None and (pA + pB) > 0.0:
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


# ---------------------------------------------------------------- preprocessing (sort & dedup)
def _preprocess_contacts(raw_contacts, frame_dt, players, missing):
    """Sanitize, sort by `t`, and merge duplicate same-kind finds close in time & space.
    Returns (cleaned_contacts, had_malformed_contact).
    """
    cleaned = []
    had_malformed = False
    for orig_i, raw in enumerate(raw_contacts):
        if not isinstance(raw, dict):
            had_malformed = True
            missing.append(f'invalid contact at index {orig_i} (expected dict, got {type(raw).__name__})')
            continue
        c = dict(raw)
        c['_orig_i'] = orig_i
        t, ok_t = _safe_float(c.get('t'))
        if not ok_t:
            had_malformed = True
            missing.append(f'invalid timestamp at contact {orig_i}')
            t = None
        c['_t'] = t
        if not isinstance(c.get('kind'), str):
            had_malformed = True
            missing.append(f'contact {orig_i} has no kind')
            c['kind'] = None
        conf = _safe_float(c.get('conf', 1.0))[0]
        if conf is None or not 0.0 <= conf <= 1.0:
            had_malformed = True
            missing.append(f'invalid conf at contact {orig_i}')
            c['conf'] = 0.5
        kinds = c.get('kind_probs')
        if kinds is not None:
            values = {k: _safe_float(v)[0] for k, v in kinds.items()} if isinstance(kinds, dict) else {None: None}
            if any(v is None or v < 0.0 for v in values.values()):
                had_malformed = True                         # what is left of it still counts, and with nothing left the kind is a guess
                missing.append(f'invalid kind_probs at contact {orig_i}')
                c['kind_probs'] = {k: v for k, v in values.items() if v is not None and v >= 0.0} or None
                if not c['kind_probs']:
                    c['conf'] = min(0.5, _safe_float(c.get('conf', 1.0))[0])
        if not _safe_float(c.get('vz_out'))[1]:
            had_malformed = True
            missing.append(f'invalid vz_out at contact {orig_i}')
            c.pop('vz_out')
        cleaned.append(c)

    # Sort stably by timestamp (contacts without timestamps stay in relative order at the end)
    has_ts = [c['_t'] is not None for c in cleaned]
    if any(has_ts):
        cleaned.sort(key=lambda c: (0 if c['_t'] is not None else 1, c['_t'] if c['_t'] is not None else 0.0, c['_orig_i']))
        if not all(has_ts):
            missing.append('one or more contacts are missing timestamps (order uncertain)')

    # Merge duplicate same-kind finds close in time and space (taking higher conf, NEVER product)
    dup_dt = min(DUP_MAX_FRAMES * frame_dt, DUP_MAX_S)
    merged = []
    for c in cleaned:
        if not merged:
            merged.append(c)
            continue
        prev = merged[-1]
        k1, k2 = prev.get('kind'), c.get('kind')
        if k1 == k2 and k1 in NON_UNSEEN_KINDS and not prev.get('kind_probs') and not c.get('kind_probs'):
            t1, t2 = prev['_t'], c['_t']
            if t1 is not None and t2 is not None and 0.0 <= (t2 - t1) <= dup_dt:
                x1, y1, _, _, _, _, b1 = _pos_std(prev)
                x2, y2, _, _, _, _, b2 = _pos_std(c)
                close_pos = False
                if x1 is not None and y1 is not None and x2 is not None and y2 is not None and not b1 and not b2:
                    close_pos = math.hypot(x2 - x1, y2 - y1) <= DUP_MAX_DIST_M
                elif (x1 is None and y1 is None) or (x2 is None and y2 is None):
                    close_pos = (t2 - t1) <= (3.0 * frame_dt)
                same_team = True
                if k1 in ('racket', 'body'):
                    w1 = norm_team(prev.get('who') if not isinstance(prev.get('who'), dict) else prev.get('who', {}).get('team'), players)
                    w2 = norm_team(c.get('who') if not isinstance(c.get('who'), dict) else c.get('who', {}).get('team'), players)
                    if w1 and w2 and w1 != w2:
                        same_team = False
                if close_pos and same_team:
                    c1_cf, ok1 = _safe_float(prev.get('conf', 1.0))
                    c2_cf, ok2 = _safe_float(c.get('conf', 1.0))
                    c1_cf = 1.0 if (not ok1 or c1_cf is None) else min(1.0, max(0.0, c1_cf))
                    c2_cf = 1.0 if (not ok2 or c2_cf is None) else min(1.0, max(0.0, c2_cf))
                    # Keep the higher-confidence record's spatial fields, take max(conf), preserve earlier link_p
                    keep = dict(c if c2_cf > c1_cf else prev)
                    keep['conf'] = max(c1_cf, c2_cf)
                    keep['_t'] = t1
                    keep['t'] = t1
                    if prev.get('link_p') is not None:
                        keep['link_p'] = prev['link_p']
                    if prev.get('is_serve') or c.get('is_serve'):
                        keep['is_serve'] = True
                    if prev.get('exited_court') or c.get('exited_court'):
                        keep['exited_court'] = True
                        keep['exit_via'] = prev.get('exit_via') or c.get('exit_via')
                    merged[-1] = keep
                    continue
        merged.append(c)

    at = set()                                               # whatever lies between the two in the list
    for c in merged:
        if c.get('kind') != 'unseen' and c['_t'] is not None:
            if (c.get('kind'), c['_t']) in at:
                had_malformed = True
                missing.append(f'two {c.get("kind")} contacts at the same time t={c["_t"]:.2f} s')
            at.add((c.get('kind'), c['_t']))
    return merged, had_malformed


def _faster_after(a, w, b):
    """How far the list shows that the ball left contact w (a wall) for b more than WALL_GAIN times as fast as it came from a: 2 p - 1, with p
    the chance of it from the errors of the three places, and 0 when p is under a half. So places with a large error say nothing.
    The whole speed counts: along the floor, and up or down from the heights and gravity (a high lob turns its speed down into speed along
    the floor). The time after the wall is taken two frames longer, for the error of the times.
    Only when the ball crossed the net from a to w: there the wall can end the point, so a missed hit turns the call. 0 also when w and b are
    more than SECOND_BOUNCE_S apart (that is no single flight), and when a time, a place, a height or an error is not known."""
    P = [_pos_std(c) for c in (a, w, b)]
    if any(q[6] or None in q[:6] for q in P) or None in (a.get('_t'), w.get('_t'), b.get('_t')):
        return 0.0
    came, left = w['_t'] - a['_t'], b['_t'] - w['_t'] + 2.0 * DEFAULT_FRAME_DT
    if came <= 0.0 or left <= 0.0 or left > SECOND_BOUNCE_S or (P[0][1] - NET_Y) * (P[1][1] - NET_Y) >= 0.0:
        return 0.0

    def speed(p, q, t, sign):
        """(the speed at the wall, its error) for a flight of t seconds from p to q; sign -1: the wall is at the end of it, 1: at its start"""
        v = (q[0] - p[0]) / t, (q[1] - p[1]) / t, (q[2] - p[2]) / t + sign * 0.5 * GRAVITY * t
        size = math.hypot(*v)
        return size, math.hypot(*(v[k] * math.hypot(p[3 + k], q[3 + k]) for k in range(3))) / (t * size) if size > 0.0 else 0.0
    (v0, e0), (v1, e1) = speed(P[0], P[1], came, -1.0), speed(P[1], P[2], left, 1.0)
    return max(0.0, 2.0 * norm_cdf((v1 - WALL_GAIN * v0) / max(1e-9, math.hypot(e1, WALL_GAIN * e0))) - 1.0)


def _hidden_contacts(contacts):
    """[(index i, index j, chance, why)]: a contact must be missing between i and j. Two bounces with nothing between them that lie more
    than SECOND_BOUNCE_S apart are not the first and second bounce of one ball that nobody touched. And a ball that leaves the glass or
    the fence faster than it came was hit just before or after it. (A racket contact after the wall is a hit that the list has.)
    The chance: that the contacts which say so are real and of that kind, that those between them are not, and that the ball was that fast."""
    seen, out = [i for i, c in enumerate(contacts) if c.get('kind') != 'unseen'], []
    real = {i: _kind_p(contacts[i], contacts[i].get('kind')) for i in seen}

    def near(n, step):
        """[(index, the chance that it is the next real contact in this direction)]"""
        got, free = [], 1.0
        while 0 <= n + step < len(seen) and free > 0.01:
            n += step
            got.append((seen[n], free * real[seen[n]]))
            free *= 1.0 - real[seen[n]]
        return got
    for n, j in enumerate(seen):
        c = contacts[j]
        if c['kind'] == 'floor' and c['_t'] is not None:
            for i, p in near(n, -1):
                b = contacts[i]
                if b['kind'] == 'floor' and b['_t'] is not None and c['_t'] - b['_t'] > SECOND_BOUNCE_S:
                    out.append((i, j, p * real[j], f'{c["_t"] - b["_t"]:.1f} s between two bounces at t={c["_t"]:.2f} s: a contact between them is missing'))
        if c['kind'] in ('glass', 'fence'):
            for i, p in near(n, -1):
                for k, q in near(n, 1):
                    fast = _faster_after(contacts[i], c, contacts[k]) if contacts[k]['kind'] != 'racket' else 0.0
                    if fast > 0.0:
                        out.append((i, k, p * q * real[j] * fast, f'the ball left the {c["kind"]} at t={c["_t"]:.2f} s faster than it came: a hit is missing there'))
    return [x for x in out if x[2] > 1e-6]


# ---------------------------------------------------------------- state machine
# State tuple formats:
#   ('before_first_hit', snum)          # snum in (1, 2)
#   ('live', hitter, phase, bounces, net_touched, serve_side, snum, opp_glass_hit, left_court, b1_miss_risk, shot_unsure)
#   ('ended', winner, reason, unsure_flag)
#   ('let', snum, unsure_flag)
#   ('first_serve_fault', unsure_flag)
#   ('unknown',)
#   AFTER_END                           # unknown too, but an end, a let or a fault WAS seen: the forget must know that
#   DARK_END                            # it was unknown already when an end was seen: only the forget for eps1 looks at it
#   GUARDED                             # a rule that may only open the call made it unknown
# Note: `unsure_flag` is True if a missing error bar (sx/sy/sz/who_p) or missing miss_rate
# affected the path into this outcome (so `sure` must stay False).
AFTER_END = ('unknown', 'an end was seen')
DARK_END = ('unknown', 'it was unknown when an end was seen')
GUARDED = ('unknown', 'a guard opened it')   # only after the walk (`_toward_unknown`): weak evidence does not move it


def _saw_end(st):
    """True where the walk saw the point end, a let or a serve fault, also when later play made that unknown."""
    return st[0] == 'ended' or st == AFTER_END or _is_serve_restartable(st)


def _is_final(st):
    """True for states that do not transition on normal rally/serve contacts (ended/unknown)."""
    return st[0] in ('ended', 'unknown')


def _is_serve_restartable(st):
    """True for non-ending serve outcomes where a later `is_serve=True` starts the next serve."""
    return st[0] in ('first_serve_fault', 'let')


def _is_live_or_init(st):
    return st[0] in ('before_first_hit', 'live')


def _add(dist, st, w):
    if w > 0.0:
        dist[st] = dist.get(st, 0.0) + w


def _add_with_miss(dist, st, w, miss_risk, miss_known):
    """Add `w` to `st`, shifting `w * miss_risk` to unknown (and marking unsure if `not miss_known`). When `st` is an end, a
    let or a fault, that share keeps the mark that one was seen: a doubt about an end must not help the live part."""
    if w <= 0.0:
        return
    if not miss_known:
        st = _mark_unsure(st)
    if miss_risk > 0.0:
        _add(dist, AFTER_END if _saw_end(st) else ('unknown',), w * miss_risk)
        _add(dist, st, w * (1.0 - miss_risk))
    else:
        _add(dist, st, w)


def _join_dust(dist):
    """The same distribution with fewer states. No mass changes its class, because the forget compares small masses
    (`_dead_before`). Live states under DUST (all of them, at its present value) that differ only in the miss risk they
    carry become one, with their mean risk by weight. Every step is linear in that risk, so what follows is the same
    (`test_dust` holds both ways to 1e-9). Without it each weak contact in a row doubles the states. The other states are
    few and stay."""
    small = [s for s, w in dist.items() if w < DUST and s[0] == 'live']
    if len(small) < 2:
        return dist
    out, joined = {s: w for s, w in dist.items() if w >= DUST or s[0] != 'live'}, {}
    for s in small:
        j = joined.setdefault(s[:9] + s[10:], [0.0, 0.0])
        j[0] += dist[s]
        j[1] += dist[s] * s[9]
    for s, (w, risk) in joined.items():
        _add(out, s[:9] + (min(1.0, risk / w),) + s[9:], w)
    return out


def _mark_unsure(st):
    tag = st[0]
    if tag == 'ended':
        return ('ended', st[1], st[2], True)
    if tag == 'let':
        return ('let', st[1], True)
    if tag == 'first_serve_fault':
        return ('first_serve_fault', True)
    if tag == 'live':
        return st[:10] + (True,)
    return st


def _serve_fault_transition(nxt, w, hitter, snum, unsure_flag, miss_risk=0.0, miss_known=True):
    if snum == 1:
        st = ('first_serve_fault', unsure_flag or (not miss_known))
    else:
        st = ('ended', other_team(hitter), 'serve_fault', unsure_flag or (not miss_known))
    _add_with_miss(nxt, st, w, miss_risk, miss_known)


def _describe_line_uncertainty(x, y, sx, sy, x0, x1, y0, y1, labels):
    """Build a plain-English missing-info note when a bounce is close to a boundary relative to std."""
    notes = []
    if y is not None and sy is not None and sy > 0.0:
        dy0, dy1 = abs(y - y0), abs(y - y1)
        d, line_name = (dy0, labels[2]) if dy0 <= dy1 else (dy1, labels[3])
        if d / sy < 2.4:
            notes.append(f'bounce is {d:.2f} m from {line_name} and depth std is {sy:.2f} m')
    if x is not None and sx is not None and sx > 0.0:
        dx0, dx1 = abs(x - x0), abs(x - x1)
        d, line_name = (dx0, labels[0]) if dx0 <= dx1 else (dx1, labels[1])
        if d / sx < 2.4:
            notes.append(f'bounce is {d:.2f} m from {line_name} and width std is {sx:.2f} m')
    return notes


def _has_rally_continuation(contacts, idx, ended_reasons):
    """The chance that the contacts after `idx` show a live rally that goes on (and so contradict a supposed point end at `idx`,
    which implies that an earlier contact was dropped). Each of them counts only as far as it is real.

    A single casual dead-ball knockback after the point ends is normal and does not count.
    """
    rest = contacts[idx + 1:]
    # A new serve that starts later in the list does not count (the serve restart handles it)
    hits = [(j, p) for j, p in ((j, _kind_p(c, 'racket')) for j, c in enumerate(rest) if c.get('kind') == 'racket' and not c.get('is_serve')) if p > 0.0]
    if not hits:
        return 0.0

    def none(ps):
        return math.prod(1.0 - p for p in ps)

    def two(ps):
        return max(0.0, 1.0 - none(ps) - sum(p * none(ps[:i] + ps[i + 1:]) for i, p in enumerate(ps)))
    out = two([p for _, p in hits])
    for j, p in hits:                                        # only this one is real
        alone = p * none([q for i, q in hits if i != j])
        after_r = [(c, _kind_p(c, c['kind'])) for c in rest[j + 1:] if c.get('kind') in ('floor', 'glass', 'fence', 'net', 'body')]
        any_after = 1.0 - none([q for _, q in after_r])
        if ('glass_or_fence_before_floor' in ended_reasons or 'serve_glass_or_fence' in ended_reasons) and j == 0:
            out += alone * any_after
        elif 'serve_volley' in ended_reasons or 'comeback' in ended_reasons:
            out += alone * any_after
        elif 'net' in ended_reasons or 'own_floor' in ended_reasons or 'out' in ended_reasons:
            ry = _pos_std(rest[j])[1]
            across = []
            for c, q in after_r:
                ay = _pos_std(c)[1]
                if c['kind'] in ('net', 'body') or (ry is not None and ay is not None and (ry < NET_Y) != (ay < NET_Y)):
                    across.append(q)
            out += alone * max(1.0 - none(across), two([q for _, q in after_r]) if j == 0 else 0.0)
    return min(1.0, out)


def _apply_exited_court(dist, allow_out_of_court, exit_via, miss_risk, miss_known, missing):
    """Apply an exterior court exit (`exited_court=True`, `exit_via`) to live states (B1 & 2.5)."""
    nxt = {}
    ev = _norm_exit_via(exit_via)
    noted_exit = False
    for st, w in dist.items():
        if not _is_live_or_init(st) or st[0] == 'before_first_hit':
            _add(nxt, st, w)
            continue
        _, hitter, phase, bounces, net_touched, s_side, snum, opp_glass, _, b1_risk, u_flag = st
        tot_risk = 1.0 - (1.0 - b1_risk) * (1.0 - miss_risk)
        if bounces == 0:
            if phase == 'serve':
                _serve_fault_transition(nxt, w, hitter, snum, u_flag, miss_risk, miss_known)
            else:
                _add_with_miss(nxt, ('ended', other_team(hitter), 'out', u_flag), w, miss_risk, miss_known)
            continue

        # bounces == 1
        if phase == 'serve':
            if net_touched:
                # 2026 FIP Rule 9.1a: serve touched net/posts and landed in box without touching wire
                # fence -> "net" (replay). But Rule 7.1f calls a serve that bounces in the box and leaves
                # through the gate of a court without outside play a fault, and names no exception for a
                # net touch. The two rules disagree, so that exit (or an exit that is not known) is never sure.
                rules_disagree = (not allow_out_of_court) and ev in (None, 'door')
                if rules_disagree:
                    missing.append('net serve left the court through the door (or the exit is not known) with no outside play: '
                                   'rules 7.1f (fault) and 9.1a (net, replay) disagree')
                _add_with_miss(nxt, ('let', snum, u_flag or rules_disagree), w, tot_risk, miss_known)
            else:
                # Legal serve (NO net touch!) bounced in box, then exited court
                if allow_out_of_court:
                    if ev == 'back_wall':
                        # 2026 FIP Rule 13.1e: over end wall loses point at once
                        _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w, tot_risk, miss_known)
                    elif ev in ('door', 'fence'):
                        # 2026 FIP Rule 13.1e: over side wall or through door stays live until 2nd bounce
                        _add(nxt, ('live', hitter, 'serve', 1, False, s_side, snum, opp_glass, True, b1_risk, u_flag), w)
                    else:
                        # exit_via unknown: split 50/50 between back_wall (instant win) and door/fence (live)
                        _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w * 0.5, tot_risk, miss_known)
                        _add(nxt, ('live', hitter, 'serve', 1, False, s_side, snum, opp_glass, True, b1_risk, u_flag), w * 0.5)
                        if not noted_exit:
                            missing.append('exit_via (door/fence vs back_wall) unknown for serve leaving court')
                            noted_exit = True
                else:
                    if ev == 'door':
                        # 2026 FIP Rule 7.1f: serve bouncing in box and exiting gate without outside play -> fault
                        _serve_fault_transition(nxt, w, hitter, snum, u_flag, tot_risk, miss_known)
                    elif ev in ('fence', 'back_wall'):
                        # 2026 FIP Rule 7.1f + 13.1d: over fence/back_wall is NOT a fault -> server wins
                        _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w, tot_risk, miss_known)
                    else:
                        # exit_via unknown: could be door (fault) or fence (server wins) -> not sure
                        _serve_fault_transition(nxt, w * 0.5, hitter, snum, True, tot_risk, miss_known)
                        _add_with_miss(nxt, ('ended', hitter, 'not_returned', True), w * 0.5, tot_risk, miss_known)
                        if not noted_exit:
                            missing.append('exit_via (door vs fence/back_wall) unknown for serve exiting court without outside play')
                            noted_exit = True
        else:
            # phase == 'rally' and bounces == 1
            if not allow_out_of_court:
                _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w, tot_risk, miss_known)
            elif ev == 'back_wall':
                # Rule 13e (2.5): over the back wall ends the point at once even with outside play allowed
                _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w, tot_risk, miss_known)
            elif ev in ('door', 'fence'):
                _add(nxt, ('live', hitter, 'rally', 1, net_touched, None, snum, opp_glass, True, b1_risk, u_flag), w)
            else:
                # exit_via unknown with outside play allowed: 50/50 instant win vs live
                _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag), w * 0.5, tot_risk, miss_known)
                _add(nxt, ('live', hitter, 'rally', 1, net_touched, None, snum, opp_glass, True, b1_risk, u_flag), w * 0.5)
                if not noted_exit:
                    missing.append('exit_via (door/fence vs back_wall) unknown for ball leaving court')
                    noted_exit = True
    return nxt


def _stays_though_played(net_touched, c, kind):
    """The chance that a serve that touched the net did not cross it, although the receiver seems to have played it before
    it bounced (`c`). A ball that stayed can only show such a contact when the contact is wrong; one contact is never
    better than 1 - ONE_CONTACT_DOUBT. So a ball low on the net is a fault, and one at the tape is a let."""
    stays = net_touched if isinstance(net_touched, float) else 0.0
    real = min(_kind_p(c, kind), 1.0 - ONE_CONTACT_DOUBT)
    return stays * (1.0 - real) / (stays * (1.0 - real) + (1.0 - stays) * max(real, 1e-9))


def _stays_p(c):
    """(the chance that a ball that touched the net at this height did not cross it, False when the error of the height is
    missing). 0 when the height or its error is not given."""
    x, _, z, _, _, sz, bad = _pos_std(c)
    if z is None or sz is None or 'z' in bad or 'sz' in bad:
        return 0.0, z is None or not (sz is None or 'sz' in bad)
    top = net_height_at(x) - NET_CLEAR_MARGIN
    return ((1.0 if z < top else 0.0) if sz == 0.0 else norm_cdf((top - z) / sz)), True


def _step_single_kind(dist, kind, c, idx, point, ends, players, team_end, mr_dict, expected_srv_team,
                      is_first_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, allow_out_of_court,
                      unseen_lambda, evidence, missing):
    """Apply one concrete contact `kind` to the state distribution `dist` -> new distribution."""
    nxt = {}
    x, y, z, sx, sy, sz, bad_pos = _pos_std(c)
    t = c.get('_t')
    dt_hit = (t - prev_hit_t) if (t is not None and prev_hit_t is not None) else None
    dt_prev = (t - prev_any_t) if (t is not None and prev_any_t is not None) else None
    late_after_serve_pause = (dt_prev is not None and dt_prev > 2.5)

    if kind == 'unseen':
        dur, ok_d = _safe_float(c.get('duration'))
        if not ok_d:
            dur = None
        if dur is None and c.get('t_end') is not None and t is not None:
            te, ok_e = _safe_float(c.get('t_end'))
            if ok_e and te is not None:
                dur = max(0.0, te - t)
        if dur is None:
            keep = 0.5
            dur_note = 'unknown length'
        else:
            dur = max(0.0, dur)
            keep = math.exp(-unseen_lambda * dur)            # not 1 - (1 - exp): that is 0 from 18 s on, and `_dead_before` reads it
            dur_note = f'{dur:.2f} s'
        had_live = False
        for st, w in dist.items():
            if _is_serve_restartable(st):
                _add(nxt, st[:-1] + (st[-1] or 'gap',), w)
                missing.append('unseen gap after a let or first-serve fault (next serve may be hidden)')
            elif not _is_live_or_init(st):
                _add(nxt, st, w)
            else:
                had_live = True
                _add(nxt, ('unknown',), w * (1.0 - keep))
                _add(nxt, st, w * keep)
        if had_live and keep < 1.0:
            missing.append(f'unseen gap ({dur_note}) while ball was live')
        return nxt

    if kind == 'racket':
        who_dist, who_known = _resolve_who(c, ends, players, missing=missing, idx=idx)
        if who_dist['unknown'] > 0.01:
            missing.append(f'racket hitter unknown at contact {idx}')
        elif max(who_dist['A'], who_dist['B']) < 0.99:
            missing.append(f'racket hitter uncertain ({who_dist["A"]:.2f} A / {who_dist["B"]:.2f} B) at contact {idx}')

        explicit_serve = c.get('is_serve') is True
        # Only treat the first racket hit as a serve if explicitly marked `is_serve`, OR if
        # point-level serve metadata is present, no prior in-court bounce occurred, AND (when y
        # is known) the contact is behind/near the service line (FIP Rule 6.3: serves are struck
        # behind the service line, not from mid-court).
        in_midcourt = (y is not None and 'y' not in bad_pos and (NEAR_SERVICE_Y + 0.5) < y < (FAR_SERVICE_Y - 0.5))
        starts_serve_from_init = bool(
            explicit_serve
            or (
                is_first_racket
                and c.get('is_serve') is not False
                and not seen_prior_in_court_bounce
                and not in_midcourt
                and (
                    point.get('starts_with_serve')
                    or point.get('serve_number') is not None
                    or point.get('serve_side') is not None
                )
            )
        )

        # Track whether an alternating rally hit occurred while serve-fault doubt exists (Review 2.1)
        rally_return_happened = False
        pre_live_m = sum(w for s, w in dist.items() if s[0] == 'live')
        pre_sf_m = sum(w for s, w in dist.items() if s[0] == 'first_serve_fault' or (s[0] == 'ended' and s[2] == 'serve_fault'))

        for st, w in dist.items():
            tag = st[0]
            if _is_final(st):
                _add(nxt, st, w)
                continue

            # B2: Two serves in one contact list (restart on `is_serve=True`; else `unknown` unless
            # a dominant live branch is continuing the rally, in which case Review 2.1 down-weights it)
            if _is_serve_restartable(st):
                if explicit_serve:
                    next_snum = 2 if tag == 'first_serve_fault' else st[1]
                    u_prev = st[-1] is True
                    if who_dist['unknown'] > 0.0:
                        _add(nxt, ('unknown',), w * who_dist['unknown'])
                    for tm in TEAMS:
                        wt = w * who_dist[tm]
                        if wt <= 0.0:
                            continue
                        if expected_srv_team is not None and tm != expected_srv_team:
                            _add(nxt, ('unknown',), wt)
                            missing.append(f'serve hitter ({tm}) disagrees with server ({expected_srv_team}) at contact {idx}')
                            continue
                        s_end = team_end[tm]
                        side_dist, side_ok = _resolve_serve_side(point, c, s_end, missing)
                        if side_dist is None:
                            _add(nxt, ('unknown',), wt)
                            continue
                        for sd, psd in side_dist.items():
                            _add(nxt, ('live', tm, 'serve', 0, False, sd, next_snum, False, False, 0.0, u_prev or (not who_known) or (not side_ok)), wt * psd)
                elif tag == 'first_serve_fault' and pre_live_m > pre_sf_m:
                    # Minor serve-fault tail alongside a dominant live rally: keep as fault tail so
                    # Review 2.1 down-weighting reduces it as alternating rally play continues.
                    _add(nxt, st, w)
                else:
                    # Any non-serve racket contact after let or first_serve_fault -> unknown (B2)
                    _add(nxt, AFTER_END, w)
                    missing.append(f'non-serve racket contact at index {idx} after {tag}')
                continue

            if tag == 'before_first_hit':
                snum = st[1]
                if who_dist['unknown'] > 0.0:
                    _add(nxt, ('unknown',), w * who_dist['unknown'])
                for tm in TEAMS:
                    wt = w * who_dist[tm]
                    if wt <= 0.0:
                        continue
                    if starts_serve_from_init:
                        # B6 case 5c: server disagrees with first racket hitter -> unknown for that serve
                        if expected_srv_team is not None and tm != expected_srv_team:
                            _add(nxt, ('unknown',), wt)
                            if wt >= 0.005:
                                missing.append(f'first racket hitter ({tm}) disagrees with server ({expected_srv_team})')
                            continue
                        s_end = team_end[tm]
                        # If a prior floor bounce occurred on the OPPOSITE half (or >2.5s earlier),
                        # a previous serve hit was missed so the serve number is uncertain.
                        if seen_prior_in_court_bounce and explicit_serve:
                            _add(nxt, ('unknown',), wt)
                            missing.append('floor bounce before first serve suggests a missed earlier serve')
                            continue
                        side_dist, side_ok = _resolve_serve_side(point, c, s_end, missing)
                        if side_dist is None:
                            _add(nxt, ('unknown',), wt)
                            continue
                        if max(side_dist['R'], side_dist['L']) < 0.99:
                            missing.append('serve side (left vs right) is uncertain')
                        # Account for risk that an earlier 1st serve was silently missed before this serve
                        mr_pre, mk_pre = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                        for sd, psd in side_dist.items():
                            _add_with_miss(
                                nxt,
                                ('live', tm, 'serve', 0, False, sd, snum, False, False, 0.0, (not who_known) or (not side_ok)),
                                wt * psd, mr_pre, mk_pre,
                            )
                    else:
                        _add(nxt, ('live', tm, 'rally', 0, False, None, snum, False, False, 0.0, not who_known), wt)
                continue

            # Live state
            _, hitter, phase, bounces, net_touched, s_side, snum, opp_glass, left_court, b1_risk, u_flag = st
            if who_dist['unknown'] > 0.0:
                _add(nxt, ('unknown',), w * who_dist['unknown'])
            for tm in TEAMS:
                wt = w * who_dist[tm]
                if wt <= 0.0:
                    continue
                if explicit_serve and phase == 'serve' and bounces == 1 and net_touched:
                    # B2: previous net serve landed in box (let) and this is the replayed serve at same snum
                    if expected_srv_team is not None and tm != expected_srv_team:
                        _add(nxt, ('unknown',), wt)
                        missing.append(f'serve hitter ({tm}) disagrees with server ({expected_srv_team}) at contact {idx}')
                        continue
                    mr_l, mk_l = _stretch_miss_risk(c, ('fence',), mr_dict, missing)
                    s_end = team_end[tm]
                    side_dist, side_ok = _resolve_serve_side(point, c, s_end, missing)
                    if side_dist is None:
                        _add(nxt, ('unknown',), wt)
                        continue
                    for sd, psd in side_dist.items():
                        _add_with_miss(
                            nxt,
                            ('live', tm, 'serve', 0, False, sd, snum, False, False, 0.0, u_flag or (not who_known) or (not side_ok)),
                            wt * psd, mr_l, mk_l,
                        )
                elif explicit_serve:
                    # A new serve arrived while previous point/serve was still live (missed end of prior serve)
                    _add(nxt, ('unknown',), wt)
                    missing.append(f'new serve at contact {idx} while prior shot had no observed end')
                elif phase == 'serve' and bounces == 1 and net_touched:
                    # Net serve bounced in box and played before wire fence -> let (Rule 9.1a)
                    mr_l, mk_l = _stretch_miss_risk(c, ('fence',), mr_dict, missing)
                    _add_with_miss(nxt, ('let', snum, u_flag), wt, mr_l, mk_l)
                elif phase == 'serve' and bounces == 0 and tm == other_team(hitter):
                    if net_touched:
                        # Rule 9.1b: net serve hitting/played by receiver before bounce -> let
                        p_stays = _stays_though_played(net_touched, c, 'racket')
                        mr_sv, mk_sv = _stretch_miss_risk(c, ('floor', 'fence'), mr_dict, missing)
                        _add_with_miss(nxt, ('let', snum, u_flag), wt * (1.0 - p_stays), mr_sv, mk_sv)
                        _serve_fault_transition(nxt, wt * p_stays, hitter, snum, u_flag, mr_sv, mk_sv)
                    else:
                        # Rule 8.5: receiver volleyed a clean serve before bounce -> server wins
                        mr_sv, mk_sv = _stretch_miss_risk(c, ('floor', 'net'), mr_dict, missing)
                        _add_with_miss(nxt, ('ended', hitter, 'not_returned', u_flag or (not who_known)), wt, mr_sv, mk_sv)
                        evidence.append(f'receiver ({tm}) struck serve before first bounce')
                elif tm == other_team(hitter):
                    # Check 2.4: volley (bounces == 0 in rally) clearly on opponent's side of the net -> unknown
                    if phase == 'rally' and bounces == 0:
                        if y is not None and sy is not None and 'y' not in bad_pos and 'sy' not in bad_pos:
                            p_wrong_side = p_half(y, sy, team_end[hitter])
                            if p_wrong_side > 0.005:
                                _add(nxt, ('unknown',), wt * p_wrong_side)
                                if p_wrong_side > 0.5:
                                    missing.append(f'volley by team {tm} at y={y:.2f} m is on opponent side of net (reach-over fault possible)')
                                wt = wt * (1.0 - p_wrong_side)
                                if wt <= 0.0:
                                    continue
                    rally_return_happened = True
                    # Legal return by opponent (volley in rally, or groundstroke after 1 bounce)
                    r_in = _stretch_miss_risk(c, (), mr_dict, missing)[0] if c.get('link_p') is not None else 0.0
                    carry = 1.0 - (1.0 - b1_risk) * (1.0 - r_in)
                    if phase == 'rally':
                        carry *= PLAY_AFTER_SERVE_FAULT_LR
                    _add(nxt, ('live', tm, 'rally', 0, False, None, snum, False, False, round(carry, 9), u_flag or (not who_known)), wt)
                else:
                    # B5: consecutive racket hits by same team with no contact between -> unknown
                    _add(nxt, ('unknown',), wt)
                    if wt >= 0.005:
                        missing.append(f'consecutive racket hits by team {tm} with no contact between at index {idx}')

        # Review 2.1: if play clearly continued with an alternating rally hit while ball evidence
        # already favored a good serve (live_mass > fault_mass), lower prior serve-fault doubt.
        if rally_return_happened and any(s[0] == 'live' and s[2] == 'serve' for s in dist):
            live_m = sum(w for s, w in nxt.items() if s[0] == 'live')
            sf_states = [s for s in nxt if s[0] == 'first_serve_fault' or (s[0] == 'ended' and s[2] == 'serve_fault')]
            sf_m = sum(nxt[s] for s in sf_states)
            if sf_m > 0.0 and live_m > sf_m:
                for s in sf_states:
                    nxt[s] *= PLAY_AFTER_SERVE_FAULT_LR
                tot_n = sum(nxt.values())
                if tot_n > 0.0:
                    nxt = {s: w / tot_n for s, w in nxt.items()}
                evidence.append('continuing alternating rally lowered serve-fault doubt')
        return nxt

    if kind == 'body':
        who_dist, who_known = _resolve_who(c, ends, players, missing=missing, idx=idx)
        if who_dist['unknown'] > 0.01:
            missing.append(f'player hit by ball is unknown at contact {idx}')
        elif max(who_dist['A'], who_dist['B']) < 0.99:
            missing.append(f'body-touch team uncertain ({who_dist["A"]:.2f} A / {who_dist["B"]:.2f} B) at contact {idx}')
        for st, w in dist.items():
            if _is_serve_restartable(st) and late_after_serve_pause:
                _add(nxt, AFTER_END, w)
                missing.append(f'contact ({kind}) arrived {dt_prev:.1f} s after {st[0]} (possible missed next serve)')
                continue
            if not _is_live_or_init(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, _, snum, _, _, b1_risk, u_flag = st
            if who_dist['unknown'] > 0.0:
                _add(nxt, ('unknown',), w * who_dist['unknown'])
            for tm in TEAMS:
                wt = w * who_dist[tm]
                if wt <= 0.0:
                    continue
                if phase == 'serve':
                    if bounces == 0 and net_touched:
                        # 2026 FIP Rule 9.1b: net serve hitting ANY player before bounce -> "net" (replay)
                        p_stays = _stays_though_played(net_touched, c, 'body') if tm != hitter else 0.0
                        mr_b, mk_b = _stretch_miss_risk(c, ('floor',), mr_dict, missing)
                        _add_with_miss(nxt, ('let', snum, u_flag or (not who_known)), wt * (1.0 - p_stays), mr_b, mk_b)
                        _serve_fault_transition(nxt, wt * p_stays, hitter, snum, u_flag or (not who_known), mr_b, mk_b)
                    elif bounces == 0 and tm == hitter:
                        # B1 Case 1a (2026 FIP Rule 7.1d): serve hits server or partner -> service fault!
                        mr_b, mk_b = _stretch_miss_risk(c, ('racket', 'net'), mr_dict, missing)
                        _serve_fault_transition(nxt, wt, hitter, snum, u_flag or (not who_known), mr_b, mk_b)
                    elif bounces == 1 and net_touched:
                        # B1 Case 1b (2026 FIP Rule 9.1a): serve touched net, landed in box, then hit player -> "net" (replay)
                        mr_b, mk_b = _stretch_miss_risk(c, ('fence',), mr_dict, missing)
                        _add_with_miss(nxt, ('let', snum, u_flag or (not who_known)), wt, mr_b, mk_b)
                    else:
                        # Clean serve hitting receiver (2026 FIP Rule 8.5 on fly, or after 1 bounce) -> server wins
                        vuln = ('net',) if bounces == 0 else ('fence',)
                        mr_b, mk_b = _stretch_miss_risk(c, vuln, mr_dict, missing)
                        tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_b)
                        _add_with_miss(nxt, ('ended', other_team(tm), 'body', u_flag or (not who_known)), wt, tot_r, mk_b)
                else:
                    # Rally body touch (Rule 13/14a): player's team loses
                    vuln = ('glass', 'fence') if bounces == 0 else ('floor', 'racket')
                    mr_b, mk_b = _stretch_miss_risk(c, vuln, mr_dict, missing)
                    tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_b)
                    _add_with_miss(nxt, ('ended', other_team(tm), 'body', u_flag or (not who_known)), wt, tot_r, mk_b)
        return nxt

    if kind == 'net':
        # B6: if z is provided without a valid sz, do NOT treat sz as 0 (cannot be sure from z alone)
        p_stays, sz_known = _stays_p(c)
        if not sz_known:
            missing.append(f'net height std (sz) missing or invalid at contact {idx}')
        net_tag = round(p_stays, 6)
        mr_net, mk_net = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
        for st, w in dist.items():
            if _is_serve_restartable(st) and late_after_serve_pause:
                _add(nxt, AFTER_END, w)
                missing.append(f'contact ({kind}) arrived {dt_prev:.1f} s after {st[0]} (possible missed next serve)')
                continue
            if not _is_live_or_init(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, snum, opp_glass, left_court, b1_risk, u_flag = st
            if bounces == 0:
                prev_p = net_touched if isinstance(net_touched, float) else 0.0
                new_nt = max(prev_p, net_tag) if (max(prev_p, net_tag) > 0.0) else True
                # Carry stretch miss risk for a possible missed opponent volley into the net
                new_b1r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_net)
                _add(nxt, ('live', hitter, phase, 0, new_nt, s_side, snum, opp_glass, left_court, new_b1r, u_flag or (not mk_net)), w)
            else:
                if opp_glass or (dt_hit is not None and dt_hit > 0.9):
                    _add(nxt, ('unknown',), w)
                    missing.append(f'net contact after floor bounce at contact {idx} (possible missed return hit)')
                else:
                    _add(nxt, ('live', hitter, phase, bounces, net_touched, s_side, snum, opp_glass, left_court, b1_risk, u_flag), w)
        return nxt

    if kind == 'floor':
        # B6 cases 5e, 5f: missing/NaN x, y, sx, or sy -> cannot be sure on boundary decision
        if x is None or y is None or 'x' in bad_pos or 'y' in bad_pos:
            for st, w in dist.items():
                if not _is_live_or_init(st) or st[0] == 'before_first_hit':
                    _add(nxt, st, w)
                else:
                    _add(nxt, ('unknown',), w)
            missing.append(f'floor bounce position (x, y) missing or invalid at contact {idx}')
            return nxt

        back = c.get('_side_open') or 0.0                    # `_side_from_later_bounces`: a ball that may have spun back
        if back > 0.0:
            kept = {}
            for st, w in dist.items():
                share = back if st[0] == 'live' and st[3] == 0 and st[4] is not False else 0.0      # only after a net contact
                _add(nxt, ('unknown',), w * share)
                _add(kept, st, w * (1.0 - share))
            dist = kept
            missing.append(f'the bounce at contact {idx} after the net is on one side and a later bounce is on the other (it may have spun back, rules 14.1e and 14.1g)')

        std_missing = (sx is None or sy is None or 'sx' in bad_pos or 'sy' in bad_pos)
        if std_missing:
            missing.append(f'floor bounce std (sx/sy) missing or invalid at contact {idx}')
        eff_sx = 0.0 if sx is None else sx
        eff_sy = 0.0 if sy is None else sy

        px_in = p_interval(x, eff_sx, 0.0, COURT_WIDTH)
        py_near = p_interval(y, eff_sy, 0.0, NET_Y)
        py_far = p_interval(y, eff_sy, NET_Y, COURT_LENGTH)
        side_scale = {'near': 1.0, 'far': 1.0}
        if c.get('_near_p') is not None:                     # later bounces prove the side (`_side_from_later_bounces`)
            q_near = p_half(y, eff_sy, 'near')
            for e, new, old in (('near', c['_near_p'], q_near), ('far', 1.0 - c['_near_p'], 1.0 - q_near)):
                side_scale[e] = new / old if old > 1e-12 else 0.0
            py_near = min(1.0, py_near * side_scale['near'])
            py_far = min(1.0, py_far * side_scale['far'])
        p_in_near = px_in * py_near
        p_in_far = px_in * py_far
        p_out_court = max(0.0, 1.0 - p_in_near - p_in_far)

        for st, w in dist.items():
            if _is_serve_restartable(st) and late_after_serve_pause:
                _add(nxt, AFTER_END, w)
                missing.append(f'contact ({kind}) arrived {dt_prev:.1f} s after {st[0]} (possible missed next serve)')
                continue
            if not _is_live_or_init(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, st, w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, snum, opp_glass, left_court, b1_risk, u_flag = st
            u_eff = u_flag or std_missing
            h_end = team_end[hitter]
            r_end = 'far' if h_end == 'near' else 'near'
            p_opp = p_in_far if r_end == 'far' else p_in_near
            p_own = p_in_near if h_end == 'near' else p_in_far

            if phase == 'serve' and bounces == 0:
                (bx0, bx1), (by0, by1) = service_box_bounds(h_end, s_side)
                p_box = min(1.0, p_interval(x, eff_sx, bx0, bx1) * p_interval(y, eff_sy, by0, by1) * side_scale[r_end])
                p_flt = max(0.0, 1.0 - p_box)
                if not std_missing and 0.005 < p_box < 0.995:
                    y_lbl = ('the near service line (y=3.05 m)', 'the net (y=10.00 m)') if r_end == 'near' else ('the net (y=10.00 m)', 'the far service line (y=16.95 m)')
                    x_lbl = ('the left wall (x=0.00 m)', 'the centre service line (x=5.00 m)') if bx0 == 0.0 else ('the centre service line (x=5.00 m)', 'the right wall (x=10.00 m)')
                    missing.extend(_describe_line_uncertainty(x, y, eff_sx, eff_sy, bx0, bx1, by0, by1, x_lbl + y_lbl))
                if p_box > 0.0:
                    # Risk that a net touch (turning ace -> let) was silently missed before this serve bounce
                    mr_sb, mk_sb = _stretch_miss_risk(c, ('net',), mr_dict, missing)
                    _add(nxt, ('live', hitter, 'serve', 1, bool(net_touched), s_side, snum, False, False, mr_sb, u_eff or (not mk_sb)), w * p_box)
                if p_flt > 0.0:
                    if not net_touched and dt_hit is not None and dt_hit > 1.25:
                        _add(nxt, ('unknown',), w * p_flt)
                        missing.append(f'long delay ({dt_hit:.2f} s) before serve bounce (possible missed first bounce)')
                    else:
                        mr_sf, mk_sf = _stretch_miss_risk(c, ('floor', 'racket', 'body'), mr_dict, missing)
                        _serve_fault_transition(nxt, w * p_flt, hitter, snum, u_eff, mr_sf, mk_sf)
            elif phase == 'serve' and bounces == 1:
                if net_touched:
                    mr_l, mk_l = _stretch_miss_risk(c, ('fence',), mr_dict, missing)
                    _add_with_miss(nxt, ('let', snum, u_eff), w, mr_l, mk_l)
                else:
                    mr_ace, mk_ace = _stretch_miss_risk(c, ('fence', 'racket'), mr_dict, missing)
                    tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_ace)
                    if p_opp + p_out_court > 0.0:
                        _add_with_miss(nxt, ('ended', hitter, 'two_bounces', u_eff), w * (p_opp + p_out_court), tot_r, mk_ace)
                    if p_own > 0.0:
                        if opp_glass:
                            # B3: comeback always vulnerable to missed racket hit
                            mr_cb, mk_cb = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                            cb_r = 1.0 - (1.0 - tot_r) * (1.0 - mr_cb)
                            _add_with_miss(nxt, ('ended', hitter, 'two_bounces', u_eff), w * p_own, cb_r, mk_cb)
                        else:
                            _add(nxt, ('unknown',), w * p_own)
                            missing.append(f'floor bounce switched halves without an observed return at contact {idx}')
            elif phase == 'rally' and bounces == 0:
                if not std_missing and 0.005 < p_opp < 0.995:
                    y0, y1 = half_y_bounds(r_end)
                    y_lbl = ('the near back wall (y=0.00 m)', 'the net (y=10.00 m)') if r_end == 'near' else ('the net (y=10.00 m)', 'the far back wall (y=20.00 m)')
                    missing.extend(_describe_line_uncertainty(x, y, eff_sx, eff_sy, 0.0, COURT_WIDTH, y0, y1, ('the left wall (x=0.00 m)', 'the right wall (x=10.00 m)') + y_lbl))
                if p_opp > 0.0:
                    # Risk that a direct glass/fence hit or body touch was missed before this bounce (e.g. point 88)
                    mr_b1, mk_b1 = _stretch_miss_risk(c, ('glass', 'fence', 'body'), mr_dict, missing)
                    mr_b1 = 1.0 - (1.0 - b1_risk) * (1.0 - mr_b1)
                    _add(nxt, ('live', hitter, 'rally', 1, False, None, snum, False, False, mr_b1, u_eff or (not mk_b1)), w * p_opp)
                if p_own > 0.0:
                    # 2.9: own_floor when no net touch; net when net was touched first
                    rsn = 'net' if net_touched else 'own_floor'
                    mr_own, mk_own = _stretch_miss_risk(c, ('racket', 'floor'), mr_dict, missing)
                    tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_own)
                    _add_with_miss(nxt, ('ended', other_team(hitter), rsn, u_eff), w * p_own, tot_r, mk_own)
                if p_out_court > 0.0:
                    p_own_side = p_half(y, eff_sy, h_end)
                    long_own = p_own_side is not None and p_own_side > 0.8 and dt_hit is not None and dt_hit > 0.9
                    if long_own and c.get('link_p') is not None:
                        # Rule 13.1g/13.1l: a ball that leaves the court with no bounce in the other half loses the point
                        # for the hitter, on whichever side it comes down. The stretch has its own link_p, so a hit by the
                        # other team that nobody saw is priced: at least ONE_CONTACT_DOUBT, because it turns the winner.
                        mr_out, mk_out = _stretch_miss_risk(c, ('racket', 'floor', 'body'), mr_dict, missing)
                        mr_out = max(ONE_CONTACT_DOUBT, 1.0 - (1.0 - b1_risk) * (1.0 - mr_out))
                        _add_with_miss(nxt, ('ended', other_team(hitter), 'out', u_eff), w * p_out_court, mr_out, mk_out)
                        if w * p_out_court > 0.005:
                            missing.append(f'the ball came down outside the court on the side of the hitter after {dt_hit:.2f} s (a hit by the other team would turn the winner)')
                    elif long_own:
                        _add(nxt, ('unknown',), w * p_out_court)
                        missing.append(f'long delay ({dt_hit:.2f} s) before out-of-court bounce on hitter side (possible missed opponent hit)')
                    else:
                        mr_out, mk_out = _stretch_miss_risk(c, ('racket', 'floor', 'body'), mr_dict, missing)
                        mr_out = 1.0 - (1.0 - b1_risk) * (1.0 - mr_out)
                        _add_with_miss(nxt, ('ended', other_team(hitter), 'out', u_eff), w * p_out_court, mr_out, mk_out)
            else:
                # phase == 'rally' and bounces == 1
                if p_opp + p_out_court > 0.0:
                    mr_b2, mk_b2 = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                    tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_b2)
                    _add_with_miss(nxt, ('ended', hitter, 'two_bounces', u_eff), w * (p_opp + p_out_court), tot_r, mk_b2)
                if p_own > 0.0:
                    if opp_glass:
                        # B3: comeback smash is ALWAYS vulnerable to a missed opponent racket hit (Case 4a)
                        mr_cb, mk_cb = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                        tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_cb)
                        _add_with_miss(nxt, ('ended', hitter, 'two_bounces', u_eff), w * p_own, tot_r, mk_cb)
                    else:
                        _add(nxt, ('unknown',), w * p_own)
                        missing.append(f'floor bounce switched halves without an observed return at contact {idx}')
        return nxt

    if kind in ('glass', 'fence'):
        std_missing = (y is not None and (sy is None or 'sy' in bad_pos))
        if std_missing:
            missing.append(f'{kind} depth std (sy) missing or invalid at contact {idx}')
        eff_sy = 0.0 if sy is None else sy

        for st, w in dist.items():
            if _is_serve_restartable(st) and late_after_serve_pause:
                _add(nxt, AFTER_END, w)
                missing.append(f'contact ({kind}) arrived {dt_prev:.1f} s after {st[0]} (possible missed next serve)')
                continue
            if not _is_live_or_init(st):
                _add(nxt, st, w)
                continue
            if st[0] == 'before_first_hit':
                _add(nxt, ('unknown',), w)
                continue
            _, hitter, phase, bounces, net_touched, s_side, snum, opp_glass, left_court, b1_risk, u_flag = st
            u_eff = u_flag or std_missing
            h_end = team_end[hitter]
            r_end = 'far' if h_end == 'near' else 'near'

            if y is None or 'y' in bad_pos:
                ws = c.get('wall_side')
                if ws == r_end:
                    p_opp_w = 1.0
                elif ws == h_end:
                    p_opp_w = 0.0
                else:
                    _add(nxt, ('unknown',), w)
                    missing.append(f'{kind} contact half (near vs far) unknown at contact {idx}')
                    continue
            else:
                p_opp_w = p_half(y, eff_sy, r_end)
            p_own_w = 1.0 - p_opp_w
            if not std_missing and 0.005 < p_opp_w < 0.995 and y is not None and eff_sy > 0.0:
                missing.append(f'{kind} contact is {abs(y - NET_Y):.2f} m from the net and depth std is {eff_sy:.2f} m')

            if phase == 'serve' and bounces == 0:
                mr_sw, mk_sw = _stretch_miss_risk(c, ('floor', 'racket', 'body'), mr_dict, missing)
                _serve_fault_transition(nxt, w, hitter, snum, u_eff, mr_sw, mk_sw)
            elif phase == 'serve' and bounces == 1:
                if kind == 'fence':
                    # Rule 7e / 9a: serve touching wire fence before 2nd bounce is a fault (even after net/glass)
                    mr_sf, mk_sf = _stretch_miss_risk(c, ('floor', 'racket'), mr_dict, missing)
                    _serve_fault_transition(nxt, w, hitter, snum, u_eff, mr_sf, mk_sf)
                else:
                    mr_g, mk_g = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                    new_b1r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_g)
                    _add(nxt, ('live', hitter, 'serve', 1, net_touched, s_side, snum, True, left_court, new_b1r, u_eff or (not mk_g)), w * p_opp_w)
                    if p_own_w > 0.0:
                        _add(nxt, ('unknown',), w * p_own_w)
            elif phase == 'rally' and bounces == 0:
                if p_opp_w > 0.0:
                    # Case 4b: direct glass/fence before floor vulnerable to missed floor bounce or racket touch
                    mr_w, mk_w = _stretch_miss_risk(c, ('floor', 'racket', 'body'), mr_dict, missing)
                    mr_w = 1.0 - (1.0 - b1_risk) * (1.0 - mr_w)
                    _add_with_miss(nxt, ('ended', other_team(hitter), 'glass_or_fence_before_floor', u_eff), w * p_opp_w, mr_w, mk_w)
                if p_own_w > 0.0:
                    if dt_hit is not None and dt_hit > 0.7:
                        _add(nxt, ('unknown',), w * p_own_w)
                        missing.append(f'long delay ({dt_hit:.2f} s) before own-side {kind} contact (possible missed opponent hit)')
                    elif kind == 'glass':
                        _add(nxt, st[:10] + (u_eff,), w * p_own_w)
                    else:
                        mr_w, mk_w = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                        _add_with_miss(nxt, ('ended', other_team(hitter), 'glass_or_fence_before_floor', u_eff), w * p_own_w, mr_w, mk_w)
            else:
                # phase == 'rally' and bounces == 1
                if p_opp_w > 0.0:
                    new_opp_glass = opp_glass or (kind == 'glass')
                    mr_g, mk_g = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
                    new_b1r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_g)
                    _add(nxt, ('live', hitter, 'rally', 1, net_touched, None, snum, new_opp_glass, left_court, new_b1r, u_eff or (not mk_g)), w * p_opp_w)
                if p_own_w > 0.0:
                    if opp_glass:
                        _add(nxt, st[:10] + (u_eff,), w * p_own_w)
                    else:
                        _add(nxt, ('unknown',), w * p_own_w)
                        missing.append(f'{kind} contact switched halves without an observed return at contact {idx}')
        return nxt

    # Unrecognized contact kind
    for st, w in dist.items():
        _add(nxt, st if not _is_live_or_init(st) else ('unknown',), w)
    missing.append(f'unrecognized contact kind {kind!r} at contact {idx}')
    return nxt


def _apply_one_contact(dist, c, idx, point, ends, players, team_end, mr_dict, expected_srv_team,
                       seen_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, allow_out_of_court,
                       unseen_lambda, evidence, missing):
    """Apply a single contact (handling `conf`, `kind_probs`, and `exited_court`) to `dist`."""
    kind = c.get('kind')
    conf, ok_c = _safe_float(c.get('conf', 1.0))
    if not ok_c or conf is None or conf < 0.0 or conf > 1.0:
        missing.append(f'invalid conf at contact {idx}')
        conf = 0.5
    if kind != 'unseen' and 0.0 < conf < 0.99:
        if any(_is_live_or_init(s) for s in dist):
            missing.append(f'uncertain {kind} contact at index {idx} (conf={conf:.2f})')

    kp = c.get('kind_probs')
    if isinstance(kp, dict) and kp:
        parsed_kp = {}
        for k, v in kp.items():
            fv, ok_v = _safe_float(v)
            if ok_v and fv is not None and fv > 0.0:
                parsed_kp[k] = fv
        tot_kp = sum(parsed_kp.values())
        if tot_kp > 0.0:
            kind_mix = {k: v / tot_kp for k, v in parsed_kp.items()}
            if len(kind_mix) > 1 and any(_is_live_or_init(s) for s in dist):
                parts = ', '.join(f'{k}={v:.2f}' for k, v in sorted(kind_mix.items()))
                missing.append(f'ambiguous contact kind at index {idx} ({parts})')
        else:
            kind_mix = {kind: 1.0}
    else:
        kind_mix = {kind: 1.0}

    is_first_racket = (not seen_racket) and ('racket' in kind_mix)

    if kind == 'unseen' and not kp:
        if conf >= 1.0:
            dist = _step_single_kind(
                dist, 'unseen', c, idx, point, ends, players, team_end, mr_dict, expected_srv_team,
                False, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, allow_out_of_court, unseen_lambda, evidence, missing,
            )
        elif conf > 0.0:
            d_yes = _step_single_kind(
                dist, 'unseen', c, idx, point, ends, players, team_end, mr_dict, expected_srv_team,
                False, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, allow_out_of_court, unseen_lambda, evidence, missing,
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
                    dist, k_i, c, idx, point, ends, players, team_end, mr_dict, expected_srv_team,
                    is_first_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, allow_out_of_court, unseen_lambda, evidence, missing,
                )
                for s, w in d_k.items():
                    _add(merged, s, w * conf * pk_i)
        dist = merged

    if c.get('exited_court'):
        ev = c.get('exit_via', point.get('exit_via'))
        mr_ex, mk_ex = _stretch_miss_risk(c, ('racket',), mr_dict, missing)
        dist = _apply_exited_court(dist, allow_out_of_court, ev, mr_ex, mk_ex, missing)

    return dist, kind_mix, conf


def _resolve_end_of_contacts(dist, point, allow_out_of_court, mr_dict, follow_tau, missing):
    """Resolve any probability mass still in live states after the final contact."""
    followed_for, ok_ff = _safe_float(point.get('followed_for'))
    if not ok_ff:
        followed_for = None
        missing.append('invalid followed_for value')
    elif followed_for is not None:
        followed_for = max(0.0, followed_for)

    played_on = point.get('played_on')
    ball_left_picture = bool(point.get('ball_left_picture', False))
    exited_court = bool(point.get('exited_court', False))

    # Post-last-contact stretch link_p (accepts point['link_p'] or point['post_link_p'])
    post_holder = {'link_p': point.get('link_p', point.get('post_link_p'))}

    if exited_court:
        mr_ex, mk_ex = _stretch_miss_risk(post_holder, ('racket',), mr_dict, missing, label='after last contact')
        dist = _apply_exited_court(dist, allow_out_of_court, point.get('exit_via'), mr_ex, mk_ex, missing)

    out = {}
    noted_b0 = noted_b1_play = noted_b1_pic = noted_b1_short = noted_b1_open = False

    for st, w in dist.items():
        if _is_serve_restartable(st):
            # A subsequent serve in the same clip might have been silently missed unless post-contact link_p / miss_rate rules it out
            mr_p, mk_p = _stretch_miss_risk(post_holder, ('racket',), mr_dict, missing, label='after serve fault/let')
            _add_with_miss(out, st, w, mr_p, mk_p)
            continue
        if not _is_live_or_init(st):
            _add(out, st, w)
            continue
        if st[0] == 'before_first_hit':
            _add(out, ('unknown',), w)
            if not noted_b0:
                missing.append('no deciding racket hit or landing contact was seen')
                noted_b0 = True
            continue
        _, hitter, phase, bounces, net_touched, _, snum, _, _, b1_risk, u_flag = st
        if bounces == 0:
            p_stays = net_touched if isinstance(net_touched, float) else 0.0
            if p_stays > 0.0:
                mr_post, mk_post = _stretch_miss_risk(post_holder, ('racket',), mr_dict, missing, label='after net')
                tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_post)
                if phase == 'serve':
                    _serve_fault_transition(out, w * p_stays, hitter, snum, u_flag, tot_r, mk_post)
                else:
                    _add_with_miss(out, ('ended', other_team(hitter), 'net', u_flag), w * p_stays, tot_r, mk_post)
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
            mr_post, mk_post = _stretch_miss_risk(post_holder, ('fence',), mr_dict, missing, label='after serve net-in')
            if ball_left_picture:
                _add(out, ('let', snum, u_flag), w * 0.6)
                _add(out, ('unknown',), w * 0.4)
                if not noted_b1_pic:
                    missing.append('ball left the picture after serve net-in bounce (wire fence touch not ruled out)')
                    noted_b1_pic = True
            elif played_on is False and (followed_for is not None and followed_for >= 1.2):
                _add_with_miss(out, ('let', snum, u_flag), w, mr_post, mk_post)
            elif played_on is False:
                _add_with_miss(out, ('let', snum, u_flag), w * 0.85, mr_post, mk_post)
                _add(out, ('unknown',), w * 0.15)
                if not noted_b1_short:
                    missing.append('follow duration after serve net-in bounce is short or unknown')
                    noted_b1_short = True
            elif played_on is True:
                _add(out, ('let', snum, True), w * 0.5)
                _add(out, ('unknown',), w * 0.5)
            else:
                p_let = (1.0 - math.exp(-((followed_for / follow_tau) ** 2))) if followed_for is not None else 0.7
                p_let = min(0.95, p_let)
                _add_with_miss(out, ('let', snum, u_flag), w * p_let, mr_post, mk_post)
                _add(out, ('unknown',), w * (1.0 - p_let))
                if not noted_b1_short:
                    missing.append('ball was not followed long enough after serve net-in bounce to rule out wire fence')
                    noted_b1_short = True
            continue

        # Normal rally or legal serve after 1 bounce, no 2nd bounce observed
        post_vuln = ('racket', 'fence') if phase == 'serve' else ('racket',)
        mr_post, mk_post = _stretch_miss_risk(post_holder, post_vuln, mr_dict, missing, label='after last contact')
        tot_r = 1.0 - (1.0 - b1_risk) * (1.0 - mr_post)

        if played_on is True:
            _add(out, ('unknown',), w)
            if not noted_b1_play:
                missing.append('players played on after the bounce; the return hit was not seen')
                noted_b1_play = True
        elif ball_left_picture:
            p_nr = 0.70 if (played_on is False and followed_for is not None and followed_for >= 1.2) else 0.30
            _add_with_miss(out, ('ended', hitter, 'not_returned', True), w * p_nr, tot_r, mk_post)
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
                p_nr = 1.0 - math.exp(-((followed_for / follow_tau) ** 2))
                if p_nr < SURE_THRESHOLD and not noted_b1_short:
                    missing.append(f'ball was only followed for {followed_for:.2f} s after the bounce; second bounce not seen')
                    noted_b1_short = True
            _add_with_miss(out, ('ended', hitter, 'not_returned', u_flag), w * p_nr, tot_r, mk_post)
            _add(out, ('unknown',), w * (1.0 - p_nr))
        else:
            if followed_for is None:
                p_nr = 0.0
                if not noted_b1_open:
                    missing.append('no second bounce, return, follow duration, or play-stop status after the bounce')
                    noted_b1_open = True
            else:
                p_nr = NOBODY_KNOWS_IF_PLAYED_ON * (1.0 - math.exp(-((followed_for / follow_tau) ** 2)))
                if not noted_b1_open:
                    missing.append('second bounce not seen and whether play stopped is unknown')
                    noted_b1_open = True
            _add_with_miss(out, ('ended', hitter, 'not_returned', u_flag), w * p_nr, tot_r, mk_post)
            _add(out, ('unknown',), w * (1.0 - p_nr))

    return out


# ---------------------------------------------------------------- weak evidence & output
def _apply_weak_evidence(m_A, m_B, m_open, m_not_ended, weak, evidence, players):
    """Apply optional weak evidence (`behaviour`, `change_of_ends`, `new_server`).

    - Racket taps move NOTHING.
    - Multiple non-tap behaviours combine in log-odds on `m_open` (capped at WEAK_MAX_STRENGTH),
      never overturn a ball lean, and never make a call sure.
    - `change_of_ends` and `new_server` move `p_ended` only, never `p_win`.
    """
    p_A_ball = m_A + 0.5 * m_open
    ended_mass_ball = m_A + m_B + m_open
    ball_p_win_A = (p_A_ball / ended_mass_ball) if ended_mass_ball > 1e-12 else 0.5
    p_win_A = ball_p_win_A
    p_ended = 1.0 - m_not_ended

    if not isinstance(weak, dict):
        return p_win_A, p_ended

    # 1. Behaviour (dict or list of dicts): combine all valid non-tap items in log-odds (Review 2.8)
    beh_raw = weak.get('behaviour')
    beh_list = beh_raw if isinstance(beh_raw, list) else ([beh_raw] if isinstance(beh_raw, dict) else [])
    log_odds_A = 0.0
    used_beh = False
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
        raw_p, ok_p = _safe_float(b.get('p', 0.65))
        if not ok_p or raw_p is None:
            continue
        raw_p = min(WEAK_MAX_STRENGTH, max(0.5, raw_p))
        if raw_p <= 0.5 or m_open <= 1e-9:
            if m_open <= 1e-9:
                evidence.append(f'weak behaviour ({kind or "reaction"}) not applied: ball contacts already decided')
            continue
        if m_A > m_B + 0.05 and w_team == 'B':
            evidence.append(f'weak behaviour ({kind or "reaction"} for B) ignored: conflicts with ball evidence for A')
            continue
        if m_B > m_A + 0.05 and w_team == 'A':
            evidence.append(f'weak behaviour ({kind or "reaction"} for A) ignored: conflicts with ball evidence for B')
            continue
        pA_i = raw_p if w_team == 'A' else (1.0 - raw_p)
        log_odds_A += math.log(pA_i / (1.0 - pA_i))
        used_beh = True
        evidence.append(f'weak behaviour ({kind or "reaction"} for {w_team}, p={raw_p:.2f}) nudged open ball mass')

    if used_beh and ended_mass_ball > 1e-12:
        open_pA = 1.0 / (1.0 + math.exp(-max(-20.0, min(20.0, log_odds_A))))
        open_pA = min(WEAK_MAX_STRENGTH, max(1.0 - WEAK_MAX_STRENGTH, open_pA))
        p_win_A = (m_A + m_open * open_pA) / ended_mass_ball

    # 2. Change of ends / new server: confirms game ended, NEVER shifts winner
    if weak.get('change_of_ends'):
        p_ended = max(p_ended, 0.99 if p_ended >= 0.5 else min(0.95, p_ended + 0.45))
        evidence.append('change of ends confirms game ended (does not indicate winner)')
    if weak.get('new_server'):
        p_ended = max(p_ended, 0.99 if p_ended >= 0.5 else min(0.95, p_ended + 0.45))
        evidence.append('new server confirms game ended (does not indicate winner)')

    return p_win_A, min(1.0, max(0.0, p_ended))


def _with_weak_evidence(dist, weak, evidence, players):
    """(chance of A, chance that the point ended). The weak evidence sees the call as it was before a guard opened a share of it, and that
    share (GUARDED) counts as a coin. So a guard brings the winner nearer to 0.5, whatever the weak evidence says."""
    m = {'A': 0.0, 'B': 0.0, 'open': 0.0, 'no end': 0.0}
    for s, w in dist.items():
        if s != GUARDED:
            m[s[1] if s[0] == 'ended' else 'no end' if _is_serve_restartable(s) else 'open'] += w
    kept, opened = m['A'] + m['B'] + m['open'], dist.get(GUARDED, 0.0)
    if opened <= 0.0:
        return _apply_weak_evidence(m['A'], m['B'], m['open'], m['no end'], weak, evidence, players)
    if kept <= 0.0:
        return 0.5, _apply_weak_evidence(0.0, 0.0, opened, m['no end'], weak, [], players)[1]
    up = (kept + opened) / kept
    p_A, p_ended = _apply_weak_evidence(m['A'] * up, m['B'] * up, m['open'] * up, m['no end'], weak, evidence, players)
    return (kept * p_A + opened * 0.5) / (kept + opened), p_ended


def to_decode_obs(point, result):
    """Build a single point observation dict compatible with `scripts/score/decode.decode()`."""
    players = point.get('players')
    ends = _parse_ends(point)
    obs = {
        'win': float(result['p_win']['A']),
        'real': float(result['p_ended']),
    }
    contacts = [c for c in (point.get('contacts') or []) if isinstance(c, dict)]
    start, ok_s = _safe_float(point.get('start'))
    end, ok_e = _safe_float(point.get('end'))
    if not ok_s:
        start = None
    if not ok_e:
        end = None
    if start is None and contacts:
        ts = []
        for c in contacts:
            ft, ok = _safe_float(c.get('t'))
            if ok and ft is not None:
                ts.append(ft)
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
    elif ss is not None and not isinstance(ss, bool):
        f, ok = _safe_float(ss)
        if ok and f is not None:
            obs['side'] = min(1.0, max(0.0, f))

    if point.get('call') is not None:
        obs['call'] = point['call']
    pz, ok_pz = _safe_float(point.get('pause'))
    if ok_pz and pz is not None:
        obs['pause'] = pz
    return obs


def _dedup(seq):
    seen, out = set(), []
    for item in seq:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ---------------------------------------------------------------- one point: walk, forget, stop, doubt
class _Setup:
    """What stays the same while one point is evaluated."""
    def __init__(self, point, ends, players, team_end, mr_dict, expected_srv_team, allow_out_of_court, ulam, fdt, ftau, first, eps, eps1=None):
        self.point, self.ends, self.players, self.team_end = point, ends, players, team_end
        self.mr_dict, self.expected_srv_team, self.allow_out_of_court = mr_dict, expected_srv_team, allow_out_of_court
        self.ulam, self.fdt, self.ftau, self.first, self.eps, self.eps1 = ulam, fdt, ftau, first, eps, eps1
        self.kept = {}                                       # `_walk_before`, `_before_exchange`
        self.used_eps1 = False                               # a reading forgot something for eps1

    def but(self, **kw):
        """The same set-up with some values changed."""
        g = copy.copy(self)
        g.kept = {}
        g.__dict__.update(kw)
        return g


def _parse_eps(raw, missing, name='eps'):
    """`eps` or `eps1` in [0, 1], or None (not given, or not usable)."""
    v, ok = _safe_float(raw)
    if not ok or (v is not None and not 0.0 <= v <= 1.0):
        missing.append(f'invalid {name} value (must be in [0, 1])')
        return None
    return v


def _kind_p(c, kind):
    """The stated chance that this contact is real and of this kind."""
    conf, ok = _safe_float(c.get('conf', 1.0))
    conf = conf if ok and conf is not None and 0.0 <= conf <= 1.0 else 0.5
    kp = c.get('kind_probs')
    if isinstance(kp, dict) and kp:
        vals = {k: _safe_float(v)[0] or 0.0 for k, v in kp.items()}
        tot = sum(v for v in vals.values() if v > 0.0)
        return conf * max(0.0, vals.get(kind, 0.0)) / tot if tot > 0.0 else 0.0
    return conf if c.get('kind') == kind else 0.0


def _has_stated_doubt(c):
    """True for a contact with a chance under 1: a detector made it. A contact typed as certain is a fact."""
    return c.get('kind') != 'unseen' and _kind_p(c, c.get('kind')) < 1.0


def _hits(contacts):
    """The contacts that are a racket hit more probably than not. This only chooses which hits are looked at: how much a
    hit counts is its own chance (`_settle`)."""
    return [i for i, c in enumerate(contacts) if _kind_p(c, 'racket') >= 0.5]


def _hitter(c, g):
    """(team, its chance) of the more probable hitter, or (None, 0)."""
    w, _ = _resolve_who(c, g.ends, g.players)
    tm = 'A' if w['A'] >= w['B'] else 'B'
    return (tm, w[tm]) if w[tm] > 0.5 else (None, 0.0)


def _side_from_later_bounces(contacts, g):
    """A ball that touched the net and bounced close to it: the later bounces say more clearly on which side it fell.
    Sets `_near_p` on the first bounce after a net contact.

    How high the ball touched the net says what the later bounces can prove. Too low to cross: they prove the hitter's own
    half. At the tape the ball can fall on either side, and a first bounce that lets it cross the net once more is as good
    in one direction as in the other. So the later bounces count for the hitter's own half, as far as the ball stayed there
    (`_stays_p`), and never for the other one. And at the tape a first bounce within its own stated error of the net stays
    open (rules 14.1e, 14.1g).

    The one bounce that is clearest about the side counts, not the product of all: their errors come from the
    same camera. It counts as far as the net contact is real and no hit is hidden before it (`link_p`, else the miss
    rate of a racket). When the first bounce itself leans to the other side than a later one, they prove nothing about it:
    a ball that clips the net may bounce once and spin back over it (rules 14.1e, 14.1g). `_side_open` is the chance that this
    is so: no hit lies between the two, and the later one is on the other side as far as its error lets it say so (all of it when
    it is far from the net, nothing on the line). That part of a ball that touched the net stays open, and only the rest is rewritten.
    """
    for i in range(1, len(contacts)):
        c = contacts[i]
        if c.get('kind') != 'floor' or _kind_p(contacts[i - 1], 'net') <= 0.0:
            continue
        def near(q):
            _, y, _, _, sy, _, bad = _pos_std(q)
            return None if bad or y is None or sy is None else p_half(y, sy, 'near')
        own = near(c)
        if own is None or c.get('_t') is None:
            continue
        net, best, held, prev, back = _kind_p(contacts[i - 1], 'net'), own, 1.0, c, 0.0
        tie, stays = 0.0, _stays_p(contacts[i - 1])[0]
        by = next((_resolve_who(q, g.ends, g.players)[0] for q in reversed(contacts[:i - 1]) if _kind_p(q, 'racket') >= 0.5), {})
        _, y0, _, _, sy0, _, _ = _pos_std(c)
        at_net = 1.0 - stays if abs(y0 - NET_Y) <= sy0 else 0.0
        for q in contacts[i + 1:]:
            if q.get('kind') != 'floor' or q['_t'] is None or q['_t'] - prev['_t'] > NET_DROP_S:
                break
            risk, known = _stretch_miss_risk(q, ('racket',), g.mr_dict, [])
            p = near(q)
            if not known or p is None:
                break
            held *= (1.0 - risk) * _kind_p(q, 'floor')
            tie = max(tie, held * at_net)
            if (p - 0.5) * (own - 0.5) < 0.0:                # as far as its own error says that it is over there: 1 cm over the line says next to nothing
                back = max(back, held * abs(2.0 * p - 1.0))
            pull = held * net * stays * by.get(g.ends['near' if p > 0.5 else 'far'], 0.0)
            cand = pull * p + (1.0 - pull) * own
            if abs(cand - 0.5) > abs(best - 0.5):
                best = cand
            prev = q
        if max(back, tie) > 0.0:
            c['_side_open'] = max(back, tie)
        if back < 1.0 and best != own:
            c['_near_p'] = own + (1.0 - back) * (best - own)


def _open_ends(dist, before, contacts, idx, g, look_on, at, missing):
    """The distribution after contact idx (`before`: ahead of it), with each end that the later contacts contradict made unknown,
    as far as those contacts are real (`_has_rally_continuation`). It takes weight from one team and leaves the other as it is, so it can
    turn a call: the walk may find another end later in the list.

    An end is looked at in the step that makes it, whatever is live beside it. A serve fault or a let is looked at only when hardly
    anything is live (then it is the main reading): beside a live rally the return of the serve has already made it less probable.
    What is still live stays live, so that a small rest is read to the last contact. at['died']: an end was not looked at.

    With `eps1` also: what was unknown before this contact saw the same contact. The share of the live part that ended here is the
    share of the unknown part that would have (DARK_END). It stays unknown, but `_dead_before_exchange` must not take it for live."""
    dark = before.get(('unknown',), 0.0) if g.eps1 is not None else 0.0
    was = sum(w for s, w in before.items() if s[0] == 'live')
    if dark > 0.0 and was > 0.0:
        ended = sum(max(0.0, w - before.get(s, 0.0)) for s, w in dist.items() if _saw_end(s))
        if ended > 0.0:
            dist, dark = dict(dist), dark * min(1.0, ended / was)
            dist[('unknown',)] -= dark
            _add(dist, DARK_END, dark)
    live = sum(w for s, w in dist.items() if _is_live_or_init(s))
    faded = live < 0.05 < sum(w for s, w in before.items() if _is_live_or_init(s))
    serve_side = lambda s: _is_serve_restartable(s) or (s[0] == 'ended' and s[2] == 'serve_fault')
    ends = [s for s, w in dist.items() if _saw_end(s) and s != AFTER_END
            and (faded or (not serve_side(s) and w > before.get(s, 0.0) + 1e-12))]
    if not ends:
        return dist
    if at is not None:
        at['died'] = True
    if not look_on:
        return dist
    c = contacts[idx]
    kind, reasons = c.get('kind'), {s[2] for s in ends if s[0] == 'ended'}
    if kind == 'racket' and 'not_returned' in reasons:
        reasons.add('serve_volley')
    if kind in ('glass', 'fence') and any(serve_side(s) for s in ends):
        reasons.add('serve_glass_or_fence')
    if kind == 'floor' and 'two_bounces' in reasons:
        fy = _pos_std(c)[1]
        if fy is not None and any(s[0] == 'ended' and s[2] == 'two_bounces' and (g.team_end[s[1]] == 'near') == (fy < NET_Y) for s in ends):
            reasons.add('comeback')
    goes_on = _has_rally_continuation(contacts, idx, reasons)
    if goes_on <= 0.0:
        return dist
    out = {}
    for s, w in dist.items():
        if s in ends:
            _add(out, AFTER_END, w * goes_on)
            w *= 1.0 - goes_on
        _add(out, s, w)
    if goes_on * sum(dist[s] for s in ends) > 0.05:                    # less than this is the small print of every stated doubt
        missing.append(f'later rally contacts contradict point end at contact {idx} (possible missed contact)')
    return out


def _walk(contacts, idx, n_c, dist, g, evidence, missing, prev_hit_t=None, look_on=True, at=None):
    """Apply contacts[idx:n_c] to `dist`. `prev_hit_t`: the time of the hit that the walk starts from, if it does.
    look_on: an end that later play contradicts becomes unknown (`_open_ends`). The walk always reads to the last contact.
    at: a dict that holds where an earlier walk stopped, so that this one goes on from there; it is brought up to date."""
    seen_racket, seen_prior_in_court_bounce, prev_hit_t, prev_any_t = (at or {}).get('seen') or (prev_hit_t is not None, False, prev_hit_t, prev_hit_t)
    close_dt = CLOSE_ORDER_FRAMES * g.fdt
    contacts = contacts[:n_c]

    while idx < n_c:
        c = contacts[idx]
        dist = _join_dust(dist)
        before = dist
        live_before = sum(w for s, w in dist.items() if _is_live_or_init(s))

        # B5: Two contacts of different non-unseen kinds closer than 1.5 frames -> both orders 50/50
        if (
            idx + 1 < n_c
            and c.get('kind') in NON_UNSEEN_KINDS
            and contacts[idx + 1].get('kind') in NON_UNSEEN_KINDS
            and c.get('kind') != contacts[idx + 1].get('kind')
            and c.get('_t') is not None
            and contacts[idx + 1].get('_t') is not None
            and 0.0 <= (contacts[idx + 1]['_t'] - c['_t']) < close_dt
        ):
            c1, c2 = c, contacts[idx + 1]
            # Order 1: c1 then c2
            m1, e1 = [], []
            d1, km1, cf1 = _apply_one_contact(
                dist, c1, idx, g.point, g.ends, g.players, g.team_end, g.mr_dict, g.expected_srv_team,
                seen_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, g.allow_out_of_court, g.ulam, e1, m1,
            )
            sr1 = seen_racket or ('racket' in km1 and cf1 >= 0.5)
            pt1 = c1['_t'] if ('racket' in km1 and cf1 >= 0.5 and c1['_t'] is not None) else prev_hit_t
            d1, km2, cf2 = _apply_one_contact(
                d1, c2, idx + 1, g.point, g.ends, g.players, g.team_end, g.mr_dict, g.expected_srv_team,
                sr1, pt1, c1['_t'], seen_prior_in_court_bounce, g.allow_out_of_court, g.ulam, e1, m1,
            )
            # Order 2: c2 then c1
            m2, e2 = [], []
            d2, km2b, cf2b = _apply_one_contact(
                dist, c2, idx + 1, g.point, g.ends, g.players, g.team_end, g.mr_dict, g.expected_srv_team,
                seen_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, g.allow_out_of_court, g.ulam, e2, m2,
            )
            sr2 = seen_racket or ('racket' in km2b and cf2b >= 0.5)
            pt2 = c2['_t'] if ('racket' in km2b and cf2b >= 0.5 and c2['_t'] is not None) else prev_hit_t
            d2, km1b, cf1b = _apply_one_contact(
                d2, c1, idx, g.point, g.ends, g.players, g.team_end, g.mr_dict, g.expected_srv_team,
                sr2, pt2, c2['_t'], seen_prior_in_court_bounce, g.allow_out_of_court, g.ulam, e2, m2,
            )
            merged = {}
            for s, w in d1.items():
                _add(merged, s, w * 0.5)
            for s, w in d2.items():
                _add(merged, s, w * 0.5)
            dist = merged
            evidence.extend(e1)
            evidence.extend(e2)
            missing.extend(m1)
            missing.extend(m2)
            if live_before > 0.05:
                missing.append(
                    f'contacts ({c1.get("kind")}, {c2.get("kind")}) within 1.5 frames at t={c1["_t"]:.2f} s; order is ambiguous'
                )
            if ('racket' in km1 and cf1 >= 0.5) or ('racket' in km2 and cf2 >= 0.5):
                seen_racket = True
                prev_hit_t = c2['_t']
            prev_any_t = c2['_t']
            dist = _open_ends(dist, before, contacts, idx + 1, g, look_on, at, missing)
            idx += 2
            continue

        dist, kind_mix, conf = _apply_one_contact(
            dist, c, idx, g.point, g.ends, g.players, g.team_end, g.mr_dict, g.expected_srv_team,
            seen_racket, prev_hit_t, prev_any_t, seen_prior_in_court_bounce, g.allow_out_of_court, g.ulam, evidence, missing,
        )

        if c.get('_t') is not None and c.get('kind') != 'unseen':
            prev_any_t = c['_t']

        if not seen_racket and 'floor' in kind_mix and conf >= 0.5:
            _, fy, _, _, _, _, b_fy = _pos_std(c)
            if fy is not None and 'y' not in b_fy:
                # Any floor bounce inside the service lines, OR any floor bounce >2.5s before the next
                # racket hit (e.g. a dropped 1st serve fault before a 2nd serve), signals a missed prior hit.
                nxt_r_t = next((cc['_t'] for cc in contacts[idx + 1:] if cc.get('kind') == 'racket' and cc.get('_t') is not None), None)
                far_in_time = (c.get('_t') is not None and nxt_r_t is not None and (nxt_r_t - c['_t']) > 2.5)
                if (NEAR_SERVICE_Y <= fy <= FAR_SERVICE_Y) or far_in_time:
                    seen_prior_in_court_bounce = True

        if 'racket' in kind_mix and conf >= 0.5:
            seen_racket = True
            if c.get('_t') is not None:
                prev_hit_t = c['_t']

        # Post-end rally continuation check
        dist = _open_ends(dist, before, contacts, idx, g, look_on, at, missing)
        idx += 1
    if at is not None:
        at['seen'] = (seen_racket, seen_prior_in_court_bounce, prev_hit_t, prev_any_t)
    return dist


def _walk_before(contacts, k, g):
    """The walk up to hit k that hides no end -> (dist, where it stopped). Kept in `g`: the calls of one point share it."""
    key = tuple(id(c) for c in contacts[:k])
    if key not in g.kept:
        at = {}
        g.kept[key] = (_walk(contacts, 0, k, dict(g.first), g, [], [], look_on=False, at=at), at, contacts[:k])
    return g.kept[key][:2]


def _own_side(c, team, g):
    """The chance that this place is on the half of `team`, 0 when the place or its error is not given."""
    x, y, _, _, sy, _, bad = _pos_std(c)
    p = None if bad or x is None else p_half(y, sy, g.team_end[team])
    return p or 0.0


def _answer(contacts, i, j, g):
    """Hit j as the answer to hit i -> (chance that j is a racket hit of the other team, chance that both are on their own
    side of the net). (0, 0) when it cannot be one: a serve, no time or place, too late for a rally, too fast for a ball."""
    a, b = contacts[i], contacts[j]
    ta, tb = _hitter(a, g)[0], _hitter(b, g)[0]
    if b.get('is_serve') or a.get('_t') is None or b.get('_t') is None or ta is None or tb != other_team(ta):
        return 0.0, 0.0
    cross, dt = _own_side(a, ta, g) * _own_side(b, tb, g), b['_t'] - a['_t']
    if cross <= 0.0 or not 0.0 < dt <= VERIFIED_MAX_S:
        return 0.0, 0.0
    (xa, ya), (xb, yb) = _pos_std(a)[:2], _pos_std(b)[:2]
    if math.hypot(xb - xa, yb - ya) > VERIFIED_MAX_SPEED * dt:
        return 0.0, 0.0
    return _kind_p(b, 'racket') * _hitter(b, g)[1], cross


def _alone(contacts, i, g):
    """True when no contact of another kind is so close in time to contact i that their order is open."""
    near = [contacts[j] for j in (i - 1, i + 1) if 0 <= j < len(contacts)]
    return all(c.get('_t') is not None and abs(c['_t'] - contacts[i]['_t']) >= CLOSE_ORDER_FRAMES * g.fdt
               for c in near if c.get('kind') in NON_UNSEEN_KINDS and c.get('kind') != contacts[i].get('kind'))


def _as_real(c, g):
    """This contact as it is when it is a racket hit of its more probable hitter."""
    who, known = _resolve_who(c, g.ends, g.players)
    tm = 'A' if who['A'] >= who['B'] else 'B'
    c = dict(c, kind='racket', kind_probs=None, conf=1.0, who={tm: 1.0, other_team(tm): 0.0} if known else tm)
    c.pop('who_p', None)
    return c


def _as_other(c, g):
    """This contact as it is when it is NOT that: no contact, one of another kind, or a hit of the other team."""
    who, _ = _resolve_who(c, g.ends, g.players)
    tm = 'A' if who['A'] >= who['B'] else 'B'
    kinds = {k: _kind_p(c, k) for k in {c.get('kind'), *(c.get('kind_probs') or {})}}
    hit = kinds.get('racket', 0.0)
    kinds['racket'] = hit * (1.0 - who[tm])
    kinds = {k: v for k, v in kinds.items() if v > 1e-12}
    conf, left = sum(kinds.values()), 1.0 - hit * who[tm]
    if not kinds or left <= 1e-12:
        return dict(c, conf=0.0)
    rest = max(1e-12, 1.0 - who[tm])
    out = dict(c, kind=max(kinds, key=kinds.get), kind_probs=kinds, conf=min(1.0, conf / left),
               who={tm: 0.0, other_team(tm): who[other_team(tm)] / rest}, is_serve=False)
    out.pop('who_p', None)
    return out


def _forget_start(contacts, g):
    """(k, k+1, k+2) as indices: hit k that the other team answered across the net, and that answer was answered too. So k
    is at most the second hit before the last one: ONE answer is no proof, a tap of a dead ball is often tapped back (2 of
    18 points of the development film). None when there is no such hit, and while k is the serve or the return of serve: a
    fault, a let and the box are decided there and stay.

    With a marked serve, k is at least the third hit after it (two hits in a row by one team count as one). With no
    marked serve the list may begin anywhere: then the two hits before k must be answered too.
    The best k is the one whose answers are the most certain; of equals the last one.
    """
    hits = _hits(contacts)
    serves = [i for i, c in enumerate(contacts) if c.get('is_serve') is True]
    if serves:
        hits = [i for i in hits if i >= serves[-1]]
    pairs = [_answer(contacts, a, b, g) for a, b in zip(hits, hits[1:])]
    teams = [_hitter(contacts[i], g)[0] for i in hits]
    best = []
    for n in range(2, len(hits) - 2):
        weight = pairs[n][0] * pairs[n][1] * pairs[n + 1][0] * pairs[n + 1][1]
        if serves:
            guarded = 1 + sum(a != b for a, b in zip(teams[:n], teams[1:n + 1])) >= 3
        else:
            guarded = all(p * cross >= 0.5 for p, cross in (pairs[n - 1], pairs[n - 2]))
        if weight > 0.0 and guarded and _alone(contacts, hits[n], g) and _alone(contacts, hits[n + 2], g):
            best.append((round(weight * _kind_p(contacts[hits[n]], 'racket'), 2), n))
    for _, n in sorted(best, reverse=True):
        # What lies between k and k+2 must let the ball live
        k, k1, k2 = hits[n:n + 3]
        d = _walk(_with_real(contacts, k1, k2, g), k + 1, k2 + 1, {_live_hit(teams[n], False): 1.0}, g, [], [], contacts[k]['_t'])
        if sum(w for s, w in d.items() if s[0] == 'live') >= 0.5:
            return k, k1, k2
    return None


def _last_verified_hit(contacts, g):
    """The hit k from which the call may start (`_forget_start`), or None."""
    start = _forget_start(contacts, g)
    return start and start[0]


def _with_real(contacts, k1, k2, g):
    q = list(contacts)
    q[k1], q[k2] = _as_real(q[k1], g), _as_real(q[k2], g)
    return q


def _live_hit(team, unsure):
    return ('live', team, 'rally', 0, False, None, 1, False, False, 0.0, unsure)


def _dead_before(before, eps):
    """(the chance that the ball was dead at hit k, True when eps denies an end that was seen). `eps` is that chance for a
    list that shows no end before k. An end that WAS seen there is not forgotten: play that went on makes it less probable
    against the LIVE part of the list, by the factor eps. What the list leaves unknown speaks for neither, however much that
    is: only the ratio of the two counts. When neither is left (a hitter or a place that nobody can read made all of the
    list unknown), an end may lie in what cannot be read, and nothing is forgotten."""
    seen = sum(w for s, w in before.items() if _saw_end(s))
    live = sum(w for s, w in before.items() if _is_live_or_init(s))
    if seen <= 0.0:
        return (eps if live > 0.0 else 1.0), False
    tot = seen * eps + live
    return max(eps, seen * eps / tot if tot > 0.0 else 1.0), eps == 0.0


def _tell_two(contacts, g, evidence, missing, look_on=True):
    """What one list says, before its end is closed: forget what TWO answers allow to forget (`eps`), and walk to the last contact.
    -> (dist, index of hit k, or 0)

    The forget has a weight: the chance that both answers are hits of the right teams from the right sides. On the rest
    of the weight (the first answer is not real; the second is not; a side is wrong) the walk forgets nothing."""
    start, n_c = _forget_start(contacts, g), len(contacts)
    if start is not None and g.eps is None:
        missing.append('eps not provided (doubt from before an answered hit is kept)')
    if start is None or g.eps is None:
        dist = _walk(contacts, 0, n_c, dict(g.first), g, evidence, missing, look_on=look_on)
    else:
        k, k1, k2 = start
        before, at = _walk_before(contacts, k, g)
        dead, denied = _dead_before(before, g.eps)
        t, (tm, p_tm) = contacts[k]['_t'], _hitter(contacts[k], g)
        live = (1.0 - dead) * _kind_p(contacts[k], 'racket') * p_tm
        a1, _ = _answer(contacts, k, k1, g)
        a2, _ = _answer(contacts, k1, k2, g)
        sides = _own_side(contacts[k], tm, g) * _own_side(contacts[k1], other_team(tm), g) * _own_side(contacts[k2], tm, g)
        both = _with_real(contacts, k1, k2, g)
        evidence.append(f'hit at {t:.2f} s was answered across the net, and the answer too: doubt from before it is dropped')
        if 1.0 - live > 1.0 - SURE_THRESHOLD:
            missing.append(f'the answered hit at {t:.2f} s that the call starts from is only {live:.3f} sure')
        if 1.0 - a1 * a2 * sides > 1.0 - SURE_THRESHOLD:
            missing.append(f'the two answers after the hit at {t:.2f} s are only {a1 * a2 * sides:.3f} sure (doubt from before it is kept on the rest)')
        if denied:
            missing.append(f'eps 0 says that the ball was live at {t:.2f} s, but an end was seen before it')
        d = {_live_hit(tm, denied or not _resolve_who(contacts[k], g.ends, g.players)[1]): live}
        _add(d, ('unknown',), 1.0 - live)
        d = _walk(both, k + 1, k2 + 1, d, g, evidence, missing, t)
        lost = sum(w for s, w in d.items() if s[0] != 'live')   # the ball died between the answers: then they prove nothing
        d = {s: w for s, w in d.items() if s[0] == 'live'}
        _add(d, ('unknown',), lost)
        parts = [(a1 * a2 * sides, _walk(both, k2 + 1, n_c, d, g, evidence, missing, contacts[k2]['_t'], look_on=look_on))]
        for w, q in ((a1 * a2 * (1.0 - sides), both),
                     (1.0 - a1, contacts[:k1] + [_as_other(contacts[k1], g)] + contacts[k1 + 1:]),
                     (a1 * (1.0 - a2), both[:k2] + [_as_other(contacts[k2], g)] + contacts[k2 + 1:])):
            if w > 1e-9 and at.get('died'):                  # the walk must look on from the end that was seen
                parts.append((w, _walk(q, 0, n_c, dict(g.first), g, [], [], look_on=look_on)))
            elif w > 1e-9:
                parts.append((w, _walk(q, k, n_c, before, g, [], [], look_on=look_on, at=dict(at))))
        dist = {}
        for w, part in parts:
            for s, m in part.items():
                _add(dist, s, w * m)
    return dist, start[0] if start else 0


def _may_be_serve(contacts, k, g):
    """True when hit k can be a serve: it is marked, or nothing rules it out. A hit by the team that does not serve, one from in front
    of the service line, and one after a hit of the other team are no serves."""
    c, (tm, _) = contacts[k], _hitter(contacts[k], g)
    if c.get('is_serve') is True:
        return True
    if g.expected_srv_team is not None and tm is not None and tm != g.expected_srv_team:
        return False
    y = _pos_std(c)[1]
    if y is not None and NEAR_SERVICE_Y + 0.5 < y < FAR_SERVICE_Y - 0.5:
        return False
    return not any(_hitter(contacts[i], g)[0] == other_team(tm) for i in _hits(contacts[:k])) if tm else True


def _last_exchange(contacts, g):
    """(k, k+1) as indices: the last hit that the other team answered across the net while the ball was alive between the two, or
    None. The serve is never k: what decides a serve (the box, a let, a fault) stays."""
    hits = _hits(contacts)
    for k, k1 in reversed(list(zip(hits, hits[1:]))):
        p, cross = _answer(contacts, k, k1, g)
        if p * cross <= 0.0 or _may_be_serve(contacts, k, g) or not (_alone(contacts, k, g) and _alone(contacts, k1, g)):
            continue
        d = _walk(_with_real(contacts, k1, k1, g), k + 1, k1 + 1, {_live_hit(_hitter(contacts[k], g)[0], False): 1.0}, g, [], [], contacts[k]['_t'])
        if sum(w for s, w in d.items() if s[0] == 'live') >= 0.5:
            return k, k1
    return None


def _before_exchange(contacts, k, g):
    """What the list says up to hit k, no end hidden. The exchanges before k have dropped the doubt from before them in the same
    way, so that an end which seemed to be there early in a long rally is not weighed against what little of the list is left."""
    key = ('exchange', *(id(c) for c in contacts[:k]))
    if key not in g.kept:
        g.kept[key] = (_tell(contacts[:k], g, [], [], look_on=False)[0], contacts[:k])
    return g.kept[key][0]


def _dead_before_exchange(before, eps1):
    """(what is dead at hit k as a distribution, the chance that the ball was live). Bayes, with `eps1` the chance that two knocks of
    a dead ball look like an exchange:
      - an end that was seen counts by the factor eps1 against the live part of the list and half of what is unknown (a coin). What was
        unknown already when that end was seen counts as an end too (DARK_END), so a gap before an end does not remove the end;
      - an end that was seen keeps its winner, and a let, a fault, and a serve that touched the net and was played (a let) have none;
      - of what is unknown, eps1 stays, or all of it when that is less. So the forget never makes a doubt smaller than eps1.
      - in all, `eps1` is the least that is not live, also when nothing was seen or unknown before k.
    eps1 counts as ONE_CONTACT_DOUBT at least: one answer is one contact. And no call is sure because of it (`evaluate_point`)."""
    price = max(eps1, ONE_CONTACT_DOUBT)
    tot = sum(before.values()) or 1.0
    played_let = lambda s: s[0] == 'live' and s[2] == 'serve' and s[4] is not False
    seen = {s: w / tot for s, w in before.items() if _saw_end(s) or s == DARK_END or played_let(s)}
    unknown = before.get(('unknown',), 0.0) / tot
    n_seen = sum(seen.values())
    live = max(0.0, 1.0 - n_seen - unknown)
    against = n_seen * price + live + 0.5 * unknown
    if against <= 0.0:
        return {AFTER_END: 1.0}, 0.0
    dead_seen = n_seen * price / against
    hidden = max((1.0 - dead_seen) * min(price, unknown), price - dead_seen)
    dead, named = {}, 0.0
    for s, w in seen.items():
        if s[0] == 'ended':
            part = w * price / against * (1.0 - ONE_CONTACT_DOUBT)
            _add(dead, s, part)
            named += part
    _add(dead, AFTER_END, dead_seen - named)
    _add(dead, ('unknown',), hidden)
    return dead, 1.0 - dead_seen - hidden


def _tell(contacts, g, evidence, missing, look_on=True):
    """`_tell_two`, and before that: forget what ONE answer allows to forget, at the last exchange, for the price `eps1`.
    -> (dist, index of hit k, or 0)

    The forget counts as far as both hits are real, by the right teams, from the right sides. On the rest nothing is forgotten."""
    pair = _last_exchange(contacts, g) if g.eps1 is not None else None
    if pair is None:
        return _tell_two(contacts, g, evidence, missing, look_on)
    (k, k1), n_c = pair, len(contacts)
    t, (tm, p_tm) = contacts[k]['_t'], _hitter(contacts[k], g)
    real, (a1, sides) = _kind_p(contacts[k], 'racket') * p_tm, _answer(contacts, k, k1, g)
    dead, live = _dead_before_exchange(_before_exchange(contacts, k, g), g.eps1)
    one = contacts[:k] + [_as_real(contacts[k], g)] + contacts[k + 1:]
    both = _with_real(one, k1, k1, g)
    weight, dist = real * a1 * sides, {}
    g.used_eps1 = True
    evidence.append(f'eps1 used: the hit at {t:.2f} s was answered at {contacts[k1]["_t"]:.2f} s: doubt from before it is dropped at the price {max(g.eps1, ONE_CONTACT_DOUBT):.3f}, on {weight:.3f} of the weight')
    missing.append(f'the call starts from the exchange at {t:.2f} s (one answer): the ball was live there with a chance of {live:.3f}')
    d = _walk(both, k + 1, k1 + 1, {_live_hit(tm, not _resolve_who(contacts[k], g.ends, g.players)[1]): live}, g, evidence, missing, t)
    on = {s: w for s, w in d.items() if s[0] == 'live'}
    _add(dead, ('unknown',), live - sum(on.values()))        # the ball died between the two: then the answer proves nothing
    for part in (dead, _walk(both, k1 + 1, n_c, on, g, evidence, missing, contacts[k1]['_t'], look_on=look_on)):
        for s, w in part.items():
            _add(dist, s, w * weight)
    for w, q in ((real * a1 * (1.0 - sides), both),
                 (real * (1.0 - a1), one[:k1] + [_as_other(contacts[k1], g)] + contacts[k1 + 1:]),
                 (1.0 - real, contacts[:k] + [_as_other(contacts[k], g)] + contacts[k + 1:])):
        if w > 1e-9:
            for s, m in _tell_two(q, g, [], [], look_on)[0].items():
                _add(dist, s, w * m)
    return dist, k


def _settle(contacts, end, g, evidence, missing):
    """The outcome of one list: forget, walk, close. -> (normalised dist, index of the hit that the call starts from, or 0)"""
    dist, start = _tell(contacts, g, evidence, missing)
    dist = _resolve_end_of_contacts(dist, end, g.allow_out_of_court, g.mr_dict, g.ftau, missing)
    tot = sum(dist.values())
    return ({s: w / tot for s, w in dist.items()} if tot > 0.0 else {('unknown',): 1.0}), start


def _reading(dist):
    """The chances of the teams and the main reason of one distribution, from the ball alone."""
    m, why = {'A': 0.0, 'B': 0.0, 'unknown': 0.0}, {}
    for s, w in dist.items():
        team, reason = (s[1], s[2]) if s[0] == 'ended' else ('no end', 'let' if s[0] == 'let' else 'serve_fault') if _is_serve_restartable(s) else ('unknown', 'unknown')
        m[team] = m.get(team, 0.0) + w
        why[reason] = why.get(reason, 0.0) + w
    over = m['A'] + m['B'] + m['unknown']
    a = (m['A'] + 0.5 * m['unknown']) / over if over > 1e-12 and m.get('no end', 0.0) <= 0.5 else 0.5
    return {'p_win': {'A': a, 'B': 1.0 - a}, 'reason': max(why, key=why.get), 'p_unknown': m['unknown']}


def _outcome(dist):
    """(the outcome that holds the most: a team, 'let', 'first_serve_fault' or 'unknown'; its most probable reason)"""
    m, why = {'unknown': 0.0}, {}
    for s, w in dist.items():
        o = s[1] if s[0] == 'ended' else s[0]
        m[o] = m.get(o, 0.0) + w
        if s[0] == 'ended':
            why.setdefault(o, {}).setdefault(s[2], 0.0)
            why[o][s[2]] += w
    o = max(m, key=m.get)
    return o, max(why[o], key=why[o].get) if o in why else None


def _one_contact_doubt(contacts, first, end, dist, g, missing):
    """Where the outcome turns when ONE stated contact is wrong, keep at least ONE_CONTACT_DOUBT on that.

    Tried from the contact `first` on (the last hit that was answered twice: a wrong contact before it does not turn the
    outcome), for each contact that a detector stated with a chance under 1: it is not there; it is of the kind that is
    confused with it. The outcome turns when another one holds the most: the other team, a let, a first-serve fault, or
    nothing at all. And for the last hit, which nobody answered:
      - a body and not a racket, when `kind_probs` has no word on 'body' (a detector that cannot see it cannot rule it out);
      - hit after a second bounce that was not seen;
      - a comeback over the net off the glass that was in truth a hit of the other team that was not seen;
      - touched in flight by a player before it came down (the partner when the hitter wins, a receiver when the ball
        goes out or into the wall), unless the first contact after it has `untouched_p`, the word of a gap solver.
    The doubt goes where the outcome would go: to the other team, else to unknown. The doubts do not add up: they are one
    guess, that one contact of the ending is wrong.
    """
    call, _ = _outcome(dist)
    if call == 'unknown' or not any(_has_stated_doubt(c) for c in contacts):
        return dist
    hits = _hits(contacts)
    last = hits[-1] if hits else None
    turned = []                                              # (doubt still to add, the state that then holds, why)

    def turns(doubt, to, reason, why):
        if doubt > 0.0 and to != call:
            turned.append((doubt, ('ended', to, reason, True) if to in TEAMS else ('unknown',), why))

    def tried(i, new, doubt, why):
        if doubt <= 0.0:
            return
        q = contacts[:i] + ([dict(contacts[i], **new)] if new else []) + contacts[i + 1:]
        if not new and i + 1 < len(contacts) and contacts[i].get('link_p') is not None and contacts[i + 1].get('link_p') is not None:
            a, b = _safe_float(contacts[i]['link_p'])[0], _safe_float(contacts[i + 1]['link_p'])[0]
            q[i] = dict(q[i], link_p=(a or 0.0) * (b or 0.0))
        turns(doubt, *_outcome(_settle(q, end, g, [], [])[0]), why)

    for i, c in enumerate(contacts):
        kind = c.get('kind')
        if i < first or not _has_stated_doubt(c) or kind not in KIND_CONFUSIONS:
            continue
        doubt, at = ONE_CONTACT_DOUBT - (1.0 - _kind_p(c, kind)), f'the {kind} contact at index {i}'
        tried(i, None, doubt, f'the outcome turns if {at} is not real')
        for k2 in KIND_CONFUSIONS[kind]:
            new = {'kind': k2, 'kind_probs': None, 'is_serve': False}
            if kind != 'body':                               # a body and a racket belong to the same player
                new['who'] = None
            tried(i, new, doubt, f'the outcome turns if {at} is a {k2} contact')
        if i == last and 'body' not in (c.get('kind_probs') or {}):
            tried(i, {'kind': 'body', 'kind_probs': None}, ONE_CONTACT_DOUBT, f'the outcome turns if {at} is a body and not a racket (the finder does not say)')

    by = _hitter(contacts[last], g)[0] if last is not None and _has_stated_doubt(contacts[last]) else None
    if by is not None and call != 'let':                     # a net serve that touches a player stays a let (rule 9.1b)
        down = next((q for q in contacts[last + 1:] if q.get('kind') in ('floor', 'glass', 'fence')), None)
        if down is not None:
            x, y = _pos_std(down)[:2]
            here = down.get('wall_side') == g.team_end[by] if y is None else p_half(y, 0.0, g.team_end[by]) > 0.5
            outside = down['kind'] == 'floor' and x is not None and y is not None and not (0.0 <= x <= COURT_WIDTH and 0.0 <= y <= COURT_LENGTH)
            if by == call or outside or not here:            # in the net or on their own floor the hitters lose either way
                up, ok = _safe_float(down.get('untouched_p'))
                given = ok and up is not None and 0.0 <= up <= 1.0
                risk = _stretch_miss_risk(down, ('racket', 'body'), g.mr_dict, [])[0]
                turns((1.0 - up if given else ONE_CONTACT_DOUBT) - risk, other_team(by) if by == call else by, 'body',
                      'a player may have touched the ball after the last hit ' + (f'(untouched_p is {up:.3f})' if given else '(untouched_p is not given)'))
    if by is not None and by == call and not contacts[last].get('is_serve'):
        since = contacts[(hits[-2] + 1 if len(hits) > 1 else 0):last]
        if any(_kind_p(q, 'floor') >= 0.5 for q in since):
            risk = _stretch_miss_risk(contacts[last], ('floor',), g.mr_dict, [])[0]
            turns(ONE_CONTACT_DOUBT - risk, other_team(by), 'two_bounces', 'the last hit may come after a second bounce that was not seen')
        glass = False
        for q in contacts[last + 1:]:
            glass = glass or q.get('kind') == 'glass'
            y = _pos_std(q)[1]
            if glass and q.get('kind') == 'floor' and y is not None and p_half(y, 0.0, g.team_end[by]) > 0.5:
                risk = _stretch_miss_risk(q, ('racket',), g.mr_dict, [])[0]
                turns(ONE_CONTACT_DOUBT - risk, other_team(by), 'two_bounces', 'the ball came back over the net off the glass: a hit of the other team may be missing')
                break
    if not turned:
        return dist
    most, tot = max(x[0] for x in turned), sum(x[0] for x in turned)
    out = {}
    for s, w in dist.items():
        _add(out, s, w * (1.0 - most))
    for doubt, s, why in turned:
        missing.append(why)
        _add(out, s, most * doubt / tot)
    return out


def _with_t_stop(contacts, g, evidence, missing):
    """The outcome with the contacts after `t_stop` left out: play had stopped by then, so they are not rally contacts. Its
    error makes the place of the cut uncertain, so each place counts with its chance.

    It says nothing about the contacts before it: they may be hits of a dead ball. A knock after it is a knock of a dead ball and
    does not say that play went on, with two exceptions. A hit that came while a ball that had bounced once could still be up may be its
    return (`_hit_back`). And where the contacts after it go on as a rally, t_stop itself is in doubt (`_stop_too_early`)."""
    ts, ok = _safe_float(g.point.get('t_stop'))
    sd, ok_s = _safe_float(g.point.get('t_stop_s'))
    if not ok:
        missing.append('invalid t_stop value')
    elif ts is not None and (not ok_s or sd is None or sd <= 0.0):
        missing.append('t_stop is not used: its error (t_stop_s) is missing, zero or invalid')
        ts = None
    if ts is None:
        d, k = _settle(contacts, g.point, g, evidence, missing)
        return _one_contact_doubt(contacts, k, g.point, d, g, missing)
    timeless = any(c.get('_t') is None for c in contacts)     # these sort to the end: nobody knows on which side of t_stop they are

    def closing(kept, cut):
        """The statements on the time after the last contact that is kept. A contact after the cut says how far the ball was followed."""
        end = dict(g.point)
        if end.get('played_on') is None:
            end['played_on'] = False
        if cut:
            seen = next((c for c in cut if c.get('kind') != 'unseen'), None)
            end['link_p'] = seen.get('link_p') if seen else g.point.get('link_p')
            end['followed_for'] = max(0.0, cut[0]['_t'] - kept[-1]['_t']) if kept and None not in (kept[-1].get('_t'), cut[0].get('_t')) else None
            for key in ('ball_left_picture', 'exited_court', 'post_link_p'):
                end.pop(key, None)
        return end

    def after(c):
        """The chance that play stopped after this contact."""
        return 1.0 if c.get('_t') is None else norm_cdf((ts - c['_t']) / sd)

    out, reach = {}, 1.0
    for n in range(len(contacts) + 1):
        nxt = min(reach, after(contacts[n])) if n < len(contacts) else 0.0
        w, reach = reach - nxt, nxt
        if w <= 0.0:
            continue
        kept, cut = contacts[:n], contacts[n:]
        if w <= 1e-6:
            _add(out, ('unknown',), w)
            continue
        too_early = _stop_too_early(cut, g)
        if too_early > 0.0:
            _add(out, ('unknown',), w * too_early)
            if g.eps1 is not None:
                g.used_eps1 = True
                evidence.append(f'eps1 used: the contacts after t_stop ({ts:.2f} s) look like an exchange; they are knocks of a dead ball with a chance of {1.0 - too_early:.3f}')
            if w > 1e-3:
                missing.append(f'the contacts after t_stop ({ts:.2f} s) go on as a rally: t_stop may be too early (chance {too_early:.2f})')
            w *= 1.0 - too_early
            if w <= 0.0:
                continue
        end, part = closing(kept, cut), {}
        for share, q, back in _hit_back(kept, cut, g):
            now = dict(end, played_on=True) if back else end  # a ball that was still live at the cut was hit back in time
            d, k = _settle(q, now, g, evidence, missing)
            for s, m in _one_contact_doubt(q, k, now, d, g, missing).items():
                _add(part, s, share * m)
        if any(_has_stated_doubt(c) for c in cut):           # a contact that may not be real proves nothing on the time after the last one
            end = closing(kept, [c for c in cut if not _has_stated_doubt(c)])
            d, k = _settle(kept, end, g, [], [])
            part = _proven_at_most(part, _one_contact_doubt(kept, k, end, d, g, []), missing)
        for s, m in part.items():
            _add(out, _mark_unsure(s) if timeless else s, w * m)
    if any(after(c) < 0.5 for c in contacts):
        evidence.append(f'contacts after play stopped ({ts:.2f} s) are left out')
    return out


def _proven_at_most(dist, limit, missing):
    """The same chances, with no more of them proven (no missing statement on the way) than in `limit`, for each team, a let and a fault."""
    out, (have, most) = {}, (_proven_by_outcome(d) for d in (dist, limit))
    for s, w in dist.items():
        o = s[1] if s[0] == 'ended' else s[0]
        keep = min(1.0, most.get(o, 0.0) / have[o]) if o in have and not s[-1] else 1.0
        _add(out, s, w * keep)
        if keep < 1.0:
            _add(out, _mark_unsure(s), w * (1.0 - keep))
    if any(have[o] > most.get(o, 0.0) + 1e-3 for o in have):
        missing.append('a contact after t_stop that may not be real is no proof of what came before it')
    return out


def _hit_back(kept, cut, g):
    """[(share, contacts, True when the ball may have been hit back)] for a list that t_stop cuts. A hit of the other team after the cut
    may be the return, when it comes at most SECOND_BOUNCE_S after the first bounce that follows the last hit. Later than that the ball
    must have bounced again: a knock of a dead ball, whatever it looks like. When the list has a longer time between two contacts after
    that bounce, it lacks a contact there, perhaps a hit, and then a later hit may be the return as well.

    Each hit after the cut is looked at, not only the first, and counts as far as it is real. It speaks against "not returned" and not against
    an end that was seen before it. So it takes weight from one team only, and it can turn a call. Which bounce is the first real one can change the answer: then each case is read by itself, with its own chance."""
    hits = _hits(kept)
    if not hits:
        return [(1.0, kept, False)]
    a = kept[hits[-1]]
    (by, p_by), (xa, ya) = _hitter(a, g), _pos_std(a)[:2]
    knocks = []
    for c in cut:
        p, t = _kind_p(c, 'racket'), c.get('_t')
        if p <= 0.0 or c.get('is_serve'):
            continue
        x, y = _pos_std(c)[:2]
        if ((by is not None and _hitter(c, g)[0] == by)      # the same team
                or (None not in (t, a.get('_t'), xa, ya, x, y) and math.hypot(x - xa, y - ya) > VERIFIED_MAX_SPEED * (t - a['_t']))      # no ball is that fast
                or (by is not None and y is not None and _own_side(c, other_team(by), g) <= 0.0 and _pos_std(c)[4] is not None)):         # the wrong side of the net
            p *= 1.0 - _kind_p(a, 'racket') * (p_by if by else 1.0)       # no return of hit a; as far as a is not real it may return the hit before
        if p > 1e-9:
            knocks.append((p, t))
    if not knocks:
        return [(1.0, kept, False)]
    down = [i for i in range(hits[-1] + 1, len(kept)) if _kind_p(kept[i], 'floor') > 0.0 and kept[i].get('_t') is not None]

    def back(i):
        """The chance of a return when bounce i is the first real one."""
        no, sound = 1.0, _no_long_gap(kept[i:])
        for p, t in knocks:
            late = t is not None and t - kept[i]['_t'] > SECOND_BOUNCE_S
            no *= 1.0 - (p * (1.0 - sound) if late else p)
        return 1.0 - no
    cases, free = [], 1.0                                    # (chance that bounce i is the first real one, i, chance of a return)
    for i in down:
        p = _kind_p(kept[i], 'floor')
        cases.append((free * p, i, back(i)))
        free *= 1.0 - p
        if free <= 0.0:
            break
    up = 1.0 - math.prod(1.0 - p for p, _ in knocks)         # no bounce was seen: the ball may have been up all the time
    lowest = min((r for _, _, r in cases), default=up)
    if lowest >= up - 1e-9 or len(cases) == 1 and free <= 0.0:
        return [(p, kept, b) for p, b in ((lowest, True), (1.0 - lowest, False)) if p > 0.0]
    out, before = [], list(kept)
    for w, i, r in cases:
        q = list(before)
        q[i] = dict(kept[i], kind='floor', kind_probs=None, conf=max(_kind_p(kept[i], 'floor'), 1.0 - ONE_CONTACT_DOUBT))
        out += [(w * p, q, b) for p, b in ((r, True), (1.0 - r, False))]
        before[i] = _not_a(kept[i], 'floor')
    out += [(free * p, before, b) for p, b in ((up, True), (1.0 - up, False))]
    return [x for x in out if x[0] > 1e-9]


def _not_a(c, kind):
    """This contact as it is when it is not real or not of this kind. A stated doubt stays one, also when only one kind is left: at most
    the chance that was stated for that kind, or 1 - ONE_CONTACT_DOUBT when that is more. Then `_one_contact_doubt` looks at it."""
    p = _kind_p(c, kind)
    kinds = {k: v for k, v in ((k, _kind_p(c, k)) for k in {c.get('kind'), *(c.get('kind_probs') or {})} if k != kind) if v > 1e-12}
    if not kinds or p >= 1.0:
        return dict(c, conf=0.0)
    top, conf = max(kinds, key=kinds.get), min(1.0, sum(kinds.values()) / (1.0 - p))
    if _has_stated_doubt(c) or len(c.get('kind_probs') or {}) > 1:
        conf = min(conf, max(kinds[top], 1.0 - ONE_CONTACT_DOUBT) if kinds[top] < 1.0 else 1.0 - ONE_CONTACT_DOUBT)
    return dict(c, kind=top, kind_probs=kinds, conf=conf)


def _no_long_gap(row):
    """The chance that no two real contacts in a row are more than SECOND_BOUNCE_S apart, when the first contact of the row is real."""
    last = {row[0]['_t']: 1.0}                               # {time of the last real contact: chance}
    for c in row[1:]:
        t, p = c.get('_t'), 0.0 if c.get('kind') == 'unseen' else _kind_p(c, c.get('kind'))
        if t is None or p <= 0.0:
            continue
        on = sum(w for t0, w in last.items() if t - t0 <= SECOND_BOUNCE_S) * p
        last = {t0: w * (1.0 - p) for t0, w in last.items() if p < 1.0}
        last[t] = last.get(t, 0.0) + on
    return sum(last.values())


def _stop_too_early(cut, g):
    """The chance that t_stop is wrong, from the contacts after it. A hit that the other team answered across the net is a rally that
    went on, or two knocks of a dead ball that look like one: the chance of that is eps1. Against it stands a t_stop that is false, with
    ONE_CONTACT_DOUBT. Two answers or more are a rally, whatever eps1 says. With no eps1 nobody has measured such knocks: open."""
    hits = _hits(cut)
    n = sum(_answer(cut, a, b, g)[0] > 0.0 for a, b in zip(hits, hits[1:]))
    if n == 0:
        return 0.0
    return 1.0 if g.eps1 is None or n > 1 else ONE_CONTACT_DOUBT / (ONE_CONTACT_DOUBT + g.eps1)


# ---------------------------------------------------------------- the bounce train of a dead ball
def _density(v, mean, sd):
    return math.exp(-0.5 * ((v - mean) / sd) ** 2) / (sd * math.sqrt(2.0 * math.pi))


def _train_chance(row):
    """How well the times and places of these floor contacts (three or more) fit one ball that nobody touched and that bounces lower and
    lower, against a ball that was hit somewhere between (TRAIN_OTHER_S, TRAIN_OTHER_M2): a chance, as if each bounce is real. At most
    1 - ONE_CONTACT_DOUBT: the film has too few trains to say more. It counts as far as each time is shorter than the one before it and all bounces
    lie on one half. 0 when a time, a place or its error is missing, the first time is too long, or the ball rolls."""
    times = [b['_t'] - a['_t'] if None not in (a.get('_t'), b.get('_t')) else 0.0 for a, b in zip(row, row[1:])]
    P = [_pos_std(q) for q in row]
    if len(row) < 3 or min(times) < TRAIN_SHORT_S or times[0] > TRAIN_FIRST_S or any(q[6] or None in (q[0], q[1], q[3], q[4]) for q in P):
        return 0.0
    odds = math.log(TRAIN_PRIOR / (1.0 - TRAIN_PRIOR))
    other_t, floor_ = math.log(1.0 / TRAIN_OTHER_S), 1e-300
    near = [p_half(q[1], q[4], 'near') for q in P]
    fits = max(math.prod(near), math.prod(1.0 - p for p in near))
    for a, dt in zip(row, times):                            # how high the ball went up says when it comes down
        up = _safe_float(a.get('vz_out'))[0]
        if up is not None:
            t = 2.0 * max(0.0, up) / GRAVITY
            odds += math.log(_density(dt, t, TRAIN_UP_SD[0] + TRAIN_UP_SD[1] * t) + floor_) - other_t
    for i, (t1, t2) in enumerate(zip(times, times[1:])):
        a, b, c = P[i:i + 3]
        fits *= norm_cdf((t1 - t2) / (TRAIN_TIME_SD * math.sqrt(6.0)))
        odds += math.log(_density(t2, TRAIN_RATIO * t1, math.hypot(TRAIN_RATIO_SD * t1, TRAIN_TIME_SD * math.sqrt(2.0 + 2.0 * TRAIN_RATIO + 2.0 * TRAIN_RATIO ** 2))) + floor_) - other_t
        step, q = math.hypot(b[0] - a[0], b[1] - a[1]), t2 / t1
        for k in (0, 1):
            sd = math.sqrt(c[3 + k] ** 2 + ((1.0 + TRAIN_KEEPS * q) * b[3 + k]) ** 2 + (TRAIN_KEEPS * q * a[3 + k]) ** 2 + (TRAIN_KEEPS_SD * q * step) ** 2 + 0.05 ** 2)
            odds += math.log(_density(c[k], b[k] + TRAIN_KEEPS * q * (b[k] - a[k]), sd) + floor_)
        odds += math.log(TRAIN_OTHER_M2)
    return fits * min(1.0 - ONE_CONTACT_DOUBT, 1.0 / (1.0 + math.exp(-max(-700.0, min(700.0, odds)))))


def _train(contacts, g):
    """The last row of bounces of the list -> {index of a bounce: the chance that no hit lies between it and the bounce before it}, or {}.

    The chance of a row: `_train_chance`, times the chance that each of its bounces is a real bounce on the floor, times the chance that what
    lies between them is not real (another contact, whatever its kind) or hides nothing (a stretch with no sight). A row that play follows is not the end of the
    point (a first serve that bounced away; an invented bounce in a rally) and says nothing: a serve, an answered hit, or any hit when only
    a serve lies before the row."""
    n = len(contacts)
    hits = _hits(contacts)
    for last in range(n - 1, 1, -1):
        if _kind_p(contacts[last], 'floor') < 0.5:           # this only chooses which bounces are looked at
            continue
        later = [i for i in hits if i > last]
        if any(c.get('is_serve') is True for c in contacts[last + 1:]) or any(_answer(contacts, a, b, g)[0] > 0.0 for a, b in zip(later, later[1:])):
            return {}
        out, first, back, free = {}, last, last, 1.0
        for i in range(last, -1, -1):                        # each part of the one row that ends at `last`
            if _kind_p(contacts[i], 'floor') < 0.5:
                free *= 1.0 if contacts[i].get('kind') == 'unseen' else 1.0 - _kind_p(contacts[i], contacts[i].get('kind'))
                if free < 0.05:                              # another contact: the row starts after it
                    break
                continue
            if None in (contacts[i]['_t'], contacts[back]['_t']) or contacts[back]['_t'] - contacts[i]['_t'] > TRAIN_FIRST_S:
                break
            back = i
            row, real = [i], _kind_p(contacts[i], 'floor')
            for j in range(i + 1, last + 1):
                c = contacts[j]
                p = _kind_p(c, 'floor')
                if c.get('kind') == 'unseen':
                    real *= math.exp(-g.ulam * max(0.0, _safe_float(c.get('duration'))[0] or 0.0))
                elif p < 0.5:
                    conf = _safe_float(c.get('conf', 1.0))[0]
                    real *= 1.0 - max(0.0, min(1.0, 0.5 if conf is None else conf))     # also as a floor contact it lies inside the flight
                else:
                    row.append(j)
                    real *= p
                if real < 0.05:
                    break
                if j == row[-1] and len(row) >= 3:
                    p = real * _train_chance([contacts[k] for k in row])
                    if p > 0.01:
                        first = min(first, i)
                        for k in row[1:]:
                            out[k] = max(out.get(k, 0.0), p)
        before = [i for i in hits if i < first]
        if last in out:
            if not before or (later and all(_may_be_serve(contacts, i, g) for i in before)):
                return {}
            return out
    return {}


def _raised(contacts, row, g):
    """The part of the row whose chance is more than the list says: {index: chance}."""
    risk = {j: _stretch_miss_risk(contacts[j], ('racket',), g.mr_dict, []) for j in sorted(row)}
    return {j: row[j] for j, (r, known) in risk.items() if known and row[j] > 1.0 - r}


def _with_train(contacts, row, g, evidence):
    """The list with what a row of bounces proves (`_train`): inside the row no hit is hidden. So `link_p` of each bounce after the first one is
    at least the chance of that. Nothing else changes: not the bounces themselves, not the time before the first one, and not what follows
    the row. A `link_p` that says more stays."""
    out, said = list(contacts), []
    for j, p in _raised(contacts, row, g).items():
        out[j] = dict(contacts[j], link_p=p)
        said.append((contacts[j]['_t'], p))
    if said:
        evidence.append(f'the bounces up to {said[-1][0]:.2f} s fit one ball that nobody touched: no hit is hidden before the bounces at '
                        + ', '.join(f'{t:.2f} s (chance {p:.2f})' for t, p in said))
    return out


def _at_most(dist, limit):
    """This call, brought nearer to open until its leader has no more than in `limit`."""
    def lean(d):
        ended = sum(w for s, w in d.items() if s[0] not in ('let', 'first_serve_fault'))
        return sum(w if s[1] == 'A' else -w for s, w in d.items() if s[0] == 'ended') / (ended or 1.0)
    a, most = lean(dist), lean(limit)
    a, most = abs(a), max(0.0, most if a > 0.0 else -most)
    return _toward_unknown(dist, 1.0 - most / a) if a > most else dist


# ---------------------------------------------------------------- a contact that must be missing
def _missing_share(contacts, g, missing):
    """The share of the call that goes to unknown because a contact must be missing (`_hidden_contacts`): as far as the contacts that say so are
    real, and the ball was live there. It counts for the whole call and not for one branch of the walk, so it can only bring the call
    nearer to open. A hit after it that was answered twice drops it as it drops every doubt from before (`_forget_start`), as far as those
    answers are real. Two bounces of which `t_stop` cuts off the second one do not count."""
    found = _hidden_contacts(contacts)
    if not found:
        return 0.0
    ts, sd = (_safe_float(g.point.get(k))[0] for k in ('t_stop', 't_stop_s'))
    start, healed, free = _forget_start(contacts, g) if g.eps is not None else None, 0.0, 1.0
    if start:
        (tm, p), (k, k1, k2) = _hitter(contacts[start[0]], g), start
        healed = _kind_p(contacts[k], 'racket') * p * _answer(contacts, k, k1, g)[0] * _answer(contacts, k1, k2, g)[0]
        healed *= _own_side(contacts[k], tm, g) * _own_side(contacts[k1], other_team(tm), g) * _own_side(contacts[k2], tm, g) * (1.0 - g.eps)
    for i, j, p, why in found:
        d = _tell(contacts[:i + 1], g.but(), [], [], look_on=False)[0]
        live = sum(w for s, w in d.items() if _is_live_or_init(s))
        # `eps1` made its price unknown already, in the call too: against an end that was seen, not against that
        p *= live / (sum(w for s, w in d.items() if g.eps1 is None or s[0] != 'unknown') or 1.0)
        if start and start[0] >= j:
            p *= 1.0 - healed
        if ts is not None and sd is not None and sd > 0.0 and contacts[j].get('kind') == contacts[i].get('kind') == 'floor' and j - i >= 1 and 'between two bounces' in why:
            p *= norm_cdf((ts - contacts[j]['_t']) / sd)
        if p > 0.01:
            missing.append(f'{why} (on {p:.2f} of the weight)')
        free *= 1.0 - p
    return 1.0 - free


def _toward_unknown(dist, share):
    """This share of every end goes to unknown (GUARDED). A let and a first-serve fault stay what they are, because they do not end the point:
    that share of them is not proven any more. So no guard makes an end of what is none, and none lets weak evidence choose the winner."""
    if share <= 0.0:
        return dist
    out = {}
    for s, w in dist.items():
        _add(out, s, w * (1.0 - share))
        _add(out, _mark_unsure(s) if _is_serve_restartable(s) else GUARDED, w * share)
    return out


def _proven_by_outcome(dist):
    """{a team, 'let' or 'first_serve_fault': its weight with no missing statement}"""
    m = {}
    for s, w in dist.items():
        if s[0] in ('ended', 'let', 'first_serve_fault') and not s[-1]:
            m[s[1] if s[0] == 'ended' else s[0]] = m.get(s[1] if s[0] == 'ended' else s[0], 0.0) + w
    return m


def _proven(dist):
    """(the outcome with the most proven weight, that weight): a team, a let or a first-serve fault with no missing statement."""
    m = _proven_by_outcome(dist)
    return max(m.items(), key=lambda x: x[1]) if m else (None, 0.0)


# ---------------------------------------------------------------- public entrypoint
def evaluate_point(
    point,
    sure_threshold=SURE_THRESHOLD,
    miss_rate=None,
    frame_dt=DEFAULT_FRAME_DT,
    follow_tau=FOLLOW_TAU,
    unseen_lambda=UNSEEN_LAMBDA,
    eps=None,
    eps1=None,
):
    """Evaluate one padel point from its metadata and ordered list of ball contacts.

    Args:
        point: dict with keys:
          - `ends`: {'near': 'A'|'B', 'far': 'B'|'A'} (or `near_team`: 'A'|'B')
          - `contacts`: list of contact dicts (`t`, `kind`, `who`, `who_p`,
            `x`/`y`/`z` or `pos`, `sx`/`sy`/`sz` or `std`, `conf`, `kind_probs`,
            `duration`/`t_end` for `unseen`, `is_serve`, `exited_court`, `exit_via`, `link_p`, `untouched_p`,
            `vz_out`: on a floor contact, the speed up after the bounce in m/s)
          - optional `server`, `serve_side`, `serve_number` (1, 2, '1', '2', or None),
            `starts_with_serve`, `allow_out_of_court` (default False), `players`,
            `followed_for`, `played_on`, `ball_left_picture`, `exited_court`, `exit_via`,
            `link_p` (post-last-contact stretch), `miss_rate` (single float or per-kind dict),
            `frame_dt`, `follow_tau`, `unseen_lambda`, `eps`, `eps1`,
            `t_stop` and `t_stop_s` (play had stopped by this time, and its error, one standard deviation, over 0),
            `weak` ({`behaviour`, `change_of_ends`, `new_server`}),
            `start`, `end`, `call`, `pause`.
        sure_threshold: probability threshold for marking a call `sure` (default 0.99).
        miss_rate: NO default. Single float in [0, 1] or dict per kind
            (`floor`, `racket`, `glass`, `fence`, `net`, `body`). If omitted from both arg
            and `point`, `sure` is False and `missing` explains why.
        frame_dt: frame duration in seconds (default `DEFAULT_FRAME_DT = 1/59.94`).
        follow_tau: follow-duration scale in seconds (default `FOLLOW_TAU = 0.60`, guess to measure on film).
        unseen_lambda: live unseen-gap hazard rate in 1/s (default `UNSEEN_LAMBDA = 2.0`, guess to measure on film).
        eps: NO default. The chance that the ball was already dead at hit k although the other team answered that hit
            across the net (k+1) and the first team answered that one across the net (k+2). Given: the doubt from before
            hit k is dropped for this price, as far as both answers are certain; an end that was seen before k counts
            against the live part of the list (Bayes). 0 with an end that was seen is a contradiction: never sure.
            Not given (argument and `point`): nothing is forgotten and `missing` says so.
        eps1: NO default. The chance that two knocks of a dead ball look like an exchange: a hit, and a hit of the other team across the
            net within 3.5 s. Given: at the last exchange of the list the doubt from before it is dropped for this price
            (`_last_exchange`, `_dead_before_exchange`). It counts as ONE_CONTACT_DOUBT at least. Not given: nothing changes.

    Returns:
        dict with keys: `ended`, `p_ended`, `reason`, `reason_probs`, `p_win`,
        `ball_p_win`, `winner`, `sure`, `sure_threshold`, `evidence`, `missing`,
        `decode_obs`. When `eps1` was used also `without_eps1`: the `p_win`, `reason` and `p_unknown` of the reading that does not use it.
    """
    evidence = []
    missing = []
    if not isinstance(point, dict):
        point = {}

    players = point.get('players')
    ends = _parse_ends(point)
    allow_out_of_court = bool(point.get('allow_out_of_court', False))

    fdt, ok_fdt = _safe_float(point.get('frame_dt', frame_dt))
    if not ok_fdt or fdt is None or fdt <= 0.0:
        fdt = DEFAULT_FRAME_DT
    ftau, ok_ftau = _safe_float(point.get('follow_tau', follow_tau))
    if not ok_ftau or ftau is None or ftau <= 0.0:
        ftau = FOLLOW_TAU
    ulam, ok_ulam = _safe_float(point.get('unseen_lambda', unseen_lambda))
    if not ok_ulam or ulam is None or ulam < 0.0:
        ulam = UNSEEN_LAMBDA

    mr_dict, mr_provided = _parse_miss_rate(miss_rate, point.get('miss_rate'), missing)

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

    raw_contacts = point.get('contacts')
    if raw_contacts is None:
        raw_contacts = []
    elif not isinstance(raw_contacts, list):
        missing.append('contacts field is not a list')
        raw_contacts = []

    contacts, had_malformed = _preprocess_contacts(raw_contacts, fdt, players, missing)
    for key in ('t_stop', 't_stop_s'):
        if not _safe_float(point.get(key))[1]:
            had_malformed = True                             # a broken statement: nobody knows what it was, so no call is sure
            missing.append(f'invalid {key} value')
    team_end = {ends['near']: 'near', ends['far']: 'far'}
    p_first, p_second = _resolve_serve_number(point, missing)
    _, srv_pA = _server_info(point, players)
    expected_srv_team = None
    if srv_pA is not None:
        if srv_pA >= 0.8:
            expected_srv_team = 'A'
        elif srv_pA <= 0.2:
            expected_srv_team = 'B'

    first = {}
    if p_first > 0.0:
        first[('before_first_hit', 1)] = p_first
    if p_second > 0.0:
        first[('before_first_hit', 2)] = p_second
    eps_v = _parse_eps(eps if eps is not None else point.get('eps'), missing)
    had_malformed = had_malformed or (eps_v is None and (eps is not None or point.get('eps') is not None))
    eps1_v = _parse_eps(eps1 if eps1 is not None else point.get('eps1'), missing, 'eps1')
    had_malformed = had_malformed or (eps1_v is None and (eps1 is not None or point.get('eps1') is not None))
    g = _Setup(point, ends, players, team_end, mr_dict, expected_srv_team, allow_out_of_court, ulam, fdt, ftau, first, eps_v)
    _side_from_later_bounces(contacts, g)
    row = _train(contacts, g)
    row = row if _raised(contacts, row, g) else {}           # a row that raises nothing is not used at all
    limit = [dict(c, link_p=1.0) if i in row else c for i, c in enumerate(contacts)] if row else None
    contacts = _with_train(contacts, row, g, evidence)

    def read(g, evidence, missing):
        """(the outcomes of the list, the outcomes that are their limit or None). Where a row of bounces is used, no team gets more
        than when no hit is hidden inside the row for certain."""
        d = _toward_unknown(_with_t_stop(contacts, g, evidence, missing), _missing_share(contacts, g, missing))
        if limit is None:
            return d, None
        g = g.but()
        most = _toward_unknown(_with_t_stop(limit, g, [], []), _missing_share(limit, g, []))
        return _at_most(d, most), most
    said, lacks = [], []
    (dist, most), without = read(g, said, lacks), None
    if eps1_v is not None:
        g1, said1, lacks1 = g.but(eps1=eps1_v), [], []
        dist1, most1 = read(g1, said1, lacks1)
        best, w = _proven(dist)
        if g1.used_eps1 and w >= sure_threshold and _outcome(dist1)[0] == best:
            said.append('eps1 is not used: the call is sure without it')
        elif g1.used_eps1:                                   # one answer proves nothing: no call is sure because of it
            without = _reading(dist)
            dist, most, said, lacks = {}, most1, said1, lacks1
            for s, w in dist1.items():
                _add(dist, _mark_unsure(s), w)
    evidence += said
    missing += lacks

    # Aggregate probabilities over outcomes and reasons
    reason_probs = {r: 0.0 for r in REASONS}
    m_A = m_B = m_open = m_let = m_first_flt = 0.0
    m_A_clean = m_B_clean = m_let_clean = m_first_flt_clean = 0.0

    for st, w in dist.items():
        tag = st[0]
        if tag == 'ended':
            _, winner, rsn, u_flag = st
            reason_probs[rsn] += w
            if winner == 'A':
                m_A += w
                if not u_flag:
                    m_A_clean += w
            else:
                m_B += w
                if not u_flag:
                    m_B_clean += w
        elif tag == 'let':
            _, _, u_flag = st
            reason_probs['let'] += w
            m_let += w
            if not u_flag:
                m_let_clean += w
        elif tag == 'first_serve_fault':
            _, u_flag = st
            reason_probs['serve_fault'] += w
            m_first_flt += w
            if not u_flag:
                m_first_flt_clean += w
        else:
            reason_probs['unknown'] += w
            m_open += w

    m_not_ended = m_let + m_first_flt
    ended_mass = m_A + m_B + m_open
    ball_p_win_A = ((m_A + 0.5 * m_open) / ended_mass) if ended_mass > 1e-12 else 0.5
    ball_p_win_B = 1.0 - ball_p_win_A

    p_win_A, p_ended = _with_weak_evidence(dist, point.get('weak'), evidence, players)
    if most is not None:                                     # the limit holds with the weak evidence too
        top_A = _with_weak_evidence(most, point.get('weak'), [], players)[0]
        p_win_A = min(p_win_A, max(0.5, top_A)) if p_win_A > 0.5 else max(p_win_A, min(0.5, top_A))
    p_win_B = 1.0 - p_win_A
    best_reason = max(REASONS, key=lambda r: reason_probs[r])
    weak_d = point.get('weak') if isinstance(point.get('weak'), dict) else {}

    # Determine ended / winner / sure
    if m_not_ended > 0.5 and p_ended < 0.5:
        ended = False
        winner = None
        p_win_A, p_win_B = 0.5, 0.5
        ball_p_win_A, ball_p_win_B = 0.5, 0.5
        # Review 2.7: if weak change_of_ends/new_server conflicts with let/1st-fault (p_ended > 0.01), NEVER sure!
        p_not_end_consistent = (1.0 - p_ended) >= sure_threshold
        if not p_not_end_consistent and (weak_d.get('change_of_ends') or weak_d.get('new_server')):
            missing.append('change of ends or new server conflicts with non-ending serve call')
        sure = bool(
            mr_provided
            and not had_malformed
            and p_not_end_consistent
            and (
                (best_reason == 'let' and m_let_clean >= sure_threshold)
                or (best_reason == 'serve_fault' and m_first_flt_clean >= sure_threshold)
            )
        )
        if best_reason == 'let':
            evidence.append(f'serve touched net and landed in service box without wire fence (p={m_let:.3f})')
        elif best_reason == 'serve_fault':
            evidence.append(f'first-serve fault does not end the point (p={m_first_flt:.3f})')
    else:
        # B6 Case 4c: played_on=True can NEVER give a sure "ended" call
        if point.get('played_on') is True:
            if m_A + m_B >= 0.5:
                missing.append('caller reports played_on=True, contradicting point end')
                p_ended = min(p_ended, 0.5)
                ended = False
            else:
                ended = False
                p_ended = min(p_ended, 0.25)
            winner = 'A' if p_win_A > p_win_B + 1e-12 else ('B' if p_win_B > p_win_A + 1e-12 else None)
            sure = False
        else:
            ended = bool(
                p_ended >= 0.5
                and (m_A + m_B > 0.0 or weak_d.get('change_of_ends') or weak_d.get('new_server'))
            )
            if not ended and m_open >= 0.5:
                if not weak_d.get('change_of_ends') and not weak_d.get('new_server'):
                    p_ended = 0.5
            if p_win_A > p_win_B + 1e-12:
                winner = 'A'
            elif p_win_B > p_win_A + 1e-12:
                winner = 'B'
            else:
                winner = None
            # Proven ball-only probability: uses clean proven mass (m_A_clean or m_B_clean), NOT +0.5*m_open!
            p_proven = m_A_clean if winner == 'A' else (m_B_clean if winner == 'B' else 0.0)
            sure = bool(
                mr_provided
                and not had_malformed
                and ended
                and best_reason != 'unknown'
                and p_proven >= sure_threshold
            )
            if winner and best_reason != 'unknown':
                evidence.append(f'ball contacts indicate team {winner} won via {best_reason} (p={max(ball_p_win_A, ball_p_win_B):.3f})')

    if not sure and not missing:
        if m_open > 0.01:
            missing.append('ball contacts leave the ending open')
        elif m_not_ended > 0.5:
            missing.append(f'non-end probability {max(m_let_clean, m_first_flt_clean):.3f} is below sure threshold {sure_threshold:.2f}')
        elif m_not_ended > 0.01 and ended:
            missing.append('cannot rule out let or first-serve fault')
        else:
            missing.append(f'ball-proven probability {max(m_A_clean, m_B_clean):.3f} is below sure threshold {sure_threshold:.2f}')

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
        # a sure call lacks nothing, but a statement of the caller that was not used is still named
        'missing': _dedup(m for m in missing if not sure or m.startswith(('t_stop is not used', 'invalid t_stop'))),
    }
    if without is not None:
        res['without_eps1'] = without
        res['evidence'].append(f'without eps1 the ball says A {without["p_win"]["A"]:.3f}, B {without["p_win"]["B"]:.3f} ({without["reason"]}); with it A {ball_p_win_A:.3f}, B {ball_p_win_B:.3f} ({best_reason})')
    res['decode_obs'] = to_decode_obs(point, res)
    return res
